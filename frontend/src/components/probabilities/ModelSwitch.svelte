<script lang="ts">
  // The switch of the two models (WP-1.6; PRB-01; product definition 6.4): market-implied first,
  // the platform's replica second, one at a time. It stands in the probabilities panel, and part B
  // of WP-1.7 puts it beside the ticket's figures in the maximised payoff (WP-1.7S, S3).
  import { type Model, MODELS, modelName } from '../../lib/ticket/numbers'

  let { model, onmodel }: { model: Model; onmodel: (model: Model) => void } = $props()
</script>

<div class="switch" role="group" aria-label="Model">
  {#each MODELS as one (one)}
    <button
      type="button"
      aria-pressed={model === one}
      data-testid="model-{one}"
      onclick={() => onmodel(one)}>{modelName(one)}</button
    >
  {/each}
</div>

<style>
  .switch {
    display: flex;
    flex: 1 1 auto;
    min-width: 0;
  }
  button {
    flex: 1 1 0;
    min-width: 0;
    height: 26px;
    /* Both names whole in the narrowest column, of 96 px a button (WP-1.7R, part 3b). */
    padding: 0 2px;
    font-size: 12px;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    border-radius: 0;
  }
  button:first-child {
    border-radius: 3px 0 0 3px;
  }
  button:last-child {
    border-left: none;
    border-radius: 0 3px 3px 0;
  }
  button[aria-pressed='true'] {
    color: var(--on-accent);
    background: var(--accent);
    border-color: var(--accent);
  }
</style>
