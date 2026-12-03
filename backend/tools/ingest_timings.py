"""The market state's ingest of quotes with released pairs among them (WP-1.4D, part 1).

Since 2026-12-03 the feed holds a released pair for its hold (SUB-04). Such a pair is not granted
and its events go on coming. The market state takes a batch whose pairs are all granted in one
pass; a batch that holds any other pair is taken row by row, and the value of a held pair is kept
aside. This times both, on rows made here: no broker, no feed, no network. What stands in for
the feed gives the market state what it reads of it: the granted pairs and the held ones.

Called by ``tools/timings.py ingest``.
"""

import time
from collections.abc import Callable
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

from s3t.broker.interface import EventBatch, EventType, Sub
from s3t.market.state import MarketState

GRANTED, RELEASED, ROWS = 3_000, 1_000, 100
"""Pairs granted, pairs held after a release (the default bound), and the rows of a batch."""
AT = datetime(2026, 11, 20, 15, 0, tzinfo=UTC)

type Show = Callable[[str, list[float], str], None]


class _Feed:
    """What the market state reads of a feed."""

    def __init__(self, granted: list[Sub], held: list[Sub]) -> None:
        self._granted = tuple(granted)
        self._held = dict.fromkeys([*granted, *held], 1)

    def reader(self, name: str, **_: Any) -> Any:
        return SimpleNamespace(close=lambda: None)

    def granted(self) -> tuple[Sub, ...]:
        return self._granted

    def held(self) -> dict[Sub, int]:
        return self._held

    def status(self) -> Any:
        return SimpleNamespace(stream=SimpleNamespace(aggregation_period=0.5))


def _batch(symbols: list[str]) -> EventBatch:
    n = len(symbols)
    columns = (symbols, [1.0] * n, [1.1] * n, [10.0] * n, [10.0] * n, [None] * n, [None] * n)
    return EventBatch(0, EventType.QUOTE, AT, columns)


def ingest(runs: int, show: Show) -> int:
    granted = [f".SPY261218C{n}" for n in range(GRANTED)]
    released = [f".SPY261218P{n}" for n in range(RELEASED)]
    feed = _Feed(
        [Sub(s, EventType.QUOTE) for s in granted], [Sub(s, EventType.QUOTE) for s in released]
    )
    state = MarketState(feed, now=lambda: AT, period=0.5)  # type: ignore[arg-type]
    cases = {
        "all granted": lambda k: granted[k * ROWS : (k + 1) * ROWS],
        "one released pair a batch": lambda k: [
            *granted[k * ROWS : (k + 1) * ROWS - 1],
            released[k],
        ],
        "one row in ten released": lambda k: [
            *granted[k * ROWS : k * ROWS + 90],
            *released[k * 10 : k * 10 + 10],
        ],
        "all released": lambda k: released[k * ROWS : (k + 1) * ROWS],
    }
    print(
        f"{GRANTED:,} pairs granted, {RELEASED:,} released and held; 1,000 quote rows in "
        f"{1000 // ROWS} batches of {ROWS}; {runs} runs each"
    )
    for name, rows in cases.items():
        batches = [_batch(rows(k)) for k in range(1000 // ROWS)]
        assert sum(batch.count for batch in batches) == 1000
        wall: list[float] = []
        cpu: list[float] = []
        for _ in range(runs):
            started, used = time.perf_counter(), time.thread_time()
            for batch in batches:
                state._ingest(batch)
            wall.append((time.perf_counter() - started) * 1e6)
            cpu.append((time.thread_time() - used) * 1e6)
        show(f"{name}, wall", wall, "µs per 1,000 rows")
        show(f"{name}, CPU", cpu, "µs per 1,000 rows")
    status = state.status()
    print(f"values held {status.values[EventType.QUOTE]:,}, kept aside {status.aside:,}")
    return 0
