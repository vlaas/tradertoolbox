"""The market-implied numbers on the reference market (WP-1.4T): POP, expected P/L and CVaR at
the first expiration, below and touch per short strike and breakeven, the probability below a
price at an expiration and before it, and a number that is read from a fit that could not be
made again.

The reference takes the distribution from the given smile by differentiating call prices in
mpmath (Breeden and Litzenberger), not from the application's closed forms. The application
reads the smile it has fitted to the quotes: each number may differ by what an error of the fit
of ``FIT`` in IV does to it, which the generator states for an error of ``BUMP``.
"""

from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest

from analysis.conftest import InPlace
from s3t.analysis.probability import Probability
from s3t.analysis.ticket import BelowRequest, Evaluation

from .conftest import (
    AT,
    BUMP,
    DATED_DRIFT,
    DOLLAR_READING,
    FIT,
    FLUSH_AGE_S,
    LAGS,
    OLD_LAGS,
    PERCENT_READING,
    TICKETS,
    Reference,
    between,
    reference,
)

pytestmark = [pytest.mark.anyio, pytest.mark.reference]

CLOSED_FORMS = 1e-9
"""Relative: the application's closed forms of the smile against the reference's numerical
derivative of a price in 40 digits."""
MODEL = "market_implied"
IMPLIED = ["T1", "T4", "T6"]


def implied(found: Evaluation) -> list[Probability]:
    return [p for p in found.probabilities if p.model == MODEL]


def has_numbers(found: Evaluation) -> bool:
    return any(p.kind == "pop" and p.value is not None for p in implied(found))


async def numbers(rig: Reference, name: str) -> tuple[str, Any, Evaluation]:
    made = await rig.ticket(name)
    view = await rig.tickets.shown(made)
    return made, view, await rig.tickets.until(view, has_numbers, 120)


def key_of(name: str, number: Probability) -> str:
    """The reference's name of a number of the application."""
    if number.kind not in ("below", "touch"):
        return number.kind
    corners = TICKETS[name]["implied"]["corners"]
    assert number.level is not None
    index = next(
        i
        for i in range(4)
        if f"level_{i}" in corners
        and abs(corners[f"level_{i}"][0][0] - number.level) < 1e-6
        and f"{number.kind}_{i}_{number.level_of}" in corners
    )
    return f"{number.kind}_{index}_{number.level_of}"


def expected(
    name: str, key: str, number: Probability, ends: list[float] = LAGS, part: str = "corners"
) -> tuple[float, float, float]:
    """The lowest and the highest that the reference gives for a number, and its tolerance. The
    number states the time of its fit and the time of its data. The time to the settlement is
    the chain's, of its last flush: up to ``FLUSH_AGE_S`` before the data."""
    assert number.fit_at is not None and number.value is not None
    fit_s = (number.fit_at - AT).total_seconds()
    lag = (number.at - number.fit_at).total_seconds()
    corners = TICKETS[name]["implied"][part][key]
    reads = [between(corners, fit_s, max(lag - age, ends[0]), ends) for age in (0.0, FLUSH_AGE_S)]
    reading = DOLLAR_READING if number.kind in ("expected_pl", "cvar") else PERCENT_READING
    room = (
        TICKETS[name]["implied"]["per_bump"][key] * FIT / BUMP
        + reading
        + CLOSED_FORMS * abs(reads[0])
    )
    return min(reads), max(reads), room


@pytest.mark.parametrize("name", IMPLIED)
async def test_pop_cvar_below_and_touch(tmp_path: Path, market: None, name: str) -> None:
    """PRB-04, PRB-05. POP is one less the probability of a P/L at or below zero; the CVaR is
    the mean of the worst 5 %, and the maximum loss itself where that loss is likelier than the
    tail (T1). Below a level: the smile's distribution. Touch: first passage at the level's own
    IV, from the price of the underlying with the drift of the forward."""
    async with reference(tmp_path) as rig:
        _, _, found = await numbers(rig, name)
        seen = set()
        for number in implied(found):
            if number.kind == "expected_pl":
                continue
            key = key_of(name, number)
            low, high, room = expected(name, key, number)
            assert number.value is not None
            assert low - room <= number.value <= high + room, (name, key, number.value, low, high)
            assert number.not_live == 0
            seen.add(number.kind)
        assert seen == {"pop", "cvar", "below", "touch"}
        # A projected dividend that the stock is credited with makes the numbers estimated.
        pop = next(p for p in implied(found) if p.kind == "pop")
        assert pop.estimated == (name == "T4") and not pop.unreliable


@pytest.mark.parametrize("name", IMPLIED)
async def test_the_expected_pl_is_the_mean_of_the_pl_at_the_expiration(
    tmp_path: Path, market: None, name: str
) -> None:
    """The mean, under the smile's distribution, of the P/L at the expiration as the payoff has
    it: the entry is not carried to the expiration and the payoff is not discounted (decided
    2026-12-06, owner; it was difference 2 of WP-1.4T). So a ticket entered at the smile's own
    value does not have nothing: T1 has -6.36 dollars, the interest on its credit."""
    async with reference(tmp_path) as rig:
        _, _, found = await numbers(rig, name)
        number = next(p for p in implied(found) if p.kind == "expected_pl")
        low, high, room = expected(name, "expected_pl", number)
        assert number.value is not None
        assert low - room <= number.value <= high + room, (name, number.value, low, high)
        if name == "T1":
            assert -6.5 < number.value < -6.2


async def test_a_defined_risk_ticket_is_not_marked_for_a_flat_piece(
    tmp_path: Path, market: None
) -> None:
    """T1 is a put spread: beyond the fitted strikes its P/L is flat on both sides. Its
    expected P/L was marked `estimated`, "where the P/L still changes with the price", by a
    computed slope of about 1e-13 on the flat piece (found 2026-12-06, WP-1.4T; mended
    2026-12-08, the backend session)."""
    async with reference(tmp_path) as rig:
        _, _, found = await numbers(rig, "T1")
        mean = next(p for p in implied(found) if p.kind == "expected_pl")
        risk = next(p for p in implied(found) if p.kind == "cvar")
        assert mean.value is not None and risk.value is not None
        assert not mean.estimated and not any("still changes" in n for n in mean.notes)
        assert not risk.unreliable and not any("still changes" in n for n in risk.notes)


async def test_a_number_of_a_fit_that_could_not_be_made_again(tmp_path: Path, market: None) -> None:
    """WP-1.5R, part 1, decision 1. T1, half a day after its fit: the machine slept, and the
    pool that fits does not answer. The numbers are read from the old fit with its IV kept and
    the time of now, they name the time of that fit, and they are unreliable. Read with the
    fit's total variance kept instead, they would be the numbers of the fit's own time, which
    are far outside the tolerance here."""
    pool = InPlace()
    async with reference(tmp_path, pool=pool) as rig:
        _, view, found = await numbers(rig, "T1")
        before = {key_of("T1", p): p for p in implied(found) if p.kind != "expected_pl"}
        pool.error = RuntimeError("the pool does not answer")
        rig.clock._wall_start += timedelta(seconds=OLD_LAGS[0])  # pyright: ignore[reportPrivateUsage]
        await rig.surface.api.pass_time(40.0)
        found = view.snapshot()
        compared = 0
        for number in implied(found):
            if number.kind == "expected_pl" or number.value is None:
                continue
            key = key_of("T1", number)
            assert number.fit_at is not None and number.fit_at == before[key].fit_at, key
            assert OLD_LAGS[0] < (number.at - number.fit_at).total_seconds() < OLD_LAGS[1]
            assert number.unreliable, key
            low, high, room = expected("T1", key, number, OLD_LAGS, "old_corners")
            assert low - room <= number.value <= high + room, (key, number.value, low, high)
            if number.kind != "cvar":  # the CVaR is the maximum loss at both times
                fresh = TICKETS["T1"]["implied"]["corners"][key][0][0]
                assert abs(number.value - fresh) > 1000 * room, key
            compared += 1
        assert compared == len(before) == 6


async def columns_below(rig: Reference, name: str) -> tuple[Any, list[float]]:
    """The answer of the below route for a ticket of the reference, once every column has its
    values, and for each value how far it lies outside the reference and its tolerance (zero
    or less: inside). The smiles of the expirations around a date are asked by the first call
    and come a little later."""
    want = TICKETS[name]["below"]
    asked = want["request"]
    made, _, _ = await numbers(rig, name)
    request = BelowRequest(
        asked["low"], asked["high"], asked["prices"], asked["dates"], expiration=want["expiration"]
    )
    below = await rig.tickets.call(rig.tickets.service.below(made, request))
    for _ in range(12):
        if all(column.values is not None for column in below.columns):
            break
        await rig.surface.api.pass_time(5.0)
        below = await rig.tickets.call(rig.tickets.service.below(made, request))
    assert below.model == MODEL and below.prices == pytest.approx(want["prices"], rel=1e-12)
    first, later = below.columns[0], below.columns[1:]
    # The first column is now, which has no distribution: a price is above the underlying's
    # or below it.
    assert first.at == below.at and set(first.values or ()) <= {0.0, 100.0}
    length = (below.columns[-1].at - below.at).total_seconds()
    for column, share in zip(later, want["fractions"], strict=True):
        assert (column.at - below.at).total_seconds() == pytest.approx(length * share, abs=1e-3)
    outside = []
    for j, column in enumerate(later):
        assert column.values is not None and column.fit_at is not None, column.reason
        fit_s = (column.fit_at - AT).total_seconds()
        lag = (below.at - column.fit_at).total_seconds()
        worst = -1.0
        for i, value in enumerate(column.values):
            corners = [[cols[j][i] for cols in row] for row in want["corners"]]
            reads = [
                between(corners, fit_s, max(lag - age, LAGS[0]), LAGS) for age in (0.0, FLUSH_AGE_S)
            ]
            room = want["per_bump"][j][i] * FIT / BUMP + PERCENT_READING
            room += CLOSED_FORMS * reads[0]
            if j < len(later) - 1:  # a date before the expiration
                room += DATED_DRIFT * (fit_s + lag)
            worst = max(worst, min(reads) - room - value, value - max(reads) - room)
        outside.append(worst)
    return below, outside


@pytest.mark.parametrize("name", ["T1", "T6"])
async def test_the_probability_below_a_price_at_an_expiration(
    tmp_path: Path, market: None, name: str
) -> None:
    """PRB-15, the last column: the distribution of the expiration's own smile."""
    async with reference(tmp_path) as rig:
        _, outside = await columns_below(rig, name)
        assert outside[-1] <= 0.0, outside


async def test_the_probability_below_a_price_of_a_stock_before_an_expiration(
    tmp_path: Path, market: None
) -> None:
    """PRB-15. T6 at its second expiration: one date before the first expiration, whose IV is
    kept at the same forward moneyness, and one between the two, where total variance is linear
    in time. The forward at a date is the model forward to it: the dividend that has gone ex by
    then is out of it."""
    async with reference(tmp_path) as rig:
        below, outside = await columns_below(rig, "T6")
        assert all(column.interpolated for column in below.columns[1:-1])
        assert max(outside) <= 0.0, outside


async def test_the_probability_below_a_price_of_an_index_before_an_expiration(
    tmp_path: Path, market: None
) -> None:
    """PRB-15. T1: both dates lie before the first expiration. The forward of an index at a
    date is the one of its yield at the curve's rate of that date, S exp((r(t) - q) t). The
    reference had the first forward's carry in proportion to the time until 2026-12-06, which
    is 0.016 percentage points off on this curve (difference 3 of WP-1.4T; the reference was
    the one that was wrong)."""
    async with reference(tmp_path) as rig:
        _, outside = await columns_below(rig, "T1")
        assert max(outside[:-1]) <= 0.0, outside
