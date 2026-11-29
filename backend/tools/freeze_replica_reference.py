"""Freeze outputs of ``tt_replica.py`` for made-up inputs (PRC-03, PRC-12; WP-1.4).

    uv run python -B tools/freeze_replica_reference.py --tt <the tt directory>
                                                        [--out tests/pricing/reference/FILE]

The replica of Tastytrade's POP, P50 and CVaR lives in the owner's ``tt`` directory, beside its
captures, which are market data and cannot be committed. The port of its rules
(``s3t.pricing.tastytrade_replica``) is pinned with this file instead: what the replica itself
computes for inputs that are invented here, round numbers that come from no capture. The inputs
are stored with the outputs, so the file is the reference on its own (GEN-07).

It reads ``tt`` and never writes to it (``-B``: no bytecode files; the module is loaded with
bytecode writing off as well). It records the replica's version, the SHA-256 of its source and
the versions of numpy and scipy. A simulation's numbers depend on numpy's random stream, which
numpy does not promise to keep across versions: after an upgrade that moves them, run this
again and look at what changed. The committed output is
``tests/pricing/reference/tastytrade_replica_<version>.json``, read by
``tests/pricing/test_tastytrade_replica.py``. Run it again for a new version of the replica.
"""

import argparse
import datetime as dt
import hashlib
import importlib.util
import json
import platform
import sys
from pathlib import Path
from typing import Any

import numpy
import scipy

SOURCE = "tt_replica.py"
UTC = dt.UTC
PATHS = 20_000
"""Paths of a frozen simulation: enough to pin every rule, few enough for a quick test."""
SPOT = 500.0

# Instants and days, all invented. New York is five hours behind UTC in winter, four in summer.
TUE = "2026-12-01T15:30:00+00:00"  # a Tuesday, 10:30 New York
AFTER_CLOSE = "2026-12-01T22:00:00+00:00"  # the same day, 17:00 New York
SATURDAY = "2026-12-05T18:00:00+00:00"
MONDAY = "2026-12-14T15:00:00+00:00"
NEAR_CLOSE = "2026-12-15T20:53:00+00:00"  # 15:53 New York on an expiry day
HALF_DAY = "2026-11-27T15:00:00+00:00"  # the day after Thanksgiving closes at 13:00
SUMMER = "2026-06-10T14:00:00+00:00"  # 10:00 New York, daylight time
IN_14 = "2026-12-15"
IN_45 = "2027-01-15"
SAT_EXPIRY = "2026-12-19"  # a Saturday
FAR = "2028-01-21"  # 416 days ahead


def leg(quantity: float, strike: float, option_type: str, iv: float | None = None) -> list[Any]:
    return [quantity, strike, option_type, iv]


PUT = [leg(-1, 470, "P", 0.26)]
CALL = [leg(-1, 530, "C", 0.18)]
STRANGLE = [leg(-1, 470, "P", 0.26), leg(-1, 530, "C", 0.18)]
CONDOR = [
    leg(1, 465, "P", 0.27),
    leg(-1, 470, "P", 0.26),
    leg(-1, 530, "C", 0.18),
    leg(1, 535, "C", 0.175),
]
PUT_SPREAD = [leg(-1, 470, "P", 0.26), leg(1, 465, "P", 0.27)]
CALL_DEBIT = [leg(1, 520, "C", 0.19), leg(-1, 530, "C", 0.18)]
LONG_CALL = [leg(1, 510, "C", 0.2)]
BROKEN_WING = [leg(1, 480, "P", 0.245), leg(-2, 470, "P", 0.26), leg(1, 455, "P", 0.285)]
BUTTERFLY = [leg(1, 480, "P", 0.245), leg(-2, 470, "P", 0.26), leg(1, 460, "P", 0.275)]
LIZARD = [leg(-1, 470, "P", 0.26), leg(-1, 525, "C", 0.185), leg(1, 530, "C", 0.18)]
TWO_PUTS = [leg(-2, 470, "P", 0.26)]
FAR_PUT = [leg(-1, 400, "P", 0.3)]
NOTHING = [leg(1, 500, "C", 0.2), leg(-1, 500, "C", 0.2)]


def _pop(
    name: str, legs: list[Any], limit: float, iv: float, now: str, expiry: str, **more: Any
) -> dict[str, Any]:
    case = {"name": name, "legs": legs, "limit": limit, "expiry_iv": iv, "now": now}
    return {**case, "expiry": expiry, **more}


def _sim(
    name: str, legs: list[Any], limit: float, index: float, now: str, expiry: str, **more: Any
) -> dict[str, Any]:
    case = {"name": name, "legs": legs, "limit": limit, "iv_index": index, "now": now}
    return {**case, "expiry": expiry, **more}


POP_CASES: list[dict[str, Any]] = [
    _pop("short put", PUT, 3.5, 0.22, TUE, IN_14),
    _pop("short call", CALL, 2.75, 0.22, TUE, IN_14),
    _pop("strangle", STRANGLE, 6.25, 0.22, TUE, IN_14),
    _pop("iron condor", CONDOR, 1.6, 0.2, TUE, IN_45),
    _pop("put credit spread", PUT_SPREAD, 1.2, 0.2, TUE, IN_45),
    _pop("call debit spread", CALL_DEBIT, -3.1, 0.2, TUE, IN_45),
    _pop("long call", LONG_CALL, -6.0, 0.2, TUE, IN_45),
    _pop("broken-wing butterfly", BROKEN_WING, 0.9, 0.2, TUE, IN_45),
    _pop("put butterfly, a debit", BUTTERFLY, -1.4, 0.2, TUE, IN_45),
    _pop("jade lizard", LIZARD, 5.4, 0.2, TUE, IN_45),
    _pop("a spread that cannot lose", PUT_SPREAD, 5.5, 0.2, TUE, IN_45),
    _pop("a spread that cannot win", PUT_SPREAD, -0.5, 0.2, TUE, IN_45),
    _pop("two puts", TWO_PUTS, 7.0, 0.22, TUE, IN_14),
    _pop("the limit far above the mid", PUT, 11.5, 0.22, TUE, IN_14),
    _pop("far from the money", FAR_PUT, 0.2, 0.22, TUE, IN_14),
    _pop("a half day, same day", [leg(-1, 498, "P")], 0.4, 0.16, HALF_DAY, "2026-11-27"),
    _pop("seven minutes before the close", [leg(-1, 499, "P")], 0.15, 0.3, NEAR_CLOSE, IN_14),
    _pop("at a weekend", PUT, 3.5, 0.22, SATURDAY, IN_14),
    _pop("after the close", PUT, 3.5, 0.22, AFTER_CLOSE, IN_14),
    _pop("more than a year", PUT, 30.0, 0.24, TUE, FAR),
    _pop("another rate", STRANGLE, 6.25, 0.22, TUE, IN_14, rate=0.04),
    _pop("summer time", STRANGLE, 4.0, 0.18, SUMMER, "2026-06-19"),
    _pop("another price of the underlying", STRANGLE, 6.25, 0.22, TUE, IN_14, spot=512.5),
]

ONE_DAY = [leg(-1, 495, "P", 0.3)]
SIM_CASES: list[dict[str, Any]] = [
    _sim("short put", PUT, 3.5, 0.21, TUE, IN_14),
    _sim("short call", CALL, 2.75, 0.21, TUE, IN_14),
    _sim("strangle", STRANGLE, 6.25, 0.21, TUE, IN_45),
    _sim("iron condor, at its maximum loss", CONDOR, 1.6, 0.21, TUE, IN_45),
    _sim("long call, a debit", LONG_CALL, -6.0, 0.21, TUE, IN_45),
    _sim("call debit spread", CALL_DEBIT, -3.1, 0.21, TUE, IN_45),
    _sim("broken-wing butterfly", BROKEN_WING, 0.9, 0.21, TUE, IN_45),
    _sim("jade lizard", LIZARD, 5.4, 0.21, TUE, IN_45),
    _sim("started at a weekend", PUT, 3.5, 0.21, SATURDAY, IN_14),
    _sim("started after the close", PUT, 3.5, 0.21, AFTER_CLOSE, IN_14),
    _sim("expires today", [leg(-1, 499, "P", 0.3)], 0.15, 0.21, NEAR_CLOSE, IN_14),
    _sim("one day: the expiry-day rule alone", ONE_DAY, 0.6, 0.21, MONDAY, IN_14),
    _sim("expires on a Saturday", PUT, 3.8, 0.21, TUE, SAT_EXPIRY),
    _sim("more than a year", PUT, 30.0, 0.23, TUE, FAR, paths=4_000),
    _sim("five contracts from another start price", PUT, 3.5, 0.21, TUE, IN_14, quantity=5)
    | {"cvar_start": 3.2},
    _sim("another rate and another seed", STRANGLE, 6.25, 0.21, TUE, IN_45, rate=0.04, seed=7),
    _sim("another multiplier", PUT, 3.5, 0.21, TUE, IN_14, multiplier=10),
    _sim("summer time", STRANGLE, 4.0, 0.17, SUMMER, "2026-06-19"),
    _sim("legs that cancel: no reference price", NOTHING, 0.0, 0.21, TUE, IN_14),
    _sim("a high IV index", STRANGLE, 14.0, 0.7, TUE, IN_14),
]


def load(directory: Path) -> Any:
    """The replica as a module, without writing bytecode beside it."""
    sys.dont_write_bytecode = True
    spec = importlib.util.spec_from_file_location("tt_replica", directory / SOURCE)
    if spec is None or spec.loader is None:
        raise SystemExit(f"{directory / SOURCE} cannot be loaded")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # its dataclasses look their module up
    spec.loader.exec_module(module)
    return module


def source_hash(directory: Path) -> str:
    return hashlib.sha256((directory / SOURCE).read_bytes()).hexdigest()


def _legs(replica: Any, case: dict[str, Any]) -> list[Any]:
    return [replica.Leg(q, k, t, iv) for q, k, t, iv in case["legs"]]


def _times(case: dict[str, Any]) -> tuple[dt.datetime, dt.date]:
    return dt.datetime.fromisoformat(case["now"]), dt.date.fromisoformat(case["expiry"])


def pop_of(replica: Any, case: dict[str, Any]) -> float:
    now, expiry = _times(case)
    more = {k: case[k] for k in ("rate",) if k in case}
    spot, iv = case.get("spot", SPOT), case["expiry_iv"]
    return replica.pop(_legs(replica, case), case["limit"], spot, iv, now, expiry, **more)


def simulation_of(replica: Any, case: dict[str, Any]) -> dict[str, Any]:
    now, expiry = _times(case)
    keys = ("rate", "seed", "quantity", "cvar_start", "multiplier")
    more = {k: case[k] for k in keys if k in case}
    sim = replica.simulate(
        _legs(replica, case),
        case["limit"],
        case.get("spot", SPOT),
        case["iv_index"],
        now,
        expiry,
        paths=case.get("paths", PATHS),
        **more,
    )
    return {
        "p50": sim.p50,
        "cvar": sim.cvar,
        "reference": sim.reference,
        "histogram": {str(k): v for k, v in sim.histogram.items()},
        "paths": sim.paths,
    }


def freeze(directory: Path) -> dict[str, Any]:
    replica = load(directory)
    return {
        "meta": {
            "source": f"tt/{SOURCE}",
            "version": replica.__version__,
            "sha256": source_hash(directory),
            "numpy": numpy.__version__,
            "scipy": scipy.__version__,
            "python": platform.python_version(),
            "spot": SPOT,
            "paths": PATHS,
            "note": "Inputs invented in tools/freeze_replica_reference.py; no market data.",
        },
        "pop": [{**case, "pop": pop_of(replica, case)} for case in POP_CASES],
        "simulate": [{**case, "result": simulation_of(replica, case)} for case in SIM_CASES],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Freeze outputs of tt_replica.py.")
    parser.add_argument("--tt", type=Path, required=True, help="the directory of tt_replica.py")
    parser.add_argument("--out", type=Path, help="default: by the replica's version")
    args = parser.parse_args()
    frozen = freeze(args.tt)
    version = frozen["meta"]["version"].replace(".", "_")
    here = Path(__file__).resolve().parent.parent
    reference = here / "tests" / "pricing" / "reference"
    out = args.out or reference / f"tastytrade_replica_{version}.json"
    out.write_text(json.dumps(frozen, indent=1, allow_nan=False) + "\n", encoding="utf-8")
    print(
        f"replica {frozen['meta']['version']} ({frozen['meta']['sha256'][:12]}): "
        f"{len(frozen['pop'])} POP values and {len(frozen['simulate'])} simulations into {out}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
