// The words of the payoff panel (WP-1.7; decisions D2, D4, D5, D10).
import { describe, expect, it } from 'vitest'
import { dateLabel, dateLineName, expiryName, readoutLines, shiftLabel, stateWords } from './words'

const ZONE = 'America/New_York'
const us = (iso: string) => Date.parse(iso) * 1000
const NOW = us('2026-12-10T19:20:00Z') // 14:20 ET
const MID = us('2026-12-15T18:44:00Z') // 13:44 ET, 4.98 days on
const EXPIRY = us('2026-12-18T21:00:00Z') // 16:00 ET

describe('the names of the lines', () => {
  it('say at expiry, the first of several, and a model', () => {
    expect(expiryName(EXPIRY, false, true, ZONE)).toBe('At expiry')
    expect(expiryName(EXPIRY, true, false, ZONE)).toBe(
      'At the first expiry, 2026-12-18 (model values)',
    )
  })

  it('name the date with its shift', () => {
    expect(dateLineName(0, 60, NOW, 0, ZONE)).toBe('Now, IV unchanged')
    expect(dateLineName(30, 60, MID, 3, ZONE)).toBe('On 2026-12-15 13:44 ET, IV +3 pts')
    expect(dateLineName(60, 60, EXPIRY, -4, ZONE)).toBe('At expiry, IV −4 pts')
  })
})

describe('the labels of the controls', () => {
  it('say a date of the grid with its time and its days', () => {
    expect(dateLabel(0, 60, NOW, NOW, ZONE)).toBe('Now')
    expect(dateLabel(30, 60, MID, NOW, ZONE)).toBe('2026-12-15 13:44 ET · 5.0 d')
    expect(dateLabel(60, 60, EXPIRY, NOW, ZONE)).toBe('Expiry 2026-12-18 16:00 ET')
    expect(dateLabel(30, 60, null, NOW, ZONE)).toBe('—')
  })

  it('say the shift in points, with a minus sign', () => {
    expect(shiftLabel(0)).toBe('unchanged')
    expect(shiftLabel(3)).toBe('+3 pts')
    expect(shiftLabel(-12)).toBe('−12 pts')
  })
})

describe('the state', () => {
  const ok = {
    ticket: true,
    counted: 4,
    refused: null,
    notLive: null,
    drawn: true,
    updating: false,
  }

  it('says nothing when all is drawn and live', () => {
    expect(stateWords(ok)).toBe('')
  })

  it('says what matters most first', () => {
    expect(stateWords({ ...ok, ticket: false, counted: 0 })).toMatch(/^No ticket/)
    expect(stateWords({ ...ok, counted: 0, refused: 'x' })).toBe(
      'No leg counts: the ticket has no payoff',
    )
    expect(stateWords({ ...ok, refused: 'The grid cannot be valued: y', notLive: 'z' })).toBe(
      'The grid cannot be valued: y',
    )
    expect(stateWords({ ...ok, notLive: 'Not live: no stream', drawn: false })).toBe(
      'Not live: no stream',
    )
    expect(stateWords({ ...ok, drawn: false, updating: true })).toBe('asking…')
    expect(stateWords({ ...ok, updating: true })).toBe('updating')
  })
})

describe('the readout', () => {
  const facts = {
    underlying: 'SPX',
    readout: {
      price: 6012.5,
      move: 0.4,
      expiry: 1240,
      date: 310.2,
      now: -20,
      belowExpiry: 48.24,
      belowDate: 46.9,
    },
    index: 30,
    last: 60,
    dateText: '2026-12-15 13:44 ET',
    expiryText: '2026-12-31',
    shift: 3,
    model: 'Market-implied',
    expiryOnly: false,
    expiryReason: null,
    dateReason: null,
  }

  it('says the price, the three lines and both probabilities', () => {
    expect(readoutLines(facts)).toEqual([
      'SPX 6,012.50 (+0.4 %) · at expiry $1,240 · on 2026-12-15 13:44 ET, IV +3 pts $310 · now −$20',
      'at expiry 2026-12-31: below 48.2 % · above 51.8 % · on 2026-12-15 13:44 ET: below 46.9 % · above 53.1 % · Market-implied',
    ])
  })

  it('leaves the date out at now without a shift, and says the shift at now', () => {
    const [atNow] = readoutLines({ ...facts, index: 0, shift: 0 })
    expect(atNow).toBe('SPX 6,012.50 (+0.4 %) · at expiry $1,240 · now −$20')
    const [shifted] = readoutLines({ ...facts, index: 0 })
    expect(shifted).toContain('now, IV +3 pts $310')
  })

  it('says why a probability is missing, and that the replica has no rule before the expiry', () => {
    const none = { ...facts.readout, belowExpiry: null, belowDate: null }
    expect(
      readoutLines({
        ...facts,
        readout: none,
        expiryReason: 'no smile yet',
        dateReason: 'the quotes are coming',
      })[1],
    ).toBe(
      'at expiry 2026-12-31: no smile yet · on the date: the quotes are coming · Market-implied',
    )
    expect(readoutLines({ ...facts, expiryOnly: true, model: 'Platform replica' })[1]).toBe(
      'at expiry 2026-12-31: below 48.2 % · above 51.8 % · on the date: the platform model has no rule before the expiration · Platform replica',
    )
  })

  it('asks to be pointed at while there is no pointer', () => {
    expect(readoutLines({ ...facts, readout: null })[0]).toMatch(/^Point at the graph/)
  })
})
