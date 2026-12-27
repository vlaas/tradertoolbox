// A chain of the size of a real one, with made-up values, for the layout tests of the grid
// (WP-1.5: the synthetic market's widest numbers are narrower than a large index's).
//
// Nothing of it enters the app. The page asks for the chain of `MADEUP` as for any other: its
// table over REST and its topic on the connection. Playwright answers both in the wire's own
// forms, so everything of the page that reads a chain runs as it is:
//
// - `GET /api/chain?underlying=MADEUP&expiration=<key>`: an Arrow stream of the columns of the backend's
//   `arrow_stream`, with the 44 entries of its metadata.
// - The connection in its JSON form (`?wire=json`): every message goes on to the real backend
//   but those of a `chain` subscription of `MADEUP`. Such a subscription gets a snapshot with
//   every expiration, and after a `Change` the rows of its windows, as the backend sends them.
//
// What is made up: 60 expirations to 2031, among them an AM and a PM expiration of one day and
// two AM roots of one morning; 735 strikes in uneven steps from 12,000 to 38,000, with halves
// around the money; prices of eight characters, counts of six digits and one of seven; values
// that are missing, a side that is not listed, an expiration without a forward and one of an
// adjusted root.
//
// With `marks` (WP-1.5 part 2) it also has what a streaming value means on the screen: sides and
// rows that are stale, Greeks that are the broker's and Greeks that are none, notes of the view
// and of an expiration, last trading instants, and the day of the open interest. With `streamMs`
// the rows of what is asked come again at that pace, every one with other values, as the
// backend's flush sends them. `strikes` gives every expiration other strikes, and `marginViews`
// is the head's margin of rows.
//
// **The rule of a change and the receipts (WP-1.5R, part 2).** Every message names the statement
// it is made with, and every change is answered, also one that brings no row. With `delta` the
// chain sends as the backend does: after a change the rows that came in since the page was last
// told, and at a tick only the rows that moved (`moving` of them). The receipts are those of the
// real backend's session of the stream: the chain reads `live_since_us` from the `status` that
// passes through, stamps its sides, its price and its fits with it, and sends them again when the
// session is a new one, as a feed confirms its quotes. The handle that `serveMadeUp` returns can
// skip a change (one that the next overtakes), refuse a statement, state other bounds, list a new
// strike and hold the receipt of a contract back.
//
// **The quote of the symbol** (WP-1.8Q): the top line asks the topic `quotes` for it, which the fake
// broker does not know. It is answered here with a last trade at the price of the head, stamped and sent
// again as the head is.
import type { Page } from '@playwright/test'
import { type Column, ipcStream } from './arrowstream.ts'

export const UNDERLYING = 'MADEUP'
export const SPOT = 24987.65
export const FORWARD = 25003.37
export const DATA_TIME_US = Date.UTC(2026, 10, 20, 15, 0, 0) * 1000

function range(from: number, to: number, step: number): number[] {
  const out: number[] = []
  for (let k = from; k < to; k += step) out.push(k)
  return out
}

/** 735 strikes: wide steps in the wings, 2.5 around the money. */
export const STRIKES: readonly number[] = [
  ...range(12000, 20000, 250),
  ...range(20000, 23000, 50),
  ...range(23000, 24750, 10),
  ...range(24750, 25250, 2.5),
  ...range(25250, 27000, 10),
  ...range(27000, 30000, 50),
  ...range(30000, 38250, 250),
]

export interface Options {
  /** Stale sides, the broker's Greeks, notes, last trading instants, the open interest's day. */
  marks?: boolean
  /** Send the rows of what is asked again every so many ms, with other values. */
  streamMs?: number
  /** The strikes of every expiration; `STRIKES` when not given. */
  strikes?: readonly number[]
  /** `ChainHead.margin_views`; none when not given. */
  marginViews?: number
  /** Send only what changed, as the backend does: see the head of this file. */
  delta?: boolean
  /** With `delta` and `streamMs`: how many of the asked rows move at a tick; 3 when not given. */
  moving?: number
  /** The bounds of a view, in the head: a statement beyond them is refused as `INVALID`. */
  bounds?: Bounds
}

/** `ChainHead.most_windows`, `most_strikes`, `most_listed`. */
export interface Bounds {
  windows: number
  strikes: number
  listed: number
}

export const BOUNDS: Bounds = { windows: 8, strikes: 120, listed: 40 }

/** With `marks`: which side of the row of a strike is stale, by its place among the strikes. */
export function staleOf(i: number): 'call' | 'put' | 'row' | null {
  return i % 11 === 4 ? 'call' : i % 11 === 6 ? 'put' : i % 11 === 8 ? 'row' : null
}

/** With `marks`: the calls whose Greeks are the broker's, and the puts that have none. */
export const brokerCall = (i: number): boolean => i % 13 === 5
export const noGreeksPut = (i: number): boolean => i % 13 === 7

/** With `marks`: the notes of the view. */
export const NOTE_TEXT = 'made up: the broker did not answer'
export const CUT_TEXT = 'made up: 240 pairs over'
export const SMILE_TEXT = 'made up: the smile is loose'
export const INTEREST_DAY = '2026-11-19'

export interface MadeUpExpiration {
  index: number
  key: string
  root: string
  date: string
  settlement: 'am' | 'pm'
  kind: string
  standard: boolean
}

function iso(date: Date): string {
  return date.toISOString().slice(0, 10)
}

function expirations(): MadeUpExpiration[] {
  const out: Omit<MadeUpExpiration, 'index'>[] = []
  const add = (
    root: string,
    date: string,
    settlement: 'am' | 'pm',
    kind: string,
    standard = true,
  ) => out.push({ key: `${root}:${date}`, root, date, settlement, kind, standard })
  // Twelve weekdays from the first day, the weeklies of a PM root.
  const day = new Date(Date.UTC(2026, 10, 20))
  for (let n = 0; n < 12; day.setUTCDate(day.getUTCDate() + 1)) {
    if (day.getUTCDay() === 0 || day.getUTCDay() === 6) continue
    add('MADEUPW', iso(day), 'pm', 'weekly')
    n += 1
  }
  // Two AM roots of the first morning: only the root tells them apart.
  add('MADEUP', '2026-11-20', 'am', 'regular')
  add('MADEUPO', '2026-11-20', 'am', 'weekly')
  // Fridays for a quarter.
  for (let n = 0; n < 12; n++) {
    add('MADEUPW', iso(new Date(Date.UTC(2026, 11, 11 + 7 * n))), 'pm', 'weekly')
  }
  // The third Friday of 14 months: an AM monthly, and a PM weekly of the same day.
  for (let m = 0; m < 14; m++) {
    const first = new Date(Date.UTC(2026, 11 + m, 1))
    const third = 1 + ((5 - first.getUTCDay() + 7) % 7) + 14
    const date = iso(new Date(Date.UTC(2026, 11 + m, third)))
    add('MADEUP', date, 'am', 'regular')
    if (!out.some((e) => e.key === `MADEUPW:${date}`)) add('MADEUPW', date, 'pm', 'weekly')
  }
  // The ends of four quarters, of an adjusted root one, and Decembers to 2031.
  for (const date of ['2026-12-31', '2027-03-31', '2027-06-30', '2027-09-30']) {
    add('MADEUPW', date, 'pm', date.endsWith('12-31') ? 'end_of_month' : 'quarterly')
  }
  add('MADEUP1', '2027-01-15', 'pm', 'regular', false)
  for (const year of [2028, 2029, 2030, 2031]) add('MADEUP', `${year}-12-15`, 'am', 'regular')
  out.sort(
    (a, b) =>
      a.date.localeCompare(b.date) ||
      a.settlement.localeCompare(b.settlement) ||
      a.root.localeCompare(b.root),
  )
  return out.slice(0, 60).map((e, index) => ({ ...e, index }))
}

export const EXPIRATIONS: readonly MadeUpExpiration[] = expirations()

/** The expiration nearest 45 days of a standard root, by the app's rule: the PM one of
 * 2027-01-04 does not exist here, so it is a Friday. */
export function nearest45(): MadeUpExpiration {
  const today = Date.UTC(2026, 10, 20)
  let best = EXPIRATIONS[0]
  let bestDistance = Infinity
  for (const e of EXPIRATIONS) {
    if (!e.standard) continue
    const distance = Math.abs((Date.parse(e.date) - today) / 86_400_000 - 45)
    const nearer =
      distance < bestDistance ||
      (distance === bestDistance &&
        (e.date < best.date ||
          (e.date === best.date && e.settlement === 'pm' && best.settlement !== 'pm')))
    if (nearer) {
      best = e
      bestDistance = distance
    }
  }
  return best
}

const nan = 'NaN'

/** With `marks`: the expiration with a note of the view, the one with a note of its smile, and
 * the one whose open interest is being collected. */
export const CUT = EXPIRATIONS[4]
export const LOOSE = EXPIRATIONS[6]
export const SWEEPING = EXPIRATIONS[8]
/** With `marks`: the expiration whose sweep of the open interest was never sent, the one whose
 * fit is older than every session of the stream, and the one whose fit counted two quotes that
 * were not live. The last two have an IV of their own. */
export const UNSENT = EXPIRATIONS[2]
export const OLD_FIT = EXPIRATIONS[10]
export const LOOSE_FIT = EXPIRATIONS[13]

/** With `marks`: the last trading instant of an expiration within a week. A PM expiration trades
 * until 16:00 New York of its day, an AM one until 16:00 of the day before. */
export function stopsTradingUs(e: MadeUpExpiration): number | undefined {
  const day = Date.parse(`${e.date}T21:00:00Z`) - (e.settlement === 'am' ? 86_400_000 : 0)
  return day - DATA_TIME_US / 1000 > 7 * 86_400_000 ? undefined : day * 1000
}

/** The figures of an expiration, as proto3 JSON. Every third has no IV of its own and an
 * expected move by the broker's IV; one has no forward. */
function expirationJson(
  e: MadeUpExpiration,
  options: Options = {},
  stamp: number = DATA_TIME_US,
): Record<string, unknown> {
  const own = e.index % 3 !== 0
  const bare = e.index === 5
  const strikes = options.strikes ?? STRIKES
  const stops = options.marks ? stopsTradingUs(e) : undefined
  const marked = (one: MadeUpExpiration) => options.marks === true && e.index === one.index
  return {
    ...(stops === undefined ? {} : { stopsTradingAtUs: stops }),
    ...(options.marks && e.index === nearest45().index ? { openInterestDay: INTEREST_DAY } : {}),
    ...(marked(SWEEPING) || marked(UNSENT) ? { openInterestSweeping: true } : {}),
    ...(marked(UNSENT) ? { openInterestUnsent: true } : {}),
    // The fit that the figures are of: of this session, but for the one that is marked old.
    ...(own && !bare ? { smileAtUs: marked(OLD_FIT) ? DATA_TIME_US - 60e6 : stamp } : {}),
    ...(marked(LOOSE_FIT) ? { smileNotLive: 2 } : {}),
    ...(options.marks && e.index === LOOSE.index ? { smileNote: SMILE_TEXT } : {}),
    index: e.index,
    key: e.key,
    root: e.root,
    date: e.date,
    settlement: e.settlement,
    settlesAtUs: Date.parse(`${e.date}T${e.settlement === 'am' ? '14:30' : '21:00'}:00Z`) * 1000,
    kind: e.kind,
    multiplier: 100,
    standard: e.standard,
    strikes: strikes.length,
    ...(bare ? { forwardSource: 'none' } : { forward: FORWARD + e.index, forwardSource: 'parity' }),
    ...(own ? { atmIv: 0.1234 + e.index / 1000 } : {}),
    expectedMove: 1234.5 + e.index * 37.25,
    expectedMoveMethod: own ? 'straddle 0.6/0.3/0.1' : 'broker iv',
    brokerIv: 0.1299,
    note: e.standard ? '' : 'an adjusted root: no forward of its own, no own IV, no surface',
  }
}

function half(strike: number): boolean {
  return strike % 1 !== 0
}

/** The rows of the strikes from `low` to `high` of an expiration, as proto3 JSON. `tick`: how
 * often the rows were sent before; every price and Greek moves with it. */
function rowsJson(
  e: MadeUpExpiration,
  low: number,
  high: number,
  options: Options = {},
  tick = 0,
  received: (strike: number, call: boolean) => number = () => DATA_TIME_US,
): Record<string, unknown> {
  const all = options.strikes ?? STRIKES
  const strikes = all.filter((k) => k >= low && k <= high)
  const moved = (tick % 40) * 0.01
  const marks = options.marks === true
  const side = (call: boolean) => {
    const listed = (k: number) => call || !half(k)
    const stale = (i: number) =>
      marks && (staleOf(i) === 'row' || staleOf(i) === (call ? 'call' : 'put'))
    const broker = (i: number) => marks && call && brokerCall(i)
    const none = (i: number) => marks && !call && noGreeksPut(i)
    // `i`: the place of the strike among all strikes, so a row says the same in every window.
    const value = (make: (k: number, i: number) => number | string) =>
      strikes.map((k) => (listed(k) ? make(k, all.indexOf(k)) : nan))
    const greek = (make: (k: number, i: number) => number) =>
      value((k, i) => (none(i) ? nan : make(k, i)))
    return {
      symbol: strikes.map((k) => (listed(k) ? `${e.root} ${call ? 'C' : 'P'}${k}` : '')),
      bid: value((k, i) => {
        if (!call && i % 7 === 3) return nan
        const inside = Math.max(0, call ? FORWARD - k : k - FORWARD)
        return Math.round((inside + 0.4 + (i % 9) * 0.05 + moved) * 100) / 100
      }),
      ask: value((k, i) => {
        const inside = Math.max(0, call ? FORWARD - k : k - FORWARD)
        return Math.round((inside + 0.9 + (i % 9) * 0.05 + moved) * 100) / 100
      }),
      bidSize: value(() => 10),
      askSize: value(() => 12),
      quoteUs: value(() => DATA_TIME_US),
      receivedUs: value((k) => received(k, call)),
      stale: strikes.map((k) => listed(k) && stale(all.indexOf(k))),
      iv: greek((k) => 0.1234 + Math.abs(k - FORWARD) / 100000 + moved / 100),
      delta: greek((k) => {
        const d = 1 / (1 + Math.exp((k - FORWARD + moved * 100) / 400))
        return call ? d : d - 1
      }),
      gamma: greek(() => 0.0012 + moved / 100),
      theta: greek(() => -12.34 - moved),
      vega: greek(() => 31.5 + moved),
      source: strikes.map((k) => {
        const i = all.indexOf(k)
        if (!listed(k) || none(i)) return 'GREEKS_SOURCE_NONE'
        return broker(i) ? 'GREEKS_SOURCE_BROKER' : 'GREEKS_SOURCE_OWN'
      }),
      volume: value((k, i) => (i === 0 ? 1234567 : ((k * 7 + i * 131) % 99999) + tick)),
      openInterest: value((k, i) => (i === 1 ? 987654 : (k * 13 + i * 977) % 987654)),
    }
  }
  const call = side(true)
  const put = side(false)
  return {
    expiration: strikes.map(() => e.index),
    strike: strikes,
    iv: strikes.map((k) => 0.1234 + Math.abs(k - FORWARD) / 100000 + moved / 100),
    // The IV of a row is its out-of-the-money side's: the call from the forward up.
    ivSource: strikes.map((k) => (k >= FORWARD ? call : put).source[strikes.indexOf(k)]),
    call,
    put,
  }
}

/** The Arrow stream of an expiration: its strikes and symbols, and no value, as the backend's
 * route gives a chain that nothing holds. */
export function tableBytes(e: MadeUpExpiration, options: Options = {}): Uint8Array {
  const strikes = options.strikes ?? STRIKES
  const count = strikes.length
  const blank = () => new Float64Array(count).fill(Number.NaN)
  const columns: Record<string, Column> = { strike: Float64Array.from(strikes), iv: blank() }
  for (const prefix of ['call', 'put'] as const) {
    const listed = (k: number) => prefix === 'call' || !half(k)
    columns[`${prefix}_symbol`] = strikes.map((k) =>
      listed(k) ? `${e.root} ${prefix === 'call' ? 'C' : 'P'}${k}` : '',
    )
    for (const name of [
      'bid',
      'ask',
      'bid_size',
      'ask_size',
      'iv',
      'delta',
      'gamma',
      'theta',
      'vega',
      'volume',
      'open_interest',
      'quote_us',
    ]) {
      columns[`${prefix}_${name}`] = blank()
    }
    columns[`${prefix}_stale`] = strikes.map(() => false)
    columns[`${prefix}_source`] = strikes.map(() => 'none')
    columns[`${prefix}_received_us`] = blank()
  }
  columns.iv_source = strikes.map(() => 'none')
  const bounds = options.bounds ?? BOUNDS
  const figures = expirationJson(e, options)
  const text = (name: string) => (figures[name] === undefined ? '' : String(figures[name]))
  return ipcStream(columns, {
    underlying: UNDERLYING,
    kind: 'index',
    spot: String(SPOT),
    spot_source: 'trade',
    spot_received_us: String(DATA_TIME_US),
    most_windows: String(bounds.windows),
    most_strikes: String(bounds.strikes),
    most_listed: String(bounds.listed),
    data_time_us: String(DATA_TIME_US),
    stale_after_s: '120.0',
    earnings: '',
    earnings_time: '',
    earnings_estimated: '',
    margin_views: String(options.marginViews ?? 0),
    key: e.key,
    root: e.root,
    date: e.date,
    settlement: e.settlement,
    settles_at_us: text('settlesAtUs'),
    expiration_kind: e.kind,
    multiplier: '100.0',
    standard: String(e.standard),
    strikes: String(count),
    forward: text('forward'),
    forward_source: text('forwardSource'),
    atm_iv: text('atmIv'),
    expected_move: text('expectedMove'),
    expected_move_method: text('expectedMoveMethod'),
    broker_iv: text('brokerIv'),
    ex_dividend: '',
    ex_dividend_projected: '',
    earnings_before: 'false',
    note: text('note'),
    smile_model: '',
    smile_rmse: '',
    smile_loose: 'false',
    smile_at_limit: 'false',
    smile_note: text('smileNote'),
    stops_trading_at_us: text('stopsTradingAtUs'),
    open_interest_day: text('openInterestDay'),
    open_interest_sweeping: String(figures.openInterestSweeping === true),
    open_interest_unsent: String(figures.openInterestUnsent === true),
    smile_at_us: text('smileAtUs'),
    smile_not_live: String(figures.smileNotLive ?? 0),
  })
}

interface Window {
  expiration: string
  low?: number
  high?: number
}

interface ChainTopic {
  underlying?: string
  window?: Window[]
  listed?: string[]
  extras?: boolean
}

function notesJson(options: Options): Record<string, unknown> {
  if (!options.marks) return {}
  return {
    note: [
      { symbol: UNDERLYING, kind: 'NOTE_KIND_UNREACHABLE', text: NOTE_TEXT },
      { symbol: CUT.key, kind: 'NOTE_KIND_CUT', text: CUT_TEXT },
    ],
  }
}

/** One `ChainRows` of several: the columns put after each other. */
function joined(parts: Record<string, unknown>[]): Record<string, unknown> | undefined {
  if (parts.length === 0) return undefined
  const join = (pick: (part: Record<string, unknown>) => unknown): unknown[] =>
    parts.flatMap((part) => pick(part) as unknown[])
  const side = (name: 'call' | 'put') =>
    Object.fromEntries(
      Object.keys(parts[0][name] as object).map((column) => [
        column,
        join((part) => (part[name] as Record<string, unknown>)[column]),
      ]),
    )
  return {
    expiration: join((part) => part.expiration),
    strike: join((part) => part.strike),
    iv: join((part) => part.iv),
    ivSource: join((part) => part.ivSource),
    call: side('call'),
    put: side('put'),
  }
}

export interface MadeUp {
  /** The topics that the page stated for the made-up chain, in their order: the `Subscribe`
   * first, then every `Change`. */
  topics: ChainTopic[]
  /** The number of each of those statements; 0 where the page numbered nothing. */
  statements: number[]
  /** The messages with rows that were sent, and the rows in them. */
  sent: { messages: number; rows: number }
  /** The next `Change` is not served, as one that the next one overtakes: nothing names it, and
   * what the chain holds for the page stays as it was. */
  skip(): void
  /** The next statements with a window, `Subscribe` or `Change`, are refused as `INVALID`: one,
   * or so many. */
  refuse(times?: number): void
  /** Other bounds from now on: a statement beyond them is refused, and the head of the next
   * snapshot states them. */
  bounds(bounds: Bounds): void
  /** A strike is listed anew: the table has it from now on, and every subscription gets a
   * snapshot, as when the backend has read the documents again. */
  list(strike: number): void
  /** The receipt of a contract is held back: its side keeps the receipt it was last sent with,
   * also when the session of the stream is a new one. */
  hold(key: string, strike: number, right: 'call' | 'put'): void
}

interface Sub {
  topic: ChainTopic
  statement: number
  /** The rows that the page was last told to hold: `<key>|<strike>`. */
  rows: Set<string>
  /** How many ticks have moved rows of it. */
  turn: number
}

/** Serve the made-up chain to a page. Call it before the page is opened, and open the page with
 * `?wire=json`. */
export async function serveMadeUp(page: Page, options: Options = {}): Promise<MadeUp> {
  const strikes = [...(options.strikes ?? STRIKES)]
  let bounds = options.bounds ?? BOUNDS
  /** The options as they are now: the strikes and the bounds can change. */
  const now = (): Options => ({ ...options, strikes, bounds })
  let skipNext = false
  let refuseNext = 0
  const held = new Map<string, number>()
  /** `live_since_us` of the real backend's last `status`; null before one came, or without. */
  let since: number | null = null
  let statusSeen = false
  const whenStatus: (() => void)[] = []
  let again: () => void = () => {}
  let relist: () => void = () => {}

  const made: MadeUp = {
    topics: [],
    statements: [],
    sent: { messages: 0, rows: 0 },
    skip: () => void (skipNext = true),
    refuse: (times = 1) => void (refuseNext = times),
    bounds: (next) => void (bounds = next),
    list: (strike) => {
      if (!strikes.includes(strike)) {
        strikes.push(strike)
        strikes.sort((a, b) => a - b)
      }
      relist()
    },
    hold: (key, strike, right) => {
      held.set(`${key}|${strike}|${right}`, since ?? DATA_TIME_US)
    },
  }

  const ofMadeUp = (url: URL) =>
    url.pathname === '/api/chain' && url.searchParams.get('underlying') === UNDERLYING
  await page.route(ofMadeUp, async (route) => {
    const key = new URL(route.request().url()).searchParams.get('expiration') ?? ''
    const e = EXPIRATIONS.find((one) => one.key === key)
    if (e === undefined) {
      await route.fulfill({
        status: 404,
        json: { code: 'chain', message: 'no open expiration of this key' },
      })
      return
    }
    await route.fulfill({
      status: 200,
      contentType: 'application/vnd.apache.arrow.stream',
      body: Buffer.from(tableBytes(e, now())),
    })
  })
  await page.routeWebSocket(/\/api\/ws/, (ws) => {
    const server = ws.connectToServer()
    /** The subscriptions of the made-up chain. */
    const ours = new Map<number, Sub>()
    /** The subscriptions of `quotes` for the made-up symbol, with the statement of each. */
    const quoted = new Map<number, number>()
    const stamp = (): number => since ?? DATA_TIME_US
    const receipt =
      (e: MadeUpExpiration) =>
      (strike: number, call: boolean): number =>
        held.get(`${e.key}|${strike}|${call ? 'call' : 'put'}`) ?? stamp()

    /** The rows that a topic asks: `<key>|<strike>`, in the order of its windows. */
    const asked = (topic: ChainTopic): string[] => {
      const out: string[] = []
      for (const window of topic.window ?? []) {
        const { low, high } = window
        if (low === undefined || high === undefined) continue
        if (!EXPIRATIONS.some((one) => one.key === window.expiration)) continue
        for (const k of strikes) if (k >= low && k <= high) out.push(`${window.expiration}|${k}`)
      }
      return out
    }
    const rowsJsonOf = (rows: Iterable<string>, tick: number) => {
      const parts: Record<string, unknown>[] = []
      for (const row of rows) {
        const [key, strike] = row.split('|')
        const e = EXPIRATIONS.find((one) => one.key === key)
        if (e === undefined) continue
        parts.push(rowsJson(e, Number(strike), Number(strike), now(), tick, receipt(e)))
      }
      return joined(parts)
    }
    const headJson = () => ({
      underlying: UNDERLYING,
      kind: 'index',
      spot: SPOT,
      spotSource: 'trade',
      spotReceivedUs: stamp(),
      dataTimeUs: DATA_TIME_US,
      staleAfterS: 120,
      mostWindows: bounds.windows,
      mostStrikes: bounds.strikes,
      mostListed: bounds.listed,
      ...(options.marginViews === undefined ? {} : { marginViews: options.marginViews }),
    })
    const send = (id: number, sub: Sub, chain: Record<string, unknown>, snapshot = false): void => {
      const rows = chain.rows as { strike: unknown[] } | undefined
      if (rows !== undefined) {
        made.sent.messages += 1
        made.sent.rows += rows.strike.length
      } else delete chain.rows
      ws.send(
        JSON.stringify({ id, ...(snapshot ? { snapshot } : {}), statement: sub.statement, chain }),
      )
    }
    const sendQuote = (id: number, statement: number, snapshot = false): void => {
      const none = ['NaN']
      const rows = {
        symbol: [UNDERLYING],
        bid: none,
        ask: none,
        bidSize: none,
        askSize: none,
        last: [SPOT],
        lastSize: none,
        dayVolume: none,
        prevClose: [SPOT],
        quoteReceivedUs: none,
        tradeReceivedUs: [stamp()],
      }
      ws.send(
        JSON.stringify({ id, ...(snapshot ? { snapshot } : {}), statement, quotes: { rows } }),
      )
    }
    const snapshot = (id: number, sub: Sub): void => {
      sub.rows = new Set(asked(sub.topic))
      send(
        id,
        sub,
        {
          head: headJson(),
          expiration: EXPIRATIONS.map((e) => expirationJson(e, now(), stamp())),
          rows: rowsJsonOf(sub.rows, sub.turn),
          notes: notesJson(options),
        },
        true,
      )
    }
    /** Why a topic cannot be served, or null. */
    const beyond = (topic: ChainTopic): string | null => {
      const windows = topic.window ?? []
      if (windows.length > bounds.windows) return `a view holds ${bounds.windows} windows at most`
      if ((topic.listed ?? []).length > bounds.listed) {
        return `a view lists ${bounds.listed} expirations at most`
      }
      for (const { low, high } of windows) {
        if (low === undefined || high === undefined) continue
        const count = strikes.filter((k) => k >= low && k <= high).length
        if (count > bounds.strikes) return `a window holds ${bounds.strikes} at most`
      }
      return null
    }
    const refused = (id: number, topic: ChainTopic): boolean => {
      let reason = beyond(topic)
      if (reason === null && refuseNext > 0 && (topic.window ?? []).length > 0) {
        refuseNext -= 1
        reason = 'refused by the test'
      }
      if (reason === null) return false
      ours.delete(id)
      ws.send(JSON.stringify({ id, refused: { kind: 'REFUSAL_KIND_INVALID', reason } }))
      return true
    }

    // The session of the stream is a new one: the feed confirms its quotes, so every side, the
    // price and the fits come again with the new receipt. A receipt that is held back stays.
    again = () => {
      for (const [id, statement] of quoted) sendQuote(id, statement)
      for (const [id, sub] of ours) {
        send(id, sub, {
          head: headJson(),
          expiration: EXPIRATIONS.map((e) => expirationJson(e, now(), stamp())),
          rows: rowsJsonOf(sub.rows, sub.turn),
        })
      }
    }
    relist = () => {
      for (const [id, sub] of ours) snapshot(id, sub)
    }
    server.onMessage((message) => {
      ws.send(message)
      if (typeof message !== 'string' || !message.includes('"status"')) return
      let status: { liveSinceUs?: number } | undefined
      try {
        status = (JSON.parse(message) as { status?: { liveSinceUs?: number } }).status
      } catch {
        return
      }
      if (status === undefined) return
      const next = status.liveSinceUs ?? null
      const changed = next !== since
      since = next
      if (!statusSeen) {
        statusSeen = true
        for (const run of whenStatus.splice(0)) run()
      } else if (changed && next !== null) again()
    })

    let timer: ReturnType<typeof setInterval> | undefined
    if (options.streamMs !== undefined) {
      const moving = options.moving ?? 3
      timer = setInterval(() => {
        for (const [id, sub] of ours) {
          sub.turn += 1
          const rows = [...sub.rows]
          if (rows.length === 0) continue
          if (!options.delta) {
            send(id, sub, { rows: rowsJsonOf(rows, sub.turn) })
            continue
          }
          const moved: string[] = []
          for (let j = 0; j < Math.min(moving, rows.length); j++) {
            moved.push(rows[(sub.turn * moving + j) % rows.length])
          }
          if (moved.length > 0) send(id, sub, { rows: rowsJsonOf(moved, sub.turn) })
        }
      }, options.streamMs)
    }
    // A handler of the close takes the forwarding of it over.
    ws.onClose((code, reason) => {
      clearInterval(timer)
      again = relist = () => {}
      server.close({ code, reason })
    })
    ws.onMessage((message) => {
      const text = typeof message === 'string' ? message : message.toString()
      let read: {
        subscribe?: {
          id: number
          chain?: ChainTopic
          quotes?: { symbol?: string[] }
          statement?: number
        }
        change?: { id: number; chain?: ChainTopic; statement?: number }
        unsubscribe?: { id: number }
      }
      try {
        read = JSON.parse(text)
      } catch {
        server.send(message)
        return
      }
      const subscribed = read.subscribe
      if (subscribed?.chain?.underlying === UNDERLYING) {
        const topic = subscribed.chain
        made.topics.push(topic)
        made.statements.push(subscribed.statement ?? 0)
        const answer = (): void => {
          if (refused(subscribed.id, topic)) return
          const sub: Sub = { topic, statement: subscribed.statement ?? 0, rows: new Set(), turn: 0 }
          ours.set(subscribed.id, sub)
          snapshot(subscribed.id, sub)
        }
        // The receipts are those of the backend's session: its status first.
        if (statusSeen) answer()
        else whenStatus.push(answer)
        return
      }
      // Asked after the head, and so after the status.
      if (subscribed?.quotes?.symbol?.[0] === UNDERLYING) {
        const statement = subscribed.statement ?? 0
        quoted.set(subscribed.id, statement)
        sendQuote(subscribed.id, statement, true)
        return
      }
      const changed = read.change
      const sub = changed === undefined ? undefined : ours.get(changed.id)
      if (changed !== undefined && sub !== undefined) {
        const topic = changed.chain ?? {}
        made.topics.push(topic)
        made.statements.push(changed.statement ?? 0)
        if (skipNext) {
          skipNext = false
          return
        }
        if (refused(changed.id, topic)) return
        const before = sub.rows
        sub.topic = topic
        sub.statement = changed.statement ?? 0
        sub.rows = new Set(asked(topic))
        // As the backend does: the rows that came in since the page was last told, each whole,
        // in a message that is no snapshot and names the statement; also when there is none.
        const cameIn = options.delta ? [...sub.rows].filter((row) => !before.has(row)) : sub.rows
        send(changed.id, sub, { rows: rowsJsonOf(cameIn, sub.turn) })
        return
      }
      if (read.unsubscribe !== undefined) {
        const { id } = read.unsubscribe
        if (ours.delete(id) || quoted.delete(id)) return
      }
      server.send(message)
    })
  })
  return made
}
