/** What is live (UI-05; decided 2026-11-27, requirements section 3, "Live or not").
 *
 * A row carries no mark. A quote or a trade is live when it was received at the `status`'s
 * `live_since_us` or later, and only while the connection is open and that `status` came on it.
 * Without a connection nothing is live, whatever the last `status` said. `prev_close` is a value
 * of the day and is not judged.
 *
 * The rule also asks the subscription that brought the value (WP-1.3R part 3; the review of
 * 2026-11-28): a value is live only while that subscription is current. What a subscription said
 * before the backend ended it, or before its topic changed, stays on the screen and is not live.
 * The basis is the `status` subscription's the same way: `open` means it is current.
 *
 * **One rule for every topic** (WP-1.5R, decision 1 of 2026-12-05): the chain and the ticket are
 * judged as the quote list is, from the receipts that their topics state. The base of the topic
 * stores asks this module (`stores/topic.svelte.ts`), and no screen has a rule of its own.
 * `reasonOf` says why nothing of a store is live, in the words of the screen. */
import type { SubscriptionState } from './connection'

export interface LiveBasis {
  /** The connection is open. */
  connected: boolean
  /** The connection is open, and the `status` subscription on it is current. */
  open: boolean
  /** `live_since_us` of the `status` received on the current connection; null when there is no
   * such `status` or it has none. */
  liveSinceUs: number | null
}

export const NOTHING_LIVE: LiveBasis = { connected: false, open: false, liveSinceUs: null }

/** A receipt as the columns of a topic hold it, where a number that is not there is NaN, or as
 * a field that is not set: null for none. */
export function receiptOf(us: number | null | undefined): number | null {
  return us === null || us === undefined || Number.isNaN(us) ? null : us
}

/** Whether a value received at `receivedUs` (null: there is none) is live. */
export function isLive(receivedUs: number | null, basis: LiveBasis): boolean {
  return (
    basis.open &&
    basis.liveSinceUs !== null &&
    receivedUs !== null &&
    receivedUs >= basis.liveSinceUs
  )
}

/** Why nothing that a subscription said is live, for the header of what shows it:
 *
 * - `ended`: the backend ended the subscription, or a message of it could not be read.
 * - `connection lost`: the page has no connection to the backend.
 * - `paused while hidden`: the backend ended it because the page was hidden; it is asked again
 *   when the page is shown.
 * - `waiting`: asked, and its first values have not come; or the `status` has not.
 * - `no stream`: the subscription is current, and the backend has no session of the broker's
 *   stream, so no value of it is confirmed.
 *
 * Null: its values are judged one by one, by their receipts (`isLive`). */
export type Reason = 'ended' | 'connection lost' | 'paused while hidden' | 'waiting' | 'no stream'

export function reasonOf(state: SubscriptionState, basis: LiveBasis): Reason | null {
  if (state === 'refused') return 'ended'
  if (!basis.connected) return 'connection lost'
  if (state === 'away') return 'paused while hidden'
  if (state !== 'current' || !basis.open) return 'waiting'
  return basis.liveSinceUs === null ? 'no stream' : null
}

/** A row's state: `none` when it has no received value, `live` when every received value is
 * live and the subscription that brought the row is current, `stale` otherwise. */
export type RowState = 'none' | 'live' | 'stale'

export function rowState(
  received: readonly (number | null)[],
  basis: LiveBasis,
  current: boolean,
): RowState {
  const there = received.filter((us): us is number => us !== null)
  if (there.length === 0) return 'none'
  return current && there.every((us) => isLive(us, basis)) ? 'live' : 'stale'
}
