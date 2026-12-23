"""One read of the market metrics a day serves the dividends and the chain (REF-02, REF-03). The
rules of the read itself are tested through ``Dividends`` in ``test_dividends.py``."""

import asyncio
from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime, time, timedelta
from typing import cast
from zoneinfo import ZoneInfo

import pytest

from s3t.broker.interface import Broker, BrokerUnavailable, EarningsFacts, MarketMetrics
from s3t.refdata.dividends import Dividends
from s3t.refdata.metrics import Metrics, next_report

from .test_dividends import SPY, Stub

pytestmark = pytest.mark.anyio


async def test_one_read_serves_the_dividends_and_the_earnings() -> None:
    earnings = EarningsFacts(date(2027, 1, 28), "after_close", False)

    class WithEarnings(Stub):
        async def market_metrics(self, symbols):  # type: ignore[override]
            found = await super().market_metrics(symbols)
            return [MarketMetrics(m.symbol, m.dividend, earnings) for m in found]

    stub = WithEarnings({"SPY": SPY})
    metrics = Metrics(cast(Broker, stub))
    dividends = Dividends(metrics)
    assert (await dividends.of("SPY")).last == SPY
    found = await metrics.of("SPY")
    assert found is not None and found.earnings == earnings
    assert await metrics.of("/ES") is None
    assert stub.calls == [["SPY"], ["/ES"]]
    assert repr(metrics) == "Metrics(2 held)"


# ---------------------------------------------- WP-1.4: the broker renews its IV figures
# The review of 2026-11-28: the metrics were read once a New York day, while the broker's IV of
# an expiration moves through the day. ``latest`` follows the stamp of the IV figures.

MIN = timedelta(minutes=1)
SEC = timedelta(seconds=1)
NY = ZoneInfo("America/New_York")


class Stamped(Stub):
    """A broker whose IV figures carry their time. The test renews them."""

    def __init__(self, stamp: datetime | None) -> None:
        super().__init__({"SPY": SPY})
        self.stamp, self.index = stamp, 0.2

    async def market_metrics(self, symbols: Sequence[str]) -> list[MarketMetrics]:
        found = await super().market_metrics(symbols)
        return [
            MarketMetrics(m.symbol, m.dividend, None, (), self.index, self.stamp) for m in found
        ]

    def renew(self) -> None:
        self.stamp, self.index = self.now - 2 * MIN, round(self.index + 0.01, 4)


def stamped(
    minutes_before: float | None = 5.0, market_open: Callable[[datetime], bool] | None = None
) -> tuple[Stamped, Metrics]:
    """A broker at 10:00 New York whose figures are of some minutes before. Without
    ``market_open`` the market counts as closed."""
    stub = Stamped(None)
    if minutes_before is not None:
        stub.stamp = stub.now - minutes_before * MIN
    return stub, Metrics(cast(Broker, stub), market_open=market_open)


async def waits(stub: Stamped, metrics: Metrics, count: int) -> list[int]:
    """The minutes from each read of the same figures to the next, minute by minute."""
    first = await metrics.latest("SPY")
    found = []
    for _ in range(count):
        waited = timedelta(0)
        while metrics.current("SPY", first):
            stub.now += MIN
            waited += MIN
        assert await metrics.latest("SPY") is first  # the same figures: the same record
        found.append(waited // MIN)
    return found


async def test_the_latest_record_is_read_again_when_the_broker_renews_it() -> None:
    stub, metrics = stamped(5)  # figures of 09:55: the next are due at 10:27, 30 + 2 minutes on
    first = await metrics.latest("SPY")
    assert first is not None and first.iv_index == 0.2
    assert await metrics.of("SPY") is first and len(stub.calls) == 1  # one read serves both
    stub.now += 26 * MIN  # 10:26
    assert metrics.current("SPY", first) and await metrics.latest("SPY") is first
    assert len(stub.calls) == 1
    stub.now += 90 * timedelta(seconds=1)  # 10:27:30
    stub.renew()
    assert not metrics.current("SPY", first)
    second = await metrics.latest("SPY")
    assert second is not None and second.iv_index == 0.21 and len(stub.calls) == 2
    assert metrics.current("SPY", second) and not metrics.current("SPY", first)
    # The day's record stays the first: the dividends and the surface keep one view of the day.
    assert await metrics.of("SPY") is first and len(stub.calls) == 2
    status = metrics.status()
    assert (status.reads_again, status.renewed, status.failed) == (1, 1, 0)


async def test_figures_that_are_not_renewed_are_asked_for_less_and_less_often() -> None:
    """After the close and at a weekend the broker's stamp stays. The same stamp again doubles
    the wait, from 5 minutes up to the period of 30, and no wait goes past the next slot. The
    slots of a stamp of 09:55 are due at 10:27, 10:57, 11:27: 30 minutes apart, 2 past each."""
    stub, metrics = stamped(5)
    # 27: the first read is at 10:00, the next at the slot of 10:27.
    # 5, 10: the doubling, to 10:32 and 10:42.
    # 15: the wait would be 20, to 11:02. The slot of 10:57 comes first. Until 2026-12-01: 20.
    # 30, 30: the wait is the period, and the reads are on the slots: 11:27, 11:57.
    assert await waits(stub, metrics, 6) == [27, 5, 10, 15, 30, 30]
    assert stub.now == datetime(2026, 11, 27, 11, 57, tzinfo=NY)
    assert len(stub.calls) == 7 and metrics.status().renewed == 0


async def test_the_short_waits_start_again_after_a_slot_while_the_market_is_open() -> None:
    """One read at the slot plus 2 minutes can miss a document that is served up to 4 minutes
    after its stamp, and the next slot is 30 minutes away. So the read of a slot that brought
    the same figures is followed by reads 5 and 15 minutes later."""
    stub, metrics = stamped(5, market_open=lambda at: True)
    # 27: to the slot of 10:27. Its read starts the short waits: 5 and 10, to 10:32 and 10:42.
    # 15: the wait would be 20; the slot of 10:57 comes first. There it starts again.
    assert await waits(stub, metrics, 7) == [27, 5, 10, 15, 5, 10, 15]
    assert stub.now == datetime(2026, 11, 27, 11, 27, tzinfo=NY)


async def test_the_short_waits_do_not_start_again_while_the_market_is_closed() -> None:
    """A market that closes at 11:00. The slot of 10:57 is the last one whose read starts the
    short waits; from 11:27 on there is one read a period, on the slot."""
    closes = datetime(2026, 11, 27, 11, 0, tzinfo=NY)
    stub, metrics = stamped(5, market_open=lambda at: at < closes)
    # 27, 5, 10, 15: as with the market open, to the slot of 10:57.
    # 5, 10, 15: from 10:57 to 11:02, 11:12 and the slot of 11:27, where the wait would be 20.
    # 30, 30: the reads of 11:27 and 11:57 start nothing again. The wait is the period.
    assert await waits(stub, metrics, 9) == [27, 5, 10, 15, 5, 10, 15, 30, 30]
    assert stub.now == datetime(2026, 11, 27, 12, 27, tzinfo=NY)


async def test_old_figures_are_not_asked_for_again_at_once() -> None:
    """A first read at night finds figures of the afternoon before: the next read is 5 minutes
    later, not in the same moment."""
    stub, metrics = stamped(18 * 60)
    first = await metrics.latest("SPY")
    assert metrics.current("SPY", first)
    stub.now += 4 * MIN
    assert metrics.current("SPY", first)
    stub.now += 2 * MIN
    assert not metrics.current("SPY", first)


async def test_figures_without_a_time_are_read_every_period() -> None:
    stub, metrics = stamped(None)
    first = await metrics.latest("SPY")
    stub.now += 29 * MIN
    assert metrics.current("SPY", first)
    stub.now += 2 * MIN
    assert not metrics.current("SPY", first)
    stub.index = 0.25
    second = await metrics.latest("SPY")
    assert second is not None and second.iv_index == 0.25 and second is not first


async def test_figures_without_a_time_have_no_slot() -> None:
    """Every period from the read, also with the market open: there is no stamp to count the
    slots from, and nothing says that a renewal is late."""
    stub, metrics = stamped(None, market_open=lambda at: True)
    assert await waits(stub, metrics, 3) == [30, 30, 30]  # 10:30, 11:00, 11:30
    assert len(stub.calls) == 4


async def test_a_renewal_that_fails_keeps_the_record_held() -> None:
    stub, metrics = stamped(5)
    first = await metrics.latest("SPY")
    stub.now += 28 * MIN
    stub.fail = True
    assert await metrics.latest("SPY") is first and len(stub.calls) == 2
    assert metrics.current("SPY", first) and metrics.status().failed == 1
    stub.fail = False
    stub.now += 6 * MIN  # tried again 5 minutes later
    stub.renew()
    assert not metrics.current("SPY", first)
    second = await metrics.latest("SPY")
    assert second is not None and second.iv_index == 0.21


async def test_a_new_day_starts_the_latest_record_anew() -> None:
    stub, metrics = stamped(5)
    first = await metrics.latest("SPY")
    stub.now += timedelta(days=1)
    assert not metrics.current("SPY", first)
    again = await metrics.latest("SPY")
    assert again is not first and await metrics.of("SPY") is again and len(stub.calls) == 2


async def test_a_symbol_without_metrics_is_asked_again_by_the_period() -> None:
    stub, metrics = stamped(5)
    assert await metrics.latest("/ES") is None and metrics.current("/ES", None)
    stub.now += 31 * MIN
    assert not metrics.current("/ES", None)
    assert not metrics.current("QQQ", None)  # never read


# ------------------------------------------- the records of many (2026-12-19, WP-1.8, part 2)
# A watchlist shows a figure of the metrics for each of its rows: 50 symbols a request, and one
# store for the list and the chain.


async def test_the_metrics_of_many_are_read_fifty_a_request() -> None:
    names = [f"S{n:03d}" for n in range(120)]
    stub = Stub(dict.fromkeys(names[:110], SPY))
    metrics = Metrics(cast(Broker, stub))
    found, failed = await metrics.many([*names, names[0]])
    assert not failed and sorted(len(call) for call in stub.calls) == [20, 50, 50]
    assert sorted(symbol for call in stub.calls for symbol in call) == names  # each once
    assert list(found) == names  # in the order they were asked
    first = found["S000"]
    assert first is not None and first.symbol == "S000" and found["S119"] is None
    # What is held and not due costs no request, and is the same record.
    again, failed = await metrics.many(names[:60])
    assert not failed and len(stub.calls) == 3 and again["S000"] is first
    # One store: the chain of such a symbol has its record without a read of its own, the
    # day's record and the latest one, and the record of a symbol that the broker has none of.
    assert await metrics.latest("S000") is first and await metrics.of("S000") is first
    assert metrics.current("S000", first)
    assert await metrics.latest("S119") is None and len(stub.calls) == 3
    assert metrics.status().held == 120
    assert await metrics.many([]) == ({}, False)


async def test_the_metrics_of_many_are_read_again_as_each_falls_due() -> None:
    stub, metrics = stamped(5)
    stub.facts.update({"AAPL": SPY, "T": SPY})
    chain = await metrics.latest("SPY")  # a chain has read one of them
    found, _ = await metrics.many(["SPY", "AAPL", "T", "/ES"])
    assert stub.calls == [["SPY"], ["AAPL", "T", "/ES"]] and found["SPY"] is chain
    # Nothing is due: nothing is asked. Then every record is, and the broker has renewed them.
    stub.now += 20 * MIN
    assert (await metrics.many(["SPY", "AAPL", "T", "/ES"]))[0] == found and len(stub.calls) == 2
    stub.now += 12 * MIN
    stub.renew()
    renewed, failed = await metrics.many(["SPY", "AAPL", "T", "/ES"])
    assert not failed and stub.calls[2:] == [["SPY", "AAPL", "T", "/ES"]]
    new = renewed["SPY"]
    assert new is not None and new.iv_index == 0.21 and renewed["/ES"] is None
    # The chain sees that its record is not the latest one, and has the new one without a call.
    assert not metrics.current("SPY", chain)
    assert await metrics.latest("SPY") is new and len(stub.calls) == 3
    assert metrics.status().renewed == 3 and await metrics.of("SPY") is chain  # the day's record
    # The same figures again: the records held, as the same objects.
    stub.now += 31 * MIN
    same, _ = await metrics.many(["SPY", "AAPL"])
    assert len(stub.calls) == 4 and same["SPY"] is new and metrics.current("SPY", new)


async def test_a_read_of_many_that_fails_keeps_what_was_held_and_says_so() -> None:
    stub, metrics = stamped(5)
    stub.facts.update({"AAPL": SPY})
    stub.fail = True
    found, failed = await metrics.many(["SPY", "AAPL"])
    assert failed and found == {} and metrics.status().held == 0
    stub.fail = False
    found, failed = await metrics.many(["SPY", "AAPL"])  # asked again with the next call
    assert not failed and set(found) == {"SPY", "AAPL"} and len(stub.calls) == 2
    stub.now += 32 * MIN
    stub.fail = True
    kept, failed = await metrics.many(["SPY", "AAPL"])
    assert failed and kept["SPY"] is found["SPY"] and kept["AAPL"] is found["AAPL"]
    assert metrics.status().failed == 2 and metrics.current("SPY", found["SPY"])
    calls = len(stub.calls)
    # Not asked again before the recheck time, and still said: no read has succeeded since
    # (decided 2026-12-23, owner; until then this look said False).
    assert (await metrics.many(["SPY", "AAPL"]))[1] is True and len(stub.calls) == calls
    stub.fail = False
    stub.now += 6 * MIN  # tried again after the recheck time
    assert (await metrics.many(["SPY", "AAPL"]))[1] is False and len(stub.calls) == calls + 1


# ------------------------------------- the review of 2026-12-23 (WP-1.8R): one read a symbol
# The metrics of a list were asked once for each reader, all batches at once; a look between a
# failed read and its recheck said that nothing had failed; and a look in the one turn after a
# chain's failed read raised.


async def turns(count: int = 6) -> None:
    """Let every task run that can."""
    for _ in range(count):
        await asyncio.sleep(0)


class Paced(Stamped):
    """A broker that answers one request for each word of the test."""

    def __init__(self) -> None:
        super().__init__(None)
        self.go = asyncio.Semaphore(0)
        self.sent: list[list[str]] = []
        """Every request, noted before its wait; ``calls`` has it when it is answered."""

    async def market_metrics(self, symbols: Sequence[str]) -> list[MarketMetrics]:
        self.sent.append(list(symbols))
        await self.go.acquire()
        return await super().market_metrics(symbols)


async def test_readers_of_many_at_the_same_moment_share_one_read() -> None:
    """Three windows that show one list, and a chain beside them: one request."""
    stub, metrics = stamped(5)
    stub.facts.update({"AAPL": SPY, "T": SPY})
    stub.gate = asyncio.Event()
    names = ["SPY", "AAPL", "T"]
    readers = [asyncio.ensure_future(metrics.many(names)) for _ in range(3)]
    chain = asyncio.ensure_future(metrics.latest("AAPL"))
    day = asyncio.ensure_future(metrics.of("T"))
    await turns()
    assert stub.calls == [names]
    stub.gate.set()
    answers = await asyncio.gather(*readers)
    first = answers[0][0]
    assert all(not failed and list(found) == names for found, failed in answers)
    assert all(found[name] is first[name] for found, _ in answers for name in names)
    assert await chain is first["AAPL"] and await day is first["T"]
    assert stub.calls == [names] and metrics.status().reads_again == 0
    assert metrics.current("SPY", first["SPY"]) and metrics.status().held == 3


async def test_a_list_waits_for_the_read_that_a_chain_has_under_way() -> None:
    stub, metrics = stamped(5)
    stub.facts.update({"AAPL": SPY})
    stub.gate = asyncio.Event()
    chain = asyncio.ensure_future(metrics.latest("SPY"))
    await turns()
    reader = asyncio.ensure_future(metrics.many(["SPY", "AAPL"]))
    await turns()
    assert stub.calls == [["SPY"], ["AAPL"]]
    stub.gate.set()
    found, failed = await reader
    assert not failed and found["SPY"] is await chain and len(stub.calls) == 2


async def test_records_that_are_due_again_are_read_once_for_all_who_show_them() -> None:
    stub, metrics = stamped(5)
    stub.facts.update({"AAPL": SPY, "T": SPY})
    names = ["SPY", "AAPL", "T"]
    held, _ = await metrics.many(names)
    stub.now += 32 * MIN
    stub.renew()
    stub.gate = asyncio.Event()
    readers = [asyncio.ensure_future(metrics.many(names)) for _ in range(3)]
    chain = asyncio.ensure_future(metrics.latest("SPY"))
    await turns()
    assert stub.calls[1:] == [names]
    stub.gate.set()
    answers = await asyncio.gather(*readers)
    new = answers[0][0]["SPY"]
    assert new is not held["SPY"] and new is not None and new.iv_index == 0.21
    assert all(found["SPY"] is new for found, _ in answers) and await chain is new
    status = metrics.status()
    assert (status.reads_again, status.renewed, status.failed) == (3, 3, 0)  # a symbol once
    assert len(stub.calls) == 2 and await metrics.of("SPY") is held["SPY"]  # the day's record


async def test_the_batches_of_one_reader_go_one_at_a_time() -> None:
    names = [f"S{n:03d}" for n in range(120)]
    stub = Paced()
    stub.facts.update(dict.fromkeys(names, SPY))
    metrics = Metrics(cast(Broker, stub))
    reader = asyncio.ensure_future(metrics.many(names))
    sent: list[int] = []
    for _ in range(3):
        await turns()
        sent.append(len(stub.sent))
        stub.go.release()
    found, failed = await reader
    assert sent == [1, 2, 3]  # never two under way
    assert [len(call) for call in stub.sent] == [50, 50, 20]
    assert not failed and list(found) == names


async def test_two_readers_of_a_long_list_ask_each_symbol_once() -> None:
    """The second one finds the first batch under way and asks the next one itself: each has
    one request under way at the most, and no symbol is asked twice."""
    names = [f"S{n:03d}" for n in range(120)]
    stub = Paced()
    stub.facts.update(dict.fromkeys(names, SPY))
    metrics = Metrics(cast(Broker, stub))
    readers = [asyncio.ensure_future(metrics.many(names)) for _ in range(2)]
    await turns()
    assert len(stub.sent) == 2  # one of each reader
    for _ in range(3):
        stub.go.release()
        await turns()
    answers = await asyncio.gather(*readers)
    assert sorted(symbol for call in stub.sent for symbol in call) == names
    assert all(not failed and list(found) == names for found, failed in answers)


@pytest.mark.parametrize("turn", range(12))
async def test_a_chains_read_that_failed_is_no_raise_for_a_list(turn: int) -> None:
    """A look of a list in any loop turn around a chain's failed first read says ``failed``.
    In one of them the read was over and not dropped yet, and the look raised."""
    stub, metrics = stamped(5)
    stub.fail = True
    chain = asyncio.ensure_future(metrics.latest("SPY"))
    for _ in range(turn):
        await asyncio.sleep(0)
    assert await metrics.many(["SPY"]) == ({}, True)
    with pytest.raises(BrokerUnavailable):
        await chain


async def test_a_list_says_that_the_metrics_cannot_be_read_until_a_read_succeeds() -> None:
    """16 looks a minute apart while the broker is away (decided 2026-12-23, owner): said at
    every look, asked once in the recheck time."""
    stub, metrics = stamped(5)
    stub.facts.update({"AAPL": SPY})
    names = ["SPY", "AAPL"]
    held, _ = await metrics.many(names)
    stub.now += 32 * MIN
    stub.fail = True
    said: list[bool] = []
    asked: list[int] = []
    for minute in range(16):
        calls = len(stub.calls)
        found, failed = await metrics.many(names)
        said.append(failed)
        asked += [minute] * (len(stub.calls) - calls)
        assert found["SPY"] is held["SPY"] and found["AAPL"] is held["AAPL"]
        stub.now += MIN
    assert said == [True] * 16 and asked == [0, 5, 10, 15]
    assert (await metrics.many(["SPY"]))[1] is True  # of each of its symbols
    stub.fail = False
    stub.now += 4 * MIN  # the recheck time after the last try
    found, failed = await metrics.many(names)
    assert not failed and len(stub.calls) == 6
    assert (await metrics.many(names))[1] is False


async def test_a_failure_is_of_its_symbols_and_ends_with_any_read_of_them() -> None:
    """One store: a list that does not hold the symbol says nothing, and a chain's read that
    succeeds ends it for the list."""
    stub, metrics = stamped(5)
    stub.facts.update({"AAPL": SPY})
    assert (await metrics.many(["AAPL"]))[1] is False
    stub.fail = True
    assert await metrics.many(["SPY"]) == ({}, True)
    assert await metrics.many(["SPY"]) == ({}, True) and len(stub.calls) == 3  # asked again
    assert (await metrics.many(["AAPL"]))[1] is False
    stub.fail = False
    chain = await metrics.latest("SPY")
    found, failed = await metrics.many(["SPY", "AAPL"])
    assert not failed and found["SPY"] is chain and len(stub.calls) == 4
    # And the other way: a chain's renewal that fails is said by the list.
    stub.now += 32 * MIN
    stub.fail = True
    assert await metrics.latest("SPY") is chain
    found, failed = await metrics.many(["SPY"])
    assert failed and found["SPY"] is chain and len(stub.calls) == 5


def test_the_next_report_is_the_date_that_lies_ahead() -> None:
    """One rule for the head of a chain and for the row of a watchlist (REF-03)."""
    report = EarningsFacts(date(2026, 12, 3), "after_close", True)
    record = MarketMetrics("AAPL", None, report)
    assert next_report(record, ny("2026-12-03 23:30")) is report  # the day itself counts
    assert next_report(record, ny("2026-12-04 00:30")) is None  # the report before
    assert next_report(MarketMetrics("SPY"), ny("2026-12-01 10:00")) is None
    assert next_report(None, ny("2026-12-01 10:00")) is None


# ------------------------------------------- the slots (2026-12-01): a night, and a morning
# Clock times and stamps only. The IV index is invented: it counts the renewals.


def ny(text: str) -> datetime:
    """A New York time, as UTC."""
    return datetime.fromisoformat(text).replace(tzinfo=NY).astimezone(UTC)


def session(at: datetime) -> bool:
    """The regular session of a weekday without a holiday: 09:30 to 16:00 New York."""
    local = at.astimezone(NY)
    return local.weekday() < 5 and time(9, 30) <= local.time() < time(16)


class Renewing(Stamped):
    """A broker that renews its figures at given stamps, and serves each one some time after
    its stamp. The first stamp is the one it has from the start."""

    def __init__(self, stamps: Sequence[datetime], delay: timedelta, now: datetime) -> None:
        super().__init__(stamps[0])
        self.stamps, self.delay, self.now = stamps, delay, now

    async def market_metrics(self, symbols: Sequence[str]) -> list[MarketMetrics]:
        served = [stamp for stamp in self.stamps[1:] if stamp + self.delay <= self.now]
        self.stamp = (served or self.stamps[:1])[-1]
        self.index = round(0.2 + 0.01 * len(served), 4)
        return await super().market_metrics(symbols)


async def follow(stub: Stamped, until: datetime) -> list[tuple[datetime, datetime | None]]:
    """Keeps the latest record as the chain service does, second by second: it asks when the
    one held is not current. Gives each read after the first: its time, and the stamp it
    brought."""
    metrics = Metrics(cast(Broker, stub), market_open=session)
    held = await metrics.latest("SPY")
    reads: list[tuple[datetime, datetime | None]] = []
    while stub.now < until:
        stub.now += SEC
        if not metrics.current("SPY", held):
            held = await metrics.latest("SPY")
            reads.append((stub.now, None if held is None else held.iv_updated_at))
    return reads


async def test_after_a_night_the_first_slot_of_the_day_is_asked_for_at_its_time() -> None:
    """A backend that ran since the evening, with the figures of the last slot of the day
    before. Until 2026-12-01 its reads of the night were 30 minutes apart from wherever the
    doubling had ended: here at 09:40 and 10:10, which found the figures of 09:56 at 10:10 (the
    module of before, run once on this clock). Now the reads are on the slots, so the one of
    09:58 finds them: the slack after their stamp, where the document is served within it."""
    last, renewal = ny("2026-11-30 15:56:00"), ny("2026-12-01 09:56:00")
    stub = Renewing([last, renewal], 90 * SEC, ny("2026-11-30 20:07:00"))
    reads = await follow(stub, ny("2026-12-01 10:00:00"))
    # The evening: 5, 10 and 20 minutes from the first read, cut at the slot of 20:28.
    assert [at for at, _ in reads[:5]] == [
        ny("2026-11-30 20:12:00"),
        ny("2026-11-30 20:17:00"),
        ny("2026-11-30 20:27:00"),
        ny("2026-11-30 20:28:00"),
        ny("2026-11-30 20:58:00"),
    ]
    # The night: one read a period, 2 minutes past the slot. The market is closed, so no read
    # of a slot starts the short waits. (The new day at 00:00 starts them once: not counted.)
    night = [at for at, _ in reads if ny("2026-12-01 01:00:00") < at < ny("2026-12-01 09:30:00")]
    assert len(night) == 17  # 01:28, 01:58, ... 09:28
    assert all(at - last - 2 * MIN == (at - last) // (30 * MIN) * (30 * MIN) for at in night)
    # The morning: the first slot in the session is 09:56, and its read brings the new figures.
    assert reads[-1] == (ny("2026-12-01 09:58:00"), renewal)
    assert [stamp for _, stamp in reads[:-1]] == [last] * (len(reads) - 1)


@pytest.mark.parametrize(
    ("before", "renewal", "delay", "found"),
    [
        # Served 229 s after its stamp, at 10:00:10. The slot is counted from Friday's stamp:
        # 09:56:25, read at 09:58:25, too soon. The read 5 minutes later finds it, 7:04 after
        # the stamp. The next slot's read would be at 10:28:25.
        pytest.param(
            "2026-11-27 12:56:25", "2026-11-30 09:56:21", 229, "2026-11-30 10:03:25", id="late"
        ),
        # Served 91 s after its stamp, within the slack. But the stamp came 37 s after the slot
        # counted from Friday's, so the read at 09:49:56 is 8 s too soon. Found 6:23 after it.
        pytest.param(
            "2026-11-27 12:47:56", "2026-11-30 09:48:33", 91, "2026-11-30 09:54:56", id="moved"
        ),
    ],
)
async def test_the_first_renewal_of_2026_11_30_is_found_at_the_second_read_after_its_slot(
    before: str, renewal: str, delay: int, found: str
) -> None:
    """The stamps of the two symbols seen live on 2026-11-30 (note B, addendum of that day),
    with the longest serving time seen for each. The slot's read brings Friday's figures both
    times, the market is open, and the read 5 minutes later brings the new ones: about 7
    minutes after their stamp, where the next slot's read would be 32 minutes after it. The
    stub's symbol is a name only."""
    stub = Renewing([ny(before), ny(renewal)], delay * SEC, ny("2026-11-30 08:00:00"))
    reads = await follow(stub, ny(found) + 10 * MIN)
    slot = ny(before) + (ny(renewal) - ny(before) + 15 * MIN) // (30 * MIN) * (30 * MIN)
    in_session = [read for read in reads if session(read[0])]
    assert in_session == [(slot + 2 * MIN, ny(before)), (ny(found), ny(renewal))]
    assert ny(found) == slot + 7 * MIN
    assert 6 * MIN < ny(found) - ny(renewal) < 8 * MIN
