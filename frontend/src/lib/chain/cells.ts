/** The columns of a strike row (WB-02) and what each cell says (UI-07).
 *
 * The default columns are delta, bid and ask per side, with the strike and its IV in the middle.
 * The divider reveals open interest, volume, theta and gamma, in that order, outwards from the
 * middle on both sides: the call side is the mirror of the put side. Beside the strike and the
 * IV each side has a narrow column for the mark of a quantity (WP-1.5 part 2).
 *
 * The widths: the middle is fixed, every other column takes an equal share and has a least
 * width that its longest text needs. The longest price of a chain is that of an option deep in
 * the money, about the highest strike: its digits and two decimals. */
import { GreeksSource } from '../../gen/s3t/wire/v1/chain_pb'
import { count, MISSING } from '../format'
import { fixed, ivText, strikeText } from './figures'
import type { Rows, SideNumber } from './table'

export const EXTRAS = ['openInterest', 'volume', 'theta', 'gamma'] as const
export const MOST_EXTRAS = EXTRAS.length

export interface Column {
  /** Its name in the grid and in the address of a cell: `call.bid`, `strike`. */
  id: string
  side: 'call' | 'put' | null
  field: SideNumber | 'strike' | 'iv' | 'quantity'
  /** The title of the column; empty for the quantity marks. */
  title: string
  /** For the accessible name of the column. */
  words: string
  /** A price is written in the font of prices. */
  price: boolean
}

const TITLES: Record<string, [string, string]> = {
  delta: ['Δ', 'delta'],
  bid: ['Bid', 'bid'],
  ask: ['Ask', 'ask'],
  openInterest: ['OI', 'open interest'],
  volume: ['Volume', 'volume'],
  theta: ['Theta', 'theta'],
  gamma: ['Gamma', 'gamma'],
}

function sideColumn(side: 'call' | 'put', field: SideNumber): Column {
  const [title, words] = TITLES[field]
  return {
    id: `${side}.${field}`,
    side,
    field,
    title,
    words: `${side} ${words}`,
    price: field === 'bid' || field === 'ask',
  }
}

function quantity(side: 'call' | 'put'): Column {
  return {
    id: `${side}.quantity`,
    side,
    field: 'quantity',
    title: '',
    words: `${side} quantity`,
    price: false,
  }
}

/** The columns from left to right, with `extras` of the four revealed ones on each side. */
export function columnsOf(extras: number): Column[] {
  const shown = EXTRAS.slice(0, Math.max(0, Math.min(MOST_EXTRAS, extras)))
  return [
    ...[...shown].reverse().map((field) => sideColumn('call', field)),
    sideColumn('call', 'delta'),
    sideColumn('call', 'bid'),
    sideColumn('call', 'ask'),
    quantity('call'),
    { id: 'strike', side: null, field: 'strike', title: 'Strike', words: 'strike', price: false },
    { id: 'iv', side: null, field: 'iv', title: 'IV', words: 'implied volatility', price: false },
    quantity('put'),
    sideColumn('put', 'bid'),
    sideColumn('put', 'ask'),
    sideColumn('put', 'delta'),
    ...shown.map((field) => sideColumn('put', field)),
  ]
}

/** The widths that depend on the chain: the longest price and the longest strike, in digits. */
export interface Widths {
  price: number
  strike: number
}

/** The widths for a chain whose highest strike is `highest` and whose longest strike text has
 * `strikeChars` characters. */
export function widthsOf(highest: number, strikeChars: number): Widths {
  const digits = String(Math.max(1, Math.trunc(highest))).length
  return { price: Math.max(6, digits + 3), strike: Math.max(4, strikeChars) }
}

export const DEFAULT_WIDTHS: Widths = { price: 6, strike: 4 }

/** px: the advance of a digit of the price font at 13 px (0.6 em), of the text font about the
 * same, and the padding of a cell on both sides. */
const DIGIT = 7.8
const PAD = 10
const QUANTITY = 34
const IV = 48
const DELTA = 46
/** A revealed column: a count up to 999,999, or a Greek. */
export const EXTRA = 60

/** The least width of a column in px. */
export function leastWidth(column: Column, widths: Widths): number {
  if (column.field === 'quantity') return QUANTITY
  if (column.field === 'strike') return Math.max(56, Math.ceil(widths.strike * 8.4) + PAD + 4)
  if (column.field === 'iv') return IV
  if (column.price) return Math.ceil(widths.price * DIGIT) + PAD
  return column.field === 'delta' ? DELTA : EXTRA
}

/** The columns as a CSS grid template: the middle is fixed, the others share the room. */
export function templateOf(columns: readonly Column[], widths: Widths): string {
  return columns
    .map((column) => {
      const least = leastWidth(column, widths)
      return column.side === null || column.field === 'quantity'
        ? `${least}px`
        : `minmax(${least}px, 1fr)`
    })
    .join(' ')
}

/** The least width of the rows in px: below it the chain scrolls sideways. */
export function leastRowWidth(columns: readonly Column[], widths: Widths): number {
  return columns.reduce((sum, column) => sum + leastWidth(column, widths), 0)
}

const DECIMALS: Partial<Record<SideNumber, number>> = {
  bid: 2,
  ask: 2,
  delta: 2,
  theta: 2,
  gamma: 4,
}

/** What a cell says. A value that is not there is a dash; a side that is not listed at the
 * strike says nothing. */
export function cellText(column: Column, rows: Rows, row: number): string {
  if (column.field === 'strike') return strikeText(rows.strike[row])
  if (column.field === 'iv') return ivText(rows.iv[row])
  if (column.field === 'quantity' || column.side === null) return ''
  const side = rows[column.side]
  if (side.symbol[row] === '') return ''
  const value = side[column.field][row]
  if (Number.isNaN(value)) return MISSING
  if (column.field === 'openInterest' || column.field === 'volume') {
    // A count of a million or more does not fit its column: in millions, with their unit.
    return value >= 1e6 ? `${fixed(value / 1e6, 2)}M` : count(value)
  }
  return fixed(value, DECIMALS[column.field] ?? 2)
}

/** What is to be said of a side of a row beside its values (MKT-06, UI-05; decided 2026-12-04,
 * items 13 and 14). */
export interface SideMarks {
  /** The side has a contract at the strike. A side without one says nothing and does nothing. */
  listed: boolean
  /** Its quote is older than the stale age: the side is muted on the stale tint. */
  stale: boolean
  /** Its Greeks are the broker's: the delta carries the mark "b". */
  broker: boolean
}

export function sideMarks(rows: Rows, side: 'call' | 'put', row: number): SideMarks {
  const of = rows[side]
  const listed = of.symbol[row] !== ''
  return {
    listed,
    stale: listed && of.stale[row] === 1,
    broker: listed && of.source[row] === GreeksSource.BROKER,
  }
}

/** A row is stale as a whole when every side it has is stale. */
export function wholeStale(call: SideMarks, put: SideMarks): boolean {
  return (call.listed || put.listed) && (call.stale || !call.listed) && (put.stale || !put.listed)
}

/** The words of the stale mark, for a cell's title and for the legend. */
export function staleWords(staleAfterS: number | undefined): string {
  return staleAfterS === undefined || !(staleAfterS > 0)
    ? 'Stale: the quote is older than the stale age'
    : `Stale: the quote is older than ${count(staleAfterS)} s`
}

/** What a click on a cell does (WB-04): a bid sells one, an ask buys one, a quantity mark opens
 * its control. Null for every other cell. */
export function actionOf(column: Column): 'sell' | 'buy' | 'quantity' | null {
  if (column.side === null) return null
  return column.field === 'bid'
    ? 'sell'
    : column.field === 'ask'
      ? 'buy'
      : column.field === 'quantity'
        ? 'quantity'
        : null
}
