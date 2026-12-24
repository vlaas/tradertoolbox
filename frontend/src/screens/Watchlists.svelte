<script lang="ts">
  // The screen "Watchlists" (WB-09, UI-01; WP-1.8, part 5; product definition 6.3, "Decided 2026-12-19"
  // and "Decided 2026-12-23"): the own lists on the left, the chosen one with its edits on the right. The
  // lists are the application's; nothing is written to the broker.
  //
  // - **The address says which list,** `#/watchlists?list=ID` (P1): the id, so a rename keeps it. A list
  //   that is chosen goes into it without a step in the history. Without one it is the list that the
  //   symbol box's pop-up shows in this browser, else the first; that choice is read here and never
  //   written. A list that is not there, or is deleted while it is shown, gives its place to the first,
  //   and that is said unless it was deleted here.
  // - **It follows nothing and cannot be unlinked** (P2). A click on a row moves the windows that follow;
  //   the topic `selection`, which asks the broker for nothing, says which symbol they show.
  // - **A double click on a row goes on to the workbench** of its symbol in this window, as a step of the
  //   history: the way back is the list. A workbench that this window had unlinked stays so.
  // - **Every edit is one request, one at a time** (P5; `lib/lists.ts`). What was not made is said in a
  //   line of a kept height, so that nothing moves for it. The words stay until they are closed, or
  //   until the next edit. The queue and the words are the window's (`stores/listedits.svelte.ts`): what
  //   waits when this screen is left is still made, and its refusal is said on the screen shown then.
  // - A copy of the broker's is outside that queue: it can wait for the broker, and an edit need not.
  // - The list that is shown holds its pairs through `ListRows`, and none is held when the screen is left
  //   or hidden (SUB-05). The names come from the topic `watchlists`.
  import { onDestroy, tick, untrack } from 'svelte'
  import ListPanel from '../components/watchlists/ListPanel.svelte'
  import ListsPanel from '../components/watchlists/ListsPanel.svelte'
  import { type CopyRecord, watchlistCreate, watchlistDelete } from '../lib/api'
  import {
    copiedWords,
    deletedWords,
    type ListBase,
    type ListHead,
    notDeleted,
    notMade,
    notMadeWhole,
    roomForOne,
  } from '../lib/lists'
  import { isLinked } from '../lib/following'
  import { hashOf } from '../lib/route'
  import { listEdits } from '../stores/listedits.svelte'
  import { backTo, route, setParams } from '../stores/route.svelte'
  import { SelectionStore } from '../stores/selection.svelte'
  import { Watchlists } from '../stores/watchlists.svelte'

  /** The pop-up's choice of a list (`SymbolPopup`). */
  const POPUP_KEY = 's3t.workbench.watchlist'

  const lists = new Watchlists()
  const selection = new SelectionStore()
  const { editing } = listEdits
  listEdits.enter(lists)
  let closed = false
  onDestroy(() => {
    closed = true
    listEdits.leave(lists)
    lists.close()
    selection.close()
  })

  let panel = $state<ReturnType<typeof ListsPanel>>()
  const wanted = $derived(route.params.list ?? '')
  /** A list that was made here, until the topic tells it. */
  let made = $state.raw<ListHead | null>(null)
  /** The list that was made here last: its box takes the focus. */
  let fresh = $state('')
  const shared = $derived(selection.fresh ? selection.value?.symbol || null : null)

  const shown = $derived.by((): ListHead | null => {
    const all = lists.lists
    const named = all.find((one) => one.id === wanted)
    if (named !== undefined) return named
    if (made !== null && made.id === wanted) return made
    if (!lists.fresh) return null
    const kept = wanted === '' ? popupChoice() : null
    const opening = all.find((one) => one.id === kept)
    return opening ?? all[0] ?? null
  })

  function popupChoice(): string | null {
    try {
      return localStorage.getItem(POPUP_KEY)
    } catch {
      return null // no storage: the first list
    }
  }

  // The address follows what is shown. The names are kept, to name a list that has gone.
  const names = new Map<string, string>()
  $effect(() => {
    if (!lists.fresh) return
    const all = lists.lists
    const next = shown?.id ?? ''
    const asked = wanted
    untrack(() => {
      listEdits.shown = next
      listEdits.told()
      for (const one of all) names.set(one.id, one.name)
      if (made !== null && all.some((one) => one.id === made?.id)) made = null
      if (next === asked) return
      if (asked !== '' && !listEdits.unsaid.has(asked)) {
        const name = names.get(asked)
        listEdits.say(
          name === undefined ? 'The list of this address is not there.' : deletedWords(name),
        )
      }
      setParams({ list: next })
    })
  })

  function openWorkbench(symbol: string): void {
    location.hash = hashOf(
      'workbench',
      isLinked(backTo('workbench')) ? { symbol } : { symbol, link: 'off' },
    )
  }

  function pick(id: string): void {
    listEdits.hush()
    fresh = ''
    setParams({ list: id })
  }

  function show(list: ListBase): void {
    editing.answered(list)
    if (closed) return
    made = { id: list.id, name: list.name, revision: list.revision, count: list.entries.length }
    setParams({ list: list.id })
  }

  /** `said`: what the copy left out was said where it was asked for. */
  function copied(
    name: string,
    { watchlist, listed, copied, left_out }: CopyRecord,
    said: boolean,
  ): void {
    listEdits.hush()
    fresh = ''
    show(watchlist)
    const words = copiedWords(name, listed, copied, left_out)
    if (words !== null && !said) listEdits.say(words, { calm: true, about: watchlist.id })
  }

  async function make(name: string): Promise<string | null> {
    listEdits.hush()
    try {
      const list = await editing.turn(() => {
        roomForOne(lists.lists, closed ? 0 : lists.mostLists)
        return watchlistCreate(name)
      })
      fresh = list.id
      show(list)
      return null
    } catch (e) {
      if (!closed) return notMade(name, e)
      listEdits.say(notMadeWhole(name, e)) // its field is gone
      return null
    }
  }

  async function discard(list: ListHead): Promise<void> {
    listEdits.hush()
    // The topic can tell of it before the answer comes.
    listEdits.unsaid.add(list.id)
    listEdits.deleted.add(list.id)
    try {
      await editing.turn(() => watchlistDelete(list.id))
    } catch (e) {
      const words = notDeleted(list.name, e)
      if (words !== null) {
        listEdits.unsaid.delete(list.id)
        listEdits.deleted.delete(list.id)
        listEdits.say(words, { about: list.id })
        return
      }
    }
    await tick()
    panel?.focus()
  }
</script>

{#snippet line()}
  <div class="line">
    <span
      class="words"
      class:calm={listEdits.calm}
      role="status"
      title={listEdits.said.join(' ')}
      data-testid="list-said">{listEdits.said.join(' ')}</span
    >
    {#if listEdits.said.length}
      <button
        type="button"
        aria-label="Close the words"
        title="Close"
        onclick={() => listEdits.close()}>×</button
      >
    {/if}
  </div>
{/snippet}

<div class="watchlists">
  <ListsPanel
    bind:this={panel}
    lists={lists.lists}
    shown={shown?.id ?? ''}
    most={lists.mostLists}
    onmake={make}
    onpick={pick}
    onorder={(change) => listEdits.order(change)}
    oncopied={copied}
    onsaid={(words) => listEdits.say(words)}
  />
  {#if shown}
    {#key shown.id}
      <ListPanel
        list={shown}
        {shared}
        most={lists.mostEntries}
        fresh={fresh === shown.id}
        {line}
        onworkbench={openWorkbench}
        ontold={(list) => editing.told(list)}
        onuntold={(id) => editing.untold(id)}
        onedit={(id, change) => listEdits.edit(id, change)}
        ondelete={() => void discard(shown)}
        onsaid={(id, words) => listEdits.sayOf(id, words)}
      />
    {/key}
  {:else}
    <section class="none" aria-label="No watchlist">
      {@render line()}
      {#if lists.fresh}
        <p data-testid="no-list">No watchlist yet. Make one, or copy one from the broker.</p>
      {/if}
    </section>
  {/if}
</div>

<style>
  .watchlists {
    display: grid;
    grid-template-rows: minmax(0, 1fr);
    grid-template-columns: 260px minmax(0, 1fr);
    gap: var(--gap);
    height: 100%;
  }
  .none {
    background: var(--panel);
    border: 1px solid var(--border);
    border-radius: 4px;
  }
  .none p {
    margin: var(--space-4);
    color: var(--muted);
  }
  /* Of a kept height: what is said moves nothing. */
  .line {
    display: flex;
    flex: none;
    gap: var(--space-2);
    align-items: center;
    height: 24px;
    padding: 0 var(--space-4);
  }
  .words {
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .words:not(:empty) {
    padding-left: var(--space-3);
    border-left: 3px solid var(--error);
  }
  .words.calm:not(:empty) {
    border-left-color: var(--accent);
  }
  .line button {
    flex: none;
    width: 20px;
    height: 20px;
    padding: 0;
    color: var(--muted);
    line-height: 1;
    background: transparent;
    border-color: transparent;
  }
  @media not ((min-width: 1024px) and (min-height: 600px)) {
    .watchlists {
      grid-template-rows: none;
      grid-template-columns: minmax(0, 1fr);
      height: auto;
    }
  }
</style>
