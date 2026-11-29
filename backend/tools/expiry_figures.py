"""The application's payoff figures at expiry, for structures with typed entry prices (WB-11;
WP-1.3R, part 3: the first comparison with OptionStrat).

    uv run python tools/expiry_figures.py [FILE] [--markdown | --json]

FILE is a list of structures in TOML; without it, ``docs/acceptance/r1_structures.toml``. Each
structure is of one underlying and one expiration, and each leg has the entry price that was
typed: nothing here is a quote. The tool prints, per structure, what the application says of it:
its name, its net price, the maximum profit and loss with "unlimited" where it is so, and the
breakevens. The same legs and prices are typed into OptionStrat and the figures are compared
(``docs/acceptance/R1.md``).

What it runs is the function the ticket service calls for these figures,
:func:`s3t.pricing.payoff.payoff`, and the name is :func:`s3t.analysis.strategy.name`. It is not the
service's path from a stored ticket to that function; the service's tests hold that. It needs no
broker, no market and no configuration: with one expiration every leg is worth its intrinsic value
at the expiry, so no IV, no forward and no price of the underlying is read.

``--json`` gives the structures and the figures as data, for the tool that reads OptionStrat's
(``frontend/tools/optionstrat.ts``): the inputs are stated once, in the file.

A structure with two expirations is refused. Its figures at the first expiry are the model's
value of the later leg, which comes from quotes: that comparison waits for a trading day
(WP-1.9).
"""

import argparse
import json
import math
import sys
import tomllib
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np

from s3t.analysis.strategy import Option, Position
from s3t.analysis.strategy import name as strategy_name
from s3t.pricing.payoff import Carry, Legs, Payoff, payoff

DEFAULT = Path(__file__).resolve().parents[2] / "docs" / "acceptance" / "r1_structures.toml"
CONTRACT = 100.0
"""Shares per option contract of a stock or an ETF."""


class Unreadable(Exception):
    """The file does not say what a structure of this tool is."""


@dataclass(frozen=True)
class Leg:
    quantity: int
    """Signed: contracts of an option, shares of stock."""
    price: float
    """The entry, per share."""
    right: str | None = None
    """``call`` or ``put``; None for shares."""
    strike: float = math.nan

    @property
    def stock(self) -> bool:
        return self.right is None

    @property
    def text(self) -> str:
        if self.stock:
            return f"{self.quantity:+d} shares @ {self.price:.2f}"
        return f"{self.quantity:+d} {self.right} {self.strike:g} @ {self.price:.2f}"


@dataclass(frozen=True)
class Structure:
    name: str
    underlying: str
    expiration: date
    legs: tuple[Leg, ...]


@dataclass(frozen=True)
class Figures:
    structure: Structure
    known_as: str
    """The name the application gives the legs."""
    net: float
    """Dollars paid for the structure; negative for a credit."""
    payoff: Payoff


def _leg(where: str, raw: dict[str, Any], expiration: date) -> Leg:
    own = raw.get("expiration", expiration)
    if own != expiration:
        raise Unreadable(
            f"{where}: a leg of another expiration ({own}). The figures of such a structure at "
            "its first expiry are the model's and come from quotes; they are not compared here"
        )
    known = {"contracts", "shares", "right", "strike", "price", "expiration"}
    if set(raw) - known:
        raise Unreadable(f"{where}: unknown {sorted(set(raw) - known)}")
    price = raw.get("price")
    if isinstance(price, bool) or not isinstance(price, int | float) or price < 0:
        raise Unreadable(f"{where}: a leg has a price, per share, not below zero")
    if ("shares" in raw) == ("contracts" in raw):
        raise Unreadable(f"{where}: a leg is shares or contracts")
    quantity = raw.get("shares", raw.get("contracts"))
    if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity == 0:
        raise Unreadable(f"{where}: a quantity is a whole number, signed, not zero")
    if "shares" in raw:
        if "right" in raw or "strike" in raw:
            raise Unreadable(f"{where}: shares have no right and no strike")
        return Leg(quantity, float(price))
    right, strike = raw.get("right"), raw.get("strike")
    if right not in ("call", "put"):
        raise Unreadable(f"{where}: the right is call or put")
    if isinstance(strike, bool) or not isinstance(strike, int | float) or strike <= 0:
        raise Unreadable(f"{where}: an option has a strike above zero")
    return Leg(quantity, float(price), right, float(strike))


def read(text: str) -> list[Structure]:
    """The structures of a file. Raises :class:`Unreadable` with the reason."""
    try:
        document = tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        raise Unreadable(f"not TOML: {e}") from None
    found: list[Structure] = []
    for i, raw in enumerate(document.get("structure", []), 1):
        name = str(raw.get("name", f"structure {i}"))
        underlying = raw.get("underlying", document.get("underlying"))
        expiration = raw.get("expiration", document.get("expiration"))
        if not isinstance(underlying, str) or not underlying:
            raise Unreadable(f"{name}: no underlying")
        if isinstance(expiration, str):
            try:
                expiration = date.fromisoformat(expiration)
            except ValueError:
                expiration = None
        if not isinstance(expiration, date):
            raise Unreadable(f"{name}: the expiration is a date, 2026-12-18")
        legs = tuple(
            _leg(f"{name}, leg {n}", leg, expiration)
            for n, leg in enumerate(raw.get("legs", []), 1)
        )
        if not legs:
            raise Unreadable(f"{name}: no legs")
        found.append(Structure(name, underlying, expiration, legs))
    if not found:
        raise Unreadable("no structure: a file has [[structure]] tables")
    return found


def figures(structure: Structure) -> Figures:
    """What the application says of a structure at its expiry."""
    legs = structure.legs
    n = len(legs)
    stock = np.array([leg.stock for leg in legs], dtype=bool)
    multiplier = np.where(stock, 1.0, CONTRACT)
    quantity = np.array([leg.quantity for leg in legs], dtype=float)
    entry = np.array([leg.price for leg in legs], dtype=float)
    made = Legs(
        quantity=quantity,
        multiplier=multiplier,
        stock=stock,
        strike=np.array([leg.strike for leg in legs], dtype=float),
        is_call=np.array([leg.right == "call" for leg in legs], dtype=bool),
        sigma=np.full(n, math.nan),
        entry=entry,
    )
    # One expiration: every option settles at the horizon, so nothing of the market is read.
    # The time is any time, the same for every leg.
    carry = Carry(
        spot=math.nan,
        tau=np.full(n, 30 / 365),
        df=np.full(n, math.nan),
        forward=np.full(n, math.nan),
        proportional=np.zeros(n, dtype=bool),
    )
    with np.errstate(all="ignore"):
        result = payoff(made, carry)
    if not result.exact:
        raise AssertionError(f"{structure.name}: the figures are not those of one expiration")
    key = f"{structure.underlying}:{structure.expiration.isoformat()}"
    options = [
        Option(key, structure.expiration, leg.strike, "call" if leg.right == "call" else "put",
               leg.quantity)
        for leg in legs
        if not leg.stock
    ]  # fmt: skip
    shares = sum(leg.quantity for leg in legs if leg.stock)
    return Figures(
        structure=structure,
        known_as=strategy_name(Position.of(shares, options)),
        net=float(np.sum(quantity * multiplier * entry)),
        payoff=result,
    )


def dollars(amount: float) -> str:
    """Dollars to the cent, with the sign; an amount without end is "unlimited"."""
    if math.isinf(amount):
        return "unlimited"
    return f"{amount:,.2f}"


def net_text(net: float) -> str:
    if net == 0:
        return "even"
    return f"{'debit' if net > 0 else 'credit'} {abs(net):,.2f}"


def breakevens_text(result: Payoff) -> str:
    return ", ".join(f"{price:.2f}" for price in result.breakevens) or "none"


def as_text(all_figures: list[Figures]) -> str:
    lines: list[str] = []
    for i, f in enumerate(all_figures, 1):
        s, p = f.structure, f.payoff
        lines += [
            f"{i}. {s.name}   ({s.underlying}, {s.expiration.isoformat()};"
            f" the application names it: {f.known_as})",
            *(f"     {leg.text}" for leg in s.legs),
            f"     net {net_text(f.net)}",
            f"     maximum profit {dollars(p.max_profit)}   maximum loss {dollars(p.max_loss)}"
            f"   breakevens {breakevens_text(p)}",
            f"     at a price of zero {dollars(p.at_zero)}",
            "",
        ]
    lines.append("Dollars for the whole structure; prices per share. At expiry, without fees.")
    return "\n".join(lines)


def as_markdown(all_figures: list[Figures]) -> str:
    lines = [
        "| # | Structure | Legs | Net | Maximum profit | Maximum loss | Breakevens |",
        "|---|---|---|---|---|---|---|",
    ]
    for i, f in enumerate(all_figures, 1):
        s, p = f.structure, f.payoff
        legs = "; ".join(leg.text for leg in s.legs)
        lines.append(
            f"| {i} | {s.name} | {legs} | {net_text(f.net)} | {dollars(p.max_profit)} |"
            f" {dollars(p.max_loss)} | {breakevens_text(p)} |"
        )
    return "\n".join(lines)


def as_json(all_figures: list[Figures]) -> str:
    """The structures and the figures as data. A figure without end is null, with its flag set:
    JSON has no infinity."""

    def amount(value: float) -> float | None:
        return None if math.isinf(value) else round(value, 2)

    made = [
        {
            "name": f.structure.name,
            "known_as": f.known_as,
            "underlying": f.structure.underlying,
            "expiration": f.structure.expiration.isoformat(),
            "legs": [
                {
                    "quantity": leg.quantity,
                    "price": leg.price,
                    "right": leg.right,
                    "strike": None if leg.stock else leg.strike,
                }
                for leg in f.structure.legs
            ],
            "net": round(f.net, 2),
            "max_profit": amount(f.payoff.max_profit),
            "max_loss": amount(f.payoff.max_loss),
            "profit_unlimited": f.payoff.profit_unlimited,
            "loss_unlimited": f.payoff.loss_unlimited,
            "breakevens": [round(price, 2) for price in f.payoff.breakevens],
        }
        for f in all_figures
    ]
    return json.dumps(made, indent=2)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="The application's payoff figures at expiry for structures with typed prices."
    )
    parser.add_argument("file", nargs="?", type=Path, default=DEFAULT)
    form = parser.add_mutually_exclusive_group()
    form.add_argument("--markdown", action="store_true", help="a table for the acceptance record")
    form.add_argument("--json", action="store_true", help="data, for frontend/tools/optionstrat.ts")
    args = parser.parse_args()
    try:
        structures = read(args.file.read_text(encoding="utf-8"))
    except (OSError, Unreadable) as e:
        print(f"{args.file}: {e}", file=sys.stderr)
        return 2
    made = [figures(structure) for structure in structures]
    print(as_json(made) if args.json else as_markdown(made) if args.markdown else as_text(made))
    return 0


if __name__ == "__main__":
    sys.exit(main())
