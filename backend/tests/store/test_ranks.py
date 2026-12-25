"""The tables of the broker's IV rank by day (VOL-09; WP-1.8H) and the migration that brings
them."""

import asyncio
import sqlite3
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from s3t.store.backup import backup
from s3t.store.migrate import load_migrations, migrate
from s3t.store.ranks import (
    RankRow,
    ReadRow,
    get_read,
    list_ranks,
    list_reads,
    put_ranks,
    put_read,
)
from s3t.store.state import StateStore
from s3t.store.watchlists import Entry, add_list, get_list

from .conftest import NOW

DAY = date(2026, 12, 22)
STAMP = datetime(2026, 12, 22, 20, 50, 12, tzinfo=UTC)
READ = datetime(2026, 12, 22, 21, 45, tzinfo=UTC)
SPY = RankRow("SPY", DAY, 31.4, STAMP, 0.21, STAMP - timedelta(seconds=1), READ)


@pytest.fixture
def db(conn: sqlite3.Connection) -> sqlite3.Connection:
    migrate(conn, load_migrations(), NOW)
    return conn


@pytest.mark.anyio
async def test_the_migration_of_a_file_with_content(path: Path) -> None:
    """A state file of WP-1.8 gets the two tables and keeps its lists."""
    assert [m.name for m in load_migrations()][5] == "broker_iv_rank"
    store = await StateStore.open(path, migrations=load_migrations()[:5], now=lambda: NOW)
    entries = [Entry("SPY", "equity"), Entry("SPX", "index")]
    await store.write(lambda conn: add_list(conn, "a" * 12, "live", "Mine", entries, NOW))
    await store.aclose()
    store = await StateStore.open(path, now=lambda: NOW)
    assert (await store.status()).version == len(load_migrations()) >= 6
    held = await store.read(lambda conn: get_list(conn, "a" * 12))
    assert held is not None and [e.symbol for e in held.entries] == ["SPY", "SPX"]
    assert await store.read(lambda conn: list_ranks(conn, "live")) == []
    assert await store.read(lambda conn: list_reads(conn, "live")) == []
    await store.aclose()


def test_a_figure_is_kept_by_symbol_and_day(db: sqlite3.Connection) -> None:
    spx = RankRow("SPX", DAY, 18.0, STAMP, None, None, READ)
    later = replace(SPY, day=DAY + timedelta(days=1), ranked_at=STAMP + timedelta(days=1))
    assert put_ranks(db, "live", [SPY, spx, later]) == 3
    assert list_ranks(db, "live") == [spx, SPY, later]  # by day, then by symbol
    assert list_ranks(db, "live", "SPY") == [SPY, later]
    assert list_ranks(db, "live", "SPY", first=DAY + timedelta(days=1)) == [later]
    assert list_ranks(db, "live", last=DAY) == [spx, SPY]
    assert list_ranks(db, "fake") == []  # another broker's figures are not these


def test_a_later_stamp_of_the_day_takes_the_rows_place(db: sqlite3.Connection) -> None:
    put_ranks(db, "live", [SPY])
    later = replace(SPY, rank=33.0, ranked_at=STAMP + timedelta(minutes=30), read_at=NOW)
    assert put_ranks(db, "live", [later]) == 1
    assert list_ranks(db, "live") == [later]


def test_the_same_stamp_and_an_earlier_one_write_nothing(db: sqlite3.Connection) -> None:
    """A figure is written once: what is read again with its stamp leaves the row as it is,
    the time of its read included."""
    put_ranks(db, "live", [SPY])
    again = replace(SPY, rank=99.0, read_at=READ + timedelta(days=1))
    earlier = replace(again, ranked_at=STAMP - timedelta(minutes=30))
    assert put_ranks(db, "live", [again]) == 0
    assert put_ranks(db, "live", [earlier]) == 0
    assert list_ranks(db, "live") == [SPY]


@pytest.mark.parametrize("rank", [-3.2, 0.0, 125.6])
def test_a_rank_below_0_and_above_100_is_kept_as_it_is(db: sqlite3.Connection, rank: float) -> None:
    """The broker's rank is the place of its IV in the range of a year, and the IV can stand
    outside that range (note B: above 100 in 12 of 173 documents, below 0 for 10 of 67)."""
    put_ranks(db, "live", [replace(SPY, rank=rank)])
    assert [row.rank for row in list_ranks(db, "live")] == [rank]


def test_a_row_is_of_one_source(db: sqlite3.Connection) -> None:
    put_ranks(db, "live", [SPY])
    put_ranks(db, "fake", [replace(SPY, rank=50.0)])
    assert [row.rank for row in list_ranks(db, "live")] == [31.4]
    assert [row.rank for row in list_ranks(db, "fake")] == [50.0]
    with pytest.raises(sqlite3.IntegrityError):
        put_ranks(db, "elsewhere", [SPY])


def test_the_read_of_a_day_is_one_row_as_it_stands(db: sqlite3.Connection) -> None:
    first = ReadRow(DAY, READ, 70, 40, 40, False)
    put_read(db, "live", first)
    assert get_read(db, "live", DAY) == first and get_read(db, "fake", DAY) is None
    whole = ReadRow(DAY, READ + timedelta(minutes=5), 70, 68, 68, True)
    put_read(db, "live", whole)
    put_read(db, "live", replace(whole, day=DAY - timedelta(days=1)))
    assert [row.day for row in list_reads(db, "live")] == [DAY - timedelta(days=1), DAY]
    assert get_read(db, "live", DAY) == whole


@pytest.mark.anyio
async def test_the_copy_of_the_state_file_holds_the_record(path: Path, tmp_path: Path) -> None:
    """STO-07: the daily copy and the copy before a migration are made by ``backup``."""
    store = await StateStore.open(path, now=lambda: NOW)
    read = ReadRow(DAY, READ, 1, 1, 1, True)
    await store.write(lambda conn: (put_ranks(conn, "live", [SPY]), put_read(conn, "live", read)))
    target = tmp_path / "restored" / "state.sqlite"
    await asyncio.to_thread(backup, path, target)
    await store.aclose()
    copy = await StateStore.open(target)
    assert await copy.read(lambda conn: list_ranks(conn, "live")) == [SPY]
    assert await copy.read(lambda conn: list_reads(conn, "live")) == [read]
    await copy.aclose()
