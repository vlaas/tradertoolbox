"""A set that is asked beside others waits for its quotes, not for the timer (WP-1.7R, part 1b;
the review of 2026-12-14; the module's header of ``s3t.analysis.surface``, "When it fits").

Found by the review: on a market that moves, the look that an ask wakes fits before the new pairs
have a value. That fit wrote the pairs it was begun with as fitted, so when their values came a
second later no fit was due, and the forward and the at-the-money IV that the wings wait for came
with the next turn of the timer: a newly chosen date of the payoff had no probability for 31.75 s,
a calendar whose leg was moved to another expiration no market-implied POP for 30.5 s, and rows of
the expiration list that came into view no forward for 31.5 s.

What hid it: the service tests ran on a market that does not move, where the look that the ask
wakes fits nothing, with a timer of 5 s and waits of up to 90 s. Here the market moves (Friday
10:00 New York), the timer's turn is 30 s as by default, and each thing is asked just after a
turn of the timer, five seconds after its fit: the look that the ask wakes then fits, since a
quote has changed, and the turn after that fit is a whole one away. (Asked within two seconds of
a fit, that look fits nothing, and the fault does not show.) Times are of the virtual clock.
"""

from dataclasses import replace
from pathlib import Path

import pytest

from api.conftest import ASOF
from s3t.analysis.chain import Asked
from s3t.analysis.ticket import BelowRequest, Body, Evaluation, Leg

from .conftest import QUIET, Slow, SurfaceRig, surfaces
from .test_chain_service import chains, info
from .test_ticket_needs import number
from .test_ticket_service import QUIET_AT, tickets

pytestmark = pytest.mark.anyio

TURN = 30.0
MOVING = QUIET + "[replica]\npaths = 2000\n[surface]\nwing_strikes = 8\n"
"""The timer of the surface as by default: 30 s. Few wing strikes and few paths, which the tests
are not about."""
SOON = 3.0
"""Seconds within which a set that is asked beside others has its values and its fit: the rest of
a pair that follows a control (1 s), the feed's sending, two fits (the core, then the smile with
its wings) and the looks of a quarter second. Seen: 2.0 s for a date, 1.0 s for a leg and for the
list's rows, on a rig that steps by half a second. Far below the timer's turn."""


BETWEEN = 5.0
"""Seconds after a fit of the timer at which a thing is asked: more than ``FILL_S``, from which
on the look that an ask wakes fits when a quote has changed."""


async def between_two_turns(rig: SurfaceRig, symbol: str) -> None:
    """Until the timer of the surface has fitted a set that had filled, and five seconds more:
    any moment at which a person asks for something."""
    await rig.until(lambda: not rig.status(symbol).filling)
    fits = rig.status(symbol).fits
    await rig.until(lambda: rig.status(symbol).fits > fits, TURN + 10)
    await rig.api.pass_time(BETWEEN)
    assert not rig.status(symbol).filling


async def test_a_newly_chosen_date_has_its_probability_without_the_timer(tmp_path: Path) -> None:
    """Five dates of the payoff, one after the other, each between two expirations that nothing
    uses: the column of each has its values within seconds (31.75 s before, five of five)."""
    async with tickets(tmp_path, ASOF, more=MOVING) as rig:
        service, clock = rig.service, rig.surface.api.clock
        key, (strike,) = await rig.near("SPY", 40, -4)
        ticket = await rig.call(service.create("SPY", Body((Leg(-1, key, strike, "put"),))))
        view = await rig.shown(ticket.id)
        found = await rig.until(view, lambda e: number(e).value is not None)
        low, high = found.spot - 30, found.spot + 30
        waits: list[float] = []
        for shown in range(1, 6):
            await between_two_turns(rig.surface, "SPY")
            request = BelowRequest(low, high, prices=5, dates=7, shown=shown)
            started = clock.monotonic()
            first = await rig.call(service.below(ticket.id, request))
            assert first.columns[shown].values is None, "the date was in use already"
            assert "are still coming" in (first.columns[shown].reason or "")
            while True:
                answer = await rig.call(service.below(ticket.id, request))
                if answer.columns[shown].values is not None:
                    break
                assert clock.monotonic() - started < TURN + 10, answer.columns[shown].reason
            waits.append(clock.monotonic() - started)
        assert max(waits) <= SOON, waits
        view.close()


async def test_a_calendars_leg_moved_to_another_expiration_has_its_pop_without_the_timer(
    tmp_path: Path,
) -> None:
    """The earlier leg of a calendar goes to an expiration that nothing uses, which is then the
    one the POP is at: the market-implied POP is back within seconds (30.5 s before)."""
    async with tickets(tmp_path, ASOF, more=MOVING) as rig:
        service, clock = rig.service, rig.surface.api.clock
        near, (strike,) = await rig.near("SPY", 20, 0)
        other, _ = await rig.near("SPY", 40, 0)
        far, _ = await rig.near("SPY", 60, 0)
        assert near < other < far
        body = Body((Leg(-1, near, strike, "call"), Leg(1, far, strike, "call")))
        made = await rig.call(service.create("SPY", body))
        view = await rig.shown(made.id)
        await rig.until(view, lambda e: number(e).value is not None)
        await between_two_turns(rig.surface, "SPY")
        fitted = rig.surface.service._watched["SPY"]
        assert fitted.latest is not None and other not in fitted.latest.whole  # nothing uses it
        moved = Body((replace(body.legs[0], expiration=other), body.legs[1]))
        started = clock.monotonic()
        await rig.call(service.replace(made.id, made.revision, moved))

        def valued(e: Evaluation) -> bool:
            return e.ticket.revision > made.revision and number(e).value is not None

        found = await rig.until(view, valued, TURN + 10)
        assert clock.monotonic() - started <= SOON
        assert found.payoff is not None and found.payoff.horizon == other
        assert other in fitted.latest.whole
        view.close()


async def test_rows_of_the_list_that_come_into_view_have_their_forward_without_the_timer(
    tmp_path: Path,
) -> None:
    """Six rows more of the expiration list come into view beside six that are shown: each has
    the forward of its own quotes and its own at-the-money IV within seconds (31.5 s before)."""
    async with chains(tmp_path, MOVING, start=ASOF) as rig:
        clock = rig.surface.api.clock
        keys = await rig.surface.keys("SPY")
        shown, more = tuple(keys[2:8]), tuple(keys[8:14])

        def fitted(part, rows) -> bool:  # type: ignore[no-untyped-def]
            found = [info(part, key) for key in rows]
            return all(e.forward_source == "parity" and e.atm_iv == e.atm_iv for e in found)

        view = await rig.open("SPY", listed=shown)
        await rig.holds(view, lambda p: fitted(p, shown))
        await between_two_turns(rig.surface, "SPY")
        started = clock.monotonic()
        view.change(Asked(listed=shown + more))
        assert not fitted(view.snapshot(), more)
        await rig.holds(view, lambda p: fitted(p, shown + more), TURN + 10)
        assert clock.monotonic() - started <= SOON
        view.close()


async def test_a_smile_asked_beside_another_is_whole_without_the_timer(tmp_path: Path) -> None:
    """The service by itself, with a pool whose fit takes time, as one in a worker does: the
    values of the new set come while the fit that the ask woke is in the pool."""
    async with surfaces(tmp_path, MOVING, pool=Slow()) as rig:
        clock = rig.api.clock
        watch = rig.service.watch("SPY")
        keys = await rig.keys("SPY")
        first, second = keys[6], keys[12]
        watch.ask(smiles=[first])
        await rig.until(lambda: watch.why(first) is None)
        await between_two_turns(rig, "SPY")
        started = clock.monotonic()
        watch.ask(smiles=[first, second])
        assert watch.why(second) is not None
        await rig.until(lambda: watch.why(second) is None, TURN + 10)
        assert clock.monotonic() - started <= SOON
        watch.release()


async def test_on_a_still_market_a_set_asked_beside_another_is_fitted_once_and_not_again(
    tmp_path: Path,
) -> None:
    """What the first half of the backend session built stays (2026-12-08): on a market that does
    not move no quotes are fitted twice. The new smile brings its fits, the core and then the
    smile with its wings, and the turns after them are skipped."""
    async with surfaces(tmp_path, MOVING, start=QUIET_AT) as rig:
        clock = rig.api.clock
        watch = rig.service.watch("SPY")
        keys = await rig.keys("SPY")
        first, second = keys[6], keys[12]
        watch.ask(smiles=[first])
        await rig.until(lambda: watch.why(first) is None)
        await rig.api.pass_time(TURN + 1)
        fits = rig.status("SPY").fits
        started = clock.monotonic()
        watch.ask(smiles=[first, second])
        await rig.until(lambda: watch.why(second) is None, TURN + 10)
        assert clock.monotonic() - started <= SOON
        brought = rig.status("SPY").fits - fits
        assert 2 <= brought <= 3, (
            brought
        )  # the core, the smile; a third where wings bring no strike
        latest, skipped = watch.latest, rig.status("SPY").skipped
        await rig.api.pass_time(2 * TURN + 1)
        assert watch.latest is latest and rig.status("SPY").fits == fits + brought
        assert rig.status("SPY").skipped >= skipped + 2
        watch.release()


async def test_a_look_between_two_turns_leaves_the_turn_where_it_was(tmp_path: Path) -> None:
    """A watch lets a smile go 20 s after a fit of the timer. The look that this wakes fits
    nothing, as it should, and the next fit comes 30 s after the one before. It came after 50:
    the wait for the turn began anew with the whole turn at every such look (found 2026-12-14
    with the tests above, where a date that lapses woke the look: 47 s between two fits)."""
    async with surfaces(tmp_path, MOVING) as rig:
        watch = rig.service.watch("SPY")
        keys = await rig.keys("SPY")
        first, second = keys[6], keys[12]
        watch.ask(smiles=[first, second])
        await rig.until(lambda: watch.why(first) is None and watch.why(second) is None)
        await rig.until(lambda: not rig.status("SPY").filling)
        fits = rig.status("SPY").fits
        await rig.until(lambda: rig.status("SPY").fits > fits, TURN + 10)
        before = watch.latest
        assert before is not None
        await rig.api.pass_time(20)
        # Nothing but the timer is at work: the look that the watch wakes is a short one.
        assert watch.latest is before and not rig.status("SPY").filling
        watch.ask(smiles=[first])
        await rig.api.clock.settle()
        assert watch.latest is before and not rig.status("SPY").filling
        await rig.until(lambda: watch.latest is not before, 2 * TURN + 10)
        after = watch.latest
        assert after is not None and after.number == before.number + 1
        assert (after.at - before.at).total_seconds() == pytest.approx(TURN, abs=0.25)
        watch.release()
