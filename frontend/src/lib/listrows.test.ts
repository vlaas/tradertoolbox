// The rows of a watchlist that is shown (WB-09; WP-1.8, part 4, P4 and P5): the list, its quotes and
// its metrics as the messages of `quotes` by a list's id build them, and the words of a row.
import { create } from '@bufbuild/protobuf'
import { describe, expect, it } from 'vitest'
import { NoteKind, type Quotes, QuotesSchema } from '../gen/s3t/wire/v1/channel_pb'
import {
  applyList,
  changeWords,
  cutTitle,
  earningsWords,
  EMPTY,
  type Metric,
  metricsSaid,
  type Missing,
  rankWords,
  unquotedWords,
  unreadWords,
} from './listrows'

const nan = Number.NaN
const ENTRIES = [
  { symbol: 'SPY', kind: 'equity' },
  { symbol: 'SPX', kind: 'index' },
  { symbol: '/ESH7', kind: 'future' },
  { symbol: 'AAPL', kind: 'equity' },
  { symbol: 'BTC/USD', kind: 'crypto' },
]
const QUOTED = ['SPY', 'SPX', 'AAPL']

function rows(symbols: string[], last: number[]) {
  const empty = () => Array<number>(symbols.length).fill(nan)
  return {
    symbol: symbols,
    bid: empty(),
    ask: empty(),
    bidSize: empty(),
    askSize: empty(),
    last,
    lastSize: empty(),
    dayVolume: empty(),
    prevClose: empty(),
    quoteReceivedUs: empty(),
    tradeReceivedUs: last.map(() => 1000),
  }
}

function metrics(symbols: string[], rank: number[], problem = '') {
  return {
    symbol: symbols,
    brokerIvRank: rank,
    brokerIvRankAtUs: rank.map((r) => (Number.isNaN(r) ? nan : 1_766_000_000_000_000)),
    earnings: symbols.map((s) => (s === 'AAPL' ? '2027-01-28' : '')),
    earningsTime: symbols.map((s) => (s === 'AAPL' ? 'after_close' : '')),
    problem,
  }
}

function snapshot(): Quotes {
  return create(QuotesSchema, {
    rows: rows(QUOTED, [600.5, 6000, 230]),
    notes: { note: [] },
    list: { id: 'a', name: 'Core', revision: 3, entry: ENTRIES },
    metrics: metrics(QUOTED, [31.4, nan, 112.5]),
  })
}

describe('the view of a list', () => {
  it('takes a snapshot: the list in its order, the quoted entries marked, their rows and metrics', () => {
    const view = applyList(EMPTY, snapshot(), true)
    expect([view.id, view.name, view.revision]).toEqual(['a', 'Core', 3])
    expect(view.entries.map((e) => [e.symbol, e.quoted])).toEqual([
      ['SPY', true],
      ['SPX', true],
      ['/ESH7', false],
      ['AAPL', true],
      ['BTC/USD', false],
    ])
    expect(view.quotes.symbols).toEqual(QUOTED)
    expect(view.quotes.rows.get('AAPL')?.last).toBe(230)
    expect(view.metrics.get('SPY')).toEqual({
      rank: 31.4,
      rankAtUs: 1_766_000_000_000_000,
      earnings: null,
      earningsTime: null,
      missing: '',
    })
    expect(view.metrics.get('SPX')?.rank).toBeNull()
    expect(view.metrics.get('SPX')?.rankAtUs).toBeNull()
    expect(view.metrics.get('AAPL')).toMatchObject({
      rank: 112.5,
      earnings: '2027-01-28',
      earningsTime: 'after_close',
    })
    expect(view.metrics.has('/ESH7')).toBe(false)
    expect(view.problem).toBeNull()
  })

  it('keeps the list and the metrics through a change of rows', () => {
    const first = applyList(EMPTY, snapshot(), true)
    const next = applyList(first, create(QuotesSchema, { rows: rows(['SPX'], [6001]) }), false)
    expect(next.quotes.rows.get('SPX')?.last).toBe(6001)
    expect(next.quotes.rows.get('SPY')?.last).toBe(600.5)
    expect(next.entries).toBe(first.entries)
    expect(next.metrics).toBe(first.metrics)
    expect(next.name).toBe('Core')
  })

  it('replaces the metrics when they were read again, and says why figures are missing', () => {
    const first = applyList(EMPTY, snapshot(), true)
    const missing = create(QuotesSchema, {
      metrics: metrics(QUOTED, [nan, nan, nan], 'the broker could not be asked'),
    })
    const next = applyList(first, missing, false)
    expect(next.metrics.get('SPY')?.rank).toBeNull()
    expect(next.problem).toBe('the broker could not be asked')
    expect(next.quotes.rows.get('SPY')?.last).toBe(600.5)
    const again = applyList(
      next,
      create(QuotesSchema, { metrics: metrics(QUOTED, [30, 1, 2]) }),
      false,
    )
    expect(again.problem).toBeNull()
    expect(again.metrics.get('SPY')?.rank).toBe(30)
  })

  it('takes a new snapshot whole: an edit of the list elsewhere', () => {
    const first = applyList(EMPTY, snapshot(), true)
    const edited = create(QuotesSchema, {
      rows: rows(['T'], [25]),
      notes: {
        note: [
          { symbol: 'BRK/B', kind: NoteKind.UNKNOWN, text: 'the broker does not know this symbol' },
        ],
      },
      list: {
        id: 'a',
        name: 'Core',
        revision: 4,
        entry: [
          { symbol: 'T', kind: 'equity' },
          { symbol: 'BRK/B', kind: 'equity' },
        ],
      },
      metrics: metrics(['T', 'BRK/B'], [5, nan]),
    })
    const next = applyList(first, edited, true)
    expect(next.revision).toBe(4)
    expect(next.entries.map((e) => e.symbol)).toEqual(['T', 'BRK/B'])
    expect(next.quotes.symbols).toEqual(['T'])
    expect(next.quotes.notes.map((n) => n.text)).toEqual(['the broker does not know this symbol'])
    expect([...next.metrics.keys()]).toEqual(['T', 'BRK/B'])
  })

  it('says of each row why it has no rank; a text it does not know, or none, says nothing', () => {
    const told = (missing: string[]) =>
      applyList(
        EMPTY,
        create(QuotesSchema, { metrics: { ...metrics(QUOTED, [nan, nan, nan]), missing } }),
        true,
      )
    const kinds = (missing: string[]) => [...told(missing).metrics.values()].map((m) => m.missing)
    expect(kinds(['unread', 'none', 'unstated'])).toEqual(['unread', 'none', 'unstated'])
    expect(kinds(['', 'later', 'none'])).toEqual(['', '', 'none'])
    // A backend of before 2026-12-23.
    expect(kinds([])).toEqual(['', '', ''])
    expect(() => told(['none'])).toThrow('columns of different lengths')
  })

  it('refuses metrics whose columns differ in length', () => {
    const bad = create(QuotesSchema, {
      metrics: { ...metrics(QUOTED, [1, 2, 3]), brokerIvRank: [1, 2] },
    })
    expect(() => applyList(EMPTY, bad, true)).toThrow('columns of different lengths')
  })
})

describe('the words of a row', () => {
  it('stand for the metrics that are not there, and leave the others to say what they lack', () => {
    expect(unreadWords('unread', 'SPY')).toEqual({
      short: '…',
      whole: "The broker's metrics of SPY were not read yet",
    })
    expect(unreadWords('none', 'SPY')).toEqual({
      short: '—',
      whole: 'The broker has no metrics of SPY',
    })
    expect(unreadWords('unstated', 'SPY')).toBeNull()
    expect(unreadWords('', 'SPY')).toBeNull()
  })

  it('say the metrics by the name of the row', () => {
    const metric = (missing: Missing): Metric => ({
      rank: null,
      rankAtUs: null,
      earnings: null,
      earningsTime: null,
      missing,
    })
    expect(metricsSaid(metric('unread'), '…', '…')).toBe(
      "the broker's metrics of it were not read yet",
    )
    expect(metricsSaid(metric('none'), '—', '—')).toBe('the broker has no metrics of it')
    expect(metricsSaid(metric('unstated'), '—', '2026-11-29 (9d)')).toBe(
      "no IV rank of the broker's, earnings 2026-11-29 (9d)",
    )
    expect(metricsSaid(undefined, '31', '—')).toBe("the broker's IV rank 31, no earnings date")
  })

  it('give a figure that is cut as a title, and one that fits none', () => {
    expect(cutTitle('9,999.99', 8)).toBeUndefined()
    expect(cutTitle('12,345.67', 8)).toBe('12,345.67')
  })

  it('writes the change against the previous close signed, in percent', () => {
    expect(changeWords(101, 100)).toBe('+1.00%')
    expect(changeWords(99.5, 100)).toBe('-0.50%')
    expect(changeWords(100, 100)).toBe('0.00%')
    expect(changeWords(null, 100)).toBe('—')
    expect(changeWords(100, null)).toBe('—')
    expect(changeWords(100, 0)).toBe('—')
  })

  it('writes the earnings date whole with the days to it from the market’s day, its time in the title', () => {
    expect(earningsWords('2026-11-29', 'after_close', '2026-11-20')).toEqual({
      short: '2026-11-29 (9d)',
      whole: 'Earnings 2026-11-29, after the close',
    })
    expect(earningsWords('2026-12-03', 'before_open', '2026-12-03')).toEqual({
      short: '2026-12-03 (0d)',
      whole: 'Earnings 2026-12-03, before the open',
    })
    // Over the turn of a year, and in winter time: calendar days.
    expect(earningsWords('2027-01-28', null, '2026-12-22').short).toBe('2027-01-28 (37d)')
    // The market's day not known yet: the date alone.
    expect(earningsWords('2026-12-03', null)).toEqual({
      short: '2026-12-03',
      whole: 'Earnings 2026-12-03',
    })
    expect(earningsWords(null, null, '2026-11-20').short).toBe('—')
  })

  it('names the rank as the broker’s, with its time in the zone shown; above 100 it is not cut', () => {
    // 2026-12-21 15:31 New York is 20:31 UTC.
    const at = Date.UTC(2026, 11, 21, 20, 31) * 1000
    expect(rankWords(31.44, at, 'SPX', 'America/New_York')).toEqual({
      short: '31',
      whole:
        "The broker's IV rank: 31.4, of 2026-12-21 15:31 ET. The application's own rank comes with R3.",
    })
    expect(rankWords(112.5, at, 'AAPL', 'America/New_York').short).toBe('113')
    expect(rankWords(31, null, 'SPX', 'America/New_York').whole).toBe(
      "The broker's IV rank: 31.0. The application's own rank comes with R3.",
    )
    expect(rankWords(undefined, undefined, 'T', 'America/New_York')).toEqual({
      short: '—',
      whole: 'The broker states no IV rank for T',
    })
  })

  it('says of an entry that is not quoted its kind, and that it is not shown yet', () => {
    expect(unquotedWords('future')).toBe('Future · not shown yet')
    expect(unquotedWords('crypto')).toBe('Crypto · not shown yet')
    expect(unquotedWords('unknown')).toBe('Unknown · not shown yet')
    expect(unquotedWords('')).toBe('Unknown · not shown yet')
  })
})
