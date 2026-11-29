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
 * The basis is the `status` subscription's the same way: `open` means it is current. */

export interface LiveBasis {
  /** The connection is open, and the `status` subscription on it is current. */
  open: boolean
  /** `live_since_us` of the `status` received on the current connection; null when there is no
   * such `status` or it has none. */
  liveSinceUs: number | null
}

export const NOTHING_LIVE: LiveBasis = { open: false, liveSinceUs: null }

/** Whether a value received at `receivedUs` (null: there is none) is live. */
export function isLive(receivedUs: number | null, basis: LiveBasis): boolean {
  return (
    basis.open &&
    basis.liveSinceUs !== null &&
    receivedUs !== null &&
    receivedUs >= basis.liveSinceUs
  )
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
