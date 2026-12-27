// The quote of the workbench's symbol in the top line (WB-18; WP-1.8Q): its figures and what its titles
// say, from a row of the topic `quotes`, the kind of the symbol and the price of the chain.
import { describe, expect, it } from 'vitest'
import type { QuoteRow } from './quoterows'
import { receiptsOf, type Said, topQuote } from './topquote'

const ROW: QuoteRow = {
  symbol: 'AAPL',
  bid: 200.11,
  ask: 200.15,
  bidSize: 1,
  askSize: 2,
  last: 200.14,
  lastSize: 1,
  dayVolume: 100,
  prevClose: 199.3,
  quoteReceivedUs: 2000,
  tradeReceivedUs: 1000,
}
const SAID: Said = {
  symbol: 'AAPL',
  kind: 'stock',
  row: ROW,
  note: null,
  state: 'live',
  notLive: '',
  spot: 200.13,
  spotSource: 'quote',
}
const texts = (said: Said) => {
  const { last, change, bid, ask } = topQuote(said)
  return [last, change, bid, ask].map(({ text }) => text)
}

describe('the figures', () => {
  it('are those of the row, the change against the previous close', () => {
    expect(texts(SAID)).toEqual(['200.14', '+0.42%', '200.11', '200.15'])
  })

  it('are dashes without a row, and without a price', () => {
    expect(texts({ ...SAID, row: undefined, state: 'none' })).toEqual(['—', '—', '—', '—'])
    const some = { ...ROW, last: null, ask: null }
    expect(texts({ ...SAID, row: some })).toEqual(['—', '—', '200.11', '—'])
  })

  it('of an index are no bid and no ask, whatever its quote says', () => {
    const index = { ...SAID, symbol: 'SPX', kind: 'index', spotSource: 'trade' }
    expect(texts(index)).toEqual(['200.14', '+0.42%', '—', '—'])
    expect(topQuote(index).bid.title).toBe('SPX is an index: it has no bid and no ask')
    expect(topQuote(index).ask.title).toBe('SPX is an index: it has no bid and no ask')
  })
})

describe('what is judged live (UI-05)', () => {
  it('is the quote and the trade of a stock, and the trade alone of an index', () => {
    expect(receiptsOf(ROW, 'stock')).toEqual([2000, 1000])
    expect(receiptsOf(ROW, 'etf')).toEqual([2000, 1000])
    expect(receiptsOf(ROW, 'index')).toEqual([1000])
    expect(receiptsOf(undefined, 'stock')).toEqual([])
  })
})

describe('the title of Last', () => {
  const title = (change: Partial<Said>) => topQuote({ ...SAID, ...change }).last.title

  it('says what it is and what the chain computes with', () => {
    expect(title({})).toBe(
      'Last trade of AAPL, a stock. The chain computes with 200.13, the middle of bid and ask.',
    )
    expect(title({ symbol: 'SPY', kind: 'etf' })).toMatch(/^Last trade of SPY, an ETF\. /)
    expect(title({ symbol: 'SPX', kind: 'index', spotSource: 'trade' })).toBe(
      'Last trade of SPX, an index. The chain computes with it.',
    )
    // A stock without a quote that gives a middle: the chain takes its last trade.
    expect(title({ spotSource: 'trade' })).toBe(
      'Last trade of AAPL, a stock. The chain computes with it.',
    )
    expect(title({ spot: undefined, spotSource: 'none' })).toBe(
      'Last trade of AAPL, a stock. The chain has no price.',
    )
  })

  it('says why it is not live, in place of it', () => {
    expect(title({ state: 'stale', notLive: 'Not live: no stream' })).toBe('Not live: no stream')
  })

  it('says why there is no figure', () => {
    const none = { row: undefined, state: 'none' as const }
    expect(title(none)).toBe('No quote yet')
    expect(title({ ...none, note: 'the broker does not know this symbol' })).toBe(
      'No quote: the broker does not know this symbol',
    )
    // A symbol whose trade alone is missing.
    expect(title({ row: { ...ROW, last: null } })).toMatch(/^No last trade of AAPL yet\. /)
  })
})

describe('a figure longer than its place', () => {
  it('is whole in its title', () => {
    const row = { ...ROW, last: 750_000, prevClose: 600_000, bid: 749_999.5, ask: 1_750_000.5 }
    const quote = topQuote({ ...SAID, row })
    expect(quote.last.title).toMatch(/^750,000\.00\. Last trade of AAPL, a stock\. /)
    expect(quote.bid.title).toBe('749,999.50')
    expect(quote.ask.title).toBe('1,750,000.50')
    // Also where it is not live.
    const old = topQuote({ ...SAID, row, state: 'stale', notLive: 'Not live: no stream' })
    expect(old.last.title).toBe('750,000.00. Not live: no stream')
  })

  it('has no title of its own where it fits', () => {
    const fits = topQuote({ ...SAID, row: { ...ROW, bid: 25_004.28 } })
    expect(fits.bid.title).toBeUndefined()
    expect(fits.change.title).toBe('Against the previous close, 199.30')
  })
})
