// What of a ticket is live (UI-05; decision 1 of 2026-12-05): legs, totals, numbers.
import { describe, expect, it } from 'vitest'
import { legLive, MARKET_IMPLIED, numberLive, totalsLine, totalsLive } from './live'

const basis = { connected: true, open: true, liveSinceUs: 1000 }
const leg = (receivedUs?: number, estimated = false) => ({ receivedUs, estimated })

describe('a leg', () => {
  it('is live by the receipt of its quote, and neither without one', () => {
    expect(legLive(leg(1000), basis, true).state).toBe('live')
    expect(legLive(leg(999), basis, true).state).toBe('stale')
    expect(legLive(leg(), basis, true).state).toBe('none')
    expect(legLive(leg(Number.NaN), basis, true).state).toBe('none')
  })

  it('is not live while its subscription is not current, or the stream has no session', () => {
    expect(legLive(leg(2000), basis, false).state).toBe('stale')
    expect(legLive(leg(2000), { ...basis, liveSinceUs: null }, true).state).toBe('stale')
    expect(legLive(leg(), basis, false).state).toBe('none')
  })

  it('that is estimated is judged by the time of its fit, and named as estimated', () => {
    expect(legLive(leg(2000, true), basis, true)).toEqual({ state: 'live', estimated: true })
    expect(legLive(leg(500, true), basis, true)).toEqual({ state: 'stale', estimated: true })
  })
})

describe('the totals', () => {
  const ticket = (legs: (number | undefined)[], spotReceivedUs?: number) => ({
    leg: legs.map((receivedUs) => ({ receivedUs, quantity: 1, out: false })),
    spotReceivedUs,
  })

  it('are live when every leg with a quote and the price are', () => {
    expect(totalsLive(ticket([2000, 3000, undefined], 2500), basis, true)).toEqual({
      state: 'live',
      legs: 3,
      quoted: 2,
      notLive: 0,
      spot: 'live',
    })
  })

  it('are not live when one leg is not, and say how many', () => {
    const totals = totalsLive(ticket([2000, 999, 3000, 4000], 2500), basis, true)
    expect(totals).toMatchObject({ state: 'stale', quoted: 4, notLive: 1, spot: 'live' })
    expect(totalsLine(totals, '10:31:07 ET')).toBe(
      '1 of 4 legs not confirmed since the stream came back at 10:31:07 ET',
    )
  })

  it('are not live when the price of the underlying is not', () => {
    const totals = totalsLive(ticket([2000], 5), basis, true)
    expect(totals).toMatchObject({ state: 'stale', notLive: 0, spot: 'stale' })
    expect(totalsLine(totals, '10:31:07 ET')).toBe(
      'The price of the underlying is not confirmed since the stream came back at 10:31:07 ET',
    )
    const both = totalsLive(ticket([7], 5), basis, true)
    expect(totalsLine(both, '10:31:07 ET')).toBe(
      '1 of 1 leg and the price of the underlying not confirmed since the stream came back at 10:31:07 ET',
    )
  })

  it('have nothing to judge without a receipt, and no line while they are live', () => {
    const none = totalsLive(ticket([undefined]), basis, true)
    expect(none.state).toBe('none')
    expect(totalsLine(none, 'x')).toBeNull()
    expect(totalsLine(totalsLive(ticket([2000], 2000), basis, true), 'x')).toBeNull()
  })

  it('a leg without a quote does not make them not live', () => {
    expect(totalsLive(ticket([undefined, 2000], 2000), basis, true).state).toBe('live')
  })

  it('are of the legs that count: a leg at zero or left out is none of them', () => {
    // WP-1.6Z: such a leg has its row and its quote, and no part in a figure. A quote of its
    // own that the session has not confirmed leaves the totals live, and the line counts the
    // legs that count.
    const mixed = {
      leg: [
        { receivedUs: 2000, quantity: -1, out: false },
        { receivedUs: 999, quantity: 0, out: false },
        { receivedUs: 999, quantity: 2, out: true },
        { receivedUs: 3000, quantity: 1, out: false },
      ],
      spotReceivedUs: 2500,
    }
    expect(totalsLive(mixed, basis, true)).toEqual({
      state: 'live',
      legs: 2,
      quoted: 2,
      notLive: 0,
      spot: 'live',
    })
    const late = { ...mixed, leg: [...mixed.leg, { receivedUs: 5, quantity: 1, out: false }] }
    const totals = totalsLive(late, basis, true)
    expect(totalsLine(totals, '10:31:07 ET')).toBe(
      '1 of 3 legs not confirmed since the stream came back at 10:31:07 ET',
    )
    // Nothing counts: nothing of a leg to judge.
    const none = totalsLive({ leg: mixed.leg.slice(1, 3) }, basis, true)
    expect(none).toMatchObject({ state: 'none', legs: 0, quoted: 0 })
  })
})

describe('a number', () => {
  const one = (receivedUs: number) => ({ leg: [{ receivedUs, quantity: 1 }], spotReceivedUs: 2000 })
  const live = totalsLive(one(2000), basis, true)
  const stale = totalsLive(one(5), basis, true)

  it('of the market-implied model is judged by the time of its fit and its quotes', () => {
    const number = (fitAtUs?: number, notLive?: number) => ({
      model: MARKET_IMPLIED,
      fitAtUs,
      notLive,
    })
    expect(numberLive(number(2000, 0), live, basis, true)).toBe('live')
    // A fit from before the session: after every return of the stream, until the next fit.
    expect(numberLive(number(999, 0), live, basis, true)).toBe('stale')
    // A fit of this session that counted quotes which were not live.
    expect(numberLive(number(2000, 3), live, basis, true)).toBe('stale')
    // Not by the legs: its inputs are the surface's.
    expect(numberLive(number(2000, 0), stale, basis, true)).toBe('live')
    expect(numberLive(number(), live, basis, true)).toBe('none')
    expect(numberLive(number(2000, 0), live, basis, false)).toBe('stale')
  })

  it('of the replica goes with the totals', () => {
    const number = { model: 'tastytrade_replica' }
    expect(numberLive(number, live, basis, true)).toBe('live')
    expect(numberLive(number, stale, basis, true)).toBe('stale')
  })
})
