// Which panels the person has collapsed, as kept in the browser (WP-1.7S, S5 changed).
import { describe, expect, it } from 'vitest'
import { collapsedOf, NONE } from './collapse'

describe('the kept collapse of the panels', () => {
  it('reads what was kept', () => {
    expect(collapsedOf('{"ticket":true,"probabilities":false,"payoff":true}')).toEqual({
      ticket: true,
      probabilities: false,
      payoff: true,
    })
  })

  it('opens what is missing or not a true boolean', () => {
    expect(collapsedOf('{"ticket":"yes","payoff":1}')).toEqual(NONE)
    expect(collapsedOf('{"probabilities":true}')).toEqual({ ...NONE, probabilities: true })
  })

  it('collapses nothing for nothing kept, junk, or another shape', () => {
    expect(collapsedOf(null)).toEqual(NONE)
    expect(collapsedOf('not json')).toEqual(NONE)
    expect(collapsedOf('null')).toEqual(NONE)
    expect(collapsedOf('[true]')).toEqual(NONE)
  })
})
