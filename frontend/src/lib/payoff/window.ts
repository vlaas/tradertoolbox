/** Where the payoff's pointer window stands (WP-1.7S, S4; decided 2026-12-11, product definition
 * 6.3): beside the graph, never under what is pointed at.
 *
 * - **Left of the graph, over the chain's edge**, where the chain stands beside it: its right edge
 *   a gap left of the graph, its top at the plot's.
 * - **Above the graph** where there is no room on its left: where the areas stack.
 * - **Inside the plot, in the top corner away from the pointer**, where neither has room.
 * - **Inside the plot on the side the person chose** (`inside`), where the panel is maximised
 *   (WP-1.7, part B): the chain is hidden then, and above the graph stand the panel's own rows. On
 *   the left unless moved: a window that went from side to side with the pointer was not good to
 *   use (the owner's look of part B, 2026-12-13).
 *
 * Every place is kept inside the window. The boxes are in the window's coordinates
 * (`getBoundingClientRect`); the window is a fixed pop-up in the top layer (UI-09). */

export interface Box {
  left: number
  top: number
  width: number
  height: number
}

export interface Size {
  width: number
  height: number
}

export type Side = 'left' | 'above' | 'inside'

/** The side of the plot that a window inside it stands on. */
export type Corner = 'left' | 'right'

export interface Placed {
  left: number
  top: number
  side: Side
}

/** px between the window and what it stands beside. */
export const GAP = 4
/** px kept from the edges of the browser's window. */
export const EDGE = 4

function within(value: number, least: number, most: number): number {
  return Math.max(least, Math.min(most, value))
}

/** The place of a window of `size` beside `graph` (the plot with its labels), whose plot is
 * `plot`, in a browser window of `view`; `pointerX` is the pointer's x, null for none. `inside`:
 * inside the plot on that side, whatever room there is beside it (the maximised panel). */
export function placeWindow(
  graph: Box,
  plot: Box,
  size: Size,
  view: Size,
  pointerX: number | null,
  inside: Corner | null = null,
): Placed {
  const lowest = view.height - size.height - EDGE
  const rightmost = view.width - size.width - EDGE
  if (inside === null) {
    const left = graph.left - GAP - size.width
    if (left >= EDGE) return { left, top: within(plot.top, EDGE, lowest), side: 'left' }
    const above = graph.top - GAP - size.height
    if (above >= EDGE) {
      return { left: within(graph.left, EDGE, rightmost), top: above, side: 'above' }
    }
  }
  const right =
    inside !== null
      ? inside === 'right'
      : pointerX === null || pointerX < plot.left + plot.width / 2
  const x = right ? plot.left + plot.width - GAP - size.width : plot.left + GAP
  return {
    left: within(x, EDGE, rightmost),
    top: within(plot.top + GAP, EDGE, lowest),
    side: 'inside',
  }
}
