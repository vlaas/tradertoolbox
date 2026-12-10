/** The app's one connection (UI-03): the module `lib/connection.ts` on this page's WebSocket, and
 * its state for the screens. A store of a topic subscribes here; nothing else opens a WebSocket. */
import { probeSession } from '../lib/api'
import { builtFiles, ownFiles, type Reloaded, reloadFor } from '../lib/build'
import {
  Connection,
  type ConnectionState,
  type Handle,
  type Listener,
  mayReload,
  type Topic,
  webSocket,
  wireOf,
} from '../lib/connection'

const RELOADED_AT = 's3t.reloaded-at'
const RELOADED_FOR = 's3t.reloaded-for'
const DOCUMENT_MS = 10_000

/** What this page remembers of its last reload, over the reload (the tab's own storage). */
function reloaded(): Reloaded {
  try {
    const at = sessionStorage.getItem(RELOADED_AT)
    return { at: at === null ? null : Number(at), names: sessionStorage.getItem(RELOADED_FOR) }
  } catch {
    return { at: null, names: null } // no storage: reload anyway
  }
}

function reloadNow(names: string | null): void {
  try {
    sessionStorage.setItem(RELOADED_AT, String(Date.now()))
    if (names !== null) sessionStorage.setItem(RELOADED_FOR, names)
  } catch {
    // as above
  }
  location.reload()
}

/** The backend speaks another version of the messages: load the page it serves now, but at most
 * once a minute. */
function reload(): void {
  if (mayReload(reloaded().at, Date.now())) reloadNow(null)
}

/** The connection has opened: is this page of the build that the backend serves now
 * (`lib/build.ts`)? The document is public, so the answer does not depend on the session. */
async function checkBuild(): Promise<void> {
  const own = ownFiles(document)
  if (own.length === 0) return // the dev server
  const limit = new AbortController()
  const timer = setTimeout(() => limit.abort(), DOCUMENT_MS)
  try {
    const answer = await fetch(location.pathname, { cache: 'no-store', signal: limit.signal })
    if (!answer.ok) return
    const names = reloadFor(own, builtFiles(await answer.text()), reloaded(), Date.now())
    if (names !== null) reloadNow(names)
  } catch {
    // no answer: asked again when the connection opens again
  } finally {
    clearTimeout(timer)
  }
}

const endings: ((reason: string) => void)[] = []

class ConnectionStore {
  /** Replaced only when something of it changed: what reads the phase runs then, and not at a
   * heartbeat. */
  state = $state.raw<ConnectionState>({
    phase: 'idle',
    since: Date.now(),
    reason: '',
    retryAt: null,
    opened: 0,
  })
  /** The time of the data, from the last heartbeat: a signal of its own (every 5 s). */
  dataTimeUs = $state<number | null>(null)
  /** The page is hidden. A REST question that keeps a need of the backend (the payoff panel's,
   * WP-1.7) is not asked while it is: the hidden page does not end such a need by itself. */
  hidden = $state(document.hidden)
}

export const connection = new ConnectionStore()

const core = new Connection({
  open: webSocket(),
  session: probeSession,
  wire: wireOf(location.search),
  changed: (state) => {
    const opened = state.opened !== connection.state.opened
    connection.state = state
    if (opened) void checkBuild()
  },
  dataTime: (us) => (connection.dataTimeUs = us),
  ended: (reason) => endings.forEach((end) => end(reason)),
  reload,
})

// A page that is hidden gives up what it shows, and takes it again when it is shown (WP-1.4D).
core.page(document.hidden)
document.addEventListener('visibilitychange', () => {
  connection.hidden = document.hidden
  core.page(document.hidden)
})

/** Calls `end` when the login session has ended. */
export function whenEnded(end: (reason: string) => void): void {
  endings.push(end)
}

export function startConnection(): void {
  core.start()
}

export function stopConnection(): void {
  core.stop()
}

/** For the stores of the topics only. */
export function subscribe(topic: Topic, listener: Listener): Handle {
  return core.subscribe(topic, listener)
}
