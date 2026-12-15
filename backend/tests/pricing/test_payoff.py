"""The payoff and the P/L grid of a ticket (PRC-08, PRC-09, PRB-12; implementation plan 3.4:
"hand-computed cases for each named structure, with stock and mixed expirations; unlimited
flags", exact to the cent). New in WP-1.3.

The cases of one expiration are computed by hand in the comments. Those of several expirations
are compared with the pricing core's own price of the later leg, and with a dense evaluation."""

import math
from fractions import Fraction

import numpy as np
import pytest
from hypothesis import example, given, settings
from hypothesis import strategies as st

from s3t.pricing.black76 import black_price
from s3t.pricing.carry import implied_pv, proportional_greeks
from s3t.pricing.escrowed import escrowed_greeks
from s3t.pricing.payoff import (
    SIGMA_FLOOR,
    Carry,
    Legs,
    held,
    in_profit,
    payoff,
    pnl_grid,
    values,
)
from s3t.pricing.payoff import figures as figures_of
from s3t.pricing.payoff import line as line_of

CENT = 1e-9  # the hand-computed cases are exact; this is rounding of doubles
RATE = 0.04


def stock(quantity: float, entry: float) -> dict:
    return {"stock": True, "quantity": quantity, "entry": entry}


def call(quantity: float, strike: float, entry: float, exp: int = 0, sigma: float = 0.2) -> dict:
    return {"quantity": quantity, "strike": strike, "entry": entry, "exp": exp, "sigma": sigma}


def put(quantity: float, strike: float, entry: float, exp: int = 0, sigma: float = 0.2) -> dict:
    return {**call(quantity, strike, entry, exp, sigma), "put": True}


def build(
    legs: list[dict],
    *,
    spot: float = 100.0,
    taus: tuple[float, ...] = (30 / 365,),
    forwards: tuple[float, ...] | None = None,
    index: bool = False,
    dividends: tuple[tuple[float, float], ...] | None = None,
) -> tuple[Legs, Carry]:
    """Legs and their carry. An expiration is its time to settlement; its forward is the spot
    grown at RATE unless given. ``dividends`` are (years to the ex-date, cash) for every leg."""
    n = len(legs)
    is_stock = np.array([leg.get("stock", False) for leg in legs], dtype=bool)
    exp = [leg.get("exp", 0) for leg in legs]
    tau = np.array([taus[e] for e in exp])
    df = np.exp(-RATE * tau)
    grown = tuple(spot * math.exp(RATE * t) for t in taus) if forwards is None else forwards
    made = Legs(
        quantity=np.array([leg["quantity"] for leg in legs], dtype=float),
        multiplier=np.where(is_stock, 1.0, 100.0),
        stock=is_stock,
        strike=np.array([leg.get("strike", math.nan) for leg in legs], dtype=float),
        is_call=np.array([not leg.get("put", False) and not leg.get("stock") for leg in legs]),
        sigma=np.array([leg.get("sigma", math.nan) for leg in legs], dtype=float),
        entry=np.array([leg["entry"] for leg in legs], dtype=float),
    )
    ex_time = ex_amount = None
    if dividends is not None:
        ex_time = np.tile([t for t, _ in dividends], (n, 1)).astype(float)
        ex_amount = np.tile([a for _, a in dividends], (n, 1)).astype(float)
    carry = Carry(
        spot=spot,
        tau=tau,
        df=df,
        forward=np.array([grown[e] for e in exp]),
        proportional=np.full(n, index),
        ex_time=ex_time,
        ex_amount=ex_amount,
    )
    return made, carry


def figures(legs: list[dict], adjust: float = 0.0, **more):
    return payoff(*build(legs, **more), adjust)


# ---------------------------------------------------------------------- one expiration, by hand


def test_a_long_call() -> None:
    # Paid 3.00. Loses 300 below 100, even at 103, gains without end above.
    p = figures([call(1, 100, 3.00)])
    assert p.exact and p.profit_unlimited and not p.loss_unlimited
    assert p.max_profit == math.inf
    assert p.max_loss == pytest.approx(-300.0, abs=CENT)
    assert p.at_zero == pytest.approx(-300.0, abs=CENT)
    assert p.breakevens == pytest.approx((103.0,), abs=CENT)
    assert p.horizon == pytest.approx(30 / 365)


def test_a_short_call() -> None:
    p = figures([call(-1, 100, 3.00)])
    assert p.loss_unlimited and not p.profit_unlimited
    assert p.max_loss == -math.inf
    assert p.max_profit == pytest.approx(300.0, abs=CENT)
    assert p.breakevens == pytest.approx((103.0,), abs=CENT)


def test_a_long_put_is_not_unlimited() -> None:
    # Paid 2.50. At a price of zero it is worth 100: (100 - 2.50) * 100 = 9,750.
    p = figures([put(1, 100, 2.50)])
    assert not p.profit_unlimited and not p.loss_unlimited
    assert p.max_profit == pytest.approx(9750.0, abs=CENT)
    assert p.at_zero == pytest.approx(9750.0, abs=CENT)
    assert p.max_loss == pytest.approx(-250.0, abs=CENT)
    assert p.breakevens == pytest.approx((97.5,), abs=CENT)


def test_a_short_put() -> None:
    p = figures([put(-1, 100, 2.50)])
    assert not p.profit_unlimited and not p.loss_unlimited
    assert p.max_profit == pytest.approx(250.0, abs=CENT)
    assert p.max_loss == pytest.approx(-9750.0, abs=CENT)
    assert p.breakevens == pytest.approx((97.5,), abs=CENT)


def test_a_put_credit_spread() -> None:
    # Sold the 95 at 2.00, bought the 90 at 0.80: 1.20 credit, 5 wide.
    p = figures([put(-1, 95, 2.00), put(1, 90, 0.80)])
    assert p.max_profit == pytest.approx(120.0, abs=CENT)
    assert p.max_loss == pytest.approx(-380.0, abs=CENT)
    assert p.breakevens == pytest.approx((93.80,), abs=CENT)
    assert not p.profit_unlimited and not p.loss_unlimited


def test_a_put_debit_spread() -> None:
    # Bought the 95 at 2.00, sold the 90 at 0.80: 1.20 debit.
    p = figures([put(1, 95, 2.00), put(-1, 90, 0.80)])
    assert p.max_profit == pytest.approx(380.0, abs=CENT)
    assert p.max_loss == pytest.approx(-120.0, abs=CENT)
    assert p.breakevens == pytest.approx((93.80,), abs=CENT)


def test_a_call_debit_spread() -> None:
    # Bought the 100 at 3.00, sold the 105 at 1.20: 1.80 debit, 5 wide.
    p = figures([call(1, 100, 3.00), call(-1, 105, 1.20)])
    assert p.max_profit == pytest.approx(320.0, abs=CENT)
    assert p.max_loss == pytest.approx(-180.0, abs=CENT)
    assert p.breakevens == pytest.approx((101.80,), abs=CENT)
    assert not p.profit_unlimited and not p.loss_unlimited


def test_a_call_credit_spread() -> None:
    p = figures([call(-1, 100, 3.00), call(1, 105, 1.20)])
    assert p.max_profit == pytest.approx(180.0, abs=CENT)
    assert p.max_loss == pytest.approx(-320.0, abs=CENT)
    assert p.breakevens == pytest.approx((101.80,), abs=CENT)


def test_a_short_strangle() -> None:
    # 1.00 for the 90 put and 1.10 for the 110 call: 2.10. At zero: 210 - 9,000.
    p = figures([put(-1, 90, 1.00), call(-1, 110, 1.10)])
    assert p.max_profit == pytest.approx(210.0, abs=CENT)
    assert p.loss_unlimited and not p.profit_unlimited
    assert p.at_zero == pytest.approx(-8790.0, abs=CENT)
    assert p.breakevens == pytest.approx((87.90, 112.10), abs=CENT)


def test_a_long_strangle() -> None:
    p = figures([put(1, 90, 1.00), call(1, 110, 1.10)])
    assert p.profit_unlimited and not p.loss_unlimited
    assert p.max_loss == pytest.approx(-210.0, abs=CENT)
    assert p.breakevens == pytest.approx((87.90, 112.10), abs=CENT)


def test_a_short_straddle() -> None:
    p = figures([put(-1, 100, 2.40), call(-1, 100, 2.60)])
    assert p.max_profit == pytest.approx(500.0, abs=CENT)
    assert p.loss_unlimited
    assert p.breakevens == pytest.approx((95.0, 105.0), abs=CENT)


def test_an_iron_condor() -> None:
    # 85/90 puts and 110/115 calls for 0.60 and 0.60: 1.20 credit, 5 wide.
    legs = [put(1, 85, 0.40), put(-1, 90, 1.00), call(-1, 110, 1.10), call(1, 115, 0.50)]
    p = figures(legs)
    assert p.max_profit == pytest.approx(120.0, abs=CENT)
    assert p.max_loss == pytest.approx(-380.0, abs=CENT)
    assert p.breakevens == pytest.approx((88.80, 111.20), abs=CENT)
    assert not p.profit_unlimited and not p.loss_unlimited
    assert p.at_zero == pytest.approx(-380.0, abs=CENT)
    # Two of them: every dollar figure twice, the breakevens the same.
    twice = figures([{**leg, "quantity": 2 * leg["quantity"]} for leg in legs])
    assert twice.max_profit == pytest.approx(240.0, abs=CENT)
    assert twice.max_loss == pytest.approx(-760.0, abs=CENT)
    assert twice.breakevens == pytest.approx(p.breakevens, abs=CENT)


def test_an_iron_butterfly() -> None:
    legs = [put(1, 95, 1.00), put(-1, 100, 3.00), call(-1, 100, 3.00), call(1, 105, 1.00)]
    p = figures(legs)
    assert p.max_profit == pytest.approx(400.0, abs=CENT)
    assert p.max_loss == pytest.approx(-100.0, abs=CENT)
    assert p.breakevens == pytest.approx((96.0, 104.0), abs=CENT)


def test_a_long_call_butterfly() -> None:
    # 6.00 - 2 * 3.00 + 1.20 = 1.20 debit; worth 5 at the middle strike.
    p = figures([call(1, 95, 6.00), call(-2, 100, 3.00), call(1, 105, 1.20)])
    assert p.max_profit == pytest.approx(380.0, abs=CENT)
    assert p.max_loss == pytest.approx(-120.0, abs=CENT)
    assert p.breakevens == pytest.approx((96.20, 103.80), abs=CENT)
    assert not p.profit_unlimited and not p.loss_unlimited


def test_a_butterfly_for_nothing_breaks_even_at_its_wings() -> None:
    """A P/L of exactly zero is no profit: the breakevens are where the profit begins and ends."""
    p = figures([call(1, 95, 6.00), call(-2, 100, 3.60), call(1, 105, 1.20)])
    assert p.max_loss == pytest.approx(0.0, abs=CENT)
    assert p.max_profit == pytest.approx(500.0, abs=CENT)
    assert p.breakevens == pytest.approx((95.0, 105.0), abs=CENT)


def test_a_call_ratio_spread_loses_without_end() -> None:
    # +1 at 100 for 3.00, -2 at 105 for 1.20: 0.60 debit. Best at 105: 500 - 60.
    p = figures([call(1, 100, 3.00), call(-2, 105, 1.20)])
    assert p.loss_unlimited and not p.profit_unlimited
    assert p.max_profit == pytest.approx(440.0, abs=CENT)
    assert p.at_zero == pytest.approx(-60.0, abs=CENT)
    assert p.breakevens == pytest.approx((100.60, 109.40), abs=CENT)


def test_stock_alone() -> None:
    long = figures([stock(50, 40.0)])
    assert math.isnan(long.horizon) and long.exact
    assert long.profit_unlimited and not long.loss_unlimited
    assert long.max_loss == pytest.approx(-2000.0, abs=CENT)
    assert long.breakevens == pytest.approx((40.0,), abs=CENT)
    short = figures([stock(-50, 40.0)])
    assert short.loss_unlimited and not short.profit_unlimited
    assert short.max_profit == pytest.approx(2000.0, abs=CENT)
    assert short.breakevens == pytest.approx((40.0,), abs=CENT)


def test_a_covered_call() -> None:
    # 100 shares at 100 and the 105 call sold at 1.50. The shares and the call cancel above 105.
    p = figures([stock(100, 100.0), call(-1, 105, 1.50)])
    assert not p.profit_unlimited and not p.loss_unlimited
    assert p.max_profit == pytest.approx(650.0, abs=CENT)
    assert p.max_loss == pytest.approx(-9850.0, abs=CENT)
    assert p.breakevens == pytest.approx((98.50,), abs=CENT)


def test_a_protective_put() -> None:
    p = figures([stock(100, 100.0), put(1, 95, 1.20)])
    assert p.profit_unlimited and not p.loss_unlimited
    assert p.max_loss == pytest.approx(-620.0, abs=CENT)
    assert p.breakevens == pytest.approx((101.20,), abs=CENT)


def test_a_collar() -> None:
    # 0.30 credit: at most (105 - 100) * 100 + 30, at worst (95 - 100) * 100 + 30.
    p = figures([stock(100, 100.0), put(1, 95, 1.20), call(-1, 105, 1.50)])
    assert p.max_profit == pytest.approx(530.0, abs=CENT)
    assert p.max_loss == pytest.approx(-470.0, abs=CENT)
    assert p.breakevens == pytest.approx((99.70,), abs=CENT)
    assert not p.profit_unlimited and not p.loss_unlimited


def test_more_shares_than_calls_stay_unlimited() -> None:
    p = figures([stock(150, 100.0), call(-1, 105, 1.50)])
    assert p.profit_unlimited


def test_an_entered_limit_moves_every_figure() -> None:
    """The iron condor above at a limit of 1.00 in place of its mid of 1.20 (WB-12)."""
    legs = [put(1, 85, 0.40), put(-1, 90, 1.00), call(-1, 110, 1.10), call(1, 115, 0.50)]
    p = figures(legs, adjust=(1.00 - 1.20) * 100)
    assert p.max_profit == pytest.approx(100.0, abs=CENT)
    assert p.max_loss == pytest.approx(-400.0, abs=CENT)
    assert p.breakevens == pytest.approx((89.0, 111.0), abs=CENT)


def test_a_held_leg_counts_from_its_entry() -> None:
    """A put sold at 6.10 that is at 4.00 now: from the purchase price, or from now (WB-15)."""
    from_cost = figures([put(-1, 100, 6.10)])
    from_now = figures([put(-1, 100, 4.00)])
    assert from_cost.breakevens == pytest.approx((93.90,), abs=CENT)
    assert from_now.breakevens == pytest.approx((96.0,), abs=CENT)
    assert from_cost.max_profit == pytest.approx(610.0, abs=CENT)


def test_no_legs() -> None:
    p = figures([])
    assert p.max_profit == 0.0 and p.max_loss == 0.0 and p.breakevens == ()
    assert not p.profit_unlimited and not p.loss_unlimited and math.isnan(p.horizon)


def test_a_ticket_that_cannot_win_has_no_breakeven() -> None:
    p = figures([call(1, 100, 3.00), call(-1, 100, 2.90)])
    assert p.max_profit == pytest.approx(-10.0, abs=CENT)
    assert p.max_loss == pytest.approx(-10.0, abs=CENT)
    assert p.breakevens == ()


# ---------------------------------------------------------------------- several expirations

NEAR, FAR = 30 / 365, 58 / 365


def _later_call(x: float, strike: float, sigma: float, *, spot: float, forward: float) -> float:
    """The later call at the first expiry, on an index, straight from Black-76."""
    left = FAR - NEAR
    carry = (forward / spot) ** (left / FAR)
    return float(black_price(x * carry, strike, left, math.exp(-RATE * left), sigma, True))


def test_a_calendar_is_valued_by_the_model_at_the_first_expiry() -> None:
    spot, far_forward = 100.0, 100.5
    legs = [call(-1, 100, 2.00, exp=0, sigma=0.18), call(1, 100, 3.10, exp=1, sigma=0.20)]
    made, carry = build(
        legs, spot=spot, taus=(NEAR, FAR), forwards=(100.2, far_forward), index=True
    )
    p = payoff(made, carry)
    assert not p.exact
    assert p.horizon == pytest.approx(NEAR)
    assert not p.profit_unlimited and not p.loss_unlimited
    # At a price the P/L is the later call's model value less the first one's intrinsic value.
    for x in (80.0, 100.0, 104.0, 130.0):
        later = _later_call(x, 100, 0.20, spot=spot, forward=far_forward)
        want = 100 * (later - 3.10) - 100 * (max(x - 100, 0.0) - 2.00)
        assert pnl_grid(made, carry, [NEAR], [x])[0, 0] == pytest.approx(want, abs=1e-9)
    # The figures against a dense evaluation: to the cent in dollars and in price.
    xs = np.linspace(0.0, 300.0, 300_001)
    ys = pnl_grid(made, carry, [NEAR], xs)[0]
    assert p.max_profit == pytest.approx(float(ys.max()), abs=0.01)
    assert p.max_loss == pytest.approx(float(ys.min()), abs=0.01)
    assert xs[int(ys.argmax())] == pytest.approx(100.0, abs=0.01)  # the kink of the first leg
    crossings = xs[1:][(ys[1:] > 0) != (ys[:-1] > 0)]
    assert len(p.breakevens) == 2
    assert p.breakevens == pytest.approx(tuple(crossings), abs=0.01)
    for b in p.breakevens:
        assert pnl_grid(made, carry, [NEAR], [b])[0, 0] == pytest.approx(0.0, abs=0.01)
    assert p.at_zero == pytest.approx(100 * -3.10 + 100 * 2.00, abs=CENT)


def test_a_calendar_on_a_stock_with_a_dividend_between_its_expirations() -> None:
    """The review of 2026-11-28: no calendar on a stock was tested with numbers. A stock at
    100 pays 0.80 in 44 days; a call at 100 sold for 2.00 (30 days, IV 18 %) and one bought for
    2.60 (58 days, IV 20 %). The numbers are Black-76 by a formula outside the application
    (scipy's normal distribution), on the forward (x - 0.80 e^(-r 14/365)) e^(r 28/365) at the
    first expiry, and on x e^(r 8/365) on day 50, when the dividend is paid."""
    ex, cash = 44 / 365, 0.80
    far_forward = (100.0 - cash * math.exp(-RATE * ex)) * math.exp(RATE * FAR)
    legs = [call(-1, 100, 2.00, exp=0, sigma=0.18), call(1, 100, 2.60, exp=1, sigma=0.20)]
    made, carry = build(
        legs,
        taus=(NEAR, FAR),
        forwards=(100.0 * math.exp(RATE * NEAR), far_forward),
        dividends=((ex, cash),),
    )
    frozen = {90.0: -55.655064, 100.0: 135.998043, 104.0: -18.166013, 115.0: -107.869322}
    for x, want in frozen.items():
        assert pnl_grid(made, carry, [NEAR], [x])[0, 0] == pytest.approx(want, abs=1e-5), x
    assert pnl_grid(made, carry, [50 / 365], [100.0])[0, 0] == pytest.approx(62.501448, abs=1e-5)
    p = payoff(made, carry)
    assert not p.exact and p.horizon == pytest.approx(NEAR)
    assert p.max_profit == pytest.approx(135.998043, abs=0.01)  # at the strike of the sold call
    assert len(p.breakevens) == 2 and p.breakevens[0] < 100.0 < p.breakevens[1]
    assert not p.profit_unlimited and not p.loss_unlimited


def test_a_diagonal_with_a_later_long_call_is_unlimited() -> None:
    legs = [put(-1, 95, 1.50, exp=0), call(1, 105, 2.40, exp=1)]
    p = payoff(*build(legs, taus=(NEAR, FAR), index=True))
    assert not p.exact and p.profit_unlimited and not p.loss_unlimited
    assert p.max_profit == math.inf
    # At zero the put is worth its strike and the call nothing.
    assert p.at_zero == pytest.approx(100 * (1.50 - 95) - 240.0, abs=1e-6)
    assert p.max_loss == pytest.approx(p.at_zero, abs=1e-6)
    assert len(p.breakevens) == 1


def test_a_morning_and_an_afternoon_settlement_of_one_day_are_two_expirations() -> None:
    """SPX settles at the open and SPXW at the close of the same day."""
    morning, afternoon = 30 / 365, 30 / 365 + 6.5 / (24 * 365)
    legs = [call(-1, 100, 2.00, exp=0), call(1, 100, 2.05, exp=1)]
    p = payoff(*build(legs, taus=(morning, afternoon), index=True))
    assert not p.exact and p.horizon == pytest.approx(morning)


def test_stock_with_a_later_option_has_no_option_at_the_horizon() -> None:
    """A ticket of one option leg and stock is exact: the option is the horizon."""
    p = payoff(*build([stock(100, 100.0), call(-1, 105, 1.50, exp=1)], taus=(NEAR, FAR)))
    assert p.exact and p.horizon == pytest.approx(FAR)


# ---------------------------------------------------------------------- the grid


def test_today_at_the_spot_is_the_price_of_each_contract() -> None:
    """Index and stock: the forward at today's price is today's forward."""
    legs = [call(1, 105, 0.0, sigma=0.22), put(1, 95, 0.0, sigma=0.25), stock(10, 0.0)]
    for index, dividends in ((True, None), (False, None), (False, ((0.05, 1.5),))):
        made, carry = build(legs, forwards=(99.4,), index=index, dividends=dividends)
        v = values(made, carry, [0.0], [100.0])[:, 0, 0]
        tau, df = carry.tau[0], carry.df[0]
        assert v[0] == pytest.approx(float(black_price(99.4, 105, tau, df, 0.22, True)), abs=1e-12)
        assert v[1] == pytest.approx(float(black_price(99.4, 95, tau, df, 0.25, False)), abs=1e-12)
        assert v[2] == 100.0


def test_the_slope_today_is_the_spot_delta() -> None:
    """Of an index by the carry factor, of a stock on the dividends' PV that parity implies:
    the Greeks of the chain (WP-1.2)."""
    h = 1e-4
    for index in (True, False):
        made, carry = build([call(1, 102, 0.0, sigma=0.21)], forwards=(99.4,), index=index)
        up, down = values(made, carry, [0.0], [100.0 + h, 100.0 - h])[0, 0]
        tau, df = float(carry.tau[0]), float(carry.df[0])
        if index:
            want = proportional_greeks(100.0, 99.4, 102.0, tau, df, 0.21, True)["delta"]
        else:
            pv = implied_pv(100.0, 99.4, df)
            want = escrowed_greeks(100.0, 102.0, tau, RATE, pv, 0.0, 0.21, True)["delta"]
        assert (up - down) / (2 * h) == pytest.approx(float(want), abs=1e-7)


def test_at_its_settlement_an_option_is_its_intrinsic_value() -> None:
    made, carry = build([call(1, 100, 0.0), put(1, 100, 0.0)])
    v = values(made, carry, [30 / 365, 31 / 365], [90.0, 100.0, 112.5])
    assert v[0].tolist() == [[0.0, 0.0, 12.5]] * 2
    assert v[1].tolist() == [[10.0, 0.0, 0.0]] * 2


def test_the_grid_is_the_sum_of_its_legs_less_their_entries() -> None:
    legs = [put(1, 85, 0.40), put(-1, 90, 1.00), call(-2, 110, 1.10), call(2, 115, 0.50)]
    made, carry = build(legs + [stock(30, 99.0)])
    times = np.linspace(0.0, 30 / 365, 60)
    prices = np.linspace(70.0, 130.0, 200)
    grid = pnl_grid(made, carry, times, prices, adjust=-7.0)
    assert grid.shape == (60, 200) and np.all(np.isfinite(grid))
    v = values(made, carry, times, prices)
    want = -7.0 + sum(
        q * m * (v[i] - e)
        for i, (q, m, e) in enumerate(zip(made.quantity, made.multiplier, made.entry, strict=True))
    )
    assert np.allclose(grid, want, rtol=0, atol=1e-9)
    # Its last column of dates is the payoff's line.
    p = payoff(made, carry, -7.0)
    assert float(grid[-1].min()) >= p.max_loss - 1e-9
    stock_only = pnl_grid(*build([stock(30, 99.0)]), times, prices)
    assert np.allclose(stock_only, 30 * (prices - 99.0)[None, :])


def test_a_dividend_is_in_the_forward_until_its_ex_date() -> None:
    """A stock that pays 1.50 in 18 days: before that day the call is priced on the price less
    the dividend's PV, after it on the price itself."""
    ex, tau = 18 / 365, 30 / 365
    spot = 100.0
    forward = (spot - 1.5 * math.exp(-RATE * ex)) * math.exp(RATE * tau)
    made, carry = build([call(1, 100, 0.0)], spot=spot, forwards=(forward,), dividends=((ex, 1.5),))
    for t, cash in ((10 / 365, 1.5 * math.exp(-RATE * (ex - 10 / 365))), (20 / 365, 0.0)):
        left = tau - t
        at = (spot - cash) * math.exp(RATE * left)
        want = float(black_price(at, 100, left, math.exp(-RATE * left), 0.2, True))
        assert values(made, carry, [t], [spot])[0, 0, 0] == pytest.approx(want, abs=1e-10)


def test_without_a_schedule_the_implied_cash_falls_in_a_line() -> None:
    """What parity implies beside the schedule (a forward below the model's) is gone by the
    settlement, so the forward ends at the price."""
    tau = 30 / 365
    made, carry = build([call(1, 100, 0.0)], forwards=(99.0,))
    pv = 100.0 - 99.0 * math.exp(-RATE * tau)
    t = tau / 2
    at = (100.0 - pv * math.exp(RATE * t) * 0.5) * math.exp(RATE * (tau - t))
    want = float(black_price(at, 100, tau - t, math.exp(-RATE * (tau - t)), 0.2, True))
    assert values(made, carry, [t], [100.0])[0, 0, 0] == pytest.approx(want, abs=1e-10)


def test_a_price_below_the_dividends_is_no_error() -> None:
    made, carry = build([call(1, 100, 0.0), put(1, 100, 0.0)], dividends=((0.02, 1.5),))
    v = values(made, carry, [0.0], [0.0, 1.0])
    assert np.all(np.isfinite(v))
    assert v[0, 0, 0] == pytest.approx(0.0, abs=1e-12)
    assert v[1, 0, 0] == pytest.approx(100.0 * float(carry.df[0]), abs=1e-9)


# ---------------------------------------------------------------------- what-if (PRB-12)


def test_a_shift_moves_every_contract_and_keeps_its_own_iv() -> None:
    legs = [call(1, 105, 0.0, sigma=0.18), put(1, 95, 0.0, sigma=0.26)]
    made, carry = build(legs, index=True)
    base = values(made, carry, [0.0], [100.0])[:, 0, 0]
    shifted = values(made, carry, [0.0], [100.0], shift=0.03)[:, 0, 0]
    tau, df, forward = carry.tau[0], carry.df[0], carry.forward[0]
    assert shifted[0] == pytest.approx(float(black_price(forward, 105, tau, df, 0.21, True)))
    assert shifted[1] == pytest.approx(float(black_price(forward, 95, tau, df, 0.29, False)))
    assert np.all(shifted > base)
    assert np.all(values(made, carry, [0.0], [100.0], shift=-0.03)[:, 0, 0] < base)


def test_a_shift_per_expiration() -> None:
    legs = [call(-1, 100, 2.0, exp=0), call(1, 100, 3.0, exp=1)]
    made, carry = build(legs, taus=(NEAR, FAR), index=True)
    base = values(made, carry, [0.0], [100.0])[:, 0, 0]
    far_only = values(made, carry, [0.0], [100.0], shift=np.array([0.0, 0.02]))[:, 0, 0]
    assert far_only[0] == base[0] and far_only[1] > base[1]
    both = pnl_grid(made, carry, [0.0], [100.0], shift=np.array([-0.01, 0.02]))
    assert both[0, 0] > pnl_grid(made, carry, [0.0], [100.0])[0, 0]


def test_a_shifted_iv_has_a_floor() -> None:
    made, carry = build([call(1, 100, 0.0, sigma=0.05)])
    tau, df, forward = carry.tau[0], carry.df[0], carry.forward[0]
    low = values(made, carry, [0.0], [100.0], shift=-0.20)[0, 0, 0]
    assert low == pytest.approx(float(black_price(forward, 100, tau, df, SIGMA_FLOOR, True)))


def test_the_legs_that_a_shift_holds_at_the_floor_are_named() -> None:
    """WP-1.7R, part 2: ``held`` says of which legs the floor changed the shift, by the rule
    that ``values`` prices them with. A leg that is held has the value of the floor's IV, one
    that is not has the value of its own IV with the shift."""
    options = ((100, 0.05, True), (95, 0.12, False))
    legs = [call(1, 100, 0.0, sigma=0.05), put(1, 95, 0.0, sigma=0.12), stock(100, 99.0)]
    made, carry = build([*legs, call(1, 105, 0.0)], index=True)
    assert held(made).tolist() == held(made, 0.0).tolist() == [False] * 4
    assert held(made, 0.03).tolist() == held(made, -0.03).tolist() == [False] * 4
    assert held(made, -0.10).tolist() == [True, False, False, False]
    assert held(made, -0.20).tolist() == [True, True, False, True]
    # One shift per leg; the stock has no IV to hold.
    assert held(made, np.array([-0.10, 0.0, -0.50, -0.05])).tolist() == [True, False, False, False]
    tau, df, forward = carry.tau[0], carry.df[0], carry.forward[0]
    for shift in (-0.03, -0.10, -0.20):
        got = values(made, carry, [0.0], [100.0], shift=shift)[:, 0, 0]
        named = held(made, shift).tolist()
        for row, (strike, sigma, is_call) in enumerate(options):
            used = SIGMA_FLOOR if named[row] else sigma + shift
            want = float(black_price(forward, strike, tau, df, used, is_call))
            assert got[row] == pytest.approx(want, abs=1e-12)
    # An IV below the floor stays as it is without a shift, and is raised to it with one.
    thin, _ = build([call(1, 100, 0.0, sigma=0.004)], index=True)
    assert held(thin).tolist() == [False] and held(thin, 0.001).tolist() == [True]


def test_the_payoff_does_not_move_with_a_shift() -> None:
    """The shift is the grid's. The line at the first expiry of one expiration has no IV in it."""
    legs = [put(-1, 95, 2.00), put(1, 90, 0.80)]
    made, carry = build(legs)
    line = pnl_grid(made, carry, [30 / 365], [80.0, 93.8, 100.0], shift=0.05)[0]
    assert line.tolist() == pytest.approx([-380.0, 0.0, 120.0], abs=CENT)


# ---------------------------------------------------------------------- properties

strike_s = st.floats(60.0, 140.0)
qty_s = st.integers(-5, 5).filter(lambda q: q != 0)
price_s = st.floats(0.05, 20.0)


@settings(max_examples=200, deadline=None)
@given(st.lists(st.tuples(st.booleans(), qty_s, strike_s, price_s), min_size=1, max_size=6))
# Found by chance on 2026-11-28: 22 calls, a slope of 2,200 dollars a point, and a breakeven that
# is rounded to 9 decimals. The P/L there was 1.000004e-6 against a fixed bound of 1e-6.
@example(
    [
        (True, 3, 117.0, 19.5),
        (True, 4, 123.0, 20.0),
        (True, 5, 60.0, 7.0),
        (True, 5, 125.0, 19.5),
        (True, 5, 125.0, 19.359375),
    ]
)
def test_the_figures_bound_the_line(spec) -> None:
    """One expiration: no price gives more than the maximum or less than the least, and the
    P/L at every breakeven is zero."""
    legs = [(call if c else put)(q, k, e) for c, q, k, e in spec]
    made, carry = build(legs)
    p = payoff(made, carry)
    xs = np.concatenate((np.linspace(0.0, 400.0, 801), made.strike))
    ys = pnl_grid(made, carry, [p.horizon], xs)[0]
    assert float(ys.max()) <= p.max_profit + 1e-6
    assert float(ys.min()) >= p.max_loss - 1e-6
    net_calls = sum(q for c, q, _, _ in spec if c)
    assert p.profit_unlimited == (net_calls > 0) and p.loss_unlimited == (net_calls < 0)
    # A breakeven is rounded to 9 decimals, so the P/L there is off by up to half of 1e-9 times
    # the slope of the line, which is at most 100 dollars a point for each contract.
    slope = 100.0 * sum(abs(q) for _, q, _, _ in spec)
    for b in p.breakevens:
        assert abs(pnl_grid(made, carry, [p.horizon], [b])[0, 0]) <= 1e-6 + 1e-9 * slope
    # Between two breakevens, and outside them, the sign of the P/L does not change.
    edges = [0.0, *p.breakevens, max([400.0, *p.breakevens]) + 50.0]
    for a, b in zip(edges[:-1], edges[1:], strict=True):
        inside = ys[(xs > a + 1e-6) & (xs < b - 1e-6)]
        assert np.all(inside > 1e-9) or np.all(inside <= 1e-9)


@settings(max_examples=100, deadline=None)
@given(
    st.lists(st.tuples(st.booleans(), qty_s, strike_s, price_s), min_size=1, max_size=4),
    st.integers(2, 7),
    st.booleans(),
)
def test_the_grid_is_linear_in_the_quantity(spec, times_more, index) -> None:
    legs = [(call if c else put)(q, k, e, exp=i % 2) for i, (c, q, k, e) in enumerate(spec)]
    more = [{**leg, "quantity": times_more * leg["quantity"]} for leg in legs]
    t, x = np.linspace(0.0, NEAR, 5), np.linspace(50.0, 150.0, 21)
    one = pnl_grid(*build(legs, taus=(NEAR, FAR), index=index), t, x)
    many = pnl_grid(*build(more, taus=(NEAR, FAR), index=index), t, x)
    assert np.allclose(many, times_more * one, rtol=1e-12, atol=1e-9)


@settings(max_examples=100, deadline=None)
@given(strike_s, st.floats(0.05, 0.9), st.booleans())
def test_a_call_less_a_put_less_the_shares_is_a_line(strike, sigma, index) -> None:
    """Put-call parity of the position. At the expiry it is flat: nothing is left to win or
    lose. Before it, it is a straight line in the price."""
    legs = [call(1, strike, 0.0, sigma=sigma), put(-1, strike, 0.0, sigma=sigma), stock(-100, 0.0)]
    made, carry = build(legs, index=index)
    p = payoff(made, carry)
    assert p.max_profit == pytest.approx(-100.0 * strike, abs=1e-6)
    assert p.max_loss == pytest.approx(-100.0 * strike, abs=1e-6)
    assert not p.profit_unlimited and not p.loss_unlimited and p.breakevens == ()
    x = np.linspace(60.0, 140.0, 41)
    before = pnl_grid(made, carry, [10 / 365], x)[0]
    assert np.allclose(np.diff(before, 2), 0.0, atol=1e-7)


# ---------------------------------------------------------------------- the dividends of stock


def test_a_stock_leg_is_paid_the_dividends_that_go_ex_up_to_a_date() -> None:
    """Decided 2026-12-05 (owner, WP-1.5R). The forward has the dividends taken out, so the
    distribution of the price has them out too; until then the stock leg was charged the fall
    and not paid the cash. A dividend counts from its ex-date on, at its face value."""
    legs = [stock(100, 100.0), call(-1, 105, 1.50)]
    ex = 10 / 365
    made, carry = build(legs, dividends=((ex, 1.80),))
    times = [0.0, 9 / 365, ex, 30 / 365]
    v = values(made, carry, times, [100.0, 90.0])[0]
    assert v.tolist() == [[100.0, 90.0], [100.0, 90.0], [101.8, 91.8], [101.8, 91.8]]
    # The covered call at its expiry: every figure is better by the dividend.
    plain = payoff(*build(legs))
    paid = payoff(made, carry)
    assert plain.breakevens == pytest.approx((98.5,)) and paid.breakevens == pytest.approx((96.7,))
    assert paid.max_profit == pytest.approx(plain.max_profit + 180.0)
    assert paid.at_zero == pytest.approx(plain.at_zero + 180.0)
    # The grid steps up on the ex-date, at every price.
    grid = pnl_grid(made, carry, times, [100.0, 90.0])
    bare = pnl_grid(*build(legs, forwards=(float(carry.forward[0]),)), times, [100.0, 90.0])
    assert (grid - bare)[2:, :] == pytest.approx(np.full((2, 2), 180.0), abs=0.5)
    # Short stock owes it.
    short = [stock(-100, 100.0), put(-1, 95, 1.20)]
    owed = payoff(*build(short, dividends=((ex, 1.80),)))
    assert owed.max_profit == pytest.approx(payoff(*build(short)).max_profit - 180.0)
    # A dividend after the horizon is not in the payoff, and one that is not ahead is not paid.
    late = payoff(*build(legs, dividends=((31 / 365, 1.80),)))
    assert late.breakevens == pytest.approx(plain.breakevens)
    gone = values(*build(legs, dividends=((0.0, 1.80),)), [0.0, 30 / 365], [100.0])[0]
    assert gone.tolist() == [[100.0], [100.0]]


# ---------------------------------------------------------------------- the threshold of a profit
#
# WP-1.7R, part 1a (the review of 2026-12-14): a P/L above 1e-9 dollars was a profit. The P/L of
# a flat piece that lies on zero is computed, and at ten index contracts its rounding passes that:
# 1.86e-9 dollars at a price of zero, and the piece from zero to the first strike read as a
# profit. It needs a typed net price: a market's mids put no flat piece on zero.


def typed(legs: list[tuple[int, str, float]], mids: list[float], limit: float):
    """The line of option legs (quantity, right, strike) of one expiration that are entered at
    a typed net price, as a ticket makes it (``s3t.analysis.ticket._totals``): each leg at its
    mid, and the dollars by which the limit differs from the mids added to the P/L. ``limit``
    is per share of one unit, a credit positive."""
    quantity = np.array([q for q, _, _ in legs], dtype=np.float64)
    n = len(legs)
    made = Legs(
        quantity=quantity,
        multiplier=np.full(n, 100.0),
        stock=np.zeros(n, dtype=bool),
        strike=np.array([k for _, _, k in legs]),
        is_call=np.array([right == "C" for _, right, _ in legs]),
        sigma=np.full(n, math.nan),
        entry=np.array(mids),
    )
    spot = float(legs[0][2])
    carry = Carry(spot, np.full(n, 0.05), np.ones(n), np.full(n, spot), np.ones(n, dtype=bool))
    per = 100.0 * math.gcd(*(abs(q) for q, _, _ in legs))
    mid = -sum(q * 100.0 * m for (q, _, _), m in zip(legs, mids, strict=True)) / per
    with np.errstate(all="ignore"):  # one expiration needs no IV: NaN is not read
        return line_of(made, carry, (limit - mid) * per)


def exactly(legs: list[tuple[int, str, float]], limit: Fraction, prices) -> list[Fraction]:
    """The P/L at these prices in fractions: the limit by the units, and the legs' values."""
    per = 100 * math.gcd(*(abs(q) for q, _, _ in legs))
    out = []
    for x in prices:
        x = Fraction(float(x))
        total = limit * per
        for q, right, k in legs:
            k = Fraction(k)
            total += q * 100 * (max(x - k, 0) if right == "C" else max(k - x, 0))
        out.append(total)
    return out


FLY = [(1, "P", 5950.0), (-2, "P", 6000.0), (1, "P", 6050.0)]
FLY_MIDS = [595.87, 536.315, 192.695]
"""Mids at which ten of the butterfly, typed at a net price of 0, have a computed P/L of
1.862645149230957e-09 dollars at a price of zero (found 2026-12-14)."""


def test_a_flat_piece_on_zero_is_no_profit_at_ten_contracts() -> None:
    ten = typed([(10 * q, right, k) for q, right, k in FLY], FLY_MIDS, 0.0)
    one = typed(FLY, FLY_MIDS, 0.0)
    assert ten.ys[0] > 1e-9 and abs(one.ys[0]) < 1e-9  # the rounding that was read as a profit
    for found, units in ((one, 1), (ten, 10)):
        # A profit between the wings alone: 50 points by 100 a unit at the body.
        assert in_profit(found).tolist() == [False, False, True, False]
        assert figures_of(found).breakevens == (5950.0, 6050.0)
        assert figures_of(found).max_profit == pytest.approx(5000.0 * units)
        # The threshold lies far above the rounding and far below a cent a share of one unit.
        assert 100 * float(np.max(np.abs(found.ys[[0, 1, 3]]))) < found.zero < 1e-4 * units


STRUCTURES = {
    # legs of one unit by the width w around a price, and the typed net price that puts a flat
    # piece of the line on zero (a credit positive)
    "a put butterfly at 0": (lambda b, w: [(1, "P", b - w), (-2, "P", b), (1, "P", b + w)], 0),
    "a put debit spread at its width": (lambda b, w: [(1, "P", b), (-1, "P", b - w)], -1),
    "a box at its width": (
        lambda b, w: [(1, "C", b - w), (-1, "C", b), (1, "P", b), (-1, "P", b - w)],
        -1,
    ),
    "a call credit spread at 0": (lambda b, w: [(-1, "C", b), (1, "C", b + w)], 0),
}
WIDTH = {50.0: 1.0, 412.0: 5.0, 6000.0: 50.0}


@settings(max_examples=300, deadline=None)
@given(
    st.sampled_from(sorted(STRUCTURES)),
    st.sampled_from(sorted(WIDTH)),
    st.one_of(st.integers(1, 10), st.integers(11, 1000)),
    st.lists(st.integers(1, 120_000), min_size=4, max_size=4),
    st.sampled_from((0, 0, 1, -1)),
)
@example("a put butterfly at 0", 6000.0, 10, [119_174, 107_263, 38_539, 1], 0)
def test_a_typed_net_price_is_read_as_exact_arithmetic_reads_it(
    name: str, base: float, units: int, half_cents: list[int], beside: int
) -> None:
    """Typed net prices, quantities up to 1,000 and prices up to 6,000 (what the tests did not
    have): the legs' mids on half cents, the limit on the price that puts a flat piece on zero,
    or a cent a share beside it. Every point of the line is a profit or none as the exact P/L
    says, worked out in fractions."""
    make, widths = STRUCTURES[name]
    one = make(base, WIDTH[base])
    legs = [(units * q, right, k) for q, right, k in one]
    mids = [h / 200 for h in half_cents[: len(legs)]]
    limit = Fraction(widths) * Fraction(WIDTH[base]) + Fraction(beside, 100)
    found = typed(legs, mids, float(limit))
    # The typed limit as the decimal it is: its double differs from it in the last place.
    exact = exactly(legs, limit, found.xs)
    assert in_profit(found).tolist() == [value > 0 for value in exact]
