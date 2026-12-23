"""The tickets over the API (WP-1.3): the routes of the working tickets and the saved copies
(STO-05, WB-09), the ``ticket`` topic, the grid (PRC-09) and the selection that several windows
follow (API-07), on the fake broker."""

import asyncio
import math
import os
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from s3t.broker.fake.clock import VirtualClock
from s3t.broker.interface import NotFound
from s3t.store.settings import all_settings
from s3t.store.watchlists import see_symbol
from s3t.wire.v1 import channel_pb2 as pb
from s3t.wire.v1 import ticket_pb2 as wire
from s3t.wire.v1.chain_pb2 import GREEKS_SOURCE_OWN, GREEKS_SOURCE_SURFACE

from .conftest import ASOF, FAKE, ApiRig, Socket, make_config, running

pytestmark = pytest.mark.anyio

NY_DAY = ASOF.date()
FAKE_SOURCE = "fake"


async def call(rig: ApiRig, work: Any) -> Any:
    """Await something that waits on the clock: a read from the broker at the client's rate, a
    wait for quotes. 200 s of the clock at most. Nothing of it is a worker's real time: the rig
    runs the tasks of the pool in place (2026-12-20)."""
    task = asyncio.ensure_future(work)
    for _ in range(400):
        if task.done():
            return task.result()
        await rig.pass_time(0.5)
    task.cancel()
    raise AssertionError("it did not come in time")


async def near(rig: ApiRig, symbol: str, days: int, *offsets: int) -> tuple[str, list[float]]:
    """The key of the first expiration that far ahead and its strikes at these steps from the
    money."""
    chain = await call(rig, rig.backend.instruments.chain(symbol))
    e = next(e for e in chain.expirations if (e.expiration_date - NY_DAY).days >= days)
    spot = rig.fake.dxlink.ticks.price(symbol, rig.backend.market.now())
    assert spot is not None
    at = min(range(len(e.strikes)), key=lambda i: abs(e.strikes[i] - spot))
    return f"{e.root}:{e.expiration_date.isoformat()}", [e.strikes[at + o] for o in offsets]


def leg(quantity: int, key: str, strike: float, right: str, **more: Any) -> dict[str, Any]:
    return {"quantity": quantity, "expiration": key, "strike": strike, "right": right, **more}


async def condor(rig: ApiRig) -> tuple[str, list[dict[str, Any]]]:
    key, (p1, p2, c1, c2) = await near(rig, "SPY", 20, -6, -4, 4, 6)
    legs = [leg(1, key, p1, "put"), leg(-1, key, p2, "put")]
    return key, legs + [leg(-1, key, c1, "call"), leg(1, key, c2, "call")]


async def create(rig: ApiRig, underlying: str, legs: list[dict[str, Any]], **more: Any) -> dict:
    body = {"underlying": underlying, "body": {"legs": legs, **more}}
    answer = await rig.http.post("/api/tickets", json=body)
    assert answer.status_code == 201, answer.text
    return answer.json()


async def last(
    rig: ApiRig, socket: Socket, number: int, done: Callable[[wire.Ticket], bool]
) -> wire.Ticket:
    """Let time pass until the latest message of a ticket subscription makes ``done`` true. 120 s
    of the clock at most, for what the clock brings: the documents at the client's rate, the
    quotes, the timers of the services. Until 2026-12-20 the first market-implied value came
    after 42 to 45 of them, which were the half second a worker process takes to start; the rig
    runs the tasks of the pool in place now."""
    for _ in range(240):
        messages = socket.of(number)
        if messages and messages[-1].WhichOneof("body") == "ticket" and done(messages[-1].ticket):
            return messages[-1].ticket
        await rig.pass_time(0.5)
    raise AssertionError(f"it did not come in time: {socket.of(number)[-1:]}")


def valued(ticket: wire.Ticket) -> bool:
    return ticket.HasField("payoff") and all(m.HasField("mid") for m in ticket.leg)


# ---------------------------------------------------------------------- the routes


async def test_a_ticket_over_rest(rig: ApiRig) -> None:
    await rig.log_in()
    key, legs = await condor(rig)
    empty = (await rig.http.post("/api/tickets", json={"underlying": "SPY"})).json()
    assert empty["revision"] == 1 and len(empty["id"]) == 12
    assert empty["body"] == {"legs": [], "name": None, "limit": None, "basis": "cost"}
    path = f"/api/tickets/{empty['id']}"
    assert (await rig.http.get(path)).json() == empty

    edit = {"revision": 1, "body": {"legs": legs, "limit": 1.5, "name": " Mine "}}
    changed = await rig.http.put(path, json=edit)
    assert changed.status_code == 200, changed.text
    ticket = changed.json()
    assert ticket["revision"] == 2 and ticket["body"]["name"] == "Mine"
    assert ticket["body"]["limit"] == 1.5 and len(ticket["body"]["legs"]) == 4
    assert ticket["body"]["legs"][0] == {**legs[0], "held": False, "cost": None, "out": False}
    assert ticket["created_at"] == empty["created_at"]

    # The second window edits the revision it knows, and is refused.
    late = await rig.http.put(path, json={"revision": 1, "body": {"legs": []}})
    assert (late.status_code, late.json()["code"]) == (409, "conflict")
    assert "revision 2" in late.json()["message"]
    assert (await rig.http.get(path)).json() == ticket

    listed = (await rig.http.get("/api/tickets", params={"underlying": "SPY"})).json()
    assert [t["id"] for t in listed["tickets"]] == [ticket["id"]]
    assert (await rig.http.get("/api/tickets", params={"underlying": "AAPL"})).json() == {
        "tickets": []
    }
    assert (await rig.http.delete(path)).status_code == 204
    gone = await rig.http.get(path)
    assert (gone.status_code, gone.json()["code"]) == (404, "ticket")
    assert (await rig.http.delete(path)).status_code == 404


async def test_a_leg_at_zero_and_a_leg_left_out_over_rest(rig: ApiRig) -> None:
    """WP-1.6Z (decided 2026-12-09): a record holds a leg at zero and a leg that is left out
    with its quantity. Until then a quantity of 0 was answered 422, "a quantity is not zero"."""
    await rig.log_in()
    _, legs = await condor(rig)
    stated = [
        {**legs[0], "quantity": 0},
        {**legs[1], "out": True},
        {"quantity": 0, "held": True, "cost": 98.4, "out": True},
        legs[2],
    ]
    made = await rig.http.post("/api/tickets", json={"underlying": "SPY", "body": {"legs": stated}})
    assert made.status_code < 300, made.text
    ticket = made.json()
    kept = [(leg["quantity"], leg["out"]) for leg in ticket["body"]["legs"]]
    assert kept == [
        (0, False),
        (legs[1]["quantity"], True),
        (0, True),
        (legs[2]["quantity"], False),
    ]
    path = f"/api/tickets/{ticket['id']}"
    assert (await rig.http.get(path)).json() == ticket
    # Back in: the flag is a field of the leg as any other.
    again = [{**leg, "out": False} for leg in ticket["body"]["legs"]]
    changed = await rig.http.put(path, json={"revision": 1, "body": {"legs": again}})
    assert changed.status_code == 200, changed.text
    assert not any(leg["out"] for leg in changed.json()["body"]["legs"])
    assert (await rig.http.delete(path)).status_code == 204


async def test_a_stock_leg_on_an_index_is_refused(rig: ApiRig) -> None:
    await rig.log_in()
    body = {"underlying": "SPX", "body": {"legs": [{"quantity": 100}]}}
    answer = await rig.http.post("/api/tickets", json=body)
    assert (answer.status_code, answer.json()["code"]) == (422, "invalid"), answer.text
    assert "an index has no shares" in answer.json()["message"]


@pytest.mark.parametrize(
    "body,why",
    [
        ({"underlying": ""}, "symbol"),
        ({"underlying": "SPY", "body": {"legs": [{"quantity": 1000001}]}}, "at most 1000000"),
        ({"underlying": "SPY", "body": {"legs": [{"quantity": 1, "strike": 5}]}}, "no strike"),
        ({"underlying": "SPY", "body": {"legs": [{"quantity": 1, "side": "buy"}]}}, "side"),
        ({"underlying": "SPY", "body": {"legs": [{"quantity": 1.5}]}}, "quantity"),
        ({"underlying": "SPY", "body": {"basis": "then"}}, "basis"),
        ({"underlying": "SPY", "account": "x"}, "account"),
        ({}, "underlying"),
    ],
)
async def test_what_is_no_ticket_is_refused(rig: ApiRig, body: dict[str, Any], why: str) -> None:
    await rig.log_in()
    answer = await rig.http.post("/api/tickets", json=body)
    assert (answer.status_code, answer.json()["code"]) == (422, "invalid"), answer.text
    assert why in answer.json()["message"]


# ---------------------------------------------------------------------- the topic


async def test_the_ticket_topic_sends_the_whole_ticket(rig: ApiRig) -> None:
    await rig.log_in()
    key, legs = await condor(rig)
    ticket = await create(rig, "SPY", legs)
    socket = await rig.socket()
    number = socket.subscribe(ticket={"id": ticket["id"]})
    found = await last(rig, socket, number, valued)
    message = socket.of(number)[-1]
    assert message.snapshot and all(m.snapshot for m in socket.of(number))

    assert (found.id, found.underlying, found.revision) == (ticket["id"], "SPY", 1)
    assert not found.HasField("name") and found.generated_name.startswith("Iron condor SPY ")
    assert found.strategy == "Iron condor" and found.basis == wire.TICKET_BASIS_COST
    assert not found.HasField("limit") and found.spot > 0 and found.spot_source == "quote"
    assert [m.quantity for m in found.leg] == [1, -1, -1, 1]
    for sent, asked in zip(found.leg, legs, strict=True):
        assert (sent.expiration, sent.strike) == (key, asked["strike"])
        assert sent.right == (
            wire.TICKET_RIGHT_CALL if asked["right"] == "call" else wire.TICKET_RIGHT_PUT
        )
        assert sent.symbol and sent.multiplier == 100 and sent.date == key.split(":")[1]
        assert 0 < sent.bid <= sent.mid <= sent.ask and sent.entry == sent.mid
        assert sent.HasField("settles_at_us") and not sent.held and not sent.HasField("cost")
    own = await last(
        rig, socket, number, lambda t: all(m.iv_source == wire.IV_SOURCE_OWN for m in t.leg)
    )
    assert all(m.greeks_source == GREEKS_SOURCE_OWN and m.iv > 0 for m in own.leg)
    totals = own.totals
    mids = [m.mid for m in own.leg]
    assert totals.mid == pytest.approx(mids[1] + mids[2] - mids[0] - mids[3])
    assert (totals.units, totals.per) == (1, 100.0) and not totals.limit_entered
    assert totals.limit == totals.mid and totals.natural < totals.mid
    assert totals.HasField("delta") and totals.HasField("theta") and totals.extrinsic > 0
    payoff = own.payoff
    assert payoff.exact and payoff.horizon == key and len(payoff.breakeven) == 2
    assert payoff.max_profit == pytest.approx(100 * totals.mid)
    assert not payoff.profit_unlimited and not payoff.loss_unlimited
    assert own.margin.method == "Reg-T estimate, tastytrade rules"
    assert own.margin.requirement == pytest.approx(payoff.max_profit - payoff.max_loss)
    assert own.margin.effect == pytest.approx(-payoff.max_loss)
    assert own.european_formula  # PRC-10: SPY's options are American

    # The platform mode's numbers come with the ticket, each with its model (WP-1.4, GEN-06).
    replica = [n for n in own.probability if n.model == "tastytrade_replica"]
    numbers = {n.kind: n for n in replica}
    assert list(numbers) == [
        wire.PROBABILITY_KIND_POP,
        wire.PROBABILITY_KIND_P50,
        wire.PROBABILITY_KIND_CVAR,
    ]
    assert all(n.version == "0.1" for n in replica)
    # The market-implied model's numbers stand before them, under their own name (part 2): POP,
    # the expected P/L and CVaR, then a `below` and a `touch` for each short strike and
    # breakeven. Nothing of the broker's IV figures is in them.
    implied = [n for n in own.probability if n.model == "market_implied"]
    assert list(own.probability) == [*implied, *replica]
    assert [n.kind for n in implied[:3]] == [
        wire.PROBABILITY_KIND_POP,
        wire.PROBABILITY_KIND_EXPECTED_PL,
        wire.PROBABILITY_KIND_CVAR,
    ]
    assert all(not n.HasField("iv_time_us") for n in implied)
    # Until the surface has its first fit they say why they have no value; then they have one.
    fitted = await last(
        rig,
        socket,
        number,
        lambda t: any(n.model == "market_implied" and n.HasField("value") for n in t.probability),
    )
    implied = [n for n in fitted.probability if n.model == "market_implied"]
    assert all(n.HasField("value") and n.assumption and not n.reason for n in implied)
    assert all(not n.HasField("iv_time_us") and n.HasField("horizon_us") for n in implied)
    assert 0 < implied[0].value < 100 and implied[2].value <= implied[1].value
    levels = implied[3:]
    assert levels and {n.kind for n in levels} == {
        wire.PROBABILITY_KIND_BELOW,
        wire.PROBABILITY_KIND_TOUCH,
    }
    assert all(n.HasField("level") and n.level_of for n in levels)
    pop = numbers[wire.PROBABILITY_KIND_POP]
    assert 0 < pop.value < 100 and not pop.reason and pop.data_time_us == own.data_time_us
    assert pop.HasField("iv_time_us") and not pop.HasField("paths") and pop.assumption
    # The simulation is a task of its own, and its numbers come with the evaluation after it.
    # Until 2026-12-20 this said "there, or not yet": the task ran in a worker process in real
    # time, and whether it was back hung on the machine. The rig runs it in place.
    simulated = await last(
        rig,
        socket,
        number,
        lambda t: all(
            n.HasField("value") for n in t.probability if n.model == "tastytrade_replica"
        ),
    )
    numbers = {n.kind: n for n in simulated.probability if n.model == "tastytrade_replica"}
    for kind in (wire.PROBABILITY_KIND_P50, wire.PROBABILITY_KIND_CVAR):
        found = numbers[kind]
        assert found.paths == 2000 and not found.reason
        assert 0 < found.data_time_us <= simulated.data_time_us


async def test_the_simulation_of_a_ticket_comes_back_from_a_worker_process(
    tmp_path: Path, clock: VirtualClock
) -> None:
    """A test through the real pool, with the one of the surface's fits in ``test_health.py``:
    the rig runs the pool's tasks in place, so only here the inputs of the simulation and the
    replica's rules cross to a worker process and its numbers come back. The clock is the
    test's and the worker takes real time: the test lets both pass, and its bound is of real
    time and generous, since the machine may be loaded. Nothing is counted on the clock."""
    async with running(make_config(tmp_path), clock, real_pool=True) as rig:
        await rig.up()
        await rig.log_in()
        _, legs = await condor(rig)
        ticket = await create(rig, "SPY", legs)
        socket = await rig.socket()
        number = socket.subscribe(ticket={"id": ticket["id"]})

        def simulated() -> dict[Any, wire.Probability]:
            messages = socket.of(number)
            sent = messages[-1].ticket.probability if messages else ()
            replica = {n.kind: n for n in sent if n.model == "tastytrade_replica"}
            done = replica and all(n.HasField("value") for n in replica.values())
            return replica if done else {}

        async with asyncio.timeout(180):
            while not simulated():
                await rig.pass_time(1)
                await asyncio.sleep(0.02)
        numbers = simulated()
        for kind in (wire.PROBABILITY_KIND_P50, wire.PROBABILITY_KIND_CVAR):
            assert numbers[kind].paths == 2000 and not numbers[kind].reason
        pool = rig.backend.pool.status()
        assert pool.started_at is not None and pool.done >= 1
        assert (pool.failed, pool.broken) == (0, 0)
        pids = rig.backend.pool.pids()
        assert pids and os.getpid() not in pids
        await socket.close()


async def test_two_windows_follow_one_ticket(rig: ApiRig) -> None:
    """API-07: an edit that one window makes reaches the other."""
    await rig.log_in()
    key, legs = await condor(rig)
    ticket = await create(rig, "SPY", legs)
    one, two = await rig.socket(), await rig.socket(subprotocol="s3t.v1.json")
    first = one.subscribe(ticket={"id": ticket["id"]})
    second = two.subscribe(ticket={"id": ticket["id"]})
    await last(rig, one, first, valued)
    await last(rig, two, second, valued)
    assert rig.backend.tickets.status().shown == 1  # one evaluation serves both

    # A short call alone: the loss is unlimited, and that is no number (PRC-08).
    edit = {"revision": 1, "body": {"legs": [legs[2]], "limit": 0.5, "basis": "now"}}
    assert (await rig.http.put(f"/api/tickets/{ticket['id']}", json=edit)).status_code == 200
    for socket, number in ((one, first), (two, second)):
        found = await last(rig, socket, number, lambda t: t.revision == 2 and valued(t))
        assert len(found.leg) == 1 and found.strategy == "Short call"
        assert found.limit == 0.5 and found.totals.limit_entered and found.totals.limit == 0.5
        assert found.basis == wire.TICKET_BASIS_NOW
        assert found.payoff.loss_unlimited and not found.payoff.HasField("max_loss")
        assert found.payoff.max_profit == pytest.approx(50.0)
        assert found.totals.pnl == pytest.approx(100 * (0.5 - found.totals.mid))
    assert '"lossUnlimited":true' in str(two.raw[-1]).replace(" ", "")

    # A deleted ticket ends its subscriptions, with the reason.
    assert (await rig.http.delete(f"/api/tickets/{ticket['id']}")).status_code == 204
    await rig.pass_time(1)
    for socket, number in ((one, first), (two, second)):
        refused = socket.of(number)[-1].refused
        assert (refused.kind, refused.reason) == (pb.REFUSAL_KIND_INVALID, "the ticket was deleted")
    await rig.pass_time(1)
    assert rig.backend.tickets.status().shown == 0


async def test_a_ticket_that_is_not_there_is_refused(rig: ApiRig) -> None:
    await rig.log_in()
    socket = await rig.socket()
    for asked in ({"id": "0" * 12}, {"id": ""}, {"id": "x" * 65}):
        number = socket.subscribe(ticket=asked)
        await rig.pass_time(1)
        refused = socket.of(number)[-1].refused
        assert refused.kind == pb.REFUSAL_KIND_INVALID
        assert "ticket" in refused.reason


async def test_a_leg_without_a_bid_is_estimated_on_the_wire(rig: ApiRig) -> None:
    """The review of 2026-11-28, decided by the owner: a leg without a usable mid takes the
    model's value at the smile's IV, and the leg and the ticket say so."""
    await rig.log_in()
    chain = await call(rig, rig.backend.instruments.chain("SPY"))
    e = next(e for e in chain.expirations if (e.expiration_date - NY_DAY).days >= 20)
    key, (p1, p2, c1) = await near(rig, "SPY", 20, -6, -4, 4)
    legs = [leg(1, key, p1, "put"), leg(-1, key, p2, "put")]
    legs += [leg(-1, key, c1, "call"), leg(1, key, e.strikes[-1], "call")]  # the highest strike
    ticket = await create(rig, "SPY", legs)
    socket = await rig.socket()
    number = socket.subscribe(ticket={"id": ticket["id"]})
    found = await last(rig, socket, number, valued)
    far = found.leg[3]
    assert far.estimated and found.estimated
    assert [m.estimated for m in found.leg[:3]] == [False, False, False]
    assert not far.bid > 0 and far.HasField("ask") and 0 < far.mid <= far.ask
    assert far.iv_source == wire.IV_SOURCE_SURFACE and far.iv > 0
    assert far.greeks_source == GREEKS_SOURCE_SURFACE
    assert far.HasField("delta") and far.HasField("theta") and far.entry == far.mid
    assert far.note.startswith("no bid: the model's value at the smile's IV")
    assert found.leg[0].greeks_source == GREEKS_SOURCE_OWN and not found.leg[0].note
    assert found.totals.HasField("mid") and found.HasField("payoff")
    assert found.margin.HasField("requirement")
    assert any(n.startswith("estimated: 1 leg has no usable mid") for n in found.note)
    path = f"/api/tickets/{ticket['id']}/grid"
    query = {"low": 500.0, "high": 700.0, "prices": 5, "dates": 3}
    answer = await call(rig, rig.http.post(path, json=query))
    assert answer.status_code == 200 and answer.json()["estimated"] is True
    saved = await call(rig, rig.http.post(f"/api/tickets/{ticket['id']}/save"))
    copy = await rig.http.get(f"/api/saved-tickets/{saved.json()['id']}")
    assert copy.json()["snapshot"]["estimated"] is True
    assert copy.json()["snapshot"]["legs"][3]["estimated"] is True
    await socket.close()


# ---------------------------------------------------------------------- the grid


async def test_the_grid_route(rig: ApiRig) -> None:
    await rig.log_in()
    key, legs = await condor(rig)
    ticket = await create(rig, "SPY", legs)
    socket = await rig.socket()
    number = socket.subscribe(ticket={"id": ticket["id"]})
    found = await last(
        rig, socket, number, lambda t: valued(t) and all(m.HasField("iv") for m in t.leg)
    )
    # The bounds of its questions, the defaults here (WP-1.7R, part 2).
    bounds = found.grid_bounds
    assert (bounds.prices, bounds.dates, bounds.values) == (400, 100, 120_000)
    path = f"/api/tickets/{ticket['id']}/grid"
    spot = found.spot
    query = {"low": round(spot * 0.8, 2), "high": round(spot * 1.2, 2), "prices": 200, "dates": 60}
    answer = await call(rig, rig.http.post(path, json=query))
    assert answer.status_code == 200, answer.text
    grid = answer.json()
    assert len(grid["prices"]) == 200 and len(grid["instants"]) == 60
    assert len(grid["values"]) == 60 and all(len(row) == 200 for row in grid["values"])
    assert grid["horizon"] == key and grid["prices"][0] == query["low"]
    assert all(math.isfinite(v) for row in grid["values"] for v in row)
    assert max(grid["values"][-1]) == pytest.approx(found.payoff.max_profit, abs=2.0)
    assert min(grid["values"][-1]) == pytest.approx(found.payoff.max_loss, abs=2.0)

    shifted = await call(rig, rig.http.post(path, json={**query, "shift": 3, "shifts": {key: 5}}))
    assert shifted.status_code == 200
    assert shifted.json()["values"][0] != grid["values"][0]
    assert shifted.json()["values"][-1] == pytest.approx(grid["values"][-1], abs=2.0)

    for bad, why in (
        ({**query, "prices": 401}, "prices"),
        ({**query, "low": 900, "high": 100}, "rises"),
        ({**query, "steps": 3}, "steps"),
        ({"low": 1}, "high"),
    ):
        refused = await rig.http.post(path, json=bad)
        assert (refused.status_code, refused.json()["code"]) == (422, "invalid"), refused.text
        assert why in refused.json()["message"]
    assert (await rig.http.post("/api/tickets/000000000000/grid", json=query)).status_code == 404
    assert rig.backend.tickets.status().grids == 2

    # A ticket that cannot be valued says why.
    stale = await create(rig, "SPY", [leg(1, "SPY:2020-01-17", 300.0, "call")])
    answer = await call(rig, rig.http.post(f"/api/tickets/{stale['id']}/grid", json=query))
    assert (answer.status_code, answer.json()["code"]) == (503, "not_valued")
    assert "no open expiration SPY:2020-01-17" in answer.json()["message"]


async def spx_ticket(
    rig: ApiRig, socket: Socket, legs: Callable[[str], list[dict[str, Any]]], limit: float
) -> tuple[str, float]:
    """A ticket of the fake's SPX at an expiration three weeks ahead or more, once every leg
    has its IV: its id and the price of the underlying. The fake lists the strikes of SPX on 5
    around 6,000."""
    chain = await call(rig, rig.backend.instruments.chain("SPX"))
    e = next(e for e in chain.expirations if (e.expiration_date - NY_DAY).days >= 20)
    assert {6000.0, 6005.0, 6010.0, 6015.0, 6020.0, 6030.0} <= set(e.strikes)
    key = f"{e.root}:{e.expiration_date.isoformat()}"
    ticket = await create(rig, "SPX", legs(key), limit=limit)
    number = socket.subscribe(ticket={"id": ticket["id"]})
    found = await last(
        rig, socket, number, lambda t: valued(t) and all(m.HasField("iv") for m in t.leg)
    )
    return ticket["id"], found.spot


async def test_the_grid_puts_the_strikes_that_count_among_its_prices(rig: ApiRig) -> None:
    """The review of 2026-12-14 (WP-1.7R, part 2): with strikes on 5 and a range of ±20 % no
    step of the page's ladder keeps 400 prices, the grid is 400 evenly spaced prices, and the
    line at expiry through them cuts the kinks: a butterfly 6000/6005/6010 at a debit of 0.40
    read $62, $174 and $109 at its strikes, where it pays -$40, $460 and -$40. Asked with
    ``strikes``, the answer has the strikes among its prices."""
    await rig.log_in()
    socket = await rig.socket()

    def butterfly(key: str) -> list[dict[str, Any]]:
        return [
            leg(1, key, 6000.0, "call"),
            leg(-2, key, 6005.0, "call"),
            leg(1, key, 6010.0, "call"),
            # The legs are those that count: neither of these two adds a price.
            leg(0, key, 6020.0, "call"),
            leg(1, key, 6015.0, "call", out=True),
        ]

    ticket, spot = await spx_ticket(rig, socket, butterfly, -0.40)
    path = f"/api/tickets/{ticket}/grid"
    query = {"low": round(spot * 0.8, 2), "high": round(spot * 1.2, 2), "prices": 400, "dates": 61}
    plain = (await call(rig, rig.http.post(path, json=query))).json()
    # Not asked for: the evenly spaced prices alone, as before.
    assert plain["prices"] == np.linspace(query["low"], query["high"], 400).tolist()
    assert not {6000.0, 6005.0, 6010.0} & set(plain["prices"])

    answer = await call(rig, rig.http.post(path, json={**query, "strikes": True}))
    assert answer.status_code == 200, answer.text
    exact = answer.json()
    prices, at_expiry = exact["prices"], exact["values"][-1]
    assert [at_expiry[prices.index(k)] for k in (6000.0, 6005.0, 6010.0)] == [-40.0, 460.0, -40.0]
    assert 6015.0 not in prices and 6020.0 not in prices
    # On top of the count that was asked, each price once, rising; the rest is what it was.
    assert len(prices) == 403 and all(a < b for a, b in zip(prices, prices[1:], strict=False))
    assert [p for p in prices if p not in (6000.0, 6005.0, 6010.0)] == plain["prices"]
    assert len(exact["values"]) == 61 and all(len(row) == 403 for row in exact["values"])
    assert (max(at_expiry), min(at_expiry)) == (460.0, -40.0)

    # A strike outside the range adds no price, and one that is a price already is not there
    # twice.
    narrow = {"low": 6002.0, "high": 6008.0, "prices": 5, "dates": 2, "strikes": True}
    inside = (await call(rig, rig.http.post(path, json=narrow))).json()
    assert inside["prices"] == [6002.0, 6003.5, 6005.0, 6006.5, 6008.0]
    assert inside["values"][-1][2] == 460.0

    # A vertical of 5 contracts at a debit of 10.00: -$5,000 at its long strike, $7,500 at
    # its short one. It was $751 off at ±20 %.
    def vertical(key: str) -> list[dict[str, Any]]:
        return [leg(5, key, 6005.0, "call"), leg(-5, key, 6030.0, "call")]

    ticket, spot = await spx_ticket(rig, socket, vertical, -10.00)
    answer = await call(
        rig, rig.http.post(f"/api/tickets/{ticket}/grid", json={**query, "strikes": True})
    )
    assert answer.status_code == 200, answer.text
    prices, at_expiry = answer.json()["prices"], answer.json()["values"][-1]
    assert [at_expiry[prices.index(k)] for k in (6005.0, 6030.0)] == [-5000.0, 7500.0]
    assert len(prices) == 402
    await socket.close()


async def test_a_grid_of_the_cheap_stock(rig: ApiRig) -> None:
    """The fake's stock at 25 (WP-1.7R, part 2): a ticket of it is valued, and its strikes on
    0.5 are among the prices of its grid."""
    await rig.log_in()
    socket = await rig.socket()
    key, (low, middle, high) = await near(rig, "T", 20, -1, 0, 1)
    assert (middle - low, high - middle) == (0.5, 0.5) and 22.5 <= low and high <= 27.5
    legs = [leg(1, key, low, "call"), leg(-2, key, middle, "call"), leg(1, key, high, "call")]
    ticket = await create(rig, "T", legs, limit=-0.10)
    number = socket.subscribe(ticket={"id": ticket["id"]})
    found = await last(
        rig, socket, number, lambda t: valued(t) and all(m.HasField("iv") for m in t.leg)
    )
    assert 20.0 < found.spot < 30.0 and found.payoff.max_profit == pytest.approx(40.0)
    query = {"low": 20.03, "high": 29.97, "prices": 400, "dates": 61, "strikes": True}
    answer = await call(rig, rig.http.post(f"/api/tickets/{ticket['id']}/grid", json=query))
    assert answer.status_code == 200, answer.text
    prices, at_expiry = answer.json()["prices"], answer.json()["values"][-1]
    assert [at_expiry[prices.index(k)] for k in (low, middle, high)] == [-10.0, 40.0, -10.0]
    assert len(prices) == 403
    await socket.close()


async def test_the_grid_says_where_a_shift_was_held_at_the_floor(rig: ApiRig) -> None:
    """The review of 2026-12-14 (WP-1.7R, part 2): a shifted IV is floored at one volatility
    point, and the answer had no word for it. It names each expiration with a leg that was
    held. The values to the cent are in ``tests/analysis/test_ticket.py``."""
    await rig.log_in()
    socket = await rig.socket()
    near_key, (strike,) = await near(rig, "SPY", 14, 0)
    far_key, _ = await near(rig, "SPY", 40, 0)
    assert near_key != far_key
    legs = [leg(-1, near_key, strike, "call"), leg(1, far_key, strike, "call")]
    ticket = await create(rig, "SPY", legs)
    number = socket.subscribe(ticket={"id": ticket["id"]})
    found = await last(
        rig, socket, number, lambda t: valued(t) and all(m.HasField("iv") for m in t.leg)
    )
    assert all(0.05 < m.iv < 0.60 for m in found.leg)  # far from the floor, below 99 points
    path = f"/api/tickets/{ticket['id']}/grid"
    query = {"low": strike * 0.9, "high": strike * 1.1, "prices": 5, "dates": 3}

    async def floored(**shifts: Any) -> list[dict[str, Any]]:
        answer = await call(rig, rig.http.post(path, json={**query, **shifts}))
        assert answer.status_code == 200, answer.text
        return answer.json()["floored"]

    assert await floored() == []
    assert await floored(shift=3) == []
    one = {"held": 1, "legs": 1, "floor": 1.0}
    assert await floored(shift=-99) == [
        {"expiration": near_key, **one},
        {"expiration": far_key, **one},
    ]
    # With a shift per expiration, the answer says which.
    assert await floored(shifts={far_key: -99}) == [{"expiration": far_key, **one}]
    assert await floored(shift=-99, shifts={far_key: 0}) == [{"expiration": near_key, **one}]
    await socket.close()


async def test_a_ticket_says_the_bounds_of_its_questions(
    tmp_path: Path, clock: VirtualClock
) -> None:
    """WP-1.7R, part 2 (from WP-1.7, part A, B1): the page held the bounds of a grid as
    constants, the backend's defaults, and a smaller bound configured was a 422 on its panel.
    They are in every message of the ticket (the defaults: ``test_the_grid_route``)."""
    small = FAKE + "[ticket]\ngrid_prices = 50\ngrid_dates = 20\ngrid_values = 3000\n"
    async with running(make_config(tmp_path, small), clock) as rig:
        await rig.up()
        await rig.log_in()
        _, legs = await condor(rig)
        ticket = await create(rig, "SPY", legs)
        socket = await rig.socket()
        number = socket.subscribe(ticket={"id": ticket["id"]})
        first = await last(rig, socket, number, lambda t: True)
        bounds = first.grid_bounds
        assert (bounds.prices, bounds.dates, bounds.values) == (50, 20, 3000)
        found = await last(
            rig, socket, number, lambda t: valued(t) and all(m.HasField("iv") for m in t.leg)
        )
        assert found.grid_bounds == bounds
        # They are the bounds that the routes refuse by: four legs by 50 prices by 15 dates.
        path = f"/api/tickets/{ticket['id']}"
        query = {"low": 500.0, "high": 700.0, "prices": 50, "dates": 15}
        answer = await call(rig, rig.http.post(f"{path}/grid", json=query))
        assert answer.status_code == 200, answer.text
        for more, why in (({"prices": 51}, "2 to 50 prices"), ({"dates": 16}, "3,000 values")):
            refused = await rig.http.post(f"{path}/grid", json={**query, **more})
            assert refused.status_code == 422 and why in refused.json()["message"], refused.text
        refused = await rig.http.post(f"{path}/below", json={**query, "prices": 51})
        assert refused.status_code == 422 and "2 to 50 prices" in refused.json()["message"]
        # The strikes come on top: this grid has 3,000 values at its evenly spaced prices.
        exact = await call(rig, rig.http.post(f"{path}/grid", json={**query, "strikes": True}))
        assert exact.status_code == 200, exact.text
        assert len(exact.json()["prices"]) == 54
        await socket.close()


# ------------------------------------------------- a ticket that no window shows (WP-1.8, part 2)


# These four count a wait on the clock (5 s from when the service began to hold the ticket). They
# rest on the rig running the pool's tasks in place: a worker of the real pool answers in real
# time, and how many seconds of the test's clock a fit takes would hang on the machine (4 grids
# of SPX of 24 were refused on it, 2026-12-19). Until 2026-12-20 they had a fixture of their own
# for that, `steady`; the rig does it for every test now.


async def unshown(rig: ApiRig) -> list[dict[str, Any]]:
    """Eight tickets of two underlyings that no window shows, each on contracts of its own."""
    made = []
    for symbol in ("SPY", "SPX"):
        key, strikes = await near(rig, symbol, 20, -9, -7, -5, -3, 3, 5, 7, 9)
        for low, high in zip(strikes[:4], strikes[4:], strict=True):
            made.append(
                await create(rig, symbol, [leg(-1, key, low, "put"), leg(1, key, high, "call")])
            )
    return made


def wide(ticket: dict[str, Any]) -> dict[str, Any]:
    strike = ticket["body"]["legs"][0]["strike"]
    return {"low": round(strike * 0.8, 2), "high": round(strike * 1.2, 2), "prices": 20, "dates": 3}


async def at_once(rig: ApiRig, work: Any) -> Any:
    """An answer for which no time passes on the clock: the store's thread works in real time."""
    before = rig.clock.monotonic()
    answer = await asyncio.wait_for(work, 5)
    assert rig.clock.monotonic() == before
    return answer


async def test_a_grid_of_a_ticket_that_no_window_shows_waits_for_its_quotes(rig: ApiRig) -> None:
    """Decision 10 of the scope of WP-1.8. A question about a ticket begins to hold it, and
    waited for its first evaluation, which comes with the chain's first words and before the
    ticket's quotes: 24 grids of 24 were refused over REST (2026-12-19), "no price", "no IV",
    "no settlement instant or no forward yet"."""
    await rig.log_in()
    refused = []
    for ticket in await unshown(rig):
        for _ in range(3):
            path = f"/api/tickets/{ticket['id']}/grid"
            answer = await call(rig, rig.http.post(path, json=wide(ticket)))
            if answer.status_code != 200:
                refused.append(answer.json()["message"])
    assert refused == []
    assert rig.backend.tickets.status().grids == 24 and rig.backend.tickets.status().shown == 0


async def test_a_save_and_a_probability_of_a_ticket_that_no_window_shows_wait_too(
    rig: ApiRig,
) -> None:
    """A save kept the context of a ticket whose quotes had not come: its legs without a
    price. The probability below a price is answered when the ticket can be valued, and says
    what it still lacks then, as before."""
    await rig.log_in()
    first, second, *_ = await unshown(rig)
    saved = await call(rig, rig.http.post(f"/api/tickets/{first['id']}/save"))
    assert saved.status_code == 200, saved.text
    legs = saved.json()["snapshot"]["legs"]
    assert [m["mid"] is not None and m["iv"] is not None for m in legs] == [True, True]
    assert saved.json()["snapshot"]["spot"] is not None
    path = f"/api/tickets/{second['id']}/below"
    found = await call(rig, rig.http.post(path, json={**wide(second), "dates": 1}))
    assert found.status_code == 200, found.text
    assert found.json()["spot"] is not None


async def test_a_ticket_that_can_never_be_valued_is_refused_after_the_wait(rig: ApiRig) -> None:
    """After 5 s, counted from when the service began to hold the ticket, with the reason. A
    ticket that a window has shown for longer is refused at once, as before: a page asks again
    at every evaluation, and each question would be held for 5 s."""
    await rig.log_in()
    stale = await create(rig, "SPY", [leg(1, "SPY:2020-01-17", 300.0, "call")])
    path = f"/api/tickets/{stale['id']}/grid"
    query = {"low": 200.0, "high": 400.0, "prices": 5, "dates": 3}
    began = rig.clock.monotonic()
    answer = await call(rig, rig.http.post(path, json=query))
    assert (answer.status_code, answer.json()["code"]) == (503, "not_valued")
    assert "no open expiration SPY:2020-01-17" in answer.json()["message"]
    assert 5.0 <= rig.clock.monotonic() - began <= 6.0

    socket = await rig.socket()
    number = socket.subscribe(ticket={"id": stale["id"]})
    await last(rig, socket, number, lambda t: True)
    await rig.pass_time(6)
    answer = await at_once(rig, rig.http.post(path, json=query))
    assert (answer.status_code, answer.json()["code"]) == (503, "not_valued")
    assert "no open expiration SPY:2020-01-17" in answer.json()["message"]
    await socket.close()

    # Nothing that waiting could mend: a ticket whose legs all do not count.
    key, (strike,) = await near(rig, "SPY", 20, 0)
    none = await create(rig, "SPY", [leg(0, key, strike, "call")])
    began = rig.clock.monotonic()
    answer = await call(rig, rig.http.post(f"/api/tickets/{none['id']}/grid", json=query))
    assert (answer.status_code, answer.json()["code"]) == (503, "not_valued")
    assert "no leg is left to value" in answer.json()["message"]
    assert rig.clock.monotonic() - began < 5.0


async def test_a_deleted_ticket_is_not_waited_for(rig: ApiRig) -> None:
    await rig.log_in()
    query = {"low": 200.0, "high": 400.0, "prices": 5, "dates": 3}
    stale = await create(rig, "SPY", [leg(1, "SPY:2020-01-17", 300.0, "call")])
    path = f"/api/tickets/{stale['id']}"
    assert (await rig.http.delete(path)).status_code == 204
    for route in ("grid", "below"):
        answer = await at_once(rig, rig.http.post(f"{path}/{route}", json=query))
        assert (answer.status_code, answer.json()["code"]) == (404, "ticket")
    assert (await at_once(rig, rig.http.post(f"{path}/save"))).status_code == 404

    # Deleted while a question waits: the question ends with the deletion.
    stale = await create(rig, "SPY", [leg(1, "SPY:2020-01-17", 300.0, "call")])
    path = f"/api/tickets/{stale['id']}"
    waiting = asyncio.ensure_future(rig.http.post(f"{path}/grid", json=query))
    await rig.pass_time(1.5)
    assert not waiting.done()
    assert (await rig.http.delete(path)).status_code == 204
    answer = await at_once(rig, waiting)
    assert (answer.status_code, answer.json()["code"]) == (404, "ticket")


# ---------------------------------------------------------------------- below a price (PRB-15)


async def asked_until(rig: ApiRig, path: str, query: dict[str, Any], column: int) -> dict:
    """Ask every second until a column has values: each question keeps its date in use. Five
    questions: a date has its values within seconds of the first (seen: at the third). Until
    2026-12-14 this asked forty times, and the date of this test waited 30 s for the turn of the
    surface's timer without anybody seeing it (the review of that day; WP-1.7R, part 1b)."""
    said: Any = None
    for _ in range(5):
        answer = await call(rig, rig.http.post(path, json=query))
        assert answer.status_code == 200, answer.text
        said = answer.json()["columns"][column]
        if said["values"] is not None:
            return answer.json()
        await rig.pass_time(1)
    raise AssertionError(f"no values in time: {said}")


async def test_the_route_of_the_probability_below_a_price(rig: ApiRig) -> None:
    """At the expiration, at the date before it that is shown from the smiles of the two
    expirations around it, and from the platform model at the expiration. The ticket's own
    numbers are of the same distribution."""
    await rig.log_in()
    key, legs = await condor(rig)
    ticket = await create(rig, "SPY", legs)
    socket = await rig.socket()
    number = socket.subscribe(ticket={"id": ticket["id"]})

    def fitted(t: wire.Ticket) -> bool:
        return any(n.model == "market_implied" and n.HasField("level") for n in t.probability)

    found = await last(rig, socket, number, fitted)
    strike = next(
        n
        for n in found.probability
        if n.kind == wire.PROBABILITY_KIND_BELOW and n.level_of == wire.PROBABILITY_LEVEL_STRIKE
    )
    path = f"/api/tickets/{ticket['id']}/below"
    query = {"low": strike.level - 5, "high": strike.level + 5, "prices": 3, "dates": 5}
    answer = await call(rig, rig.http.post(path, json=query))
    assert answer.status_code == 200, answer.text
    asked = answer.json()
    assert (asked["model"], asked["expiration"]) == ("market_implied", key)
    assert asked["prices"] == [strike.level - 5, strike.level, strike.level + 5]
    now, *between, last_one = asked["columns"]
    assert set(now["values"]) <= {0.0, 100.0} and not now["interpolated"]
    assert not last_one["interpolated"] and last_one["low"] <= strike.level <= last_one["high"]
    # The market moves between the topic's message and this answer: the same to a point.
    assert last_one["values"][1] == pytest.approx(strike.value, abs=1.0)
    # WP-1.4D: a date before the expiration reads the two expirations around it, and their
    # quotes are asked for the date that is shown only, the first after now when the request
    # names none. So the first answer of a date has a reason and no values, and the dates that
    # are not shown say that their expirations are not in use.
    assert len(between) == 3 and all(c["values"] is None and c["reason"] for c in between)
    assert "still coming" in between[0]["reason"]
    assert all("not in use" in c["reason"] for c in between[1:])
    asked = await asked_until(rig, path, query, 1)
    _, first, *others, last_one = asked["columns"]
    assert first["interpolated"] and all(c["values"] is None for c in others)
    for c in (first, last_one):
        assert c["values"] == sorted(c["values"]) and c["assumptions"] and c["reason"] is None
        assert all(0.0 <= v <= 100.0 for v in c["values"])
    # A column says of which fit it is, as the ticket's own numbers do (WP-1.5R, part 2): the
    # page judges it by that time. The column of now is read from no fit.
    fits = {n.fit_at_us for n in found.probability if n.model == "market_implied"}
    assert all(n.not_live == 0 for n in found.probability if n.HasField("fit_at_us"))
    assert len(fits) == 1 and found.data_time_us - 60e6 < min(fits) <= found.data_time_us
    for c in (first, last_one):
        assert c["not_live"] == 0
        assert datetime.fromisoformat(c["fit_at"]).timestamp() * 1e6 >= min(fits)
    assert now["fit_at"] is None and now["not_live"] is None
    # The page shows another column: its date is in use in place of the one before.
    asked = await asked_until(rig, path, {**query, "shown": 3}, 3)
    _, first, _, third, _ = asked["columns"]
    assert third["interpolated"] and third["values"] == sorted(third["values"])
    assert first["values"] is None and "not in use" in first["reason"]

    served = len(rig.backend.tickets.below_timings)
    platform = await call(rig, rig.http.post(path, json={**query, "model": "tastytrade_replica"}))
    assert platform.status_code == 200, platform.text
    *earlier, at_expiry = platform.json()["columns"]
    assert all(c["values"] is None and c["reason"] for c in earlier)
    assert at_expiry["values"] == sorted(at_expiry["values"]) and at_expiry["low"] is None
    assert at_expiry["values"] != last_one["values"]  # two models, and they differ

    for bad, why in (
        ({**query, "low": 0}, "above zero"),
        ({**query, "expiration": "SPY:2031-01-17"}, "no expiration of this ticket"),
        ({**query, "model": "other"}, "model"),
        ({**query, "shown": 5}, "the column that is shown"),
    ):
        refused = await rig.http.post(path, json=bad)
        assert refused.status_code == 422 and why in refused.text, refused.text
    assert (await rig.http.post("/api/tickets/000000000000/below", json=query)).status_code == 404
    assert len(rig.backend.tickets.below_timings) == served + 1  # a refused one is not timed


# ---------------------------------------------------------------------- save and load


async def test_save_list_and_load_over_rest(rig: ApiRig) -> None:
    await rig.log_in()
    key, legs = await condor(rig)
    ticket = await create(rig, "SPY", legs)
    socket = await rig.socket()
    number = socket.subscribe(ticket={"id": ticket["id"]})
    found = await last(rig, socket, number, valued)
    path = f"/api/tickets/{ticket['id']}"

    answer = await call(rig, rig.http.post(f"{path}/save"))
    assert answer.status_code == 200, answer.text
    saved = answer.json()
    assert saved["name"] == found.generated_name and saved["underlying"] == "SPY"
    assert saved["body"] == ticket["body"]
    snapshot = saved["snapshot"]
    assert snapshot["spot"] > 0 and len(snapshot["legs"]) == 4
    assert snapshot["legs"][0]["bid"] > 0 and snapshot["legs"][0]["symbol"]
    assert snapshot["expirations"][0]["key"] == key

    listed = (await rig.http.get("/api/saved-tickets", params={"underlying": "SPY"})).json()
    assert [(s["id"], s["snapshot"]) for s in listed["saved"]] == [(saved["id"], None)]
    one = (await rig.http.get(f"/api/saved-tickets/{saved['id']}")).json()
    assert one == saved

    # The working ticket is changed, and the copy is loaded back into it.
    edit = {"revision": 1, "body": {"legs": legs[:1], "name": "one put"}}
    assert (await rig.http.put(path, json=edit)).status_code == 200
    late = await rig.http.post(f"{path}/load", json={"revision": 1, "saved": saved["id"]})
    assert late.status_code == 409
    loaded = await rig.http.post(f"{path}/load", json={"revision": 2, "saved": saved["id"]})
    assert loaded.status_code == 200, loaded.text
    assert loaded.json()["body"] == ticket["body"] and loaded.json()["revision"] == 3
    back = await last(rig, socket, number, lambda t: t.revision == 3 and valued(t))
    assert back.strategy == "Iron condor" and not back.HasField("name")

    assert (await rig.http.delete(f"/api/saved-tickets/{saved['id']}")).status_code == 204
    assert (await rig.http.get(f"/api/saved-tickets/{saved['id']}")).status_code == 404
    empty = (await rig.http.post("/api/tickets", json={"underlying": "SPY"})).json()
    refused = await rig.http.post(f"/api/tickets/{empty['id']}/save")
    assert (refused.status_code, refused.json()["code"]) == (422, "invalid")


# ---------------------------------------------------------------------- the selection (API-07)


async def test_the_windows_follow_one_selection(rig: ApiRig) -> None:
    await rig.log_in()
    assert (await rig.http.get("/api/selection")).json() == {"symbol": None, "ticket": None}
    one, two = await rig.socket(), await rig.socket()
    first, second = one.subscribe(selection={}), two.subscribe(selection={})
    await rig.pass_time(1)
    for socket, number in ((one, first), (two, second)):
        (message,) = socket.of(number)
        assert message.snapshot and message.selection == wire.Selection()

    # One window chooses a symbol, then a ticket: the other one hears both.
    answer = await rig.http.put("/api/selection", json={"symbol": "SPX"})
    assert answer.json() == {"symbol": "SPX", "ticket": None}
    ticket = await create(rig, "SPY", [{"quantity": 100}])
    answer = await rig.http.put("/api/selection", json={"ticket": ticket["id"]})
    assert answer.json() == {"symbol": "SPY", "ticket": ticket["id"]}
    await rig.pass_time(1)
    for socket, number in ((one, first), (two, second)):
        heard = [(m.selection.symbol, m.selection.ticket) for m in socket.of(number)]
        assert heard == [("", ""), ("SPX", ""), ("SPY", ticket["id"])]

    # A window that opens later has it at once, and so has a page that asks.
    late = await rig.socket()
    third = late.subscribe(selection={})
    await rig.pass_time(1)
    assert late.of(third)[-1].selection.ticket == ticket["id"]
    assert (await rig.http.get("/api/selection")).json()["ticket"] == ticket["id"]

    wrong = await rig.http.put("/api/selection", json={"symbol": "AAPL", "ticket": ticket["id"]})
    assert (wrong.status_code, wrong.json()["code"]) == (422, "invalid")
    unknown = await rig.http.put("/api/selection", json={"ticket": "0" * 12})
    assert unknown.status_code == 404

    # The ticket is deleted: the windows keep the symbol and lose the ticket.
    assert (await rig.http.delete(f"/api/tickets/{ticket['id']}")).status_code == 204
    await rig.pass_time(1)
    assert one.of(first)[-1].selection == wire.Selection(symbol="SPY")


async def test_two_selections_at_a_start_lose_no_symbols_ticket(
    tmp_path: Path, clock: VirtualClock
) -> None:
    """The review of 2026-12-23: the first two selections after a start, made at the same
    moment, as two restored windows make them. Each read the map of "selected last" from the
    store, and the second put its own in place of the one the first had changed: the map held
    one symbol, and the other chosen again brought no ticket (3 of 3 starts)."""
    config = make_config(tmp_path)
    async with running(config, clock) as rig:
        await rig.up()
        await rig.log_in()
        spy = await create(rig, "SPY", [{"quantity": 100}])
        aapl = await create(rig, "AAPL", [{"quantity": 100}])
    async with running(config, clock, password=None) as rig:
        await rig.up()
        await rig.log_in()
        both = await asyncio.gather(
            rig.http.put("/api/selection", json={"ticket": spy["id"]}),
            rig.http.put("/api/selection", json={"ticket": aapl["id"]}),
        )
        assert [answer.status_code for answer in both] == [200, 200]
        for symbol, ticket in (("SPY", spy), ("AAPL", aapl), ("SPY", spy)):
            answer = await call(rig, rig.http.put("/api/selection", json={"symbol": symbol}))
            assert answer.json() == {"symbol": symbol, "ticket": ticket["id"]}


async def test_a_symbol_chosen_again_brings_the_ticket_selected_last_for_it(rig: ApiRig) -> None:
    """Decided 2026-12-20 (WP-1.8, part 3b, the brainstorm, decision 3): the windows that follow
    come back to the ticket selected last for a symbol, not to its newest, which an unlinked window
    may hold. The route and the topic are as they were: the selection names that ticket."""
    await rig.log_in()
    socket = await rig.socket()
    number = socket.subscribe(selection={})
    chosen = await create(rig, "SPX", [])
    await call(rig, rig.http.put("/api/selection", json={"ticket": chosen["id"]}))
    await create(rig, "SPX", [])
    answer = await call(rig, rig.http.put("/api/selection", json={"symbol": "AAPL"}))
    assert answer.json() == {"symbol": "AAPL", "ticket": None}
    answer = await call(rig, rig.http.put("/api/selection", json={"symbol": "SPX"}))
    assert answer.json() == {"symbol": "SPX", "ticket": chosen["id"]}
    await rig.pass_time(1)
    heard = [(m.selection.symbol, m.selection.ticket) for m in socket.of(number)]
    assert heard == [("", ""), ("SPX", chosen["id"]), ("AAPL", ""), ("SPX", chosen["id"])]
    await socket.close()


async def test_a_symbol_that_the_broker_does_not_know_is_not_selected(rig: ApiRig) -> None:
    """Approved with the scope of WP-1.8 (2026-12-19): the shared selection takes only a symbol
    that the broker knows, so that a wrong one moves no window. Until then any text was taken,
    and every window that follows would have gone to an empty chain."""
    await rig.log_in()
    chosen = await call(rig, rig.http.put("/api/selection", json={"symbol": "SPX"}))
    assert chosen.json() == {"symbol": "SPX", "ticket": None}
    one, two = await rig.socket(), await rig.socket()
    first, second = one.subscribe(selection={}), two.subscribe(selection={})
    await rig.pass_time(1)
    key = rig.backend.tickets.selection_key
    stored = await rig.backend.store.read(lambda conn: all_settings(conn)[key])
    # A text that is no symbol of anything, a futures product, and a share class that the fake
    # finds in a search and does not have as an instrument: each is the broker's "not found".
    for wrong in ("NOPE", "/ES", "BRK/B"):
        answer = await call(rig, rig.http.put("/api/selection", json={"symbol": wrong}))
        assert (answer.status_code, answer.json()["code"]) == (404, "symbol"), answer.text
        assert "the broker knows no stock, ETF or index" in answer.json()["message"]
        assert wrong not in answer.json()["message"]
    await rig.pass_time(1)
    for socket, number in ((one, first), (two, second)):
        assert [m.selection.symbol for m in socket.of(number)] == ["SPX"]
    assert (await rig.http.get("/api/selection")).json() == {"symbol": "SPX", "ticket": None}
    assert await rig.backend.store.read(lambda conn: all_settings(conn)[key]) == stored
    # The next right one is taken and told.
    answer = await call(rig, rig.http.put("/api/selection", json={"symbol": "AAPL"}))
    assert answer.json() == {"symbol": "AAPL", "ticket": None}
    await rig.pass_time(1)
    assert [m.selection.symbol for m in two.of(second)] == ["SPX", "AAPL"]


async def test_a_symbol_that_is_chosen_again_is_asked_of_the_broker_again(
    rig: ApiRig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """WP-1.8, part 2b (decided 2026-12-20). The registry keeps "the broker does not know it"
    for the day, and a symbol can be listed during a day: the broker's search does not go
    through the registry and would show it. So a choice asks again, one request each, and what
    the broker says then stands for every reader; a list's row reads the kept answer."""
    await rig.log_in()
    path = "/instruments/equities/NOPE"
    for n in (1, 2):
        answer = await call(rig, rig.http.put("/api/selection", json={"symbol": "NOPE"}))
        assert (answer.status_code, answer.json()["code"]) == (404, "symbol"), answer.text
        assert [r.status for r in rig.fake.rest.requests if r.path == path] == [404] * n
    socket = await rig.socket()
    number = socket.subscribe(quotes={"symbol": ["NOPE"]})
    await rig.pass_time(2)
    notes = socket.of(number)[-1].quotes.notes.note
    assert [(note.symbol, note.kind) for note in notes] == [("NOPE", pb.NOTE_KIND_UNKNOWN)]
    assert len([r for r in rig.fake.rest.requests if r.path == path]) == 2
    with pytest.raises(NotFound):
        await at_once(rig, rig.backend.instruments.security("NOPE"))

    # The broker lists it. The next choice finds it, and no reader is told "not found" again.
    spy = await call(rig, rig.backend.instruments.security("SPY"))
    equity = rig.backend.broker.equity

    async def listed(symbol: str) -> Any:
        return replace(spy, symbol=symbol) if symbol == "NOPE" else await equity(symbol)

    monkeypatch.setattr(rig.backend.broker, "equity", listed)
    answer = await call(rig, rig.http.put("/api/selection", json={"symbol": "NOPE"}))
    assert answer.status_code == 200 and answer.json() == {"symbol": "NOPE", "ticket": None}
    found = await at_once(rig, rig.backend.instruments.security("NOPE"))
    assert found.symbol == "NOPE"
    await socket.close()


async def test_every_way_to_select_a_ticket_works_whatever_the_broker_says(rig: ApiRig) -> None:
    """Every edit of a ticket that succeeds selects it: a refusal there would make an edit
    fail. With a ticket the symbol is the ticket's own and nobody is asked, also for a ticket
    of a symbol that the broker does not know, and while the broker cannot be asked."""
    await rig.log_in()
    ticket = await create(rig, "SPY", [{"quantity": 100}])
    odd = await create(rig, "NOPE", [])
    # A symbol that was opened here before, without its instrument held by this process.
    await rig.backend.store.write(
        lambda conn: see_symbol(conn, FAKE_SOURCE, "AAPL", "equity", False, "A company", ASOF)
    )
    for away in (False, True):
        if away:
            rig.fake.rest.fail(50)
        before = len(rig.fake.rest.requests)
        for body, symbol in (
            ({"ticket": ticket["id"]}, "SPY"),
            ({"symbol": "SPY", "ticket": ticket["id"]}, "SPY"),
            ({"ticket": odd["id"]}, "NOPE"),
        ):
            answer = await at_once(rig, rig.http.put("/api/selection", json=body))
            assert answer.status_code == 200, answer.text
            assert answer.json() == {"symbol": symbol, "ticket": body["ticket"]}
        # The symbol that is followed already moves nothing, and nobody is asked for it. Its ticket
        # stays selected: it is the one selected last for the symbol (decided 2026-12-20, WP-1.8,
        # part 3b; until then the ticket was dropped).
        answer = await at_once(rig, rig.http.put("/api/selection", json={"symbol": "NOPE"}))
        assert answer.json() == {"symbol": "NOPE", "ticket": odd["id"]}
        assert len(rig.fake.rest.requests) == before
    # While the broker cannot be asked: a symbol seen before is taken, without a request ...
    answer = await at_once(rig, rig.http.put("/api/selection", json={"symbol": "AAPL"}))
    assert answer.json() == {"symbol": "AAPL", "ticket": None}
    assert len(rig.fake.rest.requests) == before
    # ... and one that was not is refused in words, and nothing moves.
    answer = await call(rig, rig.http.put("/api/selection", json={"symbol": "T"}))
    assert (answer.status_code, answer.json()["code"]) == (503, "unavailable")
    assert "cannot be asked now" in answer.json()["message"]
    assert (await rig.http.get("/api/selection")).json() == {"symbol": "AAPL", "ticket": None}
    # The deletion of the selected ticket still clears it.
    await rig.http.put("/api/selection", json={"ticket": ticket["id"]})
    assert (await rig.http.delete(f"/api/tickets/{ticket['id']}")).status_code == 204
    assert (await rig.http.get("/api/selection")).json() == {"symbol": "SPY", "ticket": None}
