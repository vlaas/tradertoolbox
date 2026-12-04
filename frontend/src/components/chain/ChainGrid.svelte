<script lang="ts">
  // The grid of the option chain (WB-01 to WB-03): the list of the expirations, and under each
  // open one a row per strike with the calls, the strike and the puts. It is no `Panel`: a panel's
  // body pads, scrolls and watches every change of its content, and this list scrolls by its own
  // rules (the review of 2026-11-28).
  //
  // - **One element scrolls.** The titles of the list stay at its top. The head of an open
  //   expiration (its row and the titles of its strike columns) stays below them while its
  //   strikes scroll, and leaves with its last strike. Both are sticky inside the scrolling
  //   element, so they follow a sideways scroll with the rows.
  // - **Only the rows near the view are in the page** (`lib/virtual.svelte.ts`). Every height is a
  //   constant of `lib/chain/layout.ts`, which the styles take from there.
  // - **The page states what it has in view** (WP-1.4D): the grid tells the store where it is
  //   scrolled to, and the store states it.
  // - **The keyboard** (`lib/chain/keys.ts`): the grid is one stop of the Tab key, and the arrow
  //   keys move a position in it. The row of the position stays in the page while it is out of
  //   view, so the focus is not lost to a scroll.
  // - **An expiration that is opened shows its money** (decided 2026-12-04): its rows open
  //   scrolled to the line of the money, when its strikes have come.
  import { tick, untrack } from 'svelte'
  import { columnsOf, leastRowWidth, templateOf } from '../../lib/chain/cells'
  import { moneyOf, moneyRow } from '../../lib/chain/figures'
  import { type Position, step } from '../../lib/chain/keys'
  import {
    HEAD,
    LIST_ROW,
    LIST_TITLES,
    type Segment,
    STRIKE_ROW,
    STRIKE_TITLES,
  } from '../../lib/chain/layout'
  import { VirtualList } from '../../lib/virtual.svelte'
  import type { ChainStore } from '../../stores/chain.svelte'
  import ExpirationRow from './ExpirationRow.svelte'
  import StrikeRow, { type Figures } from './StrikeRow.svelte'

  let {
    store,
    extras,
  }: {
    store: ChainStore
    /** How many of the revealed columns are shown on each side, 0 to 4. */
    extras: number
  } = $props()

  /** Rows in the page beyond the view, on each side. */
  const OVERSCAN = 8
  /** Where the line of the money lies in the view of an opened expiration, from its top. */
  const MONEY_AT = 0.45

  const list = new VirtualList(LIST_TITLES, OVERSCAN)
  let scroller = $state<HTMLDivElement>()
  /** The keyboard's position; null until it was moved. */
  let moved = $state.raw<Position | null>(null)

  const layout = $derived(store.layout)
  const columns = $derived(columnsOf(extras))
  const template = $derived(templateOf(columns, store.widths))
  const rowWidth = $derived(leastRowWidth(columns, store.widths))
  const byKey = $derived(new Map(store.expirations.map((e) => [e.key, e])))
  /** The expirations that another one shares its date and its settlement with (SPX and SPXO on
   * a morning): their rows could not be told apart, so they show their root. */
  const twins = $derived.by(() => {
    const seen = new Map<string, number>()
    const id = (e: { date: string; settlement: string }) => `${e.date} ${e.settlement}`
    for (const e of store.expirations) seen.set(id(e), (seen.get(id(e)) ?? 0) + 1)
    return new Set(store.expirations.filter((e) => (seen.get(id(e)) ?? 0) > 1).map((e) => e.key))
  })
  /** The position: where it was moved to, the row of its expiration when that was closed, and
   * before any move the first open expiration. */
  const position = $derived.by((): Position | null => {
    if (moved !== null) {
      if (layout.indexOf(moved) >= 0) return moved
      if (layout.segment(moved.key) !== undefined) return { ...moved, row: null }
    }
    const first = store.open[0] ?? layout.segments[0]?.key
    return first === undefined ? null : { key: first, row: null, column: 'strike' }
  })

  const items = $derived(
    list.indexes
      .filter((index) => index < layout.count)
      .map((index) => ({ index, top: layout.offsetOf(index), ...layout.itemAt(index) })),
  )
  /** The open expirations with an item in the page: their heads are drawn. */
  const groups = $derived.by(() => {
    const found = new Map<string, Segment>()
    for (const item of items) {
      const segment = layout.segment(item.key)
      if (segment?.open) found.set(segment.key, segment)
    }
    return [...found.values()]
  })
  /** The strike rows, and the rows of the closed expirations. */
  const rows = $derived(
    items.filter((item) => item.row !== null || layout.segment(item.key)?.open === false),
  )

  const figures = $derived.by(() => {
    const out = new Map<string, Figures>()
    for (const key of store.open) {
      const expiration = byKey.get(key)
      if (expiration === undefined) continue
      void store.whole(key).version
      const strike = store.book.rows(key)?.strike
      const money = moneyOf(expiration, store.head)
      const move = expiration.expectedMove
      const ranged = money !== null && move !== undefined
      out.set(key, {
        money: money?.value ?? null,
        source: money?.source ?? null,
        line: money !== null && strike !== undefined ? moneyRow(strike, money.value) : null,
        count: strike?.length ?? 0,
        low: ranged ? money.value - move : null,
        high: ranged ? money.value + move : null,
      })
    }
    return out
  })

  function look(): void {
    if (!scroller) return
    store.look(scroller.scrollTop, Math.max(0, scroller.clientHeight - LIST_TITLES), extras >= 1)
  }

  // Once per scrolling element: what the list reads and writes while it mounts is no reason to
  // mount it again.
  $effect(() => {
    const element = scroller
    if (!element) return
    const unmount = untrack(() => list.mount(element))
    element.addEventListener('scroll', look, { passive: true })
    return () => {
      element.removeEventListener('scroll', look)
      unmount()
    }
  })

  $effect(() => {
    const now = layout
    list.set({ count: now.count, sizeOf: (index) => now.sizeOf(index) })
  })

  $effect(() => {
    const index = position === null ? -1 : layout.indexOf(position)
    list.keep(index < 0 ? [] : [index])
  })

  // What is in view changes with a scroll (above), and with each of these.
  $effect(() => {
    void [layout, list.height, extras, store.tables, store.started]
    untrack(look)
  })

  // An opened expiration shows its money, once its strikes are in the list.
  $effect(() => {
    const key = store.reveal
    if (key === null || !scroller || list.height === 0) return
    if (store.tables.get(key) !== 'ready') return
    const segment = layout.segment(key)
    const strikes = store.book.rows(key)?.strike.length ?? 0
    if (segment === undefined || !segment.open || segment.rows !== strikes) return
    const line = figures.get(key)?.line ?? Math.floor(strikes / 2)
    untrack(() => {
      const view = scroller ? scroller.clientHeight - LIST_TITLES : 0
      // A whole number of rows above the line, so that a row's edge lies at the head's.
      const above = Math.min(line, Math.round(((view - HEAD) * MONEY_AT) / STRIKE_ROW))
      list.scrollTo(segment.offset + (line - above) * STRIKE_ROW)
      store.reveal = null
    })
  })

  function positionOf(target: EventTarget | null): Position | null {
    const element = target instanceof Element ? target.closest('[data-at]') : null
    const at = element?.getAttribute('data-at')
    if (at === null || at === undefined) return null
    const [key, row, column] = at.split('|')
    return {
      key,
      row: row === '' ? null : Number(row),
      column: column === '' ? (position?.column ?? 'strike') : column,
    }
  }

  function elementAt(to: Position): HTMLElement | null {
    const at = `${to.key}|${to.row ?? ''}|${to.row === null ? '' : to.column}`
    for (const element of scroller?.querySelectorAll<HTMLElement>('[data-at]') ?? []) {
      if (element.dataset.at === at) return element
    }
    return null
  }

  /** Scroll as little as brings the item of a position into view. */
  function show(to: Position): void {
    const index = layout.indexOf(to)
    const segment = layout.segment(to.key)
    if (!scroller || index < 0 || segment === undefined) return
    // The head of an open expiration is in view wherever its strikes are scrolled to.
    if (to.row === null && segment.open && segment.offset < scroller.scrollTop) return
    const top = scroller.scrollTop
    const view = scroller.clientHeight - LIST_TITLES
    const offset = layout.offsetOf(index)
    const covered = to.row === null ? 0 : HEAD
    if (offset < top + covered) list.scrollTo(offset - covered)
    else if (offset + layout.sizeOf(index) > top + view) {
      list.scrollTo(offset + layout.sizeOf(index) - view)
    }
  }

  async function moveTo(to: Position): Promise<void> {
    moved = to
    show(to)
    await tick()
    elementAt(to)?.focus({ preventScroll: true })
  }

  /** Open or close an expiration, and keep what the person looks at where it is. */
  async function toggle(key: string): Promise<void> {
    const segment = layout.segment(key)
    if (!scroller || segment === undefined) return
    const top = scroller.scrollTop
    const focused = scroller.contains(document.activeElement)
    const to: Position = { key, row: null, column: position?.column ?? 'strike' }
    moved = to
    store.toggle(key)
    await tick()
    if (segment.open && segment.offset < top) {
      // Closed while scrolled into or past its strikes: its row comes to where they were.
      const gone = segment.size - LIST_ROW
      list.scrollTo(top >= segment.offset + segment.size ? top - gone : segment.offset)
    }
    if (focused) elementAt(to)?.focus({ preventScroll: true })
  }

  function keydown(event: KeyboardEvent): void {
    if (event.altKey || event.metaKey || position === null || !scroller) return
    const page = Math.floor((scroller.clientHeight - LIST_TITLES - HEAD) / STRIKE_ROW) - 1
    const result = step(
      {
        layout,
        columns: columns.map((column) => column.id),
        page,
        moneyRow: (key) => figures.get(key)?.line ?? 0,
      },
      position,
      event.key,
      event.ctrlKey,
    )
    if (result === null) return
    event.preventDefault()
    if ('toggle' in result) void toggle(result.toggle)
    else void moveTo(result.to)
  }

  function click(event: MouseEvent): void {
    const to = positionOf(event.target)
    if (to === null) return
    if (to.row === null) void toggle(to.key)
    else void moveTo(to)
  }
</script>

<div
  bind:this={scroller}
  class="scroller"
  role="treegrid"
  tabindex="-1"
  aria-label="Option chain of {store.underlying}"
  aria-rowcount={layout.count + 1}
  data-testid="chain-grid"
  style:--cols={template}
  style:--list-titles="{LIST_TITLES}px"
  style:--list-row="{LIST_ROW}px"
  style:--strike-titles="{STRIKE_TITLES}px"
  style:--strike-row="{STRIKE_ROW}px"
  onkeydown={keydown}
  onclick={click}
>
  <div class="titles list-titles" role="row" aria-rowindex="1" style:min-width="{rowWidth}px">
    <span role="columnheader"><span class="sr-only">Open</span></span>
    <span role="columnheader">Expiration</span>
    <span role="columnheader" class="num">DTE</span>
    <span role="columnheader" class="kind">Type</span>
    <span role="columnheader" class="num">IV</span>
    <span role="columnheader" class="num">Exp. move</span>
  </div>
  <div class="sizer" style:height="{layout.total}px" style:min-width="{rowWidth}px">
    {#each groups as segment (segment.key)}
      {@const expiration = byKey.get(segment.key)}
      <div class="group" style:top="{segment.offset}px" style:height="{segment.size}px">
        <div class="head" data-testid="head-{segment.key}">
          {#if expiration}
            <ExpirationRow
              {expiration}
              today={store.today}
              open
              index={segment.first}
              active={position?.key === segment.key && position.row === null}
            />
          {/if}
          <div class="titles strike-titles" role="row">
            {#each columns as column (column.id)}
              <span
                role="columnheader"
                class={column.side ?? 'middle'}
                class:first={column.field === 'delta'}
                aria-label={column.words}>{column.title}</span
              >
            {/each}
          </div>
        </div>
      </div>
    {/each}
    {#each rows as item (`${item.key}|${item.row ?? ''}`)}
      {#if item.row === null}
        {@const expiration = byKey.get(item.key)}
        {#if expiration}
          <ExpirationRow
            {expiration}
            today={store.today}
            open={false}
            root={twins.has(item.key)}
            index={item.index}
            active={position?.key === item.key && position.row === null}
            top={item.top}
          />
        {/if}
      {:else}
        <StrikeRow
          {store}
          expiration={item.key}
          row={item.row}
          index={item.index}
          top={item.top}
          {columns}
          figures={figures.get(item.key)}
          active={position?.key === item.key && position.row === item.row ? position.column : null}
        />
      {/if}
    {/each}
  </div>
</div>

<style>
  .scroller {
    --list-cols: 20px minmax(0, 1fr) 48px 48px 64px 84px;
    position: relative;
    flex: 1;
    min-height: 0;
    overflow: auto;
    outline: none;
  }
  .sizer {
    position: relative;
  }
  .titles {
    display: grid;
    align-items: center;
    font-size: 11px;
    color: var(--muted);
    background: var(--panel);
    border-bottom: 1px solid var(--grid);
    white-space: nowrap;
  }
  .list-titles {
    position: sticky;
    top: 0;
    z-index: 3;
    grid-template-columns: var(--list-cols);
    height: var(--list-titles);
    padding: 0 var(--space-3);
  }
  .list-titles .num {
    text-align: right;
  }
  .list-titles .kind {
    padding-left: var(--space-4);
  }
  /* The box of an open expiration: its head sticks inside it, so it stays while the strikes
     scroll and leaves with the last of them. The box itself takes no pointer. */
  .group {
    position: absolute;
    left: 0;
    width: 100%;
    z-index: 2;
    pointer-events: none;
  }
  .head {
    position: sticky;
    top: var(--list-titles);
    pointer-events: auto;
  }
  .strike-titles {
    grid-template-columns: var(--cols);
    height: var(--strike-titles);
  }
  .strike-titles span {
    padding: 0 5px;
    text-align: right;
  }
  .strike-titles .middle {
    text-align: center;
  }
  .strike-titles .call.first {
    color: var(--call);
  }
  .strike-titles .put.first {
    color: var(--put);
  }
  .strike-titles .call.first::before {
    content: 'Calls ';
  }
  .strike-titles .put.first::before {
    content: 'Puts ';
  }
</style>
