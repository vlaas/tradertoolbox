// The Arrow table of an expiration (API-06; carried from WP-1.3R part 2: nothing in the app read
// it). The bytes here are written by the Arrow library's own writer in the shape of the backend's
// `arrow_stream`, with a value of its own in every column and every entry. That the app reads the
// bytes pyarrow writes is seen in the browser suite, on the route itself.
import { describe, expect, it } from 'vitest'
import { type Column, ipcStream } from '../../../e2e/arrowstream'
import { GreeksSource } from '../../gen/s3t/wire/v1/chain_pb'
import { readColumns } from '../arrow'
import { rowOf, rowsWithin, SIDE_NUMBERS, tableOf } from './table'

const nan = Number.NaN

const ARROW: Record<string, string> = {
  bidSize: 'bid_size',
  askSize: 'ask_size',
  quoteUs: 'quote_us',
  openInterest: 'open_interest',
}

/** Three strikes; the put at 600 is not listed, and the call at 605 has no bid. */
function columns(): Record<string, Column> {
  const out: Record<string, Column> = {
    strike: Float64Array.of(595, 600, 605),
    iv: Float64Array.of(0.157, 0.148, nan),
  }
  for (const [prefix, base] of [
    ['call', 1],
    ['put', 2],
  ] as const) {
    out[`${prefix}_symbol`] = prefix === 'call' ? ['C595', 'C600', 'C605'] : ['P595', '', 'P605']
    SIDE_NUMBERS.forEach((name, n) => {
      const at = base * 100 + n * 10
      out[`${prefix}_${ARROW[name] ?? name}`] = Float64Array.of(at + 0.1, at + 0.2, at + 0.3)
    })
    out[`${prefix}_stale`] = prefix === 'call' ? [false, true, false] : [true, false, false]
    out[`${prefix}_source`] =
      prefix === 'call' ? ['own', 'broker', 'none'] : ['broker', 'none', 'own']
  }
  ;(out.call_bid as Float64Array)[2] = nan
  return out
}

const META: Record<string, string> = {
  underlying: 'SPY',
  kind: 'etf',
  spot: '600.25',
  spot_source: 'quote',
  data_time_us: '1795186800000000.0',
  stale_after_s: '120.0',
  earnings: '2026-12-03',
  earnings_time: 'after_close',
  earnings_estimated: 'true',
  key: 'SPY:2026-12-18',
  root: 'SPY',
  date: '2026-12-18',
  settlement: 'pm',
  settles_at_us: '1797627600000000.0',
  expiration_kind: 'regular',
  multiplier: '100.0',
  standard: 'true',
  strikes: '3',
  forward: '601.5',
  forward_source: 'parity',
  atm_iv: '0.145',
  expected_move: '17.25',
  expected_move_method: 'straddle 0.6/0.3/0.1',
  broker_iv: '0.151',
  ex_dividend: '2026-12-04,2026-12-11',
  ex_dividend_projected: 'false,true',
  earnings_before: 'true',
  note: 'a note',
  smile_model: 'svi',
  smile_rmse: '0.0123',
  smile_loose: 'true',
  smile_at_limit: 'false',
  smile_note: 'a note of the smile',
}

function table(meta: Record<string, string> = META, cols = columns()) {
  return tableOf(readColumns(ipcStream(cols, meta)))
}

describe('the Arrow table of an expiration', () => {
  it('reads every column of both sides as an array of the three rows', () => {
    const { rows } = table()
    expect([...rows.strike]).toEqual([595, 600, 605])
    expect(rows.strike).toBeInstanceOf(Float64Array)
    expect(rows.iv[0]).toBe(0.157)
    expect(rows.iv[2]).toBeNaN()
    SIDE_NUMBERS.forEach((name, n) => {
      expect([name, rows.put[name][1]]).toEqual([name, 200 + n * 10 + 0.2])
      expect([name, rows.call[name].length]).toEqual([name, 3])
    })
    expect(rows.call.bid[0]).toBe(100.1)
    expect(rows.call.bid[2]).toBeNaN()
    expect(rows.call.symbol).toEqual(['C595', 'C600', 'C605'])
    expect(rows.put.symbol).toEqual(['P595', '', 'P605'])
    expect([...rows.call.stale]).toEqual([0, 1, 0])
    expect([...rows.put.stale]).toEqual([1, 0, 0])
    expect([...rows.call.source]).toEqual([
      GreeksSource.OWN,
      GreeksSource.BROKER,
      GreeksSource.NONE,
    ])
  })

  it('reads every entry of the metadata', () => {
    const { head, expiration } = table()
    expect(head).toMatchObject({
      underlying: 'SPY',
      kind: 'etf',
      spot: 600.25,
      spotSource: 'quote',
      dataTimeUs: 1795186800000000,
      staleAfterS: 120,
      earnings: '2026-12-03',
      earningsTime: 'after_close',
      earningsEstimated: true,
    })
    expect(expiration).toMatchObject({
      index: 0,
      key: 'SPY:2026-12-18',
      root: 'SPY',
      date: '2026-12-18',
      settlement: 'pm',
      settlesAtUs: 1797627600000000,
      kind: 'regular',
      multiplier: 100,
      standard: true,
      strikes: 3,
      forward: 601.5,
      forwardSource: 'parity',
      atmIv: 0.145,
      expectedMove: 17.25,
      expectedMoveMethod: 'straddle 0.6/0.3/0.1',
      brokerIv: 0.151,
      exDividend: ['2026-12-04', '2026-12-11'],
      exDividendProjected: [false, true],
      earningsBefore: true,
      note: 'a note',
      smileModel: 'svi',
      smileRmse: 0.0123,
      smileLoose: true,
      smileAtLimit: false,
      smileNote: 'a note of the smile',
    })
  })

  it('takes an empty text as a value that is not there', () => {
    const { head, expiration } = table({
      ...META,
      spot: '',
      earnings_estimated: '',
      settles_at_us: '',
      forward: '',
      atm_iv: '',
      expected_move: '',
      broker_iv: '',
      smile_rmse: '',
      ex_dividend: '',
      ex_dividend_projected: '',
    })
    expect(head.spot).toBeUndefined()
    expect(head.earningsEstimated).toBeUndefined()
    expect(expiration.settlesAtUs).toBeUndefined()
    expect(expiration.forward).toBeUndefined()
    expect(expiration.atmIv).toBeUndefined()
    expect(expiration.expectedMove).toBeUndefined()
    expect(expiration.brokerIv).toBeUndefined()
    expect(expiration.smileRmse).toBeUndefined()
    expect(expiration.exDividend).toEqual([])
    expect(expiration.exDividendProjected).toEqual([])
  })

  it('refuses a table without one of its entries or columns', () => {
    for (const name of Object.keys(META)) {
      const less = { ...META }
      delete less[name]
      expect(() => table(less), name).toThrow()
    }
    for (const name of Object.keys(columns())) {
      const less = columns()
      delete less[name]
      expect(() => table(META, less), name).toThrow(name)
    }
  })

  it('refuses what cannot be right', () => {
    expect(() => table({ ...META, strikes: '4' })).toThrow('says 4 strikes and has 3')
    expect(() => table({ ...META, multiplier: '' })).toThrow('multiplier')
    expect(() => table({ ...META, standard: 'yes' })).toThrow('no flag')
    expect(() => table({ ...META, spot: 'x' })).toThrow('no number')
    const falling = columns()
    falling.strike = Float64Array.of(595, 605, 600)
    expect(() => table(META, falling)).toThrow('do not rise')
    const unknown = columns()
    unknown.call_source = ['own', 'guess', 'none']
    expect(() => table(META, unknown)).toThrow('guess')
    const text = columns()
    text.call_bid = ['1', '2', '3']
    expect(() => table(META, text)).toThrow('call_bid')
    // Bytes that are no stream read as a table without columns: the first column is missed.
    expect(() => tableOf(readColumns(new Uint8Array([1, 2, 3])))).toThrow('strike')
  })

  it('finds the row of a strike and the rows of a range', () => {
    const strike = Float64Array.of(590, 595, 600, 602.5, 605)
    expect(rowOf(strike, 602.5)).toBe(3)
    expect(rowOf(strike, 590)).toBe(0)
    expect(rowOf(strike, 601)).toBe(-1)
    expect(rowsWithin(strike, 595, 602.5)).toEqual([1, 4])
    expect(rowsWithin(strike, 596, 599)).toEqual([2, 2])
    expect(rowsWithin(strike, 0, 1000)).toEqual([0, 5])
    expect(rowsWithin(strike, 605, 605)).toEqual([4, 5])
    expect(rowsWithin(strike, 700, 800)).toEqual([5, 5])
  })
})
