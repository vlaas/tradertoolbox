"""The tool that compares own IV and Greeks with the broker's on a recording (PRC-13): on a
recording of the fake broker and a virtual clock, with the fits run in place of the process pool.
The tables' shape is tested, not their values: those are the study's, on real quotes."""

import asyncio
import math
from pathlib import Path

import numpy as np
import pytest

import greeks_study
from analysis.conftest import QUIET, InPlace
from api.conftest import ASOF, make_config
from greeks_study import FIELDS, Events, Looks, Replayed
from s3t.analysis.chain import _Cell  # pyright: ignore[reportPrivateUsage]
from s3t.broker.fake.clock import VirtualClock
from s3t.config import Config
from s3t.system.backend import Time, open_backend
from surface_record import Plan, record, recording_config, session
from surface_study import study_config
from system.conftest import anyio_backend  # noqa: F401

pytestmark = pytest.mark.anyio

FEW = QUIET + "[surface]\nwing_strikes = 8\nrefresh_s = 30.0\n"


def _clocks() -> tuple[VirtualClock, Time]:
    clock = VirtualClock(ASOF)
    return clock, Time(now=clock.wall, clock=clock.monotonic, sleep=clock.sleep)


async def _until(clock: VirtualClock, task: "asyncio.Task[object]", limit: float = 1800.0) -> None:
    passed = 0.0
    while not task.done():
        assert passed < limit
        await clock.advance(0.5)
        passed += 0.5


async def _recorded(tmp_path: Path) -> tuple[Config, Path]:
    """A recording of the fake broker's SPY: the surface's quotes and the Greeks of the same
    contracts."""
    usual = make_config(tmp_path, 'source = "fake"\n' + FEW)
    config = recording_config(usual, directory=tmp_path / "beside", port=8741, fake=True)
    clock, clocks = _clocks()
    async with session(config, "trial", clocks=clocks, fits=InPlace()) as backend:
        plan = Plan("trial", ("SPY",), seconds=40.0, greeks=True, max_dte=30)
        task = asyncio.create_task(record(backend, plan, stop=asyncio.Event(), say=print))
        await _until(clock, task)
        assert task.result().ended == "time" and task.result().greeks > 0
    return usual, config.paths.recordings_dir / "trial"


def _events(found: Replayed) -> Events:
    names = np.array(found.underlyings, dtype=object)[found.underlying]
    return Events(names, found.columns)


async def test_a_replay_compares_the_greeks_events_and_the_tables_count_them(
    tmp_path: Path,
) -> None:
    usual, directory = await _recorded(tmp_path)
    config = study_config(usual, directory=tmp_path / "study", refresh_s=5.0)
    clock, clocks = _clocks()
    task = asyncio.create_task(
        greeks_study.replay(
            config,
            directory,
            ("SPY",),
            speed=1.0,
            every=5.0,
            max_dte=30,
            clocks=clocks,
            pool=InPlace(),
        )
    )
    await _until(clock, task)
    found = task.result()
    assert found.name == "trial" and found.lost == 0 and found.seconds > 30
    assert found.contracts > 0 and found.looks >= 6
    n = found.underlying.size
    assert n > 0 and set(found.columns) == set(FIELDS)
    assert all(column.shape == (n,) for column in found.columns.values())
    col = found.columns
    # Every event was taken within one step of the looks after it came, and is compared at a
    # look that lies within half a step of its own time or at the first look there was.
    assert float(col["wait"].max()) <= 5.5 and float(col["wait"].min()) >= 0
    assert set(col["is_call"].tolist()) == {0.0, 1.0}
    assert np.isfinite(col["b_iv"]).all()
    own = col["own_fail"] == 0
    assert own.any() and np.isfinite(col["own_iv"][own]).all()
    assert (np.abs(col["own_delta"][own]) <= 1.0).all()

    path = tmp_path / "kept" / "trial.pkl"
    greeks_study.keep(found, path, note={"speed": 1.0})
    kept = greeks_study.read_kept([path])
    assert len(kept) == n and set(kept.underlying.tolist()) == {"SPY"}
    assert all(np.array_equal(kept.columns[f], col[f], equal_nan=True) for f in FIELDS)

    lines: list[str] = []
    events = greeks_study.select(kept, filling=True, gap=1e9)
    greeks_study.print_tables(events, lines.append)
    text = "\n".join(lines)
    for title in ("1. Counts", "2. Units", "3. IV", "4. The Greeks", "5. The broker's price"):
        assert title in text
    assert "SPY" in text and "all" in text and "by own delta" in text
    # The synthetic market states its IV and its delta in the application's units.
    compared = greeks_study.compare(events)
    assert compared.units["iv"][1] == 1.0 and compared.units["delta"][1] == 1.0


async def test_the_own_values_are_the_chain_services(tmp_path: Path) -> None:
    """The tool computes own values from kept quotes by its own call of the pricing core. At the
    look of now they are what the chain service computes for its rows."""
    config = make_config(tmp_path, 'source = "fake"\n' + FEW)
    clock, clocks = _clocks()
    async with open_backend(config, clocks=clocks, fits=InPlace()) as backend:
        view = backend.chain.open("SPY", [])
        ready = asyncio.create_task(view.ready())
        await _until(clock, ready)
        book = backend.chain._books["SPY"]  # pyright: ignore[reportPrivateUsage]
        streams: set[str] = set()
        for x in book.exps[:3]:  # the 40 strikes around the money of the first expirations
            e = x.expiration
            centre = int(np.searchsorted(x.strikes, book.spot))
            rows = slice(max(0, centre - 20), centre + 20)
            both = (*e.call_streams[rows], *e.put_streams[rows])
            streams.update(s for s in both if s is not None)
        looks = Looks(backend, ["SPY"], streams, history_s=300.0)
        demand = backend.feed.consumer("test", greeks_study.Priority.VIEWS)
        demand.set(looks.subs())
        for _ in range(40):
            await clock.advance(0.5)
        looks.look(backend.broker.data_time())
        contracts = looks.contracts("SPY")
        assert len(contracts) == len(streams)
        which = list(range(len(contracts)))
        iv, fail, greeks, _ = looks.values("SPY", which, [0] * len(which))
        cells = [_Cell(c.stream, c.stream, c.strike, c.is_call, c.exp) for c in contracts]
        backend.chain._compute(cells, backend.broker.data_time())  # pyright: ignore[reportPrivateUsage]
        assert sum(c.fail == 0 for c in cells) > len(cells) // 2
        for n, cell in enumerate(cells):
            assert int(fail[n]) == cell.fail
            if cell.fail == 0:
                assert iv[n] == cell.iv
                own = tuple(float(greeks[k][n]) for k in greeks_study.GREEKS)
                assert own == cell.greeks
            else:
                assert math.isnan(iv[n])
        demand.close()
        view.close()


def test_a_unit_is_read_from_the_median_ratio() -> None:
    broker = np.array([1.0, 2.0, 4.0, 8.0])
    ratio, unit, name = greeks_study.unit_of(broker * 1.03, broker)
    assert ratio == pytest.approx(1.03) and unit == 1.0 and name == "the same unit"
    ratio, unit, _ = greeks_study.unit_of(broker / 365 * 0.9, broker)
    assert unit == 1 / 365.0 and ratio == pytest.approx(0.9 / 365)
    assert greeks_study.unit_of(broker * 100, broker)[1] == 100.0
    _, unit, name = greeks_study.unit_of(broker * 5.6, broker)
    assert unit == 1.0 and name == "no unit recognised"
    _, unit, name = greeks_study.unit_of(-broker, broker)
    assert unit == 1.0 and "signs" in name
    assert greeks_study.unit_of(np.zeros(0), np.zeros(0))[2] == "no values"


def test_the_classes_of_the_own_delta() -> None:
    assert greeks_study.delta_class(True, 0.01) == "call <0.05"
    assert greeks_study.delta_class(False, -0.2) == "put 0.05-0.25"
    assert greeks_study.delta_class(True, 0.5) == "call 0.25-0.75"
    assert greeks_study.delta_class(False, -0.9) == "put 0.75-0.95"
    assert greeks_study.delta_class(False, -0.99) == "put >0.95"
    assert {
        greeks_study.delta_class(c, d) for c in (True, False) for d in (0.0, 0.1, 0.5, 0.8, 1.0)
    } == set(greeks_study.CLASS_ORDER)


def _made(rows: list[dict[str, float]]) -> Events:
    usual = {name: 0.0 for name in FIELDS} | {
        "tau": 30 / 365,
        "is_call": 1.0,
        "bid": 1.0,
        "ask": 1.2,
        "own_iv": 0.20,
        "own_delta": 0.5,
        "own_gamma": 0.02,
        "own_theta": -0.05,
        "own_vega": 0.10,
        "iv_at_b": 0.20,
        "now_iv": 0.20,
        "b_price": 1.1,
        "b_iv": 0.20,
        "b_delta": 0.5,
        "b_gamma": 0.02,
        "b_theta": -0.05,
        "b_vega": 0.10,
    }
    columns = {name: np.array([{**usual, **row}[name] for row in rows]) for name in FIELDS}
    return Events(np.array(["XYZ"] * len(rows), dtype=object), columns)


def test_the_differences_of_made_up_events() -> None:
    events = _made(
        [
            {},  # the same values
            {"b_iv": 0.19},  # a point apart: the half spread is 0.1 / 0.10 = 1 point
            {"b_iv": 0.17, "b_delta": 0.47, "b_vega": 0.08},
            {"own_fail": 2.0, "own_iv": math.nan},  # no own IV: not compared
            {"b_iv": math.nan},  # no IV of the broker: not compared
            {"filling": 1.0, "gap": 9.0},
        ]
    )
    c = greeks_study.compare(events)
    assert c.both.tolist() == [True, True, True, False, False, True]
    assert all(unit == 1.0 for _, unit, _ in c.units.values())
    assert c.d_iv[:3] == pytest.approx([0.0, 1.0, 3.0])
    assert c.half[:3] == pytest.approx([1.0, 1.0, 1.0])
    assert c.d_delta[2] == pytest.approx(3.0)
    assert c.relative["vega"][2] == pytest.approx(25.0)
    assert c.price_off[0] == pytest.approx(0.0)
    assert set(c.bucket.tolist()) == {"8-30 d"} and c.cls[0] == "call 0.25-0.75"

    assert len(greeks_study.select(events, filling=False, gap=5.0)) == 5
    assert len(greeks_study.select(events, filling=True, gap=5.0)) == 5
    assert len(greeks_study.select(events, filling=True, gap=10.0)) == 6
    lines: list[str] = []
    greeks_study.print_tables(greeks_study.select(events, filling=False, gap=5.0), lines.append)
    text = "\n".join(lines)
    assert "5 Greeks events" in text and "3 with both IVs" in text
    assert "above_cap 1" in text  # the reason of the failed inversion, by its name


def test_the_module_does_nothing_when_a_worker_imports_it() -> None:
    """A worker of the pool imports the tool again (``spawn``): only ``main`` may act."""
    assert callable(greeks_study.main)
