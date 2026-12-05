"""The cost of one change of a view at the feed, by the pairs the feed holds (WP-1.5R, part 1).

The review of 2026-12-05 found that the cost of a change of a view grows with the pairs that the
feed holds: the grant is computed whole each time, for every consumer, and a scroll step makes
two of them, one when the rows are stated and one when their rest is over. This times the whole
step of the manager (``LocalFeed._regrant``: the pairs that count, the grant, the release, the
plan of the changes) and the grant alone (``s3t.subs.budget.allocate``), for a feed that holds
1,000 to 9,000 pairs of other consumers and a chain view that moves by 40 rows.

Made-up pairs, no broker, no stream, no network: the feed's worker is not started, and the
connection is taken to hold what is granted, so that the plan is the one of a scroll step and
not of a first fill. Called by ``tools/timings.py grant``.
"""

import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from s3t.broker.interface import EventType, Sub
from s3t.config import SubscriptionsConfig
from s3t.subs.budget import Limits, Wanted, allocate
from s3t.subs.feed import Priority
from s3t.subs.local import LocalFeed

AT = datetime(2026, 11, 20, 15, 0, tzinfo=UTC)
HELD = (1_000, 3_000, 6_000, 9_000)
"""Pairs that stand in the demand of other consumers while the view scrolls."""
VIEW, STEP = 240, 80
"""The pairs of the view (120 rows, both sides) and how many of them a scroll step changes."""

type Show = Callable[[str, list[float], str], None]


class _Broker:
    """What the feed takes of a broker when its worker is not started."""

    def stream(self, sink: Any) -> Any:
        return None

    def data_time(self) -> datetime:
        return AT


def _pairs(prefix: str, count: int, first: int = 0) -> list[Sub]:
    return [Sub(f".{prefix}{n}", EventType.QUOTE) for n in range(first, first + count)]


def grant(runs: int, show: Show) -> int:
    print(f"a chain view of {VIEW} pairs moves by {STEP}; the other consumers stand still")
    for held in HELD:
        feed = LocalFeed(_Broker(), SubscriptionsConfig())  # type: ignore[arg-type]
        positions = feed.consumer("positions", Priority.POSITIONS)
        surface = feed.consumer("surface", Priority.VIEWS, hold=True)
        recorder = feed.consumer("recorder", Priority.RECORDER)
        chain = feed.consumer("chain", Priority.VIEWS, hold=True)
        positions.set(_pairs("P", 40))
        surface.set(_pairs("S", 400))
        recorder.set(_pairs("R", held - 440))
        whole: list[float] = []
        alone: list[float] = []
        for step in range(runs + 3):
            rows = _pairs("C", VIEW, first=step * STEP)
            chain.set(rows, resting=rows[-STEP:])
            started = time.perf_counter()
            feed._regrant()  # the tool looks inside, as its neighbours do
            took = (time.perf_counter() - started) * 1000
            # The connection holds what is granted: the next step plans its own changes only.
            feed._sent = dict.fromkeys(feed._granted, 1)
            feed._plan.clear()
            wanted = [Wanted(d.name, d.priority, d.subs, d.hold) for d in feed._consumers.values()]
            limits = Limits(feed._limits.total, feed._limits.candles)
            started = time.perf_counter()
            allocate(wanted, limits, AT)
            only = (time.perf_counter() - started) * 1000
            if step >= 3:  # the first ones fill the feed
                whole.append(took)
                alone.append(only)
        total = len(feed._granted) + feed._resting
        show(f"the manager's step at {total:5d} pairs", whole, "ms")
        show("  of it, the grant alone", alone, "ms")
    print("a scroll step costs two of them: when the rows are stated, and when their rest is over")
    return 0
