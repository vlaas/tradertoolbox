"""When the fill after a return of the stream ends (BRK-06, SUB-02; WP-1.7R, part 1b; the header
of ``s3t.subs.local``, "It says where it is").

Found by the review of 2026-12-14: "resubscribing" and the fast rate lasted until the plan was
empty. With a sweep of the open interest waiting for its share of the change budget that was 27 s
after every pair of the views had been sent, with every change of those seconds at 1,000 a second.
The fill is what was granted when the session opened and counts in no share: it ends when that is
sent. On the fake stream and the virtual clock.
"""

import pytest

from broker.test_stream_session import option_quotes
from s3t.broker.fake.clock import VirtualClock
from s3t.broker.fake.market import SyntheticMarket
from s3t.broker.interface import EventType, Sub
from s3t.subs.feed import Demand, Priority

from .conftest import FeedRig
from .test_feed_refill import at_the_server, back, capped
from .test_feed_share import summaries

pytestmark = pytest.mark.anyio

SWEEP = "interest"


def share_used(rig: FeedRig) -> int:
    return rig.feed._pacer.used(SWEEP)  # type: ignore[attr-defined]


async def a_view_and_a_sweep_that_used_its_share(
    rig: FeedRig, market: SyntheticMarket
) -> tuple[Demand, list[Sub]]:
    """A view of 900 quotes on a steady session, and a sweep that has just sent the 4,000 changes
    of its share of the minute, in three batches of 800 pairs: it holds the third. The sweep's
    consumer and the summaries it has not asked yet."""
    await rig.up()
    rig.tick_every_second()  # so that a quiet minute is not taken for a stall
    rig.feed.consumer("chain", Priority.VIEWS).set(option_quotes(market, 900))
    await rig.clock.advance(65)
    assert at_the_server(rig) == 900
    sweep = rig.feed.consumer(SWEEP, Priority.VIEWS, share=0.5)
    pairs = summaries(market, 4000)
    for batch in range(3):
        sweep.set(pairs[800 * batch : 800 * batch + 800])
        for _ in range(200):
            await rig.clock.advance(0.1)
            if rig.feed.status().pending == 0:
                break
    assert share_used(rig) == 4000 and at_the_server(rig, "Summary") == 800
    assert rig.feed.status().pending == 0
    return sweep, pairs[2400:]


async def test_a_sweeps_chunk_that_waits_for_its_share_holds_no_fill_open(
    rig: FeedRig, market: SyntheticMarket
) -> None:
    """The sweep's batch is granted when the session opens, and its share of the minute is used:
    it waits half a minute. The fill is the view's 900 pairs, and it ends when they are sent."""
    await a_view_and_a_sweep_that_used_its_share(rig, market)
    await back(rig)
    assert rig.feed.status().resubscribing
    await rig.clock.advance(1.0)
    status = rig.feed.status()
    assert at_the_server(rig) == 900 and at_the_server(rig, "Summary") == 0
    assert status.pending == 800  # the sweep's batch, which waits for its share
    assert not status.resubscribing and rig.fills()[-1].phase == "resubscribed"
    # The fast rate ended with the fill: a view's change goes at 150 a second.
    rig.feed.consumer("list", Priority.VIEWS).set(option_quotes(market, 1400)[900:])
    await rig.clock.advance(1.0)
    assert 900 + 100 <= at_the_server(rig) <= 900 + 250
    # The sweep's pairs go as its minute frees, and no faster.
    most = 0
    for _ in range(45):
        await rig.clock.advance(1.0)
        most = max(most, share_used(rig))
        assert not rig.feed.status().resubscribing
    assert at_the_server(rig, "Summary") == 800 and rig.feed.status().pending == 0
    assert most <= 4000 and rig.feed.status().changes_last_minute <= 8000
    assert rig.dxlink.rejected_changes == 0 and rig.feed.status().rate_errors == 0


async def test_a_batch_that_is_stated_after_the_session_opened_is_no_part_of_the_fill(
    rig: FeedRig, market: SyntheticMarket
) -> None:
    """The sweep holds nothing when the session opens and states its next batch while the fill
    goes: the batch waits for its share, and the fill ends with the view's pairs all the same."""
    sweep, more = await a_view_and_a_sweep_that_used_its_share(rig, market)
    sweep.set([])
    await back(rig)
    await rig.clock.advance(0.3)
    assert rig.feed.status().resubscribing and 0 < at_the_server(rig) < 900
    sweep.set(more[:200])
    await rig.clock.advance(1.0)
    status = rig.feed.status()
    assert at_the_server(rig) == 900 and at_the_server(rig, "Summary") == 0
    assert status.pending == 200
    assert not status.resubscribing and rig.fills()[-1].phase == "resubscribed"
    # One fill, of this return: the first session opened with nothing granted.
    assert [fill.phase for fill in rig.fills()] == ["resubscribing", "resubscribed"]
    await rig.clock.advance(45)
    assert at_the_server(rig, "Summary") == 200 and rig.feed.status().pending == 0
    assert rig.dxlink.rejected_changes == 0 and rig.feed.status().rate_errors == 0


async def test_the_pairs_of_a_share_with_room_go_in_their_place_and_are_not_waited_for(
    rig: FeedRig, market: SyntheticMarket
) -> None:
    """A sweep whose share has room: its pairs go in their place of the plan, behind the view's
    of its class. The fill ends with the view's pairs, so the sweep's go at the ordinary rate
    from there: 100 after two thirds of a second and 100 after as much again. They went at
    1,000 a second while the fill lasted until the plan was empty. With pairs of a lower class
    behind them they go inside the fill, as before
    (``test_the_views_pairs_go_first_in_a_fast_refill``)."""
    await rig.up()
    rig.tick_every_second()  # so that a quiet minute is not taken for a stall
    options = [sub.symbol for sub in option_quotes(market, 1100)]
    rig.feed.consumer("chain", Priority.VIEWS).set([Sub(s, EventType.QUOTE) for s in options[:900]])
    rig.feed.consumer(SWEEP, Priority.VIEWS, share=0.5).set(
        [Sub(s, EventType.SUMMARY) for s in options[900:]]
    )
    await rig.clock.advance(65)
    await back(rig)
    await rig.clock.advance(1.0)
    assert at_the_server(rig) == 900 and not rig.feed.status().resubscribing
    assert at_the_server(rig, "Summary") <= 100
    await rig.clock.advance(1.5)
    assert at_the_server(rig, "Summary") == 200 and rig.feed.status().pending == 0
    assert rig.dxlink.rejected_changes == 0


async def test_a_fill_that_waits_for_the_minute_is_not_over_and_a_pair_let_go_is_not_waited_for(
    market: SyntheticMarket, vclock: VirtualClock
) -> None:
    """A refill larger than the minute's cap: 300 of 450 pairs go, and the rest waits for the
    minute. The fill is not over while they wait. When the view lets them go, it is."""
    rig = capped(market, vclock, 300)
    await rig.up()
    rig.tick_every_second()  # so that a quiet minute is not taken for a stall
    view = rig.feed.consumer("chain", Priority.VIEWS)
    quotes = option_quotes(market, 450)
    view.set(quotes)
    await vclock.advance(130)
    assert at_the_server(rig) == 450 and not rig.feed.status().resubscribing
    await back(rig)
    await vclock.advance(1.0)
    assert at_the_server(rig) == 300 and rig.feed.status().resubscribing
    await vclock.advance(30)
    assert rig.feed.status().resubscribing and rig.feed.status().pending == 150
    held = set(rig.feed.held())
    view.set([sub for sub in quotes if sub in held])
    await vclock.advance(0.2)
    status = rig.feed.status()
    assert not status.resubscribing and status.pending == 0
    assert rig.fills()[-1].phase == "resubscribed"
    assert rig.dxlink.rejected_changes == 0
    await rig.aclose()
