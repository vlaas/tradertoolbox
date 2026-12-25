<script lang="ts">
  // One strike of an open expiration (WB-01 to WB-03): the call side, the strike with its IV,
  // the put side. Its texts are made again when the store says that this row changed, and not
  // otherwise: the row reads the columns of the book, which are no state.
  //
  // - The line of the money lies between two rows and takes none: it is drawn on the edge of the
  //   row below it, with a mark that says what the money is.
  // - The expected range is a tint on the strike and IV cells only.
  // - The side in the money is shaded: the calls below the money, the puts above it.
  // - A side whose quote is stale is muted on the stale tint, and a row whose sides are all stale
  //   as a whole, but for its strike, which is no value (MKT-06, UI-05). The title of such a cell
  //   says the word and the age.
  // - A side that the session of the stream has not confirmed is muted the same way, and its
  //   title says since when (UI-05; decided 2026-12-05, WP-1.5R). The IV follows the side it is
  //   taken from. While nothing of the chain is live, its header says why and no side is marked.
  // - Greeks that are the broker's carry "b" on the delta (decided 2026-12-04, item 14), and an
  //   IV of the row that is the broker's carries it too (`iv_source`).
  // - The legs of the working ticket (WB-04): the bid of a sold leg and the ask of a bought one
  //   are tinted, and the cell beside the strike holds the quantity. A held leg shows its quantity
  //   muted and tints nothing: it is not changed from the chain. A click and the keys are the
  //   grid's (`ChainGrid.svelte`): the cell of the quantity opens the control, with a mark or
  //   without one.
  // - **A held leg is always marked, and a new leg's mark never replaces it** (decided 2026-12-23,
  //   owner; WP-1.8R, session 3). Until then the cell had one mark, and a new leg of the contract, at
  //   zero, left out or counting, took it: the held quantity was in the title alone. Where a contract
  //   has both, the two marks stand one above the other, the held one first (decided 2026-12-25).
  // - **A mark is never cut** (the review of 2026-12-23: "−1000" read "−100"): its type is fitted to
  //   its count of characters against the width of the cell, as the ticket's prices are
  //   (`TicketPanel.svelte`, `.fit`). The widths are in `lib/chain/cells.ts`.
  import { onDestroy, untrack } from 'svelte'
  import { actionOf, cellText, type Column, rowMarks } from '../../lib/chain/cells'
  import { fixed, strikeText } from '../../lib/chain/figures'
  import { contractId, signed } from '../../lib/ticket/step'
  import type { ChainStore } from '../../stores/chain.svelte'
  import type { TicketStore } from '../../stores/ticket.svelte'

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
    ticket,
    expiration,
    row,
    index,
    top,
    columns,
    figures,
    active,
    staleTitle,
    unconfirmedTitle,
  }: {
    store: ChainStore
    ticket: TicketStore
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
    /** The title of a stale cell: the word and the age. */
    staleTitle: string
    /** The title of a cell that the session of the stream has not confirmed. */
    unconfirmedTitle: string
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
  const values = $derived.by(() => {
    void changed.version
    void whole.version
    const rows = store.book.rows(expiration)
    if (rows === undefined || row >= rows.strike.length) return null
    return {
      texts: columns.map((column) => cellText(column, rows, row)),
      // By the receipts: read from the store, so the row is drawn again with a new session.
      ...rowMarks(rows, row, store.liveSinceUs, figures?.money ?? null),
    }
  })
  /** What the working ticket holds of the two contracts of the row. */
  const legs = $derived.by(() => {
    const marks = ticket.marks
    if (strike === undefined || marks.size === 0) return null
    const call = marks.get(contractId(expiration, strike, 'call'))
    const put = marks.get(contractId(expiration, strike, 'put'))
    return call === undefined && put === undefined ? null : { call, put }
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

  /** The name of a cell that a click acts on, for a screen reader; undefined for the others,
   * whose text is their name. */
  function nameOf(column: Column, text: string): string | undefined {
    const action = actionOf(column)
    if (action === null || column.side === null || strike === undefined) return undefined
    if (!values?.[column.side].listed) return undefined
    const contract = `${strikeText(strike)} ${column.side}`
    const stale =
      (values[column.side].stale ? ', stale' : '') +
      (values[column.side].unconfirmed ? ', not confirmed' : '')
    if (action === 'sell') return `Sell one ${contract}, bid ${text}${stale}`
    if (action === 'buy') return `Buy one ${contract}, ask ${text}${stale}`
    const mark = legs?.[column.side]
    // A leg that does not count says so: grey and italics say nothing to a screen reader.
    const idle = mark?.freshOut ? ', left out' : ', not counted'
    const fresh =
      mark === undefined || mark.fresh === null
        ? '0'
        : `${signed(mark.fresh)}${mark.freshCounts ? '' : idle}`
    const held =
      mark === undefined || mark.held === null
        ? ''
        : `, held ${signed(mark.held)}${mark.heldCounts ? '' : ', not counted'}`
    return `Quantity of the ${contract}: ${fresh}${held}; Enter changes it`
  }

  /** Whether a cell is muted: with the row as a whole, but the strike; else a side's cell with
   * its side, and the IV with the side it is taken from. */
  function oldOf(column: Column): boolean {
    if (values === null) return false
    if (values.old) return column.field !== 'strike'
    if (column.side === null) return column.field === 'iv' && values.ivUnconfirmed
    return values[column.side].stale || values[column.side].unconfirmed
  }

  /** Why a muted cell is muted, in words. */
  function whyOld(column: Column): string {
    if (values === null) return ''
    const stale = column.side === null ? values.stale === 'row' : values[column.side].stale
    const unconfirmed =
      column.side === null
        ? values.ivUnconfirmed || values.unconfirmed === 'row'
        : values[column.side].unconfirmed
    const parts = [stale ? staleTitle : '', unconfirmed ? unconfirmedTitle : '']
    // The IV of a row whose one side is stale and whose other is not confirmed.
    return parts.filter((part) => part !== '').join('. ') || staleTitle
  }

  function titleOf(column: Column, old: boolean): string | undefined {
    if (column.field === 'quantity' && column.side !== null) {
      const mark = legs?.[column.side]
      if (mark === undefined) return undefined
      const parts: string[] = []
      if (mark.fresh !== null) {
        const what = mark.freshCounts
          ? `new leg ${signed(mark.fresh)}`
          : mark.freshOut
            ? `new leg ${signed(mark.fresh)}, left out of the calculation`
            : 'new leg at zero, which counts for nothing'
        parts.push(`${what}: click to change or remove it`)
      }
      if (mark.held !== null) {
        const idle = mark.heldCounts ? '' : ', which does not count'
        parts.push(
          `held ${signed(mark.held)}${idle}: not changed from the chain; click for a new leg`,
        )
      }
      return parts.join('; ')
    }
    return old ? whyOld(column) : undefined
  }
</script>

<div
  class="row"
  class:above
  class:below
  class:old={values?.old}
  role="row"
  aria-level="2"
  aria-rowindex={index + 2}
  data-testid="strike-row"
  data-expiration={expiration}
  data-strike={strike}
  data-stale={values?.stale ?? undefined}
  data-unconfirmed={values?.unconfirmed ?? undefined}
  style:transform="translateY({top}px)"
>
  {#each columns as column, c (column.id)}
    {@const side = column.side === null ? undefined : values?.[column.side]}
    {@const mark = column.side === null ? undefined : legs?.[column.side]}
    {@const old = oldOf(column)}
    {@const text = values?.texts[c] ?? ''}
    <!-- The cell at the keyboard's position is the grid's one stop of the Tab key, the strike
         (a row header) as any other cell: the pattern of a grid. -->
    <!-- svelte-ignore a11y_no_noninteractive_tabindex -->
    <div
      class="cell {column.field}"
      class:price={column.price}
      class:itm={inTheMoney(column)}
      class:range={column.side === null && inRange}
      class:old
      class:acts={side?.listed && (column.price || column.field === 'quantity')}
      class:sold={column.field === 'bid' && mark?.freshCounts === true && (mark.fresh ?? 0) < 0}
      class:bought={column.field === 'ask' && mark?.freshCounts === true && (mark.fresh ?? 0) > 0}
      role={column.field === 'strike' ? 'rowheader' : 'gridcell'}
      tabindex={active === column.id ? 0 : undefined}
      title={titleOf(column, old)}
      aria-label={nameOf(column, text)}
      data-col={column.id}
      data-at="{expiration}|{row}|{column.id}"
    >
      {#if column.field === 'quantity'}
        {#if mark !== undefined && (mark.fresh !== null || mark.held !== null)}
          <span class="marks" class:both={mark.fresh !== null && mark.held !== null}>
            {#if mark.held !== null}
              {@const text = signed(mark.held)}
              <span
                class="mark held"
                class:idle={!mark.heldCounts}
                style:--chars={text.length}
                data-testid="quantity-held">{text}</span
              >
            {/if}
            {#if mark.fresh !== null}
              {@const text = signed(mark.fresh)}
              <span
                class="mark"
                class:plus={mark.fresh > 0}
                class:idle={!mark.freshCounts}
                style:--chars={text.length}
                data-testid="quantity">{text}</span
              >
            {/if}
          </span>
        {/if}
      {:else}
        {text}{#if column.field === 'delta' && side?.broker}<abbr title="the broker's Greeks"
            >b</abbr
          >{:else if column.field === 'iv' && values?.ivBroker}<abbr title="the broker's IV">b</abbr
          >{/if}
      {/if}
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
  /* Stale (MKT-06, UI-05): a side, or the row as a whole. Muted text keeps 4.5:1 on the stale
     tint and on nothing darker, so the tint takes the place of the shade and of the range. */
  .cell.old {
    color: var(--muted);
    background: var(--stale-row);
  }
  .row.old {
    background: var(--stale-row);
  }
  .row.old .old {
    background: none;
  }
  abbr {
    margin-left: 2px;
    font-size: 10px;
    color: var(--muted);
    text-decoration: none;
  }
  /* The legs of the working ticket (WB-04). */
  .acts {
    cursor: pointer;
  }
  .sold {
    color: var(--fg);
    background: var(--sold);
  }
  .bought {
    color: var(--fg);
    background: var(--bought);
  }
  /* A stale side keeps its muted text: the leg is then a frame, not a tint. */
  .old.sold,
  .row.old .old.sold {
    color: var(--muted);
    background: var(--stale-row);
    box-shadow: inset 0 0 0 2px var(--loss);
  }
  .old.bought,
  .row.old .old.bought {
    color: var(--muted);
    background: var(--stale-row);
    box-shadow: inset 0 0 0 2px var(--profit);
  }
  .row.old .old.sold,
  .row.old .old.bought {
    background: none;
  }
  .quantity {
    justify-content: center;
    padding: 0 2px;
    container-type: inline-size;
  }
  .marks {
    display: flex;
    flex-direction: column;
    gap: 1px;
    align-items: center;
    min-width: 0;
  }
  /* A mark is never cut: a quantity that is longer than its room takes a smaller type, by its count of
     characters against the width of the cell less the mark's own edge and padding (6 px). A character
     is 0.66 to 0.68 of the type's size wide (measured, `lib/chain/cells.ts`). */
  .mark {
    --most: 12px;
    box-sizing: border-box;
    min-width: 26px;
    max-width: 100%;
    padding: 0 2px;
    font-size: max(8px, min(var(--most), calc((100cqi - 6px) / (var(--chars, 2) * 0.69))));
    font-weight: 600;
    line-height: 18px;
    white-space: nowrap;
    text-align: center;
    color: var(--fg);
    background: var(--sold);
    border: 1px solid var(--loss);
    border-radius: 3px;
  }
  .mark.plus {
    background: var(--bought);
    border-color: var(--profit);
  }
  .mark.held {
    font-weight: 400;
    color: var(--muted);
    background: none;
    border: 1px dashed var(--border);
  }
  /* A leg that does not count, at zero or left out (WP-1.6Z): grey and in italics, without the
     tint of a side, and its bid or ask is not tinted. A held one keeps its dashed line. */
  .mark.idle {
    font-style: italic;
    font-weight: 400;
    color: var(--muted);
    background: none;
    border: 1px dotted var(--muted);
  }
  .mark.held.idle {
    border: 1px dashed var(--border);
  }
  /* A held leg and a new one of one contract: both marks in the row's height, the held one above. */
  .both .mark {
    --most: 10px;
    line-height: 10px;
  }
</style>
