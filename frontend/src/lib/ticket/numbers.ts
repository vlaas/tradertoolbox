/** The probabilities column (WP-1.6; PRB-01, PRB-05, PRB-06; product definition 6.4): the numbers
 * of one model, in their order, with their words. Pure.
 *
 * - **Two models, never mixed** (GEN-06): a ticket has one list of numbers for both, and a model
 *   is found by its name, not by its place. The switch shows one model at a time:
 *   market-implied first, the platform's replica second (decided 2026-11-22).
 * - **POP leads.** Then the model's other numbers in the order of the wire: of the market-implied
 *   model the expected P/L and the CVaR, then the probability below and of touch at each short
 *   strike and each breakeven; of the replica P50 and CVaR.
 * - **The expected P/L is no probability and no edge** (decided 2026-12-01): it stands apart,
 *   and its note says what it is.
 * - **A number has a value or a reason,** never both; `estimated` and `unreliable` have their
 *   notes. The replica's POP and P50 are written as the platform writes them: a whole percent, and
 *   what would round to 100 or to 0 capped, "> 99.5 %" and "< 0.5 %" (`tt` has seen the first on the
 *   platform and reads the second; WP-1.7R, part 3b). */
import {
  type Probability,
  ProbabilityKind,
  ProbabilityLevel,
} from '../../gen/s3t/wire/v1/ticket_pb'
import { fixed } from '../chain/figures'
import { count, dateTime, timeZoned } from '../format'
import { MARKET_IMPLIED } from './live'
import { dollars } from './panel'

export { MARKET_IMPLIED }
export const REPLICA = 'tastytrade_replica'

/** The models of the switch, in its order. */
export const MODELS = [MARKET_IMPLIED, REPLICA] as const
export type Model = (typeof MODELS)[number]

/** What a model is called on the screen (product definition 6.4). */
export function modelName(model: string): string {
  return model === MARKET_IMPLIED
    ? 'Market-implied'
    : model === REPLICA
      ? 'Platform replica'
      : model
}

const KIND_NAMES: Record<ProbabilityKind, string> = {
  [ProbabilityKind.UNSPECIFIED]: 'Number',
  [ProbabilityKind.POP]: 'POP',
  [ProbabilityKind.P50]: 'P50',
  [ProbabilityKind.CVAR]: 'CVaR 5 %',
  [ProbabilityKind.EXPECTED_PL]: 'Expected P/L at expiry',
  [ProbabilityKind.BELOW]: 'Below',
  [ProbabilityKind.TOUCH]: 'Touch',
}

export function kindName(kind: ProbabilityKind): string {
  return KIND_NAMES[kind]
}

const SHORT_NAMES: Record<ProbabilityKind, string> = {
  ...KIND_NAMES,
  [ProbabilityKind.CVAR]: 'CVaR',
  [ProbabilityKind.EXPECTED_PL]: 'E[P/L]',
}

/** The name of a number in the ticket's compact row: POP, CVaR, E[P/L], P50 (decided
 * 2026-12-11: "E[P/L]", not "Exp P/L"). The whole name is `fullName`, in its title. */
export function shortName(kind: ProbabilityKind): string {
  return SHORT_NAMES[kind]
}

/** The mark of a number's model in the compact row (decided by the owner 2026-12-11, with the
 * plan of WP-1.7S S3): a small tag after each name, MI or PR. Each number names its model
 * (GEN-06); its title and its name for a screen reader say the model's whole name. */
export function modelTag(model: string): string {
  return model === MARKET_IMPLIED ? 'MI' : model === REPLICA ? 'PR' : model
}

const COMPACT_RANK: Partial<Record<ProbabilityKind, number>> = {
  [ProbabilityKind.POP]: 0,
  [ProbabilityKind.CVAR]: 1,
}

/** The main numbers in the order of the compact row: POP, CVaR, then the model's third (E[P/L]
 * of the market-implied model, P50 of the replica), so that a switch of the model changes only
 * the last place (decided 2026-12-11). */
export function compactOf(main: readonly Probability[]): Probability[] {
  return [...main].sort((a, b) => (COMPACT_RANK[a.kind] ?? 2) - (COMPACT_RANK[b.kind] ?? 2))
}

export interface Level {
  level: number
  of: ProbabilityLevel
  below: Probability | null
  touch: Probability | null
}

export interface ModelNumbers {
  model: string
  /** POP first, then the model's others but the levels, in the wire's order. */
  main: Probability[]
  /** The probabilities below and of touch, one entry per price, rising. */
  levels: Level[]
  /** The instant the numbers are about: the settlement of the first expiration. */
  horizonUs: number | undefined
}

/** The numbers of one model. */
export function numbersOf(list: readonly Probability[], model: string): ModelNumbers {
  const own = list.filter((p) => p.model === model)
  const levelled = (p: Probability) =>
    p.kind === ProbabilityKind.BELOW || p.kind === ProbabilityKind.TOUCH
  const main = own.filter((p) => !levelled(p))
  main.sort(
    (a, b) => Number(b.kind === ProbabilityKind.POP) - Number(a.kind === ProbabilityKind.POP),
  )
  const levels = new Map<string, Level>()
  for (const p of own.filter(levelled)) {
    if (p.level === undefined) continue
    const id = `${p.levelOf}|${p.level}`
    const level = levels.get(id) ?? { level: p.level, of: p.levelOf, below: null, touch: null }
    if (p.kind === ProbabilityKind.BELOW) level.below = p
    else level.touch = p
    levels.set(id, level)
  }
  const rising = [...levels.values()].sort((a, b) => a.level - b.level || a.of - b.of)
  const horizonUs = own.find((p) => p.horizonUs !== undefined)?.horizonUs
  return { model, main, levels: rising, horizonUs }
}

/** A percentage with a fixed count of decimals: `62.4 %`. */
function percent(value: number, decimals: number): string {
  return `${fixed(value, decimals)} %`
}

/** The value of a number as the column writes it; empty without one (the reason stands there). */
export function numberText(p: Probability): string {
  const value = p.value
  if (value === undefined || Number.isNaN(value)) return ''
  switch (p.kind) {
    case ProbabilityKind.POP:
    case ProbabilityKind.P50:
      if (p.model === REPLICA) {
        return value >= 99.5 ? '> 99.5 %' : value < 0.5 ? '< 0.5 %' : percent(value, 0)
      }
      return percent(value, 1)
    case ProbabilityKind.CVAR:
    case ProbabilityKind.EXPECTED_PL:
      return dollars(value)
    default:
      return percent(value, 1)
  }
}

/** A cell of the levels: a probability with one decimal and no sign, or a dash. */
export function levelCell(p: Probability | null, above = false): string {
  if (p === null || p.value === undefined || Number.isNaN(p.value)) return '—'
  return fixed(above ? 100 - p.value : p.value, 1)
}

/** What a level is: a short strike (S) or a breakeven (B). */
export function levelMark(of: ProbabilityLevel): string {
  return of === ProbabilityLevel.STRIKE ? 'S' : of === ProbabilityLevel.BREAKEVEN ? 'B' : ''
}

export function levelWords(of: ProbabilityLevel): string {
  return of === ProbabilityLevel.STRIKE
    ? 'a short strike'
    : of === ProbabilityLevel.BREAKEVEN
      ? 'a breakeven'
      : 'a price'
}

/** The times of a number, for its details: its data, the broker's figures it rests on, its fit,
 * its paths. In the zone that the person chose (UI-12). */
export function timesOf(p: Probability, zone: string): string[] {
  const times = [`Data of ${dateTime(p.dataTimeUs, zone)}`]
  if (p.ivTimeUs !== undefined)
    times.push(`The broker's IV figures of ${dateTime(p.ivTimeUs, zone)}`)
  if (p.fitAtUs !== undefined) {
    const unconfirmed =
      (p.notLive ?? 0) > 0
        ? `, with ${p.notLive} of its quotes not confirmed since the stream came back`
        : ''
    times.push(`The smile fitted with the data of ${timeZoned(p.fitAtUs, zone)}${unconfirmed}`)
  }
  if (p.paths !== undefined) {
    times.push(`${count(p.paths)} paths${p.seed !== undefined ? `, seed ${p.seed}` : ''}`)
  }
  return times
}

/** The assumptions of a model's numbers, each once, in their order: they are mostly the same for
 * every number of a model. */
export function assumptionsOf(numbers: readonly Probability[]): string[] {
  const seen = new Set<string>()
  for (const p of numbers) for (const line of p.assumption) seen.add(line)
  return [...seen]
}

/** The notes of a set of numbers, each once. */
export function notesOf(numbers: readonly Probability[]): string[] {
  const seen = new Set<string>()
  for (const p of numbers) for (const line of p.note) seen.add(line)
  return [...seen]
}

/** The name of a number with its model, for its accessible name and title: every number says
 * whose it is. */
export function fullName(p: Probability): string {
  return `${kindName(p.kind)}, ${modelName(p.model).toLowerCase()}`
}

/** The title of a number: its whole name and its value, or why it has none, the instant it is
 * about, why it is not live (`why`, the words of the store's state), its marks and its notes.
 * `above`: of the probability above a price, which is the rest of the one below. */
export function numberTitle(
  p: Probability,
  why: string | undefined,
  zone: string,
  above = false,
): string {
  const has = numberText(p) !== ''
  const text = has && above ? percent(100 - (p.value ?? NaN), 1) : numberText(p)
  const name = above ? `Above, ${modelName(p.model).toLowerCase()}` : fullName(p)
  const parts = [text === '' ? name : `${name}: ${text}`]
  if (text === '' && p.reason !== '') parts.push(`no value: ${p.reason}`)
  if (p.horizonUs !== undefined) parts.push(`at ${dateTime(p.horizonUs, zone)}, the first expiry`)
  if (why) parts.push(why)
  if (p.estimated) parts.push('an input is an estimate')
  if (p.unreliable) parts.push('the model is weak here')
  for (const note of p.note) parts.push(note)
  return parts.join('. ')
}
