// The scales of the payoff graph (WP-1.7).
import { describe, expect, it } from 'vitest'
import { niceStep, priceAtX, ticks, valueAxis, xOf, yOf } from './scale'

describe('the P/L axis', () => {
  it('holds every value and zero, with room above for the marks', () => {
    const axis = valueAxis([
      [-500, -500, 200, 200],
      [-300, 100, 150],
    ])
    // A span of 700: 30 % above 200, 8 % below −500.
    expect(axis.top).toBeCloseTo(410, 9)
    expect(axis.bottom).toBeCloseTo(-556, 9)
  })

  it('holds zero for a line that is all profit', () => {
    const axis = valueAxis([[100, 300]])
    expect(axis.bottom).toBeLessThan(0)
  })

  it('draws a flat line on ±100', () => {
    expect(valueAxis([[0, 0, 0]])).toEqual({ top: 160, bottom: -116 })
    expect(valueAxis([])).toEqual({ top: 160, bottom: -116 })
  })

  it('reads past a missing line and a value that is no number', () => {
    expect(valueAxis([null, [Number.NaN, 50, -50]])).toEqual(valueAxis([[50, -50]]))
  })
})

describe('the places', () => {
  it('put a price across and back', () => {
    expect(xOf(600, 540, 660, 1200)).toBe(600)
    expect(priceAtX(600, 540, 660, 1200)).toBe(600)
    expect(xOf(540, 540, 660, 1200)).toBe(0)
  })

  it('put a value down from the top', () => {
    const axis = { top: 100, bottom: -100 }
    expect(yOf(100, axis, 400)).toBe(0)
    expect(yOf(0, axis, 400)).toBe(200)
    expect(yOf(-100, axis, 400)).toBe(400)
  })
})

describe('the ticks', () => {
  it('take a step of 1, 2, 2.5 or 5 times a power of ten', () => {
    expect(niceStep(0.7)).toBe(1)
    expect(niceStep(1.5)).toBe(2)
    expect(niceStep(2.2)).toBe(2.5)
    expect(niceStep(37)).toBe(50)
    expect(niceStep(15)).toBe(20)
    expect(niceStep(0)).toBe(1)
  })

  it('lie strictly inside the axis, on whole multiples of the step', () => {
    expect(ticks(540, 660, 8)).toEqual([560, 580, 600, 620, 640])
    expect(ticks(5700, 6300, 8)).toEqual([5800, 5900, 6000, 6100, 6200])
    expect(ticks(-556, 410, 6)).toEqual([-400, -200, 0, 200, 400])
  })
})
