"""The market metrics of an underlying (REF-02, REF-03), and the broker's IV figures as it renews
them (WP-1.4).

**The record of the day** (:meth:`Metrics.of`). One read of a symbol serves every part that asks
for it: the dividend schedule (``s3t.refdata.dividends``) and the surface. New in WP-1.2
(2026-11-28); until then ``Dividends`` held the reads itself. The rule is the one of the
instruments (``s3t.market.registry``): a document is read once per New York day of ``data_time``,
callers at the same time share one call, and a read that fails is not kept. It stays the first
read of the day, so that everything built on the dividends has one view of the day.

**The latest record** (:meth:`Metrics.latest`, 2026-11-29, WP-1.4). The broker's IV of an
expiration and its IV index move through the day, and the platform's numbers are computed from
them, so a record of the morning is not good enough for them (the review of 2026-11-28).
Tastytrade renews the figures every 30 minutes in the regular session and not outside it
(40 stamps in the 173 documents that ``tt`` holds, at minutes 16 to 28 and 46 to 57, all between
11:00 and 16:00 New York; counted 2026-11-29). Seen live on 2026-11-30, for two symbols on one
day: each symbol keeps its own minute, also across a weekend, and a new document was served 85
seconds to under 4 minutes after its stamp.

The rule, with its settings in ``[metrics]`` (the slots: decided 2026-12-01, owner):

- **a slot** of a symbol is the stamp of its IV figures plus a whole number of periods. New
  figures are due again at their next slot plus a slack, and never sooner than the recheck time
  after they were read (so that old figures, read at night, are not asked for again in the same
  moment);
- a read that brings the same figures doubles the wait, from the recheck time up to the period,
  and no wait goes past the next slot plus the slack. So figures that are not renewed are read
  once a period, on the symbol's slot, and a backend that ran through the night asks at the
  first slot of the day. Until 2026-12-01 the wait alone counted: the reads of a night fell
  anywhere in the period, and the first renewal of a day was found up to a period late;
- **the short waits start again after a slot's read that brought the same figures, while the
  market is open.** One read at the slot plus 2 minutes can miss a document that is served up
  to 4 minutes after its stamp, and the next slot is a whole period away. While the market is
  closed nothing starts again: through a night there is one read a period;
- a record without a stamp is due every period;
- a read that fails keeps the record held and is tried again after the recheck time.

What it costs in the session: one read a period where the new document is served within the
slack, two where it comes later, and three in a period without a renewal (at the slot plus the
slack, then 5 and 15 minutes later).

The first read of the day is the day's record too: one call. Nothing here reads by itself: the
one who keeps a record asks :meth:`Metrics.current` and then :meth:`Metrics.latest` (the chain
service does, for an underlying with an open view).
"""

import asyncio
import logging
from collections.abc import Callable, Coroutine
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from s3t.broker.interface import Broker, BrokerError, MarketMetrics

_NY = ZoneInfo("America/New_York")
IV_PERIOD_S = 1800.0
IV_SLACK_S = 120.0
IV_RECHECK_S = 300.0

LOG = logging.getLogger(__name__)

type _Reading = asyncio.Future[MarketMetrics | None]


@dataclass(frozen=True)
class MetricsStatus:
    """For the health route (SEC-08)."""

    held: int
    """Symbols whose record of the day is held."""
    reads_again: int
    """Reads of a record that was due again, since the start."""
    renewed: int
    """Of them, reads that brought new figures."""
    failed: int
    """Of them, reads that failed; the record held stayed."""
    last_renewed_at: datetime | None
    """UTC, the time of the data of the last read that brought new figures."""


class Metrics:
    def __init__(
        self,
        broker: Broker,
        *,
        iv_period: float = IV_PERIOD_S,
        iv_slack: float = IV_SLACK_S,
        iv_recheck: float = IV_RECHECK_S,
        market_open: Callable[[datetime], bool] | None = None,
    ) -> None:
        """``market_open``: whether the broker renews its figures at an instant, which is the
        regular session. Without it the market counts as closed."""
        self._broker = broker
        self._market_open = market_open or _closed
        self._period = timedelta(seconds=iv_period)
        self._slack = timedelta(seconds=iv_slack)
        self._recheck = timedelta(seconds=min(iv_recheck, iv_period))
        self._held: dict[str, _Reading] = {}
        self._latest: dict[str, _Reading] = {}
        self._due: dict[str, datetime] = {}
        """From when on a latest record is read again: the time of the data."""
        self._wait: dict[str, timedelta] = {}
        """How long the next read waits if it brings the same figures again."""
        self._slot: dict[str, datetime] = {}
        """When the next slot was due, as the last read saw it. A read from then on is that
        slot's read."""
        self._day: date | None = None
        self._reads_again = self._renewed = self._failed = 0
        self._last_renewed_at: datetime | None = None

    def __repr__(self) -> str:
        return f"Metrics({len(self._held)} held)"

    def status(self) -> MetricsStatus:
        return MetricsStatus(
            held=len(self._held),
            reads_again=self._reads_again,
            renewed=self._renewed,
            failed=self._failed,
            last_renewed_at=self._last_renewed_at,
        )

    def _roll(self) -> None:
        today = self._broker.data_time().astimezone(_NY).date()
        if today != self._day:
            self._day = today
            self._held.clear()  # a read under way goes on for those who wait for it
            self._latest.clear()
            self._due.clear()
            self._wait.clear()
            self._slot.clear()

    async def of(self, symbol: str) -> MarketMetrics | None:
        """The metrics of a symbol as first read on this New York day; None when the broker has
        none for it (a future)."""
        self._roll()
        pending = self._held.get(symbol)
        if pending is None:
            pending = self._held[symbol] = asyncio.ensure_future(self._read(symbol))
            pending.add_done_callback(lambda done: _drop_a_failure(self._held, symbol, done))
        return await asyncio.shield(pending)  # one caller that gives up does not end the read

    async def latest(self, symbol: str) -> MarketMetrics | None:
        """The metrics of a symbol with the broker's IV figures as it renewed them last. The
        record held is given again, as the same object, when it is not due, when the read brought
        the same, and when the read failed."""
        self._roll()
        pending = self._latest.get(symbol)
        if pending is None:
            pending = self._hold(symbol, self._first(symbol))
        elif _read_done(pending) and self._is_due(symbol):
            pending = self._hold(symbol, self._again(symbol, pending.result()))
        return await asyncio.shield(pending)

    def current(self, symbol: str, held: MarketMetrics | None) -> bool:
        """Whether :meth:`latest` would give this record now, without a call. False when it is
        due again, when another one has taken its place, or when the day has changed: the one
        who keeps it asks again then."""
        pending = self._latest.get(symbol)
        if pending is None or not _read_done(pending) or pending.result() is not held:
            return False
        today = self._broker.data_time().astimezone(_NY).date()
        return today == self._day and not self._is_due(symbol)

    def _hold(self, symbol: str, reading: Coroutine[Any, Any, MarketMetrics | None]) -> _Reading:
        pending = self._latest[symbol] = asyncio.ensure_future(reading)
        pending.add_done_callback(lambda done: _drop_a_failure(self._latest, symbol, done))
        return pending

    def _is_due(self, symbol: str) -> bool:
        due = self._due.get(symbol)
        return due is not None and self._broker.data_time() >= due

    def _set_due(self, symbol: str, record: MarketMetrics | None, *, new: bool) -> None:
        """When the record is read again. ``new``: the read brought figures not seen before.
        The same figures again wait at most until the next slot of their stamp."""
        at = self._broker.data_time()
        stamp = None if record is None else record.iv_updated_at
        if stamp is None:
            self._due[symbol] = at + self._period
            return
        # The next slot with its slack: the first one after now.
        periods = max((at - stamp - self._slack) // self._period + 1, 1)
        slot = stamp + periods * self._period + self._slack
        if new:
            self._wait[symbol] = self._recheck
            self._due[symbol] = max(stamp + self._period + self._slack, at + self._recheck)
        else:
            wait = self._wait.get(symbol, self._recheck)
            if at >= self._slot.get(symbol, slot) and self._market_open(at):
                # A slot's read, and the figures are still the old ones: the new document may
                # be served some minutes after its stamp, so the short waits start again.
                wait = self._recheck
            self._due[symbol] = min(at + wait, slot)
            self._wait[symbol] = min(2 * wait, self._period)
        self._slot[symbol] = slot

    async def _first(self, symbol: str) -> MarketMetrics | None:
        record = await self.of(symbol)  # the day's read, shared
        self._set_due(symbol, record, new=True)
        return record

    async def _again(self, symbol: str, held: MarketMetrics | None) -> MarketMetrics | None:
        self._reads_again += 1
        try:
            record = await self._read(symbol)
        except BrokerError as e:
            self._failed += 1
            self._due[symbol] = self._broker.data_time() + self._recheck
            LOG.warning(
                "metrics: those of %s could not be read again (%s); the ones held stay", symbol, e
            )
            return held
        if record == held:
            self._set_due(symbol, held, new=False)
            return held
        old = None if held is None else held.iv_updated_at
        fresh = record is not None and record.iv_updated_at != old
        self._set_due(symbol, record, new=fresh or record is None or record.iv_updated_at is None)
        self._renewed += 1
        self._last_renewed_at = self._broker.data_time()
        return record

    async def _read(self, symbol: str) -> MarketMetrics | None:
        for metrics in await self._broker.market_metrics([symbol]):
            if metrics.symbol == symbol:
                return metrics
        return None


def _closed(instant: datetime) -> bool:
    return False


def _read_done(pending: _Reading) -> bool:
    """Whether a read is over and gave its record."""
    return pending.done() and not pending.cancelled() and pending.exception() is None


def _drop_a_failure(held: dict[str, _Reading], symbol: str, done: _Reading) -> None:
    failed = done.cancelled() or done.exception() is not None
    if failed and held.get(symbol) is done:
        del held[symbol]
