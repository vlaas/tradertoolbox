// Where the payoff's pointer window stands (WP-1.7S, S4).
import { describe, expect, it } from 'vitest'
import { EDGE, GAP, placeWindow } from './window'

const SIZE = { width: 300, height: 170 }

describe('the place of the pointer window', () => {
  it('stands left of the graph, at the top of its plot, where the chain stands beside', () => {
    // 1440 by 900 (measured 2026-12-12): the graph from x 557, its plot from 621 and y 468.
    const graph = { left: 557, top: 468, width: 866, height: 392 }
    const plot = { left: 621, top: 468, width: 802, height: 374 }
    expect(placeWindow(graph, plot, SIZE, { width: 1440, height: 900 }, 900)).toEqual({
      left: 557 - GAP - SIZE.width,
      top: 468,
      side: 'left',
    })
    // A plot low in the window: kept inside it.
    expect(
      placeWindow(
        { ...graph, top: 800 },
        { ...plot, top: 800 },
        SIZE,
        { width: 1440, height: 900 },
        900,
      ).top,
    ).toBe(900 - SIZE.height - EDGE)
  })

  it('stands above the graph where it has no room on its left', () => {
    // 800 by 560, the areas stacked: the graph from x 7.
    const graph = { left: 7, top: 400, width: 786, height: 248 }
    const plot = { left: 71, top: 400, width: 712, height: 230 }
    expect(placeWindow(graph, plot, SIZE, { width: 800, height: 560 }, 300)).toEqual({
      left: 7,
      top: 400 - GAP - SIZE.height,
      side: 'above',
    })
  })

  it('stands inside the plot, away from the pointer, where neither has room', () => {
    const graph = { left: 7, top: 60, width: 786, height: 248 }
    const plot = { left: 71, top: 60, width: 712, height: 230 }
    const view = { width: 800, height: 560 }
    const right = placeWindow(graph, plot, SIZE, view, 200)
    expect(right).toEqual({ left: 71 + 712 - GAP - SIZE.width, top: 60 + GAP, side: 'inside' })
    expect(placeWindow(graph, plot, SIZE, view, 700)).toEqual({
      left: 71 + GAP,
      top: 60 + GAP,
      side: 'inside',
    })
    expect(placeWindow(graph, plot, SIZE, view, null).left).toBe(right.left)
    // A plot scrolled above the window's top: the window stays inside it.
    expect(placeWindow({ ...graph, top: -100 }, { ...plot, top: -100 }, SIZE, view, 200).top).toBe(
      EDGE,
    )
  })
})
