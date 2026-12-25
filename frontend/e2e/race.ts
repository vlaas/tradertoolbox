/** Which refusal of a payoff question the browser tests leave out (`errors` in app.ts): a race of the
 * page's REST question with an edit of its ticket that a test made from outside the page, and that the
 * page was not told of yet (WP-1.7, part A, section 8; the rule: WP-1.7R, part 3a, 2026-12-17, owner).
 *
 * - **An event bounds it, and no time:** the question was sent before the page received the message of
 *   its ticket's topic with the edit's revision, and was answered after the edit began. A page that
 *   was told asks of the new revision, and a refusal of that is an error. (Until 2026-12-16 any refusal
 *   within 3 s of an edit was left out; then those of questions sent before the edit's own answer,
 *   which comes some milliseconds before the topic's message.)
 * - The moments are counts of the events in the order in which the test saw them.
 * - **On both wires** (WP-1.8R, session 3): a page at `?wire=json` is told in text frames
 *   (`ticketOfJson`). Until then only binary frames were read, so on the JSON wire the page was never
 *   told for the rule, and after one edit from outside every later refusal of that ticket's questions
 *   was left out to the end of the test.
 *
 * Pure, without Playwright: its unit tests are in `src/race.test.ts`. */
import { BinaryReader, WireType } from '@bufbuild/protobuf/wire'

/** An edit of a ticket from outside the page. */
export interface OutsideEdit {
  ticket: string
  began: number
  /** When its answer came; Infinity while it is under way. */
  answered: number
  /** The revision it made; null while it is under way, and for a deletion, which makes none. */
  revision: number | null
}

/** A question of the payoff panel as the page sent it. */
export interface PayoffQuestion {
  url: string
  sent: number
  /** When its answer came, and its status; Infinity and null before. */
  at: number
  status: number | null
  /** A report of the console was matched to it. */
  reported: boolean
}

/** A message of a ticket's topic that the page received. */
export interface Told {
  ticket: string
  revision: number
  at: number
}

/** The id and the revision of the ticket in a message of the app's WebSocket (`ServerMessage.ticket`,
 * field 9; `Ticket.id`, 1, and `Ticket.revision`, 3); null for a message of another topic. */
export function ticketOf(message: Uint8Array): { ticket: string; revision: number } | null {
  const reader = new BinaryReader(message)
  while (reader.pos < reader.len) {
    const [field, type] = reader.tag()
    if (field !== 9 || type !== WireType.LengthDelimited) {
      reader.skip(type, field)
      continue
    }
    const end = reader.uint32() + reader.pos
    let ticket = ''
    let revision = 0
    while (reader.pos < end) {
      const [inner, innerType] = reader.tag()
      if (inner === 1) ticket = reader.string()
      else if (inner === 3) revision = reader.uint32()
      else reader.skip(innerType, inner)
    }
    return { ticket, revision }
  }
  return null
}

/** The same of a message on the JSON wire (`?wire=json`): `{"id":11,"ticket":{"id":"…","revision":3}}`;
 * null for a message of another topic, and for a text that is no message. */
export function ticketOfJson(message: string): { ticket: string; revision: number } | null {
  let read: unknown
  try {
    read = JSON.parse(message)
  } catch {
    return null
  }
  const ticket = (read as { ticket?: { id?: unknown; revision?: unknown } } | null)?.ticket
  if (ticket === null || typeof ticket !== 'object' || typeof ticket.id !== 'string') return null
  // proto3 JSON leaves out a number that is 0.
  return { ticket: ticket.id, revision: typeof ticket.revision === 'number' ? ticket.revision : 0 }
}

/** Whether a question raced an edit from outside that the page was not told of when it asked. */
export function racing(
  question: Pick<PayoffQuestion, 'url' | 'sent' | 'at'>,
  edits: readonly OutsideEdit[],
  told: readonly Told[],
): boolean {
  return edits.some((edit) => {
    if (!question.url.includes(`/api/tickets/${edit.ticket}/`)) return false
    if (!(question.at > edit.began)) return false
    const { revision } = edit
    // A deletion has no revision to be told of: its answer bounds it, as does one under way.
    const until =
      revision === null
        ? edit.answered
        : (told.find((one) => one.ticket === edit.ticket && one.revision >= revision)?.at ??
          Infinity)
    return question.sent < until
  })
}
