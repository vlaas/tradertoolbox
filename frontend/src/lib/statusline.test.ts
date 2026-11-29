// The status bar's texts (BRK-06, BRK-09, SUB-07, GEN-11, UI-05): short in the bar, the whole
// sentence in the title, each state in words, times in the chosen zone (UI-12).
import { create } from '@bufbuild/protobuf'
import { describe, expect, it } from 'vitest'
import {
  BrokerPhase,
  BrokerStateSchema,
  SourceKind,
  SourceSchema,
  StreamPhase,
  StreamStateSchema,
  SubscriptionsSchema,
} from '../gen/s3t/wire/v1/status_pb'
import type { ConnectionState } from './connection'
import {
  connectionLost,
  brokerPart,
  connectionPart,
  detailValue,
  sourceMark,
  streamPart,
  subscriptionsPart,
} from './statusline'

// 2026-11-20 15:00:00 UTC, 10:00:00 New York.
const T = Date.UTC(2026, 10, 20, 15, 0, 0) * 1000
const S = 1_000_000
const MINUTE = 60 * S

const state = (patch: Partial<ConnectionState>): ConnectionState => ({
  phase: 'open',
  since: 0,
  reason: '',
  retryAt: null,
  opened: 1,
  ...patch,
})

describe('the connection to the backend', () => {
  it('says when it is lost, why, and when it is tried again', () => {
    expect(connectionPart(state({}), 0)).toMatchObject({ text: 'Backend ok', level: 'ok' })
    const waiting = state({ phase: 'waiting', reason: 'the backend restarts', retryAt: 4000 })
    expect(connectionPart(waiting, 1000)).toEqual({
      text: 'Backend lost · retry 3 s',
      title: 'Connection lost (the backend restarts), retrying in 3 s.',
      level: 'error',
    })
    expect(connectionPart(state({ phase: 'connecting', opened: 0 }), 0).text).toBe('Connecting')
    expect(connectionPart(state({ phase: 'connecting', reason: 'x' }), 0)).toMatchObject({
      text: 'Backend lost · connecting',
      title: 'Connection lost (x); connecting again.',
    })
  })

  it('is lost for a screen in every phase but open and idle', () => {
    const lost = (['open', 'idle', 'connecting', 'waiting', 'ended'] as const).map((phase) =>
      connectionLost(state({ phase })),
    )
    expect(lost).toEqual([false, false, true, true, true])
  })
})

describe('the stream', () => {
  const gap = { sinceUs: T, untilUs: T + 2 * S, reason: 'lost' }

  it('is short in the bar and whole in its title', () => {
    const connected = create(StreamStateSchema, {
      phase: StreamPhase.CONNECTED,
      aggregationPeriod: 0.5,
    })
    expect(streamPart(connected, T)).toEqual({
      text: 'Stream ok · 0.5 s',
      title: 'Stream connected, quotes every 0.5 s.',
      level: 'ok',
    })
  })

  it('shows a gap for ten minutes after it, and keeps it in the title', () => {
    const after = create(StreamStateSchema, {
      phase: StreamPhase.CONNECTED,
      resubscribing: true,
      lastGap: gap,
    })
    expect(streamPart(after, T + 5 * MINUTE)).toEqual({
      text: 'Stream resubscribing · gap 2 s',
      title:
        'Stream connected; sending the subscriptions again. Last gap 10:00:00–10:00:02 ET (lost).',
      level: 'warn',
    })
    const later = streamPart(after, T + 11 * MINUTE)
    expect(later.text).toBe('Stream resubscribing')
    expect(later.title).toContain('Last gap 10:00:00–10:00:02 ET')
  })

  it('names a stall and a disconnection, in the chosen zone', () => {
    const stalled = create(StreamStateSchema, {
      phase: StreamPhase.CONNECTING,
      stalled: true,
      lastDataAtUs: T,
    })
    expect(streamPart(stalled, T, 'UTC')).toEqual({
      text: 'Stream stalled',
      title: 'Stream stalled: no data since 15:00:00 UTC; reconnecting.',
      level: 'warn',
    })
    const down = create(StreamStateSchema, {
      phase: StreamPhase.DISCONNECTED,
      reason: 'closed by the server',
    })
    expect(streamPart(down, T)).toMatchObject({
      text: 'Stream down',
      title: 'Stream disconnected: closed by the server; reconnecting.',
      level: 'error',
    })
    expect(streamPart(undefined, T).level).toBe('quiet')
  })
})

describe('the subscriptions', () => {
  it('are the granted of the budget, with what is pending or lost', () => {
    expect(
      subscriptionsPart(create(SubscriptionsSchema, { granted: 1046, budget: 25000 })),
    ).toEqual({
      text: 'Subs 1,046/25,000',
      title:
        'Subscriptions: 1,046 of 25,000 granted, 0 changes pending, 0 batches lost, 0 rate errors.',
      level: 'ok',
    })
    const behind = create(SubscriptionsSchema, { granted: 3, budget: 10, pending: 2, lost: 1 })
    expect(subscriptionsPart(behind)).toMatchObject({
      text: 'Subs 3/10 · 2 pending · 1 lost',
      level: 'warn',
    })
  })

  it('says a subscription message that the server refused: a fault', () => {
    const refused = subscriptionsPart(
      create(SubscriptionsSchema, { granted: 3, budget: 10, refusedMessages: 2 }),
    )
    expect(refused).toMatchObject({ text: 'Subs 3/10 · 2 refused', level: 'warn' })
    expect(refused.title).toContain('The server refused 2 subscription messages: see the log.')
  })
})

describe('the broker’s connection for requests', () => {
  // GEN-09 as amended on 2026-11-28: the state is every broker's, and what is Tastytrade's own
  // (its access token) is detail that the app shows without knowing it.
  const broker = (patch: object) =>
    create(BrokerStateSchema, {
      state: BrokerPhase.READY,
      rate: 2,
      burst: 4,
      requestsLastMinute: 3,
      ...patch,
    })
  const token = [
    { name: 'Access token', text: 'valid' },
    { name: 'Token renews from', text: '', atUs: T + 60 * S },
  ]

  it('has the requests beside the limit, and the broker’s own detail in its sentence', () => {
    expect(brokerPart(broker({ detail: token }), T)).toEqual({
      text: 'Broker 3/min ≤2/s',
      title:
        'Broker: 3 requests in the last minute; the limit is 2.0 a second, 4 at once. ' +
        'Access token: valid; Token renews from: 10:01:00 ET.',
      level: 'ok',
    })
    // An instant of the detail is written in the zone chosen (UI-12).
    expect(brokerPart(broker({ detail: token }), T, 'UTC').title).toContain(
      'Token renews from: 15:01:00 UTC.',
    )
    // The app knows no name: another broker's detail is shown the same way.
    const other = [{ name: 'Session key', text: 'rotates daily' }]
    expect(brokerPart(broker({ detail: other }), T).title).toContain('Session key: rotates daily.')
    expect(brokerPart(broker({}), T).title).toBe(
      'Broker: 3 requests in the last minute; the limit is 2.0 a second, 4 at once.',
    )
    expect(brokerPart(undefined, T)).toMatchObject({ text: 'Broker ?', level: 'quiet' })
  })

  it('says a broker that is retried or refuses, with the reason', () => {
    const retrying = brokerPart(
      broker({ state: BrokerPhase.RETRYING, lastError: 'the token call failed (HTTP 408)' }),
      T,
    )
    expect(retrying).toMatchObject({ text: 'Broker 3/min ≤2/s · retrying', level: 'warn' })
    expect(retrying.title).toContain(
      'The broker could not be asked: the token call failed (HTTP 408); the next request tries again.',
    )
    const refused = brokerPart(
      broker({ state: BrokerPhase.REFUSED, lastError: 'invalid_grant' }),
      T,
    )
    expect(refused).toMatchObject({ text: 'Broker 3/min ≤2/s · refused', level: 'error' })
    expect(refused.title).toContain(
      'The broker refuses the access: invalid_grant; no request is made until the backend is started again.',
    )
    expect(brokerPart(broker({ state: BrokerPhase.UNSPECIFIED }), T)).toMatchObject({
      text: 'Broker 3/min ≤2/s · ?',
      level: 'warn',
    })
  })

  it('names a wait that the broker asked for, while it lasts', () => {
    const held = broker({ heldUntilUs: T + 30 * S })
    expect(brokerPart(held, T)).toMatchObject({
      text: 'Broker 3/min ≤2/s · held 10:00',
      level: 'warn',
    })
    expect(brokerPart(held, T).title).toContain(
      'Every request waits until 10:00:30 ET: the broker said the limit was passed.',
    )
    expect(brokerPart(held, T + 31 * S)).toMatchObject({ text: 'Broker 3/min ≤2/s', level: 'ok' })
  })

  it('writes one fact of the broker’s own as its text and its instant', () => {
    const fact = (patch: object) => broker({ detail: [{ name: 'x', ...patch }] }).detail[0]
    expect(detailValue(fact({ text: 'valid' }))).toBe('valid')
    expect(detailValue(fact({ atUs: T }))).toBe('10:00:00 ET')
    expect(detailValue(fact({ text: 'about', atUs: T }), 'UTC')).toBe('about 15:00:00 UTC')
    expect(detailValue(fact({}))).toBe('—')
    // The zone is named as it is called at the instant shown, not as it is called today.
    const summer = Date.UTC(2026, 6, 1, 12) * 1000
    expect(detailValue(fact({ atUs: summer }), 'Europe/Tallinn')).toMatch(
      /^15:00:00 (EEST|GMT\+3)$/,
    )
    expect(detailValue(fact({ atUs: T }), 'Europe/Tallinn')).toMatch(/^17:00:00 (EET|GMT\+2)$/)
  })
})

describe('the mark of GEN-11', () => {
  it('is the backend’s text off the live broker, and none on it', () => {
    const mark = (kind: SourceKind, text: string) =>
      sourceMark(create(SourceSchema, { kind, mark: text }))
    expect(mark(SourceKind.FAKE, 'SYNTHETIC DATA')).toBe('SYNTHETIC DATA')
    expect(mark(SourceKind.REPLAY, 'REPLAY 2026-11-20')).toBe('REPLAY 2026-11-20')
    expect(mark(SourceKind.LIVE, '')).toBeNull()
    expect(mark(SourceKind.FAKE, '')).toBe('NOT LIVE') // never no mark off the live broker
    expect(sourceMark(undefined)).toBeNull()
  })
})
