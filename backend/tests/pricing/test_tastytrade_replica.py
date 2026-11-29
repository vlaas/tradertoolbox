"""The port of the replica of Tastytrade's POP, P50 and CVaR (PRC-12; WP-1.4, part 1).

Three layers, as the replica's own test has them:

1. **Frozen.** ``reference/tastytrade_replica_0_1.json`` holds what ``tt_replica.py`` itself
   computed for inputs invented in ``tools/freeze_replica_reference.py``. The port gives the
   same numbers. A simulation's numbers hang on numpy's random stream; the file names the
   versions it was made with. Seen equal on 2026-11-29, numpy 2.5.4 and scipy 1.18.1, macOS.
2. **Closed form and consistency,** the checks of ``tt/tests/test_replica.py``, layer 1, with
   invented inputs.
3. **Against ``tt``,** where its directory is there (marked ``captures``, skipped visibly where
   it is not): the port equals ``tt_replica.py`` on the frozen inputs and on the inputs of every
   capture, the version and the source are the ported ones, and the fit to what the platform
   showed holds the thresholds of the replica's own test (PRB-02, PRB-03). The captures are
   market data: they are read where they lie and nothing of them is kept.
"""

import csv
import datetime as dt
import json
import math
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

import freeze_replica_reference as freezer
from s3t.pricing import tastytrade_replica as port
from s3t.pricing.tastytrade_replica import Leg

NY = ZoneInfo("America/New_York")
UTC = dt.UTC
REF = json.loads((Path(__file__).parent / "reference" / "tastytrade_replica_0_1.json").read_text())
SPOT = REF["meta"]["spot"]
TIGHT = 1e-9


def legs_of(case: dict[str, Any]) -> list[Leg]:
    return [Leg(q, k, t, iv) for q, k, t, iv in case["legs"]]


def times(case: dict[str, Any]) -> tuple[dt.datetime, dt.date]:
    return dt.datetime.fromisoformat(case["now"]), dt.date.fromisoformat(case["expiry"])


def pop_of(case: dict[str, Any]) -> float:
    now, expiry = times(case)
    more = {k: case[k] for k in ("rate",) if k in case}
    spot, iv = case.get("spot", SPOT), case["expiry_iv"]
    return port.pop(legs_of(case), case["limit"], spot, iv, now, expiry, zone=NY, **more)


def simulation_of(case: dict[str, Any], **changed: Any) -> port.Simulation:
    now, expiry = times(case)
    keys = ("rate", "seed", "quantity", "cvar_start", "multiplier")
    more = {k: case[k] for k in keys if k in case} | changed
    more.setdefault("paths", case.get("paths", REF["meta"]["paths"]))
    spot, index = case.get("spot", SPOT), case["iv_index"]
    return port.simulate(legs_of(case), case["limit"], spot, index, now, expiry, zone=NY, **more)


def close(a: float | None, b: float | None, tolerance: float = TIGHT) -> bool:
    if a is None or b is None:
        return a is b
    return math.isclose(a, b, rel_tol=tolerance, abs_tol=tolerance)


# ---------------------------------------------------------------------- 1. the frozen outputs


def test_the_port_is_of_the_frozen_version() -> None:
    assert port.VERSION == REF["meta"]["version"] == "0.1"
    assert port.SOURCE_SHA256 == REF["meta"]["sha256"]
    assert port.MODEL == "tastytrade_replica"
    assert len(REF["pop"]) >= 20 and len(REF["simulate"]) >= 15


@pytest.mark.reference
@pytest.mark.parametrize("case", REF["pop"], ids=lambda c: c["name"])
def test_pop_is_the_replicas(case: dict[str, Any]) -> None:
    assert close(pop_of(case), case["pop"]), (pop_of(case), case["pop"])


@pytest.mark.reference
@pytest.mark.parametrize("case", REF["simulate"], ids=lambda c: c["name"])
def test_the_simulation_is_the_replicas(case: dict[str, Any]) -> None:
    sim, frozen = simulation_of(case), case["result"]
    assert close(sim.p50, frozen["p50"]), (sim.p50, frozen["p50"])
    assert close(sim.cvar, frozen["cvar"]), (sim.cvar, frozen["cvar"])
    assert close(sim.reference, frozen["reference"])
    assert sim.paths == frozen["paths"]
    assert {str(k): v for k, v in sim.histogram.items()}.keys() == frozen["histogram"].keys()
    for label, value in sim.histogram.items():
        assert close(value, frozen["histogram"][str(label)]), label


def test_the_platforms_clock_runs_to_16_new_york_on_a_half_day() -> None:
    """The review of 2026-11-28: the replica counts to 16:00 New York on the wall clock, also
    on a half day. The application's settlement rule (13:00 on an early close) is not its
    clock. The day after Thanksgiving 2026 closes at 13:00; at 10:00 the platform still counts
    six hours."""
    case = next(c for c in REF["pop"] if c["name"] == "a half day, same day")
    now, expiry = times(case)
    assert now.astimezone(NY).hour == 10 and expiry == now.astimezone(NY).date()
    strike, limit, iv = case["legs"][0][1], case["limit"], case["expiry_iv"]

    def by_hand(hours: float) -> float:
        t = hours / 24 / 365
        need = strike - limit + 0.01  # the price at which the profit is one cent
        z = (math.log(SPOT / need) + (port.RATE - iv * iv / 2) * t) / (iv * math.sqrt(t))
        return 100 * 0.5 * (1 + math.erf(z / math.sqrt(2)))

    assert pop_of(case) == pytest.approx(by_hand(6.0), abs=1e-6)  # to 16:00
    assert abs(by_hand(6.0) - by_hand(3.0)) > 3.0  # not to the early close at 13:00
    assert pop_of(case) == pytest.approx(case["pop"], abs=TIGHT)


# ---------------------------------------------------------------- 2. closed form, consistency

NOW = dt.datetime(2026, 12, 1, 15, 30, tzinfo=UTC)
EXP = dt.date(2026, 12, 15)
S, IV, LIM, K = 500.0, 0.22, 3.5, 470.0
T = (dt.datetime(2026, 12, 15, 21, 0, tzinfo=UTC) - NOW).total_seconds() / 86400 / 365
PUT = [Leg(-1, K, "P", iv=0.26)]


def phi(x: float) -> float:
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def z(x: float) -> float:
    return (math.log(x / S) - (port.RATE - IV * IV / 2) * T) / (IV * math.sqrt(T))


def pop(legs: list[Leg], limit: float, **more: Any) -> float:
    return port.pop(legs, limit, S, IV, NOW, EXP, zone=NY, **more)


def sim(legs: list[Leg], limit: float, **more: Any) -> port.Simulation:
    more.setdefault("paths", 20_000)
    return port.simulate(legs, limit, S, 0.21, NOW, EXP, zone=NY, **more)


def test_pop_in_closed_form() -> None:
    assert pop(PUT, LIM) == pytest.approx(100 * (1 - phi(z(K - LIM + 0.01))), abs=1e-6)
    call = [Leg(-1, 530, "C")]
    assert pop(call, 2.0) == pytest.approx(100 * phi(z(530 + 2.0 - 0.01)), abs=1e-6)
    strangle = [Leg(-1, K, "P"), Leg(-1, 530, "C")]
    lo, hi = K - 5.5 + 0.01, 530 + 5.5 - 0.01
    assert pop(strangle, 5.5) == pytest.approx(100 * (phi(z(hi)) - phi(z(lo))), abs=1e-6)
    # A long call, a debit: a profit above the strike plus the debit.
    assert pop([Leg(1, 510, "C")], -6.0) == pytest.approx(100 * (1 - phi(z(516.01))), abs=1e-6)
    # A ticket that cannot lose, and one that cannot win.
    spread = [Leg(-1, K, "P"), Leg(1, K - 5, "P")]
    assert pop(spread, 5.5) == pytest.approx(100.0, abs=1e-9) and pop(spread, -0.5) == 0


def test_the_simulation_is_consistent() -> None:
    one = sim(PUT, LIM, seed=1)
    assert one.p50 is not None and one.cvar is not None and one.reference is not None
    assert one.reference > 0 and sum(one.histogram.values()) / 10 == pytest.approx(one.p50)
    assert min(one.histogram) == 2 and max(one.histogram) == 11  # ten weekdays, label 1 = today
    again = sim(PUT, LIM, seed=1)
    assert (again.p50, again.cvar, again.histogram) == (one.p50, one.cvar, one.histogram)
    other = sim(PUT, LIM, seed=2)
    assert other.p50 is not None and other.p50 != one.p50 and abs(other.p50 - one.p50) < 3
    # The quantity scales CVaR; the start price moves it one for one; P50 hangs on neither.
    five = sim(PUT, LIM, seed=1, quantity=5)
    high = sim(PUT, LIM + 8, seed=1)
    at_mid = sim(PUT, LIM + 8, seed=1, cvar_start=LIM)
    assert five.cvar == pytest.approx(5 * one.cvar) and five.p50 == one.p50
    assert high.cvar == pytest.approx(one.cvar + 800) and high.p50 == one.p50
    assert at_mid.cvar == pytest.approx(one.cvar)
    assert port.p50(PUT, LIM, S, 0.21, NOW, EXP, zone=NY, paths=20_000, seed=1) == one.p50
    assert port.cvar(PUT, LIM, S, 0.21, NOW, EXP, zone=NY, paths=20_000, seed=1) == one.cvar


def test_what_the_platform_does_not_show_is_not_computed() -> None:
    """A ticket that expires today has no P50 and no CVaR (PRB-13)."""
    today = sim([Leg(-1, 499, "P", iv=0.3)], 0.2, paths=1000)
    assert today.p50 is not None
    same_day = port.simulate(
        [Leg(-1, 499, "P", iv=0.3)], 0.2, S, 0.21, NOW, NOW.date(), zone=NY, paths=1000
    )
    assert (same_day.p50, same_day.cvar, same_day.reference, same_day.paths) == (None,) * 3 + (0,)


def test_a_narrow_spread_ends_at_its_maximum_loss() -> None:
    spread = sim([Leg(-1, 470, "P", iv=0.26), Leg(1, 469, "P", iv=0.262)], 0.2)
    assert spread.cvar == pytest.approx(-80.0, abs=1e-6)
    long_call = sim([Leg(1, 510, "C", iv=0.2)], -2.0)
    assert long_call.reference is not None and long_call.reference < 0
    assert long_call.cvar == pytest.approx(-200.0, abs=1e-6)


def test_the_rules_are_keywords_with_the_versions_values() -> None:
    """What is likely to move is a parameter and not code (the plan, section 8)."""
    assert (port.RATE, port.PROFIT_MIN, port.TARGET, port.TAIL) == (0.0293, 0.01, 0.5, 0.05)
    plain = sim(PUT, LIM, seed=3)
    same = sim(PUT, LIM, seed=3, rate=port.RATE, target=port.TARGET, tail=port.TAIL)
    assert (same.p50, same.cvar) == (plain.p50, plain.cvar)
    assert plain.p50 is not None and plain.cvar is not None
    easy = sim(PUT, LIM, seed=3, target=0.25)
    wide = sim(PUT, LIM, seed=3, tail=0.2)
    assert easy.p50 is not None and easy.p50 > plain.p50  # a smaller gain is reached more often
    assert wide.cvar is not None and wide.cvar > plain.cvar  # a wider tail is a smaller loss
    assert pop(PUT, LIM, rate=0.10) > pop(PUT, LIM)  # more drift, fewer paths below the put


@pytest.mark.parametrize(
    "bad",
    [
        lambda: port.pop(PUT, LIM, S, IV, NOW.replace(tzinfo=None), EXP, zone=NY),
        lambda: port.simulate([Leg(-1, K, "P")], LIM, S, 0.21, NOW, EXP, zone=NY),
        lambda: port.simulate([Leg(-1, K, "P", iv=0.0)], LIM, S, 0.21, NOW, EXP, zone=NY),
        lambda: port.pop([Leg(-1, K, "X")], LIM, S, IV, NOW, EXP, zone=NY),
        lambda: port.pop([], LIM, S, IV, NOW, EXP, zone=NY),
        lambda: port.pop(PUT, LIM, S, IV, NOW, NOW.date() - dt.timedelta(days=1), zone=NY),
    ],
)
def test_inputs_the_replica_refuses(bad: Any) -> None:
    with pytest.raises(ValueError):
        bad()


# ---------------------------------------------------------------------- properties

quantities = st.sampled_from([-3, -2, -1, 1, 2, 3])
strikes = st.floats(min_value=300.0, max_value=700.0).map(lambda x: round(x * 2) / 2)
rights = st.sampled_from(["P", "C"])
legs_drawn = st.lists(st.builds(Leg, quantities, strikes, rights), min_size=1, max_size=4)
limits = st.floats(min_value=-50.0, max_value=50.0).map(lambda x: round(x, 2))
vols = st.floats(min_value=0.05, max_value=1.5)
days_ahead = st.integers(min_value=0, max_value=800)
minutes = st.integers(min_value=0, max_value=7 * 24 * 60)


def drawn_times(day: int, minute: int) -> tuple[dt.datetime, dt.date]:
    now = dt.datetime(2026, 11, 30, 5, 0, tzinfo=UTC) + dt.timedelta(minutes=minute)
    expiry = now.astimezone(NY).date() + dt.timedelta(days=day)
    return now, expiry


@given(legs_drawn, limits, vols, days_ahead, minutes)
def test_pop_is_a_probability_and_rises_with_the_limit(
    legs: list[Leg], limit: float, vol: float, day: int, minute: int
) -> None:
    now, expiry = drawn_times(day, minute)
    if dt.datetime(expiry.year, expiry.month, expiry.day, 16, tzinfo=NY) <= now:
        return  # past 16:00 on the expiry day: the replica refuses it
    low = port.pop(legs, limit, 500.0, vol, now, expiry, zone=NY)
    high = port.pop(legs, limit + 1.0, 500.0, vol, now, expiry, zone=NY)
    assert -1e-9 <= low <= 100 + 1e-9
    assert high >= low - 1e-9  # a better entry price never lowers the probability of profit


@settings(max_examples=25)
@given(
    st.lists(st.builds(Leg, quantities, strikes, rights, vols), min_size=1, max_size=3),
    limits,
    vols,
    st.integers(min_value=1, max_value=60),
    minutes,
    st.integers(min_value=0, max_value=2**31),
)
def test_a_simulation_is_reproducible_and_bounded(
    legs: list[Leg], limit: float, index: float, day: int, minute: int, seed: int
) -> None:
    now, expiry = drawn_times(day, minute)
    more = {"zone": NY, "paths": 400, "seed": seed}
    one = port.simulate(legs, limit, 500.0, index, now, expiry, **more)
    two = port.simulate(legs, limit, 500.0, index, now, expiry, **more)
    assert (one.p50, one.cvar, one.reference, one.histogram) == (
        two.p50,
        two.cvar,
        two.reference,
        two.histogram,
    )
    if one.p50 is None:
        assert one.cvar is None  # same-day, or legs that cancel
        return
    assert one.cvar is not None and -1e-9 <= one.p50 <= 100 + 1e-9
    assert all(value >= 0 for value in one.histogram.values())
    triple = port.simulate(legs, limit, 500.0, index, now, expiry, quantity=3, **more)
    assert triple.cvar == pytest.approx(3 * one.cvar, rel=1e-9, abs=1e-6)
    moved = port.simulate(legs, limit + 2.0, 500.0, index, now, expiry, **more)
    assert moved.cvar == pytest.approx(one.cvar + 200.0, rel=1e-9, abs=1e-6)
    assert moved.p50 == one.p50  # P50 does not hang on the limit


# ------------------------------------------------------------- 3. against tt, where it is

pytest_captures = pytest.mark.captures


@pytest_captures
def test_the_ported_version_is_the_one_in_tt(tt_dir: Path) -> None:
    """Fails, and is not skipped, when ``tt`` has moved on: the port is then to be made again
    (``tools/freeze_replica_reference.py``, then the module)."""
    replica = freezer.load(tt_dir)
    assert replica.__version__ == port.VERSION
    assert freezer.source_hash(tt_dir) == port.SOURCE_SHA256
    rules = (replica.RATE, replica.PROFIT_MIN, replica.TARGET, replica.TAIL)
    assert rules == (port.RATE, port.PROFIT_MIN, port.TARGET, port.TAIL)


@pytest_captures
def test_the_port_equals_the_replica_on_the_frozen_inputs(tt_dir: Path) -> None:
    replica = freezer.load(tt_dir)
    for case in REF["pop"]:
        assert pop_of(case) == freezer.pop_of(replica, case), case["name"]
    for case in REF["simulate"]:
        ours, theirs = simulation_of(case), freezer.simulation_of(replica, case)
        assert (ours.p50, ours.cvar, ours.reference) == (
            theirs["p50"],
            theirs["cvar"],
            theirs["reference"],
        ), case["name"]


def capture_rows(tt_dir: Path) -> list[dict[str, str]]:
    path = tt_dir / "analysis" / "evaluation.csv"
    if not path.exists():
        pytest.skip("local data: tt has no analysis/evaluation.csv (python analysis/evaluate.py)")
    with path.open(newline="") as f:
        return [r for r in csv.DictReader(f) if not r.get("skip") and r.get("legs_json")]


@pytest_captures
def test_the_port_equals_the_replica_and_fits_the_screen_on_the_captures(tt_dir: Path) -> None:
    """PRB-02 and PRB-03, with the thresholds of ``tt/tests/test_replica.py`` (version 0.1): POP
    within rounding in 93 % of the captures whose IV was read from the screen; P50 rms at most
    2.3 points and 85 % within 3; CVaR rms at most 17 % and 80 % within 20 %, and every value
    at the maximum loss within 3 dollars. The port and the replica get the same inputs and the
    same seed, so they must agree to the last digit."""
    replica = freezer.load(tt_dir)
    rows = capture_rows(tt_dir)
    assert len(rows) >= 150, len(rows)
    paths = 20_000
    wide = max(1.0, math.sqrt(50_000 / paths))  # fewer paths, more Monte Carlo noise
    pops = sims = 0
    pop_screen: list[bool] = []
    d50: list[float] = []
    tail: list[float] = []
    at_max: list[float] = []
    for r in rows:
        raw = json.loads(r["legs_json"])
        ours = [Leg(x["q"], x["K"], x["opt"], x["iv"]) for x in raw]
        theirs = [replica.Leg(x["q"], x["K"], x["opt"], x["iv"]) for x in raw]
        at, expiry = dt.datetime.fromisoformat(r["ts_utc"]), dt.date.fromisoformat(r["expiry"])
        spot = float(r["spot"])
        limit = float(r["limit"]) if r["limit"] else None
        if r["pop_model"] and limit is not None:
            got = port.pop(ours, limit, spot, float(r["expiv"]), at, expiry, zone=NY)
            assert got == replica.pop(theirs, limit, spot, float(r["expiv"]), at, expiry), r["id"]
            assert abs(got - float(r["pop_model"])) <= 0.02, r["id"]
            pops += 1
            if r["ivsrc"] == "scr":
                shown = r["pop_screen"].replace("%", "").strip()
                pop_screen.append(
                    got >= 99.45 if shown.startswith(">") else abs(got - float(shown)) <= 0.505
                )
        if r["p50_model"] and limit is not None:
            index, quantity = float(r["ivx"]), int(r["order_qty"])
            sim = port.simulate(
                ours, limit, spot, index, at, expiry, zone=NY, quantity=quantity, paths=paths
            )
            ref = replica.simulate(
                theirs, limit, spot, index, at, expiry, quantity=quantity, paths=paths
            )
            assert (sim.p50, sim.cvar, sim.reference) == (ref.p50, ref.cvar, ref.reference), r["id"]
            assert sim.p50 is not None and sim.cvar is not None and sim.reference is not None
            p_model, c_model = float(r["p50_model"]), float(r["cvar_model"])
            assert abs(sim.p50 - p_model) <= 1.0 * wide, r["id"]
            assert abs(sim.cvar - c_model) <= max(0.06 * abs(c_model), 40) * wide, r["id"]
            assert (sim.reference > 0) == (r["rule"] == "credit"), r["id"]
            sims += 1
            if r["p50_screen"]:
                d50.append(float(r["p50_screen"]) - sim.p50)
            near_mid = r["limit_off_mid"] != "True"
            if r["cvar_screen"] and float(r["cvar_screen"]) != 0 and near_mid:
                shown_cvar = float(r["cvar_screen"])
                max_loss = float(r["maxloss"]) if r["maxloss"] else None
                if max_loss is not None and abs(shown_cvar - max_loss) < 0.5:
                    at_max.append(abs(sim.cvar - shown_cvar))
                elif abs(shown_cvar) >= 300 and sim.cvar < 0:
                    tail.append(math.log(sim.cvar / shown_cvar))
    rms50 = math.sqrt(sum(d * d for d in d50) / len(d50))
    in3 = sum(abs(d) <= 3 for d in d50)
    rms_cvar = math.sqrt(sum(x * x for x in tail) / len(tail))
    in20 = sum(abs(math.exp(x) - 1) <= 0.20 for x in tail)
    print(
        f"\nreplica {port.VERSION} on the captures of tt ({paths:,} paths): "
        f"{pops} POP values and {sims} simulations equal to tt_replica.py. Against the screen: "
        f"POP {sum(pop_screen)} of {len(pop_screen)} within rounding; "
        f"P50 rms {rms50:.2f} points, {in3} of {len(d50)} within 3; "
        f"CVaR rms {100 * rms_cvar:.0f} %, {in20} of {len(tail)} within 20 %, "
        f"{sum(x <= 3 for x in at_max)} of {len(at_max)} at the maximum loss within 3 dollars"
    )
    assert pops >= 130 and sims >= 100
    assert sum(pop_screen) >= 0.93 * len(pop_screen)  # PRB-02
    assert rms50 <= 2.3 and in3 >= 0.85 * len(d50)  # PRB-03
    assert rms_cvar <= 0.17 and in20 >= 0.80 * len(tail)
    assert all(x <= 3 for x in at_max)
