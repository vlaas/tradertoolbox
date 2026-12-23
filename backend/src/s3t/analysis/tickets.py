"""The tickets as a service: stored, evaluated while a window shows them, and shared (WP-1.3).

Requirements: STO-05 (stored, addressed by id, saved with a context snapshot), API-07 (the
selected symbol and ticket are shared, so that windows follow each other), WB-09 (save, load,
list), PRF-01 (the grid). What a ticket is and how it is evaluated is in ``s3t.analysis.ticket``.
Decided 2026-11-28 (owner): a working ticket and saved copies; a mark of the data's source on
each. The rest was proposed that day (requirements, section 3, "The ticket package").

**Working tickets** live in the state file from their creation. An edit replaces the body and
names the revision it was made from: a second window that edited an older revision is refused,
so nothing is overwritten unseen. They are never deleted by the application itself.

**Saved copies.** Save writes the body under its name with the context snapshot of that moment;
a copy of the same name, underlying and source is replaced. Load puts a copy's body in place of
a working ticket's. Editing never touches a copy.

**The source** of the data (live, fake, replay) is on every row. Lists show the tickets of the
running source only, and a ticket of another source is refused with the reason.

**The marks of the legs come from the chain service** (``s3t.analysis.chain``): a ticket that
is shown holds chain views with one window of one strike per option leg. So a leg has the
chain's quote, IV and Greeks, with their source and their stale mark, and no second way to them
exists. A leg without an own or a broker's IV takes the IV of the surface's smile at its strike,
marked. A stock leg takes the price of the underlying.

**One evaluation per ticket** that is shown, whatever the number of windows, made again when
the chain says that something of its legs changed. It runs on the event loop; its time is in
the status (PRF-05). Without a window the service does nothing.

**A stock leg on an index is refused** when the ticket is made or changed: an index has no
shares. A ticket stored before that rule is valued as it was, and says so.

**The selection** is the symbol and the working ticket that the windows follow. It is kept in
the settings, per source. A symbol that is chosen without a ticket has to be one that the broker
knows, so that a wrong one moves no window (decided 2026-12-19, WP-1.8): the service is given
the check (``s3t.analysis.symbols``). With a ticket the symbol is the ticket's own and is not
asked about: the ticket is there, and every edit that succeeds selects its ticket, so a refusal
there would make an edit fail.

**The ticket selected last for each symbol** is kept beside the selection, in a setting of its own
per source (decided 2026-12-20, WP-1.8, part 3b, decision 3): a symbol chosen without a ticket
selects it, where it is still there; else no ticket is named, and a window shows the symbol's
newest. So a linked window that comes back to a symbol shows the ticket the windows had there, not
the newest, which an unlinked window may hold. The symbol that is followed already keeps its
ticket: it is the one selected last. A deleted ticket leaves the map; at most ``KEPT_SYMBOLS``
symbols are kept, the oldest choice going first.

**A leg that does not count** (at zero, or left out; ``s3t.analysis.ticket``, WP-1.6Z) is a leg
of the record here: stored, saved, shown as a row, and asked of the feed as any leg, its
contract and the smile of its expiration (decided 2026-12-09, owner), so that it is back at once.
The context of a shown ticket is therefore the market of every leg. Where the service itself
reads the legs or the expirations for a figure, it takes the pair of ``counted``: the bound of a
grid, the expiration and the date of a question, the alarm, the note of shares on an index.
"""

import asyncio
import logging
import math
import secrets
import time
from collections import deque
from collections.abc import Awaitable, Callable, Coroutine, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from s3t.analysis import replica_task
from s3t.analysis.chain import (
    Asked,
    ChainService,
    ChainView,
    Contract,
    ExpirationInfo,
    Head,
    Part,
    Row,
    WindowRefused,
)
from s3t.analysis.implied import MODEL as IMPLIED_MODEL
from s3t.analysis.probability import Probability
from s3t.analysis.replica import (
    MODEL,
    NOT_YET,
    Outcome,
    gather,
    signature,
    simulation_need,
)
from s3t.analysis.replica_task import Rules
from s3t.analysis.ticket import (
    BROKER,
    NONE,
    OWN,
    SURFACE,
    SURFACE_LOOSE,
    Below,
    BelowRequest,
    Body,
    Context,
    Evaluation,
    Expiry,
    Grid,
    GridRequest,
    Leg,
    NotValued,
    Quote,
    Ticket,
    TicketInvalid,
    below,
    check,
    check_below,
    check_grid,
    counted,
    evaluate,
    expiration_date,
    from_json,
    generated_name,
    grid,
    model_failures,
    not_valued,
    shown_date,
    snapshot,
    stopped_of,
    to_json,
    with_run,
)
from s3t.broker.instruments import Security
from s3t.broker.interface import BrokerError, EventType, ForbiddenCall, NotFound
from s3t.broker.limits import Sleep
from s3t.config import ImpliedConfig, ReplicaConfig, TicketConfig
from s3t.market.registry import Instruments
from s3t.market.state import MarketState
from s3t.pricing.margin import MarginConfig
from s3t.refdata.calendar import ExchangeCalendar
from s3t.store.settings import get_setting, set_setting
from s3t.store.state import StateStore
from s3t.store.tickets import (
    SavedRow,
    TicketRow,
    add_ticket,
    delete_saved,
    delete_ticket,
    get_saved,
    get_ticket,
    list_saved,
    list_tickets,
    replace_ticket,
    save_ticket,
)
from s3t.system.pool import Pool

READY_WAIT_S = 5.0
"""How long a question about a ticket (a grid, a probability below a price, a save, a tool's
evaluation) waits until the ticket can be valued, counted from when the service began to hold
the ticket: the question itself began it where no window shows the ticket. Until 2026-12-19 the
wait was for the first evaluation, which comes with the chain's first words and before the
ticket's quotes: 24 grids of 24 of tickets that no window shows were refused over REST."""
LOG_EVERY = 100
LONGEST_SYMBOL = 32
KEPT_SYMBOLS = 500
"""The symbols whose ticket selected last is kept, a source; the oldest choice goes first (decided
2026-12-20, WP-1.8, part 3b, detail g)."""
DAYS = 365.0  # the day count of s3t.pricing.forward

_NY = ZoneInfo("America/New_York")
_QUOTE = EventType.QUOTE

LOG = logging.getLogger(__name__)


def rules_of(settings: ReplicaConfig) -> Rules:
    """The rules of the platform mode as the settings state them."""
    return Rules(
        rate=settings.rate,
        paths=settings.paths,
        seed=settings.seed,
        target=settings.profit_target,
        tail=settings.tail,
        cvar_start=settings.cvar_start,
    )


class TicketUnknown(Exception):
    """There is no such ticket or saved copy here: the message says which."""


class TicketConflict(Exception):
    """The ticket was changed since the revision that the edit was made from."""

    def __init__(self, current: int) -> None:
        super().__init__(f"the ticket is at revision {current} now")
        self.current = current


@dataclass(frozen=True)
class GridBounds:
    """What a question of a P/L grid, and of the probability below a price, may ask at the
    most (``[ticket]``; PRC-09). They travel with the ticket, so that the page asks within them
    (WP-1.7R, part 2)."""

    prices: int
    """The evenly spaced prices of one question."""
    dates: int
    values: int
    """The values of one grid: its legs that count by its prices by its dates."""


@dataclass(frozen=True)
class Saved:
    """A saved copy."""

    id: str
    underlying: str
    name: str
    body: Body
    saved_at: datetime
    snapshot: dict[str, Any] | None
    """The context at the moment of saving (STO-05); None in a list."""


@dataclass(frozen=True)
class Selection:
    """What the windows follow (API-07)."""

    symbol: str | None
    ticket: str | None
    """The id of a working ticket of that symbol; None for none."""


@dataclass(frozen=True)
class TicketStatus:
    """For the health route (SEC-08)."""

    source: str
    """The mark on the tickets that are stored now."""
    shown: int
    """Tickets that a window shows: each has one evaluation."""
    subscribers: int
    evaluations: int
    evaluate_ms_median: float | None
    evaluate_ms_max: float | None
    """Of the last evaluations, wall time on the event loop."""
    grids: int
    grid_ms_median: float | None
    grid_ms_max: float | None
    """Of the last grids, wall time of the call with its gathering (PRF-01)."""
    errors: int
    """Unexpected errors of an evaluation. Each is logged, the first and then every hundredth."""
    simulations: int = 0
    """Runs of the replica's simulation that gave their numbers (WP-1.4)."""
    simulations_under_way: int = 0
    """Handed to the pool, or waiting for the one before: one runs at a time."""
    simulation_failures: int = 0
    simulations_dropped: int = 0
    """Runs whose ticket had a new revision when they ended."""
    simulation_ms_last: float | None = None
    """Of the last run, wall time in its worker."""
    simulation_cpu_ms_last: float | None = None
    simulation_took_ms_last: float | None = None
    """Of the last run, from handing it to the pool until its numbers were back."""
    simulated_at: datetime | None = None
    """UTC, the time of the data of the last run."""
    model_failures: int = 0
    """Errors of a probability model that an evaluation kept on that model's numbers (the rule
    of the evaluation, WP-1.5R): of the process, every ticket and both models. The status of the
    app says the same figure."""


class _Following:
    """One chain view of a ticket that is shown, and what it said last."""

    def __init__(self, view: ChainView) -> None:
        self.view = view
        self.infos: dict[int, ExpirationInfo] = {}
        self.rows: dict[tuple[str, float], Row] = {}
        self.head: Head | None = None
        self.notes: tuple[str, ...] = ()
        self.first = False
        """Its snapshot has come."""
        self.task: asyncio.Task[None] | None = None


class _Shown:
    """A ticket that at least one window shows."""

    def __init__(self, ticket: Ticket, since: datetime) -> None:
        self.ticket = ticket
        self.since = since
        """When the service began to hold the ticket: a question waits for its quotes from
        here (``READY_WAIT_S``)."""
        self.following: list[_Following] = []
        self.asked: Asked | None = None
        """What its chain view asks: its own contracts and the expirations in use."""
        self.dated: tuple[str, ...] = ()
        """The expirations around the date that a question was about last (PRB-15)."""
        self.dated_until: datetime | None = None
        """Until when they stay in use, unless the question comes again."""
        self.lapse: asyncio.Task[None] | None = None
        self.security: Security | None = None
        self.evaluation: Evaluation | None = None
        self.context: Context | None = None
        self.number = 0
        """Rises with every evaluation."""
        self.users = 0
        self.gone = False
        """The ticket was deleted."""
        self.changed = asyncio.Event()
        self.waiters: set[asyncio.Event] = set()
        self.tasks: list[asyncio.Task[None]] = []
        # The replica's simulation (WP-1.4), for a ticket that a window shows:
        self.simulated = False
        """A window shows the ticket: its simulation runs."""
        self.base: tuple[Probability, ...] = ()
        """The numbers of the last evaluation as it gave them, before a run is put in."""
        self.outcome: Outcome | None = None
        """The last run of the simulation."""
        self.run_of: tuple[object, ...] | None = None
        """What the last run that was started hung on."""
        self.looked: int | None = None
        """The revision the simulation looked at last."""
        self.ready = False
        """The last evaluation had everything a run needs."""
        self.wake = asyncio.Event()
        self.alarm: asyncio.Task[None] | None = None
        """Evaluates the ticket again at the next last trading instant of an expiration of its
        legs: from then on its numbers say that their quotes no longer trade (2026-12-08)."""
        self.alarm_at: datetime | None = None

    def tell(self) -> None:
        for waiter in self.waiters:
            waiter.set()


class TicketView:
    """One window's hold on a ticket. Close it when the window goes."""

    def __init__(self, service: "TicketService", shown: _Shown) -> None:
        self._service, self._shown = service, shown
        self._seen = 0
        self._event = asyncio.Event()
        self._closed = False
        shown.waiters.add(self._event)

    async def ready(self, seconds: float | None = None) -> bool:
        """Wait for the first evaluation; with ``seconds``, at most that long. Whether it is
        there. Raises :class:`TicketUnknown` when the ticket was deleted meanwhile."""
        shown = self._shown
        waited = 0.0
        while shown.evaluation is None and not shown.gone and not self._closed:
            if seconds is not None and waited >= seconds:
                return False
            self._event.clear()
            if shown.evaluation is None and not shown.gone:
                await self._service._wait(self._event, 0.25)
            waited += 0.25
        if shown.gone:
            raise TicketUnknown("the ticket was deleted")
        return shown.evaluation is not None

    def snapshot(self) -> Evaluation:
        """The latest evaluation. Call it after :meth:`ready`."""
        shown = self._shown
        if shown.evaluation is None:
            raise RuntimeError("the ticket has no evaluation yet")
        self._seen = shown.number
        return shown.evaluation

    async def next(self) -> Evaluation:
        """The next evaluation after the one taken last. Raises :class:`TicketUnknown` when the
        ticket was deleted."""
        shown = self._shown
        while True:
            if self._closed:
                raise RuntimeError("the view is closed")
            if shown.gone:
                raise TicketUnknown("the ticket was deleted")
            if shown.evaluation is not None and shown.number != self._seen:
                return self.snapshot()
            self._event.clear()
            if shown.number == self._seen and not shown.gone:
                await self._event.wait()

    def close(self) -> None:
        if not self._closed:
            self._closed = True
            self._shown.waiters.discard(self._event)
            self._event.set()
            self._service._release(self._shown)


class TicketService:
    def __init__(
        self,
        config: TicketConfig,
        *,
        source: str,
        store: StateStore,
        chain: ChainService,
        market: MarketState,
        instruments: Instruments,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        sleep: Sleep = asyncio.sleep,
        pool: Pool | None = None,
        replica: ReplicaConfig | None = None,
        implied: ImpliedConfig | None = None,
        calendar: ExchangeCalendar | None = None,
        known: Callable[[str], Awaitable[None]] | None = None,
    ) -> None:
        """``known`` raises for a symbol that cannot be chosen for the windows to follow
        (``s3t.analysis.symbols.Symbols.check``); without it every symbol is taken."""
        self._known = known
        self._config, self._source, self._store, self._chain = config, source, store, chain
        self._pool, self._replica = pool, replica
        self._rules = None if replica is None else rules_of(replica)
        """The rules of the platform mode; None: a ticket has none of the platform's numbers."""
        self._tail = None if implied is None else implied.tail
        """The tail of the market-implied CVaR; None: a ticket has no market-implied numbers."""
        self._calendar = calendar
        """For the open of the session under way; None: no number is marked for old figures."""
        self._one_run = asyncio.Lock()
        self._simulations = self._simulating = self._simulation_failures = 0
        self._simulations_dropped = 0
        self._last_run: tuple[float, float, float, datetime] | None = None
        """Of the last run: worker wall and CPU seconds, seconds there and back, its time."""
        self._market, self._instruments = market, instruments
        self._now, self._sleep = now, sleep
        self._margin = MarginConfig.from_broker(config.margin)
        self._shown: dict[str, _Shown] = {}
        self._styles: dict[tuple[str, str], bool | None] = {}
        self._tasks: set[asyncio.Task[None]] = set()
        self._closed = False
        self._selection: Selection | None = None
        self._last: dict[str, str] | None = None
        """The ticket selected last for each symbol, the oldest choice first; None until read."""
        self._selection_number = 0
        self._selection_waiters: set[asyncio.Event] = set()
        self._evaluations = self._grids = self._errors = 0
        self.evaluate_timings: deque[tuple[float, float]] = deque(maxlen=2000)
        """Per evaluation: the wall and the CPU seconds on the event loop."""
        self.grid_timings: deque[tuple[int, float, float]] = deque(maxlen=2000)
        self.below_timings: deque[tuple[int, float, float]] = deque(maxlen=2000)
        """Values, wall and CPU seconds of each answer to a question of PRB-15."""
        """Per grid: its cells (legs by dates by prices), the wall and the CPU seconds."""

    def __repr__(self) -> str:
        return f"TicketService({len(self._shown)} shown)"

    @property
    def selection_key(self) -> str:
        return f"selection.{self._source}"

    @property
    def last_key(self) -> str:
        """The setting of the ticket selected last for each symbol: ``[symbol, ticket]`` pairs."""
        return f"selection.{self._source}.last"

    # ------------------------------------------------------------------ the records

    async def create(self, underlying: str, body: Body | None = None) -> Ticket:
        """A new working ticket. Raises :class:`TicketInvalid`."""
        if not underlying or len(underlying) > LONGEST_SYMBOL or underlying != underlying.strip():
            raise TicketInvalid("not a symbol")
        checked = await self._checked(underlying, body or Body())
        ticket_id, at, doc = secrets.token_hex(6), self._now(), to_json(checked)
        row = await self._store.write(
            lambda conn: add_ticket(conn, ticket_id, self._source, underlying, doc, at)
        )
        return _ticket(row)

    async def get(self, ticket_id: str) -> Ticket:
        """Raises :class:`TicketUnknown`: there is none, or it is of another source."""
        row = await self._store.read(lambda conn: get_ticket(conn, ticket_id))
        if row is None:
            raise TicketUnknown("there is no such ticket")
        self._same_source(row.source)
        return _ticket(row)

    async def replace(self, ticket_id: str, revision: int, body: Body) -> Ticket:
        """Put a new body in place of the one of this revision. Raises :class:`TicketInvalid`,
        :class:`TicketUnknown` and :class:`TicketConflict`."""
        check(body, self._config.most_legs)  # what is no ticket at all is said first
        checked = await self._checked((await self.get(ticket_id)).underlying, body)
        doc, at = to_json(checked), self._now()
        row = await self._store.write(
            lambda conn: replace_ticket(conn, ticket_id, revision, doc, at)
        )
        if row is None:
            raise TicketConflict((await self.get(ticket_id)).revision)
        ticket = _ticket(row)
        shown = self._shown.get(ticket_id)
        if shown is not None:
            shown.ticket = ticket
            self._follow(shown)
            shown.changed.set()
        return ticket

    async def delete(self, ticket_id: str) -> None:
        """Raises :class:`TicketUnknown`."""
        underlying = (await self.get(ticket_id)).underlying
        await self._store.write(lambda conn: delete_ticket(conn, ticket_id))
        last = await self._kept()
        if last.get(underlying) == ticket_id:
            del last[underlying]
            pairs, at = self._pairs(), self._now()
            await self._store.write(lambda conn: set_setting(conn, self.last_key, pairs, at))
        shown = self._shown.get(ticket_id)
        if shown is not None:
            shown.gone = True
            shown.tell()
        selection = await self.selection()
        if selection.ticket == ticket_id:
            await self._set_selection(Selection(selection.symbol, None))

    async def working(self, underlying: str) -> list[Ticket]:
        """The working tickets of an underlying, the one changed last first."""
        rows = await self._store.read(lambda conn: list_tickets(conn, self._source, underlying))
        return [_ticket(row) for row in rows]

    async def save(self, ticket_id: str) -> Saved:
        """Keep a copy of the ticket under its name, with the context of this moment (STO-05,
        WB-09). A copy of the same name is replaced. Raises :class:`TicketUnknown` and
        :class:`TicketInvalid` (an empty ticket). A ticket whose legs all do not count is
        saved: its record has legs (decided 2026-12-09)."""
        if not (await self.get(ticket_id)).body.legs:
            raise TicketInvalid("an empty ticket is not saved")
        view = await self.open(ticket_id)
        try:
            # With the quotes of its legs, where they come in time: a save of a ticket that no
            # window shows kept legs without a price (WP-1.8, part 2). It is never refused for
            # them.
            await self._valued(view)
            shown = view._shown
            # The context of now: the last evaluation may be of before the quotes.
            self._evaluate(shown)
            ticket, evaluation, context = shown.ticket, shown.evaluation, shown.context
            assert evaluation is not None and context is not None
        finally:
            view.close()
        # The generated name is of the legs that count, as the evaluation has it.
        name = ticket.body.name or generated_name(
            ticket.underlying, ticket.body.counted, context.today
        )
        doc, context_doc, at = to_json(ticket.body), snapshot(evaluation, context), self._now()
        saved_id = secrets.token_hex(6)
        row = await self._store.write(
            lambda conn: save_ticket(
                conn, saved_id, self._source, ticket.underlying, name, doc, context_doc, at
            )
        )
        return _saved(row)

    async def saved(self, underlying: str) -> list[Saved]:
        """The saved copies of an underlying, the newest first, without their snapshots."""
        rows = await self._store.read(lambda conn: list_saved(conn, self._source, underlying))
        return [_saved(row) for row in rows]

    async def saved_copy(self, saved_id: str) -> Saved:
        """One saved copy with its snapshot. Raises :class:`TicketUnknown`."""
        row = await self._store.read(lambda conn: get_saved(conn, saved_id))
        if row is None:
            raise TicketUnknown("there is no such saved ticket")
        self._same_source(row.source)
        return _saved(row)

    async def load(self, ticket_id: str, revision: int, saved_id: str) -> Ticket:
        """Put the body of a saved copy in place of a working ticket's. Raises
        :class:`TicketUnknown`, :class:`TicketInvalid` (another underlying) and
        :class:`TicketConflict`."""
        copy = await self.saved_copy(saved_id)
        ticket = await self.get(ticket_id)
        if copy.underlying != ticket.underlying:
            raise TicketInvalid(f"the saved ticket is of {copy.underlying}")
        return await self.replace(ticket_id, revision, copy.body)

    async def delete_saved(self, saved_id: str) -> None:
        """Raises :class:`TicketUnknown`."""
        await self.saved_copy(saved_id)
        await self._store.write(lambda conn: delete_saved(conn, saved_id))

    async def _checked(self, underlying: str, body: Body) -> Body:
        """The body as it is stored. Raises :class:`TicketInvalid`, and :class:`NotValued` when
        the broker cannot say now what the underlying is.

        An index has no shares, so a stock leg on one is refused (2026-11-28, WP-1.3R; it was
        valued as shares at the index level). The broker is asked only for a body with a stock
        leg, also one at zero or left out: an index has none to step or to leave out. A symbol
        that the broker does not know is left to the evaluation, as before."""
        checked = check(body, self._config.most_legs)
        if any(leg.stock for leg in checked.legs):
            try:
                security = await self._instruments.security(underlying)
            except (NotFound, ForbiddenCall):
                return checked
            except BrokerError:
                raise NotValued(
                    f"a stock leg of {underlying} cannot be checked now: the broker did not say "
                    "what the underlying is"
                ) from None
            if security.kind == "index":
                raise TicketInvalid(
                    f"an index has no shares: a stock leg of {underlying} is refused"
                )
        return checked

    def _same_source(self, source: str) -> None:
        if source != self._source:
            raise TicketUnknown(
                f"a ticket of the {source} broker's data; the backend runs on {self._source} now"
            )

    # ------------------------------------------------------------------ a ticket that is shown

    async def open(self, ticket_id: str, *, simulate: bool = False) -> TicketView:
        """A hold on a ticket: it is evaluated while one is held. With ``simulate`` the
        replica's simulation runs for it too, as long as the ticket is held by anyone: a window
        asks for that, a save, a grid and a tool's question do not. Raises
        :class:`TicketUnknown`."""
        if self._closed:
            raise RuntimeError("the ticket service is closed")
        ticket = await self.get(ticket_id)
        shown = self._shown.get(ticket_id)
        if shown is None:
            shown = self._shown[ticket_id] = _Shown(ticket, self._now())
            shown.tasks.append(self._start(self._run(shown), f"ticket:{ticket_id}"))
            shown.tasks.append(self._start(self._facts(shown), f"ticket-facts:{ticket_id}"))
            self._follow(shown)
        if simulate and not shown.simulated and self._rules is not None and self._pool is not None:
            shown.simulated = True
            shown.tasks.append(self._start(self._simulate(shown), f"ticket-replica:{ticket_id}"))
        shown.users += 1
        return TicketView(self, shown)

    async def evaluation(self, ticket_id: str) -> Evaluation:
        """The ticket evaluated now, for a caller that shows nothing (an MCP tool later). It
        waits a few seconds for the first values. Raises :class:`TicketUnknown` and
        :class:`NotValued`."""
        view = await self.open(ticket_id)
        try:
            if not await self._valued(view):
                raise NotValued("the ticket has no values yet")
            return view.snapshot()
        finally:
            view.close()

    async def _valued(self, view: TicketView) -> bool:
        """Wait until the ticket of a question can be valued: every leg that counts has its
        price and its IV, and every expiration its forward (``not_valued``). At most
        ``READY_WAIT_S``, counted from when the service began to hold the ticket (decided
        2026-12-19, decision 10 of the scope of WP-1.8, and the plan of its part 2): so a
        question about a ticket that no window shows waits for the quotes it has just asked for,
        and one about a ticket that a window has shown for longer is answered at once, with the
        reason where it cannot be valued, as before. A page asks again at every evaluation: a
        wait from each question would hold a request open for the whole time.

        Whether the ticket has an evaluation. What is still missing then is said by the
        caller's own call. Raises :class:`TicketUnknown` when the ticket is deleted meanwhile:
        nothing waits for a ticket that is gone."""
        shown = view._shown
        while True:
            if shown.gone:
                raise TicketUnknown("the ticket was deleted")
            if view._closed:
                return shown.evaluation is not None
            if shown.evaluation is not None:
                missing = not_valued(shown.ticket, self._context(shown))
                if missing is None or missing.final:
                    return True
            left = READY_WAIT_S - (self._now() - shown.since).total_seconds()
            if left <= 0:
                return shown.evaluation is not None
            view._event.clear()
            if not shown.gone:
                await self._wait(view._event, min(left, 0.25))

    @property
    def grid_bounds(self) -> GridBounds:
        """The bounds that :meth:`grid` and :meth:`below` check a question against."""
        config = self._config
        return GridBounds(config.grid_prices, config.grid_dates, config.grid_values)

    async def grid(self, ticket_id: str, request: GridRequest) -> Grid:
        """The P/L over price and date (PRC-09, PRB-12, PRF-01). Raises :class:`TicketUnknown`,
        :class:`TicketInvalid` (the request) and :class:`NotValued`."""
        check_grid(request, self._config.grid_prices, self._config.grid_dates)
        view = await self.open(ticket_id)
        try:
            shown = view._shown
            most = self._config.grid_values
            # The legs of the grid are those that count. The prices are the evenly spaced
            # ones: the strikes that it adds when asked come on top, one a leg at the most.
            if len(shown.ticket.body.counted) * request.prices * request.dates > most:
                raise TicketInvalid(
                    f"a grid has at most {most:,} values: its legs by its prices by its dates"
                )
            if not await self._valued(view):
                raise NotValued("the ticket has no values yet")
            started, used = time.perf_counter(), time.thread_time()
            found = grid(shown.ticket, self._context(shown), request)
            took, cpu = time.perf_counter() - started, time.thread_time() - used
        finally:
            view.close()
        cells = len(shown.ticket.body.counted) * len(found.instants) * len(found.prices)
        self.grid_timings.append((cells, took, cpu))
        self._grids += 1
        return found

    async def below(self, ticket_id: str, request: BelowRequest) -> Below:
        """The probability that the underlying is below each of some prices, at an expiration
        of the ticket and at dates before it (PRB-15). On the event loop: closed forms of the
        smile. Raises :class:`TicketUnknown`, :class:`TicketInvalid` and :class:`NotValued`."""
        check_below(request, self._config.grid_prices, self._config.grid_dates)
        view = await self.open(ticket_id)
        try:
            shown = view._shown
            if not await self._valued(view):
                raise NotValued("the ticket has no values yet")
            started, used = time.perf_counter(), time.thread_time()
            chain = shown.following[0].view if shown.following else None

            def dated(when: datetime) -> Any:
                return None if chain is None else chain.dated(when)

            # The expirations of the legs that count: the first of them is the one asked at
            # without a name, and the date in use lies before that one.
            ticket, context = counted(shown.ticket, self._context(shown))
            if request.model == IMPLIED_MODEL:
                key = request.expiration or min(context.expiries, key=expiration_date, default=None)
                expiry = None if key is None else context.expiries.get(key)
                self._date(shown, shown_date(context, expiry, request))
            found = below(ticket, context, request, dated, self._rules)
            took, cpu = time.perf_counter() - started, time.thread_time() - used
        finally:
            view.close()
        self.below_timings.append((len(found.prices) * len(found.columns), took, cpu))
        return found

    def status(self) -> TicketStatus:
        evaluate_ms = sorted(wall * 1000 for wall, _ in self.evaluate_timings)
        grid_ms = sorted(wall * 1000 for _, wall, _ in self.grid_timings)
        last = self._last_run
        return TicketStatus(
            source=self._source,
            shown=len(self._shown),
            subscribers=sum(s.users for s in self._shown.values()),
            evaluations=self._evaluations,
            evaluate_ms_median=_median(evaluate_ms),
            evaluate_ms_max=round(evaluate_ms[-1], 3) if evaluate_ms else None,
            grids=self._grids,
            grid_ms_median=_median(grid_ms),
            grid_ms_max=round(grid_ms[-1], 3) if grid_ms else None,
            errors=self._errors,
            simulations=self._simulations,
            simulations_under_way=self._simulating,
            simulation_failures=self._simulation_failures,
            simulations_dropped=self._simulations_dropped,
            simulation_ms_last=None if last is None else round(last[0] * 1000, 3),
            simulation_cpu_ms_last=None if last is None else round(last[1] * 1000, 3),
            simulation_took_ms_last=None if last is None else round(last[2] * 1000, 3),
            simulated_at=None if last is None else last[3],
            model_failures=model_failures(),
        )

    async def aclose(self) -> None:
        self._closed = True
        for shown in list(self._shown.values()):
            shown.gone = True
            shown.tell()
            self._drop(shown)
        for task in list(self._tasks):
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)

    # ------------------------------------------------------------------ the selection

    async def read_selection(self) -> None:
        """Read the selection and the map of the ticket selected last for each symbol, when the
        backend starts (2026-12-23, WP-1.8R). Until then the first readers read them: two
        selections at the same moment after a start, as two restored windows make them, each
        read the map, and the second put its own in place of the one the first had changed
        (the review of that day)."""
        await self.selection()
        await self._kept()

    async def selection(self) -> Selection:
        if self._selection is None:
            doc = await self._store.read(lambda conn: get_setting(conn, self.selection_key))
            found = doc if isinstance(doc, dict) else {}
            if self._selection is None:  # not set while the store was read
                self._selection = Selection(found.get("symbol"), found.get("ticket"))
        return self._selection

    async def select(self, symbol: str | None, ticket_id: str | None) -> Selection:
        """Set what the windows follow. With a ticket the symbol is its underlying; without one,
        the ticket selected last for the symbol, where it is still there. A symbol without a
        ticket is a person's choice of it: what the registry kept of the broker's "not found"
        for it is dropped, and its chain reads again where that had ended. Raises
        :class:`TicketUnknown` and :class:`TicketInvalid`; for a symbol without a ticket also
        what the check of the symbols raises (``SymbolUnknown``, ``SymbolUnasked``): nothing is
        set then, and nobody is told."""
        if ticket_id is not None:
            ticket = await self.get(ticket_id)
            if symbol is not None and symbol != ticket.underlying:
                raise TicketInvalid(f"the ticket is of {ticket.underlying}")
            symbol = ticket.underlying
        if symbol is not None and (
            not symbol or len(symbol) > LONGEST_SYMBOL or symbol != symbol.strip()
        ):
            raise TicketInvalid("not a symbol")
        # The symbol that is followed already moves nothing, and a ticket's is the ticket's.
        chosen = ticket_id is None and symbol is not None
        if chosen:
            # A person's choice drops every "not found" that is kept for the symbol, also for
            # the one that is followed already and for one that was opened before: its chain
            # may be the one that says "unknown" (decided 2026-12-23, owner; WP-1.8R).
            assert symbol is not None
            self._instruments.forget_unknown(symbol)
            self._chain.again(symbol)
        if chosen and self._known is not None and symbol != (await self.selection()).symbol:
            assert symbol is not None
            await self._known(symbol)
        if chosen:
            assert symbol is not None
            ticket_id = await self._last_of(symbol)
        return await self._set_selection(Selection(symbol, ticket_id))

    async def _kept(self) -> dict[str, str]:
        if self._last is None:
            doc = await self._store.read(lambda conn: get_setting(conn, self.last_key))
            pairs = doc if isinstance(doc, list) else []
            if self._last is None:
                # Not read by another one meanwhile: there is one map, and a second reader
                # must not put its own in place of one that was changed since.
                self._last = {
                    p[0]: p[1]
                    for p in pairs
                    if isinstance(p, list) and len(p) == 2 and all(isinstance(v, str) for v in p)
                }
        return self._last

    def _pairs(self) -> list[list[str]]:
        return [[symbol, ticket] for symbol, ticket in (self._last or {}).items()]

    async def _last_of(self, symbol: str) -> str | None:
        """The ticket selected last for a symbol, where it is still there and of this source."""
        ticket_id = (await self._kept()).get(symbol)
        if ticket_id is None:
            return None
        try:
            ticket = await self.get(ticket_id)
        except TicketUnknown:
            return None
        return ticket_id if ticket.underlying == symbol else None

    async def _set_selection(self, selection: Selection) -> Selection:
        doc, at = {"symbol": selection.symbol, "ticket": selection.ticket}, self._now()
        pairs: list[list[str]] | None = None
        if selection.symbol is not None and selection.ticket is not None:
            last = await self._kept()
            # The newest choice last; the oldest goes first.
            last.pop(selection.symbol, None)
            last[selection.symbol] = selection.ticket
            while len(last) > KEPT_SYMBOLS:
                del last[next(iter(last))]
            pairs = self._pairs()

        def write(conn: Any) -> None:
            set_setting(conn, self.selection_key, doc, at)
            if pairs is not None:
                set_setting(conn, self.last_key, pairs, at)

        await self._store.write(write)
        if selection != self._selection:
            self._selection = selection
            self._selection_number += 1
            for waiter in self._selection_waiters:
                waiter.set()
        return selection

    async def selection_after(self, number: int | None) -> tuple[int, Selection]:
        """The selection and its number: at once when ``number`` is None or not the current
        one, else when it changes."""
        selection = await self.selection()
        event = asyncio.Event()
        self._selection_waiters.add(event)
        try:
            while number == self._selection_number:
                event.clear()
                if number == self._selection_number:
                    await event.wait()
        finally:
            self._selection_waiters.discard(event)
        selection = self._selection or selection
        return self._selection_number, selection

    # ------------------------------------------------------------------ inside

    def _start(self, work: Coroutine[Any, Any, None], name: str) -> asyncio.Task[None]:
        task = asyncio.create_task(work, name=name)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return task

    async def _wait(self, event: asyncio.Event, seconds: float) -> None:
        """Until the event is set or the time is over, on the service's clock."""
        if event.is_set():
            return
        timer = asyncio.ensure_future(self._sleep(seconds))
        woken = asyncio.ensure_future(event.wait())
        try:
            await asyncio.wait({timer, woken}, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for task in (timer, woken):
                task.cancel()
            await asyncio.gather(timer, woken, return_exceptions=True)

    def _release(self, shown: _Shown) -> None:
        shown.users -= 1
        if shown.users <= 0 and self._shown.get(shown.ticket.id) is shown:
            self._drop(shown)

    def _drop(self, shown: _Shown) -> None:
        self._shown.pop(shown.ticket.id, None)
        for following in shown.following:
            self._unfollow(following)
        shown.following = []
        for task in shown.tasks:
            task.cancel()
        alarm, shown.alarm, shown.alarm_at = shown.alarm, None, None
        if alarm is not None:
            alarm.cancel()
        lapse, shown.lapse = shown.lapse, None
        if lapse is not None and lapse is not asyncio.current_task():
            lapse.cancel()

    def _unfollow(self, following: _Following) -> None:
        if following.task is not None:
            following.task.cancel()
        following.view.close()

    def _follow(self, shown: _Shown) -> None:
        """Hold the chain view of the ticket's option legs, and say what it needs (WP-1.4D,
        part 2): the ticket's own contracts, one quote each and the broker's Greeks where the
        replica of the platform is configured, which reads the broker's IV of a leg; a smile of
        the expirations its legs are in; and a smile of the expirations around the date that a
        question was about. Until 2026-12-03 it held a window of one strike a leg, which asked
        the call and the put with their summary and trade, and any view brought the whole
        surface."""
        ticket = shown.ticket
        options = [
            leg for leg in ticket.body.legs if leg.expiration is not None and leg.strike is not None
        ]
        contracts = {
            Contract(leg.expiration or "", leg.strike or 0.0, leg.right or "call")
            for leg in options
        }
        legs = sorted(contracts, key=lambda c: (c.expiration, c.strike, c.right))
        asked = Asked(
            legs=tuple(legs),
            leg_greeks=self._rules is not None,
            smiles=tuple(sorted({c.expiration for c in legs})),
            dated=shown.dated,
        )
        if asked == shown.asked:
            return
        shown.asked = asked
        if shown.following:
            following = shown.following[0]
            try:
                following.view.change(asked)
            except (RuntimeError, WindowRefused) as e:  # not with the contracts of a ticket
                LOG.warning("ticket: a chain view was refused: %s", e)
                return
            wanted = {(c.expiration, c.strike) for c in legs}
            following.rows = {k: row for k, row in following.rows.items() if k in wanted}
            shown.changed.set()
            return
        try:
            view = self._chain.open(ticket.underlying, asked)
        except WindowRefused as e:  # not with the contracts of a ticket
            LOG.warning("ticket: a chain view was refused: %s", e)
            return
        following = _Following(view)
        following.task = self._start(self._take(shown, following), f"ticket-chain:{ticket.id}")
        shown.following.append(following)

    def _date(self, shown: _Shown, when: datetime | None) -> None:
        """A question was about this date before the expiration: the expirations around it are
        in use from now on, in place of those of the date before, until the question has not
        come again for ``[ticket] dated_s``. The ticket stays shown that long."""
        if when is None or not shown.following:
            return
        shown.dated = shown.following[0].view.around(when)
        shown.dated_until = self._now() + timedelta(seconds=self._config.dated_s)
        self._follow(shown)
        if shown.lapse is None:
            shown.users += 1
            shown.lapse = self._start(self._lapse(shown), f"ticket-date:{shown.ticket.id}")

    async def _lapse(self, shown: _Shown) -> None:
        try:
            while shown.dated_until is not None:
                left = (shown.dated_until - self._now()).total_seconds()
                if left <= 0:
                    break
                await self._sleep(left)
            shown.dated, shown.dated_until, shown.lapse = (), None, None
            if not shown.gone and self._shown.get(shown.ticket.id) is shown:
                self._follow(shown)
        finally:
            if shown.lapse is asyncio.current_task():
                shown.lapse = None
            self._release(shown)

    async def _take(self, shown: _Shown, following: _Following) -> None:
        view = following.view
        try:
            await view.ready()
            self._apply(following, view.snapshot())
            following.first = True
            shown.changed.set()
            while True:
                self._apply(following, await view.next())
                shown.changed.set()
        except (RuntimeError, WindowRefused):  # the view was closed, here or by the chain service
            return

    @staticmethod
    def _apply(following: _Following, part: Part) -> None:
        if part.snapshot:
            following.infos, following.rows = {}, {}
        for index, info in part.expirations:
            following.infos[index] = info
        for row in part.rows:
            info = following.infos.get(row.expiration)
            if info is not None:
                following.rows[(info.key, row.strike)] = row
        if part.head is not None:
            following.head = part.head
        if part.notes is not None:
            following.notes = tuple(f"{n.subject}: {n.text}" for n in part.notes)

    async def _facts(self, shown: _Shown) -> None:
        """What the broker's documents say beside the chain: the security, for the quote of a
        stock leg, and the exercise style of each root (PRC-10). Asked once per root."""
        underlying = shown.ticket.underlying
        while not self._closed:
            try:
                if shown.security is None:
                    shown.security = await self._instruments.security(underlying)
                    shown.changed.set()
                roots = {
                    leg.expiration.rsplit(":", 1)[0]
                    for leg in shown.ticket.body.legs
                    if leg.expiration is not None
                }
                missing = [r for r in sorted(roots) if (underlying, r) not in self._styles]
                if missing:
                    chain = await self._instruments.chain(underlying)
                    for root in missing:
                        style = await self._instruments.exercise(chain, root)
                        self._styles[(underlying, root)] = (
                            None if style is None else style == "american"
                        )
                    shown.changed.set()
            except BrokerError:
                pass  # tried again below; the evaluation says what it does not know
            await self._sleep(5.0)

    async def _run(self, shown: _Shown) -> None:
        while True:
            await shown.changed.wait()
            shown.changed.clear()
            if not shown.following or not all(f.first for f in shown.following):
                continue  # until every view has said what it holds
            try:
                self._evaluate(shown)
            except Exception:
                self._errors += 1
                if self._errors % LOG_EVERY == 1:
                    LOG.exception(
                        "ticket: an evaluation of %s failed (%d so far)",
                        shown.ticket.id,
                        self._errors,
                    )
                continue
            shown.tell()

    def _evaluate(self, shown: _Shown) -> None:
        started, used = time.perf_counter(), time.thread_time()
        context = self._context(shown)
        found = evaluate(
            shown.ticket, context, self._margin, replica=self._rules, implied=self._tail
        )
        shown.base = found.probabilities
        shown.evaluation = self._with_run(shown, found, context)
        shown.context = context
        self._set_alarm(shown, context)
        shown.number += 1
        self.evaluate_timings.append((time.perf_counter() - started, time.thread_time() - used))
        self._evaluations += 1
        # The simulation is woken, not run: at the first values of a revision, and when a run
        # became possible (the broker's IV of a leg came). Otherwise it keeps its own cadence.
        ready = any(p.model == MODEL and p.reason == NOT_YET for p in found.probabilities)
        new = shown.looked != shown.ticket.revision
        if shown.simulated and (new or (ready and not shown.ready)):
            shown.wake.set()
        shown.ready = ready

    def _with_run(self, shown: _Shown, found: Evaluation, context: Context | None) -> Evaluation:
        """The evaluation with the last run of the simulation in its numbers. They say what the
        evaluation's say of quotes that no longer trade, at the time of ``context``."""
        if self._rules is None or shown.outcome is None:
            return found
        said = () if context is None else stopped_of(found.ticket, context)
        numbers = with_run(
            shown.base, shown.outcome, found.ticket.revision, self._rules, found.payoff, said
        )
        return found if numbers == found.probabilities else replace(found, probabilities=numbers)

    def _set_alarm(self, shown: _Shown, context: Context) -> None:
        """Evaluate the ticket again at the next last trading instant of an expiration of its
        legs that lies ahead (2026-12-08): the market may not move after it, and the numbers
        say from that instant on that their quotes no longer trade. Of the legs that count: no
        number speaks of another expiration."""
        _, context = counted(shown.ticket, context)
        ahead = [
            x.stops_trading_at
            for x in context.expiries.values()
            if x.stops_trading_at is not None and x.stops_trading_at > context.at and not x.settled
        ]
        when = min(ahead, default=None)
        if when == shown.alarm_at and (shown.alarm is None or not shown.alarm.done()):
            return
        if shown.alarm is not None:
            shown.alarm.cancel()
        shown.alarm, shown.alarm_at = None, when
        if when is not None:
            shown.alarm = self._start(self._ring(shown, when), f"ticket-stops:{shown.ticket.id}")

    async def _ring(self, shown: _Shown, when: datetime) -> None:
        await self._sleep(max((when - self._market.now()).total_seconds(), 0.0))
        shown.changed.set()

    async def _simulate(self, shown: _Shown) -> None:
        """The replica's simulation of a ticket that a window shows, on its own cadence
        (WP-1.4): in the process pool, never on the event loop. It runs at once at the first
        values of a revision, then at most every ``[replica] refresh_s``, and only when what a
        run hangs on has changed (``s3t.analysis.replica.signature``). One run at a time for the
        whole service: the pool is shared with the surface fits. A run whose ticket has a new
        revision when it ends is dropped, and the new revision runs at once."""
        rules, settings, pool = self._rules, self._replica, self._pool
        assert rules is not None and settings is not None and pool is not None
        while True:
            await self._wait(shown.wake, settings.refresh_s)
            shown.wake.clear()
            evaluation, context = shown.evaluation, shown.context
            if evaluation is None or context is None:
                continue
            revision = evaluation.ticket.revision
            shown.looked = revision
            found = gather(evaluation.legs, evaluation.totals, context, evaluation.estimated)
            if found.inputs is None or simulation_need(found) is not None:
                continue  # the evaluation says why there is no number
            run_of = (revision, *signature(found.inputs, rules, settings.clock_step_s))
            if run_of == shown.run_of:
                continue  # nothing it hangs on has changed: the numbers stand
            shown.run_of = run_of
            self._simulating += 1
            handed = time.perf_counter()
            try:
                async with self._one_run:
                    result = await pool.run(replica_task.simulate, found.inputs, rules)
            except Exception:
                shown.run_of = None  # tried again at the next turn
                self._simulation_failures += 1
                if self._simulation_failures % LOG_EVERY == 1:
                    LOG.exception(
                        "ticket: a simulation of %s failed (%d so far)",
                        shown.ticket.id,
                        self._simulation_failures,
                    )
                continue
            finally:
                self._simulating -= 1
            if shown.ticket.revision != revision:
                self._simulations_dropped += 1
                shown.wake.set()
                continue
            self._simulations += 1
            took = time.perf_counter() - handed
            self._last_run = (result.wall_s, result.cpu_s, took, found.inputs.now)
            shown.outcome = Outcome(
                revision,
                found.inputs,
                found.iv_at,
                found.estimated,
                found.notes,
                result,
                self._session_open(found.inputs.now),
                found.unchecked,
            )
            current = shown.evaluation
            if current is not None and current.ticket.revision == revision:
                merged = self._with_run(
                    shown, replace(current, probabilities=shown.base), shown.context
                )
                if merged.probabilities != current.probabilities:
                    shown.evaluation = merged
                    shown.number += 1
                    shown.tell()

    def _context(self, shown: _Shown) -> Context:
        """What the chain and the market state say of the ticket's legs now."""
        ticket = shown.ticket
        at = self._market.now()
        today = _today(at)
        head = next((f.head for f in shown.following if f.head is not None), None)
        rows: dict[tuple[str, float], Row] = {}
        infos: dict[str, ExpirationInfo] = {}
        notes: list[str] = []
        for following in shown.following:
            rows.update(following.rows)
            infos.update({info.key: info for info in following.infos.values()})
            notes += [n for n in following.notes if n not in notes]
        view = shown.following[0].view if shown.following else None
        expiries: dict[str, Expiry] = {}
        smiles: dict[str, Any] = {}
        for key in sorted({leg.expiration for leg in ticket.body.legs if leg.expiration}):
            info = infos.get(key)
            pricing = None if view is None else view.pricing(key)
            if info is None or pricing is None:
                continue
            smiles[key] = pricing.smile
            ahead = tuple((d.ex_date, d.amount, d.projected) for d in pricing.dividends)
            expiries[key] = Expiry(
                key=key,
                expiration_date=info.expiration_date,
                settlement=info.settlement,
                settles_at=info.settles_at,
                settled=pricing.settled,
                forward=pricing.forward,
                tau=pricing.tau,
                df=pricing.df,
                proportional=pricing.proportional,
                dividends=tuple(
                    ((d.ex_date - today).days / DAYS, d.amount) for d in pricing.dividends
                ),
                american=self._styles.get((ticket.underlying, info.root)),
                atm_iv=info.atm_iv,
                broker_iv=info.broker_iv,
                expected_move=info.expected_move,
                smile=pricing.smile,
                smile_at=pricing.smile_at,
                smile_why=pricing.smile_why,
                smile_not_live=pricing.smile_not_live,
                smile_old_after_s=pricing.smile_old_after_s,
                ex_dividends=ahead,
                stops_trading_at=info.stops_trading_at,
            )
        spot = math.nan if head is None else head.spot
        spot_received = None if head is None else head.spot_received_at
        quotes = tuple(
            self._stock_quote(shown, spot, spot_received)
            if leg.stock
            else self._option_quote(leg, rows, infos, smiles)
            for leg in ticket.body.legs
        )
        kind = None if head is None else head.kind
        if kind == "index" and any(leg.stock for leg in ticket.body.counted):
            notes.append("a stock leg on an index: an index has no shares")
        return Context(
            at=at,
            today=today,
            kind=kind,
            spot=spot,
            spot_source=NONE if head is None else head.spot_source,
            quotes=quotes,
            expiries=expiries,
            notes=tuple(notes),
            iv_index=None if head is None else head.iv_index,
            iv_at=None if head is None else head.iv_at,
            session_open=self._session_open(at),
            spot_received_at=spot_received,
        )

    def _session_open(self, at: datetime) -> datetime | None:
        """The open of the regular session that is under way at ``at``; None outside one."""
        if self._calendar is None:
            return None
        session = self._calendar.session(_today(at))
        if session is None or not session[0] <= at < session[1]:
            return None
        return session[0]

    def _stock_quote(self, shown: _Shown, spot: float, received: datetime | None) -> Quote:
        bid = ask = math.nan
        security = shown.security
        if security is not None and security.kind != "index":
            stream = [security.stream_symbol]
            bid = self._market.column(_QUOTE, "bid", stream)[0]
            ask = self._market.column(_QUOTE, "ask", stream)[0]
        note = None if math.isfinite(spot) else "no price of the underlying"
        return Quote(
            shown.ticket.underlying,
            1.0,
            bid,
            ask,
            math.nan,
            NONE,
            1.0,
            0.0,
            0.0,
            0.0,
            OWN,
            False,
            note,
            received_at=received,
        )

    @staticmethod
    def _option_quote(
        leg: Leg,
        rows: dict[tuple[str, float], Row],
        infos: dict[str, ExpirationInfo],
        smiles: dict[str, Any],
    ) -> Quote | None:
        assert leg.expiration is not None and leg.strike is not None
        info = infos.get(leg.expiration)
        if info is None:
            return replace(_EMPTY, note="no open expiration of this key")
        row = rows.get((leg.expiration, leg.strike))
        side = None if row is None else (row.call if leg.right == "call" else row.put)
        if side is None:
            return replace(_EMPTY, multiplier=info.multiplier, note="this contract is not listed")
        smile = smiles.get(leg.expiration)
        smile_iv, loose, said = _smile_at(smile, leg.strike, info)
        iv, iv_source = side.iv, side.source
        note = info.note
        if not math.isfinite(iv):
            iv_source = NONE
            if math.isfinite(smile_iv):
                iv, iv_source = smile_iv, SURFACE_LOOSE if loose else SURFACE
                note = note or said
        return Quote(
            symbol=side.symbol,
            multiplier=info.multiplier,
            bid=side.bid,
            ask=side.ask,
            iv=iv,
            iv_source=iv_source,
            delta=side.delta,
            gamma=side.gamma,
            theta=side.theta,
            vega=side.vega,
            greeks_source=side.source,
            stale=side.stale,
            note=note,
            smile_iv=smile_iv,
            smile_loose=loose,
            smile_note=said,
            broker_iv=side.broker_iv,
            received_at=side.received_at,
        )


def _smile_at(smile: Any, strike: float, info: ExpirationInfo) -> tuple[float, bool, str | None]:
    """The IV of the surface's smile at a strike, whether the smile is marked as loose, and what
    is to be said of a value read there: what the chain says of the smile, and that the strike
    lies beyond those the smile was fitted on. NaN without a smile."""
    if smile is None:
        return math.nan, False, None
    marginal = smile.marginal()
    if marginal is None:
        return math.nan, False, None
    found = float(marginal.iv(strike))
    if not (math.isfinite(found) and found > 0):
        return math.nan, False, None
    said = [info.smile_note] if info.smile_note else []
    k = math.log(strike / smile.forward) if smile.forward > 0 else math.nan
    if k < smile.k_min or k > smile.k_max:
        said.append("beyond the fitted strikes")
    return found, bool(smile.loose), "; ".join(said) or None


_EMPTY = Quote(
    None,
    100.0,
    math.nan,
    math.nan,
    math.nan,
    NONE,
    math.nan,
    math.nan,
    math.nan,
    math.nan,
    NONE,
    False,
)


def _today(at: datetime) -> date:
    return at.astimezone(_NY).date()


def _median(ordered: Sequence[float]) -> float | None:
    if not ordered:
        return None
    middle = len(ordered) // 2
    value = ordered[middle] if len(ordered) % 2 else (ordered[middle - 1] + ordered[middle]) / 2
    return round(value, 3)


def _ticket(row: TicketRow) -> Ticket:
    return Ticket(
        row.id, row.underlying, row.revision, from_json(row.body), row.created_at, row.updated_at
    )


def _saved(row: SavedRow) -> Saved:
    return Saved(row.id, row.underlying, row.name, from_json(row.body), row.saved_at, row.snapshot)


__all__ = (
    "BROKER",
    "NONE",
    "OWN",
    "SURFACE",
    "Saved",
    "Selection",
    "TicketConflict",
    "TicketService",
    "TicketStatus",
    "TicketUnknown",
    "TicketView",
)
