"""The chain service on the reference market (WP-1.4T): the clock to the settlement, the discount
factor of a curve that is not flat, the forward of an index with a yield and of a stock with cash
dividends, the IV and the Greeks of every row, both sides, and the expected move.

Every expected number is read from ``market.json``, which a generator outside the application
made (``tools/reference_market.py``). Each tolerance is stated where it is used, with its reason.
"""

from pathlib import Path

import pytest

from analysis.conftest import surfaces
from s3t.analysis.chain import Window
from s3t.pricing.black76 import POLISH_TOL
from s3t.pricing.moves import METHOD

from .conftest import (
    ARITHMETIC,
    AT,
    CHAIN,
    FIT,
    FLUSH_AGE_S,
    MARKET,
    READING,
    REFERENCE,
    exact,
    forward_share,
    info_of,
    inside,
    listed,
    reference,
    row_of,
    span,
)

pytestmark = [pytest.mark.anyio, pytest.mark.reference]

YEAR_S = 365 * 86_400

CLOSED_FORMS = 1e-9
"""Relative. The agreement of the pricing core's closed forms with mpmath that its own tests
hold (``tests/pricing/test_greeks_mpmath.py``, rel 1e-9): a Greek here is such a closed form."""
SYMBOLS = ["RFX", "RFS"]


def iv_tolerance(key: str, side: dict) -> float:
    """The inversion ends when the price is within ``POLISH_TOL`` of the forward
    (``s3t.pricing.black76``): in IV that is the residual over the vega, here the reference's
    (per volatility point, so times 100)."""
    forward = CHAIN[key]["forward"][0][0]
    return POLISH_TOL * forward / (100 * side["vega"][0][0])


@pytest.mark.parametrize("symbol", SYMBOLS)
async def test_the_settlement_instant_and_the_time_to_it(
    tmp_path: Path, market: None, symbol: str
) -> None:
    """REF-05 and the settlement rule: 16:00 New York for a PM-settled expiration, 09:30 for an
    AM-settled one, across the clock change of March; calendar seconds over 365 days."""
    async with reference(tmp_path) as rig:
        view, part = await rig.rows(symbol)
        now = rig.seconds()
        for e in listed(symbol):
            found, want = info_of(part, e["key"]), CHAIN[e["key"]]
            # An instant has no tolerance.
            assert found.settles_at is not None
            assert found.settles_at.isoformat() == want["settles_at"], e["key"]
            assert found.settlement == e["settlement"].lower()
            assert found.multiplier == 100.0
            # The time is of the last flush, which the chain does not state: at most
            # FLUSH_AGE_S before the reading. Between the reference at both ends, then.
            pricing = view.pricing(e["key"])
            assert pricing is not None
            assert inside(pricing.tau, want["tau"], now, FLUSH_AGE_S), (e["key"], pricing.tau)
            # And the time is a whole count of the clock's steps since the reference: no
            # tolerance but the double's. The clock of a test moves in steps of a millisecond
            # at the finest.
            passed = (want["tau"][0] - pricing.tau) * YEAR_S
            assert abs(passed - round(passed, 3)) < 1e-6, (e["key"], passed)


@pytest.mark.parametrize("symbol", SYMBOLS)
async def test_the_discount_factor_of_a_curve_that_is_not_flat(
    tmp_path: Path, market: None, symbol: str
) -> None:
    """The rate of an expiration is the curve's at its time, linear between the knots. None of
    the six is the configured flat rate."""
    async with reference(tmp_path) as rig:
        view, _ = await rig.rows(symbol)
        for e in listed(symbol):
            pricing, want = view.pricing(e["key"]), CHAIN[e["key"]]
            assert pricing is not None
            # The instant of the flush is read from the application's own time, which the
            # test above holds. The arithmetic: one interpolation and one exponential.
            passed = (want["tau"][0] - pricing.tau) * YEAR_S
            assert pricing.df == pytest.approx(exact(want["df"], passed), rel=ARITHMETIC, abs=0)
            assert abs(want["rate"][0] - 0.04) > 0.005  # not the flat default


@pytest.mark.parametrize("symbol", SYMBOLS)
async def test_the_forward_by_parity(tmp_path: Path, market: None, symbol: str) -> None:
    """PRC-05. An index with a dividend yield; a stock with a cash dividend inside the life of
    its options, and one more before the last expiration."""
    async with reference(tmp_path) as rig:
        view, part = await rig.rows(symbol)
        for e in listed(symbol):
            found, want = info_of(part, e["key"]), CHAIN[e["key"]]
            assert found.forward_source == "parity"
            # The forward is the fit's, and the chain states the time of that fit. The quotes
            # stand while the discount factor moves, so after the time of the reference the
            # strike pairs imply forwards that differ a little (1e-9 of the forward at 6 s).
            # No weighting of the pairs is assumed: any of them lies between the lowest and
            # the highest, and so does the application's.
            assert found.smile_at is not None
            fit_s = (found.smile_at - AT).total_seconds()
            assert inside(found.forward, want["forward"], fit_s, 0.0), (
                e["key"],
                found.forward,
                span(want["forward"], fit_s, 0.0),
            )
            pricing = view.pricing(e["key"])
            assert pricing is not None and pricing.forward == found.forward
        index = MARKET["underlyings"][symbol]["kind"] == "index"
        assert part.head is not None
        assert part.head.spot == MARKET["underlyings"][symbol]["price"]
        assert part.head.spot_source == ("trade" if index else "quote")


async def test_the_forward_of_a_stock_before_any_fit(tmp_path: Path, market: None) -> None:
    """Until a fit has read the quotes, a stock's forward is the model's: the price less the
    present value of the dividends of the schedule, grown at the expiration's rate. The time to
    a dividend is whole days over 365, and one rate discounts it."""
    async with reference(tmp_path) as rig:
        keys = [e["key"] for e in listed("RFS")]
        view = await rig.chain.open("RFS", *(Window(key) for key in keys))
        part, now = view.snapshot(), rig.seconds()
        for key in keys:
            found = info_of(part, key)
            assert found.forward_source == "model", key
            # The chain does not state the instant of this forward: between the reference at
            # the start and at the reading, 1.6e-9 of the forward apart after a second. A
            # dividend discounted from half a day earlier or later would be 4.5e-7 off.
            assert inside(found.forward, CHAIN[key]["model_forward"], now, now), (
                key,
                found.forward,
            )
            assert [(d.ex_date.isoformat(), d.amount, d.projected) for d in found.ex_dividends] == [
                (d["ex_date"], d["cash"], True) for d in CHAIN[key]["dividends"]
            ]


@pytest.mark.parametrize("symbol", SYMBOLS)
async def test_the_iv_of_every_row_on_both_sides(tmp_path: Path, market: None, symbol: str) -> None:
    """Black-76 on the forward and the discount factor, inverted from the mid. Each contract is
    compared at the instant and on the forward it was computed with, read from the chain's book:
    what is left is the inversion's own stopping rule."""
    async with reference(tmp_path) as rig:
        _, part = await rig.rows(symbol)
        for e in listed(symbol):
            for want in CHAIN[e["key"]]["rows"]:
                row = row_of(part, e["key"], want["strike"])
                for right, side in (("call", row.call), ("put", row.put)):
                    assert side is not None and side.source == "own"
                    at, forward = rig.computed(symbol, side.symbol)
                    expected = exact(want[right]["iv"], at, forward_share(e["key"], forward, at))
                    room = iv_tolerance(e["key"], want[right]) + READING * expected
                    assert abs(side.iv - expected) <= room, (e["key"], want["strike"], right)
                # The IV of a strike is its out-of-the-money side's.
                otm = row.call if want["otm"] == "call" else row.put
                assert otm is not None and row.iv == otm.iv and row.iv_source == "own"


@pytest.mark.parametrize("symbol", SYMBOLS)
async def test_the_greeks_of_every_row_on_both_sides(
    tmp_path: Path, market: None, symbol: str
) -> None:
    """Trader units per share (PRC-04): delta a fraction, gamma per dollar, theta per calendar
    day, vega per volatility point. An index against its level with the yield of its forward
    held fixed; a stock by the escrowed model, the spot fixed while time passes. The reference
    of each Greek is mpmath's derivative of the price."""
    async with reference(tmp_path) as rig:
        _, part = await rig.rows(symbol)
        for e in listed(symbol):
            for want in CHAIN[e["key"]]["rows"]:
                row = row_of(part, e["key"], want["strike"])
                for right, side in (("call", row.call), ("put", row.put)):
                    assert side is not None
                    at, forward = rig.computed(symbol, side.symbol)
                    share = forward_share(e["key"], forward, at)
                    for name in ("delta", "gamma", "theta", "vega"):
                        expected = exact(want[right][name], at, share)
                        # The IV's own tolerance, as far as it moves the Greek; the closed
                        # form against mpmath; the reading of the frozen value.
                        room = abs(want[right]["per_iv"][name]) * iv_tolerance(
                            e["key"], want[right]
                        ) + (CLOSED_FORMS + READING) * abs(expected)
                        assert abs(getattr(side, name) - expected) <= room, (
                            e["key"],
                            want["strike"],
                            right,
                            name,
                            getattr(side, name),
                            expected,
                        )


@pytest.mark.parametrize("symbol", SYMBOLS)
async def test_the_expected_move(tmp_path: Path, market: None, symbol: str) -> None:
    """0.6 of the straddle at the strike nearest the forward, 0.3 of the next strangle, 0.1 of
    the one after, of the mids. The quotes do not move: sums of six mids, nothing else."""
    async with reference(tmp_path) as rig:
        _, part = await rig.rows(symbol)
        for e in listed(symbol):
            found, want = info_of(part, e["key"]), CHAIN[e["key"]]
            assert found.expected_move_method == METHOD
            assert found.expected_move == pytest.approx(
                want["expected_move"], rel=ARITHMETIC, abs=0
            )


@pytest.mark.parametrize("symbol", SYMBOLS)
async def test_the_smile_of_an_expiration_in_use_is_the_given_one(
    tmp_path: Path, market: None, symbol: str
) -> None:
    """PRC-06 on quotes that lie on a smile of the fit's own family: the fit comes back to it.
    Every number that is read from the smile rests on this (``FIT``)."""
    async with reference(tmp_path) as rig:
        view, part = await rig.rows(symbol, smiles=True)
        worst = 0.0
        for e in listed(symbol):
            found, want = info_of(part, e["key"]), CHAIN[e["key"]]
            pricing = view.pricing(e["key"])
            assert pricing is not None and pricing.smile is not None, e["key"]
            assert found.smile_model == "svi" and not found.smile_loose
            assert found.smile_at is not None
            fit_s = (found.smile_at - AT).total_seconds()
            share = forward_share(e["key"], pricing.smile.forward, fit_s)
            marginal = pricing.smile.marginal()
            assert marginal is not None
            for row in want["rows"]:
                given = exact(row[row["otm"]]["iv"], fit_s, share)
                worst = max(worst, abs(float(marginal.iv(row["strike"])) - given))
            # The at-the-money IV of a smile is its IV at the forward.
            assert abs(found.atm_iv - exact(want["atm_iv"], fit_s)) <= FIT, e["key"]
            assert found.smile_rmse <= FIT
        assert worst <= FIT, worst


@pytest.mark.parametrize("symbol", SYMBOLS)
async def test_the_at_the_money_iv_of_an_expiration_without_a_smile(
    tmp_path: Path, market: None, symbol: str
) -> None:
    """An expiration that no ticket uses has no smile. Its at-the-money IV is the IV of the
    quoted strike nearest the forward in log-moneyness (decided 2026-12-06, owner; it was
    difference 1 of WP-1.4T): 16.84 % at 2500 for RFXW:2026-12-11, where the smile at the
    forward of 2492.06 has 16.99 %. The IV is of the fit's own instant and forward."""
    async with reference(tmp_path) as rig:
        _, part = await rig.rows(symbol)
        for e in listed(symbol):
            found, want = info_of(part, e["key"]), CHAIN[e["key"]]
            assert found.smile_model is None and found.smile_at is not None
            fit_s = (found.smile_at - AT).total_seconds()
            share = forward_share(e["key"], found.forward, fit_s)
            expected = exact(want["atm_iv_nearest"], fit_s, share)
            row = next(r for r in want["rows"] if r["strike"] == want["atm_iv_nearest_strike"])
            room = iv_tolerance(e["key"], row[row["otm"]]) + READING * expected
            assert abs(found.atm_iv - expected) <= room, (e["key"], found.atm_iv, expected)
        # Not the smile's at the forward: for the first expiration of the index the two are
        # 0.15 volatility points apart, a hundred thousand times the tolerance.
        first = CHAIN[listed("RFX")[0]["key"]]
        assert abs(first["atm_iv_nearest"][0][0] - first["atm_iv"][0]) > 1e-3


async def test_the_curve_from_quoted_yields(tmp_path: Path) -> None:
    """REF-01, an addition of WP-1.4T. Made-up yields as FRED states them, in percent, become
    continuous rates per 365-day year: SOFR act/360 compounded daily, a bill's discount rate
    act/360, a bill's investment yield simple act/365 over its tenor, the one-year yield
    semiannual. Each conversion is a logarithm and a product: the arithmetic of doubles."""
    stated = REFERENCE["fred"]
    async with surfaces(tmp_path, start=AT) as rig:
        backend = rig.api.backend
        directory = backend.config.paths.rates_dir
        directory.mkdir(parents=True, exist_ok=True)
        for series, percent in stated["inputs"]["percent"].items():
            text = f"observation_date,{series}\n{stated['inputs']['observed']},{percent}\n"
            (directory / f"{series}.csv").write_text(text)
        await backend.rates.load()
        curve = backend.rates.curve(AT)
        assert curve.source == "curve"
        want = sorted((knot["days"], knot["rate"]) for knot in stated["knots"].values())
        assert list(curve.days) == [days for days, _ in want]
        assert list(curve.rates) == pytest.approx([rate for _, rate in want], rel=ARITHMETIC)
