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
  // - **A click makes a leg** (WB-04; decided 2026-12-04, item 18): on a bid it sells one contract
  //   and on an ask it buys one, on the new leg of that contract in the working ticket
  //   (`stores/ticket.svelte.ts`). The place of a quantity beside the strike opens its control,
  //   with a mark or without one: without a leg the control shows 0, and a step makes the leg
  //   (the owner, 2026-12-05). Enter and Space do the same on the cell of the position. A cell of
  //   a side that is not listed does nothing; a dash is a contract without that value, and can be
  //   clicked. The grid holds one control. It stays open when its leg reaches zero, so that a
  //   bought leg is stepped on into a sold one; it closes on remove and when the list scrolls.
  import { tick, untrack } from 'svelte'
  import {
    actionOf,
    columnsOf,
    leastRowWidth,
    staleWords,
    templateOf,
    unconfirmedWords,
  } from '../../lib/chain/cells'
  import { moneyOf, moneyRow, strikeText } from '../../lib/chain/figures'
  import { timeZoned } from '../../lib/format'
  import { type Position, step } from '../../lib/chain/keys'
  import {
    HEAD,
    LIST_ROW,
    LIST_TITLES,
    type Segment,
    STRIKE_ROW,
    STRIKE_TITLES,
  } from '../../lib/chain/layout'
  import type { Contract } from '../../lib/ticket/step'
  import { contractId } from '../../lib/ticket/step'
  import { VirtualList } from '../../lib/virtual.svelte'
  import type { ChainStore } from '../../stores/chain.svelte'
  import { shownZone } from '../../stores/settings.svelte'
  import type { TicketStore } from '../../stores/ticket.svelte'
  import QuantityControl from '../QuantityControl.svelte'
  import ExpirationRow from './ExpirationRow.svelte'
  import StrikeRow, { type Figures } from './StrikeRow.svelte'

  let {
    store,
    ticket,
    extras,
    notes,
  }: {
    store: ChainStore
    /** The working ticket: its legs are marked, and a click changes it. */
    ticket: TicketStore
    /** How many of the revealed columns are shown on each side, 0 to 4. */
    extras: number
    /** The texts of the notes of each expiration, by its key: for the mark in its row. */
    notes: ReadonlyMap<string, readonly string[]>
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

  const staleTitle = $derived(staleWords(store.head?.staleAfterS))
  /** Since when a receipt is live; null while nothing of the chain is (UI-05). */
  const since = $derived(store.liveSinceUs)
  const unconfirmedTitle = $derived(unconfirmedWords(timeZoned(since, shownZone())))

  function look(): void {
    if (!scroller) return
    store.look(scroller.scrollTop, Math.max(0, scroller.clientHeight - LIST_TITLES), extras >= 1)
  }

  /** The control of a quantity, and the leg it is open for. `top` and `left`: where the grid was
   * scrolled to when it opened. */
  let control = $state<QuantityControl>()
  let controlled = $state.raw<{
    at: Position
    contract: Contract
    top: number
    left: number
  } | null>(null)
  /** The mark whose control was open when the pointer went down: that click closes the control
   * (a click outside a pop-up does), and does not open it again. */
  let pressed: string | null = null
  /** What the ticket holds of the contract of the open control. */
  const controlledMark = $derived(
    controlled === null
      ? undefined
      : ticket.marks.get(
          contractId(
            controlled.contract.expiration,
            controlled.contract.strike,
            controlled.contract.right,
          ),
        ),
  )
  /** The quantity of its new leg; 0 also where there is none. */
  const controlledQuantity = $derived(controlledMark?.fresh ?? 0)
  /** Whether its new leg is left out; null where there is none to leave out. */
  const controlledOut = $derived(
    controlledMark === undefined || controlledMark.fresh === null ? null : controlledMark.freshOut,
  )
  const controlledWhat = $derived(
    controlled === null
      ? ''
      : `the ${strikeText(controlled.contract.strike)} ${controlled.contract.right} of ${
          byKey.get(controlled.contract.expiration)?.date ?? controlled.contract.expiration
        }`,
  )

  /** The contract of a cell of a strike row and what a click on the cell does; null for a cell
   * that does nothing. */
  function cellOf(
    to: Position,
  ): { contract: Contract; action: 'sell' | 'buy' | 'quantity' } | null {
    if (to.row === null) return null
    const column = columns.find((one) => one.id === to.column)
    const rows = store.book.rows(to.key)
    if (column === undefined || column.side === null || rows === undefined) return null
    const action = actionOf(column)
    if (action === null || to.row >= rows.strike.length) return null
    // A side that is not listed at the strike: an empty cell does nothing.
    if (rows[column.side].symbol[to.row] === '') return null
    return {
      contract: { expiration: to.key, strike: rows.strike[to.row], right: column.side },
      action,
    }
  }

  /** Do what a click on a cell does. `byPointer`: it is a click, and not a key. */
  function act(to: Position, byPointer = false): void {
    const cell = cellOf(to)
    if (cell === null) return
    if (cell.action === 'sell') ticket.step(cell.contract, -1)
    else if (cell.action === 'buy') ticket.step(cell.contract, 1)
    else {
      const { expiration, strike, right } = cell.contract
      const id = contractId(expiration, strike, right)
      if (byPointer && pressed === id) return
      const anchor = elementAt(to)
      if (anchor === null) return
      // In one step: a control that has just closed for another mark tells so later, and that
      // word must find this one open (the browser then says nothing of the closing).
      controlled = {
        at: to,
        contract: cell.contract,
        top: scroller?.scrollTop ?? 0,
        left: scroller?.scrollLeft ?? 0,
      }
      control?.open(anchor)
    }
  }

  /** Remove the leg of the open control, where it has one, and close the control. A leg at zero
   * is a leg: this is what takes it away for good (WP-1.6Z). */
  function removed(): void {
    if (controlled === null) return
    if (controlledOut !== null) ticket.remove(controlled.contract)
    control?.close()
  }

  function controlClosed(): void {
    const was = controlled
    if (was === null) return
    controlled = null
    // The focus goes back to the cell, unless the person has put it elsewhere (a browser gives
    // it back by itself when the pop-up held it).
    const focus = document.activeElement
    if (focus === null || focus === document.body) elementAt(was.at)?.focus({ preventScroll: true })
  }

  // The control is of the ticket it was opened on (decided 2026-12-19, WP-1.8): when another one takes
  // the place, its next step would make a leg there that nobody asked for.
  let place = untrack(() => ticket.place)
  $effect(() => {
    if (ticket.place === place) return
    place = ticket.place
    control?.dismiss()
  })

  function pointerdown(): void {
    if (controlled === null) pressed = null
    else {
      const { expiration, strike, right } = controlled.contract
      pressed = contractId(expiration, strike, right)
    }
  }

  /** A scroll closes the control: it is placed at its mark, which moves away. Not the scroll
   * that the page made itself to bring the clicked row into view (`moveTo`): the browser tells
   * of that one after the control has opened, and the control closed at once (the review of
   * 2026-12-05). So the control is closed only when the grid is no longer where it was when the
   * control opened; nothing is left to wait for an event that may not come. */
  function scrolled(): void {
    look()
    if (controlled === null || !scroller) return
    if (scroller.scrollTop !== controlled.top || scroller.scrollLeft !== controlled.left) {
      control?.close()
    }
  }

  // Once per scrolling element: what the list reads and writes while it mounts is no reason to
  // mount it again.
  $effect(() => {
    const element = scroller
    if (!element) return
    const unmount = untrack(() => list.mount(element))
    element.addEventListener('scroll', scrolled, { passive: true })
    return () => {
      element.removeEventListener('scroll', scrolled)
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
    else if ('act' in result) void act(result.act)
    else void moveTo(result.to)
  }

  function click(event: MouseEvent): void {
    const to = positionOf(event.target)
    if (to === null) return
    if (to.row === null) void toggle(to.key)
    else void moveTo(to).then(() => act(to, true))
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
  onpointerdowncapture={pointerdown}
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
              nowUs={store.head?.dataTimeUs}
              open
              interest={extras >= 1}
              {since}
              notes={notes.get(segment.key)}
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
            nowUs={store.head?.dataTimeUs}
            open={false}
            {since}
            legs={ticket.counts.get(item.key) ?? 0}
            notes={notes.get(item.key)}
            root={twins.has(item.key)}
            index={item.index}
            active={position?.key === item.key && position.row === null}
            top={item.top}
          />
        {/if}
      {:else}
        <StrikeRow
          {store}
          {ticket}
          {staleTitle}
          {unconfirmedTitle}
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
<QuantityControl
  bind:this={control}
  quantity={controlledQuantity}
  what={controlledWhat}
  onless={() => controlled && ticket.step(controlled.contract, -1)}
  onmore={() => controlled && ticket.step(controlled.contract, 1)}
  out={controlledOut}
  onout={(out) =>
    controlled && ticket.leaveOut({ held: false, contract: controlled.contract }, out)}
  onremove={removed}
  onclose={controlClosed}
/>

<style>
  .scroller {
    /* The open mark's column takes the chain's information icon in the titles row, with room
       before "Expiration" (the owner, 2026-12-11). */
    --list-cols: 26px minmax(0, 1fr) 48px 48px 64px 84px;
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
