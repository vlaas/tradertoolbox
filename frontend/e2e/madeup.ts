// A chain of the size of a real one, with made-up values, for the layout tests of the grid
// (WP-1.5: the synthetic market's widest numbers are narrower than a large index's).
//
// Nothing of it enters the app. The page asks for the chain of `MADEUP` as for any other: its
// table over REST and its topic on the connection. Playwright answers both in the wire's own
// forms, so everything of the page that reads a chain runs as it is:
//
// - `GET /api/chain/MADEUP/<key>`: an Arrow stream of the columns of the backend's
//   `arrow_stream`, with the 37 entries of its metadata.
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
}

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

/** With `marks`: the last trading instant of an expiration within a week. A PM expiration trades
 * until 16:00 New York of its day, an AM one until 16:00 of the day before. */
export function stopsTradingUs(e: MadeUpExpiration): number | undefined {
  const day = Date.parse(`${e.date}T21:00:00Z`) - (e.settlement === 'am' ? 86_400_000 : 0)
  return day - DATA_TIME_US / 1000 > 7 * 86_400_000 ? undefined : day * 1000
}

/** The figures of an expiration, as proto3 JSON. Every third has no IV of its own and an
 * expected move by the broker's IV; one has no forward. */
function expirationJson(e: MadeUpExpiration, options: Options = {}): Record<string, unknown> {
  const own = e.index % 3 !== 0
  const bare = e.index === 5
  const strikes = options.strikes ?? STRIKES
  const stops = options.marks ? stopsTradingUs(e) : undefined
  return {
    ...(stops === undefined ? {} : { stopsTradingAtUs: stops }),
    ...(options.marks && e.index === nearest45().index ? { openInterestDay: INTEREST_DAY } : {}),
    ...(options.marks && e.index === SWEEPING.index ? { openInterestSweeping: true } : {}),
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
      receivedUs: value(() => DATA_TIME_US),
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
  }
  const figures = expirationJson(e, options)
  const text = (name: string) => (figures[name] === undefined ? '' : String(figures[name]))
  return ipcStream(columns, {
    underlying: UNDERLYING,
    kind: 'index',
    spot: String(SPOT),
    spot_source: 'trade',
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

function rowsOf(topic: ChainTopic, options: Options = {}, tick = 0): Record<string, unknown>[] {
  const parts: Record<string, unknown>[] = []
  for (const window of topic.window ?? []) {
    const e = EXPIRATIONS.find((one) => one.key === window.expiration)
    if (e === undefined || window.low === undefined || window.high === undefined) continue
    parts.push(rowsJson(e, window.low, window.high, options, tick))
  }
  return parts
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
  /** The messages with rows that were sent, and the rows in them. */
  sent: { messages: number; rows: number }
}

/** Serve the made-up chain to a page. Call it before the page is opened, and open the page with
 * `?wire=json`. */
export async function serveMadeUp(page: Page, options: Options = {}): Promise<MadeUp> {
  const made: MadeUp = { topics: [], sent: { messages: 0, rows: 0 } }
  await page.route(`**/api/chain/${UNDERLYING}/**`, async (route) => {
    const key = decodeURIComponent(new URL(route.request().url()).pathname.split('/').pop() ?? '')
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
      body: Buffer.from(tableBytes(e, options)),
    })
  })
  await page.routeWebSocket(/\/api\/ws/, (ws) => {
    const server = ws.connectToServer()
    /** The topic of each subscription of the made-up chain, as it was stated last. */
    const ours = new Map<number, ChainTopic>()
    const rowsTo = (id: number, topic: ChainTopic, tick: number): void => {
      const rows = joined(rowsOf(topic, options, tick))
      if (rows === undefined) return
      made.sent.messages += 1
      made.sent.rows += (rows.strike as unknown[]).length
      ws.send(JSON.stringify({ id, chain: { rows } }))
    }
    if (options.streamMs !== undefined) {
      let tick = 0
      const timer = setInterval(() => {
        tick += 1
        for (const [id, topic] of ours) rowsTo(id, topic, tick)
      }, options.streamMs)
      // A handler of the close takes the forwarding of it over.
      ws.onClose((code, reason) => {
        clearInterval(timer)
        server.close({ code, reason })
      })
    }
    ws.onMessage((message) => {
      const text = typeof message === 'string' ? message : message.toString()
      let read: {
        subscribe?: { id: number; chain?: ChainTopic }
        change?: { id: number; chain?: ChainTopic }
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
        ours.set(subscribed.id, subscribed.chain)
        made.topics.push(subscribed.chain)
        ws.send(
          JSON.stringify({
            id: subscribed.id,
            snapshot: true,
            chain: {
              head: {
                underlying: UNDERLYING,
                kind: 'index',
                spot: SPOT,
                spotSource: 'trade',
                dataTimeUs: DATA_TIME_US,
                staleAfterS: 120,
                ...(options.marginViews === undefined ? {} : { marginViews: options.marginViews }),
              },
              expiration: EXPIRATIONS.map((e) => expirationJson(e, options)),
              rows: joined(rowsOf(subscribed.chain, options)),
              notes: notesJson(options),
            },
          }),
        )
        return
      }
      const changed = read.change
      if (changed !== undefined && ours.has(changed.id)) {
        const topic = changed.chain ?? {}
        ours.set(changed.id, topic)
        made.topics.push(topic)
        // As the backend does: the rows that came in, in a message that is no snapshot.
        rowsTo(changed.id, topic, 0)
        return
      }
      if (read.unsubscribe !== undefined && ours.delete(read.unsubscribe.id)) return
      server.send(message)
    })
  })
  return made
}
