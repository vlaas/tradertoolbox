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
  // - **The person collapses panels** (WP-1.7S, S5 changed; decided 2026-12-13, owner, in place of
  //   the tabs of 2026-12-12): the ticket to its name row and figures, the probabilities to their
  //   switch where they stand under the ticket, the payoff to its date's row. The choice is kept in
  //   the browser (`lib/collapse.ts`). The payoff takes the rest of the side; collapsed, the
  //   stacked probabilities take it.
  //
  // - **The payoff maximised** (WB-07; WP-1.7, part B, D8): `payoff=max` in the address. The
  //   chain and the divider are hidden in place (`visibility`, `inert`; out of the flow at the size
  //   they had), so the chain keeps its scroll, the view it stated and its subscriptions, and comes
  //   back as it was; the top of the right side is hidden. The payoff fills the area at every size,
  //   with the ticket's figures above it, and the page does not scroll. Esc leaves it (the panel's).
  //   The person's collapses hold again after. The panel's view, Graph or Table, is kept in the
  //   browser, as the model is.
  // - The address says what the window shows (UI-01): `#/workbench?symbol=SPX&open=SPXW:2026-12-18`,
  //   the underlying and the open expirations. Without a symbol it is the one that the windows
  //   share. The width of the chain is kept in the browser, as a choice of the person.
  // - **The window follows the shared symbol** unless it is unlinked, `link=off` in its address
  //   (API-07; WP-1.8, part 3). What moves it is `stores/following.svelte.ts`, one for the life of
  //   this screen; the box and the link button are `SymbolBox`.
  // - A change of the symbol is another chain, with a subscription of its own, and another
  //   working ticket: the one the selection names when it is of that symbol, else the symbol's own,
  //   else none until the first click.
  // - **A hidden window changes its address and its box at once, and asks for nothing** until it is
  //   shown (SUB-04; decided 2026-12-19): the stores of the symbol it leaves close, and those of the
  //   new one are made when the page is shown.
  // - At laptop size the window does not scroll and the chain scrolls inside its area; below
  //   1024 by 600 the areas stack and the page scrolls (UI-08).
  // - **Its controls stand in the top line** (WP-1.7S, S1; decided 2026-12-11): the symbol box,
  //   the last price with its source, the kind, the place of the IV rank, then the chain's
  //   state when it is not live. The chain's state is not repeated while the top line says that
  //   the connection is lost (the owner, 2026-12-11). The word "Symbol" is the box's placeholder
  //   and its name (the owner, 2026-12-11: its room went to the line's states).
  import { onDestroy, untrack } from 'svelte'
  import Chain from '../components/chain/Chain.svelte'
  import Divider from '../components/Divider.svelte'
  import LendTopLine from '../components/LendTopLine.svelte'
  import PayoffPanel from '../components/payoff/PayoffPanel.svelte'
  import type { View } from '../lib/payoff/table'
  import SymbolBox from '../components/SymbolBox.svelte'
  import ProbabilitiesPanel from '../components/probabilities/ProbabilitiesPanel.svelte'
  import TicketPanel from '../components/ticket/TicketPanel.svelte'
  import { MARKET_IMPLIED, type Model, REPLICA } from '../lib/ticket/numbers'
  import { collapsedOf, type Collapsed, type Panel } from '../lib/collapse'
  import {
    columnsOf,
    EXTRA,
    leastRowWidth,
    MOST_EXTRAS,
    unconfirmedWords,
  } from '../lib/chain/cells'
  import { decimal, timeZoned } from '../lib/format'
  import { rankWords } from '../lib/listrows'
  import { connectionLost } from '../lib/statusline'
  import { ChainStore } from '../stores/chain.svelte'
  import { connection } from '../stores/connection.svelte'
  import { Following } from '../stores/following.svelte'
  import { route, setParams } from '../stores/route.svelte'
  import { shownZone } from '../stores/settings.svelte'
  import { TicketStore } from '../stores/ticket.svelte'

  const SYMBOL_KEY = 's3t.workbench.symbol'
  const WIDTH_KEY = 's3t.workbench.chain-width'
  const MODEL_KEY = 's3t.workbench.model'
  const COLLAPSED_KEY = 's3t.workbench.collapsed'
  const VIEW_KEY = 's3t.workbench.payoff-view'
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

  // What the window follows: one for the life of the screen, over every change of the symbol.
  const following = new Following(() => saved(SYMBOL_KEY))
  onDestroy(() => following.close())
  $effect(() => following.open())

  /** The symbol that the stores are made for; empty while none is known, and for one that came
   * while the page was hidden. */
  let symbol = $state('')
  $effect(() => {
    const next = following.symbol
    const hidden = connection.hidden
    untrack(() => {
      if (next !== symbol) symbol = hidden ? '' : next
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
  /** The broker's IV rank of the underlying, named as the broker's with its time (GEN-06, UI-12;
   * decided 2026-12-19, decision 11; its words with the plan of WP-1.8, part 4, P5). */
  const rank = $derived(
    store?.head
      ? rankWords(
          store.head.brokerIvRank,
          store.head.brokerIvRankAtUs,
          store.underlying,
          shownZone(),
        )
      : { short: '—', whole: 'IV rank: not available yet' },
  )
  /** The chain's state in the top line: why its values are not live (UI-05), but not the loss of
   * the connection, which the top line says itself. */
  const chainWords = $derived(
    store?.started && store.reason !== null && !connectionLost(connection.state)
      ? store.reason
      : '',
  )
  $effect(() => {
    if (symbol === '') {
      store = undefined
      return
    }
    const opened = untrack(() => (route.params.open ?? '').split(',').filter((key) => key !== ''))
    const one = new ChainStore(symbol, opened)
    store = one
    return () => one.close()
  })

  // The browser's last symbol, for a window that finds none shared: one that the broker knows.
  $effect(() => {
    if (store?.head?.kind) save(SYMBOL_KEY, store.underlying)
  })

  // One working ticket per symbol.
  let ticket = $state.raw<TicketStore>()
  $effect(() => {
    if (symbol === '') {
      ticket = undefined
      return
    }
    const of = symbol
    const one = untrack(
      () =>
        new TicketStore(of, following, {
          open: following.ticketToOpen(of),
          none: following.noneToHold(),
          word: following.wordToSay(of),
        }),
    )
    ticket = one
    return () => {
      if (one.close()) following.leftUndone(one.underlying)
    }
  })

  // The address of an unlinked window holds the id of the ticket it shows, so that a reload finds it
  // again (UI-02; decided 2026-12-20, WP-1.8, part 3b): also once it is unlinked.
  $effect(() => {
    const one = ticket
    if (one === undefined || following.linked) return
    const id = one.id
    untrack(() => following.hold(id))
  })

  // The open expirations go into the address, once the chain has chosen its first.
  $effect(() => {
    if (!store?.started) return
    const open = store.open.join(',')
    untrack(() => {
      if ((route.params.open ?? '') !== open) setParams({ open })
    })
  })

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

  // ------------------------------------------------------------------ the payoff's view, maximised
  /** Graph or Table, kept in the browser as a choice of the person (the plan of part B). */
  let view = $state<View>(saved(VIEW_KEY) === 'table' ? 'table' : 'graph')
  function chooseView(to: View): void {
    view = to
    save(VIEW_KEY, to)
  }
  /** The payoff fills the area (D8): in the address, so a window opens as it was. */
  const maximised = $derived(route.params.payoff === 'max')
  function maximise(to: boolean): void {
    setParams({ payoff: to ? 'max' : '' })
  }

  // ------------------------------------------------------------------ the collapsed panels
  let collapsed = $state<Collapsed>(collapsedOf(saved(COLLAPSED_KEY)))
  function collapse(panel: Panel, to: boolean): void {
    collapsed = { ...collapsed, [panel]: to }
    save(COLLAPSED_KEY, JSON.stringify(collapsed))
  }
</script>

<LendTopLine>
  <SymbolBox {following} />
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
       until it comes (the owner, 2026-12-11), so that it moves nothing then. Since WP-1.8, part 4
       the broker's figure, rounded to a whole number and not cut above 100: "IVR 113" has the width
       of "IVR 100". -->
  <span class="rank" title={rank.whole} data-testid="rank"
    ><span class="muted">IVR</span> {rank.short}</span
  >
  {#if chainWords}
    <span class="chip state" title="The chain is not live: {chainWords}" data-testid="chain-state"
      >{chainWords}</span
    >
  {/if}
</LendTopLine>

<div class="workbench" class:maximised>
  <div class="areas" bind:this={areas}>
    <div
      class="left"
      style:flex-basis="{width}px"
      style:width={maximised ? `${width}px` : undefined}
      inert={maximised}
    >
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
      class="right"
      class:payoff-collapsed={collapsed.payoff && !maximised}
      aria-label="Ticket, probabilities and payoff"
    >
      <div class="top">
        {#if store && ticket && ticket.underlying === store.underlying}
          {#key ticket}
            <TicketPanel
              {ticket}
              chain={store}
              {model}
              collapsed={collapsed.ticket}
              oncollapse={(to) => collapse('ticket', to)}
            />
            <ProbabilitiesPanel
              {ticket}
              {model}
              onmodel={chooseModel}
              collapsed={collapsed.probabilities}
              oncollapse={(to) => collapse('probabilities', to)}
            />
          {/key}
        {/if}
      </div>
      <div class="payoff" class:collapsed={collapsed.payoff && !maximised}>
        {#if store && ticket && ticket.underlying === store.underlying}
          {#key ticket}
            <PayoffPanel
              {ticket}
              chain={store}
              {model}
              collapsed={collapsed.payoff}
              oncollapse={(to) => collapse('payoff', to)}
              {view}
              onview={chooseView}
              {maximised}
              onmaximise={maximise}
              onmodel={chooseModel}
            />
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
  /* The payoff panel (WP-1.7): the rest of the height, at least its controls and the graph's
     least of 160 px, which the panel holds itself (300 px here until WP-1.7S, S5 changed: with
     the ticket and the probabilities collapsed, 1024 by 600 fits without a scroll). */
  .payoff {
    display: flex;
    flex: 1 0 auto;
    flex-direction: column;
    min-width: 0;
  }
  /* Collapsed panels (WP-1.7S, S5 changed): a collapsed payoff keeps its row. Where the
     probabilities stand under the ticket, the top then takes the rest of the side and they fill
     it, scrolling inside, so that the side does not scroll (at 1024 by 600 they get 178 px).
     Beside the ticket they keep its height, and the rest stays empty. Collapsed stacked
     probabilities keep their switch's row. */
  .payoff.collapsed {
    flex: none;
    height: auto;
    min-height: 0;
  }
  @container (width < 720px) {
    .payoff-collapsed > .top {
      flex: 1 1 auto;
      min-height: 0;
    }
    .payoff-collapsed > .top > :global(.probabilities) {
      flex: 1 1 0;
      height: auto;
      min-height: 0;
    }
    .top > :global(.probabilities.collapsed) {
      flex: none;
      height: auto;
      min-height: 0;
    }
  }
  /* The payoff maximised (D8): the chain and the divider hidden in place, out of the flow at the
     size they had (so the chain's grid sees no change of size); the top of the right side hidden;
     the payoff fills the rest. */
  .areas {
    position: relative;
  }
  .maximised .left,
  .maximised .areas > :global(.divider) {
    position: absolute;
    top: 0;
    bottom: 0;
    left: 0;
    visibility: hidden;
  }
  .maximised .right {
    flex: 1 1 auto;
  }
  .maximised .top {
    display: none;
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
    /* Maximised the page does not scroll at any size: the payoff takes the window's height. */
    .workbench.maximised {
      height: 100%;
    }
    .maximised .right {
      flex: 1 1 auto;
      min-height: 0;
    }
    .maximised .payoff {
      flex: 1 1 auto;
      height: auto;
      min-height: 0;
    }
    :global(.shell:has(.workbench.maximised)) {
      height: 100vh;
      overflow: hidden;
    }
    :global(.screen:has(.workbench.maximised)) {
      min-height: 0;
      overflow: hidden;
    }
  }
</style>
