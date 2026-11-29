"""Replica of Tastytrade's POP, P50 and CVaR: the platform mode (PRC-12; WP-1.4, part 1).

Source: `tt` tt_replica.py, version 0.1 of 2026-11-28 (PRC-03). ``tt`` is not a git repository,
so the origin is named by the version and by the SHA-256 of the source file (``SOURCE_SHA256``).
The rules are the ones the owner found from captures of the platform (``tt/FINDINGS.md``). They
are brought over as they are, function for function: nothing is derived again, improved or tuned
here. A new version of the replica is ported again, and the tests say when it is due
(``tests/pricing/test_tastytrade_replica.py``).

What differs from the source, and why:

- the time zone of the platform's clock is an argument (``zone``), because this library imports
  no zone database (PRC-01). The caller gives New York;
- the profit that counts for POP, the profit target and the tail are keyword arguments beside
  the rate, with the version's values as defaults, so that what may move is a setting and not
  code (the plan, section 8). The source has them as constants of the module;
- no ``from __future__`` import, and types where the source has none.

It models one broker's platform and says so in its name (GEN-09). Its inputs are not that
broker's: they come through the broker interface under neutral names, and any broker that
states them can feed it. It is used by nothing else (PRC-12), and it takes none of the
application's own figures: not its IV, not its surface, not its forward, not its rate curve and
not its settlement instant. The two models are meant to differ.

Inputs:
    spot        bid/ask mid of the underlying (not the last trade)
    expiry_iv   the broker's IV of the ticket's expiration (``ExpirationIV.iv``)
    iv_index    the broker's IV index of the underlying (``MarketMetrics.iv_index``)
    Leg.iv      the broker's IV of the contract (``Greeks.iv``)
    limit       the ticket's limit price per share: positive for a credit, negative for a debit
    now         the wall clock, with its zone

Known limits (``tt/FINDINGS.md``): CVaR values below about 300 dollars are not reliable, unless
they are the maximum loss; values read at a weekend are simulated differently by the platform;
dividends and horizons beyond a year are not checked; the platform shows no P50 or CVaR for
index options and same-day tickets. Its fit to the captures of 11 to 28 November 2026, by the
replica's own test: POP 132 of 139 within rounding; P50 rms 2.0 points, 112 of 126 within 3;
CVaR rms 13 %, 77 of 89 within 20 %, 19 of 19 at the maximum loss exact.
"""

import datetime as dt
import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from scipy.special import ndtr

MODEL = "tastytrade_replica"
"""The name of the model on every result (GEN-06)."""
VERSION = "0.1"
SOURCE_SHA256 = "37324185dba753225a5706dd62056e1aa4b5ea1a35da20346a070cbdf4dc7e48"
"""Of ``tt/tt_replica.py`` as it was ported."""

ERROR_POP = "POP 132 of 139 within rounding"
ERROR_P50 = "P50 rms 2.0 points, 112 of 126 within 3"
ERROR_CVAR = "CVaR rms 13 %, 77 of 89 within 20 %, 19 of 19 at the maximum loss exact"
"""The fit of this version to what the platform showed, in the captures of 11 to 28 November
2026 and with the IV of the expiration read from the screen (``tt/FINDINGS.md``; measured again
with the port, ``docs/measurements.md``). It is shown as the replica's error (GEN-06)."""
UNRELIABLE_CVAR = 300.0
"""Dollars. Below about this, a CVaR that is not the maximum loss is not reproduced."""
UNCHECKED_DAYS = 365
"""Horizons beyond a year are not checked."""

RATE = 0.0293  # drift and discount rate, measured 11-27 Nov 2026
PROFIT_MIN = 0.01  # POP counts a profit of at least one cent per share
TARGET = 0.5  # paths are closed at a gain of 50% of the reference price
TAIL = 0.05  # CVaR: mean of the worst 5% of path results


@dataclass(frozen=True)
class Leg:
    quantity: float  # per one ticket: -1 short, +1 long, -2 for the body of a butterfly
    strike: float
    option_type: str  # "P" or "C"
    iv: float | None = None  # the contract's own IV as a decimal; needed for P50 and CVaR only


@dataclass
class Simulation:
    p50: float | None  # percent; None where the platform shows no value (same-day tickets)
    cvar: float | None  # dollars for the whole order; negative = loss
    reference: float | None  # model price at the IV index per share: credit > 0, debit < 0
    histogram: dict[int, float] = field(default_factory=dict[int, float])
    """Day label -> closes per 1,000 paths."""
    paths: int = 0


# ---- pieces ----------------------------------------------------------------------------------


def _close(day: dt.date, zone: dt.tzinfo) -> dt.datetime:
    """16:00 New York time. The platform uses it as the expiry time even on a half day."""
    return dt.datetime(day.year, day.month, day.day, 16, 0, tzinfo=zone)


def _aware(now: dt.datetime) -> dt.datetime:
    if now.tzinfo is None:
        raise ValueError("'now' must be timezone-aware")
    return now


def _payoff(leg: Leg, s: Any) -> Any:
    if leg.option_type == "P":
        return np.maximum(leg.strike - s, 0.0)
    return np.maximum(s - leg.strike, 0.0)


def _bs(s: Any, k: float, t: float, sigma: float, option_type: str, rate: float) -> Any:
    """Black-Scholes value without dividends; s may be an array."""
    t = max(t, 1e-9)
    d1 = (np.log(s / k) + (rate + sigma * sigma / 2) * t) / (sigma * math.sqrt(t))
    d2 = d1 - sigma * math.sqrt(t)
    put = k * math.exp(-rate * t) * ndtr(-d2) - s * ndtr(-d1)
    return put if option_type == "P" else put + s - k * math.exp(-rate * t)


def _cost_to_close(legs: Sequence[Leg], value: Callable[[Leg], Any]) -> Any:
    """What it costs to close the ticket: positive for a net short position, negative for a
    long one."""
    return -sum(leg.quantity * value(leg) for leg in legs)


def _check(legs: Sequence[Leg]) -> None:
    if not legs:
        raise ValueError("no legs")
    for leg in legs:
        if leg.option_type not in ("P", "C"):
            raise ValueError(f"option_type must be 'P' or 'C', got {leg.option_type!r}")


# ---- POP -------------------------------------------------------------------------------------


def pop(
    legs: Sequence[Leg],
    limit: float,
    spot: float,
    expiry_iv: float,
    now: dt.datetime,
    expiry: dt.date,
    *,
    zone: dt.tzinfo,
    rate: float = RATE,
    profit_min: float = PROFIT_MIN,
) -> float:
    """Probability (percent) that the ticket's profit at expiry is at least 0.01 per share.

    Lognormal price at expiry with the flat expiry IV, mean growth `rate`, wall-clock time
    (calendar days / 365, to the minute) up to 16:00 New York time on the expiry day.
    The platform shows the value rounded to a whole percent, and "> 99.5%" above 99.5.
    """
    _check(legs)
    t = (_close(expiry, zone) - _aware(now)).total_seconds() / 86400 / 365
    if t <= 0:
        raise ValueError("the expiry is not after 'now'")
    sd = expiry_iv * math.sqrt(t)
    mu = math.log(spot) + (rate - expiry_iv * expiry_iv / 2) * t

    def cdf(x: float) -> float:
        if x <= 0:
            return 0.0
        if math.isinf(x):
            return 1.0
        return 0.5 * (1 + math.erf((math.log(x) - mu) / sd / math.sqrt(2)))

    def profit(x: float) -> float:
        return limit + sum(leg.quantity * float(_payoff(leg, x)) for leg in legs)

    need = profit_min - 1e-9
    ks = sorted({leg.strike for leg in legs})
    edges = [0.0, *ks, math.inf]
    total = 0.0
    for a, b in zip(edges[:-1], edges[1:], strict=True):  # the profit is linear between strikes
        fa = profit(a)
        slope = (profit(a + 1.0) - fa) if math.isinf(b) else (profit(b) - fa) / (b - a)
        if abs(slope) < 1e-12:
            lo, hi = (a, b) if fa >= need else (a, a)
        else:
            x0 = a + (need - fa) / slope  # where the profit crosses the threshold
            lo, hi = (max(a, x0), b) if slope > 0 else (a, min(b, x0))
        if hi > lo:
            total += cdf(hi) - cdf(lo)
    return 100.0 * total


# ---- the simulation behind P50 and CVaR ------------------------------------------------------


def simulate(
    legs: Sequence[Leg],
    limit: float,
    spot: float,
    iv_index: float,
    now: dt.datetime,
    expiry: dt.date,
    *,
    zone: dt.tzinfo,
    quantity: int = 1,
    rate: float = RATE,
    paths: int = 100_000,
    seed: int = 0,
    cvar_start: float | None = None,
    multiplier: float = 100,
    target: float = TARGET,
    tail: float = TAIL,
) -> Simulation:
    """Daily simulation that gives P50, the days-to-50% histogram and CVaR.

    Stock: lognormal walk at `iv_index`, drift `rate`, calendar time, evaluated at the close of
    each weekday after today (holidays count as weekdays).
    Leg value on a path: Black-Scholes at the leg's own IV with the remaining whole calendar
    days.
    Reference: the ticket's Black-Scholes value at `iv_index` now (not the mid, not the limit).
    A path is closed on the first day its gain against the reference reaches 50% of it; on the
    expiry day a credit ticket counts only if it finishes with a cost above zero.
    P50 = share of paths closed. CVaR = mean of the worst 5% of (start price - cost at the
    exit).

    `cvar_start` is the price per share the CVaR result is measured from (signed like `limit`).
    It defaults to the limit. Whether the platform uses the limit or the mid is open (it ignores
    the limit at a weekend); pass the mid here to get the other reading. The two are the same
    when the limit is at the mid.

    The platform itself runs about 1,000 paths, so its own values scatter (P50 by 1-1.5 points,
    CVaR by 8-17%).
    """
    _check(legs)
    if any(leg.iv is None or leg.iv <= 0 for leg in legs):
        raise ValueError("every leg needs its own IV for the simulation")
    now = _aware(now)
    today = now.astimezone(zone).date()
    dte = (expiry - today).days
    if dte < 1:
        return Simulation(None, None, None, {}, 0)  # same-day: the platform shows nothing

    # The part of a day left until today's close.
    frac = (_close(today, zone) - now).total_seconds() / 86400
    if today.weekday() >= 5 or frac < 0:
        frac = 0.0
    days = [today + dt.timedelta(days=n) for n in range(1, dte + 1)]
    days = [d for d in days if d.weekday() < 5]

    ref = float(
        _cost_to_close(
            legs,
            lambda leg: _bs(spot, leg.strike, (dte + frac) / 365, iv_index, leg.option_type, rate),
        )
    )
    if ref == 0:
        return Simulation(None, None, 0.0, {}, 0)
    credit = ref > 0
    goal = ref - target * abs(ref)  # cost to close at which the gain is 50%

    rng = np.random.default_rng(seed)
    s = np.full(paths, float(spot))
    alive = np.ones(paths, bool)
    exit_cost = np.zeros(paths)
    histogram: dict[int, float] = {}
    t_prev = 0.0
    # The lambdas below are called at once, inside ``_cost_to_close``, as in the source: they
    # never outlive the turn of the loop whose variables they read (hence the ``noqa`` marks).
    for n, day in enumerate(days):
        cal = (day - today).days
        t = cal + frac
        step = (t - t_prev) / 365
        t_prev = t
        s = s * np.exp(
            (rate - iv_index * iv_index / 2) * step
            + iv_index * math.sqrt(step) * rng.standard_normal(paths)
        )
        if day == expiry:
            cost = _cost_to_close(legs, lambda leg: _payoff(leg, s))  # noqa: B023
            hit = alive & (cost <= goal)
            if credit:
                hit &= cost > 0  # expiring worthless is not "reaching 50%"
            exit_cost[alive] = cost[alive]
            alive[:] = False
        else:
            left = (dte - cal) / 365
            cost = _cost_to_close(
                legs,
                lambda leg: _bs(s, leg.strike, left, _iv(leg), leg.option_type, rate),  # noqa: B023
            )
            hit = alive & (cost <= goal)
            exit_cost[hit] = cost[hit]
            alive &= ~hit
        histogram[n + 2] = 1000.0 * float(hit.mean())  # label 1 is today, never evaluated
    if alive.any():  # expiry on a weekend day: settle at the last price
        cost = _cost_to_close(legs, lambda leg: _payoff(leg, s))
        exit_cost[alive] = cost[alive]

    start = limit if cvar_start is None else cvar_start
    k = max(int(tail * paths), 1)
    worst = np.partition(exit_cost, paths - k)[paths - k :].mean()  # the largest costs to close
    return Simulation(
        p50=sum(histogram.values()) / 10.0,
        cvar=float(multiplier * quantity * (start - worst)),
        reference=ref,
        histogram=histogram,
        paths=paths,
    )


def _iv(leg: Leg) -> float:
    """The leg's IV, which ``simulate`` has checked to be there."""
    assert leg.iv is not None
    return leg.iv


def p50(
    legs: Sequence[Leg],
    limit: float,
    spot: float,
    iv_index: float,
    now: dt.datetime,
    expiry: dt.date,
    **kw: Any,
) -> float | None:
    """P50 in percent. Use simulate() when CVaR is needed too; it runs the paths once."""
    return simulate(legs, limit, spot, iv_index, now, expiry, **kw).p50


def cvar(
    legs: Sequence[Leg],
    limit: float,
    spot: float,
    iv_index: float,
    now: dt.datetime,
    expiry: dt.date,
    **kw: Any,
) -> float | None:
    """CVaR in dollars (negative = loss). Use simulate() when P50 is needed too."""
    return simulate(legs, limit, spot, iv_index, now, expiry, **kw).cvar
