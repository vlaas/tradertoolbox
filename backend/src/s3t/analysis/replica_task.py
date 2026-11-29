"""The replica of the platform's numbers as plain values, and its simulation as a task of the
process pool (PRC-12; WP-1.4, part 1).

A worker process imports this module and the pricing core, and nothing else of the backend, as
with the surface fit (``s3t.analysis.surface_task``). The simulation behind P50 and CVaR walks
100,000 paths by weekdays by legs: 0.06 s for one leg and two weeks, 4 s for four legs and 400
days (seen 2026-11-29, load 1.6; ``docs/measurements.md`` has the measurement). That is too long
for the event loop (PRF-05), so it runs here; POP is a closed form of some tens of microseconds
and is computed on the loop.

:class:`Inputs` is everything the replica takes, and all of it is the broker's or the ticket's:
the mid of the underlying, the broker's IV of the expiration, its IV index, its IV of each
contract, the wall clock, the limit. None of it is the application's own figure (its IV, its
surface, its forward, its settlement instant): the two models are meant to differ.
"""

import time
from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal, NamedTuple
from zoneinfo import ZoneInfo

from s3t.pricing import tastytrade_replica as replica

PLATFORM_ZONE = ZoneInfo("America/New_York")
"""The platform counts to 16:00 in New York, also on a half day."""

type RawLeg = tuple[float, float, str, float | None]
"""Quantity per unit, strike, ``P`` or ``C``, and the broker's IV of the contract (None where
it states none)."""


@dataclass(frozen=True)
class Rules:
    """What of the replica's rules is a setting (``[replica]``)."""

    rate: float = replica.RATE
    paths: int = 100_000
    seed: int = 0
    target: float = replica.TARGET
    tail: float = replica.TAIL
    cvar_start: Literal["limit", "mid"] = "limit"


@dataclass(frozen=True)
class Inputs:
    legs: tuple[RawLeg, ...]
    limit: float
    """Per share of one unit, credit positive: the entered limit, else the mid."""
    mid: float
    spot: float
    """The mid of the underlying's quote."""
    expiry_iv: float | None
    """The broker's IV of the ticket's expiration."""
    iv_index: float | None
    """The broker's IV index of the underlying."""
    now: datetime
    """The wall clock, with its zone: the time of the data."""
    expiry: date
    quantity: int
    """Units of the ticket."""
    multiplier: float


class Simulated(NamedTuple):
    p50: float | None
    cvar: float | None
    reference: float | None
    paths: int
    wall_s: float
    """Seconds the simulation took in the worker."""
    cpu_s: float
    """CPU seconds of the worker process for it."""


def _legs(inputs: Inputs) -> list[replica.Leg]:
    return [replica.Leg(q, k, t, iv) for q, k, t, iv in inputs.legs]


def pop(inputs: Inputs, rules: Rules) -> float:
    """POP in percent. Raises ValueError where the replica refuses the inputs."""
    if inputs.expiry_iv is None:
        raise ValueError("no IV of the expiration")
    return replica.pop(
        _legs(inputs),
        inputs.limit,
        inputs.spot,
        inputs.expiry_iv,
        inputs.now,
        inputs.expiry,
        zone=PLATFORM_ZONE,
        rate=rules.rate,
    )


def simulate(inputs: Inputs, rules: Rules) -> Simulated:
    """The simulation behind P50 and CVaR, timed in the worker (QA-08). Raises ValueError where
    the replica refuses the inputs."""
    if inputs.iv_index is None:
        raise ValueError("no IV index")
    started, used = time.perf_counter(), time.process_time()
    found = replica.simulate(
        _legs(inputs),
        inputs.limit,
        inputs.spot,
        inputs.iv_index,
        inputs.now,
        inputs.expiry,
        zone=PLATFORM_ZONE,
        quantity=inputs.quantity,
        rate=rules.rate,
        paths=rules.paths,
        seed=rules.seed,
        cvar_start=inputs.mid if rules.cvar_start == "mid" else None,
        multiplier=inputs.multiplier,
        target=rules.target,
        tail=rules.tail,
    )
    return Simulated(
        found.p50,
        found.cvar,
        found.reference,
        found.paths,
        time.perf_counter() - started,
        time.process_time() - used,
    )
