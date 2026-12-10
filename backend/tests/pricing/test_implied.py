"""The market-implied numbers of a ticket at one date (WP-1.4, part 2): every sum of
`s3t.pricing.implied` against something the module did not produce.

- An independent integration: the density by second differences of Black prices that this file
  computes itself, from its own formulas of the smiles, summed on a dense grid of prices.
- The option prices themselves: the expectation of a line is its value at zero, its slope times
  the forward, and each change of slope times a call (static replication), with this file's
  own Black formula at the smile's IV. A call's payoff alone gives its Black price.
- The closed form for a flat smile: the lognormal's own formulas, written out here.
- A forward that carries a dividend yield at a rate that is not the default: quotes made by the
  BSM reference with a yield, fitted, and the sums against BSM again.
- Touch against a seeded simulation of its own.
"""

import math

import numpy as np
import pytest
from hypothesis import example, given, settings
from hypothesis import strategies as st
from scipy.special import ndtr, ndtri

from s3t.pricing import implied
from s3t.pricing.black76 import black_price
from s3t.pricing.bsm import bsm_price
from s3t.pricing.payoff import Carry, Legs, Line
from s3t.pricing.payoff import line as payoff_line
from s3t.pricing.surface import OK, SSVI, SVI, Marginal, Slice, SliceInput, fit_surface

F0 = 412.0
MULT = 100.0


# --- this file's own smiles and prices -------------------------------------------------------


def svi_w(x, tau, k):
    """Raw SVI in annualized parameters, as the fit keeps them."""
    a, b, rho, m, sigma = x
    return tau * (a + b * (rho * (k - m) + np.sqrt((k - m) ** 2 + sigma**2)))


def ssvi_w(theta, shape, k):
    rho, eta, gamma = shape
    phi = eta / (theta**gamma * (1 + theta) ** (1 - gamma))
    return theta / 2 * (1 + rho * phi * k + np.sqrt((phi * k + rho) ** 2 + 1 - rho**2))


def own_call(forward, strike, w):
    """Undiscounted Black call at a total variance."""
    sw = np.sqrt(w)
    d1 = np.log(forward / strike) / sw + sw / 2
    return forward * ndtr(d1) - strike * ndtr(d1 - sw)


def a_slice(key: str, tau: float, forward: float, **smile) -> Slice:
    fields = dict(
        key=key, tau=tau, df=1.0, spot=forward, forward=forward, forward_source="parity",
        forward_model=forward, parity=None, status=OK, model=SVI, x=None, theta=None,
        shape=None, atm_iv=0.2, rmse=0.0, quotes=40, fitted=40, outliers=0, k_min=-0.3,
        k_max=0.3, butterfly=None, calendar_ok=None,
    )  # fmt: skip
    return Slice(**{**fields, **smile})  # type: ignore[arg-type]


SKEW = (0.010, 0.10, -0.65, 0.02, 0.12)  # an equity-like smile: about 20 % at the money
LATER = (0.018, 0.09, -0.55, 0.03, 0.15)
SHAPE = (-0.6, 1.2, 0.35)
TAU, TAU2 = 45 / 365, 80 / 365
THETA = 0.21**2 * TAU

CASES = {
    "svi": (
        a_slice("a", TAU, F0, x=SKEW).marginal(),
        lambda k: svi_w(SKEW, TAU, k),
    ),
    "ssvi": (
        a_slice("b", TAU, F0, model=SSVI, theta=THETA, shape=SHAPE).marginal(),
        lambda k: ssvi_w(THETA, SHAPE, k),
    ),
    # A date between two expirations: 40 % of the earlier total variance and 60 % of the later.
    "between": (
        Marginal(
            60 / 365,
            F0,
            SVI,
            True,
            ((0.4, a_slice("a", TAU, F0, x=SKEW)), (0.6, a_slice("c", TAU2, F0, x=LATER))),
        ),
        lambda k: 0.4 * svi_w(SKEW, TAU, k) + 0.6 * svi_w(LATER, TAU2, k),
    ),
}


def line_of(legs, entry: float = 0.0) -> Line:
    """The P/L at expiry of legs (quantity, kind, strike) with a net entry cost in dollars, as
    the broken line through zero and the strikes."""
    strikes = sorted({k for _, kind, k in legs if kind != "S"})
    xs = np.array([0.0, *strikes])

    def at(x):
        total = -entry
        for q, kind, k in legs:
            if kind == "C":
                total = total + q * MULT * np.maximum(x - k, 0.0)
            elif kind == "P":
                total = total + q * MULT * np.maximum(k - x, 0.0)
            else:
                total = total + q * x
        return total

    up = sum(q * MULT for q, kind, _ in legs if kind == "C") + sum(
        q for q, kind, _ in legs if kind == "S"
    )
    return Line(xs, at(xs) + np.zeros(xs.size), float(up), True, TAU)


def value_at(line: Line, x: np.ndarray) -> np.ndarray:
    inside = np.interp(x, line.xs, line.ys)
    return np.where(x > line.xs[-1], line.ys[-1] + line.up * (x - line.xs[-1]), inside)


TICKETS = {
    "short put": line_of([(-1, "P", 395.0)], entry=-310.0),
    "put spread": line_of([(-1, "P", 395.0), (1, "P", 385.0)], entry=-150.0),
    "far put spread": line_of([(-1, "P", 395.0), (1, "P", 330.0)], entry=-290.0),
    "iron condor": line_of(
        [(1, "P", 380.0), (-1, "P", 392.0), (-1, "C", 430.0), (1, "C", 442.0)], entry=-260.0
    ),
    "short strangle": line_of([(-1, "P", 390.0), (-1, "C", 432.0)], entry=-420.0),
    "long call": line_of([(1, "C", 420.0)], entry=380.0),
    "covered call": line_of([(100, "S", 0.0), (-1, "C", 425.0)], entry=41200.0 - 250.0),
    "long stock": line_of([(100, "S", 0.0)], entry=41200.0),
    "short stock": line_of([(-100, "S", 0.0)], entry=-41200.0),
    "ratio spread": line_of([(1, "C", 415.0), (-2, "C", 428.0)], entry=-40.0),
}


class Grid:
    """The independent integration: cells of price with the probability of each, from second
    differences of this file's own call prices on this file's own smile."""

    def __init__(self, forward: float, w) -> None:
        sd = math.sqrt(float(w(0.0)))
        self.x = forward * np.exp(np.linspace(-14 * sd, 14 * sd, 400_001))
        mid = (self.x[1:] + self.x[:-1]) / 2
        call = own_call(forward, mid, w(np.log(mid / forward)))
        slope = np.diff(call) / np.diff(mid)  # dC/dK at the inner points: -(1 - Q)
        below = np.concatenate(([0.0], 1.0 + slope, [1.0]))  # Q at the points of x
        self.p = np.diff(below)  # the probability of each cell
        self.mid = mid

    def mean(self, line: Line) -> float:
        return float(np.sum(self.p * value_at(line, self.mid)))

    def prob_profit(self, line: Line) -> float:
        return float(np.sum(self.p[value_at(line, self.mid) > 1e-9]))

    def cvar(self, line: Line, tail: float) -> float:
        value = value_at(line, self.mid)
        order = np.argsort(value, kind="stable")
        p, value = self.p[order], value[order]
        before = np.concatenate(([0.0], np.cumsum(p)[:-1]))
        taken = np.clip(tail - before, 0.0, p)  # the part of each cell inside the tail
        return float(np.sum(taken * value) / tail)


GRIDS = {name: Grid(F0, w) for name, (_, w) in CASES.items()}


# --- the smile's two masses ------------------------------------------------------------------


@pytest.mark.parametrize("case", CASES)
def test_the_masses_of_a_smile_against_its_own_option_prices(case: str) -> None:
    """P(S < K) is one plus the strike derivative of the call; E[S; S < K] is K P(S < K) less
    the put. Both from this file's prices, by differences."""
    marginal, w = CASES[case]
    assert marginal is not None
    strike = F0 * np.exp(np.linspace(-0.35, 0.3, 14))
    h = 1e-3

    def call(k_):
        return own_call(F0, k_, w(np.log(k_ / F0)))

    below = 1 + (call(strike + h) - call(strike - h)) / (2 * h)
    put = call(strike) - (F0 - strike)
    q, m, above, m_above = marginal.masses(strike)
    assert q == pytest.approx(below, abs=1e-7)
    assert m == pytest.approx(strike * below - put, abs=1e-4)
    assert q + above == pytest.approx(1.0, abs=1e-12)
    assert m + m_above == pytest.approx(F0, rel=1e-12)
    assert marginal.prob_below(strike) == pytest.approx(q)


def test_the_masses_at_the_ends() -> None:
    marginal, _ = CASES["svi"]
    assert marginal is not None
    q, m, above, m_above = marginal.masses(np.array([0.0, -5.0, np.inf]))
    assert q.tolist() == [0.0, 0.0, 1.0] and above.tolist() == [1.0, 1.0, 0.0]
    assert m.tolist() == [0.0, 0.0, F0] and m_above.tolist() == [F0, F0, 0.0]


def test_a_smile_read_at_another_time_keeps_its_iv_at_each_moneyness() -> None:
    """The fit is some seconds old: the smile goes with the forward, and its total variance
    with the time that is left."""
    marginal, _ = CASES["between"]
    assert marginal is not None
    now = marginal.at(marginal.tau * 0.9, F0 * 1.01)
    k = np.linspace(-0.2, 0.15, 9)
    assert now.forward == F0 * 1.01 and now.tau == marginal.tau * 0.9
    assert now.iv(F0 * 1.01 * np.exp(k)) == pytest.approx(marginal.iv(F0 * np.exp(k)))
    assert now.model == marginal.model and now.interpolated
    # Its mean is the forward of now: the call at a strike of zero.
    assert implied.expected(now, Line(np.array([0.0]), np.array([0.0]), 1.0, True, 0.1)) == (
        pytest.approx(F0 * 1.01, rel=1e-12)
    )


# --- the sums against the independent integration ----------------------------------------------


@pytest.mark.parametrize("case", CASES)
@pytest.mark.parametrize("ticket", TICKETS)
def test_the_sums_are_those_of_an_independent_integration(case: str, ticket: str) -> None:
    marginal, _ = CASES[case]
    line, grid = TICKETS[ticket], GRIDS[case]
    assert marginal is not None
    scale = max(1.0, float(np.max(np.abs(line.ys))))
    assert implied.expected(marginal, line) == pytest.approx(grid.mean(line), abs=2e-5 * scale)
    assert implied.prob_profit(marginal, line) == pytest.approx(grid.prob_profit(line), abs=2e-5)
    for tail in (0.01, 0.05, 0.25):
        found = implied.cvar(marginal, line, tail)
        assert found.value == pytest.approx(grid.cvar(line, tail), abs=2e-4 * scale), tail
    assert implied.least_piece(marginal, line) > -1e-12


@pytest.mark.parametrize("case", CASES)
@pytest.mark.parametrize("ticket", TICKETS)
def test_the_expected_pl_is_the_static_replication_in_option_prices(case: str, ticket: str) -> None:
    """A line is its value at zero, its first slope times the price, and a call at each point
    for the change of slope there. So its expectation is a sum of this file's call prices."""
    marginal, w = CASES[case]
    line = TICKETS[ticket]
    assert marginal is not None
    slopes = np.append(np.diff(line.ys) / np.diff(line.xs), line.up)
    total = float(line.ys[0]) + float(slopes[0]) * F0
    for x, change in zip(line.xs[1:], np.diff(slopes), strict=True):
        total += float(change) * float(own_call(F0, x, w(math.log(x / F0))))
    scale = max(1.0, float(np.max(np.abs(line.ys))))
    assert implied.expected(marginal, line) == pytest.approx(total, abs=1e-9 * scale)


@pytest.mark.parametrize("case", CASES)
def test_a_calls_payoff_gives_its_black_price_at_the_smiles_iv(case: str) -> None:
    marginal, w = CASES[case]
    assert marginal is not None
    df = 0.991
    for strike in (300.0, 380.0, 405.0, 412.0, 425.0, 460.0, 520.0):
        call = Line(np.array([0.0, strike]), np.array([0.0, 0.0]), 1.0, True, TAU)
        put = Line(np.array([0.0, strike]), np.array([strike, 0.0]), 0.0, True, TAU)
        iv = float(marginal.iv(strike))
        assert iv == pytest.approx(math.sqrt(float(w(math.log(strike / F0))) / marginal.tau))
        for line, is_call in ((call, True), (put, False)):
            black = float(black_price(F0, strike, marginal.tau, df, iv, is_call))
            assert implied.expected(marginal, line) * df == pytest.approx(black, abs=1e-9)


# --- a flat smile: the lognormal -----------------------------------------------------------------


def flat(sigma: float, tau: float, forward: float) -> Marginal:
    found = a_slice("f", tau, forward, x=(sigma**2, 0.0, 0.0, 0.0, 0.1)).marginal()
    assert found is not None
    return found


def test_a_flat_smile_gives_the_lognormals_closed_forms() -> None:
    sigma, tau, forward = 0.24, 30 / 365, 250.0
    sd = sigma * math.sqrt(tau)
    marginal = flat(sigma, tau, forward)

    def below(x: float) -> float:  # P(S < x)
        return float(ndtr(math.log(x / forward) / sd + sd / 2))

    def mean_below(x: float) -> float:  # E[S; S < x]
        return forward * float(ndtr(math.log(x / forward) / sd - sd / 2))

    strike, credit = 240.0, 2.10
    put = line_of([(-1, "P", strike)], entry=-credit * MULT)
    # Profit above the breakeven, the strike less the credit.
    assert implied.prob_profit(marginal, put) == pytest.approx(
        1 - below(strike - credit), abs=1e-12
    )
    undiscounted = strike * below(strike) - mean_below(strike)
    assert implied.expected(marginal, put) == pytest.approx(
        MULT * (credit - undiscounted), abs=1e-9
    )
    # The worst 5 %: the prices below the lognormal's 5 % point, where the loss is K - S.
    tail = 0.05
    point = forward * math.exp(sd * float(ndtri(tail)) - sd * sd / 2)
    assert below(point) == pytest.approx(tail)
    assert point < strike
    expected_tail = MULT * (credit - strike + mean_below(point) / tail)
    found = implied.cvar(marginal, put, tail)
    assert found.value == pytest.approx(expected_tail, abs=1e-6)
    assert found.threshold == pytest.approx(MULT * (credit - strike + point), abs=1e-6)
    assert found.atom == pytest.approx(0.0, abs=1e-12)

    # A short call: the worst 5 % are the prices above the 95 % point.
    call = line_of([(-1, "C", 262.0)], entry=-1.4 * MULT)
    top = forward * math.exp(sd * float(ndtri(1 - tail)) - sd * sd / 2)
    mean_above = forward - mean_below(top)
    assert implied.cvar(marginal, call, tail).value == pytest.approx(
        MULT * (1.4 + 262.0 - mean_above / tail), abs=1e-6
    )
    # Stock: its expected P/L is the forward less what was paid.
    stock = line_of([(100, "S", 0.0)], entry=100 * 249.0)
    assert implied.expected(marginal, stock) == pytest.approx(100 * (forward - 249.0), abs=1e-9)
    assert implied.cvar(marginal, stock, tail).value == pytest.approx(
        100 * (mean_below(point) / tail - 249.0), abs=1e-6
    )
    assert implied.outside(marginal, 230.0, 270.0) == pytest.approx(
        (below(230.0), 1 - below(270.0)), abs=1e-12
    )


def test_a_defined_risk_ticket_whose_maximum_loss_is_likelier_than_the_tail() -> None:
    """The P/L has an atom at the maximum loss. When it holds more than the tail, the worst
    outcomes are all the maximum loss; when less, the rest of the tail lies on the slope."""
    marginal = flat(0.24, 30 / 365, 250.0)
    near = line_of([(-1, "P", 245.0), (1, "P", 240.0)], entry=-180.0)
    found = implied.cvar(marginal, near, 0.05)
    assert near.ys[0] == -320.0  # the maximum loss: 5 wide less the credit
    assert found.value == pytest.approx(-320.0, abs=1e-9) and found.threshold == -320.0
    assert found.atom > 0.05

    far = line_of([(-1, "P", 245.0), (1, "P", 222.0)], entry=-200.0)
    found = implied.cvar(marginal, far, 0.05)
    # The threshold lies on the slope, where no outcome has a probability of its own; the atom
    # at the maximum loss is inside the tail, with less than the tail.
    assert found.atom == 0.0 and found.threshold > far.ys[0]
    assert far.ys[0] < found.value < found.threshold
    assert 0.0 < implied.part(marginal, far, far.ys[0]).prob < 0.05
    sd = 0.24 * math.sqrt(30 / 365)
    below = float(ndtr(math.log(222.0 / 250.0) / sd + sd / 2))
    assert implied.part(marginal, far, far.ys[0]).prob == pytest.approx(below, abs=1e-12)


def test_the_share_of_the_tail_outside_the_fitted_strikes() -> None:
    marginal = flat(0.24, 30 / 365, 250.0)
    sd = 0.24 * math.sqrt(30 / 365)

    def below(x: float) -> float:
        return float(ndtr(math.log(x / 250.0) / sd + sd / 2))

    put = line_of([(-1, "P", 240.0)], entry=-210.0)
    point = 250.0 * math.exp(sd * float(ndtri(0.05)) - sd * sd / 2)
    # The fit saw strikes down to 215: of the worst 5 %, the prices below it.
    found = implied.cvar(marginal, put, 0.05, low=215.0, high=280.0)
    assert 215.0 < point and found.outside == pytest.approx(below(215.0) / 0.05, abs=1e-9)
    assert found.sloped  # the loss still grows there
    # The same tail of a spread whose long put is at 228: flat below it, so nothing hangs on
    # the smile there but how much probability it holds.
    spread = line_of([(-1, "P", 240.0), (1, "P", 228.0)], entry=-150.0)
    found = implied.cvar(marginal, spread, 0.05, low=215.0, high=280.0)
    assert found.outside == pytest.approx(below(215.0) / below(228.0), abs=1e-9)
    assert not found.sloped
    assert implied.cvar(marginal, put, 0.05).outside == 0.0  # no range given: nothing outside


def test_a_flat_piece_whose_computed_slope_is_not_zero() -> None:
    """The slope of a piece is a quotient of two computed P/L values, so a flat piece can come
    out at about 1e-13 dollars a point (found 2026-12-06 on T1 of the reference market; 576 of
    4,000 flat pieces of made-up put spreads, 1.1e-13 at most). It is flat: a slope counts when
    it moves the P/L by more than a cent over the width of the fitted range (decided
    2026-12-08, the backend session)."""
    marginal = flat(0.24, 30 / 365, 250.0)
    spread = line_of([(-1, "P", 240.0), (1, "P", 228.0)], entry=-150.0)
    ys = spread.ys.copy()
    ys[0] -= 1e-13 * float(spread.xs[1])  # the piece from zero to 228 rises by 1e-13 a point
    noisy = spread._replace(ys=ys)
    slope = (noisy.ys[1] - noisy.ys[0]) / (noisy.xs[1] - noisy.xs[0])
    assert 0.0 < slope < 1e-12
    whole = implied.part(marginal, noisy, low=215.0, high=280.0)
    assert whole.outside > 0.0 and not whole.sloped
    # A tail larger than the atom at the maximum loss holds the whole flat piece below it.
    found = implied.cvar(marginal, noisy, 0.2, low=215.0, high=280.0)
    assert found.outside > 0.0 and not found.sloped
    # One share a point is a slope: a short put with shares bought against a part of it.
    hedged = line_of([(-1, "P", 240.0), (1, "S", 0.0)], entry=-210.0)
    assert implied.part(marginal, hedged, low=215.0, high=280.0).sloped
    assert implied.cvar(marginal, hedged, 0.2, low=215.0, high=280.0).sloped
    # Without a fitted bound above, the width is the price of the bound below.
    assert not implied.part(marginal, noisy, low=215.0).sloped
    assert implied.part(marginal, hedged, low=215.0).sloped


# --- a forward with a dividend yield and another rate --------------------------------------------


def test_a_forward_that_carries_a_dividend_yield_at_another_rate() -> None:
    """Quotes by the BSM reference at a yield of 3 % and a rate of 7 %, fitted as the
    application fits them: the forward comes from parity, and the sums give BSM's prices and
    the lognormal's probabilities with the drift r - q."""
    spot, r, q, sigma, tau = 180.0, 0.07, 0.03, 0.26, 0.5
    df = math.exp(-r * tau)
    forward = spot * math.exp((r - q) * tau)
    sd = sigma * math.sqrt(tau)
    strike = spot * np.exp(np.linspace(-3.2 * sd, 3.2 * sd, 45))
    full = np.full(strike.shape, 1.0)
    args = (full * spot, strike, full * tau, full * r, full * q, full * sigma)
    call = bsm_price(*args, np.full(strike.shape, True))
    put = bsm_price(*args, np.full(strike.shape, False))
    hc, hp = np.maximum(0.004 * call, 1e-4), np.maximum(0.004 * put, 1e-4)
    inp = SliceInput(
        key="6m", tau=tau, df=df, strike=strike, call_bid=call - hc, call_ask=call + hc,
        put_bid=put - hp, put_ask=put + hp, spot=spot, model=spot * math.exp(r * tau),
    )  # fmt: skip
    fitted = fit_surface([inp]).slices[0]
    assert fitted.status == OK and fitted.forward == pytest.approx(forward, rel=1e-6)
    assert fitted.forward < inp.model  # the yield is in the forward, not in the model's
    marginal = fitted.marginal()
    assert marginal is not None
    for k in (150.0, 170.0, 184.0, 200.0, 220.0):
        one = np.array([1.0])
        want = float(
            bsm_price(one * spot, one * k, one * tau, one * r, one * q, one * sigma, one > 0)[0]
        )
        line = Line(np.array([0.0, k]), np.array([0.0, 0.0]), 1.0, True, tau)
        assert implied.expected(marginal, line) * df == pytest.approx(want, abs=2e-3)
    # A short put at 165 for 3.00: profit above 162.
    line = line_of([(-1, "P", 165.0)], entry=-300.0)
    d2 = (math.log(spot / 162.0) + (r - q - sigma**2 / 2) * tau) / sd
    assert implied.prob_profit(marginal, line) == pytest.approx(float(ndtr(d2)), abs=2e-4)
    # With no yield in the drift the probability would be another one: the test can tell.
    wrong = (math.log(spot / 162.0) + (r - sigma**2 / 2) * tau) / sd
    assert abs(float(ndtr(wrong)) - float(ndtr(d2))) > 0.01


# --- touch -------------------------------------------------------------------------------------


def simulated_touch(spot, forward, tau, level, sigma, *, paths=40_000, steps=400, seed=7) -> float:
    """Paths of a geometric Brownian motion; between two steps the chance of a crossing that
    the steps do not show is that of a Brownian bridge."""
    rng = np.random.default_rng(seed)
    dt = tau / steps
    drift = math.log(forward / spot) / tau - sigma**2 / 2
    b = math.log(level / spot)
    sign = 1.0 if b > 0 else -1.0
    x = np.zeros(paths)
    alive = np.ones(paths)  # the probability that the path has not touched yet
    for _ in range(steps):
        new = x + drift * dt + sigma * math.sqrt(dt) * rng.standard_normal(paths)
        a0, a1 = sign * (b - x), sign * (b - new)  # distances to the level, above zero before
        cross = np.where((a0 > 0) & (a1 > 0), np.exp(-2 * a0 * a1 / (sigma**2 * dt)), 1.0)
        alive *= 1 - cross
        x = new
    return float(1 - alive.mean())


@pytest.mark.parametrize(
    ("spot", "forward", "tau", "level", "sigma"),
    [
        (100.0, 100.4, 45 / 365, 108.0, 0.22),
        (100.0, 100.4, 45 / 365, 93.0, 0.22),
        (100.0, 97.0, 0.5, 90.0, 0.35),  # a forward below the spot: a large dividend
        (100.0, 104.0, 0.5, 125.0, 0.35),
        (50.0, 50.0, 7 / 365, 51.0, 0.6),
    ],
)
def test_touch_against_a_simulation(spot, forward, tau, level, sigma) -> None:
    found = implied.touch(spot, forward, tau, level, sigma)
    want = simulated_touch(spot, forward, tau, level, sigma)
    assert found == pytest.approx(want, abs=0.008)  # 40,000 paths: three deviations are 0.0075
    # At least as likely as ending beyond the level at the same volatility.
    sd = sigma * math.sqrt(tau)
    d2 = (math.log(forward / level) - sd * sd / 2) / sd
    beyond = float(ndtr(d2)) if level > spot else float(ndtr(-d2))
    assert found >= beyond


def test_touch_without_drift_is_twice_the_probability_beyond_the_level() -> None:
    sigma, tau, spot = 0.3, 0.25, 80.0
    sd = sigma * math.sqrt(tau)
    forward = spot * math.exp(sd * sd / 2)  # the logarithm of the price has no drift
    for level in (70.0, 76.0, 84.0, 95.0):
        beyond = float(ndtr(-abs(math.log(level / spot)) / sd))
        assert implied.touch(spot, forward, tau, level, sigma) == pytest.approx(
            2 * beyond, abs=1e-12
        )
    assert implied.touch(spot, forward, tau, spot, sigma) == 1.0
    assert math.isnan(implied.touch(spot, forward, 0.0, 90.0, sigma))
    # Far away and with a strong drift the mirrored term is a product of a huge and a tiny
    # number: it is taken in logarithms and stays a probability.
    far = implied.touch(100.0, 160.0, 1.0, 5.0, 0.05)
    assert 0.0 <= far < 1e-12


# --- a smile with arbitrage in it ----------------------------------------------------------------


def test_a_smile_with_butterfly_arbitrage_gives_a_negative_piece() -> None:
    """Vogt's example (Gatheral and Jacquier 2014, section 3.1): a raw SVI with a negative
    density in its right wing. The sums do not hide it."""
    tau = 4.1
    total = (-0.0410, 0.1331, 0.3060, 0.3586, 0.4153)  # a, b, rho, m, sigma in total variance
    x = (total[0] / tau, total[1] / tau, total[2], total[3], total[4])
    marginal = a_slice("v", tau, 100.0, x=x).marginal()
    assert marginal is not None and not marginal.butterfly().ok
    fine = Line(100.0 * np.exp(np.linspace(-1.5, 1.5, 301)), np.zeros(301), 0.0, True, tau)
    fine = fine._replace(xs=np.concatenate(([0.0], fine.xs)), ys=np.zeros(302))
    assert implied.least_piece(marginal, fine) < -1e-7
    good, _ = CASES["svi"]
    assert good is not None and implied.least_piece(good, fine) > -1e-12


# --- properties ----------------------------------------------------------------------------------

LEG = st.tuples(
    st.integers(-3, 3).filter(lambda q: q != 0),
    st.sampled_from(["C", "P"]),
    st.floats(0.75, 1.3).map(lambda m: round(F0 * m, 0)),
)
CASE = st.sampled_from(sorted(CASES))


FLAT_BETWEEN = [(1, "C", 412.0), (1, "P", 464.0), (1, "C", 309.0)]
"""Found by ``make properties`` on 2026-12-10, with the entry below: the line is flat from 309 to
412, and the P/L at the two ends differs by one float (15499.033519158378 and
15499.03351915838). At a tail of 40 % the level falls between the two."""
FLAT_ENTRY = 0.9664808416212433


@example("between", FLAT_BETWEEN, FLAT_ENTRY, 0)
@given(CASE, st.lists(LEG, min_size=1, max_size=4), st.floats(-5000, 5000), st.integers(-200, 200))
def test_the_numbers_keep_their_order(case, legs, entry, shares) -> None:
    marginal, _ = CASES[case]
    assert marginal is not None
    line = line_of([*legs, (shares, "S", 0.0)] if shares else legs, entry=entry)
    scale = max(1.0, float(np.max(np.abs(line.ys))), abs(line.up) * F0)
    mean = implied.expected(marginal, line)
    assert 0.0 <= implied.prob_profit(marginal, line) <= 1.0
    low = -math.inf if line.up < 0 else float(np.min(line.ys))
    high = math.inf if line.up > 0 else float(np.max(line.ys))
    tight, wide = implied.cvar(marginal, line, 0.05), implied.cvar(marginal, line, 0.4)
    eps = 1e-7 * scale
    assert low - eps <= tight.value <= wide.value + eps <= mean + 2 * eps <= high + 3 * eps
    assert tight.threshold <= wide.threshold + eps
    assert 0.0 <= tight.outside <= 1.0 and tight.atom >= 0.0
    # Twice the ticket is twice the numbers, and the same chance of a profit.
    twice = line._replace(ys=2 * line.ys, up=2 * line.up)
    assert implied.expected(marginal, twice) == pytest.approx(2 * mean, abs=eps)
    assert implied.cvar(marginal, twice, 0.05).value == pytest.approx(2 * tight.value, abs=eps)
    assert implied.prob_profit(marginal, twice) == pytest.approx(
        implied.prob_profit(marginal, line), abs=1e-9
    )


def moved(line: Line, floats) -> Line:
    """The line with each value moved by a few floats, up or down: what a computed P/L does to
    the two ends of a flat piece."""
    ys = np.array(line.ys, dtype=np.float64)
    for i, n in enumerate(floats[: ys.size]):
        for _ in range(abs(n)):
            ys[i] = np.nextafter(ys[i], math.copysign(math.inf, n))
    return line._replace(ys=ys)


def aimed(marginal: Marginal, line: Line, piece: int, share: float) -> float:
    """A tail that ends inside the probability of one piece of the line: that of the outcomes at
    or below the higher of the piece's two ends, less a share of the piece's own. A piece whose
    two ends lie within a rounding is taken where the line has one."""
    flat = np.flatnonzero(np.abs(np.diff(line.ys)) < 1e-9)
    i = int(flat[piece % flat.size]) if flat.size else piece % line.xs.size
    q, _, _, _ = marginal.masses(np.append(line.xs, np.inf))
    top = float(np.max(line.ys[i : i + 2]))
    tail = implied.part(marginal, line, top).prob - share * float(q[i + 1] - q[i])
    return min(max(tail, 0.01), 0.95)


def tolerance(line: Line) -> float:
    return 1e-7 * max(1.0, float(np.max(np.abs(line.ys))), abs(line.up) * F0)


def within_its_bounds(marginal: Marginal, line: Line, tail: float) -> implied.Tail:
    """The mean of the worst outcomes is not above their level, and not below the least value
    of a line that is bounded below."""
    eps = tolerance(line)
    least = -math.inf if line.up < 0 else float(np.min(line.ys))
    found = implied.cvar(marginal, line, tail)
    assert least - eps <= found.value <= found.threshold + eps, (tail, found, least)
    return found


WRONG_AT_THE_TAIL = [(2, "P", 368.0), (2, "C", 458.0), (-2, "P", 535.0)]
"""A ticket whose market-implied CVaR at the application's own tail of 5 % was wrong: -57,636.64
on a line whose least value is -35,114.24 (found 2026-12-10 by a seeded draw of 6,000 tickets,
with the entry below; the flat piece from zero to 368 has two ends a float apart)."""
WRONG_ENTRY = 1714.2387908559567
NO_MOVE = [0, 0, 0, 0, 0]
FLOATS = st.sampled_from([-3, -2, -1, 1, 2, 3])
"""By how many floats a value of the line is moved: never by none, so that the two ends of a
flat piece mostly differ."""


@settings(max_examples=600)
@example("between", FLAT_BETWEEN, FLAT_ENTRY, 0, NO_MOVE, 0, 0.16, 0.9)  # a tail of 40 %
@example("between", WRONG_AT_THE_TAIL, WRONG_ENTRY, 0, NO_MOVE, 0, 0.25, 0.75)
@given(
    CASE,
    st.lists(LEG, min_size=1, max_size=4),
    st.floats(-5000, 5000),
    st.sampled_from([0, 0, 0, 100, -100, 37]),  # mostly no shares: with them nothing is flat
    st.lists(FLOATS, min_size=5, max_size=5),
    st.integers(0, 4),
    st.floats(0.0, 1.0),
    st.floats(0.0, 1.0),
)
def test_the_mean_of_the_worst_outcomes_is_not_above_their_level(
    case, legs, entry, shares, floats, piece, share, other
) -> None:
    """For every tail, the application's own of 5 % among them (the backend fix session,
    2026-12-10). The values of a flat piece are computed and lie a float or a few apart; the
    two drawn tails end inside the probability of one piece, where a level between two such
    values is asked for. Until the fix the outcomes below the found level could hold more than
    the tail, and the excess was cut off instead of counted out: a mean of 18,496.32 above a
    level of 15,499.03, and one of -57,636.64 below a maximum loss of -35,114.24.

    The bound of the level cannot see a wrong mean at a level inside the line that is a loss:
    it lies below its level, and above the least value. The second property can: the outcomes
    between two tails have a mean between the two levels (the tail times its mean is the
    integral of the levels up to it)."""
    marginal, _ = CASES[case]
    assert marginal is not None
    line = moved(line_of([*legs, (shares, "S", 0.0)] if shares else legs, entry=entry), floats)
    eps = tolerance(line)
    tails = sorted(
        {implied.TAIL, aimed(marginal, line, piece, share), aimed(marginal, line, piece, other)}
    )
    found = [within_its_bounds(marginal, line, tail) for tail in tails]
    for i in range(len(tails) - 1):
        width = tails[i + 1] - tails[i]
        between = tails[i + 1] * found[i + 1].value - tails[i] * found[i].value
        levels = (found[i].threshold * width - eps, found[i + 1].threshold * width + eps)
        assert levels[0] <= between <= levels[1], (tails[i], found[i], tails[i + 1], found[i + 1])


@pytest.mark.parametrize("apart", [2e-6, 1e-5, 1e-4, 1e-3])
@pytest.mark.parametrize("end", [0, 1])
def test_a_nearly_flat_piece_gives_a_mean_between_its_two_ends(apart: float, end: int) -> None:
    """A piece whose two ends lie apart by more than a rounding and less than a cent: no ticket
    of one expiration has one, the curve of later legs has many (far from the strikes it comes
    to a constant). Such a piece is not flat by the rule of one level, and the search for the
    level stops a rounding beside it, on either side. The mean must not hang on the side: while
    the tail lies inside the piece's probability, it lies between the piece's two ends. Until
    2026-12-10 it lay below both for about every second tail, by the maximum loss times the
    excess over the tail (the backend fix session)."""
    marginal = flat(0.24, 30 / 365, 250.0)
    spread = line_of([(-1, "P", 245.0), (1, "P", 240.0)], entry=-180.0)
    assert spread.ys[0] == spread.ys[1] == -320.0  # flat at the maximum loss up to 240
    ys = np.array(spread.ys, dtype=np.float64)
    ys[end] -= apart  # the piece from zero to 240 rises or falls by that much
    line = spread._replace(ys=ys)
    atom = implied.part(marginal, spread, -320.0).prob
    assert 0.25 < atom < 0.35
    for tail in np.linspace(0.004, 0.98, 60) * atom:
        value = implied.cvar(marginal, line, float(tail)).value
        assert -320.0 - apart - 1e-9 <= value <= -320.0 + 1e-9, (float(tail), value)


def test_a_flat_piece_whose_two_ends_lie_a_float_apart_is_one_level() -> None:
    """The rule of one level (decided 2026-12-10, the backend fix session): the two ends of a
    piece that lie less than ``implied.LEVEL`` apart are one level, and the piece is flat. Until
    then such a piece was no atom of the P/L: the tail said an atom of zero where 47.7 % of the
    probability has one result, and its share outside the fitted strikes was counted without the
    atom's part."""
    marginal, _ = CASES["between"]
    assert marginal is not None
    line = line_of(FLAT_BETWEEN, entry=FLAT_ENTRY)
    lower, upper = sorted((float(line.ys[1]), float(line.ys[2])))
    assert upper == np.nextafter(lower, math.inf) and lower == float(np.min(line.ys))
    q, _, _, _ = marginal.masses(np.array([309.0, 350.0, 412.0]))
    piece = float(q[2] - q[0])
    assert piece == pytest.approx(0.4773542590186907, abs=1e-12)
    for tail in (0.05, 0.2, 0.4):  # every one lies inside the piece's probability
        found = implied.cvar(marginal, line, tail, low=350.0, high=480.0)
        assert found.atom == pytest.approx(piece, abs=1e-12)
        assert found.value == pytest.approx(lower, abs=1e-9)
        assert found.threshold == pytest.approx(lower, abs=1e-9)
        # The tail is a part of the atom: outside the fitted strikes lies the atom's share.
        assert found.outside == pytest.approx(float(q[1] - q[0]) / piece, abs=1e-9)
        assert not found.sloped
    # At or below the level lies the whole piece, below it nothing, at either of the two values.
    for level in (lower, upper):
        assert implied.part(marginal, line, level).prob == pytest.approx(piece, abs=1e-9)
    assert implied.part(marginal, line, lower, strict=True).prob == pytest.approx(0.0, abs=1e-9)
    # A tail above the piece's probability takes all of it and goes on up the slopes.
    wide = implied.cvar(marginal, line, 0.6)
    assert wide.atom == 0.0 and lower < wide.value < wide.threshold


def test_two_flat_pieces_a_float_apart_are_two_atoms_and_the_value_is_right() -> None:
    """The wings of an iron condor at a maximum loss that differs by a float between them: two
    pieces, not the two ends of one. The rule of one level is not asked: each wing is an atom
    of its own, the level is looked for among the values, and the mean is the maximum loss. The
    atom that the tail names is that of one wing (found 2026-12-10, not changed)."""
    marginal, _ = CASES["svi"]
    assert marginal is not None
    condor = TICKETS["iron condor"]
    ys = np.array(condor.ys, dtype=np.float64)
    ys[0] = ys[1] = np.nextafter(ys[0], -math.inf)  # the lower wing, a float below the upper
    apart = condor._replace(ys=ys)
    both = implied.cvar(marginal, condor, 0.05).atom
    for tail in (0.02, 0.05, 0.1):
        found = implied.cvar(marginal, apart, tail)
        assert found.value == pytest.approx(-940.0, abs=1e-9)
        assert 0.0 < found.atom < both
    assert implied.cvar(marginal, apart, 0.2).value == pytest.approx(
        implied.cvar(marginal, condor, 0.2).value, abs=1e-9
    )


@given(CASE, st.lists(LEG, min_size=1, max_size=3), st.lists(LEG, min_size=1, max_size=3))
def test_the_expected_pl_of_two_tickets_is_the_sum(case, first, second) -> None:
    marginal, _ = CASES[case]
    assert marginal is not None
    a, b, both = line_of(first, 120.0), line_of(second, -75.0), line_of([*first, *second], 45.0)
    scale = max(1.0, float(np.max(np.abs(both.ys))), abs(both.up) * F0)
    total = implied.expected(marginal, a) + implied.expected(marginal, b)
    assert implied.expected(marginal, both) == pytest.approx(total, abs=1e-8 * scale)


def _vertical(right: str, inner: float, width: float, quantity: int, entries, naked: bool):
    """The line of the application's own payoff (``s3t.pricing.payoff.line``) for a vertical
    spread at its expiration: short ``inner``, long the strike ``width`` further out. The P/L
    values are computed, so a flat piece has a slope of rounding."""
    is_call = right == "C"
    strikes = [inner, inner + width if is_call else inner - width]
    quantities = [-quantity, quantity]
    if naked:
        strikes, quantities, entries = strikes[:1], quantities[:1], entries[:1]
    n = len(strikes)
    legs = Legs(
        quantity=np.array(quantities, dtype=float),
        multiplier=np.full(n, MULT),
        stock=np.zeros(n, dtype=bool),
        strike=np.array(strikes, dtype=float),
        is_call=np.full(n, is_call),
        sigma=np.full(n, 0.2),
        entry=np.array(entries, dtype=float),
    )
    carry = Carry(
        spot=F0,
        tau=np.full(n, TAU),
        df=np.full(n, math.exp(-0.04 * TAU)),
        forward=np.full(n, F0),
        proportional=np.zeros(n, dtype=bool),
    )
    return payoff_line(legs, carry)


PRICE = st.floats(0.05, 40.0).map(lambda p: round(p, 2))


@given(
    CASE,
    st.sampled_from(["C", "P"]),
    st.floats(0.85, 1.15).map(lambda m: round(F0 * m * 2) / 2),
    st.integers(1, 80).map(lambda n: n / 2),
    st.integers(1, 5),
    st.tuples(PRICE, PRICE),
    st.floats(0.6, 0.97),
    st.floats(1.03, 1.5),
)
def test_a_vertical_spread_is_flat_beyond_its_strikes(
    case, right, inner, width, quantity, entries, below, above
) -> None:
    """Decided 2026-12-08 (the backend session): a defined-risk ticket is flat beyond its
    strikes, and nothing of it is said to change with the price there, whatever the rounding of
    its computed P/L. Its naked short leg still is: the loss grows without end on its side."""
    marginal, _ = CASES[case]
    assert marginal is not None
    spread = _vertical(right, inner, width, quantity, entries, naked=False)
    strikes = spread.xs[1:]
    low, high = float(strikes.min()) * below, float(strikes.max()) * above
    assert spread.up == 0.0
    assert not implied.part(marginal, spread, low=low, high=high).sloped
    for tail in (0.05, 0.3):
        assert not implied.cvar(marginal, spread, tail, low=low, high=high).sloped
    naked = _vertical(right, inner, width, quantity, entries, naked=True)
    outside = implied.outside(marginal, low, high)[1 if right == "C" else 0]
    assert implied.part(marginal, naked, low=low, high=high).sloped == (outside > 1e-12)
