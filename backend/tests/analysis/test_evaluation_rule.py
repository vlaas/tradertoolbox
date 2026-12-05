"""An error in one model's numbers does not take the ticket with it (WP-1.5R, part 1).

The review of 2026-12-05 found that a settled leg with an entered limit made every evaluation of
its ticket fail: the limit's adjustment was NaN, the market-implied CVaR looked for a root of
NaN and raised, and the window kept the values from before the settlement. The prices, the
Greeks and the payoff went with one model's error. The rule since: each model's numbers are made
apart, an error of one is said on its numbers, and a value that is not finite never leaves a
model. No backend.
"""

import math
from dataclasses import replace
from typing import Any

import pytest

from analysis.test_implied import TAIL, expiry, market
from analysis.test_replica import KEY, LATER, RULES, TASTY, opt, quote, ticket
from s3t.analysis import implied, replica
from s3t.analysis import ticket as ticket_module
from s3t.analysis.probability import Probability, sound
from s3t.analysis.ticket import BelowRequest, Evaluation, below, evaluate

MODELS = (("market_implied", implied), ("tastytrade_replica", replica))
PUT = ticket(opt(-1, 470.0, "put"), limit=3.5)
PUT_QUOTE = quote(3.4, 3.6)


def both(t: Any = PUT, where: Any = None) -> Evaluation:
    where = market(PUT_QUOTE) if where is None else where
    return evaluate(t, where, TASTY, replica=RULES, implied=TAIL)


def of(found: Evaluation, model: str) -> list[Probability]:
    return [p for p in found.probabilities if p.model == model]


def rest(found: Evaluation) -> Evaluation:
    """The evaluation without its probability numbers."""
    return replace(found, probabilities=())


def boom(*_: Any, **__: Any) -> Any:
    raise ZeroDivisionError("made up")


@pytest.mark.parametrize(("name", "module"), MODELS)
def test_an_error_of_one_model_leaves_the_ticket_and_the_other_model(
    name: str, module: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    plain = both()
    assert all(p.value is not None for p in of(plain, "market_implied")[:3])
    monkeypatch.setattr(module, "probabilities", boom)
    found = both()
    # The prices, the Greeks, the payoff and the margin are those of the ticket without it.
    assert rest(found) == rest(plain)
    other = next(n for n, _ in MODELS if n != name)
    assert of(found, other) == of(plain, other)
    mine = of(found, name)
    assert [p.kind for p in mine] == [p.kind for p in of(plain, name)[:3]]
    for p in mine:
        assert p.value is None and p.reason == "the model failed here (ZeroDivisionError)"
        assert p.at == plain.at and p.version == of(plain, name)[0].version
        assert not p.estimated and not p.unreliable and p.notes == ()


@pytest.mark.parametrize(("name", "module"), MODELS)
def test_a_value_that_is_not_finite_never_leaves_a_model(
    name: str, module: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    plain = both()
    made = module.probabilities

    def spoiled(*args: Any, **more: Any) -> tuple[Probability, ...]:
        numbers = made(*args, **more)
        return tuple(
            replace(p, value=bad, reason=None, unreliable=True, notes=("a note",))
            for p, bad in zip(numbers, (math.nan, math.inf, -math.inf) * 9, strict=False)
        )

    monkeypatch.setattr(module, "probabilities", spoiled)
    found = both()
    assert rest(found) == rest(plain)
    for p in of(found, name):
        assert p.value is None and p.reason == "the model gives no number here"
        assert not p.unreliable and not p.estimated and p.notes == ()


def test_sound_keeps_a_number_that_has_a_value_or_a_reason() -> None:
    plain = both()
    assert sound(plain.probabilities) == plain.probabilities


def test_a_settled_leg_with_a_limit_leaves_the_ticket_its_values() -> None:
    """The finding itself: the front leg of a calendar has settled, and the ticket has an entered
    limit. The limit counts from the mid of the new legs, and one of them has none any more."""
    calendar = ticket(opt(-1, 470.0, "put"), opt(1, 470.0, "put", LATER), limit=-2.0)
    over = expiry(KEY, settled=True, tau=math.nan, df=math.nan, forward=math.nan, smile=None)
    where = market(None, quote(5.9, 6.1), expiries={KEY: over, LATER: expiry(LATER)})
    found = both(calendar, where)
    # The leg that is left has its price and its Greeks; the ticket says what it cannot show.
    assert found.legs[1].mid == pytest.approx(6.0) and found.legs[1].delta == 0.3
    assert found.payoff is None
    assert (
        "payoff: the limit covers a leg that has settled: nothing is left to count it from"
        in found.notes
    )
    for p in found.probabilities:
        assert p.value is None and p.reason is not None, p
    mine = of(found, "market_implied")
    assert all("the limit covers a leg that has settled" in (p.reason or "") for p in mine)


def test_a_settled_leg_without_a_limit_is_said_on_the_numbers_of_the_legs_left() -> None:
    calendar = ticket(opt(-1, 470.0, "put"), opt(1, 470.0, "put", LATER))
    over = expiry(KEY, settled=True, tau=math.nan, df=math.nan, forward=math.nan, smile=None)
    where = market(None, quote(5.9, 6.1), expiries={KEY: over, LATER: expiry(LATER)})
    found = both(calendar, where)
    assert "payoff: 1 settled legs are left out" in found.notes
    mine = of(found, "market_implied")[:3]
    assert all(p.value is not None for p in mine), [p.reason for p in mine]
    for p in mine:
        assert p.estimated
        assert "1 settled legs are left out: the number is of the legs that are left" in p.notes


@pytest.mark.parametrize("model", ["market_implied", "tastytrade_replica"])
def test_an_error_of_a_models_column_is_its_reason(
    model: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """P(below) over a grid of prices (PRB-15): a model's error is a column without values."""
    where = market(PUT_QUOTE)
    request = BelowRequest(low=450.0, high=550.0, prices=5, dates=1, model=model)
    plain = below(PUT, where, request, lambda when: None, RULES)
    assert plain.columns[-1].values is not None, plain.columns[-1].reason
    monkeypatch.setattr(implied, "expiration_column", boom)
    monkeypatch.setattr(replica, "below", boom)
    found = below(PUT, where, request, lambda when: None, RULES)
    assert found.prices == plain.prices
    last = found.columns[-1]
    assert last.values is None and last.reason == "the model failed here (ZeroDivisionError)"
    assert ticket_module.model_failures() >= 1
