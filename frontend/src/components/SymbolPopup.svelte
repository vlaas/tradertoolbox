<script lang="ts">
  // The symbol box's pop-up (WB-09; WP-1.8, part 4; decided with its plan on 2026-12-21, P1 to P7).
  // The box (`SymbolBox.svelte`) holds the text, the keys and when it opens; this draws what is found
  // and says what is clicked. It knows no `Following`.
  //
  // - **With a text: the matches** (`lib/search.ts`), the application's own first ("Yours"), the
  //   broker's under them after a pause in the typing. A match of a kind that is not opened is muted,
  //   says "not shown yet", and is no choice. A match costs no pair: it has no price. They are drawn
  //   by `SymbolMatches`, which the screen "Watchlists" uses too (WP-1.8, part 5).
  // - **Without one: the chosen watchlist** (P3), its rows by `ListRows`, and a choice of the list at
  //   the head. The choice is kept in this browser, the same for every window; the first list where
  //   none is chosen or the chosen one is gone. The names come from the topic `watchlists`, held while
  //   the list is shown. **Without any list: "No watchlist yet",** and the symbols opened last, asked
  //   of nobody.
  // - **A link leads to the screen "Watchlists"** (decided 2026-12-23, owner; WP-1.8R, session 2, P6), at
  //   the right end of the head, with the list that is shown; without any list it leads to the screen,
  //   where one is made. It goes there in this window, as a step of the history, also from an unlinked
  //   one: the way back is its workbench as it was. While a text is typed there is no link.
  // - **By the keys** Tab goes from the box to the choice of the list and on to the link, Shift+Tab back
  //   (`enter`, `onback`): the box stands before other controls of the top line, so the browser's own
  //   order would leave the pop-up out, and WebKit's Tab passes over links.
  // - **It stands under the box,** in the top layer, kept inside the window, and scrolls inside
  //   (P6). It is a manual popover: when it closes is the box's (P7), and it leaves the box's
  //   refusal, an automatic one, alone.
  // - **A press inside keeps the focus in the box** (`mousedown` prevented), so the text that is
  //   typed is not dropped before the click.
  import { symbolSearch } from '../lib/api'
  import { hashOf } from '../lib/route'
  import { type Choice, type Found, NOTHING, opens, Search } from '../lib/search'
  import { Watchlists } from '../stores/watchlists.svelte'
  import ListRows from './ListRows.svelte'
  import SymbolMatches from './SymbolMatches.svelte'

  let {
    open,
    text,
    anchor,
    active,
    id,
    onchoose,
    onescape,
    onback,
    choices = $bindable([]),
  }: {
    /** The pop-up is shown. */
    open: boolean
    /** What is typed, trimmed; empty for none. */
    text: string
    /** What it stands under. */
    anchor: HTMLElement | undefined
    /** The symbol that the keys made active; null for none. */
    active: string | null
    /** The id of the list, which the box names in `aria-controls`. */
    id: string
    onchoose: (symbol: string) => void
    /** Esc where the focus is in the pop-up: its choice of a list. */
    onescape: () => void
    /** Shift+Tab out of the pop-up: to the box. */
    onback: () => void
    /** The rows that can be chosen, in their order, for the box's keys. */
    choices?: Choice[]
  } = $props()

  let box = $state<HTMLDivElement>()
  let found = $state.raw<Found>(NOTHING)
  const search = new Search(symbolSearch, (next) => (found = next))
  $effect(() => () => search.close())

  // The lists, while one is to be shown.
  const KEY = 's3t.workbench.watchlist'
  let lists = $state.raw<Watchlists>()
  $effect(() => {
    if (!open || text !== '') {
      lists = undefined
      return
    }
    const one = new Watchlists()
    lists = one
    return () => one.close()
  })
  let chosen = $state(kept())
  const shownList = $derived(
    lists?.lists.find((one) => one.id === chosen) ?? lists?.lists[0] ?? null,
  )
  /** What stands in the pop-up without a text: the list, the symbols opened last, or nothing yet. */
  const mode = $derived(
    text !== '' ? 'matches' : !lists?.fresh ? 'waiting' : shownList ? 'list' : 'recent',
  )

  function kept(): string | null {
    try {
      return localStorage.getItem(KEY)
    } catch {
      return null // no storage: the first list
    }
  }

  function pick(event: Event & { currentTarget: HTMLSelectElement }): void {
    chosen = event.currentTarget.value
    try {
      localStorage.setItem(KEY, chosen)
    } catch {
      // kept for this page only
    }
  }

  // What is asked follows the text while the pop-up is open; closed, nothing is.
  $effect(() => {
    if (!open) search.type('')
    else if (text !== '') search.type(text)
    else if (mode === 'recent') search.recent()
    else search.type('')
  })

  /** px: the width it has where the window has the room (P6; 480 until the owner's look of
   * 2026-12-22, which asked the earnings date whole with its days). */
  const WIDTH = 556
  const GAP = 4
  const EDGE = 4

  function place(): void {
    if (!box || !anchor) return
    const at = anchor.getBoundingClientRect()
    const width = Math.min(WIDTH, innerWidth - 2 * EDGE)
    const top = at.bottom + GAP
    box.style.width = `${width}px`
    box.style.left = `${Math.max(EDGE, Math.min(at.left, innerWidth - width - EDGE))}px`
    box.style.top = `${top}px`
    box.style.maxHeight = `${Math.max(120, innerHeight - top - 2 * EDGE)}px`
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

  // The list's rows and the matches give their own choices; until one of them is shown there is none.
  $effect(() => {
    if (mode === 'waiting') choices = []
  })

  // The active row stays in view.
  $effect(() => {
    const at = choices.find((c) => c.symbol === active)
    if (at === undefined || !box) return
    box.querySelector(`#${CSS.escape(at.id)}`)?.scrollIntoView({ block: 'nearest' })
  })

  function pressed(event: MouseEvent): void {
    if (!(event.target instanceof HTMLSelectElement)) event.preventDefault()
  }

  let choice = $state<HTMLSelectElement>()
  let link = $state<HTMLAnchorElement>()

  /** Tab in the box: the focus into the head of the pop-up; false where it has nothing for it. */
  export function enter(): boolean {
    const first = choice ?? link
    first?.focus()
    return first !== undefined && first !== null
  }

  function keydown(event: KeyboardEvent): void {
    if (event.key === 'Escape') {
      event.preventDefault()
      onescape()
      return
    }
    if (event.key !== 'Tab' || event.altKey || event.ctrlKey || event.metaKey) return
    const at = event.target
    if (at === choice && !event.shiftKey) link?.focus()
    else if (at === link && event.shiftKey && choice) choice.focus()
    else if (event.shiftKey && (at === choice || at === link)) onback()
    else return
    event.preventDefault()
  }
</script>

{#snippet toScreen(words: string, list: string)}
  <a
    bind:this={link}
    href={hashOf('watchlists', { list })}
    tabindex="0"
    title="The screen Watchlists: make, copy, edit and order the lists. The browser's way back is this workbench"
    >{words}</a
  >
{/snippet}

<!-- svelte-ignore a11y_no_static_element_interactions: a press only keeps the focus in the box -->
<div
  bind:this={box}
  class="popup"
  popover="manual"
  data-testid="symbol-popup"
  onmousedown={pressed}
  onkeydown={keydown}
>
  {#if mode === 'list' && shownList && lists}
    <div class="choice">
      <label for="{id}-choice">Watchlist:</label>
      <select
        bind:this={choice}
        id="{id}-choice"
        value={shownList.id}
        onchange={pick}
        data-testid="watchlist"
      >
        {#each lists.lists as one (one.id)}
          <option value={one.id}>{one.name} ({one.count})</option>
        {/each}
      </select>
      {@render toScreen('Edit lists', shownList.id)}
    </div>
    {#key shownList.id}
      <ListRows list={shownList.id} {id} {onchoose} {active} bind:choices />
    {/key}
  {:else if mode !== 'waiting'}
    {#if mode === 'recent'}
      <div class="choice">
        <p data-testid="no-watchlist">No watchlist yet.</p>
        {@render toScreen('Make or copy one', '')}
      </div>
    {/if}
    <SymbolMatches
      {found}
      {text}
      {id}
      {active}
      can={(match) => opens(match.kind)}
      onpick={(match) => onchoose(match.symbol)}
      bind:choices
    />
  {/if}
</div>

<style>
  .popup {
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
  .choice {
    display: flex;
    gap: var(--space-3);
    align-items: center;
    padding: var(--space-1) var(--space-4) var(--space-3);
  }
  .choice label {
    color: var(--muted);
  }
  /* A long name is cut to the room that the link leaves. */
  .choice select {
    flex: 0 1 auto;
    min-width: 0;
  }
  .choice p {
    margin: 0;
    color: var(--muted);
    font-size: 12px;
  }
  .choice a {
    flex: none;
    margin-left: auto;
  }
</style>
