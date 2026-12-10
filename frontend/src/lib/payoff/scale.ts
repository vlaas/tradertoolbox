/** The scales of the payoff graph: a price to a place across, a value to a place down, and the
 * ticks of both axes (WP-1.7).
 *
 * The P/L axis is taken from the line at expiry and the line of now within the range, and zero,
 * as the mock-up has it: so it does not jump while the date or the shift is dragged. The line of
 * the selected date is clipped at the plot where it leaves it. Above the highest value there is
 * room for the marks of the strikes and breakevens. */

/** The values at the top and at the bottom edge of the plot. */
export interface Axis {
  top: number
  bottom: number
}

/** A part of the span above the highest value, for the marks at the top. */
const ABOVE = 0.3
/** A part of the span below the lowest value. */
const BELOW = 0.08
/** Dollars: a span below this is a flat line, drawn on ±100. */
const FLAT = 1

/** The P/L axis over some lines; zero is always on it. */
export function valueAxis(lines: readonly (readonly number[] | null | undefined)[]): Axis {
  let lo = 0
  let hi = 0
  for (const line of lines) {
    if (!line) continue
    for (const v of line) {
      if (!Number.isFinite(v)) continue
      if (v < lo) lo = v
      if (v > hi) hi = v
    }
  }
  let span = hi - lo
  if (span < FLAT) {
    lo = -100
    hi = 100
    span = 200
  }
  return { top: hi + ABOVE * span, bottom: lo - BELOW * span }
}

/** The place across, in px from the left edge, of a price. */
export function xOf(price: number, low: number, high: number, width: number): number {
  return ((price - low) / (high - low)) * width
}

/** The price at a place across. */
export function priceAtX(x: number, low: number, high: number, width: number): number {
  return low + (x / width) * (high - low)
}

/** The place down, in px from the top edge, of a value. */
export function yOf(value: number, axis: Axis, height: number): number {
  return ((axis.top - value) / (axis.top - axis.bottom)) * height
}

/** A step of 1, 2, 2.5 or 5 times a power of ten, at or above `rough`. */
export function niceStep(rough: number): number {
  if (!(rough > 0) || !Number.isFinite(rough)) return 1
  const power = 10 ** Math.floor(Math.log10(rough))
  for (const m of [1, 2, 2.5, 5, 10]) {
    if (m * power >= rough * (1 - 1e-9)) return m * power
  }
  return 10 * power
}

/** The ticks of an axis from `from` to `to`: whole multiples of a nice step, about `count` of
 * them, strictly inside. */
export function ticks(from: number, to: number, count: number): number[] {
  const lo = Math.min(from, to)
  const hi = Math.max(from, to)
  const step = niceStep((hi - lo) / Math.max(1, count))
  const found: number[] = []
  for (let n = Math.floor(lo / step) + 1; n * step < hi - step * 1e-9; n += 1) {
    found.push(Math.round(n * step * 1e6) / 1e6)
  }
  return found
}
