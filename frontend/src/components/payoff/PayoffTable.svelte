<script lang="ts">
  // The payoff table (WB-07; WP-1.7, part B; decision D7, made exact with the plan of 2026-12-13):
  // the profit and loss of the whole ticket by price and date, from the same grid as the line of
  // the selected date (`store.dated`: with the shift while a shift is asked). The Table view of the
  // panel: it stands for the whole graph.
  //
  // - **Rows** are prices of the answer on multiples of a round step, high to low, and each strike
  //   that counts (decided 2026-12-16), with the edge of its mark on the graph; 25 in the panel, 50
  //   maximised. **Columns** are dates evenly spaced from now to the expiry, as many as
  //   the region's width holds; the selected date is one of them or takes the place of the nearest
  //   date between, so its column stands in the order of the dates and no column moves as it
  //   changes (the owner's look of part B, 2026-12-13; `lib/payoff/table.ts`). The price and the
  //   move take only their width; the dates share the rest, laid out by the heads' widths, so no
  //   figure moves a column either.
  // - **Only the cells that changed are written** (the many cells of WebKit, WP-1.5 part 2): rows
  //   are keyed by price and columns by the date's index, and a cell's text and tint are written
  //   by Svelte only when they differ from what is drawn. A browser test counts the writes.
  // - **The scroll is around the table, not inside it** (the fault of WP-1.6Z): a native table
  //   with a sticky head and a sticky price column in a region that scrolls, a stop of the Tab key
  //   while it overflows (`scrollable`).
  // - **Its own legend line** (UI-11: the legend follows the view): the panel's state first, while
  //   it has words, then what the tints and edges mean, the shift, the unit.
  // - A profit or a loss is the sign and a tint, the text always `--fg` (UI-06).
  import type { Snippet } from 'svelte'
  import { dayOf, hm, hmZoned, micros } from '../../lib/format'
  import { edgeVars, strikeMarks } from '../../lib/payoff/marks'
  import { scrollable } from '../../lib/scrollable'
  import {
    CELL_PAD_PX,
    CHAR_PX,
    columnCount,
    columnsOf,
    LEAST_CELL_PX,
    longestCell,
    ROWS,
    ROWS_MAXIMISED,
    rowIndices,
    tableOf,
    type Column,
  } from '../../lib/payoff/table'
  import type { PayoffStore } from '../../stores/payoff.svelte'

  let {
    store,
    underlying,
    maximised = false,
    muted,
    ivWords,
    zone,
    badge,
  }: {
    store: PayoffStore
    underlying: string
    /** 50 rows in place of 25. */
    maximised?: boolean
    /** The values are of an older answer, or not live. */
    muted: boolean
    /** The shift of the values in words: "IV unchanged", "IV +3 pts". */
    ivWords: string
    zone: string
    /** What the panel says of its state; none for nothing. */
    badge?: Snippet
  } = $props()

  const dated = $derived(store.dated)
  const last = $derived(dated === null ? 0 : Math.max(0, dated.values.length - 1))
  const indices = $derived(
    dated === null
      ? []
      : rowIndices(dated.prices, maximised ? ROWS_MAXIMISED : ROWS, store.strikes),
  )
  /** The legs of each strike, as on the graph. */
  const marks = $derived(strikeMarks(store.figured?.leg ?? []))

  /** The region's inner width: the dates it holds are counted by it. */
  let region = $state<HTMLDivElement>()
  let width = $state(0)
  $effect(() => {
    const element = region
    if (!element) return
    const sizes = new ResizeObserver(() => (width = element.clientWidth))
    sizes.observe(element)
    width = element.clientWidth
    return () => sizes.disconnect()
  })
  /** The px of a column whose longest text has `chars` characters. */
  const columnPx = (chars: number) => chars * CHAR_PX + CELL_PAD_PX
  /** The widths of the price and the move, from their texts: they do not depend on the dates
   * chosen. The table is laid out by its heads' widths (`table-layout: fixed`), so a figure that
   * changes moves no column (the owner, 2026-12-13). */
  const fixed = $derived.by(() => {
    if (dated === null) return { price: 0, move: 0 }
    const rows = tableOf(dated, indices, []).rows
    const longest = (texts: string[]) => Math.max(1, ...texts.map((t) => t.length))
    return {
      price: Math.ceil(columnPx(longest(rows.map((r) => r.priceText)))),
      move: Math.ceil(columnPx(longest(rows.map((r) => r.move)))),
    }
  })
  const chars = $derived(dated === null ? 1 : longestCell(dated, indices))
  const count = $derived(
    dated === null ? 0 : columnCount(width - fixed.price - fixed.move, chars, last),
  )
  const columns = $derived(columnsOf(last, store.shown, count))
  const table = $derived(dated === null ? null : tableOf(dated, indices, columns, marks))
  /** The least width of the table: below it, it scrolls sideways rather than cut its figures. */
  const least = $derived(
    fixed.price + fixed.move + columns.length * Math.max(LEAST_CELL_PX, columnPx(chars)),
  )

  const instantUs = (i: number) => (dated === null ? null : micros(dated.instants[i]))
  /** A column's head: its first line, its second in small type, and its whole date. */
  function head(c: Column): { top: string; bottom: string; title: string } {
    const us = instantUs(c.index)
    const whole = us === null ? '' : `${dayOf(us, zone)} ${hmZoned(us, zone)}`
    const of = c.selected ? 'The selected date: ' : ''
    if (c.kind === 'now') return { top: 'Now', bottom: hm(us, zone), title: `${of}now, ${whole}` }
    const day = dayOf(us, zone).slice(5)
    if (c.kind === 'expiry') {
      return { top: 'Expiry', bottom: day, title: `${of}at expiry, ${whole}` }
    }
    return { top: day, bottom: hm(us, zone), title: `${of}${whole}` }
  }
  const legend = $derived(
    `${ivWords}; profit; loss; the row nearest the price; the rows of the strikes, call or put by the colour, long lighter and short darker; the selected date; dollars, whole ticket`,
  )
</script>

<div class="table" data-testid="payoff-table-view">
  <div class="line">
    {#if badge}<div class="badge">{@render badge()}</div>{/if}
    <!-- The legend of the table (UI-11): the shift first, since a narrow panel cuts its end (at 1024
         by 600 the word of the floor was cut, seen 2026-12-16). -->
    <span class="legend" title={legend} data-testid="payoff-legend">
      <span class="item">{ivWords}</span>
      <span class="item"><span class="swatch p3" aria-hidden="true"></span>profit</span>
      <span class="item"><span class="swatch l3" aria-hidden="true"></span>loss</span>
      <span class="item"
        ><span class="swatch nearest" aria-hidden="true"></span>nearest the price</span
      >
      <span class="item"><span class="swatch long" aria-hidden="true"></span>long strike</span>
      <span class="item"><span class="swatch short" aria-hidden="true"></span>short strike</span>
      <span class="item"><span class="swatch selected" aria-hidden="true"></span>selected date</span
      >
      <span class="item">dollars, whole ticket</span>
    </span>
  </div>
  <div
    bind:this={region}
    class="region"
    role="region"
    aria-label="Payoff table"
    {@attach scrollable}
    data-testid="payoff-table"
    data-answered={store.answered}
  >
    {#if table === null}
      <p class="empty">The payoff table has no answer yet.</p>
    {:else}
      <table class:old={muted} style:width="max(100%, {least}px)">
        <caption class="sr-only">
          Profit and loss of the whole ticket in dollars, by the price of {underlying} and the date,
          {ivWords}. The row nearest the price is marked.
        </caption>
        <thead>
          <tr>
            <th scope="col" class="price" style:width="{fixed.price}px">Price</th>
            <th scope="col" class="move" style:width="{fixed.move}px">Move</th>
            {#each table.columns as c (c.key)}
              {@const h = head(c)}
              <th
                scope="col"
                class="date"
                class:selected={c.selected}
                title={h.title}
                data-index={c.index}>{h.top}<span class="small">{h.bottom}</span></th
              >
            {/each}
          </tr>
        </thead>
        <tbody>
          {#each table.rows as row (row.price)}
            <tr class:nearest={row.nearest} data-testid="payoff-row">
              <th
                scope="row"
                class="price"
                class:strike-edge={row.strike !== null}
                style={row.strike === null ? undefined : edgeVars(row.strike)}
                title={row.strike?.label}
                >{row.priceText}{#if row.strike}<span class="sr-only">
                    strike {row.strike.label}</span
                  >{/if}</th
              >
              <td class="move">{row.move}</td>
              {#each table.columns as c, j (c.key)}
                <td class="cell {row.cells[j].tint}" class:selected={c.selected}
                  >{row.cells[j].text}</td
                >
              {/each}
            </tr>
          {/each}
        </tbody>
      </table>
    {/if}
  </div>
</div>

<style>
  .table {
    display: flex;
    flex: 1 1 auto;
    flex-direction: column;
    gap: var(--space-2);
    min-width: 0;
    min-height: 160px;
    padding: 0 var(--space-4);
  }
  /* One line: the state first, then the legend, cut where the room ends. */
  .line {
    display: flex;
    flex: none;
    align-items: center;
    gap: var(--space-3);
    min-width: 0;
    height: 22px;
  }
  .badge {
    display: flex;
    flex: 0 1 auto;
    min-width: 0;
    max-width: 60%;
  }
  .legend {
    display: block;
    flex: 1 1 0;
    min-width: 0;
    overflow: hidden;
    font-size: 11px;
    line-height: 22px;
    color: var(--muted);
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .item {
    margin-right: var(--space-4);
  }
  .swatch {
    display: inline-block;
    width: 12px;
    height: 10px;
    margin-right: 4px;
    vertical-align: -1px;
    border: 1px solid var(--grid);
  }
  .swatch.nearest {
    border-color: var(--atm);
    border-width: 2px 1px;
  }
  .swatch.long {
    background: linear-gradient(90deg, var(--call-long) 50%, var(--put-long) 50%);
  }
  .swatch.short {
    background: linear-gradient(90deg, var(--call-short) 50%, var(--put-short) 50%);
  }
  .swatch.selected {
    border-color: var(--accent);
    border-width: 1px 2px;
  }
  /* The region scrolls in both directions; the table inside it does not. */
  .region {
    flex: 1 1 0;
    min-height: 0;
    overflow: auto;
    background: var(--bg);
    border: 1px solid var(--grid);
  }
  .empty {
    margin: var(--space-4);
    color: var(--muted);
  }
  table {
    table-layout: fixed;
    border-collapse: separate;
    border-spacing: 0;
    font-size: 12px;
    font-variant-numeric: tabular-nums;
  }
  th,
  td {
    height: 18px;
    padding: 0 6px;
    line-height: 18px;
    text-align: right;
    white-space: nowrap;
    /* Transparent edges: a marked row or column changes a colour, never a size. */
    border: 1px solid transparent;
  }
  thead th {
    position: sticky;
    top: 0;
    z-index: 1;
    height: 30px;
    padding-top: 1px;
    font-size: 11px;
    font-weight: 600;
    line-height: 14px;
    color: var(--fg);
    vertical-align: bottom;
    background: var(--panel);
    border-bottom-color: var(--grid);
  }
  .small {
    display: block;
    font-weight: normal;
    color: var(--muted);
  }
  /* The price and the move take only their width (set on their heads), close together; the dates
     share the rest (the owner's look of part B, 2026-12-13). */
  /* The price stays in view when the table scrolls sideways. */
  .price {
    position: sticky;
    left: 0;
    background-color: var(--panel);
    border-right-color: var(--grid);
  }
  thead .price {
    z-index: 2;
  }
  /* The figures in the font of one width (UI-07); the heads in the page's. */
  tbody th,
  td {
    font-family: var(--mono);
  }
  tbody th {
    font-weight: 600;
  }
  .move {
    color: var(--muted);
  }
  /* Five tints of each side, the strongest the quantity mark's (--bought, --sold): the text keeps
     --fg on each (UI-06). */
  .p1 {
    background: color-mix(in srgb, var(--profit) 6%, transparent);
  }
  .p2 {
    background: color-mix(in srgb, var(--profit) 12%, transparent);
  }
  .p3 {
    background: color-mix(in srgb, var(--profit) 18%, transparent);
  }
  .p4 {
    background: color-mix(in srgb, var(--profit) 24%, transparent);
  }
  .p5 {
    background: var(--bought);
  }
  .l1 {
    background: color-mix(in srgb, var(--loss) 6%, transparent);
  }
  .l2 {
    background: color-mix(in srgb, var(--loss) 12%, transparent);
  }
  .l3 {
    background: color-mix(in srgb, var(--loss) 18%, transparent);
  }
  .l4 {
    background: color-mix(in srgb, var(--loss) 24%, transparent);
  }
  .l5 {
    background: var(--sold);
  }
  /* The row nearest the price: an edge and the weight, not a colour of its text. */
  tr.nearest > * {
    font-weight: 700;
    border-top-color: var(--atm);
    border-bottom-color: var(--atm);
  }
  /* The selected date, where it is a column of its own. */
  .selected {
    border-left-color: var(--accent);
    border-right-color: var(--accent);
  }
  /* Not live, or of an older answer: as the pointer window's rows (UI-05). */
  .old .cell {
    color: var(--muted);
    background: var(--stale-row);
  }
</style>
