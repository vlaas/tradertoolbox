"""A ticket's value over price and date: the P/L grid, and the payoff at the first expiry
(PRC-08, PRC-09, PRB-12; stock and held legs for WB-13 to WB-15).

New in WP-1.3 (2026-11-28); the rules were proposed that day (requirements, section 3, "The
ticket package"). The breakeven rule and the rule for "unlimited" are those of `tt`'s scalar
payoff functions (`tt_capture.py`: `breakevens`, `payoff_extremes`) and of the workbench mock-up;
none of their code is here. `tt` is not a git repository, so there is no commit to name.

**Legs.** One entry per leg in every array of :class:`Legs`. The quantity is signed: positive
bought, negative sold; contracts for an option and shares for stock. A held leg is a leg like any
other: its ``entry`` is its purchase price, or today's price when its profit counts from now.

**The value of an option at another price and date** is Black-76 on the forward that its
expiration would then have, at the contract's own IV (sticky strike; product definition 11.1):

- an index pays in proportion to its level, so its forward is the price times a carry factor
  that shrinks with the time left: ``F = x c^(rem/tau)``, ``c = F0 / S0`` (as ``carry.py``);
- a stock or an ETF pays cash: ``F = (x - PV(t)) e^(r rem)``. Today's PV is the one that the
  forward implies, ``S0 - F0 DF`` (``carry.implied_pv``, as the chain's Greeks take it). Of it,
  the share that is still unpaid at t follows the dividend schedule; without a schedule it falls
  in a line to nothing at the settlement.

**Stock is paid its dividends** (decided 2026-12-05, owner; WP-1.5R). The value of a share at a
date is the price and the cash of every dividend of its row of the schedule that went ex after
today and up to that date, at its face value, no interest. The forward has those dividends taken
out, and so has every distribution of the price that is read from the options; until then a
stock leg was charged the fall of the price on the ex-date and not paid the cash, which cost a
covered call across one dividend of 1.80 some points of its probability of profit. Short stock
owes them: the quantity is signed.

So the column of today at today's price is each contract's price at its IV, and its slope is the
spot delta of ``escrowed.py`` or ``carry.py``. From its settlement instant on an option is worth
its intrinsic value at the price of the underlying.

**What-if** (PRB-12): ``shift`` is added to each contract's IV, one number or one per leg. A
shifted IV is floored at :data:`SIGMA_FLOOR` (:func:`shifted`), and :func:`held` says of which
legs: a leg that is held is not valued with the shift that was asked (WP-1.7R, part 2).

**The payoff** (PRC-08) is the P/L at the horizon, the first settlement among the option legs,
without a shift. With one expiration it is a broken line and every figure is exact. With later
legs it is a curve of the model above: breakevens and extremes are found on a scan from zero to
``reach`` times the larger of the spot and the highest strike, refined once, and are values of a
model, not bounds (``exact`` is false).

- Profit or loss is unlimited when the P/L rises or falls without end as the price rises: the
  shares and the calls (times their multiplier) do not sum to zero. Towards a price of zero
  nothing is unlimited; ``at_zero`` is the value there.
- A breakeven is a price at which the ticket passes between profit and no profit.
- **A profit is a P/L above the line's own threshold** (:attr:`Line.zero`; decided 2026-12-14,
  WP-1.7R, part 1a): :data:`PROFIT_REL` of the gross dollars of the line's terms, the limit's
  dollars and each leg's size times its entry and its largest value on the line. The P/L of a
  flat piece that lies on zero is computed, and its rounding grows with the size of the ticket:
  1.86e-9 dollars for ten index butterflies typed at a net price of 0, above the 1e-9 dollars
  that was the threshold at every size. The scan, the figures and the breakevens here and the
  probability of profit (``s3t.pricing.implied``) read the one threshold, through
  :func:`in_profit` where they read points. The rounding seen is 1.4e-16 of the gross at the
  most, and a cent a share of one unit at a price of 6,000 is about 4e-7 of it.

Units are raw (PRC-04): prices per share, sigma per square root of a year, times in years. The
P/L is in dollars, because the multiplier is in the legs. European exercise only (PRC-10).
"""

import math
from typing import NamedTuple

import numpy as np

from s3t.pricing.black76 import black_price
from s3t.pricing.bsm import _MIN_T

SIGMA_FLOOR = 0.01  # a shifted IV does not go below one volatility point
REACH = 3.0  # the scan of a curve ends at this multiple of the larger of spot and highest strike
SCAN = 600  # steps of the scan
FINE = 64  # steps of the second scan inside one step of the first
PROFIT_TOL = 1e-9
"""Dollars. The threshold of a profit of a line that names none: one written by hand, of small
numbers. A line that :func:`line` makes carries its own (:attr:`Line.zero`)."""
PROFIT_REL = 1e-12
"""Of the gross dollars of a line's terms: a P/L above that is a profit (the module's header)."""
_TINY = 1e-12  # a forward does not go below it: the price of the underlying stays above its PV


class Legs(NamedTuple):
    """The legs of a ticket."""

    quantity: np.ndarray
    """Signed: contracts of an option, shares of stock."""
    multiplier: np.ndarray
    """Shares per contract; 1 for stock."""
    stock: np.ndarray
    """True for a stock leg. The fields below it that describe an option are not read then."""
    strike: np.ndarray
    is_call: np.ndarray
    sigma: np.ndarray
    """The contract's IV."""
    entry: np.ndarray
    """Per share: the price the P/L of the leg counts from."""


class Carry(NamedTuple):
    """Today's pricing facts of each leg's expiration, one entry per leg. A stock leg reads
    its row of the dividends and nothing else."""

    spot: float
    """The price of the underlying now."""
    tau: np.ndarray
    """Years from now to the settlement instant."""
    df: np.ndarray
    """The discount factor to it."""
    forward: np.ndarray
    """The forward of the expiration now."""
    proportional: np.ndarray
    """True for an index: its forward moves in proportion to its level."""
    ex_time: np.ndarray | None = None
    """Legs by dividends: years from now to each ex-date of the leg's schedule. Of a stock leg:
    the dividends its shares are paid, and one that is not ahead (zero or less) is not."""
    ex_amount: np.ndarray | None = None
    """Legs by dividends: the cash per share; zero where a row has fewer dividends."""


class Payoff(NamedTuple):
    horizon: float
    """Years from now to the first settlement among the option legs; NaN without one."""
    exact: bool
    """Every option leg settles at the horizon: the figures are those of a broken line."""
    max_profit: float
    """Dollars: the largest P/L; ``inf`` when unlimited."""
    max_loss: float
    """Dollars: the least P/L, negative for a loss; ``-inf`` when unlimited."""
    profit_unlimited: bool
    loss_unlimited: bool
    breakevens: tuple[float, ...]
    """Prices of the underlying, rising."""
    at_zero: float
    """Dollars: the P/L at a price of zero."""


def _columns(legs: Legs) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    quantity = np.asarray(legs.quantity, dtype=np.float64)
    multiplier = np.asarray(legs.multiplier, dtype=np.float64)
    return quantity, multiplier, np.asarray(legs.stock, dtype=bool)


def shifted(sigma: np.ndarray, moved: np.ndarray) -> np.ndarray:
    """An IV with its what-if shift (PRB-12): the two added, and not below :data:`SIGMA_FLOOR`.
    An IV without a shift is left as it is, also below the floor. **The one place of the
    floor's rule,** with :func:`held` below it."""
    return np.where(moved != 0.0, np.maximum(sigma + moved, SIGMA_FLOOR), sigma)


def held(legs: Legs, shift: float | np.ndarray = 0.0) -> np.ndarray:
    """Per leg: whether :func:`shifted` holds its IV at the floor, so that it is valued with
    another shift than the one asked. An IV that the shift takes to the floor itself is not
    held. False for stock, and without a shift."""
    _, _, stock = _columns(legs)
    n = stock.shape[0]
    option = ~stock
    sigma = np.asarray(legs.sigma, dtype=np.float64)[option]
    moved = np.broadcast_to(np.asarray(shift, dtype=np.float64), (n,))[option]
    out = np.zeros(n, dtype=bool)
    out[option] = (moved != 0.0) & (sigma + moved < SIGMA_FLOOR)
    return out


def values(legs: Legs, carry: Carry, times, prices, shift: float | np.ndarray = 0.0) -> np.ndarray:
    """The value per share of every leg at every date and price: legs by dates by prices.
    ``times`` are years from now, ``prices`` those of the underlying. ``shift`` is added to the
    IV, one number or one per leg."""
    quantity, _, stock = _columns(legs)
    n = quantity.shape[0]
    times = np.atleast_1d(np.asarray(times, dtype=np.float64))
    prices = np.atleast_1d(np.asarray(prices, dtype=np.float64))
    out = np.empty((n, times.size, prices.size))
    out[stock] = prices
    if stock.any() and carry.ex_time is not None and carry.ex_amount is not None:
        # The shares have been paid the dividends that went ex by then.
        ex = np.asarray(carry.ex_time, dtype=np.float64)[stock][:, None, :]
        cash = np.asarray(carry.ex_amount, dtype=np.float64)[stock][:, None, :]
        paid = (cash * ((ex > 0.0) & (ex <= times[None, :, None]))).sum(axis=2)  # legs by dates
        out[stock] = prices[None, None, :] + paid[:, :, None]
    opt = np.flatnonzero(~stock)
    if not opt.size:
        return out

    strike = np.asarray(legs.strike, dtype=np.float64)[opt]
    is_call = np.asarray(legs.is_call, dtype=bool)[opt]
    sigma = np.asarray(legs.sigma, dtype=np.float64)[opt]
    moved = np.broadcast_to(np.asarray(shift, dtype=np.float64), (n,))[opt]
    sigma = shifted(sigma, moved)

    tau = np.asarray(carry.tau, dtype=np.float64)[opt]
    df = np.asarray(carry.df, dtype=np.float64)[opt]
    forward = np.asarray(carry.forward, dtype=np.float64)[opt]
    proportional = np.asarray(carry.proportional, dtype=bool)[opt]
    spot = float(carry.spot)

    whole = np.maximum(tau, _MIN_T)
    rate = -np.log(df) / whole
    rem = tau[:, None] - times[None, :]  # legs by dates
    left = np.maximum(rem, 0.0)
    part = np.clip(rem / whole[:, None], 0.0, 1.0)
    df_left = np.exp(-rate[:, None] * left)

    # An index: the carry factor of the time that is left.
    with np.errstate(divide="ignore", invalid="ignore"):
        growth_index = np.exp(np.log(forward / spot)[:, None] * part)
    # A stock or an ETF: the cash dividends that are not paid yet.
    if carry.ex_time is None or carry.ex_amount is None:
        unpaid = part
    else:
        ex_time = np.asarray(carry.ex_time, dtype=np.float64)[opt]
        worth = np.asarray(carry.ex_amount, dtype=np.float64)[opt] * np.exp(
            -rate[:, None] * np.where(np.isfinite(ex_time), ex_time, 0.0)
        )
        total = worth.sum(axis=1)
        later = ex_time[:, None, :] > times[None, :, None]  # legs by dates by dividends
        with np.errstate(divide="ignore", invalid="ignore"):
            share = (worth[:, None, :] * later).sum(axis=2) / total[:, None]
        unpaid = np.where(total[:, None] > 0.0, share, part)
    pv = (spot - forward * df)[:, None] * np.exp(rate[:, None] * times[None, :]) * unpaid
    growth = np.where(proportional[:, None], growth_index, np.exp(rate[:, None] * left))
    pv = np.where(proportional[:, None], 0.0, pv)

    x = prices[None, None, :]
    at = np.maximum((x - pv[:, :, None]) * growth[:, :, None], _TINY)
    k, call = strike[:, None, None], is_call[:, None, None]
    model = black_price(at, k, left[:, :, None], df_left[:, :, None], sigma[:, None, None], call)
    intrinsic = np.maximum(np.where(call, x - k, k - x), 0.0)
    out[opt] = np.where(rem[:, :, None] > 0.0, model, intrinsic)
    return out


def pnl_grid(
    legs: Legs,
    carry: Carry,
    times,
    prices,
    shift: float | np.ndarray = 0.0,
    adjust: float = 0.0,
) -> np.ndarray:
    """The P/L of the ticket in dollars at every date and price: dates by prices (PRC-09).
    ``adjust`` is added everywhere: the dollars by which the entry differs from the legs' own
    entries (an entered limit price, WB-12)."""
    quantity, multiplier, _ = _columns(legs)
    worth = values(legs, carry, times, prices, shift)
    entry = np.asarray(legs.entry, dtype=np.float64)
    size = (quantity * multiplier)[:, None, None]
    return adjust + np.sum(size * (worth - entry[:, None, None]), axis=0)


class Line(NamedTuple):
    """The P/L at the horizon as a broken line through points, for whoever sums over it
    (``s3t.pricing.implied``). With one expiration the line is the payoff itself; with later
    legs it runs through the points of the scan and its refinements, a curve between them."""

    xs: np.ndarray
    """Prices of the underlying, rising, the first one zero."""
    ys: np.ndarray
    """Dollars: the P/L at each."""
    up: float
    """Dollars per unit of price above the last point. With later legs the slope the curve
    comes to far above every strike."""
    exact: bool
    horizon: float
    """As :class:`Payoff`."""
    zero: float = PROFIT_TOL
    """Dollars: a P/L above it is a profit, one at or below it is none (the module's header)."""


def _profit(pnl, zero: float):
    """Whether a P/L is a profit: above the threshold, and none at it or below. **The one
    place of this comparison:** the scan, the figures and the breakevens come through here,
    and the probability of profit is that of the rest (``s3t.pricing.implied.prob_profit``)."""
    return pnl > zero


def in_profit(found: Line) -> np.ndarray:
    """Whether the P/L at each point of the line is a profit."""
    return _profit(np.asarray(found.ys, dtype=np.float64), found.zero)


def _zero(legs: Legs, carry: Carry, adjust: float, at: float, xs: np.ndarray) -> float:
    """The threshold of a profit of the line through these prices: :data:`PROFIT_REL` of the
    gross dollars of its terms. A value of an option is largest at an end of the prices, so
    points that are put between them later change nothing."""
    quantity, multiplier, _ = _columns(legs)
    worth = np.abs(values(legs, carry, [at], xs, 0.0)[:, 0, :]).max(axis=1)
    entry = np.abs(np.asarray(legs.entry, dtype=np.float64))
    gross = abs(adjust) + float(np.sum(np.abs(quantity * multiplier) * (entry + worth)))
    return PROFIT_REL * gross if math.isfinite(gross) else PROFIT_TOL


def line(legs: Legs, carry: Carry, adjust: float = 0.0, *, reach: float = REACH) -> Line:
    """The P/L at the first expiry as a broken line. ``adjust`` as in :func:`pnl_grid`."""
    quantity, multiplier, stock = _columns(legs)
    option = ~stock
    size = quantity * multiplier
    is_call = np.asarray(legs.is_call, dtype=bool)
    up = float(np.sum(size[stock | (option & is_call)]))  # the slope above every strike

    if option.any():
        tau = np.asarray(carry.tau, dtype=np.float64)[option]
        horizon = float(np.min(tau))
        exact = bool(np.all(tau <= horizon))
        strikes = np.unique(np.asarray(legs.strike, dtype=np.float64)[option])
    else:
        horizon, exact, strikes = math.nan, True, np.empty(0)
    at = 0.0 if math.isnan(horizon) else horizon

    def pnl(x: np.ndarray) -> np.ndarray:
        return pnl_grid(legs, carry, [at], x, 0.0, adjust)[0]

    if exact:
        xs = np.concatenate(([0.0], strikes))
        return Line(xs, pnl(xs), up, exact, horizon, _zero(legs, carry, adjust, at, xs))
    top = reach * max(float(carry.spot), float(strikes[-1]))
    xs = np.unique(np.concatenate((np.linspace(0.0, top, SCAN + 1), strikes[strikes < top])))
    ys = pnl(xs)
    zero = _zero(legs, carry, adjust, at, xs)
    profit = _profit(ys, zero)
    steps = set(np.flatnonzero(profit[:-1] != profit[1:]).tolist())
    for i in (int(np.argmax(ys)), int(np.argmin(ys))):
        steps |= {j for j in (i - 1, i) if 0 <= j < xs.size - 1}
    order = sorted(steps)
    if order:
        fine = np.linspace(xs[order], xs[np.array(order) + 1], FINE + 1, axis=1)[:, 1:-1].ravel()
        xs = np.concatenate((xs, fine))
        ys = np.concatenate((ys, pnl(fine)))
        xs, first = np.unique(xs, return_index=True)
        ys = ys[first]
    return Line(xs, ys, up, exact, horizon, zero)


def payoff(legs: Legs, carry: Carry, adjust: float = 0.0, *, reach: float = REACH) -> Payoff:
    """The payoff at the first expiry: breakevens, maximum profit and loss, the unlimited flags
    (PRC-08). ``adjust`` as in :func:`pnl_grid`."""
    return figures(line(legs, carry, adjust, reach=reach))


def figures(found: Line) -> Payoff:
    """The payoff's figures from its line."""
    xs, ys, up = found.xs, found.ys, found.up
    roots = _crossings(xs, ys, found.zero)
    if found.exact:
        last = float(ys[-1])
        if up != 0.0 and _profit(last, found.zero) != (up > 0.0):  # it crosses above the last kink
            roots.append(max(float(xs[-1]), float(xs[-1]) - last / up))
    return Payoff(
        horizon=found.horizon,
        exact=found.exact,
        max_profit=math.inf if up > 0.0 else float(np.max(ys)),
        max_loss=-math.inf if up < 0.0 else float(np.min(ys)),
        profit_unlimited=up > 0.0,
        loss_unlimited=up < 0.0,
        breakevens=tuple(float(r) for r in np.unique(np.round(np.array(roots), 9))),
        at_zero=float(ys[0]),
    )


def _crossings(xs: np.ndarray, ys: np.ndarray, zero: float) -> list[float]:
    """Where a broken line through these points passes between profit and no profit: a P/L
    above ``zero`` and one at or below it."""
    profit = _profit(ys, zero)
    found: list[float] = []
    for i in np.flatnonzero(profit[:-1] != profit[1:]).tolist():
        a, b, fa, fb = float(xs[i]), float(xs[i + 1]), float(ys[i]), float(ys[i + 1])
        found.append(min(max(a + (b - a) * fa / (fa - fb), a), b))
    return found
