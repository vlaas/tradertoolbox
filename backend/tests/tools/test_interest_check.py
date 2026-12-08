"""The summary of the live check of the open interest (SUB-06): what it prints of a made-up
file. The figures here are made up; the summary prints none of them."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from interest_check import root_of, summarise

NY = ZoneInfo("America/New_York")
INDEX, ETF = ".SPXW261214C7285", ".SPY261214P726"


def line(kind: str, at: datetime, **more: Any) -> str:
    stamp = {"kind": kind, "at": at.isoformat(), "ny": at.astimezone(NY).strftime("%F %T")}
    return json.dumps(stamp | more)


def summary(at: datetime, symbol: str, day: str, interest: float) -> str:
    return line("summary", at, symbol=symbol, day=day, open_interest=interest)


def ny(day: int, hour: int, minute: int, second: int = 0) -> datetime:
    return datetime(2026, 12, day, hour, minute, second, tzinfo=NY).astimezone(UTC)


@pytest.mark.parametrize(
    ("symbol", "root"),
    [(INDEX, "SPXW"), (ETF, "SPY"), ("./ESZ26C5000", "/ESZ"), ("odd", "odd")],
)
def test_the_root_of_a_stream_symbol(symbol: str, root: str) -> None:
    assert root_of(symbol) == root


def test_the_day_turns_before_the_figure_and_what_came_between(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # An index option turns its day on Sunday evening, an ETF option at 03:00; both turn their
    # figure at 06:30. A renewal at 04:00 answers both with the new day and the old figure.
    path = tmp_path / "interest.jsonl"
    rows = [
        line(
            "start", ny(4, 16, 11), source="live", contracts=2, expirations={}, renew_minutes=30.0
        ),
        line("stream", ny(4, 16, 11), phase="connected", reason=None),
        summary(ny(4, 16, 11, 1), INDEX, "2026-12-04", 100.0),
        summary(ny(4, 16, 11, 1), ETF, "2026-12-04", 200.0),
        line("stream", ny(4, 19, 8), phase="disconnected", reason="lost"),
        line("stream", ny(4, 19, 8, 2), phase="connected", reason=None),
        summary(ny(4, 19, 8, 3), INDEX, "2026-12-04", 100.0),
        summary(ny(4, 19, 8, 3), ETF, "2026-12-04", 200.0),
        summary(ny(6, 20, 5, 1), INDEX, "2026-12-07", 100.0),
        summary(ny(7, 3, 0, 9), ETF, "2026-12-07", 200.0),
        line("renewal", ny(7, 4, 0), events=6),
        summary(ny(7, 4, 0, 1), INDEX, "2026-12-07", 100.0),
        summary(ny(7, 4, 0, 1), ETF, "2026-12-07", 200.0),
        summary(ny(7, 6, 30, 2), INDEX, "2026-12-07", 110.0),
        summary(ny(7, 6, 30, 2), ETF, "2026-12-07", 190.0),
        line("end", ny(7, 9, 40), events=10),
    ]
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")

    assert summarise(path) == 0
    out = capsys.readouterr().out
    assert "2026-12-04 19:08:00  stream disconnected" in out
    assert "2 sessions of the stream: the shortest 10620 s (from 2026-12-04 16:11:00), " in out
    assert "the longest 62.5 h (from 2026-12-04 19:08:02)" in out
    assert "2026-12-06 20:05  SPXW day 2026-12-04 -> 2026-12-07: 1 contracts, pushed" in out
    assert "2026-12-07 03:00  SPY day 2026-12-04 -> 2026-12-07: 1 contracts, pushed" in out
    assert "2026-12-07 06:30  SPXW open interest: 1 contracts, pushed" in out
    assert "2026-12-07 06:30  SPY open interest: 1 contracts, pushed" in out
    # The turning event and the answer of the renewal, each with the figure of before.
    assert "SPXW: 2 events (1 pushed, 1 answers of a new subscription), 2 with the open " in out
    assert "SPY: 2 events (1 pushed, 1 answers of a new subscription), 2 with the open " in out
    assert "turned again" not in out
    assert "100" not in out.replace("10620", "") and "190" not in out  # no figure


def test_a_figure_that_changes_at_a_renewal_is_said_so(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    start = ny(7, 6, 0)
    path = tmp_path / "interest.jsonl"
    rows = [
        line("stream", start, phase="connected", reason=None),
        summary(start + timedelta(seconds=1), ETF, "2026-12-07", 200.0),
        line("renewal", ny(7, 6, 40), events=1),
        summary(ny(7, 6, 40, 1), ETF, "2026-12-07", 190.0),
    ]
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")

    summarise(path)
    out = capsys.readouterr().out
    assert "2026-12-07 06:00:01 .. 2026-12-07 06:40:01  SPY open interest: 1 contracts, " in out
    assert "at a renewal" in out
    assert "between a contract's turn" not in out
