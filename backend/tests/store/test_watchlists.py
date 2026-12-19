"""The tables of the watchlists and of the symbols seen (WB-09, STO-01; WP-1.8, part 2) and the
migration that brings them. The names and symbols here are made up."""

import asyncio
import sqlite3
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path

import pytest

from s3t.store.backup import backup
from s3t.store.interest import InterestRow, list_interest, put_interest
from s3t.store.migrate import load_migrations, migrate
from s3t.store.settings import get_setting, set_setting
from s3t.store.state import StateStore
from s3t.store.tickets import add_ticket, get_saved, get_ticket, save_ticket
from s3t.store.watchlists import (
    Entry,
    NameTaken,
    OwnRow,
    add_list,
    count_lists,
    delete_list,
    find_list,
    get_list,
    get_seen,
    list_lists,
    list_seen,
    order_lists,
    own_symbols,
    put_copy,
    replace_list,
    see_symbol,
)

from .conftest import NOW

ONE, TWO, THREE = "a" * 12, "b" * 12, "c" * 12
LATER = NOW + timedelta(minutes=5)
BODY = {"v": 1, "legs": [{"quantity": 100}], "name": None, "limit": None, "basis": "cost"}
SOME = (Entry("SPY", "equity"), Entry("/ESH7", "future"), Entry("BRK/B", "equity", True))


@pytest.fixture
def db(conn: sqlite3.Connection) -> sqlite3.Connection:
    migrate(conn, load_migrations(), NOW)
    return conn


@pytest.mark.anyio
async def test_a_state_file_of_before_opens_with_its_rows(path: Path) -> None:
    """STO-02. A state file of 2026-12-19, at version 4 with a ticket, a saved copy, the
    selection and open interest, gets the three tables at start-up and keeps every row; a copy
    of it is made before."""
    before = load_migrations()[:4]
    assert [m.name for m in before][-1] == "open_interest"
    store = await StateStore.open(path, migrations=before, now=lambda: NOW)
    interest = InterestRow(".SPY261218C600", date(2026, 11, 25), 1234.0, NOW)

    def fill(conn: sqlite3.Connection) -> None:
        add_ticket(conn, ONE, "live", "SPY", BODY, NOW)
        save_ticket(conn, TWO, "live", "SPY", "Mine", BODY, {"v": 1}, NOW)
        set_setting(conn, "selection.live", {"symbol": "SPY", "ticket": ONE}, NOW)
        put_interest(conn, "live", [interest])

    await store.write(fill)
    assert (await store.status()).version == 4
    await store.aclose()

    store = await StateStore.open(path, now=lambda: LATER)
    assert (await store.status()).version == len(load_migrations()) >= 5
    ticket = await store.read(lambda conn: get_ticket(conn, ONE))
    assert ticket is not None and ticket.body == BODY and ticket.created_at == NOW
    saved = await store.read(lambda conn: get_saved(conn, TWO))
    assert saved is not None and (saved.name, saved.snapshot) == ("Mine", {"v": 1})
    selection = await store.read(lambda conn: get_setting(conn, "selection.live"))
    assert selection == {"symbol": "SPY", "ticket": ONE}
    assert await store.read(lambda conn: list_interest(conn, "live")) == [interest]
    assert await store.read(lambda conn: list_lists(conn, "live")) == []
    assert await store.read(lambda conn: list_seen(conn, "live")) == []
    made = await store.write(lambda conn: add_list(conn, THREE, "live", "Mine", SOME, LATER))
    assert made is not None and [e.symbol for e in made.entries] == ["SPY", "/ESH7", "BRK/B"]
    await store.aclose()
    assert (path.parent / "backups" / "2026" / "state-v0004-20261125T102000Z.sqlite").is_file()


@pytest.mark.anyio
async def test_a_copy_while_the_store_runs_holds_the_lists(path: Path, tmp_path: Path) -> None:
    """STO-07, with the tables of this package and their foreign key."""
    store = await StateStore.open(path, now=lambda: NOW)
    await store.write(lambda conn: add_list(conn, ONE, "live", "Mine", SOME, NOW))
    await store.write(lambda conn: see_symbol(conn, "live", "SPY", "equity", True, "A fund", NOW))
    target = tmp_path / "copies" / "one.sqlite"
    report = await asyncio.to_thread(backup, path, target)
    assert report.version == len(load_migrations())
    with closing(sqlite3.connect(target, autocommit=True)) as conn:
        assert conn.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        copied = get_list(conn, ONE)
        assert copied is not None and [e.symbol for e in copied.entries] == [
            "SPY",
            "/ESH7",
            "BRK/B",
        ]
        assert get_seen(conn, "live", "SPY") is not None
    await store.aclose()


def test_a_list(db: sqlite3.Connection) -> None:
    made = add_list(db, ONE, "live", "Mine", SOME, NOW)
    assert made is not None
    assert (made.id, made.source, made.name, made.revision) == (ONE, "live", "Mine", 1)
    assert [(e.symbol, e.kind, e.collect_open_interest) for e in made.entries] == [
        ("SPY", "equity", False),
        ("/ESH7", "future", False),
        ("BRK/B", "equity", True),
    ]
    assert made.created_at == made.updated_at == NOW
    assert all(e.added_at == NOW for e in made.entries)
    assert get_list(db, ONE) == made and get_list(db, TWO) is None
    assert find_list(db, "live", "Mine") == made
    assert find_list(db, "fake", "Mine") is None and find_list(db, "live", "mine") is None
    listed = list_lists(db, "live")
    assert [(s.id, s.name, s.revision, s.count) for s in listed] == [(ONE, "Mine", 1, 3)]
    assert list_lists(db, "fake") == [] and count_lists(db, "live") == 1


def test_a_list_is_replaced_from_its_revision(db: sqlite3.Connection) -> None:
    add_list(db, ONE, "live", "Mine", SOME, NOW)
    # Reordered, one out, one new, a new name. The mark stays where none is stated.
    entries = (Entry("BRK/B", "equity"), Entry("SPY", "equity", True), Entry("T", "equity"))
    changed = replace_list(db, ONE, 1, "Other", entries, LATER)
    assert changed is not None and (changed.name, changed.revision) == ("Other", 2)
    assert [(e.symbol, e.collect_open_interest, e.added_at) for e in changed.entries] == [
        ("BRK/B", True, NOW),
        ("SPY", True, NOW),
        ("T", False, LATER),
    ]
    assert (changed.created_at, changed.updated_at) == (NOW, LATER)
    # The window that still holds revision 1 changes nothing.
    assert replace_list(db, ONE, 1, "Late", (), LATER) is None
    assert get_list(db, ONE) == changed
    assert replace_list(db, TWO, 1, "None", (), LATER) is None
    # Without a revision: whatever the list is at.
    emptied = replace_list(db, ONE, None, "Other", (Entry("SPY", "equity", False),), LATER)
    assert emptied is not None and emptied.revision == 3
    assert [(e.symbol, e.collect_open_interest) for e in emptied.entries] == [("SPY", False)]


def test_one_name_per_source(db: sqlite3.Connection) -> None:
    add_list(db, ONE, "live", "Mine", (), NOW)
    with pytest.raises(NameTaken):
        add_list(db, TWO, "live", "Mine", (), NOW)
    add_list(db, TWO, "live", "Other", (), NOW)
    with pytest.raises(NameTaken):
        replace_list(db, TWO, 1, "Mine", (), LATER)
    add_list(db, THREE, "fake", "Mine", (), NOW)  # the synthetic market has its own lists
    assert count_lists(db, "live") == 2 and count_lists(db, "fake") == 1


def test_what_is_no_entry_is_refused_by_the_table(db: sqlite3.Connection) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        add_list(db, ONE, "live", "Twice", (Entry("SPY", "equity"), Entry("SPY", "index")), NOW)
    with pytest.raises(sqlite3.IntegrityError):
        add_list(db, TWO, "live", "A kind", (Entry("SPY", "stock"),), NOW)
    with pytest.raises(sqlite3.IntegrityError):
        add_list(db, THREE, "paper", "A source", (), NOW)


def test_the_order_of_the_lists(db: sqlite3.Connection) -> None:
    for list_id, name in ((ONE, "One"), (TWO, "Two"), (THREE, "Three")):
        add_list(db, list_id, "live", name, SOME[:1], NOW)
    assert [s.id for s in list_lists(db, "live")] == [ONE, TWO, THREE]
    assert order_lists(db, "live", [THREE, ONE, TWO])
    assert [s.id for s in list_lists(db, "live")] == [THREE, ONE, TWO]
    for wrong in ([THREE, ONE], [THREE, ONE, ONE], [THREE, ONE, TWO, "d" * 12], []):
        assert not order_lists(db, "live", wrong)
    assert [s.id for s in list_lists(db, "live")] == [THREE, ONE, TWO]
    # A deleted list takes its entries with it, and the lists after it move up.
    assert delete_list(db, ONE) and not delete_list(db, ONE)
    assert db.execute("SELECT count(*) FROM watchlist_entry").fetchone() == (2,)
    assert db.execute("SELECT id, position FROM watchlist ORDER BY position").fetchall() == [
        (THREE, 0),
        (TWO, 1),
    ]
    add_list(db, ONE, "live", "Again", (), NOW)
    assert [s.id for s in list_lists(db, "live")] == [THREE, TWO, ONE]


def test_the_symbols_of_the_lists(db: sqlite3.Connection) -> None:
    add_list(db, ONE, "live", "One", SOME[:2], NOW)
    add_list(db, TWO, "live", "Two", (Entry("T", "equity"), Entry("SPY", "equity")), NOW)
    add_list(db, THREE, "fake", "Fake", (Entry("AAPL", "equity"),), NOW)
    assert own_symbols(db, "live") == [
        OwnRow("SPY", "equity", ONE, "One"),
        OwnRow("/ESH7", "future", ONE, "One"),
        OwnRow("T", "equity", TWO, "Two"),
        OwnRow("SPY", "equity", TWO, "Two"),
    ]


def test_a_symbol_seen(db: sqlite3.Connection) -> None:
    assert get_seen(db, "live", "SPY") is None and list_seen(db, "live") == []
    see_symbol(db, "live", "SPY", "equity", True, "A fund", NOW)
    see_symbol(db, "live", "SPX", "index", None, "", NOW + timedelta(seconds=1))
    see_symbol(db, "fake", "T", "equity", False, "A company", NOW)
    seen = get_seen(db, "live", "SPY")
    assert seen is not None and (seen.kind, seen.fund, seen.name) == ("equity", True, "A fund")
    assert seen.first_seen_at == seen.last_seen_at == NOW
    assert [s.symbol for s in list_seen(db, "live")] == ["SPX", "SPY"]
    # Seen again: what is said of it now, and the first time stays.
    see_symbol(db, "live", "SPY", "equity", True, "The fund", LATER)
    seen = get_seen(db, "live", "SPY")
    assert seen is not None and (seen.name, seen.first_seen_at, seen.last_seen_at) == (
        "The fund",
        NOW,
        LATER,
    )
    assert [s.symbol for s in list_seen(db, "live")] == ["SPY", "SPX"]
    assert get_seen(db, "live", "T") is None
    fake = get_seen(db, "fake", "T")
    assert fake is not None and fake.fund is False


def test_a_copy_and_the_most_lists(db: sqlite3.Connection) -> None:
    """What a copy of a broker's list ends with: a new list, a refusal by the name, or the
    entries replaced; and no list beyond the most."""
    made = put_copy(db, ONE, "live", "Mine", SOME, NOW, replace=False, most=2)
    assert made is not None and (made.id, made.revision) == (ONE, 1)
    with pytest.raises(NameTaken):
        put_copy(db, TWO, "live", "Mine", SOME[:1], LATER, replace=False, most=2)
    assert get_list(db, ONE) == made
    again = put_copy(
        db, TWO, "live", "Mine", (Entry("BRK/B", "equity"),), LATER, replace=True, most=2
    )
    assert again is not None and (again.id, again.revision) == (ONE, 2)
    assert [(e.symbol, e.collect_open_interest) for e in again.entries] == [("BRK/B", True)]
    assert add_list(db, TWO, "live", "Two", (), NOW, most=2) is not None
    assert add_list(db, THREE, "live", "Three", (), NOW, most=2) is None
    assert put_copy(db, THREE, "live", "Three", (), NOW, replace=False, most=2) is None
    assert count_lists(db, "live") == 2
    assert add_list(db, THREE, "fake", "Three", (), NOW, most=2) is not None  # of another source
