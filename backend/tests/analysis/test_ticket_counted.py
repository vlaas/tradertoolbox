"""A leg that does not count leaves every figure of its ticket as it is (WP-1.6Z; decided
2026-12-09, owner). No backend: the service and the reference market are in
test_ticket_service.py and tests/reference.

A leg may stand at a quantity of zero, and a leg may be left out with its quantity and side.
The rule of the package: **a ticket with such a leg gives what the ticket without it gives**,
in the name, the units, the prices and totals, the payoff, the margin, the numbers of both
models, the dividends, the assignment flags, the notes, the grid, the probability below a price,
the snapshot of a saved copy and what the replica's simulation is handed. Until the package a
quantity of zero was no ticket, and every reader of the legs would have taken one: a leg of a
later expiration made the payoff a model's value, a second expiration left the replica without a
number, a strike became a level of the line, and a leg without a price left the grid without
values.

The tickets are drawn: legs that count in two expirations with their quotes, stock, held legs,
and among them, at any place, legs that do not count: at zero, left out, or both; of the same
contracts' expirations, of one that has settled, of one that the market does not have; with a
quote, with none, with one that is no number or is crossed.
"""

import math
from collections.abc import Callable
from dataclasses import dataclass, fields, is_dataclass, replace
from datetime import date, timedelta
from itertools import pairwise
from typing import Any

import numpy as np
from hypothesis import assume, given, settings
from hypothesis import strategies as st

from analysis.test_implied import TAIL, facts, smile
from analysis.test_implied import expiry as market_expiry
from analysis.test_replica import AT, KEY, LATER, RULES, SPOT, TASTY, context
from analysis.test_replica import expiry as bare_expiry
from s3t.analysis import replica
from s3t.analysis.ticket import (
    BelowRequest,
    Body,
    Context,
    Evaluation,
    Expiry,
    Grid,
    GridRequest,
    Leg,
    NotValued,
    Quote,
    Ticket,
    TicketInvalid,
    below,
    check,
    evaluate,
    grid,
    snapshot,
    stopped_of,
)
from s3t.pricing.black76 import black_price

GONE = "SPY:2026-11-27"
"""An expiration that has settled."""
NOWHERE = "SPY:2027-06-18"
"""An expiration that the market of the test does not have."""
LIVE = (KEY, LATER)
STRIKES = (460.0, 470.0, 480.0, 490.0, 500.0, 510.0, 520.0, 530.0, 540.0)
IV = 0.2
NAN = math.nan


def expiries(*, index: bool, stops: bool, later_stops: bool) -> dict[str, Expiry]:
    """Two open expirations with their smiles, dividends ahead and the broker's figures, and
    one that has settled."""
    style: dict[str, Any] = {"american": not index, "proportional": index}
    before = AT - timedelta(hours=1)
    return {
        KEY: market_expiry(
            KEY,
            dividends=((7 / 365, 1.2),),
            ex_dividends=((date(2026, 12, 8), 1.2, False),),
            stops_trading_at=before if stops else None,
            **style,
        ),
        LATER: market_expiry(
            LATER,
            smile=smile(LATER, sigma=0.24),
            dividends=((7 / 365, 1.2), (40 / 365, 1.25)),
            ex_dividends=((date(2026, 12, 8), 1.2, False), (date(2027, 1, 10), 1.25, True)),
            stops_trading_at=before if later_stops else None,
            **style,
        ),
        GONE: bare_expiry(GONE, settled=True, stops_trading_at=before, **style),
    }


@dataclass(frozen=True)
class Slot:
    """One leg of a drawn ticket, and what the market says of it."""

    leg: Leg
    quote: str
    """priced, no_bid, none, nan or crossed."""
    broker_iv: bool


def quote_of(slot: Slot, market: dict[str, Expiry]) -> Quote | None:
    leg = slot.leg
    if slot.quote == "none":
        return None
    if leg.stock:
        bid, ask = (NAN, NAN) if slot.quote == "nan" else (SPOT - 0.05, SPOT + 0.05)
        return Quote("SPY", 1.0, bid, ask, NAN, "none", 1.0, 0.0, 0.0, 0.0, "own", False)
    assert leg.expiration is not None and leg.strike is not None
    x = market.get(leg.expiration)
    broker = 0.26 if slot.broker_iv else NAN
    if slot.quote == "nan" or x is None or x.settled:
        return Quote("X", 100.0, NAN, NAN, NAN, "none", NAN, NAN, NAN, NAN, "none", False)
    worth = float(black_price(x.forward, leg.strike, x.tau, x.df, IV, leg.right == "call"))
    bid, ask = round(max(worth - 0.05, 0.01), 2), round(worth + 0.05, 2)
    if slot.quote == "no_bid":
        bid = 0.0
    if slot.quote == "crossed":
        bid, ask = ask + 1.0, ask
    return Quote(
        "X", 100.0, bid, ask, IV, "own", 0.3, 0.01, -0.05, 0.4, "own", False,
        smile_iv=IV, broker_iv=broker, received_at=AT,
    )  # fmt: skip


@st.composite
def slots(draw: st.DrawFn) -> Slot:
    held = draw(st.booleans())
    stock = draw(st.integers(0, 5)) == 0
    counts = draw(st.booleans())
    key = None
    if not stock:
        key = draw(st.sampled_from((KEY, KEY, LATER, GONE, NOWHERE)))
        counts = counts and key in LIVE  # the legs that count are of the open expirations
    size = st.sampled_from((50, 100, 300)) if stock else st.integers(1, 3)
    quantity = draw(size) * draw(st.sampled_from((1, -1)))
    out = False
    if not counts:
        quantity, out = draw(st.sampled_from(((0, False), (0, True), (quantity, True))))
    cost = draw(st.floats(0.5, 600.0).map(lambda x: round(x, 2))) if held else None
    if stock:
        leg = Leg(quantity, held=held, cost=cost, out=out)
    else:
        strike, right = draw(st.sampled_from(STRIKES)), draw(st.sampled_from(("call", "put")))
        leg = Leg(quantity, key, strike, right, held, cost, out)  # type: ignore[arg-type]
    # A leg that counts mostly has its quote; one that does not has anything.
    kinds = ("priced", "priced", "priced", "no_bid", "none") if counts else (
        "priced", "no_bid", "none", "nan", "crossed"
    )  # fmt: skip
    return Slot(leg, draw(st.sampled_from(kinds)), draw(st.booleans()))


@dataclass(frozen=True)
class Case:
    """A ticket with legs that do not count, the ticket without them, and the market of each."""

    full: Ticket
    market: Context
    plain: Ticket
    plain_market: Context


@st.composite
def cases(draw: st.DrawFn) -> Case:
    drawn = draw(
        st.lists(slots(), min_size=1, max_size=8, unique_by=lambda s: (s.leg.held, s.leg.contract))
    )
    assume(any(not s.leg.counts for s in drawn))
    limit = draw(st.none() | st.floats(-20.0, 20.0).map(lambda x: round(x, 2)))
    basis = draw(st.sampled_from(("cost", "now")))
    index = draw(st.booleans())
    market = expiries(index=index, stops=draw(st.booleans()), later_stops=draw(st.booleans()))
    more: dict[str, Any] = {
        "expiries": market,
        "kind": "index" if index else "etf",
        "notes": draw(st.sampled_from(((), ("SPY: 3 of 40 quotes are cut by the budget",)))),
        "iv_index": draw(st.sampled_from((0.21, None))),
        "spot_source": draw(st.sampled_from(("quote", "trade"))),
    }
    legs = tuple(s.leg for s in drawn)
    check(Body(legs, None, limit, basis), 16)  # what is drawn is a ticket
    where = context(*(quote_of(s, market) for s in drawn), **more)
    kept = [s for s in drawn if s.leg.counts]
    full = Ticket("a1b2c3d4e5f6", "SPY", 3, Body(legs, None, limit, basis), AT, AT)
    plain = replace(full, body=replace(full.body, legs=tuple(s.leg for s in kept)))
    plain_market = replace(where, quotes=tuple(quote_of(s, market) for s in kept))
    return Case(full, where, plain, plain_market)


def differs(a: Any, b: Any, where: str = "it", but: tuple[str, ...] = ()) -> str | None:
    """The first place where two results differ, in words; None when they are the same. A
    number that is no number is the same as another one: a ticket without a price has many."""
    if is_dataclass(a) and not isinstance(a, type) and type(a) is type(b):
        for f in fields(a):
            if f.name in but:
                continue
            found = differs(getattr(a, f.name), getattr(b, f.name), f"{where}.{f.name}")
            if found is not None:
                return found
        return None
    if isinstance(a, float) and isinstance(b, float):
        return None if a == b or (a != a and b != b) else f"{where}: {a!r} against {b!r}"
    if isinstance(a, np.ndarray) and isinstance(b, np.ndarray):
        same = a.shape == b.shape and np.array_equal(a, b, equal_nan=True)
        return None if same else f"{where}: arrays differ"
    if isinstance(a, dict) and isinstance(b, dict):
        if a.keys() != b.keys():
            return f"{where}: the keys {sorted(a)} against {sorted(b)}"
        for key in a:
            if key in but:
                continue
            found = differs(a[key], b[key], f"{where}[{key!r}]")
            if found is not None:
                return found
        return None
    if isinstance(a, (tuple, list)) and type(a) is type(b):
        if len(a) != len(b):
            return f"{where}: {len(a)} entries against {len(b)}: {a!r} against {b!r}"
        for i, (x, y) in enumerate(zip(a, b, strict=True)):
            found = differs(x, y, f"{where}[{i}]")
            if found is not None:
                return found
        return None
    return None if type(a) is type(b) and a == b else f"{where}: {a!r} against {b!r}"


def answer(make: Callable[[], Any]) -> Any:
    """What a question gives, or how it is refused."""
    try:
        return make()
    except (NotValued, TicketInvalid) as e:
        return (type(e).__name__, str(e))


def both(ticket: Ticket, where: Context) -> Evaluation:
    return evaluate(ticket, where, TASTY, replica=RULES, implied=TAIL)


@settings(max_examples=300)
@given(cases())
def test_the_evaluation_is_that_of_the_ticket_without_the_legs_that_do_not_count(c: Case) -> None:
    """Every figure: the name and the strategy, the units, the prices and totals, the payoff,
    the margin, the numbers of both models, the dividends, the assignment flags and the notes;
    and the marks of the legs that count, which are all that a reader of ``legs`` is given."""
    full, plain = both(c.full, c.market), both(c.plain, c.plain_market)
    assert differs(full, plain, but=("ticket", "rows")) is None
    assert full.ticket is c.full and plain.ticket is c.plain
    # The rows are of the record: one of every leg, in its order, the legs that count among them.
    assert [m.leg for m in full.rows] == list(c.full.body.legs)
    assert [m.leg for m in full.legs] == list(c.plain.body.legs)
    counting = tuple(m for m in full.rows if m.leg.counts)
    assert differs(counting, full.legs) is None and differs(plain.rows, plain.legs) is None


@settings(max_examples=200)
@given(cases())
def test_what_the_replica_is_handed_is_that_of_the_ticket_without_them(c: Case) -> None:
    """The legs are chosen before the replica is called (``s3t.pricing.tastytrade_replica`` is
    ``tt``'s and is not changed): its inputs, what a run still needs and what a run hangs on are
    those of the ticket without the legs. The service hands it the whole market."""
    full, plain = both(c.full, c.market), both(c.plain, c.plain_market)
    mine = replica.gather(full.legs, full.totals, c.market, full.estimated)
    other = replica.gather(plain.legs, plain.totals, c.plain_market, plain.estimated)
    assert differs(mine, other) is None
    assert replica.simulation_need(mine) == replica.simulation_need(other)
    if mine.inputs is not None and other.inputs is not None:
        assert replica.signature(mine.inputs, RULES, 60.0) == replica.signature(
            other.inputs, RULES, 60.0
        )


@settings(max_examples=200)
@given(cases())
def test_the_snapshot_of_a_saved_copy_has_every_leg_and_the_figures_of_those_that_count(
    c: Case,
) -> None:
    """Save keeps the legs that do not count (decided 2026-12-09): the snapshot's list of legs
    stays one entry per leg of the body in its order, and everything else in it, the list of
    expirations too, is of the ticket without them."""
    full, plain = both(c.full, c.market), both(c.plain, c.plain_market)
    mine, other = snapshot(full, c.market), snapshot(plain, c.plain_market)
    assert differs(mine, other, "snapshot", but=("legs",)) is None
    assert len(mine["legs"]) == len(c.full.body.legs)
    counting = [doc for doc, leg in zip(mine["legs"], c.full.body.legs, strict=True) if leg.counts]
    assert differs(counting, other["legs"], "snapshot['legs']") is None
    keys = {leg.expiration for leg in c.plain.body.legs if leg.expiration}
    assert {x["key"] for x in mine["expirations"]} == keys & set(c.market.expiries)


@settings(max_examples=200)
@given(cases(), st.sampled_from((0.0, 3.0, -25.0)), st.booleans())
def test_the_grid_is_that_of_the_ticket_without_them(c: Case, shift: float, strikes: bool) -> None:
    """A leg that does not count is not in the grid, also where it has no price or no IV: it
    cannot leave the grid without values. Its strike is no price of the grid, and it is not
    among the legs that a shift holds at the floor (WP-1.7R, part 2: the IVs are 20 %, so 25
    points down reach it)."""
    request = GridRequest(430.0, 570.0, 9, 3, shift, {LATER: -2.0}, strikes)
    mine = answer(lambda: grid(c.full, c.market, request))
    other = answer(lambda: grid(c.plain, c.plain_market, request))
    assert differs(mine, other, "grid") is None


ranges = st.tuples(st.floats(430.0, 505.0), st.floats(0.5, 140.0)).map(
    lambda r: (round(r[0], 2), round(r[0] + r[1], 2))
)
"""A range of prices around the strikes of the drawn tickets, some of them or none inside."""


@settings(max_examples=300)
@given(cases(), ranges, st.integers(2, 40), st.sampled_from((0.0, 3.0, -25.0)))
def test_the_strikes_of_a_grid_are_added_and_nothing_else_moves(
    c: Case, span: tuple[float, float], count: int, shift: float
) -> None:
    """WP-1.7R, part 2. Asked with ``strikes``, a grid has the strikes of its legs within the
    range among its prices, each price once and rising, on top of the count that was asked;
    the values at the evenly spaced prices, the dates and every other word of the answer are
    those of the grid without them. A question that is refused is refused alike."""
    low, high = span
    even = answer(lambda: grid(c.full, c.market, GridRequest(low, high, count, 3, shift)))
    request = GridRequest(low, high, count, 3, shift, strikes=True)
    exact = answer(lambda: grid(c.full, c.market, request))
    if not isinstance(even, Grid):
        assert exact == even
        return
    assert isinstance(exact, Grid)
    prices = exact.prices
    assert (prices[0], prices[-1]) == (low, high) and all(a < b for a, b in pairwise(prices))
    # The legs of the grid: those that count, of an expiration that has not settled.
    legs = [leg for leg in c.full.body.legs if leg.counts and leg.expiration in LIVE]
    wanted = {leg.strike for leg in legs if leg.strike is not None and low <= leg.strike <= high}
    assert wanted <= set(prices) and len(prices) <= count + len(wanted)
    assert set(prices) <= wanted | set(even.prices)
    for row, before in zip(exact.values, even.values, strict=True):
        assert len(row) == len(prices)
        at = dict(zip(prices, row, strict=True))
        assert all(at[p] == v for p, v in zip(even.prices, before, strict=True) if p in at)
    assert differs(replace(exact, prices=even.prices, values=even.values), even, "grid") is None


@settings(max_examples=300)
@given(cases(), ranges, st.integers(2, 40), st.floats(0.0, 1.0))
def test_the_line_through_a_grid_with_its_strikes_is_the_payoff(
    c: Case, span: tuple[float, float], count: int, place: float
) -> None:
    """The review of 2026-12-14 (WP-1.7R, part 2): the page draws the line at expiry straight
    between the prices of a grid, and with strikes that no step of its ladder reaches the line
    cut the kinks: $751 off for a vertical of 5 contracts. With the strikes among the prices a
    payoff of one expiration is a straight line between any two of them, whatever the range:
    read at any price, it is the value that the grid gives at that price itself. To the cent,
    since both are rounded to it."""
    found = both(c.full, c.market).payoff
    assume(found is not None and found.exact)
    low, high = span
    asked = answer(lambda: grid(c.full, c.market, GridRequest(low, high, count, 3, strikes=True)))
    assume(isinstance(asked, Grid))
    price = low + place * (high - low)
    read = float(np.interp(price, asked.prices, asked.values[-1]))
    there = grid(c.full, c.market, GridRequest(price, price + 1.0, 2, 3)).values[-1][0]
    assert abs(read - there) <= 0.0101, (price, read, there)


@settings(max_examples=200)
@given(
    cases(),
    st.sampled_from((None, KEY, LATER, GONE, NOWHERE)),
    st.sampled_from(("market_implied", "tastytrade_replica")),
)
def test_below_a_price_is_that_of_the_ticket_without_them(
    c: Case, key: str | None, model: str
) -> None:
    """The probability below a price, of either model, at the first expiration and at a named
    one: an expiration that only such legs are in is no expiration of the ticket."""
    request = BelowRequest(430.0, 570.0, prices=5, dates=3, expiration=key, model=model)

    def ask(ticket: Ticket, where: Context) -> Any:
        return answer(lambda: below(ticket, where, request, lambda when: facts(when), RULES))

    mine, other = ask(c.full, c.market), ask(c.plain, c.plain_market)
    assert differs(mine, other, "below") is None
    counted = {leg.expiration for leg in c.plain.body.legs if leg.expiration}
    if key is not None and key not in counted:
        assert mine == ("TicketInvalid", f"{key} is no expiration of this ticket") or mine == (
            "TicketInvalid",
            "the ticket has no option leg: there is no expiration to ask at",
        )


@settings(max_examples=200)
@given(cases())
def test_the_note_on_quotes_that_no_longer_trade_reads_the_legs_that_count(c: Case) -> None:
    """Carried from the backend session of 2026-12-08: ``stopped_of`` read the expirations of
    every leg of the record, so a leg kept at zero would still have named its expiration."""
    assert stopped_of(c.full, c.market) == stopped_of(c.plain, c.plain_market)
