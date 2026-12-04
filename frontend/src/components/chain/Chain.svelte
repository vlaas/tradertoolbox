<script lang="ts">
  // The option chain of the workbench (WB-01 to WB-03): its header with the one information icon
  // (the instructions and the legend share it and take no room of the chain, WB-03), what the
  // topic says of the underlying, and the grid. The area is no `Panel`: the grid scrolls by its
  // own rules.
  import { NoteKind, RefusalKind } from '../../gen/s3t/wire/v1/channel_pb'
  import type { ChainStore } from '../../stores/chain.svelte'
  import PanelHeader from '../PanelHeader.svelte'
  import ChainGrid from './ChainGrid.svelte'

  let { store, extras }: { store: ChainStore; extras: number } = $props()
  const id = $props.id()

  /** The values are not those of the subscription as it is now (UI-05): they are shown, muted,
   * and the header says so. */
  const old = $derived(store.started && !store.fresh)
  const chip = $derived(!old ? '' : store.state === 'refused' ? 'ended' : 'not current')
  /** What the subscription does not get, and why. A window whose expiration is not open is
   * left out: it is of an expiration that has just gone from the list, and the store closes it. */
  const notes = $derived(store.notes.filter((note) => note.kind !== NoteKind.WINDOW))
  const failed = $derived(
    [...store.tables].flatMap(([key, state]) =>
      typeof state === 'object' ? [{ key, why: state.failed }] : [],
    ),
  )
</script>

<section class="chain" aria-labelledby="chain-{id}" data-old={old || undefined}>
  <PanelHeader id="chain-{id}" title="Option chain" {chip}>
    {#snippet info()}
      <p>
        Every listed strike of each open expiration. Click the row of an expiration to open or close
        it. Only the rows in view are quoted: a row that scrolls into view has its values after
        about a second.
      </p>
      <p>
        Drag the divider at the right edge for open interest, volume, theta and gamma. With the
        keyboard: the arrow keys move in the grid, Right and Left open and close an expiration, Page
        Up and Page Down move a screen.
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
        <dt>AM</dt>
        <dd>An AM-settled expiration. The others are PM-settled.</dd>
        <dt>b</dt>
        <dd>
          The broker's figure: its IV of the expiration, and the expected move from that IV. The
          other figures are the application's own, from the quotes.
        </dd>
        <dt>—</dt>
        <dd>No value.</dd>
      </dl>
    {/snippet}
  </PanelHeader>
  {#if store.state === 'refused' && store.refused}
    <p class="say error" role="status">
      {store.refused.kind === RefusalKind.UNAVAILABLE ? 'Not available: ' : ''}{store.refused
        .reason || 'The chain has ended.'}
    </p>
  {/if}
  {#each notes as note (`${note.symbol} ${note.kind}`)}
    <p class="say" role="status">{note.symbol}: {note.text}</p>
  {/each}
  {#each failed as one (one.key)}
    <p class="say error" role="status">
      The strikes of {one.key} did not come: {one.why}
      <button type="button" onclick={() => store.retry(one.key)}>Try again</button>
    </p>
  {/each}
  {#if !store.started && store.state !== 'refused'}
    <p class="say muted" role="status">
      {store.state === 'current' ? 'No expiration is listed.' : 'Reading the chain…'}
    </p>
  {/if}
  <ChainGrid {store} {extras} />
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
</style>
