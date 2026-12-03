"""A marked pair rests before it counts (WP-1.4D, part 2; decided 2026-12-02 and 2026-12-03).

A consumer marks the pairs of its demand that follow a control that moves. The feed grants such
a pair when it has stood in the demand for the rest without a break, and at once when it costs
no change. The cases are counted in pairs and in subscription changes as the fake server got
them.
"""

import pytest

from s3t.broker.fake.clock import VirtualClock
from s3t.broker.fake.market import SyntheticMarket
from s3t.config import SubscriptionsConfig
from s3t.subs.feed import Priority, Reduction

from .test_feed_hold import WINDOW, Changes, at_server, changes, make, pairs

pytestmark = pytest.mark.anyio

GATHER = 0.06
"""A little more than the gathering time of 50 ms."""


async def test_a_marked_pair_counts_after_the_rest(
    market: SyntheticMarket, vclock: VirtualClock
) -> None:
    rig = await make(market, vclock)
    window = pairs(market, 40)
    view = rig.feed.consumer("view", Priority.VIEWS, hold=True)
    view.set(window, resting=window)
    await vclock.advance(0.9)
    status = rig.feed.status()
    assert (status.granted, status.resting, status.pending) == (0, 40, 0)
    assert changes(rig) == Changes(0, 0)
    assert rig.reductions() == []  # a pair that rests is not cut

    await vclock.advance(0.2)
    await rig.settled()
    status = rig.feed.status()
    assert (status.granted, status.resting) == (40, 0)
    assert rig.dxlink.subscriptions() == at_server(window)
    assert changes(rig) == Changes(40, 0)


async def test_what_a_scroll_passes_is_never_asked(
    market: SyntheticMarket, vclock: VirtualClock
) -> None:
    """A view of 40 pairs moves by 20 every 0.3 s over ten steps and then stays. Only where it
    stays is asked: 40 changes, where 240 pairs were stated."""
    rig = await make(market, vclock)
    every = pairs(market, 260)
    view = rig.feed.consumer("view", Priority.VIEWS, hold=True)
    for step in range(11):
        shown = every[20 * step : 20 * step + 40]
        view.set(shown, resting=shown)
        await vclock.advance(0.3)
    await vclock.advance(1.0)
    await rig.settled()
    last = every[200:240]
    assert set(rig.feed.granted()) == set(last)
    assert changes(rig) == Changes(40, 0)
    assert rig.feed.status().released.pairs == 0


async def test_a_pair_that_left_and_came_back_rests_anew(
    market: SyntheticMarket, vclock: VirtualClock
) -> None:
    rig = await make(market, vclock)
    window = pairs(market, 10)
    view = rig.feed.consumer("view", Priority.VIEWS, hold=True)
    view.set(window, resting=window)
    await vclock.advance(0.7)
    view.set(())
    await vclock.advance(0.2)
    view.set(window, resting=window)
    await vclock.advance(0.7)  # 1.6 s after the first statement, 0.7 s after the second
    assert rig.feed.status().granted == 0
    await vclock.advance(0.4)
    assert rig.feed.status().granted == 10


async def test_stated_again_it_keeps_its_time(
    market: SyntheticMarket, vclock: VirtualClock
) -> None:
    """A service states its whole demand whenever a part of it changes: a pair that stays in it
    does not begin its rest again."""
    rig = await make(market, vclock)
    every = pairs(market, 30)
    view = rig.feed.consumer("view", Priority.VIEWS, hold=True)
    for n in (10, 20, 30):
        view.set(every[:n], resting=every[:n])
        await vclock.advance(0.5)
    # Stated at 0, 0.5 and 1.0 s; it is 1.5 s now.
    assert set(rig.feed.granted()) == set(every[:20])
    await vclock.advance(0.6)
    assert set(rig.feed.granted()) == set(every)


async def test_a_pair_that_is_not_marked_does_not_rest(
    market: SyntheticMarket, vclock: VirtualClock
) -> None:
    rig = await make(market, vclock)
    every = pairs(market, 20)
    plain, marked = every[:10], every[10:]
    view = rig.feed.consumer("view", Priority.VIEWS, hold=True)
    view.set(every, resting=marked)
    await vclock.advance(GATHER)
    assert set(rig.feed.granted()) == set(plain)
    assert rig.feed.status().resting == 10
    # Marked later, a pair that stood in the demand has rested.
    view.set(every, resting=every)
    await vclock.advance(GATHER)
    assert set(rig.feed.granted()) == set(plain)
    await vclock.advance(1.0)
    assert set(rig.feed.granted()) == set(every)


async def test_asked_again_within_the_hold_it_is_served_within_the_gathering_time(
    market: SyntheticMarket, vclock: VirtualClock
) -> None:
    """The case of part 1 with the rest at its default: a window that comes back within the
    hold is granted after the gathering time, not after a second, and no change is sent."""
    rig = await make(market, vclock)
    window = pairs(market, WINDOW)
    view = rig.feed.consumer("view", Priority.VIEWS, hold=True)
    view.set(window, resting=window)
    await vclock.advance(5)
    await rig.settled()
    assert changes(rig) == Changes(WINDOW, 0)

    view.set(())
    await vclock.advance(10)
    assert rig.feed.status().released.pairs == WINDOW

    view.set(window, resting=window)
    await vclock.advance(GATHER)
    status = rig.feed.status()
    assert set(rig.feed.granted()) == set(window)
    assert (status.resting, status.pending, status.released.pairs) == (0, 0, 0)
    assert status.released.taken_again == WINDOW
    assert changes(rig) == Changes(WINDOW, 0)


async def test_of_a_need_that_is_half_held_the_held_half_comes_at_once(
    market: SyntheticMarket, vclock: VirtualClock
) -> None:
    rig = await make(market, vclock)
    every = pairs(market, 80)
    held, new = every[:40], every[40:]
    view = rig.feed.consumer("view", Priority.VIEWS, hold=True)
    view.set(held, resting=held)
    await vclock.advance(3)
    view.set(())
    await vclock.advance(3)

    view.set(every, resting=every)
    await vclock.advance(GATHER)
    assert set(rig.feed.granted()) == set(held)
    assert rig.feed.status().resting == 40
    await vclock.advance(1.0)
    await rig.settled()
    assert set(rig.feed.granted()) == set(every)
    assert changes(rig) == Changes(80, 0)
    assert new[0] in rig.feed.held()


async def test_a_pair_that_another_consumer_has_does_not_rest(
    market: SyntheticMarket, vclock: VirtualClock
) -> None:
    rig = await make(market, vclock)
    window = pairs(market, 10)
    first = rig.feed.consumer("first", Priority.VIEWS, hold=True)
    second = rig.feed.consumer("second", Priority.VIEWS, hold=True)
    first.set(window)
    await vclock.advance(1)
    second.set(window, resting=window)
    await vclock.advance(GATHER)
    use = {c.name: c.granted for c in rig.feed.status().consumers}
    assert use == {"first": 10, "second": 10}
    assert rig.feed.status().resting == 0


async def test_nobody_is_cut_for_a_pair_that_rests(
    market: SyntheticMarket, vclock: VirtualClock
) -> None:
    """A budget of 100: the background asks 80, a view marks 60. While they rest the background
    has all of its pairs and is told nothing. When they count, it is reduced."""
    config = SubscriptionsConfig(limit=110, reserve=10)
    rig = await make(market, vclock, config)
    every = pairs(market, 140)
    back = rig.feed.consumer("back", Priority.BACKGROUND)
    view = rig.feed.consumer("view", Priority.VIEWS, hold=True)
    back.set(every[:80])
    view.set(every[80:], resting=every[80:])
    await vclock.advance(0.5)
    assert rig.feed.status().granted == 80
    assert rig.reductions() == []
    await vclock.advance(1.0)
    cut = [r for r in rig.reductions() if isinstance(r, Reduction)]
    assert [(r.consumer, r.granted) for r in cut] == [("back", 40)]
    assert rig.feed.status().granted == 100


async def test_without_a_rest_a_marked_pair_counts_at_once(
    market: SyntheticMarket, vclock: VirtualClock
) -> None:
    rig = await make(market, vclock, SubscriptionsConfig(rest_s=0.0))
    window = pairs(market, 10)
    view = rig.feed.consumer("view", Priority.VIEWS, hold=True)
    view.set(window, resting=window)
    await vclock.advance(GATHER)
    assert rig.feed.status().granted == 10


async def test_a_pair_rests_while_the_session_is_down(
    market: SyntheticMarket, vclock: VirtualClock
) -> None:
    """The grant is computed whatever the connection does: the rest is over when the session
    comes back, and the pairs go out with the rest of the grant."""
    rig = await make(market, vclock)
    window = pairs(market, 10)
    view = rig.feed.consumer("view", Priority.VIEWS, hold=True)
    rig.dxlink.drop()
    view.set(window, resting=window)
    await vclock.advance(0.5)
    assert rig.feed.status().granted == 0
    await vclock.advance(30)
    await rig.settled()
    assert set(rig.feed.granted()) == set(window)
    assert rig.dxlink.subscriptions() == at_server(window)


async def test_settled_waits_for_what_rests(market: SyntheticMarket, vclock: VirtualClock) -> None:
    rig = await make(market, vclock)
    window = pairs(market, 10)
    view = rig.feed.consumer("view", Priority.VIEWS, hold=True)
    view.set(window, resting=window)
    await vclock.advance(0.5)
    assert not rig.feed._settled.is_set()
    await vclock.advance(1.0)
    await rig.settled()
    assert rig.dxlink.subscriptions() == at_server(window)
