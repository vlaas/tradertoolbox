"""The names of structures (WB-09), by the rules of s3t.analysis.strategy. Decided 2026-11-28
(owner, WP-1.3 review): sizes matter, an unequal vertical is a ratio spread, and shares cover
options 100 a contract, with extra shares changing nothing."""

from datetime import date

import pytest

from s3t.analysis.strategy import RULES, Option, Position, name

DEC, JAN = "SPY:2026-12-18", "SPY:2027-01-15"
DAYS = {DEC: date(2026, 12, 18), JAN: date(2027, 1, 15), "SPX:2026-12-18": date(2026, 12, 18)}


def opt(quantity: int, strike: float, right: str, key: str = DEC) -> Option:
    return Option(key, DAYS[key], strike, right, quantity)  # type: ignore[arg-type]


def named(shares: int, *options: Option) -> str:
    forward = name(Position.of(shares, options))
    assert name(Position.of(shares, reversed(options))) == forward  # the order does not matter
    return forward


@pytest.mark.parametrize(
    "shares,options,want",
    [
        (0, [], "Empty"),
        (100, [], "Long stock"),
        (-37, [], "Short stock"),
        (0, [opt(1, 100, "call")], "Long call"),
        (0, [opt(-3, 100, "call")], "Short call"),
        (0, [opt(1, 100, "put")], "Long put"),
        (0, [opt(-1, 100, "put")], "Short put"),
        # Verticals, by type and side.
        (0, [opt(-1, 95, "put"), opt(1, 90, "put")], "Put credit spread"),
        (0, [opt(1, 95, "put"), opt(-1, 90, "put")], "Put debit spread"),
        (0, [opt(-1, 105, "call"), opt(1, 110, "call")], "Call credit spread"),
        (0, [opt(1, 105, "call"), opt(-1, 110, "call")], "Call debit spread"),
        (0, [opt(-5, 95, "put"), opt(5, 90, "put")], "Put credit spread"),
        # Unequal sizes: more sold than bought is a ratio spread, more bought a backspread.
        (0, [opt(1, 100, "call"), opt(-2, 105, "call")], "Call ratio spread"),
        (0, [opt(2, 100, "call"), opt(-3, 105, "call")], "Call ratio spread"),
        (0, [opt(1, 100, "put"), opt(-2, 95, "put")], "Put ratio spread"),
        (0, [opt(-1, 100, "call"), opt(2, 105, "call")], "Call ratio backspread"),
        (0, [opt(-1, 100, "put"), opt(3, 95, "put")], "Put ratio backspread"),
        # Two expirations.
        (0, [opt(-1, 100, "call"), opt(1, 100, "call", JAN)], "Calendar spread"),
        (0, [opt(1, 100, "put"), opt(-1, 100, "put", JAN)], "Calendar spread"),
        (0, [opt(-1, 100, "put"), opt(1, 95, "put", JAN)], "Diagonal spread"),
        (0, [opt(-1, 100, "call"), opt(1, 100, "call", "SPX:2026-12-18")], "Calendar spread"),
        (0, [opt(-1, 100, "call"), opt(2, 100, "call", JAN)], "Custom, 2 legs"),
        # A put and a call of one side.
        (0, [opt(-1, 100, "put"), opt(-1, 100, "call")], "Short straddle"),
        (0, [opt(2, 100, "put"), opt(2, 100, "call")], "Long straddle"),
        (0, [opt(-1, 90, "put"), opt(-1, 110, "call")], "Short strangle"),
        (0, [opt(1, 90, "put"), opt(1, 110, "call")], "Long strangle"),
        (0, [opt(-1, 90, "put"), opt(-2, 110, "call")], "Custom, 2 legs"),
        (0, [opt(-1, 90, "put"), opt(-1, 110, "call", JAN)], "Custom, 2 legs"),
        (0, [opt(1, 90, "put"), opt(-1, 110, "call")], "Custom, 2 legs"),
        # Three and four legs.
        (0, [opt(1, 95, "call"), opt(-2, 100, "call"), opt(1, 105, "call")], "Butterfly"),
        (0, [opt(-1, 95, "put"), opt(2, 100, "put"), opt(-1, 105, "put")], "Butterfly"),
        (0, [opt(1, 95, "call"), opt(-3, 100, "call"), opt(2, 105, "call")], "Custom, 3 legs"),
        (0, [opt(-1, 90, "put"), opt(-1, 105, "call"), opt(1, 110, "call")], "Custom, 3 legs"),
        (
            0,
            [opt(1, 85, "put"), opt(-1, 90, "put"), opt(-1, 110, "call"), opt(1, 115, "call")],
            "Iron condor",
        ),
        (
            0,
            [opt(2, 95, "put"), opt(-2, 100, "put"), opt(-2, 100, "call"), opt(2, 105, "call")],
            "Iron butterfly",
        ),
        (
            0,  # the long one has no name here
            [opt(-1, 85, "put"), opt(1, 90, "put"), opt(1, 110, "call"), opt(-1, 115, "call")],
            "Custom, 4 legs",
        ),
        (
            0,  # the short strikes cross
            [opt(1, 85, "put"), opt(-1, 100, "put"), opt(-1, 95, "call"), opt(1, 115, "call")],
            "Custom, 4 legs",
        ),
        (
            0,
            [opt(1, 85, "put"), opt(-2, 90, "put"), opt(-1, 110, "call"), opt(1, 115, "call")],
            "Custom, 4 legs",
        ),
        # Shares cover options 100 a contract; extra shares change nothing, fewer do.
        (100, [opt(-1, 105, "call")], "Covered call"),
        (150, [opt(-1, 105, "call")], "Covered call"),
        (200, [opt(-2, 105, "call")], "Covered call"),
        (50, [opt(-1, 105, "call")], "Custom, 2 legs"),
        (199, [opt(-2, 105, "call")], "Custom, 2 legs"),
        (100, [opt(1, 105, "call")], "Custom, 2 legs"),
        (100, [opt(1, 95, "put")], "Protective put"),
        (130, [opt(1, 95, "put")], "Protective put"),
        (50, [opt(1, 95, "put")], "Custom, 2 legs"),
        (100, [opt(-1, 95, "put")], "Custom, 2 legs"),
        (100, [opt(1, 95, "put"), opt(-1, 105, "call")], "Collar"),
        (250, [opt(2, 95, "put"), opt(-2, 105, "call")], "Collar"),
        (100, [opt(2, 95, "put"), opt(-2, 105, "call")], "Custom, 3 legs"),
        (100, [opt(1, 95, "put"), opt(-2, 105, "call")], "Custom, 3 legs"),
        (100, [opt(-1, 95, "put"), opt(1, 105, "call")], "Custom, 3 legs"),
        (100, [opt(1, 95, "put"), opt(-1, 105, "call", JAN)], "Custom, 3 legs"),
        (-100, [opt(-1, 95, "put")], "Custom, 2 legs"),
        (-100, [opt(1, 105, "call")], "Custom, 2 legs"),
        (100, [opt(-1, 95, "put"), opt(1, 90, "put")], "Custom, 3 legs"),
    ],
)
def test_the_name(shares: int, options: list[Option], want: str) -> None:
    assert named(shares, *options) == want


def test_legs_of_one_contract_are_added_up() -> None:
    """A held leg and the leg that closes it cancel; the name is of what is left."""
    position = Position.of(0, [opt(-1, 95, "put"), opt(1, 95, "put"), opt(-1, 90, "put")])
    assert position.options == (opt(-1, 90, "put"),) and name(position) == "Short put"
    twice = Position.of(100, [opt(-1, 105, "call"), opt(-1, 105, "call")])
    assert twice.options == (opt(-2, 105, "call"),) and name(twice) == "Custom, 2 legs"
    assert name(Position.of(0, [opt(1, 95, "put"), opt(-1, 95, "put")])) == "Empty"


def test_a_new_structure_is_a_new_rule() -> None:
    """The list of rules can be extended: a rule put before the others names its structure."""

    def jade_lizard(p: Position) -> str | None:
        rights = [o.right for o in p.options]
        signs = [o.quantity for o in p.options]
        if p.shares or rights != ["put", "call", "call"] or not p.one_expiration:
            return None
        return "Jade lizard" if signs == [-1, -1, 1] else None

    legs = [opt(-1, 90, "put"), opt(-1, 105, "call"), opt(1, 110, "call")]
    assert name(Position.of(0, legs)) == "Custom, 3 legs"
    assert name(Position.of(0, legs), (jade_lizard, *RULES)) == "Jade lizard"
    assert name(Position.of(0, legs[:1]), (jade_lizard, *RULES)) == "Short put"
