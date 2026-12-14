"""What a ticket asks of the broker, and what its numbers show while that comes (WP-1.4D, part 2).

A ticket asks its own contracts and the smile of the expirations its legs are in, and nothing
else: until 2026-12-03 any ticket brought the whole surface of its underlying. A market-implied
number has no value and a reason until the quotes of its smile are whole; it is never read from a
smile without wings. A question about a date before the expiration puts the two expirations
around that date in use, until it has not come again for a while.
"""

import asyncio
import math
from pathlib import Path

import pytest

from s3t.analysis.implied import MODEL
from s3t.analysis.probability import Probability
from s3t.analysis.ticket import BelowRequest, Body, Evaluation, Leg
from s3t.broker.interface import EventType, Sub

from .test_ticket_service import TicketRig, condor, tickets

pytestmark = pytest.mark.anyio

Q, G = EventType.QUOTE, EventType.GREEKS
SOON = 3.0
"""Seconds within which a date that is newly shown has its values: the rest of its pairs (1 s),
their sending, and the fits of the two smiles around it. Not the turn of the surface's timer
(5 s here): until 2026-12-14 the test waited 4 and then 10 s, and both dates of it came with the
timer's turn (the review of that day; WP-1.7R, part 1b)."""


def number(found: Evaluation, kind: str = "pop") -> Probability:
    return next(p for p in found.probabilities if p.model == MODEL and p.kind == kind)


def stated(rig: TicketRig, name: str) -> list[Sub]:
    consumers = rig.surface.api.backend.feed._consumers  # type: ignore[attr-defined]
    return list(consumers[name].subs) if name in consumers else []


async def test_a_ticket_asks_its_own_contracts_and_the_smile_of_its_expiration(
    tmp_path: Path,
) -> None:
    async with tickets(tmp_path) as rig:
        feed = rig.surface.api.backend.feed
        key, body = await condor(rig)
        ticket = await rig.call(rig.service.create("SPY", body))
        view = await rig.shown(ticket.id)
        await rig.until(view, lambda e: number(e).value is not None)

        # Of the chain: the price, and of each leg its own quote and the broker's Greeks, which
        # the replica of the platform reads. Not the other side of a strike, no summary, no
        # trade.
        chain = stated(rig, "chain")
        assert [s.event for s in chain[2:]] == [Q] * 4 + [G] * 4
        assert len({s.symbol for s in chain[2:]}) == 4
        # Of the surface: the price, and the core and the wings of the one expiration in use.
        status = rig.surface.status("SPY")
        assert (status.smiles, status.rows, status.helpers, status.whole) == (1, 0, 0, 1)
        assert status.pairs == len(stated(rig, "surface")) <= 2 + 24 + 8 + 13
        # Nothing of it follows a control: none of it rested.
        assert feed.status().resting == 0
        # The legs are strikes of the smile; its wings are 8 calls and 13 puts at most.
        assert feed.status().granted <= 2 + 8 + 24 + 8 + 13 - 4
        found = view.snapshot()
        assert number(found).reason is None and not number(found).unreliable
        view.close()


async def test_a_number_has_a_reason_until_its_smile_is_whole(tmp_path: Path) -> None:
    """Not a value from a smile without wings: on real quotes such a one was 1.0 to 3.7 points
    of P(below) off (requirements, section 3, "WP-1.4, part 2", item 4)."""
    async with tickets(tmp_path) as rig:
        key, body = await condor(rig)
        ticket = await rig.call(rig.service.create("SPY", body))
        opening = asyncio.ensure_future(rig.service.open(ticket.id))
        while not opening.done():
            await rig.surface.api.pass_time(0.05)
        view = opening.result()
        reasons: list[str] = []
        for _ in range(400):
            found = view._shown.evaluation
            if found is None:
                await rig.surface.api.pass_time(0.05)
                continue
            pop = number(found)
            if pop.value is not None:
                break
            assert pop.reason is not None
            if pop.reason not in reasons:
                reasons.append(pop.reason)
            # Every market-implied number waits with it, each with the reason.
            mine = [p for p in found.probabilities if p.model == MODEL]
            assert len(mine) >= 3 and all(p.value is None and p.reason for p in mine)
            await rig.surface.api.pass_time(0.05)
        assert number(view.snapshot()).value is not None
        # First the quote of a leg, then the smile: in words, and nothing else.
        assert all(
            r.startswith("no price for the ")
            or f"the quotes of the smile of {key} are still coming" in r
            or f"the smile of {key} is being fitted" in r
            for r in reasons
        ), reasons
        assert any("are still coming" in r for r in reasons), reasons
        # The smile it is read from then has its wings.
        watch = rig.surface.api.backend.chain._books["SPY"].watch
        assert watch is not None and watch.latest is not None
        smile = watch.latest.surface.slice(key)
        assert smile is not None and smile.model == "svi" and smile.fitted > 12
        assert key in watch.latest.whole
        view.close()


async def test_a_ticket_whose_legs_change_asks_for_what_it_has_now(tmp_path: Path) -> None:
    async with tickets(tmp_path) as rig:
        key, (low, high) = await rig.near("SPY", 20, -5, 5)
        other, (strike,) = await rig.near("SPY", 40, 0)
        ticket = await rig.call(rig.service.create("SPY", Body((Leg(-1, key, low, "put"),))))
        view = await rig.shown(ticket.id)
        await rig.until(view, lambda e: number(e).value is not None)
        assert [s.event for s in stated(rig, "chain")[2:]] == [Q, G]

        body = Body((Leg(-1, key, low, "put"), Leg(1, other, strike, "call")))
        ticket = await rig.call(rig.service.replace(ticket.id, ticket.revision, body))
        assert [s.event for s in stated(rig, "chain")[2:]] == [Q, Q, G, G]
        assert rig.surface.status("SPY").smiles == 2
        await rig.until(view, lambda e: len(e.legs) == 2 and all(m.mid == m.mid for m in e.legs))

        body = Body((Leg(1, other, strike, "call"),))
        ticket = await rig.call(rig.service.replace(ticket.id, ticket.revision, body))
        chain = stated(rig, "chain")
        assert [s.event for s in chain[2:]] == [Q, G] and rig.surface.status("SPY").smiles == 1
        found = await rig.until(view, lambda e: len(e.legs) == 1 and number(e).value is not None)
        assert found.legs[0].symbol is not None
        view.close()
        await rig.surface.api.pass_time(1)
        assert stated(rig, "chain") == [] and stated(rig, "surface") == []


async def test_a_question_about_a_date_puts_the_expirations_around_it_in_use(
    tmp_path: Path,
) -> None:
    """PRB-15, WB-16. The need lasts ``[ticket] dated_s`` after the last question, and the
    column of the date has no values and a reason until its smiles are whole."""
    async with tickets(tmp_path) as rig:
        service = rig.service
        key, (strike,) = await rig.near("SPY", 40, -4)
        ticket = await rig.call(service.create("SPY", Body((Leg(-1, key, strike, "put"),))))
        view = await rig.shown(ticket.id)
        await rig.until(view, lambda e: number(e).value is not None)
        assert rig.surface.status("SPY").smiles == 1
        request = BelowRequest(low=500.0, high=700.0, prices=5, dates=4)

        first = await rig.call(service.below(ticket.id, request))
        now, shown, later, last = first.columns
        assert now.values is not None and last.values is not None  # the price; the expiration
        assert shown.values is None and "are still coming" in (shown.reason or "")
        # The other date before the expiration is not the one that is shown: nothing is asked
        # for it, and it says so.
        assert later.values is None and "is not in use" in (later.reason or "")
        status = rig.surface.status("SPY")
        assert status.smiles == 3  # the ticket's, and the two around the date
        # They follow a date control: their pairs rest first.
        assert rig.surface.api.backend.feed.status().resting > 0

        await rig.surface.api.pass_time(SOON)
        again = await rig.call(service.below(ticket.id, request))
        column = again.columns[1]
        assert column.values is not None and column.reason is None and column.interpolated
        assert all(0.0 <= v <= 100.0 for v in column.values)
        assert list(column.values) == sorted(column.values)

        # Another date that is shown takes its place.
        moved = BelowRequest(low=500.0, high=700.0, prices=5, dates=4, shown=2)
        answer = await rig.call(service.below(ticket.id, moved))
        assert answer.columns[2].values is None
        assert "are still coming" in (answer.columns[2].reason or "")
        assert rig.surface.status("SPY").smiles == 3

        # It has its values as soon: its smiles wait for their quotes, not for the timer.
        await rig.surface.api.pass_time(SOON)
        answer = await rig.call(service.below(ticket.id, moved))
        assert answer.columns[2].values is not None, answer.columns[2].reason
        # The question comes again within the time: the need stays. Then it does not.
        await rig.surface.api.pass_time(10)
        answer = await rig.call(service.below(ticket.id, moved))
        assert answer.columns[2].values is not None
        await rig.surface.api.pass_time(10)
        assert rig.surface.status("SPY").smiles == 3
        await rig.surface.api.pass_time(6)
        assert rig.surface.status("SPY").smiles == 1

        # The question of a ticket that nothing shows keeps it shown for that time, and no
        # longer.
        view.close()
        await rig.surface.api.pass_time(1)
        assert stated(rig, "chain") == []
        answer = await rig.call(service.below(ticket.id, request))
        assert stated(rig, "chain") != [] and service.status().shown == 1
        await rig.surface.api.pass_time(16)
        assert stated(rig, "chain") == [] and service.status().shown == 0


async def test_the_platform_models_question_asks_nothing_of_a_date(tmp_path: Path) -> None:
    async with tickets(tmp_path) as rig:
        key, (strike,) = await rig.near("SPY", 40, -4)
        ticket = await rig.call(rig.service.create("SPY", Body((Leg(-1, key, strike, "put"),))))
        view = await rig.shown(ticket.id)
        await rig.until(view, lambda e: number(e).value is not None)
        request = BelowRequest(low=500.0, high=700.0, prices=5, dates=4, model="tastytrade_replica")
        found = await rig.call(rig.service.below(ticket.id, request))
        assert found.columns[1].values is None and math.isfinite(found.spot)
        assert rig.surface.status("SPY").smiles == 1
        view.close()
