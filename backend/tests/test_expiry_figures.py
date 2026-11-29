"""The tool of the first comparison with OptionStrat (tools/expiry_figures.py; WB-11, WP-1.3R
part 3): its figures against figures worked out by hand, and what it refuses."""

import json
import math
from pathlib import Path

import pytest

from expiry_figures import (
    DEFAULT,
    Unreadable,
    as_json,
    as_markdown,
    as_text,
    breakevens_text,
    dollars,
    figures,
    net_text,
    read,
)

CENT = 1e-9

HEAD = 'underlying = "SPY"\nexpiration = "2026-12-18"\n'


def one(legs: str, head: str = HEAD) -> str:
    return f'{head}[[structure]]\nname = "x"\nlegs = [\n{legs}\n]\n'


def test_an_iron_condor_by_hand() -> None:
    """Credit 2.35 + 2.05 - 1.45 - 1.10 = 1.85 a share. Wings 10 wide: the loss is 8.15 a share."""
    [structure] = read(
        one(
            """
            { contracts = 1, right = "put", strike = 700, price = 1.45 },
            { contracts = -1, right = "put", strike = 710, price = 2.35 },
            { contracts = -1, right = "call", strike = 770, price = 2.05 },
            { contracts = 1, right = "call", strike = 780, price = 1.10 },
            """
        )
    )
    f = figures(structure)
    assert f.known_as == "Iron condor"
    assert f.net == pytest.approx(-185.0, abs=CENT)
    assert f.payoff.max_profit == pytest.approx(185.0, abs=CENT)
    assert f.payoff.max_loss == pytest.approx(-815.0, abs=CENT)
    assert f.payoff.breakevens == pytest.approx((708.15, 771.85), abs=CENT)
    assert not f.payoff.profit_unlimited and not f.payoff.loss_unlimited
    assert net_text(f.net) == "credit 185.00"
    assert breakevens_text(f.payoff) == "708.15, 771.85"


def test_a_covered_call_by_hand() -> None:
    """Shares at 741.37 less the call's 4.20: 737.17 a share is at risk, down to a price of
    zero. Above 760 the shares are called: 760 - 737.17 = 22.83 a share."""
    [structure] = read(
        one(
            """
            { shares = 100, price = 741.37 },
            { contracts = -1, right = "call", strike = 760, price = 4.20 },
            """
        )
    )
    f = figures(structure)
    assert f.known_as == "Covered call"
    assert f.net == pytest.approx(73_717.0, abs=1e-6)
    assert f.payoff.max_profit == pytest.approx(2_283.0, abs=1e-6)
    assert f.payoff.max_loss == pytest.approx(-73_717.0, abs=1e-6)
    assert f.payoff.breakevens == pytest.approx((737.17,), abs=1e-6)
    assert not f.payoff.loss_unlimited  # towards a price of zero nothing is unlimited


def test_what_has_no_end_is_said_so_and_two_lots_count_twice() -> None:
    [call, strangle, spread] = read(
        HEAD
        + """
        [[structure]]
        name = "Long call"
        legs = [{ contracts = 1, right = "call", strike = 740, price = 12.50 }]
        [[structure]]
        name = "Short strangle"
        legs = [
          { contracts = -1, right = "put", strike = 710, price = 2.35 },
          { contracts = -1, right = "call", strike = 770, price = 2.05 },
        ]
        [[structure]]
        name = "Put credit spread, 2 lots"
        legs = [
          { contracts = -2, right = "put", strike = 720, price = 4.10 },
          { contracts = 2, right = "put", strike = 710, price = 2.35 },
        ]
        """
    )
    long_call = figures(call).payoff
    assert long_call.profit_unlimited and math.isinf(long_call.max_profit)
    assert long_call.max_loss == pytest.approx(-1_250.0, abs=CENT)
    assert long_call.breakevens == pytest.approx((752.50,), abs=CENT)
    short = figures(strangle).payoff
    assert short.loss_unlimited and short.max_profit == pytest.approx(440.0, abs=CENT)
    assert short.breakevens == pytest.approx((705.60, 774.40), abs=CENT)
    assert dollars(short.max_loss) == "unlimited" and dollars(short.max_profit) == "440.00"
    two = figures(spread)
    assert two.known_as == "Put credit spread"
    assert two.payoff.max_profit == pytest.approx(350.0, abs=CENT)  # 1.75 a share, 200 shares
    assert two.payoff.max_loss == pytest.approx(-1_650.0, abs=CENT)
    assert two.payoff.breakevens == pytest.approx((718.25,), abs=CENT)


def test_a_structure_of_two_expirations_is_refused_with_the_reason() -> None:
    calendar = one(
        """
        { contracts = -1, right = "call", strike = 740, price = 12.50 },
        { contracts = 1, right = "call", strike = 740, price = 21.00, expiration = "2027-01-15" },
        """
    )
    with pytest.raises(Unreadable, match="another expiration.*the model's.*quotes"):
        read(calendar)


@pytest.mark.parametrize(
    ("legs", "why"),
    [
        ('{ contracts = 1, right = "call", strike = 740 }', "has a price"),
        ('{ contracts = 1, right = "call", strike = 740, price = -1 }', "has a price"),
        ('{ contracts = 0, right = "call", strike = 740, price = 1 }', "not zero"),
        ('{ contracts = 1.5, right = "call", strike = 740, price = 1 }', "whole number"),
        ('{ contracts = 1, right = "both", strike = 740, price = 1 }', "call or put"),
        ('{ contracts = 1, right = "call", price = 1 }', "a strike"),
        ("{ contracts = 1, shares = 100, price = 1 }", "shares or contracts"),
        ("{ price = 1 }", "shares or contracts"),
        ('{ shares = 100, right = "call", price = 1 }', "no right"),
        ('{ contracts = 1, right = "call", strike = 740, price = 1, iv = 0.2 }', "unknown"),
        ("", "no legs"),
    ],
)
def test_what_is_no_leg_is_refused(legs: str, why: str) -> None:
    with pytest.raises(Unreadable, match=why):
        read(one(legs))


def test_what_is_no_file_of_structures_is_refused() -> None:
    for text, why in [
        ("legs = [", "not TOML"),
        (HEAD, "no structure"),
        (one("{ shares = 1, price = 1 }", head='expiration = "2026-12-18"\n'), "no underlying"),
        (one("{ shares = 1, price = 1 }", head='underlying = "SPY"\n'), "a date"),
        (
            one("{ shares = 1, price = 1 }", head='underlying = "SPY"\nexpiration = "soon"\n'),
            "a date",
        ),
    ]:
        with pytest.raises(Unreadable, match=why):
            read(text)


def test_the_list_of_the_first_comparison() -> None:
    """The file that the acceptance record names: eight structures of one expiration, and the
    application knows each by a name."""
    assert DEFAULT == Path(__file__).resolve().parents[2] / "docs/acceptance/r1_structures.toml"
    structures = read(DEFAULT.read_text(encoding="utf-8"))
    made = [figures(structure) for structure in structures]
    assert [f.known_as for f in made] == [
        "Long call",
        "Put credit spread",
        "Call debit spread",
        "Long straddle",
        "Short strangle",
        "Iron condor",
        "Butterfly",
        "Covered call",
    ]
    assert all(f.payoff.exact for f in made)
    assert {s.underlying for s in structures} == {"SPY"}
    assert len({s.expiration for s in structures}) == 1
    text, table = as_text(made), as_markdown(made)
    assert "6. Iron condor" in text and "maximum profit 185.00   maximum loss -815.00" in text
    assert "| 6 | Iron condor |" in table and "| 708.15, 771.85 |" in table
    assert len(table.splitlines()) == 2 + len(made)


def test_the_figures_as_data_for_the_tool_that_reads_optionstrat() -> None:
    """What has no end is null with its flag: JSON has no infinity. Shares have no right."""
    structures = read(DEFAULT.read_text(encoding="utf-8"))
    data = json.loads(as_json([figures(structure) for structure in structures]))
    assert [d["name"] for d in data][:2] == ["Long call", "Put credit spread, 2 lots"]
    call, spread, strangle, covered = data[0], data[1], data[4], data[7]
    assert call["max_profit"] is None and call["profit_unlimited"] and not call["loss_unlimited"]
    assert (call["max_loss"], call["breakevens"], call["net"]) == (-1250.0, [752.5], 1250.0)
    assert call["legs"] == [{"quantity": 1, "price": 12.5, "right": "call", "strike": 740.0}]
    assert (call["underlying"], call["expiration"]) == ("SPY", "2026-12-18")
    assert [leg["quantity"] for leg in spread["legs"]] == [-2, 2]
    assert strangle["max_loss"] is None and strangle["loss_unlimited"]
    assert strangle["breakevens"] == [705.6, 774.4]
    assert covered["legs"][0] == {"quantity": 100, "price": 741.37, "right": None, "strike": None}
    assert (covered["max_profit"], covered["max_loss"]) == (2283.0, -73717.0)
