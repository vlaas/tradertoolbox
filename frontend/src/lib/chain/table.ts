/** A whole expiration as the backend's Arrow route sends it (API-06; `s3t.api.chain_rows`,
 * `arrow_stream`): one row per listed strike, the columns of `ChainRows` with the sides as `call_`
 * and `put_` columns, and the head and the figures of the expiration as the schema's metadata.
 *
 * The rows are held in columns, as they come: a typed array per figure, and no object per row
 * (the review of 2026-11-28; the code audit's lesson on large data). The same shape holds the
 * rows of an open expiration in the grid (`book.ts`).
 *
 * The metadata is text. An empty text is a value that is not there; an entry that is not there
 * at all is a table of another version, and is refused. */
import { create } from '@bufbuild/protobuf'
import {
  type ChainExpiration,
  ChainExpirationSchema,
  type ChainHead,
  ChainHeadSchema,
  GreeksSource,
} from '../../gen/s3t/wire/v1/chain_pb'
import type { Columns } from '../arrow'

/** The figures of a side that are numbers, by their names in `ChainSide`. */
export const SIDE_NUMBERS = [
  'bid',
  'ask',
  'bidSize',
  'askSize',
  'quoteUs',
  'iv',
  'delta',
  'gamma',
  'theta',
  'vega',
  'volume',
  'openInterest',
  'receivedUs',
] as const
export type SideNumber = (typeof SIDE_NUMBERS)[number]

/** `receivedUs` is when the backend received what the side shows, for the live rule (UI-05;
 * `lib/live.ts`): NaN where it has neither a quote nor Greeks. `quoteUs` is the quote's own time
 * and says nothing of that. */
export type Side = Record<SideNumber, Float64Array> & {
  /** Empty where the side is not listed at that strike. */
  symbol: string[]
  /** 1 where the quote is older than the stale age (MKT-06). */
  stale: Uint8Array
  /** `GreeksSource`. */
  source: Uint8Array
}

/** The rows of one expiration, by rising strike. A number that is not there is NaN. */
export interface Rows {
  strike: Float64Array
  /** The IV of the out-of-the-money side. */
  iv: Float64Array
  /** Whose IV that is, as a `GreeksSource`: the source of the side it is taken from. */
  ivSource: Uint8Array
  call: Side
  put: Side
}

export interface Table {
  head: ChainHead
  /** Its `index` is of a subscription and not of the table: 0 here. */
  expiration: ChainExpiration
  rows: Rows
}

const ARROW_NAME: Record<SideNumber, string> = {
  bid: 'bid',
  ask: 'ask',
  bidSize: 'bid_size',
  askSize: 'ask_size',
  quoteUs: 'quote_us',
  iv: 'iv',
  delta: 'delta',
  gamma: 'gamma',
  theta: 'theta',
  vega: 'vega',
  volume: 'volume',
  openInterest: 'open_interest',
  receivedUs: 'received_us',
}

const SOURCES: Record<string, GreeksSource> = {
  own: GreeksSource.OWN,
  broker: GreeksSource.BROKER,
  none: GreeksSource.NONE,
  surface: GreeksSource.SURFACE,
}

function sources(columns: Columns, name: string): Uint8Array {
  return Uint8Array.from(columns.texts(name), (text) => {
    const known = SOURCES[text]
    if (known === undefined) throw new Error(`a source of Greeks that is not known: ${text}`)
    return known
  })
}

function side(columns: Columns, prefix: 'call' | 'put'): Side {
  const numbers = Object.fromEntries(
    SIDE_NUMBERS.map((name) => [name, columns.numbers(`${prefix}_${ARROW_NAME[name]}`)]),
  ) as Record<SideNumber, Float64Array>
  const source = sources(columns, `${prefix}_source`)
  return {
    ...numbers,
    symbol: columns.texts(`${prefix}_symbol`),
    stale: columns.flags(`${prefix}_stale`),
    source,
  }
}

/** A side of the strikes of `symbol` without any value: for the rows of the grid before they are
 * told. */
export function blankSide(symbol: string[]): Side {
  const count = symbol.length
  const numbers = Object.fromEntries(
    SIDE_NUMBERS.map((name) => [name, new Float64Array(count).fill(Number.NaN)]),
  ) as Record<SideNumber, Float64Array>
  return {
    ...numbers,
    symbol,
    stale: new Uint8Array(count),
    source: new Uint8Array(count).fill(GreeksSource.NONE),
  }
}

/** Rows without any value for these strikes and symbols. */
export function blankRows(strike: Float64Array, call: string[], put: string[]): Rows {
  const count = strike.length
  return {
    strike,
    iv: new Float64Array(count).fill(Number.NaN),
    ivSource: new Uint8Array(count).fill(GreeksSource.NONE),
    call: blankSide(call),
    put: blankSide(put),
  }
}

/** The table of one expiration. Throws when a column or an entry is not there, when the strikes
 * do not rise, or when the table does not have the strikes it says it has. */
export function tableOf(columns: Columns): Table {
  const meta = columns.metadata

  function text(name: string): string {
    const value = meta.get(name)
    if (value === undefined) throw new Error(`the snapshot does not say its ${name}`)
    return value
  }
  function number(name: string): number | undefined {
    const value = text(name)
    if (value === '') return undefined
    const x = Number(value)
    if (Number.isNaN(x)) throw new Error(`the ${name} of the snapshot is no number: ${value}`)
    return x
  }
  function given(name: string): number {
    const x = number(name)
    if (x === undefined) throw new Error(`the snapshot has no ${name}`)
    return x
  }
  function flagOf(name: string, value: string): boolean | undefined {
    if (value === '') return undefined
    if (value !== 'true' && value !== 'false') {
      throw new Error(`the ${name} of the snapshot is no flag: ${value}`)
    }
    return value === 'true'
  }
  function flag(name: string): boolean | undefined {
    return flagOf(name, text(name))
  }
  function said(name: string): boolean {
    const value = flag(name)
    if (value === undefined) throw new Error(`the snapshot has no ${name}`)
    return value
  }
  function list(name: string): string[] {
    const value = text(name)
    return value === '' ? [] : value.split(',')
  }

  const rows: Rows = {
    strike: columns.numbers('strike'),
    iv: columns.numbers('iv'),
    ivSource: sources(columns, 'iv_source'),
    call: side(columns, 'call'),
    put: side(columns, 'put'),
  }
  for (let i = 1; i < rows.strike.length; i++) {
    if (!(rows.strike[i] > rows.strike[i - 1])) throw new Error('the strikes do not rise')
  }
  const strikes = given('strikes')
  if (strikes !== columns.rows) {
    throw new Error(`the snapshot says ${strikes} strikes and has ${columns.rows}`)
  }

  const head = create(ChainHeadSchema, {
    underlying: text('underlying'),
    kind: text('kind'),
    spot: number('spot'),
    spotSource: text('spot_source'),
    spotReceivedUs: number('spot_received_us'),
    mostWindows: given('most_windows'),
    mostStrikes: given('most_strikes'),
    mostListed: given('most_listed'),
    dataTimeUs: given('data_time_us'),
    staleAfterS: given('stale_after_s'),
    earnings: text('earnings'),
    earningsTime: text('earnings_time'),
    earningsEstimated: flag('earnings_estimated'),
    marginViews: given('margin_views'),
  })
  const expiration = create(ChainExpirationSchema, {
    key: text('key'),
    root: text('root'),
    date: text('date'),
    settlement: text('settlement'),
    settlesAtUs: number('settles_at_us'),
    kind: text('expiration_kind'),
    multiplier: given('multiplier'),
    standard: said('standard'),
    strikes,
    forward: number('forward'),
    forwardSource: text('forward_source'),
    atmIv: number('atm_iv'),
    expectedMove: number('expected_move'),
    expectedMoveMethod: text('expected_move_method'),
    brokerIv: number('broker_iv'),
    exDividend: list('ex_dividend'),
    exDividendProjected: list('ex_dividend_projected').map(
      (value) => flagOf('ex_dividend_projected', value) === true,
    ),
    earningsBefore: said('earnings_before'),
    note: text('note'),
    smileModel: text('smile_model'),
    smileRmse: number('smile_rmse'),
    smileLoose: said('smile_loose'),
    smileAtLimit: said('smile_at_limit'),
    smileNote: text('smile_note'),
    stopsTradingAtUs: number('stops_trading_at_us'),
    openInterestDay: text('open_interest_day'),
    openInterestSweeping: said('open_interest_sweeping'),
    openInterestUnsent: said('open_interest_unsent'),
    smileAtUs: number('smile_at_us'),
    smileNotLive: given('smile_not_live'),
  })
  return { head, expiration, rows }
}

/** The row of a strike, or -1 when the rows have no such strike. */
export function rowOf(strike: Float64Array, value: number): number {
  let low = 0
  let high = strike.length - 1
  while (low <= high) {
    const mid = (low + high) >> 1
    const at = strike[mid]
    if (at === value) return mid
    if (at < value) low = mid + 1
    else high = mid - 1
  }
  return -1
}

/** The rows whose strikes lie from `low` to `high`, both included: the first, and the one after
 * the last. Equal when there is none. */
export function rowsWithin(strike: Float64Array, low: number, high: number): [number, number] {
  let from = 0
  let to = strike.length
  while (from < to) {
    const mid = (from + to) >> 1
    if (strike[mid] < low) from = mid + 1
    else to = mid
  }
  const first = from
  to = strike.length
  while (from < to) {
    const mid = (from + to) >> 1
    if (strike[mid] <= high) from = mid + 1
    else to = mid
  }
  return [first, Math.max(first, from)]
}
