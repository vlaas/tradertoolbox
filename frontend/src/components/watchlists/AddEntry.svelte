<script lang="ts">
  // "Add a symbol" (WB-09; WP-1.8, part 5; decided 2026-12-23, P4). An entry needs its kind, so it is
  // added from a match and never from a typed text alone. The search is the symbol box's
  // (`lib/search.ts`): the own symbols at every key, the broker's after the pause.
  //
  // - **A click on a match, or Enter on the active one,** adds it. The box empties and keeps the focus.
  // - **Enter without an active match** takes the match whose symbol is the text. Where the broker's
  //   answer is still to come it waits for it. Where there is none it says so and adds nothing.
  // - A match that the list has already is muted and no choice. One that is not quoted (a future, an
  //   option) can be added, as a copy brings them too: its row is muted.
  // - Esc or leaving the box drops the text. A hidden page closes the matches, so that it asks for
  //   nothing.
  import { untrack } from 'svelte'
  import { type SymbolRecord, symbolSearch } from '../../lib/api'
  import { symbolOf } from '../../lib/following'
  import type { ListEntry } from '../../lib/lists'
  import { type Choice, type Found, NOTHING, Search } from '../../lib/search'
  import { connection } from '../../stores/connection.svelte'
  import SymbolMatches from '../SymbolMatches.svelte'

  let {
    has,
    onadd,
    focused = false,
  }: {
    /** Whether the list has a symbol. */
    has: (symbol: string) => boolean
    onadd: (entry: ListEntry) => void
    /** Takes the focus: the list was made here just now. */
    focused?: boolean
  } = $props()

  const id = $props.id()
  let input = $state<HTMLInputElement>()
  let box = $state<HTMLDivElement>()
  let draft = $state('')
  let open = $state(false)
  let found = $state.raw<Found>(NOTHING)
  let choices = $state<Choice[]>([])
  let active = $state<string | null>(null)
  /** The symbol of an Enter that waits for the broker's answer; null for none. */
  let pending = $state<string | null>(null)
  /** Why an Enter added nothing. */
  let word = $state('')
  const text = $derived(draft.trim())
  const activeId = $derived(open ? choices.find((c) => c.symbol === active)?.id : undefined)

  const search = new Search(symbolSearch, (next) => (found = next))
  $effect(() => () => search.close())
  $effect(() => search.type(open ? text : ''))
  $effect(() => {
    if (connection.hidden) shut()
  })
  // Not at the making alone: the topic can tell of a new list before the answer says that it is new.
  $effect(() => {
    if (focused) input?.focus()
  })

  function matches(): readonly SymbolRecord[] {
    return found.broker.state === 'answered' ? [...found.own, ...found.broker.matches] : found.own
  }

  function shut(): void {
    open = false
    active = null
    pending = null
    word = ''
  }

  function drop(): void {
    draft = ''
    shut()
  }

  function take(match: SymbolRecord): void {
    drop()
    input?.focus()
    onadd({ symbol: match.symbol, kind: match.kind })
  }

  /** Takes the match of exactly this symbol; false where there is none. */
  function exact(symbol: string): boolean {
    const match = matches().find((one) => one.symbol === symbol)
    if (match === undefined) return false
    pending = null
    if (has(symbol)) word = `${symbol} is in the list already.`
    else take(match)
    return true
  }

  function submit(event: SubmitEvent): void {
    event.preventDefault()
    const row = activeId === undefined ? undefined : matches().find((m) => m.symbol === active)
    if (row !== undefined) {
      take(row)
      return
    }
    const symbol = symbolOf(text)
    if (symbol === '') return
    open = true
    if (exact(symbol)) return
    if (found.broker.state === 'waiting') pending = symbol
    else word = noMatch(symbol)
  }

  function noMatch(symbol: string): string {
    return `No match is named ${symbol}: choose one.`
  }

  // An Enter that came before the answers.
  $effect(() => {
    const symbol = pending
    const waiting = found.broker.state === 'waiting'
    if (symbol === null) return
    untrack(() => {
      if (exact(symbol) || waiting) return
      pending = null
      word = noMatch(symbol)
    })
  })

  function typed(event: Event & { currentTarget: HTMLInputElement }): void {
    draft = event.currentTarget.value
    active = null
    pending = null
    word = ''
    open = draft.trim() !== ''
  }

  function left(): void {
    // The browser's window has lost the focus, and not the box: the person is in another window.
    if (document.activeElement !== input) drop()
  }

  function keydown(event: KeyboardEvent): void {
    if (event.key === 'Escape') {
      drop()
      return
    }
    if (event.altKey || event.ctrlKey || event.metaKey) return
    if (event.key !== 'ArrowDown' && event.key !== 'ArrowUp') return
    event.preventDefault()
    if (!open) {
      open = text !== ''
      return
    }
    if (choices.length === 0) return
    const by = event.key === 'ArrowDown' ? 1 : -1
    const at = choices.findIndex((c) => c.symbol === active)
    const from = at < 0 ? (by > 0 ? -1 : 0) : at
    active = choices[(from + by + choices.length) % choices.length].symbol
  }

  /** px: the width it has where the window has the room, and its distances. */
  const WIDTH = 480
  const GAP = 4
  const EDGE = 4
  /** px below the box with which the matches open there: about seven of them. */
  const LEAST = 180

  function place(): void {
    if (!open || !box || !input) return
    const at = input.getBoundingClientRect()
    const width = Math.min(WIDTH, innerWidth - 2 * EDGE)
    // Below the box, or above it where there is more room: stacked, the page scrolls and the box can
    // stand at the window's bottom.
    const below = innerHeight - at.bottom - GAP - 2 * EDGE
    const above = at.top - GAP - 2 * EDGE
    const up = below < LEAST && above > below
    box.style.width = `${width}px`
    box.style.left = `${Math.max(EDGE, Math.min(at.left, innerWidth - width - EDGE))}px`
    box.style.top = up ? 'auto' : `${at.bottom + GAP}px`
    box.style.bottom = up ? `${innerHeight - at.top + GAP}px` : 'auto'
    box.style.maxHeight = `${Math.floor(up ? above : below)}px`
  }

  $effect(() => {
    if (!box) return
    if (open) {
      place()
      if (!box.matches(':popover-open')) box.showPopover()
    } else if (box.matches(':popover-open')) {
      box.hidePopover()
    }
  })

  // The active match stays in view.
  $effect(() => {
    if (activeId === undefined || !box) return
    box.querySelector(`#${CSS.escape(activeId)}`)?.scrollIntoView({ block: 'nearest' })
  })
</script>

<svelte:window onscroll={place} onresize={place} />

<form onsubmit={submit}>
  <input
    bind:this={input}
    value={draft}
    role="combobox"
    aria-label="Add a symbol"
    aria-expanded={open}
    aria-controls="matches-{id}"
    aria-autocomplete="list"
    aria-activedescendant={activeId}
    aria-describedby={word !== '' ? `word-${id}` : undefined}
    placeholder="Add a symbol"
    autocomplete="off"
    autocapitalize="characters"
    spellcheck="false"
    maxlength="64"
    oninput={typed}
    onkeydown={keydown}
    onblur={left}
  />
</form>
<!-- A press inside keeps the focus in the box, so its text is not dropped before the click. -->
<!-- svelte-ignore a11y_no_static_element_interactions: a press only keeps the focus in the box -->
<div
  bind:this={box}
  class="matches"
  popover="manual"
  data-testid="add-popup"
  onmousedown={(event) => event.preventDefault()}
>
  {#if word !== ''}<p id="word-{id}" class="word" role="alert" data-testid="add-said">
      {word}
    </p>{/if}
  {#if open}
    <SymbolMatches
      {found}
      {text}
      id="matches-{id}"
      {active}
      can={(match) => !has(match.symbol)}
      mark={(match) => (has(match.symbol) ? 'in this list' : null)}
      onpick={take}
      bind:choices
    />
  {/if}
</div>

<style>
  form {
    display: flex;
  }
  input {
    width: 220px;
  }
  .matches {
    position: fixed;
    inset: auto;
    margin: 0;
    overflow: auto;
    padding: var(--space-2) 0;
    color: var(--fg);
    background: var(--popup);
    border: 1px solid var(--accent);
    border-radius: 6px;
    box-shadow: 0 8px 20px rgb(0 0 0 / 55%);
  }
  .word {
    margin: var(--space-1) var(--space-4) var(--space-2);
    padding-left: var(--space-3);
    border-left: 3px solid var(--error);
  }
</style>
