/** The size of the payoff panel's questions (WP-1.7, decision D6): how many dates and prices a
 * grid and the probability below a price are asked with, and on which prices.
 *
 * - **The strikes lie on grid prices.** The prices step by the smallest step of a ladder that
 *   divides every strike that counts and keeps the count within its bound; the range is rounded
 *   outward to it. Then the line at expiry of one expiration is exact between two grid prices: its
 *   kinks and its breakevens lie where the ticket's figures put them, and a line drawn straight
 *   between the grid's points is the payoff itself. Where no step fits (adjusted strikes such as
 *   412.37), the prices are evenly spaced and a kink may be cut by half a step.
 * - **The bounds are the backend's defaults** (`[ticket]` of the configuration: `grid_prices`,
 *   `grid_dates`, `grid_values`). They are not on the wire (decision B1): a smaller bound configured
 *   there gives a 422, which the panel shows.
 * - **The legs of the bound are those that count** (the backend counts `Body.counted`, stock
 *   included). */

/** `[ticket] grid_prices`: the most prices of a grid and of the probability below a price. */
export const GRID_PRICES = 400
/** `[ticket] grid_dates`. */
export const GRID_DATES = 100
/** `[ticket] grid_values`: legs by prices by dates. */
export const GRID_VALUES = 120_000
/** The dates of the panel's grids: 60 steps from now to the first expiry (decision D4). */
export const DATES = 61

/** The steps the prices can take, rising. */
const LADDER = [
  0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 25, 50, 100, 250, 500, 1000, 2500, 5000,
] as const

/** How near to a whole multiple a strike must be to count as one: `linspace` puts a step of 0.01
 * to 0.1 about 1e-13 off. */
const ON_STEP = 1e-7

/** The most prices of a grid with `legs` legs that count over `dates` dates, within the bounds. */
export function mostPrices(legs: number, dates: number = DATES): number {
  const fit = Math.floor(GRID_VALUES / (Math.max(1, legs) * Math.max(1, dates)))
  return Math.max(2, Math.min(GRID_PRICES, fit))
}

/** Whether `value` is a whole multiple of `step`. */
export function onStep(value: number, step: number): boolean {
  const n = value / step
  return Math.abs(n - Math.round(n)) < ON_STEP * Math.max(1, Math.abs(n))
}

/** The prices of a grid: `count` of them from `low` to `high`, evenly spaced as the backend's
 * `linspace` puts them. `step` is the step that every strike lies on; null when no step of the
 * ladder fits and the prices are only evenly spaced. */
export interface Prices {
  low: number
  high: number
  count: number
  step: number | null
}

/** The prices for a range from `low` to `high` (above zero), with the strikes that count on
 * them, at most `most` of them. The least price is one step or more: never zero. */
export function pricesOf(
  low: number,
  high: number,
  strikes: readonly number[],
  most: number,
): Prices {
  if (!(low > 0 && high > low)) throw new Error('a range rises from above zero')
  for (const step of LADDER) {
    if (!strikes.every((strike) => onStep(strike, step))) continue
    const from = Math.max(step, Math.floor(low / step + ON_STEP) * step)
    const to = Math.max(from + step, Math.ceil(high / step - ON_STEP) * step)
    const count = Math.round((to - from) / step) + 1
    if (count <= most) return { low: tidy(from), high: tidy(to), count, step }
  }
  return { low, high, count: Math.max(2, most), step: null }
}

/** A multiple of a step of the ladder, without the float's tail: 540.0000000001 is 540. */
function tidy(x: number): number {
  return Math.round(x * 1e6) / 1e6
}

/** The price of index `i` of the prices, as the backend's `linspace` makes it. */
export function priceAt(prices: Prices, i: number): number {
  if (i <= 0) return prices.low
  if (i >= prices.count - 1) return prices.high
  return prices.low + ((prices.high - prices.low) * i) / (prices.count - 1)
}
