<script lang="ts">
  // The option chain of the workbench (WB-01 to WB-03): the one information icon (the instructions
  // and the legend share it and take no room of the chain, WB-03), what the topic says of the
  // underlying, and the grid. The area is no `Panel`: the grid scrolls by its own rules.
  //
  // - **No header** (WP-1.7S, S1; decided 2026-12-11): the title stays for a screen reader. The
  //   icon stands over the first column of the titles row, which is empty, and outside the grid,
  //   before it: the grid keeps its keys and its one stop of the Tab key. The chain's state is
  //   said in the top line (`screens/Workbench.svelte`).
  //
  // - **Values that are not current say why** (UI-05; decided 2026-12-04, item 17): the
  //   connection is lost, the subscription has ended, the page was hidden and its subscription
  //   is asked again, or it waits for its snapshot. The values stay, muted.
  // - **The notes** (item 15): of the underlying and of the open expirations as lines, every one
  //   in the information box, and a mark in the row of an expiration.
  // - **The word on the working ticket** (WB-04: why a click was not taken) stands in the ticket
  //   panel's line since WP-1.6, with the words of every other edit of the ticket.
  // - **Where the lines stand.** The notes and a table that did not come stand below the grid,
  //   not above it as the plan had it: they come and go while the chain is
  //   in use (a note "no forward yet" stands for the first seconds of an expiration), and a line
  //   above the grid moves every row by its height when it does. What is said while there is no
  //   row to click stays above: the chain is being read, or has ended before it listed anything.
  import { RefusalKind } from '../../gen/s3t/wire/v1/channel_pb'
  import { staleWords } from '../../lib/chain/cells'
  import { byExpiration, linesOf, shownLines } from '../../lib/chain/notes'
  import type { ChainStore } from '../../stores/chain.svelte'
  import type { TicketStore } from '../../stores/ticket.svelte'
  import InfoButton from '../InfoButton.svelte'
  import ChainGrid from './ChainGrid.svelte'

  let { store, ticket, extras }: { store: ChainStore; ticket: TicketStore; extras: number } =
    $props()
  const id = $props.id()

  /** Nothing of the chain is live (UI-05): its values are shown, muted, and the top line says
   * why, in the words of the live rule (`lib/live.ts`, `reasonOf`). The store says it, as every
   * topic store does. */
  const old = $derived(store.started && store.reason !== null)
  /** What the subscription does not get and why, and what the expirations say of themselves. */
  const lines = $derived(linesOf(store.notes, store.expirations))
  const marked = $derived(byExpiration(lines))
  const shown = $derived(shownLines(lines, store.open))
  const failed = $derived(
    [...store.tables].flatMap(([key, state]) =>
      typeof state === 'object' ? [{ key, why: state.failed }] : [],
    ),
  )
</script>

<section class="chain" aria-labelledby="chain-{id}" data-old={old || undefined}>
  <h2 id="chain-{id}" class="sr-only">Option chain</h2>
  {#snippet info()}
    <InfoButton label="About Option chain">
      <p>
        Every listed strike of each open expiration. Click the row of an expiration to open or close
        it. Only the rows in view are quoted: a row that scrolls into view has its values after
        about a second.
      </p>
      <p>
        Click a bid to sell one contract and an ask to buy one: the leg goes into the working
        ticket. The mark beside the strike shows the quantity of the leg. Click that place, with a
        mark or without one, to set the quantity: less and more step through zero from bought to
        sold, and remove takes the leg away. A leg at zero stays in the ticket, and the control can
        leave a leg out of the calculation for a while: either is marked grey and in italics, and
        its bid or ask is not tinted. A held leg is shown muted and is not changed here.
      </p>
      <p>
        Drag the divider at the right edge for open interest, volume, theta and gamma. With the
        keyboard: the arrow keys move in the grid, Right and Left open and close an expiration, Page
        Up and Page Down move a screen, Enter or Space does what a click on the cell does.
      </p>
      <dl class="legend">
        <dt><span class="swatch line"></span></dt>
        <dd>
          At the money: the forward of the expiration (Fwd), or the price of the underlying while
          there is no forward (Spot).
        </dd>
        <dt><span class="swatch range"></span></dt>
        <dd>The expected range of the expiration: the money plus and minus the expected move.</dd>
        <dt><span class="swatch itm"></span></dt>
        <dd>In the money.</dd>
        <dt><span class="swatch stale"></span></dt>
        <dd>
          {staleWords(store.head?.staleAfterS)}. A side is marked, or the row when both sides are. A
          side that the stream has not confirmed since it came back is marked the same way.
        </dd>
        <dt><span class="swatch sold"></span></dt>
        <dd>The bid of a leg that is sold, and its quantity.</dd>
        <dt><span class="swatch bought"></span></dt>
        <dd>The ask of a leg that is bought, and its quantity.</dd>
        <dt>AM</dt>
        <dd>An AM-settled expiration. The others are PM-settled.</dd>
        <dt>b</dt>
        <dd>
          The broker's figure: its IV of the expiration and the expected move from that IV, and on a
          delta the broker's Greeks of that contract. The other figures are the application's own,
          from the quotes.
        </dd>
        <dt>!</dt>
        <dd>A note on the expiration: point at its row.</dd>
        <dt>—</dt>
        <dd>No value.</dd>
      </dl>
      {#if lines.length > 0}
        <p class="noted">Notes</p>
        <ul class="notes">
          {#each lines as line, i (i)}
            <li>{line.about}: {line.text}</li>
          {/each}
        </ul>
      {/if}
    </InfoButton>
  {/snippet}
  {#snippet ended(below: boolean)}
    {#if store.state === 'refused' && store.refused}
      <p class="say error" class:below role="status">
        {store.refused.kind === RefusalKind.UNAVAILABLE ? 'Not available: ' : ''}{store.refused
          .reason || 'The chain has ended.'}
      </p>
    {/if}
  {/snippet}
  {#if !store.started}{@render ended(false)}{/if}
  {#if !store.started && store.state !== 'refused'}
    <p class="say muted" role="status">
      {store.state === 'current'
        ? 'No expiration is listed.'
        : store.reason === 'connection lost'
          ? 'The connection is lost: the chain is read when it is back.'
          : 'Reading the chain…'}
    </p>
  {/if}
  <div class="area">
    <!-- Before the grid: the grid's one stop of the Tab key stays next to the divider. -->
    <span class="icon">{@render info()}</span>
    <ChainGrid {store} {ticket} {extras} notes={marked} />
  </div>
  <!-- What comes and goes while the chain is in use stands below the grid: a line above it
       would move every row by its height, under the pointer of a person who is about to click a
       bid. -->
  {#if store.started}{@render ended(true)}{/if}
  {#if shown.length > 0}
    <div class="lines" data-testid="chain-notes">
      {#each shown as line, i (i)}
        <p class="say below" role="status">{line.about}: {line.text}</p>
      {/each}
    </div>
  {/if}
  {#each failed as one (one.key)}
    <p class="say below error" role="status">
      The strikes of {one.key} did not come: {one.why}
      <button type="button" onclick={() => store.retry(one.key)}>Try again</button>
    </p>
  {/each}
</section>

<style>
  .chain {
    display: flex;
    flex-direction: column;
    min-width: 0;
    min-height: 0;
    height: 100%;
    background: var(--panel);
    border: 1px solid var(--border);
    border-radius: 4px;
  }
  .chain[data-old] :global(.scroller) {
    color: var(--muted);
  }
  /* The grid and its icon: the icon over the first column of the titles row (26 px, the
     open mark's column of the list, after the row's padding: 6 px are left before
     "Expiration"), above the sticky titles (theirs is 3). */
  .area {
    position: relative;
    display: flex;
    flex: 1 1 auto;
    flex-direction: column;
    min-height: 0;
  }
  .icon {
    position: absolute;
    top: 3px;
    left: var(--space-3);
    z-index: 4;
    display: flex;
    justify-content: center;
    width: 20px;
  }
  .say {
    flex: none;
    margin: 0;
    padding: var(--space-2) var(--space-4);
    border-bottom: 1px solid var(--grid);
    overflow-wrap: anywhere;
  }
  .say button {
    margin-left: var(--space-3);
  }
  .say.below {
    border-top: 1px solid var(--grid);
    border-bottom: none;
  }
  /* The notes take at most four lines of the chain's height. */
  .lines {
    flex: none;
    max-height: 104px;
    overflow: auto;
  }
  .noted {
    margin-top: var(--space-4);
    font-weight: 600;
  }
  .notes {
    margin: 0;
    padding-left: var(--space-5);
  }
  .legend {
    display: grid;
    grid-template-columns: 28px minmax(0, 1fr);
    gap: var(--space-2) var(--space-3);
    align-items: baseline;
    margin: 0;
  }
  .legend dt {
    color: var(--muted);
    font-weight: 600;
  }
  .legend dd {
    margin: 0;
  }
  .swatch {
    display: inline-block;
    width: 20px;
    height: 11px;
    vertical-align: middle;
    border-radius: 2px;
  }
  .swatch.line {
    height: 2px;
    background: var(--atm);
  }
  /* On the colour of the chain's rows, as the cells have them: the tint over it, and the shade
     beside it. */
  .swatch.range {
    background: linear-gradient(var(--range), var(--range)), var(--panel);
    border: 1px solid var(--border);
  }
  .swatch.itm {
    background: linear-gradient(90deg, var(--panel) 50%, var(--itm) 50%);
    border: 1px solid var(--border);
  }
  .swatch.stale {
    background: linear-gradient(var(--stale-row), var(--stale-row)), var(--panel);
    border: 1px solid var(--border);
  }
  .swatch.sold {
    background: linear-gradient(var(--sold), var(--sold)), var(--panel);
    border: 1px solid var(--loss);
  }
  .swatch.bought {
    background: linear-gradient(var(--bought), var(--bought)), var(--panel);
    border: 1px solid var(--profit);
  }
</style>
