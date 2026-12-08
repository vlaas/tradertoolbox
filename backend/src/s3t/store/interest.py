"""The open interest that was collected (SUB-06): one row per contract, its latest value with
the day it is of. What the rows mean and when one is collected again is in
``s3t.analysis.interest``.

Every row has the mark of the broker its data came from (live, fake, replay), as a ticket has.
"""

import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime

from s3t.instants import from_micros, to_micros


@dataclass(frozen=True)
class InterestRow:
    contract: str
    """The name the stream gives the contract."""
    day: date
    """The trading day whose figure the value is (since 2026-12-08 never later than the trading
    day of the last turn of the figure before ``collected_at``: ``s3t.analysis.interest``)."""
    value: float
    collected_at: datetime
    """UTC."""


def put_interest(conn: sqlite3.Connection, source: str, rows: Iterable[InterestRow]) -> int:
    """Write these values in place of what is kept of their contracts. How many were written."""
    written = conn.executemany(
        "INSERT INTO open_interest (source, contract, day, value, collected_at_us) "
        "VALUES (?, ?, ?, ?, ?) "
        "ON CONFLICT (source, contract) DO UPDATE SET "
        "day = excluded.day, value = excluded.value, collected_at_us = excluded.collected_at_us",
        [
            (source, row.contract, row.day.isoformat(), row.value, to_micros(row.collected_at))
            for row in rows
        ],
    )
    return written.rowcount


def list_interest(conn: sqlite3.Connection, source: str) -> list[InterestRow]:
    rows = conn.execute(
        "SELECT contract, day, value, collected_at_us FROM open_interest WHERE source = ? "
        "ORDER BY contract",
        (source,),
    )
    return [InterestRow(c, date.fromisoformat(d), v, from_micros(at)) for c, d, v, at in rows]


def drop_interest_older(
    conn: sqlite3.Connection, source: str, since: datetime, latest: date | None
) -> int:
    """Delete the values that were collected before an instant, and those of a day before
    ``latest``: the day whose figures are the day's now (until 2026-12-08, the latest day that a
    summary stated). How many went."""
    gone = conn.execute(
        "DELETE FROM open_interest WHERE source = ? AND (collected_at_us < ? OR day < ?)",
        (source, to_micros(since), "" if latest is None else latest.isoformat()),
    )
    return gone.rowcount


def keep_interest(
    conn: sqlite3.Connection,
    source: str,
    rows: Iterable[InterestRow],
    since: datetime,
    latest: date | None,
) -> None:
    """What a sweep ends with, in one transaction: its values written, the old ones dropped."""
    put_interest(conn, source, rows)
    drop_interest_older(conn, source, since, latest)
