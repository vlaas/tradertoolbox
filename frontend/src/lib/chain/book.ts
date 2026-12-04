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
 * - A change of what is asked brings no snapshot. The rows that came in are in the next message.
 *   **A row that went is not told: `ask` empties the rows outside what is asked now.**
 * - A row refers to its expiration by the index of the snapshot. A row of an expiration that is
 *   not open here, or outside what is asked, was on its way when the page moved on: it is left
 *   out. A row whose strike the table does not have says that the table is older than the
 *   chain: the expiration is marked `outdated`, to be read again.
 * - A message whose columns differ in length, or whose row names an expiration that the
 *   subscription never listed, cannot be read: `apply` throws, and the connection asks again. */
import type { ChainExpiration, ChainHead, ChainSide } from '../../gen/s3t/wire/v1/chain_pb'
import { GreeksSource } from '../../gen/s3t/wire/v1/chain_pb'
import type { Note, ServerMessage } from '../../gen/s3t/wire/v1/channel_pb'
import { rowCount } from '../columns'
import { blankSide, type Rows, rowOf, rowsWithin, type Side, SIDE_NUMBERS } from './table'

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

export class Book {
  head: ChainHead | null = null
  /** The open expirations of the underlying, in the backend's order: by date, the AM-settled
   * before the PM-settled. */
  expirations: ChainExpiration[] = []
  notes: Note[] = []
  /** The expirations whose table is older than the chain. */
  readonly outdated = new Set<string>()
  private readonly held = new Map<string, Rows>()
  private keys = new Map<number, string>()
  private asked = new Map<string, Range>()
  /** The rows of an expiration that may hold values: from the first to before the last. */
  private readonly filled = new Map<string, [number, number]>()
  private changes = noChanges()

  /** The rows of an open expiration, or undefined before its table has come. */
  rows(key: string): Rows | undefined {
    return this.held.get(key)
  }

  expiration(key: string): ChainExpiration | undefined {
    return this.expirations.find((e) => e.key === key)
  }

  /** The strikes of an expiration, from its table: the rows without a value yet. */
  setTable(key: string, table: Rows): void {
    this.held.set(key, {
      strike: table.strike,
      iv: new Float64Array(table.strike.length).fill(Number.NaN),
      call: blankSide(table.call.symbol),
      put: blankSide(table.put.symbol),
    })
    this.outdated.delete(key)
    this.filled.delete(key)
    this.changes.whole.add(key)
  }

  /** The expiration is closed: its rows go. */
  drop(key: string): void {
    this.held.delete(key)
    this.outdated.delete(key)
    this.filled.delete(key)
    this.asked.delete(key)
    this.changes.rows.delete(key)
    this.changes.whole.delete(key)
  }

  /** What the subscription asks from now on: a range of strikes per expiration. The rows outside
   * it are emptied, because the backend tells nothing of them any more. */
  ask(windows: ReadonlyMap<string, Range>): void {
    this.asked = new Map(windows)
    for (const [key, rows] of this.held) {
      const range = this.asked.get(key)
      const [from, to] = range ? rowsWithin(rows.strike, range.low, range.high) : [0, 0]
      const [wasFrom, wasTo] = this.filled.get(key) ?? [0, 0]
      for (let row = wasFrom; row < wasTo; row++) {
        if (row >= from && row < to) continue
        clearRow(rows, row)
        this.touch(key, row)
      }
      this.filled.set(key, [from, to])
    }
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

    if (message.snapshot) {
      this.head = chain.head ?? null
      this.expirations = [...chain.expiration].sort((a, b) => a.index - b.index)
      this.keys = new Map(this.expirations.map((e) => [e.index, e.key]))
      this.notes = [...(chain.notes?.note ?? [])]
      this.changes.head = this.changes.list = this.changes.notes = true
      for (const [key, held] of this.held) {
        const [from, to] = this.filled.get(key) ?? [0, 0]
        for (let row = from; row < to; row++) clearRow(held, row)
        this.changes.whole.add(key)
        // What a snapshot brings is what the subscription asks now.
        const range = this.asked.get(key)
        this.filled.set(key, range ? rowsWithin(held.strike, range.low, range.high) : [0, 0])
      }
    } else {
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
        this.outdated.add(key)
        continue
      }
      held.iv[row] = rows.iv[i]
      writeSide(held.call, row, rows.call, i)
      writeSide(held.put, row, rows.put, i)
      this.touch(key, row)
    }
  }

  /** What changed since the last call. */
  take(): Changes {
    const taken = this.changes
    this.changes = noChanges()
    return taken
  }

  private touch(key: string, row: number): void {
    if (this.changes.whole.has(key)) return
    let rows = this.changes.rows.get(key)
    if (rows === undefined) {
      rows = new Set()
      this.changes.rows.set(key, rows)
    }
    rows.add(row)
  }
}
