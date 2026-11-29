// A page of another build than the backend serves reloads (WP-1.3R part 3): the rule, on the
// document that Vite builds.
import { describe, expect, it } from 'vitest'
import { builtFiles, ownFiles, reloadFor } from './build'

const document = (script: string, style: string) => `<!doctype html>
<html lang="en">
  <head>
    <meta charset="UTF-8" />
    <title>Self-3-Trader</title>
    <script type="module" crossorigin src="./assets/${script}"></script>
    <link rel="stylesheet" crossorigin href="./assets/${style}">
  </head>
  <body><div id="app"></div></body>
</html>`

const OWN = ['assets/index-CDpEje_z.js', 'assets/index-DUgvTsEY.css']
const NEVER = { at: null, names: null }

describe('the built files of a document', () => {
  it('are the scripts and stylesheets below assets/, sorted', () => {
    expect(builtFiles(document('index-CDpEje_z.js', 'index-DUgvTsEY.css'))).toEqual(OWN)
    expect(
      builtFiles('<script src="/assets/a.js?v=1"></script><link href=\'assets/b.css\'>'),
    ).toEqual(['assets/a.js', 'assets/b.css'])
  })

  it('are none in the document of the dev server, and none in a page of an error', () => {
    expect(builtFiles('<script type="module" src="/src/main.ts"></script>')).toEqual([])
    expect(builtFiles('<html><body>502 Bad Gateway</body></html>')).toEqual([])
  })

  it('of this page are read from its elements', () => {
    const element = (name: string, value: string) => ({
      getAttribute: (asked: string) => (asked === name ? value : null),
    })
    const page = {
      querySelectorAll: () => [
        element('src', 'http://127.0.0.1:8740/assets/index-CDpEje_z.js'),
        element('href', './assets/index-DUgvTsEY.css'),
        element('src', '/src/main.ts'),
      ],
    }
    expect(ownFiles(page as unknown as Document)).toEqual(OWN)
  })
})

describe('a page reloads', () => {
  const newer = ['assets/index-Newer000.js', 'assets/index-DUgvTsEY.css']

  it('when the backend serves other built files than its own', () => {
    expect(reloadFor(OWN, newer, NEVER, 0)).toBe(newer.join(' '))
  })

  it('not when they are its own', () => {
    expect(reloadFor(OWN, [...OWN], NEVER, 0)).toBeNull()
  })

  it('not when it cannot tell: the dev server, or a document that is not the app’s', () => {
    expect(reloadFor([], newer, NEVER, 0)).toBeNull()
    expect(reloadFor(OWN, [], NEVER, 0)).toBeNull()
  })

  it('at most once a minute, and never twice for the same names', () => {
    const other = ['assets/index-Other000.js']
    expect(reloadFor(OWN, newer, { at: 1000, names: other.join(' ') }, 60_999)).toBeNull()
    expect(reloadFor(OWN, newer, { at: 1000, names: other.join(' ') }, 61_000)).not.toBeNull()
    expect(reloadFor(OWN, newer, { at: 1000, names: newer.join(' ') }, 10_000_000)).toBeNull()
  })
})
