/** What the payoff panel reads between the prices of an answer (WB-10, WB-16; decision D9).
 *
 * Interpolation is in price only, and straight: a value between two prices of an answer lies on
 * the line between their values. The grid's prices hold every strike that counts (`sizes.ts`), so
 * the line at expiry of one expiration is exact there. The probability below a price is asked over
 * the evenly spaced prices alone: at any price, a strike's too, it is read between the two prices
 * of its own answer around it. No index is shared between two answers. Nothing is read in time between two dates, in volatility between two shifts, or beyond the prices of an
 * answer. Every value here is one of the backend's answers, or between two of them. */
import type { BelowRecord, GridRecord } from '../api'

/** The value of a row at a price: between the two prices around it, straight; null outside the
 * prices and where a value is missing. The prices rise. */
export function valueAt(
  prices: readonly number[],
  row: readonly (number | null)[] | null | undefined,
  price: number,
): number | null {
  if (!row || prices.length === 0 || row.length !== prices.length) return null
  const n = prices.length
  const tiny = 1e-9 * Math.max(1, Math.abs(prices[n - 1]))
  if (!(price >= prices[0] - tiny && price <= prices[n - 1] + tiny)) return null
  if (n === 1) return row[0]
  // The last price at or below it.
  let lo = 0
  let hi = n - 1
  while (hi - lo > 1) {
    const mid = (lo + hi) >> 1
    if (prices[mid] <= price) lo = mid
    else hi = mid
  }
  const a = row[lo]
  const b = row[hi]
  if (a === null || b === null) return null
  const t = Math.min(1, Math.max(0, (price - prices[lo]) / (prices[hi] - prices[lo])))
  return a + (b - a) * t
}

/** The index of a row of a grid for the selected date: the row of that index, the last one at
 * most (a grid of stock alone has one row). */
export function rowIndex(grid: GridRecord, index: number): number {
  return Math.max(0, Math.min(grid.values.length - 1, index))
}

/** What the pointer shows at a price. Every value null where the answer does not reach it. */
export interface Readout {
  price: number
  /** Percent from the price of the underlying in the grid's answer. */
  move: number | null
  /** P/L at expiry, without the shift. */
  expiry: number | null
  /** P/L on the selected date, with the shift. */
  date: number | null
  /** P/L now, without the shift. */
  now: number | null
  /** Percent below the price at the expiration, of the model asked. */
  belowExpiry: number | null
  /** Percent below the price on the selected date; null at now, at the expiration and where the
   * model has no rule for it. */
  belowDate: number | null
}

/** The pointer's values at a price, from the grid without the shift (`plain`), the grid with it
 * (`shifted`, null when the shift is 0) and the probability below a price; `index` is the date. */
export function readoutAt(
  price: number,
  plain: GridRecord | null,
  shifted: GridRecord | null,
  below: BelowRecord | null,
  index: number,
): Readout {
  const dated = shifted ?? plain
  const last = plain === null ? -1 : plain.values.length - 1
  let belowDate: number | null = null
  let belowExpiry: number | null = null
  if (below !== null && below.columns.length > 0) {
    const columns = below.columns
    belowExpiry = valueAt(below.prices, columns[columns.length - 1].values, price)
    if (index > 0 && index < columns.length - 1) {
      belowDate = valueAt(below.prices, columns[index].values, price)
    }
  }
  const spot = plain?.spot
  return {
    price,
    move: spot !== undefined && spot > 0 ? (price / spot - 1) * 100 : null,
    expiry: plain === null ? null : valueAt(plain.prices, plain.values[last], price),
    date:
      dated === null ? null : valueAt(dated.prices, dated.values[rowIndex(dated, index)], price),
    now: plain === null ? null : valueAt(plain.prices, plain.values[0], price),
    belowExpiry,
    belowDate,
  }
}
