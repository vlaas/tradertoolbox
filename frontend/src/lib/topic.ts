/** The base of the topic stores (UI-03, UI-05; WP-1.3R part 3): the value of one subscription
 * and the state of that subscription, in one place for every topic.
 *
 * - The value is what a reader makes of the topic's messages. A message with `snapshot` replaces
 *   everything said before.
 * - The state is the subscription's (`lib/connection.ts`): `waiting` for its snapshot, `current`,
 *   `refused` with what the backend said, or `away` for a hidden page. The value stays while the
 *   subscription is not current, so that a screen can keep showing it; it is then not the value
 *   of the subscription as it is now, and nothing of it is live (`lib/live.ts`).
 * - What the subscription states has a number (`lib/connection.ts`): `change` gives the number
 *   of the new statement, and `statement` the current one.
 * - A message that the reader cannot read is thrown to the connection, which ends that number
 *   and asks again by its rule. No store catches it.
 *
 * Plain TypeScript: the stores wrap it in runes (`stores/topic.svelte.ts`). */
import type { Refused, ServerMessage } from '../gen/s3t/wire/v1/channel_pb'
import type { Handle, Listener, SubscriptionState, Topic } from './connection'

/** How a topic's messages become its value. */
export interface Reader<V> {
  /** The value before the first message. */
  empty: V
  /** The value after one message. Throws when the message cannot be read. */
  apply(value: V, message: ServerMessage): V
}

export interface TopicView<V> {
  value: V
  state: SubscriptionState
  /** What the backend said when it ended the subscription; null unless `refused`. */
  refused: Refused | null
}

export type Subscribe = (topic: Topic, listener: Listener) => Handle

export class TopicFeed<V> {
  view: TopicView<V>
  private readonly handle: Handle
  private readonly changed: (view: TopicView<V>) => void

  constructor(
    subscribe: Subscribe,
    topic: Topic,
    reader: Reader<V>,
    changed: (view: TopicView<V>) => void,
  ) {
    this.view = { value: reader.empty, state: 'waiting', refused: null }
    this.changed = changed
    this.handle = subscribe(topic, {
      message: (message) => this.set({ value: reader.apply(this.view.value, message) }),
      state: (state, refused) => this.set({ state, refused }),
    })
  }

  /** Ask for something else. The value stays until the snapshot of the new subscription.
   * Returns the number of the statement. */
  change(topic: Topic): number {
    return this.handle.change(topic)
  }

  /** The number of what the subscription states now. */
  get statement(): number {
    return this.handle.statement
  }

  close(): void {
    this.handle.close()
  }

  private set(patch: Partial<TopicView<V>>): void {
    this.view = { ...this.view, ...patch }
    this.changed(this.view)
  }
}

/** Whether a view's value is the value of its subscription as it is now. */
export function isCurrent(view: { state: SubscriptionState }): boolean {
  return view.state === 'current'
}
