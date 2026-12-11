import type { Locator, Page } from '@playwright/test'
import { expect, logIn, test } from './app.ts'
import { type MadeUp, nearest45, type Options, serveMadeUp, STRIKES, UNDERLYING } from './madeup.ts'

// The rule of a change on the page (WP-1.5R, part 2; channel.proto, `Change`; the review of
// 2026-12-05, "The workbench screen"): what the page holds when a statement is named, a refused
// view that mends itself, the bounds of the head, a table that is read again, and a side that the
// session of the stream has not confirmed.
//
// On the made-up chain in its `delta` mode (`madeup.ts`): it sends a row when the row came into
// what is asked or when its value moved, and never else, as the backend does. Without `streamMs`
// no value moves, so a row that the page emptied, or never took, stays as it is for the test to
// see. The fake market of the suite's backend moves every second and would fill it again.

const STRIKE_ROW = 27

const grid = (page: Page): Locator => page.getByTestId('chain-grid')
const head = (page: Page, key: string): Locator => page.getByTestId(`head-${key}`)
const listRow = (page: Page, key: string): Locator => page.getByTestId(`expiration-${key}`)
const chain = (page: Page): Locator => page.getByRole('region', { name: 'Option chain' })
const strikeRow = (page: Page, key: string, strike: number): Locator =>
  grid(page).locator(`[data-expiration="${key}"][data-strike="${strike}"]`)

/** The asks of the calls in the rows of an expiration that are in view below its head, by their
 * strike. Every strike of the made-up chain lists a call with an ask. */
function asks(page: Page, key: string): Promise<[number, string][]> {
  return page.evaluate((key) => {
    const view = document.querySelector('[data-testid="chain-grid"]')?.getBoundingClientRect()
    const top = document.querySelector(`[data-testid="head-${key}"]`)?.getBoundingClientRect()
    if (!view || !top) return []
    const found: [number, string][] = []
    for (const row of Array.from(document.querySelectorAll(`[data-expiration="${key}"]`))) {
      const box = row.getBoundingClientRect()
      if (box.bottom <= top.bottom + 0.5 || box.top >= view.bottom - 0.5) continue
      const ask = row.querySelector('[data-col="call.ask"]')
      found.push([Number(row.getAttribute('data-strike')), ask?.textContent?.trim() ?? ''])
    }
    return found.sort((a, b) => a[0] - b[0])
  }, key)
}

/** Every row in view has its values: none is empty. */
async function filled(page: Page, key: string): Promise<void> {
  await expect
    .poll(async () => {
      const rows = await asks(page, key)
      return rows.length > 10 ? rows.filter(([, text]) => !/^\d+\.\d\d$/.test(text)) : null
    })
    .toEqual([])
}

/** The page has stated what it has in view: no statement came for half a second. */
async function rested(page: Page, made: MadeUp): Promise<number> {
  let count = -1
  while (count !== made.topics.length) {
    count = made.topics.length
    await page.waitForTimeout(500)
  }
  return count
}

async function openMadeUp(
  page: Page,
  options: Options = {},
): Promise<{ made: MadeUp; key: string }> {
  const made = await serveMadeUp(page, { delta: true, ...options })
  await logIn(page, `/?wire=json#/workbench?symbol=${UNDERLYING}`, 'Workbench')
  const key = nearest45().key
  await expect(page.getByTestId('money')).toBeVisible()
  await filled(page, key)
  return { made, key }
}

/** Scroll the grid by so many strike rows, down or up. */
function scrollBy(page: Page, rows: number): Promise<void> {
  return grid(page).evaluate((element, by) => void (element.scrollTop += by), rows * STRIKE_ROW)
}

function strikesOf(topic: { window?: { low?: number; high?: number }[] }): number[] {
  return (topic.window ?? []).map(
    ({ low, high }) =>
      STRIKES.filter((k) => k >= (low ?? Infinity) && k <= (high ?? -Infinity)).length,
  )
}

test('a change that the backend never served leaves no row empty', async ({ page, errors }) => {
  const { made, key } = await openMadeUp(page)
  const stated = await rested(page, made)
  // Two scrolls, and the backend takes up only the second: the first is overtaken. Its answer
  // brings what the second view has and the last view that it told had not. The rows that the
  // first view had left and the second has again are not among them.
  made.skip()
  await scrollBy(page, 12)
  await expect.poll(() => made.topics.length).toBe(stated + 1)
  await scrollBy(page, -6)
  await expect.poll(() => made.topics.length).toBe(stated + 2)
  await filled(page, key)
  // Every statement has its number, and they rise.
  expect(made.statements.every((n, i) => n > 0 && (i === 0 || n > made.statements[i - 1]))).toBe(
    true,
  )
  expect(errors).toEqual([])
})

test('an expiration that is closed and opened again goes on with its rows', async ({
  page,
  errors,
}) => {
  const { made, key } = await openMadeUp(page)
  const stated = await rested(page, made)
  // The statement without the expiration is overtaken by the one that has it again: for the
  // backend the page never let its rows go, so it sends none of them anew.
  made.skip()
  await head(page, key).click()
  await expect(listRow(page, key)).toHaveAttribute('aria-expanded', 'false')
  await expect.poll(() => made.topics.length).toBe(stated + 1)
  await listRow(page, key).click()
  await expect(page.getByTestId('money')).toBeVisible()
  await expect.poll(() => made.topics.length).toBeGreaterThan(stated + 1)
  await filled(page, key)
  expect(errors).toEqual([])
})

test('a view that is refused is stated again, once', async ({ page }) => {
  const { made, key } = await openMadeUp(page)
  const stated = await rested(page, made)
  made.refuse()
  await scrollBy(page, 12)
  // The page asks the underlying alone, reads its tables again and states its view anew.
  await expect
    .poll(() => made.topics.slice(stated + 1).some((topic) => (topic.window ?? []).length === 0))
    .toBe(true)
  await filled(page, key)
  await expect(page.getByTestId('chain-state')).toHaveCount(0)
  await expect(chain(page)).not.toHaveAttribute('data-old')

  // A view that is refused again after that is not asked a third time: the chain says so.
  await rested(page, made)
  made.refuse(2)
  await scrollBy(page, 12)
  await expect(page.getByTestId('chain-state')).toHaveText('ended')
  await expect(chain(page)).toHaveAttribute('data-old', 'true')
})

test('the page states its view within the bounds that the head states', async ({
  page,
  errors,
}) => {
  // Half the strikes of the page's own constant, and a margin that would take more.
  const { made, key } = await openMadeUp(page, {
    bounds: { windows: 8, strikes: 60, listed: 40 },
    marginViews: 2,
  })
  await scrollBy(page, 40)
  await rested(page, made)
  await filled(page, key)
  await expect(page.getByTestId('chain-state')).toHaveCount(0)
  const most = Math.max(...made.topics.flatMap(strikesOf))
  expect(most).toBeGreaterThan(40)
  expect(most).toBeLessThanOrEqual(60)
  expect(errors).toEqual([])
})

test('a table that is read again keeps its rows, and has the strike that came', async ({
  page,
  errors,
}) => {
  test.setTimeout(60_000)
  const { made, key } = await openMadeUp(page)
  await rested(page, made)
  const before = await asks(page, key)
  // A table is read again at most every 10 s.
  await page.waitForTimeout(10_000)
  // A strike is listed between two rows in view: the backend reads its documents anew and sends
  // a snapshot, whose rows have a strike that the page's table does not.
  const [below, above] = [before[4][0], before[5][0]]
  const strike = (below + above) / 2
  expect(STRIKES.includes(strike)).toBe(false)
  made.list(strike)
  await expect(strikeRow(page, key, strike).locator('[data-col="call.ask"]')).toHaveText(
    /^\d+\.\d\d$/,
  )
  // No row is sent again after the snapshot: what the table's reading empties stays empty.
  await filled(page, key)
  await expect(grid(page)).toHaveAttribute('aria-rowcount', String(60 + STRIKES.length + 1 + 1))
  expect(errors).toEqual([])
})

test('a side that the new session of the stream has not confirmed says so', async ({
  page,
  control,
  errors,
}) => {
  test.setTimeout(60_000)
  const { made, key } = await openMadeUp(page)
  await rested(page, made)
  // Strikes that list both sides: the made-up chain has no put at a half.
  const strikes = (await asks(page, key)).map(([strike]) => strike).filter((k) => k % 1 === 0)
  const [held, other] = [strikes[2], strikes[4]]
  const cell = (strike: number, side: string) =>
    strikeRow(page, key, strike).locator(`[data-col="${side}.bid"]`)
  await expect(strikeRow(page, key, held)).not.toHaveAttribute('data-unconfirmed')
  await expect(page.getByTestId('last')).not.toHaveAttribute('data-old')

  made.hold(key, held, 'call')
  await control.dropStream(3)
  // No session of the stream: nothing of the chain is live, and it says why.
  await expect(page.getByTestId('chain-state')).toHaveText('no stream')
  await expect(chain(page)).toHaveAttribute('data-old', 'true')
  await expect(page.getByTestId('last')).toHaveAttribute('data-old', 'true')
  // The stream is back, and the feed confirms every quote but the one that is held back.
  await expect(page.getByTestId('chain-state')).toHaveCount(0, { timeout: 30_000 })
  await expect(chain(page)).not.toHaveAttribute('data-old')
  await expect(page.getByTestId('last')).not.toHaveAttribute('data-old')
  await expect(strikeRow(page, key, held)).toHaveAttribute('data-unconfirmed', 'call')
  await expect(cell(held, 'call')).toHaveClass(/(^| )old( |$)/)
  await expect(cell(held, 'call')).toHaveAttribute(
    'title',
    /^Not confirmed since the stream came back at \d\d:\d\d:\d\d ET$/,
  )
  await expect(cell(held, 'put')).not.toHaveClass(/(^| )old( |$)/)
  await expect(strikeRow(page, key, other)).not.toHaveAttribute('data-unconfirmed')
  await expect(cell(other, 'call')).not.toHaveAttribute('title')
  expect(errors).toEqual([])
})
