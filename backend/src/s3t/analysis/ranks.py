"""The broker's IV rank kept by day (VOL-09; WP-1.8H).

Decided 2026-12-25 (owner; requirements, section 3, "WP-1.8H"). The broker gives no series of
its IV rank: the API's stream does not carry it, and the metrics document states the rank of
now, with a stamp (note B, addendum of 2026-12-25). The rank of a day that nobody kept is lost.
So the backend keeps it, from now on, and nothing shows it before R3.

**Which symbols.** The quoted entries of every own list of the source the backend runs on, each
symbol once (``s3t.analysis.symbols.QUOTED``: a stock, an ETF, an index). No future: the broker
has no metrics of one. No symbol of a ticket or of a chain that is on no list.

**The read.** Once a day, by itself, at ``[rank] read_at`` New York (16:45) on the time of the
data, on every calendar day: what the broker's rank does on a closed day is not known, and a
read that brings the stamp that is kept writes nothing. It asks :meth:`Metrics.many` for 50
symbols a call, one call at a time, with ``pause_s`` between two calls. So a read of a symbol
that is under way, for a list that is shown or for a chain, is waited for and not asked again;
a record that is held and not due costs no request; and the read leaves the burst of the REST
rate to a chain that a person opens. Whether a window shows a list changes nothing of what is
kept: only how many records are held already.

A read is **owed** when the latest ``read_at`` that has passed has no complete row among the
reads. So a backend that was not running at that time reads at its next start, once, and a
restart after a read asks nothing. A part of the read that failed is tried again after
``retry_s``, doubled with every try that fails up to :data:`LONGEST_RETRY_S`, until the next
day's read begins; the parts that were read are not asked again.

**The day of a figure** is the New York date of the broker's own stamp of the rank
(:func:`day_of`), never the day of the read. On 2026-12-24 the IV figures of 67 of 70 documents
were two sessions old; a figure that is read late is still of its own day. A later stamp of the
same day takes the row's place, so the row of a day is the last figure of it that was read; the
same stamp and an earlier one write nothing. A record without a rank, or without the rank's
stamp, is no row: its day cannot be told. The rank is kept as the application holds it, also
below 0 and above 100. The IV index and the stamp of the IV figures of the same document are
kept beside it: the two stamps can lie sessions apart.

**A day without a read** has no row, and nothing is filled in, carried on or interpolated. The
broker's document keeps its last figure until the broker renews it, so the read at the next
start keeps a missed day under its own day where it comes before that renewal. After it the day
is a **hole**: a trading day between a symbol's first and last row that has none
(:func:`holes`). The row of each read tells a day on which the backend did not read from a
symbol without a figure.

**One case that the read does not see** (checked 2026-12-25). :meth:`Metrics.many` gives a
symbol whose record of the day is held for the dividends, and whose latest record was never
asked, that first record of the day without a request. In the application nothing reads the
one without the other: the chain service asks for the latest record of every underlying it
opens, and only it takes a watch on the surface. The tools that watch a surface themselves
(``tools/surface_record.py`` and the studies) run a backend of their own.

**No read on a replay:** a recording is a stretch of the past, played again. The fake is read as
the live broker is, and every row has the mark of its source.

**The name of a list is the person's, and so is the fact that a symbol is in one:** no log line
of this module holds a name or a symbol, as in ``s3t.analysis.watchlists``.
"""

import asyncio
import logging
import math
from collections.abc import Awaitable, Callable, Collection, Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from s3t.analysis.symbols import QUOTED
from s3t.broker.interface import MarketMetrics
from s3t.config import RankConfig
from s3t.refdata.calendar import ExchangeCalendar
from s3t.refdata.metrics import MANY, Metrics
from s3t.store.ranks import RankRow, ReadRow, get_read, keep_read, list_ranks, put_ranks
from s3t.store.state import StateStore
from s3t.store.watchlists import own_symbols

NY = ZoneInfo("America/New_York")
LONGEST_RETRY_S = 1800.0
"""The longest wait before a part of a read that failed is tried again."""
LONGEST_SLEEP_S = 600.0
"""The longest sleep of the task between two looks at the clock."""

LOG = logging.getLogger(__name__)

type Sleep = Callable[[float], Awaitable[None]]


@dataclass(frozen=True)
class RankStatus:
    """Where the read stands. Not on the wire: for the log and the tests."""

    day: date | None
    """The New York day whose read was looked at last."""
    complete: bool
    """Whether that read is made in full."""
    symbols: int
    answered: int
    kept: int
    again_at: datetime | None
    """UTC. When the parts that failed are tried again."""


def day_of(stamp: datetime) -> date:
    """The day a figure is of: the New York date of the broker's stamp."""
    return stamp.astimezone(NY).date()


def row_of(record: MarketMetrics | None, read_at: datetime) -> RankRow | None:
    """The row of a metrics record; None where it states no rank or no stamp of the rank."""
    if record is None:
        return None
    rank, stamp = record.broker_iv_rank, record.broker_iv_rank_updated_at
    if rank is None or stamp is None or not math.isfinite(rank):
        return None
    index = record.iv_index
    if index is not None and not math.isfinite(index):
        index = None
    return RankRow(record.symbol, day_of(stamp), rank, stamp, index, record.iv_updated_at, read_at)


def holes(kept: Collection[date], trading_days: Iterable[date]) -> tuple[date, ...]:
    """The trading days between the first and the last day kept that have no row. A day
    before the first is none: the symbol was not followed then."""
    if not kept:
        return ()
    first, last, held = min(kept), max(kept), set(kept)
    return tuple(day for day in trading_days if first < day < last and day not in held)


class RankRecord:
    def __init__(
        self,
        settings: RankConfig,
        *,
        source: str,
        store: StateStore,
        metrics: Metrics,
        now: Callable[[], datetime],
        sleep: Sleep = asyncio.sleep,
        calendar: ExchangeCalendar | None = None,
    ) -> None:
        """``now`` is the time of the data. ``calendar`` counts the trading days without a read
        for the log; without it they are not counted."""
        self._settings, self._source, self._store, self._metrics = settings, source, store, metrics
        self._now, self._sleep, self._calendar = now, sleep, calendar
        self._day: date | None = None
        self._complete = False
        self._left: list[tuple[str, ...]] | None = None
        """The parts of the day's read that are still to be read; None before its first try."""
        self._symbols = self._answered = self._kept = 0
        self._wait = settings.retry_s
        self._again_at: datetime | None = None
        self._task: asyncio.Task[None] | None = None

    def __repr__(self) -> str:
        return f"RankRecord({self._day}, {'complete' if self._complete else 'owed'})"

    def status(self) -> RankStatus:
        return RankStatus(
            self._day, self._complete, self._symbols, self._answered, self._kept, self._again_at
        )

    def start(self) -> None:
        """Make the daily reads, in a task of its own. Does nothing when they are switched off,
        and on a replay."""
        if self._settings.daily_read and self._source != "replay" and self._task is None:
            self._task = asyncio.create_task(self._run(), name="rank-record")

    async def aclose(self) -> None:
        if self._task is not None:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
            self._task = None

    async def of(
        self, symbol: str, *, first: date | None = None, last: date | None = None
    ) -> list[RankRow]:
        """The figures kept of a symbol, by day."""
        source = self._source
        return await self._store.read(
            lambda conn: list_ranks(conn, source, symbol, first=first, last=last)
        )

    async def _run(self) -> None:
        while True:
            try:
                wait = await self.step()
            except Exception:
                # The state file or a fault of this module: the next look tries again.
                LOG.exception("the broker's IV rank: a read ended in an error")
                wait = self._settings.retry_s
            await self._sleep(wait)

    # ------------------------------------------------------------------ one look

    async def step(self) -> float:
        """Look whether a read is owed, and make it. The seconds until the next look."""
        now = self._now()
        day = self._owed(now)
        if day != self._day:
            source = self._source
            row = await self._store.read(lambda conn: get_read(conn, source, day))
            self._day, self._left, self._again_at = day, None, None
            self._complete = row is not None and row.complete
            self._wait = self._settings.retry_s
            self._symbols = self._answered = self._kept = 0
        if not self._complete and (self._again_at is None or now >= self._again_at):
            await self._read(day)
        return self._until_next(self._now())

    def _at(self, day: date) -> datetime:
        return datetime.combine(day, self._settings.read_at, tzinfo=NY)

    def _owed(self, now: datetime) -> date:
        """The New York day of the latest read time that has passed."""
        today = now.astimezone(NY).date()
        return today if now >= self._at(today) else today - timedelta(days=1)

    def _until_next(self, now: datetime) -> float:
        assert self._day is not None
        until = self._at(self._day + timedelta(days=1))
        if not self._complete and self._again_at is not None:
            until = min(until, self._again_at)
        return min(max((until - now).total_seconds(), 1.0), LONGEST_SLEEP_S)

    async def _read(self, day: date) -> None:
        """Read what is left of the day's read: at the first try every symbol, after it the
        parts that failed."""
        source = self._source
        first = self._left is None
        if self._left is None:
            listed = await self._store.read(lambda conn: own_symbols(conn, source))
            # The quoted entries, each symbol once, in the order of the lists.
            symbols = list(dict.fromkeys(row.symbol for row in listed if row.kind in QUOTED))
            self._left = [tuple(symbols[i : i + MANY]) for i in range(0, len(symbols), MANY)]
            self._symbols = len(symbols)
        failed: list[tuple[str, ...]] = []
        for n, part in enumerate(self._left):
            if n:
                await self._sleep(self._settings.pause_s)
            found, wrong = await self._metrics.many(part)
            at = self._now()
            rows = [row for record in found.values() if (row := row_of(record, at)) is not None]
            self._answered += len(rows)
            if rows:
                self._kept += await self._store.write(
                    lambda conn, rows=rows: put_ranks(conn, source, rows)
                )
            if wrong:
                failed.append(part)
        now = self._now()
        self._left, self._complete = failed, not failed
        if failed:
            self._again_at = now + timedelta(seconds=self._wait)
            self._wait = min(2 * self._wait, LONGEST_RETRY_S)
        else:
            self._again_at = None
        read = ReadRow(day, now, self._symbols, self._answered, self._kept, self._complete)
        before = await self._store.write(lambda conn: keep_read(conn, source, read))
        self._say(read, before if first else None, len(failed))

    def _say(self, read: ReadRow, before: date | None, failed: int) -> None:
        """One line a try: counts, and never a symbol."""
        text = "the broker's IV rank: the read of %s, %d symbols, %d with a rank, %d rows written"
        args: list[object] = [read.day.isoformat(), read.symbols, read.answered, read.kept]
        missed = self._missed(before, read.day)
        if missed:
            text += "; %d trading days since the read before have no read"
            args.append(missed)
        if failed:
            assert self._again_at is not None
            wait = (self._again_at - read.read_at).total_seconds()
            text += "; %d requests failed and are tried again in %.0f s"
            LOG.warning(text, *args, failed, wait)
        else:
            LOG.info(text, *args)

    def _missed(self, before: date | None, day: date) -> int:
        """The trading days between the read before and this one, both left out."""
        calendar = self._calendar
        if before is None or calendar is None:
            return 0
        first, last = before + timedelta(days=1), day - timedelta(days=1)
        if first > last or not (calendar.covers(first) and calendar.covers(last)):
            return 0
        return len(calendar.trading_days(first, last))
