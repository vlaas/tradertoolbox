<script lang="ts">
  // A panel of a screen: a header with its title and, where it needs one, the information icon;
  // a body that scrolls on its own when it does not fit (UI-08 base).
  import type { Snippet } from 'svelte'
  import type { Attachment } from 'svelte/attachments'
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

  /** A body that scrolls can be reached and scrolled by the keyboard (WCAG 2.1.1): it is a stop of
   * the Tab key while its content overflows, and only then. */
  const scrollable: Attachment<HTMLElement> = (body) => {
    const look = () => {
      const over = body.scrollHeight > body.clientHeight || body.scrollWidth > body.clientWidth
      if (over) body.setAttribute('tabindex', '0')
      else body.removeAttribute('tabindex')
    }
    const sizes = new ResizeObserver(look)
    sizes.observe(body)
    const content = new MutationObserver(look)
    content.observe(body, { childList: true, subtree: true, characterData: true })
    look()
    return () => {
      sizes.disconnect()
      content.disconnect()
    }
  }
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
