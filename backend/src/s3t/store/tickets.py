"""The working tickets and their saved copies (STO-05). What they mean is in
``s3t.analysis.ticket``; here a body and a snapshot are JSON that is kept as it was given.

Every row has the mark of the broker its data came from (live, fake, replay; decided 2026-11-28).
A function that reads by id returns the row whatever its mark, so that the caller can say that a
ticket is of another source; the lists take the source.
"""

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from s3t.instants import from_micros, to_micros


@dataclass(frozen=True)
class TicketRow:
    id: str
    source: str
    underlying: str
    revision: int
    body: dict[str, Any]
    created_at: datetime
    """UTC."""
    updated_at: datetime
    """UTC."""


@dataclass(frozen=True)
class SavedRow:
    id: str
    source: str
    underlying: str
    name: str
    body: dict[str, Any]
    snapshot: dict[str, Any] | None
    """None in a list, which leaves the snapshots out."""
    saved_at: datetime
    """UTC."""


_TICKET = "id, source, underlying, revision, body, created_at_us, updated_at_us"


def _text(value: dict[str, Any]) -> str:
    # A number that is not finite is refused: JSON has none, and SQLite's check would pass it.
    return json.dumps(value, allow_nan=False, separators=(",", ":"))


def _ticket(row: tuple[Any, ...]) -> TicketRow:
    return TicketRow(
        row[0], row[1], row[2], row[3], json.loads(row[4]), from_micros(row[5]), from_micros(row[6])
    )


def add_ticket(
    conn: sqlite3.Connection,
    ticket_id: str,
    source: str,
    underlying: str,
    body: dict[str, Any],
    at: datetime,
) -> TicketRow:
    """A new working ticket, at revision 1."""
    conn.execute(
        f"INSERT INTO ticket ({_TICKET}) VALUES (?, ?, ?, 1, ?, ?, ?)",
        (ticket_id, source, underlying, _text(body), to_micros(at), to_micros(at)),
    )
    found = get_ticket(conn, ticket_id)
    assert found is not None
    return found


def get_ticket(conn: sqlite3.Connection, ticket_id: str) -> TicketRow | None:
    row = conn.execute(f"SELECT {_TICKET} FROM ticket WHERE id = ?", (ticket_id,)).fetchone()
    return None if row is None else _ticket(row)


def replace_ticket(
    conn: sqlite3.Connection, ticket_id: str, revision: int, body: dict[str, Any], at: datetime
) -> TicketRow | None:
    """Put a new body in place of the one of this revision. None, and nothing changed, when the
    ticket is not at this revision any more, or is not there."""
    changed = conn.execute(
        "UPDATE ticket SET body = ?, revision = revision + 1, updated_at_us = ? "
        "WHERE id = ? AND revision = ?",
        (_text(body), to_micros(at), ticket_id, revision),
    )
    return get_ticket(conn, ticket_id) if changed.rowcount == 1 else None


def delete_ticket(conn: sqlite3.Connection, ticket_id: str) -> bool:
    """Whether there was one."""
    return conn.execute("DELETE FROM ticket WHERE id = ?", (ticket_id,)).rowcount > 0


def list_tickets(conn: sqlite3.Connection, source: str, underlying: str) -> list[TicketRow]:
    """The working tickets of an underlying, the one changed last first."""
    rows = conn.execute(
        f"SELECT {_TICKET} FROM ticket WHERE source = ? AND underlying = ? "
        "ORDER BY updated_at_us DESC, id",
        (source, underlying),
    )
    return [_ticket(row) for row in rows]


def count_tickets(conn: sqlite3.Connection) -> tuple[int, int]:
    """How many working tickets and saved copies there are, of every source."""
    working = conn.execute("SELECT count(*) FROM ticket").fetchone()[0]
    saved = conn.execute("SELECT count(*) FROM saved_ticket").fetchone()[0]
    return working, saved


def save_ticket(
    conn: sqlite3.Connection,
    saved_id: str,
    source: str,
    underlying: str,
    name: str,
    body: dict[str, Any],
    snapshot: dict[str, Any],
    at: datetime,
) -> SavedRow:
    """Keep a copy under its name. A copy of the same name, underlying and source is replaced
    and keeps its id; ``saved_id`` is the id of a new one."""
    conn.execute(
        "INSERT INTO saved_ticket (id, source, underlying, name, body, snapshot, saved_at_us) "
        "VALUES (?, ?, ?, ?, ?, ?, ?) "
        "ON CONFLICT (source, underlying, name) DO UPDATE SET body = excluded.body, "
        "snapshot = excluded.snapshot, saved_at_us = excluded.saved_at_us",
        (saved_id, source, underlying, name, _text(body), _text(snapshot), to_micros(at)),
    )
    row = conn.execute(
        "SELECT id FROM saved_ticket WHERE source = ? AND underlying = ? AND name = ?",
        (source, underlying, name),
    ).fetchone()
    found = get_saved(conn, row[0])
    assert found is not None
    return found


def get_saved(conn: sqlite3.Connection, saved_id: str) -> SavedRow | None:
    row = conn.execute(
        "SELECT id, source, underlying, name, body, snapshot, saved_at_us FROM saved_ticket "
        "WHERE id = ?",
        (saved_id,),
    ).fetchone()
    if row is None:
        return None
    return SavedRow(
        row[0], row[1], row[2], row[3], json.loads(row[4]), json.loads(row[5]), from_micros(row[6])
    )


def list_saved(conn: sqlite3.Connection, source: str, underlying: str) -> list[SavedRow]:
    """The saved copies of an underlying without their snapshots, the newest first."""
    rows = conn.execute(
        "SELECT id, source, underlying, name, body, saved_at_us FROM saved_ticket "
        "WHERE source = ? AND underlying = ? ORDER BY saved_at_us DESC, id",
        (source, underlying),
    )
    return [
        SavedRow(r[0], r[1], r[2], r[3], json.loads(r[4]), None, from_micros(r[5])) for r in rows
    ]


def delete_saved(conn: sqlite3.Connection, saved_id: str) -> bool:
    """Whether there was one."""
    return conn.execute("DELETE FROM saved_ticket WHERE id = ?", (saved_id,)).rowcount > 0
