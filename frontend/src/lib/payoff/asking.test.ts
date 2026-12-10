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
  GRID_REFRESH_MS,
  next,
  nextDue,
  questions,
  type Situation,
} from './asking'

const HORIZON = 'SPXW:2026-12-18'
const S: Situation = {
  hidden: false,
  fresh: true,
  record: { id: 't1', revision: 3, counted: 4, options: 4 },
  evaluation: {
    id: 't1',
    revision: 3,
    payoff: true,
    priced: true,
    horizon: HORIZON,
    dataTimeUs: 1_000,
  },
  prices: { low: 5700, high: 6300, count: 241, step: 2.5 },
  dates: 61,
  shown: 0,
  shift: 0,
  shifts: {},
  model: MARKET_IMPLIED,
}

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
    })
    expect(shifted.query).toMatchObject({ shift: 3, shifts: { [HORIZON]: 5 } })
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

describe('nothing is asked', () => {
  it('while the page is hidden, or before its topic speaks again', () => {
    expect(blocked({ ...S, hidden: true })).toBe('hidden')
    expect(blocked({ ...S, fresh: false })).toBe('not fresh')
    expect(questions({ ...S, hidden: true })).toEqual([])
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
    expect(blocked({ ...S, evaluation: { ...S.evaluation!, priced: false } })).toBe('not priced')
    expect(blocked(S)).toBeNull()
  })
})

describe('when a question is due', () => {
  const [plain, below] = questions(S)
  const answered = (q = plain, at = 10_000, dataTimeUs = 1_000) =>
    attempted(q, at, dataTimeUs, { status: null, empty: false }, undefined)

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

  it('is below again every 10 s, which keeps the date in use', () => {
    expect(dueAt(below, answered(below), S)).toBe(10_000 + BELOW_REFRESH_MS)
  })

  it('is below again every second while a column it reads has no values, up to 20 tries', () => {
    let attempt = attempted(below, 10_000, 1_000, { status: null, empty: true }, undefined)
    expect(dueAt(below, attempt, S)).toBe(10_000 + EMPTY_RETRY_MS)
    for (let i = 1; i < EMPTY_TRIES; i++) {
      attempt = attempted(below, 10_000, 1_000, { status: null, empty: true }, attempt)
    }
    expect(attempt.empty).toBe(EMPTY_TRIES)
    expect(dueAt(below, attempt, S)).toBe(10_000 + BELOW_REFRESH_MS)
    // Values came: the count starts again.
    expect(attempted(below, 1, 1, { status: null, empty: false }, attempt).empty).toBe(0)
  })

  it('is after a 503 or no answer at the next evaluation, a second after at the least', () => {
    const refused = attempted(plain, 10_000, 1_000, { status: 503, empty: false }, undefined)
    expect(dueAt(plain, refused, S)).toBe(Infinity)
    const moved = { ...S, evaluation: { ...S.evaluation!, dataTimeUs: 2_000 } }
    expect(dueAt(plain, refused, moved)).toBe(11_000)
    expect(dueAt(plain, { ...refused, status: 0 }, moved)).toBe(11_000)
  })

  it('is never again with the same key after a 422 or a 404', () => {
    const moved = { ...S, evaluation: { ...S.evaluation!, dataTimeUs: 2_000 } }
    expect(
      dueAt(plain, attempted(plain, 1, 1, { status: 422, empty: false }, undefined), moved),
    ).toBe(Infinity)
    expect(
      dueAt(plain, attempted(plain, 1, 1, { status: 404, empty: false }, undefined), moved),
    ).toBe(Infinity)
  })

  it('a 422 of an older revision is asked again with the new one', () => {
    const refused = attempted(plain, 1, 1, { status: 422, empty: false }, undefined)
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
