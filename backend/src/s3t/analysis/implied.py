"""The market-implied numbers of a ticket (PRB-01, PRB-04, PRB-05, PRB-13, GEN-06; WP-1.4,
part 2): the adapter between a ticket's marks and ``s3t.pricing.implied``.

**Two models, two sets of inputs.** This one reads the application's own figures only: the
smile of the expiration from the fitted surface, the application's forward and its time to the
settlement instant. It never reads the broker's IV figures, the IV index or the platform's
clock: those are the replica's (``s3t.analysis.replica``), and a test changes each of them and
sees no number here move. The two are meant to differ; every number names its model.

**The distribution at an expiration** is the slice's smile in forward moneyness, on the forward
and the time of now (``Marginal.at``): the fit is some seconds old, and its mean has to be
today's forward. A leg without a mid is valued at the smile's IV at its strike with the fit's
forward (``s3t.analysis.tickets``, WP-1.3R), so between two fits the two read slightly
different IVs at one strike. "Beyond the fitted strikes" is said of the same prices by both.

**The numbers**, in this order, before the replica's in a ticket's list (product definition
6.4: the market-implied model first):

- ``pop``: the probability of a profit at the first expiration, percent;
- ``expected_pl``: dollars. Under this measure a ticket entered at the smile's own value has an
  expected P/L of about zero by construction. What is shown is therefore the entry price
  against the smile's value of the payoff: the spread, the fit's distance to the quotes, the
  early-exercise premium in an American quote, a held leg's cost. It is no edge, and the number
  says so in its notes (decided 2026-12-01, owner);
- ``cvar``: dollars, the mean of the worst ``tail`` of the outcomes at the first expiration;
- per strike that is short on balance and per breakeven, ``below`` (percent; above is the rest)
  at the settlement of its expiration, and ``touch`` (percent) up to it.

**With legs of a later expiration** the payoff is a curve of the pricing model. The probability
of profit is read on the line through the payoff's scan; the expected P/L and the CVaR are
summed on points of their own, laid out where the probability lies (2026-12-14, WP-1.7R, part
1a; ``s3t.pricing.implied.curve``). On the scan's line they were biased by its step: a calendar
entered at the model's own value said +8.97 dollars where the curve's own sum is 0.00.

**A breakeven at a price of zero is a level, and the smile is not asked for it** (decided
2026-12-10, the backend fix session). Bought shares and calls at a typed net price of nothing
have one. ``below`` there is a value, 0 %: no price lies below zero under any smile, so the
number carries no mark of the smile. ``touch`` there is a reason and no value: the model's own
answer is 0 %, which is its blind spot (no jump, no default) and nothing else. POP is not
marked for it as for a level beyond the fitted strikes. Until then the smile took the logarithm
of 0, and both numbers said that the model gives none.

**What is marked and what is not shown** (PRB-13; decided 2026-12-01 from the study of the fit
on real quotes, requirements, section 3, "WP-1.4, part 2", item 5):

- no value, with the reason: no smile, a settled expiration, no forward, a ticket without an
  option leg (the distribution is an expiration's), a later leg valued at the broker's IV;
- ``unreliable``: the smile is loose, is the surface's fallback, fails its butterfly check
  between the strikes its fit saw (a failure beyond them marks nothing, 2026-12-04) or
  gives a piece of probability below zero; and a CVaR whose tail reaches beyond the fitted
  strikes where the loss still changes with the price;
- ``estimated``: a leg of the ticket is valued by the pricing model; legs of a later
  expiration (their value at the first one is a model's); a level beyond the fitted strikes;
  an expected P/L that still changes beyond them. "Changes" is by more than a cent over the
  width of the fitted range (``s3t.pricing.implied.CENT``; 2026-12-08): the computed slope of a
  flat piece is about 1e-13, and a defined-risk ticket was marked for it.

**What the assumptions say beside the model** (decided 2026-12-03 and 04, built 2026-12-08, the
backend session): an AM-settled expiration settles to the opening settlement price; the parity
forward of American options beyond a year is biased low. The value is the same with or without
them. That a number rests on quotes that no longer trade is said by ``s3t.analysis.ticket``, of
both models.

No percentage chance of early assignment, no Kelly fraction and no edge exist as a kind
(product definition 6.4, "not shown").
"""

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import TYPE_CHECKING, Any

import numpy as np

from s3t.analysis.probability import Kind, LevelOf, Probability
from s3t.pricing import implied as model
from s3t.pricing import svi
from s3t.pricing.parity import PARITY
from s3t.pricing.payoff import Line
from s3t.pricing.surface import SSVI, Marginal, Slice

if TYPE_CHECKING:
    from s3t.analysis.chain import DateFacts
    from s3t.analysis.ticket import Context, Curve, Expiry, LegMark, PayoffFigures

MODEL, VERSION = model.MODEL, model.VERSION
NEGATIVE = 1e-4
"""A piece of probability further below zero than this (a hundredth of a point) is said."""
BROKER = "broker"
ON_THE_EDGE = 1e-9
"""In forward moneyness, a logarithm: a level this near the fit's first or last strike is on
it. A rounding is some 1e-16; two listed strikes lie 1e-4 apart at the least."""
CROSSING = 1e-3
"""A later smile may lie this share below the earlier one before the two are said to cross, at
the least: ``_crossing`` allows what the two fits' own noise explains."""

ABOVE = "above this price: the rest of 100 %"
NO_EDGE = (
    "not an edge: under this distribution a ticket entered at the smile's own value has an "
    "expected P/L of about zero; the number is the entry price against the smile's value of "
    "the payoff (the spread, the fit's distance to the quotes, an early-exercise premium, a "
    "held leg's cost)"
)


def _percent(share: float) -> str:
    return f"{100 * share:.1f} %"


def _fails_inside(w: Callable[[Any], Any], k_min: float, k_max: float) -> bool | None:
    """Whether a smile breaks the butterfly condition between the strikes its fit saw: a total
    variance at or below zero there, or g below the fit's own tolerance. None without such a
    range. The check of a slice looks eight deviations out, into both extrapolations; a failure
    out there marks no number (decided 2026-12-04): a level beyond the fitted strikes is
    ``estimated`` already, and a piece of probability below zero is said by its own rule."""
    if not (math.isfinite(k_min) and math.isfinite(k_max) and k_max > k_min):
        return None
    k = np.linspace(k_min, k_max, svi.N_GRID)
    total, first, second = w(k)
    return bool(total.min() <= 0 or svi.g(k, total, first, second).min() < svi.G_TOL)


def _weak(smile: Slice) -> list[str]:
    """What makes a number read from this smile unreliable."""
    weak: list[str] = []
    if smile.model == SSVI:
        why = "found none" if smile.status == "fail" else "has too few quotes for one"
        weak.append(
            f"the smile of {smile.key} is the surface's shape and not a fit of its own "
            f"(the expiration {why})"
        )
    if smile.loose and smile.atm_iv > 0:
        weak.append(
            f"the smile of {smile.key} misses its quotes by {smile.rmse * 100:.1f} "
            f"volatility points (RMS), {smile.rmse / smile.atm_iv * 100:.1f} % of its "
            "at-the-money IV"
        )
    failed = smile.butterfly is not None and not smile.butterfly.ok
    if failed and _fails_inside(smile.w, smile.k_min, smile.k_max) is not False:
        weak.append(
            f"the smile of {smile.key} fails its butterfly check: its density is below "
            "zero between the strikes its fit saw"
        )
    return weak


BELOW_ZERO = "no price lies below zero: this number reads nothing of the smile"
NEVER_AT_ZERO = "a price of zero is not reached in this model: it has no jump and no default"
"""What ``below`` and ``touch`` say at a level of zero: the one a note of its value, the other
the reason that it has none (decided 2026-12-10)."""

RISK_NEUTRAL = (
    "no risk premium: not a real-world probability. For index puts the risk-neutral chance of "
    "a large fall has historically been above the realised one"
)


@dataclass(frozen=True, eq=False)
class _Smile:
    """The distribution at one date now, and what is to be said of its smile."""

    name: str
    """The key of the expiration, or the date in words."""
    settles_at: datetime | None
    tau: float
    forward: float
    marginal: Marginal
    low: float
    high: float
    """The prices between which the fit saw quotes."""
    weak: tuple[str, ...]
    assumptions: tuple[str, ...]
    fit_at: datetime | None = None
    """UTC, the time of the data of the fit the smile is of."""
    not_live: int = 0
    """The quotes of the smile that were not live at that fit."""
    fitted: tuple[float, float, float] | None = None
    """The forward that ``low`` and ``high`` were made with, and the fit's own range in forward
    moneyness, the logarithms they were made from: what a level is compared with."""

    def outside(self) -> tuple[float, float]:
        return model.outside(self.marginal, self.low, self.high)

    def _side(self, level: float) -> int:
        """Below the strikes the fit saw (-1), among them (0) or above them (1). **Compared in
        the logarithm** (2026-12-14, WP-1.7R, part 1a): the fit keeps its range as logarithms
        against its forward, and its last strike read back as a price lies a float below itself
        in one fit of seven (6600 as 6599.999999999999), so a short strike on it was "above the
        fitted strikes" by the fit's forward alone. ``ON_THE_EDGE`` is the margin of rounding."""
        if self.fitted is None or not level > 0:
            return -1 if level < self.low else 1 if level > self.high else 0
        forward, k_min, k_max = self.fitted
        k = math.log(level / forward)
        if math.isfinite(k_min) and k < k_min - ON_THE_EDGE:
            return -1
        return 1 if math.isfinite(k_max) and k > k_max + ON_THE_EDGE else 0

    def beyond(self, level: float) -> str | None:
        """What is to be said of a level outside the strikes the fit saw."""
        side = self._side(level)
        if side == 0:
            return None
        below, above = self.outside()
        side, share = ("below", below) if side < 0 else ("above", above)
        return (
            f"{level:g} lies {side} the fitted strikes, where the smile is extrapolated "
            f"({_percent(share)} of the probability lies there)"
        )


def _old_fit(name: str, fit_at: datetime | None, at: datetime | None, limit: float) -> list[str]:
    """What is to be said of a smile whose fit is older than it should be (WP-1.5R). The
    surface fits again when a quote changed and, since 2026-12-05, when the fit has reached an
    age; a fit beyond that age and its margin could not be made again (the fit fails, the pool
    is gone). Its IV is kept and the time is today's, which is wrong by the share of the time
    that has passed: the number stays, and says so."""
    if fit_at is None or at is None or not math.isfinite(limit):
        return []
    age = (at - fit_at).total_seconds()
    if age <= limit:
        return []
    minutes = round(age / 60)
    return [
        f"the smile of {name} was fitted at {fit_at:%H:%M:%S} UTC, {minutes} minutes before "
        "these marks, and could not be fitted again: its IV is kept and the time is today's"
    ]


def _prices(forward: float, k_min: float, k_max: float) -> tuple[float, float]:
    low = forward * math.exp(k_min) if math.isfinite(k_min) else 0.0
    high = forward * math.exp(k_max) if math.isfinite(k_max) else math.inf
    return low, high


def _settles_at_the_open(expiry: "Expiry") -> tuple[str, ...]:
    """What is to be assumed of an AM-settled expiration (decided 2026-12-03, owner; built
    2026-12-08, the backend session): it settles to the opening settlement price, which is made
    from the opening trades of the index's members and can differ from the index's first print."""
    if expiry.settlement != "am":
        return ()
    return (
        f"{expiry.key} is AM-settled: it settles to the opening settlement price of "
        f"{expiry.expiration_date.isoformat()}, made from the opening trades of the index's "
        "members, which can differ from the index's first value that morning",
    )


def _biased_low(expiry: "Expiry", smile: Slice) -> tuple[str, ...]:
    """What is to be assumed of a parity forward on American quotes beyond a year (decided
    2026-12-04, owner; built 2026-12-08, the backend session). On SPY and AMD the forwards beyond
    a year lay 17 and 70 basis points below the model's, 0.3 to 0.4 points of P(below the
    forward) (requirements, section 3, "WP-1.4, part 2", item 8): the early exercise of the puts,
    which the forward does not handle. The figures of two symbols on one day are not said of
    another. Said of American options, which is a stock's or an ETF's today, and not of a model
    forward. No American pricer (PRC-10)."""
    if not (expiry.american and smile.forward_source == PARITY and expiry.tau > 1.0):
        return ()
    return (
        f"the forward of {expiry.key} is biased low: it comes from put-call parity on American "
        "quotes, whose puts can be exercised early, and the expiration lies more than a year "
        "away (in a study of SPY and AMD on 2026-11-30, a few tenths of a point of P(below the "
        "forward))",
    )


def _at_expiration(expiry: "Expiry", smile: Slice, at: datetime | None = None) -> _Smile:
    marginal = smile.marginal()
    assert marginal is not None
    source = "the surface's shape (SSVI)" if smile.model == SSVI else "its own fit (SVI)"
    assumptions = (
        f"the risk-neutral distribution of the underlying at the settlement of "
        f"{expiry.key}, from the smile of the application's surface: {source}",
        f"the application's forward ({smile.forward_source}) and its time to the "
        "settlement instant; the smile is kept at each forward moneyness since its fit",
        *_biased_low(expiry, smile),
        *_settles_at_the_open(expiry),
        RISK_NEUTRAL,
        "the value at the settlement only: early exercise and the path are not in it",
    )
    # The strikes the fit saw, as prices: the same ones whoever speaks of them.
    low, high = _prices(smile.forward, smile.k_min, smile.k_max)
    return _Smile(
        expiry.key,
        expiry.settles_at,
        expiry.tau,
        expiry.forward,
        marginal.at(expiry.tau, expiry.forward),
        low,
        high,
        (*_weak(smile), *_old_fit(expiry.key, expiry.smile_at, at, expiry.smile_old_after_s)),
        assumptions,
        expiry.smile_at,
        expiry.smile_not_live,
        (smile.forward, smile.k_min, smile.k_max),
    )


def _crossing(parts: Sequence[Slice]) -> float:
    """The share by which a later smile may lie below an earlier one before the two are said
    to cross: what their fits' own distance to the quotes explains, twice the sum of their RMSE
    as shares of the at-the-money IV (an error of the IV counts twice in the variance), and
    ``CROSSING`` at least. Decided 2026-12-04: a morning and an afternoon expiration of one
    day lie a session apart, 0.1 to 0.5 % of the variance a hundred days out, and crossed by up
    to 0.8 % in a quarter of the fits of real SPX quotes, where this bound was 1.3 to 2.0 %."""
    noise = sum(p.rmse / p.atm_iv for p in parts if p.atm_iv > 0 and math.isfinite(p.rmse))
    return max(CROSSING, 2 * noise)


def at_date(facts: "DateFacts") -> tuple[_Smile | None, str | None]:
    """The distribution at a date that is no expiration (PRB-15), or why there is none: total
    variance linear in time between the smiles of the two expirations around it, at the same
    forward moneyness; before the first one, that smile's IV."""
    found = facts.surface.marginal_at(facts.tau_fit, facts.forward)
    if found is None:
        return None, "no smile around this date: it lies behind the last fitted expiration"
    usable = math.isfinite(facts.forward) and facts.forward > 0 and facts.tau > 0
    if not usable:
        return None, "no forward to this date"
    marginal = found.at(facts.tau, facts.forward)
    parts = [part for _, part in marginal.parts]
    weak = [said for part in parts for said in _weak(part)]
    names = " and ".join(p.key for p in parts)
    weak += _old_fit(names, facts.fit_at, facts.at, facts.old_after_s)
    k_min = max((p.k_min for p in parts if math.isfinite(p.k_min)), default=math.nan)
    k_max = min((p.k_max for p in parts if math.isfinite(p.k_max)), default=math.nan)
    if len(parts) == 2 and k_max > k_min:
        # The slice's own calendar flag looks six deviations out, into both extrapolations
        # (set on half the slices of real chains): here it is asked where both fits saw quotes.
        kk = [k_min + (k_max - k_min) * i / 20 for i in range(21)]
        earlier, later = parts[0].w(kk)[0], parts[1].w(kk)[0]
        if bool((later < earlier * (1 - _crossing(parts))).any()):
            weak.append(
                f"the smiles of {names} cross inside the fitted strikes: the variance "
                "between them is below zero somewhere"
            )
    if not marginal.butterfly().ok and _fails_inside(marginal.w, k_min, k_max) is not False:
        weak.append("the smile mixed for this date fails its butterfly check")
    if facts.earnings is not None:
        weak.append(
            f"an earnings report on {facts.earnings} lies between the expirations around "
            "this date: its variance is spread over the days between them, so the date has "
            "too much or too little of it"
        )
    day = facts.when.date().isoformat()
    how = (
        f"total variance linear in time between the smiles of {names}, at the same forward "
        "moneyness"
        if len(parts) == 2
        else f"before the first expiration: the IV of the smile of {names} at the same "
        "forward moneyness"
    )
    assumptions = (
        f"the risk-neutral distribution of the underlying on {day}, from the application's "
        f"surface: {how}",
        "the forward to the date is the model's (the rate curve, the dividends up to it) "
        "times the basis of the fitted forwards",
        RISK_NEUTRAL,
    )
    low, high = _prices(facts.forward, k_min, k_max)
    smile = _Smile(
        day,
        facts.when,
        facts.tau,
        facts.forward,
        marginal,
        low,
        high,
        tuple(weak),
        assumptions,
        facts.fit_at,
        facts.not_live,
        (facts.forward, k_min, k_max),
    )
    return smile, None


def _smile(expiry: "Expiry | None", at: datetime | None = None) -> tuple[_Smile | None, str | None]:
    """The distribution at an expiration, or why there is none. ``at`` is the time of the
    marks: with it a fit that is older than it should be is said."""
    if expiry is None:
        return None, "the expiration is not open"
    if expiry.settled:
        return None, f"{expiry.key} has settled"
    smile = expiry.smile
    if smile is None or smile.model is None:
        why = expiry.smile_why
        return None, why or f"no smile of {expiry.key} yet: the surface has no fit of it"
    usable = (
        math.isfinite(expiry.tau)
        and expiry.tau > 0
        and math.isfinite(expiry.forward)
        and expiry.forward > 0
        and smile.tau > 0
        and math.isfinite(smile.forward)
        and smile.forward > 0
    )
    if not usable:
        return None, f"no forward or no time to the settlement of {expiry.key}"
    return _at_expiration(expiry, smile, at), None


@dataclass(frozen=True)
class Column:
    """P(below each price) at one instant, as one model gives it (PRB-15)."""

    at: datetime
    values: tuple[float, ...] | None
    """Percent, one per price; None where there is none, and ``reason`` says why."""
    reason: str | None
    interpolated: bool
    """The instant is no expiration: the distribution is mixed from the smiles around it."""
    low: float | None
    high: float | None
    """The prices between which the smiles were fitted; a value outside them is read from an
    extrapolation. None where the model has no such range."""
    unreliable: bool
    notes: tuple[str, ...]
    assumptions: tuple[str, ...]
    fit_at: datetime | None = None
    """UTC, the time of the data of the fit the column was read from; None without values."""
    not_live: int | None = None
    """The quotes of its smiles that were not live at that fit."""


def no_column(at: datetime, reason: str) -> Column:
    return Column(at, None, reason, False, None, None, False, (), ())


def column(at: datetime, prices: Sequence[float], found: _Smile, interpolated: bool) -> Column:
    """The market-implied P(below) of each price at an instant."""
    values = tuple(float(v) * 100 for v in found.marginal.prob_below(list(prices)))
    high = None if math.isinf(found.high) else found.high
    return Column(
        at,
        values,
        None,
        interpolated,
        found.low,
        high,
        bool(found.weak),
        found.weak,
        found.assumptions,
        found.fit_at,
        found.not_live,
    )


def expiration_column(
    at: datetime, prices: Sequence[float], expiry: "Expiry | None", now: datetime | None = None
) -> Column:
    """``now`` is the time of the marks, where the column is asked for a later instant."""
    found, reason = _smile(expiry, now)
    if found is None:
        return no_column(at, reason or "no smile")
    return column(at, prices, found, False)


def date_column(at: datetime, prices: Sequence[float], facts: "DateFacts | str | None") -> Column:
    """``facts`` in words: why no smile around the date may be read (``ChainView.dated``)."""
    if facts is None:
        return no_column(at, "no surface or no price of the underlying yet")
    if isinstance(facts, str):
        return no_column(at, facts)
    found, reason = at_date(facts)
    if found is None:
        return no_column(at, reason or "no smile")
    return column(at, prices, found, True)


def _number(
    kind: Kind,
    at: datetime,
    *,
    value: float | None = None,
    reason: str | None = None,
    estimated: Sequence[str] = (),
    unreliable: Sequence[str] = (),
    notes: Sequence[str] = (),
    assumptions: Sequence[str] = (),
    level: float | None = None,
    level_of: LevelOf | None = None,
    horizon: datetime | None = None,
    of: _Smile | None = None,
) -> Probability:
    """``of`` is the smile the number was read from: it gives the time of its fit."""
    if value is not None and not math.isfinite(value):
        value, reason = None, "the model gives no number here"
    shown = value is not None
    return Probability(
        model=MODEL,
        version=VERSION,
        kind=kind,
        value=value,
        reason=reason,
        at=at,
        iv_at=None,  # nothing of the broker's IV figures is in it
        estimated=shown and bool(estimated),
        unreliable=shown and bool(unreliable),
        notes=(*notes, *estimated, *unreliable) if shown else (),
        assumptions=tuple(assumptions),
        level=level,
        level_of=level_of,
        horizon=horizon,
        fit_at=of.fit_at if shown and of is not None else None,
        not_live=of.not_live if shown and of is not None and of.fit_at is not None else None,
    )


def _later_at_the_brokers_iv(marks: Sequence["LegMark"], horizon: str) -> str | None:
    for m in marks:
        if not m.leg.stock and m.leg.expiration != horizon and m.iv_source == BROKER:
            return (
                "a leg of a later expiration has the broker's IV and not the application's: "
                "its value at the first expiration is not this model's"
            )
    return None


def _levels(
    marks: Sequence["LegMark"], figures: "PayoffFigures"
) -> list[tuple[str, float, LevelOf]]:
    """The prices that get a ``below`` and a ``touch``: each strike that is short on balance
    at its own expiration, each breakeven at the first one, also one at a price of zero. A
    price is named once per expiration."""
    found: dict[tuple[str, float], LevelOf] = {}
    # What is short on balance: a contract's held and new legs together, as the assignment
    # flags take them (2026-12-14, WP-1.7R, part 1a). A held short leg that a new leg closes
    # had its rows.
    net: dict[tuple[str, float, str], int] = {}
    for m in marks:
        contract = m.leg.contract
        if contract is not None:
            net[contract] = net.get(contract, 0) + m.leg.quantity
    for (expiration, strike, _), quantity in net.items():
        if quantity < 0:
            found.setdefault((expiration, float(strike)), "strike")
    if figures.horizon is not None:
        for price in figures.breakevens:
            found.setdefault((figures.horizon, float(price)), "breakeven")
    return [(key, price, what) for (key, price), what in sorted(found.items())]


def probabilities(
    marks: Sequence["LegMark"],
    context: "Context",
    line: Line | None,
    figures: "PayoffFigures | None",
    why_not: str | None,
    estimated: bool,
    tail: float,
    *,
    credited: Sequence[tuple[date, float, bool]] = (),
    curve: "Curve | None" = None,
) -> tuple[Probability, ...]:
    """The market-implied numbers of a ticket. ``line`` and ``figures`` are the payoff at the
    first expiration; without them ``why_not`` says why the ticket has no payoff. ``credited``
    are the dividends that the payoff pays the stock of the ticket, each with its ex-date, its
    cash and whether it is projected: a projected one makes the numbers ``estimated``.
    ``curve`` is the payoff of a ticket with later legs as a function of the price: the
    expected P/L and the CVaR are summed on points of their own, where the probability lies,
    and not on the line through the payoff's scan (2026-12-14, WP-1.7R, part 1a;
    ``s3t.pricing.implied.curve``). The probability of profit stays on the scan's line."""
    at = context.at

    def none(reason: str) -> tuple[Probability, ...]:
        return tuple(_number(kind, at, reason=reason) for kind in ("pop", "expected_pl", "cvar"))

    if line is None or figures is None:
        return none(why_not or "the ticket has no payoff yet")
    if figures.horizon is None:
        return none("no option leg: the distribution is that of an expiration")
    first, reason = _smile(context.expiries.get(figures.horizon), at)
    if first is None:
        return none(reason or "no smile")
    if not line.exact:
        reason = _later_at_the_brokers_iv(marks, figures.horizon)
        if reason is not None:
            return none(reason)

    common: list[str] = []
    if why_not is not None:
        # The payoff has figures and something to say of them: settled legs are left out.
        common.append(f"{why_not}: the number is of the legs that are left")
    if estimated:
        common.append("a leg of the ticket is valued by the pricing model")
    if any(projected for _, _, projected in credited):
        common.append(
            "the stock is credited with a dividend that is projected from the last payment"
        )
    if not line.exact:
        common.append(
            "legs of a later expiration: their value at the first one is the pricing model's, "
            "each at its own IV"
        )
    weak = list(first.weak)
    marginal = first.marginal
    least = model.least_piece(marginal, line)
    if least < -NEGATIVE:
        weak.append(
            f"a part of the payoff has a probability of {100 * least:.2f} % under this smile: "
            "it has arbitrage in it"
        )
    horizon = first.settles_at

    # A breakeven at a price of zero is beyond no fit: nothing of POP rests on the smile there.
    far = [
        said
        for price in figures.breakevens
        if price > 0 and (said := first.beyond(price)) is not None
    ]
    pop = _number(
        "pop",
        at,
        value=100 * model.prob_profit(marginal, line),
        estimated=(*common, *far),
        unreliable=weak,
        assumptions=first.assumptions,
        horizon=horizon,
        of=first,
    )

    sums = None if line.exact or curve is None else model.curve(marginal, line, *curve)
    if sums is None:
        whole = model.part(marginal, line, low=first.low, high=first.high)
    else:
        whole = model.part_of_curve(marginal, sums, low=first.low, high=first.high)
    open_ended = []
    if whole.sloped:
        open_ended.append(
            f"{_percent(whole.outside)} of the probability lies beyond the fitted strikes, "
            "where the P/L still changes with the price"
        )
    mean = _number(
        "expected_pl",
        at,
        value=whole.mean,
        estimated=(*common, *open_ended),
        unreliable=weak,
        notes=(NO_EDGE,),
        assumptions=first.assumptions,
        horizon=horizon,
        of=first,
    )

    if sums is None:
        worst = model.cvar(marginal, line, tail, low=first.low, high=first.high)
    else:
        worst = model.cvar_of_curve(marginal, sums, tail, low=first.low, high=first.high)
    reach = []
    if worst.sloped and worst.outside > 0:
        reach.append(
            f"{_percent(worst.outside)} of the tail lies beyond the fitted strikes, where the "
            "loss still changes with the price: it rests on the extrapolated smile"
        )
    said = [f"the mean of the worst {100 * tail:g} % of the outcomes at the first expiration"]
    if worst.atom > 0 and abs(worst.value - worst.threshold) < model.LEVEL:
        said.append("the worst outcomes are all the same result: a flat part of the payoff")
    risk = _number(
        "cvar",
        at,
        value=worst.value,
        estimated=common,
        unreliable=(*weak, *reach),
        notes=said,
        assumptions=first.assumptions,
        horizon=horizon,
        of=first,
    )
    return (pop, mean, risk, *_at_levels(marks, context, figures, first, common))


def _at_levels(
    marks: Sequence["LegMark"],
    context: "Context",
    figures: "PayoffFigures",
    first: _Smile,
    common: Sequence[str],
) -> list[Probability]:
    at, spot = context.at, context.spot
    smiles: dict[str, tuple[_Smile | None, str | None]] = {first.name: (first, None)}
    out: list[Probability] = []
    for key, price, what in _levels(marks, figures):
        if key not in smiles:
            smiles[key] = _smile(context.expiries.get(key), at)
        smile, reason = smiles[key]
        if smile is None:
            for kind in ("below", "touch"):
                out.append(_number(kind, at, reason=reason, level=price, level_of=what))
            continue
        horizon = smile.settles_at
        if not price > 0:
            # A level at a price of zero: the smile is not asked (its moneyness is a logarithm).
            # The fit's time stays on the value, so that the page judges the row as the others.
            out.append(
                _number(
                    "below",
                    at,
                    value=0.0,
                    estimated=common,
                    notes=(BELOW_ZERO, ABOVE),
                    assumptions=("the price of the underlying is never below zero",),
                    level=price,
                    level_of=what,
                    horizon=horizon,
                    of=smile,
                )
            )
            out.append(
                _number(
                    "touch", at, reason=NEVER_AT_ZERO, level=price, level_of=what, horizon=horizon
                )
            )
            continue
        far = smile.beyond(price)
        estimated = (*common, *([far] if far else []))
        below = float(smile.marginal.prob_below(price))
        out.append(
            _number(
                "below",
                at,
                value=100 * below,
                estimated=estimated,
                unreliable=smile.weak,
                notes=(ABOVE,),
                assumptions=smile.assumptions,
                level=price,
                level_of=what,
                horizon=horizon,
                of=smile,
            )
        )
        sigma = float(smile.marginal.iv(price))
        if not (math.isfinite(spot) and spot > 0):
            reason = "the underlying has no price"
            out.append(
                _number("touch", at, reason=reason, level=price, level_of=what, horizon=horizon)
            )
            continue
        out.append(
            _number(
                "touch",
                at,
                value=100 * model.touch(spot, smile.forward, smile.tau, price, sigma),
                estimated=estimated,
                unreliable=smile.weak,
                assumptions=(
                    f"the chance that the underlying trades at this price at some time before "
                    f"the settlement of {key}",
                    "a constant volatility, the IV of the application's smile at this price, "
                    "and the drift of the application's forward: risk-neutral",
                    "no jump and no change of volatility: real paths can touch more often",
                ),
                level=price,
                level_of=what,
                horizon=horizon,
                of=smile,
            )
        )
    return out


__all__ = (
    "BELOW_ZERO",
    "MODEL",
    "NEVER_AT_ZERO",
    "NO_EDGE",
    "VERSION",
    "Column",
    "at_date",
    "date_column",
    "expiration_column",
    "no_column",
    "probabilities",
)
