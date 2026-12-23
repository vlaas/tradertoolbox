// Another order of rows (WP-1.8, part 5, P6): by keys, one place or before another row.
import { describe, expect, it } from 'vitest'
import { landing, moveBy, putBefore } from './reorder'

const KEYS = ['a', 'b', 'c', 'd']

describe('a row put before another', () => {
  it('goes up, down and to the end', () => {
    expect(putBefore(KEYS, 'd', 'a')).toEqual(['d', 'a', 'b', 'c'])
    expect(putBefore(KEYS, 'a', 'd')).toEqual(['b', 'c', 'a', 'd'])
    expect(putBefore(KEYS, 'b', null)).toEqual(['a', 'c', 'd', 'b'])
  })

  it('is no change where it stands already, and where a row is gone', () => {
    expect(putBefore(KEYS, 'b', 'b')).toBeNull()
    expect(putBefore(KEYS, 'b', 'c')).toBeNull()
    expect(putBefore(KEYS, 'd', null)).toBeNull()
    expect(putBefore(KEYS, 'x', 'a')).toBeNull()
    expect(putBefore(KEYS, 'a', 'x')).toBeNull()
  })
})

describe('a row moved by places', () => {
  it('stops at the ends', () => {
    expect(moveBy(KEYS, 'b', 1)).toEqual(['a', 'c', 'b', 'd'])
    expect(moveBy(KEYS, 'b', -1)).toEqual(['b', 'a', 'c', 'd'])
    expect(moveBy(KEYS, 'a', -1)).toBeNull()
    expect(moveBy(KEYS, 'd', 1)).toBeNull()
    expect(moveBy(KEYS, 'x', 1)).toBeNull()
  })
})

describe('where a row lands', () => {
  it('is before the first row whose middle is below the pointer', () => {
    const middles = [12, 36, 60]
    expect([0, 11, 12, 35, 59, 60, 500].map((y) => landing(middles, y))).toEqual([
      0, 0, 1, 1, 2, 3, 3,
    ])
  })
})
