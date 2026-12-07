/** The working ticket of the workbench (WB-04; decided 2026-12-04, items 18 and 19, and
 * 2026-12-05): the ticket that the selection names for the underlying, or the symbol's newest
 * one, read from the topics `selection` and `ticket`, and changed over REST. The rules are in
 * `lib/ticket/working.ts`; this store wraps them in runes and holds the two subscriptions, each
 * on the base of the topic stores (`stores/topic.svelte.ts`).
 *
 * - The chain reads `marks` and `counts`: what the ticket holds of each contract and of each
 *   expiration. They follow the record, which the answer of an edit and the topic both tell.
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
 * - A page that was hidden loses the subscription of its ticket and gets it again when it is
 *   shown (`lib/connection.ts`); the record stays meanwhile, and an edit is made from it. */
import { create } from '@bufbuild/protobuf'
import { TicketTopicSchema } from '../gen/s3t/wire/v1/channel_pb'
import type { Probability, Ticket } from '../gen/s3t/wire/v1/ticket_pb'
import type { Refused } from '../gen/s3t/wire/v1/channel_pb'
import {
  type SavedRecord,
  savedDelete,
  savedList,
  selectionSet,
  ticketCreate,
  ticketDelete,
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
  type Place,
  removeLeg,
  setCost,
  setQuantity,
  step,
  stepLeg,
  without,
} from '../lib/ticket/step'
import {
  type Calls,
  type Edit,
  type Held,
  onLegs,
  type SavedAnswer,
  Working,
} from '../lib/ticket/working'
import type { Reader } from '../lib/topic'
import { liveBasis } from './basis'
import { SelectionStore } from './selection.svelte'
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
}

const TICKET: Reader<Ticket | null> = {
  empty: null,
  apply(_, message) {
    if (message.body.case !== 'ticket') throw new Error('not a message of this topic')
    return message.body.value
  },
}

const NOTHING: TotalsLive = { state: 'none', quoted: 0, notLive: 0, spot: 'none' }

export class TicketStore {
  readonly underlying: string
  /** The record of the working ticket; null while there is none. */
  record = $state.raw<Held | null>(null)
  /** Why the last edit was not made; null for none. */
  said = $state<string | null>(null)
  /** Edits, loads, saves and deletes under way or waiting. */
  pending = $state(0)

  /** The quantities of the new and the held legs, by the contract (`contractId`). */
  marks = $derived(marksOf(this.record?.body.legs ?? []))
  /** The number of legs of each expiration, by its key. */
  counts = $derived(legCounts(this.record?.body.legs ?? []))

  private readonly working: Working
  private readonly selection: SelectionStore
  /** The subscription of the working ticket; null while there is none. */
  private feed = $state.raw<TopicStore<Ticket | null> | null>(null)
  private fed: string | null = null
  private closed = false

  constructor(underlying: string, calls: Calls = CALLS) {
    this.underlying = underlying
    this.working = new Working(underlying, calls, () => this.sync())
    this.selection = new SelectionStore((selection) => this.working.follow(selection))
  }

  /** The ticket with its evaluation, as its topic told it last; null before that. */
  get ticket(): Ticket | null {
    return this.feed?.value ?? null
  }

  /** The state of the ticket's subscription; `waiting` while there is no ticket. */
  get state(): SubscriptionState {
    return this.feed?.state ?? 'waiting'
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

  /** Buy (`by` above zero) or sell contracts of the new leg of a contract. */
  step(contract: Contract, by: number): void {
    void this.working.edit(onLegs((legs) => step(legs, contract, by)))
  }

  /** Remove the new leg of a contract. */
  remove(contract: Contract): void {
    void this.working.edit(onLegs((legs) => without(legs, contract)))
  }

  /** Step one leg of the ticket: a new or held leg, of stock or of an option (the panel). A leg
   * that went to zero is made again at `place`. */
  stepLeg(key: LegKey, by: number, place?: Place): void {
    void this.working.edit(onLegs((legs) => stepLeg(legs, key, by, place)))
  }

  /** Set the quantity of one leg as typed; zero removes it. */
  setQuantity(key: LegKey, quantity: number, place?: Place): void {
    void this.working.edit(onLegs((legs) => setQuantity(legs, key, quantity, place)))
  }

  /** Change the purchase price of a held leg (WB-14). */
  setCost(key: LegKey, cost: number): void {
    void this.working.edit(onLegs((legs) => setCost(legs, key, cost)))
  }

  /** Empty the working ticket: no legs, the limit following the mid, the generated name, the
   * basis of cost. The ticket stays, so no older ticket of the symbol takes its place (the owner,
   * 2026-12-07: "Clear"). */
  clear(): void {
    void this.working.edit(() => ({ legs: [], basis: 'cost', name: null, limit: null }))
  }

  /** Remove one leg of the ticket. */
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

  /** Keep the working ticket among the saved tickets. Null when it was not saved. */
  save(): Promise<SavedRecord | null> {
    return this.working.save()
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

  /** A word to the user from the panel, where the words of the edits stand. */
  say(text: string): void {
    this.working.tell(text)
  }

  /** Take the word to the user away. */
  hush(): void {
    this.working.hush()
  }

  close(): void {
    this.closed = true
    this.working.close()
    this.selection.close()
    this.feed?.close()
    this.feed = null
    this.fed = null
  }

  private sync(): void {
    // Nothing is opened for a store that was closed, whatever answer comes late.
    if (this.closed) return
    const { record, said, pending, id } = this.working
    if (this.record !== record) this.record = record
    if (this.said !== said) this.said = said
    if (this.pending !== pending) this.pending = pending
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
              if (this.fed === id && ticket !== null) this.working.told(ticket)
            },
          )
  }
}
