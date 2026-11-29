// The messages of the connection across the two languages (API-04): channel.proto and
// status.proto. The fixtures were written by the Python code (backend/tools/generate.py); this test
// decodes them against values stated here by hand, and encodes the same bytes and JSON. The client's
// message goes the other way in use: TypeScript writes it and Python reads it.
import {
  create,
  type DescMessage,
  fromBinary,
  fromJson,
  type JsonValue,
  type MessageInitShape,
  toBinary,
  toJson,
} from '@bufbuild/protobuf'
import { describe, expect, it } from 'vitest'
import chainFixture from '../../proto/fixtures/chain.json'
import chainSubscribeFixture from '../../proto/fixtures/chain_subscribe.json'
import quotesFixture from '../../proto/fixtures/quotes.json'
import selectionFixture from '../../proto/fixtures/selection.json'
import statusFixture from '../../proto/fixtures/status.json'
import subscribeFixture from '../../proto/fixtures/subscribe.json'
import ticketFixture from '../../proto/fixtures/ticket.json'
import ticketSubscribeFixture from '../../proto/fixtures/ticket_subscribe.json'
import { GreeksSource } from './gen/s3t/wire/v1/chain_pb'
import { ClientMessageSchema, NoteKind, ServerMessageSchema } from './gen/s3t/wire/v1/channel_pb'
import { BrokerPhase, DemandClass, SourceKind, StreamPhase } from './gen/s3t/wire/v1/status_pb'
import { IvSource, TicketBasis, TicketRight } from './gen/s3t/wire/v1/ticket_pb'
import { cell, rowCount } from './lib/columns'

const nan = Number.NaN

const subscribe: MessageInitShape<typeof ClientMessageSchema> = {
  body: {
    case: 'subscribe',
    value: { id: 7, topic: { case: 'quotes', value: { symbol: ['SPY', 'SPX'] } } },
  },
}

const quotes: MessageInitShape<typeof ServerMessageSchema> = {
  id: 7,
  snapshot: true,
  body: {
    case: 'quotes',
    value: {
      rows: {
        symbol: ['SPY', 'SPX'],
        bid: [0, nan],
        ask: [0.05, nan],
        bidSize: [12, nan],
        askSize: [0, nan],
        last: [nan, 6000.25],
        lastSize: [nan, nan],
        dayVolume: [0, nan],
        prevClose: [599.5, 5990],
        quoteReceivedUs: [1795186800000001, nan],
        tradeReceivedUs: [nan, 1795186800500000],
      },
      notes: { note: [{ symbol: 'NOSUCH', kind: NoteKind.UNKNOWN, text: 'not known' }] },
    },
  },
}

// The chain topic (WP-1.2), as backend/tools/generate.py writes it.
const chainSubscribe: MessageInitShape<typeof ClientMessageSchema> = {
  body: {
    case: 'subscribe',
    value: {
      id: 9,
      topic: {
        case: 'chain',
        value: {
          underlying: 'SPX',
          window: [
            { expiration: 'SPXW:2026-12-18', low: 5900, high: 6100 },
            { expiration: 'SPX:2026-12-18' },
          ],
        },
      },
    },
  },
}

const missingSide = {
  symbol: [''],
  bid: [nan],
  ask: [nan],
  bidSize: [nan],
  askSize: [nan],
  quoteUs: [nan],
  stale: [false],
  iv: [nan],
  delta: [nan],
  gamma: [nan],
  theta: [nan],
  vega: [nan],
  source: [GreeksSource.NONE],
  volume: [nan],
  openInterest: [nan],
}

const chain: MessageInitShape<typeof ServerMessageSchema> = {
  id: 9,
  snapshot: true,
  body: {
    case: 'chain',
    value: {
      head: {
        underlying: 'SPX',
        kind: 'index',
        spot: 6004.19,
        spotSource: 'trade',
        dataTimeUs: 1795186800000001,
        staleAfterS: 120,
      },
      expiration: [
        {
          index: 0,
          key: 'SPXW:2026-12-18',
          root: 'SPXW',
          date: '2026-12-18',
          settlement: 'pm',
          settlesAtUs: 1797627600000000,
          kind: 'regular',
          multiplier: 100,
          standard: true,
          strikes: 337,
          forward: 6024.5,
          forwardSource: 'parity',
          atmIv: 0.1394,
          expectedMoveMethod: 'straddle 0.6/0.3/0.1',
          brokerIv: 0.1392,
          exDividend: [],
          earningsBefore: false,
        },
      ],
      rows: {
        expiration: [0],
        strike: [6000],
        iv: [0.1412],
        call: {
          symbol: ['SPXW  261218C06000000'],
          bid: [89.9],
          ask: [91.8],
          bidSize: [nan],
          askSize: [12],
          quoteUs: [1795186800000001],
          stale: [false],
          iv: [0.1411],
          delta: [0.5422],
          gamma: [0.00194],
          theta: [-2.2556],
          vega: [5.7472],
          source: [GreeksSource.OWN],
          volume: [790],
          openInterest: [0],
        },
        put: missingSide,
      },
      notes: {
        note: [{ symbol: 'SPX:2026-12-18', kind: NoteKind.LEFT_OUT, text: 'unreadable' }],
      },
    },
  },
}

const status: MessageInitShape<typeof ServerMessageSchema> = {
  id: 1,
  body: {
    case: 'status',
    value: {
      source: { kind: SourceKind.FAKE, mark: 'SYNTHETIC DATA' },
      dataTimeUs: 1795186800000001,
      account: 'main',
      stream: {
        phase: StreamPhase.CONNECTED,
        sinceUs: 1795186800000000,
        reconnects: 2,
        resubscribing: true,
        lastGap: { sinceUs: 1, untilUs: 2, reason: 'lost' },
        aggregationPeriod: 0.5,
        loopErrors: 1,
      },
      subscriptions: {
        granted: 3,
        budget: 10000,
        refusedMessages: 2,
        classes: [{ demandClass: DemandClass.VIEWS, wanted: 4, granted: 3, counted: 3 }],
      },
      broker: {
        state: BrokerPhase.RETRYING,
        sinceUs: 1795186700000000,
        lastError: 'the token call failed (HTTP 503)',
        lastErrorAtUs: 1795186790000000,
        rate: 2,
        burst: 4,
        requestsLastMinute: 3,
        heldUntilUs: 0,
        rateLimited: 1,
        detail: [
          { name: 'Access token', text: 'valid' },
          { name: 'Token renews from', atUs: 1795187640000000 },
        ],
      },
    },
  },
}

function bytes(hex: string): Uint8Array {
  return Uint8Array.from(hex.match(/../g) ?? [], (b) => Number.parseInt(b, 16))
}

function hex(data: Uint8Array): string {
  return Array.from(data, (b) => b.toString(16).padStart(2, '0')).join('')
}

interface Fixture {
  binary_hex: string
  json: unknown
}

function sameInBothLanguages<T extends DescMessage>(
  schema: T,
  fixture: Fixture,
  values: MessageInitShape<T>,
): void {
  const expected = create(schema, values)
  // vitest takes NaN as equal to NaN.
  expect(fromBinary(schema, bytes(fixture.binary_hex))).toEqual(expected)
  expect(fromJson(schema, fixture.json as JsonValue)).toEqual(expected)
  expect(hex(toBinary(schema, expected))).toBe(fixture.binary_hex)
  expect(toJson(schema, expected)).toEqual(fixture.json)
}

// The ticket topic and the selection (WP-1.3), as backend/tools/generate.py writes them.
const ticketSubscribe: MessageInitShape<typeof ClientMessageSchema> = {
  body: {
    case: 'subscribe',
    value: { id: 11, topic: { case: 'ticket', value: { id: 'a1b2c3d4e5f6' } } },
  },
}

const ticket: MessageInitShape<typeof ServerMessageSchema> = {
  id: 11,
  snapshot: true,
  body: {
    case: 'ticket',
    value: {
      id: 'a1b2c3d4e5f6',
      underlying: 'AAPL',
      revision: 3,
      generatedName: 'Covered call AAPL 18 Dec',
      strategy: 'Covered call',
      limit: 2.5,
      basis: TicketBasis.COST,
      createdUs: 1795186800000001,
      updatedUs: 1795186860000000,
      dataTimeUs: 1795186861500000,
      spot: 230.15,
      spotSource: 'quote',
      leg: [
        {
          quantity: 100,
          stock: true,
          held: true,
          cost: 221.4,
          symbol: 'AAPL',
          multiplier: 1,
          bid: 230.14,
          ask: 230.16,
          mid: 230.15,
          ivSource: IvSource.NONE,
          delta: 1,
          gamma: 0,
          theta: 0,
          vega: 0,
          greeksSource: GreeksSource.OWN,
          entry: 221.4,
          extrinsic: 0,
        },
        {
          quantity: -1,
          expiration: 'AAPL:2026-12-18',
          strike: 240,
          right: TicketRight.CALL,
          symbol: 'AAPL  261218C00240000',
          multiplier: 100,
          date: '2026-12-18',
          settlesAtUs: 1797627600000000,
          bid: 2.4,
          iv: 0.2412,
          ivSource: IvSource.SURFACE,
          greeksSource: GreeksSource.NONE,
          stale: true,
          note: 'no ask',
        },
      ],
      totals: { units: 1, per: 100, limit: 2.5, limitEntered: true, extrinsic: 0 },
      payoff: {
        horizon: 'AAPL:2026-12-18',
        horizonUs: 1797627600000000,
        exact: true,
        maxProfit: 2110,
        lossUnlimited: true,
        breakeven: [218.9, 262.5],
        atZero: -21890,
      },
      margin: {
        requirement: 11507.5,
        method: 'Reg-T estimate, tastytrade rules',
        note: 'no price for the new legs',
      },
      europeanFormula: true,
      note: ['AAPL: 2 of 4 quotes are cut by the subscription budget'],
    },
  },
}

const selection: MessageInitShape<typeof ServerMessageSchema> = {
  id: 12,
  snapshot: true,
  body: { case: 'selection', value: { symbol: 'SPX' } },
}

describe('the messages of the connection', () => {
  it('a subscription, as a page writes it', () => {
    sameInBothLanguages(ClientMessageSchema, subscribeFixture, subscribe)
  })

  it('a snapshot of quotes', () => {
    sameInBothLanguages(ServerMessageSchema, quotesFixture, quotes)
  })

  it('a status', () => {
    sameInBothLanguages(ServerMessageSchema, statusFixture, status)
  })

  it('a subscription to a chain, and its snapshot', () => {
    sameInBothLanguages(ClientMessageSchema, chainSubscribeFixture, chainSubscribe)
    sameInBothLanguages(ServerMessageSchema, chainFixture, chain)
  })

  it('a subscription to a ticket, the ticket, and the selection', () => {
    sameInBothLanguages(ClientMessageSchema, ticketSubscribeFixture, ticketSubscribe)
    sameInBothLanguages(ServerMessageSchema, ticketFixture, ticket)
    sameInBothLanguages(ServerMessageSchema, selectionFixture, selection)
  })

  it('keeps what a ticket does not have apart from zero', () => {
    const message = fromBinary(ServerMessageSchema, bytes(ticketFixture.binary_hex))
    if (message.body.case !== 'ticket') throw new Error('not a ticket')
    const [shares, call] = message.body.value.leg
    // Unlimited is a flag and no number (PRC-08); a generated name is no name (WB-09).
    expect(message.body.value.payoff?.maxLoss).toBeUndefined()
    expect(message.body.value.payoff?.lossUnlimited).toBe(true)
    expect(message.body.value.payoff?.profitUnlimited).toBe(false)
    expect(message.body.value.name).toBeUndefined()
    expect(message.body.value.totals?.mid).toBeUndefined()
    expect(message.body.value.totals?.extrinsic).toBe(0)
    expect(shares?.strike).toBeUndefined()
    expect(shares?.theta).toBe(0)
    expect(call?.ask).toBeUndefined()
    expect(call?.quantity).toBe(-1)
    expect(call?.cost).toBeUndefined()
  })

  it('keeps an unset expected move apart from a missing column value', () => {
    const message = fromBinary(ServerMessageSchema, bytes(chainFixture.binary_hex))
    if (message.body.case !== 'chain') throw new Error('not a chain')
    const [expiration] = message.body.value.expiration
    expect(expiration?.expectedMove).toBeUndefined()
    expect(message.body.value.head?.earningsEstimated).toBeUndefined()
    expect(cell(message.body.value.rows?.put?.bid ?? [], 0)).toBeNull()
    expect(cell(message.body.value.rows?.call?.openInterest ?? [], 0)).toBe(0)
  })

  it('keeps what is missing apart from what is zero', () => {
    const message = fromBinary(ServerMessageSchema, bytes(statusFixture.binary_hex))
    if (message.body.case !== 'status') throw new Error('not a status')
    expect(message.body.value.liveSinceUs).toBeUndefined()
    expect(message.body.value.broker?.heldUntilUs).toBe(0)
    // The broker's own detail: a fact without an instant, and one without a text.
    const [token, renews] = message.body.value.broker?.detail ?? []
    expect([token?.text, token?.atUs]).toEqual(['valid', undefined])
    expect([renews?.text, renews?.atUs]).toEqual(['', 1795187640000000])
    expect(message.body.value.stream?.lastDataAtUs).toBeUndefined()
  })

  it('has the rows of market.proto inside', () => {
    const message = fromBinary(ServerMessageSchema, bytes(quotesFixture.binary_hex))
    if (message.body.case !== 'quotes' || !message.body.value.rows) throw new Error('no rows')
    expect(rowCount(message.body.value.rows)).toBe(2)
    expect(cell(message.body.value.rows.bid, 0)).toBe(0)
    expect(cell(message.body.value.rows.bid, 1)).toBeNull()
  })
})
