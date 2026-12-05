/** The store of the topic `chain` (UI-03; WB-01): the option chain of one underlying, for the
 * grid. It is on the base of the topic stores (`lib/topic.ts`: the state of the subscription,
 * the refusal, one rule for every topic), but it does not hold its value as the quote list
 * does (the review of 2026-11-28):
 *
 * - **The value is the book** (`lib/chain/book.ts`): columns that a message is written into, and
 *   the set of what changed. Nothing of it is deep state.
 * - **The grid is told once a frame.** What a screen reads as state here is small: the head, the
 *   list of expirations, the open ones, and one number per rendered row that rises when that
 *   row changed. A row that is not rendered has no such number and costs nothing.
 *
 * What the store asks of the backend:
 *
 * - First the underlying alone: the snapshot lists the expirations, and nothing but the price of
 *   the underlying is asked of the broker.
 * - The strikes of an open expiration come from the Arrow route, which asks the broker for
 *   nothing (`lib/api.ts`, `chainTable`).
 * - Then **what the page has in view** (`lib/chain/layout.ts`; WP-1.4D): the grid says where it
 *   is scrolled to, and the store states the rows and the list rows in view with a `change` of
 *   its topic. It does so 200 ms after the last scroll, and at once when an expiration closes
 *   (decided 2026-12-04, with the plan of WP-1.5 part 1). Only the newest change counts
 *   for the backend, and the feed lets a need rest for a second, so a faster pace would ask
 *   nothing sooner. The windows reach a margin beyond the view, which the backend sets with
 *   the chain's head (`margin_views`): the book keeps the values of every row it asks, so a
 *   row inside the margin comes back as it was.
 * - A change of the underlying is another store: the screen builds one per symbol. */
import { create, equals } from '@bufbuild/protobuf'
import type { ChainExpiration, ChainHead } from '../gen/s3t/wire/v1/chain_pb'
import {
  type ChainTopic,
  ChainTopicSchema,
  type Note,
  type Refused,
} from '../gen/s3t/wire/v1/channel_pb'
import { CallFailed, chainTable } from '../lib/api'
import { Book } from '../lib/chain/book'
import { DEFAULT_WIDTHS, type Widths, widthsOf } from '../lib/chain/cells'
import { marketDate, nearestTarget, strikeText } from '../lib/chain/figures'
import { Layout, topicOf, viewOf } from '../lib/chain/layout'
import { tableOf } from '../lib/chain/table'
import type { SubscriptionState } from '../lib/connection'
import { TopicFeed } from '../lib/topic'
import { subscribe } from './connection.svelte'

/** How long the view rests before it is stated. */
export const REST_MS = 200
/** A table that is older than the chain is read again, but not more often than this. */
const AGAIN_MS = 10_000

/** The table of an open expiration: on its way, there, or why it did not come. */
export type TableState = 'loading' | 'ready' | { failed: string }

class Signal {
  version = $state(0)
  /** How many rows of the page read it. */
  holders = 0
}

export class ChainStore {
  readonly underlying: string
  readonly book = new Book()
  /** The subscription's state; the values are those of the subscription only while `current`. */
  state = $state<SubscriptionState>('waiting')
  refused = $state.raw<Refused | null>(null)
  head = $state.raw<ChainHead | null>(null)
  /** The expirations in the backend's order. Replaced when a figure of one changed. */
  expirations = $state.raw<readonly ChainExpiration[]>([])
  notes = $state.raw<readonly Note[]>([])
  /** The keys of the open expirations. */
  open = $state.raw<readonly string[]>([])
  tables = $state.raw<ReadonlyMap<string, TableState>>(new Map())
  /** The first snapshot has come and the first expiration is chosen. */
  started = $state(false)
  /** The expiration to show at its money once its table is there; the grid takes it. */
  reveal = $state<string | null>(null)
  /** The keys and the number of strikes of each expiration: replaced only when one of them
   * changed, so the layout is not made anew with every figure. */
  private shape = $state.raw<readonly { key: string; rows: number }[]>([])

  private readonly feed: TopicFeed<Book>
  private readonly rowSignals = new Map<string, Signal>()
  private readonly wholeSignals = new Map<string, Signal>()
  private stated: ChainTopic
  private wanted: readonly string[]
  private frame: number | null = null
  private rest: ReturnType<typeof setTimeout> | undefined
  private view: { top: number; height: number; extras: boolean } | null = null
  private readonly readAt = new Map<string, number>()
  /** The expiration that the chain opens at, until its table has come or failed. */
  private first: string | null = null
  private closed = false

  /** `open`: the expirations to open, from the address; none opens the one nearest 45 days. */
  constructor(underlying: string, open: readonly string[] = []) {
    this.underlying = underlying
    this.wanted = open
    this.stated = create(ChainTopicSchema, { underlying })
    this.feed = new TopicFeed<Book>(
      subscribe,
      { case: 'chain', value: this.stated },
      {
        empty: this.book,
        apply: (book, message) => {
          book.apply(message)
          return book
        },
      },
      (view) => {
        if (this.state !== view.state) this.state = view.state
        this.refused = view.refused
        this.schedule()
      },
    )
  }

  /** The values are those of the subscription as it is now. */
  get fresh(): boolean {
    return this.state === 'current'
  }

  /** Where every item of the list lies. */
  layout = $derived(new Layout(this.shape, new Set(this.open)))

  /** The New York date of the data, for the days to an expiration; empty before the snapshot. */
  today = $derived(this.head === null ? '' : marketDate(this.head.dataTimeUs))

  /** The widths of the columns that hang on the chain: its longest price and strike. */
  widths: Widths = $derived.by(() => {
    let highest = 0
    let chars = 0
    for (const key of this.open) {
      if (this.tables.get(key) !== 'ready') continue
      const strike = this.book.rows(key)?.strike
      if (strike === undefined || strike.length === 0) continue
      highest = Math.max(highest, strike[strike.length - 1])
      for (const value of strike) chars = Math.max(chars, strikeText(value).length)
    }
    return highest === 0 ? DEFAULT_WIDTHS : widthsOf(highest, chars)
  })

  /** A number that rises when the row changed. The grid reads it where it draws the row, and
   * gives it back when the row leaves the page. */
  watch(key: string, row: number): { readonly version: number } {
    const id = `${key}\n${row}`
    let signal = this.rowSignals.get(id)
    if (signal === undefined) {
      signal = new Signal()
      this.rowSignals.set(id, signal)
    }
    signal.holders += 1
    return signal
  }

  release(key: string, row: number): void {
    const id = `${key}\n${row}`
    const signal = this.rowSignals.get(id)
    if (signal === undefined) return
    signal.holders -= 1
    if (signal.holders <= 0) this.rowSignals.delete(id)
  }

  /** A number that rises when the rows of an expiration changed as a whole: its table came, or
   * a snapshot replaced its values. */
  whole(key: string): { readonly version: number } {
    let signal = this.wholeSignals.get(key)
    if (signal === undefined) {
      signal = new Signal()
      this.wholeSignals.set(key, signal)
    }
    return signal
  }

  /** Open an expiration, or close it. */
  toggle(key: string): void {
    if (this.open.includes(key)) {
      this.open = this.open.filter((k) => k !== key)
      this.book.drop(key)
      this.wholeSignals.delete(key)
      const tables = new Map(this.tables)
      tables.delete(key)
      this.tables = tables
      if (this.reveal === key) this.reveal = null
      this.state_(true)
    } else if (this.book.expiration(key) !== undefined) {
      const order = new Map(this.expirations.map((e, i) => [e.key, i]))
      this.open = [...this.open, key].sort((a, b) => (order.get(a) ?? 0) - (order.get(b) ?? 0))
      this.reveal = key
      // Nothing of it can be stated before its strikes are known; the list rows that it moves
      // out of view are stated when the grid says where it is.
      void this.read(key)
    }
  }

  /** Read the table of an open expiration again: after it did not come. */
  retry(key: string): void {
    if (this.open.includes(key)) void this.read(key)
  }

  /** Where the list is scrolled to: `top` px of it are above the view, `height` px show.
   * `extras`: the columns of open interest and volume are shown. */
  look(top: number, height: number, extras: boolean): void {
    this.view = { top, height, extras }
    this.state_(false)
  }

  close(): void {
    this.closed = true
    clearTimeout(this.rest)
    if (this.frame !== null) cancelAnimationFrame(this.frame)
    this.feed.close()
  }

  /** State what is in view, now or after the rest. */
  private state_(now: boolean): void {
    clearTimeout(this.rest)
    if (now) this.send()
    else this.rest = setTimeout(() => this.send(), REST_MS)
  }

  private send(): void {
    if (this.closed || this.view === null || !this.started) return
    // The chain opens scrolled to the money of its first expiration (WB-01): what is in view
    // before that is the top of the list for a moment, and is not stated.
    if (this.first !== null && this.tables.get(this.first) === 'loading') return
    this.first = null
    const { top, height, extras } = this.view
    const view = viewOf(this.layout, top, height, this.book.head?.marginViews ?? 0)
    const asked = topicOf(this.underlying, view, (key) => this.book.rows(key)?.strike, extras)
    if (equals(ChainTopicSchema, asked.topic, this.stated)) return
    this.stated = asked.topic
    this.book.ask(asked.windows)
    this.feed.change({ case: 'chain', value: asked.topic })
    this.schedule()
  }

  private async read(key: string): Promise<void> {
    this.setTable(key, 'loading')
    this.readAt.set(key, Date.now())
    try {
      const [{ readColumns }, bytes] = await Promise.all([
        import('../lib/arrow'),
        chainTable(this.underlying, key),
      ])
      const table = tableOf(readColumns(bytes))
      if (this.closed || !this.open.includes(key)) return
      this.book.setTable(key, table.rows)
      this.setTable(key, 'ready')
      this.sync()
      this.flush()
      // After the rest: the grid scrolls an opened expiration to its money first.
      this.state_(false)
    } catch (e) {
      if (this.closed || !this.open.includes(key)) return
      const why = e instanceof CallFailed || e instanceof Error ? e.message : String(e)
      this.setTable(key, { failed: why })
      if (this.reveal === key) this.reveal = null
      this.state_(false)
    }
  }

  private setTable(key: string, state: TableState): void {
    const tables = new Map(this.tables)
    tables.set(key, state)
    this.tables = tables
  }

  /** The shape of the list, when it is another than before. */
  private sync(): void {
    const next = this.book.expirations.map((e) => ({
      key: e.key,
      rows: this.book.rows(e.key)?.strike.length ?? e.strikes,
    }))
    const now = this.shape
    const same =
      next.length === now.length &&
      next.every((one, i) => one.key === now[i].key && one.rows === now[i].rows)
    if (!same) this.shape = next
  }

  private schedule(): void {
    if (this.frame !== null || this.closed) return
    this.frame = requestAnimationFrame(() => {
      this.frame = null
      this.flush()
    })
  }

  /** Tell the screen what changed since the last frame. */
  private flush(): void {
    const changes = this.book.take()
    if (changes.head) this.head = this.book.head
    if (changes.notes) this.notes = this.book.notes
    if (changes.list) {
      this.expirations = this.book.expirations
      // An expiration that the chain no longer lists is closed.
      const gone = this.open.filter((key) => this.book.expiration(key) === undefined)
      for (const key of gone) this.toggle(key)
      this.sync()
      if (!this.started && this.head !== null && this.expirations.length > 0) this.start()
    }
    for (const key of changes.whole) {
      const whole = this.wholeSignals.get(key)
      if (whole !== undefined) whole.version += 1
      const prefix = `${key}\n`
      for (const [id, signal] of this.rowSignals) {
        if (id.startsWith(prefix)) signal.version += 1
      }
    }
    for (const [key, rows] of changes.rows) {
      for (const row of rows) {
        const signal = this.rowSignals.get(`${key}\n${row}`)
        if (signal !== undefined) signal.version += 1
      }
    }
    for (const key of this.book.outdated) {
      if (Date.now() - (this.readAt.get(key) ?? 0) >= AGAIN_MS) void this.read(key)
    }
  }

  /** The first snapshot: open what the address named, else the expiration nearest 45 days. */
  private start(): void {
    this.started = true
    const named = this.wanted.filter((key) => this.book.expiration(key) !== undefined)
    const first = nearestTarget(this.book.expirations, this.today)
    const open = named.length > 0 ? named : first === null ? [] : [first]
    const order = new Map(this.expirations.map((e, i) => [e.key, i]))
    this.open = [...open].sort((a, b) => (order.get(a) ?? 0) - (order.get(b) ?? 0))
    this.reveal = this.open.includes(first ?? '') ? first : (this.open[0] ?? null)
    this.first = this.reveal
    for (const key of this.open) void this.read(key)
    this.state_(false)
  }
}
