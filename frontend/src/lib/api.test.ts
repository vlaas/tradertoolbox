// The one rule of the REST calls (WP-1.3R part 3; the review of 2026-11-28): every call has a time
// limit, a 401 leads to the login screen, and a logout that failed says so. Against a `fetch` made
// by hand, on fake timers.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import {
  CALL_MS,
  CallFailed,
  chainTable,
  CHOICE_MS,
  type GridQuery,
  health,
  login,
  logout,
  logoutFailure,
  probeSession,
  symbolChoose,
  ticketGrid,
  watchlistCopy,
  watchlistReplace,
  whenUnauthenticated,
} from './api'

const GRID: GridQuery = { low: 5900, high: 6100, prices: 2, dates: 1, shift: 0 }

type Fetch = (path: string, init?: RequestInit) => Promise<Response>

const json = (status: number, body: unknown): Response =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })

/** A backend that takes the request and never answers; it ends when the caller gives up. */
const silent: Fetch = (_, init) =>
  new Promise((_, reject) => {
    init?.signal?.addEventListener('abort', () => reject(new DOMException('aborted', 'AbortError')))
  })

let out = 0

beforeEach(() => {
  vi.useFakeTimers()
  out = 0
  whenUnauthenticated(() => (out += 1))
})

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

async function failure(call: Promise<unknown>): Promise<CallFailed> {
  try {
    await call
  } catch (e) {
    if (e instanceof CallFailed) return e
    throw e
  }
  throw new Error('the call did not fail')
}

describe('a call', () => {
  it('that is not answered ends after 10 s, as a call that failed', async () => {
    vi.stubGlobal('fetch', silent)
    const failed = failure(health())
    await vi.advanceTimersByTimeAsync(CALL_MS - 1)
    let settled = false
    void failed.then(() => (settled = true))
    await vi.advanceTimersByTimeAsync(0)
    expect(settled).toBe(false)
    await vi.advanceTimersByTimeAsync(1)
    const e = await failed
    expect([e.status, e.code, e.message]).toEqual([
      0,
      'timeout',
      'the backend did not answer in 10 s',
    ])
  })

  it('whose answer stops in the middle ends after 10 s too', async () => {
    const fetch: Fetch = async (_, init) => {
      const body = new ReadableStream({
        start(control) {
          init?.signal?.addEventListener('abort', () => control.error(new Error('aborted')))
        },
      })
      return new Response(body, { status: 200 })
    }
    vi.stubGlobal('fetch', fetch)
    const failed = failure(health())
    await vi.advanceTimersByTimeAsync(CALL_MS)
    expect((await failed).code).toBe('timeout')
  })

  it('that the backend does not take says so at once', async () => {
    vi.stubGlobal('fetch', () => Promise.reject(new TypeError('Failed to fetch')))
    const e = await failure(health())
    expect([e.status, e.code]).toEqual([0, 'unreachable'])
  })

  it('whose answer is no JSON says that it could not be read', async () => {
    vi.stubGlobal('fetch', async () => new Response('<html>', { status: 200 }))
    const e = await failure(health())
    expect([e.status, e.code]).toEqual([200, 'unreadable'])
  })

  it('that only reads ends when the one who asked has left, at once and without a word', async () => {
    // WP-1.8, part 3: the page ends what it asked of a ticket that it leaves.
    vi.stubGlobal('fetch', silent)
    const leaving = new AbortController()
    const failed = failure(ticketGrid('a', GRID, leaving.signal))
    await vi.advanceTimersByTimeAsync(100)
    leaving.abort()
    const e = await failed
    expect([e.status, e.code]).toEqual([0, 'ended'])
    expect(vi.getTimerCount()).toBe(0)
    expect(out).toBe(0)
    // Asked after that it ends too, whatever the answer would have been.
    vi.stubGlobal('fetch', async () => json(401, { code: 'unauthenticated', message: 'no' }))
    expect((await failure(ticketGrid('a', GRID, leaving.signal))).code).toBe('ended')
    expect(vi.getTimerCount()).toBe(0)
  })

  it('with a limit of its own ends after that: the choice of a symbol, 20 s', async () => {
    vi.stubGlobal('fetch', silent)
    const failed = failure(symbolChoose('NOPE'))
    let settled = false
    void failed.then(() => (settled = true))
    await vi.advanceTimersByTimeAsync(CHOICE_MS - 1)
    expect(settled).toBe(false)
    await vi.advanceTimersByTimeAsync(1)
    expect((await failed).message).toBe('the backend did not answer in 20 s')
  })

  it('answered in time leaves no timer behind', async () => {
    vi.stubGlobal('fetch', async () => json(200, { version: '0.0.1' }))
    expect(await health()).toEqual({ version: '0.0.1' })
    expect(vi.getTimerCount()).toBe(0)
  })
})

describe('the table of an expiration', () => {
  it('is asked by its key and comes as bytes, under the rule of every call', async () => {
    const asked: string[] = []
    vi.stubGlobal('fetch', async (path: string) => {
      asked.push(path)
      return new Response(new Uint8Array([1, 2, 3]), { status: 200 })
    })
    const bytes = await chainTable('SPX', 'SPXW:2026-12-18')
    expect([...new Uint8Array(bytes)]).toEqual([1, 2, 3])
    expect(asked).toEqual(['/api/chain?underlying=SPX&expiration=SPXW%3A2026-12-18'])
    expect(vi.getTimerCount()).toBe(0)
    // A symbol is an opaque key: its slash is no part of a path (WP-1.8).
    await chainTable('BRK/B', 'BRKB:2026-12-18')
    expect(asked[1]).toBe('/api/chain?underlying=BRK%2FB&expiration=BRKB%3A2026-12-18')

    vi.stubGlobal('fetch', async () => json(404, { code: 'chain', message: 'no such expiration' }))
    const e = await failure(chainTable('SPX', 'X:2026-12-18'))
    expect([e.status, e.code, e.message]).toEqual([404, 'chain', 'no such expiration'])

    vi.stubGlobal('fetch', async () => json(401, { code: 'unauthenticated', message: 'no' }))
    await failure(chainTable('SPX', 'SPXW:2026-12-18'))
    expect(out).toBe(1)

    vi.stubGlobal('fetch', silent)
    const late = failure(chainTable('SPX', 'SPXW:2026-12-18'))
    await vi.advanceTimersByTimeAsync(CALL_MS)
    expect((await late).code).toBe('timeout')
  })
})

describe('an edit of a watchlist', () => {
  it('sends its entries as symbol and kind alone: no mark that the page does not show', async () => {
    const asked: [string, unknown][] = []
    vi.stubGlobal('fetch', async (path: string, init?: RequestInit) => {
      asked.push([`${init?.method} ${path}`, JSON.parse(String(init?.body))])
      return json(200, {})
    })
    // As the page holds them: a row with what it needs to draw, and the answer of an edit before.
    const entries = [
      { symbol: 'BRK/B', kind: 'equity', quoted: true },
      { symbol: '/ES', kind: 'future', collect_open_interest: false },
    ]
    await watchlistReplace('a1', 3, 'Core', entries)
    expect(asked).toEqual([
      [
        'PUT /api/watchlists/a1',
        {
          revision: 3,
          name: 'Core',
          entries: [
            { symbol: 'BRK/B', kind: 'equity' },
            { symbol: '/ES', kind: 'future' },
          ],
        },
      ],
    ])
  })

  it('that asks the broker, the copy of a list, has the time of a choice', async () => {
    vi.stubGlobal('fetch', silent)
    const late = failure(watchlistCopy('Core'))
    await vi.advanceTimersByTimeAsync(CALL_MS)
    expect(vi.getTimerCount()).toBe(1)
    await vi.advanceTimersByTimeAsync(CHOICE_MS - CALL_MS)
    expect((await late).code).toBe('timeout')
  })
})

describe('an answer of 401', () => {
  const refused: Fetch = async () => json(401, { code: 'unauthenticated', message: 'log in first' })

  it('to any call leads to the login screen', async () => {
    vi.stubGlobal('fetch', refused)
    const e = await failure(health())
    expect([e.status, e.code, e.message]).toEqual([401, 'unauthenticated', 'log in first'])
    expect(out).toBe(1)
  })

  it('to the login is a wrong password, and to the question for the session an answer', async () => {
    vi.stubGlobal('fetch', refused)
    expect((await failure(login('x'))).status).toBe(401)
    expect(await probeSession()).toBe('out')
    expect(out).toBe(0)
  })
})

describe('the question for the session', () => {
  it('is in, out, or no answer; no answer too when none comes in 10 s', async () => {
    vi.stubGlobal('fetch', async () => json(200, {}))
    expect(await probeSession()).toBe('in')
    vi.stubGlobal('fetch', async () => json(503, {}))
    expect(await probeSession()).toBe('unreachable')
    vi.stubGlobal('fetch', silent)
    const asked = probeSession()
    await vi.advanceTimersByTimeAsync(CALL_MS)
    expect(await asked).toBe('unreachable')
  })
})

describe('a logout', () => {
  it('that the backend took, or that found no session, is a logout', async () => {
    vi.stubGlobal('fetch', async () => new Response(null, { status: 204 }))
    await logout()
    expect(logoutFailure(null)).toBeNull()
    expect(logoutFailure(new CallFailed(401, 'unauthenticated', 'log in first'))).toBeNull()
  })

  it('that failed says so: the session is still there', () => {
    const failed = new CallFailed(0, 'unreachable', 'the backend does not answer')
    expect(logoutFailure(failed)).toBe(
      'The logout failed: the backend does not answer. The session is still open.',
    )
    expect(logoutFailure(new Error('x'))).toBe('The logout failed: x. The session is still open.')
  })
})
