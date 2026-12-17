// The marks of the payoff graph (WP-1.7; WB-17, decision D12).
import { create } from '@bufbuild/protobuf'
import { describe, expect, it } from 'vitest'
import { ChainExpirationSchema, ChainHeadSchema } from '../../gen/s3t/wire/v1/chain_pb'
import { TicketLegSchema, TicketRight } from '../../gen/s3t/wire/v1/ticket_pb'
import { bandOf, edgeMarks, edgeVars, type Side, stagger, strikeMarks, strikesOf } from './marks'

const KEY = 'SPXW:2026-12-18'
const leg = (quantity: number, strike: number, right: TicketRight, out = false) =>
  create(TicketLegSchema, { quantity, expiration: KEY, strike, right, out })

describe('the edge of a strike (decided 2026-12-17)', () => {
  const mark = (call: Side | null, put: Side | null) => ({ strike: 1, label: '', call, put })

  it('is of the colour of its right, lighter for long and darker for short', () => {
    expect(edgeVars(mark('long', null))).toBe(
      '--left-top: var(--call-long); --left-bottom: var(--call-long)',
    )
    expect(edgeVars(mark(null, 'short'))).toBe(
      '--left-top: var(--put-short); --left-bottom: var(--put-short)',
    )
  })

  it('is split where long and short legs of one right lie on it, as of a calendar', () => {
    expect(edgeVars(mark('mixed', null))).toBe(
      '--left-top: var(--call-long); --left-bottom: var(--call-short)',
    )
  })

  it('has the call on the left and the put on the right where both lie on it', () => {
    expect(edgeVars(mark('short', 'long'))).toBe(
      '--left-top: var(--call-short); --left-bottom: var(--call-short); ' +
        '--right-top: var(--put-long); --right-bottom: var(--put-long)',
    )
  })
})

describe('the strikes', () => {
  it('are of the legs that count: a leg at zero and a leg left out have none', () => {
    const legs = [
      leg(1, 5800, TicketRight.PUT),
      leg(-1, 5900, TicketRight.PUT),
      leg(0, 6100, TicketRight.CALL), // at zero
      leg(1, 6200, TicketRight.CALL, true), // left out
      create(TicketLegSchema, { quantity: 100, stock: true }),
    ]
    expect(strikesOf(legs)).toEqual([5800, 5900])
  })

  it('name each leg on a strike, rising, with the rights on it', () => {
    const marks = strikeMarks([
      leg(-1, 6000, TicketRight.CALL),
      leg(-1, 6000, TicketRight.PUT),
      leg(2, 5950.5, TicketRight.PUT),
    ])
    expect(marks).toEqual([
      { strike: 5950.5, label: '5950.5 +2P', call: null, put: 'long' },
      { strike: 6000, label: '6000 −1C −1P', call: 'short', put: 'short' },
    ])
  })

  it('name the calls before the puts, as their edges stand, whatever the order of the legs', () => {
    const marks = strikeMarks([
      leg(-1, 6000, TicketRight.PUT),
      leg(1, 6000, TicketRight.CALL),
      leg(-2, 6000, TicketRight.CALL),
    ])
    expect(marks[0].label).toBe('6000 +1C −2C −1P')
  })

  it('know the side of the legs of each right, and both sides on one strike', () => {
    const side = (...quantities: number[]) =>
      strikeMarks(quantities.map((quantity) => leg(quantity, 6000, TicketRight.CALL)))[0].call
    expect(side(2)).toBe('long')
    expect(side(-2)).toBe('short')
    expect(side(-1, -3)).toBe('short')
    expect(side(-1, 1)).toBe('mixed')
    expect(side(1, -1, 1)).toBe('mixed')
  })
})

const PRICES = [90, 95, 100, 105, 110]

describe('the edge marks', () => {
  const none = { profitUnlimited: false, lossUnlimited: false, strikes: [], breakevens: [] }

  it('say a naked call is a loss without a bound on the right', () => {
    const marks = edgeMarks({
      ...none,
      prices: PRICES,
      expiry: [300, 300, 300, -200, -700],
      lossUnlimited: true,
      atZero: 300,
      strikes: [100],
      breakevens: [103],
    })
    expect(marks).toEqual([{ side: 'right', text: 'Loss unlimited ▸', tone: 'loss', value: -700 }])
  })

  it('say where a long put goes at zero, from the payoff', () => {
    const marks = edgeMarks({
      ...none,
      prices: PRICES,
      expiry: [700, 200, -300, -300, -300],
      atZero: 9700,
      strikes: [100],
      breakevens: [97],
    })
    expect(marks).toEqual([
      { side: 'left', text: '◂ rises to $9,700 at 0', tone: 'profit', value: 700 },
    ])
  })

  it('name a breakeven at zero (a buy-write typed at a net price of 0)', () => {
    // Shares and a call sold over them: the line falls to 0 at a price of 0.
    const marks = edgeMarks({
      ...none,
      prices: PRICES,
      expiry: [9000, 9500, 10000, 10000, 10000],
      atZero: 0,
      strikes: [100],
      breakevens: [0],
    })
    expect(marks).toEqual([
      { side: 'left', text: '◂ falls to $0 at 0 · BE 0', tone: null, value: 9000 },
    ])
  })

  it('say that a bounded line goes on beyond a range cut short, without a number', () => {
    // A call spread 105/115 bought, the range ending at 110: still rising there.
    const marks = edgeMarks({
      ...none,
      prices: PRICES,
      expiry: [-200, -200, -200, -200, 300],
      atZero: -200,
      strikes: [105, 115],
      breakevens: [107],
    })
    expect(marks).toEqual([{ side: 'right', text: '▸ rises on', tone: 'profit', value: 300 }])
  })

  it('say that strikes lie beyond a flat edge', () => {
    // A put butterfly below the range: flat at the left edge, with its strikes below it.
    const marks = edgeMarks({
      ...none,
      prices: PRICES,
      expiry: [-150, -150, -150, -150, -150],
      atZero: -150,
      strikes: [70, 75, 80],
      breakevens: [71.5, 78.5],
    })
    expect(marks).toEqual([{ side: 'left', text: '◂ −$150 at 0', tone: 'loss', value: -150 }])
  })

  it('show nothing for a line that is flat at both edges with every strike inside', () => {
    const marks = edgeMarks({
      ...none,
      prices: PRICES,
      expiry: [-100, -100, 400, -100, -100],
      atZero: -100,
      strikes: [95, 100, 105],
      breakevens: [96, 104],
    })
    expect(marks).toEqual([])
  })

  it('read a slope of a cent as flat', () => {
    const marks = edgeMarks({ ...none, prices: PRICES, expiry: [1, 1.004, 1, 1, 1], atZero: 1 })
    expect(marks).toEqual([])
  })
})

describe('the band of the expected move', () => {
  const head = create(ChainHeadSchema, { spot: 6000 })

  it('lies about the forward, as the chain tints it', () => {
    const expiration = create(ChainExpirationSchema, {
      key: KEY,
      forward: 6010,
      expectedMove: 80,
      expectedMoveMethod: 'straddle',
    })
    expect(bandOf(expiration, head)).toEqual({
      low: 5930,
      high: 6090,
      move: 80,
      method: 'straddle',
    })
  })

  it('is none without an expected move or an expiration', () => {
    expect(bandOf(create(ChainExpirationSchema, { key: KEY }), head)).toBeNull()
    expect(bandOf(undefined, head)).toBeNull()
  })
})

describe('the rows of labels', () => {
  it('put labels that would overlap into rows of their own', () => {
    const rows = stagger(
      [
        { x: 100, width: 60 },
        { x: 120, width: 60 }, // overlaps the first
        { x: 300, width: 60 },
        { x: 140, width: 60 }, // overlaps both before it
      ],
      3,
    )
    expect(rows).toEqual([0, 1, 0, 2])
  })

  it('put a label into the row where it overlaps least when every row is taken', () => {
    const rows = stagger(
      [
        { x: 100, width: 60 },
        { x: 110, width: 60 },
        { x: 120, width: 60 },
      ],
      2,
    )
    expect(rows).toEqual([0, 1, 0])
  })
})
