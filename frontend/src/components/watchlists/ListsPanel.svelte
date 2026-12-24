<script lang="ts">
  // The own watchlists by name and count (WB-09; WP-1.8, part 5; decided 2026-12-23, P7 and P10): a
  // field that makes a new one, and the lists in their order, the one shown marked. A click shows a list.
  //
  // - **A copy of a list of the broker's** has a button and a pop-up of its own (`CopyLists`).
  // - **A new list** is made by its name, by Enter or the button. A name that is taken, and the 51st
  //   list, are said at the field; the text stays to be mended.
  // - **The lists are one stop of the Tab key,** at the one that is shown; the arrow keys, Home and End
  //   move between them, Enter shows one.
  // - **Their order** (P6): a list is dragged by its grip, or moved a place by Alt with an arrow. The
  //   symbol box's pop-up shows the first list where none is chosen.
  import { onDestroy, tick } from 'svelte'
  import type { CopyRecord } from '../../lib/api'
  import { RowDrag } from '../../lib/drag.svelte'
  import type { ListHead } from '../../lib/lists'
  import { moveBy, putBefore } from '../../lib/reorder'
  import Icon from '../Icon.svelte'
  import CopyLists from './CopyLists.svelte'
  import PanelHeader from '../PanelHeader.svelte'
  import Refusal from './Refusal.svelte'

  let {
    lists,
    shown,
    most,
    onmake,
    onpick,
    onorder,
    oncopied,
    onsaid,
  }: {
    lists: readonly ListHead[]
    /** The id of the list that is shown; empty for none. */
    shown: string
    /** How many lists there can be; 0 while it is not known. */
    most: number
    /** Makes a list of this name; gives why it was not made, or null. */
    onmake: (name: string) => Promise<string | null>
    onpick: (id: string) => void
    /** Puts the lists into another order, made of the one they are in when the turn comes; null: as they
     * are. Ends when the lists are told in it. */
    onorder: (change: (ids: readonly string[]) => readonly string[] | null) => Promise<void>
    /** A list of the broker's of this name was copied. */
    oncopied: (name: string, made: CopyRecord, said: boolean) => void
    /** Something to say that has no place in this panel any more. */
    onsaid: (words: string) => void
  } = $props()

  const id = $props.id()
  let copy = $state<HTMLDivElement>()
  let list = $state<HTMLUListElement>()
  let name = $state('')
  /** Why the name in the field was not taken, and whether the words are still shown. */
  let refusal = $state.raw<{ words: string; open: boolean } | null>(null)
  let making = $state(false)

  async function make(event: SubmitEvent): Promise<void> {
    event.preventDefault()
    const wanted = name.trim()
    if (wanted === '' || making) return
    refusal = null
    making = true
    const words = await onmake(wanted)
    making = false
    if (words === null) name = ''
    else refusal = { words, open: true }
  }

  /** The focus to the list that is shown: after the one that had it was deleted. */
  export function focus(): void {
    list?.querySelector<HTMLElement>('[aria-current="true"]')?.focus()
  }

  const rows = () => Array.from(list?.querySelectorAll<HTMLElement>('[data-list]') ?? [])
  const drag = new RowDrag({
    holder: () => list,
    rows,
    keyOf: (row) => row.dataset.list ?? '',
    dropped: (id, before) => void onorder((ids) => putBefore(ids, id, before)),
  })
  onDestroy(() => drag.close())

  /** The moves by the keys that are on their way. */
  let moving = 0

  async function step(id: string, by: number): Promise<void> {
    moving += 1
    await onorder((ids) => moveBy(ids, id, by))
    moving -= 1
    await tick()
    // A row that is moved in the document loses the focus.
    const at = document.activeElement
    if (at === null || at === document.body) {
      rows()
        .find((row) => row.dataset.list === id)
        ?.focus()
    }
  }

  function keydown(event: KeyboardEvent): void {
    if (event.ctrlKey || event.metaKey) return
    const items = rows()
    const at = items.indexOf(document.activeElement as HTMLElement)
    if (at < 0) return
    if (event.altKey) {
      if (event.key !== 'ArrowDown' && event.key !== 'ArrowUp') return
      event.preventDefault()
      if (event.repeat && moving > 0) return
      void step(items[at].dataset.list ?? '', event.key === 'ArrowDown' ? 1 : -1)
      return
    }
    const last = items.length - 1
    const to =
      event.key === 'ArrowDown'
        ? at === last
          ? 0
          : at + 1
        : event.key === 'ArrowUp'
          ? at === 0
            ? last
            : at - 1
          : event.key === 'Home'
            ? 0
            : event.key === 'End'
              ? last
              : null
    if (to === null) return
    event.preventDefault()
    items[to].focus()
  }
</script>

<section class="panel" aria-labelledby="lists-{id}">
  <PanelHeader id="lists-{id}" title="Watchlists" />
  <form onsubmit={make}>
    <input
      bind:value={name}
      aria-label="Name of a new watchlist"
      aria-invalid={refusal !== null}
      aria-describedby={refusal?.open ? `new-${id}` : undefined}
      placeholder="A new watchlist"
      autocomplete="off"
      maxlength="64"
      oninput={() => (refusal = null)}
    />
    <button type="submit" disabled={making || name.trim() === ''}>New</button>
  </form>
  <div bind:this={copy} class="copy"><CopyLists {lists} {most} {oncopied} {onsaid} /></div>
  <!-- Under the button of the copy, which stands right under the field: over it, the button was covered. -->
  <Refusal
    words={refusal?.open ? refusal.words : ''}
    anchor={() => copy?.querySelector('button')}
    id="new-{id}"
    testid="new-said"
    onclose={() => {
      if (refusal !== null) refusal = { ...refusal, open: false }
    }}
  />
  <!-- svelte-ignore a11y_no_noninteractive_element_interactions: the keys are of the buttons in it -->
  <ul bind:this={list} data-testid="lists" aria-label="Watchlists" onkeydown={keydown}>
    {#each lists as one, i (one.id)}
      {@const current = one.id === shown}
      <li>
        <button
          type="button"
          class="pick"
          tabindex={current || (shown === '' && i === 0) ? 0 : -1}
          aria-current={current ? 'true' : undefined}
          aria-label="{one.name}, {one.count} {one.count === 1 ? 'entry' : 'entries'}"
          title={one.name}
          data-list={one.id}
          onclick={() => onpick(one.id)}
        >
          <span class="name">{one.name}</span><span class="count">{one.count}</span>
        </button>
        <button
          type="button"
          class="grip"
          tabindex="-1"
          aria-label="Move {one.name}"
          title="Drag {one.name} to another place; with the keys, Alt+↑ and Alt+↓"
          onpointerdown={(event) => drag.down(event, one.id)}><Icon name="grip" size={13} /></button
        >
      </li>
    {/each}
    {#if drag.line !== null}<li class="line" style:top="{drag.line}px" aria-hidden="true"></li>{/if}
  </ul>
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
  form {
    display: flex;
    flex: none;
    gap: var(--space-2);
    padding: var(--space-3) var(--space-4);
  }
  .copy {
    flex: none;
    padding: 0 var(--space-4) var(--space-3);
  }
  input {
    flex: 1 1 0;
    min-width: 0;
  }
  input[aria-invalid='true'] {
    border-color: var(--error);
  }
  ul {
    position: relative;
    flex: 1 1 auto;
    min-height: 0;
    margin: 0;
    padding: 0 0 var(--space-3);
    overflow: auto;
    list-style: none;
  }
  li {
    display: flex;
  }
  /* Where a dragged list lands. */
  .line {
    position: absolute;
    right: 0;
    left: 0;
    height: 2px;
    margin-top: -1px;
    background: var(--accent);
    pointer-events: none;
  }
  .grip {
    display: inline-flex;
    flex: none;
    align-items: center;
    justify-content: center;
    width: 24px;
    height: 26px;
    padding: 0;
    color: var(--muted);
    background: transparent;
    border-color: transparent;
    cursor: grab;
    touch-action: none;
  }
  .pick {
    display: flex;
    flex: 1 1 0;
    gap: var(--space-3);
    align-items: center;
    min-width: 0;
    height: 26px;
    padding: 0 var(--space-3) 0 calc(var(--space-4) - 2px);
    text-align: left;
    background: transparent;
    border: 0;
    border-left: 2px solid transparent;
    border-radius: 0;
  }
  .pick:hover {
    background: var(--pointed);
  }
  .pick[aria-current='true'] {
    font-weight: 600;
    background: var(--range);
    border-left-color: var(--accent);
  }
  /* Inside the panel's edge, which would cut an outline drawn around it. */
  .pick:focus-visible {
    outline-offset: -2px;
  }
  .name {
    flex: 1 1 auto;
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .count {
    flex: none;
    color: var(--muted);
    font-weight: 400;
  }
  /* On the tint muted text has 4.26:1 in the dark theme, as in the rows (`ListRows`). */
  .pick:hover .count,
  .pick[aria-current='true'] .count {
    color: color-mix(in srgb, var(--fg) 35%, var(--muted));
  }
  /* Stacked, the lists keep six rows and scroll inside, so that the chosen one stays at hand. */
  @media not ((min-width: 1024px) and (min-height: 600px)) {
    ul {
      max-height: 160px;
    }
  }
</style>
