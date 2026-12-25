"""The broker's IV rank by day on the whole backend (VOL-09; WP-1.8H): the read that the backend
makes by itself, and what it costs a chain that a person opens meanwhile. On the fake broker and
a virtual clock; the read's time of day is set into the test's session."""

import asyncio
from collections.abc import Callable
from concurrent import futures
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest

from s3t.broker.fake.clock import VirtualClock
from s3t.config import Config
from s3t.store.ranks import list_reads
from s3t.store.state import StateStore
from s3t.store.watchlists import Entry, add_list

from .conftest import ASOF, FAKE, ApiRig, make_config, running

pytestmark = pytest.mark.anyio

KEY = "SPY:2026-12-18"
AT_1005 = FAKE + "[rank]\nread_at = 10:05:00\n"
"""The day's read five minutes after the start of a test, in the session."""
STEP = 0.05


async def until(rig: ApiRig, done: Callable[[], bool]) -> None:
    """Wait in real time for what the state file's thread answers; the clock stands."""
    for _ in range(2000):
        if done():
            return
        await rig.clock.settle(5)
        await asyncio.sleep(0.001)
    raise AssertionError("it did not happen")


async def run_in_step(
    store: StateStore, fn: Callable[..., Any], /, *args: Any, **kwargs: Any
) -> Any:
    """A transaction on the state file's thread, for which the loop stands (2026-12-25). Then it
    yields once, as :class:`InPlace` does for the pool."""
    done = store._executor.submit(fn, *args, **kwargs)
    futures.wait([done])
    await asyncio.sleep(0)
    return done.result()


@pytest.fixture
def store_in_step(monkeypatch: pytest.MonkeyPatch) -> None:
    """For a test that states when the daily read's requests go. The state file's thread takes
    real time and the clock is the test's: a step made while a transaction was under way moved the
    requests on the clock, by as much as the machine was loaded. So no step is made then."""
    monkeypatch.setattr(StateStore, "_run", run_in_step)


def metrics_requests(rig: ApiRig, since: int = 0) -> list[int]:
    """How many symbols each request for the market metrics asked for."""
    found = []
    for request in rig.fake.rest.requests[since:]:
        if "market-metrics" in request.path:
            found.append(len(dict(request.query)["symbols"].split(",")))
    return found


@pytest.mark.usefixtures("store_in_step")
async def test_the_lists_symbols_are_kept_at_the_time_of_day_with_no_window_open(
    tmp_path: Path, clock: VirtualClock
) -> None:
    """No WebSocket, no list shown, no chain: the backend reads by itself. Until WP-1.8H the
    metrics of a list were read only while a window showed it."""
    async with running(make_config(tmp_path, AT_1005), clock) as rig:
        await rig.up()
        await rig.log_in()
        ranks = rig.backend.ranks
        await until(rig, lambda: ranks.status().complete)  # the read owed at the start: no list
        entries = [
            {"symbol": "SPY", "kind": "equity"},
            {"symbol": "/ES", "kind": "future"},
            {"symbol": "AAPL", "kind": "equity"},
            {"symbol": "SPX", "kind": "index"},
            {"symbol": "NOSUCH", "kind": "equity"},
        ]
        made = await rig.http.post("/api/watchlists", json={"name": "Mine", "entries": entries})
        assert made.status_code == 201, made.text
        await rig.pass_time(299)
        assert metrics_requests(rig) == [] and await ranks.of("SPY") == []
        await rig.pass_time(2)
        await until(
            rig, lambda: ranks.status().day == date(2026, 11, 20) and ranks.status().complete
        )
        assert metrics_requests(rig) == [4]  # one request, and the future is not in it
        status = ranks.status()
        assert (status.symbols, status.answered, status.kept) == (4, 3, 3)
        (spy,) = await ranks.of("SPY")
        # The fake stamps its rank 28 minutes and 40 seconds before its own start.
        assert spy.ranked_at == ASOF - timedelta(minutes=28, seconds=40)
        assert spy.day == date(2026, 11, 20) and spy.read_at == ASOF + timedelta(minutes=5)
        assert spy.iv_index is not None and spy.iv_at is not None
        (aapl,) = await ranks.of("AAPL")
        assert aapl.rank > 100  # the fake's AAPL stands above its year's range: kept as it is
        assert len(await ranks.of("SPX")) == 1 and await ranks.of("NOSUCH") == []
        await rig.pass_time(30)
        assert metrics_requests(rig) == [4]
        reads = await rig.backend.store.read(lambda conn: list_reads(conn, "fake"))
        assert [(r.day.day, r.symbols, r.complete) for r in reads] == [(19, 0, True), (20, 4, True)]


async def test_a_backend_without_a_list_asks_nothing(tmp_path: Path, clock: VirtualClock) -> None:
    async with running(make_config(tmp_path, AT_1005), clock) as rig:
        await rig.up()
        await rig.pass_time(400)
        await until(rig, lambda: rig.backend.ranks.status().day == date(2026, 11, 20))
        await until(rig, lambda: rig.backend.ranks.status().complete)
        assert metrics_requests(rig) == []
        reads = await rig.backend.store.read(lambda conn: list_reads(conn, "fake"))
        assert [(r.day.day, r.symbols, r.complete) for r in reads] == [(19, 0, True), (20, 0, True)]


# ---------------------------------------------------------------------- beside a chain
# The read of the most that the lists can hold, 50 lists of 100 symbols, is 100 requests. It must
# not delay a chain that a person opens meanwhile (the owner, 2026-12-25).

READ_AT = "10:00:10"
BEGINS = 10.0
"""Seconds from the start of a test to the read."""


def own_config(folder: Path, more: str) -> Config:
    """The configuration of one backend of several in a test, in a folder of its own."""
    folder.mkdir(exist_ok=True)
    return make_config(folder, more)


async def fill(rig: ApiRig, lists: int) -> None:
    """Lists of 100 made-up symbols each, all different: the broker has no metrics of them and
    answers each request all the same."""

    for n in range(lists):
        entries = [Entry(f"X{n:02d}Y{k:02d}", "equity") for k in range(100)]
        await rig.backend.store.write(
            lambda conn, n=n, entries=entries: add_list(
                conn, f"{n:012d}", "fake", f"List {n}", entries, ASOF
            )
        )


async def chain_wait(
    tmp_path: Path, *, lists: int, pause: float | None = None, offset: float = 0.0
) -> tuple[float, list[float]]:
    """The seconds on the virtual clock from a subscription to the chain of SPY to its snapshot,
    for a chain that is opened ``offset`` seconds after the daily read began; and when the
    read's requests went, in seconds after its begin. ``pause``: the setting, where it is not
    the default."""
    more = f"[rank]\nread_at = {READ_AT}\n"
    if pause is not None:
        more += f"pause_s = {pause}\n"
    clock = VirtualClock(ASOF)
    async with running(own_config(tmp_path, FAKE + more), clock) as rig:
        await rig.up()
        await rig.log_in()
        await until(rig, lambda: rig.backend.ranks.status().complete)
        await fill(rig, lists)
        socket = await rig.socket()
        began = clock.now
        await rig.pass_time(BEGINS - 1)  # the limiter's burst is whole again
        while clock.now - began < BEGINS + offset - STEP / 2:
            await clock.advance(STEP)
            await asyncio.sleep(0)
        asked = clock.now
        number = socket.subscribe(chain={"underlying": "SPY", "window": [{"expiration": KEY}]})
        for _ in range(2000):
            if socket.of(number):
                break
            await clock.advance(STEP)
            await asyncio.sleep(0.0005)  # what a thread answers comes in between
        assert socket.of(number) and socket.of(number)[0].snapshot
        waited = clock.now - asked
        went = [
            round(request.at - began - BEGINS, 2)
            for request in rig.fake.rest.requests
            if request.path == "/market-metrics" and "," in dict(request.query)["symbols"]
        ]
        return waited, went


@pytest.mark.usefixtures("store_in_step")
async def test_a_chain_that_a_person_opens_does_not_wait_for_the_daily_read(
    tmp_path: Path,
) -> None:
    """Measured 2026-12-25 on this rig (the fake, 2 requests a second with a burst of 4; on the
    virtual clock, in steps of 0.05 s): the chain of SPY has its snapshot 0.15 or 0.20 s after
    it is asked, by where the moment falls between two ticks of the fake, and the same at that
    moment beside a read of 100 requests that pauses 2 s between two. The same read without the
    pause holds the client's rate for 50 s, and a chain opened in it waited 2.90 to 3.15 s: its
    three documents each stand behind a request of the read (``docs/measurements.md``)."""
    alone = 0.0
    for offset in (0.05, 1.0, 30.0):
        alone, went = await chain_wait(tmp_path / f"alone{offset}", lists=0, offset=offset)
        assert went == []
        beside, went = await chain_wait(tmp_path / f"beside{offset}", lists=50, offset=offset)
        # The read is under way, and goes on at its pace while the chain is read.
        assert offset / 2 <= len(went) <= offset / 2 + 2
        assert {round(b - a, 6) for a, b in zip(went, went[1:], strict=False)} <= {2.0}
        assert beside <= alone + 0.5, offset  # one request's time at the client's rate
        assert beside == alone, offset  # as measured: the same moment, the same wait
    unpaced, went = await chain_wait(tmp_path / "unpaced", lists=50, pause=0.0, offset=5.0)
    assert unpaced > alone + 1.0 and len(went) > 10


@pytest.mark.usefixtures("store_in_step")
async def test_the_whole_read_of_fifty_lists_is_a_hundred_requests_two_seconds_apart(
    tmp_path: Path, clock: VirtualClock
) -> None:
    """The most that the lists can hold: 5,000 symbols, 100 requests, 198 s from the first to
    the last. A quarter of the client's rate."""
    more = FAKE + f"[rank]\nread_at = {READ_AT}\n"
    async with running(make_config(tmp_path, more), clock) as rig:
        await rig.up()
        await until(rig, lambda: rig.backend.ranks.status().complete)
        await fill(rig, 50)
        began = clock.now
        await rig.pass_time(BEGINS + 199)
        await until(rig, lambda: rig.backend.ranks.status().day == date(2026, 11, 20))
        await until(rig, lambda: rig.backend.ranks.status().complete)
        sent = [r.at for r in rig.fake.rest.requests if r.path == "/market-metrics"]
        assert metrics_requests(rig) == [50] * 100
        # The read begins when the state file has answered, in no time of this clock.
        assert 0 <= sent[0] - began - BEGINS < 2 and sent[-1] - sent[0] == 198.0
        assert {round(b - a, 6) for a, b in zip(sent, sent[1:], strict=False)} == {2.0}
        status = rig.backend.ranks.status()
        assert (status.symbols, status.answered, status.kept) == (5000, 0, 0)
