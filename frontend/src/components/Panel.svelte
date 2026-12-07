<script lang="ts">
  // A panel of a screen: a header with its title and, where it needs one, the information icon;
  // a body that scrolls on its own when it does not fit (UI-08 base).
  import type { Snippet } from 'svelte'
  import { scrollable } from '../lib/scrollable'
  import PanelHeader from './PanelHeader.svelte'

  let {
    title,
    children,
    info,
    tools,
    old = false,
  }: {
    title: string
    children: Snippet
    info?: Snippet
    tools?: Snippet
    /** The figures are of a connection that has gone. */
    old?: boolean
  } = $props()
  const id = $props.id()
</script>

<section class="panel" aria-labelledby="panel-{id}" data-old={old || undefined}>
  <PanelHeader id="panel-{id}" {title} chip={old ? 'before the loss' : ''} {tools} {info} />
  <div class="body" {@attach scrollable}>
    {@render children()}
  </div>
</section>

<style>
  .panel {
    display: flex;
    flex-direction: column;
    min-width: 0;
    min-height: 0;
    background: var(--panel);
    border: 1px solid var(--border);
    border-radius: 4px;
  }
  .body {
    flex: 1;
    min-height: 0;
    overflow: auto;
    padding: var(--space-3) var(--space-4);
  }
  .panel[data-old] .body {
    color: var(--muted);
  }
</style>
