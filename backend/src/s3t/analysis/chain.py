"""The option chain's views: quotes, own IV and Greeks by expiration and strike window (WP-1.2).

Requirements: MKT-04 (own IV and Greeks per flush, one array call), MKT-05 (an index), MKT-06
(stale quotes), PRC-13 (the broker's Greeks as a marked fallback), SUB-05 (windows, never a
whole chain), REF-03 (earnings and ex-dividend dates), PRF-03. Proposed and decided 2026-11-28
(owner; requirements, section 3, "The chain package").

**A view** is opened on an underlying and says what it asks (:class:`Asked`): up to
``most_windows`` windows, the rows of the expiration list that are in view, and, for a ticket,
its own contracts and the expirations in use. A window is an expiration and a range of strikes,
or the ``around_strikes`` strikes each side of the money when it names no range; it holds
``most_strikes`` at most. A view gives a snapshot and then the parts that changed: the head (the
underlying), the expirations, the rows, the notes.

**What a view asks can change while it runs** (:meth:`ChainView.change`; decided 2026-12-02 and
2026-12-03, owner; WP-1.4D, part 2). A window is the rows that the page has in view, so it
moves with a scroll; until then a changed window was a new view. The rows that came in are sent
as changed rows. The demand follows the need (requirements, section 3, "The subscription demand
by need"): nothing is asked of an expiration that no view shows or uses.

**One service for all views.** It holds the union of the views' contracts, one taker of the market
state and one call of the pricing core per flush (s3t.pricing.chain.contract_values), over every
contract that is due:

- its bid or its ask changed (a change of sizes alone is not);
- the forward of its expiration moved by ``FORWARD_MOVE`` or more since it was computed;
- it was computed ``RECOMPUTE_S`` seconds ago or more;
- it was never computed.

From the settlement instant of its expiration on, nothing is computed: the quotes are shown
without an IV (product definition 11.1). The flush runs on the event loop; its time is in the
status (PRF-03, PRF-05).

**The forward of an expiration** is the latest surface fit's, scaled by the move of the spot since
that fit. Without one, a stock or an ETF takes the model forward from its spot, its dividend
schedule and the rate curve; an index has none until the first fit, which comes a few seconds
after the watch (MKT-05: its price is its last trade, its forward from parity). The service takes
a watch on the surface of every underlying it holds (``s3t.analysis.surface``) and tells it what
its views need: the row of every expiration that has a window or whose row of the list is in
view (five strikes: the forward, an at-the-money IV, the expected move), and a smile of every
expiration in use. An expiration that is not asked has the model forward or none. An adjusted
root is not in the surface and has no forward of its own.

**The expected move** of an expiration is the straddle blend of its five strikes where their
quotes are there, and else the underlying's price times the broker's IV of the expiration times
the root of the time: another rule, named so on every row (``s3t.pricing.moves``).

**Greeks** are spot Greeks in trader units with a multiplier and a quantity of 1, that is per
share: delta as a fraction, gamma per dollar, theta in dollars a calendar day, vega in dollars a
volatility point (requirements 4.6). Where the own inversion fails, the broker's Greeks are shown
and marked as the broker's (PRC-13); they are taken to be in the same units, which WP-1.9 checks.

**The subscriptions.** One consumer of the feed, ``chain``, in the class of the views, for the
open views. The underlying's quote and trade come before everything. Then the quotes: of a
ticket's own contracts, one each, and of the rows of the windows, call and put, from the money
outwards. Then the broker's Greeks: of a ticket's contracts when the ticket asks for them (the
replica of the platform reads the broker's IV of a leg), and of the rows by ``broker_greeks``,
by default those whose own inversion failed (decision 10 of 2026-12-02, taken 2026-12-03). Then
the trade (the day's volume) of the rows of the views that show the columns of open interest and
volume. A budget that is short cuts from the end. The pairs of the windows follow a scroll and
are marked as resting for the feed (``s3t.subs.feed``); those of a ticket are not. The consumer
is registered before the surface's, so the visible rows come first in their class.

**A closed view** lets its pairs go at once, and the feed holds them for its hold (SUB-04; decided
2026-12-02, WP-1.4D): the consumer asks for it. With its last view an underlying goes, with its
contracts and its watch of the surface. A view that comes back within the hold costs no
subscription change and finds the quotes in the market state; the underlying is made again from
the documents that the registry holds, and its values are computed in its first flush. Until
2026-12-03 the service had a grace period of its own (``[chain] grace_s``, a second consumer
``chain-held`` in the background class), which kept the underlying alive with it.

**Stale** (MKT-06): a quote older than ``stale_after_s``. Its age runs from its own bid or ask
time where the feed gives one and from its receipt otherwise. The quotes of SPXW options carry no
time (note B), and the first event after a subscription has a fresh receipt time though its value
can be hours old: such a value is not caught.

**Open interest** is no subscription of a view (SUB-06; decided 2026-12-04, WP-1.5): it is
collected once a day (``s3t.analysis.interest``). A view that shows the column asks for the
sweep of each expiration it has a window on, and every row is filled from what was collected,
whichever view asks it. An expiration says of which day its figures are, and that a sweep runs.

**The last trading instant** of an expiration is the broker's (decided 2026-12-03: read the
field, state no rule). The chain of an equity or an index does not state it, so one contract is
read for an expiration that has a window, and for one whose row of the list is in view, or that
a ticket's leg is in (2026-12-08), and that expires within ``stops_within_days`` days: there the
instant matters. Once a day each.

Without a view the service does nothing: no consumer, no taker, no watch, no task.
"""

import asyncio
import logging
import math
import time
from collections import Counter, deque
from collections.abc import Callable, Coroutine, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any, Literal, NamedTuple
from zoneinfo import ZoneInfo

import numpy as np

from s3t.analysis.interest import OpenInterest
from s3t.analysis.surface import SurfaceFit, SurfaceService, Watch, spot_of
from s3t.analysis.units import position_units
from s3t.broker.instruments import Expiration, OptionChain, Security
from s3t.broker.interface import (
    BrokerError,
    BrokerUnavailable,
    EventType,
    ForbiddenCall,
    MarketMetrics,
    NotFound,
    RateLimited,
    Sub,
    TimeOfDay,
)
from s3t.broker.limits import Sleep
from s3t.config import ChainConfig
from s3t.market.registry import Instruments
from s3t.market.settlement import settles_at
from s3t.market.state import Changes, MarketState
from s3t.pricing import Dividend, model_forward, pv_dividends, pv_dividends_dr, tau_cal
from s3t.pricing.black76 import FAIL_NAMES, FAIL_OK
from s3t.pricing.chain import contract_values
from s3t.pricing.moves import METHOD, METHOD_IV, expected_move, from_iv, mids
from s3t.pricing.rates import RateCurve
from s3t.pricing.surface import FAIL, SSVI, Slice, Surface
from s3t.refdata.calendar import ExchangeCalendar
from s3t.refdata.dividends import Dividends
from s3t.refdata.metrics import Metrics, next_report
from s3t.subs.feed import Demand, Feed, Priority, Reader, Reduction

CONSUMER = "chain"
RECOMPUTE_S = 30.0
"""A contract is computed again when its values are this old, so that time passes in them."""
FORWARD_MOVE = 1e-4
"""... or when the forward of its expiration has moved by this share: 1 basis point."""
LOOK_S = 1.0
"""A view looks this often for stale marks that flipped and for cuts of the budget."""
HEAD_S = 5.0
"""The expirations' figures are made again this often: forward, expected move, IVs."""
INFOS_S = 1.0
"""... and no more often than this when the quotes of a row of the list come in (below)."""
GRANT_WAIT_S = 1.0
"""A snapshot waits this long at most for the feed to grant what its view asks."""
SPOT_WAIT_S = 3.0
"""How long a new underlying waits for its price before the windows around the money are set."""
RETRY_S = 30.0
LOG_EVERY = 100
SOLVER_LOGGER = "s3t.pricing.bsm"

OWN, BROKER, NONE = "own", "broker", "none"
type Source = Literal["own", "broker", "none"]
type NoteKind = Literal["unknown", "unreachable", "cut", "left_out", "window"]

_NY = ZoneInfo("America/New_York")
_QUOTE, _TRADE, _SUMMARY, _GREEKS = (
    EventType.QUOTE,
    EventType.TRADE,
    EventType.SUMMARY,
    EventType.GREEKS,
)
_GREEK_KEYS = ("delta", "gamma", "theta", "vega")
_NO_GREEKS = (math.nan, math.nan, math.nan, math.nan)

LOG = logging.getLogger(__name__)


# ---------------------------------------------------------------------- the solver's warnings


class RepeatLimit(logging.Filter):
    """Lets a warning through the first time and then every ``every``-th time, with its count.
    The ported IV solver logs on every call that meets a bad row, and the chain calls it on
    every flush (requirements 4.6, "PRC-01 and logging"). Below a warning nothing is limited."""

    def __init__(self, every: int = LOG_EVERY) -> None:
        super().__init__()
        self.every = every
        self.seen: dict[tuple[str, object], int] = {}

    def filter(self, record: logging.LogRecord) -> bool:
        if record.levelno < logging.WARNING:
            return True
        key = (record.name, record.msg)  # the template, so the table stays small
        n = self.seen[key] = self.seen.get(key, 0) + 1
        if n == 1:
            return True
        if n % self.every:
            return False
        record.msg, record.args = f"{record.getMessage()} ({n} times so far)", None
        return True


def limit_repeats(name: str = SOLVER_LOGGER) -> RepeatLimit:
    """Put the filter on a logger once; the one already there is returned."""
    logger = logging.getLogger(name)
    for f in logger.filters:
        if isinstance(f, RepeatLimit):
            return f
    limit = RepeatLimit()
    logger.addFilter(limit)
    return limit


# ---------------------------------------------------------------------- what a view gives


class ChainUnavailable(Exception):
    """There is no such chain or expiration, or the broker cannot be asked: the message says
    which."""

    def __init__(self, message: str, *, unknown: bool) -> None:
        super().__init__(message)
        self.unknown = unknown


class WindowRefused(ValueError):
    """A view asked for more than a view may hold (SUB-05), or for a range that is not one."""


@dataclass(frozen=True)
class Window:
    expiration: str
    """The key of the expiration: its root and date, ``SPXW:2026-12-18``."""
    low: float | None = None
    high: float | None = None
    """The strikes from ``low`` to ``high``, both included. Neither: around the money."""


@dataclass(frozen=True)
class Contract:
    """One option, as a ticket's leg names it."""

    expiration: str
    strike: float
    right: Literal["call", "put"]


@dataclass(frozen=True)
class Asked:
    """What a view asks of its underlying (WP-1.4D, part 2). Everything it does not name is not
    asked of the broker for it."""

    windows: tuple[Window, ...] = ()
    """The rows in view of the open expirations: their quotes."""
    listed: tuple[str, ...] = ()
    """The keys of the expirations whose row of the list is in view: five strikes each, for the
    forward, the at-the-money IV and the expected move (``[chain] list_quotes``)."""
    extras: bool = False
    """The columns of open interest and volume are shown: the trade of the rows, for the
    volume, and the open interest of each expiration with a window collected for the day."""
    legs: tuple[Contract, ...] = ()
    """A ticket's own contracts: the quote of each, not of the call and the put of its strike."""
    leg_greeks: bool = False
    """The broker's Greeks of those contracts are asked: the replica of the platform reads the
    broker's IV of a leg."""
    smiles: tuple[str, ...] = ()
    """The keys of the expirations in use: a number is read from their smile."""
    dated: tuple[str, ...] = ()
    """The keys of the expirations around a date that is shown: in use too, and following a
    control that moves, so that their pairs rest before they count."""


@dataclass(frozen=True)
class Head:
    """The underlying of a view."""

    underlying: str
    kind: str | None
    """stock, etf or index; None while the broker has not been asked."""
    spot: float
    spot_source: str
    """quote (the mid), trade (the last) or none."""
    at: datetime
    """UTC, the time of the data."""
    stale_after_s: float
    earnings: date | None
    """The next report date the broker states; None when it states none ahead."""
    earnings_time: TimeOfDay | None
    earnings_estimated: bool | None
    iv_index: float | None = None
    """The broker's IV index of the underlying, a fraction; None when it states none. With the
    broker's IV of an expiration it is what the replica of the platform's numbers is computed
    from (WP-1.4). Not the application's own IV, and not on the wire of the chain."""
    iv_at: datetime | None = None
    """UTC. When the broker computed its IV figures: the index and the IV per expiration."""
    margin_views: float = 0.0
    """How much a page asks beyond its rows in view, in views on each side (``[chain]
    margin_views``): a setting of the backend, which knows what its broker allows."""
    spot_received_at: datetime | None = None
    """UTC. When the backend received the event that the price is of, the quote or the trade
    that ``spot_source`` names; None without a price. For the live rule of the page (UI-05)."""
    most_windows: int = 0
    most_strikes: int = 0
    most_listed: int = 0
    """The bounds of what a view may state (``[chain]``): windows, strikes of a window, rows of
    the list. A page states its view within them (WP-1.5R: it read them as constants)."""
    broker_iv_rank: float | None = None
    """The broker's IV rank of the underlying, 0 to 100 and above (``MarketMetrics``); None
    where it states none. The broker's figure, named so wherever it is shown (decided
    2026-12-19, WP-1.8): the application's own rank comes with R3."""
    broker_iv_rank_at: datetime | None = None
    """UTC. When the broker computed that rank."""


@dataclass(frozen=True)
class ExpirationInfo:
    key: str
    root: str
    expiration_date: date
    settlement: str
    """am or pm."""
    settles_at: datetime | None
    """UTC; None when the calendar cannot give it."""
    kind: str
    multiplier: float
    standard: bool
    """False for an adjusted root: no forward, no own IV, no surface."""
    strikes: int
    forward: float
    forward_source: str
    """parity, model, or none (s3t.pricing.parity); future is not served yet."""
    atm_iv: float
    """The surface's at-the-money IV of the expiration; NaN without a fit."""
    expected_move: float
    """In price units; NaN without the quotes at the money (s3t.pricing.moves)."""
    expected_move_method: str
    broker_iv: float
    """The broker's IV of the expiration (its IVx), never mixed with the own one (VOL-02)."""
    ex_dividends: tuple[Dividend, ...]
    """The schedule's ex-dates after today up to the expiration date (REF-02, REF-03)."""
    earnings_before: bool
    """The next earnings report falls before the settlement instant (REF-03)."""
    note: str | None
    """Why its contracts have no own IV, if that is so for all of them."""
    smile_model: str | None = None
    """svi (the expiration's own fit) or ssvi (the surface's shape); None without a smile."""
    smile_rmse: float = math.nan
    """The RMS distance of the smile to its fitted quotes, as an IV; NaN without a smile."""
    smile_loose: bool = False
    """That distance is above the share ``[surface] max_rmse_share`` of the at-the-money IV."""
    smile_at_limit: bool = False
    """The solver of the smile stopped at its limit of evaluations. The usual end on real
    quotes; it is said in words only together with a loose smile."""
    smile_note: str | None = None
    """What a reader of a value taken from the smile has to know: it is loose, or it is the
    fallback of an own fit that failed. Beside ``note``, which keeps its meaning (2026-11-28,
    WP-1.3R)."""
    stops_trading_at: datetime | None = None
    """UTC. The instant at which its contracts stop trading, as the broker states it; None
    while it was not read (the module's header) and where the broker states none."""
    open_interest_day: date | None = None
    """The day that its open interest is of; None while none was collected for the day."""
    open_interest_sweeping: bool = False
    """Its open interest is being collected, or waits for its sweep."""
    open_interest_unsent: bool = False
    """A sweep of it could not be sent (the stream was away or the budget cut it for 30 s, or
    it had no turn at the change budget for 90 s), or no contract answered it: it is asked again
    when a view states it, 30 s later or more, ``[interest] retry_s`` later after no answer.
    ``open_interest_sweeping`` is set too."""
    smile_at: datetime | None = None
    """UTC. The time of the fit that its forward, its at-the-money IV and its smile are of;
    None while it has no slice of a fit."""
    smile_not_live: int = 0
    """How many quotes of that fit of this expiration the session had not confirmed."""


class Side(NamedTuple):
    """One contract of a row. A tuple, because a view makes a thousand of them per flush."""

    symbol: str
    bid: float
    ask: float
    bid_size: float
    ask_size: float
    quote_at: datetime | None
    """UTC. The time the age of the quote runs from (MKT-06); None without a quote."""
    stale: bool
    iv: float
    delta: float
    gamma: float
    theta: float
    vega: float
    source: Source
    """Whose IV and Greeks these are (PRC-13)."""
    volume: float
    open_interest: float
    broker_iv: float = math.nan
    """The broker's IV of the contract, also where ``iv`` is the application's own (WP-1.4): the
    replica of the platform's simulation values a leg at it. NaN where the broker states none,
    and from the settlement on. Not on the wire of the chain."""
    received_at: datetime | None = None
    """UTC. When the backend received what the side shows: its quote, and where the IV and the
    Greeks are the broker's, the older of the quote and the Greeks event. None without either.
    The page judges by it whether the session of the stream has confirmed the side (UI-05)."""


class Row(NamedTuple):
    expiration: int
    """The index of its expiration in the view's list of expirations."""
    strike: float
    iv: float
    """The out-of-the-money side's IV: the call at or above the forward, the put below it."""
    call: Side | None
    put: Side | None
    iv_source: Source = NONE
    """Whose IV that is: the source of the side it is taken from."""


@dataclass(frozen=True)
class ViewNote:
    subject: str
    """The underlying, or the key of an expiration."""
    kind: NoteKind
    text: str


@dataclass(frozen=True)
class Part:
    """What a view sends: a snapshot, or what changed since the part before."""

    snapshot: bool
    head: Head | None
    expirations: tuple[tuple[int, ExpirationInfo], ...]
    rows: tuple[Row, ...]
    notes: tuple[ViewNote, ...] | None
    """The whole list when it changed; None when it did not."""
    statement: int = 0
    """The number of the statement that the part is made with: the client's number of its
    subscription or of the newest change that the view has taken up (channel.proto, ``Change``).
    0 where nobody numbers them."""


@dataclass(frozen=True)
class ExpirationSnapshot:
    """A whole expiration, for the bulk route (API-06)."""

    head: Head
    expiration: ExpirationInfo
    rows: tuple[Row, ...]


@dataclass(frozen=True, eq=False)
class DateFacts:
    """What the application's distribution of the underlying at a date is made from, where the
    date is no expiration (PRB-15): the surface as it was fitted, and the time and the forward
    of now. The forward is the model forward to the date (the rate curve, the dividends that
    go ex up to it) times the basis that the fitted forwards have to their model forwards."""

    when: datetime
    tau: float
    """Years from now to the date."""
    tau_fit: float
    """Years from the fit's time to the date: where the surface is read."""
    forward: float
    surface: Surface
    fit_at: datetime
    earnings: date | None
    """The day of an earnings report between the expirations around the date (or between now
    and the first one); None when the broker states none there."""
    at: datetime | None = None
    """UTC, the time of the data these facts were taken at."""
    old_after_s: float = math.inf
    """The age of a fit, in seconds, from which a number read from it says so (WP-1.5R)."""
    not_live: int = 0
    """The quotes of the smiles around the date that the current session had not confirmed."""


@dataclass(frozen=True)
class ExpirationPricing:
    """What prices the contracts of an open expiration, as of the last flush (WP-1.3). The
    ticket values its legs with it at other prices and dates, so that today's value at today's
    price is the chain's."""

    key: str
    forward: float
    forward_source: str
    tau: float
    """Years to the settlement instant; NaN from that instant on, and for an adjusted root."""
    df: float
    spot: float
    proportional: bool
    """Of an index: its forward moves in proportion to its level."""
    settled: bool
    dividends: tuple[Dividend, ...]
    smile: Slice | None
    """The expiration's slice of the surface fit that the forwards were made from, when a smile
    may be read from it: the expiration is in use and its quotes were whole at that fit
    (``s3t.analysis.surface``). None otherwise, and ``smile_why`` says why."""
    smile_at: datetime | None = None
    """UTC, the time of the data of that fit; None without one."""
    smile_why: str | None = None
    """Why there is no smile to read: the expiration is not in use, its quotes are still
    coming, the budget cuts them."""
    smile_not_live: int = 0
    """The quotes of that smile that the current session of the stream had not confirmed when
    the fit took them (WP-1.5R; for the live rule of the page, UI-05)."""
    smile_old_after_s: float = math.inf
    """The age of a fit, in seconds, from which a number read from it says so."""


@dataclass(frozen=True)
class UnderlyingStatus:
    underlying: str
    views: int
    problem: str | None
    contracts: int
    expirations: int


@dataclass(frozen=True)
class ChainStatus:
    """For the health route (SEC-08)."""

    underlyings: tuple[UnderlyingStatus, ...]
    flushes: int
    """Flushes that had contracts due."""
    computed: int
    """Contracts computed, over all flushes."""
    largest: int
    """The most contracts of one flush."""
    compute_ms_median: float | None
    compute_ms_max: float | None
    """Of the last flushes, wall time of the call and its gathering on the event loop."""
    failed: Mapping[str, int]
    """Inversions that failed, by black76's reason."""
    errors: int
    """Unexpected errors of the flush. Each is logged, the first and then every hundredth."""


# ---------------------------------------------------------------------- the state


@dataclass(eq=False)
class _Exp:
    index: int
    key: str
    expiration: Expiration
    settles: datetime | None
    strikes: np.ndarray
    dividends: tuple[Dividend, ...]
    broker_iv: float
    # As of the last flush:
    forward: float = math.nan
    forward_source: str = NONE
    tau: float = math.nan
    df: float = math.nan
    dpv_dr: float = 0.0
    spot: float = math.nan
    proportional: bool = False
    """Of an index: its Greeks hold the implied yield fixed (s3t.pricing.carry)."""
    over: bool = False
    """From its settlement instant on."""
    stops: datetime | None = None
    """The broker's last trading instant, once it was read."""


class _Cell:
    """One contract that a view holds, with what was computed for it last."""

    __slots__ = (
        "at",
        "ask",
        "bid",
        "exp",
        "fail",
        "forward",
        "greeks",
        "is_call",
        "iv",
        "stream",
        "strike",
        "symbol",
    )

    def __init__(self, stream: str, symbol: str, strike: float, is_call: bool, exp: _Exp) -> None:
        self.stream, self.symbol, self.strike, self.is_call, self.exp = (
            stream,
            symbol,
            strike,
            is_call,
            exp,
        )
        self.at: datetime | None = None
        self.bid = self.ask = self.forward = self.iv = math.nan
        self.fail = FAIL_OK
        self.greeks: tuple[float, float, float, float] = _NO_GREEKS


@dataclass(eq=False)
class _Resolved:
    """A window as indexes into its expiration's strikes."""

    window: Window
    exp: _Exp
    rows: tuple[int, ...]
    order: tuple[str, ...]
    """The stream symbols from the money outwards, call before put."""


class _Book:
    """One underlying that views hold."""

    def __init__(self, symbol: str) -> None:
        self.symbol = symbol
        self.security: Security | None = None
        self.chain: OptionChain | None = None
        self.metrics: MarketMetrics | None = None
        self.exps: list[_Exp] = []
        self.by_key: dict[str, _Exp] = {}
        self.day: date | None = None
        self.version = 0
        """Rises with every read of the documents."""
        self.problem: str | None = None
        self.unknown = False
        self.ready = asyncio.Event()
        self.watch: Watch | None = None
        self.views: list[ChainView] = []
        self.cells: dict[str, _Cell] = {}
        self.task: asyncio.Task[None] | None = None
        self.spot, self.spot_source = math.nan, NONE
        self.spot_received: datetime | None = None
        """When the event that the price is of was received."""
        self.infos: list[ExpirationInfo] = []
        self.fit_number = 0
        self.slices: dict[str, Slice] = {}
        self.fit_spot = math.nan
        self.fit: SurfaceFit | None = None
        """The surface fit that the forwards were made from: the one of ``slices``."""
        self.failed: set[str] = set()
        """The contracts of the windows whose own inversion failed while they were in view:
        their Greeks are asked of the broker (``broker_greeks = "failed"``)."""
        self.needs: tuple[frozenset[str], frozenset[str], frozenset[str]] | None = None
        """What the watch of the surface was told last: rows, smiles, resting."""
        self.whys: dict[str, str | None] = {}
        """Of the expirations in use, why no smile could be read when the surface last had
        news: a view is told when that changes (WP-1.5R)."""
        self.awaited: dict[str, int] = {}
        """The contracts whose quotes would give an expiration its own expected move, where
        its row shows the broker's figure for want of them: by stream symbol, the index of the
        expiration."""
        self.infos_at: datetime | None = None
        self.stops_asked: set[str] = set()
        """The keys of the expirations whose last trading instant was asked of the broker."""
        self.reads: set[asyncio.Task[None]] = set()
        """The reads of those instants that are under way: they end with the book."""


# ---------------------------------------------------------------------- the view


class ChainView:
    """One view of one underlying. Close it when the view closes."""

    def __init__(self, service: "ChainService", book: _Book, asked: Asked, number: int) -> None:
        self._service, self._book, self.asked = service, book, asked
        self.number = number
        self._resolved: list[_Resolved] = []
        self._legs: tuple[str, ...] = ()
        """The stream symbols of the ticket's own contracts."""
        self._rows: list[tuple[_Exp, int]] = []
        self._at_row: dict[str, list[int]] = {}
        self._window_notes: list[ViewNote] = []
        self._version = -1
        self._event = asyncio.Event()
        self._rows_changed: set[tuple[str, float]] = set()
        """The rows that wait to be sent, by the key of their expiration and their strike. Not
        by their place among the rows: a change of what the view asks makes the places anew
        (found 2026-12-05, WP-1.5R: a row that waited was another row after a change)."""
        self._row_at: dict[tuple[str, float], int] = {}
        self._answer = False
        """A change was taken up and no part has named it yet: one is sent, also an empty one
        (channel.proto, ``Change``)."""
        self._exps_changed: set[int] = set()
        self._head_changed = False
        self._notes: tuple[ViewNote, ...] = ()
        self._notes_changed = False
        self._again = True
        """The next part is a snapshot: the first one, or the documents were read anew."""
        self._sent: dict[str, tuple[datetime | None, bool]] = {}
        """Per contract the time of the quote last sent and its stale mark."""
        self._symbol_row: dict[str, int] = {}
        self._rows_key: list[tuple[str, float]] = []
        """The rows by the key of their expiration and their strike."""
        self.statement = 0
        """The client's number of what the view asks now (``Part.statement``)."""
        self._closed = False

    @property
    def underlying(self) -> str:
        return self._book.symbol

    @property
    def windows(self) -> tuple[Window, ...]:
        return self.asked.windows

    @property
    def quotes(self) -> tuple[str, ...]:
        """The stream symbols of its contracts: a ticket's own first, then the rows of the
        windows from the money outwards, window by window."""
        return tuple(dict.fromkeys((*self._legs, *self.rows_quotes)))

    @property
    def rows_quotes(self) -> tuple[str, ...]:
        """The stream symbols of the rows of its windows, from the money outwards."""
        return tuple(dict.fromkeys(s for r in self._resolved for s in r.order))

    @property
    def leg_quotes(self) -> tuple[str, ...]:
        return self._legs

    def change(self, asked: Asked, statement: int | None = None) -> None:
        """Ask for something else from now on: other windows, other rows of the list, other
        contracts. The rows that came in are in the next part, each whole; a row that went is
        not told. Raises :class:`WindowRefused` as :meth:`ChainService.open` does, and the
        view then asks what it asked before."""
        if self._closed:
            raise RuntimeError("the view is closed")
        if asked == self.asked:
            if statement is not None:
                # Nothing to do, and still to be answered: the client waits for its number.
                self.statement, self._answer = statement, True
                self._event.set()
            return
        self._service._check(asked)
        before, rows = self.asked, set(self._rows_key)
        self.asked = asked
        try:
            self._resolve(again=True)
        except WindowRefused:
            self.asked = before
            self._resolve(again=True)
            raise
        # What waits and has gone is not sent; what came in is, also when it came in with a
        # change before this one that no part has told yet.
        now = set(self._rows_key)
        self._rows_changed = (self._rows_changed & now) | (now - rows)
        if statement is not None:
            self.statement, self._answer = statement, True
        self._notes_changed = True  # the notes of the windows are of the windows
        self._notes = self._make_notes()
        self._event.set()

    async def ready(self) -> None:
        """Wait until the documents of the underlying were read, or could not be. Raises
        :class:`WindowRefused` when a window asks for more than a view may hold."""
        await self._book.ready.wait()
        self._resolve()

    async def granted(self) -> None:
        """Wait until the feed has granted what the view asks as it stands, for a moment at
        most, and compute what is due. A view that comes back while the feed still holds its
        pairs then has its quotes and their values in its snapshot, where they came in the part
        after it (found 2026-12-03, WP-1.4D: the grant follows the demand by the feed's gathering
        time, and the snapshot was taken in between). Pairs that rest are not waited for."""
        await self._service._granted(self._book)

    def pricing(self, key: str) -> ExpirationPricing | None:
        """The pricing facts of an open expiration, as the last flush left them; None when the
        underlying has no open expiration of this key."""
        book = self._book
        x = book.by_key.get(key)
        if x is None:
            return None
        valued = not x.over and x.expiration.standard and math.isfinite(x.forward)
        why = self._service._smile_why(book, key)
        return ExpirationPricing(
            key=key,
            forward=x.forward,
            forward_source=x.forward_source,
            tau=x.tau if valued else math.nan,
            df=x.df if valued else math.nan,
            spot=book.spot,
            proportional=x.proportional,
            settled=x.over and x.settles is not None,
            dividends=x.dividends,
            smile=book.slices.get(key) if why is None else None,
            smile_at=None if book.fit is None else book.fit.at,
            smile_why=why,
            smile_not_live=0 if book.fit is None else book.fit.not_live_of.get(key, 0),
            smile_old_after_s=self._service._surface.old_after_s,
        )

    def around(self, when: datetime) -> tuple[str, ...]:
        """The keys of the expirations whose smiles a date ahead is read from (PRB-15): the
        last listed one that settles before it and the first that settles at or after it; the
        first alone for a date before every one. Empty behind the last. Those of a standard
        root only: an adjusted root has no smile."""
        open_ = [
            x
            for x in self._book.exps
            if x.settles is not None and not x.over and x.expiration.standard
        ]
        after = [x for x in open_ if x.settles is not None and x.settles >= when]
        if not after:
            return ()
        hi = min(after, key=lambda x: x.settles or when)
        before = [x for x in open_ if x.settles is not None and x.settles < when]
        if not before:
            return (hi.key,)
        lo = max(before, key=lambda x: x.settles or when)
        return (lo.key, hi.key)

    def dated(self, when: datetime) -> DateFacts | str | None:
        """The facts of a date ahead that is no expiration; None while there is no surface or
        no price, and for a date that is not after now or lies behind the last expiration; the
        reason in words while a smile around the date may not be read.

        The smiles are those of the two listed expirations around the date and of no other,
        whatever else has a smile (2026-12-03, WP-1.4D): a date between two expirations that
        are not in use would otherwise be mixed from whichever further ones are, and the
        number would depend on what else is open."""
        book, service = self._book, self._service
        fit, at = book.fit, service._now()
        spot = book.spot
        if fit is None or when <= at or not (math.isfinite(spot) and spot > 0):
            return None
        keys = self.around(when)
        if not keys:
            return None
        for key in keys:
            why = service._smile_why(book, key)
            if why is not None:
                return why
        found = [book.slices[key] for key in keys if key in book.slices]
        if len(found) != len(keys):
            return f"no smile of {' and '.join(keys)} yet: the surface has no fit of it"
        around = Surface(tuple(sorted(found, key=lambda s: s.tau)), None)
        nearest = book.by_key[keys[-1]]
        today, day = at.astimezone(_NY).date(), when.astimezone(_NY).date()
        tau = tau_cal(at, when)
        rate = float(service._curve(at).rate(tau))
        ahead = tuple(d for d in nearest.dividends if d.ex_date <= day)
        pv = pv_dividends(ahead, today, rate) if ahead else 0.0
        tau_fit = tau_cal(fit.at, when)
        forward = float(model_forward(spot, rate, tau, pv)) * around.basis_at(tau_fit)
        # A report between the two expirations around the date: its variance belongs to one
        # day, and the mix of the two smiles spreads it over all the days between them.
        report = service._earnings(book, at)
        earnings = None
        if report is not None:
            out = _report_instant(report[0], report[1])
            settled = [x.settles for x in book.exps if x.settles is not None]
            before = max((s for s in settled if s < when), default=at)
            if max(before, at) < out <= (nearest.settles or when):
                earnings = report[0]
        return DateFacts(
            when,
            tau,
            tau_fit,
            forward,
            around,
            fit.at,
            earnings,
            at,
            service._surface.old_after_s,
            sum(fit.not_live_of.get(key, 0) for key in keys),
        )

    def snapshot(self) -> Part:
        self._resolve()
        self._again = False
        self._rows_changed.clear()
        self._exps_changed.clear()
        self._head_changed = self._notes_changed = self._answer = False
        self._event.clear()
        self._notes = self._make_notes()
        self._sent = {}
        rows = self._service._rows(self._book, self._rows)
        self._remember_stale(rows)
        book = self._book
        return Part(
            snapshot=True,
            head=self._service._head(book),
            expirations=tuple(enumerate(book.infos)),
            rows=rows,
            notes=self._notes,
            statement=self.statement,
        )

    async def next(self) -> Part:
        """The parts that changed since the last one, as soon as something has; a snapshot when
        the documents were read anew."""
        while True:
            if self._closed:
                raise RuntimeError("the view is closed")
            if self._book.version != self._version and self._book.ready.is_set():
                self._again = True
            if self._again:
                return self.snapshot()
            # Whatever marks a change sets its flag before the event, so a mark that comes
            # after this clear wakes the wait below.
            self._event.clear()
            self._look()
            if self._pending():
                return self._part()
            await self._service._wait(self._event, LOOK_S)

    def close(self) -> None:
        if not self._closed:
            self._closed = True
            self._event.set()
            self._service._close(self)

    # ------------------------------------------------------------------ inside

    def _pending(self) -> bool:
        return bool(
            self._rows_changed
            or self._exps_changed
            or self._head_changed
            or self._notes_changed
            or self._answer
        )

    def _part(self) -> Part:
        book = self._book
        at = self._row_at
        places = sorted(at[key] for key in self._rows_changed if key in at)
        rows = self._service._rows(book, [self._rows[i] for i in places])
        self._remember_stale(rows)
        part = Part(
            snapshot=False,
            head=self._service._head(book) if self._head_changed else None,
            expirations=tuple((i, book.infos[i]) for i in sorted(self._exps_changed)),
            rows=rows,
            notes=self._notes if self._notes_changed else None,
            statement=self.statement,
        )
        self._rows_changed.clear()
        self._exps_changed.clear()
        self._head_changed = self._notes_changed = self._answer = False
        self._event.clear()
        return part

    def _remember_stale(self, rows: Iterable[Row]) -> None:
        for row in rows:
            for side in (row.call, row.put):
                if side is not None:
                    self._sent[side.symbol] = (side.quote_at, side.stale)

    def _look(self) -> None:
        """Stale marks that flipped without a new event, and the notes. A mark that goes off
        needs a new quote, which a flush brings with its row."""
        now = self._service._now()
        limit = timedelta(seconds=self._service._config.stale_after_s)
        for symbol, (at, stale) in self._sent.items():
            if not stale and at is not None and now - at > limit:
                row = self._symbol_row.get(symbol)
                if row is not None:
                    self._rows_changed.add(self._rows_key[row])
        notes = self._make_notes()
        if notes != self._notes:
            self._notes, self._notes_changed = notes, True

    def _mark(self, streams: Iterable[str]) -> None:
        found = False
        for stream in streams:
            rows = self._at_row.get(stream)
            if rows:
                self._rows_changed.update(self._rows_key[row] for row in rows)
                found = True
        if found:
            self._event.set()

    def _mark_head(self) -> None:
        self._head_changed = True
        self._event.set()

    def _mark_expirations(self, indexes: Iterable[int]) -> None:
        self._exps_changed.update(indexes)
        if self._exps_changed:
            self._event.set()

    def _resolve(self, *, again: bool = False) -> None:
        """The windows and the ticket's contracts as rows of the expirations that the documents
        now list. ``again``: what the view asks has changed."""
        book = self._book
        if self._version == book.version and not again:
            return
        if not book.ready.is_set():
            return  # the documents are not read yet: resolved when they are
        if self._version != book.version:
            # Other documents than those the page was told of: a snapshot is due, whoever
            # resolves the view first. A change that came before `next` looked took its place
            # (2026-12-06), and its rows went out by the new list's indexes without the list.
            self._again = True
        self._version = book.version
        config = self._service._config
        resolved: list[_Resolved] = []
        notes: list[ViewNote] = []
        for w in self.asked.windows:
            exp = book.by_key.get(w.expiration)
            if exp is None:
                if book.exps:
                    notes.append(ViewNote(w.expiration, "window", "no open expiration of this key"))
                continue
            strikes, n = exp.strikes, len(exp.strikes)
            money = exp.forward if math.isfinite(exp.forward) else book.spot
            centre = int(np.argmin(np.abs(strikes - money))) if math.isfinite(money) else n // 2
            if w.low is None and w.high is None:
                around = config.around_strikes
                lo, hi = max(0, centre - around), min(n, centre + around)
            else:
                assert w.low is not None and w.high is not None
                lo = int(np.searchsorted(strikes, w.low, "left"))
                hi = int(np.searchsorted(strikes, w.high, "right"))
                if hi - lo > config.most_strikes:
                    self._version = -1  # not resolved: asked again, it is refused again
                    raise WindowRefused(
                        f"{w.expiration}: {hi - lo} strikes from {w.low:g} to {w.high:g}; "
                        f"a window holds {config.most_strikes} at most"
                    )
            rows = tuple(range(lo, hi))
            centre = min(max(centre, lo), max(hi - 1, lo))
            e = exp.expiration
            outwards = sorted(rows, key=lambda i: (abs(i - centre), i))
            order = tuple(
                s for i in outwards for s in (e.call_streams[i], e.put_streams[i]) if s is not None
            )
            resolved.append(_Resolved(w, exp, rows, order))
        legs: dict[str, None] = {}
        seen: dict[tuple[int, int], None] = {}
        for leg in self.asked.legs:
            exp = book.by_key.get(leg.expiration)
            if exp is None:
                continue  # the ticket says that the expiration is not open
            k = int(np.searchsorted(exp.strikes, leg.strike))
            if k >= len(exp.strikes) or exp.strikes[k] != leg.strike:
                continue  # not listed: the ticket says so
            e = exp.expiration
            stream = (e.call_streams if leg.right == "call" else e.put_streams)[k]
            seen.setdefault((exp.index, k), None)
            if stream is not None:
                legs.setdefault(stream, None)
        self._legs = tuple(legs)
        self._resolved, self._window_notes = resolved, notes
        for r in resolved:
            for k in r.rows:
                seen.setdefault((r.exp.index, k), None)
        by_index = {x.index: x for x in book.exps}
        self._rows = [(by_index[i], k) for i, k in seen]
        self._rows_key = [(exp.key, float(exp.strikes[k])) for exp, k in self._rows]
        self._row_at = {key: n for n, key in enumerate(self._rows_key)}
        self._at_row, self._symbol_row = {}, {}
        for n, (exp, k) in enumerate(self._rows):
            e = exp.expiration
            for stream, symbol in ((e.call_streams[k], e.calls[k]), (e.put_streams[k], e.puts[k])):
                if stream is not None:
                    self._at_row.setdefault(stream, []).append(n)
                if symbol is not None:
                    self._symbol_row[symbol] = n
        self._service._windows_changed(book)

    def _make_notes(self) -> tuple[ViewNote, ...]:
        book = self._book
        notes: list[ViewNote] = []
        if book.problem is not None:
            notes.append(
                ViewNote(book.symbol, "unknown" if book.unknown else "unreachable", book.problem)
            )
        if book.chain is not None:
            for left in book.chain.left_out:
                subject = f"{left.root or '?'}:{left.expiration_date or '?'}"
                notes.append(ViewNote(subject, "left_out", left.reason))
        notes += self._window_notes
        quotes = self.quotes
        cuts = self._service._cut
        if quotes and cuts:
            cut = sum(1 for s in quotes if Sub(s, _QUOTE) in cuts)
            if cut:
                text = f"{cut} of {len(quotes)} quotes are cut by the subscription budget"
                notes.append(ViewNote(book.symbol, "cut", text))
        return tuple(notes)


# ---------------------------------------------------------------------- the service


class ChainService:
    def __init__(
        self,
        config: ChainConfig,
        *,
        feed: Feed,
        market: MarketState,
        instruments: Instruments,
        metrics: Metrics,
        dividends: Dividends,
        surface: SurfaceService,
        interest: OpenInterest,
        calendar: ExchangeCalendar,
        curve: Callable[[datetime], RateCurve],
        sleep: Sleep = asyncio.sleep,
        seen: Callable[[Security], None] | None = None,
    ) -> None:
        """``seen`` is told the instrument of an underlying whose documents were read: a symbol
        counts as seen once its chain was read (WP-1.8, ``s3t.analysis.symbols``)."""
        self._config, self._feed, self._market = config, feed, market
        self._seen = seen
        self._instruments, self._metrics, self._dividends = instruments, metrics, dividends
        self._surface, self._calendar, self._curve, self._sleep = surface, calendar, curve, sleep
        self._interest = interest
        interest.listen(self._interest_changed)
        self._now = market.now
        self._books: dict[str, _Book] = {}
        self._views = 0
        self._demand: Demand | None = None
        self._changes: Changes | None = None
        self._reader: Reader | None = None
        self._tasks: set[asyncio.Task[None]] = set()
        self._closed = False
        self._cut: frozenset[Sub] = frozenset()
        """The pairs of the open views that the budget does not grant (SUB-03)."""
        self._flushes = self._computed = self._largest = self._errors = 0
        self._failed: Counter[int] = Counter()
        self.timings: deque[tuple[int, float, float]] = deque(maxlen=2000)
        """Per flush with contracts due: their count, the wall and the CPU seconds of the call
        and its gathering (PRF-03)."""
        limit_repeats()

    def __repr__(self) -> str:
        return f"ChainService({len(self._books)} underlyings)"

    # ------------------------------------------------------------------ for the topic and routes

    def open(self, underlying: str, asked: Asked | Sequence[Window]) -> ChainView:
        """A view of an underlying. Returns at once; ``await view.ready()`` before its
        snapshot. Windows alone can be given as a sequence. Raises :class:`WindowRefused` for
        more windows or rows of the list than a view may hold, or a range that is not one."""
        if self._closed:
            raise RuntimeError("the chain service is closed")
        if not isinstance(asked, Asked):
            asked = Asked(windows=tuple(asked))
        self._check(asked)
        book = self._books.get(underlying)
        if book is None:
            if not self._books:
                # Before the surface's watch, so that the visible rows come first in the class.
                self._demand = self._feed.consumer(CONSUMER, Priority.VIEWS, hold=True)
                self._changes = self._market.changes(CONSUMER)
                self._start(self._take(self._changes), "chain-changes")
                self._reader = self._feed.reader(f"{CONSUMER}-cuts", events=())
                self._start(self._watch(self._reader), "chain-cuts")
            book = self._books[underlying] = _Book(underlying)
            book.watch = self._surface.watch(underlying)
            book.watch.listen(lambda book=book: self._surface_told(book))
            book.task = self._start(self._run(book), f"chain:{underlying}")
        self._views += 1
        view = ChainView(self, book, asked, self._views)
        book.views.insert(0, view)  # the newest first in the demand
        # At once, before the documents are read again: what the feed and the surface still
        # hold of a view that comes back is asked for before they let it go.
        self._needs(book)
        return view

    def _check(self, asked: Asked) -> None:
        config = self._config
        windows = asked.windows
        if len(windows) > config.most_windows:
            raise WindowRefused(f"{len(windows)} windows; a view holds {config.most_windows}")
        for w in windows:
            if (w.low is None) != (w.high is None):
                raise WindowRefused(f"{w.expiration}: a range needs both ends, or neither")
            if w.low is not None and w.high is not None and not w.low <= w.high:
                raise WindowRefused(f"{w.expiration}: the range from {w.low} to {w.high}")
        if len(asked.listed) > config.most_listed:
            raise WindowRefused(
                f"{len(asked.listed)} rows of the list; a view holds {config.most_listed}"
            )

    async def expiration(self, underlying: str, key: str) -> ExpirationSnapshot:
        """Every listed strike of one expiration, with the values the backend holds (API-06).
        It takes no subscription and no watch. Raises :class:`ChainUnavailable`."""
        book = self._books.get(underlying)
        if book is None or not book.ready.is_set() or book.chain is None:
            book = _Book(underlying)
            await self._read(book)
            if book.chain is None:
                raise ChainUnavailable(book.problem or "no chain", unknown=book.unknown)
            self._update_spot(book)
            self._forwards(book, self._now())
            self._infos(book, self._now())
        exp = book.by_key.get(key)
        if exp is None:
            raise ChainUnavailable(f"{underlying} has no open expiration {key}", unknown=True)
        pairs = [(exp, k) for k in range(len(exp.strikes))]
        rows = self._rows(book, pairs, compute=True)
        return ExpirationSnapshot(self._head(book), book.infos[exp.index], rows)

    def status(self) -> ChainStatus:
        ms = [wall * 1000 for _, wall, _ in self.timings]
        return ChainStatus(
            underlyings=tuple(
                UnderlyingStatus(
                    underlying=b.symbol,
                    views=len(b.views),
                    problem=b.problem,
                    contracts=len(b.cells),
                    expirations=len(b.exps),
                )
                for b in self._books.values()
            ),
            flushes=self._flushes,
            computed=self._computed,
            largest=self._largest,
            compute_ms_median=round(float(np.median(ms)), 3) if ms else None,
            compute_ms_max=round(max(ms), 3) if ms else None,
            failed={FAIL_NAMES[code]: n for code, n in sorted(self._failed.items())},
            errors=self._errors,
        )

    async def aclose(self) -> None:
        self._closed = True
        for book in list(self._books.values()):
            for view in list(book.views):
                view._closed = True
                view._event.set()
            book.views.clear()
            self._drop(book)
        await asyncio.gather(*self._tasks, return_exceptions=True)

    # ------------------------------------------------------------------ views and their demand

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

    def _close(self, view: ChainView) -> None:
        book = view._book
        if view in book.views:
            book.views.remove(view)
        self._windows_changed(book)

    def _windows_changed(self, book: _Book) -> None:
        """What the views of a book ask has changed: its contracts, the demand and what the
        surface is asked follow. Without a view the book goes at once; the feed holds the pairs
        that it lets go (SUB-04)."""
        if not book.views:
            self._drop(book)
            return
        self._cells(book)
        self._needs(book)
        self._state_demand()
        self._collect(book)
        self._ask_stops(book)

    def _collect(self, book: _Book) -> None:
        """Ask for the open interest of every expiration that a view with those columns has a
        window on (SUB-06). It is swept once a day; asking again costs nothing."""
        for view in book.views:
            if not view.asked.extras:
                continue
            for r in view._resolved:
                e = r.exp.expiration
                streams = [
                    s for pair in zip(e.call_streams, e.put_streams, strict=True) for s in pair
                ]
                self._interest.want(book.symbol, r.exp.key, [s for s in streams if s is not None])

    def _interest_changed(self, underlying: str, key: str) -> None:
        """A sweep of an expiration started or ended: its row says so, and its rows have their
        open interest."""
        book = self._books.get(underlying)
        if book is None or not book.ready.is_set():
            return
        x = book.by_key.get(key)
        if x is None:
            return
        changed = self._infos(book, self._now())
        e = x.expiration
        streams = [s for s in (*e.call_streams, *e.put_streams) if s is not None]
        for view in book.views:
            view._mark_expirations(changed)
            view._mark(streams)

    def _ask_stops(self, book: _Book) -> None:
        """Read the last trading instant of the expirations that need it and have none yet."""
        if not book.ready.is_set() or book.chain is None:
            return
        today = self._now().astimezone(_NY).date()
        near = today + timedelta(days=self._config.stops_within_days)
        keys = {w.expiration for v in book.views for w in v.asked.windows}
        # A row of the list in view, and the expiration of a ticket's leg (2026-12-08: a number
        # of a ticket on quotes that no longer trade says so), when it expires soon.
        soon = {key for v in book.views for key in v.asked.listed}
        soon |= {c.expiration for v in book.views for c in v.asked.legs}
        keys |= {
            key
            for key in soon
            if (x := book.by_key.get(key)) is not None and x.expiration.expiration_date <= near
        }
        fresh = [key for key in keys if key in book.by_key and key not in book.stops_asked]
        if fresh:
            book.stops_asked.update(fresh)
            name = f"chain-stops:{book.symbol}"
            read = self._start(self._read_stops(book, book.version, fresh), name)
            book.reads.add(read)
            read.add_done_callback(book.reads.discard)

    async def _read_stops(self, book: _Book, version: int, keys: Sequence[str]) -> None:
        chain = book.chain
        assert chain is not None
        found = False
        for key in sorted(keys, key=lambda k: book.by_key[k].expiration.expiration_date):
            x = book.by_key.get(key)
            if x is None or book.version != version or self._books.get(book.symbol) is not book:
                return  # the documents were read anew, or the underlying went
            try:
                x.stops = await self._instruments.stops_trading(chain, x.expiration)
            except BrokerError as e:
                LOG.info("chain: the last trading instant of %s could not be read: %s", key, e)
                book.stops_asked.discard(key)  # asked again with the next change of the views
                continue
            found = found or x.stops is not None
        if found and book.version == version and self._books.get(book.symbol) is book:
            changed = self._infos(book, self._now())
            for view in book.views:
                view._mark_expirations(changed)

    async def _granted(self, book: _Book) -> None:
        if not book.ready.is_set() or book.security is None:
            return
        waiting = asyncio.ensure_future(self._feed.regranted())
        timer = asyncio.ensure_future(self._sleep(GRANT_WAIT_S))
        try:
            await asyncio.wait({waiting, timer}, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for task in (waiting, timer):
                task.cancel()
            await asyncio.gather(waiting, timer, return_exceptions=True)
        if self._books.get(book.symbol) is book:
            self._flush({}, self._now(), [book])

    def again(self, underlying: str) -> None:
        """A person chose this symbol anew (decided 2026-12-23, owner; WP-1.8R): a chain that is
        shown and whose read ended, because the broker did not know the symbol or answered with
        an error, reads its documents once more. The registry has dropped its kept "not found"
        by then (``Instruments.forget_unknown``). Nothing happens for any other chain."""
        book = self._books.get(underlying)
        if book is None or not book.unknown or book.task is None or not book.task.done():
            return
        book.task = self._start(self._run(book), f"chain:{underlying}")

    def _drop(self, book: _Book) -> None:
        if self._books.get(book.symbol) is book:
            del self._books[book.symbol]
        if book.task is not None:
            book.task.cancel()
        for read in list(book.reads):
            read.cancel()
        if book.watch is not None:
            book.watch.release()
            book.watch = None
        book.cells.clear()
        book.failed.clear()
        if self._books:
            self._state_demand()
            return
        if self._demand is not None:
            self._demand.close()
            self._demand = None
        if self._changes is not None:
            self._changes.close()  # its task ends with it
            self._changes = None
        if self._reader is not None:
            self._reader.close()
            self._reader = None
        self._cut = frozenset()

    def _needs(self, book: _Book) -> None:
        """Tell the surface what the views of a book need: the row of every expiration that has
        a window or whose row of the list is in view, and a smile of every expiration in use.
        What follows a scroll or a date control rests; what a ticket's leg uses does not."""
        watch = book.watch
        if watch is None:
            return
        views = book.views
        listed = self._config.list_quotes == "view"
        rows = {w.expiration for v in views for w in v.asked.windows}
        if listed:
            rows |= {key for v in views for key in v.asked.listed}
        used = {key for v in views for key in v.asked.smiles}
        dated = {key for v in views for key in v.asked.dated}
        needs = (frozenset(rows), frozenset(used | dated), frozenset((rows | dated) - used))
        if needs != book.needs:
            book.needs = needs
            watch.ask(rows=needs[0], smiles=needs[1], resting=needs[2])

    def _smile_why(self, book: _Book, key: str) -> str | None:
        """Why no smile of an expiration may be read; None when one may: the surface allows
        it, and the expiration was whole in the fit that this book holds. The surface speaks
        of its latest fit and the book gives the slices of the one it took last; where the two
        differ, the slice of the earlier fit can be a core without wings (found 2026-12-05,
        WP-1.5R: a ``below`` or a grid read it for up to a flush)."""
        watch = book.watch
        if watch is None:
            return f"no smile of {key}: the surface is not watched"
        why = watch.why(key)
        if why is None and (book.fit is None or key not in book.fit.whole):
            return f"the smile of {key} is being fitted: its quotes have come"
        return why

    def _surface_told(self, book: _Book) -> None:
        """The surface has news of this underlying: a fit ended, or what may be read changed
        (a cut by the budget). The book takes it in the same turn of the loop, as its timer's
        look would later: the fit with its forwards, the figures of the expirations, and a
        mark on every expiration in use whose reason changed, so that a ticket is evaluated
        now. Until 2026-12-05 (WP-1.5R) a fit waited for the next flush of the market state or
        for the timer: 1.5 s on a moving market, 4.6 s on a closed one."""
        if self._books.get(book.symbol) is not book or not book.ready.is_set():
            return
        if book.security is None:
            return
        try:
            at = self._now()
            number = book.fit_number
            self._flush({}, at, [book])
            changed = set() if book.fit_number != number else set(self._infos(book, at))
            in_use = book.needs[1] if book.needs is not None else frozenset()
            whys = {key: self._smile_why(book, key) for key in in_use}
            for key, why in whys.items():
                x = book.by_key.get(key)
                if x is not None and (key not in book.whys or book.whys[key] != why):
                    changed.add(x.index)
            book.whys = whys
            for view in book.views:
                view._mark_expirations(changed)
        except Exception:
            self._errors += 1
            if self._errors % LOG_EVERY == 1:
                LOG.exception(
                    "chain: the news of the surface of %s failed (%d so far)",
                    book.symbol,
                    self._errors,
                )

    def _cells(self, book: _Book) -> None:
        wanted: dict[str, None] = {}
        for view in book.views:
            wanted.update(dict.fromkeys(view.quotes))
        for stream in [s for s in book.cells if s not in wanted]:
            del book.cells[stream]
        in_rows = {s for view in book.views for s in view.rows_quotes}
        book.failed &= in_rows
        if not wanted:
            return
        found = {
            stream: (exp, k, right)
            for exp in book.exps
            for k in range(len(exp.strikes))
            for right, stream in (
                ("call", exp.expiration.call_streams[k]),
                ("put", exp.expiration.put_streams[k]),
            )
            if stream in wanted and stream not in book.cells
        }
        for stream, (exp, k, right) in found.items():
            e = exp.expiration
            symbol = (e.calls if right == "call" else e.puts)[k] or stream
            book.cells[stream] = _Cell(stream, symbol, e.strikes[k], right == "call", exp)

    def _state_demand(self) -> None:
        """The demand of all open views, the most important first: the underlyings' prices;
        the quotes of the tickets' own contracts and of the rows in view; the broker's Greeks of
        the tickets' contracts that ask for them, and of the rows by ``broker_greeks``; the
        trade of the rows of the views that show open interest and volume, for the volume. The
        open interest is no need of a view: it is collected once a day (SUB-06).
        What belongs to the rows follows a scroll: it is marked as resting."""
        if self._demand is None:
            return
        books = list(self._books.values())
        spots = [
            Sub(b.security.stream_symbol, event)
            for b in books
            if b.security is not None
            for event in (_QUOTE, _TRADE)
        ]
        views = [v for b in books for v in b.views]
        legs = list(dict.fromkeys(s for v in views for s in v.leg_quotes))
        rows = list(dict.fromkeys(s for v in views for s in v.rows_quotes))
        leg_greeks = list(
            dict.fromkeys(s for v in views if v.asked.leg_greeks for s in v.leg_quotes)
        )
        mode = self._config.broker_greeks
        if mode == "rows":
            row_greeks = rows
        elif mode == "failed":
            failed = {s for b in books for s in b.failed}
            row_greeks = [s for s in rows if s in failed]
        else:
            row_greeks = []
        extras = list(dict.fromkeys(s for v in views if v.asked.extras for s in v.rows_quotes))
        subs = spots + [Sub(s, _QUOTE) for s in dict.fromkeys((*legs, *rows))]
        subs += [Sub(s, _GREEKS) for s in dict.fromkeys((*leg_greeks, *row_greeks))]
        subs += [Sub(s, _TRADE) for s in extras]
        mine, greeks = set(legs), set(leg_greeks)
        resting = [Sub(s, _QUOTE) for s in rows if s not in mine]
        if mode == "rows":
            resting += [Sub(s, _GREEKS) for s in rows if s not in greeks]
        resting += [Sub(s, _TRADE) for s in extras]
        self._demand.set(subs, resting)

    async def _watch(self, reader: Reader) -> None:
        """The cuts of the budget, as the feed states them when they change."""
        async for item in reader:
            if isinstance(item, Reduction) and item.consumer == CONSUMER:
                self._cut = frozenset(item.cut)
                for book in self._books.values():
                    for view in book.views:
                        view._event.set()

    # ------------------------------------------------------------------ an underlying

    async def _run(self, book: _Book) -> None:
        while not await self._read(book):
            book.ready.set()  # the views say why
            for view in book.views:
                view._event.set()
            if book.unknown:
                return
            await self._sleep(RETRY_S)
        self._state_demand()  # the price of the underlying first
        waited, security = 0.0, book.security
        while security is not None and waited < SPOT_WAIT_S:
            if math.isfinite(spot_of(self._market, security)[0]):
                break
            await self._sleep(0.1)
            waited += 0.1
        self._update_spot(book)
        self._forwards(book, self._now())
        self._infos(book, self._now())
        book.version += 1
        book.ready.set()
        for view in list(book.views):
            try:
                view._resolve()  # its rows, so that the demand has them before it is read
            except WindowRefused:
                pass  # its own `ready` says so
            view._event.set()
        while True:
            await self._sleep(HEAD_S)
            at = self._now()
            if at.astimezone(_NY).date() != book.day or await self._relisted(book):
                if await self._read(book):  # the documents of the day before stay otherwise
                    book.version += 1
                    self._cells(book)
                    self._state_demand()
            elif await self._renewed(book):
                for view in book.views:
                    view._mark_head()  # the IV index; the expirations follow below
            self._collect(book)  # a view that stays open over the turn of the day
            self._ask_stops(book)
            try:
                self._flush({}, at, [book])
            except Exception:
                self._errors += 1
                if self._errors % LOG_EVERY == 1:
                    LOG.exception(
                        "chain: a look of %s failed (%d so far)", book.symbol, self._errors
                    )
            changed = self._infos(book, at)
            for view in book.views:
                if book.version != view._version:
                    view._event.set()
                else:
                    view._mark_expirations(changed)

    async def _relisted(self, book: _Book) -> bool:
        """Whether the chain was read again for its age and says something new (2026-11-28,
        WP-1.3R). The registry gives the record it held when nothing changed, and when the read
        failed; the book is built anew only for a chain that differs."""
        if book.chain is None or self._instruments.current(book.symbol, book.chain):
            return False
        try:
            return await self._instruments.chain(book.symbol) is not book.chain
        except BrokerError:
            return False  # the one held stays; the next turn asks again

    async def _renewed(self, book: _Book) -> bool:
        """Whether the broker's IV figures were read again and are new (2026-11-29, WP-1.4): its
        IV of each expiration and its IV index move through the day. The store of the metrics
        gives the record it held when nothing changed, and when the read failed. New figures
        change the expirations and the head of the views; nothing is built anew for them. The
        dividends stay those of the day's first read (``Metrics.of``)."""
        if book.chain is None or self._metrics.current(book.symbol, book.metrics):
            return False
        try:
            metrics = await self._metrics.latest(book.symbol)
        except BrokerError:
            return False  # the ones held stay; the next turn asks again
        if metrics is book.metrics:
            return False
        book.metrics = metrics
        ivs = _expiration_ivs(metrics)
        for x in book.exps:
            e = x.expiration
            broker_iv = ivs.get((e.expiration_date, e.settlement))
            x.broker_iv = math.nan if broker_iv is None else broker_iv
        return True

    async def _read(self, book: _Book) -> bool:
        """Read the documents of an underlying for the day of the data. False when that failed;
        ``book.unknown`` says that another try cannot help."""
        try:
            security = await self._instruments.security(book.symbol)
            chain = await self._instruments.chain(book.symbol)
            metrics = await self._metrics.latest(book.symbol)
            source = await self._dividends.of(book.symbol) if security.kind != "index" else None
        except (NotFound, ForbiddenCall):
            book.problem = "the broker knows no stock, ETF or index of this symbol"
            book.unknown = True
            return False
        except (BrokerUnavailable, RateLimited):
            book.problem = "the broker could not be asked; it is tried again"
            return False
        except BrokerError as e:
            LOG.warning("chain: the documents of %s could not be read: %s", book.symbol, e)
            book.problem, book.unknown = "the broker's answer is an error; the log has it", True
            return False
        if self._seen is not None:
            self._seen(security)
        at = self._now()
        today = at.astimezone(_NY).date()
        ivs = _expiration_ivs(metrics)
        exps: list[_Exp] = []
        for e in chain.expirations:
            settles = settles_at(e, self._calendar) if e.family == "equity" else None
            if settles is not None and settles.astimezone(_NY).date() < today:
                continue  # over before today
            schedule = () if source is None else tuple(source.schedule(today, e.expiration_date))
            broker_iv = ivs.get((e.expiration_date, e.settlement))
            exps.append(
                _Exp(
                    index=len(exps),
                    key=f"{e.root}:{e.expiration_date.isoformat()}",
                    expiration=e,
                    settles=settles,
                    strikes=np.array(e.strikes, dtype=np.float64),
                    dividends=schedule,
                    broker_iv=math.nan if broker_iv is None else broker_iv,
                    stops=e.stops_trading_at,
                )
            )
        book.security, book.chain, book.metrics, book.day = security, chain, metrics, today
        book.exps, book.by_key = exps, {x.key: x for x in exps}
        book.problem, book.unknown = None, False
        # The cells of the documents before point at their expirations: start them anew.
        book.cells.clear()
        book.stops_asked = {x.key for x in exps if x.stops is not None}
        return True

    def _update_spot(self, book: _Book) -> bool:
        if book.security is None:
            return False
        spot, source = spot_of(self._market, book.security)
        received = None
        if source != NONE:
            event = _QUOTE if source == "quote" else _TRADE
            (received,) = self._market.received(event, [book.security.stream_symbol])
        # A price that came again unchanged is told too: the page judges it by its receipt
        # (UI-05), and after a drop of the stream it is confirmed by nothing else.
        changed = received != book.spot_received or not (
            spot == book.spot or (math.isnan(spot) and math.isnan(book.spot))
        )
        book.spot, book.spot_source, book.spot_received = spot, source, received
        return changed

    def _forwards(self, book: _Book, at: datetime) -> bool:
        """The forward of every open expiration, as of now. Whether a new fit came."""
        watch, fit, new = book.watch, None, False
        if watch is not None:
            fit = watch.latest
        if fit is not None and fit.number != book.fit_number:
            book.fit_number = fit.number
            book.fit = fit
            book.slices = {s.key: s for s in fit.surface.slices}
            book.fit_spot = fit.spot
            new = True
        curve = self._curve(at)
        today = at.astimezone(_NY).date()
        spot = book.spot
        index = book.security is not None and book.security.kind == "index"
        for x in book.exps:
            x.spot, x.proportional = spot, index
            x.over = x.settles is None or x.settles <= at
            if x.over or not x.expiration.standard:
                x.forward, x.forward_source = math.nan, NONE
                continue
            assert x.settles is not None
            x.tau = tau_cal(at, x.settles)
            rate = float(curve.rate(x.tau))
            x.df = float(curve.discount(x.tau))
            pv = pv_dividends(x.dividends, today, rate) if x.dividends else 0.0
            x.dpv_dr = pv_dividends_dr(x.dividends, today, rate) if x.dividends else 0.0
            s = book.slices.get(x.key)
            if s is not None and math.isfinite(s.forward) and s.forward > 0:
                fit_spot = book.fit_spot
                ratio = spot / fit_spot if math.isfinite(spot) and fit_spot > 0 else 1.0
                x.forward, x.forward_source = s.forward * ratio, s.forward_source
            elif not index and math.isfinite(spot) and spot > 0:
                x.forward = float(model_forward(spot, rate, x.tau, pv))
                x.forward_source = "model"
            else:
                x.forward, x.forward_source = math.nan, NONE
        return new

    def _infos(self, book: _Book, at: datetime) -> list[int]:
        """The figures of every expiration; the indexes of those that changed."""
        earnings = self._earnings(book, at)
        instant = None if earnings is None else _report_instant(earnings[0], earnings[1])
        infos: list[ExpirationInfo] = []
        asked_rows = book.needs[0] if book.needs is not None else frozenset()
        awaited: dict[str, int] = {}
        interest, fit = self._interest, book.fit
        for x in book.exps:
            e = x.expiration
            s = book.slices.get(x.key)
            note = None
            if not e.standard:
                note = "an adjusted root: no forward, no own IV and no surface"
            elif x.settles is None:
                note = "the calendar gives no settlement instant"
            elif x.over:
                note = "settled: the quotes have no IV"
            elif not math.isfinite(x.forward):
                asked = book.needs is not None and x.key in (book.needs[0] | book.needs[1])
                note = (
                    "no forward yet: it comes with the first surface fit"
                    if asked
                    else "no forward: the quotes of this expiration are not asked"
                )
            smile = s if s is not None and s.model is not None and not x.over else None
            if smile is not None and self._smile_why(book, x.key) is not None:
                smile = None  # not in use, or its quotes are not whole: no smile is read
            move, method = self._expected_move(book, x, at)
            if method == METHOD_IV and x.key in asked_rows:
                # Its five strikes are asked: figured again when their quotes come (below).
                awaited.update(dict.fromkeys(self._money_streams(book, x), x.index))
            infos.append(
                ExpirationInfo(
                    key=x.key,
                    root=e.root,
                    expiration_date=e.expiration_date,
                    settlement=e.settlement.lower(),
                    settles_at=x.settles,
                    kind=e.kind,
                    multiplier=e.multiplier,
                    standard=e.standard,
                    strikes=len(e.strikes),
                    forward=x.forward,
                    forward_source=x.forward_source,
                    atm_iv=s.atm_iv if s is not None and not x.over else math.nan,
                    expected_move=move,
                    expected_move_method=method,
                    broker_iv=x.broker_iv,
                    ex_dividends=x.dividends,
                    earnings_before=(
                        instant is not None and x.settles is not None and instant < x.settles
                    ),
                    note=note,
                    smile_model=None if smile is None else smile.model,
                    smile_rmse=math.nan if smile is None else smile.rmse,
                    smile_loose=smile is not None and smile.loose,
                    smile_at_limit=smile is not None and smile.at_limit,
                    smile_note=None if smile is None else self._smile_note(smile),
                    stops_trading_at=x.stops,
                    open_interest_day=interest.day(book.symbol, x.key),
                    open_interest_sweeping=interest.sweeping(book.symbol, x.key),
                    open_interest_unsent=interest.unsent(book.symbol, x.key),
                    smile_at=None if s is None or fit is None else fit.at,
                    smile_not_live=(
                        0 if s is None or fit is None else fit.not_live_of.get(x.key, 0)
                    ),
                )
            )
        before = book.infos
        book.infos, book.awaited, book.infos_at = infos, awaited, at
        if len(before) != len(infos):
            return list(range(len(infos)))
        return [i for i, (a, b) in enumerate(zip(before, infos, strict=True)) if not _same(a, b)]

    def _smile_note(self, smile: Slice) -> str | None:
        """What is to be said of a smile in words (the review of 2026-11-28: a slice was `ok`
        whatever its distance to the quotes, and a fallback was told nowhere)."""
        said: list[str] = []
        if smile.status == FAIL and smile.model == SSVI:
            said.append("the smile is the surface's fallback: the fit of this expiration failed")
        if smile.loose:
            share = smile.rmse / smile.atm_iv * 100
            text = (
                f"the smile misses its quotes by {smile.rmse * 100:.1f} volatility points "
                f"(RMS), {share:.1f} % of its at-the-money IV "
                f"(the bound is {self._surface.max_rmse_share * 100:g} %)"
            )
            if smile.at_limit:
                text += "; its solver stopped at its limit"
            said.append(text)
        return "; ".join(said) or None

    def _earnings(
        self, book: _Book, at: datetime
    ) -> tuple[date, TimeOfDay | None, bool | None] | None:
        report = next_report(book.metrics, at)
        return (
            None if report is None else (report.report_date, report.time_of_day, report.estimated)
        )

    def _expected_move(self, book: _Book, x: _Exp, at: datetime) -> tuple[float, str]:
        """The expected move of an expiration and the name of its rule. From the quotes of the
        five strikes around the money, which the surface asks for the expirations whose row is
        shown or that are in use; the money is the forward where there is one, else the spot.
        Where those quotes are not there, from the broker's IV of the expiration, the figure on
        its row: the underlying's price times that IV times the root of the time to the
        settlement. NaN where neither is there (decided 2026-12-02, owner; WP-1.4D)."""
        if x.over or not len(x.strikes):
            return math.nan, METHOD
        money = x.forward if math.isfinite(x.forward) else book.spot
        found = math.nan
        if math.isfinite(money):
            e = x.expiration
            lo, hi = _around_money(x.strikes, money)
            calls = [e.call_streams[k] or "" for k in range(lo, hi)]
            puts = [e.put_streams[k] or "" for k in range(lo, hi)]
            column = self._market.column
            found = expected_move(
                x.strikes[lo:hi],
                column(_QUOTE, "bid", calls),
                column(_QUOTE, "ask", calls),
                column(_QUOTE, "bid", puts),
                column(_QUOTE, "ask", puts),
                money,
            )
        if math.isfinite(found) or x.settles is None:
            return found, METHOD
        return from_iv(book.spot, x.broker_iv, tau_cal(at, x.settles)), METHOD_IV

    def _money_streams(self, book: _Book, x: _Exp) -> list[str]:
        """The contracts whose quotes the expected move of an expiration is made from."""
        money = x.forward if math.isfinite(x.forward) else book.spot
        if not math.isfinite(money) or not len(x.strikes):
            return []
        e = x.expiration
        lo, hi = _around_money(x.strikes, money)
        streams = [s for k in range(lo, hi) for s in (e.call_streams[k], e.put_streams[k])]
        return [s for s in streams if s is not None]

    def _head(self, book: _Book) -> Head:
        at = self._now()
        earnings = self._earnings(book, at)
        return Head(
            underlying=book.symbol,
            kind=None if book.security is None else book.security.kind,
            spot=book.spot,
            spot_source=book.spot_source,
            at=at,
            stale_after_s=self._config.stale_after_s,
            earnings=None if earnings is None else earnings[0],
            earnings_time=None if earnings is None else earnings[1],
            earnings_estimated=None if earnings is None else earnings[2],
            iv_index=None if book.metrics is None else book.metrics.iv_index,
            iv_at=None if book.metrics is None else book.metrics.iv_updated_at,
            margin_views=self._config.margin_views,
            spot_received_at=book.spot_received,
            most_windows=self._config.most_windows,
            most_strikes=self._config.most_strikes,
            most_listed=self._config.most_listed,
            broker_iv_rank=None if book.metrics is None else book.metrics.broker_iv_rank,
            broker_iv_rank_at=(
                None if book.metrics is None else book.metrics.broker_iv_rank_updated_at
            ),
        )

    # ------------------------------------------------------------------ the flush

    async def _take(self, changes: Changes) -> None:
        async for flush in changes:
            try:
                self._flush(flush.changed, flush.at)
            except Exception:
                self._errors += 1
                if self._errors % LOG_EVERY == 1:
                    LOG.exception("chain: a flush failed (%d so far)", self._errors)

    def _flush(
        self,
        changed: Mapping[EventType, frozenset[str]],
        at: datetime,
        books: Sequence[_Book] | None = None,
    ) -> None:
        """What is due, in one call. A flush of the market state comes only when something
        changed, so the timer of each underlying calls this too, with nothing changed: the
        contracts that have aged, and those whose expiration has settled."""
        started, cpu = time.perf_counter(), time.thread_time()
        quotes = changed.get(_QUOTE, frozenset())
        due: list[_Cell] = []
        moved: list[_Book] = []
        settled: set[str] = set()
        held = list(self._books.values()) if books is None else books
        for book in held:
            if not book.ready.is_set() or book.security is None:
                continue
            if self._update_spot(book):
                moved.append(book)
            if self._forwards(book, at):
                # A new fit: the forwards and the IVs of the expirations at once.
                headers = self._infos(book, at)
                for view in book.views:
                    view._mark_expirations(headers)
            elif (
                book.awaited
                and not quotes.isdisjoint(book.awaited)
                and (book.infos_at is None or (at - book.infos_at).total_seconds() >= INFOS_S)
            ):
                # The quotes of a row of the list that shows the broker's figure have come: its
                # own expected move now, not with the next turn of the timer (found 2026-12-04,
                # WP-1.4D: the row showed the broker's figure for up to 6 s).
                headers = self._infos(book, at)
                for view in book.views:
                    view._mark_expirations(headers)
            if not book.cells:
                continue
            streams = list(book.cells)
            bids = self._market.column(_QUOTE, "bid", streams)
            asks = self._market.column(_QUOTE, "ask", streams)
            for stream, bid, ask in zip(streams, bids, asks, strict=True):
                cell = book.cells[stream]
                x = cell.exp
                if x.over:
                    if cell.at is not None or math.isfinite(cell.iv):
                        cell.at, cell.iv, cell.greeks = None, math.nan, _NO_GREEKS
                        settled.add(stream)
                    continue
                if cell.at is None or (at - cell.at).total_seconds() >= RECOMPUTE_S:
                    due.append(cell)
                elif stream in quotes and not (
                    _same_number(bid, cell.bid) and _same_number(ask, cell.ask)
                ):
                    due.append(cell)
                elif _moved(x.forward, cell.forward):
                    due.append(cell)
        if due:
            fails = self._compute(due, at)
            self._failed.update(int(f) for f in fails[fails != FAIL_OK])
            if self._config.broker_greeks == "failed" and self._note_failed(held, due):
                self._state_demand()
            took, used = time.perf_counter() - started, time.thread_time() - cpu
            self.timings.append((len(due), took, used))
            self._flushes += 1
            self._computed += len(due)
            self._largest = max(self._largest, len(due))
        touched = set(changed.get(_QUOTE, ())) | set(changed.get(_GREEKS, ()))
        touched |= set(changed.get(_SUMMARY, ())) | set(changed.get(_TRADE, ()))
        touched |= {c.stream for c in due} | settled
        for book in held:
            head = book in moved
            for view in book.views:
                view._mark(touched)
                if head:
                    view._mark_head()

    def _note_failed(self, books: Sequence[_Book], cells: Sequence[_Cell]) -> bool:
        """The contracts of the rows in view whose own inversion has failed: their Greeks are
        asked of the broker from now on, while the row stays in view (decision 10). Whether
        there is a new one. A ticket's own contract is not among them: it asks by itself."""
        # Not one whose quote or whose forward has not come yet: that is no failure of the
        # inversion, and the broker's Greeks of every row would be asked at each opening.
        failed = {
            c.stream
            for c in cells
            if c.fail != FAIL_OK
            and math.isfinite(c.forward)
            and (math.isfinite(c.bid) or math.isfinite(c.ask))
        }
        if not failed:
            return False
        new = False
        for book in books:
            rows = {s for view in book.views for s in view.rows_quotes}
            fresh = (failed & rows) - book.failed
            if fresh:
                book.failed |= fresh
                new = True
        return new

    def _compute(self, cells: Sequence[_Cell], at: datetime) -> np.ndarray:
        """One call of the pricing core for these contracts (MKT-04). Returns the reason codes
        of the inversions."""
        streams = [c.stream for c in cells]
        column = self._market.column
        bid = np.array(column(_QUOTE, "bid", streams), dtype=np.float64)
        ask = np.array(column(_QUOTE, "ask", streams), dtype=np.float64)
        price = mids(bid, ask)
        exps = [c.exp for c in cells]
        tick = np.array(
            [
                x.expiration.ticks.tick(p) if x.expiration.ticks is not None and p == p else 0.0
                for x, p in zip(exps, price, strict=True)
            ]
        )
        values = contract_values(
            price,
            np.array([x.forward for x in exps]),
            np.array([c.strike for c in cells]),
            np.array([x.tau for x in exps]),
            np.array([x.df for x in exps]),
            np.array([x.spot for x in exps]),
            np.array([c.is_call for c in cells], dtype=bool),
            np.array([x.proportional for x in exps], dtype=bool),
            tick=tick,
            dpv_dr=np.array([x.dpv_dr for x in exps]),
            # A PV that the forward implies and the schedule does not hold runs out in a
            # line, as in the ticket's grid (s3t.pricing.escrowed; 2026-11-28, WP-1.3R).
            unscheduled=np.array([not x.dividends for x in exps], dtype=bool),
        )
        units = position_units({k: values.greeks[k] for k in _GREEK_KEYS}, 1.0, 1.0)
        delta, gamma, theta, vega = (units[k] for k in _GREEK_KEYS)
        fails = values.fail
        for n, c in enumerate(cells):
            c.at, c.bid, c.ask, c.forward = at, float(bid[n]), float(ask[n]), c.exp.forward
            c.iv, c.fail = float(values.iv[n]), int(fails[n])
            c.greeks = (float(delta[n]), float(gamma[n]), float(theta[n]), float(vega[n]))
        return fails

    # ------------------------------------------------------------------ rows

    def _rows(
        self, book: _Book, pairs: Sequence[tuple[_Exp, int]], *, compute: bool = False
    ) -> tuple[Row, ...]:
        """The rows of these strikes. With ``compute``, contracts that no view holds are
        computed for this call alone (the bulk route)."""
        if not pairs:
            return ()
        cells = book.cells
        if compute:
            extra: dict[str, _Cell] = {}
            for exp, k in pairs:
                e = exp.expiration
                for right, stream, symbol in (
                    ("call", e.call_streams[k], e.calls[k]),
                    ("put", e.put_streams[k], e.puts[k]),
                ):
                    if stream is not None and stream not in cells and not exp.over:
                        extra[stream] = _Cell(
                            stream, symbol or stream, e.strikes[k], right == "call", exp
                        )
            if extra:
                self._compute(list(extra.values()), self._now())
                cells = {**cells, **extra}
        streams: list[str] = []
        for exp, k in pairs:
            e = exp.expiration
            streams += [e.call_streams[k] or "", e.put_streams[k] or ""]
        market, column = self._market, self._market.column
        bid, ask = column(_QUOTE, "bid", streams), column(_QUOTE, "ask", streams)
        bid_size, ask_size = (
            column(_QUOTE, "bid_size", streams),
            column(_QUOTE, "ask_size", streams),
        )
        volume = column(_TRADE, "day_volume", streams)
        interest = self._interest.values(streams)
        b_iv, b_delta = column(_GREEKS, "iv", streams), column(_GREEKS, "delta", streams)
        b_gamma, b_theta = column(_GREEKS, "gamma", streams), column(_GREEKS, "theta", streams)
        b_vega = column(_GREEKS, "vega", streams)
        received = market.received(_QUOTE, streams)
        greeks_received: list[datetime | None] | None = None
        bid_at = market.instants(_QUOTE, "bid_time", streams)
        ask_at = market.instants(_QUOTE, "ask_time", streams)
        now = self._now()
        limit = timedelta(seconds=self._config.stale_after_s)
        rows: list[Row] = []
        for n, (exp, k) in enumerate(pairs):
            e = exp.expiration
            sides: list[Side | None] = []
            for j, symbol in ((2 * n, e.calls[k]), (2 * n + 1, e.puts[k])):
                stream = streams[j]
                if not stream or symbol is None:
                    sides.append(None)
                    continue
                cell = cells.get(stream)
                own_at = [t for t in (bid_at[j], ask_at[j]) if t is not None]
                quote_at = max(own_at) if own_at else received[j]
                side_at = received[j]
                own = cell is not None and cell.at is not None and cell.fail == FAIL_OK
                broker = math.isfinite(b_iv[j]) or math.isfinite(b_delta[j])
                if exp.over:
                    source: Source = NONE
                    values = (math.nan,) * 5
                elif own:
                    assert cell is not None
                    source, values = OWN, (cell.iv, *cell.greeks)
                elif broker:
                    source = BROKER
                    values = (b_iv[j], b_delta[j], b_gamma[j], b_theta[j], b_vega[j])
                    # As old as the older of what it shows: the quote, the Greeks event.
                    if greeks_received is None:
                        greeks_received = market.received(_GREEKS, streams)
                    their = greeks_received[j]
                    if their is not None and (side_at is None or their < side_at):
                        side_at = their
                else:
                    source, values = NONE, (math.nan,) * 5
                iv, delta, gamma, theta, vega = (_finite(v) for v in values)
                sides.append(
                    Side(
                        symbol=symbol,
                        bid=_finite(bid[j]),
                        ask=_finite(ask[j]),
                        bid_size=_finite(bid_size[j]),
                        ask_size=_finite(ask_size[j]),
                        quote_at=quote_at,
                        stale=quote_at is not None and now - quote_at > limit,
                        iv=iv,
                        delta=delta,
                        gamma=gamma,
                        theta=theta,
                        vega=vega,
                        source=source,
                        volume=_finite(volume[j]),
                        open_interest=_finite(interest[j]),
                        broker_iv=math.nan if exp.over else _finite(b_iv[j]),
                        received_at=side_at,
                    )
                )
            call, put = sides
            strike = e.strikes[k]
            money = exp.forward if math.isfinite(exp.forward) else book.spot
            otm = call if math.isfinite(money) and strike >= money else put
            rows.append(
                Row(
                    exp.index,
                    strike,
                    math.nan if otm is None else otm.iv,
                    call,
                    put,
                    NONE if otm is None else otm.source,
                )
            )
        return tuple(rows)


# ---------------------------------------------------------------------- helpers


def _expiration_ivs(metrics: MarketMetrics | None) -> dict[tuple[date, str], float | None]:
    """The broker's IV of each expiration, by date and settlement."""
    if metrics is None:
        return {}
    return {(x.expiration_date, x.settlement): x.iv for x in metrics.expiration_ivs}


def _around_money(strikes: np.ndarray, money: float) -> tuple[int, int]:
    """The range of the five strikes around the money."""
    i = int(np.argmin(np.abs(strikes - money)))
    return max(0, i - 2), min(len(strikes), i + 3)


def _finite(x: float) -> float:
    return x if x - x == 0.0 else math.nan


def _same_number(a: float, b: float) -> bool:
    return a == b or (math.isnan(a) and math.isnan(b))


def _moved(now: float, then: float) -> bool:
    if math.isfinite(now) != math.isfinite(then):
        return True
    return math.isfinite(now) and abs(now / then - 1.0) >= FORWARD_MOVE


def _same(a: ExpirationInfo, b: ExpirationInfo) -> bool:
    for f in a.__dataclass_fields__:
        x, y = getattr(a, f), getattr(b, f)
        if isinstance(x, float) and isinstance(y, float):
            if not _same_number(x, y):
                return False
        elif x != y:
            return False
    return True


def _report_instant(day: date, time_of_day: TimeOfDay | None) -> datetime:
    """When a report counts as out: before the open at 09:30, after the close at 16:00, and
    at the start of the day when the time is not known, New York time."""
    clock = {"before_open": (9, 30), "after_close": (16, 0)}.get(time_of_day or "", (0, 0))
    return datetime(day.year, day.month, day.day, *clock, tzinfo=_NY)


__all__ = (
    "BROKER",
    "NONE",
    "OWN",
    "Asked",
    "ChainService",
    "ChainStatus",
    "ChainUnavailable",
    "ChainView",
    "Contract",
    "ExpirationInfo",
    "ExpirationPricing",
    "ExpirationSnapshot",
    "Head",
    "Part",
    "RepeatLimit",
    "Row",
    "Side",
    "ViewNote",
    "Window",
    "WindowRefused",
)
