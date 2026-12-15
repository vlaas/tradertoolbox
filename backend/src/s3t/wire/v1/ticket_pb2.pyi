from s3t.wire.v1 import chain_pb2 as _chain_pb2
from google.protobuf.internal import containers as _containers
from google.protobuf.internal import enum_type_wrapper as _enum_type_wrapper
from google.protobuf import descriptor as _descriptor
from google.protobuf import message as _message
from collections.abc import Iterable as _Iterable, Mapping as _Mapping
from typing import ClassVar as _ClassVar, Optional as _Optional, Union as _Union

DESCRIPTOR: _descriptor.FileDescriptor

class TicketRight(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
    __slots__ = ()
    TICKET_RIGHT_UNSPECIFIED: _ClassVar[TicketRight]
    TICKET_RIGHT_CALL: _ClassVar[TicketRight]
    TICKET_RIGHT_PUT: _ClassVar[TicketRight]

class TicketBasis(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
    __slots__ = ()
    TICKET_BASIS_UNSPECIFIED: _ClassVar[TicketBasis]
    TICKET_BASIS_COST: _ClassVar[TicketBasis]
    TICKET_BASIS_NOW: _ClassVar[TicketBasis]

class IvSource(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
    __slots__ = ()
    IV_SOURCE_UNSPECIFIED: _ClassVar[IvSource]
    IV_SOURCE_OWN: _ClassVar[IvSource]
    IV_SOURCE_BROKER: _ClassVar[IvSource]
    IV_SOURCE_SURFACE: _ClassVar[IvSource]
    IV_SOURCE_NONE: _ClassVar[IvSource]
    IV_SOURCE_SURFACE_LOOSE: _ClassVar[IvSource]

class ProbabilityKind(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
    __slots__ = ()
    PROBABILITY_KIND_UNSPECIFIED: _ClassVar[ProbabilityKind]
    PROBABILITY_KIND_POP: _ClassVar[ProbabilityKind]
    PROBABILITY_KIND_P50: _ClassVar[ProbabilityKind]
    PROBABILITY_KIND_CVAR: _ClassVar[ProbabilityKind]
    PROBABILITY_KIND_EXPECTED_PL: _ClassVar[ProbabilityKind]
    PROBABILITY_KIND_BELOW: _ClassVar[ProbabilityKind]
    PROBABILITY_KIND_TOUCH: _ClassVar[ProbabilityKind]

class ProbabilityLevel(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
    __slots__ = ()
    PROBABILITY_LEVEL_UNSPECIFIED: _ClassVar[ProbabilityLevel]
    PROBABILITY_LEVEL_STRIKE: _ClassVar[ProbabilityLevel]
    PROBABILITY_LEVEL_BREAKEVEN: _ClassVar[ProbabilityLevel]

class AssignmentState(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
    __slots__ = ()
    ASSIGNMENT_STATE_UNSPECIFIED: _ClassVar[AssignmentState]
    ASSIGNMENT_STATE_LOW: _ClassVar[AssignmentState]
    ASSIGNMENT_STATE_WATCH: _ClassVar[AssignmentState]
    ASSIGNMENT_STATE_HIGH: _ClassVar[AssignmentState]
TICKET_RIGHT_UNSPECIFIED: TicketRight
TICKET_RIGHT_CALL: TicketRight
TICKET_RIGHT_PUT: TicketRight
TICKET_BASIS_UNSPECIFIED: TicketBasis
TICKET_BASIS_COST: TicketBasis
TICKET_BASIS_NOW: TicketBasis
IV_SOURCE_UNSPECIFIED: IvSource
IV_SOURCE_OWN: IvSource
IV_SOURCE_BROKER: IvSource
IV_SOURCE_SURFACE: IvSource
IV_SOURCE_NONE: IvSource
IV_SOURCE_SURFACE_LOOSE: IvSource
PROBABILITY_KIND_UNSPECIFIED: ProbabilityKind
PROBABILITY_KIND_POP: ProbabilityKind
PROBABILITY_KIND_P50: ProbabilityKind
PROBABILITY_KIND_CVAR: ProbabilityKind
PROBABILITY_KIND_EXPECTED_PL: ProbabilityKind
PROBABILITY_KIND_BELOW: ProbabilityKind
PROBABILITY_KIND_TOUCH: ProbabilityKind
PROBABILITY_LEVEL_UNSPECIFIED: ProbabilityLevel
PROBABILITY_LEVEL_STRIKE: ProbabilityLevel
PROBABILITY_LEVEL_BREAKEVEN: ProbabilityLevel
ASSIGNMENT_STATE_UNSPECIFIED: AssignmentState
ASSIGNMENT_STATE_LOW: AssignmentState
ASSIGNMENT_STATE_WATCH: AssignmentState
ASSIGNMENT_STATE_HIGH: AssignmentState

class TicketLeg(_message.Message):
    __slots__ = ("quantity", "stock", "expiration", "strike", "right", "held", "cost", "symbol", "multiplier", "date", "settles_at_us", "bid", "ask", "mid", "iv", "iv_source", "delta", "gamma", "theta", "vega", "greeks_source", "stale", "entry", "extrinsic", "note", "estimated", "received_us", "out")
    QUANTITY_FIELD_NUMBER: _ClassVar[int]
    STOCK_FIELD_NUMBER: _ClassVar[int]
    EXPIRATION_FIELD_NUMBER: _ClassVar[int]
    STRIKE_FIELD_NUMBER: _ClassVar[int]
    RIGHT_FIELD_NUMBER: _ClassVar[int]
    HELD_FIELD_NUMBER: _ClassVar[int]
    COST_FIELD_NUMBER: _ClassVar[int]
    SYMBOL_FIELD_NUMBER: _ClassVar[int]
    MULTIPLIER_FIELD_NUMBER: _ClassVar[int]
    DATE_FIELD_NUMBER: _ClassVar[int]
    SETTLES_AT_US_FIELD_NUMBER: _ClassVar[int]
    BID_FIELD_NUMBER: _ClassVar[int]
    ASK_FIELD_NUMBER: _ClassVar[int]
    MID_FIELD_NUMBER: _ClassVar[int]
    IV_FIELD_NUMBER: _ClassVar[int]
    IV_SOURCE_FIELD_NUMBER: _ClassVar[int]
    DELTA_FIELD_NUMBER: _ClassVar[int]
    GAMMA_FIELD_NUMBER: _ClassVar[int]
    THETA_FIELD_NUMBER: _ClassVar[int]
    VEGA_FIELD_NUMBER: _ClassVar[int]
    GREEKS_SOURCE_FIELD_NUMBER: _ClassVar[int]
    STALE_FIELD_NUMBER: _ClassVar[int]
    ENTRY_FIELD_NUMBER: _ClassVar[int]
    EXTRINSIC_FIELD_NUMBER: _ClassVar[int]
    NOTE_FIELD_NUMBER: _ClassVar[int]
    ESTIMATED_FIELD_NUMBER: _ClassVar[int]
    RECEIVED_US_FIELD_NUMBER: _ClassVar[int]
    OUT_FIELD_NUMBER: _ClassVar[int]
    quantity: int
    stock: bool
    expiration: str
    strike: float
    right: TicketRight
    held: bool
    cost: float
    symbol: str
    multiplier: float
    date: str
    settles_at_us: float
    bid: float
    ask: float
    mid: float
    iv: float
    iv_source: IvSource
    delta: float
    gamma: float
    theta: float
    vega: float
    greeks_source: _chain_pb2.GreeksSource
    stale: bool
    entry: float
    extrinsic: float
    note: str
    estimated: bool
    received_us: float
    out: bool
    def __init__(self, quantity: _Optional[int] = ..., stock: _Optional[bool] = ..., expiration: _Optional[str] = ..., strike: _Optional[float] = ..., right: _Optional[_Union[TicketRight, str]] = ..., held: _Optional[bool] = ..., cost: _Optional[float] = ..., symbol: _Optional[str] = ..., multiplier: _Optional[float] = ..., date: _Optional[str] = ..., settles_at_us: _Optional[float] = ..., bid: _Optional[float] = ..., ask: _Optional[float] = ..., mid: _Optional[float] = ..., iv: _Optional[float] = ..., iv_source: _Optional[_Union[IvSource, str]] = ..., delta: _Optional[float] = ..., gamma: _Optional[float] = ..., theta: _Optional[float] = ..., vega: _Optional[float] = ..., greeks_source: _Optional[_Union[_chain_pb2.GreeksSource, str]] = ..., stale: _Optional[bool] = ..., entry: _Optional[float] = ..., extrinsic: _Optional[float] = ..., note: _Optional[str] = ..., estimated: _Optional[bool] = ..., received_us: _Optional[float] = ..., out: _Optional[bool] = ...) -> None: ...

class TicketTotals(_message.Message):
    __slots__ = ("units", "per", "mid", "natural", "limit", "limit_entered", "pnl", "extrinsic", "delta", "gamma", "theta", "vega")
    UNITS_FIELD_NUMBER: _ClassVar[int]
    PER_FIELD_NUMBER: _ClassVar[int]
    MID_FIELD_NUMBER: _ClassVar[int]
    NATURAL_FIELD_NUMBER: _ClassVar[int]
    LIMIT_FIELD_NUMBER: _ClassVar[int]
    LIMIT_ENTERED_FIELD_NUMBER: _ClassVar[int]
    PNL_FIELD_NUMBER: _ClassVar[int]
    EXTRINSIC_FIELD_NUMBER: _ClassVar[int]
    DELTA_FIELD_NUMBER: _ClassVar[int]
    GAMMA_FIELD_NUMBER: _ClassVar[int]
    THETA_FIELD_NUMBER: _ClassVar[int]
    VEGA_FIELD_NUMBER: _ClassVar[int]
    units: int
    per: float
    mid: float
    natural: float
    limit: float
    limit_entered: bool
    pnl: float
    extrinsic: float
    delta: float
    gamma: float
    theta: float
    vega: float
    def __init__(self, units: _Optional[int] = ..., per: _Optional[float] = ..., mid: _Optional[float] = ..., natural: _Optional[float] = ..., limit: _Optional[float] = ..., limit_entered: _Optional[bool] = ..., pnl: _Optional[float] = ..., extrinsic: _Optional[float] = ..., delta: _Optional[float] = ..., gamma: _Optional[float] = ..., theta: _Optional[float] = ..., vega: _Optional[float] = ...) -> None: ...

class TicketPayoff(_message.Message):
    __slots__ = ("horizon", "horizon_us", "exact", "max_profit", "max_loss", "profit_unlimited", "loss_unlimited", "breakeven", "at_zero")
    HORIZON_FIELD_NUMBER: _ClassVar[int]
    HORIZON_US_FIELD_NUMBER: _ClassVar[int]
    EXACT_FIELD_NUMBER: _ClassVar[int]
    MAX_PROFIT_FIELD_NUMBER: _ClassVar[int]
    MAX_LOSS_FIELD_NUMBER: _ClassVar[int]
    PROFIT_UNLIMITED_FIELD_NUMBER: _ClassVar[int]
    LOSS_UNLIMITED_FIELD_NUMBER: _ClassVar[int]
    BREAKEVEN_FIELD_NUMBER: _ClassVar[int]
    AT_ZERO_FIELD_NUMBER: _ClassVar[int]
    horizon: str
    horizon_us: float
    exact: bool
    max_profit: float
    max_loss: float
    profit_unlimited: bool
    loss_unlimited: bool
    breakeven: _containers.RepeatedScalarFieldContainer[float]
    at_zero: float
    def __init__(self, horizon: _Optional[str] = ..., horizon_us: _Optional[float] = ..., exact: _Optional[bool] = ..., max_profit: _Optional[float] = ..., max_loss: _Optional[float] = ..., profit_unlimited: _Optional[bool] = ..., loss_unlimited: _Optional[bool] = ..., breakeven: _Optional[_Iterable[float]] = ..., at_zero: _Optional[float] = ...) -> None: ...

class TicketMargin(_message.Message):
    __slots__ = ("requirement", "effect", "method", "note")
    REQUIREMENT_FIELD_NUMBER: _ClassVar[int]
    EFFECT_FIELD_NUMBER: _ClassVar[int]
    METHOD_FIELD_NUMBER: _ClassVar[int]
    NOTE_FIELD_NUMBER: _ClassVar[int]
    requirement: float
    effect: float
    method: str
    note: str
    def __init__(self, requirement: _Optional[float] = ..., effect: _Optional[float] = ..., method: _Optional[str] = ..., note: _Optional[str] = ...) -> None: ...

class Probability(_message.Message):
    __slots__ = ("model", "version", "kind", "value", "reason", "data_time_us", "iv_time_us", "estimated", "unreliable", "note", "assumption", "paths", "seed", "level", "level_of", "horizon_us", "fit_at_us", "not_live")
    MODEL_FIELD_NUMBER: _ClassVar[int]
    VERSION_FIELD_NUMBER: _ClassVar[int]
    KIND_FIELD_NUMBER: _ClassVar[int]
    VALUE_FIELD_NUMBER: _ClassVar[int]
    REASON_FIELD_NUMBER: _ClassVar[int]
    DATA_TIME_US_FIELD_NUMBER: _ClassVar[int]
    IV_TIME_US_FIELD_NUMBER: _ClassVar[int]
    ESTIMATED_FIELD_NUMBER: _ClassVar[int]
    UNRELIABLE_FIELD_NUMBER: _ClassVar[int]
    NOTE_FIELD_NUMBER: _ClassVar[int]
    ASSUMPTION_FIELD_NUMBER: _ClassVar[int]
    PATHS_FIELD_NUMBER: _ClassVar[int]
    SEED_FIELD_NUMBER: _ClassVar[int]
    LEVEL_FIELD_NUMBER: _ClassVar[int]
    LEVEL_OF_FIELD_NUMBER: _ClassVar[int]
    HORIZON_US_FIELD_NUMBER: _ClassVar[int]
    FIT_AT_US_FIELD_NUMBER: _ClassVar[int]
    NOT_LIVE_FIELD_NUMBER: _ClassVar[int]
    model: str
    version: str
    kind: ProbabilityKind
    value: float
    reason: str
    data_time_us: float
    iv_time_us: float
    estimated: bool
    unreliable: bool
    note: _containers.RepeatedScalarFieldContainer[str]
    assumption: _containers.RepeatedScalarFieldContainer[str]
    paths: int
    seed: int
    level: float
    level_of: ProbabilityLevel
    horizon_us: float
    fit_at_us: float
    not_live: int
    def __init__(self, model: _Optional[str] = ..., version: _Optional[str] = ..., kind: _Optional[_Union[ProbabilityKind, str]] = ..., value: _Optional[float] = ..., reason: _Optional[str] = ..., data_time_us: _Optional[float] = ..., iv_time_us: _Optional[float] = ..., estimated: _Optional[bool] = ..., unreliable: _Optional[bool] = ..., note: _Optional[_Iterable[str]] = ..., assumption: _Optional[_Iterable[str]] = ..., paths: _Optional[int] = ..., seed: _Optional[int] = ..., level: _Optional[float] = ..., level_of: _Optional[_Union[ProbabilityLevel, str]] = ..., horizon_us: _Optional[float] = ..., fit_at_us: _Optional[float] = ..., not_live: _Optional[int] = ...) -> None: ...

class Assignment(_message.Message):
    __slots__ = ("symbol", "expiration", "strike", "right", "contracts", "state", "reason", "dollars", "extrinsic", "ex_date", "estimated", "note")
    SYMBOL_FIELD_NUMBER: _ClassVar[int]
    EXPIRATION_FIELD_NUMBER: _ClassVar[int]
    STRIKE_FIELD_NUMBER: _ClassVar[int]
    RIGHT_FIELD_NUMBER: _ClassVar[int]
    CONTRACTS_FIELD_NUMBER: _ClassVar[int]
    STATE_FIELD_NUMBER: _ClassVar[int]
    REASON_FIELD_NUMBER: _ClassVar[int]
    DOLLARS_FIELD_NUMBER: _ClassVar[int]
    EXTRINSIC_FIELD_NUMBER: _ClassVar[int]
    EX_DATE_FIELD_NUMBER: _ClassVar[int]
    ESTIMATED_FIELD_NUMBER: _ClassVar[int]
    NOTE_FIELD_NUMBER: _ClassVar[int]
    symbol: str
    expiration: str
    strike: float
    right: TicketRight
    contracts: int
    state: AssignmentState
    reason: str
    dollars: float
    extrinsic: float
    ex_date: str
    estimated: bool
    note: _containers.RepeatedScalarFieldContainer[str]
    def __init__(self, symbol: _Optional[str] = ..., expiration: _Optional[str] = ..., strike: _Optional[float] = ..., right: _Optional[_Union[TicketRight, str]] = ..., contracts: _Optional[int] = ..., state: _Optional[_Union[AssignmentState, str]] = ..., reason: _Optional[str] = ..., dollars: _Optional[float] = ..., extrinsic: _Optional[float] = ..., ex_date: _Optional[str] = ..., estimated: _Optional[bool] = ..., note: _Optional[_Iterable[str]] = ...) -> None: ...

class TicketDividend(_message.Message):
    __slots__ = ("ex_date", "cash", "projected")
    EX_DATE_FIELD_NUMBER: _ClassVar[int]
    CASH_FIELD_NUMBER: _ClassVar[int]
    PROJECTED_FIELD_NUMBER: _ClassVar[int]
    ex_date: str
    cash: float
    projected: bool
    def __init__(self, ex_date: _Optional[str] = ..., cash: _Optional[float] = ..., projected: _Optional[bool] = ...) -> None: ...

class TicketGridBounds(_message.Message):
    __slots__ = ("prices", "dates", "values")
    PRICES_FIELD_NUMBER: _ClassVar[int]
    DATES_FIELD_NUMBER: _ClassVar[int]
    VALUES_FIELD_NUMBER: _ClassVar[int]
    prices: int
    dates: int
    values: int
    def __init__(self, prices: _Optional[int] = ..., dates: _Optional[int] = ..., values: _Optional[int] = ...) -> None: ...

class Ticket(_message.Message):
    __slots__ = ("id", "underlying", "revision", "name", "generated_name", "strategy", "limit", "basis", "created_us", "updated_us", "data_time_us", "spot", "spot_source", "leg", "totals", "payoff", "margin", "european_formula", "note", "estimated", "probability", "assignment", "dividend", "spot_received_us", "grid_bounds")
    ID_FIELD_NUMBER: _ClassVar[int]
    UNDERLYING_FIELD_NUMBER: _ClassVar[int]
    REVISION_FIELD_NUMBER: _ClassVar[int]
    NAME_FIELD_NUMBER: _ClassVar[int]
    GENERATED_NAME_FIELD_NUMBER: _ClassVar[int]
    STRATEGY_FIELD_NUMBER: _ClassVar[int]
    LIMIT_FIELD_NUMBER: _ClassVar[int]
    BASIS_FIELD_NUMBER: _ClassVar[int]
    CREATED_US_FIELD_NUMBER: _ClassVar[int]
    UPDATED_US_FIELD_NUMBER: _ClassVar[int]
    DATA_TIME_US_FIELD_NUMBER: _ClassVar[int]
    SPOT_FIELD_NUMBER: _ClassVar[int]
    SPOT_SOURCE_FIELD_NUMBER: _ClassVar[int]
    LEG_FIELD_NUMBER: _ClassVar[int]
    TOTALS_FIELD_NUMBER: _ClassVar[int]
    PAYOFF_FIELD_NUMBER: _ClassVar[int]
    MARGIN_FIELD_NUMBER: _ClassVar[int]
    EUROPEAN_FORMULA_FIELD_NUMBER: _ClassVar[int]
    NOTE_FIELD_NUMBER: _ClassVar[int]
    ESTIMATED_FIELD_NUMBER: _ClassVar[int]
    PROBABILITY_FIELD_NUMBER: _ClassVar[int]
    ASSIGNMENT_FIELD_NUMBER: _ClassVar[int]
    DIVIDEND_FIELD_NUMBER: _ClassVar[int]
    SPOT_RECEIVED_US_FIELD_NUMBER: _ClassVar[int]
    GRID_BOUNDS_FIELD_NUMBER: _ClassVar[int]
    id: str
    underlying: str
    revision: int
    name: str
    generated_name: str
    strategy: str
    limit: float
    basis: TicketBasis
    created_us: float
    updated_us: float
    data_time_us: float
    spot: float
    spot_source: str
    leg: _containers.RepeatedCompositeFieldContainer[TicketLeg]
    totals: TicketTotals
    payoff: TicketPayoff
    margin: TicketMargin
    european_formula: bool
    note: _containers.RepeatedScalarFieldContainer[str]
    estimated: bool
    probability: _containers.RepeatedCompositeFieldContainer[Probability]
    assignment: _containers.RepeatedCompositeFieldContainer[Assignment]
    dividend: _containers.RepeatedCompositeFieldContainer[TicketDividend]
    spot_received_us: float
    grid_bounds: TicketGridBounds
    def __init__(self, id: _Optional[str] = ..., underlying: _Optional[str] = ..., revision: _Optional[int] = ..., name: _Optional[str] = ..., generated_name: _Optional[str] = ..., strategy: _Optional[str] = ..., limit: _Optional[float] = ..., basis: _Optional[_Union[TicketBasis, str]] = ..., created_us: _Optional[float] = ..., updated_us: _Optional[float] = ..., data_time_us: _Optional[float] = ..., spot: _Optional[float] = ..., spot_source: _Optional[str] = ..., leg: _Optional[_Iterable[_Union[TicketLeg, _Mapping]]] = ..., totals: _Optional[_Union[TicketTotals, _Mapping]] = ..., payoff: _Optional[_Union[TicketPayoff, _Mapping]] = ..., margin: _Optional[_Union[TicketMargin, _Mapping]] = ..., european_formula: _Optional[bool] = ..., note: _Optional[_Iterable[str]] = ..., estimated: _Optional[bool] = ..., probability: _Optional[_Iterable[_Union[Probability, _Mapping]]] = ..., assignment: _Optional[_Iterable[_Union[Assignment, _Mapping]]] = ..., dividend: _Optional[_Iterable[_Union[TicketDividend, _Mapping]]] = ..., spot_received_us: _Optional[float] = ..., grid_bounds: _Optional[_Union[TicketGridBounds, _Mapping]] = ...) -> None: ...

class Selection(_message.Message):
    __slots__ = ("symbol", "ticket")
    SYMBOL_FIELD_NUMBER: _ClassVar[int]
    TICKET_FIELD_NUMBER: _ClassVar[int]
    symbol: str
    ticket: str
    def __init__(self, symbol: _Optional[str] = ..., ticket: _Optional[str] = ...) -> None: ...
