/** The store of the topic `chain` (UI-03; WB-01): the option chain of one underlying, for the
 * grid. It is on the base of the topic stores (`stores/topic.svelte.ts`: the state of the
 * subscription, the refusal, the live rule and its reason, one for every topic), but it does not
 * hold its value as the quote list does (the review of 2026-11-28):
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
 * - **Within the bounds that the head states** (`most_windows`, `most_strikes`,
 *   `most_listed`; WP-1.5R). The first subscription is the underlying alone, so the bounds are
 *   known before a view is stated.
 * - **Every statement has its number** (`lib/connection.ts`), and the book takes its windows
 *   when the backend names it (`lib/chain/book.ts`).
 * - **A view that is refused as `INVALID` mends itself, once** (WP-1.5R; before, the chain said
 *   "ended" for good). The bounds may be others than the page knows (the backend started again
 *   with other settings, and the subscription that carried the old view was refused), or a
 *   table may be older than the chain, so that a window of the page's strikes holds more at the
 *   backend. So: the underlying alone is subscribed, the open tables are read again, and when
 *   the snapshot has come the view is stated by its head. Nothing is stated in between: it
 *   would be the refused view again. A second refusal before a message names the new view is
 *   shown, as before.
 * - **A table that is read again** (it was older than the chain, or for the mend) stays ready
 *   meanwhile: the grid stays drawn, and the book carries the values over.
 * - A change of the underlying is another store: the screen builds one per symbol. */
import { create, equals } from '@bufbuild/protobuf'
import type { ChainExpiration, ChainHead } from '../gen/s3t/wire/v1/chain_pb'
import {
  type ChainTopic,
  ChainTopicSchema,
  type Note,
  RefusalKind,
  type Refused,
} from '../gen/s3t/wire/v1/channel_pb'
import { CallFailed, chainTable } from '../lib/api'
import { Book } from '../lib/chain/book'
import { DEFAULT_WIDTHS, type Widths, widthsOf } from '../lib/chain/cells'
import { marketDate, nearestTarget, strikeText } from '../lib/chain/figures'
import { boundsOf, Layout, topicOf, viewOf } from '../lib/chain/layout'
import { tableOf } from '../lib/chain/table'
import type { Reader } from '../lib/topic'
import { TopicStore } from './topic.svelte'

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

function reader(book: Book): Reader<Book> {
  return {
    empty: book,
    apply: (book, message) => {
      book.apply(message)
      return book
    },
  }
}

export class ChainStore extends TopicStore<Book> {
  readonly underlying: string
  readonly book: Book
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

  private readonly rowSignals = new Map<string, Signal>()
  private readonly wholeSignals = new Map<string, Signal>()
  private stated: ChainTopic
  private wanted: readonly string[]
  private frame: number | null = null
  private rest: ReturnType<typeof setTimeout> | undefined
  private view: { top: number; height: number; extras: boolean } | null = null
  private readonly readAt = new Map<string, number>()
  /** The tables that are being read. */
  private readonly reading = new Set<string>()
  /** The timer of the next look at the tables that are older than the chain. */
  private again: ReturnType<typeof setTimeout> | undefined
  /** The expiration that the chain opens at, until its table has come or failed. */
  private first: string | null = null
  private closed = false
  /** Aborted when the chain is left: nobody waits for its tables then. */
  private readonly leaving = new AbortController()
  /** The mend of a refused view: `snapshot` while the underlying alone is asked and its snapshot
   * has not come; then the number of the view that was stated anew, until a message names it. */
  private mending: 'snapshot' | number | null = null
  /** The refusal that was last looked at: each is answered once. */
  private handled: Refused | null = null

  /** `open`: the expirations to open, from the address; none opens the one nearest 45 days. */
  constructor(underlying: string, open: readonly string[] = []) {
    const book = new Book()
    const stated = create(ChainTopicSchema, { underlying })
    super({ case: 'chain', value: stated }, reader(book))
    this.book = book
    this.underlying = underlying
    this.wanted = open
    this.stated = stated
  }

  /** After every message, and when the subscription's state changed. */
  protected override told(): void {
    const refused = this.state === 'refused' ? this.refused : null
    if (refused !== null && refused !== this.handled) {
      this.handled = refused
      if (refused.kind === RefusalKind.INVALID) this.mend()
    }
    this.schedule()
  }

  /** The price of the underlying is live, by its own receipt (UI-05). */
  get spotLive(): boolean {
    return this.live(this.head?.spotReceivedUs)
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

  override close(): void {
    this.closed = true
    this.leaving.abort()
    clearTimeout(this.rest)
    clearTimeout(this.again)
    if (this.frame !== null) cancelAnimationFrame(this.frame)
    super.close()
  }

  /** The view was refused as one that cannot be served: ask the underlying alone, read the open
   * tables again, and state the view when the snapshot has come (`flush`). Once: a refusal
   * while that is under way stays, and the chain says "ended". */
  private mend(): void {
    if (this.closed) return
    if (this.mending !== null) {
      this.mending = null
      return
    }
    this.mending = 'snapshot'
    clearTimeout(this.rest)
    this.stated = create(ChainTopicSchema, { underlying: this.underlying })
    this.book.ask(this.change({ case: 'chain', value: this.stated }), new Map())
    for (const key of this.open) void this.read(key)
  }

  /** State what is in view, now or after the rest. */
  private state_(now: boolean): void {
    clearTimeout(this.rest)
    if (now) this.send()
    else this.rest = setTimeout(() => this.send(), REST_MS)
  }

  /** State the view, where it is another than the one stated. Returns the number of the
   * statement, or null when nothing was stated. */
  private send(): number | null {
    if (this.closed || this.view === null || !this.started) return null
    // A refused view is being mended: the next statement is made by the head of the snapshot.
    if (this.mending === 'snapshot') return null
    // The chain opens scrolled to the money of its first expiration (WB-01): what is in view
    // before that is the top of the list for a moment, and is not stated.
    if (this.first !== null && this.tables.get(this.first) === 'loading') return null
    this.first = null
    const { top, height, extras } = this.view
    const head = this.book.head
    const view = viewOf(this.layout, top, height, head?.marginViews ?? 0, boundsOf(head))
    const asked = topicOf(this.underlying, view, (key) => this.book.rows(key)?.strike, extras)
    if (equals(ChainTopicSchema, asked.topic, this.stated)) return null
    this.stated = asked.topic
    const statement = this.change({ case: 'chain', value: asked.topic })
    this.book.ask(statement, asked.windows)
    this.schedule()
    return statement
  }

  /** Read the table of an open expiration. One that is there stays ready while it is read
   * again, and stays when the reading fails: it is then older than the chain still. */
  private async read(key: string): Promise<void> {
    if (this.reading.has(key)) return
    const again = this.tables.get(key) === 'ready'
    if (!again) this.setTable(key, 'loading')
    this.reading.add(key)
    this.readAt.set(key, Date.now())
    try {
      const [{ readColumns }, bytes] = await Promise.all([
        import('../lib/arrow'),
        chainTable(this.underlying, key, this.leaving.signal),
      ])
      const table = tableOf(readColumns(bytes))
      this.reading.delete(key)
      if (this.closed || !this.open.includes(key)) return
      this.book.setTable(key, table.rows)
      this.setTable(key, 'ready')
      this.sync()
      this.flush()
      // After the rest: the grid scrolls an opened expiration to its money first.
      this.state_(false)
    } catch (e) {
      this.reading.delete(key)
      if (this.closed || !this.open.includes(key)) return
      if (again && this.tables.get(key) === 'ready') return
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
    // The mend of a refused view: its snapshot has come, so the view is stated by its head;
    // and it is over when a message names that view.
    if (this.mending === 'snapshot' && this.fresh) {
      this.mending = null
      clearTimeout(this.rest)
      this.mending = this.send()
    } else if (typeof this.mending === 'number' && this.book.named >= this.mending) {
      this.mending = null
    }
    for (const key of this.book.outdated) {
      if (!this.open.includes(key)) continue
      const wait = AGAIN_MS - (Date.now() - (this.readAt.get(key) ?? 0))
      if (wait <= 0) void this.read(key)
      // No message need come before then: a row is sent again only when its value moves.
      else if (this.again === undefined) {
        this.again = setTimeout(() => {
          this.again = undefined
          this.schedule()
        }, wait)
      }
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
