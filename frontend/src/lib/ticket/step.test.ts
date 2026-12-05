// What a click does to the legs of a ticket (WB-04; decided 2026-12-04, item 18).
import { describe, expect, it } from 'vitest'
import type { TicketLeg } from '../api'
import { type Contract, contractId, legCounts, marksOf, signed, step, without } from './step'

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
