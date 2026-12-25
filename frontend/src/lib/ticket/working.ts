/** The working ticket of the workbench and its edits (WB-04; decided 2026-12-04, item 19, and
 * 2026-12-05, decision 2 of WP-1.5R part 2).
 *
 * - **Which ticket.** The one the selection names, when its underlying is the workbench's symbol
 *   (`follow`). Else the newest working ticket of the symbol, which the page looks for by the
 *   list of the symbol's tickets: a symbol keeps its working ticket, and a ticket of a symbol
 *   that was left is reached again. Looking writes no selection. Where the symbol has none, the
 *   first edit makes one.
 * - **An unlinked window keeps its own ticket** (decided 2026-12-20, WP-1.8, part 3b, decisions 1, 2
 *   and 8; read from `selects`, which may change). It shows the ticket its address named, or the
 *   one it showed when it was unlinked, or else the symbol's newest, looked for once (detail a);
 *   then nothing that is selected elsewhere moves it. It changes only by the person: Clear, New,
 *   Copy (`fresh`), a ticket taken from the list (`show`), a deletion (`discard`). Where its ticket
 *   is deleted elsewhere it shows none and says so, and its first click makes a ticket without a look
 *   at the list (`holdNone`, also for an address whose ticket is gone, detail b). Linked again, it
 *   follows the selection as soon as that is told to it once more.
 * - **Clear, New and Copy make a new ticket** (decisions 4 and 5): a linked window selects it, an
 *   unlinked one holds it; the old one stays among the symbol's working tickets. Nothing is made from
 *   an empty ticket, or where none is shown (detail c).
 * - **The symbol's working tickets** are read as a quiet job (`tickets`) and any of them is deleted
 *   (`discard`; decision 6). The ticket shown, deleted there: in a linked window the symbol's next one
 *   takes its place, in an unlinked one none (detail d).
 * - **The selection follows the edits.** After an edit that succeeded the ticket is selected,
 *   when the selection that was told last does not name it. So the first edit selects, and a
 *   selection that failed is made by the next edit. Not in an unlinked window, which moves no other
 *   (`selects`; decided 2026-12-19).
 * - **A look keeps the ticket that is shown** while the symbol's list has it (decided 2026-12-20,
 *   WP-1.8, part 3): an older one that the address opened (`open`) is not pushed out by the symbol's
 *   newest when the selection speaks of something else.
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
 *   or none. The word stays until it is closed or the next edit; and it goes when a selection brings
 *   another ticket into the place, above which it would be said of the wrong one (WP-1.8R, session 3).
 * - **An answer takes away only a word that stood before its own job was asked** (WP-1.8R, session 3;
 *   the review of 2026-12-23). "Until the next edit" means an edit that the person made after the word:
 *   until then every answer of the queue emptied `said`, so the word of a click that was refused, or not
 *   made, was gone some milliseconds later where another click had been waiting behind it, and nothing
 *   was left to say that a leg is missing. `spoke` counts the words; a job keeps the count of its asking.
 * - **The record is of the workbench's symbol** (WP-1.8R, session 3). A ticket that the address named
 *   and that could not be read then is followed by its id alone (`open`), so its underlying is not
 *   known: a record of another underlying is not taken (`told`, `readFollowed`), and the symbol's list
 *   is looked at instead.
 * - **What the person did belongs to the ticket it was done on** (decided 2026-12-19, decision 7 of
 *   WP-1.8; until then an edit that waited through a deletion landed on the symbol's next ticket).
 *   `place` rises when another ticket takes the place of the one shown, or none does, and not by a
 *   job of this store: an edit, a load, a save or a delete that was asked under another number is not
 *   made, and that is said (`unmade`). So is one whose call was not made yet when the place went to
 *   another. An edit that meets the 404 of its own ticket is made anew, as above.
 * - **The symbol's list is looked at once more before its first ticket is made** (decided 2026-12-20):
 *   an unlinked window selects nothing, so the ticket that it made is told to nobody, and the symbol
 *   would have two. One that is found takes the place of the empty ticket.
 * - **The questions end with the ticket** (decision 10 of 2026-12-19): when the store is closed or told
 *   to follow another ticket, what it reads is aborted (`guarded`), so the queue goes on at once and
 *   no refusal of it reaches the browser's console. A change is never aborted: it may have been made.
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
  Leaving,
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
  /** `signal`, here and below: the store has left the ticket, and nobody waits for the answer. */
  read(id: string, signal?: Leaving): Promise<TicketRecord>
  replace(id: string, revision: number, body: TicketBody): Promise<TicketRecord>
  /** The working tickets of an underlying, the one changed last first. */
  list(underlying: string, signal?: Leaving): Promise<TicketRecord[]>
  remove(id: string): Promise<void>
  save(id: string): Promise<SavedRecord>
  load(id: string, revision: number, saved: string): Promise<TicketRecord>
  select(selection: SelectionRecord): Promise<SelectionRecord>
  /** The saved tickets of an underlying. */
  savedList(underlying: string, signal?: Leaving): Promise<SavedRecord[]>
  savedDelete(id: string): Promise<void>
  /** The P/L over price and date (WP-1.7). */
  grid(id: string, query: GridQuery, signal?: Leaving): Promise<GridRecord>
  /** The probability below a price (WP-1.7). */
  below(id: string, query: BelowQuery, signal?: Leaving): Promise<BelowRecord>
}

/** What a look at the saved tickets gave: the list, or why there is none. */
export type SavedAnswer = { saved: SavedRecord[] } | { error: string }

/** What a look at the symbol's working tickets gave: the list, the one changed last first, or why
 * there is none. */
export type TicketsAnswer = { tickets: TicketRecord[] } | { error: string }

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

/** The body of a ticket made by Clear or New: no legs, the limit following the mid, the generated
 * name, the basis of cost. */
export const emptied: Edit = () => ({ legs: [], basis: 'cost', name: null, limit: null })

/** The body of a copy (decision 5, and the plan's proposal 5 of 2026-12-21): the legs and the basis of
 * the ticket shown; the generated name, and the limit following the mid. */
export const copied: Edit = (body) => ({
  legs: structuredClone(body.legs ?? []),
  basis: body.basis,
  name: null,
  limit: null,
})

/** The word for a ticket that was deleted elsewhere. */
const GONE = 'The ticket shown here was deleted elsewhere'

/** The words for what was not made, since another ticket has taken the place of its own. */
const TAKEN = 'Another ticket has taken the place of the one shown'
const WAITED = 'a change that still waited was not made'

/** The answer came for a store that is closed, or that follows another ticket by now. */
const MOVED = Symbol('the working ticket has moved on')
/** What the person did was done on a ticket that is no longer shown. */
const PASSED = Symbol('another ticket has taken the place')

function why(e: unknown): string {
  return e instanceof Error ? e.message : String(e)
}

function status(e: unknown): number {
  return e instanceof CallFailed ? e.status : -1
}

/** What the guard asks of the store, and tells it. */
interface Watch {
  /** Rises when the store is closed or is told to follow another ticket: whatever a call that was
   * made before answers after, counts for nothing. */
  epoch(): number
  /** Aborted when the epoch rises: the calls that read end then. */
  leaving(): AbortSignal
  /** A call that changes something goes out; then, that it was made, or that this is not known. */
  sent(): void
  made(): void
  /** A ticket that a `create` made all the same, after the epoch rose. */
  orphan(made: TicketRecord): void
}

/** The routes behind the guard. */
function guarded(calls: Calls, { epoch, leaving, sent, made, orphan }: Watch): Calls {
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
  /** A call that changes the ticket. */
  function change<T>(call: () => Promise<T>, late?: (answer: T) => void): Promise<T> {
    sent()
    const answer = call().then(
      (answer) => {
        made()
        return answer
      },
      (e: unknown) => {
        // No answer at all: whether it was made is not known, and nothing is said of it.
        if (status(e) === 0) made()
        throw e
      },
    )
    return look(answer, late)
  }
  return {
    create: (underlying, body) => change(() => calls.create(underlying, body), orphan),
    read: (id) => look(calls.read(id, leaving())),
    replace: (id, revision, body) => change(() => calls.replace(id, revision, body)),
    list: (underlying) => look(calls.list(underlying, leaving())),
    remove: (id) => change(() => calls.remove(id)),
    save: (id) => change(() => calls.save(id)),
    load: (id, revision, saved) => change(() => calls.load(id, revision, saved)),
    select: (selection) => look(calls.select(selection)),
    savedList: (underlying) => look(calls.savedList(underlying, leaving())),
    savedDelete: (id) => look(calls.savedDelete(id)),
    grid: (id, query) => look(calls.grid(id, query, leaving())),
    below: (id, query) => look(calls.below(id, query, leaving())),
  }
}

export class Working {
  /** The newest record of the working ticket; null while there is none, or none was told yet. */
  record: Held | null = null
  /** A word to the user: why the last edit was not made. Null for none. */
  said: string | null = null
  /** Edits, loads, saves and deletes under way or waiting. */
  pending = 0
  /** Rises when another ticket takes the place of the one shown, or none does (see the head). What
   * stands open on the ticket closes then: the quantity control, the question of Save. */
  place = 0

  private readonly underlying: string
  private readonly calls: Calls
  /** The routes, behind the guard: the only way this module reaches them. */
  private readonly routes: Calls
  private readonly changed: () => void
  /** An edit that succeeded selects its ticket: the window is linked. */
  private readonly selects: () => boolean
  /** The id of the working ticket: the selection's, or the symbol's newest. */
  private followed: string | null = null
  /** The ticket that the selection names, as it was told last, of whatever symbol. */
  private selected: string | null = null
  /** The symbol's own ticket is known: the selection named it, or it was looked for. */
  private looked = false
  /** An unlinked window holds no ticket by what happened (decision 8, details b and d): it looks
   * for none, and its first click makes one without a look at the list. */
  private alone = false
  /** A look for it waits in the queue. */
  private looking = false
  /** It was known once which ticket is shown, or that there is none: from then on another one takes
   * its place. */
  private settled = false
  /** Rises when the store is closed or told to follow another ticket (`guarded`). */
  private epoch = 0
  private leaving = new AbortController()
  /** What the person did and whose call has not gone out yet. */
  private waiting = 0
  /** Of the job under way: its call has gone out, and it was made; and how many words had been said
   * when it was asked for. */
  private job = { sent: true, made: true, spoke: 0 }
  /** How many words were said to the user. */
  private spoke = 0
  /** A word that stands only until the followed ticket is told: it could not be read when the window
   * opened on it (`tell`). */
  private untilTold: string | null = null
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
  /** The `place` that the last loss made. */
  private lostAt = 0
  /** A loss was found, and the next change of the place is its. */
  private lostNow = false
  /** `losses` when the job under way was asked for: what was lost since, the person had not read. */
  private known = 0

  constructor(
    underlying: string,
    calls: Calls,
    changed: () => void,
    selects: () => boolean = () => true,
  ) {
    this.underlying = underlying
    this.calls = calls
    this.changed = changed
    this.selects = selects
    this.routes = guarded(calls, {
      epoch: () => this.epoch,
      leaving: () => this.leaving.signal,
      sent: () => {
        if (!this.job.sent) this.waiting -= 1
        this.job.sent = true
        this.job.made = false
      },
      made: () => (this.job.made = true),
      orphan: (made) => this.orphaned(made),
    })
  }

  /** The id of the working ticket, for its topic; null for none. */
  get id(): string | null {
    return this.followed
  }

  /** Show this ticket of the symbol, which the address of the window named. Before the selection
   * is told: a ticket that it names then is shown in its place. */
  open(id: string): void {
    if (this.closed) return
    this.followed = id
    this.looked = true
    this.settled = true
    this.changed()
  }

  /** An unlinked window holds no ticket, as its address named one that is gone (detail b). */
  holdNone(): void {
    if (this.closed) return
    this.followed = null
    this.record = null
    this.looked = true
    this.settled = true
    this.alone = true
    this.changed()
  }

  /** What the selection says: the ticket it names when that is of this underlying; else the
   * symbol's own is looked for. Null: the selection names nothing. An unlinked window takes only
   * that the selection was told: its ticket is its own. */
  follow(selection: { symbol: string; ticket: string } | null): void {
    if (this.closed) return
    this.selected = selection === null || selection.ticket === '' ? null : selection.ticket
    if (!this.selects()) {
      this.heard()
      return
    }
    this.alone = false
    const named =
      this.selected !== null && selection?.symbol === this.underlying ? this.selected : null
    if (named !== null) {
      this.looked = true
      if (named !== this.followed) {
        this.leave()
        if (this.settled) this.place += 1
        // The word of a ticket that was deleted is not said above the one that comes now.
        if (this.said !== null && this.said === this.lost) this.said = null
        this.followed = named
        if (this.record !== null && this.record.id !== named) this.record = null
        this.settled = true
        this.changed()
      } else this.settled = true
    } else if (!this.looking) {
      // The symbol keeps its working ticket: the newest one, which may be the one followed.
      this.looked = false
      this.looking = true
      void this.enqueue(async () => {
        this.looking = false
        if (!this.looked) await this.find()
      }, 'quiet')
    }
    this.spoken = true
    for (const go of this.whenSpoken.splice(0)) go()
  }

  /** An unlinked window heard the selection. The first time it looks at the symbol's list once: the
   * ticket it holds is read there, or found gone (decision 8); where it holds none, the symbol's
   * newest is taken and held (detail a). Not where it holds none by what happened. */
  private heard(): void {
    if (!this.spoken && !this.looking && !this.alone) {
      this.looking = true
      void this.enqueue(async () => {
        this.looking = false
        await this.find()
      }, 'quiet')
    }
    this.spoken = true
    for (const go of this.whenSpoken.splice(0)) go()
  }

  /** A message of the topic `ticket`. */
  told(ticket: Ticket): void {
    if (this.closed || ticket.id !== this.followed) return
    if (ticket.underlying !== this.underlying) {
      // Followed by its id alone, and of another symbol: the symbol's list says what is shown here.
      this.ended(ticket.id)
      return
    }
    const { id, revision, generatedName: name } = ticket
    this.generated = { id, revision, name }
    for (const go of this.whenNamed.splice(0)) go()
    // A message of the revision that is held brings new values and no new record.
    if (this.record?.id === ticket.id && ticket.revision <= this.record.revision) return
    this.record = heldOf(ticket)
    this.read()
    this.changed()
  }

  /** The backend has ended the topic of a ticket as of no ticket it has. Where it is the followed
   * one the symbol's tickets are looked at again: a ticket that was deleted elsewhere goes from the
   * page (`find`). The selection does not tell it, unless it named the ticket. */
  ended(id: string): void {
    if (this.closed || id !== this.followed) return
    void this.enqueue(async () => {
      if (id === this.followed) await this.find()
    }, 'quiet')
  }

  /** Make an edit of the body, after what waits. An edit that makes no leg of no ticket makes
   * no ticket. */
  edit(edit: Edit): Promise<void> {
    return this.enqueue((place) =>
      this.step(
        place,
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
    return this.enqueue((place) =>
      this.step(place, into, async () => {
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
    await this.enqueue(async (place) => {
      await this.ready()
      this.still(place)
      const id = this.followed
      if (id === null) throw new Error('there is no ticket to save')
      if (this.record === null) await this.readFollowed(id)
      const taken = await this.taken()
      got.answer =
        taken !== null && taken.id !== replace ? { taken } : { saved: await this.routes.save(id) }
    }, 'save')
    return got.answer ?? null
  }

  /** A new ticket in place of the one shown, after what waits (Clear and New: `emptied`; Copy:
   * `copied`): `make` gives its body from the body shown when its turn comes. A linked window selects
   * it, an unlinked one holds it. Nothing is made where neither has a leg (detail c), and nothing
   * where another ticket took the place before its turn: it was asked on the ticket shown. */
  fresh(make: Edit): Promise<void> {
    return this.enqueue(async (place) => {
      await this.ready()
      this.still(place)
      if (this.record === null && this.followed !== null) {
        try {
          await this.readFollowed(this.followed)
        } catch (e) {
          if (status(e) !== 404) throw e
        }
      }
      const shown = this.record?.body ?? EMPTY
      const body = make(shown)
      if ((body.legs ?? []).length === 0 && (shown.legs ?? []).length === 0) return
      this.replaced(await this.routes.create(this.underlying, body))
      await this.choose()
    })
  }

  /** Show a ticket of the symbol's list in place of the one shown, after what waits (decision 6,
   * detail f): a linked window selects it. Made whatever was shown, since it names its ticket. */
  show(id: string): Promise<void> {
    return this.enqueue(async () => {
      await this.ready()
      if (id === this.followed) return
      let record: TicketRecord
      try {
        record = await this.routes.read(id)
      } catch (e) {
        if (status(e) !== 404) throw e
        this.say('The ticket chosen is not there any more.')
        return
      }
      this.replaced(record)
      await this.choose()
    })
  }

  /** Delete the working ticket, after what waits: the way to start afresh. The symbol's next
   * working ticket is then looked for, as when the symbol is opened. */
  remove(): Promise<void> {
    return this.enqueue(async (place) => {
      await this.ready()
      this.still(place)
      const id = this.followed
      if (id === null) return
      try {
        await this.routes.remove(id)
      } catch (e) {
        if (status(e) !== 404) throw e
      }
      this.followed = null
      this.record = null
      this.quiet()
      this.looked = false
      // The next ticket comes by this job, and takes nobody's place.
      this.settled = false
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
      }, 'quiet')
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
    }, 'quiet')
    return got.error ?? null
  }

  /** The symbol's working tickets, the one changed last first, after what waits (decision 6): the
   * list, or why there is none; null when the store is closed. A quiet job, as `saved`. */
  async tickets(): Promise<TicketsAnswer | null> {
    for (let tries = 0; tries < 2; tries += 1) {
      const got: { answer?: TicketsAnswer | typeof MOVED } = {}
      await this.enqueue(async () => {
        try {
          got.answer = { tickets: await this.routes.list(this.underlying) }
        } catch (e) {
          got.answer = e === MOVED ? MOVED : { error: why(e) }
        }
      }, 'quiet')
      if (this.closed || got.answer === undefined) return null
      if (got.answer !== MOVED) return got.answer
    }
    return { error: 'another ticket was followed while the list was read' }
  }

  /** Delete a working ticket of the symbol's list, after what waits: null when it is gone, also when
   * it was gone already (404); else why it is not. A quiet job: its answer goes to the one who asked.
   * The ticket shown: in a linked window the symbol's next one takes its place, in an unlinked one
   * none, with no word, since the person did it here (detail d). */
  async discard(id: string): Promise<string | null> {
    const got: { error?: string } = {}
    await this.enqueue(async () => {
      try {
        await this.routes.remove(id)
      } catch (e) {
        if (e === MOVED) return
        if (status(e) !== 404) {
          got.error = why(e)
          return
        }
      }
      if (id !== this.followed) return
      this.leave()
      this.place += 1
      this.followed = null
      this.record = null
      this.quiet()
      if (this.selects()) {
        this.looked = false
        // The next ticket comes by this job, and takes nobody's place: the place rose already.
        this.settled = false
        this.changed()
        await this.find()
      } else {
        this.looked = true
        this.alone = true
        this.changed()
      }
    }, 'quiet')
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
    }, 'quiet')
    return this.closed ? null : (got.asked ?? null)
  }

  /** A word to the user from the panel, in the same place as the words of the routes: why what
   * the person did was not sent (a limit typed without a side the page can give it). `untilTold`: it
   * says that the followed ticket could not be read, and goes when the ticket is told after all. */
  tell(text: string, untilTold = false): void {
    if (this.closed) return
    this.say(text)
    this.untilTold = untilTold ? text : null
  }

  /** Take the word to the user away. */
  hush(): void {
    if (this.said === null) return
    this.said = null
    this.changed()
  }

  /** True where something that the person did still waited: it is not made, and the one who closes
   * the store has to say so. */
  close(): boolean {
    const waited = this.waiting > 0
    this.closed = true
    this.leave()
    for (const go of this.whenSpoken.splice(0)) go()
    return waited
  }

  /** The ticket that was shown is left: what was asked of it counts for nothing, and what only reads
   * is ended. */
  private leave(): void {
    this.epoch += 1
    this.leaving.abort()
    this.leaving = new AbortController()
    // A save that waits for the generated name of the ticket that is left waits no longer.
    for (const go of this.whenNamed.splice(0)) go()
  }

  // ------------------------------------------------------------------ the queue

  /** Run a job after those that wait; it is given the `place` it was asked under. `kind`: `quiet` is
   * no doing of the person: it does not count as pending, and its failure is no word to the user.
   * The one place that takes `MOVED` and `PASSED`. */
  private enqueue(
    job: (place: number) => Promise<void>,
    kind: 'change' | 'save' | 'quiet' = 'change',
  ): Promise<void> {
    const quiet = kind === 'quiet'
    if (!quiet) {
      this.pending += 1
      this.waiting += 1
      this.changed()
    }
    const { losses, place, spoke } = this
    const run = this.last.then(async () => {
      this.known = losses
      const mine = { sent: quiet, made: quiet, spoke }
      this.job = mine
      try {
        if (!this.closed) await job(place)
      } catch (e) {
        if (quiet || this.closed) return
        if (e === PASSED || (e === MOVED && !mine.made)) this.unmade(kind)
        else if (e !== MOVED) this.say(`The ticket was not changed: ${why(e)}`)
      } finally {
        if (!mine.sent) this.waiting -= 1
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

  /** The ticket shown is still the one that the job under way was asked on. */
  private still(place: number): void {
    if (place !== this.place) throw PASSED
  }

  /** Say that what the person did was not made: its ticket is no longer the one shown. */
  private unmade(kind: 'change' | 'save'): void {
    // The ticket was deleted elsewhere: what was said of that stands first.
    const lost = this.lostAt === this.place && this.place > 0
    if (kind === 'save') {
      this.say(
        lost
          ? `${this.lost}. The deleted ticket was not saved.`
          : 'The ticket was not saved: another ticket has taken its place.',
      )
    } else {
      this.say(lost ? `${this.lost}. A${WAITED.slice(1)}.` : `${TAKEN}: ${WAITED}.`)
    }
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
    const { epoch } = this
    const left = () => this.epoch !== epoch
    if (!known()) {
      let timer: ReturnType<typeof setTimeout> | undefined
      await new Promise<void>((resolve) => {
        const look = () => {
          if (known() || left()) resolve()
          else this.whenNamed.push(look)
        }
        look()
        timer = setTimeout(resolve, NAME_MS)
      })
      clearTimeout(timer)
    }
    if (left()) throw MOVED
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
    const kept = tickets.find((ticket) => ticket.id === this.followed)
    // An unlinked window whose ticket is gone shows none (decision 8), and one that holds none by
    // what happened looks for none.
    const alone = !this.selects()
    const lost = alone && this.followed !== null && kept === undefined
    if (lost) this.alone = true
    const newest = kept ?? (alone && this.alone ? undefined : tickets.at(0))
    this.looked = true
    const id = newest?.id ?? null
    const shown = this.record?.id
    if (shown !== undefined && !tickets.some((ticket) => ticket.id === shown)) {
      this.gone(id === null ? GONE : `${GONE}; this is the last changed of the others`)
    }
    const settled = this.settled
    this.settled = true
    if (id === this.followed) {
      if (
        newest !== undefined &&
        (this.record === null || this.record.revision < newest.revision)
      ) {
        this.take(newest, false)
      }
      return
    }
    if (settled) {
      this.place += 1
      if (this.lostNow) this.lostAt = this.place
    }
    this.lostNow = false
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
    this.lostNow = true
  }

  /** Say that the followed ticket is gone, where that was found after the job under way was asked
   * for: the edits' answers take the word away, and this one was not read yet. */
  private tellGone(): void {
    if (this.losses > this.known) this.say(this.lost)
  }

  /** One step on the working ticket, as it was asked under `place`: `change` on its record, `anew`
   * where there is none or it is gone (null: nothing is made), and the answers of the routes as the
   * head says. */
  private async step(
    place: number,
    change: (record: Held) => Promise<TicketRecord>,
    anew: () => Promise<TicketRecord | null>,
  ): Promise<void> {
    const known = this.looked
    await this.ready()
    // Before the symbol's first ticket is made: another window may have made one, and an unlinked one
    // tells nobody. Not where an unlinked window holds none by what happened (decision 8).
    if (this.followed === null && known && !this.alone) await this.find()
    this.still(place)
    // The ticket is known by its id, and neither its topic nor a route has told it yet: read it.
    if (this.record === null && this.followed !== null) {
      try {
        await this.readFollowed(this.followed)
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
    this.alone = false
    this.take(made)
  }

  /** Another ticket takes the place of the one shown, by what the person did here (`fresh`, `show`):
   * what stands open on the ticket shown closes, and what was asked of it counts for nothing. */
  private replaced(record: TicketRecord): void {
    this.leave()
    if (this.settled) this.place += 1
    this.settled = true
    this.adopt(record)
  }

  /** Select the working ticket where the selection told last does not name it. */
  private async choose(): Promise<void> {
    const id = this.followed
    if (id === null || this.selected === id || !this.selects()) return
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

  /** Read the followed ticket, which is known by its id alone. One of another underlying is not this
   * symbol's: the symbol's list is looked at, and what was asked on it is not made. */
  private async readFollowed(id: string): Promise<void> {
    const record = await this.routes.read(id)
    if (record.underlying !== this.underlying) {
      await this.find()
      throw PASSED
    }
    this.take(record, false)
  }

  private take(record: TicketRecord, hush = true): void {
    const { id, underlying, revision, body } = record
    this.record = { id, underlying, revision, body }
    this.read()
    if (hush) this.quiet()
    this.changed()
  }

  /** The followed ticket is told: a word that it could not be read is over. */
  private read(): void {
    if (this.untilTold === null) return
    if (this.said === this.untilTold) this.said = null
    this.untilTold = null
  }

  /** An answer of the job under way takes the word away, where the word stood before the job was
   * asked for: one that was said since, the person had not read when they asked. */
  private quiet(): void {
    if (this.job.spoke === this.spoke) this.said = null
  }

  private say(text: string): void {
    this.said = text
    this.spoke += 1
    this.untilTold = null
    this.changed()
  }
}
