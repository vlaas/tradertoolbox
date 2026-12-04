"""The messages of one browser connection, whatever carries them (API-03, API-04, API-08).

A :class:`Connection` reads the client's messages and runs one task per subscription. It knows a
:class:`Carrier`, which moves whole messages, and a :class:`Codec`, which makes them; it does not
know that the carrier is a WebSocket (``s3t.api.ws``). A test of the repository holds that nothing
of the web framework is imported here.

Decided 2026-11-27 (owner, WP-0.7 review):

- **Two codecs, the same messages:** Protocol Buffers, and their canonical JSON for people. The
  client chooses when it connects.
- **A subscription has a number** that the client chooses. The numbers rise and are used once, so a
  late message of one subscription is never taken for another's. Unknown fields are ignored, as
  Protocol Buffers do.
- **A slow client gets fewer messages, not late ones.** A topic sends the state as it is when the
  connection is free again; nothing is queued. A client that takes nothing for a while is given up.
- **A topic that fails** ends its subscription with a message and is logged. The others go on.
- **What cannot be read** ends the connection, because nothing after it can be trusted.
- **A heartbeat** goes out every few seconds, so that a client can tell silence from a lost
  connection. A browser is not told when its network has gone.

Added 2026-12-04 (WP-1.4D, part 2; decided 2026-12-02 and 2026-12-03, owner):

- **A subscription can be asked for something else while it runs** (``Change``). It has a
  :class:`Mailbox` that holds the newest change the topic has not taken; nothing is queued. A
  change of another topic than the subscription's ends the subscription as invalid, and so does
  one that the topic cannot serve. A change for a number that is not running is ignored.
- **A hidden page gives up what it shows** (``Page``; decision 7). ``hidden_s`` after the client
  said that its page is hidden, the subscriptions of the topics that ask the broker for what a
  page shows (:attr:`Topic.shown`) end as ``HIDDEN``, and a new one is refused the same way until
  the client says that the page is shown. The time runs on the connection's clock, and from the
  first word: said again, it does not start again. The feed holds the pairs for its own hold
  after that (SUB-04), so a return within both times costs no subscription change.

Nothing of a connection stays when it ends: a client that comes back says what it wants and gets
snapshots.
"""

import asyncio
import contextlib
import itertools
import logging
from collections.abc import Awaitable, Callable, Coroutine, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Protocol

from google.protobuf import json_format
from google.protobuf.message import DecodeError

from s3t.api.rows import micros
from s3t.broker.limits import Sleep
from s3t.system.features import Feature
from s3t.wire.v1.channel_pb2 import (
    BYE_KIND_PROTOCOL,
    BYE_KIND_SESSION_ENDED,
    REFUSAL_KIND_FAILED,
    REFUSAL_KIND_HIDDEN,
    REFUSAL_KIND_INVALID,
    REFUSAL_KIND_UNAVAILABLE,
    REFUSAL_KIND_UNKNOWN_TOPIC,
    Bye,
    ByeKind,
    Change,
    ClientMessage,
    Heartbeat,
    RefusalKind,
    Refused,
    ServerMessage,
    Subscribe,
)

HEARTBEAT_S = 5.0
SEND_TIMEOUT_S = 30.0
BYE_TIMEOUT_S = 2.0
MOST_SUBSCRIPTIONS = 64
HIDDEN_S = 10.0
"""A page that is hidden gives up what it shows after this time (``[server] hidden_s``)."""
HIDDEN = "the page is hidden"

LOG = logging.getLogger(__name__)

type Data = bytes | str
"""One whole message: bytes are Protocol Buffers, text is JSON."""


class CarrierClosed(Exception):
    """The other side is gone, or takes nothing any more."""


class Carrier(Protocol):
    async def receive(self) -> Data:
        """The next message. Raises :class:`CarrierClosed`."""
        ...

    async def send(self, data: Data) -> None:
        """Hand over a message; waits while the other side is behind. Raises
        :class:`CarrierClosed`."""
        ...


class Unreadable(Exception):
    """A message of the client cannot be read."""


class Codec(Protocol):
    def encode(self, message: ServerMessage) -> Data: ...

    def decode(self, data: Data) -> ClientMessage:
        """Raises :class:`Unreadable`."""
        ...


class BinaryCodec:
    """Protocol Buffers: normal use."""

    def encode(self, message: ServerMessage) -> Data:
        return message.SerializeToString()

    def decode(self, data: Data) -> ClientMessage:
        if isinstance(data, str):
            raise Unreadable("text where bytes belong")
        try:
            return ClientMessage.FromString(data)
        except DecodeError:
            raise Unreadable("not a message") from None


class JsonCodec:
    """Canonical proto3 JSON of the same messages, for people (API-04)."""

    def encode(self, message: ServerMessage) -> Data:
        return json_format.MessageToJson(message, indent=None)

    def decode(self, data: Data) -> ClientMessage:
        if isinstance(data, bytes):
            raise Unreadable("bytes where text belongs")
        try:
            return json_format.Parse(data, ClientMessage(), ignore_unknown_fields=True)
        except (json_format.ParseError, RecursionError):
            raise Unreadable("not a message") from None


# ---------------------------------------------------------------------- topics

type Emit = Callable[[ServerMessage], Awaitable[None]]
"""Sends a message of the subscription; its number is filled in."""


class TopicRefused(Exception):
    """The subscription cannot be served."""

    def __init__(self, kind: RefusalKind, reason: str) -> None:
        super().__init__(reason)
        self.kind, self.reason = kind, reason


class Mailbox:
    """What the client says to one subscription while it runs: the newest ``Change`` that the
    topic has not taken. A change that the next one overtakes is never served, as a state that
    the next one overtakes is never sent."""

    def __init__(self) -> None:
        self._change: Change | None = None
        self._event = asyncio.Event()

    def put(self, change: Change) -> None:
        self._change = change
        self._event.set()

    async def take(self) -> Change:
        """The newest change, as soon as there is one."""
        while self._change is None:
            self._event.clear()
            await self._event.wait()
        change, self._change = self._change, None
        return change


class Topic(Protocol):
    @property
    def feature(self) -> Feature | None:
        """The feature the topic serves (GEN-04); None for one of the process itself."""
        ...

    @property
    def shown(self) -> bool:
        """Whether it asks the broker for what a page shows. Such a subscription ends when the
        page is hidden, and none is opened while it is (decision 7 of 2026-12-02)."""
        ...

    async def run(self, request: Subscribe, emit: Emit, name: str, mailbox: Mailbox) -> None:
        """Serve one subscription until it is cancelled. ``name`` is its own in the process.
        ``mailbox`` has the changes that the client asks of it; a topic that takes none leaves
        it alone. Raises :class:`TopicRefused`."""
        ...


class Work:
    """What goes on beside the sending of a topic. Each piece wakes the sending when it has
    something, and one that fails ends it: a topic must not fall silent."""

    def __init__(self) -> None:
        self._ready = asyncio.Event()
        self._tasks: list[asyncio.Task[None]] = []
        self._failure: BaseException | None = None

    def start(self, work: Coroutine[Any, Any, None]) -> None:
        task = asyncio.create_task(work)
        self._tasks.append(task)
        task.add_done_callback(self._done)

    def _done(self, task: asyncio.Task[None]) -> None:
        if not task.cancelled() and (failure := task.exception()) is not None:
            self._failure = failure
            self.wake()

    def wake(self) -> None:
        self._ready.set()

    async def wait(self) -> None:
        """Until something woke it."""
        await self._ready.wait()
        self._ready.clear()
        if self._failure is not None:
            raise self._failure

    async def aclose(self) -> None:
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)


async def unless[T](work: Coroutine[Any, Any, T], beside: asyncio.Task[None]) -> T:
    """The result of ``work``, unless the task beside it ends first: then ``work`` is cancelled
    and what the task failed with is raised. For a topic whose sending waits in one place while
    something else of it can fail."""
    task = asyncio.ensure_future(work)
    try:
        await asyncio.wait({task, beside}, return_when=asyncio.FIRST_COMPLETED)
        if beside.done():
            beside.result()
            raise RuntimeError("the work beside the sending has ended")
        return task.result()
    finally:
        if not task.done():
            task.cancel()
        await asyncio.gather(task, return_exceptions=True)


# ---------------------------------------------------------------------- the connection


@dataclass(eq=False)
class _Subscription:
    topic: str
    """The name of its field in ``Subscribe``; empty for one this backend does not know."""
    mailbox: Mailbox = field(default_factory=Mailbox)
    stopped: asyncio.Event = field(default_factory=asyncio.Event)
    why: TopicRefused | None = None
    shown: bool = False
    """Its topic asks the broker for what a page shows; set when the topic is known."""
    task: asyncio.Task[None] | None = None

    def stop(self, kind: RefusalKind, reason: str) -> None:
        """End it from outside its topic, with a word to the client. Returns at once."""
        if self.why is None:
            self.why = TopicRefused(kind, reason)
            self.stopped.set()


class Connection:
    def __init__(
        self,
        carrier: Carrier,
        codec: Codec,
        topics: Mapping[str, Topic],
        *,
        number: int,
        data_time: Callable[[], datetime],
        refusal: Callable[[Feature], Awaitable[str | None]],
        sleep: Sleep = asyncio.sleep,
        send_timeout: float = SEND_TIMEOUT_S,
        hidden_s: float = HIDDEN_S,
        ended_hidden: Callable[[int], None] | None = None,
    ) -> None:
        self._ended_hidden = ended_hidden
        self._carrier, self._codec, self._topics = carrier, codec, topics
        self._number, self._data_time, self._refusal = number, data_time, refusal
        self._sleep, self._send_timeout, self._hidden_s = sleep, send_timeout, hidden_s
        self._sending = asyncio.Lock()
        self._ended = asyncio.Event()
        self._bye: Bye | None = None
        self._last_id = 0
        self._subs: dict[int, _Subscription] = {}
        self._hidden = False
        """The page was hidden for its time: what it shows has ended and is not opened."""
        self._hiding: asyncio.Task[None] | None = None
        """The page is hidden and its time runs."""

    def __repr__(self) -> str:
        return f"Connection({self._number}, {len(self._subs)} subscriptions)"

    @property
    def hidden(self) -> bool:
        """Its page was hidden for its time: what it shows has ended."""
        return self._hidden

    async def run(self) -> None:
        """Until the carrier is closed or the connection is ended. Raises nothing."""
        parts = [
            asyncio.create_task(self._read()),
            asyncio.create_task(self._beat()),
            asyncio.create_task(self._until_ended()),
        ]
        try:
            await asyncio.wait(parts, return_when=asyncio.FIRST_COMPLETED)
        finally:
            tasks = [*parts, *(s.task for s in self._subs.values() if s.task is not None)]
            if self._hiding is not None:
                tasks.append(self._hiding)
            for task in tasks:
                task.cancel()
            for result in await asyncio.gather(*tasks, return_exceptions=True):
                if isinstance(result, Exception) and not isinstance(result, CarrierClosed):
                    LOG.error("connection %d failed", self._number, exc_info=result)
        if self._bye is not None:
            with contextlib.suppress(CarrierClosed):
                await self._send(ServerMessage(bye=self._bye), BYE_TIMEOUT_S)

    def end(self, kind: ByeKind, reason: str) -> None:
        """End the connection, with a word to the client. Returns at once."""
        if self._bye is None:
            self._bye = Bye(kind=kind, reason=reason)
        self._ended.set()

    async def _until_ended(self) -> None:
        await self._ended.wait()

    async def _send(self, message: ServerMessage, within: float) -> None:
        data = self._codec.encode(message)
        async with self._sending:  # one message at a time, in order
            try:
                async with asyncio.timeout(within):
                    await self._carrier.send(data)
            except TimeoutError:
                # Closing would wait for the same thing as the sending did.
                raise CarrierClosed("the client takes nothing") from None

    async def _beat(self) -> None:
        while True:
            await self._sleep(HEARTBEAT_S)
            beat = Heartbeat(data_time_us=micros(self._data_time()))
            await self._send(ServerMessage(heartbeat=beat), self._send_timeout)

    # ------------------------------------------------------------------ the client's messages

    async def _read(self) -> None:
        while not self._ended.is_set():
            data = await self._carrier.receive()
            try:
                message = self._codec.decode(data)
            except Unreadable as e:
                self._protocol_error(str(e))
                return
            body = message.WhichOneof("body")
            if body == "subscribe":
                self._open(message.subscribe)
            elif body == "unsubscribe":
                self._close(message.unsubscribe.id)
            elif body == "change":
                self._change(message.change)
            elif body == "page":
                self._page(message.page.hidden)
            # Anything else is of a newer client; a known message is never without a body.

    def _protocol_error(self, reason: str) -> None:
        LOG.warning("connection %d: %s", self._number, reason)
        self.end(BYE_KIND_PROTOCOL, reason)

    def _open(self, request: Subscribe) -> None:
        if request.id <= self._last_id:
            self._protocol_error("the numbers of the subscriptions do not rise")
            return
        self._last_id = request.id
        full = len(self._subs) >= MOST_SUBSCRIPTIONS
        sub = _Subscription(request.WhichOneof("topic") or "")
        task = asyncio.create_task(
            self._serve(request, full, sub), name=f"subscription-{request.id}"
        )
        sub.task = task
        self._subs[request.id] = sub
        task.add_done_callback(lambda _: self._subs.pop(request.id, None))

    def _close(self, number: int) -> None:
        sub = self._subs.get(number)  # it may have ended by itself
        if sub is not None and sub.task is not None:
            sub.task.cancel()

    def _change(self, change: Change) -> None:
        sub = self._subs.get(change.id)
        if sub is None:
            return  # it may have ended by itself
        topic = change.WhichOneof("topic")
        if topic is None or topic != sub.topic:
            asked = "this change" if topic is None else f"a change of {topic}"
            reason = f"a subscription to {sub.topic or 'this topic'} does not take {asked}"
            sub.stop(REFUSAL_KIND_INVALID, reason)
            return
        sub.mailbox.put(change)

    # ------------------------------------------------------------------ the page

    def _page(self, hidden: bool) -> None:
        if not hidden:
            self._hidden = False
            if self._hiding is not None:
                self._hiding.cancel()
                self._hiding = None
        elif not self._hidden and self._hiding is None:
            self._hiding = asyncio.create_task(self._hide(), name=f"hiding-{self._number}")

    async def _hide(self) -> None:
        await self._sleep(self._hidden_s)
        self._hiding = None
        self._hidden = True
        ended = 0
        for sub in tuple(self._subs.values()):
            if sub.shown:
                sub.stop(REFUSAL_KIND_HIDDEN, HIDDEN)
                ended += 1
        if ended and self._ended_hidden is not None:
            self._ended_hidden(ended)

    # ------------------------------------------------------------------ one subscription

    async def _serve(self, request: Subscribe, full: bool, sub: _Subscription) -> None:
        async def emit(message: ServerMessage) -> None:
            message.id = request.id
            await self._send(message, self._send_timeout)

        try:
            try:
                if full:
                    reason = f"a connection has at most {MOST_SUBSCRIPTIONS} subscriptions"
                    raise TopicRefused(REFUSAL_KIND_INVALID, reason)
                topic = await self._topic(request)
                sub.shown = topic.shown
                if self._hidden and topic.shown:
                    raise TopicRefused(REFUSAL_KIND_HIDDEN, HIDDEN)
                name = f"{self._number}:{request.id}"
                await self._until_stopped(topic.run(request, emit, name, sub.mailbox), sub)
                raise TopicRefused(REFUSAL_KIND_FAILED, "the topic has ended")
            except TopicRefused as e:
                await emit(ServerMessage(refused=Refused(kind=e.kind, reason=e.reason)))
            except CarrierClosed:
                raise
            except Exception:
                LOG.exception("subscription %d:%d failed", self._number, request.id)
                reason = "the topic failed; the log of the backend has the error"
                await emit(ServerMessage(refused=Refused(kind=REFUSAL_KIND_FAILED, reason=reason)))
        except CarrierClosed:
            self._ended.set()

    async def _until_stopped(self, work: Coroutine[Any, Any, None], sub: _Subscription) -> None:
        """Run a topic until it ends or its subscription is stopped from outside: then the topic
        is cancelled, so that it lets go of what it holds, and the reason is raised."""
        run = asyncio.ensure_future(work)
        stopped = asyncio.ensure_future(sub.stopped.wait())
        try:
            await asyncio.wait({run, stopped}, return_when=asyncio.FIRST_COMPLETED)
            if sub.why is not None:
                raise sub.why
            run.result()
        finally:
            for task in (run, stopped):
                if not task.done():
                    task.cancel()
            await asyncio.gather(run, stopped, return_exceptions=True)

    async def _topic(self, request: Subscribe) -> Topic:
        topic = self._topics.get(request.WhichOneof("topic") or "")
        if topic is None:
            raise TopicRefused(REFUSAL_KIND_UNKNOWN_TOPIC, "the backend does not know the topic")
        if topic.feature is not None:
            why = await self._refusal(topic.feature)
            if why is not None:
                raise TopicRefused(REFUSAL_KIND_UNAVAILABLE, why)
        return topic


@dataclass(frozen=True)
class PagesUse:
    """The connected pages, for the status."""

    open: int = 0
    hidden: int = 0
    """Pages that were hidden for their time: what they show has ended."""
    ended: int = 0
    """Subscriptions ended because their page was hidden, since the start."""


class Connections:
    """The open connections, by the login session that opened them."""

    def __init__(self) -> None:
        self._open: dict[str, set[Connection]] = {}
        self._numbers = itertools.count(1)
        self._ended_hidden = 0

    def __len__(self) -> int:
        return sum(map(len, self._open.values()))

    def next_number(self) -> int:
        """A number for a connection, its own in the process."""
        return next(self._numbers)

    def count_hidden(self, ended: int) -> None:
        """A page was hidden for its time and so many of its subscriptions ended."""
        self._ended_hidden += ended

    def pages(self) -> PagesUse:
        """The connected pages, for the status: what judging the hidden time needs."""
        every = [c for held in self._open.values() for c in held]
        return PagesUse(
            open=len(every), hidden=sum(1 for c in every if c.hidden), ended=self._ended_hidden
        )

    def add(self, session_id: str, connection: Connection) -> None:
        self._open.setdefault(session_id, set()).add(connection)

    def remove(self, session_id: str, connection: Connection) -> None:
        held = self._open.get(session_id, set())
        held.discard(connection)
        if not held:
            self._open.pop(session_id, None)

    def end(self, session_id: str) -> None:
        """The login session has ended. Returns at once."""
        for connection in tuple(self._open.get(session_id, ())):
            connection.end(BYE_KIND_SESSION_ENDED, "the login session has ended")
