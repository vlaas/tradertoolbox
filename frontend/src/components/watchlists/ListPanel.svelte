<script lang="ts">
  // One own watchlist with its edits (WB-09; WP-1.8, part 5; decided 2026-12-23, P2 to P7 and P9). Its
  // rows are the pop-up's (`ListRows`), which holds the list's subscription while this is shown; the
  // controls of an entry stand beside its row. Made anew for each list.
  //
  // - **A click on a quoted row** chooses the symbol for the windows that follow (`symbolChoose`). One
  //   at a time, and the last click wins. A refusal is said at the row. The row of the symbol that is
  //   shared carries the mark of the link: a click has no other effect in this window. The mark's place
  //   beside every quoted row is a button that does the same (the owner's look, 2026-12-24).
  // - **A double click opens the workbench** with the symbol, in this window (the owner's look,
  //   2026-12-23): the choice of the first click, and then the other screen. A symbol that is not opened
  //   is said at its row, and the window stays. By the keys it is Shift+Enter.
  // - **Every edit goes through `onedit`,** which makes one request of it and says what was not made.
  // - **The name is a field:** Enter or leaving it sends, Esc gives the name back. A name that is taken
  //   is said at the field, and the text stays. A field that goes itself, with its list or by the
  //   browser's way back, drops what is half typed (the owner's look, 2026-12-24).
  // - **Delete asks by a second click** on the same button. Esc, leaving the button and a change of the
  //   list, also from another window, take the question back.
  // - **The keys:** the rows are one stop of the Tab key. The arrows, Home and End move over every row,
  //   also those that are not quoted; Enter chooses, Delete removes, Alt with an arrow moves the row a
  //   place. A Delete that is held removes one entry: there is no way back (WP-1.8R). The controls
  //   beside the rows are for the pointer and are no stops: a hundred rows would be hundreds.
  // - **A row is dragged by its grip** (`lib/drag.svelte.ts`): a line shows where it lands, Esc gives it
  //   back. A drop is one request, and a press of the keys one.
  import { onDestroy, tick, type Snippet, untrack } from 'svelte'
  import { SvelteSet } from 'svelte/reactivity'
  import { symbolChoose } from '../../lib/api'
  import { notOpened } from '../../lib/following'
  import {
    added,
    type Edit,
    type ListBase,
    type ListEntry,
    type ListHead,
    movedBefore,
    movedBy,
    type Outcome,
    removed,
    renamed,
    takenWhole,
  } from '../../lib/lists'
  import type { Entry } from '../../lib/listrows'
  import { RowDrag } from '../../lib/drag.svelte'
  import type { ListQuotes } from '../../stores/watchlists.svelte'
  import Icon from '../Icon.svelte'
  import InfoButton from '../InfoButton.svelte'
  import ListRows from '../ListRows.svelte'
  import AddEntry from './AddEntry.svelte'
  import Refusal from './Refusal.svelte'

  let {
    list,
    shared,
    most,
    fresh,
    line,
    onworkbench,
    ontold,
    onuntold,
    onedit,
    ondelete,
    onsaid,
  }: {
    list: ListHead
    /** The symbol that the windows share; null for none, or while it is not known. */
    shared: string | null
    /** How many entries a list can have; 0 while it is not known. */
    most: number
    /** The list was made here just now: "Add a symbol" takes the focus. */
    fresh: boolean
    /** The line of what was not made. */
    line: Snippet
    /** Goes to the workbench with a symbol that the windows share. */
    onworkbench: (symbol: string) => void
    /** The list as its topic tells it. */
    ontold: (list: ListBase) => void
    /** The topic tells the list no more: it is not shown, or its subscription is not current. */
    onuntold: (id: string) => void
    /** Makes an edit of the list with this id. */
    onedit: (id: string, edit: Edit) => Promise<Outcome>
    ondelete: () => void
    /** Something to say of the list with this id that this panel has no place for. */
    onsaid: (id: string, words: string) => void
  } = $props()

  const id = $props.id()
  /** The list of this panel. What the property says after an await can be another one's. */
  const own = untrack(() => list.id)
  let panel = $state<HTMLElement>()
  let gone = false
  onDestroy(() => {
    gone = true
    drag.close()
  })

  let quotes = $state.raw<ListQuotes>()
  const entries = $derived(quotes?.view.entries ?? [])
  $effect(() => {
    const view = quotes?.fresh ? quotes.view : undefined
    if (view === undefined || view.id === '') return
    ontold({ id: view.id, name: view.name, revision: view.revision, entries: view.entries })
  })
  $effect(() => {
    if (!quotes?.fresh) return
    const { id } = quotes
    return () => onuntold(id)
  })
  /** Why nothing of the rows is live. A lost connection says the top line; what waits is not said. */
  const reason = $derived.by(() => {
    const why = quotes?.reason ?? null
    return why === null || why === 'waiting' || why === 'connection lost' ? '' : why
  })

  // ---------------------------------------------------------------- the name

  let nameField = $state<HTMLInputElement>()
  /** What is typed; null while the field shows the list's name. */
  let draft = $state<string | null>(null)
  /** The name as it was when the typing began, and those that were sent since. */
  let from = ''
  let given: string[] = []
  let sendings = 0
  /** The revision that has the typed name: the text stays until the list is at it. */
  let sentAt = $state<number | null>(null)
  let refusal = $state.raw<{ text: string; words: string; open: boolean } | null>(null)
  const invalid = $derived(refusal !== null && refusal.text === draft?.trim())

  $effect(() => {
    if (sentAt !== null && list.revision >= sentAt) nameBack()
  })

  function nameBack(): void {
    draft = null
    sentAt = null
    refusal = null
  }

  function nameTyped(event: Event & { currentTarget: HTMLInputElement }): void {
    if (draft === null) {
      from = list.name
      given = []
    }
    draft = event.currentTarget.value
    sentAt = null
    refusal = null
  }

  async function nameSent(): Promise<void> {
    if (draft === null || sentAt !== null) return
    const to = draft.trim()
    // The old name again takes back one that is on its way.
    if (to === '' || (to === from && given.length === 0)) {
      nameBack()
      return
    }
    refusal = null
    sentAt = Infinity // on its way: not sent twice
    given.push(to)
    const sending = ++sendings
    const outcome = await onedit(own, renamed(from, to, given))
    // Typed on meanwhile: the field has a later text, which stays, and may be on its way itself.
    if (sending !== sendings || sentAt !== Infinity) return
    if (outcome.made) {
      sentAt = outcome.list?.revision ?? 0
      return
    }
    if (outcome.why !== 'taken') {
      nameBack()
      return
    }
    if (gone) {
      onsaid(own, takenWhole(to))
      return
    }
    sentAt = null
    refusal = { text: to, words: outcome.words, open: true }
  }

  function nameLeft(): void {
    // A text that was refused is not sent again by leaving it.
    if (document.activeElement === nameField || invalid) return
    // Chromium alone takes the focus from a field that leaves the document. That is known once the panel
    // is taken down, which is under way: nothing was left by the person then, and nothing is sent.
    queueMicrotask(() => {
      if (!gone) void nameSent()
    })
  }

  function nameKey(event: KeyboardEvent): void {
    if (event.key === 'Enter') {
      event.preventDefault()
      void nameSent()
    } else if (event.key === 'Escape') {
      nameBack()
    }
  }

  // ---------------------------------------------------------------- the deletion

  let bin = $state<HTMLButtonElement>()
  /** The revision at which the question was asked: another one takes it back. */
  let askedAt = $state<number | null>(null)
  const asking = $derived(askedAt === list.revision)

  function binned(event: MouseEvent): void {
    if (asking) {
      // The second click of a double click is no answer.
      if (event.detail > 1) return
      askedAt = null
      ondelete()
      return
    }
    // WebKit gives a clicked button no focus; without it nothing would say that it was left. Nor does
    // a press take it away (`onmousedown`): the question would be gone before the second click.
    bin?.focus()
    askedAt = list.revision
  }

  // ---------------------------------------------------------------- the rows

  let active = $state<string | null>(null)
  /** A row to bring into view, once the list is at this revision. */
  let reveal = $state.raw<{ symbol: string; revision: number } | null>(null)
  /** The symbols whose removal is on its way. */
  const leaving = new SvelteSet<string>()

  function rowOf(symbol: string | null): HTMLElement | null {
    if (symbol === null) return null
    return (
      panel?.querySelector<HTMLElement>(
        `[data-testid="list-rows"] [role="option"][data-symbol="${CSS.escape(symbol)}"]`,
      ) ?? null
    )
  }

  $effect(() => {
    if (reveal === null || (quotes?.view.revision ?? 0) < reveal.revision) return
    const { symbol } = reveal
    reveal = null
    void tick().then(() => rowOf(symbol)?.scrollIntoView({ block: 'nearest' }))
  })

  function goTo(symbol: string, revision = 0): void {
    active = symbol
    reveal = { symbol, revision }
  }

  let content = $state<HTMLElement>()
  const drag = new RowDrag({
    holder: () => content,
    rows: () => Array.from(content?.querySelectorAll<HTMLElement>('[role="option"]') ?? []),
    keyOf: (row) => row.dataset.symbol ?? '',
    dropped: (symbol, before) => void onedit(own, movedBefore(symbol, before)),
  })

  /** The moves by the keys that are on their way. */
  let moving = 0

  async function step(symbol: string, by: number): Promise<void> {
    moving += 1
    const outcome = await onedit(own, movedBy(symbol, by))
    moving -= 1
    // Not where the person has gone on to another row meanwhile.
    if (outcome.made && active === symbol) goTo(symbol, outcome.list?.revision)
  }

  async function add(entry: ListEntry): Promise<void> {
    const outcome = await onedit(own, added(entry, most))
    if (outcome.made) goTo(entry.symbol, outcome.list?.revision)
  }

  async function remove(symbol: string): Promise<void> {
    if (leaving.has(symbol)) return
    leaving.add(symbol)
    if (active === symbol) {
      // The keys go on at the row after it, or before it at the end.
      const at = entries.findIndex((one) => one.symbol === symbol)
      const stays = (one: Entry) => !leaving.has(one.symbol)
      active =
        (entries.slice(at).find(stays) ?? entries.slice(0, at).findLast(stays))?.symbol ?? null
    }
    await onedit(own, removed(symbol))
    leaving.delete(symbol)
  }

  /** The focus has come to the rows by the keys: one of them is active, to show it. */
  function entered(event: FocusEvent): void {
    if ((event.target as HTMLElement).getAttribute('role') !== 'listbox') return
    if (entries.length && !entries.some((one) => one.symbol === active)) goTo(entries[0].symbol)
  }

  function key(event: KeyboardEvent): void {
    if (event.ctrlKey || event.metaKey || entries.length === 0) return
    const last = entries.length - 1
    const at = entries.findIndex((one) => one.symbol === active)
    if (event.altKey) {
      if (event.key !== 'ArrowDown' && event.key !== 'ArrowUp') return
      event.preventDefault()
      // A key that is held moves on when the last move is done: nothing piles up behind it.
      if (at < 0 || (event.repeat && moving > 0)) return
      void step(entries[at].symbol, event.key === 'ArrowDown' ? 1 : -1)
      return
    }
    let to: number | null = null
    if (event.key === 'ArrowDown') to = at === last ? 0 : at + 1
    else if (event.key === 'ArrowUp') to = at <= 0 ? last : at - 1
    else if (event.key === 'Home') to = 0
    else if (event.key === 'End') to = last
    if (to !== null) {
      event.preventDefault()
      goTo(entries[to].symbol)
      return
    }
    if (at < 0) return
    if (event.key === 'Enter') {
      event.preventDefault()
      if (!entries[at].quoted) return
      void choose(entries[at].symbol)
      if (event.shiftKey) open(entries[at].symbol)
    } else if (event.key === 'Delete' || event.key === 'Backspace') {
      event.preventDefault()
      if (!event.repeat) void remove(entries[at].symbol)
    }
  }

  // ---------------------------------------------------------------- a choice

  /** The symbol that is asked about; null for none. */
  let asked = $state<string | null>(null)
  let wanted: string | null = null
  let choosing = false
  let unopened = $state.raw<{ symbol: string; words: string } | null>(null)
  /** What became of the last choice: why the symbol was not opened, null where it was. */
  let last: { symbol: string; words: string | null } | null = null
  /** The symbol whose workbench is opened as soon as its choice is taken; null for none. */
  let going: string | null = null

  async function choose(symbol: string): Promise<void> {
    active = symbol
    unopened = null
    going = null
    // Also for the symbol that the windows show already: the backend then sets what is set, tells
    // nobody, and drops what it kept as "not found" of it (decision 3 of the review of 2026-12-23;
    // until WP-1.8R, session 3, nothing was asked then). The ticket of the windows stays.
    wanted = symbol
    asked = symbol
    if (choosing) return
    choosing = true
    while (wanted !== null) {
      const next: string = wanted
      wanted = null
      asked = next
      let words: string | null = null
      try {
        await symbolChoose(next)
      } catch (e) {
        words = notOpened(next, e instanceof Error ? e.message : String(e))
      }
      last = { symbol: next, words }
      if (wanted === null && words !== null) unopened = { symbol: next, words }
    }
    choosing = false
    asked = null
    if (going !== null) open(going)
  }

  /** The workbench of a symbol that was chosen just now (a double click): at once where the choice is
   * taken, else when it is. A refusal is said at its row, also where the second click has closed it. */
  function open(symbol: string): void {
    if (asked !== null) {
      going = symbol === asked ? symbol : null
      return
    }
    going = null
    if (gone || last?.symbol !== symbol) return
    if (last.words === null) onworkbench(symbol)
    else unopened = { symbol, words: last.words }
  }
</script>

{#snippet tools(entry: Entry)}
  {@const linked = shared === entry.symbol}
  {#if entry.quoted}
    <button
      type="button"
      class="tool mark"
      class:linked
      tabindex="-1"
      data-testid="mark"
      aria-label={asked === entry.symbol
        ? `${entry.symbol} asked`
        : linked
          ? `${entry.symbol} shown by the windows that follow`
          : `Show ${entry.symbol} in the windows that follow`}
      title={asked === entry.symbol
        ? 'Asked: the windows that follow will show it'
        : linked
          ? `The windows that follow show ${entry.symbol}`
          : `Show ${entry.symbol} in the windows that follow, as a click on its row does`}
      onclick={(event) => {
        if (event.detail > 1) return // the second click of a double click is no choice of its own
        // As a click on the row: the keys go on from it.
        rowOf(entry.symbol)?.focus({ preventScroll: true })
        void choose(entry.symbol)
      }}
      >{#if asked === entry.symbol}…<span class="sr-only">asked</span>{:else}<Icon
          name="link"
          size={13}
        />{#if linked}<span class="sr-only">shown by the windows that follow</span
          >{/if}{/if}</button
    >
  {:else}<span class="mark"></span>{/if}
  <button
    type="button"
    class="tool grip"
    tabindex="-1"
    aria-label="Move {entry.symbol}"
    title="Drag {entry.symbol} to another place; with the keys, Alt+↑ and Alt+↓ in the rows"
    onpointerdown={(event) => {
      active = entry.symbol
      drag.down(event, entry.symbol)
    }}><Icon name="grip" size={13} /></button
  >
  <button
    type="button"
    class="tool"
    tabindex="-1"
    disabled={leaving.has(entry.symbol)}
    aria-label="Remove {entry.symbol}"
    title="Remove {entry.symbol} from the list"
    onclick={(event) => {
      // The second click of a double click would meet the row that has moved up.
      if (event.detail <= 1) void remove(entry.symbol)
    }}><Icon name="bin" size={13} /></button
  >
{/snippet}

<section bind:this={panel} class="panel" aria-label="The watchlist {list.name}">
  <header>
    <input
      bind:this={nameField}
      class="name"
      value={draft ?? list.name}
      aria-label="Name of the watchlist"
      aria-invalid={invalid}
      aria-describedby={refusal?.open ? `name-${id}` : undefined}
      title="The name: Enter or leaving the field takes it, Esc gives the old one back"
      autocomplete="off"
      maxlength="64"
      oninput={nameTyped}
      onblur={nameLeft}
      onkeydown={nameKey}
    />
    <span class="count" data-testid="list-count"
      >{list.count} {list.count === 1 ? 'entry' : 'entries'}</span
    >
    {#if reason}<span class="chip" data-testid="list-reason" title="Not live: {reason}"
        >not live: {reason}</span
      >{/if}
    <span class="spacer"></span>
    <button
      bind:this={bin}
      type="button"
      class="delete"
      class:asking
      aria-label={asking ? undefined : `Delete the watchlist ${list.name}`}
      title={asking ? 'Click again to delete it' : 'Delete the watchlist'}
      data-testid="list-delete"
      onmousedown={(event) => event.preventDefault()}
      onclick={binned}
      onblur={() => (askedAt = null)}
      onkeydown={(event) => {
        if (event.key === 'Escape') askedAt = null
      }}
      >{#if asking}Delete “{list.name}” ({list.count}){:else}<Icon name="bin" />{/if}</button
    >
    <InfoButton label="About the watchlist">
      <p>
        A click on a symbol shows it in every window that follows; so does one on the place of the
        link beside it. A window that is unlinked stays as it is. A double click also opens the
        workbench of the symbol in this window. The mark of a chain is on the symbol that those
        windows show.
      </p>
      <p>
        Add a symbol from the matches of the box: your own at once, the broker's when the typing
        pauses. A future, an option or crypto can stand in a list and is not shown yet.
      </p>
      <p>
        With the keys, in the rows: the arrows, Home and End move; Enter shows the symbol in the
        windows, and with Shift opens its workbench here; Delete removes it from the list; Alt with
        ↑ or ↓ moves it a place. With the mouse, a row is dragged by its six dots; Esc gives it
        back.
      </p>
      <p>
        The list is the application's own. Nothing is written to the broker. Last, bid and ask are
        live while they are not muted; the change is against the previous close; IVR is the broker's
        IV rank.
      </p>
    </InfoButton>
  </header>
  <Refusal
    words={refusal?.open ? refusal.words : ''}
    anchor={() => nameField}
    id="name-{id}"
    testid="name-said"
    onclose={() => {
      if (refusal !== null) refusal = { ...refusal, open: false }
    }}
  />
  <div class="add">
    <AddEntry
      has={(symbol) => entries.some((one) => one.symbol === symbol)}
      onadd={add}
      focused={fresh}
    />
  </div>
  {@render line()}
  <div class="scroll">
    <!-- svelte-ignore a11y_no_static_element_interactions: it only hears the focus come -->
    <div bind:this={content} class="content" class:dragging={drag.key !== null} onfocusin={entered}>
      <ListRows
        list={list.id}
        id="rows-{id}"
        onchoose={choose}
        {active}
        onkey={key}
        onopen={open}
        {tools}
        bind:shown={quotes}
      />
      {#if drag.line !== null}<div
          class="line"
          style:top="{drag.line}px"
          data-testid="drop-line"
        ></div>{/if}
    </div>
  </div>
  <Refusal
    words={unopened?.words ?? ''}
    anchor={() => rowOf(unopened?.symbol ?? null)}
    id="row-{id}"
    testid="row-said"
    onclose={() => (unopened = null)}
  />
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
  header {
    display: flex;
    flex: none;
    gap: var(--space-4);
    align-items: center;
    min-width: 0;
    padding: var(--space-2) var(--space-4);
    border-bottom: 1px solid var(--border);
  }
  .name {
    flex: 0 1 280px;
    min-width: 120px;
    font-weight: 600;
  }
  .name[aria-invalid='true'] {
    border-color: var(--error);
  }
  .count {
    flex: none;
    color: var(--muted);
  }
  /* It comes and goes left of the spacer, and is cut to its room: it moves nothing. */
  .chip {
    display: block;
    flex: 0 1 auto;
    min-width: 0;
    overflow: hidden;
    line-height: 20px;
    text-overflow: ellipsis;
  }
  .delete {
    display: inline-flex;
    flex: 0 1 auto;
    align-items: center;
    justify-content: center;
    min-width: 28px;
    padding: 0 6px;
    overflow: hidden;
    color: var(--muted);
    white-space: nowrap;
  }
  /* The second click deletes: the button says so in words. */
  .delete.asking {
    color: var(--error);
    border-color: var(--error);
  }
  .add {
    flex: none;
    padding: var(--space-3) var(--space-4) 0;
  }
  .scroll {
    flex: 1 1 auto;
    min-height: 0;
    overflow: auto;
    padding-bottom: var(--space-3);
  }
  .content {
    position: relative;
  }
  /* The titles of the columns stay in view over a long list; a row that is brought into view stops
     under them. */
  .content :global(.row.head) {
    position: sticky;
    top: 0;
    z-index: 1;
    background: var(--panel);
  }
  .content :global([role='option']) {
    scroll-margin-top: 20px;
  }
  .content.dragging {
    cursor: grabbing;
  }
  /* Where a dragged row lands, over the edge between two rows. */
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
    cursor: grab;
    touch-action: none;
  }
  .dragging .grip {
    cursor: grabbing;
  }
  .tool {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 22px;
    height: 20px;
    padding: 0;
    color: var(--muted);
    background: transparent;
    border-color: transparent;
  }
  /* The place of the link: where it stands, and faint beside the row that the pointer is at. */
  .mark {
    flex: none;
    width: 22px;
  }
  .mark.linked {
    color: var(--accent);
  }
  .mark:not(.linked) > :global(svg) {
    visibility: hidden;
  }
  /* Its row of controls is drawn by `ListRows`. */
  :global(.tools:hover .mark:not(.linked) > svg) {
    visibility: visible;
  }
</style>
