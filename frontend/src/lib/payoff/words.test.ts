// The words of the payoff panel (WP-1.7; decisions D2, D4, D5, D10).
import { describe, expect, it } from 'vitest'
import {
  dateLabel,
  dateLineName,
  dateShort,
  graphSummary,
  expiryName,
  fittingIn,
  levelsCandidates,
  levelsTitle,
  readoutLines,
  shiftLabel,
  shiftShort,
  stateWords,
  windowRows,
} from './words'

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

  it('say a date shortly where the panel is narrow: no year, no zone', () => {
    expect(dateShort(0, 60, NOW, NOW, ZONE)).toBe('Now')
    expect(dateShort(30, 60, MID, NOW, ZONE)).toBe('12-15 13:44 · 5.0 d')
    expect(dateShort(60, 60, EXPIRY, NOW, ZONE)).toBe('Expiry 12-18 16:00')
    expect(dateShort(30, 60, null, NOW, ZONE)).toBe('—')
  })

  it('say the shift in points, with a minus sign', () => {
    expect(shiftLabel(0)).toBe('unchanged')
    expect(shiftLabel(3)).toBe('+3 pts')
    expect(shiftLabel(-12)).toBe('−12 pts')
    expect([shiftShort(0), shiftShort(3), shiftShort(-12)]).toEqual(['0 pts', '+3 pts', '−12 pts'])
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
    // The hint on pointing is behind the icon (WP-1.7S, S2).
    expect(readoutLines({ ...facts, readout: null })).toEqual(['', ''])
  })

  // The pointer window (WP-1.7S, S4): the same facts as rows, always the same rows.
  const inWindow = {
    ...facts,
    expiryLine: 'At expiry',
    dateLine: 'On 2026-12-15 13:44 ET, IV +3 pts',
  }

  it('gives the window the price, three lines with their names and two probabilities', () => {
    expect(windowRows(inWindow)).toEqual({
      price: 'SPX 6,012.50',
      move: '+0.4 %',
      lines: [
        { key: 'expiry', name: 'At expiry', title: 'At expiry', value: '$1,240' },
        {
          key: 'date',
          name: 'Selected date, IV +3 pts',
          title: 'On 2026-12-15 13:44 ET, IV +3 pts',
          value: '$310',
        },
        { key: 'now', name: 'Now', title: 'Now, IV unchanged', value: '−$20' },
      ],
      odds: [
        {
          key: 'expiry',
          name: 'At expiry 2026-12-31',
          below: '48.2 %',
          above: '51.8 %',
          reason: null,
        },
        {
          key: 'date',
          name: 'On 2026-12-15 13:44 ET',
          below: '46.9 %',
          above: '53.1 %',
          reason: null,
        },
      ],
      model: 'Market-implied',
    })
  })

  it('keeps its rows with dashes and the reason where a value is missing', () => {
    const none = { ...facts.readout, move: null, belowExpiry: null, belowDate: null }
    const rows = windowRows({
      ...inWindow,
      readout: none,
      expiryReason: 'no smile yet',
      dateReason: 'the quotes are coming',
    })!
    expect(rows.move).toBe('')
    expect(rows.odds).toEqual([
      {
        key: 'expiry',
        name: 'At expiry 2026-12-31',
        below: '—',
        above: '—',
        reason: 'no smile yet',
      },
      {
        key: 'date',
        name: 'On 2026-12-15 13:44 ET',
        below: '—',
        above: '—',
        reason: 'the quotes are coming',
      },
    ])
    expect(windowRows({ ...inWindow, expiryOnly: true })!.odds[1]).toMatchObject({
      below: '—',
      reason: 'the platform model has no rule before the expiration',
    })
  })

  it('says that the date is now or the expiry, and has nothing without a price', () => {
    expect(windowRows({ ...inWindow, index: 0 })!.odds[1]).toEqual({
      key: 'date',
      name: 'On the date',
      below: '—',
      above: '—',
      reason: 'the selected date is now',
    })
    expect(windowRows({ ...inWindow, index: 60 })!.odds[1].reason).toBe(
      'the selected date is the expiry',
    )
    expect(windowRows({ ...inWindow, shift: 0 })!.lines[1].name).toBe('Selected date, IV unchanged')
    expect(windowRows({ ...inWindow, readout: null })).toBeNull()
  })
})

describe('the levels of the second row (WP-1.7S, S2)', () => {
  it('say every breakeven and the expected move, then shrink the type', () => {
    expect(levelsCandidates([5870, 6130], 226.817)).toEqual([
      { text: 'BE 5,870.00 / 6,130.00 · EM ±226.82', size: 12 },
      { text: 'BE 5,870.00 / 6,130.00 · EM ±226.82', size: 11 },
      { text: 'BE 5,870.00 / 6,130.00 · EM ±226.82', size: 10 },
      { text: 'BE 5,870.00 +1 · EM ±226.82', size: 10 },
    ])
  })

  it('count what does not fit, down to one breakeven', () => {
    const texts = levelsCandidates([5700, 5850, 6150, 6300], null).map((c) => c.text)
    expect(texts.slice(2)).toEqual([
      'BE 5,700.00 / 5,850.00 / 6,150.00 / 6,300.00',
      'BE 5,700.00 / 5,850.00 / 6,150.00 +1',
      'BE 5,700.00 / 5,850.00 +2',
      'BE 5,700.00 +3',
    ])
  })

  it('say a dash without a breakeven, and nothing of a move without a band', () => {
    expect(levelsCandidates([], 12.5).map((c) => c.text)).toEqual([
      'BE — · EM ±12.50',
      'BE — · EM ±12.50',
      'BE — · EM ±12.50',
    ])
    expect(levelsCandidates([100], null)[0].text).toBe('BE 100.00')
  })

  it('keep the whole list and the method of the move in the title', () => {
    expect(levelsTitle([5870, 6130], { move: 226.817, method: 'straddle blend' })).toBe(
      'Breakevens at the first expiry: 5,870.00 / 6,130.00\n' +
        'Expected move of the first expiry, about its money: ±226.82 (straddle blend)',
    )
    expect(levelsTitle([], null)).toBe('No breakeven at the first expiry')
  })
})

describe('the text that fits', () => {
  // A made-up measure: 6 px a character at 12 px, in proportion to the size.
  const widthOf = (text: string, size: number) => (text.length * 6 * size) / 12

  it('is the first that fits, else the last', () => {
    const candidates = levelsCandidates([5870, 6130], 226.817)
    expect(fittingIn(candidates, 400, widthOf)).toEqual(candidates[0])
    expect(fittingIn(candidates, 200, widthOf)).toEqual(candidates[1])
    expect(fittingIn(candidates, 160, widthOf)?.text).toBe('BE 5,870.00 +1 · EM ±226.82')
    expect(fittingIn(candidates, 10, widthOf)).toEqual(candidates[3])
    expect(fittingIn([], 400, widthOf)).toBeNull()
  })
})

describe('the summary of the graph for a screen reader', () => {
  it('says the lines, the range, the marks, and names the Table view', () => {
    const facts = {
      underlying: 'SPX',
      low: 5700,
      high: 6300,
      expiryLine: 'At expiry',
      dateLine: 'Now, IV unchanged',
      strikes: [5800, 6200],
      breakevens: [5870],
    }
    const text = graphSummary(facts)
    expect(text).toContain('from 5,700.00 to 6,300.00: At expiry; Now, IV unchanged; and now.')
    expect(text).toContain('Strikes: 5,800.00, 6,200.00. Breakevens: 5,870.00.')
    expect(text).toMatch(/The Table view lists the profit and loss by price and date\.$/)
    expect(graphSummary({ ...facts, low: null })).toBe('The payoff graph has no answer yet.')
  })
})
