"""The timings of the replica's numbers, for ``timings.py simulation`` (WP-1.4, part 1).

What is measured, and against what:

- **the simulation behind P50 and CVaR in the process pool,** as the ticket service runs it
  (``s3t.analysis.replica_task.simulate``): wall and CPU time in a worker, the time from handing
  it to the pool until its numbers are back, and the lag of a 10 ms timer on the event loop
  beside it, against the 50 ms of PRF-05. Its cost is paths by weekdays to the expiration by
  legs, so each is varied: one leg and four, 14, 45 and 400 days. The first task of a pool pays
  the start of a worker and is left out; ``timings.py surface`` measures that start;
- **the same at 1,000 paths,** the number the platform itself runs, for the comparison;
- **POP on the event loop,** a closed form.

The inputs are invented here, as in ``tools/freeze_replica_reference.py``: no broker, no market,
no network. With a configuration, its ``[numerics] workers`` and ``[replica]`` (paths, rate,
target, tail) are taken; without one the defaults.
"""

import time
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta

from s3t.analysis import replica_task
from s3t.analysis.replica_task import Inputs, RawLeg, Rules
from s3t.analysis.tickets import rules_of
from s3t.config import Config, NumericsConfig, ReplicaConfig
from s3t.system.pool import NumericsPool
from surface_timings import Lag

type Show = Callable[[str, list[float], str], None]

NOW = datetime(2026, 12, 1, 15, 30, tzinfo=UTC)  # a Tuesday, 10:30 New York
SPOT = 500.0
ONE: tuple[RawLeg, ...] = ((-1.0, 470.0, "P", 0.26),)
FOUR: tuple[RawLeg, ...] = (
    (1.0, 465.0, "P", 0.27),
    (-1.0, 470.0, "P", 0.26),
    (-1.0, 530.0, "C", 0.18),
    (1.0, 535.0, "C", 0.175),
)
DAYS = (14, 45, 400)
POP_RUNS = 2000


def inputs(legs: tuple[RawLeg, ...], days: int) -> Inputs:
    expiry: date = (NOW + timedelta(days=days)).date()
    limit = 3.5 if len(legs) == 1 else 1.6
    return Inputs(legs, limit, limit, SPOT, 0.22, 0.21, NOW, expiry, 1, 100.0)


def weekdays(days: int) -> int:
    today = NOW.date()
    return sum((today + timedelta(days=n)).weekday() < 5 for n in range(1, days + 1))


async def _pooled(pool: NumericsPool, rules: Rules, runs: int, show: Show) -> None:
    for legs in (ONE, FOUR):
        for days in DAYS:
            case = inputs(legs, days)
            wall: list[float] = []
            cpu: list[float] = []
            took: list[float] = []
            for _ in range(runs):
                handed = time.perf_counter()
                found = await pool.run(replica_task.simulate, case, rules)
                took.append((time.perf_counter() - handed) * 1000)
                wall.append(found.wall_s * 1000)
                cpu.append(found.cpu_s * 1000)
            what = f"{len(legs)} leg{'s' if len(legs) > 1 else ''}, {days} days"
            show(f"{what} ({weekdays(days)} steps), worker wall", wall, "ms")
            show("  its CPU", cpu, "ms")
            show("  there and back", took, "ms")


async def simulation(own: Config | None, runs: int, show: Show) -> int:
    settings = own.replica if own is not None else ReplicaConfig()
    workers = (own.numerics if own is not None else NumericsConfig()).workers
    rules = rules_of(settings)
    pool = NumericsPool(workers)
    try:
        await pool.run(replica_task.simulate, inputs(ONE, 14), Rules(paths=100))  # starts a worker
        print(
            f"the simulation in the process pool ({workers} workers), {rules.paths:,} paths, "
            f"{runs} runs each, one after the other"
        )
        async with Lag() as lag:
            await _pooled(pool, rules, runs, show)
        show("the lag of a 10 ms timer on the event loop beside them", lag.ms, "ms")

        few = Rules(rules.rate, 1000, rules.seed, rules.target, rules.tail, rules.cvar_start)
        print(f"the same at 1,000 paths, the number the platform runs; {runs} runs each")
        await _pooled(pool, few, runs, show)
    finally:
        await pool.aclose()

    print(f"POP on the event loop, a closed form; {POP_RUNS} runs each")
    for legs in (ONE, FOUR):
        case = inputs(legs, 45)
        micros: list[float] = []
        for _ in range(POP_RUNS):
            started = time.perf_counter()
            replica_task.pop(case, rules)
            micros.append((time.perf_counter() - started) * 1e6)
        show(f"POP, {len(legs)} leg{'s' if len(legs) > 1 else ''}", micros, "us")
    return 0
