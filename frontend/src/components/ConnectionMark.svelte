<script lang="ts">
  // The loss of the connection, on every screen (UI-05): in the top line while the app is not
  // connected, with the wait until the next attempt ("Backend lost · retry 4 s"), and the reason in
  // its title. It stands in the place that the line leaves and is cut to it (WP-1.7S, S1).
  import { connectionLost, connectionPart } from '../lib/statusline'
  import { connection } from '../stores/connection.svelte'

  let now = $state(Date.now())
  const lost = $derived(connectionLost(connection.state))
  $effect(() => {
    if (!lost) return
    now = Date.now()
    const ticking = setInterval(() => (now = Date.now()), 500)
    return () => clearInterval(ticking)
  })
  const part = $derived(connectionPart(connection.state, now))
</script>

{#if lost}
  <span class="lost level {part.level}" title={part.title} data-testid="connection-lost"
    ><span class="text">{part.text}</span></span
  >
{/if}

<style>
  .lost {
    max-width: 100%;
    min-width: 0;
    height: 22px;
    padding: 0 8px;
    font-size: 12px;
    font-weight: 600;
    color: var(--error);
    border: 1px solid var(--error);
    border-radius: 999px;
  }
  /* The words alone are cut: the dot of the level stays. */
  .text {
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .lost.warn {
    color: var(--warn);
    border-color: var(--warn);
  }
</style>
