<script lang="ts">
  // The control of the quantity of a leg (WB-04): one less, one more, remove. One component for
  // the chain and for the ticket (decided 2026-12-04, item 18). It is the pop-up alone: what opens
  // it is the mark of the quantity, which the chain draws as a cell of its grid and the ticket as
  // a button, and which calls `open` with its own element.
  //
  // - A native popover, as the information icon's box: drawn in the top layer above every
  //   scrolling area (UI-09), closed by Esc and by a click outside.
  // - It stays open after less and more, so that a quantity is set in one visit, also at zero:
  //   the leg stays there, without a side, and one step more gives it the other side (the owner,
  //   2026-12-05; kept in the record since WP-1.6Z). It can be opened at zero, for a contract
  //   that has no leg yet. Its owner closes it on remove, which takes the leg away for good.
  // - **It leaves a leg out of the calculation and takes it back in** (WP-1.6Z; decided
  //   2026-12-09: the control is here, in the ticket and in the chain, and the rows keep their
  //   columns). A button that stays pressed while the leg is left out; the leg keeps its
  //   quantity and its side, and the steps go on changing the quantity. It stays open, so a leg
  //   is switched out and in while the figures are watched. Where there is no leg it is off.
  // - It shows the quantity of the record, not of the click: a step is made over the backend.
  // - The keys (WCAG 2.1.1; Safari does not reach a button with the Tab key unless the person
  //   has asked for that): Left and Right move between the buttons, Home and End to the first and
  //   the last; plus and minus make a step wherever the focus is, Delete removes the leg.
  // - For stock (the ticket, WP-1.6; the owner, 2026-12-07): steps of 100 beside the steps of
  //   one, and a field in which the quantity is typed and sent by Enter or by leaving it. In the
  //   field the keys type: a minus there is a sign, not a step.
  // - **Esc in the field sets nothing** (WP-1.7R, part 3b; decided 2026-12-17): the text is dropped
  //   before the pop-up closes and the field is left. Only what was typed is sent: a field that was
  //   entered and left untouched is the record's, which another window may have changed meanwhile.
  // - **What is no whole number is said** where it was typed, at the edge of the pop-up, so that no
  //   button moves, and the text stays to be mended; when the field is left with it, the owner of
  //   the control says it (`onwrong`).
  import { tick } from 'svelte'
  import { counts, notWhole, signed, wholeNumber } from '../lib/ticket/step'

  let {
    quantity,
    what,
    big = 0,
    testid = 'quantity-control',
    onless,
    onmore,
    onbig,
    onset,
    onwrong,
    out = null,
    onout,
    onremove,
    onclose,
  }: {
    /** The name the browser tests find it by: the chain's and the ticket's are two. */
    testid?: string
    /** The quantity of the leg, signed: bought above zero. */
    quantity: number
    /** What the leg is, for the names of the buttons: "the 6000 call of 2026-12-18". */
    what: string
    /** A larger step beside the steps of one, as stock has (100 shares; the owner,
     * 2026-12-07); 0 for none. */
    big?: number
    onless: () => void
    onmore: () => void
    onbig?: (by: number) => void
    /** The quantity can be typed: a whole number, below zero sold. */
    onset?: (quantity: number) => void
    /** The field was left with a text that is no whole number: why it was not sent, in words. */
    onwrong?: (words: string) => void
    /** Whether the leg is left out of the calculation; null where there is no leg to leave out. */
    out?: boolean | null
    /** Leave the leg out, or take it back in. Without it the control has no such button. */
    onout?: (out: boolean) => void
    onremove: () => void
    /** The pop-up has closed, by whatever. */
    onclose?: () => void
  } = $props()

  const id = $props.id()
  let box = $state<HTMLDivElement>()
  /** What is typed in the field of the quantity, until it is sent or dropped; null while nothing
   * was typed, and the field shows the record's quantity. */
  let typed = $state<string | null>(null)
  /** Why what is typed cannot be sent; null for no reason. */
  let wrong = $state<string | null>(null)
  /** The pop-up stands above its mark: the word then hangs above it too, where there is room. */
  let above = $state(false)
  /** The leg counts: the tint of its side is a figure's, and a leg that does not count has none. */
  const counting = $derived(counts({ quantity, out: out === true }))

  function drop(): void {
    typed = null
    wrong = null
  }

  /** Send what is typed. `left`: the field is being left, so a text that cannot be sent goes, and
   * its word with it to the owner of the control. */
  function send(left: boolean): void {
    const text = typed?.trim() ?? ''
    const value = wholeNumber(text)
    if (text !== '' && value === null) {
      const words = notWhole(text, big > 0 ? big : 1)
      if (left) {
        drop()
        onwrong?.(words)
      } else wrong = words
      return
    }
    drop()
    if (value !== null && value !== quantity) onset?.(value)
  }

  /** Open it at the mark of the quantity: below it, or above it in the lower half of the
   * window, towards the side of the window with more room. */
  export function open(anchor: HTMLElement): void {
    if (!box) return
    const at = anchor.getBoundingClientRect()
    const style = box.style
    if (at.left + at.width / 2 < innerWidth / 2) {
      style.right = 'auto'
      style.left = `${Math.max(4, at.left)}px`
    } else {
      style.left = 'auto'
      style.right = `${Math.max(4, innerWidth - at.right)}px`
    }
    above = at.top > innerHeight / 2
    if (above) {
      style.top = 'auto'
      style.bottom = `${innerHeight - at.top + 2}px`
    } else {
      style.bottom = 'auto'
      style.top = `${at.bottom + 2}px`
    }
    drop()
    if (!box.matches(':popover-open')) box.showPopover()
    // After the buttons are those of this leg: the control of the ticket is one for every row, and
    // the larger step of stock comes with the row, so a focus set at once went to a button that
    // was no longer the first, or no longer there (the review of 2026-12-14).
    void tick().then(() => {
      if (box?.matches(':popover-open')) box.querySelector('button')?.focus({ preventScroll: true })
    })
  }

  export function close(): void {
    if (box?.matches(':popover-open')) box.hidePopover()
  }

  /** Close it for a ticket that is no longer shown: what is being typed goes with it. Left to the
   * field, it would be sent to the ticket that took the place. */
  export function dismiss(): void {
    drop()
    close()
  }

  function toggled(event: ToggleEvent): void {
    if (event.newState === 'closed') onclose?.()
  }

  function keydown(event: KeyboardEvent): void {
    if (event.altKey || event.ctrlKey || event.metaKey || !box) return
    // In the field of the quantity the keys type: a minus is a sign there, not a step.
    if (event.target instanceof HTMLInputElement) {
      if (event.key === 'Enter') {
        send(false)
        event.preventDefault()
      } else if (event.key === 'Escape') drop() // the pop-up closes by itself
      event.stopPropagation()
      return
    }
    const buttons = Array.from(box.querySelectorAll('button'))
    const at = buttons.indexOf(document.activeElement as HTMLButtonElement)
    const to =
      event.key === 'ArrowRight'
        ? Math.min(buttons.length - 1, at + 1)
        : event.key === 'ArrowLeft'
          ? Math.max(0, at - 1)
          : event.key === 'Home'
            ? 0
            : event.key === 'End'
              ? buttons.length - 1
              : null
    if (to !== null) buttons[to]?.focus()
    else if (event.key === '+' || event.key === '=') onmore()
    else if (event.key === '-' || event.key === '−') onless()
    else if (event.key === 'Delete' || event.key === 'Backspace') onremove()
    else return
    event.preventDefault()
    // The grid behind the pop-up has keys of its own.
    event.stopPropagation()
  }
</script>

<div
  bind:this={box}
  class="quantity-control"
  popover="auto"
  role="toolbar"
  tabindex="-1"
  aria-label="Quantity of {what}"
  data-testid={testid}
  ontoggle={toggled}
  onkeydown={keydown}
>
  {#if big > 0}
    <button
      type="button"
      class="big"
      aria-label="{big} fewer of {what}"
      onclick={() => onbig?.(-big)}>−{big}</button
    >
  {/if}
  <button type="button" aria-label="One less of {what}" onclick={onless}>−</button>
  {#if onset}
    <input
      class="typed"
      class:bought={counting && quantity > 0}
      class:sold={counting && quantity < 0}
      class:idle={!counting}
      aria-label="Quantity"
      aria-invalid={wrong !== null}
      aria-describedby={wrong !== null ? `wrong-${id}` : undefined}
      inputmode="numeric"
      autocomplete="off"
      value={typed ?? signed(quantity)}
      oninput={(event) => {
        typed = event.currentTarget.value
        wrong = null
      }}
      onblur={(event) => {
        // Not where the field itself went, with the screen (Chromium alone takes the focus then):
        // nothing was left by the person. Known a microtask later (WP-1.8R, session 3).
        const field = event.currentTarget
        queueMicrotask(() => {
          if (field.isConnected) send(true)
          else drop()
        })
      }}
    />
  {:else}
    <output
      class:bought={counting && quantity > 0}
      class:sold={counting && quantity < 0}
      class:idle={!counting}
      aria-label="Quantity">{signed(quantity)}</output
    >
  {/if}
  <button type="button" aria-label="One more of {what}" onclick={onmore}>+</button>
  {#if big > 0}
    <button type="button" class="big" aria-label="{big} more of {what}" onclick={() => onbig?.(big)}
      >+{big}</button
    >
  {/if}
  {#if onout}
    <button
      type="button"
      class="out"
      aria-pressed={out === true}
      aria-label="Leave {what} out of the calculation"
      title={out === null
        ? 'No leg to leave out'
        : out
          ? 'Left out of the calculation: click to take it back in'
          : 'Leave it out of the calculation for a while; it keeps its quantity'}
      disabled={out === null}
      data-testid="{testid}-out"
      onclick={() => onout(!out)}
    >
      <svg aria-hidden="true" width="13" height="13" viewBox="0 0 24 24">
        <circle cx="12" cy="12" r="8" />
        <path d="M6.5 17.5l11-11" />
      </svg>
    </button>
  {/if}
  <button type="button" class="remove" aria-label="Remove {what}" onclick={onremove}>
    <svg aria-hidden="true" width="13" height="13" viewBox="0 0 24 24">
      <path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3" />
    </svg>
  </button>
  {#if wrong !== null}
    <p id="wrong-{id}" class="wrong" class:above role="alert">{wrong}</p>
  {/if}
</div>

<style>
  .quantity-control {
    position: fixed;
    inset: auto;
    margin: 0;
    padding: var(--space-3);
    color: var(--fg);
    background: var(--popup);
    border: 1px solid var(--accent);
    border-radius: 6px;
    box-shadow: 0 8px 20px rgb(0 0 0 / 55%);
    white-space: nowrap;
    /* The word hangs outside the box. */
    overflow: visible;
  }
  .quantity-control:popover-open {
    display: flex;
    align-items: center;
    gap: var(--space-2);
  }
  button {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 26px;
    height: 26px;
    padding: 0;
  }
  .big {
    width: auto;
    padding: 0 var(--space-2);
    font-size: 12px;
  }
  .typed {
    width: 64px;
    height: 26px;
    padding: 0 var(--space-2);
    font-weight: 600;
    text-align: center;
  }
  .typed[aria-invalid='true'] {
    border-color: var(--error);
  }
  /* Out of the row of the buttons, so that none of them moves when it comes. */
  .wrong {
    position: absolute;
    top: calc(100% + 2px);
    left: -1px;
    right: -1px;
    margin: 0;
    padding: var(--space-2) var(--space-3);
    font-size: 12px;
    line-height: 1.35;
    white-space: normal;
    background: var(--popup);
    border: 1px solid var(--error);
    border-radius: 6px;
  }
  .wrong.above {
    top: auto;
    bottom: calc(100% + 2px);
  }
  output {
    min-width: 34px;
    padding: 0 var(--space-2);
    font-weight: 600;
    line-height: 22px;
    text-align: center;
    border-radius: 3px;
  }
  .bought {
    background: var(--bought);
  }
  .sold {
    background: var(--sold);
  }
  /* A leg that does not count: no tint of a side, and italics. The full text colour stays: the
     muted one misses 4.5:1 on the pop-up of the dark theme (computed). */
  .idle {
    font-style: italic;
  }
  .remove {
    color: var(--muted);
  }
  /* Pressed while the leg is left out: an edge and a tint in the accent, not a colour of text. */
  .out[aria-pressed='true'] {
    background: var(--range);
    border-color: var(--accent);
  }
  svg {
    fill: none;
    stroke: currentColor;
    stroke-width: 2;
    stroke-linecap: round;
    stroke-linejoin: round;
  }
</style>
