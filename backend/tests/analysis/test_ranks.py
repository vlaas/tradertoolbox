"""The broker's IV rank kept by day (VOL-09; WP-1.8H): a stub broker on a clock of the test, the
real store of the metrics and a real state file."""

import asyncio
import logging
from collections.abc import AsyncIterator, Sequence
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any, cast
from zoneinfo import ZoneInfo

import pytest

from s3t.analysis.ranks import RankRecord, holes
from s3t.broker.fake.clock import VirtualClock
from s3t.broker.interface import Broker, BrokerUnavailable, MarketMetrics
from s3t.config import RankConfig
from s3t.refdata.calendar import load_calendar
from s3t.refdata.metrics import Metrics
from s3t.store.migrate import StoreError
from s3t.store.ranks import RankRow, ReadRow, list_ranks, list_reads
from s3t.store.state import StateStore
from s3t.store.watchlists import Entry, add_list

pytestmark = pytest.mark.anyio

NY = ZoneInfo("America/New_York")
MADE = datetime(2026, 12, 1, 15, 0, tzinfo=UTC)
"""When the lists of a test were made."""


def ny(text: str) -> datetime:
    """An instant from a New York time: ``2026-12-24 19:00``."""
    return datetime.strptime(text, "%Y-%m-%d %H:%M").replace(tzinfo=NY)


class Ranked:
    """The two calls of a broker that the metrics use, on a clock that the test moves."""

    def __init__(self, now: datetime) -> None:
        self.now = now
        self.records: dict[str, MarketMetrics] = {}
        self.calls: list[list[str]] = []
        self.at: list[datetime] = []
        """When each call came."""
        self.fail = False
        self.failing: set[str] = set()
        """A request that asks for one of these fails."""
        self.gate: asyncio.Event | None = None

    def data_time(self) -> datetime:
        return self.now

    async def sleep(self, seconds: float) -> None:
        """One sleeper at a time: the clock moves by what it sleeps."""
        self.now += timedelta(seconds=max(0.0, seconds))
        await asyncio.sleep(0)

    async def market_metrics(self, symbols: Sequence[str]) -> list[MarketMetrics]:
        self.calls.append(list(symbols))
        self.at.append(self.now)
        if self.gate is not None:
            await self.gate.wait()
        if self.fail or self.failing & set(symbols):
            raise BrokerUnavailable("down")
        return [self.records[s] for s in symbols if s in self.records]

    def rank(
        self, symbol: str, rank: float | None, at: datetime | None, iv_at: datetime | None = None
    ) -> None:
        """What the broker states for a symbol from now on."""
        self.records[symbol] = MarketMetrics(
            symbol,
            iv_index=0.21,
            iv_updated_at=at if iv_at is None else iv_at,
            broker_iv_rank=rank,
            broker_iv_rank_updated_at=at,
        )


@pytest.fixture
async def store(tmp_path: Path) -> AsyncIterator[StateStore]:
    opened = await StateStore.open(tmp_path / "state.sqlite")
    yield opened
    await opened.aclose()


async def listed(
    store: StateStore, *symbols: str, name: str = "Mine", source: str = "live"
) -> None:
    """An own list of these symbols, stocks unless a symbol says otherwise (``/ES``)."""
    entries = [Entry(s, "future" if s.startswith("/") else "equity") for s in symbols]
    list_id = f"{abs(hash((name, source))):012d}"[:12]
    await store.write(lambda conn: add_list(conn, list_id, source, name, entries, MADE))


def keeper(
    stub: Ranked,
    store: StateStore,
    *,
    metrics: Metrics | None = None,
    source: str = "live",
    days: bool = False,
    **more: Any,
) -> RankRecord:
    """The keeper of a backend that starts now: it holds nothing of the metrics yet, unless the
    test gives it a store of them. ``days``: with the calendar, which counts the days missed."""
    return RankRecord(
        RankConfig(**more),
        source=source,
        store=store,
        metrics=metrics or Metrics(cast(Broker, stub)),
        now=stub.data_time,
        sleep=stub.sleep,
        calendar=load_calendar(date(2026, 12, 31)) if days else None,
    )


async def rows(store: StateStore, source: str = "live") -> list[RankRow]:
    return await store.read(lambda conn: list_ranks(conn, source))


async def reads(store: StateStore, source: str = "live") -> list[ReadRow]:
    return await store.read(lambda conn: list_reads(conn, source))


# ---------------------------------------------------------------------- the day of a figure


async def test_a_figure_is_kept_under_the_day_of_its_stamp(store: StateStore) -> None:
    """The first test of the package (the owner, 2026-12-25): a figure is of the day of the
    broker's own stamp, never today's because it was read today. On the evening of Thursday
    2026-12-24 the rank's stamp is of Tuesday 2026-12-22, two sessions old."""
    stub = Ranked(ny("2026-12-24 19:00"))
    stamp = datetime(2026, 12, 22, 20, 50, 12, tzinfo=UTC)  # 15:50 in New York
    stub.rank("SPY", 31.4, stamp)
    await listed(store, "SPY")
    record = keeper(stub, store)
    await record.step()
    kept = await rows(store)
    assert [(row.symbol, row.day, row.rank, row.ranked_at) for row in kept] == [
        ("SPY", date(2026, 12, 22), 31.4, stamp)
    ]
    assert kept[0].read_at == ny("2026-12-24 19:00")  # when it was read is beside it, no more
    assert [(read.day, read.complete) for read in await reads(store)] == [
        (date(2026, 12, 24), True)
    ]

    # The day after, the broker states the same: asked again, and nothing is written.
    stub.now = ny("2026-12-25 17:00")
    await record.step()
    assert len(stub.calls) == 2
    assert await rows(store) == kept
    last = (await reads(store))[-1]
    assert (last.day, last.symbols, last.answered, last.kept) == (date(2026, 12, 25), 1, 1, 0)


async def test_a_rank_of_today_over_iv_figures_of_two_sessions_before_says_both(
    store: StateStore,
) -> None:
    """As it was seen on 2026-12-24 (note B, addendum of 2026-12-25): the rank's stamp was of
    that day, the stamp of the IV figures of 2026-12-22. The row is of the rank's day and
    states the other stamp beside it."""
    stub = Ranked(ny("2026-12-24 19:00"))
    ranked = datetime(2026, 12, 24, 18, 5, tzinfo=UTC)
    figures = datetime(2026, 12, 22, 20, 50, tzinfo=UTC)
    stub.rank("SPY", 12.5, ranked, figures)
    await listed(store, "SPY")
    await keeper(stub, store).step()
    (row,) = await rows(store)
    assert (row.day, row.ranked_at) == (date(2026, 12, 24), ranked)
    assert (row.iv_index, row.iv_at) == (0.21, figures)


async def test_a_later_stamp_of_the_day_takes_the_rows_place(store: StateStore) -> None:
    """A backend that starts in the session keeps the figure of then; the read at 16:45 puts
    the day's last one in its place. One row a symbol and a day."""
    stub = Ranked(ny("2026-12-28 11:00"))
    stub.rank("SPY", 30.0, ny("2026-12-28 10:26"))
    await listed(store, "SPY")
    record = keeper(stub, store)
    await record.step()  # the read that was owed at the start
    stub.now = ny("2026-12-28 16:45")
    stub.rank("SPY", 34.0, ny("2026-12-28 15:56"))
    await record.step()
    assert [(row.day, row.rank, row.ranked_at) for row in await rows(store)] == [
        (date(2026, 12, 28), 34.0, ny("2026-12-28 15:56"))
    ]


async def test_a_record_without_a_rank_or_without_its_stamp_is_no_row(store: StateStore) -> None:
    """Its day cannot be told. A symbol that the broker has no metrics of has none either."""
    stub = Ranked(ny("2026-12-28 17:00"))
    stamp = ny("2026-12-28 15:56")
    stub.rank("SPY", 31.4, stamp)
    stub.rank("NORANK", None, stamp)
    stub.rank("NOSTAMP", 20.0, None)
    stub.rank("NAN", float("nan"), stamp)
    stub.rank("LOW", -3.2, stamp)
    stub.rank("HIGH", 125.6, stamp)
    await listed(store, "SPY", "NORANK", "NOSTAMP", "NAN", "LOW", "HIGH", "UNKNOWN")
    await keeper(stub, store).step()
    assert {row.symbol: row.rank for row in await rows(store)} == {
        "SPY": 31.4,
        "LOW": -3.2,
        "HIGH": 125.6,
    }
    (read,) = await reads(store)
    assert (read.symbols, read.answered, read.kept, read.complete) == (7, 3, 3, True)


# ---------------------------------------------------------------------- which symbols


async def test_the_quoted_symbols_of_every_own_list_are_asked_each_once(store: StateStore) -> None:
    """A stock, an ETF and an index. No future, which the broker has no metrics of, and nothing
    of the lists of another source."""
    stub = Ranked(ny("2026-12-28 17:00"))
    await listed(store, "SPY", "/ES", "AAPL", name="One")
    await listed(store, "AAPL", "SPX", name="Two")
    await listed(store, "QQQ", name="Made up", source="fake")
    index = [Entry("RUT", "index"), Entry("SPY   270115C00600000", "option")]
    await store.write(lambda conn: add_list(conn, "i" * 12, "live", "Three", index, MADE))
    await keeper(stub, store).step()
    assert stub.calls == [["SPY", "AAPL", "SPX", "RUT"]]


async def test_no_list_is_no_request_and_a_read_that_is_made(store: StateStore) -> None:
    stub = Ranked(ny("2026-12-28 17:00"))
    record = keeper(stub, store)
    await record.step()
    assert stub.calls == [] and record.status().complete
    (read,) = await reads(store)
    assert (read.day, read.symbols, read.complete) == (date(2026, 12, 28), 0, True)


# ---------------------------------------------------------------------- when it reads


def renew(stub: Ranked, symbols: Sequence[str], day: str) -> None:
    """The broker's last figures of a session: stamped at 15:56 New York of the day."""
    for n, symbol in enumerate(symbols):
        stub.rank(symbol, 20.0 + n, ny(f"{day} 15:56"))


async def test_one_row_a_symbol_and_a_day(store: StateStore) -> None:
    """Three days of a backend that runs through them: a read at 16:45 of each, none between,
    whether a window shows a list or not (none does here)."""
    stub = Ranked(ny("2026-12-28 16:45"))
    await listed(store, "SPY", "SPX")
    record = keeper(stub, store)
    for day in ("2026-12-28", "2026-12-29", "2026-12-30"):
        stub.now = ny(f"{day} 16:45")
        renew(stub, ["SPY", "SPX"], day)
        asked = len(stub.calls)
        assert await record.step() == 600.0  # the longest sleep, on the way to the next 16:45
        assert len(stub.calls) == asked + 1
        for later in ("17:30", "23:59"):  # and through the night and the morning after
            stub.now = ny(f"{day} {later}")
            await record.step()
        stub.now = ny(f"{day} 16:44") + timedelta(days=1)
        assert await record.step() == 60.0
        assert len(stub.calls) == asked + 1
    kept = await rows(store)
    assert [(row.day.isoformat(), row.symbol) for row in kept] == [
        ("2026-12-28", "SPX"),
        ("2026-12-28", "SPY"),
        ("2026-12-29", "SPX"),
        ("2026-12-29", "SPY"),
        ("2026-12-30", "SPX"),
        ("2026-12-30", "SPY"),
    ]
    assert [(r.day.isoformat(), r.kept, r.complete) for r in await reads(store)] == [
        ("2026-12-28", 2, True),
        ("2026-12-29", 2, True),
        ("2026-12-30", 2, True),
    ]


async def test_a_restart_on_the_same_day_asks_nothing(store: StateStore) -> None:
    stub = Ranked(ny("2026-12-28 16:45"))
    renew(stub, ["SPY"], "2026-12-28")
    await listed(store, "SPY")
    await keeper(stub, store).step()
    kept = await rows(store)
    assert len(stub.calls) == 1 and len(kept) == 1
    for at in ("2026-12-28 18:00", "2026-12-29 09:00", "2026-12-29 16:44"):
        stub.now = ny(at)
        again = keeper(stub, store)  # a backend that starts: it holds nothing of the metrics
        await again.step()
        assert len(stub.calls) == 1 and again.status().complete, at
    stub.now = ny("2026-12-29 16:45")
    renew(stub, ["SPY"], "2026-12-29")
    await keeper(stub, store).step()
    assert len(stub.calls) == 2
    assert [row.day for row in await rows(store)] == [date(2026, 12, 28), date(2026, 12, 29)]
    assert (await rows(store))[0] == kept[0]


async def test_a_start_after_a_missed_read_keeps_the_missed_day_under_its_own(
    store: StateStore,
) -> None:
    """The backend was down on Tuesday at 16:45 and starts on Wednesday before the open: the
    broker's document still states Tuesday's last figure, so Tuesday is no hole."""
    stub = Ranked(ny("2026-12-28 16:45"))
    renew(stub, ["SPY"], "2026-12-28")
    await listed(store, "SPY")
    await keeper(stub, store).step()
    stub.now = ny("2026-12-30 08:00")
    renew(stub, ["SPY"], "2026-12-29")
    record = keeper(stub, store)
    await record.step()  # at once: the read of Tuesday was owed
    assert [row.day for row in await rows(store)] == [date(2026, 12, 28), date(2026, 12, 29)]
    assert (await rows(store))[1].read_at == ny("2026-12-30 08:00")
    stub.now = ny("2026-12-30 16:45")
    renew(stub, ["SPY"], "2026-12-30")
    await record.step()
    assert [row.day.day for row in await rows(store)] == [28, 29, 30]
    assert [read.day.day for read in await reads(store)] == [28, 29, 30]


async def test_a_start_after_the_brokers_renewal_leaves_a_hole(
    store: StateStore, caplog: pytest.LogCaptureFixture
) -> None:
    """Down from Monday evening until Wednesday after the first renewal: the document states
    Wednesday's figure, and Tuesday is lost. Nothing is written for it."""
    stub = Ranked(ny("2026-12-28 16:45"))
    renew(stub, ["SPY"], "2026-12-28")
    await listed(store, "SPY")
    await keeper(stub, store).step()
    stub.now = ny("2026-12-30 16:50")
    renew(stub, ["SPY"], "2026-12-30")
    with caplog.at_level(logging.INFO, "s3t.analysis.ranks"):
        await keeper(stub, store, days=True).step()
    days = [row.day for row in await rows(store)]
    assert days == [date(2026, 12, 28), date(2026, 12, 30)]
    assert [read.day.day for read in await reads(store)] == [28, 30]
    week = [date(2026, 12, d) for d in (28, 29, 30, 31)]
    assert holes(days, week) == (date(2026, 12, 29),)
    assert "1 trading days since the read before have no read" in caplog.text


def test_a_hole_is_a_trading_day_between_the_first_and_the_last_day_kept() -> None:
    calendar = load_calendar(date(2026, 12, 31))
    days = calendar.trading_days(date(2026, 12, 14), date(2026, 12, 31))
    kept = [date(2026, 12, d) for d in (21, 22, 26, 29)]  # the 26th is a Saturday: a row too
    # The 25th is closed. Before the 21st the symbol was not followed, after the 29th not yet.
    assert holes(kept, days) == (date(2026, 12, 23), date(2026, 12, 24), date(2026, 12, 28))
    assert holes([], days) == () and holes(kept[:1], days) == ()


# ---------------------------------------------------------------------- how it asks


async def test_the_requests_of_a_read_go_one_at_a_time_with_a_pause(store: StateStore) -> None:
    """50 symbols a request, and 2 s from one to the next: a quarter of the REST rate."""
    stub = Ranked(ny("2026-12-28 16:45"))
    symbols = [f"S{n:03d}" for n in range(120)]
    renew(stub, symbols, "2026-12-28")
    await listed(store, *symbols[:100], name="One")
    await listed(store, *symbols[90:], name="Two")
    await keeper(stub, store).step()
    assert [len(call) for call in stub.calls] == [50, 50, 20]
    assert [(b - a).total_seconds() for a, b in zip(stub.at, stub.at[1:], strict=False)] == [2, 2]
    assert len(await rows(store)) == 120
    await keeper(stub, store, pause_s=0.5).step()  # the day's read is made: nothing


async def test_a_list_that_is_shown_at_the_same_moment_shares_the_read(store: StateStore) -> None:
    """The read goes through ``Metrics.many``: a read under way is waited for, whoever began
    it, and a record that a list has just read costs the daily read no request."""
    stub = Ranked(ny("2026-12-28 16:45"))
    renew(stub, ["SPY", "SPX"], "2026-12-28")
    await listed(store, "SPY", "SPX")
    metrics = Metrics(cast(Broker, stub))
    stub.gate = asyncio.Event()
    daily = asyncio.ensure_future(keeper(stub, store, metrics=metrics).step())
    for _ in range(5000):  # the state file answers from its thread
        if stub.calls:
            break
        await asyncio.sleep(0.001)
    shown = asyncio.ensure_future(metrics.many(["SPX", "SPY"]))
    for _ in range(10):
        await asyncio.sleep(0)
    assert stub.calls == [["SPY", "SPX"]] and not shown.done()
    stub.gate.set()
    found, failed = await shown
    await daily
    assert sorted(found) == ["SPX", "SPY"] and not failed and len(stub.calls) == 1
    assert len(await rows(store)) == 2

    # And the other way: what the list holds and is not due is taken as it is.
    stub.now = ny("2026-12-29 16:44")
    renew(stub, ["SPY", "SPX"], "2026-12-29")
    await metrics.many(["SPX", "SPY"])
    assert len(stub.calls) == 2
    stub.now = ny("2026-12-29 16:45")
    await keeper(stub, store, metrics=metrics).step()
    assert len(stub.calls) == 2
    assert [row.day.day for row in await rows(store)] == [28, 28, 29, 29]


async def test_a_part_that_failed_is_tried_again_and_the_read_is_not_complete_until_then(
    store: StateStore, caplog: pytest.LogCaptureFixture
) -> None:
    stub = Ranked(ny("2026-12-28 16:45"))
    symbols = [f"S{n:03d}" for n in range(60)]
    renew(stub, symbols, "2026-12-28")
    await listed(store, *symbols)
    stub.failing = {"S055"}  # the second request fails
    record = keeper(stub, store)
    with caplog.at_level(logging.INFO, "s3t.analysis.ranks"):
        assert await record.step() == 300.0
    assert [len(call) for call in stub.calls] == [50, 10]
    (read,) = await reads(store)
    assert (read.symbols, read.answered, read.kept, read.complete) == (60, 50, 50, False)
    assert "1 requests failed and are tried again in 300 s" in caplog.text
    start = stub.now

    stub.now = start + timedelta(seconds=299)
    await record.step()
    assert len(stub.calls) == 2  # not yet
    stub.now = start + timedelta(seconds=300)
    assert await record.step() == 600.0  # failed again: the wait is doubled
    assert stub.calls[2:] == [symbols[50:]]  # the part that failed, and it alone
    assert record.status().again_at == stub.now + timedelta(seconds=600)

    stub.failing = set()
    stub.now += timedelta(seconds=600)
    await record.step()
    assert stub.calls[3:] == [symbols[50:]] and len(await rows(store)) == 60
    (read,) = await reads(store)
    assert (read.symbols, read.answered, read.kept, read.complete) == (60, 60, 60, True)
    stub.now += timedelta(hours=3)
    await record.step()
    assert len(stub.calls) == 4


async def test_a_read_that_was_not_complete_is_made_again_after_a_restart(
    store: StateStore,
) -> None:
    stub = Ranked(ny("2026-12-28 16:45"))
    renew(stub, ["SPY"], "2026-12-28")
    await listed(store, "SPY")
    stub.fail = True
    await keeper(stub, store).step()
    assert not (await reads(store))[0].complete and await rows(store) == []
    stub.fail = False
    stub.now = ny("2026-12-28 16:46")
    await keeper(stub, store).step()
    assert (await reads(store))[0].complete and len(await rows(store)) == 1


async def test_the_waits_after_failures_double_up_to_half_an_hour(store: StateStore) -> None:
    stub = Ranked(ny("2026-12-28 16:45"))
    await listed(store, "SPY")
    stub.fail = True
    record = keeper(stub, store)
    waits = []
    for _ in range(5):
        before = stub.now
        await record.step()
        again = record.status().again_at
        assert again is not None
        waits.append((again - before).total_seconds())
        stub.now = again
    assert waits == [300, 600, 1200, 1800, 1800]
    # The next day's read begins anew: every symbol, and the first wait.
    stub.now = ny("2026-12-29 16:45")
    stub.fail = False
    renew(stub, ["SPY"], "2026-12-29")
    await record.step()
    assert record.status().complete and len(await rows(store)) == 1
    assert [read.complete for read in await reads(store)] == [False, True]


# ---------------------------------------------------------------------- what it says


async def test_no_symbol_and_no_name_of_a_list_is_logged(
    store: StateStore, caplog: pytest.LogCaptureFixture
) -> None:
    """The name of a list is the person's, and so is the fact that a symbol is in one."""
    stub = Ranked(ny("2026-12-28 16:45"))
    renew(stub, ["ZZTOP", "QQQQX"], "2026-12-28")
    await listed(store, "ZZTOP", "QQQQX", name="Secret plans")
    stub.failing = {"QQQQX"}
    record = keeper(stub, store, days=True)
    with caplog.at_level(logging.DEBUG, "s3t.analysis.ranks"):
        await record.step()
        stub.failing = set()
        stub.now += timedelta(seconds=300)
        await record.step()
    said = [r.getMessage() for r in caplog.records if r.name == "s3t.analysis.ranks"]
    assert len(said) == 2 and "2 symbols, 2 with a rank, 2 rows written" in said[1]
    for line in said:
        assert "ZZTOP" not in line and "QQQQX" not in line and "Secret" not in line


# ---------------------------------------------------------------------- the task


class Clocked(Ranked):
    """The same broker on a clock that moves only when the test advances it."""

    def __init__(self, clock: VirtualClock) -> None:
        super().__init__(clock.wall())
        self.clock = clock

    def data_time(self) -> datetime:
        return self.clock.wall()

    async def sleep(self, seconds: float) -> None:
        await self.clock.sleep(seconds)

    async def market_metrics(self, symbols: Sequence[str]) -> list[MarketMetrics]:
        self.now = self.clock.wall()
        return await super().market_metrics(symbols)


async def until(done: Any, clock: VirtualClock) -> None:
    """Wait in real time for what the state file's thread answers."""
    for _ in range(2000):
        if done():
            return
        await clock.settle(5)
        await asyncio.sleep(0.001)
    raise AssertionError("it did not happen")


async def test_the_backend_reads_by_itself_at_the_time_of_day(store: StateStore) -> None:
    """Started at 16:40 New York: the read that is owed at once, then the day's at 16:45, and
    the next a day later. Nothing between."""
    clock = VirtualClock(ny("2026-12-28 16:40").astimezone(UTC))
    stub = Clocked(clock)
    renew(stub, ["SPY"], "2026-12-28")
    await listed(store, "SPY")
    record = keeper(stub, store)
    record.start()
    record.start()  # once
    try:
        await until(lambda: clock.sleepers == 1, clock)
        assert len(stub.calls) == 1 and stub.at[0] == ny("2026-12-28 16:40")
        await clock.advance(299)
        assert len(stub.calls) == 1
        await clock.advance(1)
        await until(lambda: len(stub.calls) == 2 and record.status().complete, clock)
        assert stub.at[1] == ny("2026-12-28 16:45")
        for _ in range(24 * 6 - 1):  # the looks of a day, ten minutes apart
            await until(lambda: clock.sleepers == 1, clock)
            await clock.advance(600)
        assert len(stub.calls) == 2
        renew(stub, ["SPY"], "2026-12-29")
        await until(lambda: clock.sleepers == 1, clock)
        await clock.advance(600)
        await until(lambda: len(stub.calls) == 3, clock)
        assert stub.at[2] == ny("2026-12-29 16:45")
        await until(lambda: record.status().complete, clock)
        assert [read.day.day for read in await reads(store)] == [27, 28, 29]
    finally:
        await record.aclose()
    assert clock.sleepers == 0


async def test_a_read_that_ends_in_an_error_is_logged_and_tried_again(
    store: StateStore, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """The state file could not be read for a moment: the task lives on, and the read that is
    owed is made at the next look, a retry time later."""
    clock = VirtualClock(ny("2026-12-28 16:45").astimezone(UTC))
    stub = Clocked(clock)
    renew(stub, ["SPY"], "2026-12-28")
    await listed(store, "SPY")
    read, failures = store.read, [StoreError("the state file is busy")]

    async def flaky(fn: Any) -> Any:
        if failures:
            raise failures.pop()
        return await read(fn)

    monkeypatch.setattr(store, "read", flaky)
    record = keeper(stub, store)
    with caplog.at_level(logging.ERROR, "s3t.analysis.ranks"):
        record.start()
        try:
            await until(lambda: clock.sleepers == 1, clock)
            assert stub.calls == [] and "a read ended in an error" in caplog.text
            await clock.advance(299)
            assert stub.calls == []
            await clock.advance(1)
            await until(lambda: record.status().complete, clock)
            assert len(stub.calls) == 1 and len(await rows(store)) == 1
        finally:
            await record.aclose()


@pytest.mark.parametrize("how", ["replay", "off"])
async def test_no_read_on_a_replay_and_none_where_it_is_switched_off(
    store: StateStore, how: str
) -> None:
    clock = VirtualClock(ny("2026-12-28 16:40").astimezone(UTC))
    stub = Clocked(clock)
    await listed(store, "SPY", source="replay" if how == "replay" else "live")
    if how == "replay":
        record = keeper(stub, store, source="replay")
    else:
        record = keeper(stub, store, daily_read=False)
    record.start()
    await clock.advance(86_400)
    await asyncio.sleep(0.02)
    assert stub.calls == [] and clock.sleepers == 0
    await record.aclose()
