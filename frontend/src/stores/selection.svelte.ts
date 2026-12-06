/** The store of the topic `selection` (API-07): the symbol and the ticket that the windows
 * follow. It is set over REST (`lib/api.ts`, `selectionSet`) and told to every window; the topic
 * asks the broker for nothing, so it goes on while the page is hidden.
 *
 * The workbench reads its working ticket from it (decided 2026-12-04). Nothing follows the symbol
 * yet: that comes with the windows (WP-1.8). */
import { create } from '@bufbuild/protobuf'
import { SelectionTopicSchema } from '../gen/s3t/wire/v1/channel_pb'
import type { Selection } from '../gen/s3t/wire/v1/ticket_pb'
import type { Reader } from '../lib/topic'
import { TopicStore } from './topic.svelte'

const SELECTION: Reader<Selection | null> = {
  empty: null,
  apply(_, message) {
    if (message.body.case !== 'selection') throw new Error('not a message of this topic')
    return message.body.value
  },
}

/** What the windows follow, as `value`; null before the topic has said it. */
export class SelectionStore extends TopicStore<Selection | null> {
  /** `told`: called with every selection that the topic says, once each. */
  constructor(told: (selection: Selection) => void = () => {}) {
    let last: Selection | null = null
    super({ case: 'selection', value: create(SelectionTopicSchema) }, SELECTION, (value) => {
      if (value === null || value === last) return
      last = value
      told(value)
    })
  }
}
