<script lang="ts">
  // A copy of one of the person's lists at the broker (WB-09; decision 2 of the scope of WP-1.8; part 5,
  // decided 2026-12-23, P8 and P9), from a pop-up under its button. The broker's lists are read once, as
  // it opens; a click on one copies it into an own list. Nothing is written to the broker.
  //
  // - **Where the name is taken it asks,** with nothing copied yet: replace the entries of the own list,
  //   or copy under another name, for which it proposes one. The focus goes to the answer that loses
  //   nothing. A change of the own list, also from another window, takes the question back.
  // - **What was not copied is said here,** and where the pop-up was closed or the screen left meanwhile, by
  //   the holder (`onsaid`; WP-1.8R, session 2, P4).
  // - **A list that is longer than a copy takes** says so before the click; what was copied of it the
  //   screen says after it. **Entries that are none here** a copy leaves out; they are named here, so the
  //   pop-up stays for them, with the new list shown behind it (decided 2026-12-23, owner).
  // - A copy that would be a list too many is not asked for. Of two lists of one name at the broker the
  //   backend copies the first: the second is no choice, and says so.
  // - **The broker away:** that is said here, with a button to try again. The own lists do not need it.
  import { tick } from 'svelte'
  import { sentence } from '../../lib/format'
  import {
    type BrokerListRecord,
    type BrokerLists,
    brokerWatchlists,
    type CopyRecord,
    watchlistCopy,
  } from '../../lib/api'
  import {
    copiedWords,
    freeName,
    isTaken,
    type ListHead,
    notCopied,
    roomForOne,
    takenWords,
  } from '../../lib/lists'
  import PopupButton from '../PopupButton.svelte'

  let {
    lists,
    most,
    oncopied,
    onsaid,
  }: {
    /** The own lists. */
    lists: readonly ListHead[]
    /** How many of them there can be; 0 while it is not known. */
    most: number
    /** `said`: what the copy left out is said here. */
    oncopied: (name: string, made: CopyRecord, said: boolean) => void
    /** Something to say that has no place here any more. */
    onsaid: (words: string) => void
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

  /** What the last copy left out: the words, and the entries. */
  let left = $state.raw<{ words: string; names: readonly string[] } | null>(null)

  const own = $derived(asked === null ? undefined : lists.find((one) => one.id === asked?.own))
  /** The question holds while the own list is as it was when it was asked. */
  const question = $derived(asked !== null && own?.revision === asked.revision ? asked : null)

  async function read(): Promise<void> {
    const reading = ++readings
    answer = null
    asked = null
    left = null
    said = ''
    let next: BrokerLists | { error: string }
    try {
      next = await brokerWatchlists()
    } catch (e) {
      next = { error: sentence(e instanceof Error ? e.message : String(e)) }
    }
    if (reading !== readings) return
    answer = next
    await focusFirst()
  }

  function isOpen(): boolean {
    return box?.closest('[popover]')?.matches(':popover-open') ?? false
  }

  /** The focus into what the pop-up now shows, where it has not gone elsewhere. */
  async function focusFirst(): Promise<void> {
    await tick()
    if (!box || !isOpen()) return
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
      if (!how.replace && !lists.some((one) => one.name === (how.into ?? name))) {
        roomForOne(lists, most)
      }
      const made = await watchlistCopy(name, how)
      copying = null
      asked = null
      const names = made.left_out ?? []
      if (names.length > 0 && isOpen()) {
        left = { words: copiedWords(name, made.listed, made.copied) ?? '', names }
        oncopied(name, made, true)
        await focusFirst()
        return
      }
      close(false)
      oncopied(name, made, false)
    } catch (e) {
      copying = null
      const wanted = how.into ?? name
      if (!isOpen()) {
        onsaid(notCopied(name, e, how.into))
      } else if (!isTaken(e)) {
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
      {#if left !== null}
        <div class="left" role="status" data-testid="copy-left-out">
          <p>{left.words} Left out, since they can be no entry here:</p>
          <ul class="names">
            {#each left.names as symbol, i (i)}<li class="mono">{symbol}</li>{/each}
          </ul>
        </div>
        <button type="button" onclick={() => close()}>Close</button>
      {:else if question !== null && own !== undefined}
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
          {#each answer.lists as one, i (i)}
            {@const double = answer.lists.findIndex(({ name }) => name === one.name) < i}
            <li>
              <button
                type="button"
                class="pick"
                disabled={copying !== null || double}
                onclick={() => void copy(one.name, close)}
              >
                <span class="name">{one.name}</span>
                <span class="muted"
                  >{double
                    ? 'same name: only the first can be copied'
                    : copying === one.name
                      ? 'Copying…'
                      : holds(one, answer.most)}</span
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
  .left {
    display: grid;
    gap: var(--space-3);
  }
  .names {
    padding-left: var(--space-3);
    overflow-wrap: anywhere;
    border-left: 3px solid var(--accent);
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
