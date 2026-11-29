/** The login session of this browser (SEC-01). The login screen stands in for every screen while
 * there is none. A session that ends while a page is open takes it to the login screen, with the
 * reason: 48 hours without a touch of a page by the person (`lib/activity.ts`), a logout in another
 * window, a new password. */
import { Activity, hear } from '../lib/activity'
import { logout, logoutFailure, probeSession, useSession, whenUnauthenticated } from '../lib/api'
import { startConnection, stopConnection, whenEnded } from './connection.svelte'

const RETRY_MS = 3000

class SessionStore {
  phase = $state<'unknown' | 'out' | 'in'>('unknown')
  /** Why the login screen is shown, for people; empty when there is nothing to say. */
  reason = $state('')
  /** A logout that failed, for people; the session is still there then. */
  logoutError = $state('')
}

export const session = new SessionStore()

whenEnded((reason) => {
  session.phase = 'out'
  session.reason = `Logged out: ${reason}.`
})

// The one rule of the REST calls (lib/api.ts): a 401 means this browser has no session.
whenUnauthenticated(() => {
  if (session.phase !== 'in') return
  stopConnection()
  session.phase = 'out'
  session.reason = 'Logged out: the backend has no session for this browser.'
})

// A use of the session is a touch of this page by the person, which the page reports. Nothing
// else that the page does moves the session's end (lib/activity.ts).
hear(window, new Activity({ report: useSession, loggedIn: () => session.phase === 'in' }))

/** Asks the backend at the start; asks again while it does not answer. */
export async function checkSession(): Promise<void> {
  const answer = await probeSession()
  if (answer === 'in') {
    loggedIn()
  } else if (answer === 'out') {
    session.phase = 'out'
    session.reason = ''
  } else {
    session.phase = 'out'
    session.reason = 'The backend does not answer. Trying again.'
    setTimeout(() => void (session.phase === 'out' && checkSession()), RETRY_MS)
  }
}

export function loggedIn(): void {
  session.phase = 'in'
  session.reason = ''
  session.logoutError = ''
  startConnection()
}

/** Ends the session at the backend, and only then leaves the screen. A logout that failed leaves
 * everything as it is and says so: the session and its cookie are still there. */
export async function logOut(): Promise<void> {
  let failed: unknown = null
  try {
    await logout()
  } catch (e) {
    failed = e
  }
  session.logoutError = logoutFailure(failed) ?? ''
  if (session.logoutError) return
  stopConnection()
  session.phase = 'out'
  session.reason = 'You have logged out.'
}
