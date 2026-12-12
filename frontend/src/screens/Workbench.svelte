<script lang="ts">
  // The trade workbench (product definition 6.3; WB-01 to WB-03): the option chain on the left, a
  // divider, and on the right the ticket and the probabilities side by side (WP-1.6), and below
  // them the payoff (WP-1.7). WP-1.5: the chain, with its streaming values and the
  // clicks that make the legs of the working ticket (`stores/ticket.svelte.ts`), which the
  // ticket panel shows and edits through the same store.
  //
  // - **The right side** scrolls on its own. One container query on it decides whether the
  //   ticket and the probabilities stand side by side or the probabilities under the ticket.
  //   Side by side the probabilities take the ticket's height and scroll inside it, so that a
  //   level that comes or goes moves nothing below; stacked they have a height of their own.
  // - **Tabs on a narrow or short right side** (WP-1.7S, S5; decided 2026-12-11): where the chain
  //   stands beside it and it is narrower than 720 px or lower than 600 px (`lib/tabs.ts`),
  //   "Ticket" (the ticket with the probabilities) and "Payoff" (the payoff filling the side). Both
  //   panels stay mounted under either; a click in the chain edits the ticket under either, and
  //   under Payoff the payoff's badge says the ticket's word to the user. The choice is kept in
  //   the browser.
  //
  // - The address says what the window shows (UI-01): `#/workbench?symbol=SPX&open=SPXW:2026-12-18`,
  //   the underlying and the open expirations. Without a symbol it is the one used last in this
  //   browser. The width of the chain is kept in the browser, as a choice of the person.
  // - A change of the symbol is another chain, with a subscription of its own, and another
  //   working ticket: the one the selection names when it is of that symbol, else none until the
  //   first click. The symbol itself does not follow the selection yet (WP-1.8).
  // - At laptop size the window does not scroll and the chain scrolls inside its area; below
  //   1024 by 600 the areas stack and the page scrolls (UI-08).
  // - **Its controls stand in the top line** (WP-1.7S, S1; decided 2026-12-11): the symbol box,
  //   the last price with its source, the kind, the place of the IV rank, then the chain's
  //   state when it is not live. The chain's state is not repeated while the top line says that
  //   the connection is lost (the owner, 2026-12-11). The word "Symbol" is the box's placeholder
  //   and its name (the owner, 2026-12-11: its room went to the line's states).
  import { untrack } from 'svelte'
  import Chain from '../components/chain/Chain.svelte'
  import Divider from '../components/Divider.svelte'
  import LendTopLine from '../components/LendTopLine.svelte'
  import PayoffPanel from '../components/payoff/PayoffPanel.svelte'
  import ProbabilitiesPanel from '../components/probabilities/ProbabilitiesPanel.svelte'
  import TicketPanel from '../components/ticket/TicketPanel.svelte'
  import { MARKET_IMPLIED, type Model, REPLICA } from '../lib/ticket/numbers'
  import { tabbed } from '../lib/tabs'
  import {
    columnsOf,
    EXTRA,
    leastRowWidth,
    MOST_EXTRAS,
    unconfirmedWords,
  } from '../lib/chain/cells'
  import { decimal, timeZoned } from '../lib/format'
  import { connectionLost } from '../lib/statusline'
  import { ChainStore } from '../stores/chain.svelte'
  import { connection } from '../stores/connection.svelte'
  import { route, setParams } from '../stores/route.svelte'
  import { shownZone } from '../stores/settings.svelte'
  import { TicketStore } from '../stores/ticket.svelte'

  const SYMBOL_KEY = 's3t.workbench.symbol'
  const WIDTH_KEY = 's3t.workbench.chain-width'
  const MODEL_KEY = 's3t.workbench.model'
  const TAB_KEY = 's3t.workbench.tab'
  /** Where the chain stands beside the right side: the media query of the stacking below. */
  const BESIDE = '(min-width: 1024px) and (min-height: 600px)'
  const DEFAULT_SYMBOL = 'SPY'
  /** px, as the mock-up has them: the width of the chain as it opens, the least the divider
   * gives it, what the right side keeps, and the divider itself. */
  const CHAIN = 540
  const LOWEST = 420
  const RIGHT = 380
  const DIVIDER = 8
  /** A revealed column on each side. */
  const STRIDE = 2 * EXTRA
  /** px each side of the opening width within which the dragged divider is caught. */
  const SNAP = 12
  /** The chain's border, and the room of a scroll bar. */
  const EDGE = 18

  function saved(key: string): string | null {
    try {
      return localStorage.getItem(key)
    } catch {
      return null // no storage: the defaults
    }
  }

  function save(key: string, value: string): void {
    try {
      localStorage.setItem(key, value)
    } catch {
      // kept for this page only
    }
  }

  function symbolOf(text: string | null | undefined): string {
    return (text ?? '').trim().toUpperCase().slice(0, 32)
  }

  const symbol = $derived(
    symbolOf(route.params.symbol) || symbolOf(saved(SYMBOL_KEY)) || DEFAULT_SYMBOL,
  )
  let typed = $state('')
  $effect(() => {
    const now = symbol
    typed = now
    save(SYMBOL_KEY, now)
    untrack(() => {
      if (route.params.symbol !== now) setParams({ symbol: now })
    })
  })

  // One chain per symbol: a change of the underlying is a new subscription.
  let store = $state.raw<ChainStore>()
  /** Why the price in the bar is not live: the chain's reason, or its own receipt. */
  const lastWords = $derived(
    store === undefined
      ? ''
      : store.reason !== null
        ? `Not live: ${store.reason}`
        : unconfirmedWords(timeZoned(store.liveSinceUs, shownZone())),
  )
  /** The chain's state in the top line: why its values are not live (UI-05), but not the loss of
   * the connection, which the top line says itself. */
  const chainWords = $derived(
    store?.started && store.reason !== null && !connectionLost(connection.state)
      ? store.reason
      : '',
  )
  $effect(() => {
    const opened = untrack(() => (route.params.open ?? '').split(',').filter((key) => key !== ''))
    const one = new ChainStore(symbol, opened)
    store = one
    return () => one.close()
  })

  // One working ticket per symbol.
  let ticket = $state.raw<TicketStore>()
  $effect(() => {
    const one = new TicketStore(symbol)
    ticket = one
    return () => one.close()
  })

  // The open expirations go into the address, once the chain has chosen its first.
  $effect(() => {
    if (!store?.started) return
    const open = store.open.join(',')
    untrack(() => {
      if ((route.params.open ?? '') !== open) setParams({ open })
    })
  })

  function submit(event: SubmitEvent): void {
    event.preventDefault()
    const next = symbolOf(typed)
    if (next === '' || next === symbol) {
      typed = symbol
      return
    }
    setParams({ symbol: next, open: '' })
  }

  let areas = $state<HTMLDivElement>()
  /** The width that the chain, the divider and the right side share; 0 before it is known. */
  let room = $state(0)
  $effect(() => {
    const element = areas
    if (!element) return
    const sizes = new ResizeObserver(() => (room = element.clientWidth))
    sizes.observe(element)
    room = element.clientWidth
    return () => sizes.disconnect()
  })

  /** The width the person chose with the divider, 0 for none. */
  let chosen = $state(Number(saved(WIDTH_KEY)) || 0)
  /** The width at which the default columns of this chain fit: its prices and strikes can be
   * longer than the mock-up's. Each revealed column needs a stride more. */
  const base = $derived(
    Math.max(CHAIN, (store ? leastRowWidth(columnsOf(0), store.widths) : 0) + EDGE),
  )
  const lowest = $derived(Math.min(base, LOWEST))
  const most = $derived(
    room === 0
      ? base
      : Math.max(lowest, Math.min(base + MOST_EXTRAS * STRIDE, room - DIVIDER - RIGHT)),
  )
  const width = $derived(Math.max(lowest, Math.min(most, chosen > 0 ? chosen : base)))
  /** How many of the revealed columns the width shows on each side (WB-02). */
  const shown = $derived(Math.max(0, Math.min(MOST_EXTRAS, Math.floor((width - base) / STRIDE))))

  function resized(to: number): void {
    chosen = to
    save(WIDTH_KEY, String(to))
  }

  /** The model of the probabilities' switch, kept in the browser as a choice of the person:
   * market-implied unless the replica was chosen (WP-1.6). The payoff panel reads it too. */
  let model = $state<Model>(saved(MODEL_KEY) === REPLICA ? REPLICA : MARKET_IMPLIED)

  function chooseModel(to: Model): void {
    model = to
    save(MODEL_KEY, to)
  }

  // ------------------------------------------------------------------ the tabs (WP-1.7S, S5)
  type Tab = 'ticket' | 'payoff'
  const TABS: readonly Tab[] = ['ticket', 'payoff']
  let tab = $state<Tab>(saved(TAB_KEY) === 'payoff' ? 'payoff' : 'ticket')
  function chooseTab(to: Tab): void {
    tab = to
    save(TAB_KEY, to)
  }

  let right = $state<HTMLElement>()
  /** The right side's own box (not its content's: a scroll bar never switches the tabs). */
  let side = $state({ width: 0, height: 0 })
  $effect(() => {
    const element = right
    if (!element) return
    const sizes = new ResizeObserver(() => {
      side = { width: element.offsetWidth, height: element.offsetHeight }
    })
    sizes.observe(element)
    return () => sizes.disconnect()
  })
  let beside = $state(matchMedia(BESIDE).matches)
  $effect(() => {
    const query = matchMedia(BESIDE)
    const changed = () => (beside = query.matches)
    query.addEventListener('change', changed)
    return () => query.removeEventListener('change', changed)
  })
  const tabs = $derived(tabbed(beside, side.width, side.height))

  /** The arrows, Home and End choose a tab, as a tab list's keys do. */
  function tabKey(event: KeyboardEvent): void {
    const at = TABS.indexOf(tab)
    const to =
      event.key === 'ArrowRight'
        ? TABS[(at + 1) % TABS.length]
        : event.key === 'ArrowLeft'
          ? TABS[(at + TABS.length - 1) % TABS.length]
          : event.key === 'Home'
            ? TABS[0]
            : event.key === 'End'
              ? TABS[TABS.length - 1]
              : null
    if (to === null) return
    event.preventDefault()
    chooseTab(to)
    document.getElementById(`tab-${to}`)?.focus()
  }
</script>

<LendTopLine>
  <form class="bar" onsubmit={submit} aria-label="Underlying">
    <input
      class="symbol"
      bind:value={typed}
      aria-label="Symbol"
      placeholder="Symbol"
      autocomplete="off"
      autocapitalize="characters"
      spellcheck="false"
      maxlength="32"
    />
  </form>
  {#if store?.head}
    <!-- Muted with the chain, and by its own receipt (UI-05; WP-1.5R). -->
    <span
      class="last"
      data-testid="last"
      data-old={store.spotLive ? undefined : true}
      title={store.spotLive ? undefined : lastWords}
    >
      <span class="muted">Last</span>
      <span class="mono">{decimal(store.head.spot)}</span>
      {#if store.head.spotSource && store.head.spotSource !== 'none'}
        <span class="muted">({store.head.spotSource})</span>
      {/if}
    </span>
    {#if store.head.kind}<span class="muted kind">{store.head.kind}</span>{/if}
  {/if}
  <!-- The place of the IV rank, near the last price (the owner, 2026-12-04), with a placeholder
       until it comes (the owner, 2026-12-11), so that it moves nothing then. -->
  <span class="rank muted" title="IV rank: not available yet">IVR —</span>
  {#if chainWords}
    <span class="chip state" title="The chain is not live: {chainWords}" data-testid="chain-state"
      >{chainWords}</span
    >
  {/if}
</LendTopLine>

<div class="workbench">
  <div class="areas" bind:this={areas}>
    <div class="left" style:flex-basis="{width}px">
      {#if store && ticket && ticket.underlying === store.underlying}
        {#key store}
          <Chain {store} {ticket} extras={shown} />
        {/key}
      {/if}
    </div>
    <Divider
      bind:width={() => width, resized}
      least={lowest}
      {most}
      stride={STRIDE}
      initial={base}
      snap={SNAP}
      label="Width of the option chain"
    />
    <section
      bind:this={right}
      class="right"
      class:tabbed={tabs}
      aria-label="Ticket, probabilities and payoff"
    >
      {#if tabs}
        <div class="tabs" role="tablist" aria-label="The right side">
          {#each TABS as one (one)}
            <!-- An explicit tabindex: WebKit's Tab passes over a plain button (PopupButton). -->
            <button
              type="button"
              id="tab-{one}"
              role="tab"
              aria-selected={tab === one}
              aria-controls="pane-{one}"
              tabindex={tab === one ? 0 : -1}
              onclick={() => chooseTab(one)}
              onkeydown={tabKey}
              data-testid="tab-{one}">{one === 'ticket' ? 'Ticket' : 'Payoff'}</button
            >
          {/each}
        </div>
      {/if}
      <div
        class="top"
        id="pane-ticket"
        role={tabs ? 'tabpanel' : undefined}
        aria-labelledby={tabs ? 'tab-ticket' : undefined}
        hidden={tabs && tab !== 'ticket'}
      >
        {#if store && ticket && ticket.underlying === store.underlying}
          {#key ticket}
            <TicketPanel {ticket} chain={store} {model} />
            <ProbabilitiesPanel {ticket} {model} onmodel={chooseModel} />
          {/key}
        {/if}
      </div>
      <div
        class="payoff"
        id="pane-payoff"
        role={tabs ? 'tabpanel' : undefined}
        aria-labelledby={tabs ? 'tab-payoff' : undefined}
        hidden={tabs && tab !== 'payoff'}
      >
        {#if store && ticket && ticket.underlying === store.underlying}
          {#key ticket}
            <PayoffPanel {ticket} chain={store} {model} sayTicket={tabs && tab === 'payoff'} />
          {/key}
        {/if}
      </div>
    </section>
  </div>
</div>

<style>
  .workbench {
    display: grid;
    grid-template-rows: minmax(0, 1fr);
    height: 100%;
  }
  /* The controls in the top line (WP-1.7S, S1): drawn there, styled here. */
  .bar {
    display: flex;
    flex: none;
  }
  .last {
    display: inline-flex;
    flex: none;
    align-items: baseline;
    gap: var(--space-3);
    white-space: nowrap;
  }
  .kind {
    flex: none;
  }
  .symbol {
    width: 168px;
    height: 26px;
    font-size: 15px;
    font-weight: 600;
  }
  .last .mono {
    font-size: 15px;
  }
  .last[data-old] .mono {
    color: var(--muted);
  }
  /* The width of "IVR 100" at the size of the line (measured 2026-12-11). */
  .rank {
    flex: none;
    width: 44px;
    font-size: 12px;
    white-space: nowrap;
  }
  /* It comes and goes: it gives way first, cut to its room, its whole text in its title. */
  .state {
    display: block;
    flex: 0 1 auto;
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    line-height: 20px;
  }
  .areas {
    display: flex;
    min-width: 0;
    min-height: 0;
  }
  .left {
    flex: 0 1 540px;
    min-width: 0;
    min-height: 0;
  }
  .right {
    display: flex;
    flex: 1 1 380px;
    flex-direction: column;
    gap: var(--gap);
    min-width: 0;
    min-height: 0;
    overflow: auto;
    container-type: inline-size;
  }
  .top {
    display: flex;
    flex: none;
    align-items: stretch;
    gap: var(--gap);
  }
  .top > :global(.ticket) {
    flex: 2.6 1 480px;
  }
  /* Side by side the probabilities take the ticket's height and scroll inside it: their size
     does not count for the row (WP-1.6). */
  .top > :global(.probabilities) {
    flex: 1 1 220px;
    contain: size;
  }
  @container (width < 720px) {
    .top {
      flex-direction: column;
    }
    .top > :global(.ticket) {
      flex: none;
    }
    /* Stacked, the probabilities hold the switch, the caption and a condor's four levels without
       a scroll (WP-1.7S, S3: their main numbers are in the ticket now; 320 px before). */
    .top > :global(.probabilities) {
      flex: none;
      height: 200px;
      contain: none;
    }
  }
  /* The payoff panel (WP-1.7): the rest of the height, at least the room for its controls and a
     graph of 160 px. */
  .payoff {
    display: flex;
    flex: 1 0 auto;
    flex-direction: column;
    min-width: 0;
    min-height: 300px;
  }
  /* The tabs (WP-1.7S, S5): a strip of their own above the panel shown, as the model switch looks. */
  .tabs {
    display: flex;
    flex: none;
    gap: 0;
  }
  .tabs button {
    height: 24px;
    min-width: 88px;
    padding: 0 var(--space-5);
    font-size: 12px;
    border-radius: 0;
  }
  .tabs button:first-child {
    border-radius: 3px 0 0 3px;
  }
  .tabs button:last-child {
    border-left: none;
    border-radius: 0 3px 3px 0;
  }
  .tabs button[aria-selected='true'] {
    color: var(--on-accent);
    background: var(--accent);
    border-color: var(--accent);
  }
  /* The panel not shown: `hidden` alone loses to the display of its rule. */
  .top[hidden],
  .payoff[hidden] {
    display: none;
  }
  /* Under Ticket, stacked, the probabilities take the rest of the height and scroll inside, so that
     the side itself does not scroll (at 1024 by 600: 523 px for the strip, the ticket and 194 of
     them). Side by side (a short side of 720 px or more) they keep the ticket's height. */
  @container (width < 720px) {
    .tabbed > .top {
      flex: 1 1 auto;
      min-height: 0;
    }
    .tabbed > .top > :global(.probabilities) {
      flex: 1 1 0;
      height: auto;
      min-height: 0;
    }
  }
  /* Under Payoff the payoff fills the side. */
  .tabbed > .payoff {
    flex: 1 1 auto;
    min-height: 0;
  }
  /* Below laptop size the areas stack and the page scrolls (UI-08). The chain keeps a height of
     its own there: its rows are placed by it. */
  @media not ((min-width: 1024px) and (min-height: 600px)) {
    .workbench {
      height: auto;
    }
    .areas {
      flex-direction: column;
      gap: var(--gap);
    }
    .left {
      flex: none !important;
      height: max(420px, 70vh);
    }
    .areas :global(.divider) {
      display: none;
    }
    .right {
      flex: none;
    }
    .payoff {
      flex: none;
      height: 380px;
    }
  }
</style>
