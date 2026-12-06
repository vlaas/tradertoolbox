// The figures and words of the chain: the first open expiration, the money, dates and numbers.
import { create, type MessageInitShape } from '@bufbuild/protobuf'
import { describe, expect, it } from 'vitest'
import { ChainExpirationSchema, ChainHeadSchema } from '../../gen/s3t/wire/v1/chain_pb'
import {
  cellText,
  columnsOf,
  DEFAULT_WIDTHS,
  EXTRA,
  leastRowWidth,
  templateOf,
  widthsOf,
} from './cells'
import {
  daysBetween,
  fixed,
  ivText,
  kindText,
  lastTrading,
  marketDate,
  moneyOf,
  moneyRow,
  nearestTarget,
  strikeText,
} from './figures'
import { blankSide, type Rows } from './table'

function expiration(init: MessageInitShape<typeof ChainExpirationSchema>) {
  return create(ChainExpirationSchema, { standard: true, settlement: 'pm', ...init })
}

describe('days and dates', () => {
  it('takes the New York date of an instant', () => {
    // 2026-11-21 03:30 UTC is still the evening of the 20th in New York.
    expect(marketDate(Date.UTC(2026, 10, 21, 3, 30) * 1000)).toBe('2026-11-20')
    expect(marketDate(Date.UTC(2026, 10, 21, 5, 30) * 1000)).toBe('2026-11-21')
  })

  it('counts calendar days, over a clock change and a year', () => {
    expect(daysBetween('2026-11-20', '2026-11-20')).toBe(0)
    expect(daysBetween('2026-10-30', '2026-11-02')).toBe(3)
    expect(daysBetween('2026-11-20', '2027-01-04')).toBe(45)
    expect(daysBetween('2026-11-20', '2026-11-19')).toBe(-1)
  })

  it('says where an expiration stands against its last trading instant', () => {
    // 16:00 New York on 2026-11-20, in winter time.
    const stops = Date.UTC(2026, 10, 20, 21, 0) * 1000
    const at = (hour: number, day = 20) => Date.UTC(2026, 10, day, hour, 0) * 1000
    expect(lastTrading(stops, at(15), '2026-11-20')).toBe('last day')
    expect(lastTrading(stops, at(21), '2026-11-20')).toBe('closed')
    expect(lastTrading(stops, at(22), '2026-11-20')).toBe('closed')
    expect(lastTrading(stops, at(15, 23), '2026-11-23')).toBe('closed')
    // The day before: the row says nothing.
    expect(lastTrading(stops, at(20, 19), '2026-11-19')).toBeNull()
    // Not read, or no time of the data.
    expect(lastTrading(undefined, at(15), '2026-11-20')).toBeNull()
    expect(lastTrading(stops, undefined, '2026-11-20')).toBeNull()
    expect(lastTrading(Number.NaN, at(15), '2026-11-20')).toBeNull()
  })

  it('names the kinds of an expiration', () => {
    expect(['regular', 'weekly', 'quarterly', 'end_of_month', 'other'].map(kindText)).toEqual([
      'M',
      'W',
      'Q',
      'EOM',
      '',
    ])
  })
})

describe('the expiration that opens first', () => {
  const today = '2026-11-20'

  it('is the nearest to 45 days', () => {
    const list = [
      expiration({ key: 'a', date: '2026-12-18' }), // 28
      expiration({ key: 'b', date: '2026-12-31' }), // 41
      expiration({ key: 'c', date: '2027-01-15' }), // 56
    ]
    expect(nearestTarget(list, today)).toBe('b')
    expect(nearestTarget([], today)).toBeNull()
  })

  it('is the earlier of two equally near, and the PM of an AM and a PM of one day', () => {
    const near = [
      expiration({ key: 'late', date: '2027-01-08' }), // 49
      expiration({ key: 'early', date: '2026-12-31' }), // 41
    ]
    expect(nearestTarget(near, today)).toBe('early')
    const day = [
      expiration({ key: 'am', date: '2027-01-04', settlement: 'am' }),
      expiration({ key: 'pm', date: '2027-01-04', settlement: 'pm' }),
    ]
    expect(nearestTarget(day, today)).toBe('pm')
    expect(nearestTarget([...day].reverse(), today)).toBe('pm')
  })

  it('is of a standard root, unless there is none', () => {
    const list = [
      expiration({ key: 'adjusted', date: '2027-01-04', standard: false }),
      expiration({ key: 'standard', date: '2026-12-18' }),
    ]
    expect(nearestTarget(list, today)).toBe('standard')
    expect(nearestTarget([list[0]], today)).toBe('adjusted')
  })
})

describe('the money', () => {
  const head = create(ChainHeadSchema, { spot: 600 })

  it('is the forward of the expiration, and the spot while it has none', () => {
    expect(moneyOf(expiration({ forward: 601.5 }), head)).toEqual({
      value: 601.5,
      source: 'forward',
    })
    expect(moneyOf(expiration({}), head)).toEqual({ value: 600, source: 'spot' })
    expect(moneyOf(expiration({ forward: Number.NaN }), head)).toEqual({
      value: 600,
      source: 'spot',
    })
    expect(moneyOf(expiration({}), create(ChainHeadSchema, {}))).toBeNull()
    expect(moneyOf(expiration({}), null)).toBeNull()
  })

  it('lies above the first strike at or above it', () => {
    const strike = Float64Array.of(590, 595, 600, 605)
    expect(moneyRow(strike, 597)).toBe(2)
    expect(moneyRow(strike, 600)).toBe(2)
    expect(moneyRow(strike, 600.01)).toBe(3)
    expect(moneyRow(strike, 100)).toBe(0)
    expect(moneyRow(strike, 9999)).toBe(4)
  })
})

describe('the numbers of the chain', () => {
  it('have fixed decimals, no grouping, and a dash for a missing one', () => {
    expect(fixed(1234.5, 2)).toBe('1234.50')
    expect(fixed(0, 2)).toBe('0.00')
    expect(fixed(-0.481, 2)).toBe('-0.48')
    expect(fixed(Number.NaN, 2)).toBe('—')
    expect(fixed(null, 2)).toBe('—')
    expect(ivText(0.1894)).toBe('18.9')
    expect(ivText(undefined)).toBe('—')
    expect(strikeText(600)).toBe('600')
    expect(strikeText(612.5)).toBe('612.5')
  })
})

describe('the columns of a strike row', () => {
  const ids = (extras: number) => columnsOf(extras).map((c) => c.id)

  it('are delta, bid and ask per side around the strike and its IV', () => {
    expect(ids(0)).toEqual([
      'call.delta',
      'call.bid',
      'call.ask',
      'call.quantity',
      'strike',
      'iv',
      'put.quantity',
      'put.bid',
      'put.ask',
      'put.delta',
    ])
  })

  it('reveal open interest, volume, theta and gamma, in that order, outwards on both sides', () => {
    expect(ids(1).at(0)).toBe('call.openInterest')
    expect(ids(1).at(-1)).toBe('put.openInterest')
    expect(ids(4).slice(0, 4)).toEqual([
      'call.gamma',
      'call.theta',
      'call.volume',
      'call.openInterest',
    ])
    expect(ids(4).slice(-4)).toEqual(['put.openInterest', 'put.volume', 'put.theta', 'put.gamma'])
    expect(ids(9)).toEqual(ids(4))
    expect(ids(-1)).toEqual(ids(0))
  })

  it('are as wide as the longest price and strike of the chain need', () => {
    expect(widthsOf(660, 5)).toEqual({ price: 6, strike: 5 })
    expect(widthsOf(7800, 4)).toEqual({ price: 7, strike: 4 })
    expect(widthsOf(25000.5, 7)).toEqual({ price: 8, strike: 7 })
    const narrow = leastRowWidth(columnsOf(0), DEFAULT_WIDTHS)
    expect(leastRowWidth(columnsOf(0), widthsOf(25000.5, 7))).toBeGreaterThan(narrow)
    expect(leastRowWidth(columnsOf(4), DEFAULT_WIDTHS)).toBe(narrow + 8 * EXTRA)
    const template = templateOf(columnsOf(0), DEFAULT_WIDTHS).split(' ').join('')
    expect(template).toContain('34px56px48px34px')
  })

  it('say a dash for a value that is not there, and nothing for a side that is not listed', () => {
    const rows: Rows = {
      strike: Float64Array.of(600, 612.5),
      iv: Float64Array.of(0.1894, Number.NaN),
      ivSource: new Uint8Array(2),
      call: blankSide(['C600', 'C612.5']),
      put: blankSide(['P600', '']),
    }
    rows.call.bid[0] = 0
    rows.call.ask[0] = 1234.5
    rows.call.delta[0] = 0.5234
    rows.call.gamma[0] = 0.00081
    rows.call.openInterest[0] = 123456
    rows.put.theta[0] = -1.853
    const text = (id: string, row: number) => {
      const column = columnsOf(4).find((c) => c.id === id)
      if (column === undefined) throw new Error(id)
      return cellText(column, rows, row)
    }
    expect(text('strike', 1)).toBe('612.5')
    expect(text('iv', 0)).toBe('18.9')
    expect(text('iv', 1)).toBe('—')
    expect(text('call.bid', 0)).toBe('0.00')
    expect(text('call.ask', 0)).toBe('1234.50')
    expect(text('call.delta', 0)).toBe('0.52')
    expect(text('call.gamma', 0)).toBe('0.0008')
    expect(text('call.openInterest', 0)).toBe('123,456')
    rows.call.volume[0] = 1234567
    expect(text('call.volume', 0)).toBe('1.23M')
    expect(text('put.theta', 0)).toBe('-1.85')
    expect(text('call.bid', 1)).toBe('—')
    expect(text('call.volume', 1)).toBe('—')
    expect(text('put.bid', 1)).toBe('')
    expect(text('put.quantity', 0)).toBe('')
  })
})
