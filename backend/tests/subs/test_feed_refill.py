"""The refill after a return of the stream (SUB-02; decided 2026-12-08, owner; requirements,
section 3, "The backend session, first half" and "... second half"): 1,000 changes a second after
a session of at least 60 s, 150 after a shorter one, the cap of the minute over every session.
On the fake stream, whose own count of changes refuses what goes beyond its limit."""

import pytest

from broker.test_stream_session import option_quotes
from s3t.broker.fake.clock import VirtualClock
from s3t.broker.fake.market import SyntheticMarket
from s3t.broker.interface import EventType, Sub
from s3t.config import SubscriptionsConfig
from s3t.subs.feed import Priority

from .conftest import FeedRig

pytestmark = pytest.mark.anyio


def at_the_server(rig: FeedRig, event: str = "Quote") -> int:
    return sum(1 for kind, _ in rig.dxlink.subscriptions() if kind == event)


async def back(rig: FeedRig) -> None:
    """Drop the stream and wait until a new session is open; nothing of it is sent yet."""
    before = rig.dxlink.session
    rig.dxlink.drop()
    for _ in range(400):
        await rig.clock.advance(0.05)
        if rig.dxlink.session is not before and rig.feed.status().stream.phase == "connected":
            return
    raise AssertionError("the stream did not come back")


def capped(market: SyntheticMarket, vclock: VirtualClock, cap: int) -> FeedRig:
    """A feed whose minute holds ``cap`` changes, on a server that refuses more than that."""
    config = SubscriptionsConfig(changes_per_minute=2000 + cap, change_reserve=2000)
    rig = FeedRig(market, vclock, config)
    rig.dxlink.change_limit = (cap, 60.0)
    return rig


async def test_a_return_after_a_steady_session_refills_at_the_fast_rate(
    rig: FeedRig, market: SyntheticMarket
) -> None:
    await rig.up()
    rig.tick_every_second()  # so that a quiet minute is not taken for a stall
    subs = option_quotes(market, 900)
    rig.feed.consumer("chain", Priority.VIEWS).set(subs)
    await rig.clock.advance(65)  # the first fill at 150 a second, then a steady session
    assert at_the_server(rig) == 900
    await back(rig)
    await rig.clock.advance(1.0)
    # 900 pairs within a second: 1,000 a second. At 150 a second it would be 250.
    assert at_the_server(rig) == 900
    assert rig.feed.status().pending == 0 and rig.dxlink.rejected_changes == 0
    # The fill is done: the ordinary rate again.
    rig.feed.consumer("list", Priority.VIEWS).set(option_quotes(market, 1400)[900:])
    await rig.clock.advance(1.0)
    assert at_the_server(rig) <= 900 + 250


async def test_a_return_after_a_short_session_refills_at_the_ordinary_rate(
    rig: FeedRig, market: SyntheticMarket
) -> None:
    await rig.up()
    rig.tick_every_second()  # so that a quiet minute is not taken for a stall
    rig.feed.consumer("chain", Priority.VIEWS).set(option_quotes(market, 900))
    await rig.clock.advance(65)
    await back(rig)
    await rig.clock.advance(10)  # a session of 10 s
    assert at_the_server(rig) == 900
    await back(rig)
    await rig.clock.advance(1.0)
    assert 100 <= at_the_server(rig) <= 250


async def test_a_refill_larger_than_the_minutes_cap_stops_at_the_cap(
    market: SyntheticMarket, vclock: VirtualClock
) -> None:
    rig = capped(market, vclock, 300)
    await rig.up()
    rig.tick_every_second()  # so that a quiet minute is not taken for a stall
    rig.feed.consumer("chain", Priority.VIEWS).set(option_quotes(market, 450))
    await vclock.advance(130)  # the first fill took a minute and a second: the cap
    assert at_the_server(rig) == 450
    await back(rig)
    await vclock.advance(1.0)
    assert at_the_server(rig) == 300  # fast, up to the cap
    await vclock.advance(55)
    assert at_the_server(rig) == 300 and rig.feed.status().pending == 150
    await vclock.advance(10)
    await rig.settled()
    assert at_the_server(rig) == 450
    assert rig.dxlink.rejected_changes == 0
    await rig.aclose()


async def test_a_connection_that_flaps_never_puts_more_than_the_cap_into_a_minute(
    market: SyntheticMarket, vclock: VirtualClock
) -> None:
    """Sessions of 61 s and of 3 s by turns: each return refills, fast after a steady one. The
    server's limit is the feed's cap; it would refuse a change beyond it."""
    rig = capped(market, vclock, 300)
    await rig.up()
    rig.tick_every_second()  # so that a quiet minute is not taken for a stall
    rig.feed.consumer("chain", Priority.VIEWS).set(option_quotes(market, 250))
    await vclock.advance(65)
    for lasts in (61.0, 3.0, 61.0, 3.0, 3.0, 61.0):
        await back(rig)
        await vclock.advance(lasts)
    await vclock.advance(70)
    await rig.settled()
    assert at_the_server(rig) == 250
    assert rig.dxlink.rejected_changes == 0 and rig.feed.status().rate_errors == 0
    assert rig.feed.status().stream.reconnects >= 6
    await rig.aclose()


async def test_the_views_pairs_go_first_in_a_fast_refill(
    rig: FeedRig, market: SyntheticMarket
) -> None:
    """The highest class first, and in it the pairs of a consumer with a share of the budget
    (a sweep) after the others: a view's Greeks before the summaries of the sweep."""
    await rig.up()
    rig.tick_every_second()  # so that a quiet minute is not taken for a stall
    options = [sub.symbol for sub in option_quotes(market, 400)]
    view = [Sub(s, EventType.QUOTE) for s in options[:100]]
    view += [Sub(s, EventType.GREEKS) for s in options[:100]]
    sweep = [Sub(s, EventType.SUMMARY) for s in options[100:300]]
    scan = [Sub(s, EventType.TRADE) for s in options[300:400]]
    rig.feed.consumer("chain", Priority.VIEWS).set(view)
    rig.feed.consumer("interest", Priority.VIEWS, share=0.5).set(sweep)
    rig.feed.consumer("scan", Priority.BACKGROUND).set(scan)
    await rig.clock.advance(65)
    messages = len(rig.sent("FEED_SUBSCRIPTION"))
    await back(rig)
    await rig.clock.advance(2.0)
    again = [m for m in rig.sent("FEED_SUBSCRIPTION")[messages:] if "add" in m]
    kinds = [m["add"][0]["type"] for m in again]
    assert kinds == ["Quote", "Greeks", "Summary", "Summary", "Trade"]
    assert rig.feed.status().pending == 0
