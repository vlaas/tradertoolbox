"""The REST routes of the tickets (WP-1.3): thin wrappers over ``s3t.analysis.tickets`` (API-01).

A working ticket is created, read, replaced and deleted; saved under its name and loaded again
(WB-09, STO-05); and asked for its P/L grid over price and date (PRC-09, PRB-12). The selection
that the windows follow is read and set here and published by the ``selection`` topic (API-07).
The live values of a ticket are the ``ticket`` topic's.

The ticket's routes serve the feature ``ticket``. The selection is a state of the application and
serves none.
"""

import math
from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field

from s3t.analysis.symbols import SymbolUnasked, SymbolUnknown
from s3t.analysis.ticket import (
    BelowRequest,
    Body,
    GridRequest,
    Leg,
    NotValued,
    Ticket,
    TicketInvalid,
)
from s3t.analysis.tickets import Saved, Selection, TicketConflict, TicketUnknown
from s3t.api.guard import PREFIX
from s3t.api.routes import BAD_ORIGIN, UNAUTHENTICATED, BackendDep, Failure, error, needs
from s3t.system.features import TICKET

router = APIRouter(prefix=PREFIX)


class _Request(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LegRecord(_Request):
    """A leg: an option, or stock when it names no expiration."""

    quantity: int
    """Signed: contracts of an option, shares of stock; positive bought. At 0 the leg has no
    side and counts for no figure of the ticket; it stays a leg of the record (WP-1.6Z)."""
    expiration: str | None = None
    """The key of the expiration, ``SPXW:2026-12-18``."""
    strike: float | None = None
    right: Literal["call", "put"] | None = None
    held: bool = False
    cost: float | None = None
    """The purchase price per share of a held leg."""
    out: bool = False
    """Left out of the evaluation for a while, with its quantity and its side: it counts for no
    figure of the ticket and stays a leg of the record (WP-1.6Z)."""


class BodyRecord(_Request):
    """What a ticket is, apart from its id."""

    legs: list[LegRecord] = Field(default_factory=list[LegRecord])
    name: str | None = None
    """None: the generated name."""
    limit: float | None = None
    """Per share of one unit, credit positive; None: it follows the mid."""
    basis: Literal["cost", "now"] = "cost"


class TicketRecord(BaseModel):
    id: str
    underlying: str
    revision: int
    body: BodyRecord
    created_at: datetime
    updated_at: datetime


class SavedRecord(BaseModel):
    id: str
    underlying: str
    name: str
    body: BodyRecord
    saved_at: datetime
    snapshot: dict[str, Any] | None
    """The context at the moment of saving; None in a list."""


class TicketList(BaseModel):
    tickets: list[TicketRecord]
    """The one changed last first."""


class SavedList(BaseModel):
    saved: list[SavedRecord]
    """The newest first, without their snapshots."""


class CreateRequest(_Request):
    underlying: str
    body: BodyRecord | None = None


class ReplaceRequest(_Request):
    revision: int
    """The revision the edit was made from."""
    body: BodyRecord


class LoadRequest(_Request):
    revision: int
    saved: str
    """The id of the saved copy."""


class GridQuery(_Request):
    low: float
    high: float
    prices: int = 200
    dates: int = 60
    shift: float = 0.0
    """Volatility points added to every contract's IV (PRB-12)."""
    shifts: dict[str, float] = Field(default_factory=dict[str, float])
    """By the key of an expiration: its own shift, in place of ``shift``."""
    strikes: bool | None = None
    """True: the strikes of the option legs that count and have not settled, those within
    ``low`` and ``high``, are among the answer's prices, so that a kink of the line at expiry
    lies on one of them. ``prices`` stays the count of the evenly spaced ones and the bounds
    are of those; the answer has one price more per such strike at the most. Not given: the
    evenly spaced prices alone (WP-1.7R, part 2). It is ``None`` and not ``False`` by default
    so that the generated type of the page leaves it optional."""


class GridFloor(BaseModel):
    """An expiration of a grid in which a shifted IV was held at the floor (PRB-12)."""

    expiration: str
    """The key of the expiration."""
    held: int
    """How many of its option legs in the grid were valued at the floor."""
    legs: int
    """How many option legs of it the grid has. With ``held`` equal to it, a larger shift
    downward changes nothing more."""
    floor: float
    """Volatility points: the IV that a shifted leg is valued at at the least."""


class GridRecord(BaseModel):
    at: datetime
    spot: float
    horizon: str | None
    """The key of the first expiration; None for stock alone."""
    prices: list[float]
    instants: list[datetime]
    values: list[list[float]]
    """Dollars of P/L to the cent: a row per instant, a value per price."""
    estimated: bool = False
    """A leg has no usable mid and is valued by the model at the smile's IV: the values
    contain an estimate."""
    floored: list[GridFloor] = Field(default_factory=list[GridFloor])
    """The expirations with a leg whose shifted IV was held at the floor, in the order of
    their dates: the values of those legs are not of the shift that was asked. Empty where no
    shift reached the floor, and without a shift (WP-1.7R, part 2)."""


class BelowQuery(_Request):
    low: float
    high: float
    prices: int = 200
    dates: int = 1
    """1: the expiration alone. More: that many instants from now to its settlement."""
    expiration: str | None = None
    """The key of an expiration of the ticket; its first one when not given."""
    model: Literal["market_implied", "tastytrade_replica"] = "market_implied"
    shown: int | None = None
    """The column whose date the page shows, counted from 0, the column of now. The quotes of
    the two expirations around that date are asked for it, and for a time after the last such
    question (``[ticket] dated_s``): the first answer of a date has a reason and no values. Not
    given: the first date after now. A date of another column between two expirations that
    nothing uses has no values and says why."""


class BelowColumn(BaseModel):
    at: datetime
    values: list[float] | None
    """Percent: the probability that the underlying is below each price at this instant; above
    is the rest of 100. None where there is none, and ``reason`` says why (PRB-13)."""
    reason: str | None
    interpolated: bool
    """The instant is no expiration: the distribution is mixed from the smiles around it."""
    low: float | None
    high: float | None
    """The prices between which the smiles were fitted: a value outside them is read from an
    extrapolation. None where the model has no such range."""
    unreliable: bool
    notes: list[str]
    assumptions: list[str]
    fit_at: datetime | None = None
    """Of the market-implied model: the time of the data of the fit that the column is read
    from. The page judges the column by it as by a receipt (UI-05). None for another model,
    and where there was no fit."""
    not_live: int | None = None
    """How many quotes of its smiles the session of the stream had not confirmed when that fit
    took them. Above 0 the column is not live. None where ``fit_at`` is."""


class BelowRecord(BaseModel):
    model: str
    version: str
    at: datetime
    spot: float | None
    expiration: str
    prices: list[float]
    columns: list[BelowColumn]
    """One per instant in the order of time; the last one is the expiration."""


class SelectionRecord(_Request):
    symbol: str | None = None
    ticket: str | None = None


def _body(record: BodyRecord) -> Body:
    legs = tuple(
        Leg(leg.quantity, leg.expiration, leg.strike, leg.right, leg.held, leg.cost, leg.out)
        for leg in record.legs
    )
    return Body(legs, record.name, record.limit, record.basis)


def _body_record(body: Body) -> BodyRecord:
    legs = [
        LegRecord(
            quantity=leg.quantity,
            expiration=leg.expiration,
            strike=leg.strike,
            right=leg.right,
            held=leg.held,
            cost=leg.cost,
            out=leg.out,
        )
        for leg in body.legs
    ]
    return BodyRecord(legs=legs, name=body.name, limit=body.limit, basis=body.basis)


def _ticket(ticket: Ticket) -> TicketRecord:
    return TicketRecord(
        id=ticket.id,
        underlying=ticket.underlying,
        revision=ticket.revision,
        body=_body_record(ticket.body),
        created_at=ticket.created_at,
        updated_at=ticket.updated_at,
    )


def _saved(saved: Saved) -> SavedRecord:
    return SavedRecord(
        id=saved.id,
        underlying=saved.underlying,
        name=saved.name,
        body=_body_record(saved.body),
        saved_at=saved.saved_at,
        snapshot=saved.snapshot,
    )


def _selection(selection: Selection) -> SelectionRecord:
    return SelectionRecord(symbol=selection.symbol, ticket=selection.ticket)


def _failure(e: Exception) -> Failure:
    if isinstance(e, TicketUnknown):
        return Failure(404, "ticket", str(e))
    if isinstance(e, TicketConflict):
        return Failure(409, "conflict", str(e))
    if isinstance(e, NotValued):
        return Failure(503, "not_valued", str(e))
    assert isinstance(e, TicketInvalid)
    return Failure(422, "invalid", str(e))


_ERRORS = (TicketUnknown, TicketConflict, TicketInvalid, NotValued)
_UNKNOWN = {404: error("There is no such ticket, or it is of another source of data.")}
_INVALID = {422: error("The request cannot be read, or is no ticket.")}
_CONFLICT = {409: error("The ticket was changed since the revision named.")}
_GATE = [needs(TICKET)]
_ABSENT = {503: error("The broker's data is not there.")}
# Every route of the tickets takes a parameter or a body, so each can refuse one as unreadable.
_WRITES = UNAUTHENTICATED | BAD_ORIGIN | _INVALID | _ABSENT
_READS = UNAUTHENTICATED | _INVALID | _ABSENT


@router.post(
    "/tickets",
    operation_id="ticket_create",
    status_code=201,
    dependencies=_GATE,
    responses=_WRITES,
)
async def create(body: CreateRequest, backend: BackendDep) -> TicketRecord:
    """A new working ticket of an underlying (STO-05)."""
    try:
        made = await backend.tickets.create(
            body.underlying, None if body.body is None else _body(body.body)
        )
    except _ERRORS as e:
        raise _failure(e) from None
    return _ticket(made)


@router.get("/tickets", operation_id="ticket_list", dependencies=_GATE, responses=_READS)
async def working(underlying: str, backend: BackendDep) -> TicketList:
    """The working tickets of an underlying."""
    return TicketList(tickets=[_ticket(t) for t in await backend.tickets.working(underlying)])


@router.get(
    "/tickets/{ticket_id}",
    operation_id="ticket_read",
    dependencies=_GATE,
    responses=_READS | _UNKNOWN,
)
async def read(ticket_id: str, backend: BackendDep) -> TicketRecord:
    try:
        return _ticket(await backend.tickets.get(ticket_id))
    except _ERRORS as e:
        raise _failure(e) from None


@router.put(
    "/tickets/{ticket_id}",
    operation_id="ticket_replace",
    dependencies=_GATE,
    responses=_WRITES | _UNKNOWN | _CONFLICT,
)
async def replace(ticket_id: str, body: ReplaceRequest, backend: BackendDep) -> TicketRecord:
    """Put a new body in place of the one of the revision named. Every window that shows the
    ticket gets it."""
    try:
        return _ticket(await backend.tickets.replace(ticket_id, body.revision, _body(body.body)))
    except _ERRORS as e:
        raise _failure(e) from None


@router.delete(
    "/tickets/{ticket_id}",
    operation_id="ticket_delete",
    status_code=204,
    dependencies=_GATE,
    responses=_WRITES | _UNKNOWN,
)
async def delete(ticket_id: str, backend: BackendDep) -> None:
    try:
        await backend.tickets.delete(ticket_id)
    except _ERRORS as e:
        raise _failure(e) from None


@router.post(
    "/tickets/{ticket_id}/save",
    operation_id="ticket_save",
    dependencies=_GATE,
    responses=_WRITES | _UNKNOWN,
)
async def save(ticket_id: str, backend: BackendDep) -> SavedRecord:
    """Keep a copy under the ticket's name, with the context of this moment (STO-05, WB-09). A
    copy of the same name is replaced."""
    try:
        return _saved(await backend.tickets.save(ticket_id))
    except _ERRORS as e:
        raise _failure(e) from None


@router.post(
    "/tickets/{ticket_id}/load",
    operation_id="ticket_load",
    dependencies=_GATE,
    responses=_WRITES | _UNKNOWN | _CONFLICT,
)
async def load(ticket_id: str, body: LoadRequest, backend: BackendDep) -> TicketRecord:
    """Put the body of a saved copy in place of the working ticket's (WB-09)."""
    try:
        return _ticket(await backend.tickets.load(ticket_id, body.revision, body.saved))
    except _ERRORS as e:
        raise _failure(e) from None


@router.post(
    "/tickets/{ticket_id}/grid",
    operation_id="ticket_grid",
    dependencies=_GATE,
    responses=_WRITES
    | _UNKNOWN
    | {503: error("The ticket cannot be valued now, or the broker's data is not there.")},
)
async def grid(ticket_id: str, body: GridQuery, backend: BackendDep) -> GridRecord:
    """The P/L of the ticket over price and date in one call (PRC-09), with the what-if shifts
    of volatility (PRB-12). It changes nothing: it is a POST for its body."""
    request = GridRequest(
        body.low, body.high, body.prices, body.dates, body.shift, body.shifts, bool(body.strikes)
    )
    try:
        found = await backend.tickets.grid(ticket_id, request)
    except _ERRORS as e:
        raise _failure(e) from None
    return GridRecord(
        at=found.at,
        spot=found.spot,
        horizon=found.horizon,
        prices=found.prices,
        instants=found.instants,
        values=found.values,
        estimated=found.estimated,
        floored=[
            GridFloor(expiration=f.expiration, held=f.held, legs=f.legs, floor=f.floor)
            for f in found.floored
        ],
    )


@router.post(
    "/tickets/{ticket_id}/below",
    operation_id="ticket_below",
    dependencies=_GATE,
    responses=_WRITES
    | _UNKNOWN
    | {503: error("The ticket cannot be valued now, or the broker's data is not there.")},
)
async def below(ticket_id: str, body: BelowQuery, backend: BackendDep) -> BelowRecord:
    """The probability that the underlying is below each of some prices, at an expiration of
    the ticket and at dates before it, from the model named (PRB-15). An earlier date is the
    market-implied model's alone. It changes nothing: it is a POST for its body."""
    request = BelowRequest(
        body.low, body.high, body.prices, body.dates, body.expiration, body.model, body.shown
    )
    try:
        found = await backend.tickets.below(ticket_id, request)
    except _ERRORS as e:
        raise _failure(e) from None
    return BelowRecord(
        model=found.model,
        version=found.version,
        at=found.at,
        spot=found.spot if math.isfinite(found.spot) else None,
        expiration=found.expiration,
        prices=found.prices,
        columns=[
            BelowColumn(
                at=c.at,
                values=None if c.values is None else list(c.values),
                reason=c.reason,
                interpolated=c.interpolated,
                low=c.low,
                high=c.high,
                unreliable=c.unreliable,
                notes=list(c.notes),
                assumptions=list(c.assumptions),
                fit_at=c.fit_at,
                not_live=c.not_live,
            )
            for c in found.columns
        ],
    )


@router.get("/saved-tickets", operation_id="saved_list", dependencies=_GATE, responses=_READS)
async def saved(underlying: str, backend: BackendDep) -> SavedList:
    """The saved tickets of an underlying (WB-09)."""
    return SavedList(saved=[_saved(s) for s in await backend.tickets.saved(underlying)])


@router.get(
    "/saved-tickets/{saved_id}",
    operation_id="saved_read",
    dependencies=_GATE,
    responses=_READS | _UNKNOWN,
)
async def saved_copy(saved_id: str, backend: BackendDep) -> SavedRecord:
    """One saved ticket with its context snapshot (STO-05)."""
    try:
        return _saved(await backend.tickets.saved_copy(saved_id))
    except _ERRORS as e:
        raise _failure(e) from None


@router.delete(
    "/saved-tickets/{saved_id}",
    operation_id="saved_delete",
    status_code=204,
    dependencies=_GATE,
    responses=_WRITES | _UNKNOWN,
)
async def delete_saved(saved_id: str, backend: BackendDep) -> None:
    try:
        await backend.tickets.delete_saved(saved_id)
    except _ERRORS as e:
        raise _failure(e) from None


@router.get("/selection", operation_id="selection_read", responses=UNAUTHENTICATED)
async def selection(backend: BackendDep) -> SelectionRecord:
    """The symbol and the ticket that the windows follow (API-07)."""
    return _selection(await backend.tickets.selection())


@router.put(
    "/selection",
    operation_id="selection_set",
    responses=UNAUTHENTICATED
    | BAD_ORIGIN
    | _INVALID
    | {
        404: error(
            "There is no such ticket, or it is of another source of data (code `ticket`); or "
            "the broker knows no stock, ETF or index of the symbol (code `symbol`)."
        ),
        503: error("The broker cannot be asked now, and the symbol was not opened here before."),
    },
)
async def select(body: SelectionRecord, backend: BackendDep) -> SelectionRecord:
    """Set what the windows follow. With a ticket, the symbol is its underlying, and it is not
    asked about. A symbol without a ticket brings the ticket that was selected last for it,
    where that ticket is still there: the answer names it, and names none where there is none.
    Such a symbol has to be one that the broker knows: a wrong one is refused, nothing is set
    and no window is told (decided 2026-12-19, WP-1.8). A choice of a symbol also drops a "not
    found" that was kept for it that day, so its documents are asked once more (decided
    2026-12-23)."""
    try:
        return _selection(await backend.tickets.select(body.symbol, body.ticket))
    except SymbolUnknown as e:
        raise Failure(404, "symbol", str(e)) from None
    except SymbolUnasked as e:
        raise Failure(503, "unavailable", str(e)) from None
    except _ERRORS as e:
        raise _failure(e) from None
