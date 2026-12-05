"""The surface judges its own pairs, and the chain is told of a fit (WP-1.5R, part 1).

The review of 2026-12-05 found four faults, all of them hidden by the tools of these tests: the
pool fits inside the call, every timer fires on a quarter of a second, and nothing else states a
demand while a test runs.

- A budget cut that comes after a smile was whole was not seen: the cut was looked for only
  while a set filled.
- Whether a smile became whole hung on what other consumers did: the fill was judged from the
  whole feed, and any change by anybody started the count of quiet looks anew.
- The chain learned of a new fit at its own next flush or timer.
- A date control did not rest when the list's row of its expiration was in view.

Each test gives the fault what it needs to show: a consumer of a higher class that takes the
room, a consumer that states its demand on its own timer, a pool that takes time.
"""

import asyncio
from pathlib import Path

import pytest

from s3t.broker.interface import EventType, Sub
from s3t.pricing.surface import OK
from s3t.subs.feed import Priority

from .conftest import REFRESH, SMALL, Slow, SurfaceRig, restating, surfaces
from .test_ticket_needs import number
from .test_ticket_service import QUIET_AT, condor, tickets

pytestmark = pytest.mark.anyio

Q = EventType.QUOTE


async def whole(rig: SurfaceRig, key: str, seconds: float = 30) -> None:
    watch = rig.service._watched["SPY"]
    await rig.until(lambda: watch.latest is not None and key in watch.latest.whole, seconds)


def others(rig: SurfaceRig, symbol: str, count: int) -> list[Sub]:
    """Quotes of another underlying, for a consumer that is not the surface."""
    chain = rig.api.fake.market.option_chain(symbol)
    assert chain is not None
    symbols = [
        strike[side]
        for expiration in chain["items"][0]["expirations"]
        for strike in expiration["strikes"]
        for side in ("call-streamer-symbol", "put-streamer-symbol")
    ]
    return [Sub(s, Q) for s in symbols[:count]]


# --- a cut that comes later -----------------------------------------------------------------------


async def test_a_cut_that_comes_after_a_smile_was_whole_takes_the_smile(tmp_path: Path) -> None:
    """With a budget of 70 pairs a page of a higher class took pairs of a smile that was whole:
    the smile stayed whole and was fitted without its far wing, with no reason. "Never a value
    from a smile without wings"."""
    more = SMALL + "[subscriptions]\nlimit = 100\nreserve = 0\n"
    async with surfaces(tmp_path, more) as rig:
        feed = rig.api.backend.feed
        watch = rig.service.watch("SPY")
        key = (await rig.keys("SPY", 30))[6]
        watch.ask(smiles=[key])
        await whole(rig, key)
        assert watch.why(key) is None and rig.status("SPY").whole == 1
        asked = rig.status("SPY").pairs
        assert 40 < asked < 90
        told: list[int] = []
        watch.listen(lambda: told.append(1))

        # A consumer of a higher class takes the room but for 10 pairs of the smile.
        first = feed.consumer("positions", Priority.POSITIONS)
        first.set(others(rig, "AAPL", 100 - asked + 10))
        await rig.api.pass_time(0.1)  # the feed's gathering time, and no timer of the surface
        why = watch.why(key)
        assert why is not None and "the subscription budget cuts its quotes" in why
        assert f"({asked - 2 - 10} of {asked - 2} are granted)" in why
        assert rig.status("SPY").whole == 0 and told  # and who reads it is told
        # No fit from now on calls it whole, whatever else states its demand meanwhile.
        scroll = asyncio.ensure_future(
            restating(feed, rig.api.clock, others(rig, "SPX", 5), width=2)
        )
        try:
            fits = watch.latest.number if watch.latest else 0
            await rig.api.pass_time(12)
            fit = await rig.on_demand(watch)
            assert fit.number > fits and key not in fit.whole
            assert "the subscription budget cuts its quotes" in (watch.why(key) or "")
        finally:
            scroll.cancel()
            await asyncio.gather(scroll, return_exceptions=True)

        # The cut ends. The market state dropped the values of the cut pairs: the smile waits
        # for them again, and is whole when they have come, not before.
        first.set([])
        await rig.api.pass_time(0.1)
        why = watch.why(key)
        assert why is not None and "are still coming" in why, why
        await rig.until(lambda: watch.why(key) is None, 10)
        fit = watch.latest
        assert fit is not None and key in fit.whole and fit.values == asked - 2
        watch.release()


# --- a fill that other pages cannot delay ---------------------------------------------------------


async def silent_contract(rig: SurfaceRig, key: str) -> str:
    """A contract of the core of an expiration that never sends a quote."""
    chain = await rig.api.backend.instruments.chain("SPY")
    root, day = key.split(":")
    e = next(
        x for x in chain.expirations if x.root == root and x.expiration_date.isoformat() == day
    )
    spot = rig.api.fake.dxlink.ticks.price("SPY", rig.api.backend.market.now())
    assert spot is not None
    at = min(range(len(e.strikes)), key=lambda i: abs(e.strikes[i] - spot))
    stream = e.call_streams[at + 3]
    assert stream is not None
    rig.api.fake.dxlink.no_quote.add(stream)
    return stream


async def time_to_whole(rig: SurfaceRig, key: str, limit: float) -> float:
    watch = rig.service.watch("SPY")
    started = rig.api.clock.monotonic()
    watch.ask(smiles=[key])
    state = rig.service._watched["SPY"]
    for _ in range(int(limit / 0.25)):
        if state.latest is not None and key in state.latest.whole:
            return rig.api.clock.monotonic() - started
        await rig.api.pass_time(0.25)
    return float("inf")


async def test_a_smile_with_a_silent_contract_is_whole_whatever_other_pages_do(
    tmp_path: Path,
) -> None:
    """One contract without a quote: readable after 8.5 s alone, and not after 90 s beside a
    page that scrolled, because every change of anybody's demand started the count of quiet
    looks anew."""
    async with surfaces(tmp_path) as rig:
        key = (await rig.keys("SPY", 30))[6]
        await silent_contract(rig, key)
        alone = await time_to_whole(rig, key, 30)
        assert 6.0 <= alone <= 10.0, alone  # three looks, two seconds apart, after the last value
    (tmp_path / "beside").mkdir()
    async with surfaces(tmp_path / "beside") as rig:
        key = (await rig.keys("SPY", 30))[6]
        silent = await silent_contract(rig, key)
        feed = rig.api.backend.feed
        scroll = asyncio.ensure_future(restating(feed, rig.api.clock, others(rig, "AAPL", 400)))
        sweep = feed.consumer("sweep", Priority.BACKGROUND)
        sweep.set(others(rig, "SPX", 4000))  # tens of seconds of pending changes
        try:
            await rig.api.pass_time(1)
            assert feed.status().pending > 0
            beside = await time_to_whole(rig, key, 40)
            assert feed.status().pending > 0 or feed.status().changing  # it was busy all along
        finally:
            scroll.cancel()
            await asyncio.gather(scroll, return_exceptions=True)
        assert beside <= alone + 3.0, (alone, beside)
        fit = rig.service._watched["SPY"].latest
        assert fit is not None
        s = fit.surface.slice(key)
        assert s is not None and s.status == OK
        assert rig.api.backend.market.received(Q, [silent]) == [None]


# --- the rest of a date with the list's row in view -----------------------------------------------


async def test_a_date_that_moves_over_listed_rows_asks_nothing_of_the_broker(
    tmp_path: Path,
) -> None:
    """271 changes for a date moved across 16 positions in 4 s, with the list's rows in view:
    an expiration whose row had its values counted as rested for good, so its smile's pairs were
    asked at once when the date control passed it."""
    async with surfaces(tmp_path) as rig:
        watch = rig.service.watch("SPY")
        keys = (await rig.keys("SPY"))[2:18]
        watch.ask(rows=keys)  # the list's rows, plainly: they are in view
        await rig.filled(watch)
        fake = rig.api.fake.dxlink
        changes, fits = fake.accepted_changes, len(rig.pool.calls)
        for key in keys:  # the date control: one expiration in use at a time, resting
            watch.ask(rows=keys, smiles=[key], resting=[key])
            await rig.api.pass_time(0.25)
        assert fake.accepted_changes == changes, fake.accepted_changes - changes
        # And no fit for a row that only got its own pairs back.
        assert len(rig.pool.calls) - fits <= 2, len(rig.pool.calls) - fits
        # Where it stops, the smile is asked after the rest and comes.
        last = keys[-1]
        await rig.until(lambda: watch.why(last) is None, 15)
        assert fake.accepted_changes > changes
        watch.release()


# --- a new fit told to the chain ------------------------------------------------------------------


@pytest.mark.parametrize("start", [None, QUIET_AT], ids=["moving", "closed"])
async def test_a_ticket_has_its_number_when_the_fit_is_back(tmp_path: Path, start) -> None:
    """The first whole smile reached a ticket 1.5 s after its fit on a moving market and 4.6 s
    on a closed one: the chain took a fit at its next flush or timer. The pool takes 0.13 s
    here, as a worker does. And between the fit and the chain's taking of it, the chain must
    not give the slice of the fit before under the permission of the new one."""
    pool = Slow()
    kwargs = {} if start is None else {"start": start}
    async with tickets(tmp_path, pool=pool, **kwargs) as rig:
        key, body = await condor(rig)
        ticket = await rig.call(rig.service.create("SPY", body))
        opening = asyncio.ensure_future(rig.service.open(ticket.id))
        while not opening.done():
            await rig.surface.api.pass_time(0.05)
        view = opening.result()
        book = rig.surface.api.backend.chain._books["SPY"]
        chain_view = book.views[0]
        clock = rig.surface.api.clock
        fitted_at = None
        for _ in range(600):
            watch = book.watch
            latest = None if watch is None else watch.latest
            pricing = chain_view.pricing(key)
            if pricing is not None and pricing.smile is not None:
                # A smile is given: it is the one of a fit in which the expiration was whole.
                assert latest is not None and key in latest.whole
                assert pricing.smile.fitted > 12, pricing.smile.fitted
            if latest is not None and key in latest.whole and fitted_at is None:
                fitted_at = clock.monotonic()
            found = view._shown.evaluation
            if found is not None and number(found).value is not None:
                break
            await rig.surface.api.pass_time(0.05)
        assert fitted_at is not None
        waited = clock.monotonic() - fitted_at
        assert waited <= 0.05, waited
        view.close()


async def test_a_view_is_told_when_a_cut_takes_its_smile(tmp_path: Path) -> None:
    """News that is no fit: the reason of a smile changed. The chain marks the expiration, so
    that a ticket is evaluated and says why it has no number."""
    more = SMALL + "[subscriptions]\nlimit = 110\nreserve = 0\n"
    async with tickets(tmp_path, more=more) as rig:
        key, body = await condor(rig)
        ticket = await rig.call(rig.service.create("SPY", body))
        view = await rig.shown(ticket.id)
        await rig.until(view, lambda e: number(e).value is not None)
        feed = rig.surface.api.backend.feed
        room = 110 - feed.status().granted
        first = feed.consumer("positions", Priority.POSITIONS)
        first.set(others(rig.surface, "AAPL", room + 10))
        await rig.surface.api.pass_time(0.3)
        pop = number(view.snapshot())
        assert pop.value is None and "the subscription budget cuts its quotes" in (pop.reason or "")
        view.close()


# --- a closed market: the fit by its age ----------------------------------------------------------


async def test_on_a_closed_market_the_fit_is_made_again_by_its_age(tmp_path: Path) -> None:
    """No quote changes on a closed market, so no fit was made after the first, for days. A fit
    is read with its IV kept and the time of now: Friday's fit on Sunday gave a short put that
    expires on Monday a POP of 96.9 where its quotes price 85.9 (the review of 2026-12-05).
    Decided the same day: the time has moved, so the same quotes are fitted again."""
    more = SMALL + "max_age_s = 20.0\n"
    async with surfaces(tmp_path, more, start=QUIET_AT) as rig:
        watch = rig.service.watch("SPY")
        key = (await rig.keys("SPY", 30))[6]
        watch.ask(smiles=[key])
        await whole(rig, key)
        await rig.api.pass_time(10)
        first, before = watch.latest, rig.status("SPY")
        assert first is not None
        await rig.api.pass_time(60)
        latest, status = watch.latest, rig.status("SPY")
        assert latest is not None and status.fits >= before.fits + 2, (before.fits, status.fits)
        assert status.skipped > before.skipped  # the looks between two of them are skipped
        age = (rig.api.backend.market.now() - latest.at).total_seconds()
        assert age <= 20.0 + 2 * REFRESH, age
        # The same quotes: the same distribution at the settlement, whenever they are fitted.
        old, new = first.surface.slice(key), latest.surface.slice(key)
        assert old is not None and new is not None and new.tau < old.tau
        was, now = old.marginal(), new.marginal()
        assert was is not None and now is not None
        for share in (0.95, 0.98, 1.0, 1.02):
            price = share * new.forward
            assert float(now.prob_below(price)) == pytest.approx(
                float(was.prob_below(price)), abs=2e-3
            )
        watch.release()
