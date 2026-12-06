/** What the live rule needs now (UI-05; `lib/live.ts`), for the base of the topic stores.
 *
 * The basis is made of the connection's phase and of the topic `status`. The status store is a
 * topic store itself, so the base cannot import it: the status store gives its basis here
 * (`provideBasis`), and the base reads it (`liveBasis`). Before that, nothing is live. */
import { type LiveBasis, NOTHING_LIVE } from '../lib/live'

let source: () => LiveBasis = () => NOTHING_LIVE

/** For the status store alone: how the basis is read. What it reads is state, so a screen that
 * asks the rule is drawn again when the basis changes. */
export function provideBasis(read: () => LiveBasis): void {
  source = read
}

export function liveBasis(): LiveBasis {
  return source()
}
