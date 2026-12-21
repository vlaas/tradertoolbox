// What the ticket panel draws (WP-1.6; WB-05, WB-08, WB-12 to WB-15, UI-06, UI-07).
import { create } from '@bufbuild/protobuf'
import { describe, expect, it } from 'vitest'
import { ChainExpirationSchema, ChainHeadSchema } from '../../gen/s3t/wire/v1/chain_pb'
import {
  AssignmentSchema,
  AssignmentState,
  TicketLegSchema,
  TicketMarginSchema,
  TicketPayoffSchema,
  TicketRight,
  TicketSchema,
  TicketTotalsSchema,
} from '../../gen/s3t/wire/v1/ticket_pb'
import type { TicketBody, TicketLeg } from '../api'
import { fixed } from '../chain/figures'
import {
  assignmentOf,
  dollars,
  eventsOf,
  figure,
  firstExpiration,
  greeksOf,
  hasShares,
  heldLeg,
  legsShort,
  legsText,
  legWords,
  limitStep,
  moreText,
  priceOf,
  quantityWords,
  rowsOf,
  stepSide,
  totalsOf,
  typedLimit,
  unitsText,
  unitsTitle,
} from './panel'
import { keyOf } from './step'
import type { Held } from './working'

const DEC = 'SPXW:2026-12-31'
const DAY = '31 Dec'
const CALL: TicketLeg = {
  quantity: -1,
  held: false,
  out: false,
  expiration: DEC,
  strike: 6100,
  right: 'call',
}
const PUT: TicketLeg = {
  quantity: 1,
  held: false,
  out: false,
  expiration: DEC,
  strike: 5900,
  right: 'put',
}
const STOCK: TicketLeg = { quantity: 100, held: true, cost: 590, out: false }

const held = (legs: TicketLeg[], revision = 2, id = 'a'): Held => ({
  id,
  underlying: 'SPY',
  revision,
  body: { legs, basis: 'cost' },
})

const wireLeg = (leg: TicketLeg, mid: number) =>
  create(TicketLegSchema, {
    quantity: leg.quantity,
    held: leg.held,
    stock: leg.expiration === undefined,
    expiration: leg.expiration ?? '',
    strike: leg.strike ?? undefined,
    right:
      leg.right === 'call' ? TicketRight.CALL : leg.right === 'put' ? TicketRight.PUT : undefined,
    mid,
  })

describe('the rows', () => {
  it('are the legs of the record, each with the values of its evaluated leg', () => {
    const ticket = create(TicketSchema, {
      id: 'a',
      revision: 2,
      leg: [wireLeg(STOCK, 600), wireLeg(CALL, 12.5)],
    })
    const live = [
      { state: 'live' as const, estimated: false },
      { state: 'stale' as const, estimated: true },
    ]
    const rows = rowsOf(held([CALL, STOCK]), ticket, live)
    expect(rows.map((row) => row.id)).toEqual(['new|SPXW:2026-12-31|6100|call', 'held|stock'])
    expect(rows.map((row) => row.values?.mid)).toEqual([12.5, 600])
    expect(rows.map((row) => row.live?.state)).toEqual(['stale', 'live'])
  })

  it('of a leg that the evaluation does not have yet have no values', () => {
    // The record is ahead: a leg was added by a click, and the topic has not told it.
    const ticket = create(TicketSchema, { id: 'a', revision: 1, leg: [wireLeg(CALL, 12.5)] })
    const rows = rowsOf(held([CALL, PUT]), ticket, [{ state: 'live', estimated: false }])
    expect(rows.map((row) => row.values?.mid ?? null)).toEqual([12.5, null])
    expect(rows[1].live).toBeNull()
  })

  it('take no values of another ticket, and there are none without a record', () => {
    const other = create(TicketSchema, { id: 'b', leg: [wireLeg(CALL, 12.5)] })
    expect(rowsOf(held([CALL]), other, [])[0].values).toBeNull()
    expect(rowsOf(null, other, [])).toEqual([])
  })

  it('tell a held and a new leg of one contract apart', () => {
    const heldCall = { ...CALL, quantity: 2, held: true, cost: 10, out: false }
    const ticket = create(TicketSchema, {
      id: 'a',
      leg: [wireLeg(heldCall, 11), wireLeg(CALL, 12)],
    })
    const rows = rowsOf(held([CALL, heldCall]), ticket, [])
    expect(rows.map((row) => row.values?.mid)).toEqual([12, 11])
  })

  it('name what they are', () => {
    expect(legWords(keyOf(CALL))).toBe('the 6100 call of 2026-12-31')
    expect(legWords(keyOf(STOCK))).toBe('the held shares')
  })
})

describe('prices and figures', () => {
  it('a price per unit is its size and its side: credit above zero', () => {
    expect(priceOf(1.254)).toEqual({ text: '1.25', side: 'credit' })
    expect(priceOf(-0.5)).toEqual({ text: '0.50', side: 'debit' })
    expect(priceOf(0.001)).toEqual({ text: '0.00', side: null })
    expect(priceOf(undefined)).toEqual({ text: '—', side: null })
  })

  it('dollars are whole, grouped, with a minus sign', () => {
    expect(dollars(1234.4)).toBe('$1,234')
    expect(dollars(-412.6)).toBe('−$413')
    expect(dollars(-0.4)).toBe('$0')
    expect(dollars(undefined)).toBe('—')
  })

  it('a price on the half cent is rounded by its size, for a debit as for a credit', () => {
    // The review of 2026-12-14: a call quoted 1.06 at 1.07 was "1.06 db" in the ticket and
    // "1.07 db" in its row; 100 shares at 599.61 and 599.62 had the bid for their mid.
    for (const [bid, ask, shown] of [
      [1.06, 1.07, '1.07'],
      [599.61, 599.62, '599.62'],
      [2.14, 2.15, '2.15'],
      [1.13, 1.14, '1.14'],
      [1, 1.01, '1.01'],
    ] as const) {
      const mid = (bid + ask) / 2
      expect(priceOf(mid)).toEqual({ text: shown, side: 'credit' })
      expect(priceOf(-mid)).toEqual({ text: shown, side: 'debit' })
      // The row of the leg says the same.
      expect(fixed(mid, 2)).toBe(shown)
    }
  })

  it('half a dollar is rounded by its size, for a loss as for a profit', () => {
    expect(dollars(412.5)).toBe('$413')
    expect(dollars(-412.5)).toBe('−$413')
    const pnl = (x: number) =>
      totalsOf(create(TicketSchema, { totals: create(TicketTotalsSchema, { pnl: x }) })).pnl
    expect(pnl(-0.5)).toMatchObject({ text: '−$1', tone: 'loss' })
    expect(pnl(0.5)).toMatchObject({ text: '$1', tone: 'profit' })
    expect(pnl(-0.4)).toMatchObject({ text: '$0', tone: null })
  })

  it('a figure that rounds to nothing has no minus sign', () => {
    expect(figure(-0.001, 2)).toBe('0.00')
    expect(figure(-0.006, 2)).toBe('−0.01')
    expect(figure(undefined, 2)).toBe('—')
  })

  it('the units and the dollars of a point are said short, and in words in the title', () => {
    expect(unitsText(create(TicketTotalsSchema, { units: 2, per: 200 }))).toBe('2 units · ×200')
    expect(unitsText(create(TicketTotalsSchema, { units: 1, per: 100 }))).toBe('1 unit · ×100')
    expect(unitsText(create(TicketTotalsSchema, { units: 1, per: 1500 }))).toBe('1 unit · ×1,500')
    expect(unitsTitle(create(TicketTotalsSchema, { units: 1, per: 100 }))).toBe(
      '1 unit of the new legs · $100 a point of their prices',
    )
    expect(unitsText(undefined)).toBe('')
    expect(unitsTitle(undefined)).toBe('')
    // No new leg counts: the backend sends no units and no dollars of a point (WP-1.7R, part 1a),
    // and nothing is said of them; nothing on the page divides by `per`.
    const none = create(TicketTotalsSchema, { units: 0, per: 0 })
    expect([unitsText(none), unitsTitle(none)]).toEqual(['', ''])
  })

  it('the money row says unlimited by ∞ with its sign, model values and an estimate', () => {
    const ticket = create(TicketSchema, {
      payoff: create(TicketPayoffSchema, { maxLoss: -380, profitUnlimited: true, exact: false }),
      margin: create(TicketMarginSchema, {
        requirement: 1000,
        effect: 620,
        method: 'Reg-T estimate, tastytrade rules',
      }),
      totals: create(TicketTotalsSchema, { extrinsic: 45.2, pnl: -12.4 }),
    })
    const boxes = totalsOf(ticket)
    expect(boxes.profit).toMatchObject({ label: 'Max profit', text: '∞' })
    expect(boxes.profit.title).toContain('Maximum profit at the first expiry: unlimited')
    expect(boxes.loss).toMatchObject({ label: 'Max loss', text: '−$380' })
    expect(boxes.loss.title).toContain('values of the pricing model')
    expect(boxes.power).toMatchObject({ label: 'BPR', text: '$620' })
    expect(boxes.power.title).toContain('Buying power reduction. Reg-T estimate, tastytrade rules')
    expect(boxes.extrinsic).toMatchObject({ label: 'Ext', text: '$45' })
    expect(boxes.extrinsic.title).toMatch(/^Extrinsic value/)
    expect(boxes.pnl).toMatchObject({ label: 'P/L now', text: '−$12', tone: 'loss' })
    const loss = totalsOf(
      create(TicketSchema, { payoff: create(TicketPayoffSchema, { lossUnlimited: true }) }),
    )
    expect(loss.loss.text).toBe('−∞')
  })

  it('a ticket without a payoff or an estimate says so', () => {
    const ticket = create(TicketSchema, {
      margin: create(TicketMarginSchema, { note: 'no price of the underlying' }),
    })
    const boxes = totalsOf(ticket)
    expect(boxes.profit.text).toBe('—')
    expect(boxes.power).toMatchObject({
      text: '—',
      title: 'Buying power reduction: no price of the underlying',
    })
    expect(boxes.pnl).toMatchObject({ text: '—', tone: null })
  })

  it('the Greeks of the position have their signs, fixed decimals and their units in the title', () => {
    const boxes = greeksOf(
      create(TicketTotalsSchema, { delta: -3.456, gamma: 0.1, theta: 4, vega: -2 }),
    )
    expect(boxes.map((box) => box.label)).toEqual(['Δ', 'Γ', 'Θ', 'Vega'])
    expect(boxes.map((box) => box.text)).toEqual(['−3.5', '0.10', '4.00', '−2.00'])
    expect(boxes[2].title).toContain('dollars a calendar day')
    // Shares for a dollar, and no dollars (the review of 2026-12-14).
    expect(boxes[1].title).toBe(
      'Gamma of the position: the change of its delta, in shares, when the price moves by a dollar',
    )
  })
})

describe('the line under the legs (WP-1.7S, S3)', () => {
  it('says the legs out of view, short, and in words in its title', () => {
    expect(moreText(0, 0)).toEqual({ text: '', title: '' })
    expect(moreText(0, 2)).toEqual({
      text: '▼ 2 more',
      title: '2 more legs below: scroll the legs',
    })
    expect(moreText(1, 0)).toEqual({ text: '▲ 1 more', title: '1 more leg above: scroll the legs' })
    expect(moreText(1, 3).text).toBe('▲ 1 / ▼ 3 more')
    expect(moreText(1, 3).title).toBe('1 more leg above and 3 more legs below: scroll the legs')
  })

  it('stock is offered where the underlying has shares, and not on an index', () => {
    expect(hasShares('stock')).toBe(true)
    expect(hasShares('etf')).toBe(true)
    expect(hasShares('index')).toBe(false)
    // Not told yet: not offered until the chain's head says.
    expect(hasShares('')).toBe(false)
    expect(hasShares(undefined)).toBe(false)
  })
})

describe('the limit (WB-12; signed, decided 2026-11-28)', () => {
  it('takes the side typed with it, else the side of the mid', () => {
    expect(typedLimit('1.25', 1.3, false)).toEqual({ limit: 1.25 })
    expect(typedLimit('1.25', -1.3, false)).toEqual({ limit: -1.25 })
    expect(typedLimit('1.25 db', 1.3, false)).toEqual({ limit: -1.25 })
    expect(typedLimit('1.25cr', -1.3, false)).toEqual({ limit: 1.25 })
    expect(typedLimit('-1.25', 1.3, false)).toEqual({ limit: -1.25 })
    expect(typedLimit('−.5', 1.3, false)).toEqual({ limit: -0.5 })
    expect(typedLimit('1.256', 1.3, false)).toEqual({ limit: 1.26 })
  })

  it('empty follows the mid again', () => {
    expect(typedLimit('  ', 1.3, false)).toEqual({ limit: null })
  })

  it('asks for the side where the mid has none, or is of the ticket before the last edit', () => {
    expect(typedLimit('1.25', undefined, false)).toHaveProperty('error')
    expect(typedLimit('1.25', 0.001, false)).toHaveProperty('error')
    expect(typedLimit('1.25', 1.3, true)).toHaveProperty('error')
    expect(typedLimit('1.25 cr', undefined, true)).toEqual({ limit: 1.25 })
    expect(typedLimit('abc', 1.3, false)).toHaveProperty('error')
  })

  const body = (limit: number | null): TicketBody => ({ legs: [CALL], basis: 'cost', limit })

  it('a step is made from the limit the record has when its turn comes', () => {
    // Five quick clicks are five steps: each is made from the one before (the design check).
    let now = body(1.25)
    const up = limitStep(true, 1, 1.3)
    for (let i = 0; i < 5; i++) now = up(now)
    expect(now.limit).toBe(1.3)
    expect(limitStep(false, 1, 1.3)(body(1.25)).limit).toBe(1.24)
  })

  it('a step of a debit makes it larger on its side', () => {
    expect(limitStep(true, -1, -1.3)(body(-1.25)).limit).toBe(-1.26)
    expect(limitStep(false, -1, -1.3)(body(-1.25)).limit).toBe(-1.24)
  })

  it('a first step starts from the mid at the click, and the size stops at zero', () => {
    expect(limitStep(true, 1, 1.234)(body(null)).limit).toBe(1.24)
    expect(limitStep(false, -1, -0.004)(body(null)).limit).toBe(0)
    expect(limitStep(false, 1, 1.3)(body(0)).limit).toBe(0)
  })

  it('a first step is one cent from the price that the ticket shows', () => {
    for (const [bid, ask] of [
      [1.06, 1.07],
      [599.61, 599.62],
      [2.14, 2.15], // "one cent more" gave 2.15, the price that was shown
      [1.13, 1.14],
    ]) {
      for (const side of [1, -1] as const) {
        const mid = (side * (bid + ask)) / 2
        const shown = Number(priceOf(mid).text)
        const size = (up: boolean) =>
          fixed(Math.abs(limitStep(up, side, mid)(body(null)).limit ?? NaN), 2)
        expect(size(true)).toBe(fixed(shown + 0.01, 2))
        expect(size(false)).toBe(fixed(shown - 0.01, 2))
      }
    }
  })

  it('a step keeps the side of an entered limit, and takes the mid when there is none', () => {
    expect(stepSide(-1.25, 1.3)).toBe(-1)
    expect(stepSide(null, 1.3)).toBe(1)
    expect(stepSide(0, -1.3)).toBe(-1)
    expect(stepSide(null, undefined)).toBeNull()
    expect(stepSide(0, 0)).toBeNull()
  })
})

describe('the events of the expirations (WB-08)', () => {
  const head = create(ChainHeadSchema, {
    earnings: '2026-12-10',
    earningsTime: 'after_close',
    earningsEstimated: true,
  })
  const list = [
    create(ChainExpirationSchema, {
      key: DEC,
      earningsBefore: true,
      exDividend: ['2026-12-11', '2026-12-24'],
      exDividendProjected: [false, true],
    }),
    create(ChainExpirationSchema, { key: 'SPXW:2026-12-04' }),
  ]

  it('are the earnings and the ex-dividend dates before each expiration of the legs', () => {
    const events = eventsOf([CALL, PUT, STOCK], list, head)
    expect([...events.keys()]).toEqual([DEC])
    expect(events.get(DEC)).toEqual({
      key: DEC,
      earnings: '2026-12-10, after the close, estimated',
      exDividend: ['2026-12-11', '2026-12-24, projected'],
    })
  })

  it('are those of the legs that count', () => {
    // WP-1.6Z: a leg at zero or left out is in no figure of the ticket, and brings no event.
    expect(
      eventsOf(
        [
          { ...CALL, quantity: 0 },
          { ...PUT, out: true },
        ],
        list,
        head,
      ).size,
    ).toBe(0)
    expect([...eventsOf([{ ...CALL, quantity: 0 }, PUT], list, head).keys()]).toEqual([DEC])
  })

  it('are none for an expiration without them, or one that the chain does not list', () => {
    const near = { ...CALL, expiration: 'SPXW:2026-12-04' }
    const gone = { ...CALL, expiration: 'SPXW:2026-11-27' }
    const events = eventsOf([near, gone], list, head)
    expect(events.get('SPXW:2026-12-04')).toEqual({
      key: 'SPXW:2026-12-04',
      earnings: null,
      exDividend: [],
    })
    expect(events.has('SPXW:2026-11-27')).toBe(false)
  })
})

describe('the legs in short, for the menu of tickets (WP-1.8, part 3b)', () => {
  it('writes the legs that count by expiration, with their quantity, strike and right', () => {
    const later = { ...PUT, expiration: 'SPXW:2027-01-15', strike: 5850 }
    expect(legsShort([PUT, CALL])).toBe(`+1 5900 P −1 6100 C · ${DAY}`)
    expect(legsShort([PUT, later, CALL])).toBe(`+1 5900 P −1 6100 C · ${DAY}, +1 5850 P · 15 Jan`)
  })

  it('writes stock as shares, leaves out what does not count, and is empty without a leg', () => {
    expect(legsShort([STOCK, { ...PUT, quantity: 0 }, { ...CALL, out: true }])).toBe('+100 sh')
    expect(legsShort([{ ...CALL, strike: 6102.5 }, STOCK])).toBe(`−1 6102.5 C · ${DAY}, +100 sh`)
    expect(legsShort([])).toBe('')
  })
})

describe('the legs in words (WP-1.6Z)', () => {
  it('counts the legs that count, and says how many do not', () => {
    expect(legsText([])).toBe('')
    expect(legsText([CALL])).toBe('1 leg')
    expect(legsText([CALL, PUT, STOCK])).toBe('3 legs')
    expect(legsText([CALL, { ...PUT, quantity: 0 }, { ...STOCK, out: true }])).toBe(
      '1 leg, 2 not counted',
    )
    expect(legsText([{ ...CALL, quantity: 0 }])).toBe('0 legs, 1 not counted')
  })

  it('names a quantity with why it does not count', () => {
    expect(quantityWords(CALL)).toBe('−1')
    expect(quantityWords({ ...CALL, quantity: 0 })).toBe('0, not counted')
    expect(quantityWords({ ...PUT, out: true })).toBe('+1, left out')
    expect(quantityWords({ ...PUT, quantity: 0, out: true })).toBe('0, left out')
  })

  it('finds the first expiration of the legs that count', () => {
    const later = { ...CALL, expiration: 'SPX:2027-01-15' }
    expect(firstExpiration([later, CALL])).toBe(DEC)
    expect(firstExpiration([later, { ...CALL, quantity: 0 }, { ...PUT, out: true }])).toBe(
      'SPX:2027-01-15',
    )
    expect(firstExpiration([STOCK, { ...CALL, quantity: 0 }])).toBeNull()
  })
})

describe('a held position (WB-14)', () => {
  const draft = {
    kind: 'option' as const,
    quantity: '2',
    expiration: DEC,
    strike: '6100',
    right: 'call' as const,
    cost: '12.40',
  }

  it('is a held leg with its purchase price', () => {
    expect(heldLeg(draft)).toEqual({
      leg: {
        quantity: 2,
        held: true,
        cost: 12.4,
        out: false,
        expiration: DEC,
        strike: 6100,
        right: 'call',
      },
    })
    expect(heldLeg({ ...draft, kind: 'stock', quantity: '−150' })).toEqual({
      leg: { quantity: -150, held: true, cost: 12.4, out: false },
    })
  })

  it('refuses only what is no number; the rest is the backend to say', () => {
    expect(heldLeg({ ...draft, quantity: '' })).toHaveProperty('error')
    // The backend refused 1.5 in the words of its schema: "body.body.legs.4.quantity: Input should
    // be a valid integer" (the review of 2026-12-14).
    expect(heldLeg({ ...draft, quantity: '1.5' })).toEqual({
      error: '“1.5” is not a whole number: type 1, or −1 for short',
    })
    expect(heldLeg({ ...draft, kind: 'stock', quantity: 'many' })).toEqual({
      error: '“many” is not a whole number: type 100, or −100 for short',
    })
    expect(heldLeg({ ...draft, cost: 'x' })).toHaveProperty('error')
    expect(heldLeg({ ...draft, strike: '' })).toHaveProperty('error')
    expect(heldLeg({ ...draft, expiration: '' })).toHaveProperty('error')
    // A quantity of zero is a number: a held leg at zero, which the backend takes since
    // WP-1.6Z (until then it answered 422).
    expect(heldLeg({ ...draft, quantity: '0' })).toEqual({
      leg: expect.objectContaining({ quantity: 0 }),
    })
  })
})

describe('early assignment (PRB-06)', () => {
  it('is a state with the dollars at stake, never a percentage', () => {
    const line = assignmentOf(
      create(AssignmentSchema, {
        expiration: 'SPY:2026-12-18',
        strike: 590,
        right: TicketRight.CALL,
        contracts: 2,
        state: AssignmentState.WATCH,
        dollars: 90,
        extrinsic: 55.5,
        exDate: '2026-12-12',
      }),
    )
    expect(line).toEqual({
      what: '−2 590 call 2026-12-18',
      state: 'watch',
      level: 'watch',
      text: '$90 at stake · time value $56 · ex 2026-12-12',
    })
  })

  it('that cannot be judged says why', () => {
    const line = assignmentOf(
      create(AssignmentSchema, {
        expiration: 'SPY:2026-12-18',
        strike: 590,
        right: TicketRight.PUT,
        contracts: 1,
        reason: 'no price of the underlying',
      }),
    )
    expect(line).toMatchObject({
      state: 'not judged',
      level: null,
      text: 'no price of the underlying',
    })
  })
})
