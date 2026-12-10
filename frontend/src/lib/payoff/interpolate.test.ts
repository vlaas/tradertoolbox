// What the payoff panel reads between the prices of an answer (WB-10, WB-16; decision D9).
import { describe, expect, it } from 'vitest'
import type { BelowRecord, GridRecord } from '../api'
import { readoutAt, valueAt } from './interpolate'

describe('a value between two prices', () => {
  const prices = [590, 595, 600, 605, 610]
  // A short call spread 600/605 for 2.00 credit, one contract: a broken line with kinks on prices.
  const expiry = [200, 200, 200, -300, -300]

  it('is the answer at a price of the answer', () => {
    expect(valueAt(prices, expiry, 600)).toBe(200)
    expect(valueAt(prices, expiry, 605)).toBe(-300)
  })

  it('lies on the straight line between the two around it', () => {
    expect(valueAt(prices, expiry, 602)).toBeCloseTo(0, 9) // the breakeven: 600 + 2.00
    expect(valueAt(prices, expiry, 601.25)).toBeCloseTo(75, 9)
  })

  it('is exact along a broken line whose kinks are on prices', () => {
    // The payoff written out at any price: 200 below 600, falling 100 a point to 605, then flat.
    const truth = (s: number) => 200 - 100 * Math.min(5, Math.max(0, s - 600))
    for (let s = 590; s <= 610; s += 0.37) {
      expect(valueAt(prices, expiry, s)).toBeCloseTo(truth(s), 9)
    }
  })

  it('cuts a kink that is not on a price', () => {
    // The same line on prices that miss 605: the value there is not the payoff's.
    expect(valueAt([590, 598, 606, 614], [200, 200, -300, -300], 605)).toBeCloseTo(-237.5, 9)
  })

  it('is none outside the prices, and where a value is missing', () => {
    expect(valueAt(prices, expiry, 589.99)).toBeNull()
    expect(valueAt(prices, expiry, 610.01)).toBeNull()
    expect(valueAt(prices, null, 600)).toBeNull()
    expect(valueAt(prices, [1, 2], 600)).toBeNull() // not a row of these prices
    expect(valueAt(prices, [200, 200, null, -300, -300], 601)).toBeNull()
    expect(valueAt(prices, [200, 200, null, -300, -300], 593)).toBe(200)
  })

  it('takes the ends exactly', () => {
    expect(valueAt(prices, expiry, 590)).toBe(200)
    expect(valueAt(prices, expiry, 610)).toBe(-300)
  })
})

const at = '2026-12-05T15:00:00Z'

function grid(values: number[][], spot = 600): GridRecord {
  return {
    at,
    spot,
    horizon: 'SPY:2026-12-18',
    prices: [590, 600, 610],
    instants: values.map(() => at),
    values,
    estimated: false,
  }
}

function below(columns: (number[] | null)[]): BelowRecord {
  return {
    model: 'market_implied',
    version: '1',
    at,
    spot: 600,
    expiration: 'SPY:2026-12-18',
    prices: [590, 600, 610],
    columns: columns.map((values) => ({
      at,
      values,
      reason: values === null ? 'no smile yet' : null,
      interpolated: false,
      low: null,
      high: null,
      unreliable: false,
      notes: [],
      assumptions: [],
    })),
  }
}

describe('the pointer', () => {
  const plain = grid([
    [-10, 0, 10], // now
    [-20, 0, 20], // the middle date
    [-100, 0, 100], // the expiry
  ])
  const shifted = grid([
    [-11, 1, 11],
    [-22, 2, 22],
    [-100, 0, 100],
  ])
  const probability = below([
    [0, 0, 100],
    [20, 50, 80],
    [10, 50, 90],
  ])

  it('reads the expiry and now without the shift, and the date with it', () => {
    const r = readoutAt(605, plain, shifted, probability, 1)
    expect(r.expiry).toBe(50)
    expect(r.now).toBe(5)
    expect(r.date).toBe(12)
    expect(r.move).toBeCloseTo(0.8333, 3)
  })

  it('reads the date from the plain grid when there is no shift', () => {
    expect(readoutAt(605, plain, null, probability, 1).date).toBe(10)
  })

  it('reads the probability below at the expiration and on the date', () => {
    const r = readoutAt(605, plain, null, probability, 1)
    expect(r.belowExpiry).toBe(70)
    expect(r.belowDate).toBe(65)
  })

  it('gives no probability on the date at now and at the expiry', () => {
    expect(readoutAt(605, plain, null, probability, 0).belowDate).toBeNull()
    expect(readoutAt(605, plain, null, probability, 2).belowDate).toBeNull()
  })

  it('gives none on the date where the column has no values', () => {
    const r = readoutAt(605, plain, null, below([[0, 0, 100], null, [10, 50, 90]]), 1)
    expect(r.belowDate).toBeNull()
    expect(r.belowExpiry).toBe(70)
  })

  it('reads the expiration alone of the replica (one column)', () => {
    const r = readoutAt(605, plain, null, below([[10, 50, 90]]), 1)
    expect(r.belowExpiry).toBe(70)
    expect(r.belowDate).toBeNull()
  })

  it('reads the one row of stock alone as now and as expiry', () => {
    const stock = grid([[-1000, 0, 1000]])
    const r = readoutAt(605, stock, null, null, 30)
    expect(r.now).toBe(500)
    expect(r.expiry).toBe(500)
    expect(r.date).toBe(500)
    expect(r.belowExpiry).toBeNull()
  })

  it('reads nothing without a grid, and nothing beyond its prices', () => {
    const r = readoutAt(605, null, null, null, 1)
    expect([r.expiry, r.date, r.now, r.move]).toEqual([null, null, null, null])
    expect(readoutAt(620, plain, null, probability, 1).expiry).toBeNull()
  })
})
