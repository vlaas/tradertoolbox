/** The working ticket of the workbench and its edits (WB-04; decided 2026-12-04, item 19, and
 * 2026-12-05, decision 2 of WP-1.5R part 2).
 *
 * - **Which ticket.** The one the selection names, when its underlying is the workbench's symbol
 *   (`follow`). Else the newest working ticket of the symbol, which the page looks for by the
 *   list of the symbol's tickets: a symbol keeps its working ticket, and a ticket of a symbol
 *   that was left is reached again. Looking writes no selection. Where the symbol has none, the
 *   first edit makes one.
 * - **The selection follows the edits.** After an edit that succeeded the ticket is selected,
 *   when the selection that was told last does not name it. So the first edit selects, and a
 *   selection that failed is made by the next edit.
 * - **Its record** is the newest that was told: by the topic `ticket` (`told`) or by the answer
 *   of a route. A mark of the chain follows the record, never a click alone.
 * - **One queue for everything** that reads or changes the ticket through the routes: an edit of
 *   its body (the legs, the limit, the name, the basis), load, save, delete, the look for the
 *   symbol's ticket, the saved tickets' list and delete (WP-1.6), and the payoff panel's
 *   questions, the grid and the probability below a price (`ask`, WP-1.7). Each waits its turn,
 *   and is made from the record that the one before it left.
 * - **An edit waits until the selection was told once,** and makes no ticket before the
 *   symbol's own was looked for: else a click in the first moment of a page made a second
 *   ticket beside the one that the selection names.
 * - **Every answer is looked at again when it comes** (the review of 2026-12-05: a store that
 *   was closed selected the ticket it had just made, and an answer set the record of a ticket
 *   that was no longer followed). The module reaches the routes only through one guard
 *   (`guarded`). An answer, or an error, that comes after the store was closed or after it was
 *   told to follow another ticket is dropped with a signal (`MOVED`). A change of the followed
 *   ticket that a job made itself does not count. The queue's runner is the one place that takes
 *   the signal, and says nothing for it.
 * - **The answers of the routes:**
 *   - 409, an older revision: the newest ticket is read and the same step made once more; a
 *     second 409 is a word to the user.
 *   - 404, the ticket is gone: it is made anew with what the edit gives of an empty ticket, the
 *     leg of the click alone, and selected; the other legs go from the page, so it is said.
 *   - 422, no ticket (two legs of one contract cannot come from a click), 503 and a call that
 *     got no answer: a word to the user. Nothing is tried again by itself.
 *
 * - **A ticket that was deleted elsewhere goes from the page, and that is said** (WP-1.7R, part 3b;
 *   decided 2026-12-17). It is known by the symbol's list, which does not have it any more, whatever
 *   made the store look: the selection, which the backend clears where it named the ticket, or the
 *   end of the ticket's topic (`ended`). Until then its legs stayed for good where the selection did
 *   not name it, and the next click made one more ticket. The symbol's next ticket takes its place,
 *   or none. The word stays until it is closed or the next edit, also when an edit waited for the
 *   look and landed on the next ticket.
 * - **Save asks before it replaces another ticket** (WP-1.7R, part 3b; decided 2026-12-17). A copy is
 *   kept under the name of the ticket, and the backend puts it in place of a saved one of that
 *   name; the generated name has no strikes, so two condors of one expiration have one name. A
 *   save looks at the saved tickets first, in the same job: where one of that name has other legs
 *   (`sameLegs`) it saves nothing and gives that one back, and the person says what to do.
 *
 * Plain TypeScript: `stores/ticket.svelte.ts` wraps it in runes. */
import {
  type Ticket,
  TicketBasis,
  type TicketLeg as WireLeg,
  TicketRight,
} from '../../gen/s3t/wire/v1/ticket_pb'
import type {
  BelowQuery,
  BelowRecord,
  GridQuery,
  GridRecord,
  SavedRecord,
  SelectionRecord,
  TicketBody,
  TicketLeg,
  TicketRecord,
} from '../api'
import { CallFailed } from '../api'
import { sameLegs } from './step'

/** What the page holds of a ticket. */
export type Held = Pick<TicketRecord, 'id' | 'underlying' | 'revision' | 'body'>

/** An edit: the body of the ticket as it is gives the body as it is to be. */
export type Edit = (body: TicketBody) => TicketBody

/** An edit of the legs alone: the rest of the body stays. */
export function onLegs(change: (legs: readonly TicketLeg[]) => TicketLeg[]): Edit {
  return (body) => ({ ...body, legs: change(body.legs ?? []) })
}

/** The routes of the tickets (`lib/api.ts`). */
export interface Calls {
  create(underlying: string, body: TicketBody): Promise<TicketRecord>
  read(id: string): Promise<TicketRecord>
  replace(id: string, revision: number, body: TicketBody): Promise<TicketRecord>
  /** The working tickets of an underlying, the one changed last first. */
  list(underlying: string): Promise<TicketRecord[]>
  remove(id: string): Promise<void>
  save(id: string): Promise<SavedRecord>
  load(id: string, revision: number, saved: string): Promise<TicketRecord>
  select(selection: SelectionRecord): Promise<SelectionRecord>
  /** The saved tickets of an underlying. */
  savedList(underlying: string): Promise<SavedRecord[]>
  savedDelete(id: string): Promise<void>
  /** The P/L over price and date (WP-1.7). */
  grid(id: string, query: GridQuery): Promise<GridRecord>
  /** The probability below a price (WP-1.7). */
  below(id: string, query: BelowQuery): Promise<BelowRecord>
}

/** What a look at the saved tickets gave: the list, or why there is none. */
export type SavedAnswer = { saved: SavedRecord[] } | { error: string }

/** What a save gave: the saved ticket; or, with nothing saved, the saved ticket of the same name and
 * of other legs that it would have replaced. */
export type SaveAnswer = { saved: SavedRecord } | { taken: SavedRecord }

/** What a question of a panel gave, of the ticket and the revision it was asked of: the answer,
 * or the error of the route. Null: there was no ticket to ask of, or the answer came after the
 * store moved on (see `ask`). */
export type Asked<T> =
  | { id: string; revision: number; answer: T }
  | { id: string; revision: number; error: unknown }
  | null

/** How long an edit waits for the selection to be told, before it says that it could not be
 * made: the limit of a call (`lib/api.ts`). */
export const SELECTION_MS = 10_000

/** How long a save of a ticket without a name of its own waits for its generated name: the backend
 * makes it with the evaluation, which follows an edit within half a second. */
export const NAME_MS = 2_000

function legOf(leg: WireLeg): TicketLeg {
  if (leg.stock)
    return { quantity: leg.quantity, held: leg.held, cost: leg.cost ?? null, out: leg.out }
  return {
    quantity: leg.quantity,
    expiration: leg.expiration,
    strike: leg.strike ?? null,
    right: leg.right === TicketRight.CALL ? 'call' : leg.right === TicketRight.PUT ? 'put' : null,
    held: leg.held,
    cost: leg.cost ?? null,
    out: leg.out,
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

/** The word for a ticket that was deleted elsewhere. */
const GONE = 'The ticket shown here was deleted elsewhere'

/** The answer came for a store that is closed, or that follows another ticket by now. */
const MOVED = Symbol('the working ticket has moved on')

function why(e: unknown): string {
  return e instanceof Error ? e.message : String(e)
}

function status(e: unknown): number {
  return e instanceof CallFailed ? e.status : -1
}

/** The routes behind the guard. `epoch` rises when the store is closed or is told to follow
 * another ticket: whatever a call that was made before answers after, counts for nothing.
 * `orphan`: a ticket that such a `create` made all the same. */
function guarded(calls: Calls, epoch: () => number, orphan: (made: TicketRecord) => void): Calls {
  async function look<T>(call: Promise<T>, late?: (answer: T) => void): Promise<T> {
    const at = epoch()
    let answer: T
    try {
      answer = await call
    } catch (e) {
      throw epoch() === at ? e : MOVED
    }
    if (epoch() !== at) {
      late?.(answer)
      throw MOVED
    }
    return answer
  }
  return {
    create: (underlying, body) => look(calls.create(underlying, body), orphan),
    read: (id) => look(calls.read(id)),
    replace: (id, revision, body) => look(calls.replace(id, revision, body)),
    list: (underlying) => look(calls.list(underlying)),
    remove: (id) => look(calls.remove(id)),
    save: (id) => look(calls.save(id)),
    load: (id, revision, saved) => look(calls.load(id, revision, saved)),
    select: (selection) => look(calls.select(selection)),
    savedList: (underlying) => look(calls.savedList(underlying)),
    savedDelete: (id) => look(calls.savedDelete(id)),
    grid: (id, query) => look(calls.grid(id, query)),
    below: (id, query) => look(calls.below(id, query)),
  }
}

export class Working {
  /** The newest record of the working ticket; null while there is none, or none was told yet. */
  record: Held | null = null
  /** A word to the user: why the last edit was not made. Null for none. */
  said: string | null = null
  /** Edits, loads, saves and deletes under way or waiting. */
  pending = 0

  private readonly underlying: string
  private readonly calls: Calls
  /** The routes, behind the guard: the only way this module reaches them. */
  private readonly routes: Calls
  private readonly changed: () => void
  /** The id of the working ticket: the selection's, or the symbol's newest. */
  private followed: string | null = null
  /** The ticket that the selection names, as it was told last, of whatever symbol. */
  private selected: string | null = null
  /** The symbol's own ticket is known: the selection named it, or it was looked for. */
  private looked = false
  /** A look for it waits in the queue. */
  private looking = false
  /** Rises when the store is closed or told to follow another ticket (`guarded`). */
  private epoch = 0
  private last: Promise<void> = Promise.resolve()
  private closed = false
  private spoken = false
  private readonly whenSpoken: (() => void)[] = []
  /** The generated name that the topic told last, with the ticket and the revision it is of. */
  private generated: { id: string; revision: number; name: string } | null = null
  private whenNamed: (() => void)[] = []
  /** How many times the followed ticket was found gone, and what was said of it last. */
  private losses = 0
  private lost = ''
  /** `losses` when the job under way was asked for: what was lost since, the person had not read. */
  private known = 0

  constructor(underlying: string, calls: Calls, changed: () => void) {
    this.underlying = underlying
    this.calls = calls
    this.changed = changed
    this.routes = guarded(
      calls,
      () => this.epoch,
      (made) => this.orphaned(made),
    )
  }

  /** The id of the working ticket, for its topic; null for none. */
  get id(): string | null {
    return this.followed
  }

  /** What the selection says: the ticket it names when that is of this underlying; else the
   * symbol's own is looked for. Null: the selection names nothing. */
  follow(selection: { symbol: string; ticket: string } | null): void {
    if (this.closed) return
    this.selected = selection === null || selection.ticket === '' ? null : selection.ticket
    const named =
      this.selected !== null && selection?.symbol === this.underlying ? this.selected : null
    if (named !== null) {
      this.looked = true
      if (named !== this.followed) {
        this.epoch += 1
        this.followed = named
        if (this.record !== null && this.record.id !== named) this.record = null
        this.changed()
      }
    } else if (!this.looking) {
      // The symbol keeps its working ticket: the newest one, which may be the one followed.
      this.looked = false
      this.looking = true
      void this.enqueue(async () => {
        this.looking = false
        if (!this.looked) await this.find()
      }, true)
    }
    if (!this.spoken) {
      this.spoken = true
      for (const go of this.whenSpoken.splice(0)) go()
    }
  }

  /** A message of the topic `ticket`. */
  told(ticket: Ticket): void {
    if (this.closed || ticket.id !== this.followed) return
    const { id, revision, generatedName: name } = ticket
    this.generated = { id, revision, name }
    for (const go of this.whenNamed.splice(0)) go()
    // A message of the revision that is held brings new values and no new record.
    if (this.record?.id === ticket.id && ticket.revision <= this.record.revision) return
    this.record = heldOf(ticket)
    this.changed()
  }

  /** The backend has ended the topic of a ticket as of no ticket it has. Where it is the followed
   * one the symbol's tickets are looked at again: a ticket that was deleted elsewhere goes from the
   * page (`find`). The selection does not tell it, unless it named the ticket. */
  ended(id: string): void {
    if (this.closed || id !== this.followed) return
    void this.enqueue(async () => {
      if (id === this.followed) await this.find()
    }, true)
  }

  /** Make an edit of the body, after what waits. An edit that makes no leg of no ticket makes
   * no ticket. */
  edit(edit: Edit): Promise<void> {
    return this.enqueue(() =>
      this.step(
        (record) => this.routes.replace(record.id, record.revision, edit(record.body)),
        async () => {
          const body = edit(EMPTY)
          return (body.legs ?? []).length === 0 ? null : this.routes.create(this.underlying, body)
        },
      ),
    )
  }

  /** Put a saved ticket in place of the working ticket, after what waits. Without a working
   * ticket an empty one is made for it. */
  load(saved: string): Promise<void> {
    const into = async (record: Held) => {
      try {
        return await this.routes.load(record.id, record.revision, saved)
      } catch (e) {
        if (status(e) !== 404) throw e
        // One of the two is gone. Where the working ticket can be read it is the saved one, and
        // the working ticket stays; else its 404 says that it is made anew. Until WP-1.7R, part 3b,
        // an empty ticket took the place of the working one.
        await this.routes.read(record.id)
        throw new Error(why(e))
      }
    }
    return this.enqueue(() =>
      this.step(into, async () => {
        const made = await this.routes.create(this.underlying, EMPTY)
        this.adopt(made)
        return into(made)
      }),
    )
  }

  /** Keep the working ticket among the saved tickets, after what waits. Gives the saved ticket,
   * or the one of its name and of other legs that it would have replaced (see the head);
   * `replace` is the id of such a one that the person has said to replace. Null when there is no
   * working ticket, or it could not be saved (then `said` says why). */
  async save(replace?: string): Promise<SaveAnswer | null> {
    const got: { answer?: SaveAnswer } = {}
    await this.enqueue(async () => {
      await this.ready()
      const id = this.followed
      if (id === null) throw new Error('there is no ticket to save')
      if (this.record === null) this.take(await this.routes.read(id), false)
      const taken = await this.taken()
      got.answer =
        taken !== null && taken.id !== replace ? { taken } : { saved: await this.routes.save(id) }
    })
    return got.answer ?? null
  }

  /** Delete the working ticket, after what waits: the way to start afresh. The symbol's next
   * working ticket is then looked for, as when the symbol is opened. */
  remove(): Promise<void> {
    return this.enqueue(async () => {
      await this.ready()
      const id = this.followed
      if (id === null) return
      try {
        await this.routes.remove(id)
      } catch (e) {
        if (status(e) !== 404) throw e
      }
      this.followed = null
      this.record = null
      this.said = null
      this.looked = false
      this.changed()
      await this.find()
    })
  }

  /** The saved tickets of the symbol, after what waits (WB-09): the list, or why there is none;
   * null when the store is closed. A quiet job: the person asked to see a list, and nothing of
   * the ticket changes. The list is of the symbol, not of the followed ticket: one that came after
   * the store was told to follow another ticket is asked once more. */
  async saved(): Promise<SavedAnswer | null> {
    for (let tries = 0; tries < 2; tries += 1) {
      const got: { answer?: SavedAnswer | typeof MOVED } = {}
      await this.enqueue(async () => {
        try {
          got.answer = { saved: await this.routes.savedList(this.underlying) }
        } catch (e) {
          got.answer = e === MOVED ? MOVED : { error: why(e) }
        }
      }, true)
      if (this.closed || got.answer === undefined) return null
      if (got.answer !== MOVED) return got.answer
    }
    return { error: 'another ticket was followed while the list was read' }
  }

  /** Delete a saved ticket, after what waits: null when it is gone, also when it was gone
   * already (404), or when the answer came after the store moved on; else why it is not. A quiet
   * job: its answer goes to the one who asked. */
  async forget(saved: string): Promise<string | null> {
    const got: { error?: string } = {}
    await this.enqueue(async () => {
      try {
        await this.routes.savedDelete(saved)
      } catch (e) {
        if (e !== MOVED && status(e) !== 404) got.error = why(e)
      }
    }, true)
    return got.error ?? null
  }

  /** A question of a panel about the working ticket (WP-1.7): one question, as a quiet job of
   * the one queue, behind the guard, so that it is one at a time with the edits. It does not wait
   * for the selection: it asks of the record as it is when its turn comes, and asks nothing while
   * there is none. A quiet job says nothing, so its error is handed back, as `saved` does.
   *
   * The answer is dropped (null) when the store was closed or told to follow another ticket
   * (`MOVED`), and also when the record's id or revision changed meanwhile: `find` and `adopt`
   * change the followed ticket without `MOVED`, and an answer of the routes carries no revision. */
  async ask<T>(question: (record: Held, calls: Calls) => Promise<T>): Promise<Asked<T>> {
    const got: { asked?: Asked<T> } = {}
    await this.enqueue(async () => {
      const record = this.record
      if (record === null) return
      const { id, revision } = record
      const same = () => this.record?.id === id && this.record.revision === revision
      try {
        const answer = await question(record, this.routes)
        if (same()) got.asked = { id, revision, answer }
      } catch (e) {
        if (e !== MOVED && same()) got.asked = { id, revision, error: e }
      }
    }, true)
    return this.closed ? null : (got.asked ?? null)
  }

  /** A word to the user from the panel, in the same place as the words of the routes: why what
   * the person did was not sent (a limit typed without a side the page can give it). */
  tell(text: string): void {
    if (!this.closed) this.say(text)
  }

  /** Take the word to the user away. */
  hush(): void {
    if (this.said === null) return
    this.said = null
    this.changed()
  }

  close(): void {
    this.closed = true
    this.epoch += 1
    for (const go of this.whenSpoken.splice(0)) go()
    for (const go of this.whenNamed.splice(0)) go()
  }

  // ------------------------------------------------------------------ the queue

  /** Run a job after those that wait. `quiet`: it is no doing of the person: it does not count
   * as pending, and its failure is no word to the user. The one place that takes `MOVED`. */
  private enqueue(job: () => Promise<void>, quiet = false): Promise<void> {
    if (!quiet) {
      this.pending += 1
      this.changed()
    }
    const losses = this.losses
    const run = this.last.then(async () => {
      this.known = losses
      try {
        if (!this.closed) await job()
      } catch (e) {
        if (e !== MOVED && !quiet && !this.closed) this.say(`The ticket was not changed: ${why(e)}`)
      } finally {
        if (!quiet) {
          this.pending -= 1
          if (!this.closed) this.changed()
        }
      }
    })
    this.last = run
    return run
  }

  /** Before a job that needs the working ticket: the selection was told, and the symbol's own
   * ticket was looked for. */
  private async ready(): Promise<void> {
    if (!this.spoken) {
      let timer: ReturnType<typeof setTimeout> | undefined
      await new Promise<void>((resolve) => {
        this.whenSpoken.push(resolve)
        timer = setTimeout(resolve, SELECTION_MS)
      })
      clearTimeout(timer)
      if (this.closed) throw MOVED
      if (!this.spoken) throw new Error('the backend has not said which ticket is selected')
    }
    if (!this.looked) await this.find()
  }

  /** The saved ticket that a save would replace and that has other legs; null for none. */
  private async taken(): Promise<SavedRecord | null> {
    const record = this.record
    if (record === null) return null
    const name = record.body.name ?? (await this.named(record))
    const saved = await this.routes.savedList(this.underlying)
    const legs = record.body.legs ?? []
    return saved.find((one) => one.name === name && !sameLegs(one.body.legs ?? [], legs)) ?? null
  }

  /** The generated name of a record: the backend tells it with the evaluation of that revision, so
   * after a fresh edit it is waited for. Throws when it does not come. */
  private async named(record: Held): Promise<string> {
    const known = () =>
      this.generated?.id === record.id && this.generated.revision >= record.revision
    if (!known()) {
      let timer: ReturnType<typeof setTimeout> | undefined
      await new Promise<void>((resolve) => {
        const look = () => {
          if (known() || this.closed) resolve()
          else this.whenNamed.push(look)
        }
        look()
        timer = setTimeout(resolve, NAME_MS)
      })
      clearTimeout(timer)
    }
    if (this.closed) throw MOVED
    if (!known()) {
      throw new Error(
        'its generated name has not come yet: give it a name, or save it again in a moment',
      )
    }
    return this.generated?.name ?? ''
  }

  /** The symbol's own working ticket: the newest of its list, or none. Throws when the list
   * did not come: then it is not known, and nothing is made in its place. A ticket that was shown
   * and is not in the list was deleted elsewhere. */
  private async find(): Promise<void> {
    const tickets = await this.routes.list(this.underlying)
    const [newest] = tickets
    this.looked = true
    const id = newest?.id ?? null
    const shown = this.record?.id
    if (shown !== undefined && !tickets.some((ticket) => ticket.id === shown)) {
      this.gone(id === null ? GONE : `${GONE}; this is the last changed of the others`)
    }
    if (id === this.followed) {
      if (
        newest !== undefined &&
        (this.record === null || this.record.revision < newest.revision)
      ) {
        this.take(newest, false)
      }
      return
    }
    this.followed = id
    this.record = null
    if (newest !== undefined) this.take(newest, false)
    else this.changed()
    this.tellGone()
  }

  /** The followed ticket was found gone. */
  private gone(words: string): void {
    this.losses += 1
    this.lost = words
  }

  /** Say that the followed ticket is gone, where that was found after the job under way was asked
   * for: the edits' answers take the word away, and this one was not read yet. */
  private tellGone(): void {
    if (this.losses > this.known) this.say(this.lost)
  }

  /** One step on the working ticket: `change` on its record, `anew` where there is none or it
   * is gone (null: nothing is made), and the answers of the routes as the head says. */
  private async step(
    change: (record: Held) => Promise<TicketRecord>,
    anew: () => Promise<TicketRecord | null>,
  ): Promise<void> {
    await this.ready()
    // The ticket is known by its id, and neither its topic nor a route has told it yet: read it.
    if (this.record === null && this.followed !== null) {
      try {
        this.take(await this.routes.read(this.followed), false)
      } catch (e) {
        if (status(e) !== 404) throw e
      }
    }
    const made = async (): Promise<void> => {
      const shown = this.record !== null
      const record = await anew()
      if (shown) {
        this.gone(record === null ? GONE : `${GONE}; this is a new one, with the last change alone`)
      }
      if (record === null) {
        if (this.record !== null || this.followed !== null) {
          this.record = null
          this.followed = null
          this.changed()
        }
        return
      }
      this.adopt(record)
    }
    const record = this.record
    if (record === null) await made()
    else {
      try {
        this.take(await change(record))
      } catch (e) {
        if (status(e) === 404) await made()
        else if (status(e) !== 409) throw e
        else {
          // An older revision: the newest ticket, and the same step once more.
          let newest: TicketRecord | null = null
          try {
            newest = await this.routes.read(record.id)
          } catch (again) {
            if (status(again) !== 404) throw again
          }
          if (newest === null) await made()
          else {
            this.take(newest)
            try {
              this.take(await change(newest))
            } catch (again) {
              if (status(again) !== 409) throw again
              this.say(
                'The ticket was changed elsewhere at the same moment: the click was not taken.',
              )
              return
            }
          }
        }
      }
    }
    // The answers of the routes have taken the word away: it is of this very edit.
    this.tellGone()
    await this.choose()
  }

  /** The working ticket is one that this store made: a change of the followed ticket of its
   * own, which is no reason to drop the answers under way. */
  private adopt(made: TicketRecord): void {
    this.followed = made.id
    this.looked = true
    this.take(made)
  }

  /** Select the working ticket where the selection told last does not name it. */
  private async choose(): Promise<void> {
    const id = this.followed
    if (id === null || this.selected === id) return
    try {
      await this.routes.select({ ticket: id })
      this.selected = id
    } catch (e) {
      if (e === MOVED) throw e
      this.say(`The ticket was changed, but it is not the selected one: ${why(e)}`)
    }
  }

  /** A ticket that was made, and whose answer came too late (`guarded`). A store that was
   * closed leaves it: it is the symbol's working ticket, and is found when the symbol is opened
   * again. Where another ticket of the symbol was selected meanwhile, nothing would reach it:
   * it is deleted, and the click is said not to be taken. */
  private orphaned(made: TicketRecord): void {
    if (this.closed) return
    void this.calls.remove(made.id).catch(() => {})
    this.say('Another ticket was selected at the same moment: the click was not taken.')
  }

  private take(record: TicketRecord, hush = true): void {
    const { id, underlying, revision, body } = record
    this.record = { id, underlying, revision, body }
    if (hush) this.said = null
    this.changed()
  }

  private say(text: string): void {
    this.said = text
    this.changed()
  }
}
