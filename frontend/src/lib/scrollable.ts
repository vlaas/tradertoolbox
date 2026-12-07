/** An area that scrolls can be reached and scrolled by the keyboard (WCAG 2.1.1; plan 3.5): it is a
 * stop of the Tab key while its content overflows, and only then. Panel's body, the probabilities
 * and the legs of the ticket take it. */
import type { Attachment } from 'svelte/attachments'

export const scrollable: Attachment<HTMLElement> = (area) => {
  const look = () => {
    const over = area.scrollHeight > area.clientHeight || area.scrollWidth > area.clientWidth
    if (over) area.setAttribute('tabindex', '0')
    else area.removeAttribute('tabindex')
  }
  const sizes = new ResizeObserver(look)
  sizes.observe(area)
  const content = new MutationObserver(look)
  content.observe(area, { childList: true, subtree: true, characterData: true })
  look()
  return () => {
    sizes.disconnect()
    content.disconnect()
  }
}
