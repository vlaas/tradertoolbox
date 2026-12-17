/** The marks of the payoff graph (WP-1.7): the strikes of the legs, the breakevens, the band of
 * the expected move, and the marks at the edges where the line at expiry goes on (WB-17;
 * decision D12).
 *
 * - **The strikes are of the legs that count**, filtered with `counts` (`lib/ticket/step.ts`), the
 *   one place of that rule on the page. Every figure comes from the backend; the marks only say
 *   where its figures lie.
 * - **Whether an edge mark shows is read from the grid's line and the legs**, not by comparing the
 *   grid with the evaluated ticket: the two are of different moments, and without an entered limit
 *   the line moves as the mids move. The number of the left mark is the payoff's `at_zero`. */
import type { ChainExpiration, ChainHead } from '../../gen/s3t/wire/v1/chain_pb'
import type { TicketLeg } from '../../gen/s3t/wire/v1/ticket_pb'
import { TicketRight } from '../../gen/s3t/wire/v1/ticket_pb'
import { moneyOf } from '../chain/figures'
import { dollars } from '../ticket/panel'
import { counts, signed } from '../ticket/step'

/** Dollars: a segment whose ends differ by less is flat (the values are cents). */
const FLAT = 0.005

/** One strike that legs that count lie on. */
export interface StrikeMark {
  strike: number
  /** "6000 −1C −1P": the calls first, as their edge stands on the left (`edgeVars`). */
  label: string
  /** The side of its calls and of its puts, for the edge of its mark; null for none. */
  call: Side | null
  put: Side | null
}

/** The side of the legs of one right on a strike; `mixed` with long and short ones, as of a
 * calendar. */
export type Side = 'long' | 'short' | 'mixed'

function sideWith(side: Side | null, quantity: number): Side {
  const own = quantity > 0 ? 'long' : 'short'
  return side === null || side === own ? own : 'mixed'
}

/** The edge of a strike's mark on the graph and of its row in the table (the owner, 2026-12-17): the
 * colour says the right, call or put, and its lightness the side, lighter for long and darker for
 * short, so that blue and purple are not read as long and short. With both rights the call is on the
 * left and the put on the right; long and short legs of one right split its edge, long above. The
 * custom properties are drawn by `.strike-edge` (`app.css`). */
export function edgeVars(mark: StrikeMark): string {
  const one = (place: 'left' | 'right', right: 'call' | 'put', side: Side) =>
    `--${place}-top: var(--${right}-${side === 'short' ? 'short' : 'long'}); ` +
    `--${place}-bottom: var(--${right}-${side === 'long' ? 'long' : 'short'})`
  const parts: string[] = []
  if (mark.call !== null) parts.push(one('left', 'call', mark.call))
  if (mark.put !== null) parts.push(one(mark.call === null ? 'left' : 'right', 'put', mark.put))
  return parts.join('; ')
}

/** A strike written as the chain writes it: no trailing zeros. */
export function strikeText(strike: number): string {
  return String(Math.round(strike * 1000) / 1000)
}

/** The strikes of the option legs that count, rising, each with the legs on it. */
export function strikeMarks(legs: readonly TicketLeg[]): StrikeMark[] {
  const by = new Map<
    number,
    { calls: string[]; puts: string[]; call: Side | null; put: Side | null }
  >()
  for (const leg of legs) {
    if (leg.stock || leg.strike === undefined || !counts(leg)) continue
    const call = leg.right === TicketRight.CALL
    const one = by.get(leg.strike) ?? { calls: [], puts: [], call: null, put: null }
    if (call) {
      one.calls.push(`${signed(leg.quantity)}C`)
      one.call = sideWith(one.call, leg.quantity)
    } else {
      one.puts.push(`${signed(leg.quantity)}P`)
      one.put = sideWith(one.put, leg.quantity)
    }
    by.set(leg.strike, one)
  }
  return [...by.entries()]
    .sort(([a], [b]) => a - b)
    .map(([strike, one]) => ({
      strike,
      label: `${strikeText(strike)} ${[...one.calls, ...one.puts].join(' ')}`,
      call: one.call,
      put: one.put,
    }))
}

/** The strikes of the option legs that count. */
export function strikesOf(legs: readonly TicketLeg[]): number[] {
  return strikeMarks(legs).map((mark) => mark.strike)
}

/** A mark at an edge of the graph. */
export interface EdgeMark {
  side: 'left' | 'right'
  text: string
  tone: 'profit' | 'loss' | null
  /** The line's value at that edge, for the height of the mark. */
  value: number
}

/** What the edge marks read. */
export interface EdgeInput {
  /** The grid's prices, rising. */
  prices: readonly number[]
  /** The line at expiry over them, without the shift. */
  expiry: readonly number[]
  profitUnlimited: boolean
  lossUnlimited: boolean
  /** Dollars at a price of zero (`payoff.at_zero`). */
  atZero: number | undefined
  strikes: readonly number[]
  breakevens: readonly number[]
}

function toneOf(value: number): 'profit' | 'loss' | null {
  return value > FLAT ? 'profit' : value < -FLAT ? 'loss' : null
}

/** The marks where the line at expiry leaves the graph still rising or falling (WB-17). */
export function edgeMarks(input: EdgeInput): EdgeMark[] {
  const { prices, expiry } = input
  const n = prices.length
  if (n < 2 || expiry.length !== n) return []
  const low = prices[0]
  const high = prices[n - 1]
  const tiny = 1e-9 * Math.max(1, high)
  const marks: EdgeMark[] = []

  // The right edge: unlimited by the payoff's flags; else a line that goes on, without a number.
  const last = expiry[n - 1]
  const rise = last - expiry[n - 2]
  if (input.profitUnlimited) {
    marks.push({ side: 'right', text: 'Profit unlimited ▸', tone: 'profit', value: last })
  } else if (input.lossUnlimited) {
    marks.push({ side: 'right', text: 'Loss unlimited ▸', tone: 'loss', value: last })
  } else if (rise > FLAT) {
    marks.push({ side: 'right', text: '▸ rises on', tone: 'profit', value: last })
  } else if (rise < -FLAT) {
    marks.push({ side: 'right', text: '▸ falls on', tone: 'loss', value: last })
  } else if (input.strikes.some((k) => k > high + tiny)) {
    marks.push({ side: 'right', text: '▸ strikes beyond the range', tone: null, value: last })
  }

  // The left edge: the value at a price of zero, where the line does not stay flat down to it.
  const first = expiry[0]
  const slope = expiry[1] - first
  const goesOn =
    Math.abs(slope) > FLAT ||
    input.strikes.some((k) => k < low - tiny) ||
    input.breakevens.some((b) => b < low - tiny)
  if (goesOn && input.atZero !== undefined && Number.isFinite(input.atZero)) {
    const atZero = input.atZero
    // Leftward the line falls where it rises to the right at the edge.
    const way = slope > FLAT ? 'falls to ' : slope < -FLAT ? 'rises to ' : ''
    const zero = input.breakevens.some((b) => Math.abs(b) <= tiny) ? ' · BE 0' : ''
    marks.push({
      side: 'left',
      text: `◂ ${way}${dollars(atZero)} at 0${zero}`,
      tone: toneOf(atZero),
      value: first,
    })
  }
  return marks
}

/** The band of the expected move of the first expiry: the money ± the expected move, as the
 * chain's tint is centred. Null where the chain has none. */
export interface Band {
  low: number
  high: number
  move: number
  method: string
}

export function bandOf(
  expiration: ChainExpiration | undefined,
  head: ChainHead | null,
): Band | null {
  if (expiration === undefined) return null
  const move = expiration.expectedMove
  if (move === undefined || !(move > 0)) return null
  const money = moneyOf(expiration, head)
  if (money === null) return null
  return {
    low: money.value - move,
    high: money.value + move,
    move,
    method: expiration.expectedMoveMethod,
  }
}

/** Rows for labels placed along an axis, so that no two of one row overlap: each label goes into
 * the first row where it clears the one before it, else into the row where it overlaps least.
 * Gives the row of each label, in the order given. */
export function stagger(
  labels: readonly { x: number; width: number }[],
  rows: number,
  gap = 4,
): number[] {
  const order = labels.map((_, i) => i).sort((a, b) => labels[a].x - labels[b].x)
  const ends = new Array<number>(Math.max(1, rows)).fill(Number.NEGATIVE_INFINITY)
  const found = new Array<number>(labels.length).fill(0)
  for (const i of order) {
    const left = labels[i].x - labels[i].width / 2
    let row = ends.findIndex((end) => end + gap <= left)
    if (row < 0) row = ends.indexOf(Math.min(...ends))
    found[i] = row
    ends[row] = labels[i].x + labels[i].width / 2
  }
  return found
}
