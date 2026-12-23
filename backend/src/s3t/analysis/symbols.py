"""The symbols the application knows: those it has seen, what a search finds, and whether one
can be chosen (WB-09, API-07; WP-1.8, part 2).

A symbol is the broker's name of an instrument and an opaque key (decided 2026-12-19): ``/ES``,
``BRK/B``. Nothing here reads one. What an instrument is says its kind, and
:data:`QUOTED` says which kinds the application quotes.

**Seen** (decided 2026-12-19, owner). A symbol counts as seen once its option chain was read:
the chain service says so (:meth:`Symbols.saw`). So a wrong symbol is never seen. The symbols
seen are kept in the state file per source of the data, with what the instrument said of them.

**A search** gives the application's own symbols first, then the broker's (decision 1 of the
scope). The own ones are the entries of the own lists and the symbols seen; they answer
without a request. The broker's matches stand under them, without those that are own already.
While the broker cannot be asked its part is missing and the answer says so: an empty part
would read as "the broker knows none". The same holds for a text that the broker module does
not send (``Broker.searchable``; 2026-12-23, WP-1.8R): its part is missing and the note says
that the broker was not asked. Until then such a text read as "no match" (the review of that
day). A match that the broker gives twice is one row.

**A symbol that is chosen** for the windows to follow has to be one that the broker knows
(:meth:`Symbols.check`), so that a wrong one moves no window. A symbol seen is taken without a
request. Any other is asked of the broker, once a day at the most (the registry holds the
read). While the broker cannot be asked, a symbol that was not seen is refused in words.
"""

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime

from s3t.broker.instruments import Security
from s3t.broker.interface import Broker, BrokerError, ForbiddenCall, NotFound, SymbolKind
from s3t.market.registry import Instruments
from s3t.store.state import StateStore
from s3t.store.watchlists import get_seen, list_seen, own_symbols, see_symbol

QUOTED: frozenset[str] = frozenset({"equity", "index"})
"""The kinds whose quotes the application shows: what the topic ``quotes`` takes. An entry of
another kind stays a row without values and asks for nothing (decision 12 of the scope)."""
MOST_OWN = 20
"""Own symbols in one answer of a search: as many as the broker gives of its own."""
LONGEST_TEXT = 64
"""What the broker module asks at the most."""
NOT_ASKED = "the broker's search takes no such text: it was not asked"
"""The note of a search whose text the broker module does not send."""

LOG = logging.getLogger(__name__)


class SymbolUnknown(Exception):
    """The broker knows no such symbol that the application can open."""


class SymbolUnasked(Exception):
    """The broker cannot be asked now, and the symbol was not seen before."""


@dataclass(frozen=True)
class Found:
    """One symbol of a search."""

    symbol: str
    name: str
    """The broker's description; empty where none is known."""
    kind: SymbolKind
    options: bool | None = None
    """The broker's mark of a match, to show and never to hide a match by (it was wrong live);
    None for an own symbol."""
    fund: bool | None = None
    """True for a fund; None where it is not known, which is no word that it is a stock."""
    lists: tuple[str, ...] = ()
    """The names of the own lists it is in."""
    seen: bool = False
    """Its chain was read here."""


@dataclass(frozen=True)
class Search:
    own: tuple[Found, ...]
    broker: tuple[Found, ...] | None
    """None: the broker's part is missing, and :attr:`broker_note` says why, or it was not
    asked for."""
    broker_note: str | None = None


def kind_of(security: Security) -> tuple[SymbolKind, bool | None]:
    """The kind and the fund mark of an instrument that was read."""
    if security.kind == "index":
        return "index", None
    return "equity", security.kind == "etf"


class Symbols:
    def __init__(
        self,
        *,
        source: str,
        store: StateStore,
        broker: Broker,
        instruments: Instruments,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._source, self._store, self._broker = source, store, broker
        self._instruments, self._now = instruments, now
        self._written: dict[str, date] = {}
        """The day a symbol was written as seen last: once a day is enough."""
        self._tasks: set[asyncio.Task[None]] = set()

    def __repr__(self) -> str:
        return f"Symbols({len(self._written)} seen since the start)"

    # ------------------------------------------------------------------ seen

    def saw(self, security: Security) -> None:
        """The chain of this instrument was read. It is written beside the caller's work: a
        chain does not wait for the state file."""
        at = self._now()
        if self._written.get(security.symbol) == at.date():
            return
        self._written[security.symbol] = at.date()
        task = asyncio.ensure_future(self._write(security, at))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _write(self, security: Security, at: datetime) -> None:
        kind, fund = kind_of(security)
        source, name = self._source, security.description
        try:
            await self._store.write(
                lambda conn: see_symbol(conn, source, security.symbol, kind, fund, name, at)
            )
        except Exception:
            self._written.pop(security.symbol, None)
            LOG.exception("symbols: a symbol seen could not be written")

    async def settled(self) -> None:
        """Until what was seen so far is written."""
        while self._tasks:
            await asyncio.gather(*list(self._tasks), return_exceptions=True)

    async def aclose(self) -> None:
        await self.settled()

    async def seen(self, symbol: str) -> bool:
        if symbol in self._written:
            return True
        source = self._source
        return await self._store.read(lambda conn: get_seen(conn, source, symbol)) is not None

    # ------------------------------------------------------------------ chosen

    async def check(self, symbol: str) -> None:
        """Whether the symbol can be chosen for the windows to follow. Raises
        :class:`SymbolUnknown` and :class:`SymbolUnasked`."""
        if await self.seen(symbol):
            return
        try:
            # The registry keeps "not found" for the day, and a symbol can be listed during
            # one: a choice asks again, one request each (decided 2026-12-20, WP-1.8, part 2b).
            await self._instruments.security(symbol, again=True)
        except (NotFound, ForbiddenCall):
            raise SymbolUnknown("the broker knows no stock, ETF or index of this symbol") from None
        except BrokerError:
            raise SymbolUnasked(
                "the broker cannot be asked now, and this symbol was not opened here before"
            ) from None

    # ------------------------------------------------------------------ a search

    async def search(self, text: str, *, broker: bool = True) -> Search:
        """The own symbols that match, the exact symbol first, and the broker's matches under
        them. An empty text gives the symbols seen last and asks nobody. Raises
        :class:`ValueError` for a text that is too long."""
        text = text.strip()
        if len(text) > LONGEST_TEXT:
            raise ValueError(f"a search takes {LONGEST_TEXT} characters at the most")
        own = await self._own(text)
        if not broker or not text:
            return Search(own, None)
        if not self._broker.searchable(text):
            return Search(own, None, NOT_ASKED)
        try:
            matches = await self._broker.search_symbols(text)
        except BrokerError as e:
            LOG.info("symbols: the broker's search could not be asked (%s)", type(e).__name__)
            return Search(own, None, "the broker could not be asked: its matches are missing")
        have = {found.symbol for found in own}
        found: dict[str, Found] = {}
        for m in matches:
            if m.symbol not in have and m.symbol not in found:  # each once: the first one
                found[m.symbol] = Found(m.symbol, m.name, m.kind, m.options, m.fund)
        return Search(own, tuple(found.values()))

    async def _own(self, text: str) -> tuple[Found, ...]:
        source = self._source
        entries, seen = await self._store.read(
            lambda conn: (own_symbols(conn, source), list_seen(conn, source))
        )
        found: dict[str, Found] = {}
        for row in seen:  # the one seen last first
            kind: SymbolKind = "index" if row.kind == "index" else "equity"
            found[row.symbol] = Found(row.symbol, row.name, kind, fund=row.fund, seen=True)
        if not text:
            return tuple(found.values())[:MOST_OWN]
        for entry in entries:
            held = found.get(entry.symbol)
            if held is None:
                found[entry.symbol] = Found(
                    entry.symbol,
                    "",
                    entry.kind,  # type: ignore[arg-type]  # the table holds the six kinds
                    lists=(entry.list_name,),
                )
            elif entry.list_name not in held.lists:
                found[entry.symbol] = Found(
                    held.symbol,
                    held.name,
                    held.kind,
                    fund=held.fund,
                    lists=(*held.lists, entry.list_name),
                    seen=held.seen,
                )
        ranked = [(rank, f.symbol, f) for f in found.values() if (rank := _rank(f, text)) < 4]
        ranked.sort(key=lambda item: item[:2])
        return tuple(f for _, _, f in ranked[:MOST_OWN])


def _rank(found: Found, text: str) -> int:
    """How well an own symbol matches: the exact symbol, one that begins with the text, one
    that holds it, a name that holds it; 4 for no match. No case."""
    wanted, symbol = text.casefold(), found.symbol.casefold()
    if symbol == wanted:
        return 0
    if symbol.startswith(wanted):
        return 1
    if wanted in symbol:
        return 2
    return 3 if wanted in found.name.casefold() else 4
