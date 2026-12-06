"""The rules that make the reference market a reference (WP-1.4T): its generator imports nothing
of the application, and the frozen file is that generator's."""

import ast
import hashlib
import sys
from pathlib import Path

import pytest

from .conftest import (
    CHAIN,
    DOLLAR_READING,
    GRID_READING,
    LAGS,
    MARKET,
    PERCENT_READING,
    READING,
    REFERENCE,
    TICKETS,
    between,
    exact,
)

pytestmark = pytest.mark.reference

GENERATOR = Path(__file__).resolve().parents[2] / "tools" / "reference_market.py"
ALLOWED = {"mpmath"} | set(sys.stdlib_module_names)
"""The standard library and mpmath. Not numpy and not scipy either: the application computes
with them."""


def foreign(source: str) -> list[str]:
    """The modules a source imports that are neither the standard library nor mpmath, and every
    way of importing by a name that is made at run time."""
    found: list[str] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            found += [a.name for a in node.names if a.name.split(".")[0] not in ALLOWED]
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            if node.level or module.split(".")[0] not in ALLOWED:
                found.append("." * node.level + module)
        elif isinstance(node, ast.Call):
            name = node.func.attr if isinstance(node.func, ast.Attribute) else None
            name = node.func.id if isinstance(node.func, ast.Name) else name
            if name in ("__import__", "import_module", "exec", "eval", "spec_from_file_location"):
                found.append(f"{name}()")
    return found


def test_the_generator_imports_nothing_of_the_application() -> None:
    assert foreign(GENERATOR.read_text(encoding="utf-8")) == []


@pytest.mark.parametrize(
    "source",
    [
        "import s3t",
        "from s3t.pricing import black_price",
        "import s3t.pricing.black76 as b",
        "import numpy",
        "from scipy.stats import norm",
        "from . import conftest",
        "import importlib\nimportlib.import_module('s3t')",
        "__import__('s3t')",
        "exec('import s3t')",
    ],
)
def test_the_check_catches(source: str) -> None:
    assert foreign(source) != []


def test_the_check_lets_the_generators_own_imports_through() -> None:
    assert foreign("import json\nimport mpmath\nfrom datetime import date\n") == []


def test_the_frozen_file_is_of_this_generator() -> None:
    """A change of the generator without a new run fails here: the numbers would be another
    generator's."""
    assert REFERENCE["meta"]["sha256"] == hashlib.sha256(GENERATOR.read_bytes()).hexdigest(), (
        "run tools/reference_market.py again, and look at what changed"
    )


def test_no_number_of_the_market_is_market_data() -> None:
    """GEN-07. The names are made up, and the note says so."""
    assert set(MARKET["underlyings"]) == {"RFX", "RFS"}
    assert "No market data" in REFERENCE["meta"]["note"]


def test_a_curve_through_the_frozen_instants_gives_the_instant_between() -> None:
    """A value at a known instant is read from the parabola through the three frozen instants
    (``conftest.exact``). The generator gives every value of a row once more, at an instant
    between: the parabola is off by less than ``READING`` of the value there (2.7e-11 at most,
    on a theta near zero). That is the share of a row's tolerance that the reading in time
    takes."""
    between, worst = MARKET["between_s"], 0.0
    for expiration in CHAIN.values():
        for row in expiration["rows"]:
            for right in ("call", "put"):
                for name, pair in row[right]["between"].items():
                    for side in (0, 1):
                        read = exact(row[right][name], between, float(side))
                        worst = max(worst, abs(read - pair[side]) / abs(pair[side]))
        for side in (0, 1):
            read = exact(expiration["forward"], between, float(side))
            want = expiration["forward_between"][side]
            worst = max(worst, abs(read - want) / want)
    assert worst < READING, worst


def test_a_reading_between_four_corners_gives_the_middle() -> None:
    """A value that hangs on two instants is read between four frozen corners, straight in each
    (``conftest.between``). The generator gives the grids and the numbers of the fitted smile
    once more with both instants in the middle, where a straight reading is furthest off."""
    grids, percent, dollars = 0.0, 0.0, 0.0
    for name in ("T1", "T4", "T5"):
        grid = TICKETS[name]["grid"]
        read = between(grid["corners"], 300.0, 300.0, (0.0, 600.0))
        grids = max(
            grids,
            max(
                abs(a - b)
                for row, want in zip(read, grid["centre"], strict=True)
                for a, b in zip(row, want, strict=True)
            ),
        )
    for name in ("T1", "T4", "T6"):
        implied = TICKETS[name]["implied"]
        for key, want in implied["centre"].items():
            off = abs(between(implied["corners"][key], 300.0, 300.0, LAGS) - want)
            if key.startswith(("expected_pl", "cvar")):
                dollars = max(dollars, off)
            elif not key.startswith("level"):
                percent = max(percent, off)
    assert grids < GRID_READING and percent < PERCENT_READING and dollars < DOLLAR_READING, (
        grids,
        percent,
        dollars,
    )
