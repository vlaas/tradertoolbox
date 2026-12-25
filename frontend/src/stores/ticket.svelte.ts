/** The working ticket of the workbench (WB-04; decided 2026-12-04, items 18 and 19, and
 * 2026-12-05): the ticket that the selection names for the underlying, or the symbol's newest
 * one, read from the topics `selection` and `ticket`, and changed over REST. The rules are in
 * `lib/ticket/working.ts`; this store wraps them in runes and holds the subscription of its ticket,
 * on the base of the topic stores (`stores/topic.svelte.ts`). The selection is the window's, one for
 * every symbol it shows, and is handed to this store (`stores/following.svelte.ts`; WP-1.8).
 *
 * - The chain reads `marks` and `counts`: what the ticket holds of each contract and of each
 *   expiration. They follow the record, which the answer of an edit and the topic both tell.
 * - **The record has every leg; the figures are of the legs that count** (WP-1.6Z; `counts` in
 *   `lib/ticket/step.ts`). A leg at zero and a leg left out are legs of `record` and rows of
 *   `ticket.leg`, each with its marks; the totals, the payoff, the numbers and `totals.legs` are
 *   of the others. A reader that draws a figure of the legs filters by `counts`.
 * - `ticket` is the whole ticket with its evaluation as the topic told it last, for the panels
 *   of WP-1.6. The backend values a ticket while a page subscribes to it. `behind` says that it
 *   is of an older revision than the record: an edit was answered and the topic has not told its
 *   evaluation yet.
 * - **What of it is live** (UI-05; `lib/ticket/live.ts`): `legs`, `totals` and `numberState`,
 *   and `reason` when nothing of it is. The panel draws it.
 * - Everything that changes the ticket goes through the one queue of the working ticket: the
 *   clicks of the chain, the limit, the name and the basis, load, save and delete; and, for the
 *   panel (WP-1.6), the steps and typed quantities of a leg, a held position added and its
 *   purchase price, a step of the limit (`edit`), Clear, and the saved tickets' list and delete
 *   (`saved`, `forget`).
 * - The panel's own words (a limit typed without a side) stand where the edits' words stand
 *   (`say`): one place for every word to the user on the ticket.
 * - **The symbol's tickets** (WP-1.8, part 3b; decided 2026-12-20): Clear and New make a new empty
 *   ticket and Copy one with the legs shown; the menu of tickets lists the symbol's working tickets,
 *   shows one (`show`) and deletes one (`discard`). An unlinked window keeps its own ticket: `id` is
 *   what its address holds (`Workbench.svelte`).
 * - A page that was hidden loses the subscription of its ticket and gets it again when it is
 *   shown (`lib/connection.ts`); the record stays meanwhile, and an edit is made from it. */
import { create } from '@bufbuild/protobuf'
import { RefusalKind, type Refused, TicketTopicSchema } from '../gen/s3t/wire/v1/channel_pb'
import type { Probability, Ticket } from '../gen/s3t/wire/v1/ticket_pb'
import {
  savedDelete,
  savedList,
  selectionSet,
  ticketBelow,
  ticketCreate,
  ticketDelete,
  ticketGrid,
  type TicketLeg,
  ticketList,
  ticketLoad,
  ticketRead,
  ticketReplace,
  ticketSave,
} from '../lib/api'
import type { SubscriptionState } from '../lib/connection'
import type { Reason, RowState } from '../lib/live'
import { legLive, type LegLive, numberLive, totalsLive, type TotalsLive } from '../lib/ticket/live'
import {
  addLeg,
  type Contract,
  type LegKey,
  legCounts,
  marksOf,
  removeLeg,
  setCost,
  setOut,
  setQuantity,
  step,
  stepLeg,
  without,
} from '../lib/ticket/step'
import {
  type Asked,
  type Calls,
  type Edit,
  type Held,
  onLegs,
  copied,
  emptied,
  type SaveAnswer,
  type SavedAnswer,
  type TicketsAnswer,
  Working,
} from '../lib/ticket/working'
import type { Reader } from '../lib/topic'
import { liveBasis } from './basis'
import type { Selections } from './following.svelte'
import { TopicStore } from './topic.svelte'

const CALLS: Calls = {
  create: ticketCreate,
  read: ticketRead,
  replace: ticketReplace,
  list: ticketList,
  remove: ticketDelete,
  save: ticketSave,
  load: ticketLoad,
  select: selectionSet,
  savedList,
  savedDelete,
  grid: ticketGrid,
  below: ticketBelow,
}

const TICKET: Reader<Ticket | null> = {
  empty: null,
  apply(_, message) {
    if (message.body.case !== 'ticket') throw new Error('not a message of this topic')
    return message.body.value
  },
}

const NOTHING: TotalsLive = { state: 'none', legs: 0, quoted: 0, notLive: 0, spot: 'none' }

export class TicketStore {
  readonly underlying: string
  /** The record of the working ticket; null while there is none. */
  record = $state.raw<Held | null>(null)
  /** Why the last edit was not made; null for none. */
  said = $state<string | null>(null)
  /** Edits, loads, saves and deletes under way or waiting. */
  pending = $state(0)
  /** Rises when another ticket takes the place of the one shown, or none does, and not by an edit of
   * this window: what stands open on the ticket closes then (`Working.place`). */
  place = $state(0)
  /** The id of the ticket shown; null for none. */
  id = $state<string | null>(null)

  /** The quantities of the new and the held legs, by the contract (`contractId`), and whether
   * each counts. */
  marks = $derived(marksOf(this.record?.body.legs ?? []))
  /** The number of legs that count of each expiration, by its key. */
  counts = $derived(legCounts(this.record?.body.legs ?? []))

  private readonly working: Working
  /** Ends the listening to the selection. */
  private readonly unlisten: () => void
  /** The subscription of the working ticket; null while there is none. */
  private feed = $state.raw<TopicStore<Ticket | null> | null>(null)
  private fed: string | null = null
  private closed = false

  /** `selections`: what the window follows, which outlives this store (`stores/following.svelte.ts`).
   * `open`: the ticket that the address of the window named. `none`: the address of an unlinked
   * window named a ticket that is gone, and it shows none (detail b). `word`: what is to be said of
   * the ticket from the start. `unread`: the word says that `open` could not be read, and goes when
   * the ticket is told after all. */
  constructor(
    underlying: string,
    selections: Selections,
    {
      open = null,
      none = false,
      word = null,
      unread = false,
    }: { open?: string | null; none?: boolean; word?: string | null; unread?: boolean } = {},
    calls: Calls = CALLS,
  ) {
    this.underlying = underlying
    this.working = new Working(
      underlying,
      calls,
      () => this.sync(),
      () => selections.linked,
    )
    if (open !== null) this.working.open(open)
    else if (none) this.working.holdNone()
    if (word !== null) this.working.tell(word, unread && open !== null)
    this.unlisten = selections.listen((selection) => this.working.follow(selection))
  }

  /** The ticket with its evaluation, as its topic told it last; null before that. */
  get ticket(): Ticket | null {
    return this.feed?.value ?? null
  }

  /** The state of the ticket's subscription; `waiting` while there is no ticket. */
  get state(): SubscriptionState {
    return this.feed?.state ?? 'waiting'
  }

  /** How many snapshots of the ticket its topic has sent: 0 while there is no ticket. */
  get snapshots(): number {
    return this.feed?.snapshots ?? 0
  }

  /** Why nothing of the evaluated ticket is live; null when its parts are judged one by one,
   * and while there is no ticket. */
  get reason(): Reason | null {
    return this.feed?.reason ?? null
  }

  /** What the backend said when it ended the ticket's subscription; null while it did not. */
  get refused(): Refused | null {
    return this.feed?.refused ?? null
  }

  /** Since when a receipt of the ticket is live; null while nothing of it is. */
  get liveSinceUs(): number | null {
    return this.feed?.liveSinceUs ?? null
  }

  /** The evaluated ticket is of an older revision than the record: its numbers are those of the
   * ticket before the last edit. */
  behind = $derived(
    this.ticket !== null &&
      this.record !== null &&
      this.ticket.id === this.record.id &&
      this.ticket.revision < this.record.revision,
  )

  /** What each leg of the evaluated ticket is, in its order: live, not, or without a quote. */
  legs: readonly LegLive[] = $derived(
    (this.ticket?.leg ?? []).map((leg) => legLive(leg, liveBasis(), this.feed?.fresh ?? false)),
  )

  /** The one state of the totals. */
  totals: TotalsLive = $derived(
    this.ticket === null
      ? NOTHING
      : totalsLive(this.ticket, liveBasis(), this.feed?.fresh ?? false),
  )

  /** The state of one number of the ticket's probabilities. */
  numberState(number: Probability): RowState {
    return numberLive(number, this.totals, liveBasis(), this.feed?.fresh ?? false)
  }

  /** Buy (`by` above zero) or sell contracts of the new leg of a contract. At zero the leg
   * stays. */
  step(contract: Contract, by: number): void {
    void this.working.edit(onLegs((legs) => step(legs, contract, by)))
  }

  /** Remove the new leg of a contract, for good. */
  remove(contract: Contract): void {
    void this.working.edit(onLegs((legs) => without(legs, contract)))
  }

  /** Step one leg of the ticket: a new or held leg, of stock or of an option (the panel). At
   * zero the leg stays where it stands. */
  stepLeg(key: LegKey, by: number): void {
    void this.working.edit(onLegs((legs) => stepLeg(legs, key, by)))
  }

  /** Set the quantity of one leg as typed; at zero the leg stays. */
  setQuantity(key: LegKey, quantity: number): void {
    void this.working.edit(onLegs((legs) => setQuantity(legs, key, quantity)))
  }

  /** Leave one leg out of the evaluation, or take it back in: its quantity and its side are
   * kept (WP-1.6Z). An edit as any other, through the one queue. */
  leaveOut(key: LegKey, out: boolean): void {
    void this.working.edit(onLegs((legs) => setOut(legs, key, out)))
  }

  /** Change the purchase price of a held leg (WB-14). */
  setCost(key: LegKey, cost: number): void {
    void this.working.edit(onLegs((legs) => setCost(legs, key, cost)))
  }

  /** Clear: a new empty ticket in place of the one shown, which keeps its legs among the symbol's
   * working tickets (decided 2026-12-20, WP-1.8, part 3b, decision 4; until then Clear emptied the
   * ticket). A linked window selects it. Nothing is made from an empty ticket. */
  clear(): void {
    void this.working.fresh(emptied)
  }

  /** New: a new empty ticket, as Clear (decision 5). */
  startNew(): void {
    void this.working.fresh(emptied)
  }

  /** Copy: a new ticket with the legs and the basis of the one shown and the generated name. */
  copy(): void {
    void this.working.fresh(copied)
  }

  /** Show a working ticket of the symbol's list in place of the one shown. */
  show(id: string): Promise<void> {
    return this.working.show(id)
  }

  /** The symbol's working tickets, the one changed last first, or why there are none; null after
   * `close`. */
  tickets(): Promise<TicketsAnswer | null> {
    return this.working.tickets()
  }

  /** Delete a working ticket of the symbol: null when it is gone, else why not. */
  discard(id: string): Promise<string | null> {
    return this.working.discard(id)
  }

  /** Remove one leg of the ticket, for good. */
  removeLeg(key: LegKey): void {
    void this.working.edit(onLegs((legs) => removeLeg(legs, key)))
  }

  /** Add a leg, last: a held position entered by hand (WB-14). */
  add(leg: TicketLeg): void {
    void this.working.edit(onLegs((legs) => addLeg(legs, leg)))
  }

  /** Any other edit of the body, through the one queue: a step of the limit, which is made from
   * the limit that the record has when its turn comes. */
  edit(edit: Edit): void {
    void this.working.edit(edit)
  }

  /** The limit of the order; null for none. */
  limit(limit: number | null): void {
    void this.working.edit((body) => ({ ...body, limit }))
  }

  /** The name of the ticket; null for the generated one. */
  name(name: string | null): void {
    void this.working.edit((body) => ({ ...body, name }))
  }

  /** What the entry of the ticket is counted from: the costs of its legs, or the market now. */
  basis(basis: 'cost' | 'now'): void {
    void this.working.edit((body) => ({ ...body, basis }))
  }

  /** Put a saved ticket in place of the working ticket. */
  load(saved: string): Promise<void> {
    return this.working.load(saved)
  }

  /** Keep the working ticket among the saved tickets: the saved one, or the one of the same name
   * and of other legs that it would have replaced, unless `replace` is its id. Null when it was not
   * saved. */
  save(replace?: string): Promise<SaveAnswer | null> {
    return this.working.save(replace)
  }

  /** Delete the working ticket: the way to start afresh. */
  delete(): Promise<void> {
    return this.working.remove()
  }

  /** The saved tickets of the symbol, or why there are none; null after `close`. */
  saved(): Promise<SavedAnswer | null> {
    return this.working.saved()
  }

  /** Delete a saved ticket: null when it is gone, else why not. */
  forget(saved: string): Promise<string | null> {
    return this.working.forget(saved)
  }

  /** A question of the payoff panel about the working ticket (WP-1.7): one at a time with the
   * edits, behind the guard (`Working.ask`). Null when there is no ticket, or the store moved on
   * before the answer came. */
  ask<T>(question: (record: Held, calls: Calls) => Promise<T>): Promise<Asked<T>> {
    return this.working.ask(question)
  }

  /** A word to the user from the panel, where the words of the edits stand. */
  say(text: string): void {
    this.working.tell(text)
  }

  /** Take the word to the user away. */
  hush(): void {
    this.working.hush()
  }

  /** True where something that the person did still waited, and is not made. */
  close(): boolean {
    this.closed = true
    const waited = this.working.close()
    this.unlisten()
    this.feed?.close()
    this.feed = null
    this.fed = null
    return waited
  }

  private sync(): void {
    // Nothing is opened for a store that was closed, whatever answer comes late.
    if (this.closed) return
    const { record, said, pending, place, id } = this.working
    if (this.record !== record) this.record = record
    if (this.said !== said) this.said = said
    if (this.pending !== pending) this.pending = pending
    if (this.place !== place) this.place = place
    if (this.id !== id) this.id = id
    if (id === this.fed) return
    this.feed?.close()
    this.fed = id
    this.feed =
      id === null
        ? null
        : new TopicStore<Ticket | null>(
            { case: 'ticket', value: create(TicketTopicSchema, { id }) },
            TICKET,
            (ticket) => {
              if (this.fed !== id) return
              if (ticket !== null) this.working.told(ticket)
              // Ended as no ticket of the backend: it was deleted, or is of another source.
              if (this.feed?.refused?.kind === RefusalKind.INVALID) this.working.ended(id)
            },
          )
  }
}
