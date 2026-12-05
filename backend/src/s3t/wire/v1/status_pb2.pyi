from google.protobuf.internal import containers as _containers
from google.protobuf.internal import enum_type_wrapper as _enum_type_wrapper
from google.protobuf import descriptor as _descriptor
from google.protobuf import message as _message
from collections.abc import Iterable as _Iterable, Mapping as _Mapping
from typing import ClassVar as _ClassVar, Optional as _Optional, Union as _Union

DESCRIPTOR: _descriptor.FileDescriptor

class SourceKind(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
    __slots__ = ()
    SOURCE_KIND_UNSPECIFIED: _ClassVar[SourceKind]
    SOURCE_KIND_LIVE: _ClassVar[SourceKind]
    SOURCE_KIND_FAKE: _ClassVar[SourceKind]
    SOURCE_KIND_REPLAY: _ClassVar[SourceKind]

class StreamPhase(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
    __slots__ = ()
    STREAM_PHASE_UNSPECIFIED: _ClassVar[StreamPhase]
    STREAM_PHASE_IDLE: _ClassVar[StreamPhase]
    STREAM_PHASE_CONNECTING: _ClassVar[StreamPhase]
    STREAM_PHASE_CONNECTED: _ClassVar[StreamPhase]
    STREAM_PHASE_STALLED: _ClassVar[StreamPhase]
    STREAM_PHASE_DISCONNECTED: _ClassVar[StreamPhase]
    STREAM_PHASE_CLOSED: _ClassVar[StreamPhase]

class DemandClass(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
    __slots__ = ()
    DEMAND_CLASS_UNSPECIFIED: _ClassVar[DemandClass]
    DEMAND_CLASS_RECORDER: _ClassVar[DemandClass]
    DEMAND_CLASS_POSITIONS: _ClassVar[DemandClass]
    DEMAND_CLASS_VIEWS: _ClassVar[DemandClass]
    DEMAND_CLASS_BACKGROUND: _ClassVar[DemandClass]

class BrokerPhase(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
    __slots__ = ()
    BROKER_PHASE_UNSPECIFIED: _ClassVar[BrokerPhase]
    BROKER_PHASE_READY: _ClassVar[BrokerPhase]
    BROKER_PHASE_RETRYING: _ClassVar[BrokerPhase]
    BROKER_PHASE_REFUSED: _ClassVar[BrokerPhase]
SOURCE_KIND_UNSPECIFIED: SourceKind
SOURCE_KIND_LIVE: SourceKind
SOURCE_KIND_FAKE: SourceKind
SOURCE_KIND_REPLAY: SourceKind
STREAM_PHASE_UNSPECIFIED: StreamPhase
STREAM_PHASE_IDLE: StreamPhase
STREAM_PHASE_CONNECTING: StreamPhase
STREAM_PHASE_CONNECTED: StreamPhase
STREAM_PHASE_STALLED: StreamPhase
STREAM_PHASE_DISCONNECTED: StreamPhase
STREAM_PHASE_CLOSED: StreamPhase
DEMAND_CLASS_UNSPECIFIED: DemandClass
DEMAND_CLASS_RECORDER: DemandClass
DEMAND_CLASS_POSITIONS: DemandClass
DEMAND_CLASS_VIEWS: DemandClass
DEMAND_CLASS_BACKGROUND: DemandClass
BROKER_PHASE_UNSPECIFIED: BrokerPhase
BROKER_PHASE_READY: BrokerPhase
BROKER_PHASE_RETRYING: BrokerPhase
BROKER_PHASE_REFUSED: BrokerPhase

class Status(_message.Message):
    __slots__ = ("source", "data_time_us", "account", "stream", "subscriptions", "live_since_us", "broker", "model_failures")
    SOURCE_FIELD_NUMBER: _ClassVar[int]
    DATA_TIME_US_FIELD_NUMBER: _ClassVar[int]
    ACCOUNT_FIELD_NUMBER: _ClassVar[int]
    STREAM_FIELD_NUMBER: _ClassVar[int]
    SUBSCRIPTIONS_FIELD_NUMBER: _ClassVar[int]
    LIVE_SINCE_US_FIELD_NUMBER: _ClassVar[int]
    BROKER_FIELD_NUMBER: _ClassVar[int]
    MODEL_FAILURES_FIELD_NUMBER: _ClassVar[int]
    source: Source
    data_time_us: float
    account: str
    stream: StreamState
    subscriptions: Subscriptions
    live_since_us: float
    broker: BrokerState
    model_failures: int
    def __init__(self, source: _Optional[_Union[Source, _Mapping]] = ..., data_time_us: _Optional[float] = ..., account: _Optional[str] = ..., stream: _Optional[_Union[StreamState, _Mapping]] = ..., subscriptions: _Optional[_Union[Subscriptions, _Mapping]] = ..., live_since_us: _Optional[float] = ..., broker: _Optional[_Union[BrokerState, _Mapping]] = ..., model_failures: _Optional[int] = ...) -> None: ...

class Source(_message.Message):
    __slots__ = ("kind", "mark", "recorded_on")
    KIND_FIELD_NUMBER: _ClassVar[int]
    MARK_FIELD_NUMBER: _ClassVar[int]
    RECORDED_ON_FIELD_NUMBER: _ClassVar[int]
    kind: SourceKind
    mark: str
    recorded_on: str
    def __init__(self, kind: _Optional[_Union[SourceKind, str]] = ..., mark: _Optional[str] = ..., recorded_on: _Optional[str] = ...) -> None: ...

class StreamState(_message.Message):
    __slots__ = ("phase", "since_us", "reason", "connected_at_us", "last_data_at_us", "reconnects", "stalls", "resubscribing", "last_gap", "aggregation_period", "stalled", "loop_errors")
    PHASE_FIELD_NUMBER: _ClassVar[int]
    SINCE_US_FIELD_NUMBER: _ClassVar[int]
    REASON_FIELD_NUMBER: _ClassVar[int]
    CONNECTED_AT_US_FIELD_NUMBER: _ClassVar[int]
    LAST_DATA_AT_US_FIELD_NUMBER: _ClassVar[int]
    RECONNECTS_FIELD_NUMBER: _ClassVar[int]
    STALLS_FIELD_NUMBER: _ClassVar[int]
    RESUBSCRIBING_FIELD_NUMBER: _ClassVar[int]
    LAST_GAP_FIELD_NUMBER: _ClassVar[int]
    AGGREGATION_PERIOD_FIELD_NUMBER: _ClassVar[int]
    STALLED_FIELD_NUMBER: _ClassVar[int]
    LOOP_ERRORS_FIELD_NUMBER: _ClassVar[int]
    phase: StreamPhase
    since_us: float
    reason: str
    connected_at_us: float
    last_data_at_us: float
    reconnects: int
    stalls: int
    resubscribing: bool
    last_gap: Gap
    aggregation_period: float
    stalled: bool
    loop_errors: int
    def __init__(self, phase: _Optional[_Union[StreamPhase, str]] = ..., since_us: _Optional[float] = ..., reason: _Optional[str] = ..., connected_at_us: _Optional[float] = ..., last_data_at_us: _Optional[float] = ..., reconnects: _Optional[int] = ..., stalls: _Optional[int] = ..., resubscribing: _Optional[bool] = ..., last_gap: _Optional[_Union[Gap, _Mapping]] = ..., aggregation_period: _Optional[float] = ..., stalled: _Optional[bool] = ..., loop_errors: _Optional[int] = ...) -> None: ...

class Gap(_message.Message):
    __slots__ = ("since_us", "until_us", "reason")
    SINCE_US_FIELD_NUMBER: _ClassVar[int]
    UNTIL_US_FIELD_NUMBER: _ClassVar[int]
    REASON_FIELD_NUMBER: _ClassVar[int]
    since_us: float
    until_us: float
    reason: str
    def __init__(self, since_us: _Optional[float] = ..., until_us: _Optional[float] = ..., reason: _Optional[str] = ...) -> None: ...

class ClassUse(_message.Message):
    __slots__ = ("demand_class", "wanted", "granted", "counted")
    DEMAND_CLASS_FIELD_NUMBER: _ClassVar[int]
    WANTED_FIELD_NUMBER: _ClassVar[int]
    GRANTED_FIELD_NUMBER: _ClassVar[int]
    COUNTED_FIELD_NUMBER: _ClassVar[int]
    demand_class: DemandClass
    wanted: int
    granted: int
    counted: int
    def __init__(self, demand_class: _Optional[_Union[DemandClass, str]] = ..., wanted: _Optional[int] = ..., granted: _Optional[int] = ..., counted: _Optional[int] = ...) -> None: ...

class Released(_message.Message):
    __slots__ = ("pairs", "bound", "hold_s", "taken_again", "aged", "over_bound", "for_budget", "dropped")
    PAIRS_FIELD_NUMBER: _ClassVar[int]
    BOUND_FIELD_NUMBER: _ClassVar[int]
    HOLD_S_FIELD_NUMBER: _ClassVar[int]
    TAKEN_AGAIN_FIELD_NUMBER: _ClassVar[int]
    AGED_FIELD_NUMBER: _ClassVar[int]
    OVER_BOUND_FIELD_NUMBER: _ClassVar[int]
    FOR_BUDGET_FIELD_NUMBER: _ClassVar[int]
    DROPPED_FIELD_NUMBER: _ClassVar[int]
    pairs: int
    bound: int
    hold_s: float
    taken_again: int
    aged: int
    over_bound: int
    for_budget: int
    dropped: int
    def __init__(self, pairs: _Optional[int] = ..., bound: _Optional[int] = ..., hold_s: _Optional[float] = ..., taken_again: _Optional[int] = ..., aged: _Optional[int] = ..., over_bound: _Optional[int] = ..., for_budget: _Optional[int] = ..., dropped: _Optional[int] = ...) -> None: ...

class ConsumerUse(_message.Message):
    __slots__ = ("name", "demand_class", "wanted", "granted", "hold")
    NAME_FIELD_NUMBER: _ClassVar[int]
    DEMAND_CLASS_FIELD_NUMBER: _ClassVar[int]
    WANTED_FIELD_NUMBER: _ClassVar[int]
    GRANTED_FIELD_NUMBER: _ClassVar[int]
    HOLD_FIELD_NUMBER: _ClassVar[int]
    name: str
    demand_class: DemandClass
    wanted: int
    granted: int
    hold: bool
    def __init__(self, name: _Optional[str] = ..., demand_class: _Optional[_Union[DemandClass, str]] = ..., wanted: _Optional[int] = ..., granted: _Optional[int] = ..., hold: _Optional[bool] = ...) -> None: ...

class Pages(_message.Message):
    __slots__ = ("open", "hidden", "ended", "hidden_s")
    OPEN_FIELD_NUMBER: _ClassVar[int]
    HIDDEN_FIELD_NUMBER: _ClassVar[int]
    ENDED_FIELD_NUMBER: _ClassVar[int]
    HIDDEN_S_FIELD_NUMBER: _ClassVar[int]
    open: int
    hidden: int
    ended: int
    hidden_s: float
    def __init__(self, open: _Optional[int] = ..., hidden: _Optional[int] = ..., ended: _Optional[int] = ..., hidden_s: _Optional[float] = ...) -> None: ...

class Subscriptions(_message.Message):
    __slots__ = ("granted", "budget", "candles", "candle_budget", "sent", "pending", "changes_last_minute", "change_budget", "rate_errors", "lost", "classes", "refused_messages", "released", "resting", "rest_s", "consumers", "pages")
    GRANTED_FIELD_NUMBER: _ClassVar[int]
    BUDGET_FIELD_NUMBER: _ClassVar[int]
    CANDLES_FIELD_NUMBER: _ClassVar[int]
    CANDLE_BUDGET_FIELD_NUMBER: _ClassVar[int]
    SENT_FIELD_NUMBER: _ClassVar[int]
    PENDING_FIELD_NUMBER: _ClassVar[int]
    CHANGES_LAST_MINUTE_FIELD_NUMBER: _ClassVar[int]
    CHANGE_BUDGET_FIELD_NUMBER: _ClassVar[int]
    RATE_ERRORS_FIELD_NUMBER: _ClassVar[int]
    LOST_FIELD_NUMBER: _ClassVar[int]
    CLASSES_FIELD_NUMBER: _ClassVar[int]
    REFUSED_MESSAGES_FIELD_NUMBER: _ClassVar[int]
    RELEASED_FIELD_NUMBER: _ClassVar[int]
    RESTING_FIELD_NUMBER: _ClassVar[int]
    REST_S_FIELD_NUMBER: _ClassVar[int]
    CONSUMERS_FIELD_NUMBER: _ClassVar[int]
    PAGES_FIELD_NUMBER: _ClassVar[int]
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
    classes: _containers.RepeatedCompositeFieldContainer[ClassUse]
    refused_messages: int
    released: Released
    resting: int
    rest_s: float
    consumers: _containers.RepeatedCompositeFieldContainer[ConsumerUse]
    pages: Pages
    def __init__(self, granted: _Optional[int] = ..., budget: _Optional[int] = ..., candles: _Optional[int] = ..., candle_budget: _Optional[int] = ..., sent: _Optional[int] = ..., pending: _Optional[int] = ..., changes_last_minute: _Optional[int] = ..., change_budget: _Optional[int] = ..., rate_errors: _Optional[int] = ..., lost: _Optional[int] = ..., classes: _Optional[_Iterable[_Union[ClassUse, _Mapping]]] = ..., refused_messages: _Optional[int] = ..., released: _Optional[_Union[Released, _Mapping]] = ..., resting: _Optional[int] = ..., rest_s: _Optional[float] = ..., consumers: _Optional[_Iterable[_Union[ConsumerUse, _Mapping]]] = ..., pages: _Optional[_Union[Pages, _Mapping]] = ...) -> None: ...

class BrokerDetail(_message.Message):
    __slots__ = ("name", "text", "at_us")
    NAME_FIELD_NUMBER: _ClassVar[int]
    TEXT_FIELD_NUMBER: _ClassVar[int]
    AT_US_FIELD_NUMBER: _ClassVar[int]
    name: str
    text: str
    at_us: float
    def __init__(self, name: _Optional[str] = ..., text: _Optional[str] = ..., at_us: _Optional[float] = ...) -> None: ...

class BrokerState(_message.Message):
    __slots__ = ("state", "since_us", "last_error", "last_error_at_us", "rate", "burst", "requests_last_minute", "held_until_us", "rate_limited", "detail")
    STATE_FIELD_NUMBER: _ClassVar[int]
    SINCE_US_FIELD_NUMBER: _ClassVar[int]
    LAST_ERROR_FIELD_NUMBER: _ClassVar[int]
    LAST_ERROR_AT_US_FIELD_NUMBER: _ClassVar[int]
    RATE_FIELD_NUMBER: _ClassVar[int]
    BURST_FIELD_NUMBER: _ClassVar[int]
    REQUESTS_LAST_MINUTE_FIELD_NUMBER: _ClassVar[int]
    HELD_UNTIL_US_FIELD_NUMBER: _ClassVar[int]
    RATE_LIMITED_FIELD_NUMBER: _ClassVar[int]
    DETAIL_FIELD_NUMBER: _ClassVar[int]
    state: BrokerPhase
    since_us: float
    last_error: str
    last_error_at_us: float
    rate: float
    burst: int
    requests_last_minute: int
    held_until_us: float
    rate_limited: int
    detail: _containers.RepeatedCompositeFieldContainer[BrokerDetail]
    def __init__(self, state: _Optional[_Union[BrokerPhase, str]] = ..., since_us: _Optional[float] = ..., last_error: _Optional[str] = ..., last_error_at_us: _Optional[float] = ..., rate: _Optional[float] = ..., burst: _Optional[int] = ..., requests_last_minute: _Optional[int] = ..., held_until_us: _Optional[float] = ..., rate_limited: _Optional[int] = ..., detail: _Optional[_Iterable[_Union[BrokerDetail, _Mapping]]] = ...) -> None: ...
