"""The volatility surface of the underlyings that a view watches (PRC-05 to PRC-07 in use; PRF-05).

A view takes a :class:`Watch` on an underlying, says which expirations it needs, and releases
it. While an underlying is watched the service subscribes the quotes those expirations need,
fits them in the process pool on a timer and on demand, and keeps the latest result. Without a
watch it does nothing: no consumer of the feed, no taker of the market state, no task, and no
task for the pool, which starts its processes with the first fit. Decided 2026-11-27 (owner,
WP-1.1; requirements, section 3, "The surface package", part 2).

**The demand follows the need** (decided 2026-12-02 and 2026-12-03, owner; WP-1.4D, part 2;
requirements, section 3, "The subscription demand by need"). Until then every open expiration
had its core and its wings, whoever watched. Now a watch states two sets of expirations
(:meth:`Watch.ask`), and an expiration that is in neither asks nothing:

- **rows**: the expirations whose row somebody looks at. Each asks ``ROW_STRIKES`` strikes
  around the money, calls and puts: they give the parity forward, an at-the-money IV and the
  quotes of the expected move. No smile is read from them.
- **smiles**: the expirations in use, of which a number is read: a ticket's leg, a date
  between two of them. Each asks ``core_strikes`` strikes each side of the money, calls and
  puts, and the out-of-the-money strikes: the calls out to ``wing_deviations`` at-the-money
  standard deviations, at most ``wing_strikes`` of them, and the puts out to
  ``put_deviations``, thinned to the same density. The put side reaches further because the
  fit reads it further: its delta cut ends the calls at about 1.6 deviations (measured on SPY
  and AMD, 2026-12-04).

**Which underlyings.** Stocks, ETFs and indexes. A futures product is not fitted yet; a watch on
one has a problem and no surface.

**Which expirations can be asked.** Every open one of a standard option root. An adjusted root
(after a split, a special dividend, a merger) delivers something else than the underlying, so
put-call parity on the underlying's price does not hold for it: it is left out, and the status
counts what was left out.

**The subscriptions.** One consumer of the feed, ``surface``, in the class of the views, for all
watched underlyings. Of each option only the quote; of the underlying its quote and trade, for
the spot: the quote's mid of a stock or an ETF, else the last trade; the last trade of an index,
whose quote is too wide to be a price. The demand is stated in the order spots, cores of the
smiles, rows, wings, each from the nearest expiration on, so a budget that is short cuts the
farthest wings first (SUB-03). The pairs of an expiration that a watch marks as resting are
marked so for the feed, until their first values are there (``s3t.subs.feed``).

**The set is chosen in steps,** because each step needs what the one before brings: the spot
first, then the strikes around it, then the wings, whose reach needs the at-the-money IV of the
expiration itself. An expiration whose row was shown has one, and gets its wings at once. The
wings are thinned on a fixed lattice of the listed strikes (every n-th strike by its index), and
an expiration is chosen anew only when the money has moved by ``RECENTRE`` strikes, or the money
or the reach by the share ``KEEP`` of the reach. Otherwise every fit would change
subscriptions. A row follows the strike nearest the money.

**A number does not depend on what else is open.** Every expiration is fitted by itself
(``s3t.pricing.surface.fit_slices``), and the reach of its wings comes from its own
at-the-money IV, never from a neighbour's. So the smile of an expiration is the same whichever
other expirations a window or another ticket has put in use.

**A smile is served when it is whole** (:meth:`Watch.why`): the expiration is in use, its wings
are chosen, and every pair of its set has a value, or the feed has sent all of its pairs and
``FILL_LOOKS`` looks brought no new one. Until then there is no smile and a reason, not a smile
without wings (2026-12-03: such a smile was off by 1.0 to 3.7 points of P(below) on real
quotes, requirements, section 3, "WP-1.4, part 2", item 4). A smile whose pairs the budget
cuts is not whole.

**The service judges its own pairs, and no one else's** (2026-12-05, WP-1.5R; the review of that
day). What the feed does with the pairs of this consumer is read at every look
(``Demand.own``): which the budget cuts, which rest, which the connection does not hold yet.
Until then the fill was judged from the figures of the whole feed, so a page that scrolled or a
sweep of the open interest kept a smile from becoming whole for as long as it went on; and the
cut was looked for only while a set filled, so one that came later was not seen, and the smile
was fitted without its wing. Now: an expiration counts its quiet looks by itself, and only its
own sending, its own new values and new strikes of its own start the count anew; a cut is seen
at the look that the feed's :class:`~s3t.subs.feed.Reduction` wakes, and an expiration that was
cut waits for its quotes again when the cut ends, because the market state does not keep the
values of a cut pair. A lost session changes nothing for a set that has its values: it stays
whole, and the new session is waited for by the rule of "When it fits".

**Helpers.** A smile in use that is whole and has no own fit (too few quotes that can be fitted,
or no solution free of arbitrage) takes the SSVI shape of its nearest listed neighbours in
time, which are then asked as smiles too: two at first, two more when fewer than two of them
have an own fit, ``most_helpers`` at most. The shape is pooled over the helpers of that
expiration alone. A number read from such a smile is marked ``unreliable`` by its reader.

**What was left is kept for the feed's hold** (``keep_s``; 2026-12-03, WP-1.4D): the chosen
strikes of an expiration that went out of use, and of an underlying that was left also its last
fit, as data: no demand, no taker, no task. The feed holds the pairs for that time (SUB-04), and
a return costs no subscription change only when all of them are asked for at once; chosen again
in steps, the wings would be asked for later, when the feed may have let them go.

**When it fits.** Every ``refresh_s`` seconds, and not when no quote of the set changed since the
fit before, unless that fit is older than ``max_age_s`` (decided 2026-12-05, WP-1.5R): the time
to the settlement has moved, and the same quotes then mean another IV. A turn begins when a fit
begins, or when a turn is skipped: a look that something woke between two turns, a watch that
changed what it needs, fits nothing and leaves the turn where it was (2026-12-15; until then the
wait began anew with the whole turn at every such look, and a turn came up to one turn late). A
fit is read with its IV kept and the time of now, which is right for seconds; on a closed market
no quote changes, and Friday's fit read on Sunday gave a short put that expires on Monday a POP
of 96.9 where its quotes price 85.9. While a set fills it looks every ``FILL_S`` seconds
instead, and fits at such a look when a quote changed; and it looks every ``SOON_S`` while
something that is asked waits for its strikes or its values.

A set that has got its values is fitted at once: an expiration is due at the look that finds a
value of every pair of its set, unless the fit before took a value of each of them. What that
fit took counts, not what it was begun with: on a market that moves, the look that an ask wakes
fits before the new pairs have a value, and the expiration is due again when they come. An
expiration that only got back values the fit before took (a row that a date control passed)
makes no fit due. So a set that is asked beside others waits for its quotes, as a first one
does, and not for the timer (decided 2026-12-14, owner; WP-1.7R, part 1b. Until then the fit
that the ask woke counted the pairs it was begun with, and a newly chosen date, a leg moved to
another expiration and rows that came into view waited for the turn after it, 30 s: the review
of that day). A smile that has become whole is fitted at once too.

A fit on demand runs at once, whatever changed; before the first values are there it waits for
them. Whether a quote changed is judged by the receipts the last fit took: a flush that brings
only quotes the fit took already does not count (2026-12-08: after a return the last quotes
sent again came after the fit that took them, and the turn fitted them again).

**At a new session of the stream** (decided 2026-12-08, the backend session): the latest fit
took quotes that the new session has not confirmed, and a number read from it is not live until
a fit takes them again. From the session's start the service looks every ``SOON_S``. The fit is
due as soon as the session has confirmed the quotes of the whole set: the feed holds each pair
(``Demand.own``), and each value was received in the session. It is also due when ``FILL_LOOKS``
looks, ``FILL_S`` apart, bring no new one once some came, since a contract without a market sends
nothing again; a session that sends nothing is a stalled one, and its fit would make no number
live. The wait lasts one turn of the timer at most, and the turn of the timer starts again from
that fit. A drop that is held makes nothing due. A session that ends before its quotes are
confirmed is waited for again at the next one. The fits that a return makes due go to the pool
at most ``[numerics] workers`` less one at a time, and at least one: every watched underlying is
due at once at a return, and this leaves a worker to the other services (PRF-05). The rows are
waited for with the smiles, since the chain's figures of a row come from the same fit. The feed
sends the set again at its own pace (``[subscriptions] changes_per_minute`` less the reserve:
about 133 pairs a second), so the fit comes when the last pair of the set is back.

The fits of one underlying run one after the other, each warm from the one before.

**Which quotes a fit uses.** The stored values, live or not: the result carries the time of the
data and the count of the values that the current session has not confirmed. An expiration is
left out from its settlement instant on.

**Failures.** A fit that fails is counted and logged, and the last surface stays with its data
time. The broker's documents are read once per New York day of the data; when they cannot be
read, the read is tried again and the ones of the day before stay in use.

**What runs on the event loop** is the choice of the set, the statement of the demand, the
judging of the set at a look and the gathering of the inputs; the longest of them is in the
status (PRF-05; the judging since 2026-12-08). The fit itself, with the
forwards and the IV of the mids, runs in a worker (``s3t.analysis.surface_task``).
"""

import asyncio
import logging
import math
import time
from collections.abc import Callable, Collection, Coroutine, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np

from s3t.analysis import surface_task
from s3t.broker.instruments import Expiration, OptionChain, Security
from s3t.broker.interface import (
    BrokerError,
    BrokerUnavailable,
    EventType,
    ForbiddenCall,
    NotFound,
    RateLimited,
    StreamState,
    Sub,
)
from s3t.broker.limits import Sleep
from s3t.config import SurfaceConfig
from s3t.market.registry import Instruments
from s3t.market.settlement import settles_at
from s3t.market.state import Changes, MarketState
from s3t.pricing import Dividend, model_forward, parity, pv_dividends, tau_cal
from s3t.pricing.rates import RateCurve
from s3t.pricing.surface import OK, Settings, SliceInput, Surface, Warm
from s3t.refdata.calendar import ExchangeCalendar
from s3t.refdata.dividends import Dividends
from s3t.subs.feed import NOTHING, Demand, Feed, Priority, Reader, Reduction
from s3t.system.pool import Pool

CONSUMER = "surface"
FILL_S = 2.0
"""Seconds between looks while the set of an underlying fills."""
SOON_S = 0.25
"""Seconds between looks while a smile in use is not whole."""
FILL_LOOKS = 3
"""Looks in a row, ``FILL_S`` apart, without a new value after which a set counts as filled."""
ROW_STRIKES = 5
"""The strikes of an expiration whose row is shown: the one nearest the money and two each side,
which is what the expected move reads (``s3t.pricing.moves``)."""
HELPERS_STEP = 2
"""So many neighbours are asked to help at a time."""
HELPERS_FIT = 2
"""No more are asked once so many of them have an own fit."""
RETRY_S = 30.0
"""Seconds until the broker is asked again after it could not be."""
RECENTRE = 2
"""Strikes by which the money has to move before the core of an expiration moves."""
KEEP = 0.15
"""The wings of an expiration stay while the money has moved by less than this share of their
reach and the reach has changed by less than this share."""
LOG_EVERY = 100

_NY = ZoneInfo("America/New_York")
_DAY = timedelta(days=1)
_NO_TIME = timedelta(0)
_EXDIV_WINDOW = timedelta(days=2 * parity.EXDIV_DAYS + 4)  # holds that many sessions
_QUOTE, _TRADE = EventType.QUOTE, EventType.TRADE

LOG = logging.getLogger(__name__)


class SurfaceUnavailable(Exception):
    """There is no surface: the message says why."""


@dataclass(frozen=True)
class Expiry:
    """An expiration of a fit. ``key`` is the key of its slice in the surface."""

    key: str
    root: str
    expiration_date: date
    settles_at: datetime
    """UTC. The instant its options are priced to (``s3t.market.settlement``)."""


@dataclass(frozen=True, eq=False)
class SurfaceFit:
    """One fit of one underlying."""

    underlying: str
    number: int
    """Rises with every fit of this watch of the underlying, from 1."""
    at: datetime
    """UTC. The time of the data when the quotes were taken."""
    surface: Surface
    expirations: Mapping[str, Expiry]
    """By the key of the slice."""
    spot: float
    """The price of the underlying that the fit saw; NaN when it had none."""
    values: int
    """Option quotes among the inputs."""
    not_live: int
    """Of them, not confirmed by the current session of the stream."""
    fit_s: float
    """Seconds of the fit in its worker."""
    cpu_s: float
    """CPU seconds of the worker for it."""
    took_s: float
    """Seconds from handing the inputs to the pool until the result was back."""
    gather_s: float
    """Seconds on the event loop to take the quotes and make the inputs (PRF-05)."""
    select_s: float
    """Seconds on the event loop to choose the set again from the result."""
    whole: frozenset[str] = frozenset()
    """The keys of the expirations whose set was whole when the quotes were taken: only of
    these may a smile be read (:meth:`Watch.why`)."""
    not_live_of: Mapping[str, int] = field(default_factory=dict)
    """Per expiration, the option quotes among its inputs that the current session of the
    stream had not confirmed: only the keys that have one (WP-1.5R, for the live rule of the
    page, UI-05)."""


@dataclass(frozen=True)
class WatchedStatus:
    """One watched underlying, for the health route (SEC-08)."""

    underlying: str
    watchers: int
    problem: str | None
    """Why there is no surface, or why the last fit failed."""
    filling: bool
    """The set of pairs is still being chosen or its first values are still coming."""
    expirations: int
    """Expirations in the set: the rows and the smiles."""
    left_out: int
    """Open expirations that the broker lists and the set does not hold: of a root that is not
    standard (an adjusted contract), or without a settlement instant."""
    pairs: int
    """Pairs asked of the feed. What the budget granted is in the use of the consumer."""
    fits: int
    skipped: int
    """Looks at which no quote had changed."""
    failures: int
    last_fit_at: datetime | None
    """UTC, the time of the data of the latest fit."""
    last_fit_s: float | None
    """Seconds of the latest fit in its worker."""
    values: int | None
    not_live: int | None
    slices: Mapping[str, int]
    """The slices of the latest fit by status: ok, sparse, fail, none."""
    loose: int
    """Of them, smiles further from their quotes than ``[surface] max_rmse_share``."""
    at_limit: int
    """Of them, smiles whose solver stopped at its limit of evaluations. On real quotes that
    is the usual end of a fit, and no fault by itself."""
    loop_ms_max: float
    """The longest step of this underlying on the event loop so far, in milliseconds
    (PRF-05)."""
    rows: int = 0
    """Of the expirations, those of which only the row is asked."""
    smiles: int = 0
    """Those in use: asked with their wings by a watch."""
    helpers: int = 0
    """Those asked with their wings only to give a smile without an own fit its shape."""
    whole: int = 0
    """Of the smiles and the helpers, those whose set has its values."""


@dataclass(frozen=True)
class SurfaceStatus:
    refresh_s: float
    watched: tuple[WatchedStatus, ...]
    kept: tuple[str, ...] = ()
    """Underlyings that nobody watches and whose last fit is kept for the hold."""


def spot_of(market: MarketState, security: Security) -> tuple[float, str]:
    """The price of an underlying and where it came from: the quote's mid of a stock or an ETF,
    else the last trade; the last trade of an index, whose quote is too wide to be a price (note
    B, section 5). NaN and "none" when there is none. The chain uses the same price
    (``s3t.analysis.chain``)."""
    stream = [security.stream_symbol]
    if security.kind != "index":
        bid = market.column(_QUOTE, "bid", stream)[0]
        ask = market.column(_QUOTE, "ask", stream)[0]
        if bid > 0 and ask >= bid:
            return (bid + ask) / 2, "quote"
    last = market.column(_TRADE, "price", stream)[0]
    return (last, "trade") if last > 0 else (math.nan, "none")


# ---------------------------------------------------------------------- the choice of strikes


@dataclass(frozen=True)
class Choice:
    """The strikes of one expiration, as indexes into its listed strikes."""

    centre: int
    """The index of the first strike at or above the money when the core was placed; of a row,
    the index of the strike nearest the money."""
    core: tuple[int, int]
    """The core: the indexes from the first up to, not including, the second."""
    wing_money: float
    """The money the wings were chosen at; 0 without wings."""
    wing_reach: float
    """How far they reach, in log-moneyness; 0 without wings."""
    put_step: int
    call_step: int
    """Every so many-th listed strike is a wing strike."""
    puts: tuple[int, ...]
    """The put wing, from the money outwards."""
    calls: tuple[int, ...]
    row: bool = False
    """Only the strikes of a row: no smile is read from them."""

    @property
    def pairs(self) -> int:
        return 2 * (self.core[1] - self.core[0]) + len(self.puts) + len(self.calls)


def choose(
    strikes: np.ndarray,
    money: float,
    reach: float | None,
    *,
    core: int,
    wing: int,
    put: float = 1.0,
    before: Choice | None = None,
) -> Choice:
    """The strikes of an expiration around ``money``. ``reach`` is how far the call side goes,
    in log-moneyness; None when it is not known, and then the wings of ``before`` stay. The
    put side goes ``put`` times as far, with as many times ``wing`` strikes at most, so that it
    is thinned to the same density (decided 2026-12-04)."""
    n = len(strikes)
    centre = int(np.searchsorted(strikes, money))
    if before is not None and abs(centre - before.centre) < RECENTRE:
        centre = before.centre
    lo, hi = max(0, centre - core), min(n, centre + core)
    wing_money, wing_reach, put_step, call_step = 0.0, 0.0, 1, 1
    kept = before is not None and before.wing_reach > 0
    if kept and reach is not None and reach > 0:
        assert before is not None
        moved = abs(math.log(money / before.wing_money))
        kept = moved <= KEEP * before.wing_reach and abs(reach / before.wing_reach - 1) <= KEEP
    if kept:
        assert before is not None
        wing_money, wing_reach = before.wing_money, before.wing_reach
        put_step, call_step = before.put_step, before.call_step
    elif reach is not None and reach > 0:
        wing_money, wing_reach = money, reach
    if not wing_reach > 0:
        return Choice(centre, (lo, hi), 0.0, 0.0, 1, 1, (), ())
    low = int(np.searchsorted(strikes, wing_money * math.exp(-wing_reach * put), "left"))
    high = int(np.searchsorted(strikes, wing_money * math.exp(wing_reach), "right"))
    most_puts = max(1, round(wing * put))
    if not kept:
        put_step = max(1, math.ceil(max(lo - low, 0) / most_puts))
        call_step = max(1, math.ceil(max(high - hi, 0) / wing))
    puts = tuple(i for i in range(lo - 1, low - 1, -1) if i % put_step == 0)[:most_puts]
    calls = tuple(i for i in range(hi, high) if i % call_step == 0)[:wing]
    return Choice(centre, (lo, hi), wing_money, wing_reach, put_step, call_step, puts, calls)


def choose_row(strikes: np.ndarray, money: float) -> Choice:
    """The strikes of a row: the one nearest ``money`` and ``ROW_STRIKES // 2`` each side. It
    follows the money strike by strike, as the expected move does that reads them."""
    n, side = len(strikes), ROW_STRIKES // 2
    centre = int(np.argmin(np.abs(strikes - money)))
    lo, hi = max(0, centre - side), min(n, centre + side + 1)
    return Choice(centre, (lo, hi), 0.0, 0.0, 1, 1, (), (), row=True)


# ---------------------------------------------------------------------- the state of an underlying


@dataclass(frozen=True, eq=False)
class _Exp:
    """An open expiration and what does not change during a day."""

    key: str
    expiration: Expiration
    settles: datetime
    strikes: np.ndarray
    dividends: tuple[Dividend, ...]
    """The schedule's dividends that go ex up to the expiration date."""
    exdiv_near: bool
    """One of them goes ex within ``parity.EXDIV_DAYS`` sessions."""


@dataclass(frozen=True, eq=False)
class _Rows:
    """The chosen strikes of all expirations as flat parallel columns, for the gathering."""

    spans: tuple[tuple[_Exp, int, int], ...]
    """Each expiration with the range of its rows."""
    strike: np.ndarray
    calls: tuple[str, ...]
    """Stream symbols; empty where that side is not asked for or not listed."""
    puts: tuple[str, ...]
    core: tuple[Sub, ...]
    """The cores of the smiles."""
    rows: tuple[Sub, ...]
    """The strikes of the expirations of which only the row is asked."""
    wings: tuple[Sub, ...]
    symbols: frozenset[str]
    by_key: Mapping[str, tuple[Sub, ...]]
    """The pairs of each expiration."""


@dataclass(frozen=True)
class _Ask:
    """What one watch needs of its underlying."""

    rows: frozenset[str] = frozenset()
    smiles: frozenset[str] = frozenset()
    resting: frozenset[str] = frozenset()


_NOTHING = _Ask()


class _Underlying:
    def __init__(self, symbol: str) -> None:
        self.symbol = symbol
        self.watchers = 0
        self.asks: dict[int, _Ask] = {}
        """What each watch needs, by the watch's number."""
        self.want_rows: frozenset[str] = frozenset()
        self.want_smiles: frozenset[str] = frozenset()
        self.rest: frozenset[str] = frozenset()
        """The expirations whose pairs follow a control that moves, for every watch that asks
        for them."""
        self.families: dict[str, tuple[str, ...]] = {}
        """The helpers of each smile in use that has no own fit."""
        self.task: asyncio.Task[None] | None = None
        self.closed = False
        self.security: Security | None = None
        self.day: date | None = None
        """The New York day the documents were read for."""
        self.chain: OptionChain | None = None
        """The chain document the expirations were made from."""
        self.exps: tuple[_Exp, ...] = ()
        self.left_out = 0
        self.choices: dict[str, Choice] = {}
        self.kept: dict[str, tuple[Choice, datetime]] = {}
        """The choice of an expiration that went out of the set, with the time it went."""
        self.rows: _Rows | None = None
        self.reread = False
        """The documents were read again: the rows are of the ones before."""
        self.spot_subs: tuple[Sub, ...] = ()
        self.symbols: frozenset[str] = frozenset()
        self.changed = False
        """A quote of the set changed since the inputs of the last fit were taken: set by the
        market's flushes, and checked against :attr:`taken` before a turn fits for it."""
        self.taken: tuple[datetime | None, ...] | None = None
        """The receipt times of the set's quotes and of the underlying's quote and trade when the
        last fit took its inputs. A flush can come after a fit that took its quotes already: the
        last ones sent again after a return of the stream did, and the turn after the fit at
        the return fitted the same quotes again (found 2026-12-08)."""
        self.wake = asyncio.Event()
        self.news = asyncio.Event()
        """Set, and replaced, whenever a fit ended or the state changed for good."""
        self.listeners: dict[int, Callable[[], None]] = {}
        """Who is told at the same moments, by the number of its watch (:meth:`Watch.listen`)."""
        self.wanted = 0
        """The number of the fit that a fit on demand waits for."""
        self.runs = 0
        """Fits begun."""
        self.ended = 0
        self.failed_run = 0
        """The number of the last fit that failed."""
        self.latest: SurfaceFit | None = None
        self.warm: Warm | None = None
        self.filling = True
        self.present: dict[str, int] = {}
        """Per expiration the values of its set in the market state at the last look."""
        self.quiet: dict[str, int] = {}
        """Per expiration that has not got its values: the looks in a row, ``FILL_S`` apart,
        that found all of its pairs sent and no new value of it."""
        self.looked: dict[str, float] = {}
        """When the last of those looks was, on the service's clock."""
        self.fit_took: dict[str, frozenset[Sub]] = {}
        """The pairs of each expiration that had a value when the last fit that was begun took
        its inputs. Not the pairs it was begun with: on a market that moves, the look that an
        ask wakes fits before the new pairs have a value, and until 2026-12-14 the expiration
        then counted as fitted and waited for the timer (the review of that day)."""
        self.settled: set[str] = set()
        """The expirations whose set has its values."""
        self.rested: set[str] = set()
        """The expirations whose set has had its values once since they were asked: their pairs
        are not marked as resting any more, so that the strikes a row or a core gets when the
        money moves are asked at once."""
        self.fit_whole: frozenset[str] = frozenset()
        """The expirations that were whole at the last fit that was begun."""
        self.short: dict[str, tuple[int, int]] = {}
        """Per expiration whose pairs the feed does not grant: how many it grants, of how
        many."""
        self.due = False
        """A set has got its values since the last fit: fit at the next look."""
        self.fitted_at: float | None = None
        """When the last fit began, or was skipped because no quote had changed, on the
        service's clock."""
        self.once: set[str] = set()
        """The expirations that were whole at a fit since they were asked with their wings.
        Such a one stays whole when the money moves and it gets other strikes: its smile is
        read on, from the strikes it has, and does not go away for the seconds its new quotes
        take."""
        self.session: datetime | None = None
        """The start of a new session of the stream whose confirmation of the set's quotes the
        underlying waits for (the module's header, "When it fits"); None when it waits for none."""
        self.session_from = 0.0
        """When that wait began, on the service's clock: it lasts one turn of the timer at most."""
        self.confirmed = -1
        """The set's quotes that the session had confirmed at the last look of the wait."""
        self.confirm_quiet = 0
        """Looks in a row, ``FILL_S`` apart, while the feed held every pair of the set, that
        brought no newly confirmed quote."""
        self.confirm_looked: float | None = None
        self.returning = False
        """The fit that is due was made due by a new session: it waits for its turn at the
        service's gate of the pool (PRF-05)."""
        self.fits = self.skipped = self.failures = 0
        self.problem: str | None = None
        self.final = False
        """The problem will not go away by trying again."""
        self.loop_s = 0.0

    def tell(self) -> None:
        news, self.news = self.news, asyncio.Event()
        news.set()
        for told in tuple(self.listeners.values()):
            try:
                told()
            except Exception:
                LOG.exception("surface: a listener of %s failed", self.symbol)

    def step(self, started: float) -> None:
        """Note how long a step on the event loop took."""
        self.loop_s = max(self.loop_s, time.perf_counter() - started)

    def helping(self) -> frozenset[str]:
        """The expirations asked only to help another."""
        found = {h for helpers in self.families.values() for h in helpers}
        return frozenset(found - self.want_smiles)

    def whole(self, key: str) -> bool:
        """Whether a smile may be fitted of this expiration and read: it is asked with its
        wings, they are chosen, its values are there, and the budget cuts none of its pairs."""
        choice = self.choices.get(key)
        return (
            choice is not None
            and not choice.row
            and choice.wing_reach > 0
            and (key in self.settled or key in self.once)
            and key not in self.short
        )


class Watch:
    """A view's hold on the surface of one underlying. Release it when the view closes."""

    def __init__(self, service: "SurfaceService", state: _Underlying, number: int) -> None:
        self._service, self._state, self._number = service, state, number
        self._released = False

    @property
    def underlying(self) -> str:
        return self._state.symbol

    @property
    def latest(self) -> SurfaceFit | None:
        """The latest fit; None before the first one."""
        return self._state.latest

    @property
    def problem(self) -> str | None:
        """Why there is no surface, or why the last fit failed; None when all is well."""
        return self._state.problem

    def ask(
        self,
        *,
        rows: Collection[str] = (),
        smiles: Collection[str] = (),
        resting: Collection[str] = (),
    ) -> None:
        """State what this watch needs, by the keys of the expirations: those whose row is
        shown, and those in use, of which a smile is read. It replaces what was stated before.
        ``resting`` names those of both that follow a control that moves: their pairs rest
        before they count (``s3t.subs.feed``), unless another watch asks for them plainly. A
        key that the underlying does not list, or of a root that is left out, asks nothing."""
        if self._released:
            return
        ask = _Ask(frozenset(rows), frozenset(smiles), frozenset(resting))
        self._service._asked(self._state, self._number, ask)

    def listen(self, told: Callable[[], None]) -> None:
        """Be told, by a call that must return at once, whenever a fit of the underlying ended
        or what may be read of it changed (a cut by the budget began or ended), in the same
        turn of the loop. Until the watch is released. A view that waited for its own next
        flush or timer instead showed a number 1.5 to 4.6 s after its fit (found 2026-12-05,
        WP-1.5R). One listener a watch: a second call replaces the first."""
        if not self._released:
            self._state.listeners[self._number] = told

    def why(self, key: str) -> str | None:
        """Why no smile of this expiration may be read from the latest fit; None when one may.
        A smile is read only of an expiration that is in use and whose set was whole when the
        fit took its quotes."""
        return self._service._why(self._state, key)

    async def next(self, after: int | None = None) -> SurfaceFit:
        """The first fit with a number above ``after``; without it, the first one from now on.
        Raises :class:`SurfaceUnavailable` when there will be none."""
        u = self._state
        if after is None:
            after = u.latest.number if u.latest is not None else 0
        while u.latest is None or u.latest.number <= after:
            self._alive()
            await u.news.wait()
        return u.latest

    async def fit(self) -> SurfaceFit:
        """A fit on the quotes as they are now, at once and whatever has changed. Raises
        :class:`SurfaceUnavailable` when it fails or cannot be made."""
        u = self._state
        self._alive()
        need = u.wanted = max(u.wanted, u.runs + 1)
        u.wake.set()
        while u.ended < need:
            await u.news.wait()
            self._alive()
        if u.latest is None or u.failed_run >= need:
            raise SurfaceUnavailable(u.problem or "the fit failed")
        return u.latest

    def _alive(self) -> None:
        u = self._state
        if self._released or u.closed:
            raise SurfaceUnavailable("the watch was released")
        if u.final:
            raise SurfaceUnavailable(u.problem or "there is no surface")

    def release(self) -> None:
        if not self._released:
            self._released = True
            self._service._release(self._state, self._number)


class SurfaceService:
    def __init__(
        self,
        config: SurfaceConfig,
        *,
        pool: Pool,
        feed: Feed,
        market: MarketState,
        instruments: Instruments,
        dividends: Dividends,
        calendar: ExchangeCalendar,
        curve: Callable[[datetime], RateCurve],
        sleep: Sleep = asyncio.sleep,
        clock: Callable[[], float] = time.monotonic,
        keep_s: float = 0.0,
        workers: int = 2,
    ) -> None:
        self._config, self._pool, self._feed, self._market = config, pool, feed, market
        self._returns = asyncio.Semaphore(max(1, workers - 1))
        """The fits that a new session made due pass here: at most ``[numerics] workers`` less
        one of them at a time, at least one, so that every watched underlying due at once leaves
        a worker to the other services (PRF-05; 2026-12-08)."""
        self._instruments, self._dividends, self._calendar = instruments, dividends, calendar
        self._curve, self._sleep, self._clock = curve, sleep, clock
        self._keep = timedelta(seconds=keep_s)
        """How long the chosen strikes of an expiration that went out of use, and the last fit
        of an underlying that was left, are kept: the feed's hold, on the time of the data."""
        self._kept: dict[str, tuple[_Underlying, datetime]] = {}
        # What of the configuration the fit itself reads: the bound on a smile's distance to
        # its quotes. Until 2026-11-28 nothing of [surface] reached the fit.
        self._settings = Settings(max_rmse_share=config.max_rmse_share)
        self._now = market.now
        self._watched: dict[str, _Underlying] = {}
        self._demand: Demand | None = None
        self._changes: Changes | None = None
        self._cuts: Reader | None = None
        """The feed's items, for the reductions of this consumer: no batch of events."""
        self._tasks: set[asyncio.Task[None]] = set()
        self._watches = 0
        self._closed = False

    def __repr__(self) -> str:
        return f"SurfaceService({len(self._watched)} watched)"

    # ------------------------------------------------------------------ for the views

    def watch(self, underlying: str) -> Watch:
        """Take a watch on an underlying. Returns at once. It asks the price of the underlying
        and nothing else until the watch says what it needs (:meth:`Watch.ask`)."""
        if self._closed:
            raise RuntimeError("the surface service is closed")
        u = self._watched.get(underlying)
        if u is None:
            u = self._watched[underlying] = self._back(underlying) or _Underlying(underlying)
            if self._demand is None:
                self._demand = self._feed.consumer(CONSUMER, Priority.VIEWS, hold=True)
                self._changes = self._market.changes(CONSUMER)
                self._start(self._take(self._changes), "surface-changes")
                self._cuts = self._feed.reader(CONSUMER, events=())
                self._start(self._woken(self._cuts), "surface-cuts")
            u.task = self._start(self._run(u), f"surface:{underlying}")
        u.watchers += 1
        self._watches += 1
        return Watch(self, u, self._watches)

    def status(self) -> SurfaceStatus:
        self._forget()
        return SurfaceStatus(
            refresh_s=self._config.refresh_s,
            watched=tuple(self._status_of(u) for u in self._watched.values()),
            kept=tuple(self._kept),
        )

    async def aclose(self) -> None:
        self._closed = True
        for u in list(self._watched.values()):
            u.watchers = 0
            self._drop(u)
        self._kept.clear()
        await asyncio.gather(*self._tasks, return_exceptions=True)

    # ------------------------------------------------------------------ watches

    def _start(self, work: Coroutine[Any, Any, None], name: str) -> asyncio.Task[None]:
        task = asyncio.create_task(work, name=name)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return task

    def _release(self, u: _Underlying, number: int) -> None:
        u.listeners.pop(number, None)
        u.watchers -= 1
        if u.watchers <= 0:
            u.asks.pop(number, None)
            self._drop(u)
        else:
            self._asked(u, number, None)

    def _asked(self, u: _Underlying, number: int, ask: _Ask | None) -> None:
        """A watch said what it needs, or went: the union of the watches, and the set follows
        at once, so that pairs the feed still holds are asked for before it lets them go."""
        before = u.asks.get(number, _NOTHING)
        if ask is None:
            u.asks.pop(number, None)
        else:
            u.asks[number] = ask
        if (ask or _NOTHING) == before:
            return
        asks = u.asks.values()
        u.want_rows = frozenset(k for a in asks for k in a.rows)
        u.want_smiles = frozenset(k for a in asks for k in a.smiles)
        # A key rests when every watch that asks for it says so.
        plain = {k for a in asks for k in (a.rows | a.smiles) - a.resting}
        u.rest = frozenset((u.want_rows | u.want_smiles) - plain)
        u.families = {k: h for k, h in u.families.items() if k in u.want_smiles}
        if u.closed or u.security is None or not u.exps:
            return  # the documents are not read yet: the set is chosen when they are
        started = time.perf_counter()
        surface = None if u.latest is None else u.latest.surface
        if self._select(u, self._now(), surface):
            self._news(u)
        u.wake.set()
        u.step(started)

    def _drop(self, u: _Underlying) -> None:
        """Nobody watches it any more: its demand and its task go at once. Its chosen strikes
        and its last fit are kept for the hold, when it has them."""
        if self._watched.get(u.symbol) is u:
            del self._watched[u.symbol]
        u.closed = True
        if u.task is not None:
            u.task.cancel()
            u.task = None
        u.tell()
        self._forget()
        kept = u.latest is not None and not u.final
        if kept and self._keep > _NO_TIME and not self._closed:
            self._kept[u.symbol] = (u, self._now())
        if self._watched:
            self._state_demand()
        else:
            if self._demand is not None:
                self._demand.close()
                self._demand = None
            if self._changes is not None:
                self._changes.close()  # its task ends with it
                self._changes = None
            if self._cuts is not None:
                self._cuts.close()  # as above
                self._cuts = None

    def _forget(self) -> None:
        """What was kept for longer than the hold goes. Looked at when something is asked of
        the service: there is no task for it."""
        now = self._now()
        for symbol in [s for s, (_, at) in self._kept.items() if now - at >= self._keep]:
            del self._kept[symbol]

    def _back(self, underlying: str) -> _Underlying | None:
        """An underlying that was left within the hold, as it was: its documents, the strikes
        that were chosen, which a watch that asks for the same expirations gets whole and at
        once, and its last fit. It looks and fits as one that is new."""
        self._forget()
        kept = self._kept.pop(underlying, None)
        if kept is None:
            return None
        u, at = kept
        u.closed, u.watchers = False, 0
        u.asks, u.listeners = {}, {}
        u.want_rows = u.want_smiles = u.rest = frozenset()
        u.families = {}
        u.kept.update({key: (choice, at) for key, choice in u.choices.items()})
        u.choices, u.rows = {}, None
        u.wanted = u.ended = u.runs
        u.filling, u.quiet, u.looked, u.present = True, {}, {}, {}
        u.fit_took = {}
        u.settled, u.short, u.due = set(), {}, False
        u.rested, u.fit_whole, u.once = set(), frozenset(), set()
        u.session, u.returning, u.taken = None, False, None
        u.changed = True  # what moved while nobody watched is not known
        u.wake = asyncio.Event()
        return u

    @property
    def old_after_s(self) -> float:
        """The age from which a fit counts as old for who reads a number from it: it should
        have been made again by then (``max_age_s``, and two turns of the timer for the look
        and the fit themselves). A number from an older one says so."""
        return self._config.max_age_s + 2 * self._config.refresh_s

    @property
    def max_rmse_share(self) -> float:
        """The bound above which a smile is marked as loose, as a share of its at-the-money IV,
        for who says so in words."""
        return self._settings.max_rmse_share

    def _status_of(self, u: _Underlying) -> WatchedStatus:
        fit, rows = u.latest, u.rows
        slices: dict[str, int] = {}
        for s in fit.surface.slices if fit is not None else ():
            slices[s.status] = slices.get(s.status, 0) + 1
        pairs = len(u.spot_subs)
        if rows is not None:
            pairs += len(rows.core) + len(rows.rows) + len(rows.wings)
        choices, helping = u.choices, u.helping()
        return WatchedStatus(
            underlying=u.symbol,
            watchers=u.watchers,
            problem=u.problem,
            filling=u.filling,
            expirations=0 if rows is None else len(rows.spans),
            left_out=u.left_out,
            pairs=pairs,
            fits=u.fits,
            skipped=u.skipped,
            failures=u.failures,
            last_fit_at=None if fit is None else fit.at,
            last_fit_s=None if fit is None else round(fit.fit_s, 4),
            values=None if fit is None else fit.values,
            not_live=None if fit is None else fit.not_live,
            slices=slices,
            loose=0 if fit is None else sum(s.loose for s in fit.surface.slices),
            at_limit=0 if fit is None else sum(s.at_limit for s in fit.surface.slices),
            loop_ms_max=round(u.loop_s * 1000, 2),
            rows=sum(c.row for c in choices.values()),
            smiles=sum(not c.row and k not in helping for k, c in choices.items()),
            helpers=sum(k in helping for k in choices),
            whole=sum(u.whole(k) for k in choices),
        )

    def _why(self, u: _Underlying, key: str) -> str | None:
        if key not in u.want_smiles and key not in u.helping():
            return f"{key} is not in use: the quotes of its smile are not asked"
        choice = u.choices.get(key)
        if choice is None or choice.row:
            if not any(x.key == key for x in u.exps):
                return f"no smile of {key}: it is not an open expiration of a standard root"
            return f"the quotes of the smile of {key} are still coming: its strikes are not chosen"
        asked = choice.pairs
        if key in u.short:
            granted, of = u.short[key]
            return (
                f"no smile of {key}: the subscription budget cuts its quotes "
                f"({granted} of {of} are granted)"
            )
        if not choice.wing_reach > 0:
            return (
                f"the quotes of the smile of {key} are still coming: its wings wait for its "
                "at-the-money IV"
            )
        if key not in u.settled and key not in u.once:
            have = u.present.get(key, 0)
            return f"the quotes of the smile of {key} are still coming ({have} of {asked})"
        fit = u.latest
        if fit is None or key not in fit.whole:
            return f"the smile of {key} is being fitted: its quotes have come"
        s = fit.surface.slice(key)
        if s is None or s.model is None:
            helpers = u.families.get(key, ())
            if not helpers:
                return f"no smile of {key}: too few of its quotes can be fitted"
            return (
                f"no smile of {key}: too few of its quotes can be fitted, and its "
                f"{len(helpers)} neighbours have given no shape yet"
            )
        return None

    # ------------------------------------------------------------------ what changed

    async def _take(self, changes: Changes) -> None:
        async for flush in changes:
            changed = flush.changed.get(_QUOTE, frozenset()) | flush.changed.get(
                _TRADE, frozenset()
            )
            for u in self._watched.values():
                if not u.changed and not changed.isdisjoint(u.symbols):
                    u.changed = True

    async def _woken(self, reader: Reader) -> None:
        """A reduction of this consumer began, changed or ended: every underlying looks at
        once, so that a cut is seen within the feed's gathering time and not at the next turn
        of a timer. All of them: the consumer is one, and the cores of one underlying stand
        before the wings of another. A new session of the stream: every underlying waits for
        the session to confirm the quotes of its set (2026-12-08; :meth:`_confirm`)."""
        async for item in reader:
            if isinstance(item, Reduction) and item.consumer == CONSUMER:
                for u in self._watched.values():
                    u.wake.set()
            elif isinstance(item, StreamState) and item.phase == "connected":
                now = self._clock()
                for u in self._watched.values():
                    u.session, u.session_from = item.at, now
                    u.confirmed, u.confirm_quiet, u.confirm_looked = -1, 0, None
                    u.wake.set()

    # ------------------------------------------------------------------ one underlying

    async def _run(self, u: _Underlying) -> None:
        while not await self._read(u):
            if u.final:
                u.tell()
                return
            await self._sleep(RETRY_S)
        while True:
            await self._wait(u, self._pause(u))
            try:
                await self._look(u)
            except Exception as e:
                # A fit that was asked for has failed with it, or the wait would not wait.
                u.runs = max(u.runs, u.wanted)
                u.ended = u.failed_run = u.runs
                self._failed(u, f"the surface service failed ({type(e).__name__})", unexpected=True)
            if u.final:
                return

    def _pause(self, u: _Underlying) -> float:
        """How long until the next look: short while something that is asked waits for its
        strikes or its values, so that a row or a number waits for its quotes and not for a
        timer. Between two turns of the timer: what is left of the turn, which began when the
        last fit began or the last turn was skipped. A look that something woke in between, a
        watch that changed what it needs, leaves the turn where it was (until 2026-12-15 the
        whole turn was waited for after every look: 47 s between two fits where 30 were due).
        A whole turn when nothing is left of it: the fit took longer than a turn, or a look
        failed before it counted one."""
        if u.session is not None and self._market.live_since is not None:
            return SOON_S  # a new session is to confirm the quotes of the set
        if not u.filling:
            turn = self._config.refresh_s
            if u.fitted_at is None:
                return turn
            left = turn - (self._clock() - u.fitted_at)
            return left if left > 0 else turn
        if u.due or (u.rows is None and (u.want_rows or u.want_smiles)):
            return SOON_S
        waiting = any(
            k not in u.short and (k not in u.settled or not (c.row or c.wing_reach > 0))
            for k, c in u.choices.items()
        )
        return SOON_S if waiting else FILL_S

    async def _wait(self, u: _Underlying, seconds: float) -> None:
        """Until the time is over, or the loop is woken: a fit on demand is asked for, or a
        watch has changed what it needs."""
        if u.wake.is_set():
            u.wake.clear()
            return
        if u.wanted > u.runs and self._can_fit(u):
            return
        timer = asyncio.ensure_future(self._sleep(seconds))
        woken = asyncio.ensure_future(u.wake.wait())
        try:
            await asyncio.wait({timer, woken}, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for task in (timer, woken):
                task.cancel()
            await asyncio.gather(timer, woken, return_exceptions=True)
        u.wake.clear()

    @staticmethod
    def _can_fit(u: _Underlying) -> bool:
        """Whether a fit has something to work on: the set is chosen and a value of it is
        there, or none came while it filled."""
        return u.rows is not None and (any(u.present.values()) or not u.filling)

    def _failed(self, u: _Underlying, problem: str, *, unexpected: bool = False) -> None:
        u.failures += 1
        u.problem = problem
        if u.failures % LOG_EVERY == 1:
            log = LOG.exception if unexpected else LOG.warning
            log("surface: %s: %s (%d failures so far)", u.symbol, problem, u.failures)
        u.tell()

    async def _read(self, u: _Underlying) -> bool:
        """Read the documents of an underlying for the day of the data. False when that failed;
        ``u.final`` says whether another try can help."""
        try:
            security = await self._instruments.security(u.symbol)
            chain = await self._instruments.chain(u.symbol)
            payer = security.kind != "index"
            source = await self._dividends.of(u.symbol) if payer else None
        except (NotFound, ForbiddenCall):
            u.problem, u.final = "the broker knows no stock, ETF or index of this symbol", True
            return False
        except (BrokerUnavailable, RateLimited):
            u.problem = "the broker could not be asked; it is tried again"
            return False
        except BrokerError as e:
            LOG.warning("surface: the documents of %s could not be read: %s", u.symbol, e)
            u.problem, u.final = "the broker's answer is an error; the log has it", True
            return False
        started = time.perf_counter()
        at = self._now()
        today = at.astimezone(_NY).date()
        calendar = self._calendar
        exps: list[_Exp] = []
        left_out = 0
        for e in chain.expirations:
            settles = settles_at(e, calendar) if e.family == "equity" else None
            if settles is not None and settles <= at:
                continue  # it is over
            if settles is None or not e.standard or not e.strikes:
                # An adjusted contract delivers something else than the underlying, so parity
                # on the underlying's price does not hold for it.
                left_out += 1
                continue
            schedule = () if source is None else tuple(source.schedule(today, e.expiration_date))
            near = any(
                1 <= len(calendar.trading_days(today + _DAY, d.ex_date)) <= parity.EXDIV_DAYS
                for d in schedule
                if d.ex_date - today <= _EXDIV_WINDOW
            )
            key = f"{e.root}:{e.expiration_date.isoformat()}"
            exps.append(
                _Exp(key, e, settles, np.array(e.strikes, dtype=np.float64), schedule, near)
            )
        exps.sort(key=lambda x: x.settles)
        u.security, u.day, u.exps, u.left_out = security, today, tuple(exps), left_out
        u.chain = chain
        listed = {x.key for x in exps}
        u.choices = {key: choice for key, choice in u.choices.items() if key in listed}
        u.reread = u.rows is not None
        stream = security.stream_symbol
        u.spot_subs = (Sub(stream, _QUOTE), Sub(stream, _TRADE))
        u.symbols = frozenset({stream}) | (u.rows.symbols if u.rows is not None else frozenset())
        u.step(started)
        if not exps:
            u.problem, u.final = "no open expiration is listed", True
            return False
        u.problem = None
        started = time.perf_counter()
        surface = None if u.latest is None else u.latest.surface
        if not self._select(u, at, surface):
            self._state_demand()  # the price of the underlying, at the least
        u.step(started)
        return True

    async def _relisted(self, u: _Underlying) -> bool:
        """Whether the chain was read again for its age and says something new (2026-11-28,
        WP-1.3R). The registry gives the record it held when nothing changed, and when the read
        failed."""
        if u.chain is None or self._instruments.current(u.symbol, u.chain):
            return False
        try:
            return await self._instruments.chain(u.symbol) is not u.chain
        except BrokerError:
            return False  # the one held stays; the next turn asks again

    async def _look(self, u: _Underlying) -> None:
        """One turn of the timer: choose the set while it is not there, and fit when something
        changed or a fit is asked for."""
        if self._now().astimezone(_NY).date() != u.day or await self._relisted(u):
            # The documents of the day before stay when it fails for now.
            if not await self._read(u) and u.final:
                u.tell()
                return
        at = self._now()
        surface = None if u.latest is None else u.latest.surface
        if self._select(u, at, surface):
            self._news(u)
        if u.rows is None:
            return
        started = time.perf_counter()
        self._judge(u)  # with no wait between it and the taking of the quotes
        if u.session is not None:
            self._confirm(u)
        u.step(started)
        if not self._can_fit(u):
            return
        if any(k not in u.fit_whole and u.whole(k) for k in u.choices):
            u.due = True  # a smile has become whole since the last fit: it is fitted at once
        now = self._clock()
        since = math.inf if u.fitted_at is None else now - u.fitted_at
        if u.wanted > u.runs or u.due:
            pass  # asked for, or a set has got its values: at once
        elif since < (FILL_S if u.filling else self._config.refresh_s) - SOON_S / 2:
            return  # a short look between two turns
        elif not self._changed(u) and not self._aged(u, at):
            u.skipped += 1
            u.fitted_at = now
            return
        await self._fit(u, at)

    def _receipts(self, u: _Underlying) -> tuple[datetime | None, ...]:
        rows = u.rows
        assert rows is not None and u.security is not None
        stream = u.security.stream_symbol
        return (
            *self._market.received(_QUOTE, rows.calls + rows.puts),
            *self._market.received(_QUOTE, [stream]),
            *self._market.received(_TRADE, [stream]),
        )

    def _changed(self, u: _Underlying) -> bool:
        """Whether a quote of the set changed since the last fit took its inputs: a flush said
        so, and a receipt is not the one the fit took (:attr:`_Underlying.taken`)."""
        if u.changed and u.taken is not None and self._receipts(u) == u.taken:
            u.changed = False
        return u.changed

    def _aged(self, u: _Underlying, at: datetime) -> bool:
        """Whether the latest fit is so old that the same quotes are fitted again: the time to
        the settlement has moved since (the module's header, "When it fits")."""
        fit = u.latest
        return fit is not None and (at - fit.at).total_seconds() >= self._config.max_age_s

    def _news(self, u: _Underlying) -> None:
        """Pairs were added: the set fills again. The expirations that got them count their
        quiet looks anew (:meth:`_select`)."""
        u.filling = True

    def _judge(self, u: _Underlying) -> None:
        """Which expirations have their values, which the budget cuts, and whether the set
        still fills: at every look, from the service's own pairs alone (the module's header).

        An expiration has its values when every pair of its set has one, and also when the feed
        has sent all of its pairs and ``FILL_LOOKS`` looks, ``FILL_S`` apart, brought nothing
        new of it: a contract without a market sends nothing. It keeps them from then on,
        whatever the connection does; it loses them when it gets strikes (:meth:`_select`) and
        when the budget cuts a pair of it."""
        rows, demand = u.rows, self._demand
        if rows is None or demand is None:
            return
        received = self._market.received(_QUOTE, rows.calls + rows.puts)
        n = len(rows.calls)
        present: dict[str, int] = {}
        for x, a, b in rows.spans:
            present[x.key] = sum(r is not None for r in received[a:b]) + sum(
                r is not None for r in received[n + a : n + b]
            )
        own = demand.own()
        cut, waiting = own.cut, own.unsent | own.resting if own is not NOTHING else own.unsent
        now = self._clock()
        short: dict[str, tuple[int, int]] = {}
        for key, subs in rows.by_key.items():
            asked = len(subs)
            lost = sum(sub in cut for sub in subs) if cut else 0
            if lost:
                # Not whole, and not on the strength of what it was: its cut pairs have no
                # value any more, and when the cut ends it waits for them as a new one does.
                short[key] = (asked - lost, asked)
                u.settled.discard(key)
                u.once.discard(key)
                u.quiet.pop(key, None)
                u.looked.pop(key, None)
                continue
            if key in u.settled:
                continue
            have = present.get(key, 0)
            sending = bool(waiting) and any(sub in waiting for sub in subs)
            if sending or have > u.present.get(key, 0):
                u.quiet[key], u.looked[key] = 0, now
            else:
                looked = u.looked.get(key)
                if looked is None or now - looked >= FILL_S - SOON_S / 2:
                    u.quiet[key], u.looked[key] = u.quiet.get(key, 0) + 1, now
            if have >= asked or u.quiet.get(key, 0) >= FILL_LOOKS:
                u.settled.add(key)
                u.quiet.pop(key, None)
                u.looked.pop(key, None)
                # A set that has got its values is fitted at once: a core or a row, whose fit
                # gives the forward and the at-the-money IV that the wings wait for. A smile
                # that became whole is seen by the look. Not a set that only got back values
                # that the last fit took (a row that a date control passed).
                if have >= asked and not u.fit_took.get(key, frozenset()).issuperset(subs):
                    u.due = True
        told = set(short) != set(u.short)
        if short:
            u.fit_whole = u.fit_whole.difference(short)
        u.present, u.short = present, short
        u.rested |= u.settled
        u.filling = bool(short) or any(k not in u.settled for k in present)
        if told:
            u.tell()  # what may be read has changed: a reader of ``why`` learns it now

    def _confirm(self, u: _Underlying) -> None:
        """After a new session of the stream: whether it has confirmed the quotes of the set, so
        that the fit is due at once (decided 2026-12-08; the module's header, "When it fits").

        Confirmed means two things: the feed holds every pair of the set (``Demand.own``), and
        every value of the set was received in the session. The first alone is not enough: the
        feed counts a pair as held when it was sent, before its value comes, and a fit then
        would still take the values of the session before. A contract without a market sends
        nothing again, so the fit is also due when the feed holds every pair, the session has
        confirmed some of them, and ``FILL_LOOKS`` looks, ``FILL_S`` apart, brought no newly
        confirmed value. A session that has confirmed nothing is a stalled one, and a fit of the
        values before it would make no number live. The wait lasts one turn of the timer at
        most: after it the timer's rule stands, as before."""
        rows, demand, fit, session = u.rows, self._demand, u.latest, u.session
        since = self._market.live_since
        if session is None:
            return
        if rows is None or demand is None or fit is None:
            u.session = None  # nothing was fitted yet: the fill fits it
            return
        if since is None or since < session:
            return  # no session (a drop that is held), or the market has not taken it yet
        now = self._clock()
        if (fit.at >= since and fit.not_live == 0) or now - u.session_from >= (
            self._config.refresh_s
        ):
            u.session = None  # a fit of the session took them all, or the timer's turn came
            return
        received = self._market.received(_QUOTE, rows.calls + rows.puts)
        old = sum(r is not None and r < since for r in received)
        confirmed = sum(r is not None and r >= since for r in received)
        own = demand.own()
        waiting = frozenset() if own is NOTHING else own.unsent | own.resting
        mine = (sub for subs in rows.by_key.values() for sub in subs)
        held = not waiting or waiting.isdisjoint(mine)
        if held and old == 0:
            self._due_at_return(u)
            return
        if confirmed > u.confirmed:
            u.confirmed, u.confirm_quiet, u.confirm_looked = confirmed, 0, now
        elif (
            held
            and confirmed > 0
            and (u.confirm_looked is None or now - u.confirm_looked >= FILL_S - SOON_S / 2)
        ):
            u.confirm_quiet, u.confirm_looked = u.confirm_quiet + 1, now
            if u.confirm_quiet >= FILL_LOOKS:
                self._due_at_return(u)

    @staticmethod
    def _due_at_return(u: _Underlying) -> None:
        u.due, u.returning, u.session = True, True, None

    async def _fit(self, u: _Underlying, at: datetime) -> None:
        """A fit that a new session made due waits for its turn at the gate (PRF-05), and then
        takes the quotes as they are."""
        if not u.returning:
            await self._fitting(u, at)
            return
        u.returning = False
        async with self._returns:
            await self._fitting(u, self._now())

    async def _fitting(self, u: _Underlying, at: datetime) -> None:
        started = time.perf_counter()
        u.changed, u.due = False, False
        u.fitted_at = self._clock()
        u.runs += 1
        number = u.runs
        inputs, expiries, spot, values, not_live_of = self._gather(u, at)
        u.taken = self._receipts(u)
        whole = u.fit_whole = frozenset(k for k in u.choices if u.whole(k))
        u.once |= whole
        rows = u.rows
        assert rows is not None
        # The receipts are those of the calls, then of the puts, then of the underlying.
        valued = {
            symbol
            for symbol, received in zip(rows.calls + rows.puts, u.taken, strict=False)
            if symbol and received is not None
        }
        u.fit_took = {
            key: frozenset(sub for sub in subs if sub.symbol in valued)
            for key, subs in rows.by_key.items()
        }
        families = {
            key: tuple(h for h in helpers if h in whole)
            for key, helpers in u.families.items()
            if key in whole
        }
        gather_s = time.perf_counter() - started
        u.step(started)
        if not inputs:
            u.ended, u.failed_run = number, number
            self._failed(u, "no open expiration is left")
            return
        handed = time.perf_counter()
        try:
            fitted = await self._pool.run(
                surface_task.fit, inputs, u.warm, self._settings, families
            )
        except Exception as e:
            u.ended, u.failed_run = number, number
            self._failed(u, f"the fit failed ({type(e).__name__})", unexpected=True)
            return
        took = time.perf_counter() - handed
        started = time.perf_counter()
        self._help(u, fitted.surface, whole)
        added = self._select(u, self._now(), fitted.surface)
        u.latest = SurfaceFit(
            underlying=u.symbol,
            number=number,
            at=at,
            surface=fitted.surface,
            expirations=expiries,
            whole=whole,
            spot=spot,
            values=values,
            not_live=sum(not_live_of.values()),
            not_live_of=not_live_of,
            fit_s=fitted.wall_s,
            cpu_s=fitted.cpu_s,
            took_s=took,
            gather_s=gather_s,
            select_s=time.perf_counter() - started,
        )
        u.warm = fitted.surface.warm()
        u.fits += 1
        u.ended = number
        u.problem = None
        if added:
            self._news(u)
        elif any(k not in whole and u.whole(k) for k in u.choices):
            # Its wings were chosen and brought no strike: it is whole, and fitted as such.
            self._news(u)
            u.due = True
        u.step(started)
        u.tell()

    def _help(self, u: _Underlying, surface: Surface, whole: frozenset[str]) -> None:
        """The helpers of the smiles in use that are whole and have no own fit: the nearest
        listed neighbours in time, ``HELPERS_STEP`` more whenever those asked so far are whole
        and fewer than ``HELPERS_FIT`` of them have an own fit, ``most_helpers`` at most. They
        stay while the expiration is in use: a fit that fails now and then would otherwise ask
        and release them in turns."""
        slices = {s.key: s for s in surface.slices}
        listed = {x.key: x for x in u.exps}
        most = self._config.most_helpers
        for key in u.want_smiles:
            x, own = listed.get(key), slices.get(key)
            if x is None or key not in whole or own is None or own.status == OK:
                continue
            helpers = u.families.get(key, ())
            fitted = sum(h in whole and h in slices and slices[h].status == OK for h in helpers)
            if fitted >= HELPERS_FIT or len(helpers) >= most:
                continue
            if any(h in listed and h not in whole for h in helpers):
                continue  # those asked so far are still coming
            centre = x.settles
            near = sorted(
                (y for y in u.exps if y.key != key),
                key=lambda y: (abs((y.settles - centre).total_seconds()), y.settles),
            )
            u.families[key] = tuple(y.key for y in near[: min(len(helpers) + HELPERS_STEP, most)])

    # ------------------------------------------------------------------ the inputs of a fit

    def _spot(self, u: _Underlying) -> float:
        assert u.security is not None
        return spot_of(self._market, u.security)[0]

    def _carry(
        self, x: _Exp, spot: float, at: datetime, today: date, curve: RateCurve
    ) -> tuple[float, float, float, float]:
        """Time to the settlement, the discount factor, the PV of the dividends before it and
        the model forward (NaN without a spot)."""
        tau = tau_cal(at, x.settles)
        rate = float(curve.rate(tau))
        pv = pv_dividends(x.dividends, today, rate) if x.dividends else 0.0
        model = float(model_forward(spot, rate, tau, pv)) if math.isfinite(spot) else math.nan
        return tau, float(curve.discount(tau)), pv, model

    def _gather(
        self, u: _Underlying, at: datetime
    ) -> tuple[list[SliceInput], dict[str, Expiry], float, int, dict[str, int]]:
        """The quotes of the set as the inputs of a fit, with the count of the option quotes
        among them and, per expiration that has one, of those that are not live."""
        rows, market = u.rows, self._market
        assert rows is not None
        nan = math.nan
        column = market.column
        call_bid = np.array(column(_QUOTE, "bid", rows.calls), dtype=np.float64)
        call_ask = np.array(column(_QUOTE, "ask", rows.calls), dtype=np.float64)
        put_bid = np.array(column(_QUOTE, "bid", rows.puts), dtype=np.float64)
        put_ask = np.array(column(_QUOTE, "ask", rows.puts), dtype=np.float64)
        received = market.received(_QUOTE, rows.calls + rows.puts)
        since = market.live_since
        values = sum(r is not None for r in received)
        n = len(rows.calls)
        not_live: dict[str, int] = {}
        for x, a, b in rows.spans:
            old = sum(
                r is not None and (since is None or r < since)
                for r in (*received[a:b], *received[n + a : n + b])
            )
            if old:
                not_live[x.key] = old
        spot = self._spot(u)
        curve = self._curve(at)
        today = at.astimezone(_NY).date()
        inputs: list[SliceInput] = []
        expiries: dict[str, Expiry] = {}
        for x, a, b in rows.spans:
            if x.settles <= at:
                continue
            tau, df, pv, model = self._carry(x, spot, at, today, curve)
            inputs.append(
                SliceInput(
                    key=x.key,
                    tau=tau,
                    df=df,
                    strike=rows.strike[a:b],
                    call_bid=call_bid[a:b],
                    call_ask=call_ask[a:b],
                    put_bid=put_bid[a:b],
                    put_ask=put_ask[a:b],
                    spot=spot if math.isfinite(spot) else nan,
                    model=model,
                    pv_div=pv,
                    exdiv_near=x.exdiv_near,
                )
            )
            e = x.expiration
            expiries[x.key] = Expiry(x.key, e.root, e.expiration_date, x.settles)
        return inputs, expiries, spot, values, not_live

    # ------------------------------------------------------------------ the set of pairs

    def _select(self, u: _Underlying, at: datetime, surface: Surface | None) -> bool:
        """Choose the strikes of the expirations that are asked from what is known now, and
        state the demand when the set changed. Whether pairs were added."""
        started = time.perf_counter()
        config = self._config
        spot = self._spot(u)
        curve = self._curve(at)
        today = at.astimezone(_NY).date()
        slices = {} if surface is None else {s.key: s for s in surface.slices}
        smiles = u.want_smiles | u.helping()
        for key in [k for k, (_, since) in u.kept.items() if at - since >= self._keep]:
            del u.kept[key]
        choices: dict[str, Choice] = {}
        for x in u.exps:
            key = x.key
            smile = key in smiles
            if x.settles <= at or not (smile or key in u.want_rows):
                continue
            before = u.choices.get(key)
            if before is None and key in u.kept:
                before = u.kept[key][0]
            tau, _, _, model = self._carry(x, spot, at, today, curve)
            fitted = slices.get(key)
            money = fitted.forward if fitted is not None else math.nan
            if not (math.isfinite(money) and money > 0):
                money = model
            if not (math.isfinite(money) and money > 0):
                if before is not None and before.row != smile:
                    choices[key] = before
                continue
            if not smile:
                choices[key] = choose_row(x.strikes, money)
                continue
            # The reach of the wings from the expiration's own at-the-money IV, and from no
            # other's: a neighbour's would make the strikes, and so the smile, depend on which
            # other expirations happen to be asked (2026-12-03, WP-1.4D).
            vol = fitted.atm_iv if fitted is not None else math.nan
            reach = None
            if math.isfinite(vol) and vol > 0:
                reach = config.wing_deviations * vol * math.sqrt(tau)
            choices[key] = choose(
                x.strikes,
                money,
                reach,
                core=config.core_strikes,
                wing=config.wing_strikes,
                put=config.put_deviations / config.wing_deviations,
                before=None if before is None or before.row else before,
            )
        if choices == u.choices and u.rows is not None and not u.reread:
            u.step(started)
            return False
        for key, choice in u.choices.items():
            if key not in choices:
                u.kept[key] = (choice, at)
        for key in choices:
            u.kept.pop(key, None)
        for key, choice in choices.items():
            was = u.choices.get(key)
            if was is not None and was.row and not choice.row:
                # A row that turns into a smile rests again, where its watch marks it: its
                # row had its values, and until 2026-12-05 that counted for the 40 pairs of
                # its smile too, so a date control asked for every smile it passed (271
                # changes for 16 positions, with the list's rows in view). The row's own
                # pairs cost nothing: the feed grants a marked pair that it holds at once.
                u.rested.discard(key)
        u.choices, u.reread = choices, False
        rows = _rows([x for x in u.exps if x.key in choices], choices) if choices else None
        old = u.rows.symbols if u.rows is not None else frozenset()
        new = rows.symbols if rows is not None else frozenset()
        assert u.security is not None
        u.rows, u.symbols = rows, new | {u.security.stream_symbol}
        u.settled &= set(choices)
        u.rested &= set(choices)
        u.once = {k for k in u.once if k in choices and not choices[k].row}
        u.present = {k: v for k, v in u.present.items() if k in choices}
        u.short = {k: v for k, v in u.short.items() if k in choices}
        u.quiet = {k: v for k, v in u.quiet.items() if k in choices}
        u.looked = {k: v for k, v in u.looked.items() if k in choices}
        u.fit_took = {k: v for k, v in u.fit_took.items() if k in choices}
        if rows is not None:
            # An expiration that got strikes waits for their values again, and counts its
            # quiet looks from nothing.
            for key, subs in rows.by_key.items():
                if any(sub.symbol not in old for sub in subs):
                    u.settled.discard(key)
                    u.quiet.pop(key, None)
                    u.looked.pop(key, None)
        self._state_demand()
        u.step(started)
        return bool(new - old)

    def _state_demand(self) -> None:
        """The demand of all watched underlyings: spots, then the cores of the smiles, then
        the rows, then the wings. The pairs of an expiration that follows a control that moves
        are marked as resting until its values have come once: the strikes it gets later, when
        the money has moved, are asked at once."""
        if self._demand is None:
            return
        watched = list(self._watched.values())
        subs = [sub for u in watched for sub in u.spot_subs]
        subs += [sub for u in watched if u.rows is not None for sub in u.rows.core]
        subs += [sub for u in watched if u.rows is not None for sub in u.rows.rows]
        subs += [sub for u in watched if u.rows is not None for sub in u.rows.wings]
        resting = [
            sub
            for u in watched
            if u.rows is not None
            for key in u.rest
            if key not in u.rested
            for sub in u.rows.by_key.get(key, ())
        ]
        self._demand.set(subs, resting)


def _rows(exps: Sequence[_Exp], choices: Mapping[str, Choice]) -> _Rows:
    spans: list[tuple[_Exp, int, int]] = []
    strike: list[float] = []
    calls: list[str] = []
    puts: list[str] = []
    core: list[Sub] = []
    rows: list[Sub] = []
    wings: list[Sub] = []
    by_key: dict[str, tuple[Sub, ...]] = {}
    for x in exps:
        choice, e = choices[x.key], x.expiration
        lo, hi = choice.core
        first = len(strike)
        for i in sorted(choice.puts):
            strike.append(e.strikes[i])
            calls.append("")
            puts.append(e.put_streams[i] or "")
        for i in range(lo, hi):
            strike.append(e.strikes[i])
            calls.append(e.call_streams[i] or "")
            puts.append(e.put_streams[i] or "")
        for i in choice.calls:
            strike.append(e.strikes[i])
            calls.append(e.call_streams[i] or "")
            puts.append("")
        spans.append((x, first, len(strike)))
        # From the money outwards, so that a cut takes the far strikes.
        nearest = choice.centre if choice.row else choice.centre - 0.5
        middle = sorted(range(lo, hi), key=lambda i: abs(i - nearest))
        inner = [Sub(s, _QUOTE) for s in e.streams(tuple(middle))]
        outwards = [
            stream
            for pair in zip_longest_pairs(
                [e.put_streams[i] for i in choice.puts], [e.call_streams[i] for i in choice.calls]
            )
            for stream in pair
            if stream
        ]
        outer = [Sub(s, _QUOTE) for s in outwards]
        (rows if choice.row else core).extend(inner)
        wings += outer
        by_key[x.key] = (*inner, *outer)
    symbols = frozenset(s for s in calls if s) | frozenset(s for s in puts if s)
    return _Rows(
        tuple(spans),
        np.array(strike, dtype=np.float64),
        tuple(calls),
        tuple(puts),
        tuple(core),
        tuple(rows),
        tuple(wings),
        symbols,
        by_key,
    )


def zip_longest_pairs(
    a: Sequence[str | None], b: Sequence[str | None]
) -> list[tuple[str | None, str | None]]:
    """The two sequences side by side, the longer one going on alone."""
    n = max(len(a), len(b))
    return [(a[i] if i < len(a) else None, b[i] if i < len(b) else None) for i in range(n)]
