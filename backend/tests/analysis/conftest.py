"""Fixtures for the tests of the surface service: the whole backend on the fake broker and a virtual
clock, with the fits run in place of the process pool, so that a test is the same on every run."""

import asyncio
import time
from collections.abc import AsyncIterator, Callable, Iterator, Sequence
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass
from datetime import datetime
from math import exp
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from api.conftest import ASOF, ApiRig, make_config, running
from s3t.analysis.surface import SurfaceFit, SurfaceService, Watch, WatchedStatus
from s3t.broker.fake.clock import VirtualClock
from s3t.broker.fake.market import UNDERLYINGS
from s3t.broker.fake.ticks import RATE
from s3t.broker.interface import Sub
from s3t.pricing import tau_cal
from s3t.subs.feed import ConsumerUse, Feed, Priority
from system.conftest import anyio_backend  # noqa: F401

NY = ZoneInfo("America/New_York")

QUIET = "[stream]\nstall_after = 3600.0\n"
"""The fake stream may fall silent in a test without the session being given up for it."""
REFRESH = 5.0
SMALL_SURFACE = QUIET + f"[surface]\nwing_strikes = 8\nrefresh_s = {REFRESH}\n"
SMALL = "[replica]\npaths = 2000\n" + SMALL_SURFACE
"""Fewer pairs than the defaults ask for and a short timer, where a test is not about them; and
few paths for the replica's simulation, which a test runs in place of the pool. The section of
the surface is the last one: a test adds its own settings of the surface behind it."""


BACKEND_SOURCE = "/src/s3t/"
FAKE_SOURCE = "/src/s3t/broker/fake/"


@dataclass
class Steps:
    """The longest step of a task of the backend on the event loop, in CPU time, and the
    coroutine it was a step of (PRF-05)."""

    longest: float = 0.0
    what: str = ""
    measuring: bool = False


@contextmanager
def backend_steps(monkeypatch: pytest.MonkeyPatch) -> Iterator[Steps]:
    """Measure the steps of the backend's tasks while the block runs (decided 2026-12-08, detail
    6 of "The backend session, first half"). One step is what holds the loop: a turn of the
    virtual clock wakes many sleepers in one turn of the loop, as no real timer does, so a turn
    is not the measure. CPU time, so that a busy machine, which takes the process off the
    processor, does not count. The fake broker and the test run in the same loop here and not in
    the backend's: their steps are left out (the fake sends a minute's worth of quotes again in
    one step of 80 ms, seen)."""
    found = Steps()
    step = asyncio.events.Handle._run

    def timed(handle: asyncio.events.Handle) -> None:
        used = time.thread_time()
        try:
            step(handle)
        finally:
            took = time.thread_time() - used
            if found.measuring and took > found.longest:
                task = getattr(handle._callback, "__self__", None)
                coro = task.get_coro() if isinstance(task, asyncio.Task) else None
                where = getattr(getattr(coro, "cr_code", None), "co_filename", "")
                if BACKEND_SOURCE in where and FAKE_SOURCE not in where:
                    found.longest, found.what = took, getattr(coro, "__qualname__", "")

    monkeypatch.setattr(asyncio.events.Handle, "_run", timed)
    found.measuring = True
    try:
        yield found
    finally:
        found.measuring = False


class InPlace:
    """Runs a task where it is called, as the pool does in a worker, and keeps the arguments."""

    def __init__(self) -> None:
        self.calls: list[tuple[Any, ...]] = []
        self.error: Exception | None = None
        """Raised in place of the next results."""

    async def run(self, fn: Callable[..., Any], /, *args: Any, **kwargs: Any) -> Any:
        self.calls.append(args)
        if self.error is not None:
            raise self.error
        return fn(*args, **kwargs)


class Slow(InPlace):
    """A pool whose task takes time, as one in a worker process does: the caller waits on the
    virtual clock and everything else goes on meanwhile. The plain pool of these tests answers
    inside the call, so a fit and the look that asked for it are one step, and nothing can
    come between them (the review of 2026-12-05)."""

    def __init__(self, seconds: float = 0.13) -> None:
        super().__init__()
        self._clock: VirtualClock | None = None
        """Given by :func:`surfaces`, which makes the clock."""
        self.seconds = seconds

    async def run(self, fn: Callable[..., Any], /, *args: Any, **kwargs: Any) -> Any:
        assert self._clock is not None
        await self._clock.sleep(self.seconds)
        return await super().run(fn, *args, **kwargs)


async def restating(
    feed: Feed, clock: VirtualClock, subs: Sequence[Sub], *, every: float = 0.07, width: int = 40
) -> None:
    """A consumer that states another window of ``subs`` again and again, on a timer of its own
    that is off the quarter second of the services: a page that scrolls. It runs until it is
    cancelled."""
    demand = feed.consumer("scroll", Priority.VIEWS)
    try:
        step = 0
        while True:
            first = (step * 10) % max(len(subs) - width, 1)
            demand.set(subs[first : first + width])
            step += 1
            await clock.sleep(every)
    finally:
        demand.close()


@dataclass
class SurfaceRig:
    api: ApiRig
    pool: InPlace

    @property
    def service(self) -> SurfaceService:
        return self.api.backend.surface

    def status(self, underlying: str) -> WatchedStatus:
        return next(w for w in self.service.status().watched if w.underlying == underlying)

    def use(self) -> ConsumerUse | None:
        """The use of the service's consumer of the feed; None when it has none."""
        consumers = self.api.backend.feed.status().consumers
        return next((c for c in consumers if c.name == "surface"), None)

    async def keys(self, underlying: str, days: int | None = None) -> list[str]:
        """The keys of the expirations that the broker lists, within so many days of the day of
        the data; all of them without."""
        import asyncio

        backend = self.api.backend
        # The read waits for the request limiter, which sleeps on the virtual clock.
        read = asyncio.create_task(backend.instruments.chain(underlying))
        while not read.done():
            await self.api.pass_time(0.1)
        chain = read.result()
        today = backend.market.now().astimezone(NY).date()
        return [
            f"{e.root}:{e.expiration_date.isoformat()}"
            for e in chain.expirations
            if days is None or (e.expiration_date - today).days <= days
        ]

    async def asking(self, underlying: str, days: int | None = None) -> Watch:
        """A watch that uses every expiration within so many days, all of them without, and
        shows the rows of the others. A watch asked that by itself until 2026-12-03 (WP-1.4D):
        wings within ``max_dte`` days, and the strikes around the money beyond."""
        watch = self.service.watch(underlying)
        every, near = await self.keys(underlying), set(await self.keys(underlying, days))
        watch.ask(smiles=near, rows=[key for key in every if key not in near])
        return watch

    async def until(self, done: Callable[[], bool], seconds: float = 90) -> None:
        """Let time pass until something holds.

        The state file is written on a thread of its own, in real time, and the clock here is
        moved by the test: so the store's thread ends its work before each look. Without it a
        write that took 100 ms was read as 8 s of the virtual clock (measured 2026-12-19; a
        sweep of the open interest ends with one), and a busy disk failed a test's bound."""
        for _ in range(int(seconds * 2)):
            if done():
                return
            await self.api.pass_time(0.5)
            # After the step and not before the first look: a call that needs no time still
            # costs a step, as it always did, and a test that asks in a loop moves its clock.
            await self.api.backend.store.read(lambda conn: None)
            await self.api.clock.settle()
        raise AssertionError("it did not come in time")

    async def filled(self, watch: Watch) -> SurfaceFit:
        """The latest fit once the set of the underlying has filled."""
        name = watch.underlying
        await self.until(lambda: watch.latest is not None and not self.status(name).filling)
        assert watch.latest is not None
        return watch.latest

    async def on_demand(self, watch: Watch) -> SurfaceFit:
        """A fit on demand. It needs no time: the pool runs it in place."""
        import asyncio

        task = asyncio.create_task(watch.fit())
        await self.api.clock.settle()
        assert task.done(), "the fit on demand did not run at once"
        return task.result()

    def market_forward(self, symbol: str, root: str, key: str, at: datetime) -> float:
        """The forward the synthetic market prices an expiration on, at an instant."""
        fake = self.api.fake
        day = datetime.fromisoformat(key.split(":")[1]).date()
        listed = next(r for r in UNDERLYINGS[symbol].roots if r.symbol == root)
        spot = fake.dxlink.ticks.price(symbol, at)
        assert spot is not None
        tau = tau_cal(at, fake.market.settles_at(listed, day))
        pv = fake.market.pv_dividends(symbol, at.astimezone(NY).date(), day, RATE)
        return (spot - pv) * exp(RATE * tau)


@asynccontextmanager
async def surfaces(
    tmp_path: Path, more: str = SMALL, *, start: datetime = ASOF, pool: InPlace | None = None
) -> AsyncIterator[SurfaceRig]:
    """The backend on the fake broker, its session up. ``more`` goes on after the section of the
    broker in the configuration. ``pool`` is a pool of the test's own in place of the plain one."""
    clock = VirtualClock(start)
    pool = pool or InPlace()
    if isinstance(pool, Slow) and pool._clock is None:  # made before the clock was
        pool._clock = clock
    config = make_config(tmp_path, 'source = "fake"\n' + more)
    async with running(config, clock, fits=pool) as api:
        await api.up()
        yield SurfaceRig(api, pool)
