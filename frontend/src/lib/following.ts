/** The rules of what a window follows (API-07, UI-01, UI-02; decided 2026-12-19, decisions 5, 6 and
 * 8 of the scope of WP-1.8, and 2026-12-20, the plan of part 3), as plain functions;
 * `stores/following.svelte.ts` applies them.
 *
 * - **Every window follows the shared symbol and its ticket, unless it is unlinked:** `link=off` in its
 *   address. An unlinked window keeps its own symbol and its own ticket (decided 2026-12-20, WP-1.8,
 *   part 3b, decision 1): nothing selected elsewhere moves it, and it writes no selection. Its address
 *   holds the id of its ticket, so that a reload finds it again (UI-02).
 * - **The address wins at the opening, and it moves nobody.** What the topic tells first is how things
 *   stand, and no choice. Without a symbol in its address a window takes the shared one; where
 *   nothing is shared the one this browser had last, and then SPY.
 * - **The next choice moves it:** the selection names another symbol, or another ticket, than when it
 *   was told last. A ticket that was deleted, a selection of nothing and the same one told again
 *   after a reconnect move nobody. */
import type { Params } from './route'

/** What the selection names; an empty text for nothing. */
export interface Told {
  symbol: string
  ticket: string
}

export const DEFAULT_SYMBOL = 'SPY'

/** A symbol as it was typed, or as an address has it. It is the broker's name of an instrument, an
 * opaque key: nothing in it is read (`BRK/B`, `/ES`). */
export function symbolOf(text: string | null | undefined): string {
  return (text ?? '').trim().toUpperCase().slice(0, 32)
}

export function isLinked(params: Params): boolean {
  return params.link !== 'off'
}

/** The symbol that a selection moves the windows to which follow; null where it is no choice. */
export function choiceOf(before: Told | null, now: Told): string | null {
  if (before === null || now.symbol === '') return null
  if (now.symbol !== before.symbol) return now.symbol
  return now.ticket !== '' && now.ticket !== before.ticket ? now.symbol : null
}

/** The symbol that a selection moves a window to: none for an unlinked window, which follows
 * nothing. */
export function choiceFor(linked: boolean, before: Told | null, now: Told): string | null {
  return linked ? choiceOf(before, now) : null
}

/** The ticket that the address of a window holds once its ticket is open: an unlinked window's own
 * (`shown`, null for none); a linked window none, since it follows the selection. */
export function heldTicket(linked: boolean, shown: string | null): string {
  return linked ? '' : (shown ?? '')
}

/** The symbol of a window whose address names none. `kept`: the browser's last one. */
export function openingSymbol(told: Told, kept: string | null): string {
  return told.symbol || symbolOf(kept) || DEFAULT_SYMBOL
}

/** Why a symbol that was chosen is not shown, for the box. */
export function notOpened(symbol: string, why: string): string {
  return `${symbol} was not opened: ${why}.`
}
