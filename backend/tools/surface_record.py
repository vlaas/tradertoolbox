"""Record the surface set of some underlyings, as a process of its own beside a running backend.

    uv run python tools/surface_record.py NAME --symbols SPY,AMD --minutes 30 --port N
                                          --data-dir DIR [--config PATH] [--max-dte 1100]
                                          [--greeks] [--metrics-minutes 5] [--most-pairs 5000]
                                          [--fake]

What it is for (WP-1.4): the fit of the surface was never run on real quotes of a whole chain.
The application asks the wings of the expirations in use only (WP-1.4D; until 2026-12-04 those
up to ``[surface] max_dte`` days). This tool runs the same backend and asks for more than any
page does: the smile of every expiration up to ``--max-dte`` days ahead, 1,100 unless given, so
that every expiration gets its wings, and the row of every later one, five strikes around the
money (until 2026-12-04 a core of 12). It records what the broker sends: the quotes of the set,
every document read, and the market metrics again and again with the broker's IV figures. A
replay of the recording then fits the surfaces as often as wanted. The expirations are those
listed when the tool starts.

It is a process of its own, so that the running backend is not touched:

- its own port (``--port``), where it serves the app like ``python -m s3t``. Its state file is
  new and has no password, so nobody can log in until ``tools/set_password.py`` set one there;
  the lines it prints once a minute say what it holds without a login;
- its own data directory (``--data-dir``): the recording goes to ``DIR/recordings/NAME``, the
  state file, its copies and the log beside it. Nothing of the configured data directory is read
  or written. The rates are not downloaded: its own fits only choose the wings;
- the same credentials. On the live broker it is one more streaming session of them (the broker
  publishes 5 for a set of credentials) and its subscriptions come on top of the others'.

The time given counts from the moment every set has its wings; how long the filling took is
printed. It ends after that time, on Ctrl-C or on SIGTERM, and closes the recording in each case.
On the live broker it gives up when the sets ask for more pairs than ``--most-pairs``: the
watches are released at once. ``--greeks`` adds the Greeks of the same contracts (the broker's IV
of each contract), which doubles the pairs.

``tools/surface_windows.py`` starts this tool at given New York times, several windows in a
day, into a data directory of its own.

``--fake`` records the synthetic market instead, to try the tool: it starts on a weekday at 10:00
New York, knows SPY, SPX, AAPL and T, and has no bound on the pairs. No price is printed.
"""

import argparse
import asyncio
import contextlib
import logging
import sys
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from s3t.__main__ import install_logging
from s3t.analysis.surface import CONSUMER as SURFACE_CONSUMER
from s3t.analysis.surface import Watch
from s3t.api.app import create_app
from s3t.api.server import listen, serve
from s3t.broker.fake.broker import FakeBroker
from s3t.broker.interface import BrokerError, EventType, Sub
from s3t.broker.recording import RecordingBroker
from s3t.config import Config, load_config
from s3t.secrets import install_redaction, redact
from s3t.subs.feed import Demand, Priority
from s3t.system.backend import Backend, Time, make_broker, open_backend
from s3t.system.pool import Pool

FAKE_START = datetime.fromisoformat("2026-11-20T15:00:00+00:00")
"""A Friday at 10:00 in New York, so that the synthetic market moves."""
FILL_LIMIT_S = 900.0
"""How long the sets may take to fill before the tool gives up."""
STEP_S = 1.0
"""How often the tool looks: at the demand against its bound, and whether it is asked to stop."""
REPORT_S = 60.0
GREEKS_CONSUMER = "surface-record"
MOST_DTE = 1100
_NY = ZoneInfo("America/New_York")


@dataclass(frozen=True)
class Plan:
    name: str
    symbols: tuple[str, ...]
    seconds: float
    """Of recording, counted from the moment every set has filled."""
    metrics_s: float = 300.0
    """The market metrics of the symbols are read this often."""
    greeks: bool = False
    most_pairs: int | None = None
    """The tool gives up when its demand is above it; None: no bound (the synthetic market)."""
    fill_limit_s: float = FILL_LIMIT_S
    max_dte: int = MOST_DTE
    """The expirations up to this many days ahead are asked with their wings, the later ones
    as rows."""


@dataclass
class Summary:
    ended: str = "time"
    """``time``, ``stopped`` (asked to), ``refused`` (above the bound) or ``problem``."""
    problem: str = ""
    fill_s: float | None = None
    """Seconds from the watches to the moment every set had its wings."""
    recorded_s: float = 0.0
    pairs: dict[str, int] = field(default_factory=dict[str, int])
    """Quote pairs the surface asked for, by underlying, at the end."""
    expirations: dict[str, int] = field(default_factory=dict[str, int])
    greeks: int = 0
    metrics_reads: int = 0
    lost: int = 0
    """Items the writer of the recording lost."""


async def ask_by_dte(backend: Backend, watch: Watch, symbol: str, max_dte: int) -> tuple[int, int]:
    """Say what a tool's watch needs (WP-1.4D): the smile of every expiration that the broker
    lists up to ``max_dte`` days ahead, with its wings, and the row of every later one. The
    application asks by what a page shows and a ticket uses; a tool has neither. Returns the
    two counts. The list is that of the moment: an expiration listed later is not asked.
    Raises :class:`BrokerError`."""
    chain = await backend.instruments.chain(symbol)
    today = backend.market.now().astimezone(_NY).date()
    smiles: list[str] = []
    rows: list[str] = []
    for e in chain.expirations:
        near = (e.expiration_date - today).days <= max_dte
        (smiles if near else rows).append(f"{e.root}:{e.expiration_date.isoformat()}")
    watch.ask(smiles=smiles, rows=rows)
    return len(smiles), len(rows)


def recording_config(config: Config, *, directory: Path, port: int, fake: bool) -> Config:
    """The configuration of the tool's own backend: another port, and everything it writes
    under ``directory``."""
    directory = directory.resolve()
    paths = config.paths.model_copy(
        update={
            "data_dir": directory,
            "state_file": directory / "state.sqlite",
            "backup_dir": directory / "backups",
        }
    )
    update: dict[str, object] = {
        "server": config.server.model_copy(update={"port": port}),
        "paths": paths,
        "store": config.store.model_copy(update={"daily_copy": False}),
        "rates": config.rates.model_copy(update={"download": False}),
    }
    if fake:
        update["broker"] = config.broker.model_copy(
            update={"source": "fake", "fake_start": FAKE_START}
        )
    return config.model_copy(update=update)


@asynccontextmanager
async def session(
    config: Config, name: str, *, clocks: Time | None = None, fits: Pool | None = None
) -> AsyncIterator[Backend]:
    """The backend around a broker that is recorded into ``<data_dir>/recordings/NAME``. Closing
    it closes the recording. Raises FileExistsError when the recording exists."""
    clocks = clocks or Time()
    inner, _ = await make_broker(config, clocks)
    try:
        broker = RecordingBroker(inner, config.paths.recordings_dir / name)
    except BaseException:
        await inner.aclose()
        raise
    async with open_backend(config, clocks=clocks, broker=broker, fits=fits) as backend:
        ticker: asyncio.Task[None] | None = None
        if isinstance(inner, FakeBroker):  # the composition starts it for its own fake only
            ticker = asyncio.create_task(inner.dxlink.run(clocks.sleep), name="fake-ticker")
        try:
            yield backend
        finally:
            if ticker is not None:
                ticker.cancel()
                await asyncio.gather(ticker, return_exceptions=True)


def _surface_subs(backend: Backend) -> tuple[Sub, ...]:
    """What the surface service asks of the feed now. The tool looks inside, as its neighbours
    do (``tools/surface_timings.py``): the service does not publish its set."""
    consumer = backend.feed._consumers.get(SURFACE_CONSUMER)  # pyright: ignore[reportPrivateUsage]
    return () if consumer is None else consumer.subs


def _greeks_of(subs: tuple[Sub, ...], underlyings: set[str]) -> list[Sub]:
    """The Greeks of the option contracts whose quote the surface asks for, in its order."""
    return [
        Sub(s.symbol, EventType.GREEKS)
        for s in subs
        if s.event == EventType.QUOTE and s.symbol not in underlyings
    ]


class _Recorder:
    def __init__(
        self, backend: Backend, plan: Plan, stop: asyncio.Event, say: Callable[[str], None]
    ) -> None:
        self.backend, self.plan, self.stop, self.say = backend, plan, stop, say
        self.clock, self.sleep = backend.time.clock, backend.time.sleep
        self.summary = Summary()
        self.watches: dict[str, Watch] = {}
        self.greeks: Demand | None = None
        self.stated: tuple[Sub, ...] = ()
        """The Greeks the tool asked for last."""
        self.underlyings: set[str] = set()
        """The stream symbols that are no option: the tool asks for no Greeks of them."""
        self.read_at: float | None = None
        """When the metrics were last read, on the clock of the process."""

    def _statuses(self) -> None:
        for status in self.backend.surface.status().watched:
            self.summary.pairs[status.underlying] = status.pairs
            self.summary.expirations[status.underlying] = status.expirations

    def _demand(self) -> int:
        consumers = self.backend.feed.status().consumers
        return sum(c.wanted for c in consumers)

    def _over(self) -> bool:
        bound = self.plan.most_pairs
        return bound is not None and self._demand() > bound

    def _problem(self) -> str | None:
        for status in self.backend.surface.status().watched:
            watch = self.watches[status.underlying]
            if watch.latest is None and status.problem is not None:
                return f"{status.underlying}: {status.problem}"
        return None

    def _filled(self) -> bool:
        """Every set has its values and every smile its wings. Between the first fit and the
        choice of the wings a set does not fill for a moment, so the smiles are counted."""
        watched = self.backend.surface.status().watched
        return len(watched) == len(self.watches) and all(
            self.watches[s.underlying].latest is not None
            and not s.filling
            and s.whole >= s.smiles + s.helpers
            for s in watched
        )

    def _state_greeks(self) -> None:
        if not self.plan.greeks:
            return
        if self.greeks is None:
            # In the class of the surface and registered after it: its quotes are served first.
            self.greeks = self.backend.feed.consumer(GREEKS_CONSUMER, Priority.VIEWS)
        wanted = tuple(_greeks_of(_surface_subs(self.backend), self.underlyings))
        if wanted != self.stated:
            self.stated = wanted
            self.greeks.set(wanted)
        self.summary.greeks = len(wanted)

    def _line(self, passed: float) -> str:
        feed = self.backend.feed.status()
        parts = [f"{passed / 60:6.1f} min", f"stream {feed.stream.phase}"]
        parts.append(f"pairs granted {feed.granted} of {self._demand()} asked")
        for status in self.backend.surface.status().watched:
            slices = " ".join(f"{k} {v}" for k, v in sorted(status.slices.items()))
            parts.append(
                f"{status.underlying}: {status.expirations} expirations, {status.pairs} pairs, "
                f"{status.fits} fits, slices {slices or 'none yet'}, loose {status.loose}"
                + (", filling" if status.filling else "")
            )
        parts.append(f"metrics read {self.summary.metrics_reads} times")
        parts.append(f"lost {self._lost()}")
        return " | ".join(parts)

    def _lost(self) -> int:
        broker = self.backend.broker
        return broker.lost if isinstance(broker, RecordingBroker) else 0

    async def _metrics(self) -> None:
        """One read of all symbols through the recording, past the backend's own store of the
        day: every read is a line of the recording with its time. From the start of the tool
        every ``metrics_s``, also while the sets fill."""
        now = self.clock()
        if self.read_at is not None and now - self.read_at < self.plan.metrics_s:
            return
        self.read_at = now
        try:
            await self.backend.broker.market_metrics(list(self.plan.symbols))
            self.summary.metrics_reads += 1
        except BrokerError as e:
            self.say(f"the metrics were not read: {redact(str(e))}")

    async def _underlyings(self) -> None:
        for symbol in self.plan.symbols:
            with contextlib.suppress(BrokerError):
                security = await self.backend.instruments.security(symbol)
                self.underlyings.add(security.stream_symbol)

    async def run(self) -> Summary:
        summary = self.summary
        try:
            await self._run()
        finally:
            self._statuses()
            for watch in self.watches.values():
                watch.release()
            if self.greeks is not None:
                self.greeks.close()
            summary.lost = self._lost()
        return summary

    async def _run(self) -> None:
        summary, plan = self.summary, self.plan
        started = self.clock()
        for symbol in plan.symbols:
            watch = self.watches[symbol] = self.backend.surface.watch(symbol)
            try:
                await ask_by_dte(self.backend, watch, symbol, plan.max_dte)
            except BrokerError as e:
                summary.ended, summary.problem = "problem", f"{symbol}: {e}"
                return

        # The filling: the core of every smile and the rows, a first fit, then the wings.
        while not self._filled():
            if self.stop.is_set():
                summary.ended = "stopped"
                return
            problem = self._problem()
            if problem is not None:
                summary.ended, summary.problem = "problem", problem
                return
            if self._over():
                summary.ended = "refused"
                return
            if self.clock() - started > plan.fill_limit_s:
                summary.ended = "problem"
                summary.problem = f"the sets did not fill within {plan.fill_limit_s:.0f} s"
                return
            await self._metrics()
            await self.sleep(STEP_S)
        summary.fill_s = self.clock() - started
        await self._underlyings()
        self._state_greeks()
        if self._over():
            summary.ended = "refused"
            return
        self.say(f"every set has its wings after {summary.fill_s:.0f} s; recording")
        self.say(self._line(0.0))

        filled = said = self.clock()
        while True:
            now = self.clock()
            summary.recorded_s = now - filled
            if summary.recorded_s >= plan.seconds:
                return
            if self.stop.is_set():
                summary.ended = "stopped"
                return
            if self._over():
                summary.ended = "refused"
                return
            await self._metrics()
            if now - said >= REPORT_S:
                said = now
                self.say(self._line(summary.recorded_s))
            self._state_greeks()  # the set moves with the market
            await self.sleep(min(STEP_S, plan.seconds - summary.recorded_s))


async def record(
    backend: Backend, plan: Plan, *, stop: asyncio.Event, say: Callable[[str], None] = print
) -> Summary:
    """Watch the surfaces of the plan's symbols until its time is over or ``stop`` is set."""
    return await _Recorder(backend, plan, stop, say).run()


def _say(summary: Summary, plan: Plan) -> None:
    for symbol in plan.symbols:
        print(
            f"{symbol}: {summary.expirations.get(symbol, 0)} expirations, "
            f"{summary.pairs.get(symbol, 0)} quote pairs"
        )
    if plan.greeks:
        print(f"Greeks of {summary.greeks} contracts")
    fill = "not filled" if summary.fill_s is None else f"filled after {summary.fill_s:.0f} s"
    print(
        f"recording {plan.name}: {fill}, {summary.recorded_s / 60:.1f} minutes recorded, "
        f"the metrics read {summary.metrics_reads} times, {summary.lost} items lost"
    )
    if summary.ended == "refused":
        print(
            f"FAILED: the sets ask for more than {plan.most_pairs} pairs; raise --most-pairs if "
            "the account can take them"
        )
    elif summary.ended == "problem":
        print(f"FAILED: {redact(summary.problem)}")
    elif summary.ended == "stopped":
        print("stopped before its time; the recording is closed")


async def run(config: Config, plan: Plan) -> Summary:
    sock = listen(config.server)
    with contextlib.closing(sock):
        async with session(config, plan.name) as backend:
            stop = asyncio.Event()
            recording = asyncio.create_task(record(backend, plan, stop=stop), name="record")
            recording.add_done_callback(lambda _: stop.set())
            # Serving ends on a signal, or when the recording is done.
            await serve(create_app(backend), sock, stop=stop)
            stop.set()
            return await recording


def main() -> int:
    parser = argparse.ArgumentParser(description="Record the surface set of some underlyings.")
    parser.add_argument("name", help="the recording, under DIR/recordings")
    parser.add_argument("--config", help="the configuration file (default: the usual search)")
    parser.add_argument("--symbols", default="SPY", help="comma-separated underlyings")
    parser.add_argument("--minutes", type=float, default=30.0, help="after the sets have filled")
    parser.add_argument("--port", type=int, required=True, help="another than the backend's")
    parser.add_argument("--data-dir", type=Path, required=True, help="a directory of its own")
    parser.add_argument("--max-dte", type=int, default=1100, help="wings up to this many days")
    parser.add_argument("--greeks", action="store_true", help="the Greeks of the set as well")
    parser.add_argument("--metrics-minutes", type=float, default=5.0)
    parser.add_argument("--most-pairs", type=int, default=5000, help="the bound on the live broker")
    parser.add_argument("--fake", action="store_true", help="the synthetic market, to try it")
    args = parser.parse_args()
    if not args.name.replace("-", "").replace("_", "").isalnum():
        parser.error("the name may hold letters, digits, - and _")
    symbols = tuple(s for s in args.symbols.split(",") if s)
    if not symbols or args.minutes <= 0 or args.metrics_minutes <= 0:
        parser.error("it needs a symbol and times above zero")

    if not 0 <= args.max_dte <= MOST_DTE:
        parser.error(f"--max-dte: 0 to {MOST_DTE} days")

    usual = load_config(args.config)
    if args.data_dir.resolve() == usual.paths.data_dir.resolve():
        parser.error("--data-dir is the backend's own data directory: give another")
    if args.port == usual.server.port and not args.fake:
        parser.error("--port is the backend's own port: give another")
    config = recording_config(usual, directory=args.data_dir, port=args.port, fake=args.fake)
    config.paths.data_dir.mkdir(parents=True, exist_ok=True)

    install_logging()
    handler = logging.FileHandler(config.paths.data_dir / f"{args.name}.log", encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    install_redaction(handler)
    logging.getLogger().addHandler(handler)

    plan = Plan(
        name=args.name,
        symbols=symbols,
        seconds=args.minutes * 60,
        metrics_s=args.metrics_minutes * 60,
        greeks=args.greeks,
        most_pairs=None if args.fake else args.most_pairs,
        max_dte=args.max_dte,
    )
    print(
        f"recording {', '.join(symbols)} into {config.paths.recordings_dir / args.name} "
        f"({config.broker.source} broker, port {config.server.port}, wings up to "
        f"{plan.max_dte} days)",
        file=sys.stderr,
    )
    try:
        summary = asyncio.run(run(config, plan))
    except FileExistsError as e:
        print(f"FAILED: {e}")
        return 1
    except OSError as e:
        print(f"FAILED: {redact(str(e))}")
        return 1
    _say(summary, plan)
    return 0 if summary.ended in ("time", "stopped") else 1


if __name__ == "__main__":
    raise SystemExit(main())
