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
  //   until the next edit.
  // - A copy of the broker's is outside that queue: it can wait for the broker, and an edit need not.
  // - The list that is shown holds its pairs through `ListRows`, and none is held when the screen is left
  //   or hidden (SUB-05). The names come from the topic `watchlists`.
  import { onDestroy, tick, untrack } from 'svelte'
  import ListPanel from '../components/watchlists/ListPanel.svelte'
  import ListsPanel from '../components/watchlists/ListsPanel.svelte'
  import {
    type CopyRecord,
    watchlistCreate,
    watchlistDelete,
    watchlistOrder,
    watchlistReplace,
  } from '../lib/api'
  import {
    copiedWords,
    deletedWords,
    type Edit,
    Editing,
    type ListBase,
    type ListHead,
    notDeleted,
    notMade,
    notOrdered,
    type Outcome,
  } from '../lib/lists'
  import { isLinked } from '../lib/following'
  import { hashOf } from '../lib/route'
  import { backTo, route, setParams } from '../stores/route.svelte'
  import { SelectionStore } from '../stores/selection.svelte'
  import { Watchlists } from '../stores/watchlists.svelte'

  /** The pop-up's choice of a list (`SymbolPopup`). */
  const POPUP_KEY = 's3t.workbench.watchlist'

  const lists = new Watchlists()
  const selection = new SelectionStore()
  const editing = new Editing(watchlistReplace)
  let closed = false
  onDestroy(() => {
    closed = true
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

  /** What was not made, and a list that went: said until it is closed or the next edit. */
  let said = $state.raw<readonly string[]>([])
  /** What is said is no refusal: how much of a list was copied. */
  let calm = $state(false)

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
  /** The lists that are gone and need no word more: deleted here, or said with an edit. */
  const unsaid = new Set<string>()
  $effect(() => {
    if (!lists.fresh) return
    const all = lists.lists
    const next = shown?.id ?? ''
    const asked = wanted
    untrack(() => {
      heard?.()
      for (const one of all) names.set(one.id, one.name)
      if (made !== null && all.some((one) => one.id === made?.id)) made = null
      if (next === asked) return
      if (asked !== '' && !unsaid.has(asked)) {
        const name = names.get(asked)
        say(name === undefined ? 'The list of this address is not there.' : deletedWords(name))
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

  function say(words: string): void {
    said = calm ? [words] : [...said, words]
    calm = false
  }

  /** The next edit takes the words away, but not those of an edit it was asked after in one go. */
  function hush(): void {
    if (!editing.busy) said = []
  }

  function pick(id: string): void {
    hush()
    fresh = ''
    setParams({ list: id })
  }

  async function edit(id: string, change: Edit): Promise<Outcome> {
    hush()
    const outcome = await editing.edit(id, change)
    if (outcome.made || outcome.why === 'taken') return outcome
    if (outcome.why === 'gone') {
      // One sentence for both: the edit's names the deletion too.
      unsaid.add(id)
      said = said.filter((words) => words !== deletedWords(names.get(id) ?? ''))
    }
    say(outcome.words)
    return outcome
  }

  /** Called when the topic has told the lists. */
  let heard: (() => void) | null = null
  /** ms that an order waits to be told, before the next one is made from what the topic said last. */
  const TELLING_MS = 1000

  /** The order of the lists has no revision, so the next change of it waits until this one was told. */
  async function order(
    change: (ids: readonly string[]) => readonly string[] | null,
  ): Promise<void> {
    hush()
    await editing.turn(async () => {
      const next = change(lists.lists.map((one) => one.id))
      if (next === null) return
      const told = () => lists.lists.map((one) => one.id).join() === next.join()
      try {
        await watchlistOrder(next)
      } catch (e) {
        say(notOrdered(e))
        return
      }
      if (told() || closed) return
      await new Promise<void>((done) => {
        const timer = setTimeout(done, TELLING_MS)
        heard = () => {
          if (!told()) return
          clearTimeout(timer)
          done()
        }
      })
      heard = null
    })
  }

  function show(list: ListBase): void {
    editing.answered(list)
    if (closed) return
    made = { id: list.id, name: list.name, revision: list.revision, count: list.entries.length }
    setParams({ list: list.id })
  }

  function copied(name: string, { watchlist, listed, copied }: CopyRecord): void {
    hush()
    fresh = ''
    show(watchlist)
    const words = copiedWords(name, listed, copied)
    if (words === null) return
    said = [words]
    calm = true
  }

  async function make(name: string): Promise<string | null> {
    hush()
    try {
      const list = await editing.turn(() => watchlistCreate(name))
      fresh = list.id
      show(list)
      return null
    } catch (e) {
      return notMade(name, e)
    }
  }

  async function discard(list: ListHead): Promise<void> {
    hush()
    // The topic can tell of it before the answer comes.
    unsaid.add(list.id)
    try {
      await editing.turn(() => watchlistDelete(list.id))
    } catch (e) {
      const words = notDeleted(list.name, e)
      if (words !== null) {
        unsaid.delete(list.id)
        say(words)
        return
      }
    }
    await tick()
    panel?.focus()
  }
</script>

{#snippet line()}
  <div class="line">
    <span class="words" class:calm role="status" title={said.join(' ')} data-testid="list-said"
      >{said.join(' ')}</span
    >
    {#if said.length}
      <button type="button" aria-label="Close the words" title="Close" onclick={() => (said = [])}
        >×</button
      >
    {/if}
  </div>
{/snippet}

<div class="watchlists">
  <ListsPanel
    bind:this={panel}
    lists={lists.lists}
    shown={shown?.id ?? ''}
    onmake={make}
    onpick={pick}
    onorder={order}
    oncopied={copied}
  />
  {#if shown}
    {#key shown.id}
      <ListPanel
        list={shown}
        {shared}
        fresh={fresh === shown.id}
        {line}
        onworkbench={openWorkbench}
        ontold={(list) => editing.told(list)}
        onedit={(change) => edit(shown.id, change)}
        ondelete={() => void discard(shown)}
        onsaid={say}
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
