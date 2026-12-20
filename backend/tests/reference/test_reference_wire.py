"""The reference market on the wire (WP-1.4T): the same expected numbers in the messages of the
``chain`` and the ``ticket`` topic, in the Arrow table of an expiration and in the answers of the
grid and the below route.

A message states the time of its data but not the instant of each value in it. So a value that
hangs on the instant is compared with the reference over the time it can be of
(``conftest.span``): a contract is computed again within ``ROW_AGE_S``.
"""

import asyncio
from datetime import datetime
from pathlib import Path
from typing import Any

import pyarrow as pa
import pytest

from api.conftest import ApiRig, Socket
from s3t.wire.v1 import chain_pb2, ticket_pb2

from .conftest import (
    ARITHMETIC,
    AT,
    BUMP,
    CHAIN,
    DATED_DRIFT,
    FIT,
    FLUSH_AGE_S,
    GRID_READING,
    LAGS,
    MARKET,
    PERCENT_READING,
    ROW_AGE_S,
    TICKETS,
    Reference,
    between,
    inside,
    listed,
    miss,
    reference,
)

pytestmark = [pytest.mark.anyio, pytest.mark.reference]

SOLVER = 1e-9
"""Relative. Beside the span of the instants: the inversion's stopping rule and the closed
forms, which ``test_reference_chain`` holds to tighter figures at a known instant."""
CENT = 0.005
DOLLARS = 1e-9
GREEKS = ("delta", "gamma", "theta", "vega")


async def settled(api: ApiRig, work: Any) -> Any:
    """Await a request that waits on the clock."""
    task = asyncio.ensure_future(work)
    for _ in range(400):
        if task.done():
            return task.result()
        await api.pass_time(0.5)
    task.cancel()
    raise AssertionError("it did not come in time")


def rows_held(socket: Socket, number: int) -> dict[tuple[int, float], dict[str, Any]]:
    """What a page holds after every chain message so far: per expiration and strike the latest
    values of both sides."""
    found: dict[tuple[int, float], dict[str, Any]] = {}
    fields = ("symbol", "bid", "ask", "iv", *GREEKS, "source")
    for message in socket.of(number):
        if message.WhichOneof("body") != "chain":
            continue
        if message.snapshot:
            found = {}
        rows = message.chain.rows
        for i in range(len(rows.strike)):
            found[rows.expiration[i], rows.strike[i]] = {
                "iv": rows.iv[i],
                "iv_source": rows.iv_source[i],
                "call": {name: getattr(rows.call, name)[i] for name in fields},
                "put": {name: getattr(rows.put, name)[i] for name in fields},
            }
    return found


def expirations_held(socket: Socket, number: int) -> dict[str, chain_pb2.ChainExpiration]:
    found: dict[str, chain_pb2.ChainExpiration] = {}
    for message in socket.of(number):
        if message.WhichOneof("body") == "chain":
            for expiration in message.chain.expiration:
                found[expiration.key] = expiration
    return found


def check_side(key: str, strike: float, right: str, got: dict[str, Any], now: float) -> None:
    want = next(r for r in CHAIN[key]["rows"] if r["strike"] == strike)[right]
    assert (got["bid"], got["ask"]) == (want["bid"], want["ask"]), (key, strike, right)
    for name in ("iv", *GREEKS):
        room = SOLVER * abs(want[name][0][0])
        assert inside(got[name], want[name], now, ROW_AGE_S, slack=room), (
            key,
            strike,
            right,
            name,
            got[name],
            miss(got[name], want[name], now, ROW_AGE_S),
        )


@pytest.mark.parametrize("symbol", ["RFX", "RFS"])
@pytest.mark.parametrize("subprotocol", ["s3t.v1.protobuf", "s3t.v1.json"])
async def test_the_chain_topic_has_the_reference_values(
    tmp_path: Path, market: None, symbol: str, subprotocol: str
) -> None:
    """Both sides of every row and the figures of each expiration, in a binary message and in
    a readable one."""
    async with reference(tmp_path) as rig:
        api = rig.surface.api
        await api.log_in()
        socket = await api.socket(subprotocol=subprotocol)
        keys = [e["key"] for e in listed(symbol)]
        number = socket.subscribe(
            chain={"underlying": symbol, "window": [{"expiration": key} for key in keys]}
        )
        # Until every contract was computed on the forward of a fit, as in the chain's tests.
        for _ in range(240):
            held = expirations_held(socket, number)
            if len(held) == 3 and all(e.forward_source == "parity" for e in held.values()):
                break
            await api.pass_time(0.5)
        await api.pass_time(ROW_AGE_S)
        now = rig.seconds()
        expirations, rows = expirations_held(socket, number), rows_held(socket, number)
        head = next(m.chain.head for m in socket.of(number) if m.chain.HasField("head"))
        assert head.underlying == symbol and head.spot == MARKET["underlyings"][symbol]["price"]
        assert head.kind == MARKET["underlyings"][symbol]["kind"]
        for key in keys:
            found, want = expirations[key], CHAIN[key]
            assert found.settles_at_us == want["settles_at_us"] and found.multiplier == 100.0
            assert found.settlement == key_settlement(key)
            fit_s = found.smile_at_us / 1e6 - AT.timestamp()
            assert inside(found.forward, want["forward"], fit_s, 0.0), (key, found.forward)
            assert found.expected_move == pytest.approx(want["expected_move"], rel=ARITHMETIC)
            assert list(found.ex_dividend) == [d["ex_date"] for d in want["dividends"]]
            assert list(found.ex_dividend_projected) == [True] * len(want["dividends"])
            for row in want["rows"]:
                got = rows[found.index, row["strike"]]
                check_side(key, row["strike"], "call", got["call"], now)
                check_side(key, row["strike"], "put", got["put"], now)
                assert got["iv"] == got[row["otm"]]["iv"]
                assert got["iv_source"] == chain_pb2.GREEKS_SOURCE_OWN
                assert got["call"]["source"] == got["put"]["source"] == chain_pb2.GREEKS_SOURCE_OWN
        assert len(rows) == 39


def key_settlement(key: str) -> str:
    symbol = "RFX" if key.startswith("RFX") else "RFS"
    return next(e["settlement"] for e in listed(symbol) if e["key"] == key).lower()


@pytest.mark.parametrize("key", ["RFX:2027-01-15", "RFS:2026-12-18"])
async def test_the_arrow_table_of_an_expiration_has_the_reference_values(
    tmp_path: Path, market: None, key: str
) -> None:
    """The whole expiration in one answer: the AM-settled one of the index, and the stock's
    first, which spans the ex-date."""
    symbol = "RFX" if key.startswith("RFX") else "RFS"
    async with reference(tmp_path) as rig:
        api = rig.surface.api
        await api.log_in()
        await rig.rows(symbol)  # a view, so that the expiration has the forward of a fit
        asked = api.http.get("/api/chain", params={"underlying": symbol, "expiration": key})
        answer = await settled(api, asked)
        assert answer.status_code == 200, answer.text
        now = rig.seconds()
        table = pa.ipc.open_stream(answer.content).read_all()
        meta = {k.decode(): v.decode() for k, v in (table.schema.metadata or {}).items()}
        assert meta["key"] == key and meta["settlement"] == key_settlement(key)
        assert float(meta["settles_at_us"]) == CHAIN[key]["settles_at_us"]
        assert meta["forward_source"] == "parity"
        columns = {name: table.column(name).to_pylist() for name in table.column_names}
        assert columns["strike"] == [row["strike"] for row in CHAIN[key]["rows"]]
        for i, row in enumerate(CHAIN[key]["rows"]):
            for right in ("call", "put"):
                got = {
                    name: columns[f"{right}_{name}"][i] for name in ("bid", "ask", "iv", *GREEKS)
                }
                check_side(key, row["strike"], right, got, now)
                assert columns[f"{right}_source"][i] == "own"
            assert columns["iv"][i] == columns[f"{row['otm']}_iv"][i]


async def last_ticket(api: ApiRig, socket: Socket, number: int, done: Any) -> ticket_pb2.Ticket:
    for _ in range(300):
        messages = socket.of(number)
        if messages and messages[-1].WhichOneof("body") == "ticket" and done(messages[-1].ticket):
            return messages[-1].ticket
        await api.pass_time(0.5)
    raise AssertionError(f"it did not come in time: {socket.of(number)[-1:]}")


def pop_of(ticket: ticket_pb2.Ticket) -> ticket_pb2.Probability | None:
    return next(
        (
            p
            for p in ticket.probability
            if p.model == "market_implied"
            and p.kind == ticket_pb2.PROBABILITY_KIND_POP
            and p.HasField("value")
        ),
        None,
    )


async def on_the_wire(rig: Reference, name: str) -> tuple[str, ticket_pb2.Ticket, float]:
    """A ticket of the reference as the ticket topic sends it, once it has its payoff and its
    market-implied POP and its legs were computed on the forward of a fit."""
    api = rig.surface.api
    await api.log_in()
    made = await rig.ticket(name)
    socket = await api.socket()
    number = socket.subscribe(ticket={"id": made})
    await last_ticket(api, socket, number, lambda t: t.HasField("payoff") and pop_of(t) is not None)
    await api.pass_time(ROW_AGE_S)
    return made, socket.of(number)[-1].ticket, rig.seconds()


@pytest.mark.parametrize("name", ["T1", "T2", "T4"])
async def test_the_ticket_topic_has_the_reference_values(
    tmp_path: Path, market: None, name: str
) -> None:
    """Prices with their sign, the Greeks of the position, the payoff figures, the dividends of
    the stock and the POP, as the message of the topic states them."""
    async with reference(tmp_path) as rig:
        _, ticket, now = await on_the_wire(rig, name)
        want, totals = TICKETS[name], ticket.totals
        assert (totals.units, totals.per) == (want["units"], want["per"])
        assert totals.mid == pytest.approx(want["mid"], rel=ARITHMETIC)
        assert totals.natural == pytest.approx(want["natural"], rel=ARITHMETIC)
        assert totals.limit_entered == (want["limit"] is not None)
        if want["limit"] is not None:
            assert totals.limit == want["limit"]
            assert totals.pnl == pytest.approx(want["pnl"], rel=ARITHMETIC, abs=DOLLARS)
        for greek in GREEKS:
            series = want["greeks"][greek]
            room = SOLVER * max(abs(series[0][0]), abs(series[0][1]))
            assert inside(getattr(totals, greek), series, now, ROW_AGE_S, slack=room), (name, greek)
        payoff, figures = ticket.payoff, want["payoff"]
        assert payoff.exact and payoff.horizon == figures["horizon"]
        assert payoff.max_profit == pytest.approx(figures["max_profit"], abs=DOLLARS)
        assert payoff.max_loss == pytest.approx(figures["max_loss"], abs=DOLLARS)
        assert payoff.at_zero == pytest.approx(figures["at_zero"], abs=DOLLARS)
        assert list(payoff.breakeven) == pytest.approx(figures["breakevens"], abs=1e-9)
        assert not payoff.profit_unlimited and not payoff.loss_unlimited
        assert [(d.ex_date, d.cash, d.projected) for d in ticket.dividend] == [
            (d["ex_date"], d["cash"], True) for d in want["dividends"]
        ]
        legs = [leg for leg in ticket.leg if not leg.stock]
        for leg, stated in zip(legs, want["legs"], strict=True):
            assert (leg.quantity, leg.strike, leg.multiplier) == (
                stated["quantity"],
                stated["strike"],
                100.0,
            )
            assert leg.mid == pytest.approx(stated["mid"], rel=ARITHMETIC)
            check_side(
                stated["expiration"],
                stated["strike"],
                stated["right"],
                {name: getattr(leg, name) for name in ("bid", "ask", "iv", *GREEKS)},
                now,
            )
        if name != "T2":
            pop = pop_of(ticket)
            assert pop is not None
            fit_s = pop.fit_at_us / 1e6 - AT.timestamp()
            lag = pop.data_time_us / 1e6 - AT.timestamp() - fit_s
            corners, bump = want["implied"]["corners"]["pop"], want["implied"]["per_bump"]["pop"]
            reads = [between(corners, fit_s, max(lag - age, 0.0), LAGS) for age in (0, FLUSH_AGE_S)]
            room = bump * FIT / BUMP + PERCENT_READING + 1e-9 * reads[0]
            assert min(reads) - room <= pop.value <= max(reads) + room, (pop.value, reads)
            assert pop.estimated == (name == "T4")


async def test_the_grid_route_has_the_reference_values(tmp_path: Path, market: None) -> None:
    """T4 over REST: stock and a call on both sides of the ex-date. The answer does not state
    the instant of the legs' IVs: within ``ROW_AGE_S`` before it, and the chain's clock within
    ``FLUSH_AGE_S``. The reference is taken at both ends of both."""
    async with reference(tmp_path) as rig:
        made, _, _ = await on_the_wire(rig, "T4")
        api, want = rig.surface.api, TICKETS["T4"]["grid"]
        answer = await settled(
            api, api.http.post(f"/api/tickets/{made}/grid", json=want["request"])
        )
        assert answer.status_code == 200, answer.text
        now = rig.seconds()
        body = answer.json()
        assert body["prices"] == pytest.approx(want["prices"], rel=ARITHMETIC)
        ends = [
            between(want["corners"], max(now - a, 0.0), max(now - b, 0.0), (0.0, 600.0))
            for a in (0.0, ROW_AGE_S)
            for b in (0.0, FLUSH_AGE_S)
        ]
        for j, row in enumerate(body["values"]):
            for i, value in enumerate(row):
                reads = [table[j][i] for table in ends]
                room = CENT + GRID_READING
                assert min(reads) - room <= value <= max(reads) + room, (j, i, value, reads)
        days = [instant[:10] for instant in body["instants"]]
        assert days[2] < "2026-12-07" < days[3]
        # The dividend lies between the two columns: at the highest price, where the call is
        # worth its exercise value on both, the later column is higher by the time value that
        # has gone and never by less than nothing.
        assert body["values"][3][-1] > body["values"][2][-1]


async def test_the_below_route_has_the_reference_values(tmp_path: Path, market: None) -> None:
    """T6 over REST: the column of the expiration and the two dates before it."""
    async with reference(tmp_path) as rig:
        made, _, _ = await on_the_wire(rig, "T6")
        api, want = rig.surface.api, TICKETS["T6"]["below"]
        asked = {**want["request"], "expiration": want["expiration"], "model": "market_implied"}
        body: dict[str, Any] = {"columns": [{"values": None}]}
        for _ in range(12):
            if all(column["values"] is not None for column in body["columns"]):
                break
            await api.pass_time(5.0)
            answer = await settled(api, api.http.post(f"/api/tickets/{made}/below", json=asked))
            assert answer.status_code == 200, answer.text
            body = answer.json()
        assert body["prices"] == pytest.approx(want["prices"], rel=ARITHMETIC)
        assert len(body["columns"]) == 4
        at = datetime.fromisoformat(body["at"])
        for j, column in enumerate(body["columns"][1:]):
            fit_at = datetime.fromisoformat(column["fit_at"])
            fit_s, lag = (fit_at - AT).total_seconds(), (at - fit_at).total_seconds()
            for i, value in enumerate(column["values"]):
                corners = [[cols[j][i] for cols in row] for row in want["corners"]]
                reads = [
                    between(corners, fit_s, max(lag - age, LAGS[0]), LAGS)
                    for age in (0.0, FLUSH_AGE_S)
                ]
                room = want["per_bump"][j][i] * FIT / BUMP + PERCENT_READING + 1e-9 * reads[0]
                if j < len(body["columns"]) - 2:  # a date before the expiration
                    room += DATED_DRIFT * (fit_s + lag)
                assert min(reads) - room <= value <= max(reads) + room, (j, i, value, reads)
