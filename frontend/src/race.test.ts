// The rule of the browser tests for a refusal that raced an edit from outside (`e2e/race.ts`): the gap
// between the edit's answer and the topic's message is some milliseconds, which no browser test can
// force. The messages are encoded with the schema that the page reads.
import { create, toBinary, toJsonString } from '@bufbuild/protobuf'
import { describe, expect, it } from 'vitest'
import { type OutsideEdit, racing, ticketOf, ticketOfJson, type Told } from '../e2e/race'
import { ServerMessageSchema } from './gen/s3t/wire/v1/channel_pb'

const url = 'http://127.0.0.1:4178/api/tickets/t1/grid'
const edit: OutsideEdit = { ticket: 't1', began: 10, answered: 20, revision: 3 }
const told: Told[] = [
  { ticket: 't1', revision: 2, at: 5 },
  { ticket: 't2', revision: 3, at: 21 },
  { ticket: 't1', revision: 2, at: 22 },
  { ticket: 't1', revision: 3, at: 30 },
]

describe('a refusal of a question of the payoff', () => {
  it('raced the edit until the page was told of it, also after its answer', () => {
    expect(racing({ url, sent: 8, at: 12 }, [edit], told)).toBe(true)
    expect(racing({ url, sent: 15, at: 18 }, [edit], told)).toBe(true)
    // The case of 2026-12-17: sent after the edit's answer, before the topic's message.
    expect(racing({ url, sent: 21, at: 24 }, [edit], told)).toBe(true)
    // Sent before the message, answered after it.
    expect(racing({ url, sent: 29, at: 35 }, [edit], told)).toBe(true)
  })

  it('is an error once the page was told, and before the edit began', () => {
    expect(racing({ url, sent: 31, at: 33 }, [edit], told)).toBe(false)
    expect(racing({ url, sent: 6, at: 9 }, [edit], told)).toBe(false)
    expect(racing({ url, sent: 21, at: 24 }, [], told)).toBe(false)
  })

  it('is judged by the messages of its own ticket and of the new revision', () => {
    const other = url.replace('t1', 't2')
    expect(racing({ url: other, sent: 15, at: 18 }, [edit], told)).toBe(false)
    // A newer revision tells the older edit too: the messages need not name each.
    const newer = [{ ticket: 't1', revision: 4, at: 25 }]
    expect(racing({ url, sent: 26, at: 28 }, [edit], newer)).toBe(false)
  })

  it('raced an edit that is under way, and a deletion until its answer', () => {
    const under = { ...edit, answered: Infinity, revision: null }
    expect(racing({ url, sent: 15, at: 18 }, [under], told)).toBe(true)
    const deleted = { ...edit, revision: null }
    expect(racing({ url, sent: 15, at: 25 }, [deleted], told)).toBe(true)
    expect(racing({ url, sent: 21, at: 25 }, [deleted], told)).toBe(false)
  })
})

describe('the ticket of a message', () => {
  it('is read from the bytes that the page receives', () => {
    const message = create(ServerMessageSchema, {
      id: 7,
      snapshot: true,
      body: {
        case: 'ticket',
        value: { id: '1100c89eb703', underlying: 'SPX', revision: 300, leg: [{ quantity: -1 }] },
      },
    })
    expect(ticketOf(toBinary(ServerMessageSchema, message))).toEqual({
      ticket: '1100c89eb703',
      revision: 300,
    })
  })

  it('is none in a message of another topic', () => {
    const heartbeat = create(ServerMessageSchema, { id: 1, body: { case: 'heartbeat', value: {} } })
    const selection = create(ServerMessageSchema, {
      id: 1,
      body: { case: 'selection', value: { symbol: 'SPX', ticket: 't1' } },
    })
    for (const message of [heartbeat, selection]) {
      expect(ticketOf(toBinary(ServerMessageSchema, message))).toBeNull()
      expect(ticketOfJson(toJsonString(ServerMessageSchema, message))).toBeNull()
    }
  })

  // WP-1.8R, session 3 (the review of 2026-12-23): a page on the JSON wire was never told for the rule.
  it('is read from the text that a page on the JSON wire receives', () => {
    const message = create(ServerMessageSchema, {
      id: 7,
      snapshot: true,
      body: {
        case: 'ticket',
        value: { id: '1100c89eb703', underlying: 'SPX', revision: 300, leg: [{ quantity: -1 }] },
      },
    })
    expect(ticketOfJson(toJsonString(ServerMessageSchema, message))).toEqual({
      ticket: '1100c89eb703',
      revision: 300,
    })
    expect(ticketOfJson('not a message')).toBeNull()
    expect(ticketOfJson('null')).toBeNull()
  })

  it('on the JSON wire a refusal is an error once the page was told there', () => {
    const text = toJsonString(
      ServerMessageSchema,
      create(ServerMessageSchema, {
        id: 7,
        body: { case: 'ticket', value: { id: 't1', underlying: 'SPX', revision: 3 } },
      }),
    )
    const heard = ticketOfJson(text)
    expect(heard).not.toBeNull()
    const told: Told[] = [{ ...heard!, at: 30 }]
    expect(racing({ url, sent: 21, at: 24 }, [edit], told)).toBe(true)
    expect(racing({ url, sent: 31, at: 33 }, [edit], told)).toBe(false)
    // Without it, as the tests' tool had it: every later refusal was taken for a race.
    expect(racing({ url, sent: 31, at: 33 }, [edit], [])).toBe(true)
  })
})
