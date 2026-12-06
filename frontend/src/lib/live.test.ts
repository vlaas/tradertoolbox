// The live rule (UI-05): received at live_since or later, on an open connection, or not live.
import { describe, expect, it } from 'vitest'
import { isLive, NOTHING_LIVE, reasonOf, receiptOf, rowState } from './live'

const open = { connected: true, open: true, liveSinceUs: 1000 }

describe('a value', () => {
  it('is live when received at live_since or later on an open connection', () => {
    expect(isLive(1000, open)).toBe(true)
    expect(isLive(5000, open)).toBe(true)
    expect(isLive(999, open)).toBe(false)
  })

  it('is not live without a connection, whatever the last status said', () => {
    expect(isLive(5000, { ...open, open: false })).toBe(false)
    expect(isLive(5000, NOTHING_LIVE)).toBe(false)
  })

  it('is not live when the status has no live_since, or the value was never received', () => {
    expect(isLive(5000, { ...open, liveSinceUs: null })).toBe(false)
    expect(isLive(null, open)).toBe(false)
  })

  it('has no receipt where its column holds none: NaN, or a field that is not set', () => {
    expect(receiptOf(Number.NaN)).toBeNull()
    expect(receiptOf(undefined)).toBeNull()
    expect(receiptOf(null)).toBeNull()
    expect(receiptOf(0)).toBe(0)
    expect(receiptOf(2000)).toBe(2000)
  })
})

describe('why nothing of a subscription is live', () => {
  const lost = { ...open, connected: false, open: false }

  it('is none while it is current on a stream that has a session', () => {
    expect(reasonOf('current', open)).toBeNull()
  })

  it('is the end of the subscription first, whatever the connection does', () => {
    expect(reasonOf('refused', open)).toBe('ended')
    expect(reasonOf('refused', lost)).toBe('ended')
  })

  it('is the connection before the page and the wait', () => {
    expect(reasonOf('waiting', lost)).toBe('connection lost')
    expect(reasonOf('away', lost)).toBe('connection lost')
  })

  it('is the hidden page only where the backend ended it for that', () => {
    expect(reasonOf('away', open)).toBe('paused while hidden')
    expect(reasonOf('waiting', open)).toBe('waiting')
  })

  it('is the wait for the status too: without it nothing is judged', () => {
    expect(reasonOf('current', { ...open, open: false })).toBe('waiting')
  })

  it('is the stream when the backend has no session of it', () => {
    expect(reasonOf('current', { ...open, liveSinceUs: null })).toBe('no stream')
  })
})

describe('a row', () => {
  it('is live when every received value is, stale when one is not, none without values', () => {
    expect(rowState([2000, 3000], open, true)).toBe('live')
    expect(rowState([2000, null], open, true)).toBe('live') // an index has no quote
    expect(rowState([2000, 999], open, true)).toBe('stale')
    expect(rowState([null, null], open, true)).toBe('none')
    expect(rowState([2000], NOTHING_LIVE, true)).toBe('stale')
  })

  it('of a subscription that is not current is not live, on an open connection too', () => {
    // The review of 2026-11-28: the rows of a subscription that the backend ended, or that waits
    // for its snapshot after a change, stayed on the screen as live.
    expect(rowState([2000, 3000], open, false)).toBe('stale')
    expect(rowState([2000, 3000], open, true)).toBe('live')
    expect(rowState([null, null], open, false)).toBe('none')
  })
})
