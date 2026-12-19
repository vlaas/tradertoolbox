"""The market metrics as a record (GEN-09; WP-1.1: the dividend fields, REF-02; WP-1.2: the
earnings and the IV per expiration, REF-03). The cases are the shapes of the live documents (note
B, addenda "WP-1.1" and "WP-1.2"), with invented values."""

from datetime import UTC, date, datetime, timedelta

import pytest

from s3t.broker.fake.market import SyntheticMarket
from s3t.broker.interface import (
    BrokerProtocolError,
    DividendFacts,
    EarningsFacts,
    ExpirationIV,
    MarketMetrics,
)
from s3t.broker.tastytrade.metrics import parse_dividend, parse_metrics

PAYER = {
    "symbol": "SPY",
    "annual-dividend-per-share": "0.0",
    "dividend-ex-date": "2026-09-18",
    "dividend-next-date": "2022-12-16",
    "dividend-pay-date": "2026-10-30",
    "dividend-rate-per-share": "1.83",
    "dividend-updated-at": "2026-11-27T12:03:27.357Z",
    "dividend-yield": "0.0109",
}


def test_a_payer_states_its_last_dividend() -> None:
    assert parse_metrics(PAYER) == MarketMetrics(
        "SPY", DividendFacts(date(2026, 9, 18), 1.83, date(2026, 10, 30))
    )


@pytest.mark.parametrize(
    "doc",
    [
        {"dividend-ex-date": "1970-01-01", "dividend-rate-per-share": "0.0"},  # TSLA, GLD
        {"dividend-rate-per-share": "0.0"},  # XSP: no dates at all
        {
            "dividend-ex-date": "2020-05-30",  # SPX: old dates, no amount
            "dividend-next-date": "2025-05-30",
            "dividend-pay-date": "2020-06-30",
            "dividend-rate-per-share": "0.0",
        },
        {"dividend-ex-date": "2026-09-18"},  # a date without an amount
        {"dividend-ex-date": None, "dividend-rate-per-share": "1.0"},
        {"dividend-ex-date": "1970-01-01", "dividend-rate-per-share": "1.0"},
        {"dividend-ex-date": "2026-09-18", "dividend-rate-per-share": "NaN"},
        {},
    ],
)
def test_no_dividend(doc: dict[str, object]) -> None:
    assert parse_dividend(doc) is None
    assert parse_metrics({"symbol": "X", **doc}) == MarketMetrics("X", None)


def test_the_next_date_is_not_read() -> None:
    """It held dates of 2022 for every payer in 2026."""
    doc = {**PAYER, "dividend-next-date": "not a date"}
    assert parse_metrics(doc).dividend == parse_metrics(PAYER).dividend


def test_a_pay_date_may_be_absent() -> None:
    doc = {k: v for k, v in PAYER.items() if k != "dividend-pay-date"}
    assert parse_dividend(doc) == DividendFacts(date(2026, 9, 18), 1.83, None)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"dividend-ex-date": "18.09.2026"}, "dividend-ex-date is not a date"),
        ({"dividend-rate-per-share": "a lot"}, "dividend-rate-per-share is not a number"),
        ({"dividend-rate-per-share": []}, "dividend-rate-per-share is not a number"),
        ({"symbol": None}, "without a symbol"),
        ({"symbol": ""}, "without a symbol"),
    ],
)
def test_a_document_that_cannot_be_read(change: dict[str, object], message: str) -> None:
    with pytest.raises(BrokerProtocolError, match=message):
        parse_metrics({**PAYER, **change})


def test_the_fakes_documents_parse(market: SyntheticMarket) -> None:
    parsed = {s: parse_metrics(market.market_metrics(s) or {}) for s in ("SPY", "SPX", "AAPL")}
    assert parsed["SPY"].dividend == DividendFacts(date(2026, 9, 21), 1.75, date(2026, 10, 5))
    assert parsed["AAPL"].dividend == DividendFacts(date(2026, 9, 1), 0.26, date(2026, 9, 15))
    assert parsed["SPX"].dividend is None


# ---------------------------------------------------------------------- WP-1.2: earnings, IVs
# The shapes of the 133 captured documents (note B, addendum "WP-1.2"), with invented values.

EARNINGS = {
    "visible": True,
    "expected-report-date": "2027-01-28",
    "estimated": False,
    "late-flag": 0,
    "quarter-end-date": "2026-12-31",
    "actual-eps": "2.4",
    "consensus-estimate": "2.35",
    "time-of-day": "AMC",
    "updated-at": "2026-11-12T13:01:02.003Z",
}


def test_the_earnings_of_a_stock() -> None:
    parsed = parse_metrics({**PAYER, "earnings": EARNINGS})
    assert parsed.earnings == EarningsFacts(date(2027, 1, 28), "after_close", False)


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        ({"time-of-day": "BMO"}, EarningsFacts(date(2027, 1, 28), "before_open", False)),
        ({"time-of-day": None}, EarningsFacts(date(2027, 1, 28), None, False)),
        ({"time-of-day": "DURING"}, EarningsFacts(date(2027, 1, 28), None, False)),
        ({"estimated": "yes"}, EarningsFacts(date(2027, 1, 28), "after_close", None)),
        ({"expected-report-date": None}, None),  # ETFs and indexes: visible false, no date
    ],
)
def test_what_an_earnings_object_can_hold(
    change: dict[str, object], expected: EarningsFacts | None
) -> None:
    earnings = {k: v for k, v in {**EARNINGS, **change}.items() if v is not None}
    assert parse_metrics({**PAYER, "earnings": earnings}).earnings == expected


def test_a_past_report_date_is_kept_as_stated() -> None:
    """13 of the 133 documents held the report before; the reader decides what is ahead."""
    earnings = {**EARNINGS, "expected-report-date": "2026-10-30"}
    found = parse_metrics({**PAYER, "earnings": earnings}).earnings
    assert found is not None and found.report_date == date(2026, 10, 30)


def test_no_earnings() -> None:
    assert parse_metrics({**PAYER, "earnings": None}).earnings is None
    assert parse_metrics(PAYER).earnings is None
    with pytest.raises(BrokerProtocolError, match="earnings is not an object"):
        parse_metrics({**PAYER, "earnings": "2027-01-28"})
    with pytest.raises(BrokerProtocolError, match="expected-report-date is not a date"):
        parse_metrics({**PAYER, "earnings": {**EARNINGS, "expected-report-date": "soon"}})


def _iv(day: str, settlement: str, iv: object = "0.1734") -> dict[str, object]:
    entry: dict[str, object] = {
        "expiration-date": day,
        "settlement-type": settlement,
        "option-chain-type": "Standard",
    }
    if iv is not None:
        entry["implied-volatility"] = iv
    return entry


def test_the_iv_per_expiration() -> None:
    """Sorted by date, AM before PM: SPX and SPXW share a date and differ by settlement."""
    doc = {
        **PAYER,
        "option-expiration-implied-volatilities": [
            _iv("2026-12-18", "PM", "0.151"),
            _iv("2026-12-18", "AM", "0.149"),
            _iv("2026-11-30", "PM", "0.12"),
            _iv("2026-12-04", "PM", None),  # one of 4,288 lacked the value
            _iv("2026-12-11", "PM", "0"),
        ],
    }
    assert parse_metrics(doc).expiration_ivs == (
        ExpirationIV(date(2026, 11, 30), "pm", 0.12),
        ExpirationIV(date(2026, 12, 4), "pm", None),
        ExpirationIV(date(2026, 12, 11), "pm", None),
        ExpirationIV(date(2026, 12, 18), "am", 0.149),
        ExpirationIV(date(2026, 12, 18), "pm", 0.151),
    )


@pytest.mark.parametrize(
    ("ivs", "message"),
    [
        ({"a": 1}, "not a list"),
        (["0.15"], "not an object"),
        ([_iv("2026-12-18", "XX")], "without expiration-date or settlement-type"),
        ([{"settlement-type": "PM", "implied-volatility": "0.1"}], "without expiration-date"),
        ([_iv("2026-12-18", "PM", "high")], "implied-volatility is not a number"),
    ],
)
def test_an_iv_list_that_cannot_be_read(ivs: object, message: str) -> None:
    with pytest.raises(BrokerProtocolError, match=message):
        parse_metrics({**PAYER, "option-expiration-implied-volatilities": ivs})


def test_the_fakes_earnings_and_ivs(market: SyntheticMarket) -> None:
    aapl = parse_metrics(market.market_metrics("AAPL") or {})
    assert aapl.earnings == EarningsFacts(market.today + timedelta(days=9), "after_close", True)
    spx = parse_metrics(market.market_metrics("SPX") or {})
    assert spx.earnings is None
    settlements = {x.settlement for x in spx.expiration_ivs}
    assert settlements == {"am", "pm"}
    assert all(x.iv is not None and 0 < x.iv < 3 for x in spx.expiration_ivs)
    dates = [(x.expiration_date, x.settlement) for x in spx.expiration_ivs]
    assert dates == sorted(dates)


# ------------------------------------------------- WP-1.4: the IV index and the figures' time
# The shapes of the 173 documents that ``tt`` holds (counted 2026-11-29): the index is a
# fraction as text in every one, the stamp an instant with ``Z`` and milliseconds.

IV_FIGURES = {
    "implied-volatility-index": "0.2381",
    "implied-volatility-updated-at": "2026-11-27T17:25:41.123Z",
}


def test_the_iv_index_and_the_time_of_the_iv_figures() -> None:
    parsed = parse_metrics({**PAYER, **IV_FIGURES})
    assert parsed.iv_index == 0.2381
    assert parsed.iv_updated_at == datetime(2026, 11, 27, 17, 25, 41, 123000, tzinfo=UTC)
    assert parsed.dividend == parse_metrics(PAYER).dividend


@pytest.mark.parametrize(
    ("change", "index", "stamped"),
    [
        ({"implied-volatility-index": None}, None, True),
        ({"implied-volatility-index": "0.0"}, None, True),  # no value, as for an expiration
        ({"implied-volatility-index": "-0.1"}, None, True),
        ({"implied-volatility-updated-at": None}, 0.2381, False),
        ({"implied-volatility-updated-at": "yesterday"}, 0.2381, False),
        ({"implied-volatility-updated-at": "2026-11-27T17:25:41"}, 0.2381, False),  # no zone
    ],
)
def test_an_iv_figure_that_is_not_stated(
    change: dict[str, object], index: float | None, stamped: bool
) -> None:
    """A stamp that cannot be read is no stamp: it does not cost the rest of the document."""
    parsed = parse_metrics({**PAYER, **IV_FIGURES, **change})
    assert parsed.iv_index == index
    assert (parsed.iv_updated_at is not None) == stamped
    assert parse_metrics(PAYER).iv_index is None and parse_metrics(PAYER).iv_updated_at is None


def test_an_iv_index_that_is_no_number() -> None:
    with pytest.raises(BrokerProtocolError, match="implied-volatility-index is not a number"):
        parse_metrics({**PAYER, "implied-volatility-index": "high"})


def test_the_fakes_documents_state_the_iv_figures(market: SyntheticMarket) -> None:
    for symbol in ("SPY", "SPX", "AAPL"):
        parsed = parse_metrics(market.market_metrics(symbol) or {})
        assert parsed.iv_index is not None and 0.05 < parsed.iv_index < 1.0, symbol
        assert parsed.iv_updated_at == market.asof - timedelta(minutes=29), symbol


# ------------------------------------------------- WP-1.8, part 1: the broker's IV rank
# The shapes of the same 173 documents (counted 2026-12-19; note B, addendum "WP-1.8, part 1"):
# the main rank is a fraction as text and equals the one named ``tos`` in every one, the source
# says ``tos`` in every one, and that rank has a stamp of its own. Invented values.

RANK = {
    "implied-volatility-index-rank": "0.386123456",
    "tos-implied-volatility-index-rank": "0.386123456",
    "tw-implied-volatility-index-rank": "0.412",
    "implied-volatility-index-rank-source": "tos",
    "tos-implied-volatility-index-rank-updated-at": "2026-11-27T17:25:58.456Z",
}


def test_the_brokers_iv_rank_and_its_time() -> None:
    """The platform shows the main field times 100; the stamp is the rank's own, seconds after
    the one of the IV figures."""
    parsed = parse_metrics({**PAYER, **IV_FIGURES, **RANK})
    assert parsed.broker_iv_rank == pytest.approx(38.6123456)
    assert parsed.broker_iv_rank_updated_at == datetime(
        2026, 11, 27, 17, 25, 58, 456000, tzinfo=UTC
    )
    assert parsed.iv_updated_at == datetime(2026, 11, 27, 17, 25, 41, 123000, tzinfo=UTC)
    assert parsed.dividend == parse_metrics(PAYER).dividend


def test_a_rank_above_100_is_kept() -> None:
    """12 of the 173 documents; the field named ``tw`` is exactly 1 there, and is not read."""
    above = {
        **RANK,
        "implied-volatility-index-rank": "1.256",
        "tos-implied-volatility-index-rank": "1.256",
        "tw-implied-volatility-index-rank": "1.0",
    }
    assert parse_metrics({**PAYER, **above}).broker_iv_rank == pytest.approx(125.6)
    # The main field is the rank, whatever the two beside it say.
    other = {
        **RANK,
        "tos-implied-volatility-index-rank": "0.9",
        "tw-implied-volatility-index-rank": "0.1",
    }
    assert parse_metrics({**PAYER, **other}).broker_iv_rank == pytest.approx(38.6123456)
    assert (
        parse_metrics({**PAYER, **RANK, "implied-volatility-index-rank": "0.0"}).broker_iv_rank
        == 0.0
    )


@pytest.mark.parametrize(
    ("change", "ranked", "stamped"),
    [
        ({"implied-volatility-index-rank": None}, False, False),  # no rank, so no time of one
        ({"implied-volatility-index-rank": ""}, False, False),
        ({"implied-volatility-index-rank": "high"}, False, False),
        ({"implied-volatility-index-rank": "NaN"}, False, False),
        ({"implied-volatility-index-rank": "inf"}, False, False),
        ({"tos-implied-volatility-index-rank-updated-at": None}, True, False),
        ({"tos-implied-volatility-index-rank-updated-at": "today"}, True, False),
        ({"implied-volatility-index-rank-source": "tw"}, True, False),  # no stamp of it was seen
        ({"implied-volatility-index-rank-source": None}, True, False),
        ({}, True, True),
    ],
)
def test_a_rank_that_is_not_stated(change: dict[str, object], ranked: bool, stamped: bool) -> None:
    """A rank that cannot be read is no rank: it is a figure to show, and does not cost the
    dividend of the same document."""
    doc = {k: v for k, v in {**PAYER, **RANK, **change}.items() if v is not None}
    parsed = parse_metrics(doc)
    assert (parsed.broker_iv_rank is not None) == ranked
    assert (parsed.broker_iv_rank_updated_at is not None) == stamped
    assert parsed.dividend == parse_metrics(PAYER).dividend
    assert parse_metrics(PAYER).broker_iv_rank is None


def test_the_fakes_documents_state_the_rank_as_the_live_ones_do(market: SyntheticMarket) -> None:
    ranks = {}
    for symbol in ("SPY", "SPX", "AAPL", "T"):
        doc = market.market_metrics(symbol) or {}
        assert doc["implied-volatility-index-rank"] == doc["tos-implied-volatility-index-rank"]
        assert doc["implied-volatility-index-rank-source"] == "tos"
        assert float(doc["tw-implied-volatility-index-rank"]) <= 1.0
        assert "tw-implied-volatility-index-rank-updated-at" not in doc
        assert doc["tos-implied-volatility-index-rank-updated-at"].endswith("Z")
        parsed = parse_metrics(doc)
        assert parsed.broker_iv_rank is not None and parsed.iv_updated_at is not None
        assert parsed.broker_iv_rank_updated_at == parsed.iv_updated_at + timedelta(seconds=20)
        ranks[symbol] = parsed.broker_iv_rank
    assert all(0 <= ranks[s] <= 100 for s in ("SPY", "SPX", "T"))
    assert 100 < ranks["AAPL"] <= 125  # above 100, for what the place in the top line does with it
