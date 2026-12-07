<script lang="ts">
  // The limit of the order (WB-12; decided 2026-11-28, item 4): a field with one-cent steps and
  // "MKT". Untouched it follows the mid of the new legs; an entered limit stays, is marked as
  // entered, and is the entry price of the payoff and the totals. It is signed, credit positive,
  // and keeps its side (`lib/ticket/panel.ts`).
  //
  // - What is typed is a draft while the field has the focus: the messages of the ticket, which
  //   come about twice a second, do not overwrite it. Enter or leaving the field sends it, when it
  //   differs from what the field showed at the focus; Esc puts the field back.
  // - A step is an edit made when its turn comes, from the limit the record has then: five quick
  //   clicks are five cents.
  import type { TicketTotals } from '../../gen/s3t/wire/v1/ticket_pb'
  import { limitStep, priceOf, SIDE_MARK, stepSide, typedLimit } from '../../lib/ticket/panel'
  import type { TicketStore } from '../../stores/ticket.svelte'

  let { ticket, totals }: { ticket: TicketStore; totals: TicketTotals | undefined } = $props()

  const shown = $derived(priceOf(totals?.limit))
  const entered = $derived(totals?.limitEntered ?? false)
  /** No new legs: there is no order to give a limit. */
  const none = $derived(ticket.record === null || (totals?.units ?? 0) === 0)

  let draft = $state<string | null>(null)
  let atFocus = ''

  function focused(): void {
    atFocus = shown.text === '—' ? '' : shown.text
    draft = atFocus
  }

  function send(): void {
    const text = draft
    draft = null
    if (text === null || text.trim() === atFocus) return
    const typed = typedLimit(text, totals?.mid, ticket.behind)
    if ('error' in typed) ticket.say(typed.error)
    else ticket.limit(typed.limit)
  }

  function keydown(event: KeyboardEvent): void {
    const field = event.currentTarget as HTMLInputElement
    if (event.key === 'Enter') field.blur()
    else if (event.key === 'Escape') {
      draft = null
      field.blur()
    } else return
    event.preventDefault()
  }

  function stepped(up: boolean): void {
    const limit = ticket.record?.body.limit
    const following = limit === null || limit === undefined
    if (following && ticket.behind) {
      ticket.say('The figures are of the ticket before the last edit: step the limit in a moment')
      return
    }
    const side = stepSide(limit, totals?.mid)
    if (side === null) {
      ticket.say('The mid has no side now: type the limit with cr or db')
      return
    }
    ticket.edit(limitStep(up, side, totals?.mid))
  }
</script>

<span class="limit" role="group" aria-label="Limit">
  <span class="muted word">Limit</span>
  <button type="button" aria-label="One cent less" disabled={none} onclick={() => stepped(false)}
    >−</button
  >
  <span
    class="field"
    class:entered
    class:credit={shown.side === 'credit'}
    class:debit={shown.side === 'debit'}
  >
    <input
      class="mono"
      class:long={(draft ?? shown.text).length > 5}
      class:longer={(draft ?? shown.text).length > 7}
      aria-label="Limit price per unit"
      data-testid="limit"
      inputmode="decimal"
      autocomplete="off"
      spellcheck="false"
      disabled={none}
      value={draft ?? (shown.text === '—' ? '' : shown.text)}
      onfocus={focused}
      oninput={(event) => (draft = event.currentTarget.value)}
      onblur={send}
      onkeydown={keydown}
    />
    <span class="side" data-testid="limit-side"
      >{shown.side === null ? '' : SIDE_MARK[shown.side]}</span
    >
  </span>
  <button type="button" aria-label="One cent more" disabled={none} onclick={() => stepped(true)}
    >+</button
  >
  <button
    type="button"
    class="market"
    aria-pressed={!entered}
    title={entered ? 'Follow the mid again' : 'The limit follows the mid'}
    disabled={none}
    onclick={() => ticket.limit(null)}>MKT</button
  >
</span>

<style>
  .limit {
    display: inline-flex;
    align-items: center;
    gap: var(--space-2);
  }
  .limit > .muted {
    margin-right: var(--space-1);
  }
  button {
    height: 26px;
    min-width: 26px;
    padding: 0 var(--space-3);
  }
  .field {
    display: inline-flex;
    align-items: center;
    gap: var(--space-1);
    height: 26px;
    padding: 0 var(--space-3) 0 var(--space-1);
    border: 1px solid var(--border);
    border-radius: 13px;
  }
  /* An entered limit is marked: an outline and a tint (the mock-up's mark, in the warn colour). */
  .field.entered {
    border-color: var(--warn);
    box-shadow: 0 0 0 1px var(--warn);
    background: color-mix(in srgb, var(--warn) 10%, transparent);
  }
  input {
    width: 58px;
    height: 22px;
    padding: 0 var(--space-2);
    font-size: 15px;
    font-weight: 600;
    text-align: right;
    background: none;
    border: none;
  }
  /* A longer price, as with stock among the legs, takes a smaller type: the field keeps its
     width (the owner, 2026-12-07). */
  input.long {
    font-size: 12px;
  }
  input.longer {
    font-size: 10px;
  }
  .side {
    min-width: 2.6ch;
    padding: 0 3px;
    font-size: 12px;
    color: var(--muted);
    text-align: center;
    border-radius: 3px;
  }
  /* The side: its mark on the tint of a bought or a sold leg (UI-06). */
  .credit .side {
    color: var(--fg);
    background: var(--bought);
  }
  .debit .side {
    color: var(--fg);
    background: var(--sold);
  }
  /* In a narrow ticket the word goes; the group and the field keep their names. */
  @container ticket (width < 600px) {
    .word {
      display: none;
    }
  }
  .market[aria-pressed='true'] {
    color: var(--on-accent);
    background: var(--accent);
    border-color: var(--accent);
  }
</style>
