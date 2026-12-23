"""Open interest, collected once a day and kept (SUB-06; WP-1.5, part 2).

Decided 2026-12-04 (owner; requirements, section 3, "Open interest once a day"). The open
interest of a contract is one figure a day: it does not move in the session. So it is no
standing subscription. It is collected for an expiration when a view that shows it has that
expiration open for the first time that day, by a sweep, and then serves every view from here.

**The sweep** of an expiration asks the summary of each of its contracts that has no value of the
day, both sides, in batches of ``batch`` pairs at most. A subscription answers at once with the
current summary (note B). A batch is let go when each of its contracts has answered, or
``wait_s`` after it was sent. One sweep runs at a time; the others wait in the order they were
asked. A contract that gave no answer has no value, and is asked again when its expiration is
opened ``retry_s`` later or more.

A batch that was sent and is no longer held waits for its send again: the session that had it
was lost, or the server's notice took a pair of it back. It is then a batch that is not sent
yet, and waits as one: ``SEND_S`` while the stream is away or the budget cuts a pair of it,
counted from the loss, and ``TURN_S`` in all for its turn, counted from its first loss. Its
``wait_s`` count from the send that the connection holds. What answered before stays. (Until
2026-12-23 every loss set the count of ``TURN_S`` anew: a stream that dropped again and again
held a sweep "being collected" for as long as it did, 107.6 s in the review of that day, where
90 s is the bound. WP-1.8R.) (Decided 2026-12-15, owner. Until then
the batch was let go ``wait_s`` after its first send, whatever the new session had sent again:
its contracts counted as silent for ``retry_s``, and an expiration of which others had answered
read as collected for the day, with empty cells: 200 of 338 for ten minutes, on the fake.)

**When an expiration is swept again** (2026-12-05, WP-1.5R; the review of that day). A view
states its expirations at every look, some seconds apart, so what a sweep leaves behind decides
whether the next look starts another:

- a batch that the feed could not send is given up, and its expiration is **not collected**: it
  waits, and is swept again when it is stated ``SEND_S`` later or more. Until then it was marked
  collected for the day without a value, against the decision that its contracts are asked
  again. A batch is not sent for one of three causes, and they are not waited for alike
  (decided 2026-12-14, owner; WP-1.7R, part 1b):

  - the stream is away, or the budget cuts a pair of the batch: given up after ``SEND_S`` (30 s)
    of that without a break;
  - the batch could be sent and waits for its turn at the change budget (the sweeps' own share
    of the minute, the minute itself, a pause after a rate error): waited for, ``TURN_S`` (90 s)
    in all, and then given up in the same way. Until then this was the same wait of 30 s, and
    with a queue of sweeps longer than the share of a minute a batch that waited 30 to 36 s for
    the share was given up: of twelve expirations of SPX asked at once, three read "not
    collected, asked again" on the way (the review of that day). While it waits, its expiration
    says what one in the queue says: being collected;
- an expiration whose sweep ended and whose values are **not the day's** (its contracts state
  an earlier day than the rule's) is not swept again within ``retry_s``. Until then it was
  swept at every look, 5 s apart, for as long as the two days stood side by side: 58 sweeps and
  nearly the whole change budget a minute on the synthetic feed. A sweep whose values are not the
  day's only because the turn came while it ran is swept again at the next look;
- an expiration that **no contract answered** is not collected either (2026-12-08): it says what
  one whose batch was never sent says, and is swept again when it is stated ``retry_s`` later or
  more. Until then it counted as collected without a day, and its row read as one that no view
  had asked for.

Its consumer of the feed, ``interest``, is in the class of the views and is not held after its
release, as no sweep is. Its changes take at most ``[interest] change_share`` (half) of the
change budget in any minute, as a reserve for the views and for a refill after a return
(decided 2026-12-08, owner); within it they go at the full rate. The share holds a batch and its
removal at the least: the configuration refuses a smaller one at the load (2026-12-14), where
the feed refused it at every sweep. It is registered when a sweep
starts and closed when it ends, so it stands behind the consumers of the chain and of the
surface, which were there before it: a short budget cuts the sweep before a quote. Its pairs do
not rest: nothing here follows a scroll.

**The day of a value** (decided 2026-12-08, owner; the backend session, second half). The live
check of 2026-12-04 to 08 (note B, its addendum of 2026-12-08) found that the feed's summary
turns its day before its figure: an index's options (SPXW) state the next trading day from 20:05
New York the evening before, an ETF's (SPY) from 03:00 of the day, and both carry the figure of
the day before until 06:30, when the new figure is pushed. So the summary's day is not the day of
its figure. The rule, in :meth:`OpenInterest._turn`: the figure of a trading day is the feed's
from ``[interest] turn`` (07:45 New York) of that day until the same time of the next trading
day. A value carries the day of its figure: the day its summary states, but never later than the
trading day of the last turn before it was collected. It is the day's while that is the rule's
day now. So a value collected between the day's turn and the figure's is the figure of the day
before, and says so; and the day of one underlying's summaries says nothing of another's.

Measured (two trading days, a weekend, SPY and SPXW, one expiration each): the turn of the figure
at 06:30:01 to 06:30:03, the day before it, nothing on Friday evening or Saturday. The rule's
07:45 adds an hour for a feed that might keep its time in UTC (a winter measurement cannot tell),
and a quarter. Assumed: on a holiday nothing turns, as on the weekend; a half day, the day of
expiry, a stock, a thin name and a futures option turn as measured; the figure never comes after
07:45. A summary that states a day earlier than the rule's (a feed that has not turned) gives a
value that is not the day's; its expiration is not swept again within ``retry_s``.

Until 2026-12-08 a kept value served from its collection to the next opening of the regular
session (decided 2026-12-04), and no longer than until any summary stated a later day (decided
2026-12-05): a summary of SPXW at 20:05 would have ended every value of SPY, and labelled its own
figure of the day before with the next day.

**Kept** in memory and, where there is a state file, in its table ``open_interest`` by contract
(``s3t.store.interest``), so that a restart collects nothing again. What is no longer the day's
is dropped with the next sweep.

Without a sweep the service does nothing: no consumer, no reader, no task.
"""

import asyncio
import logging
import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from s3t.broker.interface import EventBatch, EventType, Sub
from s3t.broker.limits import Sleep
from s3t.config import InterestConfig
from s3t.instants import day_of
from s3t.refdata.calendar import ExchangeCalendar
from s3t.store.interest import InterestRow, keep_interest, list_interest
from s3t.store.state import StateStore
from s3t.subs.feed import Demand, Feed, Priority

CONSUMER = "interest"
POLL_S = 0.25
"""A sweep looks this often whether its batch has answered."""
SEND_S = 30.0
"""A batch that the feed could not send for this long without a break is given up: the stream
is away, or the budget cuts a pair of it. Its contracts are asked again with the next opening."""
TURN_S = 90.0
"""A batch that the feed could send and that waits for its turn at the change budget is waited
for this long in all, then given up in the same way: the window of the sweeps' share, a minute,
and half as much again (decided 2026-12-14, owner). A share holds a batch and its removal
(``s3t.config``), so it keeps no batch waiting for longer than its window; what is left is a
page that uses every change of the minute for that long, and a feed that the server blocked."""

_NY = ZoneInfo("America/New_York")
_SUMMARY = EventType.SUMMARY

LOG = logging.getLogger(__name__)

type Name = tuple[str, str]
"""An expiration: its underlying and its key."""


@dataclass(frozen=True)
class InterestStatus:
    """For the health route."""

    day: date
    """The day whose figures are the day's now, by the rule (until 2026-12-08: the latest day
    that a summary stated)."""
    contracts: int
    """Contracts with a value of the day."""
    expirations: int
    """Expirations collected for the day."""
    sweeping: str | None
    """The expiration that is swept now."""
    waiting: int
    """Expirations that wait for their sweep."""
    sweeps: int
    asked: int
    """Contracts asked, over all sweeps."""
    unanswered: int
    """... of which gave no answer in time."""
    last_s: float | None
    """How long the last sweep took."""


class OpenInterest:
    def __init__(
        self,
        config: InterestConfig,
        *,
        feed: Feed,
        calendar: ExchangeCalendar,
        now: Callable[[], datetime],
        sleep: Sleep = asyncio.sleep,
        source: str = "live",
        store: StateStore | None = None,
    ) -> None:
        self._config, self._feed, self._calendar = config, feed, calendar
        self._now, self._sleep, self._source, self._store = now, sleep, source, store
        self._kept: dict[str, InterestRow] = {}
        """By contract, each value with the day of its figure (:meth:`_figure_day`)."""
        self._done: dict[Name, tuple[datetime, date]] = {}
        """The expirations swept, with the time of the sweep and the earliest day of their
        values."""
        self._silent: dict[str, datetime] = {}
        """The contracts that gave no answer, with the time of that sweep."""
        self._again: dict[Name, datetime] = {}
        """The expirations that are not swept again before a time: one whose batch was never
        sent, one that no contract answered, one whose values were not the day's when its sweep
        ended."""
        self._unsent: set[Name] = set()
        """Of them, those that are not collected: a batch was never sent, or no contract
        answered."""
        self._queue: dict[Name, tuple[str, ...]] = {}
        self._sweeping: Name | None = None
        self._task: asyncio.Task[None] | None = None
        self._listeners: list[Callable[[str, str], None]] = []
        self._turned: tuple[datetime, datetime, date] | None = None
        """The last turn that :meth:`_turn` found, the next, and the day of the first."""
        self._closed = False
        self._sweeps = self._asked = self._unanswered = 0
        self._last_s: float | None = None

    def __repr__(self) -> str:
        return f"OpenInterest({len(self._kept)} contracts)"

    async def load(self) -> None:
        """Take what the state file keeps. Called once, before the first view."""
        if self._store is None:
            return
        source = self._source
        rows = await self._store.read(lambda conn: list_interest(conn, source))
        for row in rows:
            # A file written before 2026-12-08 kept the day the summary stated.
            day = self._figure_day(row.day, row.collected_at)
            self._kept[row.contract] = row if day == row.day else replace(row, day=day)

    def listen(self, changed: Callable[[str, str], None]) -> None:
        """Be told the underlying and the key of an expiration when its sweep starts and when
        it ends."""
        self._listeners.append(changed)

    # ------------------------------------------------------------------ what a view reads

    def values(self, streams: Sequence[str]) -> list[float]:
        """The open interest of these contracts; NaN where none of the day is kept."""
        if not self._kept:
            return [math.nan] * len(streams)
        today = self._turn(self._now())[1]
        kept = self._kept
        found: list[float] = []
        for stream in streams:
            row = kept.get(stream)
            found.append(row.value if row is not None and row.day >= today else math.nan)
        return found

    def day(self, underlying: str, key: str) -> date | None:
        """The day of the figures of an expiration that was collected; None while it was not,
        or not for the day."""
        done = self._done.get((underlying, key))
        if done is None or done[1] < self._turn(self._now())[1]:
            return None
        return done[1]

    def sweeping(self, underlying: str, key: str) -> bool:
        """Whether the expiration is swept now or waits for its sweep: in the queue, or until a
        batch of it that was never sent is asked again."""
        name = (underlying, key)
        return name == self._sweeping or name in self._queue or name in self._unsent

    def unsent(self, underlying: str, key: str) -> bool:
        """Whether a sweep of the expiration could not be sent, or no contract answered it, and
        it waits to be asked again: it is, when a view states it. :meth:`sweeping` is true of it
        too (WP-1.5R: the page says "not collected, asked again", not "being collected"; the
        sweep without an answer since 2026-12-08)."""
        return (underlying, key) in self._unsent

    def want(self, underlying: str, key: str, streams: Sequence[str]) -> None:
        """A view shows the open interest of this expiration, whose contracts these are. It is
        swept unless it was for the day. Cheap to call again."""
        if self._closed or not streams:
            return
        name = (underlying, key)
        if name == self._sweeping or name in self._queue:
            return
        now = self._now()
        again = self._again.get(name)
        if again is not None:
            if now < again:
                return  # swept a moment ago, to no end: not before its pause is over
            del self._again[name]
            self._unsent.discard(name)
        since, today = self._turn(now)
        done = self._done.get(name)
        if done is not None and done[1] >= today and not self._retry(streams, now):
            return
        missing = self._missing(streams, now, since, today)
        if not missing:
            # Kept from before a restart, or collected with another expiration's name.
            kept = self._kept
            rows = [row for s in streams if (row := kept.get(s)) is not None and row.day >= today]
            if rows:
                at = min(row.collected_at for row in rows)
                self._done[name] = (at, min(row.day for row in rows))
            self._tell(name)
            return
        self._queue[name] = missing
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._work(), name="interest-sweeps")
        self._tell(name)

    def status(self) -> InterestStatus:
        today = self._turn(self._now())[1]
        sweeping = self._sweeping
        return InterestStatus(
            day=today,
            contracts=sum(1 for row in self._kept.values() if row.day >= today),
            expirations=sum(1 for done in self._done.values() if done[1] >= today),
            sweeping=None if sweeping is None else f"{sweeping[0]} {sweeping[1]}",
            waiting=len(self._queue),
            sweeps=self._sweeps,
            asked=self._asked,
            unanswered=self._unanswered,
            last_s=self._last_s,
        )

    async def aclose(self) -> None:
        self._closed = True
        self._queue.clear()
        self._unsent.clear()
        if self._task is not None:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
            self._task = None

    # ------------------------------------------------------------------ the day

    def _turn(self, at: datetime) -> tuple[datetime, date]:
        """The last turn of the figure at or before ``at``: ``[interest] turn`` New York time on
        a trading day, and that trading day, whose figures are the day's until the next turn
        (the module's header). New York's time, so that a turn in summer time is at 07:45 there
        too."""
        turned = self._turned
        if turned is not None and turned[0] <= at < turned[1]:
            return turned[0], turned[2]
        calendar, turn = self._calendar, self._config.turn
        day = at.astimezone(_NY).date()
        start: datetime | None = None
        for _ in range(16):  # a closure of two weeks would be the longest
            if calendar.is_trading_day(day):
                instant = datetime.combine(day, turn, _NY)
                if instant <= at:
                    start = instant
                    break
            day = calendar.previous_trading_day(day)
        if start is None:
            before = at - timedelta(days=1)
            return before, before.astimezone(_NY).date()
        until = datetime.combine(calendar.next_trading_day(day), turn, _NY)
        self._turned = (start, until, day)
        return start, day

    def _figure_day(self, stated: date | None, at: datetime) -> date:
        """The day of the figure of a summary collected at ``at`` that states this day: never
        later than the trading day of the last turn before it. A summary whose day has turned
        and whose figure has not yet (measured: for hours in the night) carries the day
        before's."""
        turned = self._turn(at)[1]
        return turned if stated is None or stated > turned else stated

    def _missing(
        self, streams: Sequence[str], now: datetime, since: datetime, today: date
    ) -> tuple[str, ...]:
        """The contracts to ask: without a value of the day, and not silent a moment ago."""
        again = timedelta(seconds=self._config.retry_s)
        kept, silent = self._kept, self._silent
        missing: list[str] = []
        for stream in dict.fromkeys(streams):
            row = kept.get(stream)
            if row is not None and row.day >= today:
                continue
            quiet = silent.get(stream)
            if quiet is not None and quiet >= since and now - quiet < again:
                continue
            missing.append(stream)
        return tuple(missing)

    def _retry(self, streams: Sequence[str], now: datetime) -> bool:
        """Whether a contract of a swept expiration that gave no answer is due again."""
        silent = self._silent
        if not silent:
            return False
        again = timedelta(seconds=self._config.retry_s)
        return any((at := silent.get(s)) is not None and now - at >= again for s in streams)

    # ------------------------------------------------------------------ the sweeps

    def _tell(self, name: Name) -> None:
        for changed in self._listeners:
            try:
                changed(*name)
            except Exception:
                LOG.exception("interest: a listener failed")

    async def _work(self) -> None:
        while self._queue:
            name = next(iter(self._queue))
            streams = self._queue.pop(name)
            self._sweeping = name
            try:
                await self._sweep(name, streams)
            except asyncio.CancelledError:
                self._sweeping = None
                raise
            except Exception:
                LOG.exception("interest: the sweep of %s %s failed", *name)
            self._sweeping = None
            self._tell(name)

    async def _sweep(self, name: Name, streams: tuple[str, ...]) -> None:
        config = self._config
        started = self._now()
        answers: dict[str, InterestRow] = {}
        got = asyncio.Event()
        demand = self._feed.consumer(
            CONSUMER, Priority.VIEWS, hold=False, share=config.change_share
        )
        reader = self._feed.reader(CONSUMER, events=(_SUMMARY,))
        wanted = set(streams)

        async def read() -> None:
            async for item in reader:
                if isinstance(item, EventBatch) and item.event is _SUMMARY:
                    symbols = item.column("symbol")
                    values, days = item.column("open_interest"), item.column("day")
                    for symbol, value, number in zip(symbols, values, days, strict=True):
                        if symbol in wanted and value == value and value >= 0:
                            day = self._figure_day(day_of(number), item.received_at)
                            answers[symbol] = InterestRow(
                                symbol, day, float(value), item.received_at
                            )
                            got.set()

        pump = asyncio.create_task(read(), name="interest-reader")
        unanswered: list[str] = []
        unsent = False
        try:
            for first in range(0, len(streams), config.batch):
                part = [s for s in streams[first : first + config.batch] if s not in answers]
                subs = [Sub(s, _SUMMARY) for s in part]
                demand.set(subs)
                begun = self._now()
                sent: datetime | None = None
                sends: tuple[int | None, ...] = ()
                """The number of the send that holds each pair of the batch, as it was when
                ``sent`` was noted (:meth:`~s3t.subs.feed.Feed.held`)."""
                away: datetime | None = None
                """Since when the feed cannot send the batch; None while it can, and the batch
                waits for its turn."""
                lost = False
                """It was sent and then no longer held, once or more often: ``begun`` is the
                first of those losses from then on."""
                while any(s not in answers for s in part):
                    now = self._now()
                    held = self._feed.held()
                    holding = tuple(held.get(sub) for sub in subs)
                    if None in holding:
                        if sent is not None:
                            # It was sent and is no longer held: it waits for its send again,
                            # as a batch that is newly stated (the module's header). Its turn
                            # is counted from the first loss: a stream that drops again and
                            # again does not begin the count anew.
                            sent, away = None, None
                            if not lost:
                                lost, begun = True, now
                        if not self._kept_away(demand, subs):
                            away = None
                        elif away is None:
                            away = now
                        elif (now - away).total_seconds() >= SEND_S:
                            break
                        if (now - begun).total_seconds() >= TURN_S:
                            break
                    elif sent is None or holding != sends:
                        sent, sends = now, holding  # sent, or sent again between two looks
                    elif (now - sent).total_seconds() >= config.wait_s:
                        break
                    got.clear()
                    await self._wait(got, POLL_S)
                if sent is not None:
                    unanswered += [s for s in part if s not in answers]
                elif any(s not in answers for s in part):
                    unsent = True  # given up before the connection held it
        finally:
            demand.close()
            reader.close()
            pump.cancel()
            await asyncio.gather(pump, return_exceptions=True)
        ended = self._now()
        for stream in unanswered:
            self._silent[stream] = ended
        for stream, row in answers.items():
            self._kept[stream] = row
            self._silent.pop(stream, None)
        retry = timedelta(seconds=self._config.retry_s)
        if unsent:
            # Not collected: its contracts are asked again, and not at the next look.
            self._done.pop(name, None)
            self._again[name] = ended + timedelta(seconds=SEND_S)
            self._unsent.add(name)
        elif not answers:
            # No contract answered: not collected either (2026-12-08), and asked again after
            # the pause of a contract without an answer, not after the 30 s of an unsent sweep.
            self._done.pop(name, None)
            self._again[name] = ended + retry
            self._unsent.add(name)
        else:
            rows = answers.values()
            self._done[name] = (started, min(row.day for row in rows))
            if any(row.day < self._turn(row.collected_at)[1] for row in rows):
                # The feed stated an earlier day than the rule's: the same sweep at the next
                # look would bring the same. A sweep that the turn overtook is asked again at
                # the next look.
                self._again[name] = ended + retry
        self._sweeps += 1
        self._asked += len(streams)
        self._unanswered += len(unanswered)
        self._last_s = round((ended - started).total_seconds(), 3)
        await self._keep(list(answers.values()), ended)

    def _kept_away(self, demand: Demand, subs: Sequence[Sub]) -> bool:
        """Whether the feed cannot send a batch now: the stream is away, or the budget cuts a
        pair of it. A batch of which neither is true waits for its turn at the change budget:
        the sweeps' share of the minute, the minute itself, a pause after a rate error. Until
        2026-12-14 the two were one wait of ``SEND_S``, and a batch behind ten others, which
        waits 30 to 36 s for the share, was given up as one that was not sent."""
        if self._feed.status().stream.phase != "connected":
            return True
        cut = demand.own().cut
        return bool(cut) and any(sub in cut for sub in subs)

    async def _keep(self, rows: list[InterestRow], at: datetime) -> None:
        """Write a sweep's values, and drop what is no longer the day's, here and in the file."""
        since, today = self._turn(at)
        for stream in [s for s, row in self._kept.items() if row.day < today]:
            del self._kept[stream]
        for stream in [s for s, quiet in self._silent.items() if quiet < since]:
            del self._silent[stream]
        for name in [n for n, done in self._done.items() if done[1] < today]:
            del self._done[name]
        for name in [n for n, until in self._again.items() if until <= at]:
            if name not in self._unsent:
                del self._again[name]
        if self._store is None:
            return
        source = self._source
        try:
            await self._store.write(lambda conn: keep_interest(conn, source, rows, since, today))
        except Exception:
            LOG.exception("interest: the values could not be written; they are kept in memory")

    async def _wait(self, event: asyncio.Event, seconds: float) -> None:
        """Until the event is set or the time is over, on the service's clock."""
        if event.is_set():
            return
        timer = asyncio.ensure_future(self._sleep(seconds))
        woken = asyncio.ensure_future(event.wait())
        try:
            await asyncio.wait({timer, woken}, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for task in (timer, woken):
                task.cancel()
            await asyncio.gather(timer, woken, return_exceptions=True)
