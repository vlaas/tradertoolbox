"""The tool that records the surface set of some underlyings (WP-1.4, before part 1): on the fake
broker and a virtual clock, with the fits run in place of the process pool."""

import asyncio
import json
from pathlib import Path

import pydantic
import pytest

import surface_record
from analysis.conftest import QUIET, InPlace
from api.conftest import ASOF, make_config
from s3t.broker.fake.clock import VirtualClock
from s3t.broker.interface import EventType
from s3t.broker.recording import META, REST, STREAM
from s3t.broker.replay import ReplayBroker, read_lines
from s3t.broker.tastytrade.metrics import RECORDING_DECODERS
from s3t.config import Config
from s3t.system.backend import Time
from surface_record import Plan, Summary, record, recording_config, session
from system.conftest import anyio_backend  # noqa: F401

pytestmark = pytest.mark.anyio

FEW = QUIET + "[surface]\nwing_strikes = 8\nrefresh_s = 30.0\nmax_dte = 90\n"
"""Fewer pairs than the defaults ask for, and wings to 90 days only: the application's default
when the tool was written. Since 2026-12-01 (WP-1.4) the default is the tool's 1,100 days."""
CORE = 2 * 2 * 6
"""Pairs of an expiration that has no wings: the default of 6 strikes a side, calls and puts."""


def own_config(tmp_path: Path, max_dte: int = 1100) -> Config:
    config = make_config(tmp_path, 'source = "fake"\n' + FEW)
    return recording_config(
        config, directory=tmp_path / "beside", port=8741, max_dte=max_dte, fake=True
    )


async def run(config: Config, plan: Plan, *, stop_after: float | None = None) -> Summary:
    """Record on a virtual clock until the tool is done; ``stop_after`` asks it to stop."""
    clock = VirtualClock(ASOF)
    clocks = Time(now=clock.wall, clock=clock.monotonic, sleep=clock.sleep)
    stop = asyncio.Event()
    lines: list[str] = []
    async with session(config, plan.name, clocks=clocks, fits=InPlace()) as backend:
        task = asyncio.create_task(record(backend, plan, stop=stop, say=lines.append))
        passed = 0.0
        while not task.done():
            assert passed < 1800, "the tool did not end:\n" + "\n".join(lines[-5:])
            await clock.advance(0.5)
            passed += 0.5
            if stop_after is not None and passed >= stop_after:
                stop.set()
        return task.result()


def quote_pairs(directory: Path) -> set[str]:
    """The option symbols whose quote the recording asked for."""
    found: set[str] = set()
    for line in read_lines(directory / STREAM):
        if line["k"] == "+":
            found |= {s[0] for s in line["subs"] if s[1] == EventType.QUOTE.value}
    return found


def test_the_configuration_of_the_tool(tmp_path: Path) -> None:
    usual = make_config(tmp_path, 'source = "fake"\n' + FEW)
    own = own_config(tmp_path)
    beside = (tmp_path / "beside").resolve()
    assert own.server.port == 8741 and usual.server.port == 8740
    assert own.paths.data_dir == beside and own.paths.recordings_dir == beside / "recordings"
    assert own.paths.state_file == beside / "state.sqlite"
    assert own.paths.backups == beside / "backups"
    assert own.paths.env_file == usual.paths.env_file  # the same credentials
    assert own.store.daily_copy is False and own.rates.download is False
    assert own.surface.max_dte == 1100 and usual.surface.max_dte == 90
    assert own.surface.wing_strikes == 8  # the rest of the section stays
    assert own.broker.source == "fake" and own.broker.fake_start is not None
    assert own.broker.fake_start.weekday() < 5  # the synthetic market moves on a weekday
    with pytest.raises(pydantic.ValidationError):
        own_config(tmp_path, max_dte=1101)  # the bound of the setting holds for the tool too


async def test_every_expiration_is_recorded_with_its_wings(tmp_path: Path) -> None:
    config = own_config(tmp_path)
    plan = Plan("trial", ("SPY", "AAPL"), seconds=50.0, metrics_s=20.0, greeks=True)
    summary = await run(config, plan)
    assert summary.ended == "time" and summary.lost == 0
    assert summary.fill_s is not None and 49.0 <= summary.recorded_s <= 51.0
    # At the start and every 20 seconds from then on, also while the sets fill.
    reads_expected = 1 + int((summary.fill_s + summary.recorded_s - 1.0) // 20.0)
    assert summary.metrics_reads == reads_expected >= 3

    directory = config.paths.recordings_dir / "trial"
    meta = json.loads((directory / META).read_text())
    assert meta["complete"] is True and meta["source"] == "fake" and meta["format"] == 3

    # The metrics were read again, each read with its time and the broker's IV figures.
    reads = [
        line
        for line in map(json.loads, (directory / REST).read_text().splitlines())
        if line["call"] == "market_metrics" and line["args"] == [["SPY", "AAPL"]]
    ]
    assert len(reads) == reads_expected and len({line["at"] for line in reads}) == len(reads)
    for line in reads:
        assert [m["symbol"] for m in line["result"]] == ["SPY", "AAPL"]
        assert all(m["iv_index"] > 0 and m["iv_updated_at"] for m in line["result"])

    # A replay opens the recording, and its chain says which contract is of which expiration.
    replay = ReplayBroker(directory, paused=True, old=RECORDING_DECODERS)
    try:
        chain = await replay.option_chain("SPY")
    finally:
        await replay.aclose()
    asked = quote_pairs(directory)
    last = chain.expirations[-1]
    assert (last.expiration_date - ASOF.date()).days > 700  # far beyond the default of 90 days
    for expiration in chain.expirations:
        streams = {s for s in (*expiration.call_streams, *expiration.put_streams) if s}
        assert len(streams & asked) > CORE, expiration.expiration_date
    assert summary.pairs["SPY"] > len(chain.expirations) * CORE

    # With --greeks the broker's IV of the same contracts is asked for too.
    greeks: set[str] = set()
    for line in read_lines(directory / STREAM):
        if line["k"] == "+":
            greeks |= {s[0] for s in line["subs"] if s[1] == EventType.GREEKS.value}
    options = {s for s in asked if s.startswith(".")}
    assert greeks and greeks <= options and len(greeks) > 0.9 * len(options)


async def test_without_the_tool_a_far_expiration_has_no_wings(tmp_path: Path) -> None:
    """The reason for the tool: the backend's own ``max_dte`` leaves the far ones at their core."""
    config = own_config(tmp_path, max_dte=90)
    summary = await run(config, Plan("usual", ("SPY",), seconds=30.0))
    assert summary.ended == "time"
    directory = config.paths.recordings_dir / "usual"
    replay = ReplayBroker(directory, paused=True, old=RECORDING_DECODERS)
    try:
        chain = await replay.option_chain("SPY")
    finally:
        await replay.aclose()
    asked = quote_pairs(directory)
    last = chain.expirations[-1]
    streams = {s for s in (*last.call_streams, *last.put_streams) if s}
    assert len(streams & asked) == CORE


async def test_a_stop_ends_the_recording_cleanly(tmp_path: Path) -> None:
    config = own_config(tmp_path)
    summary = await run(config, Plan("stopped", ("SPY",), seconds=3600.0), stop_after=40.0)
    assert summary.ended == "stopped"
    meta = json.loads((config.paths.recordings_dir / "stopped" / META).read_text())
    assert meta["complete"] is True and meta["lost"] == 0


async def test_a_demand_above_the_bound_is_refused(tmp_path: Path) -> None:
    config = own_config(tmp_path)
    plan = Plan("refused", ("SPY",), seconds=600.0, most_pairs=100)
    summary = await run(config, plan)
    assert summary.ended == "refused"
    assert summary.pairs["SPY"] > 100
    meta = json.loads((config.paths.recordings_dir / "refused" / META).read_text())
    assert meta["complete"] is True


async def test_a_symbol_the_broker_does_not_know(tmp_path: Path) -> None:
    """AMD is not of the synthetic market: the tool says so and ends."""
    config = own_config(tmp_path)
    summary = await run(config, Plan("unknown", ("AMD",), seconds=600.0))
    assert summary.ended == "problem" and "AMD" in summary.problem


def test_the_module_does_nothing_when_a_worker_imports_it() -> None:
    """A worker of the pool imports the tool again (``spawn``): only ``main`` may act."""
    assert callable(surface_record.main)
