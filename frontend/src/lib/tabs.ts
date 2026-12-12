/** When the workbench's right side shows the ticket and the payoff by tabs (WP-1.7S, S5; decided
 * 2026-12-11, product definition 6.3): where the chain stands beside it, and it is narrower than
 * 720 px or lower than 600 px. Where the areas stack the page scrolls as a whole and the right side
 * has no height of its own: no tabs there (as built, not decided).
 *
 * The heights, measured on 2026-12-12 (`docs/measurements.md`): the ticket is 293 px, the gap 6,
 * and the payoff 92 px besides its plot where its second row is one row. Below 600 px the plot
 * beside the ticket would be lower than about 200 px; the graph's own least is 160. */

/** px: below it the ticket and the probabilities stack, and the side has tabs (the container
 * query of the right side). */
export const NARROW = 720
/** px: below it the right side is too short for the ticket and a payoff with a plot of 200 px. */
export const SHORT = 600

/** Whether the right side has tabs: `beside` where the chain stands beside it, its own box's width
 * and height (0 before they are known). */
export function tabbed(beside: boolean, width: number, height: number): boolean {
  if (!beside || width <= 0 || height <= 0) return false
  return width < NARROW || height < SHORT
}
