"""The ticket service on the reference market (WP-1.4T): a ticket's prices and their signs, the
Greeks of its position, its payoff figures, the dividends of its stock, its P/L grid on both sides
of an ex-date and of a calendar, a leg without a bid, and the flag of an early assignment.

Every expected number is read from ``market.json``, which a generator outside the application
made (``tools/reference_market.py``). Each tolerance is stated where it is used, with its reason.
"""

from pathlib import Path
from typing import Any

import pytest

from s3t.analysis.ticket import Evaluation, GridRequest
from s3t.pricing.black76 import POLISH_TOL

from .conftest import (
    ARITHMETIC,
    AT,
    BUMP,
    CHAIN,
    FIT,
    FLUSH_AGE_S,
    GRID_READING,
    LAGS,
    READING,
    ROW_AGE_S,
    TICKETS,
    Reference,
    between,
    exact,
    reference,
    stream_symbol,
)

pytestmark = [pytest.mark.anyio, pytest.mark.reference]

YEAR_S = 365 * 86_400
INSTANT_ENDS = (0.0, 600.0)

DOLLARS = 1e-9
"""Dollars. A figure of a ticket is a sum of a few products of doubles of the size of 10,000
dollars: a relative 1e-12 of that, with room."""
BREAKEVEN = 1e-9
"""In price. The application rounds a breakeven to nine decimals (``s3t.pricing.payoff``)."""
CLOSED_FORMS = 1e-9
"""Relative: the pricing core's closed forms against mpmath, as its own tests hold them."""
CENT = 0.005
"""Dollars. A value of the grid is stated in cents (PRC-09): half a cent is the rounding of
that output, not of a quote."""

PLAIN = ["T1", "T2", "T4", "T5", "T6"]


async def evaluated(rig: Reference, name: str) -> tuple[str, Any, Evaluation]:
    """A ticket of the reference with its marks and its payoff."""
    made = await rig.ticket(name)
    view = await rig.tickets.shown(made)
    await rig.tickets.valued(view)
    # A stock's contracts are first computed on its model forward, before any fit. Within
    # ROW_AGE_S each is computed again, on the forward of the fit that has come by then.
    await rig.surface.api.pass_time(ROW_AGE_S)
    return made, view, view.snapshot()


def options(found: Evaluation) -> list[Any]:
    return [mark for mark in found.legs if not mark.leg.stock]


def clock_s(rig: Reference, symbol: str, key: str) -> float:
    """The instant of the chain's last flush, in seconds of the reference: read from the time
    to the settlement that the chain holds (``test_reference_chain`` holds that time)."""
    view = next(iter(rig.chain.service._books[symbol].views))  # pyright: ignore[reportPrivateUsage]
    pricing = view.pricing(key)
    assert pricing is not None
    return round((CHAIN[key]["tau"][0] - pricing.tau) * YEAR_S, 6)


def iv_s(rig: Reference, found: Evaluation) -> float:
    """The instant the legs' IVs were computed at. All of a ticket's contracts are in one book
    and are computed in one flush."""
    symbol = found.ticket.underlying
    instants = {rig.computed(symbol, mark.symbol)[0] for mark in options(found)}
    assert len(instants) == 1, instants
    return instants.pop()


@pytest.mark.parametrize("name", PLAIN)
async def test_the_prices_of_a_ticket_and_their_signs(
    tmp_path: Path, market: None, name: str
) -> None:
    """Per share of one unit, credit positive; ``per`` is the dollars of one point: 100 times
    the units. The quotes are given exactly and do not move, so nothing here has a tolerance
    but the arithmetic of doubles."""
    async with reference(tmp_path) as rig:
        _, _, found = await evaluated(rig, name)
        want, totals = TICKETS[name], found.totals
        assert (totals.units, totals.per) == (want["units"], want["per"])
        assert totals.mid == pytest.approx(want["mid"], rel=ARITHMETIC, abs=0)
        assert totals.natural == pytest.approx(want["natural"], rel=ARITHMETIC, abs=0)
        # The sign: a credit is positive, a debit negative, and the natural is the worse.
        assert (totals.mid > 0) == (name in ("T1", "T6")) and totals.natural < totals.mid
        if want["limit"] is None:
            assert not totals.limit_entered and totals.limit == totals.mid
        else:
            assert totals.limit_entered and totals.limit == want["limit"]
            assert totals.pnl == pytest.approx(want["pnl"], rel=ARITHMETIC, abs=DOLLARS)
        for mark, leg in zip(options(found), want["legs"], strict=True):
            assert (mark.leg.quantity, mark.leg.strike) == (leg["quantity"], leg["strike"])
            assert (mark.bid, mark.ask) == (leg["bid"], leg["ask"])
            assert mark.mid == pytest.approx(leg["mid"], rel=ARITHMETIC, abs=0)
            assert mark.entry == mark.mid and mark.multiplier == 100.0
            assert mark.extrinsic == pytest.approx(leg["extrinsic"], rel=1e-10, abs=0)
        if "stock" in want:
            stock = next(mark for mark in found.legs if mark.leg.stock)
            assert (stock.bid, stock.ask) == (want["stock"]["bid"], want["stock"]["ask"])
            assert stock.mid == want["stock"]["mid"] and stock.multiplier == 1.0


@pytest.mark.parametrize("name", PLAIN)
async def test_the_greeks_of_a_position(tmp_path: Path, market: None, name: str) -> None:
    """PRC-04: a leg's Greek times its multiplier and its signed quantity, positive bought;
    delta in share equivalents, theta in dollars a day, vega in dollars a volatility point. A
    share of stock is a delta of one."""
    async with reference(tmp_path) as rig:
        _, _, found = await evaluated(rig, name)
        want, at = TICKETS[name], iv_s(rig, found)
        for greek in ("delta", "gamma", "theta", "vega"):
            # At the instant the legs were computed at. Each leg is on some forward between
            # the lowest and the highest that the strike pairs imply: the sum lies between
            # the sums on those. Then each leg's own tolerances, as in the chain's tests.
            low, high = exact(want["greeks"][greek], at, 0.0), exact(want["greeks"][greek], at, 1.0)
            room = 0.0
            for leg in want["legs"]:
                row = next(
                    r for r in CHAIN[leg["expiration"]]["rows"] if r["strike"] == leg["strike"]
                )
                side = row[leg["right"]]
                iv_room = (
                    POLISH_TOL
                    * CHAIN[leg["expiration"]]["forward"][0][0]
                    / (100 * side["vega"][0][0])
                )
                room += (
                    abs(leg["quantity"])
                    * 100
                    * (
                        abs(side["per_iv"][greek]) * iv_room
                        + (CLOSED_FORMS + READING) * abs(side[greek][0][0])
                    )
                )
            value = getattr(found.totals, greek)
            assert low - room <= value <= high + room, (name, greek, value, low, high, room)


@pytest.mark.parametrize("name", ["T1", "T2", "T4", "T6"])
async def test_the_payoff_figures_of_one_expiration(
    tmp_path: Path, market: None, name: str
) -> None:
    """PRC-08: maximum profit, maximum loss, breakevens and the value at a price of zero, in
    dollars of the whole ticket, a loss negative. The entry is the mid, or the entered limit
    (T2). With one expiration the line is broken and exact: the figures do not hang on the
    instant."""
    async with reference(tmp_path) as rig:
        _, _, found = await evaluated(rig, name)
        want, payoff = TICKETS[name]["payoff"], found.payoff
        assert payoff is not None and payoff.exact and payoff.horizon == want["horizon"]
        assert (payoff.profit_unlimited, payoff.loss_unlimited) == (False, False)
        assert payoff.max_profit == pytest.approx(want["max_profit"], rel=0, abs=DOLLARS)
        assert payoff.max_loss == pytest.approx(want["max_loss"], rel=0, abs=DOLLARS)
        assert payoff.at_zero == pytest.approx(want["at_zero"], rel=0, abs=DOLLARS)
        assert payoff.max_loss < 0 < payoff.max_profit
        assert payoff.breakevens == pytest.approx(want["breakevens"], rel=0, abs=BREAKEVEN)


async def test_a_stock_leg_is_credited_with_the_dividend_it_receives(
    tmp_path: Path, market: None
) -> None:
    """WP-1.5R, part 1, decision 2. The covered call T4: the dividend of 0.55 goes ex on
    2026-12-07, before the expiration of 2026-12-18. The payoff figures hold it at face value:
    55 dollars on 100 shares, in the maximum profit, the maximum loss and the breakeven."""
    async with reference(tmp_path) as rig:
        _, _, found = await evaluated(rig, "T4")
        want = TICKETS["T4"]
        assert [(day.isoformat(), cash, projected) for day, cash, projected in found.dividends] == [
            (d["ex_date"], d["cash"], True) for d in want["dividends"]
        ]
        assert any("2026-12-07" in note and "0.55" in note for note in found.notes)
        payoff = found.payoff
        assert payoff is not None
        # The reference's own figures without the dividend are 55 dollars lower; the
        # application's are not those.
        credit = 100 * want["dividends"][0]["cash"]
        assert payoff.max_profit == pytest.approx(want["payoff"]["max_profit"], rel=0, abs=DOLLARS)
        assert abs(payoff.max_profit - (want["payoff"]["max_profit"] - credit)) > 50
        assert payoff.breakevens == pytest.approx(want["payoff"]["breakevens"], abs=BREAKEVEN)


async def test_the_payoff_figures_of_a_calendar(tmp_path: Path, market: None) -> None:
    """T5: the later leg is valued by the model at the first expiration, with its IV kept, on
    the forward of a stock whose second dividend is still ahead then. The figures hang on the
    instant of the leg's IV and on the instant of the chain's clock; both are read, and the
    reference is taken between its corners."""
    async with reference(tmp_path) as rig:
        _, _, found = await evaluated(rig, "T5")
        want, payoff = TICKETS["T5"]["payoff"], found.payoff
        assert payoff is not None and not payoff.exact
        assert (payoff.profit_unlimited, payoff.loss_unlimited) == (False, False)
        clock = clock_s(rig, "RFS", want["horizon"])
        expected = between(want["corners"], iv_s(rig, found), clock, INSTANT_ENDS)
        # The quotes stand while the discount factor moves. So the value of the dividends that
        # the later leg's forward implies, S - F DF, is below the schedule's by F (DF now - DF
        # then) after the time of the reference: 4.5e-6 a share at 36 s. How the application
        # shares that out over the dividends is not assumed: the later leg's value moves by
        # less than that (its delta is below one), times 100.
        later = CHAIN[TICKETS["T5"]["legs"][1]["expiration"]]
        drift = 100 * later["forward"][0][0] * (exact(later["df"], clock) - later["df"][0])
        assert 0 < drift < 1e-3
        # The peak is at the strike, which is a point of the application's scan (85 is the
        # 200th of 600 steps to 255): the value there is a closed form.
        room = drift + CLOSED_FORMS * expected["max_profit"]
        assert abs(payoff.max_profit - expected["max_profit"]) <= room
        assert payoff.max_loss == pytest.approx(expected["max_loss"], rel=0, abs=DOLLARS)
        assert payoff.at_zero == pytest.approx(expected["at_zero"], rel=0, abs=DOLLARS)
        # A breakeven is where the curve crosses zero: the value's tolerance over the slope
        # there, which the reference states, and the rounding to nine decimals.
        for got, ref, slope in zip(
            payoff.breakevens, expected["breakevens"], expected["slopes"], strict=True
        ):
            assert abs(got - ref) <= room / abs(slope) + BREAKEVEN, (got, ref)


@pytest.mark.parametrize("name", ["T1", "T4", "T5"])
async def test_the_grid_of_a_ticket(tmp_path: Path, market: None, name: str) -> None:
    """PRC-09. T1: an index, whose forward is its price times a carry that shrinks. T4: stock
    and a call, with instants on both sides of the ex-date of 2026-12-07: the dividend leaves
    the option's forward there and is credited to the stock from there on. T5: a calendar."""
    async with reference(tmp_path) as rig:
        made, _, found = await evaluated(rig, name)
        want = TICKETS[name]["grid"]
        asked = want["request"]
        grid = await rig.tickets.call(
            rig.tickets.service.grid(
                made, GridRequest(asked["low"], asked["high"], asked["prices"], asked["dates"])
            )
        )
        assert grid.prices == pytest.approx(want["prices"], rel=ARITHMETIC)
        horizon = TICKETS[name]["payoff"]["horizon"]
        symbol = TICKETS[name]["underlying"]
        clock = clock_s(rig, symbol, horizon)
        # The instants are evenly spaced from now, by the time to the settlement as of the
        # chain's last flush: the last is the settlement, late by the age of that flush.
        steps = [
            (b - a).total_seconds() for a, b in zip(grid.instants, grid.instants[1:], strict=False)
        ]
        assert max(steps) - min(steps) < 1e-3 and grid.instants[0] == grid.at
        length = (grid.instants[-1] - grid.at).total_seconds()
        assert abs(length - (CHAIN[horizon]["tau"][0] * YEAR_S - clock)) < 1e-3
        assert 0 <= (grid.at - AT).total_seconds() - clock <= FLUSH_AGE_S
        expected = between(want["corners"], iv_s(rig, found), clock, INSTANT_ENDS)
        worst = max(
            abs(value - ref)
            for row, refs in zip(grid.values, expected, strict=True)
            for value, ref in zip(row, refs, strict=True)
        )
        assert worst <= CENT + GRID_READING, worst
        if name == "T4":
            # Both sides of the ex-date: 55 dollars of dividend lie between the columns.
            days = [instant.astimezone(AT.tzinfo).date().isoformat() for instant in grid.instants]
            assert days[2] < "2026-12-07" < days[3]


@pytest.mark.parametrize("name", ["T3a", "T3b"])
async def test_a_leg_without_a_bid_is_valued_by_the_model_at_the_smiles_iv(
    tmp_path: Path, market: None, name: str
) -> None:
    """WP-1.3R, part 2: Black-76 at the smile's IV at the strike, on the chain's forward, time
    and discount factor; not above the ask (T3b: the ask is 0.10 below the model's value). The
    put 2350 lies between quoted strikes, so its IV is read inside the fitted smile."""
    want = TICKETS[name]
    short, long = want["legs"]
    contract = stream_symbol(long["expiration"], long["strike"], long["right"])

    def change(quotes: dict[str, tuple[float, float]]) -> None:
        # The fake states a missing bid as a price of zero without a size.
        quotes[contract] = (0.0, long["ask"])

    async with reference(tmp_path, change=change, no_bid=[contract]) as rig:
        made = await rig.ticket(name)
        view = await rig.tickets.shown(made)
        found = await rig.tickets.until(
            view, lambda e: e.payoff is not None and any(mark.estimated for mark in e.legs)
        )
        sold, bought = options(found)
        assert bought.estimated and not sold.estimated and found.estimated
        assert (bought.iv_source, bought.greeks_source) == ("surface", "surface")
        assert bought.bid != bought.bid and bought.ask == long["ask"]  # no bid: NaN
        if long["capped"]:
            assert bought.mid == long["ask"]
        else:
            # The smile of a fit, read on the chain's clock of a later instant. The chain
            # states the time of the fit; its clock is read as above.
            pricing = view_pricing(rig, long["expiration"])
            fit_s = (pricing.smile_at - AT).total_seconds()
            lag = clock_s(rig, "RFX", long["expiration"]) - fit_s
            expected = between(long["model_corners"], fit_s, lag, LAGS)
            # What an error of the fit of FIT in IV does to the price: the vega.
            room = long["per_bump"] * FIT / BUMP + CLOSED_FORMS * expected
            assert abs(bought.mid - expected) <= room, (bought.mid, expected)
            assert bought.mid < long["ask"]
        assert bought.entry == bought.mid
        # The mid of the ticket takes the model's value; the natural stays the quote's.
        assert found.totals.mid == pytest.approx(sold.mid - bought.mid, rel=ARITHMETIC)
        assert found.totals.mid > 0  # a credit
        assert found.totals.natural == pytest.approx(want["natural"], rel=ARITHMETIC)
        payoff = found.payoff
        assert payoff is not None
        width = 100 * (short["strike"] - long["strike"])
        assert payoff.max_profit == pytest.approx(100 * found.totals.mid, abs=DOLLARS)
        assert payoff.max_loss == pytest.approx(100 * found.totals.mid - width, abs=DOLLARS)


def view_pricing(rig: Reference, key: str) -> Any:
    symbol = "RFX" if key.startswith("RFX") else "RFS"
    view = next(iter(rig.chain.service._books[symbol].views))  # pyright: ignore[reportPrivateUsage]
    pricing = view.pricing(key)
    assert pricing is not None
    return pricing


async def test_the_flag_of_a_call_against_a_dividend(tmp_path: Path, market: None) -> None:
    """PRB-06. T4: the short call 77.5 is in the money, and its time value of 0.57 lies between
    the dividend of 0.55 and twice it: watch. The dollars at stake are the dividend on the
    contract's 100 shares. The dividend is projected, and the flag says so."""
    async with reference(tmp_path) as rig:
        _, _, found = await evaluated(rig, "T4")
        (flag,), (want,) = found.assignments, TICKETS["T4"]["assignment"]
        assert (flag.strike, flag.right, flag.contracts) == (77.5, "call", 1)
        assert flag.state == want["state"] == "watch" and flag.estimated
        assert flag.dollars == pytest.approx(want["dollars"][0], rel=ARITHMETIC)
        assert flag.extrinsic == pytest.approx(100 * want["time_value"], rel=1e-10)
        assert flag.ex_date is not None and flag.ex_date.isoformat() == "2026-12-07"


async def test_the_flag_of_a_put_against_the_interest(tmp_path: Path, market: None) -> None:
    """PRB-06. T6: the short put 97.5 is deep in the money, and its time value of 0.51 is below
    the interest on the strike to the expiration, K (1 - DF) = 0.73: high. The discount factor
    is the curve's, at the chain's clock."""
    async with reference(tmp_path) as rig:
        _, _, found = await evaluated(rig, "T6")
        (flag,), (want,) = found.assignments, TICKETS["T6"]["assignment"]
        assert flag.state == want["state"] == "high" and not flag.estimated
        clock = clock_s(rig, "RFS", want["expiration"])
        assert flag.dollars == pytest.approx(exact(want["dollars"], clock), rel=1e-10)
        assert flag.extrinsic == pytest.approx(100 * want["time_value"], rel=1e-10)


async def test_the_flag_of_a_call_that_is_out_of_the_money(tmp_path: Path, market: None) -> None:
    """PRB-06. T5: the short call 85 is out of the money: low, and no dollars at stake are
    stated, though a dividend goes ex before its expiration (decided 2026-12-06, owner; it was
    difference 4 of WP-1.4T)."""
    async with reference(tmp_path) as rig:
        _, _, found = await evaluated(rig, "T5")
        (flag,), (want,) = found.assignments, TICKETS["T5"]["assignment"]
        assert flag.state == want["state"] == "low" and (flag.strike, flag.right) == (85.0, "call")
        assert want["dollars"] is None and flag.dollars is None
