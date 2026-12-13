/** The payoff panel's state (WP-1.7): its controls, the answers it holds, and the asking of the
 * grid and of the probability below a price, one question at a time through the working ticket's
 * one queue (`TicketStore.ask`, `Working.ask`). The rules of when to ask are in
 * `lib/payoff/asking.ts`; this store holds the attempts and the timer.
 *
 * - **The answers are kept by their question** (`key`): the grid without a shift (`plain`), the
 *   grid with it (`shifted`) and `below`. An answer stays drawn until the next one of its kind
 *   comes: after a change of the range, the shift, the model or the legs the panel draws the last
 *   answer, and says "updating". The answers of another ticket are dropped.
 * - **A REST request of the panel is no topic's** (WP-1.5R): its answer is looked at when it comes
 *   (`Working.ask` drops it when the store was closed or the record's id or revision moved on).
 * - **The page that is hidden asks nothing** (`connection.hidden`); shown again, it asks when the
 *   ticket's topic is current again.
 * - **What is drawn of the legs is of the legs that count** (`counts`, `lib/ticket/step.ts`). */
import type { Ticket } from '../gen/s3t/wire/v1/ticket_pb'
import { CallFailed, type BelowRecord, type GridRecord } from '../lib/api'
import { bandOf, strikesOf } from '../lib/payoff/marks'
import {
  type Attempts,
  attempted,
  emptyColumns,
  type Kind,
  next,
  nextDue,
  type Question,
  questions,
  shifted as shiftAsked,
  type Situation,
} from '../lib/payoff/asking'
import {
  AUTO,
  type Bounds,
  boundsOf,
  type Choice,
  recentre,
  type Spread,
  spreadOf,
} from '../lib/payoff/range'
import { DATES, mostPrices, type Prices, pricesOf } from '../lib/payoff/sizes'
import type { Model } from '../lib/ticket/numbers'
import { counts } from '../lib/ticket/step'
import type { Asked } from '../lib/ticket/working'
import type { ChainStore } from './chain.svelte'
import { connection } from './connection.svelte'
import type { TicketStore } from './ticket.svelte'

/** An answer held, with the question it answers and the revision it was asked of. */
export interface Held<T> {
  key: string
  revision: number
  answer: T
}

/** What a question gives: a grid, the probability below a price, or nothing (nothing was due at
 * its turn). */
type Answer = GridRecord | BelowRecord | null

/** A refusal of the last question of a kind. */
interface Refusal {
  key: string
  status: number
  message: string
}

const WORDS: Record<Kind, string> = {
  plain: 'The payoff',
  shifted: 'The payoff with the IV shift',
  below: 'The probability below a price',
}

/** What a refusal says to the user. */
function refusalWords(kind: Kind, refusal: Refusal): string {
  const what = WORDS[kind]
  if (refusal.status === 503) return `${what} cannot be valued now: ${refusal.message}`
  if (refusal.status === 0) return `${what} was not answered: ${refusal.message}`
  return `${what} was refused: ${refusal.message}`
}

/** What the grid values with is there: the price of the underlying, and the IV of every option
 * leg that counts and has not settled (`s3t.analysis.ticket._arrays` with `model`). */
function pricedOf(t: Ticket): boolean {
  if (!(t.spot !== undefined && Number.isFinite(t.spot) && t.spot > 0)) return false
  return t.leg.every(
    (leg) =>
      leg.stock ||
      !counts(leg) ||
      (leg.settlesAtUs !== undefined && leg.settlesAtUs <= t.dataTimeUs) ||
      (leg.iv !== undefined && Number.isFinite(leg.iv)),
  )
}

export class PayoffStore {
  // ------------------------------------------------------------------ the controls
  /** The index of the selected date among the grid's dates: 0 is now (decision D4). */
  date = $state(0)
  /** Volatility points for every leg (decision D5). */
  shift = $state(0)
  /** Volatility points by the key of an expiration, in place of `shift`: those set only. */
  shifts = $state.raw<Readonly<Record<string, number>>>({})
  /** The range as the person left it (decision D3). */
  choice = $state.raw<Choice>(AUTO)

  // ------------------------------------------------------------------ the answers
  plain = $state.raw<Held<GridRecord> | null>(null)
  shiftedGrid = $state.raw<Held<GridRecord> | null>(null)
  below = $state.raw<Held<BelowRecord> | null>(null)
  /** How many grids were taken: the table's `data-answered`, for its tests and PRF-02. */
  answered = $state(0)
  /** The last time each question was asked. */
  attempts = $state.raw<Attempts>({})
  /** A refusal of the last question of a kind, by its kind. */
  private refusals = $state.raw<Partial<Record<Kind, Refusal>>>({})
  /** The refusal that the person closed. */
  private hushed = $state<string | null>(null)

  /** The price the range is centred on (decision D3): moved only when the price leaves a
   * quarter of the half-width. */
  private centre = $state<number | null>(null)

  readonly ticket: TicketStore
  readonly chain: ChainStore
  private readonly model: () => Model
  private readonly dispose: () => void
  private running = false
  private closed = false
  private timer: ReturnType<typeof setTimeout> | null = null
  private timerAt = Infinity
  /** The ticket the answers are of. */
  private forId: string | null = null

  constructor(ticket: TicketStore, chain: ChainStore, model: () => Model) {
    this.ticket = ticket
    this.chain = chain
    this.model = model
    this.dispose = $effect.root(() => {
      // The centre follows the price by its rule.
      $effect(() => {
        const spot = this.spot
        if (spot === null) return
        const now = recentre(this.centre, spot, this.boundsAt(this.centre ?? spot))
        if (now !== this.centre) this.centre = now
      })
      // Whatever the questions are made from changed: ask what is due.
      $effect(() => {
        this.situation()
        queueMicrotask(() => this.pump())
      })
    })
  }

  // ------------------------------------------------------------------ what is drawn

  /** The evaluated ticket when it is of the record's ticket. */
  get evaluated() {
    const t = this.ticket.ticket
    const r = this.ticket.record
    return t !== null && r !== null && t.id === r.id ? t : null
  }

  /** The price of the underlying, from the evaluated ticket. */
  get spot(): number | null {
    const s = this.evaluated?.spot
    return s !== undefined && Number.isFinite(s) && s > 0 ? s : null
  }

  /** The legs of the record that count (WP-1.6Z). */
  counted = $derived.by(() => (this.ticket.record?.body.legs ?? []).filter((leg) => counts(leg)))

  /** The strikes of the option legs that count, from the evaluated ticket's legs. */
  strikes = $derived.by(() => strikesOf(this.evaluated?.leg ?? []))

  /** The band of the expected move of the first expiry that counts. */
  band = $derived.by(() => {
    const horizon = this.evaluated?.payoff?.horizon
    if (!horizon) return null
    return bandOf(
      this.chain.expirations.find((e) => e.key === horizon),
      this.chain.head,
    )
  })

  /** How far the range reaches on each side. */
  spread: Spread = $derived.by(() => this.spreadAt(this.centre ?? this.spot ?? 0))

  /** The prices the range reaches. */
  bounds: Bounds | null = $derived.by(() => {
    const centre = this.centre ?? this.spot
    return centre === null ? null : this.boundsAt(centre)
  })

  /** The prices of the questions (decision D6). */
  prices: Prices | null = $derived.by(() => {
    const b = this.bounds
    if (b === null || !(b.low > 0) || !(b.high > b.low)) return null
    return pricesOf(b.low, b.high, this.strikes, mostPrices(this.counted.length))
  })

  /** The shift is asked: for every leg or for an expiration. */
  get isShifted(): boolean {
    return shiftAsked(this)
  }

  /** The grid the line of the date and the table are read from: the shifted one while a shift
   * is asked and its answer is there, else the plain one. */
  get dated(): GridRecord | null {
    if (this.isShifted && this.shiftedGrid !== null) return this.shiftedGrid.answer
    return this.plain?.answer ?? null
  }

  /** The last index of the dates of the drawn grid. */
  get lastDate(): number {
    const rows = this.plain?.answer.values.length ?? DATES
    return Math.max(0, rows - 1)
  }

  /** The index of the selected date within the drawn grid. */
  get shown(): number {
    return Math.max(0, Math.min(this.lastDate, this.date))
  }

  /** An answer under way: a question whose answer is not the one drawn, or a grid of an older
   * revision than the record. */
  updating = $derived.by(() => {
    const record = this.ticket.record
    if (record !== null && this.plain !== null && this.plain.revision !== record.revision)
      return true
    if (this.isShifted && this.shiftedGrid === null && this.plain !== null) return true
    const held: Partial<Record<Kind, { key: string } | null>> = {
      plain: this.plain,
      shifted: this.shiftedGrid,
      below: this.below,
    }
    return questions(this.situation()).some((q) => held[q.kind]?.key !== q.key)
  })

  /** What a refusal of a question that is still wanted says; null for none. */
  refused = $derived.by(() => {
    for (const q of questions(this.situation())) {
      const r = this.refusals[q.kind]
      if (r !== undefined && r.key === q.key && r.key !== this.hushed)
        return refusalWords(q.kind, r)
    }
    return null
  })

  /** Close the words of a refusal. */
  hush(): void {
    for (const r of Object.values(this.refusals)) if (r !== undefined) this.hushed = r.key
  }

  // ------------------------------------------------------------------ the controls

  setDate(index: number): void {
    this.date = Math.max(0, Math.min(this.lastDate, Math.round(index)))
  }

  setShift(points: number): void {
    this.shift = Math.round(points)
  }

  /** The shift of one expiration; null takes it back to the shift for all. */
  setShiftOf(key: string, points: number | null): void {
    const next: Record<string, number> = { ...this.shifts }
    if (points === null) delete next[key]
    else next[key] = Math.round(points)
    this.shifts = next
  }

  /** The range; the centre is the price when it was set. */
  setRange(choice: Choice): void {
    this.choice = choice
    if (this.spot !== null) this.centre = this.spot
  }

  /** The date at now, no shift, the range auto. */
  reset(): void {
    this.date = 0
    this.shift = 0
    this.shifts = {}
    this.setRange(AUTO)
  }

  close(): void {
    this.closed = true
    this.dispose()
    if (this.timer !== null) clearTimeout(this.timer)
  }

  // ------------------------------------------------------------------ the asking

  private spreadAt(centre: number): Spread {
    const payoff = this.evaluated?.payoff
    return spreadOf(this.choice, {
      centre,
      strikes: this.strikes,
      breakevens: payoff?.breakeven ?? [],
      band:
        this.band === null
          ? null
          : { low: this.band.low - this.band.move, high: this.band.high + this.band.move },
    })
  }

  private boundsAt(centre: number): Bounds {
    return boundsOf(centre, this.spreadAt(centre))
  }

  /** What the questions are made from, now. */
  situation(): Situation {
    const record = this.ticket.record
    const t = this.ticket.ticket
    const counted = this.counted
    return {
      hidden: connection.hidden,
      fresh: this.ticket.state === 'current',
      record:
        record === null
          ? null
          : {
              id: record.id,
              revision: record.revision,
              counted: counted.length,
              options: counted.filter(
                (leg) => leg.expiration && leg.strike !== null && leg.strike !== undefined,
              ).length,
            },
      evaluation:
        t === null
          ? null
          : {
              id: t.id,
              revision: t.revision,
              payoff: t.payoff !== undefined,
              priced: pricedOf(t),
              horizon: t.payoff?.horizon ?? '',
              dataTimeUs: t.dataTimeUs,
            },
      prices: this.prices,
      dates: DATES,
      shown: this.date,
      shift: this.shift,
      shifts: this.shifts,
      model: this.model(),
    }
  }

  /** Ask the question that is due, when none is under way; else set the timer for the next. */
  private pump(): void {
    if (this.closed || this.running) return
    const s = this.situation()
    this.drop(s.record?.id ?? null)
    const q = next(s, this.attempts, Date.now())
    if (q === null) {
      this.wake(nextDue(s, this.attempts))
      return
    }
    this.running = true
    let asked: { q: Question; dataTimeUs: number } | null = null
    void this.ticket
      .ask<Answer>(async (record, calls) => {
        // At its turn: what is wanted now, of the record as it is now.
        const now = this.situation()
        const due = next(now, this.attempts, Date.now())
        if (due === null || due.id !== record.id || due.revision !== record.revision) return null
        asked = { q: due, dataTimeUs: now.evaluation?.dataTimeUs ?? 0 }
        if (due.kind === 'below') return calls.below(record.id, due.query)
        return calls.grid(record.id, due.query)
      })
      .then((got) => {
        this.running = false
        if (this.closed) return
        if (got !== null && asked !== null) this.take(asked.q, asked.dataTimeUs, got)
        this.pump()
      })
  }

  /** The answers of another ticket are dropped. */
  private drop(id: string | null): void {
    if (id === this.forId) return
    this.forId = id
    this.plain = null
    this.shiftedGrid = null
    this.below = null
    this.attempts = {}
    this.refusals = {}
  }

  private take(q: Question, dataTimeUs: number, got: NonNullable<Asked<Answer>>): void {
    const now = Date.now()
    const before = this.attempts[q.kind]
    if ('error' in got) {
      const e = got.error
      const status = e instanceof CallFailed ? e.status : -1
      const message = e instanceof Error ? e.message : String(e)
      this.attempts = {
        ...this.attempts,
        [q.kind]: attempted(q, now, dataTimeUs, { status, empty: false }, before),
      }
      this.refusals = { ...this.refusals, [q.kind]: { key: q.key, status, message } }
      return
    }
    const answer = got.answer
    if (answer === null) return
    const { [q.kind]: _, ...rest } = this.refusals
    this.refusals = rest
    if (q.kind === 'below') {
      const below = answer as BelowRecord
      const empty = emptyColumns(below, q.query.shown ?? 0)
      this.attempts = {
        ...this.attempts,
        below: attempted(q, now, dataTimeUs, { status: null, empty }, before),
      }
      this.below = { key: q.key, revision: got.revision, answer: below }
      return
    }
    this.attempts = {
      ...this.attempts,
      [q.kind]: attempted(q, now, dataTimeUs, { status: null, empty: false }, before),
    }
    const held = { key: q.key, revision: got.revision, answer: answer as GridRecord }
    if (q.kind === 'plain') this.plain = held
    else this.shiftedGrid = held
    this.answered += 1
  }

  /** Set the timer for the next question that falls due by time. */
  private wake(at: number | null): void {
    if (at === null) return
    if (this.timer !== null && this.timerAt <= at) return
    if (this.timer !== null) clearTimeout(this.timer)
    this.timerAt = at
    this.timer = setTimeout(
      () => {
        this.timer = null
        this.timerAt = Infinity
        this.pump()
      },
      Math.max(0, at - Date.now()),
    )
  }
}
