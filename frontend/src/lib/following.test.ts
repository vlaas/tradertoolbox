// What a window follows (API-07; decisions 5, 6 and 8 of 2026-12-19, and the plan of WP-1.8, part 3).
import { describe, expect, it } from 'vitest'
import {
  choiceFor,
  choiceOf,
  heldTicket,
  isLinked,
  notOpened,
  openingSymbol,
  symbolOf,
} from './following'
import { hashOf, paramsOf } from './route'

const told = (symbol: string, ticket = '') => ({ symbol, ticket })

describe('the next choice', () => {
  it('is another symbol, with a ticket or without one', () => {
    expect(choiceOf(told('SPX', 'a'), told('SPY'))).toBe('SPY')
    expect(choiceOf(told('SPX', 'a'), told('SPY', 'b'))).toBe('SPY')
    expect(choiceOf(told(''), told('SPY'))).toBe('SPY')
  })

  it('is another ticket of the same symbol too: a window may stand elsewhere by its address', () => {
    expect(choiceOf(told('SPX', 'a'), told('SPX', 'b'))).toBe('SPX')
    expect(choiceOf(told('SPX'), told('SPX', 'a'))).toBe('SPX')
  })

  it('is not what the topic tells first: the address wins at the opening', () => {
    expect(choiceOf(null, told('SPX', 'a'))).toBeNull()
  })

  it('is not a ticket that was deleted, nor a selection of nothing, nor the same one again', () => {
    expect(choiceOf(told('SPX', 'a'), told('SPX'))).toBeNull()
    expect(choiceOf(told('SPX', 'a'), told(''))).toBeNull()
    expect(choiceOf(told('SPX', 'a'), told('SPX', 'a'))).toBeNull()
  })
})

describe('an unlinked window (decided 2026-12-20, WP-1.8, part 3b, decision 1)', () => {
  it('takes no selection as a choice: neither another symbol nor another ticket of its own', () => {
    expect(choiceFor(false, told('SPX', 'a'), told('SPY'))).toBeNull()
    expect(choiceFor(false, told('SPX', 'a'), told('SPX', 'b'))).toBeNull()
    expect(choiceFor(true, told('SPX', 'a'), told('SPX', 'b'))).toBe('SPX')
  })

  it('holds the id of its ticket in its address, and a linked window none (UI-02)', () => {
    expect(heldTicket(false, 'a')).toBe('a')
    expect(heldTicket(false, null)).toBe('')
    expect(heldTicket(true, 'a')).toBe('')
  })
})

describe('a window without a symbol in its address', () => {
  it("takes the shared one, then the browser's last, then SPY", () => {
    expect(openingSymbol(told('SPX', 'a'), 'AAPL')).toBe('SPX')
    expect(openingSymbol(told(''), 'AAPL')).toBe('AAPL')
    expect(openingSymbol(told(''), null)).toBe('SPY')
  })
})

describe('the address', () => {
  it('says that a window is unlinked, and nothing where it is linked', () => {
    expect(isLinked({ symbol: 'SPX', link: 'off' })).toBe(false)
    expect(isLinked({ symbol: 'SPX' })).toBe(true)
    expect(isLinked({})).toBe(true)
  })

  it('carries a symbol with a slash whole', () => {
    for (const symbol of ['BRK/B', '/ES']) {
      const hash = hashOf('workbench', { symbol, link: 'off' })
      expect(hash).not.toContain(symbol)
      expect(paramsOf(hash)).toEqual({ symbol, link: 'off' })
    }
  })
})

it('a symbol that was typed is trimmed and in upper case, and otherwise as it is', () => {
  expect(symbolOf(' brk/b ')).toBe('BRK/B')
  expect(symbolOf(null)).toBe('')
})

it('a refusal names the symbol and says why', () => {
  expect(notOpened('NOPE', 'the broker knows no stock, ETF or index of this symbol')).toBe(
    'NOPE was not opened: the broker knows no stock, ETF or index of this symbol.',
  )
})
