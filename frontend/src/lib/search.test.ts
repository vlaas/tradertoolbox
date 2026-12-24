// The search of the symbol box (WB-09; WP-1.8, part 4, P1 and P2): what is asked while a person types,
// counted, and what a match says.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { CallFailed, type SymbolRecord, type SymbolSearchRecord } from './api'
import { described, type Found, kindWord, NOTHING, opens, PAUSE_MS, Search } from './search'

const record = (symbol: string, more: Partial<SymbolRecord> = {}): SymbolRecord => ({
  symbol,
  name: `${symbol} INC`,
  kind: 'equity',
  options: null,
  fund: null,
  lists: [],
  seen: false,
  ...more,
})

interface Asked {
  text: string
  broker: boolean
  signal: AbortSignal
  answer(record: SymbolSearchRecord): void
  fail(e: unknown): void
}

/** A backend that answers when the test says: each question is kept, in order. */
function backend() {
  const asked: Asked[] = []
  const ask = (text: string, broker: boolean, signal: AbortSignal) =>
    new Promise<SymbolSearchRecord>((resolve, reject) => {
      asked.push({ text, broker, signal, answer: resolve, fail: reject })
    })
  return { asked, ask }
}

const answer = (own: string[], broker: string[] | null = null, note: string | null = null) => ({
  own: own.map((s) => record(s)),
  broker: broker === null ? null : broker.map((s) => record(s)),
  broker_note: note,
})

let seen: Found[]
const last = () => seen[seen.length - 1]
const symbols = (rows: readonly SymbolRecord[]) => rows.map((r) => r.symbol)

beforeEach(() => {
  vi.useFakeTimers()
  seen = []
})

afterEach(() => {
  vi.useRealTimers()
})

function searching() {
  const { asked, ask } = backend()
  const search = new Search(ask, (found) => seen.push(found))
  return { asked, search }
}

describe('what is asked', () => {
  it('asks the own matches at once, and the broker only after the pause', async () => {
    const { asked, search } = searching()
    search.type('sp')
    expect(asked.map(({ text, broker }) => [text, broker])).toEqual([['sp', false]])
    expect(last().broker).toEqual({ state: 'waiting' })
    await vi.advanceTimersByTimeAsync(PAUSE_MS - 1)
    expect(asked).toHaveLength(1)
    await vi.advanceTimersByTimeAsync(1)
    expect(asked.map(({ text, broker }) => [text, broker])).toEqual([
      ['sp', false],
      ['sp', true],
    ])
  })

  it('asks the broker once for the last text of quick typing, and the own matches at every text', async () => {
    const { asked, search } = searching()
    for (const text of ['s', 'sp', 'spy']) {
      search.type(text)
      await vi.advanceTimersByTimeAsync(PAUSE_MS / 2)
    }
    await vi.advanceTimersByTimeAsync(PAUSE_MS)
    expect(asked.filter((a) => !a.broker).map((a) => a.text)).toEqual(['s', 'sp', 'spy'])
    expect(asked.filter((a) => a.broker).map((a) => a.text)).toEqual(['spy'])
  })

  it('ends what was asked for the text before', async () => {
    const { asked, search } = searching()
    search.type('s')
    await vi.advanceTimersByTimeAsync(PAUSE_MS)
    expect(asked.map((a) => a.signal.aborted)).toEqual([false, false])
    search.type('sp')
    expect(asked.map((a) => a.signal.aborted)).toEqual([true, true, false])
  })

  it('asks nothing for no text, nor for the same text again, and trims it', async () => {
    const { asked, search } = searching()
    search.type('  ')
    await vi.advanceTimersByTimeAsync(PAUSE_MS)
    expect(asked).toEqual([])
    expect(last()).toEqual(NOTHING)
    search.type(' spy ')
    search.type('spy')
    await vi.advanceTimersByTimeAsync(PAUSE_MS)
    expect(asked.map(({ text, broker }) => [text, broker])).toEqual([
      ['spy', false],
      ['spy', true],
    ])
  })

  it('asks for the symbols opened last without the broker', async () => {
    const { asked, search } = searching()
    search.recent()
    await vi.advanceTimersByTimeAsync(PAUSE_MS)
    expect(asked.map(({ text, broker }) => [text, broker])).toEqual([['', false]])
    asked[0].answer(answer(['SPX', 'AAPL']))
    await vi.advanceTimersByTimeAsync(0)
    expect(symbols(last().own)).toEqual(['SPX', 'AAPL'])
    expect(last().broker).toEqual({ state: 'none' })
  })

  it('asks nothing more once closed, and ends what was on its way', async () => {
    const { asked, search } = searching()
    search.type('sp')
    search.close()
    expect(asked[0].signal.aborted).toBe(true)
    await vi.advanceTimersByTimeAsync(PAUSE_MS * 2)
    search.type('spy')
    search.recent()
    expect(asked).toHaveLength(1)
  })
})

describe('what is shown', () => {
  it('shows the own matches, then the broker’s with the own ones of its answer', async () => {
    const { asked, search } = searching()
    search.type('sp')
    asked[0].answer(answer(['SPX']))
    await vi.advanceTimersByTimeAsync(0)
    expect(symbols(last().own)).toEqual(['SPX'])
    expect(last().ownText).toBe('sp')
    await vi.advanceTimersByTimeAsync(PAUSE_MS)
    asked[1].answer(answer(['SPX', 'SPY'], ['SPAB', 'SPB']))
    await vi.advanceTimersByTimeAsync(0)
    expect(symbols(last().own)).toEqual(['SPX', 'SPY'])
    expect(last().broker).toEqual({
      state: 'answered',
      matches: [record('SPAB'), record('SPB')],
    })
  })

  it('drops an answer to an older text, also one already on its way', async () => {
    const { asked, search } = searching()
    search.type('s')
    await vi.advanceTimersByTimeAsync(PAUSE_MS)
    search.type('sp')
    const before = seen.length
    // Both answers of "s" come after "sp" was typed: the abort came too late for them.
    asked[0].answer(answer(['S1']))
    asked[1].answer(answer(['S1'], ['S2']))
    await vi.advanceTimersByTimeAsync(0)
    expect(seen).toHaveLength(before)
    expect(last().text).toBe('sp')
    expect(last().broker).toEqual({ state: 'waiting' })
    asked[2].answer(answer(['SPX']))
    await vi.advanceTimersByTimeAsync(0)
    expect(symbols(last().own)).toEqual(['SPX'])
  })

  it('keeps the own matches of the text before until its next answer, and drops the broker’s at once', async () => {
    const { asked, search } = searching()
    search.type('sp')
    await vi.advanceTimersByTimeAsync(PAUSE_MS)
    asked[1].answer(answer(['SPX'], ['SPB']))
    await vi.advanceTimersByTimeAsync(0)
    search.type('spx')
    expect(symbols(last().own)).toEqual(['SPX'])
    expect(last().ownText).toBe('sp')
    expect(last().broker).toEqual({ state: 'waiting' })
  })

  it('says why the broker’s matches are missing: its note, or the call that failed', async () => {
    const { asked, search } = searching()
    search.type('sp')
    await vi.advanceTimersByTimeAsync(PAUSE_MS)
    asked[1].answer(answer(['SPX'], null, 'the broker could not be asked: its matches are missing'))
    await vi.advanceTimersByTimeAsync(0)
    expect(last().broker).toEqual({
      state: 'missing',
      note: 'The broker could not be asked: its matches are missing.',
    })
    search.type('spy')
    await vi.advanceTimersByTimeAsync(PAUSE_MS)
    asked[3].fail(new CallFailed(0, 'timeout', 'the backend did not answer in 20 s'))
    await vi.advanceTimersByTimeAsync(0)
    expect(last().broker).toEqual({
      state: 'missing',
      note: "The broker's matches are missing: the backend did not answer in 20 s.",
    })
  })

  it('says why the own matches are not of the text, and keeps the broker part waiting', async () => {
    const { asked, search } = searching()
    search.type('sp')
    asked[0].fail(new CallFailed(0, 'unreachable', 'the backend does not answer'))
    await vi.advanceTimersByTimeAsync(0)
    expect(last().ownNote).toBe('Your symbols could not be read: the backend does not answer.')
    expect(last().broker).toEqual({ state: 'waiting' })
  })

  it('says nothing of a question that was ended', async () => {
    const { asked, search } = searching()
    search.type('s')
    search.type('sp')
    const before = seen.length
    asked[0].fail(new CallFailed(0, 'ended', 'the page has left what it asked about'))
    await vi.advanceTimersByTimeAsync(0)
    expect(seen).toHaveLength(before)
  })
})

describe('what a match says', () => {
  it('opens a stock, an ETF or an index, and nothing else', () => {
    expect(['equity', 'index'].every((k) => opens(k as 'equity'))).toBe(true)
    for (const kind of ['future', 'option', 'crypto', 'unknown'] as const) {
      expect(opens(kind)).toBe(false)
    }
  })

  it('names its kind in one word, an ETF where the broker says it is a fund', () => {
    expect(kindWord('equity')).toBe('Stock')
    expect(kindWord('equity', true)).toBe('ETF')
    expect(kindWord('equity', false)).toBe('Stock')
    expect(kindWord('index')).toBe('Index')
    expect(kindWord('future')).toBe('Future')
    expect(kindWord('crypto')).toBe('Crypto')
  })

  it('stands beside the broker’s name, else the own lists it is in', () => {
    expect(described(record('SPY', { name: 'SPDR S&P 500' }))).toBe('SPDR S&P 500')
    expect(described(record('/ESH7', { name: '', lists: ['Core', 'Futures'] }))).toBe(
      'in Core, Futures',
    )
    expect(described(record('X', { name: '' }))).toBe('')
  })
})
