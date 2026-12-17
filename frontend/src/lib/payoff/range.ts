/** How far the price axis of the payoff panel reaches (WB-17; decision D3).
 *
 * - **Auto** by default: from the lower to the higher of the strikes that count, the breakevens
 *   above zero and the money ± 2 expected moves of the first expiry, widened by a tenth of that
 *   span on each side, and rounded up on each side to a step of the ladder. It is asymmetric.
 * - **A moved control** sets a symmetric ±X % around the centre, X from the ladder.
 * - **The centre** is the price when the range was set; it is moved to the price only when the
 *   price has gone more than a quarter of the half-width from it, so that a tick asks no new grid.
 * - **Never zero:** the ladder ends at 90 %. The grid's prices round outward and start one step
 *   above zero at the least (`sizes.ts`). */
import { MISSING } from '../format'

/** Percent of the price on each side. */
export const LADDER = [1, 2, 3, 4, 5, 6, 8, 10, 12, 15, 20, 25, 30, 40, 50, 60, 75, 90] as const

/** The range as the person left it. */
export type Choice = { kind: 'auto' } | { kind: 'set'; percent: number }

export const AUTO: Choice = { kind: 'auto' }

/** Percent below and above the centre. */
export interface Spread {
  below: number
  above: number
}

export interface Bounds {
  low: number
  high: number
}

/** What auto is worked out from. */
export interface Around {
  /** The price the range is centred on. */
  centre: number
  /** The strikes of the option legs that count. */
  strikes: readonly number[]
  /** The breakevens of the payoff; a breakeven at zero is left out. */
  breakevens: readonly number[]
  /** The money ± 2 expected moves of the first expiry; null where the chain has none. */
  band: Bounds | null
}

/** The step of the ladder at or above `percent`; the last where none is. */
export function ladderUp(percent: number): number {
  return LADDER.find((step) => step >= percent - 1e-9) ?? LADDER[LADDER.length - 1]
}

/** The index of a step of the ladder, or of the step at or above a percent. */
export function ladderIndex(percent: number): number {
  return LADDER.indexOf(ladderUp(percent) as (typeof LADDER)[number])
}

/** How far auto reaches on each side, in steps of the ladder. */
export function autoSpread(around: Around): Spread {
  const { centre } = around
  const points = [centre, ...around.strikes, ...around.breakevens.filter((b) => b > 0)]
  if (around.band !== null) points.push(around.band.low, around.band.high)
  const finite = points.filter((p) => Number.isFinite(p))
  const lo = Math.min(...finite)
  const hi = Math.max(...finite)
  const margin = 0.1 * (hi - lo)
  return {
    below: ladderUp(Math.max(0, ((centre - (lo - margin)) / centre) * 100)),
    above: ladderUp(Math.max(0, ((hi + margin - centre) / centre) * 100)),
  }
}

/** The spread of a choice. */
export function spreadOf(choice: Choice, around: Around): Spread {
  if (choice.kind === 'set') return { below: choice.percent, above: choice.percent }
  return autoSpread(around)
}

/** The prices a spread reaches from its centre. */
export function boundsOf(centre: number, spread: Spread): Bounds {
  return { low: centre * (1 - spread.below / 100), high: centre * (1 + spread.above / 100) }
}

/** The centre after a move of the price: the same while the price stays within a quarter of the
 * half-width of the range, else the price. */
export function recentre(centre: number | null, price: number, bounds: Bounds | null): number {
  if (centre === null || bounds === null || !Number.isFinite(centre)) return price
  const quarter = (bounds.high - bounds.low) / 8
  return Math.abs(price - centre) > quarter ? price : centre
}

/** The control's words: "auto, −6 % / +9 %" or "±10 %"; "auto, —" without a price to count from
 * (no ticket), where auto reaches nowhere. */
export function rangeLabel(choice: Choice, spread: Spread | null): string {
  if (choice.kind === 'set') return `±${choice.percent} %`
  if (spread === null) return `auto, ${MISSING}`
  return `auto, −${spread.below} % / +${spread.above} %`
}

/** The control's value as it stands beside it (the owner, 2026-12-11): the percent alone, "±10 %",
 * or "−6/+9 %" where auto is asymmetric. That the range is auto is said by the control's style and
 * by `rangeLabel`, its words for a screen reader and its title. */
export function rangeShort(choice: Choice, spread: Spread | null): string {
  if (choice.kind === 'set') return `±${choice.percent} %`
  if (spread === null) return MISSING
  if (spread.below === spread.above) return `±${spread.below} %`
  return `−${spread.below}/+${spread.above} %`
}
