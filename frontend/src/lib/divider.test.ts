import { describe, expect, it } from 'vitest'
import { caught } from './divider'

describe('a dragged divider', () => {
  it('is caught at its target from both sides, and nowhere else', () => {
    expect(caught(552, 540, 12)).toBe(540)
    expect(caught(528, 540, 12)).toBe(540)
    expect(caught(553, 540, 12)).toBe(553)
    expect(caught(527, 540, 12)).toBe(527)
    expect(caught(540, 540, 12)).toBe(540)
  })

  it('is not caught without a catch', () => {
    expect(caught(541, 540, 0)).toBe(541)
    expect(caught(540, 540, 0)).toBe(540)
  })
})
