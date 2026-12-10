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
  if (r === null) return ['Point at the graph, or focus it and use the arrow keys.', '']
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
