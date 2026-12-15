"""A ticket and its evaluation on the wire (``ticket.proto``; WP-1.3).

The rules of ``market.proto`` hold: a number that is missing is unset, an instant is microseconds
since 1970 in UTC as a double. What is unlimited is a flag and no number (PRC-08).
"""

import math
from datetime import datetime

from s3t.analysis.probability import Assignment, Probability
from s3t.analysis.ticket import BROKER, OWN, SURFACE, SURFACE_LOOSE, Evaluation, LegMark
from s3t.analysis.tickets import GridBounds, Selection
from s3t.api.rows import micros
from s3t.wire.v1 import ticket_pb2 as wire
from s3t.wire.v1.chain_pb2 import (
    GREEKS_SOURCE_BROKER,
    GREEKS_SOURCE_NONE,
    GREEKS_SOURCE_OWN,
    GREEKS_SOURCE_SURFACE,
    GreeksSource,
)

_IV: dict[str, wire.IvSource] = {
    OWN: wire.IV_SOURCE_OWN,
    BROKER: wire.IV_SOURCE_BROKER,
    SURFACE: wire.IV_SOURCE_SURFACE,
    SURFACE_LOOSE: wire.IV_SOURCE_SURFACE_LOOSE,
}
_GREEKS: dict[str, GreeksSource] = {
    OWN: GREEKS_SOURCE_OWN,
    BROKER: GREEKS_SOURCE_BROKER,
    SURFACE: GREEKS_SOURCE_SURFACE,
}
_RIGHTS: dict[str | None, wire.TicketRight] = {
    "call": wire.TICKET_RIGHT_CALL,
    "put": wire.TICKET_RIGHT_PUT,
}


def _optional(x: float) -> float | None:
    return x if math.isfinite(x) else None


def _instant(at: datetime | None) -> float | None:
    return None if at is None else micros(at)


def leg_message(mark: LegMark) -> wire.TicketLeg:
    leg = mark.leg
    return wire.TicketLeg(
        quantity=leg.quantity,
        stock=leg.stock,
        expiration=leg.expiration or "",
        strike=leg.strike,
        right=_RIGHTS.get(leg.right, wire.TICKET_RIGHT_UNSPECIFIED),
        held=leg.held,
        cost=leg.cost,
        symbol=mark.symbol or "",
        multiplier=mark.multiplier,
        date="" if mark.expiration_date is None else mark.expiration_date.isoformat(),
        settles_at_us=_instant(mark.settles_at),
        bid=_optional(mark.bid),
        ask=_optional(mark.ask),
        mid=_optional(mark.mid),
        iv=_optional(mark.iv),
        iv_source=_IV.get(mark.iv_source, wire.IV_SOURCE_NONE),
        delta=_optional(mark.delta),
        gamma=_optional(mark.gamma),
        theta=_optional(mark.theta),
        vega=_optional(mark.vega),
        greeks_source=_GREEKS.get(mark.greeks_source, GREEKS_SOURCE_NONE),
        stale=mark.stale,
        entry=_optional(mark.entry),
        extrinsic=_optional(mark.extrinsic),
        note=mark.note or "",
        estimated=mark.estimated,
        received_us=_instant(mark.received_at),
        out=leg.out,
    )


_KIND = {
    "pop": wire.PROBABILITY_KIND_POP,
    "p50": wire.PROBABILITY_KIND_P50,
    "cvar": wire.PROBABILITY_KIND_CVAR,
    "expected_pl": wire.PROBABILITY_KIND_EXPECTED_PL,
    "below": wire.PROBABILITY_KIND_BELOW,
    "touch": wire.PROBABILITY_KIND_TOUCH,
}
_LEVEL: dict[str | None, wire.ProbabilityLevel] = {
    "strike": wire.PROBABILITY_LEVEL_STRIKE,
    "breakeven": wire.PROBABILITY_LEVEL_BREAKEVEN,
}
_STATE: dict[str | None, wire.AssignmentState] = {
    "low": wire.ASSIGNMENT_STATE_LOW,
    "watch": wire.ASSIGNMENT_STATE_WATCH,
    "high": wire.ASSIGNMENT_STATE_HIGH,
}


def probability_message(number: Probability) -> wire.Probability:
    """One number of one model (GEN-06). A value that is no number is unset, with its reason."""
    return wire.Probability(
        model=number.model,
        version=number.version,
        kind=_KIND[number.kind],
        value=None if number.value is None else _optional(number.value),
        reason=number.reason or "",
        data_time_us=micros(number.at),
        iv_time_us=_instant(number.iv_at),
        estimated=number.estimated,
        unreliable=number.unreliable,
        note=number.notes,
        assumption=number.assumptions,
        paths=number.paths,
        seed=number.seed,
        level=number.level,
        level_of=_LEVEL.get(number.level_of, wire.PROBABILITY_LEVEL_UNSPECIFIED),
        horizon_us=_instant(number.horizon),
        fit_at_us=_instant(number.fit_at),
        not_live=number.not_live,
    )


def assignment_message(flag: Assignment) -> wire.Assignment:
    """The early-assignment flag of one short option (PRB-06)."""
    return wire.Assignment(
        symbol=flag.symbol or "",
        expiration=flag.expiration,
        strike=flag.strike,
        right=_RIGHTS.get(flag.right, wire.TICKET_RIGHT_UNSPECIFIED),
        contracts=flag.contracts,
        state=_STATE.get(flag.state, wire.ASSIGNMENT_STATE_UNSPECIFIED),
        reason=flag.reason or "",
        dollars=flag.dollars,
        extrinsic=flag.extrinsic,
        ex_date="" if flag.ex_date is None else flag.ex_date.isoformat(),
        estimated=flag.estimated,
        note=flag.notes,
    )


def ticket_message(found: Evaluation, bounds: GridBounds) -> wire.Ticket:
    """The whole ticket. ``bounds``: what the service lets a question about it ask."""
    ticket, totals, figures, margin = found.ticket, found.totals, found.payoff, found.margin
    payoff = None
    if figures is not None:
        payoff = wire.TicketPayoff(
            horizon=figures.horizon or "",
            horizon_us=_instant(figures.horizon_at),
            exact=figures.exact,
            max_profit=None if figures.profit_unlimited else _optional(figures.max_profit),
            max_loss=None if figures.loss_unlimited else _optional(figures.max_loss),
            profit_unlimited=figures.profit_unlimited,
            loss_unlimited=figures.loss_unlimited,
            breakeven=figures.breakevens,
            at_zero=figures.at_zero,
        )
    return wire.Ticket(
        id=ticket.id,
        underlying=ticket.underlying,
        revision=ticket.revision,
        name=ticket.body.name,
        generated_name=found.generated_name,
        strategy=found.strategy,
        limit=ticket.body.limit,
        basis=wire.TICKET_BASIS_NOW if ticket.body.basis == "now" else wire.TICKET_BASIS_COST,
        created_us=micros(ticket.created_at),
        updated_us=micros(ticket.updated_at),
        data_time_us=micros(found.at),
        spot=_optional(found.spot),
        spot_source=found.spot_source,
        # Every leg of the record, the legs that do not count among them: the page makes its
        # record from this list (WP-1.6Z).
        leg=[leg_message(mark) for mark in found.rows],
        totals=wire.TicketTotals(
            units=totals.units,
            per=totals.per,
            mid=_optional(totals.mid),
            natural=_optional(totals.natural),
            limit=_optional(totals.limit),
            limit_entered=totals.limit_entered,
            pnl=_optional(totals.pnl),
            extrinsic=_optional(totals.extrinsic),
            delta=_optional(totals.delta),
            gamma=_optional(totals.gamma),
            theta=_optional(totals.theta),
            vega=_optional(totals.vega),
        ),
        payoff=payoff,
        margin=wire.TicketMargin(
            requirement=_optional(margin.requirement),
            effect=_optional(margin.effect),
            method=margin.method,
            note=margin.note or "",
        ),
        european_formula=found.european_formula,
        note=found.notes,
        estimated=found.estimated,
        probability=[probability_message(number) for number in found.probabilities],
        assignment=[assignment_message(flag) for flag in found.assignments],
        dividend=[
            wire.TicketDividend(ex_date=ex.isoformat(), cash=cash, projected=projected)
            for ex, cash, projected in found.dividends
        ],
        spot_received_us=_instant(found.spot_received_at),
        grid_bounds=wire.TicketGridBounds(
            prices=bounds.prices, dates=bounds.dates, values=bounds.values
        ),
    )


def selection_message(selection: Selection) -> wire.Selection:
    return wire.Selection(symbol=selection.symbol or "", ticket=selection.ticket or "")
