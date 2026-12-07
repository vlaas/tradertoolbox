/** Where a pop-up opens (UI-09): at its anchor, below it, or above it in the lower half of the
 * window, towards the side of the window with more room. The pop-up is a native popover with a
 * fixed place, drawn in the top layer above every scrolling area. The information box and the
 * quantity control place themselves the same way. */
export function placeAt(box: HTMLElement, at: DOMRect, gap = 4): void {
  const style = box.style
  if (at.left + at.width / 2 < innerWidth / 2) {
    style.right = 'auto'
    style.left = `${Math.max(4, at.left)}px`
  } else {
    style.left = 'auto'
    style.right = `${Math.max(4, innerWidth - at.right)}px`
  }
  if (at.top > innerHeight / 2) {
    style.top = 'auto'
    style.bottom = `${innerHeight - at.top + gap}px`
  } else {
    style.bottom = 'auto'
    style.top = `${at.bottom + gap}px`
  }
}
