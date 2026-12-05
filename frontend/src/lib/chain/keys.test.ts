// Where a key leads in the chain's grid.
import { describe, expect, it } from 'vitest'
import { columnsOf } from './cells'
import { type Keyboard, type Position, step } from './keys'
import { Layout } from './layout'

const LIST = [
  { key: 'a', rows: 4 },
  { key: 'b', rows: 30 },
  { key: 'c', rows: 2 },
]
const COLUMNS = columnsOf(0).map((c) => c.id)

function board(open: string[], page = 10): Keyboard {
  return {
    layout: new Layout(LIST, new Set(open)),
    columns: COLUMNS,
    page,
    moneyRow: () => 12,
  }
}

const at = (key: string, row: number | null = null, column = 'strike'): Position => ({
  key,
  row,
  column,
})

describe('the keys of the grid', () => {
  it('move up and down over the rows of the list and the strike rows alike', () => {
    const open = board(['b'])
    expect(step(open, at('a'), 'ArrowDown', false)).toEqual({ to: at('b') })
    expect(step(open, at('b'), 'ArrowDown', false)).toEqual({ to: at('b', 0) })
    expect(step(open, at('b', 0, 'put.bid'), 'ArrowUp', false)).toEqual({
      to: at('b', null, 'put.bid'),
    })
    expect(step(open, at('b', 29), 'ArrowDown', false)).toEqual({ to: at('c') })
    expect(step(open, at('a'), 'ArrowUp', false)).toBeNull()
    expect(step(open, at('c'), 'ArrowDown', false)).toBeNull()
    expect(step(board([]), at('a'), 'ArrowDown', false)).toEqual({ to: at('b') })
  })

  it('move a screen with Page Up and Page Down, and to the ends with Ctrl', () => {
    const open = board(['b'])
    expect(step(open, at('b', 3), 'PageDown', false)).toEqual({ to: at('b', 13) })
    expect(step(open, at('b', 3), 'PageUp', false)).toEqual({ to: at('a') })
    expect(step(open, at('b', 25), 'PageDown', false)).toEqual({ to: at('c') })
    expect(step(open, at('b', 3), 'Home', true)).toEqual({ to: at('a') })
    expect(step(open, at('b', 3), 'End', true)).toEqual({ to: at('c') })
  })

  it('open and close an expiration from its row', () => {
    expect(step(board([]), at('b'), 'Enter', false)).toEqual({ toggle: 'b' })
    expect(step(board(['b']), at('b'), ' ', false)).toEqual({ toggle: 'b' })
    expect(step(board([]), at('b'), 'ArrowRight', false)).toEqual({ toggle: 'b' })
    expect(step(board(['b']), at('b'), 'ArrowLeft', false)).toEqual({ toggle: 'b' })
    expect(step(board([]), at('b'), 'ArrowLeft', false)).toBeNull()
    expect(step(board([]), at('b'), 'Home', false)).toBeNull()
  })

  it('lead from the row of an open expiration to its strike row at the money', () => {
    expect(step(board(['b']), at('b', null, 'call.bid'), 'ArrowRight', false)).toEqual({
      to: at('b', 12, 'call.bid'),
    })
    // The money beyond the last strike: the last row.
    expect(step(board(['c']), at('c'), 'ArrowRight', false)).toEqual({ to: at('c', 1) })
  })

  it('move by cell in a strike row, and from the first cell back to the expiration', () => {
    const open = board(['b'])
    expect(step(open, at('b', 5, 'strike'), 'ArrowRight', false)).toEqual({
      to: at('b', 5, 'iv'),
    })
    expect(step(open, at('b', 5, 'strike'), 'ArrowLeft', false)).toEqual({
      to: at('b', 5, 'call.quantity'),
    })
    expect(step(open, at('b', 5, 'put.delta'), 'ArrowRight', false)).toBeNull()
    expect(step(open, at('b', 5, 'call.delta'), 'ArrowLeft', false)).toEqual({
      to: at('b', null, 'call.delta'),
    })
    expect(step(open, at('b', 5, 'strike'), 'Home', false)).toEqual({
      to: at('b', 5, 'call.delta'),
    })
    expect(step(open, at('b', 5, 'strike'), 'End', false)).toEqual({ to: at('b', 5, 'put.delta') })
    // Enter and Space do what a click on the cell does (WB-04); the grid knows what that is.
    expect(step(open, at('b', 5, 'call.bid'), 'Enter', false)).toEqual({
      act: at('b', 5, 'call.bid'),
    })
    expect(step(open, at('b', 5, 'put.quantity'), ' ', false)).toEqual({
      act: at('b', 5, 'put.quantity'),
    })
  })

  it('do nothing from a position that the list no longer has', () => {
    expect(step(board([]), at('b', 5), 'ArrowDown', false)).toBeNull()
    expect(step(board([]), at('x'), 'ArrowDown', false)).toBeNull()
    expect(step(board(['b']), at('b'), 'a', false)).toBeNull()
  })
})
