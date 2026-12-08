"""The platform mode of a ticket: the replica of Tastytrade's POP, P50 and CVaR, fed with the
broker's own figures (PRC-12, PRB-01 to PRB-03, PRB-13, GEN-06; WP-1.4, part 1).

The rules are ``s3t.pricing.tastytrade_replica``. This module gathers their inputs from a
ticket's evaluation and says what comes out, or why nothing does.

**The inputs are the broker's, never the application's** (decided 2026-11-29, owner): the mid
of the underlying's quote, the broker's IV of the ticket's expiration, its IV index, its IV of
each contract, the wall clock, the limit of the ticket, and the rate as a setting. Not read: the
application's own IV of a leg, the surface, the forward, the rate curve, the settlement
instant. The market-implied model (part 2) takes exactly those. The two are meant to differ, and
every number names its model.

**It models one broker's platform** and says so in the model's name. The inputs come through
the broker interface under neutral names (``MarketMetrics.iv_index``, ``ExpirationIV.iv``,
``Greeks.iv``), so any broker that states them feeds it (GEN-09).

**What is not computed, with the reason on the number:**

- the replica has no rule for a stock leg, a held leg, legs of several expirations, or a
  contract of other than 100 shares: nothing is computed for such a ticket;
- POP needs the broker's IV of the expiration, the simulation the broker's IV index and its IV
  of every leg. Where one is missing there is no number: the application's own IV does not stand
  in, the inputs stay apart;
- the platform shows no P50 and no CVaR for an index option and for a ticket that expires
  today, so none is computed (PRB-13).

**What is marked.** ``estimated``: the ticket has a leg that the pricing model values, or the
underlying has no two-sided quote and its last trade stands in for the mid. ``unreliable``, by
``tt/FINDINGS.md``: a simulation run at a weekend (the platform starts at the next trading
day), a horizon beyond a year, a CVaR below about 300 dollars a unit of the order that is not
the ticket's maximum loss, and an ex-dividend date inside the life of the ticket (per unit and
the ex-dividend date since 2026-12-05, WP-1.5R). And an AM-settled expiration, whose rule of
time nobody compared with the platform (decided 2026-12-03; built 2026-12-08).

**The simulation** runs in the process pool on its own cadence (``s3t.analysis.tickets``), so a
P50 or a CVaR has its own time of data. Until the first run of a revision it says "not computed
yet". It is seeded by one setting for every ticket and revision: the numbers move only with the
inputs, an edit changes them by the edit alone, and two tickets share their random numbers.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import TYPE_CHECKING

from s3t.analysis.probability import Kind, Probability
from s3t.analysis.replica_task import PLATFORM_ZONE, Inputs, Rules, Simulated, pop
from s3t.pricing import tastytrade_replica as rules_of

if TYPE_CHECKING:
    from s3t.analysis.ticket import Context, Expiry, LegMark, PayoffFigures, Totals

MODEL, VERSION = rules_of.MODEL, rules_of.VERSION
NOT_YET = "not computed yet"
MAX_LOSS_WITHIN = 3.0
"""Dollars a unit of the order: a CVaR this near the maximum loss is the maximum loss."""


@dataclass(frozen=True)
class Outcome:
    """One run of the simulation: what it took and what it gave."""

    revision: int
    inputs: Inputs
    iv_at: datetime | None
    estimated: bool
    notes: tuple[str, ...]
    result: Simulated
    session_open: datetime | None = None
    """The open of the session that was under way when the run's inputs were taken."""
    unchecked: tuple[str, ...] = ()
    """What of the run's ticket the replica was not checked on (:attr:`Gathered.unchecked`)."""


@dataclass(frozen=True)
class Gathered:
    """The replica's inputs of a ticket, or why it has none."""

    inputs: Inputs | None
    reason: str | None
    """Why nothing is computed for this ticket."""
    symbols: tuple[str, ...]
    """Of the legs, for the words about one of them."""
    index: bool
    iv_at: datetime | None
    estimated: bool
    notes: tuple[str, ...]
    """What is to be said of the inputs."""
    unchecked: tuple[str, ...] = ()
    """What of this ticket the replica was not checked on against the platform: every number
    of it is ``unreliable``. An ex-dividend date inside the life (WP-1.5R)."""


def gather(
    marks: Sequence["LegMark"], totals: "Totals", context: "Context", estimated: bool
) -> Gathered:
    """The replica's inputs from the marks of a ticket. Only the broker's figures are read."""

    def nothing(reason: str) -> Gathered:
        return Gathered(None, reason, (), context.kind == "index", context.iv_at, estimated, ())

    if not marks:
        return nothing("the ticket has no legs")
    if any(m.leg.stock for m in marks):
        return nothing("the replica has no rule for a stock leg")
    if any(m.leg.held for m in marks):
        return nothing("the replica has no rule for a held leg")
    keys = sorted({m.leg.expiration for m in marks if m.leg.expiration is not None})
    if len(keys) != 1:
        return nothing(f"the replica covers one expiration; the ticket has {len(keys)}")
    if any(m.multiplier != 100.0 for m in marks):
        return nothing("the replica counts 100 shares a contract")
    expiry = context.expiries.get(keys[0])
    if expiry is None:
        return nothing("the expiration is not open")
    if not (math.isfinite(context.spot) and context.spot > 0):
        return nothing("the underlying has no price")
    if not math.isfinite(totals.limit):
        return nothing("the ticket has no price yet")
    notes: list[str] = []
    if estimated:
        notes.append("a leg of the ticket is valued by the pricing model")
    if context.spot_source != "quote":
        if context.kind == "index":
            notes.append("an index has no quote: its last value is the price")
        else:
            notes.append("the underlying has no two-sided quote: its last trade stands in")
            estimated = True
    units = max(totals.units, 1)
    legs = tuple(
        (
            m.leg.quantity / units,
            float(m.leg.strike or 0.0),
            "C" if m.leg.right == "call" else "P",
            m.broker_iv if math.isfinite(m.broker_iv) and m.broker_iv > 0 else None,
        )
        for m in marks
    )
    inputs = Inputs(
        legs=legs,
        limit=totals.limit,
        mid=totals.mid,
        spot=context.spot,
        expiry_iv=expiry.broker_iv if math.isfinite(expiry.broker_iv) else None,
        iv_index=context.iv_index,
        now=context.at,
        expiry=expiry.expiration_date,
        quantity=units,
        multiplier=100.0,
    )
    symbols = tuple(m.symbol or "a leg" for m in marks)
    return Gathered(
        inputs,
        None,
        symbols,
        context.kind == "index",
        context.iv_at,
        estimated,
        tuple(notes),
        (*_ex_dividend(expiry, context.today), *_am_settled(expiry)),
    )


def _am_settled(expiry: "Expiry") -> tuple[str, ...]:
    """What is to be said of an AM-settled expiration (decided 2026-12-03, owner; built
    2026-12-08, the backend session). The replica counts the time to 16:00 New York on the
    expiration day, 6.5 hours past the settlement at the open, and ``tt`` holds no capture of an
    AM-settled ticket: nobody compared that rule with the platform. The replica is not changed;
    the settlement marks the numbers and is no input of it, as the schedule of
    :func:`_ex_dividend` is none."""
    if expiry.settlement != "am":
        return ()
    return (
        f"{expiry.key} is AM-settled: the replica counts the time to 16:00 New York on the "
        "expiration day, and the platform's rule of time was not compared for an AM-settled "
        "expiration",
    )


def _ex_dividend(expiry: "Expiry", today: date) -> tuple[str, ...]:
    """What is to be said of an ex-dividend date inside the life of the ticket (WP-1.5R).
    ``tt/FINDINGS.md``: no captured ticket has one, but the one-year tickets, and "dividends
    inside the simulation" are unknown. The schedule is the application's (the broker's last
    payment, repeated): it marks the numbers and is no input of the replica, as the session of
    :func:`_old_figures` is none. A holiday on a weekday is not marked: the findings state it
    as an ordinary weekday of the platform, seen on three captures."""
    ahead = sorted(day for day, _, _ in expiry.ex_dividends if day > today)
    if not ahead:
        return ()
    return (
        f"a dividend goes ex on {ahead[0].isoformat()}, inside the life of the ticket: "
        "dividends were not checked against the platform",
    )


def simulation_need(found: Gathered) -> str | None:
    """Why the simulation cannot run on these inputs; None when it can."""
    inputs = found.inputs
    if inputs is None:
        return found.reason
    if found.index:
        return "the platform shows no P50 and no CVaR for an index option"
    if (inputs.expiry - _today(inputs.now)).days < 1:
        return "the platform shows no P50 and no CVaR for a ticket that expires today"
    if inputs.iv_index is None:
        return "the broker states no IV index of the underlying"
    without = [s for s, leg in zip(found.symbols, inputs.legs, strict=True) if leg[3] is None]
    if without:
        return "the broker states no IV of " + ", ".join(without)
    return None


def signature(inputs: Inputs, rules: Rules, clock_step: float) -> tuple[object, ...]:
    """What a run of the simulation hangs on. Two equal signatures give the same numbers but
    for the clock within one step: the replica's time moves on a weekday until 16:00 New York
    and stands still after it and at a weekend."""
    at = inputs.now.astimezone(PLATFORM_ZONE)
    step: int = -1
    if at.weekday() < 5 and at.hour < 16:
        step = int((at.hour * 3600 + at.minute * 60 + at.second) // clock_step)
    start: float | None = inputs.mid if rules.cvar_start == "mid" else inputs.limit
    if start != start:
        # No mid: NaN never equals itself, and the run was made again at every turn (found
        # 2026-12-05).
        start = None
    return (
        inputs.legs,
        start,
        inputs.spot,
        inputs.iv_index,
        inputs.expiry,
        inputs.quantity,
        inputs.multiplier,
        at.date(),
        step,
    )


def _today(now: datetime) -> date:
    return now.astimezone(PLATFORM_ZONE).date()


def _number(
    kind: Kind,
    found: Gathered,
    rules: Rules,
    *,
    at: datetime,
    value: float | None = None,
    reason: str | None = None,
    unreliable: tuple[str, ...] = (),
    simulated: bool = False,
    iv_at: datetime | None = None,
    estimated: bool | None = None,
    notes: tuple[str, ...] | None = None,
) -> Probability:
    said = found.notes if notes is None else notes
    return Probability(
        model=MODEL,
        version=VERSION,
        kind=kind,
        value=value,
        reason=reason,
        at=at,
        iv_at=iv_at,
        estimated=found.estimated if estimated is None else estimated,
        unreliable=bool(unreliable),
        notes=(*said, *unreliable),
        assumptions=_assumptions(kind, rules),
        paths=rules.paths if simulated else None,
        seed=rules.seed if simulated else None,
    )


def _assumptions(kind: Kind, rules: Rules) -> tuple[str, ...]:
    rate = f"a drift and discount rate of {100 * rules.rate:.2f} % a year"
    replica = f"a replica of Tastytrade's platform, version {VERSION}"
    if kind == "pop":
        return (
            replica,
            "the price at expiry is lognormal at the broker's IV of the expiration",
            rate,
            "time by the wall clock to 16:00 New York on the expiration day",
            "from the mid of the underlying and the limit of the ticket; a profit of at least "
            "0.01 a share",
            f"fit to the platform: {rules_of.ERROR_POP}",
        )
    common = (
        replica,
        "daily paths of the underlying at the broker's IV index, from its mid",
        "each leg valued by Black-Scholes at the broker's IV of its contract",
        rate,
        f"{rules.paths:,} paths, seed {rules.seed}",
    )
    target = f"{100 * rules.target:.0f} %"
    if kind == "p50":
        return (
            *common,
            f"a path is closed when its gain reaches {target} of the model's price at the IV index",
            f"fit to the platform: {rules_of.ERROR_P50}",
        )
    start = "the mid" if rules.cvar_start == "mid" else "the limit"
    return (
        *common,
        f"the mean of the worst {100 * rules.tail:g} % of the paths' results, counted from "
        f"{start}; a path is closed at a gain of {target}",
        f"fit to the platform: {rules_of.ERROR_CVAR}",
    )


def _old_figures(iv_at: datetime | None, session_open: datetime | None) -> tuple[str, ...]:
    """What is to be said of the broker's IV figures when they are older than the session under
    way (2026-12-01, WP-1.4, part 2). The broker renews them about every half hour of a
    session and not outside one, so for the first minutes of a day the platform mode rests on
    the figures of the session before (seen on 2026-11-30: 18 to 26 minutes). The session is
    the application's calendar's: it marks the number and is no input of the replica."""
    if iv_at is None or session_open is None or iv_at >= session_open:
        return ()
    stamp = iv_at.astimezone(PLATFORM_ZONE).strftime("%Y-%m-%d %H:%M")
    return (
        f"the broker's IV figures are of an earlier session ({stamp} New York): it has not "
        "renewed them since today's open",
    )


def _far(inputs: Inputs) -> tuple[str, ...]:
    days = (inputs.expiry - _today(inputs.now)).days
    if days > rules_of.UNCHECKED_DAYS:
        return ("a horizon beyond a year was not checked against the platform",)
    return ()


def probabilities(
    marks: Sequence["LegMark"],
    totals: "Totals",
    context: "Context",
    estimated: bool,
    rules: Rules,
) -> tuple[Probability, ...]:
    """POP, and P50 and CVaR as "not computed yet" or with the reason why they are not shown.
    The service puts the simulation's numbers in their place (:func:`with_simulation`)."""
    found = gather(marks, totals, context, estimated)
    at = context.at
    need = simulation_need(found)
    waiting = tuple(
        _number(kind, found, rules, at=at, reason=need or NOT_YET) for kind in ("p50", "cvar")
    )
    inputs = found.inputs
    if inputs is None:
        return (_number("pop", found, rules, at=at, reason=found.reason), *waiting)
    if inputs.expiry_iv is None:
        reason = "the broker states no IV of this expiration"
        return (_number("pop", found, rules, at=at, reason=reason), *waiting)
    try:
        value = pop(inputs, rules)
    except ValueError:
        reason = "the platform's clock is past 16:00 New York on the expiration day"
        return (_number("pop", found, rules, at=at, reason=reason), *waiting)
    weak = (*_far(inputs), *_old_figures(found.iv_at, context.session_open), *found.unchecked)
    first = _number("pop", found, rules, at=at, value=value, unreliable=weak, iv_at=found.iv_at)
    return (first, *waiting)


def below(
    prices: Sequence[float], context: "Context", key: str, rules: Rules
) -> tuple[tuple[float, ...] | None, str | None, tuple[str, ...]]:
    """The platform model's probability, in percent, that the underlying is below each price at
    an expiration (PRB-15, "from the selected model"; decided 2026-12-01, owner): the values, or
    why there are none, and what makes them unreliable.

    No rule is derived for it. The replica's own POP of one long put struck a cent above a price,
    at a limit of zero, is the probability of a profit of at least a cent: of a price below the
    price. So this is the distribution that the platform's POP is summed from: one flat IV, the
    broker's of the expiration, the replica's rate, the wall clock to 16:00 New York. It is not
    a figure the platform was seen to show. A test pins the identity, so that a new version of
    the replica that breaks it says so."""
    expiry = context.expiries.get(key)
    if expiry is None:
        return None, "the expiration is not open", ()
    if not (math.isfinite(context.spot) and context.spot > 0):
        return None, "the underlying has no price", ()
    if not (math.isfinite(expiry.broker_iv) and expiry.broker_iv > 0):
        return None, "the broker states no IV of this expiration", ()
    try:
        values = tuple(
            rules_of.pop(
                [rules_of.Leg(1.0, price + rules_of.PROFIT_MIN, "P")],
                0.0,
                context.spot,
                expiry.broker_iv,
                context.at,
                expiry.expiration_date,
                zone=PLATFORM_ZONE,
                rate=rules.rate,
            )
            for price in prices
        )
    except ValueError:
        return None, "the platform's clock is past 16:00 New York on the expiration day", ()
    days = (expiry.expiration_date - _today(context.at)).days
    weak = ("a horizon beyond a year was not checked against the platform",)
    weak = weak if days > rules_of.UNCHECKED_DAYS else ()
    old = _old_figures(context.iv_at, context.session_open)
    return values, None, (*weak, *old, *_am_settled(expiry))


BELOW_ASSUMPTIONS = (
    f"the distribution behind the POP of a replica of Tastytrade's platform, version {VERSION}: "
    "not a figure the platform was seen to show",
    "the price at expiry is lognormal at the broker's IV of the expiration, one IV for every "
    "price: no smile and no skew",
    "time by the wall clock to 16:00 New York on the expiration day, from the mid of the "
    "underlying",
)


def with_simulation(
    numbers: tuple[Probability, ...],
    outcome: Outcome | None,
    revision: int,
    rules: Rules,
    figures: "PayoffFigures | None",
) -> tuple[Probability, ...]:
    """The numbers with the latest run of the simulation in place of "not computed yet". A run
    of another revision is not used, and a number that says why it is not shown stays."""
    if outcome is None or outcome.revision != revision:
        return numbers
    result, inputs = outcome.result, outcome.inputs
    found = Gathered(inputs, None, (), False, outcome.iv_at, outcome.estimated, outcome.notes)
    weak = [
        *_far(inputs),
        *_old_figures(outcome.iv_at, outcome.session_open),
        *outcome.unchecked,
    ]
    if _today(inputs.now).weekday() >= 5:
        weak.append(
            "computed at a weekend: the platform starts its simulation at the next trading day"
        )
    out: list[Probability] = []
    for number in numbers:
        if number.model != MODEL or number.reason != NOT_YET:
            out.append(number)
            continue
        value = result.p50 if number.kind == "p50" else result.cvar
        if value is None:  # legs that cancel: the replica has no reference price
            reason = "the legs cancel: the replica has no reference price"
            out.append(_number(number.kind, found, rules, at=inputs.now, reason=reason))
            continue
        if number.kind == "cvar" and rules.cvar_start == "mid" and not math.isfinite(inputs.mid):
            reason = "the ticket has no mid, and the CVaR is counted from the mid"
            out.append(_number(number.kind, found, rules, at=inputs.now, reason=reason))
            continue
        marks = list(weak)
        # Per unit of the order (decided 2026-12-05, WP-1.5R): the findings took the limit on
        # orders of one contract and found the CVaR proportional to the quantity. Until then
        # it was taken on the whole order: -108 at one unit was marked, -1,077 at ten was not.
        units = max(inputs.quantity, 1)
        if number.kind == "cvar" and abs(value) / units < rules_of.UNRELIABLE_CVAR:
            worst = None if figures is None or figures.loss_unlimited else figures.max_loss
            if worst is None or abs(value - worst) / units > MAX_LOSS_WITHIN:
                marks.append(
                    "below about 300 dollars a unit the replica's CVaR is not reliable, unless "
                    "it is the maximum loss"
                )
        out.append(
            _number(
                number.kind,
                found,
                rules,
                at=inputs.now,
                value=value,
                unreliable=tuple(marks),
                simulated=True,
                iv_at=outcome.iv_at,
            )
        )
    return tuple(out)
