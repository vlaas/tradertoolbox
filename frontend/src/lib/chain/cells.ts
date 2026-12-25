/** The columns of a strike row (WB-02) and what each cell says (UI-07).
 *
 * The default columns are delta, bid and ask per side, with the strike and its IV in the middle.
 * The divider reveals open interest, volume, theta and gamma, in that order, outwards from the
 * middle on both sides: the call side is the mirror of the put side. Beside the strike and the
 * IV each side has a narrow column for the mark of a quantity (WP-1.5 part 2).
 *
 * The widths: the middle is fixed, every other column takes an equal share and has a least
 * width that its longest text needs. The longest price of a chain is that of an option deep in
 * the money, about the highest strike: its digits and two decimals.
 *
 * **The column of the quantity mark is 42 px** (WP-1.8R, session 3; 34 until then, and "−1000" read
 * "−100"). A mark is never cut: its type is fitted to its characters (`StrikeRow.svelte`). Measured
 * on 2026-12-25 in Chromium, Firefox and WebKit, which agree to 0.1 px (macOS, `system-ui`, tabular
 * figures): a character of a quantity is 7.9 px wide at 12 px and 600, 6.7 px at 10 px, 6.1 px at
 * 9 px. The column leaves 32 px to the text (its padding 4, the mark's 4, the mark's edge 2): three
 * characters at 12 px (23.7), four at 11.6 px, and five, the longest that the backend takes
 * ("−1000"), at 9.3 px (31.3, computed). Where a contract has a held leg and a new one, both marks
 * stand one above the other at 10 px (decided 2026-12-25, owner): side by side they fit two
 * characters each and no more.
 *
 * **Not wider, for the revealed columns** (decided 2026-12-25, owner; 46 px was built first). At 1440
 * px the workbench leaves the chain 1,040 px at the most (measured), and the four revealed columns
 * need 480 px beside the width it opens with. With SPX that is 558 px at this column's width, so 2 px
 * are to spare; at 46 px it was 566, and gamma could not be reached. */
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
export const QUANTITY = 42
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
 * items 13 and 14; the live rule decided 2026-12-05, WP-1.5R). */
export interface SideMarks {
  /** The side has a contract at the strike. A side without one says nothing and does nothing. */
  listed: boolean
  /** Its quote is older than the stale age: the side is muted on the stale tint. */
  stale: boolean
  /** The session of the stream has not confirmed what the side shows: it was received before
   * the session began. Muted as a stale side is. A side without a receipt has nothing to
   * confirm. */
  unconfirmed: boolean
  /** Its Greeks are the broker's: the delta carries the mark "b". */
  broker: boolean
}

/** `sinceUs`: the instant from which a receipt is live (`Status.live_since_us`), or null while
 * nothing of the chain is judged by its receipt: then its header says why, and no side is
 * marked by itself. */
export function sideMarks(
  rows: Rows,
  side: 'call' | 'put',
  row: number,
  sinceUs: number | null = null,
): SideMarks {
  const of = rows[side]
  const listed = of.symbol[row] !== ''
  const received = of.receivedUs[row]
  return {
    listed,
    stale: listed && of.stale[row] === 1,
    unconfirmed: listed && sinceUs !== null && received < sinceUs,
    broker: listed && of.source[row] === GreeksSource.BROKER,
  }
}

/** A row is stale as a whole when every side it has is stale. */
export function wholeStale(call: SideMarks, put: SideMarks): boolean {
  return (call.listed || put.listed) && (call.stale || !call.listed) && (put.stale || !put.listed)
}

/** Which of a row is marked: the row, when every side it has is; else its first side that is. */
export type Marked = 'row' | 'call' | 'put' | null

function marked(call: SideMarks, put: SideMarks, is: (side: SideMarks) => boolean): Marked {
  if (!call.listed && !put.listed) return null
  if ((is(call) || !call.listed) && (is(put) || !put.listed)) return 'row'
  return is(call) ? 'call' : is(put) ? 'put' : null
}

/** What is to be said of a row beside its values. */
export interface RowMarks {
  call: SideMarks
  put: SideMarks
  stale: Marked
  unconfirmed: Marked
  /** Every side it has is stale or not confirmed: the row is muted as a whole, but for its
   * strike, which is no value. */
  old: boolean
  /** The row's IV is the broker's (`ChainRows.iv_source`): it carries the mark "b". */
  ivBroker: boolean
  /** The side that the row's IV is taken from is not confirmed: the IV is muted with it. That
   * is the out-of-the-money side, as the backend takes it: the call at the money or above, the
   * put below it and where there is no money. */
  ivUnconfirmed: boolean
}

export function rowMarks(
  rows: Rows,
  row: number,
  sinceUs: number | null,
  money: number | null,
): RowMarks {
  const call = sideMarks(rows, 'call', row, sinceUs)
  const put = sideMarks(rows, 'put', row, sinceUs)
  const otm = money !== null && rows.strike[row] >= money ? call : put
  return {
    call,
    put,
    stale: marked(call, put, (side) => side.stale),
    unconfirmed: marked(call, put, (side) => side.unconfirmed),
    old: marked(call, put, (side) => side.stale || side.unconfirmed) === 'row',
    ivBroker: rows.ivSource[row] === GreeksSource.BROKER,
    ivUnconfirmed: otm.unconfirmed,
  }
}

/** The words of the stale mark, for a cell's title and for the legend. */
export function staleWords(staleAfterS: number | undefined): string {
  return staleAfterS === undefined || !(staleAfterS > 0)
    ? 'Stale: the quote is older than the stale age'
    : `Stale: the quote is older than ${count(staleAfterS)} s`
}

/** The words of a value that the session of the stream has not confirmed. `since`: when the
 * session began, as a time with its zone. */
export function unconfirmedWords(since: string): string {
  return `Not confirmed since the stream came back at ${since}`
}

/** The fit that the figures of an expiration's row come from (the forward, the IV at the money,
 * the expected move; UI-05, decided 2026-12-05):
 *
 * - `none`: the figures are of no fit of the app (the broker's IV, or none).
 * - `live`: the fit is of this session of the stream and every quote it took was live.
 * - `old`: the fit was made before the session began.
 * - `unconfirmed`: the fit counted quotes that the session had not confirmed.
 * - `unjudged`: nothing of the chain is judged by its receipt now (`sinceUs` is null). */
export type FitState = 'none' | 'live' | 'old' | 'unconfirmed' | 'unjudged'

export function fitState(
  expiration: { smileAtUs?: number; smileNotLive: number },
  sinceUs: number | null,
): FitState {
  if (expiration.smileAtUs === undefined) return 'none'
  if (sinceUs === null) return 'unjudged'
  if (expiration.smileAtUs < sinceUs) return 'old'
  return expiration.smileNotLive > 0 ? 'unconfirmed' : 'live'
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
