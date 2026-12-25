"""What is kept of the broker's IV rank by day (VOL-09; WP-1.8H), read from the state file.

    uv run python tools/rank_days.py [--config PATH] [--source live] [--symbol SPY]

It reads the configuration and the state file it names, also while the backend runs. No broker,
and nothing is written. Without ``--symbol`` it prints counts and times only: the reads that
were made, the rows of each day, the New York times of the broker's stamps, and the trading days
without a read. No symbol is printed: that a symbol is in a list is the person's. With
``--symbol`` it prints the figures kept of that one symbol.

The record itself is written by the running backend (``s3t.analysis.ranks``).
"""

import argparse
import sys
from collections import Counter
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from s3t.analysis.ranks import holes
from s3t.config import ConfigError, load_config
from s3t.refdata.calendar import ExchangeCalendar, load_calendar
from s3t.store.ranks import RankRow, ReadRow, list_ranks, list_reads, look

NY = ZoneInfo("America/New_York")


def trading_days(calendar: ExchangeCalendar, first: date, last: date) -> tuple[date, ...]:
    """Those of the calendar, as far as it knows the days."""
    if first > last or not (calendar.covers(first) and calendar.covers(last)):
        return ()
    return calendar.trading_days(first, last)


def summary(
    rows: list[RankRow], reads: list[ReadRow], source: str, calendar: ExchangeCalendar
) -> list[str]:
    """The lines of the record of a source: counts and times, no symbol and no figure."""
    days = sorted({row.day for row in rows} | {read.day for read in reads})
    symbols = {row.symbol for row in rows}
    lines = [
        f"the broker's IV rank by day, source {source}: {len(rows)} rows of {len(symbols)} "
        f"symbols on {len({row.day for row in rows})} days; {len(reads)} daily reads"
    ]
    if not days:
        return lines
    by_day = {read.day: read for read in reads}
    lines.append(
        "day         rows  stamps, New York    the day's read: at, symbols, with a rank, written"
    )
    for day in days:
        stamps = sorted(row.ranked_at.astimezone(NY) for row in rows if row.day == day)
        span = f"{stamps[0]:%H:%M} to {stamps[-1]:%H:%M}" if stamps else "-"
        read = by_day.get(day)
        if read is None:
            made = "no read"
        else:
            at = read.read_at.astimezone(NY)
            made = f"{at:%Y-%m-%d %H:%M}, {read.symbols}, {read.answered}, {read.kept}"
            made += "" if read.complete else ", not complete"
        lines.append(f"{day.isoformat()}  {len(stamps):4d}  {span:18s}  {made}")
    read_days = [read.day for read in reads]
    if read_days:
        missed = holes(read_days, trading_days(calendar, min(read_days), max(read_days)))
        lines.append(
            "trading days without a read, between the first and the last: "
            + (", ".join(day.isoformat() for day in missed) or "none")
        )
    with_holes = 0
    for symbol in symbols:
        kept = [row.day for row in rows if row.symbol == symbol]
        with_holes += bool(holes(kept, trading_days(calendar, min(kept), max(kept))))
    lines.append(f"symbols with a hole between their first and last day: {with_holes}")
    hours = Counter(row.ranked_at.astimezone(NY).hour for row in rows)
    lines.append(
        "stamps by the hour of New York: "
        + ", ".join(f"{hour:02d}h {count}" for hour, count in sorted(hours.items()))
    )
    return lines


def series(rows: list[RankRow], source: str, symbol: str) -> list[str]:
    """The figures kept of one symbol."""
    lines = [f"the broker's IV rank of {symbol}, source {source}: {len(rows)} days"]
    if rows:
        lines.append(
            "day         rank     stamped, New York  IV index  its stamp, New York  read, New York"
        )
    for row in rows:
        index = "-" if row.iv_index is None else f"{row.iv_index:.4f}"
        iv_at = "-" if row.iv_at is None else f"{row.iv_at.astimezone(NY):%Y-%m-%d %H:%M}"
        lines.append(
            f"{row.day.isoformat()}  {row.rank:7.2f}  {row.ranked_at.astimezone(NY):%Y-%m-%d %H:%M}"
            f"   {index:8s}  {iv_at:19s}  {row.read_at.astimezone(NY):%Y-%m-%d %H:%M}"
        )
    return lines


def report(
    state_file: Path, source: str, symbol: str | None, calendar: ExchangeCalendar
) -> list[str]:
    """Raises ``OSError`` for a file that cannot be read."""
    found = look(
        state_file, lambda conn: (list_ranks(conn, source, symbol), list_reads(conn, source))
    )
    if found is None:
        return ["the state file has no record yet: the backend adds it at its next start"]
    rows, reads = found
    if symbol is not None:
        return series(rows, source, symbol)
    return summary(rows, reads, source, calendar)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="What is kept of the broker's IV rank by day.")
    parser.add_argument("--config", type=Path, help="the configuration file")
    parser.add_argument(
        "--source", choices=("live", "fake", "replay"), help="default: the configured one"
    )
    parser.add_argument("--symbol", help="print the figures of this symbol")
    args = parser.parse_args(argv)
    try:
        config = load_config(args.config)
        if not config.paths.state_file.is_file():
            print("there is no state file yet", file=sys.stderr)
            return 1
        calendar = load_calendar(datetime.now(NY).date(), config.calendar.closures)
        source = args.source or config.broker.source
        lines = report(config.paths.state_file, source, args.symbol, calendar)
    except (ConfigError, OSError) as e:
        print(e, file=sys.stderr)
        return 1
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main())
