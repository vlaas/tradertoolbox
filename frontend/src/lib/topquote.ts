/** The quote of the workbench's symbol in the top line (WB-18; WP-1.8Q, decided 2026-12-26): what its
 * figures and their titles say. Plain functions of a row of the topic `quotes`, of the kind of the
 * symbol and of the price of the chain; the component is `SymbolQuote.svelte`.
 *
 * - **Last is the last trade,** as in a watchlist's row, and the change is counted from it. The chain
 *   can compute with another price, the middle of the quote of a stock or an ETF: the title names it.
 * - **An index has no bid and no ask.** The feed sends two numbers for some, which are no prices
 *   (market.proto, `QuoteRows.last`; note B, section 5): they are not shown, and an index is judged live
 *   by its trade alone. A watchlist's row holds to both by the same functions, `sideOf` and
 *   `receiptsOf` (`ListRows.svelte`).
 * - A figure longer than its place is cut there, and its title has it whole (`cutTitle`, the lists'
 *   rule). */
import { decimal, MISSING } from './format'
import { changeWords, cutTitle } from './listrows'
import type { RowState } from './live'
import type { QuoteRow } from './quoterows'

/** The characters that the places of the figures have room for; the widths of the component are made of
 * them. A price: "25,004.28", and the change the same, so that the columns are of one width. The rank,
 * "114", has three more than it needs: a price of six characters leaves three of its nine, and the
 * rank then stands as far from Ask as the prices from one another. */
export const PLACES = { price: 9, rank: 6 } as const

export interface Said {
  symbol: string
  /** `stock`, `etf` or `index`: the chain's word (`ChainHead.kind`). */
  kind: string
  row: QuoteRow | undefined
  /** Why the symbol has no data, in the backend's words. */
  note: string | null
  state: RowState
  /** Why the figures are not live, in the words of a title; read where the state is `stale`. */
  notLive: string
  /** The price that the chain computes with, and where it is from: `quote`, `trade` or `none`. */
  spot: number | undefined
  spotSource: string
}

export interface Figure {
  text: string
  title: string | undefined
}

const KINDS: Record<string, string> = { stock: 'a stock', etf: 'an ETF', index: 'an index' }

/** The receipts by which the quote is live or not (`lib/live.ts`, `rowState`): those of a list's row, but
 * of an index the trade's alone, since nothing of its quote is shown. */
export function receiptsOf(
  row: QuoteRow | undefined,
  kind: string,
): readonly (number | null | undefined)[] {
  if (row === undefined) return []
  return kind === 'index' ? [row.tradeReceivedUs] : [row.quoteReceivedUs, row.tradeReceivedUs]
}

function computesWith({ spot, spotSource }: Said): string {
  if (spotSource === 'quote') {
    return `The chain computes with ${decimal(spot)}, the middle of bid and ask.`
  }
  return spotSource === 'trade' ? 'The chain computes with it.' : 'The chain has no price.'
}

function lastTitle(said: Said, last: string): string {
  const { symbol, kind, note, state, notLive } = said
  if (state === 'none') return note === null ? 'No quote yet' : `No quote: ${note}`
  const whole = cutTitle(last, PLACES.price)
  const words =
    state === 'stale'
      ? notLive
      : last === MISSING
        ? `No last trade of ${symbol} yet. ${computesWith(said)}`
        : `Last trade of ${symbol}${KINDS[kind] ? `, ${KINDS[kind]}` : ''}. ${computesWith(said)}`
  return whole === undefined ? words : `${whole}. ${words}`
}

/** Bid or Ask as it is shown, in a place of `fits` characters: of an index a dash that says why. */
export function sideOf(
  symbol: string,
  kind: string,
  price: number | null | undefined,
  fits: number,
): Figure {
  if (kind === 'index') {
    return { text: MISSING, title: `${symbol} is an index: it has no bid and no ask` }
  }
  const text = decimal(price)
  return { text, title: cutTitle(text, fits) }
}

/** The figures of the quote but the broker's rank, which comes with the chain (`rankWords`). */
export function topQuote(said: Said): Record<'last' | 'change' | 'bid' | 'ask', Figure> {
  const { symbol, kind, row } = said
  const last = decimal(row?.last)
  const change = changeWords(row?.last ?? null, row?.prevClose ?? null)
  const against = `Against the previous close, ${decimal(row?.prevClose)}`
  const whole = cutTitle(change, PLACES.price)
  return {
    last: { text: last, title: lastTitle(said, last) },
    change: {
      text: change,
      title:
        change === MISSING ? undefined : whole === undefined ? against : `${whole}. ${against}`,
    },
    bid: sideOf(symbol, kind, row?.bid, PLACES.price),
    ask: sideOf(symbol, kind, row?.ask, PLACES.price),
  }
}
