/** The REST calls of the app, typed by the schema generated from the backend (API-02). No type
 * here is written by hand. The text of an error is the backend's `ApiError`.
 *
 * One rule for every call (WP-1.3R part 3; the review of 2026-11-28):
 *
 * - A call has a time limit of 10 s, for the answer and for its body. A browser sets none. The calls
 *   that ask the broker have 20 s: the choice of a symbol (`symbolChoose`), the broker's matches
 *   (`symbolSearch`), its lists and the copy of one (`brokerWatchlists`, `watchlistCopy`).
 * - An answer of 401 means this browser has no session: the app goes to the login screen, by the
 *   hook of `whenUnauthenticated`. Two calls are left out, because a 401 is their plain answer:
 *   the login (a wrong password) and the question for the session.
 * - A call that did not succeed throws `CallFailed`; nothing else is thrown.
 * - **A question can be ended by the one who asked** (`signal`; WP-1.8, part 3): when the page leaves a
 *   ticket it ends what it has asked of it, and throws its own `CallFailed`, of the code `ended`, which
 *   nobody is told. Only what reads takes a signal: a change that was cut off may have been made. */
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
export type SymbolSearchRecord = components['schemas']['SymbolSearch']
export type SymbolRecord = components['schemas']['SymbolRecord']
export type SymbolKind = components['schemas']['Kind']
export type WatchlistRecord = components['schemas']['WatchlistRecord']
export type BrokerLists = components['schemas']['BrokerLists']
export type BrokerListRecord = components['schemas']['BrokerListRecord']
export type CopyRecord = components['schemas']['CopyRecord']
type EntryRecord = components['schemas']['EntryRecord']
type WatchlistCreate = components['schemas']['WatchlistCreate']
type WatchlistReplace = components['schemas']['WatchlistReplace']
type WatchlistList = components['schemas']['WatchlistList']
type WatchlistOrder = components['schemas']['WatchlistOrder']
type CopyRequest = components['schemas']['CopyRequest']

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
/** The limit of the choice of a symbol (decided 2026-12-20): the backend asks the broker, and its
 * client tries five times with waits of up to 15 s in all. At 10 s the page would say that nothing
 * was opened, and the windows could still move. */
export const CHOICE_MS = 20_000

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
  /** The time limit, where it is not that of every call. */
  ms?: number
}

/** Ends a question when it is aborted. */
export type Leaving = AbortSignal | undefined

async function call<T>(
  path: string,
  { own401 = false, bytes = false, ms = CALL_MS, signal, ...init }: Call = {},
): Promise<T> {
  const limit = new AbortController()
  const timer = setTimeout(() => limit.abort(), ms)
  const end = () => limit.abort()
  signal?.addEventListener('abort', end)
  let status = 0
  try {
    if (signal?.aborted) limit.abort()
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
    if (signal?.aborted) throw new CallFailed(0, 'ended', 'the page has left what it asked about')
    if (e instanceof CallFailed) throw e
    if (limit.signal.aborted) {
      throw new CallFailed(0, 'timeout', `the backend did not answer in ${ms / 1000} s`)
    }
    if (status !== 0) {
      throw new CallFailed(status, 'unreadable', 'the answer of the backend could not be read')
    }
    throw new CallFailed(0, 'unreachable', 'the backend does not answer')
  } finally {
    clearTimeout(timer)
    signal?.removeEventListener('abort', end)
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

const CHAIN_TABLE = '/api/chain' satisfies keyof paths

/** A whole expiration of an underlying, every listed strike, as an Arrow IPC stream (API-06):
 * `lib/chain/table.ts` reads it. `expiration` is the key of the expiration, `SPXW:2026-12-18`.
 * The route asks the broker for nothing of its own. Both are parameters of the query: a symbol is
 * the broker's name of an instrument and can hold a slash (`BRK/B`; decided 2026-12-19). */
export function chainTable(
  underlying: string,
  expiration: string,
  signal?: Leaving,
): Promise<ArrayBuffer> {
  const asked = `underlying=${encodeURIComponent(underlying)}&expiration=${encodeURIComponent(expiration)}`
  return call(`${CHAIN_TABLE}?${asked}`, { bytes: true, signal })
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
export function ticketRead(id: string, signal?: Leaving): Promise<TicketRecord> {
  return call(ticketPath(id), { signal })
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
export async function ticketList(underlying: string, signal?: Leaving): Promise<TicketRecord[]> {
  const path = `${'/api/tickets' satisfies keyof paths}?underlying=${encodeURIComponent(underlying)}`
  return (await call<TicketList>(path, { signal })).tickets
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
export function ticketGrid(id: string, query: GridQuery, signal?: Leaving): Promise<GridRecord> {
  const path = TICKET_GRID.replace('{ticket_id}', encodeURIComponent(id))
  return call(path, { ...sent('POST', query), signal })
}

/** The probability that the underlying is below each of some prices, at an expiration of the
 * ticket and at dates before it, from the model named (PRB-15). 422 for a range that does not
 * rise from above zero and for a ticket without an option leg that counts. */
export function ticketBelow(id: string, query: BelowQuery, signal?: Leaving): Promise<BelowRecord> {
  const path = TICKET_BELOW.replace('{ticket_id}', encodeURIComponent(id))
  return call(path, { ...sent('POST', query), signal })
}

/** The saved tickets of an underlying. */
export async function savedList(underlying: string, signal?: Leaving): Promise<SavedRecord[]> {
  const path = `${SAVED}?underlying=${encodeURIComponent(underlying)}`
  return (await call<SavedList>(path, { signal })).saved
}

export function savedRead(id: string): Promise<SavedRecord> {
  return call(SAVED_ONE.replace('{saved_id}', encodeURIComponent(id)))
}

export function savedDelete(id: string): Promise<void> {
  return call(SAVED_ONE.replace('{saved_id}', encodeURIComponent(id)), { method: 'DELETE' })
}

const SELECTION = '/api/selection' satisfies keyof paths

/** Set what the windows follow (API-07). With a ticket, the symbol is its underlying. */
export function selectionSet(selection: SelectionRecord): Promise<SelectionRecord> {
  return call(SELECTION, sent('PUT', selection))
}

/** Set the symbol that the windows follow, without a ticket. It has to be one that the broker knows:
 * 404 (code `symbol`) where it does not, 503 where it cannot be asked; nothing is set then and no
 * window is told. */
export function symbolChoose(symbol: string): Promise<SelectionRecord> {
  const selection: SelectionRecord = { symbol }
  return call(SELECTION, { ...sent('PUT', selection), ms: CHOICE_MS })
}

const SYMBOLS = '/api/symbols' satisfies keyof paths

/** Find a symbol (WB-09): the application's own matches, from its lists and the symbols seen, and
 * with `broker` the broker's under them. Without `broker` the backend asks nobody. The broker's
 * part has the time of a choice: its client tries five times (`CHOICE_MS`). */
export function symbolSearch(
  text: string,
  broker: boolean,
  signal?: Leaving,
): Promise<SymbolSearchRecord> {
  const asked = `text=${encodeURIComponent(text)}&broker=${broker}`
  return call(`${SYMBOLS}?${asked}`, { signal, ms: broker ? CHOICE_MS : CALL_MS })
}

const LISTS = '/api/watchlists' satisfies keyof paths
const LIST_ONE = '/api/watchlists/{list_id}' satisfies keyof paths
const LIST_COPY = '/api/watchlists/copy' satisfies keyof paths
const BROKER_LISTS = '/api/broker-watchlists' satisfies keyof paths

function listPath(id: string): string {
  return LIST_ONE.replace('{list_id}', encodeURIComponent(id))
}

/** The own watchlists in their order, without their entries: for the page where no topic tells them. */
export async function watchlistList(): Promise<WatchlistList['lists']> {
  return (await call<WatchlistList>(LISTS)).lists
}

/** An own watchlist as it is now, with its entries. 404 when it is gone. */
export function watchlistRead(id: string): Promise<WatchlistRecord> {
  return call(listPath(id))
}

/** A new own watchlist, empty, after the others (WB-09; WP-1.8, part 5). 409 with the code `name` where
 * the name is taken, 422 for the 51st list. The routes of the lists do not need the broker. */
export function watchlistCreate(name: string): Promise<WatchlistRecord> {
  const request: WatchlistCreate = { name }
  return call(LISTS, sent('POST', request))
}

/** Put a name and entries in place of those of `revision`: a rename, an entry more or less, another
 * order. 409 with the code `conflict` when the list was changed since, or `name`; 404 when it is gone;
 * 422 for the 101st entry. **An entry goes as its symbol and its kind alone:** the page does not show
 * the mark "collect open interest", so it sends none, and the stored one stays. */
export function watchlistReplace(
  id: string,
  revision: number,
  name: string,
  entries: readonly { symbol: string; kind: string }[],
): Promise<WatchlistRecord> {
  const request: WatchlistReplace = {
    revision,
    name,
    entries: entries.map(({ symbol, kind }): EntryRecord => ({ symbol, kind: kind as SymbolKind })),
  }
  return call(listPath(id), sent('PUT', request))
}

/** Delete an own list, at whatever revision it is; 404 when it is gone already. */
export function watchlistDelete(id: string): Promise<void> {
  return call(listPath(id), { method: 'DELETE' })
}

/** Put the own lists into an order. 422 unless the ids are exactly the lists. */
export async function watchlistOrder(order: readonly string[]): Promise<void> {
  const request: WatchlistOrder = { order: [...order] }
  await call(LISTS, sent('PUT', request))
}

/** The person's lists at the broker, to choose one to copy: one read of the broker, at this ask. 503
 * while it cannot be asked. Nothing is ever written there. */
export function brokerWatchlists(): Promise<BrokerLists> {
  return call(BROKER_LISTS, { ms: CHOICE_MS })
}

/** Copy the broker's list of this name into an own one: of the same name, or of the name `into`. 409
 * with the code `name` where an own list has that name, unless `replace`; 503 as above. */
export function watchlistCopy(
  name: string,
  { into = null, replace = false }: { into?: string | null; replace?: boolean } = {},
): Promise<CopyRecord> {
  const request: CopyRequest = { name, into, replace }
  return call(LIST_COPY, { ...sent('POST', request), ms: CHOICE_MS })
}

export function health(): Promise<Health> {
  return call('/api/health')
}

export function features(): Promise<Features> {
  return call('/api/features')
}
