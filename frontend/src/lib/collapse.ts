/** Which panels of the workbench's right side the person has collapsed (WP-1.7S, S5 changed;
 * decided 2026-12-13, owner: in place of the tabs of 2026-12-12). Kept in the browser as JSON. */

export interface Collapsed {
  ticket: boolean
  probabilities: boolean
  payoff: boolean
}

export type Panel = keyof Collapsed

export const NONE: Collapsed = { ticket: false, probabilities: false, payoff: false }

/** The kept choice: what is not a true boolean of its panel is open, and what cannot be read is
 * nothing collapsed. */
export function collapsedOf(text: string | null): Collapsed {
  if (text === null) return { ...NONE }
  let read: unknown
  try {
    read = JSON.parse(text)
  } catch {
    return { ...NONE }
  }
  if (typeof read !== 'object' || read === null) return { ...NONE }
  const kept = read as Record<string, unknown>
  return {
    ticket: kept.ticket === true,
    probabilities: kept.probabilities === true,
    payoff: kept.payoff === true,
  }
}
