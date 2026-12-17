// The words of the payoff panel (WP-1.7; decisions D2, D4, D5, D10).
import { create } from '@bufbuild/protobuf'
import { describe, expect, it } from 'vitest'
import { TicketRight, TicketSchema } from '../../gen/s3t/wire/v1/ticket_pb'
import {
  axisTexts,
  dateLabel,
  dateLineName,
  dateShort,
  graphSummary,
  expiryName,
  floorShort,
  floorWords,
  fittingIn,
  levelsCandidates,
  levelsTitle,
  missingOf,
  moveWords,
  readoutLines,
  shiftLabel,
  shiftShort,
  stateWords,
  waitWords,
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

describe('the labels of the P/L axis', () => {
  it('are whole dollars below a million', () => {
    expect(axisTexts([-600_000, 0, 200_000])).toEqual(['−$600,000', '$0', '$200,000'])
  })

  it('are all in millions from a million on, with one count of decimals', () => {
    expect(axisTexts([-2_000_000, -1_000_000, 0, 1_000_000])).toEqual([
      '−$2.0M',
      '−$1.0M',
      '$0',
      '$1.0M',
    ])
    expect(axisTexts([-1_250_000, -1_000_000, -750_000, -500_000])).toEqual([
      '−$1.25M',
      '−$1.00M',
      '−$0.75M',
      '−$0.50M',
    ])
    // At most nine characters: they fit the column.
    for (const text of axisTexts([-250_000_000, -200_000_000])) {
      expect(text.length).toBeLessThanOrEqual(9)
    }
    expect(axisTexts([])).toEqual([])
  })
})

describe('a move in percent', () => {
  it('has a sign, and none where it rounds to nothing', () => {
    expect(moveWords(2.54)).toBe('+2.5 %')
    expect(moveWords(-2.54)).toBe('−2.5 %')
    expect(moveWords(-0.04)).toBe('0.0 %')
    expect(moveWords(0.04)).toBe('0.0 %')
    expect(moveWords(0)).toBe('0.0 %')
  })
})

describe('the state', () => {
  const ok = {
    ticket: true,
    maximised: false,
    counted: 4,
    refused: null,
    notLive: null,
    waits: null,
    drawn: true,
    grids: 'current' as const,
    estimated: false,
  }

  it('says nothing when all is drawn and live', () => {
    expect(stateWords(ok)).toBe('')
  })

  it('says what matters most first', () => {
    expect(stateWords({ ...ok, ticket: false, counted: 0 })).toBe(
      'No ticket: a click on a bid or an ask in the chain makes one',
    )
    // Maximised the chain is hidden: no click to ask for.
    expect(stateWords({ ...ok, ticket: false, counted: 0, maximised: true })).toBe(
      'No ticket: one is made in the chain (Esc shows it)',
    )
    expect(stateWords({ ...ok, counted: 0, refused: 'x' })).toBe(
      'No leg counts: the ticket has no payoff',
    )
    expect(stateWords({ ...ok, refused: 'The grid cannot be valued: y', notLive: 'z' })).toBe(
      'The grid cannot be valued: y',
    )
    expect(stateWords({ ...ok, notLive: 'Not live: no stream', drawn: false })).toBe(
      'Not live: no stream',
    )
    expect(stateWords({ ...ok, drawn: false, grids: 'asking' })).toBe('asking…')
    expect(stateWords({ ...ok, grids: 'updating' })).toBe('updating')
  })

  it('says what the asking waits for, with and without older lines', () => {
    const waits = 'The payoff waits: no IV for the 5800 put of 2026-12-31'
    expect(stateWords({ ...ok, waits, grids: 'blocked' })).toBe(waits)
    expect(stateWords({ ...ok, waits, grids: 'blocked', drawn: false })).toBe(waits)
    // Not live is said first: it is why the values are missing.
    expect(stateWords({ ...ok, waits, notLive: 'Not live: no stream' })).toBe('Not live: no stream')
    // Over with the next evaluation: no long words for a moment.
    expect(stateWords({ ...ok, grids: 'blocked' })).toBe('updating')
    expect(stateWords({ ...ok, grids: 'blocked', drawn: false })).toBe(
      "waiting for the ticket's figures",
    )
  })

  it('says last that the lines hold an estimate', () => {
    expect(stateWords({ ...ok, estimated: true })).toBe('estimated')
    expect(stateWords({ ...ok, estimated: true, grids: 'updating' })).toBe('updating')
    expect(stateWords({ ...ok, estimated: true, notLive: 'x' })).toBe('x')
  })

  it('says that the lines are not updated where a refusal was closed', () => {
    expect(stateWords({ ...ok, grids: 'refused' })).toBe('not updated')
  })
})

describe('a shift that the floor holds', () => {
  const held = (expiration: string, held: number, legs: number) => ({
    expiration,
    held,
    legs,
    floor: 1,
  })

  it('is said with how many of the legs that count', () => {
    expect(floorWords([], 4)).toBeNull()
    expect(floorShort([], 4)).toBeNull()
    expect(floorWords([held('a', 2, 4)], 4)).toBe('held at the floor of 1 % for 2 of 4 legs')
    expect(floorWords([held('a', 1, 1)], 1)).toBe('held at the floor of 1 % for 1 of 1 leg')
    // Two expirations: the legs of both.
    expect(floorShort([held('a', 2, 2), held('b', 1, 2)], 4)).toBe('3 of 4 legs at the floor')
  })

  it('is in the name of the line and its title', () => {
    const floor = 'held at the floor of 1 % for 4 of 4 legs'
    expect(dateLineName(0, 60, NOW, -30, ZONE, floor)).toBe(`Now, IV −30 pts, ${floor}`)
  })
})

describe('what the asking waits for', () => {
  const leg = (strike: number, right: TicketRight, more = {}) => ({
    quantity: 1,
    expiration: 'SPXW:2026-12-31',
    strike,
    right,
    iv: 0.2,
    ...more,
  })
  const ticket = (legs: object[], more = {}) =>
    create(TicketSchema, { dataTimeUs: 1000, spot: 6000, leg: legs, ...more })

  it('is the leg without an IV, by its name, and how many more', () => {
    const put = leg(5800, TicketRight.PUT, { iv: undefined })
    expect(missingOf(ticket([put, leg(6100, TicketRight.CALL)]))).toBe(
      'no IV for the 5800 put of 2026-12-31',
    )
    expect(missingOf(ticket([put, put, { ...put, held: true }]))).toBe(
      'no IV for the 5800 put of 2026-12-31 and 2 more',
    )
  })

  it('is no leg that does not count, has settled, or is stock', () => {
    const none = { iv: undefined }
    expect(
      missingOf(
        ticket([
          leg(5800, TicketRight.PUT, { ...none, out: true }),
          leg(5800, TicketRight.PUT, { ...none, quantity: 0 }),
          leg(5800, TicketRight.PUT, { ...none, settlesAtUs: 1000 }),
          { quantity: 100, stock: true },
        ]),
      ),
    ).toBeNull()
  })

  it('is the price of the underlying before any leg', () => {
    expect(missingOf(ticket([leg(5800, TicketRight.PUT)], { spot: undefined }))).toBe(
      'the underlying has no price',
    )
  })

  it('is said only where it can last', () => {
    expect(waitWords('not priced', 'no IV for x')).toBe('The payoff waits: no IV for x')
    for (const block of [null, 'hidden', 'collapsed', 'not fresh', 'not evaluated'] as const) {
      expect(waitWords(block, null)).toBeNull()
    }
  })
})

describe('the readout', () => {
  const facts = {
    underlying: 'SPX',
    decimals: 2,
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
    floor: null,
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
    expect(windowRows({ ...inWindow, shift: -30, floor: 'x' })!.lines[1].name).toBe(
      'Selected date, IV −30 (floor)',
    )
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
