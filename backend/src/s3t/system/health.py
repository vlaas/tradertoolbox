"""The state of everything (SEC-08): the broker connection, the stream, the use of the
subscriptions, the stores, the reference data in use, the memory of the process, the process pool,
the surfaces that are watched, the chain's views and the tickets that are shown.

The records are the ones the parts give out about themselves, so there is no second definition of
them. Only the use of the subscriptions is written anew, with the names of the classes in place of
their numbers. Every text passes the redactor once more on its way out.
"""

from collections.abc import Sequence
from dataclasses import asdict, fields, replace
from datetime import date, datetime
from typing import TYPE_CHECKING, Any, Literal

from pydantic import BaseModel

from s3t import __version__
from s3t.analysis.chain import ChainStatus
from s3t.analysis.interest import InterestStatus
from s3t.analysis.surface import SurfaceStatus
from s3t.analysis.tickets import TicketStatus
from s3t.broker.interface import BrokerStatus, DataSource, StreamStatus
from s3t.market.state import MarketStatus
from s3t.refdata.calendar import CalendarStatus
from s3t.refdata.metrics import MetricsStatus
from s3t.refdata.rates import RatesStatus
from s3t.secrets import redact
from s3t.store.daily import CopiesStatus
from s3t.store.state import StoreStatus
from s3t.subs.feed import ClassUse, ConsumerUse, FeedStatus, Priority
from s3t.system.pool import PoolStatus
from s3t.system.process import ProcessStatus

if TYPE_CHECKING:
    from s3t.system.backend import Backend

type ClassName = Literal["recorder", "positions", "views", "background"]

CLASS_NAMES: dict[Priority, ClassName] = {
    Priority.POSITIONS: "positions",
    Priority.VIEWS: "views",
    Priority.RECORDER: "recorder",
    Priority.BACKGROUND: "background",
}


class SourceReport(BaseModel):
    kind: Literal["live", "fake", "replay"]
    mark: str | None
    """The permanent mark for every screen (GEN-11); none on the live broker."""
    recorded_on: date | None


class ClassReport(BaseModel):
    demand_class: ClassName
    wanted: int
    granted: int
    counted: int


class ConsumerReport(BaseModel):
    name: str
    demand_class: ClassName
    wanted: int
    granted: int
    hold: bool
    """Whether the feed holds its pairs for a time when it lets them go (SUB-04)."""


class ReleasedReport(BaseModel):
    """The pairs that nothing asks for and the connection still holds for a time (SUB-04). The
    counts are since the start."""

    pairs: int
    bound: int
    hold_s: float
    taken_again: int
    """Pairs asked for again while they were held: each saved a removal and an addition."""
    aged: int
    """Pairs that went because they were older than the hold."""
    over_bound: int
    for_budget: int
    """Pairs that went because the grant needed their room."""
    dropped: int
    """Pairs that a lost session took with it, or that were not held for certain any more."""


class SubscriptionsReport(BaseModel):
    """The use of the subscriptions (SUB-07), and the faults of the feed."""

    resubscribing: bool
    granted: int
    budget: int
    candles: int
    candle_budget: int
    sent: int
    pending: int
    changes_last_minute: int
    change_budget: int
    rate_errors: int
    lost: int
    classes: list[ClassReport]
    consumers: list[ConsumerReport]
    released: ReleasedReport
    resting: int
    """Pairs that are asked for and do not count yet: they follow a scroll or a date control and
    have not stood for the rest (``[subscriptions] rest_s``). Not among ``granted``."""
    changing: bool
    """A demand was stated and its grant is not computed yet."""
    failures: int
    """Unexpected errors of the manager. Not zero means a fault."""
    cap_refusals: int
    """Calls that the session refused for its hard cap. Not zero means a fault."""
    refused_messages: int
    """Subscription messages that the server refused or failed on. Not zero means a fault."""


class Health(BaseModel):
    version: str
    started_at: datetime
    data_time: datetime
    """The instant the broker's data belongs to."""
    source: SourceReport
    account: str | None
    """The nickname of the account (GEN-03)."""
    broker: BrokerStatus
    """The broker's connection for requests: a neutral state, and the broker's own detail as
    named text (GEN-09). Until 2026-11-28 this was `rest`, the state of Tastytrade's token."""
    stream: StreamStatus
    subscriptions: SubscriptionsReport
    market: MarketStatus
    store: StoreStatus
    copies: CopiesStatus
    calendar: CalendarStatus
    rates: RatesStatus
    metrics: MetricsStatus
    """The market metrics held, and how the broker's IV figures were read again (WP-1.4)."""
    process: ProcessStatus
    """The peak memory against its bound (PRF-09)."""
    pool: PoolStatus
    """The process pool of the numerics (PRF-05). It has no process before the first fit."""
    surface: SurfaceStatus
    """The underlyings whose surface is watched, and their fits (PRC-06)."""
    chain: ChainStatus
    """The chain's views, their contracts and the time of the flush (MKT-04, PRF-03)."""
    open_interest: InterestStatus
    """The open interest that was collected for the day, and its sweeps (SUB-06)."""
    tickets: TicketStatus
    """The tickets that are shown, the time of an evaluation and of a grid (PRF-01), and the
    runs of the replica's simulation (WP-1.4)."""


def redacted[T](record: T) -> T:
    """The record with every text of its own redacted."""
    texts: dict[str, Any] = {}
    for field in fields(record):  # type: ignore[arg-type]
        value = getattr(record, field.name)
        if isinstance(value, str):
            texts[field.name] = redact(value)
    return replace(record, **texts)  # type: ignore[type-var]


def broker_report(status: BrokerStatus) -> BrokerStatus:
    """The status with its texts redacted, those of the broker's own detail too."""
    return replace(redacted(status), detail=tuple(redacted(d) for d in status.detail))


def stream_report(status: StreamStatus) -> StreamStatus:
    gap = status.last_gap
    return replace(redacted(status), last_gap=None if gap is None else redacted(gap))


def source_report(source: DataSource) -> SourceReport:
    return SourceReport(kind=source.kind, mark=source.mark, recorded_on=source.recorded_on)


def subscriptions_report(
    status: FeedStatus, *, failures: int, cap_refusals: int, refused_messages: int
) -> SubscriptionsReport:
    return SubscriptionsReport(
        resubscribing=status.resubscribing,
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
        classes=_classes(status.classes),
        consumers=_consumers(status.consumers),
        released=ReleasedReport(**asdict(status.released)),
        resting=status.resting,
        changing=status.changing,
        failures=failures,
        cap_refusals=cap_refusals,
        refused_messages=refused_messages,
    )


def _classes(classes: Sequence[ClassUse]) -> list[ClassReport]:
    return [
        ClassReport(
            demand_class=CLASS_NAMES[use.priority],
            wanted=use.wanted,
            granted=use.granted,
            counted=use.counted,
        )
        for use in classes
    ]


def _consumers(consumers: Sequence[ConsumerUse]) -> list[ConsumerReport]:
    return [
        ConsumerReport(
            name=use.name,
            demand_class=CLASS_NAMES[use.priority],
            wanted=use.wanted,
            granted=use.granted,
            hold=use.hold,
        )
        for use in consumers
    ]


async def health(backend: "Backend") -> Health:
    feed = backend.feed.status()
    data_time = backend.broker.data_time()
    return Health(
        version=__version__,
        started_at=backend.started_at,
        data_time=data_time,
        source=source_report(backend.broker.source()),
        account=backend.config.broker.account_nickname,
        broker=broker_report(backend.broker.status()),
        stream=stream_report(feed.stream),
        subscriptions=subscriptions_report(
            feed,
            failures=backend.feed.failures,
            cap_refusals=backend.feed.cap_refusals,
            refused_messages=backend.feed.refused_messages,
        ),
        market=backend.market.status(),
        store=await backend.store.status(),
        copies=redacted(backend.copies.status()),
        calendar=backend.calendar.status(),
        rates=redacted(backend.rates.status(data_time)),
        metrics=backend.metrics.status(),
        process=backend.process.status(),
        pool=backend.pool.status(),
        surface=backend.surface.status(),
        chain=backend.chain.status(),
        open_interest=backend.interest.status(),
        tickets=backend.tickets.status(),
    )
