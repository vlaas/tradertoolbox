// The address of a screen (UI-01 base).
import { describe, expect, it } from 'vitest'
import { hashOf, paramsOf, screenFor, screenOf } from './route'

const known = new Set(['status', 'workbench'])

describe('the address', () => {
  it('names a known screen', () => {
    expect(screenOf('#/status', known)).toBe('status')
    expect(screenOf('#/workbench/SPY', known)).toBe('workbench')
    expect(screenOf('#/status?x=1', known)).toBe('status')
    expect(screenOf('#status', known)).toBe('status')
  })

  it('names none when it is empty or unknown', () => {
    expect(screenOf('', known)).toBeNull()
    expect(screenOf('#/', known)).toBeNull()
    expect(screenOf('#/nosuch', known)).toBeNull()
    expect(screenOf('#/login', known)).toBeNull() // the login is no address
  })

  it('is written back the same way', () => {
    expect(hashOf('status')).toBe('#/status')
    expect(screenOf(hashOf('workbench'), known)).toBe('workbench')
  })

  it('carries the parameters of its screen', () => {
    expect(paramsOf('#/status?symbols=SPY,SPX')).toEqual({ symbols: 'SPY,SPX' })
    expect(paramsOf('#/workbench?symbol=SPY&ticket=0123456789ab')).toEqual({
      symbol: 'SPY',
      ticket: '0123456789ab',
    })
    expect(paramsOf('#/status')).toEqual({})
    expect(paramsOf('#/status?')).toEqual({})
    expect(paramsOf('')).toEqual({})
    expect(paramsOf('#/status?zone=Europe%2FTallinn&x=a%20b&x=c')).toEqual({
      zone: 'Europe/Tallinn',
      x: 'c',
    })
  })

  it('is written with its parameters, a list with its commas, and read back the same', () => {
    expect(hashOf('status', { symbols: 'SPY,SPX' })).toBe('#/status?symbols=SPY,SPX')
    expect(hashOf('status', {})).toBe('#/status')
    expect(hashOf('status', { symbols: '' })).toBe('#/status')
    const params = { symbols: '/ES,SPY', note: 'a b&c=d', zone: 'Europe/Tallinn' }
    const hash = hashOf('status', params)
    expect(hash).toBe('#/status?symbols=%2FES,SPY&note=a%20b%26c%3Dd&zone=Europe%2FTallinn')
    expect(paramsOf(hash)).toEqual(params)
    expect(screenOf(hash, known)).toBe('status')
  })
})

describe('the screen that a window builds', () => {
  const screens = [{ id: 'status' }, { id: 'workbench' }]

  it('is the screen of the address', () => {
    expect(screenFor('workbench', screens)).toBe(screens[1])
  })

  it('is none before the address is read: never the first screen in its place', () => {
    // The review of 2026-11-28: every window first built the status screen, with its
    // subscription, and then its own.
    expect(screenFor('', screens)).toBeNull()
    expect(screenFor('nosuch', screens)).toBeNull()
  })
})
