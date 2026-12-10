/** What of a ticket is live (UI-05; decision 1 of 2026-12-05, WP-1.5R part 2): the live rule of
 * the quote list (`lib/live.ts`), on the receipts that the topic `ticket` states. Pure: the store
 * gives the basis and whether its subscription is current (`stores/ticket.svelte.ts`), and the
 * panel of WP-1.6 draws what this says.
 *
 * - **A leg** is judged by the receipt of what it shows: the quote of an option, the price of
 *   the underlying for stock. A leg without a receipt has no quote, and is neither live nor not.
 * - **An estimated leg** has its mid from the smile and states the time of that fit. It is
 *   judged by that time alone (decided 2026-12-06, detail 5 of the wire half), also when the fit
 *   counted quotes that were not live: that count is on the market-implied numbers. `estimated`
 *   names such a leg, so that a panel can mark it.
 * - **The totals** have one state for the block: not live when any leg or the price of the
 *   underlying is not. Their values are kept and muted, with one line that says how many legs.
 * - **A market-implied number** is judged by the time of its fit, as by a receipt, and it is not
 *   live while that fit counted quotes that were not live. So after every return of the stream
 *   it is not live until the next fit.
 * - **A number of the platform's replica** reads the broker's figures of the legs: it goes with
 *   the totals.
 * - **The totals are of the legs that count** (`counts`, `lib/ticket/step.ts`; WP-1.6Z). A leg at
 *   zero or left out has its row and its own state there, and no part in a figure: its quote
 *   does not make the totals or a number not live, and it is none of the legs that the line
 *   counts. */
import { isLive, type LiveBasis, receiptOf, type RowState } from '../live'
import { counts } from './step'

export const MARKET_IMPLIED = 'market_implied'

function stateOf(receivedUs: number | undefined, basis: LiveBasis, current: boolean): RowState {
  const received = receiptOf(receivedUs)
  if (received === null) return 'none'
  return current && isLive(received, basis) ? 'live' : 'stale'
}

export interface LegLive {
  state: RowState
  /** Its mid is read from the smile: the state is that of the fit's time. */
  estimated: boolean
}

export function legLive(
  leg: { receivedUs?: number; estimated: boolean },
  basis: LiveBasis,
  current: boolean,
): LegLive {
  return { state: stateOf(leg.receivedUs, basis, current), estimated: leg.estimated }
}

export interface TotalsLive {
  /** `none`: no leg and no price has a receipt. */
  state: RowState
  /** The legs that count: those that the figures are of. */
  legs: number
  /** Those of them that have a receipt, and those of them that are not live. */
  quoted: number
  notLive: number
  /** The price of the underlying. */
  spot: RowState
}

export function totalsLive(
  ticket: {
    leg: readonly { receivedUs?: number; quantity: number; out?: boolean }[]
    spotReceivedUs?: number
  },
  basis: LiveBasis,
  current: boolean,
): TotalsLive {
  const legs = ticket.leg.filter(counts).map((leg) => stateOf(leg.receivedUs, basis, current))
  const spot = stateOf(ticket.spotReceivedUs, basis, current)
  const quoted = legs.filter((state) => state !== 'none').length
  const notLive = legs.filter((state) => state === 'stale').length
  const state =
    notLive > 0 || spot === 'stale' ? 'stale' : quoted > 0 || spot === 'live' ? 'live' : 'none'
  return { state, legs: legs.length, quoted, notLive, spot }
}

/** The line of totals that are not live, while the stream has a session: how many of the legs
 * that count the session has not confirmed. `since`: when the session began, as a time with its
 * zone. Null when the totals are live, or have nothing to judge. */
export function totalsLine(totals: TotalsLive, since: string): string | null {
  if (totals.state !== 'stale') return null
  const legs = totals.legs
  const tail = `not confirmed since the stream came back at ${since}`
  if (totals.notLive === 0) return `The price of the underlying is ${tail}`
  const count = `${totals.notLive} of ${legs} ${legs === 1 ? 'leg' : 'legs'}`
  return totals.spot === 'stale'
    ? `${count} and the price of the underlying ${tail}`
    : `${count} ${tail}`
}

/** The state of one number of a ticket's probabilities. */
export function numberLive(
  number: { model: string; fitAtUs?: number; notLive?: number },
  totals: TotalsLive,
  basis: LiveBasis,
  current: boolean,
): RowState {
  if (number.model !== MARKET_IMPLIED) return totals.state
  const fit = stateOf(number.fitAtUs, basis, current)
  return fit === 'live' && (number.notLive ?? 0) > 0 ? 'stale' : fit
}
