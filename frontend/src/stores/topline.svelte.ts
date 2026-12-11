/** The screen's own controls in the top line (WP-1.7S, S1; product definition 6.3, "Decided
 * 2026-12-11"). A screen lends them to the top line while it is shown: on the workbench the symbol
 * box, the last price, the kind and the chain's state. The top bar renders what is lent and knows
 * nothing of the screen's stores. */
import type { Snippet } from 'svelte'

class TopLine {
  /** What the shown screen lends; null for nothing (the Status screen). */
  controls = $state.raw<Snippet | null>(null)
}

export const topLine = new TopLine()

/** Lends `controls` to the top line. Returns what gives them back; a later loan is kept. */
export function lend(controls: Snippet): () => void {
  topLine.controls = controls
  return () => {
    if (topLine.controls === controls) topLine.controls = null
  }
}
