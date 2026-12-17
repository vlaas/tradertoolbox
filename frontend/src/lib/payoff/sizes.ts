/** The size of the payoff panel's questions (WP-1.7, decision D6): how many dates and prices a
 * grid and the probability below a price are asked with, and on which prices.
 *
 * - **The strikes are among the prices of a grid's answer** (`GridQuery.strikes`; WP-1.7R, parts 2
 *   and 3a): the backend adds them to the evenly spaced prices that are asked here. So the line at
 *   expiry of one expiration is exact between two prices at any range: its kinks lie on prices, and
 *   a line drawn straight between them is the payoff itself. Until then the ladder had to divide
 *   every strike, and where none of its steps fitted the kinks were cut (strikes on 5 from ±20 %).
 * - **The ladder makes round prices,** nothing else: the least of its steps that keeps the count
 *   within its bound, the range rounded outward to it. Where none does, the prices are only evenly
 *   spaced.
 * - **The bounds are the backend's** (`Ticket.grid_bounds`: `[ticket] grid_prices`, `grid_dates`,
 *   `grid_values`), in every message of the ticket's topic. They count the evenly spaced prices; the
 *   strikes come on top. `BOUNDS` is what a backend of before 2026-12-14, which tells none, has.
 * - **The legs of the bound are those that count** (the backend counts `Body.counted`, stock
 *   included). */

/** What one question may ask at the most. */
export interface GridBounds {
  /** Of a grid, and of the probability below a price. */
  prices: number
  dates: number
  /** Legs by prices by dates. */
  values: number
}

export const BOUNDS: GridBounds = { prices: 400, dates: 100, values: 120_000 }
/** The dates of the panel's grids: 60 steps from now to the first expiry (decision D4), or as many
 * as the backend allows where that is less (decided 2026-12-16). */
export const DATES = 61

/** The steps the prices can take, rising. */
const LADDER = [
  0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 25, 50, 100, 250, 500, 1000, 2500, 5000,
] as const

/** How near to a whole multiple a price must be to count as one: `linspace` puts a step of 0.01
 * to 0.1 about 1e-13 off. */
const ON_STEP = 1e-7

/** The dates to ask: at least now and the expiry, since the last of them is named the expiry. */
export function datesOf(bounds: GridBounds = BOUNDS): number {
  return Math.max(2, Math.min(DATES, bounds.dates))
}

/** The most evenly spaced prices of a grid with `legs` legs that count over `dates` dates. */
export function mostPrices(
  legs: number,
  dates: number = DATES,
  bounds: GridBounds = BOUNDS,
): number {
  const fit = Math.floor(bounds.values / (Math.max(1, legs) * Math.max(1, dates)))
  return Math.max(2, Math.min(bounds.prices, fit))
}

/** Whether `value` is a whole multiple of `step`. */
export function onStep(value: number, step: number): boolean {
  const n = value / step
  return Math.abs(n - Math.round(n)) < ON_STEP * Math.max(1, Math.abs(n))
}

/** The prices a question asks: `count` of them from `low` to `high`, evenly spaced as the
 * backend's `linspace` puts them. `step` is the step of the ladder they lie on; null when none fits
 * and they are only evenly spaced. The answer of a grid has the strikes besides. */
export interface Prices {
  low: number
  high: number
  count: number
  step: number | null
}

/** The prices for a range from `low` to `high` (above zero), at most `most` of them. The least
 * price is one step or more: never zero. */
export function pricesOf(low: number, high: number, most: number): Prices {
  if (!(low > 0 && high > low)) throw new Error('a range rises from above zero')
  for (const step of LADDER) {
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

/** Where the keys stop (decided 2026-12-16): on each evenly spaced price and on each strike within
 * them, rising. A strike that lies on one of them is there once. */
export function stopsOf(prices: Prices, strikes: readonly number[]): number[] {
  const stops = Array.from({ length: prices.count }, (_, i) => priceAt(prices, i))
  const near = (a: number, b: number) => Math.abs(a - b) <= 1e-9 * Math.max(1, Math.abs(b))
  for (const strike of strikes) {
    if (!(strike >= prices.low && strike <= prices.high)) continue
    const at = stops.findIndex((stop) => near(stop, strike))
    if (at < 0) stops.push(strike)
    else if (at > 0 && at < prices.count - 1) stops[at] = strike
  }
  return stops.sort((a, b) => a - b)
}

/** The index of the stop nearest a price; -1 where there is none. */
export function nearestStop(stops: readonly number[], price: number): number {
  let found = -1
  let gap = Infinity
  for (let i = 0; i < stops.length; i++) {
    const d = Math.abs(stops[i] - price)
    if (d < gap) {
      gap = d
      found = i
    }
  }
  return found
}
