/** The working ticket of the workbench (WB-04; decided 2026-12-04, items 18 and 19): the ticket
 * that the selection names for the underlying, read from the topics `selection` and `ticket`, and
 * edited over REST. The rules are in `lib/ticket/working.ts`; this store wraps them in runes and
 * holds the two subscriptions.
 *
 * - The chain reads `marks` and `counts`: what the ticket holds of each contract and of each
 *   expiration. They follow the record, which the answer of an edit and the topic both tell.
 * - `ticket` is the whole ticket with its evaluation as the topic told it last, for the panels
 *   of WP-1.6. The backend values a ticket while a page subscribes to it.
 * - A page that was hidden loses the subscription of its ticket and gets it again when it is
 *   shown (`lib/connection.ts`); the record stays meanwhile, and an edit is made from it. */
import { create } from '@bufbuild/protobuf'
import { TicketTopicSchema } from '../gen/s3t/wire/v1/channel_pb'
import type { Ticket } from '../gen/s3t/wire/v1/ticket_pb'
import { selectionSet, ticketCreate, ticketRead, ticketReplace } from '../lib/api'
import type { SubscriptionState } from '../lib/connection'
import { type Contract, legCounts, marksOf, step, without } from '../lib/ticket/step'
import { type Calls, type Held, Working } from '../lib/ticket/working'
import { type Reader, TopicFeed } from '../lib/topic'
import { subscribe } from './connection.svelte'
import { SelectionStore } from './selection.svelte'

const CALLS: Calls = {
  create: ticketCreate,
  read: ticketRead,
  replace: ticketReplace,
  select: selectionSet,
}

const TICKET: Reader<Ticket | null> = {
  empty: null,
  apply(_, message) {
    if (message.body.case !== 'ticket') throw new Error('not a message of this topic')
    return message.body.value
  },
}

export class TicketStore {
  readonly underlying: string
  /** The record of the working ticket; null while there is none. */
  record = $state.raw<Held | null>(null)
  /** The ticket with its evaluation, as its topic told it last; null before that. */
  ticket = $state.raw<Ticket | null>(null)
  /** The state of the ticket's subscription; `waiting` while there is no ticket. */
  state = $state<SubscriptionState>('waiting')
  /** Why the last edit was not made; null for none. */
  said = $state<string | null>(null)
  /** Edits under way or waiting. */
  pending = $state(0)

  /** The quantities of the new and the held legs, by the contract (`contractId`). */
  marks = $derived(marksOf(this.record?.body.legs ?? []))
  /** The number of legs of each expiration, by its key. */
  counts = $derived(legCounts(this.record?.body.legs ?? []))

  private readonly working: Working
  private readonly selection: SelectionStore
  private feed: TopicFeed<Ticket | null> | null = null
  private fed: string | null = null

  constructor(underlying: string) {
    this.underlying = underlying
    this.working = new Working(underlying, CALLS, () => this.sync())
    this.selection = new SelectionStore((selection) => this.working.follow(selection))
  }

  /** Buy (`by` above zero) or sell contracts of the new leg of a contract. */
  step(contract: Contract, by: number): void {
    void this.working.edit((legs) => step(legs, contract, by))
  }

  /** Remove the new leg of a contract. */
  remove(contract: Contract): void {
    void this.working.edit((legs) => without(legs, contract))
  }

  /** Take the word to the user away. */
  hush(): void {
    this.working.hush()
  }

  close(): void {
    this.working.close()
    this.selection.close()
    this.feed?.close()
    this.feed = null
  }

  private sync(): void {
    const { record, said, pending, id } = this.working
    if (this.record !== record) this.record = record
    if (this.said !== said) this.said = said
    if (this.pending !== pending) this.pending = pending
    if (id === this.fed) return
    this.feed?.close()
    this.fed = id
    this.ticket = null
    this.state = 'waiting'
    this.feed =
      id === null
        ? null
        : new TopicFeed(
            subscribe,
            { case: 'ticket', value: create(TicketTopicSchema, { id }) },
            TICKET,
            (view) => {
              if (this.fed !== id) return
              if (this.state !== view.state) this.state = view.state
              if (view.value !== null && view.value !== this.ticket) {
                this.ticket = view.value
                this.working.told(view.value)
              }
            },
          )
  }
}
