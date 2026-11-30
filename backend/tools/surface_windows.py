"""Start the surface recording at given New York times, one window after the other.

    uv run python tools/surface_windows.py [--windows 09:45,12:00,15:15] [--minutes 30]
                                           [--symbols SPY,AMD] [--port N] [--data-dir DIR]
                                           [--greeks] [--most-pairs 5000] [--max-dte 1100]
                                           [--metrics-minutes 5] [--avoid 10:30,11:00,14:30]
                                           [--prefix surface] [--day YYYY-MM-DD]
                                           [--config PATH] [--dry-run] [--fake]

A wrapper around ``tools/surface_record.py`` for a day on which it is to run several times
(WP-1.4: the owner's run of 2026-11-30, beside the day run of WP-0.9). It waits for the start of
each window on the wall clock and runs the recorder as a process of its own, one at a time. The
recording of a window is named by its day and time in New York: ``surface-20261130-0945``.

**It writes nothing where the backend writes.** Without ``--data-dir`` the recorder gets the
directory ``surface`` inside the configured data directory, with its own state file, its own
copies, its own log and its own ``recordings``. Without ``--port`` it gets the configured port
plus one. So a backend that runs on the same configuration, the day run among them, is not
touched; the credentials are the same ones.

**The windows** are New York times, ``HH:MM``, or ``+N`` minutes from now. A time of day is of
the day in New York on which the last window can still start, and never of a weekend: started on
Sunday evening New York time, which is Monday night east of it, the wrapper waits for Monday's
windows. ``--day`` names the day instead; an exchange holiday is not known here. The plan is
printed first, with each start in New York time and in the time of this machine. A window is
taken to last its minutes and five more, for the filling of the sets before the recorder's time
counts. The plan is refused when a window would meet a time of ``--avoid``: the day run closes
its stream at 10:30 and 14:30 New York and removes a quote at 11:00, and watches each for some
minutes (six are assumed). It is also refused when two windows meet.

A window whose start is more than five minutes past is left out, with a line that says so; one
that has just begun is started at once. A recorder that fails does not end the day: the next
window is tried, and the last line says which ones were not recorded. Ctrl-C and SIGTERM end the
recorder of the moment, which closes its recording, and then the wrapper.

``--dry-run`` prints the plan and the commands and starts nothing. ``--fake`` records the
synthetic market, to try it: ``--fake --windows +0,+4 --minutes 2 --symbols SPY,AAPL``. No price
is printed, and nothing here talks to a broker by itself.
"""

import argparse
import signal
import subprocess
import sys
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from s3t.config import load_config

NY = ZoneInfo("America/New_York")
BACKEND = Path(__file__).resolve().parent.parent
RECORDER = "tools/surface_record.py"
WINDOWS = "09:45,12:00,15:15"
AVOID = "10:30,11:00,14:30"
"""What the day run of WP-0.9 does at fixed New York times (``tools/live_day.py``): its forced
drops and its removal."""
WATCH_MIN = 6.0
"""Minutes the day run watches after such a time, at most: reconnect, refill and first data."""
ALLOWANCE_MIN = 5.0
"""Minutes a window may take beyond its own, for the filling before the recorder's time counts."""
LATE_MIN = 5.0
"""A window that began at most this long ago is still started."""
STEP_S = 30.0
"""The longest single wait: the wall clock is looked at again after it, so that a machine that
slept, or a clock that was set, does not move a window."""


@dataclass(frozen=True)
class Window:
    start: datetime
    """UTC."""
    end: datetime
    """UTC. When it is taken to be over: its minutes and the allowance."""
    name: str
    """The recording."""


@dataclass(frozen=True)
class Options:
    """What every window's recorder is given."""

    symbols: str
    minutes: float
    port: int
    data_dir: Path
    config: str | None
    greeks: bool = False
    fake: bool = False
    most_pairs: int = 5000
    max_dte: int = 1100
    metrics_minutes: float = 5.0
    prefix: str = "surface"


def at_time(text: str, now: datetime, day: date) -> datetime:
    """``HH:MM`` New York on ``day``, or ``+N`` minutes after ``now``. Raises ValueError."""
    try:
        if text.startswith("+"):
            return now + timedelta(minutes=float(text[1:]))
        hour, minute = (int(x) for x in text.split(":"))
        local = datetime(day.year, day.month, day.day, hour, minute, tzinfo=NY)
    except ValueError:
        raise ValueError(f"{text!r} is no time: HH:MM in New York, or +N minutes") from None
    return local.astimezone(UTC)


def trading_day(windows: Sequence[str], now: datetime) -> date:
    """The day in New York that times of day are of: today while the last window can still
    start, else the next day; and never a Saturday or a Sunday. So the wrapper may be started
    the evening before, which is the night of the day itself east of New York. An exchange
    holiday is not known here: name the day with ``--day`` around one."""
    day = now.astimezone(NY).date()
    clock = [w for w in windows if not w.startswith("+")]
    if clock:
        last = max(at_time(w, now, day) for w in clock)
        if now > last + timedelta(minutes=LATE_MIN):
            day += timedelta(days=1)
    while day.weekday() >= 5:
        day += timedelta(days=1)
    return day


def _hhmm(at: datetime) -> str:
    return f"{at.astimezone(NY):%H:%M}"


def plan(
    windows: Sequence[str],
    now: datetime,
    *,
    minutes: float,
    allowance: float = ALLOWANCE_MIN,
    avoid: Sequence[str] = tuple(AVOID.split(",")),
    watch: float = WATCH_MIN,
    prefix: str = "surface",
    day: date | None = None,
) -> list[Window]:
    """The windows of the day, in their order: of ``day``, or of the day that
    :func:`trading_day` finds. Raises ValueError for a time that cannot be read, for a window
    that meets a time to keep away from, and for two that meet."""
    if not windows:
        raise ValueError("no window is given")
    for text in (*windows, *avoid):
        at_time(text, now, now.astimezone(NY).date())  # read each one before a day is chosen
    day = day or trading_day(windows, now)
    length = timedelta(minutes=minutes + allowance)
    kept_away = [(text, at_time(text, now, day)) for text in avoid]
    found: list[Window] = []
    for text in windows:
        start = at_time(text, now, day)
        end = start + length
        if found and start < found[-1].end:
            raise ValueError(
                f"the window at {_hhmm(start)} begins before the one before it is over "
                f"({_hhmm(found[-1].end)} with the filling)"
            )
        for said, at in kept_away:
            if start < at + timedelta(minutes=watch) and at < end:
                raise ValueError(
                    f"the window at {_hhmm(start)} lasts to {_hhmm(end)} with the filling and "
                    f"meets {said} New York, which is watched for {watch:g} minutes"
                )
        found.append(Window(start, end, f"{prefix}-{start.astimezone(NY):%Y%m%d-%H%M}"))
    return found


def command(window: Window, options: Options) -> list[str]:
    """The recorder's command for one window, to be run in the backend's directory."""
    argv = [
        sys.executable,
        RECORDER,
        window.name,
        "--symbols",
        options.symbols,
        "--minutes",
        str(options.minutes),
        "--port",
        str(options.port),
        "--data-dir",
        str(options.data_dir),
        "--max-dte",
        str(options.max_dte),
        "--most-pairs",
        str(options.most_pairs),
        "--metrics-minutes",
        str(options.metrics_minutes),
    ]
    if options.config is not None:
        argv += ["--config", options.config]
    if options.greeks:
        argv.append("--greeks")
    if options.fake:
        argv.append("--fake")
    return argv


def run(
    windows: Sequence[Window],
    options: Options,
    *,
    now: Callable[[], datetime],
    sleep: Callable[[float], None],
    start: Callable[[list[str]], int],
    say: Callable[[str], None] = print,
) -> int:
    """Wait for each window and run its recorder. 0 when every window was recorded."""
    missed: list[str] = []
    for window in windows:
        late = (now() - window.start).total_seconds()
        if late > LATE_MIN * 60:
            say(f"{window.name}: left out, it began {late / 60:.0f} minutes ago")
            missed.append(f"{window.name} (left out)")
            continue
        if late < 0:
            say(f"{window.name}: waiting until {_hhmm(window.start)} New York")
        while (left := (window.start - now()).total_seconds()) > 0:
            sleep(min(left, STEP_S))
        say(f"{window.name}: started at {_hhmm(now())} New York")
        code = start(command(window, options))
        if code != 0:
            say(f"{window.name}: the recorder ended with {code}")
            missed.append(f"{window.name} (failed)")
    if missed:
        say("not recorded: " + ", ".join(missed))
        return 1
    say(f"all {len(windows)} windows recorded")
    return 0


class _Runner:
    """Runs a recorder and passes a SIGTERM on to it, so that it closes its recording."""

    def __init__(self) -> None:
        self.child: subprocess.Popen[bytes] | None = None
        self.stopped = False

    def stop(self, *_: object) -> None:
        self.stopped = True
        if self.child is not None and self.child.poll() is None:
            self.child.send_signal(signal.SIGTERM)

    def start(self, argv: list[str]) -> int:
        if self.stopped:
            return 130
        self.child = subprocess.Popen(argv, cwd=BACKEND)
        try:
            return self.child.wait()
        except KeyboardInterrupt:
            # The terminal sent the interrupt to the recorder too: let it close its recording.
            self.stopped = True
            return self.child.wait()

    def sleep(self, seconds: float) -> None:
        if self.stopped:
            raise KeyboardInterrupt
        time.sleep(seconds)


def _print_plan(windows: Sequence[Window], options: Options) -> None:
    for window in windows:
        local, there = window.start.astimezone(), window.start.astimezone(NY)
        print(
            f"{window.name}: {there:%a %d %b} {_hhmm(window.start)} to about "
            f"{_hhmm(window.end)} New York ({local:%a %H:%M} here), {options.minutes:g} minutes "
            f"of {options.symbols}"
        )
        print("  " + " ".join(command(window, options)[1:]))


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("--config", help="the configuration file (default: the usual search)")
    parser.add_argument("--windows", default=WINDOWS, help="New York times, or +N minutes")
    parser.add_argument(
        "--day", type=date.fromisoformat, help="YYYY-MM-DD in New York (default: see above)"
    )
    parser.add_argument("--minutes", type=float, default=30.0, help="of recording a window")
    parser.add_argument("--symbols", default="SPY,AMD", help="comma-separated underlyings")
    parser.add_argument("--port", type=int, help="default: the configured port plus one")
    parser.add_argument("--data-dir", type=Path, help="default: surface in the data directory")
    parser.add_argument("--greeks", action="store_true", help="the Greeks of the set as well")
    parser.add_argument("--most-pairs", type=int, default=5000)
    parser.add_argument("--max-dte", type=int, default=1100)
    parser.add_argument("--metrics-minutes", type=float, default=5.0)
    parser.add_argument("--avoid", default=AVOID, help="New York times to keep away from, or ''")
    parser.add_argument("--prefix", default="surface", help="of the recordings' names")
    parser.add_argument("--dry-run", action="store_true", help="print the plan, start nothing")
    parser.add_argument("--fake", action="store_true", help="the synthetic market, to try it")
    args = parser.parse_args()
    if args.minutes <= 0:
        parser.error("--minutes is above zero")
    if not args.prefix.replace("-", "").replace("_", "").isalnum():
        parser.error("the prefix may hold letters, digits, - and _")

    usual = load_config(args.config)
    options = Options(
        symbols=args.symbols,
        minutes=args.minutes,
        port=args.port or usual.server.port + 1,
        data_dir=(args.data_dir or usual.paths.data_dir / "surface").resolve(),
        config=args.config,
        greeks=args.greeks,
        fake=args.fake,
        most_pairs=args.most_pairs,
        max_dte=args.max_dte,
        metrics_minutes=args.metrics_minutes,
        prefix=args.prefix,
    )
    # The synthetic market runs beside nothing: there is no time to keep away from.
    avoid = [] if args.fake else [t for t in args.avoid.split(",") if t]
    started = datetime.now(UTC)
    try:
        windows = plan(
            [w for w in args.windows.split(",") if w],
            started,
            minutes=args.minutes,
            avoid=avoid,
            prefix=args.prefix,
            day=args.day,
        )
    except ValueError as e:
        parser.error(str(e))
    print(f"the recordings go to {options.data_dir / 'recordings'}, the port is {options.port}")
    _print_plan(windows, options)
    sys.stdout.flush()
    if args.dry_run:
        return 0

    runner = _Runner()
    signal.signal(signal.SIGTERM, runner.stop)
    try:
        return run(
            windows,
            options,
            now=lambda: datetime.now(UTC),
            sleep=runner.sleep,
            start=runner.start,
            say=lambda line: print(line, flush=True),  # in its place among the recorder's lines
        )
    except KeyboardInterrupt:
        print("stopped")
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
