// The payoff table (WP-1.7, part B; decision D7): its rows, columns, texts and tints.
import { describe, expect, it } from 'vitest'
import { type Prices, pricesOf } from './sizes'
import {
  cellText,
  columnCount,
  columnsOf,
  longestCell,
  priceDecimals,
  moveText,
  ROWS,
  ROWS_MAXIMISED,
  rowIndices,
  tableOf,
  tintOf,
} from './table'

/** The prices of a grid as the backend's `linspace` makes them. */
function linspace(low: number, high: number, count: number): number[] {
  return Array.from({ length: count }, (_, i) => low + ((high - low) * i) / (count - 1))
}

/** The prices of a grid's answer: the even ones, and the strikes among them (`with_strikes`). */
function answered(p: Prices, strikes: readonly number[]): number[] {
  const even = linspace(p.low, p.high, p.count)
  const more = strikes.filter(
    (k) => k >= p.low && k <= p.high && !even.some((price) => Math.abs(price - k) < 1e-9 * k),
  )
  return [...even, ...more].sort((a, b) => a - b)
}

describe('the rows of the table', () => {
  it('step by a multiple of the grid step, on round prices, within their most', () => {
    // SPX ±5 % about 6,000: a step of 2.5, 241 prices from 5,700 to 6,300.
    const p = pricesOf(5700, 6300, 400)
    expect(p).toEqual({ low: 5700, high: 6300, count: 241, step: 2.5 })
    const prices = linspace(p.low, p.high, p.count)
    const rows = rowIndices(prices, ROWS)
    expect(rows.length).toBeLessThanOrEqual(ROWS)
    expect(rows.map((i) => prices[i])).toEqual(linspace(5700, 6300, 25))
    // Maximised: half the step.
    const more = rowIndices(prices, ROWS_MAXIMISED)
    expect(more.length).toBe(49)
    expect(prices[more[1]] - prices[more[0]]).toBe(12.5)
  })

  it('stay near their most: a range between two round steps takes the one between', () => {
    // 5,650 to 6,350 at 2.5: 25 would give 29 rows, so 30 (not 50, which gives 15).
    const prices = linspace(5650, 6350, 281)
    const rows = rowIndices(prices, ROWS).map((i) => prices[i])
    expect(rows.length).toBeGreaterThanOrEqual(19)
    expect(rows.length).toBeLessThanOrEqual(ROWS)
    expect(rows[1] - rows[0]).toBeCloseTo(30, 9)
    expect(rows[0]).toBeCloseTo(5670, 9)
  })

  it('lie on multiples of their step when the range does not start on one', () => {
    // 5,702.5 to 6,297.5: the rows on multiples of 25, the first at 5,725.
    const prices = linspace(5702.5, 6297.5, 239)
    const rows = rowIndices(prices, ROWS).map((i) => prices[i])
    expect(rows[0]).toBeCloseTo(5725, 9)
    for (const price of rows)
      expect(Math.abs(price / 25 - Math.round(price / 25))).toBeLessThan(1e-9)
    // 5,725 to 6,275: 6,300 is beyond the range.
    expect(rows.length).toBe(23)
  })

  it('are evenly spaced, the ends among them, where the prices have no step', () => {
    // Adjusted strikes (412.37): the prices are only evenly spaced.
    const prices = linspace(371.133, 453.607, 300)
    const rows = rowIndices(prices, ROWS)
    expect(rows.length).toBe(ROWS)
    expect(rows[0]).toBe(0)
    expect(rows.at(-1)).toBe(299)
  })

  it('have one for each strike, among the rows of the round step (decided 2026-12-16)', () => {
    // The butterfly over ±20 %: its whole profit lies between two rows of the round step.
    const strikes = [6000, 6005, 6010]
    const prices = answered(pricesOf(4800, 7200, 400), strikes)
    for (const [most, step] of [
      [ROWS, 150],
      [ROWS_MAXIMISED, 60],
    ]) {
      const rows = rowIndices(prices, most, strikes).map((i) => prices[i])
      expect(rows.length).toBeLessThanOrEqual(most)
      expect(rows).toEqual(expect.arrayContaining(strikes))
      const round = rows.filter((price) => !strikes.includes(price) || price % step === 0)
      for (let i = 1; i < round.length; i++) expect(round[i] - round[i - 1]).toBeCloseTo(step, 9)
    }
  })

  it('have none for a strike that the answer has no price for', () => {
    // The answer of a revision before: 6003 is not among its prices.
    const prices = answered(pricesOf(5700, 6300, 400), [5900])
    const rows = rowIndices(prices, ROWS, [5900, 6003]).map((i) => prices[i])
    expect(rows).toContain(5900)
    expect(rows.every((price) => price !== 6003)).toBe(true)
  })

  it('stay within their most with a strike for each of sixteen legs', () => {
    const strikes = Array.from({ length: 16 }, (_, i) => 5705 + 35 * i)
    const prices = answered(pricesOf(5700, 6300, 122), strikes)
    for (const most of [ROWS, ROWS_MAXIMISED]) {
      const rows = rowIndices(prices, most, strikes).map((i) => prices[i])
      expect(rows.length).toBeLessThanOrEqual(most)
      expect(rows).toEqual(expect.arrayContaining(strikes))
    }
  })

  it('are many at any range, price and count of legs: never a table of four', () => {
    for (const spot of [15, 25, 50, 412.37, 600, 6000, 21_000]) {
      for (const percent of [1, 2, 3, 5, 8, 12, 20, 30, 50, 75, 90]) {
        for (const asked of [122, 245, 400]) {
          const p = pricesOf(spot * (1 - percent / 100), spot * (1 + percent / 100), asked)
          const prices = answered(p, [])
          const rows = rowIndices(prices, ROWS)
          const what = `${spot} ±${percent} % at ${asked}: ${rows.length} rows of ${p.count}`
          expect(rows.length, what).toBeLessThanOrEqual(ROWS)
          expect(rows.length, what).toBeGreaterThanOrEqual(Math.min(p.count, 15))
        }
      }
    }
  })

  it('are every price where there are few, and one for one', () => {
    expect(rowIndices(linspace(100, 110, 5), ROWS)).toEqual([0, 1, 2, 3, 4])
    expect(rowIndices([100], ROWS)).toEqual([0])
    expect(rowIndices([], ROWS)).toEqual([])
  })
})

describe('the columns of the table', () => {
  it('are now, five between and the expiry, now selected at first', () => {
    expect(columnsOf(60, 0).map((c) => [c.index, c.kind, c.selected])).toEqual([
      [0, 'now', true],
      [10, 'between', false],
      [20, 'between', false],
      [30, 'between', false],
      [40, 'between', false],
      [50, 'between', false],
      [60, 'expiry', false],
    ])
  })

  it('take the selected date in the place of the nearest date between: no column moves', () => {
    // The owner, 2026-12-13: added among the dates it moved the columns after it, and a place of
    // its own was not wanted. The count and the keys of the places stay whatever the date.
    const keys = columnsOf(60, 0).map((c) => c.key)
    for (let shown = 0; shown <= 60; shown++) {
      const columns = columnsOf(60, shown)
      expect(columns.map((c) => c.key)).toEqual(keys)
      const selected = columns.filter((c) => c.selected)
      expect(selected.map((c) => c.index)).toEqual([shown])
      // In the order of the dates; now and the expiry stay.
      const indices = columns.map((c) => c.index)
      expect([...indices].sort((a, b) => a - b)).toEqual(indices)
      expect(indices[0]).toBe(0)
      expect(indices.at(-1)).toBe(60)
    }
    // 13 lies between 10 and 20, nearer 10: it takes 10's place.
    expect(columnsOf(60, 13).map((c) => c.index)).toEqual([0, 13, 20, 30, 40, 50, 60])
    // 17, nearer 20: 20's place. 3, beside now: 10's place, now stays.
    expect(columnsOf(60, 17).map((c) => c.index)).toEqual([0, 10, 17, 30, 40, 50, 60])
    expect(columnsOf(60, 3).map((c) => c.index)).toEqual([0, 3, 20, 30, 40, 50, 60])
    expect(columnsOf(60, 57).map((c) => c.index)).toEqual([0, 10, 20, 30, 40, 57, 60])
    // A date beyond the grid is its last.
    expect(columnsOf(60, 99).filter((c) => c.selected)).toMatchObject([{ index: 60 }])
  })

  it('are one where the grid has one date (stock alone)', () => {
    expect(columnsOf(0, 0)).toEqual([{ index: 0, key: '0', kind: 'now', selected: false }])
  })

  it('are now, one between and the expiry at the least, the selected date in the middle', () => {
    for (const shown of [1, 29, 31, 59]) {
      expect(columnsOf(60, shown, 3).map((c) => c.index)).toEqual([0, shown, 60])
    }
  })
})

describe('the texts and tints of the cells', () => {
  it('are whole dollars with a minus sign', () => {
    expect(cellText(1234.4)).toBe('1,234')
    expect(cellText(-7000)).toBe('−7,000')
    expect(cellText(-0.4)).toBe('0')
    // As the pointer window writes the same value (`dollars`).
    expect(cellText(-412.5)).toBe('−413')
    expect(cellText(412.5)).toBe('413')
    expect(cellText(Number.NaN)).toBe('—')
    expect(cellText(undefined)).toBe('—')
  })

  it('tint a profit or a loss by its size against the largest', () => {
    expect(tintOf(3000, 7000)).toBe('p3')
    expect(tintOf(-7000, 7000)).toBe('l5')
    expect(tintOf(-1, 7000)).toBe('l1')
    expect(tintOf(-0.5, 7000)).toBe('l1')
    expect(tintOf(0.4, 7000)).toBe('')
    expect(tintOf(5, 0)).toBe('')
    expect(tintOf(Number.NaN, 10)).toBe('')
  })

  it('say the move from the price of the answer', () => {
    expect(moveText(6150, 6000)).toBe('+2.5 %')
    expect(moveText(5850, 6000)).toBe('−2.5 %')
    expect(moveText(6000.01, 6000)).toBe('0.0 %')
    expect(moveText(6000, 0)).toBe('—')
  })
})

describe('the table of an answer', () => {
  // A long call of strike 100 at a cost of 2, three dates: now, between, expiry.
  const prices = linspace(90, 110, 21)
  const expiry = prices.map((p) => Math.max(0, p - 100) * 100 - 200)
  const between = expiry.map((v) => v + 50)
  const now = expiry.map((v) => v + 120)
  const answer = { prices, values: [now, between, expiry], spot: 101.2 }

  it('reads every row and column from the answer, high to low', () => {
    // Now, the date between and the expiry.
    const table = tableOf(answer, [0, 5, 10, 15, 20], columnsOf(2, 0))
    expect(table.rows.map((r) => r.priceText)).toEqual(['110', '105', '100', '95', '90'])
    expect(table.rows[0].cells.map((c) => c.text)).toEqual(['920', '850', '800'])
    expect(table.rows[4].cells.map((c) => c.text)).toEqual(['−80', '−150', '−200'])
    // The largest size is 920: the tints follow it.
    expect(table.rows[0].cells[0].tint).toBe('p5')
    expect(table.rows[4].cells[2].tint).toBe('l2')
  })

  it('marks the row nearest the price', () => {
    const table = tableOf(answer, [0, 5, 10, 15, 20], columnsOf(2, 0))
    expect(table.rows.filter((r) => r.nearest).map((r) => r.price)).toEqual([100])
    expect(table.rows.find((r) => r.nearest)?.move).toBe('−1.2 %')
  })

  it('marks the rows that are strikes with their legs', () => {
    const marks = [{ strike: 100, label: '100 +1C', call: 'long' as const, put: null }]
    const table = tableOf(answer, [0, 5, 10, 15, 20], columnsOf(2, 0), marks)
    expect(table.rows.map((r) => r.strike?.label ?? null)).toEqual([
      null,
      null,
      '100 +1C',
      null,
      null,
    ])
  })

  it('gives decimals to the prices only where a row needs them', () => {
    const table = tableOf(answer, [0, 1, 2], columnsOf(2, 0))
    expect(table.rows.map((r) => r.priceText)).toEqual(['92', '91', '90'])
    const half = tableOf({ ...answer, prices: prices.map((p) => p + 0.5) }, [0, 1], columnsOf(2, 0))
    expect(half.rows.map((r) => r.priceText)).toEqual(['91.50', '90.50'])
  })
})

// A cheap underlying (the owner's look of part B, 2026-12-13: a price of 15 to 50): the grid steps
// by a cent or a few, and the rows by a round step of it, written without a price rounded.
describe('the rows of a cheap underlying', () => {
  /** The rows of a grid asked from `low` to `high` with these strikes, as the panel asks it. */
  function rowsOf(low: number, high: number, strikes: number[], most = ROWS, asked = 400) {
    const p = pricesOf(low, high, asked)
    const prices = answered(p, strikes)
    const at = rowIndices(prices, most, strikes)
    const answer = { prices, values: [prices.map(() => 0)], spot: (low + high) / 2 }
    const table = tableOf(answer, at, columnsOf(0, 0))
    return {
      step: p.step,
      prices: at.map((i) => prices[i]),
      texts: table.rows.map((r) => r.priceText),
    }
  }

  it('a stock at 15: a grid of cents, rows of 0.15', () => {
    const { step, prices, texts } = rowsOf(13.5, 16.5, [14, 14.5, 15.5, 16])
    expect(step).toBe(0.01)
    expect(prices.length).toBeGreaterThanOrEqual(19)
    expect(prices.length).toBeLessThanOrEqual(ROWS)
    expect(prices[1] - prices[0]).toBeCloseTo(0.15, 9)
    expect(texts.at(-1)).toBe('13.50')
    expect(texts[0]).toBe('16.50')
  })

  it('a stock at 25: a grid of 0.025, rows of 0.25', () => {
    const { step, prices, texts } = rowsOf(22, 28, [23, 24, 26, 27])
    expect(step).toBe(0.025)
    expect(prices.length).toBe(25)
    expect(prices[1] - prices[0]).toBeCloseTo(0.25, 9)
    expect(texts.slice(-2)).toEqual(['22.25', '22.00'])
  })

  it('a stock at 50: a grid of 0.05, rows of 0.75', () => {
    const { step, prices } = rowsOf(42, 58, [45, 47.5, 52.5, 55])
    expect(step).toBe(0.05)
    expect(prices.length).toBeGreaterThanOrEqual(19)
    expect(prices.length).toBeLessThanOrEqual(ROWS)
    expect(prices[1] - prices[0]).toBeCloseTo(0.75, 9)
  })

  it('writes a row on an eighth with three decimals, not rounded', () => {
    // Eight legs ask at most 245 prices: 27 to 30 steps by 0.025, and 0.1 would give 31 rows, so
    // the rows step by 0.125.
    const { step, prices, texts } = rowsOf(27, 30, [27.5, 28.5, 29.5], ROWS, 245)
    expect(step).toBe(0.025)
    expect(prices[1] - prices[0]).toBeCloseTo(0.125, 9)
    expect(texts).toContain('27.125')
    expect(new Set(texts.map((t) => t.split('.')[1]?.length))).toEqual(new Set([3]))
  })

  it('takes the fewest decimals that write every price', () => {
    expect(priceDecimals([30, 31])).toBe(0)
    expect(priceDecimals([13.5, 13.65])).toBe(2)
    expect(priceDecimals([13.5, 14])).toBe(2)
    expect(priceDecimals([27.125, 27.25])).toBe(3)
  })
})

describe('the count of the date columns', () => {
  it('follows the width of the table', () => {
    // 740 px beside the price and the move, cells of "−7,000": 57.2 px a date, 12 dates.
    expect(columnCount(740, 6, 60)).toBe(12)
    // Narrow (the panel at 1024 by 600): 335 px, 5 dates.
    expect(columnCount(335, 6, 60)).toBe(5)
    // Very narrow: still now, one between and the expiry.
    expect(columnCount(100, 6, 60)).toBe(3)
    // Very wide: every date of the grid, no more.
    expect(columnCount(10_000, 6, 60)).toBe(61)
    // One date (stock alone).
    expect(columnCount(740, 6, 0)).toBe(1)
    // Longer figures: fewer columns.
    expect(columnCount(740, 10, 60)).toBeLessThan(columnCount(740, 6, 60))
  })

  it('spreads that many dates evenly from now to the expiry', () => {
    expect(columnsOf(60, 0, 11).map((c) => c.index)).toEqual([
      0, 6, 12, 18, 24, 30, 36, 42, 48, 54, 60,
    ])
    const selected = columnsOf(60, 3, 11)
    expect(selected).toHaveLength(11)
    expect(selected.filter((c) => c.selected).map((c) => c.index)).toEqual([3])
    expect(columnsOf(60, 0, 61)).toHaveLength(61)
  })

  it('counts the cells by the longest figure over every date', () => {
    const answer = {
      prices: [1, 2],
      values: [
        [-7000, 50],
        [12345, 0],
      ],
      spot: 1,
    }
    expect(longestCell(answer, [0, 1])).toBe('12,345'.length)
  })
})
