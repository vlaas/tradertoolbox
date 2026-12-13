/** The payoff table (WP-1.7, part B; decision D7, made exact with the plan of part B, 2026-12-13):
 * the profit and loss of the whole ticket by price and date, read from the same grid as the line
 * of the selected date (`PayoffStore.dated`: the grid with the shift while a shift is asked).
 *
 * - **Rows** are prices of the grid, high to low, at a round step (`ROUND` times a power of ten)
 *   that is a multiple of the grid's: the least that keeps them within their count (`ROWS`,
 *   `ROWS_MAXIMISED`), on multiples of that step. The round steps lie at most a third apart, so a
 *   range gives about 19 to 25 rows in the panel. Where the grid's prices have no step of the
 *   ladder the rows are evenly spaced indices. Nothing is interpolated: every row is a price of
 *   the answer.
 * - **Columns** are dates of the grid: now, five evenly spaced between, and the expiry; the
 *   selected date as an eighth where it is none of them.
 * - **Cells** in whole dollars with a minus sign, and one of five tints of profit or loss by their
 *   size against the largest size in the table (a side is told by the sign too: UI-06).
 * - The row nearest the price of the answer is marked. */
import { decimal } from '../format'
import { onStep } from './sizes'

/** The views of the panel: the graph, or this table (the choice is kept in the browser). */
export type View = 'graph' | 'table'

/** The most rows, in the panel and maximised (D7: about 25 and 50). */
export const ROWS = 25
export const ROWS_MAXIMISED = 50
/** The dates of the table besides the selected one: now, five between, the expiry. */
export const DATE_COLUMNS = 7
/** The tints of each side. */
export const TINTS = 5

/** The round steps of the rows within a power of ten: none more than a third above the one
 * before, so that the count of rows stays near its most. */
const ROUND = [1, 1.25, 1.5, 2, 2.5, 3, 4, 5, 6, 7.5, 8] as const

/** The round steps that are whole multiples of `step`, as such multiples, rising. */
function roundMultiples(step: number): number[] {
  const out: number[] = []
  for (let power = Math.floor(Math.log10(step)) - 1; out.length < 40 && power < 12; power++) {
    for (const m of ROUND) {
      const rowStep = m * 10 ** power
      if (rowStep < step * (1 - 1e-9) || !onStep(rowStep, step)) continue
      const k = Math.round(rowStep / step)
      if (out.at(-1) !== k) out.push(k)
    }
  }
  return out
}

/** The indices of the prices of an answer that are rows, rising; at most `most` of them. The prices are evenly spaced (the backend's `linspace`); where they lie on multiples
 * of their step (`pricesOf` rounds the range to it), the rows lie on multiples of a round step. */
export function rowIndices(prices: readonly number[], most: number): number[] {
  const count = prices.length
  if (count === 0) return []
  if (count === 1) return [0]
  const limit = Math.max(2, most)
  const step = (prices[count - 1] - prices[0]) / (count - 1)
  if (step > 0 && onStep(prices[0], step)) {
    const first = Math.round(prices[0] / step)
    for (const k of roundMultiples(step)) {
      // The indices whose price is a multiple of k × step.
      const offset = ((-first % k) + k) % k
      const n = offset >= count ? 0 : Math.floor((count - 1 - offset) / k) + 1
      if (n < 2) break
      if (n <= limit) return Array.from({ length: n }, (_, i) => offset + i * k)
    }
  }
  // No step, or none that keeps two rows: evenly spaced indices, the ends among them.
  const n = Math.min(count, limit)
  const out: number[] = []
  for (let i = 0; i < n; i++) {
    const at = Math.round((i * (count - 1)) / (n - 1))
    if (out.at(-1) !== at) out.push(at)
  }
  return out
}

/** A column of the table: an index of the grid's dates. */
export interface Column {
  index: number
  kind: 'now' | 'between' | 'expiry'
  /** The selected date, where it is none of the seven. */
  selected: boolean
}

/** The columns: now, five between, the expiry, and the selected date where it is none of them;
 * in the order of their dates. `last` is the last index of the grid's dates. */
export function columnsOf(last: number, shown: number): Column[] {
  const kind = (index: number): Column['kind'] =>
    index <= 0 ? 'now' : index >= last ? 'expiry' : 'between'
  if (last <= 0) return [{ index: 0, kind: 'now', selected: false }]
  const indices = new Set<number>()
  for (let i = 0; i < DATE_COLUMNS; i++) indices.add(Math.round((i * last) / (DATE_COLUMNS - 1)))
  const chosen = Math.max(0, Math.min(last, shown))
  const extra = !indices.has(chosen)
  if (extra) indices.add(chosen)
  return [...indices]
    .sort((a, b) => a - b)
    .map((index) => ({ index, kind: kind(index), selected: extra && index === chosen }))
}

/** A value in whole dollars with a minus sign, without the dollar sign: the legend says the
 * unit. "1,234", "−7,000", "0". */
export function cellText(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return '—'
  const whole = Math.round(value)
  if (whole === 0) return '0'
  return `${whole < 0 ? '−' : ''}${decimal(Math.abs(whole), 0)}`
}

/** The tint of a cell: `p1` to `p5` for a profit, `l1` to `l5` for a loss, by its size against
 * `largest` (the largest size in the table); '' for nothing (a whole dollar of zero). */
export function tintOf(value: number | null | undefined, largest: number): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return ''
  if (Math.round(value) === 0 || !(largest > 0)) return ''
  const level = Math.max(1, Math.min(TINTS, Math.ceil((TINTS * Math.abs(value)) / largest)))
  return `${value > 0 ? 'p' : 'l'}${level}`
}

/** The move of a price from the price of the answer, in percent with one decimal: "+2.5 %". */
export function moveText(price: number, spot: number): string {
  if (!(spot > 0)) return '—'
  const move = (price / spot - 1) * 100
  const rounded = Math.round(move * 10) / 10
  if (rounded === 0) return '0.0 %'
  return `${rounded > 0 ? '+' : '−'}${decimal(Math.abs(rounded), 1)} %`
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

/** The table of an answer: rows at `indices` of its prices (`rowIndices`), columns `columns`. */
export function tableOf(answer: Answer, indices: readonly number[], columns: Column[]): Table {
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
  // One count of decimals for the column (UI-07): none where every row's price is whole.
  const decimals = at.every((i) => onStep(answer.prices[i], 1)) ? 0 : 2
  const rows = [...at].reverse().map((i) => {
    const price = answer.prices[i]
    return {
      price,
      priceText: decimal(price, decimals),
      move: moveText(price, answer.spot),
      nearest: i === nearest,
      cells: columns.map((c) => {
        const v = answer.values[c.index]?.[i]
        return { text: cellText(v), tint: tintOf(v, largest) }
      }),
    }
  })
  return { columns, rows }
}
