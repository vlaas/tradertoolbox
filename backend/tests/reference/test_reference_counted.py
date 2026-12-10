"""A leg that does not count, on the reference market (WP-1.6Z; decided 2026-12-09, owner): a
ticket of the reference with a leg at zero and a leg left out beside its own gives what the
ticket itself gives, in every figure, by the service and on the wire.

The other tests of this directory hold the tickets of the reference against values computed
outside the application. Here each of them is shown beside a copy with legs that do not count,
on one chain and one fit, and the two are evaluated at one instant: nothing is compared within a
tolerance. The legs put in are of the kinds that would move a figure if one were read: a strike
more in the ticket's expiration, a leg of an earlier expiration (it would become the first
expiration of the payoff and of the question below a price), a leg of a later one (the payoff
would be a model's value, and the replica would have no number), shares, a held leg.

The reference tool and its frozen market are not changed: the legs put in are contracts that the
market lists, and no value is expected of them but their own quote.
"""

import asyncio
from pathlib import Path
from typing import Any

import pytest

from analysis.conftest import InPlace
from analysis.test_ticket_counted import differs
from s3t.analysis.ticket import BelowRequest, Body, Evaluation, GridRequest, Leg
from s3t.wire.v1 import ticket_pb2

from .conftest import CHAIN, ROW_AGE_S, TICKETS, Reference, quotes, reference, stream_symbol
from .test_reference_wire import last_ticket, pop_of

pytestmark = [pytest.mark.anyio, pytest.mark.reference]

NAMES = ["T1", "T2", "T4", "T5", "T6"]
MORE: dict[str, list[tuple[Any, ...]]] = {
    # quantity, the key of the expiration (None: shares), right, held with this price, left out
    "T1": [(0, "RFXW:2026-12-11", "put", None, False), (-3, "RFX:2027-01-15", "call", None, True)],
    "T2": [(0, "RFX:2027-01-15", "call", None, False), (2, "RFXW:2026-12-11", "put", None, True)],
    "T4": [
        (0, None, None, 80.0, False),
        (1, "RFS:2027-01-15", "call", None, True),
        (0, "RFS:2026-12-18", "put", 1.5, True),
    ],
    "T5": [(-1, "RFS:2026-12-18", "call", None, True), (100, None, None, None, True)],
    "T6": [
        (1, "RFS:2026-12-18", "put", None, True),
        (0, "RFS:2027-01-15", "put", None, False),
        (-100, None, None, 81.0, True),
    ],
}
"""What is put into each ticket. T2, T5 and T6 get a leg of an earlier expiration than their
own; T1 and T4 one of a later."""


def bodies(name: str) -> tuple[Body, Body]:
    """A ticket of the reference as ``Reference.ticket`` makes it, and the same with the legs
    of ``MORE`` put in before, between and behind its own. An option put in is of the first
    strike of its expiration that the ticket does not use."""
    stated = TICKETS[name]
    own = [
        Leg(leg["quantity"], leg["expiration"], leg["strike"], leg["right"])
        for leg in stated["legs"]
    ]
    if "shares" in stated:
        own.insert(0, Leg(stated["shares"], None, None, None))
    legs = list(own)
    for i, (quantity, key, right, cost, out) in enumerate(MORE[name]):
        if key is None:
            leg = Leg(quantity, held=cost is not None, cost=cost, out=out)
        else:
            used = {x.strike for x in own if x.expiration == key}
            strike = next(r["strike"] for r in CHAIN[key]["rows"] if r["strike"] not in used)
            leg = Leg(quantity, key, strike, right, cost is not None, cost, out)
        assert not leg.counts
        legs.insert(min(2 * i, len(legs)), leg)
    return Body(tuple(own), limit=stated["limit"]), Body(tuple(legs), limit=stated["limit"])


async def at_one_instant(rig: Reference, *ids: str) -> None:
    """Evaluate these shown tickets at this instant of the data, and run the replica's
    simulation of each on that evaluation, in place of the pool. No time passes: each task of
    the service is woken and left to wait again. The service's own turns come when the chain
    speaks, which is not at one instant for two tickets."""
    service = rig.tickets.service
    shown = [service._shown[i] for i in ids]  # pyright: ignore[reportPrivateUsage]
    for one in shown:
        one.run_of = None
        one.changed.set()
    await rig.clock.settle()
    for one in shown:
        one.wake.set()
    await rig.clock.settle()


async def both(rig: Reference, *questions: Any) -> list[Any]:
    """The answers of two questions asked at one instant of the data."""
    return list(await rig.tickets.call(asyncio.gather(*questions)))


def valued(found: Evaluation) -> bool:
    return found.payoff is not None and all(
        m.leg.stock or (m.iv_source == "own" and m.mid == m.mid) for m in found.rows
    )


@pytest.mark.parametrize("name", NAMES)
async def test_a_ticket_with_legs_that_do_not_count_is_the_ticket_without_them(
    tmp_path: Path, market: None, name: str
) -> None:
    async with reference(tmp_path, pool=InPlace()) as rig:
        service, symbol = rig.tickets.service, TICKETS[name]["underlying"]
        plain_body, body = bodies(name)
        assert len(body.legs) == len(plain_body.legs) + len(MORE[name])
        assert body.counted == plain_body.legs
        ids = [(await rig.tickets.call(service.create(symbol, b))).id for b in (body, plain_body)]
        views = [await rig.tickets.call(service.open(i, simulate=True)) for i in ids]
        for view in views:
            assert await rig.tickets.call(view.ready())
            await rig.tickets.until(view, valued, 120)
        await rig.surface.api.pass_time(ROW_AGE_S)
        await at_one_instant(rig, *ids)
        found, plain = (view.snapshot() for view in views)

        # Every figure: the name, the units, the prices and totals, the payoff, the margin, the
        # numbers of both models with their times, the dividends, the flags, the notes.
        assert differs(found, plain, name, but=("ticket", "rows")) is None
        assert found.at == plain.at and found.ticket.body == body
        assert valued(found) and found.generated_name == plain.generated_name
        platform = {p.kind: p for p in found.probabilities if p.model == "tastytrade_replica"}
        if name in ("T1", "T2", "T6"):  # one expiration, no shares: the replica has its POP
            assert platform["pop"].value is not None
        if name == "T6":  # and of a stock's option the two simulated numbers, of one run each
            assert platform["p50"].value is not None and platform["cvar"].value is not None
            assert platform["p50"].paths == 2000 and platform["p50"].at == found.at

        # The rows: every leg of the record, and of a leg that does not count the market's own
        # quote of its contract.
        assert [m.leg for m in found.rows] == list(body.legs)
        assert differs(tuple(m for m in found.rows if m.leg.counts), plain.rows) is None
        given = quotes()
        for mark in found.rows:
            leg = mark.leg
            if leg.counts or leg.stock:
                continue
            assert leg.expiration is not None and leg.strike is not None and leg.right is not None
            bid, ask = given[stream_symbol(leg.expiration, leg.strike, leg.right)]
            assert (mark.bid, mark.ask) == (bid, ask), leg

        # The grid, and the probability below a price of both models. The first answer of a date
        # has a reason while its smiles come; the second has values. Both are the same for both.
        spot = found.spot
        request = GridRequest(spot * 0.8, spot * 1.2, prices=9, dates=4)
        grids = await both(rig, *(service.grid(i, request) for i in ids))
        assert differs(grids[0], grids[1], "grid") is None and len(grids[0].values) == 4
        for model in ("market_implied", "tastytrade_replica"):
            asked = BelowRequest(spot * 0.8, spot * 1.2, prices=5, dates=3, model=model)
            first = await both(rig, *(service.below(i, asked) for i in ids))
            assert differs(first[0], first[1], f"below of {model}") is None
            await rig.surface.api.pass_time(5.0)
            await at_one_instant(rig, *ids)
            second = await both(rig, *(service.below(i, asked) for i in ids))
            assert differs(second[0], second[1], f"below of {model}, asked again") is None
            assert plain.payoff is not None and second[0].expiration == plain.payoff.horizon
            if model == "market_implied" and name in ("T1", "T4", "T6"):
                # The tickets whose market-implied numbers the reference holds: every column has
                # its values by now, the dates between too.
                assert all(column.values is not None for column in second[0].columns)
        for view in views:
            view.close()


async def test_the_ticket_topic_sends_every_leg_and_the_figures_of_those_that_count(
    tmp_path: Path, market: None
) -> None:
    """T4, shares and a call sold, with a held leg at zero and two legs left out: the message of
    the topic is the plain ticket's but for what names the ticket, and its list of legs is the
    record's. The page makes its record from that list (``working.ts``, ``told``): a list of
    the legs that count alone would lose the others at the next edit."""
    async with reference(tmp_path, pool=InPlace()) as rig:
        api, service = rig.surface.api, rig.tickets.service
        await api.log_in()
        plain_body, body = bodies("T4")
        ids = [(await rig.tickets.call(service.create("RFS", b))).id for b in (body, plain_body)]
        socket = await api.socket()
        numbers = [socket.subscribe(ticket={"id": i}) for i in ids]
        for number in numbers:
            done = lambda t: t.HasField("payoff") and pop_of(t) is not None  # noqa: E731
            await last_ticket(api, socket, number, done)
        await api.pass_time(ROW_AGE_S)
        await at_one_instant(rig, *ids)
        await api.pass_time(0.0)
        found, plain = (socket.of(number)[-1].ticket for number in numbers)

        assert len(found.leg) == len(body.legs) == 5 and len(plain.leg) == 2
        record = [(leg.quantity, leg.stock, leg.held, leg.expiration, leg.out) for leg in found.leg]
        assert record == [
            (leg.quantity, leg.stock, leg.held, leg.expiration or "", leg.out) for leg in body.legs
        ]
        assert [leg.out for leg in found.leg] == [False, False, True, False, True]
        counting = [leg for leg, of in zip(found.leg, body.legs, strict=True) if of.counts]
        assert counting == list(plain.leg)
        zero, out, last = (
            leg for leg, of in zip(found.leg, body.legs, strict=True) if not of.counts
        )
        assert zero.stock and zero.held and zero.cost == 80.0 and zero.HasField("mid")
        assert out.HasField("bid") and out.HasField("delta") and last.HasField("bid")

        # The rest of the message is the plain ticket's, field by field.
        def rest(message: ticket_pb2.Ticket) -> ticket_pb2.Ticket:
            copy = ticket_pb2.Ticket()
            copy.CopyFrom(message)
            for field in ("id", "revision", "created_us", "updated_us", "leg"):
                copy.ClearField(field)
            return copy

        assert rest(found) == rest(plain)
        assert found.strategy == "Covered call" and len(found.dividend) == len(plain.dividend) > 0
        assert pop_of(found) is not None and found.data_time_us == plain.data_time_us
