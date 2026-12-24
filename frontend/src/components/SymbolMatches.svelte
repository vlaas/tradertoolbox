<script lang="ts">
  // The matches of a search as rows (WB-09; WP-1.8, part 4, P2): the application's own first
  // ("Yours"), the broker's under them, and what is said of the broker's part. Used by the symbol
  // box's pop-up, from which it was taken unchanged, and by "Add a symbol" of the screen "Watchlists"
  // (part 5, P11). It draws and says what is clicked: the text, the search and the keys are those of
  // whoever holds it.
  //
  // - What is a choice says the holder (`can`): the box opens a stock, an ETF or an index; a list
  //   takes any match that it does not have. A match that is no choice is muted.
  // - A kind that is not quoted says "not shown yet", whether it is a choice or not. `mark` adds a
  //   word of the holder's own.
  // - Without a text the matches are the symbols opened last.
  // - The rows are kept by their places and not by their symbols: a symbol that came twice would else end
  //   the list where it stands (the review of 2026-12-23).
  import type { SymbolRecord } from '../lib/api'
  import { type Choice, described, type Found, kindWord, opens } from '../lib/search'

  let {
    found,
    text,
    id,
    active,
    can,
    mark = () => null,
    onpick,
    choices = $bindable([]),
  }: {
    found: Found
    /** What is typed, trimmed; empty for the symbols opened last. */
    text: string
    /** The id of the listbox. */
    id: string
    /** The symbol that the keys made active; null for none. */
    active: string | null
    /** Whether a match can be chosen. */
    can: (match: SymbolRecord) => boolean
    /** A word on a match, beside its kind; null for none. */
    mark?: (match: SymbolRecord) => string | null
    onpick: (match: SymbolRecord) => void
    /** The rows that can be chosen, in their order. */
    choices?: Choice[]
  } = $props()

  const own = $derived(found.own)
  const broker = $derived(found.broker.state === 'answered' ? found.broker.matches : [])
  const ownId = $derived(`${id}-own`)
  const brokerId = $derived(`${id}-broker`)
  const recent = $derived(text === '')
  const waiting = $derived(found.broker.state === 'waiting')

  $effect(() => {
    const next: Choice[] = []
    own.forEach((m, i) => can(m) && next.push({ symbol: m.symbol, id: `${ownId}-${i}` }))
    broker.forEach((m, i) => can(m) && next.push({ symbol: m.symbol, id: `${brokerId}-${i}` }))
    choices = next
  })

  function clicked(match: SymbolRecord): void {
    if (can(match)) onpick(match)
  }
</script>

{#snippet row(match: SymbolRecord, rowId: string)}
  {@const choice = can(match)}
  {@const words = described(match)}
  {@const word = mark(match)}
  <!-- svelte-ignore a11y_click_events_have_key_events: the keys are the holder's (combobox) -->
  <div
    id={rowId}
    class="match"
    class:active={active === match.symbol}
    class:muted={!choice}
    role="option"
    aria-selected={active === match.symbol}
    aria-disabled={!choice}
    tabindex="-1"
    data-symbol={match.symbol}
    onclick={() => clicked(match)}
  >
    <span class="symbol mono" title={match.symbol.length > 8 ? match.symbol : undefined}
      >{match.symbol}</span
    >
    <span class="name" title={words || undefined}>{words}</span>
    <span class="marks">
      {#if match.options === false}<span class="muted">no options</span>{/if}
      {#if !opens(match.kind)}<span class:muted={choice}>not shown yet</span>{/if}
      {#if word !== null}<span>{word}</span>{/if}
      <span class="kind">{kindWord(match.kind, match.fund)}</span>
    </span>
  </div>
{/snippet}

<!-- Its name does not hold the word "Symbol", the box's name. -->
<div role="listbox" {id} aria-label={recent ? 'Opened last' : `Matches of ${text}`}>
  {#if own.length}
    <div role="group" aria-label={recent ? 'Opened last' : 'Yours'}>
      <div class="heading" aria-hidden="true">{recent ? 'Opened last' : 'Yours'}</div>
      {#each own as match, i (i)}{@render row(match, `${ownId}-${i}`)}{/each}
    </div>
  {/if}
  {#if broker.length}
    <div role="group" aria-label="Broker">
      <div class="heading" aria-hidden="true">Broker</div>
      {#each broker as match, i (i)}{@render row(match, `${brokerId}-${i}`)}{/each}
    </div>
  {/if}
</div>
{#if found.ownNote}<p class="said" role="status">{found.ownNote}</p>{/if}
{#if !recent}
  <p class="said" role="status" data-testid="broker-said">
    {#if waiting}Asking the broker…
    {:else if found.broker.state === 'missing'}{found.broker.note}
    {:else if found.broker.state === 'answered' && broker.length === 0}No other match at the broker.
    {/if}
  </p>
{:else if own.length === 0 && found.ownNote === null}
  <p class="said">No symbol opened yet.</p>
{/if}

<style>
  .heading {
    padding: var(--space-2) var(--space-4) var(--space-1);
    color: var(--muted);
    font-size: 11px;
    letter-spacing: 0.04em;
    text-transform: uppercase;
  }
  .match {
    display: grid;
    grid-template-columns: 76px minmax(0, 1fr) auto;
    gap: var(--space-3);
    align-items: center;
    height: 24px;
    padding: 0 var(--space-4);
    border-left: 2px solid transparent;
    cursor: pointer;
  }
  .match:hover {
    background: var(--pointed);
  }
  .match.active {
    background: var(--range);
  }
  .match.active {
    border-left-color: var(--accent);
  }
  .match.muted {
    color: var(--muted);
    cursor: default;
  }
  .symbol {
    overflow: hidden;
    font-weight: 600;
    white-space: nowrap;
    text-overflow: ellipsis;
  }
  .name {
    overflow: hidden;
    white-space: nowrap;
    text-overflow: ellipsis;
  }
  .marks {
    display: flex;
    gap: var(--space-3);
    font-size: 12px;
    white-space: nowrap;
  }
  .kind {
    min-width: 44px;
    color: var(--muted);
    text-align: right;
  }
  .said {
    margin: var(--space-2) var(--space-4) 0;
    color: var(--muted);
    font-size: 12px;
  }
  .said:empty {
    display: none;
  }
  .muted {
    color: var(--muted);
  }
</style>
