<script lang="ts">
  // The payoff's pointer window (WP-1.7S, S4; decided 2026-12-11, product definition 6.3). It
  // takes the place of the legend line and the readout strip of part A: the price and its move,
  // each line with its stroke, its name and its P/L, the probabilities below and above at expiry
  // and on the selected date, the model and its marks. The legend of the lines is here, with the
  // values it explains, and behind the panel's icon (UI-11).
  //
  // - **In the top layer, and it never takes the focus** (UI-09): a native pop-up shown by hand
  //   (`popover="manual"`). Showing it moves no focus, and nothing closes it but this component,
  //   so the plot keeps the focus and the keys go on moving the pointer. Until it is pinned the
  //   mouse passes through it.
  // - **Placed beside the graph** (`lib/payoff/window.ts`): left of it over the chain's edge, above
  //   it where the areas stack, inside the plot away from the pointer where neither has room; and
  //   inside the plot where the panel is maximised (`inside`; WP-1.7, part B), on the left unless
  //   the person moved it with its button (the owner's look of part B, 2026-12-13): pinned, the
  //   window has a button that moves it to the other side.
  // - **Always the same rows, of a fixed width** (`windowRows`): a new price changes texts and
  //   moves nothing (the rule of WP-1.6). Each text is cut, its whole in its title.
  // - **Pinned** by a click on the plot (`PayoffGraph`); a second click, Esc, its close or a click
  //   elsewhere take it away. The click elsewhere still acts on what it hits (a click on a bid
  //   sells): it is seen on its way down and not stopped.
  // - `data-values` is the readout's JSON, for the tests of WB-10.
  import { STROKES } from '../../lib/payoff/draw'
  import { type Corner, placeWindow, type Side } from '../../lib/payoff/window'
  import type { WindowRows } from '../../lib/payoff/words'

  let {
    rows,
    values,
    shown,
    pinned,
    muted,
    oddsLive,
    oddsTitle,
    marks,
    at,
    inside = null,
    onside,
    graph,
    plot,
    onunpin,
  }: {
    /** What the window shows; null for nothing pointed at. */
    rows: WindowRows | null
    /** The readout as JSON (`data-values`); undefined for none. */
    values: string | undefined
    /** A price is pointed at. */
    shown: boolean
    pinned: boolean
    /** The lines are of an older answer, or not live. */
    muted: boolean
    /** The probabilities are live. */
    oddsLive: boolean
    /** Why the probabilities are not live, their assumptions and notes. */
    oddsTitle: string
    /** The marks of the probabilities at the pointer: "extrapolated", "unreliable". */
    marks: string
    /** Where the pointer is across the plot, from 0 to 1; null for none. */
    at: number | null
    /** Inside the plot on this side, whatever room there is beside it: the panel is maximised. */
    inside?: Corner | null
    /** Moves the window inside the plot to the other side. */
    onside?: (to: Corner) => void
    /** The graph with its labels, and its plot: the window stands beside them. */
    graph: HTMLElement | undefined
    plot: HTMLElement | undefined
    /** The window is taken away: pinned no more, no price pointed at. */
    onunpin: () => void
  } = $props()

  let box = $state<HTMLDivElement>()
  /** The graph has a size: it is not inside a hidden tab. */
  let seen = $state(true)
  const showing = $derived(shown && seen && rows !== null)
  /** Where it stood when last placed: the place inside the plot follows the pointer. */
  let side: Side | null = null

  function place(): void {
    const element = box
    if (!element || !graph || !plot || !element.matches(':popover-open')) return
    const p = plot.getBoundingClientRect()
    const root = document.documentElement
    const spot = placeWindow(
      graph.getBoundingClientRect(),
      p,
      { width: element.offsetWidth, height: element.offsetHeight },
      { width: root.clientWidth, height: root.clientHeight },
      at === null ? null : p.left + at * p.width,
      inside,
    )
    element.style.left = `${spot.left}px`
    element.style.top = `${spot.top}px`
    element.dataset.side = spot.side
    side = spot.side
  }

  // Shown and hidden by hand; placed as it is shown.
  $effect(() => {
    const element = box
    if (!element) return
    const open = element.matches(':popover-open')
    if (showing && !open) {
      element.showPopover()
      place()
    } else if (!showing && open) element.hidePopover()
  })

  // Inside the plot it keeps away from the pointer; maximised or back, it is placed again.
  $effect(() => {
    void at
    void inside
    if (showing && (side === 'inside' || inside)) place()
  })

  // Placed again while the page scrolls or the window changes size.
  $effect(() => {
    if (!showing) return
    let frame = 0
    const again = () => {
      cancelAnimationFrame(frame)
      frame = requestAnimationFrame(place)
    }
    addEventListener('scroll', again, true)
    addEventListener('resize', again)
    return () => {
      cancelAnimationFrame(frame)
      removeEventListener('scroll', again, true)
      removeEventListener('resize', again)
    }
  })

  // A hidden tab hides the graph: the window goes with it, and comes back with it.
  $effect(() => {
    const element = graph
    if (!element) return
    const sizes = new ResizeObserver(() => {
      seen = element.clientWidth > 0
      if (seen) requestAnimationFrame(place)
    })
    sizes.observe(element)
    return () => sizes.disconnect()
  })

  // A click elsewhere takes the pinned window away, and still acts on what it hits.
  $effect(() => {
    if (!pinned) return
    const down = (event: PointerEvent) => {
      const target = event.target as Node | null
      if (target !== null && (plot?.contains(target) || box?.contains(target))) return
      onunpin()
    }
    document.addEventListener('pointerdown', down, true)
    return () => document.removeEventListener('pointerdown', down, true)
  })

  /** Taken away from inside: the focus goes back to the plot. */
  function unpinned(): void {
    onunpin()
    plot?.focus({ preventScroll: true })
  }

  function keyed(event: KeyboardEvent): void {
    if (event.key !== 'Escape') return
    event.preventDefault()
    unpinned()
  }
</script>

<div
  bind:this={box}
  class="window"
  class:pinned
  popover="manual"
  role="group"
  aria-label="Values at the pointer"
  data-testid="payoff-window"
  data-values={values}
  data-pinned={pinned ? true : undefined}
>
  {#if rows}
    <div class="head">
      <span class="price" title={rows.price} data-testid="payoff-window-price">{rows.price}</span>
      <span class="move">{rows.move}</span>
      {#if pinned && inside !== null && onside}
        {@const to = inside === 'left' ? 'right' : 'left'}
        <!-- Pinned, the mouse reaches it: the window moves to the other side of the plot. -->
        <button
          type="button"
          class="side"
          tabindex="0"
          aria-label="Move the values to the {to} of the graph"
          title="Move the values to the {to} of the graph"
          onclick={() => onside(to)}
          onkeydown={keyed}
          data-testid="payoff-window-side">{to === 'right' ? '→' : '←'}</button
        >
      {/if}
      {#if pinned}
        <!-- An explicit tabindex: WebKit's Tab passes over a plain button (PopupButton). -->
        <button
          type="button"
          class="close"
          tabindex="0"
          aria-label="Unpin the values"
          title="Unpin the values (Esc)"
          onclick={unpinned}
          onkeydown={keyed}
          data-testid="payoff-window-close">×</button
        >
      {/if}
    </div>
    <table class="lines" class:old={muted}>
      <tbody>
        {#each rows.lines as line (line.key)}
          <tr title={line.title} data-testid="payoff-window-line">
            <td class="stroke"
              ><svg aria-hidden="true" viewBox="0 0 24 6"
                ><line
                  x1="0"
                  y1="3"
                  x2="24"
                  y2="3"
                  class={line.key}
                  stroke-width={STROKES[line.key].width}
                  stroke-dasharray={STROKES[line.key].dash.join(' ') || undefined}
                /></svg
              ></td
            >
            <td class="name">{line.name}</td>
            <td class="value">{line.value}</td>
          </tr>
        {/each}
      </tbody>
    </table>
    <table class="odds" class:old={!oddsLive} title={oddsTitle || undefined}>
      <thead>
        <tr>
          <th scope="col"><span class="sr-only">Probability at</span></th>
          <th scope="col">Below</th>
          <th scope="col">Above</th>
        </tr>
      </thead>
      <tbody>
        {#each rows.odds as odds (odds.key)}
          <tr
            title={odds.reason === null ? undefined : `${odds.name}: ${odds.reason}`}
            data-testid="payoff-odds-{odds.key}"
          >
            <th scope="row">{odds.name}</th>
            <td>{odds.below}</td>
            <td>{odds.above}</td>
          </tr>
        {/each}
      </tbody>
    </table>
    <div class="model" title={rows.model + (marks ? ` · ${marks}` : '')}>
      {rows.model}{#if marks}<span class="marks"> · {marks}</span>{/if}
    </div>
  {/if}
</div>

<style>
  /* A fixed width and fixed rows: what it says changes, its size does not. */
  .window {
    position: fixed;
    inset: auto;
    /* "Selected date, IV unchanged" whole beside a P/L of seven figures (264 px cut it). */
    width: 300px;
    margin: 0;
    padding: var(--space-3) var(--space-4);
    overflow: hidden;
    font-size: 12px;
    line-height: 18px;
    color: var(--fg);
    /* The panel's colour, not the pop-ups': the tint of not live keeps muted text at 4.5:1 there
       (UI-06; on --popup the dark theme's muted headers fell below it, seen 2026-12-12). */
    background: var(--panel);
    border: 1px solid var(--border);
    border-radius: 6px;
    box-shadow: 0 6px 16px rgb(0 0 0 / 35%);
    pointer-events: none;
  }
  .window.pinned {
    border-color: var(--accent);
    pointer-events: auto;
  }
  .head {
    display: flex;
    align-items: center;
    gap: var(--space-3);
    height: 22px;
  }
  .price {
    overflow: hidden;
    font-weight: 600;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .move {
    flex: none;
    color: var(--muted);
    white-space: nowrap;
  }
  .close,
  .side {
    flex: none;
    width: 22px;
    height: 22px;
    padding: 0;
    line-height: 1;
  }
  /* At the head's right end: the side's button, then the close. */
  .side,
  .close {
    margin-left: auto;
  }
  .side + .close {
    margin-left: var(--space-2);
  }
  table {
    width: 100%;
    border-collapse: collapse;
    table-layout: fixed;
  }
  td,
  th {
    height: 18px;
    padding: 0;
    overflow: hidden;
    font-weight: normal;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .lines .stroke {
    width: 30px;
  }
  .stroke svg {
    display: block;
    width: 24px;
    height: 6px;
  }
  .stroke .expiry {
    stroke: var(--fg);
  }
  .stroke .date {
    stroke: var(--accent);
  }
  .stroke .now {
    stroke: var(--muted);
  }
  .lines .value {
    width: 76px;
    text-align: right;
  }
  .odds {
    margin-top: var(--space-2);
  }
  .odds thead th {
    height: 16px;
    font-size: 11px;
    color: var(--muted);
    text-align: right;
  }
  .odds thead th:first-child,
  .odds tbody th {
    text-align: left;
  }
  .odds thead th:not(:first-child),
  .odds td {
    width: 58px;
    text-align: right;
  }
  .model {
    height: 18px;
    margin-top: var(--space-2);
    overflow: hidden;
    font-size: 11px;
    color: var(--muted);
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  /* Not live (UI-05): muted on the tint of a stale row. */
  .old {
    color: var(--muted);
    background: var(--stale-row);
  }
</style>
