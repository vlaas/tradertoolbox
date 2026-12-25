"""What ``tools/rank_days.py`` prints of a state file (VOL-09; WP-1.8H). The figures are made
up."""

from datetime import UTC, date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

import rank_days
from s3t.refdata.calendar import load_calendar
from s3t.store.migrate import load_migrations
from s3t.store.ranks import RankRow, ReadRow, put_ranks, put_read
from s3t.store.state import StateStore

NY = ZoneInfo("America/New_York")
CALENDAR = load_calendar(date(2026, 12, 31))


def ny(day: int, hour: int, minute: int) -> datetime:
    return datetime(2026, 12, day, hour, minute, tzinfo=NY).astimezone(UTC)


def row(symbol: str, day: int, rank: float, *, hour: int = 15, read: int | None = None) -> RankRow:
    read_day = day if read is None else read
    stamp = ny(day, hour, 56)
    return RankRow(symbol, date(2026, 12, day), rank, stamp, 0.2, stamp, ny(read_day, 16, 45))


def changed(file: Path) -> int:
    return file.stat().st_mtime_ns


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
async def state(tmp_path: Path) -> Path:
    """Reads on the 28th and the 30th: the 29th was missed, and ZZTOP has a hole there."""
    path = tmp_path / "state.sqlite"
    store = await StateStore.open(path)
    rows = [
        row("SPY", 28, 31.4),
        row("ZZTOP", 28, -3.2),
        row("SPY", 29, 30.0, read=30),  # read on the 30th, before the broker's renewal
        row("SPY", 30, 125.6),
        row("ZZTOP", 30, 12.0, hour=13),
    ]
    reads = [
        ReadRow(date(2026, 12, 28), ny(28, 16, 45), 2, 2, 2, True),
        ReadRow(date(2026, 12, 30), ny(30, 16, 50), 2, 2, 3, False),
    ]

    await store.write(lambda conn: put_ranks(conn, "live", rows))
    for read in reads:
        await store.write(lambda conn, read=read: put_read(conn, "live", read))
    await store.aclose()
    return path


@pytest.mark.anyio
async def test_the_summary_has_counts_and_times_and_no_symbol(state: Path) -> None:
    lines = rank_days.report(state, "live", None, CALENDAR)
    text = "\n".join(lines)
    assert lines[0].endswith("5 rows of 2 symbols on 3 days; 2 daily reads")
    assert "2026-12-28     2  15:56 to 15:56      2026-12-28 16:45, 2, 2, 2" in text
    assert "2026-12-29     1  15:56 to 15:56      no read" in text
    assert "2026-12-30     2  13:56 to 15:56      2026-12-30 16:50, 2, 2, 3, not complete" in text
    assert "trading days without a read, between the first and the last: 2026-12-29" in text
    assert "symbols with a hole between their first and last day: 1" in text
    assert "stamps by the hour of New York: 13h 1, 15h 4" in text
    assert "SPY" not in text and "ZZTOP" not in text
    assert "31.4" not in text and "125.6" not in text
    assert rank_days.report(state, "fake", None, CALENDAR)[0].endswith("0 daily reads")


@pytest.mark.anyio
async def test_the_figures_of_one_symbol(state: Path) -> None:
    lines = rank_days.report(state, "live", "SPY", CALENDAR)
    assert lines[0] == "the broker's IV rank of SPY, source live: 3 days"
    assert lines[2].startswith("2026-12-28    31.40  2026-12-28 15:56")
    assert lines[3].endswith("2026-12-30 16:45")  # the 29th, read a day late
    assert lines[4].startswith("2026-12-30   125.60")
    assert len(rank_days.report(state, "live", "NOSUCH", CALENDAR)) == 1


@pytest.mark.anyio
async def test_a_state_file_of_before_says_that_it_has_no_record(tmp_path: Path) -> None:
    path = tmp_path / "state.sqlite"
    store = await StateStore.open(path, migrations=load_migrations()[:5])
    await store.aclose()
    assert rank_days.report(path, "live", None, CALENDAR) == [
        "the state file has no record yet: the backend adds it at its next start"
    ]


@pytest.mark.anyio
async def test_it_reads_beside_a_backend_that_has_the_file_open_and_writes_nothing(
    state: Path,
) -> None:
    store = await StateStore.open(state)
    await store.write(lambda conn: put_ranks(conn, "live", [row("SPX", 30, 50.0)]))
    before = changed(state)
    assert rank_days.report(state, "live", None, CALENDAR)[0].endswith(
        "6 rows of 3 symbols on 3 days; 2 daily reads"
    )
    assert changed(state) == before
    await store.aclose()
