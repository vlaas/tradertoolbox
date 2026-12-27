<script lang="ts">
  // The top line: the header of every screen window (WP-1.7S, S1; product definition 6.3,
  // "Decided 2026-12-11"). Left to right:
  //
  // - **"☰ Self-3-Trader Workbench"**, the menu of the screens: the application's name and the
  //   screen shown (the owner, 2026-12-11, at the look of S1 and S2: the name stays at the top
  //   left). Each screen opens here or in a window of its own (UI-01; the owner, 2026-12-11: a
  //   window, not a tab).
  // - **The screen's own controls**, lent by the screen (`stores/topline.svelte.ts`): on the
  //   workbench the symbol box, the quote of the symbol and the chain's state. The bar imports no
  //   store of a screen.
  // - **The loss of the connection** (UI-05), in the place that the line has left: that place is
  //   the line's spacer, so the mark moves nothing when it comes, and it is cut to its room with
  //   its whole sentence in its title.
  // - **An edit of a watchlist that was not made** after its screen was left is said in a pop-up under the
  //   menu of the screens (`EditSaid`; WP-1.8R, session 2): it takes no place of the line. So is **an edit
  //   of a ticket that still waited when the workbench was left** (session 3; `stores/benchsaid.svelte.ts`).
  //   Each is said until it is closed or its screen is shown again, with a way to that screen.
  // - The choice of time, "ET ▾" (UI-12), and the account's nickname (GEN-03) as the menu that
  //   holds Log out. The mark of GEN-11 stands in the status bar alone (the owner, 2026-12-11: in
  //   the line it said the same twice).
  //
  // Below laptop size the line wraps where its room ends, from its end: the time and the account
  // go first, then the screen's controls. Below 1024 px of width the controls are items of the line
  // themselves, so that a screen can give a part of them a row of its own, under the buttons (the
  // workbench its quote; the owner, 2026-12-26).
  import { hashOf } from '../lib/route'
  import { SCREENS } from '../screens/registry'
  import { benchSaid } from '../stores/benchsaid.svelte'
  import { backTo, route } from '../stores/route.svelte'
  import { logOut, session } from '../stores/session.svelte'
  import { status } from '../stores/status.svelte'
  import { listEdits } from '../stores/listedits.svelte'
  import { topLine } from '../stores/topline.svelte'
  import ConnectionMark from './ConnectionMark.svelte'
  import PopupButton from './PopupButton.svelte'
  import TimePicker from './TimePicker.svelte'
  import EditSaid, { type Saying } from './watchlists/EditSaid.svelte'

  let { current }: { current: string } = $props()
  let bar = $state<HTMLElement>()
  const account = $derived(status.current?.account ?? '')
  const title = $derived(SCREENS.find((screen) => screen.id === current)?.title ?? 'Screens')

  /** The address of a screen: the current one keeps its parameters, so that it shows the same, and
   * an unlinked window finds its workbench as it left it. */
  function addressOf(id: string): string {
    return hashOf(id, id === current ? route.params : backTo(id))
  }

  /** What was not made on a screen that is not shown, for the pop-up under the line. */
  const sayings = $derived.by(() => {
    const found: Saying[] = []
    if (listEdits.topic === null && listEdits.said.length) {
      found.push({
        key: 'lists',
        words: listEdits.said.join(' '),
        calm: listEdits.calm,
        href: hashOf('watchlists', { list: listEdits.about }),
        way: listEdits.about ? 'Show the list' : 'Show the watchlists',
        close: () => listEdits.close(),
      })
    }
    if (current !== 'workbench' && benchSaid.said !== null) {
      found.push({
        key: 'workbench',
        words: benchSaid.said,
        calm: false,
        href: addressOf('workbench'),
        way: 'Show the workbench',
        close: () => benchSaid.close(),
      })
    }
    return found
  })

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

<header bind:this={bar} class="topbar">
  <PopupButton testid="screens" title="The screens: here or in a new window">
    {#snippet trigger()}<span aria-hidden="true">☰</span><span class="app">Self-3-Trader</span
      ><span class="screen">{title}</span>{/snippet}
    {#snippet children(close)}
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
  <div class="right">
    <TimePicker />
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
  </div>
</header>
{#if sayings.length}
  <EditSaid {sayings} anchor={() => bar?.querySelector<HTMLElement>('[data-testid="screens"]')} />
{/if}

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
  .right {
    display: flex;
    flex: none;
    align-items: center;
    gap: var(--space-4);
    margin-left: auto;
  }
  .caret {
    color: var(--muted);
    font-size: 10px;
  }
  .failed {
    text-decoration: underline wavy var(--error);
  }
  .app {
    font-size: 14px;
    font-weight: 600;
    letter-spacing: 0.02em;
  }
  /* The screen shown, after the name: set apart by a line. */
  .screen {
    padding-left: var(--space-3);
    border-left: 1px solid var(--border);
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
  /* Below laptop size the line wraps where its room ends (the owner, 2026-12-11: not before):
     the time and the account first, then the screen's controls, which wrap among themselves.
     The loss of the connection takes its own width there. */
  @media not ((min-width: 1024px) and (min-height: 600px)) {
    .topbar {
      flex-wrap: wrap;
      height: auto;
      min-height: var(--bar-h);
      padding-block: var(--space-2);
      row-gap: var(--space-2);
    }
    .controls {
      flex-wrap: wrap;
    }
    .lost {
      flex-basis: auto;
    }
  }
  @media (width < 1024px) {
    .controls:not(:empty) {
      display: contents;
    }
  }
</style>
