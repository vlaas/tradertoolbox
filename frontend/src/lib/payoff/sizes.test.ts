// The size of the payoff panel's questions (decision D6): round prices, the bounds, and where the
// keys stop. The strikes are the backend's to add (`GridQuery.strikes`).
import { describe, expect, it } from 'vitest'
import {
  BOUNDS,
  DATES,
  datesOf,
  mostPrices,
  nearestStop,
  onStep,
  priceAt,
  pricesOf,
  stopsOf,
} from './sizes'

describe('the most prices', () => {
  it('stay within the bounds of prices and of values', () => {
    expect(mostPrices(1)).toBe(400)
    expect(mostPrices(4)).toBe(400) // 4 × 400 × 61 = 97,600
    expect(mostPrices(5)).toBe(393) // 5 × 393 × 61 = 119,865
    expect(mostPrices(16)).toBe(122) // 16 × 122 × 61 = 119,072
    for (const legs of [1, 2, 3, 4, 5, 8, 10, 16]) {
      expect(legs * mostPrices(legs) * DATES).toBeLessThanOrEqual(BOUNDS.values)
    }
  })

  it('are those of the backend that tells its own', () => {
    const bounds = { prices: 50, dates: 20, values: 3000 }
    expect(mostPrices(1, 20, bounds)).toBe(50)
    expect(mostPrices(4, 20, bounds)).toBe(37) // 4 × 37 × 20 = 2,960
  })

  it('are at least two', () => {
    expect(mostPrices(10_000)).toBe(2)
  })
})

describe('the dates', () => {
  it('are 61, or as many as the backend allows, and never the one of now alone', () => {
    expect(datesOf()).toBe(61)
    expect(datesOf({ ...BOUNDS, dates: 400 })).toBe(61)
    expect(datesOf({ ...BOUNDS, dates: 20 })).toBe(20)
    expect(datesOf({ ...BOUNDS, dates: 1 })).toBe(2)
  })
})

describe('the prices of a grid', () => {
  it('have the densest step that fits', () => {
    // SPY ±10 % at 600: a step of 0.5, 241 prices.
    expect(pricesOf(540, 660, 400)).toEqual({ low: 540, high: 660, count: 241, step: 0.5 })
    // SPX ±5 % at 6000: a step of 2.5.
    expect(pricesOf(5700, 6300, 400)).toEqual({ low: 5700, high: 6300, count: 241, step: 2.5 })
    // ±20 %: 10, whatever the strikes: they come on top.
    expect(pricesOf(4800, 7200, 400)).toEqual({ low: 4800, high: 7200, count: 241, step: 10 })
  })

  it('round the range outward to the step', () => {
    const found = pricesOf(5713.2, 6288.9, 400)
    expect(found.step).toBe(2.5)
    expect(found.low).toBe(5712.5)
    expect(found.high).toBe(6290)
    expect(found.low).toBeLessThanOrEqual(5713.2)
    expect(found.high).toBeGreaterThanOrEqual(6288.9)
  })

  it('take a coarser step where many legs leave fewer prices', () => {
    const found = pricesOf(5700, 6300, 122)
    expect(found.step).toBe(5)
    expect(found.count).toBe(121)
  })

  it('are only evenly spaced where no step of the ladder holds the range', () => {
    expect(pricesOf(5000, 60_000, 4)).toEqual({ low: 5000, high: 60_000, count: 4, step: null })
  })

  it('never reach zero', () => {
    // A range that rounds down to zero starts one step above it.
    const found = pricesOf(0.004, 3.8, 400)
    expect(found.step).toBe(0.01)
    expect(found.low).toBe(0.01)
    expect(() => pricesOf(0, 10, 400)).toThrow()
  })
})

describe('where the keys stop', () => {
  const prices = pricesOf(4800, 7200, 400) // a step of 10

  it('is each even price and each strike, a strike on an even price once', () => {
    const stops = stopsOf(prices, [6000, 6005, 6010])
    expect(stops.length).toBe(242)
    const at = stops.indexOf(6005)
    expect(stops.slice(at - 2, at + 3)).toEqual([5990, 6000, 6005, 6010, 6020])
  })

  it('is no strike beyond the range', () => {
    expect(stopsOf(prices, [4000, 4800, 7200, 8000]).length).toBe(241)
  })

  it('has the strike itself where the even price is a float beside it', () => {
    const cents = pricesOf(13.5, 16.5, 400)
    expect(stopsOf(cents, [14.1])).toContain(14.1)
    expect(stopsOf(cents, [14.1]).length).toBe(cents.count)
  })

  it('is found nearest to a price', () => {
    const stops = stopsOf(prices, [6005])
    expect(stops[nearestStop(stops, 6004)]).toBe(6005)
    expect(stops[nearestStop(stops, 1)]).toBe(4800)
    expect(nearestStop([], 1)).toBe(-1)
  })
})

describe('a price on a step', () => {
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
