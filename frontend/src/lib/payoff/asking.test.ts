// When the payoff panel asks the backend, and what (WB-10; decision D9).
import { describe, expect, it } from 'vitest'
import type { BelowRecord } from '../api'
import { MARKET_IMPLIED, REPLICA } from '../ticket/numbers'
import {
  attempted,
  BELOW_REFRESH_MS,
  blocked,
  dueAt,
  EMPTY_RETRY_MS,
  EMPTY_TRIES,
  emptyColumns,
  ESTIMATE_RETRY_MS,
  GRID_REFRESH_MS,
  next,
  nextDue,
  questions,
  type Situation,
  wanted,
} from './asking'

const HORIZON = 'SPXW:2026-12-18'
const S: Situation = {
  hidden: false,
  collapsed: false,
  fresh: true,
  record: { id: 't1', revision: 3, counted: 4, options: 4 },
  evaluation: {
    id: 't1',
    revision: 3,
    payoff: true,
    missing: null,
    horizon: HORIZON,
    dataTimeUs: 1_000,
    estimated: false,
  },
  epoch: 1,
  prices: { low: 5700, high: 6300, count: 241, step: 2.5 },
  dates: 61,
  shown: 0,
  shift: 0,
  shifts: {},
  model: MARKET_IMPLIED,
}

const AT = { dataTimeUs: 1_000, epoch: 1 }
const kinds = (s: Situation) => questions(s).map((q) => q.kind)

describe('what is asked', () => {
  it('is the plain grid and below, and the shifted grid only with a shift', () => {
    expect(kinds(S)).toEqual(['plain', 'below'])
    expect(kinds({ ...S, shift: 3 })).toEqual(['plain', 'shifted', 'below'])
    expect(kinds({ ...S, shifts: { [HORIZON]: -2 } })).toEqual(['plain', 'shifted', 'below'])
    expect(kinds({ ...S, shifts: { [HORIZON]: 0 } })).toEqual(['plain', 'below'])
  })

  it('takes the range and the dates, and the shift only in the shifted grid', () => {
    const [plain, shifted] = questions({ ...S, shift: 3, shifts: { [HORIZON]: 5 } })
    expect(plain.query).toEqual({
      low: 5700,
      high: 6300,
      prices: 241,
      dates: 61,
      shift: 0,
      shifts: {},
      strikes: true,
    })
    expect(shifted.query).toMatchObject({ shift: 3, shifts: { [HORIZON]: 5 }, strikes: true })
  })

  it('sends below the first expiration that counts and the shown date, 0 too', () => {
    const below = questions({ ...S, shown: 0 }).find((q) => q.kind === 'below')!
    expect(below.query).toEqual({
      low: 5700,
      high: 6300,
      prices: 241,
      dates: 61,
      expiration: HORIZON,
      model: MARKET_IMPLIED,
      shown: 0,
    })
    const later = questions({ ...S, shown: 30 }).find((q) => q.kind === 'below')!
    expect(later.query).toMatchObject({ shown: 30 })
  })

  it('asks the replica at the expiration alone', () => {
    const below = questions({ ...S, model: REPLICA, shown: 30 }).find((q) => q.kind === 'below')!
    expect(below.query).toMatchObject({ dates: 1, shown: 0, model: REPLICA })
  })

  it('asks no below without an option leg that counts (stock alone)', () => {
    expect(
      kinds({
        ...S,
        record: { ...S.record!, options: 0 },
        evaluation: { ...S.evaluation!, horizon: '' },
      }),
    ).toEqual(['plain'])
  })

  it('keys a question by its ticket, its revision and its request', () => {
    const a = questions(S)[0].key
    expect(questions({ ...S }).at(0)!.key).toBe(a)
    expect(
      questions({
        ...S,
        record: { ...S.record!, revision: 4 },
        evaluation: { ...S.evaluation!, revision: 4 },
      })[0].key,
    ).not.toBe(a)
    expect(questions({ ...S, prices: { ...S.prices!, low: 5702.5 } })[0].key).not.toBe(a)
  })
})

describe('what is wanted', () => {
  const none = { ...S.record!, counted: 0, options: 0 }
  it('is nothing without a leg that counts, whatever the shift', () => {
    for (const record of [null, none]) {
      const s = { ...S, record, shift: 3 }
      expect([wanted(s, 'plain'), wanted(s, 'shifted'), wanted(s, 'below')]).toEqual([
        false,
        false,
        false,
      ])
    }
  })

  it('is the probability only with an option leg, the shifted grid only with a shift', () => {
    const stock = { ...S, record: { ...S.record!, counted: 1, options: 0 } }
    expect(wanted(stock, 'plain')).toBe(true)
    expect(wanted(stock, 'below')).toBe(false)
    expect(wanted(S, 'shifted')).toBe(false)
    expect(wanted({ ...S, shift: 3 }, 'shifted')).toBe(true)
  })

  it('is no probability once the evaluation of the record has a payoff and no horizon', () => {
    // The review of 2026-12-23: the option legs of a ticket with stock have settled. Until WP-1.8R,
    // session 3, `below` stayed wanted, was never asked, and its last answer stood as current.
    const settled = { ...S, evaluation: { ...S.evaluation!, horizon: '' } }
    expect(wanted(settled, 'below')).toBe(false)
    expect(wanted(settled, 'plain')).toBe(true)
    expect(questions(settled).map((q) => q.kind)).toEqual(['plain'])
    // Not known while the evaluation is of another revision, or has no payoff yet.
    const behind = { ...settled, record: { ...S.record!, revision: S.record!.revision + 1 } }
    expect(wanted(behind, 'below')).toBe(true)
    const unvalued = { ...S, evaluation: { ...S.evaluation!, horizon: '', payoff: false } }
    expect(wanted(unvalued, 'below')).toBe(true)
  })

  it('stays wanted while its question has to wait', () => {
    for (const s of [
      { ...S, hidden: true },
      { ...S, evaluation: null },
    ]) {
      expect(questions(s)).toEqual([])
      expect(wanted(s, 'plain')).toBe(true)
      expect(wanted(s, 'below')).toBe(true)
    }
  })
})

describe('what the figures of an answer hang on', () => {
  it('is not the column that is shown: the answer has every date', () => {
    const at = (shown: number) => questions({ ...S, shown }).find((q) => q.kind === 'below')!
    expect(at(20).key).not.toBe(at(21).key)
    expect(at(20).figures).toBe(at(21).figures)
    const replica = questions({ ...S, model: REPLICA }).find((q) => q.kind === 'below')!
    expect(replica.figures).not.toBe(at(20).figures)
  })
})

describe('nothing is asked', () => {
  it('while the page is hidden, or before its topic speaks again', () => {
    expect(blocked({ ...S, hidden: true })).toBe('hidden')
    expect(blocked({ ...S, fresh: false })).toBe('not fresh')
    expect(questions({ ...S, hidden: true })).toEqual([])
  })

  it('while the panel is collapsed (decided 2026-12-16)', () => {
    expect(blocked({ ...S, collapsed: true })).toBe('collapsed')
    expect(questions({ ...S, collapsed: true })).toEqual([])
  })

  it('without a ticket, or without a leg that counts (the grid would be 503, below 422)', () => {
    expect(blocked({ ...S, record: null })).toBe('no ticket')
    expect(blocked({ ...S, record: { ...S.record!, counted: 0 } })).toBe('nothing counts')
  })

  it('before the evaluation of the record revision has come with a payoff', () => {
    expect(blocked({ ...S, evaluation: null })).toBe('not evaluated')
    expect(blocked({ ...S, evaluation: { ...S.evaluation!, revision: 2 } })).toBe('not evaluated')
    expect(blocked({ ...S, evaluation: { ...S.evaluation!, id: 'other' } })).toBe('not evaluated')
    expect(blocked({ ...S, evaluation: { ...S.evaluation!, payoff: false } })).toBe('no payoff')
    // A leg without its IV yet: the grid would be refused (503), the payoff of the mids not.
    expect(blocked({ ...S, evaluation: { ...S.evaluation!, missing: 'no IV' } })).toBe('not priced')
    // It is what is said, also where the payoff is not there either.
    expect(
      blocked({ ...S, evaluation: { ...S.evaluation!, missing: 'no IV', payoff: false } }),
    ).toBe('not priced')
    expect(blocked(S)).toBeNull()
  })
})

describe('when a question is due', () => {
  const [plain, below] = questions(S)
  const answered = (q = plain, at = 10_000, dataTimeUs = 1_000) =>
    attempted(q, at, { dataTimeUs, epoch: 1 }, { status: null, empty: false }, undefined)

  it('is at once when its key was not the last asked', () => {
    expect(dueAt(plain, undefined, S)).toBe(0)
    expect(dueAt(plain, { ...answered(), key: 'another' }, S)).toBe(0)
    expect(next(S, {}, 0)?.kind).toBe('plain')
    expect(next(S, { plain: answered() }, 10_000)?.kind).toBe('below')
  })

  it('is a grid again 5 s after its answer, once the evaluation moved on', () => {
    expect(dueAt(plain, answered(), S)).toBe(Infinity)
    const moved = { ...S, evaluation: { ...S.evaluation!, dataTimeUs: 2_000 } }
    expect(dueAt(plain, answered(), moved)).toBe(10_000 + GRID_REFRESH_MS)
  })

  it('is at once in a new epoch, whatever the time of the data', () => {
    for (const dataTimeUs of [500, 1_000, 2_000]) {
      const again = { ...S, epoch: 2, evaluation: { ...S.evaluation!, dataTimeUs } }
      expect(dueAt(plain, answered(), again)).toBe(0)
      expect(dueAt(below, answered(below), again)).toBe(0)
    }
    // A backend that was started again may have other bounds: what it refused is asked once more.
    const refused = attempted(plain, 1, AT, { status: 422, empty: false }, undefined)
    expect(dueAt(plain, refused, { ...S, epoch: 2 })).toBe(0)
    // An earlier time in the same epoch is no move: the topic tells them in their order.
    const back = { ...S, evaluation: { ...S.evaluation!, dataTimeUs: 500 } }
    expect(dueAt(plain, answered(), back)).toBe(Infinity)
  })

  it('is a grid with an estimate after a second, once the ticket has none any more', () => {
    const held = attempted(
      plain,
      10_000,
      AT,
      { status: null, empty: false, estimated: true },
      undefined,
    )
    expect(dueAt(plain, held, S)).toBe(10_000 + ESTIMATE_RETRY_MS)
    // While the ticket has it too, the refresh is soon enough.
    const still = { ...S, evaluation: { ...S.evaluation!, estimated: true, dataTimeUs: 2_000 } }
    expect(dueAt(plain, held, still)).toBe(10_000 + GRID_REFRESH_MS)
  })

  it('is below again every 10 s, which keeps the date in use', () => {
    expect(dueAt(below, answered(below), S)).toBe(10_000 + BELOW_REFRESH_MS)
  })

  it('is below again every second while a column it reads has no values, up to 10 tries', () => {
    expect(EMPTY_TRIES).toBe(10)
    let attempt = attempted(below, 10_000, AT, { status: null, empty: true }, undefined)
    expect(dueAt(below, attempt, S)).toBe(10_000 + EMPTY_RETRY_MS)
    for (let i = 1; i < EMPTY_TRIES; i++) {
      attempt = attempted(below, 10_000, AT, { status: null, empty: true }, attempt)
    }
    expect(attempt.empty).toBe(EMPTY_TRIES)
    expect(dueAt(below, attempt, S)).toBe(10_000 + BELOW_REFRESH_MS)
    // Values came: the count starts again.
    expect(attempted(below, 1, AT, { status: null, empty: false }, attempt).empty).toBe(0)
  })

  it('is after a 503 or no answer at the next evaluation, a second after at the least', () => {
    const refused = attempted(plain, 10_000, AT, { status: 503, empty: false }, undefined)
    // On a market that stands it is asked again too, after 5 s (WP-1.8R, session 3; never, until then).
    expect(dueAt(plain, refused, S)).toBe(15_000)
    const moved = { ...S, evaluation: { ...S.evaluation!, dataTimeUs: 2_000 } }
    expect(dueAt(plain, refused, moved)).toBe(11_000)
    expect(dueAt(plain, { ...refused, status: 0 }, moved)).toBe(11_000)
  })

  it('is after a 503 or no answer on a market that stands every 5 s, six times at the most', () => {
    // The review of 2026-12-23: such a refusal was not asked again until a control was moved.
    let attempt: ReturnType<typeof attempted> | undefined
    for (let n = 1; n <= 6; n += 1) {
      attempt = attempted(plain, n * 5_000, AT, { status: n % 2 ? 503 : 0, empty: false }, attempt)
      expect(attempt.refused).toBe(n)
      expect(dueAt(plain, attempt, S)).toBe(n * 5_000 + 5_000)
    }
    attempt = attempted(plain, 35_000, AT, { status: 503, empty: false }, attempt)
    expect(dueAt(plain, attempt, S)).toBe(Infinity)
    // Once the evaluation moves it is asked as ever; an answer, or another question, counts anew.
    const moved = { ...S, evaluation: { ...S.evaluation!, dataTimeUs: 2_000 } }
    expect(dueAt(plain, attempt, moved)).toBe(36_000)
    const answered = attempted(plain, 40_000, AT, { status: null, empty: false }, attempt)
    expect(answered.refused).toBeUndefined()
    expect(attempted(below, 1, AT, { status: 503, empty: false }, attempt).refused).toBe(1)
    // A 422 is no such refusal.
    expect(attempted(plain, 1, AT, { status: 422, empty: false }, attempt).refused).toBeUndefined()
  })

  it('is never again with the same key after a 422 or a 404', () => {
    const moved = { ...S, evaluation: { ...S.evaluation!, dataTimeUs: 2_000 } }
    expect(
      dueAt(plain, attempted(plain, 1, AT, { status: 422, empty: false }, undefined), moved),
    ).toBe(Infinity)
    expect(
      dueAt(plain, attempted(plain, 1, AT, { status: 404, empty: false }, undefined), moved),
    ).toBe(Infinity)
  })

  it('a 422 of an older revision is asked again with the new one', () => {
    const refused = attempted(plain, 1, AT, { status: 422, empty: false }, undefined)
    const newer = {
      ...S,
      record: { ...S.record!, revision: 4 },
      evaluation: { ...S.evaluation!, revision: 4 },
    }
    expect(next(newer, { plain: refused }, 2)?.kind).toBe('plain')
  })

  it('the soonest of them is when the timer is set', () => {
    expect(nextDue(S, { plain: answered(), below: answered(below, 12_000) })).toBe(
      12_000 + BELOW_REFRESH_MS,
    )
    expect(nextDue({ ...S, hidden: true }, {})).toBeNull()
  })
})

describe('a column without values', () => {
  const column = (values: number[] | null) => ({
    at: '',
    values,
    reason: null,
    interpolated: false,
    low: null,
    high: null,
    unreliable: false,
    notes: [],
    assumptions: [],
  })
  const below = (columns: (number[] | null)[]): BelowRecord => ({
    model: MARKET_IMPLIED,
    version: '1',
    at: '',
    spot: 6000,
    expiration: HORIZON,
    prices: [1, 2],
    columns: columns.map(column),
  })

  it('is the expiration, or the shown date between now and it', () => {
    expect(
      emptyColumns(
        below([
          [0, 100],
          [10, 90],
          [20, 80],
        ]),
        1,
      ),
    ).toBe(false)
    expect(emptyColumns(below([[0, 100], null, [20, 80]]), 1)).toBe(true)
    expect(emptyColumns(below([[0, 100], null, [20, 80]]), 0)).toBe(false) // not read
    expect(emptyColumns(below([[0, 100], [10, 90], null]), 1)).toBe(true)
    expect(emptyColumns(below([]), 0)).toBe(true)
  })
})
