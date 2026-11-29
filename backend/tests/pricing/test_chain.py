"""IV and spot Greeks of chain contracts in one call (s3t.pricing.chain; MKT-04, WP-1.2)."""

import numpy as np
import pytest

from s3t.pricing.black76 import FAIL_INVALID, FAIL_OK, FAIL_UNIDENTIFIABLE, GREEKS, black_price
from s3t.pricing.carry import implied_pv, proportional_greeks
from s3t.pricing.chain import contract_values
from s3t.pricing.escrowed import escrowed_greeks, escrowed_price
from s3t.pricing.payoff import Carry, Legs, values

# Two underlyings in one call: an index (rows 0-3) and an ETF that pays cash (rows 4-7).
S = np.array([6000.0] * 4 + [600.0] * 4)
K = np.array([5800.0, 6000.0, 6000.0, 6300.0, 580.0, 600.0, 600.0, 630.0])
CALL = np.array([False, False, True, True, False, False, True, True])
TAU = np.array([0.05] * 4 + [0.2] * 4)
R = 0.041
DF = np.exp(-R * TAU)
INDEX = np.array([True] * 4 + [False] * 4)
SIGMA = np.array([0.21, 0.17, 0.165, 0.14, 0.24, 0.2, 0.19, 0.17])
PV = 3.1  # the ETF's dividends before its expiration
F = np.where(INDEX, S * np.exp((R - 0.012) * TAU), (S - PV) / DF)


def prices() -> np.ndarray:
    return black_price(F, K, TAU, DF, SIGMA, CALL)


def test_the_iv_comes_back() -> None:
    got = contract_values(prices(), F, K, TAU, DF, S, CALL, INDEX)
    assert (got.fail == FAIL_OK).all()
    assert got.iv == pytest.approx(SIGMA, abs=1e-9)
    assert tuple(got.greeks) == GREEKS


def test_the_greeks_are_those_of_the_pricing_core() -> None:
    got = contract_values(prices(), F, K, TAU, DF, S, CALL, INDEX)
    i = slice(0, 4)
    index = proportional_greeks(S[i], F[i], K[i], TAU[i], DF[i], SIGMA[i], CALL[i])
    c = slice(4, 8)
    cash = escrowed_greeks(
        S[c], K[c], TAU[c], R, implied_pv(S[c], F[c], DF[c]), 0.0, SIGMA[c], CALL[c]
    )
    for name in GREEKS:
        assert got.greeks[name][i] == pytest.approx(index[name], rel=1e-6, abs=1e-9), name
        assert got.greeks[name][c] == pytest.approx(cash[name], rel=1e-6, abs=1e-9), name


def test_an_etfs_price_on_its_implied_dividends_is_the_forwards() -> None:
    """S - F DF is the PV that makes the escrowed forward equal F."""
    c = slice(4, 8)
    pv = implied_pv(S[c], F[c], DF[c])
    assert pv == pytest.approx(PV)
    assert escrowed_price(S[c], K[c], TAU[c], R, pv, SIGMA[c], CALL[c]) == pytest.approx(
        prices()[c], rel=1e-12
    )


def test_delta_is_against_the_spot() -> None:
    got = contract_values(prices(), F, K, TAU, DF, S, CALL, INDEX)
    h = 0.01
    for i in range(8):
        up, down = S[i] + h, S[i] - h
        # The index keeps its yield (F moves in proportion), the ETF its cash (F moves by 1/DF).
        f_up = F[i] * up / S[i] if INDEX[i] else (up - PV) / DF[i]
        f_down = F[i] * down / S[i] if INDEX[i] else (down - PV) / DF[i]
        moved = black_price(f_up, K[i], TAU[i], DF[i], SIGMA[i], CALL[i]) - black_price(
            f_down, K[i], TAU[i], DF[i], SIGMA[i], CALL[i]
        )
        assert got.greeks["delta"][i] == pytest.approx(moved / (2 * h), rel=1e-5), i


def test_no_greeks_without_an_iv() -> None:
    price = prices()
    price[1] = np.nan  # no quote
    price[5] = 0.5 * (S[5] - K[5])  # a put priced like nothing: below any model price
    bad = F.copy()
    bad[2] = np.nan  # no forward yet
    got = contract_values(price, bad, K, TAU, DF, S, CALL, INDEX)
    for i in (1, 2):
        assert got.fail[i] == FAIL_INVALID
    assert got.fail[5] != FAIL_OK
    for i in (1, 2, 5):
        assert np.isnan(got.iv[i])
        assert all(np.isnan(got.greeks[name][i]) for name in GREEKS)
    keep = [0, 3, 4, 6, 7]
    assert np.isfinite(got.greeks["delta"][keep]).all()


def test_without_a_spot_only_the_greeks_that_need_it_go() -> None:
    spot = S.copy()
    spot[:4] = np.nan  # an index without a trade
    got = contract_values(prices(), F, K, TAU, DF, spot, CALL, INDEX)
    assert got.iv[:4] == pytest.approx(SIGMA[:4], abs=1e-9)
    assert np.isnan(got.greeks["delta"][:4]).all()
    assert np.isfinite(got.greeks["vega"][:4]).all()


def test_the_tick_widens_the_gate() -> None:
    """A far put worth a few cents of extrinsic value: identifiable at a one-cent tick, not at a
    tick of a dime (the gate is half the tick)."""
    k, f, tau, df = np.array([5000.0]), np.array([6000.0]), np.array([0.02]), np.array([0.999])
    sigma = np.array([0.4])
    price = black_price(f, k, tau, df, sigma, np.array([False]))
    assert 0.03 < price[0] < 0.1
    args = (price, f, k, tau, df, np.array([6000.0]), np.array([False]), np.array([True]))
    assert contract_values(*args, tick=np.array([0.01])).fail[0] == FAIL_OK
    assert contract_values(*args, tick=np.array([0.2])).fail[0] == FAIL_UNIDENTIFIABLE


def test_the_rate_derivative_of_a_schedule_reaches_rho() -> None:
    got = contract_values(prices(), F, K, TAU, DF, S, CALL, INDEX)
    dr = np.where(INDEX, 0.0, -0.4)
    with_dr = contract_values(prices(), F, K, TAU, DF, S, CALL, INDEX, dpv_dr=dr)
    assert with_dr.greeks["rho"][:4] == pytest.approx(got.greeks["rho"][:4])
    assert not np.allclose(with_dr.greeks["rho"][4:], got.greeks["rho"][4:])


# ---------------------------------------------------------------------- theta and the P/L grid
#
# The review of 2026-11-28: for a stock whose forward implies a dividend that the schedule does
# not hold, the chain's theta held that value fixed and the grid let it run out in a line.


def _grid_slope(carry: Carry, strike: float, sigma: float, call: bool) -> float:
    """The grid's change of one contract's value with time, a year, at today's price."""
    legs = Legs(
        quantity=np.array([1.0]),
        multiplier=np.array([1.0]),
        stock=np.array([False]),
        strike=np.array([strike]),
        is_call=np.array([call]),
        sigma=np.array([sigma]),
        entry=np.array([0.0]),
    )
    h = 1e-6
    v = values(legs, carry, np.array([0.0, h]), np.array([carry.spot]))
    return float(v[0, 1, 0] - v[0, 0, 0]) / h


@pytest.mark.parametrize("call", [True, False])
def test_theta_is_the_grids_slope_where_the_schedule_holds_no_dividend(call: bool) -> None:
    spot, tau, rate, pv, strike, sigma = 100.0, 60 / 365, 0.04, 3.0, 100.0, 0.25
    df = float(np.exp(-rate * tau))
    forward = (spot - pv) / df  # the forward implies a PV of 3.0
    one = lambda x: np.array([x])  # noqa: E731
    price = black_price(one(forward), one(strike), one(tau), one(df), one(sigma), one(call))
    carry = Carry(
        spot, one(tau), one(df), one(forward), one(False), np.full((1, 0), np.inf), np.zeros((1, 0))
    )
    got = contract_values(
        price,
        one(forward),
        one(strike),
        one(tau),
        one(df),
        one(spot),
        one(call),
        one(False),
        unscheduled=one(True),
    )
    assert got.greeks["theta"][0] == pytest.approx(
        _grid_slope(carry, strike, sigma, call), rel=1e-4
    )
    # The two rules are far apart here: about 0.021 dollars a day on a theta of 0.036.
    held = contract_values(
        price, one(forward), one(strike), one(tau), one(df), one(spot), one(call), one(False)
    )
    assert abs(held.greeks["theta"][0] - got.greeks["theta"][0]) / 365 > 0.01


@pytest.mark.parametrize("call", [True, False])
def test_theta_is_the_grids_slope_with_the_dividend_on_the_schedule(call: bool) -> None:
    spot, tau, rate, strike, sigma = 100.0, 60 / 365, 0.04, 100.0, 0.25
    ex, cash = 30 / 365, 3.0
    df = float(np.exp(-rate * tau))
    forward = (spot - cash * np.exp(-rate * ex)) / df
    one = lambda x: np.array([x])  # noqa: E731
    price = black_price(one(forward), one(strike), one(tau), one(df), one(sigma), one(call))
    carry = Carry(
        spot, one(tau), one(df), one(forward), one(False), np.array([[ex]]), np.array([[cash]])
    )
    got = contract_values(
        price,
        one(forward),
        one(strike),
        one(tau),
        one(df),
        one(spot),
        one(call),
        one(False),
        unscheduled=one(False),
    )
    assert got.greeks["theta"][0] == pytest.approx(
        _grid_slope(carry, strike, sigma, call), rel=1e-4
    )


def test_an_index_takes_no_part_in_the_rule() -> None:
    plain = contract_values(prices(), F, K, TAU, DF, S, CALL, INDEX)
    marked = contract_values(prices(), F, K, TAU, DF, S, CALL, INDEX, unscheduled=np.ones(8, bool))
    for name in GREEKS:
        assert marked.greeks[name][:4] == pytest.approx(plain.greeks[name][:4], rel=0, abs=0), name
    assert not np.allclose(marked.greeks["theta"][4:], plain.greeks["theta"][4:])
