"""Test-side account harness for the margin model, ported with its tests (PRC-03).

Source: `backtester` tests/fixtures/bpr_account.py at commit 0a296d2, unchanged but for the
import.

From the source docstring: state is two things, cumulative cash and net positions per
:class:`Series`; everything else is derived. Commissions are excluded, as in the spec tables.
"""

from collections.abc import Iterable, Mapping
from datetime import date

from s3t.pricing.margin import (
    MarginConfig,
    RequirementCache,
    Series,
    accepts_order,
)

Package = list[tuple[Series, int, float]]  # (series, signed qty, price); sell < 0

SETTLE_1 = (date(2026, 1, 16), 1)  # the single PM settlement of most sequences
SETTLE_LATER = (date(2026, 2, 13), 1)  # the 35DTE leg of the calendar sequences


def spx(strike: float, right: str, settle=SETTLE_1) -> Series:
    return Series("SPX", right == "C", strike, settle, cls="index")


def intrinsic(s: Series, px: float) -> float:
    return max(px - s.strike, 0.0) if s.is_call else max(s.strike - px, 0.0)


class Account:
    def __init__(self, cfg: MarginConfig, equity0: float = 250_000.0) -> None:
        self.cfg = cfg
        self.equity0 = equity0
        self.cash = 0.0  # cumulative premium + settlement cash
        self.pos: dict[Series, int] = {}
        self.cache = RequirementCache(cfg)
        self.dirty = True

    # ---- events ----------------------------------------------------------

    def apply_fill(self, package: Package) -> None:
        for s, q, px in package:
            self.cash -= q * px * s.multiplier
            self.pos[s] = self.pos.get(s, 0) + q
            if self.pos[s] == 0:
                del self.pos[s]
        self.dirty = True

    def settle(self, settle_key, px: float) -> None:
        """Cash-settle every leg on ``settle_key`` at ``px`` and remove it."""
        for s in [s for s in self.pos if s.settle_key == settle_key]:
            self.cash += self.pos.pop(s) * intrinsic(s, px) * s.multiplier
        self.dirty = True

    # ---- derived state -----------------------------------------------------

    def requirement(self, U: float, marks: Mapping[Series, float], is_eod=False) -> float:
        req = self.cache.requirement(
            self.pos, {"SPX": U, "SPY": U}, marks, dirty=self.dirty, is_eod=is_eod
        )
        self.dirty = False
        return req

    def state(self, U: float, marks: Mapping[Series, float], is_eod=False) -> dict:
        req = self.requirement(U, marks, is_eod)
        elv = self.equity0 + self.cash
        nlv = elv + sum(q * marks[s] * s.multiplier for s, q in self.pos.items())
        return {
            "req": req,
            "cum_cash": self.cash,
            "bp_used": req - self.cash,
            "bp_avail": elv - req,
            "nlv": nlv,
            "breach": elv - req < 0,
        }

    def pre_trade_ok(self, package: Package, U: float, marks: Mapping[Series, float]) -> bool:
        before = self.state(U, marks)["bp_avail"]
        trial = Account(self.cfg, self.equity0)
        trial.cash, trial.pos = self.cash, dict(self.pos)
        trial.apply_fill(package)
        after = trial.state(U, marks)["bp_avail"]
        return accepts_order(before, after)

    def fill_if_ok(self, package: Package, U: float, marks: Mapping[Series, float]) -> bool:
        ok = self.pre_trade_ok(package, U, marks)
        if ok:
            self.apply_fill(package)
        return ok


def marks_from(fills: Iterable[tuple[Series, int, float]]) -> dict[Series, float]:
    """Marks equal to fill prices — what a fill bar shows (positions.py:215)."""
    return {s: px for s, _q, px in fills}
