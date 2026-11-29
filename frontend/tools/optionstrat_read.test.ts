// What the comparison with OptionStrat knows of OptionStrat (tools/optionstrat_read.ts): its
// addresses, the summary of its builder as it read on 2026-11-29, and what agreeing means.
import { describe, expect, it } from 'vitest'
import {
  address,
  differences,
  figuresText,
  legsOf,
  readSummary,
  type Structure,
} from './optionstrat_read.ts'

const base = { underlying: 'SPY', expiration: '2026-12-18' }
const call = (quantity: number, strike: number, price: number) =>
  ({ quantity, price, right: 'call', strike }) as const
const put = (quantity: number, strike: number, price: number) =>
  ({ quantity, price, right: 'put', strike }) as const

const condor: Structure = {
  ...base,
  name: 'Iron condor',
  legs: [put(1, 700, 1.45), put(-1, 710, 2.35), call(-1, 770, 2.05), call(1, 780, 1.1)],
  max_profit: 185,
  max_loss: -815,
  profit_unlimited: false,
  loss_unlimited: false,
  breakevens: [708.15, 771.85],
}
const strangle: Structure = {
  ...base,
  name: 'Short strangle',
  legs: [put(-1, 710, 2.35), call(-1, 770, 2.05)],
  max_profit: 440,
  max_loss: null,
  profit_unlimited: false,
  loss_unlimited: true,
  breakevens: [705.6, 774.4],
}

// The text of the builder's page around its summary, as it read on 2026-11-29. The figures that
// come from quotes are made up here.
const page = (summary: string) => `Iron Condor\nSPY\n$1.00\nDelayed\n${summary}
UNREALIZED LOSS:\n-$1.00 (-1%)\nDELTA:\nΔ1.0\nNov\nDec\n$764\n4.8%\n-213\n-205`
const CONDOR = page(
  'NET CREDIT:\n$185\nMAX LOSS:\n$815\nMAX PROFIT:\n$185\nCHANCE OF PROFIT:\n--% \nBREAKEVENS:\nBetween $708.15 - $771.85',
)

describe('the address of a structure in the builder', () => {
  it('has every leg with its quantity and its typed entry price', () => {
    expect(address(condor)).toBe(
      'https://optionstrat.com/build/custom/SPY/.SPY261218P700@1.45,-.SPY261218P710@2.35,-.SPY261218C770@2.05,.SPY261218C780@1.1',
    )
    const lots: Structure = { ...condor, legs: [put(-2, 720, 4.1), put(2, 710, 2.35)] }
    expect(address(lots)).toMatch(/\/\.SPY261218P720x-2@4\.1,\.SPY261218P710x2@2\.35$/)
    const covered: Structure = {
      ...condor,
      legs: [{ quantity: 100, price: 741.37, right: null, strike: null }, call(-1, 760, 4.2)],
    }
    expect(address(covered)).toMatch(/\/SPYx100@741\.37,-\.SPY261218C760@4\.2$/)
  })

  it('names the same legs however the page writes them', () => {
    const asked =
      'https://optionstrat.com/build/custom/SPY/-.SPY261218P720x2@4.1,.SPY261218P710x2@2.35'
    const ended =
      'https://optionstrat.com/build/bull-put-spread/SPY/.SPY261218P710x2@2.35,.SPY261218P720x-2@4.10'
    expect(legsOf(asked)).toEqual(['.SPY261218P710 2 2.35', '.SPY261218P720 -2 4.1'])
    expect(legsOf(ended)).toEqual(legsOf(asked))
    expect(legsOf(address(condor))).toHaveLength(4)
    expect(legsOf('https://optionstrat.com/build/custom/SPY/SPYx100@741.37')).toEqual([
      'SPY 100 741.37',
    ])
  })

  it('tells a leg that the page changed or dropped', () => {
    const asked = legsOf(address(condor))
    const other = address(condor).replace('C780@1.1', 'C785@1.1')
    expect(legsOf(other)).not.toEqual(asked)
    expect(legsOf(address(condor).replace(',.SPY261218C780@1.1', ''))).not.toEqual(asked)
    expect(legsOf(address(condor).replace('@1.45', ''))).not.toEqual(asked) // its own price
    expect(legsOf('https://optionstrat.com/login')).toBeNull()
  })
})

describe('the summary of a builder page', () => {
  it('is read by its labels: the net, the loss as an amount, the profit, the breakevens', () => {
    expect(readSummary(CONDOR)).toEqual({
      net: { kind: 'credit', amount: 185 },
      maxProfit: 185,
      maxLoss: 815,
      breakevens: [708.15, 771.85],
    })
  })

  it('says unlimited for Infinite, reads thousands and cents, and one breakeven', () => {
    const text = page(
      'NET DEBIT:\n$1,250\nMAX LOSS:\n$73,717.50\nMAX PROFIT:\nInfinite\nCHANCE OF PROFIT:\n--% \nBREAKEVEN:\nAbove $752.50 (+3.3%)',
    )
    expect(readSummary(text)).toEqual({
      net: { kind: 'debit', amount: 1250 },
      maxProfit: 'unlimited',
      maxLoss: 73717.5,
      breakevens: [752.5],
    })
  })

  it('leaves out what comes from quotes, and a value may run over two lines', () => {
    const text = page(
      'NET CREDIT:\n$440\nEST. MARGIN:\n$9,999.99\nMAX LOSS:\nInfinite\nMAX PROFIT:\n$440\nCHANCE OF PROFIT:\n--% \nBREAKEVENS:\nBetween $705.60 -\n$774.40',
    )
    expect(readSummary(text)).toEqual({
      net: { kind: 'credit', amount: 440 },
      maxProfit: 440,
      maxLoss: 'unlimited',
      breakevens: [705.6, 774.4],
    })
  })

  it('is none when the page does not show the builder', () => {
    expect(readSummary('Log In\nStart Trial\nVerify you are human')).toBeNull()
    expect(readSummary(page('NET DEBIT:\n$1\nMAX LOSS:\n$1\nBREAKEVEN:\nAbove $1.00'))).toBeNull()
  })
})

describe('the comparison', () => {
  it('agrees when every figure is the same to the cent, a loss as an amount', () => {
    const summary = readSummary(CONDOR)
    expect(summary).not.toBeNull()
    if (summary) expect(differences(condor, summary)).toEqual([])
    expect(
      differences(strangle, {
        net: null,
        maxProfit: 440,
        maxLoss: 'unlimited',
        breakevens: [705.6, 774.4],
      }),
    ).toEqual([])
  })

  it('names each figure that differs, with both values', () => {
    const summary = { net: null, maxProfit: 185.01, maxLoss: 816, breakevens: [708.15, 771.86] }
    expect(differences(condor, summary)).toEqual([
      'maximum profit: the application 185.00, OptionStrat 185.01',
      'maximum loss: the application 815.00, OptionStrat 816.00',
      'breakevens: the application 708.15, 771.85, OptionStrat 708.15, 771.86',
    ])
  })

  it('does not take a number for unlimited, nor one breakeven for two', () => {
    const summary = { net: null, maxProfit: 440, maxLoss: 70560, breakevens: [705.6] }
    expect(differences(strangle, summary)).toEqual([
      'maximum loss: the application unlimited, OptionStrat 70560.00',
      'breakevens: the application 705.60, 774.40, OptionStrat 705.60',
    ])
  })

  it('writes a line of figures', () => {
    expect(figuresText(440, 'unlimited', [705.6, 774.4])).toBe(
      'maximum profit 440.00   maximum loss unlimited   breakevens 705.60, 774.40',
    )
  })
})
