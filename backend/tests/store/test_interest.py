"""The table of the open interest (SUB-06; WP-1.5, part 2) and the migration that brings it."""

import sqlite3
from datetime import date, timedelta
from pathlib import Path

import pytest

from s3t.store.interest import (
    InterestRow,
    drop_interest_older,
    keep_interest,
    list_interest,
    put_interest,
)
from s3t.store.migrate import load_migrations, migrate
from s3t.store.state import StateStore
from s3t.store.tickets import add_ticket, count_tickets

from .conftest import NOW

DAY = date(2026, 11, 25)
CALL, PUT = ".SPY261218C600", ".SPY261218P600"


@pytest.fixture
def db(conn: sqlite3.Connection) -> sqlite3.Connection:
    migrate(conn, load_migrations(), NOW)
    return conn


@pytest.mark.anyio
async def test_the_migration_of_a_file_with_content(path: Path) -> None:
    """A state file of WP-1.3 gets the table and keeps what it had."""
    store = await StateStore.open(path, migrations=load_migrations()[:3], now=lambda: NOW)
    body = {"v": 1, "legs": [], "name": None, "limit": None, "basis": "cost"}
    await store.write(lambda conn: add_ticket(conn, "a" * 12, "live", "SPY", body, NOW))
    await store.aclose()
    store = await StateStore.open(path, now=lambda: NOW)
    assert (await store.status()).version == len(load_migrations()) >= 4
    assert await store.read(count_tickets) == (1, 0)
    assert await store.read(lambda conn: list_interest(conn, "live")) == []
    await store.aclose()


def test_a_value_is_kept_by_contract_with_its_day(db: sqlite3.Connection) -> None:
    rows = [InterestRow(CALL, DAY, 1200.0, NOW), InterestRow(PUT, DAY, 0.0, NOW)]
    assert put_interest(db, "live", rows) == 2
    assert list_interest(db, "live") == rows
    assert list_interest(db, "fake") == []  # another broker's figures are not these


def test_a_later_value_takes_the_place_of_the_one_kept(db: sqlite3.Connection) -> None:
    put_interest(db, "live", [InterestRow(CALL, DAY, 1200.0, NOW)])
    later = InterestRow(CALL, DAY + timedelta(days=1), 1350.0, NOW + timedelta(days=1))
    put_interest(db, "live", [later])
    assert list_interest(db, "live") == [later]


def test_what_is_no_longer_the_days_is_dropped(db: sqlite3.Connection) -> None:
    """By the time of its collection, and by its day once a summary has stated a later one."""
    early = InterestRow(CALL, DAY, 1200.0, NOW - timedelta(hours=2))
    kept = InterestRow(PUT, DAY, 300.0, NOW)
    put_interest(db, "live", [early, kept])
    put_interest(db, "fake", [early])
    assert drop_interest_older(db, "live", NOW - timedelta(hours=1), None) == 1
    assert list_interest(db, "live") == [kept]
    assert list_interest(db, "fake") == [early]  # each source by itself
    assert drop_interest_older(db, "live", NOW - timedelta(hours=1), DAY) == 0
    assert drop_interest_older(db, "live", NOW - timedelta(hours=1), DAY + timedelta(days=1)) == 1
    assert list_interest(db, "live") == []


def test_a_sweep_is_kept_in_one_step(db: sqlite3.Connection) -> None:
    old = InterestRow(CALL, DAY, 1200.0, NOW - timedelta(days=1))
    put_interest(db, "live", [old])
    new = InterestRow(PUT, DAY + timedelta(days=1), 300.0, NOW)
    keep_interest(db, "live", [new], NOW - timedelta(hours=1), new.day)
    assert list_interest(db, "live") == [new]


@pytest.mark.parametrize(
    "row",
    [
        ("live", "", "2026-11-25", 1.0, 1),
        ("live", CALL, "25.11.2026", 1.0, 1),
        ("live", CALL, "2026-11-25", -1.0, 1),
        ("paper", CALL, "2026-11-25", 1.0, 1),
    ],
)
def test_the_table_refuses_what_is_no_value(
    db: sqlite3.Connection, row: tuple[object, ...]
) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        db.execute(
            "INSERT INTO open_interest (source, contract, day, value, collected_at_us) "
            "VALUES (?, ?, ?, ?, ?)",
            row,
        )
