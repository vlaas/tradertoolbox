// The Arrow table of an expiration (API-06; carried from WP-1.3R part 2: nothing in the app read
// it). The bytes here are written by the Arrow library's own writer in the shape of the backend's
// `arrow_stream`, with a value of its own in every column and every entry. The bytes that the
// backend's own builder writes are the fixture `chain_table` of the generator, read at the end
// (WP-1.5, part 2); the browser suite reads the route itself.
import { describe, expect, it } from 'vitest'
import { type Column, ipcStream } from '../../../e2e/arrowstream'
import fixture from '../../../../proto/fixtures/chain_table.json'
import { GreeksSource } from '../../gen/s3t/wire/v1/chain_pb'
import { readColumns } from '../arrow'
import { rowOf, rowsWithin, SIDE_NUMBERS, tableOf } from './table'

const nan = Number.NaN

const ARROW: Record<string, string> = {
  bidSize: 'bid_size',
  askSize: 'ask_size',
  quoteUs: 'quote_us',
  openInterest: 'open_interest',
  receivedUs: 'received_us',
}

/** Three strikes; the put at 600 is not listed, and the call at 605 has no bid. */
function columns(): Record<string, Column> {
  const out: Record<string, Column> = {
    strike: Float64Array.of(595, 600, 605),
    iv: Float64Array.of(0.157, 0.148, nan),
    iv_source: ['broker', 'own', 'none'],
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
  spot_received_us: '1795186799000000.0',
  most_windows: '6',
  most_strikes: '80',
  most_listed: '30',
  data_time_us: '1795186800000000.0',
  stale_after_s: '120.0',
  earnings: '2026-12-03',
  earnings_time: 'after_close',
  earnings_estimated: 'true',
  margin_views: '1.0',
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
  stops_trading_at_us: '1797627600000000.0',
  open_interest_day: '2026-11-20',
  open_interest_sweeping: 'true',
  open_interest_unsent: 'true',
  smile_at_us: '1795186790000000.0',
  smile_not_live: '2',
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
    // Whose IV the row's is, and when each side was received (WP-1.5R).
    expect([...rows.ivSource]).toEqual([GreeksSource.BROKER, GreeksSource.OWN, GreeksSource.NONE])
    expect(rows.call.receivedUs).toBeInstanceOf(Float64Array)
    expect(SIDE_NUMBERS).toContain('receivedUs')
  })

  it('reads every entry of the metadata', () => {
    const { head, expiration } = table()
    expect(head).toMatchObject({
      underlying: 'SPY',
      kind: 'etf',
      spot: 600.25,
      spotSource: 'quote',
      spotReceivedUs: 1795186799000000,
      mostWindows: 6,
      mostStrikes: 80,
      mostListed: 30,
      dataTimeUs: 1795186800000000,
      staleAfterS: 120,
      earnings: '2026-12-03',
      earningsTime: 'after_close',
      earningsEstimated: true,
      marginViews: 1,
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
      stopsTradingAtUs: 1797627600000000,
      openInterestDay: '2026-11-20',
      openInterestSweeping: true,
      openInterestUnsent: true,
      smileAtUs: 1795186790000000,
      smileNotLive: 2,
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
      stops_trading_at_us: '',
      open_interest_day: '',
      spot_received_us: '',
      smile_at_us: '',
    })
    expect(head.spotReceivedUs).toBeUndefined()
    expect(expiration.smileAtUs).toBeUndefined()
    expect(expiration.stopsTradingAtUs).toBeUndefined()
    expect(expiration.openInterestDay).toBe('')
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

describe("the table that the backend's builder wrote", () => {
  const bytes = Uint8Array.from(fixture.binary_hex.match(/../g) ?? [], (b) =>
    Number.parseInt(b, 16),
  )
  const columns = readColumns(bytes.buffer)

  it('has every column the backend says, with its values', () => {
    expect([...columns.names].sort()).toEqual(Object.keys(fixture.columns).sort())
    for (const [name, column] of Object.entries(fixture.columns)) {
      const stated = column.values as (number | string | boolean | null)[]
      if (column.type === 'float64') {
        const read = [...columns.numbers(name)].map((x) => (Number.isNaN(x) ? null : x))
        expect([name, read]).toEqual([name, stated])
      } else if (column.type === 'string') {
        expect([name, columns.texts(name)]).toEqual([name, stated])
      } else {
        expect([name, [...columns.flags(name)].map(Boolean)]).toEqual([name, stated])
      }
    }
  })

  it('has every entry of the metadata, and the app reads the table', () => {
    expect(Object.fromEntries(columns.metadata)).toEqual(fixture.metadata)
    const { head, expiration, rows } = tableOf(columns)
    expect(head.marginViews).toBe(1)
    expect(expiration.stopsTradingAtUs).toBe(Number(fixture.metadata.stops_trading_at_us))
    expect([expiration.openInterestDay, expiration.openInterestSweeping]).toEqual([
      '2026-11-20',
      true,
    ])
    // A side that is not listed, a quote that is stale, and each source.
    expect(rows.put.symbol[0]).toBe('')
    expect([...rows.call.stale]).toEqual([0, 1, 0])
    expect([...rows.call.source]).toEqual([
      GreeksSource.OWN,
      GreeksSource.BROKER,
      GreeksSource.NONE,
    ])
    expect(rows.call.bid[2]).toBeNaN()
    expect(rows.call.openInterest[0]).toBe(5100)
    // The receipts, the source of a row's IV, the bounds, the fit and the unsent sweep.
    expect([...rows.call.receivedUs].map((x) => (Number.isNaN(x) ? null : x))).toEqual(
      fixture.columns.call_received_us.values,
    )
    expect(rows.ivSource).toHaveLength(3)
    expect([head.mostWindows, head.mostStrikes, head.mostListed]).toEqual([
      Number(fixture.metadata.most_windows),
      Number(fixture.metadata.most_strikes),
      Number(fixture.metadata.most_listed),
    ])
    // The fixture's price has no receipt: an empty entry is a value that is not there.
    expect(fixture.metadata.spot_received_us).toBe('')
    expect(head.spotReceivedUs).toBeUndefined()
    expect(expiration.smileNotLive).toBe(Number(fixture.metadata.smile_not_live))
    expect(expiration.openInterestUnsent).toBe(fixture.metadata.open_interest_unsent === 'true')
  })
})
