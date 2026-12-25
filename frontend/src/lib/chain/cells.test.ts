// What is said of a row and of a fit beside their values: stale, not confirmed, the broker's.
import { describe, expect, it } from 'vitest'
import { GreeksSource } from '../../gen/s3t/wire/v1/chain_pb'
import {
  columnsOf,
  DEFAULT_WIDTHS,
  EXTRA,
  fitState,
  leastRowWidth,
  leastWidth,
  QUANTITY,
  rowMarks,
  sideMarks,
  templateOf,
  unconfirmedWords,
  widthsOf,
} from './cells'
import { blankRows } from './table'

/** Three strikes; the put of the last is not listed. Every listed side was received at 2000. */
function rows() {
  const made = blankRows(
    Float64Array.of(590, 600, 610),
    ['C590', 'C600', 'C610'],
    ['P590', 'P600', ''],
  )
  made.call.receivedUs.fill(2000)
  made.put.receivedUs.fill(2000)
  return made
}

describe('a side', () => {
  it('is not confirmed when it was received before the session of the stream began', () => {
    const made = rows()
    made.call.receivedUs[1] = 999
    expect(sideMarks(made, 'call', 1, 1000).unconfirmed).toBe(true)
    expect(sideMarks(made, 'call', 0, 1000).unconfirmed).toBe(false)
    // At the instant itself it is live (UI-05).
    made.call.receivedUs[1] = 1000
    expect(sideMarks(made, 'call', 1, 1000).unconfirmed).toBe(false)
  })

  it('has nothing to confirm without a receipt, or where no contract is listed', () => {
    const made = rows()
    made.call.receivedUs[0] = Number.NaN
    expect(sideMarks(made, 'call', 0, 1000).unconfirmed).toBe(false)
    made.put.receivedUs[2] = 5
    expect(sideMarks(made, 'put', 2, 1000)).toMatchObject({ listed: false, unconfirmed: false })
  })

  it('is not marked by itself while nothing of the chain is judged by its receipt', () => {
    const made = rows()
    made.call.receivedUs[1] = 999
    expect(sideMarks(made, 'call', 1, null).unconfirmed).toBe(false)
    expect(sideMarks(made, 'call', 1).unconfirmed).toBe(false)
  })
})

describe('a row', () => {
  it('names the side that is not confirmed, and the row when every side it has is', () => {
    const made = rows()
    expect(rowMarks(made, 0, 1000, 600)).toMatchObject({ unconfirmed: null, old: false })
    made.call.receivedUs[0] = 5
    expect(rowMarks(made, 0, 1000, 600)).toMatchObject({ unconfirmed: 'call', old: false })
    made.put.receivedUs[0] = 5
    expect(rowMarks(made, 0, 1000, 600)).toMatchObject({ unconfirmed: 'row', old: true })
    // A row with one side: that side is the row.
    made.call.receivedUs[2] = 5
    expect(rowMarks(made, 2, 1000, 600)).toMatchObject({ unconfirmed: 'row', old: true })
  })

  it('is muted as a whole when one side is stale and the other not confirmed', () => {
    const made = rows()
    made.call.stale[1] = 1
    made.put.receivedUs[1] = 5
    expect(rowMarks(made, 1, 1000, 600)).toMatchObject({
      stale: 'call',
      unconfirmed: 'put',
      old: true,
    })
  })

  it('mutes its IV with the side it is taken from: the call from the money up, else the put', () => {
    const made = rows()
    made.call.receivedUs.fill(5)
    expect(rowMarks(made, 0, 1000, 600).ivUnconfirmed).toBe(false) // 590: the put's
    expect(rowMarks(made, 1, 1000, 600).ivUnconfirmed).toBe(true) // at the money: the call's
    expect(rowMarks(made, 2, 1000, 600).ivUnconfirmed).toBe(true)
    // Without a money the backend takes the put.
    expect(rowMarks(made, 1, 1000, null).ivUnconfirmed).toBe(false)
  })

  it("says that its IV is the broker's", () => {
    const made = rows()
    made.ivSource[1] = GreeksSource.BROKER
    made.ivSource[2] = GreeksSource.OWN
    expect(rowMarks(made, 1, null, 600).ivBroker).toBe(true)
    expect(rowMarks(made, 2, null, 600).ivBroker).toBe(false)
    expect(rowMarks(made, 0, null, 600).ivBroker).toBe(false)
  })
})

describe('the fit of an expiration', () => {
  it('is none where the figures are of no fit', () => {
    expect(fitState({ smileNotLive: 0 }, 1000)).toBe('none')
  })

  it('is live when it is of this session and took no quote that was not live', () => {
    expect(fitState({ smileAtUs: 1000, smileNotLive: 0 }, 1000)).toBe('live')
    expect(fitState({ smileAtUs: 999, smileNotLive: 0 }, 1000)).toBe('old')
    expect(fitState({ smileAtUs: 2000, smileNotLive: 2 }, 1000)).toBe('unconfirmed')
    expect(fitState({ smileAtUs: 999, smileNotLive: 2 }, 1000)).toBe('old')
  })

  it('is not judged while nothing of the chain is', () => {
    expect(fitState({ smileAtUs: 999, smileNotLive: 2 }, null)).toBe('unjudged')
  })
})

describe('the words', () => {
  it('say since when a value is not confirmed', () => {
    expect(unconfirmedWords('10:31:07 ET')).toBe(
      'Not confirmed since the stream came back at 10:31:07 ET',
    )
  })
})

// WP-1.8R, session 3 (the review of 2026-12-23): in a column of 34 px "−1000" read "−100".
describe('the column of the quantity mark', () => {
  /** px, measured on 2026-12-25 in three engines: a character of a quantity at 9 px and 600. */
  const CHARACTER = 6.1
  /** px: the padding of the cell, the padding of the mark, the edge of the mark. */
  const AROUND = 4 + 4 + 2

  it('has room for the longest quantity that the backend takes, at 9 px', () => {
    expect(QUANTITY - AROUND).toBeGreaterThanOrEqual('−1000'.length * CHARACTER)
    const quantity = columnsOf(0).filter((column) => column.field === 'quantity')
    expect(quantity.map((column) => leastWidth(column, DEFAULT_WIDTHS))).toEqual([42, 42])
  })

  it('is fixed, on both sides of the strike, and counts in the least width of a row', () => {
    const columns = columnsOf(0)
    const widths = widthsOf(6500, 4)
    expect(
      templateOf(columns, widths)
        .split(' ')
        .filter((part) => part === '42px'),
    ).toHaveLength(2)
    const others = columns.filter((column) => column.field !== 'quantity')
    expect(leastRowWidth(columns, widths) - leastRowWidth(others, widths)).toBe(84)
  })

  it('leaves the four revealed columns their room at 1440 px, with strikes of four digits', () => {
    // Measured 2026-12-25: the workbench leaves the chain 1,040 px at the most there. The chain opens
    // at its least row width and 18 px (`Workbench.svelte`, `EDGE`); a revealed column is 60 px a side.
    const opens = leastRowWidth(columnsOf(0), widthsOf(6500, 4)) + 18
    expect(opens).toBe(558)
    expect(opens + 4 * 2 * EXTRA).toBeLessThanOrEqual(1040)
  })
})
