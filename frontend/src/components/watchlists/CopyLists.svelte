<script lang="ts">
  // A copy of one of the person's lists at the broker (WB-09; decision 2 of the scope of WP-1.8; part 5,
  // decided 2026-12-23, P8 and P9), from a pop-up under its button. The broker's lists are read once, as
  // it opens; a click on one copies it into an own list. Nothing is written to the broker.
  //
  // - **Where the name is taken it asks,** with nothing copied yet: replace the entries of the own list,
  //   or copy under another name, for which it proposes one. The focus goes to the answer that loses
  //   nothing. A change of the own list, also from another window, takes the question back.
  // - **A list that is longer than a copy takes** says so before the click; what was copied of it the
  //   screen says after it.
  // - **The broker away:** that is said here, with a button to try again. The own lists do not need it.
  import { tick } from 'svelte'
  import {
    type BrokerListRecord,
    type BrokerLists,
    brokerWatchlists,
    type CopyRecord,
    watchlistCopy,
  } from '../../lib/api'
  import { freeName, isTaken, type ListHead, notCopied, takenWords } from '../../lib/lists'
  import PopupButton from '../PopupButton.svelte'

  let {
    lists,
    oncopied,
  }: {
    /** The own lists. */
    lists: readonly ListHead[]
    oncopied: (name: string, made: CopyRecord) => void
  } = $props()

  const id = $props.id()
  let box = $state<HTMLDivElement>()
  /** The answer of the last reading; null while it is read. */
  let answer = $state.raw<BrokerLists | { error: string } | null>(null)
  let readings = 0
  /** The name of the list that is being copied; null for none. */
  let copying = $state<string | null>(null)
  /** What was not copied, and why. */
  let said = $state('')
  /** The broker's list whose name is taken, with the own list as it was then. */
  let asked = $state.raw<{ name: string; own: string; revision: number } | null>(null)
  let into = $state('')
  /** Why the other name was not taken. */
  let intoSaid = $state('')
  let field = $state<HTMLInputElement>()

  const own = $derived(asked === null ? undefined : lists.find((one) => one.id === asked?.own))
  /** The question holds while the own list is as it was when it was asked. */
  const question = $derived(asked !== null && own?.revision === asked.revision ? asked : null)

  async function read(): Promise<void> {
    const reading = ++readings
    answer = null
    asked = null
    said = ''
    let next: BrokerLists | { error: string }
    try {
      next = await brokerWatchlists()
    } catch (e) {
      next = { error: notRead(e) }
    }
    if (reading !== readings) return
    answer = next
    await focusFirst()
  }

  function notRead(e: unknown): string {
    const why = e instanceof Error ? e.message : String(e)
    return `${why.charAt(0).toUpperCase()}${why.slice(1)}.`
  }

  /** The focus into what the pop-up now shows, where it has not gone elsewhere. */
  async function focusFirst(): Promise<void> {
    await tick()
    if (!box?.closest('[popover]')?.matches(':popover-open')) return
    const at = document.activeElement
    if (at !== null && at !== document.body && at.getAttribute('data-testid') !== 'copy') {
      if (!box.contains(at)) return
    }
    box.querySelector<HTMLElement>('button:not(:disabled)')?.focus({ preventScroll: true })
  }

  async function copy(
    name: string,
    close: (refocus?: boolean) => void,
    how: { into?: string; replace?: boolean } = {},
  ): Promise<void> {
    if (copying !== null) return
    copying = name
    said = ''
    intoSaid = ''
    try {
      const made = await watchlistCopy(name, how)
      copying = null
      asked = null
      close(false)
      oncopied(name, made)
    } catch (e) {
      copying = null
      const wanted = how.into ?? name
      if (!isTaken(e)) {
        said = notCopied(name, e)
      } else if (how.into !== undefined) {
        intoSaid = takenWords(how.into)
        field?.focus()
      } else {
        const held = lists.find((one) => one.name === wanted)
        // A list that came at this moment and is not told yet: the next click asks.
        if (held === undefined) said = takenWords(wanted)
        else {
          asked = { name, own: held.id, revision: held.revision }
          into = freeName(
            name,
            lists.map((one) => one.name),
          )
          await tick()
          field?.focus({ preventScroll: true })
          field?.select()
        }
      }
    }
  }

  function holds(one: BrokerListRecord, most: number): string {
    const entries = `${one.count} ${one.count === 1 ? 'entry' : 'entries'}`
    const cut = one.count > most ? `, the first ${most} are copied` : ''
    return `${entries}${cut} · ${one.quoted} quoted`
  }
</script>

<PopupButton
  testid="copy"
  haspopup="dialog"
  boxRole="dialog"
  boxLabel="Copy a list from the broker"
  title="Copy one of your lists at the broker into an own one. Nothing is written to the broker"
  onopen={() => void read()}
>
  {#snippet trigger()}Copy from the broker…{/snippet}
  {#snippet children(close)}
    <div bind:this={box} class="box">
      {#if question !== null && own !== undefined}
        <p id="question-{id}" data-testid="copy-question">
          “{own.name}” is here already, with {own.count}
          {own.count === 1 ? 'entry' : 'entries'}.
        </p>
        <form
          onsubmit={(event) => {
            event.preventDefault()
            if (into.trim() !== '') void copy(question.name, close, { into: into.trim() })
          }}
        >
          <input
            bind:this={field}
            bind:value={into}
            aria-label="Name of the copy"
            aria-describedby="question-{id}{intoSaid ? ` into-${id}` : ''}"
            aria-invalid={intoSaid !== ''}
            autocomplete="off"
            maxlength="64"
            oninput={() => (intoSaid = '')}
          />
          <button type="submit" disabled={copying !== null || into.trim() === ''}>Copy as</button>
        </form>
        {#if intoSaid}<p id="into-{id}" class="error-text" role="alert">{intoSaid}</p>{/if}
        <button
          type="button"
          disabled={copying !== null}
          onclick={() => void copy(question.name, close, { replace: true })}
          >Replace its entries</button
        >
      {:else if answer === null}
        <p class="muted">Reading the broker's lists…</p>
      {:else if 'error' in answer}
        <p class="error-text" role="alert">{answer.error}</p>
        <button type="button" onclick={() => void read()}>Try again</button>
      {:else if answer.lists.length === 0}
        <p class="muted">The broker has no list of yours.</p>
      {:else}
        <ul aria-label="Lists at the broker">
          {#each answer.lists as one (one.name)}
            <li>
              <button
                type="button"
                class="pick"
                disabled={copying !== null}
                onclick={() => void copy(one.name, close)}
              >
                <span class="name">{one.name}</span>
                <span class="muted"
                  >{copying === one.name ? 'Copying…' : holds(one, answer.most)}</span
                >
              </button>
            </li>
          {/each}
        </ul>
      {/if}
      {#if said}<p class="error-text" role="alert" data-testid="copy-said">{said}</p>{/if}
    </div>
  {/snippet}
</PopupButton>

<style>
  .box {
    display: grid;
    gap: var(--space-3);
    width: 320px;
    max-width: calc(100vw - 24px);
    max-height: min(400px, 60vh);
    overflow: auto;
  }
  p {
    margin: 0;
    overflow-wrap: anywhere;
  }
  ul {
    display: grid;
    gap: var(--space-2);
    margin: 0;
    padding: 0;
    list-style: none;
  }
  form {
    display: flex;
    gap: var(--space-2);
  }
  form input {
    flex: 1 1 0;
    min-width: 0;
  }
  form input[aria-invalid='true'] {
    border-color: var(--error);
  }
  /* Two lines, the name and what it holds, as in the menu of tickets. */
  .pick {
    display: grid;
    width: 100%;
    height: auto;
    padding: var(--space-2) var(--space-3);
    text-align: left;
  }
  .pick span {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .name {
    font-weight: 600;
  }
  .pick .muted {
    font-size: 11px;
  }
  .error-text {
    padding: var(--space-1) var(--space-3);
    border-left: 3px solid var(--error);
  }
</style>
