"""The latest values and the flush (MKT-02, MKT-03, MKT-07).

The market state runs on the real feed, session and conversion against the fake stream, so a
value has gone the whole way from the broker's wire. Where a test needs a certain event it puts
a batch of its own into the feed.
"""

import asyncio
import logging
import math
from datetime import UTC, timedelta

import pytest

from broker.test_stream_session import option_quotes
from s3t.broker.fake.clock import VirtualClock
from s3t.broker.fake.market import SyntheticMarket
from s3t.broker.interface import CandlePeriod, EventBatch, EventType, Quote, Sub, Trade
from s3t.broker.limits import ChangePacer, Share
from s3t.config import SubscriptionsConfig
from s3t.market.state import EVENTS, YIELD_EVERY, Flush, MarketState
from s3t.subs.feed import Lost, Priority

from .conftest import ASOF, PERIOD, MarketRig, quotes

pytestmark = pytest.mark.anyio

QUOTE, TRADE = EventType.QUOTE, EventType.TRADE
SPY, SPX, AAPL = Sub("SPY", QUOTE), Sub("SPX", QUOTE), Sub("AAPL", QUOTE)


def bid(rig: MarketRig, symbol: str) -> float:
    return rig.state.column(QUOTE, "bid", [symbol])[0]


# ---------------------------------------------------------------------- the latest value


async def test_the_latest_value_per_symbol_and_event_type(rig: MarketRig) -> None:
    await rig.up()
    await rig.want(SPY, Sub("SPY", TRADE), Sub("SPX", TRADE))
    quote, trade = rig.state.latest(QUOTE, "SPY"), rig.state.latest(TRADE, "SPY")
    assert quote is not None and isinstance(quote.record, Quote)
    assert trade is not None and isinstance(trade.record, Trade)
    assert quote.record == rig.rows(QUOTE, "SPY")[-1]
    # The receipt time is the one of the batch, an aware instant in UTC (GEN-10).
    assert quote.received_at == rig.batches(QUOTE)[-1].received_at
    assert quote.received_at.tzinfo is UTC
    assert rig.state.latest(QUOTE, "AAPL") is None and rig.state.latest(QUOTE, "SPX") is None

    before = quote.record
    await rig.clock.advance(3)
    rig.dxlink.tick()
    await rig.clock.settle()
    after = rig.state.latest(QUOTE, "SPY")
    assert after is not None and after.record != before
    assert after.record == rig.rows(QUOTE, "SPY")[-1]
    assert after.received_at == ASOF + timedelta(seconds=3.06)
    assert quote.record == before  # what a caller was given does not change under it


async def test_an_event_replaces_the_whole_value(rig: MarketRig) -> None:
    """A bid that has gone missing is missing: it does not keep its old value (MKT-07)."""
    await rig.up()
    await rig.want(SPY)
    assert bid(rig, "SPY") > 0
    rig.dxlink.no_bid = {"SPY"}
    await rig.clock.advance(1)
    rig.dxlink.tick()
    await rig.clock.settle()
    assert math.isnan(bid(rig, "SPY"))
    assert rig.state.column(QUOTE, "ask", ["SPY"])[0] > 0


async def test_columns_for_an_array_operation(rig: MarketRig) -> None:
    await rig.up()
    await rig.want(SPY, AAPL)
    column = rig.state.column(QUOTE, "bid", ["AAPL", "NOSUCH", "SPY"])
    assert column[0] == rig.rows(QUOTE, "AAPL")[-1].bid
    assert math.isnan(column[1])  # no value reads as missing, never as zero
    assert column[2] == rig.rows(QUOTE, "SPY")[-1].bid
    received = rig.state.received(QUOTE, ["AAPL", "NOSUCH"])
    assert received[0] is not None and received[1] is None
    assert rig.state.column(QUOTE, "bid", []) == []
    with pytest.raises(ValueError):
        rig.state.column(QUOTE, "no such field", ["SPY"])


async def test_the_last_event_received_wins(rig: MarketRig) -> None:
    """Also when the broker's messages come late and in the wrong order."""
    await rig.up()
    await rig.want(SPY)
    rig.dxlink.hold()
    for _ in range(3):
        await rig.clock.advance(1)
        rig.dxlink.tick()
    rig.dxlink.release(reverse=True)
    await rig.clock.settle()
    latest = rig.state.latest(QUOTE, "SPY")
    assert latest is not None and latest.record == rig.rows(QUOTE, "SPY")[-1]
    # Twice in one batch: the later one.
    twice = [["SPY", "SPY"], [1.0, 2.0], [3.0, 4.0], *[[1.0, 1.0]] * 2, *[[None, None]] * 2]
    await rig.publish(EventBatch(0, QUOTE, rig.clock.wall(), tuple(twice)))
    assert bid(rig, "SPY") == 2.0


async def test_candles_are_not_read(rig: MarketRig) -> None:
    """Their history comes newest first, so the last one received is the oldest bar."""
    assert EventType.CANDLE not in EVENTS and len(EVENTS) == len(EventType) - 1
    await rig.up()
    day = Sub("SPY", EventType.CANDLE, CandlePeriod(1, "day"), ASOF - timedelta(days=10))
    await rig.want(day, SPY)
    assert rig.rows(EventType.CANDLE)  # the feed carried them
    assert rig.state.status().values[QUOTE] == 1
    assert set(rig.state.status().values) == set(EVENTS)


# ---------------------------------------------------------------------- the flush


async def test_a_flush_holds_only_what_changed(rig: MarketRig) -> None:
    await rig.up()
    await rig.want(SPY, SPX, AAPL, Sub("SPY", TRADE))
    flushes = rig.collect(rig.state.changes("test"))
    await rig.clock.advance(2)
    assert flushes == []  # nothing changed, so nothing is flushed
    await rig.publish(quotes(rig, AAPL=(199.0, 199.1)))
    assert flushes == []  # not before the period is over
    await rig.clock.advance(PERIOD)
    assert [f.changed for f in flushes] == [{QUOTE: frozenset({"AAPL"})}]
    # At the end of a period that began when the state was started.
    assert flushes[0].symbols == {"AAPL"} and flushes[0].at == ASOF + timedelta(seconds=2.5)
    await rig.clock.advance(2)
    assert len(flushes) == 1  # what was flushed is not flushed again

    await rig.publish(quotes(rig, SPY=(1.0, 2.0)), quotes(rig, SPX=(1.0, 2.0), SPY=(1.0, 2.1)))
    trade = (["SPY"], [1.5], [1.0], [None], [9.0])
    await rig.publish(EventBatch(0, TRADE, rig.clock.wall(), trade))
    await rig.clock.advance(PERIOD)
    changed = {QUOTE: frozenset({"SPY", "SPX"}), TRADE: frozenset({"SPY"})}
    assert [f.changed for f in flushes[1:]] == [changed]
    assert rig.state.status().flushes == 2


async def test_a_live_tick_flushes_the_symbols_that_moved(rig: MarketRig) -> None:
    await rig.up()
    await rig.want(SPY, SPX, AAPL)
    flushes = rig.collect(rig.state.changes("test"))
    await rig.clock.advance(PERIOD)
    seen = len(rig.batches(QUOTE))
    rig.dxlink.tick()
    await rig.clock.advance(PERIOD)
    moved = {row.symbol for batch in rig.batches(QUOTE)[seen:] for row in batch.rows()}
    assert moved and set().union(*(f.symbols for f in flushes)) == moved


async def test_one_flush_per_period_however_many_events(rig: MarketRig) -> None:
    await rig.up()
    await rig.want(SPY)
    flushes = rig.collect(rig.state.changes("test"))
    assert rig.state.period() == PERIOD  # as the server granted it
    for _ in range(20):  # every 0.1 s for two seconds
        await rig.publish(quotes(rig, SPY=(1.0, 2.0)))
        await rig.clock.advance(0.1)
    assert len(flushes) == 4


async def test_the_configured_period_holds_until_the_server_grants_one(rig: MarketRig) -> None:
    assert rig.state.period() == 2.0 and rig.state.status().period == 2.0
    await rig.up()
    assert rig.state.period() == PERIOD


async def test_a_late_taker_gets_the_union_and_nothing_is_lost(rig: MarketRig) -> None:
    await rig.up()
    await rig.want(SPY, SPX, AAPL)
    quick, late = rig.state.changes("quick"), rig.state.changes("late")
    flushes = rig.collect(quick)
    for symbol in ("SPY", "SPX", "SPY", "AAPL"):
        await rig.publish(quotes(rig, **{symbol: (1.0, 2.0)}))
        await rig.clock.advance(PERIOD)
    assert [f.symbols for f in flushes] == [{"SPY"}, {"SPX"}, {"SPY"}, {"AAPL"}]
    flush = await late.__anext__()  # one flush with all of it: no queue has built up
    assert flush.changed == {QUOTE: frozenset({"SPY", "SPX", "AAPL"})}
    with pytest.raises(TimeoutError):
        await asyncio.wait_for(late.__anext__(), 0.01)


async def test_a_taker_starts_empty_and_ends_when_closed(rig: MarketRig) -> None:
    await rig.up()
    await rig.want(SPY)
    taker = rig.state.changes("test")
    flushes = rig.collect(taker)
    await rig.clock.advance(PERIOD)
    assert flushes == [] and bid(rig, "SPY") > 0  # the values first wanted are in the state
    taker.close()
    taker.close()
    await rig.publish(quotes(rig, SPY=(1.0, 2.0)))
    await rig.clock.advance(PERIOD)
    assert flushes == []
    await rig.state.aclose()
    ended = rig.state.changes("after the end")
    assert [f async for f in ended] == []


# ---------------------------------------------------------------------- pairs not granted


async def test_the_value_of_a_released_pair_is_dropped_and_flushed(rig: MarketRig) -> None:
    await rig.up()
    await rig.want(SPY, AAPL)
    flushes = rig.collect(rig.state.changes("test"))
    await rig.clock.advance(PERIOD)
    await rig.want(SPY)
    await rig.clock.advance(PERIOD)
    assert rig.state.latest(QUOTE, "AAPL") is None and math.isnan(bid(rig, "AAPL"))
    assert rig.state.latest(QUOTE, "SPY") is not None
    assert flushes[-1].changed == {QUOTE: frozenset({"AAPL"})}  # the taker is told

    # An event that was still on its way when the removal went out is not served.
    await rig.publish(quotes(rig, AAPL=(199.0, 199.1)))
    assert rig.state.latest(QUOTE, "AAPL") is None
    assert rig.state.status().aside == 0


async def test_a_pair_that_the_budget_cut_does_not_look_live(market, vclock) -> None:
    """SUB-03: its last value would stand still among values that move."""
    config = SubscriptionsConfig(limit=3, reserve=1)
    rig = MarketRig(market, vclock, config)
    try:
        await rig.up()
        await rig.want(SPY, AAPL)
        assert rig.state.latest(QUOTE, "AAPL") is not None
        rig.feed.consumer("positions", Priority.POSITIONS).set([Sub("SPX", TRADE)])
        await rig.settled()
        assert [r.consumer for r in rig.reductions()] == ["test"]
        await rig.clock.advance(PERIOD)
        assert rig.state.latest(QUOTE, "AAPL") is None
        assert rig.state.latest(QUOTE, "SPY") is not None
        assert rig.state.latest(TRADE, "SPX") is not None
    finally:
        await rig.aclose()


async def test_a_pair_wanted_by_another_consumer_stays(rig: MarketRig) -> None:
    await rig.up()
    other = rig.feed.consumer("other", Priority.BACKGROUND)
    other.set([AAPL])
    await rig.want(SPY, AAPL)
    await rig.want(SPY)
    await rig.clock.advance(5 + PERIOD)
    assert rig.state.latest(QUOTE, "AAPL") is not None
    other.close()
    await rig.settled()
    await rig.clock.advance(PERIOD)
    assert rig.state.latest(QUOTE, "AAPL") is None


# ---------------------------------------------------------------------- a pair that comes back
#
# The review of 2026-11-28. A pair that left the grant and came back before its removal was sent
# lost its value for good: the market state had dropped it, and the manager saw nothing to send.


class HeldPacer(ChangePacer):
    """A pacer a test can stop, so that a change waits for its turn as long as the test says."""

    hold = False

    async def acquire(self, n: int, *, share: Share | None = None) -> None:
        while self.hold:
            await self._sleep(0.1)
        await super().acquire(n, share=share)


async def test_a_view_changed_and_changed_back_loses_no_value(
    market: SyntheticMarket, rig: MarketRig
) -> None:
    """The reviewer's case: 600 pairs on a closed market, where no value comes by itself."""
    await rig.clock.advance(24 * 3600)  # Saturday
    await rig.up()
    options = option_quotes(market, 300)
    view = [*options, *(Sub(sub.symbol, EventType.SUMMARY) for sub in options)]
    rig.demand.set(view)
    await rig.clock.advance(10)
    assert all(rig.state.latest(sub.event, sub.symbol) is not None for sub in view)

    rig.demand.set([SPY])  # the view changes
    await rig.clock.advance(0.9)
    rig.demand.set(view)  # and changes back, while removals still wait for their turn
    await rig.clock.advance(120)
    missing = [sub for sub in view if rig.state.latest(sub.event, sub.symbol) is None]
    assert len(missing) == 0
    status = rig.feed.status()
    assert (status.pending, status.sent) == (0, 600)
    assert rig.state.status().aside == 0


async def test_a_value_is_kept_while_the_connection_holds_its_pair(
    market: SyntheticMarket, vclock: VirtualClock
) -> None:
    pacer = HeldPacer(clock=vclock.monotonic, sleep=vclock.sleep)
    rig = MarketRig(market, vclock, pacer=pacer)
    try:
        await rig.up()
        await rig.want(SPY, AAPL)
        flushes = rig.collect(rig.state.changes("test"))
        messages = len(rig.sent("FEED_SUBSCRIPTION"))

        pacer.hold = True  # the removal waits for its turn
        rig.demand.set([SPY])
        await rig.clock.advance(PERIOD + 0.06)
        assert rig.state.latest(QUOTE, "AAPL") is None and math.isnan(bid(rig, "AAPL"))
        assert flushes[-1].changed == {QUOTE: frozenset({"AAPL"})}
        assert AAPL in rig.feed.held() and rig.state.status().aside == 1
        # The connection still delivers the pair. Its events are kept, and not served.
        await rig.publish(quotes(rig, AAPL=(199.0, 199.1)))
        assert rig.state.latest(QUOTE, "AAPL") is None

        # Wanted again when the removal's turn comes: the manager sees that the demand
        # changed during the wait, computes the grant, and has nothing to send.
        rig.demand.set([SPY, AAPL])
        pacer.hold = False
        await rig.clock.advance(0.2)
        assert bid(rig, "AAPL") == 199.0  # the newest
        latest = rig.state.latest(QUOTE, "AAPL")
        assert latest is not None and rig.state.is_live(latest.received_at)
        await rig.clock.advance(PERIOD)
        assert flushes[-1].changed == {QUOTE: frozenset({"AAPL"})}  # the taker is told
        await rig.clock.advance(5)
        assert len(rig.sent("FEED_SUBSCRIPTION")) == messages  # nothing was sent for it
        assert rig.state.status().aside == 0
    finally:
        await rig.aclose()


async def test_a_changed_demand_is_served_while_a_change_waits_for_its_turn(
    market: SyntheticMarket, vclock: VirtualClock
) -> None:
    """The review of 2026-11-28 (found in part 1): until the pacer let the waiting chunk
    through, the grant was the old one, and the market state served by it."""
    pacer = HeldPacer(clock=vclock.monotonic, sleep=vclock.sleep)
    rig = MarketRig(market, vclock, pacer=pacer)
    try:
        await rig.up()
        await rig.want(SPY, AAPL)
        pacer.hold = True  # no change gets its turn from here on
        rig.demand.set([SPY])
        await rig.clock.advance(PERIOD + 0.06)
        assert rig.state.latest(QUOTE, "AAPL") is None and AAPL not in rig.feed.granted()

        rig.demand.set([SPY, AAPL])  # while the removal still waits
        await rig.clock.advance(0.06)  # the gathering time
        assert AAPL in rig.feed.granted()
        assert rig.state.latest(QUOTE, "AAPL") is not None
        assert math.isfinite(bid(rig, "AAPL"))
        assert rig.feed.status().pending == 0  # the pair was never removed: nothing to send
    finally:
        await rig.aclose()


async def test_a_pair_that_left_the_grant_is_not_served_before_the_flush(rig: MarketRig) -> None:
    """A view that subscribes then would get the old value, and an empty row a moment later."""
    await rig.up()
    await rig.want(SPY, AAPL)
    await rig.clock.advance(PERIOD)
    flushes = rig.collect(rig.state.changes("test"))
    rig.demand.set([SPY])
    await rig.clock.advance(0.06)  # the grant is computed, and no flush has come yet
    assert flushes == []
    assert rig.state.latest(QUOTE, "AAPL") is None and math.isnan(bid(rig, "AAPL"))
    assert rig.state.received(QUOTE, ["AAPL", "SPY"])[0] is None
    assert rig.state.latest(QUOTE, "SPY") is not None
    await rig.clock.advance(PERIOD)
    assert flushes[-1].changed == {QUOTE: frozenset({"AAPL"})}


async def test_a_pair_asked_for_again_shows_the_new_value_not_the_kept_one(
    rig: MarketRig,
) -> None:
    """Its removal went out, so the value it had is not the connection's any more."""
    await rig.up()
    await rig.want(SPY, AAPL)
    old = rig.state.latest(QUOTE, "AAPL")
    await rig.want(SPY)
    rig.dxlink.fixed_quotes["AAPL"] = (1.0, 2.0)
    rig.demand.set([SPY, AAPL])
    await rig.clock.advance(0.06)
    new = rig.state.latest(QUOTE, "AAPL")
    assert old is not None and new is not None and isinstance(new.record, Quote)
    assert (new.record.bid, new.record.ask) == (1.0, 2.0) and new.received_at > old.received_at


async def test_a_first_value_that_comes_while_its_pair_is_not_granted_is_kept(
    market: SyntheticMarket, vclock: VirtualClock
) -> None:
    """A view that scrolls away before the first value came, and back before the removal went."""
    pacer = HeldPacer(clock=vclock.monotonic, sleep=vclock.sleep)
    rig = MarketRig(market, vclock, pacer=pacer)
    try:
        await rig.up()
        await rig.want(SPY, AAPL)
        pacer.hold = True
        rig.demand.set([SPY])
        await rig.clock.advance(0.06)
        rig.state._aside[QUOTE].clear()  # as if its first value had not come yet
        await rig.publish(quotes(rig, AAPL=(199.0, 199.1)))
        rig.demand.set([SPY, AAPL])
        pacer.hold = False
        await rig.clock.advance(0.2)
        assert bid(rig, "AAPL") == 199.0
    finally:
        await rig.aclose()


# ---------------------------------------------------------------------- losses


async def test_after_a_drop_the_values_stay_and_are_confirmed_again(rig: MarketRig) -> None:
    """On a closed market: nothing moves, and the refill sends every value as it was. Each is
    live again only when the new session has sent it, and each counts as changed then."""
    await rig.clock.advance(24 * 3600)  # Saturday
    await rig.up()
    await rig.want(SPY, AAPL)
    await rig.clock.advance(1)
    before = {s: rig.state.latest(QUOTE, s) for s in ("SPY", "AAPL")}
    assert all(v is not None and rig.state.is_live(v.received_at) for v in before.values())
    flushes = rig.collect(rig.state.changes("test"))

    rig.dxlink.refuse_connects = 4
    rig.dxlink.drop()
    await rig.clock.advance(0.1)
    assert rig.state.live_since is None
    for symbol, value in before.items():
        assert rig.state.latest(QUOTE, symbol) == value  # still there
        assert value is not None and not rig.state.is_live(value.received_at)
    await rig.clock.advance(1)
    assert flushes == []  # a lost session changes no value
    await rig.clock.advance(30)
    assert rig.feed.status().stream.phase == "connected"
    for symbol, value in before.items():
        after = rig.state.latest(QUOTE, symbol)
        assert after is not None and value is not None
        assert after.record == value.record and after.received_at > value.received_at
        assert rig.state.is_live(after.received_at)
    assert flushes[0].changed == {QUOTE: frozenset({"SPY", "AAPL"})}
    assert len(flushes) == 1


async def test_lost_batches_leave_no_value_confirmed(rig: MarketRig) -> None:
    """Which pairs they held is not known, so every value waits for its next event."""
    await rig.up()
    await rig.want(SPY, AAPL)
    await rig.clock.advance(1)
    aapl = rig.state.latest(QUOTE, "AAPL")
    assert aapl is not None and rig.state.is_live(aapl.received_at)
    rig.state._take(Lost(rig.clock.wall(), 3))
    assert rig.state.status().lost == 3 and not rig.state.is_live(aapl.received_at)
    assert rig.state.latest(QUOTE, "AAPL") == aapl
    await rig.publish(quotes(rig, SPY=(1.0, 2.0)))
    spy = rig.state.latest(QUOTE, "SPY")
    assert spy is not None and rig.state.is_live(spy.received_at)
    assert not rig.state.is_live(aapl.received_at) and not rig.state.is_live(None)


async def test_after_a_loss_the_time_of_the_loss_decides(rig: MarketRig) -> None:
    """The review of 2026-11-28: the time at which the loss was read decided, so the batches
    that waited in the queue behind it counted as not live, though they came after it."""
    await rig.up()
    await rig.want(SPY, AAPL)
    await rig.clock.advance(1)
    lost_at = rig.clock.wall()
    await rig.clock.advance(1)
    await rig.publish(quotes(rig, SPY=(1.0, 2.0)))  # received after the loss
    await rig.clock.advance(3)
    rig.state._take(Lost(lost_at, 3))  # and the loss is read only now
    spy, aapl = rig.state.latest(QUOTE, "SPY"), rig.state.latest(QUOTE, "AAPL")
    assert spy is not None and aapl is not None
    assert rig.state.live_since == lost_at
    assert rig.state.is_live(spy.received_at) and not rig.state.is_live(aapl.received_at)


async def test_a_loss_older_than_the_session_does_not_move_its_start_back(
    rig: MarketRig,
) -> None:
    await rig.up()
    since = rig.state.live_since
    assert since is not None
    rig.state._take(Lost(since - timedelta(seconds=5), 1))
    assert rig.state.live_since == since


async def test_an_item_that_fails_does_not_end_the_reader(
    rig: MarketRig, caplog: pytest.LogCaptureFixture
) -> None:
    await rig.up()
    await rig.want(SPY)
    await rig.clock.advance(1)
    held = rig.state.latest(QUOTE, "SPY")
    assert held is not None
    broken = EventBatch(0, QUOTE, rig.clock.wall(), (["SPY", "AAPL"], [1.0]))
    with caplog.at_level(logging.ERROR):
        await rig.publish(broken, broken)
    status = rig.state.status()
    assert status.failures == 2 and caplog.text.count("market state: an item") == 1
    assert not rig.state.is_live(held.received_at)  # what the batch held is not known
    await rig.publish(quotes(rig, SPY=(7.0, 8.0)))
    assert bid(rig, "SPY") == 7.0


async def test_a_flush_that_fails_does_not_end_the_flushes(
    rig: MarketRig, monkeypatch: pytest.MonkeyPatch
) -> None:
    await rig.up()
    await rig.want(SPY)
    flushes = rig.collect(rig.state.changes("test"))
    monkeypatch.setattr(rig.state, "_tidy", lambda: 1 / 0)
    await rig.publish(quotes(rig, SPY=(1.0, 2.0)))
    await rig.clock.advance(PERIOD)
    assert flushes == [] and rig.state.failures == 1
    monkeypatch.undo()
    await rig.clock.advance(PERIOD)
    assert [f.symbols for f in flushes] == [{"SPY"}]


async def test_the_end_of_the_feed_ends_the_takers(rig: MarketRig) -> None:
    await rig.up()
    await rig.want(SPY)
    flushes: list[Flush] = rig.collect(rig.state.changes("test"))
    await rig.feed.aclose()
    await rig.clock.settle()
    assert rig.state.live_since is None and flushes == []
    assert all(task.done() for task in rig._takers)


async def test_a_full_queue_does_not_hold_the_event_loop(rig: MarketRig) -> None:
    """The reader's queue gives its items without a pause; the market state makes one."""
    await rig.up()
    await rig.want(SPY)
    for n in range(10 * YIELD_EVERY):
        rig.feed._on_item(quotes(rig, SPY=(float(n), n + 1.0)))
    others = 0
    while bid(rig, "SPY") != 10 * YIELD_EVERY - 1:
        await asyncio.sleep(0)
        others += 1
        assert others < 100
    assert others >= 10


async def test_the_status_counts_what_is_held(rig: MarketRig) -> None:
    await rig.up()
    await rig.want(SPY, AAPL, Sub("SPY", TRADE))
    status = rig.state.status()
    assert status.values[QUOTE] == 2 and status.values[TRADE] == 1
    assert (status.lost, status.failures) == (0, 0) and status.live_since is not None
    assert status.last_batch_at == rig.batches()[-1].received_at
    assert repr(rig.state) == "MarketState(3 values)"


async def test_a_state_that_is_closed_stays_closed(rig: MarketRig) -> None:
    state = MarketState(rig.feed, now=rig.broker.data_time, period=1.0, sleep=rig.clock.sleep)
    await state.aclose()
    state.start()
    assert state._tasks == []


# ---------------------------------------------------------------------- a pair that the feed holds
#
# WP-1.4D, part 1 (decided 2026-12-02): a consumer that asked for the hold lets a pair go, and
# the feed keeps it subscribed for 15 s. The value is the one kept aside above (WP-1.3R): the
# pair is not granted, so it is not served, and the connection goes on delivering it.


async def test_a_pair_asked_again_within_the_hold_has_its_value_at_once(rig: MarketRig) -> None:
    await rig.up()
    view = rig.feed.consumer("view", Priority.VIEWS, hold=True)
    view.set([SPY, AAPL])
    await rig.settled()
    flushes = rig.collect(rig.state.changes("test"))
    messages = len(rig.sent("FEED_SUBSCRIPTION"))

    view.set([SPY])
    await rig.clock.advance(PERIOD + 0.06)
    # Let go: not served, and the taker is told. The feed holds it, and the value is aside.
    assert rig.state.latest(QUOTE, "AAPL") is None and math.isnan(bid(rig, "AAPL"))
    assert flushes[-1].changed == {QUOTE: frozenset({"AAPL"})}
    assert rig.feed.status().released.pairs == 1 and rig.state.status().aside == 1
    await rig.clock.advance(8)
    await rig.publish(quotes(rig, AAPL=(199.0, 199.1)))  # the connection still delivers it
    assert rig.state.latest(QUOTE, "AAPL") is None
    await rig.clock.advance(2)

    view.set([SPY, AAPL])  # 10 s after it was let go
    await rig.clock.advance(0.06)  # the gathering time: no message, no wait for the broker
    assert bid(rig, "AAPL") == 199.0  # the newest, not the one it had when it was let go
    latest = rig.state.latest(QUOTE, "AAPL")
    assert latest is not None and rig.state.is_live(latest.received_at)
    await rig.clock.advance(PERIOD)
    assert flushes[-1].changed == {QUOTE: frozenset({"AAPL"})}  # the taker is told
    await rig.clock.advance(20)
    assert len(rig.sent("FEED_SUBSCRIPTION")) == messages  # nothing was ever sent for it
    assert rig.state.status().aside == 0 and rig.feed.status().released.taken_again == 1


async def test_after_the_hold_the_value_is_gone_and_a_new_one_comes(rig: MarketRig) -> None:
    await rig.up()
    view = rig.feed.consumer("view", Priority.VIEWS, hold=True)
    view.set([SPY, AAPL])
    await rig.settled()
    old = rig.state.latest(QUOTE, "AAPL")
    view.set([SPY])
    await rig.clock.advance(14)
    assert rig.state.status().aside == 1
    await rig.clock.advance(1 + 2 * PERIOD)  # the hold is over, the removal went out
    assert rig.feed.status().released.pairs == 0 and rig.state.status().aside == 0
    # An event that was still on its way is not kept.
    await rig.publish(quotes(rig, AAPL=(199.0, 199.1)))
    assert rig.state.status().aside == 0

    rig.dxlink.fixed_quotes["AAPL"] = (1.0, 2.0)
    view.set([SPY, AAPL])
    await rig.settled()
    new = rig.state.latest(QUOTE, "AAPL")
    assert old is not None and new is not None and isinstance(new.record, Quote)
    assert (new.record.bid, new.record.ask) == (1.0, 2.0) and new.received_at > old.received_at
