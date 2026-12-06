// Where the items of the chain's list lie, what is in view, and the topic that states it.
import { describe, expect, it } from 'vitest'
import {
  boundsOf,
  HEAD,
  Layout,
  LIST_ROW,
  MOST_LISTED,
  MOST_STRIKES,
  MOST_WINDOWS,
  STRIKE_ROW,
  topicOf,
  viewOf,
} from './layout'

const LIST = [
  { key: 'a', rows: 4 },
  { key: 'b', rows: 300 },
  { key: 'c', rows: 2 },
  { key: 'd', rows: 5 },
]

describe('the layout of the list', () => {
  it('is a row per expiration while none is open', () => {
    const layout = new Layout(LIST, new Set())
    expect(layout.count).toBe(4)
    expect(layout.total).toBe(4 * LIST_ROW)
    expect(layout.itemAt(2)).toEqual({ key: 'c', row: null })
    expect(layout.offsetOf(2)).toBe(2 * LIST_ROW)
    expect(layout.sizeOf(2)).toBe(LIST_ROW)
    expect(layout.indexOf({ key: 'd', row: null })).toBe(3)
    expect(layout.indexOf({ key: 'd', row: 0 })).toBe(-1)
    expect(layout.indexOf({ key: 'x', row: null })).toBe(-1)
  })

  it('puts the head and the strike rows of an open expiration under each other', () => {
    const layout = new Layout(LIST, new Set(['b', 'd']))
    expect(layout.count).toBe(4 + 300 + 5)
    expect(layout.total).toBe(2 * LIST_ROW + 2 * HEAD + 305 * STRIKE_ROW)
    expect(layout.segment('b')).toMatchObject({ first: 1, offset: LIST_ROW, rows: 300 })
    expect(layout.segment('a')).toMatchObject({ open: false, rows: 0 })
    expect(layout.itemAt(1)).toEqual({ key: 'b', row: null })
    expect(layout.itemAt(2)).toEqual({ key: 'b', row: 0 })
    expect(layout.itemAt(301)).toEqual({ key: 'b', row: 299 })
    expect(layout.itemAt(302)).toEqual({ key: 'c', row: null })
    expect(layout.itemAt(layout.count - 1)).toEqual({ key: 'd', row: 4 })
    expect(layout.sizeOf(1)).toBe(HEAD)
    expect(layout.sizeOf(2)).toBe(STRIKE_ROW)
    expect(layout.offsetOf(2)).toBe(LIST_ROW + HEAD)
    expect(layout.offsetOf(12)).toBe(LIST_ROW + HEAD + 10 * STRIKE_ROW)
    expect(layout.offsetOf(302)).toBe(LIST_ROW + HEAD + 300 * STRIKE_ROW)
    expect(layout.indexOf({ key: 'b', row: 10 })).toBe(12)
    expect(layout.indexOf({ key: 'b', row: 300 })).toBe(-1)
    // Every index leads to its item and back.
    for (let i = 0; i < layout.count; i++) expect(layout.indexOf(layout.itemAt(i))).toBe(i)
  })

  it('names the segments that reach into a stretch', () => {
    const layout = new Layout(LIST, new Set(['b']))
    const keys = (top: number, bottom: number) => layout.between(top, bottom).map((s) => s.key)
    expect(keys(0, 1)).toEqual(['a'])
    expect(keys(0, LIST_ROW)).toEqual(['a'])
    expect(keys(0, LIST_ROW + 1)).toEqual(['a', 'b'])
    expect(keys(LIST_ROW, LIST_ROW + 10)).toEqual(['b'])
    expect(keys(layout.total - 1, layout.total + 500)).toEqual(['d'])
    expect(keys(layout.total, layout.total + 500)).toEqual([])
  })
})

describe('what is in view', () => {
  it('is the rows of the list while nothing is open', () => {
    const layout = new Layout(LIST, new Set())
    expect(viewOf(layout, 0, 70)).toEqual({ listed: ['a', 'b', 'c'], windows: [] })
    expect(viewOf(layout, LIST_ROW, 60)).toEqual({ listed: ['b', 'c'], windows: [] })
  })

  it('is the strike rows below the head of an open expiration', () => {
    const layout = new Layout(LIST, new Set(['b']))
    // From the top: the row of a, the head of b, and what is left of the height in rows.
    const height = LIST_ROW + HEAD + 3 * STRIKE_ROW + 5
    expect(viewOf(layout, 0, height)).toEqual({
      listed: ['a', 'b'],
      windows: [{ key: 'b', from: 0, to: 4 }],
    })
    // Scrolled into the strikes: the head stays and covers the rows under it.
    const top = LIST_ROW + HEAD + 100 * STRIKE_ROW
    expect(viewOf(layout, top, HEAD + 10 * STRIKE_ROW)).toEqual({
      listed: ['b'],
      windows: [{ key: 'b', from: 102, to: 112 }],
    })
    // The last rows, and the list after them.
    const end = LIST_ROW + HEAD + 300 * STRIKE_ROW
    expect(viewOf(layout, end - HEAD - 2 * STRIKE_ROW, HEAD + 2 * STRIKE_ROW + LIST_ROW)).toEqual({
      listed: ['b', 'c'],
      windows: [{ key: 'b', from: 298, to: 300 }],
    })
    // Only the head fits: no strike row is in view.
    expect(viewOf(layout, LIST_ROW, HEAD)).toEqual({ listed: ['b'], windows: [] })
  })

  it('keeps the bounds of the topic, with what is nearest the middle', () => {
    const many = Array.from({ length: 60 }, (_, i) => ({ key: `k${i}`, rows: 2 }))
    const closed = new Layout(many, new Set())
    const tall = viewOf(closed, 0, 60 * LIST_ROW)
    expect(tall.listed).toHaveLength(MOST_LISTED)
    expect(tall.listed[0]).toBe('k10')
    expect(tall.listed.at(-1)).toBe('k49')

    const open = new Layout(many, new Set(many.map((m) => m.key)))
    const each = HEAD + 2 * STRIKE_ROW
    const wide = viewOf(open, 0, 12 * each)
    expect(wide.windows).toHaveLength(MOST_WINDOWS)
    expect(wide.windows.map((w) => w.key)).toEqual(['k2', 'k3', 'k4', 'k5', 'k6', 'k7', 'k8', 'k9'])

    const long = new Layout([{ key: 'z', rows: 500 }], new Set(['z']))
    const [window] = viewOf(long, HEAD + 100 * STRIKE_ROW, HEAD + 200 * STRIKE_ROW).windows
    expect(window.to - window.from).toBe(MOST_STRIKES)
    // The middle of the view is at row 201: 60 rows each side of it.
    expect(window).toEqual({ key: 'z', from: 141, to: 261 })
  })

  it("keeps the bounds that the head of the chain states, which are the backend's settings", () => {
    // The review of 2026-12-05: with `most_strikes = 60` every view of the page's 120 was refused.
    const bounds = boundsOf({ mostWindows: 3, mostStrikes: 61, mostListed: 5 })
    expect(bounds).toEqual({ windows: 3, strikes: 61, listed: 5 })
    const many = Array.from({ length: 60 }, (_, i) => ({ key: `k${i}`, rows: 2 }))
    const closed = new Layout(many, new Set())
    expect(viewOf(closed, 0, 60 * LIST_ROW, 0, bounds).listed).toEqual([
      'k27',
      'k28',
      'k29',
      'k30',
      'k31',
    ])
    const open = new Layout(many, new Set(many.map((m) => m.key)))
    const each = HEAD + 2 * STRIKE_ROW
    expect(viewOf(open, 0, 12 * each, 0, bounds).windows.map((w) => w.key)).toEqual([
      'k4',
      'k5',
      'k6',
    ])
    const long = new Layout([{ key: 'z', rows: 500 }], new Set(['z']))
    const view = [HEAD + 100 * STRIKE_ROW, HEAD + 200 * STRIKE_ROW] as const
    // The middle of the view is at row 201: 30 rows above it, and 61 in all. Also with a margin.
    expect(viewOf(long, ...view, 0, bounds).windows).toEqual([{ key: 'z', from: 171, to: 232 }])
    expect(viewOf(long, ...view, 1, bounds).windows).toEqual([{ key: 'z', from: 171, to: 232 }])
    // A head that states none (a backend from before): the constants.
    expect(boundsOf({ mostWindows: 0, mostStrikes: 0, mostListed: 0 })).toEqual({
      windows: MOST_WINDOWS,
      strikes: MOST_STRIKES,
      listed: MOST_LISTED,
    })
    expect(boundsOf(null).strikes).toBe(MOST_STRIKES)
  })
})

describe('a margin of rows beyond the view', () => {
  const layout = new Layout(LIST, new Set(['b', 'd']))
  const base = LIST_ROW + HEAD
  const view = HEAD + 10 * STRIKE_ROW

  it('widens the window of an expiration by that many views each way', () => {
    const top = base + 100 * STRIKE_ROW
    // Without it: the ten rows below the head.
    expect(viewOf(layout, top, view).windows).toEqual([{ key: 'b', from: 102, to: 112 }])
    // With one view: from a view above the top of the view, the rows under the head with them,
    // to a view below its bottom. The view is 12 rows high.
    expect(viewOf(layout, top, view, 1)).toEqual({
      listed: ['b'],
      windows: [{ key: 'b', from: 88, to: 124 }],
    })
    expect(viewOf(layout, top, view, 0.5).windows).toEqual([{ key: 'b', from: 94, to: 118 }])
  })

  it('ends with the expiration, and asks no row of the list more', () => {
    expect(viewOf(layout, 0, LIST_ROW + HEAD + 3 * STRIKE_ROW, 1)).toEqual({
      listed: ['a', 'b'],
      windows: [{ key: 'b', from: 0, to: 10 }],
    })
  })

  it('reaches into an open expiration that is not in view yet', () => {
    const end = base + 300 * STRIKE_ROW
    // The last rows of b are in view; c and the head of d follow below the view. The view is
    // six rows high: twelve rows of b, and what of d lies within a view below.
    const top = end - HEAD - 4 * STRIKE_ROW
    const height = HEAD + 4 * STRIKE_ROW
    expect(viewOf(layout, top, height).windows).toEqual([{ key: 'b', from: 296, to: 300 }])
    const wide = viewOf(layout, top, height, 1)
    expect(wide.listed).toEqual(['b'])
    expect(wide.windows).toEqual([
      { key: 'b', from: 288, to: 300 },
      { key: 'd', from: 0, to: 3 },
    ])
  })

  it('stays within the strikes of a window, around the middle of the view', () => {
    const long = new Layout([{ key: 'z', rows: 500 }], new Set(['z']))
    const [window] = viewOf(long, HEAD + 200 * STRIKE_ROW, HEAD + 60 * STRIKE_ROW, 1).windows
    expect(window.to - window.from).toBe(MOST_STRIKES)
    // The middle of the view is at row 231.
    expect(window).toEqual({ key: 'z', from: 171, to: 291 })
  })
})

describe('the topic of a view', () => {
  const strikes: Record<string, Float64Array> = { b: Float64Array.of(590, 595, 600, 602.5, 605) }

  it('states the windows by their strikes, the listed keys and the extras', () => {
    const view = {
      listed: ['a', 'b'],
      windows: [
        { key: 'b', from: 1, to: 4 },
        { key: 'c', from: 0, to: 2 },
      ],
    }
    const asked = topicOf('SPX', view, (key) => strikes[key], true)
    expect(asked.topic).toMatchObject({
      underlying: 'SPX',
      listed: ['a', 'b'],
      extras: true,
      window: [{ expiration: 'b', low: 595, high: 602.5 }],
    })
    // The table of c has not come: no window for it yet.
    expect([...asked.windows]).toEqual([['b', { low: 595, high: 602.5 }]])
    expect(topicOf('SPX', { listed: [], windows: [] }, () => undefined, false).topic).toMatchObject(
      { underlying: 'SPX', window: [], listed: [], extras: false },
    )
  })

  it('leaves out a window of rows that the table does not have', () => {
    const view = { listed: [], windows: [{ key: 'b', from: 3, to: 9 }] }
    expect(topicOf('SPX', view, (key) => strikes[key], false).topic.window).toEqual([])
  })
})
