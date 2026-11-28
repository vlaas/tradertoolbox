"""The ticket service on the fake broker and a virtual clock (WP-1.3): stored tickets with their
source (STO-05), the evaluation of a ticket that is shown from the chain's own values, the grid
(PRC-09), save and load (WB-09), the selection (API-07).

What a ticket is and the arithmetic of its figures are tested without a backend in
test_ticket.py; here they meet the chain, the surface and the state file."""

import asyncio
import math
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from s3t.analysis.chain import ExpirationInfo, Row, Side, Window
from s3t.analysis.ticket import (
    Body,
    Evaluation,
    GridRequest,
    Leg,
    NotValued,
    TicketInvalid,
)
from s3t.analysis.tickets import (
    Selection,
    TicketConflict,
    TicketService,
    TicketUnknown,
    TicketView,
)
from s3t.store.settings import get_setting

from .conftest import NY, SMALL, SurfaceRig, surfaces

pytestmark = pytest.mark.anyio

QUIET_AT = datetime(2026, 11, 20, 22, 0, tzinfo=UTC)
"""Friday 17:00 in New York: the synthetic market does not move outside the regular session."""


@dataclass
class TicketRig:
    surface: SurfaceRig

    @property
    def service(self) -> TicketService:
        return self.surface.api.backend.tickets

    def today(self) -> date:
        return self.surface.api.backend.market.now().astimezone(NY).date()

    async def call(self, work: Any) -> Any:
        """Await something that reads from the broker or waits on the clock."""
        task = asyncio.ensure_future(work)
        await self.surface.until(task.done)
        return task.result()

    async def expiration(self, symbol: str, days: int, root: str | None = None) -> Any:
        """The first expiration at least ``days`` days ahead."""
        chain = await self.call(self.surface.api.backend.instruments.chain(symbol))
        today = self.today()
        return next(
            e
            for e in chain.expirations
            if (e.expiration_date - today).days >= days and (root is None or e.root == root)
        )

    async def near(self, symbol: str, days: int, *offsets: int, root: str | None = None):
        """The key of an expiration and its strikes at these steps from the money."""
        e = await self.expiration(symbol, days, root)
        spot = self.surface.api.fake.dxlink.ticks.price(
            symbol, self.surface.api.backend.market.now()
        )
        assert spot is not None
        at = min(range(len(e.strikes)), key=lambda i: abs(e.strikes[i] - spot))
        key = f"{e.root}:{e.expiration_date.isoformat()}"
        return key, [e.strikes[at + offset] for offset in offsets]

    async def shown(self, ticket_id: str) -> TicketView:
        """A hold on a ticket, once it has its first evaluation."""
        view = await self.call(self.service.open(ticket_id))
        assert await self.call(view.ready())
        return view

    async def until(
        self, view: TicketView, done: Callable[[Evaluation], bool], seconds: float = 90
    ) -> Evaluation:
        """Let time pass until the ticket's evaluation makes ``done`` true."""
        for _ in range(int(seconds * 2)):
            found = view.snapshot()
            if done(found):
                return found
            await self.surface.api.pass_time(0.5)
        raise AssertionError("it did not come in time")

    async def valued(self, view: TicketView) -> Evaluation:
        """An evaluation in which every leg has its mid and an own IV, and the payoff is there."""
        return await self.until(
            view,
            lambda e: (
                e.payoff is not None
                and all(m.leg.stock or (m.iv_source == "own" and m.mid == m.mid) for m in e.legs)
            ),
        )


@asynccontextmanager
async def tickets(tmp_path: Path, start: datetime = QUIET_AT) -> AsyncIterator[TicketRig]:
    async with surfaces(tmp_path, SMALL, start=start) as surface:
        yield TicketRig(surface)


async def condor(rig: TicketRig, symbol: str = "SPY") -> tuple[str, Body]:
    key, (p1, p2, c1, c2) = await rig.near(symbol, 20, -6, -4, 4, 6)
    body = Body(
        (
            Leg(1, key, p1, "put"),
            Leg(-1, key, p2, "put"),
            Leg(-1, key, c1, "call"),
            Leg(1, key, c2, "call"),
        )
    )
    return key, body


# ---------------------------------------------------------------------- stored tickets (STO-05)


async def test_a_ticket_is_stored_and_addressed_by_its_id(tmp_path: Path) -> None:
    async with tickets(tmp_path) as rig:
        service = rig.service
        made = await service.create("SPY")
        assert len(made.id) == 12 and made.revision == 1 and made.body == Body()
        assert await service.get(made.id) == made
        key, body = await condor(rig)
        changed = await service.replace(made.id, 1, body)
        assert changed.revision == 2 and changed.body == body and changed.id == made.id
        assert changed.created_at == made.created_at and changed.updated_at >= made.updated_at
        assert await service.get(made.id) == changed
        other = await service.create("AAPL", Body((Leg(100),)))
        assert [t.id for t in await service.working("SPY")] == [made.id]
        assert [t.id for t in await service.working("AAPL")] == [other.id]
        await service.delete(other.id)
        with pytest.raises(TicketUnknown, match="no such ticket"):
            await service.get(other.id)
        with pytest.raises(TicketUnknown):
            await service.delete(other.id)
        with pytest.raises(TicketUnknown):
            await service.replace("0" * 12, 1, Body())


async def test_an_edit_names_the_revision_it_was_made_from(tmp_path: Path) -> None:
    """Two windows edit one ticket: the second one is refused and nothing is overwritten."""
    async with tickets(tmp_path) as rig:
        service = rig.service
        made = await service.create("SPY")
        first = await service.replace(made.id, 1, Body((Leg(100),)))
        with pytest.raises(TicketConflict) as refused:
            await service.replace(made.id, 1, Body((Leg(-100),)))
        assert refused.value.current == 2
        assert await service.get(made.id) == first


async def test_what_is_no_ticket_is_not_stored(tmp_path: Path) -> None:
    async with tickets(tmp_path) as rig:
        service = rig.service
        with pytest.raises(TicketInvalid, match="symbol"):
            await service.create("")
        with pytest.raises(TicketInvalid, match="symbol"):
            await service.create(" SPY")
        made = await service.create("SPY")
        with pytest.raises(TicketInvalid, match="not zero"):
            await service.replace(made.id, 1, Body((Leg(0),)))
        assert (await service.get(made.id)).revision == 1


async def test_a_ticket_of_another_source_is_refused_with_the_reason(tmp_path: Path) -> None:
    """Decided 2026-11-28: every stored ticket has the mark of its data's source."""
    async with tickets(tmp_path) as rig:
        backend = rig.surface.api.backend
        live = TicketService(
            backend.config.ticket,
            source="live",
            store=backend.store,
            chain=backend.chain,
            market=backend.market,
            instruments=backend.instruments,
            most_windows=8,
        )
        real = await live.create("SPY", Body((Leg(100),)))
        synthetic = await rig.service.create("SPY", Body((Leg(100),)))
        with pytest.raises(TicketUnknown, match="live broker's data; the backend runs on fake"):
            await rig.service.get(real.id)
        with pytest.raises(TicketUnknown, match="fake broker's data"):
            await live.replace(synthetic.id, 1, Body())
        assert [t.id for t in await rig.service.working("SPY")] == [synthetic.id]
        assert [t.id for t in await live.working("SPY")] == [real.id]
        # The selection is kept per source too.
        await rig.service.select(None, synthetic.id)
        assert await live.selection() == Selection(None, None)
        await live.aclose()


# ---------------------------------------------------------------------- a ticket that is shown


async def test_a_shown_ticket_has_the_values_of_the_chain(tmp_path: Path) -> None:
    async with tickets(tmp_path) as rig:
        key, body = await condor(rig)
        made = await rig.service.create("SPY", body)
        view = await rig.shown(made.id)
        found = await rig.valued(view)
        assert found.ticket == made and found.strategy == "Iron condor"
        assert found.generated_name.startswith("Iron condor SPY ")
        spot = rig.surface.api.fake.dxlink.ticks.price("SPY", QUIET_AT)
        assert found.spot == pytest.approx(spot, abs=0.02) and found.spot_source == "quote"

        # The same contracts in a view of the chain: quote, IV and Greeks are the chain's.
        windows = [Window(key, leg.strike, leg.strike) for leg in body.legs]
        chain = rig.surface.api.backend.chain.open("SPY", windows)
        await rig.call(chain.ready())
        rows = {r.strike: r for r in chain.snapshot().rows}
        for mark in found.legs:
            assert mark.leg.strike is not None
            row = rows[mark.leg.strike]
            side = row.call if mark.leg.right == "call" else row.put
            assert side is not None and mark.symbol == side.symbol
            assert (mark.bid, mark.ask, mark.iv) == (side.bid, side.ask, side.iv)
            assert (mark.delta, mark.gamma, mark.theta, mark.vega) == (
                side.delta,
                side.gamma,
                side.theta,
                side.vega,
            )
            assert mark.iv_source == "own" and mark.greeks_source == "own" and not mark.stale
            assert mark.multiplier == 100.0 and mark.mid == (side.bid + side.ask) / 2
        chain.close()

        # The totals follow from the legs.
        t = found.totals
        mids = [m.mid for m in found.legs]
        assert t.mid == pytest.approx(mids[1] + mids[2] - mids[0] - mids[3])
        assert t.natural < t.mid and (t.units, t.per) == (1, 100.0) and not t.limit_entered
        assert t.pnl == pytest.approx(0.0, abs=1e-9)
        assert t.delta == pytest.approx(
            sum(100 * m.leg.quantity * m.delta for m in found.legs), abs=1e-9
        )
        p = found.payoff
        assert p is not None and p.exact and p.horizon == key
        strikes = [leg.strike or math.nan for leg in body.legs]
        width = max(strikes[1] - strikes[0], strikes[3] - strikes[2])
        assert p.max_profit == pytest.approx(100 * t.mid)
        assert p.max_loss == pytest.approx(100 * (t.mid - width))
        assert p.breakevens == pytest.approx((strikes[1] - t.mid, strikes[2] + t.mid))
        assert found.margin.requirement == pytest.approx(100 * width)
        assert found.margin.effect == pytest.approx(100 * (width - t.mid))
        assert found.european_formula  # SPY's options are American (PRC-10)
        view.close()


async def test_an_edit_reaches_every_window_that_shows_the_ticket(tmp_path: Path) -> None:
    async with tickets(tmp_path) as rig:
        key, body = await condor(rig)
        made = await rig.service.create("SPY", body)
        one, two = await rig.shown(made.id), await rig.shown(made.id)
        await rig.valued(one)
        two.snapshot()
        assert rig.service.status().shown == 1 and rig.service.status().subscribers == 2

        # A change of quantities: the same views of the chain, a new evaluation for both.
        twice = Body(tuple(Leg(2 * leg.quantity, *leg.contract) for leg in body.legs))  # type: ignore[misc]
        changed = await rig.service.replace(made.id, 1, twice)
        for view in (one, two):
            found = await rig.call(view.next())
            assert found.ticket == changed and found.totals.units == 2

        # A leg of another strike: the ticket has its values soon after.
        _, (far,) = await rig.near("SPY", 20, -9)
        more = Body((*twice.legs, Leg(-1, key, far, "put")), limit=1.0)
        await rig.service.replace(made.id, 2, more)
        found = await rig.until(one, lambda e: e.ticket.revision == 3 and e.payoff is not None)
        assert found.legs[-1].leg.strike == far and found.legs[-1].mid == found.legs[-1].mid
        assert found.totals.limit == 1.0 and found.totals.limit_entered
        assert found.strategy == "Custom, 5 legs"
        two.close()
        assert rig.service.status().shown == 1
        one.close()
        assert rig.service.status().shown == 0


async def test_a_ticket_moves_with_the_market(tmp_path: Path) -> None:
    start = datetime(2026, 11, 20, 15, 0, tzinfo=UTC)  # 10:00 in New York
    async with tickets(tmp_path, start) as rig:
        _, body = await condor(rig)
        made = await rig.service.create("SPY", body)
        view = await rig.shown(made.id)
        first = await rig.valued(view)
        later = await rig.until(view, lambda e: e.spot != first.spot and e.payoff is not None)
        assert later.at > first.at and later.ticket == first.ticket
        assert [m.mid for m in later.legs] != [m.mid for m in first.legs]
        view.close()


async def test_stock_and_a_held_leg(tmp_path: Path) -> None:
    """WB-13 to WB-15 on AAPL: held shares with their purchase price, and a call sold on them."""
    async with tickets(tmp_path) as rig:
        key, (strike,) = await rig.near("AAPL", 20, 3)
        spot = rig.surface.api.fake.dxlink.ticks.price("AAPL", QUIET_AT)
        assert spot is not None
        cost = round(spot - 10.0, 2)
        body = Body((Leg(100, held=True, cost=cost), Leg(-1, key, strike, "call")))
        made = await rig.service.create("AAPL", body)
        view = await rig.shown(made.id)
        found = await rig.valued(view)
        shares, call = found.legs
        assert shares.leg.stock and shares.mid == pytest.approx(spot, abs=0.05)
        assert shares.bid <= shares.mid <= shares.ask and shares.delta == 1.0
        assert shares.entry == cost and shares.symbol == "AAPL" and shares.multiplier == 1.0
        t = found.totals
        assert t.mid == pytest.approx(call.mid) and (t.units, t.per) == (1, 100.0)
        assert t.pnl == pytest.approx(100 * (shares.mid - cost))
        assert t.delta == pytest.approx(100 - 100 * call.delta)
        assert found.strategy == "Covered call"
        p = found.payoff
        assert p is not None and p.breakevens == pytest.approx((cost - call.mid,))
        assert p.max_profit == pytest.approx(100 * (strike - cost + call.mid))
        # From now: the shares count from today's price.
        await rig.service.replace(made.id, 1, Body(body.legs, basis="now"))
        now = await rig.until(view, lambda e: e.ticket.revision == 2)
        assert now.legs[0].entry == now.legs[0].mid and now.totals.pnl == pytest.approx(0.0)
        view.close()


async def test_a_calendar_on_an_index(tmp_path: Path) -> None:
    """Two expirations of SPX: the figures at the first expiry are the model's (PRC-08), and
    an index option is European (PRC-10)."""
    async with tickets(tmp_path) as rig:
        near_key, (strike,) = await rig.near("SPX", 14, 0, root="SPXW")
        far = await rig.expiration("SPX", 40, "SPXW")
        far_key = f"{far.root}:{far.expiration_date.isoformat()}"
        assert strike in far.strikes
        body = Body((Leg(-1, near_key, strike, "call"), Leg(1, far_key, strike, "call")))
        made = await rig.service.create("SPX", body)
        view = await rig.shown(made.id)
        found = await rig.valued(view)
        p = found.payoff
        assert p is not None and not p.exact and p.horizon == near_key
        assert p.horizon_at is not None and len(p.breakevens) == 2
        assert p.breakevens[0] < strike < p.breakevens[1]
        assert not p.profit_unlimited and not p.loss_unlimited
        assert found.strategy == "Calendar spread" and not found.european_formula
        assert found.totals.mid < 0  # a debit
        assert found.margin.requirement == 0.0
        view.close()


async def test_a_leg_without_data_is_said(tmp_path: Path) -> None:
    async with tickets(tmp_path) as rig:
        key, (strike,) = await rig.near("SPY", 20, 0)
        gone = "SPY:2020-01-17"
        body = Body((Leg(-1, key, strike + 0.123, "call"), Leg(1, gone, strike, "call")))
        made = await rig.service.create("SPY", body)
        view = await rig.shown(made.id)
        found = view.snapshot()
        assert found.legs[0].note == "this contract is not listed"
        assert found.legs[1].note == "no open expiration of this key"
        assert found.payoff is None and math.isnan(found.totals.mid)
        assert any("no open expiration SPY:2020-01-17" in n for n in found.notes)
        unknown = await rig.service.create("NOSUCH", Body((Leg(100),)))
        other = await rig.shown(unknown.id)
        assert math.isnan(other.snapshot().spot)
        assert any("NOSUCH" in n for n in other.snapshot().notes)
        view.close()
        other.close()


def test_a_leg_without_an_own_iv_takes_the_smile_of_the_surface() -> None:
    """Deep in the money the inversion fails; the surface's smile at the strike serves, marked."""
    nan = math.nan
    side = Side("C", 30.0, 30.4, 1, 1, None, False, nan, nan, nan, nan, nan, "none", 0.0, 0.0)
    info = SimpleNamespace(multiplier=100.0, note=None)
    key = "SPY:2026-12-18"
    leg = Leg(1, key, 70.0, "call")
    rows = {(key, 70.0): Row(0, 70.0, nan, side, None)}
    smile = SimpleNamespace(marginal=lambda: SimpleNamespace(iv=lambda strike: 0.31))
    infos: dict[str, ExpirationInfo] = {key: info}  # type: ignore[dict-item]
    found = TicketService._option_quote(leg, rows, infos, {key: smile})
    assert found is not None and (found.iv, found.iv_source) == (0.31, "surface")
    assert found.greeks_source == "none"
    none = TicketService._option_quote(leg, rows, infos, {})
    assert none is not None and math.isnan(none.iv) and none.iv_source == "none"
    flat = TicketService._option_quote(
        leg, rows, infos, {key: SimpleNamespace(marginal=lambda: None)}
    )
    assert flat is not None and flat.iv_source == "none"


async def test_a_deleted_ticket_ends_its_views(tmp_path: Path) -> None:
    async with tickets(tmp_path) as rig:
        made = await rig.service.create("SPY", Body((Leg(100),)))
        view = await rig.shown(made.id)
        view.snapshot()
        waiting = asyncio.ensure_future(view.next())
        await rig.service.select(None, made.id)
        await rig.service.delete(made.id)
        with pytest.raises(TicketUnknown, match="deleted"):
            await rig.call(waiting)
        assert await rig.service.selection() == Selection("SPY", None)
        view.close()
        assert rig.service.status().shown == 0


async def test_without_a_window_the_service_does_nothing(tmp_path: Path) -> None:
    async with tickets(tmp_path) as rig:
        backend = rig.surface.api.backend
        _, body = await condor(rig)
        made = await rig.service.create("SPY", body)
        feed = backend.feed
        assert not backend.chain.status().underlyings
        view = await rig.shown(made.id)
        assert backend.chain.status().underlyings[0].views == 1
        assert "chain" in feed._consumers  # type: ignore[attr-defined]
        view.close()
        assert rig.service.status().shown == 0
        # The chain keeps the quotes for its grace period, then nothing is left.
        await rig.surface.until(lambda: not backend.chain.status().underlyings, 120)
        assert "chain" not in feed._consumers  # type: ignore[attr-defined]


# ---------------------------------------------------------------------- the grid (PRC-09)


async def test_the_grid_of_a_shown_ticket(tmp_path: Path) -> None:
    async with tickets(tmp_path) as rig:
        key, body = await condor(rig)
        made = await rig.service.create("SPY", body)
        view = await rig.shown(made.id)
        found = await rig.valued(view)
        spot = found.spot
        request = GridRequest(low=spot * 0.8, high=spot * 1.2, prices=200, dates=60)
        made_grid = await rig.service.grid(made.id, request)
        assert len(made_grid.values) == 60 and len(made_grid.values[0]) == 200
        assert made_grid.horizon == key and made_grid.instants[0] == found.at
        assert made_grid.instants[-1] == found.payoff.horizon_at  # type: ignore[union-attr]
        p = found.payoff
        assert p is not None
        assert max(made_grid.values[-1]) == pytest.approx(p.max_profit, abs=1e-6)
        assert min(made_grid.values[-1]) == pytest.approx(p.max_loss, abs=1e-6)
        # Today at today's price each contract is worth its mid: the P/L is nothing.
        here = await rig.service.grid(made.id, GridRequest(spot, spot + 1.0, 2, 1))
        assert here.values[0][0] == pytest.approx(0.0, abs=0.02)
        # A higher IV costs the seller of the condor.
        up = await rig.service.grid(made.id, GridRequest(spot, spot + 1.0, 2, 1, shift=2.0))
        assert up.values[0][0] < here.values[0][0] - 1.0
        with pytest.raises(TicketInvalid, match="prices"):
            await rig.service.grid(made.id, GridRequest(spot, spot + 1.0, 401, 1))
        # 4 legs by 300 prices by 100 dates are the bound of 120,000 values; 400 prices are over.
        assert len((await rig.service.grid(made.id, GridRequest(1.0, 2.0, 300, 100))).values) == 100
        with pytest.raises(TicketInvalid, match="at most 120,000 values"):
            await rig.service.grid(made.id, GridRequest(1.0, 2.0, 400, 100))
        status = rig.service.status()
        assert status.grids == 4 and status.grid_ms_max is not None and status.evaluations >= 1
        assert rig.service.grid_timings[0][0] == 4 * 60 * 200
        view.close()


async def test_a_grid_of_a_ticket_that_nobody_shows_waits_for_its_values(tmp_path: Path) -> None:
    async with tickets(tmp_path) as rig:
        _, body = await condor(rig)
        made = await rig.service.create("SPY", body)
        spot = rig.surface.api.fake.dxlink.ticks.price("SPY", QUIET_AT)
        assert spot is not None
        # The first values come within the wait; their IV may not: then it is said.
        try:
            found = await rig.call(rig.service.grid(made.id, GridRequest(spot - 20, spot + 20)))
        except NotValued as e:
            assert "no IV" in str(e) or "no forward" in str(e) or "no price" in str(e)
        else:
            assert len(found.values) == 60
        assert rig.service.status().shown == 0


# ---------------------------------------------------------------------- save and load (WB-09)


async def test_save_load_and_list(tmp_path: Path) -> None:
    async with tickets(tmp_path) as rig:
        service = rig.service
        key, body = await condor(rig)
        made = await service.create("SPY", body)
        view = await rig.shown(made.id)
        found = await rig.valued(view)

        saved = await rig.call(service.save(made.id))
        assert saved.name == found.generated_name and saved.body == body
        assert saved.underlying == "SPY" and len(saved.id) == 12
        context = saved.snapshot
        assert context is not None and context["spot"] == found.spot
        assert [leg["bid"] for leg in context["legs"]] == [m.bid for m in found.legs]
        assert context["legs"][0]["iv"] == found.legs[0].iv
        assert context["expirations"][0]["key"] == key
        assert context["totals"]["mid"] == pytest.approx(found.totals.mid)

        # An edit does not touch the copy; saving again under the same name replaces it.
        named = Body(body.legs[:2], name="Put side")
        await service.replace(made.id, 1, named)
        assert (await service.saved_copy(saved.id)).body == body
        second = await rig.call(service.save(made.id))
        assert second.name == "Put side" and second.id != saved.id
        listed = await service.saved("SPY")
        assert [s.name for s in listed] == ["Put side", saved.name]
        assert all(s.snapshot is None for s in listed)
        again = await rig.call(service.save(made.id))
        assert again.id == second.id and len(await service.saved("SPY")) == 2
        assert await service.saved("AAPL") == []

        # Load puts the copy's body in place of the working ticket's, its generated name too.
        loaded = await service.load(made.id, 2, saved.id)
        assert loaded.body == body and loaded.body.name is None and loaded.revision == 3
        back = await rig.until(view, lambda e: e.ticket.revision == 3 and e.payoff is not None)
        assert back.strategy == "Iron condor"
        with pytest.raises(TicketConflict):
            await service.load(made.id, 2, second.id)
        other = await service.create("AAPL")
        with pytest.raises(TicketInvalid, match="saved ticket is of SPY"):
            await service.load(other.id, 1, saved.id)

        await service.delete_saved(saved.id)
        with pytest.raises(TicketUnknown):
            await service.saved_copy(saved.id)
        with pytest.raises(TicketInvalid, match="empty"):
            await service.save(other.id)
        view.close()


# ---------------------------------------------------------------------- the selection (API-07)


async def test_the_selection_is_shared_and_kept(tmp_path: Path) -> None:
    async with tickets(tmp_path) as rig:
        service = rig.service
        number, first = await service.selection_after(None)
        assert first == Selection(None, None)
        waiting = asyncio.ensure_future(service.selection_after(number))
        await asyncio.sleep(0)
        assert not waiting.done()
        assert await service.select("SPX", None) == Selection("SPX", None)
        changed, now = await asyncio.wait_for(waiting, 1)
        assert changed != number and now == Selection("SPX", None)

        made = await service.create("SPY", Body((Leg(100),)))
        assert await service.select(None, made.id) == Selection("SPY", made.id)
        with pytest.raises(TicketInvalid, match="the ticket is of SPY"):
            await service.select("AAPL", made.id)
        with pytest.raises(TicketUnknown):
            await service.select(None, "0" * 12)
        with pytest.raises(TicketInvalid, match="symbol"):
            await service.select("", None)
        assert await service.selection() == Selection("SPY", made.id)
        # The same selection again is no change.
        same, _ = await service.selection_after(None)
        await service.select("SPY", made.id)
        assert (await service.selection_after(None))[0] == same

        # It is in the settings, so a backend that starts anew has it.
        backend = rig.surface.api.backend
        stored = await backend.store.read(lambda conn: get_setting(conn, "selection.fake"))
        assert stored == {"symbol": "SPY", "ticket": made.id}
        fresh = TicketService(
            backend.config.ticket,
            source="fake",
            store=backend.store,
            chain=backend.chain,
            market=backend.market,
            instruments=backend.instruments,
            most_windows=8,
        )
        assert await fresh.selection() == Selection("SPY", made.id)
        await fresh.aclose()
