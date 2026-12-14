"""The in-process feed: the subscription manager and the fan-out to readers (SUB-01 to
SUB-03, SUB-07; the manager's part of BRK-02 and BRK-06).

:class:`LocalFeed` owns the broker's one stream. It is the only caller of ``subscribe`` and
``unsubscribe`` (SUB-02; a test of the repository holds the rule). What it does, as decided
on 2026-11-23 (requirements, section 3):

- **It holds the content.** It knows which pairs each consumer wants and in which order,
  computes the grant (``s3t.subs.budget``), and knows what the current connection was sent.
  The session knows none of this.
- **One rule for every change.** A worker sends the difference between what is granted and
  what the current connection was sent: removals first, then additions, the highest class
  first, per event type in chunks of 100. A changed demand, a new session after a
  reconnect and a rate error are all served by that rule. After ``connected`` nothing was
  sent, so the whole grant goes out again (BRK-02).
- **It paces** (``s3t.broker.limits.ChangePacer``): 150 changes a second and at most the
  change budget in any 60 s. When the server says the rate is too high, every change waits,
  the rate is halved, and what was sent for that event type in the 2 s before is sent
  again: the server confirms nothing, and sending an accepted pair twice is harmless.
- **The refill after a return goes faster** (decided 2026-12-08, owner): it tells the pacer
  when a session opens and ends, and when its fill is sent; a fill after a session of 60 s or
  more goes at ``[subscriptions] refill_rate`` (1,000 a second), after a shorter one at 150.
  The minute's budget holds over every session. What the fill is: below, "It says where it is".
- **A consumer may have a share of the change budget** (the same day; the sweeps of the open
  interest, half): the pairs that only such consumers want count in it, are planned after the
  other pairs of their class, and a chunk of them whose share is used up lets the next chunk
  of the plan go first. A reserve for the views and for a refill, whether they wait or not.
- **It knows what the connection holds for certain** (:meth:`LocalFeed.held`; 2026-11-28,
  WP-1.3R). A pair that was added and not removed since is held. A removal that a rate error
  followed is in doubt: its pairs are not held, the removal is repeated, and a pair of it that
  is wanted again is added again. It used to count as held, and a pair that the server had
  dropped then never got a value. An addition that a rate error followed is in doubt in the
  same way (2026-12-03, WP-1.4D): let go before it is sent again, it is removed. The market
  state keeps the value of a pair that left the grant while the connection holds it, so a pair
  that comes back before its removal went out costs no change and loses nothing.
- **It gathers quick changes.** The grant is computed ``gather`` seconds after the first
  change, so a view that scrolls costs one computation. A pair wanted and dropped before
  its turn is never sent.
- **A changed demand does not wait for a turn** (2026-11-28, WP-1.3R). The wait for a chunk's
  turn ends when the demand changes, a session opens or closes, or the server sends a notice.
  The grant is then computed after the gathering time, whatever the pacer holds back: a
  reduction is told and the market state serves by the new grant at once.
- **It holds what was released** (SUB-04; decided 2026-12-02, WP-1.4D). A pair that left every
  demand stays subscribed for ``hold_s`` seconds when a consumer that asked for the hold was
  among the last to want it and the connection holds it for certain (``s3t.subs.released``).
  It is not granted: the market state keeps its value aside and takes its events, as it does
  for any pair whose removal has not gone out. Asked for again, it is granted and nothing is
  sent. The held pairs take what the grant leaves of the budget, so the session never holds
  more than the budget for them. A lost session takes them with it: they are no demand, and a
  new session is not sent them.
- **Additions go before the removals of what was held** (the same package). A pair that went
  from the held ones for its age or for their bound is removed after the additions of the
  grant, so that leaving one underlying does not put its removals in front of the next one's
  quotes. As many of them as the additions need of room go first. Every other removal goes
  first, as before.
- **A marked pair rests before it counts** (decided 2026-12-02 and 2026-12-03, WP-1.4D, part 2).
  A consumer marks the pairs that follow a control that moves. Such a pair enters the grant
  when it has stood in that consumer's demand for ``rest_s`` seconds without a break, or at
  once when it costs no change: the connection holds it for certain (a released pair among
  them) or it is granted already. Until then it is not part of the demand that the budget
  sees, so nobody is cut for it and nothing is told. The worker computes the grant again when
  the first of them is due.
- **A send that a notice overtook is in doubt** (2026-12-05, WP-1.5R). The fake stream answers
  inside the send, a real one does not: a notice that arrives while a chunk is being sent may be
  about it. The chunk's pairs are then in doubt, like those sent a moment before.
- **It tells a consumer of its own pairs** (``Demand.own``; the same package): the exceptions
  among them, from the last grant and from what the connection holds.
- **It says where it is** (BRK-06): :class:`FillState` ``resubscribing`` when a session
  opens and something is granted, ``resubscribed`` when the fill is sent. The fill is what was
  granted when the session opened and counts in no share of the change budget. A pair that is
  asked later is no part of it, and one that left the grant is not waited for. The pairs of a
  share go in their place of the plan while their share has room; a chunk of them that waits for
  its share holds no fill open. The fast rate ends with the fill (decided 2026-12-14, owner;
  WP-1.7R, part 1b. Until then both lasted until the plan was empty: with a sweep's chunk
  waiting for its share, 27 s after every pair of the views was sent, every change of them at
  the refill rate: the review of that day). So a share's pairs that stand behind the last pair
  of the fill go at the ordinary rate, and a session that opens with nothing granted outside a
  share says neither word.
- **It reports its use** (SUB-07): :meth:`LocalFeed.status`.
- **A message that the server refused is not taken as sent** (2026-11-28, WP-1.3R; before,
  only a rate error was acted on). A ``refused`` or ``error`` notice that names an event type
  is counted. What was sent for that event type in the 2 s before is not held for certain any
  more, and nothing is sent until the demand changes or a new session opens: what the server
  refused it refuses again, and a loop would spend the change budget. A fill that it stops is
  not called complete.
- **The hard cap of the session** is never reached in correct operation. If the session
  refuses for it, the refusal is counted and logged, and nothing is sent until the demand
  changes or a new session opens.
- **The worker does not end by an error.** An unexpected error is logged with its trace
  and counted, and the worker goes on after 5 s.

Items reach the readers inside the session's sink call, which must return at once: a reader
has a bounded queue and never waits (``s3t.subs.feed``).
"""

import asyncio
import logging
import time
from collections import deque
from collections.abc import Awaitable, Collection, Mapping, Sequence
from datetime import datetime
from typing import Literal

from s3t.broker.interface import (
    Broker,
    EventBatch,
    EventType,
    StreamItem,
    StreamNotice,
    StreamRefused,
    StreamState,
    Sub,
)
from s3t.broker.limits import ChangePacer, Clock, Share, Sleep
from s3t.config import SubscriptionsConfig
from s3t.subs.budget import EMPTY, Grant, Limits, Wanted, allocate
from s3t.subs.feed import (
    NOTHING,
    Demand,
    FeedItem,
    FeedStatus,
    FillState,
    Lost,
    Own,
    Priority,
    Reader,
    Reduction,
)
from s3t.subs.released import Released

GATHER_S = 0.05
RESEND_WINDOW_S = 2.0
RETRY_AFTER_FAILURE_S = 5.0
LOG_FIRST = 5
"""Refused messages that are logged; every one is counted."""
_EVENT_ORDER = {event: n for n, event in enumerate(EventType)}
_ALWAYS = float("-inf")
"""Since when a pair stands in a demand that held it before it was marked."""

LOG = logging.getLogger(__name__)

type _Kind = Literal["add", "remove"]
type _Chunk = tuple[_Kind, EventType, tuple[Sub, ...], Share | None]
"""A message to send: additions or removals of one event type, and the share of the change
budget its changes count in, if any."""


class _Demand:
    def __init__(
        self, feed: "LocalFeed", name: str, priority: Priority, hold: bool, share: float | None
    ) -> None:
        self._feed, self._name, self._priority, self._hold = feed, name, priority, hold
        self.share: Share | None = None if share is None else (name, share)
        self.subs: tuple[Sub, ...] = ()
        self.since: dict[Sub, float] = {}
        """The marked pairs, each with the time since which it stands in the demand."""
        self.closed = False
        self.known: tuple[int, Own] | None = None
        """What :meth:`own` gave last, with the feed's count of moves it was made at."""

    @property
    def name(self) -> str:
        return self._name

    @property
    def priority(self) -> Priority:
        return self._priority

    @property
    def hold(self) -> bool:
        return self._hold

    def set(self, subs: Sequence[Sub], resting: Collection[Sub] = ()) -> None:
        if self.closed:
            raise RuntimeError(f"the consumer {self._name} is closed")
        if resting:
            # A pair that stood here before, marked or not, keeps its time: only a pair that
            # is new to the demand begins its rest.
            before, since, now = frozenset(self.subs), self.since, self._feed._clock()
            wanted = frozenset(subs)
            self.since = {
                sub: since.get(sub, _ALWAYS if sub in before else now)
                for sub in resting
                if sub in wanted
            }
        else:
            self.since = {}
        self.subs = tuple(subs)
        self._feed._demand_changed()

    def own(self) -> Own:
        return self._feed._own(self)

    def close(self) -> None:
        if not self.closed:
            self.closed = True
            self.subs = ()
            self.since = {}
            self._feed._forget(self)


class _Reader:
    def __init__(
        self, feed: "LocalFeed", name: str, events: Collection[EventType] | None, maxsize: int
    ) -> None:
        if maxsize < 1:
            raise ValueError("a reader's queue holds at least one batch")
        self._feed, self.name = feed, name
        self._events = None if events is None else frozenset(events)
        self._maxsize = maxsize
        self._queue: deque[FeedItem] = deque()
        self._batches = 0
        self._untold = 0
        self._lost_at: datetime | None = None
        self.lost = 0
        """Batches this reader did not get."""
        self._ready = asyncio.Event()
        self._closed = False

    def put(self, item: FeedItem) -> None:
        """Queue an item. Never waits: a full queue loses a batch and counts it."""
        if self._closed:
            return
        batch = isinstance(item, EventBatch)
        if batch:
            if self._events is not None and item.event not in self._events:
                return
            if self._batches >= self._maxsize:
                self._untold += 1
                self._lost_at = item.received_at
                self.lost += 1
                self._feed._lost += 1
                if self.lost == 1:
                    LOG.warning("feed: the reader %s cannot keep up; batches are lost", self.name)
                return
        if self._untold:
            self._queue.append(Lost(self._lost_at or self._feed._now(), self._untold))
            self._untold = 0
        self._batches += batch
        self._queue.append(item)
        self._ready.set()

    def __aiter__(self) -> "_Reader":
        return self

    async def __anext__(self) -> FeedItem:
        while not self._queue:
            if self._closed:
                raise StopAsyncIteration
            self._ready.clear()
            await self._ready.wait()
        item = self._queue.popleft()
        if isinstance(item, EventBatch):
            self._batches -= 1
        return item

    def close(self) -> None:
        self._closed = True
        self._ready.set()
        self._feed._readers.discard(self)


class LocalFeed:
    """The implementation of :class:`s3t.subs.feed.Feed` inside the backend process."""

    def __init__(
        self,
        broker: Broker,
        config: SubscriptionsConfig | None = None,
        *,
        clock: Clock = time.monotonic,
        sleep: Sleep = asyncio.sleep,
        pacer: ChangePacer | None = None,
        gather: float = GATHER_S,
    ) -> None:
        config = config or SubscriptionsConfig()
        self._limits = Limits(config.budget, config.candle_budget)
        self._clock, self._sleep, self._gather = clock, sleep, gather
        self._now = broker.data_time
        self._pacer = pacer or ChangePacer(
            window_cap=config.change_budget,
            refill_rate=config.refill_rate,
            clock=clock,
            sleep=sleep,
        )
        self._stream = broker.stream(self._on_item)
        # demand and grant
        self._consumers: dict[str, _Demand] = {}
        self._readers: set[_Reader] = set()
        self._grant: Grant = EMPTY
        self._granted: dict[Sub, Priority] = {}
        self._told: dict[str, tuple[Sub, ...]] = {}
        self._dirty = False
        # the current connection
        self._connected = False
        self._filling = False
        self._fill: frozenset[Sub] = frozenset()
        """The fill of the session: the pairs that were granted when it opened and counted in
        no share of the change budget. The session is being filled while an addition of the
        plan outside a share holds one of them (:meth:`_fill_sent`)."""
        self._blocked = False
        self._sent: dict[Sub, int] = {}
        """What the connection holds for certain, each pair with the number of its send."""
        self._sends = 0
        self._moves = 0
        """Rises whenever a demand, the grant or what the connection holds changes: what a
        consumer was told of its own pairs holds until then (:meth:`_own`)."""
        self._doubt: set[Sub] = set()
        """Pairs of a change that may not have counted. Held or not: not known."""
        self._share_of: dict[Sub, Share] = {}
        """The pairs that only consumers with a share of the change budget want, or wanted when
        they were last granted: their additions and removals count in that share."""
        self._released = Released(config.hold_s, config.most_released)
        """The pairs that nothing asks for and the connection holds for a time (SUB-04)."""
        self._rest = config.rest_s
        self._rest_due: float | None = None
        """When the first of the pairs that rest has rested; None when none rests."""
        self._resting = 0
        self._holding: Collection[Sub] = frozenset()
        """What the consumers that asked for the hold wanted at the last grant."""
        self._late: dict[Sub, None] = {}
        """Pairs that went from the released ones and are still to be removed, the oldest first.
        Their removals go after the additions."""
        self._plan: deque[_Chunk] = deque()
        self._version = 0
        self._session = 0
        """Rises with every state of the stream: a send that began under another number was of
        a session that is gone."""
        self._sending: _Chunk | None = None
        """The chunk whose send is under way."""
        self._overtaken = False
        """A notice of the server took that chunk back while it was being sent."""
        self._recent: deque[tuple[float, _Chunk]] = deque()
        # the worker
        self._wake = asyncio.Event()
        self._settled = asyncio.Event()
        self._regranted = asyncio.Event()
        """Set by a grant that no change of the demand has followed yet."""
        self._task: asyncio.Task[None] | None = None
        self._closed = False
        self._lost = 0
        self.cap_refusals = 0
        """Calls the session refused for its hard cap. Not zero means a fault."""
        self.refused_messages = 0
        """Subscription messages the server refused or failed on. Not zero means a fault."""
        self.failures = 0
        """Unexpected errors of the worker. It logs each one and goes on after a pause."""

    def __repr__(self) -> str:
        return f"LocalFeed(granted={len(self._granted)}, sent={len(self._sent)})"

    # ------------------------------------------------------------------ Feed

    def start(self) -> None:
        if self._task is None and not self._closed:
            self._stream.start()
            self._task = asyncio.create_task(self._run(), name="feed-manager")

    def consumer(
        self, name: str, priority: Priority, *, hold: bool = False, share: float | None = None
    ) -> Demand:
        if name in self._consumers:
            raise ValueError(f"a consumer named {name} is registered already")
        pacer = self._pacer
        if share is not None and not (0 < share <= 1 and share * pacer.window_cap >= pacer.burst):
            raise ValueError(
                f"the share of {name} is a fraction of the change budget that holds a chunk"
            )
        demand = self._consumers[name] = _Demand(self, name, priority, hold, share)
        return demand

    def reader(
        self,
        name: str,
        *,
        events: Collection[EventType] | None = None,
        maxsize: int = 2000,
    ) -> Reader:
        reader = _Reader(self, name, events, maxsize)
        self._readers.add(reader)
        return reader

    def granted(self) -> Sequence[Sub]:
        return self._grant.subs

    def held(self) -> Mapping[Sub, int]:
        return self._sent

    async def settled(self) -> None:
        await self._settled.wait()

    async def regranted(self) -> None:
        while self._dirty:
            await self._regranted.wait()

    def status(self) -> FeedStatus:
        grant = self._grant
        return FeedStatus(
            stream=self._stream.status(),
            resubscribing=self._filling,
            granted=len(self._granted),
            budget=self._limits.total,
            candles=grant.candles,
            candle_budget=self._limits.candles,
            sent=len(self._sent),
            pending=sum(len(chunk[2]) for chunk in self._plan),
            changes_last_minute=self._pacer.used(),
            change_budget=self._pacer.window_cap,
            rate_errors=self._pacer.rate_errors,
            lost=self._lost,
            classes=grant.classes,
            consumers=grant.consumers,
            released=self._released.use(),
            resting=self._resting,
            changing=self._dirty,
        )

    async def aclose(self) -> None:
        if self._closed:
            return
        self._closed = True
        if self._task is not None:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
            self._task = None
        await self._stream.aclose()
        for reader in list(self._readers):
            reader.close()

    # ------------------------------------------------------------------ demand

    def _own(self, demand: _Demand) -> Own:
        """The exceptions among a consumer's own pairs (``s3t.subs.feed.Own``), from the last
        grant and from what the connection holds now. Not from ``_dirty``, ``_plan`` or
        ``_resting``: those are of the whole feed, and a consumer that waited for them waited
        for every other consumer (found 2026-12-05). The answer is kept until something moves;
        one with resting pairs is made anew, because their rest ends by the clock alone."""
        known = demand.known
        if known is not None and known[0] == self._moves:
            return known[1]
        subs = demand.subs
        sent, granted = self._sent, self._granted
        cut = frozenset(self._told.get(demand.name, ())).intersection(subs)
        resting: frozenset[Sub] = frozenset()
        if demand.since:
            now, rest = self._clock(), self._rest
            resting = frozenset(
                sub
                for sub, at in demand.since.items()
                if at + rest > now and sub not in sent and sub not in granted and sub not in cut
            )
        unsent = frozenset(
            sub
            for sub in subs
            if not (sub in granted and sub in sent) and sub not in cut and sub not in resting
        )
        found = Own(cut, resting, unsent) if cut or resting or unsent else NOTHING
        demand.known = None if resting else (self._moves, found)
        return found

    def _demand_changed(self) -> None:
        self._moves += 1
        self._dirty = True
        self._settled.clear()
        self._regranted.clear()
        self._wake.set()

    def _forget(self, demand: _Demand) -> None:
        if self._consumers.get(demand.name) is demand:
            del self._consumers[demand.name]
            self._demand_changed()

    def _regrant(self) -> None:
        """Compute the grant from the demand as it stands, and tell who is reduced."""
        self._rest_due, self._resting = None, 0
        wanted = [
            Wanted(d.name, d.priority, self._counting(d), d.hold) for d in self._consumers.values()
        ]
        at = self._now()
        before = self._grant.subs
        grant = self._grant = allocate(wanted, self._limits, at)
        self._granted = dict(zip(grant.subs, grant.priorities, strict=True))
        cuts = {r.consumer: r for r in grant.reductions}
        for name, reduction in cuts.items():
            if self._told.get(name) != reduction.cut:
                self._publish(reduction)
        for use in grant.consumers:
            if use.name in self._told and use.name not in cuts:
                over = Reduction(at, use.name, use.priority, use.wanted, use.granted, ())
                self._publish(over)
        self._told = {name: reduction.cut for name, reduction in cuts.items()}
        self._shares()
        self._moves += 1
        self._blocked = False
        self._release(before, cuts.values())
        self._replan()
        if not self._dirty:
            self._regranted.set()

    def _shares(self) -> None:
        """Which granted pairs count in a share of the change budget: those that only
        consumers with a share want. A pair that left the grant keeps its share until its
        removal is sent."""
        consumers = self._consumers.values()
        if not self._share_of and all(d.share is None for d in consumers):
            return  # the usual case: a change of a view costs nothing more
        free = {sub for d in consumers if d.share is None for sub in d.subs}
        share_of, granted = self._share_of, self._granted
        for d in consumers:
            if d.share is not None:
                for sub in d.subs:
                    if sub in granted and sub not in free:
                        share_of[sub] = d.share
        for sub in [s for s in share_of if s in free]:
            del share_of[sub]

    def _counting(self, demand: _Demand) -> tuple[Sub, ...]:
        """The pairs of a demand that count now: all but the marked ones that still rest. A
        marked pair counts when it has stood for the rest, and at once when it costs no change:
        the connection holds it for certain, or it is granted already. Called for every demand
        in turn by :meth:`_regrant`, which sets the two figures to nothing first."""
        since = demand.since
        if not since:
            return demand.subs
        now, rest, sent, granted = self._clock(), self._rest, self._sent, self._granted
        waiting: set[Sub] = set()
        for sub, at in since.items():
            due = at + rest
            if due <= now or sub in sent or sub in granted:
                continue
            waiting.add(sub)
            if self._rest_due is None or due < self._rest_due:
                self._rest_due = due
        if not waiting:
            return demand.subs
        self._resting += len(waiting)
        return tuple(sub for sub in demand.subs if sub not in waiting)

    def _release(self, before: Sequence[Sub], cuts: Collection[Reduction]) -> None:
        """What left the grant is held for a time (SUB-04) when a consumer that asked for the
        hold was among the last to want it, nobody wants it now (a pair that the budget cut is
        still wanted), and the connection holds it for certain. What is granted again leaves
        the held ones, and nothing is sent for it."""
        released, granted, sent = self._released, self._granted, self._sent
        if released.on:
            cut = {sub for reduction in cuts for sub in reduction.cut}
            holding = self._holding
            gone = [
                sub
                for sub in before
                if sub not in granted and sub in holding and sub in sent and sub not in cut
            ]
            released.add(gone, self._clock())
            released.take([sub for sub in released if sub in granted])
            self._holding = {sub for d in self._consumers.values() if d.hold for sub in d.subs}
        self._trim()

    def _trim(self) -> bool:
        """Let go of the released pairs that are older than the hold, over their bound, or in
        the room that the grant needs. Their removals are planned by the caller. True when
        any went."""
        room = self._limits.total - len(self._granted)
        candle_room = self._limits.candles - self._grant.candles
        gone = self._released.trim(self._clock(), room, candle_room)
        self._late.update(dict.fromkeys(gone))
        return bool(gone)

    def _replan(self) -> None:
        """The changes still to send: the difference between the grant and what the current
        connection was sent, less the released pairs that it holds for a time. Removals first,
        then the additions, the highest class first, then the removals of what went from the
        released pairs, of which as many go first as the additions need of room."""
        self._version += 1
        self._plan.clear()
        granted, sent, released = self._granted, self._sent, self._released
        late = self._late = {
            sub: None
            for sub in self._late
            if sub not in granted and (sub in sent or sub in self._doubt)
        }
        first: list[Sub] = [
            sub
            for sub in (*sent, *self._doubt)
            if sub not in granted and sub not in released and sub not in late
        ]
        added = [sub for sub in granted if sub not in sent]
        last = list(late)
        if last and added:
            # What the connection would hold when the additions went before these removals.
            # A pair in doubt may be held; one of them that is granted is among the additions.
            doubted = [sub for sub in self._doubt if sub not in granted]
            holds = len(sent) + len(doubted) - len(first) + len(added)
            candles = sum(s.event is EventType.CANDLE for s in (*sent, *doubted, *added))
            candles -= sum(s.event is EventType.CANDLE for s in first)
            over = holds - self._limits.total
            if candles > self._limits.candles:
                bars = [sub for sub in last if sub.event is EventType.CANDLE]
                first += bars
                last = [sub for sub in last if sub.event is not EventType.CANDLE]
                over -= len(bars)
            if over > 0:
                first += last[:over]
                last = last[over:]
        size = self._pacer.burst
        self._plan_removals(first, size)
        # The highest class first; in a class, the pairs of a share after the others (a sweep
        # stands behind a view's Greeks: 2026-12-08).
        share_of = self._share_of
        adds: dict[tuple[Priority, str, int], list[Sub]] = {}
        shares: dict[str, Share] = {}
        for sub in added:
            share = share_of.get(sub)
            if share is not None:
                shares[share[0]] = share
            name = "" if share is None else share[0]
            adds.setdefault((granted[sub], name, _EVENT_ORDER[sub.event]), []).append(sub)
        for key in sorted(adds):
            subs, share = adds[key], shares.get(key[1])
            for i in range(0, len(subs), size):
                self._plan.append(("add", subs[0].event, tuple(subs[i : i + size]), share))
        self._plan_removals(last, size)

    def _plan_removals(self, subs: Sequence[Sub], size: int) -> None:
        """Removals by event type, those that count in a share after the others."""
        share_of = self._share_of
        removes: dict[tuple[str, EventType], tuple[Share | None, list[Sub]]] = {}
        for sub in subs:
            share = share_of.get(sub)
            key = ("" if share is None else share[0], sub.event)
            removes.setdefault(key, (share, []))[1].append(sub)
        for (_, event), (share, of_event) in sorted(
            removes.items(), key=lambda item: item[0][0] != ""
        ):
            for i in range(0, len(of_event), size):
                self._plan.append(("remove", event, tuple(of_event[i : i + size]), share))

    # ------------------------------------------------------------------ the stream's items

    def _publish(self, item: FeedItem) -> None:
        for reader in tuple(self._readers):
            reader.put(item)

    def _on_item(self, item: StreamItem) -> None:
        """The sink of the session. Returns at once."""
        self._publish(item)
        if isinstance(item, StreamState):
            self._on_state(item)
        elif isinstance(item, StreamNotice):
            if item.kind == "rate":
                self._on_rate_error(item)
            elif item.event is not None:  # on the channel of an event type: a subscription
                self._on_refusal(item, item.event)

    def _on_state(self, state: StreamState) -> None:
        self._moves += 1
        self._session += 1
        self._sent.clear()
        self._doubt.clear()
        self._recent.clear()
        self._released.clear()  # the session is gone, and what it held for a time with it
        self._late.clear()
        self._settled.clear()
        self._connected = state.phase == "connected"
        self._filling, self._fill = False, frozenset()
        if self._connected:
            # A session that has just opened holds nothing: the whole grant is to be sent, at
            # the refill rate after a steady session (2026-12-08). The fill is what counts in no
            # share: a chunk that waits for its share does not hold it open (2026-12-14).
            self._blocked = False
            self._share_of = {s: share for s, share in self._share_of.items() if s in self._granted}
            self._replan()
            fast = self._pacer.opened()
            self._fill = frozenset(
                sub
                for kind, _, subs, share in self._plan
                if kind == "add" and share is None
                for sub in subs
            )
            if self._fill:
                self._filling = True
                pending = sum(len(chunk[2]) for chunk in self._plan)
                fill = FillState(state.at, "resubscribing", len(self._granted), pending)
                self._publish(fill)
                if fast:
                    LOG.info(
                        "feed: %d pairs go again at %.0f a second", pending, self._pacer.refill_rate
                    )
            else:
                self._pacer.filled()
        else:
            self._pacer.closed()
            self._plan.clear()
            self._version += 1
        self._wake.set()

    def _on_rate_error(self, notice: StreamNotice) -> None:
        """What was sent for this event type lately may not have counted: send it again."""
        pause = self._pacer.on_rate_error()
        self._take_back(notice.event)
        if pause:
            LOG.warning(
                "feed: the server refused for the rate; changes wait %.0f s, now %.0f a second",
                pause,
                self._pacer.rate,
            )
        self._settled.clear()
        self._replan()
        self._wake.set()

    def _on_refusal(self, notice: StreamNotice, event: EventType) -> None:
        """The server refused a subscription message of this event type, or failed on it."""
        self.refused_messages += 1
        taken = self._take_back(event)
        if taken:
            self._blocked = True
            self._settled.clear()
            self._replan()  # the status shows them as not sent
            self._wake.set()
        if self.refused_messages <= LOG_FIRST:
            LOG.error(
                "feed: the server refused a %s subscription message (%s); %d pairs are not "
                "taken as sent%s",
                event.value,
                notice.message,
                taken,
                ". Nothing is sent until the demand changes or a new session opens"
                if taken
                else "",
            )

    def _take_back(self, event: EventType | None) -> int:
        """What was sent lately for this event type, or for any, may not have counted. Its
        pairs are in doubt: not held for certain, so one that is wanted is added again, and
        perhaps held, so one that is not wanted is removed again. Returns the number of pairs.

        An addition used to be taken as not held and no more (until 2026-12-03, WP-1.4D): let
        go before it was sent again, it was never removed, and where the server had taken it,
        it stayed until the next session."""
        now, taken = self._clock(), 0
        sending = self._sending
        if sending is not None and event in (None, sending[1]):
            # The chunk that is being sent: the worker puts it in doubt when its send returns.
            self._overtaken = True
            taken += len(sending[2])
        for at, (kind, sent_event, subs, _) in self._recent:
            if now - at > RESEND_WINDOW_S or event not in (None, sent_event):
                continue
            taken += len(subs)
            if kind == "add":
                self._not_held(subs)
                self._released.drop(subs)  # a pair is held for a time only when held for certain
            self._doubt.update(subs)
        self._recent = deque(entry for entry in self._recent if event not in (None, entry[1][1]))
        return taken

    # ------------------------------------------------------------------ the worker

    async def _run(self) -> None:
        """The worker never ends by an error: a fault in the session or in the grant must
        not leave the demand unsent without a word."""
        while True:
            try:
                await self._work()
            except Exception:
                self.failures += 1
                LOG.exception(
                    "feed: the manager failed; it goes on in %.0f s", RETRY_AFTER_FAILURE_S
                )
                await self._sleep(RETRY_AFTER_FAILURE_S)

    async def _work(self) -> None:
        while True:
            self._wake.clear()
            if self._dirty:
                await self._sleep(self._gather)  # gather the changes that come together
                self._dirty = False
                self._regrant()
                continue
            rested = self._rest_due
            if rested is not None and rested <= self._clock():
                self._settled.clear()
                self._regrant()  # a pair has rested: it counts from now on
                continue
            if not self._connected or self._blocked:
                await self._until(rested)
                continue
            due = self._released.due()
            if due is not None and due <= self._clock() and self._trim():
                self._settled.clear()
                self._replan()  # the oldest of the released pairs are over their hold
                continue
            if self._filling and self._fill_sent():
                # What was granted when the session opened is sent: the fill is over, and the
                # fast rate with it, whatever else waits (2026-12-14: a sweep's chunk that
                # waited for its share kept both for 27 s more).
                self._filling, self._fill = False, frozenset()
                self._pacer.filled()
                pending = sum(len(chunk[2]) for chunk in self._plan)
                self._publish(FillState(self._now(), "resubscribed", len(self._granted), pending))
            if not self._plan:
                if rested is None:
                    self._settled.set()  # a pair that rests is asked for and not sent yet
                await self._until(min((t for t in (due, rested) if t is not None), default=None))
                continue
            version, session = self._version, self._session
            index = self._next()
            kind, event, subs, share = chunk = self._plan[index]
            if not await self._turn(len(subs), rested, share):
                continue  # something changed during the wait: decide again
            if version != self._version or self._dirty:
                continue  # the demand or the connection changed during the wait
            self._sending, self._overtaken = chunk, False
            try:
                if kind == "add":
                    await self._stream.subscribe(subs)
                else:
                    await self._stream.unsubscribe(subs)
            except StreamRefused as e:
                self._refused(e, kind, len(subs))
                continue
            finally:
                self._sending = None
            if session != self._session:
                continue  # the session was lost while sending: nothing of it counts
            if self._overtaken:
                # A notice of the server came while the chunk was being sent, and it may be
                # about this chunk: it went out, and whether it counted is not known. Its pairs
                # are in doubt, as those of a chunk sent a moment before would be
                # (:meth:`_take_back`). Until 2026-12-05 (WP-1.5R) the chunk was left out of
                # the count instead, because the notice had made the plan anew: a removal's
                # pair stayed held for certain here and was gone at the server, so asked again
                # it cost no change and never had a value; an addition's pair, let go before it
                # was sent again, stayed at the server.
                self._overtaken = False
                if kind == "add":
                    self._released.drop(subs)
                self._not_held(subs)
                self._doubt.update(subs)
                self._replan()
                continue
            self._doubt.difference_update(subs)
            if kind == "add":
                self._sends += 1
                self._moves += 1
                self._sent.update(dict.fromkeys(subs, self._sends))
            else:
                self._not_held(subs)
                for sub in subs:
                    self._late.pop(sub, None)
                    if sub not in self._granted:
                        self._share_of.pop(sub, None)
            now = self._clock()
            self._recent.append((now, chunk))
            while self._recent and now - self._recent[0][0] > RESEND_WINDOW_S:
                self._recent.popleft()
            if version == self._version:
                del self._plan[index]
            else:
                # A notice about another event type made the plan anew while this chunk was
                # being sent: it counted, and the plan is made once more with it.
                self._replan()

    def _fill_sent(self) -> bool:
        """Whether the fill of the session is sent: no addition of the plan outside a share
        holds a pair of it. Read from the plan, so a pair that left the grant is not waited
        for, a pair that a notice of the server took back is, and a pair that was asked after
        the session opened never counts."""
        fill = self._fill
        return not any(
            kind == "add" and share is None and not fill.isdisjoint(subs)
            for kind, _, subs, share in self._plan
        )

    async def _until(self, at: float | None) -> None:
        """Wait until the worker is woken, or until a time of its clock when one is given."""
        if at is None:
            await self._wake.wait()
        else:
            await self._first(self._sleep(max(at - self._clock(), 0.0)))

    def _next(self) -> int:
        """The chunk to send next: the first of the plan, unless its share has no room left in
        this minute; then the first whose share has room, or that has none (2026-12-08: a
        sweep's chunk that waits for its share does not hold a view's back)."""
        plan, pacer = self._plan, self._pacer
        for index, (_, _, subs, share) in enumerate(plan):
            if share is None or pacer.room(share) >= len(subs):
                return index
        return 0

    async def _turn(
        self, count: int, until: float | None = None, share: Share | None = None
    ) -> bool:
        """Wait for the pacer to let ``count`` changes through. The wait ends when something
        changes: the demand, the session, or a notice of the server (2026-11-28, WP-1.3R). It
        used to run to its end, up to a minute at the cap of changes, and until then the grant
        was the old one: a reduction was not told, and the market state served by it.

        False: the wait was ended and nothing was counted. The pacer counts the changes only
        when it returns, so a wait that is cancelled costs none. It ends at ``until`` too: a
        pair has rested then, and the grant is to be computed again."""
        return await self._first(self._pacer.acquire(count, share=share), until)

    async def _first(self, work: Awaitable[None], until: float | None = None) -> bool:
        """Wait for ``work``, for the worker to be woken, or for the time ``until`` of the
        worker's clock, whichever is first. True: the work is done; an error of it is the
        worker's. False: woken or over, and the work is cancelled."""
        turn = asyncio.ensure_future(work)
        waits = {turn, asyncio.ensure_future(self._wake.wait())}
        if until is not None:
            waits.add(asyncio.ensure_future(self._sleep(max(until - self._clock(), 0.0))))
        try:
            await asyncio.wait(waits, return_when=asyncio.FIRST_COMPLETED)
            if turn.done():
                turn.result()
                return True
            return False
        finally:
            for task in waits:
                if not task.done():
                    task.cancel()
            await asyncio.gather(*waits, return_exceptions=True)

    def _not_held(self, subs: Collection[Sub]) -> None:
        self._moves += 1
        for sub in subs:
            self._sent.pop(sub, None)

    def _refused(self, refusal: StreamRefused, kind: _Kind, count: int) -> None:
        if refusal.reason == "not_connected":
            # The next `connected` starts from an empty session and plans again.
            self._connected = False
            return
        self.cap_refusals += 1
        self._blocked = True
        LOG.error(
            "feed: the session refused %d subscriptions for its hard cap (%s); "
            "the budget and the cap do not fit. Nothing is sent until the demand changes",
            count,
            refusal.reason,
        )
