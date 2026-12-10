/** When the payoff panel asks the backend, and what (WB-10; decision D9). Pure: the store
 * (`stores/payoff.svelte.ts`) holds the attempts and the timer, and asks through the working
 * ticket's one queue (`Working.ask`), one question at a time.
 *
 * - **Three questions:** the grid without a shift (`plain`: the lines at expiry and now), the grid
 *   with the shift (`shifted`: the line of the date and the table; only while a shift is not 0),
 *   and the probability below a price (`below`; only with an option leg that counts). In that order.
 * - **Each has a key**: the ticket, its revision and the request. A question whose key is not the
 *   last one asked is asked at once.
 * - **Nothing is asked** while the page is hidden; after it is shown, until the ticket's topic has
 *   sent its first fresh message; without a ticket or a leg that counts; before the evaluation of
 *   the record's revision has come with a payoff; and while an option leg that counts has no IV or
 *   the underlying no price (`priced`): the grid values every option by the model, and is refused
 *   with 503 then, where the payoff of one expiration needs the mids alone (seen in the browser
 *   suite, 2026-12-10: "no IV for the 5800 put of SPXW:2026-12-31" right after a click).
 * - **Asked again:** a grid when the evaluation moved on, at most every 5 s; `below` every 10 s,
 *   which keeps the date's need (`[ticket] dated_s`, 15 s), and every second while a column that the
 *   pointer reads has no values (its quotes are asked first), up to 20 tries; a refusal of 503 or no
 *   answer at the next evaluation, after a second at the least; a 422 or a 404 not with the same key.
 * - **What is known to be refused is never asked:** a range from zero (the prices start above it,
 *   `sizes.ts`), a ticket without a payoff, `below` without an option leg that counts. `below` of
 *   the replica is asked at the expiration alone: it has no rule before it. */
import type { BelowQuery, BelowRecord, GridQuery } from '../api'
import { MARKET_IMPLIED, type Model } from '../ticket/numbers'
import type { Prices } from './sizes'

export type Kind = 'plain' | 'shifted' | 'below'

export type Question =
  | { kind: 'plain' | 'shifted'; key: string; id: string; revision: number; query: GridQuery }
  | { kind: 'below'; key: string; id: string; revision: number; query: BelowQuery }

/** What the questions are made from. */
export interface Situation {
  hidden: boolean
  /** The ticket's topic is current: it has sent a message since the page was last shown. */
  fresh: boolean
  /** The record: its id, its revision, how many legs count, and how many of them are options. */
  record: { id: string; revision: number; counted: number; options: number } | null
  /** The evaluation the topic told last. `horizon`: the key of the first expiration that counts. */
  evaluation: {
    id: string
    revision: number
    payoff: boolean
    /** Every option leg that counts and has not settled has its IV, and the underlying a price. */
    priced: boolean
    horizon: string
    dataTimeUs: number
  } | null
  prices: Prices | null
  dates: number
  /** The index of the selected date. */
  shown: number
  /** Volatility points for every leg. */
  shift: number
  /** Volatility points by the key of an expiration, in place of `shift`; only those set. */
  shifts: Readonly<Record<string, number>>
  model: Model
}

/** The last time a question of a kind was asked. */
export interface Attempt {
  key: string
  /** When its answer came, in ms. */
  at: number
  /** The data time of the evaluation it was asked under, in µs. */
  dataTimeUs: number
  /** The status of a refusal, 0 for no answer; null for an answer. */
  status: number | null
  /** How many times in a row it was answered with a column the pointer reads without values. */
  empty: number
}

export type Attempts = Partial<Record<Kind, Attempt>>

export const GRID_REFRESH_MS = 5_000
export const BELOW_REFRESH_MS = 10_000
export const EMPTY_RETRY_MS = 1_000
export const EMPTY_TRIES = 20
export const REFUSED_RETRY_MS = 1_000

/** Whether anything may be asked now, and why not. */
export function blocked(s: Situation): string | null {
  if (s.hidden) return 'hidden'
  if (s.record === null) return 'no ticket'
  if (s.record.counted === 0) return 'nothing counts'
  if (!s.fresh) return 'not fresh'
  const e = s.evaluation
  if (e === null || e.id !== s.record.id || e.revision !== s.record.revision) return 'not evaluated'
  if (!e.payoff) return 'no payoff'
  if (!e.priced) return 'not priced'
  if (s.prices === null) return 'no range'
  return null
}

/** A shift is asked: for every leg, or for an expiration. */
export function shifted(s: Pick<Situation, 'shift' | 'shifts'>): boolean {
  return s.shift !== 0 || Object.values(s.shifts).some((v) => v !== 0)
}

function keyOf(kind: Kind, id: string, revision: number, query: object): string {
  return JSON.stringify([kind, id, revision, query])
}

/** The questions the panel wants answered now, in the order they are asked. */
export function questions(s: Situation): Question[] {
  if (blocked(s) !== null) return []
  const { id, revision, options } = s.record!
  const horizon = s.evaluation!.horizon
  const { low, high, count } = s.prices!
  const found: Question[] = []
  const plain: GridQuery = { low, high, prices: count, dates: s.dates, shift: 0, shifts: {} }
  found.push({
    kind: 'plain',
    id,
    revision,
    query: plain,
    key: keyOf('plain', id, revision, plain),
  })
  if (shifted(s)) {
    const shifts: Record<string, number> = {}
    for (const [key, value] of Object.entries(s.shifts)) shifts[key] = value
    const query: GridQuery = { ...plain, shift: s.shift, shifts }
    found.push({ kind: 'shifted', id, revision, query, key: keyOf('shifted', id, revision, query) })
  }
  if (options > 0 && horizon !== '') {
    const market = s.model === MARKET_IMPLIED
    const query: BelowQuery = {
      low,
      high,
      prices: count,
      dates: market ? s.dates : 1,
      expiration: horizon,
      model: s.model,
      shown: market ? Math.max(0, Math.min(s.dates - 1, s.shown)) : 0,
    }
    found.push({ kind: 'below', id, revision, query, key: keyOf('below', id, revision, query) })
  }
  return found
}

/** When a question is due, in ms: at once (0) when its key was not the last asked, never
 * (Infinity) when nothing makes it due. */
export function dueAt(q: Question, attempt: Attempt | undefined, s: Situation): number {
  if (attempt === undefined || attempt.key !== q.key) return 0
  const moved = (s.evaluation?.dataTimeUs ?? 0) > attempt.dataTimeUs
  if (attempt.status !== null) {
    if (attempt.status === 422 || attempt.status === 404) return Infinity
    return moved ? attempt.at + REFUSED_RETRY_MS : Infinity
  }
  if (q.kind === 'below') {
    if (attempt.empty > 0) {
      return attempt.at + (attempt.empty < EMPTY_TRIES ? EMPTY_RETRY_MS : BELOW_REFRESH_MS)
    }
    return attempt.at + BELOW_REFRESH_MS
  }
  return moved ? attempt.at + GRID_REFRESH_MS : Infinity
}

/** The first question that is due at `now`; null for none. */
export function next(s: Situation, attempts: Attempts, now: number): Question | null {
  for (const q of questions(s)) {
    if (dueAt(q, attempts[q.kind], s) <= now) return q
  }
  return null
}

/** When the next question falls due, in ms; null when none will by time alone. */
export function nextDue(s: Situation, attempts: Attempts): number | null {
  let soonest = Infinity
  for (const q of questions(s)) soonest = Math.min(soonest, dueAt(q, attempts[q.kind], s))
  return Number.isFinite(soonest) ? soonest : null
}

/** A column the pointer reads has no values: the expiration's, and the date's between them. */
export function emptyColumns(below: BelowRecord, shown: number): boolean {
  const columns = below.columns
  if (columns.length === 0) return true
  const last = columns.length - 1
  if (columns[last].values === null) return true
  return shown > 0 && shown < last && columns[shown].values === null
}

/** The attempt after an answer or a refusal of a question. */
export function attempted(
  q: Question,
  now: number,
  dataTimeUs: number,
  outcome: { status: number | null; empty: boolean },
  before: Attempt | undefined,
): Attempt {
  const empty = outcome.empty ? (before?.key === q.key ? before.empty + 1 : 1) : 0
  return { key: q.key, at: now, dataTimeUs, status: outcome.status, empty }
}
