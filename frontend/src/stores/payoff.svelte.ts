/** The payoff panel's state (WP-1.7): its controls, the answers it holds, and the asking of the
 * grid and of the probability below a price, one question at a time through the working ticket's
 * one queue (`TicketStore.ask`, `Working.ask`). The rules of when to ask are in
 * `lib/payoff/asking.ts`; this store holds the attempts and the timer.
 *
 * - **The answers are kept by their question** (`figures`): the grid without a shift (`plain`), the
 *   grid with it (`shifted`) and `below`. An answer stays drawn until the next one of its kind
 *   comes: after a change of the range, the shift, the model or the legs the panel draws the last
 *   answer, muted (`gridState`, `oddsState`): the P/L by the grids alone, the probabilities by
 *   `below`.
 * - **An answer is given to the screen only while its question is wanted** (WP-1.7R, part 3a;
 *   `wanted` in `asking.ts`): after Clear, with no leg that counts, with no option leg that counts
 *   (`below`) or without a shift (`shifted`) there is none, from the moment the record says so. It
 *   is dropped then with its attempt, so that the same question is asked again when it is wanted
 *   again; an answer that comes later is not kept. So are the answers of another ticket.
 * - **Nothing is drawn from the prices of one answer and the values of another** (`lines`): two
 *   answers have different prices once the strikes are among them.
 * - **Nothing is asked while the panel is collapsed** (decided 2026-12-16), and every question at
 *   once when it is opened. Until then, and after a new snapshot of the ticket, the answers of
 *   before are drawn as ones under way, not as current (`epoch`).
 * - **A REST request of the panel is no topic's** (WP-1.5R): its answer is looked at when it comes
 *   (`Working.ask` drops it when the store was closed or the record's id or revision moved on).
 * - **The page that is hidden asks nothing** (`connection.hidden`); shown again, it asks when the
 *   ticket's topic is current again.
 * - **What is drawn of the legs is of the legs that count** (`counts`, `lib/ticket/step.ts`).
 * - **A shift per expiration counts while its expiration has an option leg that counts** (`ownShifts`;
 *   WP-1.8R, session 3). Until then one that outlived its expiration asked a second grid, equal to the
 *   plain one, at every refresh, and the legend said "per expiration too". The value is kept: it holds
 *   again when a leg of that expiration counts again. */
import { untrack } from 'svelte'
import { CallFailed, type BelowRecord, type GridFloor, type GridRecord } from '../lib/api'
import { micros } from '../lib/format'
import type { Line } from '../lib/payoff/draw'
import { rowIndex } from '../lib/payoff/interpolate'
import { bandOf, strikesOf } from '../lib/payoff/marks'
import {
  type Attempts,
  attempted,
  type Block,
  blocked,
  emptyColumns,
  type Kind,
  next,
  nextDue,
  type Question,
  questions,
  shifted as shiftAsked,
  type Situation,
  wanted,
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
import {
  BOUNDS,
  datesOf,
  type GridBounds,
  mostPrices,
  type Prices,
  pricesOf,
} from '../lib/payoff/sizes'
import { type Answered, missingOf, waitWords } from '../lib/payoff/words'
import type { Model } from '../lib/ticket/numbers'
import { counts } from '../lib/ticket/step'
import type { Asked } from '../lib/ticket/working'
import type { ChainStore } from './chain.svelte'
import { connection } from './connection.svelte'
import type { TicketStore } from './ticket.svelte'

/** An answer held, with what its figures hang on (`Question.figures`) and the revision it was
 * asked of. */
export interface Held<T> {
  figures: string
  revision: number
  /** The epoch it was asked in (`Situation.epoch`). */
  epoch: number
  answer: T
}

/** What a question gives: a grid, the probability below a price, or nothing (nothing was due at
 * its turn). */
type Answer = GridRecord | BelowRecord | null

/** What a question was asked under. */
type Under = Parameters<typeof attempted>[2]

/** A refusal of the last question of a kind. */
interface Refusal {
  key: string
  status: number
  message: string
}

const KINDS: readonly Kind[] = ['plain', 'shifted', 'below']

/** A record of the kinds without one of them. */
function without<T>(of: Partial<Record<Kind, T>>, kind: Kind): Partial<Record<Kind, T>> {
  const { [kind]: _, ...rest } = of
  return rest as Partial<Record<Kind, T>>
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
  /** As they were taken: read through `plain`, `shiftedGrid` and `below` alone. */
  private taken = $state.raw<{
    plain: Held<GridRecord> | null
    shifted: Held<GridRecord> | null
    below: Held<BelowRecord> | null
  }>({ plain: null, shifted: null, below: null })
  /** How many grids were taken: the table's `data-answered`, for its tests and PRF-02. */
  answered = $state(0)
  /** The last time each question was asked. */
  attempts = $state.raw<Attempts>({})
  /** A refusal of the last question of a kind, by its kind. */
  private refusals = $state.raw<Partial<Record<Kind, Refusal>>>({})
  /** The refusals that the person closed, by their kind: each has its own close. */
  private hushed = $state.raw<Partial<Record<Kind, string>>>({})

  /** The price the range is centred on (decision D3): moved only when the price leaves a
   * quarter of the half-width. */
  private centre = $state<number | null>(null)

  readonly ticket: TicketStore
  readonly chain: ChainStore
  private readonly model: () => Model
  private readonly collapsed: () => boolean
  private readonly dispose: () => void
  private running = false
  private closed = false
  private timer: ReturnType<typeof setTimeout> | null = null
  private timerAt = Infinity
  /** How often the panel was opened after it was collapsed: with the snapshots of the ticket, the
   * epoch of the questions. */
  private openings = $state(0)
  /** The ticket the answers are of. */
  private forId: string | null = null

  /** `collapsed`: the person has collapsed the panel and it is not maximised. */
  constructor(
    ticket: TicketStore,
    chain: ChainStore,
    model: () => Model,
    collapsed: () => boolean = () => false,
  ) {
    this.ticket = ticket
    this.chain = chain
    this.model = model
    this.collapsed = collapsed
    this.dispose = $effect.root(() => {
      // The centre follows the price by its rule.
      $effect(() => {
        const spot = this.spot
        if (spot === null) return
        const now = recentre(this.centre, spot, this.boundsAt(this.centre ?? spot))
        if (now !== this.centre) this.centre = now
      })
      let was = untrack(collapsed)
      $effect(() => {
        const now = collapsed()
        if (was && !now) untrack(() => (this.openings += 1))
        was = now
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

  /** The options among them. */
  private options = $derived(
    this.counted.filter((leg) => leg.expiration && leg.strike !== null && leg.strike !== undefined),
  )

  /** The evaluated ticket while a leg of the record counts: its strikes, its breakevens and its
   * first expiry are drawn from it. Null from the moment the record has none, before the topic
   * tells the new evaluation. */
  get figured() {
    return this.counted.length > 0 ? this.evaluated : null
  }

  /** The strikes of the option legs that count, from the evaluated ticket's legs. */
  strikes = $derived.by(() => strikesOf(this.figured?.leg ?? []))

  /** The band of the expected move of the first expiry that counts. */
  band = $derived.by(() => {
    const horizon = this.figured?.payoff?.horizon
    if (!horizon) return null
    return bandOf(
      this.chain.expirations.find((e) => e.key === horizon),
      this.chain.head,
    )
  })

  /** How far the range reaches on each side; null without a price to count from. */
  spread: Spread | null = $derived.by(() => {
    const centre = this.centre ?? this.spot
    return centre === null ? null : this.spreadAt(centre)
  })

  /** The prices the range reaches. */
  bounds: Bounds | null = $derived.by(() => {
    const centre = this.centre ?? this.spot
    return centre === null ? null : this.boundsAt(centre)
  })

  /** What a question may ask at the most, from the backend that answers it. */
  private get limits(): GridBounds {
    return this.evaluated?.gridBounds ?? BOUNDS
  }

  /** The dates of the questions (decision D4). */
  private get dates(): number {
    return datesOf(this.limits)
  }

  /** The evenly spaced prices of the questions (decision D6); a grid's answer has the strikes too. */
  prices: Prices | null = $derived.by(() => {
    const b = this.bounds
    if (b === null || !(b.low > 0) || !(b.high > b.low)) return null
    return pricesOf(b.low, b.high, mostPrices(this.counted.length, this.dates, this.limits))
  })

  /** The shifts per expiration that count: of the expirations with an option leg that counts. */
  ownShifts: Readonly<Record<string, number>> = $derived.by(() => {
    const keys = new Set(this.options.map((leg) => leg.expiration))
    const own = Object.entries(this.shifts).filter(([key]) => keys.has(key))
    return own.length === Object.keys(this.shifts).length ? this.shifts : Object.fromEntries(own)
  })

  /** The shift is asked: for every leg or for an expiration. */
  get isShifted(): boolean {
    return shiftAsked({ shift: this.shift, shifts: this.ownShifts })
  }

  /** Whether the question of a kind is wanted: the same rule as `asking.ts`, from what the record
   * and the controls say now. */
  private wants(kind: Kind): boolean {
    const record = this.ticket.record
    const t = this.ticket.ticket
    return wanted(
      {
        record:
          record === null
            ? null
            : {
                id: record.id,
                revision: record.revision,
                counted: this.counted.length,
                options: this.options.length,
              },
        evaluation:
          t === null
            ? null
            : {
                id: t.id,
                revision: t.revision,
                payoff: t.payoff !== undefined,
                horizon: t.payoff?.horizon ?? '',
              },
        shift: this.shift,
        shifts: this.ownShifts,
      },
      kind,
    )
  }

  /** The grid without the shift; null while there is none, or while nothing counts. */
  get plain(): Held<GridRecord> | null {
    return this.wants('plain') ? this.taken.plain : null
  }

  /** The grid with the shift; null without a shift. */
  get shiftedGrid(): Held<GridRecord> | null {
    return this.wants('shifted') ? this.taken.shifted : null
  }

  /** The probability below a price; null without an option leg that counts. */
  get below(): Held<BelowRecord> | null {
    return this.wants('below') ? this.taken.below : null
  }

  /** The grid the line of the date and the table are read from: the shifted one while a shift
   * is asked and its answer is there, else the plain one. */
  get dated(): GridRecord | null {
    return this.shiftedGrid?.answer ?? this.plain?.answer ?? null
  }

  /** The expirations with a leg whose shifted IV was held at the floor, of the drawn grid: the word
   * goes with the line. Empty without a shift. */
  get floored(): readonly GridFloor[] {
    return this.dated?.floored ?? []
  }

  /** The drawn grid holds an estimate: a leg has no usable mid, and is valued by the model. */
  get estimated(): boolean {
    return this.dated?.estimated ?? false
  }

  /** The option legs that count, for the words of the floor. */
  get optionLegs(): number {
    return this.options.length
  }

  /** The three lines of the graph, each over the prices of the answer it is read from. */
  lines: { expiry: Line | null; date: Line | null; now: Line | null } = $derived.by(() => {
    const plain = this.plain?.answer ?? null
    const dated = this.dated
    const line = (grid: GridRecord, row: number): Line => ({
      prices: grid.prices,
      values: grid.values[row],
    })
    return {
      expiry: plain === null ? null : line(plain, plain.values.length - 1),
      date: dated === null ? null : line(dated, rowIndex(dated, this.shown)),
      now: plain === null ? null : line(plain, 0),
    }
  })

  /** The instants of the dates, in µs: the drawn grid's. While the panel is collapsed, and before
   * the first answer, they are spaced evenly from the time of the ticket to its first expiry, as
   * the grid's are: nothing is asked then, and the date's row still says its date. */
  instants: readonly number[] = $derived.by(() => {
    const plain = this.plain?.answer ?? null
    const t = this.figured
    const last = t?.payoff?.horizonUs
    if (plain !== null && !this.collapsed()) return plain.instants.map((at) => micros(at) ?? NaN)
    if (t === null || last === undefined || !(last > t.dataTimeUs)) return []
    const steps = this.lastDate
    if (steps < 1) return [t.dataTimeUs]
    const step = (last - t.dataTimeUs) / steps
    return Array.from({ length: steps + 1 }, (_, i) => t.dataTimeUs + i * step)
  })

  /** The last index of the dates of the drawn grid. */
  get lastDate(): number {
    const rows = this.plain?.answer.values.length ?? this.dates
    return Math.max(0, rows - 1)
  }

  /** The index of the selected date within the drawn grid. */
  get shown(): number {
    return Math.max(0, Math.min(this.lastDate, this.date))
  }

  /** How the lines and the table stand to what is asked: by the grids alone, since the table and
   * the lines hold no probability. */
  gridState: Answered = $derived.by(() => this.stateOf(['plain', 'shifted']))

  /** How the probabilities stand to what is asked: by `below` alone. */
  oddsState: Answered = $derived.by(() => this.stateOf(['below']))

  private stateOf(kinds: readonly Kind[]): Answered {
    const mine = kinds.filter((kind) => this.wants(kind))
    if (mine.length === 0) return 'none'
    const s = this.situation()
    if (blocked(s) !== null) return 'blocked'
    let state: Answered = 'current'
    for (const q of questions(s)) {
      if (!mine.includes(q.kind)) continue
      if (this.refusals[q.kind]?.key === q.key) return 'refused'
      const held = this.taken[q.kind]
      if (held === null) state = 'asking'
      else if (state === 'current' && (held.figures !== q.figures || held.epoch !== s.epoch))
        state = 'updating'
    }
    return state
  }

  /** Why nothing is asked, where that can last; null for nothing to say. */
  waits: string | null = $derived.by(() => {
    const s = this.situation()
    const block: Block | null = blocked(s)
    return waitWords(block, s.evaluation?.missing ?? null)
  })

  /** The refusal that is shown: of the first question that is still wanted and was refused, and
   * that the person has not closed. */
  private shownRefusal = $derived.by(() => {
    for (const q of questions(this.situation())) {
      const r = this.refusals[q.kind]
      if (r !== undefined && r.key === q.key && this.hushed[q.kind] !== r.key)
        return { kind: q.kind, refusal: r }
    }
    return null
  })

  /** What it says; null for none. */
  get refused(): string | null {
    const shown = this.shownRefusal
    return shown === null ? null : refusalWords(shown.kind, shown.refusal)
  }

  /** Close the words of the refusal that is shown; another one behind it is shown then. */
  hush(): void {
    const shown = this.shownRefusal
    if (shown !== null) this.hushed = { ...this.hushed, [shown.kind]: shown.refusal.key }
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
    const payoff = this.figured?.payoff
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
    return {
      hidden: connection.hidden,
      collapsed: this.collapsed(),
      fresh: this.ticket.state === 'current',
      record:
        record === null
          ? null
          : {
              id: record.id,
              revision: record.revision,
              counted: this.counted.length,
              options: this.options.length,
            },
      evaluation:
        t === null
          ? null
          : {
              id: t.id,
              revision: t.revision,
              payoff: t.payoff !== undefined,
              missing: missingOf(t),
              horizon: t.payoff?.horizon ?? '',
              dataTimeUs: t.dataTimeUs,
              estimated: t.estimated,
            },
      epoch: this.ticket.snapshots + this.openings,
      prices: this.prices,
      dates: this.dates,
      shown: this.date,
      shift: this.shift,
      shifts: this.ownShifts,
      model: this.model(),
    }
  }

  /** Ask the question that is due, when none is under way; else set the timer for the next. */
  private pump(): void {
    if (this.closed) return
    const s = this.situation()
    // Also while a question is under way: what is dropped must not come back with the next leg.
    this.drop(s)
    if (this.running) return
    const q = next(s, this.attempts, Date.now())
    if (q === null) {
      this.wake(nextDue(s, this.attempts))
      return
    }
    this.running = true
    let asked: { q: Question; under: Under } | null = null
    void this.ticket
      .ask<Answer>(async (record, calls) => {
        // At its turn: what is wanted now, of the record as it is now.
        const now = this.situation()
        const due = next(now, this.attempts, Date.now())
        if (due === null || due.id !== record.id || due.revision !== record.revision) return null
        asked = { q: due, under: { dataTimeUs: now.evaluation!.dataTimeUs, epoch: now.epoch } }
        if (due.kind === 'below') return calls.below(record.id, due.query)
        return calls.grid(record.id, due.query)
      })
      .then((got) => {
        this.running = false
        if (this.closed) return
        if (got !== null && asked !== null) this.take(asked.q, asked.under, got)
        this.pump()
      })
  }

  /** The answers of another ticket are dropped, and those whose question is not wanted any more:
   * each with its attempt and its refusal, so that the same question is asked at once when it is
   * wanted again. */
  private drop(s: Situation): void {
    const id = s.record?.id ?? null
    const other = id !== this.forId
    this.forId = id
    for (const kind of KINDS) {
      if (!other && wanted(s, kind)) continue
      if (this.taken[kind] !== null) this.taken = { ...this.taken, [kind]: null }
      if (this.attempts[kind] !== undefined) this.attempts = without(this.attempts, kind)
      if (this.refusals[kind] !== undefined) this.refusals = without(this.refusals, kind)
      if (this.hushed[kind] !== undefined) this.hushed = without(this.hushed, kind)
    }
  }

  private take(q: Question, under: Under, got: NonNullable<Asked<Answer>>): void {
    // Its question is not wanted any more: the answer is nobody's.
    if (!this.wants(q.kind)) return
    const now = Date.now()
    const before = this.attempts[q.kind]
    if ('error' in got) {
      const e = got.error
      const status = e instanceof CallFailed ? e.status : -1
      const message = e instanceof Error ? e.message : String(e)
      this.attempts = {
        ...this.attempts,
        [q.kind]: attempted(q, now, under, { status, empty: false }, before),
      }
      this.refusals = { ...this.refusals, [q.kind]: { key: q.key, status, message } }
      return
    }
    const answer = got.answer
    if (answer === null) return
    this.refusals = without(this.refusals, q.kind)
    const held = { figures: q.figures, revision: got.revision, epoch: under.epoch }
    if (q.kind === 'below') {
      const below = answer as BelowRecord
      const empty = emptyColumns(below, q.query.shown ?? 0)
      this.attempts = {
        ...this.attempts,
        below: attempted(q, now, under, { status: null, empty }, before),
      }
      this.taken = {
        ...this.taken,
        below: { ...held, answer: below },
      }
      return
    }
    const grid = answer as GridRecord
    const { estimated } = grid
    this.attempts = {
      ...this.attempts,
      [q.kind]: attempted(q, now, under, { status: null, empty: false, estimated }, before),
    }
    this.taken = { ...this.taken, [q.kind]: { ...held, answer: grid } }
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
