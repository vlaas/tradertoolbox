"""The composition of the backend: every part, in the order in which they need each other.

:func:`open_backend` builds and starts them, gives them out and closes them in the opposite order,
also when one of them fails on the way up. Nothing here serves a request; ``s3t.api.server`` does,
on a socket that was opened before (so that a second backend stops before it opens a second broker
session and a second writer of the state file).

The broker is chosen in the configuration (GEN-11) and logged.

- **live**: the Tastytrade broker. The exchange calendar tells its stall rule when data is expected
  (BRK-03).
- **fake**: the synthetic market, with the same calendar and limits. Its clock can start at a
  configured instant, because it moves in the regular session only. The rates are the flat one it
  is priced on; nothing is read or downloaded.
- **replay**: a recording. The calendar is built for the date of the recording. The rates come from
  the files and are not downloaded, so that a run can be repeated.

The state file is the same one whichever broker is chosen; the configuration names it.

The process pool and the surface service (WP-1.1) are built here and do nothing by themselves: the
pool starts its processes with the first fit, and the service fits only what a view watches. The
chain service (WP-1.2) and the ticket service (WP-1.3) are as idle without a view. The tickets
that are stored carry the mark of the broker that is chosen here.

One part asks the broker by itself (WP-1.8H, decided 2026-12-25): the record of the broker's IV
rank reads the metrics of the quoted symbols of the own lists once a day, 50 a request
(``s3t.analysis.ranks``). Without a list it asks nothing, and on a replay it does not run.

A time that belongs to a login or a file is the wall clock's. Everything about the market is the
broker's ``data_time``.
"""

import asyncio
import logging
import time
from collections.abc import AsyncGenerator, Callable
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from argon2 import PasswordHasher

from s3t.analysis.chain import ChainService
from s3t.analysis.interest import OpenInterest
from s3t.analysis.ranks import RankRecord
from s3t.analysis.surface import SurfaceService
from s3t.analysis.symbols import Symbols
from s3t.analysis.tickets import TicketService
from s3t.analysis.watchlists import Watchlists
from s3t.broker.fake.broker import FakeBroker
from s3t.broker.interface import Broker
from s3t.broker.limits import Clock, Sleep
from s3t.broker.replay import ReplayBroker
from s3t.broker.tastytrade.broker import from_config
from s3t.broker.tastytrade.metrics import RECORDING_DECODERS
from s3t.config import Config
from s3t.market.registry import Instruments
from s3t.market.state import MarketState
from s3t.refdata.calendar import ExchangeCalendar, load_calendar
from s3t.refdata.dividends import Dividends
from s3t.refdata.metrics import Metrics
from s3t.refdata.rates import Rates
from s3t.store.daily import DailyCopies
from s3t.store.state import StateStore
from s3t.subs.local import LocalFeed
from s3t.system.features import Features
from s3t.system.login import Login
from s3t.system.pool import NumericsPool, Pool
from s3t.system.process import ProcessWatch

NY = ZoneInfo("America/New_York")

LOG = logging.getLogger(__name__)


def _utc_now() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True)
class Time:
    """The clocks of the process. A test gives its own."""

    now: Callable[[], datetime] = _utc_now
    clock: Clock = time.monotonic
    sleep: Sleep = asyncio.sleep

    def starting_at(self, start: datetime) -> Callable[[], datetime]:
        """A wall clock that starts at this instant now."""
        offset = start - self.now()
        return lambda: self.now() + offset


@dataclass(frozen=True)
class Backend:
    """The parts of the running backend."""

    config: Config
    time: Time
    started_at: datetime
    broker: Broker
    calendar: ExchangeCalendar
    store: StateStore
    login: Login
    copies: DailyCopies
    rates: Rates
    feed: LocalFeed
    market: MarketState
    instruments: Instruments
    features: Features
    process: ProcessWatch
    metrics: Metrics
    dividends: Dividends
    pool: NumericsPool
    surface: SurfaceService
    interest: OpenInterest
    chain: ChainService
    tickets: TicketService
    symbols: Symbols
    watchlists: Watchlists
    ranks: RankRecord


async def _calendar(config: Config, at: datetime) -> ExchangeCalendar:
    # In a thread: the first build takes a second or so (the plan, section 8).
    day = at.astimezone(NY).date()
    return await asyncio.to_thread(load_calendar, day, config.calendar.closures)


async def make_broker(config: Config, clocks: Time) -> tuple[Broker, ExchangeCalendar]:
    """The configured broker and the calendar that goes with the time of its data."""
    chosen = config.broker
    if chosen.source == "replay":
        assert chosen.recording is not None  # the configuration requires it
        # A recording of an old format holds the documents of the broker that made it. Every
        # recording so far is Tastytrade's, of the live broker or of the fake.
        replay = ReplayBroker(
            config.paths.recordings_dir / chosen.recording,
            sleep=clocks.sleep,
            old=RECORDING_DECODERS,
        )
        return replay, await _calendar(config, replay.data_time())
    if chosen.source == "fake":
        start = chosen.fake_start
        now = clocks.now if start is None else clocks.starting_at(start)
        calendar = await _calendar(config, now())
        fake = FakeBroker(
            calendar=calendar,
            clock=clocks.clock,
            sleep=clocks.sleep,
            now=now,
            stream=config.stream,
            subscriptions=config.subscriptions,
            rate=chosen.rest_rate,
            burst=chosen.rest_burst,
        )
        return fake, calendar
    calendar = await _calendar(config, clocks.now())
    return from_config(config, data_expected=calendar.market_open), calendar


def make_rates(config: Config, broker: Broker, clocks: Time) -> Rates:
    """The rates, which only the live broker downloads."""
    live = broker.source().kind == "live"
    settings = config.rates if live else config.rates.model_copy(update={"download": False})
    return Rates(config.paths.rates_dir, settings, now=clocks.now, sleep=clocks.sleep)


@asynccontextmanager
async def open_backend(
    config: Config,
    *,
    clocks: Time | None = None,
    broker: Broker | None = None,
    hasher: PasswordHasher | None = None,
    fits: Pool | None = None,
) -> AsyncGenerator[Backend]:
    """The running backend. ``broker`` stands in for the configured one in a test, and ``fits``
    runs the surface fits and the replica's simulations in place of the process pool."""
    clocks = clocks or Time()
    async with AsyncExitStack() as closing:
        if broker is None:
            broker, calendar = await make_broker(config, clocks)
        else:
            calendar = await _calendar(config, broker.data_time())
        closing.push_async_callback(broker.aclose)
        source = broker.source()
        LOG.info("the broker is %s%s", source.kind, f": {source.mark}" if source.mark else "")

        store = await StateStore.open(config.paths.state_file, backup_dir=config.paths.backups)
        closing.push_async_callback(store.aclose)
        lifetime = timedelta(hours=config.login.session_hours)
        login = Login(store, lifetime=lifetime, hasher=hasher, now=clocks.now, clock=clocks.clock)
        if not await login.has_password():
            LOG.warning("no password is set, so nobody can log in: use tools/set_password.py")
        copies = DailyCopies(
            config.paths.state_file,
            config.paths.backups,
            on=config.store.daily_copy,
            now=clocks.now,
            sleep=clocks.sleep,
        )
        closing.push_async_callback(copies.aclose)

        rates = make_rates(config, broker, clocks)
        closing.push_async_callback(rates.aclose)
        if source.kind != "fake":
            await rates.load()

        feed = LocalFeed(broker, config.subscriptions, clock=clocks.clock, sleep=clocks.sleep)
        closing.push_async_callback(feed.aclose)
        # Before the feed starts, so that it sees every item, and closed before it.
        market = MarketState(
            feed,
            now=broker.data_time,
            period=config.stream.aggregation_period,
            sleep=clocks.sleep,
        )
        closing.push_async_callback(market.aclose)
        if isinstance(broker, FakeBroker):
            ticker = asyncio.create_task(broker.dxlink.run(clocks.sleep), name="fake-ticker")
            closing.push_async_callback(_cancel, ticker)

        process = ProcessWatch(config.process.memory_bound_mb, now=clocks.now, sleep=clocks.sleep)
        closing.push_async_callback(process.aclose)

        # Neither starts anything here: no process, no subscription and no task (WP-1.1).
        instruments = Instruments(broker, chain_max_age=config.instruments.chain_max_age_s)
        metrics = Metrics(
            broker,
            iv_period=config.metrics.iv_period_s,
            iv_slack=config.metrics.iv_slack_s,
            iv_recheck=config.metrics.iv_recheck_s,
            market_open=calendar.market_open,
        )
        dividends = Dividends(
            metrics, config.dividends.frequency, config.dividends.default_frequency
        )
        pool = NumericsPool(config.numerics.workers, now=clocks.now)
        closing.push_async_callback(pool.aclose)
        surface = SurfaceService(
            config.surface,
            pool=fits or pool,
            feed=feed,
            market=market,
            instruments=instruments,
            dividends=dividends,
            calendar=calendar,
            curve=rates.curve,
            sleep=clocks.sleep,
            clock=clocks.clock,
            # As long as the feed holds the pairs that the surface lets go (WP-1.4D).
            keep_s=config.subscriptions.hold_s if config.subscriptions.most_released else 0.0,
            workers=config.numerics.workers,
        )
        closing.push_async_callback(surface.aclose)
        # Nothing runs in it without a sweep. It reads what the state file keeps (SUB-06).
        interest = OpenInterest(
            config.interest,
            feed=feed,
            calendar=calendar,
            now=market.now,
            sleep=clocks.sleep,
            source=source.kind,
            store=store,
        )
        await interest.load()
        closing.push_async_callback(interest.aclose)
        # The symbols seen and the lists (WP-1.8): a state of the application, no subscription
        # and no task but a write of a symbol that the chain has read.
        symbols = Symbols(
            source=source.kind, store=store, broker=broker, instruments=instruments, now=clocks.now
        )
        closing.push_async_callback(symbols.aclose)
        watchlists = Watchlists(source=source.kind, store=store, broker=broker, now=clocks.now)
        # The broker's IV rank by day (WP-1.8H): the one part that reads the broker by itself,
        # once a day, for the quoted symbols of the lists. Not on a replay.
        ranks = RankRecord(
            config.rank,
            source=source.kind,
            store=store,
            metrics=metrics,
            now=broker.data_time,
            sleep=clocks.sleep,
            calendar=calendar,
        )
        closing.push_async_callback(ranks.aclose)
        # Closed before the surface, whose watches it holds (WP-1.2).
        chain = ChainService(
            config.chain,
            feed=feed,
            market=market,
            instruments=instruments,
            metrics=metrics,
            dividends=dividends,
            surface=surface,
            interest=interest,
            calendar=calendar,
            curve=rates.curve,
            sleep=clocks.sleep,
            seen=symbols.saw,
        )
        closing.push_async_callback(chain.aclose)
        # Closed before the chain, whose views it holds (WP-1.3).
        tickets = TicketService(
            config.ticket,
            source=source.kind,
            store=store,
            chain=chain,
            market=market,
            instruments=instruments,
            now=clocks.now,
            sleep=clocks.sleep,
            pool=fits or pool,
            replica=config.replica,
            implied=config.implied,
            calendar=calendar,
            known=symbols.check,
        )
        closing.push_async_callback(tickets.aclose)
        await tickets.read_selection()  # with its map, before a window asks (WP-1.8R)

        process.start()
        copies.start()
        rates.start()
        feed.start()
        market.start()
        ranks.start()
        yield Backend(
            config=config,
            time=clocks,
            started_at=clocks.now(),
            broker=broker,
            calendar=calendar,
            store=store,
            login=login,
            copies=copies,
            rates=rates,
            feed=feed,
            market=market,
            instruments=instruments,
            features=Features(broker, config.paths.t3_root),
            process=process,
            metrics=metrics,
            dividends=dividends,
            pool=pool,
            surface=surface,
            interest=interest,
            chain=chain,
            tickets=tickets,
            symbols=symbols,
            watchlists=watchlists,
            ranks=ranks,
        )


async def _cancel(task: asyncio.Task[None]) -> None:
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
