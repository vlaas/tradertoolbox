"""The Reg-T margin model (PRC-11), ported with it (PRC-03).

Source: `backtester` tests/unit/test_margin_model.py at commit 0a296d2. Unchanged but for: the
imports; one test left out, of the function that reads a contract's name, which is not ported;
two variable names and the order of imports, for this repository's lint.

From the source docstring: margin model against its specification (``docs/BPR.md`` of
`backtester`): the single-step vectors of its section 8, the lifecycle sequences A to H and J of
section 12.6, the naked-base branches of 12.2, and property invariants. Every expected value is
worked out in the test body from the spec formulas (per share, then x M x q); the spec tables are
the independent oracle. The stock-lane section covers the stock rows of section 3.2.

Below the source's tests, and not the source's: the pairing by the legs' quantities against the
source's pairing of one row a contract, which is kept in ``_margin_oracle.py`` (WP-1.7R, part 1a,
2026-12-14).
"""

import math
import time

import _margin_oracle as source  # the pairing as the source has it
import pytest
from _margin_account import (  # tests/pricing is on sys.path (pytest prepend mode)
    SETTLE_1,
    SETTLE_LATER,
    Account,
    marks_from,
    spx,
)
from hypothesis import example, given, settings
from hypothesis import strategies as st

from s3t.pricing.margin import (
    MarginConfig,
    RequirementCache,
    Series,
    _OddLot,
    _pairing_costs,
    _Stock,
    _transport,
    _unit_order,
    accepts_order,
    group_requirement,
    max_loss_at_expiry,
    naked_base,
    naked_unit_req,
    pair_group,
    price_group,
    price_group_maint,
    vertical_unit_req,
)

IBKR = MarginConfig.from_broker("ibkr")
TASTY = MarginConfig.from_broker("tastytrade")
M = 100
PRICE_TOL = 0.01  # the source's tests/conftest.py


def _req(positions, U, marks, cfg=IBKR):
    return group_requirement(positions, U, marks, cfg)


# ---------------------------------------------------------------------------
# §8 worked examples (SPX U = 6,700 unless stated)
# ---------------------------------------------------------------------------


def test_v1_naked_index_put():
    p = spx(6500, "P")
    # base = max(15%·6700 − 200, 10%·6500) = max(805, 650) = 805
    assert naked_base(p, 6700, IBKR) == pytest.approx(805.0)
    assert naked_unit_req(p, 6700, 5.0, IBKR) == pytest.approx((5 + 805) * M)
    assert _req({p: -1}, 6700, {p: 5.0}) == pytest.approx(81_000.0)
    # BPR = Req − credit
    assert 81_000.0 - 5.0 * M == pytest.approx(80_500.0)


def test_v1b_house_20_percent_index():
    cfg = MarginConfig.from_broker("tastytrade", p_index=0.20)
    p = spx(6500, "P")
    # (5 + max(20%·6700 − 200, 650))·100 = (5 + 1140)·100
    assert _req({p: -1}, 6700, {p: 5.0}, cfg) == pytest.approx((5 + 1140) * M)


def test_v2_naked_index_call():
    c = spx(6900, "C")
    # base = max(1005 − 200, 10%·6700 = 670) = 805 → (3 + 805)·100
    assert _req({c: -1}, 6700, {c: 3.0}) == pytest.approx(80_800.0)


def test_v3_strangle_greater_side_plus_other_mark():
    p, c = spx(6500, "P"), spx(6900, "C")
    # put side larger (81,000 > 80,800) → 81,000 + call mark 3·100
    assert _req({p: -1, c: -1}, 6700, {p: 5.0, c: 3.0}) == pytest.approx(81_300.0)


def test_v4_put_credit_spread_is_width():
    s, lg = spx(6500, "P"), spx(6450, "P")
    assert vertical_unit_req(s, lg) == pytest.approx(50 * M)
    assert _req({s: -1, lg: 1}, 6700, {s: 2.5, lg: 1.0}) == pytest.approx(5_000.0)


def test_v5_iron_condor_wider_wing():
    legs = {spx(6500, "P"): -1, spx(6450, "P"): 1, spx(6900, "C"): -1, spx(6950, "C"): 1}
    marks = {s: 1.0 for s in legs}
    assert _req(legs, 6700, marks) == pytest.approx(5_000.0)  # max(50, 50)·100
    unequal = {spx(6500, "P"): -1, spx(6450, "P"): 1, spx(6900, "C"): -1, spx(6930, "C"): 1}
    assert _req(unequal, 6700, {s: 1.0 for s in unequal}) == pytest.approx(5_000.0)  # max(50, 30)


def test_v6_put_broken_wing_butterfly_both_modes():
    legs = {spx(6600, "P"): 1, spx(6550, "P"): -2, spx(6480, "P"): 1}
    marks = {spx(6600, "P"): 12.0, spx(6550, "P"): 8.0, spx(6480, "P"): 3.0}
    # pairing: one short covered by 6600 (debit, 0), the other by 6480 (70 wide)
    assert _req(legs, 6700, marks) == pytest.approx(70 * M)
    # max loss at S = 6480: +120 − 2·70 + 0 = −20 per share → 2,000
    assert max_loss_at_expiry(legs) == pytest.approx(20 * M)
    cfg = MarginConfig.from_broker("ibkr", bwb_mode="max_loss")
    assert _req(legs, 6700, marks, cfg) == pytest.approx(2_000.0)


def test_v7_jade_lizard_sum_and_greater_of():
    p, cs, cl = spx(6500, "P"), spx(6900, "C"), spx(6920, "C")
    legs, marks = {p: -1, cs: -1, cl: 1}, {p: 5.0, cs: 3.0, cl: 1.5}
    rp = (5 + 805) * M  # 81,000
    rcs = 20 * M  # 2,000
    assert _req(
        legs, 6700, marks, MarginConfig.from_broker("ibkr", lizard_mode="sum")
    ) == pytest.approx(rp + rcs)
    # greater_of: max(rp + (3 − 1.5)·100, rcs + 5·100) = max(81,150, 2,500)
    assert _req(legs, 6700, marks) == pytest.approx(max(rp + 150, rcs + 500))
    assert _req(legs, 6700, marks) == pytest.approx(81_150.0)


def test_v8_ratio_spread_debit_vertical_plus_naked():
    lg, s = spx(6550, "P"), spx(6500, "P")
    # one short covered by the higher long (debit → 0), one naked at 81,000
    assert _req({lg: 1, s: -2}, 6700, {lg: 8.0, s: 5.0}) == pytest.approx(81_000.0)


def test_v9_long_call_calendar_zero_and_tastytrade_itm_unpair():
    short = spx(6700, "C", SETTLE_1)
    long = spx(6700, "C", SETTLE_LATER)
    legs, marks = {short: -1, long: 1}, {short: 40.0, long: 80.0}
    assert _req(legs, 6700, marks) == pytest.approx(0.0)  # max(K_long − K_short, 0)
    assert _req(legs, 6700, marks, TASTY) == pytest.approx(0.0)
    # tastytrade: 5 % ITM (U ≥ 1.05·K = 7,035) unpairs → naked short
    U = 7_040.0
    assert _req(legs, U, marks, IBKR) == pytest.approx(0.0)
    assert _req(legs, U, marks, TASTY) == pytest.approx(naked_unit_req(short, U, 40.0, TASTY))


def test_v10_short_box_is_width_cost_to_close_floor_not_modelled():
    legs = {spx(6000, "C"): -1, spx(6500, "C"): 1, spx(6000, "P"): 1, spx(6500, "P"): -1}
    marks = {s: 1.0 for s in legs}
    # two 500-wide credit verticals, same settlement → iron-condor rule max(500, 500)
    assert _req(legs, 6700, marks) == pytest.approx(500 * M)


def test_v11_spy_equity_put_20_percent():
    p = Series("SPY", False, 650.0, SETTLE_1, cls="equity")
    # base = max(20%·670 − 20, 10%·650) = max(114, 65) = 114 → (2 + 114)·100
    assert _req({p: -1}, 670, {p: 2.0}) == pytest.approx(11_600.0)


def test_v12_leveraged_etf_scales_percentage_and_floor():
    p = Series("TQQQ", False, 70.0, SETTLE_1, cls="equity", lev=3.0)
    # p = min(0.6, 1) → 0.6·80 − 10 = 38; floor 0.3·70 = 21 → 38 → (1.5 + 38)·100
    assert _req({p: -1}, 80, {p: 1.5}) == pytest.approx(3_950.0)


def test_v13_low_priced_stock_minimum_and_eod_regt():
    p = Series("XYZ", False, 5.0, SETTLE_1, cls="equity")
    # max(2 − 5, 0.5) = 0.5 → IBKR $2.50 minimum → (0.05 + 2.50)·100
    assert _req({p: -1}, 10, {p: 0.05}) == pytest.approx(255.0)
    eod = MarginConfig.from_broker("ibkr", eod_regt=True)
    assert _req({p: -1}, 10, {p: 0.05}, eod) == pytest.approx(55.0)


def test_v14_tastytrade_official_calendar_no_relief():
    long = Series("ABC", True, 43.0, SETTLE_1, cls="equity")  # Mar, settles first
    short = Series("ABC", True, 43.0, SETTLE_LATER, cls="equity")  # Jun
    # short call: (0.20·40 − 3 + 4)·2·100 = 1,800; the earlier long gives no relief
    assert _req({short: -2, long: 2}, 40, {short: 4.0, long: 3.5}, TASTY) == pytest.approx(1_800.0)


def test_dynamic_check_v1_fall_to_6550():
    p = spx(6500, "P")
    # OTM 50 → 15%·6550 − 50 = 932.5 → (25 + 932.5)·100
    assert _req({p: -1}, 6550, {p: 25.0}) == pytest.approx(95_750.0)


# ---------------------------------------------------------------------------
# §12.2 naked-base branches (per-share, SPX index)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "right,K,U,expected",
    [
        ("P", 6600, 6700, 6600 - 0.85 * 6700),  # main OTM: K − 0.85U
        ("P", 6800, 6700, 0.15 * 6700),  # ITM: 0.15U
        ("P", 6000, 6700, 0.10 * 6000),  # > 5.56 % OTM: 10 % of K
        ("C", 6800, 6700, 1.15 * 6700 - 6800),  # main OTM: 1.15U − K
        ("C", 6600, 6700, 0.15 * 6700),  # ITM
        ("C", 7100, 6700, 0.10 * 6700),  # > 5 % OTM: 10 % of U
    ],
)
def test_naked_base_branches(right, K, U, expected):
    assert naked_base(spx(K, right), U, IBKR) == pytest.approx(expected)


# ---------------------------------------------------------------------------
# §12.6 sequences
# ---------------------------------------------------------------------------


def _assert_state(acct, U, marks, *, req, cum_cash, bp_used, bp_avail=None, is_eod=False):
    st_ = acct.state(U, marks, is_eod=is_eod)
    assert st_["req"] == pytest.approx(req, abs=PRICE_TOL)
    assert st_["cum_cash"] == pytest.approx(cum_cash, abs=PRICE_TOL)
    assert st_["bp_used"] == pytest.approx(bp_used, abs=PRICE_TOL)
    if bp_avail is not None:
        assert st_["bp_avail"] == pytest.approx(bp_avail, abs=PRICE_TOL)
    return st_


def test_seq_A_iron_condor_untested_wing_closed_then_settled():
    a = Account(IBKR)
    P1, P2, C1, C2 = spx(6500, "P"), spx(6450, "P"), spx(6900, "C"), spx(6950, "C")
    a0 = [(P1, -1, 3.0), (P2, 1, 1.5), (C1, -1, 3.6), (C2, 1, 0.6)]
    a.apply_fill(a0)
    _assert_state(a, 6700, marks_from(a0), req=5_000, cum_cash=450, bp_used=4_550)
    m1 = {P1: 14.0, P2: 4.0, C1: 0.15, C2: 0.05}
    _assert_state(a, 6550, m1, req=5_000, cum_cash=450, bp_used=4_550)  # static
    a.apply_fill([(C1, 1, 0.15), (C2, -1, 0.05)])
    _assert_state(a, 6550, m1, req=5_000, cum_cash=440, bp_used=4_560)
    a.settle(SETTLE_1, 6480)  # short 6500P −2,000
    _assert_state(a, 6480, {}, req=0, cum_cash=-1_560, bp_used=1_560)


def test_seq_B_naked_put_growth_deficit_cure_settlement():
    a = Account(IBKR, equity0=100_000)
    P = spx(6500, "P")
    a.apply_fill([(P, -1, 5.0)])
    _assert_state(a, 6700, {P: 5.0}, req=81_000, cum_cash=500, bp_used=80_500, bp_avail=19_500)
    _assert_state(a, 6550, {P: 25.0}, req=95_750, cum_cash=500, bp_used=95_250, bp_avail=4_750)
    s2 = _assert_state(
        a, 6500, {P: 45.0}, req=102_000, cum_cash=500, bp_used=101_500, bp_avail=-1_500
    )
    assert s2["breach"]
    # B3: hedge accepted in deficit because it raises BP_avail
    H = spx(6450, "P")
    m3 = {P: 45.0, H: 28.0}
    assert a.pre_trade_ok([(H, 1, 28.0)], 6500, m3)
    a.apply_fill([(H, 1, 28.0)])
    _assert_state(a, 6500, m3, req=5_000, cum_cash=-2_300, bp_used=7_300, bp_avail=92_700)
    a.settle(SETTLE_1, 6520)
    _assert_state(a, 6520, {}, req=0, cum_cash=-2_300, bp_used=2_300, bp_avail=97_700)


def test_seq_C_hedge_removed_then_short_covered_and_C_prime_rejection():
    P, H = spx(6500, "P"), spx(6450, "P")
    a = Account(IBKR, equity0=100_000)
    a.apply_fill([(P, -1, 5.0), (H, 1, 2.5)])
    _assert_state(
        a, 6700, {P: 5.0, H: 2.5}, req=5_000, cum_cash=250, bp_used=4_750, bp_avail=95_250
    )
    m1 = {P: 9.0, H: 4.5}
    assert a.fill_if_ok([(H, -1, 4.5)], 6650, m1)
    # naked: (9 + max(15%·6650 − 150, 650))·100 = (9 + 847.5)·100
    _assert_state(a, 6650, m1, req=85_650, cum_cash=700, bp_used=84_950, bp_avail=15_050)
    a.apply_fill([(P, 1, 6.0)])
    _assert_state(a, 6660, {}, req=0, cum_cash=100, bp_used=-100, bp_avail=100_100)

    # C': with 50,000 equity the C1 order is rejected (post-trade −34,950 < before)
    b = Account(IBKR, equity0=50_000)
    b.apply_fill([(P, -1, 5.0), (H, 1, 2.5)])
    assert not b.fill_if_ok([(H, -1, 4.5)], 6650, m1)
    _assert_state(b, 6650, m1, req=5_000, cum_cash=250, bp_used=4_750)


def test_seq_D_strangle_side_switch_and_roll():
    P, C = spx(6500, "P"), spx(6900, "C")
    a = Account(IBKR)
    a.apply_fill([(P, -1, 5.0), (C, -1, 3.0)])
    _assert_state(a, 6700, {P: 5.0, C: 3.0}, req=81_300, cum_cash=800, bp_used=80_500)
    # D1: IM_put = (2 + 720)·100 = 72,200; IM_call = (12 + 920)·100 = 93,200 → 93,200 + 200
    _assert_state(a, 6800, {P: 2.0, C: 12.0}, req=93_400, cum_cash=800, bp_used=92_600)
    P2 = spx(6650, "P")
    a.apply_fill([(P, 1, 2.0), (P2, -1, 5.0)])  # roll as one package
    # IM_put(6650) = (5 + max(1020 − 150, 665))·100 = 87,500 < 93,200 → 93,200 + 500
    _assert_state(a, 6800, {P2: 5.0, C: 12.0}, req=93_700, cum_cash=1_100, bp_used=92_600)
    a.settle(SETTLE_1, 6850)
    _assert_state(a, 6850, {}, req=0, cum_cash=1_100, bp_used=-1_100)


def test_seq_E_iron_condor_in_legs_and_account_level_repairing():
    P1, P2, C1, C2 = spx(6500, "P"), spx(6450, "P"), spx(6900, "C"), spx(6950, "C")
    P3, P4 = spx(6400, "P"), spx(6350, "P")
    a = Account(IBKR)
    a.apply_fill([(P1, -1, 5.0), (P2, 1, 2.5)])
    m = {P1: 5.0, P2: 2.5, C1: 3.0, C2: 1.0, P3: 2.0, P4: 1.0}
    _assert_state(a, 6700, m, req=5_000, cum_cash=250, bp_used=4_750)
    a.apply_fill([(C1, -1, 3.0), (C2, 1, 1.0)])
    _assert_state(a, 6700, m, req=5_000, cum_cash=450, bp_used=4_550)  # second wing free
    a.apply_fill([(P3, -1, 2.0), (P4, 1, 1.0)])
    _assert_state(a, 6700, m, req=10_000, cum_cash=550, bp_used=9_450)  # 15,000 standalone
    a.apply_fill([(P1, 1, 1.8), (P2, -1, 0.8)])
    _assert_state(a, 6740, m, req=5_000, cum_cash=450, bp_used=4_550)  # call wing offsets 6400/6350


def test_seq_F_long_calendar_short_settles_itm():
    S, L = spx(6700, "C", SETTLE_1), spx(6700, "C", SETTLE_LATER)
    a = Account(IBKR)
    a.apply_fill([(S, -1, 40.0), (L, 1, 80.0)])
    _assert_state(a, 6700, {S: 40.0, L: 80.0}, req=0, cum_cash=-4_000, bp_used=4_000)
    a.settle(SETTLE_1, 6760)  # short −60·100
    _assert_state(a, 6760, {L: 110.0}, req=0, cum_cash=-10_000, bp_used=10_000)
    a.apply_fill([(L, -1, 110.0)])
    _assert_state(a, 6760, {}, req=0, cum_cash=1_000, bp_used=-1_000)
    # look-ahead: a 5,000 account projects BP_avail −5,000 after the short settles
    b = Account(IBKR, equity0=5_000)
    b.apply_fill([(S, -1, 40.0), (L, 1, 80.0)])
    b.settle(SETTLE_1, 6760)
    assert b.state(6760, {L: 110.0})["bp_avail"] == pytest.approx(-5_000.0)


def test_seq_F_prime_short_calendar_no_relief():
    L, S = spx(6700, "C", SETTLE_1), spx(6700, "C", SETTLE_LATER)
    a = Account(IBKR)
    a.apply_fill([(L, 1, 40.0), (S, -1, 80.0)])
    # naked short ATM: (80 + max(1005, 670))·100
    _assert_state(a, 6700, {L: 40.0, S: 80.0}, req=108_500, cum_cash=4_000, bp_used=104_500)
    a.settle(SETTLE_1, 6760)  # long +60·100
    # (110 + max(15%·6760 − 0, 676))·100 = (110 + 1014)·100
    _assert_state(a, 6760, {S: 110.0}, req=112_400, cum_cash=10_000, bp_used=102_400)


@pytest.mark.parametrize(
    "mode,req0,req1,bp0,bp1",
    [("greater_of", 81_150, 65_880, 80_500, 65_230), ("sum", 83_000, 67_080, 82_350, 66_430)],
)
def test_seq_G_jade_lizard_both_rules(mode, req0, req1, bp0, bp1):
    cfg = MarginConfig.from_broker("ibkr", lizard_mode=mode)
    P, CS, CL = spx(6500, "P"), spx(6900, "C"), spx(6920, "C")
    a = Account(cfg)
    a.apply_fill([(P, -1, 5.0), (CS, -1, 3.0), (CL, 1, 1.5)])
    _assert_state(a, 6700, {P: 5.0, CS: 3.0, CL: 1.5}, req=req0, cum_cash=650, bp_used=bp0)
    # G1: put on the 10 % floor: (0.80 + 650)·100 = 65,080; + net call mark 800 | + width 2,000
    _assert_state(a, 6900, {P: 0.8, CS: 22.0, CL: 14.0}, req=req1, cum_cash=650, bp_used=bp1)
    a.apply_fill([(P, 1, 0.8)])
    _assert_state(a, 6900, {CS: 22.0, CL: 14.0}, req=2_000, cum_cash=570, bp_used=1_430)
    a.settle(SETTLE_1, 6930)  # call spread −30 + 10 = −20 → −2,000
    _assert_state(a, 6930, {}, req=0, cum_cash=-1_430, bp_used=1_430)


@pytest.mark.parametrize("mode,req", [("pairing", 7_000), ("max_loss", 2_000)])
def test_seq_H_broken_wing_butterfly(mode, req):
    cfg = MarginConfig.from_broker("ibkr", bwb_mode=mode)
    H1, S, H2 = spx(6600, "P"), spx(6550, "P"), spx(6480, "P")
    a = Account(cfg)
    a.apply_fill([(H1, 1, 12.0), (S, -2, 8.0), (H2, 1, 3.0)])
    _assert_state(a, 6700, {H1: 12.0, S: 8.0, H2: 3.0}, req=req, cum_cash=100, bp_used=req - 100)
    _assert_state(a, 6560, {H1: 48.0, S: 12.0, H2: 1.0}, req=req, cum_cash=100, bp_used=req - 100)
    a.settle(SETTLE_1, 6470)  # +130 − 2·80 + 10 = −20 → −2,000
    _assert_state(a, 6470, {}, req=0, cum_cash=-1_900, bp_used=1_900)


@pytest.mark.parametrize(
    "repair,req1",
    [("every_bar", 75_700), ("on_change_and_eod", 81_000)],
)
def test_seq_J_pairing_persistence(repair, req1):
    cfg = MarginConfig.from_broker("ibkr", repair=repair)
    S1, L, S2 = spx(6500, "P"), spx(6450, "P"), spx(6400, "P")
    a = Account(cfg)
    a.apply_fill([(S1, -1, 1.0), (L, 1, 0.8), (S2, -1, 0.6)])
    # J0: cheapest = 6450 against 6400 (debit, 0) + 6500 naked (1 + 650)·100
    _assert_state(a, 7000, {S1: 1.0, L: 0.8, S2: 0.6}, req=65_100, cum_cash=80, bp_used=65_020)
    # J1: every_bar re-pairs → 6500/6450 spread 5,000 + 6400 naked (2 + 705)·100 = 75,700;
    #     frozen pairing keeps 6500 naked at (5 + 805)·100 = 81,000
    m1 = {S1: 5.0, L: 3.5, S2: 2.0}
    _assert_state(a, 6700, m1, req=req1, cum_cash=80, bp_used=req1 - 80)
    # J2: end-of-day revaluation re-optimises under both policies
    _assert_state(a, 6700, m1, req=75_700, cum_cash=80, bp_used=75_620, is_eod=True)


# ---------------------------------------------------------------------------
# Config / series mapping
# ---------------------------------------------------------------------------


def test_margin_config_validation():
    with pytest.raises(ValueError, match="broker"):
        MarginConfig.from_broker("schwab")
    with pytest.raises(ValueError, match="repair"):
        MarginConfig(repair="sometimes")
    with pytest.raises(ValueError, match="p_index"):
        MarginConfig(p_index=1.5)
    with pytest.raises(ValueError, match="leverage"):
        MarginConfig(leverage={"X": 0.5})
    assert TASTY.repair == "every_bar" and IBKR.repair == "on_change_and_eod"
    assert (
        MarginConfig.from_broker("tastytrade", repair="on_change_and_eod").repair
        == "on_change_and_eod"
    )


def test_accepts_order_rule():
    assert accepts_order(10.0, 0.0)
    assert accepts_order(-1_500.0, 92_700.0)  # cure
    assert accepts_order(-1_500.0, -1_000.0)  # does not worsen the deficit
    assert not accepts_order(45_250.0, -34_950.0)  # C'


# ---------------------------------------------------------------------------
# Properties
# ---------------------------------------------------------------------------

_strikes = st.integers(min_value=60, max_value=74).map(lambda k: float(k * 100))
_legs = st.lists(
    st.tuples(
        _strikes, st.booleans(), st.integers(min_value=-3, max_value=3).filter(lambda q: q != 0)
    ),
    min_size=1,
    max_size=6,
)


def _book(legs):
    pos: dict[Series, int] = {}
    for K, is_call, q in legs:
        s = spx(K, "C" if is_call else "P")
        pos[s] = pos.get(s, 0) + q
    return {s: q for s, q in pos.items() if q != 0}


@given(_legs, st.floats(min_value=6000, max_value=7400), st.integers(min_value=0, max_value=5))
@settings(max_examples=200)
def test_requirement_is_order_invariant(legs, U, rot):
    pos = _book(legs)
    if not pos:  # legs netted to nothing
        return
    marks = {s: 1.0 + abs(s.strike - U) / 100 for s in pos}
    items = list(pos.items())
    rot %= len(items)
    rotated = dict(items[rot:] + items[:rot])
    assert _req(pos, U, marks) == pytest.approx(_req(rotated, U, marks), rel=1e-12)
    assert _req(pos, U, marks) == pytest.approx(_req(dict(reversed(items)), U, marks), rel=1e-12)


@given(_legs, st.floats(min_value=6000, max_value=7400), st.integers(min_value=1, max_value=4))
@settings(max_examples=200)
def test_requirement_is_homogeneous_in_quantity(legs, U, k):
    pos = _book(legs)
    marks = {s: 1.0 + abs(s.strike - U) / 100 for s in pos}
    scaled = {s: q * k for s, q in pos.items()}
    assert _req(scaled, U, marks) == pytest.approx(k * _req(pos, U, marks), rel=1e-9)


@given(_legs, st.floats(min_value=6000, max_value=7400))
@settings(max_examples=200)
def test_paired_requirement_bounds_expiry_max_loss(legs, U):
    """Width-based requirements are never below the settlement max loss when
    every short is covered (spec §7.1 'max-loss = sanity floor')."""
    pos = _book(legs)
    marks = {s: 1.0 + abs(s.strike - U) / 100 for s in pos}
    dec = pair_group(pos, U, marks, IBKR)
    if dec.n_naked_units:
        return
    ml = max_loss_at_expiry(pos)
    assert not math.isinf(ml)
    assert price_group(dec, U, marks, IBKR) >= ml - PRICE_TOL


@given(
    st.lists(
        st.tuples(
            _strikes,
            st.booleans(),
            st.integers(min_value=-2, max_value=2).filter(lambda q: q != 0),
            st.floats(min_value=0.05, max_value=60.0),
        ),
        min_size=1,
        max_size=6,
    )
)
@settings(max_examples=150)
def test_bp_used_at_flat_equals_minus_realized(fills):
    """Open every leg, then close it at a different price: when flat the
    requirement is 0 and BP_used is minus the realized P&L (spec §12.1)."""
    a = Account(IBKR)
    realized = 0.0
    opened = []
    for K, is_call, q, px in fills:
        s = spx(K, "C" if is_call else "P")
        a.apply_fill([(s, q, px)])
        opened.append((s, q, px))
    for s, q, px in opened:
        close_px = px * 1.5
        a.apply_fill([(s, -q, close_px)])
        realized += q * (close_px - px) * M
    st_ = a.state(6700, {})
    assert st_["req"] == 0.0
    assert st_["bp_used"] == pytest.approx(-realized, abs=PRICE_TOL)


# ---------------------------------------------------------------------------
# Stock lane (P3): shares in a margin group — spec §3.2 stock rows, sequence I
# cells, kb/topics/stock_positions.md § Stock margin parameters
# ---------------------------------------------------------------------------


def _spy(strike: float, right: str, settle=SETTLE_1) -> Series:
    return Series("SPY", right == "C", strike, settle, cls="equity")


def _both(positions, U, marks, cfg=IBKR, shares=0) -> tuple[float, float]:
    """(initial, maintenance) of one group with ``shares`` net shares."""
    dec = pair_group(positions, U, marks, cfg, shares)
    return price_group(dec, U, marks, cfg), price_group_maint(dec, U, marks, cfg)


def _stock_pieces(dec):
    return [c for c in dec.dynamic if isinstance(c, (_Stock, _OddLot))]


def test_long_stock_unhedged_reg_t_50_and_finra_25():
    # 100 SPY at 640: initial 50 %·640·100, maintenance 25 %·640·100
    assert _both({}, 640.0, {}, shares=100) == (pytest.approx(32_000.0), pytest.approx(16_000.0))
    # sequence I pin-at-648 variant: unhedged stock after the long put expires
    assert _both({}, 648.0, {}, shares=100) == (pytest.approx(32_400.0), pytest.approx(16_200.0))
    dec = pair_group({}, 640.0, {}, IBKR, 100)
    assert dec.has_stock and dec.has_dynamic and not dec.has_shorts and dec.n_naked_units == 0
    assert _stock_pieces(dec) == [_Stock(True, None, None, 1)]


def test_sequence_I1_protective_put_caps_maintenance():
    """I1: 100 shares at 640 with the long 645P left: initial 32,000 (a long
    option adds nothing), maintenance min(25 %·640, 10 %·645 + OTM 0)·100."""
    put = _spy(645, "P")
    initial, maint = _both({put: 1}, 640.0, {put: 5.2}, shares=100)
    assert initial == pytest.approx(0.50 * 640 * 100)
    assert maint == pytest.approx(min(0.25 * 640, 0.10 * 645 + max(640 - 645, 0.0)) * 100)
    assert maint == pytest.approx(6_450.0)
    dec = pair_group({put: 1}, 640.0, {put: 5.2}, IBKR, 100)
    assert _stock_pieces(dec) == [_Stock(True, None, put, 1)]


@pytest.mark.parametrize("cfg,addon", [(IBKR, 200.0), (TASTY, 0.0)], ids=["ibkr", "cboe"])
def test_covered_call_otm_ibkr_addon_vs_cboe(cfg, addon):
    """100 shares at 475 with a short 490C marked 2.00: IBKR adds
    max(ITM 0, min(2.00, 475))·100 to the stock's initial; Cboe adds
    nothing; maintenance 25 %·min(475, 490)·100 under both."""
    call = _spy(490, "C")
    initial, maint = _both({call: -1}, 475.0, {call: 2.0}, cfg, shares=100)
    assert initial == pytest.approx(0.50 * 475 * 100 + addon)
    assert maint == pytest.approx(0.25 * min(475.0, 490.0) * 100)
    assert maint == pytest.approx(11_875.0)
    dec = pair_group({call: -1}, 475.0, {call: 2.0}, cfg, 100)
    assert dec.n_naked_units == 0 and _stock_pieces(dec) == [_Stock(True, call, None, 1)]


def test_covered_call_itm_values_stock_at_the_strike():
    call = _spy(490, "C")
    U, m = 500.0, 12.0
    initial, maint = _both({call: -1}, U, {call: m}, shares=100)
    # add-on max(ITM 10, min(12, 500)) = 12
    assert initial == pytest.approx(0.50 * U * 100 + max(U - 490.0, min(m, U)) * 100)
    assert maint == pytest.approx(0.25 * 490.0 * 100)
    cboe_initial, cboe_maint = _both({call: -1}, U, {call: m}, TASTY, shares=100)
    assert cboe_initial == pytest.approx(0.50 * U * 100) and cboe_maint == pytest.approx(maint)


def test_collar_initial_addon_and_protected_maintenance():
    """100 shares at 500, short 520C (3.00), long 480P: IBKR initial adds the
    call's add-on; maintenance min(25 %·min(U, K_call), 10 %·K_put + put
    OTM)·100 — the collar row of spec §3.2."""
    call, put = _spy(520, "C"), _spy(480, "P")
    initial, maint = _both({call: -1, put: 1}, 500.0, {call: 3.0, put: 1.0}, shares=100)
    assert initial == pytest.approx(0.50 * 500 * 100 + max(0.0, min(3.0, 500.0)) * 100)
    assert maint == pytest.approx(min(0.25 * min(500.0, 520.0), 0.10 * 480 + (500 - 480)) * 100)
    assert maint == pytest.approx(6_800.0)
    dec = pair_group({call: -1, put: 1}, 500.0, {call: 3.0, put: 1.0}, IBKR, 100)
    assert _stock_pieces(dec) == [_Stock(True, call, put, 1)]


@pytest.mark.parametrize(
    "cfg,initial_ps,maint_ps",
    [
        (IBKR, max(0.50 * 20, 5.0), max(0.30 * 20, 5.0)),
        (TASTY, max(0.50 * 20, 10.0), max(0.30 * 20, 10.0)),
    ],
    ids=["ibkr", "tastytrade"],
)
def test_short_stock_100_at_20(cfg, initial_ps, maint_ps):
    initial, maint = _both({}, 20.0, {}, cfg, shares=-100)
    assert initial == pytest.approx(initial_ps * 100) and maint == pytest.approx(maint_ps * 100)
    dec = pair_group({}, 20.0, {}, cfg, -100)
    assert _stock_pieces(dec) == [_Stock(False, None, None, 1)]


def test_short_stock_under_5_dollars_is_max_2_50_or_value():
    # FINRA 4210(c)(2): below $5 the greater of $2.50/share and 100 % of value
    assert _both({}, 4.0, {}, shares=-100) == (pytest.approx(400.0), pytest.approx(400.0))
    assert _both({}, 2.0, {}, shares=-100) == (pytest.approx(250.0), pytest.approx(250.0))
    assert _both({}, 2.0, {}, TASTY, shares=-100) == (pytest.approx(250.0), pytest.approx(250.0))


def test_covered_put_on_short_stock_adds_itm_under_ibkr():
    otm_put, itm_put = _spy(18, "P"), _spy(22, "P")
    U = 20.0
    base = max(0.50 * U, 5.0) * 100
    assert _both({otm_put: -1}, U, {otm_put: 0.5}, shares=-100)[0] == pytest.approx(base)
    assert _both({itm_put: -1}, U, {itm_put: 2.5}, shares=-100)[0] == pytest.approx(
        base + (22 - U) * 100
    )
    assert _both({itm_put: -1}, U, {itm_put: 2.5}, TASTY, shares=-100)[0] == pytest.approx(
        max(0.50 * U, 10.0) * 100
    )
    for cfg in (IBKR, TASTY):
        dec = pair_group({itm_put: -1}, U, {itm_put: 2.5}, cfg, -100)
        assert dec.n_naked_units == 0 and _stock_pieces(dec) == [_Stock(False, itm_put, None, 1)]


def test_protective_call_caps_short_stock_maintenance():
    call = _spy(22, "C")
    initial, maint = _both({call: 1}, 20.0, {call: 0.3}, shares=-100)
    assert initial == pytest.approx(max(0.50 * 20, 5.0) * 100)
    assert maint == pytest.approx(min(max(0.30 * 20, 5.0), 0.10 * 22 + (22 - 20)) * 100)
    assert maint == pytest.approx(420.0)


def test_odd_lot_150_shares_two_short_calls_one_covered_one_naked():
    call = _spy(490, "C")
    U, m = 475.0, 2.0
    dec = pair_group({call: -2}, U, {call: m}, IBKR, 150)
    assert dec.n_naked_units == 1
    assert _stock_pieces(dec) == [_Stock(True, call, None, 1), _OddLot(True, 50)]
    nk = naked_unit_req(call, U, m, IBKR)
    assert nk == pytest.approx((m + max(0.20 * U - (490 - U), 0.10 * U)) * 100)
    initial = price_group(dec, U, {call: m}, IBKR)
    assert initial == pytest.approx(0.50 * U * 100 + 200.0 + 0.50 * U * 50 + nk)
    maint = price_group_maint(dec, U, {call: m}, IBKR)
    assert maint == pytest.approx(0.25 * min(U, 490.0) * 100 + 0.25 * U * 50 + nk)


def test_stock_column_competes_with_long_calls_in_the_assignment():
    """A short 520C may take the 530C (credit vertical, 1,000) or the stock
    unit (IBKR add-on 300): the cheaper wins and the 530C is left idle. A
    debit vertical (long 510C, 0) beats the stock column, leaving the unit
    uncovered."""
    s, l_hi, l_lo = _spy(520, "C"), _spy(530, "C"), _spy(510, "C")
    U = 500.0
    marks = {s: 3.0, l_hi: 1.5, l_lo: 8.0}
    dec = pair_group({s: -1, l_hi: 1}, U, marks, IBKR, 100)
    assert _stock_pieces(dec) == [_Stock(True, s, None, 1)] and dec.static_total == 0.0
    assert price_group(dec, U, marks, IBKR) == pytest.approx(0.50 * U * 100 + 300.0)
    dec = pair_group({s: -1, l_lo: 1}, U, marks, IBKR, 100)
    assert _stock_pieces(dec) == [_Stock(True, None, None, 1)] and dec.n_naked_units == 0
    assert price_group(dec, U, marks, IBKR) == pytest.approx(0.50 * U * 100)


def test_protection_goes_to_the_unit_with_the_largest_reduction():
    """200 shares at 500, one short 490C (covers one unit; V = 490), long
    495P and 450P: the 495P (cap 54.5) protects the uncovered unit (base
    125), the 450P (cap 95) the covered one (base 122.5); a 300P (cap 230)
    lowers nothing and protects no unit."""
    call, p495, p450, p300 = _spy(490, "C"), _spy(495, "P"), _spy(450, "P"), _spy(300, "P")
    U = 500.0
    marks = {call: 14.0, p495: 3.0, p450: 0.5, p300: 0.05}
    cap = lambda K: 0.10 * K + max(U - K, 0.0)  # noqa: E731
    one = pair_group({call: -1, p495: 1}, U, marks, IBKR, 200)
    assert set(_stock_pieces(one)) == {_Stock(True, call, None, 1), _Stock(True, None, p495, 1)}
    assert price_group_maint(one, U, marks, IBKR) == pytest.approx((cap(495) + 0.25 * 490) * 100)
    two = pair_group({call: -1, p495: 1, p450: 1}, U, marks, IBKR, 200)
    assert set(_stock_pieces(two)) == {_Stock(True, call, p450, 1), _Stock(True, None, p495, 1)}
    assert price_group_maint(two, U, marks, IBKR) == pytest.approx((cap(495) + cap(450)) * 100)
    far = pair_group({p300: 1}, U, marks, IBKR, 100)
    assert _stock_pieces(far) == [_Stock(True, None, None, 1)]
    assert price_group_maint(far, U, marks, IBKR) == pytest.approx(0.25 * U * 100)


def test_max_loss_clamp_is_skipped_with_shares():
    cfg = MarginConfig.from_broker("ibkr", bwb_mode="max_loss")
    legs = {_spy(500, "P"): 1, _spy(495, "P"): -2, _spy(488, "P"): 1}
    marks = {_spy(500, "P"): 12.0, _spy(495, "P"): 8.0, _spy(488, "P"): 3.0}
    U = 505.0
    pairing = group_requirement(legs, U, marks, IBKR)  # 7-wide credit vertical + debit one
    assert pairing == pytest.approx(700.0)
    assert group_requirement(legs, U, marks, cfg) == pytest.approx(max_loss_at_expiry(legs))
    assert group_requirement(legs, U, marks, cfg, 100) == pytest.approx(pairing + 0.50 * U * 100)


def test_requirement_cache_prices_shares_and_maintenance():
    cache = RequirementCache(IBKR)
    put = _spy(645, "P")
    U = {"SPY": 640.0}
    req = cache.requirement({put: 1}, U, {put: 5.2}, dirty=True, shares_by_group={"SPY": 100})
    assert req == pytest.approx(32_000.0) and cache.has_stock and cache.has_dynamic
    assert cache.maint_cached(U, {put: 5.2}) == pytest.approx(6_450.0)
    # stock only, no option: a group exists for the shares alone
    assert cache.requirement(
        {}, {"SPY": 648.0}, {}, dirty=True, shares_by_group={"SPY": 100}
    ) == pytest.approx(32_400.0)
    assert cache.maint_cached({"SPY": 648.0}, {}) == pytest.approx(16_200.0)
    # nothing at all clears the cache
    assert cache.requirement({}, U, {}, dirty=True, shares_by_group={"SPY": 0}) == 0.0
    assert not cache.has_decomposition and not cache.has_stock


# ---- stock properties --------------------------------------------------------

_spy_strikes = st.integers(min_value=40, max_value=60).map(lambda k: float(k * 10))
_spy_legs = st.lists(
    st.tuples(
        _spy_strikes, st.booleans(), st.integers(min_value=-3, max_value=3).filter(lambda q: q != 0)
    ),
    min_size=0,
    max_size=5,
)
_U = st.floats(min_value=450.0, max_value=550.0)


def _spy_book(legs):
    pos: dict[Series, int] = {}
    for K, is_call, q in legs:
        s = _spy(K, "C" if is_call else "P")
        pos[s] = pos.get(s, 0) + q
    return {s: q for s, q in pos.items() if q != 0}


def _spy_marks(pos, U):
    return {s: 0.5 + abs(s.strike - U) / 50 for s in pos}


@given(_spy_legs, _U)
@settings(max_examples=200)
def test_shares_zero_is_the_options_only_path_and_maint_equals_initial(legs, U):
    pos = _spy_book(legs)
    if not pos:
        return
    marks = _spy_marks(pos, U)
    for cfg in (IBKR, TASTY):
        dec = pair_group(pos, U, marks, cfg)
        assert not dec.has_stock and _stock_pieces(dec) == []
        assert group_requirement(pos, U, marks, cfg, 0) == price_group(dec, U, marks, cfg)
        assert price_group_maint(dec, U, marks, cfg) == price_group(dec, U, marks, cfg)


def _cover(dec) -> dict:
    """How the pairing covered and protected the stock: units by what each lot is written
    against."""
    found: dict = {}
    for piece in _stock_pieces(dec):
        key = (
            (piece.long, None, None, True)
            if isinstance(piece, _OddLot)
            else (piece.long, piece.covered_by, piece.protected_by, False)
        )
        found[key] = found.get(key, 0) + (
            piece.shares if isinstance(piece, _OddLot) else piece.units
        )
    return found


TIED = ([(410.0, True, -1), (500.0, True, -1), (510.0, True, -1)], 451.26138323245675, 2, 2)
"""Found by ``make properties`` on 2026-12-05: three short calls against 200 shares. The 500
and the 510 call both sit on the 10 % floor of the naked requirement, and under the IBKR rules
the add-on of a covered call is its mark, so leaving either naked costs the same initial
requirement. The source's solver, one row a contract, takes the 510 at one size and one of each
at twice the size."""


@given(_spy_legs, _U, st.integers(min_value=-3, max_value=3), st.integers(min_value=1, max_value=3))
@example(*TIED)
@settings(max_examples=200)
def test_stock_requirement_is_homogeneous_in_lots(legs, U, lots, k):
    """Scaling shares (in full units) and every option by ``k`` scales both
    figures by ``k``: the assignment, cover and protection all replicate.

    The source's property, in the source's words and with its two assertions again since
    2026-12-14 (WP-1.7R, part 1a). With the source's solver the second one did not hold where
    two pairings have the same initial requirement: the solver took either, not the same one at
    every size, and the maintenance differs between them (``TIED``, found 2026-12-05; from then
    until 2026-12-14 this property asserted the maintenance only where the pairing repeated).
    The pairing by the legs' quantities settles such a tie the same way at every size."""
    pos = _spy_book(legs)
    shares = 100 * lots
    if not pos and shares == 0:
        return
    marks = _spy_marks(pos, U)
    scaled = {s: q * k for s, q in pos.items()}
    for cfg in (IBKR, TASTY):
        i1, m1 = _both(pos, U, marks, cfg, shares)
        ik, mk = _both(scaled, U, marks, cfg, shares * k)
        assert ik == pytest.approx(k * i1, rel=1e-9, abs=PRICE_TOL)
        assert mk == pytest.approx(k * m1, rel=1e-9, abs=PRICE_TOL)


def test_the_tie_of_2026_12_05_is_settled_the_same_way_at_every_size():
    """The example itself. Until 2026-12-14 this test said that the maintenance hung on the
    solver's choice between two tied pairings, "so that a change of the model that settles the
    tie says so here": the pairing by quantities does. Both figures scale. The source's own
    pairing, kept as the oracle, is still 20 dollars off at twice the size: the difference of
    the two tied calls' marks times 100. At one size the two pairings are the same."""
    legs, U, lots, k = TIED
    pos = _spy_book(legs)
    marks = _spy_marks(pos, U)
    scaled = {s: q * k for s, q in pos.items()}
    i1, m1 = _both(pos, U, marks, IBKR, 100 * lots)
    ik, mk = _both(scaled, U, marks, IBKR, 100 * lots * k)
    assert ik == pytest.approx(k * i1, abs=PRICE_TOL)
    assert mk == pytest.approx(k * m1, abs=PRICE_TOL)
    one = source.pair_group(pos, U, marks, IBKR, 100 * lots)
    many = source.pair_group(scaled, U, marks, IBKR, 100 * lots * k)
    assert _cover(one) == _cover(pair_group(pos, U, marks, IBKR, 100 * lots))
    assert price_group_maint(one, U, marks, IBKR) == pytest.approx(m1, abs=PRICE_TOL)
    assert price_group(many, U, marks, IBKR) == pytest.approx(ik, abs=PRICE_TOL)
    tied = [s for s in pos if s.strike in (500.0, 510.0)]
    spread = abs(marks[tied[0]] - marks[tied[1]]) * 100
    assert spread == pytest.approx(20.0)
    assert abs(price_group_maint(many, U, marks, IBKR) - mk) == pytest.approx(spread, abs=PRICE_TOL)
    # Under the tastytrade rules, which the application runs, the two do not tie.
    i1, m1 = _both(pos, U, marks, TASTY, 100 * lots)
    ik, mk = _both(scaled, U, marks, TASTY, 100 * lots * k)
    assert (ik, mk) == (pytest.approx(k * i1, abs=PRICE_TOL), pytest.approx(k * m1, abs=PRICE_TOL))


@given(
    st.integers(min_value=1, max_value=3),
    st.integers(min_value=1, max_value=4),
    _spy_strikes,
    _U,
    st.floats(min_value=0.05, max_value=40.0),
)
@settings(max_examples=200)
def test_covering_never_costs_more_than_naked(lots, n_calls, K, U, mark):
    """Shares plus short calls never require more than the shares alone plus
    the calls naked: a stock column is an option the assignment may decline."""
    call = _spy(K, "C")
    for cfg in (IBKR, TASTY):
        with_calls, _ = _both({call: -n_calls}, U, {call: mark}, cfg, 100 * lots)
        alone, _ = _both({}, U, {}, cfg, 100 * lots)
        assert with_calls <= alone + n_calls * naked_unit_req(call, U, mark, cfg) + PRICE_TOL


@given(
    st.integers(min_value=1, max_value=99),
    _spy_strikes,
    _U,
    st.floats(min_value=0.05, max_value=40.0),
)
@settings(max_examples=100)
def test_odd_lots_never_cover(shares, K, U, mark):
    call = _spy(K, "C")
    for cfg in (IBKR, TASTY):
        dec = pair_group({call: -1}, U, {call: mark}, cfg, shares)
        assert dec.n_naked_units == 1 and _stock_pieces(dec) == [_OddLot(True, shares)]
        assert price_group(dec, U, {call: mark}, cfg) == pytest.approx(
            _both({}, U, {}, cfg, shares)[0] + naked_unit_req(call, U, mark, cfg)
        )


@given(_spy_legs, _U, st.integers(min_value=-350, max_value=350))
@settings(max_examples=200)
def test_maintenance_never_exceeds_initial(legs, U, shares):
    pos = _spy_book(legs)
    if not pos and shares == 0:
        return
    marks = _spy_marks(pos, U)
    for cfg in (IBKR, TASTY):
        initial, maint = _both(pos, U, marks, cfg, shares)
        assert maint <= initial + PRICE_TOL
        if shares == 0:
            assert maint == initial


# ---------------------------------------------------------------------------
# The pairing by the legs' quantities (WP-1.7R, part 1a, 2026-12-14). Not the
# source's tests: the source's pairing, one row a contract, is the oracle.
# ---------------------------------------------------------------------------

_SETTLES = (SETTLE_1, (SETTLE_1[0], 0), SETTLE_LATER)  # afternoon, the same morning, later
_RULES = (
    IBKR,
    TASTY,
    MarginConfig.from_broker("tastytrade", lizard_mode="sum"),
    MarginConfig.from_broker("ibkr", bwb_mode="max_loss"),
)

Case = tuple[str, tuple[tuple[float, bool, int, int, float], ...], float, int, int]
"""A drawn position: the class of the underlying; legs of strike, call or put, the place of the
settlement in ``_SETTLES``, signed quantity and mark; the underlying's level; the shares; the
place of the rules in ``_RULES``. Two legs of one series add up, and the first one's mark holds."""


@st.composite
def _cases(draw) -> Case:
    """Strikes on a coarse ladder and marks from a few values: two series cost the same often,
    which is where a solver has a choice."""
    base = draw(st.sampled_from((100.0, 500.0, 6000.0)))
    step = base * draw(st.sampled_from((0.01, 0.02, 0.05)))
    settles = draw(st.sampled_from((1, 1, 2, 3)))
    leg = st.tuples(
        st.integers(-4, 4).map(lambda i: base + i * step),
        st.booleans(),
        st.integers(0, settles - 1),
        st.integers(-4, 4).filter(bool),
        st.one_of(
            st.sampled_from((0.5, 1.0, 2.0)), st.integers(5, 3000).map(lambda cents: cents / 100)
        ),
    )
    level = st.one_of(
        st.just(base),
        st.integers(-3, 3).map(lambda i: base + i * step),
        st.floats(0.9 * base, 1.1 * base),
    )
    shares = st.sampled_from((0, 0, 0, 100, 200, -100, -300, 150, -250, 50, 400, 800))
    return (
        draw(st.sampled_from(("index", "equity"))),
        tuple(draw(st.lists(leg, min_size=1, max_size=8))),
        draw(level),
        draw(shares),
        draw(st.integers(0, len(_RULES) - 1)),
    )


def _drawn(case: Case):
    cls, legs, U, shares, rules = case
    pos: dict[Series, int] = {}
    marks: dict[Series, float] = {}
    for strike, is_call, settle, q, mark in legs:
        s = Series("X", is_call, strike, _SETTLES[settle], cls=cls)
        pos[s] = pos.get(s, 0) + q
        marks.setdefault(s, mark)
    return {s: q for s, q in pos.items() if q != 0}, U, marks, shares, _RULES[rules]


def _pieces(dec) -> tuple:
    """What a decomposition holds, whatever the order of its pieces."""
    units: dict[tuple, int] = {}
    for piece in dec.dynamic:
        if isinstance(piece, _OddLot):
            key, n = ("odd", piece.long), piece.shares
        elif isinstance(piece, _Stock):
            key, n = ("stock", piece.long, piece.covered_by, piece.protected_by), piece.units
        else:
            fields = [getattr(piece, name) for name in type(piece).__slots__ if name != "units"]
            key, n = (type(piece).__name__, *fields), piece.units
        units[key] = units.get(key, 0) + n
    return round(dec.static_total, 6), units, dec.n_naked_units


Pairing = list[list[int]]
"""The units of each short series (a row) against each long series, against the stock and left
naked (the columns)."""


def _pairings_of_a_right(
    pos, U, marks, cfg, shares, is_call
) -> tuple[tuple[float, Pairing], tuple[float, Pairing]] | None:
    """The pairing of one right by the quantities and by one row a contract, on the same costs:
    each with its cost; None without a short of that right. The matrix of the second is the
    source's: a row for each short contract, a column for each long contract, each 100 shares
    and each "stay naked". Its assignment is counted by series, so that the two can be
    compared."""
    ordered = sorted(pos.items(), key=lambda kv: _unit_order(kv[0]))
    shorts = [(s, -q) for s, q in ordered if s.is_call == is_call and q < 0]
    longs = [(s, q) for s, q in ordered if s.is_call == is_call and q > 0]
    if not shorts:
        return None
    lots = abs(shares) // 100 if is_call == (shares > 0) else 0
    cost = _pairing_costs([s for s, _ in shorts], [s for s, _ in longs], U, marks, cfg, lots > 0)
    supply = [q for _, q in shorts]
    room = [*(q for _, q in longs), lots, sum(supply)]
    sent, _ = _transport(cost, supply, room)

    def cost_of(units: Pairing) -> float:
        return sum(
            n * c for of, row in zip(units, cost, strict=True) for n, c in zip(of, row, strict=True)
        )

    row_of = [i for i, n in enumerate(supply) for _ in range(n)]
    column_of = [j for j, n in enumerate(room) for _ in range(n)]
    rows = [[cost[i][j] for j in column_of] for i in row_of]
    by_contract = [[0] * len(room) for _ in supply]
    for unit, column in enumerate(source._min_cost_assignment(rows)):
        by_contract[row_of[unit]][column_of[column]] += 1
    return (cost_of(sent), sent), (cost_of(by_contract), by_contract)


def _both_pairings(pos, U, marks, cfg, shares) -> tuple[bool, bool]:
    """Whether the two solvers pair both rights alike, after holding that both are cheapest;
    and whether that pairing leaves an order open: units of one short series against two long
    series at one width above zero (one strike in two settlements). Such verticals are equal
    in the order of the cross-right rules, and the source takes them in the order in which its
    unit rows met their columns, which is the solver's; the pairing by quantities takes the
    earlier settlement first."""
    alike, open_order = True, False
    for is_call in (False, True):
        found = _pairings_of_a_right(pos, U, marks, cfg, shares, is_call)
        if found is None:
            continue
        (by_quantity, sent), (by_contract, assigned) = found
        assert by_quantity == pytest.approx(by_contract, rel=1e-12, abs=1e-9)
        alike = alike and sent == assigned
        ordered = sorted(pos.items(), key=lambda kv: _unit_order(kv[0]))
        shorts = [s for s, q in ordered if s.is_call == is_call and q < 0]
        longs = [s for s, q in ordered if s.is_call == is_call and q > 0]
        for short, units in zip(shorts, sent, strict=True):
            widths = [
                vertical_unit_req(short, lg) for lg, n in zip(longs, units, strict=False) if n
            ]
            open_order = open_order or len({w for w in widths if w > 0}) < sum(
                w > 0 for w in widths
            )
    return alike, open_order


TIES: tuple[tuple[Case, str, tuple[float, float], tuple[float, float]], ...] = (
    # Three short calls against 200 shares under the IBKR rules: the 104 and the 106 call save
    # the same when covered. The initial requirement is one; the maintenance is not.
    (
        (
            "index",
            ((102.0, True, 0, -1, 1.0), (106.0, True, 0, -4, 2.0), (104.0, True, 0, -2, 24.02)),
            91.09474740581962,
            200,
            0,
        ),
        "another pairing",
        (19368.212110872944, 14413.474740581963),
        (19368.212110872944, 10009.474740581962),
    ),
    # Short calls of two strikes on the 10 % floor against 200 shares, and four short puts: the
    # calls left naked become strangles with the puts, and which calls they are changes the
    # initial requirement too.
    (
        (
            "equity",
            (
                (96.0, False, 1, -4, 1.0),
                (106.0, True, 1, 2, 1.0),
                (100.0, True, 0, -2, 13.17),
                (104.0, True, 0, -3, 1.0),
            ),
            90.47053621451526,
            200,
            0,
        ),
        "another pairing",
        (18713.991156467593, 12773.464345741831),
        (19618.69651861275, 12461.169707886984),
    ),
    # No shares, and the same pairing by both solvers: short 525 puts against one long 500 put
    # of their own settlement and three of a later one, verticals of one width. A naked call
    # becomes a lizard with the first of them, and the two longs have other marks.
    (
        (
            "index",
            (
                (525.0, False, 0, -4, 9.8),
                (550.0, False, 0, -2, 6.48),
                (500.0, False, 0, 1, 29.76),
                (475.0, True, 1, -3, 24.78),
                (500.0, False, 2, 4, 24.83),
            ),
            525.0,
            0,
            0,
        ),
        "an open order",
        (35869.0, 35869.0),
        (35376.0, 35376.0),
    ),
)
"""Drawn positions on which the source's result hangs on its solver, each with the initial and
the maintenance requirement of the source's pairing and of the pairing by quantities. Two
kinds (found on 2026-12-14; among 499,918 drawn positions of up to eight legs, 51 of the first
kind, 6 of them with another initial requirement, and 5 of the second with other pieces):

- "another pairing": two pairings of a right cost the same, and the solvers take different
  ones;
- "an open order": the solvers pair alike, with units of one short series against two long
  series of one strike in two settlements. Those verticals are equal in the order of the
  cross-right rules; the source takes them in the order in which its unit rows met their
  columns, the pairing by quantities takes the earlier settlement first."""


@pytest.mark.parametrize("case,kind,by_contract,by_quantity", TIES)
def test_where_the_source_hangs_on_its_solver_the_order_of_the_series_decides(
    case: Case, kind: str, by_contract: tuple[float, float], by_quantity: tuple[float, float]
) -> None:
    """Both pairings are cheapest for the right; the cross-right rules and the maintenance
    price what the solvers leave open differently, in either direction. What each gives is
    pinned, and the pairing by quantities gives the same at twice the size."""
    pos, U, marks, shares, cfg = _drawn(case)
    alike, open_order = _both_pairings(pos, U, marks, cfg, shares)  # both are cheapest
    assert (alike, open_order) == ((True, True) if kind == "an open order" else (False, False))
    old = source.pair_group(pos, U, marks, cfg, shares)
    new = pair_group(pos, U, marks, cfg, shares)
    assert _pieces(old) != _pieces(new)
    for dec, pinned in ((old, by_contract), (new, by_quantity)):
        found = price_group(dec, U, marks, cfg), price_group_maint(dec, U, marks, cfg)
        assert found == pytest.approx(pinned, abs=PRICE_TOL)
    twice = pair_group({s: 2 * q for s, q in pos.items()}, U, marks, cfg, 2 * shares)
    assert price_group(twice, U, marks, cfg) == pytest.approx(2 * by_quantity[0], abs=PRICE_TOL)
    assert price_group_maint(twice, U, marks, cfg) == pytest.approx(
        2 * by_quantity[1], abs=PRICE_TOL
    )


@given(_cases())
@example(TIES[0][0])
@example(TIES[1][0])
@example(TIES[2][0])
@settings(max_examples=300)
def test_the_pairing_by_quantities_gives_what_the_pairing_by_contract_gives(case: Case) -> None:
    """Both pairings are cheapest for each right, always. **Where the two solvers pair both
    rights alike and that pairing leaves no order open, every piece and both requirements are
    the source's:** the rules after the pairing, which run on counts here and on one list entry
    a contract in the source, give the same. What is left is where the source hangs on its
    solver (``TIES``): another pairing of the same cost, or the order of verticals of one short
    series and one width, which the cross-right rules may price differently (the header of
    `s3t.pricing.margin`).

    Until the owner's word of 2026-12-14 on the proposals of the part this property took other
    pieces for a tie and compared nothing more, so a fault of the rules on counts that kept the
    cost would have passed as one. A search of 499,918 drawn positions with the stronger form
    found none: 499,249 paired alike without an open order, each with the source's pieces and
    requirements."""
    pos, U, marks, shares, cfg = _drawn(case)
    if not pos and shares == 0:
        return
    alike, open_order = _both_pairings(pos, U, marks, cfg, shares)
    old = source.pair_group(pos, U, marks, cfg, shares)
    new = pair_group(pos, U, marks, cfg, shares)
    assert (new.has_shorts, new.settle_keys, new.positions, new.has_stock) == (
        old.has_shorts,
        old.settle_keys,
        old.positions,
        old.has_stock,
    )
    if alike and not open_order:
        assert _pieces(new) == _pieces(old)
        for price in (price_group, price_group_maint):
            assert price(new, U, marks, cfg) == pytest.approx(
                price(old, U, marks, cfg), rel=1e-12, abs=PRICE_TOL
            )


def _condor_of(q: int, held: int = 0):
    pos = {spx(5800, "P"): q, spx(5900, "P"): -q - held, spx(6100, "C"): -q, spx(6200, "C"): q}
    return pos, 6000.0, {s: 5.0 + s.strike / 1000 for s in pos}


@pytest.mark.parametrize("held", [0, 1000])
def test_the_work_of_the_pairing_does_not_grow_with_the_quantity(held, monkeypatch) -> None:
    """An iron condor at 1, 100 and 1,000 units, alone and beside 1,000 more of its short put:
    1,000 contracts a leg is the most a ticket allows. The solver finds as many paths at 1,000
    units as at one, and the requirement is that of one unit times the units. With one row a
    contract the requirement of 100 units took 0.2 s and that of 1,000 minutes (the review of
    2026-12-14)."""
    found: list[int] = []

    def counted(cost, supply, room):
        sent, paths = _transport(cost, supply, room)
        found.append(paths)
        return sent, paths

    monkeypatch.setattr("s3t.pricing.margin._transport", counted)
    paths, requirement = {}, {}
    for q in (1, 100, 1000):
        found.clear()
        pos, U, marks = _condor_of(q, held * (q > 1))
        requirement[q] = group_requirement(pos, U, marks, TASTY)
        paths[q] = sum(found)
    assert paths[100] == paths[1000] <= paths[1] + 2 and paths[1] == 2
    if not held:
        assert requirement[1] == 10_000.0  # the wider wing of two that are equal: 100 by 100
        assert requirement[1000] == 1000 * requirement[1]
        assert requirement[100] == 100 * requirement[1]
    else:
        naked = naked_unit_req(spx(5900, "P"), 6000.0, 5.0 + 5.9, TASTY)
        assert requirement[1000] == pytest.approx(1000 * 10_000.0 + 1000 * naked)


def test_the_largest_book_a_ticket_can_hold_is_paired_at_once() -> None:
    """16 series of about 1,000 contracts over two settlements with 1,000,000 shares, the most
    of each that a ticket takes. The bound is wide, for a loaded machine: the pairing takes
    well under a millisecond, and one row a contract would take hours."""
    pos = {}
    for i in range(16):
        s = spx(5000.0 + 100 * (i % 9), "PC"[i % 2], SETTLE_1 if i % 3 else SETTLE_LATER)
        pos[s] = (-1000, 1000, -999, 997, -640, 333)[i % 6]
    marks = {s: 1.0 + abs(s.strike - 6000.0) / 100 for s in pos}
    started = time.perf_counter()
    for cfg in (IBKR, TASTY):
        initial, maint = _both(pos, 6000.0, marks, cfg, 1_000_000)
        assert 0 < maint <= initial + PRICE_TOL
    assert time.perf_counter() - started < 2.0
