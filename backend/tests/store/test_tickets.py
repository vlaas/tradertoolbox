"""The ticket tables (STO-05; WP-1.3) and the migration that brings them."""

import math
import sqlite3
from datetime import timedelta
from pathlib import Path

import pytest

from s3t.store.migrate import load_migrations, migrate
from s3t.store.settings import get_setting, set_setting
from s3t.store.state import StateStore
from s3t.store.tickets import (
    add_ticket,
    count_tickets,
    delete_saved,
    delete_ticket,
    get_saved,
    get_ticket,
    list_saved,
    list_tickets,
    replace_ticket,
    save_ticket,
)

from .conftest import NOW

ONE, TWO, THREE = "a" * 12, "b" * 12, "c" * 12
BODY = {"v": 1, "legs": [{"quantity": 100}], "name": None, "limit": None, "basis": "cost"}
LATER = NOW + timedelta(minutes=5)


@pytest.fixture
def db(conn: sqlite3.Connection) -> sqlite3.Connection:
    migrate(conn, load_migrations(), NOW)
    return conn


@pytest.mark.anyio
async def test_the_migration_of_a_file_with_content(path: Path) -> None:
    """A state file of WP-1.2 gets the ticket tables and keeps what it had."""
    store = await StateStore.open(path, migrations=load_migrations()[:2], now=lambda: NOW)
    await store.write(lambda conn: set_setting(conn, "zone", "UTC", NOW))
    await store.aclose()
    store = await StateStore.open(path, now=lambda: NOW)
    assert (await store.status()).version == len(load_migrations()) >= 3
    assert await store.read(lambda conn: get_setting(conn, "zone")) == "UTC"
    assert await store.read(count_tickets) == (0, 0)
    await store.write(lambda conn: add_ticket(conn, ONE, "live", "SPY", BODY, NOW))
    await store.aclose()
    assert (path.parent / "backups" / "2026" / "state-v0002-20261125T101500Z.sqlite").is_file()


def test_a_working_ticket(db: sqlite3.Connection) -> None:
    made = add_ticket(db, ONE, "live", "SPY", BODY, NOW)
    assert (made.id, made.source, made.underlying, made.revision) == (ONE, "live", "SPY", 1)
    assert made.body == BODY and made.created_at == made.updated_at == NOW
    assert get_ticket(db, ONE) == made and get_ticket(db, TWO) is None

    other = {**BODY, "legs": []}
    changed = replace_ticket(db, ONE, 1, other, LATER)
    assert changed is not None and changed.revision == 2 and changed.body == other
    assert (changed.created_at, changed.updated_at) == (NOW, LATER)
    # An edit of a revision that is not the current one changes nothing.
    assert replace_ticket(db, ONE, 1, BODY, LATER) is None
    assert replace_ticket(db, TWO, 1, BODY, LATER) is None
    assert get_ticket(db, ONE) == changed

    assert delete_ticket(db, ONE) and not delete_ticket(db, ONE)
    assert get_ticket(db, ONE) is None


def test_lists_are_of_one_source_and_one_underlying(db: sqlite3.Connection) -> None:
    add_ticket(db, ONE, "live", "SPY", BODY, NOW)
    add_ticket(db, TWO, "fake", "SPY", BODY, NOW)
    add_ticket(db, THREE, "live", "SPX", BODY, NOW)
    newer = add_ticket(db, "d" * 12, "live", "SPY", BODY, LATER)
    assert [t.id for t in list_tickets(db, "live", "SPY")] == [newer.id, ONE]
    assert [t.id for t in list_tickets(db, "fake", "SPY")] == [TWO]
    assert list_tickets(db, "replay", "SPY") == []
    # By id a row is found whatever its mark: the caller says that it is of another source.
    found = get_ticket(db, TWO)
    assert found is not None and found.source == "fake"
    assert count_tickets(db) == (4, 0)


def test_a_saved_copy_is_replaced_under_its_name(db: sqlite3.Connection) -> None:
    context = {"v": 1, "spot": 600.5, "legs": [{"bid": None}]}
    first = save_ticket(db, ONE, "live", "SPY", "Iron condor", BODY, context, NOW)
    assert (first.id, first.name, first.body, first.snapshot) == (ONE, "Iron condor", BODY, context)
    assert first.saved_at == NOW and get_saved(db, ONE) == first

    other = {**BODY, "legs": []}
    again = save_ticket(db, TWO, "live", "SPY", "Iron condor", other, {"v": 1}, LATER)
    assert again.id == ONE and again.body == other and again.snapshot == {"v": 1}
    assert again.saved_at == LATER and get_saved(db, TWO) is None
    # Another name, another underlying or another source is another copy.
    save_ticket(db, TWO, "live", "SPY", "Put side", BODY, context, NOW)
    save_ticket(db, THREE, "live", "SPX", "Iron condor", BODY, context, NOW)
    save_ticket(db, "d" * 12, "fake", "SPY", "Iron condor", BODY, context, NOW)
    listed = list_saved(db, "live", "SPY")
    assert [(s.name, s.snapshot) for s in listed] == [("Iron condor", None), ("Put side", None)]
    assert [s.id for s in list_saved(db, "fake", "SPY")] == ["d" * 12]
    assert count_tickets(db) == (0, 4)
    assert delete_saved(db, ONE) and not delete_saved(db, ONE)
    assert [s.name for s in list_saved(db, "live", "SPY")] == ["Put side"]


@pytest.mark.parametrize(
    "ticket_id,source,underlying",
    [("short", "live", "SPY"), (ONE, "paper", "SPY"), (ONE, "live", "")],
)
def test_the_tables_refuse_what_is_no_row(
    db: sqlite3.Connection, ticket_id: str, source: str, underlying: str
) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        add_ticket(db, ticket_id, source, underlying, BODY, NOW)
    with pytest.raises(sqlite3.IntegrityError):
        save_ticket(db, ticket_id, source, underlying, "name", BODY, {}, NOW)


def test_a_number_that_is_none_does_not_get_into_the_file(db: sqlite3.Connection) -> None:
    with pytest.raises(ValueError):
        add_ticket(db, ONE, "live", "SPY", {**BODY, "limit": math.nan}, NOW)
    with pytest.raises(ValueError):
        save_ticket(db, ONE, "live", "SPY", "x", BODY, {"spot": math.inf}, NOW)
    with pytest.raises(sqlite3.IntegrityError):
        save_ticket(db, ONE, "live", "SPY", "", BODY, {}, NOW)
    assert count_tickets(db) == (0, 0)
