"""A consumer's share of the change budget (SUB-02; decided 2026-12-08, owner; requirements,
section 3, "The backend session, second half", decision 5): the sweeps of the open interest take
at most half of the changes of any minute, as a reserve for the others; within it they go at the
full rate. On the fake stream, whose limit is the feed's minute."""

import pytest

from broker.test_stream_session import option_quotes
from s3t.broker.fake.clock import VirtualClock
from s3t.broker.fake.market import SyntheticMarket
from s3t.broker.interface import EventType, Sub
from s3t.subs.feed import Priority

from .conftest import FeedRig
from .test_feed_refill import at_the_server, capped

pytestmark = pytest.mark.anyio


def summaries(market: SyntheticMarket, n: int) -> list[Sub]:
    return [Sub(s.symbol, EventType.SUMMARY) for s in option_quotes(market, n)]


async def test_with_no_view_a_sweep_goes_at_the_full_rate_up_to_its_share(
    market: SyntheticMarket, vclock: VirtualClock
) -> None:
    rig = capped(market, vclock, 1000)
    await rig.up()
    rig.tick_every_second()  # so that a quiet minute is not taken for a stall
    rig.feed.consumer("interest", Priority.VIEWS, share=0.5).set(summaries(market, 800))
    await vclock.advance(1.05)
    # A chunk of 100 at once and the next after 0.67 s: 150 a second, the full rate. At half of
    # it the second would come after 1.33 s.
    assert at_the_server(rig, "Summary") == 200
    await vclock.advance(30)
    assert at_the_server(rig, "Summary") == 500  # its share of the minute, and no more
    assert rig.feed.status().pending == 300
    await vclock.advance(40)  # the first of the minute are a minute old
    assert at_the_server(rig, "Summary") == 800
    assert rig.dxlink.rejected_changes == 0
    await rig.aclose()


async def test_a_sweep_takes_no_more_than_its_share_while_a_view_waits(
    market: SyntheticMarket, vclock: VirtualClock
) -> None:
    """A view that changes every 10 s beside a large sweep: the sweep keeps to its half of the
    minute, the view's changes go first, and the server's limit, the feed's minute, is never
    passed."""
    rig = capped(market, vclock, 1000)
    await rig.up()
    rig.tick_every_second()  # so that a quiet minute is not taken for a stall
    quotes = option_quotes(market, 900)
    view = rig.feed.consumer("chain", Priority.VIEWS)
    view.set(quotes[:100])
    rig.feed.consumer("interest", Priority.VIEWS, share=0.5).set(summaries(market, 800))
    shown = quotes[:100]
    for scroll in range(1, 6):
        await vclock.advance(10)
        assert at_the_server(rig, "Summary") <= 500
        shown = quotes[100 * scroll : 100 * scroll + 100]
        view.set(shown)
    await vclock.advance(8)  # 58 s from the start
    assert at_the_server(rig, "Summary") == 500  # its share, though 300 wait
    # The views had the rest of the minute: their changes went until the minute was used.
    status = rig.feed.status()
    assert status.changes_last_minute <= 1000 and rig.dxlink.rejected_changes == 0
    # When the minute frees, the view's last change goes before the sweep's next chunk.
    await vclock.advance(10)
    held = {symbol for kind, symbol in rig.dxlink.subscriptions() if kind == "Quote"}
    assert held == {sub.symbol for sub in shown}
    await vclock.advance(70)
    await rig.settled()
    assert at_the_server(rig, "Summary") == 800 and rig.dxlink.rejected_changes == 0
    await rig.aclose()


async def test_a_share_too_small_for_a_chunk_is_refused(rig: FeedRig) -> None:
    with pytest.raises(ValueError, match="share"):
        rig.feed.consumer("tiny", Priority.VIEWS, share=0.001)
