/** Where everything of the chain's list lies (WB-01), and what of it is in view (SUB-05).
 *
 * The list is one column of items: the row of every expiration, and under an open expiration the
 * titles of its strike columns and a row per strike. Every item has an exact height, so the place
 * of each is arithmetic: nothing is measured in the page.
 *
 * - A closed expiration is one item: its row.
 * - An open expiration is its head (its row and the titles of the strike columns, one item) and
 *   its strike rows. The head stays in view while its strikes scroll; a strike row under it is
 *   not in view.
 *
 * **The page states what it has in view and nothing else** (channel.proto, `ChainTopic`;
 * WP-1.4D): a window per open expiration with strike rows in view, by the strikes of the first
 * and the last of them, and the key of every expiration whose own row is in view. The bounds of
 * the topic hold here: so many windows of so many strikes and so many keys at most, those
 * nearest the middle of the view. **The bounds are the backend's settings, and the head of the
 * chain states them** (`ChainHead.most_windows`, `most_strikes`, `most_listed`; WP-1.5R: they
 * were constants here, and with other settings every view was refused). The constants below
 * hold only where a head states none.
 *
 * **A margin of rows beyond the view** (the owner, 2026-12-04; `ChainHead.margin_views`, the
 * backend's setting, which knows the broker's budget): the windows reach that many views further
 * up and down, so that a scroll shows values at once and a row that just left is not forgotten.
 * The margin widens the strike windows only, within their 120 strikes; the rows of the expiration
 * list are stated as they are in view. Without a margin exactly the rows in view are stated. */
import { create } from '@bufbuild/protobuf'
import { type ChainTopic, ChainTopicSchema } from '../../gen/s3t/wire/v1/channel_pb'
import type { Range } from './book'

/** Heights in px. The styles take them from here (`ChainGrid.svelte`). */
export const LIST_TITLES = 26
export const LIST_ROW = 30
export const STRIKE_TITLES = 24
export const STRIKE_ROW = 27
export const HEAD = LIST_ROW + STRIKE_TITLES

export const MOST_WINDOWS = 8
export const MOST_STRIKES = 120
export const MOST_LISTED = 40

/** The bounds of what a view may state. */
export interface Bounds {
  windows: number
  strikes: number
  listed: number
}

export const DEFAULT_BOUNDS: Bounds = {
  windows: MOST_WINDOWS,
  strikes: MOST_STRIKES,
  listed: MOST_LISTED,
}

/** The bounds that the head of a chain states; the constants where it states none (0). */
export function boundsOf(
  head: { mostWindows: number; mostStrikes: number; mostListed: number } | null | undefined,
): Bounds {
  return {
    windows: head?.mostWindows || MOST_WINDOWS,
    strikes: head?.mostStrikes || MOST_STRIKES,
    listed: head?.mostListed || MOST_LISTED,
  }
}

export interface Segment {
  key: string
  open: boolean
  /** Its strike rows: none while it is closed. */
  rows: number
  /** The index of its first item. */
  first: number
  /** Where it starts, in px from the top of the list. */
  offset: number
  size: number
}

/** An item of the list: the row of an expiration (`row` null), or one of its strike rows. */
export interface Item {
  key: string
  row: number | null
}

export class Layout {
  readonly segments: readonly Segment[]
  /** The number of items. */
  readonly count: number
  /** The height of the list. */
  readonly total: number
  private readonly byKey = new Map<string, Segment>()

  /** `list`: the expirations in their order, each with the number of its strikes. */
  constructor(list: readonly { key: string; rows: number }[], open: ReadonlySet<string>) {
    const segments: Segment[] = []
    let first = 0
    let offset = 0
    for (const { key, rows } of list) {
      const isOpen = open.has(key)
      const segment: Segment = {
        key,
        open: isOpen,
        rows: isOpen ? rows : 0,
        first,
        offset,
        size: isOpen ? HEAD + rows * STRIKE_ROW : LIST_ROW,
      }
      segments.push(segment)
      this.byKey.set(key, segment)
      first += 1 + segment.rows
      offset += segment.size
    }
    this.segments = segments
    this.count = first
    this.total = offset
  }

  segment(key: string): Segment | undefined {
    return this.byKey.get(key)
  }

  /** The segment that holds the item of an index. */
  segmentOf(index: number): Segment {
    let low = 0
    let high = this.segments.length - 1
    while (low < high) {
      const mid = (low + high + 1) >> 1
      if (this.segments[mid].first <= index) low = mid
      else high = mid - 1
    }
    return this.segments[low]
  }

  itemAt(index: number): Item {
    const segment = this.segmentOf(index)
    const within = index - segment.first
    return { key: segment.key, row: within === 0 ? null : within - 1 }
  }

  /** The index of an item, or -1 when the list does not have it. */
  indexOf(item: Item): number {
    const segment = this.byKey.get(item.key)
    if (segment === undefined) return -1
    if (item.row === null) return segment.first
    return item.row < segment.rows ? segment.first + 1 + item.row : -1
  }

  sizeOf(index: number): number {
    const segment = this.segmentOf(index)
    if (index > segment.first) return STRIKE_ROW
    return segment.open ? HEAD : LIST_ROW
  }

  /** Where an item starts, in px from the top of the list. */
  offsetOf(index: number): number {
    const segment = this.segmentOf(index)
    const within = index - segment.first
    return within === 0 ? segment.offset : segment.offset + HEAD + (within - 1) * STRIKE_ROW
  }

  /** The segments that reach into the px from `top` to before `bottom`. */
  between(top: number, bottom: number): Segment[] {
    let low = 0
    let high = this.segments.length
    while (low < high) {
      const mid = (low + high) >> 1
      const segment = this.segments[mid]
      if (segment.offset + segment.size <= top) low = mid + 1
      else high = mid
    }
    const found: Segment[] = []
    for (let i = low; i < this.segments.length && this.segments[i].offset < bottom; i++) {
      found.push(this.segments[i])
    }
    return found
  }
}

export interface Window {
  key: string
  /** Its strike rows in view: from this one to before that one. */
  from: number
  to: number
}

export interface View {
  /** The expirations whose own row is in view. */
  listed: string[]
  windows: Window[]
}

function nearest<T>(all: T[], most: number, distance: (one: T) => number): T[] {
  if (all.length <= most) return all
  const kept = new Set([...all].sort((a, b) => distance(a) - distance(b)).slice(0, most))
  return all.filter((one) => kept.has(one))
}

/** What is in view when the list is scrolled to `top` and `height` px of it show, within the
 * bounds of the topic. `margin`: the views that the windows reach beyond the view, each way. */
export function viewOf(
  layout: Layout,
  top: number,
  height: number,
  margin = 0,
  bounds: Bounds = DEFAULT_BOUNDS,
): View {
  const bottom = top + height
  const middle = top + height / 2
  const beyond = Math.max(0, margin) * height
  const segments = layout.between(top, bottom)
  const windows: (Window & { segment: Segment })[] = []
  for (const segment of beyond > 0 ? layout.between(top - beyond, bottom + beyond) : segments) {
    if (!segment.open) continue
    const base = segment.offset + HEAD
    // The head covers the first rows in view of an expiration that is scrolled into. With a
    // margin those rows are asked anyway: they are just above the view.
    const rowsTop = beyond > 0 ? Math.max(top - beyond, base) : Math.max(top, segment.offset) + HEAD
    const rowsBottom = Math.min(bottom + beyond, segment.offset + segment.size)
    let from = Math.max(0, Math.floor((rowsTop - base) / STRIKE_ROW))
    let to = Math.min(segment.rows, Math.ceil((rowsBottom - base) / STRIKE_ROW))
    if (to <= from) continue
    if (to - from > bounds.strikes) {
      const at = Math.round((middle - base) / STRIKE_ROW)
      from = Math.min(Math.max(from, at - Math.floor(bounds.strikes / 2)), to - bounds.strikes)
      to = from + bounds.strikes
    }
    windows.push({ key: segment.key, from, to, segment })
  }
  const listed = nearest(segments, bounds.listed, (segment) =>
    Math.abs(Math.min(Math.max(middle, segment.offset), segment.offset + segment.size) - middle),
  )
  const kept = nearest(windows, bounds.windows, ({ segment, from, to }) => {
    const base = segment.offset + HEAD
    return Math.abs(base + ((from + to) / 2) * STRIKE_ROW - middle)
  })
  return {
    listed: listed.map((segment) => segment.key),
    windows: kept.map(({ key, from, to }) => ({ key, from, to })),
  }
}

export interface Asked {
  topic: ChainTopic
  /** The same windows by the key of their expiration, for the book. */
  windows: Map<string, Range>
}

/** The topic that states a view. A window whose strikes are not known yet is left out: its
 * table has not come. `extras`: the columns of open interest and volume are shown. */
export function topicOf(
  underlying: string,
  view: View,
  strikesOf: (key: string) => Float64Array | undefined,
  extras: boolean,
): Asked {
  const windows = new Map<string, Range>()
  for (const { key, from, to } of view.windows) {
    const strike = strikesOf(key)
    if (strike === undefined || to > strike.length || to <= from) continue
    windows.set(key, { low: strike[from], high: strike[to - 1] })
  }
  const topic = create(ChainTopicSchema, {
    underlying,
    window: [...windows].map(([expiration, { low, high }]) => ({ expiration, low, high })),
    listed: view.listed,
    extras,
  })
  return { topic, windows }
}
