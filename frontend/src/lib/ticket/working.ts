/** The working ticket of the workbench and its edits (WB-04; decided 2026-12-04, item 19).
 *
 * - **Which ticket.** The one the selection names, when its underlying is the workbench's symbol
 *   (`follow`). Else there is none, and the first edit makes one and selects it.
 * - **Its record** is the newest that was told: by the topic `ticket` (`told`) or by the answer
 *   of a route. A mark of the chain follows the record, never a click alone.
 * - **One edit at a time.** An edit that comes while one is under way waits its turn; each is
 *   made from the record that the one before it left.
 * - **The answers of the routes:**
 *   - 409, an older revision: the newest ticket is read and the same edit made once more; a
 *     second 409 is a word to the user.
 *   - 404, the ticket is gone: it is made anew with what the edit gives of no legs, the leg of
 *     the click alone, and selected.
 *   - 422, no ticket (two legs of one contract cannot come from a click), 503 and a call that
 *     got no answer: a word to the user. Nothing is tried again by itself.
 *
 * Plain TypeScript: `stores/ticket.svelte.ts` wraps it in runes. */
import {
  type Ticket,
  TicketBasis,
  type TicketLeg as WireLeg,
  TicketRight,
} from '../../gen/s3t/wire/v1/ticket_pb'
import type { SelectionRecord, TicketBody, TicketLeg, TicketRecord } from '../api'
import { CallFailed } from '../api'

/** What the page holds of a ticket. */
export type Held = Pick<TicketRecord, 'id' | 'underlying' | 'revision' | 'body'>

/** An edit: the legs of the ticket as they are give the legs as they are to be. */
export type Edit = (legs: readonly TicketLeg[]) => TicketLeg[]

/** The routes of the tickets (`lib/api.ts`). */
export interface Calls {
  create(underlying: string, body: TicketBody): Promise<TicketRecord>
  read(id: string): Promise<TicketRecord>
  replace(id: string, revision: number, body: TicketBody): Promise<TicketRecord>
  select(selection: SelectionRecord): Promise<SelectionRecord>
}

function legOf(leg: WireLeg): TicketLeg {
  if (leg.stock) return { quantity: leg.quantity, held: leg.held, cost: leg.cost ?? null }
  return {
    quantity: leg.quantity,
    expiration: leg.expiration,
    strike: leg.strike ?? null,
    right: leg.right === TicketRight.CALL ? 'call' : leg.right === TicketRight.PUT ? 'put' : null,
    held: leg.held,
    cost: leg.cost ?? null,
  }
}

/** The record of a message of the topic `ticket`. */
export function heldOf(ticket: Ticket): Held {
  return {
    id: ticket.id,
    underlying: ticket.underlying,
    revision: ticket.revision,
    body: {
      legs: ticket.leg.map(legOf),
      name: ticket.name ?? null,
      limit: ticket.limit ?? null,
      basis: ticket.basis === TicketBasis.NOW ? 'now' : 'cost',
    },
  }
}

const EMPTY: TicketBody = { legs: [], basis: 'cost' }

function why(e: unknown): string {
  return e instanceof Error ? e.message : String(e)
}

function status(e: unknown): number {
  return e instanceof CallFailed ? e.status : -1
}

export class Working {
  /** The newest record of the working ticket; null while there is none, or none was told yet. */
  record: Held | null = null
  /** A word to the user: why the last edit was not made. Null for none. */
  said: string | null = null
  /** Edits under way or waiting. */
  pending = 0

  private readonly underlying: string
  private readonly calls: Calls
  private readonly changed: () => void
  /** The id of the ticket that the selection names for this underlying. */
  private followed: string | null = null
  private last: Promise<void> = Promise.resolve()
  private closed = false

  constructor(underlying: string, calls: Calls, changed: () => void) {
    this.underlying = underlying
    this.calls = calls
    this.changed = changed
  }

  /** The id of the working ticket, for its topic; null for none. */
  get id(): string | null {
    return this.followed
  }

  /** What the selection says: the ticket it names when that is of this underlying. */
  follow(selection: { symbol: string; ticket: string } | null): void {
    const id =
      selection !== null && selection.ticket !== '' && selection.symbol === this.underlying
        ? selection.ticket
        : null
    if (id === this.followed) return
    this.followed = id
    if (this.record !== null && this.record.id !== id) this.record = null
    this.changed()
  }

  /** A message of the topic `ticket`. */
  told(ticket: Ticket): void {
    if (ticket.id !== this.followed) return
    // A message of the revision that is held brings new values and no new record.
    if (this.record?.id === ticket.id && ticket.revision <= this.record.revision) return
    this.record = heldOf(ticket)
    this.changed()
  }

  /** Make an edit, after those that wait. */
  edit(edit: Edit): Promise<void> {
    this.pending += 1
    this.changed()
    const run = this.last.then(async () => {
      try {
        if (!this.closed) await this.make(edit)
      } finally {
        this.pending -= 1
        if (!this.closed) this.changed()
      }
    })
    this.last = run
    return run
  }

  /** Take the word to the user away. */
  hush(): void {
    if (this.said === null) return
    this.said = null
    this.changed()
  }

  close(): void {
    this.closed = true
  }

  private take(record: TicketRecord): void {
    const { id, underlying, revision, body } = record
    this.record = { id, underlying, revision, body }
    this.said = null
    this.changed()
  }

  private say(text: string): void {
    this.said = text
    this.changed()
  }

  private async make(edit: Edit): Promise<void> {
    try {
      // The selection names a ticket that the topic has not told yet: read it.
      if (this.record === null && this.followed !== null) {
        const id = this.followed
        try {
          const read = await this.calls.read(id)
          if (this.followed === id && this.record === null) this.take(read)
        } catch (e) {
          if (status(e) !== 404) throw e
        }
      }
      const record = this.record
      if (record === null) {
        await this.anew(edit)
        return
      }
      try {
        await this.put(record, edit)
      } catch (e) {
        if (status(e) === 404) {
          await this.anew(edit)
          return
        }
        if (status(e) !== 409) throw e
        // An older revision: the newest ticket, and the same edit once more.
        let newest: TicketRecord
        try {
          newest = await this.calls.read(record.id)
        } catch (again) {
          if (status(again) !== 404) throw again
          await this.anew(edit)
          return
        }
        this.take(newest)
        try {
          await this.put(newest, edit)
        } catch (again) {
          if (status(again) !== 409) throw again
          this.say('The ticket was changed elsewhere at the same moment: the click was not taken.')
        }
      }
    } catch (e) {
      this.say(`The ticket was not changed: ${why(e)}`)
    }
  }

  private async put(record: Held, edit: Edit): Promise<void> {
    const legs = edit(record.body.legs ?? [])
    this.take(await this.calls.replace(record.id, record.revision, { ...record.body, legs }))
  }

  /** A new ticket with what the edit makes of no legs, selected. An edit that makes nothing of
   * no legs (less of a leg that is gone) makes no ticket. */
  private async anew(edit: Edit): Promise<void> {
    const legs = edit([])
    if (legs.length === 0) {
      if (this.record !== null) {
        this.record = null
        this.changed()
      }
      return
    }
    const made = await this.calls.create(this.underlying, { ...EMPTY, legs })
    this.followed = made.id
    this.take(made)
    await this.calls.select({ ticket: made.id })
  }
}
