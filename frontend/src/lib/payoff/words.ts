/** The words of the payoff panel (WP-1.7): the names of its three lines, the labels of its
 * controls, and what the panel says of its state (decisions D2, D4, D5, D10). */
import { type Ticket, TicketRight } from '../../gen/s3t/wire/v1/ticket_pb'
import { dayOf, decimal, hm, hmZoned, MISSING } from '../format'
import { dollars, legWords } from '../ticket/panel'
import { counts } from '../ticket/step'
import type { Block } from './asking'
import type { Readout } from './interpolate'

/** The name of the line at expiry: "At expiry", or "At the first expiry, 2026-12-18" where the
 * legs that count have several expirations, with "(model values)" where the payoff is a model's. */
export function expiryName(
  horizonUs: number | undefined,
  several: boolean,
  exact: boolean,
  zone: string,
): string {
  const name = several ? `At the first expiry, ${dayOf(horizonUs, zone)}` : 'At expiry'
  return exact ? name : `${name} (model values)`
}

/** The shift's words: "unchanged", "+3 pts", "−3 pts". */
export function shiftLabel(shift: number): string {
  if (shift === 0) return 'unchanged'
  return `${shift > 0 ? '+' : '−'}${Math.abs(shift)} pts`
}

/** The shift as it stands beside its control (the owner, 2026-12-11): "0 pts", "+3 pts",
 * "−3 pts". That it is unchanged is said by the control's style and by `shiftLabel`. */
export function shiftShort(shift: number): string {
  return shift === 0 ? '0 pts' : shiftLabel(shift)
}

/** An expiration of a grid in which a shifted IV was held at the floor, as the backend says it
 * (`GridRecord.floored`). */
export interface Floor {
  expiration: string
  /** How many of its option legs were valued at the floor, and how many it has. */
  held: number
  legs: number
  /** The floor, in volatility points. */
  floor: number
}

/** What the panel says of a shift that the floor holds (decided 2026-12-16; the word is "floor"):
 * "held at the floor of 1 % for 2 of 4 legs", of the `options` option legs that count. Null where
 * no leg is held. */
export function floorWords(floored: readonly Floor[], options: number): string | null {
  if (floored.length === 0) return null
  const held = floored.reduce((sum, one) => sum + one.held, 0)
  return `held at the floor of ${floored[0].floor} % for ${held} of ${options} ${legsWord(options)}`
}

/** The same beside the shift in the table's legend: "2 of 4 legs at the floor". */
export function floorShort(floored: readonly Floor[], options: number): string | null {
  if (floored.length === 0) return null
  const held = floored.reduce((sum, one) => sum + one.held, 0)
  return `${held} of ${options} ${legsWord(options)} at the floor`
}

const legsWord = (count: number) => (count === 1 ? 'leg' : 'legs')

/** A shift without its unit: "−30", "0". */
function signedPoints(shift: number): string {
  return shift === 0 ? '0' : `${shift > 0 ? '+' : '−'}${Math.abs(shift)}`
}

/** Days, with one decimal: "4.9 d". */
function daysText(us: number): string {
  return `${(us / 86_400e6).toFixed(1)} d`
}

/** The label of a date of the grid: "Now", "2026-12-15 14:20 ET · 4.9 d", or
 * "Expiry 2026-12-18 16:00 ET". `nowUs` is the grid's first instant. */
export function dateLabel(
  index: number,
  last: number,
  instantUs: number | null,
  nowUs: number | null,
  zone: string,
): string {
  if (index <= 0) return 'Now'
  if (instantUs === null) return MISSING
  const when = `${dayOf(instantUs, zone)} ${hmZoned(instantUs, zone)}`
  if (index >= last) return `Expiry ${when}`
  return nowUs === null ? when : `${when} · ${daysText(instantUs - nowUs)}`
}

/** The short label of a date of the grid, where the panel is narrow (WP-1.7, part B; the plan of
 * 2026-12-13): without the year and the zone, "11-29 08:33 · 8.9 d" or "Expiry 12-31 16:00". The
 * whole label (`dateLabel`) is the control's title and its value for a screen reader. */
export function dateShort(
  index: number,
  last: number,
  instantUs: number | null,
  nowUs: number | null,
  zone: string,
): string {
  if (index <= 0) return 'Now'
  if (instantUs === null) return MISSING
  const when = `${dayOf(instantUs, zone).slice(5)} ${hm(instantUs, zone)}`
  if (index >= last) return `Expiry ${when}`
  return nowUs === null ? when : `${when} · ${daysText(instantUs - nowUs)}`
}

/** What a screen reader hears of the graph (decision D11): its lines, its range, its marks, how to
 * move the pointer, and that the Table view lists the same values (WP-1.7, part B). */
export interface SummaryFacts {
  underlying: string
  /** The range of the price axis; null while there is no answer. */
  low: number | null
  high: number | null
  expiryLine: string
  dateLine: string
  strikes: readonly number[]
  breakevens: readonly number[]
}

export function graphSummary(f: SummaryFacts): string {
  if (f.low === null || f.high === null) return 'The payoff graph has no answer yet.'
  const strikes = f.strikes.map((k) => decimal(k, 2)).join(', ')
  const bes = f.breakevens.map((b) => decimal(b, 2)).join(', ')
  return (
    `Profit and loss of the ticket by the price of ${f.underlying}, from ` +
    `${decimal(f.low, 2)} to ${decimal(f.high, 2)}: ${f.expiryLine}; ${f.dateLine}; and now. ` +
    `Strikes: ${strikes || 'none'}. Breakevens: ${bes || 'none'}. ` +
    'Move the pointer with the arrow keys for the values at a price. ' +
    'The Table view lists the profit and loss by price and date.'
  )
}

/** The name of the line of the selected date: "Now, IV unchanged", "On 2026-12-15 14:20 ET, IV
 * +3 pts", "At expiry, IV +3 pts"; with `floor` (`floorWords`) after the shift. */
export function dateLineName(
  index: number,
  last: number,
  instantUs: number | null,
  shift: number,
  zone: string,
  floor: string | null = null,
): string {
  const iv = `IV ${shiftLabel(shift)}${floor === null ? '' : `, ${floor}`}`
  if (index <= 0) return `Now, ${iv}`
  if (index >= last) return `At expiry, ${iv}`
  if (instantUs === null) return iv
  return `On ${dayOf(instantUs, zone)} ${hmZoned(instantUs, zone)}, ${iv}`
}

/** The labels of the P/L axis at `ticks`: whole dollars; from a million on all in millions, with
 * the one count of decimals that writes them all ("−$2.0M", "$0"), so that they fit the column of
 * the labels, whose width does not change (WP-1.7R, part 3a: at seven figures the minus sign was
 * cut). */
export function axisTexts(ticks: readonly number[]): string[] {
  if (!ticks.some((v) => Math.abs(v) >= 1e6)) return ticks.map((v) => dollars(v))
  const exact = (d: number) =>
    ticks.every((v) => Math.abs((v / 1e6) * 10 ** d - Math.round((v / 1e6) * 10 ** d)) < 1e-6)
  const decimals = [1, 2].find(exact) ?? 3
  return ticks.map((v) =>
    v === 0 ? '$0' : `${v < 0 ? '−' : ''}$${decimal(Math.abs(v) / 1e6, decimals)}M`,
  )
}

/** A move in percent with one decimal and its sign: "+2.5 %"; "0.0 %" where it rounds to nothing,
 * from either side. */
export function moveWords(move: number): string {
  const rounded = Math.round(move * 10) / 10
  if (rounded === 0) return '0.0 %'
  return `${rounded > 0 ? '+' : '−'}${decimal(Math.abs(rounded), 1)} %`
}

/** A percent with one decimal: "48.2 %". */
function percent(x: number): string {
  return `${decimal(x, 1)} %`
}

/** What the readout says (decision D11). */
export interface ReadoutFacts {
  underlying: string
  readout: Readout | null
  /** The decimals of the price: those of the step of the prices, two at the least. */
  decimals: number
  /** The index of the selected date, and the last index: the expiry. */
  index: number
  last: number
  /** The selected date in words: "2026-12-15 13:44 ET". */
  dateText: string
  /** The date of the expiration that `below` was asked at: "2026-12-31". */
  expiryText: string
  shift: number
  /** What the floor of the IV holds of the shift (`floorWords`); null for nothing. */
  floor: string | null
  /** The model of the probabilities, in words. */
  model: string
  /** The model has no rule before the expiration (the replica). */
  expiryOnly: boolean
  /** Why a column has no values; null where it has. */
  expiryReason: string | null
  dateReason: string | null
}

/** The two lines of the readout: the price with the P/L of the lines, and the probabilities. */
export function readoutLines(f: ReadoutFacts): [string, string] {
  const r = f.readout
  // The hint on pointing is behind the panel's icon (WP-1.7S, S2).
  if (r === null) return ['', '']
  const move = r.move === null ? '' : ` (${moveWords(r.move)})`
  const parts = [
    `${f.underlying} ${decimal(r.price, f.decimals)}${move}`,
    `at expiry ${dollars(r.expiry)}`,
  ]
  const iv = `IV ${shiftLabel(f.shift)}${f.floor === null ? '' : `, ${f.floor}`}`
  if (f.index > 0 && f.index < f.last) parts.push(`on ${f.dateText}, ${iv} ${dollars(r.date)}`)
  else if (f.shift !== 0)
    parts.push(`${f.index <= 0 ? 'now' : 'at expiry'}, ${iv} ${dollars(r.date)}`)
  parts.push(`now ${dollars(r.now)}`)

  // Stock alone has no expiration to name.
  const expiry = f.expiryText === '' ? 'at expiry' : `at expiry ${f.expiryText}`
  const odds = (below: number) => `below ${percent(below)} · above ${percent(100 - below)}`
  const second: string[] = []
  second.push(
    r.belowExpiry === null
      ? `${expiry}: ${f.expiryReason ?? 'no probability'}`
      : `${expiry}: ${odds(r.belowExpiry)}`,
  )
  if (f.index > 0 && f.index < f.last) {
    if (f.expiryOnly)
      second.push('on the date: the platform model has no rule before the expiration')
    else if (r.belowDate !== null) second.push(`on ${f.dateText}: ${odds(r.belowDate)}`)
    else second.push(`on the date: ${f.dateReason ?? 'no probability'}`)
  }
  second.push(f.model)
  return [parts.join(' · '), second.join(' · ')]
}

/** What the pointer window shows (WP-1.7S, S4; decided 2026-12-11): the readout's facts, and the
 * names of the lines as the graph draws them. */
export interface WindowFacts extends ReadoutFacts {
  /** The line at expiry's name (`expiryName`). */
  expiryLine: string
  /** The selected date's line in full (`dateLineName`), for its title. */
  dateLine: string
}

/** A line of the graph at the pointer: its name, its whole name, and its P/L there. */
export interface WindowLine {
  key: 'expiry' | 'date' | 'now'
  name: string
  title: string
  value: string
}

/** A probability below and above the pointer's price; dashes and the reason where there is none. */
export interface WindowOdds {
  key: 'expiry' | 'date'
  name: string
  below: string
  above: string
  /** Why there is no value; null where there is. */
  reason: string | null
}

export interface WindowRows {
  /** "SPX 6,012.50". */
  price: string
  /** "+0.4 %"; empty without a price of the underlying. */
  move: string
  /** Always three, in the order of the legend: at expiry, the selected date, now. */
  lines: WindowLine[]
  /** Always two: at expiry, on the selected date. */
  odds: WindowOdds[]
  model: string
}

/** The rows of the pointer window: always the same rows, so that a new price changes texts and
 * moves nothing (the rule of WP-1.6). Null where nothing is pointed at. */
export function windowRows(f: WindowFacts): WindowRows | null {
  const r = f.readout
  if (r === null) return null
  const between = f.index > 0 && f.index < f.last
  const odds = (
    key: WindowOdds['key'],
    name: string,
    below: number | null,
    reason: string | null,
  ): WindowOdds =>
    below === null || reason !== null
      ? { key, name, below: MISSING, above: MISSING, reason: reason ?? 'no probability' }
      : { key, name, below: percent(below), above: percent(100 - below), reason: null }
  const dateReason = !between
    ? f.index <= 0
      ? 'the selected date is now'
      : 'the selected date is the expiry'
    : f.expiryOnly
      ? 'the platform model has no rule before the expiration'
      : r.belowDate === null
        ? (f.dateReason ?? 'no probability')
        : null
  return {
    price: `${f.underlying} ${decimal(r.price, f.decimals)}`,
    move: r.move === null ? '' : moveWords(r.move),
    lines: [
      { key: 'expiry', name: f.expiryLine, title: f.expiryLine, value: dollars(r.expiry) },
      {
        key: 'date',
        // Short at the floor, so that it stays whole in its place: how many legs is in the title.
        name:
          f.floor === null
            ? `Selected date, IV ${shiftLabel(f.shift)}`
            : `Selected date, IV ${signedPoints(f.shift)} (floor)`,
        title: f.dateLine,
        value: dollars(r.date),
      },
      { key: 'now', name: 'Now', title: 'Now, IV unchanged', value: dollars(r.now) },
    ],
    odds: [
      odds(
        'expiry',
        f.expiryText === '' ? 'At expiry' : `At expiry ${f.expiryText}`,
        r.belowExpiry,
        r.belowExpiry === null ? (f.expiryReason ?? 'no probability') : null,
      ),
      odds('date', between ? `On ${f.dateText}` : 'On the date', r.belowDate, dateReason),
    ],
    model: f.model,
  }
}

/** What the grid of an evaluated ticket would be refused for (`s3t.analysis.ticket._arrays` with
 * `model`), in words: the underlying has no price, or an option leg that counts and has not settled
 * has no IV. Null for nothing. */
export function missingOf(t: Ticket): string | null {
  if (!(t.spot !== undefined && Number.isFinite(t.spot) && t.spot > 0))
    return 'the underlying has no price'
  const without = t.leg.filter(
    (leg) =>
      !leg.stock &&
      counts(leg) &&
      !(leg.settlesAtUs !== undefined && leg.settlesAtUs <= t.dataTimeUs) &&
      !(leg.iv !== undefined && Number.isFinite(leg.iv)),
  )
  if (without.length === 0) return null
  const { held, expiration, strike, right } = without[0]
  const words = legWords({
    held,
    contract: {
      expiration,
      strike: strike ?? Number.NaN,
      right: right === TicketRight.CALL ? 'call' : 'put',
    },
  })
  const more = without.length - 1
  return `no IV for ${words}${more > 0 ? ` and ${more} more` : ''}`
}

/** What the panel waits for, where that can last: why nothing is asked. Null where the state says
 * it (not live), where it is over with the next message, and where nobody looks. */
export function waitWords(block: Block | null, missing: string | null): string | null {
  switch (block) {
    case 'not priced':
      return `The payoff waits: ${missing ?? 'a leg has no IV'}`
    case 'no payoff':
      return 'The payoff waits: the ticket has no payoff yet'
    case 'no range':
      return 'The payoff waits: the underlying has no price'
    default:
      return null
  }
}

/** How the answers that are drawn stand to what is asked: none wanted; nothing can be asked now;
 * the question was refused; no answer yet; an answer of an older question; the answer itself. */
export type Answered = 'none' | 'blocked' | 'refused' | 'asking' | 'updating' | 'current'

/** What the panel's badge says of its state (decision D10); empty for nothing. The order is the
 * order of what matters: no ticket, nothing that counts, a refusal, not live, what blocks the
 * asking, no answer yet, a refusal that was closed, an answer under way; last, what lasts and
 * mutes nothing: the lines hold an estimate (decided 2026-12-16; `ESTIMATED` is its title). */
export interface StateFacts {
  /** There is a working ticket. */
  ticket: boolean
  /** The panel is maximised: the chain is hidden, so no click in it is asked for. */
  maximised: boolean
  /** How many legs count. */
  counted: number
  /** Words of a refusal or of a ticket that cannot be valued; null for none. */
  refused: string | null
  /** Why the ticket's figures are not live; null when they are. */
  notLive: string | null
  /** What the asking waits for (`waitWords`); null for nothing that lasts. */
  waits: string | null
  /** An answer is drawn. */
  drawn: boolean
  /** How the lines stand to what is asked. The probabilities have their own state, in the pointer
   * window. */
  grids: Answered
  /** The drawn grid holds an estimate. */
  estimated: boolean
}

/** What "estimated" means, as the ticket's own mark says it. */
export const ESTIMATED =
  "A leg is estimated: the lines and the table contain the model's value of it"

export function stateWords(facts: StateFacts): string {
  if (!facts.ticket)
    return facts.maximised
      ? 'No ticket: one is made in the chain (Esc shows it)'
      : 'No ticket: a click on a bid or an ask in the chain makes one'
  if (facts.counted === 0) return 'No leg counts: the ticket has no payoff'
  if (facts.refused !== null) return facts.refused
  if (facts.notLive !== null) return facts.notLive
  if (facts.waits !== null) return facts.waits
  if (facts.grids === 'refused') return 'not updated'
  if (!facts.drawn)
    return facts.grids === 'blocked' ? "waiting for the ticket's figures" : 'asking…'
  if (facts.grids !== 'current') return 'updating'
  return facts.estimated ? 'estimated' : ''
}

/** A text to try in a place of a fixed width, at a size of type in px. */
export interface Fitting {
  text: string
  size: number
}

/** The sizes of type the levels may take, the largest first. */
export const LEVEL_SIZES: readonly number[] = [12, 11, 10]

/** The breakevens and the expected move in the payoff's second row (WP-1.7S, S2; WB-05 amended
 * 2026-12-11): "BE 5,870.00 / 6,130.00 · EM ±226.82", "BE —" without a breakeven, no EM without a
 * band. What to try, in order, until one fits: every breakeven at each size, then fewer at the
 * smallest, the others counted ("+2"); the whole list is the title's (`levelsTitle`). */
export function levelsCandidates(breakevens: readonly number[], move: number | null): Fitting[] {
  const em = move === null ? '' : ` · EM ±${decimal(move, 2)}`
  const values = breakevens.map((b) => decimal(b, 2))
  const text = (shown: number) => {
    if (values.length === 0) return `BE ${MISSING}${em}`
    const more = values.length - shown
    return `BE ${values.slice(0, shown).join(' / ')}${more > 0 ? ` +${more}` : ''}${em}`
  }
  const candidates = LEVEL_SIZES.map((size) => ({ text: text(values.length), size }))
  const smallest = LEVEL_SIZES[LEVEL_SIZES.length - 1]
  for (let shown = values.length - 1; shown >= 1; shown--) {
    candidates.push({ text: text(shown), size: smallest })
  }
  return candidates
}

/** The whole of the levels, for their title: every breakeven, and the expected move with its
 * method (kept as built, the owner 2026-12-11). */
export function levelsTitle(
  breakevens: readonly number[],
  band: { move: number; method: string } | null,
): string {
  const lines = [
    breakevens.length === 0
      ? 'No breakeven at the first expiry'
      : `Breakevens at the first expiry: ${breakevens.map((b) => decimal(b, 2)).join(' / ')}`,
  ]
  if (band !== null) {
    const method = band.method ? ` (${band.method})` : ''
    lines.push(
      `Expected move of the first expiry, about its money: ±${decimal(band.move, 2)}${method}`,
    )
  }
  return lines.join('\n')
}

/** The first text that fits a room of `room` px, by `widthOf` (a measure of the text at a size);
 * the last when none does (it is cut then). Null for nothing to say. */
export function fittingIn(
  candidates: readonly Fitting[],
  room: number,
  widthOf: (text: string, size: number) => number,
): Fitting | null {
  if (candidates.length === 0) return null
  return (
    candidates.find((c) => widthOf(c.text, c.size) <= room) ?? candidates[candidates.length - 1]
  )
}
