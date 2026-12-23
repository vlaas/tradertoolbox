"""The ticket: its record, its name, and its evaluation from the marks of the market (WP-1.3).

Requirements: PRC-08 (payoff), PRC-09 (the P/L grid), PRC-10 (the European formula, said),
PRC-11 (the Reg-T estimate), PRB-12 (what-if), WB-12 (the limit), WB-13 to WB-15 (stock and held
legs). Proposed 2026-11-28 (requirements, section 3, "The ticket package"). Nothing here waits or
reads: the service (``s3t.analysis.tickets``) gathers the marks and calls these functions.

**The record.** A ticket belongs to one underlying. A leg is an option (the key of its
expiration as the chain has it, ``SPXW:2026-12-18``; a strike; a right) or stock, with a signed
quantity: contracts or shares, positive bought. A held leg is one that is owned already; it has
its purchase price. A held and a new leg of one contract are two legs. The ticket has one basis
for its held legs: their profit counts from the purchase price (``cost``) or from now (``now``).

**A leg that does not count** (WP-1.6Z; decided 2026-12-09, owner). A leg may stand at a quantity
of zero, where it has no side, and a leg may be left out (``out``), keeping its quantity and its
side. Either stays a leg of the record: it has its row, it is stored and saved, it is one of the
most legs of a ticket, and no second leg of its kind and contract is taken. **It counts for no
figure.** A ticket with such a leg gives what the ticket without it gives: the name, the units,
the prices and totals, the payoff, the margin, the numbers of both models, the dividends, the
assignment flags, the notes. One place says whether a leg counts, :attr:`Leg.counts`, and one
function takes such legs away, :func:`counted`: :func:`evaluate`, :func:`grid`, :func:`below`,
:func:`stopped_of` and :func:`snapshot` begin with it, and everything behind them sees the ticket
of the legs that count and the market of those alone. No reader tests a quantity. The page has
the same rule once (``lib/ticket/step.ts``, ``counts``): it marks the chain from the record
before the evaluation speaks. The row of such a leg shows what the row of any leg shows
(:attr:`Evaluation.rows`), and the service asks the feed for it as for any leg.

**Prices** are per share of one unit, credit positive. A unit is the legs divided by what their
quantities have in common: two iron condors are two units, and their price is one condor's, as
a broker quotes it. ``per`` says how many dollars one point of price is: 100 times the units,
or the number of shares when the new legs are stock alone. Mid, natural and limit cover the new
legs only (WB-15).

**The limit** (WB-12) is unset while it follows the mid of the new legs. An entered limit is
signed like every price here, so it keeps its side when the mid crosses zero. It is then the
entry price: one adjustment in dollars to the P/L of the whole ticket.

**The name** is generated from the strategy, the symbol and the expirations until the record has
one of its own (WB-09). The strategy is named by the rules of ``s3t.analysis.strategy``.

**A leg without a usable mid** (2026-11-28, WP-1.3R; decided by the owner). An option whose
quote gives no mid (no bid above zero, no ask at or above the bid, or no quote yet) is valued by
the pricing model at the IV of the surface's smile at its strike: Black-76 on the forward, the
time and the discount factor of its expiration, not above its ask and not below its bid where it
has one. Its IV is then the smile's and its Greeks are the pricing core's at that IV. The leg is
marked ``estimated`` and so is the ticket, whose prices, P/L, Greeks, payoff figures and margin
contain it. The natural price stays the quote's. Without a smile or a forward the leg stays
without a value, and the ticket says what is missing. Until then such a leg left the whole
ticket without a payoff and a margin: the far wing of a real condor often has no bid.

**Buying power** (PRC-11) is the Reg-T requirement of all legs by ``s3t.pricing.margin``, and
the effect of the new legs: the requirement of all, less that of the held legs alone, less the
cash the new legs bring, less the value of new stock. Both are estimates and are named so.

**Quotes that no longer trade** (decided 2026-12-03, owner; built 2026-12-08, the backend
session). From the broker's last trading instant of an expiration of a leg on, until it settles,
every number of the ticket with a value, of either model, says that it rests on their last quotes,
and so does the expiration's column of the probability below a price. It is said here, where the
application has both models' numbers; the value and the marks stay. The broker's instant is read
and no rule of the application's own is stated (Cboe moves the time); an instant that is not
known says nothing.
"""

import logging
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from typing import Any, Literal, NamedTuple
from zoneinfo import ZoneInfo

import numpy as np

from s3t.analysis import implied as market
from s3t.analysis import replica as platform
from s3t.analysis.probability import (
    FAILED,
    NO_NUMBER,
    Assignment,
    Kind,
    Probability,
    no_number,
    sound,
)
from s3t.analysis.replica import Outcome
from s3t.analysis.replica_task import Rules
from s3t.analysis.strategy import Option, Position
from s3t.analysis.strategy import name as strategy_name
from s3t.analysis.units import position_units
from s3t.instants import to_micros
from s3t.pricing.black76 import black_price
from s3t.pricing.chain import contract_greeks
from s3t.pricing.margin import MarginConfig, Series, group_requirement
from s3t.pricing.payoff import SIGMA_FLOOR, Carry, Legs, Line, pnl_grid
from s3t.pricing.payoff import figures as payoff_figures
from s3t.pricing.payoff import held as held_at_the_floor
from s3t.pricing.payoff import line as payoff_line
from s3t.pricing.surface import Slice

FORMAT = 1
"""The version of the stored body."""
MOST_CONTRACTS = 1_000
MOST_SHARES = 1_000_000
LONGEST_NAME = 120
LONGEST_KEY = 64
MOST_SHIFT = 100.0
"""Volatility points a what-if may shift by."""
POINT = 0.01
"""One volatility point, in the raw unit of the pricing core."""
YEAR = timedelta(days=365)
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")

OWN, BROKER, SURFACE, NONE = "own", "broker", "surface", "none"
SURFACE_LOOSE = "surface_loose"
"""The source of an IV read from a smile that is marked as loose (``Slice.loose``)."""

LOG = logging.getLogger(__name__)
LOG_EVERY = 100

type Right = Literal["call", "put"]
type Basis = Literal["cost", "now"]


class TicketInvalid(ValueError):
    """The record is not a ticket: the message says why."""


class NotValued(Exception):
    """The ticket cannot be valued now: the message says what is missing."""

    def __init__(self, message: str, *, final: bool = False) -> None:
        super().__init__(message)
        self.final = final
        """Nothing that is still to come can mend it: the ticket has no leg to value. What a
        quote, an IV or a forward would mend is not final."""


# ---------------------------------------------------------------------- the record


@dataclass(frozen=True)
class Leg:
    quantity: int
    """Signed: contracts of an option, shares of stock."""
    expiration: str | None = None
    """The key of the expiration; None for stock."""
    strike: float | None = None
    right: Right | None = None
    held: bool = False
    cost: float | None = None
    """The purchase price per share of a held leg."""
    out: bool = False
    """Left out of the evaluation for a while; its quantity and its side are kept."""

    @property
    def stock(self) -> bool:
        return self.expiration is None

    @property
    def counts(self) -> bool:
        """Whether the leg counts for the figures of the ticket: it has a quantity and is not
        left out. **The one place of this rule in the backend** (the module's header)."""
        return self.quantity != 0 and not self.out

    @property
    def contract(self) -> tuple[str, float, str] | None:
        """What it is a leg of; None for stock."""
        if self.expiration is None or self.strike is None or self.right is None:
            return None
        return self.expiration, self.strike, self.right


@dataclass(frozen=True)
class Body:
    """What a ticket is, apart from its id: what is stored, and what an edit replaces."""

    legs: tuple[Leg, ...] = ()
    name: str | None = None
    """None: the generated name."""
    limit: float | None = None
    """Per share of one unit, credit positive; None: it follows the mid."""
    basis: Basis = "cost"

    @property
    def counted(self) -> tuple[Leg, ...]:
        """The legs that count (:attr:`Leg.counts`), in their order."""
        return tuple(leg for leg in self.legs if leg.counts)


@dataclass(frozen=True)
class Ticket:
    id: str
    underlying: str
    revision: int
    body: Body
    created_at: datetime
    updated_at: datetime


def expiration_date(key: str) -> date:
    """The date in the key of an expiration (``s3t.analysis.chain``: root, colon, ISO date)."""
    try:
        return date.fromisoformat(key.rsplit(":", 1)[1])
    except (IndexError, ValueError):
        raise TicketInvalid("not the key of an expiration") from None


def limit_of(legs: Sequence[Leg], limit: float | None) -> float | None:
    """The limit that a body of these legs keeps. **A limit belongs to the new legs that count:
    a body without one has none** (decided 2026-12-14, WP-1.7R, part 1a). It is the net price
    of an order, and without a new leg that counts there is no order. Until then it stayed in
    the record when its legs were removed, and priced the next leg that was added: a call that
    was bought counted as sold for the credit of a spread that was gone (the review of
    2026-12-14). Weighed and not taken: kept in the record with its field off, which comes back
    to life on legs it was not typed for. So a new leg that is set to zero or left out as the
    last one takes the limit with it, and stepping it back does not bring it back."""
    if any(not leg.held and leg.counts for leg in legs):
        return limit
    return None


def check(body: Body, most_legs: int) -> Body:
    """The body as it is stored: its name trimmed, and no limit without a new leg that counts
    (:func:`limit_of`). Raises :class:`TicketInvalid`. A leg that does not count is a leg of the
    record: it is among the most legs, and no second one of its contract is taken."""
    if len(body.legs) > most_legs:
        raise TicketInvalid(f"a ticket has at most {most_legs} legs")
    seen: set[tuple[bool, object]] = set()
    for leg in body.legs:
        most = MOST_SHARES if leg.stock else MOST_CONTRACTS
        if isinstance(leg.quantity, bool) or not isinstance(leg.quantity, int):
            raise TicketInvalid("a quantity is a whole number")
        if abs(leg.quantity) > most:
            raise TicketInvalid(f"a quantity is at most {most}")
        if not isinstance(leg.out, bool):
            raise TicketInvalid("a leg is left out or it is not")
        if leg.stock:
            if leg.strike is not None or leg.right is not None:
                raise TicketInvalid("a stock leg has no strike and no right")
        else:
            assert leg.expiration is not None
            if not leg.expiration or len(leg.expiration) > LONGEST_KEY:
                raise TicketInvalid("not the key of an expiration")
            expiration_date(leg.expiration)
            if leg.strike is None or not math.isfinite(leg.strike) or leg.strike <= 0:
                raise TicketInvalid("a strike is a positive number")
            if leg.right not in ("call", "put"):
                raise TicketInvalid("a right is call or put")
        if leg.held:
            if leg.cost is None or not math.isfinite(leg.cost) or leg.cost < 0:
                raise TicketInvalid("a held leg has its purchase price")
        elif leg.cost is not None:
            raise TicketInvalid("only a held leg has a purchase price")
        key = (leg.held, leg.contract)
        if key in seen:
            raise TicketInvalid("two legs of one contract: add their quantities")
        seen.add(key)
    name = body.name
    if name is not None:
        name = name.strip()
        if not name or len(name) > LONGEST_NAME:
            raise TicketInvalid(f"a name has 1 to {LONGEST_NAME} characters")
    if body.limit is not None and not (math.isfinite(body.limit) and abs(body.limit) <= 1e7):
        raise TicketInvalid("a limit is a number")
    if body.basis not in ("cost", "now"):
        raise TicketInvalid("the basis is cost or now")
    return Body(body.legs, name, limit_of(body.legs, body.limit), body.basis)


def to_json(body: Body) -> dict[str, Any]:
    """The stored form. ``out`` is a key of a leg that is left out only, as ``held`` is one of a
    held leg, and the version is the same (decided 2026-12-09): a body stored before the flag
    reads as it was. A build before WP-1.6Z misreads a body with a leg that does not count."""
    legs: list[dict[str, Any]] = []
    for leg in body.legs:
        doc: dict[str, Any] = {"quantity": leg.quantity}
        if not leg.stock:
            doc |= {"expiration": leg.expiration, "strike": leg.strike, "right": leg.right}
        if leg.held:
            doc |= {"held": True, "cost": leg.cost}
        if leg.out:
            doc["out"] = True
        legs.append(doc)
    return {"v": FORMAT, "legs": legs, "name": body.name, "limit": body.limit, "basis": body.basis}


def from_json(doc: Mapping[str, Any]) -> Body:
    """The body of a stored form. Raises :class:`TicketInvalid` for another version."""
    if doc.get("v") != FORMAT:
        raise TicketInvalid("a ticket of another version of the application")
    legs = tuple(
        Leg(
            quantity=item["quantity"],
            expiration=item.get("expiration"),
            strike=item.get("strike"),
            right=item.get("right"),
            held=bool(item.get("held", False)),
            cost=item.get("cost"),
            out=bool(item.get("out", False)),
        )
        for item in doc["legs"]
    )
    # A body stored before 2026-12-14 can hold a limit without a new leg that counts.
    return Body(legs, doc.get("name"), limit_of(legs, doc.get("limit")), doc.get("basis", "cost"))


# ---------------------------------------------------------------------- the name


def position(legs: Sequence[Leg]) -> Position:
    """What the legs hold on balance, for the naming rules: a held and a new leg of one
    contract are added up."""
    options = [
        Option(leg.expiration, expiration_date(leg.expiration), leg.strike, leg.right, leg.quantity)
        for leg in legs
        if leg.expiration is not None and leg.strike is not None and leg.right is not None
    ]
    return Position.of(sum(leg.quantity for leg in legs if leg.stock), options)


def strategy(legs: Sequence[Leg]) -> str:
    """The name of the structure, by the rules of ``s3t.analysis.strategy``."""
    return strategy_name(position(legs))


def date_label(day: date, today: date) -> str:
    """``18 Dec``, and ``15 Jan 27`` in another year than today's."""
    text = f"{day.day} {MONTHS[day.month - 1]}"
    return text if day.year == today.year else f"{text} {day.year % 100:02d}"


def generated_name(underlying: str, legs: Sequence[Leg], today: date) -> str:
    """Strategy, symbol, the first expiration, and the last one when they differ (WB-09)."""
    if not legs:
        return "New ticket"
    name = f"{strategy(legs)} {underlying}"
    days = sorted({expiration_date(leg.expiration) for leg in legs if leg.expiration is not None})
    if not days:
        return name
    name += f" {date_label(days[0], today)}"
    return name if len(days) == 1 else f"{name} / {date_label(days[-1], today)}"


# ---------------------------------------------------------------------- what the market says


@dataclass(frozen=True)
class Quote:
    """One leg's instrument now. Greeks are in trader units per share, as the chain has them."""

    symbol: str | None
    multiplier: float
    bid: float
    ask: float
    iv: float
    iv_source: str
    """own, broker, surface, surface_loose or none."""
    delta: float
    gamma: float
    theta: float
    vega: float
    greeks_source: str
    """own, broker or none."""
    stale: bool
    note: str | None = None
    smile_iv: float = math.nan
    """The IV of the surface's smile at the strike; NaN without a smile, and for stock."""
    smile_loose: bool = False
    """The smile is marked: it misses its quotes by more than the bound."""
    smile_note: str | None = None
    """What is to be said of a value read from the smile: it is loose, the fallback, or read
    beyond the strikes it was fitted on."""
    broker_iv: float = math.nan
    """The broker's IV of the contract, also where ``iv`` is the application's own (WP-1.4): only
    the replica of the platform reads it. NaN where the broker states none, and for stock."""
    received_at: datetime | None = None
    """UTC. When the backend received what the quote shows (the chain's ``Side.received_at``);
    of stock, the event that the price of the underlying is of. None without either."""


@dataclass(frozen=True)
class Expiry:
    """The pricing facts of an expiration now."""

    key: str
    expiration_date: date
    settlement: str
    """am or pm."""
    settles_at: datetime | None
    settled: bool
    forward: float
    tau: float
    df: float
    proportional: bool
    dividends: tuple[tuple[float, float], ...] = ()
    """Years from now to each ex-date up to the expiration, and the cash."""
    american: bool | None = None
    """The exercise style of its root; None when it is not known."""
    atm_iv: float = math.nan
    broker_iv: float = math.nan
    expected_move: float = math.nan
    smile: Slice | None = None
    """The expiration's slice of the application's surface, as the fit left it: its forward and
    its time are those of the fit, some seconds before now. Only the market-implied numbers
    read it (WP-1.4, part 2); the replica of the platform does not."""
    smile_at: datetime | None = None
    """UTC, the time of the data of that fit."""
    smile_why: str | None = None
    """Why there is no smile to read, where there is none: the expiration's quotes are still
    coming, or the subscription budget cuts them (WP-1.4D)."""
    smile_not_live: int = 0
    """The quotes of the smile that the current session of the stream had not confirmed when
    the fit took them (WP-1.5R)."""
    smile_old_after_s: float = math.inf
    """The age of the fit, in seconds, from which a number read from it says so: the surface
    should have fitted again by then (``[surface] max_age_s``; WP-1.5R)."""
    ex_dividends: tuple[tuple[date, float, bool], ...] = ()
    """The ex-dates up to the expiration, each with its cash a share and whether it is
    projected from the last payment: for the assignment flag."""
    stops_trading_at: datetime | None = None
    """UTC. The broker's last trading instant of the expiration's options, where the chain has
    read it (WP-1.5, part 2); None while it is not known. From it on a number of the ticket
    rests on quotes that no longer trade, and says so (decided 2026-12-03; built 2026-12-08,
    the backend session). No rule of the application's own: Cboe moves the time."""


@dataclass(frozen=True)
class Context:
    """Everything of the market that an evaluation reads."""

    at: datetime
    """UTC, the time of the data."""
    today: date
    """The date of the data in New York."""
    kind: str | None
    """stock, etf or index; None while the broker has not been asked."""
    spot: float
    spot_source: str
    quotes: tuple[Quote | None, ...]
    """One per leg of the ticket, in their order; None where nothing is known."""
    expiries: Mapping[str, Expiry]
    notes: tuple[str, ...] = ()
    iv_index: float | None = None
    """The broker's IV index of the underlying, a fraction; None where it states none. Only the
    replica of the platform reads it (WP-1.4)."""
    iv_at: datetime | None = None
    """UTC. When the broker computed its IV figures: the index and the IV per expiration."""
    session_open: datetime | None = None
    """UTC. The open of the regular session that is under way; None outside one. A number of
    the platform's that rests on figures from before it is marked (WP-1.4, part 2)."""
    spot_received_at: datetime | None = None
    """UTC. When the backend received the event that ``spot`` is of; None without a price."""


# ---------------------------------------------------------------------- what comes out


@dataclass(frozen=True)
class LegMark:
    leg: Leg
    symbol: str | None
    multiplier: float
    expiration_date: date | None
    settles_at: datetime | None
    bid: float
    ask: float
    mid: float
    iv: float
    iv_source: str
    delta: float
    gamma: float
    theta: float
    vega: float
    """Per share of one contract, or of one share: delta as a fraction, theta in dollars a
    calendar day, vega in dollars a volatility point (requirements 4.6)."""
    greeks_source: str
    stale: bool
    entry: float
    """Per share: the price its P/L counts from."""
    extrinsic: float
    """Per share: the mid less the intrinsic value at the price of the underlying."""
    note: str | None
    estimated: bool = False
    """The mid is the pricing model's value at the smile's IV, not the quote's: the leg has no
    usable mid. Its IV and Greeks are then the smile's and the model's too."""
    broker_iv: float = math.nan
    """The broker's IV of the contract, beside ``iv`` whatever its source (WP-1.4): what the
    replica of the platform values the leg at. NaN where the broker states none."""
    received_at: datetime | None = None
    """UTC. When the backend received what the leg shows, for the live rule of the page
    (UI-05; WP-1.5R): the quote of an option, the price of the underlying for stock, and for
    an estimated leg the time of the fit that its smile is of. None where it shows nothing."""


@dataclass(frozen=True)
class Totals:
    units: int
    per: float
    """Dollars for one point of the three prices below."""
    mid: float
    natural: float
    limit: float
    """The entry price of the new legs: the entered limit, else the mid."""
    limit_entered: bool
    pnl: float
    """Dollars now, against the entries."""
    extrinsic: float
    """Dollars, positive when sold on balance."""
    delta: float
    gamma: float
    theta: float
    vega: float
    """Of the position, in trader units (``s3t.analysis.units``)."""


@dataclass(frozen=True)
class PayoffFigures:
    horizon: str | None
    """The key of the first expiration; None for stock alone."""
    horizon_at: datetime | None
    exact: bool
    """False with later expirations: the figures are then values of the pricing model."""
    max_profit: float
    max_loss: float
    """Dollars; meaningless where the flag says unlimited."""
    profit_unlimited: bool
    loss_unlimited: bool
    breakevens: tuple[float, ...]
    at_zero: float


@dataclass(frozen=True)
class Margin:
    requirement: float
    """Dollars, of all legs; NaN when it cannot be estimated."""
    effect: float
    """Dollars of buying power the new legs take."""
    method: str
    note: str | None


@dataclass(frozen=True)
class Evaluation:
    ticket: Ticket
    strategy: str
    generated_name: str
    at: datetime
    spot: float
    spot_source: str
    legs: tuple[LegMark, ...]
    """The marks of the legs that count (:attr:`Leg.counts`), in their order: what every figure
    here is made from, and what a reader of the legs is to take (WP-1.6Z)."""
    rows: tuple[LegMark, ...]
    """A mark of every leg of the record, in its order: the legs that count, which are those of
    ``legs``, and among them the legs at zero and the legs left out, each with what the market
    says of it as of any leg. For the rows of a screen and the list of a saved copy's snapshot;
    no figure reads it."""
    totals: Totals
    payoff: PayoffFigures | None
    margin: Margin
    european_formula: bool
    """A stock or ETF option is in the ticket: it is valued as if it could not be exercised
    early (PRC-10)."""
    notes: tuple[str, ...]
    estimated: bool = False
    """A leg is valued by the model: the prices, the P/L, the Greeks, the payoff figures and
    the margin of the ticket contain an estimate."""
    probabilities: tuple[Probability, ...] = ()
    """The probability and risk numbers, one entry per number and model (GEN-06; WP-1.4). Each
    has its own time of data: a simulated one is of an earlier moment than the evaluation. The
    market-implied model's come first, then the replica of the platform's."""
    assignments: tuple[Assignment, ...] = ()
    """The early-assignment flag of each short option that can be exercised early (PRB-06)."""
    dividends: tuple[tuple[date, float, bool], ...] = ()
    """The dividends that the payoff pays the stock of the ticket (a short one owes them): the
    ex-date, the cash a share, and whether it is projected from the last payment. Those that go
    ex after today and up to the first expiration (decided 2026-12-05, WP-1.5R). In the notes
    in words; kept here for the wire of part 2."""
    spot_received_at: datetime | None = None
    """UTC. When the backend received the event that ``spot`` is of (UI-05)."""


@dataclass(frozen=True)
class GridRequest:
    low: float
    high: float
    prices: int = 200
    dates: int = 60
    shift: float = 0.0
    """Volatility points added to every contract's IV."""
    shifts: Mapping[str, float] = field(default_factory=dict)
    """By the key of an expiration: its own shift, in place of ``shift``."""
    strikes: bool = False
    """The strikes of the grid's option legs are put among the prices (WP-1.7R, part 2; decided
    2026-12-14): those within ``low`` and ``high``, of the legs that count and have not
    settled. ``prices`` stays the count of the evenly spaced ones, and the bounds are of
    those: the strikes come on top, one per option leg at the most. A kink of the line at
    expiry then lies on a price of the answer, whatever the range."""


@dataclass(frozen=True)
class Floored:
    """An expiration of a grid in which a shifted IV was held at the floor (PRB-12; WP-1.7R,
    part 2): the shift that was asked is not the shift its legs were valued with."""

    expiration: str
    """The key of the expiration."""
    held: int
    """How many of its option legs in the grid were valued at the floor."""
    legs: int
    """How many option legs of it the grid has. With ``held`` equal to it, a larger shift
    downward changes nothing more."""
    floor: float
    """Volatility points: the IV that a shifted leg is valued at at the least."""


@dataclass(frozen=True)
class Grid:
    at: datetime
    spot: float
    horizon: str | None
    prices: list[float]
    instants: list[datetime]
    """From now to the horizon, evenly."""
    values: list[list[float]]
    """Dollars of P/L to the cent: a row per instant, a value per price."""
    estimated: bool = False
    """A leg of the grid is valued by the model at the smile's IV, its entry included."""
    floored: tuple[Floored, ...] = ()
    """The expirations with a leg whose shifted IV was held at the floor, in the order of
    their dates; empty where no shift reached it."""


# ---------------------------------------------------------------------- the evaluation

_NAN = math.nan


def counted(ticket: Ticket, context: Context) -> tuple[Ticket, Context]:
    """The ticket of the legs that count, and the market of them alone: their quotes, and the
    expirations that they are in. **Every figure of a ticket is made from this pair** (the
    module's header; WP-1.6Z), so a leg at zero or left out cannot reach one: not as a strike,
    not as a second expiration, not as a leg without a price. ``context`` is the market of the
    ticket as it is given, a quote per leg of the record; the pair that comes out is one of
    its own kind, and asking again changes nothing."""
    body = ticket.body
    kept = [
        (leg, quote) for leg, quote in zip(body.legs, context.quotes, strict=True) if leg.counts
    ]
    keys = {leg.expiration for leg, _ in kept if leg.expiration is not None}
    if len(kept) == len(body.legs) and context.expiries.keys() <= keys:
        return ticket, context
    return (
        replace(ticket, body=replace(body, legs=tuple(leg for leg, _ in kept))),
        replace(
            context,
            quotes=tuple(quote for _, quote in kept),
            expiries={key: x for key, x in context.expiries.items() if key in keys},
        ),
    )


def _no_quote(leg: Leg) -> Quote:
    greeks = (1.0, 0.0, 0.0, 0.0) if leg.stock else (_NAN, _NAN, _NAN, _NAN)
    return Quote(
        symbol=None,
        multiplier=1.0 if leg.stock else 100.0,
        bid=_NAN,
        ask=_NAN,
        iv=_NAN,
        iv_source=NONE,
        delta=greeks[0],
        gamma=greeks[1],
        theta=greeks[2],
        vega=greeks[3],
        greeks_source=NONE,
        stale=False,
        note="no data",
    )


def _mid(bid: float, ask: float) -> float:
    """As ``s3t.pricing.moves.mids``: NaN without a bid above zero and an ask at or above it."""
    return (bid + ask) / 2.0 if bid > 0 and ask >= bid else _NAN


class _Model(NamedTuple):
    """The model's value of a leg that has no usable mid."""

    mid: float
    iv: float
    iv_source: str
    greeks: tuple[float, float, float, float]
    note: str


def _model_value(leg: Leg, quote: Quote, expiry: Expiry | None, spot: float) -> _Model | None:
    """The value of an option leg without a usable mid, by the model at the smile's IV; None
    when the smile or the pricing facts of its expiration are missing."""
    iv = quote.smile_iv
    if expiry is None or expiry.settled or leg.strike is None or not (iv == iv and iv > 0):
        return None
    forward, tau, df = expiry.forward, expiry.tau, expiry.df
    if not (math.isfinite(forward) and forward > 0 and math.isfinite(tau) and math.isfinite(df)):
        return None
    call = leg.right == "call"
    value = float(black_price(forward, leg.strike, tau, df, iv, call))
    if not math.isfinite(value):
        return None
    bid, ask = quote.bid, quote.ask
    if bid > 0:
        why = "no ask"
    elif bid == bid or ask == ask:
        why = "no bid"
    else:
        why = "no quote"
    said = [f"{why}: the model's value at the smile's IV"]
    if ask > 0 and value > ask:
        value = ask
        said.append("capped at the ask")
    if bid > 0 and value < bid:
        value = bid
        said.append("not below the bid")
    if quote.smile_note:
        said.append(quote.smile_note)
    one = np.ones(1)
    raw = contract_greeks(
        one * iv,
        one * forward,
        one * leg.strike,
        one * tau,
        one * df,
        one * spot,
        np.array([call]),
        np.array([expiry.proportional]),
        unscheduled=np.array([not expiry.dividends]),
    )
    units = position_units({k: raw[k] for k in ("delta", "gamma", "theta", "vega")}, 1.0, 1.0)
    greeks = tuple(float(units[k][0]) for k in ("delta", "gamma", "theta", "vega"))
    source = SURFACE_LOOSE if quote.smile_loose else SURFACE
    return _Model(value, iv, source, greeks, "; ".join(said))  # type: ignore[arg-type]


def _marks(ticket: Ticket, context: Context) -> tuple[LegMark, ...]:
    body, marks = ticket.body, []
    for leg, quote in zip(body.legs, context.quotes, strict=True):
        expiry = None if leg.expiration is None else context.expiries.get(leg.expiration)
        day = None if leg.expiration is None else expiration_date(leg.expiration)
        if quote is None:
            quote = _no_quote(leg)
        mid = context.spot if leg.stock else _mid(quote.bid, quote.ask)
        iv, iv_source, note = quote.iv, quote.iv_source, quote.note
        greeks = (quote.delta, quote.gamma, quote.theta, quote.vega)
        greeks_source = quote.greeks_source
        model = None
        if not leg.stock and mid != mid:
            model = _model_value(leg, quote, expiry, context.spot)
        if model is not None:
            mid, iv, iv_source, greeks, note = (
                model.mid,
                model.iv,
                model.iv_source,
                model.greeks,
                model.note,
            )
            greeks_source = SURFACE
        if leg.stock:
            extrinsic = 0.0
        else:
            assert leg.strike is not None
            inside = context.spot - leg.strike if leg.right == "call" else leg.strike - context.spot
            extrinsic = (
                max(mid - max(inside, 0.0), 0.0) if mid == mid and inside == inside else _NAN
            )
        entry = leg.cost if leg.held and body.basis == "cost" and leg.cost is not None else mid
        received = quote.received_at
        if model is not None:
            # Its mid, its IV and its Greeks are read from the smile: as old as that fit.
            received = None if expiry is None else expiry.smile_at
        marks.append(
            LegMark(
                leg=leg,
                symbol=quote.symbol,
                multiplier=quote.multiplier,
                expiration_date=day,
                settles_at=None if expiry is None else expiry.settles_at,
                bid=quote.bid,
                ask=quote.ask,
                mid=mid,
                iv=iv,
                iv_source=iv_source,
                delta=greeks[0],
                gamma=greeks[1],
                theta=greeks[2],
                vega=greeks[3],
                greeks_source=greeks_source,
                stale=quote.stale,
                entry=entry,
                extrinsic=extrinsic,
                note=note,
                estimated=model is not None,
                broker_iv=quote.broker_iv,
                received_at=received,
            )
        )
    return tuple(marks)


def units_of(legs: Sequence[Leg]) -> tuple[int, float]:
    """The units of the new legs that count, and the dollars of one point of their price: 100 a
    unit, or the shares when they are stock alone. **Without a new leg that counts there are no
    units and no dollars of a point** (decided 2026-12-14, WP-1.7R, part 1a): there is no order
    to price. Until then this gave one unit of 100 dollars, and what reads "no new legs" from
    the units (the limit's field of the page) never saw it."""
    new = [leg for leg in legs if not leg.held and leg.counts]
    if not new:
        return 0, 0.0
    contracts = [abs(leg.quantity) for leg in new if not leg.stock]
    shares = abs(sum(leg.quantity for leg in new if leg.stock))
    if not contracts:
        return 1, float(shares) if shares else 100.0
    units = math.gcd(*contracts)
    if any(leg.stock for leg in new):
        units = math.gcd(units, shares // 100) if shares and shares % 100 == 0 else 1
    return units, 100.0 * units


def _totals(body: Body, marks: Sequence[LegMark]) -> tuple[Totals, float]:
    """The totals, and the dollars by which an entered limit moves the P/L."""
    units, per = units_of(body.legs)
    new = [m for m in marks if not m.leg.held]
    size = [m.leg.quantity * m.multiplier for m in marks]
    if new:
        mid = -sum(m.leg.quantity * m.multiplier * m.mid for m in new) / per
        natural = (
            -sum(
                m.leg.quantity * m.multiplier * (m.ask if m.leg.quantity > 0 else m.bid)
                for m in new
            )
            / per
        )
    else:
        mid = natural = _NAN
    entered = body.limit is not None and bool(new)
    limit = body.limit if entered and body.limit is not None else mid
    adjust = (limit - mid) * per if entered else 0.0
    options = [(m, s) for m, s in zip(marks, size, strict=True) if not m.leg.stock]
    totals = Totals(
        units=units,
        per=per,
        mid=mid,
        natural=natural,
        limit=limit,
        limit_entered=entered,
        pnl=adjust + sum(s * (m.mid - m.entry) for m, s in zip(marks, size, strict=True)),
        extrinsic=-sum(s * m.extrinsic for m, s in options),
        delta=sum(s * m.delta for m, s in zip(marks, size, strict=True)),
        gamma=sum(s * m.gamma for m, s in zip(marks, size, strict=True)),
        theta=sum(s * m.theta for m, s in zip(marks, size, strict=True)),
        vega=sum(s * m.vega for m, s in zip(marks, size, strict=True)),
    )
    return totals, adjust


def _arrays(
    marks: Sequence[LegMark], context: Context, *, model: bool
) -> tuple[Legs, Carry, list[int]]:
    """The legs that are not settled as arrays of the pricing core, with their places in the
    ticket. ``model`` asks for what a value before the settlement needs: the spot, and of every
    option its IV and its forward. Raises :class:`NotValued`."""
    kept: list[int] = []
    for i, m in enumerate(marks):
        if m.leg.stock:
            kept.append(i)
            continue
        assert m.leg.expiration is not None
        expiry = context.expiries.get(m.leg.expiration)
        if expiry is None:
            raise NotValued(f"no open expiration {m.leg.expiration}")
        if expiry.settled:
            continue
        if not math.isfinite(expiry.tau):
            raise NotValued(f"{m.leg.expiration} has no settlement instant or no forward yet")
        kept.append(i)
    chosen = [marks[i] for i in kept]
    if not chosen:
        raise NotValued("no leg is left to value", final=True)
    for m in chosen:
        if not math.isfinite(m.entry):
            raise NotValued(f"no price for {_describe(m.leg)}")
    option = [(m, _expiry(m.leg, context)) for m in chosen if not m.leg.stock]
    if model:
        if not (math.isfinite(context.spot) and context.spot > 0):
            raise NotValued("no price of the underlying")
        for m, x in option:
            if not math.isfinite(m.iv):
                raise NotValued(f"no IV for {_describe(m.leg)}")
            if not (math.isfinite(x.forward) and math.isfinite(x.df)):
                raise NotValued(f"no forward for {x.key}")
    n = len(chosen)
    # The schedule of the last expiration holds every ex-date while the ticket lives.
    longest = max((x.dividends for _, x in option), key=len, default=())
    most = len(longest)
    tau, df, forward = np.full(n, _NAN), np.full(n, _NAN), np.full(n, _NAN)
    proportional = np.zeros(n, dtype=bool)
    ex_time, ex_amount = np.full((n, most), np.inf), np.zeros((n, most))
    for row, m in enumerate(chosen):
        if m.leg.stock:
            # The shares are paid the dividends that go ex (2026-12-05, WP-1.5R;
            # ``s3t.pricing.payoff``): until then these rows were empty.
            for j, (years, cash) in enumerate(longest):
                ex_time[row, j], ex_amount[row, j] = years, cash
            continue
        x = _expiry(m.leg, context)
        tau[row], df[row], forward[row], proportional[row] = x.tau, x.df, x.forward, x.proportional
        for j, (years, cash) in enumerate(x.dividends):
            ex_time[row, j], ex_amount[row, j] = years, cash
    legs = Legs(
        quantity=np.array([m.leg.quantity for m in chosen], dtype=np.float64),
        multiplier=np.array([m.multiplier for m in chosen], dtype=np.float64),
        stock=np.array([m.leg.stock for m in chosen], dtype=bool),
        strike=np.array([m.leg.strike or _NAN for m in chosen], dtype=np.float64),
        is_call=np.array([m.leg.right == "call" for m in chosen], dtype=bool),
        sigma=np.array([_NAN if m.leg.stock else m.iv for m in chosen], dtype=np.float64),
        entry=np.array([m.entry for m in chosen], dtype=np.float64),
    )
    carry = Carry(context.spot, tau, df, forward, proportional, ex_time, ex_amount)
    return legs, carry, kept


def _expiry(leg: Leg, context: Context) -> Expiry:
    """The expiration of an option leg that :func:`_arrays` has kept."""
    assert leg.expiration is not None
    return context.expiries[leg.expiration]


def _describe(leg: Leg) -> str:
    if leg.stock:
        return "the stock"
    return f"the {leg.strike:g} {leg.right} of {leg.expiration}"


def _first(marks: Sequence[LegMark], kept: Sequence[int], context: Context) -> Expiry | None:
    """The first expiration among these legs."""
    found = [_expiry(marks[i].leg, context) for i in kept if not marks[i].leg.stock]
    return min(found, key=lambda x: x.tau) if found else None


type Curve = tuple[Callable[[np.ndarray], np.ndarray], np.ndarray]
"""Of a payoff with later legs: the P/L at the first expiration in dollars at an array of
prices, and the strikes of the option legs. For who sums over the curve itself and not over the
line through the scan (``s3t.pricing.implied.curve``; WP-1.7R, part 1a)."""


def _payoff(
    marks: Sequence[LegMark], context: Context, adjust: float
) -> tuple[PayoffFigures | None, str | None, Line | None, Curve | None]:
    """The payoff's figures, what is to be said of them, its line for who sums over it, and
    with later legs the curve that the line runs through."""
    if not marks:
        return None, None, None, None
    try:
        legs, carry, kept = _arrays(marks, context, model=False)
        option = ~legs.stock
        several = bool(option.any()) and float(np.ptp(carry.tau[option])) > 0.0
        if several:  # later legs are valued by the model
            legs, carry, kept = _arrays(marks, context, model=True)
    except NotValued as e:
        return None, str(e), None, None
    left_out = len(marks) - len(kept)
    if not math.isfinite(adjust):
        # An entered limit counts from the mid of the new legs, and one of them has none: it
        # has settled (a leg without a price that has not is refused above). Found 2026-12-05:
        # the line was NaN at every price, and a root search on it raised.
        if left_out:
            return (
                None,
                "the limit covers a leg that has settled: nothing is left to count it from",
                None,
                None,
            )
        return None, "the limit has no mid of the new legs to count from", None, None
    with np.errstate(all="ignore"):  # one expiration needs no IV and no forward: NaN is not read
        line = payoff_line(legs, carry, adjust)
    found = payoff_figures(line)
    first = _first(marks, kept, context)
    figures = PayoffFigures(
        horizon=None if first is None else first.key,
        horizon_at=None if first is None else first.settles_at,
        exact=found.exact,
        max_profit=found.max_profit,
        max_loss=found.max_loss,
        profit_unlimited=found.profit_unlimited,
        loss_unlimited=found.loss_unlimited,
        breakevens=found.breakevens,
        at_zero=found.at_zero,
    )
    curve: Curve | None = None
    if not line.exact:
        horizon = line.horizon

        def at_the_horizon(prices: np.ndarray) -> np.ndarray:
            return pnl_grid(legs, carry, [horizon], prices, 0.0, adjust)[0]

        curve = at_the_horizon, np.asarray(legs.strike, dtype=np.float64)[~legs.stock]
    return figures, f"{left_out} settled legs are left out" if left_out else None, line, curve


def _credited(
    marks: Sequence[LegMark], context: Context, figures: PayoffFigures | None
) -> tuple[tuple[tuple[date, float, bool], ...], list[str]]:
    """The dividends that the payoff pays the stock of the ticket, and what is said of them:
    those that go ex after today and up to the first expiration, each with its cash a share
    and whether it is projected (decided 2026-12-05, WP-1.5R). None for a ticket whose shares
    sum to nothing."""
    shares = sum(m.leg.quantity for m in marks if m.leg.stock)
    if not shares or figures is None or figures.horizon is None:
        return (), []
    expiry = context.expiries.get(figures.horizon)
    ahead = tuple(d for d in (expiry.ex_dividends if expiry else ()) if d[0] > context.today)
    what = "the stock is credited" if shares > 0 else "the short stock is debited"
    said = [
        f"{what} with a dividend of {cash:g} a share that goes ex on {day.isoformat()}"
        + (", projected from the last payment" if projected else "")
        for day, cash, projected in ahead
    ]
    return ahead, said


def _series(leg: Leg, mark: LegMark, context: Context) -> Series:
    assert leg.expiration is not None and leg.strike is not None
    expiry = context.expiries.get(leg.expiration)
    morning = expiry is not None and expiry.settlement == "am"
    return Series(
        group="ticket",
        is_call=leg.right == "call",
        strike=leg.strike,
        settle_key=(expiration_date(leg.expiration), 0 if morning else 1),
        cls="index" if context.kind == "index" else "equity",
        multiplier=round(mark.multiplier),
    )


def _requirement(
    marks: Sequence[LegMark], context: Context, config: MarginConfig
) -> tuple[float, str | None]:
    """The Reg-T requirement of these legs in dollars, or NaN and why."""
    positions: dict[Series, int] = {}
    prices: dict[Series, float] = {}
    for m in marks:
        if m.leg.stock:
            continue
        expiry = context.expiries.get(m.leg.expiration or "")
        if expiry is not None and expiry.settled:
            continue
        series = _series(m.leg, m, context)
        positions[series] = positions.get(series, 0) + m.leg.quantity
        prices[series] = m.mid
    positions = {s: q for s, q in positions.items() if q != 0}
    shares = sum(m.leg.quantity for m in marks if m.leg.stock)
    if not positions and not shares:
        return 0.0, None
    if not (math.isfinite(context.spot) and context.spot > 0):
        return _NAN, "no price of the underlying"
    for s in positions:
        if not math.isfinite(prices[s]):
            return _NAN, f"no price for the {s.strike:g} {'call' if s.is_call else 'put'}"
    return group_requirement(positions, context.spot, prices, config, shares), None


def _margin(
    marks: Sequence[LegMark], totals: Totals, context: Context, config: MarginConfig
) -> Margin:
    method = f"Reg-T estimate, {config.broker} rules"
    if context.kind is None:
        return Margin(_NAN, _NAN, method, "the underlying is not known yet")
    everything, why = _requirement(marks, context, config)
    if why is not None:
        return Margin(_NAN, _NAN, method, why)
    new = [m for m in marks if not m.leg.held]
    if not new:
        return Margin(everything, 0.0, method, None)
    held, why = _requirement([m for m in marks if m.leg.held], context, config)
    cash = totals.limit * totals.per  # what the new legs bring at their entry price
    if why is None and not math.isfinite(cash):
        why = "no price for the new legs"
    stock = sum(m.leg.quantity * context.spot for m in new if m.leg.stock)
    return Margin(everything, everything - held - cash - stock, method, why)


def _early_exercise(body: Body, context: Context) -> bool:
    """Whether an option of the ticket can be exercised early: its root is American, or the
    style is not known and the underlying is no index."""
    for leg in body.legs:
        if leg.expiration is None:
            continue
        expiry = context.expiries.get(leg.expiration)
        style = None if expiry is None else expiry.american
        if style is True or (style is None and context.kind != "index"):
            return True
    return False


def _can_be_exercised(expiry: Expiry | None, context: Context) -> bool:
    style = None if expiry is None else expiry.american
    return style is True or (style is None and context.kind != "index")


def _assignments(marks: Sequence[LegMark], context: Context) -> tuple[Assignment, ...]:
    """The early-assignment flag of each short option that can be exercised early (PRB-06;
    product definition 6.4; research D, Q5). A screen in three states with the dollars at
    stake, never a probability.

    - A short call in the money with an ex-dividend date before its expiration: a holder gains
      the dividend by exercising and gives up the option's time value. High when the time value
      is below the next dividend, watch when below twice it.
    - A short put in the money: a holder gains the interest on the strike to the expiration,
      K (1 - DF). High when the time value is below it, watch when below twice it.
    - Else low. Held and new legs of one contract count together: what is short on balance.
    """
    net: dict[tuple[str, float, str], int] = {}
    first: dict[tuple[str, float, str], LegMark] = {}
    for m in marks:
        leg = m.leg
        if leg.stock or leg.expiration is None or leg.strike is None or leg.right is None:
            continue
        key = (leg.expiration, float(leg.strike), leg.right)
        net[key] = net.get(key, 0) + leg.quantity
        first.setdefault(key, m)
    out: list[Assignment] = []
    for key, quantity in sorted(net.items()):
        expiration, strike, right = key
        expiry = context.expiries.get(expiration)
        if quantity >= 0 or not _can_be_exercised(expiry, context):
            continue
        if expiry is not None and expiry.settled:
            continue
        mark, contracts = first[key], -quantity
        size = mark.multiplier * contracts

        def flag(
            state: Literal["high", "watch", "low"] | None,
            *,
            mark: LegMark = mark,
            contracts: int = contracts,
            size: float = size,
            expiration: str = expiration,
            strike: float = strike,
            right: str = right,
            reason: str | None = None,
            dollars: float | None = None,
            ex_date: date | None = None,
            estimated: bool = False,
            notes: tuple[str, ...] = (),
        ) -> Assignment:
            value = mark.extrinsic
            return Assignment(
                symbol=mark.symbol,
                expiration=expiration,
                strike=strike,
                right=right,  # type: ignore[arg-type]  # a leg's right is call or put
                contracts=contracts,
                state=state,
                reason=reason,
                dollars=dollars,
                extrinsic=value * size if math.isfinite(value) else None,
                ex_date=ex_date,
                estimated=estimated or (state is not None and mark.estimated),
                notes=notes,
            )

        spot, value = context.spot, mark.extrinsic
        if not (math.isfinite(spot) and spot > 0):
            out.append(flag(None, reason="the underlying has no price"))
            continue
        if not math.isfinite(value):
            out.append(flag(None, reason="the contract has no price"))
            continue
        said = ("its time value rests on the pricing model's value",) if mark.estimated else ()
        inside = spot > strike if right == "call" else spot < strike
        if not inside:
            out.append(flag("low", notes=("out of the money", *said)))
            continue
        if right == "call":
            ahead = [d for d in (expiry.ex_dividends if expiry else ()) if d[0] > context.today]
            if not ahead:
                out.append(flag("low", notes=("no ex-dividend date before the expiration", *said)))
                continue
            day, cash, projected = min(ahead)
            stake, what = cash, f"the dividend of {cash:g} a share that goes ex on {day}"
            if projected:
                said = (*said, "the dividend is projected from the last payment")
        else:
            df = math.nan if expiry is None else expiry.df
            if not math.isfinite(df):
                out.append(flag(None, reason="no discount factor to the expiration"))
                continue
            day, projected = None, False
            stake = strike * (1 - df)
            what = f"the interest of {stake:.2f} a share on the strike to the expiration"
        state: Literal["high", "watch", "low"]
        state = "high" if value < stake else "watch" if value < 2 * stake else "low"
        out.append(
            flag(
                state,
                dollars=stake * size,
                ex_date=day,
                estimated=projected,
                notes=(f"a time value of {value:.2f} a share against {what}", *said),
            )
        )
    return tuple(out)


_failures = 0


def model_failures() -> int:
    """How often a model's numbers could not be made since the process started."""
    return _failures


def _model_failed(model: str, error: Exception) -> str:
    """Count and log an error of a model, and give the reason that its numbers carry."""
    global _failures
    _failures += 1
    if _failures % LOG_EVERY == 1:
        LOG.error(
            "ticket: the model %s failed (%d failures so far)", model, _failures, exc_info=error
        )
    return f"{FAILED} ({type(error).__name__})"


def _numbers(
    model: str,
    version: str,
    kinds: Sequence[Kind],
    at: datetime,
    make: Callable[[], Sequence[Probability]],
) -> tuple[Probability, ...]:
    """One model's numbers, made apart from everything else of the ticket (the rule of the
    evaluation, WP-1.5R): an error gives each of the model's main numbers with no value and the
    reason, and a value that is not finite does not leave it."""
    try:
        return sound(make())
    except Exception as e:
        reason = _model_failed(model, e)
        return tuple(no_number(model, version, kind, at, reason) for kind in kinds)


MARKET_KINDS: tuple[Kind, ...] = ("pop", "expected_pl", "cvar")
PLATFORM_KINDS: tuple[Kind, ...] = ("pop", "p50", "cvar")
_NEW_YORK = ZoneInfo("America/New_York")


def stopped_trading(context: Context, keys: Sequence[str]) -> tuple[str, ...]:
    """What is to be said of these expirations whose options no longer trade (the module's
    header): from the broker's last trading instant on, until the expiration settles."""
    said: list[str] = []
    for key in sorted(set(keys)):
        expiry = context.expiries.get(key)
        stops = None if expiry is None else expiry.stops_trading_at
        if expiry is None or stops is None or expiry.settled or context.at < stops:
            continue
        local = stops.astimezone(_NEW_YORK)
        said.append(
            f"the options of {key} stopped trading at {local:%H:%M} New York on "
            f"{local:%Y-%m-%d} (the broker's time): this number rests on their last quotes"
        )
    return tuple(said)


def _with_said(numbers: Sequence[Probability], said: Sequence[str]) -> tuple[Probability, ...]:
    """Each number with a value says these, once and last; its value and marks stay."""
    if not said:
        return tuple(numbers)
    return tuple(
        p if p.value is None else replace(p, notes=(*(n for n in p.notes if n not in said), *said))
        for p in numbers
    )


def stopped_of(ticket: Ticket, context: Context) -> tuple[str, ...]:
    """:func:`stopped_trading` of the expirations of the ticket's legs that count."""
    ticket, context = counted(ticket, context)
    keys = [leg.expiration for leg in ticket.body.legs if leg.expiration is not None]
    return stopped_trading(context, keys)


def with_run(
    numbers: tuple[Probability, ...],
    outcome: Outcome | None,
    revision: int,
    rules: Rules,
    figures: PayoffFigures | None,
    said: Sequence[str] = (),
) -> tuple[Probability, ...]:
    """The numbers with the latest run of the platform's simulation in them
    (``s3t.analysis.replica.with_simulation``), under the same rule: an error leaves every other
    number, and the two that waited for the run say that the model failed. ``said``: what the
    ticket's numbers say of quotes that no longer trade (:func:`stopped_trading`), which the
    run's numbers say too."""
    try:
        found = sound(platform.with_simulation(numbers, outcome, revision, rules, figures))
    except Exception as e:
        reason = _model_failed(platform.MODEL, e)
        return tuple(
            no_number(p.model, p.version, p.kind, p.at, reason)
            if p.model == platform.MODEL and p.reason == platform.NOT_YET
            else p
            for p in numbers
        )
    return _with_said(found, said)


def evaluate(
    ticket: Ticket,
    context: Context,
    margin: MarginConfig,
    *,
    replica: Rules | None = None,
    implied: float | None = None,
) -> Evaluation:
    """Everything the ticket shows, from what the market says now. With the rules of the
    replica it has the platform mode's numbers too (``s3t.analysis.replica``): POP, and P50 and
    CVaR as "not computed yet", which the service replaces when its simulation has run. With
    ``implied``, the tail of its CVaR, it has the market-implied model's numbers before them
    (``s3t.analysis.implied``). The two models read different figures of the context.

    The figures are those of the legs that count (:func:`counted`): from the second line on,
    ``ticket`` and ``context`` are that pair, and nothing below it knows of another leg."""
    record, rows = ticket, _marks(ticket, context)
    ticket, context = counted(ticket, context)
    body = ticket.body
    marks = tuple(m for m in rows if m.leg.counts)
    totals, adjust = _totals(body, marks)
    figures, payoff_note, line, curve = _payoff(marks, context, adjust)
    notes = list(context.notes)
    if payoff_note is not None:
        notes.append(f"payoff: {payoff_note}")
    credited, said = _credited(marks, context, figures)
    notes += [f"payoff: {line_}" for line_ in said]
    estimated = sum(m.estimated for m in marks)
    if estimated:
        legs = "1 leg has" if estimated == 1 else f"{estimated} legs have"
        notes.append(
            f"estimated: {legs} no usable mid and the model's value at the smile's IV; the "
            "prices, the P/L, the Greeks, the payoff and the margin contain it"
        )
    return Evaluation(
        ticket=record,
        strategy=strategy(body.legs),
        generated_name=generated_name(ticket.underlying, body.legs, context.today),
        at=context.at,
        spot=context.spot,
        spot_source=context.spot_source,
        legs=marks,
        rows=rows,
        totals=totals,
        payoff=figures,
        margin=_margin(marks, totals, context, margin),
        european_formula=_early_exercise(body, context),
        notes=tuple(notes),
        estimated=bool(estimated),
        probabilities=_with_said(
            (
                *_market_numbers(
                    implied, marks, context, line, figures, payoff_note, estimated, credited, curve
                ),
                *_platform_numbers(replica, marks, totals, context, estimated),
            ),
            stopped_of(ticket, context),
        ),
        assignments=_assignments(marks, context),
        dividends=credited,
        spot_received_at=context.spot_received_at,
    )


def _market_numbers(
    implied: float | None,
    marks: Sequence[LegMark],
    context: Context,
    line: Line | None,
    figures: PayoffFigures | None,
    payoff_note: str | None,
    estimated: int,
    credited: Sequence[tuple[date, float, bool]],
    curve: Curve | None,
) -> tuple[Probability, ...]:
    if implied is None:
        return ()
    return _numbers(
        market.MODEL,
        market.VERSION,
        MARKET_KINDS,
        context.at,
        lambda: market.probabilities(
            marks,
            context,
            line,
            figures,
            payoff_note,
            bool(estimated),
            implied,
            credited=credited,
            curve=curve,
        ),
    )


def _platform_numbers(
    replica: Rules | None,
    marks: Sequence[LegMark],
    totals: Totals,
    context: Context,
    estimated: int,
) -> tuple[Probability, ...]:
    if replica is None:
        return ()
    return _numbers(
        platform.MODEL,
        platform.VERSION,
        PLATFORM_KINDS,
        context.at,
        lambda: platform.probabilities(marks, totals, context, bool(estimated), replica),
    )


def check_grid(request: GridRequest, most_prices: int, most_dates: int) -> None:
    """Raises :class:`TicketInvalid` for a request that is out of bounds."""
    if not (math.isfinite(request.low) and math.isfinite(request.high)):
        raise TicketInvalid("the price range is two numbers")
    if not 0.0 <= request.low < request.high:
        raise TicketInvalid("the price range rises from zero or above")
    if not 2 <= request.prices <= most_prices:
        raise TicketInvalid(f"a grid has 2 to {most_prices} prices")
    if not 1 <= request.dates <= most_dates:
        raise TicketInvalid(f"a grid has 1 to {most_dates} dates")
    for shift in (request.shift, *request.shifts.values()):
        if not (math.isfinite(shift) and abs(shift) <= MOST_SHIFT):
            raise TicketInvalid(f"a shift is at most {MOST_SHIFT:g} volatility points")


ON_PRICE = 1e-9
"""How near to an evenly spaced price a strike must lie to take its place, as a share of the
strike (of 1 below a strike of 1): ``linspace`` puts a price that is meant to be a strike about
1e-13 of it off."""


def with_strikes(prices: np.ndarray, strikes: np.ndarray) -> np.ndarray:
    """Evenly spaced prices with the strikes among them that lie from the first price to the
    last (``GridRequest.strikes``): rising, each price once. A strike within :data:`ON_PRICE`
    of a price between the two ends takes its place, so that the price is the strike itself;
    the two ends stay the numbers that were asked."""
    out = np.array(prices, dtype=np.float64)
    more: list[float] = []
    for strike in np.unique(strikes).tolist():
        if not out[0] <= strike <= out[-1]:
            continue
        nearest = int(np.argmin(np.abs(out - strike)))
        if abs(float(out[nearest]) - strike) > ON_PRICE * max(1.0, abs(strike)):
            more.append(strike)
        elif 0 < nearest < out.size - 1:
            out[nearest] = strike
    return np.sort(np.concatenate((out, more))) if more else out


def _floored(
    marks: Sequence[LegMark], kept: Sequence[int], legs: Legs, shift: np.ndarray
) -> tuple[Floored, ...]:
    """The expirations of a grid with a leg whose shifted IV is held at the floor, in the
    order of their dates and, on one date, of their keys (two roots of an index: until
    2026-12-23 in the order of the legs), each with how many of its option legs are."""
    found: dict[str, list[int]] = {}
    for mark, is_held in zip(
        (marks[i] for i in kept), held_at_the_floor(legs, shift).tolist(), strict=True
    ):
        if mark.leg.expiration is None:
            continue
        counts = found.setdefault(mark.leg.expiration, [0, 0])
        counts[0] += bool(is_held)
        counts[1] += 1
    return tuple(
        Floored(key, found[key][0], found[key][1], SIGMA_FLOOR / POINT)
        for key in sorted(found, key=lambda key: (expiration_date(key), key))
        if found[key][0]
    )


def not_valued(ticket: Ticket, context: Context) -> NotValued | None:
    """What a grid of the ticket would be refused with now: a leg without a price or an IV, an
    expiration without its forward. None when the ticket can be valued. It is the test of "can
    be valued" for a question that waits for the quotes of a ticket (WP-1.8, part 2)."""
    ticket, context = counted(ticket, context)
    try:
        _arrays(_marks(ticket, context), context, model=True)
    except NotValued as e:
        return e
    return None


def grid(ticket: Ticket, context: Context, request: GridRequest) -> Grid:
    """The P/L of the ticket over price and date in one call (PRC-09), with the what-if shifts
    (PRB-12): of its legs that count (:func:`counted`). Raises :class:`NotValued`."""
    ticket, context = counted(ticket, context)
    marks = _marks(ticket, context)
    _, adjust = _totals(ticket.body, marks)
    legs, carry, kept = _arrays(marks, context, model=True)
    first = _first(marks, kept, context)
    times = np.zeros(1) if first is None else np.linspace(0.0, first.tau, request.dates)
    prices = np.linspace(request.low, request.high, request.prices)
    if request.strikes:
        # Of the legs of the grid: those that count and have not settled.
        prices = with_strikes(prices, np.asarray(legs.strike, dtype=np.float64)[~legs.stock])
    shift = np.array(
        [request.shifts.get(marks[i].leg.expiration or "", request.shift) * POINT for i in kept]
    )
    values = pnl_grid(legs, carry, times, prices, shift, adjust)
    if not np.all(np.isfinite(values)):
        raise NotValued("the grid has values that are no numbers")
    return Grid(
        at=context.at,
        spot=context.spot,
        horizon=None if first is None else first.key,
        prices=prices.tolist(),
        instants=[context.at + float(t) * YEAR for t in times],
        values=np.round(values, 2).tolist(),
        estimated=any(marks[i].estimated for i in kept),
        floored=_floored(marks, kept, legs, shift),
    )


@dataclass(frozen=True)
class BelowRequest:
    """The probability that the underlying is below each of some prices, at an expiration of
    the ticket and at dates before it (PRB-15)."""

    low: float
    high: float
    prices: int = 200
    dates: int = 1
    """1: the expiration alone. More: that many instants from now to its settlement, evenly
    spaced, as the columns of a P/L grid to the same expiration are."""
    expiration: str | None = None
    """The key of an expiration of the ticket; None: its first one."""
    model: str = market.MODEL
    """``market_implied`` or ``tastytrade_replica``. The replica answers at the expiration
    only: it has no rule for an earlier date."""
    shown: int | None = None
    """The column whose date the asker shows, counted from 0, the column of now (WB-16: the
    selected date of the payoff panel). The expirations around that date are put in use for
    it, and only around that one: a date between two expirations that nothing uses has no
    value and says why (WP-1.4D). None: the first date after now."""


@dataclass(frozen=True)
class Below:
    model: str
    version: str
    at: datetime
    spot: float
    expiration: str
    prices: list[float]
    columns: tuple[market.Column, ...]
    """One per instant, in the order of time; the last one is the expiration."""


def check_below(request: BelowRequest, most_prices: int, most_dates: int) -> None:
    """Raises :class:`TicketInvalid` for a request that is out of bounds."""
    if not (math.isfinite(request.low) and math.isfinite(request.high)):
        raise TicketInvalid("the price range is two numbers")
    if not 0.0 < request.low < request.high:
        raise TicketInvalid("the price range rises from above zero")
    if not 2 <= request.prices <= most_prices:
        raise TicketInvalid(f"2 to {most_prices} prices")
    if not 1 <= request.dates <= most_dates:
        raise TicketInvalid(f"1 to {most_dates} dates")
    if request.shown is not None and not 0 <= request.shown < request.dates:
        raise TicketInvalid("the column that is shown is one of the dates")
    if request.model not in (market.MODEL, platform.MODEL):
        raise TicketInvalid(f"the models are {market.MODEL} and {platform.MODEL}")


def below_instants(
    context: Context, expiry: Expiry | None, request: BelowRequest
) -> tuple[list[datetime], datetime]:
    """The instants of the columns before the expiration's, the first of them now, and the
    instant of the expiration's own column."""
    at = context.at
    settles = None if expiry is None else expiry.settles_at
    last = settles if settles is not None and settles > at else at
    steps = request.dates
    if steps <= 1:
        return [], last
    return [at + (last - at) * (i / (steps - 1)) for i in range(steps - 1)], last


def shown_date(context: Context, expiry: Expiry | None, request: BelowRequest) -> datetime | None:
    """The date before the expiration that a question is about: the column it names, or the
    first after now. None where it asks at now or at the expiration only."""
    instants, _ = below_instants(context, expiry, request)
    index = request.shown if request.shown is not None else 1
    if not 0 < index < len(instants):
        return None
    return instants[index]


def _column(model: str, when: datetime, make: Callable[[], market.Column]) -> market.Column:
    """One column of one model, under the rule of the evaluation: an error, or a value that is
    not finite, is a column without values and the reason."""
    try:
        found = make()
    except Exception as e:
        return market.no_column(when, _model_failed(model, e))
    if found.values is not None and not all(map(math.isfinite, found.values)):
        return market.no_column(when, NO_NUMBER)
    return found


def below(
    ticket: Ticket,
    context: Context,
    request: BelowRequest,
    dated: Callable[[datetime], Any],
    replica: Rules | None,
) -> Below:
    """P(below each price) at the expiration and at the dates before it. ``dated`` gives the
    facts of a date that is no expiration (``ChainView.dated``). Raises :class:`TicketInvalid`
    for an expiration that is not the ticket's: one that only legs that do not count are in is
    none of its expirations (:func:`counted`)."""
    ticket, context = counted(ticket, context)
    keys = sorted(
        {leg.expiration for leg in ticket.body.legs if leg.expiration},
        key=lambda k: expiration_date(k),
    )
    key = request.expiration or (keys[0] if keys else None)
    if key is None:
        raise TicketInvalid("the ticket has no option leg: there is no expiration to ask at")
    if key not in keys:
        raise TicketInvalid(f"{key} is no expiration of this ticket")
    expiry = context.expiries.get(key)
    prices = np.linspace(request.low, request.high, request.prices).tolist()
    at = context.at
    instants, last = below_instants(context, expiry, request)
    columns: list[market.Column] = []
    replica_model = request.model == platform.MODEL
    for when in instants:
        if replica_model:
            reason = "the platform model has no rule for a date before the expiration"
            columns.append(market.no_column(when, reason))
        elif when <= at:  # now: the price is known
            now = tuple(100.0 if p > context.spot else 0.0 for p in prices)
            known = math.isfinite(context.spot)
            columns.append(
                market.Column(when, now, None, False, None, None, False, (), ("the price of now",))
                if known
                else market.no_column(when, "the underlying has no price")
            )
        else:
            columns.append(
                _column(
                    market.MODEL,
                    when,
                    lambda when=when: market.date_column(when, prices, dated(when)),
                )
            )
    if replica_model:
        if replica is None:
            columns.append(market.no_column(last, "the platform mode is not configured"))
        else:
            rules = replica

            def of_platform() -> market.Column:
                values, reason, weak = platform.below(prices, context, key, rules)
                return market.Column(
                    last,
                    values,
                    reason,
                    False,
                    None,
                    None,
                    bool(weak) and values is not None,
                    weak if values is not None else (),
                    platform.BELOW_ASSUMPTIONS if values is not None else (),
                )

            columns.append(_column(platform.MODEL, last, of_platform))
    else:
        columns.append(
            _column(market.MODEL, last, lambda: market.expiration_column(last, prices, expiry, at))
        )
    stopped = stopped_trading(context, [key])
    if stopped and columns[-1].values is not None:
        columns[-1] = replace(columns[-1], notes=(*columns[-1].notes, *stopped))
    version = platform.VERSION if replica_model else market.VERSION
    return Below(request.model, version, at, context.spot, key, prices, tuple(columns))


def snapshot(evaluation: Evaluation, context: Context) -> dict[str, Any]:
    """The context that is stored with a saved ticket (STO-05): the underlying's price, the IV
    figures, the legs' quotes and Greeks, the time. A number that is missing is null. Since
    WP-1.4 also the broker's IV figures and the probability numbers, each with its model, the
    model's version, its seed and its own time of data (GEN-06); since part 2 what a number is
    about (a price, a date) and the assignment flags. New keys under the same format number:
    a stored snapshot without them is an older one.

    ``legs`` has an entry for every leg of the record, in its order, so that it lies beside the
    saved body leg by leg: a leg at zero and a leg left out are saved with the ticket (decided
    2026-12-09, WP-1.6Z). Everything else, the expirations too, is of the legs that count."""
    _, context = counted(evaluation.ticket, context)

    def number(x: float) -> float | None:
        return x if math.isfinite(x) else None

    totals = evaluation.totals
    figures = evaluation.payoff
    return {
        "v": FORMAT,
        "at_us": to_micros(evaluation.at),
        "spot": number(evaluation.spot),
        "spot_source": evaluation.spot_source,
        "estimated": evaluation.estimated,
        "iv_index": context.iv_index,
        "iv_at_us": None if context.iv_at is None else to_micros(context.iv_at),
        "probabilities": [
            {
                "model": p.model,
                "version": p.version,
                "kind": p.kind,
                "value": None if p.value is None else number(p.value),
                "reason": p.reason,
                "at_us": to_micros(p.at),
                "iv_at_us": None if p.iv_at is None else to_micros(p.iv_at),
                "estimated": p.estimated,
                "unreliable": p.unreliable,
                "notes": list(p.notes),
                "paths": p.paths,
                "seed": p.seed,
                "level": p.level,
                "level_of": p.level_of,
                "horizon_us": None if p.horizon is None else to_micros(p.horizon),
            }
            for p in evaluation.probabilities
        ],
        "assignments": [
            {
                "symbol": a.symbol,
                "expiration": a.expiration,
                "strike": a.strike,
                "right": a.right,
                "contracts": a.contracts,
                "state": a.state,
                "reason": a.reason,
                "dollars": a.dollars,
                "extrinsic": a.extrinsic,
                "ex_date": None if a.ex_date is None else a.ex_date.isoformat(),
                "estimated": a.estimated,
                "notes": list(a.notes),
            }
            for a in evaluation.assignments
        ],
        "legs": [
            {
                "symbol": m.symbol,
                "bid": number(m.bid),
                "ask": number(m.ask),
                "mid": number(m.mid),
                "iv": number(m.iv),
                "iv_source": m.iv_source,
                "delta": number(m.delta),
                "gamma": number(m.gamma),
                "theta": number(m.theta),
                "vega": number(m.vega),
                "greeks_source": m.greeks_source,
                "stale": m.stale,
                "estimated": m.estimated,
                "broker_iv": number(m.broker_iv),
            }
            for m in evaluation.rows
        ],
        "expirations": [
            {
                "key": x.key,
                "forward": number(x.forward),
                "atm_iv": number(x.atm_iv),
                "broker_iv": number(x.broker_iv),
                "expected_move": number(x.expected_move),
            }
            for x in sorted(context.expiries.values(), key=lambda x: x.key)
        ],
        "totals": {
            "units": totals.units,
            "mid": number(totals.mid),
            "natural": number(totals.natural),
            "limit": number(totals.limit),
            "limit_entered": totals.limit_entered,
            "delta": number(totals.delta),
            "gamma": number(totals.gamma),
            "theta": number(totals.theta),
            "vega": number(totals.vega),
            "max_profit": None if figures is None else number(figures.max_profit),
            "max_loss": None if figures is None else number(figures.max_loss),
            "breakevens": [] if figures is None else list(figures.breakevens),
            "requirement": number(evaluation.margin.requirement),
        },
    }
