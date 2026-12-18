/** The payoff table (WP-1.7, part B; decision D7, made exact with the plan of part B, 2026-12-13):
 * the profit and loss of the whole ticket by price and date, read from the same grid as the line
 * of the selected date (`PayoffStore.dated`: the grid with the shift while a shift is asked).
 *
 * - **Rows** are prices of the grid, high to low, at a round step (`ROUND` times a power of ten)
 *   whose multiples are all prices of it: the least that keeps them within their count (`ROWS`,
 *   `ROWS_MAXIMISED`). The round steps lie at most a third apart, so a range gives about 19 to 25
 *   rows in the panel. Where the grid's prices have no round step the rows are evenly spaced
 *   indices. Nothing is interpolated: every row is a price of the answer.
 * - **Each strike that counts has a row of its own** (decided 2026-12-16), within the same count and
 *   marked as on the graph: a butterfly of 5 points over ±20 % has its whole profit between two
 *   rows of a round step. A strike that the drawn answer has no price for has no row.
 * - **Columns** are dates of the grid, evenly spaced from now to the expiry, as many as the
 *   table's width holds (the owner's look of part B, 2026-12-13: a narrower chain or the maximised
 *   panel gives more of them), at least now, one between and the expiry. **The selected date takes
 *   the place of the nearest date between** where it is none of them (never now or the expiry), so
 *   the columns keep their count and their places, in the order of their dates, as it moves (the
 *   owner, the same day: added among the dates, it shifted the columns after it; a place of its own
 *   first was not wanted). Columns are keyed by their place.
 * - **The price and the move** take only their width; the dates share the rest.
 * - **Cells** in whole dollars with a minus sign, and one of five tints of profit or loss by their
 *   size against the largest size in the table (a side is told by the sign too: UI-06).
 * - The row nearest the price of the answer is marked. */
import { decimal, rounded } from '../format'
import type { StrikeMark } from './marks'
import { onStep } from './sizes'
import { moveWords } from './words'

/** The views of the panel: the graph, or this table (the choice is kept in the browser). */
export type View = 'graph' | 'table'

/** The most rows, in the panel and maximised (D7: about 25 and 50). */
export const ROWS = 25
export const ROWS_MAXIMISED = 50
/** The least dates of the table besides the selected one: now, one between, the expiry. */
export const LEAST_COLUMNS = 3
/** px a character of the table's figures takes (the font of one width at 12 px: 0.6 em), and what
 * a cell adds to its text (padding and edges). */
export const CHAR_PX = 7.2
export const CELL_PAD_PX = 14
/** px of the narrowest date column: its head ("Expiry", "12-31"). */
export const LEAST_CELL_PX = 52
/** The tints of each side. */
export const TINTS = 5

/** The round steps of the rows within a power of ten: none more than a third above the one
 * before, so that the count of rows stays near its most. */
const ROUND = [1, 1.25, 1.5, 2, 2.5, 3, 4, 5, 6, 7.5, 8] as const

/** How near to a price of the answer a value must lie to be that price, as a share of it: the
 * backend rounds no price, and `linspace` is about 1e-13 off. */
const ON_PRICE = 1e-9

/** The index of the price `value` among rising `prices`; -1 where it is none of them. */
function indexOf(prices: readonly number[], value: number): number {
  let lo = 0
  let hi = prices.length - 1
  while (lo < hi) {
    const mid = (lo + hi) >> 1
    if (prices[mid] < value) lo = mid + 1
    else hi = mid
  }
  const tiny = ON_PRICE * Math.max(1, Math.abs(value))
  for (const i of [lo - 1, lo]) {
    if (i >= 0 && i < prices.length && Math.abs(prices[i] - value) <= tiny) return i
  }
  return -1
}

/** The indices of the prices that are the whole multiples of `step` from the first price to the
 * last, when every one of them is a price, and they are 2 to `most`; else null. */
function multiples(prices: readonly number[], step: number, most: number): number[] | null {
  const first = Math.ceil(prices[0] / step - ON_PRICE * Math.max(1, prices[0] / step))
  const end = prices[prices.length - 1] / step
  const last = Math.floor(end + ON_PRICE * Math.max(1, end))
  const count = last - first + 1
  if (count < 2 || count > most) return null
  const out: number[] = []
  for (let n = first; n <= last; n++) {
    const i = indexOf(prices, n * step)
    if (i < 0) return null
    out.push(i)
  }
  return out
}

/** The indices of the prices of an answer that are rows, rising; at most `most` of them. They are
 * chosen by the prices themselves, since an answer has the strikes among its evenly spaced prices
 * (WP-1.7R, part 3a): the prices on the least round step that keeps the rows within their most, and
 * each of `strikes` that is a price of the answer. */
export function rowIndices(
  prices: readonly number[],
  most: number,
  strikes: readonly number[] = [],
): number[] {
  const count = prices.length
  if (count === 0) return []
  const limit = Math.max(2, most)
  const own = [...new Set(strikes.map((k) => indexOf(prices, k)).filter((i) => i >= 0))]
  const joined = (rows: readonly number[]) => [...new Set([...rows, ...own])].sort((a, b) => a - b)
  if (count <= limit) return prices.map((_, i) => i)
  const span = prices[count - 1] - prices[0]
  const least = Math.floor(Math.log10(span / limit))
  for (let power = least; 10 ** power <= span; power++) {
    for (const m of ROUND) {
      const rows = multiples(prices, m * 10 ** power, limit)
      if (rows === null) continue
      const all = joined(rows)
      if (all.length <= limit) return all
    }
  }
  // No round step: evenly spaced indices, the ends among them.
  const n = Math.max(2, limit - own.length)
  const even = Array.from({ length: n }, (_, i) => Math.round((i * (count - 1)) / (n - 1)))
  return joined(even)
}

/** A column of the table: an index of the grid's dates. */
export interface Column {
  /** The index of the grid's date. */
  index: number
  /** What keys the column: its place, so that a change of its date rewrites its cells in place. */
  key: string
  kind: 'now' | 'between' | 'expiry'
  /** The selected date: a date of the columns, or one that took the place of a date between. */
  selected: boolean
}

/** How many evenly spaced dates a table of `room` px holds beside its price and move, whose cells
 * hold `chars` characters: at least `LEAST_COLUMNS`, at most every date of the grid (`last` + 1). */
export function columnCount(room: number, chars: number, last: number): number {
  const cell = Math.max(LEAST_CELL_PX, chars * CHAR_PX + CELL_PAD_PX)
  const fits = Math.floor(Math.max(0, room) / cell)
  return Math.max(Math.min(LEAST_COLUMNS, last + 1), Math.min(last + 1, fits))
}

/** The longest text of a cell of `answer` at the rows `indices`, over every date: the width the
 * date columns are counted by, so that it does not change with the columns chosen. */
export function longestCell(answer: Answer, indices: readonly number[]): number {
  let longest = 1
  for (const values of answer.values) {
    for (const i of indices) longest = Math.max(longest, cellText(values[i]).length)
  }
  return longest
}

/** The columns: `count` dates evenly spaced from now to the expiry, in their order. The selected
 * date is one of them, or takes the place of the nearer of the two dates between which it lies
 * that is neither now nor the expiry: the count and the places stay. `last` is the last index of
 * the grid's dates; with one date (stock alone) there is one column. */
export function columnsOf(last: number, shown: number, count = 7): Column[] {
  const kind = (index: number): Column['kind'] =>
    index <= 0 ? 'now' : index >= last ? 'expiry' : 'between'
  if (last <= 0) return [{ index: 0, key: '0', kind: 'now', selected: false }]
  const n = Math.max(2, Math.min(last + 1, count))
  const indices: number[] = []
  for (let i = 0; i < n; i++) {
    const index = Math.round((i * last) / (n - 1))
    if (indices.at(-1) !== index) indices.push(index)
  }
  const chosen = Math.max(0, Math.min(last, shown))
  let place = indices.indexOf(chosen)
  if (place < 0) {
    // Between the dates at `after - 1` and `after`: the nearer of them that is a date between.
    const after = indices.findIndex((index) => index > chosen)
    const near = [after - 1, after]
      .filter((i) => i > 0 && i < indices.length - 1)
      .sort((a, b) => Math.abs(indices[a] - chosen) - Math.abs(indices[b] - chosen))
    place = near[0] ?? -1
    if (place >= 0) indices[place] = chosen
  }
  return indices.map((index, i) => ({
    index,
    key: String(i),
    kind: kind(index),
    selected: i === place,
  }))
}

/** A value in whole dollars with a minus sign, without the dollar sign: the legend says the
 * unit. "1,234", "−7,000", "0". */
export function cellText(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return '—'
  const whole = rounded(value, 0)
  if (whole === 0) return '0'
  return `${whole < 0 ? '−' : ''}${decimal(Math.abs(whole), 0)}`
}

/** The tint of a cell: `p1` to `p5` for a profit, `l1` to `l5` for a loss, by its size against
 * `largest` (the largest size in the table); '' for nothing (a whole dollar of zero). */
export function tintOf(value: number | null | undefined, largest: number): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return ''
  if (rounded(value, 0) === 0 || !(largest > 0)) return ''
  const level = Math.max(1, Math.min(TINTS, Math.ceil((TINTS * Math.abs(value)) / largest)))
  return `${value > 0 ? 'p' : 'l'}${level}`
}

/** The move of a price from the price of the answer, in percent with one decimal: "+2.5 %". */
export function moveText(price: number, spot: number): string {
  if (!(spot > 0)) return '—'
  return moveWords((price / spot - 1) * 100)
}

export interface Cell {
  text: string
  tint: string
}

export interface Row {
  price: number
  priceText: string
  move: string
  /** The row nearest the price of the answer. */
  nearest: boolean
  /** The legs whose strike this price is; null for none. */
  strike: StrikeMark | null
  cells: Cell[]
}

/** What the table draws of a grid's answer. */
export interface Table {
  columns: Column[]
  rows: Row[]
}

/** The grid's answer as the table reads it: its prices, its values by date then price, and the
 * price of the underlying it was valued at. */
export interface Answer {
  prices: readonly number[]
  values: readonly (readonly number[])[]
  spot: number
}

/** The fewest decimals, up to four, that write each of `prices` exactly; two at least where a
 * price is not whole, as money is written. */
export function priceDecimals(prices: readonly number[]): number {
  for (let d = 0; d < 4; d++) {
    if (prices.every((p) => onStep(p, 10 ** -d))) return d === 1 ? 2 : d
  }
  return 4
}

/** The table of an answer: rows at `indices` of its prices (`rowIndices`), columns `columns`;
 * `strikes` marks the rows that are strikes. */
export function tableOf(
  answer: Answer,
  indices: readonly number[],
  columns: Column[],
  strikes: readonly StrikeMark[] = [],
): Table {
  const at = indices.filter((i) => i >= 0 && i < answer.prices.length)
  let largest = 0
  for (const c of columns) {
    const values = answer.values[c.index]
    if (values === undefined) continue
    for (const i of at) {
      const v = values[i]
      if (Number.isFinite(v) && Math.abs(v) > largest) largest = Math.abs(v)
    }
  }
  let nearest = -1
  let gap = Infinity
  for (const i of at) {
    const d = Math.abs(answer.prices[i] - answer.spot)
    if (d < gap) {
      gap = d
      nearest = i
    }
  }
  // One count of decimals for the column (UI-07): the fewest that write every row's price whole
  // (a cheap underlying steps by 0.125 or 0.025: three decimals, never a price rounded).
  const decimals = priceDecimals(at.map((i) => answer.prices[i]))
  const rows = [...at].reverse().map((i) => {
    const price = answer.prices[i]
    return {
      price,
      priceText: decimal(price, decimals),
      move: moveText(price, answer.spot),
      nearest: i === nearest,
      strike:
        strikes.find(
          (mark) => Math.abs(mark.strike - price) <= ON_PRICE * Math.max(1, mark.strike),
        ) ?? null,
      cells: columns.map((c) => {
        const v = answer.values[c.index]?.[i]
        return { text: cellText(v), tint: tintOf(v, largest) }
      }),
    }
  })
  return { columns, rows }
}
