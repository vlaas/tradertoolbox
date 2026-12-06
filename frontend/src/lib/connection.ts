/** The one connection of the app to the backend (UI-03, API-03, API-04; API-08 on this side).
 *
 * Every live value of the app comes through here. A store says which topic it wants and gets that
 * topic's messages; it never sees the WebSocket. What carries the messages is behind `Carrier`,
 * so another carrier would replace `webSocket` below and nothing else.
 *
 * The rules (backend `s3t.api.channel`; plan section 8, WP-0.7 notes; proposals of WP-0.8):
 *
 * - A subscription has a number that this side chooses. The numbers rise and are never used
 *   again. A message of a number that is not current is ignored.
 * - After a reconnect every topic is subscribed again under a new number, and its first message
 *   is a snapshot. To change a topic, subscribe under a new number first, then end the old one.
 * - A chain subscription that is current is changed in place when the new topic keeps its
 *   underlying (`Change`; WP-1.4D): the rows in view move with a scroll. It keeps its number and
 *   its state, and no snapshot follows. In every other case a change is a new subscription as
 *   above.
 * - **What a subscription states has a number** (channel.proto, `Change`; WP-1.5R): 1 for what
 *   it was made with, and one more with every change, for the whole life of the subscription
 *   here. The number goes out with the statement: in the `Change`, or in the `Subscribe` when
 *   the change is a new subscription, also one that waits for the connection or for the page.
 *   The backend names it in every message that is made with that statement, and a store changes
 *   what it holds when the number comes, not when it states (`lib/chain/book.ts`). Nothing is
 *   mapped here. A topic that takes no change ignores the number.
 * - The page says whether it is hidden (`Page`; WP-1.4D): after every open, and when it changes.
 *   The backend ends the subscriptions that ask the broker for what a page shows some seconds
 *   after the page was hidden, as `HIDDEN`. Such a subscription is `away`, and is asked again
 *   when the page is shown. It is not asked while the page stays hidden, also not after a
 *   reconnect.
 * - The backend sends a heartbeat every 5 s. A browser is not told when its network has gone, so
 *   silence for 15 s is a loss. A carrier that has not opened after 10 s is given up, and a
 *   question for the session that is not answered in 10 s counts as no answer: a browser sets no
 *   limit of its own that the app could wait for (decided 2026-11-29, WP-1.3R part 3).
 * - After a loss the next attempt waits 0.5 s, doubling to 8 s. The wait starts again at 0.5 s
 *   once a connection has brought a message. A `Bye` is no such message: a backend that takes
 *   the connection and ends it at once is asked at the slowing pace.
 * - `Bye` with `SESSION_ENDED` ends the connection for good: the login screen, with the reason.
 *   A handshake that is refused asks the session: none means the login screen; the backend not
 *   answering means trying again; a session that is there twice in a row means the backend speaks
 *   another version of the messages, and the page reloads.
 * - `Refused` ends one subscription and says why (GEN-04 when the data is not there).
 * - Every subscription has a state: `waiting` for its snapshot, `current`, `refused`, or `away`
 *   for a hidden page. What a subscription said counts as its value only while it is current
 *   (`lib/live.ts`, `lib/topic.ts`). After a loss and after a change it waits again.
 * - A message that its listener cannot read (columns of different lengths; a first message that
 *   is no snapshot) ends that number as a refusal made on this side, of the kind `FAILED`.
 * - A subscription refused as `FAILED` is asked again under a new number after 2 s, doubling to
 *   60 s, and from 2 s again once it was current for a minute. The other kinds are not asked
 *   again by themselves: the same question would get the same answer (`UNAVAILABLE` ends with a
 *   restart of the backend, which is a reconnect). Every subscription is asked again after a
 *   reconnect and when its topic changes (decided 2026-11-29, WP-1.3R part 3). `HIDDEN` is no
 *   refusal for a listener: the subscription is away, as above.
 * - The time of the data comes with every heartbeat and is a signal of its own. The state is
 *   replaced only when something of it changed, so what reads the phase does not run every 5 s.
 */
import { create, fromBinary, fromJsonString, toBinary, toJsonString } from '@bufbuild/protobuf'
import {
  ByeKind,
  type ClientMessage,
  ClientMessageSchema,
  RefusalKind,
  type Refused,
  RefusedSchema,
  type ServerMessage,
  ServerMessageSchema,
  type Subscribe,
} from '../gen/s3t/wire/v1/channel_pb'

export const PROTOBUF = 's3t.v1.protobuf'
export const JSON_FORM = 's3t.v1.json'
export const SILENCE_MS = 15_000
/** How long a carrier may take to open, and the backend to say whether there is a session. */
export const CONNECT_MS = 10_000
export const PROBE_MS = 10_000
/** A subscription that failed is asked again after this wait, doubling to the longest; from the
 * first again once it was current for `STEADY_MS`. */
export const AGAIN_FIRST_MS = 2_000
export const AGAIN_LONGEST_MS = 60_000
export const STEADY_MS = 60_000
export const FIRST_WAIT_MS = 500
export const LONGEST_WAIT_MS = 8_000
/** The close code of a backend that stops or restarts. */
export const RESTART_CODE = 1012
/** The close codes this side uses: a silent connection, and a message that cannot be read. */
export const SILENT_CODE = 4000
export const UNREADABLE_CODE = 4001

/** What a subscription asks for: the `topic` of `Subscribe`. */
export type Topic = Exclude<Subscribe['topic'], { case: undefined }>

export type Wire = 'protobuf' | 'json'

/** What a carrier tells the connection. */
export interface CarrierEvents {
  open(): void
  message(data: ArrayBuffer | string): void
  close(code: number, reason: string): void
}

/** One opened carrier: it moves whole messages. */
export interface Carrier {
  send(data: Uint8Array | string): void
  close(code: number, reason: string): void
}

export type OpenCarrier = (protocol: string, events: CarrierEvents) => Carrier

/** The answer of `GET /api/session`: there is a session, there is none, or no answer. */
export type SessionProbe = () => Promise<'in' | 'out' | 'unreachable'>

/**
 * - `waiting`: asked for, or to be asked for when the connection is open; its snapshot has not
 *   come. So it is after a loss and after a change.
 * - `current`: its snapshot came under its current number, and the listener took it.
 * - `refused`: the backend ended it, or a message of it could not be read.
 * - `away`: the backend ended it because the page is hidden. It is asked again when the page is
 *   shown, and not before: no loss and no change of its topic asks it.
 */
export type SubscriptionState = 'waiting' | 'current' | 'refused' | 'away'

export interface Listener {
  /** A message of this subscription. One with `snapshot` replaces everything said before. A
   * listener that cannot read a message throws: the subscription then ends as one that failed. */
  message(message: ServerMessage): void
  /** The state changed; a subscription starts as `waiting`. `refused` is what the backend said,
   * or what this side says of a message that could not be read; null in the other states. */
  state?(state: SubscriptionState, refused: Refused | null): void
}

export interface Handle {
  /** Ask for something else: subscribe anew, then end the old subscription. A chain subscription
   * that is current and keeps its underlying is changed in place: it stays current, and its
   * next message has the rows that came in. Returns the number of this statement, which the
   * backend's messages name from when they are made with it. */
  change(topic: Topic): number
  /** The number of what the subscription states now: 1 before its first change. */
  readonly statement: number
  close(): void
}

/**
 * - `idle`: not started, or stopped.
 * - `connecting`: a carrier is opening.
 * - `open`: open; the subscriptions are sent.
 * - `waiting`: lost; the next attempt is at `retryAt`.
 * - `ended`: the login session has ended; nothing is tried until `start`.
 */
export type Phase = 'idle' | 'connecting' | 'open' | 'waiting' | 'ended'

export interface ConnectionState {
  phase: Phase
  /** Since when, in milliseconds of `Date.now`. */
  since: number
  /** Why the last connection ended, for people. Empty before the first loss. */
  reason: string
  /** When the next attempt starts, while `waiting`. */
  retryAt: number | null
  /** Connections that were open so far. */
  opened: number
}

export interface Options {
  open: OpenCarrier
  session: SessionProbe
  wire?: Wire
  /** Every change of the state. */
  changed?: (state: ConnectionState) => void
  /** The time of the data, at every heartbeat. */
  dataTime?: (dataTimeUs: number) => void
  /** The login session has ended. */
  ended?: (reason: string) => void
  /** The backend speaks another version of the messages. */
  reload?: () => void
}

interface Entry {
  topic: Topic
  listener: Listener
  /** The number on the current connection, or null when it is not subscribed there. */
  id: number | null
  state: SubscriptionState
  /** The timer of the wait before it is asked again, while one runs. */
  again: ReturnType<typeof setTimeout> | undefined
  /** The wait of the next time it fails. */
  wait: number
  /** Since when it is current, in milliseconds of `Date.now`. */
  currentSince: number | null
  /** The number of what it states now. */
  statement: number
}

interface Current {
  carrier: Carrier | null
  open: boolean
  heard: boolean
  bye: { kind: ByeKind; reason: string } | null
}

export class Connection {
  state: ConnectionState = {
    phase: 'idle',
    since: Date.now(),
    reason: '',
    retryAt: null,
    opened: 0,
  }
  /** The time of the data, from the last heartbeat; it stays over a loss. */
  dataTimeUs: number | null = null

  private readonly options: Options
  private readonly wire: Wire
  private readonly entries = new Set<Entry>()
  private readonly byId = new Map<number, Entry>()
  private nextId = 1
  private wait = FIRST_WAIT_MS
  private refusedInRow = 0
  /** Rises with every attempt and every stop: an answer for an older one counts for nothing. */
  private attempt = 0
  private current: Current | null = null
  /** Whether the page is hidden, as it was last told. */
  private hidden = false
  private silence: ReturnType<typeof setTimeout> | undefined
  private retry: ReturnType<typeof setTimeout> | undefined

  constructor(options: Options) {
    this.options = options
    this.wire = options.wire ?? 'protobuf'
  }

  /** Connect, and keep connecting after a loss. */
  start(): void {
    if (this.state.phase !== 'idle' && this.state.phase !== 'ended') return
    this.wait = FIRST_WAIT_MS
    this.refusedInRow = 0
    this.connect()
  }

  /** Close the connection and stop. The subscriptions stay for the next `start`. */
  stop(): void {
    this.attempt += 1
    clearTimeout(this.retry)
    this.drop({ code: 1000, reason: 'closed by the page' })
    this.update({ phase: 'idle', retryAt: null })
  }

  subscribe(topic: Topic, listener: Listener): Handle {
    const entry: Entry = {
      topic,
      listener,
      id: null,
      state: 'waiting',
      again: undefined,
      wait: AGAIN_FIRST_MS,
      currentSince: null,
      statement: 1,
    }
    this.entries.add(entry)
    if (this.state.phase === 'open') this.ask(entry)
    return {
      change: (next) => this.change(entry, next),
      get statement() {
        return entry.statement
      },
      close: () => this.unsubscribe(entry),
    }
  }

  /** The page is hidden, or shown again (`visibilitychange`). The backend is told, and what it
   * ended for a hidden page is asked again when the page is shown. */
  page(hidden: boolean): void {
    if (hidden === this.hidden) return
    this.hidden = hidden
    this.tellPage()
    if (hidden) return
    for (const entry of this.entries) {
      if (entry.state !== 'away') continue
      this.tell(entry, 'waiting', null) // for the connection, where it is not open
      if (this.state.phase === 'open') this.ask(entry)
    }
  }

  private tellPage(): void {
    this.send(
      create(ClientMessageSchema, { body: { case: 'page', value: { hidden: this.hidden } } }),
    )
  }

  // ------------------------------------------------------------------ subscriptions

  /** Subscribe under a new number, then end the number it had: the entry has one number at a
   * time, and it waits for the snapshot of the new one. */
  private ask(entry: Entry): void {
    clearTimeout(entry.again)
    entry.again = undefined
    const old = entry.id
    const id = this.nextId++
    entry.id = id
    this.byId.set(id, entry)
    this.send(
      create(ClientMessageSchema, {
        body: { case: 'subscribe', value: { id, topic: entry.topic, statement: entry.statement } },
      }),
    )
    if (old !== null) this.end(old)
    this.tell(entry, 'waiting', null)
  }

  /** End a number at the backend. */
  private end(id: number): void {
    this.byId.delete(id)
    this.send(create(ClientMessageSchema, { body: { case: 'unsubscribe', value: { id } } }))
  }

  private change(entry: Entry, topic: Topic): number {
    if (!this.entries.has(entry)) return entry.statement
    const before = entry.topic
    entry.topic = topic
    entry.statement += 1
    const statement = entry.statement
    if (
      entry.id !== null &&
      entry.state === 'current' &&
      before.case === 'chain' &&
      topic.case === 'chain' &&
      before.value.underlying === topic.value.underlying
    ) {
      // In place: the subscription goes on under its number.
      this.send(
        create(ClientMessageSchema, {
          body: { case: 'change', value: { id: entry.id, topic, statement } },
        }),
      )
      return statement
    }
    entry.wait = AGAIN_FIRST_MS // another question
    clearTimeout(entry.again)
    entry.again = undefined
    // One that the backend ended for a hidden page is asked when the page is shown.
    if (this.state.phase === 'open' && entry.state !== 'away') this.ask(entry)
    return statement
  }

  private unsubscribe(entry: Entry): void {
    if (!this.entries.delete(entry)) return
    clearTimeout(entry.again)
    entry.again = undefined
    if (entry.id !== null && this.state.phase === 'open') this.end(entry.id)
    entry.id = null
  }

  /** The subscription has ended: the backend said so, or (`here`) a message of it could not be
   * read, and then the backend is told to end the number. */
  private refuse(entry: Entry, refused: Refused, here: boolean): void {
    const id = entry.id
    entry.id = null
    if (id !== null) {
      if (here) this.end(id)
      else this.byId.delete(id)
    }
    if (refused.kind === RefusalKind.HIDDEN) {
      // No refusal for the listener: it waits for the page.
      const ran = entry.currentSince !== null
      this.tell(entry, this.hidden ? 'away' : 'waiting', null)
      if (this.hidden) return
      // The page was shown while this message was on its way, and the backend knows it by now.
      if (ran && this.state.phase === 'open') this.ask(entry)
      // Refused as hidden though this side had said that it is shown: not at once again.
      else this.askLater(entry)
      return
    }
    const steady = entry.currentSince !== null && Date.now() - entry.currentSince >= STEADY_MS
    if (steady) entry.wait = AGAIN_FIRST_MS
    this.tell(entry, 'refused', refused)
    if (refused.kind === RefusalKind.FAILED) this.askLater(entry)
  }

  /** Ask again after the entry's wait, which doubles. */
  private askLater(entry: Entry): void {
    const wait = entry.wait
    entry.wait = Math.min(wait * 2, AGAIN_LONGEST_MS)
    clearTimeout(entry.again)
    entry.again = setTimeout(() => {
      entry.again = undefined
      const asked = this.entries.has(entry) && entry.id === null
      if (asked && this.state.phase === 'open') this.ask(entry)
    }, wait)
  }

  private unreadable(entry: Entry, why: string): void {
    const reason = `a message could not be read: ${why}`
    this.refuse(entry, create(RefusedSchema, { kind: RefusalKind.FAILED, reason }), true)
  }

  private tell(entry: Entry, state: SubscriptionState, refused: Refused | null): void {
    if (entry.state === state && state !== 'refused') return
    entry.state = state
    entry.currentSince = state === 'current' ? Date.now() : null
    entry.listener.state?.(state, refused)
  }

  // ------------------------------------------------------------------ the carrier

  private connect(): void {
    const current: Current = { carrier: null, open: false, heard: false, bye: null }
    this.attempt += 1
    this.current = current
    this.update({ phase: 'connecting', retryAt: null })
    const protocol = this.wire === 'json' ? JSON_FORM : PROTOBUF
    const mine = () => this.current === current
    clearTimeout(this.silence)
    this.silence = setTimeout(() => {
      if (mine() && !current.open) {
        this.lose('the backend did not accept the connection in 10 s', SILENT_CODE)
      }
    }, CONNECT_MS)
    current.carrier = this.options.open(protocol, {
      open: () => mine() && this.opened(current),
      message: (data) => mine() && this.received(current, data),
      close: (code, reason) => mine() && this.closed(current, code, reason),
    })
  }

  private opened(current: Current): void {
    current.open = true
    this.update({ phase: 'open', opened: this.state.opened + 1 })
    this.listen()
    this.tellPage() // a new connection counts as shown until it says otherwise
    for (const entry of this.entries) if (entry.state !== 'away') this.ask(entry)
  }

  private received(current: Current, data: ArrayBuffer | string): void {
    let message: ServerMessage
    try {
      message =
        typeof data === 'string'
          ? fromJsonString(ServerMessageSchema, data, { ignoreUnknownFields: true })
          : fromBinary(ServerMessageSchema, new Uint8Array(data))
    } catch (e) {
      console.error('a message of the backend cannot be read', e)
      this.lose('a message of the backend could not be read', UNREADABLE_CODE)
      return
    }
    this.listen()
    const body = message.body
    if (!current.heard && body.case !== 'bye') {
      current.heard = true
      this.wait = FIRST_WAIT_MS
      this.refusedInRow = 0
    }
    if (message.id === 0) {
      if (body.case === 'heartbeat') {
        this.dataTimeUs = body.value.dataTimeUs
        this.options.dataTime?.(body.value.dataTimeUs)
      } else if (body.case === 'bye')
        current.bye = { kind: body.value.kind, reason: body.value.reason }
      return
    }
    const entry = this.byId.get(message.id)
    if (entry === undefined || entry.id !== message.id) return
    if (body.case === 'refused') {
      this.refuse(entry, body.value, false)
      return
    }
    if (entry.state !== 'current' && !message.snapshot) {
      console.error('a subscription got a first message that is no snapshot', entry.topic.case)
      this.unreadable(entry, 'the first message is no snapshot')
      return
    }
    try {
      entry.listener.message(message)
    } catch (e) {
      console.error('a message of a subscription cannot be read', entry.topic.case, e)
      this.unreadable(entry, e instanceof Error ? e.message : String(e))
      return
    }
    if (message.snapshot) this.tell(entry, 'current', null)
  }

  private closed(current: Current, code: number, reason: string): void {
    const wasOpen = current.open
    const bye = current.bye
    this.drop()
    if (bye?.kind === ByeKind.SESSION_ENDED) {
      this.finish(bye.reason || 'the login session has ended')
    } else if (!wasOpen) {
      void this.refused()
    } else if (bye?.kind === ByeKind.PROTOCOL) {
      this.later(`the backend could not read a message: ${bye.reason}`)
    } else if (code === RESTART_CODE) {
      this.later('the backend restarts')
    } else {
      this.later(reason ? `closed: ${reason}` : `closed (${code})`)
    }
  }

  /** The handshake was refused, or the backend is not there: ask the session why. */
  private async refused(): Promise<void> {
    const attempt = this.attempt
    const answer = await this.probe()
    if (attempt !== this.attempt) return // stopped meanwhile, or stopped and started again
    if (answer === 'out') {
      this.finish('the backend has no session for this browser')
    } else if (answer === 'unreachable') {
      this.later('the backend does not answer')
    } else {
      this.refusedInRow += 1
      if (this.refusedInRow >= 2) this.options.reload?.()
      this.later('the backend refuses the connection')
    }
  }

  /** The session, as the backend says; no answer in time is no answer. */
  private probe(): Promise<'in' | 'out' | 'unreachable'> {
    return new Promise((resolve) => {
      const limit = setTimeout(() => resolve('unreachable'), PROBE_MS)
      const answered = (answer: 'in' | 'out' | 'unreachable') => {
        clearTimeout(limit)
        resolve(answer)
      }
      this.options.session().then(answered, () => answered('unreachable'))
    })
  }

  /** Give up the current carrier at once, without waiting for its close. */
  private lose(reason: string, code: number): void {
    this.drop({ code, reason })
    this.later(reason)
  }

  /** Forget the current carrier: nothing it says counts any more. `close` closes it too. */
  private drop(close?: { code: number; reason: string }): void {
    clearTimeout(this.silence)
    const current = this.current
    this.current = null
    if (close !== undefined) current?.carrier?.close(close.code, close.reason)
    this.byId.clear()
    for (const entry of this.entries) {
      entry.id = null
      clearTimeout(entry.again)
      entry.again = undefined
      // What it said is no longer current. One that is away for a hidden page stays so.
      if (entry.state !== 'away') this.tell(entry, 'waiting', null)
    }
  }

  private later(reason: string): void {
    const wait = this.wait
    this.wait = Math.min(this.wait * 2, LONGEST_WAIT_MS)
    this.update({ phase: 'waiting', reason, retryAt: Date.now() + wait })
    clearTimeout(this.retry)
    this.retry = setTimeout(() => this.connect(), wait)
  }

  private finish(reason: string): void {
    clearTimeout(this.retry)
    this.update({ phase: 'ended', reason, retryAt: null })
    this.options.ended?.(reason)
  }

  private listen(): void {
    clearTimeout(this.silence)
    const current = this.current
    this.silence = setTimeout(() => {
      if (current !== null && this.current === current) {
        this.lose('no message for 15 s', SILENT_CODE)
      }
    }, SILENCE_MS)
  }

  private send(message: ClientMessage): void {
    const carrier = this.current?.open ? this.current.carrier : null
    if (carrier === null) return
    carrier.send(
      this.wire === 'json'
        ? toJsonString(ClientMessageSchema, message)
        : toBinary(ClientMessageSchema, message),
    )
  }

  private update(patch: Partial<ConnectionState>): void {
    const keys = Object.keys(patch) as (keyof ConnectionState)[]
    if (keys.every((key) => patch[key] === this.state[key])) return
    const since = patch.phase !== undefined && patch.phase !== this.state.phase
    this.state = { ...this.state, ...patch, ...(since ? { since: Date.now() } : {}) }
    this.options.changed?.(this.state)
  }
}

// ------------------------------------------------------------------ the browser's parts

/** The WebSocket of this page's backend: `/api/ws` on the page's own host and port. */
export function webSocket(where: Location = location): OpenCarrier {
  const url = `${where.protocol === 'https:' ? 'wss' : 'ws'}://${where.host}/api/ws`
  return (protocol, events) => {
    const socket = new WebSocket(url, [protocol])
    socket.binaryType = 'arraybuffer'
    socket.onopen = () => events.open()
    socket.onmessage = (event: MessageEvent<ArrayBuffer | string>) => events.message(event.data)
    socket.onclose = (event) => events.close(event.code, event.reason)
    return {
      send: (data) => socket.send(data),
      close: (code, reason) => {
        socket.onopen = socket.onmessage = socket.onclose = null
        socket.close(code, reason)
      },
    }
  }
}

/** The JSON form for reading along (API-04): `?wire=json` in the page's address. */
export function wireOf(search: string): Wire {
  return new URLSearchParams(search).get('wire') === 'json' ? 'json' : 'protobuf'
}

/** A reload at most once a minute, so that a backend that refuses for good is no reload loop. */
export function mayReload(last: number | null, now: number): boolean {
  return last === null || !(now - last < 60_000)
}
