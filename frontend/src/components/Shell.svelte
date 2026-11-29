<script lang="ts">
  // The shell: top bar, the screen of the address, status bar. At laptop size the window does not
  // scroll and each area that can overflow scrolls on its own; below 1024 by 600 the areas stack
  // and the page scrolls as a whole (UI-08 base; proposal of WP-0.8).
  import { onDestroy } from 'svelte'
  import { screenFor } from '../lib/route'
  import { DEFAULT_SCREEN, SCREENS } from '../screens/registry'
  import { route, startRoute } from '../stores/route.svelte'
  import StatusBar from './StatusBar.svelte'
  import TopBar from './TopBar.svelte'

  // The address is read before anything is built: a window builds the screen of its address, with
  // that screen's subscriptions, and no other screen first (WP-1.3R part 3).
  onDestroy(startRoute(new Set(SCREENS.map((s) => s.id)), DEFAULT_SCREEN))
  const screen = $derived(screenFor(route.screen, SCREENS))
  $effect(() => {
    if (screen) document.title = `${screen.title} · Self-3-Trader`
  })
</script>

<div class="shell">
  <TopBar current={screen?.id ?? ''} />
  {#if screen}
    <main class="screen" aria-label={screen.title}>
      <screen.component />
    </main>
  {/if}
  <StatusBar />
</div>

<style>
  .shell {
    display: grid;
    grid-template-rows: auto 1fr auto;
    min-height: 100vh;
  }
  .screen {
    min-width: 0;
    padding: var(--gap);
  }
  @media (min-width: 1024px) and (min-height: 600px) {
    .shell {
      height: 100vh;
      overflow: hidden;
    }
    .screen {
      min-height: 0;
      overflow: hidden;
    }
  }
</style>
