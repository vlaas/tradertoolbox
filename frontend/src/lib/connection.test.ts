// The connection module against a fake carrier on fake timers (UI-03, UI-05, API-03): every rule of
// its header, one test or more each.
import {
  create,
  fromBinary,
  fromJsonString,
  type MessageInitShape,
  toBinary,
  toJsonString,
} from '@bufbuild/protobuf'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import {
  ByeKind,
  type ClientMessage,
  ClientMessageSchema,
  RefusalKind,
  type ServerMessage,
  ServerMessageSchema,
} from '../gen/s3t/wire/v1/channel_pb'
import {
  ChainTopicSchema,
  QuotesTopicSchema,
  StatusTopicSchema,
} from '../gen/s3t/wire/v1/channel_pb'
import {
  AGAIN_FIRST_MS,
  AGAIN_LONGEST_MS,
  type Carrier,
  type CarrierEvents,
  CONNECT_MS,
  Connection,
  FIRST_WAIT_MS,
  JSON_FORM,
  LONGEST_WAIT_MS,
  type Listener,
  mayReload,
  PROBE_MS,
  PROTOBUF,
  RESTART_CODE,
  SILENCE_MS,
  SILENT_CODE,
  STEADY_MS,
  type SubscriptionState,
  type Topic,
  UNREADABLE_CODE,
  wireOf,
} from './connection'
import { QUOTES } from './quoterows'
import { TopicFeed } from './topic'

type Init = MessageInitShape<typeof ServerMessageSchema>

class FakeCarrier implements Carrier {
  /** The subscriptions and their ends. */
  sent: ClientMessage[] = []
  /** The changes of running subscriptions: the number and the low strike of the first window. */
  changes: [number, number | undefined][] = []
  /** The number of every statement, in order: of a subscription and of a change. */
  statements: number[] = []
  /** Every word about the page: hidden or not. */
  pages: boolean[] = []
  closedWith: [number, string] | null = null
  readonly protocol: string
  private readonly events: CarrierEvents

  constructor(protocol: string, events: CarrierEvents) {
    this.protocol = protocol
    this.events = events
  }

  send(data: Uint8Array | string): void {
    const message =
      typeof data === 'string'
        ? fromJsonString(ClientMessageSchema, data)
        : fromBinary(ClientMessageSchema, data)
    const body = message.body
    if (body.case === 'page') this.pages.push(body.value.hidden)
    else if (body.case === 'change') {
      this.changes.push([body.value.id, body.value.topic.value?.window[0]?.low])
      this.statements.push(body.value.statement)
    } else {
      if (body.case === 'subscribe') this.statements.push(body.value.statement)
      this.sent.push(message)
    }
  }

  close(code: number, reason: string): void {
    this.closedWith = [code, reason]
  }

  // The backend's side.
  accept(): void {
    this.events.open()
  }

  push(init: Init): void {
    const message = create(ServerMessageSchema, init)
    if (this.protocol === JSON_FORM) this.events.message(toJsonString(ServerMessageSchema, message))
    else this.events.message(toBinary(ServerMessageSchema, message).slice().buffer)
  }

  raw(data: ArrayBuffer | string): void {
    this.events.message(data)
  }

  end(code = 1006, reason = ''): void {
    this.events.close(code, reason)
  }

  /** The numbers subscribed and ended, in order: [+1, +2, -1] */
  get moves(): number[] {
    return this.sent.map((m) =>
      m.body.case === 'subscribe'
        ? m.body.value.id
        : m.body.case === 'unsubscribe'
          ? -m.body.value.id
          : 0,
    )
  }
}

class Rig {
  carriers: FakeCarrier[] = []
  session: 'in' | 'out' | 'unreachable' = 'in'
  /** The backend does not answer the question for the session at all. */
  hangs = false
  ended: string[] = []
  reloads = 0
  /** How often the state was told, and every time of data that was. */
  changes = 0
  dataTimes: number[] = []
  connection: Connection

  constructor(wire: 'protobuf' | 'json' = 'protobuf') {
    this.connection = new Connection({
      open: (protocol, events) => {
        const carrier = new FakeCarrier(protocol, events)
        this.carriers.push(carrier)
        return carrier
      },
      session: () => (this.hangs ? new Promise(() => {}) : Promise.resolve(this.session)),
      wire,
      changed: () => (this.changes += 1),
      dataTime: (us) => this.dataTimes.push(us),
      ended: (reason) => this.ended.push(reason),
      reload: () => (this.reloads += 1),
    })
  }

  get last(): FakeCarrier {
    const carrier = this.carriers.at(-1)
    if (!carrier) throw new Error('no carrier')
    return carrier
  }

  get phase(): string {
    return this.connection.state.phase
  }

  /** Started and open. */
  open(): FakeCarrier {
    if (this.phase === 'idle') this.connection.start()
    this.last.accept()
    return this.last
  }
}

class Recorder implements Listener {
  got: ServerMessage[] = []
  /** Every state that was told, in order. */
  states: SubscriptionState[] = []
  refusals: string[] = []
  /** The listener cannot read what comes, as a store cannot read columns of different lengths. */
  fails = false
  message(message: ServerMessage): void {
    if (this.fails) throw new Error('columns of different lengths')
    this.got.push(message)
  }
  state(state: SubscriptionState, refused: { reason: string } | null): void {
    this.states.push(state)
    if (refused !== null) this.refusals.push(refused.reason)
  }
}

const status: Topic = { case: 'status', value: create(StatusTopicSchema) }
const quotes = (...symbol: string[]): Topic => ({
  case: 'quotes',
  value: create(QuotesTopicSchema, { symbol }),
})
const chain = (underlying: string, low: number): Topic => ({
  case: 'chain',
  value: create(ChainTopicSchema, {
    underlying,
    window: [{ expiration: `${underlying}:2026-12-18`, low, high: low + 20 }],
  }),
})
const chainMessage = (id: number, snapshot = false): Init => ({
  id,
  snapshot,
  body: { case: 'chain', value: {} },
})
const heartbeat = (dataTimeUs: number): Init => ({
  id: 0,
  body: { case: 'heartbeat', value: { dataTimeUs } },
})
const statusMessage = (id: number, snapshot = false): Init => ({
  id,
  snapshot,
  body: { case: 'status', value: { account: 'main' } },
})
const refusal = (id: number, kind: RefusalKind, reason = 'the topic has ended'): Init => ({
  id,
  body: { case: 'refused', value: { kind, reason } },
})

beforeEach(() => {
  vi.useFakeTimers()
  vi.setSystemTime(new Date('2026-11-27T12:00:00Z'))
})

afterEach(() => {
  vi.useRealTimers()
})

describe('subscriptions', () => {
  it('are sent when the connection opens, under rising numbers, in the protobuf form', () => {
    const rig = new Rig()
    const a = new Recorder()
    rig.connection.subscribe(status, a)
    rig.connection.start()
    expect(rig.phase).toBe('connecting')
    expect(rig.last.protocol).toBe(PROTOBUF)
    expect(rig.last.sent).toEqual([]) // nothing before it is open
    rig.last.accept()
    expect(rig.phase).toBe('open')
    rig.connection.subscribe(quotes('SPY'), new Recorder())
    expect(rig.last.moves).toEqual([1, 2])
    const second = rig.last.sent[1]
    expect(second.body.case === 'subscribe' && second.body.value.topic.case).toBe('quotes')
  })

  it('get the messages of their number, and those of an unknown number are ignored', () => {
    const rig = new Rig()
    const a = new Recorder()
    const b = new Recorder()
    rig.connection.subscribe(status, a)
    rig.connection.subscribe(quotes('SPY'), b)
    const carrier = rig.open()
    carrier.push(statusMessage(1, true))
    carrier.push(statusMessage(9))
    carrier.push({ id: 2, snapshot: true, body: { case: 'quotes', value: {} } })
    expect(a.got.map((m) => m.snapshot)).toEqual([true])
    expect(b.got.map((m) => m.body.case)).toEqual(['quotes'])
  })

  it('change by subscribing anew and then ending the old one; the old number is ignored', () => {
    const rig = new Rig()
    const a = new Recorder()
    const handle = rig.connection.subscribe(quotes('SPY'), a)
    const carrier = rig.open()
    handle.change(quotes('SPY', 'SPX'))
    expect(carrier.moves).toEqual([1, 2, -1])
    const again = carrier.sent[1]
    expect(again.body.case === 'subscribe' && again.body.value.topic.value).toMatchObject({
      symbol: ['SPY', 'SPX'],
    })
    carrier.push({ id: 1, body: { case: 'quotes', value: {} } })
    carrier.push({ id: 2, snapshot: true, body: { case: 'quotes', value: {} } })
    expect(a.got.map((m) => m.id)).toEqual([2])
  })

  it('a change while not connected is what the next connection asks for', () => {
    const rig = new Rig()
    const handle = rig.connection.subscribe(quotes('SPY'), new Recorder())
    rig.connection.start()
    handle.change(quotes('AAPL'))
    rig.last.accept()
    const first = rig.last.sent[0]
    expect(rig.last.moves).toEqual([1])
    expect(first.body.case === 'subscribe' && first.body.value.topic.value).toMatchObject({
      symbol: ['AAPL'],
    })
  })

  it('close with an unsubscription, and are not asked for again', () => {
    const rig = new Rig()
    const handle = rig.connection.subscribe(status, new Recorder())
    const carrier = rig.open()
    handle.close()
    expect(carrier.moves).toEqual([1, -1])
    carrier.end()
    vi.advanceTimersByTime(FIRST_WAIT_MS)
    rig.last.accept()
    expect(rig.last.moves).toEqual([])
  })

  it('a refusal ends the subscription with its reason; it is asked again after a reconnect', () => {
    const rig = new Rig()
    const a = new Recorder()
    rig.connection.subscribe(quotes('SPY'), a)
    const carrier = rig.open()
    const reason = 'quotes: the broker refused the grant'
    carrier.push({
      id: 1,
      body: { case: 'refused', value: { kind: RefusalKind.UNAVAILABLE, reason } },
    })
    carrier.push({ id: 1, body: { case: 'quotes', value: {} } })
    expect(a.refusals).toEqual([reason])
    expect(a.got).toEqual([])
    carrier.end()
    vi.advanceTimersByTime(FIRST_WAIT_MS)
    expect(rig.open().moves).toEqual([2])
  })
})

describe('a chain subscription', () => {
  it('that is current changes in place when it keeps its underlying, and stays current', () => {
    const rig = new Rig()
    const a = new Recorder()
    const handle = rig.connection.subscribe(chain('SPY', 580), a)
    const carrier = rig.open()
    carrier.push(chainMessage(1, true))
    handle.change(chain('SPY', 590))
    handle.change(chain('SPY', 600))
    expect(carrier.moves).toEqual([1])
    expect(carrier.changes).toEqual([
      [1, 590],
      [1, 600],
    ])
    carrier.push(chainMessage(1)) // the rows that came in: no snapshot
    expect(a.states).toEqual(['current'])
    expect(a.got.map((m) => m.snapshot)).toEqual([true, false])
  })

  it('of another underlying, or one that waits for its snapshot, is subscribed anew', () => {
    const rig = new Rig()
    const a = new Recorder()
    const handle = rig.connection.subscribe(chain('SPY', 580), a)
    const carrier = rig.open()
    handle.change(chain('SPY', 590)) // its snapshot has not come
    expect(carrier.moves).toEqual([1, 2, -1])
    carrier.push(chainMessage(2, true))
    handle.change(chain('SPX', 5900))
    expect(carrier.moves).toEqual([1, 2, -1, 3, -2])
    expect(carrier.changes).toEqual([])
    expect(a.states).toEqual(['current', 'waiting'])
  })

  it('asks for what it was changed to after a reconnect', () => {
    const rig = new Rig()
    const handle = rig.connection.subscribe(chain('SPY', 580), new Recorder())
    const carrier = rig.open()
    carrier.push(chainMessage(1, true))
    handle.change(chain('SPY', 590))
    carrier.end()
    vi.advanceTimersByTime(FIRST_WAIT_MS)
    rig.last.accept()
    const again = rig.last.sent[0]
    expect(rig.last.moves).toEqual([1 + 1])
    expect(again.body.case === 'subscribe' && again.body.value.topic.value).toMatchObject({
      window: [{ low: 590 }],
    })
  })

  it('numbers what it states, rising for its whole life, in a change and in a subscription', () => {
    // channel.proto, `Change`: every message names the statement it is made with, so the store
    // knows what the backend has taken up. One sequence, however the statement goes out.
    const rig = new Rig()
    const handle = rig.connection.subscribe(chain('SPY', 580), new Recorder())
    expect(handle.statement).toBe(1)
    // Not connected yet: what is stated now goes out with the subscription.
    expect(handle.change(chain('SPY', 585))).toBe(2)
    const carrier = rig.open()
    expect(carrier.statements).toEqual([2])
    // Waiting for its snapshot: subscribed anew, with the next number.
    expect(handle.change(chain('SPY', 590))).toBe(3)
    expect(carrier.statements).toEqual([2, 3])
    carrier.push(chainMessage(2, true))
    // Current: changed in place.
    expect(handle.change(chain('SPY', 600))).toBe(4)
    expect(handle.change(chain('SPY', 610))).toBe(5)
    expect(carrier.changes).toEqual([
      [2, 600],
      [2, 610],
    ])
    expect(carrier.statements).toEqual([2, 3, 4, 5])
    expect(handle.statement).toBe(5)
    // After a reconnect the subscription carries the newest statement and its number.
    carrier.end()
    expect(handle.change(chain('SPY', 620))).toBe(6)
    vi.advanceTimersByTime(FIRST_WAIT_MS)
    rig.last.accept()
    expect(rig.last.statements).toEqual([6])
    // A subscription of its own has its own numbers.
    const other = rig.connection.subscribe(chain('SPX', 5900), new Recorder())
    expect(other.statement).toBe(1)
    expect(rig.last.statements).toEqual([6, 1])
    handle.close()
    expect(handle.change(chain('SPY', 630))).toBe(6) // closed: nothing is stated
  })

  it('a topic that takes no change is subscribed anew, as before', () => {
    const rig = new Rig()
    const handle = rig.connection.subscribe(quotes('SPY'), new Recorder())
    const carrier = rig.open()
    carrier.push({ id: 1, snapshot: true, body: { case: 'quotes', value: {} } })
    handle.change(quotes('SPY', 'SPX'))
    expect(carrier.moves).toEqual([1, 2, -1])
    expect(carrier.changes).toEqual([])
  })
})

describe('a hidden page', () => {
  const hiddenAway = (id: number): Init => refusal(id, RefusalKind.HIDDEN, 'the page is hidden')

  it('is told to the backend after every open and when it changes', () => {
    const rig = new Rig()
    const carrier = rig.open()
    expect(carrier.pages).toEqual([false])
    rig.connection.page(true)
    rig.connection.page(true) // said once
    rig.connection.page(false)
    expect(carrier.pages).toEqual([false, true, false])
    rig.connection.page(true)
    carrier.end()
    vi.advanceTimersByTime(FIRST_WAIT_MS)
    rig.last.accept()
    expect(rig.last.pages).toEqual([true])
  })

  it('whose subscriptions the backend ended waits, and asks again when it is shown', () => {
    const rig = new Rig()
    const a = new Recorder()
    const b = new Recorder()
    rig.connection.subscribe(status, a)
    rig.connection.subscribe(quotes('SPY'), b)
    const carrier = rig.open()
    carrier.push(statusMessage(1, true))
    carrier.push({ id: 2, snapshot: true, body: { case: 'quotes', value: {} } })
    rig.connection.page(true)
    carrier.push(hiddenAway(2))
    expect(b.states).toEqual(['current', 'away']) // no refusal: it waits for the page
    expect(b.refusals).toEqual([])
    vi.advanceTimersByTime(2 * AGAIN_FIRST_MS)
    expect(carrier.moves).toEqual([1, 2]) // not asked while the page is hidden
    rig.connection.page(false)
    expect(carrier.pages).toEqual([false, true, false])
    expect(carrier.moves).toEqual([1, 2, 3])
    carrier.push({ id: 3, snapshot: true, body: { case: 'quotes', value: {} } })
    expect(b.states).toEqual(['current', 'away', 'waiting', 'current'])
    expect(a.states).toEqual(['current'])
  })

  it('does not ask for them after a reconnect either, and a change of one waits too', () => {
    const rig = new Rig()
    rig.connection.subscribe(status, new Recorder())
    const b = new Recorder()
    const handle = rig.connection.subscribe(quotes('SPY'), b)
    const carrier = rig.open()
    rig.connection.page(true)
    carrier.push(hiddenAway(2))
    handle.change(quotes('AAPL'))
    expect(carrier.moves).toEqual([1, 2])
    carrier.end()
    vi.advanceTimersByTime(FIRST_WAIT_MS)
    rig.last.accept()
    expect(rig.last.pages).toEqual([true])
    expect(rig.last.moves).toEqual([3]) // the status alone
    // It is away for the page, not for the connection: the loss did not change why it waits.
    expect(b.states).toEqual(['away'])
    rig.connection.page(false)
    expect(b.states).toEqual(['away', 'waiting'])
    expect(rig.last.moves).toEqual([3, 4])
    const asked = rig.last.sent[1]
    expect(asked.body.case === 'subscribe' && asked.body.value.topic.value).toMatchObject({
      symbol: ['AAPL'],
    })
  })

  it('that is shown while the connection is lost asks for everything when it is back', () => {
    const rig = new Rig()
    const a = new Recorder()
    rig.connection.subscribe(quotes('SPY'), a)
    const carrier = rig.open()
    rig.connection.page(true)
    carrier.push(hiddenAway(1))
    carrier.end()
    rig.connection.page(false)
    expect(a.states).toEqual(['away', 'waiting']) // it waits for the connection now
    vi.advanceTimersByTime(FIRST_WAIT_MS)
    rig.last.accept()
    expect(rig.last.pages).toEqual([false])
    expect(rig.last.moves).toEqual([2])
  })

  it('a subscription made while it is hidden waits when the backend refuses it', () => {
    const rig = new Rig()
    const carrier = rig.open()
    rig.connection.page(true)
    const a = new Recorder()
    rig.connection.subscribe(quotes('SPY'), a)
    carrier.push(hiddenAway(1))
    expect(a.states).toEqual(['away'])
    rig.connection.page(false)
    expect(a.states).toEqual(['away', 'waiting'])
    expect(carrier.moves).toEqual([1, 2])
  })

  it('that was shown while the refusal was on its way asks again at once', () => {
    const rig = new Rig()
    const a = new Recorder()
    rig.connection.subscribe(quotes('SPY'), a)
    const carrier = rig.open()
    carrier.push({ id: 1, snapshot: true, body: { case: 'quotes', value: {} } })
    rig.connection.page(true)
    rig.connection.page(false)
    carrier.push(hiddenAway(1))
    expect(carrier.moves).toEqual([1, 2])
    // Refused as hidden once more, though the page is shown: asked at the pace of a failure.
    carrier.push(hiddenAway(2))
    expect(carrier.moves).toEqual([1, 2])
    vi.advanceTimersByTime(AGAIN_FIRST_MS)
    expect(carrier.moves).toEqual([1, 2, 3])
    expect(a.refusals).toEqual([])
  })
})

describe('the state of a subscription', () => {
  it('is waiting until its snapshot came, and waiting again after a change', () => {
    const rig = new Rig()
    const a = new Recorder()
    const handle = rig.connection.subscribe(quotes('SPY'), a)
    const carrier = rig.open()
    expect(a.states).toEqual([]) // it starts as waiting; only a change is told
    carrier.push({ id: 1, snapshot: true, body: { case: 'quotes', value: {} } })
    expect(a.states).toEqual(['current'])
    handle.change(quotes('SPY', 'SPX'))
    expect(a.states).toEqual(['current', 'waiting'])
    carrier.push({ id: 2, snapshot: true, body: { case: 'quotes', value: {} } })
    carrier.push({ id: 2, body: { case: 'quotes', value: {} } })
    expect(a.states).toEqual(['current', 'waiting', 'current'])
  })

  it('is refused when the backend ends it, with what the backend said', () => {
    const rig = new Rig()
    const a = new Recorder()
    rig.connection.subscribe(quotes('SPY'), a)
    const carrier = rig.open()
    carrier.push({ id: 1, snapshot: true, body: { case: 'quotes', value: {} } })
    carrier.push(refusal(1, RefusalKind.UNAVAILABLE, 'the broker refused the grant'))
    expect(a.states).toEqual(['current', 'refused'])
    expect(a.refusals).toEqual(['the broker refused the grant'])
  })

  it('a topic that failed is asked again after 2 s, doubling to 60 s', () => {
    const rig = new Rig()
    const a = new Recorder()
    rig.connection.subscribe(quotes('SPY'), a)
    const carrier = rig.open()
    const waits: number[] = []
    for (let id = 1; id <= 7; id++) {
      carrier.push(refusal(id, RefusalKind.FAILED))
      expect(carrier.moves.at(-1)).toBe(id)
      let waited = 0
      while (carrier.moves.at(-1) === id && waited < 10 * AGAIN_LONGEST_MS) {
        vi.advanceTimersByTime(1000)
        carrier.push(heartbeat(1)) // the connection stays
        waited += 1000
      }
      waits.push(waited)
    }
    expect(waits).toEqual([2000, 4000, 8000, 16_000, 32_000, AGAIN_LONGEST_MS, AGAIN_LONGEST_MS])
    expect(waits[0]).toBe(AGAIN_FIRST_MS)
    expect(carrier.moves).toEqual([1, 2, 3, 4, 5, 6, 7, 8]) // a refused number is not ended again
    expect(a.states.slice(0, 4)).toEqual(['refused', 'waiting', 'refused', 'waiting'])
  })

  it('waits 2 s again once it was current for a minute', () => {
    const rig = new Rig()
    rig.connection.subscribe(quotes('SPY'), new Recorder())
    const carrier = rig.open()
    const steady = (ms: number) => {
      for (let passed = 0; passed < ms; passed += 5000) {
        vi.advanceTimersByTime(5000)
        carrier.push(heartbeat(1))
      }
    }
    carrier.push(refusal(1, RefusalKind.FAILED))
    vi.advanceTimersByTime(AGAIN_FIRST_MS)
    carrier.push(refusal(2, RefusalKind.FAILED))
    vi.advanceTimersByTime(2 * AGAIN_FIRST_MS)
    expect(carrier.moves).toEqual([1, 2, 3])
    // Current, but not for a minute: the wait goes on doubling.
    carrier.push({ id: 3, snapshot: true, body: { case: 'quotes', value: {} } })
    steady(STEADY_MS - 5000)
    carrier.push(refusal(3, RefusalKind.FAILED))
    vi.advanceTimersByTime(4 * AGAIN_FIRST_MS - 1)
    expect(carrier.moves).toEqual([1, 2, 3])
    vi.advanceTimersByTime(1)
    expect(carrier.moves).toEqual([1, 2, 3, 4])
    // Current for a minute: from 2 s again.
    carrier.push({ id: 4, snapshot: true, body: { case: 'quotes', value: {} } })
    steady(STEADY_MS)
    carrier.push(refusal(4, RefusalKind.FAILED))
    vi.advanceTimersByTime(AGAIN_FIRST_MS)
    expect(carrier.moves).toEqual([1, 2, 3, 4, 5])
  })

  it('what the same question would get again is not asked again by itself', () => {
    for (const kind of [RefusalKind.UNAVAILABLE, RefusalKind.INVALID, RefusalKind.UNKNOWN_TOPIC]) {
      const rig = new Rig()
      const a = new Recorder()
      rig.connection.subscribe(quotes('SPY'), a)
      const carrier = rig.open()
      carrier.push(refusal(1, kind))
      for (let i = 0; i < 60; i++) {
        vi.advanceTimersByTime(5000)
        carrier.push(heartbeat(1))
      }
      expect(carrier.moves).toEqual([1])
      expect(a.states).toEqual(['refused'])
    }
  })

  it('a message that the listener cannot read ends the number, and the topic is asked again', () => {
    const rig = new Rig()
    const a = new Recorder()
    rig.connection.subscribe(quotes('SPY'), a)
    const carrier = rig.open()
    vi.spyOn(console, 'error').mockImplementation(() => {})
    a.fails = true
    carrier.push({ id: 1, snapshot: true, body: { case: 'quotes', value: {} } })
    expect(a.states).toEqual(['refused']) // never current: its snapshot was not taken
    expect(a.refusals).toEqual(['a message could not be read: columns of different lengths'])
    expect(carrier.moves).toEqual([1, -1]) // the backend still holds the number
    a.fails = false
    vi.advanceTimersByTime(AGAIN_FIRST_MS)
    expect(carrier.moves).toEqual([1, -1, 2])
    carrier.push({ id: 1, body: { case: 'quotes', value: {} } }) // the old number says nothing
    carrier.push({ id: 2, snapshot: true, body: { case: 'quotes', value: {} } })
    expect(a.states).toEqual(['refused', 'waiting', 'current'])
    expect(a.got.map((m) => m.id)).toEqual([2])
    // A change that cannot be read ends a current subscription the same way.
    a.fails = true
    carrier.push({ id: 2, body: { case: 'quotes', value: {} } })
    expect(a.states.at(-1)).toBe('refused')
    expect(carrier.moves).toEqual([1, -1, 2, -2])
  })

  it('a first message that is no snapshot is a message that cannot be read', () => {
    const rig = new Rig()
    const a = new Recorder()
    rig.connection.subscribe(quotes('SPY'), a)
    const carrier = rig.open()
    vi.spyOn(console, 'error').mockImplementation(() => {})
    carrier.push({ id: 1, body: { case: 'quotes', value: {} } })
    expect(a.got).toEqual([])
    expect(a.refusals).toEqual(['a message could not be read: the first message is no snapshot'])
    expect(carrier.moves).toEqual([1, -1])
  })

  it('a quotes message whose columns differ in length ends in a new subscription', () => {
    // Until WP-1.3R, part 3, it ended in a line of the console and the old rows stayed.
    const rig = new Rig()
    const views: { state: SubscriptionState; symbols: readonly string[] }[] = []
    new TopicFeed(
      (topic, listener) => rig.connection.subscribe(topic, listener),
      quotes('SPY', 'SPX'),
      QUOTES,
      (view) => views.push({ state: view.state, symbols: view.value.symbols }),
    )
    const carrier = rig.open()
    vi.spyOn(console, 'error').mockImplementation(() => {})
    const rows = (bid: number[]) => ({
      symbol: ['SPY', 'SPX'],
      bid,
      ask: [1, 2],
      bidSize: [1, 2],
      askSize: [1, 2],
      last: [1, 2],
      lastSize: [1, 2],
      dayVolume: [1, 2],
      prevClose: [1, 2],
      quoteReceivedUs: [1, 2],
      tradeReceivedUs: [1, 2],
    })
    carrier.push({ id: 1, snapshot: true, body: { case: 'quotes', value: { rows: rows([1, 2]) } } })
    expect(views.at(-1)).toEqual({ state: 'current', symbols: ['SPY', 'SPX'] })
    carrier.push({ id: 1, body: { case: 'quotes', value: { rows: rows([1]) } } })
    expect(views.at(-1)).toEqual({ state: 'refused', symbols: ['SPY', 'SPX'] }) // rows stay, not live
    vi.advanceTimersByTime(AGAIN_FIRST_MS)
    expect(carrier.moves).toEqual([1, -1, 2])
    expect(views.at(-1)?.state).toBe('waiting')
    carrier.push({ id: 2, snapshot: true, body: { case: 'quotes', value: { rows: rows([3, 4]) } } })
    expect(views.at(-1)?.state).toBe('current')
  })

  it('a change, a close or a loss during the wait give one subscription, none and one', () => {
    const waiting = () => {
      const rig = new Rig()
      const a = new Recorder()
      const handle = rig.connection.subscribe(quotes('SPY'), a)
      const carrier = rig.open()
      carrier.push(refusal(1, RefusalKind.FAILED))
      vi.advanceTimersByTime(AGAIN_FIRST_MS / 2)
      return { rig, a, handle, carrier }
    }
    const changed = waiting()
    changed.handle.change(quotes('AAPL'))
    expect(changed.carrier.moves).toEqual([1, 2])
    expect(changed.a.states).toEqual(['refused', 'waiting'])
    vi.advanceTimersByTime(SILENCE_MS - 1) // the timer of the wait would have come by now
    expect(changed.carrier.moves).toEqual([1, 2])

    const closed = waiting()
    closed.handle.close()
    vi.advanceTimersByTime(AGAIN_LONGEST_MS)
    expect(closed.carrier.moves).toEqual([1])

    const lost = waiting()
    lost.carrier.end(1006)
    expect(lost.a.states).toEqual(['refused', 'waiting'])
    vi.advanceTimersByTime(FIRST_WAIT_MS)
    const next = lost.rig.open()
    vi.advanceTimersByTime(AGAIN_FIRST_MS)
    expect(next.moves).toEqual([2])
    expect(lost.carrier.moves).toEqual([1])
  })

  it('nothing is asked again after a stop', () => {
    const rig = new Rig()
    rig.connection.subscribe(quotes('SPY'), new Recorder())
    const carrier = rig.open()
    carrier.push(refusal(1, RefusalKind.FAILED))
    rig.connection.stop()
    vi.advanceTimersByTime(AGAIN_LONGEST_MS)
    expect(carrier.moves).toEqual([1])
    expect(rig.carriers).toHaveLength(1)
  })

  it('a refusal of a number that was changed away counts for nothing', () => {
    const rig = new Rig()
    const a = new Recorder()
    const handle = rig.connection.subscribe(quotes('SPY'), a)
    const carrier = rig.open()
    handle.change(quotes('AAPL'))
    carrier.push(refusal(1, RefusalKind.FAILED))
    carrier.push({ id: 2, snapshot: true, body: { case: 'quotes', value: {} } })
    expect(a.states).toEqual(['current'])
    expect(a.refusals).toEqual([])
  })
})

describe('a loss', () => {
  it('is followed by fresh subscriptions under new numbers, and the listeners hear of it', () => {
    const rig = new Rig()
    const a = new Recorder()
    rig.connection.subscribe(status, a)
    rig.connection.subscribe(quotes('SPY'), new Recorder())
    const first = rig.open()
    first.push(statusMessage(1, true))
    first.end(1006)
    expect(rig.phase).toBe('waiting')
    expect(a.states).toEqual(['current', 'waiting'])
    vi.advanceTimersByTime(FIRST_WAIT_MS - 1)
    expect(rig.carriers).toHaveLength(1)
    vi.advanceTimersByTime(1)
    const second = rig.open()
    expect(second.moves).toEqual([3, 4])
    first.push(statusMessage(1)) // the old carrier says nothing any more
    second.push(statusMessage(3, true))
    expect(a.got.map((m) => m.id)).toEqual([1, 3])
    expect(a.states).toEqual(['current', 'waiting', 'current'])
    expect(rig.connection.state.opened).toBe(2)
  })

  it('waits 0.5 s, doubling to 8 s, and from 0.5 s again once a connection brought a message', () => {
    const rig = new Rig()
    rig.connection.start()
    const waits: number[] = []
    for (let i = 0; i < 6; i++) {
      rig.last.accept()
      rig.last.end()
      const state = rig.connection.state
      waits.push((state.retryAt ?? 0) - Date.now())
      vi.advanceTimersByTime(waits.at(-1) ?? 0)
    }
    expect(waits).toEqual([500, 1000, 2000, 4000, LONGEST_WAIT_MS, LONGEST_WAIT_MS])
    rig.last.accept()
    rig.last.push(heartbeat(1))
    rig.last.end()
    expect((rig.connection.state.retryAt ?? 0) - Date.now()).toBe(FIRST_WAIT_MS)
  })

  it('is silence for 15 s: the carrier is given up at once', () => {
    const rig = new Rig()
    const carrier = rig.open()
    vi.advanceTimersByTime(SILENCE_MS - 1000)
    carrier.push(heartbeat(1_795_186_800_000_000))
    expect(rig.connection.dataTimeUs).toBe(1_795_186_800_000_000)
    vi.advanceTimersByTime(SILENCE_MS - 1)
    expect(rig.phase).toBe('open')
    vi.advanceTimersByTime(1)
    expect(carrier.closedWith?.[0]).toBe(SILENT_CODE)
    expect(rig.phase).toBe('waiting')
    expect(rig.connection.state.reason).toBe('no message for 15 s')
    carrier.end(1006) // its close comes later, if at all, and counts for nothing
    expect(rig.carriers).toHaveLength(1)
    vi.advanceTimersByTime(FIRST_WAIT_MS)
    expect(rig.carriers).toHaveLength(2)
  })

  it('by a restart of the backend says so', () => {
    const rig = new Rig()
    rig.open().end(RESTART_CODE)
    expect(rig.connection.state.reason).toBe('the backend restarts')
  })

  it('by a message that cannot be read closes the carrier and connects again', () => {
    const rig = new Rig()
    const carrier = rig.open()
    vi.spyOn(console, 'error').mockImplementation(() => {})
    carrier.raw(new Uint8Array([0xff, 0xff, 0xff]).buffer)
    expect(carrier.closedWith?.[0]).toBe(UNREADABLE_CODE)
    expect(rig.phase).toBe('waiting')
  })
})

describe('the time of the data', () => {
  it('comes with every heartbeat as a signal of its own, and the state stays as it is', () => {
    // An effect that reads the phase must not run every 5 s (the review of 2026-11-28: the status
    // screen asked the health route at every heartbeat).
    const rig = new Rig()
    const carrier = rig.open()
    const state = rig.connection.state
    const changes = rig.changes
    carrier.push(heartbeat(1_795_186_800_000_000))
    carrier.push(heartbeat(1_795_186_805_000_000))
    expect(rig.connection.state).toBe(state)
    expect(rig.changes).toBe(changes)
    expect(rig.dataTimes).toEqual([1_795_186_800_000_000, 1_795_186_805_000_000])
    expect('dataTimeUs' in rig.connection.state).toBe(false)
  })

  it('is kept over a loss, as the last that was told', () => {
    const rig = new Rig()
    const carrier = rig.open()
    carrier.push(heartbeat(1_795_186_800_000_000))
    carrier.end()
    expect(rig.connection.dataTimeUs).toBe(1_795_186_800_000_000)
  })
})

describe('the limits of a connection', () => {
  it('a carrier that neither opens nor closes is given up after 10 s', () => {
    const rig = new Rig()
    rig.connection.start()
    vi.advanceTimersByTime(CONNECT_MS - 1)
    expect(rig.phase).toBe('connecting')
    vi.advanceTimersByTime(1)
    expect(rig.last.closedWith?.[0]).toBe(SILENT_CODE)
    expect(rig.phase).toBe('waiting')
    expect(rig.connection.state.reason).toBe('the backend did not accept the connection in 10 s')
    rig.last.accept() // what it says later counts for nothing
    expect(rig.phase).toBe('waiting')
    vi.advanceTimersByTime(FIRST_WAIT_MS)
    expect(rig.carriers).toHaveLength(2)
  })

  it('a carrier that opened in time is not given up for it', () => {
    const rig = new Rig()
    const carrier = rig.open()
    vi.advanceTimersByTime(CONNECT_MS)
    carrier.push(heartbeat(1))
    vi.advanceTimersByTime(CONNECT_MS)
    expect(rig.phase).toBe('open')
  })

  it('a question for the session that is not answered counts as no answer after 10 s', async () => {
    const rig = new Rig()
    rig.hangs = true
    rig.connection.start()
    rig.last.end(1006)
    await vi.advanceTimersByTimeAsync(PROBE_MS - 1)
    expect(rig.phase).toBe('connecting')
    await vi.advanceTimersByTimeAsync(1)
    expect(rig.phase).toBe('waiting')
    expect(rig.connection.state.reason).toBe('the backend does not answer')
    await vi.advanceTimersByTimeAsync(FIRST_WAIT_MS)
    expect(rig.carriers).toHaveLength(2)
  })

  it('an answer for a connection that was stopped and started again counts for nothing', async () => {
    const rig = new Rig()
    let answer: (a: 'out') => void = () => {}
    const connection = new Connection({
      open: (protocol, events) => {
        const carrier = new FakeCarrier(protocol, events)
        rig.carriers.push(carrier)
        return carrier
      },
      session: () => new Promise((resolve) => (answer = resolve)),
      ended: (reason) => rig.ended.push(reason),
    })
    connection.start()
    rig.last.end(1006) // the session is asked
    connection.stop()
    connection.start()
    rig.last.accept()
    answer('out')
    await vi.advanceTimersByTimeAsync(0)
    expect(connection.state.phase).toBe('open')
    expect(rig.ended).toEqual([])
  })

  it('a Bye is no message that starts the wait anew', () => {
    // A backend that takes the connection and ends it at once is not asked twice a second.
    const rig = new Rig()
    rig.connection.start()
    const waits: number[] = []
    for (let i = 0; i < 3; i++) {
      rig.last.accept()
      rig.last.push({
        id: 0,
        body: { case: 'bye', value: { kind: ByeKind.PROTOCOL, reason: 'not a message' } },
      })
      rig.last.end(1000)
      waits.push((rig.connection.state.retryAt ?? 0) - Date.now())
      vi.advanceTimersByTime(waits.at(-1) ?? 0)
    }
    expect(waits).toEqual([500, 1000, 2000])
  })
})

describe('the end of the login session', () => {
  it('comes with Bye: the reason goes to the login screen, and nothing is tried', () => {
    const rig = new Rig()
    const carrier = rig.open()
    const reason = 'the login session has ended'
    carrier.push({ id: 0, body: { case: 'bye', value: { kind: ByeKind.SESSION_ENDED, reason } } })
    carrier.end(1000)
    expect(rig.phase).toBe('ended')
    expect(rig.ended).toEqual([reason])
    vi.advanceTimersByTime(60_000)
    expect(rig.carriers).toHaveLength(1)
    rig.connection.start() // after a new login
    expect(rig.carriers).toHaveLength(2)
  })

  it('is asked when a handshake is refused: no session means the login screen', async () => {
    const rig = new Rig()
    rig.session = 'out'
    rig.connection.start()
    rig.last.end(1006)
    await vi.advanceTimersByTimeAsync(0)
    expect(rig.phase).toBe('ended')
    expect(rig.ended).toEqual(['the backend has no session for this browser'])
  })

  it('no answer means trying again', async () => {
    const rig = new Rig()
    rig.session = 'unreachable'
    rig.connection.start()
    rig.last.end(1006)
    await vi.advanceTimersByTimeAsync(0)
    expect(rig.phase).toBe('waiting')
    expect(rig.connection.state.reason).toBe('the backend does not answer')
    await vi.advanceTimersByTimeAsync(FIRST_WAIT_MS)
    expect(rig.carriers).toHaveLength(2)
    expect(rig.reloads).toBe(0)
  })

  it('a session that is there twice while the handshake is refused reloads the page', async () => {
    const rig = new Rig()
    rig.connection.start()
    rig.last.end(1006)
    await vi.advanceTimersByTimeAsync(FIRST_WAIT_MS)
    expect(rig.reloads).toBe(0)
    rig.last.end(1006)
    await vi.advanceTimersByTimeAsync(0)
    expect(rig.reloads).toBe(1)
  })
})

describe('the JSON form', () => {
  it('is asked for by its subprotocol, and both directions are JSON text', () => {
    const rig = new Rig('json')
    const a = new Recorder()
    rig.connection.subscribe(status, a)
    const carrier = rig.open()
    expect(carrier.protocol).toBe(JSON_FORM)
    expect(carrier.moves).toEqual([1])
    carrier.push(statusMessage(1, true))
    carrier.raw('{"id": 1, "status": {"account": "x"}, "aFieldOfLater": 3}')
    expect(a.got.map((m) => m.body.case === 'status' && m.body.value.account)).toEqual([
      'main',
      'x',
    ])
  })
})

describe('stop', () => {
  it('closes the carrier and connects no more', () => {
    const rig = new Rig()
    const carrier = rig.open()
    rig.connection.stop()
    expect(carrier.closedWith?.[0]).toBe(1000)
    expect(rig.phase).toBe('idle')
    vi.advanceTimersByTime(60_000)
    expect(rig.carriers).toHaveLength(1)
  })

  it('while the session is asked keeps it stopped', async () => {
    const rig = new Rig()
    rig.connection.start()
    rig.last.end(1006)
    rig.connection.stop()
    await vi.advanceTimersByTimeAsync(10_000)
    expect(rig.phase).toBe('idle')
    expect(rig.carriers).toHaveLength(1)
  })
})

describe('the page', () => {
  it('reads the JSON switch from its address', () => {
    expect(wireOf('?wire=json')).toBe('json')
    expect(wireOf('')).toBe('protobuf')
    expect(wireOf('?wire=xml')).toBe('protobuf')
  })

  it('reloads at most once a minute', () => {
    expect(mayReload(null, 0)).toBe(true)
    expect(mayReload(1000, 60_999)).toBe(false)
    expect(mayReload(1000, 61_000)).toBe(true)
  })
})
