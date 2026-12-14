"""The market-implied numbers of a ticket, from given marks (WP-1.4, part 2): PRB-01, PRB-04 to
PRB-06, PRB-13, GEN-06. No backend. The sums themselves are tested in
tests/pricing/test_implied.py against an independent integration; here it is what reaches a
ticket: which figures are read, what is marked, what is not shown, and the assignment flag.
"""

import ast
import json
import math
import random
import warnings
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any, get_args

import pytest

from analysis.test_replica import (
    AT,
    KEY,
    LATER,
    RULES,
    SPOT,
    TASTY,
    TODAY,
    context,
    opt,
    quote,
    ticket,
)
from analysis.test_replica import expiry as bare_expiry
from s3t.analysis import implied, replica
from s3t.analysis.chain import DateFacts
from s3t.analysis.probability import FAILED, Kind, Probability
from s3t.analysis.replica import Outcome, with_simulation
from s3t.analysis.replica_task import Inputs, Simulated, simulate
from s3t.analysis.ticket import (
    Below,
    BelowRequest,
    Context,
    Evaluation,
    Expiry,
    Leg,
    Quote,
    TicketInvalid,
    below,
    check_below,
    evaluate,
    snapshot,
    stopped_of,
    with_run,
)
from s3t.pricing import svi
from s3t.pricing.black76 import black_price
from s3t.pricing.surface import OK, SPARSE, SSVI, SVI, Slice, Surface

SIGMA = 0.2
FORWARD = 501.0
KINKED = (0.01, 0.9, 0.0, 0.05, 0.002)
"""A raw SVI smile with a kink too sharp for a density: g is below zero from 0.057 to 0.135."""
SRC = Path(__file__).resolve().parents[2] / "src" / "s3t"


def cdf(x: float) -> float:
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def smile(key: str = KEY, *, sigma: float = SIGMA, forward: float = FORWARD, **more: Any) -> Slice:
    """A flat smile of one expiration, fitted a little while ago: 20 % at every strike between
    two deviations each way."""
    day = date.fromisoformat(key.split(":")[1])
    tau = (day - TODAY).days / 365 + 1e-4  # the fit is some minutes older than the context
    sd = sigma * math.sqrt(tau)
    fields: dict[str, Any] = dict(
        key=key, tau=tau, df=1.0, spot=SPOT, forward=forward, forward_source="parity",
        forward_model=forward, parity=None, status=OK, model=SVI,
        x=(sigma**2, 0.0, 0.0, 0.0, 0.1), theta=None, shape=None, atm_iv=sigma, rmse=0.0008,
        quotes=40, fitted=40, outliers=0, k_min=-2 * sd, k_max=2 * sd,
        butterfly=svi.Butterfly(True, 0.5, 0.0, 0.1), calendar_ok=None,
    )  # fmt: skip
    return Slice(**{**fields, **more})


def expiry(key: str = KEY, **more: Any) -> Expiry:
    """The application's figures of an expiration, with its smile."""
    facts: dict[str, Any] = dict(forward=FORWARD, df=0.998, smile=smile(key), smile_at=AT)
    return bare_expiry(key, **{**facts, **more})


def market(*quotes: Any, **more: Any) -> Context:
    facts: dict[str, Any] = {"expiries": {KEY: expiry(), LATER: expiry(LATER)}}
    return context(*quotes, **{**facts, **more})


def numbers(found: Evaluation) -> list[Probability]:
    mine = [p for p in found.probabilities if p.model == "market_implied"]
    assert all(p.version == "1" and p.iv_at is None for p in mine)
    assert all((p.value is None) != (p.reason is None) for p in mine)
    assert all(p.value is None or math.isfinite(p.value) for p in mine)
    return mine


def value(p: Probability) -> float:
    assert p.value is not None, p.reason
    return p.value


def by_kind(found: Evaluation) -> dict[str, Probability]:
    return {p.kind: p for p in numbers(found)[:3]}


PUT = ticket(opt(-1, 470.0, "put"), limit=3.5)
PUT_QUOTE = quote(3.4, 3.6)
TAIL = 0.05


def own(t: Any = PUT, where: Context | None = None, **more: Any) -> Evaluation:
    where = market(PUT_QUOTE) if where is None else where
    return evaluate(t, where, TASTY, implied=TAIL, **more)


# --- the numbers ----------------------------------------------------------------------------------


def test_the_numbers_of_a_short_put_are_the_lognormals_on_a_flat_smile() -> None:
    """The application's forward, its time to its own settlement instant, the smile's IV."""
    found = own()
    x = found.ticket and market(PUT_QUOTE).expiries[KEY]
    sd = SIGMA * math.sqrt(x.tau)

    def below(price: float) -> float:
        return cdf(math.log(price / FORWARD) / sd + sd / 2)

    got = by_kind(found)
    assert list(got) == ["pop", "expected_pl", "cvar"]
    assert got["pop"].value == pytest.approx(100 * (1 - below(466.5)), abs=1e-9)
    put = 470.0 * below(470.0) - FORWARD * cdf(math.log(470.0 / FORWARD) / sd - sd / 2)
    assert got["expected_pl"].value == pytest.approx(100 * (3.5 - put), abs=1e-7)
    assert got["cvar"].value is not None and -600 < got["cvar"].value < -300  # in the put
    assert all(p.horizon == x.settles_at and p.at == AT for p in got.values())
    # The short strike and the breakeven each have the probability below them and of a touch.
    levels = numbers(found)[3:]
    assert [(p.kind, p.level, p.level_of) for p in levels] == [
        ("below", 466.5, "breakeven"),
        ("touch", 466.5, "breakeven"),
        ("below", 470.0, "strike"),
        ("touch", 470.0, "strike"),
    ]
    assert levels[0].value == pytest.approx(100 * below(466.5), abs=1e-9)
    assert levels[2].value == pytest.approx(100 * below(470.0), abs=1e-9)
    assert value(levels[1]) > value(levels[0])  # touched at some time, or more
    assert value(levels[3]) > value(levels[2])
    assert value(got["pop"]) + value(levels[0]) == pytest.approx(100.0, abs=1e-9)


def test_every_number_says_what_it_is(GEN06: None = None) -> None:
    """GEN-06: the model, its version and its assumptions on every number."""
    found = numbers(own())
    for p in found:
        text = " ".join(p.assumptions)
        assert p.model == "market_implied" and p.assumptions
        assert "risk-neutral" in text or "no risk premium" in text
    pop, mean, risk = found[:3]
    assert any("application's surface" in a and "SVI" in a for a in pop.assumptions)
    assert any("forward (parity)" in a for a in pop.assumptions)
    # The expected P/L is no edge, and says so (product definition 6.4, "not shown").
    assert mean.notes[0] == implied.NO_EDGE and "not an edge" in mean.notes[0]
    assert "about zero" in mean.notes[0]
    assert any("worst 5 %" in n for n in risk.notes)
    touch = next(p for p in found if p.kind == "touch")
    assert any("constant volatility" in a for a in touch.assumptions)
    below = next(p for p in found if p.kind == "below")
    assert "above this price: the rest of 100 %" in below.notes


def test_a_ticket_at_the_smiles_own_value_expects_about_nothing() -> None:
    """What the expected P/L measures: the entry price against the smile's value. Entered at
    that value it is the interest on the premium, entered a dime better it is ten dollars."""
    x = market(PUT_QUOTE).expiries[KEY]
    sd = SIGMA * math.sqrt(x.tau)
    undiscounted = 470.0 * cdf(math.log(470.0 / FORWARD) / sd + sd / 2) - FORWARD * cdf(
        math.log(470.0 / FORWARD) / sd - sd / 2
    )
    fair = undiscounted * x.df
    at_value = value(by_kind(own(ticket(opt(-1, 470.0, "put"), limit=fair)))["expected_pl"])
    assert at_value == pytest.approx(-100 * undiscounted * (1 - x.df), abs=1e-6)
    assert abs(at_value) < 0.2  # cents on a premium of dollars
    dime = ticket(opt(-1, 470.0, "put"), limit=fair + 0.10)
    better = value(by_kind(own(dime))["expected_pl"])
    assert better - at_value == pytest.approx(10.0, abs=1e-9)


# --- the two models apart -------------------------------------------------------------------------


def test_the_market_implied_model_reads_none_of_the_brokers_figures() -> None:
    """Whatever the broker's IV of the leg, of the expiration, its IV index, the time of its
    figures and the platform's rate are: no market-implied number moves."""
    plain = numbers(own())
    other = market(
        quote(3.4, 3.6, broker=0.61),
        expiries={KEY: expiry(broker_iv=0.44), LATER: expiry(LATER)},
        iv_index=0.9,
        iv_at=AT - timedelta(days=3),
        session_open=AT - timedelta(minutes=5),
    )
    assert numbers(own(where=other)) == plain
    assert numbers(own(where=other, replica=replace(RULES, rate=0.2))) == plain
    # And each of the application's own figures does move them.
    changes: tuple[dict[str, Any], ...] = (
        {"forward": 495.0},
        {"tau": 0.08},
        {"smile": smile(sigma=0.3)},
    )
    for change in changes:
        moved = own(where=market(PUT_QUOTE, expiries={KEY: expiry(**change)}))
        assert by_kind(moved)["pop"].value != by_kind(own())["pop"].value, change


def test_the_platform_mode_does_not_read_the_smile() -> None:
    """The other direction (part 1's test, with what part 2 added to the context)."""
    plain = evaluate(PUT, market(PUT_QUOTE), TASTY, replica=RULES).probabilities
    other = market(PUT_QUOTE, expiries={KEY: expiry(smile=smile(sigma=0.6), forward=432.1)})
    assert evaluate(PUT, other, TASTY, replica=RULES).probabilities == plain
    assert evaluate(PUT, context(PUT_QUOTE), TASTY, replica=RULES).probabilities != ()


def test_the_two_models_come_in_their_order_and_the_simulation_leaves_this_one() -> None:
    both = evaluate(PUT, market(PUT_QUOTE), TASTY, replica=RULES, implied=TAIL)
    models = [p.model for p in both.probabilities]
    assert models == ["market_implied"] * 7 + ["tastytrade_replica"] * 3  # this one first
    assert evaluate(PUT, market(PUT_QUOTE), TASTY).probabilities == ()
    inputs = Inputs(((-1.0, 470.0, "P", 0.26),), 3.5, 3.5, SPOT, 0.22, 0.21, AT, TODAY, 1, 100.0)
    run = Outcome(1, inputs, None, False, (), Simulated(71.0, -900.0, 3.4, 4000, 0.1, 0.1))
    merged = with_simulation(both.probabilities, run, 1, RULES, both.payoff)
    assert all(a is b for a, b in zip(merged[:7], both.probabilities[:7], strict=True))
    assert [p.value for p in merged[8:]] == [71.0, -900.0]


def test_neither_module_of_this_model_knows_the_replica() -> None:
    """PRC-12: the platform mode's conventions are used by nothing else."""
    for path in (SRC / "analysis" / "implied.py", SRC / "pricing" / "implied.py"):
        tree = ast.parse(path.read_text())
        names = {n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
        names |= {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        assert not any("replica" in name for name in names), path.name
        assert "broker_iv" not in path.read_text() and "iv_index" not in path.read_text()


def test_no_kind_exists_for_what_is_not_shown() -> None:
    """PRB-13; product definition 6.4: no percentage of early assignment, no Kelly fraction, no
    edge, no theta-to-tail score. A number that is not a kind cannot be sent."""
    assert set(get_args(Kind.__value__)) == {"pop", "p50", "cvar", "expected_pl", "below", "touch"}


# --- what is not shown, and what is marked (PRB-13) -----------------------------------------------


@pytest.mark.parametrize(
    ("change", "words"),
    [
        ({"smile": None}, "no smile of SPY:2026-12-15 yet"),
        ({"settled": True}, "has settled"),
        ({"forward": math.nan}, "no forward"),
        ({"tau": math.nan}, "no forward or no time"),
    ],
)
def test_without_a_distribution_nothing_is_shown_and_the_reason_is_said(change, words) -> None:
    found = numbers(own(where=market(PUT_QUOTE, expiries={KEY: expiry(**change)})))
    assert [p.kind for p in found] == ["pop", "expected_pl", "cvar"]
    for p in found:
        assert p.value is None and p.reason is not None
        assert not p.estimated and not p.unreliable and p.notes == ()
    if not change.get("settled") and "tau" not in change:
        assert all(words in (p.reason or "") for p in found)


def test_a_ticket_of_stock_alone_has_no_expiration_to_take_a_distribution_from() -> None:
    stock = ticket(Leg(100))
    found = numbers(own(stock, market(None)))
    assert all(p.value is None for p in found)
    assert all("no option leg" in (p.reason or "") for p in found)


@pytest.mark.parametrize(
    ("change", "words"),
    [
        ({"loose": True, "rmse": 0.012}, "misses its quotes by 1.2 volatility points"),
        ({"model": SSVI, "status": SPARSE, "x": None, "theta": 0.0016, "shape": (-0.5, 1.0, 0.3)},
         "the surface's shape and not a fit of its own"),
        ({"x": KINKED, "butterfly": svi.Butterfly(False, -0.26, 0.09, 0.1)},
         "fails its butterfly check"),
    ],
)  # fmt: skip
def test_a_weak_smile_marks_every_number_as_unreliable(change, words) -> None:
    where = market(PUT_QUOTE, expiries={KEY: expiry(smile=smile(**change))})
    found = numbers(own(where=where))
    assert len(found) == 7
    for p in found:
        assert p.value is not None and p.unreliable
        assert any(words in n for n in p.notes), (p.kind, p.notes)
    assert not any(p.unreliable for p in numbers(own()) if p.kind != "cvar")


def test_a_butterfly_failure_beyond_the_fitted_strikes_marks_no_number() -> None:
    """The check of a slice looks eight deviations out. The kinked smile breaks the condition
    from 0.057 to 0.135 in log-moneyness; the fit of the usual smile saw up to 0.078, so it
    fails inside. With a fit that saw up to 0.05 it fails beyond only (decided 2026-12-04)."""
    failed = svi.Butterfly(False, -0.26, 0.09, 0.1)
    kinked = smile(x=KINKED, butterfly=failed)
    k = [i / 1000 for i in range(-78, 79)]
    g = svi.g(k, *kinked.w(k))
    bad = [a for a, b in zip(k, g, strict=True) if b < svi.G_TOL]
    assert 0.05 < min(bad) < kinked.k_max  # the made-up smile is as the test says

    def notes(made: Slice) -> list[str]:
        where = market(PUT_QUOTE, expiries={KEY: expiry(smile=made)})
        return [n for p in numbers(own(where=where)) for n in p.notes]

    assert any("fails its butterfly check" in n for n in notes(kinked))
    beyond = smile(x=KINKED, butterfly=failed, k_max=0.05)
    assert not any("butterfly" in n for n in notes(beyond))
    # Without a fitted range nobody knows where it fails: the mark stays.
    blind = smile(x=KINKED, butterfly=failed, k_min=math.nan, k_max=math.nan)
    assert any("fails its butterfly check" in n for n in notes(blind))
    # A smile whose check passed is not looked at again.
    assert not any("butterfly" in n for n in notes(smile()))


def test_a_level_beyond_the_fitted_strikes_is_marked_and_says_how_much_lies_there() -> None:
    """The fit saw two deviations each way: about 2 % of the probability lies beyond each end.
    A strike out there is read from the extrapolated smile."""
    far = ticket(opt(-1, 440.0, "put"), limit=0.4)
    found = numbers(own(far, market(quote(0.35, 0.45))))
    strike = next(p for p in found if p.kind == "below" and p.level_of == "strike")
    assert strike.estimated and not strike.unreliable
    assert any("440 lies below the fitted strikes" in n and "2.4 %" in n for n in strike.notes)
    # The breakeven lies out there too, so POP says so; the strike of the first test does not.
    assert found[0].estimated and any("below the fitted strikes" in n for n in found[0].notes)
    near = numbers(own())
    assert not any(p.estimated for p in near if p.kind in ("pop", "below", "touch"))


BUY_WRITE_FOR_NOTHING = ticket(Leg(100), opt(-1, 510.0, "call"), limit=0.0)
"""100 shares and a short call, typed at a net price of 0: the P/L at a price of zero is exactly
0 and rises from there, so the breakeven is 0. Every ticket of bought shares and calls at a
typed net price of 0 has it. WP-1.6Z saw the warnings of such a ticket and did not keep it."""
SHARE = Quote("SPY", 1.0, 499.99, 500.01, math.nan, "none", 1.0, 0.0, 0.0, 0.0, "own", False)
SMILES = {
    "flat": lambda: smile(),
    "falling": lambda: smile(x=(0.02, 0.2, -0.6, 0.0, 0.1)),
    "rising": lambda: smile(x=(0.02, 0.2, 0.6, 0.0, 0.1)),
    "the surface's shape": lambda: smile(
        model=SSVI, x=None, theta=SIGMA**2 * smile().tau, shape=(-0.6, 1.2, 0.35)
    ),
}


@pytest.mark.parametrize("name", SMILES)
def test_a_breakeven_at_a_price_of_zero_is_not_asked_of_the_smile(name: str) -> None:
    """Decided 2026-12-10 (the backend fix session). Until then the smile was asked for the
    probability below a strike of 0 and for its IV there: it took the logarithm of 0, and the
    total variance came out infinite or no number (five or six warnings of numpy an evaluation
    on a skewed and on an SSVI smile). ``below`` and ``touch`` at 0 then said "the model gives no
    number here", and POP was marked ``estimated`` for a level beyond the fitted strikes, though
    nothing of it rests there. With numpy's warnings as errors, as here, the evaluation's guard
    caught the error and every market-implied number of the ticket was lost, the short strike's
    too.

    A breakeven at 0 stays a level. ``below`` there is a value, 0 %: no price lies below zero
    under any smile, so it has no mark of the smile. ``touch`` there is a reason and no value:
    the model's own answer is 0 %, which is its blind spot (no jump, no default) and nothing
    else."""
    where = market(
        SHARE, quote(2.9, 3.1), expiries={KEY: expiry(smile=SMILES[name]()), LATER: expiry(LATER)}
    )
    with warnings.catch_warnings():
        warnings.simplefilter("error")  # a warning of numpy is an error here
        found = own(BUY_WRITE_FOR_NOTHING, where)
    assert found.payoff is not None and found.payoff.breakevens == (0.0,)
    assert found.payoff.at_zero == 0.0
    mine = numbers(found)
    said = [(p.kind, p.level, p.value, p.reason) for p in mine]
    assert not any(p.reason is not None and FAILED in p.reason for p in mine), said
    pop = mine[0]
    assert pop.kind == "pop" and value(pop) == pytest.approx(100.0, abs=1e-9)
    assert not pop.estimated and not any("fitted strikes" in n for n in pop.notes)
    levels = {(p.kind, p.level): p for p in mine if p.level is not None}
    assert set(levels) == {("below", 0.0), ("touch", 0.0), ("below", 510.0), ("touch", 510.0)}
    below, touch = levels["below", 0.0], levels["touch", 0.0]
    assert below.level_of == touch.level_of == "breakeven"
    assert below.value == 0.0 and below.reason is None
    assert not below.estimated and not below.unreliable  # also on a weak smile: none is read
    assert below.notes[0] == implied.BELOW_ZERO and "nothing of the smile" in below.notes[0]
    assert "above this price: the rest of 100 %" in below.notes and below.assumptions
    assert touch.value is None and touch.reason == implied.NEVER_AT_ZERO
    assert "no jump and no default" in implied.NEVER_AT_ZERO
    # The short strike beside it is asked of the smile as before, and marked as before.
    strike, reached = levels["below", 510.0], levels["touch", 510.0]
    assert strike.level_of == reached.level_of == "strike"
    assert 50.0 < value(strike) < 80.0 and 50.0 < value(reached) < 80.0
    weak = name == "the surface's shape"
    assert strike.unreliable == reached.unreliable == pop.unreliable == weak


def test_cvar_says_how_much_of_its_tail_rests_on_the_extrapolated_smile() -> None:
    """A short put's worst 5 % reach below the fitted strikes, where the loss still grows: the
    number hangs on the smile out there. A spread that is flat there hangs only on how much
    probability lies there, which the smile at the last fitted strike says."""
    naked = by_kind(own())["cvar"]
    assert naked.unreliable and any(
        "of the tail lies beyond the fitted strikes" in n for n in naked.notes
    )
    assert any(n.startswith("47.4 % of the tail") for n in naked.notes)  # 2.4 % of the 5 %
    mean = by_kind(own())["expected_pl"]
    assert mean.estimated and not mean.unreliable
    assert any("where the P/L still changes" in n for n in mean.notes)

    spread = ticket(opt(-1, 480.0, "put"), opt(1, 475.0, "put"), limit=1.2)
    found = by_kind(own(spread, market(quote(3.4, 3.6), quote(2.2, 2.4))))
    assert not found["cvar"].unreliable and not found["expected_pl"].estimated
    assert found["cvar"].value == pytest.approx(-380.0, abs=1e-9)  # the maximum loss
    assert any("all the same result" in n for n in found["cvar"].notes)
    assert not any("all the same result" in n for n in naked.notes)


def test_a_leg_valued_by_the_model_marks_the_numbers_as_estimated() -> None:
    no_bid = quote(0.0, 0.05, own=math.nan)
    no_bid = replace(no_bid, iv=math.nan, iv_source="none", smile_iv=0.2)
    spread = ticket(opt(-1, 470.0, "put"), opt(1, 430.0, "put"), limit=3.4)
    found = own(spread, market(PUT_QUOTE, no_bid))
    assert found.estimated
    assert all(p.estimated for p in numbers(found))
    assert all(any("valued by the pricing model" in n for n in p.notes) for p in numbers(found))


def test_legs_of_a_later_expiration_are_a_models_value_and_never_the_brokers() -> None:
    calendar = ticket(opt(-1, 500.0, "call"), opt(1, 500.0, "call", LATER), limit=-6.0)
    found = numbers(own(calendar, market(quote(5.0, 5.2, own=0.2), quote(11.0, 11.4, own=0.21))))
    assert found[0].value is not None and all(p.estimated for p in found if p.value is not None)
    assert any("later expiration" in n for n in found[0].notes)
    # The short strike of the first expiration and the long one's own are read at their own
    # expirations; the breakevens at the first.
    assert {p.horizon for p in found} == {market().expiries[KEY].settles_at}
    # Where the later leg has only the broker's IV, its value at the first expiration would mix
    # the two models' inputs: nothing is shown.
    later = replace(quote(11.0, 11.4, own=0.24), iv_source="broker")
    found = numbers(own(calendar, market(quote(5.0, 5.2, own=0.2), later)))
    assert all(p.value is None and "the broker's IV" in (p.reason or "") for p in found)


def test_the_distribution_is_read_at_the_time_and_the_forward_of_now() -> None:
    """The fit is older than the context. The same smile in moneyness, a shorter time and a
    moved forward: the numbers are those of now, not of the fit."""
    older = smile(forward=FORWARD - 3.0)
    older = replace(older, tau=older.tau + 0.01)
    found = by_kind(own(where=market(PUT_QUOTE, expiries={KEY: expiry(smile=older)})))
    fresh = by_kind(own())
    assert found["pop"].value == pytest.approx(fresh["pop"].value, abs=1e-9)
    assert found["expected_pl"].value == pytest.approx(fresh["expected_pl"].value, abs=1e-6)


# --- the platform's figures of an earlier session -------------------------------------------------


def test_a_platform_number_on_figures_from_before_todays_open_is_marked() -> None:
    """Part 1's open proposal: for the first minutes of a session the broker has not renewed
    its IV figures, and the platform mode rests on those of the session before."""
    opened = AT - timedelta(minutes=10)
    stale = AT - timedelta(hours=20)
    old = context(PUT_QUOTE, iv_at=stale, session_open=opened)
    pop = evaluate(PUT, old, TASTY, replica=RULES).probabilities[0]
    assert pop.value is not None and pop.unreliable
    assert any("of an earlier session" in n and "New York" in n for n in pop.notes)
    # Renewed since the open, or outside a session: no mark.
    for facts in ({"iv_at": AT - timedelta(minutes=3), "session_open": opened},
                  {"iv_at": stale, "session_open": None}):  # fmt: skip
        pop = evaluate(PUT, context(PUT_QUOTE, **facts), TASTY, replica=RULES).probabilities[0]
        assert pop.value is not None and not pop.unreliable
    # A run of the simulation carries the session it was made in.
    both = evaluate(PUT, old, TASTY, replica=RULES).probabilities
    inputs = Inputs(((-1.0, 470.0, "P", 0.26),), 3.5, 3.5, SPOT, 0.22, 0.21, AT, TODAY, 1, 100.0)
    result = Simulated(71.0, -900.0, 3.4, 4000, 0.1, 0.1)
    marked = with_simulation(
        both, Outcome(1, inputs, stale, False, (), result, opened), 1, RULES, None
    )
    assert all(p.unreliable and any("earlier session" in n for n in p.notes) for p in marked[1:])
    plain = with_simulation(both, Outcome(1, inputs, stale, False, (), result), 1, RULES, None)
    assert not any("earlier session" in n for p in plain[1:] for n in p.notes)


# --- the assignment flag (PRB-06) -----------------------------------------------------------------


def flags(t: Any, where: Context) -> list[Any]:
    return list(evaluate(t, where, TASTY).assignments)


def test_a_short_put_in_the_money_against_the_interest_on_its_strike() -> None:
    """K (1 - DF) is what a holder gains by exercising now: 520 x 0.002 = 1.04 a share."""
    put = ticket(opt(-2, 520.0, "put"))
    for mid, state in ((20.5, "high"), (21.5, "watch"), (22.5, "low")):  # 0.5, 1.5, 2.5 over 20
        (flag,) = flags(put, market(quote(mid - 0.1, mid + 0.1)))
        assert (flag.state, flag.contracts, flag.right, flag.strike) == (state, 2, "put", 520.0)
        assert flag.dollars == pytest.approx(520.0 * 0.002 * 200) and flag.reason is None
        assert flag.extrinsic == pytest.approx((mid - 20.0) * 200) and flag.ex_date is None
        assert not flag.estimated and "interest of 1.04 a share" in flag.notes[0]


def test_a_short_call_in_the_money_against_the_next_dividend() -> None:
    ex = TODAY + timedelta(days=6)
    paying = {KEY: expiry(ex_dividends=((ex, 1.80, True), (ex + timedelta(days=91), 1.80, True)))}
    call = ticket(opt(-1, 480.0, "call"))
    for mid, state in ((21.0, "high"), (23.0, "watch"), (24.0, "low")):  # 1, 3, 4 over 20
        (flag,) = flags(call, market(quote(mid - 0.1, mid + 0.1), expiries=paying))
        assert (flag.state, flag.ex_date) == (state, ex)
        assert flag.dollars == pytest.approx(180.0) and flag.estimated  # a projected dividend
        assert any("projected" in n for n in flag.notes)
    # Without a dividend before the expiration a call is not exercised early.
    (flag,) = flags(call, market(quote(20.9, 21.1)))
    assert flag.state == "low" and flag.dollars is None
    assert "no ex-dividend date before the expiration" in flag.notes


def test_what_has_no_flag_and_what_cannot_be_said() -> None:
    # Out of the money: low, whatever the time value. No percentage anywhere.
    (flag,) = flags(PUT, market(PUT_QUOTE))
    assert flag.state == "low" and flag.notes == ("out of the money",)
    assert not any("percent" in f or "prob" in f for f in vars(flag))
    # A long option, stock and a European option have none.
    assert flags(ticket(opt(1, 520.0, "put")), market(quote(20.4, 20.6))) == []
    assert flags(ticket(Leg(100)), market(None)) == []
    european = {KEY: expiry(american=False)}
    assert flags(ticket(opt(-1, 520.0, "put")), market(quote(20.4, 20.6), expiries=european)) == []
    # Held and new legs of one contract count together: one short on balance.
    both = ticket(opt(-3, 520.0, "put", held=True, cost=18.0), opt(2, 520.0, "put"))
    (flag,) = flags(both, market(quote(20.4, 20.6), quote(20.4, 20.6)))
    assert flag.contracts == 1
    # A contract without a price says so and has no state.
    (flag,) = flags(ticket(opt(-1, 520.0, "put")), market(None))
    assert flag.state is None and flag.reason == "the contract has no price"
    assert flag.dollars is None and flag.extrinsic is None


# --- the snapshot ---------------------------------------------------------------------------------


def test_a_saved_ticket_keeps_the_new_numbers_under_the_same_format() -> None:
    where = market(quote(20.4, 20.6))
    found = evaluate(ticket(opt(-1, 520.0, "put")), where, TASTY, replica=RULES, implied=TAIL)
    kept = json.loads(json.dumps(snapshot(found, where), allow_nan=False))
    assert kept["v"] == 1
    mine = [p for p in kept["probabilities"] if p["model"] == "market_implied"]
    assert [p["kind"] for p in mine[:3]] == ["pop", "expected_pl", "cvar"]
    level = next(p for p in mine if p["kind"] == "touch" and p["level_of"] == "strike")
    assert level["level"] == 520.0 and level["level_of"] == "strike" and level["horizon_us"] > 0
    assert kept["probabilities"][-1]["level"] is None
    (flag,) = kept["assignments"]
    assert flag["state"] == "high" and flag["right"] == "put" and flag["ex_date"] is None


# --- the probability below a price, at an expiration and before it (PRB-15) -----------------------


def facts(when: datetime, *, earnings: date | None = None, later: Slice | None = None) -> DateFacts:
    """A date between now and the expirations KEY and LATER, on a surface of their two smiles."""
    first, second = smile(KEY), later or smile(LATER, sigma=0.24)
    tau = (when - AT).total_seconds() / 86400 / 365
    return DateFacts(when, tau, tau + 1e-4, FORWARD, Surface((first, second), None), AT, earnings)


def ask(t: Any = PUT, where: Context | None = None, **request: Any) -> Below:
    where = market(PUT_QUOTE) if where is None else where
    asked = BelowRequest(**{"low": 460.0, "high": 480.0, "prices": 3, **request})
    return below(t, where, asked, lambda when: facts(when), RULES)


def test_below_a_price_at_the_expiration_is_the_tickets_own_number() -> None:
    found = ask()
    assert (found.model, found.version, found.expiration) == ("market_implied", "1", KEY)
    assert found.prices == [460.0, 470.0, 480.0] and len(found.columns) == 1
    (last,) = found.columns
    own_number = next(p for p in numbers(own()) if p.kind == "below" and p.level == 470.0)
    assert last.values is not None and last.values[1] == pytest.approx(value(own_number), abs=1e-12)
    assert last.at == market().expiries[KEY].settles_at and not last.interpolated
    assert last.low == pytest.approx(FORWARD * math.exp(smile().k_min))
    assert not last.unreliable and any("SVI" in a for a in last.assumptions)
    assert list(last.values) == sorted(last.values) and 0 < last.values[0] < last.values[2] < 100


def test_below_a_price_at_earlier_dates_is_read_from_the_surface_between_its_smiles() -> None:
    found = ask(dates=4)
    now, early, late, last = found.columns
    # Now the price is known: every price above it has all of the probability below it.
    assert now.at == AT and now.values == (0.0, 0.0, 0.0)  # the spot is 500
    assert early.interpolated and late.interpolated and not last.interpolated
    assert AT < early.at < late.at < last.at
    # Before the first expiration its IV is kept at each moneyness: a flat 20 % here, so the
    # lognormal of the time that is left.
    for c in (early, late):
        tau = (c.at - AT).total_seconds() / 86400 / 365
        sd = SIGMA * math.sqrt(tau)
        want = [100 * cdf(math.log(x / FORWARD) / sd + sd / 2) for x in found.prices]
        assert c.values == pytest.approx(want, abs=1e-6) and not c.unreliable
        assert any("before the first expiration" in a for a in c.assumptions)
    # The nearer the date, the less lies below a price under the forward.
    assert early.values is not None and late.values is not None and last.values is not None
    assert early.values[0] < late.values[0] < last.values[0]


def test_a_date_between_two_expirations_and_what_marks_it() -> None:
    """Total variance linear in time between the two smiles. An earnings report between them,
    and smiles that cross where both were fitted, make the date unreliable."""
    settles = market().expiries[KEY].settles_at
    assert settles is not None
    between = settles + timedelta(days=10)
    prices = [470.0, 500.0, 530.0]
    plain = implied.date_column(between, prices, facts(between))
    assert plain.values is not None and plain.interpolated and not plain.unreliable
    assert any(f"between the smiles of {KEY} and {LATER}" in a for a in plain.assumptions)
    a, b = smile(KEY), smile(LATER, sigma=0.24)
    f = facts(between)
    share = (f.tau_fit - a.tau) / (b.tau - a.tau)
    w = ((1 - share) * SIGMA**2 * a.tau + share * 0.24**2 * b.tau) * f.tau / f.tau_fit
    want = [100 * cdf(math.log(x / FORWARD) / math.sqrt(w) + math.sqrt(w) / 2) for x in prices]
    assert plain.values == pytest.approx(want, abs=1e-9)

    report = implied.date_column(between, prices, facts(between, earnings=date(2026, 12, 22)))
    assert report.values == plain.values and report.unreliable
    assert any("an earnings report on 2026-12-22" in n for n in report.notes)
    # A later smile with less total variance than the earlier one: they cross.
    low = facts(between, later=smile(LATER, sigma=0.08))
    crossed = implied.date_column(between, prices, low)
    assert crossed.unreliable and any("cross inside the fitted strikes" in n for n in crossed.notes)
    # Not within what the two fits' own distance to their quotes explains (decided 2026-12-04):
    # the later smile half a percent of the variance below, with fits 0.4 % of the IV off or more.
    near = SIGMA * math.sqrt(0.995 * smile(KEY).tau / smile(LATER).tau)
    close = implied.date_column(between, prices, facts(between, later=smile(LATER, sigma=near)))
    assert not any("cross" in n for n in close.notes)
    # With fits that lie on their quotes the same half percent is a crossing.
    exact = Surface((smile(KEY, rmse=0.0), smile(LATER, sigma=near, rmse=0.0)), None)
    sharp = implied.date_column(between, prices, replace(facts(between), surface=exact))
    assert any("cross inside the fitted strikes" in n for n in sharp.notes)

    # A mix that breaks the butterfly condition where both fits saw quotes is marked; one that
    # breaks it beyond them only is not (decided 2026-12-04).
    def kinked(**more: Any) -> list[str]:
        pair = (smile(KEY, x=KINKED, **more), smile(LATER, x=KINKED, **more))
        mixed = replace(facts(between), surface=Surface(pair, None))
        return list(implied.date_column(between, prices, mixed).notes)

    assert any("mixed for this date fails its butterfly check" in n for n in kinked())
    assert not any("butterfly" in n for n in kinked(k_max=0.05))
    # Behind the last expiration, and without a surface, there is nothing.
    late = implied.date_column(between, prices, facts(between + timedelta(days=400)))
    assert late.values is None and "behind the last fitted expiration" in (late.reason or "")
    assert implied.date_column(between, prices, None).values is None


def test_the_platform_model_answers_at_the_expiration_only_from_its_own_pop() -> None:
    """PRB-15, "from the selected model". No rule is derived: the replica's POP of one long put
    a cent above the price is the probability of a price below it. Pinned here against the
    lognormal written out: the broker's IV of the expiration, the replica's rate, the wall
    clock to 16:00 New York."""
    found = ask(model="tastytrade_replica", dates=3)
    assert (found.model, found.version) == ("tastytrade_replica", "0.1")
    *earlier, last = found.columns
    assert all(
        c.values is None and "no rule for a date before" in (c.reason or "") for c in earlier
    )
    close = datetime(2026, 12, 15, 21, 0, tzinfo=UTC)  # 16:00 New York
    t = (close - AT).total_seconds() / 86400 / 365
    sd = 0.22 * math.sqrt(t)  # the broker's IV of the expiration in these tests
    mu = math.log(SPOT) + (RULES.rate - 0.22**2 / 2) * t
    want = [100 * cdf((math.log(x) - mu) / sd) for x in found.prices]
    assert last.values == pytest.approx(want, abs=1e-6)
    assert last.low is None and last.high is None and not last.interpolated
    assert any("not a figure the platform was seen to show" in a for a in last.assumptions)
    # It reads the broker's figures and none of the application's.
    other = market(PUT_QUOTE, expiries={KEY: expiry(smile=smile(sigma=0.5), forward=432.0)})
    assert ask(where=other, model="tastytrade_replica").columns[-1].values == last.values
    moved = market(PUT_QUOTE, expiries={KEY: expiry(broker_iv=0.3)})
    assert ask(where=moved, model="tastytrade_replica").columns[-1].values != last.values
    # Figures from before today's open mark it, as they mark the platform's POP.
    old = market(PUT_QUOTE, iv_at=AT - timedelta(hours=20), session_open=AT - timedelta(minutes=9))
    assert ask(where=old, model="tastytrade_replica").columns[-1].unreliable
    none = market(PUT_QUOTE, expiries={KEY: expiry(broker_iv=math.nan)})
    assert ask(where=none, model="tastytrade_replica").columns[-1].values is None


def test_what_a_question_below_a_price_may_ask() -> None:
    with pytest.raises(TicketInvalid, match="no expiration of this ticket"):
        ask(expiration=LATER)
    with pytest.raises(TicketInvalid, match="no option leg"):
        ask(ticket(Leg(100)), market(None))
    for bad in ({"low": 0.0}, {"high": 400.0}, {"prices": 1}, {"dates": 0}, {"model": "other"}):
        asked = BelowRequest(**{"low": 460.0, "high": 480.0, **bad})
        with pytest.raises(TicketInvalid):
            check_below(asked, 400, 100)
    check_below(BelowRequest(460.0, 480.0), 400, 100)
    # A ticket of two expirations is asked at the first one unless the other is named.
    calendar = ticket(opt(-1, 500.0, "call"), opt(1, 500.0, "call", LATER), limit=-6.0)
    where = market(quote(5.0, 5.2, own=0.2), quote(11.0, 11.4, own=0.21))
    assert ask(calendar, where).expiration == KEY
    assert ask(calendar, where, expiration=LATER).expiration == LATER


# --- the dividends of a stock leg (WP-1.5R) -------------------------------------------------------


def test_a_covered_call_across_a_dividend_is_not_charged_for_it() -> None:
    """The review of 2026-12-05: the distribution has the dividend taken out (the forward is
    lower by it), and the stock leg was not paid it. 100 shares and a short call across one
    dividend of 1.80 lost some points of POP and the dividend's dollars of expected P/L."""
    covered = ticket(Leg(100), opt(-1, 510.0, "call"))
    share = Quote("SPY", 1.0, 499.99, 500.01, math.nan, "none", 1.0, 0.0, 0.0, 0.0, "own", False)
    ex = date(2026, 12, 8)
    schedule = (((ex - TODAY).days / 365, 1.80),)
    # The same market either way: a forward below the spot by the dividend.
    forward = 498.4
    bare = {KEY: expiry(forward=forward, smile=smile(forward=forward), dividends=schedule)}
    paying = {
        KEY: expiry(
            forward=forward,
            smile=smile(forward=forward),
            ex_dividends=((ex, 1.80, False),),
            dividends=schedule,
        )
    }
    quotes = (share, quote(2.9, 3.1))
    # Without the ex-date in the context the stock rows had no dividend to be paid.
    before = by_kind(
        own(covered, market(*quotes, expiries={KEY: replace(bare[KEY], dividends=())}))
    )
    after = by_kind(own(covered, market(*quotes, expiries=paying)))
    assert value(after["expected_pl"]) == pytest.approx(value(before["expected_pl"]) + 180.0)
    assert 2.0 < value(after["pop"]) - value(before["pop"]) < 6.0
    assert value(after["cvar"]) == pytest.approx(value(before["cvar"]) + 180.0)
    assert not after["pop"].estimated
    # A projected dividend is an estimate, and the numbers say so.
    projected = replace(paying[KEY], ex_dividends=((ex, 1.80, True),))
    marked = by_kind(own(covered, market(*quotes, expiries={KEY: projected})))
    assert all(p.estimated for p in marked.values())
    assert all(
        "the stock is credited with a dividend that is projected from the last payment" in p.notes
        for p in marked.values()
    )
    assert value(marked["pop"]) == value(after["pop"])


# --- the time of the fit on a number (WP-1.5R) ----------------------------------------------------


def test_an_old_fit_read_with_its_iv_kept_is_not_what_its_quotes_price() -> None:
    """The finding in numbers, on a flat smile: a put that expires in three days, fitted on
    Friday. On Sunday the quotes are the same, so the same prices are fitted with a day of time
    left: the IV is higher and the distribution at the settlement is the one of Friday. Friday's
    fit read on Sunday with its IV kept has a third of the variance, and another POP. That is
    why the surface fits again by age, and why an old fit is said on the number."""
    key = "SPY:2026-12-04"
    put = ticket(opt(-1, 495.0, "put", key), limit=1.0)
    friday = expiry(key, tau=3 / 365, smile=smile(key))
    fresh = value(by_kind(own(put, market(quote(0.9, 1.1), expiries={key: friday})))["pop"])
    assert friday.smile is not None
    # The same prices fitted anew a day before the settlement: the total variance is the same.
    more = friday.smile.tau / (1 / 365)
    kept = replace(
        friday.smile,
        tau=1 / 365,
        x=(SIGMA**2 * more, 0.0, 0.0, 0.0, 0.1),
        atm_iv=SIGMA * math.sqrt(more),
    )
    again = expiry(key, tau=1 / 365, smile=kept)
    anew = value(by_kind(own(put, market(quote(0.9, 1.1), expiries={key: again})))["pop"])
    assert anew == pytest.approx(fresh, abs=0.3)
    # Friday's fit, read on Sunday.
    stale = expiry(key, tau=1 / 365, smile=friday.smile)
    read = value(by_kind(own(put, market(quote(0.9, 1.1), expiries={key: stale})))["pop"])
    assert read - fresh > 5.0, (fresh, read)


def test_a_number_carries_the_time_of_its_fit_and_an_old_fit_is_said() -> None:
    fitted = AT - timedelta(seconds=40)
    young = {KEY: expiry(smile_at=fitted, smile_not_live=3, smile_old_after_s=360.0)}
    found = own(where=market(PUT_QUOTE, expiries=young))
    plain = numbers(own())
    for p, q in zip(numbers(found), plain, strict=True):
        assert p.fit_at == fitted and p.not_live == 3, p.kind
        assert p.at == AT and (p.unreliable, p.notes) == (q.unreliable, q.notes)
    # A fit that should have been made again and was not: the value stays, and is marked.
    long_ago = AT - timedelta(minutes=23)
    old = {KEY: expiry(smile_at=long_ago, smile_old_after_s=360.0)}
    aged = own(where=market(PUT_QUOTE, expiries=old))
    for p, q in zip(numbers(aged), plain, strict=True):
        assert p.value == q.value and p.unreliable and p.fit_at == long_ago, p.kind
        assert any(
            "was fitted at 15:07:00 UTC, 23 minutes before these marks" in note for note in p.notes
        ), p.notes
    # The platform's numbers rest on no fit.
    platform = evaluate(PUT, market(PUT_QUOTE, expiries=old), TASTY, replica=RULES)
    assert all(p.fit_at is None and p.not_live is None for p in platform.probabilities)
    # A number without a value has the reason and nothing else.
    none = own(where=market(PUT_QUOTE, expiries={KEY: expiry(smile=None, smile_at=long_ago)}))
    assert all(p.value is None and p.fit_at is None for p in numbers(none))


def test_a_column_at_a_date_says_an_old_fit_too() -> None:
    surface = Surface((smile(), smile(LATER)), None)
    when = AT + timedelta(days=20)
    tau = 20 / 365
    facts = DateFacts(when, tau, tau, FORWARD, surface, AT - timedelta(minutes=23), None)
    young = implied.date_column(when, [480.0, 500.0], facts)
    assert young.values is not None and not young.unreliable
    told = replace(facts, at=AT, old_after_s=360.0, not_live=2)
    aged = implied.date_column(when, [480.0, 500.0], told)
    assert aged.values == young.values and aged.unreliable
    assert any("23 minutes before these marks" in note for note in aged.notes)
    assert aged.fit_at == facts.fit_at and aged.not_live == 2


# --- three texts that the backend did not make (the backend session, 2026-12-08) -----------------

AM_SAID = (
    f"{KEY} is AM-settled: it settles to the opening settlement price of 2026-12-15, made from "
    "the opening trades of the index's members, which can differ from the index's first value "
    "that morning"
)
FAR = "SPY:2028-01-21"
FAR_SAID = (
    f"the forward of {FAR} is biased low: it comes from put-call parity on American quotes, "
    "whose puts can be exercised early, and the expiration lies more than a year away (in a "
    "study of SPY and AMD on 2026-11-30, a few tenths of a point of P(below the forward))"
)
STOPPED_SAID = (
    f"the options of {KEY} stopped trading at 09:30 New York on 2026-12-01 (the broker's time): "
    "this number rests on their last quotes"
)


def test_a_number_of_an_am_settled_expiration_assumes_the_opening_settlement_price() -> None:
    """Decided 2026-12-03 (owner): an AM-settled option settles to the opening settlement price,
    made from the opening trades of the index's members. The assumptions of a market-implied
    number of such an expiration say so; its value and its marks are those of a PM one. A touch
    is about the path, not the settlement value, and says nothing of it."""
    am = market(PUT_QUOTE, expiries={KEY: expiry(settlement="am"), LATER: expiry(LATER)})
    found, plain = numbers(own(where=am)), numbers(own())
    assert [p.kind for p in found] == [p.kind for p in plain]
    for p, q in zip(found, plain, strict=True):
        assert (p.value, p.estimated, p.unreliable, p.notes) == (
            q.value,
            q.estimated,
            q.unreliable,
            q.notes,
        )
        assert AM_SAID not in q.assumptions
        assert (AM_SAID in p.assumptions) == (p.kind != "touch"), p.kind
    (column,) = ask(where=am).columns
    assert AM_SAID in column.assumptions
    (column,) = ask().columns
    assert AM_SAID not in column.assumptions


def test_the_forward_of_american_options_beyond_a_year_is_said_to_be_biased_low() -> None:
    """Decided 2026-12-04 (owner): on SPY and AMD beyond a year the parity forward lay below the
    model forward (requirements, section 3, "WP-1.4, part 2", item 8), which fits the early
    exercise of American puts. Said where the forward is parity's on American quotes and the
    expiration lies more than a year away; not of European options, not of a model forward,
    not within a year."""
    far_put = ticket(opt(-1, 470.0, "put", FAR), limit=30.0)

    def where(**more: Any) -> Context:
        return market(PUT_QUOTE, expiries={FAR: expiry(FAR, **more)})

    assert where().expiries[FAR].tau > 1.0
    found = numbers(own(far_put, where()))
    assert found and all(FAR_SAID in p.assumptions for p in found if p.kind != "touch")
    plain = {p.kind: p.value for p in found}
    for other in (
        where(american=False),
        where(american=None),
        where(smile=smile(FAR, forward_source="model")),
    ):
        unsaid = numbers(own(far_put, other))
        assert not any(FAR_SAID in p.assumptions for p in unsaid)
    assert {p.kind: p.value for p in numbers(own(far_put, where(american=False)))} == plain
    assert not any("biased low" in a for p in numbers(own()) for a in p.assumptions)


def test_a_number_on_quotes_that_no_longer_trade_says_so() -> None:
    """Decided 2026-12-03 (owner): a number of a ticket on quotes that no longer trade says so.
    The broker's instant is read and no rule of the application's own is stated; an instant
    that is not known says nothing. Both models' numbers with a value, and the expiration's
    column of either model, get the note; values and marks stay."""
    stopped = AT - timedelta(hours=1)  # 09:30 New York
    where = market(
        PUT_QUOTE, expiries={KEY: expiry(stops_trading_at=stopped), LATER: expiry(LATER)}
    )
    found = evaluate(PUT, where, TASTY, replica=RULES, implied=TAIL)
    plain = evaluate(PUT, market(PUT_QUOTE), TASTY, replica=RULES, implied=TAIL)
    assert {p.model for p in found.probabilities} == {"market_implied", "tastytrade_replica"}
    for p, q in zip(found.probabilities, plain.probabilities, strict=True):
        assert (p.value, p.estimated, p.unreliable) == (q.value, q.estimated, q.unreliable)
        assert p.notes == (q.notes if p.value is None else (*q.notes, STOPPED_SAID)), p.kind
    # The simulation's numbers come later, from its run.
    gathered = replica.gather(found.legs, found.totals, where, found.estimated)
    assert gathered.inputs is not None
    run = Outcome(1, gathered.inputs, where.iv_at, False, (), simulate(gathered.inputs, RULES))
    after = with_run(found.probabilities, run, 1, RULES, found.payoff, stopped_of(PUT, where))
    simulated = [p for p in after if p.kind in ("p50", "cvar") and p.model == "tastytrade_replica"]
    assert simulated and all(p.value is not None for p in simulated)
    assert all(p.notes.count(STOPPED_SAID) == 1 for p in after if p.value is not None)
    # Before the instant, and without one, nothing is said.
    for instant in (AT + timedelta(minutes=1), None):
        ahead = market(
            PUT_QUOTE, expiries={KEY: expiry(stops_trading_at=instant), LATER: expiry(LATER)}
        )
        said = evaluate(PUT, ahead, TASTY, replica=RULES, implied=TAIL)
        assert not any(STOPPED_SAID in p.notes for p in said.probabilities)
    # The expiration's column of each model.
    for model in ("market_implied", "tastytrade_replica"):
        (column,) = ask(where=where, model=model).columns
        assert column.values is not None and column.notes[-1] == STOPPED_SAID, model
        (column,) = ask(model=model).columns
        assert STOPPED_SAID not in column.notes


# --- WP-1.7R, part 1a (the review of 2026-12-14): one level over the line, and the levels ---------


def at_6000(*quotes: Any, forward: float = 6000.0, **fit: Any) -> Context:
    """The market at a price of 6,000, where the sizes of an index show what a price of 500 and
    one contract hid."""
    fitted = smile(forward=forward, **fit)
    return market(*quotes, spot=6000.0, expiries={KEY: expiry(forward=forward, smile=fitted)})


def credit_spread(units: int, short: float, long: float) -> Evaluation:
    """Put credit spreads 5900/5800 at the mids of two quotes: the maximum loss, below 5800,
    holds far more than the tail's 5 %."""
    t = ticket(opt(-units, 5900.0, "put"), opt(units, 5800.0, "put"))
    return own(t, at_6000(quote(short - 0.05, short + 0.05), quote(long - 0.05, long + 0.05)))


@pytest.mark.parametrize("units", [1, 3, 10, 50, 100, 1000])
def test_the_note_of_the_same_result_is_said_at_every_size(units: int) -> None:
    """The worst outcomes of a credit spread whose maximum loss holds more than the tail are one
    result, and the CVaR says so. The note was lost at 3, 50 and 100 contracts in about one
    made-up credit of seven: the kink beside the flat piece had a value some floats below the
    piece, the rule of one level joined the two ends of one piece only, and the note asked for
    1e-9 dollars. Values within ``LEVEL`` are one level over the whole line now, and the note
    reads ``LEVEL``."""
    lost = []
    draw = random.Random(units)
    for _ in range(150):
        long = draw.randint(200, 8000) / 200  # mids on half cents
        short = long + draw.randint(200, 8000) / 200
        risk = by_kind(credit_spread(units, short, long))["cvar"]
        loss = -(100.0 - (short - long)) * 100 * units
        assert value(risk) == pytest.approx(loss, abs=1e-6 * units)
        if not any("all the same result" in n for n in risk.notes):
            lost.append((short, long))
    assert not lost


def test_a_short_strike_on_the_last_fitted_strike_is_not_beyond_the_fitted_strikes() -> None:
    """The fit keeps the range of its strikes as logarithms against its forward. Read back as a
    price, its last strike came out a float below itself in one fit of seven (6600 as
    6599.999999999999), and a short call on it was "above the fitted strikes" and estimated, by
    the fit's forward alone. A level is compared in the logarithm, with a margin of rounding."""

    def rows(t: Any, forward: float, level: float) -> list[Probability]:
        fit = {"k_min": math.log(5400.0 / forward), "k_max": math.log(6600.0 / forward)}
        found = numbers(own(t, at_6000(quote(0.9, 1.1), forward=forward, **fit)))
        return [p for p in found if p.level == level]

    def said(p: Probability, words: str) -> bool:
        return p.estimated and any(words in n for n in p.notes)

    call = ticket(opt(-1, 6600.0, "call"), limit=1.0)
    forwards = [5900.0 + 0.337 * i for i in range(600)]
    off = sum(f * math.exp(math.log(6600.0 / f)) < 6600.0 for f in forwards)
    assert off > 50  # the strike read back as a price lies below itself that often
    marked = 0
    for forward in forwards:
        found = rows(call, forward, 6600.0)
        assert {p.kind for p in found} == {"below", "touch"}
        marked += any(p.estimated or any("fitted strikes" in n for n in p.notes) for p in found)
    assert marked == 0
    # A strike beyond the first or the last one is still said; one on the first is not.
    above = rows(ticket(opt(-1, 6605.0, "call"), limit=1.0), 6000.0, 6605.0)
    assert len(above) == 2 and all(said(p, "6605 lies above the fitted strikes") for p in above)
    under = rows(ticket(opt(-1, 5395.0, "put"), limit=1.0), 6000.0, 5395.0)
    assert len(under) == 2 and all(said(p, "5395 lies below the fitted strikes") for p in under)
    for forward in forwards[::50]:
        first = rows(ticket(opt(-1, 5400.0, "put"), limit=1.0), forward, 5400.0)
        assert len(first) == 2 and not any(p.estimated for p in first)


def test_a_held_short_leg_that_a_new_leg_closes_has_no_short_strike_rows() -> None:
    """The short strikes are those of what is short on balance, a contract's held and new legs
    together, as the assignment flags take them. A held short put with a new leg that buys it
    back had its two rows all the same (WP-1.4's)."""
    closing = ticket(
        opt(-1, 470.0, "put", held=True, cost=3.0), opt(1, 470.0, "put"), opt(-1, 480.0, "put")
    )
    where = market(PUT_QUOTE, PUT_QUOTE, quote(5.9, 6.1))
    strikes = [p for p in numbers(own(closing, where)) if p.level_of == "strike"]
    assert [(p.kind, p.level) for p in strikes] == [("below", 480.0), ("touch", 480.0)]
    # Half of it bought back: still short on balance.
    half = ticket(
        opt(-2, 470.0, "put", held=True, cost=3.0), opt(1, 470.0, "put"), opt(-1, 480.0, "put")
    )
    strikes = [p for p in numbers(own(half, where)) if p.level_of == "strike"]
    assert sorted({p.level for p in strikes if p.level is not None}) == [470.0, 480.0]
    # Bought on balance: no row.
    long = ticket(
        opt(-1, 470.0, "put", held=True, cost=3.0), opt(2, 470.0, "put"), opt(-1, 480.0, "put")
    )
    strikes = [p for p in numbers(own(long, where)) if p.level_of == "strike"]
    assert {p.level for p in strikes} == {480.0}


def test_a_calendar_at_the_models_own_value_expects_nothing_to_the_cent() -> None:
    """The review of 2026-12-14: the expected P/L and the CVaR of a ticket with later legs were
    summed on the line through the payoff's scan, and a long call calendar at the money at
    6,000 entered at the model's own value said +8.97 dollars, the scan's own sign. They are
    summed on the curve's own points now (``s3t.pricing.implied.curve``; its test against the
    curve's own sum is the pricing core's). Here the evaluation of a ticket: an index without
    carry on a flat smile, each leg at the model's value to the last digit. The probability of
    profit is the scan's line's, as it was."""
    price = 6000.0

    def index(key: str) -> Expiry:
        return expiry(
            key, forward=price, df=1.0, proportional=True, american=False,
            smile=smile(key, forward=price),
        )  # fmt: skip

    near, far = index(KEY), index(LATER)
    values = [float(black_price(price, price, x.tau, 1.0, SIGMA, True)) for x in (near, far)]
    pops = []
    for units in (1, 300):
        calendar = ticket(opt(-units, price, "call"), opt(units, price, "call", LATER))
        where = market(
            *(quote(v, v, own=SIGMA) for v in values),
            spot=price, kind="index", expiries={KEY: near, LATER: far},
        )  # fmt: skip
        found = own(calendar, where)
        mine = by_kind(found)
        debit = (values[1] - values[0]) * 100 * units
        assert abs(value(mine["expected_pl"])) < 0.005 * units
        assert -debit < value(mine["cvar"]) < -0.5 * debit  # the worst lose most of the debit
        assert all(
            p.estimated and any("later expiration" in n for n in p.notes) for p in mine.values()
        )
        # POP: read on the payoff's own line, with nothing of the curve's points.
        assert found.payoff is not None and not found.payoff.exact
        assert 40.0 < value(mine["pop"]) < 60.0
        pops.append(value(mine["pop"]))
    assert pops[1] == pytest.approx(pops[0], abs=1e-9)
