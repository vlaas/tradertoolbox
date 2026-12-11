/** The words of the payoff panel (WP-1.7): the names of its three lines, the labels of its
 * controls, and what the panel says of its state (decisions D2, D4, D5, D10). */
import { dayOf, decimal, hmZoned, MISSING } from '../format'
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
