"""Numbers of a ticket at one date from the distribution that the fitted smile implies: the
market-implied model (PRB-01, PRB-04, PRB-05; decided 2026-12-01, WP-1.4, part 2).

New here; nothing is ported. The model is the risk-neutral distribution of the underlying at a
date, :class:`s3t.pricing.surface.Marginal`, and a P/L at that date that is a broken line in the
price (:class:`s3t.pricing.payoff.Line`).

**No simulation and no quadrature** (PRB-04). On one piece of the line the P/L is
``y0 + b (S - x0)``, so its part of an expectation needs two things of the smile at the ends of
the piece, both closed forms (``surface.masses``):

    Q(x) = P(S < x)            M(x) = E[S; S < x]
    E[P/L; x0 < S < x1] = y0 (Q(x1) - Q(x0)) + b (M(x1) - M(x0) - x0 (Q(x1) - Q(x0)))

Above the last point the line goes on with its slope, and the piece ends at infinity, where
Q is 1 and M is the forward. A sum over pieces is exact for a line; a curve (legs of several
expirations) is taken as the line through its points.

**The sums of a curve are made on points that lie where the probability lies** (decided
2026-12-14, WP-1.7R, part 1a; :func:`curve`). The scan of the payoff steps half a percent of the
price, about four steps a standard deviation at seven days, and a chord lies above a curve that
bends upwards: a long call calendar at the money at 6,000, 7 against 14 days, entered at the
model's own value, said an expected P/L of +8.97 dollars where the curve's own sum is 0.00, and
near the model's value the sign of the number was the scan's. So the expected P/L and the CVaR
of a curve are summed on a line of their own: ``PER_DEVIATION`` points a standard deviation of
the distribution, ``DEVIATIONS`` each way of the forward, and a quarter of a deviation apart
out to ``FAR`` beyond that, laid out between the strikes so that every strike is a point. The
sum is made on these points and on every second one of them, and the two are combined as 4/3 of
the first less 1/3 of the second: the chord's error falls with the square of the step, and the
combination takes its leading part out. The probability of profit stays on the scan's line,
whose crossings are refined: it did not have the fault.

- **Probability of profit:** one less the probability of a P/L at or below the line's own
  threshold of a profit (``Line.zero``), which the payoff's figures and breakevens read too.
- **Expected P/L:** the sum over all pieces. Under this measure a ticket that was entered at the
  smile's own value has an expected P/L of about zero by construction (the interest on the
  premium is what is left), so the number is the entry price against the smile's value of the
  payoff, and no edge.
- **CVaR** at a tail (5 %): the mean of the worst outcomes that together have the tail's
  probability, by the usual definition with an atom: with the threshold q the smallest level
  whose probability of a P/L at or below it reaches the tail,

      CVaR = (E[P/L; P/L < q] + q (tail - P(P/L < q))) / tail

  A flat piece of the line is an atom of the P/L: a defined-risk ticket whose maximum loss has
  more than the tail's probability has that loss as its CVaR. The threshold is looked for among
  the values at the points first, where the probability jumps, and by a root search only
  between two of them, where it does not.

  **The level that the search finds is a rounding off, and the value does not hang on it**
  (2026-12-10, the backend fix session). The formula is ``q - E[(q - P/L)+] / tail``, which is
  largest at the true level: at a level a little beside it the value is lower by no more than
  that distance times the excess over the tail. So the outcomes below the found level may hold
  more than the tail, and what they hold too much is counted out at the level. Until that day
  it was cut off at zero: on a piece whose two ends lay a float apart the search could not
  come nearer than the whole piece, and the mean of the worst outcomes came out above their
  level, or below the least value of the line.

  **The two ends of a piece that lie less than** ``LEVEL`` **apart are one level,** and the
  piece is flat (decided the same day): the P/L of a flat piece is computed and its two ends
  differ by a float or a few. Without the rule such a piece is no atom, the tail says an atom
  of zero, and its share outside the fitted strikes is counted without the atom's part.

  **Values within** ``LEVEL`` **are one level over the whole line** (decided 2026-12-14,
  WP-1.7R, part 1a; :func:`levelled`). The rule of the two ends joined one piece only: the kink
  beside a flat piece has a value some floats away from the piece, so at 3, 50 or 100 contracts
  the worst outcomes of a credit spread were two levels a float apart, the mean lay up to
  3.4e-7 dollars above its level, and the note that they are all one result was lost. Two flat
  pieces a float apart (the wings of an iron condor) were two atoms, and the tail named that of
  one. Every sum of this module is made on the levelled line; a value moves by less than
  ``LEVEL``.
- **Touch** (PRB-05): the probability that the price reaches a level before the date, in closed
  form for a constant volatility (the level's own IV on the smile) and the drift of the
  forward. It is the reflection principle of a Brownian motion with drift; it knows no smile
  dynamics and no jump.

The probabilities of the smile are not clipped inside a sum: a smile is accepted with its
butterfly function down to ``svi.G_TOL``, so a piece can come out a little below zero, and a
clip would break the exactness of the sums. :func:`least_piece` says how far below; the caller
marks a number then. What is returned is clipped to what a probability can be.
"""

import math
from typing import NamedTuple

import numpy as np
from scipy.optimize import brentq
from scipy.special import log_ndtr, ndtr

from s3t.pricing.payoff import Line
from s3t.pricing.surface import Marginal

MODEL, VERSION = "market_implied", "1"
TAIL = 0.05
CENT = 0.01
"""Dollars. A piece of the line counts as sloped when its slope moves the P/L by more than this
over the width of the fitted range (decided 2026-12-08, the backend session)."""
PER_DEVIATION = 32
"""Points a standard deviation of the distribution on which the sums of a curve are made, in
its dense part (:func:`curve`)."""
DEVIATIONS = 8.0
"""The dense part reaches this many standard deviations each way of the forward. The deviation
is the at-the-money one; a wing of a smile has more, so the points go on to ``FAR``."""
PER_DEVIATION_FAR = 4
FAR = 24.0
LEVEL = 1e-6
"""Dollars. The two ends of a piece of the line that lie less than this apart are one level, and
the piece is flat (decided 2026-12-10, the backend fix session). The P/L at the two ends of a
flat piece is computed, and differs by a float or a few (1.8e-12 at 15,000 dollars); two real
levels of one expiration differ by whole shares times a distance of strikes, a cent at the
least. A cent itself is not the measure: on the curve of later legs it would make steps of
real, different values."""


class Part(NamedTuple):
    """The outcomes with a P/L at or below a level (or below it)."""

    prob: float
    """Their probability."""
    mean: float
    """E[P/L; these outcomes], dollars: not divided by the probability."""
    outside: float
    """The probability of those among them whose price lies outside the given prices."""
    sloped: bool
    """Whether the P/L changes with the price somewhere in that outside part: by more than
    ``CENT`` over the width of the fitted range (:func:`_moves`). The slope of a piece is a
    quotient of two computed P/L values, so a flat piece comes out at about 1e-13 dollars a point
    and not at zero; until 2026-12-08 any slope but zero counted, and a defined-risk ticket was
    marked about one time in four when probability lay beyond the fitted strikes."""


class Tail(NamedTuple):
    value: float
    """Dollars: the mean P/L of the tail; negative for a loss."""
    threshold: float
    """Dollars: the worst outcomes are those with a P/L at or below it."""
    atom: float
    """The probability of a P/L of exactly the threshold: above zero on a flat piece, which is a
    piece whose two ends are one level (``LEVEL``). Of two flat pieces whose values differ by a
    rounding it is that of both: they are one level (:func:`levelled`)."""
    outside: float
    """The share of the tail's probability at prices outside the given ones."""
    sloped: bool
    """Whether the P/L of the outcomes below the threshold changes with the price there: then
    the tail's mean hangs on the smile outside the given prices, and not only on how much
    probability lies there."""


def levelled(line: Line) -> Line:
    """The line with its values within ``LEVEL`` made one level: of the values in rising order
    a level begins at a value and takes those less than ``LEVEL`` above it, and each of them
    becomes that first one. Two values of the line that comes out are equal or ``LEVEL`` apart
    at the least, so a level of it is the same for every piece and every point. A line whose
    values all lie further apart comes back as it is."""
    y = np.asarray(line.ys, dtype=np.float64)
    values = np.unique(y)
    if values.size < 2 or float(np.min(np.diff(values))) >= LEVEL:
        return line
    level = values.tolist()
    first = level[0]
    for i, value in enumerate(level):
        if value - first < LEVEL:
            level[i] = first
        else:
            first = value
    return line._replace(ys=np.array(level)[np.searchsorted(values, y)])


def _pieces(line: Line, level: float, strict: bool):
    """Per piece of the line, the part of it where the P/L is at or below ``level`` (below it
    when ``strict``): its two ends, equal where there is none. The one place that says which
    piece is flat: every sum of this module comes through here, on a line that
    :func:`levelled` has made."""
    x, y = np.asarray(line.xs, dtype=np.float64), np.asarray(line.ys, dtype=np.float64)
    end = np.append(x[1:], np.inf)
    rise = np.diff(y)
    with np.errstate(divide="ignore", invalid="ignore"):
        # A piece whose two ends are one level is flat, at the value of its lower price.
        slope = np.append(np.where(np.abs(rise) < LEVEL, 0.0, rise / np.diff(x)), line.up)
        cross = x + (level - y) / slope
    lo = np.where(slope < 0, np.maximum(x, cross), x)
    hi = np.where(slope > 0, np.minimum(end, cross), end)
    counted = (y < level) if strict else (y <= level)
    hi = np.where((slope == 0) & ~counted, x, hi)
    return x, y, slope, lo, np.maximum(hi, lo)


def _moves(slope: np.ndarray, low: float, high: float) -> np.ndarray:
    """Whether each slope moves the P/L by more than a cent over the width of the fitted range.
    Without a bound above the width is the price of the bound below: the outside part there runs
    from zero to it. Without either bound there is no outside part, and nothing counts. The
    smallest slope of a real ticket of one expiration is a share, a dollar a point; the slope of
    a flat piece is about 1e-13: the threshold lies far from both."""
    width = high - low if math.isfinite(high) else low
    if not width > 0.0:
        return np.zeros(slope.shape, dtype=bool)
    return np.abs(slope) * width > CENT


def part(
    marginal: Marginal,
    line: Line,
    level: float = math.inf,
    *,
    strict: bool = False,
    low: float = 0.0,
    high: float = math.inf,
) -> Part:
    """The outcomes with a P/L at or below ``level``; all of them without one. ``low`` and
    ``high`` are the prices between which the smile was fitted."""
    return _part(marginal, levelled(line), level, strict, low, high)


def _part(
    marginal: Marginal, line: Line, level: float, strict: bool, low: float, high: float
) -> Part:
    """:func:`part` of a line that is levelled already."""
    x, y, slope, lo, hi = _pieces(line, level, strict)
    n = x.size
    below_low = np.clip(low, lo, hi)
    above_high = np.clip(high, lo, hi)
    q, m, above, m_above = marginal.masses(np.concatenate((lo, hi, below_low, above_high)))

    def between(a: slice, b: slice, down: np.ndarray, up: np.ndarray) -> np.ndarray:
        # In the upper half the complements keep the digits that a difference of two numbers
        # near one loses.
        return np.where(down[a] > 0.5, up[a] - up[b], down[b] - down[a])

    i_lo, i_hi = slice(0, n), slice(n, 2 * n)
    i_low, i_high = slice(2 * n, 3 * n), slice(3 * n, 4 * n)
    dq = between(i_lo, i_hi, q, above)
    dm = between(i_lo, i_hi, m, m_above)
    b = np.where(np.isfinite(slope), slope, 0.0)
    mean = float(np.sum(y * dq + b * (dm - x * dq)))
    out = between(i_lo, i_low, q, above) + between(i_high, i_hi, q, above)
    sloped = bool(np.any(_moves(b, low, high) & (out > 1e-12)))
    return Part(float(np.sum(dq)), mean, float(np.sum(out)), sloped)


def expected(marginal: Marginal, line: Line) -> float:
    """The expected P/L at the date, dollars."""
    return part(marginal, line).mean


def prob_profit(marginal: Marginal, line: Line) -> float:
    """The probability of a profit at the date: a P/L above the line's threshold."""
    return float(np.clip(1.0 - part(marginal, line, line.zero).prob, 0.0, 1.0))


def least_piece(marginal: Marginal, line: Line) -> float:
    """The least probability of one piece of the line; below zero where the smile's density is.
    A value clearly below zero says that the sums rest on a smile with arbitrage in it."""
    x = np.asarray(line.xs, dtype=np.float64)
    q, _, above, _ = marginal.masses(np.append(x, np.inf))
    return float(np.min(np.where(q[:-1] > 0.5, above[:-1] - above[1:], q[1:] - q[:-1])))


def _root(f, a: float, b: float) -> float:
    found: float = brentq(f, a, b)  # type: ignore[assignment]  # one value without full_output
    return float(found)


def cvar(
    marginal: Marginal, line: Line, tail: float = TAIL, *, low: float = 0.0, high: float = math.inf
) -> Tail:
    """The mean P/L of the worst outcomes that have the probability ``tail`` together."""
    if not 0.0 < tail < 1.0:
        raise ValueError("the tail is a probability between 0 and 1")
    line = levelled(line)

    def reach(level: float) -> float:
        return _part(marginal, line, level, False, 0.0, math.inf).prob - tail

    values = np.unique(np.asarray(line.ys, dtype=np.float64))
    first, last = 0, int(values.size)  # the first value whose probability reaches the tail
    while first < last:
        mid = (first + last) // 2
        if reach(float(values[mid])) >= 0.0:
            last = mid
        else:
            first = mid + 1
    spread = max(1.0, float(values[-1] - values[0]), float(np.max(np.abs(values))))
    if first < values.size:
        threshold = float(values[first])
        if _part(marginal, line, threshold, True, 0.0, math.inf).prob >= tail:
            # No atom carries it: the level lies below this value, where the probability rises
            # without a jump. Below the least value that is the piece that falls without end.
            under = float(values[first - 1]) if first > 0 else threshold - spread
            while first == 0 and reach(under) >= 0.0 and spread < 1e18:
                spread *= 2
                under = threshold - spread
            threshold = _root(reach, under, threshold)
    else:  # above every value at a point: on the piece that rises without end
        over = float(values[-1]) + spread
        while reach(over) < 0.0 and spread < 1e18:
            spread *= 2
            over = float(values[-1]) + spread
        threshold = _root(reach, float(values[-1]), over)
    under = _part(marginal, line, threshold, True, low, high)
    whole = _part(marginal, line, threshold, False, low, high)
    atom = max(whole.prob - under.prob, 0.0)
    # What the tail takes of the outcomes at the threshold. Below zero where the search stopped
    # a rounding above the level and the outcomes below it hold more than the tail: the excess
    # is counted out at the threshold, and not cut off (the module's header).
    rest = tail - under.prob
    value = (under.mean + threshold * rest) / tail
    # Of the tail's probability, what lies outside the given prices: all of the outcomes below
    # the threshold that do, and of those at it the same share as of the whole atom.
    beyond = under.outside
    if atom > 0:
        beyond += max(rest, 0.0) * max(whole.outside - under.outside, 0.0) / atom
    return Tail(
        float(value), threshold, atom, float(np.clip(beyond / tail, 0.0, 1.0)), under.sloped
    )


class Curve(NamedTuple):
    """A P/L that is a curve in the price, as two lines for the sums (the module's header)."""

    fine: Line
    coarse: Line
    """Through every second point of ``fine`` between two strikes."""


def curve(marginal: Marginal, line: Line, pnl, strikes) -> Curve:
    """The lines on which the sums of a curve are made. ``line`` is the payoff's line through
    the scan (its top and the slope above it are kept), ``pnl`` gives the P/L at the date in
    dollars at an array of prices, ``strikes`` are those of the option legs: where the curve can
    have a kink, and so the ends of the stretches that the points are laid out on."""
    tau, forward = float(marginal.tau), float(marginal.forward)
    top = float(line.xs[-1])
    sd = float(marginal.iv(forward)) * math.sqrt(tau)
    if not (math.isfinite(sd) and sd > 0.0 and forward > 0.0 and top > 0.0):
        return Curve(line, line)

    def z_of(price: float) -> float:
        return (math.log(price / forward) + sd * sd / 2) / sd

    def price_of(z):
        return forward * np.exp(sd * z - sd * sd / 2)

    # The ends of the stretches, in deviations from the forward, each with its price: the
    # strikes (their own price, to the last digit), the edges of the dense part, and FAR each
    # way; nothing above the scan's top.
    last = min(FAR, z_of(top))
    ends = {-FAR: float(price_of(-FAR)), last: float(price_of(last))}
    for z in (-DEVIATIONS, DEVIATIONS):
        if -FAR < z < last:
            ends[z] = float(price_of(z))
    for strike in np.unique(np.asarray(strikes, dtype=np.float64)).tolist():
        if strike > 0.0 and -FAR < z_of(strike) < last:
            ends[z_of(strike)] = strike
    cuts = sorted(ends)
    fine, coarse = [np.array([ends[cuts[0]]])], [np.array([ends[cuts[0]]])]
    for a, b in zip(cuts, cuts[1:], strict=False):
        dense = -DEVIATIONS <= a and b <= DEVIATIONS
        per = PER_DEVIATION if dense else PER_DEVIATION_FAR
        steps = 2 * max(1, math.ceil((b - a) * per / 2))  # even: every second point is one
        xs = price_of(np.linspace(a, b, steps + 1))
        xs[-1] = ends[b]
        fine.append(xs[1:])
        coarse.append(xs[2::2])

    def through(points: list[np.ndarray]) -> Line:
        # Zero and the top with the scan's own values: nothing is valued a second time there.
        xs = np.unique(np.concatenate(points))
        xs = xs[(xs > 0.0) & (xs < top)]
        ys = np.asarray(pnl(xs), dtype=np.float64)
        return Line(
            np.concatenate(([0.0], xs, [top])),
            np.concatenate(([float(line.ys[0])], ys, [float(line.ys[-1])])),
            line.up,
            False,
            line.horizon,
            line.zero,
        )

    return Curve(through(fine), through(coarse))


def _combined(fine: float, coarse: float) -> float:
    return (4.0 * fine - coarse) / 3.0


def part_of_curve(
    marginal: Marginal, found: Curve, *, low: float = 0.0, high: float = math.inf
) -> Part:
    """All outcomes of a curve: the mean from the two lines combined, the rest from the fine
    one."""
    fine = part(marginal, found.fine, low=low, high=high)
    coarse = part(marginal, found.coarse, low=low, high=high)
    return fine._replace(mean=_combined(fine.mean, coarse.mean))


def cvar_of_curve(
    marginal: Marginal,
    found: Curve,
    tail: float = TAIL,
    *,
    low: float = 0.0,
    high: float = math.inf,
) -> Tail:
    """The mean P/L of the worst outcomes of a curve: the value from the two lines combined,
    the threshold, the atom and what lies outside from the fine one."""
    fine = cvar(marginal, found.fine, tail, low=low, high=high)
    coarse = cvar(marginal, found.coarse, tail, low=low, high=high)
    return fine._replace(value=_combined(fine.value, coarse.value))


def outside(marginal: Marginal, low: float, high: float) -> tuple[float, float]:
    """The probability below ``low`` and above ``high``: outside the prices the fit saw."""
    q, _, above, _ = marginal.masses(np.array([low, high]))
    return float(np.clip(q[0], 0.0, 1.0)), float(np.clip(above[1], 0.0, 1.0))


def touch(spot: float, forward: float, tau: float, level: float, sigma: float) -> float:
    """The probability that the price, now ``spot``, is at ``level`` or beyond it at some time
    before ``tau`` years have passed: a constant volatility ``sigma``, and the drift that takes
    the price to ``forward`` in the mean."""
    if not (spot > 0 and forward > 0 and level > 0 and tau > 0 and sigma > 0):
        return math.nan
    b = math.log(level / spot)
    if b == 0.0:
        return 1.0
    drift = math.log(forward / spot) / tau - sigma * sigma / 2
    sd = sigma * math.sqrt(tau)
    way = math.copysign(1.0, b) * drift * tau
    direct = float(ndtr((-abs(b) + way) / sd))
    mirrored = math.exp(2 * drift * b / (sigma * sigma) + float(log_ndtr((-abs(b) - way) / sd)))
    return float(min(max(direct + mirrored, 0.0), 1.0))
