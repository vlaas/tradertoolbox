"""The state of the backend as a wire message (BRK-06, BRK-09, SUB-07, GEN-11; ``status.proto``)."""

from collections.abc import Mapping
from datetime import datetime
from typing import Literal

from s3t.analysis.ticket import model_failures
from s3t.api.channel import PagesUse
from s3t.api.rows import micros
from s3t.broker.interface import (
    BrokerState,
    BrokerStatus,
    DataSource,
    StreamPhase,
    StreamStatus,
)
from s3t.subs.feed import FeedStatus, Priority
from s3t.system.backend import Backend
from s3t.system.health import broker_report, stream_report
from s3t.wire.v1 import status_pb2 as pb

SOURCES: Mapping[Literal["live", "fake", "replay"], pb.SourceKind] = {
    "live": pb.SOURCE_KIND_LIVE,
    "fake": pb.SOURCE_KIND_FAKE,
    "replay": pb.SOURCE_KIND_REPLAY,
}
PHASES: Mapping[StreamPhase, pb.StreamPhase] = {
    "idle": pb.STREAM_PHASE_IDLE,
    "connecting": pb.STREAM_PHASE_CONNECTING,
    "connected": pb.STREAM_PHASE_CONNECTED,
    "stalled": pb.STREAM_PHASE_STALLED,
    "disconnected": pb.STREAM_PHASE_DISCONNECTED,
    "closed": pb.STREAM_PHASE_CLOSED,
}
BROKER: Mapping[BrokerState, pb.BrokerPhase] = {
    "ready": pb.BROKER_PHASE_READY,
    "retrying": pb.BROKER_PHASE_RETRYING,
    "refused": pb.BROKER_PHASE_REFUSED,
}
CLASSES: Mapping[Priority, pb.DemandClass] = {
    Priority.POSITIONS: pb.DEMAND_CLASS_POSITIONS,
    Priority.VIEWS: pb.DEMAND_CLASS_VIEWS,
    Priority.RECORDER: pb.DEMAND_CLASS_RECORDER,
    Priority.BACKGROUND: pb.DEMAND_CLASS_BACKGROUND,
}


def _us(instant: datetime | None) -> float | None:
    """For an optional field: unset when missing (the rule of ``market.proto``)."""
    return None if instant is None else micros(instant)


def source(source: DataSource) -> pb.Source:
    recorded_on = source.recorded_on
    return pb.Source(
        kind=SOURCES[source.kind],
        mark=source.mark or "",
        recorded_on="" if recorded_on is None else recorded_on.isoformat(),
    )


def stream(status: StreamStatus, *, resubscribing: bool) -> pb.StreamState:
    status = stream_report(status)
    gap = status.last_gap
    return pb.StreamState(
        phase=PHASES[status.phase],
        since_us=_us(status.since),
        reason=status.reason or "",
        connected_at_us=_us(status.connected_at),
        last_data_at_us=_us(status.last_data_at),
        reconnects=status.reconnects,
        stalls=status.stalls,
        stalled=status.stalled,
        resubscribing=resubscribing,
        last_gap=None
        if gap is None
        else pb.Gap(since_us=micros(gap.since), until_us=micros(gap.until), reason=gap.reason),
        aggregation_period=status.aggregation_period,
        loop_errors=status.loop_errors,
    )


def subscriptions(
    status: FeedStatus,
    *,
    refused_messages: int = 0,
    rest_s: float = 0.0,
    pages: PagesUse | None = None,
    hidden_s: float = 0.0,
) -> pb.Subscriptions:
    """``refused_messages`` is the manager's own count, which the feed's status does not hold;
    the rest and the hidden time are settings, and the pages are the API's own."""
    pages = pages or PagesUse()
    released = status.released
    return pb.Subscriptions(
        granted=status.granted,
        budget=status.budget,
        candles=status.candles,
        candle_budget=status.candle_budget,
        sent=status.sent,
        pending=status.pending,
        changes_last_minute=status.changes_last_minute,
        change_budget=status.change_budget,
        rate_errors=status.rate_errors,
        lost=status.lost,
        classes=[
            pb.ClassUse(
                demand_class=CLASSES[use.priority],
                wanted=use.wanted,
                granted=use.granted,
                counted=use.counted,
            )
            for use in status.classes
        ],
        refused_messages=refused_messages,
        released=pb.Released(
            pairs=released.pairs,
            bound=released.bound,
            hold_s=released.hold_s,
            taken_again=released.taken_again,
            aged=released.aged,
            over_bound=released.over_bound,
            for_budget=released.for_budget,
            dropped=released.dropped,
        ),
        resting=status.resting,
        rest_s=rest_s,
        consumers=[
            pb.ConsumerUse(
                name=use.name,
                demand_class=CLASSES[use.priority],
                wanted=use.wanted,
                granted=use.granted,
                hold=use.hold,
            )
            for use in status.consumers
        ],
        pages=pb.Pages(open=pages.open, hidden=pages.hidden, ended=pages.ended, hidden_s=hidden_s),
    )


def broker(status: BrokerStatus) -> pb.BrokerState:
    status = broker_report(status)
    return pb.BrokerState(
        state=BROKER[status.state],
        since_us=_us(status.since),
        last_error=status.last_error or "",
        last_error_at_us=_us(status.last_error_at),
        rate=status.rate,
        burst=status.burst,
        requests_last_minute=status.requests_last_minute,
        held_until_us=_us(status.held_until),
        rate_limited=status.rate_limited,
        detail=[pb.BrokerDetail(name=d.name, text=d.text, at_us=_us(d.at)) for d in status.detail],
    )


def status(backend: Backend, pages: PagesUse | None = None) -> pb.Status:
    feed = backend.feed.status()
    config = backend.config
    return pb.Status(
        source=source(backend.broker.source()),
        data_time_us=micros(backend.broker.data_time()),
        account=backend.config.broker.account_nickname or "",
        stream=stream(feed.stream, resubscribing=feed.resubscribing),
        subscriptions=subscriptions(
            feed,
            refused_messages=backend.feed.refused_messages,
            rest_s=config.subscriptions.rest_s,
            pages=pages,
            hidden_s=config.server.hidden_s,
        ),
        broker=broker(backend.broker.status()),
        live_since_us=_us(backend.market.live_since),
        model_failures=model_failures(),
    )


TREMBLE_US = 1_000_000.0
"""A broker client may compute an instant anew from two clocks at every look, so that it trembles
by microseconds: the end of a hold, and the instants of the broker's own detail."""


def _still(one: float, other: float, has_one: bool, has_other: bool) -> bool:
    return has_one == has_other and abs(one - other) < TREMBLE_US


def same(one: pb.Status, other: pb.Status) -> bool:
    """Whether two statuses say the same to a person: what changes all the time is left out, which
    is the times of the data and the counts of the last minute."""
    a, b = one.broker, other.broker
    if not _still(
        a.held_until_us, b.held_until_us, a.HasField("held_until_us"), b.HasField("held_until_us")
    ):
        return False
    if len(a.detail) != len(b.detail):
        return False
    for x, y in zip(a.detail, b.detail, strict=True):
        if not _still(x.at_us, y.at_us, x.HasField("at_us"), y.HasField("at_us")):
            return False
    return _steady(one) == _steady(other)


def figures(status: pb.Status) -> tuple[float, int, int]:
    """What :func:`same` leaves out and a person wants to see now and then. The time of the data is
    in every heartbeat."""
    return (
        status.stream.last_data_at_us,
        status.subscriptions.changes_last_minute,
        status.broker.requests_last_minute,
    )


def _steady(status: pb.Status) -> pb.Status:
    copy = pb.Status()
    copy.CopyFrom(status)
    copy.ClearField("data_time_us")
    copy.stream.ClearField("last_data_at_us")
    copy.subscriptions.ClearField("changes_last_minute")
    for name in ("requests_last_minute", "held_until_us"):
        copy.broker.ClearField(name)
    for item in copy.broker.detail:
        item.ClearField("at_us")
    return copy
