<script lang="ts">
  // The header of a panel: its title, a chip for its state, its tools, and the one information
  // icon (UI-11 base). `Panel` has it, and so has an area that is no `Panel` because it scrolls by
  // its own rules (the option chain, WP-1.5).
  import type { Snippet } from 'svelte'
  import InfoButton from './InfoButton.svelte'

  let {
    id,
    title,
    chip = '',
    tools,
    info,
  }: {
    /** The id of the title, for the `aria-labelledby` of the area. */
    id: string
    title: string
    /** A word on the state of what the panel shows; none when it is as it should be. */
    chip?: string
    tools?: Snippet
    info?: Snippet
  } = $props()
</script>

<header>
  <h2 {id}>{title}</h2>
  {#if chip}<span class="chip">{chip}</span>{/if}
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
    padding: var(--space-2) var(--space-4);
    border-bottom: 1px solid var(--border);
  }
  h2 {
    font-size: 14px;
    font-weight: 600;
  }
</style>
