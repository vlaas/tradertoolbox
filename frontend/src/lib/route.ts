/** The address of a screen (UI-01 base): `#/<screen>`, and the screen's parameters after a
 * question mark: `#/status?symbols=SPY,SPX`. The login is no address: it stands in for the screen
 * of the address until there is a session, so that the address survives it, parameters and all.
 *
 * The parameters are what a window needs to show the same thing again: a window that is opened
 * from an address, or reloaded, builds its own screen from them and nothing else (WP-1.3R part 3;
 * the review of 2026-11-28). A parameter is a name and a text. Names that a screen does not know
 * are kept. */

export type Params = Readonly<Record<string, string>>

/** The screen an address names, or null when it names none of `known`. */
export function screenOf(hash: string, known: ReadonlySet<string>): string | null {
  const id = hash.replace(/^#\/?/, '').split(/[/?]/, 1)[0]
  return known.has(id) ? id : null
}

/** The parameters of an address; none when it has none. A name that comes twice counts once,
 * with its last text. */
export function paramsOf(hash: string): Params {
  const at = hash.indexOf('?')
  if (at < 0) return {}
  const params: Record<string, string> = {}
  for (const [name, text] of new URLSearchParams(hash.slice(at + 1))) {
    if (name) params[name] = text
  }
  return params
}

/** The address of a screen with its parameters. A comma stays a comma, so that a list reads as
 * one; a parameter without a text is left out. */
export function hashOf(screen: string, params: Params = {}): string {
  const parts = Object.entries(params)
    .filter(([, text]) => text !== '')
    .map(([name, text]) => `${encodeURIComponent(name)}=${encode(text)}`)
  return parts.length ? `#/${screen}?${parts.join('&')}` : `#/${screen}`
}

function encode(text: string): string {
  return encodeURIComponent(text).replace(/%2C/gi, ',')
}

/** The screen to build for the screen of the address: that one, and none while the address has
 * not been read. Never another screen in its place: a window builds only its own screen, with
 * that screen's subscriptions and no others. */
export function screenFor<S extends { id: string }>(id: string, screens: readonly S[]): S | null {
  return screens.find((screen) => screen.id === id) ?? null
}
