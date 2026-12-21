<script lang="ts">
  // The symbol box of the workbench, in the top line, with its link button (API-07, UI-01; WP-1.8,
  // part 3; product definition 6.3, "Decided 2026-12-19"). What a choice does is the window's store
  // (`stores/following.svelte.ts`).
  //
  // - **The box shows the window's symbol,** and while it is typed in, what is typed: a symbol that
  //   another window chooses meanwhile changes this window and not the text. Enter chooses it; Esc, or
  //   leaving the box, gives the window's symbol back. A window that loses the focus keeps the text.
  // - **A symbol that is not opened is said here** (decided 2026-12-20): in a pop-up under the box, in
  //   the top layer, so that nothing moves; the box gets an error edge and keeps the text to be
  //   mended. While the symbol is asked about the box is muted.
  // - **The link button** lets the window stand on its own, and links it again. The exception is
  //   marked: an unlinked window's button is tinted and edged. The box gave it its room, so the top
  //   line kept its width. It has a `tabindex`, so that WebKit's Tab reaches it (`PopupButton`).
  import { symbolOf } from '../lib/following'
  import { placeAt } from '../lib/place'
  import type { Following } from '../stores/following.svelte'
  import Icon from './Icon.svelte'

  let { following }: { following: Following } = $props()
  const id = $props.id()
  let input = $state<HTMLInputElement>()
  let box = $state<HTMLDivElement>()
  /** What is being typed; null while the box shows the window's symbol. */
  let draft = $state<string | null>(null)

  const refusal = $derived(following.refusal)
  const shown = $derived(draft ?? refusal?.symbol ?? following.asking ?? following.symbol)

  $effect(() => {
    if (!box || !input) return
    if (refusal === null) {
      if (box.matches(':popover-open')) box.hidePopover()
      return
    }
    placeAt(box, input.getBoundingClientRect())
    if (!box.matches(':popover-open')) box.showPopover()
  })

  function submit(event: SubmitEvent): void {
    event.preventDefault()
    const next = symbolOf(shown)
    draft = null
    if (next !== '') void following.choose(next)
  }

  function typed(event: Event & { currentTarget: HTMLInputElement }): void {
    draft = event.currentTarget.value
    following.hush()
  }

  function back(): void {
    draft = null
    following.hush()
  }

  function left(): void {
    // The browser's window has lost the focus, and not the box: the person is in another window.
    if (document.activeElement !== input) back()
  }

  /** Esc was this box's: a maximised payoff, which leaves at the key's end, takes it for used. */
  let escaped = false

  function keydown(event: KeyboardEvent): void {
    escaped = event.key === 'Escape' && (draft !== null || refusal !== null)
    if (escaped) back()
  }

  function keyup(event: KeyboardEvent): void {
    if (event.key === 'Escape' && escaped) event.preventDefault()
  }

  function toggled(event: ToggleEvent): void {
    // Closed by Esc or by a click elsewhere, and not by a text that is typed on.
    if (event.newState === 'closed') following.hush()
  }
</script>

<form class="bar" onsubmit={submit} aria-label="Underlying">
  <input
    bind:this={input}
    class="symbol"
    class:asking={following.asking !== null && draft === null}
    value={shown}
    aria-label="Symbol"
    aria-busy={following.asking !== null}
    aria-invalid={refusal !== null}
    aria-describedby={refusal !== null ? `refusal-${id}` : undefined}
    placeholder="Symbol"
    autocomplete="off"
    autocapitalize="characters"
    spellcheck="false"
    maxlength="32"
    oninput={typed}
    onkeydown={keydown}
    onkeyup={keyup}
    onblur={left}
  />
  <button
    type="button"
    tabindex="0"
    class="link"
    class:unlinked={!following.linked}
    aria-label="Follow the other windows"
    aria-pressed={following.linked}
    title={following.linked
      ? 'Linked: the symbol and the ticket follow the other linked windows. Click to let this window keep its own'
      : 'Unlinked: this window keeps its own symbol and its own ticket, and moves no other. Click to link it'}
    data-testid="link"
    onclick={() => following.link(!following.linked)}
    ><Icon name={following.linked ? 'link' : 'unlink'} size={16} /></button
  >
</form>
<div bind:this={box} class="refusal" popover="auto" data-testid="symbol-refused" ontoggle={toggled}>
  {#if refusal !== null}<p id="refusal-{id}" role="alert">{refusal.words}</p>{/if}
</div>

<style>
  .bar {
    display: flex;
    flex: none;
    gap: var(--space-2);
  }
  /* 168 px until WP-1.8, part 3: the link button and its gap are taken from it. */
  .symbol {
    width: 138px;
    height: 26px;
    font-size: 15px;
    font-weight: 600;
  }
  .symbol.asking {
    color: var(--muted);
  }
  .symbol[aria-invalid='true'] {
    border-color: var(--error);
  }
  .link {
    display: inline-flex;
    flex: none;
    align-items: center;
    justify-content: center;
    width: 26px;
    height: 26px;
    padding: 0;
    color: var(--muted);
  }
  .link.unlinked {
    color: var(--fg);
    background: var(--range);
    border-color: var(--accent);
  }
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
  .refusal p {
    margin: 0;
    overflow-wrap: anywhere;
  }
</style>
