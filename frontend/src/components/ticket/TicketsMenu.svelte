<script lang="ts">
  // Tickets (WB-09; WP-1.8, part 3b, decided 2026-12-20): the symbol's tickets, from a pop-up under
  // its button, which was "Load" until then and keeps its icon (detail e).
  // - At its head New and Copy (decision 5): a new empty ticket, or one with the legs shown. A linked
  //   window selects it, an unlinked one holds it. Neither is offered on an empty ticket (detail c).
  // - Then the symbol's working tickets, the one changed last first, the one shown marked (decision
  //   6): a click shows it in the window (a linked window selects it); its bin deletes it after a
  //   second click in its row, with no dialog of the browser. A ticket that has its own name is
  //   named by it; one with the generated name, which the list does not carry, by its legs in short.
  // - Then the saved tickets, as before: a choice puts the saved ticket in place of the working
  //   ticket, and a saved ticket can be deleted.
  // The lists are read each time the pop-up opens, as jobs of the working ticket's queue (its routes
  // are reached through the one guard; WP-1.5R).
  import { type SavedRecord, type TicketLeg, type TicketRecord } from '../../lib/api'
  import { dateTime, micros } from '../../lib/format'
  import { placeAt } from '../../lib/place'
  import { legsShort, legsText } from '../../lib/ticket/panel'
  import { counts } from '../../lib/ticket/step'
  import type { SavedAnswer, TicketsAnswer } from '../../lib/ticket/working'
  import { shownZone } from '../../stores/settings.svelte'
  import type { TicketStore } from '../../stores/ticket.svelte'
  import Icon from '../Icon.svelte'

  let { ticket }: { ticket: TicketStore } = $props()
  const id = $props.id()
  let button = $state<HTMLButtonElement>()
  let box = $state<HTMLDivElement>()
  /** The answers of the last readings; null while they are read. */
  let working = $state.raw<TicketsAnswer | null>(null)
  let answer = $state.raw<SavedAnswer | null>(null)
  /** The working ticket whose bin asks for its second click; null for none. */
  let asking = $state<string | null>(null)
  let workingReadings = 0
  let savedReadings = 0

  /** Nothing is made from an empty ticket, nor where none is shown (detail c). */
  const empty = $derived((ticket.record?.body.legs ?? []).length === 0)

  async function readWorking(): Promise<void> {
    const reading = ++workingReadings
    working = null
    asking = null
    const got = await ticket.tickets()
    if (reading === workingReadings && got !== null) working = got
  }

  async function readSaved(): Promise<void> {
    const reading = ++savedReadings
    answer = null
    const got = await ticket.saved()
    if (reading === savedReadings && got !== null) answer = got
  }

  function placed(event: ToggleEvent): void {
    if (event.newState !== 'open' || !button || !box) return
    placeAt(box, button.getBoundingClientRect())
    void readWorking()
    void readSaved()
  }

  function make(copy: boolean): void {
    box?.hidePopover()
    if (copy) ticket.copy()
    else ticket.startNew()
  }

  function show(one: TicketRecord): void {
    box?.hidePopover()
    void ticket.show(one.id)
  }

  async function discard(one: TicketRecord): Promise<void> {
    if (asking !== one.id) {
      asking = one.id
      return
    }
    asking = null
    const why = await ticket.discard(one.id)
    if (why !== null) working = { error: `"${nameOf(one)}" was not deleted: ${why}` }
    else await readWorking()
  }

  function pick(saved: SavedRecord): void {
    box?.hidePopover()
    void ticket.load(saved.id)
  }

  async function forget(saved: SavedRecord): Promise<void> {
    const why = await ticket.forget(saved.id)
    if (why !== null) answer = { error: `"${saved.name}" was not deleted: ${why}` }
    else await readSaved()
  }

  /** A working ticket's own name, or its legs in short (the plan's proposal 3 of 2026-12-21). */
  function nameOf(one: TicketRecord): string {
    const legs = one.body.legs ?? []
    if (one.body.name) return one.body.name
    if (legs.length === 0) return 'An empty ticket'
    return legsShort(legs) || 'No leg that counts'
  }

  /** What a ticket holds: its legs, stock, the held legs. */
  function holds(legs: readonly TicketLeg[]): string[] {
    // Of the legs that count; how many do not is said with their number (WP-1.6Z).
    const counted = legs.filter(counts)
    const stock = counted.some((leg) => !leg.expiration)
    const held = counted.filter((leg) => leg.held).length
    const parts = [legsText(legs) || 'no legs']
    if (stock) parts.push('with stock')
    if (held > 0) parts.push(`${held} held`)
    return parts
  }

  function changed(one: TicketRecord): string {
    const shown = one.id === ticket.id ? ' · shown here' : ''
    const when = dateTime(micros(one.updated_at), shownZone())
    return `${holds(one.body.legs ?? []).join(', ')} · changed ${when}${shown}`
  }

  function summary(saved: SavedRecord): string {
    const parts = holds(saved.body.legs ?? [])
    return `${parts.join(', ')} · saved ${dateTime(micros(saved.saved_at), shownZone())}`
  }
</script>

<!-- An icon, with its word as its name (WP-1.7S, S3). -->
<button
  bind:this={button}
  type="button"
  class="icon"
  popovertarget="tickets-{id}"
  aria-label="Tickets"
  title="The tickets of {ticket.underlying}: new, copy, the working tickets and the saved ones"
  ><Icon name="load" /></button
>
<div
  bind:this={box}
  id="tickets-{id}"
  class="menu"
  popover="auto"
  role="dialog"
  aria-label="Tickets of {ticket.underlying}"
  onbeforetoggle={placed}
>
  <div class="head">
    <p class="title">Tickets of {ticket.underlying}</p>
    <button
      type="button"
      disabled={empty}
      title="A new empty ticket; this one stays in the list"
      onclick={() => make(false)}>New</button
    >
    <button
      type="button"
      disabled={empty}
      title="A new ticket with the legs of this one"
      onclick={() => make(true)}>Copy</button
    >
  </div>

  <p class="part" id="working-{id}">Working</p>
  {#if working === null}
    <p class="muted">Reading…</p>
  {:else if 'error' in working}
    <p class="error" role="status">{working.error}</p>
  {:else if working.tickets.length === 0}
    <p class="muted">No working ticket yet.</p>
  {:else}
    <ul aria-label="Working tickets of {ticket.underlying}">
      {#each working.tickets as one (one.id)}
        {@const name = nameOf(one)}
        <li class:shown={one.id === ticket.id}>
          <button
            type="button"
            class="pick"
            aria-current={one.id === ticket.id ? 'true' : undefined}
            onclick={() => show(one)}
          >
            <span class="name">{name}</span>
            <span class="muted">{changed(one)}</span>
          </button>
          <button
            type="button"
            class="forget"
            class:asking={asking === one.id}
            aria-label={asking === one.id
              ? `Delete the ticket ${name}: confirm`
              : `Delete the ticket ${name}`}
            title={asking === one.id ? 'Click again to delete it' : 'Delete the working ticket'}
            onclick={() => discard(one)}
          >
            {#if asking === one.id}Delete{:else}
              <svg aria-hidden="true" width="13" height="13" viewBox="0 0 24 24">
                <path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3" />
              </svg>
            {/if}
          </button>
        </li>
      {/each}
    </ul>
  {/if}

  <p class="part">Saved</p>
  {#if answer === null}
    <p class="muted">Reading…</p>
  {:else if 'error' in answer}
    <p class="error" role="status">{answer.error}</p>
  {:else if answer.saved.length === 0}
    <p class="muted">Nothing saved yet.</p>
  {:else}
    <ul aria-label="Saved tickets of {ticket.underlying}">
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
    max-height: 60vh;
    overflow: auto;
    padding: var(--space-3);
    color: var(--fg);
    background: var(--popup);
    border: 1px solid var(--accent);
    border-radius: 6px;
    box-shadow: 0 8px 20px rgb(0 0 0 / 55%);
  }
  .head {
    display: flex;
    align-items: center;
    gap: var(--space-2);
    margin-bottom: var(--space-3);
  }
  .head button {
    height: 26px;
    padding: 0 var(--space-3);
  }
  .title {
    flex: 1 1 auto;
    min-width: 0;
    overflow: hidden;
    font-weight: 600;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  /* The heading of each list: as the panel's own small headings. */
  .part {
    margin: var(--space-3) 0 var(--space-2);
    color: var(--muted);
    font-size: 11px;
    text-transform: uppercase;
    letter-spacing: 0.04em;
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
  /* The ticket this window shows. */
  li.shown .pick {
    border-color: var(--accent);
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
  /* The second click deletes: the bin says so in words. */
  .forget.asking {
    width: auto;
    padding: 0 var(--space-3);
    color: var(--error);
    border-color: var(--error);
  }
  svg {
    fill: none;
    stroke: currentColor;
    stroke-width: 2;
    stroke-linecap: round;
    stroke-linejoin: round;
  }
</style>
