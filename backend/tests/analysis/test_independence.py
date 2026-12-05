"""A number does not depend on what else is open (WP-1.4D, part 2; decided 2026-12-02).

The demand follows the need, so what is subscribed differs with every window, ticket and scroll.
A number of a ticket must not: it reads the quotes of its own expirations, fitted by themselves.
The same ticket is valued twice on the same market at the same instant, once alone and once with
another window, another ticket, a question about a date and 1,000 pairs that the feed holds
after a release, and three things are compared:

- **what the fit was handed** for the ticket's expiration: the same strikes and the same quotes,
  to the last bit;
- **a cold fit** of what each run handed over, the other expirations beside it: the same smile,
  to the last bit;
- **the numbers** of the ticket: the same within a stated tolerance, not to the bit. The service
  starts a fit from the one before, and the two runs have fitted at other moments before.

A budget that is too short for the smile gives a reason and no value, never a value from the
part of the smile that was granted.

The market does not move here (after the close), so that the quotes of the two runs are the same
whenever they came.
"""

import math
import pickle
from pathlib import Path

import numpy as np
import pytest

from s3t.analysis.chain import Asked, Window
from s3t.analysis.implied import MODEL
from s3t.analysis.probability import Probability
from s3t.analysis.ticket import BelowRequest, Body, Leg
from s3t.pricing.surface import Settings, Slice, SliceInput, fit_slices
from s3t.subs.feed import NOTHING

from .conftest import SMALL, InPlace
from .test_ticket_needs import number
from .test_ticket_service import TicketRig, condor, tickets

pytestmark = pytest.mark.anyio

AT_S = 120.0
"""Seconds after the start at which both runs fit and are compared."""
HOLDING = "[subscriptions]\nhold_s = 900.0\n" + SMALL
"""A hold longer than the test, so that the released pairs are still held when it compares."""
PERCENT, DOLLARS = 0.01, 0.05
"""The tolerance of the numbers: a hundredth of a percentage point, and five cents of a ticket
worth some hundred dollars. Measured 2026-12-04 on the synthetic market: the largest differences
were 0.0001 points and 0.0001 dollars."""


async def _others(rig: TicketRig, key: str) -> None:
    """What else can be open: 1,000 pairs of another underlying held after a release, a window
    and rows of the list of the same underlying, another ticket on the same expiration and the
    ones around it, and a question about a date."""
    backend = rig.surface.api.backend
    wide = []
    for symbol in ("SPX", "AAPL"):
        keys = await rig.surface.keys(symbol, 120)
        asked = Asked(windows=tuple(map(Window, keys[-8:])), extras=True)
        wide.append(backend.chain.open(symbol, asked))
        await rig.call(wide[-1].ready())

    def sent() -> bool:
        # Past the rest, and the broker has the pairs of these views: the feed sends at its own
        # pace. Their own pairs, not "nothing of the feed is pending" (until 2026-12-05): the
        # columns of these views start a sweep of the open interest of 16 expirations since
        # WP-1.5, which keeps the feed at its change budget for a minute and a half. A moment
        # in which nothing was pending first came after 50 to 72 s of the 90 that this wait
        # has (measured, WP-1.5R), at an instant that the state file's own thread moves from
        # run to run: the one failure of this test, in a full run of 2026-12-05.
        feed = backend.feed
        consumers = feed._consumers  # type: ignore[attr-defined]
        mine = [consumers[name].own() for name in ("chain", "surface") if name in consumers]
        return feed.status().granted > 1000 and len(mine) == 2 and all(o is NOTHING for o in mine)

    await rig.surface.until(sent)
    for view in wide:
        view.close()
    await rig.surface.api.pass_time(1)
    assert backend.feed.status().released.pairs == 1000

    keys = await rig.surface.keys("SPY")
    at = keys.index(key)
    before, after = keys[at - 1], keys[at + 1]
    window = Asked(windows=(Window(key), Window(after)), listed=tuple(keys[:12]), extras=True)
    await rig.call(backend.chain.open("SPY", window).ready())
    _, (low, high) = await rig.near("SPY", 20, -9, 9)
    legs = (Leg(-1, key, low, "put"), Leg(1, before, low, "put"), Leg(-2, after, high, "call"))
    other = await rig.call(rig.service.create("SPY", Body(legs)))
    await rig.shown(other.id)
    request = BelowRequest(low=low, high=high, prices=5, dates=6, expiration=after, shown=2)
    await rig.call(rig.service.below(other.id, request))
    await rig.surface.api.pass_time(5)


async def _valued(tmp_path: Path, *, others: bool):
    """The ticket valued at ``AT_S``: what the fit of that instant was handed, and the ticket's
    market-implied numbers after it."""
    pool = InPlace()
    async with tickets(tmp_path, more=HOLDING, pool=pool) as rig:
        api = rig.surface.api
        backend = api.backend
        start = backend.market.now()
        key, body = await condor(rig)
        if others:
            await _others(rig, key)
        ticket = await rig.call(rig.service.create("SPY", body))
        view = await rig.shown(ticket.id)
        await rig.until(view, lambda e: number(e).value is not None)

        left = AT_S - (backend.market.now() - start).total_seconds()
        assert left > 5, "the run took longer than the instant of the comparison"
        await api.pass_time(left)
        assert (backend.market.now() - start).total_seconds() == AT_S
        watch = backend.chain._books["SPY"].watch
        assert watch is not None
        fit = await rig.surface.on_demand(watch)
        assert fit.at == backend.market.now() and key in fit.whole
        inputs, _, settings, families = pool.calls[-1]
        await api.pass_time(1)  # the ticket is valued on that fit, or on one after it
        found = view.snapshot()
        numbers = [p for p in found.probabilities if p.model == MODEL]
        assert numbers and all(p.value is not None and p.reason is None for p in numbers)

        status = backend.feed.status()
        if others:
            assert status.released.pairs == 1000 and len(inputs) > 10
            assert rig.surface.status("SPY").smiles >= 3
        else:
            assert status.released.pairs == 0 and [i.key for i in inputs] == [key]
        return key, list(inputs), settings, families, numbers


def _same_input(a: SliceInput, b: SliceInput) -> None:
    assert (a.key, a.tau, a.df, a.spot, a.model, a.pv_div, a.exdiv_near) == (
        b.key,
        b.tau,
        b.df,
        b.spot,
        b.model,
        b.pv_div,
        b.exdiv_near,
    )
    assert math.isnan(a.forward) and math.isnan(b.forward)
    for name in ("strike", "call_bid", "call_ask", "put_bid", "put_ask"):
        one, other = getattr(a, name), getattr(b, name)
        assert np.array_equal(one, other, equal_nan=True), name
    assert len(a.strike) > 12  # the core and the wings


def _of(inputs: list[SliceInput], key: str) -> SliceInput:
    return next(i for i in inputs if i.key == key)


def _cold(inputs: list[SliceInput], settings: Settings, families, key: str) -> Slice:
    found = fit_slices(inputs, None, settings, families).slice(key)
    assert found is not None and found.model == "svi"
    return found


def _label(p: Probability) -> tuple[str, float | None, str | None]:
    return (p.kind, p.level if p.level_of == "strike" else None, p.level_of)


async def test_a_number_is_the_same_with_and_without_everything_else(
    tmp_path_factory: pytest.TempPathFactory,
) -> None:
    make = tmp_path_factory.mktemp
    key, alone, settings, families, numbers = await _valued(make("alone"), others=False)
    key_b, beside, settings_b, families_b, numbers_b = await _valued(make("beside"), others=True)
    assert key == key_b and settings == settings_b
    # The fit was handed the same strikes and quotes of the ticket's expiration.
    _same_input(_of(alone, key), _of(beside, key))
    # A cold fit of it is the same smile, whatever is fitted beside it.
    one = _cold(alone, settings, families, key)
    other = _cold(beside, settings, families_b, key)
    assert pickle.dumps(one) == pickle.dumps(other)

    # The numbers: the same within the tolerance. A breakeven is a price that the ticket's own
    # value gives, so its level is compared too.
    assert [_label(p) for p in numbers] == [_label(p) for p in numbers_b]
    assert {p.kind for p in numbers} >= {"pop", "expected_pl", "cvar", "below", "touch"}
    largest = {"percent": 0.0, "dollars": 0.0}
    for a, b in zip(numbers, numbers_b, strict=True):
        assert a.value is not None and b.value is not None
        unit = "dollars" if a.kind in ("expected_pl", "cvar") else "percent"
        largest[unit] = max(largest[unit], abs(a.value - b.value))
        assert (a.unreliable, a.estimated, a.horizon) == (b.unreliable, b.estimated, b.horizon)
        if a.level is not None and b.level is not None:
            assert a.level == pytest.approx(b.level, abs=0.01)
    assert largest["percent"] <= PERCENT and largest["dollars"] <= DOLLARS, largest


SHORT = "[subscriptions]\nlimit = 1030\nreserve = 1000\n" + SMALL
"""A budget of 30 pairs: the price, the legs and a part of the smile's core."""


async def test_a_short_budget_gives_a_reason_and_no_value(tmp_path: Path) -> None:
    async with tickets(tmp_path, more=SHORT) as rig:
        key, body = await condor(rig)
        ticket = await rig.call(rig.service.create("SPY", body))
        view = await rig.shown(ticket.id)
        await rig.valued(view)  # the legs have their quotes and own IVs: the payoff is there
        seen: list[str] = []
        for _ in range(60):
            found = view.snapshot()
            mine = [p for p in found.probabilities if p.model == MODEL]
            assert mine and all(p.value is None and p.reason for p in mine), mine
            seen += [p.reason for p in mine if p.reason and p.reason not in seen]
            await rig.surface.api.pass_time(0.5)
        feed = rig.surface.api.backend.feed.status()
        assert feed.granted == feed.budget == 30
        assert f"no smile of {key}: the subscription budget cuts its quotes" in seen[-1]
        assert rig.surface.status("SPY").whole == 0
        view.close()
