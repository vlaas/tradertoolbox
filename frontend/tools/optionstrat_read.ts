/** What the comparison with OptionStrat knows of OptionStrat (WB-11, QA-06): how its strategy
 * builder is addressed, how the summary above its table reads, and what agreeing means. Plain
 * functions; `optionstrat.ts` opens the pages.
 *
 * Found on 2026-11-29 (WP-1.3R part 3; `docs/acceptance/R1.md`), by looking, not from a
 * description of the site, so any of it may change:
 *
 * - The builder takes a whole structure in its address, without a login:
 *   `/build/custom/SPY/` and the legs, separated by commas. A leg is `.SPY261218C740@12.5`: the
 *   contract, and after `@` the entry price that was typed. A minus before it sells one; `x2`,
 *   or `x-2` for sold, is the quantity. Shares are `SPYx100@741.37`.
 * - The summary is a row of labels and values: NET DEBIT or NET CREDIT, MAX LOSS, MAX PROFIT,
 *   BREAKEVEN or BREAKEVENS, and others that come from its quotes and are not read here.
 *   A loss is written as a positive amount. What has no end is "Infinite".
 * - The page rewrites the address in its own form. The legs it ends with are compared with the
 *   legs that were asked, so a leg that it dropped or changed is noticed. */

export interface Leg {
  /** Signed: contracts of an option, shares of stock. */
  quantity: number
  /** The typed entry price, per share. */
  price: number
  /** Null for shares. */
  right: 'call' | 'put' | null
  strike: number | null
}

/** One structure with the application's figures, as `backend/tools/expiry_figures.py --json`
 * writes it. */
export interface Structure {
  name: string
  underlying: string
  /** 2026-12-18 */
  expiration: string
  legs: Leg[]
  /** Dollars; null when unlimited. A loss is negative. */
  max_profit: number | null
  max_loss: number | null
  profit_unlimited: boolean
  loss_unlimited: boolean
  breakevens: number[]
}

export const SITE = 'https://optionstrat.com'

/** One leg in the builder's own form: `.SPY261218C740@12.5`, `.SPY261218P720x-2@4.1`,
 * `SPYx100@741.37`. */
export function legText(underlying: string, expiration: string, leg: Leg): string {
  const price = `@${leg.price}`
  if (leg.right === null) return `${underlying}x${leg.quantity}${price}`
  const day = expiration.replaceAll('-', '').slice(2)
  const contract = `.${underlying}${day}${leg.right === 'call' ? 'C' : 'P'}${leg.strike}`
  if (leg.quantity === 1) return `${contract}${price}`
  if (leg.quantity === -1) return `-${contract}${price}`
  return `${contract}x${leg.quantity}${price}`
}

/** The builder's address of a structure. */
export function address(structure: Structure): string {
  const legs = structure.legs.map((leg) => legText(structure.underlying, structure.expiration, leg))
  return `${SITE}/build/custom/${structure.underlying}/${legs.join(',')}`
}

/** The legs of a builder address, each as `contract quantity price`, sorted: the same for
 * every way of writing the same legs. Null when the address is no builder address. */
export function legsOf(url: string): string[] | null {
  const path = decodeURIComponent(url.split(/[?#]/, 1)[0])
  const match = /\/build\/[^/]+\/[^/]+\/([^/]+)$/.exec(path)
  if (match === null) return null
  const legs: string[] = []
  for (const text of match[1].split(',')) {
    const leg = /^(-?)(\.?[A-Z]+[0-9A-Z.]*?)(?:x(-?\d+))?(?:@([\d.]+))?$/.exec(text)
    if (leg === null) return null
    const quantity = Number(leg[3] ?? 1) * (leg[1] === '-' ? -1 : 1)
    legs.push(`${leg[2]} ${quantity} ${leg[4] === undefined ? '?' : Number(leg[4])}`)
  }
  return legs.sort()
}

export type Amount = number | 'unlimited'

/** What the summary of a builder page says of the figures at expiry. */
export interface Summary {
  net: { kind: 'debit' | 'credit'; amount: number } | null
  maxProfit: Amount
  maxLoss: Amount
  breakevens: number[]
}

const LABEL = /^[A-Z][A-Z. ]*:$/

/** The values of the summary by their labels: a value is the lines after its label, up to the
 * next label. */
function values(text: string): Map<string, string> {
  const found = new Map<string, string>()
  let label: string | null = null
  for (const line of text.split('\n').map((line) => line.trim())) {
    if (LABEL.test(line)) {
      label = line.slice(0, -1)
      if (!found.has(label)) found.set(label, '')
      else label = null // a label that comes again further down the page is not the summary's
    } else if (label !== null && line !== '') {
      found.set(label, `${found.get(label)} ${line}`.trim())
    }
  }
  return found
}

function dollars(text: string): number[] {
  return [...text.matchAll(/\$([\d,]+(?:\.\d+)?)/g)].map((m) => Number(m[1].replaceAll(',', '')))
}

function amount(text: string | undefined): Amount | null {
  if (text === undefined) return null
  if (/infinite|unlimited/i.test(text)) return 'unlimited'
  const [value] = dollars(text)
  return value ?? null
}

/** The summary in the text of a builder page, or null when the page has none that can be read:
 * the site changed, or it did not show the builder. */
export function readSummary(text: string): Summary | null {
  const found = values(text)
  const maxProfit = amount(found.get('MAX PROFIT'))
  const maxLoss = amount(found.get('MAX LOSS'))
  const breakevens = found.get('BREAKEVENS') ?? found.get('BREAKEVEN')
  if (maxProfit === null || maxLoss === null || breakevens === undefined) return null
  const debit = amount(found.get('NET DEBIT'))
  const credit = amount(found.get('NET CREDIT'))
  const net =
    typeof debit === 'number'
      ? { kind: 'debit' as const, amount: debit }
      : typeof credit === 'number'
        ? { kind: 'credit' as const, amount: credit }
        : null
  return { net, maxProfit, maxLoss, breakevens: dollars(breakevens).sort((a, b) => a - b) }
}

/** OptionStrat shows a breakeven to the cent, and a profit or a loss to the cent or in whole
 * dollars when it has no cents. Two figures agree when they are the same to the cent. */
export const CENT = 0.005

const same = (a: number, b: number) => Math.abs(a - b) <= CENT + 1e-9

function money(value: Amount): string {
  return value === 'unlimited' ? 'unlimited' : value.toFixed(2)
}

/** Where OptionStrat's figures differ from the application's, in words; none when they agree.
 * A loss is compared as an amount: the application writes it negative, OptionStrat positive. */
export function differences(structure: Structure, summary: Summary): string[] {
  const found: string[] = []
  const ours = (value: number | null, unlimited: boolean): Amount =>
    unlimited || value === null ? 'unlimited' : Math.abs(value)
  const figure = (name: string, mine: Amount, theirs: Amount) => {
    const agree =
      mine === 'unlimited' || theirs === 'unlimited' ? mine === theirs : same(mine, theirs)
    if (!agree) found.push(`${name}: the application ${money(mine)}, OptionStrat ${money(theirs)}`)
  }
  figure(
    'maximum profit',
    ours(structure.max_profit, structure.profit_unlimited),
    summary.maxProfit,
  )
  figure('maximum loss', ours(structure.max_loss, structure.loss_unlimited), summary.maxLoss)
  const mine = [...structure.breakevens].sort((a, b) => a - b)
  const theirs = summary.breakevens
  if (mine.length !== theirs.length || mine.some((price, i) => !same(price, theirs[i]))) {
    const list = (prices: number[]) => prices.map((p) => p.toFixed(2)).join(', ') || 'none'
    found.push(`breakevens: the application ${list(mine)}, OptionStrat ${list(theirs)}`)
  }
  return found
}

/** One line of figures, for the report. */
export function figuresText(maxProfit: Amount, maxLoss: Amount, breakevens: number[]): string {
  const prices = breakevens.map((p) => p.toFixed(2)).join(', ') || 'none'
  return `maximum profit ${money(maxProfit)}   maximum loss ${money(maxLoss)}   breakevens ${prices}`
}
