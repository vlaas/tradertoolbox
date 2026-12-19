"""Every column of the chain and ticket messages and of the Arrow table, by value.

The review of 2026-11-28 (WP-1.3R, part 2, item 5): the put side and most columns of these
messages were asserted with no value that could fail. Here a chain part and a ticket with a
value of its own in every field go through the builders that the topics and the route use
(``s3t.api.chain_rows``, ``s3t.api.ticket_rows``), and every field of the result is compared
with the value that was put in.

What the builders must make is stated once, in the generator's fixtures ``chain_full`` and
``ticket_full`` (``backend/tools/generate.py``). The frontend test decodes the same fixtures, so
a value goes from the service's record through the builder and the wire into the app's message
with one statement of it. A field that is added to a message fails here and in the generator
until it has a value: both walk the message's descriptor and refuse a field that is missing, or
left at a default, where a default says nothing.
"""

import math
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pyarrow as pa
from google.protobuf import json_format

from generate import CHAIN_FULL_VALUES, FULL_BUT, TICKET_FULL_VALUES, unvalued
from s3t.analysis.chain import ExpirationInfo, ExpirationSnapshot, Head, Part, Row, Side, ViewNote
from s3t.analysis.probability import Assignment, Probability
from s3t.analysis.ticket import (
    Body,
    Evaluation,
    Leg,
    LegMark,
    Margin,
    PayoffFigures,
    Ticket,
    Totals,
)
from s3t.analysis.tickets import GridBounds
from s3t.api.chain_rows import arrow_stream, chain_message
from s3t.api.ticket_rows import ticket_message
from s3t.pricing.forward import Dividend
from s3t.wire.v1 import chain_pb2, ticket_pb2

AT = datetime(2026, 11, 20, 15, 0, tzinfo=UTC)
US = 1795186800000000.0
assert AT.timestamp() * 1e6 == US


def as_dict(message: Any) -> dict[str, Any]:
    """The message with the names of the .proto file, a field at its default included."""
    return json_format.MessageToDict(
        message, preserving_proto_field_name=True, always_print_fields_with_no_presence=True
    )


# ---------------------------------------------------------------------- the chain

HEAD = Head(
    underlying="SPY",
    kind="etf",
    spot=600.25,
    spot_source="quote",
    at=AT,
    stale_after_s=120.0,
    earnings=date(2026, 12, 3),
    earnings_time="after_close",
    earnings_estimated=True,
    margin_views=1.0,
    spot_received_at=AT - timedelta(milliseconds=500),
    most_windows=8,
    most_strikes=120,
    most_listed=40,
    broker_iv_rank=104.6,
    broker_iv_rank_at=AT - timedelta(minutes=2),
)
EXPIRATION = ExpirationInfo(
    key="SPY:2026-12-18",
    root="SPY",
    expiration_date=date(2026, 12, 18),
    settlement="pm",
    settles_at=AT + timedelta(days=28, hours=6),
    kind="regular",
    multiplier=100.0,
    standard=True,
    strikes=2,
    forward=601.5,
    forward_source="parity",
    atm_iv=0.145,
    expected_move=17.25,
    expected_move_method="straddle 0.85",
    broker_iv=0.151,
    ex_dividends=(
        Dividend(date(2026, 12, 4), 1.75, False),
        Dividend(date(2026, 12, 11), 1.8, True),
    ),
    earnings_before=True,
    note="the calendar gives no settlement instant",
    smile_model="svi",
    smile_rmse=0.0123,
    smile_loose=True,
    smile_at_limit=True,
    smile_note="the smile misses its quotes by 1.2 volatility points",
    stops_trading_at=AT + timedelta(days=28, hours=6),
    open_interest_day=date(2026, 11, 20),
    open_interest_sweeping=True,
    open_interest_unsent=True,
    smile_at=AT - timedelta(seconds=10),
    smile_not_live=3,
)
# The message that the builders must make of these records is the fixture `chain_full` of the
# generator, which the frontend test decodes: one statement of the values for both languages.
CHAIN: dict[str, Any] = CHAIN_FULL_VALUES["chain"]
_WORDS = {"GREEKS_SOURCE_OWN": "own", "GREEKS_SOURCE_BROKER": "broker"}
# The columns of each side as the service has them: the source as its word.
SIDES: dict[str, dict[str, list[Any]]] = {
    name: {**CHAIN["rows"][name], "source": [_WORDS[s] for s in CHAIN["rows"][name]["source"]]}
    for name in ("call", "put")
}
STRIKES: list[float] = CHAIN["rows"]["strike"]
ROW_IV: list[float] = CHAIN["rows"]["iv"]
ROW_IV_SOURCE: list[str] = [_WORDS[s] for s in CHAIN["rows"]["iv_source"]]


def side(name: str, row: int) -> Side:
    c = SIDES[name]
    return Side(
        symbol=c["symbol"][row],
        bid=c["bid"][row],
        ask=c["ask"][row],
        bid_size=c["bid_size"][row],
        ask_size=c["ask_size"][row],
        quote_at=datetime.fromtimestamp(c["quote_us"][row] / 1e6, UTC),
        stale=c["stale"][row],
        iv=c["iv"][row],
        delta=c["delta"][row],
        gamma=c["gamma"][row],
        theta=c["theta"][row],
        vega=c["vega"][row],
        source=c["source"][row],
        volume=c["volume"][row],
        open_interest=c["open_interest"][row],
        received_at=datetime.fromtimestamp(c["received_us"][row] / 1e6, UTC),
    )


ROWS = tuple(
    Row(7, STRIKES[i], ROW_IV[i], side("call", i), side("put", i), ROW_IV_SOURCE[i])  # type: ignore[arg-type]
    for i in (0, 1)
)
NOTES = (ViewNote("SPY:2026-12-18", "window", "the window is cut to 400 strikes"),)


def test_every_field_of_a_chain_message_carries_its_value() -> None:
    part = Part(True, HEAD, ((7, EXPIRATION),), ROWS, NOTES)
    message = chain_message(part)
    assert as_dict(message) == CHAIN
    # Nothing of the message is left out of the comparison, and nothing in it is a default.
    assert set(unvalued(message.DESCRIPTOR, CHAIN)) == FULL_BUT["chain_full"]
    # The put side is its own: no column of it is the call's.
    for name in SIDES["call"]:
        assert CHAIN["rows"]["call"][name] != CHAIN["rows"]["put"][name], name


def test_what_a_chain_does_not_have_is_unset_or_nan_and_never_a_number() -> None:
    nan = math.nan
    bare = ExpirationInfo(
        key="SPXW:2026-12-18", root="SPXW", expiration_date=date(2026, 12, 18), settlement="am",
        settles_at=None, kind="weekly", multiplier=100.0, standard=False, strikes=1, forward=nan,
        forward_source="none", atm_iv=nan, expected_move=nan, expected_move_method="",
        broker_iv=nan, ex_dividends=(), earnings_before=False, note=None,
    )  # fmt: skip
    head = Head("SPX", None, nan, "none", AT, 120.0, None, None, None)
    quiet = side("put", 0)._replace(bid=nan, quote_at=None, source="none", received_at=None)
    row = Row(0, 6000.0, nan, None, quiet)
    message = chain_message(Part(True, head, ((0, bare),), (row,), None))
    for name in ("spot", "earnings_estimated", "spot_received_us", "broker_iv_rank"):
        assert not message.head.HasField(name), name
    for name in ("broker_iv_rank_at_us",):
        assert not message.head.HasField(name), name
    (e,) = message.expiration
    for name in ("settles_at_us", "forward", "atm_iv", "expected_move", "broker_iv", "smile_rmse"):
        assert not e.HasField(name), name
    assert not e.HasField("stops_trading_at_us")  # not read, or the broker states none
    assert not e.HasField("smile_at_us") and e.smile_not_live == 0  # no slice of a fit
    assert not e.open_interest_unsent
    assert (e.open_interest_day, e.open_interest_sweeping) == ("", False)  # not collected
    assert (e.note, e.smile_model, e.smile_note, e.smile_loose) == ("", "", "", False)
    assert not message.HasField("notes") and math.isnan(message.rows.iv[0])
    call, put = message.rows.call, message.rows.put
    assert call.symbol[0] == "" and call.source[0] == chain_pb2.GREEKS_SOURCE_NONE
    for name in ("bid", "ask", "bid_size", "ask_size", "quote_us", "iv", "delta", "gamma"):
        assert math.isnan(getattr(call, name)[0]), name
    assert math.isnan(call.received_us[0]) and math.isnan(put.received_us[0])
    assert message.rows.iv_source[0] == chain_pb2.GREEKS_SOURCE_NONE
    for name in ("theta", "vega", "volume", "open_interest"):
        assert math.isnan(getattr(call, name)[0]), name
    assert math.isnan(put.bid[0]) and math.isnan(put.quote_us[0]) and put.ask[0] == 5.3
    assert put.source[0] == chain_pb2.GREEKS_SOURCE_NONE and put.open_interest[0] == 6100.0


# ---------------------------------------------------------------------- the Arrow table


def test_every_column_and_every_entry_of_the_arrow_table() -> None:
    """The table of a whole expiration: the columns of both sides by value, and the head and
    the expiration as the schema's metadata. The metadata has every field of the message's head
    and expiration but the index, which belongs to a view."""
    table = pa.ipc.open_stream(arrow_stream(ExpirationSnapshot(HEAD, EXPIRATION, ROWS))).read_all()
    expected: dict[str, list[Any]] = {"strike": STRIKES, "iv": ROW_IV, "iv_source": ROW_IV_SOURCE}
    for name, columns in SIDES.items():
        expected |= {f"{name}_{column}": values for column, values in columns.items()}
    assert set(table.column_names) == set(expected)
    for name, values in expected.items():
        assert table.column(name).to_pylist() == values, name
        assert table.column(name).null_count == 0, name
    # Each side has every column of the message's side.
    fields = {f.name for f in chain_pb2.ChainSide.DESCRIPTOR.fields}
    assert {n.removeprefix("call_") for n in table.column_names if n.startswith("call_")} == fields
    assert {n.removeprefix("put_") for n in table.column_names if n.startswith("put_")} == fields

    meta = {k.decode(): v.decode() for k, v in (table.schema.metadata or {}).items()}
    assert meta == {
        "underlying": "SPY",
        "kind": "etf",
        "spot": "600.25",
        "spot_source": "quote",
        "data_time_us": repr(US),
        "stale_after_s": "120.0",
        "earnings": "2026-12-03",
        "earnings_time": "after_close",
        "earnings_estimated": "true",
        "margin_views": "1.0",
        "spot_received_us": repr(US - 0.5e6),
        "most_windows": "8",
        "most_strikes": "120",
        "most_listed": "40",
        "key": "SPY:2026-12-18",
        "root": "SPY",
        "date": "2026-12-18",
        "settlement": "pm",
        "settles_at_us": repr(US + (28 * 24 + 6) * 3600e6),
        "expiration_kind": "regular",
        "multiplier": "100.0",
        "standard": "true",
        "strikes": "2",
        "forward": "601.5",
        "forward_source": "parity",
        "atm_iv": "0.145",
        "expected_move": "17.25",
        "expected_move_method": "straddle 0.85",
        "broker_iv": "0.151",
        "ex_dividend": "2026-12-04,2026-12-11",
        "ex_dividend_projected": "false,true",
        "earnings_before": "true",
        "note": "the calendar gives no settlement instant",
        "smile_model": "svi",
        "smile_rmse": "0.0123",
        "smile_loose": "true",
        "smile_at_limit": "true",
        "smile_note": "the smile misses its quotes by 1.2 volatility points",
        "stops_trading_at_us": repr(US + (28 * 24 + 6) * 3600e6),
        "open_interest_day": "2026-11-20",
        "open_interest_sweeping": "true",
        "open_interest_unsent": "true",
        "smile_at_us": repr(US - 10e6),
        "smile_not_live": "3",
    }
    of_head = {f.name for f in chain_pb2.ChainHead.DESCRIPTOR.fields}
    # The broker's rank is in the topic's head alone (decided 2026-12-19, WP-1.8, part 2): the
    # page reads the head from the topic, and a browser test counts the entries of this answer.
    of_head -= {"broker_iv_rank", "broker_iv_rank_at_us"}
    of_expiration = {f.name for f in chain_pb2.ChainExpiration.DESCRIPTOR.fields} - {"index"}
    of_expiration = (of_expiration - {"kind"}) | {"expiration_kind"}  # `kind` is the head's
    assert set(meta) == of_head | of_expiration


# ---------------------------------------------------------------------- the ticket


def mark(leg: Leg, **values: Any) -> LegMark:
    return LegMark(leg=leg, **values)


LEGS = (
    mark(
        Leg(100, held=True, cost=588.4),
        symbol="SPY", multiplier=1.0, expiration_date=None, settles_at=None, bid=600.2,
        ask=600.3, mid=600.25, iv=math.nan, iv_source="none", delta=1.0, gamma=0.0, theta=0.0,
        vega=0.0, greeks_source="own", stale=False, entry=588.4, extrinsic=0.0, note=None,
    ),
    mark(
        Leg(-2, "SPY:2026-12-18", 610.0, "call"),
        symbol="SPY 261218C610", multiplier=100.0, expiration_date=date(2026, 12, 18),
        settles_at=AT + timedelta(days=28), bid=4.1, ask=4.3, mid=4.2, iv=0.141, iv_source="own",
        delta=0.31, gamma=0.015, theta=-0.19, vega=0.55, greeks_source="broker", stale=True,
        entry=4.2, extrinsic=4.15, note="the broker's Greeks",
    ),
    mark(
        Leg(3, "SPY:2026-12-18", 560.0, "put", held=True, cost=0.9, out=True),
        symbol="SPY 261218P560", multiplier=100.0, expiration_date=date(2026, 12, 18),
        settles_at=AT + timedelta(days=28), bid=0.0, ask=0.35, mid=0.21, iv=0.212,
        iv_source="surface_loose", delta=-0.04, gamma=0.002, theta=-0.03, vega=0.12,
        greeks_source="surface", stale=False, entry=0.9, extrinsic=0.21,
        note="no bid: the model's value at the smile's IV", estimated=True,
        received_at=AT - timedelta(seconds=10),
    ),
)  # fmt: skip
TICKET = Ticket(
    "a1b2c3d4e5f6",
    "SPY",
    4,
    Body(tuple(m.leg for m in LEGS), name="Mine", limit=-3.95, basis="now"),
    AT - timedelta(hours=2),
    AT - timedelta(hours=1),
)
EVALUATION = Evaluation(
    ticket=TICKET,
    strategy="Custom, 3 legs",
    generated_name="Custom, 3 legs SPY 18 Dec",
    at=AT,
    spot=600.25,
    spot_source="quote",
    legs=LEGS[:2],  # the third is left out: the message has the rows, every leg of the record
    rows=LEGS,
    totals=Totals(
        units=2,
        per=200.0,
        mid=4.2,
        natural=4.1,
        limit=-3.95,
        limit_entered=True,
        pnl=-112.5,
        extrinsic=767.0,
        delta=26.0,
        gamma=-2.4,
        theta=29.0,
        vega=-74.0,
    ),  # fmt: skip
    payoff=PayoffFigures(
        horizon="SPY:2026-12-18",
        horizon_at=AT + timedelta(days=28),
        exact=True,
        max_profit=3010.5,
        max_loss=-58750.5,
        profit_unlimited=False,
        loss_unlimited=False,
        breakevens=(587.5, 640.25),
        at_zero=-58750.5,
    ),  # fmt: skip
    margin=Margin(
        12000.5, 4400.25, "Reg-T estimate, tastytrade rules", "no price for the new legs"
    ),
    european_formula=True,
    notes=("payoff: 1 settled legs are left out", "estimated: 1 leg has no usable mid"),
    estimated=True,
    probabilities=(
        Probability(
            model="tastytrade_replica",
            version="0.1",
            kind="cvar",
            value=-2150.5,
            reason="not computed yet",
            at=AT - timedelta(seconds=5),
            iv_at=AT - timedelta(minutes=15),
            estimated=True,
            unreliable=True,
            notes=("a leg of the ticket is valued by the pricing model",),
            assumptions=("a replica of Tastytrade's platform, version 0.1",),
            paths=100_000,
            seed=7,
            level=462.5,
            level_of="breakeven",
            horizon=datetime.fromtimestamp(1797541200, UTC),
            fit_at=AT - timedelta(seconds=10),
            not_live=3,
        ),
    ),
    assignments=(
        Assignment(
            symbol="SPY   261218C00470000",
            expiration="SPY:2026-12-18",
            strike=470.0,
            right="call",
            contracts=2,
            state="watch",
            reason="the contract has no price",
            dollars=364.0,
            extrinsic=410.0,
            ex_date=date(2026, 12, 11),
            estimated=True,
            notes=("the dividend is projected from the last payment",),
        ),
    ),
    dividends=((date(2026, 12, 11), 1.82, True),),
    spot_received_at=AT - timedelta(milliseconds=500),
)
TICKET_MESSAGE: dict[str, Any] = TICKET_FULL_VALUES["ticket"]
"""The fixture `ticket_full` of the generator: what the builder must make of the evaluation."""
BOUNDS = GridBounds(prices=400, dates=100, values=120_000)
"""The bounds of the service that shows the ticket: they travel in its message (WP-1.7R, part 2)."""


def test_every_field_of_a_ticket_message_carries_its_value() -> None:
    message = ticket_message(EVALUATION, BOUNDS)
    assert as_dict(message) == TICKET_MESSAGE
    # Each field of a leg has its value in one leg at least: a stock leg has no strike, an
    # option leg no zero Greek. What is unlimited is a flag and no number (PRC-08): the two
    # flags are false here, where the figures are numbers, and true in the test below.
    assert set(unvalued(message.DESCRIPTOR, TICKET_MESSAGE)) == FULL_BUT["ticket_full"]
    assert {leg["iv_source"] for leg in TICKET_MESSAGE["leg"]} == {
        "IV_SOURCE_NONE",
        "IV_SOURCE_OWN",
        "IV_SOURCE_SURFACE_LOOSE",
    }


def test_a_number_that_is_not_shown_has_its_reason_and_no_value() -> None:
    """PRB-13: what is not shown is not on the wire as a number."""
    waiting = replace(
        EVALUATION.probabilities[0],
        kind="p50",
        value=None,
        reason="the platform shows no P50 and no CVaR for an index option",
        iv_at=None,
        paths=None,
        seed=None,
    )
    sent = ticket_message(replace(EVALUATION, probabilities=(waiting,)), BOUNDS).probability[0]
    assert sent.kind == ticket_pb2.PROBABILITY_KIND_P50 and not sent.HasField("value")
    assert sent.reason == "the platform shows no P50 and no CVaR for an index option"
    assert not sent.HasField("iv_time_us") and not sent.HasField("paths")
    assert not sent.HasField("seed")
    # A value that is no number is unset too.
    odd = replace(EVALUATION.probabilities[0], value=math.nan)
    assert (
        not ticket_message(replace(EVALUATION, probabilities=(odd,)), BOUNDS)
        .probability[0]
        .HasField("value")
    )
    assert ticket_message(replace(EVALUATION, probabilities=()), BOUNDS).probability == []
    # A number that is about no price and no date has neither on the wire.
    plain = replace(EVALUATION.probabilities[0], level=None, level_of=None, horizon=None)
    sent = ticket_message(replace(EVALUATION, probabilities=(plain,)), BOUNDS).probability[0]
    assert not sent.HasField("level") and not sent.HasField("horizon_us")
    assert sent.level_of == ticket_pb2.PROBABILITY_LEVEL_UNSPECIFIED


def test_every_kind_of_number_has_its_place_on_the_wire() -> None:
    """A kind without one would stop the whole ticket's message."""
    from typing import get_args

    from s3t.analysis.probability import Kind
    from s3t.api.ticket_rows import _KIND

    assert set(_KIND) == set(get_args(Kind.__value__))
    assert len(set(_KIND.values())) == len(_KIND)


def test_a_flag_that_cannot_be_said_has_its_reason_and_no_state() -> None:
    """PRB-06: three states with the dollars at stake, and never a percentage."""
    unknown = replace(
        EVALUATION.assignments[0], state=None, dollars=None, extrinsic=None, ex_date=None
    )
    sent = ticket_message(replace(EVALUATION, assignments=(unknown,)), BOUNDS).assignment[0]
    assert sent.state == ticket_pb2.ASSIGNMENT_STATE_UNSPECIFIED and sent.reason
    assert not sent.HasField("dollars") and not sent.HasField("extrinsic") and sent.ex_date == ""
    fields = {f.name for f in ticket_pb2.Assignment.DESCRIPTOR.fields}
    assert not any("percent" in name or "prob" in name for name in fields)


def test_what_a_ticket_does_not_have_is_unset_and_a_flag_says_unlimited() -> None:
    nan = math.nan
    bare = mark(
        Leg(1, "SPY:2026-12-18", 610.0, "call"),
        symbol=None, multiplier=100.0, expiration_date=date(2026, 12, 18), settles_at=None,
        bid=nan, ask=nan, mid=nan, iv=nan, iv_source="none", delta=nan, gamma=nan, theta=nan,
        vega=nan, greeks_source="none", stale=False, entry=nan, extrinsic=nan, note="no data",
    )  # fmt: skip
    ticket = Ticket("a1b2c3d4e5f6", "SPY", 1, Body((bare.leg,)), AT, AT)
    nothing = Totals(1, 100.0, nan, nan, nan, False, nan, nan, nan, nan, nan, nan)
    figures = PayoffFigures("SPY:2026-12-18", None, False, math.inf, -math.inf, True, True, (), 0.0)
    found = Evaluation(
        ticket, "Long call", "Long call SPY 18 Dec", AT, nan, "none", (bare,), (bare,), nothing,
        figures,
        Margin(nan, nan, "Reg-T estimate", None), False, (),
    )  # fmt: skip
    message = ticket_message(found, BOUNDS)
    for name in ("name", "limit", "spot"):
        assert not message.HasField(name), name
    (leg,) = message.leg
    for name in ("cost", "settles_at_us", "bid", "ask", "mid", "iv", "delta", "gamma", "theta"):
        assert not leg.HasField(name), name
    for name in ("vega", "entry", "extrinsic"):
        assert not leg.HasField(name), name
    assert (leg.symbol, leg.iv_source) == ("", ticket_pb2.IV_SOURCE_NONE)
    assert leg.greeks_source == chain_pb2.GREEKS_SOURCE_NONE and not leg.estimated
    for name in ("mid", "natural", "limit", "pnl", "extrinsic", "delta", "gamma", "theta", "vega"):
        assert not message.totals.HasField(name), name
    payoff = message.payoff
    assert payoff.profit_unlimited and payoff.loss_unlimited
    for name in ("max_profit", "max_loss", "horizon_us"):
        assert not payoff.HasField(name), name
    assert not message.margin.HasField("requirement") and not message.margin.HasField("effect")
    assert message.basis == ticket_pb2.TICKET_BASIS_COST and not message.estimated
    message = ticket_message(
        Evaluation(
            ticket,
            "Long call",
            "x",
            AT,
            nan,
            "none",
            (bare,),
            (bare,),
            nothing,
            None,
            Margin(nan, nan, "Reg-T estimate", None),
            False,
            (),
        ),  # fmt: skip
        BOUNDS,
    )
    assert not message.HasField("payoff")
