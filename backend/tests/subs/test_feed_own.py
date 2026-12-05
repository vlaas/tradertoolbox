"""What the feed does with a consumer's own pairs (`Demand.own`), and a notice that arrives while
a send is under way (WP-1.5R, part 1).

The review of 2026-12-05 found that the surface judged its own pairs from figures of the whole
feed (`FeedStatus.pending`, `resting`, `changing`), so that another page's scroll or a sweep
delayed its smile without end. A consumer now reads the exceptions among its own pairs: cut by
the budget, resting, not held by the connection yet. A pair in none of the three is granted and
held: its value can come.

The second half needs a stream whose send does not answer inside the call, which the fake
stream's does: a made-up one, of twenty lines, that waits where the test tells it to.
"""

import asyncio
from collections.abc import Collection
from datetime import UTC, datetime
from typing import Any

import pytest

from broker.test_stream_session import option_quotes
from s3t.broker.fake.clock import VirtualClock
from s3t.broker.fake.market import SyntheticMarket
from s3t.broker.interface import EventType, StreamNotice, StreamState, Sub
from s3t.config import SubscriptionsConfig
from s3t.subs.feed import NOTHING, Own, Priority
from s3t.subs.local import LocalFeed

from .conftest import FeedRig

pytestmark = pytest.mark.anyio


def quotes(market: SyntheticMarket, count: int, first: int = 0) -> list[Sub]:
    return option_quotes(market, first + count)[first:]


async def test_a_pair_is_unsent_until_the_connection_holds_it(
    rig: FeedRig, market: SyntheticMarket
) -> None:
    await rig.up()
    subs = quotes(market, 30)
    demand = rig.feed.consumer("view", Priority.VIEWS)
    assert demand.own() is NOTHING
    demand.set(subs)
    # Stated, and not through a grant yet: nothing of it is held.
    assert demand.own() == Own(unsent=frozenset(subs))
    await rig.settled()
    assert demand.own() is NOTHING
    # More pairs: only the new ones are exceptions.
    more = quotes(market, 10, first=30)
    demand.set(subs + more)
    assert demand.own() == Own(unsent=frozenset(more))
    await rig.settled()
    assert demand.own() is NOTHING


async def test_another_consumers_changes_are_not_mine(
    rig: FeedRig, market: SyntheticMarket
) -> None:
    """The fault that was found, at the feed: the whole feed is changing and pending, and this
    consumer's pairs are all held."""
    await rig.up()
    mine = quotes(market, 20)
    demand = rig.feed.consumer("surface", Priority.VIEWS)
    demand.set(mine)
    await rig.settled()
    other = rig.feed.consumer("scroll", Priority.VIEWS)
    for step in range(5):
        other.set(quotes(market, 40, first=100 + 10 * step))
        status = rig.feed.status()
        assert status.changing
        assert demand.own() is NOTHING
        await rig.clock.advance(0.03)  # inside the gathering time: the feed stays changing
    # A pair of mine that the other consumer asks for too is neither cut nor unsent.
    other.set(mine[:5])
    await rig.clock.advance(3)  # the pacer lets the removals through
    assert demand.own() is NOTHING and other.own() is NOTHING


async def test_the_pairs_that_the_budget_cuts_are_named(
    market: SyntheticMarket, vclock: VirtualClock
) -> None:
    rig = FeedRig(market, vclock, SubscriptionsConfig(limit=40, reserve=0))
    try:
        await rig.up()
        mine = quotes(market, 30)
        demand = rig.feed.consumer("surface", Priority.VIEWS)
        demand.set(mine)
        await rig.settled()
        assert demand.own() is NOTHING
        # A consumer of a higher class takes 25 of the 40: 15 are left for these 30.
        first = rig.feed.consumer("positions", Priority.POSITIONS)
        first.set(quotes(market, 25, first=200))
        await rig.settled()
        cut = rig.reductions()[-1]
        assert cut.consumer == "surface" and len(cut.cut) == 15
        assert demand.own() == Own(cut=frozenset(cut.cut))
        assert set(cut.cut) == set(mine[15:])  # the last of its order
        # The cut is over: the pairs are sent again, and are unsent until they are.
        first.set([])
        await rig.clock.advance(0.06)
        await rig.clock.settle()
        await asyncio.wait_for(rig.feed.settled(), timeout=2.0)
        assert demand.own() is NOTHING
    finally:
        await rig.aclose()


async def test_a_pair_that_rests_is_named_until_it_counts(
    rig: FeedRig, market: SyntheticMarket
) -> None:
    await rig.up()
    held, moving = quotes(market, 10), quotes(market, 10, first=10)
    demand = rig.feed.consumer("view", Priority.VIEWS)
    demand.set(held)
    await rig.settled()
    demand.set(held + moving, resting=moving)
    assert demand.own() == Own(resting=frozenset(moving))
    await rig.clock.advance(0.5)
    assert demand.own() == Own(resting=frozenset(moving))
    await rig.clock.advance(0.7)  # the rest of 1 s is over: they count, and are sent
    await asyncio.wait_for(rig.feed.settled(), timeout=2.0)
    assert demand.own() is NOTHING
    # A marked pair that the connection holds does not rest.
    demand.set(held + moving, resting=held + moving)
    assert demand.own() is NOTHING


async def test_a_lost_session_holds_nothing(rig: FeedRig, market: SyntheticMarket) -> None:
    await rig.up()
    subs = quotes(market, 20)
    demand = rig.feed.consumer("view", Priority.VIEWS)
    demand.set(subs)
    await rig.settled()
    rig.dxlink.drop()
    await rig.clock.settle()
    assert demand.own() == Own(unsent=frozenset(subs))
    await rig.clock.advance(4)
    assert demand.own() is NOTHING
    demand.close()
    assert demand.own() is NOTHING


# ---------------------------------------------------------------------- a notice inside a send


class SlowStream:
    """A stream whose sends wait until the test lets them through. Nothing else of a stream."""

    def __init__(self, sink: Any) -> None:
        self.sink = sink
        self.gate = asyncio.Event()
        self.gate.set()
        self.calls: list[tuple[str, tuple[Sub, ...]]] = []
        self.entered = asyncio.Event()

    def start(self) -> None:
        self.sink(StreamState(1, "connected", datetime(2026, 12, 1, 15, 0, tzinfo=UTC)))

    async def _send(self, kind: str, subs: Collection[Sub]) -> None:
        self.entered.set()
        await self.gate.wait()
        self.calls.append((kind, tuple(subs)))

    async def subscribe(self, subs: Collection[Sub]) -> None:
        await self._send("add", subs)

    async def unsubscribe(self, subs: Collection[Sub]) -> None:
        await self._send("remove", subs)

    def status(self) -> Any:
        return None

    async def aclose(self) -> None:
        pass


class SlowBroker:
    def __init__(self) -> None:
        self.made: SlowStream | None = None

    def stream(self, sink: Any) -> SlowStream:
        self.made = SlowStream(sink)
        return self.made

    def data_time(self) -> datetime:
        return datetime(2026, 12, 1, 15, 0, tzinfo=UTC)


def rate_notice() -> StreamNotice:
    at = datetime(2026, 12, 1, 15, 0, tzinfo=UTC)
    return StreamNotice(2, at, "rate", "too many changes", EventType.QUOTE)


@pytest.mark.parametrize("kind", ["remove", "add"])
async def test_a_send_that_a_notice_overtook_is_in_doubt(vclock: VirtualClock, kind: str) -> None:
    """The review of 2026-12-05: a notice arrived while a removal was being sent. The plan was
    made anew inside the notice, so the chunk was not counted when its send came back: the pair
    stayed "held for certain" at the manager and was gone at the server. Asked again, it cost no
    change, and never had a value. The mirror for an addition: not counted, held at the server;
    let go before it was sent again, it was never removed."""
    broker = SlowBroker()
    feed = LocalFeed(broker, SubscriptionsConfig(), clock=vclock.monotonic, sleep=vclock.sleep)  # type: ignore[arg-type]
    feed.start()
    stream = broker.made
    assert stream is not None
    pair = Sub(".SPY261218C500", EventType.QUOTE)
    other = Sub(".SPY261218C505", EventType.QUOTE)
    demand = feed.consumer("view", Priority.VIEWS)
    try:
        if kind == "remove":
            demand.set([pair, other])
            await vclock.advance(3.0)  # long ago: the notice takes back nothing of it
            assert set(feed.held()) == {pair, other}
            demand.set([other])  # the pair is let go: its removal is planned
        else:
            demand.set([other])
            await vclock.advance(3.0)
            demand.set([pair, other])
        stream.entered.clear()
        stream.gate.clear()
        await vclock.advance(0.1)
        assert stream.entered.is_set()  # the send of the pair is under way
        before = len(stream.calls)
        stream.sink(rate_notice())  # the server says: too fast
        stream.gate.set()
        await vclock.settle()
        assert stream.calls[before] == (kind, (pair,))  # it went out all the same
        # Whether it counted is not known: the pair is not held for certain.
        assert pair not in feed.held()
        if kind == "remove":
            demand.set([pair, other])  # asked again: it has to be sent again
        else:
            demand.set([other])  # let go: it has to be removed
        await vclock.advance(10.0)  # past the pause after the rate error
        sent = [call for call in stream.calls[before + 1 :] if pair in call[1]]
        want = "add" if kind == "remove" else "remove"
        assert sent and sent[-1][0] == want, stream.calls[before:]
        assert (pair in feed.held()) == (kind == "remove")
    finally:
        await feed.aclose()
