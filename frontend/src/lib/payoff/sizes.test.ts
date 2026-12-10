// The size of the payoff panel's questions (decision D6): the strikes on grid prices, the bounds.
import { describe, expect, it } from 'vitest'
import { DATES, GRID_VALUES, mostPrices, onStep, priceAt, pricesOf } from './sizes'

describe('the most prices', () => {
  it('stay within the bounds of prices and of values', () => {
    expect(mostPrices(1)).toBe(400)
    expect(mostPrices(4)).toBe(400) // 4 × 400 × 61 = 97,600
    expect(mostPrices(5)).toBe(393) // 5 × 393 × 61 = 119,865
    expect(mostPrices(16)).toBe(122) // 16 × 122 × 61 = 119,072
    for (const legs of [1, 2, 3, 4, 5, 8, 10, 16]) {
      expect(legs * mostPrices(legs) * DATES).toBeLessThanOrEqual(GRID_VALUES)
    }
  })

  it('are at least two', () => {
    expect(mostPrices(10_000)).toBe(2)
  })
})

describe('the prices of a grid', () => {
  it('put every strike on a price, with the densest step that fits', () => {
    // SPY ±10 % at 600: whole-dollar strikes, a step of 0.5, 241 prices.
    expect(pricesOf(540, 660, [590, 600, 610], 400)).toEqual({
      low: 540,
      high: 660,
      count: 241,
      step: 0.5,
    })
    // SPX ±5 % at 6000: strikes on 5, a step of 2.5.
    expect(pricesOf(5700, 6300, [5900, 5950, 6050, 6100], 400)).toEqual({
      low: 5700,
      high: 6300,
      count: 241,
      step: 2.5,
    })
  })

  it('round the range outward to the step', () => {
    const found = pricesOf(5713.2, 6288.9, [6000], 400)
    expect(found.step).toBe(2.5)
    expect(found.low).toBe(5712.5)
    expect(found.high).toBe(6290)
    expect(found.low).toBeLessThanOrEqual(5713.2)
    expect(found.high).toBeGreaterThanOrEqual(6288.9)
  })

  it('take a coarser step where many legs leave fewer prices', () => {
    const found = pricesOf(5700, 6300, [6000], 122)
    expect(found.step).toBe(5)
    expect(found.count).toBe(121)
  })

  it('keep a strike of a half or a quarter on a price', () => {
    const found = pricesOf(10, 20, [12.5, 17.5], 400)
    expect(found.step).toBe(0.05) // 0.025 gives 401 prices, one too many
    expect(found.count).toBe(201)
    for (const strike of [12.5, 17.5]) {
      const i = Math.round((strike - found.low) / found.step!)
      expect(priceAt(found, i)).toBeCloseTo(strike, 9)
    }
  })

  it('are only evenly spaced where no step fits the strikes', () => {
    // An adjusted strike: only a cent divides it, and a cent gives too many prices.
    expect(pricesOf(300, 500, [412.37], 400)).toEqual({
      low: 300,
      high: 500,
      count: 400,
      step: null,
    })
  })

  it('never reach zero', () => {
    // A range that rounds down to zero starts one step above it.
    const found = pricesOf(0.004, 3.8, [2.5], 400)
    expect(found.step).toBe(0.01)
    expect(found.low).toBe(0.01)
    expect(() => pricesOf(0, 10, [], 400)).toThrow()
  })

  it('take the densest step without strikes too (stock alone)', () => {
    expect(pricesOf(90, 110, [], 400)).toEqual({ low: 90, high: 110, count: 201, step: 0.1 })
  })
})

describe('a strike on a step', () => {
  it('is read with a tolerance for the float', () => {
    expect(onStep(412.5, 0.5)).toBe(true)
    expect(onStep(0.1 + 0.2, 0.1)).toBe(true)
    expect(onStep(412.37, 0.5)).toBe(false)
    expect(onStep(6000, 2.5)).toBe(true)
  })
})

describe('the price of an index', () => {
  it('is that of linspace, with its ends exact', () => {
    const prices = { low: 540, high: 660, count: 241, step: 0.5 }
    expect(priceAt(prices, 0)).toBe(540)
    expect(priceAt(prices, 240)).toBe(660)
    expect(priceAt(prices, 120)).toBe(600)
    expect(priceAt(prices, 1)).toBe(540.5)
  })
})
