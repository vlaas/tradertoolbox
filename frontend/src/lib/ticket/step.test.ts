// What a click does to the legs of a ticket (WB-04; decided 2026-12-04, item 18), and which legs
// count (WP-1.6Z; decided 2026-12-09): a leg at zero stays in the record, a leg can be left out.
import { describe, expect, it } from 'vitest'
import type { TicketLeg } from '../api'
import {
  addLeg,
  type Contract,
  contractId,
  counts,
  keyOf,
  legCounts,
  legId,
  marksOf,
  notWhole,
  removeLeg,
  sameLegs,
  setCost,
  setOut,
  setQuantity,
  signed,
  step,
  stepLeg,
  stepOf,
  wholeNumber,
  without,
} from './step'

const CALL: Contract = { expiration: 'SPXW:2026-12-18', strike: 6000, right: 'call' }
const PUT: Contract = { expiration: 'SPXW:2026-12-18', strike: 6000, right: 'put' }
const LATER: Contract = { expiration: 'SPX:2027-01-15', strike: 6000, right: 'call' }

const leg = (contract: Contract, quantity: number, held = false, out = false): TicketLeg => ({
  ...contract,
  quantity,
  held,
  out,
  ...(held ? { cost: 12.5 } : {}),
})

describe('whether a leg counts', () => {
  it('is that it has a quantity and is not left out', () => {
    // The one place of the rule on the page; the backend has the same in `Leg.counts`.
    expect(counts(leg(CALL, 1))).toBe(true)
    expect(counts(leg(CALL, -3, true))).toBe(true)
    expect(counts(leg(CALL, 0))).toBe(false)
    expect(counts(leg(CALL, 2, false, true))).toBe(false)
    expect(counts(leg(CALL, 0, true, true))).toBe(false)
    const stock: TicketLeg = { quantity: -100, held: false, out: false }
    expect(counts(stock)).toBe(true)
    // A leg of the wire has the same two fields; one that states no flag is not left out.
    expect(counts({ quantity: 1 })).toBe(true)
  })
})

describe('a step', () => {
  it('makes the new leg of a contract that has none, after the others', () => {
    expect(step([], CALL, -1)).toEqual([leg(CALL, -1)])
    expect(step([leg(PUT, 2)], CALL, 1)).toEqual([leg(PUT, 2), leg(CALL, 1)])
  })

  it('adds to the leg of the contract and keeps its place', () => {
    const legs = [leg(CALL, 1), leg(PUT, -2)]
    expect(step(legs, CALL, 1)).toEqual([leg(CALL, 2), leg(PUT, -2)])
    expect(step(legs, PUT, -1)).toEqual([leg(CALL, 1), leg(PUT, -3)])
    expect(legs).toEqual([leg(CALL, 1), leg(PUT, -2)])
  })

  it('keeps a leg that reaches zero, in its place', () => {
    // Until WP-1.6Z a leg at zero was removed: the record held none (422).
    expect(step([leg(CALL, 1), leg(PUT, -2)], CALL, -1)).toEqual([leg(CALL, 0), leg(PUT, -2)])
    expect(step([leg(CALL, -1)], CALL, 1)).toEqual([leg(CALL, 0)])
  })

  it('goes through zero where it stands: a bought leg that is sold twice is at zero, then sold', () => {
    const once = step([leg(CALL, 1), leg(PUT, 2)], CALL, -1)
    expect(once).toEqual([leg(CALL, 0), leg(PUT, 2)])
    expect(step(once, CALL, -1)).toEqual([leg(CALL, -1), leg(PUT, 2)])
  })

  it('changes the quantity of a leg that is left out, and leaves it out', () => {
    // The flag is changed by its control alone: a click in the chain steps, as on any leg.
    const out = leg(CALL, 2, false, true)
    expect(step([out], CALL, 1)).toEqual([leg(CALL, 3, false, true)])
    expect(step([out], CALL, -2)).toEqual([leg(CALL, 0, false, true)])
    expect(step([leg(CALL, 0, false, true)], CALL, -1)).toEqual([leg(CALL, -1, false, true)])
  })

  it('makes no leg of nothing', () => {
    expect(step([], CALL, 0)).toEqual([])
  })

  it('tells contracts apart by expiration, strike and right', () => {
    const legs = [leg(CALL, 1)]
    expect(step(legs, PUT, 1)).toHaveLength(2)
    expect(step(legs, LATER, 1)).toHaveLength(2)
    expect(step(legs, { ...CALL, strike: 6005 }, 1)).toHaveLength(2)
  })

  it('leaves a held leg alone and makes the new leg beside it', () => {
    const held = leg(CALL, 3, true)
    expect(step([held], CALL, -1)).toEqual([held, leg(CALL, -1)])
    expect(step([held, leg(CALL, -1)], CALL, 1)).toEqual([held, leg(CALL, 0)])
  })

  it('leaves stock alone', () => {
    const stock: TicketLeg = { quantity: 100, held: false, out: false }
    expect(step([stock], CALL, 1)).toEqual([stock, leg(CALL, 1)])
  })
})

describe('a removal', () => {
  it('takes the new leg of the contract and no other', () => {
    const held = leg(CALL, 3, true)
    expect(without([held, leg(CALL, -2), leg(PUT, 1)], CALL)).toEqual([held, leg(PUT, 1)])
    expect(without([leg(PUT, 1)], CALL)).toEqual([leg(PUT, 1)])
  })

  it('is what takes a leg at zero or a leg left out away for good', () => {
    expect(without([leg(CALL, 0), leg(PUT, 1)], CALL)).toEqual([leg(PUT, 1)])
    expect(without([leg(CALL, 2, false, true)], CALL)).toEqual([])
  })
})

// The ticket panel's steps (WP-1.6): a leg by its key, stock and held legs too.
describe('a step of one leg', () => {
  const STOCK: TicketLeg = { quantity: 100, held: false, out: false }
  const HELD_STOCK: TicketLeg = { quantity: 150, held: true, cost: 190, out: false }

  it('keys a leg by held or new, and by its contract or stock', () => {
    expect(legId(keyOf(leg(CALL, -1)))).toBe('new|SPXW:2026-12-18|6000|call')
    expect(legId(keyOf(leg(CALL, 2, true)))).toBe('held|SPXW:2026-12-18|6000|call')
    expect(legId(keyOf(STOCK))).toBe('new|stock')
    expect(legId(keyOf(HELD_STOCK))).toBe('held|stock')
    expect(stepOf(keyOf(STOCK))).toBe(100)
    expect(stepOf(keyOf(leg(CALL, 1)))).toBe(1)
  })

  it('of a new option is the step of a click', () => {
    const legs = [leg(CALL, 3, true), leg(CALL, -1)]
    expect(stepLeg(legs, keyOf(leg(CALL, -1)), 1)).toEqual([leg(CALL, 3, true), leg(CALL, 0)])
    expect(stepLeg([], keyOf(leg(PUT, 1)), -1)).toEqual([leg(PUT, -1)])
  })

  it('of new stock goes by shares, stays at zero, and is made where there is none', () => {
    const key = keyOf(STOCK)
    expect(stepLeg([STOCK], key, 100)).toEqual([{ quantity: 200, held: false, out: false }])
    expect(stepLeg([STOCK, leg(PUT, 1)], key, -100)).toEqual([
      { quantity: 0, held: false, out: false },
      leg(PUT, 1),
    ])
    expect(stepLeg([leg(CALL, -1)], key, 100)).toEqual([leg(CALL, -1), STOCK])
    // Held stock beside it is another leg.
    expect(stepLeg([HELD_STOCK], key, -100)).toEqual([
      HELD_STOCK,
      { quantity: -100, held: false, out: false },
    ])
  })

  it('of a held leg changes its quantity and keeps its purchase price', () => {
    const key = keyOf(HELD_STOCK)
    expect(stepLeg([HELD_STOCK], key, 100)).toEqual([{ ...HELD_STOCK, quantity: 250 }])
    expect(stepLeg([HELD_STOCK], key, -100)).toEqual([{ ...HELD_STOCK, quantity: 50 }])
  })

  it('of a held leg keeps it at zero with its purchase price, turns its side, and makes none', () => {
    // The owner, 2026-12-07: a position can turn short. At zero the leg stays where it stands
    // (WP-1.6Z): until then the page kept its place and its price while its control was open.
    const key = keyOf(HELD_STOCK)
    expect(stepLeg([{ ...HELD_STOCK, quantity: 50 }], key, -100)).toEqual([
      { ...HELD_STOCK, quantity: -50 },
    ])
    const held = leg(CALL, 1, true)
    const at_zero = stepLeg([leg(PUT, 2), held, STOCK], keyOf(held), -1)
    expect(at_zero).toEqual([leg(PUT, 2), leg(CALL, 0, true), STOCK])
    expect(stepLeg(at_zero, keyOf(held), -1)).toEqual([leg(PUT, 2), leg(CALL, -1, true), STOCK])
    // A held leg is not made without its purchase price.
    expect(stepLeg([leg(PUT, 2)], key, 100)).toEqual([leg(PUT, 2)])
  })

  it('makes no leg at zero of nothing', () => {
    expect(stepLeg([leg(PUT, 2)], keyOf(STOCK), 0)).toEqual([leg(PUT, 2)])
    expect(setQuantity([leg(PUT, 2)], keyOf(STOCK), 0)).toEqual([leg(PUT, 2)])
  })

  it('sets a typed quantity, keeps the leg at zero, and changes a purchase price', () => {
    const key = keyOf(STOCK)
    expect(setQuantity([STOCK], key, -150)).toEqual([{ quantity: -150, held: false, out: false }])
    expect(setQuantity([STOCK], key, 0)).toEqual([{ quantity: 0, held: false, out: false }])
    expect(setQuantity([], key, 30)).toEqual([{ quantity: 30, held: false, out: false }])
    expect(setCost([HELD_STOCK, STOCK], keyOf(HELD_STOCK), 575.5)).toEqual([
      { ...HELD_STOCK, cost: 575.5 },
      STOCK,
    ])
  })

  it('leaves one leg out and takes it back in, and changes nothing else of it', () => {
    const legs = [leg(CALL, 3, true), leg(CALL, -1), STOCK]
    const out = setOut(legs, keyOf(leg(CALL, -1)), true)
    expect(out).toEqual([leg(CALL, 3, true), leg(CALL, -1, false, true), STOCK])
    expect(setOut(out, keyOf(leg(CALL, -1)), false)).toEqual(legs)
    expect(setOut(legs, keyOf(HELD_STOCK), true)).toEqual(legs) // no such leg: nothing
    expect(setOut(legs, keyOf(STOCK), true)[2]).toEqual({ ...STOCK, out: true })
    expect(setOut(legs, keyOf(leg(CALL, 3, true)), true)[0]).toEqual(leg(CALL, 3, true, true))
  })

  it('removes one leg and no other, and adds one last', () => {
    const legs = [leg(CALL, 3, true), leg(CALL, -1), STOCK]
    expect(removeLeg(legs, keyOf(leg(CALL, 3, true)))).toEqual([leg(CALL, -1), STOCK])
    expect(removeLeg(legs, keyOf(STOCK))).toEqual([leg(CALL, 3, true), leg(CALL, -1)])
    expect(addLeg(legs, HELD_STOCK)).toEqual([...legs, HELD_STOCK])
  })
})

describe('the marks', () => {
  it('are the quantities of the new and of the held legs of each contract', () => {
    const marks = marksOf([
      leg(CALL, 3, true),
      leg(CALL, -1),
      leg(PUT, 2),
      { quantity: 100, held: false, out: false },
    ])
    expect(marks.get(contractId(CALL.expiration, 6000, 'call'))).toEqual({
      fresh: -1,
      held: 3,
      freshCounts: true,
      heldCounts: true,
      freshOut: false,
    })
    expect(marks.get(contractId(PUT.expiration, 6000, 'put'))).toEqual({
      fresh: 2,
      held: null,
      freshCounts: true,
      heldCounts: false,
      freshOut: false,
    })
    expect(marks.size).toBe(2)
  })

  it('tell a leg at zero from no leg, and say whether a leg counts', () => {
    const marks = marksOf([leg(CALL, 0), leg(PUT, 2, false, true), leg(LATER, 0, true, true)])
    expect(marks.get(contractId(CALL.expiration, 6000, 'call'))).toEqual({
      fresh: 0,
      held: null,
      freshCounts: false,
      heldCounts: false,
      freshOut: false,
    })
    expect(marks.get(contractId(PUT.expiration, 6000, 'put'))).toEqual({
      fresh: 2,
      held: null,
      freshCounts: false,
      heldCounts: false,
      freshOut: true,
    })
    expect(marks.get(contractId(LATER.expiration, 6000, 'call'))).toEqual({
      fresh: null,
      held: 0,
      freshCounts: false,
      heldCounts: false,
      freshOut: false,
    })
  })

  it('count the option legs of each expiration that count', () => {
    const found = legCounts([
      leg(CALL, 3, true),
      leg(CALL, -1),
      leg(PUT, 0),
      leg(PUT, 2, true, true),
      leg(LATER, 1),
      { quantity: 100, held: false, out: false },
    ])
    expect([...found]).toEqual([
      ['SPXW:2026-12-18', 2],
      ['SPX:2027-01-15', 1],
    ])
    // An expiration that only such legs are in has no count.
    expect(legCounts([leg(LATER, 0), leg(CALL, 1)]).has(LATER.expiration)).toBe(false)
  })

  it('are written with their sign, and zero without one', () => {
    expect(signed(1)).toBe('+1')
    expect(signed(-2)).toBe('−2')
    expect(signed(0)).toBe('0')
  })
})

describe('a typed quantity (WP-1.7R, part 3b)', () => {
  it('is a whole number with a sign or without one', () => {
    for (const [text, value] of [
      ['100', 100],
      [' +100 ', 100],
      ['-250', -250],
      ['−250', -250],
      ['0', 0],
      // Too many is the backend's to say, in plain words.
      ['99999999999999999', 1e17],
    ] as const) {
      expect(wholeNumber(text)).toBe(value)
    }
    for (const text of ['', ' ', '12.5', '1e3', '1,000', '0x10', 'many', '--1', '9'.repeat(22)]) {
      expect(wholeNumber(text)).toBeNull()
    }
  })

  it('that is none is refused with what to type', () => {
    expect(notWhole(' 12.5 ', 100)).toBe(
      '“12.5” is not a whole number: type 100, or −100 for short',
    )
  })
})

describe('the legs of two tickets (WP-1.7R, part 3b)', () => {
  it('are the same in any order: the contracts, held or new, their quantities, what is left out', () => {
    const legs = [leg(CALL, 1), leg(PUT, -1), { quantity: 100, held: true, cost: 580, out: false }]
    expect(sameLegs(legs, [legs[2], legs[0], legs[1]])).toBe(true)
    expect(sameLegs([], [])).toBe(true)
    // A purchase price is no other leg; a record without the flag has the leg in.
    expect(sameLegs(legs, [leg(CALL, 1), leg(PUT, -1), { ...legs[2], cost: 590 }])).toBe(true)
    expect(sameLegs([leg(CALL, 1)], [{ ...CALL, quantity: 1 } as TicketLeg])).toBe(true)
    for (const other of [
      [leg(CALL, 2), leg(PUT, -1), legs[2]],
      [leg(LATER, 1), leg(PUT, -1), legs[2]],
      [leg(CALL, 1, true), leg(PUT, -1), legs[2]],
      [leg(CALL, 1, false, true), leg(PUT, -1), legs[2]],
      [leg(CALL, 1), leg(PUT, -1)],
    ]) {
      expect(sameLegs(legs, other)).toBe(false)
    }
  })
})
