/** What the ticket panel draws (WP-1.6; WB-05, WB-08, WB-12 to WB-15, UI-06, UI-07): the rows,
 * the figures and their words, the limit as typed and stepped, the events of the ticket's
 * expirations, a held position as entered. Pure: the panel gives the store's record and evaluated
 * ticket, and the chain's list of expirations.
 *
 * - **The rows are the record's legs** (the design check of the plan, 2026-12-06): the chain's
 *   marks and the quantity control follow the record, so the rows do too. Each row takes the
 *   values of the evaluated leg of the same key (held or new, the contract or stock; one of each
 *   in a ticket, the backend's rule) and its live state; a row without such a leg has no values.
 *   While the evaluation is behind the record the values of a row stand: they are per share, and
 *   a step changes only the quantity.
 * - **Prices are per share of one unit, credit positive** (decided 2026-11-28, item 3): written as
 *   their size with "cr" or "db", the side also by its colour (UI-06).
 * - **The limit is signed and keeps its side** (item 4): a typed price takes the side that is
 *   typed with it ("cr", "db", a minus), else the side of the mid at that moment. A step of a cent
 *   is an edit of the body made when its turn comes, from the limit the record has then.
 * - **A price and dollars are rounded by one rule** (`rounded` in `lib/format.ts`; WP-1.7R, part
 *   3b): the size, the half up. The ticket's mid, the mid of a leg's row and the base of a step are
 *   one number, so "one cent more" is one cent more than what is shown. */
import { type ChainExpiration, type ChainHead, GreeksSource } from '../../gen/s3t/wire/v1/chain_pb'
import {
  type Assignment,
  AssignmentState,
  IvSource,
  type Ticket,
  type TicketDividend,
  type TicketLeg as WireLeg,
  type TicketPayoff,
  TicketRight,
  type TicketTotals,
} from '../../gen/s3t/wire/v1/ticket_pb'
import type { TicketBody, TicketLeg } from '../api'
import { fixed } from '../chain/figures'
import { decimal, MISSING, rounded } from '../format'
import type { LegLive } from './live'
import { counts, keyOf, type LegKey, legId, notWhole, signed, wholeNumber } from './step'
import type { Edit, Held } from './working'

/** A leading hyphen as a minus sign. */
export function minus(text: string): string {
  return text.startsWith('-') ? `−${text.slice(1)}` : text
}

// ------------------------------------------------------------------ the rows

export interface Row {
  /** The key as text (`legId`). */
  id: string
  key: LegKey
  /** The leg of the record. */
  leg: TicketLeg
  /** The evaluated leg of the same key; null while the topic has not told one. */
  values: WireLeg | null
  /** Its live state; null without values. */
  live: LegLive | null
}

/** The key of an evaluated leg as text; null for one that names no contract. */
function wireId(leg: WireLeg): string | null {
  if (leg.stock) return legId({ held: leg.held, contract: null })
  const right =
    leg.right === TicketRight.CALL ? 'call' : leg.right === TicketRight.PUT ? 'put' : null
  if (right === null || leg.strike === undefined) return null
  return legId({
    held: leg.held,
    contract: { expiration: leg.expiration, strike: leg.strike, right },
  })
}

/** The rows of the ticket: the record's legs in their order, with the values of the evaluated
 * legs. `live` is the store's state of each evaluated leg, in the order of `ticket.leg`. */
export function rowsOf(
  record: Held | null,
  ticket: Ticket | null,
  live: readonly LegLive[],
): Row[] {
  const legs = record?.body.legs ?? []
  const evaluated = new Map<string, number>()
  if (ticket !== null && record !== null && ticket.id === record.id) {
    ticket.leg.forEach((leg, i) => {
      const id = wireId(leg)
      if (id !== null) evaluated.set(id, i)
    })
  }
  return legs.map((leg) => {
    const key = keyOf(leg)
    const id = legId(key)
    const at = evaluated.get(id)
    return {
      id,
      key,
      leg,
      values: at === undefined ? null : (ticket?.leg[at] ?? null),
      live: at === undefined ? null : (live[at] ?? null),
    }
  })
}

/** What a row is called, for the names of its controls: "the 6100 call of 2026-12-31", "the
 * shares", "the held 6100 call of 2026-12-31". */
export function legWords(key: LegKey): string {
  const held = key.held ? 'held ' : ''
  if (key.contract === null) return `the ${held}shares`
  const { strike, right, expiration } = key.contract
  return `the ${held}${strike} ${right} of ${dateOfKey(expiration)}`
}

/** The date of the key of an expiration: `SPXW:2026-12-18` gives `2026-12-18`. */
export function dateOfKey(key: string): string {
  return key.slice(key.lastIndexOf(':') + 1)
}

const IV_WORDS: Record<IvSource, string> = {
  [IvSource.UNSPECIFIED]: '',
  [IvSource.OWN]: 'own',
  [IvSource.BROKER]: "the broker's",
  [IvSource.SURFACE]: "the fitted smile's",
  [IvSource.NONE]: 'none',
  [IvSource.SURFACE_LOOSE]: "the fitted smile's, which is loose",
}

const GREEKS_WORDS: Record<GreeksSource, string> = {
  [GreeksSource.UNSPECIFIED]: '',
  [GreeksSource.OWN]: 'own',
  [GreeksSource.BROKER]: "the broker's",
  [GreeksSource.NONE]: 'none',
  [GreeksSource.SURFACE]: "at the fitted smile's IV",
}

/** What an evaluated leg is valued with, for the details of the ticket: its symbol, its IV and
 * whose it is, whose its Greeks are, and its note. */
export function legDetails(leg: WireLeg): string {
  if (leg.stock) return `price of the underlying${leg.note ? `; ${leg.note}` : ''}`
  const parts = [leg.symbol || 'not listed']
  if (leg.iv !== undefined) parts.push(`IV ${fixed(leg.iv * 100, 1)} % (${IV_WORDS[leg.ivSource]})`)
  else if (leg.ivSource === IvSource.NONE) parts.push('no IV')
  const greeks = GREEKS_WORDS[leg.greeksSource]
  if (greeks !== '') parts.push(`Greeks ${greeks}`)
  if (leg.note) parts.push(leg.note)
  return parts.join('; ')
}

/** The quantity as the row's button writes it: `+1`, `−2`, `0`. */
export function quantityText(quantity: number): string {
  return signed(quantity)
}

/** The quantity of a leg for the name of its button, with why it does not count where it does
 * not: grey and italics say nothing to a screen reader (WP-1.6Z). */
export function quantityWords(leg: TicketLeg): string {
  const text = signed(leg.quantity)
  if (counts(leg)) return text
  return `${text}, ${leg.out ? 'left out' : 'not counted'}`
}

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

/** `2026-12-31` gives `31 Dec`, as the generated names write a day. */
function dayMonth(date: string): string {
  const [, month, day] = date.split('-')
  return `${Number(day)} ${MONTHS[Number(month) - 1] ?? month}`
}

/** The legs that count in short, for a working ticket in the menu of tickets, where its generated
 * name is not known (WP-1.8, part 3b; the plan's proposal 3 of 2026-12-21): by expiration, each leg's
 * quantity, strike and right, then stock as shares. `+1 5900 P −1 6100 C · 31 Dec`. Empty without a
 * leg that counts. */
export function legsShort(legs: readonly TicketLeg[]): string {
  const groups = new Map<string, string[]>()
  const shares: string[] = []
  for (const leg of legs.filter(counts)) {
    const quantity = signed(leg.quantity)
    if (!leg.expiration) {
      shares.push(`${quantity} sh`)
      continue
    }
    const text = `${quantity} ${leg.strike} ${leg.right === 'call' ? 'C' : 'P'}`
    groups.set(leg.expiration, [...(groups.get(leg.expiration) ?? []), text])
  }
  const options = [...groups].map(
    ([key, texts]) => `${texts.join(' ')} · ${dayMonth(dateOfKey(key))}`,
  )
  return [...options, ...shares].join(', ')
}

/** How many legs a ticket has, for the line beneath them and for a saved ticket: the legs that
 * count, and how many do not (a leg at zero, a leg left out). Empty without a leg. */
export function legsText(legs: readonly TicketLeg[]): string {
  if (legs.length === 0) return ''
  const counted = legs.filter(counts).length
  const rest = legs.length - counted
  const text = `${counted} ${counted === 1 ? 'leg' : 'legs'}`
  return rest === 0 ? text : `${text}, ${rest} not counted`
}

/** The key of the first expiration of the legs that count; null without an option among them. */
export function firstExpiration(legs: readonly TicketLeg[]): string | null {
  const keys = legs
    .filter(counts)
    .map((leg) => leg.expiration)
    .filter((key): key is string => typeof key === 'string' && key !== '')
  if (keys.length === 0) return null
  return keys.reduce((first, key) => (dateOfKey(key) < dateOfKey(first) ? key : first))
}

// ------------------------------------------------------------------ prices and figures

export type Side = 'credit' | 'debit'

export interface Price {
  /** The size, two decimals: `1.25`. */
  text: string
  side: Side | null
}

/** A price at whole cents, by the page's one rule. */
function cents(x: number): number {
  return rounded(x, 2)
}

/** A price per share of one unit, credit positive. */
export function priceOf(x: number | null | undefined): Price {
  if (x === null || x === undefined || Number.isNaN(x)) return { text: MISSING, side: null }
  const price = cents(x)
  return {
    text: fixed(Math.abs(price), 2),
    side: price > 0 ? 'credit' : price < 0 ? 'debit' : null,
  }
}

export const SIDE_MARK: Record<Side, string> = { credit: 'cr', debit: 'db' }

/** Dollars, whole and grouped, with a minus sign: `$1,234`, `−$412`. */
export function dollars(x: number | null | undefined): string {
  if (x === null || x === undefined || Number.isNaN(x)) return MISSING
  const whole = rounded(x, 0)
  return `${whole < 0 ? '−' : ''}$${decimal(Math.abs(whole), 0)}`
}

/** A figure with a fixed count of decimals and a minus sign (UI-07). */
export function figure(x: number | null | undefined, decimals: number): string {
  return minus(decimal(x, decimals))
}

/** The units of the new legs and the dollars of one point of their prices (WB-15), short for the
 * line under the legs: `1 unit · ×100` (WP-1.7S, S3). The sentence is `unitsTitle`. */
export function unitsText(totals: TicketTotals | undefined): string {
  if (totals === undefined || totals.units === 0) return ''
  const units = `${totals.units} ${totals.units === 1 ? 'unit' : 'units'}`
  return `${units} · ×${decimal(totals.per, 0)}`
}

/** The same in words, for its title: `1 unit · $100 a point`. */
export function unitsTitle(totals: TicketTotals | undefined): string {
  if (totals === undefined || totals.units === 0) return ''
  const units = `${totals.units} ${totals.units === 1 ? 'unit' : 'units'}`
  return `${units} of the new legs · $${decimal(totals.per, 0)} a point of their prices`
}

/** The legs scrolled out of view, for the line under the legs: `▲ 2 more`, `▼ 2 more`, `▲ 1 / ▼ 1
 * more`; empty when all are in view. `title` says it in words. */
export function moreText(above: number, below: number): { text: string; title: string } {
  if (above <= 0 && below <= 0) return { text: '', title: '' }
  const legs = (n: number) => `${n} more ${n === 1 ? 'leg' : 'legs'}`
  const words = [above > 0 ? `${legs(above)} above` : '', below > 0 ? `${legs(below)} below` : '']
    .filter((part) => part !== '')
    .join(' and ')
  const text =
    above > 0 && below > 0
      ? `▲ ${above} / ▼ ${below} more`
      : above > 0
        ? `▲ ${above} more`
        : `▼ ${below} more`
  return { text, title: `${words}: scroll the legs` }
}

/** Whether the underlying has shares, so that stock can be a leg (WP-1.7S, S3): a stock or an
 * ETF. An index has none, and the backend refuses a stock leg on one (422); a kind that the
 * broker has not told yet is not offered either. */
export function hasShares(kind: string | undefined): boolean {
  return kind === 'stock' || kind === 'etf'
}

export interface Box {
  label: string
  text: string
  /** The colour of a profit or a loss. */
  tone: 'profit' | 'loss' | null
  /** Its whole sentence, for a title. */
  title: string
}

const MODEL_FIGURES =
  'with a later expiration the figures at the first expiry are values of the pricing model'

function payoffBox(
  label: string,
  name: string,
  payoff: TicketPayoff | undefined,
  value: number | undefined,
  unlimited: boolean,
  tone: 'profit' | 'loss',
): Box {
  if (payoff === undefined) return { label, text: MISSING, tone: null, title: `${name}: none` }
  // Unlimited is "∞", with the sign of its side kept (decided 2026-12-11).
  const text = unlimited ? (tone === 'loss' ? '−∞' : '∞') : dollars(value)
  const words = unlimited ? 'unlimited' : text
  const model = payoff.exact ? '' : `; ${MODEL_FIGURES}`
  return { label, text, tone, title: `${name} at the first expiry: ${words}${model}` }
}

/** The money row of the ticket's figures (WP-1.7S, S3; decided 2026-12-11): maximum profit and
 * loss, buying power, extrinsic value and the P/L now, as boxes. The labels are short; their
 * titles say the whole. */
export function totalsOf(ticket: Ticket): {
  profit: Box
  loss: Box
  power: Box
  extrinsic: Box
  pnl: Box
} {
  const { payoff, margin, totals } = ticket
  const power: Box =
    margin?.effect !== undefined
      ? {
          label: 'BPR',
          text: dollars(margin.effect),
          tone: null,
          title:
            `Buying power reduction. ${margin.method || 'An estimate'}: the buying power that the ` +
            `new legs take, ${dollars(margin.effect)}; the requirement of all legs ` +
            dollars(margin.requirement),
        }
      : {
          label: 'BPR',
          text: MISSING,
          tone: null,
          title: `Buying power reduction: ${margin?.note || 'no estimate'}`,
        }
  const pnl = totals?.pnl
  return {
    profit: payoffBox(
      'Max profit',
      'Maximum profit',
      payoff,
      payoff?.maxProfit,
      payoff?.profitUnlimited ?? false,
      'profit',
    ),
    loss: payoffBox(
      'Max loss',
      'Maximum loss',
      payoff,
      payoff?.maxLoss,
      payoff?.lossUnlimited ?? false,
      'loss',
    ),
    power,
    extrinsic: {
      label: 'Ext',
      text: dollars(totals?.extrinsic),
      tone: null,
      title:
        'Extrinsic value: the time value of the legs in dollars; positive when sold on balance',
    },
    pnl: {
      label: 'P/L now',
      text: dollars(pnl),
      tone: pnl === undefined || rounded(pnl, 0) === 0 ? null : pnl > 0 ? 'profit' : 'loss',
      title:
        "The ticket's P/L at today's prices, in dollars, against its entries: a held leg against " +
        'its purchase price (or against now, by the switch), the new legs against the entered ' +
        'limit, or against the mid while the limit follows it. So with held legs it is how they ' +
        'stand; with new legs alone it is what an entered limit gains or gives up against the mid.',
    },
  }
}

/** The position's Greeks, for the compact row: Δ, Γ, Θ and Vega ("Vega", not 𝒱: the font of
 * figures has no such glyph; decided 2026-12-11). */
export function greeksOf(totals: TicketTotals | undefined): Box[] {
  const box = (label: string, text: string, title: string): Box => ({
    label,
    text,
    tone: null,
    title,
  })
  return [
    box('Δ', figure(totals?.delta, 1), 'Delta of the position, in shares'),
    box(
      'Γ',
      figure(totals?.gamma, 2),
      'Gamma of the position: the change of its delta, in shares, when the price moves by a dollar',
    ),
    box('Θ', figure(totals?.theta, 2), 'Theta of the position, dollars a calendar day'),
    box('Vega', figure(totals?.vega, 2), 'Vega of the position, dollars a volatility point'),
  ]
}

// ------------------------------------------------------------------ the limit

export type Typed = { limit: number | null } | { error: string }

const TYPED = /^([+\-−])?\s*\$?\s*(\d+(?:\.\d*)?|\.\d+)\s*(cr|credit|c|db|debit|d)?$/i

/** The limit from what was typed: empty follows the mid (MKT). The side typed with it wins:
 * "cr" or "db" after it, else a minus or a plus before it, else the side of the mid at that
 * moment. Without a mid that has a side, or while the figures are of the ticket before the last
 * edit, the side must be typed. */
export function typedLimit(text: string, mid: number | undefined, behind: boolean): Typed {
  const trimmed = text.trim()
  if (trimmed === '') return { limit: null }
  const match = TYPED.exec(trimmed)
  if (match === null)
    return { error: `"${trimmed}" is not a price: type it as 1.25, 1.25 cr or 1.25 db` }
  const [, sign, digits, suffix] = match
  const size = cents(Number(digits))
  let side: number
  if (suffix !== undefined) side = suffix.toLowerCase().startsWith('c') ? 1 : -1
  else if (sign !== undefined) side = sign === '+' ? 1 : -1
  else if (behind) {
    return {
      error: 'The figures are of the ticket before the last edit: type cr or db after the price',
    }
  } else if (mid === undefined || Number.isNaN(mid) || cents(mid) === 0) {
    return { error: 'The mid has no side now: type cr or db after the price' }
  } else side = Math.sign(mid)
  return { limit: size === 0 ? 0 : side * size }
}

/** The text of the limit field: the size of the entered limit, or of the mid it follows. */
export function limitText(totals: TicketTotals | undefined): string {
  return priceOf(totals?.limit).text
}

/** The side of a step: of the limit that is entered, else of the mid at the click. Null: neither
 * has one, and a step cannot be made. */
export function stepSide(limit: number | null | undefined, mid: number | undefined): 1 | -1 | null {
  if (limit !== null && limit !== undefined && cents(limit) !== 0) return limit > 0 ? 1 : -1
  if (mid !== undefined && !Number.isNaN(mid) && cents(mid) !== 0) return mid > 0 ? 1 : -1
  return null
}

/** A step of one cent of the limit, as an edit made when its turn comes: from the limit that the
 * record has then, or from the mid at the click while it follows the mid, at the cents that the
 * ticket shows of it. `up` makes the price larger on its side: more credit asked, more debit paid.
 * Its size is not taken below 0. */
export function limitStep(up: boolean, side: 1 | -1, midAtClick: number | undefined): Edit {
  return (body: TicketBody) => {
    const base = body.limit ?? midAtClick
    if (base === undefined || base === null || Number.isNaN(base)) return body
    const kept = body.limit !== null && body.limit !== undefined && cents(body.limit) !== 0
    const sign = kept ? Math.sign(body.limit as number) : side
    const size = Math.max(0, cents(Math.abs(cents(base)) + (up ? 0.01 : -0.01)))
    return { ...body, limit: size === 0 ? 0 : sign * size }
  }
}

// ------------------------------------------------------------------ events (WB-08)

export interface Events {
  /** The key of the expiration. */
  key: string
  /** The next earnings report before it, in words; null for none. */
  earnings: string | null
  /** The ex-dividend dates before it, in words. */
  exDividend: string[]
}

const EARNINGS_TIME: Record<string, string> = {
  before_open: 'before the open',
  after_close: 'after the close',
}

/** The events of each expiration of the ticket's legs that count, from the chain: the earnings
 * report and the ex-dividend dates that fall before it. An expiration that the chain does not
 * list has none. */
export function eventsOf(
  legs: readonly TicketLeg[],
  expirations: readonly ChainExpiration[],
  head: ChainHead | null,
): Map<string, Events> {
  const byKey = new Map(expirations.map((e) => [e.key, e]))
  const events = new Map<string, Events>()
  for (const leg of legs) {
    const key = leg.expiration
    if (!key || events.has(key) || !counts(leg)) continue
    const expiration = byKey.get(key)
    if (expiration === undefined) continue
    let earnings: string | null = null
    if (expiration.earningsBefore && head !== null && head.earnings !== '') {
      const when = EARNINGS_TIME[head.earningsTime] ?? ''
      earnings = [head.earnings, when, head.earningsEstimated ? 'estimated' : '']
        .filter((part) => part !== '')
        .join(', ')
    }
    const exDividend = expiration.exDividend.map((date, i) =>
      expiration.exDividendProjected[i] ? `${date}, projected` : date,
    )
    events.set(key, { key, earnings, exDividend })
  }
  return events
}

/** A dividend that the payoff pays the ticket's stock, in words. */
export function dividendWords(dividend: TicketDividend): string {
  const projected = dividend.projected ? ', projected from the last payment' : ''
  return `${fixed(dividend.cash, 2)} a share, ex ${dividend.exDate}${projected}`
}

// ------------------------------------------------------------------ a held position (WB-14)

export interface HeldDraft {
  kind: 'stock' | 'option'
  quantity: string
  expiration: string
  strike: string
  right: 'call' | 'put'
  cost: string
}

function number(text: string): number | null {
  const trimmed = text.trim().replace(/^−/, '-')
  if (trimmed === '') return null
  const value = Number(trimmed)
  return Number.isFinite(value) ? value : null
}

/** The leg of a held position as typed. Only what is no number, or no whole one for the quantity,
 * is refused here; what is no ticket is the backend's to say (422). */
export function heldLeg(draft: HeldDraft): { leg: TicketLeg } | { error: string } {
  if (draft.quantity.trim() === '')
    return { error: 'Type the quantity: bought above zero, sold below' }
  const quantity = wholeNumber(draft.quantity)
  if (quantity === null)
    return { error: notWhole(draft.quantity, draft.kind === 'stock' ? 100 : 1) }
  const cost = number(draft.cost)
  if (cost === null) return { error: 'Type the purchase price a share' }
  if (draft.kind === 'stock') return { leg: { quantity, held: true, cost, out: false } }
  const strike = number(draft.strike)
  if (draft.expiration === '') return { error: 'Choose the expiration' }
  if (strike === null) return { error: 'Type the strike' }
  return {
    leg: {
      quantity,
      held: true,
      cost,
      out: false,
      expiration: draft.expiration,
      strike,
      right: draft.right,
    },
  }
}

// ------------------------------------------------------------------ early assignment (PRB-06)

const STATES: Record<AssignmentState, string> = {
  [AssignmentState.UNSPECIFIED]: 'not judged',
  [AssignmentState.LOW]: 'low',
  [AssignmentState.WATCH]: 'watch',
  [AssignmentState.HIGH]: 'high',
}

export interface AssignmentLine {
  /** The short contracts: "−2 6100 call 2026-12-18". */
  what: string
  /** Low, watch, high, or "not judged" with its reason. Never a percentage. */
  state: string
  level: 'low' | 'watch' | 'high' | null
  /** The dollars at stake and the time value, or the reason. */
  text: string
}

export function assignmentOf(a: Assignment): AssignmentLine {
  const right = a.right === TicketRight.CALL ? 'call' : 'put'
  const what = `−${a.contracts} ${a.strike} ${right} ${dateOfKey(a.expiration)}`
  const level =
    a.state === AssignmentState.LOW
      ? 'low'
      : a.state === AssignmentState.WATCH
        ? 'watch'
        : a.state === AssignmentState.HIGH
          ? 'high'
          : null
  const text =
    level === null
      ? a.reason
      : [
          a.dollars !== undefined ? `${dollars(a.dollars)} at stake` : '',
          a.extrinsic !== undefined ? `time value ${dollars(a.extrinsic)}` : '',
          a.exDate !== '' ? `ex ${a.exDate}` : '',
        ]
          .filter((part) => part !== '')
          .join(' · ')
  return { what, state: STATES[a.state], level, text }
}
