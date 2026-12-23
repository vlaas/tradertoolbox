"""The broker interface (GEN-09).

Everything the application asks of a broker is a method of :class:`Broker`, so another broker
can be judged against this list. The list grows with the packages that need it:

- WP-0.3, here: the REST reads of market data. Instruments, option chains (equity and
  futures), market metrics and the streaming token. All are read-only (GEN-01, BRK-08).
  Instruments and chains are records of the instrument model since WP-0.5
  (``s3t.broker.instruments``).
- WP-0.4, here: the stream session. Subscribe, unsubscribe, events as plain batches of the
  application's own records, the connection state. Candles come over the stream. Also
  ``source()`` and ``data_time()``, which say what kind of data the broker serves and which
  instant it belongs to (GEN-11).
- WP-1.8, part 1, here: the search of symbols and the reading of the broker's own lists
  (:class:`SymbolMatch`, :class:`BrokerWatchlist`, :class:`PublicWatchlist`), and the broker's
  IV rank in the market metrics. All are reads: a list is read and never written, changed or
  deleted at the broker (GEN-01; decided 2026-12-19).
- R5: the account reads (positions, balances, transactions).

Nothing in the interface places, changes or cancels an order or changes account state, and
nothing may be added that does (GEN-01).

Once a document is typed, this interface returns only the typed record and the broker's JSON
stays inside ``s3t.broker.tastytrade`` (decided 2026-11-22). The market metrics are a record
since WP-1.1 (:class:`MarketMetrics`), which typed the dividend fields; WP-1.2 added the
earnings and the IV per expiration. The other fields of the broker's document join when a
package needs them. A test of the repository holds the rule for the keys of the instruments,
the chains and the metrics.

The stream is typed too (decided 2026-11-23): no field name of the broker's feed and no
value "as received" crosses this interface. The broker module converts every event into the
records below.

The interface is neutral (GEN-09 as amended 2026-11-28; WP-1.3R, part 2): it names what the
application needs, not how one broker provides it. How a broker opens its stream and keeps its
session is that broker's own. So there is no call for a streaming token here, and the state of
the connection is :class:`BrokerStatus`: a state every broker has, the use of the request
limit, and the broker's own detail as named text that the application shows and does not
interpret. A test of the repository holds this, and that only the composition and the fake
broker import the module of a broker.
"""

import math
import re
from collections.abc import Callable, Collection, Iterator, Mapping, Sequence
from dataclasses import dataclass, fields
from datetime import date, datetime
from enum import StrEnum
from typing import Any, Literal, Protocol

from s3t.broker.instruments import Future, OptionChain, OptionContract, Security

type JsonObject = Mapping[str, Any]
"""A JSON object as the broker sent it. Treat it as read-only."""


@dataclass(frozen=True)
class DividendFacts:
    """What a broker states of the cash dividends of a stock or an ETF (REF-02): one payment.

    Tastytrade states the latest ex-date it knows and the amount of that payment. In the 133
    documents of 2026-11-11 to 2026-11-19 that ``tt`` captured, the date was a past one for
    every payer: the last dividend, not the next (note B, addendum "WP-1.1"). It states no
    payment frequency. Later ex-dates are projected from this one (``s3t.refdata.dividends``).
    """

    ex_date: date
    """The ex-date of the payment: usually the last one, and the next one if the broker
    states it once it is declared (not seen)."""
    amount: float
    """Cash per share of that payment. Above zero."""
    pay_date: date | None = None


type TimeOfDay = Literal["before_open", "after_close"]


@dataclass(frozen=True)
class EarningsFacts:
    """What a broker states of the next or the last earnings report of a stock (REF-03).

    Tastytrade states one date. In the 133 documents that ``tt`` captured it was a coming date
    in 10 and a past one in 13, the report before; 96 had none, ETFs and indexes among them
    (note B, addendum "WP-1.2"). So the date is kept as stated, and a reader takes it as the
    next report only when it lies ahead.
    """

    report_date: date
    time_of_day: TimeOfDay | None = None
    """Before the open or after the close; None when the broker does not say."""
    estimated: bool | None = None
    """The broker marks the date as an estimate; None when it does not say."""


@dataclass(frozen=True)
class ExpirationIV:
    """The broker's implied volatility of one expiration of an underlying (its "IVx"): a
    fraction per year. It is the broker's figure and is never mixed with the application's own
    IV (VOL-02)."""

    expiration_date: date
    settlement: Literal["am", "pm"]
    """With the date it tells the roots of one underlying apart, SPX (AM) from SPXW (PM)."""
    iv: float | None
    """None where the broker states no value (1 of 4,288 entries captured)."""


@dataclass(frozen=True)
class MarketMetrics:
    """The market metrics of one underlying, as far as they are typed (WP-1.1: dividends;
    WP-1.2: the earnings and the IV per expiration; WP-1.4: the IV index and the time of the IV
    figures; WP-1.8: the broker's IV rank and its time)."""

    symbol: str
    dividend: DividendFacts | None = None
    """None where the broker states no dividend: a stock that pays none, an index."""
    earnings: EarningsFacts | None = None
    """None where the broker states no report date: an ETF, an index."""
    expiration_ivs: tuple[ExpirationIV, ...] = ()
    """Sorted by date, AM before PM."""
    iv_index: float | None = None
    """The broker's one implied volatility of the underlying, over its expirations: a fraction
    per year. The broker's figure, like the IV per expiration, and never mixed with the
    application's own (VOL-02). None where the broker states none."""
    iv_updated_at: datetime | None = None
    """When the broker last computed its IV figures. Tastytrade renews them about every 30
    minutes in the regular session (40 stamps in the 173 documents that ``tt`` holds, counted
    2026-11-29). Its entries per expiration carry no time of their own; that this one is theirs
    too is assumed. None where the broker states none."""
    broker_iv_rank: float | None = None
    """The broker's IV rank: where its IV of the underlying stands in the range of the last
    year, 0 at the low and 100 at the high, as the broker's platform shows it. **It can be above
    100** and is not cut (Tastytrade: 12 of the 173 documents that ``tt`` holds, counted
    2026-12-19). It is the broker's figure, named as the broker's wherever it is shown (decided
    2026-12-19), and never mixed with the application's own rank, which comes with R3 (VOL-04).
    None where the broker states none."""
    broker_iv_rank_updated_at: datetime | None = None
    """When the broker computed that rank. Tastytrade stamps the rank itself, within a minute
    after its IV figures in 172 of the 173 documents and up to 35 minutes after in one. None
    where the broker states none."""


type SymbolKind = Literal["equity", "index", "future", "option", "crypto", "unknown"]
"""What a symbol of a search or of a list is, as far as the broker says (decided 2026-12-19):

- ``equity``: a stock or an ETF. The two are not told apart here: a list's entry never says
  which, and a match only sometimes (:attr:`SymbolMatch.fund`). The instrument itself says it
  (:class:`s3t.broker.instruments.Security`).
- ``index``, ``future`` (a product or one contract), ``crypto``.
- ``option``: an option on anything.
- ``unknown``: the broker does not say, or says a kind that the broker module does not know.
  Never an error.

The kind is how the application tells what it can quote. It never reads a symbol for that:
a symbol is the broker's name of the instrument, an opaque key, with whatever marks the broker
writes into it (``/ES``, ``BRK/B``)."""


@dataclass(frozen=True, slots=True)
class SymbolMatch:
    """One match of a search of symbols (WB-09)."""

    symbol: str
    """The broker's name of the instrument: what its other reads take."""
    name: str
    """The broker's description: a company, a fund, an index, a product. Empty where the broker
    states none."""
    kind: SymbolKind
    options: bool | None
    """Whether the broker says that options are listed on it; None where it does not say. The
    broker's mark, and not to be relied on: a reader shows it and hides no match for it.
    Tastytrade said false for a share class whose option chain it gave in the same run, with 15
    expirations (measured 2026-12-19)."""
    fund: bool | None = None
    """True where the broker marks an ``equity`` as a fund (an ETF); None where it does not say.
    Tastytrade says it of its funds and says nothing of anything else: it was true or absent in
    about 100 matches and never false (measured 2026-12-19). So None is no word that a match is
    a stock: an exchange-traded note had none either."""


@dataclass(frozen=True, slots=True)
class WatchlistEntry:
    symbol: str
    kind: SymbolKind


@dataclass(frozen=True, slots=True)
class BrokerWatchlist:
    """One of the person's own lists at the broker, whole. The application copies it into a list
    of its own when the person asks (decided 2026-12-19); it never writes one back. What
    identifies the person or the list at the broker is not here: a list is known by its name."""

    name: str
    entries: tuple[WatchlistEntry, ...]
    """In the broker's order. Anything can be among them: a future, an option, a kind the
    application does not quote."""


@dataclass(frozen=True, slots=True)
class PublicWatchlist:
    """One of the lists that a broker publishes for everybody: its name and its size, not its
    entries (decided 2026-12-19: Tastytrade has 65 with 14,030 entries, and R1 shows none). It
    had a heading too, ``group``, until 2026-12-19 (WP-1.8, part 2): Tastytrade states none
    with the sizes, and nothing read it."""

    name: str
    count: int | None
    """How many entries it has; None where the broker does not say. Tastytrade says it."""


type BrokerState = Literal["ready", "retrying", "refused"]
"""The state of the broker's connection for requests, as every broker has it:

- ``ready``: requests are answered, or none was needed yet and nothing is wrong.
- ``retrying``: the broker could not be asked the last time; the next request tries again.
  ``last_error`` says why.
- ``refused``: the broker refuses this application's access. No request is made until the
  backend is started again with access that the broker takes; ``last_error`` says why.
"""


@dataclass(frozen=True)
class BrokerDetail:
    """One fact of the broker's own that the application shows and does not interpret: how its
    session stands, in the broker module's words. An instant goes in ``at`` and not into the
    text, so that the app shows it in the zone the user chose."""

    name: str
    text: str
    at: datetime | None = None
    """UTC."""


@dataclass(frozen=True)
class BrokerStatus:
    """The state of the broker's connection for requests, for the status bar and the health
    route (BRK-09). Neutral since 2026-11-28 (GEN-09 as amended; WP-1.3R): it says what the
    application needs to know of any broker. How one broker keeps its session (a token, its
    life, its renewals) is that broker's ``detail``."""

    state: BrokerState
    since: datetime | None
    """UTC. When this state began; None while the broker was never asked."""
    last_error: str | None
    """Why the broker could not be asked, or why it refuses. None while it is ready."""
    last_error_at: datetime | None
    """UTC."""
    rate: float
    """The configured limit: requests per second on average."""
    burst: int
    """The configured limit: requests at once after a quiet spell."""
    requests_last_minute: int
    """Requests sent in the last 60 s."""
    held_until: datetime | None
    """UTC. While the broker asked every request to wait: the end of the wait."""
    rate_limited: int
    """Times the broker answered that the limit was passed."""
    detail: tuple[BrokerDetail, ...] = ()


# ---------------------------------------------------------------------- the stream (WP-0.4)


class EventType(StrEnum):
    """The stream events the application asks for. The values are the application's own
    names; a broker module maps them to its wire names (GEN-09)."""

    QUOTE = "quote"
    TRADE = "trade"
    SUMMARY = "summary"
    GREEKS = "greeks"
    PROFILE = "profile"
    CANDLE = "candle"


type PeriodUnit = Literal["minute", "hour", "day", "week", "month"]

_UNIT_TEXT: dict[str, PeriodUnit] = {
    "m": "minute",
    "h": "hour",
    "d": "day",
    "w": "week",
    "mo": "month",
}
_PERIOD_TEXT = re.compile(r"(\d+)(mo|m|h|d|w)")


@dataclass(frozen=True, slots=True)
class CandlePeriod:
    """The length of a candle: 15 minutes, 1 day. A value of the application; the broker
    module builds its own candle symbol from it."""

    count: int
    unit: PeriodUnit

    def __post_init__(self) -> None:
        if self.count < 1 or self.unit not in _UNIT_TEXT.values():
            raise ValueError("a candle period is a count of at least 1 and a known unit")

    def text(self) -> str:
        """``15m``, ``1h``, ``1d``, ``1w``, ``1mo``: the form recordings hold."""
        letter = next(k for k, v in _UNIT_TEXT.items() if v == self.unit)
        return f"{self.count}{letter}"

    @classmethod
    def parse(cls, text: str) -> "CandlePeriod":
        m = _PERIOD_TEXT.fullmatch(text)
        if m is None:
            raise ValueError("not a candle period")
        return cls(int(m[1]), _UNIT_TEXT[m[2]])


@dataclass(frozen=True, slots=True)
class Sub:
    """One subscription: a stream symbol and an event type; for a candle also the period.

    ``symbol`` is the broker's stream symbol (the ``streamer-symbol`` of an instrument).
    Outside the broker module it is an opaque key: taken from the broker, given back to it,
    never parsed or composed.
    """

    symbol: str
    event: EventType
    period: CandlePeriod | None = None
    """Candles only, and required for them."""
    from_time: datetime | None = None
    """Candles only: history from this instant on; without it, new bars only, from the time of
    the data. An instant has a zone: one without is refused, because it would be read in the
    zone of the machine (GEN-10; 2026-11-28, WP-1.3R). It is part of the identity, so a changed
    start is another subscription."""

    def __post_init__(self) -> None:
        candle = self.event is EventType.CANDLE
        if candle and self.period is None:
            raise ValueError("a candle subscription names its period")
        if not candle and (self.period is not None or self.from_time is not None):
            raise ValueError("only a candle subscription has a period and a start time")
        if self.from_time is not None and self.from_time.utcoffset() is None:
            raise ValueError("the start of a candle subscription is an instant with its zone")


# The event records (decided 2026-11-23). A number is a float and a missing number is NaN,
# never zero and never text. A time is a UTC instant, or None when the broker gives none.
# A field is added when a package needs it.

type TradingStatus = Literal["active", "halted", "unknown"]


@dataclass(frozen=True, slots=True)
class Quote:
    symbol: str
    bid: float
    ask: float
    bid_size: float
    ask_size: float
    bid_time: datetime | None
    ask_time: datetime | None


@dataclass(frozen=True, slots=True)
class Trade:
    symbol: str
    price: float
    size: float
    time: datetime | None
    day_volume: float


@dataclass(frozen=True, slots=True)
class Summary:
    symbol: str
    day_open: float
    day_high: float
    day_low: float
    day_close: float
    prev_close: float
    open_interest: float
    day: float = math.nan
    """The trading day the summary is of, counted in days since 1970-01-01 as the columns hold
    numbers (:func:`s3t.instants.day_of` gives the date); NaN where the broker states none.
    The open interest is that day's: it is published once a day (SUB-06)."""


@dataclass(frozen=True, slots=True)
class Greeks:
    """The units are the broker's until WP-1.9 has compared them."""

    symbol: str
    time: datetime | None
    price: float
    iv: float
    delta: float
    gamma: float
    theta: float
    rho: float
    vega: float


@dataclass(frozen=True, slots=True)
class Profile:
    symbol: str
    description: str
    trading_status: TradingStatus
    halt_start: datetime | None
    halt_end: datetime | None
    high_52w: float
    low_52w: float


@dataclass(frozen=True, slots=True)
class Candle:
    symbol: str
    period: CandlePeriod
    time: datetime
    """The start of the bar. Always present: the broker module ignores a candle event
    without a time (decided 2026-11-24). On an event with ``removed`` it is not the start
    of a bar: the marker of a snapshot carries the instant where the history begins or was
    cut."""
    open: float
    high: float
    low: float
    close: float
    volume: float
    vwap: float
    iv: float
    open_interest: float
    snapshot_end: bool
    """The last event of a history snapshot, whether the history is complete or was cut at
    the broker's depth. The broker can state the marker again later; only the first one
    after a subscription ends the history."""
    removed: bool
    """Not a bar: there is no bar at this time. The marker that ends a snapshot carries
    both marks and no prices."""


type Record = Quote | Trade | Summary | Greeks | Profile | Candle
type RecordType = (
    type[Quote] | type[Trade] | type[Summary] | type[Greeks] | type[Profile] | type[Candle]
)

RECORDS: Mapping[EventType, RecordType] = {
    EventType.QUOTE: Quote,
    EventType.TRADE: Trade,
    EventType.SUMMARY: Summary,
    EventType.GREEKS: Greeks,
    EventType.PROFILE: Profile,
    EventType.CANDLE: Candle,
}
FIELDS: Mapping[EventType, tuple[str, ...]] = {
    event: tuple(f.name for f in fields(record)) for event, record in RECORDS.items()
}
"""The field names of each event's record, in the order of the columns of a batch."""


@dataclass(frozen=True, slots=True)
class EventBatch:
    """Events of one type as they arrived in one message. Plain data, no references.

    Columnar: ``columns`` holds one sequence per field of the event's record, in the order
    of ``FIELDS[event]``, all of one length. Row ``i`` of the batch is the ``i``-th value of
    every column.
    """

    seq: int
    """The stream's own counter over every item it emits, from 1."""
    event: EventType
    received_at: datetime
    """UTC. Taken when the message arrived, before it was decoded."""
    columns: tuple[Sequence[Any], ...]

    @property
    def count(self) -> int:
        return len(self.columns[0]) if self.columns else 0

    def column(self, name: str) -> Sequence[Any]:
        return self.columns[FIELDS[self.event].index(name)]

    def rows(self) -> Iterator[Record]:
        """Each event as its record. For tests and tools; a hot path reads the columns."""
        make = RECORDS[self.event]
        for values in zip(*self.columns, strict=True):
            yield make(*values)


type StreamPhase = Literal["idle", "connecting", "connected", "stalled", "disconnected", "closed"]
"""``idle``: not started. ``connecting``: opening the session. ``connected``: the session is
open and takes subscriptions; a session that has just opened holds none. ``stalled``:
connected, but no data for the configured time while data was expected; the session is
dropped next. ``disconnected``: no session; a new attempt follows after a wait. ``closed``:
closed by the application. "Resubscribing" is a state of the subscription manager, not of
the session."""


@dataclass(frozen=True, slots=True)
class StreamState:
    """The connection changed its phase (BRK-06)."""

    seq: int
    phase: StreamPhase
    at: datetime
    """UTC."""
    reason: str | None = None


@dataclass(frozen=True, slots=True)
class Gap:
    """Data was lost between two sessions of the stream (BRK-02).

    Emitted when a session is open again after a loss, before the phase ``connected`` and
    before any data of the new session. The new session holds no subscription: the data
    comes back as the subscription manager sends the granted set again.
    """

    seq: int
    last_seq: int
    """The number of the last batch before the loss; 0 if there was none."""
    since: datetime
    """UTC. When that batch arrived, or when the session was lost if there was none."""
    until: datetime
    """UTC. When the new session opened."""
    reason: str


@dataclass(frozen=True, slots=True)
class StreamNotice:
    """Something the broker's stream said that is not data: a refusal or an error."""

    seq: int
    at: datetime
    kind: Literal["rate", "refused", "error"]
    """``rate``: subscription changes came too fast, and the changes sent for this event
    type just before may not have counted. ``refused``: the broker refused a request.
    ``error``: any other error."""
    message: str
    event: EventType | None = None
    """The event type the notice belongs to, when the broker says it."""


type StreamItem = EventBatch | StreamState | Gap | StreamNotice
type StreamSink = Callable[[StreamItem], None]
"""Takes every item of a stream, in order. It must return at once and must not raise."""


@dataclass(frozen=True)
class StreamStatus:
    """The state of the session at this moment, for the status bar and the health route."""

    phase: StreamPhase
    since: datetime | None
    """UTC. When this phase began."""
    reason: str | None
    """Why the last session ended or stalled."""
    connected_at: datetime | None
    last_data_at: datetime | None
    reconnects: int
    """Sessions opened after the first one."""
    stalled: bool
    """The last session was given up for its silence (BRK-03), and no data has come since. The
    phase ``stalled`` itself lasts no time: the session is dropped at once."""
    stalls: int
    last_gap: Gap | None
    subscribed: int
    """Pairs sent on the current connection and not removed since: the count the hard cap is
    held against. A pair that was sent twice counts once."""
    candles: int
    """The candle subscriptions among them."""
    limit: int
    """The hard cap on ``subscribed``."""
    candle_limit: int
    aggregation_period: float | None
    """Seconds, as the server granted it."""
    parse_errors: int
    """Messages of the broker that could not be read. Not zero means a fault."""
    sink_errors: int
    """Items the sink raised for. Not zero means a fault."""
    ignored_events: int
    """Candle events left out for a missing time or an unknown symbol form."""
    loop_errors: int = 0
    """Errors that the session did not expect and went on from as from a lost connection. Not
    zero means a fault."""


class Stream(Protocol):
    """One streaming session. It connects, keeps the connection alive, and reconnects by
    itself after a loss or a stall. It keeps no subscription set and never subscribes by
    itself: after a reconnect it is open and empty (decided 2026-11-23). Only the
    subscription manager calls ``subscribe`` and ``unsubscribe`` (SUB-02)."""

    def start(self) -> None:
        """Begin connecting. Returns at once; the sink sees the progress."""
        ...

    async def subscribe(self, subs: Collection[Sub]) -> None:
        """Send these subscriptions now, on the current connection. Returns when they were
        handed to the connection. Raises :class:`StreamRefused` when the session is not
        connected, or when the call would go beyond the hard cap; then nothing was sent."""
        ...

    async def unsubscribe(self, subs: Collection[Sub]) -> None:
        """Send these removals now, on the current connection. Raises
        :class:`StreamRefused` when the session is not connected."""
        ...

    def status(self) -> StreamStatus: ...

    async def aclose(self) -> None: ...


@dataclass(frozen=True)
class DataSource:
    """What kind of data a broker serves (GEN-11)."""

    kind: Literal["live", "fake", "replay"]
    recorded_on: date | None = None
    """Replay only: the New York date of the recording."""

    @property
    def mark(self) -> str | None:
        """The permanent mark for the screens; None on the live broker."""
        if self.kind == "fake":
            return "SYNTHETIC DATA"
        if self.kind == "replay":
            return f"REPLAY {self.recorded_on.isoformat()}" if self.recorded_on else "REPLAY"
        return None


class BrokerError(Exception):
    """A broker call failed. The message is redacted and never holds a secret."""

    def __init__(self, message: str, *, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


class AuthError(BrokerError):
    """The broker refused the credentials, or the token renewal failed."""


class NotFound(BrokerError):
    """The broker does not know the symbol or the path (HTTP 404)."""


class RateLimited(BrokerError):
    """The broker kept refusing for the request rate (HTTP 429) after the retries."""

    def __init__(
        self, message: str, *, status: int | None = 429, retry_after: float | None = None
    ) -> None:
        super().__init__(message, status=status)
        self.retry_after = retry_after


class BrokerUnavailable(BrokerError):
    """The broker could not be reached, or kept answering with a server error."""


class BrokerProtocolError(BrokerError):
    """The broker answered with a status or a body that the client does not expect."""


class ForbiddenCall(BrokerError):
    """A request outside the allow-list. A programming error: it never reaches the network."""


type RefusalReason = Literal["not_connected", "limit", "candle_limit"]


class StreamRefused(BrokerError):
    """The session did not take a subscribe or unsubscribe call (decided 2026-11-23).

    ``not_connected``: there is no open session now, or it was lost during the sending; the
    next session starts empty, so nothing of the call counts. ``limit`` and
    ``candle_limit``: the call would go beyond the session's hard cap; nothing was sent.
    The cap is a backstop that the subscription manager never reaches in correct operation.
    """

    def __init__(self, message: str, *, reason: RefusalReason) -> None:
        super().__init__(message)
        self.reason: RefusalReason = reason


class Broker(Protocol):
    """What the application asks of a broker. Every method is a read."""

    async def equity(self, symbol: str) -> Security:
        """A stock, an ETF or an index."""
        ...

    async def equity_option(self, symbol: str) -> OptionContract:
        """One option on a stock, an ETF or an index by its symbol, with exercise style and
        the instants the broker states."""
        ...

    async def option_chain(self, underlying: str) -> OptionChain:
        """All option roots, expirations and strikes of an underlying."""
        ...

    async def future(self, symbol: str) -> Future:
        """One futures contract, for example ``/ESZ6``."""
        ...

    async def future_option(self, symbol: str) -> OptionContract:
        """One futures option by its symbol."""
        ...

    async def futures_option_chain(self, root: str) -> OptionChain:
        """The futures of a product and their option expirations and strikes, for example
        ``/ES``."""
        ...

    async def market_metrics(self, symbols: Sequence[str]) -> list[MarketMetrics]:
        """The market metrics, one record per known symbol: the dividend the broker states
        (WP-1.1), the earnings and the IV per expiration (WP-1.2), the IV index and the time of
        the IV figures (WP-1.4). A broker's document may hold more (ranks and percentiles of
        the IV, historical volatility, liquidity, beta); it joins the record with the packages
        that use it. Since WP-1.8 also the broker's IV rank and its time."""
        ...

    async def search_symbols(self, text: str) -> list[SymbolMatch]:
        """The broker's matches for a symbol, a part of one or a name, in the broker's order,
        the exact symbol first. As many as the broker gives: Tastytrade gives 20 at most
        (inferred 2026-12-19), so one letter can be asked. An empty list means that the broker
        knows no match, and so does a text that the broker cannot be asked for (an empty one, a
        character no symbol and no search takes), for which no request is made:
        :meth:`searchable` tells the two apart. While the broker cannot be asked the call
        raises as every read does (decided 2026-12-19): the caller says that the broker's
        matches are missing."""
        ...

    def searchable(self, text: str) -> bool:
        """Whether :meth:`search_symbols` would ask the broker for this text. No request. Where
        it is False the search answers with an empty list and has asked nobody: a reader that
        shows "no match" for it would say what the broker never said (the review of
        2026-12-23). What a broker's search takes is the broker module's to know."""
        ...

    async def watchlists(self) -> list[BrokerWatchlist]:
        """The person's own lists at the broker, each whole, in the broker's order. Asked when
        the person asks for them and not through the day."""
        ...

    async def public_watchlists(self) -> list[PublicWatchlist]:
        """The names and the sizes of the lists the broker publishes, in the broker's order.
        Never their entries."""
        ...

    def status(self) -> BrokerStatus:
        """The state of the connection for requests, at this moment (BRK-09)."""
        ...

    def stream(self, sink: StreamSink) -> Stream:
        """The streaming session. Its items go to ``sink``. A broker has one session; a
        second call closes nothing and is an error."""
        ...

    def source(self) -> DataSource:
        """Live, fake or replay (GEN-11)."""
        ...

    def data_time(self) -> datetime:
        """UTC. The instant the broker's data belongs to: the wall clock on the live and
        the fake broker, the position in the recording on a replay. Time to expiry and the
        age of a quote are measured against it, never against the system clock."""
        ...

    async def aclose(self) -> None:
        """Release the connections."""
        ...
