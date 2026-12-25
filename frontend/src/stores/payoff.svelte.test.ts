// The payoff's store (WP-1.7R, part 3a): what it gives the screen, when it asks, and what it says.
// The rule these tests hold is CLAUDE.md's: a leg that does not count is in no figure. The store
// runs with its effects (`runes.environment.ts`) on a made-up ticket and a made-up clock; the
// answers are made up too, and each says in its values which question it answers.
import { create } from '@bufbuild/protobuf'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { type Ticket, TicketRight, TicketSchema } from '../gen/s3t/wire/v1/ticket_pb'
import { type BelowQuery, type BelowRecord, CallFailed, type GridQuery } from '../lib/api'
import type { GridRecord, TicketLeg } from '../lib/api'
import type { SubscriptionState } from '../lib/connection'
import { valueAt } from '../lib/payoff/interpolate'
import { MARKET_IMPLIED, type Model, REPLICA } from '../lib/ticket/numbers'
import type { Calls, Held } from '../lib/ticket/working'
import type { ChainStore } from './chain.svelte'
import { connection } from './connection.svelte'
import { PayoffStore } from './payoff.svelte'
import type { TicketStore } from './ticket.svelte'

vi.mock('./connection.svelte', () => ({ connection: { hidden: false } }))

const FIRST = 'SPXW:2026-12-31'
const NOW_US = Date.parse('2026-12-01T15:00:00Z') * 1000
const HORIZON_US = Date.parse('2026-12-31T21:00:00Z') * 1000
const SPOT = 6000

type Kind = 'plain' | 'shifted' | 'below'
interface Question {
  kind: Kind
  at: number
  query: GridQuery | BelowQuery
}

const option = (quantity: number, strike: number, right: 'call' | 'put', out = false): TicketLeg =>
  ({ quantity, expiration: FIRST, strike, right, held: false, cost: null, out }) as TicketLeg
const shares = (quantity: number): TicketLeg => ({ quantity, held: true, cost: 5900, out: false })

const CONDOR = [
  option(1, 5800, 'put'),
  option(-1, 5900, 'put'),
  option(-1, 6100, 'call'),
  option(1, 6200, 'call'),
]
const COVERED = [shares(100), option(-1, 6100, 'call')]
const left = (legs: TicketLeg[], strike: number) =>
  legs.map((leg) => (leg.strike === strike ? { ...leg, out: true } : leg))

/** The working ticket, as much of it as the payoff's store reads. `ask` keeps the guard of
 * `Working.ask`: an answer of a record that moved on is dropped. */
class FakeTicket {
  record = $state.raw<Held | null>(null)
  ticket = $state.raw<Ticket | null>(null)
  state = $state<SubscriptionState>('current')
  snapshots = $state(1)
  asked: Question[] = []
  refuse: Partial<Record<Kind, CallFailed>> = {}
  /** Questions of this kind wait for `release`. */
  hold: Kind | null = null
  release: () => void = () => {}
  /** The bounds that the backend tells; null for a backend that tells none. */
  bounds: { prices: number; dates: number; values: number } | null = null
  /** The columns of `below` that have no values yet. */
  empty = false

  private kindOf(query: GridQuery): Kind {
    const own = Object.values(query.shifts ?? {}).some((v) => v !== 0)
    return query.shift !== 0 || own ? 'shifted' : 'plain'
  }

  private async note(kind: Kind, query: GridQuery | BelowQuery): Promise<void> {
    this.asked.push({ kind, at: Date.now(), query })
    if (this.hold === kind) await new Promise<void>((done) => (this.release = done))
    const refusal = this.refuse[kind]
    if (refusal !== undefined) throw refusal
  }

  private readonly calls = {
    grid: async (_: string, query: GridQuery): Promise<GridRecord> => {
      const revision = this.record!.revision
      await this.note(this.kindOf(query), query)
      return gridOf(query, revision, this.strikes())
    },
    below: async (_: string, query: BelowQuery): Promise<BelowRecord> => {
      await this.note('below', query)
      return belowOf(query, this.empty)
    },
  } as unknown as Calls

  private strikes(): number[] {
    return (this.record?.body.legs ?? [])
      .filter((leg) => leg.quantity !== 0 && !leg.out && leg.strike != null)
      .map((leg) => leg.strike!)
  }

  async ask<T>(question: (record: Held, calls: Calls) => Promise<T>) {
    const record = this.record
    if (record === null) return null
    const { id, revision } = record
    const same = () => this.record?.id === id && this.record.revision === revision
    try {
      const answer = await question(record, this.calls)
      return same() ? { id, revision, answer } : null
    } catch (error) {
      return same() ? { id, revision, error } : null
    }
  }

  /** The record of an edit, as its answer brings it. */
  edit(legs: TicketLeg[]): void {
    const revision = (this.record?.revision ?? 0) + 1
    this.record = { id: 't1', revision, body: { legs } } as unknown as Held
  }

  /** The evaluation of the record, as the topic tells it. `without`: the strike of a leg that has
   * no IV; `payoff`: the ticket has one. */
  tell(
    timeUs: number,
    {
      without,
      payoff,
      estimated,
      settled,
    }: { without?: number; payoff?: boolean; estimated?: boolean; settled?: boolean } = {},
  ): void {
    const { id, revision, body } = this.record!
    const legs = body.legs ?? []
    const count = legs.filter((leg) => leg.quantity !== 0 && !leg.out)
    // `settled`: every option leg that counts has settled, so the payoff has no horizon.
    const options = !settled && count.some((leg) => leg.strike != null)
    this.ticket = create(TicketSchema, {
      id,
      revision,
      underlying: 'SPX',
      dataTimeUs: timeUs,
      spot: SPOT,
      gridBounds: this.bounds ?? undefined,
      estimated: estimated ?? false,
      leg: legs.map((leg) => ({
        quantity: leg.quantity,
        out: leg.out ?? false,
        held: leg.held,
        stock: leg.strike == null,
        expiration: leg.expiration ?? '',
        strike: leg.strike ?? undefined,
        right: leg.right === 'call' ? TicketRight.CALL : leg.right ? TicketRight.PUT : undefined,
        iv: leg.strike == null || leg.strike === without ? undefined : 0.2,
      })),
      payoff:
        (payoff ?? count.length > 0)
          ? {
              horizon: options ? FIRST : '',
              horizonUs: options ? HORIZON_US : undefined,
              breakeven: [5870, 6130],
            }
          : undefined,
    })
  }
}

function gridOf(query: GridQuery, revision: number, strikes: number[]): GridRecord {
  const even = Array.from(
    { length: query.prices },
    (_, i) => query.low + ((query.high - query.low) * i) / (query.prices - 1),
  )
  // Two revisions have different prices once the strikes are among them (`with_strikes`).
  const more = query.strikes
    ? strikes.filter((k) => k > query.low && k < query.high && !even.includes(k))
    : []
  const prices = [...even, ...more].sort((a, b) => a - b)
  return {
    at: '',
    spot: SPOT,
    horizon: FIRST,
    prices,
    instants: Array.from({ length: query.dates }, (_, i) =>
      new Date(NOW_US / 1000 + i * 3_600_000).toISOString(),
    ),
    // The revision in the thousands, the shift in the units, the date in the decimals.
    values: Array.from({ length: query.dates }, (_, row) =>
      prices.map((price) => payoffAt?.(price) ?? revision * 1000 + query.shift + row / 100),
    ),
    estimated,
    floored: query.shift <= -15 ? [{ expiration: FIRST, held: 2, legs: 4, floor: 1 }] : [],
  }
}

/** The P/L at a price, where a test needs a payoff; null for values that name their question. */
let payoffAt: ((price: number) => number) | null = null
/** The grids hold an estimate. */
let estimated = false

function belowOf(query: BelowQuery, empty: boolean): BelowRecord {
  return {
    model: query.model,
    version: '1',
    at: '',
    spot: SPOT,
    expiration: FIRST,
    prices: [query.low, query.high],
    columns: Array.from({ length: query.dates }, (_, i) => ({
      at: '',
      values: empty && i > 0 && i < query.dates - 1 ? null : [0, 100],
      reason: null,
      interpolated: false,
      low: null,
      high: null,
      unreliable: false,
      notes: [],
      assumptions: [],
    })),
  }
}

let ticket: FakeTicket
let store: PayoffStore
let model = $state<Model>(MARKET_IMPLIED)
let collapsed = $state(false)

/** Time passes, and everything that waits for it is done. */
const pass = (ms = 0) => vi.advanceTimersByTimeAsync(ms)
const kinds = () => ticket.asked.map((q) => q.kind)
const asks = (kind: Kind) => ticket.asked.filter((q) => q.kind === kind).length

/** An edit of the ticket, answered and evaluated. */
async function edited(legs: TicketLeg[], timeUs = NOW_US): Promise<void> {
  ticket.edit(legs)
  ticket.tell(timeUs)
  await pass()
}

beforeEach(async () => {
  vi.useFakeTimers({ now: NOW_US / 1000 })
  model = MARKET_IMPLIED
  collapsed = false
  payoffAt = null
  estimated = false
  connection.hidden = false
  ticket = new FakeTicket()
  const chain = { expirations: [], head: null } as unknown as ChainStore
  store = new PayoffStore(
    ticket as unknown as TicketStore,
    chain,
    () => model,
    () => collapsed,
  )
})

afterEach(() => {
  store.close()
  vi.useRealTimers()
})

describe('the answers of a ticket', () => {
  it('are asked one after the other, and held', async () => {
    await edited(CONDOR)
    expect(kinds()).toEqual(['plain', 'below'])
    expect(store.plain?.revision).toBe(1)
    expect(store.below).not.toBeNull()
    expect(store.gridState).toBe('current')
    expect(store.oddsState).toBe('current')
    expect(store.strikes).toEqual([5800, 5900, 6100, 6200])
  })

  const nothing = () => {
    expect(store.plain).toBeNull()
    expect(store.dated).toBeNull()
    expect(store.below).toBeNull()
    expect(store.lines).toEqual({ expiry: null, date: null, now: null })
    expect(store.strikes).toEqual([])
    expect(store.band).toBeNull()
    expect(store.gridState).toBe('none')
    expect(store.oddsState).toBe('none')
  }

  it('are gone after Clear, at once and when its evaluation comes', async () => {
    await edited(CONDOR)
    const asked = ticket.asked.length
    ticket.edit([])
    nothing() // before the topic tells the new evaluation
    ticket.tell(NOW_US)
    await pass(60_000)
    nothing()
    expect(ticket.asked.length).toBe(asked)
  })

  it('are gone with every leg left out, and come again with one taken back', async () => {
    await edited(CONDOR)
    await edited(CONDOR.map((leg) => ({ ...leg, out: true })))
    nothing()
    ticket.hold = 'plain'
    await edited(left(CONDOR, 6200))
    // Until the new answer: nothing, and not the lines of the four legs.
    expect(store.plain).toBeNull()
    ticket.release()
    await pass()
    expect(store.plain?.revision).toBe(3)
  })

  it('are gone after Clear also while a question is under way, and do not come back', async () => {
    await edited(CONDOR)
    ticket.hold = 'below'
    store.setDate(20)
    await pass()
    ticket.edit([])
    ticket.tell(NOW_US)
    await pass()
    // A leg again before the question of the ticket before has come back.
    await edited([option(1, 6100, 'call')])
    expect(store.plain).toBeNull()
    expect(store.lines.expiry).toBeNull()
    ticket.hold = null
    ticket.release()
    await pass()
    expect(store.plain?.revision).toBe(3)
  })

  it('of a question that ended with its ticket are none, and nothing is left under way', async () => {
    // WP-1.8, part 3: another ticket takes the place, and the page ends the question it had asked.
    await edited(CONDOR)
    ticket.hold = 'below'
    store.setDate(20)
    await pass()
    const asked = ticket.asked.length
    ticket.refuse.below = new CallFailed(0, 'ended', 'the page has left what it asked about')
    ticket.record = { id: 't2', revision: 1, body: { legs: COVERED } } as unknown as Held
    ticket.hold = null
    ticket.release()
    await pass(0)
    delete ticket.refuse.below
    ticket.tell(NOW_US)
    await pass()
    // The other ticket's questions went out at once, and no word of the one that was ended.
    expect(kinds().slice(asked)).toEqual(['plain', 'below'])
    expect(store.refused).toBeNull()
    expect([store.gridState, store.oddsState]).toEqual(['current', 'current'])
  })

  it('keep no probability of a covered call whose call is left out', async () => {
    await edited(COVERED)
    expect(store.below).not.toBeNull()
    await edited(left(COVERED, 6100))
    expect(store.plain?.revision).toBe(2)
    expect(store.below).toBeNull()
    expect(store.oddsState).toBe('none')
  })

  it('are not kept when they come after their question is wanted no more', async () => {
    await edited(CONDOR)
    ticket.hold = 'shifted'
    store.setShift(3)
    await pass()
    store.setShift(0)
    ticket.release()
    await pass()
    expect(store.shiftedGrid).toBeNull()
    // A shift again: the line of the shift before is not drawn for it.
    ticket.hold = 'shifted'
    store.setShift(5)
    await pass()
    expect(store.dated?.values[0][0]).toBe(1000)
  })

  it('are asked again at once when the same question is wanted again', async () => {
    await edited(CONDOR)
    store.setShift(3)
    await pass()
    store.setShift(0)
    await pass()
    store.setShift(3)
    await pass()
    expect(asks('shifted')).toBe(2)
    expect(store.dated?.values[0][0]).toBe(1003)
  })
})

// The review of 2026-12-23 (WP-1.8R, session 3). The first is tested here alone: the fake broker
// settles nothing, so no browser shows it.
describe('the probability of a ticket with stock whose option legs have settled', () => {
  it('is gone with the evaluation that has no horizon, and is not shown as current', async () => {
    await edited(COVERED)
    expect(store.below).not.toBeNull()
    expect(store.oddsState).toBe('current')
    const asked = asks('below')
    // The reviewer's case: twelve evaluations without a horizon.
    for (let i = 1; i <= 12; i += 1) {
      ticket.tell(NOW_US + i * 1_000_000, { settled: true })
      await pass(1_000)
    }
    expect(asks('below')).toBe(asked)
    expect(store.below).toBeNull()
    expect(store.oddsState).toBe('none')
    // The payoff of the stock is still asked and drawn.
    expect(store.plain).not.toBeNull()
    expect(store.gridState).toBe('current')
  })

  it('stays while an edit waits for its evaluation, and is asked again with a horizon', async () => {
    await edited(COVERED)
    ticket.tell(NOW_US + 1_000_000, { settled: true })
    await pass()
    expect(store.below).toBeNull()
    await edited([...COVERED, option(1, 6200, 'call')], NOW_US + 2_000_000)
    expect(store.below).not.toBeNull()
    expect(store.oddsState).toBe('current')
  })
})

describe('a shift per expiration whose expiration has no leg that counts any more', () => {
  const LATER = 'SPXW:2027-01-29'
  const later = (quantity: number, out = false): TicketLeg =>
    ({ ...option(quantity, 6000, 'call', out), expiration: LATER }) as TicketLeg

  it('asks no second grid, says no shift, and holds again when a leg of it counts', async () => {
    await edited([...CONDOR, later(1)])
    store.setShiftOf(LATER, 5)
    await pass()
    expect(store.isShifted).toBe(true)
    expect(asks('shifted')).toBe(1)
    // Its leg is left out: the review saw a second grid, equal to the plain one, at every refresh.
    await edited([...CONDOR, later(1, true)])
    expect(store.isShifted).toBe(false)
    expect(store.ownShifts).toEqual({})
    expect(store.shiftedGrid).toBeNull()
    for (let i = 1; i <= 3; i += 1) {
      ticket.tell(NOW_US + i * 6_000_000)
      await pass(6_000)
    }
    expect(asks('shifted')).toBe(1)
    // The value is kept, and holds again.
    await edited([...CONDOR, later(1)], NOW_US + 30_000_000)
    expect(store.isShifted).toBe(true)
    expect(store.ownShifts).toEqual({ [LATER]: 5 })
    expect(asks('shifted')).toBe(2)
  })
})

describe('a refusal on a market that stands', () => {
  it('is asked again after 5 s, six times at the most, with no control moved', async () => {
    ticket.refuse = { plain: new CallFailed(503, '', 'no quote') }
    await edited(CONDOR)
    expect(asks('plain')).toBe(1)
    expect(store.gridState).toBe('refused')
    await pass(4_900)
    expect(asks('plain')).toBe(1)
    await pass(200)
    expect(asks('plain')).toBe(2)
    await pass(60_000)
    expect(asks('plain')).toBe(7)
    // What refused is mended: the next try is the last one needed.
    ticket.refuse = {}
    store.setRange({ kind: 'set', percent: 20 })
    await pass()
    expect(store.gridState).toBe('current')
  })

  it('is answered by the try that follows when the refusal is over', async () => {
    ticket.refuse = { plain: new CallFailed(0, '', 'no answer') }
    await edited(CONDOR)
    expect(store.gridState).toBe('refused')
    ticket.refuse = {}
    await pass(5_100)
    expect(store.plain).not.toBeNull()
    expect(store.gridState).toBe('current')
    expect(store.refused).toBeNull()
  })
})

describe('a refusal', () => {
  const refused = (status: number, message: string) => new CallFailed(status, '', message)

  it('is closed by its own button, when two questions are refused', async () => {
    ticket.refuse = { plain: refused(422, '2 to 50 prices'), below: refused(422, 'as well') }
    await edited(CONDOR)
    expect(store.refused).toMatch(/^The payoff was refused: 2 to 50/)
    store.hush()
    expect(store.refused).toMatch(/^The probability below a price was refused: as well/)
    store.hush()
    expect(store.refused).toBeNull()
  })

  it('that was closed leaves the lines as not updated, not as under way', async () => {
    await edited(CONDOR)
    ticket.refuse = { plain: refused(422, 'no') }
    store.setRange({ kind: 'set', percent: 20 })
    await pass()
    expect(store.plain).not.toBeNull()
    store.hush()
    expect(store.refused).toBeNull()
    expect(store.gridState).toBe('refused')
  })

  it('of the probability mutes the probabilities, not the lines', async () => {
    ticket.refuse = { below: refused(503, 'no smile') }
    await edited(CONDOR)
    expect(store.refused).toMatch(/no smile/)
    expect(store.gridState).toBe('current')
    expect(store.oddsState).toBe('refused')
  })
})

describe('what blocks the asking', () => {
  it('is said: a leg without its IV, before any answer', async () => {
    ticket.edit(CONDOR)
    ticket.tell(NOW_US, { without: 5800 })
    await pass(5000)
    expect(ticket.asked).toEqual([])
    expect(store.waits).toBe('The payoff waits: no IV for the 5800 put of 2026-12-31')
    expect(store.gridState).toBe('blocked')
  })

  it('is said with an older answer drawn, which is not current', async () => {
    await edited(CONDOR)
    ticket.edit([...CONDOR, option(1, 5802.5, 'put')])
    ticket.tell(NOW_US, { without: 5802.5 })
    await pass(5000)
    expect(store.plain?.revision).toBe(1)
    expect(store.waits).toBe('The payoff waits: no IV for the 5802.5 put of 2026-12-31')
    expect(store.gridState).toBe('blocked')
  })

  it('is said where the ticket has no payoff yet', async () => {
    ticket.edit(CONDOR)
    ticket.tell(NOW_US, { payoff: false })
    await pass()
    expect(store.waits).toBe('The payoff waits: the ticket has no payoff yet')
  })
})

describe('what mutes what', () => {
  it('a switch of the model mutes the probabilities, and not the lines', async () => {
    await edited(CONDOR)
    ticket.hold = 'below'
    model = REPLICA
    await pass()
    expect(asks('below')).toBe(2)
    expect(store.gridState).toBe('current')
    expect(store.oddsState).toBe('updating')
    ticket.release()
    await pass()
    expect(store.oddsState).toBe('current')
  })

  it('a step of the date mutes nothing: the answers hold every date', async () => {
    await edited(CONDOR)
    ticket.hold = 'below'
    store.setDate(20)
    await pass()
    expect(asks('below')).toBe(2)
    expect(store.gridState).toBe('current')
    expect(store.oddsState).toBe('current')
  })

  it('a change of the range mutes both until their answers', async () => {
    await edited(CONDOR)
    ticket.hold = 'plain'
    store.setRange({ kind: 'set', percent: 20 })
    await pass()
    expect(store.gridState).toBe('updating')
    expect(store.oddsState).toBe('updating')
  })
})

describe('the lines', () => {
  it('are each over the prices of their own answer', async () => {
    // A strike off the even prices: the two revisions have different prices.
    await edited(CONDOR)
    store.setShift(3)
    await pass()
    ticket.hold = 'shifted'
    await edited([...CONDOR, option(1, 6003, 'call')])
    // The new plain grid has come, and the shifted one is still the one of the revision before.
    const { expiry, date, now } = store.lines
    expect(store.plain?.revision).toBe(2)
    expect(store.shiftedGrid?.revision).toBe(1)
    expect(store.plain!.answer.prices.length).not.toBe(store.shiftedGrid!.answer.prices.length)
    for (const [line, held] of [
      [expiry, store.plain],
      [now, store.plain],
      [date, store.shiftedGrid],
    ] as const) {
      expect(line!.prices).toBe(held!.answer.prices)
      expect(line!.values.length).toBe(line!.prices.length)
      expect(Math.floor(line!.values[0] / 1000)).toBe(held!.revision)
    }
  })
})

describe('the line at expiry with strikes on 5', () => {
  const FLY = [6000, 6005, 6010]
  const fly = (n: number) => (price: number) => {
    const call = (k: number) => Math.max(0, price - k)
    return n * (100 * (call(6000) - 2 * call(6005) + call(6010)) - 40)
  }

  for (const n of [1, 300]) {
    it(`is the payoff at every strike over ±20 %, with ${n} a leg`, async () => {
      payoffAt = fly(n)
      store.setRange({ kind: 'set', percent: 20 })
      await edited([option(n, 6000, 'call'), option(-2 * n, 6005, 'call'), option(n, 6010, 'call')])
      const { prices, values } = store.lines.expiry!
      const read = FLY.map((k) => Math.round(valueAt(prices, values, k)!))
      expect(read).toEqual([-40 * n, 460 * n, -40 * n])
      expect(Math.max(...values)).toBeCloseTo(460 * n, 6)
      // The probability is asked over the evenly spaced prices alone.
      expect(ticket.asked.find((q) => q.kind === 'below')!.query).not.toHaveProperty('strikes')
    })
  }

  it('has even prices on a round step, whatever the strikes', async () => {
    store.setRange({ kind: 'set', percent: 20 })
    await edited([option(1, 6000, 'call'), option(-2, 6005, 'call'), option(1, 6010, 'call')])
    expect(store.prices).toEqual({ low: 4800, high: 7200, count: 241, step: 10 })
  })
})

describe('what the backend says of its grids', () => {
  it('bounds the question: fewer prices and fewer dates than the page would ask', async () => {
    ticket.bounds = { prices: 50, dates: 20, values: 3000 }
    await edited(CONDOR)
    const query = ticket.asked[0].query
    expect(query.dates).toBe(20)
    // 4 legs by 20 dates leave 37 prices of the 3,000 values.
    expect(query.prices).toBeLessThanOrEqual(37)
    expect(query.prices).toBeGreaterThan(20)
    expect(store.lastDate).toBe(19)
    expect(ticket.asked[1].query.dates).toBe(20)
  })

  it('is the page own bounds where the backend does not say', async () => {
    await edited(CONDOR)
    expect(ticket.asked[0].query.dates).toBe(61)
  })

  it('names the legs held at the floor with the line that is drawn', async () => {
    await edited(CONDOR)
    expect(store.floored).toEqual([])
    store.setShift(-30)
    await pass()
    expect(store.floored).toEqual([{ expiration: FIRST, held: 2, legs: 4, floor: 1 }])
    // Without the shift its answer is gone, and the word with it.
    store.setShift(0)
    expect(store.floored).toEqual([])
  })

  it('says that a grid holds an estimate', async () => {
    await edited(CONDOR)
    expect(store.estimated).toBe(false)
    estimated = true
    await edited(left(CONDOR, 6200))
    expect(store.estimated).toBe(true)
  })
})

describe('when it asks', () => {
  it('a grid again after a new snapshot of the ticket, also when its time went back', async () => {
    await edited(CONDOR)
    await pass(20_000)
    expect(asks('plain')).toBe(1)
    // The backend was started again on the fake: its data begins at an earlier time.
    ticket.state = 'waiting'
    await pass(2000)
    ticket.tell(NOW_US - 3_600e6)
    ticket.hold = 'plain'
    ticket.state = 'current'
    ticket.snapshots += 1
    await pass()
    // At once, and the lines of before are not drawn as current until the answer.
    expect(asks('plain')).toBe(2)
    expect(store.gridState).toBe('updating')
    ticket.release()
    await pass()
    expect(store.gridState).toBe('current')
    expect(store.oddsState).toBe('current')
  })

  it('a grid again after a new snapshot of the same time', async () => {
    await edited(CONDOR)
    ticket.snapshots += 1
    await pass(5000)
    expect(asks('plain')).toBe(2)
  })

  it('a grid again soon once the ticket has no estimate any more', async () => {
    // The first grid of a new ticket often comes before the quote of every leg (seen 2026-12-16).
    estimated = true
    ticket.edit(CONDOR)
    ticket.tell(NOW_US, { estimated: true })
    await pass()
    expect(store.estimated).toBe(true)
    ticket.tell(NOW_US + 0.2e6, { estimated: true })
    await pass(2000)
    expect(asks('plain')).toBe(1) // the ticket has it still: at the pace of the refresh
    estimated = false
    ticket.tell(NOW_US + 0.4e6)
    await pass()
    expect(asks('plain')).toBe(2)
    expect(store.estimated).toBe(false)
    ticket.tell(NOW_US + 0.6e6)
    await pass(2000)
    expect(asks('plain')).toBe(2)
  })

  it('the probability again every second while the date has no values, and then not', async () => {
    await edited(CONDOR)
    ticket.empty = true
    const from = ticket.asked.length
    store.setDate(30)
    await pass(3500)
    const tries = ticket.asked.slice(from)
    expect(tries.map((q) => q.kind)).toEqual(['below', 'below', 'below', 'below'])
    expect(tries.map((q) => q.at - tries[0].at)).toEqual([0, 1000, 2000, 3000])
    ticket.empty = false
    await pass(5000)
    expect(ticket.asked.length).toBe(from + 5)
  })

  it('nothing while the panel is collapsed, and at once when it is opened', async () => {
    collapsed = true
    await edited(CONDOR)
    await pass(60_000)
    expect(ticket.asked).toEqual([])
    collapsed = false
    await pass()
    expect(kinds()).toEqual(['plain', 'below'])
    collapsed = true
    ticket.tell(NOW_US + 60e6)
    await pass(60_000)
    expect(ticket.asked.length).toBe(2)
    ticket.hold = 'plain'
    collapsed = false
    await pass()
    // The lines of before are there, and not as current ones.
    expect(store.plain).not.toBeNull()
    expect(store.gridState).toBe('updating')
    expect(store.oddsState).toBe('updating')
    ticket.hold = null
    ticket.release()
    await pass()
    expect(kinds()).toEqual(['plain', 'below', 'plain', 'below'])
    expect(store.gridState).toBe('current')
    expect(store.oddsState).toBe('current')
  })

  it('at once when it is opened, also where the market has not moved', async () => {
    await edited(CONDOR)
    collapsed = true
    await pass(1000)
    collapsed = false
    await pass()
    expect(kinds()).toEqual(['plain', 'below', 'plain', 'below'])
  })
})
