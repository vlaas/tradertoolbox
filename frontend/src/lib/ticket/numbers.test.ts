// The probabilities column (WP-1.6; PRB-01, PRB-05; product definition 6.4): one model at a
// time, POP first, each number with its words.
import { create } from '@bufbuild/protobuf'
import { describe, expect, it } from 'vitest'
import type { MessageInitShape } from '@bufbuild/protobuf'
import {
  ProbabilityKind,
  ProbabilityLevel,
  ProbabilitySchema,
} from '../../gen/s3t/wire/v1/ticket_pb'
import {
  assumptionsOf,
  compactOf,
  fullName,
  levelCell,
  MARKET_IMPLIED,
  MODELS,
  modelName,
  modelTag,
  numbersOf,
  numberText,
  numberTitle,
  REPLICA,
  shortName,
  timesOf,
} from './numbers'

const number = (fields: MessageInitShape<typeof ProbabilitySchema>) =>
  create(ProbabilitySchema, { model: MARKET_IMPLIED, dataTimeUs: 1.7648e15, ...fields })

const { POP, P50, CVAR, EXPECTED_PL, BELOW, TOUCH } = ProbabilityKind
const { STRIKE, BREAKEVEN } = ProbabilityLevel

// As the backend lists them: the market-implied model first, then the replica.
const LIST = [
  number({ kind: POP, value: 62.43 }),
  number({ kind: EXPECTED_PL, value: -6.36 }),
  number({ kind: CVAR, value: -412.2 }),
  number({ kind: BELOW, level: 6100, levelOf: STRIKE, value: 80.1 }),
  number({ kind: TOUCH, level: 6100, levelOf: STRIKE, value: 39.9 }),
  number({ kind: BELOW, level: 5880.5, levelOf: BREAKEVEN, value: 18.25 }),
  number({ kind: TOUCH, level: 5880.5, levelOf: BREAKEVEN, value: 35 }),
  number({ model: REPLICA, kind: POP, value: 99.7 }),
  number({ model: REPLICA, kind: P50, reason: 'not computed yet' }),
  number({ model: REPLICA, kind: CVAR, value: -380 }),
]

describe('the models', () => {
  it('are switched in this order: market-implied first, the replica second', () => {
    expect(MODELS).toEqual([MARKET_IMPLIED, REPLICA])
    expect(MODELS.map(modelName)).toEqual(['Market-implied', 'Platform replica'])
  })

  it('are never mixed: a model takes its own numbers, found by name and not by place', () => {
    const replica = numbersOf([...LIST].reverse(), REPLICA)
    expect(replica.main.map((p) => [p.model, p.kind])).toEqual([
      [REPLICA, POP],
      [REPLICA, CVAR],
      [REPLICA, P50],
    ])
    expect(replica.levels).toEqual([])
    const implied = numbersOf(LIST, MARKET_IMPLIED)
    expect(implied.main.every((p) => p.model === MARKET_IMPLIED)).toBe(true)
  })

  it('POP leads, and the others keep the order of the wire', () => {
    const shuffled = [LIST[2], LIST[1], LIST[0]]
    expect(numbersOf(shuffled, MARKET_IMPLIED).main.map((p) => p.kind)).toEqual([
      POP,
      CVAR,
      EXPECTED_PL,
    ])
  })
})

describe('the levels', () => {
  it('pair below and touch at each price, rising', () => {
    const { levels } = numbersOf(LIST, MARKET_IMPLIED)
    expect(levels.map((l) => [l.level, l.of, l.below?.value, l.touch?.value])).toEqual([
      [5880.5, BREAKEVEN, 18.25, 35],
      [6100, STRIKE, 80.1, 39.9],
    ])
  })

  it('say above as the rest of 100', () => {
    const below = number({ kind: BELOW, level: 1, value: 18.25 })
    expect(levelCell(below)).toBe('18.3')
    expect(levelCell(below, true)).toBe('81.8')
    expect(levelCell(null)).toBe('—')
  })
})

describe('the text of a number', () => {
  it('of the market-implied model has one decimal', () => {
    expect(numberText(LIST[0])).toBe('62.4 %')
    expect(numberText(LIST[1])).toBe('−$6')
    expect(numberText(LIST[2])).toBe('−$412')
  })

  it("of the replica's POP is the platform's: a whole percent, and > 99.5 % above", () => {
    expect(numberText(LIST[7])).toBe('> 99.5 %')
    expect(numberText(number({ model: REPLICA, kind: POP, value: 71.6 }))).toBe('72 %')
    // What would round to 100 or to 0 is capped (the review of 2026-12-14: 99.5 was "100 %" and
    // 0.4 "0 %"). The platform was seen to write the first; the second `tt` only expects.
    const pop = (value: number) => numberText(number({ model: REPLICA, kind: POP, value }))
    expect([99.4, 99.5, 100].map(pop)).toEqual(['99 %', '> 99.5 %', '> 99.5 %'])
    expect([0.5, 0.49, 0].map(pop)).toEqual(['1 %', '< 0.5 %', '< 0.5 %'])
    expect(numberText(number({ model: REPLICA, kind: P50, value: 0.2 }))).toBe('< 0.5 %')
    // Not the market-implied model's, which has a decimal.
    expect(numberText(number({ kind: POP, value: 99.9 }))).toBe('99.9 %')
  })

  it('is empty without a value: the reason stands there', () => {
    expect(numberText(LIST[8])).toBe('')
  })

  it('names its model', () => {
    expect(fullName(LIST[0])).toBe('POP, market-implied')
    expect(fullName(LIST[9])).toBe('CVaR 5 %, platform replica')
  })
})

describe('the details of a number', () => {
  it('give its times: the data, the broker figures, the fit and its paths', () => {
    const replica = number({
      model: REPLICA,
      kind: P50,
      dataTimeUs: Date.UTC(2026, 11, 4, 15, 0, 0) * 1000,
      ivTimeUs: Date.UTC(2026, 11, 3, 20, 59, 0) * 1000,
      paths: 100000,
      seed: 7,
    })
    expect(timesOf(replica, 'America/New_York')).toEqual([
      'Data of 2026-12-04 10:00:00 ET',
      "The broker's IV figures of 2026-12-03 15:59:00 ET",
      '100,000 paths, seed 7',
    ])
    const implied = number({
      dataTimeUs: Date.UTC(2026, 11, 4, 15, 0, 0) * 1000,
      fitAtUs: Date.UTC(2026, 11, 4, 14, 59, 30) * 1000,
      notLive: 3,
    })
    expect(timesOf(implied, 'America/New_York')[1]).toBe(
      'The smile fitted with the data of 09:59:30 ET, with 3 of its quotes not confirmed since the stream came back',
    )
  })

  it('gather the assumptions of a model once each, in their order', () => {
    const a = number({ assumption: ['one', 'two'] })
    const b = number({ assumption: ['two', 'three'] })
    expect(assumptionsOf([a, b])).toEqual(['one', 'two', 'three'])
  })
})

describe('the compact row of the ticket (WP-1.7S, S3)', () => {
  it('names each number short, with the tag of its model', () => {
    expect([POP, CVAR, EXPECTED_PL, P50].map(shortName)).toEqual(['POP', 'CVaR', 'E[P/L]', 'P50'])
    expect(modelTag(MARKET_IMPLIED)).toBe('MI')
    expect(modelTag(REPLICA)).toBe('PR')
  })

  it('puts POP first and CVaR second under both models, so a switch changes the third alone', () => {
    const order = (model: string) =>
      compactOf(numbersOf(LIST, model).main).map((p) => shortName(p.kind))
    expect(order(MARKET_IMPLIED)).toEqual(['POP', 'CVaR', 'E[P/L]'])
    expect(order(REPLICA)).toEqual(['POP', 'CVaR', 'P50'])
  })

  it('gives each number a title with its whole name, why it has no value and why it is not live', () => {
    const p50 = number({ model: REPLICA, kind: P50, reason: 'not computed yet', note: ['a note'] })
    expect(numberTitle(p50, undefined, 'UTC')).toBe(
      'P50, platform replica. no value: not computed yet. a note',
    )
    const pop = number({ kind: POP, value: 62.43, estimated: true })
    expect(numberTitle(pop, 'Not live: no stream', 'UTC')).toBe(
      'POP, market-implied: 62.4 %. Not live: no stream. an input is an estimate',
    )
  })

  it('names the probability above as what it is: the rest of the one below', () => {
    const below = number({ kind: BELOW, value: 14.74, note: ['a note'] })
    expect(numberTitle(below, undefined, 'UTC')).toBe('Below, market-implied: 14.7 %. a note')
    expect(numberTitle(below, undefined, 'UTC', true)).toBe('Above, market-implied: 85.3 %. a note')
    const none = number({ kind: BELOW, reason: 'no smile' })
    expect(numberTitle(none, undefined, 'UTC', true)).toBe(
      'Above, market-implied. no value: no smile',
    )
  })
})
