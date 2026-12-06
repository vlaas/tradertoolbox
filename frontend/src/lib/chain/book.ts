/** The chain of one underlying, as the `chain` topic and the Arrow route build it (WB-01;
 * channel.proto, chain.proto).
 *
 * Not built as the quote list is (the review of 2026-11-28): a chain has hundreds of rows of
 * thirty figures, and nearly every row in view changes with every message. So:
 *
 * - **The rows are held in columns** (`table.ts`), one set per open expiration. A message is
 *   written into them in place. No object is made per row and nothing is copied per message.
 * - **What changed is kept as a set,** by expiration and row, until the grid takes it. The grid
 *   draws the rows of that set that it shows and no others.
 *
 * The rules of the topic:
 *
 * - The strikes and the symbols of an expiration come from its Arrow table. Its values come from
 *   the topic alone, and only for the rows that the subscription asks for: a row that is not
 *   asked gets no updates, so a value it held would grow old without a mark.
 * - A snapshot replaces everything said before: every value goes, the strikes stay.
 * - **The rule of a change** (channel.proto, `Change`; WP-1.5R, the review of 2026-12-05). What
 *   the page states has a number (`lib/connection.ts`), and every message names the statement
 *   it is made with. `ask` only records the windows of a number. **The book changes what it
 *   holds when a message names that number, not when the page states it:** the rows outside the
 *   windows of the named statement are emptied then. Before, they were emptied at the
 *   statement; a change that the backend never took up (the next one overtook it) had then
 *   emptied rows that the backend never sent again.
 * - A message that names a statement this book never recorded, or an older one than the last
 *   named, cannot be read.
 * - A row refers to its expiration by the index of the snapshot. A row of an expiration that is
 *   not open here, or outside the windows of the named statement, is left out.
 * - **An expiration that is closed on the page** is held on, out of sight, while the named
 *   statement still has a window of it: its rows are written as they come. It is forgotten when
 *   a statement without it is named. Opened again before that, it goes on with its values: for
 *   the backend the page never let its rows go, so it sends none of them anew.
 * - A row whose strike the table does not have says that the table is older than the chain: the
 *   expiration is marked `outdated`, to be read again, and the row is kept until then. **A table
 *   that is read again** takes over every value by its strike, and gives the rows that waited
 *   their place: the backend sends a row again only when its value moves.
 * - A message whose columns differ in length, or whose row names an expiration that the
 *   subscription never listed, cannot be read: `apply` throws, and the connection asks again. */
import type {
  ChainExpiration,
  ChainHead,
  ChainRows,
  ChainSide,
} from '../../gen/s3t/wire/v1/chain_pb'
import { GreeksSource } from '../../gen/s3t/wire/v1/chain_pb'
import type { Note, ServerMessage } from '../../gen/s3t/wire/v1/channel_pb'
import { rowCount } from '../columns'
import { blankRows, type Rows, rowOf, rowsWithin, type Side, SIDE_NUMBERS } from './table'

/** Strikes from `low` to `high`, both included. */
export interface Range {
  low: number
  high: number
}

/** What changed since the grid last took it. */
export interface Changes {
  head: boolean
  /** An expiration's figures, or the list itself. */
  list: boolean
  notes: boolean
  /** The expirations whose rows changed as a whole. */
  whole: Set<string>
  /** The rows that changed, by the key of their expiration. */
  rows: Map<string, Set<number>>
}

function noChanges(): Changes {
  return { head: false, list: false, notes: false, whole: new Set(), rows: new Map() }
}

function clearRow(rows: Rows, row: number): void {
  rows.iv[row] = Number.NaN
  rows.ivSource[row] = GreeksSource.NONE
  for (const side of [rows.call, rows.put]) {
    for (const name of SIDE_NUMBERS) side[name][row] = Number.NaN
    side.stale[row] = 0
    side.source[row] = GreeksSource.NONE
  }
}

function writeSide(side: Side, row: number, from: ChainSide, i: number): void {
  for (const name of SIDE_NUMBERS) side[name][row] = from[name][i]
  side.stale[row] = from.stale[i] ? 1 : 0
  side.source[row] = from.source[i]
}

function writeRow(rows: Rows, row: number, from: ChainRows, i: number): void {
  if (from.call === undefined || from.put === undefined) return
  rows.iv[row] = from.iv[i]
  rows.ivSource[row] = from.ivSource[i]
  writeSide(rows.call, row, from.call, i)
  writeSide(rows.put, row, from.put, i)
}

/** The values of a row, and not its strike or its symbols. */
function copyRow(from: Rows, i: number, to: Rows, row: number): void {
  to.iv[row] = from.iv[i]
  to.ivSource[row] = from.ivSource[i]
  for (const side of ['call', 'put'] as const) {
    for (const name of SIDE_NUMBERS) to[side][name][row] = from[side][name][i]
    to[side].stale[row] = from[side].stale[i]
    to[side].source[row] = from[side].source[i]
  }
}

/** One row by itself: what came for a strike that its table does not have. */
function oneRow(strike: number): Rows {
  return blankRows(Float64Array.of(strike), [''], [''])
}

export class Book {
  head: ChainHead | null = null
  /** The open expirations of the underlying, in the backend's order: by date, the AM-settled
   * before the PM-settled. */
  expirations: ChainExpiration[] = []
  notes: Note[] = []
  /** The expirations whose table is older than the chain. */
  readonly outdated = new Set<string>()
  /** The number of the statement that the last message named; 0 before the first. */
  named = 0
  private readonly held = new Map<string, Rows>()
  /** Held, and closed on the page: until a statement without it is named. */
  private readonly closing = new Set<string>()
  private keys = new Map<number, string>()
  /** The windows of the statements that may still be named, by their number. The subscription
   * is made for the underlying alone: its first statement has no window. */
  private readonly stated = new Map<number, ReadonlyMap<string, Range>>([[1, new Map()]])
  /** The windows of the named statement: what the book holds values for. */
  private asked: ReadonlyMap<string, Range> = new Map()
  /** The rows of an expiration that may hold values: from the first to before the last. */
  private readonly filled = new Map<string, [number, number]>()
  /** The rows that came for a strike that the table of their expiration does not have. */
  private readonly unplaced = new Map<string, Map<number, Rows>>()
  private changes = noChanges()

  /** The rows of an open expiration, or undefined before its table has come. */
  rows(key: string): Rows | undefined {
    return this.closing.has(key) ? undefined : this.held.get(key)
  }

  expiration(key: string): ChainExpiration | undefined {
    return this.expirations.find((e) => e.key === key)
  }

  /** The strikes of an expiration, from its table. Read for the first time, its rows have no
   * value yet. Read again, every row keeps the values of its strike, and the rows that came for
   * a strike without a place have theirs. */
  setTable(key: string, table: Rows): void {
    const before = this.held.get(key)
    const rows = blankRows(table.strike, table.call.symbol, table.put.symbol)
    if (before !== undefined) {
      let row = 0
      for (let i = 0; i < before.strike.length; i++) {
        while (row < rows.strike.length && rows.strike[row] < before.strike[i]) row++
        if (row < rows.strike.length && rows.strike[row] === before.strike[i]) {
          copyRow(before, i, rows, row)
        }
      }
    }
    this.held.set(key, rows)
    this.closing.delete(key)
    this.outdated.delete(key)
    const range = this.asked.get(key)
    this.filled.set(key, range ? rowsWithin(rows.strike, range.low, range.high) : [0, 0])
    const waiting = this.unplaced.get(key)
    if (waiting !== undefined) {
      for (const [strike, one] of waiting) {
        const row = rowOf(rows.strike, strike)
        if (row < 0) continue
        copyRow(one, 0, rows, row)
        waiting.delete(strike)
      }
      // A strike that this table does not have either: it is older than the chain still.
      if (waiting.size === 0) this.unplaced.delete(key)
      else this.outdated.add(key)
    }
    this.changes.whole.add(key)
  }

  /** The expiration is closed on the page. Its rows go at once where the named statement has
   * no window of it; else when a statement without it is named. */
  drop(key: string): void {
    if (!this.held.has(key)) return
    this.outdated.delete(key)
    this.changes.rows.delete(key)
    this.changes.whole.delete(key)
    if (this.asked.has(key)) this.closing.add(key)
    else this.forget(key)
  }

  /** What the statement of a number asks: a range of strikes per expiration. Nothing changes by
   * it: the book takes the windows when a message names the number. */
  ask(statement: number, windows: ReadonlyMap<string, Range>): void {
    this.stated.set(statement, new Map(windows))
  }

  /** One message of the topic. Throws when it cannot be read. */
  apply(message: ServerMessage): void {
    if (message.body.case !== 'chain') throw new Error('not a message of this topic')
    const chain = message.body.value
    const rows = chain.rows
    // Read the lengths before anything is written: a message that cannot be read changes nothing.
    let count = 0
    if (rows !== undefined) {
      count = rowCount(rows)
      const sides = [rows.call, rows.put]
      if (count > 0 && sides.some((side) => side === undefined || rowCount(side) !== count)) {
        throw new Error('columns of different lengths')
      }
    }
    const windows = this.stated.get(message.statement)
    if (windows === undefined) {
      throw new Error(`a message of statement ${message.statement}, which was not made`)
    }

    if (message.snapshot) {
      this.head = chain.head ?? null
      this.expirations = [...chain.expiration].sort((a, b) => a.index - b.index)
      this.keys = new Map(this.expirations.map((e) => [e.index, e.key]))
      this.notes = [...(chain.notes?.note ?? [])]
      this.changes.head = this.changes.list = this.changes.notes = true
      for (const [key, held] of this.held) {
        const [from, to] = this.filled.get(key) ?? [0, 0]
        for (let row = from; row < to; row++) clearRow(held, row)
        this.filled.set(key, [0, 0])
        if (!this.closing.has(key)) this.changes.whole.add(key)
      }
      this.unplaced.clear()
      // What a snapshot brings is what its statement asks.
      this.name(message.statement, windows)
    } else {
      if (message.statement !== this.named) this.name(message.statement, windows)
      if (chain.head !== undefined) {
        this.head = chain.head
        this.changes.head = true
      }
      if (chain.expiration.length > 0) {
        const byIndex = new Map(this.expirations.map((e) => [e.index, e]))
        for (const e of chain.expiration) byIndex.set(e.index, e)
        this.expirations = [...byIndex.values()].sort((a, b) => a.index - b.index)
        this.keys = new Map(this.expirations.map((e) => [e.index, e.key]))
        this.changes.list = true
      }
      if (chain.notes !== undefined) {
        this.notes = [...chain.notes.note]
        this.changes.notes = true
      }
    }

    if (rows === undefined || rows.call === undefined || rows.put === undefined) return
    for (let i = 0; i < count; i++) {
      const key = this.keys.get(rows.expiration[i])
      if (key === undefined) throw new Error('a row of an expiration that was not listed')
      const held = this.held.get(key)
      if (held === undefined) continue
      const strike = rows.strike[i]
      const range = this.asked.get(key)
      if (range === undefined || strike < range.low || strike > range.high) continue
      const row = rowOf(held.strike, strike)
      if (row < 0) {
        this.keep(key, strike, rows, i)
        continue
      }
      writeRow(held, row, rows, i)
      this.touch(key, row)
    }
  }

  /** What changed since the last call. */
  take(): Changes {
    const taken = this.changes
    this.changes = noChanges()
    return taken
  }

  /** A message names this statement: the book holds what its windows ask from now on. */
  private name(statement: number, windows: ReadonlyMap<string, Range>): void {
    for (const [key, rows] of this.held) {
      const range = windows.get(key)
      if (range === undefined && this.closing.has(key)) {
        this.forget(key)
        continue
      }
      const [from, to] = range ? rowsWithin(rows.strike, range.low, range.high) : [0, 0]
      const [wasFrom, wasTo] = this.filled.get(key) ?? [0, 0]
      for (let row = wasFrom; row < wasTo; row++) {
        if (row >= from && row < to) continue
        clearRow(rows, row)
        this.touch(key, row)
      }
      this.filled.set(key, [from, to])
      const waiting = this.unplaced.get(key)
      if (waiting === undefined) continue
      for (const strike of waiting.keys()) {
        if (range === undefined || strike < range.low || strike > range.high) waiting.delete(strike)
      }
      if (waiting.size === 0) {
        this.unplaced.delete(key)
        this.outdated.delete(key)
      }
    }
    for (const number of this.stated.keys()) if (number < statement) this.stated.delete(number)
    this.named = statement
    this.asked = windows
  }

  /** A row of a strike that the table does not have: kept until the table is read again. */
  private keep(key: string, strike: number, from: ChainRows, i: number): void {
    if (this.closing.has(key)) return
    this.outdated.add(key)
    let waiting = this.unplaced.get(key)
    if (waiting === undefined) {
      waiting = new Map()
      this.unplaced.set(key, waiting)
    }
    const one = oneRow(strike)
    writeRow(one, 0, from, i)
    waiting.set(strike, one)
  }

  private forget(key: string): void {
    this.held.delete(key)
    this.closing.delete(key)
    this.filled.delete(key)
    this.outdated.delete(key)
    this.unplaced.delete(key)
    this.changes.rows.delete(key)
    this.changes.whole.delete(key)
  }

  private touch(key: string, row: number): void {
    if (this.changes.whole.has(key) || this.closing.has(key)) return
    let rows = this.changes.rows.get(key)
    if (rows === undefined) {
      rows = new Set()
      this.changes.rows.set(key, rows)
    }
    rows.add(row)
  }
}
