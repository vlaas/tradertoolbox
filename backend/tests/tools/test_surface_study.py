"""The tool that studies the fit of the surface on a recording (WP-1.4, part 2): on a recording
of the fake broker and a virtual clock, with the fits run in place of the process pool. The
tables' shape is tested, not their values: those are the study's, on real quotes."""

import asyncio
import math
from pathlib import Path

import pytest

import surface_study
from analysis.conftest import QUIET, InPlace
from api.conftest import ASOF, make_config
from s3t.analysis import surface_task
from s3t.broker.fake.clock import VirtualClock
from s3t.config import Config
from s3t.pricing.surface import Settings
from s3t.system.backend import Time
from surface_record import Plan, record, recording_config, session
from surface_study import BUCKET_ORDER, Replayed, Row
from system.conftest import anyio_backend  # noqa: F401

pytestmark = pytest.mark.anyio

FEW = QUIET + "[surface]\nwing_strikes = 8\nrefresh_s = 30.0\n"


def _clocks() -> tuple[VirtualClock, Time]:
    clock = VirtualClock(ASOF)
    return clock, Time(now=clock.wall, clock=clock.monotonic, sleep=clock.sleep)


async def _recorded(tmp_path: Path) -> tuple[Config, Path]:
    """A recording of the fake broker's SPY with wings on every expiration."""
    usual = make_config(tmp_path, 'source = "fake"\n' + FEW)
    config = recording_config(usual, directory=tmp_path / "beside", port=8741, fake=True)
    clock, clocks = _clocks()
    async with session(config, "trial", clocks=clocks, fits=InPlace()) as backend:
        plan = Plan("trial", ("SPY",), seconds=40.0)
        task = asyncio.create_task(record(backend, plan, stop=asyncio.Event(), say=print))
        passed = 0.0
        while not task.done():
            assert passed < 1800
            await clock.advance(0.5)
            passed += 0.5
        assert task.result().ended == "time"
    return usual, config.paths.recordings_dir / "trial"


async def _replayed(usual: Config, directory: Path, tmp_path: Path, max_dte: int) -> Replayed:
    config = surface_study.study_config(
        usual, directory=tmp_path / f"study-{max_dte}", refresh_s=5.0
    )
    clock, clocks = _clocks()
    task = asyncio.create_task(
        surface_study.replay(
            config, directory, ("SPY",), speed=1.0, max_dte=max_dte, clocks=clocks, pool=InPlace()
        )
    )
    passed = 0.0
    while not task.done():
        assert passed < 1800
        await clock.advance(0.5)
        passed += 0.5
    return task.result()


def test_the_configuration_of_a_replay(tmp_path: Path) -> None:
    usual = make_config(tmp_path, 'source = "fake"\n' + FEW)
    own = surface_study.study_config(usual, directory=tmp_path / "s", refresh_s=5.0)
    assert own.paths.data_dir == usual.paths.data_dir  # its rates are read
    assert own.paths.rates_dir == usual.paths.rates_dir
    assert own.paths.state_file == tmp_path / "s" / "state.sqlite"
    assert own.paths.backups == tmp_path / "s" / "backups"
    assert own.store.daily_copy is False and own.rates.download is False
    assert own.surface.refresh_s == 5.0
    assert own.surface.wing_strikes == 8  # the rest of the section stays


async def test_a_replay_keeps_the_fits_and_the_tables_count_them(tmp_path: Path) -> None:
    usual, directory = await _recorded(tmp_path)
    found = await _replayed(usual, directory, tmp_path, 1100)
    assert found.name == "trial" and found.lost == 0 and found.seconds > 30
    assert len(found.calls) >= 3 and found.fits
    assert all(u == "SPY" for u in found.underlying_of.values())
    # The first fits see the strikes around the money only: they are marked, the later not.
    assert found.calls[0].filling["SPY"] is True
    assert found.calls[-1].filling["SPY"] is False
    assert found.calls[0].warm is None and found.calls[-1].warm is not None

    path = tmp_path / "kept" / "trial.pkl"
    surface_study.keep(found, path, note={"speed": 1.0})
    kept, names = surface_study.read_kept([path], every=1)
    everything, _ = surface_study.read_kept([path], every=1, filling=True)
    assert 0 < len(kept) < len(everything) == len(found.calls)
    assert set(names) == {"trial"} and all(not k["filling"] for k in kept)
    assert len(surface_study.read_kept([path], every=2)[0]) == math.ceil(len(kept) / 2)

    st = Settings()
    rows: list[Row] = []
    for k in kept:
        rows += surface_study.rows_of("trial", "SPY", k["at"], k["inputs"], k["surface"], st)
    assert len(rows) == sum(len(k["inputs"]) for k in kept)
    assert {r.bucket for r in rows} <= set(BUCKET_ORDER)
    smiles = [r for r in rows if r.model is not None]
    assert smiles and all(r.status == "ok" for r in smiles if r.model == "svi")
    for r in smiles:
        # The tool reads the quotes again by itself and finds the fit's own distance to them.
        assert r.own_rmse_pts == pytest.approx(r.rmse_pts, abs=0.05)
        assert 0.0 <= r.inside <= 1.0 and r.z_low < 0 < r.z_high
        assert 0.0 <= r.out_low < 0.5 and 0.0 <= r.out_high < 0.5
        assert r.dp_per_bp > 0
    # The service fits every expiration by itself (WP-1.4D): the kept fits say so, and such a
    # surface has no shape that a slice with an own fit could be compared with.
    assert all(k["families"] is not None for k in kept)
    own = [r for r in rows if r.status == "ok"]
    assert own and all(math.isnan(r.fallback_rmse_pts) for r in own)
    # The same inputs fitted together, as a file kept before 2026-12-03 holds them.
    k = kept[-1]
    together = surface_task.fit(k["inputs"], k["warm"], st).surface
    own = [
        r
        for r in surface_study.rows_of("trial", "SPY", k["at"], k["inputs"], together, st)
        if r.status == "ok"
    ]
    assert own and all(math.isfinite(r.fallback_rmse_pts) for r in own)
    assert all(0.0 <= r.fallback_dp <= 1.0 for r in own)
    # The synthetic market keeps parity, so the tool's own two readings of it agree with the fit.
    forwards = [r for r in rows if r.forward_source == "parity"]
    assert forwards and all(abs(r.nearest_bp) < 5 for r in forwards)
    assert all(abs(r.slope) < 5 for r in forwards if math.isfinite(r.slope))

    lines: list[str] = []
    surface_study.print_tables(rows, lines.append)
    text = "\n".join(lines)
    titles = ("1. Status", "2. Distance", "3. Loose", "4. The fallback", "5a.", "5b.", "6. ")
    for title in (*titles, "6b.", "6c."):
        assert title in text
    # Quotes beyond the fitted range are counted against the extrapolated smile, and a smile is
    # compared with the one before it inside the range that both fits saw.
    beyond = [b for r in smiles for b in (r.beyond_low, r.beyond_high) if b is not None]
    assert beyond and all(b.quotes > 0 and 0.0 <= b.inside <= 1.0 for b in beyond)
    assert any(r.calendar_inside is not None for r in smiles)
    assert all(r.butterfly_why in ("", "g", "wing", "w") for r in rows)
    assert "SPY" in text and "all" in text

    # The same inputs fitted again give the same surfaces; with a limit of two evaluations not.
    again = surface_study.refit(kept, st, workers=1)
    first = [surface_task.Fitted(k["surface"], k["wall_s"], k["cpu_s"]) for k in kept]
    same = surface_study.differences(first[-1].surface, again[-1].surface)
    assert all(a == b and d_rmse == 0.0 for _, _, a, b, d_rmse, _, _ in same)
    assert all(d_iv == 0.0 and d_p == 0.0 for *_, d_iv, d_p in same if math.isfinite(d_iv))
    short = surface_study.refit(kept, surface_study.settings_of(["max_nfev=2"]), workers=1)
    other = surface_study.differences(first[-1].surface, short[-1].surface)
    assert any(d_iv > 0 for *_, d_iv, _ in other if math.isfinite(d_iv))
    lines.clear()
    surface_study.print_differences(kept, first, short, lines.append)
    assert "status changed" in "\n".join(lines)


async def test_beyond_its_days_a_replay_asks_the_rows(tmp_path: Path) -> None:
    """The second run of the study: wings up to 90 days only; the later ones as rows."""
    usual, directory = await _recorded(tmp_path)
    found = await _replayed(usual, directory, tmp_path, 90)
    last = found.calls[-1]
    assert last.filling["SPY"] is False
    rows = surface_study.rows_of(
        "trial", "SPY", last.at, last.inputs, last.fitted.surface, Settings()
    )
    far = [r for r in rows if r.bucket == ">365 d"]
    near = [r for r in rows if r.bucket == "8-30 d"]
    assert far and near
    assert max(r.rows for r in far) <= 5 < 12 < min(r.rows for r in near)


def test_the_settings_of_a_fit_from_the_command_line() -> None:
    st = surface_study.settings_of(["max_nfev=50", "max_rmse_share=0.05"])
    assert st.max_nfev == 50 and st.max_rmse_share == 0.05
    assert st.min_strikes == Settings().min_strikes
    with pytest.raises(SystemExit):
        surface_study.settings_of(["tolerance=1"])


def test_the_buckets() -> None:
    year = 365.0
    assert (
        surface_study.bucket(0.3 / year) == "0-1 d" and surface_study.bucket(1.3 / year) == "0-1 d"
    )
    assert (
        surface_study.bucket(2.3 / year) == "2-7 d"
        and surface_study.bucket(30.3 / year) == "8-30 d"
    )
    assert surface_study.bucket(90.3 / year) == "31-90 d"
    assert (
        surface_study.bucket(365.3 / year) == "91-365 d" and surface_study.bucket(2.0) == ">365 d"
    )


def test_the_module_does_nothing_when_a_worker_imports_it() -> None:
    """A worker of the pool imports the tool again (``spawn``): only ``main`` may act."""
    assert callable(surface_study.main)
