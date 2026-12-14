"""A fit due at the return of the stream (decided 2026-12-08, the backend session; the module's
header of ``s3t.analysis.surface``, "When it fits"). Until then a market-implied number was not
live for the rest of the timer's turn after a return: 0.8 to 28.7 s, median 17.8 s (measured
2026-12-07, ``make notlive``). Now the fit is due as soon as the new session has confirmed the
quotes of the set: the feed holds every pair, and every value was received in the session.

The timer's turn is 30 s here, as by default, so that a fit at the return and a fit at the turn
are told apart. Times are of the virtual clock and start at the return, the new session's own
start, so the wait of the stream before it (1, 3, 7, 15 s after failed attempts) is not in them.
"""

import asyncio
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from api.conftest import ASOF
from s3t.analysis import surface_task
from s3t.analysis.surface import FILL_LOOKS, FILL_S, SurfaceFit, Watch
from s3t.analysis.ticket import Body, Leg
from s3t.broker.interface import EventType

from .conftest import QUIET, Slow, SurfaceRig, backend_steps, surfaces
from .test_ticket_needs import number
from .test_ticket_service import tickets

pytestmark = pytest.mark.anyio

TURN = 30.0
RETURN = QUIET + f"[surface]\nwing_strikes = 8\nrefresh_s = {TURN}\n"
QUIET_AT = datetime(2026, 11, 20, 22, 0, tzinfo=UTC)
"""Friday 17:00 New York: the synthetic market does not move, and a new session sends every
quote again once."""


async def returned(rig: SurfaceRig, before: datetime | None) -> datetime:
    """Until the stream has a session again that began after ``before``: its start."""
    market = rig.api.backend.market

    def new() -> bool:
        since = market.live_since
        return since is not None and (before is None or since > before)

    await rig.until(new, 90)
    assert market.live_since is not None
    return market.live_since


def of_session(watch: Watch, since: datetime) -> Callable[[], bool]:
    """Whether the latest fit took the quotes of the session that began then, all confirmed."""

    def done() -> bool:
        fit = watch.latest
        return fit is not None and fit.at >= since and fit.not_live == 0

    return done


async def ready(rig: SurfaceRig, symbol: str = "AAPL") -> tuple[Watch, SurfaceFit]:
    watch = await rig.asking(symbol, 30)
    fit = await rig.filled(watch)
    return watch, fit


async def test_no_fit_before_the_session_has_confirmed_the_quotes(tmp_path: Path) -> None:
    """The market moves (10:00 New York). The new session sends nothing for ten seconds: no fit,
    since none would be live. When it sends, the fit comes at once, long before the turn."""
    async with surfaces(tmp_path, RETURN) as rig:
        fake, clock = rig.api.fake.dxlink, rig.api.clock
        watch, _ = await ready(rig)
        assert watch.latest is not None
        number = watch.latest.number
        # Just after a turn of the timer: the next one is 30 s away.
        await rig.until(lambda: watch.latest is not None and watch.latest.number > number, 40)
        fake.silent = True
        before = rig.api.backend.market.live_since
        fake.drop()
        back = await returned(rig, before)
        fits = rig.status("AAPL").fits
        await rig.api.pass_time(10)
        assert rig.status("AAPL").fits == fits
        assert watch.latest is not None and watch.latest.at < back
        fake.silent = False
        started = clock.monotonic()
        await rig.until(of_session(watch, back), 10)
        assert clock.monotonic() - started <= 2.0
        assert rig.status("AAPL").fits == fits + 1


async def test_the_turn_that_follows_fits_by_its_own_rule_only(tmp_path: Path) -> None:
    """On a market that does not move, the return brings one fit, and the turns after it are
    skipped: no quote changed, and the wait for the session is over."""
    async with surfaces(tmp_path, RETURN, start=QUIET_AT) as rig:
        watch, _ = await ready(rig)
        await rig.api.pass_time(TURN + 1)
        fits = rig.status("AAPL").fits
        before = rig.api.backend.market.live_since
        rig.api.fake.dxlink.drop()
        back = await returned(rig, before)
        await rig.until(of_session(watch, back), 5)
        assert rig.status("AAPL").fits == fits + 1
        again, skipped = watch.latest, rig.status("AAPL").skipped
        await rig.api.pass_time(2 * TURN + 1)
        assert watch.latest is again and rig.status("AAPL").fits == fits + 1
        assert rig.status("AAPL").skipped >= skipped + 2


async def test_a_drop_that_is_held_makes_nothing_due(tmp_path: Path) -> None:
    """A minute without a session: nothing is confirmed, nothing is due, and the turns are
    skipped as before. The return brings its one fit."""
    async with surfaces(tmp_path, RETURN, start=QUIET_AT) as rig:
        market, fake = rig.api.backend.market, rig.api.fake.dxlink
        watch, _ = await ready(rig)
        await rig.api.pass_time(TURN + 1)
        fits = rig.status("AAPL").fits
        before = market.live_since
        fake.drop(down=60)
        await rig.api.pass_time(1)
        assert market.live_since is None
        await rig.api.pass_time(58)
        assert market.live_since is None and rig.status("AAPL").fits == fits
        back = await returned(rig, before)
        await rig.until(of_session(watch, back), 5)
        assert rig.status("AAPL").fits == fits + 1


async def test_a_return_that_fails_and_comes_again(tmp_path: Path) -> None:
    """Two attempts are refused, then a session comes that sends nothing and drops: no fit of
    it. The session after it brings its quotes, and exactly one fit."""
    async with surfaces(tmp_path, RETURN, start=QUIET_AT) as rig:
        market, fake = rig.api.backend.market, rig.api.fake.dxlink
        watch, _ = await ready(rig)
        await rig.api.pass_time(TURN + 1)
        fits, attempts = rig.status("AAPL").fits, fake.connect_attempts
        fake.refuse_connects = 2
        fake.silent = True
        before = market.live_since
        fake.drop()
        first = await returned(rig, before)
        assert fake.connect_attempts == attempts + 3
        await rig.api.pass_time(5)
        assert rig.status("AAPL").fits == fits
        fake.silent = False
        fake.drop()  # before its quotes came back
        await rig.until(lambda: market.live_since is not None and market.live_since > first, 60)
        back = market.live_since
        assert back is not None
        await rig.until(of_session(watch, back), 5)
        assert rig.status("AAPL").fits == fits + 1
        await rig.api.pass_time(TURN + 1)
        assert rig.status("AAPL").fits == fits + 1


async def test_a_contract_that_sends_nothing_again_holds_the_fit_a_few_looks(
    tmp_path: Path,
) -> None:
    """A contract without a market sends nothing after the return, and keeps its old value.
    The fit waits ``FILL_LOOKS`` looks, ``FILL_S`` apart, without a newly confirmed quote, and
    then takes it, counted as not live: not the rest of the turn."""
    async with surfaces(tmp_path, RETURN, start=QUIET_AT) as rig:
        fake, clock = rig.api.fake.dxlink, rig.api.clock
        watch, _ = await ready(rig)
        await rig.api.pass_time(TURN + 1)
        fits = rig.status("AAPL").fits
        u = rig.service._watched["AAPL"]
        assert u.rows is not None
        key = next(k for k in sorted(u.want_smiles) if k in u.rows.by_key)
        quiet = next(s for s in u.rows.by_key[key] if s.event == EventType.QUOTE)
        fake.no_quote.add(quiet.symbol)
        before = rig.api.backend.market.live_since
        fake.drop()
        back = await returned(rig, before)
        started = clock.monotonic()
        await rig.until(lambda: watch.latest is not None and watch.latest.at >= back, 15)
        took = clock.monotonic() - started
        # The looks are counted from the last newly confirmed quote, which comes with the
        # quotes sent again after the return; the rig looks every half second.
        assert FILL_S <= took <= FILL_LOOKS * FILL_S + 2.0
        latest = watch.latest
        assert latest is not None and latest.not_live == 1 and latest.not_live_of == {key: 1}
        assert rig.status("AAPL").fits == fits + 1


class Workers(Slow):
    """A pool of two workers whose tasks take ``seconds`` of the virtual clock. Once ``frozen``, a
    fit of a set of expirations it has fitted before gives that result again and computes
    nothing, so that the event loop holds no numerics of its own here: in the backend they run
    in a worker process."""

    def __init__(self, workers: int = 2, seconds: float = 1.0) -> None:
        super().__init__(seconds)
        self.slots = asyncio.Semaphore(workers)
        self.fits_in = 0
        """Surface fits handed to the pool and not back yet."""
        self.most_fits_in = 0
        self.waited: list[float] = []
        """For each task that is no fit: how long it waited for a worker."""
        self.frozen = False
        self.kept: dict[tuple[str, ...], Any] = {}

    async def run(self, fn: Callable[..., Any], /, *args: Any, **kwargs: Any) -> Any:
        assert self._clock is not None
        fit = fn is surface_task.fit
        if fit:
            self.fits_in += 1
            self.most_fits_in = max(self.most_fits_in, self.fits_in)
        handed = self._clock.monotonic()
        try:
            async with self.slots:
                if not fit:
                    self.waited.append(self._clock.monotonic() - handed)
                await self._clock.sleep(self.seconds)
                self.calls.append(args)
                if not fit:
                    return fn(*args, **kwargs)
                keys = tuple(i.key for i in args[0])
                if self.frozen and keys in self.kept:
                    return self.kept[keys]
                self.kept[keys] = found = fn(*args, **kwargs)
                return found
        finally:
            if fit:
                self.fits_in -= 1


async def test_every_underlying_due_at_once_leaves_a_worker_and_the_loop_free(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """PRF-05. Three underlyings are due at the same return. Their fits go to the pool one at
    a time (``[numerics] workers`` 2, less one), so a task of another service handed over at the
    return finds a worker at once; each underlying has its one fit. No step of the event loop
    holds it for 50 ms: CPU time, so that a busy machine, which takes the process off the
    processor, does not count."""
    pool = Workers(seconds=3.0)  # so that the fits of the three overlap in the pool
    # The feed sends everything again at once: by default it sends some 133 pairs a second
    # (``[subscriptions] changes_per_minute`` less the reserve), and the three would be due one
    # after the other as their last pairs came.
    at_once = QUIET + "[subscriptions]\nchanges_per_minute = 600000\n" + RETURN.removeprefix(QUIET)
    async with surfaces(tmp_path, at_once, start=QUIET_AT, pool=pool) as rig:
        market, fake = rig.api.backend.market, rig.api.fake.dxlink
        symbols = ("AAPL", "SPY", "SPX")
        watches = [(await ready(rig, symbol))[0] for symbol in symbols]
        await rig.api.pass_time(TURN + 1)
        fits = {s: rig.status(s).fits for s in symbols}
        pool.frozen, pool.most_fits_in = True, 0

        # The longest step of a task of the backend: one step is what holds the loop
        # (``backend_steps``).
        with backend_steps(monkeypatch) as steps:
            before = market.live_since
            fake.drop()
            back = await returned(rig, before)
            await rig.until(lambda: pool.fits_in > 0, 10)
            other = asyncio.create_task(pool.run(sum, [1, 2]))
            await rig.until(lambda: all(of_session(w, back)() for w in watches), 40)
            await rig.until(other.done, 10)
        assert other.result() == 3 and pool.waited == [0.0]
        assert pool.most_fits_in == 1
        assert {s: rig.status(s).fits for s in symbols} == {s: fits[s] + 1 for s in symbols}
        assert market.live_since == back
        assert steps.what and steps.longest < 0.050, (steps.longest, steps.what)


async def test_a_return_with_a_ticket_of_later_legs_shown_leaves_the_loop_free(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """PRF-05, with a ticket shown whose evaluation is the heaviest that the loop makes: a
    calendar, whose expected P/L and CVaR are summed on points of their own (about 24 ms an
    evaluation, WP-1.7R, part 1a). The market moves. At a return the surface's fit is due, the
    chain takes it, the rows are live again and the ticket is evaluated again: no step of a task
    of the backend holds the loop for 50 ms. Until WP-1.7R, part 1a, the margin's pairing could
    hold it for seconds, and what the loop does at a return had not been looked at."""
    pool = Workers(seconds=0.2)
    async with tickets(tmp_path, ASOF, more=RETURN, pool=pool) as rig:
        surface, service = rig.surface, rig.service
        market, fake = surface.api.backend.market, surface.api.fake.dxlink
        near, (strike,) = await rig.near("SPY", 20, 0)
        far, _ = await rig.near("SPY", 40, 0)
        body = Body((Leg(-1, near, strike, "call"), Leg(1, far, strike, "call")))
        made = await rig.call(service.create("SPY", body))
        view = await rig.shown(made.id)
        await rig.until(view, lambda e: number(e).value is not None)
        watch = surface.service._watched["SPY"]

        def live_again(back: datetime) -> Callable[[], bool]:
            def done() -> bool:
                fit, found = watch.latest, view.snapshot()
                fitted = fit is not None and fit.at >= back and fit.not_live == 0
                return fitted and found.at >= back and number(found).value is not None

            return done

        # A first return, so that the pool holds the fits of this set: frozen, it computes
        # nothing in the loop at the one that is measured, as a worker process would not.
        await surface.api.pass_time(TURN + 1)
        before = market.live_since
        fake.drop()
        await surface.until(live_again(await returned(surface, before)), 40)
        await surface.api.pass_time(65)  # a steady session: the refill after it goes fast
        pool.frozen = True
        evaluations = service.status().evaluations
        with backend_steps(monkeypatch) as steps:
            before = market.live_since
            fake.drop()
            await surface.until(live_again(await returned(surface, before)), 40)
            await surface.api.pass_time(5)
        assert service.status().evaluations > evaluations
        print(f"the longest step of the backend: {steps.longest * 1000:.1f} ms, {steps.what}")
        assert steps.what and steps.longest < 0.050, (steps.longest, steps.what)
        view.close()
