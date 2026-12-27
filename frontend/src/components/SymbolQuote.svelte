<script lang="ts">
  // The quote of the workbench's symbol in the top line (WB-18; WP-1.8Q; product definition 6.3, "Decided
  // 2026-12-26"): Last, Chg %, Bid, Ask and the broker's IV rank. Its words are `lib/topquote.ts`.
  //
  // - **A subscription of its own** of the topic `quotes`, one symbol, while the component is there: the
  //   quote, the trade and the summary, of which an open chain has the first two already (SUB-05). It
  //   begins once the chain's head names the kind of the symbol: one that the broker does not know asks
  //   for nothing, and the two numbers of an index's quote are not shown for a moment as prices. A hidden
  //   page gives it up, as every subscription of `quotes`.
  // - **Two lines, the label over its figure, all five alike,** at the right end of their columns, which
  //   are of one width but the rank's: they stand at even distances (the owner's look, 2026-12-27; Last
  //   and IVR stood in one line, larger, and the distances were uneven).
  // - **Every figure has a place of fixed width,** with a dash until it comes, so nothing moves when a
  //   figure changes its width or the symbol changes.
  // - **Not live (UI-05):** the figures of the stream are muted together, as in a list's row, and the title
  //   of Last says why. The rank is no value of the stream: its title has its time.
  import { unconfirmedWords } from '../lib/chain/cells'
  import { timeZoned } from '../lib/format'
  import { rankWords } from '../lib/listrows'
  import { PLACES, receiptsOf, topQuote } from '../lib/topquote'
  import type { ChainStore } from '../stores/chain.svelte'
  import { QuoteList } from '../stores/quotes.svelte'
  import { shownZone } from '../stores/settings.svelte'

  let { chain }: { chain: ChainStore | undefined } = $props()

  const symbol = $derived(chain?.underlying ?? '')
  const kind = $derived(chain?.head?.kind ?? '')
  /** The symbol to ask: a value, so that a new head of the same chain asks nothing anew. */
  const asked = $derived(kind === '' ? '' : symbol)

  let quotes = $state.raw<QuoteList>()
  $effect(() => {
    if (asked === '') return
    const one = new QuoteList([asked])
    quotes = one
    return () => {
      quotes = undefined
      one.close()
    }
  })

  const row = $derived(quotes?.view.rows.get(symbol))
  const judged = $derived(quotes?.rowState(receiptsOf(row, kind)) ?? 'none')
  const notLive = $derived(
    quotes === undefined
      ? ''
      : quotes.reason !== null
        ? `Not live: ${quotes.reason}`
        : unconfirmedWords(timeZoned(quotes.liveSinceUs, shownZone())),
  )
  const figures = $derived(
    topQuote({
      symbol,
      kind,
      row,
      note: quotes?.view.notes.find((one) => one.symbol === symbol)?.text ?? null,
      state: judged,
      notLive,
      spot: chain?.head?.spot,
      spotSource: chain?.head?.spotSource ?? '',
    }),
  )
  /** The broker's IV rank of the underlying, named as the broker's with its time (GEN-06, UI-12;
   * decided 2026-12-19, decision 11; its words with the plan of WP-1.8, part 4, P5). Rounded to a whole
   * number and not cut above 100. */
  const rank = $derived(
    chain?.head
      ? rankWords(chain.head.brokerIvRank, chain.head.brokerIvRankAtUs, symbol, shownZone())
      : { short: '—', whole: 'IV rank: not available yet' },
  )
</script>

<div
  class="quote"
  class:old={judged !== 'live'}
  role="group"
  aria-label={symbol === '' ? 'Quote' : `Quote of ${symbol}`}
  data-testid="quote"
  data-state={judged}
  style:--price="{PLACES.price}ch"
  style:--rank="{PLACES.rank}ch"
>
  <span
    class="one"
    data-testid="last"
    data-old={judged === 'stale' ? true : undefined}
    title={figures.last.title}
  >
    <span class="muted">Last</span>
    <span class="mono figure" data-col="last">{figures.last.text}</span>
  </span>
  <span class="one">
    <span class="muted">Chg %</span>
    <span class="mono figure" data-col="change" title={figures.change.title}
      >{figures.change.text}</span
    >
  </span>
  <span class="one">
    <span class="muted">Bid</span>
    <span class="mono figure" data-col="bid" title={figures.bid.title}>{figures.bid.text}</span>
  </span>
  <span class="one">
    <span class="muted">Ask</span>
    <span class="mono figure" data-col="ask" title={figures.ask.title}>{figures.ask.text}</span>
  </span>
  <span class="one" title={rank.whole} data-testid="rank">
    <span class="muted">IVR</span>
    <span class="mono figure rank" data-col="rank">{rank.short}</span>
  </span>
</div>

<style>
  .quote {
    display: flex;
    flex: none;
    gap: var(--space-3);
    white-space: nowrap;
  }
  .one {
    display: flex;
    flex-direction: column;
    align-items: flex-end;
    font-size: 10px;
    line-height: 12px;
  }
  /* A place of its characters at its own size (`PLACES`). */
  .figure {
    width: var(--price);
    overflow: hidden;
    font-size: 13px;
    line-height: 15px;
    text-align: right;
    text-overflow: ellipsis;
  }
  .rank {
    width: var(--rank);
  }
  .old .figure:not(.rank) {
    color: var(--muted);
  }
</style>
