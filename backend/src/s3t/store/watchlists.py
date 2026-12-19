"""The watchlists and the symbols seen (WB-09; WP-1.8, part 2). What they mean is in
``s3t.analysis.watchlists`` and ``s3t.analysis.symbols``; here are the rows.

Every row has the mark of the broker its data came from (live, fake, replay), as a ticket has.
A function that reads by id returns the row whatever its mark, so that the caller can say that a
list is of another source; the lists of lists take the source.

A symbol is the broker's name of an instrument and an opaque key here (``/ES``, ``BRK/B``):
nothing reads one. What an entry is says its kind.
"""

import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from s3t.instants import from_micros, to_micros


class NameTaken(Exception):
    """Another list of the source has this name."""


@dataclass(frozen=True)
class Entry:
    """An entry as it is written."""

    symbol: str
    kind: str
    collect_open_interest: bool | None = None
    """None: the mark that the list holds for this symbol stays; without one it is off."""


@dataclass(frozen=True)
class EntryRow:
    symbol: str
    kind: str
    collect_open_interest: bool
    added_at: datetime
    """UTC."""


@dataclass(frozen=True)
class SummaryRow:
    """A list without its entries."""

    id: str
    name: str
    revision: int
    count: int
    updated_at: datetime
    """UTC."""


@dataclass(frozen=True)
class ListRow:
    id: str
    source: str
    name: str
    revision: int
    entries: tuple[EntryRow, ...]
    """In the list's order."""
    created_at: datetime
    """UTC."""
    updated_at: datetime
    """UTC."""


@dataclass(frozen=True)
class OwnRow:
    """A symbol of a list, with the list it is in."""

    symbol: str
    kind: str
    list_id: str
    list_name: str


@dataclass(frozen=True)
class SeenRow:
    symbol: str
    kind: str
    fund: bool | None
    name: str
    first_seen_at: datetime
    """UTC."""
    last_seen_at: datetime
    """UTC."""


# ---------------------------------------------------------------------- the lists


def list_lists(conn: sqlite3.Connection, source: str) -> list[SummaryRow]:
    """The lists of a source in their order, without their entries."""
    rows = conn.execute(
        "SELECT w.id, w.name, w.revision, "
        "(SELECT count(*) FROM watchlist_entry e WHERE e.watchlist = w.id), w.updated_at_us "
        "FROM watchlist w WHERE w.source = ? ORDER BY w.position, w.id",
        (source,),
    )
    return [SummaryRow(i, name, rev, n, from_micros(at)) for i, name, rev, n, at in rows]


def get_list(conn: sqlite3.Connection, list_id: str) -> ListRow | None:
    row = conn.execute(
        "SELECT id, source, name, revision, created_at_us, updated_at_us FROM watchlist "
        "WHERE id = ?",
        (list_id,),
    ).fetchone()
    if row is None:
        return None
    entries = conn.execute(
        "SELECT symbol, kind, collect_open_interest, added_at_us FROM watchlist_entry "
        "WHERE watchlist = ? ORDER BY position",
        (list_id,),
    )
    return ListRow(
        row[0],
        row[1],
        row[2],
        row[3],
        tuple(EntryRow(s, kind, bool(mark), from_micros(at)) for s, kind, mark, at in entries),
        from_micros(row[4]),
        from_micros(row[5]),
    )


def find_list(conn: sqlite3.Connection, source: str, name: str) -> ListRow | None:
    """The list of this name."""
    row = conn.execute(
        "SELECT id FROM watchlist WHERE source = ? AND name = ?", (source, name)
    ).fetchone()
    return None if row is None else get_list(conn, row[0])


def add_list(
    conn: sqlite3.Connection,
    list_id: str,
    source: str,
    name: str,
    entries: Sequence[Entry],
    at: datetime,
    *,
    most: int | None = None,
) -> ListRow | None:
    """A new list at revision 1, after the lists that are there. None, and nothing written,
    where the source has ``most`` lists already. Raises :class:`NameTaken`."""
    if most is not None and count_lists(conn, source) >= most:
        return None
    position = conn.execute(
        "SELECT coalesce(max(position), -1) + 1 FROM watchlist WHERE source = ?", (source,)
    ).fetchone()[0]
    try:
        conn.execute(
            "INSERT INTO watchlist (id, source, name, position, revision, created_at_us, "
            "updated_at_us) VALUES (?, ?, ?, ?, 1, ?, ?)",
            (list_id, source, name, position, to_micros(at), to_micros(at)),
        )
    except sqlite3.IntegrityError as e:
        if not _of_the_name(e):
            raise
        raise NameTaken from None
    _write_entries(conn, list_id, entries, {}, at)
    found = get_list(conn, list_id)
    assert found is not None
    return found


def replace_list(
    conn: sqlite3.Connection,
    list_id: str,
    revision: int | None,
    name: str,
    entries: Sequence[Entry],
    at: datetime,
) -> ListRow | None:
    """Put a name and entries in place of those of this revision; with ``revision`` None, of
    whatever revision the list is at. None, and nothing changed, when the list is not at this
    revision any more, or is not there. An entry that stays keeps the time it was added at, and
    its mark where the new one states none. Raises :class:`NameTaken`."""
    held = get_list(conn, list_id)
    if held is None or (revision is not None and held.revision != revision):
        return None
    try:
        conn.execute(
            "UPDATE watchlist SET name = ?, revision = revision + 1, updated_at_us = ? "
            "WHERE id = ?",
            (name, to_micros(at), list_id),
        )
    except sqlite3.IntegrityError as e:
        if not _of_the_name(e):
            raise
        raise NameTaken from None
    conn.execute("DELETE FROM watchlist_entry WHERE watchlist = ?", (list_id,))
    _write_entries(conn, list_id, entries, {e.symbol: e for e in held.entries}, at)
    return get_list(conn, list_id)


def _of_the_name(error: sqlite3.IntegrityError) -> bool:
    """Whether a row was refused for its name alone: a wrong source or id is an error."""
    return "UNIQUE" in str(error) and "watchlist.name" in str(error)


def _write_entries(
    conn: sqlite3.Connection,
    list_id: str,
    entries: Sequence[Entry],
    held: dict[str, EntryRow],
    at: datetime,
) -> None:
    rows = []
    for position, entry in enumerate(entries):
        before = held.get(entry.symbol)
        mark = entry.collect_open_interest
        if mark is None:
            mark = before is not None and before.collect_open_interest
        added = at if before is None else before.added_at
        rows.append((list_id, entry.symbol, position, entry.kind, int(mark), to_micros(added)))
    conn.executemany(
        "INSERT INTO watchlist_entry (watchlist, symbol, position, kind, collect_open_interest, "
        "added_at_us) VALUES (?, ?, ?, ?, ?, ?)",
        rows,
    )


def put_copy(
    conn: sqlite3.Connection,
    list_id: str,
    source: str,
    name: str,
    entries: Sequence[Entry],
    at: datetime,
    *,
    replace: bool,
    most: int,
) -> ListRow | None:
    """What a copy of a list from elsewhere ends with, in one transaction. Where the source has
    no list of this name: a new one under ``list_id``; None where it has ``most`` lists
    already. Where it has one: with ``replace`` the entries are put in place of its own, at
    whatever revision it is; without it nothing is written. Raises :class:`NameTaken` then."""
    held = find_list(conn, source, name)
    if held is None:
        return add_list(conn, list_id, source, name, entries, at, most=most)
    if not replace:
        raise NameTaken
    return replace_list(conn, held.id, None, name, entries, at)


def delete_list(conn: sqlite3.Connection, list_id: str) -> bool:
    """Whether there was one. Its entries go with it, and the lists after it move up."""
    row = conn.execute("SELECT source, position FROM watchlist WHERE id = ?", (list_id,)).fetchone()
    if row is None:
        return False
    conn.execute("DELETE FROM watchlist WHERE id = ?", (list_id,))
    conn.execute(
        "UPDATE watchlist SET position = position - 1 WHERE source = ? AND position > ?", row
    )
    return True


def order_lists(conn: sqlite3.Connection, source: str, ids: Sequence[str]) -> bool:
    """Put the lists of a source into this order. False, and nothing changed, unless ``ids``
    are exactly the lists, each once."""
    held = [row[0] for row in conn.execute("SELECT id FROM watchlist WHERE source = ?", (source,))]
    if len(ids) != len(held) or set(ids) != set(held):
        return False
    conn.executemany(
        "UPDATE watchlist SET position = ? WHERE id = ?",
        [(position, list_id) for position, list_id in enumerate(ids)],
    )
    return True


def count_lists(conn: sqlite3.Connection, source: str) -> int:
    return conn.execute("SELECT count(*) FROM watchlist WHERE source = ?", (source,)).fetchone()[0]


def own_symbols(conn: sqlite3.Connection, source: str) -> list[OwnRow]:
    """Every entry of every list of a source, in the order of the lists and of their entries."""
    rows = conn.execute(
        "SELECT e.symbol, e.kind, w.id, w.name FROM watchlist_entry e "
        "JOIN watchlist w ON w.id = e.watchlist WHERE w.source = ? "
        "ORDER BY w.position, w.id, e.position",
        (source,),
    )
    return [OwnRow(*row) for row in rows]


# ---------------------------------------------------------------------- the symbols seen


def see_symbol(
    conn: sqlite3.Connection,
    source: str,
    symbol: str,
    kind: str,
    fund: bool | None,
    name: str,
    at: datetime,
) -> None:
    """The symbol was seen now: a new row, or the row of before with what is said of it now."""
    conn.execute(
        "INSERT INTO symbol_seen (source, symbol, kind, fund, name, first_seen_at_us, "
        "last_seen_at_us) VALUES (?, ?, ?, ?, ?, ?, ?) "
        "ON CONFLICT (source, symbol) DO UPDATE SET kind = excluded.kind, fund = excluded.fund, "
        "name = excluded.name, last_seen_at_us = excluded.last_seen_at_us",
        (source, symbol, kind, None if fund is None else int(fund), name, *(to_micros(at),) * 2),
    )


_SEEN = "symbol, kind, fund, name, first_seen_at_us, last_seen_at_us"


def _seen(row: tuple[str, str, int | None, str, int, int]) -> SeenRow:
    fund = None if row[2] is None else bool(row[2])
    return SeenRow(row[0], row[1], fund, row[3], from_micros(row[4]), from_micros(row[5]))


def get_seen(conn: sqlite3.Connection, source: str, symbol: str) -> SeenRow | None:
    row = conn.execute(
        f"SELECT {_SEEN} FROM symbol_seen WHERE source = ? AND symbol = ?", (source, symbol)
    ).fetchone()
    return None if row is None else _seen(row)


def list_seen(conn: sqlite3.Connection, source: str) -> list[SeenRow]:
    """The symbols seen of a source, the one seen last first."""
    rows = conn.execute(
        f"SELECT {_SEEN} FROM symbol_seen WHERE source = ? ORDER BY last_seen_at_us DESC, symbol",
        (source,),
    )
    return [_seen(row) for row in rows]
