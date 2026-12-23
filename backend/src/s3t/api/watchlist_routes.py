"""The REST routes of the watchlists and of the search of symbols (WB-09; WP-1.8, part 2): thin
wrappers over ``s3t.analysis.watchlists`` and ``s3t.analysis.symbols`` (API-01).

A list is created, read, replaced and deleted, the lists are put into an order, and a list of
the person's at the broker is copied into an own one. The live values of a list are the topic
``quotes`` with the list's id; that a list changed is told by the topic ``watchlists``.

The lists are a state of the application, as the selection is, and serve no feature: they are
read and edited while the broker is away. The two routes that read the broker say so when it
cannot be asked.

**A symbol never travels in a path** (decided 2026-12-19): it is the broker's name of an
instrument and can hold a slash. It is a field of a body or a parameter of the query. Nor does
the name of a list.
"""

from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, Field

from s3t.analysis.symbols import LONGEST_TEXT, Found
from s3t.analysis.watchlists import (
    MOST_ENTRIES,
    Item,
    ListConflict,
    ListInvalid,
    ListNameTaken,
    ListsUnavailable,
    ListUnknown,
    Summary,
    Watchlist,
)
from s3t.api.guard import PREFIX
from s3t.api.routes import BAD_ORIGIN, UNAUTHENTICATED, BackendDep, Failure, error

router = APIRouter(prefix=PREFIX)

type Kind = Literal["equity", "index", "future", "option", "crypto", "unknown"]


class _Request(BaseModel):
    model_config = ConfigDict(extra="forbid")


class EntryRecord(_Request):
    """An entry of a list."""

    symbol: str
    """The broker's name of the instrument: an opaque key, ``/ES`` or ``BRK/B`` among them."""
    kind: Kind
    """What it is, as the broker said when it was added: a match of the search and an entry of
    a broker's list state it. ``equity`` and ``index`` are quoted; any other is a row without
    values."""
    collect_open_interest: bool | None = None
    """The mark "collect open interest" (SUB-06). Not given in an edit: the mark that the list
    holds for the symbol stays. An answer always states it."""


class WatchlistRecord(BaseModel):
    id: str
    name: str
    revision: int
    entries: list[EntryRecord]
    """In the list's order."""
    created_at: datetime
    updated_at: datetime


class WatchlistSummary(BaseModel):
    """A list without its entries."""

    id: str
    name: str
    revision: int
    count: int
    updated_at: datetime


class WatchlistList(BaseModel):
    lists: list[WatchlistSummary]
    """In their order."""


class WatchlistCreate(_Request):
    name: str
    entries: list[EntryRecord] = Field(default_factory=list[EntryRecord])


class WatchlistReplace(_Request):
    revision: int
    """The revision the edit was made from."""
    name: str
    entries: list[EntryRecord]
    """Every entry, in the order they are to have."""


class WatchlistOrder(_Request):
    order: list[str]
    """The id of every list, once, in the order they are to have."""


class BrokerListRecord(BaseModel):
    """One of the person's lists at the broker."""

    name: str
    count: int
    quoted: int
    """How many of its entries the application quotes."""


class BrokerLists(BaseModel):
    lists: list[BrokerListRecord]
    """In the broker's order."""
    most: int
    """How many entries of a list a copy takes."""


class CopyRequest(_Request):
    name: str
    """The name of the list at the broker."""
    into: str | None = None
    """The name of the own list; not given: the same name."""
    replace: bool = False
    """An own list of that name gets the entries of the broker's list in place of its own."""


class CopyRecord(BaseModel):
    watchlist: WatchlistRecord
    listed: int
    """The entries of the broker's list."""
    copied: int
    """How many of them the own list holds: fewer where the broker's list is longer than a list
    here, names a symbol twice, or has an entry that is none here."""
    left_out: list[str] = Field(default_factory=list[str])
    """The symbols of the entries that the copy left out because they are no entry here (longer
    than 32 characters, a blank at an end, a comma, a character that cannot be shown), each
    once, in the broker's order: as the broker wrote them, but cut at 32 characters and with a
    replacement character for what cannot be shown. 100 at the most. Empty for a list that was
    copied whole or was only too long (decided 2026-12-23)."""


class SymbolRecord(BaseModel):
    """A symbol that a search found."""

    symbol: str
    name: str
    """The broker's description; empty where none is known."""
    kind: Kind
    options: bool | None
    """The broker's mark that options are listed, to show and never to hide a match by; None
    where it does not say, and for an own symbol."""
    fund: bool | None
    """True for a fund (an ETF); None where it is not known."""
    lists: list[str]
    """The names of the own lists it is in."""
    seen: bool
    """Its option chain was read here before."""


class SymbolSearch(BaseModel):
    own: list[SymbolRecord]
    """From the own lists and the symbols seen, the exact symbol first."""
    broker: list[SymbolRecord] | None
    """The broker's matches in its order, without the own ones. None: they are missing, or
    were not asked for; an empty list says that the broker knows none."""
    broker_note: str | None
    """Why the broker's matches are missing; None where they are there or were not asked for."""


def _items(entries: list[EntryRecord]) -> list[Item]:
    return [Item(e.symbol, e.kind, e.collect_open_interest) for e in entries]


def _record(found: Watchlist) -> WatchlistRecord:
    return WatchlistRecord(
        id=found.id,
        name=found.name,
        revision=found.revision,
        entries=[
            EntryRecord(
                symbol=e.symbol,
                kind=e.kind,  # type: ignore[arg-type]  # the table holds the six kinds
                collect_open_interest=bool(e.collect_open_interest),
            )
            for e in found.entries
        ],
        created_at=found.created_at,
        updated_at=found.updated_at,
    )


def _list(found: list[Summary]) -> WatchlistList:
    return WatchlistList(
        lists=[
            WatchlistSummary(
                id=s.id, name=s.name, revision=s.revision, count=s.count, updated_at=s.updated_at
            )
            for s in found
        ]
    )


def _symbol(found: Found) -> SymbolRecord:
    return SymbolRecord(
        symbol=found.symbol,
        name=found.name,
        kind=found.kind,
        options=found.options,
        fund=found.fund,
        lists=list(found.lists),
        seen=found.seen,
    )


def _failure(e: Exception) -> Failure:
    if isinstance(e, ListUnknown):
        return Failure(404, "watchlist", str(e))
    if isinstance(e, ListConflict):
        return Failure(409, "conflict", str(e))
    if isinstance(e, ListNameTaken):
        return Failure(409, "name", str(e))
    if isinstance(e, ListsUnavailable):
        return Failure(503, "unavailable", str(e))
    assert isinstance(e, ListInvalid)
    return Failure(422, "invalid", str(e))


_ERRORS = (ListUnknown, ListConflict, ListNameTaken, ListsUnavailable, ListInvalid)
_UNKNOWN = {404: error("There is no such list, or it is of another source of data.")}
_INVALID = {422: error("The request cannot be read, or is no list.")}
_NAME = {409: error("A list of this name exists.")}
_CONFLICT = {409: error("The list was changed since the revision named, or its name is taken.")}
_AWAY = {503: error("The broker's lists could not be read now.")}
_WRITES = UNAUTHENTICATED | BAD_ORIGIN | _INVALID


@router.get("/watchlists", operation_id="watchlist_list", responses=UNAUTHENTICATED)
async def lists(backend: BackendDep) -> WatchlistList:
    """The lists in their order, without their entries (WB-09)."""
    return _list(await backend.watchlists.lists())


@router.post(
    "/watchlists", operation_id="watchlist_create", status_code=201, responses=_WRITES | _NAME
)
async def create(body: WatchlistCreate, backend: BackendDep) -> WatchlistRecord:
    """A new list, after the others."""
    try:
        return _record(await backend.watchlists.create(body.name, _items(body.entries)))
    except _ERRORS as e:
        raise _failure(e) from None


@router.put("/watchlists", operation_id="watchlist_order", responses=_WRITES)
async def order(body: WatchlistOrder, backend: BackendDep) -> WatchlistList:
    """Put the lists into an order."""
    try:
        return _list(await backend.watchlists.order(body.order))
    except _ERRORS as e:
        raise _failure(e) from None


@router.post(
    "/watchlists/copy",
    operation_id="watchlist_copy",
    status_code=201,
    responses=_WRITES | _NAME | _AWAY | {404: error("The broker has no list of this name.")},
)
async def copy(body: CopyRequest, backend: BackendDep) -> CopyRecord:
    """Copy one of the person's lists at the broker into an own one (WB-09). The broker is
    read; nothing is written to it."""
    try:
        made = await backend.watchlists.copy(body.name, into=body.into, replace=body.replace)
    except _ERRORS as e:
        raise _failure(e) from None
    return CopyRecord(
        watchlist=_record(made.watchlist),
        listed=made.listed,
        copied=made.copied,
        left_out=list(made.left_out),
    )


@router.get(
    "/watchlists/{list_id}",
    operation_id="watchlist_read",
    responses=UNAUTHENTICATED | _INVALID | _UNKNOWN,
)
async def read(list_id: str, backend: BackendDep) -> WatchlistRecord:
    try:
        return _record(await backend.watchlists.get(list_id))
    except _ERRORS as e:
        raise _failure(e) from None


@router.put(
    "/watchlists/{list_id}",
    operation_id="watchlist_replace",
    responses=_WRITES | _UNKNOWN | _CONFLICT,
)
async def replace(list_id: str, body: WatchlistReplace, backend: BackendDep) -> WatchlistRecord:
    """Put a name and entries in place of those of the revision named: a rename, an entry more
    or less, another order. Every window that shows the list gets it."""
    try:
        return _record(
            await backend.watchlists.replace(
                list_id, body.revision, body.name, _items(body.entries)
            )
        )
    except _ERRORS as e:
        raise _failure(e) from None


@router.delete(
    "/watchlists/{list_id}",
    operation_id="watchlist_delete",
    status_code=204,
    responses=_WRITES | _UNKNOWN,
)
async def delete(list_id: str, backend: BackendDep) -> None:
    try:
        await backend.watchlists.delete(list_id)
    except _ERRORS as e:
        raise _failure(e) from None


@router.get(
    "/broker-watchlists", operation_id="broker_watchlists", responses=UNAUTHENTICATED | _AWAY
)
async def broker_lists(backend: BackendDep) -> BrokerLists:
    """The person's own lists at the broker, to choose one to copy: one read of the broker, at
    this ask."""
    try:
        found = await backend.watchlists.broker_lists()
    except _ERRORS as e:
        raise _failure(e) from None
    return BrokerLists(
        lists=[BrokerListRecord(name=b.name, count=b.count, quoted=b.quoted) for b in found],
        most=MOST_ENTRIES,
    )


@router.get("/symbols", operation_id="symbol_search", responses=UNAUTHENTICATED | _INVALID)
async def search(
    backend: BackendDep,
    text: Annotated[str, Query(max_length=LONGEST_TEXT)] = "",
    broker: bool = True,
) -> SymbolSearch:
    """Find a symbol (WB-09): the application's own first, from its lists and the symbols
    seen, without a request; the broker's matches under them, one request. ``broker=false``
    asks the own ones alone. Without a text: the symbols seen last. The broker's part is
    missing, and said to be, while the broker cannot be asked: the own part is still there."""
    try:
        found = await backend.symbols.search(text, broker=broker)
    except ValueError as e:
        raise Failure(422, "invalid", str(e)) from None
    return SymbolSearch(
        own=[_symbol(f) for f in found.own],
        broker=None if found.broker is None else [_symbol(f) for f in found.broker],
        broker_note=found.broker_note,
    )
