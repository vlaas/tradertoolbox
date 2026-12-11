<script lang="ts">
  // The header of a panel: its title, marks beside it, a chip for its state, its tools, and the
  // one information icon (UI-11 base). `Panel` has it: the panels of the Status screen, which keep
  // their titles. The workbench's panels have none since WP-1.7S (decided 2026-12-11): the chain
  // and the payoff since S1 and S2, the ticket and the probabilities since S3; their icon stands
  // in their first row.
  //
  // The chip comes and goes with the state, so it stands left of the spacer and is cut to one
  // line with its whole text in a title: what stands right of it is not moved (WP-1.6: nothing
  // that comes and goes may move what is clicked).
  import type { Snippet } from 'svelte'
  import InfoButton from './InfoButton.svelte'

  let {
    id,
    title,
    chip = '',
    marks,
    tools,
    info,
  }: {
    /** The id of the title, for the `aria-labelledby` of the area. */
    id: string
    title: string
    /** A word on the state of what the panel shows; none when it is as it should be. */
    chip?: string
    /** Small marks beside the title, such as one for notes. */
    marks?: Snippet
    tools?: Snippet
    info?: Snippet
  } = $props()
</script>

<header>
  <h2 {id}>{title}</h2>
  {@render marks?.()}
  {#if chip}<span class="chip" title={chip}>{chip}</span>{/if}
  <span class="spacer"></span>
  {@render tools?.()}
  {#if info}<InfoButton label="About {title}">{@render info()}</InfoButton>{/if}
</header>

<style>
  header {
    display: flex;
    flex: none;
    align-items: center;
    gap: var(--space-4);
    min-width: 0;
    padding: var(--space-2) var(--space-4);
    border-bottom: 1px solid var(--border);
  }
  h2 {
    flex: none;
    font-size: 14px;
    font-weight: 600;
  }
  /* A block, not the flex box of the global chip: only a block's text is cut with an ellipsis. */
  .chip {
    display: block;
    flex: 0 1 auto;
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    line-height: 20px;
  }
</style>
