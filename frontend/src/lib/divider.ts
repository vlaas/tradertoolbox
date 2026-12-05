/** The catch of a dragged divider (`components/Divider.svelte`): a width within `within` px of a
 * target becomes the target, from both sides. */
export function caught(width: number, target: number, within: number): number {
  return Math.abs(width - target) <= within ? target : width
}
