"""The wrapper that starts the surface recording at given New York times (WP-1.4): its plan of
the windows, the command of each, and its waiting, on a clock of the test's own. No process is
started here."""

from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from surface_windows import Options, Window, command, plan, run

NY = ZoneInfo("America/New_York")
MONDAY = datetime(2026, 11, 30, 13, 50, tzinfo=UTC)  # 08:50 New York, before the open
OPTIONS = Options(
    symbols="SPY,AMD",
    minutes=30.0,
    port=8741,
    data_dir=Path("/somewhere/surface"),
    config="../config/s3t.toml",
)


def ny(hour: int, minute: int) -> datetime:
    return datetime(2026, 11, 30, hour + 5, minute, tzinfo=UTC)  # winter: five hours behind UTC


def test_the_usual_windows_keep_away_from_the_day_runs_drops() -> None:
    windows = plan(["09:45", "12:00", "15:15"], MONDAY, minutes=30.0)
    assert [w.start for w in windows] == [ny(9, 45), ny(12, 0), ny(15, 15)]
    assert [w.name for w in windows] == [
        "surface-20261130-0945",
        "surface-20261130-1200",
        "surface-20261130-1515",
    ]
    # Each may run its minutes and five more for the filling of the sets.
    assert all(w.end - w.start == timedelta(minutes=35) for w in windows)


@pytest.mark.parametrize(
    ("windows", "words"),
    [
        (["10:00"], "10:30"),  # it would still record at the forced drop
        (["10:33"], "10:30"),  # the drop is watched for some minutes
        (["10:40"], "11:00"),  # the removal
        (["14:00"], "14:30"),
        (["09:45", "10:05"], "before the one before it is over"),
        (["12:00", "09:45"], "before the one before it is over"),
        (["9.45"], "HH:MM"),
        ([], "no window"),
    ],
)
def test_a_window_that_meets_a_drop_or_another_window_is_refused(
    windows: list[str], words: str
) -> None:
    with pytest.raises(ValueError, match=words):
        plan(windows, MONDAY, minutes=30.0)


@pytest.mark.parametrize(
    ("now", "day"),
    [
        # Sunday 19:23 New York, which is Monday night where the owner sits: Monday's windows.
        (datetime(2026, 11, 30, 0, 23, tzinfo=UTC), "20261130"),
        (ny(8, 50), "20261130"),  # Monday before the open
        (ny(15, 18), "20261130"),  # the last window began three minutes ago: still today
        (ny(15, 30), "20261201"),  # the last window is past: Tuesday's
        (datetime(2026, 12, 4, 22, 0, tzinfo=UTC), "20261207"),  # Friday 17:00: Monday's
        (datetime(2026, 12, 5, 15, 0, tzinfo=UTC), "20261207"),  # Saturday 10:00: Monday's
    ],
)
def test_the_windows_are_of_the_next_weekday_that_still_has_one(now: datetime, day: str) -> None:
    """A time of day means the day in New York on which the last window can still start, and
    never a weekend: the wrapper is started the evening before as well as on the day."""
    windows = plan(["09:45", "12:00", "15:15"], now, minutes=30.0)
    assert [w.name for w in windows] == [f"surface-{day}-{t}" for t in ("0945", "1200", "1515")]
    assert windows[-1].start > now - timedelta(minutes=5)
    assert windows[0].start.astimezone(NY).strftime("%H:%M") == "09:45"


def test_the_day_can_be_named() -> None:
    windows = plan(["09:45"], MONDAY, minutes=30.0, day=date(2026, 12, 2))
    assert windows[0].name == "surface-20261202-0945"
    assert windows[0].start == datetime(2026, 12, 2, 14, 45, tzinfo=UTC)
    # The times to keep away from are of that day too.
    with pytest.raises(ValueError, match="10:30"):
        plan(["10:00"], MONDAY, minutes=30.0, day=date(2026, 12, 2))


def test_the_times_to_keep_away_from_are_an_argument() -> None:
    assert len(plan(["10:00"], MONDAY, minutes=30.0, avoid=[])) == 1
    with pytest.raises(ValueError, match="12:10"):
        plan(["12:00"], MONDAY, minutes=30.0, avoid=["12:10"])
    # Minutes from now, to try it: nothing is kept away from.
    soon = plan(["+0", "+4"], MONDAY, minutes=2.0, allowance=1.0, avoid=[])
    assert [w.start for w in soon] == [MONDAY, MONDAY + timedelta(minutes=4)]
    assert soon[0].name == "surface-20261130-0850"


def test_the_command_of_a_window() -> None:
    window = plan(["09:45"], MONDAY, minutes=30.0)[0]
    found = command(window, OPTIONS)
    assert found[1:3] == ["tools/surface_record.py", "surface-20261130-0945"]
    flags = dict(zip(found[3::2], found[4::2], strict=True))
    assert flags == {
        "--symbols": "SPY,AMD",
        "--minutes": "30.0",
        "--port": "8741",
        "--data-dir": "/somewhere/surface",
        "--max-dte": "1100",
        "--most-pairs": "5000",
        "--metrics-minutes": "5.0",
        "--config": "../config/s3t.toml",
    }
    more = Options("SPY", 2.0, 8741, Path("d"), None, greeks=True, fake=True, prefix="trial")
    found = command(plan(["+0"], MONDAY, minutes=2.0, avoid=[], prefix="trial")[0], more)
    assert found[-2:] == ["--greeks", "--fake"] and "--config" not in found
    assert found[2] == "trial-20261130-0850"


class Clock:
    """A wall clock that moves when the wrapper sleeps, and a recorder that takes its time."""

    def __init__(self, now: datetime, codes: list[int], takes: float = 33.0) -> None:
        self.now, self.codes, self.takes = now, codes, takes
        self.started: list[tuple[datetime, str]] = []
        self.said: list[str] = []

    def wall(self) -> datetime:
        return self.now

    def sleep(self, seconds: float) -> None:
        assert 0 < seconds <= 30.0  # short steps: a machine that slept does not miss a window
        self.now += timedelta(seconds=seconds)

    def start(self, argv: list[str]) -> int:
        self.started.append((self.now, argv[2]))
        self.now += timedelta(minutes=self.takes)
        return self.codes.pop(0)


def test_each_window_starts_at_its_time_and_a_failure_does_not_end_the_day() -> None:
    clock = Clock(MONDAY, [0, 1, 0])
    windows = plan(["09:45", "12:00", "15:15"], MONDAY, minutes=30.0)
    code = run(
        windows,
        OPTIONS,
        now=clock.wall,
        sleep=clock.sleep,
        start=clock.start,
        say=clock.said.append,
    )
    assert [name for _, name in clock.started] == [w.name for w in windows]
    for (at, _), window in zip(clock.started, windows, strict=True):
        assert timedelta(0) <= at - window.start < timedelta(seconds=30)
    assert code == 1  # one recording failed, and the last line says which
    assert "surface-20261130-1200" in clock.said[-1] and "failed" in clock.said[-1]


def test_a_window_that_is_over_is_left_out_and_one_just_begun_is_started() -> None:
    # Started at 12:03 New York: the first window is long past, the second began 3 minutes ago.
    clock = Clock(ny(12, 3), [0, 0])
    windows = plan(["09:45", "12:00", "15:15"], clock.now, minutes=30.0)
    code = run(
        windows,
        OPTIONS,
        now=clock.wall,
        sleep=clock.sleep,
        start=clock.start,
        say=clock.said.append,
    )
    assert [name for _, name in clock.started] == ["surface-20261130-1200", "surface-20261130-1515"]
    assert clock.started[0][0] == ny(12, 3)
    assert any("surface-20261130-0945" in line and "left out" in line for line in clock.said)
    assert code == 1  # not every window was recorded


def test_a_recording_that_overruns_costs_the_next_window() -> None:
    clock = Clock(MONDAY, [0, 0], takes=200.0)  # the first one hangs for hours
    windows = plan(["09:45", "12:00", "15:15"], MONDAY, minutes=30.0)
    run(
        windows,
        OPTIONS,
        now=clock.wall,
        sleep=clock.sleep,
        start=clock.start,
        say=clock.said.append,
    )
    assert [name for _, name in clock.started] == ["surface-20261130-0945", "surface-20261130-1515"]


def test_all_windows_recorded_is_success() -> None:
    clock = Clock(MONDAY, [0])
    windows = plan(["09:45"], MONDAY, minutes=30.0)
    assert (
        run(
            windows,
            OPTIONS,
            now=clock.wall,
            sleep=clock.sleep,
            start=clock.start,
            say=clock.said.append,
        )
        == 0
    )
    assert isinstance(windows[0], Window)
