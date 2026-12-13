/** The words of the payoff panel (WP-1.7): the names of its three lines, the labels of its
 * controls, and what the panel says of its state (decisions D2, D4, D5, D10). */
import { dayOf, decimal, hm, hmZoned, MISSING } from '../format'
import { dollars } from '../ticket/panel'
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
 * +3 pts", "At expiry, IV +3 pts". */
export function dateLineName(
  index: number,
  last: number,
  instantUs: number | null,
  shift: number,
  zone: string,
): string {
  const iv = `IV ${shiftLabel(shift)}`
  if (index <= 0) return `Now, ${iv}`
  if (index >= last) return `At expiry, ${iv}`
  if (instantUs === null) return iv
  return `On ${dayOf(instantUs, zone)} ${hmZoned(instantUs, zone)}, ${iv}`
}

/** A percent with one decimal: "48.2 %". */
function percent(x: number): string {
  return `${decimal(x, 1)} %`
}

/** What the readout says (decision D11). */
export interface ReadoutFacts {
  underlying: string
  readout: Readout | null
  /** The index of the selected date, and the last index: the expiry. */
  index: number
  last: number
  /** The selected date in words: "2026-12-15 13:44 ET". */
  dateText: string
  /** The date of the expiration that `below` was asked at: "2026-12-31". */
  expiryText: string
  shift: number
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
  const move =
    r.move === null ? '' : ` (${r.move >= 0 ? '+' : '−'}${decimal(Math.abs(r.move), 1)} %)`
  const parts = [`${f.underlying} ${decimal(r.price, 2)}${move}`, `at expiry ${dollars(r.expiry)}`]
  const iv = `IV ${shiftLabel(f.shift)}`
  if (f.index > 0 && f.index < f.last) parts.push(`on ${f.dateText}, ${iv} ${dollars(r.date)}`)
  else if (f.shift !== 0)
    parts.push(`${f.index <= 0 ? 'now' : 'at expiry'}, ${iv} ${dollars(r.date)}`)
  parts.push(`now ${dollars(r.now)}`)

  const odds = (below: number) => `below ${percent(below)} · above ${percent(100 - below)}`
  const second: string[] = []
  second.push(
    r.belowExpiry === null
      ? `at expiry ${f.expiryText}: ${f.expiryReason ?? 'no probability'}`
      : `at expiry ${f.expiryText}: ${odds(r.belowExpiry)}`,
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
    price: `${f.underlying} ${decimal(r.price, 2)}`,
    move: r.move === null ? '' : `${r.move >= 0 ? '+' : '−'}${decimal(Math.abs(r.move), 1)} %`,
    lines: [
      { key: 'expiry', name: f.expiryLine, title: f.expiryLine, value: dollars(r.expiry) },
      {
        key: 'date',
        name: `Selected date, IV ${shiftLabel(f.shift)}`,
        title: f.dateLine,
        value: dollars(r.date),
      },
      { key: 'now', name: 'Now', title: 'Now, IV unchanged', value: dollars(r.now) },
    ],
    odds: [
      odds(
        'expiry',
        `At expiry ${f.expiryText}`,
        r.belowExpiry,
        r.belowExpiry === null ? (f.expiryReason ?? 'no probability') : null,
      ),
      odds('date', between ? `On ${f.dateText}` : 'On the date', r.belowDate, dateReason),
    ],
    model: f.model,
  }
}

/** What the panel's header says of its state (decision D10); empty for nothing. The order is the
 * order of what matters: no ticket, nothing that counts, a refusal, not live, no answer yet,
 * an answer under way. */
export interface StateFacts {
  /** There is a working ticket. */
  ticket: boolean
  /** How many legs count. */
  counted: number
  /** Words of a refusal or of a ticket that cannot be valued; null for none. */
  refused: string | null
  /** Why the ticket's figures are not live; null when they are. */
  notLive: string | null
  /** An answer is drawn. */
  drawn: boolean
  /** A question whose answer is not drawn yet: a newer revision, range, shift or model. */
  updating: boolean
}

export function stateWords(facts: StateFacts): string {
  if (!facts.ticket) return 'No ticket: a click on a bid or an ask in the chain makes one'
  if (facts.counted === 0) return 'No leg counts: the ticket has no payoff'
  if (facts.refused !== null) return facts.refused
  if (facts.notLive !== null) return facts.notLive
  if (!facts.drawn) return 'asking…'
  if (facts.updating) return 'updating'
  return ''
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
