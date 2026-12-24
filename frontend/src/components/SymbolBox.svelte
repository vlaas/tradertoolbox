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
  // - **The watchlist's button** stands left of the box (the owner's look of WP-1.8, part 4,
  //   2026-12-22: nothing else said that the box opens a list). It shows the list, or closes it. The
  //   box gave it its room, as for the link button: the top line kept its width.
  // - **The pop-up** (WB-09; WP-1.8, part 4, P7; `SymbolPopup.svelte`): the box is its combobox. It
  //   opens on typing (the matches), on a click in the box or on ArrowDown, and not on a focus by
  //   Tab, so that passing through the top line asks for nothing. The arrows move the active row,
  //   Enter chooses it, else the text as before. Esc closes it and gives the window's symbol back;
  //   leaving the box closes it and drops the text. A choice closes it at once. A hidden page closes
  //   it, so that it asks for nothing. While it shows the list, Tab goes into it: to the choice of the
  //   list and the link to the screen "Watchlists" (WP-1.8R, session 2, P6).
  import { symbolOf } from '../lib/following'
  import { placeAt } from '../lib/place'
  import { connection } from '../stores/connection.svelte'
  import type { Following } from '../stores/following.svelte'
  import Icon from './Icon.svelte'
  import type { Choice } from '../lib/search'
  import SymbolPopup from './SymbolPopup.svelte'

  let { following }: { following: Following } = $props()
  const id = $props.id()
  let input = $state<HTMLInputElement>()
  let box = $state<HTMLDivElement>()
  let popup = $state<HTMLDivElement>()
  let list = $state<ReturnType<typeof SymbolPopup>>()
  /** What is being typed; null while the box shows the window's symbol. */
  let draft = $state<string | null>(null)
  /** The pop-up is shown. */
  let open = $state(false)
  /** The rows of the pop-up that can be chosen, and the one the keys made active. */
  let choices = $state<Choice[]>([])
  let active = $state<string | null>(null)
  const activeId = $derived(open ? choices.find((c) => c.symbol === active)?.id : undefined)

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

  // A hidden page asks for nothing: the pop-up closes (SUB-05).
  $effect(() => {
    if (connection.hidden) shut()
  })

  function shut(): void {
    open = false
    active = null
  }

  /** The watchlist's button: the list, or nothing where it is shown. The focus goes to the box, so
   * that its keys move in the list. */
  function showList(): void {
    if (open && draft === null) {
      shut()
      return
    }
    draft = null
    following.hush()
    active = null
    open = true
    input?.focus()
  }

  function chosen(symbol: string): void {
    draft = null
    shut()
    void following.choose(symbol)
  }

  function submit(event: SubmitEvent): void {
    event.preventDefault()
    const row = activeId !== undefined ? active : null
    const next = row ?? symbolOf(shown)
    draft = null
    shut()
    if (next !== '') void following.choose(next)
  }

  function typed(event: Event & { currentTarget: HTMLInputElement }): void {
    draft = event.currentTarget.value
    following.hush()
    open = true
    active = null
  }

  function back(): void {
    draft = null
    following.hush()
    shut()
  }

  function left(event: FocusEvent): void {
    // Into the pop-up: its choice of a list.
    const to = event.relatedTarget
    if (to instanceof Node && popup?.contains(to)) return
    // The browser's window has lost the focus, and not the box: the person is in another window.
    if (document.activeElement !== input) back()
  }

  /** The focus has left the pop-up: back to the box, or out of both. */
  function leftPopup(event: FocusEvent): void {
    const to = event.relatedTarget
    if (to === input || (to instanceof Node && popup?.contains(to))) return
    if (document.hasFocus()) back()
  }

  /** Moves the active row by `by`, around the ends as the menus do. */
  function move(by: number): void {
    if (choices.length === 0) return
    const at = choices.findIndex((c) => c.symbol === active)
    const from = at < 0 ? (by > 0 ? -1 : 0) : at
    active = choices[(from + by + choices.length) % choices.length].symbol
  }

  /** Esc was this box's: a maximised payoff, which leaves at the key's end, takes it for used. */
  let escaped = false

  function keydown(event: KeyboardEvent): void {
    escaped = event.key === 'Escape' && (draft !== null || refusal !== null || open)
    if (escaped) {
      back()
      return
    }
    if (event.altKey || event.ctrlKey || event.metaKey) return
    if (event.key === 'Tab' && !event.shiftKey && open && (draft ?? '').trim() === '') {
      if (list?.enter()) event.preventDefault()
      return
    }
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault()
      if (!open) open = true
      else move(event.key === 'ArrowDown' ? 1 : -1)
    }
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
  <!-- A press keeps the focus where it is: in the box, its text is not dropped before the click. -->
  <button
    type="button"
    tabindex="0"
    class="lists"
    aria-label="Watchlist"
    aria-haspopup="listbox"
    aria-expanded={open && draft === null}
    aria-controls="symbols-{id}"
    title="The watchlist: also a click in the empty box, or ArrowDown there"
    data-testid="watchlist-button"
    onmousedown={(event) => event.preventDefault()}
    onclick={showList}><Icon name="watchlist" size={16} /></button
  >
  <input
    bind:this={input}
    class="symbol"
    class:asking={following.asking !== null && draft === null}
    value={shown}
    role="combobox"
    aria-label="Symbol"
    aria-expanded={open}
    aria-controls="symbols-{id}"
    aria-autocomplete="list"
    aria-activedescendant={activeId}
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
    onclick={() => (open = true)}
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
<!-- svelte-ignore a11y_no_static_element_interactions: it only hears the focus leave -->
<div bind:this={popup} class="holder" onfocusout={leftPopup}>
  <SymbolPopup
    bind:this={list}
    {open}
    text={(draft ?? '').trim()}
    anchor={input}
    {active}
    id="symbols-{id}"
    onchoose={chosen}
    onescape={() => {
      back()
      input?.focus()
    }}
    onback={() => input?.focus()}
    bind:choices
  />
</div>
<div bind:this={box} class="refusal" popover="auto" data-testid="symbol-refused" ontoggle={toggled}>
  {#if refusal !== null}<p id="refusal-{id}" role="alert">{refusal.words}</p>{/if}
</div>

<style>
  .bar {
    display: flex;
    flex: none;
    gap: var(--space-2);
  }
  /* 168 px until WP-1.8, part 3, and 138 px until part 4: the link button, the watchlist's button
     and their gaps are taken from it. */
  .symbol {
    width: 108px;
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
  .link,
  .lists {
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
  .holder {
    display: contents;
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
