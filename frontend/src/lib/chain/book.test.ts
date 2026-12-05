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
import { blankSide, type Rows, SIDE_NUMBERS } from './table'

const nan = Number.NaN
const A = 'SPXW:2026-12-18'
const B = 'SPX:2026-12-18'

function table(strikes: number[]): Rows {
  return {
    strike: Float64Array.from(strikes),
    iv: new Float64Array(strikes.length).fill(nan),
    call: blankSide(strikes.map((k) => `C${k}`)),
    put: blankSide(strikes.map((k) => `P${k}`)),
  }
}

/** A side whose every figure of row `i` is `base + i`, so a row can be told from another. */
function side(count: number, base: number): MessageInitShape<typeof ChainSideSchema> {
  const column = () => Array.from({ length: count }, (_, i) => base + i)
  return {
    symbol: Array.from({ length: count }, () => 'x'),
    ...Object.fromEntries(SIDE_NUMBERS.map((name) => [name, column()])),
    receivedUs: column(),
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

function message(chain: MessageInitShape<typeof ChainSchema>, snapshot = false): ServerMessage {
  return create(ServerMessageSchema, { id: 1, snapshot, body: { case: 'chain', value: chain } })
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
    book.ask(new Map([[A, { low: 5995, high: 6005 }]]))
    book.take()
    book.apply(message({ rows: rows([3, 3], [6005, 5995], 7) }))
    const held = book.rows(A)
    if (held === undefined) throw new Error('no rows')
    for (const name of SIDE_NUMBERS) {
      expect([name, held.call[name][3], held.call[name][1]]).toEqual([name, 7, 8])
      expect([name, held.put[name][3], held.put[name][1]]).toEqual([name, 7.5, 8.5])
    }
    expect([held.iv[3], held.iv[1]]).toEqual([0.07, 1.07])
    expect([held.call.stale[3], held.call.source[3]]).toEqual([1, GreeksSource.OWN])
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
    book.ask(new Map([[A, { low: 6000, high: 6000 }]]))
    const one = rows([3], [6000])
    one.call.bid = [nan]
    one.call.openInterest = [0]
    book.apply(message({ rows: one }))
    expect(book.rows(A)?.call.bid[2]).toBeNaN()
    expect(book.rows(A)?.call.openInterest[2]).toBe(0)
  })

  it('leaves out a row that is not asked, and a row of an expiration that is not open', () => {
    const book = opened()
    book.drop(B)
    book.ask(new Map([[A, { low: 6000, high: 6005 }]]))
    book.take()
    book.apply(message({ rows: rows([3, 3, 2], [5990, 6000, 6000]) }))
    expect(book.rows(A)?.call.bid[0]).toBeNaN()
    expect(book.rows(A)?.call.bid[2]).toBe(2)
    expect([...(book.take().rows.get(A) ?? [])]).toEqual([2])
    expect(book.outdated.size).toBe(0)
  })

  it('empties the rows that are no longer asked: the backend does not tell that they went', () => {
    const book = opened()
    book.ask(new Map([[A, { low: 5990, high: 6000 }]]))
    book.apply(message({ rows: rows([3, 3, 3], [5990, 5995, 6000]) }))
    book.take()
    book.ask(new Map([[A, { low: 5995, high: 6010 }]]))
    const held = book.rows(A)
    expect(held?.call.bid[0]).toBeNaN()
    expect(held?.put.delta[0]).toBeNaN()
    expect(held?.iv[0]).toBeNaN()
    expect(held?.call.stale[0]).toBe(0)
    expect(held?.call.source[0]).toBe(GreeksSource.NONE)
    expect(held?.call.bid[1]).toBe(2)
    expect(held?.call.bid[2]).toBe(3)
    expect([...(book.take().rows.get(A) ?? [])]).toEqual([0])
    // Asked for nothing: everything goes.
    book.ask(new Map())
    expect(held?.call.bid[1]).toBeNaN()
    expect(held?.call.bid[2]).toBeNaN()
  })

  it('a snapshot replaces everything said before: the values go, the strikes stay', () => {
    const book = opened()
    book.ask(new Map([[A, { low: 5990, high: 6010 }]]))
    book.apply(message({ rows: rows([3, 3], [5990, 6000]) }))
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
    expect(() => book.apply(message({ rows: rows([3], [6000]) }))).toThrow('not listed')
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
    book.ask(new Map([[A, { low: 5990, high: 6010 }]]))
    book.apply(message({ rows: rows([3, 3], [6002.5, 6005]) }))
    expect([...book.outdated]).toEqual([A])
    expect(book.rows(A)?.call.bid[3]).toBe(2)
    book.setTable(A, table([5990, 6000, 6002.5, 6005, 6010]))
    expect(book.outdated.size).toBe(0)
    expect(book.take().whole.has(A)).toBe(true)
  })

  it('refuses a message that cannot be read, and changes nothing by it', () => {
    const book = opened()
    book.ask(new Map([[A, { low: 5990, high: 6010 }]]))
    book.take()
    const short = rows([3, 3], [5990, 6000])
    short.put.ask = [1]
    expect(() => book.apply(message({ rows: short }))).toThrow('columns of different lengths')
    const lopsided = rows([3, 3], [5990, 6000])
    lopsided.call = side(1, 1)
    expect(() => book.apply(message({ rows: lopsided }))).toThrow('columns of different lengths')
    expect(() =>
      book.apply(message({ rows: { expiration: [3], strike: [5990], iv: [0.1] } })),
    ).toThrow('columns of different lengths')
    expect(book.rows(A)?.call.bid[0]).toBeNaN()
    expect(book.take().rows.size).toBe(0)
    expect(() =>
      book.apply(create(ServerMessageSchema, { body: { case: 'heartbeat', value: {} } })),
    ).toThrow('not a message of this topic')
    expect(() => book.apply(message({ rows: rows([8], [6000]) }))).toThrow('not listed')
  })

  it('forgets the rows of an expiration that is closed', () => {
    const book = opened()
    book.ask(
      new Map([
        [A, { low: 5990, high: 6010 }],
        [B, { low: 5900, high: 6100 }],
      ]),
    )
    book.apply(message({ rows: rows([2], [6000]) }))
    book.drop(B)
    expect(book.rows(B)).toBeUndefined()
    expect(book.take().rows.has(B)).toBe(false)
    // Its rows that are still on their way are left out.
    book.apply(message({ rows: rows([2], [6000]) }))
    expect(book.take().rows.size).toBe(0)
  })
})
