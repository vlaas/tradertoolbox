// How far the payoff's price axis reaches (WB-17; decision D3).
import { describe, expect, it } from 'vitest'
import {
  AUTO,
  autoSpread,
  boundsOf,
  LADDER,
  ladderIndex,
  ladderUp,
  rangeLabel,
  rangeShort,
  recentre,
  spreadOf,
} from './range'

describe('the ladder', () => {
  it('runs from 1 to 90 % and never reaches zero', () => {
    expect(LADDER[0]).toBe(1)
    expect(LADDER[LADDER.length - 1]).toBe(90)
    expect(boundsOf(100, { below: 90, above: 90 }).low).toBeCloseTo(10, 9)
  })

  it('rounds a percent up to its next step, and stops at the last', () => {
    expect(ladderUp(0)).toBe(1)
    expect(ladderUp(7)).toBe(8)
    expect(ladderUp(8)).toBe(8)
    expect(ladderUp(400)).toBe(90)
    expect(ladderIndex(10)).toBe(LADDER.indexOf(10))
    expect(ladderIndex(11)).toBe(LADDER.indexOf(12))
  })
})

describe('auto', () => {
  it('takes in the strikes, the breakevens and two expected moves, with a tenth more', () => {
    // A put spread below the money: the strikes reach further down than the band.
    const spread = autoSpread({
      centre: 600,
      strikes: [560, 570],
      breakevens: [567.5],
      band: { low: 580, high: 620 },
    })
    // Points from 560 to 620; a margin of 6: 554 is 7.7 % below, 626 is 4.3 % above.
    expect(spread).toEqual({ below: 8, above: 5 })
  })

  it('leaves a breakeven at zero out', () => {
    const spread = autoSpread({ centre: 100, strikes: [100], breakevens: [0], band: null })
    expect(spread).toEqual({ below: 1, above: 1 })
  })

  it('reaches no further than the last step of the ladder', () => {
    const spread = autoSpread({ centre: 10, strikes: [40], breakevens: [], band: null })
    expect(spread.above).toBe(90)
  })

  it('does not move with a breakeven that moves by cents', () => {
    const around = { centre: 600, strikes: [590, 610], band: { low: 585, high: 615 } }
    const a = autoSpread({ ...around, breakevens: [593.1, 606.9] })
    const b = autoSpread({ ...around, breakevens: [593.4, 606.6] })
    expect(a).toEqual(b)
  })
})

describe('a range that was set', () => {
  it('is symmetric about its centre', () => {
    expect(
      spreadOf(
        { kind: 'set', percent: 10 },
        { centre: 600, strikes: [], breakevens: [], band: null },
      ),
    ).toEqual({
      below: 10,
      above: 10,
    })
    const bounds = boundsOf(600, { below: 10, above: 10 })
    expect(bounds.low).toBeCloseTo(540, 9)
    expect(bounds.high).toBeCloseTo(660, 9)
  })
})

describe('the centre', () => {
  const bounds = { low: 540, high: 660 } // a half-width of 60, a quarter of it 15

  it('is the price where there was none', () => {
    expect(recentre(null, 600, null)).toBe(600)
  })

  it('stays while the price moves within a quarter of the half-width', () => {
    expect(recentre(600, 614, bounds)).toBe(600)
    expect(recentre(600, 586, bounds)).toBe(600)
  })

  it('moves to the price beyond it', () => {
    expect(recentre(600, 616, bounds)).toBe(616)
  })
})

describe('the words of the control', () => {
  it('say auto with its two sides, or the one percent that was set', () => {
    expect(rangeLabel(AUTO, { below: 6, above: 9 })).toBe('auto, −6 % / +9 %')
    expect(rangeLabel({ kind: 'set', percent: 10 }, { below: 10, above: 10 })).toBe('±10 %')
    // Beside the control the percent alone: auto is said by its style (the owner, 2026-12-11).
    expect(rangeShort(AUTO, { below: 6, above: 9 })).toBe('−6/+9 %')
    expect(rangeShort(AUTO, { below: 10, above: 10 })).toBe('±10 %')
    expect(rangeShort({ kind: 'set', percent: 90 }, { below: 90, above: 90 })).toBe('±90 %')
  })

  it('say no percent of auto without a price to count from', () => {
    expect(rangeLabel(AUTO, null)).toBe('auto, —')
    expect(rangeShort(AUTO, null)).toBe('—')
    expect(rangeLabel({ kind: 'set', percent: 10 }, null)).toBe('±10 %')
    expect(rangeShort({ kind: 'set', percent: 10 }, null)).toBe('±10 %')
  })
})
