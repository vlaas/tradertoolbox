<script lang="ts">
  // The strip of the maximised payoff (WB-07; WP-1.7, part B; decision D8 as the session on
  // vertical space placed it, 2026-12-11): the ticket's two rows of figures, one component with the
  // ticket panel's (`TicketFigures`), and the switch of the models (`ModelSwitch`, the same `model`
  // as the probabilities panel's). Maximised, the ticket and the probabilities are hidden: POP
  // still leads here (PRB-01).
  import type { Model } from '../../lib/ticket/numbers'
  import type { TicketStore } from '../../stores/ticket.svelte'
  import ModelSwitch from '../probabilities/ModelSwitch.svelte'
  import TicketFigures from '../ticket/TicketFigures.svelte'

  let {
    ticket,
    model,
    onmodel,
  }: { ticket: TicketStore; model: Model; onmodel: (model: Model) => void } = $props()

  /** The name the person gave, else the generated one (as the ticket's field shows it). */
  const name = $derived(
    ticket.record?.body.name ||
      (ticket.ticket !== null && ticket.ticket.id === ticket.record?.id
        ? ticket.ticket.generatedName
        : '') ||
      '',
  )
</script>

<div
  class="strip"
  role="region"
  aria-label={name ? `The ticket's figures: ${name}` : "The ticket's figures"}
  data-testid="payoff-strip"
>
  <TicketFigures {ticket} {model} />
  <div class="switch"><ModelSwitch {model} {onmodel} /></div>
</div>

<style>
  .strip {
    display: grid;
    flex: none;
    grid-template-columns: minmax(0, 1fr) 240px;
    gap: var(--space-4);
    align-items: start;
    min-width: 0;
    padding: 0 var(--space-4);
  }
  /* Level with the money row: its 38 px. */
  .switch {
    display: flex;
    align-items: center;
    height: 38px;
  }
</style>
