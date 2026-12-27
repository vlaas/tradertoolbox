import type { Locator, Page } from '@playwright/test'
import { Api, type Control, expect, hide, type Leg, logIn, streamSymbol, test } from './app.ts'

// The ticket and probability panels of the workbench (WP-1.6; WB-05, WB-06, WB-08, WB-09,
// WB-12 to WB-15; PRB-01): on the fake broker, against the suite's real backend, whose quotes
// move and whose ticket topic tells the panel twice a second. What the panel holds between those
// messages (a typed price, a name, an open control, the record ahead of the evaluation) is tested
// here, and not on the made-up chain, which serves the chain topic alone.
//
// The backend of an engine keeps its tickets, its saved tickets and its selection from test to
// test: every test starts from none (`Api.clear`), and leaves none.

const FIRST = 'SPXW:2026-12-31'
const option = (
  quantity: number,
  strike: number,
  right: 'call' | 'put',
  expiration = FIRST,
): Leg => ({ quantity, expiration, strike, right, held: false })
const CONDOR = [
  option(1, 5800, 'put'),
  option(-1, 5900, 'put'),
  option(-1, 6100, 'call'),
  option(1, 6200, 'call'),
]

const panel = (page: Page): Locator => page.getByTestId('ticket')
const rows = (page: Page): Locator => panel(page).getByTestId('ticket-leg')
const leg = (page: Page, id: string): Locator => panel(page).locator(`[data-leg="${id}"]`)
const said = (page: Page): Locator => panel(page).getByTestId('ticket-said')
/** The ticket's state, in the line under the legs (WP-1.7S, S3: the header's chip until then). */
const state = (page: Page): Locator => panel(page).getByTestId('ticket-state')
const numbers = (page: Page): Locator => page.getByTestId('probabilities')
/** A number of a model: in the ticket's compact row since WP-1.7S, S3. */
const number = (page: Page, model: string, kind: string): Locator =>
  panel(page).getByTestId(`number-${model}-${kind}`)
/** The breakevens: in the payoff's second row since WP-1.7S, S2, and there alone since S3. */
const breakevens = (page: Page): Locator => page.getByTestId('payoff-levels')
const limit = (page: Page): Locator => panel(page).getByTestId('limit')
const chainCell = (page: Page, strike: number, column: string): Locator =>
  page
    .getByTestId('chain-grid')
    .locator(`[data-expiration="${FIRST}"][data-strike="${strike}"] [data-col="${column}"]`)
/** A price per unit as the panel writes it. */
const PRICE = /^\d+\.\d\d$/

/** The workbench of a symbol, from no ticket. With `legs`, a working ticket of them is made and
 * selected first, and its values are waited for. */
async function open(
  page: Page,
  baseURL: string | undefined,
  symbol = 'SPX',
  legs?: Leg[],
  address = '/',
) {
  await logIn(page)
  const api = new Api(page, baseURL ?? '')
  await api.clear()
  let id: string | null = null
  if (legs !== undefined) {
    id = (await api.create(symbol, legs)).id
    await api.select(id)
  }
  await page.goto(`${address}#/workbench?symbol=${symbol}`)
  await expect(page.getByRole('main', { name: 'Workbench' })).toBeVisible()
  await expect(panel(page)).toBeVisible()
  if (legs !== undefined) {
    await expect(rows(page)).toHaveCount(legs.length)
    await expect(panel(page).getByTestId('ticket-mid')).toHaveText(PRICE)
  }
  return { api, id }
}

test.afterEach(async ({ page, baseURL }) => {
  await new Api(page, baseURL ?? '').clear().catch(() => {})
})

test('an empty ticket says so, and what needs a ticket waits for one', async ({
  page,
  baseURL,
  errors,
}) => {
  await open(page, baseURL)
  await expect(panel(page)).toContainText('No legs yet')
  await expect(rows(page)).toHaveCount(0)
  await expect(panel(page).getByTestId('ticket-name')).toBeDisabled()
  await expect(panel(page).getByRole('button', { name: 'Save' })).toBeDisabled()
  await expect(panel(page).getByRole('button', { name: 'Clear' })).toBeDisabled()
  await expect(limit(page)).toBeDisabled()
  await expect(numbers(page)).toContainText('No ticket yet.')
  // Market-implied first, and chosen.
  await expect(numbers(page).getByRole('group', { name: 'Model' }).getByRole('button')).toHaveText([
    'Market-implied',
    'Platform replica',
  ])
  await expect(page.getByTestId('model-market_implied')).toHaveAttribute('aria-pressed', 'true')
  expect(errors).toEqual([])
})

test('an iron condor shows its legs, its totals, its breakevens, its name and both models', async ({
  page,
  baseURL,
  errors,
}) => {
  await open(page, baseURL, 'SPX', CONDOR)
  expect(await rows(page).evaluateAll((all) => all.map((r) => r.getAttribute('data-leg')))).toEqual(
    [
      'new|SPXW:2026-12-31|5800|put',
      'new|SPXW:2026-12-31|5900|put',
      'new|SPXW:2026-12-31|6100|call',
      'new|SPXW:2026-12-31|6200|call',
    ],
  )
  const short = leg(page, 'new|SPXW:2026-12-31|5900|put')
  await expect(short.getByTestId('ticket-quantity')).toHaveText('−1')
  await expect(short).toContainText('2026-12-31')
  await expect(short).toContainText('Put')
  // A credit of one unit, per share; the units short in the line under the legs, in words in its
  // title (WP-1.7S, S3).
  await expect(panel(page).getByTestId('ticket-units')).toHaveText('1 unit · ×100')
  await expect(panel(page).getByTestId('ticket-units')).toHaveAttribute(
    'title',
    '1 unit of the new legs · $100 a point of their prices',
  )
  await expect(panel(page).getByTestId('ticket-natural')).toHaveText(PRICE)
  await expect(panel(page).getByTestId('ticket-natural')).toHaveAttribute('data-side', 'credit')
  await expect(limit(page)).toHaveValue(PRICE)
  await expect(panel(page).getByTestId('limit-side')).toHaveText('cr')
  await expect(panel(page).getByRole('button', { name: 'MKT' })).toHaveAttribute(
    'aria-pressed',
    'true',
  )
  // The breakevens are in the payoff's second row, and not in the ticket (WB-05, amended
  // 2026-12-11).
  await expect(breakevens(page)).toHaveText(/^BE [\d,]+\.\d\d \/ [\d,]+\.\d\d · EM/)
  await expect(panel(page)).not.toContainText('Breakevens')
  // The money row: short labels, their sentences in their titles, the signs kept.
  const totals = panel(page).getByTestId('ticket-totals')
  await expect(totals).toContainText('Max profit')
  await expect(totals).toContainText(/Max loss\s*−\$[\d,]+/)
  await expect(totals).toContainText(/BPR\s*\$[\d,]+/)
  await expect(totals).toContainText(/Ext\s*\$[\d,]+/)
  await expect(totals).toContainText(/P\/L now\s*−?\$[\d,]+/)
  await expect(totals.getByTitle(/^Buying power reduction/)).toHaveCount(1)
  // The generated name until one is typed.
  await expect(panel(page).getByTestId('ticket-name')).toHaveValue('Iron condor SPX 31 Dec')
  await expect(panel(page).getByTestId('ticket-name')).toHaveClass(/auto/)

  // The market-implied model in the ticket's compact row: POP leads, in bold (PRB-01), then the
  // CVaR and the expected P/L, each tagged with its model; the levels stay in the probabilities.
  await expect(number(page, 'market_implied', 'POP')).toContainText(/POP\s*MI[e!]*\s*\d+\.\d %/)
  await expect(number(page, 'market_implied', 'POP')).toHaveClass(/lead/)
  await expect(number(page, 'market_implied', 'EXPECTED_PL')).toContainText(/E\[P\/L\]\s*MI/)
  await expect(number(page, 'market_implied', 'EXPECTED_PL')).toContainText('$')
  expect(
    await panel(page)
      .locator('[data-testid^="number-"]')
      .evaluateAll((all) => all.map((one) => one.getAttribute('data-testid'))),
  ).toEqual([
    'number-market_implied-POP',
    'number-market_implied-CVAR',
    'number-market_implied-EXPECTED_PL',
  ])
  await expect(number(page, 'market_implied', 'POP')).toHaveAttribute(
    'title',
    /^POP, market-implied/,
  )
  await expect(numbers(page).locator('[data-testid^="number-"]')).toHaveCount(0)
  // The compact row is boxes as the money row's, lower: seven in one row, at every width, and no
  // value cut (the owner at the look of S3, 2026-12-11).
  const rowsOfFigures = () =>
    totals.evaluate((figures) => {
      const boxes = (selector: string) =>
        Array.from(figures.querySelectorAll<HTMLElement>(selector)).map((box) => ({
          top: Math.round(box.getBoundingClientRect().top),
          height: box.getBoundingClientRect().height,
          cut: Array.from(box.children).some((part) => part.scrollWidth > part.clientWidth + 1),
        }))
      return { money: boxes('.money > .box'), compact: boxes('.compact .number') }
    })
  for (const size of [
    { width: 1440, height: 900 },
    { width: 1024, height: 600 },
    { width: 800, height: 560 },
  ]) {
    await page.setViewportSize(size)
    await expect
      .poll(async () => {
        const { money, compact } = await rowsOfFigures()
        return {
          boxes: [money.length, compact.length],
          rows: [
            new Set(money.map((one) => one.top)).size,
            new Set(compact.map((one) => one.top)).size,
          ],
          lower: compact.every((one) => one.height < money[0].height),
          cut: [...money, ...compact].some((one) => one.cut),
        }
      })
      .toEqual({ boxes: [5, 7], rows: [1, 1], lower: true, cut: false })
  }
  await page.setViewportSize({ width: 1440, height: 900 })
  await expect(numbers(page).locator('.levels tbody tr')).toHaveCount(4)
  // The switch names the model; the caption says the time of its smile (the owner, 2026-12-07).
  await expect(numbers(page).getByTestId('model-caption')).toContainText('Smile @ ')
  await expect(numbers(page).getByTestId('model-caption')).toHaveAttribute(
    'title',
    /^Market-implied/,
  )
  await expect(panel(page).getByTestId('ticket-dte')).toHaveText(/^DTE: \d+$/)
  await expect(number(page, 'tastytrade_replica', 'POP')).toHaveCount(0)
  // The replica: its own three numbers, and none of the other model.
  await page.getByTestId('model-tastytrade_replica').click()
  await expect(number(page, 'tastytrade_replica', 'POP')).toContainText(
    /POP\s*PR[e!]*\s*(\d+ %|> 99\.5 %)/,
  )
  await expect(number(page, 'tastytrade_replica', 'P50')).toBeVisible()
  await expect(number(page, 'tastytrade_replica', 'CVAR')).toBeVisible()
  await expect(number(page, 'market_implied', 'POP')).toHaveCount(0)
  await expect(numbers(page).locator('.levels')).toHaveCount(0)
  // The choice is the person's, kept in the browser.
  await page.reload()
  await expect(page.getByTestId('model-tastytrade_replica')).toHaveAttribute('aria-pressed', 'true')
  await page.getByTestId('model-market_implied').click()
  expect(errors).toEqual([])
})

test("a click in the chain makes a row, and the row's control steps it through zero in its place, where it stays, and removes it", async ({
  page,
  baseURL,
  errors,
}) => {
  const { api } = await open(page, baseURL)
  await expect(chainCell(page, 6050, 'call.bid')).toHaveText(PRICE)
  await chainCell(page, 6050, 'call.bid').click()
  const row = leg(page, 'new|SPXW:2026-12-31|6050|call')
  await expect(row.getByTestId('ticket-quantity')).toHaveText('−1')

  await row.getByTestId('ticket-quantity').click()
  const control = page.getByTestId('ticket-quantity-control')
  await expect(control).toBeVisible()
  await expect(control.getByLabel('Quantity')).toHaveText('−1')
  await control.getByRole('button', { name: 'One less of the 6050 call of 2026-12-31' }).click()
  await expect(control.getByLabel('Quantity')).toHaveText('−2')
  // The chain's mark follows the record, as the row does.
  await expect(chainCell(page, 6050, 'call.quantity')).toHaveText('−2')
  expect((await api.working()).body.legs.map((one) => one.quantity)).toEqual([-2])

  // A second leg after it, so that its place can be seen.
  await chainCell(page, 6050, 'put.ask').click()
  await expect(rows(page)).toHaveCount(2)
  await row.getByTestId('ticket-quantity').click()
  await expect(control).toBeVisible()
  const more = control.getByRole('button', { name: 'One more of the 6050 call of 2026-12-31' })
  await more.click()
  await expect(control.getByLabel('Quantity')).toHaveText('−1')
  await more.click()
  // At zero the leg stays, in the record and in its place: its row grey and in italics, the
  // chain's mark too, and the control open (the owner, 2026-12-07; in the record since WP-1.6Z:
  // until then the record held no leg at zero and the chain showed none).
  await expect(control.getByLabel('Quantity')).toHaveText('0')
  await expect(row).toHaveClass(/idle/)
  await expect(row.getByTestId('ticket-quantity')).toHaveText('0')
  await expect(row.getByTestId('ticket-quantity')).toHaveAccessibleName(
    'Quantity of the 6050 call of 2026-12-31: 0, not counted',
  )
  await expect(chainCell(page, 6050, 'call.quantity')).toHaveText('0')
  await expect(chainCell(page, 6050, 'call.quantity').getByTestId('quantity')).toHaveClass(/idle/)
  expect((await api.working()).body.legs.map((one) => one.quantity)).toEqual([0, 1])
  // It counts for nothing: the ticket is the put bought alone, and the line beneath says so.
  await expect(panel(page).getByTestId('ticket-name')).toHaveValue(/^Long put SPX /)
  await expect(panel(page).getByTestId('ticket-legs-count')).toHaveText('1 leg, 1 not counted')
  // One step more gives it a side again, bought, where it stands: first.
  await more.click()
  await expect(row.getByTestId('ticket-quantity')).toHaveText('+1')
  await expect(row).not.toHaveClass(/idle/)
  expect(await rows(page).evaluateAll((all) => all.map((r) => r.getAttribute('data-leg')))).toEqual(
    ['new|SPXW:2026-12-31|6050|call', 'new|SPXW:2026-12-31|6050|put'],
  )

  // A leg left at zero stays when its control closes, and through a reload of the page.
  const put = leg(page, 'new|SPXW:2026-12-31|6050|put')
  await page.keyboard.press('Escape')
  await put.getByTestId('ticket-quantity').click()
  await control.getByRole('button', { name: 'One less of the 6050 put of 2026-12-31' }).click()
  await expect(put).toHaveClass(/idle/)
  await page.keyboard.press('Escape')
  await expect(control).toBeHidden()
  await expect(rows(page)).toHaveCount(2)
  await expect(put).toHaveClass(/idle/)
  // Its row has its quote, as any leg's.
  await expect(put.locator('[role="cell"]').nth(7)).toHaveText(/\d+\.\d\d/)
  await page.reload()
  await expect(rows(page)).toHaveCount(2)
  await expect(leg(page, 'new|SPXW:2026-12-31|6050|put')).toHaveClass(/idle/)

  // Remove takes a leg away for good, at zero too, and the control with it.
  await leg(page, 'new|SPXW:2026-12-31|6050|put').getByTestId('ticket-quantity').click()
  await expect(control.getByLabel('Quantity')).toHaveText('0')
  await control.getByRole('button', { name: 'Remove the 6050 put of 2026-12-31' }).click()
  await expect(control).toBeHidden()
  await expect(rows(page)).toHaveCount(1)
  await expect(chainCell(page, 6050, 'put.quantity')).toHaveText('')
  expect((await api.working()).body.legs.map((one) => one.quantity)).toEqual([1])
  expect(errors).toEqual([])
})

test('a leg is left out by its quantity control and taken back in: its row stays, and the figures are those of the other legs', async ({
  page,
  baseURL,
  errors,
}) => {
  // WP-1.6Z (decided 2026-12-09): the control is in the quantity pop-up; the leg keeps its
  // quantity and its side, and is in no figure while it is out. A straddle sold at a strike that
  // the chain has in view, so that its marks are seen too.
  const { api } = await open(page, baseURL, 'SPX', [
    option(-1, 6050, 'call'),
    option(-1, 6050, 'put'),
  ])
  const name = panel(page).getByTestId('ticket-name')
  await expect(name).toHaveValue(/^Short straddle SPX /)
  const levels = breakevens(page)
  await expect(levels).toHaveText(/^BE [\d,]+\.\d\d \/ [\d,]+\.\d\d/)
  const two = (await levels.innerText()).trim()
  const put = leg(page, 'new|SPXW:2026-12-31|6050|put')
  await put.getByTestId('ticket-quantity').click()
  const control = page.getByTestId('ticket-quantity-control')
  const out = control.getByRole('button', { name: 'Leave the 6050 put of 2026-12-31 out' })
  await expect(out).toHaveAttribute('aria-pressed', 'false')
  await out.click()

  // The control stays open, pressed; the row is grey and in italics, with its quantity.
  await expect(out).toHaveAttribute('aria-pressed', 'true')
  await expect(control).toBeVisible()
  await expect(control.getByLabel('Quantity')).toHaveText('−1')
  await expect(put).toHaveClass(/idle/)
  await expect(put).toHaveAttribute('data-counts', 'false')
  await expect(put.getByTestId('ticket-quantity')).toHaveText('−1')
  await expect(put.getByTestId('ticket-quantity')).toHaveAccessibleName(
    'Quantity of the 6050 put of 2026-12-31: −1, left out',
  )
  await expect(put).toHaveAttribute('title', /Left out of the calculation/)
  // It keeps its quote, and brings no credit and no debit as it stands.
  await expect(put.locator('[role="cell"]').nth(7)).toHaveText(/^\d+\.\d\d/)
  await expect(put.locator('.leg-side')).toHaveText('')
  await expect(leg(page, 'new|SPXW:2026-12-31|6050|call').locator('.leg-side')).toHaveText('cr')
  const stored = (await api.working()).body.legs
  expect(stored.map((one) => [one.quantity, one.out])).toEqual([
    [-1, false],
    [-1, true],
  ])
  // The ticket is the call sold alone: its name, one breakeven, the line beneath the legs.
  await expect(name).toHaveValue(/^Short call SPX /)
  await expect(panel(page).getByTestId('ticket-legs-count')).toHaveText('1 leg, 1 not counted')
  await expect(levels).not.toHaveText(two)
  // The chain: the mark muted with its quantity, the bid not tinted; the other leg as it was.
  const mark = chainCell(page, 6050, 'put.quantity').getByTestId('quantity')
  await expect(mark).toHaveText('−1')
  await expect(mark).toHaveClass(/idle/)
  await expect(chainCell(page, 6050, 'put.bid')).not.toHaveClass(/sold/)
  await expect(chainCell(page, 6050, 'call.bid')).toHaveClass(/sold/)

  // A step changes its quantity and leaves it out.
  await control.getByRole('button', { name: 'One less of the 6050 put of 2026-12-31' }).click()
  await expect(control.getByLabel('Quantity')).toHaveText('−2')
  await expect(out).toHaveAttribute('aria-pressed', 'true')
  await expect(name).toHaveValue(/^Short call SPX /)
  await control.getByRole('button', { name: 'One more of the 6050 put of 2026-12-31' }).click()
  await expect(control.getByLabel('Quantity')).toHaveText('−1')

  // Back in: the figures of the straddle again.
  await out.click()
  await expect(out).toHaveAttribute('aria-pressed', 'false')
  await expect(put).not.toHaveClass(/idle/)
  await expect(name).toHaveValue(/^Short straddle SPX /)
  await expect(panel(page).getByTestId('ticket-legs-count')).toHaveText('2 legs')
  await expect(chainCell(page, 6050, 'put.bid')).toHaveClass(/sold/)
  expect((await api.working()).body.legs.every((one) => one.out === false)).toBe(true)
  await page.keyboard.press('Escape')
  expect(errors).toEqual([])
})

test('a ticket whose legs all do not count is an empty ticket with its rows, and is saved and loaded with them', async ({
  page,
  baseURL,
  errors,
}) => {
  // Decided 2026-12-09: evaluated as the empty ticket is; Save is allowed, and keeps the legs.
  const parked: Leg[] = [{ ...option(0, 5900, 'put') }, { ...option(-1, 6100, 'call'), out: true }]
  const { api } = await open(page, baseURL, 'SPX')
  const made = await api.create('SPX', parked)
  await api.select(made.id)
  await expect(rows(page)).toHaveCount(2)
  await expect(rows(page).nth(0)).toHaveClass(/idle/)
  await expect(rows(page).nth(1)).toHaveClass(/idle/)
  await expect(panel(page).getByTestId('ticket-name')).toHaveValue('New ticket')
  await expect(panel(page).getByTestId('ticket-mid')).toHaveText('—')
  await expect(panel(page).getByTestId('ticket-dte')).toHaveText('')
  await expect(panel(page).getByTestId('ticket-legs-count')).toHaveText('0 legs, 2 not counted')
  // The rows have their quotes all the same.
  await expect(rows(page).nth(1).locator('[role="cell"]').nth(7)).toHaveText(/^\d+\.\d\d/)
  // No number has a value: there is nothing to count, and the number says why, as an empty
  // ticket's does.
  await expect(number(page, 'market_implied', 'POP')).toBeVisible()
  await expect(number(page, 'market_implied', 'POP')).not.toContainText(/\d %/)

  const save = panel(page).getByRole('button', { name: 'Save' })
  await expect(save).toBeEnabled()
  await save.click()
  await expect(save).toHaveClass(/saved/)
  const clear = panel(page).getByRole('button', { name: 'Clear' })
  await expect(clear).toBeEnabled()
  await clear.click()
  await expect(rows(page)).toHaveCount(0)
  // Clear makes a new ticket and selects it (WP-1.8, part 3b, decision 4).
  expect((await api.working(made.id)).body.legs).toEqual([])

  await panel(page).getByRole('button', { name: 'Tickets', exact: true }).click()
  const list = page.getByRole('list', { name: 'Saved tickets of SPX' })
  await expect(list).toContainText('0 legs, 2 not counted')
  await list
    .getByRole('button', { name: /New ticket/ })
    .first()
    .click()
  await expect(rows(page)).toHaveCount(2)
  expect((await api.working()).body.legs.map((one) => [one.quantity, one.out])).toEqual([
    [0, false],
    [-1, true],
  ])
  expect(errors).toEqual([])
})

test('the limit is typed with the side of the mid, stepped by cents, held while the mid moves, and follows the mid again', async ({
  page,
  baseURL,
  errors,
}) => {
  const { api } = await open(page, baseURL, 'SPX', CONDOR)
  const market = panel(page).getByRole('button', { name: 'MKT' })
  const body = async () => (await api.working()).body

  // A typed price takes the side of the mid: this condor is a credit.
  await limit(page).fill('1.25')
  await limit(page).press('Enter')
  await expect.poll(async () => (await body()).limit).toBe(1.25)
  await expect(limit(page)).toHaveValue('1.25')
  await expect(market).toHaveAttribute('aria-pressed', 'false')
  await expect(panel(page).locator('.field.entered')).toHaveCount(1)

  // A side typed with it wins.
  await limit(page).fill('2 db')
  await limit(page).press('Enter')
  await expect.poll(async () => (await body()).limit).toBe(-2)
  await expect(panel(page).getByTestId('limit-side')).toHaveText('db')

  // Five quick clicks are five cents, larger on its side.
  const more = panel(page).getByRole('button', { name: 'One cent more' })
  for (let i = 0; i < 5; i++) await more.click()
  await expect.poll(async () => (await body()).limit).toBe(-2.05)
  await panel(page).getByRole('button', { name: 'One cent less' }).click()
  await expect.poll(async () => (await body()).limit).toBe(-2.04)

  // What is typed is held while the ticket's messages come, and Esc puts the field back.
  await limit(page).fill('9.99')
  await page.waitForTimeout(1500)
  await expect(limit(page)).toHaveValue('9.99')
  await limit(page).press('Escape')
  await expect(limit(page)).toHaveValue('2.04')
  expect((await body()).limit).toBe(-2.04)

  // Something that is no price is said, and nothing is sent.
  await limit(page).fill('abc')
  await limit(page).press('Enter')
  await expect(said(page)).toContainText('is not a price')
  expect((await body()).limit).toBe(-2.04)

  // MKT: the limit follows the mid again.
  await market.click()
  await expect.poll(async () => (await body()).limit).toBeNull()
  await expect(market).toHaveAttribute('aria-pressed', 'true')
  expect(errors).toEqual([])
})

/** The middle of three prices of a leg's row: bid, mid, ask. */
const midCell = (page: Page, id: string): Locator => leg(page, id).getByRole('cell').nth(7)

test('a price on the half cent is one price: in the row, the mid, the limit and its steps', async ({
  page,
  baseURL,
  errors,
  control,
}) => {
  // The review of 2026-12-14: no mid of the suite lay on the half cent. A bought call quoted 1.06
  // at 1.07 was "1.06 db" in the ticket and 1.07 in its row, and 100 shares had the bid for mid.
  const call = `new|${FIRST}|6200|call`
  const symbol = streamSymbol(FIRST, 'C', 6200)
  const mid = panel(page).getByTestId('ticket-mid')
  const steps = async (api: Api, shown: number, side: 1 | -1) => {
    const word = side > 0 ? 'cr' : 'db'
    await expect(mid).toHaveText(shown.toFixed(2))
    await expect(mid).toHaveAttribute('data-side', side > 0 ? 'credit' : 'debit')
    await expect(limit(page)).toHaveValue(shown.toFixed(2))
    await expect(panel(page).getByTestId('limit-side')).toHaveText(word)
    for (const [name, by] of [
      ['One cent more', 0.01],
      ['One cent less', -0.01],
    ] as const) {
      await panel(page).getByRole('button', { name }).click()
      await expect.poll(async () => (await api.working()).body.limit).not.toBeNull()
      expect((await api.working()).body.limit).toBeCloseTo(side * (shown + by), 9)
      await panel(page).getByRole('button', { name: 'MKT' }).click()
      await expect.poll(async () => (await api.working()).body.limit).toBeNull()
      await expect(limit(page)).toHaveValue(shown.toFixed(2))
    }
  }
  try {
    await control.quote(symbol, 1.06, 1.07)
    await control.quote('SPY', 599.61, 599.62)
    const { api, id } = await open(page, baseURL, 'SPX', [option(1, 6200, 'call')])
    await expect(midCell(page, call)).toContainText('1.07')
    await steps(api, 1.07, -1)
    await api.replace(await api.ticket(id ?? ''), [option(-1, 6200, 'call')])
    await expect(leg(page, call).getByTestId('ticket-quantity')).toHaveText('−1')
    await steps(api, 1.07, 1)

    const shares = await api.create('SPY', [{ quantity: 100, held: false }])
    await api.select(shares.id)
    await page.goto('/#/workbench?symbol=SPY')
    await expect(midCell(page, 'new|stock')).toContainText('599.62')
    await steps(api, 599.62, -1)
  } finally {
    await control.release(symbol)
    await control.release('SPY')
  }
  expect(errors).toEqual([])
})

test('an entered limit goes with its legs: the next leg is priced at its own mid, and the field is off between', async ({
  page,
  baseURL,
  errors,
}) => {
  // The reviewer's case (2026-12-14): a put spread at 12.50 cr, both legs removed, one click on the
  // ask of a call. The call was counted as sold for 12.50: a maximum loss of "$1,250", POP 100 %.
  const { api } = await open(page, baseURL, 'SPX', [
    option(1, 5800, 'put'),
    option(-1, 5900, 'put'),
  ])
  const market = panel(page).getByRole('button', { name: 'MKT' })
  const more = panel(page).getByRole('button', { name: 'One cent more' })
  const side = panel(page).getByTestId('limit-side')
  const entered = panel(page).locator('.field.entered')
  const off = async () => {
    await expect(limit(page)).toBeDisabled()
    await expect(limit(page)).toHaveValue('—')
    await expect(side).toHaveText('')
    await expect(entered).toHaveCount(0)
    await expect(more).toBeDisabled()
    // There is no order, so nothing follows the market either.
    await expect(market).toBeDisabled()
    await expect(market).toHaveAttribute('aria-pressed', 'false')
    await expect(panel(page).getByRole('group', { name: 'Limit' })).toHaveAttribute(
      'title',
      /No new leg counts/,
    )
  }
  await limit(page).fill('12.50 cr')
  await limit(page).press('Enter')
  await expect.poll(async () => (await api.working()).body.limit).toBe(12.5)
  await expect(entered).toHaveCount(1)
  for (const strike of [5800, 5900]) {
    await leg(page, `new|${FIRST}|${strike}|put`).getByTestId('ticket-quantity').click()
    await page
      .getByTestId('ticket-quantity-control')
      .getByRole('button', { name: /^Remove / })
      .click()
    await expect(leg(page, `new|${FIRST}|${strike}|put`)).toHaveCount(0)
  }
  await off()
  expect((await api.working()).body.limit).toBeNull()

  await chainCell(page, 6050, 'call.ask').click()
  await expect(rows(page)).toHaveCount(1)
  await expect(limit(page)).toHaveValue(PRICE)
  await expect(limit(page)).toBeEnabled()
  await expect(side).toHaveText('db')
  await expect(entered).toHaveCount(0)
  await expect(market).toHaveAttribute('aria-pressed', 'true')
  expect((await api.working()).body.limit).toBeNull()
  // A bought call can lose what it cost, and wins by far not always.
  await expect(panel(page).getByTitle(/^Maximum loss/)).toContainText('−$')
  await expect(number(page, 'market_implied', 'POP')).toContainText(/\d\d?\.\d %/)
  await expect(number(page, 'market_implied', 'POP')).not.toContainText('100')

  // The last new leg left out takes the limit with it, and does not bring it back.
  await limit(page).fill('3')
  await limit(page).press('Enter')
  await expect.poll(async () => (await api.working()).body.limit).toBe(-3)
  const call = leg(page, `new|${FIRST}|6050|call`)
  await call.getByTestId('ticket-quantity').click()
  const out = page
    .getByTestId('ticket-quantity-control')
    .getByRole('button', { name: /^Leave .* out/ })
  await out.click()
  await off()
  await out.click()
  await expect(limit(page)).toBeEnabled()
  await expect(entered).toHaveCount(0)
  expect((await api.working()).body.limit).toBeNull()
  await page.keyboard.press('Escape')

  // Held legs alone are no order.
  await api.replace(await api.working(), [{ ...option(1, 6100, 'call'), held: true, cost: 40 }])
  await expect(leg(page, `held|${FIRST}|6100|call`)).toBeVisible()
  await off()
  expect(errors).toEqual([])
})

test('a price that is being typed goes when the last new leg goes elsewhere', async ({
  page,
  baseURL,
  errors,
}) => {
  const { api, id } = await open(page, baseURL, 'SPX', [option(1, 6100, 'call')])
  await limit(page).fill('9.99')
  const held = { ...option(1, 6100, 'call'), held: true, cost: 40 }
  const without = await api.replace(await api.ticket(id ?? ''), [held])
  await expect(limit(page)).toBeDisabled()
  await expect(limit(page)).toHaveValue('—')
  await api.replace(without, [held, option(1, 6200, 'call')])
  await expect(limit(page)).toBeEnabled()
  await expect(limit(page)).not.toHaveValue('9.99')
  // Dropped with its leg, and no edit: nothing was sent, and nothing is said of it.
  await expect(said(page)).toHaveCount(0)
  await expect(limit(page)).toHaveValue(PRICE)
  expect((await api.ticket(id ?? '')).body.limit).toBeNull()
  expect(errors).toEqual([])
})

test('the name is typed, kept while the messages come, and given back to the generated one', async ({
  page,
  baseURL,
  errors,
}) => {
  const { api } = await open(page, baseURL, 'SPX', CONDOR)
  const name = panel(page).getByTestId('ticket-name')
  // Typing starts from the generated name: a suffix is added to it (the owner, 2026-12-07).
  await name.click()
  await name.press('End')
  await name.pressSequentially(' wide')
  await name.press('Enter')
  await expect.poll(async () => (await api.working()).body.name).toBe('Iron condor SPX 31 Dec wide')
  await name.fill('Wide condor')
  await page.waitForTimeout(1200)
  await expect(name).toHaveValue('Wide condor')
  await name.press('Enter')
  await expect.poll(async () => (await api.working()).body.name).toBe('Wide condor')
  await expect(name).toHaveClass(/named/)

  // Esc leaves the name as it was.
  await name.fill('Something else')
  await name.press('Escape')
  await expect(name).toHaveValue('Wide condor')

  // No Auto button (the owner, 2026-12-07): an empty name is the generated one.
  await name.fill('')
  await name.press('Enter')
  await expect.poll(async () => (await api.working()).body.name).toBeNull()
  await expect(name).toHaveValue('Iron condor SPX 31 Dec')
  await expect(name).toHaveClass(/auto/)
  expect(errors).toEqual([])
})

test('save keeps the ticket, load puts it back, and a saved ticket can be deleted', async ({
  page,
  baseURL,
  errors,
}) => {
  const { api } = await open(page, baseURL, 'SPX', CONDOR)
  // Save keeps its word, and a green line says that the ticket is unchanged since (the owner,
  // 2026-12-07).
  const save = panel(page).getByRole('button', { name: 'Save', exact: true })
  await save.click()
  await expect(save).toHaveClass(/saved/)
  // An icon since WP-1.7S, S3: its word is its name.
  await expect(save).toHaveAccessibleName('Save')
  await expect(save).toHaveAttribute('title', 'Saved; unchanged since')
  expect((await api.saved('SPX')).map((one) => one.name)).toEqual(['Iron condor SPX 31 Dec'])

  // The working ticket changes: the button can save again.
  await chainCell(page, 6050, 'call.bid').click()
  await expect(rows(page)).toHaveCount(5)
  await expect(save).not.toHaveClass(/saved/)

  await panel(page).getByRole('button', { name: 'Tickets', exact: true }).click()
  const menu = page.getByRole('dialog', { name: 'Tickets of SPX' })
  await expect(menu).toBeVisible()
  await expect(menu.getByRole('list', { name: 'Saved tickets of SPX' })).toContainText('4 legs')
  await menu.getByRole('button', { name: /^Iron condor SPX 31 Dec/ }).click()
  await expect(menu).toBeHidden()
  await expect(rows(page)).toHaveCount(4)
  expect((await api.working()).body.legs).toHaveLength(4)

  await panel(page).getByRole('button', { name: 'Tickets', exact: true }).click()
  await menu.getByRole('button', { name: 'Delete the saved ticket Iron condor SPX 31 Dec' }).click()
  await expect(menu).toContainText('Nothing saved yet.')
  expect(await api.saved('SPX')).toEqual([])
  expect(errors).toEqual([])
})

test('save asks before it replaces a saved ticket of other legs, and loses none', async ({
  page,
  baseURL,
  errors,
}) => {
  // The review of 2026-12-14: two condors of one expiration have one generated name, and the first
  // was gone without a word.
  const { api, id } = await open(page, baseURL, 'SPX', CONDOR)
  const NAME = 'Iron condor SPX 31 Dec'
  const WIDE = [
    option(1, 5700, 'put'),
    option(-1, 5800, 'put'),
    option(-1, 6200, 'call'),
    option(1, 6300, 'call'),
  ]
  const save = panel(page).getByRole('button', { name: 'Save', exact: true })
  const question = page.getByTestId('save-question')
  const name = panel(page).getByTestId('ticket-name')
  const kept = async () =>
    (await api.saved('SPX')).map((one) => [one.name, one.body.legs.map((leg) => leg.strike)])
  await save.click()
  await expect(save).toHaveClass(/saved/)
  // The same legs at another limit: the copy is replaced as before, with no question.
  await limit(page).fill('3 cr')
  await limit(page).press('Enter')
  await expect(save).not.toHaveClass(/saved/)
  await save.click()
  await expect(save).toHaveClass(/saved/)
  await expect(question).toBeHidden()

  // Another condor of the expiration. The question stands before anything is saved.
  await api.replace(await api.ticket(id ?? ''), WIDE)
  await expect(leg(page, `new|${FIRST}|6300|call`)).toBeVisible()
  await save.click()
  await expect(question).toBeVisible()
  await expect(question).toContainText(
    `“${NAME}” is saved already, with other legs. Saving replaces it.`,
  )
  expect(await kept()).toEqual([[NAME, [5800, 5900, 6100, 6200]]])
  // Esc leaves it at that.
  await expect(question.getByRole('button', { name: 'Give this one a name' })).toBeFocused()
  await page.keyboard.press('Escape')
  await expect(question).toBeHidden()
  await expect(save).toBeFocused()
  await expect(save).not.toHaveClass(/saved/)
  expect(await kept()).toEqual([[NAME, [5800, 5900, 6100, 6200]]])

  // A name of its own: both are kept.
  await save.click()
  await question.getByRole('button', { name: 'Give this one a name' }).click()
  await expect(question).toBeHidden()
  await expect(name).toBeFocused()
  await page.keyboard.type('Wide condor')
  await page.keyboard.press('Enter')
  await expect(name).toHaveClass(/named/)
  await save.click()
  await expect(save).toHaveClass(/saved/)
  expect((await kept()).sort()).toEqual([
    [NAME, [5800, 5900, 6100, 6200]],
    ['Wide condor', [5700, 5800, 6200, 6300]],
  ])

  // Back under the generated name, and replaced on the person's word.
  await name.fill('')
  await name.press('Enter')
  await expect(name).toHaveValue(NAME)
  await save.click()
  await question.getByRole('button', { name: 'Replace it' }).click()
  await expect(question).toBeHidden()
  await expect(save).toHaveClass(/saved/)
  expect((await kept()).sort()).toEqual([
    [NAME, [5700, 5800, 6200, 6300]],
    ['Wide condor', [5700, 5800, 6200, 6300]],
  ])
  expect(errors).toEqual([])
})

test('stock is added on SPY, and not offered on an index', async ({ page, baseURL, errors }) => {
  const { api } = await open(page, baseURL, 'SPY')
  await panel(page).getByRole('button', { name: '+S: add 100 shares' }).click()
  const stock = leg(page, 'new|stock')
  await expect(stock.getByTestId('ticket-quantity')).toHaveText('+100')
  await expect(stock).toContainText('Stock')
  await expect(panel(page).getByTestId('ticket-units')).toHaveText('1 unit · ×100')
  // The control of stock goes by 100 shares.
  await stock.getByTestId('ticket-quantity').click()
  await page
    .getByTestId('ticket-quantity-control')
    .getByRole('button', { name: '100 more of the shares' })
    .click()
  await expect(stock.getByTestId('ticket-quantity')).toHaveText('+200')
  const legs = (await api.working()).body.legs
  expect(legs).toHaveLength(1)
  expect(legs[0]).toMatchObject({ quantity: 200, held: false })
  // Steps of one, and a typed quantity: below zero is short stock (the owner, 2026-12-07).
  const stockControl = page.getByTestId('ticket-quantity-control')
  await stockControl.getByRole('button', { name: 'One less of the shares' }).click()
  await expect(stock.getByTestId('ticket-quantity')).toHaveText('+199')
  await stockControl.getByLabel('Quantity').fill('-150')
  await stockControl.getByLabel('Quantity').press('Enter')
  await expect(stock.getByTestId('ticket-quantity')).toHaveText('−150')
  const short = (await api.working()).body.legs
  expect(short[0]).toMatchObject({ quantity: -150, held: false })
  await page.keyboard.press('Escape')

  // An index has no shares, and the backend refuses a stock leg on one (422): neither "+S" nor
  // the held form offers stock there (decided 2026-12-11). The chain's head says the kind.
  await page.goto('/#/workbench?symbol=SPX')
  await expect(panel(page)).toContainText('No legs yet')
  await expect(page.getByTestId('last')).toHaveAttribute('title', /^Last trade of SPX, an index\. /)
  await expect(panel(page).getByRole('button', { name: /^\+H/ })).toBeVisible()
  await expect(panel(page).getByRole('button', { name: /^\+S/ })).toHaveCount(0)
  await panel(page).getByRole('button', { name: /^\+H/ }).click()
  const form = page.getByRole('dialog', { name: 'Held positions' })
  await expect(form).toBeVisible()
  await expect(form.getByLabel('Contracts')).toBeVisible()
  await expect(form.getByLabel('Stock')).toHaveCount(0)
  await expect(form).toContainText('options only')
  await page.keyboard.press('Escape')
  await expect(form).toBeHidden()
  expect(errors).toEqual([])
})

test('the control of stock is worked by the keys: it takes the focus, Esc sets nothing, and what is no whole number is refused', async ({
  page,
  baseURL,
  errors,
}) => {
  // By the keys alone: clicks and `fill` hid that the control had no focus, and that Esc in its
  // field set what was typed (the review of 2026-12-14: +100 shares, 700 typed, Esc, and +700).
  const { api, id } = await open(page, baseURL, 'SPY', [{ quantity: 100, held: false }])
  const mark = leg(page, 'new|stock').getByTestId('ticket-quantity')
  const box = page.getByTestId('ticket-quantity-control')
  const field = box.getByLabel('Quantity', { exact: true })
  const shares = async () => (await api.ticket(id ?? '')).body.legs[0].quantity
  const keys = page.keyboard
  /** To the field by the Tab key: WebKit passes over the buttons on its way. */
  const toField = async () => {
    for (let i = 0; i < 4; i++) {
      if (await field.evaluate((one) => one === document.activeElement)) break
      await keys.press('Tab')
    }
    await expect(field).toBeFocused()
    await keys.press('ControlOrMeta+a')
  }

  await mark.focus()
  await keys.press('Enter')
  await expect(box).toBeVisible()
  await expect(box.getByRole('button', { name: '100 fewer of the shares' })).toBeFocused()
  await keys.press('+')
  await expect(mark).toHaveText('+101')
  await keys.press('-')
  await expect(mark).toHaveText('+100')

  // Esc closes it and sets nothing.
  await toField()
  await keys.type('700')
  await expect(field).toHaveValue('700')
  await keys.press('Escape')
  await expect(box).toBeHidden()
  await expect(mark).toBeFocused()
  await page.waitForTimeout(500)
  expect(await shares()).toBe(100)
  await expect(mark).toHaveText('+100')

  // Enter sets, and the control stays open.
  await keys.press('Enter')
  await expect(box).toBeVisible()
  await expect(field).toHaveValue('+100')
  await toField()
  await keys.type('700')
  await keys.press('Enter')
  await expect(mark).toHaveText('+700')
  await expect(box).toBeVisible()

  // What is no whole number is said where it was typed, nothing in the control moves, and the text
  // stays to be mended.
  const places = () =>
    box.evaluate((one) =>
      Array.from(one.querySelectorAll('button, input')).map((b) => {
        const at = b.getBoundingClientRect()
        return [at.left, at.top]
      }),
    )
  const before = await places()
  await keys.press('ControlOrMeta+a')
  await keys.type('12.5')
  await keys.press('Enter')
  const word = box.getByRole('alert')
  await expect(word).toHaveText('“12.5” is not a whole number: type 100, or −100 for short')
  await expect(word).toBeInViewport({ ratio: 1 })
  await expect(field).toHaveValue('12.5')
  expect(await places()).toEqual(before)
  expect(await shares()).toBe(700)
  await keys.press('ControlOrMeta+a')
  await keys.type('-250')
  await expect(word).toHaveCount(0)
  await keys.press('Enter')
  await expect(mark).toHaveText('−250')

  // Left with such a text, the word stands in the line under the legs, and nothing is set.
  await keys.press('ControlOrMeta+a')
  await keys.type('many')
  await panel(page).getByTestId('ticket-natural').click()
  await expect(box).toBeHidden()
  await expect(said(page)).toContainText('“many” is not a whole number')
  expect(await shares()).toBe(-250)
  expect(errors).toEqual([])
})

test('a quantity that was changed elsewhere stays when the field is left untouched', async ({
  page,
  baseURL,
  errors,
}) => {
  const { api, id } = await open(page, baseURL, 'SPY', [{ quantity: 100, held: false }])
  const mark = leg(page, 'new|stock').getByTestId('ticket-quantity')
  const field = page.getByTestId('ticket-quantity-control').getByLabel('Quantity', { exact: true })
  await mark.click()
  await field.focus()
  await api.replace(await api.ticket(id ?? ''), [{ quantity: 300, held: false }])
  await expect(mark).toHaveText('+300')
  await expect(field).toHaveValue('+300')
  await page.keyboard.press('Escape')
  await page.waitForTimeout(500)
  expect((await api.ticket(id ?? '')).body.legs[0].quantity).toBe(300)
  expect(errors).toEqual([])
})

for (const size of [
  { width: 1440, height: 900 },
  { width: 1024, height: 600 },
  { width: 800, height: 560 },
]) {
  test(`no price of a row and no name of a model is cut at ${size.width} by ${size.height}`, async ({
    page,
    baseURL,
    errors,
    control,
  }) => {
    // The review of 2026-12-14: the mid of stock ended in "…" at 1440 by 900, and from $1,000 its
    // last digit was lost.
    await page.setViewportSize(size)
    try {
      await open(page, baseURL, 'SPY', [{ quantity: 100, held: false }])
      for (const [bid, ask, shown] of [
        [599.61, 599.62, '599.62'],
        [1234.55, 1234.56, '1234.56'],
      ] as const) {
        await control.quote('SPY', bid, ask)
        await expect(midCell(page, 'new|stock')).toContainText(shown)
        const cut = await leg(page, 'new|stock').evaluate((row) =>
          Array.from(row.querySelectorAll('[role="cell"]'))
            .flatMap((cell) => [cell, ...Array.from(cell.querySelectorAll('*'))])
            .filter((one) => one.scrollWidth > one.clientWidth && one.clientWidth > 0)
            .map((one) => `${one.textContent?.trim()}: ${one.scrollWidth} in ${one.clientWidth}`),
        )
        expect(cut).toEqual([])
      }
      // "Platform repli…" at 1440 by 900, and both names at 800 by 560 (the same review).
      for (const name of ['Market-implied', 'Platform replica']) {
        const button = numbers(page).getByRole('button', { name, exact: true })
        expect(await button.evaluate((one) => one.scrollWidth - one.clientWidth)).toBe(0)
      }
    } finally {
      // Until the price is the market's again: the chain of the next page opens at the price it
      // finds, and at 1,234.56 no strike of the next test is in view.
      await control.release('SPY')
      await expect(midCell(page, 'new|stock')).toContainText(/^[56]\d\d\./)
    }
    expect(errors).toEqual([])
  })
}

test('a held position is entered with its purchase price, and the switch shows cost or now', async ({
  page,
  baseURL,
  errors,
}) => {
  // A covered call with the stock held: the owner's case of WB-14 and WB-15.
  const { api } = await open(page, baseURL, 'SPY')
  const held = () => page.getByRole('dialog', { name: 'Held positions' })
  const add = async (fields: (form: Locator) => Promise<void>) => {
    await panel(page).getByRole('button', { name: '+H: held positions' }).click()
    const form = held()
    await expect(form).toBeVisible()
    await fields(form)
    await form.getByRole('button', { name: 'Add' }).click()
    await expect(form).toBeHidden()
  }
  await add(async (form) => {
    await form.getByLabel('Stock').check()
    await form.getByLabel('Shares').fill('100')
    await form.getByLabel('Purchase price a share').fill('580')
  })
  const stock = leg(page, 'held|stock')
  // A held leg is marked by the dashed line of its quantity alone (the owner, 2026-12-07).
  await expect(stock.getByTestId('ticket-quantity')).toHaveClass(/held/)
  await expect(stock.getByTestId('ticket-quantity')).toHaveAccessibleName(
    'Quantity of the held shares: +100',
  )
  await expect(stock).toContainText('cost')
  await expect(stock).toContainText('580.00')

  const key = await page.evaluate(() => location.hash.match(/open=([^&,]+)/)?.[1] ?? '')
  const expiration = decodeURIComponent(key)
  expect(expiration).toMatch(/^SPY:/)
  await add(async (form) => {
    await form.getByLabel('Option').check()
    await form.getByLabel('Contracts').fill('-1')
    await form.getByLabel('Strike').fill('610')
    await form.getByLabel('Purchase price a share').fill('4.5')
  })
  const call = leg(page, `held|${expiration}|610|call`)
  await expect(call.getByTestId('ticket-quantity')).toHaveText('−1')
  const legs = (await api.working()).body.legs
  expect(legs).toHaveLength(2)
  expect(legs[0]).toMatchObject({ quantity: 100, held: true, cost: 580 })
  expect(legs[1]).toMatchObject({ quantity: -1, held: true, cost: 4.5, expiration, strike: 610 })
  // The chain shows the held leg muted, and its quantity.
  await expect(
    page
      .getByTestId('chain-grid')
      .locator(`[data-expiration="${expiration}"][data-strike="610"] [data-col="call.quantity"]`),
  ).toContainText('−1')

  // The switch, in the pop-up of "+H" (decided 2026-12-11): the held legs at their price now, and
  // back. It stays open while the switch is used.
  await panel(page).getByRole('button', { name: '+H: held positions' }).click()
  const now = held().getByRole('button', { name: 'now', exact: true })
  await expect(now).toBeEnabled()
  await now.click()
  await expect.poll(async () => (await api.working()).body.basis).toBe('now')
  await expect(stock).not.toContainText('cost')
  await expect(now).toHaveAttribute('aria-pressed', 'true')
  await held().getByRole('button', { name: 'cost', exact: true }).click()
  await expect.poll(async () => (await api.working()).body.basis).toBe('cost')
  await page.keyboard.press('Escape')
  await expect(held()).toBeHidden()

  // Its purchase price is changed from its row.
  await stock.getByTestId('ticket-cost').click()
  const cost = page.getByRole('dialog', { name: 'Purchase price of the held shares' })
  await cost.getByLabel('Purchase price a share').fill('575.5')
  await cost.getByRole('button', { name: 'Set' }).click()
  await expect(stock.getByTestId('ticket-cost')).toHaveText('575.50')
  expect((await api.working()).body.legs[0]).toMatchObject({ held: true, cost: 575.5 })

  // A held leg goes through zero in its place, and on to short, with its purchase price. At
  // zero it is a leg of the record, with its dashed line and its price (WP-1.6Z).
  await stock.getByTestId('ticket-quantity').click()
  const control = page.getByTestId('ticket-quantity-control')
  const fewer = control.getByRole('button', { name: '100 fewer of the held shares' })
  await fewer.click()
  await expect(stock).toHaveClass(/idle/)
  await expect(stock.getByTestId('ticket-quantity')).toHaveClass(/held/)
  await expect(stock.getByTestId('ticket-cost')).toHaveText('575.50')
  expect((await api.working()).body.legs[0]).toMatchObject({ quantity: 0, held: true, cost: 575.5 })
  // Typed back and left out: stock and held legs have the same control.
  await control.getByLabel('Quantity').fill('100')
  await control.getByLabel('Quantity').press('Enter')
  await expect(stock).not.toHaveClass(/idle/)
  const out = control.getByRole('button', { name: 'Leave the held shares out' })
  await out.click()
  await expect(stock).toHaveClass(/idle/)
  await expect(stock.getByTestId('ticket-quantity')).toHaveText('+100')
  expect((await api.working()).body.legs[0]).toMatchObject({ quantity: 100, out: true })
  await out.click()
  await expect(stock).not.toHaveClass(/idle/)
  await fewer.click()
  await fewer.click()
  await expect(stock.getByTestId('ticket-quantity')).toHaveText('−100')
  expect((await api.working()).body.legs[0]).toMatchObject({
    quantity: -100,
    held: true,
    cost: 575.5,
  })
  await page.keyboard.press('Escape')
  expect(errors).toEqual([])
})

test('a leg without a bid is an estimate, and says so', async ({
  page,
  baseURL,
  control,
  errors,
}) => {
  const put = streamSymbol(FIRST, 'P', 5800)
  await control.quote(put, 0, 1.5)
  try {
    await open(page, baseURL, 'SPX', [option(1, 5800, 'put'), option(-1, 5900, 'put')])
    const mark = leg(page, 'new|SPXW:2026-12-31|5800|put').locator('abbr', { hasText: /^e$/ })
    await expect(mark).toBeVisible()
    await expect(mark).toHaveAttribute('title', /no bid/)
    await expect(panel(page).locator('.price abbr', { hasText: /^e$/ })).toBeVisible()
  } finally {
    await control.release(put)
  }
  expect(errors).toEqual([])
})

test('the first row stays one line at 1024 by 600 with the mark of notes and the days, and its buttons stay where they are when the note goes', async ({
  page,
  baseURL,
  control,
  errors,
}) => {
  // Found at the close of WP-1.8, part 3 (measured in WebKit and Firefox, not in Chromium): while the
  // mark of notes and "DTE" both stood in the row it took a second line, and the collapse button went
  // from the end of the first line to the second and back when the note went. A click that met the
  // jump did nothing. A leg without a bid gives a note that stays (the estimate) until the bid is back.
  await page.setViewportSize({ width: 1024, height: 600 })
  const put = streamSymbol(FIRST, 'P', 5800)
  await control.quote(put, 0, 1.5)
  const name = panel(page).getByTestId('ticket-name')
  const collapse = panel(page).getByTestId('collapse')
  const middle = async (one: Locator) => {
    const box = await one.boundingBox()
    if (box === null) throw new Error('not drawn')
    return { x: Math.round(box.x + box.width / 2), y: Math.round(box.y + box.height / 2) }
  }
  try {
    await open(page, baseURL, 'SPX', CONDOR)
    await expect(panel(page).getByTestId('ticket-noted')).toBeVisible()
    await expect(panel(page).getByTestId('ticket-dte')).toHaveText(/^DTE: \d+$/)
    const noted = await middle(collapse)
    // One line: the collapse button stands level with the name.
    expect(noted.y).toBe((await middle(name)).y)
    await control.release(put)
    await expect(panel(page).getByTestId('ticket-noted')).toHaveCount(0, { timeout: 15_000 })
    expect(await middle(collapse)).toEqual(noted)
  } finally {
    await control.release(put)
  }
  expect(errors).toEqual([])
})

test('the events before an expiration are marked on its legs (WB-08)', async ({
  page,
  baseURL,
  errors,
}) => {
  // AAPL of the fake: earnings in 9 days and an ex-dividend date in 11, both before 2026-12-04.
  await open(page, baseURL, 'AAPL', [option(-1, 200, 'call', 'AAPL:2026-12-04')])
  const row = leg(page, 'new|AAPL:2026-12-04|200|call')
  await expect(row.locator('abbr', { hasText: /^E$/ })).toHaveAttribute('title', /^Earnings /)
  await expect(row.locator('abbr', { hasText: /^D$/ })).toHaveAttribute('title', /^Ex-dividend /)
  await panel(page).getByRole('button', { name: 'About Ticket' }).click()
  await expect(page.getByTestId('ticket-events')).toContainText('2026-12-04: earnings')
  expect(errors).toEqual([])
})

async function dropAndReturn(page: Page, control: Control): Promise<void> {
  // The fake accepts no session for 2 s: the backend's next attempt comes about 15 s later.
  await control.dropStream(2)
  await expect(state(page)).toHaveText('Not live: no stream')
  await expect(panel(page).getByTestId('ticket-totals')).toHaveClass(/old/)
  await expect(rows(page).first()).toHaveClass(/old/)
  await expect(numbers(page).getByTestId('model-caption')).toContainText('Not live: no stream')
  await expect(state(page)).toHaveCount(0, { timeout: 30_000 })
}

test('a drop of the stream mutes the ticket until its legs are quoted again', async ({
  page,
  baseURL,
  control,
  errors,
}) => {
  test.setTimeout(60_000)
  await open(page, baseURL, 'SPX', CONDOR)
  await expect(rows(page).first()).toHaveAttribute('data-state', 'live')
  await dropAndReturn(page, control)
  await expect(panel(page).getByTestId('ticket-totals')).not.toHaveClass(/old/)
  await expect(rows(page).first()).toHaveAttribute('data-state', 'live')
  expect(errors).toEqual([])
})

test('a market-implied number whose fit took a quote that the stream has not confirmed is not live, and says why', async ({
  page,
  baseURL,
  control,
  errors,
}) => {
  test.setTimeout(120_000)
  // Contracts of the smile near the money, out of the money on each side, answer no new session:
  // every fit after the return counts them as not live (decision 1 of 2026-12-05).
  const silent = [
    ...[6040, 6045, 6050, 6055].map((strike) => streamSymbol(FIRST, 'C', strike)),
    ...[6000, 6005, 6010, 6015].map((strike) => streamSymbol(FIRST, 'P', strike)),
  ]
  await open(page, baseURL, 'SPX', CONDOR)
  const pop = number(page, 'market_implied', 'POP')
  await expect(pop).toHaveAttribute('data-state', 'live', { timeout: 40_000 })
  for (const symbol of silent) await control.noQuote(symbol)
  try {
    await dropAndReturn(page, control)
    await expect(pop).toHaveAttribute('data-state', 'stale')
    await expect(pop).toHaveClass(/old/)
    await expect(pop).toHaveAttribute(
      'title',
      /that the stream has not confirmed since it came back/,
      {
        timeout: 60_000,
      },
    )
    // The legs themselves are live again: the number is judged by its fit.
    await expect(rows(page).first()).toHaveAttribute('data-state', 'live')
  } finally {
    for (const symbol of silent) await control.quoteAgain(symbol)
  }
  expect(errors).toEqual([])
})

test('a level says in each of its cells what that cell is', async ({ page, baseURL, errors }) => {
  // The review of 2026-12-14: the title of "Below" stood on every cell of the row.
  await open(page, baseURL, 'SPX', CONDOR)
  const row = numbers(page).getByRole('row').filter({ hasText: '5900.00' })
  await expect(row).toHaveCount(1)
  const cells = row.getByRole('cell')
  await expect(cells.nth(0)).toHaveAttribute('title', 'A short strike: 5900.00')
  for (const [at, name] of [
    [1, 'Below'],
    [2, 'Above'],
    [3, 'Touch'],
  ] as const) {
    const text = (await cells.nth(at).textContent()) ?? ''
    expect(text).toMatch(/^\d+\.\d$/)
    await expect(cells.nth(at)).toHaveAttribute(
      'title',
      new RegExp(`^${name}, market-implied: \\d+\\.\\d %\\. at 2026-12-31`),
    )
  }
  expect(errors).toEqual([])
})

test('the probabilities of shares alone, and of a ticket in which nothing counts, say why there are none', async ({
  page,
  baseURL,
  errors,
}) => {
  // The review of 2026-12-14: the panel was blank.
  const { api, id } = await open(page, baseURL, 'SPY', [{ quantity: 100, held: false }])
  const why = numbers(page).getByTestId('no-numbers')
  await expect(why).toHaveText(
    'No number: no option leg: the distribution is that of an expiration',
  )
  await page.getByTestId('model-tastytrade_replica').click()
  await expect(why).toHaveText(/^No number: \S/)
  await page.getByTestId('model-market_implied').click()
  await api.replace(await api.ticket(id ?? ''), [{ quantity: 100, held: false, out: true }])
  await expect(leg(page, 'new|stock')).toHaveClass(/idle/)
  await expect(why).toHaveText(/^No number: \S/)
  expect(errors).toEqual([])
})

test('early assignment is muted with the totals while the stream is away', async ({
  page,
  baseURL,
  control,
  errors,
}) => {
  test.setTimeout(60_000)
  // SPY's options can be exercised early: a short call has its line.
  await open(page, baseURL, 'SPY', [
    { quantity: -1, expiration: 'SPY:2026-12-31', strike: 610, right: 'call', held: false },
  ])
  const line = numbers(page).getByTestId('assignment')
  await expect(line).toBeVisible()
  await expect(line).not.toHaveClass(/old/)
  await control.dropStream(3)
  await expect(panel(page).getByTestId('ticket-totals')).toHaveClass(/old/)
  await expect(line).toHaveClass(/old/)
  await expect(line).toHaveAttribute('title', /^Not live/)
  await expect(panel(page).getByTestId('ticket-totals')).not.toHaveClass(/old/, { timeout: 30_000 })
  await expect(line).not.toHaveClass(/old/)
  expect(errors).toEqual([])
})

for (const size of [
  { width: 1440, height: 900 },
  { width: 1024, height: 600 },
  { width: 800, height: 560 },
]) {
  test(`the information boxes stand whole in the window at ${size.width} by ${size.height}`, async ({
    page,
    baseURL,
    errors,
  }) => {
    // The review of 2026-12-14: the box of the ticket was cut by 11 px at 1024 by 600.
    await page.setViewportSize(size)
    await open(page, baseURL, 'SPX', CONDOR)
    for (const label of [
      'About Option chain',
      'About Ticket',
      'About Probabilities',
      'About Payoff',
    ]) {
      const icon = page.getByRole('button', { name: label })
      await icon.scrollIntoViewIfNeeded()
      await icon.click()
      const box = page.getByRole('region', { name: label })
      await expect(box).toBeVisible()
      const at = await box.boundingBox()
      expect(at?.y, label).toBeGreaterThanOrEqual(0)
      expect((at?.y ?? 0) + (at?.height ?? 0), label).toBeLessThanOrEqual(size.height)
      expect(at?.height, label).toBeGreaterThan(150)
      await page.keyboard.press('Escape')
      await expect(box).toBeHidden()
    }
    expect(errors).toEqual([])
  })
}

test('a number without a value says why, under its own model', async ({
  page,
  baseURL,
  errors,
}) => {
  // The replica has no rule for a stock leg (`s3t.analysis.replica`).
  await open(page, baseURL, 'SPY', [{ quantity: 100, held: false }])
  await page.getByTestId('model-tastytrade_replica').click()
  // A dash in its place, and why in its title (the owner, 2026-12-07: the words did not fit).
  await expect(number(page, 'tastytrade_replica', 'POP').getByTestId('reason')).toHaveText('—')
  await expect(number(page, 'tastytrade_replica', 'POP')).toHaveAttribute(
    'title',
    /no value: the replica has no rule for a stock leg/,
  )
  await expect(number(page, 'tastytrade_replica', 'POP')).toHaveAttribute(
    'title',
    /^POP, platform replica/,
  )
  await numbers(page).getByRole('button', { name: 'About Probabilities' }).click()
  await expect(page.getByRole('region', { name: 'About Probabilities' })).toContainText(
    'POP, platform replica: the replica has no rule for a stock leg',
  )
  await page.keyboard.press('Escape')
  await page.getByTestId('model-market_implied').click()
  expect(errors).toEqual([])
})

test('a ticket whose evaluation is behind its record says so', async ({
  page,
  baseURL,
  errors,
}) => {
  // The test stands between the page and the backend, in the JSON form, and holds back what the
  // ticket's topic tells: the record moves on over REST, the evaluation does not.
  let ticketIds = new Set<number>()
  let holding = false
  const held: string[] = []
  let deliver: (data: string) => void = () => undefined
  await page.routeWebSocket(/\/api\/ws$/, (ws) => {
    const server = ws.connectToServer()
    deliver = (data) => ws.send(data)
    // The login's page speaks the binary form: what is not JSON goes through as it is.
    const read = (
      data: string | Buffer,
    ): { id?: number; subscribe?: { id: number; ticket?: unknown } } | null => {
      try {
        return JSON.parse(String(data))
      } catch {
        return null
      }
    }
    ws.onMessage((data) => {
      const message = read(data)
      if (message?.subscribe?.ticket) ticketIds = new Set([...ticketIds, message.subscribe.id])
      server.send(data)
    })
    server.onMessage((data) => {
      const message = read(data)
      if (holding && message?.id !== undefined && ticketIds.has(message.id)) held.push(String(data))
      else ws.send(data)
    })
  })
  await open(page, baseURL, 'SPX', CONDOR, '/?wire=json')
  await expect(state(page)).toHaveCount(0)

  holding = true
  await panel(page).getByTestId('ticket-name').fill('Held back')
  await panel(page).getByTestId('ticket-name').press('Enter')
  await expect(state(page)).toHaveText('updating')
  // After the time of the smile, or alone and with a capital where there is none yet.
  await expect(numbers(page).getByTestId('model-caption')).toContainText(/updating/i)
  await expect(panel(page).getByTestId('ticket-totals')).toHaveClass(/old/)
  await expect(number(page, 'market_implied', 'POP')).toHaveClass(/old/)

  holding = false
  for (const data of held.splice(0)) deliver(data)
  await expect(state(page)).toHaveCount(0)
  await expect(panel(page).getByTestId('ticket-totals')).not.toHaveClass(/old/)
  expect(errors).toEqual([])
})

test('clear starts a new empty ticket and selects it; the old one keeps its legs in the list, and comes back from it', async ({
  page,
  baseURL,
  errors,
}) => {
  await logIn(page)
  const api = new Api(page, baseURL ?? '')
  await api.clear()
  const older = await api.create('SPX', [option(1, 5800, 'put'), option(-1, 5900, 'put')])
  const newer = await api.create('SPX', CONDOR)
  await api.select(newer.id)
  await page.goto('/#/workbench?symbol=SPX')
  await expect(rows(page)).toHaveCount(4)

  await panel(page).getByTestId('limit').fill('2 cr')
  await panel(page).getByTestId('limit').press('Enter')
  await expect.poll(async () => (await api.ticket(newer.id)).body.limit).toBe(2)

  // Turned round 2026-12-21 (WP-1.8, part 3b, decision 4; the rule of 2026-12-07 taken back): Clear
  // makes a new empty ticket. The old one keeps its legs among the symbol's working tickets, so a
  // Clear is undone from the list; no older ticket comes up in its place.
  await panel(page).getByRole('button', { name: 'Clear' }).click()
  await expect(panel(page)).toContainText('No legs yet')
  const fresh = await api.working(newer.id)
  expect(fresh.body).toMatchObject({ legs: [], limit: null, name: null, basis: 'cost' })
  expect((await api.ticket(newer.id)).body).toMatchObject({ limit: 2 })
  expect((await api.ticket(newer.id)).body.legs).toHaveLength(4)
  expect((await api.list('SPX')).map((one) => one.id)).toEqual([fresh.id, newer.id, older.id])
  await expect(panel(page).getByRole('button', { name: 'Clear' })).toBeDisabled()
  await panel(page).getByRole('button', { name: 'Tickets', exact: true }).click()
  await page
    .getByRole('list', { name: 'Working tickets of SPX' })
    .getByRole('button', { name: /^\+1 5800 P −1 5900 P −1 6100 C \+1 6200 C/ })
    .click()
  await expect(rows(page)).toHaveCount(4)
  await expect.poll(() => api.selected()).toBe(newer.id)
  expect(errors).toEqual([])
})

// A working ticket that is deleted in another window (the review of 2026-12-14; reproduced
// 2026-12-17 with two windows in the three engines). Where the selection named the ticket the page
// moved on without a word. Where it named another symbol's ticket or none, the legs stayed for good
// under "Not live: ended", and the next click made one more ticket beside the symbol's own.
for (const [selection, hidden] of [
  ['this ticket', false],
  ['the ticket of another symbol', false],
  ['the ticket of another symbol', true],
  ['nothing', false],
] as const) {
  test(`a ticket deleted in another window gives its place to the symbol's next one, and that is said: the selection names ${selection}${hidden ? ', the page is hidden' : ''}`, async ({
    page,
    baseURL,
    context,
    errors,
  }) => {
    await logIn(page)
    const api = new Api(page, baseURL ?? '')
    await api.clear()
    const older = await api.create('SPX', [option(1, 6200, 'call')])
    const gone = await api.create('SPX', [option(1, 5800, 'put'), option(-1, 5900, 'put')])
    if (selection === 'this ticket') await api.select(gone.id)
    const second = await context.newPage()
    if (selection === 'the ticket of another symbol') {
      await second.goto('/#/workbench?symbol=SPY')
      await panel(second).getByRole('button', { name: /^\+S/ }).click()
      await expect.poll(() => api.selected()).not.toBeNull()
    } else await second.goto('/#/workbench?symbol=SPX')
    // Beside the ticket of another symbol that is selected this window stays where it is: it is
    // unlinked there (decided 2026-12-19, WP-1.8).
    const alone = selection === 'the ticket of another symbol' ? '&link=off' : ''
    await page.goto(`/#/workbench?symbol=SPX${alone}`)
    await expect(rows(page)).toHaveCount(2)
    await expect(panel(page).getByTestId('ticket-mid')).toHaveText(PRICE)
    // Collapsed, the payoff asks nothing: no question of it is under way at the deletion.
    await page.getByTestId('payoff').getByTestId('collapse').click()
    const old = leg(page, `new|${FIRST}|5900|put`)
    const control = page.getByTestId('ticket-quantity-control')
    if (!hidden) {
      await old.getByTestId('ticket-quantity').click()
      await expect(control).toBeVisible()
    }
    const height = (await panel(page).boundingBox())?.height
    if (hidden) {
      await hide(page, true)
      await page.waitForTimeout(3000)
    }
    await api.delete(gone.id)
    if (hidden) await hide(page, false)

    if (alone) {
      // Unlinked, it shows none (decided 2026-12-20, WP-1.8, part 3b, decision 8; until then the
      // symbol's next ticket took the place, as in a linked window).
      await expect(said(page)).toHaveText('The ticket shown here was deleted elsewhere')
      await expect(rows(page)).toHaveCount(0)
      await expect(control).toBeHidden()
      expect((await panel(page).boundingBox())?.height).toBe(height)
      await expect.poll(() => new URL(page.url()).hash).not.toContain('ticket=')
      // The next click makes a ticket of its own, not the older one, and takes the word away.
      await chainCell(page, 6050, 'call.ask').click()
      await expect(rows(page)).toHaveCount(1)
      await expect(said(page)).toHaveCount(0)
      await expect.poll(async () => (await api.list('SPX')).length).toBe(2)
      const left = await api.list('SPX')
      expect(left.map((one) => one.body.legs.map((it) => it.strike))).toEqual([[6050], [6200]])
      expect(left[1].id).toBe(older.id)
      await second.close()
      expect(errors).toEqual([])
      return
    }
    await expect(said(page)).toHaveText(
      'The ticket shown here was deleted elsewhere; this is the last changed of the others',
    )
    await expect(rows(page)).toHaveCount(1)
    await expect(leg(page, `new|${FIRST}|6200|call`)).toBeVisible()
    await expect(panel(page).getByTestId('ticket-mid')).toHaveAttribute('data-side', 'debit')
    // The control of a row that went is closed: its next step would be on the other ticket.
    await expect(control).toBeHidden()
    expect((await panel(page).boundingBox())?.height).toBe(height)
    // The next click adds to the ticket that is shown, makes no other, and takes the word away.
    await chainCell(page, 6050, 'call.ask').click()
    await expect(rows(page)).toHaveCount(2)
    await expect(said(page)).toHaveCount(0)
    const left = await api.list('SPX')
    expect(left.map((one) => one.id)).toEqual([older.id])
    expect(left[0].body.legs.map((one) => one.strike)).toEqual([6200, 6050])
    await second.close()
    expect(errors).toEqual([])
  })
}

test('the only ticket of a symbol, deleted elsewhere, leaves an empty ticket with a word, and what was being typed goes with it', async ({
  page,
  baseURL,
  errors,
}) => {
  await logIn(page)
  const api = new Api(page, baseURL ?? '')
  await api.clear()
  const gone = await api.create('SPX', CONDOR)
  await page.goto('/#/workbench?symbol=SPX')
  await expect(rows(page)).toHaveCount(4)
  await expect(panel(page).getByTestId('ticket-mid')).toHaveText(PRICE)
  await page.getByTestId('payoff').getByTestId('collapse').click()
  await panel(page).getByTestId('ticket-name').fill('A name for the condor')
  await api.delete(gone.id)
  await expect(said(page)).toHaveText('The ticket shown here was deleted elsewhere')
  await expect(rows(page)).toHaveCount(0)
  await expect(panel(page)).toContainText('No legs yet')
  await expect(limit(page)).toBeDisabled()
  await expect(panel(page).getByTestId('ticket-name')).toHaveValue('')
  await expect(page.getByTestId('chain-grid').getByTestId('quantity')).toHaveCount(0)
  expect(await api.list('SPX')).toEqual([])
  // Its close takes the word away.
  await panel(page).getByRole('button', { name: 'Close', exact: true }).click()
  await expect(said(page)).toHaveCount(0)
  expect(errors).toEqual([])
})

test('legs that do not fit are said beneath them, with how many legs there are', async ({
  page,
  baseURL,
  errors,
}) => {
  // Four rows are in view; the others are counted below or above (the owner, 2026-12-07). The
  // number of legs, and of those that do not count, stays beside them (the owner, 2026-12-10:
  // until then the line said the one or the other). Rows of 24 px since WP-1.7S, S3.
  await open(page, baseURL, 'SPX', [
    ...CONDOR,
    option(0, 5700, 'put'),
    { ...option(1, 6300, 'call'), out: true },
  ])
  const more = panel(page).getByTestId('ticket-more')
  const count = more.getByTestId('ticket-legs-count')
  const away = more.getByTestId('ticket-out-of-view')
  const body = panel(page).locator('.legs .body')
  await expect(count).toHaveText('4 legs, 2 not counted')
  await expect(away).toHaveText('▼ 2 more')
  await expect(away).toHaveAttribute('title', '2 more legs below: scroll the legs')
  await body.evaluate((element) => (element.scrollTop = element.scrollHeight))
  await expect(away).toHaveText('▲ 2 more')
  await expect(count).toHaveText('4 legs, 2 not counted')
  // Both ways at once, the longest the line gets.
  await body.evaluate((element) => (element.scrollTop = 24))
  await expect(away).toHaveText('▲ 1 / ▼ 1 more')
  await expect(count).toHaveText('4 legs, 2 not counted')
  const ticketHeight = async () => (await panel(page).boundingBox())!.height
  const unitsAt = async () => (await panel(page).getByTestId('ticket-units').boundingBox())!.x
  const height = await ticketHeight()
  const units = await unitsAt()

  // A word to the user comes in the same line, left of what stands there, cut to one line: the
  // ticket keeps its height and nothing right of the word moves (WP-1.7S, S3).
  await limit(page).fill('abc')
  await limit(page).press('Enter')
  await expect(said(page)).toContainText('is not a price')
  await expect(more.getByTestId('ticket-said')).toHaveRole('alert')
  expect(await ticketHeight()).toBe(height)
  expect(await unitsAt()).toBe(units)
  /** The line fits its place, and every piece right of the word is whole and inside it. */
  const fits = () =>
    more.evaluate((line) => {
      const edge = line.getBoundingClientRect()
      const pieces = Array.from(line.querySelectorAll('.right > *'))
      return (
        line.scrollWidth <= line.clientWidth &&
        pieces.length === 3 &&
        pieces.every((piece) => {
          const at = piece.getBoundingClientRect()
          return (
            piece.scrollWidth <= piece.clientWidth + 1 &&
            at.left >= edge.left &&
            at.right <= edge.right + 0.5
          )
        })
      )
    })
  expect(await fits()).toBe(true)
  // Also in a narrow window: the right side of 1024 by 600, and the stacked areas of 800 by 560.
  for (const size of [
    { width: 1024, height: 600 },
    { width: 800, height: 560 },
  ]) {
    await page.setViewportSize(size)
    await expect(count).toBeVisible()
    await expect(said(page)).toBeVisible()
    await expect.poll(fits).toBe(true)
  }
  // The whole word opens from the line, and its close takes it away.
  await said(page).getByRole('button').click()
  await expect(page.getByRole('dialog', { name: 'Message of the ticket' })).toContainText(
    'is not a price',
  )
  await page.keyboard.press('Escape')
  await more.getByRole('button', { name: 'Close', exact: true }).click()
  await expect(said(page)).toHaveCount(0)
  await page.setViewportSize({ width: 1440, height: 900 })
  expect(await ticketHeight()).toBe(height)

  // An empty ticket has the same height (the rule of WP-1.5: nothing below the ticket moves).
  await panel(page).getByRole('button', { name: 'Clear' }).click()
  await expect(panel(page)).toContainText('No legs yet')
  expect(await ticketHeight()).toBe(height)
  expect(errors).toEqual([])
})
