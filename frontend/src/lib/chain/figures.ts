/** The rules of the chain that are figures and words (WB-01 to WB-03): which expiration opens
 * first, where the money is, how a date and a number are written.
 *
 * Decided with the plan of WP-1.5, part 1 (2026-12-04; requirements, section 3):
 *
 * - **Days to an expiration** are calendar days from the New York date of the data to the date of
 *   the expiration.
 * - **The first open expiration** is the one nearest 45 days (WB-01), of the standard roots; of
 *   two equally near the earlier; of an AM-settled and a PM-settled one of the same day the PM.
 * - **The money of an expiration is its forward** (the chain package, items 4 and 11: the rows'
 *   IV, the expected move and a window without a range are all placed by it), and the spot while
 *   it has none. What marks the money says which of the two it is. */
import type { ChainExpiration, ChainHead } from '../../gen/s3t/wire/v1/chain_pb'
import { MISSING, rounded } from '../format'
import { MARKET_ZONE } from '../zones'

export const TARGET_DAYS = 45

const dayIn = new Intl.DateTimeFormat('en-CA', {
  timeZone: MARKET_ZONE,
  year: 'numeric',
  month: '2-digit',
  day: '2-digit',
})

/** The New York date of an instant in microseconds: `2026-11-20`. */
export function marketDate(us: number): string {
  return dayIn.format(new Date(us / 1000))
}

function dayNumber(date: string): number {
  const [y, m, d] = date.split('-').map(Number)
  return Date.UTC(y, m - 1, d) / 86_400_000
}

/** Calendar days from one date to another, both as `2026-11-20`. */
export function daysBetween(from: string, to: string): number {
  return Math.round(dayNumber(to) - dayNumber(from))
}

/** The key of the expiration that opens first, or null when there is none. */
export function nearestTarget(
  expirations: readonly ChainExpiration[],
  today: string,
  target = TARGET_DAYS,
): string | null {
  const standard = expirations.filter((e) => e.standard)
  let best: ChainExpiration | null = null
  let bestDistance = Infinity
  for (const e of standard.length > 0 ? standard : expirations) {
    const distance = Math.abs(daysBetween(today, e.date) - target)
    const nearer =
      distance < bestDistance ||
      (distance === bestDistance &&
        best !== null &&
        (e.date < best.date ||
          (e.date === best.date && e.settlement === 'pm' && best.settlement !== 'pm')))
    if (nearer) {
      best = e
      bestDistance = distance
    }
  }
  return best?.key ?? null
}

export interface Money {
  value: number
  /** What the value is: the forward of the expiration, or the price of the underlying. */
  source: 'forward' | 'spot'
}

/** The money of an expiration, or null while neither a forward nor a price is there. */
export function moneyOf(expiration: ChainExpiration, head: ChainHead | null): Money | null {
  if (expiration.forward !== undefined && !Number.isNaN(expiration.forward)) {
    return { value: expiration.forward, source: 'forward' }
  }
  if (head?.spot !== undefined && !Number.isNaN(head.spot)) {
    return { value: head.spot, source: 'spot' }
  }
  return null
}

/** The row that the line of the money lies above: the first strike at or above the money. It is
 * the number of strikes below the money, so 0 puts the line above the first row and the count of
 * the strikes below the last. */
export function moneyRow(strike: Float64Array, money: number): number {
  let low = 0
  let high = strike.length
  while (low < high) {
    const mid = (low + high) >> 1
    if (strike[mid] < money) low = mid + 1
    else high = mid
  }
  return low
}

/** Where an expiration stands against its last trading instant (decided 2026-12-04, item 16):
 * `closed` after it, `last day` on the New York date of it before it, else null: the row then
 * says nothing, and the instant is in its details. */
export function lastTrading(
  stopsUs: number | undefined,
  nowUs: number | undefined,
  today: string,
): 'closed' | 'last day' | null {
  if (stopsUs === undefined || nowUs === undefined || Number.isNaN(stopsUs)) return null
  if (nowUs >= stopsUs) return 'closed'
  return today !== '' && marketDate(stopsUs) === today ? 'last day' : null
}

const KINDS: Record<string, string> = {
  regular: 'M',
  weekly: 'W',
  quarterly: 'Q',
  end_of_month: 'EOM',
}

/** The kind of an expiration in the list: M, W, Q, EOM, or nothing for another kind. */
export function kindText(kind: string): string {
  return KINDS[kind] ?? ''
}

const KIND_WORDS: Record<string, string> = {
  regular: 'monthly',
  weekly: 'weekly',
  quarterly: 'quarterly',
  end_of_month: 'end of month',
}

export function kindWords(kind: string): string {
  return KIND_WORDS[kind] ?? ''
}

const plain = new Map<number, Intl.NumberFormat>()

/** A number with a fixed count of decimals and no grouping (UI-07): the columns of the chain are
 * narrow, and a price is read by its digits. By the page's one rule of rounding (`rounded`). */
export function fixed(x: number | null | undefined, decimals: number): string {
  if (x === null || x === undefined || Number.isNaN(x)) return MISSING
  let format = plain.get(decimals)
  if (format === undefined) {
    format = new Intl.NumberFormat('en-US', {
      minimumFractionDigits: decimals,
      maximumFractionDigits: decimals,
      useGrouping: false,
    })
    plain.set(decimals, format)
  }
  return format.format(rounded(x, decimals))
}

/** An IV as a percentage with one decimal, without the sign: 18.9. */
export function ivText(iv: number | null | undefined): string {
  return iv === null || iv === undefined ? MISSING : fixed(iv * 100, 1)
}

/** A strike as it is listed: 600, 612.5. */
export function strikeText(strike: number): string {
  return String(strike)
}
