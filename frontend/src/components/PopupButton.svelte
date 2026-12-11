<script lang="ts">
  // A button that opens a pop-up: the menus of the top line (WP-1.7S, S1). The pop-up is a native
  // popover, drawn in the top layer above every scrolling area (UI-09) and placed at its button by
  // `placeAt`; Esc and a click outside close it.
  //
  // - **The keys reach it in every engine.** WebKit's Tab passes over a button unless the person
  //   has asked for it, but stops at one with an explicit `tabindex` (seen in Playwright's three
  //   engines, 2026-12-11): the button has one. Enter or Space opens it.
  // - **Inside a menu** (`role="menu"`) the arrow keys move between its items, Home and End go to
  //   the first and the last, as the quantity control does; Tab closes it. The items have
  //   `tabindex="-1"`: the menu is one stop. Elsewhere the keys are the controls' own (radios move
  //   by the arrows themselves).
  // - On opening the focus goes to the checked item, else to the first; Esc gives it back to the
  //   button.
  import type { Snippet } from 'svelte'
  import { placeAt } from '../lib/place'

  let {
    trigger,
    children,
    haspopup = 'menu',
    label,
    title,
    boxRole,
    boxLabel,
    testid,
    onopen,
  }: {
    /** What the button shows. */
    trigger: Snippet
    /** What the pop-up holds; it is given the function that closes it. */
    children: Snippet<[close: (refocus?: boolean) => void]>
    haspopup?: 'menu' | 'dialog'
    /** The button's name for a screen reader, where its text alone does not say it. */
    label?: string
    title?: string
    /** The role and the name of the pop-up itself: a dialog. A menu puts `role="menu"` on what
     * holds its items. */
    boxRole?: string
    boxLabel?: string
    testid?: string
    /** Called as the pop-up opens, before the focus goes into it: a form can start afresh. */
    onopen?: () => void
  } = $props()

  const id = $props.id()
  let button = $state<HTMLButtonElement>()
  let box = $state<HTMLDivElement>()
  let open = $state(false)
  /** The pop-up closes by a key: the focus goes back to the button. */
  let byKey = false

  const ITEMS = '[role="menuitem"], [role="menuitemradio"], [role="menuitemcheckbox"]'

  function placed(event: ToggleEvent): void {
    if (event.newState !== 'open') return
    if (box && button) placeAt(box, button.getBoundingClientRect())
    onopen?.()
  }

  function toggled(event: ToggleEvent): void {
    open = event.newState === 'open'
    if (!box) return
    if (open) {
      byKey = false
      const first =
        box.querySelector<HTMLElement>('input:checked, [aria-checked="true"]') ??
        box.querySelector<HTMLElement>(ITEMS) ??
        box.querySelector<HTMLElement>('button, input, a[href], [tabindex]')
      first?.focus({ preventScroll: true })
    } else if (byKey && !moved()) {
      button?.focus({ preventScroll: true })
    }
  }

  /** The focus has gone on from the pop-up: the toggle event comes as a task of its own, and a
   * key pressed before it (Tab after Esc) has moved the focus already. It is not taken back then
   * (seen in Chromium under load, 2026-12-11). */
  function moved(): boolean {
    const at = document.activeElement
    return at !== null && at !== document.body && !box?.contains(at)
  }

  /** Closes the pop-up; `refocus` gives the focus back to the button. */
  function close(refocus = true): void {
    byKey = refocus
    if (box?.matches(':popover-open')) box.hidePopover()
  }

  function keydown(event: KeyboardEvent): void {
    if (event.altKey || event.ctrlKey || event.metaKey || !box) return
    if (event.key === 'Escape') {
      byKey = true
      return // the popover closes itself
    }
    const menu = (event.target as HTMLElement | null)?.closest('[role="menu"]')
    if (!menu) return
    if (event.key === 'Tab') {
      event.preventDefault()
      close()
      return
    }
    const items = Array.from(menu.querySelectorAll<HTMLElement>(ITEMS))
    const at = items.indexOf(document.activeElement as HTMLElement)
    const last = items.length - 1
    const to =
      event.key === 'ArrowDown' || event.key === 'ArrowRight'
        ? at >= last
          ? 0
          : at + 1
        : event.key === 'ArrowUp' || event.key === 'ArrowLeft'
          ? at <= 0
            ? last
            : at - 1
          : event.key === 'Home'
            ? 0
            : event.key === 'End'
              ? last
              : null
    if (to === null) return
    event.preventDefault()
    items[to]?.focus()
  }
</script>

<button
  bind:this={button}
  type="button"
  class="trigger"
  tabindex="0"
  popovertarget="popup-{id}"
  aria-haspopup={haspopup}
  aria-expanded={open}
  aria-label={label}
  {title}
  data-testid={testid}>{@render trigger()}</button
>
<!-- svelte-ignore a11y_no_static_element_interactions -->
<div
  bind:this={box}
  id="popup-{id}"
  class="popup"
  popover="auto"
  role={boxRole}
  aria-label={boxLabel}
  data-testid={testid ? `${testid}-popup` : undefined}
  onbeforetoggle={placed}
  ontoggle={toggled}
  onkeydown={keydown}
>
  {@render children(close)}
</div>

<style>
  .trigger {
    display: inline-flex;
    flex: none;
    align-items: center;
    gap: var(--space-2);
    white-space: nowrap;
  }
  .trigger[aria-expanded='true'] {
    border-color: var(--accent);
  }
  .popup {
    position: fixed;
    inset: auto;
    margin: 0;
    min-width: 160px;
    max-width: calc(100vw - 8px);
    max-height: calc(100vh - 60px);
    overflow: auto;
    padding: var(--space-3);
    color: var(--fg);
    background: var(--popup);
    border: 1px solid var(--accent);
    border-radius: 6px;
    box-shadow: 0 8px 20px rgb(0 0 0 / 55%);
  }
  /* The items of a menu: one line each, the width of the pop-up. */
  .popup :global([role='menu']) {
    display: grid;
    gap: var(--space-1);
  }
  .popup :global([role='menuitem']) {
    display: flex;
    align-items: center;
    gap: var(--space-3);
    height: 26px;
    padding: 0 var(--space-3);
    color: var(--fg);
    text-align: left;
    text-decoration: none;
    white-space: nowrap;
    background: transparent;
    border: 1px solid transparent;
    border-radius: 4px;
  }
  .popup :global([role='menuitem']:hover),
  .popup :global([role='menuitem']:focus-visible) {
    border-color: var(--accent);
  }
</style>
