from google.protobuf.internal import containers as _containers
from google.protobuf import descriptor as _descriptor
from google.protobuf import message as _message
from collections.abc import Iterable as _Iterable, Mapping as _Mapping
from typing import ClassVar as _ClassVar, Optional as _Optional, Union as _Union

DESCRIPTOR: _descriptor.FileDescriptor

class WatchlistSummary(_message.Message):
    __slots__ = ("id", "name", "revision", "count")
    ID_FIELD_NUMBER: _ClassVar[int]
    NAME_FIELD_NUMBER: _ClassVar[int]
    REVISION_FIELD_NUMBER: _ClassVar[int]
    COUNT_FIELD_NUMBER: _ClassVar[int]
    id: str
    name: str
    revision: int
    count: int
    def __init__(self, id: _Optional[str] = ..., name: _Optional[str] = ..., revision: _Optional[int] = ..., count: _Optional[int] = ...) -> None: ...

class Watchlists(_message.Message):
    __slots__ = ("list", "most_lists", "most_entries")
    LIST_FIELD_NUMBER: _ClassVar[int]
    MOST_LISTS_FIELD_NUMBER: _ClassVar[int]
    MOST_ENTRIES_FIELD_NUMBER: _ClassVar[int]
    list: _containers.RepeatedCompositeFieldContainer[WatchlistSummary]
    most_lists: int
    most_entries: int
    def __init__(self, list: _Optional[_Iterable[_Union[WatchlistSummary, _Mapping]]] = ..., most_lists: _Optional[int] = ..., most_entries: _Optional[int] = ...) -> None: ...

class WatchlistEntry(_message.Message):
    __slots__ = ("symbol", "kind")
    SYMBOL_FIELD_NUMBER: _ClassVar[int]
    KIND_FIELD_NUMBER: _ClassVar[int]
    symbol: str
    kind: str
    def __init__(self, symbol: _Optional[str] = ..., kind: _Optional[str] = ...) -> None: ...

class Watchlist(_message.Message):
    __slots__ = ("id", "name", "revision", "entry")
    ID_FIELD_NUMBER: _ClassVar[int]
    NAME_FIELD_NUMBER: _ClassVar[int]
    REVISION_FIELD_NUMBER: _ClassVar[int]
    ENTRY_FIELD_NUMBER: _ClassVar[int]
    id: str
    name: str
    revision: int
    entry: _containers.RepeatedCompositeFieldContainer[WatchlistEntry]
    def __init__(self, id: _Optional[str] = ..., name: _Optional[str] = ..., revision: _Optional[int] = ..., entry: _Optional[_Iterable[_Union[WatchlistEntry, _Mapping]]] = ...) -> None: ...

class MetricRows(_message.Message):
    __slots__ = ("symbol", "broker_iv_rank", "broker_iv_rank_at_us", "earnings", "earnings_time", "problem", "missing")
    SYMBOL_FIELD_NUMBER: _ClassVar[int]
    BROKER_IV_RANK_FIELD_NUMBER: _ClassVar[int]
    BROKER_IV_RANK_AT_US_FIELD_NUMBER: _ClassVar[int]
    EARNINGS_FIELD_NUMBER: _ClassVar[int]
    EARNINGS_TIME_FIELD_NUMBER: _ClassVar[int]
    PROBLEM_FIELD_NUMBER: _ClassVar[int]
    MISSING_FIELD_NUMBER: _ClassVar[int]
    symbol: _containers.RepeatedScalarFieldContainer[str]
    broker_iv_rank: _containers.RepeatedScalarFieldContainer[float]
    broker_iv_rank_at_us: _containers.RepeatedScalarFieldContainer[float]
    earnings: _containers.RepeatedScalarFieldContainer[str]
    earnings_time: _containers.RepeatedScalarFieldContainer[str]
    problem: str
    missing: _containers.RepeatedScalarFieldContainer[str]
    def __init__(self, symbol: _Optional[_Iterable[str]] = ..., broker_iv_rank: _Optional[_Iterable[float]] = ..., broker_iv_rank_at_us: _Optional[_Iterable[float]] = ..., earnings: _Optional[_Iterable[str]] = ..., earnings_time: _Optional[_Iterable[str]] = ..., problem: _Optional[str] = ..., missing: _Optional[_Iterable[str]] = ...) -> None: ...
