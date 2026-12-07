<script lang="ts">
  // "+ Held" (WB-14): a position that is owned already, entered by hand with its purchase price,
  // stock or an option, from a pop-up under its button. In R5 it is picked from the account.
  // The expiration is one of the chain's list; the strikes of an expiration whose table the chain
  // has read are offered. Only what is no number is refused here; what is no ticket the backend
  // says (422), in the ticket's line.
  import type { ChainExpiration } from '../../gen/s3t/wire/v1/chain_pb'
  import { placeAt } from '../../lib/place'
  import { type HeldDraft, heldLeg } from '../../lib/ticket/panel'
  import type { ChainStore } from '../../stores/chain.svelte'
  import type { TicketStore } from '../../stores/ticket.svelte'

  let { ticket, chain }: { ticket: TicketStore; chain: ChainStore } = $props()
  const id = $props.id()
  let button = $state<HTMLButtonElement>()
  let box = $state<HTMLDivElement>()

  let draft = $state<HeldDraft>({
    kind: 'option',
    quantity: '1',
    expiration: '',
    strike: '',
    right: 'call',
    cost: '',
  })
  let wrong = $state<string | null>(null)
  /** The strikes of the chosen expiration, when the chain has its table. */
  let strikes = $state.raw<number[]>([])

  function label(expiration: ChainExpiration): string {
    return expiration.root === chain.underlying
      ? expiration.date
      : `${expiration.date} ${expiration.root}`
  }

  function opened(event: ToggleEvent): void {
    if (event.newState !== 'open' || !button || !box) return
    placeAt(box, button.getBoundingClientRect())
    wrong = null
    if (draft.expiration === '') draft.expiration = chain.open[0] ?? ''
    readStrikes()
  }

  function readStrikes(): void {
    const rows = chain.book.rows(draft.expiration)
    strikes = rows === undefined ? [] : Array.from(rows.strike)
  }

  function submit(event: SubmitEvent): void {
    event.preventDefault()
    const made = heldLeg(draft)
    if ('error' in made) {
      wrong = made.error
      return
    }
    ticket.add(made.leg)
    box?.hidePopover()
  }
</script>

<button bind:this={button} type="button" popovertarget="held-{id}" title="Add a position you hold"
  >+ Held</button
>
<div
  bind:this={box}
  id="held-{id}"
  class="menu"
  popover="auto"
  role="dialog"
  aria-label="A held position"
  onbeforetoggle={opened}
>
  <form onsubmit={submit}>
    <p class="title">A held position</p>
    <fieldset>
      <legend class="sr-only">What it is</legend>
      <label><input type="radio" bind:group={draft.kind} value="option" /> Option</label>
      <label><input type="radio" bind:group={draft.kind} value="stock" /> Stock</label>
    </fieldset>
    <label>
      <span>{draft.kind === 'stock' ? 'Shares' : 'Contracts'}</span>
      <input class="mono" inputmode="numeric" bind:value={draft.quantity} autocomplete="off" />
    </label>
    {#if draft.kind === 'option'}
      <label>
        <span>Expiration</span>
        <select bind:value={draft.expiration} onchange={readStrikes}>
          {#each chain.expirations as expiration (expiration.key)}
            <option value={expiration.key}>{label(expiration)}</option>
          {/each}
        </select>
      </label>
      <label>
        <span>Strike</span>
        <input
          class="mono"
          inputmode="decimal"
          list="strikes-{id}"
          bind:value={draft.strike}
          autocomplete="off"
        />
        <datalist id="strikes-{id}">
          {#each strikes as strike (strike)}<option value={strike}></option>{/each}
        </datalist>
      </label>
      <label>
        <span>Type</span>
        <select bind:value={draft.right}>
          <option value="call">Call</option>
          <option value="put">Put</option>
        </select>
      </label>
    {/if}
    <label>
      <span>Purchase price a share</span>
      <input class="mono" inputmode="decimal" bind:value={draft.cost} autocomplete="off" />
    </label>
    <p class="hint muted">Bought above zero, sold below.</p>
    {#if wrong !== null}<p class="error" role="status">{wrong}</p>{/if}
    <div class="acts">
      <button type="submit">Add</button>
      <button type="button" onclick={() => box?.hidePopover()}>Cancel</button>
    </div>
  </form>
</div>

<style>
  .menu {
    position: fixed;
    inset: auto;
    margin: 0;
    width: 260px;
    max-width: calc(100vw - 8px);
    padding: var(--space-4);
    color: var(--fg);
    background: var(--popup);
    border: 1px solid var(--accent);
    border-radius: 6px;
    box-shadow: 0 8px 20px rgb(0 0 0 / 55%);
  }
  form {
    display: grid;
    gap: var(--space-3);
  }
  .title {
    margin: 0;
    font-weight: 600;
  }
  p {
    margin: 0;
  }
  fieldset {
    display: flex;
    gap: var(--space-5);
    margin: 0;
    padding: 0;
    border: none;
  }
  label {
    display: grid;
    grid-template-columns: 110px minmax(0, 1fr);
    align-items: center;
    gap: var(--space-3);
  }
  fieldset label {
    display: inline-flex;
  }
  input:not([type='radio']),
  select {
    height: 26px;
    min-width: 0;
  }
  .hint {
    font-size: 11px;
  }
  .acts {
    display: flex;
    gap: var(--space-3);
  }
</style>
