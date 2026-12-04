<script lang="ts">
  // One strike of an open expiration (WB-01 to WB-03): the call side, the strike with its IV,
  // the put side. Its texts are made again when the store says that this row changed, and not
  // otherwise: the row reads the columns of the book, which are no state.
  //
  // - The line of the money lies between two rows and takes none: it is drawn on the edge of the
  //   row below it, with a mark that says what the money is.
  // - The expected range is a tint on the strike and IV cells only.
  // - The side in the money is shaded: the calls below the money, the puts above it.
  import { onDestroy, untrack } from 'svelte'
  import { cellText, type Column } from '../../lib/chain/cells'
  import { fixed } from '../../lib/chain/figures'
  import type { ChainStore } from '../../stores/chain.svelte'

  /** What a row needs of its expiration, as plain values. */
  export interface Figures {
    /** The money, or null while there is none. */
    money: number | null
    /** What the money is. */
    source: 'forward' | 'spot' | null
    /** The row that the line lies above; the count of the rows for a line below the last. */
    line: number | null
    /** The number of rows. */
    count: number
    /** The ends of the expected range. */
    low: number | null
    high: number | null
  }

  let {
    store,
    expiration,
    row,
    index,
    top,
    columns,
    figures,
    active,
  }: {
    store: ChainStore
    /** The key of the expiration. */
    expiration: string
    row: number
    /** Its place among the items of the list, from 0. */
    index: number
    top: number
    columns: readonly Column[]
    figures: Figures | undefined
    /** The column of the keyboard's position when it is on this row. */
    active: string | null
  } = $props()

  // A row is of one strike of one expiration for as long as it is in the page (the grid keys its
  // rows by them), so it takes its two numbers once and gives the one of the row back when it
  // leaves. Not as a derived value with an effect beside it: the grid makes its list of rows anew
  // with every scroll, and a row that let its number go then would take none back.
  const chain = untrack(() => store)
  const key = untrack(() => expiration)
  const at = untrack(() => row)
  const changed = chain.watch(key, at)
  const whole = chain.whole(key)
  onDestroy(() => chain.release(key, at))

  const strike = $derived.by(() => {
    void whole.version
    return store.book.rows(expiration)?.strike[row]
  })
  const texts = $derived.by(() => {
    void changed.version
    void whole.version
    const rows = store.book.rows(expiration)
    if (rows === undefined || row >= rows.strike.length) return null
    return columns.map((column) => cellText(column, rows, row))
  })

  const money = $derived(figures?.money ?? null)
  const inRange = $derived(
    strike !== undefined &&
      figures !== undefined &&
      figures.low !== null &&
      figures.high !== null &&
      strike >= figures.low &&
      strike <= figures.high,
  )
  const above = $derived(figures?.line === row)
  const below = $derived(
    figures !== undefined && figures.line === figures.count && row === figures.count - 1,
  )
  const middle = $derived(columns.findIndex((column) => column.id === 'strike'))

  function inTheMoney(column: Column): boolean {
    if (strike === undefined || money === null || column.field === 'quantity') return false
    return column.side === 'call' ? strike < money : column.side === 'put' && strike > money
  }
</script>

<div
  class="row"
  class:above
  class:below
  role="row"
  aria-level="2"
  aria-rowindex={index + 2}
  data-testid="strike-row"
  data-expiration={expiration}
  data-strike={strike}
  style:transform="translateY({top}px)"
>
  {#each columns as column, c (column.id)}
    <!-- The cell at the keyboard's position is the grid's one stop of the Tab key, the strike
         (a row header) as any other cell: the pattern of a grid. -->
    <!-- svelte-ignore a11y_no_noninteractive_tabindex -->
    <div
      class="cell {column.field}"
      class:price={column.price}
      class:itm={inTheMoney(column)}
      class:range={column.side === null && inRange}
      role={column.field === 'strike' ? 'rowheader' : 'gridcell'}
      tabindex={active === column.id ? 0 : undefined}
      data-col={column.id}
      data-at="{expiration}|{row}|{column.id}"
    >
      {texts?.[c] ?? ''}
    </div>
  {/each}
  {#if (above || below) && money !== null}
    <span class="money" style:grid-column="{middle + 1} / span 2" data-testid="money"
      >{figures?.source === 'forward' ? 'Fwd' : 'Spot'} {fixed(money, 2)}</span
    >
  {/if}
</div>

<style>
  .row {
    position: absolute;
    top: 0;
    left: 0;
    display: grid;
    grid-template-columns: var(--cols);
    width: 100%;
    height: var(--strike-row);
    border-bottom: 1px solid var(--grid);
  }
  /* The line of the money: on the edge between this row and its neighbour. */
  .above::before,
  .below::after {
    content: '';
    position: absolute;
    left: 0;
    right: 0;
    height: 2px;
    background: var(--atm);
    z-index: 1;
    pointer-events: none;
  }
  .above::before {
    top: -1px;
  }
  .below::after {
    bottom: -1px;
  }
  .money {
    position: absolute;
    top: -6px;
    justify-self: center;
    z-index: 1;
    padding: 0 5px;
    font-size: 9px;
    font-weight: 700;
    line-height: 11px;
    color: var(--bg);
    background: var(--atm);
    border-radius: 3px;
    white-space: nowrap;
    pointer-events: none;
  }
  .below .money {
    top: auto;
    bottom: -6px;
  }
  .cell {
    display: flex;
    align-items: center;
    justify-content: flex-end;
    min-width: 0;
    padding: 0 5px;
    overflow: hidden;
    white-space: nowrap;
  }
  /* The cell of the keyboard's position, however the focus came to it: by a key or a click. */
  .cell:focus {
    outline: 2px solid var(--accent);
    outline-offset: -2px;
  }
  .price {
    font-family: var(--mono);
  }
  .delta,
  .openInterest,
  .volume,
  .theta,
  .gamma {
    color: var(--muted);
  }
  /* The revealed columns are narrow: a count of six digits fits them at this size. */
  .openInterest,
  .volume,
  .theta,
  .gamma {
    font-size: 12px;
  }
  .strike {
    justify-content: center;
    font-weight: 600;
  }
  .iv {
    justify-content: center;
  }
  .itm {
    background: var(--itm);
  }
  .range {
    background: var(--range);
  }
</style>
