// The working ticket and its edits (WB-04; decided 2026-12-04, item 19): which ticket, one edit at
// a time, and what each answer of the routes leads to. Against routes made by hand.
import { create } from '@bufbuild/protobuf'
import { describe, expect, it } from 'vitest'
import { TicketBasis, TicketRight, TicketSchema } from '../../gen/s3t/wire/v1/ticket_pb'
import { CallFailed, type TicketBody, type TicketLeg, type TicketRecord } from '../api'
import { type Contract, step } from './step'
import { type Calls, heldOf, Working } from './working'

const CALL: Contract = { expiration: 'SPXW:2026-12-18', strike: 6000, right: 'call' }
const PUT: Contract = { expiration: 'SPXW:2026-12-18', strike: 6000, right: 'put' }
const buy = (contract: Contract) => (legs: readonly TicketLeg[]) => step(legs, contract, 1)
const sell = (contract: Contract) => (legs: readonly TicketLeg[]) => step(legs, contract, -1)

/** The backend's tickets, in memory, with the routes' answers. */
class Backend implements Calls {
  tickets = new Map<string, TicketRecord>()
  selected: string | null = null
  log: string[] = []
  /** Answers to give in place of the next calls, by the name of the call. */
  fail = new Map<string, CallFailed[]>()
  /** Called before a `replace` is answered: an edit from elsewhere. */
  before: (() => void) | null = null
  private made = 0

  private refuse(name: string): void {
    const next = this.fail.get(name)?.shift()
    if (next !== undefined) throw next
  }

  put(id: string, legs: TicketLeg[], revision = 1): TicketRecord {
    const record: TicketRecord = {
      id,
      underlying: 'SPX',
      revision,
      body: { legs, basis: 'cost', name: 'kept', limit: 1.25 },
      created_at: '2026-12-05T15:00:00Z',
      updated_at: '2026-12-05T15:00:00Z',
    }
    this.tickets.set(id, record)
    return record
  }

  async create(underlying: string, body: TicketBody): Promise<TicketRecord> {
    this.log.push(`create ${underlying}`)
    this.refuse('create')
    this.made += 1
    const record = this.put(`t${this.made}`, body.legs ?? [])
    record.underlying = underlying
    record.body = body
    return structuredClone(record)
  }

  async read(id: string): Promise<TicketRecord> {
    this.log.push(`read ${id}`)
    this.refuse('read')
    const record = this.tickets.get(id)
    if (record === undefined) throw new CallFailed(404, 'ticket', 'no such ticket')
    return structuredClone(record)
  }

  async replace(id: string, revision: number, body: TicketBody): Promise<TicketRecord> {
    this.log.push(`replace ${id} at ${revision}`)
    this.before?.()
    this.refuse('replace')
    const record = this.tickets.get(id)
    if (record === undefined) throw new CallFailed(404, 'ticket', 'no such ticket')
    if (record.revision !== revision) throw new CallFailed(409, 'conflict', 'an older revision')
    record.revision += 1
    record.body = body
    return structuredClone(record)
  }

  async select(selection: { ticket?: string | null }) {
    this.log.push(`select ${selection.ticket}`)
    this.selected = selection.ticket ?? null
    return { symbol: 'SPX', ticket: this.selected }
  }
}

function setUp(underlying = 'SPX') {
  const backend = new Backend()
  let changes = 0
  const working = new Working(underlying, backend, () => (changes += 1))
  return { backend, working, changes: () => changes }
}

const legsOf = (working: Working) => working.record?.body.legs ?? []

describe('which ticket', () => {
  it('is the one of the selection when its underlying is the symbol of the workbench', () => {
    const { working } = setUp()
    working.follow({ symbol: 'SPX', ticket: 'a' })
    expect(working.id).toBe('a')
    working.follow({ symbol: 'SPY', ticket: 'b' })
    expect(working.id).toBeNull()
    working.follow({ symbol: 'SPX', ticket: '' })
    expect(working.id).toBeNull()
    working.follow(null)
    expect(working.id).toBeNull()
  })

  it('takes the record that its topic tells, and not one of another ticket or an older one', () => {
    const { working } = setUp()
    working.follow({ symbol: 'SPX', ticket: 'a' })
    const message = (id: string, revision: number, quantity: number) =>
      create(TicketSchema, {
        id,
        underlying: 'SPX',
        revision,
        basis: TicketBasis.NOW,
        limit: 2.5,
        leg: [
          { quantity, expiration: CALL.expiration, strike: 6000, right: TicketRight.CALL },
          { quantity: 100, stock: true, held: true, cost: 590.25 },
        ],
      })
    working.told(message('b', 9, 5))
    expect(working.record).toBeNull()
    working.told(message('a', 3, 1))
    expect(working.record).toEqual({
      id: 'a',
      underlying: 'SPX',
      revision: 3,
      body: {
        legs: [
          { ...CALL, quantity: 1, held: false, cost: null },
          { quantity: 100, held: true, cost: 590.25 },
        ],
        name: null,
        limit: 2.5,
        basis: 'now',
      },
    })
    working.told(message('a', 2, 7))
    expect(working.record?.revision).toBe(3)
    working.follow({ symbol: 'SPX', ticket: 'b' })
    expect(working.record).toBeNull()
  })

  it('reads a message of the topic as the routes would say it', () => {
    const ticket = create(TicketSchema, { id: 'a', underlying: 'SPX', revision: 1, name: 'mine' })
    expect(heldOf(ticket).body).toEqual({ legs: [], name: 'mine', limit: null, basis: 'cost' })
  })
})

describe('the first click', () => {
  it('makes a ticket with its leg and selects it', async () => {
    const { backend, working } = setUp()
    await working.edit(sell(CALL))
    expect(backend.log).toEqual(['create SPX', 'select t1'])
    expect(working.id).toBe('t1')
    expect(legsOf(working)).toEqual([{ ...CALL, quantity: -1, held: false }])
    expect(working.said).toBeNull()
    expect(working.pending).toBe(0)
  })

  it('makes none where the selection has a ticket of another underlying', async () => {
    const { backend, working } = setUp('SPY')
    backend.put('a', [])
    working.follow({ symbol: 'SPX', ticket: 'a' })
    await working.edit(buy(CALL))
    expect(backend.log).toEqual(['create SPY', 'select t1'])
  })

  it('reads the ticket of the selection when its topic has not told it yet', async () => {
    const { backend, working } = setUp()
    backend.put('a', [{ ...PUT, quantity: 2, held: false }], 4)
    working.follow({ symbol: 'SPX', ticket: 'a' })
    await working.edit(buy(CALL))
    expect(backend.log).toEqual(['read a', 'replace a at 4'])
    expect(legsOf(working)).toHaveLength(2)
    expect(working.record?.revision).toBe(5)
  })
})

describe('an edit', () => {
  it('keeps the name, the limit and the basis of the ticket', async () => {
    const { backend, working } = setUp()
    backend.put('a', [])
    working.follow({ symbol: 'SPX', ticket: 'a' })
    await working.edit(buy(CALL))
    expect(backend.tickets.get('a')?.body).toEqual({
      legs: [{ ...CALL, quantity: 1, held: false }],
      basis: 'cost',
      name: 'kept',
      limit: 1.25,
    })
  })

  it('waits for the one before it, and is made from the record that one left', async () => {
    const { backend, working } = setUp()
    const all = [working.edit(buy(CALL)), working.edit(buy(CALL)), working.edit(sell(PUT))]
    expect(working.pending).toBe(3)
    await Promise.all(all)
    expect(backend.log).toEqual(['create SPX', 'select t1', 'replace t1 at 1', 'replace t1 at 2'])
    expect(legsOf(working)).toEqual([
      { ...CALL, quantity: 2, held: false },
      { ...PUT, quantity: -1, held: false },
    ])
    expect(working.pending).toBe(0)
  })

  it('that empties the ticket leaves an empty ticket', async () => {
    const { backend, working } = setUp()
    await working.edit(buy(CALL))
    await working.edit(sell(CALL))
    expect(legsOf(working)).toEqual([])
    expect(backend.tickets.get('t1')?.body.legs).toEqual([])
    expect(working.id).toBe('t1')
  })
})

describe('an older revision (409)', () => {
  it('is answered by the newest ticket and the same step once more', async () => {
    const { backend, working } = setUp()
    await working.edit(buy(CALL))
    // Another window sells two puts.
    const there = backend.tickets.get('t1')!
    there.revision = 7
    there.body = {
      ...there.body,
      legs: [...(there.body.legs ?? []), { ...PUT, quantity: -2, held: false }],
    }
    backend.log = []
    await working.edit(buy(CALL))
    expect(backend.log).toEqual(['replace t1 at 1', 'read t1', 'replace t1 at 7'])
    expect(legsOf(working)).toEqual([
      { ...CALL, quantity: 2, held: false },
      { ...PUT, quantity: -2, held: false },
    ])
    expect(working.said).toBeNull()
  })

  it('twice in a row is a word to the user, with the newest ticket shown', async () => {
    const { backend, working } = setUp()
    await working.edit(buy(CALL))
    backend.before = () => (backend.tickets.get('t1')!.revision += 1)
    await working.edit(buy(CALL))
    expect(working.said).toMatch(/changed elsewhere/)
    expect(legsOf(working)).toEqual([{ ...CALL, quantity: 1, held: false }])
    // The next edit that succeeds takes the word away.
    backend.before = null
    await working.edit(buy(CALL))
    expect(working.said).toBeNull()
    expect(legsOf(working)).toEqual([{ ...CALL, quantity: 2, held: false }])
  })
})

describe('a ticket that is gone (404)', () => {
  it('is made anew with the leg of the click alone, and selected', async () => {
    const { backend, working } = setUp()
    await working.edit(buy(CALL))
    await working.edit(buy(CALL))
    backend.tickets.delete('t1')
    backend.log = []
    await working.edit(sell(PUT))
    expect(backend.log).toEqual(['replace t1 at 2', 'create SPX', 'select t2'])
    expect(working.id).toBe('t2')
    expect(legsOf(working)).toEqual([{ ...PUT, quantity: -1, held: false }])
    expect(working.said).toBeNull()
  })

  it('is not made anew by a step that leaves nothing', async () => {
    const { backend, working } = setUp()
    await working.edit(buy(CALL))
    backend.tickets.delete('t1')
    backend.log = []
    await working.edit((legs) => legs.filter(() => false))
    expect(backend.log).toEqual(['replace t1 at 1'])
    expect(working.record).toBeNull()
  })

  it('is made anew when it went between the 409 and the read', async () => {
    const { backend, working } = setUp()
    await working.edit(buy(CALL))
    backend.fail.set('replace', [new CallFailed(409, 'conflict', 'an older revision')])
    backend.fail.set('read', [new CallFailed(404, 'ticket', 'no such ticket')])
    await working.edit(buy(PUT))
    expect(working.id).toBe('t2')
    expect(legsOf(working)).toEqual([{ ...PUT, quantity: 1, held: false }])
  })
})

describe('an answer that the page cannot mend', () => {
  it.each([
    [422, 'invalid', 'two legs of one contract: add their quantities'],
    [503, 'not_valued', "the broker's data is not there"],
    [0, 'unreachable', 'the backend does not answer'],
  ])('%i is a word to the user, and the ticket stays as it was', async (status, code, text) => {
    const { backend, working } = setUp()
    await working.edit(buy(CALL))
    backend.fail.set('replace', [new CallFailed(status, code, text)])
    backend.log = []
    await working.edit(buy(CALL))
    expect(backend.log).toEqual(['replace t1 at 1'])
    expect(working.said).toBe(`The ticket was not changed: ${text}`)
    expect(legsOf(working)).toEqual([{ ...CALL, quantity: 1, held: false }])
    working.hush()
    expect(working.said).toBeNull()
  })

  it('of the first click makes no ticket', async () => {
    const { backend, working } = setUp()
    backend.fail.set('create', [new CallFailed(503, 'not_valued', 'no data')])
    await working.edit(buy(CALL))
    expect(working.record).toBeNull()
    expect(working.id).toBeNull()
    expect(working.said).toBe('The ticket was not changed: no data')
  })
})

describe('a ticket that is closed', () => {
  it('makes no edit that still waited', async () => {
    const { backend, working } = setUp()
    const first = working.edit(buy(CALL))
    const second = working.edit(buy(CALL))
    working.close()
    await Promise.all([first, second])
    expect(backend.log).toEqual([])
  })
})
