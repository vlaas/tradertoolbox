<script lang="ts">
  // The payoff graph (WB-07, WB-16, WB-17; WP-1.7). The owner chose an own canvas on 2026-12-10,
  // after a trial against ECharts 6.1.0 (decision D1).
  //
  // - **The canvas** draws what has no text (`lib/payoff/draw.ts`). **Everything with text is DOM
  //   above it**: the ticks, the marks of the strikes, the breakevens and the price, and the edge
  //   marks. The text keeps its contrast in both themes (UI-06), and none of it covers the place
  //   that is pointed at for long. The pointer line is an element moved by a transform, so a move
  //   of the pointer draws nothing on the canvas.
  // - **The keys reach the pointer** (decision D11): the plot is a slider. The arrows move it by
  //   one price of the grid, PageUp and PageDown by ten, Home and End go to the ends, Esc takes it
  //   away. A screen reader hears the readout as the slider's value. The canvas says nothing to
  //   it; the graph has a summary in words, and the Table view stands for the whole graph.
  // - **The pointer window is pinned here** (WP-1.7S, S4; `PointerWindow`): a click on the plot
  //   pins it and focuses the plot, a second click unpins it, and so do Enter and Esc. Pinned, the
  //   price stays where it was clicked while the mouse moves or leaves, and the keys move it;
  //   unpinned, the focus leaving the plot takes the pointer away.
  // - **What is drawn of the legs is of the legs that count** (the store's `strikes`).
  // - **The panel's state stands in a badge at the plot's top left corner** (WP-1.7S, S2; decided
  //   2026-12-11): beside the plot, not inside it, since the slider's children are not its own
  //   controls. The pointer passes through it, except at its close.
  import type { Snippet } from 'svelte'
  import { decimal } from '../../lib/format'
  import { type Colours, coloursAt, draw, type Picture } from '../../lib/payoff/draw'
  import { rowIndex } from '../../lib/payoff/interpolate'
  import { edgeMarks, stagger, strikeMarks, strikeText } from '../../lib/payoff/marks'
  import { priceAtX, ticks, valueAxis, xOf, yOf } from '../../lib/payoff/scale'
  import { dollars } from '../../lib/ticket/panel'
  import type { PayoffStore } from '../../stores/payoff.svelte'

  let {
    store,
    pointer = $bindable(null),
    pinned = $bindable(false),
    element = $bindable(),
    plot = $bindable(),
    muted,
    summary,
    valuetext,
    badge,
  }: {
    store: PayoffStore
    /** The price under the pointer; null for none. */
    pointer?: number | null
    /** The pointer window is pinned: the price stays while the mouse moves. */
    pinned?: boolean
    /** The graph with its labels, and its plot: the pointer window stands beside them. */
    element?: HTMLDivElement
    plot?: HTMLDivElement
    /** The lines are of an older answer, or not live. */
    muted: boolean
    /** The graph in words, for a screen reader. */
    summary: string
    /** The readout, as the value of the slider. */
    valuetext: string
    /** What the panel says of its state, over the plot's top left corner; none for nothing. */
    badge?: Snippet
  } = $props()

  const id = $props.id()
  let canvas = $state<HTMLCanvasElement>()
  let width = $state(0)
  let height = $state(0)
  /** Bumped when the theme changes: the colours are read again. */
  let theme = $state(0)
  /** How many times the canvas was drawn, and when last (the page's clock, `performance.now()`):
   * for the tests and the measurement of PRF-02, which reads beside them how many grids the store
   * had taken (`data-answered`): a draw seen after an answer was taken shows it. */
  let drawn = $state(0)
  let drawnAt = $state(0)

  /** The price axis: the prices the questions are asked over. */
  const low = $derived(store.prices?.low ?? 0)
  const high = $derived(store.prices?.high ?? 0)
  const plain = $derived(store.plain?.answer ?? null)
  const dated = $derived(store.dated)
  const evaluated = $derived(store.evaluated)
  const payoff = $derived(evaluated?.payoff)

  const expiry = $derived(plain === null ? null : plain.values[plain.values.length - 1])
  const now = $derived(plain === null ? null : plain.values[0])
  const date = $derived(dated === null ? null : dated.values[rowIndex(dated, store.shown)])

  /** The values of the lines at expiry and now within the axis: the P/L axis (scale.ts). */
  const axis = $derived.by(() => {
    if (plain === null) return valueAxis([])
    const inside = (row: number[] | null) =>
      row === null ? null : row.filter((_, i) => plain.prices[i] >= low && plain.prices[i] <= high)
    return valueAxis([inside(expiry), inside(now)])
  })
  const yTicks = $derived(ticks(axis.bottom, axis.top, Math.max(3, Math.round(height / 60))))
  const xTicks = $derived(high > low ? ticks(low, high, Math.max(3, Math.round(width / 90))) : [])

  const breakevens = $derived((payoff?.breakeven ?? []).filter((b) => b > 0))
  const strikes = $derived(strikeMarks(evaluated?.leg ?? []))
  const inside = (price: number) => price >= low && price <= high

  /** About 6.6 px a character of the 11 px type, and the padding. */
  const widthOf = (text: string) => text.length * 6.6 + 10

  const strikeChips = $derived.by(() => {
    const shown = strikes.filter((s) => inside(s.strike))
    const at = shown.map((s) => ({ x: xOf(s.strike, low, high, width), width: widthOf(s.label) }))
    const rows = stagger(at, 2)
    return shown.map((s, i) => ({ ...s, left: at[i].x, row: rows[i] }))
  })
  const beChips = $derived.by(() => {
    const shown = breakevens.filter(inside)
    const labels = shown.map((b) => `BE ${decimal(b, 2)}`)
    const at = shown.map((b, i) => ({ x: xOf(b, low, high, width), width: widthOf(labels[i]) }))
    const rows = stagger(at, 2)
    return shown.map((b, i) => ({ value: b, label: labels[i], left: at[i].x, row: rows[i] }))
  })
  const spot = $derived(store.spot)
  const edges = $derived(
    plain === null || expiry === null || payoff === undefined
      ? []
      : edgeMarks({
          prices: plain.prices,
          expiry,
          profitUnlimited: payoff.profitUnlimited,
          lossUnlimited: payoff.lossUnlimited,
          atZero: payoff.atZero,
          strikes: store.strikes,
          breakevens: payoff.breakeven,
        }),
  )
  const edgeTop = (value: number) =>
    `${Math.max(10, Math.min(88, (yOf(value, axis, height) / Math.max(1, height)) * 100))}%`

  const picture: Picture = $derived({
    width,
    height,
    low,
    high,
    axis,
    prices: plain?.prices ?? [],
    expiry,
    date,
    now,
    band: store.band,
    strikes: store.strikes,
    breakevens,
    spot,
    yTicks,
    muted,
  })

  // The size of the plot.
  $effect(() => {
    const element = plot
    if (!element) return
    const sizes = new ResizeObserver(() => {
      width = element.clientWidth
      height = element.clientHeight
    })
    sizes.observe(element)
    width = element.clientWidth
    height = element.clientHeight
    return () => sizes.disconnect()
  })

  // The theme: the colours are read again when it changes.
  $effect(() => {
    const light = matchMedia('(prefers-color-scheme: light)')
    const bump = () => (theme += 1)
    light.addEventListener('change', bump)
    const attributes = new MutationObserver(bump)
    attributes.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ['data-theme', 'data-palette'],
    })
    return () => {
      light.removeEventListener('change', bump)
      attributes.disconnect()
    }
  })

  // The canvas, drawn in the next frame after what it shows changed.
  let colours: Colours | null = null
  let seenTheme = -1
  let frame = 0
  $effect(() => {
    const p = picture
    const t = theme
    const c = canvas
    if (!c) return
    cancelAnimationFrame(frame)
    frame = requestAnimationFrame(() => {
      const ratio = window.devicePixelRatio || 1
      const w = Math.round(p.width * ratio)
      const h = Math.round(p.height * ratio)
      if (c.width !== w) c.width = w
      if (c.height !== h) c.height = h
      const ctx = c.getContext('2d')
      if (!ctx) return
      if (colours === null || t !== seenTheme) {
        colours = coloursAt(c)
        seenTheme = t
      }
      ctx.setTransform(ratio, 0, 0, ratio, 0, 0)
      draw(ctx, p, colours)
      drawnAt = Math.round(performance.now() * 10) / 10
      drawn += 1
    })
    return () => cancelAnimationFrame(frame)
  })

  // ------------------------------------------------------------------ the pointer

  /** The step of the keys: one price of the grid. */
  const step = $derived(
    store.prices === null ? 1 : (store.prices.high - store.prices.low) / (store.prices.count - 1),
  )

  function moved(event: MouseEvent): void {
    if (!plot || !(high > low)) return
    const box = plot.getBoundingClientRect()
    const x = Math.max(0, Math.min(box.width, event.clientX - box.left))
    pointer = priceAtX(x, low, high, box.width)
  }

  /** The price of the grid nearest a price. */
  function snapped(price: number): number {
    if (store.prices === null) return price
    const i = Math.round((price - low) / step)
    return Math.max(low, Math.min(high, low + i * step))
  }

  function keyed(event: KeyboardEvent): void {
    if (!(high > low)) return
    const from = pointer === null ? snapped(spot ?? (low + high) / 2) : snapped(pointer)
    let to: number | null = from
    if (event.key === 'ArrowRight' || event.key === 'ArrowUp') to = from + step
    else if (event.key === 'ArrowLeft' || event.key === 'ArrowDown') to = from - step
    else if (event.key === 'PageUp') to = from + 10 * step
    else if (event.key === 'PageDown') to = from - 10 * step
    else if (event.key === 'Home') to = low
    else if (event.key === 'End') to = high
    else if (event.key === 'Escape' && pointer !== null) to = null
    else if (event.key === 'Enter') {
      // The keys pin the window as a click does.
      event.preventDefault()
      if (pointer === null) pointer = from
      pinned = !pinned
      return
    } else return
    event.preventDefault()
    if (to === null) pinned = false
    pointer = to === null ? null : Math.max(low, Math.min(high, to))
  }

  /** A click pins the pointer window where it is, and a second click unpins it; the plot takes
   * the focus, as a slider does. */
  function clicked(event: MouseEvent): void {
    plot?.focus({ preventScroll: true })
    moved(event)
    pinned = !pinned
  }

  const pointerX = $derived(pointer === null ? null : xOf(pointer, low, high, width))
</script>

<div
  bind:this={element}
  class="graph"
  role="group"
  aria-label="Payoff graph"
  aria-describedby="payoff-summary-{id}"
  data-testid="payoff-graph"
  data-drawn={drawn}
  data-drawn-at={drawnAt}
  data-answered={store.answered}
  data-revision={store.plain?.revision}
  data-low={low}
  data-high={high}
>
  <p id="payoff-summary-{id}" class="sr-only">{summary}</p>
  <div class="ylabels" aria-hidden="true">
    {#each yTicks as v (v)}
      <span style:top="{yOf(v, axis, height)}px">{dollars(v)}</span>
    {/each}
  </div>
  <div
    bind:this={plot}
    class="plot"
    class:old={muted}
    role="slider"
    tabindex="0"
    aria-label="Price under the pointer"
    aria-valuemin={low}
    aria-valuemax={high}
    aria-valuenow={pointer ?? spot ?? low}
    aria-valuetext={valuetext}
    data-testid="payoff-plot"
    onpointermove={(e) => {
      if (!pinned) moved(e)
    }}
    onpointerleave={() => {
      if (!pinned) pointer = null
    }}
    onclick={clicked}
    onkeydown={keyed}
    onblur={() => {
      if (!pinned) pointer = null
    }}
  >
    <canvas bind:this={canvas} aria-hidden="true" style:width="{width}px" style:height="{height}px"
    ></canvas>
    <div class="marks" aria-hidden="true">
      {#each strikeChips as chip (chip.strike)}
        <span
          class="chip-mark strike {chip.kind}"
          style:left="{chip.left}px"
          style:top="{4 + chip.row * 18}px"
          data-testid="payoff-strike">{chip.label}</span
        >
      {/each}
      {#each beChips as chip (chip.value)}
        <span
          class="chip-mark be"
          style:left="{chip.left}px"
          style:top="{42 + chip.row * 18}px"
          data-testid="payoff-breakeven">{chip.label}</span
        >
      {/each}
      {#if spot !== null && inside(spot)}
        <span
          class="chip-mark spot"
          style:left="{xOf(spot, low, high, width)}px"
          data-testid="payoff-spot">{decimal(spot, 2)}</span
        >
      {/if}
      {#each edges as edge (edge.side)}
        <span
          class="edge {edge.side} {edge.tone ?? ''}"
          style:top={edgeTop(edge.value)}
          data-testid="payoff-edge-{edge.side}">{edge.text}</span
        >
      {/each}
      {#if pointerX !== null}
        <span
          class="pointer"
          style:transform="translateX({pointerX}px)"
          data-testid="payoff-pointer"
        ></span>
      {/if}
    </div>
  </div>
  {#if badge}<div class="badge">{@render badge()}</div>{/if}
  <div class="xlabels" aria-hidden="true">
    {#each xTicks as p (p)}
      <span style:left="{xOf(p, low, high, width)}px">{strikeText(p)}</span>
    {/each}
  </div>
</div>

<style>
  /* Positioned: the summary for a screen reader is placed against it, inside the right side's
     scroll area. Placed against the page it made the page itself scroll (seen 2026-12-10). */
  .graph {
    position: relative;
    display: grid;
    flex: 1 1 auto;
    grid-template-columns: 64px minmax(0, 1fr);
    grid-template-rows: minmax(0, 1fr) 18px;
    min-height: 160px;
  }
  .ylabels {
    position: relative;
    grid-column: 1;
    grid-row: 1;
  }
  .ylabels span {
    position: absolute;
    right: var(--space-3);
    font-size: 11px;
    color: var(--muted);
    transform: translateY(-50%);
    white-space: nowrap;
  }
  .plot {
    position: relative;
    grid-column: 2;
    grid-row: 1;
    min-width: 0;
    min-height: 0;
    overflow: hidden;
    background: var(--bg);
    border: 1px solid var(--grid);
    cursor: crosshair;
    touch-action: none;
  }
  canvas {
    position: absolute;
    inset: 0;
    display: block;
  }
  /* Over the plot's top left corner, in the plot's cell of the grid: the pointer passes through
     it to the plot, except at a control in it. */
  .badge {
    z-index: 2;
    display: flex;
    grid-column: 2;
    grid-row: 1;
    align-self: start;
    justify-self: start;
    max-width: calc(100% - 2 * var(--space-2));
    min-width: 0;
    margin: var(--space-2);
    pointer-events: none;
  }
  .badge :global(button) {
    pointer-events: auto;
  }
  .marks {
    position: absolute;
    inset: 0;
    pointer-events: none;
  }
  .xlabels {
    position: relative;
    grid-column: 2;
    grid-row: 2;
  }
  .xlabels span {
    position: absolute;
    top: 1px;
    font-size: 11px;
    color: var(--muted);
    transform: translateX(-50%);
    white-space: nowrap;
  }
  /* A mark's text is the text colour on the panel, with an edge in its colour (UI-06). */
  .chip-mark {
    position: absolute;
    padding: 0 4px;
    font-size: 11px;
    line-height: 16px;
    color: var(--fg);
    background: var(--bg);
    border: 1px solid var(--border);
    border-radius: 3px;
    transform: translateX(-50%);
    white-space: nowrap;
  }
  .strike.call {
    border-left: 3px solid var(--call);
  }
  .strike.put {
    border-left: 3px solid var(--put);
  }
  .strike.both {
    border-left: 3px solid var(--call);
    border-right: 3px solid var(--put);
  }
  .be {
    border-color: var(--selection);
  }
  .spot {
    bottom: 4px;
    border-color: var(--atm);
    font-weight: 600;
  }
  .edge {
    position: absolute;
    padding: 1px 6px;
    font-size: 11px;
    font-weight: 600;
    color: var(--fg);
    background: var(--popup);
    border: 1px solid var(--border);
    border-radius: 3px;
    transform: translateY(-50%);
    white-space: nowrap;
  }
  .edge.left {
    left: 6px;
  }
  .edge.right {
    right: 6px;
  }
  .edge.profit {
    border-color: var(--profit);
    border-width: 1px 1px 1px 3px;
  }
  .edge.loss {
    border-color: var(--loss);
    border-width: 1px 1px 1px 3px;
  }
  .pointer {
    position: absolute;
    top: 0;
    bottom: 0;
    left: 0;
    width: 0;
    border-left: 1px dotted var(--fg);
    will-change: transform;
  }
  .old .chip-mark,
  .old .edge {
    color: var(--muted);
  }
</style>
