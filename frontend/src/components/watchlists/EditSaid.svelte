<script lang="ts" module>
  /** What was not made on a screen that is not shown: its words, the way to its screen, its close. */
  export interface Saying {
    key: string
    words: string
    /** It is no refusal: how much of a list was copied. */
    calm: boolean
    href: string
    way: string
    close(): void
  }
</script>

<script lang="ts">
  // What was not made on a screen that is not shown, said on the screen that is (WP-1.8R, session 2, P4,
  // 2026-12-23): an edit of an own watchlist that still waited when the screen "Watchlists" was left
  // (`stores/listedits.svelte.ts`); and, since session 3, an edit of a ticket that still waited when the
  // workbench was left (`stores/benchsaid.svelte.ts`). A pop-up under the top line, at the menu of the
  // screens, in the top layer, so nothing moves for it. The top line says which there are (`TopBar`).
  //
  // - It takes no focus and is a manual popover: a click elsewhere does not close it unread. The button
  //   of a saying closes that one, and so does its screen, whose own line then says the words.
  // - The link of a saying leads to its screen: to the list that the words are of, or to the workbench.
  let {
    anchor,
    sayings,
  }: {
    /** What it stands under. */
    anchor: () => HTMLElement | null | undefined
    sayings: readonly Saying[]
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
  class:calm={sayings.every((one) => one.calm)}
  popover="manual"
  data-testid="edit-said"
>
  {#each sayings as one (one.key)}
    <div class="saying">
      <p role={one.calm ? 'status' : 'alert'}>{one.words}</p>
      <div class="ways">
        <a href={one.href}>{one.way}</a>
        <button type="button" onclick={() => one.close()}>Close</button>
      </div>
    </div>
  {/each}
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
  .saying + .saying {
    margin-top: var(--space-3);
    padding-top: var(--space-3);
    border-top: 1px solid var(--border);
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
