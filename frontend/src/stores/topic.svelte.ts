/** The base of the topic stores in runes (UI-03): `lib/topic.ts` on the app's one connection. A
 * store of a topic is this class with the topic's reader; it adds names, no rule. */
import type { Refused } from '../gen/s3t/wire/v1/channel_pb'
import type { SubscriptionState, Topic } from '../lib/connection'
import { type Reader, TopicFeed } from '../lib/topic'
import { subscribe } from './connection.svelte'

export class TopicStore<V> {
  /** What the topic said last. It stays while the subscription waits or is refused. */
  value: V = $state.raw() as V
  /** The subscription's state: `waiting` for its snapshot, `current`, or `refused`. */
  state = $state<SubscriptionState>('waiting')
  /** What the backend said when it ended the subscription (GEN-04 when the data is absent). */
  refused = $state.raw<Refused | null>(null)
  private readonly feed: TopicFeed<V>

  constructor(topic: Topic, reader: Reader<V>) {
    this.value = reader.empty
    this.feed = new TopicFeed(subscribe, topic, reader, (view) => {
      this.value = view.value
      this.state = view.state
      this.refused = view.refused
    })
  }

  /** The value is the value of the subscription as it is now: only then can it be live. */
  get fresh(): boolean {
    return this.state === 'current'
  }

  /** Ask for something else. The value stays, not fresh, until the new snapshot. */
  protected change(topic: Topic): void {
    this.feed.change(topic)
  }

  close(): void {
    this.feed.close()
  }
}
