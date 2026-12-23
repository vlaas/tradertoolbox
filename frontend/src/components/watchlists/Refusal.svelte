<script lang="ts">
  // What was refused, said in a small pop-up at the place it was asked for: a name that is taken at its
  // field, a symbol that was not opened at its row (WP-1.8, part 5; decided 2026-12-23, P3 and P7). It
  // has the look of the symbol box's refusal and is in the top layer, so nothing moves for it. Esc, a
  // click elsewhere, or its holder closes it.
  import { placeAt } from '../../lib/place'

  let {
    words,
    anchor,
    id,
    testid,
    onclose,
  }: {
    /** What to say; empty for nothing. */
    words: string
    /** What it stands at. */
    anchor: () => HTMLElement | null | undefined
    /** The id of the text, for `aria-describedby`. */
    id: string
    testid: string
    /** It was closed by the person. */
    onclose: () => void
  } = $props()
  let box = $state<HTMLDivElement>()

  $effect(() => {
    if (!box) return
    const at = words === '' ? null : anchor()
    if (!at) {
      if (box.matches(':popover-open')) box.hidePopover()
      return
    }
    placeAt(box, at.getBoundingClientRect())
    if (!box.matches(':popover-open')) box.showPopover()
  })
</script>

<div
  bind:this={box}
  class="refusal"
  popover="auto"
  data-testid={testid}
  ontoggle={(event) => event.newState === 'closed' && onclose()}
>
  {#if words !== ''}<p {id} role="alert">{words}</p>{/if}
</div>

<style>
  .refusal {
    position: fixed;
    inset: auto;
    margin: 0;
    width: max-content;
    max-width: min(340px, calc(100vw - 8px));
    padding: var(--space-3) var(--space-4);
    color: var(--fg);
    background: var(--popup);
    border: 1px solid var(--accent);
    border-left: 3px solid var(--error);
    border-radius: 6px;
    box-shadow: 0 8px 20px rgb(0 0 0 / 55%);
  }
  p {
    margin: 0;
    overflow-wrap: anywhere;
  }
</style>
