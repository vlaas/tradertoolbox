"""The watchlists (WB-09, STO-01; WP-1.8, part 2).

Decided 2026-12-19 (owner; requirements, section 3, "The scope of WP-1.8" and "WP-1.8, part
2"). A list is the application's own: a name and symbols in an order, kept in the state file. A
list of the person's at the broker is **copied** into an own one when the person asks; nothing
is ever written to the broker (GEN-01), and the broker's lists are read at that ask and not
through the day.

**An entry** is a symbol with the kind the broker stated for it. A symbol is the broker's name
of the instrument, an opaque key: the kind says what the application can quote
(``s3t.analysis.symbols.QUOTED``), never the symbol. An entry of another kind stays in the list
as a row without values. An entry can carry the mark "collect open interest" (SUB-06); the
sweep that reads it comes with R3, and nothing shows the mark yet.

**An edit** replaces the name and the entries of a list and names the revision it was made
from: a second window that edited an older revision is refused, so nothing is overwritten
unseen, as with a ticket.

**The source** of the data (live, fake, replay) is on every list, as on a ticket: the lists of
the synthetic market do not lie among the real ones, and a list of another source is refused
with the reason.

**A change** of any list raises a number that the topic ``watchlists`` waits on, as the
selection's does, so that every window hears of an edit.

**An entry's symbol is asked what a name is asked** (2026-12-23, WP-1.8R): it is printable and
holds no comma. A line break, a NUL and ``SPY,AAPL`` were stored until then (the review of that
day), and the symbol of a quoted entry goes into the query of the market metrics, where a comma
parts two symbols. A blank inside stays: the symbol of an option has them.

**A copy leaves out what is no entry here, and names it** (decided 2026-12-23, owner). The
broker's parser passes any text as an entry's symbol. One such entry refused the whole copy
until then, and nothing said which. As a list of more than :data:`MOST_ENTRIES` is copied in
part and says so.

**The name of a list is the person's, and so is the fact that a symbol is in one:** no log line
of this module holds a name or a symbol. A symbol by itself is a public name: the modules that
read a symbol's documents (the registry, the chain, the metrics, the broker's client) name it in
their lines as they do for any symbol, and never say whose list it is in (decided 2026-12-23).
"""

import asyncio
import logging
import secrets
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import get_args

from s3t.analysis.symbols import QUOTED
from s3t.broker.interface import Broker, BrokerError, BrokerWatchlist, SymbolKind
from s3t.store.state import StateStore
from s3t.store.watchlists import (
    Entry,
    ListRow,
    NameTaken,
    SummaryRow,
    add_list,
    delete_list,
    get_list,
    list_lists,
    order_lists,
    put_copy,
    replace_list,
)

MOST_ENTRIES = 100
"""The entries of a list: as many symbols as one subscription of the topic ``quotes`` takes
(``s3t.api.topics``, which reads it from here)."""
MOST_LISTS = 50
LONGEST_NAME = 64
LONGEST_SYMBOL = 32
KINDS: frozenset[str] = frozenset(get_args(SymbolKind.__value__))

LOG = logging.getLogger(__name__)


class ListUnknown(Exception):
    """There is no such list here: the message says which."""


class ListConflict(Exception):
    """The list was changed since the revision that the edit was made from."""

    def __init__(self, current: int) -> None:
        super().__init__(f"the list is at revision {current} now")
        self.current = current


class ListNameTaken(Exception):
    """Another list has this name."""

    def __init__(self) -> None:
        super().__init__("a list of this name exists")


class ListInvalid(ValueError):
    """The record is not a list: the message says why, and repeats nothing of it."""


class ListsUnavailable(Exception):
    """The broker's lists cannot be read now."""


@dataclass(frozen=True)
class Item:
    symbol: str
    kind: str
    collect_open_interest: bool | None = None
    """In an edit, None keeps the mark that the list holds for the symbol."""

    @property
    def quoted(self) -> bool:
        return self.kind in QUOTED


@dataclass(frozen=True)
class Summary:
    id: str
    name: str
    revision: int
    count: int
    updated_at: datetime


@dataclass(frozen=True)
class Watchlist:
    id: str
    name: str
    revision: int
    entries: tuple[Item, ...]
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class BrokerList:
    """One of the person's lists at the broker, as far as a choice of one needs it."""

    name: str
    count: int
    quoted: int
    """How many of its entries the application quotes."""


@dataclass(frozen=True)
class Copied:
    watchlist: Watchlist
    listed: int
    """The entries of the broker's list."""
    copied: int
    """How many of them the own list holds: the first :data:`MOST_ENTRIES`, each symbol once."""
    left_out: tuple[str, ...] = ()
    """The symbols of the entries that are none here, each once in the broker's order, as the
    broker wrote them but cut at :data:`LONGEST_SYMBOL` characters and with a replacement
    character for what cannot be shown. :data:`MOST_ENTRIES` of them at the most."""


def is_symbol(symbol: str) -> bool:
    """Whether a text can be the symbol of an entry: 1 to :data:`LONGEST_SYMBOL` characters
    that can be shown, no blank at an end and no comma."""
    return (
        0 < len(symbol) <= LONGEST_SYMBOL
        and symbol == symbol.strip()
        and symbol.isprintable()
        and "," not in symbol
    )


def _shown(symbol: str) -> str:
    """A text that is no symbol, to name it: cut, and with nothing that cannot be shown."""
    cut = symbol[:LONGEST_SYMBOL]
    return "".join(c if c.isprintable() else "\ufffd" for c in cut)


def checked(name: str, entries: Sequence[Item]) -> tuple[str, tuple[Entry, ...]]:
    """The name and the entries as they are stored. Raises :class:`ListInvalid`."""
    name = name.strip()
    if not name or len(name) > LONGEST_NAME or not name.isprintable():
        raise ListInvalid(f"a list has a name of 1 to {LONGEST_NAME} characters")
    if len(entries) > MOST_ENTRIES:
        raise ListInvalid(f"a list has at most {MOST_ENTRIES} entries")
    seen: set[str] = set()
    for item in entries:
        symbol = item.symbol
        if not is_symbol(symbol):
            raise ListInvalid("an entry is not a symbol")
        if symbol in seen:
            raise ListInvalid("a symbol is in a list once")
        if item.kind not in KINDS:
            raise ListInvalid("an entry has one of the kinds " + ", ".join(sorted(KINDS)))
        seen.add(symbol)
    return name, tuple(Entry(i.symbol, i.kind, i.collect_open_interest) for i in entries)


class Watchlists:
    def __init__(
        self,
        *,
        source: str,
        store: StateStore,
        broker: Broker,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._source, self._store, self._broker, self._now = source, store, broker, now
        self._number = 0
        self._waiters: set[asyncio.Event] = set()

    def __repr__(self) -> str:
        return f"Watchlists(change {self._number})"

    # ------------------------------------------------------------------ the lists

    async def lists(self) -> list[Summary]:
        """The lists in their order, without their entries."""
        source = self._source
        return [_summary(row) for row in await self._store.read(lambda c: list_lists(c, source))]

    async def get(self, list_id: str) -> Watchlist:
        """Raises :class:`ListUnknown`: there is none, or it is of another source."""
        row = await self._store.read(lambda conn: get_list(conn, list_id))
        if row is None:
            raise ListUnknown("there is no such list")
        if row.source != self._source:
            raise ListUnknown(
                f"a list of the {row.source} broker's data; the backend runs on {self._source} now"
            )
        return _watchlist(row)

    async def create(self, name: str, entries: Sequence[Item] = ()) -> Watchlist:
        """A new list, after the others. Raises :class:`ListInvalid` and
        :class:`ListNameTaken`."""
        name, rows = checked(name, entries)
        list_id, source, at = secrets.token_hex(6), self._source, self._now()

        try:
            row = await self._store.write(
                lambda conn: add_list(conn, list_id, source, name, rows, at, most=MOST_LISTS)
            )
        except NameTaken:
            raise ListNameTaken from None
        if row is None:
            raise ListInvalid(f"there are at most {MOST_LISTS} lists")
        self._changed()
        return _watchlist(row)

    async def replace(
        self, list_id: str, revision: int, name: str, entries: Sequence[Item]
    ) -> Watchlist:
        """Put a name and entries in place of those of this revision: a rename, an entry more
        or less, another order. Raises :class:`ListInvalid`, :class:`ListUnknown`,
        :class:`ListConflict` and :class:`ListNameTaken`."""
        name, rows = checked(name, entries)
        await self.get(list_id)
        at = self._now()
        try:
            row = await self._store.write(
                lambda conn: replace_list(conn, list_id, revision, name, rows, at)
            )
        except NameTaken:
            raise ListNameTaken from None
        if row is None:
            raise ListConflict((await self.get(list_id)).revision)
        self._changed()
        return _watchlist(row)

    async def delete(self, list_id: str) -> None:
        """Raises :class:`ListUnknown`."""
        await self.get(list_id)
        await self._store.write(lambda conn: delete_list(conn, list_id))
        self._changed()

    async def order(self, ids: Sequence[str]) -> list[Summary]:
        """Put the lists into this order. Raises :class:`ListInvalid` unless the ids are exactly
        the lists, each once."""
        source = self._source
        if not await self._store.write(lambda conn: order_lists(conn, source, list(ids))):
            raise ListInvalid("an order names every list once, and nothing else")
        self._changed()
        return await self.lists()

    # ------------------------------------------------------------------ the broker's lists

    async def broker_lists(self) -> list[BrokerList]:
        """The person's lists at the broker, in the broker's order: one request, when the
        person asks. Raises :class:`ListsUnavailable`."""
        return [
            BrokerList(
                found.name, len(found.entries), sum(1 for e in found.entries if e.kind in QUOTED)
            )
            for found in await self._read()
        ]

    async def copy(self, name: str, *, into: str | None = None, replace: bool = False) -> Copied:
        """Copy the broker's list of this name into an own one of the same name, or of the
        name ``into``. The first :data:`MOST_ENTRIES` entries are copied, each symbol once;
        an entry that is none here is left out and named in the answer.
        Where an own list of that name exists: with ``replace`` its entries are replaced, and it
        keeps its id and the marks of the entries that stay; without it the copy is refused.
        Raises :class:`ListsUnavailable`, :class:`ListUnknown` (the broker has no list of this
        name), :class:`ListNameTaken` and :class:`ListInvalid`."""
        found = next((b for b in await self._read() if b.name == name), None)
        if found is None:
            raise ListUnknown("the broker has no list of this name")
        unique = {e.symbol: Item(e.symbol, e.kind) for e in found.entries}
        taken = [item for item in unique.values() if is_symbol(item.symbol)]
        left_out = tuple(_shown(symbol) for symbol in unique if not is_symbol(symbol))
        target, rows = checked(into or name, taken[:MOST_ENTRIES])
        source, at, list_id = self._source, self._now(), secrets.token_hex(6)

        try:
            row = await self._store.write(
                lambda conn: put_copy(
                    conn, list_id, source, target, rows, at, replace=replace, most=MOST_LISTS
                )
            )
        except NameTaken:
            raise ListNameTaken from None
        if row is None:
            raise ListInvalid(f"there are at most {MOST_LISTS} lists")
        self._changed()
        LOG.info(
            "watchlists: a list of the broker was copied, %d of its %d entries; %d were none here",
            len(rows),
            len(found.entries),
            len(left_out),
        )
        return Copied(_watchlist(row), len(found.entries), len(rows), left_out[:MOST_ENTRIES])

    async def _read(self) -> list[BrokerWatchlist]:
        try:
            return await self._broker.watchlists()
        except BrokerError as e:
            LOG.info("watchlists: the broker's lists could not be read (%s)", type(e).__name__)
            raise ListsUnavailable("the broker's lists could not be read now") from None

    # ------------------------------------------------------------------ what changed

    @property
    def number(self) -> int:
        """Rises with every change of any list."""
        return self._number

    def _changed(self) -> None:
        self._number += 1
        for waiter in self._waiters:
            waiter.set()

    async def after(self, number: int | None) -> int:
        """The number of the latest change: at once when ``number`` is None or not the current
        one, else when a list changes."""
        event = asyncio.Event()
        self._waiters.add(event)
        try:
            while number == self._number:
                event.clear()
                if number == self._number:
                    await event.wait()
        finally:
            self._waiters.discard(event)
        return self._number


def _summary(row: SummaryRow) -> Summary:
    return Summary(row.id, row.name, row.revision, row.count, row.updated_at)


def _watchlist(row: ListRow) -> Watchlist:
    entries = tuple(Item(e.symbol, e.kind, e.collect_open_interest) for e in row.entries)
    return Watchlist(row.id, row.name, row.revision, entries, row.created_at, row.updated_at)
