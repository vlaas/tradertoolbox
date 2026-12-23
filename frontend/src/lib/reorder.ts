/** Another order of rows (WP-1.8, part 5; decided 2026-12-23, P6): of the entries of a watchlist and of the
 * lists themselves. Plain functions on keys, never on numbers of rows; `lib/drag.svelte.ts` does the
 * drag, and the screen makes one request of a drop or of a press of a key. */

/** The keys with `key` put before `before`, or at the end where that is null. Null where nothing
 * changes, and where one of the two is not there. */
export function putBefore(
  keys: readonly string[],
  key: string,
  before: string | null,
): string[] | null {
  if (!keys.includes(key) || (before !== null && !keys.includes(before))) return null
  if (before === key) return null
  const rest = keys.filter((one) => one !== key)
  const at = before === null ? rest.length : rest.indexOf(before)
  const next = [...rest.slice(0, at), key, ...rest.slice(at)]
  return next.every((one, i) => one === keys[i]) ? null : next
}

/** The keys with `key` moved by `by` places, not past the ends; null where it does not move. */
export function moveBy(keys: readonly string[], key: string, by: number): string[] | null {
  const at = keys.indexOf(key)
  if (at < 0) return null
  const to = Math.max(0, Math.min(keys.length - 1, at + by))
  if (to === at) return null
  const next = keys.filter((one) => one !== key)
  next.splice(to, 0, key)
  return next
}

/** Where a row lands that is let go at `y`: the number of the row it is put before, from the middles of
 * the rows in their order; the number of rows for the end. */
export function landing(middles: readonly number[], y: number): number {
  const at = middles.findIndex((middle) => y < middle)
  return at < 0 ? middles.length : at
}
