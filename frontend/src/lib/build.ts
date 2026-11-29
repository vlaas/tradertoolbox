/** Whether this page is of the build that the backend serves now (WP-1.3R part 3; the review of
 * 2026-11-28: a page of an older build was noticed only when the name of the wire changed).
 *
 * A build is named by the names of its files: Vite puts a hash of the content into each
 * (`assets/index-CDpEje_z.js`), and the document the backend serves lists them. So the page
 * compares the built files of its own document with those of the document served now. Nothing
 * else names a build: the backend's version is that of its Python package and does not change
 * with a build of the app.
 *
 * - The page asks each time its connection opens: a backend that was started again is the usual
 *   reason for a new build. A build put in place without a restart is noticed at the next opening.
 * - A page of the dev server has no built files and never reloads for this. A document without
 *   built files is not the app's (a proxy's page of an error), and says nothing.
 * - A reload at most once a minute, and never twice for the same names: if the reload did not
 *   bring that build, another one will not. */

/** The built files a document names, sorted: `assets/index-CDpEje_z.js`. */
export function builtFiles(html: string): string[] {
  const found = new Set<string>()
  for (const match of html.matchAll(/(?:src|href)\s*=\s*["'](?:\.?\/)?(assets\/[^"'?#]+)/g)) {
    found.add(match[1])
  }
  return [...found].sort()
}

/** The built files that this page was loaded with. */
export function ownFiles(page: Pick<Document, 'querySelectorAll'>): string[] {
  const found = new Set<string>()
  for (const element of page.querySelectorAll('script[src], link[rel="stylesheet"][href]')) {
    const name = element.getAttribute('src') ?? element.getAttribute('href') ?? ''
    const at = name.indexOf('assets/')
    if (at >= 0) found.add(name.slice(at).replace(/[?#].*$/, ''))
  }
  return [...found].sort()
}

/** The last reload for a build, as the page remembers it over the reload. */
export interface Reloaded {
  /** When, in milliseconds of `Date.now`; null for never. */
  at: number | null
  /** The names it was for. */
  names: string | null
}

/** The names to reload for, or null when the page stays: it is of the build served, or that
 * cannot be told, or the reload was tried already. */
export function reloadFor(
  own: readonly string[],
  served: readonly string[],
  last: Reloaded,
  now: number,
): string | null {
  if (own.length === 0 || served.length === 0) return null
  const names = served.join(' ')
  if (names === own.join(' ') || names === last.names) return null
  if (last.at !== null && now - last.at < 60_000) return null
  return names
}
