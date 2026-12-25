/** The screen of the address and its parameters (UI-01 base). An address that names no screen is
 * replaced by the default one, without a step in the history. The address is read before anything
 * is built, so a window builds the screen of its address and no other (WP-1.3R part 3). */
import { isLinked } from '../lib/following'
import { hashOf, type Params, paramsOf, screenOf } from '../lib/route'

class RouteStore {
  /** Empty until `startRoute` has read the address. */
  screen = $state('')
  /** The parameters of the screen, as the address has them. */
  params = $state.raw<Params>({})
}

export const route = new RouteStore()

/** The parameters of each screen as this window left it. */
const left = new Map<string, Params>()

/** What the menu of the screens leads back to: an unlinked window stands on its own also after it
 * showed another screen (decided 2026-12-20). A linked one has no parameters there, and takes the
 * symbol that is shared by then. The screen "Watchlists" follows nothing: it comes back with the list
 * this window showed (decided 2026-12-23). */
export function backTo(screen: string): Params {
  const params = left.get(screen) ?? {}
  return screen !== 'watchlists' && isLinked(params) ? {} : params
}

/** Reads the address now, and again whenever it changes. Returns what ends that. */
export function startRoute(known: ReadonlySet<string>, fallback: string): () => void {
  const sync = () => {
    const screen = screenOf(location.hash, known)
    if (screen === null) history.replaceState(history.state, '', hashOf(fallback))
    if (route.screen !== '') left.set(route.screen, route.params)
    route.screen = screen ?? fallback
    route.params = screen === null ? {} : paramsOf(location.hash)
  }
  sync()
  addEventListener('hashchange', sync)
  return () => removeEventListener('hashchange', sync)
}

/** Sets parameters of the screen shown, in the address too, without a step in the history: the
 * address always says what the window shows. An empty text takes a parameter away.
 *
 * **Nothing is written while the address names another screen** (WP-1.8R, session 3). The browser has
 * then gone back or forward, and `hashchange` has not come yet: a screen that wrote its parameters in
 * that moment put its own address over the entry that was gone to, and the window stayed where it was. */
export function setParams(change: Params): void {
  if (screenOf(location.hash, new Set([route.screen])) === null) return
  const params = Object.fromEntries(
    Object.entries({ ...route.params, ...change }).filter(([, text]) => text !== ''),
  )
  route.params = params
  history.replaceState(history.state, '', hashOf(route.screen, params))
}
