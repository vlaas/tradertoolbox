"""The surface service on the fake broker (WP-1.1, part 2): the watches, the subscriptions it
chooses, the fits on the timer and on demand, and what a fit says of its inputs. For SPY (an ETF
with dividends), SPX (an index with three option roots) and AAPL (a stock with a dividend inside
its nearest expirations).

Since 2026-12-03 (WP-1.4D, part 2) a watch says which expirations it needs: the rows it shows
and the smiles in use. Most tests here take ``rig.asking``, a watch that uses every expiration
within so many days and shows the rows of the others; the tests of the needs themselves are at
the end.

The fits run in place here (``conftest.InPlace``). ``tests/api/test_health.py`` has the one test
through real worker processes.
"""

import asyncio
import copy
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from s3t.analysis.surface import FILL_S, RETRY_S, ROW_STRIKES, SurfaceUnavailable
from s3t.broker.fake import market as synthetic
from s3t.broker.interface import EventType, Sub
from s3t.pricing import parity
from s3t.pricing.surface import NO_FIT, OK, SPARSE, SSVI, SVI, SliceInput, Warm
from s3t.subs.feed import Priority
from s3t.system.pool import PoolBroken

from .conftest import QUIET, REFRESH, SMALL, SurfaceRig, surfaces

pytestmark = pytest.mark.anyio

TODAY = date(2026, 11, 20)
DAYS_90 = TODAY + timedelta(days=90)


def day_of(key: str) -> date:
    return date.fromisoformat(key.split(":")[1])


# --- the three underlyings: every expiration in use, and those within 90 days --------------------


ROW = 2 * ROW_STRIKES
"""The pairs of an expiration of which the row is shown."""


async def test_with_every_expiration_in_use_each_has_its_wings_and_its_own_smile(
    tmp_path: Path,
) -> None:
    """What every watch asked from 2026-12-01 to 2026-12-03 (``max_dte = 1100``), and what a
    recording tool asks now, with the put side that reaches further since 2026-12-04 (1,980 to
    2,000 pairs before it)."""
    async with surfaces(tmp_path, QUIET) as rig:
        watch = await rig.asking("SPY")
        fit = await rig.filled(watch)
        status = rig.status("SPY")
        assert status.expirations == 28 and status.slices == {OK: 28}
        assert (status.rows, status.smiles, status.helpers, status.whole) == (0, 28, 0, 28)
        assert 2370 <= status.pairs <= 2400 and fit.values == status.pairs - 2
        assert all((s.status, s.model) == (OK, SVI) for s in fit.surface.slices)
        assert fit.whole == frozenset(fit.expirations)


async def test_spy_the_set_is_chosen_in_steps_and_the_surface_is_the_markets(
    tmp_path: Path,
) -> None:
    async with surfaces(tmp_path, QUIET) as rig:
        watch = await rig.asking("SPY", 90)
        assert watch.latest is None and watch.problem is None

        # First the spot: the quote and the trade of the underlying.
        await rig.until(lambda: rig.use() is not None and rig.use().wanted > 0)  # type: ignore[union-attr]
        use = rig.use()
        assert use is not None and (use.wanted, use.priority) == (2, Priority.VIEWS)

        # Then the strikes around it: 6 each side, calls and puts, of the 17 expirations in
        # use, and 5 of each of the 11 others, whose row is shown.
        await rig.until(lambda: rig.status("SPY").pairs > 2)
        status = rig.status("SPY")
        assert status.expirations == 28 and status.pairs >= 2 + 17 * 24 + 11 * ROW
        assert (status.rows, status.smiles) == (11, 17) and status.filling

        # Then the wings, which need the at-the-money IV of a first fit of the expiration.
        await rig.until(lambda: watch.latest is not None)
        fit = await rig.filled(watch)
        status = rig.status("SPY")
        # Of the synthetic chain, which lists 10% each way densely. (The count of the wing
        # strikes hangs on the price at the moment they are chosen: a few either way.)
        assert 1480 <= status.pairs <= 1510 and status.pairs > 2 + 17 * 24 + 11 * ROW
        assert fit.values == status.pairs - 2 and fit.not_live == 0
        assert rig.use().granted == status.pairs  # type: ignore[union-attr]
        assert status.slices == {OK: 17, SPARSE: 11} and status.problem is None
        assert status.whole == 17 and len(fit.whole) == 17
        assert (status.loose, status.at_limit) == (0, 0)  # nothing is a point from its quotes
        assert status.loop_ms_max > 0 and status.last_fit_at == fit.at

        assert fit.underlying == "SPY" and fit.number == status.fits
        assert abs(fit.spot - rig.api.fake.dxlink.ticks.price("SPY", fit.at)) < 0.02  # type: ignore[operator]
        assert [s.key for s in fit.surface.slices] == list(fit.expirations)
        for s in fit.surface.slices:
            expiry = fit.expirations[s.key]
            assert (expiry.key, expiry.root, expiry.expiration_date) == (
                s.key,
                "SPY",
                day_of(s.key),
            )
            # Priced to the close, not to the 16:15 the broker states.
            assert expiry.settles_at.astimezone(synthetic.NY).hour in (16, 13)
            assert expiry.settles_at.astimezone(synthetic.NY).minute == 0
            assert s.forward_source == parity.PARITY
            market = rig.market_forward("SPY", "SPY", s.key, fit.at)
            assert s.forward == pytest.approx(market, rel=1e-4)
            vol = rig.api.fake.market.atm_vol(0.14, day_of(s.key))
            assert s.atm_iv == pytest.approx(vol, abs=0.004)
            if day_of(s.key) <= DAYS_90:  # in use: its wings are subscribed
                assert (s.status, s.model) == (OK, SVI) and s.fitted >= 15
                assert s.butterfly is not None and s.butterfly.ok
                assert s.key in fit.whole and watch.why(s.key) is None
            else:  # its row: five strikes, a forward and an at-the-money IV, and no smile
                assert (s.status, s.model, s.quotes) == (SPARSE, None, ROW_STRIKES)
                assert s.key not in fit.whole
                assert "is not in use" in (watch.why(s.key) or "")
        # The dividends that the forwards imply are the schedule's.
        spanning = [
            s for s in fit.surface.slices if s.parity is not None and s.parity.div_flag is not None
        ]
        assert len(spanning) > 15 and not any(s.parity.div_flag for s in spanning)  # type: ignore[union-attr]


async def test_spx_an_index_has_no_dividends_and_a_slice_per_root(tmp_path: Path) -> None:
    async with surfaces(tmp_path, QUIET) as rig:
        rig.api.fake.dxlink.index_without_quote = True  # its spot is the last trade
        watch = await rig.asking("SPX", 90)
        fit = await rig.filled(watch)
        status = rig.status("SPX")
        assert status.expirations == 41 and 1885 <= status.pairs <= 1925
        assert status.slices == {OK: 19, SPARSE: 22}
        assert abs(fit.spot - rig.api.fake.dxlink.ticks.price("SPX", fit.at)) < 0.02  # type: ignore[operator]

        keys = list(fit.expirations)
        # SPX (AM) and SPXW (PM) of one date are two slices, the morning one first.
        assert keys.index("SPX:2026-12-18") + 1 == keys.index("SPXW:2026-12-18")
        am, pm = fit.expirations["SPX:2026-12-18"], fit.expirations["SPXW:2026-12-18"]
        assert pm.settles_at - am.settles_at == timedelta(hours=6, minutes=30)
        # What settled at this morning's open is no slice; today's afternoon expiration is one.
        assert "SPX:2026-11-20" not in keys and "SPXO:2026-11-20" not in keys
        assert keys[0] == "SPXW:2026-11-20"

        for s in fit.surface.slices:
            assert s.forward_source == parity.PARITY
            root = s.key.split(":")[0]
            market = rig.market_forward("SPX", root, s.key, fit.at)
            assert s.forward == pytest.approx(market, rel=1e-4)
            assert s.parity is not None and s.parity.div_flag is None  # no schedule
            near = day_of(s.key) <= DAYS_90
            assert s.status == (OK if near else SPARSE)
        # The broker was not asked for the metrics of an index: it states no dividend.
        paths = [r.path for r in rig.api.fake.rest.requests]
        assert any("option-chains" in p for p in paths)
        assert not any("market-metrics" in p for p in paths)


async def test_aapl_a_dividend_inside_the_nearest_expirations(tmp_path: Path) -> None:
    async with surfaces(tmp_path, QUIET) as rig:
        watch = await rig.asking("AAPL", 90)
        fit = await rig.filled(watch)
        status = rig.status("AAPL")
        assert status.expirations == 21 and 444 <= status.pairs <= 458
        ex_date = TODAY + timedelta(days=11)  # the last one 80 days ago, and 91 days on
        amount = 1.04 / 4
        for s in fit.surface.slices:
            assert s.forward_source == parity.PARITY and s.parity is not None
            market = rig.market_forward("AAPL", "AAPL", s.key, fit.at)
            assert s.forward == pytest.approx(market, rel=2e-4)
            assert s.forward_model == pytest.approx(market, rel=2e-4)
            if day_of(s.key) < ex_date:
                assert s.parity.div_flag is None and abs(s.parity.div_implied) < 0.03
            elif day_of(s.key) < ex_date + timedelta(days=91):
                # One dividend before it, and the forward implies it within a few cents.
                assert s.parity.div_implied == pytest.approx(amount, abs=0.03)
        inputs: list[SliceInput] = rig.pool.calls[-1][0]
        assert all(i.pv_div > 0.25 for i in inputs if day_of(i.key) >= ex_date)
        assert all(i.pv_div == 0 for i in inputs if day_of(i.key) < ex_date)
        assert not any(i.exdiv_near for i in inputs)  # 7 sessions away


async def test_in_the_money_calls_are_left_out_near_an_ex_date(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """PRC-05: within 5 sessions before an ex-date that the expiration spans."""
    sooner = replace(synthetic.UNDERLYINGS["AAPL"], dividend_days_ago=88)  # ex in 3 days
    monkeypatch.setitem(synthetic.UNDERLYINGS, "AAPL", sooner)
    async with surfaces(tmp_path) as rig:
        watch = await rig.asking("AAPL", 30)
        fit = await rig.filled(watch)
        ex_date = TODAY + timedelta(days=3)
        inputs: list[SliceInput] = rig.pool.calls[-1][0]
        assert [i.exdiv_near for i in inputs] == [day_of(i.key) >= ex_date for i in inputs]
        assert sum(i.exdiv_near for i in inputs) == len(inputs) - 1  # all but today's
        spanning = fit.surface.slices[1]
        assert spanning.parity is not None and spanning.forward_source == parity.PARITY
        assert 3 <= spanning.parity.offered <= 6  # the strikes at and above the money only


async def test_an_adjusted_root_is_left_out_and_counted(tmp_path: Path) -> None:
    """Its contracts deliver something else than the underlying, so parity on the underlying's
    price does not hold for them. The mark is the broker's chain type."""
    async with surfaces(tmp_path) as rig:
        doc = rig.api.fake.market.option_chain("AAPL")
        assert doc is not None
        adjusted = copy.deepcopy(doc["items"][0])
        adjusted.update(
            {
                "root-symbol": "AAPL1",
                "option-chain-type": "Non-standard",
                "shares-per-contract": 150,
            }
        )
        doc["items"].append(adjusted)
        chain = await rig.api.backend.instruments.chain("AAPL")
        assert chain.roots() == ("AAPL", "AAPL1") and len(chain.of_root("AAPL1")) == 21

        watch = await rig.asking("AAPL", 30)
        fit = await rig.filled(watch)
        status = rig.status("AAPL")
        assert (status.expirations, status.left_out) == (21, 21)
        assert {expiry.root for expiry in fit.expirations.values()} == {"AAPL"}
        assert len(fit.surface.slices) == 21
        assert rig.use().wanted == fit.values + 2  # type: ignore[union-attr]


async def test_nothing_is_left_out_of_the_synthetic_chains(tmp_path: Path) -> None:
    async with surfaces(tmp_path) as rig:
        watch = await rig.asking("SPX", 30)
        await rig.until(lambda: watch.latest is not None)
        # What settled this morning is over, not left out.
        assert rig.status("SPX").left_out == 0


# --- when it fits ---------------------------------------------------------------------------------


async def test_a_fit_on_the_timer_and_none_when_nothing_changed(tmp_path: Path) -> None:
    async with surfaces(tmp_path) as rig:
        watch = await rig.asking("AAPL", 30)
        first = await rig.filled(watch)
        await rig.api.pass_time(REFRESH + 1)  # the timer: the quotes move every second
        second = watch.latest
        assert second is not None and second.number == first.number + 1
        assert (second.at - first.at).total_seconds() == pytest.approx(REFRESH, abs=FILL_S + 1)
        assert second.surface is not first.surface

        rig.api.fake.dxlink.silent = True  # the market says nothing more
        await rig.api.pass_time(REFRESH + 1)  # what came before the silence
        latest, skipped = watch.latest, rig.status("AAPL").skipped
        assert latest is not None
        await rig.api.pass_time(3 * REFRESH)
        assert watch.latest is latest and rig.status("AAPL").skipped == skipped + 3

        # On demand it fits at once, whatever has changed, and warm from the fit before.
        asked = await rig.on_demand(watch)
        assert asked.number == latest.number + 1 and asked.at > latest.at
        # (A row that followed the money just before the silence waits for two quotes.)
        assert abs(asked.values - latest.values) <= 4
        assert rig.pool.calls[0][1] is None
        warm = rig.pool.calls[-1][1]
        assert isinstance(warm, Warm) and warm.shape == latest.surface.shape
        assert set(warm.x) == {s.key for s in latest.surface.slices if s.status == OK}
        assert len(warm.x) >= 4


async def test_next_waits_for_the_fit_after_the_one_it_was_given(tmp_path: Path) -> None:
    async with surfaces(tmp_path) as rig:
        watch = await rig.asking("AAPL", 30)
        waiting = asyncio.create_task(watch.next())
        fit = await rig.filled(watch)
        assert waiting.done() and waiting.result().number == 1
        assert (await watch.next(0)) is fit  # there already
        coming = asyncio.create_task(watch.next())
        await rig.api.clock.settle()
        assert not coming.done()
        await rig.api.pass_time(REFRESH + 1)
        assert coming.done() and coming.result().number == fit.number + 1


async def test_values_that_the_session_has_not_confirmed_are_used_and_counted(
    tmp_path: Path,
) -> None:
    async with surfaces(tmp_path) as rig:
        watch = await rig.asking("AAPL", 30)
        before = await rig.filled(watch)
        assert before.not_live == 0
        rig.api.fake.dxlink.drop()
        await rig.api.clock.settle()
        assert rig.api.backend.market.live_since is None
        during = await rig.on_demand(watch)
        assert during.not_live == during.values == before.values
        statuses = [s.status for s in during.surface.slices]
        assert statuses == [s.status for s in before.surface.slices] and OK in statuses
        assert rig.status("AAPL").not_live == during.values
        # The new session brings every value again.
        await rig.until(lambda: rig.api.backend.market.live_since is not None)
        await rig.api.pass_time(15)
        assert (await rig.on_demand(watch)).not_live == 0


async def test_no_slice_after_its_settlement_instant(tmp_path: Path) -> None:
    """AAPL's options are quoted until 16:15 and settle at 16:00."""
    start = datetime(2026, 11, 20, 20, 59, 0, tzinfo=UTC)  # 15:59 in New York
    async with surfaces(tmp_path, SMALL, start=start) as rig:
        watch = await rig.asking("AAPL", 30)
        await rig.until(lambda: watch.latest is not None)
        today = "AAPL:2026-11-20"
        early = watch.latest
        assert early is not None and today in early.expirations
        assert early.surface.slices[0].key == today and early.surface.slices[0].tau < 1e-5
        pairs = rig.status("AAPL").pairs
        await rig.until(
            lambda: rig.api.backend.broker.data_time() > early.expirations[today].settles_at
        )
        late = await rig.on_demand(watch)
        assert today not in late.expirations and late.surface.slice(today) is None
        assert len(late.surface.slices) == len(early.surface.slices) - 1
        # Its pairs are asked for no longer.
        assert rig.status("AAPL").expirations == len(late.surface.slices)
        assert rig.status("AAPL").pairs < pairs


async def test_the_documents_are_read_again_when_the_day_of_the_data_changes(
    tmp_path: Path,
) -> None:
    async with surfaces(tmp_path) as rig:
        watch = await rig.asking("AAPL", 30)
        fit = await rig.filled(watch)
        state = rig.service._watched["AAPL"]
        assert state.day == TODAY
        state.day = TODAY - timedelta(days=1)  # as if the fits had begun the day before
        chosen, rows, read = dict(state.choices), state.rows, state.exps
        await rig.api.pass_time(REFRESH + 1)
        # A row follows the money strike by strike; the strikes of a smile are kept.
        assert state.day == TODAY and set(state.choices) == set(chosen)
        assert {k: c for k, c in state.choices.items() if not c.row} == {
            k: c for k, c in chosen.items() if not c.row
        }
        # The expirations are the new reading's, and the rows were made from them.
        assert state.exps is not read and state.rows is not rows and state.rows is not None
        assert {id(x) for x, _, _ in state.rows.spans} == {id(x) for x in state.exps}
        assert watch.latest is not None and watch.latest.number == fit.number + 1
        assert rig.use().wanted == fit.values + 2  # type: ignore[union-attr]


async def test_a_chain_that_changed_at_the_broker_is_read_again_within_its_age(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """WP-1.3R: not only when the day of the data changes."""
    async with surfaces(tmp_path, SMALL + "[instruments]\nchain_max_age_s = 60.0\n") as rig:
        watch = await rig.asking("AAPL", 30)
        await rig.filled(watch)
        state = rig.service._watched["AAPL"]
        read = state.exps
        # Over its age, and nothing changed at the broker: the reading stays.
        await rig.api.pass_time(70)
        assert state.exps is read

        chain = await rig.api.backend.instruments.chain("AAPL")
        gone = state.exps[-1]
        listed = replace(
            chain,
            expirations=tuple(e for e in chain.expirations if e is not gone.expiration),
        )

        async def changed(underlying: str) -> object:
            return listed

        monkeypatch.setattr(rig.api.backend.broker, "option_chain", changed)
        await rig.api.pass_time(70)
        assert state.exps is not read and len(state.exps) == len(read) - 1
        assert gone.key not in {x.key for x in state.exps}
        assert state.rows is not None
        assert {id(x) for x, _, _ in state.rows.spans} == {id(x) for x in state.exps}


# --- watches --------------------------------------------------------------------------------------


async def test_two_watches_share_one_surface_and_the_last_release_ends_everything(
    tmp_path: Path,
) -> None:
    async with surfaces(tmp_path) as rig:
        market = rig.api.backend.market
        one, two = await rig.asking("AAPL", 30), await rig.asking("AAPL", 30)
        assert rig.status("AAPL").watchers == 2 and len(rig.service.status().watched) == 1
        fit = await rig.filled(one)
        assert two.latest is fit
        assert [t.name for t in market._takers] == ["surface"]

        one.release()
        one.release()  # once is enough
        assert rig.status("AAPL").watchers == 1
        with pytest.raises(SurfaceUnavailable, match="released"):
            await one.next()
        with pytest.raises(SurfaceUnavailable, match="released"):
            await one.fit()
        await rig.api.pass_time(REFRESH + 1)
        assert two.latest is not None and two.latest.number > fit.number

        two.release()
        await rig.api.pass_time(1)
        assert rig.service.status().watched == () and rig.use() is None
        assert market._takers == []
        assert not [t for t in asyncio.all_tasks() if t.get_name().startswith("surface")]
        calls = len(rig.pool.calls)
        await rig.api.pass_time(3 * REFRESH)
        assert len(rig.pool.calls) == calls
        # The values of its pairs are gone from the market state with the grant.
        assert market.status().values[EventType.QUOTE] == 0

        # A new watch begins anew.
        again = await rig.asking("AAPL", 30)
        assert again.latest is None
        calls = len(rig.pool.calls)
        await rig.until(lambda: again.latest is not None)
        assert again.latest is not None and again.latest.number <= 2  # its fits count anew
        assert rig.pool.calls[calls][1] is None  # no warm start from the watch before


async def test_a_set_is_not_filled_while_the_feed_still_sends_its_pairs(tmp_path: Path) -> None:
    """The manager sends 150 pairs a second, in the order of the demand: with three underlyings
    at once the pairs of the last wait for those of the first. Its set fills when they came, not
    when nothing came for a while.

    Until 2026-12-08 the test read the feed's whole pending at the fill, and found it 0. With the
    pacer's exact 150 a second (it had lost 0.01 s a chunk to rounding: the backend session,
    second half) the fill of SPY is seen half a second later, when the pairs that the first fits
    ask (the wings) are pending already: 592 of them, none of its set's (a probe of that day). So
    it reads what its name says: none of the set's own pairs waits to be sent."""
    async with surfaces(tmp_path) as rig:
        names = ("SPY", "SPX", "AAPL")
        watches = {name: await rig.asking(name, 30) for name in names}
        filled: dict[str, tuple[int, int, int]] = {}

        def all_filled() -> bool:
            for name in names:
                status, fit = rig.status(name), watches[name].latest
                if name not in filled and fit is not None and not status.filling:
                    watched, demand = rig.service._watched[name], rig.service._demand
                    assert watched.rows is not None and demand is not None
                    mine = {sub for subs in watched.rows.by_key.values() for sub in subs}
                    unsent = len(mine & demand.own().unsent)
                    present = sum(watched.present.values())
                    filled[name] = (status.pairs - 2, present, unsent)
            return len(filled) == len(names)

        await rig.until(all_filled, 180)
        for name in names:
            pairs, present, unsent = filled[name]
            assert (present, unsent) == (pairs, 0), name
        await rig.api.pass_time(2)
        for name in names:
            fit = await rig.on_demand(watches[name])
            assert fit.values == rig.status(name).pairs - 2, name
            assert {s.forward_source for s in fit.surface.slices} == {parity.PARITY}, name
            assert fit.surface.slices[2].status == OK, name


async def test_the_demand_is_spots_cores_rows_then_wings_and_a_short_budget_cuts_wings(
    tmp_path: Path,
) -> None:
    """SUB-03: the consumer states the most important pair first. A smile whose wings the
    budget cuts is not whole: no smile is read from it, and the reason says so (WP-1.4D)."""
    cores, rows = (12 + 5) * 24, (16 + 16) * ROW
    budget = 4 + cores + rows + 60  # both spots, every core, every row, and 60 pairs of wings
    more = SMALL + f"[subscriptions]\nlimit = {budget + 100}\nreserve = 100\n"
    async with surfaces(tmp_path, more) as rig:
        spy, aapl = await rig.asking("SPY", 30), await rig.asking("AAPL", 30)
        await rig.until(lambda: rig.use() is not None and rig.use().wanted > budget)  # type: ignore[union-attr]
        await rig.api.pass_time(20)
        fit, etf = await rig.on_demand(aapl), await rig.on_demand(spy)
        states = [rig.service._watched[name] for name in ("SPY", "AAPL")]
        spots = [sub for u in states for sub in u.spot_subs]
        core = [sub for u in states for sub in u.rows.core]  # type: ignore[union-attr]
        shown = [sub for u in states for sub in u.rows.rows]  # type: ignore[union-attr]
        wings = [sub for u in states for sub in u.rows.wings]  # type: ignore[union-attr]
        stated = rig.api.backend.feed._consumers["surface"].subs  # type: ignore[attr-defined]
        assert list(stated) == spots + core + shown + wings
        assert spots[:2] == [Sub("SPY", EventType.QUOTE), Sub("SPY", EventType.TRADE)]
        assert (len(core), len(shown)) == (cores, rows) and len(wings) > 200

        use = rig.use()
        assert use is not None and use.wanted == len(stated) and use.granted == budget
        granted = set(rig.api.backend.feed.granted())
        assert granted == set(stated[:budget])  # the 60 nearest pairs of SPY's wings
        # AAPL has its cores and its rows and no wing at all: every slice has its forward.
        assert not granted & set(states[1].rows.wings)  # type: ignore[union-attr]
        assert {s.forward_source for s in fit.surface.slices} == {parity.PARITY}
        # Today's expiration alone is whole: three deviations of some hours lie inside its
        # core, so it has no wing strike to lose.
        assert fit.whole == {"AAPL:2026-11-20"} and rig.status("AAPL").whole == 1
        near = fit.surface.slices[1].key
        why = aapl.why(near)
        assert why is not None and "the subscription budget cuts its quotes" in why
        # SPY: a near expiration has its wings and its smile; one that lost them has none.
        month = [s for s in etf.surface.slices if day_of(s.key) <= TODAY + timedelta(days=30)]
        assert month[1].key in etf.whole and spy.why(month[1].key) is None
        assert month[-1].key not in etf.whole
        assert "the subscription budget cuts its quotes" in (spy.why(month[-1].key) or "")


# --- what goes wrong ------------------------------------------------------------------------------


@pytest.mark.parametrize("symbol", ["NOPE", "/ES"])
async def test_a_symbol_without_a_surface_has_a_problem(tmp_path: Path, symbol: str) -> None:
    """A futures product is not fitted yet (the plan, section 8)."""
    async with surfaces(tmp_path) as rig:
        watch = rig.service.watch(symbol)
        waiting = asyncio.create_task(watch.next())
        await rig.api.pass_time(3)
        assert watch.problem == "the broker knows no stock, ETF or index of this symbol"
        assert rig.status(symbol).problem == watch.problem and watch.latest is None
        with pytest.raises(SurfaceUnavailable, match="knows no stock"):
            await waiting
        with pytest.raises(SurfaceUnavailable, match="knows no stock"):
            await watch.fit()
        assert rig.use() is None  # nothing is asked of the feed for it
        watch.release()
        assert rig.service.status().watched == ()


async def test_a_broker_that_cannot_be_asked_is_asked_again(tmp_path: Path) -> None:
    async with surfaces(tmp_path) as rig:
        rig.api.fake.rest.disconnect(5)  # as many as the client tries
        watch = rig.service.watch("AAPL")
        await rig.until(lambda: watch.problem is not None)
        assert watch.problem == "the broker could not be asked; it is tried again"
        assert rig.status("AAPL").pairs == 0
        await rig.api.pass_time(RETRY_S + 1)
        assert watch.problem is None
        watch.ask(smiles=await rig.keys("AAPL", 30))
        fit = await rig.filled(watch)
        assert fit.surface.slices[1].status == OK


@pytest.mark.parametrize("error", [RuntimeError("boom"), PoolBroken("a worker ended")])
async def test_a_fit_that_fails_is_counted_and_the_last_surface_stays(
    tmp_path: Path, error: Exception, caplog: pytest.LogCaptureFixture
) -> None:
    async with surfaces(tmp_path) as rig:
        watch = await rig.asking("AAPL", 30)
        good = await rig.filled(watch)
        rig.pool.error = error
        with pytest.raises(SurfaceUnavailable, match=f"the fit failed .{type(error).__name__}"):
            await rig.on_demand(watch)
        status = rig.status("AAPL")
        assert status.failures == 1 and status.fits == good.number
        assert status.problem == f"the fit failed ({type(error).__name__})"
        assert watch.latest is good and status.last_fit_at == good.at
        assert f"surface: AAPL: the fit failed ({type(error).__name__})" in caplog.text
        await rig.api.pass_time(REFRESH + 1)  # the timer's fit fails too
        assert rig.status("AAPL").failures == 2 and watch.latest is good

        rig.pool.error = None
        after = await rig.on_demand(watch)
        assert after.number == good.number + 3 and watch.problem is None
        assert rig.status("AAPL").fits == good.number + 1


async def test_a_fit_on_demand_before_there_are_quotes_waits_for_them(tmp_path: Path) -> None:
    async with surfaces(tmp_path) as rig:
        watch = await rig.asking("AAPL", 30)
        asked = asyncio.create_task(watch.fit())
        await rig.api.clock.settle()
        assert not asked.done()
        await rig.until(asked.done)
        fit = asked.result()
        assert fit.number == 1 and fit.values > 0
        assert NO_FIT not in {s.status for s in fit.surface.slices[:3]}


async def test_closing_the_service_ends_its_watches(tmp_path: Path) -> None:
    async with surfaces(tmp_path) as rig:
        watch = await rig.asking("AAPL", 30)
        await rig.filled(watch)
        await rig.service.aclose()
        await rig.api.pass_time(1)
        assert rig.service.status().watched == () and rig.use() is None
        with pytest.raises(SurfaceUnavailable):
            await watch.next()
        with pytest.raises(RuntimeError, match="closed"):
            rig.service.watch("SPY")
        watch.release()  # after the end it does nothing


async def test_the_bound_on_a_smiles_distance_is_a_setting_that_reaches_the_fit(
    tmp_path: Path,
) -> None:
    """The review of 2026-11-28: nothing read a slice's RMSE, and nothing of [surface] reached
    the fit. With a bound of 0.25 % of the at-the-money IV the synthetic market has smiles to
    mark: its nearest expiration is 0.1 points from its quotes, which are rounded to the tick.
    The bound is a share of the at-the-money IV since 2026-12-01 (WP-1.4)."""
    async with surfaces(tmp_path, SMALL + "max_rmse_share = 0.0025\n") as rig:
        watch = await rig.asking("SPY", 30)
        fit = await rig.filled(watch)
        settings = rig.pool.calls[-1][2]
        assert settings is not None and settings.max_rmse_share == 0.0025
        loose = [s for s in fit.surface.slices if s.loose]
        tight = [s for s in fit.surface.slices if not s.loose and s.model is not None]
        assert len(loose) >= 1 and len(tight) >= 10
        assert all(s.rmse > 0.0025 * s.atm_iv for s in loose)
        assert all(s.rmse <= 0.0025 * s.atm_iv for s in tight)
        assert all(s.status == OK for s in loose)  # the status says nothing of it
        status = rig.status("SPY")
        assert status.loose == len(loose) and status.at_limit == 0
        watch.release()


# --- an underlying that was left (WP-1.4D, part 1) ------------------------------------------------
#
# The feed holds the pairs that the surface lets go for its hold (SUB-04). A return costs no
# subscription change only when all of them are asked for at once; chosen again in steps, the
# wings are asked for seconds later. So the service keeps the set and the last fit for the hold.


async def test_a_watch_taken_again_within_the_hold_has_its_set_and_its_last_fit(
    tmp_path: Path,
) -> None:
    async with surfaces(tmp_path) as rig:
        feed = rig.api.backend.feed
        first = await rig.asking("AAPL", 30)
        fit = await rig.filled(first)
        stated = list(feed._consumers["surface"].subs)  # type: ignore[attr-defined]
        calls = len(rig.pool.calls)
        first.release()
        await rig.api.pass_time(10)
        status = rig.service.status()
        # Nothing of it runs or asks: it is kept as data.
        assert status.watched == () and status.kept == ("AAPL",) and rig.use() is None
        assert not [t for t in asyncio.all_tasks() if t.get_name().startswith("surface")]
        assert len(rig.pool.calls) == calls

        again = await rig.asking("AAPL", 30)
        assert again.latest is fit  # from the start, with its own time of the data
        assert rig.service.status().kept == ()
        # The whole set with the watch, not the spot first and the rest in steps.
        assert list(feed._consumers["surface"].subs) == stated  # type: ignore[attr-defined]
        await rig.api.pass_time(0.1)
        # The whole set with the watch, not the spot first and the rest in steps.
        assert list(feed._consumers["surface"].subs) == stated  # type: ignore[attr-defined]
        assert feed.status().released.taken_again == len(stated)
        # The watch that was released stays released.
        with pytest.raises(SurfaceUnavailable, match="released"):
            await first.next()
        # Its first look fits again, warm, whatever moved in between.
        await rig.until(lambda: again.latest is not fit, 10)
        assert again.latest is not None and again.latest.number > fit.number
        assert rig.pool.calls[-1][1] is not None  # the warm start of the fit that was kept
        again.release()


async def test_after_the_hold_a_watch_starts_anew(tmp_path: Path) -> None:
    async with surfaces(tmp_path) as rig:
        first = await rig.asking("AAPL", 30)
        await rig.filled(first)
        first.release()
        await rig.api.pass_time(16)
        assert rig.service.status().kept == ()
        again = await rig.asking("AAPL", 30)
        assert again.latest is None and rig.status("AAPL").fits == 0
        await rig.until(lambda: again.latest is not None)
        assert again.latest is not None and again.latest.number <= 2  # its fits count anew
        again.release()


async def test_without_a_hold_nothing_of_a_left_underlying_is_kept(tmp_path: Path) -> None:
    async with surfaces(tmp_path, "[subscriptions]\nhold_s = 0.0\n" + SMALL) as rig:
        first = await rig.asking("AAPL", 30)
        await rig.filled(first)
        first.release()
        assert rig.service.status().kept == ()
        again = await rig.asking("AAPL", 30)
        assert again.latest is None
        again.release()


# --- the demand follows the need (WP-1.4D, part 2) ------------------------------------------------
#
# A watch says which rows it shows and which expirations are in use. An expiration in neither
# asks nothing. A row gives a forward and no smile. A smile is read only when it is whole, and it
# is the same whichever other expirations are asked.


def demand_of(rig: SurfaceRig) -> tuple[Sub, ...]:
    return rig.api.backend.feed._consumers["surface"].subs  # type: ignore[attr-defined]


async def test_a_watch_that_says_nothing_asks_the_price_and_nothing_else(tmp_path: Path) -> None:
    async with surfaces(tmp_path) as rig:
        watch = rig.service.watch("SPY")
        await rig.api.pass_time(20)
        status = rig.status("SPY")
        assert (status.pairs, status.expirations, status.fits) == (2, 0, 0)
        assert list(demand_of(rig)) == [Sub("SPY", EventType.QUOTE), Sub("SPY", EventType.TRADE)]
        assert watch.latest is None and watch.problem is None
        key = (await rig.keys("SPY", 30))[3]
        assert watch.why(key) == f"{key} is not in use: the quotes of its smile are not asked"
        watch.release()


async def test_a_row_asks_five_strikes_and_gives_a_forward_and_no_smile(tmp_path: Path) -> None:
    async with surfaces(tmp_path) as rig:
        watch = rig.service.watch("SPX")
        keys = (await rig.keys("SPX", 60))[3:6]
        watch.ask(rows=keys)
        fit = await rig.filled(watch)
        status = rig.status("SPX")
        assert (status.expirations, status.rows, status.smiles) == (3, 3, 0)
        assert status.pairs == 2 + 3 * ROW and fit.values == 3 * ROW
        assert [s.key for s in fit.surface.slices] == keys and fit.whole == frozenset()
        for s in fit.surface.slices:
            root = s.key.split(":")[0]
            # An index has no forward but from parity: five pairs give it.
            assert s.forward_source == parity.PARITY
            market = rig.market_forward("SPX", root, s.key, fit.at)
            assert s.forward == pytest.approx(market, rel=1e-4)
            assert s.model is None and s.quotes == ROW_STRIKES
            assert 0.08 < s.atm_iv < 0.3  # of the quote nearest the money
            assert "is not in use" in (watch.why(s.key) or "")
        watch.release()


async def test_a_smile_is_read_when_it_is_whole_and_says_why_until_then(tmp_path: Path) -> None:
    async with surfaces(tmp_path) as rig:
        watch = rig.service.watch("SPY")
        key = (await rig.keys("SPY", 30))[6]
        await rig.until(lambda: rig.use() is not None and rig.use().granted == 2)  # type: ignore[union-attr]
        await rig.api.pass_time(1)  # the price is there
        started = rig.api.backend.market.now()
        watch.ask(smiles=[key])
        # At once: its core, around the price. The wings wait for its own at-the-money IV.
        assert rig.status("SPY").pairs == 2 + 24
        assert watch.why(key) == (
            f"the quotes of the smile of {key} are still coming: its wings wait for its "
            "at-the-money IV"
        )
        seen: list[str] = []
        for _ in range(40):
            why = watch.why(key)
            if why is None:
                break
            if why not in seen:
                seen.append(why)
            await rig.api.pass_time(0.25)
        took = (rig.api.backend.market.now() - started).total_seconds()
        fit = watch.latest
        assert fit is not None and watch.why(key) is None and key in fit.whole
        s = fit.surface.slice(key)
        assert s is not None and (s.status, s.model) == (OK, SVI) and s.fitted > 12
        assert any("are still coming (" in why for why in seen)
        # It waits for its quotes, not for a timer of two seconds a step. The synthetic market
        # sends once a second, so each of the two steps waits for its next tick.
        assert took <= 3.0, took
        status = rig.status("SPY")
        assert (status.smiles, status.whole, status.rows) == (1, 1, 0)
        assert status.pairs == 2 + rig.service._watched["SPY"].choices[key].pairs > 2 + 24
        watch.release()


async def test_an_expiration_whose_row_was_shown_gets_its_wings_at_once(tmp_path: Path) -> None:
    """Its row has given it an at-the-money IV: nothing is chosen in steps."""
    async with surfaces(tmp_path) as rig:
        watch = rig.service.watch("SPY")
        key = (await rig.keys("SPY", 30))[6]
        watch.ask(rows=[key])
        await rig.filled(watch)
        assert rig.status("SPY").pairs == 2 + ROW
        watch.ask(rows=[key], smiles=[key])
        pairs = rig.status("SPY").pairs
        assert pairs > 2 + 24 + 10  # the core and the wings, in the statement that asked for it
        await rig.until(lambda: watch.why(key) is None, 5)
        assert rig.status("SPY").pairs == pairs
        watch.release()


async def test_the_strikes_of_a_smile_do_not_depend_on_what_else_is_asked(tmp_path: Path) -> None:
    """The reach of the wings comes from the expiration's own at-the-money IV. Until 2026-12-03
    a slice without one took that of the slice nearest in time, so the strikes of one expiration
    hung on which others had a fit."""
    chosen = []
    for others in (False, True):
        directory = tmp_path / str(others)
        directory.mkdir()
        async with surfaces(directory) as rig:
            watch = rig.service.watch("SPY")
            keys = await rig.keys("SPY", 60)
            key = keys[6]
            if others:
                watch.ask(smiles=keys[:4], rows=keys[8:])
                await rig.api.pass_time(12)
                watch.ask(smiles=[*keys[:4], key], rows=keys[8:])
            else:
                await rig.api.pass_time(12)
                watch.ask(smiles=[key])
            await rig.until(lambda: watch.why(key) is None, 30)  # noqa: B023
            choice = rig.service._watched["SPY"].choices[key]
            chosen.append((choice.core, choice.puts, choice.calls))
            watch.release()
    assert chosen[0] == chosen[1]


async def test_a_smile_without_an_own_fit_asks_its_neighbours_for_its_shape(tmp_path: Path) -> None:
    """One of AAPL's nearest expirations has too few strikes within its reach for an own fit.
    Its two nearest neighbours are asked with their wings; the shape is theirs alone."""
    async with surfaces(tmp_path, QUIET) as rig:
        watch = rig.service.watch("AAPL")
        keys = await rig.keys("AAPL", 60)
        watch.ask(smiles=keys)
        fit = await rig.filled(watch)
        sparse = [s.key for s in fit.surface.slices if s.status != OK]
        assert sparse, "the synthetic chain has an expiration without an own fit"
        watch.release()
        await rig.api.pass_time(20)  # beyond the hold: nothing of it is kept

        key = sparse[-1]
        watch = rig.service.watch("AAPL")
        watch.ask(smiles=[key])
        await rig.until(lambda: watch.why(key) is None, 60)
        fit = watch.latest
        assert fit is not None
        s = fit.surface.slice(key)
        assert s is not None and (s.status, s.model) == (SPARSE, SSVI) and s.shape is not None
        state = rig.service._watched["AAPL"]
        helpers = state.families[key]
        assert len(helpers) == 2 and set(helpers) <= set(keys)
        status = rig.status("AAPL")
        assert (status.smiles, status.helpers, status.whole) == (1, 2, 3)
        # The fit was handed the expiration's helpers, and the shape is of those alone.
        families = rig.pool.calls[-1][3]
        assert families == {key: helpers}
        # Its helpers go with it.
        watch.ask(smiles=[])
        assert rig.status("AAPL").pairs == 2
        watch.release()


async def test_without_helpers_such_a_smile_is_not_read(tmp_path: Path) -> None:
    async with surfaces(tmp_path, QUIET + "[surface]\nmost_helpers = 0\n") as rig:
        watch = rig.service.watch("AAPL")
        key = "AAPL:2026-11-20"  # today's: some hours to go
        watch.ask(smiles=[key])
        fit = await rig.filled(watch)
        await rig.until(lambda: "too few" in (watch.why(key) or ""), 10)
        fit = watch.latest
        assert fit is not None
        s = fit.surface.slice(key)
        assert s is not None and s.status == SPARSE and s.model is None
        assert rig.status("AAPL").helpers == 0
        assert watch.why(key) == f"no smile of {key}: too few of its quotes can be fitted"
        watch.release()


async def test_a_smile_that_comes_back_within_the_hold_has_its_strikes_at_once(
    tmp_path: Path,
) -> None:
    """A ticket closed and opened again while a window of the underlying stays: the strikes of
    its expiration are kept for the hold, and the feed still holds their pairs."""
    async with surfaces(tmp_path) as rig:
        feed = rig.api.backend.feed
        watch = rig.service.watch("SPY")
        keys = await rig.keys("SPY", 30)
        row, key = keys[2], keys[6]
        watch.ask(rows=[row], smiles=[key])
        await rig.until(lambda: watch.why(key) is None, 30)
        before = list(demand_of(rig))
        changes = rig.api.fake.dxlink.accepted_changes

        watch.ask(rows=[row])
        await rig.api.pass_time(8)
        assert rig.status("SPY").pairs == 2 + ROW
        assert feed.status().released.pairs == len(before) - 2 - ROW

        watch.ask(rows=[row], smiles=[key])
        assert set(demand_of(rig)) == set(before)  # core and wings in one statement
        await rig.until(lambda: watch.why(key) is None, 3)
        assert rig.api.fake.dxlink.accepted_changes == changes

        # After the hold the strikes are chosen anew, from the at-the-money IV of its row
        # if it has one, else the core first.
        watch.ask(rows=[row])
        await rig.api.pass_time(16)
        # What was kept is dropped where the set is chosen: at an ask, and at a look, of which
        # the next is a turn of the timer away at most. (Until 2026-12-15 the ask began the
        # turn anew, so a look came at the very end of the hold.)
        await rig.until(lambda: rig.service._watched["SPY"].kept == {}, REFRESH)
        watch.release()


async def test_the_pairs_of_an_expiration_that_follows_a_control_rest(tmp_path: Path) -> None:
    """Rows that a scroll passes are asked of the feed and not of the broker: they rest for a
    second. One that stays is asked, and its pairs are not marked again when the row follows
    the money."""
    async with surfaces(tmp_path) as rig:
        feed = rig.api.backend.feed
        watch = rig.service.watch("SPY")
        keys = await rig.keys("SPY")
        await rig.until(lambda: rig.use() is not None and rig.use().granted == 2)  # type: ignore[union-attr]
        await rig.api.pass_time(1)
        shown: list[str] = []
        for n in range(0, 20, 4):  # a scroll over 20 rows, 4 in view at a time
            shown = keys[n : n + 4]
            watch.ask(rows=shown, resting=shown)
            await rig.api.pass_time(0.3)
            assert feed.status().resting == 4 * ROW and rig.use().granted == 2  # type: ignore[union-attr]
        assert rig.api.fake.dxlink.accepted_changes == 2
        await rig.api.pass_time(1.0)
        assert feed.status().resting == 0 and rig.use().granted == 2 + 4 * ROW  # type: ignore[union-attr]
        await rig.filled(watch)
        # Once its values have come, a row is not marked: the strikes it gets when the money
        # moves are asked at once.
        state = rig.service._watched["SPY"]
        state.settled.clear()  # as after such a move
        rig.service._state_demand()
        demand = feed._consumers["surface"]  # type: ignore[attr-defined]
        assert demand.since == {}
        # A row that a plain watch asks for too does not rest.
        other = rig.service.watch("SPY")
        other.ask(rows=keys[20:22])
        watch.ask(rows=[*shown, *keys[20:24]], resting=[*shown, *keys[20:24]])
        await rig.api.pass_time(0.1)
        assert feed.status().resting == 2 * ROW
        other.release()
        watch.release()
