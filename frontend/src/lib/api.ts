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
export type TicketRecord = components['schemas']['TicketRecord']
export type TicketBody = components['schemas']['BodyRecord']
export type TicketLeg = components['schemas']['LegRecord']
export type SelectionRecord = components['schemas']['SelectionRecord']
export type SavedRecord = components['schemas']['SavedRecord']
export type GridQuery = components['schemas']['GridQuery']
export type GridRecord = components['schemas']['GridRecord']
export type GridFloor = components['schemas']['GridFloor']
export type BelowQuery = components['schemas']['BelowQuery']
export type BelowRecord = components['schemas']['BelowRecord']
export type BelowColumn = components['schemas']['BelowColumn']

type LoginBody = paths['/api/login']['post']['requestBody']['content']['application/json']
type CreateBody = paths['/api/tickets']['post']['requestBody']['content']['application/json']
type ReplaceBody =
  paths['/api/tickets/{ticket_id}']['put']['requestBody']['content']['application/json']
type LoadBody =
  paths['/api/tickets/{ticket_id}/load']['post']['requestBody']['content']['application/json']
type TicketList = paths['/api/tickets']['get']['responses'][200]['content']['application/json']
type SavedList = paths['/api/saved-tickets']['get']['responses'][200]['content']['application/json']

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

function sent(method: 'POST' | 'PUT', body: unknown): RequestInit {
  return { method, headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) }
}

const TICKET = '/api/tickets/{ticket_id}' satisfies keyof paths

function ticketPath(id: string): string {
  return TICKET.replace('{ticket_id}', encodeURIComponent(id))
}

/** A new working ticket of an underlying, with these legs (WB-04). The answers of the ticket
 * routes: 422 for what is no ticket, 503 while the broker's data is not there. */
export function ticketCreate(underlying: string, body: TicketBody): Promise<TicketRecord> {
  const request: CreateBody = { underlying, body }
  return call('/api/tickets' satisfies keyof paths, sent('POST', request))
}

/** The record of a working ticket; 404 when it is gone. */
export function ticketRead(id: string): Promise<TicketRecord> {
  return call(ticketPath(id))
}

/** Put a body in place of the one of `revision`. 409 when the ticket was changed since; 404 when
 * it is gone. */
export function ticketReplace(
  id: string,
  revision: number,
  body: TicketBody,
): Promise<TicketRecord> {
  const request: ReplaceBody = { revision, body }
  return call(ticketPath(id), sent('PUT', request))
}

/** The working tickets of an underlying, the one changed last first (WB-04; decided 2026-12-05:
 * a symbol keeps its working ticket, and the page finds it again by this list). */
export async function ticketList(underlying: string): Promise<TicketRecord[]> {
  const path = `${'/api/tickets' satisfies keyof paths}?underlying=${encodeURIComponent(underlying)}`
  return (await call<TicketList>(path)).tickets
}

/** Delete a working ticket; 404 when it is gone already. The backend takes it out of the
 * selection that names it. */
export function ticketDelete(id: string): Promise<void> {
  return call(ticketPath(id), { method: 'DELETE' })
}

const TICKET_SAVE = '/api/tickets/{ticket_id}/save' satisfies keyof paths
const TICKET_LOAD = '/api/tickets/{ticket_id}/load' satisfies keyof paths
const SAVED = '/api/saved-tickets' satisfies keyof paths
const SAVED_ONE = '/api/saved-tickets/{saved_id}' satisfies keyof paths

/** Keep the working ticket as it is now among the saved tickets (WB-05). */
export function ticketSave(id: string): Promise<SavedRecord> {
  return call(TICKET_SAVE.replace('{ticket_id}', encodeURIComponent(id)), { method: 'POST' })
}

/** Put a saved ticket in place of the working ticket of `revision`. 409 when the working ticket
 * was changed since; 404 when either is gone. */
export function ticketLoad(id: string, revision: number, saved: string): Promise<TicketRecord> {
  const request: LoadBody = { revision, saved }
  return call(TICKET_LOAD.replace('{ticket_id}', encodeURIComponent(id)), sent('POST', request))
}

const TICKET_GRID = '/api/tickets/{ticket_id}/grid' satisfies keyof paths
const TICKET_BELOW = '/api/tickets/{ticket_id}/below' satisfies keyof paths

/** The P/L of the working ticket over price and date, with the what-if shifts (PRC-09, PRB-12):
 * of its legs that count. 503 while it cannot be valued, 422 for a request out of bounds. */
export function ticketGrid(id: string, query: GridQuery): Promise<GridRecord> {
  return call(TICKET_GRID.replace('{ticket_id}', encodeURIComponent(id)), sent('POST', query))
}

/** The probability that the underlying is below each of some prices, at an expiration of the
 * ticket and at dates before it, from the model named (PRB-15). 422 for a range that does not
 * rise from above zero and for a ticket without an option leg that counts. */
export function ticketBelow(id: string, query: BelowQuery): Promise<BelowRecord> {
  return call(TICKET_BELOW.replace('{ticket_id}', encodeURIComponent(id)), sent('POST', query))
}

/** The saved tickets of an underlying. */
export async function savedList(underlying: string): Promise<SavedRecord[]> {
  return (await call<SavedList>(`${SAVED}?underlying=${encodeURIComponent(underlying)}`)).saved
}

export function savedRead(id: string): Promise<SavedRecord> {
  return call(SAVED_ONE.replace('{saved_id}', encodeURIComponent(id)))
}

export function savedDelete(id: string): Promise<void> {
  return call(SAVED_ONE.replace('{saved_id}', encodeURIComponent(id)), { method: 'DELETE' })
}

/** Set what the windows follow (API-07). With a ticket, the symbol is its underlying. */
export function selectionSet(selection: SelectionRecord): Promise<SelectionRecord> {
  return call('/api/selection' satisfies keyof paths, sent('PUT', selection))
}

export function health(): Promise<Health> {
  return call('/api/health')
}

export function features(): Promise<Features> {
  return call('/api/features')
}
