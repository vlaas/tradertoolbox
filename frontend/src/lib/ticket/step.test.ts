// What a click does to the legs of a ticket (WB-04; decided 2026-12-04, item 18).
import { describe, expect, it } from 'vitest'
import type { TicketLeg } from '../api'
import {
  addLeg,
  type Contract,
  contractId,
  keyOf,
  legCounts,
  legId,
  marksOf,
  removeLeg,
  setCost,
  setQuantity,
  signed,
  step,
  stepLeg,
  stepOf,
  without,
} from './step'

const CALL: Contract = { expiration: 'SPXW:2026-12-18', strike: 6000, right: 'call' }
const PUT: Contract = { expiration: 'SPXW:2026-12-18', strike: 6000, right: 'put' }
const LATER: Contract = { expiration: 'SPX:2027-01-15', strike: 6000, right: 'call' }

const leg = (contract: Contract, quantity: number, held = false): TicketLeg => ({
  ...contract,
  quantity,
  held,
  ...(held ? { cost: 12.5 } : {}),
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

  it('removes a leg that reaches zero', () => {
    expect(step([leg(CALL, 1), leg(PUT, -2)], CALL, -1)).toEqual([leg(PUT, -2)])
    expect(step([leg(CALL, -1)], CALL, 1)).toEqual([])
  })

  it('goes through zero only by its removal: a bought leg that is sold twice is gone, then sold', () => {
    const once = step([leg(CALL, 1)], CALL, -1)
    expect(once).toEqual([])
    expect(step(once, CALL, -1)).toEqual([leg(CALL, -1)])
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
    expect(step([held, leg(CALL, -1)], CALL, 1)).toEqual([held])
  })

  it('leaves stock alone', () => {
    const stock: TicketLeg = { quantity: 100, held: false }
    expect(step([stock], CALL, 1)).toEqual([stock, leg(CALL, 1)])
  })
})

describe('a removal', () => {
  it('takes the new leg of the contract and no other', () => {
    const held = leg(CALL, 3, true)
    expect(without([held, leg(CALL, -2), leg(PUT, 1)], CALL)).toEqual([held, leg(PUT, 1)])
    expect(without([leg(PUT, 1)], CALL)).toEqual([leg(PUT, 1)])
  })
})

// The ticket panel's steps (WP-1.6): a leg by its key, stock and held legs too.
describe('a step of one leg', () => {
  const STOCK: TicketLeg = { quantity: 100, held: false }
  const HELD_STOCK: TicketLeg = { quantity: 150, held: true, cost: 190 }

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
    expect(stepLeg(legs, keyOf(leg(CALL, -1)), 1)).toEqual([leg(CALL, 3, true)])
    expect(stepLeg([], keyOf(leg(PUT, 1)), -1)).toEqual([leg(PUT, -1)])
  })

  it('of new stock goes by shares, is removed at zero, and is made where there is none', () => {
    const key = keyOf(STOCK)
    expect(stepLeg([STOCK], key, 100)).toEqual([{ quantity: 200, held: false }])
    expect(stepLeg([STOCK], key, -100)).toEqual([])
    expect(stepLeg([leg(CALL, -1)], key, 100)).toEqual([leg(CALL, -1), STOCK])
    // Held stock beside it is another leg.
    expect(stepLeg([HELD_STOCK], key, -100)).toEqual([HELD_STOCK, { quantity: -100, held: false }])
  })

  it('of a held leg changes its quantity and keeps its purchase price', () => {
    const key = keyOf(HELD_STOCK)
    expect(stepLeg([HELD_STOCK], key, 100)).toEqual([{ ...HELD_STOCK, quantity: 250 }])
    expect(stepLeg([HELD_STOCK], key, -100)).toEqual([{ ...HELD_STOCK, quantity: 50 }])
  })

  it('of a held leg removes it at zero, turns its side past zero, and makes none by itself', () => {
    // The owner, 2026-12-07: a position can turn short; at zero the record holds no leg.
    const key = keyOf(HELD_STOCK)
    expect(stepLeg([{ ...HELD_STOCK, quantity: 50 }], key, -100)).toEqual([
      { ...HELD_STOCK, quantity: -50 },
    ])
    expect(stepLeg([leg(CALL, 1, true)], keyOf(leg(CALL, 1, true)), -1)).toEqual([])
    expect(stepLeg([leg(PUT, 2)], key, 100)).toEqual([leg(PUT, 2)])
  })

  it('makes a leg that went to zero again in its place, with its purchase price', () => {
    const place = { index: 0, leg: HELD_STOCK }
    expect(stepLeg([leg(PUT, 2)], keyOf(HELD_STOCK), -1, place)).toEqual([
      { ...HELD_STOCK, quantity: -1 },
      leg(PUT, 2),
    ])
    const sold = leg(CALL, -1)
    expect(stepLeg([leg(PUT, 2), STOCK], keyOf(sold), 1, { index: 1, leg: sold })).toEqual([
      leg(PUT, 2),
      leg(CALL, 1),
      STOCK,
    ])
  })

  it('sets a typed quantity, removes the leg at zero, and changes a purchase price', () => {
    const key = keyOf(STOCK)
    expect(setQuantity([STOCK], key, -150)).toEqual([{ quantity: -150, held: false }])
    expect(setQuantity([STOCK], key, 0)).toEqual([])
    expect(setQuantity([], key, 30, { index: 0, leg: STOCK })).toEqual([
      { quantity: 30, held: false },
    ])
    expect(setCost([HELD_STOCK, STOCK], keyOf(HELD_STOCK), 575.5)).toEqual([
      { ...HELD_STOCK, cost: 575.5 },
      STOCK,
    ])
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
      { quantity: 100, held: false },
    ])
    expect(marks.get(contractId(CALL.expiration, 6000, 'call'))).toEqual({ fresh: -1, held: 3 })
    expect(marks.get(contractId(PUT.expiration, 6000, 'put'))).toEqual({ fresh: 2, held: 0 })
    expect(marks.size).toBe(2)
  })

  it('count the option legs of each expiration', () => {
    const counts = legCounts([
      leg(CALL, 3, true),
      leg(CALL, -1),
      leg(LATER, 1),
      { quantity: 100, held: false },
    ])
    expect([...counts]).toEqual([
      ['SPXW:2026-12-18', 2],
      ['SPX:2027-01-15', 1],
    ])
  })

  it('are written with their sign', () => {
    expect(signed(1)).toBe('+1')
    expect(signed(-2)).toBe('−2')
  })
})
