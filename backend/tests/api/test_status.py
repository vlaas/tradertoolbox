"""The ``status`` topic: the stream, the use of the subscriptions, the REST state and the mark of
the data (BRK-06, BRK-09, SUB-07, GEN-03, GEN-11; API-05)."""

from dataclasses import fields, replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any, get_args

import pytest

from s3t.analysis import ticket as ticket_module
from s3t.api import status as wire
from s3t.api.channel import PagesUse
from s3t.api.topics import REFRESH_S
from s3t.broker.fake.clock import VirtualClock
from s3t.broker.interface import (
    BrokerDetail,
    BrokerState,
    BrokerStatus,
    DataSource,
    EventType,
    Gap,
    StreamPhase,
    StreamStatus,
    Sub,
)
from s3t.secrets import REDACTOR
from s3t.subs.feed import ClassUse, ConsumerUse, FeedStatus, Priority
from s3t.subs.released import ReleasedUse
from s3t.wire.v1 import status_pb2 as pb
from s3t.wire.v1.channel_pb2 import ServerMessage

from .conftest import ASOF, ApiRig, Socket, make_config, running

pytestmark = pytest.mark.anyio

AT = datetime(2026, 11, 20, 15, 0, tzinfo=UTC)
US = AT.timestamp() * 1e6
GAP = Gap(9, 8, AT, AT + timedelta(seconds=3), "lost")
STREAM = StreamStatus(
    phase="stalled", since=AT, reason="silent", connected_at=AT + timedelta(seconds=1),
    last_data_at=AT + timedelta(seconds=2), reconnects=3, stalled=True, stalls=4, last_gap=GAP,
    subscribed=5,
    candles=6, limit=7, candle_limit=8, aggregation_period=0.5, parse_errors=9, sink_errors=10,
    ignored_events=11,
)  # fmt: skip
FEED = FeedStatus(
    stream=STREAM, resubscribing=True, granted=1, budget=2, candles=3, candle_budget=4, sent=5,
    pending=6, changes_last_minute=7, change_budget=8, rate_errors=9, lost=10,
    classes=(ClassUse(Priority.VIEWS, 11, 12, 13),),
    consumers=(ConsumerUse("a view", Priority.VIEWS, 14, 15, True),),
    released=ReleasedUse(
        pairs=16, bound=17, hold_s=18.5, taken_again=19, aged=20, over_bound=21, for_budget=22,
        dropped=23,
    ),
    resting=24,
)  # fmt: skip
BROKER = BrokerStatus(
    state="retrying", since=AT - timedelta(seconds=30), last_error="why", last_error_at=AT,
    rate=2.5, burst=4, requests_last_minute=5, held_until=AT + timedelta(seconds=9),
    rate_limited=6,
    detail=(
        BrokerDetail("Access token", "due"),
        BrokerDetail("Token renews from", "", AT - timedelta(seconds=60)),
    ),
)  # fmt: skip


def statuses(socket: Socket, number: int = 1) -> list[pb.Status]:
    return [m.status for m in socket.of(number)]


def names(message: Any) -> set[str]:
    return {f.name for f in message.DESCRIPTOR.fields}


# ---------------------------------------------------------------------- the message


def test_every_field_of_the_records_reaches_the_message() -> None:
    """A field that is added to a record is added here, or left out by name."""
    stream = {f.name for f in fields(StreamStatus)}
    left_out = {"subscribed", "candles", "limit", "candle_limit"}  # the manager's figures say it
    # faults of the parsing: the health route. The loop's errors are on the wire (WP-1.3R).
    left_out |= {"parse_errors", "sink_errors", "ignored_events"}
    on_wire = {name.removesuffix("_us") for name in names(pb.StreamState)}
    assert stream - left_out == on_wire - {"resubscribing"}

    feed = {f.name for f in fields(FeedStatus)}
    # refused_messages is the manager's own count, beside the feed's status (WP-1.3R)
    # the rest and the pages are the configuration's and the API's own, beside it (WP-1.5)
    on_wire = names(pb.Subscriptions) - {"refused_messages", "rest_s", "pages"}
    # A grant that is being computed lasts no time a person could read: the health route has
    # it (WP-1.4D, part 2). What rests, the use per consumer and why a released pair went are on
    # the wire since WP-1.5, part 2: judging the rest, the hold and the bound needs them.
    assert feed - {"stream", "resubscribing", "changing"} == on_wire
    use = {"demand_class" if f.name == "priority" else f.name for f in fields(ClassUse)}
    assert use == names(pb.ClassUse)
    consumer = {"demand_class" if f.name == "priority" else f.name for f in fields(ConsumerUse)}
    assert consumer == names(pb.ConsumerUse)
    assert {f.name for f in fields(ReleasedUse)} == names(pb.Released)
    assert {f.name for f in fields(PagesUse)} == names(pb.Pages) - {"hidden_s"}

    # The broker's connection is the neutral record whole, its last error included (WP-1.3R,
    # part 2: until then the wire carried the state of Tastytrade's access token).
    broker = {f.name for f in fields(BrokerStatus)}
    assert broker == {name.removesuffix("_us") for name in names(pb.BrokerState)}
    detail = {f.name for f in fields(BrokerDetail)}
    assert detail == {name.removesuffix("_us") for name in names(pb.BrokerDetail)}


def test_the_values_of_the_records() -> None:
    stream = wire.stream(STREAM, resubscribing=True)
    assert stream.phase == pb.STREAM_PHASE_STALLED and stream.reason == "silent"
    assert (stream.since_us, stream.connected_at_us, stream.last_data_at_us) == (
        US,
        US + 1e6,
        US + 2e6,
    )
    assert (stream.reconnects, stream.stalls) == (3, 4)
    assert stream.resubscribing and stream.stalled
    gap = stream.last_gap
    assert (gap.since_us, gap.until_us, gap.reason) == (US, US + 3e6, "lost")
    assert stream.aggregation_period == 0.5
    assert wire.stream(replace(STREAM, loop_errors=3), resubscribing=True).loop_errors == 3

    use = wire.subscriptions(
        FEED, refused_messages=16, rest_s=1.5, pages=PagesUse(open=3, hidden=2, ended=7), hidden_s=9
    )
    apart = {"classes", "refused_messages", "released", "consumers", "rest_s", "pages"}
    for name in names(pb.Subscriptions) - apart:
        assert getattr(use, name) == getattr(FEED, name), name
    assert (use.refused_messages, use.rest_s) == (16, 1.5)
    pages = use.pages
    assert (pages.open, pages.hidden, pages.ended, pages.hidden_s) == (3, 2, 7, 9)
    (consumer,) = use.consumers
    assert (consumer.name, consumer.demand_class) == ("a view", pb.DEMAND_CLASS_VIEWS)
    assert (consumer.wanted, consumer.granted, consumer.hold) == (14, 15, True)
    assert wire.subscriptions(FEED).pages.open == 0  # without the API's count: nothing
    for name in names(pb.Released):
        assert getattr(use.released, name) == getattr(FEED.released, name), name
    (views,) = use.classes
    assert views.demand_class == pb.DEMAND_CLASS_VIEWS
    assert (views.wanted, views.granted, views.counted) == (11, 12, 13)

    broker = wire.broker(BROKER)
    assert broker.state == pb.BROKER_PHASE_RETRYING and broker.last_error == "why"
    assert (broker.since_us, broker.last_error_at_us) == (US - 30e6, US)
    assert (broker.rate, broker.burst, broker.held_until_us) == (2.5, 4, US + 9e6)
    assert (broker.requests_last_minute, broker.rate_limited) == (5, 6)
    # The broker's own detail, as it was given: the names and the texts are not the application's.
    token, renews = broker.detail
    assert (token.name, token.text, token.HasField("at_us")) == ("Access token", "due", False)
    assert (renews.name, renews.text, renews.at_us) == ("Token renews from", "", US - 60e6)


def test_what_is_missing_is_unset_and_not_zero() -> None:
    empty = replace(
        STREAM, since=None, reason=None, connected_at=None, last_data_at=None, last_gap=None,
        aggregation_period=None,
    )  # fmt: skip
    stream = wire.stream(empty, resubscribing=False)
    for name in (
        "since_us",
        "connected_at_us",
        "last_data_at_us",
        "last_gap",
        "aggregation_period",
    ):
        assert not stream.HasField(name), name
    none = replace(BROKER, since=None, last_error=None, last_error_at=None, held_until=None)
    broker = wire.broker(none)
    for name in ("since_us", "last_error_at_us", "held_until_us"):
        assert not broker.HasField(name), name
    assert broker.last_error == "" and not broker.detail[0].HasField("at_us")


@pytest.mark.parametrize(
    ("mapping", "known", "enum"),
    [
        (wire.PHASES, get_args(StreamPhase.__value__), pb.StreamPhase),
        (wire.BROKER, get_args(BrokerState.__value__), pb.BrokerPhase),
        (wire.CLASSES, tuple(Priority), pb.DemandClass),
        (wire.SOURCES, ("live", "fake", "replay"), pb.SourceKind),
    ],
)
def test_every_word_has_its_value_and_no_two_share_one(
    mapping: Any, known: tuple[Any, ...], enum: Any
) -> None:
    assert set(mapping) == set(known) and len(set(mapping.values())) == len(known)
    assert set(mapping.values()) == set(enum.values()) - {0}


def test_the_mark_of_the_data() -> None:
    """GEN-11."""
    assert wire.source(DataSource("live")) == pb.Source(kind=pb.SOURCE_KIND_LIVE)
    fake = wire.source(DataSource("fake"))
    assert (fake.kind, fake.mark) == (pb.SOURCE_KIND_FAKE, "SYNTHETIC DATA")
    replay = wire.source(DataSource("replay", date(2026, 11, 20)))
    assert (replay.kind, replay.mark) == (pb.SOURCE_KIND_REPLAY, "REPLAY 2026-11-20")
    assert replay.recorded_on == "2026-11-20"


def test_every_text_is_redacted_once_more() -> None:
    secret = "canary-status-text-77e1"
    REDACTOR.register(secret)
    stream = wire.stream(
        replace(STREAM, reason=f"lost {secret}", last_gap=replace(GAP, reason=secret)),
        resubscribing=False,
    )
    told = replace(
        BROKER,
        last_error=f"grant {secret}",
        detail=(BrokerDetail("Access token", f"refused {secret}"),),
    )
    broker = wire.broker(told)
    for message in (stream, broker):
        assert secret.encode() not in message.SerializeToString()
    assert "***" in stream.reason and "***" in stream.last_gap.reason
    assert "***" in broker.last_error and "***" in broker.detail[0].text


def test_what_trembles_is_not_a_change() -> None:
    """The broker client computes an instant from two clocks each time it is asked."""

    def status(**change: Any) -> pb.Status:
        return pb.Status(broker=wire.broker(replace(BROKER, **change)), data_time_us=1.0)

    def renews(at: datetime) -> tuple[BrokerDetail, ...]:
        return (BROKER.detail[0], BrokerDetail("Token renews from", "", at))

    us = timedelta(microseconds=1)
    assert wire.same(status(), status(held_until=AT + timedelta(seconds=9) + 900 * us))
    assert wire.same(status(), status(detail=renews(AT - timedelta(seconds=60) + 900 * us)))
    assert wire.same(status(), status(requests_last_minute=99))
    assert not wire.same(status(), status(detail=renews(AT + timedelta(minutes=15))))
    assert not wire.same(status(), status(detail=BROKER.detail[:1]))
    assert not wire.same(status(), status(held_until=None))
    assert not wire.same(status(), status(state="refused"))
    assert not wire.same(status(), status(detail=(BrokerDetail("Access token", "valid"),)))


# ---------------------------------------------------------------------- the topic


async def test_the_snapshot(rig: ApiRig) -> None:
    await rig.log_in()
    socket = await rig.socket()
    number = socket.subscribe(status={})
    await rig.clock.settle()
    (message,) = socket.of(number)
    status = message.status
    assert message.snapshot and status.source.mark == "SYNTHETIC DATA" and status.account == "main"
    assert status.data_time_us == rig.clock.wall().timestamp() * 1e6
    assert status.stream.phase == pb.STREAM_PHASE_CONNECTED
    assert status.stream.aggregation_period == 0.5
    assert (status.subscriptions.budget, status.subscriptions.granted) == (10_000, 0)
    assert status.broker.state == pb.BROKER_PHASE_READY and status.broker.rate == 2.0
    assert status.broker.HasField("since_us") and not status.broker.last_error
    # What Tastytrade's client says of its session reaches the app as text it does not know.
    detail = {d.name: d for d in status.broker.detail}
    assert detail["Access token"].text == "valid" and detail["Renewals"].text == "1"
    assert detail["Token renews from"].HasField("at_us")
    assert (status.stream.loop_errors, status.subscriptions.refused_messages) == (0, 0)
    assert status.HasField("live_since_us")


async def test_a_models_failures_are_in_the_status_and_in_the_health_route(
    rig: ApiRig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The rule of the evaluation (WP-1.5R, part 1): an error of a model stays on its numbers
    and is counted. The count was in no status. It is one figure of the process: the status of
    the app and the health route say the same, and a change of it is a change of the status."""
    await rig.log_in()
    socket = await rig.socket()
    number = socket.subscribe(status={})
    await rig.clock.settle()
    before = ticket_module.model_failures()  # of the process: other tests make models fail
    assert socket.of(number)[-1].status.model_failures == before
    assert (await rig.http.get("/api/health")).json()["tickets"]["model_failures"] == before
    seen = len(socket.of(number))
    monkeypatch.setattr(ticket_module, "_failures", before + 3)
    await rig.pass_time(6)
    told = socket.of(number)[seen:]
    assert told and told[-1].status.model_failures == before + 3
    health = (await rig.http.get("/api/health")).json()
    assert health["tickets"]["model_failures"] == before + 3
    await socket.close()


async def test_the_use_per_class_follows_the_demand(rig: ApiRig) -> None:
    """SUB-07."""
    await rig.log_in()
    socket = await rig.socket()
    socket.subscribe(status={})
    socket.subscribe(quotes={"symbol": ["SPY", "SPX"]})
    await rig.pass_time(1.5)
    use = statuses(socket)[-1].subscriptions
    assert (use.granted, use.sent, use.pending) == (6, 6, 0)
    by_class = {c.demand_class: (c.wanted, c.granted, c.counted) for c in use.classes}
    assert by_class[pb.DEMAND_CLASS_VIEWS] == (6, 6, 6)
    socket.unsubscribe(2)
    await rig.pass_time(1.5)
    use = statuses(socket)[-1].subscriptions
    # Let go, and held by the feed for its hold (SUB-04): not granted, still sent.
    assert (use.granted, use.sent) == (0, 6)
    assert (use.released.pairs, use.released.bound, use.released.hold_s) == (6, 1000, 15.0)
    socket.subscribe(quotes={"symbol": ["SPY"]})
    await rig.pass_time(1.5)
    use = statuses(socket)[-1].subscriptions
    assert (use.granted, use.released.pairs, use.released.taken_again) == (3, 3, 3)
    await rig.pass_time(15)
    use = statuses(socket)[-1].subscriptions
    assert (use.granted, use.sent, use.released.pairs) == (3, 3, 0)


async def test_a_loss_is_published_and_the_way_back(rig: ApiRig) -> None:
    """BRK-06: disconnected, resubscribing, the gap, connected."""
    # Enough to be sent that the filling of a new session takes seconds.
    demand = rig.backend.feed.consumer("test", Priority.VIEWS)
    demand.set([Sub(f"NO{n}", EventType.QUOTE) for n in range(900)])
    await rig.log_in()
    socket = await rig.socket()
    socket.subscribe(status={})
    socket.subscribe(quotes={"symbol": ["SPY"]})
    await rig.pass_time(10)
    before = len(statuses(socket))
    rig.fake.dxlink.refuse_connects = 1
    rig.fake.dxlink.drop()
    await rig.clock.settle()
    lost = statuses(socket)[before]  # at once, not at the next look
    assert lost.stream.phase == pb.STREAM_PHASE_DISCONNECTED and lost.stream.reason
    assert not lost.HasField("live_since_us")  # nothing is live (UI-05)
    await rig.pass_time(20)
    after = statuses(socket)[before:]
    seen = [(s.stream.phase, s.stream.resubscribing) for s in after]
    assert (pb.STREAM_PHASE_CONNECTED, True) in seen
    last = after[-1]
    assert last.stream.phase == pb.STREAM_PHASE_CONNECTED and not last.stream.resubscribing
    assert last.stream.reconnects == 1 and last.stream.last_gap.reason
    assert last.live_since_us == last.stream.connected_at_us > lost.stream.since_us


async def test_a_stall_is_published(rig: ApiRig) -> None:
    """BRK-06. The phase lasts no time, so a mark says it until data comes again: also while the
    next session is open and as silent as the one before."""
    await rig.log_in()
    socket = await rig.socket()
    socket.subscribe(status={})
    socket.subscribe(quotes={"symbol": ["SPY"]})
    await rig.pass_time(2)
    assert not statuses(socket)[-1].stream.stalled
    rig.fake.dxlink.silent = True
    await rig.pass_time(75)  # 60 s without data, looked for every 5 s, and the way back
    marked = [s.stream for s in statuses(socket) if s.stream.stalled]
    assert {pb.STREAM_PHASE_DISCONNECTED, pb.STREAM_PHASE_CONNECTED} <= {s.phase for s in marked}
    assert "no data for" in marked[0].reason and marked[0].stalls == 1
    rig.fake.dxlink.silent = False
    await rig.pass_time(2)
    stream = statuses(socket)[-1].stream
    assert not stream.stalled and stream.phase == pb.STREAM_PHASE_CONNECTED


async def test_a_refused_grant_and_a_hold_are_published(rig: ApiRig) -> None:
    """BRK-09."""
    await rig.log_in()
    socket = await rig.socket()
    socket.subscribe(status={})
    await rig.clock.settle()
    rig.fake.rest.throttle(1, retry_after=20)
    socket.subscribe(quotes={"symbol": ["SPY"]})
    await rig.pass_time(1.5)
    broker = statuses(socket)[-1].broker
    assert broker.rate_limited == 1 and broker.held_until_us > rig.clock.wall().timestamp() * 1e6
    assert broker.state == pb.BROKER_PHASE_READY  # a hold is the use of the limit, no state
    await rig.pass_time(25)
    assert not statuses(socket)[-1].broker.HasField("held_until_us")
    rig.fake.rest.expire_tokens()
    rig.fake.rest.refuse_renewal()
    socket.subscribe(quotes={"symbol": ["AAPL"]})
    await rig.pass_time(2)
    broker = statuses(socket)[-1].broker
    assert broker.state == pb.BROKER_PHASE_REFUSED and broker.last_error
    assert broker.HasField("since_us") and broker.HasField("last_error_at_us")
    assert {d.name: d.text for d in broker.detail}["Access token"] == "refused"


async def test_nothing_is_sent_while_nothing_changes(tmp_path: Path) -> None:
    """On a Saturday, without a demand. The token is renewed by nobody."""
    clock = VirtualClock(ASOF + timedelta(days=1))
    async with running(make_config(tmp_path), clock) as rig:
        await rig.up()
        await rig.log_in()
        socket = await rig.socket()
        socket.subscribe(status={})
        await rig.pass_time(59)
        assert len(statuses(socket)) == 1


async def test_the_running_figures_come_every_few_seconds(rig: ApiRig) -> None:
    """The time of the last data moves with every batch. That alone is no reason for a message."""
    demand = rig.backend.feed.consumer("test", Priority.VIEWS)
    demand.set([Sub("SPY", EventType.QUOTE)])
    await rig.pass_time(3)
    await rig.log_in()
    socket = await rig.socket()
    socket.subscribe(status={})
    await rig.pass_time(20.5)
    times = [m.status.data_time_us / 1e6 for m in socket.of(1)]
    assert len(times) >= 4
    assert all(b - a >= REFRESH_S for a, b in zip(times, times[1:], strict=False))
    assert all(isinstance(m, ServerMessage) and m.snapshot for m in socket.of(1))
