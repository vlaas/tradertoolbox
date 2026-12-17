/** The base of the topic stores in runes (UI-03, UI-05): `lib/topic.ts` on the app's one
 * connection, and the live rule (`lib/live.ts`) for what the topic said. A store of a topic is
 * this class with the topic's reader; it adds names, no rule.
 *
 * - `fresh`: the value is the value of the subscription as it is now.
 * - `reason`: why nothing of the value is live, in the words of a screen; null when its parts
 *   are judged one by one.
 * - `live(receivedUs)`, `rowState(received)`: the live rule for one receipt, and for the
 *   receipts of a row; `liveSinceUs` for what judges many receipts at once. All read the basis,
 *   which is state: what asks them while it draws is drawn again when the stream's session
 *   changes.
 * - `told`: called after every message and every change of the state, for a store that does
 *   more with them than hold the value (the chain tells its grid once a frame). */
import type { Refused } from '../gen/s3t/wire/v1/channel_pb'
import type { SubscriptionState, Topic } from '../lib/connection'
import { isLive, type Reason, reasonOf, receiptOf, type RowState, rowState } from '../lib/live'
import { type Reader, TopicFeed } from '../lib/topic'
import { liveBasis } from './basis'
import { subscribe } from './connection.svelte'

export class TopicStore<V> {
  /** What the topic said last. It stays while the subscription waits or is refused. */
  value: V = $state.raw() as V
  /** The subscription's state: `waiting` for its snapshot, `current`, `refused`, or `away`. */
  state = $state<SubscriptionState>('waiting')
  /** What the backend said when it ended the subscription (GEN-04 when the data is absent). */
  refused = $state.raw<Refused | null>(null)
  /** How many snapshots the subscription has had. A new one comes after a new connection, and after
   * the page was hidden: for a reader that must know of it whatever the value says (the payoff's
   * questions: a backend that was started again can be at an earlier time). */
  snapshots = $state(0)
  private readonly feed: TopicFeed<V>

  constructor(topic: Topic, reader: Reader<V>, told?: (value: V) => void) {
    this.value = reader.empty
    this.feed = new TopicFeed(subscribe, topic, reader, (view) => {
      this.value = view.value
      if (view.state === 'current' && this.state !== 'current') this.snapshots += 1
      this.state = view.state
      this.refused = view.refused
      this.told(view.value)
      told?.(view.value)
    })
  }

  /** The value is the value of the subscription as it is now: only then can it be live. */
  get fresh(): boolean {
    return this.state === 'current'
  }

  /** Why nothing of the value is live; null when its parts are judged by their receipts. */
  get reason(): Reason | null {
    return reasonOf(this.state, liveBasis())
  }

  /** The instant from which a receipt of the value is live (`Status.live_since_us`); null while
   * nothing of it is live, for the reason that `reason` gives. */
  get liveSinceUs(): number | null {
    return this.reason === null ? liveBasis().liveSinceUs : null
  }

  /** Whether a part of the value that the backend received at `receivedUs` is live. NaN, null
   * and undefined are no receipt. */
  live(receivedUs: number | null | undefined): boolean {
    return this.fresh && isLive(receiptOf(receivedUs), liveBasis())
  }

  /** The state of a row of the value, from the receipts of its parts. */
  rowState(received: readonly (number | null | undefined)[]): RowState {
    return rowState(received.map(receiptOf), liveBasis(), this.fresh)
  }

  /** The number of what the subscription states now (`lib/connection.ts`). */
  get statement(): number {
    return this.feed.statement
  }

  /** Ask for something else. The value stays, not fresh, until the new snapshot; a chain that
   * keeps its underlying stays fresh. Returns the number of the statement. */
  protected change(topic: Topic): number {
    return this.feed.change(topic)
  }

  /** After every message and every change of the state. */
  protected told(_value: V): void {}

  close(): void {
    this.feed.close()
  }
}
