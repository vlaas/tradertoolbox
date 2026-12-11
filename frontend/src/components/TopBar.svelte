<script lang="ts">
  // The top line: the header of every screen window (WP-1.7S, S1; product definition 6.3,
  // "Decided 2026-12-11"). Left to right:
  //
  // - **"☰ Workbench"**, the menu of the screens, which names the current one. Each screen opens
  //   here or in a window of its own (UI-01; the owner, 2026-12-11: a window, not a tab). The
  //   name of the application stands at the head of the menu and in the window's title (the
  //   owner, 2026-12-11: it gave its room to the line).
  // - **The screen's own controls**, lent by the screen (`stores/topline.svelte.ts`): on the
  //   workbench the symbol box, the last price, the kind and the chain's state. The bar imports
  //   no store of a screen.
  // - **The loss of the connection** (UI-05), in the place that the line has left: that place is
  //   the line's spacer, so the mark moves nothing when it comes, and it is cut to its room with
  //   its whole sentence in its title.
  // - The choice of time, "ET ▾" (UI-12); the mark of GEN-11; the account's nickname (GEN-03) as
  //   the menu that holds Log out.
  //
  // Below laptop size the line wraps, and the screen's controls take a row of their own.
  import { hashOf } from '../lib/route'
  import { SCREENS } from '../screens/registry'
  import { route } from '../stores/route.svelte'
  import { logOut, session } from '../stores/session.svelte'
  import { status } from '../stores/status.svelte'
  import { topLine } from '../stores/topline.svelte'
  import ConnectionMark from './ConnectionMark.svelte'
  import PopupButton from './PopupButton.svelte'
  import SourceMark from './SourceMark.svelte'
  import TimePicker from './TimePicker.svelte'

  let { current }: { current: string } = $props()
  const account = $derived(status.current?.account ?? '')
  const title = $derived(SCREENS.find((screen) => screen.id === current)?.title ?? 'Screens')

  /** The address of a screen: the current one keeps its parameters, so that it shows the same. */
  function addressOf(id: string): string {
    return hashOf(id, id === current ? route.params : {})
  }

  /** A window of its own at the size of this one; it builds only the screen of its address
   * (`Shell.svelte`). Without an opener: it is a window of the session, not of this page. */
  function openWindow(id: string): void {
    const address = new URL(addressOf(id), location.href).href
    window.open(address, '_blank', `noopener,width=${outerWidth},height=${outerHeight}`)
  }

  async function out(close: (refocus?: boolean) => void): Promise<void> {
    await logOut()
    if (!session.logoutError) close(false)
  }
</script>

<header class="topbar">
  <PopupButton testid="screens" label="Screens: {title}">
    {#snippet trigger()}<span aria-hidden="true">☰</span>{title}{/snippet}
    {#snippet children(close)}
      <p class="app">Self-3-Trader</p>
      <div role="menu" aria-label="Screens">
        {#each SCREENS as screen (screen.id)}
          <div class="pair" role="group" aria-label={screen.title}>
            <a
              role="menuitem"
              tabindex="-1"
              href={addressOf(screen.id)}
              aria-current={screen.id === current ? 'page' : undefined}
              onclick={() => close()}>{screen.title}</a
            >
            <button
              type="button"
              role="menuitem"
              tabindex="-1"
              class="window"
              aria-label="Open {screen.title} in a new window"
              title="Open {screen.title} in a new window"
              onclick={() => {
                openWindow(screen.id)
                close(false)
              }}
            >
              <svg aria-hidden="true" width="13" height="13" viewBox="0 0 24 24">
                <path
                  d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"
                />
              </svg>
            </button>
          </div>
        {/each}
      </div>
    {/snippet}
  </PopupButton>
  <div class="controls">{@render topLine.controls?.()}</div>
  <div class="lost"><ConnectionMark /></div>
  <TimePicker />
  <SourceMark where="top" />
  <PopupButton
    testid="account-menu"
    label="Account {account}"
    title={session.logoutError || undefined}
  >
    {#snippet trigger()}<span class:failed={session.logoutError} data-testid="account"
        >{account || 'Account'}</span
      ><span aria-hidden="true" class="caret">▾</span>{/snippet}
    {#snippet children(close)}
      <div role="menu" aria-label="Account">
        <button type="button" role="menuitem" tabindex="-1" onclick={() => void out(close)}
          >Log out</button
        >
      </div>
      {#if session.logoutError}
        <p class="error-text" role="alert" data-testid="logout-error">{session.logoutError}</p>
      {/if}
    {/snippet}
  </PopupButton>
</header>

<style>
  .topbar {
    display: flex;
    align-items: center;
    gap: var(--space-4);
    height: var(--bar-h);
    min-width: 0;
    padding: 0 var(--space-4);
    background: var(--panel);
    border-bottom: 1px solid var(--border);
  }
  /* What the screen lends: it gives way before the marks on the right do. */
  .controls {
    display: flex;
    flex: 0 1 auto;
    align-items: center;
    gap: var(--space-4);
    min-width: 0;
  }
  .controls:empty {
    display: none;
  }
  /* The place of the loss of the connection: what the line leaves. */
  .lost {
    display: flex;
    flex: 1 1 0;
    justify-content: flex-end;
    min-width: 0;
  }
  .caret {
    color: var(--muted);
    font-size: 10px;
  }
  .failed {
    text-decoration: underline wavy var(--error);
  }
  .app {
    margin: 0 0 var(--space-3);
    padding: 0 var(--space-3);
    font-size: 14px;
    font-weight: 600;
    letter-spacing: 0.02em;
  }
  .pair {
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto;
    gap: var(--space-2);
  }
  .pair [aria-current='page'] {
    font-weight: 600;
    border-left: 2px solid var(--accent);
  }
  .window {
    justify-content: center;
    width: 30px;
    color: var(--muted);
  }
  svg {
    fill: none;
    stroke: currentColor;
    stroke-width: 2;
    stroke-linecap: round;
    stroke-linejoin: round;
  }
  .error-text {
    max-width: 300px;
    margin: var(--space-3) 0 0;
    padding: var(--space-2) var(--space-3);
    border-left: 3px solid var(--error);
  }
  /* Below laptop size the line wraps: the screen's controls take a row of their own. */
  @media not ((min-width: 1024px) and (min-height: 600px)) {
    .topbar {
      flex-wrap: wrap;
      height: auto;
      min-height: var(--bar-h);
      padding-block: var(--space-2);
      row-gap: var(--space-2);
    }
    .controls {
      flex: 1 1 100%;
      flex-wrap: wrap;
      order: 1;
    }
  }
</style>
