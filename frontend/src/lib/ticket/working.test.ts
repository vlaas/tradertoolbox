// The working ticket and its jobs (WB-04; decided 2026-12-04, item 19, and 2026-12-05): which
// ticket, one job at a time, what each answer of the routes leads to, and that every answer is
// looked at again when it comes. Against routes made by hand.
import { create } from '@bufbuild/protobuf'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { TicketBasis, TicketRight, TicketSchema } from '../../gen/s3t/wire/v1/ticket_pb'
import {
  type BelowQuery,
  type BelowRecord,
  CallFailed,
  type GridQuery,
  type GridRecord,
  type SavedRecord,
  type TicketBody,
  type TicketLeg,
  type TicketRecord,
} from '../api'
import { type Contract, step, without } from './step'
import {
  type Calls,
  copied,
  emptied,
  heldOf,
  NAME_MS,
  onLegs,
  SELECTION_MS,
  Working,
} from './working'

const CALL: Contract = { expiration: 'SPXW:2026-12-18', strike: 6000, right: 'call' }
const PUT: Contract = { expiration: 'SPXW:2026-12-18', strike: 6000, right: 'put' }
const buy = (contract: Contract) => onLegs((legs) => step(legs, contract, 1))
const sell = (contract: Contract) => onLegs((legs) => step(legs, contract, -1))
/** The generated name of every ticket without a name of its own. */
const GENERATED = 'Long call SPX 18 Dec'
/** A selection that names nothing: the topic has spoken, and no ticket is selected. */
const NOTHING = { symbol: '', ticket: '' }

interface Gate {
  /** The call has come and waits. */
  reached: Promise<void>
  open(): void
}

/** A call that reads ends when the store leaves its ticket, as `lib/api.ts` has it. */
function ended(signal: AbortSignal | undefined): Promise<never> {
  return new Promise((_, reject) =>
    signal?.addEventListener('abort', () =>
      reject(new CallFailed(0, 'ended', 'the page has left what it asked about')),
    ),
  )
}

/** The backend's tickets, in memory, with the routes' answers. */
class Backend implements Calls {
  tickets = new Map<string, TicketRecord>()
  saved: string[] = []
  selected: string | null = null
  log: string[] = []
  /** Answers to give in place of the next calls, by the name of the call. */
  fail = new Map<string, CallFailed[]>()
  /** Called before a `replace` is answered: an edit from elsewhere. */
  before: (() => void) | null = null
  private made = 0
  private clock = 0
  private readonly gates = new Map<string, { at: number; wait: Promise<void>; come: () => void }>()
  private readonly calls = new Map<string, number>()

  /** The `nth` call of a name is held when it comes, until the gate is opened. */
  hold(name: string, nth = 1): Gate {
    let open: () => void = () => {}
    let come: () => void = () => {}
    const wait = new Promise<void>((resolve) => (open = resolve))
    const reached = new Promise<void>((resolve) => (come = resolve))
    this.gates.set(name, { at: nth, wait, come })
    return { reached, open }
  }

  /** Every call comes through here: it is logged, held where a gate says so, and refused where
   * a failure waits for it. */
  private async came(name: string, line: string, signal?: AbortSignal): Promise<void> {
    this.log.push(line)
    const count = (this.calls.get(name) ?? 0) + 1
    this.calls.set(name, count)
    const gate = this.gates.get(name)
    if (gate !== undefined && gate.at === count) {
      gate.come()
      await Promise.race([gate.wait, ended(signal)])
    }
    const next = this.fail.get(name)?.shift()
    if (next !== undefined) throw next
  }

  put(id: string, legs: TicketLeg[], revision = 1, underlying = 'SPX'): TicketRecord {
    this.clock += 1
    const record: TicketRecord = {
      id,
      underlying,
      revision,
      body: { legs, basis: 'cost', name: 'kept', limit: 1.25 },
      created_at: '2026-12-05T15:00:00Z',
      updated_at: `2026-12-05T15:00:${String(this.clock).padStart(2, '0')}Z`,
    }
    this.tickets.set(id, record)
    return record
  }

  private have(id: string): TicketRecord {
    const record = this.tickets.get(id)
    if (record === undefined) throw new CallFailed(404, 'ticket', 'no such ticket')
    return record
  }

  async create(underlying: string, body: TicketBody): Promise<TicketRecord> {
    await this.came('create', `create ${underlying}`)
    this.made += 1
    const record = this.put(`t${this.made}`, body.legs ?? [], 1, underlying)
    record.body = body
    return structuredClone(record)
  }

  async read(id: string, signal?: AbortSignal): Promise<TicketRecord> {
    await this.came('read', `read ${id}`, signal)
    return structuredClone(this.have(id))
  }

  async replace(id: string, revision: number, body: TicketBody): Promise<TicketRecord> {
    await this.came('replace', `replace ${id} at ${revision}`)
    this.before?.()
    const record = this.have(id)
    if (record.revision !== revision) throw new CallFailed(409, 'conflict', 'an older revision')
    record.revision += 1
    record.body = body
    return structuredClone(record)
  }

  async list(underlying: string, signal?: AbortSignal): Promise<TicketRecord[]> {
    await this.came('list', `list ${underlying}`, signal)
    return [...this.tickets.values()]
      .filter((record) => record.underlying === underlying)
      .sort((a, b) => b.updated_at.localeCompare(a.updated_at))
      .map((record) => structuredClone(record))
  }

  async remove(id: string): Promise<void> {
    await this.came('remove', `remove ${id}`)
    this.have(id)
    this.tickets.delete(id)
    if (this.selected === id) this.selected = null
  }

  async save(id: string): Promise<SavedRecord> {
    await this.came('save', `save ${id}`)
    const record = this.have(id)
    this.saved.push(id)
    const name = record.body.name ?? GENERATED
    // A copy of the same name is replaced and keeps its id, as the backend has it.
    const same = [...this.copies.values()].find((copy) => copy.name === name)
    const copy = {
      id: same?.id ?? `s${this.saved.length}`,
      name,
      underlying: record.underlying,
      body: structuredClone(record.body),
    } as SavedRecord
    this.copies.set(copy.id, copy)
    return copy
  }

  /** The saved copies, by their id. */
  copies = new Map<string, SavedRecord>()

  async savedList(underlying: string, signal?: AbortSignal): Promise<SavedRecord[]> {
    await this.came('savedList', `saved ${underlying}`, signal)
    return [...this.copies.values()].filter((copy) => copy.underlying === underlying)
  }

  async savedDelete(id: string): Promise<void> {
    await this.came('savedDelete', `forget ${id}`)
    if (!this.copies.delete(id)) throw new CallFailed(404, 'ticket', 'no such saved ticket')
  }

  async load(id: string, revision: number, saved: string): Promise<TicketRecord> {
    await this.came('load', `load ${saved} into ${id} at ${revision}`)
    const record = this.have(id)
    if (record.revision !== revision) throw new CallFailed(409, 'conflict', 'an older revision')
    record.revision += 1
    record.body = {
      legs: [{ ...PUT, quantity: 3, held: false, out: false }],
      basis: 'cost',
      name: saved,
    }
    return structuredClone(record)
  }

  async select(selection: { ticket?: string | null }) {
    await this.came('select', `select ${selection.ticket}`)
    this.selected = selection.ticket ?? null
    return { symbol: 'SPX', ticket: this.selected }
  }

  async grid(id: string, query: GridQuery, signal?: AbortSignal): Promise<GridRecord> {
    const revision = this.tickets.get(id)?.revision
    await this.came('grid', `grid ${id} at ${revision} from ${query.low}`, signal)
    this.have(id)
    return {
      at: '2026-12-05T15:00:00Z',
      spot: 6000,
      horizon: CALL.expiration,
      prices: [query.low, query.high],
      instants: ['2026-12-05T15:00:00Z'],
      values: [[-1, 1]],
      estimated: false,
    }
  }

  async below(id: string, query: BelowQuery, signal?: AbortSignal): Promise<BelowRecord> {
    await this.came('below', `below ${id} shown ${query.shown}`, signal)
    this.have(id)
    return {
      model: query.model,
      version: '1',
      at: '2026-12-05T15:00:00Z',
      spot: 6000,
      expiration: CALL.expiration,
      prices: [query.low, query.high],
      columns: [],
    }
  }
}

/** Until every job that waits has run. */
async function settled(): Promise<void> {
  for (let i = 0; i < 50; i++) await Promise.resolve()
}

/** `spoken`: the selection has said that it names nothing, and the symbol's ticket was looked
 * for. Most tests begin there. */
async function setUp(underlying = 'SPX', spoken = true, linked = true) {
  const backend = new Backend()
  let changes = 0
  const mode = { linked }
  const working = new Working(
    underlying,
    backend,
    () => (changes += 1),
    () => mode.linked,
  )
  if (spoken) {
    working.follow(NOTHING)
    await settled()
    backend.log = []
  }
  /** The window is linked, or unlinked, from now on. */
  const link = (to: boolean) => (mode.linked = to)
  return { backend, working, changes: () => changes, link }
}

const legsOf = (working: Working) => working.record?.body.legs ?? []

/** What is said of an edit whose ticket is no longer the one shown (decided 2026-12-20). */
const NOT_MADE =
  'Another ticket has taken the place of the one shown: a change that still waited was not made.'

describe('which ticket', () => {
  it('is the one of the selection when its underlying is the symbol of the workbench', async () => {
    const { backend, working } = await setUp('SPX', false)
    working.follow({ symbol: 'SPX', ticket: 'a' })
    expect(working.id).toBe('a')
    await settled()
    expect(backend.log).toEqual([]) // nothing is looked for: the selection says it
  })

  it('is the newest working ticket of the symbol where the selection names none of it', async () => {
    // Decided 2026-12-05: a symbol keeps its working ticket. Before, a ticket of a symbol that
    // was left was reached by no path, and the next click made another.
    const { backend, working } = await setUp('SPX', false)
    backend.put('old', [{ ...PUT, quantity: 1, held: false, out: false }])
    backend.put('other', [], 1, 'SPY')
    backend.put('new', [{ ...CALL, quantity: -2, held: false, out: false }], 3)
    working.follow({ symbol: 'SPY', ticket: 'other' })
    expect(working.id).toBeNull()
    await settled()
    expect(working.id).toBe('new')
    expect(working.record?.revision).toBe(3)
    expect(legsOf(working)).toEqual([{ ...CALL, quantity: -2, held: false, out: false }])
    // Opening a symbol writes no selection.
    expect(backend.log).toEqual(['list SPX'])
    expect(working.pending).toBe(0)
  })

  it('is none where the symbol has no working ticket', async () => {
    const { backend, working } = await setUp('SPX', false)
    backend.put('other', [], 1, 'SPY')
    working.follow(NOTHING)
    await settled()
    expect(working.id).toBeNull()
    expect(working.record).toBeNull()
  })

  it("stays the symbol's own when the selection moves to another symbol", async () => {
    const { backend, working } = await setUp('SPX', false)
    backend.put('a', [{ ...CALL, quantity: 1, held: false, out: false }])
    backend.put('b', [], 1, 'SPY')
    working.follow({ symbol: 'SPX', ticket: 'a' })
    working.follow({ symbol: 'SPY', ticket: 'b' })
    expect(working.id).toBe('a') // until it is looked for
    await settled()
    expect(backend.log).toEqual(['list SPX'])
    expect(working.id).toBe('a')
    expect(legsOf(working)).toHaveLength(1)
  })

  it('is the one that the address named, also when the symbol has a newer one', async () => {
    // Decided 2026-12-20 (WP-1.8, part 3): `ticket=ID` in an unlinked window selects nothing, so the
    // next word of the selection looked for the symbol's newest and put it in the place of this one.
    const { backend, working } = await setUp('SPX', false, false)
    backend.put('old', [{ ...PUT, quantity: 1, held: false, out: false }])
    backend.put('new', [{ ...CALL, quantity: -2, held: false, out: false }])
    working.open('old')
    expect(working.id).toBe('old')
    working.follow({ symbol: 'AAPL', ticket: 'x' })
    await settled()
    expect(working.id).toBe('old')
    expect(legsOf(working)).toEqual([{ ...PUT, quantity: 1, held: false, out: false }])
    expect(working.place).toBe(0)
    // Nor a ticket of the symbol that is selected elsewhere (turned round 2026-12-21, WP-1.8, part
    // 3b, decision 1: until then an unlinked window followed it).
    working.follow({ symbol: 'SPX', ticket: 'new' })
    await settled()
    expect(working.id).toBe('old')
    expect(working.place).toBe(0)
  })

  it('is looked for once, however often the selection speaks meanwhile', async () => {
    const { backend, working } = await setUp('SPX', false)
    working.follow(NOTHING)
    working.follow({ symbol: 'SPY', ticket: 'b' })
    working.follow(null)
    await settled()
    expect(backend.log).toEqual(['list SPX'])
  })

  it('takes the record that its topic tells, and not one of another ticket or an older one', async () => {
    const { working } = await setUp('SPX', false)
    working.follow({ symbol: 'SPX', ticket: 'a' })
    const message = (id: string, revision: number, quantity: number) =>
      create(TicketSchema, {
        id,
        underlying: 'SPX',
        revision,
        basis: TicketBasis.NOW,
        limit: 2.5,
        leg: [
          {
            quantity,
            expiration: CALL.expiration,
            strike: CALL.strike,
            right: TicketRight.CALL,
            held: true,
            cost: 1.5,
          },
          { quantity: 100, stock: true },
        ],
      })
    working.told(message('a', 2, -1))
    expect(working.record?.revision).toBe(2)
    expect(working.record?.body).toEqual({
      legs: [
        { ...CALL, quantity: -1, held: true, cost: 1.5, out: false },
        { quantity: 100, held: false, cost: null, out: false },
      ],
      name: null,
      limit: 2.5,
      basis: 'now',
    })
    working.told(message('b', 9, 5))
    working.told(message('a', 1, 7))
    expect(working.record?.revision).toBe(2)
    working.told(message('a', 3, -4))
    expect(legsOf(working)[0].quantity).toBe(-4)
    // Another ticket is followed: the record of the first is no longer the working ticket's.
    working.follow({ symbol: 'SPX', ticket: 'b' })
    expect(working.record).toBeNull()
  })

  it('reads a message of the topic as the routes would say it', () => {
    const ticket = create(TicketSchema, { id: 'a', underlying: 'SPX', revision: 1, name: 'mine' })
    expect(heldOf(ticket).body).toEqual({ legs: [], name: 'mine', limit: null, basis: 'cost' })
  })

  it('keeps a leg at zero and a leg left out in the record that the topic tells', () => {
    // The record is made again from every message (`told`), and the next edit sends it whole:
    // a leg that the mapping lost, or took back in, would be gone or counted at the next click
    // (WP-1.6Z, 2026-12-09).
    const ticket = create(TicketSchema, {
      id: 'a',
      underlying: 'SPX',
      revision: 4,
      leg: [
        { quantity: 0, expiration: CALL.expiration, strike: CALL.strike, right: TicketRight.CALL },
        {
          quantity: -2,
          expiration: PUT.expiration,
          strike: PUT.strike,
          right: TicketRight.PUT,
          out: true,
        },
        { quantity: 0, stock: true, held: true, cost: 98.4, out: true },
        { quantity: 100, stock: true },
      ],
    })
    expect(heldOf(ticket).body.legs).toEqual([
      { ...CALL, quantity: 0, held: false, cost: null, out: false },
      { ...PUT, quantity: -2, held: false, cost: null, out: true },
      { quantity: 0, held: true, cost: 98.4, out: true },
      { quantity: 100, held: false, cost: null, out: false },
    ])
  })
})

// Since WP-1.8, part 3, the list of the symbol is looked at once more before its first ticket is made:
// another window may have made one, and an unlinked one tells nobody (decided 2026-12-20). So `list SPX`
// stands before every `create SPX` of these tests that came after an earlier look.
describe('the first click', () => {
  it('makes a ticket with its leg and selects it', async () => {
    const { backend, working } = await setUp()
    await working.edit(sell(CALL))
    expect(backend.log).toEqual(['list SPX', 'create SPX', 'select t1'])
    expect(working.id).toBe('t1')
    expect(legsOf(working)).toEqual([{ ...CALL, quantity: -1, held: false, out: false }])
    expect(working.said).toBeNull()
    expect(working.pending).toBe(0)
  })

  it("adds to the symbol's own ticket where the selection has one of another underlying", async () => {
    const { backend, working } = await setUp('SPY', false)
    backend.put('a', [])
    backend.put('mine', [{ ...PUT, quantity: 1, held: false, out: false }], 2, 'SPY')
    working.follow({ symbol: 'SPX', ticket: 'a' })
    await working.edit(buy(CALL))
    // No second ticket of the symbol, and the first edit selects the one it has.
    expect(backend.log).toEqual(['list SPY', 'replace mine at 2', 'select mine'])
    expect(legsOf(working)).toHaveLength(2)
  })

  it('reads the ticket of the selection when its topic has not told it yet', async () => {
    const { backend, working } = await setUp('SPX', false)
    backend.put('a', [{ ...PUT, quantity: 2, held: false, out: false }], 4)
    working.follow({ symbol: 'SPX', ticket: 'a' })
    await working.edit(buy(CALL))
    expect(backend.log).toEqual(['read a', 'replace a at 4'])
    expect(legsOf(working)).toHaveLength(2)
    expect(working.record?.revision).toBe(5)
  })

  it('selects once: the next edit finds the selection on its ticket', async () => {
    const { backend, working } = await setUp()
    await working.edit(buy(CALL))
    await working.edit(buy(CALL))
    expect(backend.log).toEqual(['list SPX', 'create SPX', 'select t1', 'replace t1 at 1'])
  })

  it('a selection that failed is a word of its own, and the next edit makes it', async () => {
    const { backend, working } = await setUp()
    backend.fail.set('select', [new CallFailed(0, 'unreachable', 'the backend does not answer')])
    await working.edit(buy(CALL))
    expect(working.id).toBe('t1')
    expect(legsOf(working)).toHaveLength(1)
    expect(working.said).toBe(
      'The ticket was changed, but it is not the selected one: the backend does not answer',
    )
    backend.log = []
    await working.edit(buy(CALL))
    expect(backend.log).toEqual(['replace t1 at 1', 'select t1'])
    expect(working.said).toBeNull()
  })
})

describe('an edit before the page knows its ticket', () => {
  beforeEach(() => vi.useFakeTimers())
  afterEach(() => vi.useRealTimers())

  it('waits until the selection was told, and is then made on the ticket it names', async () => {
    // A click in the first moment of a page made a ticket beside the one of the selection.
    const { backend, working } = await setUp('SPX', false)
    backend.put('a', [], 1)
    const edit = working.edit(buy(CALL))
    await vi.advanceTimersByTimeAsync(SELECTION_MS / 2)
    expect(backend.log).toEqual([])
    expect(working.pending).toBe(1)
    working.follow({ symbol: 'SPX', ticket: 'a' })
    await edit
    expect(backend.log).toEqual(['read a', 'replace a at 1'])
  })

  it('says so when the selection is not told in 10 s, and makes nothing', async () => {
    const { backend, working } = await setUp('SPX', false)
    const edit = working.edit(buy(CALL))
    await vi.advanceTimersByTimeAsync(SELECTION_MS)
    await edit
    expect(backend.log).toEqual([])
    expect(working.said).toBe(
      'The ticket was not changed: the backend has not said which ticket is selected',
    )
    expect(working.pending).toBe(0)
  })

  it("makes no ticket while the symbol's own could not be looked for", async () => {
    const { backend, working } = await setUp('SPX', false)
    const down = () => new CallFailed(0, 'unreachable', 'the backend does not answer')
    backend.fail.set('list', [down(), down()])
    working.follow(NOTHING)
    await vi.advanceTimersByTimeAsync(0)
    // The look of the page itself failed, and says nothing: the person did nothing.
    expect(working.said).toBeNull()
    await working.edit(buy(CALL))
    expect(backend.log).toEqual(['list SPX', 'list SPX'])
    expect(working.said).toBe('The ticket was not changed: the backend does not answer')
    // The next edit looks again, and is made.
    await working.edit(buy(CALL))
    expect(backend.log.slice(2)).toEqual(['list SPX', 'create SPX', 'select t1'])
  })
})

describe('an edit', () => {
  it('keeps the name, the limit and the basis of the ticket', async () => {
    const { backend, working } = await setUp('SPX', false)
    backend.put('a', [])
    working.follow({ symbol: 'SPX', ticket: 'a' })
    await working.edit(buy(CALL))
    expect(backend.tickets.get('a')?.body).toEqual({
      legs: [{ ...CALL, quantity: 1, held: false, out: false }],
      basis: 'cost',
      name: 'kept',
      limit: 1.25,
    })
  })

  it('is a function of the body: the limit, the name and the basis go the same way', async () => {
    // For the panel of WP-1.6 (the review of 2026-12-05: an edit was a function of the legs).
    const { backend, working } = await setUp('SPX', false)
    backend.put('a', [{ ...CALL, quantity: 1, held: false, out: false }])
    working.follow({ symbol: 'SPX', ticket: 'a' })
    await Promise.all([
      working.edit((body) => ({ ...body, limit: 2.5 })),
      working.edit((body) => ({ ...body, name: null })),
      working.edit((body) => ({ ...body, basis: 'now' })),
      working.edit(sell(PUT)),
    ])
    expect(backend.tickets.get('a')?.body).toEqual({
      legs: [
        { ...CALL, quantity: 1, held: false, out: false },
        { ...PUT, quantity: -1, held: false, out: false },
      ],
      basis: 'now',
      name: null,
      limit: 2.5,
    })
    expect(backend.log.filter((line) => line.startsWith('replace'))).toHaveLength(4)
  })

  it('of the body alone makes no ticket where there is none', async () => {
    const { backend, working } = await setUp()
    await working.edit((body) => ({ ...body, limit: 2.5 }))
    expect(backend.log).toEqual(['list SPX'])
    expect(working.id).toBeNull()
    expect(working.said).toBeNull()
  })

  it('waits for the one before it, and is made from the record that one left', async () => {
    const { backend, working } = await setUp()
    const all = [working.edit(buy(CALL)), working.edit(buy(CALL)), working.edit(sell(PUT))]
    expect(working.pending).toBe(3)
    await Promise.all(all)
    expect(backend.log).toEqual([
      'list SPX',
      'create SPX',
      'select t1',
      'replace t1 at 1',
      'replace t1 at 2',
    ])
    expect(legsOf(working)).toEqual([
      { ...CALL, quantity: 2, held: false, out: false },
      { ...PUT, quantity: -1, held: false, out: false },
    ])
    expect(working.pending).toBe(0)
  })

  it('that steps a leg to zero keeps the leg, and its removal leaves an empty ticket', async () => {
    const { backend, working } = await setUp()
    await working.edit(buy(CALL))
    await working.edit(sell(CALL))
    // Until WP-1.6Z a leg at zero was no leg of a record, and the step removed it.
    const zero = [{ ...CALL, quantity: 0, held: false, out: false }]
    expect(legsOf(working)).toEqual(zero)
    expect(backend.tickets.get('t1')?.body.legs).toEqual(zero)
    await working.edit(onLegs((legs) => without(legs, CALL)))
    expect(legsOf(working)).toEqual([])
    expect(backend.tickets.get('t1')?.body.legs).toEqual([])
    expect(working.id).toBe('t1')
  })
})

describe('an older revision (409)', () => {
  it('is answered by the newest ticket and the same step once more', async () => {
    const { backend, working } = await setUp()
    await working.edit(buy(CALL))
    // Another window sells two puts.
    const there = backend.tickets.get('t1')!
    there.revision = 7
    there.body = {
      ...there.body,
      legs: [...(there.body.legs ?? []), { ...PUT, quantity: -2, held: false, out: false }],
    }
    backend.log = []
    await working.edit(buy(CALL))
    expect(backend.log).toEqual(['replace t1 at 1', 'read t1', 'replace t1 at 7'])
    expect(legsOf(working)).toEqual([
      { ...CALL, quantity: 2, held: false, out: false },
      { ...PUT, quantity: -2, held: false, out: false },
    ])
    expect(working.said).toBeNull()
  })

  it('twice in a row is a word to the user, with the newest ticket shown', async () => {
    const { backend, working } = await setUp()
    await working.edit(buy(CALL))
    backend.before = () => (backend.tickets.get('t1')!.revision += 1)
    await working.edit(buy(CALL))
    expect(working.said).toMatch(/changed elsewhere/)
    expect(legsOf(working)).toEqual([{ ...CALL, quantity: 1, held: false, out: false }])
    // The next edit that succeeds takes the word away.
    backend.before = null
    await working.edit(buy(CALL))
    expect(working.said).toBeNull()
    expect(legsOf(working)).toEqual([{ ...CALL, quantity: 2, held: false, out: false }])
  })
})

// The review of 2026-12-14, reproduced 2026-12-17 with two windows: where the selection did not name
// the ticket, its legs stayed on the page for good, and the next click made one more ticket.
describe('a ticket that was deleted elsewhere (WP-1.7R, part 3b)', () => {
  const GONE = 'The ticket shown here was deleted elsewhere'
  const leg = (contract: Contract, quantity: number): TicketLeg => ({
    ...contract,
    quantity,
    held: false,
    out: false,
  })

  /** The symbol's newest ticket is followed, which the selection does not name; with an older one. */
  async function shown(older: boolean) {
    const rig = await setUp('SPX', false)
    if (older) rig.backend.put('b', [leg(PUT, 1)])
    rig.backend.put('a', [leg(CALL, 2), leg(PUT, -1)])
    rig.working.follow({ symbol: 'SPY', ticket: 'other' })
    await settled()
    expect(rig.working.id).toBe('a')
    rig.backend.tickets.delete('a')
    rig.backend.log = []
    return rig
  }

  it('goes from the page when its topic has ended, and that is said', async () => {
    const { backend, working } = await shown(false)
    working.ended('a')
    await settled()
    expect(backend.log).toEqual(['list SPX'])
    expect(working.id).toBeNull()
    expect(working.record).toBeNull()
    expect(working.said).toBe(GONE)
    expect(working.pending).toBe(0)
    // The next click starts afresh, and takes the word away.
    await working.edit(buy(CALL))
    expect(legsOf(working)).toEqual([leg(CALL, 1)])
    expect(working.said).toBeNull()
  })

  it("gives its place to the symbol's next ticket, and the next click adds to that one", async () => {
    const { backend, working } = await shown(true)
    working.ended('a')
    await settled()
    expect(working.id).toBe('b')
    expect(legsOf(working)).toEqual([leg(PUT, 1)])
    expect(working.said).toBe(`${GONE}; this is the last changed of the others`)
    await working.edit(buy(CALL))
    expect(legsOf(working)).toEqual([leg(PUT, 1), leg(CALL, 1)])
    expect(backend.tickets.size).toBe(1)
  })

  it('is said too where the selection named it: the backend then names nothing', async () => {
    const { backend, working } = await setUp('SPX', false)
    backend.put('a', [leg(CALL, 2)])
    working.follow({ symbol: 'SPX', ticket: 'a' })
    working.told(create(TicketSchema, { id: 'a', underlying: 'SPX', revision: 1 }))
    backend.tickets.delete('a')
    working.follow(NOTHING)
    await settled()
    expect(working.id).toBeNull()
    expect(working.said).toBe(GONE)
    // The end of its topic comes second, and changes nothing more.
    working.hush()
    working.ended('a')
    await settled()
    expect(working.said).toBeNull()
  })

  // Until WP-1.8, part 3, the click that waited landed on the next ticket, and the word stood after
  // it. Changed by decision 7 of 2026-12-19: an edit belongs to the ticket it was made on.
  it('a click that waited is not made on the next ticket, and that is said', async () => {
    const { backend, working } = await shown(true)
    working.ended('a')
    await working.edit(buy(CALL))
    expect(working.id).toBe('b')
    expect(legsOf(working)).toEqual([leg(PUT, 1)])
    expect(backend.log).toEqual(['list SPX'])
    expect(working.said).toBe(
      `${GONE}; this is the last changed of the others. A change that still waited was not made.`,
    )
    await working.edit(buy(CALL))
    expect(legsOf(working)).toEqual([leg(PUT, 1), leg(CALL, 1)])
    expect(working.said).toBeNull()
  })

  it('a click that waited makes no new ticket where none is left', async () => {
    const { backend, working } = await shown(false)
    working.ended('a')
    await working.edit(buy(CALL))
    expect(working.id).toBeNull()
    expect(backend.tickets.size).toBe(0)
    expect(working.said).toBe(`${GONE}. A change that still waited was not made.`)
  })

  it('a save that waited does not save the next ticket', async () => {
    const { backend, working } = await shown(true)
    working.ended('a')
    expect(await working.save()).toBeNull()
    expect(backend.saved).toEqual([])
    expect(working.said).toBe(
      `${GONE}; this is the last changed of the others. The deleted ticket was not saved.`,
    )
  })

  it('a topic that ends while its ticket is there changes nothing', async () => {
    const { backend, working } = await setUp('SPX', false)
    backend.put('a', [leg(CALL, 2)])
    working.follow({ symbol: 'SPY', ticket: 'other' })
    await settled()
    const record = working.record
    working.ended('a')
    working.ended('b')
    await settled()
    expect(working.record).toBe(record)
    expect(working.said).toBeNull()
    expect(backend.log).toEqual(['list SPX', 'list SPX'])
  })

  it('a load of a saved ticket that is gone leaves the working ticket as it is', async () => {
    const { backend, working } = await setUp('SPX', false)
    backend.put('a', [leg(CALL, 2)], 2)
    working.follow({ symbol: 'SPX', ticket: 'a' })
    const gone = () => new CallFailed(404, 'ticket', 'there is no such saved ticket')
    backend.fail.set('load', [gone(), gone()])
    await working.load('s7')
    expect(working.id).toBe('a')
    expect(legsOf(working)).toEqual([leg(CALL, 2)])
    expect(backend.tickets.size).toBe(1)
    expect(working.said).toBe('The ticket was not changed: there is no such saved ticket')
  })
})

// Decision 7 of 2026-12-19 (WP-1.8): what the person did belongs to the ticket it was done on.
describe('another ticket takes the place of the one shown', () => {
  /** `a` is shown, and its edit is under way: what comes after it waits. */
  async function busy() {
    const rig = await setUp('SPX', false)
    rig.backend.put('a', [])
    rig.backend.put('b', [])
    rig.working.follow({ symbol: 'SPX', ticket: 'a' })
    const gate = rig.backend.hold('replace')
    const first = rig.working.edit(buy(CALL))
    await gate.reached
    return { ...rig, gate, first }
  }

  it('an edit that waited is not made on either, and that is said', async () => {
    const { backend, working, gate, first } = await busy()
    const waited = [working.edit(buy(PUT)), working.load('s7')]
    working.follow({ symbol: 'SPX', ticket: 'b' })
    gate.open()
    await Promise.all([first, ...waited])
    expect(working.id).toBe('b')
    // The edit whose call had gone out was made on its own ticket; the others nowhere.
    expect(backend.tickets.get('a')?.body.legs).toHaveLength(1)
    expect(backend.tickets.get('b')?.body.legs).toEqual([])
    expect(working.said).toBe(NOT_MADE)
    expect(working.pending).toBe(0)
    // The next click is of the ticket that is shown now, and takes the word away.
    await working.edit(buy(PUT))
    expect(backend.tickets.get('b')?.body.legs).toHaveLength(1)
    expect(working.said).toBeNull()
  })

  it('a save that waited saves neither', async () => {
    const { backend, working, gate, first } = await busy()
    const saved = working.save()
    working.follow({ symbol: 'SPX', ticket: 'b' })
    gate.open()
    await first
    expect(await saved).toBeNull()
    expect(backend.saved).toEqual([])
    expect(working.said).toBe('The ticket was not saved: another ticket has taken its place.')
  })

  it('nothing is said where nothing waited', async () => {
    const { working, gate, first } = await busy()
    working.follow({ symbol: 'SPX', ticket: 'b' })
    gate.open()
    await first
    expect(working.said).toBeNull()
  })

  it('the place rises then, and not by what this window does itself', async () => {
    const { backend, working } = await setUp('SPX', false)
    working.follow(NOTHING)
    await settled()
    expect(working.place).toBe(0) // the first look: nobody's place is taken
    await Promise.all([working.edit(buy(CALL)), working.edit(buy(CALL))])
    expect(legsOf(working)[0].quantity).toBe(2) // the second click is on the ticket of the first
    working.follow({ symbol: 'SPX', ticket: 't1' })
    expect(working.place).toBe(0)
    // Its own edit meets a 404 and makes the ticket anew (decided 2026-12-17).
    backend.tickets.delete('t1')
    await working.edit(sell(PUT))
    expect(working.id).toBe('t2')
    expect(working.place).toBe(0)
    backend.put('other', [])
    working.follow({ symbol: 'SPX', ticket: 'other' })
    expect(working.place).toBe(1)
    backend.tickets.delete('other')
    working.ended('other')
    await settled()
    expect(working.id).toBe('t2')
    expect(working.place).toBe(2)
  })

  it('a store that is closed says whether something waited', async () => {
    const { working, gate, first } = await busy()
    expect(working.close()).toBe(false) // the one under way has gone out
    gate.open()
    await first
    const other = await busy()
    void other.working.edit(buy(PUT))
    expect(other.working.close()).toBe(true)
    const idle = await setUp()
    await idle.working.edit(buy(CALL))
    expect(idle.working.close()).toBe(false)
  })
})

describe('an unlinked window (API-07)', () => {
  it('selects nothing by its edits', async () => {
    const { backend, working } = await setUp('SPX', true, false)
    await working.edit(buy(CALL))
    await working.edit(buy(CALL))
    expect(backend.log).toEqual(['list SPX', 'create SPX', 'replace t1 at 1'])
    expect(backend.selected).toBeNull()
    expect(working.said).toBeNull()
  })

  it('makes a ticket that nobody is told of: another window finds it before it makes a second', async () => {
    // Decided 2026-12-20: two windows on one symbol without a ticket, one of them unlinked.
    const alone = await setUp('SPX', true, false)
    const linked = new Working('SPX', alone.backend, () => {})
    linked.follow(NOTHING)
    await settled()
    expect(linked.id).toBeNull()
    await alone.working.edit(buy(CALL))
    await linked.edit(buy(PUT))
    expect(alone.backend.tickets.size).toBe(1)
    expect(linked.id).toBe('t1')
    expect(legsOf(linked)).toEqual([{ ...CALL, quantity: 1, held: false, out: false }])
    expect(linked.said).toBe(NOT_MADE)
    expect(linked.place).toBe(1)
    await linked.edit(buy(PUT))
    expect(legsOf(linked)).toHaveLength(2)
  })
})

describe('a ticket that is gone (404)', () => {
  it('is made anew with the leg of the click alone, and selected', async () => {
    const { backend, working } = await setUp()
    await working.edit(buy(CALL))
    await working.edit(buy(CALL))
    backend.tickets.delete('t1')
    backend.log = []
    await working.edit(sell(PUT))
    expect(backend.log).toEqual(['replace t1 at 2', 'create SPX', 'select t2'])
    expect(working.id).toBe('t2')
    expect(legsOf(working)).toEqual([{ ...PUT, quantity: -1, held: false, out: false }])
    // The other legs go from the page, so it is said (decided 2026-12-17; silent until then).
    expect(working.said).toBe(
      'The ticket shown here was deleted elsewhere; this is a new one, with the last change alone',
    )
    await working.edit(buy(PUT))
    expect(working.said).toBeNull()
  })

  it('is not made anew by a step that leaves nothing', async () => {
    const { backend, working } = await setUp()
    await working.edit(buy(CALL))
    backend.tickets.delete('t1')
    backend.log = []
    await working.edit(onLegs((legs) => legs.filter(() => false)))
    expect(backend.log).toEqual(['replace t1 at 1'])
    expect(working.record).toBeNull()
    expect(working.id).toBeNull()
    expect(working.said).toBe('The ticket shown here was deleted elsewhere')
  })

  it('is made anew when it went between the 409 and the read', async () => {
    const { backend, working } = await setUp()
    await working.edit(buy(CALL))
    backend.fail.set('replace', [new CallFailed(409, 'conflict', 'an older revision')])
    backend.fail.set('read', [new CallFailed(404, 'ticket', 'no such ticket')])
    await working.edit(buy(PUT))
    expect(working.id).toBe('t2')
    expect(legsOf(working)).toEqual([{ ...PUT, quantity: 1, held: false, out: false }])
  })
})

describe('an answer that the page cannot mend', () => {
  it.each([
    [422, 'invalid', 'two legs of one contract: add their quantities'],
    [503, 'not_valued', "the broker's data is not there"],
    [0, 'unreachable', 'the backend does not answer'],
  ])('%i is a word to the user, and the ticket stays as it was', async (status, code, text) => {
    const { backend, working } = await setUp()
    await working.edit(buy(CALL))
    backend.fail.set('replace', [new CallFailed(status, code, text)])
    backend.log = []
    await working.edit(buy(CALL))
    expect(backend.log).toEqual(['replace t1 at 1'])
    expect(working.said).toBe(`The ticket was not changed: ${text}`)
    expect(legsOf(working)).toEqual([{ ...CALL, quantity: 1, held: false, out: false }])
    working.hush()
    expect(working.said).toBeNull()
  })

  it('of the first click makes no ticket', async () => {
    const { backend, working } = await setUp()
    backend.fail.set('create', [new CallFailed(503, 'not_valued', 'no data')])
    await working.edit(buy(CALL))
    expect(working.record).toBeNull()
    expect(working.id).toBeNull()
    expect(working.said).toBe('The ticket was not changed: no data')
  })
})

describe('load, save and delete', () => {
  // In the queue of the edits (the review of 2026-12-05: they had no place in it).
  async function withTicket() {
    const rig = await setUp('SPX', false)
    rig.backend.put('a', [{ ...CALL, quantity: 1, held: false, out: false }], 2)
    rig.working.follow({ symbol: 'SPX', ticket: 'a' })
    return rig
  }

  it('a load waits for the edit before it, and is made from the record that it left', async () => {
    const { backend, working } = await withTicket()
    await Promise.all([working.edit(buy(CALL)), working.load('s7'), working.edit(buy(PUT))])
    expect(backend.log).toEqual([
      'read a',
      'replace a at 2',
      'load s7 into a at 3',
      'replace a at 4',
    ])
    expect(legsOf(working)).toEqual([{ ...PUT, quantity: 4, held: false, out: false }])
    expect(working.record?.body.name).toBe('s7')
  })

  it('a load on an older revision reads the newest ticket and loads once more', async () => {
    const { backend, working } = await withTicket()
    await working.edit(buy(CALL))
    backend.tickets.get('a')!.revision = 9
    backend.log = []
    await working.load('s7')
    expect(backend.log).toEqual(['load s7 into a at 3', 'read a', 'load s7 into a at 9'])
    expect(working.record?.revision).toBe(10)
  })

  it('a load without a working ticket makes an empty one for it, and selects it', async () => {
    const { backend, working } = await setUp()
    await working.load('s7')
    expect(backend.log).toEqual(['list SPX', 'create SPX', 'load s7 into t1 at 1', 'select t1'])
    expect(working.id).toBe('t1')
    expect(working.record?.body.name).toBe('s7')
  })

  it('a save gives the saved ticket, after the edits that wait', async () => {
    const { backend, working } = await withTicket()
    const [, saved] = await Promise.all([working.edit(buy(CALL)), working.save()])
    expect(backend.log).toEqual(['read a', 'replace a at 2', 'saved SPX', 'save a'])
    expect(saved).toMatchObject({ saved: { id: 's1' } })
    expect(working.said).toBeNull()
  })

  // The review of 2026-12-14: two condors of one expiration have one generated name, and the
  // second save replaced the first without a word. Decided 2026-12-17: it asks before.
  it('a save under the name of a saved ticket of other legs saves nothing, and says which', async () => {
    const { backend, working } = await withTicket()
    const other = { legs: [{ ...PUT, quantity: 1, held: false, out: false }], name: 'kept' }
    backend.copies.set('s8', {
      id: 's8',
      name: 'kept',
      underlying: 'SPX',
      body: other,
    } as unknown as SavedRecord)
    expect(await working.save()).toEqual({ taken: backend.copies.get('s8') })
    expect(backend.log).toEqual(['read a', 'saved SPX'])
    expect(backend.copies.get('s8')?.body).toEqual(other)
    expect(working.said).toBeNull()
    // The person said to replace that one.
    expect(await working.save('s8')).toMatchObject({ saved: { id: 's8' } })
    expect(legsOf(working)).toEqual(backend.copies.get('s8')?.body.legs)
  })

  it('a word to replace one saved ticket is of that one alone', async () => {
    const { backend, working } = await withTicket()
    const copy = { id: 's8', name: 'kept', underlying: 'SPX', body: { legs: [] } }
    backend.copies.set('s8', copy as unknown as SavedRecord)
    expect(await working.save('s7')).toEqual({ taken: copy })
    expect(backend.saved).toEqual([])
  })

  it('a save of the same legs again replaces their copy without a question', async () => {
    const { backend, working } = await withTicket()
    await working.save()
    await working.edit((body) => ({ ...body, limit: 2 }))
    expect(await working.save()).toMatchObject({ saved: { id: 's1', body: { limit: 2 } } })
    expect(backend.copies.size).toBe(1)
    // Another quantity is another ticket: it is asked.
    await working.edit(buy(CALL))
    expect(await working.save()).toMatchObject({ taken: { id: 's1' } })
  })

  describe('under the generated name', () => {
    beforeEach(() => vi.useFakeTimers())
    afterEach(() => vi.useRealTimers())
    const named = (revision: number, generatedName: string) =>
      create(TicketSchema, { id: 'a', underlying: 'SPX', revision, generatedName })

    async function unnamed() {
      const rig = await withTicket()
      rig.backend.tickets.get('a')!.body.name = null
      rig.backend.copies.set('s8', {
        id: 's8',
        name: GENERATED,
        underlying: 'SPX',
        body: { legs: [{ ...PUT, quantity: 1, held: false, out: false }] },
      } as unknown as SavedRecord)
      return rig
    }

    it('a save knows it from the evaluation of the record', async () => {
      const { working } = await unnamed()
      working.told(named(2, GENERATED))
      expect(await working.save()).toMatchObject({ taken: { id: 's8' } })
    })

    it('a save after a fresh edit waits for the name of that revision', async () => {
      const { backend, working } = await unnamed()
      working.told(named(2, 'the name before the edit'))
      const saved = Promise.all([working.edit(buy(CALL)), working.save()])
      await vi.advanceTimersByTimeAsync(300)
      expect(backend.log).toEqual(['replace a at 2'])
      working.told(named(3, GENERATED))
      expect((await saved)[1]).toMatchObject({ taken: { id: 's8' } })
      expect(backend.saved).toEqual([])
    })

    it('a save that waits for the name of a ticket that is left says that it was not saved', async () => {
      const { backend, working } = await unnamed()
      await working.edit(buy(CALL)) // its name has not come
      backend.put('other', [])
      const saved = working.save()
      await vi.advanceTimersByTimeAsync(100)
      working.follow({ symbol: 'SPX', ticket: 'other' })
      // At once, and not after the time the name has.
      await vi.advanceTimersByTimeAsync(0)
      expect(await saved).toBeNull()
      expect(backend.saved).toEqual([])
      expect(working.said).toBe('The ticket was not saved: another ticket has taken its place.')
    })

    it('a save whose name does not come says so, and saves nothing', async () => {
      const { backend, working } = await unnamed()
      const saved = working.save()
      await vi.advanceTimersByTimeAsync(NAME_MS)
      expect(await saved).toBeNull()
      expect(backend.saved).toEqual([])
      expect(working.said).toMatch(/its generated name has not come yet: give it a name, or save/)
      expect(working.pending).toBe(0)
    })
  })

  it('a save without a ticket says so', async () => {
    const { working } = await setUp()
    expect(await working.save()).toBeNull()
    expect(working.said).toBe('The ticket was not changed: there is no ticket to save')
  })

  it("a delete takes the ticket, and the symbol's next one is looked for", async () => {
    const { backend, working } = await withTicket()
    backend.put('older', [{ ...PUT, quantity: 1, held: false, out: false }])
    backend.tickets.get('older')!.updated_at = '2026-12-01T00:00:00Z'
    await working.remove()
    expect(backend.log).toEqual(['remove a', 'list SPX'])
    expect(working.id).toBe('older')
    expect(legsOf(working)).toEqual([{ ...PUT, quantity: 1, held: false, out: false }])
    // And with none left, the next click starts afresh.
    await working.remove()
    expect(working.id).toBeNull()
    expect(working.record).toBeNull()
    backend.log = []
    await working.edit(buy(CALL))
    expect(backend.log).toEqual(['list SPX', 'create SPX', 'select t1'])
  })

  it('a delete of a ticket that is gone already is a delete', async () => {
    const { backend, working } = await withTicket()
    backend.tickets.delete('a')
    await working.remove()
    expect(working.id).toBeNull()
    expect(working.said).toBeNull()
  })
})

// The saved tickets of the symbol (WB-09; WP-1.6): jobs of the queue behind the guard, quiet, with
// their answer for the one who asked.
describe('the saved tickets', () => {
  it('are listed for the symbol after the jobs that wait, and a save is among them', async () => {
    const { backend, working } = await setUp()
    backend.put('a', [{ ...CALL, quantity: 1, held: false, out: false }], 2)
    backend.copies.set('s9', { id: 's9', name: 'of SPY', underlying: 'SPY' } as SavedRecord)
    working.follow({ symbol: 'SPX', ticket: 'a' })
    const [, listed] = await Promise.all([working.save(), working.saved()])
    expect(backend.log).toEqual(['read a', 'saved SPX', 'save a', 'saved SPX'])
    expect(listed).toMatchObject({ saved: [{ id: 's1', name: 'kept', underlying: 'SPX' }] })
    expect(working.pending).toBe(0)
  })

  it('that cannot be listed give why, and no word to the user', async () => {
    const { backend, working, changes } = await setUp()
    backend.fail.set('savedList', [new CallFailed(503, 'not_valued', 'the backend is busy')])
    const before = changes()
    expect(await working.saved()).toEqual({ error: 'the backend is busy' })
    expect(working.said).toBeNull()
    expect(changes()).toBe(before)
  })

  it('are deleted one by one, and one that is gone already counts as deleted', async () => {
    const { backend, working } = await setUp()
    backend.copies.set('s1', { id: 's1', name: 'kept', underlying: 'SPX' } as SavedRecord)
    expect(await working.forget('s1')).toBeNull()
    expect(backend.copies.size).toBe(0)
    expect(await working.forget('s1')).toBeNull()
    backend.copies.set('s2', { id: 's2', name: 'kept', underlying: 'SPX' } as SavedRecord)
    backend.fail.set('savedDelete', [
      new CallFailed(0, 'unreachable', 'the backend does not answer'),
    ])
    expect(await working.forget('s2')).toBe('the backend does not answer')
    expect(working.said).toBeNull()
  })

  it('give nothing to a store that is closed', async () => {
    const { backend, working } = await setUp()
    working.close()
    expect(await working.saved()).toBeNull()
    expect(backend.log).toEqual([])
  })
})

describe('a store that is closed', () => {
  it('makes no job that still waited', async () => {
    const { backend, working } = await setUp()
    const first = working.edit(buy(CALL))
    const second = working.edit(buy(CALL))
    working.close()
    await Promise.all([first, second])
    expect(backend.log).toEqual([])
  })

  it('takes nothing that its topics say after that', async () => {
    const { working, changes } = await setUp()
    working.close()
    const before = changes()
    working.follow({ symbol: 'SPX', ticket: 'a' })
    working.told(create(TicketSchema, { id: 'a', underlying: 'SPX', revision: 1 }))
    expect(working.id).toBeNull()
    expect(changes()).toBe(before)
  })
})

// Every call of the module, at every place it is awaited: the store is closed, or told to follow
// another ticket, while the call is under way. Its answer then counts for nothing: no call
// follows it, no record is set, no selection is written, and nothing is said (the review of
// 2026-12-05: a closed store selected the ticket it had just made, and opened its topic; an
// answer set the record of a ticket that was no longer followed).
describe('an answer that comes after the store has moved on', () => {
  type Rig = Awaited<ReturnType<typeof setUp>>
  /** A ticket `a` of the symbol that the selection names. */
  const selected = (rig: Rig) => {
    rig.backend.put('a', [{ ...CALL, quantity: 1, held: false, out: false }], 2)
    rig.working.follow({ symbol: 'SPX', ticket: 'a' })
  }
  const none = (rig: Rig) => rig.working.follow(NOTHING)
  const conflict = (rig: Rig) => {
    selected(rig)
    rig.backend.fail.set('replace', [new CallFailed(409, 'conflict', 'an older revision')])
  }
  const cases: [
    what: string,
    call: string,
    nth: number,
    arrange: (rig: Rig) => void,
    act: (working: Working) => Promise<unknown>,
  ][] = [
    ["the look for the symbol's ticket", 'list', 1, () => {}, async (w) => w.follow(NOTHING)],
    ['the making of a ticket', 'create', 1, none, (w) => w.edit(buy(CALL))],
    ['the selection of a ticket that was made', 'select', 1, none, (w) => w.edit(buy(CALL))],
    ['the reading of a ticket that was not told', 'read', 1, selected, (w) => w.edit(buy(PUT))],
    ['an edit', 'replace', 1, selected, (w) => w.edit(buy(PUT))],
    ['the reading after an older revision', 'read', 2, conflict, (w) => w.edit(buy(PUT))],
    ['the edit made once more', 'replace', 2, conflict, (w) => w.edit(buy(PUT))],
    ['a load', 'load', 1, selected, (w) => w.load('s7')],
    ['the making of a ticket for a load', 'create', 1, none, (w) => w.load('s7')],
    ['the load into that ticket', 'load', 1, none, (w) => w.load('s7')],
    ['a save', 'save', 1, selected, (w) => w.save()],
    ['a delete', 'remove', 1, selected, (w) => w.remove()],
    ['the look after a delete', 'list', 1, selected, (w) => w.remove()],
    ['the list of the saved tickets', 'savedList', 1, selected, (w) => w.saved()],
    ['the delete of a saved ticket', 'savedDelete', 1, selected, (w) => w.forget('s1')],
  ]

  it.each(cases)('%s: the store was closed', async (_what, call, nth, arrange, act) => {
    const rig = await setUp('SPX', false)
    const { backend, working } = rig
    arrange(rig)
    const gate = backend.hold(call, nth)
    const done = act(working)
    await gate.reached
    const [logged, id, record, changed] = [
      backend.log.length,
      working.id,
      working.record,
      rig.changes(),
    ]
    working.close()
    gate.open()
    await done
    await settled()
    expect(backend.log.slice(logged)).toEqual([])
    expect([working.id, working.record]).toEqual([id, record])
    expect(working.said).toBeNull()
    // The store behind it is told nothing more: it opens no topic for a ticket.
    expect(rig.changes()).toBe(changed)
  })

  it.each(cases)('%s: another ticket is followed', async (_what, call, nth, arrange, act) => {
    const rig = await setUp('SPX', false)
    const { backend, working } = rig
    arrange(rig)
    const gate = backend.hold(call, nth)
    const done = act(working)
    await gate.reached
    const logged = backend.log.length
    // Another window selects another ticket of the symbol.
    working.follow({ symbol: 'SPX', ticket: 'elsewhere' })
    gate.open()
    await done
    await settled()
    expect(working.id).toBe('elsewhere')
    expect(working.record).toBeNull()
    expect(working.pending).toBe(0)
    if (call === 'create') {
      // The ticket that was made all the same is reached by nothing: it goes, and the click is
      // said not to be taken.
      expect(backend.log.slice(logged)).toEqual(['remove t1'])
      expect(working.said).toBe(
        'Another ticket was selected at the same moment: the click was not taken.',
      )
    } else if (call === 'savedList') {
      // The list is of the symbol, not of the ticket: it is asked once more, and given.
      expect(backend.log.slice(logged)).toEqual(['saved SPX'])
      expect(await done).toEqual({ saved: [] })
      expect(working.said).toBeNull()
    } else {
      expect(backend.log.slice(logged)).toEqual([])
      // An edit whose call had not gone out, or was refused as of an older revision, was not made:
      // that is said since WP-1.8, part 3 (decision 7 of 2026-12-19).
      expect(working.said).toBe(call === 'read' ? NOT_MADE : null)
    }
  })

  it('a ticket that was made for a store that is closed stays: the symbol finds it again', async () => {
    const rig = await setUp()
    const gate = rig.backend.hold('create')
    const done = rig.working.edit(buy(CALL))
    await gate.reached
    rig.working.close()
    gate.open()
    await done
    await settled()
    expect(rig.backend.log).toEqual(['list SPX', 'create SPX'])
    // The workbench of the symbol, opened again.
    const again = new Working('SPX', rig.backend, () => {})
    again.follow(NOTHING)
    await settled()
    expect(again.id).toBe('t1')
    expect(again.record?.body.legs).toEqual([{ ...CALL, quantity: 1, held: false, out: false }])
  })

  it('a change of the followed ticket that the edit made itself does not count', async () => {
    // The ticket of the first click is followed from its making on: the selection of it, and
    // the edits that waited, go on.
    const { backend, working } = await setUp()
    const gate = backend.hold('select')
    const all = [working.edit(buy(CALL)), working.edit(buy(CALL))]
    await gate.reached
    expect(working.id).toBe('t1')
    // The topic tells the selection that this store is making.
    working.follow({ symbol: 'SPX', ticket: 't1' })
    gate.open()
    await Promise.all(all)
    expect(backend.log).toEqual(['list SPX', 'create SPX', 'select t1', 'replace t1 at 1'])
    expect(legsOf(working)).toEqual([{ ...CALL, quantity: 2, held: false, out: false }])
  })
})

describe('a question of a panel (WP-1.7)', () => {
  const GRID: GridQuery = { low: 5900, high: 6100, prices: 2, dates: 1, shift: 0 }
  const grid =
    (low = GRID.low) =>
    (record: { id: string }, calls: Calls) =>
      calls.grid(record.id, { ...GRID, low })

  it('asks of the record as it is when its turn comes, after the edits that wait', async () => {
    const { backend, working } = await setUp()
    await working.edit(buy(CALL))
    backend.log = []
    const gate = backend.hold('replace')
    const edit = working.edit(buy(CALL))
    const asked = working.ask(grid())
    await gate.reached
    expect(backend.log).toEqual(['replace t1 at 1']) // the question waits its turn
    gate.open()
    await edit
    const got = await asked
    expect(backend.log).toEqual(['replace t1 at 1', 'grid t1 at 2 from 5900'])
    expect(got).toMatchObject({ id: 't1', revision: 2, answer: { prices: [5900, 6100] } })
  })

  it('is quiet: nothing pending, no word to the user, and no wait for the selection', async () => {
    const { backend, working, changes } = await setUp()
    await working.edit(buy(CALL))
    backend.log = []
    const before = changes()
    const asked = working.ask(grid())
    expect(working.pending).toBe(0)
    await asked
    expect(changes()).toBe(before)
    expect(backend.log).toEqual(['grid t1 at 1 from 5900']) // no list, no read, no select
  })

  it('asks nothing while there is no ticket', async () => {
    const { backend, working } = await setUp()
    expect(await working.ask(grid())).toBeNull()
    expect(backend.log).toEqual([])
  })

  it('hands back the error of the route, and says nothing of it', async () => {
    const { backend, working } = await setUp()
    await working.edit(buy(CALL))
    backend.fail.set('grid', [new CallFailed(503, 'not_valued', 'the ticket has no values yet')])
    const got = await working.ask(grid())
    expect(got).not.toBeNull()
    expect(got && 'error' in got && got.error).toBeInstanceOf(CallFailed)
    expect(got && 'error' in got && (got.error as CallFailed).status).toBe(503)
    expect(working.said).toBeNull()
  })

  it('drops an answer that comes after the revision moved on', async () => {
    const { backend, working } = await setUp()
    await working.edit(buy(CALL))
    const gate = backend.hold('grid')
    const asked = working.ask(grid())
    await gate.reached
    // The topic tells an edit made elsewhere.
    working.told(create(TicketSchema, { id: 't1', underlying: 'SPX', revision: 2 }))
    gate.open()
    expect(await asked).toBeNull()
  })

  it('drops an answer, and an error, that come after the store follows another ticket', async () => {
    for (const fails of [false, true]) {
      const { backend, working } = await setUp()
      await working.edit(buy(CALL))
      if (fails) backend.fail.set('grid', [new CallFailed(503, 'not_valued', 'not yet')])
      const gate = backend.hold('grid')
      const asked = working.ask(grid())
      await gate.reached
      working.follow({ symbol: 'SPX', ticket: 'other' })
      gate.open()
      expect(await asked).toBeNull()
      expect(working.said).toBeNull()
    }
  })

  it('drops an answer that comes after the store was closed', async () => {
    const { backend, working } = await setUp()
    await working.edit(buy(CALL))
    const gate = backend.hold('below')
    const asked = working.ask((record, calls) =>
      calls.below(record.id, {
        low: 5900,
        high: 6100,
        prices: 2,
        dates: 1,
        model: 'market_implied',
        shown: 0,
      }),
    )
    await gate.reached
    working.close()
    gate.open()
    expect(await asked).toBeNull()
  })

  it('is ended when the store leaves its ticket, and what waits behind it goes on at once', async () => {
    // Decision 10 of 2026-12-19 (WP-1.8): the answer of a ticket that is left may be a refusal, which
    // the browser writes to its console; and a held answer kept the queue for up to 10 s.
    for (const leave of ['another ticket', 'closed'] as const) {
      const { backend, working } = await setUp()
      await working.edit(buy(CALL))
      backend.put('other', [], 1)
      backend.log = []
      await backend.hold('grid') // never opened
      const asked = working.ask(grid())
      await settled()
      if (leave === 'closed') working.close()
      else working.follow({ symbol: 'SPX', ticket: 'other' })
      expect(await asked).toBeNull()
      expect(working.said).toBeNull()
      if (leave === 'closed') continue
      await working.edit(buy(PUT))
      expect(backend.log).toEqual(['grid t1 at 1 from 5900', 'read other', 'replace other at 1'])
      expect(await working.ask(grid())).toMatchObject({ id: 'other', revision: 2 })
    }
  })

  it('an edit that comes while a question is under way waits for it, and is then made', async () => {
    const { backend, working } = await setUp()
    await working.edit(buy(CALL))
    backend.log = []
    const gate = backend.hold('grid')
    const asked = working.ask(grid())
    await gate.reached
    const edit = working.edit(sell(PUT))
    await settled()
    expect(backend.log).toEqual(['grid t1 at 1 from 5900'])
    gate.open()
    await Promise.all([asked, edit])
    expect(backend.log).toEqual(['grid t1 at 1 from 5900', 'replace t1 at 1'])
    expect(await asked).not.toBeNull() // the answer came before the edit was made
  })
})

// A link by the ticket (WP-1.8, part 3b; decided 2026-12-20, the brainstorm's decisions 1 to 8 and the
// details a to h, and the plan's proposals of 2026-12-21).

const GONE = 'The ticket shown here was deleted elsewhere'
const leg = (contract: Contract, quantity = 1): TicketLeg => ({
  ...contract,
  quantity,
  held: false,
  out: false,
})

describe('an unlinked window keeps its own ticket (decisions 1 and 2)', () => {
  it("shows the symbol's newest once, when it first hears the selection, and holds it (a)", async () => {
    const { backend, working } = await setUp('SPX', false, false)
    backend.put('old', [leg(PUT)])
    backend.put('new', [leg(CALL)])
    working.follow(NOTHING)
    await settled()
    expect(working.id).toBe('new')
    backend.put('newer', [leg(CALL, 2)])
    working.follow({ symbol: 'SPX', ticket: 'newer' })
    working.follow(NOTHING)
    await settled()
    expect(working.id).toBe('new')
    expect(backend.log).toEqual(['list SPX'])
    expect(working.place).toBe(0)
  })

  it('is moved by no selection, of its symbol or of another, and reads its ticket in one look', async () => {
    const { backend, working } = await setUp('SPX', false, false)
    backend.put('a', [leg(PUT)])
    backend.put('b', [leg(CALL)])
    working.open('a')
    for (const told of [{ symbol: 'SPX', ticket: 'b' }, NOTHING, { symbol: 'SPY', ticket: 'x' }]) {
      working.follow(told)
    }
    await settled()
    expect(working.id).toBe('a')
    expect(legsOf(working)).toEqual([leg(PUT)])
    expect(backend.log).toEqual(['list SPX'])
  })

  it('keeps the ticket it showed when the window is unlinked, and follows the selection again when linked', async () => {
    const { backend, working, link } = await setUp()
    await working.edit(buy(CALL))
    expect(working.id).toBe('t1')
    link(false)
    backend.put('b', [leg(PUT)])
    working.follow({ symbol: 'SPX', ticket: 'b' })
    await settled()
    expect(working.id).toBe('t1')
    expect(working.place).toBe(0)
    // Linked again: the selection told once more shows its ticket at once.
    link(true)
    working.follow({ symbol: 'SPX', ticket: 'b' })
    expect(working.id).toBe('b')
    expect(working.place).toBe(1)
  })

  it('whose ticket is deleted elsewhere shows none with the word, and its first click makes a ticket of its own without looking (decision 8)', async () => {
    const { backend, working } = await setUp('SPX', false, false)
    backend.put('a', [leg(PUT)])
    working.follow(NOTHING)
    await settled()
    expect(legsOf(working)).toHaveLength(1)
    backend.put('b', [leg(CALL)])
    backend.tickets.delete('a')
    backend.log = []
    working.ended('a')
    await settled()
    expect(working.id).toBeNull()
    expect(working.record).toBeNull()
    expect(working.said).toBe(GONE)
    expect(working.place).toBe(1)
    await working.edit(buy(CALL))
    expect(backend.log).toEqual(['list SPX', 'create SPX'])
    expect(working.id).toBe('t1')
    expect(backend.selected).toBeNull()
    expect(working.said).toBeNull()
  })

  it('told to hold none, shows none and makes its first ticket without looking (detail b)', async () => {
    const { backend, working } = await setUp('SPX', false, false)
    backend.put('a', [leg(PUT)])
    working.holdNone()
    working.follow(NOTHING)
    await settled()
    expect(working.id).toBeNull()
    expect(backend.log).toEqual([])
    await working.edit(buy(CALL))
    expect(backend.log).toEqual(['create SPX'])
    expect(working.id).toBe('t1')
  })

  it('linked again after it held none, shows what the selection says', async () => {
    const { backend, working, link } = await setUp('SPX', false, false)
    backend.put('a', [leg(PUT)])
    working.holdNone()
    working.follow(NOTHING)
    link(true)
    working.follow(NOTHING)
    await settled()
    expect(working.id).toBe('a')
    expect(backend.log).toEqual(['list SPX'])
  })
})

describe("a ticket of the symbol's list (decision 6, details d and f)", () => {
  it('is shown in its place, and a linked window selects it', async () => {
    const { backend, working } = await setUp()
    await working.edit(buy(CALL))
    backend.put('b', [leg(PUT)])
    backend.log = []
    await working.show('b')
    expect(backend.log).toEqual(['read b', 'select b'])
    expect(working.id).toBe('b')
    expect(legsOf(working)).toEqual([leg(PUT)])
    // What stood open on the ticket shown closes (Working.place).
    expect(working.place).toBe(1)
  })

  it('is held by an unlinked window, which selects nothing', async () => {
    const { backend, working } = await setUp('SPX', true, false)
    await working.edit(buy(CALL))
    backend.put('b', [leg(PUT)])
    await working.show('b')
    expect(working.id).toBe('b')
    expect(backend.selected).toBeNull()
  })

  it('takes its place after an edit asked before it, which is made on the old ticket (f)', async () => {
    const { backend, working } = await setUp()
    await working.edit(buy(CALL))
    backend.put('b', [leg(PUT)])
    const edit = working.edit(buy(PUT))
    const shown = working.show('b')
    await Promise.all([edit, shown])
    expect(backend.tickets.get('t1')?.body.legs).toHaveLength(2)
    expect(working.id).toBe('b')
    expect(working.said).toBeNull()
  })

  it('that is gone says so, and the ticket shown stays', async () => {
    const { working } = await setUp()
    await working.edit(buy(CALL))
    await working.show('nothing')
    expect(working.id).toBe('t1')
    expect(working.said).toBe('The ticket chosen is not there any more.')
  })

  it('is read as a quiet job, the one changed last first, or says why not', async () => {
    const { backend, working } = await setUp()
    backend.put('a', [leg(PUT)])
    backend.put('b', [leg(CALL)])
    const listed = working.tickets()
    expect(working.pending).toBe(0)
    const answer = await listed
    expect(answer !== null && 'tickets' in answer && answer.tickets.map((t) => t.id)).toEqual([
      'b',
      'a',
    ])
    backend.fail.set('list', [new CallFailed(503, 'unavailable', 'away')])
    expect(await working.tickets()).toEqual({ error: 'away' })
  })

  it('another one deleted from the list leaves the ticket shown where it is', async () => {
    const { backend, working } = await setUp()
    await working.edit(buy(CALL))
    backend.put('b', [leg(PUT)])
    backend.log = []
    expect(await working.discard('b')).toBeNull()
    expect(backend.log).toEqual(['remove b'])
    expect(working.id).toBe('t1')
    expect(working.place).toBe(0)
    // One that is gone already is gone; another refusal is said to the one who asked.
    expect(await working.discard('b')).toBeNull()
    backend.put('c', [leg(PUT)])
    backend.fail.set('remove', [new CallFailed(503, 'unavailable', 'away')])
    expect(await working.discard('c')).toBe('away')
    expect(backend.tickets.has('c')).toBe(true)
  })

  it("the ticket shown deleted from a linked window's list: the symbol's next one takes its place, with no word (d)", async () => {
    const { backend, working } = await setUp('SPX', false)
    backend.put('old', [leg(PUT)])
    backend.put('new', [leg(CALL)])
    working.follow(NOTHING)
    await settled()
    backend.log = []
    expect(await working.discard('new')).toBeNull()
    expect(backend.log).toEqual(['remove new', 'list SPX'])
    expect(working.id).toBe('old')
    expect(working.said).toBeNull()
    expect(working.place).toBe(1)
  })

  it("the ticket shown deleted from an unlinked window's list: none, with no word, and no look before the next click (P6)", async () => {
    const { backend, working } = await setUp('SPX', false, false)
    backend.put('old', [leg(PUT)])
    backend.put('new', [leg(CALL)])
    working.follow(NOTHING)
    await settled()
    backend.log = []
    expect(await working.discard('new')).toBeNull()
    expect(working.id).toBeNull()
    expect(working.said).toBeNull()
    await working.edit(buy(PUT))
    expect(backend.log).toEqual(['remove new', 'create SPX'])
  })
})

describe('Clear, New and Copy (decisions 4 and 5, details c and f)', () => {
  it('Clear in a linked window: a new empty ticket, selected; the old one keeps its legs', async () => {
    const { backend, working } = await setUp()
    await working.edit(buy(CALL))
    backend.log = []
    await working.fresh(emptied)
    expect(backend.log).toEqual(['create SPX', 'select t2'])
    expect(working.id).toBe('t2')
    expect(working.record?.body).toEqual({ legs: [], basis: 'cost', name: null, limit: null })
    expect(backend.tickets.get('t1')?.body.legs).toEqual([leg(CALL)])
    expect(working.place).toBe(1)
  })

  it('in an unlinked window the new ticket is held, and nothing is selected', async () => {
    const { backend, working } = await setUp('SPX', true, false)
    await working.edit(buy(CALL))
    await working.fresh(emptied)
    expect(working.id).toBe('t2')
    expect(backend.selected).toBeNull()
  })

  it('makes no ticket from an empty one, nor where none is shown (c)', async () => {
    const { backend, working } = await setUp()
    await working.fresh(emptied)
    await working.fresh(copied)
    expect(backend.log).toEqual([])
    await working.edit(buy(CALL))
    await working.edit(onLegs(() => []))
    backend.log = []
    await working.fresh(emptied)
    await working.fresh(copied)
    expect(backend.log).toEqual([])
    expect(working.id).toBe('t1')
  })

  it('Copy has the legs and the basis of the ticket shown, the generated name and no limit (P5)', async () => {
    const { backend, working } = await setUp('SPX', false)
    backend.put('a', [leg(PUT, -1), leg(CALL)])
    working.follow(NOTHING)
    await settled()
    await working.fresh(copied)
    expect(working.id).toBe('t1')
    expect(backend.tickets.get('t1')?.body).toEqual({
      legs: [leg(PUT, -1), leg(CALL)],
      basis: 'cost',
      name: null,
      limit: null,
    })
    expect(backend.tickets.get('a')?.body.name).toBe('kept')
  })

  it('an edit asked before is made on the old ticket and copied; one asked after it came is not made (f)', async () => {
    const { backend, working } = await setUp()
    await working.edit(buy(CALL))
    const before = working.edit(buy(PUT))
    const copy = working.fresh(copied)
    const after = working.edit(sell(CALL))
    await Promise.all([before, copy, after])
    expect(backend.tickets.get('t1')?.body.legs).toEqual([leg(CALL), leg(PUT)])
    expect(backend.tickets.get('t2')?.body.legs).toEqual([leg(CALL), leg(PUT)])
    expect(working.id).toBe('t2')
    expect(working.said).toBe(NOT_MADE)
  })

  it('Clear is not made where another ticket took the place before its turn (P7)', async () => {
    const { backend, working } = await setUp()
    await working.edit(buy(CALL))
    backend.log = []
    const gate = backend.hold('replace')
    const edit = working.edit(buy(PUT))
    await gate.reached
    const clear = working.fresh(emptied)
    backend.put('b', [leg(PUT)])
    working.follow({ symbol: 'SPX', ticket: 'b' })
    gate.open()
    await Promise.all([edit, clear])
    expect(backend.log).not.toContain('create SPX')
    expect(working.id).toBe('b')
    expect(working.said).toBe(NOT_MADE)
  })
})

// The review of 2026-12-23 (WP-1.8R, session 3). Until then every answer of the queue took the word
// to the user away: the word of a click that was refused, or not made, was gone some milliseconds
// later where another click had been waiting behind it, and nothing said that a leg is missing.
describe('the word of a change that was not made (WP-1.8R, session 3)', () => {
  it('of a refused click stays when a click asked before it was said is answered', async () => {
    const { backend, working } = await setUp()
    await working.edit(buy(CALL))
    backend.fail.set('replace', [new CallFailed(503, 'not_valued', 'no data')])
    const gate = backend.hold('replace')
    const first = working.edit(buy(CALL))
    await gate.reached
    const second = working.edit(buy(PUT))
    gate.open()
    await Promise.all([first, second])
    expect(legsOf(working)).toEqual([leg(CALL, 1), leg(PUT, 1)])
    expect(working.said).toBe('The ticket was not changed: no data')
    // An edit that the person makes after the word takes it away, as ever.
    await working.edit(buy(PUT))
    expect(working.said).toBeNull()
  })

  it('of a click that waited stays when a click on the ticket that took the place is answered', async () => {
    const { backend, working } = await setUp('SPX', false)
    backend.put('a', [])
    backend.put('b', [])
    working.follow({ symbol: 'SPX', ticket: 'a' })
    const gate = backend.hold('replace')
    const first = working.edit(buy(CALL))
    await gate.reached
    const waited = working.edit(buy(PUT))
    working.follow({ symbol: 'SPX', ticket: 'b' })
    // Asked on the ticket that is shown now, before the word of the one that waited is said.
    const later = working.edit(buy(PUT))
    gate.open()
    await Promise.all([first, waited, later])
    expect(backend.tickets.get('b')?.body.legs).toEqual([leg(PUT, 1)])
    expect(backend.tickets.get('a')?.body.legs).toEqual([leg(CALL, 1)])
    expect(working.said).toBe(NOT_MADE)
  })

  it('of a click that Clear overtook stays when a click on the new ticket is answered', async () => {
    const { backend, working } = await setUp()
    await working.edit(buy(CALL))
    const made = backend.hold('create', 2)
    const selected = backend.hold('select', 2)
    const clear = working.fresh(emptied)
    await made.reached
    // Before the answer of Clear: of the ticket that Clear leaves, and not made (decision 7).
    const before = working.edit(buy(PUT))
    made.open()
    await selected.reached
    expect(working.id).toBe('t2')
    const after = working.edit(sell(CALL))
    selected.open()
    await Promise.all([clear, before, after])
    expect(backend.tickets.get('t1')?.body.legs).toEqual([leg(CALL, 1)])
    expect(backend.tickets.get('t2')?.body.legs).toEqual([leg(CALL, -1)])
    expect(working.said).toBe(NOT_MADE)
  })

  it('a delete that was asked before the word was said leaves it too', async () => {
    const { backend, working } = await setUp()
    await working.edit(buy(CALL))
    backend.put('other', [leg(PUT)])
    backend.fail.set('replace', [new CallFailed(503, 'not_valued', 'no data')])
    const gate = backend.hold('replace')
    const first = working.edit(buy(CALL))
    await gate.reached
    const removed = working.discard('other')
    gate.open()
    await Promise.all([first, removed])
    expect(working.said).toBe('The ticket was not changed: no data')
  })
})

describe('the word of a ticket that was deleted elsewhere (WP-1.8R, session 3)', () => {
  it('goes when a selection brings another ticket into the place', async () => {
    const { backend, working } = await setUp('SPX', false)
    backend.put('a', [leg(CALL, 2)])
    working.follow({ symbol: 'SPX', ticket: 'a' })
    working.told(create(TicketSchema, { id: 'a', underlying: 'SPX', revision: 1 }))
    backend.tickets.delete('a')
    working.follow(NOTHING)
    await settled()
    expect(working.said).toBe(GONE)
    backend.put('b', [leg(PUT)])
    working.follow({ symbol: 'SPX', ticket: 'b' })
    expect(working.id).toBe('b')
    expect(working.said).toBeNull()
  })

  it('stays where the selection names the ticket that took its place already, and another word stays', async () => {
    const { backend, working } = await setUp('SPX', false)
    backend.put('b', [leg(PUT)])
    backend.put('a', [leg(CALL, 2)])
    working.follow({ symbol: 'SPX', ticket: 'a' })
    working.told(create(TicketSchema, { id: 'a', underlying: 'SPX', revision: 1 }))
    backend.tickets.delete('a')
    working.follow(NOTHING)
    await settled()
    expect(working.id).toBe('b')
    const words = `${GONE}; this is the last changed of the others`
    expect(working.said).toBe(words)
    working.follow({ symbol: 'SPX', ticket: 'b' })
    expect(working.said).toBe(words)
    // A word of something else is not the loss's: it stays above the ticket that comes.
    working.tell('a limit needs a side')
    backend.put('c', [])
    working.follow({ symbol: 'SPX', ticket: 'c' })
    expect(working.said).toBe('a limit needs a side')
  })
})

describe('a ticket that is followed by its id alone (WP-1.8R, session 3)', () => {
  const UNREAD = 'The ticket of this address was not opened: no answer'

  it('is told by its topic, and the word that it could not be read goes', async () => {
    const { backend, working } = await setUp('SPX', false, false)
    backend.put('newer', [leg(PUT)])
    working.open('mine')
    working.tell(UNREAD, true)
    expect(working.said).toBe(UNREAD)
    working.told(create(TicketSchema, { id: 'mine', underlying: 'SPX', revision: 4 }))
    expect(working.record?.id).toBe('mine')
    expect(working.said).toBeNull()
  })

  it('is read by the first click, which is made on it and on no other', async () => {
    const { backend, working } = await setUp('SPX', false, false)
    backend.put('mine', [leg(CALL)])
    backend.put('newer', [leg(PUT)])
    working.open('mine')
    working.tell(UNREAD, true)
    // The symbol's list does not come either.
    backend.fail.set('list', [new CallFailed(503, 'unavailable', 'no answer')])
    working.follow(NOTHING)
    await settled()
    expect(working.id).toBe('mine')
    expect(working.record).toBeNull()
    expect(working.said).toBe(UNREAD)
    await working.edit(buy(PUT))
    expect(backend.tickets.get('mine')?.body.legs).toEqual([leg(CALL), leg(PUT)])
    expect(backend.tickets.get('newer')?.revision).toBe(1)
    expect(working.said).toBeNull()
  })

  it('whose read fails again says why, and the click lands nowhere', async () => {
    const { backend, working } = await setUp('SPX', false, false)
    backend.put('mine', [leg(CALL)])
    backend.put('newer', [leg(PUT)])
    working.open('mine')
    working.follow(NOTHING)
    backend.fail.set('list', [new CallFailed(503, 'unavailable', 'no answer')])
    await settled()
    backend.fail.set('read', [new CallFailed(503, 'unavailable', 'no answer')])
    backend.log = []
    await working.edit(buy(PUT))
    expect(backend.log).toEqual(['read mine'])
    expect(working.id).toBe('mine')
    expect(working.said).toBe('The ticket was not changed: no answer')
  })

  it('a word that comes after takes the place of the one that it could not be read', async () => {
    const { backend, working } = await setUp('SPX', false, false)
    backend.put('mine', [leg(CALL)])
    working.open('mine')
    working.tell(UNREAD, true)
    working.tell('a limit needs a side')
    working.told(create(TicketSchema, { id: 'mine', underlying: 'SPX', revision: 1 }))
    expect(working.said).toBe('a limit needs a side')
  })

  it('of another symbol is not taken: an unlinked window shows none, and a click is not made on it', async () => {
    const { backend, working } = await setUp('SPX', false, false)
    backend.put('theirs', [leg(CALL)], 1, 'SPY')
    backend.put('spx', [leg(PUT)])
    working.open('theirs')
    working.told(create(TicketSchema, { id: 'theirs', underlying: 'SPY', revision: 1 }))
    expect(working.record).toBeNull()
    await settled()
    expect(backend.log).toEqual(['list SPX'])
    expect(working.id).toBeNull()
    expect(working.record).toBeNull()
    expect(backend.tickets.get('theirs')?.revision).toBe(1)
  })

  it('of another symbol that a click reads is left as it is', async () => {
    const { backend, working } = await setUp('SPX', false, false)
    backend.put('theirs', [leg(CALL)], 1, 'SPY')
    working.open('theirs')
    working.follow(NOTHING)
    backend.fail.set('list', [new CallFailed(503, 'unavailable', 'no answer')])
    await settled()
    backend.log = []
    await working.edit(buy(PUT))
    expect(backend.log).toEqual(['read theirs', 'list SPX'])
    expect(working.id).toBeNull()
    expect(backend.tickets.get('theirs')?.revision).toBe(1)
    expect(backend.tickets.size).toBe(1)
    expect(working.said).toBe(NOT_MADE)
  })
})
