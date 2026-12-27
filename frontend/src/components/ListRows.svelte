<script lang="ts">
  // The rows of a watchlist (WB-09; WP-1.8, part 4, P4; decided 2026-12-19: product definition 6.3).
  // One component for every place that shows a list: the symbol box's pop-up, and the screen
  // "Watchlists" (part 5). It takes the list's id and what a click on a row does, and knows no
  // `Following`: it holds the list's subscription of `quotes` while it is shown (`ListQuotes`).
  //
  // - **A row** shows the symbol, the last price, its change in percent against the previous close,
  //   bid, ask, the broker's IV rank and the next earnings date. A value that is not live is muted
  //   (UI-05, the quote list's rule); a quoted symbol without data says why in place of its values.
  //   One that has no quote yet, because its instrument is still read or none came, says that in place
  //   of its prices, after a second; its rank and its earnings date are read before it. Where the
  //   broker's metrics give none, the titles say why (`MetricRows.missing`; WP-1.8R, session 2). A price
  //   that its column cuts has the whole figure as title.
  // - **An index has no bid and no ask,** as in the top line and by its functions (`lib/topquote.ts`): a
  //   dash that says why, and the row is judged live by the trade alone. What an index is, the list's
  //   entry says by its kind.
  // - **An entry that is not quoted** (a future, an option, crypto) is muted, says its kind and "not
  //   shown yet", and is no choice: it asks for nothing (decision 12 of the scope).
  // - The rows are the options of a listbox: the keys are those of whoever holds it (the box's, by
  //   `aria-activedescendant`), and the choosable rows are given back by `choices`.
  // - **For the screen "Watchlists"** (part 5; decided 2026-12-23, P11), four properties that the
  //   pop-up does not give: `onkey` makes the listbox a stop of the Tab key with keys of its own;
  //   `tools` draws the screen's controls of an entry beside its row, outside the listbox, which may
  //   hold no buttons, and from the same entries, so that they are always those of their row; `shown`
  //   gives the store back, so that an edit is made from what is shown; `onopen` is a double click on
  //   a quoted row (the owner's look, 2026-12-23), whose second click is then no choice of its own.
  import type { Snippet } from 'svelte'
  import {
    changeWords,
    cutTitle,
    earningsWords,
    type Entry,
    metricsSaid,
    rankWords,
    unquotedWords,
    unreadWords,
  } from '../lib/listrows'
  import { marketDate } from '../lib/chain/figures'
  import { decimal } from '../lib/format'
  import type { Choice } from '../lib/search'
  import { receiptsOf, sideOf } from '../lib/topquote'
  import { shownZone } from '../stores/settings.svelte'
  import { status } from '../stores/status.svelte'
  import { ListQuotes } from '../stores/watchlists.svelte'

  let {
    list,
    id,
    onchoose,
    active = null,
    choices = $bindable([]),
    onkey,
    onopen,
    tools,
    shown = $bindable(),
  }: {
    /** The id of the list. */
    list: string
    /** The id of the listbox. */
    id: string
    /** A click on a quoted row. */
    onchoose: (symbol: string) => void
    /** The row that the keys made active; null for none. */
    active?: string | null
    /** The rows that can be chosen, in their order. */
    choices?: Choice[]
    /** The keys of the listbox where it is a stop of its own; not given: the holder's. */
    onkey?: (event: KeyboardEvent) => void
    /** A double click on a quoted row; its first click was given to `onchoose`. */
    onopen?: (symbol: string) => void
    /** The controls of an entry, drawn beside its row. */
    tools?: Snippet<[Entry]>
    /** The list's store while it is held. */
    shown?: ListQuotes
  } = $props()

  let store = $state.raw<ListQuotes>()
  /** The id as a value: an effect that reads the property runs again whenever the holder's list is told
   * anew, also with the same id, and would then ask for the rows anew at every edit of any list. */
  const listId = $derived(list)
  $effect(() => {
    const one = new ListQuotes(listId)
    store = one
    shown = one
    return () => one.close()
  })

  const view = $derived(store?.view)
  /** The New York date of the data, for the days to an earnings date. */
  const today = $derived(status.current ? marketDate(status.current.dataTimeUs) : '')
  const entries = $derived(view?.entries ?? [])
  const rowId = (i: number) => `${id}-${i}`
  const activeAt = $derived(active === null ? -1 : entries.findIndex((e) => e.symbol === active))

  $effect(() => {
    choices = entries.flatMap((e, i) => (e.quoted ? [{ symbol: e.symbol, id: rowId(i) }] : []))
  })

  function noteOf(symbol: string): string | null {
    return view?.quotes.notes.find((n) => n.symbol === symbol)?.text ?? null
  }

  function clicked(event: MouseEvent, entry: Entry): void {
    if (entry.quoted && !(onopen && event.detail > 1)) onchoose(entry.symbol)
  }

  function pressed(event: MouseEvent): void {
    if (onopen && event.detail > 1) event.preventDefault() // no text is selected by a double click
  }
</script>

<div class="rows" data-testid="list-rows">
  <div class="row head" aria-hidden="true">
    <span>Symbol</span><span class="n">Last</span><span class="n">Chg %</span><span class="n"
      >Bid</span
    ><span class="n">Ask</span><span class="n" title="The broker's IV rank">IVR</span><span
      class="n">Earnings</span
    >
  </div>
  <div class:beside={tools !== undefined}>
    <div
      role="listbox"
      {id}
      aria-label="Watchlist {view?.name ?? ''}"
      tabindex={onkey ? 0 : undefined}
      aria-activedescendant={onkey && activeAt >= 0 ? rowId(activeAt) : undefined}
      onkeydown={onkey}
    >
      {#each entries as entry, i (entry.symbol)}
        {@const q = view?.quotes.rows.get(entry.symbol)}
        {@const state = store?.rowState(receiptsOf(q, entry.kind)) ?? 'none'}
        {@const note = entry.quoted ? noteOf(entry.symbol) : null}
        {@const m = view?.metrics.get(entry.symbol)}
        {@const unread = unreadWords(m?.missing ?? '', entry.symbol)}
        {@const rank = unread ?? rankWords(m?.rank, m?.rankAtUs, entry.symbol, shownZone())}
        {@const earnings =
          unread ?? earningsWords(m?.earnings ?? null, m?.earningsTime ?? null, today)}
        {@const last = decimal(q?.last)}
        {@const bid = sideOf(entry.symbol, entry.kind, q?.bid, 8)}
        {@const ask = sideOf(entry.symbol, entry.kind, q?.ask, 8)}
        {@const change = changeWords(q?.last ?? null, q?.prevClose ?? null)}
        {@const said = !entry.quoted
          ? unquotedWords(entry.kind)
          : state === 'none' && note !== null
            ? note
            : null}
        {@const waits = said === null && state === 'none'}
        <!-- svelte-ignore a11y_click_events_have_key_events: the keys are those of whoever holds the list -->
        <div
          id={rowId(i)}
          class="row"
          class:active={active === entry.symbol}
          class:muted={!entry.quoted}
          class:stale={entry.quoted && state !== 'live'}
          role="option"
          tabindex="-1"
          aria-selected={active === entry.symbol}
          aria-disabled={!entry.quoted}
          aria-label={said !== null
            ? `${entry.symbol}: ${said}`
            : `${entry.symbol}: ${waits ? 'no quote yet' : `last ${last}, change ${change}, bid ${bid.text}, ask ${ask.text}`}, ${metricsSaid(m, rank.short, earnings.short)}`}
          data-symbol={entry.symbol}
          data-state={entry.quoted ? state : 'unquoted'}
          onmousedown={pressed}
          onclick={(event) => clicked(event, entry)}
          ondblclick={() => entry.quoted && onopen?.(entry.symbol)}
        >
          <span class="symbol mono" title={entry.symbol.length > 7 ? entry.symbol : undefined}
            >{entry.symbol}</span
          >
          {#if said !== null}
            <span class="said" data-col="said" title={said}>{said}</span>
          {:else}
            {#if waits}
              <span class="waits" data-col="waits">no quote yet</span>
            {:else}
              <span class="n mono" data-col="last" title={cutTitle(last, 9)}>{last}</span>
              <span class="n mono" data-col="change" title={cutTitle(change, 7)}>{change}</span>
              <span class="n mono" data-col="bid" title={bid.title}>{bid.text}</span>
              <span class="n mono" data-col="ask" title={ask.title}>{ask.text}</span>
            {/if}
            <span class="n mono" data-col="rank" title={rank.whole}>{rank.short}</span>
            <span class="n" data-col="earnings" title={earnings.whole}>{earnings.short}</span>
          {/if}
        </div>
      {/each}
    </div>
    {#if tools}
      <div>
        {#each entries as entry (entry.symbol)}
          <div class="tools" data-tools={entry.symbol}>{@render tools(entry)}</div>
        {/each}
      </div>
    {/if}
  </div>
  {#if store?.refused}
    <p class="note" role="status">This list is not shown: {store.refused.reason}.</p>
  {:else if store?.fresh && entries.length === 0}
    <p class="note">This list is empty.</p>
  {/if}
  {#if view?.problem}
    <p class="note" role="status" data-testid="list-problem">
      The ranks and the earnings dates are missing: {view.problem}.
    </p>
  {/if}
</div>

<style>
  .row {
    display: grid;
    grid-template-columns: 64px 72px 58px 66px 66px 34px 116px;
    gap: 8px;
    align-items: center;
    height: 24px;
    padding: 0 var(--space-4) 0 calc(var(--space-4) - 2px);
    white-space: nowrap;
    border-left: 2px solid transparent;
  }
  /* The rows and the controls of each, of one height, so that they stand level. */
  .beside {
    display: flex;
  }
  .beside > [role='listbox'] {
    flex: none;
  }
  .tools {
    display: flex;
    gap: var(--space-2);
    align-items: center;
    height: 24px;
  }
  .head {
    height: 20px;
    color: var(--muted);
    font-size: 11px;
  }
  [role='option'] {
    cursor: pointer;
  }
  [role='option']:hover {
    background: var(--pointed);
  }
  [role='option'].active {
    background: var(--range);
  }
  [role='option'].active {
    border-left-color: var(--accent);
  }
  .row.muted,
  .row.stale > .n {
    color: var(--muted);
  }
  /* Where the listbox has the keys (`onkey`) the active row shows the focus: an outline around all the
     rows is cut by the area that they scroll in. */
  [role='listbox']:focus-visible {
    outline: none;
  }
  [role='listbox']:focus-visible > [role='option'].active {
    outline: 2px solid var(--accent);
    outline-offset: -2px;
  }
  /* On the tint of the active row muted text would have 4.26:1 in the dark theme (axe, 2026-12-23): it
     is moved towards the text's colour there. */
  [role='option']:hover,
  [role='option'].active {
    --dim: color-mix(in srgb, var(--fg) 35%, var(--muted));
  }
  [role='option']:hover:is(.muted, .stale),
  [role='option'].active:is(.muted, .stale),
  [role='option']:hover:is(.muted, .stale) > :is(.n, .said, .waits),
  [role='option'].active:is(.muted, .stale) > :is(.n, .said, .waits) {
    color: var(--dim);
  }
  .row.muted {
    cursor: default;
  }
  .symbol {
    overflow: hidden;
    font-weight: 600;
    text-overflow: ellipsis;
  }
  .n {
    overflow: hidden;
    text-align: right;
    text-overflow: ellipsis;
  }
  /* The date with its days, "2026-11-29 (9d)", in the type of the notes. */
  [data-col='earnings'] {
    font-size: 12px;
  }
  .said {
    grid-column: 2 / -1;
    overflow: hidden;
    color: var(--muted);
    font-size: 12px;
    text-overflow: ellipsis;
  }
  /* Over the four prices. It waits a second, so that a list of known symbols does not flash it. */
  .waits {
    grid-column: 2 / 6;
    color: var(--muted);
    font-size: 12px;
    visibility: hidden;
    animation: waits 0s 1s forwards;
  }
  @keyframes waits {
    to {
      visibility: visible;
    }
  }
  .note {
    margin: var(--space-2) var(--space-4) 0;
    color: var(--muted);
    font-size: 12px;
  }
</style>
