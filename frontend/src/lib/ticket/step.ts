/** What a click in the chain does to the legs of a ticket (WB-04; decided 2026-12-04, item 18),
 * and which legs count (WP-1.6Z; decided 2026-12-09, the owner).
 *
 * - A click on a bid sells one contract and a click on an ask buys one: a step of −1 or +1 on
 *   the new leg of that contract. Without such a leg the step makes one.
 * - **A leg that reaches zero stays,** where it stands: it has no side then, and the next step
 *   gives it one. Until WP-1.6Z it was removed, since a record held no leg of no quantity. A leg
 *   goes for good by its removal alone (`without`, `removeLeg`), and by Clear.
 * - **A leg can be left out** (`out`), with its quantity and its side. A step changes the
 *   quantity and never that flag; `setOut` changes the flag and nothing else.
 * - **A leg counts** when it has a quantity and is not left out: `counts`. **This is the one
 *   place of that rule on the page:** the chain's marks and tints, the count of a closed
 *   expiration, what of the ticket is live, the events and the days to the first expiration
 *   read it, and none of them tests a quantity. The backend has the same rule once
 *   (`s3t.analysis.ticket`, `Leg.counts`) and makes every figure of the ticket from the legs
 *   that count; it is stated here too because the chain is marked from the record, before the
 *   evaluation speaks.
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

/** Whether a leg counts for the figures of its ticket: it has a quantity and is not left out.
 * For a leg of the record and for one of the wire, which have the same two fields. */
export function counts(leg: { quantity: number; out?: boolean }): boolean {
  return leg.quantity !== 0 && !leg.out
}

/** What the chain shows of a contract: the quantity of its new leg and of its held leg, null
 * where the ticket has none (a leg at zero is a leg), whether each counts, and whether the new
 * one is left out, for its control. */
export interface Mark {
  fresh: number | null
  held: number | null
  freshCounts: boolean
  heldCounts: boolean
  freshOut: boolean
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
    return [...legs, { ...contract, quantity: by, held: false, out: false }]
  }
  return setAt(legs, at, legs[at].quantity + by)
}

/** The legs without the new leg of a contract, whatever its quantity: the leg is gone for good. */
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

/** One leg at a quantity, zero too: it keeps its place, its purchase price and its flag. */
function setAt(legs: readonly TicketLeg[], at: number, quantity: number): TicketLeg[] {
  return legs.map((leg, i) => (i === at ? { ...leg, quantity } : leg))
}

/** A leg that is not there, made last. None at zero: a leg at zero is one that was stepped
 * there, not one made of nothing. */
function made(legs: readonly TicketLeg[], key: LegKey, quantity: number): TicketLeg[] {
  if (quantity === 0) return [...legs]
  // A held leg is not made without its purchase price.
  if (key.held) return [...legs]
  if (key.contract !== null)
    return [...legs, { ...key.contract, quantity, held: false, out: false }]
  return [...legs, { quantity, held: false, out: false }]
}

/** The legs after `by` more (or fewer, below zero) of one leg, new or held, of stock or an
 * option. At zero the leg stays where it stands. Without the leg a step makes it, last, as a
 * click makes it. A held leg can turn its side, as a position can (the owner, 2026-12-07). */
export function stepLeg(legs: readonly TicketLeg[], key: LegKey, by: number): TicketLeg[] {
  const at = legs.findIndex((leg) => isLeg(leg, key))
  if (at < 0) return made(legs, key, by)
  return setAt(legs, at, legs[at].quantity + by)
}

/** The legs with one leg at a quantity typed for it; at zero it stays. */
export function setQuantity(
  legs: readonly TicketLeg[],
  key: LegKey,
  quantity: number,
): TicketLeg[] {
  const at = legs.findIndex((leg) => isLeg(leg, key))
  if (at < 0) return made(legs, key, quantity)
  return setAt(legs, at, quantity)
}

/** The legs with one leg left out of the evaluation, or taken back in; its quantity and its side
 * are kept. Nothing for a leg that is not there. */
export function setOut(legs: readonly TicketLeg[], key: LegKey, out: boolean): TicketLeg[] {
  return legs.map((leg) => (isLeg(leg, key) ? { ...leg, out } : leg))
}

/** The legs with the purchase price of a held leg changed. */
export function setCost(legs: readonly TicketLeg[], key: LegKey, cost: number): TicketLeg[] {
  return legs.map((leg) => (isLeg(leg, key) ? { ...leg, cost } : leg))
}

/** The legs without one leg, whatever its quantity: it is gone for good. */
export function removeLeg(legs: readonly TicketLeg[], key: LegKey): TicketLeg[] {
  return legs.filter((leg) => !isLeg(leg, key))
}

/** The legs with one more, last. Two legs of one kind and contract are the backend's to refuse. */
export function addLeg(legs: readonly TicketLeg[], leg: TicketLeg): TicketLeg[] {
  return [...legs, leg]
}

/** Whether two tickets have the same legs, in any order: the contracts, held or new, with the same
 * quantities, and the same of them left out. A purchase price is a fact about a held leg and makes
 * it no other leg. Save asks before it replaces a saved ticket of other legs (WP-1.7R, part 3b). */
export function sameLegs(a: readonly TicketLeg[], b: readonly TicketLeg[]): boolean {
  const told = (legs: readonly TicketLeg[]) =>
    legs.map((leg) => `${legId(keyOf(leg))}|${leg.quantity}|${leg.out ?? false}`).sort()
  const [one, other] = [told(a), told(b)]
  return one.length === other.length && one.every((leg, i) => leg === other[i])
}

/** The marks of the option legs, by `contractId`: of every leg of the record, also one that does
 * not count, which the chain shows muted. */
export function marksOf(legs: readonly TicketLeg[]): Map<string, Mark> {
  const marks = new Map<string, Mark>()
  for (const leg of legs) {
    if (!leg.expiration || leg.strike == null || leg.right == null) continue
    const id = contractId(leg.expiration, leg.strike, leg.right)
    const mark = marks.get(id) ?? {
      fresh: null,
      held: null,
      freshCounts: false,
      heldCounts: false,
      freshOut: false,
    }
    if (leg.held) {
      mark.held = (mark.held ?? 0) + leg.quantity
      mark.heldCounts = counts(leg)
    } else {
      mark.fresh = (mark.fresh ?? 0) + leg.quantity
      mark.freshCounts = counts(leg)
      mark.freshOut = leg.out ?? false
    }
    marks.set(id, mark)
  }
  return marks
}

/** How many option legs that count each expiration has, by its key. */
export function legCounts(legs: readonly TicketLeg[]): Map<string, number> {
  const found = new Map<string, number>()
  for (const leg of legs) {
    if (!leg.expiration || !counts(leg)) continue
    found.set(leg.expiration, (found.get(leg.expiration) ?? 0) + 1)
  }
  return found
}

/** A quantity with its sign: `+1`, `−2` (a minus sign, not a hyphen); zero has none, `0`. */
export function signed(quantity: number): string {
  if (quantity === 0) return '0'
  return quantity > 0 ? `+${quantity}` : `−${Math.abs(quantity)}`
}

/** A whole number as typed, with a sign or without one (a minus sign as well as a hyphen); null for
 * any other text. A quantity is one: the backend refuses another in the words of its schema. */
export function wholeNumber(text: string): number | null {
  const trimmed = text.trim().replace(/^−/, '-')
  if (!/^[+-]?\d+$/.test(trimmed)) return null
  const value = Number(trimmed)
  // From 1e21 on a number is written with an exponent, which is no whole number for the backend.
  return Math.abs(value) < 1e21 ? value + 0 : null
}

/** Why a typed quantity was not taken, with what to type: `example` is 100 for shares, 1 for
 * contracts. */
export function notWhole(text: string, example: number): string {
  return `“${text.trim()}” is not a whole number: type ${example}, or −${example} for short`
}
