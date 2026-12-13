<script lang="ts">
  // Load (WB-09): the saved tickets of the symbol, from a pop-up under its button. A choice puts
  // the saved ticket in place of the working ticket; a saved ticket can be deleted from the list.
  // The list is read each time the pop-up opens, as a job of the working ticket's queue (its
  // routes are reached through the one guard; WP-1.5R).
  import { type SavedRecord } from '../../lib/api'
  import { dateTime, micros } from '../../lib/format'
  import { placeAt } from '../../lib/place'
  import { legsText } from '../../lib/ticket/panel'
  import { counts } from '../../lib/ticket/step'
  import type { SavedAnswer } from '../../lib/ticket/working'
  import { shownZone } from '../../stores/settings.svelte'
  import type { TicketStore } from '../../stores/ticket.svelte'
  import Icon from '../Icon.svelte'

  let { ticket }: { ticket: TicketStore } = $props()
  const id = $props.id()
  let button = $state<HTMLButtonElement>()
  let box = $state<HTMLDivElement>()
  /** The answer of the last reading; null while it is read. */
  let answer = $state.raw<SavedAnswer | null>(null)
  let readings = 0

  async function read(): Promise<void> {
    const reading = ++readings
    answer = null
    const got = await ticket.saved()
    if (reading === readings && got !== null) answer = got
  }

  function placed(event: ToggleEvent): void {
    if (event.newState !== 'open' || !button || !box) return
    placeAt(box, button.getBoundingClientRect())
    void read()
  }

  function pick(saved: SavedRecord): void {
    box?.hidePopover()
    void ticket.load(saved.id)
  }

  async function forget(saved: SavedRecord): Promise<void> {
    const why = await ticket.forget(saved.id)
    if (why !== null) answer = { error: `"${saved.name}" was not deleted: ${why}` }
    else await read()
  }

  /** What a saved ticket holds, and when it was saved. */
  function summary(saved: SavedRecord): string {
    const legs = saved.body.legs ?? []
    // Of the legs that count; how many do not is said with their number (WP-1.6Z).
    const counted = legs.filter(counts)
    const stock = counted.some((leg) => !leg.expiration)
    const held = counted.filter((leg) => leg.held).length
    const parts = [legsText(legs)]
    if (stock) parts.push('with stock')
    if (held > 0) parts.push(`${held} held`)
    return `${parts.join(', ')} · saved ${dateTime(micros(saved.saved_at), shownZone())}`
  }
</script>

<!-- An icon, with its word as its name (WP-1.7S, S3). -->
<button
  bind:this={button}
  type="button"
  class="icon"
  popovertarget="load-{id}"
  aria-label="Load"
  title="Load a saved ticket"><Icon name="load" /></button
>
<div
  bind:this={box}
  id="load-{id}"
  class="menu"
  popover="auto"
  role="dialog"
  aria-label="Saved tickets of {ticket.underlying}"
  onbeforetoggle={placed}
>
  <p class="title">Saved tickets of {ticket.underlying}</p>
  {#if answer === null}
    <p class="muted">Reading…</p>
  {:else if 'error' in answer}
    <p class="error" role="status">{answer.error}</p>
  {:else if answer.saved.length === 0}
    <p class="muted">Nothing saved yet.</p>
  {:else}
    <ul>
      {#each answer.saved as saved (saved.id)}
        <li>
          <button type="button" class="pick" onclick={() => pick(saved)}>
            <span class="name">{saved.name}</span>
            <span class="muted">{summary(saved)}</span>
          </button>
          <button
            type="button"
            class="forget"
            aria-label="Delete the saved ticket {saved.name}"
            title="Delete the saved ticket"
            onclick={() => forget(saved)}
          >
            <svg aria-hidden="true" width="13" height="13" viewBox="0 0 24 24">
              <path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3" />
            </svg>
          </button>
        </li>
      {/each}
    </ul>
  {/if}
</div>

<style>
  /* As the ticket's other icon buttons (TicketPanel). */
  .icon {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 28px;
    height: 26px;
    padding: 0;
  }
  .menu {
    position: fixed;
    inset: auto;
    margin: 0;
    width: 380px;
    max-width: calc(100vw - 8px);
    max-height: 50vh;
    overflow: auto;
    padding: var(--space-3);
    color: var(--fg);
    background: var(--popup);
    border: 1px solid var(--accent);
    border-radius: 6px;
    box-shadow: 0 8px 20px rgb(0 0 0 / 55%);
  }
  .title {
    margin: 0 0 var(--space-3);
    font-weight: 600;
  }
  p {
    margin: 0;
  }
  ul {
    display: grid;
    gap: var(--space-2);
    margin: 0;
    padding: 0;
    list-style: none;
  }
  li {
    display: flex;
    gap: var(--space-2);
  }
  /* Two lines, the name and what it holds: not the one line of a button elsewhere. */
  .pick {
    display: grid;
    flex: 1 1 auto;
    height: auto;
    min-width: 0;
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
  .forget {
    flex: none;
    width: 28px;
    height: auto;
    padding: 0;
    color: var(--muted);
  }
  svg {
    fill: none;
    stroke: currentColor;
    stroke-width: 2;
    stroke-linecap: round;
    stroke-linejoin: round;
  }
</style>
