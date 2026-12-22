<script lang="ts">
  // The symbol box's pop-up (WB-09; WP-1.8, part 4; decided with its plan on 2026-12-21, P1 to P7).
  // The box (`SymbolBox.svelte`) holds the text, the keys and when it opens; this draws what is found
  // and says what is clicked. It knows no `Following`.
  //
  // - **With a text: the matches** (`lib/search.ts`), the application's own first ("Yours"), the
  //   broker's under them after a pause in the typing. A match of a kind that is not opened is muted,
  //   says "not shown yet", and is no choice. A match costs no pair: it has no price.
  // - **Without one: the chosen watchlist** (P3), its rows by `ListRows`, and a choice of the list at
  //   the head. The choice is kept in this browser, the same for every window; the first list where
  //   none is chosen or the chosen one is gone. The names come from the topic `watchlists`, held while
  //   the list is shown. **Without any list: "No watchlist yet",** and the symbols opened last, asked
  //   of nobody.
  // - **It stands under the box,** in the top layer, kept inside the window, and scrolls inside
  //   (P6). It is a manual popover: when it closes is the box's (P7), and it leaves the box's
  //   refusal, an automatic one, alone.
  // - **A press inside keeps the focus in the box** (`mousedown` prevented), so the text that is
  //   typed is not dropped before the click.
  import { symbolSearch, type SymbolRecord } from '../lib/api'
  import {
    type Choice,
    described,
    type Found,
    kindWord,
    NOTHING,
    opens,
    Search,
  } from '../lib/search'
  import { Watchlists } from '../stores/watchlists.svelte'
  import ListRows from './ListRows.svelte'

  let {
    open,
    text,
    anchor,
    active,
    id,
    onchoose,
    onescape,
    choices = $bindable([]),
  }: {
    /** The pop-up is shown. */
    open: boolean
    /** What is typed, trimmed; empty for none. */
    text: string
    /** What it stands under. */
    anchor: HTMLElement | undefined
    /** The symbol that the keys made active; null for none. */
    active: string | null
    /** The id of the list, which the box names in `aria-controls`. */
    id: string
    onchoose: (symbol: string) => void
    /** Esc where the focus is in the pop-up: its choice of a list. */
    onescape: () => void
    /** The rows that can be chosen, in their order, for the box's keys. */
    choices?: Choice[]
  } = $props()

  let box = $state<HTMLDivElement>()
  let found = $state.raw<Found>(NOTHING)
  const search = new Search(symbolSearch, (next) => (found = next))
  $effect(() => () => search.close())

  // The lists, while one is to be shown.
  const KEY = 's3t.workbench.watchlist'
  let lists = $state.raw<Watchlists>()
  $effect(() => {
    if (!open || text !== '') {
      lists = undefined
      return
    }
    const one = new Watchlists()
    lists = one
    return () => one.close()
  })
  let chosen = $state(kept())
  const shownList = $derived(
    lists?.lists.find((one) => one.id === chosen) ?? lists?.lists[0] ?? null,
  )
  /** What stands in the pop-up without a text: the list, the symbols opened last, or nothing yet. */
  const mode = $derived(
    text !== '' ? 'matches' : !lists?.fresh ? 'waiting' : shownList ? 'list' : 'recent',
  )

  function kept(): string | null {
    try {
      return localStorage.getItem(KEY)
    } catch {
      return null // no storage: the first list
    }
  }

  function pick(event: Event & { currentTarget: HTMLSelectElement }): void {
    chosen = event.currentTarget.value
    try {
      localStorage.setItem(KEY, chosen)
    } catch {
      // kept for this page only
    }
  }

  // What is asked follows the text while the pop-up is open; closed, nothing is.
  $effect(() => {
    if (!open) search.type('')
    else if (text !== '') search.type(text)
    else if (mode === 'recent') search.recent()
    else search.type('')
  })

  /** px: the width it has where the window has the room (P6; 480 until the owner's look of
   * 2026-12-22, which asked the earnings date whole with its days). */
  const WIDTH = 556
  const GAP = 4
  const EDGE = 4

  function place(): void {
    if (!box || !anchor) return
    const at = anchor.getBoundingClientRect()
    const width = Math.min(WIDTH, innerWidth - 2 * EDGE)
    const top = at.bottom + GAP
    box.style.width = `${width}px`
    box.style.left = `${Math.max(EDGE, Math.min(at.left, innerWidth - width - EDGE))}px`
    box.style.top = `${top}px`
    box.style.maxHeight = `${Math.max(120, innerHeight - top - 2 * EDGE)}px`
  }

  $effect(() => {
    if (!box) return
    if (open) {
      place()
      if (!box.matches(':popover-open')) box.showPopover()
    } else if (box.matches(':popover-open')) {
      box.hidePopover()
    }
  })

  const own = $derived(found.own)
  const broker = $derived(found.broker.state === 'answered' ? found.broker.matches : [])
  const ownId = $derived(`${id}-own`)
  const brokerId = $derived(`${id}-broker`)

  $effect(() => {
    if (mode === 'list') return // the rows give their own
    const next: Choice[] = []
    own.forEach((m, i) => opens(m.kind) && next.push({ symbol: m.symbol, id: `${ownId}-${i}` }))
    broker.forEach(
      (m, i) => opens(m.kind) && next.push({ symbol: m.symbol, id: `${brokerId}-${i}` }),
    )
    choices = next
  })

  // The active row stays in view.
  $effect(() => {
    const at = choices.find((c) => c.symbol === active)
    if (at === undefined || !box) return
    box.querySelector(`#${CSS.escape(at.id)}`)?.scrollIntoView({ block: 'nearest' })
  })

  function clicked(match: SymbolRecord): void {
    if (opens(match.kind)) onchoose(match.symbol)
  }

  function pressed(event: MouseEvent): void {
    if (!(event.target instanceof HTMLSelectElement)) event.preventDefault()
  }

  function keydown(event: KeyboardEvent): void {
    if (event.key !== 'Escape') return
    event.preventDefault()
    onescape()
  }

  const recent = $derived(text === '')
  const waiting = $derived(found.broker.state === 'waiting')
</script>

{#snippet row(match: SymbolRecord, rowId: string)}
  {@const choice = opens(match.kind)}
  {@const words = described(match)}
  <!-- svelte-ignore a11y_click_events_have_key_events: the keys are the box's (combobox) -->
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
      {#if !choice}<span>not shown yet</span>{/if}
      <span class="kind">{kindWord(match.kind, match.fund)}</span>
    </span>
  </div>
{/snippet}

<!-- svelte-ignore a11y_no_static_element_interactions: a press only keeps the focus in the box -->
<div
  bind:this={box}
  class="popup"
  popover="manual"
  data-testid="symbol-popup"
  onmousedown={pressed}
  onkeydown={keydown}
>
  {#if mode === 'list' && shownList && lists}
    <div class="choice">
      <label for="{id}-choice">Watchlist:</label>
      <select id="{id}-choice" value={shownList.id} onchange={pick} data-testid="watchlist">
        {#each lists.lists as one (one.id)}
          <option value={one.id}>{one.name} ({one.count})</option>
        {/each}
      </select>
    </div>
    {#key shownList.id}
      <ListRows list={shownList.id} {id} {onchoose} {active} bind:choices />
    {/key}
  {:else if mode !== 'waiting'}
    {@render matches()}
  {/if}
</div>

{#snippet matches()}
  {#if mode === 'recent'}<p class="said" data-testid="no-watchlist">No watchlist yet.</p>{/if}
  <!-- Its name does not hold the word "Symbol", the box's name. -->
  <div role="listbox" {id} aria-label={recent ? 'Opened last' : `Matches of ${text}`}>
    {#if own.length}
      <div role="group" aria-label={recent ? 'Opened last' : 'Yours'}>
        <div class="heading" aria-hidden="true">{recent ? 'Opened last' : 'Yours'}</div>
        {#each own as match, i (match.symbol)}{@render row(match, `${ownId}-${i}`)}{/each}
      </div>
    {/if}
    {#if broker.length}
      <div role="group" aria-label="Broker">
        <div class="heading" aria-hidden="true">Broker</div>
        {#each broker as match, i (match.symbol)}{@render row(match, `${brokerId}-${i}`)}{/each}
      </div>
    {/if}
  </div>
  {#if found.ownNote}<p class="said" role="status">{found.ownNote}</p>{/if}
  {#if !recent}
    <p class="said" role="status" data-testid="broker-said">
      {#if waiting}Asking the broker…
      {:else if found.broker.state === 'missing'}The broker's matches are missing: {found.broker
          .note}.
      {:else if found.broker.state === 'answered' && broker.length === 0}No other match at the
        broker.
      {/if}
    </p>
  {:else if own.length === 0 && found.ownNote === null}
    <p class="said">No symbol opened yet.</p>
  {/if}
{/snippet}

<style>
  .popup {
    position: fixed;
    inset: auto;
    margin: 0;
    overflow: auto;
    padding: var(--space-2) 0;
    color: var(--fg);
    background: var(--popup);
    border: 1px solid var(--accent);
    border-radius: 6px;
    box-shadow: 0 8px 20px rgb(0 0 0 / 55%);
  }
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
  .match:hover,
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
  .choice {
    display: flex;
    gap: var(--space-3);
    align-items: center;
    padding: var(--space-1) var(--space-4) var(--space-3);
  }
  .choice label {
    color: var(--muted);
  }
  .choice select {
    max-width: 100%;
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
