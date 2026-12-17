/** The canvas of the payoff graph (WP-1.7; decision D1, the owner, 2026-12-10: an own canvas).
 * It draws what has no text: the band of the expected move, the grid lines, the areas of profit
 * and loss under the line at expiry, the verticals of the strikes, the breakevens and the price,
 * and the three lines. Every text, the pointer line and the edge marks are DOM above it
 * (`PayoffGraph.svelte`), so that they keep their contrast and can be read.
 *
 * The three lines are told apart by width and dash, not by colour alone (decision D2): at expiry
 * thin and solid, the selected date thick and solid on top, now dashed. Lines and areas may use
 * the semantic colours; text may not (UI-06). */
import { type Axis, xOf, yOf } from './scale'

/** A line of the graph: the values of one row of an answer over the prices of that same answer. Two
 * answers have different prices once the strikes are among them (WP-1.7R, part 2), so the values of
 * one are never drawn over the prices of another. */
export interface Line {
  prices: readonly number[]
  values: readonly number[]
}

export interface Picture {
  /** CSS px. */
  width: number
  height: number
  /** The price axis. */
  low: number
  high: number
  axis: Axis
  expiry: Line | null
  date: Line | null
  now: Line | null
  band: { low: number; high: number } | null
  strikes: readonly number[]
  breakevens: readonly number[]
  spot: number | null
  /** Values at which a grid line is drawn. */
  yTicks: readonly number[]
  /** The lines are of an older answer, or not live: drawn faint. */
  muted: boolean
}

/** The colours of the theme, read from the custom properties of the page. */
export interface Colours {
  fg: string
  muted: string
  accent: string
  profit: string
  loss: string
  grid: string
  border: string
  range: string
  selection: string
  atm: string
}

const NAMES: Record<keyof Colours, string> = {
  fg: '--fg',
  muted: '--muted',
  accent: '--accent',
  profit: '--profit',
  loss: '--loss',
  grid: '--grid',
  border: '--border',
  range: '--range',
  selection: '--selection',
  atm: '--atm',
}

/** The colours of the theme as they apply at an element. */
export function coloursAt(element: Element): Colours {
  const style = getComputedStyle(element)
  const found = {} as Colours
  for (const [key, name] of Object.entries(NAMES) as [keyof Colours, string][]) {
    found[key] = style.getPropertyValue(name).trim() || '#888'
  }
  return found
}

/** The widths and dashes of the three lines (decision D2). */
export const STROKES = {
  expiry: { width: 1.5, dash: [] as number[] },
  date: { width: 2.5, dash: [] as number[] },
  now: { width: 1.5, dash: [6, 3] },
} as const

export function draw(ctx: CanvasRenderingContext2D, p: Picture, c: Colours): void {
  const { width: w, height: h } = p
  ctx.clearRect(0, 0, w, h)
  if (!(p.high > p.low) || w <= 0 || h <= 0) return
  const x = (price: number) => xOf(price, p.low, p.high, w)
  const y = (value: number) => yOf(value, p.axis, h)

  ctx.save()
  ctx.beginPath()
  ctx.rect(0, 0, w, h)
  ctx.clip()

  // The band of the expected move.
  if (p.band !== null) {
    ctx.fillStyle = c.range
    const left = Math.max(0, x(p.band.low))
    const right = Math.min(w, x(p.band.high))
    if (right > left) ctx.fillRect(left, 0, right - left, h)
  }

  // The grid lines of the values.
  ctx.lineWidth = 1
  ctx.setLineDash([])
  ctx.strokeStyle = c.grid
  for (const v of p.yTicks) vertical(ctx, null, Math.round(y(v)) + 0.5, w)

  const zero = y(0)
  const fade = p.muted ? 0.45 : 1

  // The areas of profit and loss under the line at expiry.
  if (p.expiry !== null && p.expiry.prices.length > 1) {
    const { prices, values } = p.expiry
    for (const [sign, colour] of [
      [1, c.profit],
      [-1, c.loss],
    ] as const) {
      ctx.beginPath()
      ctx.moveTo(x(prices[0]), zero)
      values.forEach((v, i) =>
        ctx.lineTo(x(prices[i]), y(sign > 0 ? Math.max(v, 0) : Math.min(v, 0))),
      )
      ctx.lineTo(x(prices[prices.length - 1]), zero)
      ctx.closePath()
      ctx.globalAlpha = 0.2 * fade
      ctx.fillStyle = colour
      ctx.fill()
    }
    ctx.globalAlpha = 1
  }

  // Zero.
  ctx.strokeStyle = c.muted
  ctx.lineWidth = 1
  vertical(ctx, null, Math.round(zero) + 0.5, w)

  // The verticals: strikes dashed, breakevens dotted, the price solid.
  ctx.strokeStyle = c.border
  ctx.setLineDash([3, 3])
  for (const k of p.strikes) vertical(ctx, Math.round(x(k)) + 0.5, null, h)
  ctx.strokeStyle = c.selection
  ctx.setLineDash([2, 4])
  for (const b of p.breakevens) vertical(ctx, Math.round(x(b)) + 0.5, null, h)
  if (p.spot !== null) {
    ctx.strokeStyle = c.atm
    ctx.setLineDash([])
    vertical(ctx, Math.round(x(p.spot)) + 0.5, null, h)
  }

  // The lines: now first, the expiry over it, the date on top.
  ctx.globalAlpha = fade
  line(ctx, p.now, x, y, c.muted, STROKES.now)
  line(ctx, p.expiry, x, y, c.fg, STROKES.expiry)
  line(ctx, p.date, x, y, c.accent, STROKES.date)
  ctx.globalAlpha = 1
  ctx.restore()
}

/** A line across (`at` null: from 0 to `to` at the height `y`) or down (at `x`, from 0 to `to`). */
function vertical(
  ctx: CanvasRenderingContext2D,
  x: number | null,
  y: number | null,
  to: number,
): void {
  ctx.beginPath()
  if (x !== null) {
    ctx.moveTo(x, 0)
    ctx.lineTo(x, to)
  } else if (y !== null) {
    ctx.moveTo(0, y)
    ctx.lineTo(to, y)
  }
  ctx.stroke()
}

function line(
  ctx: CanvasRenderingContext2D,
  drawn: Line | null,
  x: (p: number) => number,
  y: (v: number) => number,
  colour: string,
  stroke: { width: number; dash: readonly number[] },
): void {
  if (drawn === null || drawn.prices.length === 0) return
  const { prices, values } = drawn
  ctx.beginPath()
  values.forEach((v, i) =>
    i === 0 ? ctx.moveTo(x(prices[i]), y(v)) : ctx.lineTo(x(prices[i]), y(v)),
  )
  ctx.strokeStyle = colour
  ctx.lineWidth = stroke.width
  ctx.lineJoin = 'round'
  ctx.setLineDash([...stroke.dash])
  ctx.stroke()
  ctx.setLineDash([])
}
