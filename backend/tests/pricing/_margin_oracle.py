"""The margin's pairing as its source has it, kept as the oracle of the pairing by quantities
(WP-1.7R, part 1a, 2026-12-14).

Source: `backtester` backtester/broker/margin_model.py at commit 0a296d2: ``_min_cost_assignment``,
``pair_group`` and ``_expand``, as `s3t.pricing.margin` held them until 2026-12-14. Unchanged but
for the imports. One row of the assignment for each short contract, in Python: the time grows
with the cube of the count (0.2 s at 100 units), which is why the application no longer runs it.
It is run here on small quantities only.
"""

from collections import Counter
from collections.abc import Mapping

from s3t.pricing.margin import (
    _UNIT_SHARES,
    Decomposition,
    MarginConfig,
    Series,
    _cover_addon,
    _covers,
    _Lizard,
    _Naked,
    _OddLot,
    _protect_level,
    _Stock,
    _stock_maint_base,
    _Strangle,
    _unit_order,
    max_loss_at_expiry,
    naked_unit_req,
    vertical_unit_req,
)

_INELIGIBLE = 1e15  # finite so the solver never sees inf; a naked column always exists


def _min_cost_assignment(cost: list[list[float]]) -> list[int]:
    """Hungarian algorithm for an n × m cost matrix with n ≤ m. Returns the
    column assigned to each row. O(n²·m); n here is the short-unit count."""
    n, m = len(cost), len(cost[0])
    inf = float("inf")
    u = [0.0] * (n + 1)
    v = [0.0] * (m + 1)
    p = [0] * (m + 1)  # p[j] = row (1-based) matched to column j; 0 = free
    way = [0] * (m + 1)
    for i in range(1, n + 1):
        p[0] = i
        j0 = 0
        minv = [inf] * (m + 1)
        used = [False] * (m + 1)
        while True:
            used[j0] = True
            i0 = p[j0]
            delta = inf
            j1 = 0
            row = cost[i0 - 1]
            for j in range(1, m + 1):
                if used[j]:
                    continue
                cur = row[j - 1] - u[i0] - v[j]
                if cur < minv[j]:
                    minv[j] = cur
                    way[j] = j0
                if minv[j] < delta:
                    delta = minv[j]
                    j1 = j
            for j in range(m + 1):
                if used[j]:
                    u[p[j]] += delta
                    v[j] -= delta
                else:
                    minv[j] -= delta
            j0 = j1
            if p[j0] == 0:
                break
        while True:
            j1 = way[j0]
            p[j0] = p[j1]
            j0 = j1
            if j0 == 0:
                break
    out = [0] * n
    for j in range(1, m + 1):
        if p[j]:
            out[p[j] - 1] = j - 1
    return out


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
    spare_longs: list[Series] = []  # unpaired longs of the stock's own exposure

    for is_call in (False, True):
        short_units = [
            s
            for s, q in sorted(pos.items(), key=lambda kv: _unit_order(kv[0]))
            if s.is_call == is_call and q < 0
            for _ in range(-q)
        ]
        protecting = n_units > 0 and is_call != stock_long
        if not short_units and not protecting:
            continue
        long_units = [
            s
            for s, q in sorted(pos.items(), key=lambda kv: _unit_order(kv[0]))
            if s.is_call == is_call and q > 0
            for _ in range(q)
        ]
        if not short_units:
            spare_longs = long_units  # nothing to pair: every long may protect
            continue
        stock_cols = n_units if is_call == stock_long else 0
        n_short, n_long = len(short_units), len(long_units)
        cost: list[list[float]] = []
        for s in short_units:
            nk = naked_unit_req(s, U, marks[s], cfg)
            row = [
                vertical_unit_req(s, lg) if _covers(s, lg, U, cfg) else _INELIGIBLE
                for lg in long_units
            ]
            if stock_cols:  # one column per 100-share unit
                row.extend([_cover_addon(s, U, marks[s], cfg)] * stock_cols)
            row.extend([nk] * n_short)  # one "stay naked" column per short
            cost.append(row)
        taken: set[int] = set()
        for i, j in enumerate(_min_cost_assignment(cost)):
            if j >= n_long + stock_cols:
                naked[short_units[i]] += 1
            elif j >= n_long:
                covered[short_units[i]] += 1
            elif cost[i][j] > 0.0:
                verticals[(short_units[i], long_units[j])] += 1
                taken.add(j)
            else:  # debit spread — long covers short at zero requirement
                taken.add(j)
        if protecting:
            spare_longs = [lg for j, lg in enumerate(long_units) if j not in taken]

    static_total = 0.0
    dynamic: list[_Naked | _Strangle | _Lizard | _Stock | _OddLot] = []

    # Cross-right 1: iron condor — a put and a call credit vertical whose
    # shorts settle together are charged their joint settlement max loss:
    # the wider wing for a proper condor (short put below short call), the
    # width for a box, the sum when the shorts cross and both wings can
    # finish in the money. Never more than the two widths, so always paired.
    put_v = _expand(verticals, lambda k: not k[0].is_call)
    call_v = _expand(verticals, lambda k: k[0].is_call)
    for pv in list(put_v):
        for cv in call_v:
            if cv[0].settle_key == pv[0].settle_key:
                static_total += max_loss_at_expiry({pv[0]: -1, pv[1]: 1, cv[0]: -1, cv[1]: 1})
                put_v.remove(pv)
                call_v.remove(cv)
                break

    # Cross-right 2: short straddle / strangle — greater side + other mark.
    naked_puts = _expand(naked, lambda s: not s.is_call)
    naked_calls = _expand(naked, lambda s: s.is_call)
    strangles: Counter = Counter()
    for pt, cl in zip(naked_puts, naked_calls, strict=False):
        strangles[(pt, cl)] += 1
    k = min(len(naked_puts), len(naked_calls))
    naked_puts, naked_calls = naked_puts[k:], naked_calls[k:]

    # Cross-right 3: jade lizard — a naked remainder against a credit
    # vertical of the other right (``greater_of``); ``sum`` leaves them apart.
    lizards: Counter = Counter()
    if cfg.lizard_mode == "greater_of":
        for nk_list, v_list in ((naked_puts, call_v), (naked_calls, put_v)):
            while nk_list and v_list:
                lizards[(nk_list.pop(0), v_list.pop(0))] += 1

    # whatever the cross-right rules did not absorb stays a plain vertical
    for short, long in put_v + call_v:
        static_total += vertical_unit_req(short, long)

    for (pt, cl), units in strangles.items():
        dynamic.append(_Strangle(pt, cl, units))
    for (nk, (sv, lv)), units in lizards.items():
        dynamic.append(_Lizard(nk, sv, lv, vertical_unit_req(sv, lv), units))
    rest: Counter = Counter(naked_puts + naked_calls)
    for s, units in sorted(rest.items(), key=lambda kv: _unit_order(kv[0])):
        dynamic.append(_Naked(s, units))

    # Stock units: the shorts written against them (nearest-the-money
    # first), then protection by the spare longs — the unit with the
    # highest unprotected maintenance takes the tightest protector, as
    # long as it lowers the figure.
    if n_units:
        writers = _expand(covered, lambda _s: True)
        unit_cover: list[Series | None] = writers + [None] * (n_units - len(writers))
        unit_prot: list[Series | None] = [None] * n_units
        if spare_longs:
            protectors = sorted(spare_longs, key=lambda s: (_protect_level(s, U), _unit_order(s)))
            by_need = sorted(
                range(n_units),
                key=lambda i: (-_stock_maint_base(stock_long, unit_cover[i], U, cfg), i),
            )
            for i, lg in zip(by_need, protectors, strict=False):
                if _protect_level(lg, U) < _stock_maint_base(stock_long, unit_cover[i], U, cfg):
                    unit_prot[i] = lg
        stock_units: Counter = Counter(zip(unit_cover, unit_prot, strict=True))
        for (cov, prot), units in stock_units.items():
            dynamic.append(_Stock(stock_long, cov, prot, units))
    odd = abs(shares) % _UNIT_SHARES
    if odd:
        dynamic.append(_OddLot(stock_long, odd))

    return Decomposition(
        static_total=static_total,
        dynamic=tuple(dynamic),
        n_naked_units=sum(naked.values()),
        has_shorts=any(q < 0 for q in pos.values()),
        settle_keys=frozenset(s.settle_key for s in pos),
        positions=tuple(sorted(pos.items(), key=lambda kv: _unit_order(kv[0]))),
        has_stock=shares != 0,
    )


def _expand(counter: Counter, pred) -> list:
    """Unit-expanded list of the counter's keys matching ``pred``, widest /
    nearest-the-money first (deterministic zip order for the cross-right
    rules)."""
    out = []
    for key, units in counter.items():
        if pred(key):
            out.extend([key] * units)
    if out and isinstance(out[0], tuple):
        out.sort(key=lambda k: (-vertical_unit_req(*k), _unit_order(k[0])))
    else:
        out.sort(key=_unit_order)
    return out
