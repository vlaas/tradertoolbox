"""The platform mode of a ticket, from given marks (WP-1.4, part 1): PRC-12, PRB-13, GEN-06. No
backend: the simulation in the pool and its cadence are in test_ticket_service.py.

The review of 2026-11-28 found that the replica's inputs did not reach a ticket: a leg had one
IV, the own one where the inversion worked, and the IV index was not there. And the replica's
clock is not the application's: it counts to 16:00 New York also on a half day."""

import math
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from s3t.analysis import replica
from s3t.analysis.probability import Probability
from s3t.analysis.replica import NOT_YET, Outcome
from s3t.analysis.replica_task import Inputs, Rules, Simulated, simulate
from s3t.analysis.ticket import Body, Context, Evaluation, Expiry, Leg, Quote, Ticket, evaluate
from s3t.pricing import tastytrade_replica as port
from s3t.pricing.margin import MarginConfig

NY = ZoneInfo("America/New_York")
AT = datetime(2026, 12, 1, 15, 30, tzinfo=UTC)  # a Tuesday, 10:30 New York
TODAY = date(2026, 12, 1)
KEY, LATER = "SPY:2026-12-15", "SPY:2027-01-15"
STAMP = AT - timedelta(minutes=12)
TASTY = MarginConfig.from_broker("tastytrade")
RULES = Rules(paths=4_000)
SPOT = 500.0


def opt(quantity: int, strike: float, right: str, key: str = KEY, **more: Any) -> Leg:
    return Leg(quantity, key, strike, right, **more)  # type: ignore[arg-type]


def ticket(*legs: Leg, revision: int = 1, **more: Any) -> Ticket:
    return Ticket("a1b2c3d4e5f6", "SPY", revision, Body(tuple(legs), **more), AT, AT)


def quote(bid: float, ask: float, *, own: float = 0.31, broker: float = 0.26) -> Quote:
    """A leg whose own IV is far from the broker's, so that a test sees which one was read."""
    return Quote(
        "X", 100.0, bid, ask, own, "own", 0.3, 0.01, -0.05, 0.4, "own", False, broker_iv=broker
    )


def expiry(key: str = KEY, **more: Any) -> Expiry:
    day = date.fromisoformat(key.split(":")[1])
    tau = (day - TODAY).days / 365
    facts: dict[str, Any] = {
        "key": key,
        "expiration_date": day,
        "settlement": "pm",
        # The application's own settlement instant: 13:00 New York, as on a half day.
        "settles_at": datetime(day.year, day.month, day.day, 18, 0, tzinfo=UTC),
        "settled": False,
        "forward": 777.0,  # nothing of the platform mode may read it
        "tau": tau,
        "df": 0.5,  # nor this
        "proportional": False,
        "american": True,
        "atm_iv": 0.9,  # nor the application's own IV at the money
        "broker_iv": 0.22,
    }
    return Expiry(**{**facts, **more})


def context(*quotes: Quote | None, at: datetime = AT, **more: Any) -> Context:
    facts: dict[str, Any] = {
        "at": at,
        "today": at.astimezone(NY).date(),
        "kind": "etf",
        "spot": SPOT,
        "spot_source": "quote",
        "quotes": tuple(quotes),
        "expiries": {KEY: expiry(), LATER: expiry(LATER)},
        "iv_index": 0.21,
        "iv_at": STAMP,
    }
    return Context(**{**facts, **more})


def numbers(found: Evaluation) -> dict[str, Probability]:
    assert [p.kind for p in found.probabilities] == ["pop", "p50", "cvar"]
    assert all(p.model == "tastytrade_replica" and p.version == "0.1" for p in found.probabilities)
    return {p.kind: p for p in found.probabilities}


PUT = ticket(opt(-1, 470.0, "put"), limit=3.5)
PUT_QUOTE = quote(3.4, 3.6)


def test_without_the_setting_a_ticket_has_no_probabilities() -> None:
    assert evaluate(PUT, context(PUT_QUOTE), TASTY).probabilities == ()


def test_pop_is_the_replicas_on_the_brokers_figures() -> None:
    found = numbers(evaluate(PUT, context(PUT_QUOTE), TASTY, replica=RULES))
    pop = found["pop"]
    legs = [port.Leg(-1, 470.0, "P", 0.26)]
    want = port.pop(legs, 3.5, SPOT, 0.22, AT, date(2026, 12, 15), zone=NY)
    assert pop.value == pytest.approx(want, abs=1e-12) and pop.reason is None
    assert pop.at == AT and pop.iv_at == STAMP  # its time of data, and the broker's figures'
    assert not pop.estimated and not pop.unreliable and pop.notes == ()
    assert pop.paths is None and pop.seed is None
    assert any("version 0.1" in line for line in pop.assumptions)
    assert any("132 of 139" in line for line in pop.assumptions)  # the replica's error
    assert any("16:00 New York" in line for line in pop.assumptions)
    # The simulation has not run: it is not of the event loop.
    assert found["p50"].value is None and found["p50"].reason == NOT_YET
    assert found["cvar"].value is None and found["cvar"].reason == NOT_YET


def test_the_platform_mode_reads_none_of_the_applications_figures() -> None:
    """The two models' inputs stay apart. Whatever the application's own IV of the leg, its
    forward, its discount factor, its IV at the money and its settlement instant are, the
    platform's numbers do not move."""
    plain = evaluate(PUT, context(PUT_QUOTE), TASTY, replica=RULES)
    other = context(
        quote(3.4, 3.6, own=0.55),
        expiries={KEY: expiry(forward=432.1, df=0.9, atm_iv=0.1, tau=0.5, settles_at=AT)},
    )
    assert evaluate(PUT, other, TASTY, replica=RULES).probabilities == plain.probabilities
    # And each of the broker's figures does move them.
    changes: tuple[dict[str, Any], ...] = (
        {"expiries": {KEY: expiry(broker_iv=0.3)}},
        {"spot": 505.0},
        {"at": AT + timedelta(hours=2)},
    )
    for change in changes:
        moved = evaluate(PUT, context(PUT_QUOTE, **change), TASTY, replica=RULES)
        assert numbers(moved)["pop"].value != numbers(plain)["pop"].value, change


def test_the_platforms_clock_is_not_the_settlement_instant() -> None:
    """On a half day the application settles at 13:00 and the platform still counts to 16:00.
    At 10:00 New York on the expiration day the horizon is six hours, not three."""
    day = date(2026, 11, 27)  # the day after Thanksgiving closes at 13:00
    at = datetime(2026, 11, 27, 15, 0, tzinfo=UTC)
    key = f"SPY:{day.isoformat()}"
    early = datetime(2026, 11, 27, 18, 0, tzinfo=UTC)
    half = expiry(key, settles_at=early, broker_iv=0.16, tau=3 / 24 / 365)
    put = ticket(opt(-1, 498.0, "put", key), limit=0.4)
    found = evaluate(
        put, context(quote(0.3, 0.5), at=at, expiries={key: half}), TASTY, replica=RULES
    )
    pop = numbers(found)["pop"]
    to_16 = port.pop([port.Leg(-1, 498.0, "P")], 0.4, SPOT, 0.16, at, day, zone=NY)
    need = 498.0 - 0.4 + 0.01

    def by_hand(hours: float) -> float:
        t = hours / 24 / 365
        z = (math.log(SPOT / need) + (port.RATE - 0.16**2 / 2) * t) / (0.16 * math.sqrt(t))
        return 100 * 0.5 * (1 + math.erf(z / math.sqrt(2)))

    assert pop.value == pytest.approx(to_16, abs=1e-12)
    assert pop.value == pytest.approx(by_hand(6.0), abs=1e-6)
    assert abs(by_hand(6.0) - by_hand(3.0)) > 3.0
    # A ticket that expires today has no P50 and no CVaR on the platform (PRB-13).
    assert "expires today" in (numbers(found)["p50"].reason or "")
    # Past 16:00 New York the replica has no time left: no POP, with the reason.
    late = context(quote(0.3, 0.5), at=at + timedelta(hours=7), expiries={key: half})
    gone = numbers(evaluate(put, late, TASTY, replica=RULES))["pop"]
    assert gone.value is None and "16:00 New York" in (gone.reason or "")


def test_the_simulation_takes_the_brokers_iv_of_each_leg_and_its_iv_index() -> None:
    strangle = ticket(opt(-2, 470.0, "put"), opt(-2, 530.0, "call"), limit=6.25)
    quotes = (quote(3.4, 3.6, broker=0.26), quote(2.7, 2.8, own=0.4, broker=0.18))
    found = evaluate(strangle, context(*quotes), TASTY, replica=RULES)
    gathered = replica.gather(found.legs, found.totals, context(*quotes), found.estimated)
    assert gathered.inputs == Inputs(
        legs=((-1.0, 470.0, "P", 0.26), (-1.0, 530.0, "C", 0.18)),  # per unit, the broker's IV
        limit=6.25,
        mid=found.totals.mid,
        spot=SPOT,
        expiry_iv=0.22,
        iv_index=0.21,
        now=AT,
        expiry=date(2026, 12, 15),
        quantity=2,
        multiplier=100.0,
    )
    assert replica.simulation_need(gathered) is None and gathered.inputs is not None
    result = simulate(gathered.inputs, RULES)
    legs = [port.Leg(-1, 470.0, "P", 0.26), port.Leg(-1, 530.0, "C", 0.18)]
    want = port.simulate(
        legs, 6.25, SPOT, 0.21, AT, date(2026, 12, 15), zone=NY, quantity=2, paths=4_000
    )
    assert (result.p50, result.cvar, result.paths) == (want.p50, want.cvar, 4_000)
    assert result.wall_s > 0

    outcome = Outcome(1, gathered.inputs, STAMP, False, (), result)
    merged = replica.with_simulation(found.probabilities, outcome, 1, RULES, found.payoff)
    p50, cvar = merged[1], merged[2]
    assert (p50.value, cvar.value) == (want.p50, want.cvar) and p50.reason is None
    assert (p50.paths, p50.seed, cvar.paths, cvar.seed) == (4_000, 0, 4_000, 0)
    assert p50.at == AT and p50.iv_at == STAMP and not p50.unreliable and not cvar.unreliable
    assert any("4,000 paths, seed 0" in line for line in cvar.assumptions)
    assert merged[0] == found.probabilities[0]  # POP is not touched
    # A run of another revision is not this ticket's.
    assert replica.with_simulation(found.probabilities, outcome, 2, RULES, found.payoff) == (
        found.probabilities
    )


@pytest.mark.parametrize(
    ("legs", "words"),
    [
        ((opt(-1, 470.0, "put"), Leg(100)), "no rule for a stock leg"),
        ((opt(-1, 470.0, "put"), opt(1, 465.0, "put", held=True, cost=1.0)), "a held leg"),
        ((opt(-1, 470.0, "put"), opt(1, 470.0, "put", LATER)), "one expiration; the ticket has 2"),
    ],
)
def test_what_the_replica_has_no_rule_for_is_not_computed(
    legs: tuple[Leg, ...], words: str
) -> None:
    quotes = tuple(
        Quote("SPY", 1.0, 499.9, 500.1, math.nan, "none", 1.0, 0.0, 0.0, 0.0, "own", False)
        if leg.stock
        else PUT_QUOTE
        for leg in legs
    )
    found = numbers(evaluate(ticket(*legs), context(*quotes), TASTY, replica=RULES))
    for number in found.values():
        assert number.value is None and words in (number.reason or ""), number


def test_another_multiplier_is_not_computed() -> None:
    mini = replace(PUT_QUOTE, multiplier=10.0)
    found = numbers(evaluate(PUT, context(mini), TASTY, replica=RULES))
    assert all("100 shares a contract" in (n.reason or "") for n in found.values())


def test_a_leg_without_the_brokers_iv_has_pop_and_no_simulation() -> None:
    """The application's own IV does not stand in: the inputs stay apart."""
    spread = ticket(opt(-1, 470.0, "put"), opt(1, 465.0, "put"), limit=1.2)
    without = replace(quote(2.2, 2.4, own=0.3), symbol="SPY 465P", broker_iv=math.nan)
    found = numbers(evaluate(spread, context(PUT_QUOTE, without), TASTY, replica=RULES))
    assert found["pop"].value is not None  # POP needs no IV of a leg
    for kind in ("p50", "cvar"):
        assert found[kind].value is None
        assert found[kind].reason == "the broker states no IV of SPY 465P"


def test_missing_figures_of_the_broker_are_said() -> None:
    no_index = numbers(evaluate(PUT, context(PUT_QUOTE, iv_index=None), TASTY, replica=RULES))
    assert no_index["pop"].value is not None
    assert no_index["p50"].reason == "the broker states no IV index of the underlying"
    bare = {KEY: expiry(broker_iv=math.nan)}
    no_iv = numbers(evaluate(PUT, context(PUT_QUOTE, expiries=bare), TASTY, replica=RULES))
    assert no_iv["pop"].value is None
    assert no_iv["pop"].reason == "the broker states no IV of this expiration"
    assert no_iv["p50"].reason == NOT_YET  # the simulation does not need it
    closed = numbers(evaluate(PUT, context(PUT_QUOTE, expiries={}), TASTY, replica=RULES))
    assert all(n.reason == "the expiration is not open" for n in closed.values())
    no_spot = context(PUT_QUOTE, spot=math.nan, spot_source="none")
    assert all(
        n.reason == "the underlying has no price"
        for n in numbers(evaluate(PUT, no_spot, TASTY, replica=RULES)).values()
    )


def test_an_index_option_has_pop_and_no_simulation() -> None:
    """The platform shows no P50 and no CVaR for an index option (PRB-13). An index has no
    quote: its last value is the price, and that is said."""
    index = context(PUT_QUOTE, kind="index", spot_source="trade")
    found = numbers(evaluate(PUT, index, TASTY, replica=RULES))
    assert found["pop"].value is not None and not found["pop"].estimated
    assert found["pop"].notes == ("an index has no quote: its last value is the price",)
    for kind in ("p50", "cvar"):
        assert found[kind].reason == "the platform shows no P50 and no CVaR for an index option"


def test_an_estimated_ticket_gives_estimated_probabilities() -> None:
    """A leg without a usable mid is valued by the model (WP-1.3R): the ticket is estimated,
    and so is every number of it."""
    spread = ticket(opt(-1, 470.0, "put"), opt(1, 465.0, "put"))
    no_bid = replace(quote(0.0, 2.4), smile_iv=0.27)
    found = evaluate(spread, context(PUT_QUOTE, no_bid), TASTY, replica=RULES)
    assert found.estimated
    for number in numbers(found).values():
        assert number.estimated
        assert "a leg of the ticket is valued by the pricing model" in number.notes
    gathered = replica.gather(found.legs, found.totals, context(PUT_QUOTE, no_bid), True)
    assert gathered.inputs is not None
    outcome = Outcome(
        1, gathered.inputs, STAMP, True, gathered.notes, simulate(gathered.inputs, RULES)
    )
    merged = replica.with_simulation(found.probabilities, outcome, 1, RULES, found.payoff)
    assert merged[1].value is not None and merged[1].estimated and merged[2].estimated


def test_a_stock_without_a_quote_takes_its_last_trade_and_is_estimated() -> None:
    last = context(PUT_QUOTE, spot_source="trade")
    pop = numbers(evaluate(PUT, last, TASTY, replica=RULES))["pop"]
    assert pop.value is not None and pop.estimated
    assert pop.notes == ("the underlying has no two-sided quote: its last trade stands in",)


def outcome_of(found: Evaluation, market: Context, rules: Rules = RULES) -> tuple[Probability, ...]:
    gathered = replica.gather(found.legs, found.totals, market, found.estimated)
    assert gathered.inputs is not None
    result = simulate(gathered.inputs, rules)
    outcome = Outcome(found.ticket.revision, gathered.inputs, market.iv_at, False, (), result)
    return replica.with_simulation(found.probabilities, outcome, 1, rules, found.payoff)


def test_what_the_findings_call_unreliable_is_marked() -> None:
    # A horizon beyond a year: POP and the simulation.
    far_key = "SPY:2028-01-21"
    far = context(quote(29.0, 31.0), expiries={far_key: expiry(far_key, broker_iv=0.24)})
    leaps = ticket(opt(-1, 470.0, "put", far_key), limit=30.0)
    found = evaluate(leaps, far, TASTY, replica=Rules(paths=500))
    pop, p50, _ = outcome_of(found, far, Rules(paths=500))
    assert pop.unreliable and "beyond a year" in pop.notes[-1]
    assert p50.unreliable and "beyond a year" in p50.notes[-1]

    # Computed at a weekend: the simulation, not POP.
    saturday = context(PUT_QUOTE, at=datetime(2026, 12, 5, 18, 0, tzinfo=UTC))
    found = evaluate(PUT, saturday, TASTY, replica=RULES)
    pop, p50, cvar = outcome_of(found, saturday)
    assert not pop.unreliable
    assert p50.unreliable and cvar.unreliable and "at a weekend" in p50.notes[-1]


def test_a_small_cvar_is_unreliable_unless_it_is_the_maximum_loss() -> None:
    # A narrow spread ends at its maximum loss, 0.2 - 1.0 a share, 80 dollars: the replica is
    # exact there (19 of 19 captures), so a value within 3 dollars of it is not marked.
    spread = ticket(opt(-1, 470.0, "put"), opt(1, 469.0, "put"), limit=0.2)
    quotes = (quote(3.4, 3.6, broker=0.26), quote(3.2, 3.4, broker=0.262))
    found = evaluate(spread, context(*quotes), TASTY, replica=RULES)
    assert found.payoff is not None and found.payoff.max_loss == pytest.approx(-80.0)
    cvar = outcome_of(found, context(*quotes))[2]
    assert cvar.value is not None and abs(cvar.value + 80.0) <= 3.0  # within 3 dollars of it
    assert not cvar.unreliable
    # A put far from the money: a tail of some dollars, not the maximum loss.
    far_put = ticket(opt(-1, 440.0, "put"), limit=0.3)
    cheap = quote(0.25, 0.35, broker=0.3)
    found = evaluate(far_put, context(cheap), TASTY, replica=RULES)
    cvar = outcome_of(found, context(cheap))[2]
    assert cvar.value is not None and abs(cvar.value) < 300
    assert cvar.unreliable and "below about 300 dollars" in cvar.notes[-1]


def test_the_seed_is_one_setting_and_the_numbers_move_only_with_the_inputs() -> None:
    market = context(PUT_QUOTE)
    found = evaluate(PUT, market, TASTY, replica=RULES)
    one, again = outcome_of(found, market), outcome_of(found, market)
    assert one == again  # the same inputs, the same numbers
    edited = evaluate(
        ticket(opt(-3, 470.0, "put"), limit=3.5, revision=1), market, TASTY, replica=RULES
    )
    more = outcome_of(edited, market)
    assert more[1].value == one[1].value  # P50 does not hang on the quantity
    assert more[2].value == pytest.approx(3 * (one[2].value or 0.0))  # the same paths, three times
    other = Rules(paths=4_000, seed=5)
    assert (
        outcome_of(evaluate(PUT, market, TASTY, replica=other), market, other)[1].value
        != one[1].value
    )


def test_when_a_run_is_due_again() -> None:
    """The signature of a run: equal signatures need no new run. The clock counts in steps, on
    a weekday before 16:00 New York only."""
    found = evaluate(PUT, context(PUT_QUOTE), TASTY, replica=RULES)
    base = replica.gather(found.legs, found.totals, context(PUT_QUOTE), False).inputs
    assert base is not None

    def sign(inputs: Inputs, rules: Rules = RULES) -> tuple[object, ...]:
        return replica.signature(inputs, rules, 300.0)

    assert sign(base) == sign(replace(base, now=AT + timedelta(seconds=200)))  # the same step
    assert sign(base) != sign(replace(base, now=AT + timedelta(seconds=400)))
    for change in (
        {"spot": 500.5},
        {"iv_index": 0.215},
        {"legs": ((-1.0, 470.0, "P", 0.27),)},
        {"limit": 3.6},
        {"quantity": 2},
    ):
        assert sign(base) != sign(replace(base, **change)), change
    assert sign(base) == sign(replace(base, expiry_iv=0.3))  # POP's input, not the simulation's
    assert sign(base) == sign(replace(base, mid=3.3))  # CVaR counts from the limit
    from_mid = Rules(paths=4_000, cvar_start="mid")
    assert sign(base, from_mid) != sign(replace(base, mid=3.3), from_mid)
    # After 16:00 New York and at a weekend the replica's time stands still.
    evening = replace(base, now=datetime(2026, 12, 1, 22, 0, tzinfo=UTC))
    assert sign(evening) == sign(replace(evening, now=evening.now + timedelta(hours=3)))
    saturday = replace(base, now=datetime(2026, 12, 5, 15, 0, tzinfo=UTC))
    assert sign(saturday) == sign(replace(saturday, now=saturday.now + timedelta(hours=5)))
    assert sign(saturday) != sign(replace(saturday, now=saturday.now + timedelta(days=1)))


def test_the_worker_needs_only_the_pricing_core() -> None:
    """The task's module is what a worker imports: the pricing core and nothing of the backend."""
    import ast
    from pathlib import Path

    import s3t.analysis.replica_task as task

    tree = ast.parse(Path(task.__file__).read_text())
    imported = {
        node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom) and node.module
    }
    assert {m for m in imported if m.startswith("s3t")} == {"s3t.pricing"}
    assert isinstance(
        simulate(
            Inputs(
                ((-1.0, 470.0, "P", 0.26),),
                3.5,
                3.5,
                SPOT,
                0.22,
                0.21,
                AT,
                date(2026, 12, 15),
                1,
                100.0,
            ),
            Rules(paths=200),
        ),
        Simulated,
    )


# --- the marks, after the review of 2026-12-05 (WP-1.5R) ------------------------------------------


def test_the_small_cvar_is_judged_per_unit_of_the_order() -> None:
    """`tt` took the 300 dollars on orders of one contract (all 15 small values), and found the
    CVaR proportional to the quantity. Ten units of a tail of about 100 dollars are as little
    checked as one: until 2026-12-05 the mark was taken on the whole order, and went at ten."""
    cheap = quote(1.6, 1.8, broker=0.27)
    one = evaluate(ticket(opt(-1, 460.0, "put"), limit=1.7), context(cheap), TASTY, replica=RULES)
    ten = evaluate(ticket(opt(-10, 460.0, "put"), limit=1.7), context(cheap), TASTY, replica=RULES)
    small, large = outcome_of(one, context(cheap))[2], outcome_of(ten, context(cheap))[2]
    assert small.value is not None and large.value is not None
    assert large.value == pytest.approx(10 * small.value)
    assert 30 < abs(small.value) < 300 < abs(large.value)
    assert small.unreliable and "below about 300 dollars" in small.notes[-1]
    assert large.unreliable and "below about 300 dollars a unit" in large.notes[-1]
    # The maximum loss is exact at any size: ten narrow spreads end 800 dollars down.
    spread = ticket(opt(-10, 470.0, "put"), opt(10, 469.0, "put"), limit=0.2)
    quotes = (quote(3.4, 3.6, broker=0.26), quote(3.2, 3.4, broker=0.262))
    found = evaluate(spread, context(*quotes), TASTY, replica=RULES)
    cvar = outcome_of(found, context(*quotes))[2]
    assert cvar.value is not None and abs(cvar.value + 800.0) <= 30.0 and not cvar.unreliable


def test_an_ex_dividend_date_inside_the_life_is_not_checked() -> None:
    """`tt/FINDINGS.md`: no ticket of its captures has an ex-dividend date inside its life, and
    dividends inside the simulation are "unknown". The application's schedule marks the
    numbers; it is no input: they are the same with and without it."""
    ex = date(2026, 12, 10)
    paying = context(PUT_QUOTE, expiries={KEY: expiry(ex_dividends=((ex, 1.80, True),))})
    plain = evaluate(PUT, context(PUT_QUOTE), TASTY, replica=RULES)
    found = evaluate(PUT, paying, TASTY, replica=RULES)
    gathered = replica.gather(found.legs, found.totals, paying, found.estimated)
    assert gathered.inputs is not None
    result = simulate(gathered.inputs, RULES)
    outcome = Outcome(1, gathered.inputs, paying.iv_at, False, (), result, None, gathered.unchecked)
    marked = replica.with_simulation(found.probabilities, outcome, 1, RULES, found.payoff)
    unmarked = outcome_of(plain, context(PUT_QUOTE))
    assert [p.value for p in marked] == [p.value for p in unmarked]
    for p in marked:
        assert p.unreliable, p.kind
        assert any("goes ex on 2026-12-10" in note and "not checked" in note for note in p.notes)
    assert not unmarked[0].unreliable
    # A date that is past, or today's, is not inside the life.
    past = context(PUT_QUOTE, expiries={KEY: expiry(ex_dividends=((TODAY, 1.80, False),))})
    assert not numbers(evaluate(PUT, past, TASTY, replica=RULES))["pop"].unreliable


def test_a_number_of_an_am_settled_expiration_is_unreliable() -> None:
    """Decided 2026-12-03 (owner): the replica counts the time to 16:00 New York on the
    expiration day, 6.5 hours past the settlement of an AM-settled expiration (SPXO, the SPX
    monthlies), and nobody compared that rule with the platform. Its numbers are marked and keep
    their values; the replica is not changed (built 2026-12-08, the backend session). The mark
    reads the expiration's settlement, which is no input of the replica."""
    am = context(PUT_QUOTE, expiries={KEY: expiry(settlement="am"), LATER: expiry(LATER)})
    plain = evaluate(PUT, context(PUT_QUOTE), TASTY, replica=RULES)
    found = evaluate(PUT, am, TASTY, replica=RULES)
    gathered = replica.gather(found.legs, found.totals, am, found.estimated)
    assert gathered.inputs is not None
    result = simulate(gathered.inputs, RULES)
    outcome = Outcome(1, gathered.inputs, am.iv_at, False, (), result, None, gathered.unchecked)
    marked = replica.with_simulation(found.probabilities, outcome, 1, RULES, found.payoff)
    unmarked = outcome_of(plain, context(PUT_QUOTE))
    assert [p.value for p in marked] == [p.value for p in unmarked]
    said = (
        f"{KEY} is AM-settled: the replica counts the time to 16:00 New York on the expiration "
        "day, and the platform's rule of time was not compared for an AM-settled expiration"
    )
    for p in marked:
        assert p.unreliable and p.notes[-1] == said, p.kind
    assert not any(p.unreliable for p in unmarked)
    # The probability below a price at the expiration, from the same distribution.
    values, reason, weak = replica.below([480.0, 500.0], am, KEY, RULES)
    assert values is not None and reason is None and weak == (said,)
    assert replica.below([480.0, 500.0], context(PUT_QUOTE), KEY, RULES)[2] == ()


def test_a_cvar_from_the_mid_needs_a_mid() -> None:
    """With ``cvar_start = "mid"`` and a limit entered on a leg without a mid, the CVaR was NaN:
    no value, no reason, and a run every 30 s, because a signature with NaN in it never equals
    itself (found 2026-12-05)."""
    from_mid = Rules(paths=500, cvar_start="mid")
    no_mid = quote(math.nan, 3.6)
    market = context(no_mid)
    found = evaluate(PUT, market, TASTY, replica=from_mid)
    assert math.isnan(found.totals.mid) and found.totals.limit == 3.5
    gathered = replica.gather(found.legs, found.totals, market, found.estimated)
    assert gathered.inputs is not None and replica.simulation_need(gathered) is None
    # Every evaluation makes its NaN anew: it is not the same object the next time.
    again = replace(gathered.inputs, mid=float("nan"))
    sign = replica.signature(gathered.inputs, from_mid, 300.0)
    assert sign == replica.signature(again, from_mid, 300.0)  # no new run for the same inputs
    _, p50, cvar = outcome_of(found, market, from_mid)
    assert p50.value is not None  # the P50 does not count from it
    assert cvar.value is None
    assert cvar.reason == "the ticket has no mid, and the CVaR is counted from the mid"
    # From the limit it has its value.
    limit = Rules(paths=500)
    found = evaluate(PUT, market, TASTY, replica=limit)
    assert outcome_of(found, market, limit)[2].value is not None
