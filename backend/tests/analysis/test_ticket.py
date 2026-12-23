"""The ticket's record, its name and its evaluation from given marks (WP-1.3): PRC-08, PRC-09,
PRC-10, PRC-11, PRB-12, WB-12 to WB-15. No backend: the service is in test_ticket_service.py."""

import json
import math
import time
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta

import pytest

from s3t.analysis.ticket import (
    MOST_CONTRACTS,
    Body,
    Context,
    Expiry,
    Floored,
    Grid,
    GridRequest,
    Leg,
    NotValued,
    Quote,
    Ticket,
    TicketInvalid,
    check,
    check_grid,
    date_label,
    evaluate,
    from_json,
    generated_name,
    grid,
    snapshot,
    strategy,
    to_json,
    units_of,
)
from s3t.pricing.black76 import black_price
from s3t.pricing.margin import MarginConfig

AT = datetime(2026, 11, 20, 15, 0, tzinfo=UTC)
TODAY = date(2026, 11, 20)
DEC, JAN = "SPY:2026-12-18", "SPY:2027-01-15"
TASTY = MarginConfig.from_broker("tastytrade")
RATE = 0.04
TAU = {DEC: 28 / 365, JAN: 56 / 365}


def opt(quantity: int, strike: float, right: str, key: str = DEC, **more) -> Leg:
    return Leg(quantity, key, strike, right, **more)  # type: ignore[arg-type]


def shares(quantity: int, **more) -> Leg:
    return Leg(quantity, **more)


def ticket(*legs: Leg, **more) -> Ticket:
    return Ticket("a1b2c3d4e5f6", "SPY", 1, Body(tuple(legs), **more), AT, AT)


def quote(bid: float, ask: float, iv: float = 0.2, delta: float = 0.3) -> Quote:
    return Quote("X", 100.0, bid, ask, iv, "own", delta, 0.01, -0.05, 0.4, "own", False)


def stock_quote(bid: float, ask: float) -> Quote:
    return Quote("SPY", 1.0, bid, ask, math.nan, "none", 1.0, 0.0, 0.0, 0.0, "own", False)


def expiry(key: str, *, spot: float = 100.0, index: bool = False, **more) -> Expiry:
    tau = TAU[key]
    facts = {
        "key": key,
        "expiration_date": date.fromisoformat(key.split(":")[1]),
        "settlement": "pm",
        "settles_at": AT,
        "settled": False,
        "forward": spot * math.exp(RATE * tau),
        "tau": tau,
        "df": math.exp(-RATE * tau),
        "proportional": index,
        "american": not index,
    }
    return Expiry(**{**facts, **more})


def context(*quotes: Quote | None, spot: float = 100.0, kind: str = "etf", **expiries) -> Context:
    made = {DEC: expiry(DEC, spot=spot, index=kind == "index")}
    made[JAN] = expiry(JAN, spot=spot, index=kind == "index")
    made.update({x.key: x for x in expiries.values()})
    return Context(AT, TODAY, kind, spot, "quote", tuple(quotes), made)


# ---------------------------------------------------------------------- the record


def test_a_body_survives_its_stored_form() -> None:
    body = Body(
        (opt(-2, 95.0, "put"), shares(100, held=True, cost=98.4), opt(1, 105.0, "call", JAN)),
        name="  my condor ",
        limit=-1.25,
        basis="now",
    )
    checked = check(body, 16)
    assert checked.name == "my condor"
    stored = json.loads(json.dumps(to_json(checked)))
    assert from_json(stored) == checked
    assert (
        stored["v"] == 1 and "cost" not in stored["legs"][0] and "strike" not in stored["legs"][1]
    )
    with pytest.raises(TicketInvalid, match="another version"):
        from_json({**stored, "v": 2})


def test_a_leg_at_zero_and_a_leg_left_out_are_legs_of_the_record() -> None:
    """WP-1.6Z (decided 2026-12-09): a leg stepped to zero stays in the ticket, and a leg can be
    left out of the evaluation with its quantity and side. Until then a quantity of 0 was no
    ticket (422)."""
    body = Body(
        (
            opt(0, 95.0, "put"),
            opt(-2, 100.0, "put", out=True),
            shares(0, held=True, cost=98.4),
            shares(100, out=True),
            opt(1, 105.0, "call", JAN),
        )
    )
    checked = check(body, 16)
    assert checked == body
    assert [leg.counts for leg in checked.legs] == [False, False, False, False, True]
    assert checked.counted == (opt(1, 105.0, "call", JAN),)
    stored = json.loads(json.dumps(to_json(checked)))
    assert from_json(stored) == checked
    # The flag is stored as ``held`` is: only where it is set. The version is the same.
    assert stored["v"] == 1
    assert ["out" in leg for leg in stored["legs"]] == [False, True, False, True, False]
    assert stored["legs"][0]["quantity"] == 0


def test_a_leg_counts_when_it_has_a_quantity_and_is_not_left_out() -> None:
    """The one place of the rule in the backend (``Leg.counts``)."""
    assert opt(1, 95.0, "put").counts and opt(-3, 95.0, "put").counts
    assert not opt(0, 95.0, "put").counts
    assert not opt(1, 95.0, "put", out=True).counts
    assert not opt(0, 95.0, "put", out=True).counts
    assert shares(-100).counts and not shares(0).counts and not shares(100, out=True).counts


def test_a_body_stored_before_the_flag_reads_as_it_was() -> None:
    """A stored leg without the key is not left out (the stored form of 2026-12-09)."""
    stored = {
        "v": 1,
        "legs": [
            {"quantity": -1, "expiration": DEC, "strike": 95.0, "right": "put"},
            {"quantity": 100, "held": True, "cost": 98.4},
        ],
        "name": None,
        "limit": None,
        "basis": "cost",
    }
    body = from_json(stored)
    assert body == Body((opt(-1, 95.0, "put"), shares(100, held=True, cost=98.4)))
    assert all(leg.counts and not leg.out for leg in body.legs)
    assert to_json(body) == stored


@pytest.mark.parametrize(
    "body,why",
    [
        (Body((opt(1001, 95.0, "put"),)), "a quantity is at most 1000"),
        (Body((opt(-1001, 95.0, "put"),)), "a quantity is at most 1000"),
        (Body((shares(1_000_001),)), "a quantity is at most 1000000"),
        (Body((opt(1, 95.0, "put", out="yes"),)), "left out"),  # type: ignore[arg-type]
        # A leg that does not count is a leg of the record: one of a contract, and among the most.
        (Body((opt(0, 95.0, "put"), opt(-2, 95.0, "put"))), "add their quantities"),
        (Body((opt(1, 95.0, "put", out=True), opt(-2, 95.0, "put"))), "add their quantities"),
        (Body(tuple(opt(0, 90.0 + i, "put") for i in range(17))), "at most 16 legs"),
        (Body((opt(1, -5.0, "put"),)), "strike"),
        (Body((opt(1, math.nan, "put"),)), "strike"),
        (Body((opt(1, 95.0, "both"),)), "call or put"),
        (Body((opt(1, 95.0, "put", "SPY"),)), "key of an expiration"),
        (Body((opt(1, 95.0, "put", "SPY:someday"),)), "key of an expiration"),
        (Body((Leg(100, None, 95.0, None),)), "no strike"),
        (Body((opt(1, 95.0, "put", held=True),)), "purchase price"),
        (Body((opt(1, 95.0, "put", cost=1.0),)), "only a held leg"),
        (Body((opt(1, 95.0, "put"), opt(-2, 95.0, "put"))), "add their quantities"),
        (Body((shares(100), shares(50))), "add their quantities"),
        (Body((opt(1, 95.0, "put"),) * 1, name="   "), "name"),
        (Body((), name="x" * 121), "name"),
        (Body((), limit=math.inf), "limit"),
        (Body((), basis="then"), "basis"),  # type: ignore[arg-type]
        (Body((Leg(1.5, DEC, 95.0, "put"),)), "whole number"),  # type: ignore[arg-type]
        (Body(tuple(opt(1, 90.0 + i, "put") for i in range(17))), "at most 16 legs"),
    ],
)
def test_what_is_no_ticket(body: Body, why: str) -> None:
    with pytest.raises(TicketInvalid, match=why):
        check(body, 16)


def test_a_held_and_a_new_leg_of_one_contract_are_two_legs() -> None:
    body = Body((opt(-1, 95.0, "put", held=True, cost=2.0), opt(1, 95.0, "put")))
    assert check(body, 16) == body


# ---------------------------------------------------------------------- the name


def test_the_strategy_of_a_ticket_is_that_of_its_position() -> None:
    """The rules are in s3t.analysis.strategy (test_strategy.py); here the legs become a
    position."""
    condor = [opt(1, 85, "put"), opt(-1, 90, "put"), opt(-1, 110, "call"), opt(1, 115, "call")]
    assert strategy(condor) == strategy(list(reversed(condor))) == "Iron condor"
    assert strategy([shares(150), opt(-1, 105, "call")]) == "Covered call"
    assert strategy([shares(100, held=True, cost=98.0), shares(100), opt(-2, 105, "call")]) == (
        "Covered call"
    )
    assert strategy([opt(1, 100, "call"), opt(-2, 105, "call")]) == "Call ratio spread"
    assert strategy([opt(-1, 100, "call"), opt(1, 100, "call", JAN)]) == "Calendar spread"
    assert strategy([]) == "Empty"


def test_a_held_leg_and_its_closing_leg_are_no_structure() -> None:
    """A held short put and a new long one of the same contract cancel; the name is of the rest."""
    legs = [opt(-1, 95, "put", held=True, cost=2.0), opt(1, 95, "put"), opt(-1, 90, "put")]
    assert strategy(legs) == "Short put"


def test_the_generated_name() -> None:
    assert generated_name("SPY", [], TODAY) == "New ticket"
    assert generated_name("SPY", [shares(100)], TODAY) == "Long stock SPY"
    condor = [opt(1, 85, "put"), opt(-1, 90, "put"), opt(-1, 110, "call"), opt(1, 115, "call")]
    assert generated_name("SPY", condor, TODAY) == "Iron condor SPY 18 Dec"
    calendar = [opt(-1, 100, "call"), opt(1, 100, "call", JAN)]
    assert generated_name("SPY", calendar, TODAY) == "Calendar spread SPY 18 Dec / 15 Jan 27"
    assert date_label(date(2026, 12, 4), TODAY) == "4 Dec"
    assert date_label(date(2027, 1, 15), date(2027, 1, 2)) == "15 Jan"


# ---------------------------------------------------------------------- prices and the limit

CONDOR = (opt(1, 85, "put"), opt(-1, 90, "put"), opt(-1, 110, "call"), opt(1, 115, "call"))
CONDOR_QUOTES = (quote(0.38, 0.42), quote(0.98, 1.02), quote(1.08, 1.12), quote(0.48, 0.52))


@pytest.mark.parametrize(
    "legs,units,per",
    [
        (CONDOR, 1, 100.0),
        (tuple(Leg(2 * leg.quantity, *leg.contract) for leg in CONDOR), 2, 200.0),  # type: ignore[misc]
        ((opt(1, 100, "call"), opt(-2, 105, "call")), 1, 100.0),
        ((opt(4, 100, "call"), opt(-6, 105, "call")), 2, 200.0),
        ((shares(200), opt(-2, 105, "call")), 2, 200.0),
        ((shares(150), opt(-1, 105, "call")), 1, 100.0),
        ((shares(300), opt(-2, 105, "call")), 1, 100.0),
        ((shares(50),), 1, 50.0),
        ((shares(-300),), 1, 300.0),
        ((shares(100, held=True, cost=90.0), opt(-3, 105, "call")), 3, 300.0),
        # No new leg that counts: no units and no dollars of a point (2026-12-14, WP-1.7R, part
        # 1a). Until then 1 and 100, and the page took the limit's field for one of new legs.
        ((opt(-3, 105, "call", held=True, cost=1.0),), 0, 0.0),
        ((), 0, 0.0),
        ((opt(0, 105, "call"),), 0, 0.0),
        ((opt(2, 105, "call", out=True), shares(100, out=True)), 0, 0.0),
        ((opt(0, 100, "call"), shares(100, held=True, cost=90.0)), 0, 0.0),
        # A leg that does not count is in no unit.
        ((opt(4, 100, "call"), opt(-6, 105, "call"), opt(3, 110, "call", out=True)), 2, 200.0),
        ((opt(4, 100, "call"), opt(0, 105, "call")), 4, 400.0),
    ],
)
def test_the_units_of_the_new_legs(legs: tuple[Leg, ...], units: int, per: float) -> None:
    assert units_of(legs) == (units, per)


def test_a_limit_does_not_outlive_the_new_legs_it_was_entered_for() -> None:
    """WP-1.7R, part 1a (the review of 2026-12-14): a put spread with a limit of 12.50 credit,
    both legs removed, one call bought: the limit was kept and the bought call counted as sold
    for 12.50 (a positive "max loss", POP 100 %). A limit belongs to the new legs that count.
    A body without one has no limit when it is made ready to store, and none when it is read:
    the next new leg is at its mid."""
    spread = Body((opt(-1, 95, "put"), opt(1, 90, "put")), limit=12.5)
    assert check(spread, 8).limit == 12.5
    for legs in (
        (),
        (opt(-2, 95, "put", held=True, cost=1.0),),
        (opt(0, 95, "put"), opt(1, 90, "put", out=True)),
        (shares(100, held=True, cost=90.0), opt(0, 95, "put")),
    ):
        emptied = check(Body(legs, limit=12.5), 8)
        assert emptied.limit is None and emptied.legs == legs
        assert from_json(to_json(Body(legs, limit=12.5))).limit is None  # one stored before
        found = evaluate(
            ticket(*legs, limit=12.5), context(*(quote(1.98, 2.02) for _ in legs)), TASTY
        )
        t = found.totals
        assert (t.units, t.per) == (0, 0.0) and not t.limit_entered
        assert math.isnan(t.limit) and math.isnan(t.mid)
    # The call that is bought next: at its mid, a debit, and not at the limit that was typed.
    bought = check(Body((opt(1, 110, "call"),), limit=check(Body((), limit=12.5), 8).limit), 8)
    found = evaluate(Ticket("t", "SPY", 1, bought, AT, AT), context(quote(1.08, 1.12)), TASTY)
    assert found.totals.limit == pytest.approx(-1.10) and not found.totals.limit_entered
    assert found.payoff is not None and found.payoff.max_loss == pytest.approx(-110.0)
    # One new leg that counts keeps it, whatever else the ticket holds.
    kept = (opt(-1, 95, "put"), opt(0, 90, "put"), shares(100, held=True, cost=90.0))
    assert check(Body(kept, limit=1.25), 8).limit == 1.25
    assert from_json(to_json(Body(kept, limit=1.25))).limit == 1.25


def test_an_iron_condor_at_its_mid() -> None:
    found = evaluate(ticket(*CONDOR), context(*CONDOR_QUOTES), TASTY)
    t = found.totals
    assert (t.units, t.per) == (1, 100.0)
    assert t.mid == pytest.approx(1.20)  # 1.00 + 1.10 - 0.40 - 0.50, a credit
    # Sold at the bids, bought at the asks: 0.98 + 1.08 - 0.42 - 0.52.
    assert t.natural == pytest.approx(1.12)
    assert t.limit == pytest.approx(1.20) and not t.limit_entered
    assert t.pnl == pytest.approx(0.0)
    assert found.strategy == "Iron condor"
    assert found.generated_name == "Iron condor SPY 18 Dec"
    p = found.payoff
    assert p is not None and p.exact and p.horizon == DEC
    assert p.max_profit == pytest.approx(120.0) and p.max_loss == pytest.approx(-380.0)
    assert p.breakevens == pytest.approx((88.80, 111.20))
    assert not p.profit_unlimited and not p.loss_unlimited
    # Out of the money everywhere: all of the 1.20 is extrinsic value, sold.
    assert t.extrinsic == pytest.approx(120.0)
    # Greeks of the position: each leg's, by 100 and its quantity.
    assert t.delta == pytest.approx(0.0) and t.theta == pytest.approx(0.0)
    # Reg-T: the wider wing, 5 wide, less nothing; the effect is that less the credit.
    assert found.margin.requirement == pytest.approx(500.0)
    assert found.margin.effect == pytest.approx(380.0)
    assert found.margin.method == "Reg-T estimate, tastytrade rules"
    assert found.european_formula  # SPY's options are American (PRC-10)


def test_two_condors_are_quoted_as_one() -> None:
    legs = tuple(Leg(2 * leg.quantity, *leg.contract) for leg in CONDOR)  # type: ignore[misc]
    found = evaluate(ticket(*legs), context(*CONDOR_QUOTES), TASTY)
    t = found.totals
    assert (t.units, t.per) == (2, 200.0)
    assert t.mid == pytest.approx(1.20) and t.natural == pytest.approx(1.12)
    assert found.payoff is not None and found.payoff.max_profit == pytest.approx(240.0)
    assert found.margin.requirement == pytest.approx(1000.0)
    assert found.margin.effect == pytest.approx(760.0)


def test_the_most_contracts_a_ticket_takes_are_evaluated_at_once() -> None:
    """WP-1.7R, part 1a (the review of 2026-12-14): the margin paired one row for each short
    contract, the time grew with the cube of the count, and some hundred contracts stalled the
    backend: an evaluation runs on the event loop. 1,000 condors beside a held short put of
    1,000, the most contracts a leg takes: the figures are those of one condor times 1,000, and
    the evaluation ends at once. The bound of time is wide, for a loaded machine; before the fix
    it did not end within minutes."""
    assert MOST_CONTRACTS == 1000
    legs = tuple(Leg(1000 * leg.quantity, *leg.contract) for leg in CONDOR)  # type: ignore[misc]
    held = opt(-1000, 90, "put", held=True, cost=1.50)
    started = time.perf_counter()
    found = evaluate(ticket(*legs, held), context(*CONDOR_QUOTES, CONDOR_QUOTES[1]), TASTY)
    took = time.perf_counter() - started
    t = found.totals
    assert (t.units, t.per) == (1000, 100_000.0)
    assert t.mid == pytest.approx(1.20)
    # 1,000 condors 5 wide, and 1,000 short 90 puts left naked: the mark of 1.00 and 20 % of
    # the price less the 10 out of the money, by 100.
    assert found.margin.requirement == pytest.approx(1000 * 500.0 + 1000 * 1100.0)
    # The held puts alone take their naked requirement: the new legs add a condor each.
    assert found.margin.effect == pytest.approx(1000 * 380.0)
    assert took < 2.0

    # Sixteen legs of 1,000, the most legs of the default configuration.
    strikes = [80.0 + 2.5 * i for i in range(16)]
    many = tuple(
        opt(1000 if i % 3 else -1000, k, "put" if i % 2 else "call") for i, k in enumerate(strikes)
    )
    quotes = tuple(quote(1.00 + 0.1 * i, 1.04 + 0.1 * i) for i in range(16))
    started = time.perf_counter()
    found = evaluate(ticket(*many), context(*quotes), TASTY)
    assert time.perf_counter() - started < 2.0
    assert found.margin.requirement > 0 and found.margin.note is None


def test_an_entered_limit_is_the_entry_price() -> None:
    """WB-12: at 1.00 in place of the mid of 1.20 every figure moves by 20 dollars."""
    found = evaluate(ticket(*CONDOR, limit=1.00), context(*CONDOR_QUOTES), TASTY)
    t, p = found.totals, found.payoff
    assert t.limit == pytest.approx(1.00) and t.limit_entered and t.mid == pytest.approx(1.20)
    assert t.pnl == pytest.approx(-20.0)
    assert p is not None
    assert p.max_profit == pytest.approx(100.0) and p.max_loss == pytest.approx(-400.0)
    assert p.breakevens == pytest.approx((89.0, 111.0))
    assert found.margin.effect == pytest.approx(400.0)


def test_a_limit_keeps_its_side() -> None:
    """A debit of 0.10 stays a debit when the mid has turned into a credit."""
    legs = (opt(1, 100, "call"), opt(-1, 100, "call", JAN))
    quotes = (quote(2.00, 2.04), quote(2.10, 2.14))
    found = evaluate(ticket(*legs, limit=-0.10), context(*quotes), TASTY)
    assert found.totals.mid == pytest.approx(0.10)
    assert found.totals.limit == pytest.approx(-0.10) and found.totals.limit_entered
    assert found.totals.pnl == pytest.approx(-20.0)


def test_stock_and_a_held_leg() -> None:
    """200 held shares bought at 98.40 and two new 105 calls sold (WB-13 to WB-15)."""
    legs = (shares(200, held=True, cost=98.40), opt(-2, 105.0, "call"))
    quotes = (stock_quote(99.99, 100.01), quote(1.48, 1.52, delta=0.25))
    found = evaluate(ticket(*legs), context(*quotes), TASTY)
    t = found.totals
    # Net, natural and limit are of the new legs: the two calls.
    assert (t.units, t.per) == (2, 200.0)
    assert t.mid == pytest.approx(1.50) and t.natural == pytest.approx(1.48)
    # From the purchase price: 200 * (100 - 98.40).
    assert t.pnl == pytest.approx(320.0)
    assert found.legs[0].entry == 98.40 and found.legs[0].mid == 100.0
    assert t.delta == pytest.approx(200 * 1.0 - 2 * 100 * 0.25)
    p = found.payoff
    assert p is not None and p.exact
    assert p.max_profit == pytest.approx(200 * (105 - 98.40) + 300.0)
    assert p.breakevens == pytest.approx((98.40 - 1.50,))
    assert found.strategy == "Covered call"
    # From now: the shares count from 100.00.
    now = evaluate(ticket(*legs, basis="now"), context(*quotes), TASTY)
    assert now.totals.pnl == pytest.approx(0.0) and now.legs[0].entry == 100.0
    assert now.payoff is not None and now.payoff.breakevens == pytest.approx((98.50,))
    # Reg-T, tastytrade's rule: 50% of the shares, nothing for the calls they cover. The new
    # calls take no buying power: the requirement stays, and they bring 300.
    assert found.margin.requirement == pytest.approx(0.5 * 100.0 * 200)
    assert found.margin.effect == pytest.approx(-300.0)


def test_new_stock() -> None:
    found = evaluate(ticket(shares(100)), context(stock_quote(99.98, 100.02)), TASTY)
    t = found.totals
    assert (t.units, t.per) == (1, 100.0)
    assert t.mid == pytest.approx(-100.0) and t.natural == pytest.approx(-100.02)
    assert found.payoff is not None and found.payoff.profit_unlimited
    assert found.payoff.horizon is None and found.payoff.breakevens == pytest.approx((100.0,))
    assert found.margin.requirement == pytest.approx(5000.0)
    assert found.margin.effect == pytest.approx(5000.0)  # half of the price
    assert not found.european_formula


def test_a_short_put_takes_its_naked_requirement() -> None:
    # (mark + max(20% * 100 - 5, 10% * 95)) * 100 = (2.00 + 15) * 100; the credit comes off.
    found = evaluate(ticket(opt(-1, 95, "put")), context(quote(1.98, 2.02)), TASTY)
    assert found.margin.requirement == pytest.approx(1700.0)
    assert found.margin.effect == pytest.approx(1500.0)
    index = evaluate(ticket(opt(-1, 95, "put")), context(quote(1.98, 2.02), kind="index"), TASTY)
    assert index.margin.requirement == pytest.approx((2.00 + 15 - 5) * 100)  # 15% of an index
    assert not index.european_formula


def test_a_long_option_costs_its_debit() -> None:
    found = evaluate(ticket(opt(1, 105, "call")), context(quote(1.48, 1.52)), TASTY)
    assert found.margin.requirement == 0.0 and found.margin.effect == pytest.approx(150.0)
    assert found.totals.mid == pytest.approx(-1.50)


def test_what_is_missing_is_said_and_not_made_up() -> None:
    quotes = (quote(0.38, 0.42), None, quote(1.08, 1.12), quote(0.0, 0.52))
    found = evaluate(ticket(*CONDOR), context(*quotes), TASTY)
    assert math.isnan(found.totals.mid) and math.isnan(found.totals.pnl)
    assert found.legs[1].note == "no data" and math.isnan(found.legs[3].mid)
    assert found.payoff is None
    assert any("payoff: no price for the 90 put" in n for n in found.notes)
    assert math.isnan(found.margin.requirement) and found.margin.note == "no price for the 90 put"
    empty = evaluate(ticket(), context(), TASTY)
    assert empty.payoff is None and empty.strategy == "Empty" and math.isnan(empty.totals.mid)
    assert empty.margin.requirement == 0.0 and empty.margin.effect == 0.0


def test_a_settled_leg_is_left_out_of_the_payoff() -> None:
    legs = (opt(-1, 100, "call"), opt(1, 100, "call", JAN))
    quotes = (quote(0.0, 0.0), quote(3.00, 3.10))
    over = expiry(DEC, settled=True, tau=math.nan, df=math.nan, forward=math.nan)
    found = evaluate(ticket(*legs), context(*quotes, dec=over), TASTY)
    p = found.payoff
    assert p is not None and p.horizon == JAN and p.exact and p.profit_unlimited
    assert "payoff: 1 settled legs are left out" in found.notes


# ---------------------------------------------------------------------- several expirations


def test_a_calendar_needs_the_model_and_says_so() -> None:
    legs = (opt(-1, 100, "call"), opt(1, 100, "call", JAN))
    quotes = (quote(2.00, 2.04, iv=0.18), quote(3.00, 3.10, iv=0.20))
    found = evaluate(ticket(*legs), context(*quotes, kind="index"), TASTY)
    p = found.payoff
    assert p is not None and not p.exact and p.horizon == DEC
    assert len(p.breakevens) == 2 and p.breakevens[0] < 100 < p.breakevens[1]
    assert p.max_loss < 0 < p.max_profit
    # Reg-T: the later long covers the short of the same strike.
    assert found.margin.requirement == 0.0
    # Without the later leg's IV the payoff is not shown.
    blind = (quotes[0], quote(3.00, 3.10, iv=math.nan))
    found = evaluate(ticket(*legs), context(*blind, kind="index"), TASTY)
    assert found.payoff is None and any("no IV for the 100 call" in n for n in found.notes)


# ---------------------------------------------------------------------- the grid (PRC-09, PRB-12)


def test_the_grid() -> None:
    made = ticket(*CONDOR, limit=1.00)
    market = context(*CONDOR_QUOTES)
    found = grid(made, market, GridRequest(low=70.0, high=130.0, prices=200, dates=60))
    assert len(found.prices) == 200 and len(found.instants) == 60 and len(found.values) == 60
    assert all(len(row) == 200 for row in found.values)
    assert found.prices[0] == 70.0 and found.prices[-1] == 130.0
    assert found.instants[0] == AT and found.horizon == DEC
    assert (found.instants[-1] - AT).total_seconds() == pytest.approx(28 * 86400, abs=1e-3)
    # The last row is the payoff's line with the limit: at most 100, at worst -400.
    assert max(found.values[-1]) == pytest.approx(100.0, abs=1e-9)
    assert min(found.values[-1]) == pytest.approx(-400.0, abs=1e-9)
    # Today at 100: each contract at its IV on its forward, less its mid, less the limit's 20.
    x = market.expiries[DEC]
    worth = [
        float(black_price(x.forward, k, x.tau, x.df, 0.2, c))
        for k, c in ((85, False), (90, False), (110, True), (115, True))
    ]
    mids = [0.40, 1.00, 1.10, 0.50]
    signs = [1, -1, -1, 1]
    want = -20.0 + sum(100 * s * (w - m) for s, w, m in zip(signs, worth, mids, strict=True))
    one = grid(made, market, GridRequest(low=100.0, high=101.0, prices=2, dates=1))
    assert one.values[0][0] == round(want, 2)  # to the cent


def test_a_shift_for_all_and_one_per_expiration() -> None:
    legs = (opt(-1, 100, "call"), opt(1, 100, "call", JAN))
    made = ticket(*legs)
    market = context(quote(2.00, 2.04, iv=0.18), quote(3.00, 3.10, iv=0.20), kind="index")

    def now(**shifts) -> float:
        return grid(made, market, GridRequest(100.0, 101.0, 2, 1, **shifts)).values[0][0]

    base = now()
    assert now(shift=2.0) > base  # the later leg has more vega
    assert now(shifts={JAN: 2.0}) > now(shift=2.0)  # only the long leg rises
    assert now(shifts={DEC: 2.0}) < base  # only the short leg rises
    assert now(shift=2.0, shifts={DEC: 2.0, JAN: 2.0}) == pytest.approx(now(shift=2.0))


def test_a_shift_that_is_held_at_the_floor_is_said() -> None:
    """The review of 2026-12-14 (WP-1.7R, part 2): at an IV near 14 % the shifts of -14, -20
    and -30 points give the same values to the cent, and the answer said nothing."""
    spread = ticket(opt(-1, 100, "put"), opt(1, 95, "put"), shares(100, held=True, cost=99.0))
    owned = stock_quote(99.99, 100.01)
    near_14 = context(quote(1.50, 1.54, iv=0.139), quote(0.48, 0.52, iv=0.149), owned)

    def asked(market: Context = near_14, **shifts) -> Grid:
        return grid(spread, market, GridRequest(80.0, 120.0, 41, 8, **shifts))

    plain = asked()
    assert plain.floored == ()
    held = [asked(shift=points) for points in (-14.0, -20.0, -30.0)]
    assert held[0].values == held[1].values == held[2].values != plain.values
    for found in held:
        # The stock is no leg of the expiration: both of its two option legs are held.
        assert found.floored == (Floored(DEC, held=2, legs=2, floor=1.0),)
    # A shift that leaves an IV above the floor is the shift that was asked: nothing is said.
    assert asked(shift=-12.0).floored == ()
    assert asked(shift=-12.0).values != held[0].values
    assert asked(shift=5.0).floored == ()
    # An IV that the shift takes to the floor itself is not held: it is the shift asked.
    assert asked(shift=-13.0).floored == (Floored(DEC, held=1, legs=2, floor=1.0),)
    on_it = (quote(1.50, 1.54, iv=0.14), quote(0.48, 0.52, iv=0.15), owned)
    assert asked(context(*on_it), shift=-13.0).floored == ()
    # From the first leg that is held: one of two, and the values still move with the shift.
    apart = (quote(1.50, 1.54, iv=0.135), quote(0.48, 0.52, iv=0.185), owned)
    some = asked(context(*apart), shift=-14.0)
    assert some.floored == (Floored(DEC, held=1, legs=2, floor=1.0),)
    assert asked(context(*apart), shift=-16.0).values != some.values


def test_two_expirations_of_one_date_are_said_in_one_order() -> None:
    """The review of 2026-12-23: the monthly and the weekly root of an index on one date came
    in the order of the legs, so the same ticket with its legs the other way round said them
    the other way round. By the date, and then by the key."""
    monthly, weekly = "SPX:2026-12-18", "SPXW:2026-12-18"
    first = replace(expiry(DEC, index=True), key=monthly)
    second = replace(expiry(DEC, index=True), key=weekly)
    legs = (opt(-1, 100, "call", weekly), opt(1, 100, "call", monthly))
    quotes = (quote(2.00, 2.04, iv=0.14), quote(2.02, 2.06, iv=0.14))
    asked = GridRequest(90.0, 110.0, 5, 3, shift=-30.0)
    expected = (Floored(monthly, 1, 1, 1.0), Floored(weekly, 1, 1, 1.0))
    market = context(*quotes, kind="index", monthly=first, weekly=second)
    assert grid(ticket(*legs), market, asked).floored == expected
    market = context(*reversed(quotes), kind="index", monthly=first, weekly=second)
    assert grid(ticket(*reversed(legs)), market, asked).floored == expected


def test_the_floor_is_said_for_each_expiration() -> None:
    legs = (opt(-1, 100, "call"), opt(1, 100, "call", JAN), opt(1, 105, "call", JAN))
    quotes = (quote(2.00, 2.04, iv=0.14), quote(3.00, 3.10, iv=0.16), quote(1.20, 1.30, iv=0.21))
    made, market = ticket(*legs), context(*quotes, kind="index")

    def floored(**shifts) -> tuple[Floored, ...]:
        return grid(made, market, GridRequest(90.0, 110.0, 5, 3, **shifts)).floored

    assert floored(shift=-14.0) == (Floored(DEC, 1, 1, 1.0),)
    # In the order of the dates; the later expiration has one leg of two at the floor.
    assert floored(shift=-18.0) == (Floored(DEC, 1, 1, 1.0), Floored(JAN, 1, 2, 1.0))
    assert floored(shift=-30.0) == (Floored(DEC, 1, 1, 1.0), Floored(JAN, 2, 2, 1.0))
    # An expiration's own shift stands in place of the one for all.
    assert floored(shifts={JAN: -30.0}) == (Floored(JAN, 2, 2, 1.0),)
    assert floored(shift=-30.0, shifts={JAN: 0.0}) == (Floored(DEC, 1, 1, 1.0),)
    assert floored(shift=-30.0, shifts={DEC: -5.0, JAN: 2.0}) == ()
    # A leg that does not count is in no figure: not in this one.
    out = ticket(legs[0], replace(legs[1], out=True), replace(legs[2], quantity=0))
    assert grid(out, market, GridRequest(90.0, 110.0, 5, 3, shift=-30.0)).floored == (
        Floored(DEC, 1, 1, 1.0),
    )


def test_the_strikes_among_the_prices_of_a_grid() -> None:
    """WP-1.7R, part 2. The route's test has the reviewer's case on the fake's SPX."""
    made = ticket(*CONDOR, shares(100), opt(0, 97, "call"), opt(1, 103, "call", out=True))
    market = context(*CONDOR_QUOTES, stock_quote(99.99, 100.01), quote(4.0, 4.1), quote(1.0, 1.1))
    even = grid(made, market, GridRequest(84.0, 116.0, 9, 4))
    assert even.prices == [84.0, 88.0, 92.0, 96.0, 100.0, 104.0, 108.0, 112.0, 116.0]
    found = grid(made, market, GridRequest(84.0, 116.0, 9, 4, strikes=True))
    # 85, 90, 110 and 115: not 97 and 103, whose legs do not count, and no price for the stock.
    assert found.prices == sorted({*even.prices, 85.0, 90.0, 110.0, 115.0})
    assert len(found.values) == 4 and all(len(row) == 13 for row in found.values)
    # The values at the evenly spaced prices are those of the grid without the strikes.
    for row, before in zip(found.values, even.values, strict=True):
        assert [row[found.prices.index(p)] for p in even.prices] == before
    # Within the range only, the ends among it, and a strike that is a price is there once.
    inner = grid(made, market, GridRequest(90.0, 110.0, 5, 2, strikes=True))
    assert inner.prices == [90.0, 95.0, 100.0, 105.0, 110.0]
    # A leg that has settled is no leg of the grid.
    later = ticket(opt(-1, 100, "call"), opt(1, 105, "call", JAN))
    over = expiry(DEC, settled=True, tau=math.nan, df=math.nan, forward=math.nan)
    settled = context(quote(0.0, 0.0), quote(3.00, 3.10), dec=over)
    found = grid(later, settled, GridRequest(90.0, 110.0, 3, 2, strikes=True))
    assert found.prices == [90.0, 100.0, 105.0, 110.0]
    # A strike a float away from a price takes its place: 0.1 + 0.2 is not 0.3.
    cheap = ticket(opt(1, 0.3, "call"))
    found = grid(
        cheap, context(quote(0.05, 0.07), spot=0.3), GridRequest(0.1, 0.5, 5, 2, strikes=True)
    )
    assert found.prices == [0.1, 0.2, 0.3, 0.4, 0.5]


def test_a_grid_of_stock_alone_has_one_date() -> None:
    found = grid(
        ticket(shares(100, held=True, cost=90.0)),
        context(stock_quote(99.99, 100.01)),
        GridRequest(80.0, 120.0, 3, 60),
    )
    assert found.instants == [AT] and found.horizon is None
    assert found.values == [[-1000.0, 1000.0, 3000.0]]


def test_a_grid_that_cannot_be_valued_says_why() -> None:
    legs = (opt(-1, 100, "call"),)
    with pytest.raises(NotValued, match="no IV for the 100 call"):
        grid(ticket(*legs), context(quote(2.0, 2.1, iv=math.nan)), GridRequest(90.0, 110.0))
    with pytest.raises(NotValued, match="no price of the underlying"):
        grid(ticket(*legs), context(quote(2.0, 2.1), spot=math.nan), GridRequest(90.0, 110.0))
    with pytest.raises(NotValued, match="no leg is left"):
        grid(ticket(), context(), GridRequest(90.0, 110.0))
    with pytest.raises(NotValued, match="no open expiration"):
        gone = opt(-1, 100, "call", "SPY:2026-11-13")
        grid(ticket(gone), context(quote(2.0, 2.1)), GridRequest(90.0, 110.0))


@pytest.mark.parametrize(
    "request_,why",
    [
        (GridRequest(110.0, 90.0), "rises"),
        (GridRequest(-1.0, 90.0), "rises"),
        (GridRequest(math.nan, 90.0), "two numbers"),
        (GridRequest(90.0, 110.0, prices=401), "2 to 400 prices"),
        (GridRequest(90.0, 110.0, prices=1), "2 to 400 prices"),
        (GridRequest(90.0, 110.0, dates=0), "1 to 100 dates"),
        (GridRequest(90.0, 110.0, shift=101.0), "volatility points"),
        (GridRequest(90.0, 110.0, shifts={DEC: math.inf}), "volatility points"),
    ],
)
def test_a_grid_request_out_of_bounds(request_: GridRequest, why: str) -> None:
    with pytest.raises(TicketInvalid, match=why):
        check_grid(request_, 400, 100)


# ---------------------------------------------------------------------- the snapshot (STO-05)


def test_the_context_snapshot_is_json_without_gaps_made_up() -> None:
    quotes = (quote(0.38, 0.42), None, quote(1.08, 1.12), quote(0.48, 0.52))
    market = context(*quotes)
    found = snapshot(evaluate(ticket(*CONDOR), market, TASTY), market)
    text = json.dumps(found, allow_nan=False)  # no NaN gets into the state file
    back = json.loads(text)
    assert back["spot"] == 100.0 and back["at_us"] == 1795186800000000
    assert [leg["bid"] for leg in back["legs"]] == [0.38, None, 1.08, 0.48]
    assert back["legs"][0]["iv"] == 0.2 and back["legs"][0]["delta"] == 0.3
    assert back["totals"]["mid"] is None and back["totals"]["breakevens"] == []
    # The expirations of the ticket's legs that count; the market of this test has one more.
    # Until WP-1.6Z (2026-12-09) the list was whatever the context held, which in the service
    # was the same thing.
    assert {x["key"] for x in back["expirations"]} == {DEC} and JAN in market.expiries


# ---------------------------------------------------------------------- a leg without a mid
#
# The review of 2026-11-28: a leg without a bid has no mid, and the whole ticket then had no
# payoff and no margin. Decided the same day (owner): such a leg is valued by the model at the
# surface's IV at its strike, and the ticket says that it is estimated.


def no_mid(bid: float, ask: float, smile_iv: float, **more) -> Quote:
    """A quote that gives no mid, as the chain has it: no own IV, no Greeks."""
    nan = math.nan
    return Quote(
        "X",
        100.0,
        bid,
        ask,
        nan,
        "none",
        nan,
        nan,
        nan,
        nan,
        "none",
        False,
        smile_iv=smile_iv,
        **more,
    )


def test_a_leg_without_a_bid_is_valued_by_the_model_and_the_ticket_says_so() -> None:
    quotes = (quote(0.38, 0.42), quote(0.92, 0.98), quote(1.08, 1.12), no_mid(0.0, 0.52, 0.25))
    found = evaluate(ticket(*CONDOR), context(*quotes), TASTY)
    far = found.legs[3]
    tau = TAU[DEC]
    forward, df = 100.0 * math.exp(RATE * tau), math.exp(-RATE * tau)
    want = float(black_price(forward, 115.0, tau, df, 0.25, True))
    assert 0.0 < want < 0.52 and far.mid == pytest.approx(want, abs=1e-12)
    assert far.estimated and (far.iv, far.iv_source, far.greeks_source) == (
        0.25,
        "surface",
        "surface",
    )
    assert far.entry == far.mid and (far.bid, far.ask) == (0.0, 0.52)  # the quote stays the quote
    assert far.note == "no bid: the model's value at the smile's IV"
    # Its Greeks are the pricing core's at that IV, in the chain's units.
    h = 0.01
    up = float(black_price((100.0 + h) * math.exp(RATE * tau), 115.0, tau, df, 0.25, True))
    down = float(black_price((100.0 - h) * math.exp(RATE * tau), 115.0, tau, df, 0.25, True))
    assert far.delta == pytest.approx((up - down) / (2 * h), rel=1e-4) and 0 < far.delta < 0.05
    more = float(black_price(forward, 115.0, tau, df, 0.2505, True))
    less = float(black_price(forward, 115.0, tau, df, 0.2495, True))
    assert far.vega == pytest.approx((more - less) * 10, rel=1e-4) and far.vega > 0  # a point
    assert far.gamma > 0 and far.theta < 0
    # The ticket has everything again, and says that it holds an estimate.
    assert found.estimated and [m.estimated for m in found.legs] == [False, False, False, True]
    t = found.totals
    assert t.mid == pytest.approx(0.95 + 1.10 - 0.40 - want)
    assert math.isfinite(t.pnl) and math.isfinite(t.delta) and math.isfinite(t.theta)
    assert found.payoff is not None and found.payoff.exact
    assert found.payoff.max_profit == pytest.approx(100 * t.mid)
    assert found.payoff.max_loss == pytest.approx(100 * t.mid - 500)
    assert found.margin.requirement == pytest.approx(500.0) and found.margin.note is None
    assert any(n.startswith("estimated: 1 leg has no usable mid") for n in found.notes)
    # The natural price is the quote's: the far call is bought at its ask.
    assert t.natural == pytest.approx(0.92 + 1.08 - 0.42 - 0.52)
    # The grid and the stored context say it too.
    made = grid(ticket(*CONDOR), context(*quotes), GridRequest(80.0, 120.0, 5, 3))
    assert made.estimated
    stored = snapshot(found, context(*quotes))
    assert stored["estimated"] is True
    assert [leg["estimated"] for leg in stored["legs"]] == [False, False, False, True]
    json.dumps(stored, allow_nan=False)


def test_the_models_value_stays_inside_the_quote() -> None:
    """Not above the ask where there is one, and not below a bid that has no usable ask."""
    body = (opt(-1, 110.0, "call"), opt(1, 115.0, "call"))
    capped = evaluate(
        ticket(*body), context(quote(1.08, 1.12), no_mid(0.0, 0.52, 0.60)), TASTY
    ).legs[1]
    assert capped.mid == 0.52 and capped.estimated
    assert capped.note == "no bid: the model's value at the smile's IV; capped at the ask"
    assert capped.iv == 0.60  # the IV stays the smile's: the cap is on the value
    floored = evaluate(
        ticket(*body), context(quote(1.08, 1.12), no_mid(0.30, math.nan, 0.25)), TASTY
    ).legs[1]
    assert floored.mid == 0.30 and floored.estimated
    assert floored.note == "no ask: the model's value at the smile's IV; not below the bid"
    nothing = evaluate(
        ticket(*body), context(quote(1.08, 1.12), no_mid(math.nan, math.nan, 0.25)), TASTY
    ).legs[1]
    assert nothing.estimated and 0 < nothing.mid < 0.1
    assert nothing.note == "no quote: the model's value at the smile's IV"


def test_what_the_smile_says_of_itself_is_on_the_leg() -> None:
    body = (opt(-1, 110.0, "call"), opt(1, 115.0, "call"))
    weak = no_mid(0.0, 0.52, 0.25, smile_loose=True, smile_note="beyond the fitted strikes")
    found = evaluate(ticket(*body), context(quote(1.08, 1.12), weak), TASTY)
    far = found.legs[1]
    assert far.estimated and far.iv_source == "surface_loose"
    assert far.note == ("no bid: the model's value at the smile's IV; beyond the fitted strikes")


def test_without_a_smile_or_a_forward_the_leg_stays_without_a_value() -> None:
    body = (opt(-1, 110.0, "call"), opt(1, 115.0, "call"))
    cases: list[tuple[Quote, Expiry]] = [
        (no_mid(0.0, 0.52, math.nan), expiry(DEC)),  # no smile
        (no_mid(0.0, 0.52, 0.25), expiry(DEC, forward=math.nan)),  # no forward
        (no_mid(0.0, 0.52, 0.25), expiry(DEC, settled=True)),  # over
    ]
    for far, december in cases:
        found = evaluate(ticket(*body), context(quote(1.08, 1.12), far, dec=december), TASTY)
        assert not found.estimated and not found.legs[1].estimated
        assert math.isnan(found.legs[1].mid) and math.isnan(found.totals.mid)
    # A held leg is valued the same way: its P/L now counts from its purchase price.
    held = (opt(1, 115.0, "call", held=True, cost=0.40),)
    found = evaluate(ticket(*held), context(no_mid(0.0, 0.52, 0.25)), TASTY)
    assert found.estimated and found.legs[0].entry == 0.40
    assert found.totals.pnl == pytest.approx(100 * (found.legs[0].mid - 0.40))


# ---------------------------------------------------------------------- the totals' Greeks
#
# The review of 2026-11-28: gamma, theta and vega of a ticket were asserted with no value that
# could fail (every leg had the same Greeks, and a condor's cancel).


def greeks(bid: float, ask: float, delta: float, gamma: float, theta: float, vega: float) -> Quote:
    return Quote("X", 100.0, bid, ask, 0.2, "own", delta, gamma, theta, vega, "own", False)


def test_the_greeks_of_a_ticket_are_summed_over_its_legs_by_hand() -> None:
    """Two puts bought, a call sold, 100 shares held: per share the puts have delta -0.30,
    gamma 0.012, theta -0.040, vega 0.110; the call 0.45, 0.020, -0.065, 0.150.

    delta 2 x 100 x -0.30 - 100 x 0.45 + 100 = -5       gamma 2.4 - 2.0 = 0.4
    theta 2 x 100 x -0.040 + 100 x 0.065 = -1.5         vega 22 - 15 = 7"""
    body = (opt(2, 95.0, "put"), opt(-1, 105.0, "call"), shares(100, held=True, cost=99.0))
    quotes = (
        greeks(1.00, 1.10, -0.30, 0.012, -0.040, 0.110),
        greeks(2.00, 2.10, 0.45, 0.020, -0.065, 0.150),
        stock_quote(99.9, 100.1),
    )
    t = evaluate(ticket(*body), context(*quotes), TASTY).totals
    assert t.delta == pytest.approx(-5.0)
    assert t.gamma == pytest.approx(0.4)
    assert t.theta == pytest.approx(-1.5)
    assert t.vega == pytest.approx(7.0)
    # Twice the ticket has twice the Greeks: the quantity is in them.
    double = (opt(4, 95.0, "put"), opt(-2, 105.0, "call"), shares(200, held=True, cost=99.0))
    t2 = evaluate(ticket(*double), context(*quotes), TASTY).totals
    assert (t2.delta, t2.gamma, t2.theta, t2.vega) == pytest.approx((-10.0, 0.8, -3.0, 14.0))


# ---------------------------------------------------------------------- the dividends of stock


def test_a_stock_leg_is_credited_with_its_dividends_and_the_ticket_says_so() -> None:
    """Decided 2026-12-05 (owner, WP-1.5R): 100 shares and a short call across one dividend."""
    legs = (shares(100), opt(-1, 105.0, "call"))
    quotes = (stock_quote(99.99, 100.01), quote(1.48, 1.52, delta=0.25))
    ex = date(2026, 12, 4)
    paying = expiry(
        DEC, dividends=(((ex - TODAY).days / 365, 1.80),), ex_dividends=((ex, 1.80, True),)
    )
    plain = evaluate(ticket(*legs), context(*quotes), TASTY)
    found = evaluate(ticket(*legs), context(*quotes, dec=paying), TASTY)
    assert plain.payoff is not None and found.payoff is not None
    assert plain.payoff.breakevens == pytest.approx((98.50,))
    assert found.payoff.breakevens == pytest.approx((96.70,))
    assert found.payoff.max_profit == pytest.approx(plain.payoff.max_profit + 180.0)
    assert found.payoff.at_zero == pytest.approx(plain.payoff.at_zero + 180.0)
    note = (
        "payoff: the stock is credited with a dividend of 1.8 a share that goes ex on "
        "2026-12-04, projected from the last payment"
    )
    assert note in found.notes and not any("dividend" in n for n in plain.notes)
    assert found.dividends == ((ex, 1.80, True),) and plain.dividends == ()
    # What counts now does not move: the price, the P/L, the Greeks, the margin.
    assert found.totals == plain.totals and found.margin == plain.margin
    # The grid has it from the ex-date on.
    request = GridRequest(low=90.0, high=110.0, prices=3, dates=29)
    before, after = (
        grid(ticket(*legs), context(*quotes), request),
        grid(ticket(*legs), context(*quotes, dec=paying), request),
    )
    assert after.values[-1][0] == pytest.approx(before.values[-1][0] + 180.0, abs=0.01)
    assert after.values[0][0] == pytest.approx(before.values[0][0], abs=1.0)
    # Short stock owes it, and the ticket says that.
    short = (shares(-100), opt(-1, 95.0, "put"))
    owed = evaluate(ticket(*short), context(*quotes, dec=paying), TASTY)
    assert any("the short stock is debited with a dividend of 1.8 a share" in n for n in owed.notes)
    # A dividend that goes ex today is not ahead: the price has it out already.
    today = expiry(DEC, dividends=((0.0, 1.80),), ex_dividends=((TODAY, 1.80, False),))
    same = evaluate(ticket(*legs), context(*quotes, dec=today), TASTY)
    assert same.payoff == plain.payoff and same.notes == plain.notes
    # A ticket without stock says nothing of it.
    call = evaluate(ticket(opt(-1, 105.0, "call")), context(quotes[1], dec=paying), TASTY)
    assert not any("credited" in n for n in call.notes)


def test_a_leg_states_when_what_it_shows_was_received() -> None:
    """UI-05 (WP-1.5R, part 2): the page judges a leg as it judges a row of the quote list, by
    the receipt of what the leg is made of. An option: its quote. Stock: the price of the
    underlying. A leg whose mid is the model's value at the smile's IV: the fit of that smile."""
    earlier, fitted = AT - timedelta(seconds=40), AT - timedelta(seconds=12)
    seen = replace(quote(0.98, 1.02), received_at=earlier)
    modelled = replace(no_mid(0.0, 0.52, 0.25), received_at=earlier)
    legs = (shares(100), opt(-1, 105.0, "call"), opt(1, 115.0, "call"))
    quotes = (replace(stock_quote(99.9, 100.1), received_at=AT), seen, modelled)
    market = replace(context(*quotes, dec=expiry(DEC, smile_at=fitted)), spot_received_at=AT)
    found = evaluate(ticket(*legs), market, TASTY)
    assert found.spot_received_at == AT
    assert [leg.received_at for leg in found.legs] == [AT, earlier, fitted]
    assert found.legs[2].estimated and not found.legs[1].estimated
    # Without a quote there is nothing that was received.
    none = evaluate(ticket(opt(-1, 105.0, "call")), context(None), TASTY)
    assert none.legs[0].received_at is None and none.spot_received_at is None
