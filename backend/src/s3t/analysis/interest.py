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

**When an expiration is swept again** (2026-12-05, WP-1.5R; the review of that day). A view
states its expirations at every look, some seconds apart, so what a sweep leaves behind decides
whether the next look starts another:

- a batch that the feed did not send within ``SEND_S`` (the stream is away, the budget cuts it)
  is given up, and its expiration is **not collected**: it waits, and is swept again when it is
  stated ``SEND_S`` later or more. Until then it was marked collected for the day without a
  value, against the decision that its contracts are asked again;
- an expiration whose sweep ended and whose values are **not the day's** (its contracts state
  an earlier day than another summary did) is not swept again within ``retry_s``. Until then it
  was swept at every look, 5 s apart, for as long as the two days stood side by side: 58 sweeps
  and nearly the whole change budget a minute on the synthetic feed.

Its consumer of the feed, ``interest``, is in the class of the views and is not held after its
release, as no sweep is. It is registered when a sweep starts and closed when it ends, so it
stands behind the consumers of the chain and of the surface, which were there before it: a short
budget cuts the sweep before a quote. Its pairs do not rest: nothing here follows a scroll.

**The day of a value.** The feed's summary states the day it is of, and the value is kept with
it. Until it is measured when the feed turns to the new day's figure, a kept value serves from
its collection to the next opening of the regular session (decided 2026-12-04: "a value
collected before 09:30 New York is collected again at the first opening after it"), and not
beyond the first summary that states a later day. :meth:`OpenInterest._turn` is that rule, in
one place.

**Kept** in memory and, where there is a state file, in its table ``open_interest`` by contract
(``s3t.store.interest``), so that a restart collects nothing again. What is no longer the day's
is dropped with the next sweep.

Without a sweep the service does nothing: no consumer, no reader, no task.
"""

import asyncio
import logging
import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from s3t.broker.interface import EventBatch, EventType, Sub
from s3t.broker.limits import Sleep
from s3t.config import InterestConfig
from s3t.instants import day_of
from s3t.refdata.calendar import ExchangeCalendar
from s3t.store.interest import InterestRow, keep_interest, list_interest
from s3t.store.state import StateStore
from s3t.subs.feed import Feed, Priority

CONSUMER = "interest"
POLL_S = 0.25
"""A sweep looks this often whether its batch has answered."""
SEND_S = 30.0
"""A batch that the feed has not sent after this long is given up: the budget cuts it, or the
connection is away. Its contracts are asked again with the next opening."""

_NY = ZoneInfo("America/New_York")
_SUMMARY = EventType.SUMMARY

LOG = logging.getLogger(__name__)

type Name = tuple[str, str]
"""An expiration: its underlying and its key."""


@dataclass(frozen=True)
class InterestStatus:
    """For the health route."""

    day: date | None
    """The latest day that a summary stated."""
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
        self._latest: date | None = None
        self._done: dict[Name, tuple[datetime, date | None]] = {}
        """The expirations swept, with the time of the sweep and the day of their values."""
        self._silent: dict[str, datetime] = {}
        """The contracts that gave no answer, with the time of that sweep."""
        self._again: dict[Name, datetime] = {}
        """The expirations that are not swept again before a time: one whose batch was never
        sent, one whose values were not the day's when its sweep ended."""
        self._unsent: set[Name] = set()
        """Of them, those that wait because a batch was never sent: not collected."""
        self._queue: dict[Name, tuple[str, ...]] = {}
        self._sweeping: Name | None = None
        self._task: asyncio.Task[None] | None = None
        self._listeners: list[Callable[[str, str], None]] = []
        self._turned: tuple[datetime, datetime] | None = None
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
            self._kept[row.contract] = row
            if self._latest is None or row.day > self._latest:
                self._latest = row.day

    def listen(self, changed: Callable[[str, str], None]) -> None:
        """Be told the underlying and the key of an expiration when its sweep starts and when
        it ends."""
        self._listeners.append(changed)

    # ------------------------------------------------------------------ what a view reads

    def values(self, streams: Sequence[str]) -> list[float]:
        """The open interest of these contracts; NaN where none of the day is kept."""
        if not self._kept:
            return [math.nan] * len(streams)
        since = self._turn(self._now())
        kept = self._kept
        found: list[float] = []
        for stream in streams:
            row = kept.get(stream)
            found.append(row.value if row is not None and self._current(row, since) else math.nan)
        return found

    def day(self, underlying: str, key: str) -> date | None:
        """The day of the values of an expiration that was collected; None while it was not,
        or not for the day."""
        done = self._done.get((underlying, key))
        if done is None or not self._swept(done, self._turn(self._now())):
            return None
        return done[1]

    def sweeping(self, underlying: str, key: str) -> bool:
        """Whether the expiration is swept now or waits for its sweep: in the queue, or until a
        batch of it that was never sent is asked again."""
        name = (underlying, key)
        return name == self._sweeping or name in self._queue or name in self._unsent

    def unsent(self, underlying: str, key: str) -> bool:
        """Whether a sweep of the expiration could not be sent and waits to be asked again: it
        is, when a view states it. :meth:`sweeping` is true of it too (WP-1.5R: the page says
        "not collected, asked again", not "being collected")."""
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
        since = self._turn(now)
        done = self._done.get(name)
        if done is not None and self._swept(done, since) and not self._retry(streams, now):
            return
        missing = self._missing(streams, now, since)
        if not missing:
            # Kept from before a restart, or collected with another expiration's name.
            rows = [self._kept[s] for s in streams if s in self._kept]
            at = min((row.collected_at for row in rows), default=now)
            self._done[name] = (at, max((row.day for row in rows), default=None))
            self._tell(name)
            return
        self._queue[name] = missing
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._work(), name="interest-sweeps")
        self._tell(name)

    def status(self) -> InterestStatus:
        since = self._turn(self._now()) if self._kept or self._done else None
        sweeping = self._sweeping
        return InterestStatus(
            day=self._latest,
            contracts=(
                0
                if since is None
                else sum(1 for r in self._kept.values() if self._current(r, since))
            ),
            expirations=(
                0 if since is None else sum(1 for d in self._done.values() if self._swept(d, since))
            ),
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

    def _turn(self, at: datetime) -> datetime:
        """The instant from which a collected value is the day's: the last opening of the
        regular session at or before ``at``. **The rule that stands until the feed's own turn is
        measured** (the module's header); a kept value is also never the day's once a summary has
        stated a later day (:meth:`_current`)."""
        turned = self._turned
        if turned is not None and turned[0] <= at < turned[1]:
            return turned[0]
        calendar = self._calendar
        day = at.astimezone(_NY).date()
        opened: datetime | None = None
        for _ in range(16):  # a closure of two weeks would be the longest
            session = calendar.session(day) if calendar.is_trading_day(day) else None
            if session is not None and session[0] <= at:
                opened = session[0]
                break
            day = calendar.previous_trading_day(day)
        if opened is None:
            return at - timedelta(days=1)
        ahead = calendar.next_trading_day(day)
        following = calendar.session(ahead)
        until = following[0] if following is not None else opened + timedelta(days=1)
        self._turned = (opened, until)
        return opened

    def _current(self, row: InterestRow, since: datetime) -> bool:
        latest = self._latest
        return row.collected_at >= since and (latest is None or row.day >= latest)

    def _swept(self, done: tuple[datetime, date | None], since: datetime) -> bool:
        """Whether a sweep of an expiration still counts: as a value of it would."""
        at, day = done
        latest = self._latest
        return at >= since and (day is None or latest is None or day >= latest)

    def _missing(self, streams: Sequence[str], now: datetime, since: datetime) -> tuple[str, ...]:
        """The contracts to ask: without a value of the day, and not silent a moment ago."""
        again = timedelta(seconds=self._config.retry_s)
        kept, silent = self._kept, self._silent
        missing: list[str] = []
        for stream in dict.fromkeys(streams):
            row = kept.get(stream)
            if row is not None and self._current(row, since):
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
        demand = self._feed.consumer(CONSUMER, Priority.VIEWS, hold=False)
        reader = self._feed.reader(CONSUMER, events=(_SUMMARY,))
        wanted = set(streams)

        async def read() -> None:
            async for item in reader:
                if isinstance(item, EventBatch) and item.event is _SUMMARY:
                    symbols = item.column("symbol")
                    values, days = item.column("open_interest"), item.column("day")
                    for symbol, value, number in zip(symbols, values, days, strict=True):
                        if symbol in wanted and value == value and value >= 0:
                            day = (
                                day_of(number)
                                or self._turn(item.received_at).astimezone(_NY).date()
                            )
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
                while any(s not in answers for s in part):
                    now = self._now()
                    if sent is None:
                        held = self._feed.held()
                        if all(sub in held for sub in subs):
                            sent = now
                        elif (now - begun).total_seconds() >= SEND_S:
                            break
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
            if self._latest is None or row.day > self._latest:
                self._latest = row.day
        days = [row.day for row in answers.values()]
        if unsent:
            # Not collected: its contracts are asked again, and not at the next look.
            self._done.pop(name, None)
            self._again[name] = ended + timedelta(seconds=SEND_S)
            self._unsent.add(name)
        else:
            done = (started, max(days, default=None))
            self._done[name] = done
            if not self._swept(done, self._turn(ended)):
                # Its contracts state an earlier day than another summary did: the same
                # sweep at the next look would bring the same.
                self._again[name] = ended + timedelta(seconds=self._config.retry_s)
        self._sweeps += 1
        self._asked += len(streams)
        self._unanswered += len(unanswered)
        self._last_s = round((ended - started).total_seconds(), 3)
        await self._keep(list(answers.values()), ended)

    async def _keep(self, rows: list[InterestRow], at: datetime) -> None:
        """Write a sweep's values, and drop what is no longer the day's, here and in the file."""
        since = self._turn(at)
        for stream in [s for s, row in self._kept.items() if not self._current(row, since)]:
            del self._kept[stream]
        for stream in [s for s, quiet in self._silent.items() if quiet < since]:
            del self._silent[stream]
        for name in [n for n, done in self._done.items() if not self._swept(done, since)]:
            del self._done[name]
        for name in [n for n, until in self._again.items() if until <= at]:
            if name not in self._unsent:
                del self._again[name]
        if self._store is None:
            return
        source, latest = self._source, self._latest
        try:
            await self._store.write(lambda conn: keep_interest(conn, source, rows, since, latest))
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
