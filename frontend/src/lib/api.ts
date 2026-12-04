/** The REST calls of the app, typed by the schema generated from the backend (API-02). No type
 * here is written by hand. The text of an error is the backend's `ApiError`.
 *
 * One rule for every call (WP-1.3R part 3; the review of 2026-11-28):
 *
 * - A call has a time limit of 10 s, for the answer and for its body. A browser sets none.
 * - An answer of 401 means this browser has no session: the app goes to the login screen, by the
 *   hook of `whenUnauthenticated`. Two calls are left out, because a 401 is their plain answer:
 *   the login (a wrong password) and the question for the session.
 * - A call that did not succeed throws `CallFailed`; nothing else is thrown. */
import type { components, paths } from '../gen/api'

export type Health = components['schemas']['Health']
export type Features = components['schemas']['FeaturesReport']
export type SessionReport = components['schemas']['SessionReport']
export type ApiError = components['schemas']['ApiError']

type LoginBody = paths['/api/login']['post']['requestBody']['content']['application/json']

/** The answer of a call that did not succeed: the status (0 when the backend did not answer),
 * the backend's error, and the wait it asked for. */
export class CallFailed extends Error {
  readonly status: number
  readonly code: string
  readonly retryAfterS: number | null

  constructor(status: number, code: string, message: string, retryAfterS: number | null = null) {
    super(message)
    this.status = status
    this.code = code
    this.retryAfterS = retryAfterS
  }
}

export const CALL_MS = 10_000

let unauthenticated: () => void = () => {}

/** What an answer of 401 does. The session store sets it: the login screen, with the reason. */
export function whenUnauthenticated(hook: () => void): void {
  unauthenticated = hook
}

interface Call extends RequestInit {
  /** A 401 is this call's plain answer and not the end of a session. */
  own401?: boolean
  /** The answer is not JSON: its bytes are given as they come (the bulk snapshots, API-06). */
  bytes?: boolean
}

async function call<T>(
  path: string,
  { own401 = false, bytes = false, ...init }: Call = {},
): Promise<T> {
  const limit = new AbortController()
  const timer = setTimeout(() => limit.abort(), CALL_MS)
  let status = 0
  try {
    const answer = await fetch(path, { cache: 'no-store', ...init, signal: limit.signal })
    status = answer.status
    if (answer.ok) {
      if (answer.status === 204) return undefined as T
      return (bytes ? await answer.arrayBuffer() : await answer.json()) as T
    }
    let error: ApiError = { code: 'http', message: `HTTP ${answer.status}` }
    try {
      error = (await answer.json()) as ApiError
    } catch {
      if (limit.signal.aborted) throw new Error('late')
      // not the backend's error: keep the status
    }
    if (answer.status === 401 && !own401) unauthenticated()
    const retry = Number(answer.headers.get('retry-after'))
    throw new CallFailed(answer.status, error.code, error.message, retry > 0 ? retry : null)
  } catch (e) {
    if (e instanceof CallFailed) throw e
    if (limit.signal.aborted) {
      throw new CallFailed(0, 'timeout', 'the backend did not answer in 10 s')
    }
    if (status !== 0) {
      throw new CallFailed(status, 'unreadable', 'the answer of the backend could not be read')
    }
    throw new CallFailed(0, 'unreachable', 'the backend does not answer')
  } finally {
    clearTimeout(timer)
  }
}

export function login(password: string): Promise<SessionReport> {
  const body: LoginBody = { password }
  return call('/api/login', {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify(body),
    own401: true,
  })
}

export function logout(): Promise<void> {
  return call('/api/logout', { method: 'POST', own401: true })
}

/** Reports that the person touched the page: the one use of a session (`lib/activity.ts`). */
export function useSession(): Promise<SessionReport> {
  return call('/api/session/use', { method: 'POST' })
}

/** What to say when a logout ended with `e` (null: it did not fail), or null when it counts as a
 * logout: the backend took it, or it found no session. Else the session is still there, and so
 * is the cookie: the page must not say "logged out". */
export function logoutFailure(e: unknown): string | null {
  if (e === null || (e instanceof CallFailed && e.status === 401)) return null
  const why = e instanceof Error ? e.message : String(e)
  return `The logout failed: ${why}. The session is still open.`
}

/** Asks the backend whether this browser has a session: there is one, there is none, or no answer
 * (in 10 s). */
export async function probeSession(): Promise<'in' | 'out' | 'unreachable'> {
  try {
    await call<SessionReport>('/api/session', { own401: true })
    return 'in'
  } catch (e) {
    return e instanceof CallFailed && e.status === 401 ? 'out' : 'unreachable'
  }
}

const CHAIN_TABLE = '/api/chain/{underlying}/{expiration}' satisfies keyof paths

/** A whole expiration of an underlying, every listed strike, as an Arrow IPC stream (API-06):
 * `lib/chain/table.ts` reads it. `expiration` is the key of the expiration, `SPXW:2026-12-18`.
 * The route asks the broker for nothing of its own. */
export function chainTable(underlying: string, expiration: string): Promise<ArrayBuffer> {
  const path = CHAIN_TABLE.replace('{underlying}', encodeURIComponent(underlying)).replace(
    '{expiration}',
    encodeURIComponent(expiration),
  )
  return call(path, { bytes: true })
}

export function health(): Promise<Health> {
  return call('/api/health')
}

export function features(): Promise<Features> {
  return call('/api/features')
}
