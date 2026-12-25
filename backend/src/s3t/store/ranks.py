"""The broker's IV rank by day (VOL-09; WP-1.8H): one row a symbol and a day, and one row a
daily read. What the rows mean and when one is written is in ``s3t.analysis.ranks``.

Every row has the mark of the broker its data came from (live, fake, replay), as a ticket has.
"""

import sqlite3
from collections.abc import Callable, Iterable
from contextlib import closing
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from s3t.instants import from_micros, to_micros
from s3t.store.backup import BUSY_MS

TABLE = "broker_iv_rank"


@dataclass(frozen=True)
class RankRow:
    symbol: str
    day: date
    """The New York date of ``ranked_at``: the day the figure is of."""
    rank: float
    """The broker's IV rank as the application holds it: 0 at the low of the year and 100 at
    its high, and it can lie below 0 and above 100."""
    ranked_at: datetime
    """UTC. The broker's own stamp of the rank."""
    iv_index: float | None
    """The broker's IV index in the same document: a fraction per year."""
    iv_at: datetime | None
    """UTC. The broker's stamp of its IV figures in the same document."""
    read_at: datetime
    """UTC. When the document was read."""


@dataclass(frozen=True)
class ReadRow:
    """A daily read that was made."""

    day: date
    """The New York day whose read it is."""
    read_at: datetime
    """UTC. When its last part ended."""
    symbols: int
    """How many symbols it asked for."""
    answered: int
    """How many of them came with a rank and its stamp."""
    kept: int
    """How many rows it wrote."""
    complete: bool
    """False while a part of it failed and is tried again."""


def put_ranks(conn: sqlite3.Connection, source: str, rows: Iterable[RankRow]) -> int:
    """Keep these figures: a new row for a day that has none, and in place of the day's row
    where the stamp is later. The same stamp and an earlier one write nothing. How many rows
    were written."""
    before = conn.total_changes
    conn.executemany(
        "INSERT INTO broker_iv_rank (source, symbol, day, rank, ranked_at_us, iv_index, "
        "iv_at_us, read_at_us) VALUES (?, ?, ?, ?, ?, ?, ?, ?) "
        "ON CONFLICT (source, symbol, day) DO UPDATE SET rank = excluded.rank, "
        "ranked_at_us = excluded.ranked_at_us, iv_index = excluded.iv_index, "
        "iv_at_us = excluded.iv_at_us, read_at_us = excluded.read_at_us "
        "WHERE excluded.ranked_at_us > broker_iv_rank.ranked_at_us",
        [
            (
                source,
                row.symbol,
                row.day.isoformat(),
                row.rank,
                to_micros(row.ranked_at),
                row.iv_index,
                None if row.iv_at is None else to_micros(row.iv_at),
                to_micros(row.read_at),
            )
            for row in rows
        ],
    )
    return conn.total_changes - before


def list_ranks(
    conn: sqlite3.Connection,
    source: str,
    symbol: str | None = None,
    *,
    first: date | None = None,
    last: date | None = None,
) -> list[RankRow]:
    """The figures of a source by day and symbol: of one symbol, and from a day to a day, where
    they are given."""
    rows = conn.execute(
        "SELECT symbol, day, rank, ranked_at_us, iv_index, iv_at_us, read_at_us "
        "FROM broker_iv_rank WHERE source = ? AND (? IS NULL OR symbol = ?) "
        "AND day >= ? AND day <= ? ORDER BY day, symbol",
        (
            source,
            symbol,
            symbol,
            "" if first is None else first.isoformat(),
            "9999-99-99" if last is None else last.isoformat(),
        ),
    )
    return [
        RankRow(
            s,
            date.fromisoformat(day),
            rank,
            from_micros(ranked),
            index,
            None if iv_at is None else from_micros(iv_at),
            from_micros(read),
        )
        for s, day, rank, ranked, index, iv_at, read in rows
    ]


def put_read(conn: sqlite3.Connection, source: str, row: ReadRow) -> None:
    """The read of a day as it stands now, in place of what was written of it."""
    conn.execute(
        "INSERT INTO broker_iv_rank_read (source, day, read_at_us, symbols, answered, kept, "
        "complete) VALUES (?, ?, ?, ?, ?, ?, ?) "
        "ON CONFLICT (source, day) DO UPDATE SET read_at_us = excluded.read_at_us, "
        "symbols = excluded.symbols, answered = excluded.answered, kept = excluded.kept, "
        "complete = excluded.complete",
        (
            source,
            row.day.isoformat(),
            to_micros(row.read_at),
            row.symbols,
            row.answered,
            row.kept,
            int(row.complete),
        ),
    )


_READ = "day, read_at_us, symbols, answered, kept, complete"


def _read(row: tuple[str, int, int, int, int, int]) -> ReadRow:
    day, at, symbols, answered, kept, complete = row
    return ReadRow(
        date.fromisoformat(day), from_micros(at), symbols, answered, kept, bool(complete)
    )


def get_read(conn: sqlite3.Connection, source: str, day: date) -> ReadRow | None:
    row = conn.execute(
        f"SELECT {_READ} FROM broker_iv_rank_read WHERE source = ? AND day = ?",
        (source, day.isoformat()),
    ).fetchone()
    return None if row is None else _read(row)


def list_reads(conn: sqlite3.Connection, source: str) -> list[ReadRow]:
    """The reads of a source, by day."""
    rows = conn.execute(
        f"SELECT {_READ} FROM broker_iv_rank_read WHERE source = ? ORDER BY day", (source,)
    )
    return [_read(row) for row in rows]


def keep_read(conn: sqlite3.Connection, source: str, read: ReadRow) -> date | None:
    """Write the read of a day. Gives the day of the read before it, where there is one."""
    row = conn.execute(
        "SELECT max(day) FROM broker_iv_rank_read WHERE source = ? AND day < ?",
        (source, read.day.isoformat()),
    ).fetchone()
    put_read(conn, source, read)
    return None if row[0] is None else date.fromisoformat(row[0])


def look[T](state_file: Path, fn: Callable[[sqlite3.Connection], T]) -> T | None:
    """Run ``fn`` on a state file that this process does not own, as a tool does beside a
    running backend: read-only, and nothing is migrated. None where the file has no record
    yet (a schema of before 0006). Raises ``OSError`` for a file that cannot be read."""
    try:
        with closing(sqlite3.connect(f"{state_file.resolve().as_uri()}?mode=ro", uri=True)) as conn:
            conn.execute(f"PRAGMA busy_timeout={BUSY_MS}")
            known = conn.execute(
                "SELECT count(*) FROM sqlite_schema WHERE type = 'table' AND name = ?", (TABLE,)
            ).fetchone()[0]
            return fn(conn) if known else None
    except sqlite3.Error as e:
        raise OSError(f"the state file cannot be read: {e}") from None
