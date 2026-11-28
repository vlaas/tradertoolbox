"""The name of a structure of options and shares (WB-09).

Decided 2026-11-28 (owner, WP-1.3 review): a module of its own, so that a ticket today and a
position of the account later (R5) are named by the same rules, and so that a structure that has
no name yet gets one by adding a rule.

**One input, one output.** A :class:`Position` is what is held on balance: the net shares and
the net option legs of one underlying. :func:`name` gives its name. A caller that has legs of
another shape builds the position with :meth:`Position.of`, which adds up the legs of one
contract and drops what cancels.

**The rules** are the functions in :data:`RULES`, tried in order. A rule looks at the position
and returns its name, or None when it is not the structure the rule knows. The first name wins.
What no rule knows is ``Custom, n legs``. To name a new structure, write a rule and put it in
the list before the rules that would take the same legs.

What the rules hold to:

- **Sizes matter.** A vertical is one for one, a butterfly one, two, one. Two legs of one right
  and one expiration in unequal sizes are a ratio spread when more are sold than bought, and a
  ratio backspread when more are bought.
- **Shares cover options 100 a contract.** A short call is a covered call when the shares cover
  it; shares beyond that do not change the name, and fewer shares do: then the call is not
  covered and the position is custom. Protective put and collar follow the same rule.
- **The side is in the name where it changes the risk:** long or short for a single option, a
  straddle and a strangle; credit or debit for a vertical. Only the short iron condor and iron
  butterfly are named.
"""

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date
from typing import Literal

SHARES_PER_CONTRACT = 100

type Right = Literal["call", "put"]


@dataclass(frozen=True)
class Option:
    """One option leg, on balance."""

    expiration: str
    """What tells its expiration from another one of the same day: the chain's key,
    ``SPXW:2026-12-18``. A morning and an afternoon settlement of one day are two."""
    day: date
    strike: float
    right: Right
    quantity: int
    """Signed contracts, positive bought; never zero."""


@dataclass(frozen=True)
class Position:
    """Shares and options of one underlying, on balance. Build it with :meth:`of`."""

    shares: int
    options: tuple[Option, ...]
    """By day, expiration, right (puts first) and strike."""

    @classmethod
    def of(cls, shares: int, options: Iterable[Option]) -> "Position":
        """The position of these legs: those of one contract are added up, and what cancels
        is left out."""
        net: dict[tuple[str, date, float, Right], int] = {}
        for o in options:
            key = (o.expiration, o.day, o.strike, o.right)
            net[key] = net.get(key, 0) + o.quantity
        found = [Option(*key, quantity) for key, quantity in net.items() if quantity]
        found.sort(key=lambda o: (o.day, o.expiration, o.right == "call", o.strike))
        return cls(shares, tuple(found))

    @property
    def legs(self) -> int:
        """The option legs, and one more for shares."""
        return len(self.options) + (1 if self.shares else 0)

    @property
    def one_expiration(self) -> bool:
        return len({o.expiration for o in self.options}) == 1

    @property
    def one_size(self) -> bool:
        return len({abs(o.quantity) for o in self.options}) == 1

    def covers(self, contracts: int) -> bool:
        """Whether long shares stand behind this many contracts."""
        return self.shares >= SHARES_PER_CONTRACT * contracts > 0


type Rule = Callable[[Position], str | None]


def _nothing(p: Position) -> str | None:
    return "Empty" if not p.shares and not p.options else None


def _stock_alone(p: Position) -> str | None:
    if p.options or not p.shares:
        return None
    return "Long stock" if p.shares > 0 else "Short stock"


def _covered_call(p: Position) -> str | None:
    if len(p.options) != 1:
        return None
    (o,) = p.options
    return (
        "Covered call" if o.right == "call" and o.quantity < 0 and p.covers(-o.quantity) else None
    )


def _protective_put(p: Position) -> str | None:
    if len(p.options) != 1:
        return None
    (o,) = p.options
    return (
        "Protective put" if o.right == "put" and o.quantity > 0 and p.covers(o.quantity) else None
    )


def _collar(p: Position) -> str | None:
    if len(p.options) != 2 or not p.one_expiration or not p.one_size:
        return None
    put, call = p.options  # puts come first
    if put.right != "put" or call.right != "call" or not put.quantity > 0 > call.quantity:
        return None
    return "Collar" if p.covers(put.quantity) else None


def _single(p: Position) -> str | None:
    if p.shares or len(p.options) != 1:
        return None
    (o,) = p.options
    return f"{'Long' if o.quantity > 0 else 'Short'} {o.right}"


def _two_of_one_right(p: Position) -> str | None:
    """Vertical, ratio, calendar, diagonal: a bought and a sold leg of one right."""
    if p.shares or len(p.options) != 2:
        return None
    a, b = p.options
    if a.right != b.right or a.quantity * b.quantity > 0:
        return None
    short, long = (a, b) if a.quantity < 0 else (b, a)
    if not p.one_expiration:
        if not p.one_size:
            return None
        return "Calendar spread" if a.strike == b.strike else "Diagonal spread"
    right = a.right.capitalize()
    if p.one_size:
        credit = (short.strike > long.strike) == (a.right == "put")
        return f"{right} {'credit' if credit else 'debit'} spread"
    return f"{right} ratio {'spread' if -short.quantity > long.quantity else 'backspread'}"


def _straddle_or_strangle(p: Position) -> str | None:
    if p.shares or len(p.options) != 2 or not p.one_expiration or not p.one_size:
        return None
    a, b = p.options
    if a.right == b.right or a.quantity * b.quantity < 0:
        return None
    side = "Long" if a.quantity > 0 else "Short"
    return f"{side} {'straddle' if a.strike == b.strike else 'strangle'}"


def _butterfly(p: Position) -> str | None:
    if p.shares or len(p.options) != 3 or not p.one_expiration:
        return None
    low, mid, high = p.options
    if len({o.right for o in p.options}) != 1:
        return None
    return (
        "Butterfly" if low.quantity == high.quantity and mid.quantity == -2 * low.quantity else None
    )


def _iron(p: Position) -> str | None:
    """A put credit spread below a call credit spread: the short iron condor, and the iron
    butterfly when the two short strikes are one."""
    if p.shares or len(p.options) != 4 or not p.one_expiration or not p.one_size:
        return None
    p1, p2, c1, c2 = p.options
    if [o.right for o in p.options] != ["put", "put", "call", "call"]:
        return None
    if not (p1.quantity > 0 > p2.quantity and c1.quantity < 0 < c2.quantity):
        return None
    if p2.strike > c1.strike:
        return None
    return "Iron butterfly" if p2.strike == c1.strike else "Iron condor"


RULES: tuple[Rule, ...] = (
    _nothing,
    _stock_alone,
    _covered_call,
    _protective_put,
    _collar,
    _single,
    _two_of_one_right,
    _straddle_or_strangle,
    _butterfly,
    _iron,
)
"""Tried in this order; the first name wins."""


def name(position: Position, rules: Iterable[Rule] = RULES) -> str:
    """The name of the structure; ``Custom, n legs`` for one that no rule knows."""
    for rule in rules:
        found = rule(position)
        if found is not None:
            return found
    return f"Custom, {position.legs} legs"
