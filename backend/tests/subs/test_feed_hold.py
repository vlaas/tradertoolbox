"""The feed holds released pairs (SUB-04; WP-1.4D, part 1; decided 2026-12-02).

The cases the decisions name, each counted in pairs and in subscription changes as the fake
server got them, with the hold and without it: the held pairs exist to save changes against
the broker's limit. Then what the hold crosses of WP-1.3R, part 1: what the connection holds
for certain, the session's count by pairs, a change that a rate error followed.

The value of a pair that comes back is in tests/market/test_state.py.
"""

from collections.abc import Sequence
from dataclasses import dataclass

import pytest

from broker.test_stream_recovery import held_at_server
from s3t.broker.fake.clock import VirtualClock
from s3t.broker.fake.market import SyntheticMarket
from s3t.broker.interface import EventType, Sub
from s3t.broker.limits import ChangePacer
from s3t.config import SubscriptionsConfig
from s3t.subs.feed import Priority

from .conftest import FeedRig

pytestmark = pytest.mark.anyio

SPY = Sub("SPY", EventType.QUOTE)
WINDOW = 322
"""The pairs of a chain window of the default 20 strikes each side (counted 2026-12-02)."""
EVENTS = (EventType.QUOTE, EventType.SUMMARY, EventType.TRADE, EventType.GREEKS)


def pairs(market: SyntheticMarket, n: int) -> list[Sub]:
    """Different pairs of options, the quotes first."""
    symbols = [
        strike[side]
        for underlying in ("SPY", "SPX", "AAPL")
        for expiration in market.option_chain(underlying)["items"][0]["expirations"]  # type: ignore[index]
        for strike in expiration["strikes"]
        for side in ("call-streamer-symbol", "put-streamer-symbol")
    ]
    found = [Sub(symbol, event) for event in EVENTS for symbol in symbols]
    assert len(found) >= n
    return found[:n]


def at_server(subs: Sequence[Sub]) -> set[tuple[str, str]]:
    return held_at_server(list(subs))


@dataclass(frozen=True)
class Changes:
    added: int
    removed: int

    @property
    def total(self) -> int:
        return self.added + self.removed


def changes(rig: FeedRig) -> Changes:
    """The subscription changes that the server was sent, in pairs."""
    messages = rig.sent("FEED_SUBSCRIPTION")
    return Changes(
        sum(len(m.get("add", ())) for m in messages),
        sum(len(m.get("remove", ())) for m in messages),
    )


def quick(rig_clock: VirtualClock) -> ChangePacer:
    """A pacer that holds nothing back, for the cases that count what the hold does and not
    what the pace does."""
    return ChangePacer(
        rate=1e6,
        burst=100,
        window_cap=10**9,
        clock=rig_clock.monotonic,
        sleep=rig_clock.sleep,
    )


async def make(
    market: SyntheticMarket,
    clock: VirtualClock,
    config: SubscriptionsConfig | None = None,
    *,
    fast: bool = False,
) -> FeedRig:
    rig = FeedRig(market, clock, config, **({"pacer": quick(clock)} if fast else {}))
    if fast:
        rig.dxlink.change_limit = (10**9, 60.0)
    await rig.up()
    rig.tick_every_second()  # so that a quiet minute is not taken for a stall
    return rig


# ---------------------------------------------------------------------- asked again


@pytest.mark.parametrize(("hold", "expected"), [(True, (322, 0)), (False, (644, 322))])
async def test_a_pair_asked_again_within_the_hold_costs_no_change(
    market: SyntheticMarket, vclock: VirtualClock, hold: bool, expected: tuple[int, int]
) -> None:
    """A chain window left and opened again after 10 s. Held: 322 changes in all. Not held:
    966. The hold saves 644, a removal and an addition a pair."""
    rig = await make(market, vclock)
    window = pairs(market, WINDOW)
    view = rig.feed.consumer("view", Priority.VIEWS, hold=hold)
    view.set(window)
    await vclock.advance(5)
    await rig.settled()
    assert changes(rig) == Changes(WINDOW, 0)

    view.set(())
    await vclock.advance(10)
    status = rig.feed.status()
    assert status.granted == 0 and rig.feed.granted() == ()
    if hold:
        # Not granted, and still at the server: among `sent`, counted apart.
        assert (status.released.pairs, status.sent, status.pending) == (WINDOW, WINDOW, 0)
        assert rig.dxlink.subscriptions() == at_server(window)
        assert changes(rig) == Changes(WINDOW, 0)  # nothing was sent for the release
    else:
        assert (status.released.pairs, status.sent) == (0, 0)
        assert rig.dxlink.subscriptions() == set()

    view.set(window)
    await vclock.advance(0.06)  # the gathering time
    assert set(rig.feed.granted()) == set(window)
    if hold:
        assert rig.feed.status().pending == 0  # granted at once, and nothing to send
    await vclock.advance(5)
    await rig.settled()
    status = rig.feed.status()
    assert rig.dxlink.subscriptions() == at_server(window)
    assert (changes(rig).added, changes(rig).removed) == expected
    assert status.released.taken_again == (WINDOW if hold else 0)
    assert (status.released.pairs, status.sent, status.granted) == (0, WINDOW, WINDOW)
    await rig.aclose()


async def test_after_the_hold_the_pair_is_removed_and_asked_for_again(
    market: SyntheticMarket, vclock: VirtualClock
) -> None:
    """Back after 16 s: the hold saved nothing, and cost nothing."""
    rig = await make(market, vclock)
    window = pairs(market, WINDOW)
    view = rig.feed.consumer("view", Priority.VIEWS, hold=True)
    view.set(window)
    await vclock.advance(5)
    view.set(())
    await vclock.advance(14.9)
    assert rig.feed.status().released.pairs == WINDOW and changes(rig).removed == 0
    await vclock.advance(0.2)  # the hold of 15 s is over: the removals begin, at the pace
    await vclock.advance(3)
    await rig.settled()
    status = rig.feed.status()
    assert (status.released.pairs, status.released.aged, status.sent) == (0, WINDOW, 0)
    assert rig.dxlink.subscriptions() == set() and changes(rig) == Changes(WINDOW, WINDOW)

    view.set(window)
    await vclock.advance(5)
    await rig.settled()
    assert changes(rig) == Changes(2 * WINDOW, WINDOW)  # as without the hold
    assert rig.feed.status().released.taken_again == 0
    await rig.aclose()


async def test_a_consumer_that_closes_is_held_like_one_that_states_nothing(
    market: SyntheticMarket, vclock: VirtualClock
) -> None:
    """The services close their consumer with their last view. The held pairs are the feed's."""
    rig = await make(market, vclock)
    window = pairs(market, 40)
    rig.feed.consumer("view", Priority.VIEWS, hold=True).set(window)
    await rig.settled()
    assert rig.feed.status().consumers[0].hold
    rig.feed._consumers["view"].close()
    await vclock.advance(5)
    assert rig.feed.status().consumers == () and rig.feed.status().released.pairs == 40
    again = rig.feed.consumer("view", Priority.VIEWS, hold=True)
    again.set(window)
    await rig.settled()
    assert changes(rig) == Changes(40, 0) and rig.feed.status().released.taken_again == 40
    await rig.aclose()


async def test_the_last_consumer_of_a_pair_decides(
    market: SyntheticMarket, vclock: VirtualClock
) -> None:
    """A pair of two consumers is held when one that asked for the hold was among the last to
    want it; a sweep that lets it go last takes it away."""
    rig = await make(market, vclock)
    a, b, c = (pairs(market, 30)[i : i + 10] for i in (0, 10, 20))
    view = rig.feed.consumer("view", Priority.VIEWS, hold=True)
    sweep = rig.feed.consumer("sweep", Priority.BACKGROUND)
    view.set([*a, *b, *c])
    sweep.set([*b, *c])
    await rig.settled()
    view.set(c)  # a: the view alone. b: the sweep still wants it
    await rig.settled()
    assert rig.feed.status().released.pairs == 10
    sweep.set(())  # b: the sweep was the last. c: the view still wants it
    await rig.settled()
    assert rig.dxlink.subscriptions() == at_server([*a, *c])
    view.set(())
    sweep.set(c)  # c is wanted by the sweep now, and let go by it a moment later
    await rig.settled()
    sweep.set(())
    await rig.settled()
    assert rig.dxlink.subscriptions() == at_server(a)
    assert rig.feed.status().released.pairs == 10
    await rig.aclose()


# ---------------------------------------------------------------------- the bound


async def test_over_its_bound_the_oldest_go_first(
    market: SyntheticMarket, vclock: VirtualClock
) -> None:
    rig = await make(market, vclock, SubscriptionsConfig(most_released=100))
    subs = pairs(market, 180)
    a, b, c = subs[:60], subs[60:120], subs[120:]
    views = {name: rig.feed.consumer(name, Priority.VIEWS, hold=True) for name in ("a", "b", "c")}
    for name, own in zip(views, (a, b, c), strict=True):
        views[name].set(own)
    await vclock.advance(3)
    await rig.settled()

    views["a"].set(())
    await vclock.advance(2)
    assert rig.feed.status().released.pairs == 60 and changes(rig).removed == 0
    views["b"].set(())
    await vclock.advance(2)
    # 20 over: of the oldest release, the end of its order. Nothing waits for the hold.
    assert rig.dxlink.subscriptions() == at_server([*a[:40], *b, *c])
    views["c"].set(())
    await vclock.advance(2)
    assert rig.dxlink.subscriptions() == at_server([*b[:40], *c])
    status = rig.feed.status()
    assert (status.released.pairs, status.released.bound) == (100, 100)
    assert (status.released.over_bound, status.released.aged) == (80, 0)
    assert changes(rig) == Changes(180, 80)

    # What stayed comes back for nothing: 40 of b's 60 pairs save 80 changes.
    views["b"].set(b)
    await vclock.advance(2)
    await rig.settled()
    assert changes(rig) == Changes(200, 80) and rig.feed.status().released.taken_again == 40
    await rig.aclose()


@pytest.mark.parametrize(
    ("hold", "most", "peak_released", "peak_at_server"),
    [(True, 1_000, 1_000, 1_500), (False, 1_000, 0, 500), (True, 100_000, 4_000, 4_500)],
)
async def test_an_underlying_left_every_2_s_does_not_grow_the_held_pairs_past_their_bound(
    market: SyntheticMarket,
    vclock: VirtualClock,
    hold: bool,
    most: int,
    peak_released: int,
    peak_at_server: int,
) -> None:
    """20 underlyings of 500 pairs, each asked for 2 s. The bound holds the released pairs at
    1,000; the time alone lets them reach 4,000 (the third case, a bound that never binds:
    eight releases are younger than 15 s; the decision computed about 3,750). Nothing comes
    back, so the hold saves no change here, and it costs none.

    The pace is off: at the real one the change budget of 8,000 a minute is the limit long
    before the held pairs are, 30,000 changes a minute being asked."""
    rig = await make(market, vclock, SubscriptionsConfig(most_released=most), fast=True)
    subs = pairs(market, 10_000)
    view = rig.feed.consumer("view", Priority.VIEWS, hold=hold)
    released, server = [], []
    for n in range(20):
        view.set(subs[500 * n : 500 * (n + 1)])
        for _ in range(4):
            await vclock.advance(0.5)
            status = rig.feed.status()
            released.append(status.released.pairs)
            server.append(status.stream.subscribed)
            assert status.stream.subscribed == status.sent == len(rig.dxlink.subscriptions())
    view.set(())
    await vclock.advance(16)
    await rig.settled()
    assert (max(released), max(server)) == (peak_released, peak_at_server)
    assert rig.dxlink.subscriptions() == set()
    assert changes(rig) == Changes(10_000, 10_000)  # with the hold and without it
    assert rig.feed.cap_refusals == 0 and rig.reductions() == []
    await rig.aclose()


@pytest.mark.parametrize(("hold", "expected"), [(True, (1_000, 0)), (False, (10_000, 9_500))])
async def test_two_underlyings_looked_at_in_turns_cost_their_first_additions_only(
    market: SyntheticMarket, vclock: VirtualClock, hold: bool, expected: tuple[int, int]
) -> None:
    """Two underlyings of 500 pairs, one and then the other every 2 s, 20 turns. Held: 1,000
    changes. Not held: 19,500."""
    rig = await make(market, vclock, fast=True)
    subs = pairs(market, 1_000)
    view = rig.feed.consumer("view", Priority.VIEWS, hold=hold)
    for n in range(20):
        view.set(subs[:500] if n % 2 == 0 else subs[500:])
        await vclock.advance(2)
    await rig.settled()
    assert (changes(rig).added, changes(rig).removed) == expected
    assert rig.feed.status().released.taken_again == (9_000 if hold else 0)
    await rig.aclose()


# ---------------------------------------------------------------------- the budget


async def test_a_short_budget_takes_from_the_held_pairs_before_it_cuts_any_consumer(
    market: SyntheticMarket, vclock: VirtualClock
) -> None:
    rig = await make(market, vclock, SubscriptionsConfig(limit=110, reserve=10))
    subs = pairs(market, 200)
    left, wanted = subs[:60], subs[60:]
    view = rig.feed.consumer("view", Priority.VIEWS, hold=True)
    view.set(left)
    await rig.settled()
    view.set(())
    await rig.settled()
    assert rig.feed.status().released.pairs == 60

    # The lowest class asks for 80 of a budget of 100: it gets all of them, and the held pairs
    # give way, the end of their order first. The removals go before the additions here,
    # because the additions need their room.
    before = len(rig.sent("FEED_SUBSCRIPTION"))
    scan = rig.feed.consumer("scan", Priority.BACKGROUND)
    scan.set(wanted[:80])
    most = 0
    for _ in range(20):
        await vclock.advance(0.1)
        most = max(most, len(rig.dxlink.subscriptions()), rig.feed.status().stream.subscribed)
    await rig.settled()
    kinds = ["add" if "add" in m else "remove" for m in rig.sent("FEED_SUBSCRIPTION")[before:]]
    assert kinds == ["remove", "add"]
    assert rig.dxlink.subscriptions() == at_server([*left[:20], *wanted[:80]])
    status = rig.feed.status()
    assert (status.granted, status.released.pairs, status.sent, status.budget) == (80, 20, 100, 100)
    assert (status.released.for_budget, status.released.over_bound) == (40, 0)
    assert most == 100 and rig.feed.cap_refusals == 0
    assert rig.reductions() == []  # nobody was cut

    # Only a demand beyond the whole budget is cut, and by then no pair is held.
    scan.set(wanted[:110])
    await vclock.advance(2)
    await rig.settled()
    (told,) = rig.reductions()
    assert (told.consumer, told.wanted, told.granted) == ("scan", 110, 100)
    status = rig.feed.status()
    assert (status.released.pairs, status.released.for_budget, status.sent) == (0, 60, 100)
    assert rig.dxlink.subscriptions() == at_server(wanted[:100])

    # A pair that the budget cut is still wanted: it is not held when room comes.
    scan.set(wanted[:50])
    await vclock.advance(2)
    await rig.settled()
    assert rig.feed.status().released.pairs == 0
    await rig.aclose()


async def test_additions_go_before_the_removals_of_what_was_held(
    market: SyntheticMarket, vclock: VirtualClock
) -> None:
    """Leaving an underlying that is larger than the bound sends removals at once. The next
    underlying's pairs do not wait behind them."""
    rig = await make(market, vclock, SubscriptionsConfig(most_released=100))
    subs = pairs(market, 700)
    first, second = subs[:400], subs[400:]
    view = rig.feed.consumer("view", Priority.VIEWS, hold=True)
    view.set(first)
    await vclock.advance(5)
    await rig.settled()
    before = len(rig.sent("FEED_SUBSCRIPTION"))
    view.set(second)  # 300 of the first go at once, for the bound; 300 are asked for
    await vclock.advance(6)
    await rig.settled()
    kinds = ["add" if "add" in m else "remove" for m in rig.sent("FEED_SUBSCRIPTION")[before:]]
    assert kinds == ["add"] * 3 + ["remove"] * 3
    assert rig.dxlink.subscriptions() == at_server([*first[:100], *second])
    await rig.aclose()


# ---------------------------------------------------------------------- the session


async def test_a_lost_session_takes_the_held_pairs_with_it(
    market: SyntheticMarket, vclock: VirtualClock
) -> None:
    """They are no demand: BRK-02 restores the demand, and a new session is not sent them."""
    rig = await make(market, vclock)
    window, stays = pairs(market, 50), [SPY]
    view = rig.feed.consumer("view", Priority.VIEWS, hold=True)
    rig.feed.consumer("other", Priority.VIEWS, hold=True).set(stays)
    view.set(window)
    await rig.settled()
    view.set(())
    await rig.settled()
    # The session counts pairs (WP-1.3R): the granted ones and the held ones.
    status = rig.feed.status()
    assert status.stream.subscribed == status.sent == status.granted + status.released.pairs == 51

    rig.dxlink.drop()
    await vclock.advance(4)
    await rig.settled()
    status = rig.feed.status()
    assert (status.released.pairs, status.released.dropped) == (0, 50)
    assert (status.stream.subscribed, status.sent, status.granted) == (1, 1, 1)
    assert rig.dxlink.subscriptions() == at_server(stays)
    view.set(window)  # asked for again: an addition like any other
    await rig.settled()
    assert changes(rig) == Changes(51 + 1 + 50, 0) and status.released.taken_again == 0
    await rig.aclose()


# ---------------------------------------------------------------------- a change in doubt
#
# WP-1.3R, part 1: the server confirms nothing, so what was sent in the 2 s before a rate error
# may not have counted. A held pair must be held for certain: asked for again, nothing is sent
# for it, and a pair that the server does not have would never get a value.


async def test_a_held_pair_whose_addition_is_in_doubt_is_removed_and_asked_for_again(
    market: SyntheticMarket, vclock: VirtualClock
) -> None:
    rig = await make(market, vclock)
    window = pairs(market, 50)
    view = rig.feed.consumer("view", Priority.VIEWS, hold=True)
    view.set(window)
    await rig.settled()
    view.set(())  # let go within a second of its addition
    await rig.settled()
    assert rig.feed.status().released.pairs == 50

    rig.dxlink.change_limit = (0, 60.0)  # the next message is one too many
    other = rig.feed.consumer("other", Priority.VIEWS)
    other.set([SPY])
    await vclock.advance(0.2)
    assert [n.kind for n in rig.notices()] == ["rate"]
    status = rig.feed.status()
    assert (status.released.pairs, status.released.dropped) == (0, 50)
    assert not set(window) & set(rig.feed.held())
    rig.dxlink.change_limit = (10_000, 60.0)

    # Not wanted: the server may hold it, so it is removed.
    await vclock.advance(20)
    await rig.settled()
    assert rig.dxlink.subscriptions() == at_server([SPY])
    removed = changes(rig).removed
    assert removed == 50

    # Wanted again: it is added again, not taken as held.
    view.set(window)
    await vclock.advance(2)
    await rig.settled()
    assert rig.dxlink.subscriptions() == at_server([*window, SPY])
    assert rig.feed.status().released.taken_again == 0
    await rig.aclose()


async def test_an_addition_in_doubt_that_is_let_go_is_removed(
    rig: FeedRig, market: SyntheticMarket
) -> None:
    """Found with WP-1.4D, in the rule of WP-1.3R: an addition taken back after a rate error
    was neither held nor in doubt. Let go before it was sent again, it was never removed, and
    where the server had taken it, it stayed until the next session. No hold is in this."""
    await rig.up()
    first, second = pairs(market, 100)[:50], pairs(market, 100)[50:]
    chain = rig.feed.consumer("chain", Priority.VIEWS)
    chain.set(first)
    await rig.settled()
    assert rig.dxlink.subscriptions() == at_server(first)  # the server took it

    rig.dxlink.change_limit = (0, 60.0)
    chain.set([*first, *second])
    await rig.clock.advance(0.2)
    assert [n.kind for n in rig.notices()] == ["rate"]  # every change waits 5 s now
    assert not set(first) & set(rig.feed.held())
    rig.dxlink.change_limit = (10_000, 60.0)
    chain.set(())  # let go in the pause
    await rig.clock.advance(20)
    await rig.settled()
    assert rig.feed.status().stream.reconnects == 0
    assert rig.dxlink.subscriptions() == set()
    assert rig.feed.status().stream.subscribed == 0


async def test_a_removal_of_a_held_pair_that_a_rate_error_followed_is_repeated(
    market: SyntheticMarket, vclock: VirtualClock
) -> None:
    rig = await make(market, vclock)
    window = pairs(market, 50)
    view = rig.feed.consumer("view", Priority.VIEWS, hold=True)
    view.set(window)
    await rig.settled()
    view.set(())
    await vclock.advance(14.5)
    rig.dxlink.change_limit = (0, 60.0)  # the removal at the end of the hold is one too many
    await vclock.advance(1)
    assert [n.kind for n in rig.notices()] == ["rate"]
    assert rig.dxlink.subscriptions() == at_server(window)
    status = rig.feed.status()
    assert (status.released.pairs, status.sent, status.pending) == (0, 0, 50)
    rig.dxlink.change_limit = (10_000, 60.0)
    await vclock.advance(20)
    await rig.settled()
    assert rig.dxlink.subscriptions() == set() and rig.feed.status().stream.reconnects == 0
    await rig.aclose()


async def test_a_feed_that_sends_nothing_lets_the_held_pairs_go_when_it_sends_again(
    market: SyntheticMarket, vclock: VirtualClock
) -> None:
    """After a refused message nothing is sent until the demand changes (WP-1.3R). The held
    pairs wait with everything else, and are not forgotten."""
    rig = await make(market, vclock)
    window, more = pairs(market, 250)[:50], pairs(market, 250)[50:]
    view = rig.feed.consumer("view", Priority.VIEWS, hold=True)
    view.set(window)
    await vclock.advance(3)
    await rig.settled()
    view.set(())
    await vclock.advance(3)
    rig.dxlink.sub_cap = 100  # the server takes no message that brings it above 100
    other = rig.feed.consumer("other", Priority.VIEWS)
    other.set(more)
    await vclock.advance(30)
    assert [n.kind for n in rig.notices()] == ["refused"] and rig.feed.refused_messages == 1
    assert rig.dxlink.subscriptions() == at_server(window)  # older than the hold, and still there
    rig.dxlink.sub_cap = 25_000
    other.set(more[:10])
    await vclock.advance(5)
    await rig.settled()
    assert rig.dxlink.subscriptions() == at_server(more[:10])
    await rig.aclose()
