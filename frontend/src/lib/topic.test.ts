// The base of the topic stores (UI-03, UI-05): the value of one subscription, and whether it is
// the value of the subscription as it is now. Against a subscription made by hand; with the real
// connection in connection.test.ts.
import { create } from '@bufbuild/protobuf'
import { describe, expect, it } from 'vitest'
import {
  QuotesTopicSchema,
  RefusalKind,
  RefusedSchema,
  type ServerMessage,
  ServerMessageSchema,
} from '../gen/s3t/wire/v1/channel_pb'
import type { Handle, Listener, Topic } from './connection'
import { QUOTES, type QuotesView } from './quoterows'
import { type Reader, TopicFeed, type TopicView } from './topic'

const quotes = (...symbol: string[]): Topic => ({
  case: 'quotes',
  value: create(QuotesTopicSchema, { symbol }),
})

/** What the connection is to a store: it takes a topic and a listener. */
class Subscription {
  topics: Topic[] = []
  closed = false
  listener: Listener | null = null
  subscribe = (topic: Topic, listener: Listener): Handle => {
    this.topics.push(topic)
    this.listener = listener
    return {
      change: (next) => this.topics.push(next),
      statement: 1,
      close: () => (this.closed = true),
    }
  }
  get to(): Listener {
    if (this.listener === null) throw new Error('nothing subscribed')
    return this.listener
  }
}

const count: Reader<number> = {
  empty: 0,
  apply: (value, message) => (message.snapshot ? 1 : value + 1),
}

const message = (snapshot: boolean): ServerMessage =>
  create(ServerMessageSchema, { id: 1, snapshot, body: { case: 'status', value: {} } })

function rig<V>(reader: Reader<V>, topic: Topic = quotes('SPY')) {
  const subscription = new Subscription()
  const views: TopicView<V>[] = []
  const feed = new TopicFeed(subscription.subscribe, topic, reader, (view) => views.push(view))
  return { subscription, views, feed }
}

describe('the value of a topic', () => {
  it('starts empty and waiting, and is what the reader makes of each message', () => {
    const { subscription, views, feed } = rig(count)
    expect(feed.view).toEqual({ value: 0, state: 'waiting', refused: null })
    subscription.to.message(message(true))
    subscription.to.message(message(false))
    expect(feed.view.value).toBe(2)
    expect(views.map((v) => v.value)).toEqual([1, 2])
  })

  it('a message that the reader cannot read is thrown to the connection, and the value stays', () => {
    const { subscription, feed } = rig(QUOTES)
    const other = message(true) // a status where quotes belong
    expect(() => subscription.to.message(other)).toThrow('not a message of this topic')
    expect(feed.view.value.symbols).toEqual([])
  })
})

describe('the state of a topic', () => {
  it('is the subscription’s; the value stays while it waits or is refused', () => {
    const { subscription, views, feed } = rig(count)
    subscription.to.message(message(true))
    subscription.to.state?.('current', null)
    expect(feed.view).toEqual({ value: 1, state: 'current', refused: null })
    const refused = create(RefusedSchema, {
      kind: RefusalKind.FAILED,
      reason: 'the topic has ended',
    })
    subscription.to.state?.('refused', refused)
    expect(feed.view).toEqual({ value: 1, state: 'refused', refused })
    subscription.to.state?.('waiting', null)
    expect(feed.view).toEqual({ value: 1, state: 'waiting', refused: null })
    expect(views.map((v) => v.state)).toEqual(['waiting', 'current', 'refused', 'waiting'])
  })

  it('a change asks for the other topic and keeps the value until its snapshot', () => {
    const { subscription, feed } = rig<QuotesView>(QUOTES)
    feed.change(quotes('AAPL'))
    expect(subscription.topics.map((t) => t.case === 'quotes' && t.value.symbol)).toEqual([
      ['SPY'],
      ['AAPL'],
    ])
    feed.close()
    expect(subscription.closed).toBe(true)
  })
})
