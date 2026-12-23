"""The market metrics of Tastytrade as a record of the interface (GEN-09; WP-1.1: dividends).

The keys of the broker's document stay in this file. What the document states of dividends,
read from 133 documents of nine symbols that ``tt`` captured from 2026-11-11 to 2026-11-19 and
from the two of the recording of 2026-11-27 (note B, addendum "WP-1.1"):

- ``dividend-ex-date`` is the latest ex-date the broker knows. For every payer it was a past
  date, the last dividend. A symbol that pays none has ``1970-01-01``, or no key at all (XSP).
- ``dividend-rate-per-share`` is the cash of that payment, as text; ``0.0`` for a non-payer and
  for an index. SPX carries dates of 2020 with a rate of zero.
- ``dividend-pay-date`` belongs to the same payment.
- ``dividend-next-date`` held dates of 2022 for every payer and is not read.
- ``annual-dividend-per-share`` was ``0.0`` for every symbol and is not read. There is no key
  for the payment frequency.

What it states of earnings and of the IV per expiration, read from the same 133 documents (note
B, addendum "WP-1.2"; types and counts, no values):

- ``earnings`` is an object in 119 and null in 14. Its ``expected-report-date`` is there in 23:
  a coming date in 10, a past one in 13. ``time-of-day`` is ``AMC`` in 18 and absent in the
  rest; ``BMO`` is the other text the platform uses (not seen). ``estimated`` is a boolean.
  ``visible``, ``late-flag``, ``quarter-end-date``, ``actual-eps`` and ``consensus-estimate``
  are not read.
- ``option-expiration-implied-volatilities`` is a list with one entry per expiration and
  settlement type of every root (4,288 entries, none twice per document). An entry has
  ``expiration-date``, ``settlement-type`` (``AM`` or ``PM``), ``option-chain-type`` and
  ``implied-volatility``, a fraction as text; one entry lacked the value. There is no root key.

What it states of its IV figures, read from the 173 documents that ``tt`` holds since (counted
2026-11-29; types and times, no values):

- ``implied-volatility-index`` is a fraction as text in every document.
- ``implied-volatility-updated-at`` is an instant with ``Z`` and milliseconds in every document:
  40 distinct ones, at minutes 16 to 28 and 46 to 57 of an hour, every one on a weekday between
  11:00 and 16:00 New York, also in documents read at a weekend. Successive stamps of a symbol
  and day lie 30 minutes apart, or a multiple of it. It is never the document's ``updated-at``.

What it states of its IV rank, counted in the same 173 documents on 2026-12-19 (note B, addendum
"WP-1.8, part 1"; counts, no values):

- ``implied-volatility-index-rank`` is in every document, a fraction as text. It equals
  ``tos-implied-volatility-index-rank`` in all 173, and ``implied-volatility-index-rank-source``
  says ``tos`` in all 173. It is above 1 in 12 and below 0 in none. The platform shows it times
  100: ``tt`` compares its screen with this field times 100, and read 125.6 off the screen.
- ``tw-implied-volatility-index-rank`` equals the main field in none; where the main field is
  above 1 it is exactly 1 (12 of 12). It is not read.
- ``tos-implied-volatility-index-rank-updated-at`` is in every document, an instant with ``Z``:
  after ``implied-volatility-updated-at`` by less than a minute in 172 and by 1 to 35 minutes in
  one, on the same day in all. No document has such a stamp for ``tw``.

So the rank of the record is the main field times 100, not cut at 100, and its time is the stamp
of the field that the source names. A source without a stamp that was seen gives no time.

Not typed yet: everything else in the document.

**Each document is read by itself** (:func:`parse_documents`; 2026-12-23, WP-1.8R). The broker
answers for 50 symbols at once, and since WP-1.8 a watchlist asks for whatever a person lists.
One document that this file refuses (a settlement type it does not know, a date with a time,
``earnings`` that is no object) cost the whole answer until then: 50 rows without figures at
every look (the review of 2026-12-23). Now it is left out by itself and reported to the caller,
who logs it. Its symbol then reads as one the broker has no metrics of: the interface has no
third answer.
"""

import logging
import math
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from s3t.broker.interface import (
    BrokerProtocolError,
    DividendFacts,
    EarningsFacts,
    ExpirationIV,
    JsonObject,
    MarketMetrics,
    TimeOfDay,
)

NO_DATE = date(1970, 1, 1)
"""What the broker writes where it knows no ex-date."""
LONGEST_SAID = 32
"""Of a symbol in a log line: a document may state any text as its symbol."""

LOG = logging.getLogger(__name__)


def _date(doc: JsonObject, key: str) -> date | None:
    value = doc.get(key)
    if value is None or value == "":
        return None
    try:
        day = date.fromisoformat(str(value))
    except ValueError:
        raise BrokerProtocolError(f"market metrics: {key} is not a date") from None
    return None if day <= NO_DATE else day


def _number(doc: JsonObject, key: str) -> float | None:
    value: Any = doc.get(key)
    if value is None or value == "":
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise BrokerProtocolError(f"market metrics: {key} is not a number") from None
    return number if number == number else None


def parse_dividend(doc: JsonObject) -> DividendFacts | None:
    """The payment the document states; None without an ex-date or without an amount above
    zero."""
    ex_date = _date(doc, "dividend-ex-date")
    amount = _number(doc, "dividend-rate-per-share")
    if ex_date is None or amount is None or amount <= 0:
        return None
    return DividendFacts(ex_date, amount, _date(doc, "dividend-pay-date"))


_TIME_OF_DAY: dict[str, TimeOfDay] = {"BMO": "before_open", "AMC": "after_close"}
_SETTLEMENT = {"AM": "am", "PM": "pm"}


def parse_earnings(doc: JsonObject) -> EarningsFacts | None:
    """The report date the document states; None without one. A time of day that is not known
    is None: an unexpected text does not cost the dividends of the same document."""
    earnings = doc.get("earnings")
    if earnings is None:
        return None
    if not isinstance(earnings, dict):
        raise BrokerProtocolError("market metrics: earnings is not an object")
    report = _date(earnings, "expected-report-date")
    if report is None:
        return None
    estimated = earnings.get("estimated")
    return EarningsFacts(
        report,
        _TIME_OF_DAY.get(str(earnings.get("time-of-day"))),
        estimated if isinstance(estimated, bool) else None,
    )


def parse_expiration_ivs(doc: JsonObject) -> tuple[ExpirationIV, ...]:
    entries = doc.get("option-expiration-implied-volatilities")
    if entries is None:
        return ()
    if not isinstance(entries, list):
        raise BrokerProtocolError("market metrics: the IVs per expiration are not a list")
    found: list[ExpirationIV] = []
    for entry in entries:
        if not isinstance(entry, dict):
            raise BrokerProtocolError("market metrics: an IV per expiration is not an object")
        day = _date(entry, "expiration-date")
        settlement = _SETTLEMENT.get(str(entry.get("settlement-type")))
        if day is None or settlement is None:
            raise BrokerProtocolError(
                "market metrics: an IV per expiration without expiration-date or settlement-type"
            )
        iv = _number(entry, "implied-volatility")
        iv = iv if iv is not None and iv > 0 else None
        found.append(ExpirationIV(day, "am" if settlement == "am" else "pm", iv))
    return tuple(sorted(found, key=lambda x: (x.expiration_date, x.settlement)))


def _instant(doc: JsonObject, key: str) -> datetime | None:
    """An instant with its zone; None for anything else. A stamp that cannot be read is no
    stamp: it does not cost the rest of the document."""
    value = doc.get(key)
    if not isinstance(value, str):
        return None
    try:
        instant = datetime.fromisoformat(value)
    except ValueError:
        return None
    return instant if instant.tzinfo is not None else None


_RANK_STAMPS = {"tos": "tos-implied-volatility-index-rank-updated-at"}
"""By the source that the document names for its main rank: the stamp of that rank."""


def parse_rank(doc: JsonObject) -> tuple[float | None, datetime | None]:
    """The broker's IV rank on the scale of 0 to 100, which it can pass, and when the broker
    computed it. A rank that cannot be read is no rank: it is a figure to show, and does not cost
    the dividends of the same document."""
    try:
        stated = _number(doc, "implied-volatility-index-rank")
    except BrokerProtocolError:
        stated = None
    if stated is None or not math.isfinite(stated):
        return None, None
    stamp = _RANK_STAMPS.get(str(doc.get("implied-volatility-index-rank-source")))
    return 100.0 * stated, None if stamp is None else _instant(doc, stamp)


def parse_metrics(doc: JsonObject) -> MarketMetrics:
    symbol = doc.get("symbol")
    if not isinstance(symbol, str) or not symbol:
        raise BrokerProtocolError("market metrics: a document without a symbol")
    iv_index = _number(doc, "implied-volatility-index")
    rank, rank_at = parse_rank(doc)
    return MarketMetrics(
        symbol,
        parse_dividend(doc),
        parse_earnings(doc),
        parse_expiration_ivs(doc),
        iv_index if iv_index is not None and iv_index > 0 else None,
        _instant(doc, "implied-volatility-updated-at"),
        rank,
        rank_at,
    )


@dataclass(frozen=True)
class LeftOut:
    """A document that could not be read."""

    symbol: str
    """As the document states it, cut at :data:`LONGEST_SAID` characters; empty where it
    states none."""
    reason: str
    """The parser's words: a key and what it is not, never a value."""


def parse_documents(docs: Iterable[Any]) -> tuple[list[MarketMetrics], list[LeftOut]]:
    """The records of an answer, each document read by itself, and the documents that were left
    out because they cannot be read."""
    found: list[MarketMetrics] = []
    left_out: list[LeftOut] = []
    for doc in docs:
        try:
            if not isinstance(doc, dict):
                raise BrokerProtocolError("market metrics: a document that is no object")
            found.append(parse_metrics(doc))
        except BrokerProtocolError as e:
            symbol = doc.get("symbol") if isinstance(doc, dict) else None
            said = symbol[:LONGEST_SAID] if isinstance(symbol, str) else ""
            left_out.append(LeftOut(said, str(e)))
    return found, left_out


def _documents(value: Any) -> list[MarketMetrics]:
    found, left_out = parse_documents(value)
    if left_out:
        # A replay decodes its lines at every read: counted, and not said for each.
        LOG.debug("market metrics: %d recorded documents were left out", len(left_out))
    return found


RECORDING_DECODERS: Mapping[tuple[int, str], Callable[[Any], Any]] = {
    (2, "market_metrics"): _documents
}
"""For the replay of a recording of format 2, which stored the market metrics as the documents
of this broker (``s3t.broker.recording.BROKERS_OWN``). The composition hands it to the replay."""
