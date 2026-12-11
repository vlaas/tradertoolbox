<script lang="ts">
  // "+H" (WB-14, WB-15; WP-1.7S, S3): held positions, from a pop-up under its button in the
  // ticket's first row. A position that is owned already is entered by hand with its purchase
  // price, stock or an option; in R5 it is picked from the account. Below the form, the switch of
  // cost and now: the held legs at their purchase price and their P/L from it, or at the price now
  // (decided 2026-12-11: it was a line of the ticket). "+H" may change: held positions get a session
  // of their own (the owner, 2026-12-11).
  //
  // - The expiration is one of the chain's list; the strikes of an expiration whose table the chain
  //   has read are offered.
  // - **On an index the form is for options only** (the owner, 2026-12-11, with the plan of S3): an
  //   index has no shares, and the backend refuses a stock leg on one. The rule is "+S"'s
  //   (`hasShares`).
  // - Only what is no number is refused here, in the form; what is no ticket the backend says
  //   (422), in the line under the legs.
  import type { ChainExpiration } from '../../gen/s3t/wire/v1/chain_pb'
  import { type HeldDraft, hasShares, heldLeg } from '../../lib/ticket/panel'
  import type { ChainStore } from '../../stores/chain.svelte'
  import type { TicketStore } from '../../stores/ticket.svelte'
  import PopupButton from '../PopupButton.svelte'

  let { ticket, chain }: { ticket: TicketStore; chain: ChainStore } = $props()
  const id = $props.id()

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

  const shares = $derived(hasShares(chain.head?.kind))
  const kind = $derived(shares ? draft.kind : 'option')
  const basis = $derived(ticket.record?.body.basis ?? 'cost')
  const anyHeld = $derived((ticket.record?.body.legs ?? []).some((leg) => leg.held))

  function label(expiration: ChainExpiration): string {
    return expiration.root === chain.underlying
      ? expiration.date
      : `${expiration.date} ${expiration.root}`
  }

  function opened(): void {
    wrong = null
    if (draft.expiration === '') draft.expiration = chain.open[0] ?? ''
    readStrikes()
  }

  function readStrikes(): void {
    const rows = chain.book.rows(draft.expiration)
    strikes = rows === undefined ? [] : Array.from(rows.strike)
  }

  function submit(event: SubmitEvent, close: (refocus?: boolean) => void): void {
    event.preventDefault()
    const made = heldLeg({ ...draft, kind })
    if ('error' in made) {
      wrong = made.error
      return
    }
    ticket.add(made.leg)
    close()
  }
</script>

<PopupButton
  haspopup="dialog"
  label="+H: held positions"
  title="Held positions: add one you own, and count the held legs from cost or from now"
  boxRole="dialog"
  boxLabel="Held positions"
  testid="ticket-held"
  onopen={opened}
>
  {#snippet trigger()}+H{/snippet}
  {#snippet children(close)}
    <div class="held">
      <form onsubmit={(event) => submit(event, close)}>
        <p class="title">A held position</p>
        {#if shares}
          <fieldset>
            <legend class="sr-only">What it is</legend>
            <label><input type="radio" bind:group={draft.kind} value="option" /> Option</label>
            <label><input type="radio" bind:group={draft.kind} value="stock" /> Stock</label>
          </fieldset>
        {/if}
        <label>
          <span>{kind === 'stock' ? 'Shares' : 'Contracts'}</span>
          <input class="mono" inputmode="numeric" bind:value={draft.quantity} autocomplete="off" />
        </label>
        {#if kind === 'option'}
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
        <p class="hint muted">
          Bought above zero, sold below.{shares ? '' : ' An index has no shares: options only.'}
        </p>
        {#if wrong !== null}<p class="error" role="status">{wrong}</p>{/if}
        <div class="acts">
          <button type="submit">Add</button>
          <button type="button" onclick={() => close()}>Cancel</button>
        </div>
      </form>
      <div class="basis" role="group" aria-label="Held legs at">
        <span class="muted">Held legs at</span>
        <span class="pair">
          <button
            type="button"
            aria-pressed={basis === 'cost'}
            disabled={!anyHeld}
            title="Held legs at their purchase price, and their P/L from it"
            onclick={() => ticket.basis('cost')}>cost</button
          ><button
            type="button"
            aria-pressed={basis === 'now'}
            disabled={!anyHeld}
            title="Held legs at their price now, and their P/L from now"
            onclick={() => ticket.basis('now')}>now</button
          >
        </span>
      </div>
    </div>
  {/snippet}
</PopupButton>

<style>
  .held {
    display: grid;
    gap: var(--space-4);
    width: 260px;
    max-width: calc(100vw - 24px);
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
  /* The switch of cost and now, under the form: a rule apart, as it is of every held leg. */
  .basis {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: var(--space-3);
    padding-top: var(--space-3);
    border-top: 1px solid var(--grid);
  }
  .pair {
    display: inline-flex;
  }
  .pair button {
    height: 22px;
    border-radius: 0;
  }
  .pair button:first-child {
    border-radius: 3px 0 0 3px;
  }
  .pair button:last-child {
    border-left: none;
    border-radius: 0 3px 3px 0;
  }
  .pair button[aria-pressed='true'] {
    color: var(--on-accent);
    background: var(--accent);
    border-color: var(--accent);
  }
</style>
