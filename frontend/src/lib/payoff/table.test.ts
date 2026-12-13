// The payoff table (WP-1.7, part B; decision D7): its rows, columns, texts and tints.
import { describe, expect, it } from 'vitest'
import { pricesOf } from './sizes'
import {
  cellText,
  columnsOf,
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

describe('the rows of the table', () => {
  it('step by a multiple of the grid step, on round prices, within their most', () => {
    // SPX ±5 % about 6,000: a step of 2.5, 241 prices from 5,700 to 6,300.
    const p = pricesOf(5700, 6300, [5800, 5900, 6100, 6200], 400)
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

  it('are every price where there are few, and one for one', () => {
    expect(rowIndices(linspace(100, 110, 5), ROWS)).toEqual([0, 1, 2, 3, 4])
    expect(rowIndices([100], ROWS)).toEqual([0])
    expect(rowIndices([], ROWS)).toEqual([])
  })
})

describe('the columns of the table', () => {
  it('are now, five between and the expiry', () => {
    expect(columnsOf(60, 0).map((c) => [c.index, c.kind, c.selected])).toEqual([
      [0, 'now', false],
      [10, 'between', false],
      [20, 'between', false],
      [30, 'between', false],
      [40, 'between', false],
      [50, 'between', false],
      [60, 'expiry', false],
    ])
  })

  it('take the selected date as an eighth, in its order, where it is none of them', () => {
    const columns = columnsOf(60, 13)
    expect(columns.map((c) => c.index)).toEqual([0, 10, 13, 20, 30, 40, 50, 60])
    expect(columns.filter((c) => c.selected).map((c) => c.index)).toEqual([13])
    expect(columnsOf(60, 30).some((c) => c.selected)).toBe(false)
    // A date beyond the grid is its last.
    expect(columnsOf(60, 99).length).toBe(7)
  })

  it('are one where the grid has one date (stock alone)', () => {
    expect(columnsOf(0, 0)).toEqual([{ index: 0, kind: 'now', selected: false }])
  })
})

describe('the texts and tints of the cells', () => {
  it('are whole dollars with a minus sign', () => {
    expect(cellText(1234.4)).toBe('1,234')
    expect(cellText(-7000)).toBe('−7,000')
    expect(cellText(-0.4)).toBe('0')
    expect(cellText(Number.NaN)).toBe('—')
    expect(cellText(undefined)).toBe('—')
  })

  it('tint a profit or a loss by its size against the largest', () => {
    expect(tintOf(3000, 7000)).toBe('p3')
    expect(tintOf(-7000, 7000)).toBe('l5')
    expect(tintOf(-1, 7000)).toBe('l1')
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

  it('gives decimals to the prices only where a row needs them', () => {
    const table = tableOf(answer, [0, 1, 2], columnsOf(2, 0))
    expect(table.rows.map((r) => r.priceText)).toEqual(['92', '91', '90'])
    const half = tableOf({ ...answer, prices: prices.map((p) => p + 0.5) }, [0, 1], columnsOf(2, 0))
    expect(half.rows.map((r) => r.priceText)).toEqual(['91.50', '90.50'])
  })
})
