/** When the payoff panel asks the backend, and what (WB-10; decision D9). Pure: the store
 * (`stores/payoff.svelte.ts`) holds the attempts and the timer, and asks through the working
 * ticket's one queue (`Working.ask`), one question at a time.
 *
 * - **Three questions:** the grid without a shift (`plain`: the lines at expiry and now), the grid
 *   with the shift (`shifted`: the line of the date and the table; only while a shift is not 0),
 *   and the probability below a price (`below`; only with an option leg that counts). In that order.
 * - **Each has a key**: the ticket, its revision and the request. A question whose key is not the
 *   last one asked is asked at once.
 * - **A question is wanted** while the ticket has what it is about (`wanted`): a leg that counts,
 *   for the shift a shift, for `below` an option leg that counts. An answer whose question is not
 *   wanted is of a ticket that is gone: the store gives it to nobody and drops it (WP-1.7R, part
 *   3a; a leg that does not count is in no figure). **`below` needs a horizon too** (WP-1.8R,
 *   session 3): once the record's evaluation has a payoff and no first expiration that counts, as
 *   after the option legs of a ticket with stock have settled, there is nothing to ask about. Until
 *   then such an answer stayed on the screen as current, since no question said otherwise.
 * - **Nothing is asked** while the page is hidden, or the panel collapsed (decided 2026-12-16); after
 *   the page is shown, until the ticket's topic has sent its first fresh message; without a ticket
 *   or a leg that counts; before the evaluation of the record's revision has come with a payoff; and
 *   while an option leg that counts has no IV or the underlying no price (`missing`): the grid
 *   values every option by the model, and is refused with 503 then, where the payoff of one
 *   expiration needs the mids alone (seen in the browser suite, 2026-12-10: "no IV for the 5800 put
 *   of SPXW:2026-12-31" right after a click). What blocks is said (`blocked`, `waitWords`).
 * - **Asked again:** at once after a new snapshot of the ticket, whatever its time says, since a
 *   backend that was started again can be at an earlier time (the fake, a replay), and when the
 *   collapsed panel is opened (`epoch`); a grid when the evaluation moved on, at most every 5 s, and
 *   after a second where it holds an estimate that the ticket has no more (the first grid of a new
 *   ticket often comes before the quote of every leg: seen when the page began to say it);
 *   `below` every 10 s, which keeps the date's need
 *   (`[ticket] dated_s`, 15 s), and every second while a column that the pointer reads has no values
 *   (its quotes are asked first), up to 10 tries (decided 2026-12-16; the backend has them after
 *   about 2 s since WP-1.7R, part 1b); a refusal of 503 or no answer at the next evaluation, after a
 *   second at the least, and **on a market whose time stands after 5 s, six times at the most**
 *   (WP-1.8R, session 3: until then it was not asked again before a control was moved); a 422 or a
 *   404 not with the same key.
 * - **A grid is asked with its strikes among its prices** (`strikes`; WP-1.7R, part 3a), so that the
 *   line at expiry is exact between two of them. `below` is not: a probability has no kink at a
 *   strike, so its prices stay the evenly spaced ones of the same range and count, and the pointer
 *   reads it between the two of them around any price, a strike's too.
 * - **What is known to be refused is never asked:** a range from zero (the prices start above it,
 *   `sizes.ts`), a ticket without a payoff, `below` without an option leg that counts. `below` of
 *   the replica is asked at the expiration alone: it has no rule before it. */
import type { BelowQuery, BelowRecord, GridQuery } from '../api'
import { MARKET_IMPLIED, type Model } from '../ticket/numbers'
import type { Prices } from './sizes'

export type Kind = 'plain' | 'shifted' | 'below'

interface Asking {
  key: string
  /** What the figures of its answer hang on: the key without the column that is shown, since the
   * answer has every date's. Two questions that differ in it have different figures. */
  figures: string
  id: string
  revision: number
}

export type Question =
  | (Asking & { kind: 'plain' | 'shifted'; query: GridQuery })
  | (Asking & { kind: 'below'; query: BelowQuery })

/** What the questions are made from. */
export interface Situation {
  hidden: boolean
  /** The person has collapsed the panel, and it is not maximised. */
  collapsed: boolean
  /** The ticket's topic is current: it has sent a message since the page was last shown. */
  fresh: boolean
  /** The record: its id, its revision, how many legs count, and how many of them are options. */
  record: { id: string; revision: number; counted: number; options: number } | null
  /** The evaluation the topic told last. `horizon`: the key of the first expiration that counts. */
  evaluation: {
    id: string
    revision: number
    payoff: boolean
    /** What the grid would be refused for: an option leg that counts and has not settled has no IV,
     * or the underlying no price; null for nothing. */
    missing: string | null
    horizon: string
    dataTimeUs: number
    /** The ticket's figures hold an estimate. */
    estimated: boolean
  } | null
  /** Counts up with each snapshot of the ticket's topic and each opening of the panel: an answer
   * of an epoch before is of a market that the page has not followed since. */
  epoch: number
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
  /** The epoch it was asked in. */
  epoch: number
  /** The status of a refusal, 0 for no answer; null for an answer. */
  status: number | null
  /** The answer, of a grid, holds an estimate. */
  estimated: boolean
  /** How many times in a row it was answered with a column the pointer reads without values. */
  empty: number
  /** How many times in a row it was refused with 503 or got no answer; left out for none. */
  refused?: number
}

export type Attempts = Partial<Record<Kind, Attempt>>

export const GRID_REFRESH_MS = 5_000
export const BELOW_REFRESH_MS = 10_000
export const EMPTY_RETRY_MS = 1_000
export const EMPTY_TRIES = 10
export const REFUSED_RETRY_MS = 1_000
/** A refusal of 503, or no answer, while the evaluation's time stands: asked again after this long,
 * this many times at the most. */
export const STANDING_RETRY_MS = 5_000
export const STANDING_TRIES = 6
export const ESTIMATE_RETRY_MS = 1_000

/** Why nothing may be asked now. */
export type Block =
  | 'hidden'
  | 'collapsed'
  | 'no ticket'
  | 'nothing counts'
  | 'not fresh'
  | 'not evaluated'
  | 'not priced'
  | 'no payoff'
  | 'no range'

/** Whether the ticket has what a question is about. It does not say that the question may be asked
 * now (`blocked`): while it waits, the answer before it stays drawn. */
export function wanted(
  s: Pick<Situation, 'shift' | 'shifts'> & {
    record: { id?: string; revision?: number; counted: number; options: number } | null
    evaluation?: Pick<
      NonNullable<Situation['evaluation']>,
      'id' | 'revision' | 'payoff' | 'horizon'
    > | null
  },
  kind: Kind,
): boolean {
  if (s.record === null || s.record.counted === 0) return false
  if (kind === 'shifted') return shifted(s)
  if (kind === 'below') return s.record.options > 0 && !settled(s)
  return true
}

/** The evaluation of the record has a payoff and no first expiration that counts: every option leg
 * that counts has settled. Not known, and so not said, while the evaluation is missing or of another
 * revision. */
function settled(s: Parameters<typeof wanted>[0]): boolean {
  const e = s.evaluation
  if (e === null || e === undefined || s.record === null) return false
  if (e.id !== s.record.id || e.revision !== s.record.revision) return false
  return e.payoff && e.horizon === ''
}

/** Whether anything may be asked now, and why not. */
export function blocked(s: Situation): Block | null {
  if (s.hidden) return 'hidden'
  if (s.collapsed) return 'collapsed'
  if (s.record === null) return 'no ticket'
  if (s.record.counted === 0) return 'nothing counts'
  if (!s.fresh) return 'not fresh'
  const e = s.evaluation
  if (e === null || e.id !== s.record.id || e.revision !== s.record.revision) return 'not evaluated'
  if (e.missing !== null) return 'not priced'
  if (!e.payoff) return 'no payoff'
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
  const { id, revision } = s.record!
  const horizon = s.evaluation!.horizon
  const { low, high, count } = s.prices!
  const found: Question[] = []
  const plain: GridQuery = {
    low,
    high,
    prices: count,
    dates: s.dates,
    shift: 0,
    shifts: {},
    strikes: true,
  }
  found.push({
    kind: 'plain',
    id,
    revision,
    query: plain,
    key: keyOf('plain', id, revision, plain),
    figures: keyOf('plain', id, revision, plain),
  })
  if (shifted(s)) {
    const shifts: Record<string, number> = {}
    for (const [key, value] of Object.entries(s.shifts)) shifts[key] = value
    const query: GridQuery = { ...plain, shift: s.shift, shifts }
    const key = keyOf('shifted', id, revision, query)
    found.push({ kind: 'shifted', id, revision, query, key, figures: key })
  }
  if (wanted(s, 'below') && horizon !== '') {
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
    found.push({
      kind: 'below',
      id,
      revision,
      query,
      key: keyOf('below', id, revision, query),
      figures: keyOf('below', id, revision, { ...query, shown: null }),
    })
  }
  return found
}

/** When a question is due, in ms: at once (0) when its key was not the last asked in this
 * epoch, never
 * (Infinity) when nothing makes it due. */
export function dueAt(q: Question, attempt: Attempt | undefined, s: Situation): number {
  if (attempt === undefined || attempt.key !== q.key || attempt.epoch !== s.epoch) return 0
  const moved = (s.evaluation?.dataTimeUs ?? 0) > attempt.dataTimeUs
  if (attempt.status !== null) {
    if (attempt.status === 422 || attempt.status === 404) return Infinity
    if (moved) return attempt.at + REFUSED_RETRY_MS
    // The market stands: what refused may mend all the same (the broker is back, a quote has come).
    return (attempt.refused ?? 1) <= STANDING_TRIES ? attempt.at + STANDING_RETRY_MS : Infinity
  }
  if (q.kind === 'below') {
    if (attempt.empty > 0) {
      return attempt.at + (attempt.empty < EMPTY_TRIES ? EMPTY_RETRY_MS : BELOW_REFRESH_MS)
    }
    return attempt.at + BELOW_REFRESH_MS
  }
  if (attempt.estimated && s.evaluation?.estimated === false) return attempt.at + ESTIMATE_RETRY_MS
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
  under: { dataTimeUs: number; epoch: number },
  outcome: { status: number | null; empty: boolean; estimated?: boolean },
  before: Attempt | undefined,
): Attempt {
  const empty = outcome.empty ? (before?.key === q.key ? before.empty + 1 : 1) : 0
  const { dataTimeUs, epoch } = under
  const { status, estimated = false } = outcome
  const attempt: Attempt = { key: q.key, at: now, dataTimeUs, epoch, status, estimated, empty }
  if (status !== null && status !== 422 && status !== 404) {
    attempt.refused = before?.key === q.key ? (before.refused ?? 0) + 1 : 1
  }
  return attempt
}
