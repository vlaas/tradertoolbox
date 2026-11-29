// A use of the login session is a touch of the page, reported at most once a minute (SEC-01;
// WP-1.3R part 3). Against an event target and a report made by hand, on fake timers.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { Activity, hear, REPORT_EVERY_MS, RETRY_MS, TOUCHES } from './activity'

class Rig {
  reports = 0
  loggedIn = true
  /** The next reports fail, as when the backend does not answer. */
  fails = false
  /** Reports that are on their way: each is ended by hand. */
  held: (() => void)[] | null = null
  window = new EventTarget()
  activity = new Activity({
    report: () => {
      this.reports += 1
      const failed = this.fails
      const end = () => (failed ? Promise.reject(new Error('no answer')) : Promise.resolve())
      if (this.held === null) return end()
      return new Promise<void>((resolve) => this.held?.push(resolve)).then(end)
    },
    loggedIn: () => this.loggedIn,
  })
  stop = hear(this.window, this.activity)

  touch(kind: string = 'keydown'): void {
    this.window.dispatchEvent(new Event(kind))
  }
}

beforeEach(() => {
  vi.useFakeTimers()
  vi.setSystemTime(new Date('2026-11-29T12:00:00Z'))
})

afterEach(() => {
  vi.useRealTimers()
})

describe('a touch of the page', () => {
  it('is reported, and the touches of the minute after it are not', async () => {
    const rig = new Rig()
    rig.touch()
    expect(rig.reports).toBe(1)
    for (let i = 0; i < 59; i++) {
      await vi.advanceTimersByTimeAsync(1000)
      rig.touch()
    }
    expect(rig.reports).toBe(1)
    await vi.advanceTimersByTimeAsync(REPORT_EVERY_MS - 59_000)
    rig.touch()
    expect(rig.reports).toBe(2)
  })

  it('is a key, a click or a tap, the wheel; moving the pointer is none', async () => {
    expect([...TOUCHES]).toEqual(['keydown', 'pointerdown', 'wheel', 'touchstart'])
    for (const kind of TOUCHES) {
      const rig = new Rig()
      rig.touch(kind)
      expect(rig.reports).toBe(1)
    }
    const rig = new Rig()
    for (const kind of ['pointermove', 'mousemove', 'scroll', 'focus', 'visibilitychange']) {
      rig.touch(kind)
    }
    expect(rig.reports).toBe(0)
  })

  it('is not reported while logged out: typing the password is no use of a session', async () => {
    const rig = new Rig()
    rig.loggedIn = false
    rig.touch()
    expect(rig.reports).toBe(0)
    rig.loggedIn = true
    rig.touch() // the first touch after the login is
    expect(rig.reports).toBe(1)
  })

  it('whose report failed is reported at a touch 5 s later, and not before', async () => {
    const rig = new Rig()
    rig.fails = true
    rig.touch()
    await vi.advanceTimersByTimeAsync(RETRY_MS - 1)
    rig.touch()
    expect(rig.reports).toBe(1)
    await vi.advanceTimersByTimeAsync(1)
    expect(rig.reports).toBe(1) // nothing by itself: a touch is reported, not the time
    rig.fails = false
    rig.touch()
    expect(rig.reports).toBe(2)
    await vi.advanceTimersByTimeAsync(RETRY_MS)
    rig.touch()
    expect(rig.reports).toBe(2) // that one arrived: a minute again
  })

  it('makes one report at a time', async () => {
    const rig = new Rig()
    rig.held = []
    rig.touch()
    await vi.advanceTimersByTimeAsync(2 * REPORT_EVERY_MS) // the backend takes its time
    rig.touch()
    expect(rig.reports).toBe(1)
    rig.held[0]()
    await vi.advanceTimersByTimeAsync(0)
    rig.touch()
    expect(rig.reports).toBe(2)
  })

  it('is not heard any more after the hearing ended', () => {
    const rig = new Rig()
    rig.stop()
    rig.touch()
    expect(rig.reports).toBe(0)
  })
})
