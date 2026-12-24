/** The drag of a row by its handle (WP-1.8, part 5; decided 2026-12-23, P6). One of these for a list of
 * rows: the handle gives it the pointer's press, and it says where a line is to be drawn and, at the
 * end, before which row the row was let go. It changes nothing itself.
 *
 * - The pointer is captured by the handle, as the divider's is, so the drag goes on outside the rows.
 * - Near the edge of the area the rows scroll on, also while the pointer rests; where the area does not
 *   scroll (the areas stacked) the page does.
 * - Where the row would land is looked at in every frame: another window can edit the list meanwhile.
 * - Esc, a lost capture and a window that loses the pointer end it, and nothing is moved. So does a row
 *   that goes while it is dragged, because another window takes it away: a handle that has left the
 *   document hears no end of the pointer, so that is looked at in every frame too (WP-1.8R). */
import { landing } from './reorder'

/** px from an edge within which the area scrolls on, and px a frame. */
const EDGE = 24
const SPEED = 6

export interface Rows {
  /** What holds the rows and the line; its place is the line's origin. */
  holder: () => HTMLElement | undefined
  /** The rows in their order. */
  rows: () => readonly HTMLElement[]
  /** The key of a row. */
  keyOf: (row: HTMLElement) => string
  /** The row was let go before another one; null for the end. Not called where it stands already. */
  dropped: (key: string, before: string | null) => void
}

export class RowDrag {
  /** The key of the row that is dragged; null for none. */
  key = $state<string | null>(null)
  /** px from the top of the holder's content where the row would land; null where it would not move. */
  line = $state<number | null>(null)
  private readonly list: Rows
  private before: string | null = null
  private y = 0
  private frame = 0
  private end: (() => void) | null = null

  constructor(list: Rows) {
    this.list = list
  }

  /** The press on the handle of a row. */
  down(event: PointerEvent, key: string): void {
    if (event.button !== 0 || this.key !== null) return
    const handle = event.currentTarget as HTMLElement
    event.preventDefault()
    handle.setPointerCapture(event.pointerId)
    this.key = key
    this.y = event.clientY
    const move = (e: PointerEvent) => {
      this.y = e.clientY
    }
    const up = () => {
      this.look()
      this.finish(true)
    }
    const lost = () => this.finish(false)
    const escape = (e: KeyboardEvent) => {
      if (e.key !== 'Escape') return
      e.preventDefault()
      e.stopPropagation()
      this.finish(false)
    }
    handle.addEventListener('pointermove', move)
    handle.addEventListener('pointerup', up)
    handle.addEventListener('pointercancel', lost)
    handle.addEventListener('lostpointercapture', lost)
    addEventListener('keydown', escape, true)
    this.end = () => {
      handle.removeEventListener('pointermove', move)
      handle.removeEventListener('pointerup', up)
      handle.removeEventListener('pointercancel', lost)
      handle.removeEventListener('lostpointercapture', lost)
      removeEventListener('keydown', escape, true)
      cancelAnimationFrame(this.frame)
      if (handle.hasPointerCapture(event.pointerId)) handle.releasePointerCapture(event.pointerId)
    }
    const step = () => {
      if (!handle.isConnected) {
        this.finish(false)
        return
      }
      this.scroll()
      this.look()
      this.frame = requestAnimationFrame(step)
    }
    this.frame = requestAnimationFrame(step)
  }

  /** Ends without a move: also when what holds the rows goes. */
  close(): void {
    this.finish(false)
  }

  private finish(drop: boolean): void {
    const { key, line, before } = this
    if (key === null) return
    this.key = null
    this.line = null
    this.end?.()
    this.end = null
    if (drop && line !== null) this.list.dropped(key, before)
  }

  /** Where the row would land now. */
  private look(): void {
    const holder = this.list.holder()
    const rows = this.list.rows()
    if (!holder || rows.length === 0) {
      this.line = null
      return
    }
    const places = rows.map((row) => row.getBoundingClientRect())
    const at = landing(
      places.map((place) => place.top + place.height / 2),
      this.y,
    )
    const own = rows.findIndex((row) => this.list.keyOf(row) === this.key)
    this.before = at < rows.length ? this.list.keyOf(rows[at]) : null
    if (own < 0 || at === own || at === own + 1) {
      this.line = null // where it stands
      return
    }
    const edge = at < rows.length ? places[at].top : places[rows.length - 1].bottom
    this.line = edge - holder.getBoundingClientRect().top + holder.scrollTop
  }

  private scroll(): void {
    const area = this.area()
    if (!area) return
    const page = area === document.scrollingElement
    const { top, bottom } = page ? { top: 0, bottom: innerHeight } : area.getBoundingClientRect()
    const by = this.y < top + EDGE ? -SPEED : this.y > bottom - EDGE ? SPEED : 0
    if (by === 0) return
    area.scrollTop += by
  }

  /** The nearest area around the rows that scrolls; the holder can be it. */
  private area(): Element | null {
    let at: HTMLElement | null = this.list.holder() ?? null
    while (at !== null) {
      if (at.scrollHeight > at.clientHeight && /auto|scroll/.test(getComputedStyle(at).overflowY)) {
        return at
      }
      at = at.parentElement
    }
    return document.scrollingElement
  }
}
