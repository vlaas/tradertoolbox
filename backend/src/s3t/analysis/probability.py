"""A probability or risk number of a ticket, as one model gives it (GEN-06; WP-1.4).

A ticket's numbers are a list of these and not fixed fields of the ticket, so that another model
is more entries and not a new shape: the replica of the platform (``s3t.analysis.replica``)
since part 1, the market-implied model with part 2, the models of stage b later. Every number
names its model with the version, what it assumes, and the time of the data it was computed
from, which need not be the time of the ticket's evaluation: a simulation runs on its own
cadence.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Literal

type Kind = Literal["pop", "p50", "cvar"]
"""POP and P50 are percentages; CVaR is dollars for the whole ticket, a loss below zero."""


@dataclass(frozen=True)
class Probability:
    model: str
    version: str
    kind: Kind
    value: float | None
    """None where the number is not shown; ``reason`` says why."""
    reason: str | None
    at: datetime
    """UTC, the time of the data the number was computed from."""
    iv_at: datetime | None
    """UTC. When the broker computed the IV figures the number rests on; None where it rests on
    none of the broker's, or the broker states no time."""
    estimated: bool
    """An input is an estimate: a leg of the ticket is valued by the pricing model, or a price
    stands in for the one the model asks for."""
    unreliable: bool
    """The model is known to be weak here; ``notes`` say why."""
    notes: tuple[str, ...]
    assumptions: tuple[str, ...]
    """What the model assumes, in words (GEN-06)."""
    paths: int | None = None
    seed: int | None = None
    """Of a simulated number."""
