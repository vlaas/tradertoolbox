/** The rows of a watchlist that is shown (WB-09; WP-1.8, part 4, P4 and P5): a subscription of the
 * topic `quotes` by the list's id, as its messages build them (channel.proto, `QuotesTopic.list`).
 *
 * - **The quotes** are read as the quote list's are (`lib/quoterows.ts`): a snapshot replaces
 *   everything, a change carries the rows that changed.
 * - **The list** comes in every snapshot, with its entries in their order. An entry of a kind that
 *   is not quoted has no row, no note and no figure: it is drawn muted from the list alone.
 * - **The metrics** (the broker's IV rank and the next earnings date) come in a snapshot and when
 *   they were read again; unset, they are as they were. `problem` says why figures are missing.
 *
 * And the words of what a row shows: the change in percent, the earnings date, the broker's rank
 * with its time (also the top line's). */
import type { Quotes } from '../gen/s3t/wire/v1/channel_pb'
import { daysBetween } from './chain/figures'
import { cell } from './columns'
import { dayOf, decimal, hmZoned, MISSING } from './format'
import { apply, EMPTY as NO_QUOTES, type QuotesView } from './quoterows'
import { kindWord, opens } from './search'
import type { Reader } from './topic'

export interface Entry {
  symbol: string
  kind: string
  /** Its quotes are asked: a stock, an ETF or an index. */
  quoted: boolean
}

/** Why the broker's metrics give no rank of a symbol (`MetricRows.missing`; WP-1.8R): they were not read
 * yet, the broker has none of it, or it states no rank in them. Empty where there is one, and where the
 * backend does not say. */
export type Missing = '' | 'unread' | 'none' | 'unstated'

export interface Metric {
  /** The broker's IV rank, 0 to 100 and above; null where it states none. */
  rank: number | null
  rankAtUs: number | null
  /** The next earnings date, ISO; null where none is stated ahead. */
  earnings: string | null
  /** `before_open`, `after_close`; null where the broker does not say. */
  earningsTime: string | null
  missing: Missing
}

export interface ListView {
  id: string
  name: string
  revision: number
  entries: readonly Entry[]
  quotes: QuotesView
  metrics: ReadonlyMap<string, Metric>
  /** Why figures are missing; null where they were read. */
  problem: string | null
}

export const EMPTY: ListView = {
  id: '',
  name: '',
  revision: 0,
  entries: [],
  quotes: NO_QUOTES,
  metrics: new Map(),
  problem: null,
}

/** The view after one message. Throws when the columns of the message differ in length. */
export function applyList(view: ListView, message: Quotes, snapshot: boolean): ListView {
  const base = snapshot ? EMPTY : view
  const quotes = apply(view.quotes, message, snapshot)
  const list = message.list
  const head =
    list === undefined
      ? base
      : {
          id: list.id,
          name: list.name,
          revision: list.revision,
          entries: list.entry.map(({ symbol, kind }) => ({ symbol, kind, quoted: opens(kind) })),
        }
  let { metrics, problem } = base
  const m = message.metrics
  if (m !== undefined) {
    const n = m.symbol.length
    for (const column of [m.brokerIvRank, m.brokerIvRankAtUs, m.earnings, m.earningsTime]) {
      if (column.length !== n) throw new Error('columns of different lengths')
    }
    // A backend of before 2026-12-23 sends no such column.
    if (m.missing.length !== 0 && m.missing.length !== n) {
      throw new Error('columns of different lengths')
    }
    const read = new Map<string, Metric>()
    for (let i = 0; i < n; i++) {
      read.set(m.symbol[i], {
        rank: cell(m.brokerIvRank, i),
        rankAtUs: cell(m.brokerIvRankAtUs, i),
        earnings: m.earnings[i] || null,
        earningsTime: m.earningsTime[i] || null,
        missing: missingOf(m.missing[i]),
      })
    }
    metrics = read
    problem = m.problem || null
  }
  return {
    id: head.id,
    name: head.name,
    revision: head.revision,
    entries: head.entries,
    quotes,
    metrics,
    problem,
  }
}

const MISSING_KINDS: readonly Missing[] = ['unread', 'none', 'unstated']

function missingOf(text: string | undefined): Missing {
  return MISSING_KINDS.find((one) => one === text) ?? ''
}

/** The reader of the topic for its store (`lib/topic.ts`). */
export const LIST: Reader<ListView> = {
  empty: EMPTY,
  apply(view, message) {
    if (message.body.case !== 'quotes') throw new Error('not a message of this topic')
    return applyList(view, message.body.value, message.snapshot)
  },
}

// ------------------------------------------------------------------ what a row says

/** The change against the previous close in percent, signed, 2 decimals: "+0.42%"; a dash where a
 * price is missing. */
export function changeWords(last: number | null, prevClose: number | null): string {
  if (last === null || prevClose === null || prevClose === 0) return MISSING
  const change = ((last - prevClose) / prevClose) * 100
  const words = decimal(change, 2)
  return `${words.startsWith('-') || words === '0.00' ? '' : '+'}${words}%`
}

const TIMES: Record<string, string> = {
  before_open: 'before the open',
  after_close: 'after the close',
}

/** The earnings date whole with the days to it from the market's day, "2026-11-29 (9d)" (the
 * owner's look, 2026-12-22); its time in the title, "Earnings 2026-11-29, after the close". `today`
 * is the New York date of the data (`marketDate`); empty while it is not known: then no days. */
export function earningsWords(
  earnings: string | null,
  time: string | null,
  today = '',
): { short: string; whole: string } {
  if (earnings === null || !/^\d{4}-\d{2}-\d{2}$/.test(earnings)) {
    return { short: MISSING, whole: 'No earnings date stated ahead' }
  }
  const short = today === '' ? earnings : `${earnings} (${daysBetween(today, earnings)}d)`
  const when = time === null ? '' : `, ${TIMES[time] ?? time}`
  return { short, whole: `Earnings ${earnings}${when}` }
}

/** The broker's IV rank as the top line and a row show it, "31", and its title: named as the
 * broker's, with the time of its figure in the shown zone (GEN-06, UI-12; P5). */
export function rankWords(
  rank: number | null | undefined,
  atUs: number | null | undefined,
  symbol: string,
  zone: string,
): { short: string; whole: string } {
  if (rank === null || rank === undefined || Number.isNaN(rank)) {
    return { short: MISSING, whole: `The broker states no IV rank for ${symbol}` }
  }
  const at =
    atUs === null || atUs === undefined || Number.isNaN(atUs)
      ? ''
      : `, of ${dayOf(atUs, zone)} ${hmZoned(atUs, zone)}`
  return {
    short: decimal(rank, 0),
    whole: `The broker's IV rank: ${decimal(rank, 1)}${at}. The application's own rank comes with R3.`,
  }
}

/** What stands for the rank and for the earnings date of a symbol whose metrics are not there; null where
 * they are, and each says for itself what it lacks. */
export function unreadWords(
  missing: Missing,
  symbol: string,
): { short: string; whole: string } | null {
  if (missing === 'unread') {
    return { short: '…', whole: `The broker's metrics of ${symbol} were not read yet` }
  }
  if (missing === 'none') {
    return { short: MISSING, whole: `The broker has no metrics of ${symbol}` }
  }
  return null
}

/** What a row says of the rank and the earnings date by its accessible name. */
export function metricsSaid(metric: Metric | undefined, rank: string, earnings: string): string {
  if (metric?.missing === 'unread') return "the broker's metrics of it were not read yet"
  if (metric?.missing === 'none') return 'the broker has no metrics of it'
  return [
    rank === MISSING ? "no IV rank of the broker's" : `the broker's IV rank ${rank}`,
    earnings === MISSING ? 'no earnings date' : `earnings ${earnings}`,
  ].join(', ')
}

/** The title of a price in a column that shows `fits` characters: the whole figure where it is cut. */
export function cutTitle(figure: string, fits: number): string | undefined {
  return figure.length > fits ? figure : undefined
}

/** An entry that is not quoted: its kind, and that it is not shown yet. */
export function unquotedWords(kind: string): string {
  return `${kindWord(kind)} · not shown yet`
}
