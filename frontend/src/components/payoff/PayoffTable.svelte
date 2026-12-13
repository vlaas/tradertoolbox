<script lang="ts">
  // The payoff table (WB-07; WP-1.7, part B; decision D7, made exact with the plan of 2026-12-13):
  // the profit and loss of the whole ticket by price and date, from the same grid as the line of
  // the selected date (`store.dated`: with the shift while a shift is asked). The Table view of the
  // panel: it stands for the whole graph.
  //
  // - **Rows** are prices of the answer on round multiples of its step, high to low; 25 in the
  //   panel, 50 maximised. **Columns** are now, five dates between, the expiry, and the selected
  //   date as an eighth where it is none of them (`lib/payoff/table.ts`).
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
  import { scrollable } from '../../lib/scrollable'
  import {
    columnsOf,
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
  const columns = $derived(columnsOf(last, store.shown))
  const indices = $derived(
    dated === null ? [] : rowIndices(dated.prices, maximised ? ROWS_MAXIMISED : ROWS),
  )
  const table = $derived(dated === null ? null : tableOf(dated, indices, columns))

  const instantUs = (i: number) => (dated === null ? null : micros(dated.instants[i]))
  /** A column's head: its first line, its second in small type, and its whole date. */
  function head(c: Column): { top: string; bottom: string; title: string } {
    const us = instantUs(c.index)
    const whole = us === null ? '' : `${dayOf(us, zone)} ${hmZoned(us, zone)}`
    if (c.kind === 'now') return { top: 'Now', bottom: hm(us, zone), title: `Now, ${whole}` }
    const day = dayOf(us, zone).slice(5)
    if (c.kind === 'expiry') return { top: 'Expiry', bottom: day, title: `At expiry, ${whole}` }
    return {
      top: day,
      bottom: hm(us, zone),
      title: c.selected ? `The selected date, ${whole}` : whole,
    }
  }
  const legend = $derived(
    `Profit; loss; the row nearest the price; the selected date; ${ivWords}; dollars, whole ticket`,
  )
</script>

<div class="table" data-testid="payoff-table-view">
  <div class="line">
    {#if badge}<div class="badge">{@render badge()}</div>{/if}
    <!-- The legend of the table (UI-11). -->
    <span class="legend" title={legend} data-testid="payoff-legend">
      <span class="item"><span class="swatch p3" aria-hidden="true"></span>profit</span>
      <span class="item"><span class="swatch l3" aria-hidden="true"></span>loss</span>
      <span class="item"
        ><span class="swatch nearest" aria-hidden="true"></span>nearest the price</span
      >
      <span class="item"><span class="swatch selected" aria-hidden="true"></span>selected date</span
      >
      <span class="item">{ivWords}</span>
      <span class="item">dollars, whole ticket</span>
    </span>
  </div>
  <div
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
      <table class:old={muted}>
        <caption class="sr-only">
          Profit and loss of the whole ticket in dollars, by the price of {underlying} and the date,
          {ivWords}. The row nearest the price is marked.
        </caption>
        <thead>
          <tr>
            <th scope="col" class="price">Price</th>
            <th scope="col" class="move">Move</th>
            {#each table.columns as c (c.index)}
              {@const h = head(c)}
              <th scope="col" class="date" class:selected={c.selected} title={h.title}
                >{h.top}<span class="small">{h.bottom}</span></th
              >
            {/each}
          </tr>
        </thead>
        <tbody>
          {#each table.rows as row (row.price)}
            <tr class:nearest={row.nearest} data-testid="payoff-row">
              <th scope="row" class="price">{row.priceText}</th>
              <td class="move">{row.move}</td>
              {#each table.columns as c, j (c.index)}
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
    min-width: 100%;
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
  /* The price stays in view when the table scrolls sideways. */
  .price {
    position: sticky;
    left: 0;
    background: var(--panel);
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
