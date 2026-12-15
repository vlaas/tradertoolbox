"""The topics of the connection (API-05): ``status``, ``quotes``, ``chain``, ``ticket`` and
``selection``. ``candles`` comes with its package.

**status.** The whole state in every message. One goes out at once when something changed that a
person would call a change, and otherwise every few seconds while the running figures move.

**quotes.** A snapshot of all rows at once, then the rows that changed, at the flush of the market
state (MKT-03). The kinds of symbol were decided on 2026-11-26, the rest on 2026-11-27 (owner,
WP-0.7 review):

- The symbols are the application's. The instrument of each is read from the broker, one at a time:
  the request limit is shared with the token that a reconnect needs (BRK-02), and a long list must
  not stand in front of it. A row is empty until its instrument was read. Those that were read
  before are there at once.
- Stocks, ETFs and indexes. Which of the broker's calls a symbol needs is the broker module's to
  know, and it has no such call yet; futures come with one.
- A symbol without data has a *note* that says why: the broker does not know it, the subscription
  budget cut it (SUB-03), or the broker could not be asked, which is tried again.
- A row has no mark for a value that is not live. The ``status`` says since when values are live,
  and a row has the receipt times (UI-05). One rule for every topic, and nothing is sent again when
  a session is lost.

**chain** (WP-1.2). The view of an underlying by expiration and strike windows, from the chain
service (``s3t.analysis.chain``): a snapshot with every open expiration and the rows of the
windows, then what changed. A window that asks for more than a view may hold is refused as invalid
(SUB-05). The feed holds the pairs of a closed view for its hold (SUB-04).

The subscription asks for what the page has in view: the rows of its windows, the rows of the
expiration list, and open interest and volume when those columns are shown (WP-1.4D). The page
states it again when it moves, with a ``Change`` of the subscription: the view goes on, and the
rows that came in are in its next message. A change of the underlying is refused as invalid, and
so is one that asks for more than a view may hold: either ends the subscription.

**A hidden page** (WP-1.4D, decision 7). ``quotes``, ``chain`` and ``ticket`` ask the broker for
what a page shows (``shown``), so the connection ends them when its page was hidden for its time
(``s3t.api.channel``). ``status`` and ``selection`` ask for nothing and go on.

**ticket** (WP-1.3). A working ticket by its id, from the ticket service
(``s3t.analysis.tickets``): the whole ticket with its evaluation in every message, when something
of it changed. It is edited over REST; every subscriber of the ticket gets the edit. A ticket that
is deleted ends its subscriptions.

**selection** (WP-1.3, API-07). The symbol and the ticket that the windows follow: at once, and
then when it is set. It needs no data, so it serves no feature.

A topic asks the feed for what it shows, and for no longer than it shows it.
"""

import asyncio
import logging
from collections.abc import Callable, Iterable, Mapping, Sequence

from s3t.analysis.chain import Asked, ChainView, Part, Window, WindowRefused
from s3t.analysis.tickets import TicketUnknown
from s3t.api import status as wire
from s3t.api.chain_rows import chain_message
from s3t.api.channel import Emit, Mailbox, PagesUse, Topic, TopicRefused, Work, unless
from s3t.api.rows import ROW_EVENTS, changed_symbols, quote_rows
from s3t.api.ticket_rows import selection_message, ticket_message
from s3t.broker.interface import (
    BrokerError,
    BrokerUnavailable,
    ForbiddenCall,
    NotFound,
    RateLimited,
    Sub,
)
from s3t.market.state import Changes
from s3t.subs.feed import Priority, Reader, Reduction
from s3t.system.backend import Backend
from s3t.system.features import CHAIN, QUOTES, TICKET, Feature
from s3t.wire.v1.channel_pb2 import (
    NOTE_KIND_CUT,
    NOTE_KIND_UNKNOWN,
    NOTE_KIND_UNREACHABLE,
    REFUSAL_KIND_INVALID,
    Note,
    Notes,
    Quotes,
    ServerMessage,
    Subscribe,
)
from s3t.wire.v1.channel_pb2 import ChainTopic as ChainRequest
from s3t.wire.v1.status_pb2 import Status

LOOK_EVERY_S = 1.0
"""How often the status is looked at when the stream says nothing."""
REFRESH_S = 5.0
"""How often the running figures of the status are sent."""
RETRY_S = 30.0
MOST_SYMBOLS = 100
LONGEST_SYMBOL = 32
LONGEST_KEY = 64

LOG = logging.getLogger(__name__)


class StatusTopic:
    feature: Feature | None = None
    shown = False

    def __init__(self, backend: Backend, pages: Callable[[], PagesUse] | None = None) -> None:
        self._backend, self._pages = backend, pages

    async def run(self, request: Subscribe, emit: Emit, name: str, mailbox: Mailbox) -> None:
        backend, clock = self._backend, self._backend.time.clock
        work = Work()
        reader = backend.feed.reader(f"status:{name}", events=())
        last: Status | None = None
        sent_at = 0.0
        try:
            work.start(self._watch(reader, work))
            work.start(self._look(work))
            while True:
                now = wire.status(backend, None if self._pages is None else self._pages())
                if (
                    last is None
                    or not wire.same(now, last)
                    or (clock() - sent_at >= REFRESH_S and wire.figures(now) != wire.figures(last))
                ):
                    await emit(ServerMessage(snapshot=True, status=now))
                    last, sent_at = now, clock()
                await work.wait()
        finally:
            reader.close()
            await work.aclose()

    async def _watch(self, reader: Reader, work: Work) -> None:
        async for _ in reader:
            work.wake()

    async def _look(self, work: Work) -> None:
        while True:
            await self._backend.time.sleep(LOOK_EVERY_S)
            work.wake()


class QuotesTopic:
    feature: Feature | None = QUOTES
    shown = True

    def __init__(self, backend: Backend) -> None:
        self._backend = backend

    async def run(self, request: Subscribe, emit: Emit, name: str, mailbox: Mailbox) -> None:
        symbols = tuple(dict.fromkeys(request.quotes.symbol))
        if len(symbols) > MOST_SYMBOLS:
            raise TopicRefused(REFUSAL_KIND_INVALID, f"at most {MOST_SYMBOLS} symbols")
        if any(not s or len(s) > LONGEST_SYMBOL for s in symbols):
            raise TopicRefused(REFUSAL_KIND_INVALID, "not a symbol")
        await _QuotesView(self._backend, symbols, f"quotes:{name}").run(emit)


class _QuotesView:
    """One subscription to quotes."""

    def __init__(self, backend: Backend, symbols: Sequence[str], name: str) -> None:
        self._backend, self._symbols, self._name = backend, symbols, name
        self._market = backend.market
        self._work = Work()
        self._streams: dict[str, str] = {}
        """The stream symbol of every symbol whose instrument was read."""
        self._changed: set[str] = set()
        self._problems: dict[str, Note] = {}
        self._cut: frozenset[str] = frozenset()
        self._notes_changed = False

    async def run(self, emit: Emit) -> None:
        feed = self._backend.feed
        # The taker before the snapshot, so that what changes in between is not missed.
        taker = self._market.changes(self._name)
        reader = feed.reader(self._name, events=())
        self._demand = feed.consumer(self._name, Priority.VIEWS, hold=True)
        try:
            # It runs as far as the instruments are known already, before it has to wait.
            self._work.start(self._resolve())
            self._work.start(self._take(taker))
            self._work.start(self._watch(reader))
            await asyncio.sleep(0)
            rows = quote_rows(self._market, self._rows_of(self._symbols))
            self._changed.clear()
            self._notes_changed = False
            snapshot = Quotes(rows=rows, notes=self._notes())
            await emit(ServerMessage(snapshot=True, quotes=snapshot))
            while True:
                await self._work.wait()
                message = self._message()
                if message is not None:
                    await emit(ServerMessage(quotes=message))
        finally:
            self._demand.close()
            taker.close()
            reader.close()
            await self._work.aclose()

    # ------------------------------------------------------------------ what is sent

    def _rows_of(self, symbols: Iterable[str]) -> dict[str, str]:
        # No value has an empty stream symbol, so a row without an instrument is empty.
        return {symbol: self._streams.get(symbol, "") for symbol in symbols}

    def _message(self) -> Quotes | None:
        changed = [symbol for symbol in self._symbols if symbol in self._changed]
        self._changed.clear()
        if not changed and not self._notes_changed:
            return None
        message = Quotes()
        if changed:
            message.rows.CopyFrom(quote_rows(self._market, self._rows_of(changed)))
        if self._notes_changed:
            message.notes.CopyFrom(self._notes())
            self._notes_changed = False
        return message

    def _notes(self) -> Notes:
        notes: list[Note] = []
        for symbol in self._symbols:
            if symbol in self._problems:
                notes.append(self._problems[symbol])
            elif symbol in self._cut:
                text = "the subscription budget does not reach this far"
                notes.append(Note(symbol=symbol, kind=NOTE_KIND_CUT, text=text))
        return Notes(note=notes)

    def _note(self, symbol: str, note: Note | None) -> None:
        if note != self._problems.get(symbol):
            if note is None:
                del self._problems[symbol]
            else:
                self._problems[symbol] = note
            self._notes_changed = True
            self._work.wake()

    # ------------------------------------------------------------------ the instruments

    async def _resolve(self) -> None:
        waiting = self._symbols
        while waiting:
            again: list[str] = []
            for symbol in waiting:
                if not await self._read(symbol):
                    again.append(symbol)
            waiting = tuple(again)
            if waiting:
                await self._backend.time.sleep(RETRY_S)

    async def _read(self, symbol: str) -> bool:
        """Read the instrument of a symbol and ask for its events. False: try again later."""
        try:
            security = await self._backend.instruments.security(symbol)
        except (NotFound, ForbiddenCall):
            text = "the broker does not know this symbol"
            self._note(symbol, Note(symbol=symbol, kind=NOTE_KIND_UNKNOWN, text=text))
            return True
        except (BrokerUnavailable, RateLimited):
            text = "the broker could not be asked; it is tried again"
            self._note(symbol, Note(symbol=symbol, kind=NOTE_KIND_UNREACHABLE, text=text))
            return False
        except BrokerError as e:
            LOG.warning("quotes: the instrument of a symbol could not be read: %s", e)
            text = "the broker's answer is an error; the log of the backend has it"
            self._note(symbol, Note(symbol=symbol, kind=NOTE_KIND_UNREACHABLE, text=text))
            return True
        self._note(symbol, None)
        self._streams[symbol] = security.stream_symbol
        self._demand.set(self._wanted())
        if any(
            received is not None
            for event in ROW_EVENTS
            for received in self._market.received(event, [security.stream_symbol])
        ):  # another view has it already
            self._changed.add(symbol)
            self._work.wake()
        return True

    def _wanted(self) -> list[Sub]:
        """The pairs in the order of the symbols: a budget that is short cuts whole rows, from
        the end."""
        streams = [self._streams[s] for s in self._symbols if s in self._streams]
        return [Sub(stream, event) for stream in streams for event in ROW_EVENTS]

    # ------------------------------------------------------------------ what comes in

    async def _take(self, taker: Changes) -> None:
        async for flush in taker:
            changed = changed_symbols(flush, self._streams)
            if changed:
                self._changed.update(changed)
                self._work.wake()

    async def _watch(self, reader: Reader) -> None:
        async for item in reader:
            if isinstance(item, Reduction) and item.consumer == self._name:
                cut = {sub.symbol for sub in item.cut}
                self._cut = frozenset(s for s, stream in self._streams.items() if stream in cut)
                self._notes_changed = True
                self._work.wake()


class ChainTopic:
    feature: Feature | None = CHAIN
    shown = True

    def __init__(self, backend: Backend) -> None:
        self._backend = backend

    async def run(self, request: Subscribe, emit: Emit, name: str, mailbox: Mailbox) -> None:
        underlying = request.chain.underlying
        if not underlying or len(underlying) > LONGEST_SYMBOL:
            raise TopicRefused(REFUSAL_KIND_INVALID, "not a symbol")
        try:
            view = self._backend.chain.open(underlying, _asked(request.chain))
        except WindowRefused as e:
            raise TopicRefused(REFUSAL_KIND_INVALID, str(e)) from None
        # Every message names the statement it is made with (channel.proto, `Change`). The
        # view keeps the number and puts it into each part as it makes it: a number read when
        # the message is sent could be of a change that came after the part was made.
        view.statement = request.statement
        # Beside the sending, which waits in the view: a change wakes the view, and one that is
        # refused ends the subscription.
        changes = asyncio.create_task(self._follow(view, mailbox), name=f"chain-changes:{name}")
        try:
            await unless(view.ready(), changes)
            # A view that comes back has its quotes in the snapshot (WP-1.5, part 2).
            await unless(view.granted(), changes)
            await emit(_message(view.snapshot()))
            while True:
                await emit(_message(await unless(view.next(), changes)))
        except WindowRefused as e:
            raise TopicRefused(REFUSAL_KIND_INVALID, str(e)) from None
        finally:
            changes.cancel()
            await asyncio.gather(changes, return_exceptions=True)
            view.close()

    async def _follow(self, view: ChainView, mailbox: Mailbox) -> None:
        """Hand the client's changes to the view. Raises :class:`TopicRefused`."""
        while True:
            change = await mailbox.take()
            if change.chain.underlying != view.underlying:
                reason = "a change keeps the underlying: subscribe to another one anew"
                raise TopicRefused(REFUSAL_KIND_INVALID, reason)
            try:
                # A client that numbers nothing is not answered where nothing changed.
                view.change(_asked(change.chain), change.statement or None)
            except WindowRefused as e:
                raise TopicRefused(REFUSAL_KIND_INVALID, str(e)) from None


def _message(part: Part) -> ServerMessage:
    return ServerMessage(
        snapshot=part.snapshot, chain=chain_message(part), statement=part.statement
    )


def _asked(request: ChainRequest) -> Asked:
    """What a chain subscription asks, for the chain service. The service holds the bounds of
    their number. Raises :class:`TopicRefused` for what is no key."""
    keys = [w.expiration for w in request.window] + list(request.listed)
    if any(not key or len(key) > LONGEST_KEY for key in keys):
        raise TopicRefused(REFUSAL_KIND_INVALID, "not the key of an expiration")
    windows = tuple(
        Window(
            w.expiration,
            w.low if w.HasField("low") else None,
            w.high if w.HasField("high") else None,
        )
        for w in request.window
    )
    return Asked(
        windows=windows, listed=tuple(dict.fromkeys(request.listed)), extras=request.extras
    )


class TicketTopic:
    feature: Feature | None = TICKET
    shown = True

    def __init__(self, backend: Backend) -> None:
        self._backend = backend

    async def run(self, request: Subscribe, emit: Emit, name: str, mailbox: Mailbox) -> None:
        ticket_id = request.ticket.id
        if not ticket_id or len(ticket_id) > LONGEST_KEY:
            raise TopicRefused(REFUSAL_KIND_INVALID, "not the id of a ticket")
        try:
            # A window shows the ticket: the replica's simulation runs for it (WP-1.4).
            view = await self._backend.tickets.open(ticket_id, simulate=True)
        except TicketUnknown as e:
            raise TopicRefused(REFUSAL_KIND_INVALID, str(e)) from None
        try:
            await view.ready()
            while True:
                # Every message is the whole ticket, so each one replaces the one before.
                # With the bounds of the questions that are asked about it over REST.
                found = ticket_message(view.snapshot(), self._backend.tickets.grid_bounds)
                await emit(ServerMessage(snapshot=True, ticket=found))
                await view.next()
        except TicketUnknown as e:
            raise TopicRefused(REFUSAL_KIND_INVALID, str(e)) from None
        finally:
            view.close()


class SelectionTopic:
    feature: Feature | None = None
    shown = False

    def __init__(self, backend: Backend) -> None:
        self._backend = backend

    async def run(self, request: Subscribe, emit: Emit, name: str, mailbox: Mailbox) -> None:
        tickets = self._backend.tickets
        number: int | None = None
        while True:
            number, selection = await tickets.selection_after(number)
            await emit(ServerMessage(snapshot=True, selection=selection_message(selection)))


def make_topics(
    backend: Backend, pages: Callable[[], PagesUse] | None = None
) -> Mapping[str, Topic]:
    """By the name of their field in ``Subscribe``. ``pages`` counts the connected pages for
    the status."""
    return {
        "status": StatusTopic(backend, pages),
        "quotes": QuotesTopic(backend),
        "chain": ChainTopic(backend),
        "ticket": TicketTopic(backend),
        "selection": SelectionTopic(backend),
    }
