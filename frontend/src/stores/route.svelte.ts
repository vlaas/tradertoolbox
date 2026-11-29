/** The screen of the address and its parameters (UI-01 base). An address that names no screen is
 * replaced by the default one, without a step in the history. The address is read before anything
 * is built, so a window builds the screen of its address and no other (WP-1.3R part 3). */
import { hashOf, type Params, paramsOf, screenOf } from '../lib/route'

class RouteStore {
  /** Empty until `startRoute` has read the address. */
  screen = $state('')
  /** The parameters of the screen, as the address has them. */
  params = $state.raw<Params>({})
}

export const route = new RouteStore()

/** Reads the address now, and again whenever it changes. Returns what ends that. */
export function startRoute(known: ReadonlySet<string>, fallback: string): () => void {
  const sync = () => {
    const screen = screenOf(location.hash, known)
    if (screen === null) history.replaceState(history.state, '', hashOf(fallback))
    route.screen = screen ?? fallback
    route.params = screen === null ? {} : paramsOf(location.hash)
  }
  sync()
  addEventListener('hashchange', sync)
  return () => removeEventListener('hashchange', sync)
}

/** Sets parameters of the screen shown, in the address too, without a step in the history: the
 * address always says what the window shows. An empty text takes a parameter away. */
export function setParams(change: Params): void {
  const params = Object.fromEntries(
    Object.entries({ ...route.params, ...change }).filter(([, text]) => text !== ''),
  )
  route.params = params
  history.replaceState(history.state, '', hashOf(route.screen, params))
}
