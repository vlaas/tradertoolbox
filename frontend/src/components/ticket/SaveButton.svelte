<script lang="ts">
  // Save (WB-09): the working ticket is kept under its name, and a green edge says that it is
  // unchanged since (the owner, 2026-12-07).
  //
  // - **It asks before another ticket is replaced** (WP-1.7R, part 3b; decided 2026-12-17): a saved
  //   ticket of the same name is replaced, and the generated name has no strikes, so a second
  //   condor of one expiration took the place of the first without a word. Where the saved one has
  //   other legs a pop-up at the button says so, with nothing saved yet: replace it, give this one
  //   another name, or leave it (Esc, a click outside). The same legs are replaced as before.
  // - The focus goes to the answer that loses nothing. The question is of one saved ticket: where
  //   the name has changed meanwhile, the answer "replace" asks again.
  import { untrack } from 'svelte'
  import type { SavedRecord } from '../../lib/api'
  import { placeAt } from '../../lib/place'
  import type { TicketStore } from '../../stores/ticket.svelte'
  import Icon from '../Icon.svelte'

  let { ticket, onrename }: { ticket: TicketStore; onrename: () => void } = $props()
  const id = $props.id()
  let button = $state<HTMLButtonElement>()
  let box = $state<HTMLDivElement>()
  let keep = $state<HTMLButtonElement>()

  /** The ticket as it was saved last from this panel. */
  let savedAt = $state.raw<{ id: string; revision: number } | null>(null)
  const isSaved = $derived(
    savedAt !== null &&
      ticket.record?.id === savedAt.id &&
      ticket.record.revision === savedAt.revision,
  )
  /** The saved ticket of other legs that a save would replace; null while nothing is asked. */
  let taken = $state.raw<SavedRecord | null>(null)

  async function save(replace?: string): Promise<void> {
    const answer = await ticket.save(replace)
    const record = ticket.record
    if (answer === null) return
    if ('taken' in answer) {
      taken = answer.taken
      if (!box || !button) return
      placeAt(box, button.getBoundingClientRect())
      // The browser gives the focus back to what had it when the pop-up opened. WebKit gives a
      // clicked button none, so the button takes it first.
      button.focus({ preventScroll: true })
      if (!box.matches(':popover-open')) box.showPopover()
      keep?.focus({ preventScroll: true })
    } else if (record !== null) savedAt = { id: record.id, revision: record.revision }
  }

  function close(): void {
    if (box?.matches(':popover-open')) box.hidePopover()
  }

  // The question is of the ticket it was asked for: it closes when another one takes the place.
  let place = untrack(() => ticket.place)
  $effect(() => {
    if (ticket.place === place) return
    place = ticket.place
    close()
  })

  function replace(): void {
    const which = taken?.id
    close()
    void save(which)
  }

  function rename(): void {
    close()
    onrename()
  }
</script>

<!-- An icon, with its word as its name (WP-1.7S, S3). -->
<button
  bind:this={button}
  type="button"
  class="icon"
  class:saved={isSaved}
  aria-label="Save"
  disabled={ticket.record === null || (ticket.record.body.legs ?? []).length === 0}
  title={isSaved ? 'Saved; unchanged since' : 'Save the ticket under its name'}
  onclick={() => save()}><Icon name="save" /></button
>
<div
  bind:this={box}
  class="question"
  popover="auto"
  role="dialog"
  aria-label="Replace a saved ticket"
  aria-describedby="question-{id}"
  data-testid="save-question"
>
  <p id="question-{id}">
    “{taken?.name ?? ''}” is saved already, with other legs. Saving replaces it.
  </p>
  <div class="acts">
    <button type="button" onclick={replace}>Replace it</button>
    <button bind:this={keep} type="button" onclick={rename}>Give this one a name</button>
  </div>
</div>

<style>
  /* As the ticket's other icon buttons (TicketPanel). */
  .icon {
    display: inline-flex;
    flex: none;
    align-items: center;
    justify-content: center;
    width: 28px;
    height: 26px;
    padding: 0;
  }
  /* Saved and unchanged since: a green edge (the owner, 2026-12-07). */
  .saved {
    border-color: var(--profit);
    box-shadow: inset 0 0 0 1px var(--profit);
  }
  .question {
    position: fixed;
    inset: auto;
    margin: 0;
    width: 300px;
    max-width: calc(100vw - 8px);
    padding: var(--space-4);
    color: var(--fg);
    background: var(--popup);
    border: 1px solid var(--accent);
    border-radius: 6px;
    box-shadow: 0 8px 20px rgb(0 0 0 / 55%);
  }
  .question p {
    margin: 0 0 var(--space-3);
    overflow-wrap: anywhere;
  }
  .acts {
    display: flex;
    gap: var(--space-3);
  }
  .acts button {
    height: 26px;
    padding: 0 var(--space-3);
  }
</style>
