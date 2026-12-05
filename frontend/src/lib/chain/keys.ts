/** The keyboard in the chain's grid (WCAG 2.1.1; plan section 8, from WP-0.8: the grid needs its
 * own answer for the keyboard).
 *
 * The grid is one stop of the Tab key, whatever it holds: a chain has hundreds of rows, and
 * six cells of each can be clicked. Inside it the arrow keys move a position, as in a tree grid: the row
 * of an expiration, or a cell of a strike row.
 *
 * | Key | On the row of an expiration | On a cell of a strike row |
 * |---|---|---|
 * | Up, Down | the item above, below | the same column of the row above, below |
 * | Page Up, Page Down | a screen of items up, down | the same |
 * | Right | closed: opens it. Open: to its strike row at the money | the cell to the right |
 * | Left | open: closes it | the cell to the left; from the first cell to the expiration's row |
 * | Home, End | | the first, the last cell of the row |
 * | Ctrl+Home, Ctrl+End | the first, the last item of the list | the same |
 * | Enter, Space | opens or closes it | what a click on the cell does (WB-04): sells one on a bid, buys one on an ask, opens the control on a quantity mark |
 *
 * The position is an expiration and a row, not a place in the page: it stays what it is when an
 * expiration above it opens or closes, and its row stays in the page while it is scrolled out of
 * view, so the focus is never lost to a scroll. */
import type { Layout } from './layout'

export interface Position {
  /** The key of the expiration. */
  key: string
  /** The strike row, or null for the row of the expiration itself. */
  row: number | null
  /** The column of a strike row, by its id; kept on the row of an expiration, for the way back. */
  column: string
}

export type Step =
  /** Move the position. */
  | { to: Position }
  /** Open or close an expiration. */
  | { toggle: string }
  /** Do what a click on the cell of a strike row does. */
  | { act: Position }
  | null

export interface Keyboard {
  layout: Layout
  /** The ids of the columns of a strike row, from left to right. */
  columns: readonly string[]
  /** Items that fit a screen. */
  page: number
  /** The strike row at the money of an open expiration. */
  moneyRow(key: string): number
}

export function step(board: Keyboard, at: Position, key: string, ctrl: boolean): Step {
  const { layout, columns } = board
  const index = layout.indexOf(at)
  if (index < 0) return null
  const segment = layout.segment(at.key)
  if (segment === undefined) return null

  const goTo = (target: number): Step => {
    const clamped = Math.max(0, Math.min(layout.count - 1, target))
    if (clamped === index) return null
    return { to: { ...layout.itemAt(clamped), column: at.column } }
  }

  switch (key) {
    case 'ArrowDown':
      return goTo(index + 1)
    case 'ArrowUp':
      return goTo(index - 1)
    case 'PageDown':
      return goTo(index + Math.max(1, board.page))
    case 'PageUp':
      return goTo(index - Math.max(1, board.page))
  }
  if (ctrl && key === 'Home') return goTo(0)
  if (ctrl && key === 'End') return goTo(layout.count - 1)

  if (at.row === null) {
    switch (key) {
      case 'Enter':
      case ' ':
        return { toggle: at.key }
      case 'ArrowRight': {
        if (!segment.open) return { toggle: at.key }
        if (segment.rows === 0) return null
        const row = Math.min(segment.rows - 1, board.moneyRow(at.key))
        return { to: { key: at.key, row, column: at.column } }
      }
      case 'ArrowLeft':
        return segment.open ? { toggle: at.key } : null
    }
    return null
  }

  const column = Math.max(0, columns.indexOf(at.column))
  const cell = (to: number): Step => (to === column ? null : { to: { ...at, column: columns[to] } })
  switch (key) {
    case 'ArrowRight':
      return cell(Math.min(columns.length - 1, column + 1))
    case 'ArrowLeft':
      return column === 0 ? { to: { key: at.key, row: null, column: at.column } } : cell(column - 1)
    case 'Home':
      return cell(0)
    case 'End':
      return cell(columns.length - 1)
    case 'Enter':
    case ' ':
      return { act: at }
  }
  return null
}
