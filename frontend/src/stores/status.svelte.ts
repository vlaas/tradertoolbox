/** The store of the topic `status` (UI-03): the whole state of the backend, subscribed while the
 * app is connected, because the live rule needs it beside every other topic (UI-05). */
import { create } from '@bufbuild/protobuf'
import { StatusTopicSchema } from '../gen/s3t/wire/v1/channel_pb'
import type { Status } from '../gen/s3t/wire/v1/status_pb'
import type { LiveBasis } from '../lib/live'
import type { Reader } from '../lib/topic'
import { connection } from './connection.svelte'
import { TopicStore } from './topic.svelte'

const STATUS: Reader<Status | null> = {
  empty: null,
  apply(_, message) {
    if (message.body.case !== 'status') throw new Error('not a message of this topic')
    return message.body.value
  },
}

class StatusStore extends TopicStore<Status | null> {
  constructor() {
    super({ case: 'status', value: create(StatusTopicSchema) }, STATUS)
  }

  /** The last status; it may be of a connection that has gone (then the store is not `fresh`). */
  get current(): Status | null {
    return this.value
  }
}

export const status = new StatusStore()

/** What the live rule needs now (UI-05). */
export function liveBasis(): LiveBasis {
  const open = connection.state.phase === 'open' && status.fresh
  return { open, liveSinceUs: open ? (status.current?.liveSinceUs ?? null) : null }
}
