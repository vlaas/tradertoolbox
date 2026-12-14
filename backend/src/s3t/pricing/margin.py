"""Reg-T strategy-based option margin: the requirement of one underlying's legs (PRC-11).

Source: `backtester` backtester/broker/margin_model.py at commit 0a296d2, with its tests
(tests/unit/test_margin_model.py and the harness tests/fixtures/bpr_account.py; PRC-03). The
rules are unchanged, and their code but for the pairing's solver, which works on the legs'
quantities since 2026-12-14 (below). The numbers it gives are an estimate: the application labels
them so, and nothing compares them with the broker's own figure yet.

From the source docstring: it implements the Cboe Rule 10.3 / FINRA 4210 schedule as IBKR
publishes it, with a tastytrade preset that shares the code. Callers supply net positions per
:class:`Series`, the underlying level and a mark per series, and get a USD requirement back.
Every formula is per share; USD = per share x multiplier x quantity.

- **Requirement (Req)**: strategy-based margin, including 100 % of a naked short's current mark.
- **BPR / BP_used**: ``Req - cum_cash``, where ``cum_cash`` is the premium received less the
  premium paid. The caller computes it; the model does not know the cash.

Structure of a requirement, per margin group (one underlying):

1. per right, an exact min-cost assignment pairs each short unit with a long unit whose
   settlement is on or after the short's (cost = width requirement) or leaves it naked (cost =
   naked requirement): :func:`pair_group`;
2. cross-right rules combine the pieces: iron condor (wider wing), short straddle or strangle
   (greater side + other side's mark), jade lizard (``lizard_mode``);
3. :func:`price_group` prices the result at the underlying's level and the marks.

Greedy pairing by moneyness is not optimal (the cheapest pairing can leave the nearer short
naked), hence the assignment solver. The source adds: "unit counts are tiny, so the pure-Python
Hungarian here is exact and cheap". That holds for a backtest's book and not for a ticket of
up to 1,000 contracts a leg: see "Changed on 2026-12-14".

Shares enter a group as its net signed share count, not as a :class:`Series`: every full
100-share unit is one more column the opposite exposure's shorts may take (long stock covers
short calls, short stock covers short puts) at the broker's covered add-on, odd shares cover
nothing, and a long of the stock's own exposure left unpaired protects a unit (protective put or
call, collar). Reg T 50 % initial and FINRA 4210 maintenance per unit; :func:`price_group_maint`
prices the maintenance figure, which differs from the initial one only with shares.

Not modelled (the source's list): IBKR's 1.02 x cost-to-close floor, the VIX spread add-on,
tastytrade's index-calendar NLV minimum and 25 x option-value limit, house overlays, short-stock
borrow and the IBKR $2,000 new-short-position minimum. Futures options are margined by SPAN and
are not covered at all.

Changed in the port (2026-11-28, WP-1.3):

- Not ported: ``series_for_contract`` and ``stock_group``, which read a contract's name (in this
  application an instrument's symbol is an opaque key, GEN-09), with the tables of roots they
  used. The caller builds each :class:`Series` from the instrument: its group is the underlying,
  ``cls`` is "index" for an index and "equity" otherwise, ``settle_key`` is the expiration date
  with 0 for a morning and 1 for an afternoon settlement.
- Not ported: the configuration fields ``enabled``, ``reject_on_insufficient_bp`` and
  ``index_roots``, which belong to the backtester's engine and to that mapping.
- ``BROKER_PRESETS`` is read-only, as the purity rule of this package asks (PRC-01).
- Kept though the application does not call them: :class:`RequirementCache` and
  :func:`accepts_order`. The ported lifecycle tests run through them. The ticket's estimate is
  :func:`group_requirement`, a fresh pairing each time.
- As in the source, and to know: the strangle and the jade lizard rules pair a naked put with a
  naked call or a vertical of another expiration too; and the inputs are mappings, not arrays.

Changed on 2026-12-14 (WP-1.7R, part 1a; decided by the owner that day): the pairing works on the
legs' quantities.

- **What was wrong.** The source pairs one row for each short contract (``_min_cost_assignment``,
  the Hungarian method in Python, with one column for each long contract, each 100 shares and
  each "stay naked"), and its cross-right rules and stock units walk one list entry for each
  contract. The time grows with the cube of the count: 0.2 s for the requirement of an iron
  condor of 100 units, minutes at 1,000. A ticket evaluates it on the event loop at every change
  of a quote, so some hundred contracts stalled the whole backend (the review of 2026-12-14).
- **What is here instead.** :func:`_transport` is the same method (the shortest augmenting path,
  the rows in the same order, the lowest column on a tie) with one row for each short series and
  one column for each long series, one for all stock units and one for "stay naked", each with
  its units; a path carries as many units as fit along it. The cross-right rules and the stock
  units run on ``[key, units]`` runs in the order that the source's unit lists had
  (:func:`_runs`, :func:`_zip_runs`). The rules, their order and every formula are the source's.
  The work grows with the number of series and not with the contracts.
- **What it gives against the source.** The source's pairing is kept, unchanged, in
  ``tests/pricing/_margin_oracle.py``, and a property test holds the two together on drawn
  positions of small quantities. The cost of each right's pairing is always the source's: both
  are cheapest. Wherever the two solvers pair both rights alike and that pairing leaves no
  order open, every piece and both requirements are the source's (none of 499,249 such
  positions drawn on 2026-12-14 differed). **The source's result hangs on its solver in two
  places, and there this one can differ from it, in either direction:**

  - *two pairings of a right cost the same* (one strike short in two expirations, two shorts
    whose covered add-on is equal). The source takes one by the order of its unit rows, and not
    the same one at every size (the maintenance of ``TIED`` in the tests, found 2026-12-05);
    this solver takes one by the order of the series, the same at every size. The cross-right
    rules can price two such pairings differently;
  - *the order of verticals that the cross-right rules hold equal:* units of one short series
    against two long series of one strike in two settlements, at one width. The source takes
    them in the order in which its unit rows met their columns; here the earlier settlement
    comes first. A jade lizard takes the first of them, and prices the mark of its long.

  Computed on 2026-12-14 on 499,918 drawn positions of up to eight legs with strikes on a coarse
  ladder, where ties are common: 51 of the first kind, 6 of them with another initial
  requirement, and 5 of the second with other pieces. The requirement here is a function of
  the position, and it scales with its size.
- **For the source** (the owner decides what it gets; `backtester` is not changed from here): its
  solver's time at large unit counts, and that its requirement hangs on the solver's choice
  between tied pairings and on the order of its unit rows.
"""

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from types import MappingProxyType
from typing import Any

__all__ = (
    "BROKER_PRESETS",
    "Decomposition",
    "MarginConfig",
    "RequirementCache",
    "Series",
    "accepts_order",
    "group_requirement",
    "max_loss_at_expiry",
    "naked_base",
    "naked_unit_req",
    "pair_group",
    "price_group",
    "price_group_maint",
    "vertical_unit_req",
)


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

BROKER_PRESETS: Mapping[str, Mapping[str, Any]] = MappingProxyType(
    {
        # IBKR Reg-T "Margin" account (spec §3, §6). Pairing persists until a
        # position in the symbol changes or the end-of-day revaluation (§3.1).
        "ibkr": {
            "p_equity": 0.20,
            "p_index": 0.15,
            "floor_pct": 0.10,
            "min_per_share": 2.50,
            "repair": "on_change_and_eod",
            "calendar_itm_unpair_pct": None,
            "short_stock_min_per_share": 5.00,
            "covered_call_rule": "ibkr",
        },
        # tastytrade "The Works" (spec §4, §6). Index percentages are the
        # exchange minimums — unverified against tastytrade primary text;
        # index calendars are unpaired once the short is 5 % ITM (§4.2).
        "tastytrade": {
            "p_equity": 0.20,
            "p_index": 0.15,
            "floor_pct": 0.10,
            "min_per_share": 2.50,
            "repair": "every_bar",
            "calendar_itm_unpair_pct": 0.05,
            "short_stock_min_per_share": 10.00,
            "covered_call_rule": "cboe",
        },
    }
)

_REPAIR_MODES = frozenset({"every_bar", "on_change_and_eod"})
_LIZARD_MODES = frozenset({"greater_of", "sum"})
_BWB_MODES = frozenset({"pairing", "max_loss"})
_COVERED_CALL_RULES = frozenset({"ibkr", "cboe"})

# Stock lane constants (per share). FINRA 4210(c)(2): short stock under $5
# requires the greater of $2.50 per share and 100 % of its value; a
# protecting long option caps a unit's maintenance at 10 % of its strike
# plus its out-of-the-money amount (4210(f)(2)(E); spec §3.2 protective
# put / call, collar). Neither is a broker knob.
SHORT_STOCK_LOW_PRICE = 5.0
SHORT_STOCK_LOW_MIN_PER_SHARE = 2.50
PROTECTIVE_PCT = 0.10
_UNIT_SHARES = 100


@dataclass(frozen=True)
class MarginConfig:
    """User-facing margin knobs (TOML ``[margin]``; spec §6, §12.4).

    Build one with :meth:`from_broker` so the preset supplies the broker
    defaults and explicit keys override them."""

    broker: str = "ibkr"
    p_equity: float = 0.20
    p_index: float = 0.15
    floor_pct: float = 0.10
    min_per_share: float = 2.50
    eod_regt: bool = False
    repair: str = "on_change_and_eod"
    lizard_mode: str = "greater_of"
    bwb_mode: str = "pairing"
    calendar_itm_unpair_pct: float | None = None
    leverage: dict[str, float] = field(default_factory=dict)
    # Stock lane (kb/topics/stock_positions.md § Stock margin parameters):
    # Reg T 50 % initial, FINRA 4210 25 % / 30 % maintenance per 100-share
    # unit; the short-stock per-share floor applies to both figures at or
    # above $5; `covered_call_rule` "ibkr" adds max(ITM, min(mark, U)) on a
    # covered call and ITM on a covered put to the initial requirement,
    # "cboe" adds nothing. Never read while no shares are held.
    stock_initial_pct: float = 0.50
    stock_maint_pct: float = 0.25
    short_stock_initial_pct: float = 0.50
    short_stock_maint_pct: float = 0.30
    short_stock_min_per_share: float = 5.00
    covered_call_rule: str = "ibkr"

    @classmethod
    def from_broker(cls, broker: str = "ibkr", **overrides) -> "MarginConfig":
        if broker not in BROKER_PRESETS:
            raise ValueError(
                f"MarginConfig.broker must be one of {sorted(BROKER_PRESETS)}; got {broker!r}"
            )
        kwargs = dict(BROKER_PRESETS[broker])
        kwargs.update(overrides)
        kwargs["broker"] = broker
        return cls(**kwargs)

    def __post_init__(self) -> None:
        if self.broker not in BROKER_PRESETS:
            raise ValueError(
                f"MarginConfig.broker must be one of {sorted(BROKER_PRESETS)}; got {self.broker!r}"
            )
        for name, allowed in (
            ("repair", _REPAIR_MODES),
            ("lizard_mode", _LIZARD_MODES),
            ("bwb_mode", _BWB_MODES),
            ("covered_call_rule", _COVERED_CALL_RULES),
        ):
            if getattr(self, name) not in allowed:
                raise ValueError(
                    f"MarginConfig.{name} must be one of {sorted(allowed)}; "
                    f"got {getattr(self, name)!r}"
                )
        for name in (
            "p_equity",
            "p_index",
            "floor_pct",
            "stock_initial_pct",
            "stock_maint_pct",
            "short_stock_initial_pct",
            "short_stock_maint_pct",
        ):
            v = getattr(self, name)
            if not 0.0 < v <= 1.0:
                raise ValueError(f"MarginConfig.{name} must be in (0, 1]; got {v!r}")
        for name in ("min_per_share", "short_stock_min_per_share"):
            v = getattr(self, name)
            if v < 0.0:
                raise ValueError(f"MarginConfig.{name} must be >= 0; got {v!r}")
        if self.calendar_itm_unpair_pct is not None and not (
            0.0 < self.calendar_itm_unpair_pct <= 1.0
        ):
            raise ValueError(
                "MarginConfig.calendar_itm_unpair_pct must be in (0, 1] or None; "
                f"got {self.calendar_itm_unpair_pct!r}"
            )
        for root, lev in self.leverage.items():
            if lev < 1.0:
                raise ValueError(f"MarginConfig.leverage[{root!r}] must be >= 1; got {lev!r}")


# ---------------------------------------------------------------------------
# Series (one option line as the margin model sees it)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Series:
    """An option line. ``settle_key`` orders settlements: ``(expiry, 0)`` for
    AM-settled roots, ``(expiry, 1)`` for PM — a same-date AM long does
    **not** cover a PM short (spec §9.4)."""

    group: str
    is_call: bool
    strike: float
    settle_key: tuple[date, int]
    cls: str = "index"  # "index" (broad-based) | "equity" (stock, ETF, narrow index)
    lev: float = 1.0
    multiplier: int = 100


# ---------------------------------------------------------------------------
# Per-strategy formulas (spec §7)
# ---------------------------------------------------------------------------


def naked_base(s: Series, U: float, cfg: MarginConfig) -> float:
    """Per-share naked requirement **excluding** the option mark:
    ``max(p·U − OTM, floor·(U for calls, K for puts))``, both percentages
    scaled by the leverage factor and capped at 100 %, then IBKR's
    $2.50/share minimum unless ``eod_regt`` (spec §3.2, §7)."""
    p = min((cfg.p_index if s.cls == "index" else cfg.p_equity) * s.lev, 1.0)
    f = min(cfg.floor_pct * s.lev, 1.0)
    otm = max(s.strike - U, 0.0) if s.is_call else max(U - s.strike, 0.0)
    base = max(p * U - otm, f * (U if s.is_call else s.strike))
    if not cfg.eod_regt:
        base = max(base, cfg.min_per_share)
    return base


def naked_unit_req(s: Series, U: float, mark: float, cfg: MarginConfig) -> float:
    """USD requirement of one naked short contract: ``(mark + base) × M``."""
    return (mark + naked_base(s, U, cfg)) * s.multiplier


def vertical_unit_req(short: Series, long: Series) -> float:
    """USD requirement of one short/long pair of the same right: the
    width for a credit spread, 0 for a debit spread (spec §3.2)."""
    w = long.strike - short.strike if short.is_call else short.strike - long.strike
    return max(w, 0.0) * short.multiplier


def max_loss_at_expiry(positions: Mapping[Series, int]) -> float:
    """Max loss (USD, premium excluded) of same-settlement European legs:
    the payoff is piecewise linear, so evaluate at S = 0 and every strike;
    net short calls make it unbounded (spec §7.1)."""
    legs = [(s, q) for s, q in positions.items() if q != 0]
    if not legs:
        return 0.0
    if sum(q for s, q in legs if s.is_call) < 0:
        return float("inf")

    def pnl(S: float) -> float:
        return sum(
            q * (max(S - s.strike, 0.0) if s.is_call else max(s.strike - S, 0.0)) * s.multiplier
            for s, q in legs
        )

    worst = min(pnl(S) for S in [0.0, *sorted({s.strike for s, _ in legs})])
    return max(-worst, 0.0)


# ---------------------------------------------------------------------------
# Pairing (spec §7.1 step 2) — exact min-cost assignment
# ---------------------------------------------------------------------------

_INELIGIBLE = 1e15  # finite so the solver never sees inf; a naked column always exists


def _transport(
    cost: list[list[float]], supply: list[int], room: list[int]
) -> tuple[list[list[int]], int]:
    """Exact min-cost transport: ``supply[i]`` units of row ``i`` go into the
    columns, ``room[j]`` units each, at ``cost[i][j]`` a unit. Some column
    must have room for everything at a finite cost (the "stay naked" one).
    Returns the units of each row in each column, and the count of paths.

    The Hungarian method's shortest augmenting path, as the source ran it
    with one row per short contract (rows in their order, the lowest column
    on a tie), on one row per short series and one column per long series:
    a path carries as many units as fit along it. The work grows with the
    number of series, not with the contracts (this module's header)."""
    n, m = len(cost), len(room)
    inf = float("inf")
    u = [0.0] * n
    v = [0.0] * m
    sent = [[0] * m for _ in range(n)]
    filled = [0] * m
    paths = 0
    for i in range(n):
        left = supply[i]
        while left > 0:
            minv = [inf] * m
            way = [-1] * m  # the row from which a column is reached most cheaply
            used = [False] * m
            came = {i: -1}  # a row of the tree -> the full column it was reached through
            fresh = [i]
            while True:
                for r in fresh:
                    row, ur = cost[r], u[r]
                    for j in range(m):
                        if used[j]:
                            continue
                        cur = row[j] - ur - v[j]
                        if cur < minv[j]:
                            minv[j] = cur
                            way[j] = r
                delta = inf
                j1 = -1
                for j in range(m):
                    if not used[j] and minv[j] < delta:
                        delta = minv[j]
                        j1 = j
                for r in came:
                    u[r] += delta
                for j in range(m):
                    if used[j]:
                        v[j] -= delta
                    else:
                        minv[j] -= delta
                if filled[j1] < room[j1]:
                    break
                used[j1] = True  # full: the path goes on through the rows that fill it
                fresh = [r for r in range(n) if sent[r][j1] and r not in came]
                for r in fresh:
                    came[r] = j1
            units = min(left, room[j1] - filled[j1])
            path: list[tuple[int, int, int]] = []
            j = j1
            while True:
                r = way[j]
                back = came[r]
                path.append((r, j, back))
                if back < 0:
                    break
                units = min(units, sent[r][back])
                j = back
            for r, j, back in path:
                sent[r][j] += units
                if back >= 0:
                    sent[r][back] -= units
            filled[j1] += units
            left -= units
            paths += 1
    return sent, paths


def _unit_order(s: Series) -> tuple:
    # Nearest-the-money first (puts: high strike first; calls: low strike
    # first), then earlier settlement. Only tie-breaks the assignment and
    # fixes the zip order of the cross-right rules — deterministic output.
    return (-s.strike if not s.is_call else s.strike, s.settle_key)


def _covers(short: Series, long: Series, U: float, cfg: MarginConfig) -> bool:
    """Whether ``long`` may be paired against ``short``: it must settle on
    or after the short (spec §9.4). Tastytrade unpairs an index calendar
    once the short is ``calendar_itm_unpair_pct`` in the money (§4.2)."""
    if long.settle_key < short.settle_key:
        return False
    pct = cfg.calendar_itm_unpair_pct
    if pct is not None and short.cls == "index" and long.settle_key > short.settle_key:
        itm = (U - short.strike) if short.is_call else (short.strike - U)
        if itm / short.strike >= pct:
            return False
    return True


# ---------------------------------------------------------------------------
# Components and decomposition
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Naked:
    short: Series
    units: int


@dataclass(frozen=True, slots=True)
class _Strangle:
    put: Series
    call: Series
    units: int


@dataclass(frozen=True, slots=True)
class _Lizard:
    """Naked short of one right against a credit vertical of the other."""

    naked: Series
    short_v: Series
    long_v: Series
    width_req: float  # USD per unit of the vertical
    units: int


@dataclass(frozen=True, slots=True)
class _Stock:
    """``units`` 100-share lots of one direction. ``covered_by`` is the short
    of the opposite exposure the pairing wrote against them (a call on long
    stock, a put on short stock); ``protected_by`` the long of the stock's
    own exposure left unpaired that caps their maintenance (a put on long
    stock, a call on short stock). Both move with ``U`` every bar."""

    long: bool
    covered_by: Series | None
    protected_by: Series | None
    units: int


@dataclass(frozen=True, slots=True)
class _OddLot:
    """Shares short of a full unit: margined per share, never covering or
    protected."""

    long: bool
    shares: int


@dataclass(frozen=True)
class Decomposition:
    """A group's structural pairing. ``static_total`` is the USD requirement
    of every paired piece (constant between position changes); ``dynamic``
    holds the pieces that must be re-priced each bar. ``has_stock`` marks a
    group holding shares (its stock pieces are in ``dynamic``)."""

    static_total: float
    dynamic: tuple[_Naked | _Strangle | _Lizard | _Stock | _OddLot, ...]
    n_naked_units: int
    has_shorts: bool
    settle_keys: frozenset[tuple[date, int]]
    positions: tuple[tuple[Series, int], ...]
    has_stock: bool = False

    @property
    def has_dynamic(self) -> bool:
        return bool(self.dynamic)


def pair_group(
    positions: Mapping[Series, int],
    U: float,
    marks: Mapping[Series, float],
    cfg: MarginConfig,
    shares: int = 0,
) -> Decomposition:
    """Spec §7.1 for one margin group: per-right assignment, then the
    cross-right rules. ``positions`` are **net** signed quantities (short
    negative); ``marks`` are needed for every short series.

    ``shares`` is the group's net signed share count (stock lane). Each
    full 100-share unit adds one column to the assignment of the opposite
    exposure's shorts (long stock to the call matrix, short stock to the
    put matrix) at the broker's covered add-on, so a short written against
    stock leaves both the naked and the vertical counters; odd shares add
    no column. Longs of the stock's own exposure the assignment did not
    use then protect units greedily, largest maintenance reduction first.
    With ``shares == 0`` this is exactly the options-only pairing."""
    pos = {s: q for s, q in positions.items() if q != 0}
    verticals: Counter = Counter()  # (short, long) -> units, credit spreads only
    naked: Counter = Counter()  # short -> units
    covered: Counter = Counter()  # short -> units written against stock
    n_units = abs(shares) // _UNIT_SHARES
    stock_long = shares > 0
    spare_longs: dict[Series, int] = {}  # unpaired longs of the stock's own exposure -> units
    ordered = sorted(pos.items(), key=lambda kv: _unit_order(kv[0]))

    for is_call in (False, True):
        shorts = [(s, -q) for s, q in ordered if s.is_call == is_call and q < 0]
        protecting = n_units > 0 and is_call != stock_long
        if not shorts and not protecting:
            continue
        longs = [(s, q) for s, q in ordered if s.is_call == is_call and q > 0]
        if not shorts:
            spare_longs = dict(longs)  # nothing to pair: every long may protect
            continue
        stock_cols = n_units if is_call == stock_long else 0
        n_long = len(longs)
        cost = _pairing_costs(
            [s for s, _ in shorts], [lg for lg, _ in longs], U, marks, cfg, stock_cols > 0
        )
        supply = [q for _, q in shorts]
        sent, _ = _transport(cost, supply, [*(q for _, q in longs), stock_cols, sum(supply)])
        taken = [0] * n_long
        for (s, _), row, units in zip(shorts, cost, sent, strict=True):
            for j, n in enumerate(units):
                if not n:
                    continue
                if j > n_long:
                    naked[s] += n
                elif j == n_long:
                    covered[s] += n
                else:
                    taken[j] += n
                    if row[j] > 0.0:  # else a debit spread: the long covers at no requirement
                        verticals[(s, longs[j][0])] += n
        if protecting:
            spare_longs = {lg: q - taken[j] for j, (lg, q) in enumerate(longs) if q > taken[j]}

    static_total = 0.0
    dynamic: list[_Naked | _Strangle | _Lizard | _Stock | _OddLot] = []

    # Cross-right 1: iron condor — a put and a call credit vertical whose
    # shorts settle together are charged their joint settlement max loss:
    # the wider wing for a proper condor (short put below short call), the
    # width for a box, the sum when the shorts cross and both wings can
    # finish in the money. Never more than the two widths, so always paired.
    put_v = _runs(verticals, lambda k: not k[0].is_call)
    call_v = _runs(verticals, lambda k: k[0].is_call)
    for pv in put_v:
        for cv in call_v:
            if not pv[1]:
                break
            if cv[1] and cv[0][0].settle_key == pv[0][0].settle_key:
                n = min(pv[1], cv[1])
                (ps, pl), (cs, cl) = pv[0], cv[0]
                static_total += n * max_loss_at_expiry({ps: -1, pl: 1, cs: -1, cl: 1})
                pv[1] -= n
                cv[1] -= n
    put_v = [run for run in put_v if run[1]]
    call_v = [run for run in call_v if run[1]]

    # Cross-right 2: short straddle / strangle — greater side + other mark.
    naked_puts = _runs(naked, lambda s: not s.is_call)
    naked_calls = _runs(naked, lambda s: s.is_call)
    strangles: Counter = Counter()
    for pt, cl, n in _zip_runs(naked_puts, naked_calls):
        strangles[(pt, cl)] += n

    # Cross-right 3: jade lizard — a naked remainder against a credit
    # vertical of the other right (``greater_of``); ``sum`` leaves them apart.
    lizards: Counter = Counter()
    if cfg.lizard_mode == "greater_of":
        for nk_list, v_list in ((naked_puts, call_v), (naked_calls, put_v)):
            for nk, vertical, n in _zip_runs(nk_list, v_list):
                lizards[(nk, vertical)] += n

    # whatever the cross-right rules did not absorb stays a plain vertical
    for (short, long), n in put_v + call_v:
        static_total += n * vertical_unit_req(short, long)

    for (pt, cl), units in strangles.items():
        dynamic.append(_Strangle(pt, cl, units))
    for (nk, (sv, lv)), units in lizards.items():
        dynamic.append(_Lizard(nk, sv, lv, vertical_unit_req(sv, lv), units))
    rest: Counter = Counter()
    for s, n in naked_puts + naked_calls:
        rest[s] += n
    for s, units in sorted(rest.items(), key=lambda kv: _unit_order(kv[0])):
        dynamic.append(_Naked(s, units))

    # Stock units: the shorts written against them (nearest-the-money
    # first), then protection by the spare longs — the unit with the
    # highest unprotected maintenance takes the tightest protector, as
    # long as it lowers the figure.
    if n_units:
        cover: list[list] = _runs(covered, lambda _s: True)
        bare = n_units - sum(n for _, n in cover)
        if bare:
            cover.append([None, bare])
        # per run of units with one cover, in the units' order: [protector, units]
        prot: list[list[list]] = [[] for _ in cover]
        protectors = [
            [lg, n]
            for lg, n in sorted(
                spare_longs.items(), key=lambda kv: (_protect_level(kv[0], U), _unit_order(kv[0]))
            )
        ]
        by_need = sorted(
            range(len(cover)),
            key=lambda i: (-_stock_maint_base(stock_long, cover[i][0], U, cfg), i),
        )
        for i in by_need:
            cov, left = cover[i]
            base = _stock_maint_base(stock_long, cov, U, cfg)
            while left and protectors:
                lg, room = protectors[0]
                n = min(left, room)
                prot[i].append([lg if _protect_level(lg, U) < base else None, n])
                left -= n
                protectors[0][1] -= n
                if not protectors[0][1]:
                    protectors.pop(0)
            if left:
                prot[i].append([None, left])
        stock_units: Counter = Counter()
        for (cov, _), found in zip(cover, prot, strict=True):
            for lg, n in found:
                stock_units[(cov, lg)] += n
        for (cov, lg), units in stock_units.items():
            dynamic.append(_Stock(stock_long, cov, lg, units))
    odd = abs(shares) % _UNIT_SHARES
    if odd:
        dynamic.append(_OddLot(stock_long, odd))

    return Decomposition(
        static_total=static_total,
        dynamic=tuple(dynamic),
        n_naked_units=sum(naked.values()),
        has_shorts=any(q < 0 for q in pos.values()),
        settle_keys=frozenset(s.settle_key for s in pos),
        positions=tuple(ordered),
        has_stock=shares != 0,
    )


def _pairing_costs(
    shorts: list[Series],
    longs: list[Series],
    U: float,
    marks: Mapping[Series, float],
    cfg: MarginConfig,
    stock: bool,
) -> list[list[float]]:
    """The USD cost of one unit of each short series (a row) against one of
    each long series (the width, or ineligible), written against 100 shares
    (the broker's covered add-on; ineligible without stock of the opposite
    exposure) and left naked: the source's cost matrix, one row and one
    column per series where the source has one per contract."""
    cost: list[list[float]] = []
    for s in shorts:
        row = [vertical_unit_req(s, lg) if _covers(s, lg, U, cfg) else _INELIGIBLE for lg in longs]
        row.append(_cover_addon(s, U, marks[s], cfg) if stock else _INELIGIBLE)
        row.append(naked_unit_req(s, U, marks[s], cfg))
        cost.append(row)
    return cost


def _runs(counter: Counter, pred) -> list[list]:
    """The counter's keys matching ``pred`` as ``[key, units]``, widest /
    nearest-the-money first (deterministic order for the cross-right rules):
    what the source held as one list entry per unit."""
    keys = [key for key in counter if pred(key)]
    if keys and isinstance(keys[0], tuple):
        keys.sort(key=lambda k: (-vertical_unit_req(*k), _unit_order(k[0])))
    else:
        keys.sort(key=_unit_order)
    return [[key, counter[key]] for key in keys]


def _zip_runs(a: list[list], b: list[list]) -> list[tuple]:
    """Pair the units of two run lists in their order, as ``zip`` paired the
    source's unit lists: ``(key of a, key of b, units)``. What is paired
    leaves both lists; the longer one keeps its rest."""
    out: list[tuple] = []
    while a and b:
        n = min(a[0][1], b[0][1])
        out.append((a[0][0], b[0][0], n))
        for runs in (a, b):
            runs[0][1] -= n
            if not runs[0][1]:
                runs.pop(0)
    return out


# ---- stock units (per 100-share unit, USD; spec §3.2 stock rows) ---------


def _cover_addon(short: Series, U: float, mark: float, cfg: MarginConfig) -> float:
    """USD add-on for writing ``short`` against one 100-share unit — the
    assignment column's cost and, under ``covered_call_rule = "ibkr"``, part
    of the unit's initial requirement: ``max(ITM, min(mark, U))`` on a
    covered call, ``ITM`` on a covered put (spec §3.2); Cboe adds nothing."""
    if cfg.covered_call_rule == "cboe":
        return 0.0
    if short.is_call:
        return max(max(U - short.strike, 0.0), min(mark, U)) * short.multiplier
    return max(short.strike - U, 0.0) * short.multiplier


def _short_stock_per_share(U: float, pct: float, cfg: MarginConfig) -> float:
    """Short-stock requirement per share: ``max(pct·U,
    short_stock_min_per_share)`` at or above $5, ``max($2.50, U)`` below it
    (FINRA 4210(c)(2)); ``pct`` is the initial or the maintenance rate."""
    if U < SHORT_STOCK_LOW_PRICE:
        return max(SHORT_STOCK_LOW_MIN_PER_SHARE, U)
    return max(pct * U, cfg.short_stock_min_per_share)


def _stock_maint_base(long: bool, covered_by: Series | None, U: float, cfg: MarginConfig) -> float:
    """Per-share maintenance of one unit before protection: long stock
    ``stock_maint_pct × min(U, K_call)`` when a call is written against it
    (Cboe covered-call valuation) else ``× U``; short stock the FINRA
    ``short_stock_maint_pct`` / per-share floor."""
    if long:
        v = min(U, covered_by.strike) if covered_by is not None else U
        return cfg.stock_maint_pct * v
    return _short_stock_per_share(U, cfg.short_stock_maint_pct, cfg)


def _protect_level(long: Series, U: float) -> float:
    """Per-share maintenance a protecting long caps a unit at: 10 % of its
    strike plus its out-of-the-money amount (spec §3.2 protective put /
    protective call, collar)."""
    otm = max(long.strike - U, 0.0) if long.is_call else max(U - long.strike, 0.0)
    return PROTECTIVE_PCT * long.strike + otm


def _stock_unit_initial(
    c: _Stock, U: float, marks: Mapping[Series, float], cfg: MarginConfig
) -> float:
    if c.long:
        per_share = cfg.stock_initial_pct * U
    else:
        per_share = _short_stock_per_share(U, cfg.short_stock_initial_pct, cfg)
    total = per_share * _UNIT_SHARES
    if c.covered_by is not None:
        total += _cover_addon(c.covered_by, U, marks[c.covered_by], cfg)
    return total


def _stock_unit_maint(c: _Stock, U: float, cfg: MarginConfig) -> float:
    m = _stock_maint_base(c.long, c.covered_by, U, cfg)
    if c.protected_by is not None:
        m = min(m, _protect_level(c.protected_by, U))
    return m * _UNIT_SHARES


def _odd_lot_req(c: _OddLot, U: float, cfg: MarginConfig, maint: bool) -> float:
    if c.long:
        return (cfg.stock_maint_pct if maint else cfg.stock_initial_pct) * U * c.shares
    pct = cfg.short_stock_maint_pct if maint else cfg.short_stock_initial_pct
    return _short_stock_per_share(U, pct, cfg) * c.shares


def _price(
    dec: Decomposition,
    U: float,
    marks: Mapping[Series, float],
    cfg: MarginConfig,
    maint: bool,
) -> float:
    total = dec.static_total
    for c in dec.dynamic:
        if isinstance(c, _Naked):
            total += naked_unit_req(c.short, U, marks[c.short], cfg) * c.units
        elif isinstance(c, _Strangle):
            im_p = naked_unit_req(c.put, U, marks[c.put], cfg)
            im_c = naked_unit_req(c.call, U, marks[c.call], cfg)
            m = c.put.multiplier
            other = marks[c.call] * m if im_p > im_c else marks[c.put] * m
            total += (max(im_p, im_c) + other) * c.units
        elif isinstance(c, _Lizard):  # straddle-style greater-of (spec §7 jade_lizard_req)
            m = c.naked.multiplier
            r_naked = naked_unit_req(c.naked, U, marks[c.naked], cfg)
            net_v = (marks[c.short_v] - marks[c.long_v]) * m
            total += max(r_naked + net_v, c.width_req + marks[c.naked] * m) * c.units
        elif isinstance(c, _Stock):
            if maint:
                total += _stock_unit_maint(c, U, cfg) * c.units
            else:
                total += _stock_unit_initial(c, U, marks, cfg) * c.units
        else:  # _OddLot
            total += _odd_lot_req(c, U, cfg, maint)
    if (
        cfg.bwb_mode == "max_loss"
        and not dec.has_stock  # long stock has no settlement max loss
        and dec.n_naked_units == 0
        and len(dec.settle_keys) == 1
    ):
        total = min(total, max_loss_at_expiry(dict(dec.positions)))
    return total


def price_group(
    dec: Decomposition,
    U: float,
    marks: Mapping[Series, float],
    cfg: MarginConfig,
) -> float:
    """USD **initial** requirement of a decomposition at this bar's ``U``
    and marks — the figure the pre-trade check and ``margin_req`` use."""
    return _price(dec, U, marks, cfg, maint=False)


def price_group_maint(
    dec: Decomposition,
    U: float,
    marks: Mapping[Series, float],
    cfg: MarginConfig,
) -> float:
    """USD **maintenance** requirement: option pieces as :func:`price_group`
    (spec §3.2 "maintenance = initial"), stock units at the FINRA 4210
    maintenance rates with covered-call valuation and protection."""
    return _price(dec, U, marks, cfg, maint=True)


def group_requirement(
    positions: Mapping[Series, int],
    U: float,
    marks: Mapping[Series, float],
    cfg: MarginConfig,
    shares: int = 0,
) -> float:
    """Pair and price in one step (a fresh evaluation, no cached pairing)."""
    return price_group(pair_group(positions, U, marks, cfg, shares), U, marks, cfg)


# ---------------------------------------------------------------------------
# Account-level requirement with the re-pair policy (spec §12.4 ``repair``)
# ---------------------------------------------------------------------------


class RequirementCache:
    """Caches each margin group's :class:`Decomposition` and re-pairs per
    ``cfg.repair``: on a position change (``dirty``) always; every bar under
    ``every_bar``; at end of day under ``on_change_and_eod`` (IBKR's
    revaluation, spec §3.1 / sequence J)."""

    def __init__(self, cfg: MarginConfig) -> None:
        self.cfg = cfg
        self._dec: dict[str, Decomposition] = {}

    @property
    def has_dynamic(self) -> bool:
        return any(d.has_dynamic for d in self._dec.values())

    @property
    def has_decomposition(self) -> bool:
        """Whether a pairing is cached (false before the first call and
        after an empty book)."""
        return bool(self._dec)

    @property
    def has_shorts(self) -> bool:
        return any(d.has_shorts for d in self._dec.values())

    @property
    def n_naked_units(self) -> int:
        return sum(d.n_naked_units for d in self._dec.values())

    @property
    def has_stock(self) -> bool:
        """Whether a cached group holds shares — the only case in which the
        maintenance figure differs from the initial one."""
        return any(d.has_stock for d in self._dec.values())

    def requirement(
        self,
        positions: Mapping[Series, int],
        U_by_group: Mapping[str, float],
        marks: Mapping[Series, float],
        *,
        dirty: bool,
        is_eod: bool = False,
        shares_by_group: Mapping[str, int] | None = None,
    ) -> float:
        """Account **initial** requirement (USD) summed over margin groups;
        ``shares_by_group`` is each group's net signed share count."""
        live = {s: q for s, q in positions.items() if q != 0}
        stock = {g: n for g, n in shares_by_group.items() if n} if shares_by_group else {}
        if not live and not stock:
            self._dec = {}
            return 0.0
        cfg = self.cfg
        if (
            dirty
            or not self._dec
            or cfg.repair == "every_bar"
            or (is_eod and cfg.repair == "on_change_and_eod")
        ):
            self._dec = {}
            for g in sorted({s.group for s in live} | stock.keys()):
                sub = {s: q for s, q in live.items() if s.group == g}
                self._dec[g] = pair_group(sub, U_by_group[g], marks, cfg, stock.get(g, 0))
        return self.price_cached(U_by_group, marks)

    def maint_cached(self, U_by_group: Mapping[str, float], marks: Mapping[Series, float]) -> float:
        """Maintenance requirement of the cached decompositions (equals
        :meth:`price_cached` unless a group holds shares)."""
        cfg = self.cfg
        return sum(
            price_group_maint(dec, U_by_group[g], marks, cfg) for g, dec in self._dec.items()
        )

    def price_cached(self, U_by_group: Mapping[str, float], marks: Mapping[Series, float]) -> float:
        """Price the cached decompositions at this bar's ``U`` and marks
        without re-pairing (the per-bar path between position changes)."""
        cfg = self.cfg
        return sum(price_group(dec, U_by_group[g], marks, cfg) for g, dec in self._dec.items())


def accepts_order(bp_avail_before: float, bp_avail_after: float) -> bool:
    """Pre-trade rule (spec §12.4 ``pre_trade``): accept when the post-trade
    buying power is non-negative, or when the order does not make an
    existing deficit worse (margin-reducing orders in deficit, B3)."""
    return bp_avail_after >= 0.0 or bp_avail_after >= bp_avail_before
