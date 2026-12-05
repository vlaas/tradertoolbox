/** The store of the topic `selection` (API-07): the symbol and the ticket that the windows
 * follow. It is set over REST (`lib/api.ts`, `selectionSet`) and told to every window; the topic
 * asks the broker for nothing, so it goes on while the page is hidden.
 *
 * The workbench reads its working ticket from it (decided 2026-12-04). Nothing follows the symbol
 * yet: that comes with the windows (WP-1.8). */
import { create } from '@bufbuild/protobuf'
import { SelectionTopicSchema } from '../gen/s3t/wire/v1/channel_pb'
import type { Selection } from '../gen/s3t/wire/v1/ticket_pb'
import type { SubscriptionState } from '../lib/connection'
import { type Reader, TopicFeed } from '../lib/topic'
import { subscribe } from './connection.svelte'

const SELECTION: Reader<Selection | null> = {
  empty: null,
  apply(_, message) {
    if (message.body.case !== 'selection') throw new Error('not a message of this topic')
    return message.body.value
  },
}

export class SelectionStore {
  /** What the windows follow; null before the topic has said it. */
  value = $state.raw<Selection | null>(null)
  state = $state<SubscriptionState>('waiting')
  private readonly feed: TopicFeed<Selection | null>

  /** `told`: called with every selection that the topic says. */
  constructor(told: (selection: Selection) => void = () => {}) {
    this.feed = new TopicFeed(
      subscribe,
      { case: 'selection', value: create(SelectionTopicSchema) },
      SELECTION,
      (view) => {
        if (this.state !== view.state) this.state = view.state
        if (view.value !== null && view.value !== this.value) {
          this.value = view.value
          told(view.value)
        }
      },
    )
  }

  close(): void {
    this.feed.close()
  }
}
