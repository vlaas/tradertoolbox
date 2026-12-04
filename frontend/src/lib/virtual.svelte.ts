/** A list that renders only what is near its view: `@tanstack/virtual-core` in runes (the chain
 * grid; requirements, section 3, technology selection: "written new, on a virtual-row library").
 *
 * The library watches the scrolling element (its size and its offset) and says which items are
 * in or near the view. The sizes are given exactly by the caller, so nothing is measured in the
 * page and where an item lies is the caller's own arithmetic. Items that the caller names are
 * kept rendered wherever the view is: the one that holds the keyboard's focus.
 *
 * The library's own binding for Svelte is built on stores; this one is the same few lines in
 * runes, with the list of indexes as raw state: it is replaced when the range changes and not
 * while the view moves within it. */
import {
  defaultRangeExtractor,
  elementScroll,
  observeElementOffset,
  observeElementRect,
  Virtualizer,
} from '@tanstack/virtual-core'

export interface Sizes {
  count: number
  sizeOf(index: number): number
}

export class VirtualList {
  /** The indexes to render, rising. */
  indexes = $state.raw<readonly number[]>([])
  /** The height of the scrolling element, 0 before it is known. */
  height = $state(0)
  private readonly core: Virtualizer<HTMLElement, HTMLElement>
  private element: HTMLElement | null = null
  private kept: readonly number[] = []
  private sizes: Sizes = { count: 0, sizeOf: () => 0 }

  /** `margin`: px of the scrolling element's content above the list. `overscan`: items rendered
   * beyond the view on each side. */
  constructor(margin: number, overscan: number) {
    this.core = new Virtualizer<HTMLElement, HTMLElement>({
      count: 0,
      getScrollElement: () => this.element,
      estimateSize: (index) => this.sizes.sizeOf(index),
      scrollToFn: elementScroll,
      observeElementRect: (instance, tell) =>
        observeElementRect(instance, (rect) => {
          this.height = rect.height
          tell(rect)
        }),
      observeElementOffset,
      scrollMargin: margin,
      overscan,
      rangeExtractor: (range) => this.extract(range),
      onChange: () => this.read(),
    })
  }

  /** Watch the scrolling element. Returns what ends that. */
  mount(element: HTMLElement): () => void {
    this.element = element
    const unmount = this.core._didMount()
    this.core._willUpdate()
    this.read()
    return () => {
      unmount()
      this.element = null
    }
  }

  /** The list has other items or other sizes. */
  set(sizes: Sizes): void {
    this.sizes = sizes
    this.core.setOptions({ ...this.core.options, count: sizes.count })
    this.core.measure()
    this.core._willUpdate()
    this.read()
  }

  /** Items to keep rendered wherever the view is. */
  keep(indexes: readonly number[]): void {
    this.kept = indexes
    // A new function, so that the library extracts the range anew.
    this.core.setOptions({
      ...this.core.options,
      rangeExtractor: (range) => this.extract(range),
    })
    this.read()
  }

  /** Scroll so that `offset` px of the element's content are above its view. The library
   * reads the new offset from the element, as it reads a scroll by hand. */
  scrollTo(offset: number): void {
    if (this.element !== null) this.element.scrollTop = Math.max(0, offset)
  }

  private extract(range: Parameters<typeof defaultRangeExtractor>[0]): number[] {
    const indexes = defaultRangeExtractor(range)
    const extra = this.kept.filter(
      (index) => index >= 0 && index < range.count && !indexes.includes(index),
    )
    return extra.length === 0 ? indexes : [...indexes, ...extra].sort((a, b) => a - b)
  }

  private read(): void {
    const next = this.core.getVirtualIndexes()
    const now = this.indexes
    if (next.length === now.length && next.every((index, i) => index === now[i])) return
    this.indexes = next
  }
}
