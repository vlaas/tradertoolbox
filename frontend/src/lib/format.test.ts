// Numbers with fixed decimals and a dash for what is missing; instants in New York time.
import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  count,
  dateTime,
  decimal,
  hmZoned,
  micros,
  MISSING,
  seconds,
  span,
  time,
  timeZoned,
} from './format'

describe('numbers', () => {
  it('have fixed decimals and groups, and a dash when missing, never zero', () => {
    expect(decimal(111.1)).toBe('111.10')
    expect(decimal(6000.25, 2)).toBe('6,000.25')
    expect(decimal(0)).toBe('0.00')
    expect(decimal(null)).toBe(MISSING)
    expect(decimal(Number.NaN)).toBe(MISSING)
    expect(count(25000)).toBe('25,000')
    expect(count(undefined)).toBe(MISSING)
  })

  it('round their size, the half up, whatever the sign, and nothing is minus zero', () => {
    expect(decimal(1.065)).toBe('1.07')
    expect(decimal(-1.065)).toBe('-1.07')
    expect(decimal(412.5, 0)).toBe('413')
    expect(decimal(-412.5, 0)).toBe('-413')
    expect(decimal(-0.001)).toBe('0.00')
    expect(decimal(-0)).toBe('0.00')
  })

  it('round a half that the arithmetic of a computer has made a hair less', () => {
    // The mid of 1.13 and 1.14 is held as 1.1349999999999998: 8 % of the mids on a half cent are
    // (computed, 2026-12-17). A price a millionth of a cent below the half is no half.
    expect((1.13 + 1.14) / 2).toBeLessThan(1.135)
    expect(decimal((1.13 + 1.14) / 2)).toBe('1.14')
    expect(decimal(1.1349999)).toBe('1.13')
  })
})

describe('instants', () => {
  it('are New York time, on both sides of the clock change', () => {
    // 2026-11-20 15:00 UTC is 10:00 EST; 2026-07-01 15:00 UTC is 11:00 EDT.
    expect(time(Date.UTC(2026, 10, 20, 15, 0, 0) * 1000)).toBe('10:00:00')
    expect(time(Date.UTC(2026, 6, 1, 15, 0, 0) * 1000)).toBe('11:00:00')
    expect(dateTime(Date.UTC(2026, 10, 21, 4, 30, 5) * 1000)).toBe('2026-11-20 23:30:05 ET')
    expect(time(Date.UTC(2026, 10, 20, 5, 0, 0) * 1000)).toBe('00:00:00') // not 24:00:00
    expect(time(null)).toBe(MISSING)
    expect(time(Number.NaN)).toBe(MISSING)
  })

  it('of the REST answers become microseconds', () => {
    expect(micros('2026-11-20T15:00:00.5Z')).toBe(Date.UTC(2026, 10, 20, 15, 0, 0, 500) * 1000)
    expect(micros(null)).toBeNull()
    expect(micros('never')).toBeNull()
  })

  it('a wait is whole seconds, at least one', () => {
    expect(seconds(2100)).toBe('3 s')
    expect(seconds(0)).toBe('1 s')
  })
})

describe('a time with its zone', () => {
  // The review of 2026-11-28: the label was the zone's name today, beside a time of another
  // season: a replay of a summer recording in winter, or the hour before a clock change.
  const SUMMER = Date.UTC(2026, 6, 1, 12, 0, 0) * 1000
  const WINTER = Date.UTC(2026, 11, 1, 12, 0, 0) * 1000
  const zone = 'Europe/Tallinn'

  afterEach(() => {
    vi.useRealTimers()
  })

  it('is labelled with the zone name of its own instant, whatever today is', () => {
    for (const today of ['2026-11-29T12:00:00Z', '2026-07-15T12:00:00Z']) {
      vi.useFakeTimers()
      vi.setSystemTime(new Date(today))
      expect(hmZoned(SUMMER, zone)).toMatch(/^15:00 (EEST|GMT\+3)$/)
      expect(hmZoned(WINTER, zone)).toMatch(/^14:00 (EET|GMT\+2)$/)
      expect(timeZoned(SUMMER, zone)).toMatch(/^15:00:00 (EEST|GMT\+3)$/)
      expect(span(SUMMER, SUMMER + 2_000_000, zone)).toMatch(/^15:00:00–15:00:02 (EEST|GMT\+3)$/)
    }
  })

  it('is ET and CT for the two exchange zones, and a dash without the zone when missing', () => {
    expect(hmZoned(SUMMER)).toBe('08:00 ET')
    expect(timeZoned(WINTER, 'America/Chicago')).toBe('06:00:00 CT')
    expect(hmZoned(null, zone)).toBe(MISSING)
    expect(timeZoned(undefined, zone)).toBe(MISSING)
    expect(span(null, SUMMER, zone)).toMatch(/^—–15:00:00 /)
  })
})
