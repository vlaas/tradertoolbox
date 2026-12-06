// The chain's book: the topic's messages written into columns, and the set of what changed.
import { create, type MessageInitShape } from '@bufbuild/protobuf'
import { describe, expect, it } from 'vitest'
import { ChainSideSchema, GreeksSource } from '../../gen/s3t/wire/v1/chain_pb'
import {
  type ChainSchema,
  NoteKind,
  type ServerMessage,
  ServerMessageSchema,
} from '../../gen/s3t/wire/v1/channel_pb'
import { Book } from './book'
import { blankRows, type Rows, SIDE_NUMBERS } from './table'

const nan = Number.NaN
const A = 'SPXW:2026-12-18'
const B = 'SPX:2026-12-18'

function table(strikes: number[]): Rows {
  return blankRows(
    Float64Array.from(strikes),
    strikes.map((k) => `C${k}`),
    strikes.map((k) => `P${k}`),
  )
}

/** A side whose every figure of row `i` is `base + i`, so a row can be told from another. */
function side(count: number, base: number): MessageInitShape<typeof ChainSideSchema> {
  const column = () => Array.from({ length: count }, (_, i) => base + i)
  return {
    symbol: Array.from({ length: count }, () => 'x'),
    ...Object.fromEntries(SIDE_NUMBERS.map((name) => [name, column()])),
    stale: Array.from({ length: count }, () => true),
    source: Array.from({ length: count }, () => GreeksSource.OWN),
  }
}

function rows(index: number[], strikes: number[], base = 1) {
  return {
    expiration: index,
    strike: strikes,
    iv: strikes.map((_, i) => base / 100 + i),
    ivSource: strikes.map(() => GreeksSource.OWN),
    call: side(strikes.length, base),
    put: side(strikes.length, base + 0.5),
  }
}

/** A message of the chain. `statement`: the number it names; 1 is the subscription's own. */
function message(
  chain: MessageInitShape<typeof ChainSchema>,
  snapshot = false,
  statement = 1,
): ServerMessage {
  return create(ServerMessageSchema, {
    id: 1,
    snapshot,
    statement,
    body: { case: 'chain', value: chain },
  })
}

/** The rows of `strikes` of the expiration `A`, as a message that names `statement`. */
function told(statement: number, strikes: number[], base = 1): ServerMessage {
  return message(
    {
      rows: rows(
        strikes.map(() => 3),
        strikes,
        base,
      ),
    },
    false,
    statement,
  )
}

/** The bids of the calls of an expiration, by its rows. */
function bids(book: Book, key: string): number[] {
  return [...(book.rows(key)?.call.bid ?? [])]
}

const EXPIRATIONS = [
  { index: 3, key: A, root: 'SPXW', date: '2026-12-18', settlement: 'pm', strikes: 5 },
  { index: 2, key: B, root: 'SPX', date: '2026-12-18', settlement: 'am', strikes: 3 },
]

function opened(): Book {
  const book = new Book()
  book.apply(
    message({ head: { underlying: 'SPX', spot: 6000 }, expiration: EXPIRATIONS, notes: {} }, true),
  )
  book.setTable(A, table([5990, 5995, 6000, 6005, 6010]))
  book.setTable(B, table([5900, 6000, 6100]))
  book.take()
  return book
}

/** State windows under a number, and have the backend name it with no row: the book then holds
 * what the statement asks. */
function stated(book: Book, statement: number, windows: [string, number, number][]): void {
  book.ask(statement, new Map(windows.map(([key, low, high]) => [key, { low, high }])))
  book.apply(message({}, false, statement))
}

describe('the book of a chain', () => {
  it('takes the head and the expirations of a snapshot, in the order of their indexes', () => {
    const book = new Book()
    book.apply(
      message(
        {
          head: { underlying: 'SPX', spot: 6000 },
          expiration: EXPIRATIONS,
          notes: { note: [{ symbol: 'X:2026-12-18', kind: NoteKind.LEFT_OUT, text: 'left out' }] },
        },
        true,
      ),
    )
    expect(book.head?.spot).toBe(6000)
    expect(book.expirations.map((e) => e.key)).toEqual([B, A])
    expect(book.expiration(A)?.root).toBe('SPXW')
    expect(book.notes.map((n) => n.text)).toEqual(['left out'])
    expect(book.take()).toMatchObject({ head: true, list: true, notes: true })
    expect(book.take()).toMatchObject({ head: false, list: false, notes: false })
  })

  it('gives rows without a value for the strikes of a table', () => {
    const book = opened()
    const held = book.rows(A)
    expect([...(held?.strike ?? [])]).toEqual([5990, 5995, 6000, 6005, 6010])
    expect(held?.call.symbol[2]).toBe('C6000')
    expect(held?.call.bid[2]).toBeNaN()
    expect(held?.call.source[2]).toBe(GreeksSource.NONE)
    expect(book.rows('none')).toBeUndefined()
  })

  it('writes the rows of a message into the columns and names them as changed', () => {
    const book = opened()
    stated(book, 2, [[A, 5995, 6005]])
    book.take()
    book.apply(message({ rows: rows([3, 3], [6005, 5995], 7) }, false, 2))
    const held = book.rows(A)
    if (held === undefined) throw new Error('no rows')
    for (const name of SIDE_NUMBERS) {
      expect([name, held.call[name][3], held.call[name][1]]).toEqual([name, 7, 8])
      expect([name, held.put[name][3], held.put[name][1]]).toEqual([name, 7.5, 8.5])
    }
    expect([held.iv[3], held.iv[1]]).toEqual([0.07, 1.07])
    expect([held.call.stale[3], held.call.source[3]]).toEqual([1, GreeksSource.OWN])
    // The receipt of a side and the source of the row's IV, for the live rule and its mark.
    expect([held.call.receivedUs[3], held.put.receivedUs[1]]).toEqual([7, 8.5])
    expect([held.ivSource[3], held.ivSource[2]]).toEqual([GreeksSource.OWN, GreeksSource.NONE])
    expect(held.call.bid[2]).toBeNaN()
    // The symbols are the table's: the message does not replace them.
    expect(held.call.symbol[3]).toBe('C6005')
    const changes = book.take()
    expect([...(changes.rows.get(A) ?? [])].sort()).toEqual([1, 3])
    expect(changes.whole.size).toBe(0)
    expect(changes.list).toBe(false)
    expect(book.take().rows.size).toBe(0)
  })

  it('keeps a missing number missing and a zero a zero', () => {
    const book = opened()
    stated(book, 2, [[A, 6000, 6000]])
    const one = rows([3], [6000])
    one.call.bid = [nan]
    one.call.openInterest = [0]
    book.apply(message({ rows: one }, false, 2))
    expect(book.rows(A)?.call.bid[2]).toBeNaN()
    expect(book.rows(A)?.call.openInterest[2]).toBe(0)
  })

  it('leaves out a row that is not asked, and a row of an expiration that is not open', () => {
    const book = opened()
    book.drop(B)
    stated(book, 2, [[A, 6000, 6005]])
    book.take()
    book.apply(message({ rows: rows([3, 3, 2], [5990, 6000, 6000]) }, false, 2))
    expect(book.rows(A)?.call.bid[0]).toBeNaN()
    expect(book.rows(A)?.call.bid[2]).toBe(2)
    expect([...(book.take().rows.get(A) ?? [])]).toEqual([2])
    expect(book.outdated.size).toBe(0)
  })

  it('empties the rows that a statement no longer asks when the backend names it, not before', () => {
    // channel.proto, `Change`, rule 5. The backend does not tell that a row went.
    const book = opened()
    stated(book, 2, [[A, 5990, 6000]])
    book.apply(told(2, [5990, 5995, 6000]))
    book.take()
    book.ask(3, new Map([[A, { low: 5995, high: 6010 }]]))
    // Stated, and not yet taken up: the book holds what statement 2 asks, and takes its rows.
    expect(bids(book, A).slice(0, 3)).toEqual([1, 2, 3])
    book.apply(told(2, [5990], 9))
    expect(book.rows(A)?.call.bid[0]).toBe(9)
    expect(book.named).toBe(2)
    book.take()
    // The number comes, with the rows that came in.
    book.apply(told(3, [6005, 6010], 5))
    const held = book.rows(A)
    expect(held?.call.bid[0]).toBeNaN()
    expect(held?.put.delta[0]).toBeNaN()
    expect(held?.iv[0]).toBeNaN()
    expect(held?.call.stale[0]).toBe(0)
    expect(held?.call.source[0]).toBe(GreeksSource.NONE)
    expect(held?.call.receivedUs[0]).toBeNaN()
    expect(bids(book, A).slice(1)).toEqual([2, 3, 5, 6])
    expect([...(book.take().rows.get(A) ?? [])].sort()).toEqual([0, 3, 4])
    expect(book.named).toBe(3)
    // Asked for nothing: everything goes, when that is named.
    book.ask(4, new Map())
    expect(held?.call.bid[1]).toBe(2)
    book.apply(message({}, false, 4))
    expect(bids(book, A).every(Number.isNaN)).toBe(true)
  })

  it('a change that the backend never took up empties no row', () => {
    // The review of 2026-12-05: two scrolls in one turn of the backend's loop. It takes up the
    // second alone, and brings what that has and the last statement it told had not. The rows
    // that the first had left and the second has again are not among them: the book emptied
    // them when the first was stated, and they stayed empty until their next quote.
    const book = opened()
    stated(book, 2, [[A, 5990, 6000]])
    book.apply(told(2, [5990, 5995, 6000]))
    book.ask(3, new Map([[A, { low: 6005, high: 6010 }]])) // overtaken: never named
    book.ask(4, new Map([[A, { low: 5995, high: 6005 }]]))
    book.apply(told(4, [6005], 7)) // 6005 came in; 5995 and 6000 were never let go
    expect(bids(book, A)).toEqual([nan, 2, 3, 7, nan])
    // Statement 3 can no longer be named: the numbers rise.
    expect(() => book.apply(told(3, [6005]))).toThrow('statement 3, which was not made')
    expect(bids(book, A)).toEqual([nan, 2, 3, 7, nan])
  })

  it('refuses a message of a statement that it never made, and of none', () => {
    const book = opened()
    expect(() => book.apply(told(2, [6000]))).toThrow('statement 2, which was not made')
    expect(() => book.apply(told(0, [6000]))).toThrow('statement 0, which was not made')
    expect(book.named).toBe(1)
    expect(book.rows(A)?.call.bid[2]).toBeNaN()
  })

  it('a snapshot brings what its statement asks: the newest one after a reconnect', () => {
    const book = opened()
    stated(book, 2, [[A, 5990, 5995]])
    book.apply(told(2, [5990, 5995]))
    // Stated while the connection was lost: the subscription carries it, and the snapshot names it.
    book.ask(3, new Map([[A, { low: 6000, high: 6010 }]]))
    book.apply(
      message({ expiration: EXPIRATIONS, rows: rows([3, 3], [6000, 6010], 4), notes: {} }, true, 3),
    )
    expect(bids(book, A)).toEqual([nan, nan, 4, nan, 5])
    expect(book.named).toBe(3)
    // A row that moves in the windows of statement 3 is taken.
    book.apply(told(3, [6005], 8))
    expect(book.rows(A)?.call.bid[3]).toBe(8)
  })

  it('a snapshot replaces everything said before: the values go, the strikes stay', () => {
    const book = opened()
    stated(book, 2, [[A, 5990, 6010]])
    book.apply(told(2, [5990, 6000]))
    book.take()
    book.apply(
      message(
        {
          head: { underlying: 'SPX', spot: 6100 },
          // The indexes of a new snapshot can be others.
          expiration: [{ ...EXPIRATIONS[0], index: 9 }],
          rows: rows([9], [6000], 40),
          notes: {},
        },
        true,
        2,
      ),
    )
    const held = book.rows(A)
    expect(held?.call.bid[0]).toBeNaN()
    expect(held?.call.bid[2]).toBe(40)
    expect([...(held?.strike ?? [])]).toEqual([5990, 5995, 6000, 6005, 6010])
    expect(book.head?.spot).toBe(6100)
    expect(book.expirations.map((e) => e.key)).toEqual([A])
    const changes = book.take()
    expect(changes.whole.has(A)).toBe(true)
    expect(changes.rows.size).toBe(0)
    // A later row of the old index names an expiration that is not listed any more.
    expect(() => book.apply(told(2, [6000]))).toThrow('not listed')
  })

  it('takes the changed figures of an expiration and leaves the others', () => {
    const book = opened()
    book.apply(message({ expiration: [{ ...EXPIRATIONS[0], forward: 6012.5 }] }))
    expect(book.expiration(A)?.forward).toBe(6012.5)
    expect(book.expiration(B)?.root).toBe('SPX')
    expect(book.expirations.map((e) => e.key)).toEqual([B, A])
    expect(book.take()).toMatchObject({ head: false, list: true, notes: false })
    // Notes that are unset stay; notes that are set replace, also by none.
    book.apply(message({ notes: { note: [{ symbol: 'SPX', kind: NoteKind.CUT, text: 'cut' }] } }))
    book.apply(message({ head: { underlying: 'SPX', spot: 6001 } }))
    expect(book.notes.map((n) => n.text)).toEqual(['cut'])
    book.apply(message({ notes: {} }))
    expect(book.notes).toEqual([])
  })

  it('says that a table is older than the chain when a row has a strike it does not know', () => {
    const book = opened()
    stated(book, 2, [[A, 5990, 6010]])
    book.apply(told(2, [6002.5, 6005]))
    expect([...book.outdated]).toEqual([A])
    expect(book.rows(A)?.call.bid[3]).toBe(2)
    book.setTable(A, table([5990, 6000, 6002.5, 6005, 6010]))
    expect(book.outdated.size).toBe(0)
    expect(book.take().whole.has(A)).toBe(true)
  })

  it('a table that is read again keeps every value by its strike, and places the row that waited', () => {
    // The review of 2026-12-05: the rows of a table that was read again were blank until their
    // next quote, and the book no longer knew which rows held values.
    const book = opened()
    stated(book, 2, [[A, 5995, 6010]])
    book.apply(told(2, [5995, 6000, 6002.5, 6005], 1))
    expect([...book.outdated]).toEqual([A])
    book.take()
    // The new table has the strike that came, and no longer has 5995.
    book.setTable(A, table([5990, 6000, 6002.5, 6005, 6010, 6020]))
    const held = book.rows(A)
    if (held === undefined) throw new Error('no rows')
    expect(bids(book, A)).toEqual([nan, 2, 3, 4, nan, nan])
    expect([held.put.bid[2], held.iv[2], held.call.receivedUs[2]]).toEqual([3.5, 2.01, 3])
    expect(held.call.symbol[2]).toBe('C6002.5')
    expect(book.outdated.size).toBe(0)
    expect(book.take().whole.has(A)).toBe(true)
    // The book still knows which rows hold values: a statement that lets them go empties them.
    stated(book, 3, [[A, 6005, 6020]])
    expect(bids(book, A)).toEqual([nan, nan, nan, 4, nan, nan])
    // A table that still lacks a strike that came is older than the chain still.
    book.apply(told(3, [6007.5], 6))
    book.setTable(A, table([5990, 6000, 6002.5, 6005, 6010, 6020]))
    expect([...book.outdated]).toEqual([A])
    book.setTable(A, table([6005, 6007.5, 6010]))
    expect(bids(book, A)).toEqual([4, 6, nan])
    expect(book.outdated.size).toBe(0)
  })

  it('a row that waits for its table goes with a statement that lets it go, and with a snapshot', () => {
    const book = opened()
    stated(book, 2, [[A, 5990, 6010]])
    book.apply(told(2, [6002.5]))
    stated(book, 3, [[A, 6005, 6010]])
    expect(book.outdated.size).toBe(0)
    book.setTable(A, table([5990, 6000, 6002.5, 6005, 6010]))
    expect(book.rows(A)?.call.bid[2]).toBeNaN()
  })

  it('refuses a message that cannot be read, and changes nothing by it', () => {
    const book = opened()
    stated(book, 2, [[A, 5990, 6010]])
    book.take()
    const short = rows([3, 3], [5990, 6000])
    short.put.ask = [1]
    expect(() => book.apply(message({ rows: short }, false, 2))).toThrow(
      'columns of different lengths',
    )
    const lopsided = rows([3, 3], [5990, 6000])
    lopsided.call = side(1, 1)
    expect(() => book.apply(message({ rows: lopsided }, false, 2))).toThrow(
      'columns of different lengths',
    )
    expect(() =>
      book.apply(
        message({ rows: { expiration: [3], strike: [5990], iv: [0.1], ivSource: [1] } }, false, 2),
      ),
    ).toThrow('columns of different lengths')
    expect(book.rows(A)?.call.bid[0]).toBeNaN()
    expect(book.take().rows.size).toBe(0)
    expect(() =>
      book.apply(create(ServerMessageSchema, { body: { case: 'heartbeat', value: {} } })),
    ).toThrow('not a message of this topic')
    expect(() => book.apply(message({ rows: rows([8], [6000]) }, false, 2))).toThrow('not listed')
  })

  it('forgets the rows of a closed expiration when a statement without it is named', () => {
    const book = opened()
    stated(book, 2, [
      [A, 5990, 6010],
      [B, 5900, 6100],
    ])
    book.apply(message({ rows: rows([2], [6000]) }, false, 2))
    book.drop(B)
    // Out of sight for the page at once.
    expect(book.rows(B)).toBeUndefined()
    expect(book.take().rows.has(B)).toBe(false)
    // Its rows that still come are no change for the grid.
    book.apply(message({ rows: rows([2], [6000]) }, false, 2))
    expect(book.take().rows.size).toBe(0)
    stated(book, 3, [[A, 5990, 6010]])
    // Opened again after that: a table without a value.
    book.setTable(B, table([5900, 6000, 6100]))
    expect(bids(book, B)).toEqual([nan, nan, nan])
  })

  it('a closed expiration that is opened again before that goes on with its rows', () => {
    // Closed (statement 3) and opened again (statement 4) before the backend took up 3: it goes
    // from 2 to 4, both with the expiration, and sends none of its rows anew.
    const book = opened()
    stated(book, 2, [[B, 5900, 6100]])
    book.apply(message({ rows: rows([2, 2], [5900, 6000], 1) }, false, 2))
    book.drop(B)
    book.ask(3, new Map())
    // What comes for it meanwhile is not lost.
    book.apply(message({ rows: rows([2], [6100], 9) }, false, 2))
    book.setTable(B, table([5900, 6000, 6100]))
    book.ask(4, new Map([[B, { low: 5900, high: 6100 }]]))
    book.apply(message({}, false, 4))
    expect(bids(book, B)).toEqual([1, 2, 9])
    expect(book.take().whole.has(B)).toBe(true)
    // And it is closed for good by a statement without it that is named.
    book.drop(B)
    stated(book, 5, [])
    book.setTable(B, table([5900, 6000, 6100]))
    expect(bids(book, B)).toEqual([nan, nan, nan])
  })

  it('forgets a closed expiration at once where the named statement asks none of it', () => {
    const book = opened()
    stated(book, 2, [[A, 5990, 6010]])
    book.drop(B)
    book.setTable(B, table([5900, 6000]))
    expect(bids(book, B)).toEqual([nan, nan])
  })
})
