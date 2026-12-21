"""The ticket service on the fake broker and a virtual clock (WP-1.3): stored tickets with their
source (STO-05), the evaluation of a ticket that is shown from the chain's own values, the grid
(PRC-09), save and load (WB-09), the selection (API-07).

What a ticket is and the arithmetic of its figures are tested without a backend in
test_ticket.py; here they meet the chain, the surface and the state file."""

import asyncio
import json
import math
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from scipy.stats import norm

from s3t.analysis import replica_task
from s3t.analysis import tickets as tickets_module
from s3t.analysis.chain import ExpirationInfo, Row, Side, Window
from s3t.analysis.probability import Probability
from s3t.analysis.ticket import (
    BelowRequest,
    Body,
    Evaluation,
    GridRequest,
    Leg,
    NotValued,
    TicketInvalid,
    to_json,
)
from s3t.analysis.tickets import (
    Selection,
    TicketConflict,
    TicketService,
    TicketUnknown,
    TicketView,
)
from s3t.broker.fake.market import UNDERLYINGS
from s3t.broker.fake.ticks import RATE
from s3t.broker.interface import BrokerUnavailable, EventType, Greeks
from s3t.refdata.dividends import DividendSource
from s3t.store.settings import get_setting
from s3t.store.tickets import add_ticket, delete_ticket

from .conftest import NY, SMALL, SMALL_SURFACE, InPlace, SurfaceRig, surfaces
from .test_ticket_counted import differs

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
async def tickets(
    tmp_path: Path, start: datetime = QUIET_AT, *, more: str = SMALL, pool: InPlace | None = None
) -> AsyncIterator[TicketRig]:
    async with surfaces(tmp_path, more, start=start, pool=pool) as surface:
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
        with pytest.raises(TicketInvalid, match="a quantity is at most 1000000"):
            await service.replace(made.id, 1, Body((Leg(1_000_001),)))
        assert (await service.get(made.id)).revision == 1
        # A leg at zero is a leg of the record since WP-1.6Z (2026-12-09); it was refused.
        kept = await service.replace(made.id, 1, Body((Leg(0), Leg(100, held=True, cost=98.4))))
        assert kept.revision == 2 and [leg.quantity for leg in kept.body.legs] == [0, 100]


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
        # The shares are paid the dividend that goes ex before the expiration (decided
        # 2026-12-05, WP-1.5R; until then the payoff had the price alone): AAPL's 0.26.
        paid = 0.26
        assert p is not None and p.breakevens == pytest.approx((cost - call.mid - paid,))
        assert p.max_profit == pytest.approx(100 * (strike - cost + call.mid + paid))
        assert any(
            "payoff: the stock is credited with a dividend of 0.26 a share that goes ex on" in n
            and n.endswith("projected from the last payment")
            for n in found.notes
        ), found.notes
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
    info = SimpleNamespace(multiplier=100.0, note=None, smile_note=None)
    key = "SPY:2026-12-18"
    leg = Leg(1, key, 70.0, "call")
    rows = {(key, 70.0): Row(0, 70.0, nan, side, None)}

    def smile(**more: Any) -> SimpleNamespace:
        facts = {"forward": 100.0, "k_min": -0.5, "k_max": 0.3, "loose": False}
        marginal = SimpleNamespace(iv=lambda strike: 0.31)
        return SimpleNamespace(marginal=lambda: marginal, **{**facts, **more})

    infos: dict[str, ExpirationInfo] = {key: info}  # type: ignore[dict-item]
    found = TicketService._option_quote(leg, rows, infos, {key: smile()})
    assert found is not None and (found.iv, found.iv_source) == (0.31, "surface")
    assert found.greeks_source == "none" and found.note is None
    assert (found.smile_iv, found.smile_loose, found.smile_note) == (0.31, False, None)
    none = TicketService._option_quote(leg, rows, infos, {})
    assert none is not None and math.isnan(none.iv) and none.iv_source == "none"
    assert math.isnan(none.smile_iv)
    flat = TicketService._option_quote(
        leg, rows, infos, {key: SimpleNamespace(marginal=lambda: None)}
    )
    assert flat is not None and flat.iv_source == "none"
    # The review of 2026-11-28: a value read from a smile said nothing of the smile. A loose
    # one is in the source, and a strike beyond the fitted ones (ln(70/100) = -0.36) is said.
    loose = TicketService._option_quote(leg, rows, infos, {key: smile(loose=True)})
    assert loose is not None and loose.iv_source == "surface_loose" and loose.smile_loose
    beyond = TicketService._option_quote(leg, rows, infos, {key: smile(k_min=-0.2)})
    assert beyond is not None and beyond.iv_source == "surface"
    assert beyond.note == beyond.smile_note == "beyond the fitted strikes"
    info.smile_note = "the smile misses its quotes by 1.5 volatility points"
    both = TicketService._option_quote(leg, rows, infos, {key: smile(loose=True, k_min=-0.2)})
    assert both is not None and both.smile_note == (
        "the smile misses its quotes by 1.5 volatility points; beyond the fitted strikes"
    )
    # A leg that has its own IV keeps it; the smile's is beside it for a leg without a mid.
    own = Side("C", 1.0, 1.2, 1, 1, None, False, 0.2, 0.3, 0.01, -0.05, 0.4, "own", 0.0, 0.0)
    rows[(key, 70.0)] = Row(0, 70.0, 0.2, own, None)
    kept = TicketService._option_quote(leg, rows, infos, {key: smile(loose=True)})
    assert kept is not None and (kept.iv, kept.iv_source, kept.note) == (0.2, "own", None)
    assert kept.smile_iv == 0.31 and kept.smile_loose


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
        # The chain lets go at once (it had a grace period of its own until 2026-12-03). The feed
        # holds the pairs for its hold, then nothing is left.
        assert not backend.chain.status().underlyings
        await rig.surface.api.pass_time(1)
        assert "chain" not in feed._consumers  # type: ignore[attr-defined]
        assert feed.status().released.pairs > 0
        await rig.surface.until(lambda: feed.status().sent == 0, 30)
        assert feed.status().released.pairs == 0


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
        )
        assert await fresh.selection() == Selection("SPY", made.id)
        await fresh.aclose()


async def test_a_symbol_chosen_again_brings_the_ticket_selected_last_for_it(tmp_path: Path) -> None:
    """Decided 2026-12-20 (WP-1.8, part 3b, the brainstorm, decision 3): a linked window that comes
    to a symbol shows the ticket selected last for it. Until then a symbol chosen without a ticket
    named none, and every window took the symbol's newest, which is often an unlinked window's."""
    async with tickets(tmp_path) as rig:
        service = rig.service
        chosen = await service.create("SPX")
        newer = await service.create("SPX")
        assert await service.select(None, chosen.id) == Selection("SPX", chosen.id)
        assert await service.select("AAPL", None) == Selection("AAPL", None)
        # Not the newest of the symbol: the one selected last.
        assert await service.select("SPX", None) == Selection("SPX", chosen.id)
        # The symbol that is followed already keeps its ticket, and nobody is told.
        number, _ = await service.selection_after(None)
        assert await service.select("SPX", None) == Selection("SPX", chosen.id)
        assert (await service.selection_after(None))[0] == number

        # Another ticket of the symbol selected later is the one that comes back.
        await service.select(None, newer.id)
        await service.select("AAPL", None)
        assert await service.select("SPX", None) == Selection("SPX", newer.id)
        # A deleted ticket brings none: the windows show the symbol's newest, as before.
        await service.delete(newer.id)
        assert await service.selection() == Selection("SPX", None)
        await service.select("AAPL", None)
        assert await service.select("SPX", None) == Selection("SPX", None)
        # A ticket that is gone some other way is none as well.
        await service.select(None, chosen.id)
        await service.select("AAPL", None)
        store = rig.surface.api.backend.store
        await store.write(lambda conn: delete_ticket(conn, chosen.id))
        assert await service.select("SPX", None) == Selection("SPX", None)


async def test_the_tickets_selected_last_are_kept_by_source_and_bounded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Decision 3 and detail g of 2026-12-20 (WP-1.8, part 3b): kept in the settings by the source
    of the data, read again by a backend that starts anew, at most 500 symbols a source, the oldest
    choice going first. The selection's own setting stays as it was."""
    async with tickets(tmp_path) as rig:
        service = rig.service
        backend = rig.surface.api.backend

        def fresh(source: str) -> TicketService:
            return TicketService(
                backend.config.ticket,
                source=source,
                store=backend.store,
                chain=backend.chain,
                market=backend.market,
                instruments=backend.instruments,
            )

        spx = await service.create("SPX")
        await service.select(None, spx.id)
        await service.select("AAPL", None)
        stored = await backend.store.read(lambda conn: get_setting(conn, "selection.fake"))
        assert stored == {"symbol": "AAPL", "ticket": None}
        last = await backend.store.read(lambda conn: get_setting(conn, "selection.fake.last"))
        assert last == [["SPX", spx.id]]
        again = fresh("fake")
        assert await again.select("SPX", None) == Selection("SPX", spx.id)
        await again.aclose()
        elsewhere = fresh("other")
        assert await elsewhere.select("SPX", None) == Selection("SPX", None)
        await elsewhere.aclose()

        assert tickets_module.KEPT_SYMBOLS == 500
        monkeypatch.setattr(tickets_module, "KEPT_SYMBOLS", 2)
        service = fresh("fake")
        aapl, spy = await service.create("AAPL"), await service.create("SPY")
        await service.select(None, aapl.id)
        # A symbol chosen again is the newest choice: AAPL is now the oldest.
        await service.select(None, spx.id)
        await service.select(None, spy.id)
        last = await backend.store.read(lambda conn: get_setting(conn, "selection.fake.last"))
        assert last == [["SPX", spx.id], ["SPY", spy.id]]
        assert await service.select("AAPL", None) == Selection("AAPL", None)
        assert await service.select("SPX", None) == Selection("SPX", spx.id)
        await service.aclose()


# ---------------------------------------------------------------------- dividends in a ticket
#
# The review of 2026-11-28: dividends in a ticket's grid and a calendar on a stock were tested
# with no number that could fail, and theta disagreed with the grid for a dividend that the
# forward implies and the schedule does not hold. AAPL of the synthetic market goes ex on
# 1 December, between its expirations of 27 November and 4 December. The numbers below are
# Black-76 written out here, on the market's own dividend and rate.

YEAR = timedelta(days=365)


def black(forward: float, strike: float, tau: float, sigma: float, call: bool = True) -> float:
    """Black-76 at the market's rate, apart from the pricing core."""
    root = sigma * math.sqrt(tau)
    d1 = (math.log(forward / strike) + root * root / 2) / root
    d2 = d1 - root
    df = math.exp(-RATE * tau)
    if call:
        return float(df * (forward * norm.cdf(d1) - strike * norm.cdf(d2)))
    return float(df * (strike * norm.cdf(-d2) - forward * norm.cdf(-d1)))


def next_dividend(rig: TicketRig, until: date) -> tuple[float, float]:
    """Years from the day of the data to AAPL's next ex-date, and its cash, by the market."""
    today = rig.today()
    (dividend,) = rig.surface.api.fake.market.dividends(UNDERLYINGS["AAPL"], today, until)
    return (dividend.ex_date - today).days / 365, dividend.amount


def later_call(x: float, strike: float, sigma: float, left: float, to_ex: float, cash: float):
    """A call with ``left`` years to run at the price x, the dividend ``to_ex`` years ahead."""
    pv = cash * math.exp(-RATE * to_ex) if to_ex > 0 else 0.0
    return black((x - pv) * math.exp(RATE * left), strike, left, sigma)


async def test_a_grid_across_an_ex_date(tmp_path: Path) -> None:
    async with tickets(tmp_path) as rig:
        key, (strike,) = await rig.near("AAPL", 14, 0)  # 4 December
        made = await rig.service.create("AAPL", Body((Leg(1, key, strike, "call"),)))
        view = await rig.shown(made.id)
        found = await rig.valued(view)
        (leg,) = found.legs
        assert leg.settles_at is not None and leg.expiration_date is not None
        to_ex, cash = next_dividend(rig, leg.expiration_date)
        tau = (leg.settles_at - found.at) / YEAR
        assert 0 < to_ex < tau and cash == pytest.approx(0.26)
        spot = found.spot
        grid = await rig.service.grid(made.id, GridRequest(spot - 10, spot + 10, 3, 29))
        before = after = 0
        for instant, row in zip(grid.instants[:-1], grid.values[:-1], strict=True):
            t = (instant - found.at) / YEAR
            if abs(to_ex - t) < 1 / 365:
                continue  # the hour of the day at which the dividend leaves is not tested here
            before, after = before + (t < to_ex), after + (t > to_ex)
            for x, value in zip(grid.prices, row, strict=True):
                want = later_call(x, strike, leg.iv, tau - t, to_ex - t, cash)
                assert value == pytest.approx(100 * (want - leg.mid), abs=2.0), (t, x)
        assert before >= 5 and after >= 3
        # The dividend is in the numbers: without it the value on the day before the ex-date
        # would be that of a forward 0.26 higher, about 13 dollars at the money.
        day_before = max(t for t in ((i - found.at) / YEAR for i in grid.instants) if t < to_ex)
        with_it = later_call(spot, strike, leg.iv, tau - day_before, to_ex - day_before, cash)
        without = later_call(spot, strike, leg.iv, tau - day_before, 0.0, cash)
        assert 100 * (without - with_it) > 8.0
        view.close()


async def test_a_calendar_on_a_stock(tmp_path: Path) -> None:
    """A call of 27 November sold and one of 4 December bought, the ex-date between them: at
    the first expiry the later call is priced on the price less the dividend."""
    async with tickets(tmp_path) as rig:
        near, (strike,) = await rig.near("AAPL", 5, 0)
        far, _ = await rig.near("AAPL", 14, 0)
        assert near < far
        body = Body((Leg(-1, near, strike, "call"), Leg(1, far, strike, "call")))
        made = await rig.service.create("AAPL", body)
        view = await rig.shown(made.id)
        found = await rig.valued(view)
        sold, bought = found.legs
        assert found.strategy == "Calendar spread" and found.payoff is not None
        assert not found.payoff.exact and found.payoff.horizon == near
        assert sold.settles_at is not None and bought.settles_at is not None
        assert bought.expiration_date is not None
        to_ex, cash = next_dividend(rig, bought.expiration_date)
        first = (sold.settles_at - found.at) / YEAR
        left = (bought.settles_at - sold.settles_at) / YEAR
        assert first < to_ex < first + left

        def want(x: float) -> float:
            later = later_call(x, strike, bought.iv, left, to_ex - first, cash)
            return 100 * (later - bought.mid) - 100 * (max(x - strike, 0.0) - sold.mid)

        low, high = strike - 30, strike + 30
        grid = await rig.service.grid(made.id, GridRequest(low, high, 121, 2))
        for x, value in zip(grid.prices, grid.values[-1], strict=True):
            assert value == pytest.approx(want(x), abs=2.0), x
        dense = [want(low + i * 0.01) for i in range(6001)]
        assert found.payoff.max_profit == pytest.approx(max(dense), abs=2.0)
        assert found.payoff.max_profit == pytest.approx(want(strike), abs=2.0)  # at the strike
        assert found.payoff.max_profit > 100.0  # no number that any calendar would have
        crossings = [low + i * 0.01 for i in range(1, 6001) if (dense[i] > 0) != (dense[i - 1] > 0)]
        assert len(found.payoff.breakevens) == len(crossings) == 2
        assert found.payoff.breakevens == pytest.approx(tuple(crossings), abs=0.1)
        view.close()


async def test_theta_is_the_grids_slope_for_a_dividend_that_no_schedule_holds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The broker states no dividend of AAPL here, and the market prices one: the forward
    implies it. Theta held it fixed while the grid let it run out in a line."""
    async with tickets(tmp_path) as rig:

        async def none_stated(symbol: str) -> DividendSource:
            return DividendSource(symbol, None, 4, False)

        monkeypatch.setattr(rig.surface.api.backend.dividends, "of", none_stated)
        key, (strike,) = await rig.near("AAPL", 14, 0)
        made = await rig.service.create("AAPL", Body((Leg(1, key, strike, "call"),)))
        view = await rig.shown(made.id)

        def implied_now() -> float:
            context = view._shown.context
            if context is None or key not in context.expiries:
                return math.nan
            return context.spot - context.expiries[key].forward * context.expiries[key].df

        await rig.valued(view)
        # Until the first fit the forward is the model's, which knows no dividend here.
        found = await rig.until(
            view, lambda e: implied_now() > 0.1 and e.legs[0].iv_source == "own"
        )
        (leg,) = found.legs
        context = view._shown.context
        assert context is not None
        expiry = context.expiries[key]
        assert expiry.dividends == ()
        implied = implied_now()
        assert implied == pytest.approx(0.26, abs=0.03)  # the market's dividend, by parity
        grid = await rig.service.grid(made.id, GridRequest(found.spot, found.spot + 1, 2, 100))
        days = (grid.instants[1] - grid.instants[0]) / timedelta(days=1)
        slope = (grid.values[1][0] - grid.values[0][0]) / 100 / days  # dollars a day, a share
        assert leg.theta == pytest.approx(slope, rel=0.03)
        # The rule before: the implied value held fixed. It is about 8 % away.
        held = leg.theta - leg.delta * implied / expiry.tau / 365
        assert abs(held - slope) > 0.05 * abs(slope)
        view.close()


# ---------------------------------------------------------------------- a stock leg on an index


async def test_a_stock_leg_on_an_index_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The review of 2026-11-28: it was accepted, and valued as shares at the index level."""
    async with tickets(tmp_path) as rig:
        service = rig.service
        shares = Body((Leg(100),))
        with pytest.raises(TicketInvalid, match="an index has no shares"):
            await rig.call(service.create("SPX", shares))
        key, (strike,) = await rig.near("SPX", 20, 0, root="SPXW")
        options = Body((Leg(1, key, strike, "call"),))
        made = await rig.call(service.create("SPX", options))
        with pytest.raises(TicketInvalid, match="an index has no shares"):
            await rig.call(service.replace(made.id, 1, Body((*options.legs, Leg(-100)))))
        assert (await service.get(made.id)).revision == 1
        # A stock and an ETF have shares.
        assert (await rig.call(service.create("AAPL", shares))).body == shares
        assert (await rig.call(service.create("SPY", shares))).body == shares

        # While the broker cannot say what the underlying is, the leg is not taken on trust.
        async def down(symbol: str) -> None:
            raise BrokerUnavailable("the broker could not be reached")

        monkeypatch.setattr(rig.surface.api.backend.instruments, "security", down)
        with pytest.raises(NotValued, match="cannot be checked now"):
            await rig.call(service.create("SPX", shares))
        assert (
            await rig.call(service.create("SPX", options))
        ).body == options  # no shares: no question


# ---------------------------------------------------------------------- a leg without a mid
#
# The review of 2026-11-28: a leg without a bid left the whole ticket without a payoff and a
# margin. On the synthetic market, as on a real one, the far wing has no bid: a price below one
# tick is quoted with a bid of zero.


async def test_a_condor_whose_far_wing_has_no_bid_is_valued_and_says_so(tmp_path: Path) -> None:
    async with tickets(tmp_path) as rig:
        e = await rig.expiration("SPY", 20)
        key, (p1, p2, c1) = await rig.near("SPY", 20, -6, -4, 4)
        wing = e.strikes[-1]  # the highest strike listed
        body = Body(
            (
                Leg(1, key, p1, "put"),
                Leg(-1, key, p2, "put"),
                Leg(-1, key, c1, "call"),
                Leg(1, key, wing, "call"),
            )
        )
        made = await rig.service.create("SPY", body)
        view = await rig.shown(made.id)
        found = await rig.until(
            view, lambda e: e.payoff is not None and all(m.iv == m.iv for m in e.legs)
        )
        far = found.legs[3]
        assert not far.bid > 0 and far.ask > 0  # the market's own: nothing was set for the test
        assert far.estimated and [m.estimated for m in found.legs[:3]] == [False, False, False]
        assert far.iv_source == "surface" and far.greeks_source == "surface"
        assert far.note is not None and far.note.startswith(
            "no bid: the model's value at the smile's IV"
        )
        # Black-76 written out here, on the market's forward, at the IV the leg says it took.
        assert far.settles_at is not None
        forward = rig.surface.market_forward("SPY", "SPY", key, found.at)
        tau = (far.settles_at - found.at) / YEAR
        want = black(forward, wing, tau, far.iv)
        assert far.mid == pytest.approx(min(want, far.ask), abs=0.002) and 0 < far.mid <= far.ask
        assert 0 < far.delta < 0.05 and far.gamma > 0 and far.theta < 0 and far.vega > 0
        assert far.entry == far.mid
        # The ticket has its figures again, and says that they hold an estimate.
        t = found.totals
        mids = [m.mid for m in found.legs]
        assert t.mid == pytest.approx(mids[1] + mids[2] - mids[0] - mids[3])
        assert found.estimated and any(n.startswith("estimated: 1 leg") for n in found.notes)
        p = found.payoff
        assert p is not None and p.exact and len(p.breakevens) >= 1
        assert p.max_profit == pytest.approx(100 * t.mid)
        width = max(p2 - p1, wing - c1)
        assert p.max_loss == pytest.approx(100 * t.mid - 100 * width)
        # The margin is there again. With a wing this far it is the short call's own
        # requirement, below the width of the spread.
        assert 0 < found.margin.requirement <= 100 * width and found.margin.note is None
        grid = await rig.service.grid(made.id, GridRequest(found.spot - 50, found.spot + 80, 14, 3))
        assert grid.estimated and max(grid.values[-1]) == pytest.approx(p.max_profit, abs=0.01)
        saved = await rig.call(rig.service.save(made.id))
        assert saved.snapshot["estimated"] is True
        assert [leg["estimated"] for leg in saved.snapshot["legs"]] == [False, False, False, True]
        view.close()


async def test_the_greeks_of_a_ticket_against_the_markets_own(tmp_path: Path) -> None:
    """The review of 2026-11-28: the ticket's gamma, theta and vega were asserted with no value
    that could fail. The synthetic market states the Greeks of each contract; the ticket's are
    their sum over the legs, 100 a contract. The market's theta holds the forward fixed and
    the application's the spot, so the carry r S delta / 365 lies between them."""
    async with tickets(tmp_path) as rig:
        # A put sold and two calls sold: nothing cancels, so the sums are far from zero.
        key, (low, high) = await rig.near("SPY", 20, -4, 4)
        body = Body((Leg(-1, key, low, "put"), Leg(-2, key, high, "call")))
        made = await rig.service.create("SPY", body)
        view = await rig.shown(made.id)
        found = await rig.valued(view)
        backend = rig.surface.api.backend
        cells = backend.chain._books["SPY"].cells
        # What the chain's own test allows a contract (test_chain_service.py), per share.
        allowed = {
            "delta": lambda v: 0.005,
            "gamma": lambda v: 0.02 * abs(v),
            "theta": lambda v: 0.03 * abs(v) + 0.002,
            "vega": lambda v: 0.01 * abs(v),
        }
        want = dict.fromkeys(allowed, 0.0)
        slack = dict.fromkeys(allowed, 0.0)
        for mark in found.legs:
            stream = next(s for s, c in cells.items() if c.symbol == mark.symbol)
            latest = backend.market.latest(EventType.GREEKS, stream)
            assert latest is not None and isinstance(latest.record, Greeks)
            fake = latest.record
            carry = RATE * found.spot * fake.delta / 365
            own = {
                "delta": fake.delta,
                "gamma": fake.gamma,
                "theta": fake.theta - carry,
                "vega": fake.vega,
            }
            for name, value in own.items():
                want[name] += 100 * mark.leg.quantity * value
                slack[name] += 100 * abs(mark.leg.quantity) * allowed[name](value)
        t = found.totals
        for name in want:
            assert getattr(t, name) == pytest.approx(want[name], abs=slack[name]), name
        # Numbers that could fail: each sum is many times what it is allowed to be off by.
        for name in ("gamma", "theta", "vega"):
            assert abs(want[name]) > 10 * slack[name], name
        assert t.gamma < -1.0 and t.vega < -50.0 and t.theta > 10.0
        view.close()


# ------------------------------------------------- WP-1.4, part 1: the platform's numbers
# The review of 2026-11-28: the replica's simulation walks 100,000 paths by weekdays by legs,
# and a ticket is evaluated on the event loop at every part of its chain views. The simulation
# has its own way: the pool, its own cadence, its own time of data.


class Held(InPlace):
    """A pool that runs the surface fits in place and holds a simulation until the test lets
    it through."""

    def __init__(self) -> None:
        super().__init__()
        self.simulations: list[tuple[Any, ...]] = []
        self.gate = asyncio.Event()
        self.gate.set()
        self.broken: Exception | None = None
        """Raised in place of a simulation's numbers; the fits go on."""

    async def run(self, fn: Callable[..., Any], /, *args: Any, **kwargs: Any) -> Any:
        if fn is replica_task.simulate:
            self.simulations.append(args)
            await self.gate.wait()
            if self.broken is not None:
                raise self.broken
            return fn(*args, **kwargs)
        return await super().run(fn, *args, **kwargs)


PLATFORM = SMALL_SURFACE + (
    "[replica]\npaths = 3000\nseed = 11\nrefresh_s = 30.0\nclock_step_s = 300.0\n"
)
OPEN_AT = datetime(2026, 11, 20, 15, 0, tzinfo=UTC)  # Friday 10:00 New York: the market moves


def platform(found: Evaluation) -> dict[str, Probability]:
    """The replica's three numbers; the market-implied model's stand before them."""
    mine = [p for p in found.probabilities if p.model == "tastytrade_replica"]
    assert [p.kind for p in mine] == ["pop", "p50", "cvar"]
    assert found.probabilities[-3:] == tuple(mine)
    return {p.kind: p for p in mine}


async def test_the_simulation_runs_in_the_pool_on_its_own_cadence(tmp_path: Path) -> None:
    pool = Held()
    async with tickets(tmp_path, OPEN_AT, more=PLATFORM, pool=pool) as rig:
        service, api = rig.service, rig.surface.api
        key, (p1, c1) = await rig.near("SPY", 20, -5, 5)
        body = Body((Leg(-1, key, p1, "put"), Leg(-1, key, c1, "call")))
        made = await service.create("SPY", body)
        pool.gate.clear()
        view = await rig.call(service.open(made.id, simulate=True))
        assert await rig.call(view.ready())

        # While the simulation is held in the pool, the ticket is evaluated on and on, with POP.
        await rig.until(view, lambda e: bool(pool.simulations))
        before = service.status().evaluations
        waiting = await rig.until(view, lambda e: service.status().evaluations >= before + 3)
        numbers = platform(waiting)
        assert numbers["pop"].value is not None and numbers["pop"].at == waiting.at
        assert numbers["p50"].value is None and numbers["p50"].reason == "not computed yet"
        assert numbers["cvar"].value is None and len(pool.simulations) == 1
        assert service.status().simulations_under_way == 1

        # The inputs it was handed are the broker's figures of that moment, as plain values.
        inputs, rules = pool.simulations[0]
        assert isinstance(inputs, replica_task.Inputs) and rules.paths == 3000 and rules.seed == 11
        head = next(f.head for f in view._shown.following if f.head is not None)
        assert inputs.iv_index == head.iv_index and inputs.now < waiting.at
        assert all(leg[3] is not None for leg in inputs.legs)

        # Let it through: one message more carries P50 and CVaR with their own, earlier time.
        pool.gate.set()
        done = await rig.until(view, lambda e: platform(e)["p50"].value is not None)
        numbers = platform(done)
        want = replica_task.simulate(inputs, rules)
        assert (numbers["p50"].value, numbers["cvar"].value) == (want.p50, want.cvar)
        assert numbers["p50"].at == inputs.now < done.at  # the time of its own data
        assert numbers["pop"].at == done.at
        assert (numbers["p50"].paths, numbers["p50"].seed) == (3000, 11)
        assert numbers["p50"].iv_at == head.iv_at
        status = service.status()
        assert (status.simulations, status.simulations_under_way) == (1, 0)
        assert status.simulation_ms_last is not None and status.simulated_at == inputs.now

        # Not at every tick: the market moves twice a second, the next run is 30 seconds on.
        started = api.clock.monotonic()
        await rig.until(view, lambda e: len(pool.simulations) == 2, seconds=60)
        waited = api.clock.monotonic() - started
        assert 20.0 <= waited <= 32.0, waited
        again, _ = pool.simulations[1]
        assert again.now > inputs.now and again.spot != inputs.spot  # an input had changed

        # A new revision is simulated at once, and the run of the old one is not shown for it.
        await rig.until(view, lambda e: platform(e)["p50"].at == again.now)
        count = len(pool.simulations)
        edited = Body((Leg(-2, key, p1, "put"), Leg(-2, key, c1, "call")))
        changed = await service.replace(made.id, made.revision, edited)
        started = api.clock.monotonic()
        fresh = await rig.until(
            view,
            lambda e: (
                e.ticket.revision == changed.revision and platform(e)["p50"].value is not None
            ),
        )
        assert api.clock.monotonic() - started < 10.0 and len(pool.simulations) == count + 1
        assert pool.simulations[-1][0].quantity == 2
        assert platform(fresh)["p50"].at == pool.simulations[-1][0].now
        view.close()


async def test_nothing_is_simulated_again_while_no_input_changes(tmp_path: Path) -> None:
    """Outside the session the synthetic market stands still, and after 16:00 New York so does
    the replica's clock: the numbers stay, and no run is made for them."""
    pool = Held()
    async with tickets(tmp_path, more=PLATFORM, pool=pool) as rig:  # Friday 17:00 New York
        service = rig.service
        key, (p1,) = await rig.near("SPY", 20, -5)
        made = await service.create("SPY", Body((Leg(-1, key, p1, "put"),)))
        view = await rig.call(service.open(made.id, simulate=True))
        assert await rig.call(view.ready())
        first = await rig.until(view, lambda e: platform(e)["p50"].value is not None)
        assert len(pool.simulations) == 1
        await rig.surface.api.pass_time(150)
        assert len(pool.simulations) == 1
        assert platform(view.snapshot())["p50"] == platform(first)["p50"]
        view.close()


async def test_a_ticket_that_no_window_shows_is_not_simulated(tmp_path: Path) -> None:
    """A save, a grid and a tool's question evaluate a ticket; none of them starts a run."""
    pool = Held()
    async with tickets(tmp_path, more=PLATFORM, pool=pool) as rig:
        service = rig.service
        key, (p1,) = await rig.near("SPY", 20, -5)
        made = await service.create("SPY", Body((Leg(-1, key, p1, "put"),)))
        view = await rig.shown(made.id)  # a hold that is no window's
        numbers = platform(await rig.valued(view))
        assert numbers["pop"].value is not None and numbers["p50"].reason == "not computed yet"
        asked = await rig.call(service.evaluation(made.id))
        assert platform(asked)["cvar"].reason == "not computed yet"
        await rig.call(service.save(made.id))
        await rig.surface.api.pass_time(60)
        assert pool.simulations == [] and service.status().simulations == 0
        view.close()


async def test_a_failed_simulation_is_counted_and_tried_again(tmp_path: Path) -> None:
    pool = Held()
    async with tickets(tmp_path, OPEN_AT, more=PLATFORM, pool=pool) as rig:
        service = rig.service
        key, (p1,) = await rig.near("SPY", 20, -5)
        made = await service.create("SPY", Body((Leg(-1, key, p1, "put"),)))
        pool.broken = RuntimeError("the pool broke")
        view = await rig.call(service.open(made.id, simulate=True))
        assert await rig.call(view.ready())
        await rig.until(view, lambda e: service.status().simulation_failures >= 1)
        assert platform(view.snapshot())["p50"].reason == "not computed yet"
        pool.broken = None
        await rig.until(view, lambda e: platform(e)["p50"].value is not None, seconds=60)
        assert service.status().simulations == 1
        view.close()


async def test_a_shown_ticket_states_the_receipt_of_its_legs_and_of_the_price(
    tmp_path: Path,
) -> None:
    """UI-05 (WP-1.5R, part 2). After a drop of the stream the feed sends the quotes again:
    the ticket is evaluated with their new receipts, also on a market that does not move, where
    no value changes. A leg whose contract is not sent again keeps its old receipt, and so says
    that the session has not confirmed it."""
    async with tickets(tmp_path) as rig:
        market, fake = rig.surface.api.backend.market, rig.surface.api.fake.dxlink
        key, (strike, other) = await rig.near("AAPL", 20, 3, 5)
        body = Body((Leg(100), Leg(-1, key, strike, "call"), Leg(1, key, other, "call")))
        made = await rig.service.create("AAPL", body)
        view = await rig.shown(made.id)
        found = await rig.valued(view)
        since = market.live_since
        assert since is not None and found.spot_received_at is not None
        assert found.legs[0].received_at == found.spot_received_at >= since
        assert all(m.received_at is not None and m.received_at >= since for m in found.legs)

        e = await rig.expiration("AAPL", 20)
        silent = e.call_streams[e.strikes.index(other)]
        assert silent is not None
        fake.no_quote.add(silent)
        fake.drop()
        await rig.surface.api.clock.settle()
        assert market.live_since is None
        await rig.surface.until(lambda: market.live_since is not None)
        back = market.live_since
        assert back is not None and back > since

        def confirmed(e: Evaluation) -> bool:
            shares, sold, _ = e.legs
            return (
                e.spot_received_at is not None
                and e.spot_received_at >= back
                and shares.received_at is not None
                and shares.received_at >= back
                and sold.received_at is not None
                and sold.received_at >= back
            )

        after = await rig.until(view, confirmed, 30)
        bought = after.legs[2]
        assert bought.received_at is not None and bought.received_at < back
        assert math.isfinite(bought.bid) and (after.spot, bought.bid) == (found.spot, bought.bid)
        view.close()


# ------------------------------------------- three texts that the backend did not make (2026-12-08)

BEFORE_THE_STOP = datetime(2026, 12, 17, 21, 14, tzinfo=UTC)
"""Thursday 16:14 New York. SPX's monthly of 2026-12-18 is AM-settled: on the fake broker its
options stop trading at 16:15 the afternoon before, and it settles at the next open."""


async def test_a_ticket_on_quotes_that_no_longer_trade_says_so_from_the_instant(
    tmp_path: Path,
) -> None:
    """Decided 2026-12-03 (owner): a number of a ticket on quotes that no longer trade says so;
    the broker's instant is read (built 2026-12-08, the backend session). The chain reads it for
    the expiration of a ticket's leg that no window shows, and the ticket is evaluated again at
    the instant: the market after the close does not move, so nothing else would. The numbers
    of the AM-settled expiration carry the two AM texts from the first evaluation on."""
    async with tickets(tmp_path, BEFORE_THE_STOP, more=PLATFORM) as rig:
        key, (strike,) = await rig.near("SPX", 0, -3, root="SPX")
        assert key == "SPX:2026-12-18"
        made = await rig.service.create("SPX", Body((Leg(-1, key, strike, "put"),)))
        view = await rig.shown(made.id)
        first = await rig.until(
            view,
            lambda e: all(p.value is not None for p in e.probabilities if p.kind == "pop"),
        )
        said = (
            f"the options of {key} stopped trading at 16:15 New York on 2026-12-17 (the "
            "broker's time): this number rests on their last quotes"
        )
        stops = datetime(2026, 12, 17, 21, 15, tzinfo=UTC)
        assert first.at < stops
        assert not any(said in p.notes for p in first.probabilities)
        pops = {p.model: p for p in first.probabilities if p.kind == "pop"}
        assert pops["tastytrade_replica"].unreliable
        assert any("is AM-settled" in n for n in pops["tastytrade_replica"].notes)
        assert any("is AM-settled" in a for a in pops["market_implied"].assumptions)

        # At the instant itself. Otherwise the next turn of the surface brings it (5 s here, 30
        # by default): without the alarm it came at 21:15:01 (seen 2026-12-08).
        found = await rig.until(view, lambda e: any(said in p.notes for p in e.probabilities))
        assert found.at == stops
        for p in found.probabilities:
            assert (said in p.notes) == (p.value is not None), (p.model, p.kind)
        view.close()


# ------------------------------------- WP-1.6Z: a leg at zero, and a leg left out (2026-12-09)

ROWS_OF_TODAY = Path(__file__).with_name("ticket_rows_2026-12-09.json")
"""The rows of the two ticket tables as the service wrote them before WP-1.6Z, the texts of the
body and the snapshot as stored. A state file itself is not kept: the repository takes no SQLite
file (GEN-07, ``tests/test_repo.py``), and the schema is the same before and after."""


async def test_the_tickets_of_a_state_file_written_before_the_flag_open(tmp_path: Path) -> None:
    """The stored form of a leg got one optional key under the same version. What a state file
    held on 2026-12-09 reads as it was written: every leg counts, none is left out, and writing
    it again gives the text that was stored."""
    rows = json.loads(ROWS_OF_TODAY.read_text())
    async with tickets(tmp_path) as rig:
        service, store = rig.service, rig.surface.api.backend.store
        # The rows are of schema version 4. A later migration that leaves the two tables of the
        # tickets as they were (0005 adds the watchlists) does not make them older.
        assert (await store.status()).version >= rows["schema_version"] == 4

        def put(conn: Any) -> None:
            for r in rows["ticket"]:
                conn.execute(
                    "INSERT INTO ticket (id, source, underlying, revision, body, created_at_us, "
                    "updated_at_us) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    tuple(r.values()),
                )
            for r in rows["saved_ticket"]:
                conn.execute(
                    "INSERT INTO saved_ticket (id, source, underlying, name, body, snapshot, "
                    "saved_at_us) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    tuple(r.values()),
                )

        await store.write(put)
        plain, full = rows["ticket"]
        working = {t.id: t for t in await service.working("SPY")}
        assert set(working) == {plain["id"], full["id"]}
        near, far = "SPY:2026-12-11", "SPY:2027-01-15"
        condor_legs = (
            Leg(1, near, 589.0, "put"),
            Leg(-1, near, 591.0, "put"),
            Leg(-1, near, 599.0, "call"),
            Leg(1, near, 601.0, "call"),
        )
        assert working[plain["id"]].body == Body(condor_legs)
        body = working[full["id"]].body
        assert body == Body(
            (
                *condor_legs,
                Leg(2, far, 597.0, "call", True, 3.15),
                Leg(100),
                Leg(-50, held=True, cost=98.4),
            ),
            "my condor",
            -1.25,
            "now",
        )
        assert all(leg.counts and not leg.out for leg in body.legs) and body.counted == body.legs
        for row in rows["ticket"]:
            stored = json.dumps(to_json(working[row["id"]].body), separators=(",", ":"))
            assert stored == row["body"]

        # The saved copy with its snapshot, and its body in place of a working ticket's.
        (listed,) = await service.saved("SPY")
        copy = await service.saved_copy(listed.id)
        assert copy.name == "my condor" and copy.body == body
        assert copy.snapshot is not None
        assert copy.snapshot == json.loads(rows["saved_ticket"][0]["snapshot"])
        assert len(copy.snapshot["legs"]) == len(body.legs)
        loaded = await service.load(plain["id"], 1, copy.id)
        assert loaded.body == body and loaded.revision == 2

        # It is shown and valued as any ticket: the legs are the seven of the record.
        view = await rig.shown(full["id"])
        found = await rig.valued(view)
        assert [m.leg for m in found.legs] == list(body.legs)
        assert found.ticket.body.name == "my condor" and found.totals.limit_entered
        view.close()


async def test_a_working_ticket_of_the_most_contracts_in_a_state_file_opens(
    tmp_path: Path,
) -> None:
    """WP-1.7R, part 1a (the review of 2026-12-14): a working ticket is in the state file, so a
    backend that stalled on its margin stalled again after a restart, as soon as a page showed
    the symbol. 1,000 condors and a held short put of 1,000, written by one run and opened by
    the next: it is shown and valued, and no evaluation of it takes long. The bound is wide,
    for a loaded machine: an evaluation takes some milliseconds, and took minutes."""
    async with tickets(tmp_path) as rig:
        _, body = await condor(rig)
        short = body.legs[1]
        legs = (
            *(replace(leg, quantity=1000 * leg.quantity) for leg in body.legs),
            Leg(-1000, short.expiration, short.strike, short.right, held=True, cost=1.0),
        )
        made = await rig.service.create("SPY", Body(legs))
    async with tickets(tmp_path) as rig:
        (working,) = await rig.service.working("SPY")
        assert working == made and all(abs(leg.quantity) == 1000 for leg in working.body.legs)
        view = await rig.shown(working.id)
        found = await rig.valued(view)
        assert found.totals.units == 1000
        p1, p2, c1, c2 = (leg.strike or 0.0 for leg in body.legs)
        width = p2 - p1
        assert width == c2 - c1 > 0
        # A condor a unit, and the 1,000 puts more than the wing covers left naked.
        assert found.margin.note is None
        assert found.margin.requirement > 1000 * 100 * width
        assert found.margin.requirement - found.margin.effect > 0
        timings = rig.service.evaluate_timings
        assert timings and max(wall for wall, _ in timings) < 2.0
        view.close()


def beside(body: Body, *more: Leg) -> Body:
    """The body with legs that do not count put in: before, between and behind its own."""
    legs = list(body.legs)
    for i, leg in enumerate(more):
        legs.insert(min(2 * i, len(legs)), leg)
    return replace(body, legs=tuple(legs))


async def test_a_leg_that_does_not_count_keeps_its_row_and_changes_no_figure(
    tmp_path: Path,
) -> None:
    """Decided 2026-12-09: a leg at zero and a leg left out stay in the ticket, and a ticket with
    one gives what the ticket without it gives. Both are shown here at one instant, on one
    chain: a leg of a later expiration, stock and a strike more change nothing."""
    async with tickets(tmp_path) as rig:
        service = rig.service
        key, body = await condor(rig)
        later, (far,) = await rig.near("SPY", 50, 2)
        _, (other,) = await rig.near("SPY", 20, 1)
        more = (
            Leg(0, key, other, "call"),
            Leg(-2, later, far, "put", out=True),
            Leg(100, out=True),
        )
        with_them = beside(body, *more)
        assert [leg.counts for leg in with_them.legs] == [
            False,
            True,
            False,
            True,
            False,
            True,
            True,
        ]
        made = await service.create("SPY", with_them)
        plain = await service.create("SPY", body)
        assert made.body == with_them
        view, bare = await rig.shown(made.id), await rig.shown(plain.id)
        await rig.valued(view)
        await rig.valued(bare)
        await rig.until(
            view, lambda e: all(m.leg.stock or (m.bid == m.bid and m.iv == m.iv) for m in e.rows)
        )
        for held in (view, bare):  # both at this instant: the market after the close does not move
            service._evaluate(held._shown)
        found, without = view.snapshot(), bare.snapshot()
        assert differs(found, without, but=("ticket", "rows")) is None
        assert found.strategy == "Iron condor" and " / " not in found.generated_name
        assert found.payoff is not None and found.payoff.exact and found.payoff.horizon == key
        assert (found.totals.units, found.totals.per) == (1, 100.0) and not found.dividends
        assert all(p.kind != "pop" or p.value is not None for p in found.probabilities)

        # The rows are the record's, each with what the chain says of its contract, as any leg.
        assert [m.leg for m in found.rows] == list(with_them.legs)
        assert [m.leg for m in found.legs] == list(body.legs)
        zero, out, stock = (m for m in found.rows if not m.leg.counts)
        assert zero.symbol and zero.iv_source == "own" and zero.mid == (zero.bid + zero.ask) / 2
        assert out.symbol and out.iv_source == "own" and out.expiration_date is not None
        assert stock.mid == found.spot and stock.symbol == "SPY"
        view.close()
        bare.close()


async def test_the_feed_is_asked_for_a_leg_that_does_not_count_as_for_any_leg(
    tmp_path: Path,
) -> None:
    """Decided 2026-12-09 (the owner; the proposal was its own contract alone): the contract and
    the smile of its expiration stay asked, so its row shows what it showed and the leg is back
    at once. The demand of a ticket is that of the same legs all counting."""

    def stated(name: str) -> set[Any]:
        consumers = rig.surface.api.backend.feed._consumers  # type: ignore[attr-defined]
        return set(consumers[name].subs) if name in consumers else set()

    async with tickets(tmp_path) as rig:
        key, body = await condor(rig)
        later, (far,) = await rig.near("SPY", 50, 2)
        _, (other,) = await rig.near("SPY", 20, 1)
        counting = (Leg(1, key, other, "call"), Leg(-2, later, far, "put"))
        not_counting = (Leg(0, key, other, "call"), Leg(-2, later, far, "put", out=True))
        asked = []
        for more in (counting, not_counting):
            made = await rig.service.create("SPY", beside(body, *more))
            view = await rig.shown(made.id)
            await rig.valued(view)
            status = rig.surface.status("SPY")
            asked.append((stated("chain"), stated("surface"), status.smiles, view._shown.asked))
            view.close()
            await rig.surface.until(lambda: rig.service.status().shown == 0)
        assert asked[0] == asked[1]
        chain, _, smiles, _ = asked[1]
        assert smiles == 2 and len({s.symbol for s in chain}) == 1 + 6


async def test_save_keeps_the_legs_that_do_not_count(tmp_path: Path) -> None:
    """Decided 2026-12-09: the saved body is the ticket as it stands, the snapshot has an entry
    for every leg in its order, and the rest of it, the name too, is of the legs that count. A
    ticket whose legs all do not count is saved as well: the record has legs."""
    async with tickets(tmp_path) as rig:
        service = rig.service
        key, body = await condor(rig)
        later, (far,) = await rig.near("SPY", 50, 2)
        with_them = beside(body, Leg(0, key, far, "call"), Leg(-2, later, far, "put", out=True))
        made = await service.create("SPY", with_them)
        view = await rig.shown(made.id)
        found = await rig.valued(view)
        await rig.until(view, lambda e: all(m.bid == m.bid for m in e.rows))
        saved = await rig.call(service.save(made.id))
        assert saved.body == with_them and saved.name == found.generated_name
        assert saved.name.startswith("Iron condor SPY ") and " / " not in saved.name
        snap = saved.snapshot
        assert snap is not None and len(snap["legs"]) == len(with_them.legs) == 6
        assert all(leg["bid"] is not None and leg["symbol"] for leg in snap["legs"])
        assert [x["key"] for x in snap["expirations"]] == [key]
        assert snap["totals"]["units"] == 1 and snap["totals"]["max_loss"] is not None
        # Load brings them back, flags and all.
        other = await service.create("SPY")
        assert (await service.load(other.id, 1, saved.id)).body == with_them
        view.close()

        nothing = Body((Leg(0, key, far, "call"), Leg(100, out=True)))
        parked = await service.create("SPY", nothing)
        view = await rig.shown(parked.id)
        empty = await rig.until(view, lambda e: e.rows[0].bid == e.rows[0].bid)
        assert empty.legs == () and len(empty.rows) == 2 and empty.payoff is None
        assert empty.generated_name == "New ticket"
        kept = await rig.call(service.save(parked.id))
        assert kept.name == "New ticket" and kept.body == nothing
        assert kept.snapshot is not None and len(kept.snapshot["legs"]) == 2
        assert kept.snapshot["expirations"] == [] and kept.snapshot["totals"]["mid"] is None
        view.close()
        bare = await service.create("SPY")
        with pytest.raises(TicketInvalid, match="empty"):  # a record without a leg, as before
            await service.save(bare.id)


async def test_the_bound_of_a_grid_is_of_the_legs_that_count(tmp_path: Path) -> None:
    """4 legs by 300 prices by 100 dates are the bound of 120,000 values. Three legs more that
    do not count are not in the grid, and do not count against its size."""
    async with tickets(tmp_path) as rig:
        key, body = await condor(rig)
        later, (far,) = await rig.near("SPY", 50, 2)
        more = (Leg(0, key, far, "call"), Leg(-2, later, far, "put", out=True), Leg(0))
        made = await rig.service.create("SPY", beside(body, *more))
        plain = await rig.service.create("SPY", body)
        view, bare = await rig.shown(made.id), await rig.shown(plain.id)
        await rig.valued(view)
        await rig.valued(bare)
        request = GridRequest(1.0, 2.0, 300, 100)
        found = await rig.service.grid(made.id, request)
        assert len(found.values) == 100 and found.horizon == key
        assert rig.service.grid_timings[-1][0] == 4 * 300 * 100
        assert differs(found, await rig.service.grid(plain.id, request), but=("at",)) is None
        with pytest.raises(TicketInvalid, match="at most 120,000 values"):
            await rig.service.grid(made.id, GridRequest(1.0, 2.0, 400, 100))
        view.close()
        bare.close()


async def test_below_a_price_is_asked_at_an_expiration_of_the_legs_that_count(
    tmp_path: Path,
) -> None:
    """A leg that does not count lies in an earlier expiration than the others: the question
    without an expiration is about the first of the legs that count, and the dates between are
    those around it. The earlier one is no expiration of the ticket."""
    async with tickets(tmp_path) as rig:
        service = rig.service
        early, (strike,) = await rig.near("SPY", 20, 0)
        later, (p1, c1) = await rig.near("SPY", 50, -5, 5)
        assert early < later
        legs = (
            Leg(-1, early, strike, "put", out=True),
            Leg(-1, later, p1, "put"),
            Leg(0, early, strike, "call"),
            Leg(-1, later, c1, "call"),
        )
        made = await service.create("SPY", Body(legs))
        view = await rig.shown(made.id)
        valued = await rig.valued(view)
        assert valued.payoff is not None and valued.payoff.horizon == later
        spot = valued.spot
        request = BelowRequest(spot - 30, spot + 30, prices=5, dates=3)
        found = await rig.call(service.below(made.id, request))
        assert found.expiration == later
        # The date in use lies half way to the later expiration: the expirations around it are
        # behind the earlier one, which a question at that one would not have reached.
        assert view._shown.dated and all(key > early for key in view._shown.dated)
        assert found.columns[-1].values is not None, found.columns[-1].reason
        with pytest.raises(TicketInvalid, match=f"{early} is no expiration of this ticket"):
            await rig.call(service.below(made.id, replace(request, expiration=early)))
        view.close()


async def test_stock_on_an_index_is_refused_at_any_quantity(tmp_path: Path) -> None:
    """A rule of the record: an index has no shares to step or to leave out. A ticket that a
    state file holds all the same says so only of shares that count."""
    async with tickets(tmp_path) as rig:
        service, store = rig.service, rig.surface.api.backend.store
        for shares in (Leg(0), Leg(100, out=True)):
            with pytest.raises(TicketInvalid, match="an index has no shares"):
                await rig.call(service.create("SPX", Body((shares,))))
        key, (strike,) = await rig.near("SPX", 20, 0, root="SPXW")
        said = "a stock leg on an index: an index has no shares"
        option = {"quantity": 1, "expiration": key, "strike": strike, "right": "call"}
        for ticket_id, shares, noted in (
            ("0123456789ab", {"quantity": 100, "out": True}, False),
            ("0123456789ac", {"quantity": 100}, True),
        ):
            doc = {"v": 1, "legs": [option, shares], "name": None, "limit": None, "basis": "cost"}
            now = rig.surface.api.backend.market.now()
            await store.write(
                lambda conn, i=ticket_id, d=doc, at=now: add_ticket(conn, i, "fake", "SPX", d, at)
            )
            view = await rig.shown(ticket_id)
            found = await rig.until(view, lambda e: e.rows[0].bid == e.rows[0].bid)
            assert (said in found.notes) == noted, found.notes
            view.close()


async def test_the_ticket_is_evaluated_again_at_the_stop_of_a_leg_that_counts(
    tmp_path: Path,
) -> None:
    """The alarm of 2026-12-08 reads the expirations of the legs that count: a leg at zero in an
    expiration that stops trading in a minute asks for no evaluation then."""
    stops = datetime(2026, 12, 17, 21, 15, tzinfo=UTC)
    async with tickets(tmp_path, BEFORE_THE_STOP) as rig:
        soon, (strike,) = await rig.near("SPX", 0, -3, root="SPX")
        assert soon == "SPX:2026-12-18"
        later, (other,) = await rig.near("SPX", 20, -3, root="SPXW")
        counting = await rig.service.create(
            "SPX", Body((Leg(-1, soon, strike, "put"), Leg(-1, later, other, "put")))
        )
        not_counting = await rig.service.create(
            "SPX", Body((Leg(0, soon, strike, "put"), Leg(-1, later, other, "put")))
        )
        view, bare = await rig.shown(counting.id), await rig.shown(not_counting.id)
        await rig.until(view, lambda e: view._shown.alarm_at is not None, seconds=20)
        assert view._shown.alarm_at == stops
        assert bare._shown.alarm_at is None or bare._shown.alarm_at > stops
        view.close()
        bare.close()
