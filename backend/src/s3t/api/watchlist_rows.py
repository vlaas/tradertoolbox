"""The watchlists as wire messages (WB-09; ``watchlist.proto``): the lists for the topic
``watchlists``, and for a list that is shown the list itself and the figures of its rows that
the broker's market metrics give.
"""

import math
from collections.abc import Mapping, Sequence
from datetime import datetime

from s3t.analysis.watchlists import MOST_ENTRIES, MOST_LISTS, Summary, Watchlist
from s3t.api.rows import micros
from s3t.broker.interface import MarketMetrics
from s3t.refdata.metrics import next_report
from s3t.wire.v1 import watchlist_pb2 as wire

UNREAD, NO_METRICS, UNSTATED = "unread", "none", "unstated"
"""Why a row has no rank (``MetricRows.missing``)."""


def watchlists_message(lists: Sequence[Summary]) -> wire.Watchlists:
    """Every list, with the two limits of the lists, which the page reads from here."""
    return wire.Watchlists(
        list=[
            wire.WatchlistSummary(id=s.id, name=s.name, revision=s.revision, count=s.count)
            for s in lists
        ],
        most_lists=MOST_LISTS,
        most_entries=MOST_ENTRIES,
    )


def watchlist_message(found: Watchlist) -> wire.Watchlist:
    return wire.Watchlist(
        id=found.id,
        name=found.name,
        revision=found.revision,
        entry=[wire.WatchlistEntry(symbol=e.symbol, kind=e.kind) for e in found.entries],
    )


def metric_rows(
    symbols: Sequence[str],
    metrics: Mapping[str, MarketMetrics | None],
    at: datetime,
    problem: str = "",
) -> wire.MetricRows:
    """The broker's IV rank and the next earnings report of these symbols, in their order. A
    symbol without a record has a row without values, and says why (WP-1.8R): it is not among
    ``metrics`` while its metrics were not read, and is there with None where the broker has
    none of it. ``at`` is the time of the data: a report date counts as the next one where it
    does not lie before that day."""
    ranks: list[float] = []
    stamps: list[float] = []
    dates: list[str] = []
    times: list[str] = []
    missing: list[str] = []
    for symbol in symbols:
        record = metrics.get(symbol)
        rank = None if record is None else record.broker_iv_rank
        ranks.append(math.nan if rank is None else rank)
        if symbol not in metrics:
            missing.append(UNREAD)
        elif record is None:
            missing.append(NO_METRICS)
        else:
            missing.append(UNSTATED if rank is None else "")
        stamps.append(micros(None if record is None else record.broker_iv_rank_updated_at))
        report = next_report(record, at)
        dates.append("" if report is None else report.report_date.isoformat())
        times.append("" if report is None else report.time_of_day or "")
    return wire.MetricRows(
        symbol=list(symbols),
        broker_iv_rank=ranks,
        broker_iv_rank_at_us=stamps,
        earnings=dates,
        earnings_time=times,
        problem=problem,
        missing=missing,
    )
