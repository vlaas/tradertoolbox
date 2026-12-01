"""A probability or risk number of a ticket, as one model gives it (GEN-06; WP-1.4).

A ticket's numbers are a list of these and not fixed fields of the ticket, so that another model
is more entries and not a new shape: the replica of the platform (``s3t.analysis.replica``)
since part 1, the market-implied model with part 2, the models of stage b later. Every number
names its model with the version, what it assumes, and the time of the data it was computed
from, which need not be the time of the ticket's evaluation: a simulation runs on its own
cadence.
"""

from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal

type Kind = Literal["pop", "p50", "cvar", "expected_pl", "below", "touch"]
"""POP, P50, ``below`` and ``touch`` are percentages; CVaR and the expected P/L are dollars for
the whole ticket, a loss below zero. ``below`` is the probability that the underlying is below
``level`` at ``horizon`` (above is the rest of 100); ``touch`` that it reaches ``level`` at some
time before ``horizon``. Since part 2 of WP-1.4."""
type LevelOf = Literal["strike", "breakeven"]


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
    level: float | None = None
    """The price of the underlying that a ``below`` or a ``touch`` is about."""
    level_of: LevelOf | None = None
    """What that price is in the ticket: a short strike or a breakeven."""
    horizon: datetime | None = None
    """UTC. The instant such a number is about: the settlement of an expiration."""


@dataclass(frozen=True)
class Assignment:
    """The early-assignment flag of the short contracts of one option (PRB-06; product
    definition 6.4): a screen, not a probability. No percentage exists for it: whether a holder
    exercises is a decision that no model of the price knows (research D, Q5)."""

    symbol: str | None
    expiration: str
    strike: float
    right: Literal["call", "put"]
    contracts: int
    """The short contracts: held and new legs of the contract together."""
    state: Literal["high", "watch", "low"] | None
    """None where it cannot be said; ``reason`` says why."""
    reason: str | None
    dollars: float | None
    """What is at stake for all the contracts: the dividend that would be owed (calls), the
    interest on the strike to the expiration (puts). None where there is none."""
    extrinsic: float | None
    """Dollars: the time value of all the contracts, which a holder gives up by exercising."""
    ex_date: date | None
    """Calls: the next ex-dividend date before the expiration."""
    estimated: bool
    """The time value rests on the pricing model's value of the leg, or the dividend is a
    projected one."""
    notes: tuple[str, ...]
