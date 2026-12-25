"""Configuration loading (GEN-08).

Machine-specific values (the listen address, the host name, paths to the environment file and
the stores, the T3 location) come from one TOML file, never from code. The documented example
is ``config/s3t.example.toml`` in the repository.

The file is found in this order: the path given to :func:`load_config`, the ``S3T_CONFIG``
environment variable, ``config/s3t.toml`` below the current directory.

Relative paths in the file are resolved against the file's own directory, and ``~`` is
expanded, so the result does not depend on where the backend was started. Unknown keys and
values of the wrong type are refused, so a misspelt key fails instead of being ignored.

Broker secrets are not part of this file. It only names the environment file that holds them.
"""

import ipaddress
import os
import re
import tomllib
from collections.abc import Mapping
from datetime import date, datetime, time
from pathlib import Path
from typing import Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)

ENV_VAR = "S3T_CONFIG"
DEFAULT_PATH = Path("config") / "s3t.toml"
EXAMPLE_NAME = "config/s3t.example.toml"

_HOST_LABEL = re.compile(r"(?!-)[A-Za-z0-9-]{1,63}(?<!-)")
_RECORDING = re.compile(r"[A-Za-z0-9_-]+")


class ConfigError(Exception):
    """The configuration file is missing, unreadable or invalid."""


class _Section(BaseModel):
    # Strict: a quoted number or a number where a path belongs is an error, not a conversion.
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class ServerConfig(_Section):
    listen_address: str
    """One IP address to listen on; never a wildcard address (prepares SEC-03)."""
    port: int = Field(ge=1, le=65535)
    host_name: str | None = None
    """The name the browser uses to reach the backend. With it, that name is an accepted origin
    beside the listen address (SEC-02)."""
    hidden_s: float = Field(default=10.0, ge=0.0, le=86400.0)
    """A page that is hidden gives up what it shows after this many seconds: its quotes, chain
    and ticket subscriptions end (decision 7 of 2026-12-02; WP-1.4D). 0: at once."""

    @field_validator("listen_address")
    @classmethod
    def _one_address(cls, value: str) -> str:
        try:
            address = ipaddress.ip_address(value)
        except ValueError:
            raise ValueError("must be an IP address literal, not a host name") from None
        if address.is_unspecified:
            raise ValueError("must be one address, not a wildcard that listens on all")
        return str(address)

    @field_validator("host_name")
    @classmethod
    def _host_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        labels = value.rstrip(".").split(".")
        if len(value) > 253 or not all(_HOST_LABEL.fullmatch(label) for label in labels):
            raise ValueError("must be a plain host name, without scheme, port or path")
        return value

    @property
    def origins(self) -> frozenset[str]:
        """The origins a browser states for a page of this backend, as it writes them: lower
        case, no final dot, an IPv6 address in brackets, and no port where it is the default.
        Plain HTTP only: TLS comes with the phone step (architecture note, section 6)."""
        address = self.listen_address
        hosts = [f"[{address}]" if ":" in address else address]
        if self.host_name is not None:
            hosts.append(self.host_name.rstrip(".").lower())
        port = "" if self.port == 80 else f":{self.port}"
        return frozenset(f"http://{host}{port}" for host in hosts)


class PathsConfig(_Section):
    env_file: Path
    """The git-ignored environment file with the broker secrets."""
    data_dir: Path
    """Downloads and local recordings. Inside the repository it must be git-ignored (GEN-07)."""
    state_file: Path
    """The SQLite state store (STO-01)."""
    backup_dir: Path | None = None
    """Where copies of the state store go (STO-07); ``backups`` beside it when not given."""
    t3_root: Path | None = None
    """The optional read-only T3 store (STO-04)."""
    frontend_dir: Path | None = None
    """The built frontend that the backend serves (SEC-07); ``frontend/dist`` of the repository
    the backend runs from when not given."""
    tt_dir: Path | None = None
    """The optional directory of the owner's ``tt``: the replica of the platform's numbers and
    its captures. Only the tests marked ``captures`` read it (implementation plan, 3.2); the
    backend does not. Without it they look for ``tt`` beside the repository."""

    @property
    def recordings_dir(self) -> Path:
        """Local recordings of broker sessions (implementation plan 3.2)."""
        return self.data_dir / "recordings"

    @property
    def backups(self) -> Path:
        """Where copies of the state store go."""
        return self.backup_dir or self.state_file.parent / "backups"

    @property
    def rates_dir(self) -> Path:
        """The downloaded rate series (REF-01)."""
        return self.data_dir / "rates"


class BrokerConfig(_Section):
    """Which broker the backend runs on (GEN-11), and the REST client's request limit (BRK-04,
    decided 2026-11-22, WP-0.3). The broker's real limits are not published or measured yet
    (WP-0.9). The defaults are conservative: the probe of note B ran at one call per second
    without a refusal.

    ``recording`` and ``fake_start`` may stay in the file while another source is chosen, so that
    changing the source is a change of one line. Decided 2026-11-27 (owner, WP-0.7 review).
    """

    source: Literal["live", "fake", "replay"] = "live"
    recording: str | None = None
    """Replay only: the name of a recording below ``data_dir/recordings``."""
    fake_start: datetime | None = None
    """Fake only: the instant at which the synthetic market's clock starts; the wall clock when
    not given. The synthetic market moves in the regular session only."""
    account_nickname: str | None = None
    """What the app shows for the account, never its number (GEN-03)."""
    rest_rate: float = Field(default=2.0, gt=0, le=50)
    """Requests per second, on average."""
    rest_burst: int = Field(default=4, ge=1, le=100)
    """Requests that may go at once after a quiet spell."""

    @field_validator("recording")
    @classmethod
    def _plain_name(cls, value: str | None) -> str | None:
        if value is not None and not _RECORDING.fullmatch(value):
            raise ValueError("must be a name of letters, digits, '-' and '_', not a path")
        return value

    @field_validator("fake_start")
    @classmethod
    def _an_instant(cls, value: datetime | None) -> datetime | None:
        if value is not None and value.tzinfo is None:
            raise ValueError("must state its offset, for example 2026-11-20T15:00:00Z")
        return value

    @field_validator("account_nickname")
    @classmethod
    def _not_the_number(cls, value: str | None) -> str | None:
        # An account number has five digits in a row; "Roth 2025" is a name (decided 2026-11-26).
        if value is not None and (not value.strip() or re.search(r"\d{5}", value)):
            raise ValueError("must be a name, and not the account number")
        return value

    @model_validator(mode="after")
    def _replay_names_its_recording(self) -> "BrokerConfig":
        if self.source == "replay" and self.recording is None:
            raise ValueError("the replay needs the name of a recording")
        return self


class StreamConfig(_Section):
    """The streaming session (BRK-02, BRK-03). Decided 2026-11-23 (owner, WP-0.4 review)."""

    aggregation_period: float = Field(default=0.5, ge=0.1, le=60)
    """Seconds. The period asked of the feed; the server grants it or its own."""
    stall_after: float = Field(default=60.0, ge=5, le=3600)
    """Seconds without data, while the market is open and something is subscribed, after
    which the session is taken for stalled and dropped (BRK-03)."""


CHUNK = 100
"""Subscription changes of one message at most: the feed sends its changes in chunks of this size
(``s3t.broker.limits.ChangePacer``, ``burst``; a test holds the two together)."""


class SubscriptionsConfig(_Section):
    """The subscription budget (SUB-02). Decided 2026-11-23 (owner, WP-0.4 review).

    ``limit`` is the application's own: 11,000, well below the published 25,000 (note B,
    section 7), so that the broker's own app and the owner's other programs have room on the
    same account. It is the session's hard cap. The manager grants up to ``limit`` less
    ``reserve``: 10,000. Nothing draws on the reserve; it is the distance between what the
    manager grants and where the session refuses. The candle and change limits are the
    published ones. The budget counts symbol and event pairs, the cautious reading until
    WP-0.9 has measured how the broker counts.
    """

    limit: int = Field(default=11_000, ge=1)
    reserve: int = Field(default=1_000, ge=0)
    candle_limit: int = Field(default=100, ge=0)
    candle_reserve: int = Field(default=5, ge=0)
    changes_per_minute: int = Field(default=10_000, ge=100)
    change_reserve: int = Field(default=2_000, ge=0)
    refill_rate: float = Field(default=1_000.0, ge=150, le=10_000)
    """Changes a second of the refill after a return of the stream, when the session before
    lasted 60 s at least; after a shorter one, and for every other change, 150 a second
    (decided 2026-12-08, owner). The minute's budget holds for both; a rate error ends it."""
    hold_s: float = Field(default=15.0, ge=0, le=3600)
    """Seconds the feed holds a pair that left every demand, when its consumer asked for the
    hold (SUB-04; decided 2026-12-02): asked for again in that time it costs no subscription
    change and has its value at once. To be tuned on real use. 0: nothing is held."""
    most_released: int = Field(default=1_000, ge=0)
    """Released pairs held at most; beyond it the oldest go at once (decided 2026-12-02). An
    estimate: twice what one underlying asks under the rules of that day. They have no claim on
    the budget: the grant takes their room first. 0: nothing is held."""
    rest_s: float = Field(default=1.0, ge=0, le=60)
    """Seconds a pair has to stand in a demand before it counts, where its consumer marked it
    as following a control that moves: the rows in view, a date (decided 2026-12-02; WP-1.4D,
    part 2). A scroll or a date control then asks for none of what it passes. A marked pair
    that the connection still holds is granted at once. 0: nothing rests."""

    @model_validator(mode="after")
    def _reserves_fit(self) -> "SubscriptionsConfig":
        if self.reserve >= self.limit:
            raise ValueError("reserve must be below limit")
        if self.candle_reserve > self.candle_limit:
            raise ValueError("candle_reserve must not exceed candle_limit")
        if self.changes_per_minute - self.change_reserve < CHUNK:
            raise ValueError(f"changes_per_minute less change_reserve must leave at least {CHUNK}")
        return self

    @property
    def budget(self) -> int:
        """Subscriptions the manager may hold."""
        return self.limit - self.reserve

    @property
    def candle_budget(self) -> int:
        return self.candle_limit - self.candle_reserve

    @property
    def change_budget(self) -> int:
        """Subscription changes allowed in any 60 s."""
        return self.changes_per_minute - self.change_reserve


class CalendarConfig(_Section):
    """What the exchange calendar cannot know (REF-04). Decided 2026-11-25 (WP-0.6)."""

    closures: list[date] = Field(default_factory=list)
    """Days on which the exchanges are closed and the installed calendar does not say so. A
    closure is announced about ten days ahead, and a release of the calendar package that knows
    it is refused for two weeks (requirements, section 3, the version rule)."""


class RatesConfig(_Section):
    """The rate curve (REF-01). Decided 2026-11-25 (WP-0.6)."""

    download: bool = True
    """Whether the series are downloaded from FRED. Without it, what was downloaded before is
    used, and the flat rate after that."""
    refresh_hours: float = Field(default=12.0, ge=1, le=168)
    """Hours from a complete download to the next one."""
    max_age_days: int = Field(default=10, ge=3, le=366)
    """A series whose latest value is older than this many days is left out of the curve."""
    flat_rate: float = Field(default=0.04, ge=-0.05, le=0.5)
    """The fallback: one continuously compounded rate, as a fraction (0.04 is 4%)."""


class LoginConfig(_Section):
    """The login (SEC-01). Decided 2026-11-26 (owner, WP-0.7 review)."""

    session_hours: int = Field(default=48, ge=1, le=8760)
    """Hours from the last use of a session to its end; a use is a touch of a page by the person
    (``s3t.system.login``). Raise it to stay logged in longer."""


class StoreConfig(_Section):
    """The state store (STO-07). Decided 2026-11-26 (owner, WP-0.7 review)."""

    daily_copy: bool = True
    """Whether the running backend copies the state file once a day. Every copy is kept."""


class ProcessConfig(_Section):
    """The process (PRF-09). Decided 2026-11-27 (owner, WP-0.9): observed, not limited."""

    memory_bound_mb: int = Field(default=1024, ge=64, le=1_048_576)
    """The bound of the peak resident memory, in MiB. Above it the backend logs a warning and the
    health route says since when; nothing else happens."""


class DividendsConfig(_Section):
    """The dividend schedule (REF-02). Decided 2026-11-27 (owner, WP-1.1)."""

    default_frequency: int = Field(default=4, ge=1, le=12)
    """Payments a year of a stock or an ETF that `frequency` does not name. The broker states
    the last dividend and no frequency."""
    frequency: dict[str, int] = Field(default_factory=dict)
    """Payments a year by symbol, where it is not the default: 12 for a monthly payer."""

    @field_validator("frequency")
    @classmethod
    def _payments(cls, value: dict[str, int]) -> dict[str, int]:
        for symbol, payments in value.items():
            if not symbol or symbol != symbol.strip():
                raise ValueError("a symbol must not be empty or padded")
            if not 1 <= payments <= 12:
                raise ValueError(f"{symbol}: payments a year must be from 1 to 12")
        return value


class InstrumentsConfig(_Section):
    """The instrument documents (MKT-01). Decided 2026-11-28 (owner, WP-1.3R, part 1)."""

    chain_max_age_s: float = Field(default=3600.0, ge=60, le=86_400)
    """Seconds after which an option chain is read again, on the time of the data. Until
    2026-11-28 a chain stood for the New York day from its first read. An estimate: when the
    broker changes a chain document was not measured."""


class MetricsConfig(_Section):
    """The renewal of the broker's IV figures (WP-1.4, part 1; decided 2026-11-29, owner; the
    slots 2026-12-01, owner). The broker renews them every 30 minutes in the regular session and
    not outside it, each symbol at its own minute: counted in the 173 metrics documents that
    ``tt`` holds, and seen live on 2026-11-30 for two symbols. The figures are asked for at the
    symbol's slots: the stamp of the figures held plus a whole number of periods
    (``s3t.refdata.metrics``)."""

    iv_period_s: float = Field(default=1800.0, ge=60, le=86_400)
    """Seconds between two renewals of the broker's IV figures: from one slot of a symbol to
    its next."""
    iv_slack_s: float = Field(default=120.0, ge=0, le=3600)
    """Seconds past a slot before the figures are asked for: the broker serves a new document
    some time after its stamp (seen: 85 to 91 seconds for one symbol, under 4 minutes for the
    other)."""
    iv_recheck_s: float = Field(default=300.0, ge=30, le=3600)
    """Seconds before figures that were not renewed are asked for again; doubled with every
    read that brings the same, up to the period, and never past the next slot. The doubling
    starts again after a slot's read while the market is open, for a document that is served
    after the slack. Also the wait after a read that failed."""
    look_s: float = Field(default=60.0, ge=5, le=3600)
    """Seconds between two looks of a watchlist that is shown at whether metrics of its rows
    are due again (WP-1.8, part 2; a setting since 2026-12-20, owner). A look asks the broker
    only for the symbols that are due by the rule above, 50 a request, so a shorter time brings
    a renewed figure sooner and costs no request by itself. Measured on the fake at 60 s: a
    list of 100 shown for an hour made 12 requests in all."""


class RankConfig(_Section):
    """The broker's IV rank kept by day (VOL-09; WP-1.8H). Decided 2026-12-25 (owner): the
    backend reads the metrics of the quoted symbols of the own lists once a day by itself and
    keeps each rank under the day of the broker's own stamp (``s3t.analysis.ranks``)."""

    daily_read: bool = True
    """Whether the backend makes the read. Without it nothing is kept."""
    read_at: time = time(16, 45)
    """The New York time of the read, on every calendar day. After the last renewal of a
    session: that is the last slot before the close (15:46 to 15:57), a document is served
    under 4 minutes after its stamp, and the rank's stamp lay up to 35 minutes after the one of
    the IV figures in 1 of 173 documents (note B). A backend that was not running then reads
    at its next start."""
    pause_s: float = Field(default=2.0, ge=0, le=60)
    """Seconds between two requests of the read: one request asks for 50 symbols. At 2 s the
    read takes a quarter of the default REST rate at the most and leaves its burst to a chain
    that a person opens (measured on the fake: the plan, section 8, "From WP-1.8H")."""
    retry_s: float = Field(default=300.0, ge=30, le=3600)
    """Seconds before a part of the read that failed is tried again; doubled with every try
    that fails, up to 1,800 s, until the next day's read."""

    @field_validator("read_at")
    @classmethod
    def _a_time_of_day(cls, value: time) -> time:
        if value.tzinfo is not None:
            raise ValueError("a time of day in New York, without a zone")
        return value


class NumericsConfig(_Section):
    """The process pool for heavy numerics (PRF-05). Decided 2026-11-27 (owner, WP-1.1)."""

    workers: int = Field(default=2, ge=1, le=16)
    """Worker processes. They start with the first surface fit, not with the backend."""


class SurfaceConfig(_Section):
    """The surface fit of the underlyings in view (PRC-06). Decided 2026-11-27 (owner, WP-1.1).

    Which expirations are asked is no setting any more: a view says which rows it shows and which
    expirations are in use (decided 2026-12-02, owner; WP-1.4D). ``max_dte``, which gave every
    expiration within so many days its wings, went with it on 2026-12-03."""

    refresh_s: float = Field(default=30.0, ge=5, le=3600)
    """Seconds from one fit of an underlying to the next, while a view watches it. A fit is
    skipped when no quote of its set has changed."""
    max_age_s: float = Field(default=300.0, ge=5, le=86400)
    """Seconds after which a fit is made again though no quote of its set changed (decided
    2026-12-05, WP-1.5R). A fit is read with its IV kept and the time of now, which is right
    for seconds. On a closed market no quote changes, so without this a smile was read days
    later with a fraction of its time. A market-implied number whose fit is older than this
    and two turns of ``refresh_s`` is marked: the fit could not be made again."""
    core_strikes: int = Field(default=6, ge=3, le=50)
    """Strikes each side of the money, calls and puts, of an expiration in use: for the
    forward."""
    wing_strikes: int = Field(default=30, ge=5, le=200)
    """At most this many out-of-the-money calls of an expiration in use. The puts, which reach
    further, are thinned to the same density: 50 at the defaults."""
    wing_deviations: float = Field(default=3.0, ge=1, le=8)
    """How far the call side reaches, in at-the-money standard deviations to the expiration."""
    put_deviations: float = Field(default=5.0, ge=1, le=8)
    """How far the put side reaches, in the same deviations (decided 2026-12-04, owner). On
    real quotes of SPY the fit saw all but 1.3 % of the probability below with 5, against 3.5 %
    with 3; on AMD nothing changed, since the fit's delta cut ends it before."""
    most_helpers: int = Field(default=6, ge=0, le=20)
    """At most this many neighbouring expirations are asked, with their wings, to give a smile
    in use that has no own fit its shape (decided 2026-12-03, owner). 0: none, and such a smile
    is not shown."""
    max_rmse_share: float = Field(default=0.025, gt=0, le=0.5)
    """A smile whose RMS distance to its fitted quotes is above this share of its
    at-the-money IV is marked as loose. Decided 2026-12-01 (owner, WP-1.4) from the fits of SPY
    and AMD on real quotes, which lie at 0.7 % at the median: until then the bound was 1.0
    volatility point, an estimate, which marked AMD and never SPY."""


class ChainConfig(_Section):
    """The option chain's views (SUB-05, MKT-06). Decided 2026-11-28 (owner, WP-1.2). Its own
    grace period, ``grace_s``, went on 2026-12-03 (WP-1.4D): the feed holds the released pairs
    of every consumer (``[subscriptions] hold_s``)."""

    stale_after_s: float = Field(default=120.0, ge=1, le=86_400)
    """A quote older than this is marked stale (MKT-06). Its age runs from its own time where the
    feed gives one, else from its receipt."""
    around_strikes: int = Field(default=20, ge=1, le=100)
    """Strikes each side of the money of a window that names no range."""
    most_strikes: int = Field(default=120, ge=10, le=500)
    """Strikes of one window at most: a view never subscribes a whole chain (SUB-05)."""
    most_windows: int = Field(default=8, ge=1, le=32)
    """Windows of one view at most."""
    most_listed: int = Field(default=40, ge=0, le=500)
    """Rows of the expiration list that one view may name as in view (decided 2026-12-02: a
    bound on the number of rows; the figure is a proposal of 2026-12-03). Each asks the quotes
    of five strikes, 10 pairs."""
    list_quotes: Literal["view", "open"] = "view"
    """Which rows of the expiration list ask the quotes of their five strikes, for the forward,
    the at-the-money IV and the expected move of the straddle blend (decided 2026-12-02, owner):
    ``view``, the rows that the page has in view; ``open``, only the expirations that have a
    window. A row that asks none shows the expected move from the broker's IV, named so. An
    open expiration always asks them: the own IV of its rows needs the forward."""
    broker_greeks: Literal["failed", "rows", "none"] = "failed"
    """Which rows in view ask the broker's Greeks (decision 10 of 2026-12-02, taken 2026-12-03
    after the comparison of WP-1.4G): ``failed``, a row whose own inversion fails; ``rows``,
    every row in view, as until 2026-12-03; ``none``. A ticket's leg asks its own whatever
    this says, while the replica of the platform is configured."""
    margin_views: float = Field(default=1.0, ge=0, le=4)
    """How much a page asks beyond the rows it has in view, in views on each side, within the
    strikes of a window (asked by the owner 2026-12-04, after the look at the chain): a scroll
    then shows values at once, and a row that just left is not forgotten. 1 suits a broker with
    subscriptions to spare, as Tastytrade is; 0 asks exactly the rows in view, for one that
    allows few. The page reads it with the chain's head."""
    stops_within_days: int = Field(default=7, ge=0, le=366)
    """The last trading instant of an expiration is the broker's, one read of one contract a
    day. It is read for an expiration with a window, and for one whose row of the list is in
    view and that expires within this many days (decided 2026-12-04, owner)."""


class InterestConfig(_Section):
    """The open interest, collected once a day by a sweep of an opened expiration (SUB-06).
    Decided 2026-12-04 (owner): the batch and the wait as proposed."""

    batch: int = Field(default=200, ge=1, le=2000)
    """Pairs that a sweep asks at a time, at most."""
    wait_s: float = Field(default=5.0, gt=0, le=120)
    """A contract that has not answered this long after its batch was sent is let go without a
    value."""
    retry_s: float = Field(default=600.0, ge=1, le=86_400)
    """A contract that gave no answer is asked again when its expiration is opened this much
    later, or more. So is an expiration that no contract answered."""
    change_share: float = Field(default=0.5, gt=0, le=1)
    """The share of ``[subscriptions] change_budget`` that the sweeps take at most in any minute,
    as a reserve for the views and a refill after a return (decided 2026-12-08, owner). Within it
    a sweep goes at the full rate. It holds a batch and its removal at the least, and a chunk
    (:meth:`Config._share_holds_a_batch`; decided 2026-12-14): 0.05 at the defaults."""
    turn: time = time(7, 45)
    """The New York time of a trading day from which the feed's open interest is that day's
    figure (decided 2026-12-08, owner): measured 06:30 on the live feed (2026-12-07 and 08), with
    an hour for a feed that might keep its time in UTC in summer time, and a quarter of an hour.
    A value collected before it is the figure of the trading day before."""


class TicketConfig(_Section):
    """The tickets (PRC-08, PRC-09, PRC-11). Proposed 2026-11-28 (WP-1.3)."""

    most_legs: int = Field(default=16, ge=1, le=64)
    """Legs of one ticket at most, stock legs included."""
    grid_prices: int = Field(default=400, ge=2, le=2000)
    """Prices of one P/L grid at most."""
    grid_dates: int = Field(default=100, ge=1, le=400)
    """Dates of one P/L grid at most."""
    grid_values: int = Field(default=120_000, ge=1_000, le=5_000_000)
    """Values of one P/L grid at most: its legs by its prices by its dates. The grid is computed
    on the event loop, and this bound keeps it below the 50 ms of PRF-05."""
    margin: Literal["tastytrade", "ibkr"] = "tastytrade"
    """The broker whose Reg-T rules the buying-power estimate follows (PRC-11)."""
    dated_s: float = Field(default=15.0, ge=1, le=3600)
    """Seconds for which the expirations around a date stay in use after the last question
    about that date (PRB-15; decided 2026-12-03, owner; WP-1.4D): a question of the probability
    below a price on a date before the expiration puts the two expirations around it in use,
    about 190 pairs. A panel that shows the date asks again within this time."""


class ReplicaConfig(_Section):
    """The platform mode: the replica of Tastytrade's POP, P50 and CVaR (PRC-12). Decided
    2026-11-29 (owner, WP-1.4, part 1). What of its rules may move is a setting, with the value of
    the replica's version 0.1 as the default."""

    rate: float = Field(default=0.0293, ge=-0.05, le=0.5)
    """The drift and discount rate of the replica, a fraction a year. Measured in ``tt`` from
    captures of 11 to 27 November 2026; it probably follows a market rate. It is not the
    application's rate curve."""
    paths: int = Field(default=100_000, ge=100, le=2_000_000)
    """Paths of the simulation behind P50 and CVaR. The platform itself runs about 1,000, so
    its own values scatter (P50 by 1 to 1.5 points, CVaR by 8 to 17 %); 100,000 give the value
    they scatter around."""
    seed: int = Field(default=0, ge=0, le=4_294_967_295)
    """The seed of the simulation, the same for every ticket and revision: the numbers move
    only with the inputs, and two tickets share their random numbers."""
    profit_target: float = Field(default=0.5, gt=0, le=1)
    """A path is closed when its gain reaches this share of the model's price."""
    tail: float = Field(default=0.05, gt=0, le=0.5)
    """CVaR is the mean of this share of the paths, the worst ones."""
    cvar_start: Literal["limit", "mid"] = "limit"
    """The price the CVaR is counted from. Which of the two the platform takes is open in
    ``tt``: not the limit when the market is closed."""
    refresh_s: float = Field(default=30.0, ge=1, le=3600)
    """Seconds between two runs of a ticket's simulation at the least, while a window shows it
    and an input changed. A new revision is simulated at once."""
    clock_step_s: float = Field(default=300.0, ge=10, le=86_400)
    """With no other input changed, the clock alone asks for a new run this often, on a weekday
    before 16:00 New York: only then does the replica's time move."""


class ImpliedConfig(_Section):
    """The market-implied model: a ticket's numbers at its expiration from the distribution
    that the application's own fitted smile implies (PRB-01, PRB-04). Decided 2026-12-01
    (owner, WP-1.4, part 2). It reads nothing of the broker's IV figures."""

    tail: float = Field(default=0.05, gt=0, le=0.5)
    """CVaR is the mean of this share of the outcomes at the expiration, the worst ones."""


class Config(_Section):
    server: ServerConfig
    paths: PathsConfig
    broker: BrokerConfig = Field(default_factory=BrokerConfig)
    stream: StreamConfig = Field(default_factory=StreamConfig)
    subscriptions: SubscriptionsConfig = Field(default_factory=SubscriptionsConfig)
    calendar: CalendarConfig = Field(default_factory=CalendarConfig)
    rates: RatesConfig = Field(default_factory=RatesConfig)
    login: LoginConfig = Field(default_factory=LoginConfig)
    store: StoreConfig = Field(default_factory=StoreConfig)
    process: ProcessConfig = Field(default_factory=ProcessConfig)
    dividends: DividendsConfig = Field(default_factory=DividendsConfig)
    instruments: InstrumentsConfig = Field(default_factory=InstrumentsConfig)
    metrics: MetricsConfig = Field(default_factory=MetricsConfig)
    rank: RankConfig = Field(default_factory=RankConfig)
    numerics: NumericsConfig = Field(default_factory=NumericsConfig)
    surface: SurfaceConfig = Field(default_factory=SurfaceConfig)
    chain: ChainConfig = Field(default_factory=ChainConfig)
    interest: InterestConfig = Field(default_factory=InterestConfig)
    ticket: TicketConfig = Field(default_factory=TicketConfig)
    replica: ReplicaConfig = Field(default_factory=ReplicaConfig)
    implied: ImpliedConfig = Field(default_factory=ImpliedConfig)
    source: Path
    """The file this configuration was read from."""

    @model_validator(mode="after")
    def _share_holds_a_batch(self) -> "Config":
        """The sweeps' share of the change budget holds a batch and its removal in a minute, and
        a chunk at the least (decided 2026-12-14, owner; WP-1.7R, part 1b). A share below a chunk
        loaded until then, and the feed refused it at every sweep, with a trace in the log (the
        review of that day). One that holds a chunk and not a batch would keep a batch waiting
        for more than the share's minute, and the sweep gives a batch up after a minute and a
        half (``s3t.analysis.interest``, ``TURN_S``)."""
        budget = self.subscriptions.change_budget
        need = max(2 * self.interest.batch, CHUNK)
        holds = int(self.interest.change_share * budget)  # as the pacer counts a share
        if holds < need:
            raise ValueError(
                "interest.change_share: the sweeps' share of the change budget must hold a "
                f"batch and its removal, and a chunk at the least: {need:,} changes a minute; "
                f"it holds {holds:,} of {budget:,}"
            )
        return self


def find_config(path: str | Path | None = None, environ: Mapping[str, str] | None = None) -> Path:
    """Return the configuration file to read, by the order in the module docstring."""
    if path is not None:
        return Path(path)
    env = os.environ if environ is None else environ
    if env.get(ENV_VAR):
        return Path(env[ENV_VAR])
    return DEFAULT_PATH


def load_config(path: str | Path | None = None, environ: Mapping[str, str] | None = None) -> Config:
    """Read, resolve and validate the configuration file."""
    source = find_config(path, environ).expanduser().absolute()
    try:
        with source.open("rb") as f:
            raw = tomllib.load(f)
    except FileNotFoundError:
        raise ConfigError(
            f"no configuration file at {source}; copy {EXAMPLE_NAME} there, "
            f"or name the file in {ENV_VAR}"
        ) from None
    except tomllib.TOMLDecodeError as e:
        raise ConfigError(f"{source}: not valid TOML: {e}") from None

    _resolve_paths(raw, source.parent)
    try:
        return Config.model_validate({**raw, "source": source})
    except ValidationError as e:
        raise ConfigError(f"{source}: {_describe(e)}") from None


def _resolve_paths(raw: dict[str, Any], base: Path) -> None:
    paths = raw.get("paths")
    if not isinstance(paths, dict):
        return
    for key, value in paths.items():
        if isinstance(value, str) and key in PathsConfig.model_fields:
            p = Path(value).expanduser()
            paths[key] = p if p.is_absolute() else base / p


def _describe(error: ValidationError) -> str:
    # Field location and reason only. The offending input is left out, because a value from
    # a misplaced line could be a secret.
    parts = []
    for item in error.errors(include_input=False, include_url=False):
        where = ".".join(str(x) for x in item["loc"]) or "file"
        parts.append(f"{where}: {item['msg']}")
    return "; ".join(parts)
