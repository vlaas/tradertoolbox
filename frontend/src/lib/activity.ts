/** A use of the login session (SEC-01; decided 2026-11-29, owner, WP-1.3R part 3).
 *
 * A session ends 48 hours after its last use. A use is a touch of a page by the person: a key, a
 * click or a tap, the wheel. Moving the pointer is none. The page reports a touch to the backend
 * (`POST /api/session/use`), and nothing else moves the session's end: not a request that a page
 * makes by itself (the status screen asks the health route every 30 s), not the WebSocket (a
 * page opens it again after a loss and subscribes again with nobody there).
 *
 * - At most one report a minute: the backend moves the end at most once a minute anyway.
 * - Only while logged in: typing the password is no use of a session.
 * - A report that failed is tried again at a touch 5 s later or more. Nothing is reported when
 *   the connection comes back: that would move the end at the return, not at the touch.
 *
 * So the end is 48 hours after the last touch, less a minute at most. */

export const REPORT_EVERY_MS = 60_000
export const RETRY_MS = 5_000
/** What counts as a touch. */
export const TOUCHES = ['keydown', 'pointerdown', 'wheel', 'touchstart'] as const

export interface ActivityOptions {
  /** Reports a use to the backend; rejects when that failed. */
  report: () => Promise<unknown>
  loggedIn: () => boolean
}

export class Activity {
  /** From when the next touch is reported, in milliseconds of `Date.now`. */
  private next = 0
  private reporting = false
  private readonly options: ActivityOptions

  constructor(options: ActivityOptions) {
    this.options = options
  }

  /** The person touched the page. */
  touched(): void {
    const now = Date.now()
    if (this.reporting || now < this.next || !this.options.loggedIn()) return
    this.reporting = true
    this.next = now + REPORT_EVERY_MS
    this.options
      .report()
      .catch(() => {
        this.next = Date.now() + RETRY_MS
      })
      .finally(() => {
        this.reporting = false
      })
  }
}

type Target = Pick<EventTarget, 'addEventListener' | 'removeEventListener'>

/** Hears the touches of a window. Returns what ends the hearing. */
export function hear(target: Target, activity: Activity): () => void {
  const touched = () => activity.touched()
  const how = { capture: true, passive: true }
  for (const kind of TOUCHES) target.addEventListener(kind, touched, how)
  return () => {
    for (const kind of TOUCHES) target.removeEventListener(kind, touched, how)
  }
}
