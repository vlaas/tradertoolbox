"""The reference market of the service tests, and its expected numbers (WP-1.4T; QA-01).

    uv run python tools/reference_market.py [--out tests/reference/market.json]

A small market of made-up numbers: an index with a dividend yield, a stock with two cash
dividends, a rate curve that is not flat, a smile per expiration. The quotes are computed here
from those numbers, and so is everything the service tests expect of the application for them.

**This file imports nothing of the application** (``tests/reference/test_reference_rules.py``
holds that): the Python standard library and mpmath at 40 digits only. Each formula is written
from its source, which is named where the formula stands:

- Black 1976, "The pricing of commodity contracts": the price of an option on a forward.
- Merton 1973, "Theory of rational option pricing": a continuous dividend yield.
- Hull, "Options, futures, and other derivatives", the chapter on known cash dividends: the
  stock less the present value of the dividends of the option's life.
- Stoll 1969, "The relationship between put and call option prices": put-call parity.
- Gatheral 2004, "A parsimonious arbitrage-free implied volatility parameterization": raw SVI
  in total variance, and its butterfly condition.
- Breeden and Litzenberger 1978, "Prices of state-contingent claims implicit in option prices":
  the distribution at an expiration is the strike derivative of the call price.
- Rockafellar and Uryasev 2002, "Conditional value-at-risk for general loss distributions": the
  mean of the worst share of the outcomes, with an atom.
- Shreve, "Stochastic calculus for finance II", 7.2 (the reflection principle with a drift): the
  probability that a Brownian motion with drift reaches a level before a time.
- The bank-discount, simple and bond-equivalent yields of the money market (for example
  Fabozzi, "Fixed income mathematics"): a quoted yield as a continuous rate.

What is no formula but a convention of the application is taken from its documents and named
where it is used (``CONVENTIONS`` lists them, and says which of them the documents do not
settle). Every Greek is mpmath's numerical derivative of the price function it belongs to.

**A value that depends on the instant** is given at three instants, the time of the data and
300 and 600 seconds later: the services compute when their flush falls. After the first instant
the quotes stand while the discount factor moves, so the strike pairs of put-call parity no
longer imply one forward: such a value is given as the pair (lowest, highest) over the forwards
that the pairs imply, in the order (on the lowest forward, on the highest).
**A number that hangs on the fitted smile** is given for a fit made at
the first and at the last instant and read at once or 600 seconds later, and ``per_bump`` is
the most it moves when the smile's IV is off by 0.0001 (up, down, tilted, bent): the tolerance
of a fit that recovers the smile to a stated bound. **A value that mixes two instants**
(a grid's, a calendar's payoff: the IV of a contract is of one instant, the clock of its
expiration of another) is given at the four corners of the first and the last instant. The
values named ``between`` and ``centre`` are given once more in the middle: they show what a
reading between the frozen instants misses.

The output is frozen in ``tests/reference/market.json``, inputs beside outputs. It is run once;
run it again when this file changes (the test compares the SHA-256 of this file with the one
in the output), and look at what changed.
"""

import argparse
import hashlib
import json
import platform
import sys
from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import mpmath

mp: Any = mpmath
"""mpmath's own hints name a complex result for every function; every number here is real."""
Num = Any
"""A real number of mpmath's."""

mp.mp.dps = 40

NY = ZoneInfo("America/New_York")
YEAR_S = 365 * 86_400
"""REF-05: calendar time in a 365-day year."""
AT = datetime(2026, 11, 21, 15, 0, tzinfo=UTC)
"""The time of the data: a Saturday, 10:00 New York. No session, so nothing moves."""
INSTANTS = (0, 300, 600)
"""Seconds after ``AT`` at which a value that depends on the instant is given."""
BETWEEN = 150
"""An instant between the three, at which the rows are given once more: it shows what a curve
through the three misses (``tests/reference/test_reference_rules.py``)."""
LAGS = (0, 600)
"""Seconds between a fit and its reading, for a number of the fitted smile."""
OLD_LAGS = (43_200, 43_800)
"""The same for a fit that could not be made again for half a day."""
BUMP = 1e-4
"""The error of a fitted smile, in IV, for which ``per_bump`` is given."""
TAIL = 0.05
"""``[implied] tail``, the application's default."""
BAND = 0.05
"""Parity pairs are the strikes within 5 % of the forward (requirements, the surface package)."""

CURVE = ((1.0, 0.0520), (30.0, 0.0505), (91.0, 0.0480), (182.0, 0.0450), (365.0, 0.0415))
"""Continuous zero rates per 365-day year on tenor knots in calendar days."""

MARKET: dict[str, dict[str, Any]] = {
    "RFX": {
        "kind": "index",
        "description": "Reference index, made up",
        "spot": 2487.50,
        "yield": 0.018,
        "half_spread": 0.25,
        "expirations": [
            {
                "root": "RFXW",
                "date": "2026-12-11",
                "settlement": "PM",
                "strikes": [2300, 2350, 2400, 2425, 2450, 2475, 2500, 2525, 2550, 2575, 2600]
                + [2650, 2700],
                "svi": [0.0008, 0.012, -0.60, 0.010, 0.060],
            },
            {
                "root": "RFX",
                "date": "2027-01-15",
                "settlement": "AM",
                "strikes": [2150, 2250, 2325, 2375, 2425, 2475, 2500, 2525, 2575, 2625, 2675]
                + [2750, 2850],
                "svi": [0.0022, 0.024, -0.60, 0.015, 0.090],
            },
            {
                "root": "RFXW",
                "date": "2027-03-31",
                "settlement": "PM",
                "strikes": [2000, 2150, 2250, 2350, 2425, 2475, 2525, 2575, 2625, 2700, 2800]
                + [2900, 3000],
                "svi": [0.0060, 0.040, -0.55, 0.020, 0.130],
            },
        ],
    },
    "RFS": {
        "kind": "stock",
        "description": "Reference stock, made up",
        "bid": 84.37,
        "ask": 84.41,
        "half_spread": 0.02,
        "dividend": {"last_ex": "2026-09-25", "cash": 0.55, "frequency": 5},
        "expirations": [
            {
                "root": "RFS",
                "date": "2026-12-18",
                "settlement": "PM",
                "strikes": [70, 72.5, 75, 77.5, 80, 82.5, 85, 87.5, 90, 92.5, 95, 97.5, 100],
                "svi": [0.0040, 0.030, -0.30, 0.0, 0.120],
            },
            {
                "root": "RFS",
                "date": "2027-01-15",
                "settlement": "PM",
                "strikes": [62.5, 67.5, 72.5, 77.5, 80, 82.5, 85, 87.5, 90, 92.5, 97.5, 102.5]
                + [110],
                "svi": [0.0080, 0.045, -0.30, 0.0, 0.150],
            },
            {
                "root": "RFS",
                "date": "2027-03-19",
                "settlement": "PM",
                "strikes": [55, 62.5, 70, 75, 80, 82.5, 85, 87.5, 90, 95, 102.5, 110, 120],
                "svi": [0.0170, 0.065, -0.25, 0.0, 0.190],
            },
        ],
    },
}

E1X, E2X, E3X = "RFXW:2026-12-11", "RFX:2027-01-15", "RFXW:2027-03-31"
E1S, E2S, E3S = "RFS:2026-12-18", "RFS:2027-01-15", "RFS:2027-03-19"

TICKETS: dict[str, dict[str, Any]] = {
    "T1": {
        "underlying": "RFX",
        "what": "a put credit spread, two lots",
        "legs": [[-2, E1X, 2450, "put"], [2, E1X, 2400, "put"]],
        "grid": {"low": 2300.0, "high": 2600.0, "prices": 5, "dates": 5},
        "below": {"low": 2300.0, "high": 2600.0, "prices": 5, "dates": 4},
    },
    "T2": {
        "underlying": "RFX",
        "what": "a call debit spread on the AM-settled expiration, with an entered limit",
        "legs": [[1, E2X, 2500, "call"], [-1, E2X, 2575, "call"]],
        "limit": -30.0,
    },
    "T3a": {
        "underlying": "RFX",
        "what": "a put spread whose bought leg has no bid; its ask is above the model's value",
        "legs": [[-1, E1X, 2400, "put"], [1, E1X, 2350, "put"]],
        "no_bid": [E1X, 2350, "put"],
        "ask_shift": 0.25,
    },
    "T3b": {
        "underlying": "RFX",
        "what": "the same with the ask below the model's value: the value is the ask",
        "legs": [[-1, E1X, 2400, "put"], [1, E1X, 2350, "put"]],
        "no_bid": [E1X, 2350, "put"],
        "ask_shift": -0.10,
    },
    "T4": {
        "underlying": "RFS",
        "what": "a covered call across an ex-dividend date",
        "shares": 100,
        "legs": [[-1, E1S, 77.5, "call"]],
        "grid": {"low": 70.0, "high": 100.0, "prices": 5, "dates": 5},
    },
    "T5": {
        "underlying": "RFS",
        "what": "a call calendar: an ex-date before the horizon and one after it",
        "legs": [[-1, E2S, 85, "call"], [1, E3S, 85, "call"]],
        "grid": {"low": 70.0, "high": 100.0, "prices": 5, "dates": 5},
    },
    "T6": {
        "underlying": "RFS",
        "what": "a short put deep in the money",
        "legs": [[-1, E2S, 97.5, "put"]],
        "below": {"low": 70.0, "high": 100.0, "prices": 5, "dates": 4},
    },
}

FRED = {
    "observed": "2026-11-20",
    "percent": {"SOFR": 5.31, "DGS1MO": 5.22, "DTB3": 5.05, "DGS6MO": 4.95, "DGS1": 4.60},
    "tenor_days": {"SOFR": 1, "DGS1MO": 30, "DTB3": 91, "DGS6MO": 182, "DGS1": 365},
}
"""Made-up yields as FRED states them, in percent. No DGS3MO: the bill stands in for it."""

CONVENTIONS = {
    "time": "REF-05: seconds from the instant to the settlement instant over 365 days of 86,400 s",
    "settlement": "PM-settled: the close of the regular session, 16:00 New York; AM-settled: its "
    "open, 09:30 New York (requirements, section 3, the market state)",
    "curve": "zero rates, continuous, linear in calendar days between the knots and flat beyond; "
    "DF = exp(-r tau). The interpolation is stated in a docstring of the application only",
    "one_rate": "one rate, the expiration's, discounts the strike and the dividends (4.6)",
    "dividend_time": "the time to a dividend is whole days from today's New York date to the "
    "ex-date, over 365. Stated in a docstring of the application only",
    "dividend_schedule": "the broker's last dividend repeated every 365 / frequency days "
    "(REF-02). The frequency here is 5, a whole step of 73 days: no rounding rule is assumed",
    "forward": "put-call parity on the mids of the strikes within 5 % of the forward (PRC-05). "
    "No weighting is assumed: the value is given as the range over the pairs",
    "iv": "Black-76 on the forward and the discount factor, inverted from the mid (bid + ask) / 2",
    "row_iv": "the IV of a strike is its out-of-the-money side's: the call at the forward or "
    "above, the put below",
    "index_greeks": "against the index level, the yield that the forward implies held fixed "
    "(requirements, the surface package, 2026-11-27)",
    "stock_greeks": "the escrowed model with the dividend PV that the forward implies, S - F DF; "
    "the spot is held fixed while time passes, and the PV grows at the rate (4.6)",
    "units": "per share: delta a fraction, gamma per dollar, theta per calendar day (per year / "
    "365), vega per volatility point (per unit / 100). A position: times multiplier and signed "
    "quantity (PRC-04)",
    "expected_move": "0.6 straddle at the strike nearest the forward + 0.3 first strangle + 0.1 "
    "second, of the mids. Not settled by the documents: the strangles are the next listed "
    "strikes either side",
    "atm_iv": "the smile's IV at the forward; of an expiration without a smile, the IV of the "
    "quoted strike nearest the forward in log-moneyness (decided 2026-12-06, owner: as the "
    "application has it)",
    "ticket_prices": "per share of one unit, credit positive; per = 100 x units. Not settled by "
    "the documents: natural sells at the bid and buys at the ask; a unit is the legs over the "
    "common factor of their contracts; extrinsic is the mid less the exercise value at the "
    "price of the underlying",
    "payoff": "P/L at the settlement of the first expiration, dollars of the whole ticket, a loss "
    "negative; the entry is the mid, or the entered limit as one adjustment",
    "stock_dividends": "a share at a date is worth the price and the cash of each dividend that "
    "goes ex after today and up to that date, at face value (WP-1.5R, part 1, decision 2)",
    "grid": "instants evenly spaced from now to the horizon; each contract keeps its IV; an "
    "index's forward is the price times a carry that shrinks with the time left; a stock's is "
    "(x - PV(t)) e^(r rem) with the dividends still unpaid at t; cents",
    "implied": "the distribution of the smile at the first expiration; POP = 1 - P(P/L <= 0); "
    "CVaR the mean of the worst 5 %. Expected P/L is the mean of the P/L at the expiration: "
    "the entry is not carried forward and the payoff is not discounted (decided 2026-12-06, "
    "owner: as the application has it)",
    "touch": "first passage at a constant volatility, the level's IV on the smile. Not settled "
    "by the documents: from the price of the underlying, with the log drift ln(F/S)/tau - "
    "sigma^2/2",
    "dated": "before the first expiration its IV is kept at the same forward moneyness; between "
    "two, total variance is linear in time at fixed forward moneyness. The forward at a date: "
    "an index, the market's own, S exp((r(t) - q) t) with the curve's rate of the date "
    "(decided 2026-12-06, owner: the reference had the first forward's carry in proportion "
    "to the time, which is wrong on a curve that is not flat); a stock, the model forward to "
    "the date",
    "old_fit": "a fit is read with its IV kept and the time of now (WP-1.5R, part 1, decision 1)",
    "no_bid": "Black-76 at the smile's IV at the strike on the chain's forward, time and DF; not "
    "above the ask (WP-1.3R, part 2)",
    "assignment": "in the money: a call's time value against the next dividend before its "
    "expiration, a put's against K (1 - DF); high below it, watch below twice it, else low. "
    "Out of the money: low, and no dollars at stake are stated (decided 2026-12-06, owner). "
    "Not settled by the documents: time value is the mid less the exercise value at the price",
}


def F(x: float | int | str | Num) -> Num:
    """An input as mpmath has it: a float is taken as the double it is."""
    return mp.mpf(x)


def N(x: Num) -> Num:
    return mp.ncdf(x)


# --- time, rates, dividends ------------------------------------------------------------------


def settles_at(day: date, settlement: str) -> datetime:
    """The settlement instant: the close (16:00) or the open (09:30) of the regular session in
    New York, as UTC by the zone database."""
    clock = time(16, 0) if settlement == "PM" else time(9, 30)
    return datetime.combine(day, clock, tzinfo=NY).astimezone(UTC)


def years(seconds: float | Num) -> Num:
    return F(seconds) / YEAR_S


def zero_rate(tau: Num) -> Num:
    """The curve's rate for a time in years: linear in days between the knots, flat beyond."""
    days = tau * 365
    if days <= CURVE[0][0]:
        return F(CURVE[0][1])
    for (d0, r0), (d1, r1) in zip(CURVE, CURVE[1:], strict=False):
        if days <= d1:
            return F(r0) + (F(r1) - F(r0)) * (days - F(d0)) / (F(d1) - F(d0))
    return F(CURVE[-1][1])


def schedule(symbol: str, until: date) -> list[tuple[date, float]]:
    """The dividends that go ex after today and up to a date: the last one repeated every
    365 / frequency days (REF-02). All of them are projected."""
    stated = MARKET[symbol].get("dividend")
    if stated is None:
        return []
    assert 365 % stated["frequency"] == 0, "a whole step, so that no rounding is assumed"
    step = timedelta(days=365 // stated["frequency"])
    today = AT.astimezone(NY).date()
    ex, found = date.fromisoformat(stated["last_ex"]), []
    while ex <= until:
        if ex > today:
            found.append((ex, stated["cash"]))
        ex += step
    return found


def dividend_years(ex: date) -> Num:
    """Whole days from today's New York date to the ex-date, over 365."""
    return F((ex - AT.astimezone(NY).date()).days) / 365


# --- prices ----------------------------------------------------------------------------------


def black(forward: Num, strike: Num, sigma: Num, tau: Num, call: bool) -> Num:
    """Black 1976, undiscounted: F N(d1) - K N(d2) for a call, K N(-d2) - F N(-d1) for a put."""
    if forward <= 0:
        return mp.mpf(0) if call else strike - forward
    if tau <= 0 or sigma <= 0:
        return max(forward - strike, mp.mpf(0)) if call else max(strike - forward, mp.mpf(0))
    root = sigma * mp.sqrt(tau)
    d1 = mp.log(forward / strike) / root + root / 2
    d2 = d1 - root
    if call:
        return forward * N(d1) - strike * N(d2)
    return strike * N(-d2) - forward * N(-d1)


def svi(params: Sequence[float], k: Num) -> Num:
    """Gatheral 2004, raw SVI: w(k) = a + b (rho (k - m) + sqrt((k - m)^2 + sigma^2)), the total
    variance at the log-moneyness k = ln(K / F)."""
    a, b, rho, m, s = (F(p) for p in params)
    return a + b * (rho * (k - m) + mp.sqrt((k - m) ** 2 + s**2))


def implied(mid: Num, forward: Num, strike: Num, tau: Num, df: Num, call: bool):
    """The volatility at which Black 1976, discounted, gives the price."""

    def miss(sigma: Num) -> Num:
        return df * black(forward, strike, sigma, tau, call) - mid

    return mp.findroot(miss, (F("0.005"), F(4)), solver="illinois", tol=F(10) ** -32)


# --- the market at the time of the data ------------------------------------------------------


class Expiration:
    """An expiration with its quotes, which are made here once, at the time of the data."""

    def __init__(self, symbol: str, listed: dict[str, Any]) -> None:
        underlying = MARKET[symbol]
        self.symbol = symbol
        self.kind: str = underlying["kind"]
        self.root: str = listed["root"]
        self.day = date.fromisoformat(listed["date"])
        self.key = f"{self.root}:{listed['date']}"
        self.settlement: str = listed["settlement"]
        self.settles = settles_at(self.day, self.settlement)
        self.strikes = [float(k) for k in listed["strikes"]]
        self.params: list[float] = listed["svi"]
        self.spot = spot_of(symbol)
        self.dividends = schedule(symbol, self.day)

        tau, rate, df = self.clock(0)
        if self.kind == "index":
            # Merton 1973: a continuous yield q, F = S exp((r - q) tau).
            self.forward = self.spot * mp.exp((rate - F(underlying["yield"])) * tau)
        else:
            # Hull, known cash dividends: F = (S - PV) exp(r tau), one rate (4.6).
            self.forward = (self.spot - self.pv(rate)) * mp.exp(rate * tau)
        half = F(underlying["half_spread"])
        self.quotes: dict[tuple[float, str], tuple[float, float]] = {}
        for strike in self.strikes:
            sigma = self.given_iv(F(strike), self.forward, tau)
            for right in ("call", "put"):
                price = df * black(self.forward, F(strike), sigma, tau, right == "call")
                assert price - half > 0, (self.key, strike, right, "the bid is not above zero")
                self.quotes[strike, right] = (float(price - half), float(price + half))

    def clock(self, seconds: float) -> tuple[Num, Num, Num]:
        """Time to the settlement, the curve's rate and the discount factor, so many seconds
        after the time of the data."""
        tau = years((self.settles - AT).total_seconds() - seconds)
        rate = zero_rate(tau)
        return tau, rate, mp.exp(-rate * tau)

    def pv(self, rate: Num, after: Num = 0) -> Num:
        """The value, at a time in years from now, of the dividends still unpaid then."""
        return mp.fsum(
            F(cash) * mp.exp(-rate * (dividend_years(ex) - after))
            for ex, cash in self.dividends
            if dividend_years(ex) > after
        )

    def w(self, k: Num) -> Num:
        return svi(self.params, k)

    def given_iv(self, strike: Num, forward: Num, tau: Num) -> Num:
        return mp.sqrt(self.w(mp.log(strike / forward)) / tau)

    def mid(self, strike: float, right: str) -> Num:
        """The mid as a reader of the quotes has it: (bid + ask) / 2 in doubles."""
        bid, ask = self.quotes[strike, right]
        return F((bid + ask) / 2)

    def forwards(self, seconds: float) -> tuple[Num, Num]:
        """Stoll 1969: F = K + (C - P) / DF for each pair within the band. The lowest and the
        highest over the pairs: one number at the time of the data, a narrow range after it."""
        _, _, df = self.clock(seconds)
        found = [
            F(k) + (self.mid(k, "call") - self.mid(k, "put")) / df
            for k in self.strikes
            if abs(F(k) / self.forward - 1) <= BAND
        ]
        assert len(found) >= 3, (self.key, "fewer than three pairs within the band")
        return min(found), max(found)


def spot_of(symbol: str) -> Num:
    """The price of the underlying: an index's last trade, a stock's mid in doubles."""
    underlying = MARKET[symbol]
    if underlying["kind"] == "index":
        return F(underlying["spot"])
    return F((underlying["bid"] + underlying["ask"]) / 2)


# --- the rows of the chain -------------------------------------------------------------------


def row_values(e: Expiration, strike: float, right: str, seconds: float, forward: Num):
    """IV and Greeks of one contract at an instant, on a forward, in trader units per share."""
    tau, rate, df = e.clock(seconds)
    call, k, spot = right == "call", F(strike), e.spot
    iv = implied(e.mid(strike, right), forward, k, tau, df, call)

    if e.kind == "index":
        # Merton 1973. The yield is the one the forward implies, and it is held fixed.
        carry = mp.log(forward / spot) / tau

        def value(s: Num, passed: Num, sigma: Num) -> Num:
            left = tau - passed
            return mp.exp(-rate * left) * black(s * mp.exp(carry * left), k, sigma, left, call)
    else:
        # Hull's escrowed stock, with the PV that the forward implies. It grows at the rate
        # while time passes: the dividend comes nearer.
        pv = spot - forward * df

        def value(s: Num, passed: Num, sigma: Num) -> Num:
            left = tau - passed
            forward_then = (s - pv * mp.exp(rate * passed)) * mp.exp(rate * left)
            return mp.exp(-rate * left) * black(forward_then, k, sigma, left, call)

    zero = mp.mpf(0)
    return {
        "iv": iv,
        "delta": mp.diff(lambda s: value(s, zero, iv), spot),
        "gamma": mp.diff(lambda s: value(s, zero, iv), spot, 2),
        "theta": mp.diff(lambda u: value(spot, u, iv), zero) / 365,
        "vega": mp.diff(lambda v: value(spot, zero, v), iv) / 100,
    }


def greeks_at_iv(e: Expiration, strike: float, right: str, iv: Num) -> dict[str, Num]:
    """The Greeks at the time of the data for a given IV: for the slope of a Greek in the IV."""
    tau, rate, df = e.clock(0)
    call, k, spot, forward = right == "call", F(strike), e.spot, e.forward
    if e.kind == "index":
        carry = mp.log(forward / spot) / tau

        def value(s: Num, passed: Num, sigma: Num) -> Num:
            left = tau - passed
            return mp.exp(-rate * left) * black(s * mp.exp(carry * left), k, sigma, left, call)
    else:
        pv = spot - forward * df

        def value(s: Num, passed: Num, sigma: Num) -> Num:
            left = tau - passed
            forward_then = (s - pv * mp.exp(rate * passed)) * mp.exp(rate * left)
            return mp.exp(-rate * left) * black(forward_then, k, sigma, left, call)

    zero = mp.mpf(0)
    return {
        "delta": mp.diff(lambda s: value(s, zero, iv), spot),
        "gamma": mp.diff(lambda s: value(s, zero, iv), spot, 2),
        "theta": mp.diff(lambda u: value(spot, u, iv), zero) / 365,
        "vega": mp.diff(lambda v: value(spot, zero, v), iv) / 100,
    }


GREEKS = ("delta", "gamma", "theta", "vega")


def pair(a: Num, b: Num) -> list[float]:
    """A value on the lowest and on the highest forward of an instant, in that order."""
    return [float(a), float(b)]


def chain_of(e: Expiration) -> dict[str, Any]:
    """Everything of an expiration that the chain states."""
    clocks = [e.clock(s) for s in INSTANTS]
    forwards = [e.forwards(s) for s in INSTANTS]
    rows = []
    for strike in e.strikes:
        row: dict[str, Any] = {"strike": strike}
        assert not forwards[-1][0] <= F(strike) <= forwards[-1][1], "a strike at the forward"
        row["otm"] = "call" if F(strike) >= e.forward else "put"
        for right in ("call", "put"):
            bid, ask = e.quotes[strike, right]
            side: dict[str, Any] = {"bid": bid, "ask": ask}
            values = [
                [row_values(e, strike, right, s, f) for f in forwards[i]]
                for i, s in enumerate(INSTANTS)
            ]
            for name in ("iv", *GREEKS):
                side[name] = [pair(low[name], high[name]) for low, high in values]
            low, high = (row_values(e, strike, right, BETWEEN, f) for f in e.forwards(BETWEEN))
            side["between"] = {name: pair(low[name], high[name]) for name in ("iv", *GREEKS)}
            # The slope of each Greek in the IV: what a solver's tolerance does to it.
            iv = values[0][0]["iv"]
            step = F("1e-6")
            up, down = (
                greeks_at_iv(e, strike, right, iv + step),
                greeks_at_iv(e, strike, right, iv - step),
            )
            side["per_iv"] = {name: float((up[name] - down[name]) / (2 * step)) for name in GREEKS}
            row[right] = side
        rows.append(row)
    centre = min(range(len(e.strikes)), key=lambda i: abs(F(e.strikes[i]) - e.forward))
    nearest = min(range(len(e.strikes)), key=lambda i: abs(mp.log(F(e.strikes[i]) / e.forward)))
    others = sorted(abs(F(k) - e.forward) for k in e.strikes)
    assert others[1] - others[0] > 1e-3 * e.forward, (e.key, "two strikes as near the forward")
    assert 2 <= centre <= len(e.strikes) - 3
    weights = (F("0.6"), F("0.3"), F("0.1"))
    move = mp.fsum(
        weight * (e.mid(e.strikes[centre + i], "call") + e.mid(e.strikes[centre - i], "put"))
        for i, weight in enumerate(weights)
    )
    return {
        "key": e.key,
        "settles_at": e.settles.isoformat(),
        "settles_at_us": int((e.settles - datetime(1970, 1, 1, tzinfo=UTC)).total_seconds())
        * 1_000_000,
        "tau": [float(tau) for tau, _, _ in clocks],
        "rate": [float(rate) for _, rate, _ in clocks],
        "df": [float(df) for _, _, df in clocks],
        "forward": [pair(low, high) for low, high in forwards],
        "forward_between": pair(*e.forwards(BETWEEN)),
        # Hull, known cash dividends: what a stock's forward is before any fit has read the
        # quotes. An index has none.
        "model_forward": None
        if e.kind == "index"
        else [float((e.spot - e.pv(rate)) * mp.exp(rate * tau)) for tau, rate, _ in clocks],
        "atm_iv": [float(mp.sqrt(e.w(mp.mpf(0)) / tau)) for tau, _, _ in clocks],
        # Without a smile: the IV of the quoted strike nearest the forward in log-moneyness.
        "atm_iv_nearest": rows[nearest][rows[nearest]["otm"]]["iv"],
        "atm_iv_nearest_strike": e.strikes[nearest],
        "expected_move": float(move),
        "expected_move_centre": e.strikes[centre],
        "dividends": [{"ex_date": ex.isoformat(), "cash": cash} for ex, cash in e.dividends],
        "rows": rows,
    }


# --- the distribution of a smile -------------------------------------------------------------

Shape = Callable[[Num], Num]
Times = tuple[float, float]
"""The instant of a contract's IV and the instant of the expiration's clock, in seconds after
the time of the data."""
CORNERS = (INSTANTS[0], INSTANTS[-1])


class Smile:
    """A slice as it is read: a forward, a time, and the total variance over log-moneyness.
    Breeden and Litzenberger 1978: P(S < K) = 1 + dC/dK of the undiscounted call, and
    E[S; S < K] = K P(S < K) - put(K). The derivative is mpmath's, numerical."""

    def __init__(self, forward: Num, tau: Num, w: Shape) -> None:
        self.forward, self.tau, self.w = forward, tau, w
        self._below: dict[Num, Num] = {}

    def iv(self, strike: Num) -> Num:
        return mp.sqrt(self.w(mp.log(strike / self.forward)) / self.tau)

    def call(self, strike: Num) -> Num:
        return black(self.forward, strike, self.iv(strike), self.tau, True)

    def below(self, strike: Num) -> Num:
        if strike <= 0:
            return mp.mpf(0)
        if strike == mp.inf:
            return mp.mpf(1)
        if strike not in self._below:
            self._below[strike] = 1 + mp.diff(self.call, strike)
        return self._below[strike]

    def mean_below(self, strike: Num) -> Num:
        if strike <= 0:
            return mp.mpf(0)
        if strike == mp.inf:
            return self.forward
        put = self.call(strike) - self.forward + strike
        return strike * self.below(strike) - put


def bumped(w: Shape, tau: Num, edge: Num, shape: str) -> Shape:
    """A smile whose IV is off by ``BUMP``: level, tilt or bend over the quoted moneyness."""

    def moved(k: Num) -> Num:
        x = max(min(k / edge, mp.mpf(1)), mp.mpf(-1))
        sign = -1 if shape.endswith("-") else 1
        form = {"level": mp.mpf(1), "tilt": x, "bend": 2 * x * x - 1}[shape[:-1]]
        return (mp.sqrt(w(k) / tau) + sign * F(BUMP) * form) ** 2 * tau

    return moved


SHAPES = ("level+", "level-", "tilt+", "tilt-", "bend+", "bend-")


class Line:
    """A P/L at an expiration that is a broken line of the price: values at its kinks and the
    slope beyond the last."""

    def __init__(self, kinks: Sequence[Num], value: Callable[[Num], Num]) -> None:
        points = sorted({mp.mpf(0), *kinks})
        self.value = value
        self.pieces: list[tuple[Num, Num, Num, Num]] = []
        for a, b in zip(points, points[1:], strict=False):
            self.pieces.append((a, b, value(a), (value(b) - value(a)) / (b - a)))
        last = points[-1]
        self.pieces.append((last, mp.inf, value(last), value(last + 1) - value(last)))

    def part(self, smile: Smile, a: Num, b: Num, at_a: Num, slope: Num):
        """The probability of [a, b] and the P/L's share of the mean on it."""
        mass = smile.below(b) - smile.below(a)
        mean = smile.mean_below(b) - smile.mean_below(a)
        return mass, at_a * mass + slope * (mean - a * mass)

    def under(self, smile: Smile, level: Num, strict: bool) -> tuple[Num, Num]:
        """P(P/L < level) and E[P/L; P/L < level]; at or below the level when not strict."""
        mass, mean = mp.mpf(0), mp.mpf(0)
        for a, b, at_a, slope in self.pieces:
            if slope == 0:
                inside = at_a < level or (not strict and at_a == level)
                low, high = (a, b) if inside else (a, a)
            else:
                cross = a + (level - at_a) / slope
                low, high = (a, min(b, cross)) if slope > 0 else (max(a, cross), b)
            if high > low:
                at_low = at_a + slope * (low - a)
                m, e = self.part(smile, low, high, at_low, slope)
                mass, mean = mass + m, mean + e
        return mass, mean

    def expected(self, smile: Smile) -> Num:
        return mp.fsum(self.part(smile, a, b, at_a, slope)[1] for a, b, at_a, slope in self.pieces)

    def pop(self, smile: Smile) -> Num:
        """One less the probability of a P/L at or below zero: zero is no profit."""
        return 1 - self.under(smile, mp.mpf(0), strict=False)[0]

    def cvar(self, smile: Smile, tail: Num) -> Num:
        """Rockafellar and Uryasev 2002: the mean of the worst ``tail`` of the outcomes. Where a
        flat piece holds the tail's edge, only so much of that atom counts as fills the tail."""
        for flat in sorted({at_a for _, _, at_a, slope in self.pieces if slope == 0}):
            under, mean = self.under(smile, flat, strict=True)
            upto, _ = self.under(smile, flat, strict=False)
            if under < tail <= upto:
                return (mean + flat * (tail - under)) / tail
        ends = [at_a for _, _, at_a, _ in self.pieces]
        low, high = min(ends), max(ends)
        assert self.pieces[-1][3] >= 0, "a loss without a bound is not handled here"
        for _ in range(120):
            middle = (low + high) / 2
            if self.under(smile, middle, strict=True)[0] < tail:
                low = middle
            else:
                high = middle
        return self.under(smile, high, strict=True)[1] / tail

    def zeros(self) -> list[Num]:
        found = []
        for a, b, at_a, slope in self.pieces:
            if slope != 0:
                cross = a - at_a / slope
                if a < cross < b or (cross == a and a > 0):
                    found.append(cross)
        return found


def touch(level: Num, sigma: Num, spot: Num, forward: Num, tau: Num) -> Num:
    """Shreve II, 7.2: for X_t = mu t + sigma W_t and a level b > 0,
    P(max X >= b by T) = N((-b + mu T) / (sigma sqrt T)) + exp(2 mu b / sigma^2)
    N((-b - mu T) / (sigma sqrt T)). X is the log of the price over today's, mu the log drift of
    the forward. A level below the price is the same with X mirrored."""
    drift = mp.log(forward / spot) / tau - sigma**2 / 2
    distance = mp.log(level / spot)
    if distance < 0:
        distance, drift = -distance, -drift
    root = sigma * mp.sqrt(tau)
    return N((-distance + drift * tau) / root) + mp.exp(2 * drift * distance / sigma**2) * N(
        (-distance - drift * tau) / root
    )


# --- tickets ---------------------------------------------------------------------------------


class Book:
    """The market, and what the tickets need of it."""

    def __init__(self) -> None:
        self.expirations = {
            e.key: e
            for symbol, underlying in MARKET.items()
            for e in (Expiration(symbol, listed) for listed in underlying["expirations"])
        }

    def first(self, symbol: str) -> Expiration:
        return next(e for e in self.expirations.values() if e.symbol == symbol)

    def read(self, e: Expiration, fit_s: float, lag_s: float, shape: str | None = None) -> Smile:
        """The smile of an expiration, fitted at one instant and read ``lag_s`` later: its IV
        kept over forward moneyness, the time of the reading, the forward of the fit (the
        market does not move)."""
        tau_fit, tau_now = e.clock(fit_s)[0], e.clock(fit_s + lag_s)[0]
        edge = max(abs(mp.log(F(k) / e.forward)) for k in e.strikes)
        given = e.w if shape is None else bumped(e.w, tau_fit, edge, shape)
        return Smile(e.forward, tau_now, lambda k: given(k) * tau_now / tau_fit)


def gcd_of(numbers: Sequence[int]) -> int:
    from math import gcd

    found = 0
    for n in numbers:
        found = gcd(found, abs(n))
    return found


def ticket_of(book: Book, name: str) -> dict[str, Any]:
    stated = TICKETS[name]
    symbol: str = stated["underlying"]
    spot = spot_of(symbol)
    shares: int = stated.get("shares", 0)
    legs = [(q, book.expirations[key], float(k), right) for q, key, k, right in stated["legs"]]
    first = min((e for _, e, _, _ in legs), key=lambda e: e.settles)
    last = max((e for _, e, _, _ in legs), key=lambda e: e.settles)
    several = any(e is not first for _, e, _, _ in legs)
    units = gcd_of([q for q, _, _, _ in legs])
    per = 100 * units
    out: dict[str, Any] = {"underlying": symbol, "what": stated["what"]}

    # Marks. A leg without a bid is valued by the model at the smile's IV, not above its ask.
    no_bid = stated.get("no_bid")
    marks: list[Num] = []
    out["legs"] = []
    for q, e, strike, right in legs:
        bid, ask = e.quotes[strike, right]
        leg: dict[str, Any] = {
            "quantity": q,
            "expiration": e.key,
            "strike": strike,
            "right": right,
        }
        if no_bid == [e.key, strike, right]:
            tau, _, df = e.clock(0)
            ask = float(e.mid(strike, right) + F(stated["ask_shift"]))
            model = df * black(e.forward, F(strike), e.given_iv(F(strike), e.forward, tau), tau,
                               right == "call")  # fmt: skip
            mark = min(model, F(ask))
            vega = mp.diff(
                lambda v, e=e, strike=strike, right=right, tau=tau, df=df: (
                    df * black(e.forward, F(strike), v, tau, right == "call")
                ),
                e.given_iv(F(strike), e.forward, tau),
            )

            def read(fit_s: float, lag_s: float, e=e, strike=strike, right=right) -> float:
                """The model's value from a smile fitted at one instant, on the chain's clock
                of a later one: the smile's IV at the strike is kept."""
                sigma = e.given_iv(F(strike), e.forward, e.clock(fit_s)[0])
                tau_now, _, df_now = e.clock(fit_s + lag_s)
                return float(df_now * black(e.forward, F(strike), sigma, tau_now, right == "call"))

            capped = model >= F(ask)
            leg |= {
                "bid": None,
                "ask": ask,
                "estimated": True,
                "model": float(model),
                "capped": bool(capped),
                # [a fit at 0 s read at once, 600 s later], [a fit at 600 s: the same]
                "model_corners": [[read(f, g) for g in LAGS] for f in CORNERS],
                "per_bump": 0.0 if capped else float(abs(vega) * F(BUMP)),
            }
        else:
            mark = e.mid(strike, right)
            leg |= {"bid": bid, "ask": ask, "estimated": False}
        exercise = (
            max(spot - F(strike), mp.mpf(0))
            if right == "call"
            else max(F(strike) - spot, mp.mpf(0))
        )
        leg |= {"mid": float(mark), "extrinsic": float(mark - exercise)}
        marks.append(mark)
        out["legs"].append(leg)
    if shares:
        out["shares"] = shares
        out["stock"] = {"bid": MARKET[symbol]["bid"], "ask": MARKET[symbol]["ask"],
                        "mid": float(spot)}  # fmt: skip

    # Prices per share of one unit, credit positive.
    cost = mp.fsum(q * 100 * mark for (q, _, _, _), mark in zip(legs, marks, strict=True))
    cost += shares * spot
    natural = mp.mpf(0)
    for (q, e, strike, right), leg in zip(legs, out["legs"], strict=True):
        bid, ask = e.quotes[strike, right]
        side = F(leg["ask"]) if q > 0 else F(bid)
        natural += q * 100 * side
    if shares:
        natural += shares * F(MARKET[symbol]["ask" if shares > 0 else "bid"])
    mid = -cost / per
    limit = stated.get("limit")
    entry = mid if limit is None else F(limit)
    out |= {
        "units": units,
        "per": per,
        "mid": float(mid),
        "natural": float(-natural / per),
        "limit": limit,
    }
    if limit is not None:
        out["pnl"] = float((entry - mid) * per)

    # Greeks of the whole position, at the three instants.
    if no_bid is None:
        totals: dict[str, list[list[float]]] = {name: [] for name in GREEKS}
        for seconds in INSTANTS:
            sums = {name: [mp.mpf(0), mp.mpf(0)] for name in GREEKS}
            for q, e, strike, right in legs:
                values = [row_values(e, strike, right, seconds, f) for f in e.forwards(seconds)]
                for greek in GREEKS:
                    scaled = sorted(q * 100 * v[greek] for v in values)
                    sums[greek][0] += scaled[0]  # the lowest and the highest that the legs
                    sums[greek][1] += scaled[1]  # can sum to, whatever forward each is on
            if shares:
                sums["delta"][0] += shares
                sums["delta"][1] += shares
            for greek in GREEKS:
                totals[greek].append(pair(*sums[greek]))
        out["greeks"] = totals

    # The stock's dividends: those of the schedule of the last expiration; the payoff has those
    # up to the first.
    paid = schedule(symbol, last.day) if shares else []
    out["dividends"] = [{"ex_date": ex.isoformat(), "cash": cash} for ex, cash in paid]
    horizon_cash = mp.fsum(F(cash) for ex, cash in paid if ex <= first.day)

    ivs: dict[tuple[str, float, str, float], Num] = {}

    def later(e: Expiration, leg: tuple[float, str], x: Num, passed: Num, times: Times) -> Num:
        """A contract's value at a price and a time in years from now, with its IV kept. The
        IV is the one of an instant, the time left and the discount factor of another: the
        chain computes a contract every 30 s and its clock at every flush."""
        strike, right = leg
        iv_s, clock_s = times
        if (e.key, strike, right, iv_s) not in ivs:
            tau, _, df = e.clock(iv_s)
            ivs[e.key, strike, right, iv_s] = implied(
                e.mid(strike, right), e.forward, F(strike), tau, df, right == "call"
            )
        sigma = ivs[e.key, strike, right, iv_s]
        tau, rate, _ = e.clock(clock_s)
        left = tau - passed
        if e.kind == "index":
            forward = x * mp.exp(mp.log(e.forward / e.spot) / tau * left)
        else:
            forward = (x - e.pv(rate, passed)) * mp.exp(rate * left)
        return mp.exp(-rate * left) * black(forward, F(strike), sigma, left, right == "call")

    def at_horizon(x: Num, times: Times = (0, 0)) -> Num:
        """The P/L of the whole ticket at the settlement of the first expiration."""
        total = (entry - mid) * per
        for (q, e, strike, right), mark in zip(legs, marks, strict=True):
            if e is first:
                worth = (
                    max(x - strike, mp.mpf(0)) if right == "call" else max(strike - x, mp.mpf(0))
                )
            else:
                worth = later(e, (strike, right), x, first.clock(times[1])[0], times)
            total += q * 100 * (worth - mark)
        return total + shares * (x + horizon_cash - spot)

    kinks = [F(strike) for _, e, strike, _ in legs if e is first]
    payoff: dict[str, Any] = {"horizon": first.key, "exact": not several}
    if not several:
        line = Line(kinks, at_horizon)
        ends = [at_a for _, _, at_a, _ in line.pieces]
        slope = line.pieces[-1][3]
        payoff |= {
            "max_profit": None if slope > 0 else float(max(ends)),
            "max_loss": None if slope < 0 else float(min(ends)),
            "profit_unlimited": bool(slope > 0),
            "loss_unlimited": bool(slope < 0),
            "breakevens": [float(z) for z in line.zeros()],
            "at_zero": float(at_horizon(mp.mpf(0))),
        }
    else:
        # A later leg makes the line a curve. The application scans from zero to three times
        # the larger of the price and the highest strike (requirements, the ticket package).
        top = 3 * max(spot, max(F(strike) for _, _, strike, _ in legs))
        scan = [top * i / 3000 for i in range(3001)]

        def figures(times: Times) -> dict[str, Any]:
            values = [at_horizon(x, times) for x in scan]
            best = max(range(len(scan)), key=lambda i: values[i])
            assert kinks and abs(scan[best] - kinks[0]) <= top / 3000, "the peak is at the strike"
            zeros = [
                mp.findroot(
                    lambda x: at_horizon(x, times),
                    (scan[i], scan[i + 1]),
                    solver="illinois",
                    tol=F(10) ** -30,
                )
                for i in range(len(scan) - 1)
                if (values[i] <= 0) != (values[i + 1] <= 0)
            ]
            return {
                "max_profit": float(at_horizon(kinks[0], times)),
                "max_loss": float(min(values)),
                "breakevens": [float(z) for z in zeros],
                # Dollars a point at each breakeven: what an error of the value does there.
                "slopes": [float(mp.diff(lambda x: at_horizon(x, times), z)) for z in zeros],
                "at_zero": float(at_horizon(mp.mpf(0), times)),
            }

        payoff |= {
            "profit_unlimited": False,
            "loss_unlimited": False,
            "scan_top": float(top),
            "max_profit_at": float(kinks[0]),
            # [the IV of 0 s: the clock of 0 s, of 600 s], [the IV of 600 s: the same]
            "corners": [[figures((iv_s, clock_s)) for clock_s in CORNERS] for iv_s in CORNERS],
        }
    out["payoff"] = payoff

    # The grid: evenly spaced instants from now to the horizon, evenly spaced prices; cents.
    if "grid" in stated:
        asked = stated["grid"]
        prices = [
            F(asked["low"]) + (F(asked["high"]) - F(asked["low"])) * i / (asked["prices"] - 1)
            for i in range(asked["prices"])
        ]

        def table_at(times: Times) -> list[list[float]]:
            reach = first.clock(times[1])[0]
            table = []
            for j in range(asked["dates"]):
                passed = reach * j / (asked["dates"] - 1)
                when = AT + timedelta(seconds=float((years(times[1]) + passed) * YEAR_S))
                day = when.astimezone(NY).date()
                edge = min(abs((day - ex).days) for ex, _ in paid) if paid else 9
                assert edge >= 2, (name, "an instant of the grid within a day of an ex-date")
                cash = mp.fsum(F(c) for ex, c in paid if ex <= day)
                row = []
                for x in prices:
                    total = (entry - mid) * per + shares * (x + cash - spot)
                    for (q, e, strike, right), mark in zip(legs, marks, strict=True):
                        if j == asked["dates"] - 1 and e is first:
                            worth = (
                                max(x - strike, mp.mpf(0))
                                if right == "call"
                                else max(strike - x, mp.mpf(0))
                            )
                        else:
                            worth = later(e, (strike, right), x, passed, times)
                        total += q * 100 * (worth - mark)
                    row.append(float(total))
                table.append(row)
            return table

        out["grid"] = {
            "request": asked,
            "prices": [float(x) for x in prices],
            # [the IV of 0 s: the clock of 0 s, of 600 s], [the IV of 600 s: the same]
            "corners": [[table_at((iv_s, clock_s)) for clock_s in CORNERS] for iv_s in CORNERS],
            # Both instants in the middle: what a reading between the corners misses.
            "centre": table_at((INSTANTS[1], INSTANTS[1])),
        }

    # The numbers of the fitted smile, at the first expiration.
    wants_implied = name in ("T1", "T4", "T6")
    if wants_implied:
        line = Line(kinks, at_horizon)

        def numbers(smile_of: Callable[[Expiration], Smile]) -> dict[str, Num]:
            smile = smile_of(first)
            found = {
                "pop": 100 * line.pop(smile),
                # The mean of the P/L at the expiration: nothing carried, nothing discounted.
                "expected_pl": line.expected(smile),
                "cvar": line.cvar(smile, F(TAIL)),
            }
            levels = [("strike", F(strike), e) for q, e, strike, _ in legs if q < 0]
            levels += [("breakeven", z, first) for z in line.zeros()]
            for i, (kind, level, e) in enumerate(levels):
                read = smile_of(e)
                found[f"below_{i}_{kind}"] = 100 * read.below(level)
                found[f"touch_{i}_{kind}"] = 100 * touch(
                    level, read.iv(level), spot, read.forward, read.tau
                )
                found[f"level_{i}"] = level
            return found

        def corners(lags: Sequence[int]) -> dict[str, list[list[float]]]:
            table: dict[str, list[float]] = {}
            for fit_s in (INSTANTS[0], INSTANTS[-1]):
                for lag_s in lags:
                    found = numbers(lambda e, f=fit_s, g=lag_s: book.read(e, f, g))
                    for key, value in found.items():
                        table.setdefault(key, []).append(float(value))
            # [fit at 0: lag a, lag b], [fit at 600: lag a, lag b]
            return {key: [values[:2], values[2:]] for key, values in table.items()}

        implied_out: dict[str, Any] = {"corners": corners(LAGS)}
        middle = numbers(lambda e: book.read(e, INSTANTS[1], LAGS[1] / 2))
        implied_out["centre"] = {key: float(value) for key, value in middle.items()}
        base = numbers(lambda e: book.read(e, 0, 0))
        moves: dict[str, Num] = {key: mp.mpf(0) for key in base}
        for shape in SHAPES:
            moved = numbers(lambda e, s=shape: book.read(e, 0, 0, s))
            for key in base:
                moves[key] = max(moves[key], abs(moved[key] - base[key]))
        implied_out["per_bump"] = {key: float(v) for key, v in moves.items()}
        if name == "T1":
            implied_out["old_corners"] = corners(OLD_LAGS)
        out["implied"] = implied_out

    # P(below) over prices, at the expiration and at earlier dates.
    if "below" in stated:
        asked = stated["below"]
        target = first if name == "T1" else legs[0][1]
        prices = [
            F(asked["low"]) + (F(asked["high"]) - F(asked["low"])) * i / (asked["prices"] - 1)
            for i in range(asked["prices"])
        ]

        def columns(fit_s: float, lag_s: float, shape: str | None = None) -> list[list[Num]]:
            now_s = fit_s + lag_s
            reach = target.clock(now_s)[0]
            found = []
            # The route's columns are evenly spaced instants from now to the settlement, the
            # first of them now (the API's own axis). Now has no distribution: it is left out.
            for j in range(1, asked["dates"]):
                ahead = reach * j / (asked["dates"] - 1)
                smile = dated(book, symbol, target, fit_s, lag_s, ahead, shape)
                found.append([100 * smile.below(x) for x in prices])
            return found

        table = [[columns(f, g) for g in LAGS] for f in (INSTANTS[0], INSTANTS[-1])]
        base_columns = columns(0, 0)
        widest = [[mp.mpf(0)] * len(prices) for _ in base_columns]
        for shape in SHAPES:
            moved_columns = columns(0, 0, shape)
            for j, column in enumerate(moved_columns):
                for i, value in enumerate(column):
                    widest[j][i] = max(widest[j][i], abs(value - base_columns[j][i]))
        out["below"] = {
            "request": asked,
            "expiration": target.key,
            "prices": [float(x) for x in prices],
            "fractions": [j / (asked["dates"] - 1) for j in range(1, asked["dates"])],
            "corners": [
                [[[float(v) for v in col] for col in cols] for cols in row] for row in table
            ],  # fmt: skip
            "per_bump": [[float(v) for v in col] for col in widest],
        }

    # Early assignment, for each option that is short and in the money.
    flags = []
    for (q, e, strike, right), mark in zip(legs, marks, strict=True):
        if q >= 0 or e.kind == "index":
            continue
        if right == "call":
            exercise = spot - F(strike)
            stakes = [F(e.dividends[0][1]) if e.dividends else mp.mpf(0)] * len(INSTANTS)
        else:
            exercise = F(strike) - spot
            stakes = [F(strike) * (1 - e.clock(s)[2]) for s in INSTANTS]
        stake = stakes[0]
        if exercise <= 0:
            state = "low"
        else:
            time_value = mark - exercise
            state = "high" if time_value < stake else "watch" if time_value < 2 * stake else "low"
        flags.append(
            {
                "expiration": e.key,
                "strike": strike,
                "right": right,
                "contracts": -q,
                "state": state,
                # Out of the money nothing is at stake, and no dollars are stated.
                "dollars": None if exercise <= 0 else [float(value * 100 * -q) for value in stakes],
                "time_value": float(mark - max(exercise, mp.mpf(0))),
            }
        )
    out["assignment"] = flags
    return out


def dated(
    book: Book,
    symbol: str,
    target: Expiration,
    fit_s: float,
    lag_s: float,
    ahead: Num,
    shape: str | None,
) -> Smile:
    """The smile at a date ``ahead`` years after the reading (requirements, the surface
    package): before the first expiration its IV is kept at the same forward moneyness; between
    two expirations total variance is linear in time at fixed forward moneyness; at an
    expiration it is its own."""
    now_s = fit_s + lag_s
    listed = [e for e in book.expirations.values() if e.symbol == symbol]
    reads = [book.read(e, fit_s, lag_s, shape) for e in listed]
    taus = [e.clock(now_s)[0] for e in listed]
    spot = spot_of(symbol)
    if abs(ahead - target.clock(now_s)[0]) < F("1e-25"):
        return reads[listed.index(target)]
    if listed[0].kind == "index":
        # Merton 1973: the market's own forward to the date, at the curve's rate of the date.
        forward = spot * mp.exp((zero_rate(ahead) - F(MARKET[symbol]["yield"])) * ahead)
    else:
        # The model forward to the date: the dividends that go ex up to its day.
        when = AT + timedelta(seconds=float((years(now_s) + ahead) * YEAR_S))
        day = when.astimezone(NY).date()
        rate = zero_rate(ahead)
        pv = mp.fsum(
            F(cash) * mp.exp(-rate * dividend_years(ex)) for ex, cash in schedule(symbol, day)
        )
        forward = (spot - pv) * mp.exp(rate * ahead)
    if ahead <= taus[0]:
        first = reads[0]
        return Smile(forward, ahead, lambda k: first.w(k) / first.tau * ahead)
    after = next((i for i in range(len(listed) - 1) if taus[i] < ahead <= taus[i + 1]), None)
    assert after is not None, "a date after the last expiration"
    a, b = reads[after], reads[after + 1]
    share = (ahead - taus[after]) / (taus[after + 1] - taus[after])
    return Smile(forward, ahead, lambda k: a.w(k) + (b.w(k) - a.w(k)) * share)


# --- the curve from quoted yields ------------------------------------------------------------


def fred_curve() -> dict[str, Any]:
    """Quoted yields as continuous rates per 365-day year."""
    found = {}
    for series, percent in FRED["percent"].items():
        y, days = F(percent) / 100, F(FRED["tenor_days"][series])
        if series == "SOFR":
            # Overnight, act/360, compounded daily: a day grows by 1 + y / 360.
            rate = 365 * mp.log(1 + y / 360)
        elif series == "DTB3":
            # A bill on the bank-discount basis, act/360: the price is 1 - d n / 360.
            rate = -mp.log(1 - y * days / 360) * 365 / days
        elif series == "DGS1":
            # Bond-equivalent, semiannual: a year grows by (1 + y / 2)^2.
            rate = 2 * mp.log(1 + y / 2)
        else:
            # A bill's investment yield, simple act/365 over the tenor: 1 + y n / 365.
            rate = mp.log(1 + y * days / 365) * 365 / days
        found[series] = {"days": float(days), "rate": float(rate)}
    return {"inputs": FRED, "knots": found}


# --- checks of the market itself -------------------------------------------------------------


def check(book: Book) -> dict[str, Any]:
    """The market must be free of arbitrage and must give the application's fit what it asks."""
    facts: dict[str, Any] = {}
    for e in book.expirations.values():
        tau, _, _ = e.clock(0)
        edge = max(abs(mp.log(F(k) / e.forward)) for k in e.strikes) * F("1.5")
        lowest = mp.inf
        for i in range(-60, 61):
            k = edge * i / 60
            w, w1, w2 = e.w(k), mp.diff(e.w, k), mp.diff(e.w, k, 2)
            # Gatheral 2004: no butterfly arbitrage where g(k) >= 0.
            g = (1 - k * w1 / (2 * w)) ** 2 - w1**2 / 4 * (1 / w + F("0.25")) + w2 / 2
            lowest = min(lowest, g)
        assert lowest > 0, (e.key, "butterfly arbitrage", lowest)
        deltas = {}
        for right in ("call", "put"):
            count = 0
            for k in e.strikes:
                sigma = e.given_iv(F(k), e.forward, tau)
                d1 = mp.log(e.forward / F(k)) / (sigma * mp.sqrt(tau)) + sigma * mp.sqrt(tau) / 2
                delta = N(d1) if right == "call" else N(-d1)
                count += F("0.02") < delta < F("0.25")
            assert count >= 2, (e.key, right, "fewer than two strikes between 0.02 and 0.25 delta")
            deltas[right] = int(count)
        facts[e.key] = {"least_g": float(lowest), "wing_strikes": deltas}
    for symbol in MARKET:
        listed = [e for e in book.expirations.values() if e.symbol == symbol]
        for a, b in zip(listed, listed[1:], strict=False):
            for i in range(-40, 41):
                k = F("0.4") * i / 40
                assert b.w(k) > a.w(k), (a.key, b.key, "the slices cross", float(k))
    return facts


def build() -> dict[str, Any]:
    book = Book()
    facts = check(book)
    source = Path(__file__).read_bytes()
    market: dict[str, Any] = {
        "at": AT.isoformat(),
        "instants_s": list(INSTANTS),
        "between_s": BETWEEN,
        "lags_s": list(LAGS),
        "old_lags_s": list(OLD_LAGS),
        "bump": BUMP,
        "tail": TAIL,
        "curve": {"days": [d for d, _ in CURVE], "rates": [r for _, r in CURVE]},
        "underlyings": {},
    }
    for symbol, underlying in MARKET.items():
        entry = {key: value for key, value in underlying.items() if key != "expirations"}
        entry["price"] = float(spot_of(symbol))
        entry["expirations"] = [
            {**listed, "key": f"{listed['root']}:{listed['date']}"}
            for listed in underlying["expirations"]
        ]
        market["underlyings"][symbol] = entry
    return {
        "meta": {
            "generator": "tools/reference_market.py",
            "sha256": hashlib.sha256(source).hexdigest(),
            "mpmath": mp.__version__,
            "digits": mp.mp.dps,
            "python": platform.python_version(),
            "note": "Made-up numbers and what follows from them. No market data (GEN-07).",
        },
        "conventions": CONVENTIONS,
        "market": market,
        "checks": facts,
        "chain": {key: chain_of(e) for key, e in book.expirations.items()},
        "tickets": {name: ticket_of(book, name) for name in TICKETS},
        "fred": fred_curve(),
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n", maxsplit=1)[0])
    here = Path(__file__).resolve().parent.parent
    parser.add_argument("--out", type=Path, default=here / "tests" / "reference" / "market.json")
    args = parser.parse_args(argv)
    found = build()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(found, indent=1, allow_nan=False) + "\n", encoding="utf-8")
    print(f"wrote {args.out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
