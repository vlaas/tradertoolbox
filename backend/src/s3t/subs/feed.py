"""The feed interface (SUB-01; architecture note, section 1, "Feed interface").

Everything outside ``s3t.subs`` and ``s3t.broker`` reaches the stream through a
:class:`Feed`. Decided 2026-11-23 (owner, WP-0.4 plan review):

- **Demand is declarative.** A *consumer* has a name and one priority class. It states the
  full set of pairs it wants, the most important first, and states it again when it
  changes. There is no call-by-call history. A module that needs two classes registers two
  consumers.
- **Reading is separate from asking.** A *reader* gets every batch of the event types it
  names, whoever asked for the pairs. The market state is the one reader of everything;
  the views ask and then read the market state.
- **The stream's items pass through unchanged,** with the stream's own numbers, so
  ``Gap.last_seq`` means the same thing at the session, in a recording and at a reader. The
  feed's own items carry a time and no number.
- **The connection state is in the stream** (BRK-06): the session's :class:`StreamState`
  and :class:`Gap`, and the manager's :class:`FillState`. "Resubscribing" lasts from the
  opening of a session until what was granted then, outside a share of the change budget, was
  sent (``s3t.subs.local``, "It says where it is").
- **A consumer is told of a reduction** (SUB-03) by a :class:`Reduction` item, which every
  reader gets, and by :meth:`Feed.status`. ``Demand.set`` returns nothing: the grant is
  computed a moment later, after quick changes have been gathered.
- **The feed holds what was released** (SUB-04; decided 2026-12-02, built 2026-12-03 with
  WP-1.4D). A consumer says at its registration whether its pairs are held when it lets them
  go: one whose demand follows what a person looks at is, one that a program runs through once
  is not. A held pair stays subscribed for the hold; it is not granted, so its value is not
  served, and asked for again it costs no change and has its value at once
  (``s3t.subs.released``). The chain's own grace period went with it.
- **A pair can rest before it counts** (decided 2026-12-02 and 2026-12-03, built with WP-1.4D,
  part 2). A consumer marks the pairs of its demand that follow a control that moves: the rows
  in view, a date. A marked pair is left out of the grant until it has stood in that demand
  for the rest (``[subscriptions] rest_s``) without a break, so a scroll or a date control
  asks for none of what it passes. The consumer knows which need follows a control; the feed
  knows what it holds, and keeps the clock: a marked pair that the connection holds, held
  after a release or granted to anyone, costs no change and is granted at once. A resting
  pair is no demand yet: it is in no class, and it is not cut.
- **A consumer is told of its own pairs** (:meth:`Demand.own`; proposed and built 2026-12-05,
  WP-1.5R). The status is of the whole feed: its ``pending``, ``resting`` and ``changing`` say
  that something of somebody is under way. A consumer that judged its own pairs by them waited
  for other consumers: a page that scrolls, a sweep. :class:`Own` names the exceptions among a
  consumer's own pairs, at this moment: cut by the budget, resting, not held by the connection.
  A pair of its demand in none of the three is granted and held, so its value can come. Plain
  data, no callback and no question per pair, so a socket can carry it.
- **One queueing rule.** Each reader has a bounded queue. A full queue loses the newest
  batch, counts it and tells the reader with a :class:`Lost` item. States, gaps, notices
  and the feed's own items are never lost.

The interface holds plain data and no callback, so a socket can carry it after the split.
REST stays outside it.
"""

from collections.abc import AsyncIterator, Collection, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from enum import IntEnum
from typing import Literal, Protocol

from s3t.broker.interface import EventType, StreamItem, StreamStatus, Sub
from s3t.subs.released import ReleasedUse


class Priority(IntEnum):
    """The priority classes of demand (SUB-03), the highest first. When the budget is short
    the classes give way from the end: background work first, then the recorder, then the
    views, open positions and alerts last.

    The order was decided on 2026-12-04 (owner). Until then the recorder came first. Its
    reasons: what the recorder misses can be bought from a data vendor, as long as the gap is
    known, and a person waits for a view. The value of a member is its place in the order and
    nothing else; the names of the classes on the wire and in the reports do not depend on
    it."""

    POSITIONS = 0
    """Open positions and alerts."""
    VIEWS = 1
    """Visible views."""
    RECORDER = 2
    """The recorder of the day's options. A day on which it was reduced is to say so in its
    metadata (decided 2026-12-04; with the recorder module)."""
    BACKGROUND = 3
    """Background work: surface snapshots, scanners, sweeps. Delayed first."""


@dataclass(frozen=True, slots=True)
class FillState:
    """The manager began or finished sending the granted set to a new session (BRK-06)."""

    at: datetime
    """UTC, the time of the data."""
    phase: Literal["resubscribing", "resubscribed"]
    granted: int
    pending: int
    """Changes not sent yet. Not always 0 when the fill is sent (since 2026-12-14): a chunk that
    waits for its share of the change budget, and what was asked after the session opened."""


@dataclass(frozen=True, slots=True)
class Reduction:
    """A consumer gets less than it asked for, or gets all of it again (SUB-03)."""

    at: datetime
    consumer: str
    priority: Priority
    wanted: int
    granted: int
    cut: tuple[Sub, ...]
    """The pairs not granted, in the consumer's order. Empty: the reduction is over."""


@dataclass(frozen=True, slots=True)
class Lost:
    """This reader's queue was full: so many batches did not reach it."""

    at: datetime
    """UTC. The receipt time of the last batch that was lost (2026-11-28, WP-1.3R; it was the
    time at which the reader was told). What was received from then on reached the reader."""
    batches: int


type FeedItem = StreamItem | FillState | Reduction | Lost

_NO_PAIRS: frozenset[Sub] = frozenset()


@dataclass(frozen=True)
class Own:
    """What the feed does with one consumer's own pairs at this moment: the exceptions. A pair
    of its demand that is in none of the three sets is granted and the connection holds it for
    certain, so its events come. No pair is in two of them."""

    cut: frozenset[Sub] = field(default=_NO_PAIRS)
    """Counted and not granted: the budget cuts them, as the consumer's last
    :class:`Reduction` says. A pair that was stated since the last grant is not here yet."""
    resting: frozenset[Sub] = field(default=_NO_PAIRS)
    """Marked as following a control that moves, and not counting yet: they have not stood in
    the demand for the rest, and the connection does not hold them."""
    unsent: frozenset[Sub] = field(default=_NO_PAIRS)
    """Every other pair that the connection does not hold for certain: stated since the last
    grant, granted and not sent yet, in doubt after a notice of the server, refused, or of a
    session that was lost. No value of such a pair can have come from the current holding."""


NOTHING = Own()
"""No exception: every pair of the demand is granted and held."""


class Demand(Protocol):
    """A consumer's handle on its demand."""

    @property
    def name(self) -> str: ...

    @property
    def priority(self) -> Priority: ...

    @property
    def hold(self) -> bool:
        """Whether the feed holds its pairs for a time after it let them go (SUB-04)."""
        ...

    def set(self, subs: Sequence[Sub], resting: Collection[Sub] = ()) -> None:
        """State the full wanted set, the most important pair first. It replaces what was
        stated before. Returns at once. ``resting`` names the pairs among them that follow a
        control that moves: each is granted once it has stood in this demand for the rest
        without a break, or at once when the connection holds it."""
        ...

    def own(self) -> Own:
        """What the feed does with this consumer's own pairs now. :data:`NOTHING` itself when
        every pair is granted and held. Cheap to ask at every look."""
        ...

    def close(self) -> None:
        """Want nothing any more. The name is free again."""
        ...


class Reader(Protocol):
    """The items of the feed, in order: ``async for item in reader``."""

    def __aiter__(self) -> AsyncIterator[FeedItem]: ...

    async def __anext__(self) -> FeedItem: ...

    def close(self) -> None: ...


@dataclass(frozen=True)
class ClassUse:
    """The use of one priority class (SUB-07)."""

    priority: Priority
    wanted: int
    """Different pairs the consumers of the class ask for."""
    granted: int
    """How many of them are granted, to this class or to a higher one."""
    counted: int
    """Pairs that count against the budget for this class: the ones no higher class asked
    for. The counts of all classes add up to the total."""


@dataclass(frozen=True)
class ConsumerUse:
    name: str
    priority: Priority
    wanted: int
    granted: int
    hold: bool = False
    """Whether its pairs are held when it lets them go (SUB-04)."""


@dataclass(frozen=True)
class FeedStatus:
    """The state of the feed at this moment (BRK-06, SUB-07): what WP-0.7 publishes."""

    stream: StreamStatus
    resubscribing: bool
    granted: int
    budget: int
    """Subscriptions the manager may grant: the limit less the reserve."""
    candles: int
    candle_budget: int
    sent: int
    """Pairs the current connection was sent and still holds."""
    pending: int
    """Changes not sent yet."""
    changes_last_minute: int
    change_budget: int
    """Changes the manager allows itself in any 60 s."""
    rate_errors: int
    lost: int
    """Batches lost by full reader queues, over all readers."""
    classes: tuple[ClassUse, ...]
    consumers: tuple[ConsumerUse, ...]
    released: ReleasedUse
    """The pairs that nothing asks for and the connection still holds for a time (SUB-04). They
    are among ``sent`` and not among ``granted``."""
    resting: int = 0
    """Pairs that are asked for and do not count yet: they have not stood in their demand for
    the rest. Not among ``granted``, and in no class."""
    changing: bool = False
    """A demand was stated and the grant is not computed from it yet: the gathering time has
    not passed. ``granted``, ``pending`` and the uses are those of the grant before."""


class Feed(Protocol):
    def start(self) -> None:
        """Begin connecting. Returns at once."""
        ...

    def consumer(
        self, name: str, priority: Priority, *, hold: bool = False, share: float | None = None
    ) -> Demand:
        """Register a consumer. Inside a class the one registered first keeps its pairs
        when the budget is short. With ``hold`` the feed keeps a pair that it lets go
        subscribed for the hold (SUB-04), when no other consumer asks for it: say so for a
        demand that follows what a person looks at, and not for a recording or a sweep, whose
        releases would push everything else out. A pair of several consumers is held when
        one that asks for the hold was among the last to want it.

        With ``share`` (a fraction of the change budget) the changes of the pairs that only
        such consumers want take at most that much of any minute, and go after the other
        pairs of the class: a reserve for the others (2026-12-08: the sweeps of the open
        interest, half). A share must hold a message of changes."""
        ...

    def reader(
        self,
        name: str,
        *,
        events: Collection[EventType] | None = None,
        maxsize: int = 2000,
    ) -> Reader:
        """A reader of the feed's items from now on. ``events`` limits the batches to these
        event types; every other kind of item always comes. ``maxsize`` is the number of
        batches the queue holds."""
        ...

    async def regranted(self) -> None:
        """Wait until the demand as it stands has been through a grant: at once when no change
        of it waits for one, and for the feed's gathering time otherwise. A pair that rests is
        not waited for. The values of the pairs that the connection still held are served from
        then on (SUB-04)."""
        ...

    def granted(self) -> Sequence[Sub]:
        """The pairs granted now, to any consumer. A value of a pair that is not among them
        is not live: it was released, or cut by the budget. A released pair that the feed still
        holds is not among them."""
        ...

    def held(self) -> Mapping[Sub, int]:
        """The pairs the current connection holds for certain, each with the number of the
        send that added it. A pair among them that is not granted any more still gets its
        events, until its removal is sent. The number tells one holding from the next: a value
        received under one number is the connection's current one while the pair is held under
        the same number (2026-11-28, WP-1.3R). Read it, do not change it."""
        ...

    async def settled(self) -> None:
        """Wait until every change asked so far has been sent on an open session."""
        ...

    def status(self) -> FeedStatus: ...

    async def aclose(self) -> None: ...
