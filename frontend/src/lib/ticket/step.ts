/** What a click in the chain does to the legs of a ticket (WB-04; decided 2026-12-04, item 18).
 *
 * - A click on a bid sells one contract and a click on an ask buys one: a step of −1 or +1 on
 *   the new leg of that contract. Without such a leg the step makes one.
 * - A leg that reaches zero is removed.
 * - **A held leg is not changed from the chain.** A held and a new leg of one contract are two
 *   legs (the backend's rule), so a step beside a held leg makes or changes the new one.
 * - No bound of the page's own: the backend says what a ticket is (422).
 *
 * Pure: the legs go in and new legs come out; the order of the legs stays, and a new leg comes
 * last. */
import type { TicketLeg } from '../api'

export type Right = 'call' | 'put'

/** An option contract of the chain: the key of its expiration, its strike and its right. */
export interface Contract {
  expiration: string
  strike: number
  right: Right
}

/** What the chain shows of a contract: the quantity of its new leg and of its held legs, 0 for
 * none. */
export interface Mark {
  fresh: number
  held: number
}

export function contractId(expiration: string, strike: number, right: Right): string {
  return `${expiration}|${strike}|${right}`
}

function isOf(leg: TicketLeg, contract: Contract): boolean {
  return (
    leg.expiration === contract.expiration &&
    leg.strike === contract.strike &&
    leg.right === contract.right
  )
}

/** The legs after `by` contracts more (or fewer, below zero) of the new leg of a contract. */
export function step(legs: readonly TicketLeg[], contract: Contract, by: number): TicketLeg[] {
  const at = legs.findIndex((leg) => !leg.held && isOf(leg, contract))
  if (at < 0) {
    if (by === 0) return [...legs]
    return [...legs, { ...contract, quantity: by, held: false }]
  }
  const quantity = legs[at].quantity + by
  if (quantity === 0) return legs.filter((_, i) => i !== at)
  return legs.map((leg, i) => (i === at ? { ...leg, quantity } : leg))
}

/** The legs without the new leg of a contract. */
export function without(legs: readonly TicketLeg[], contract: Contract): TicketLeg[] {
  return legs.filter((leg) => leg.held || !isOf(leg, contract))
}

/** Which leg of a ticket: held or new, and stock or an option contract. A ticket has at most one
 * leg of each (the backend's rule: two legs of one kind and contract are refused, 422). The ticket
 * panel (WP-1.6) changes its rows by it. */
export interface LegKey {
  held: boolean
  /** An option contract; null for stock. */
  contract: Contract | null
}

/** The key of a leg of the record. */
export function keyOf(leg: TicketLeg): LegKey {
  const contract =
    leg.expiration && leg.strike != null && leg.right != null
      ? { expiration: leg.expiration, strike: leg.strike, right: leg.right }
      : null
  return { held: leg.held ?? false, contract }
}

/** A key as text, for the rows of a list: `new|SPXW:2026-12-18|6000|call`, `held|stock`. */
export function legId(key: LegKey): string {
  const what =
    key.contract === null
      ? 'stock'
      : contractId(key.contract.expiration, key.contract.strike, key.contract.right)
  return `${key.held ? 'held' : 'new'}|${what}`
}

function isLeg(leg: TicketLeg, key: LegKey): boolean {
  return legId(keyOf(leg)) === legId(key)
}

/** How far a step of the quantity control goes: one contract, or 100 shares of stock (the
 * mock-up's step). */
export function stepOf(key: LegKey): number {
  return key.contract === null ? 100 : 1
}

/** Where a leg stood, and what it was: a leg that went to zero is made again there, with its
 * purchase price, by the next step of the ticket's control (the owner, 2026-12-07). */
export interface Place {
  index: number
  leg: TicketLeg
}

function setAt(legs: readonly TicketLeg[], at: number, quantity: number): TicketLeg[] {
  if (quantity === 0) return legs.filter((_, i) => i !== at)
  return legs.map((leg, i) => (i === at ? { ...leg, quantity } : leg))
}

function made(
  legs: readonly TicketLeg[],
  key: LegKey,
  quantity: number,
  place?: Place,
): TicketLeg[] {
  if (quantity === 0) return [...legs]
  if (place !== undefined) {
    const out = [...legs]
    out.splice(Math.min(place.index, out.length), 0, { ...place.leg, quantity })
    return out
  }
  // A held leg is not made without its purchase price.
  if (key.held) return [...legs]
  if (key.contract !== null) return [...legs, { ...key.contract, quantity, held: false }]
  return [...legs, { quantity, held: false }]
}

/** The legs after `by` more (or fewer, below zero) of one leg, new or held, of stock or an
 * option. At zero the leg is removed: a record holds no leg of no quantity (the backend's rule).
 * Without the leg a step makes it: at `place` where it stood, else last as a click makes it. A
 * held leg can turn its side, as a position can (the owner, 2026-12-07). */
export function stepLeg(
  legs: readonly TicketLeg[],
  key: LegKey,
  by: number,
  place?: Place,
): TicketLeg[] {
  const at = legs.findIndex((leg) => isLeg(leg, key))
  if (at < 0) return made(legs, key, by, place)
  return setAt(legs, at, legs[at].quantity + by)
}

/** The legs with one leg at a quantity typed for it; zero removes it. */
export function setQuantity(
  legs: readonly TicketLeg[],
  key: LegKey,
  quantity: number,
  place?: Place,
): TicketLeg[] {
  const at = legs.findIndex((leg) => isLeg(leg, key))
  if (at < 0) return made(legs, key, quantity, place)
  return setAt(legs, at, quantity)
}

/** The legs with the purchase price of a held leg changed. */
export function setCost(legs: readonly TicketLeg[], key: LegKey, cost: number): TicketLeg[] {
  return legs.map((leg) => (isLeg(leg, key) ? { ...leg, cost } : leg))
}

/** The legs without one leg. */
export function removeLeg(legs: readonly TicketLeg[], key: LegKey): TicketLeg[] {
  return legs.filter((leg) => !isLeg(leg, key))
}

/** The legs with one more, last. Two legs of one kind and contract are the backend's to refuse. */
export function addLeg(legs: readonly TicketLeg[], leg: TicketLeg): TicketLeg[] {
  return [...legs, leg]
}

/** The marks of the option legs, by `contractId`. */
export function marksOf(legs: readonly TicketLeg[]): Map<string, Mark> {
  const marks = new Map<string, Mark>()
  for (const leg of legs) {
    if (!leg.expiration || leg.strike == null || leg.right == null) continue
    const id = contractId(leg.expiration, leg.strike, leg.right)
    const mark = marks.get(id) ?? { fresh: 0, held: 0 }
    if (leg.held) mark.held += leg.quantity
    else mark.fresh += leg.quantity
    marks.set(id, mark)
  }
  return marks
}

/** How many option legs each expiration has, by its key. */
export function legCounts(legs: readonly TicketLeg[]): Map<string, number> {
  const counts = new Map<string, number>()
  for (const leg of legs) {
    if (!leg.expiration) continue
    counts.set(leg.expiration, (counts.get(leg.expiration) ?? 0) + 1)
  }
  return counts
}

/** A quantity with its sign: `+1`, `−2` (a minus sign, not a hyphen). */
export function signed(quantity: number): string {
  return quantity > 0 ? `+${quantity}` : `−${Math.abs(quantity)}`
}
