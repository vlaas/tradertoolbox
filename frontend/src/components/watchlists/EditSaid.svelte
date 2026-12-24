<script lang="ts">
  // What was not made of an own watchlist, said on another screen than "Watchlists" (WP-1.8R, session 2, P4,
  // 2026-12-23): an edit still waited when that screen was left (`stores/listedits.svelte.ts`). A pop-up
  // under the top line, at the menu of the screens, in the top layer, so nothing moves for it.
  //
  // - It takes no focus and is a manual popover: a click elsewhere does not close it unread. Its button
  //   does, and so does the screen "Watchlists", whose line then says the words.
  // - Its link leads to the list that the words are of, or to the screen.
  import { hashOf } from '../../lib/route'
  import { listEdits } from '../../stores/listedits.svelte'

  let {
    anchor,
  }: {
    /** What it stands under. */
    anchor: () => HTMLElement | null | undefined
  } = $props()
  let box = $state<HTMLDivElement>()

  function place(): void {
    const at = anchor()?.getBoundingClientRect()
    if (!box || !at) return
    box.style.left = `${Math.max(4, at.left)}px`
    box.style.top = `${at.bottom + 8}px`
  }

  $effect(() => {
    place()
    if (box && !box.matches(':popover-open')) box.showPopover()
  })
</script>

<svelte:window onresize={place} />

<div
  bind:this={box}
  class="said"
  class:calm={listEdits.calm}
  popover="manual"
  data-testid="edit-said"
>
  <p role={listEdits.calm ? 'status' : 'alert'}>{listEdits.said.join(' ')}</p>
  <div class="ways">
    <a href={hashOf('watchlists', { list: listEdits.about })}
      >{listEdits.about ? 'Show the list' : 'Show the watchlists'}</a
    >
    <button type="button" onclick={() => listEdits.close()}>Close</button>
  </div>
</div>

<style>
  .said {
    position: fixed;
    inset: auto;
    margin: 0;
    width: max-content;
    max-width: min(380px, calc(100vw - 8px));
    padding: var(--space-3) var(--space-4);
    color: var(--fg);
    background: var(--popup);
    border: 1px solid var(--accent);
    border-left: 3px solid var(--error);
    border-radius: 6px;
    box-shadow: 0 8px 20px rgb(0 0 0 / 55%);
  }
  .said.calm {
    border-left-color: var(--accent);
  }
  p {
    margin: 0;
    overflow-wrap: anywhere;
  }
  .ways {
    display: flex;
    gap: var(--space-4);
    align-items: center;
    justify-content: flex-end;
    margin-top: var(--space-3);
  }
</style>
