import type { Locator, Page } from '@playwright/test'
import { Api, type Control, expect, type Leg, logIn, streamSymbol, test } from './app.ts'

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
const numbers = (page: Page): Locator => page.getByTestId('probabilities')
const number = (page: Page, model: string, kind: string): Locator =>
  numbers(page).getByTestId(`number-${model}-${kind}`)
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
  // A credit of one unit, per share.
  await expect(panel(page).getByTestId('ticket-units')).toHaveText('1 unit · $100 a point')
  await expect(panel(page).getByTestId('ticket-natural')).toHaveText(PRICE)
  await expect(panel(page).getByTestId('ticket-natural')).toHaveAttribute('data-side', 'credit')
  await expect(limit(page)).toHaveValue(PRICE)
  await expect(panel(page).getByTestId('limit-side')).toHaveText('cr')
  await expect(panel(page).getByRole('button', { name: 'MKT' })).toHaveAttribute(
    'aria-pressed',
    'true',
  )
  // Every breakeven, two to a row.
  await expect(panel(page).getByTestId('ticket-breakevens')).toHaveText(/^\d+\.\d\d \/ \d+\.\d\d$/)
  const totals = panel(page).getByTestId('ticket-totals')
  await expect(totals).toContainText('Max profit')
  await expect(totals).toContainText(/Max loss\s*−\$[\d,]+/)
  await expect(totals).toContainText(/Buying power\s*\$[\d,]+/)
  // The generated name until one is typed.
  await expect(panel(page).getByTestId('ticket-name')).toHaveValue('Iron condor SPX 31 Dec')
  await expect(panel(page).getByTestId('ticket-name')).toHaveClass(/auto/)

  // The market-implied model: POP leads, the expected P/L, the CVaR, and the levels.
  await expect(number(page, 'market_implied', 'POP')).toContainText(/POP!?\s*\d+\.\d %/)
  await expect(number(page, 'market_implied', 'EXPECTED_PL')).toContainText('$')
  await expect(number(page, 'market_implied', 'POP')).toHaveAttribute(
    'title',
    /^POP, market-implied/,
  )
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
  await expect(number(page, 'tastytrade_replica', 'POP')).toContainText(/POP!?\s*(\d+ %|> 99\.5 %)/)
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

test("a click in the chain makes a row, and the row's control steps it through zero in its place and removes it", async ({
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
  // At zero the record has no leg (the backend's rule), and the chain no mark; the row stays in
  // its place, grey, and so does the control (the owner, 2026-12-07).
  await expect(control.getByLabel('Quantity')).toHaveText('0')
  await expect(row).toHaveClass(/zero/)
  await expect(row.getByTestId('ticket-quantity')).toHaveText('0')
  await expect(chainCell(page, 6050, 'call.quantity')).toHaveText('')
  expect((await api.working()).body.legs.map((one) => one.quantity)).toEqual([1])
  // One step more makes it again, bought, in its place: first.
  await more.click()
  await expect(row.getByTestId('ticket-quantity')).toHaveText('+1')
  await expect(row).not.toHaveClass(/zero/)
  expect(await rows(page).evaluateAll((all) => all.map((r) => r.getAttribute('data-leg')))).toEqual(
    ['new|SPXW:2026-12-31|6050|call', 'new|SPXW:2026-12-31|6050|put'],
  )

  // Remove takes the leg away at once, and the control with it.
  await control.getByRole('button', { name: 'Remove the 6050 call of 2026-12-31' }).click()
  await expect(control).toBeHidden()
  await expect(rows(page)).toHaveCount(1)
  // A leg left at zero goes when its control closes.
  await leg(page, 'new|SPXW:2026-12-31|6050|put').getByTestId('ticket-quantity').click()
  await control.getByRole('button', { name: 'One less of the 6050 put of 2026-12-31' }).click()
  await expect(leg(page, 'new|SPXW:2026-12-31|6050|put')).toHaveClass(/zero/)
  await page.keyboard.press('Escape')
  await expect(control).toBeHidden()
  await expect(rows(page)).toHaveCount(0)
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
  await expect(save).toHaveText('Save')
  expect((await api.saved('SPX')).map((one) => one.name)).toEqual(['Iron condor SPX 31 Dec'])

  // The working ticket changes: the button can save again.
  await chainCell(page, 6050, 'call.bid').click()
  await expect(rows(page)).toHaveCount(5)
  await expect(save).not.toHaveClass(/saved/)

  await panel(page).getByRole('button', { name: 'Load' }).click()
  const menu = page.getByRole('dialog', { name: 'Saved tickets of SPX' })
  await expect(menu).toBeVisible()
  await expect(menu).toContainText('4 legs')
  await menu.getByRole('button', { name: /^Iron condor SPX 31 Dec/ }).click()
  await expect(menu).toBeHidden()
  await expect(rows(page)).toHaveCount(4)
  expect((await api.working()).body.legs).toHaveLength(4)

  await panel(page).getByRole('button', { name: 'Load' }).click()
  await menu.getByRole('button', { name: 'Delete the saved ticket Iron condor SPX 31 Dec' }).click()
  await expect(menu).toContainText('Nothing saved yet.')
  expect(await api.saved('SPX')).toEqual([])
  expect(errors).toEqual([])
})

test("stock is added on SPY, and refused on SPX with the backend's word in the ticket's line", async ({
  page,
  baseURL,
  errors,
}) => {
  const { api } = await open(page, baseURL, 'SPY')
  await panel(page).getByRole('button', { name: '+ Stock' }).click()
  const stock = leg(page, 'new|stock')
  await expect(stock.getByTestId('ticket-quantity')).toHaveText('+100')
  await expect(stock).toContainText('Stock')
  await expect(panel(page).getByTestId('ticket-units')).toHaveText('1 unit · $100 a point')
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

  // An index has no shares: the backend refuses, and says so in the ticket's line.
  await page.goto('/#/workbench?symbol=SPX')
  await expect(panel(page)).toContainText('No legs yet')
  await panel(page).getByRole('button', { name: '+ Stock' }).click()
  await expect(said(page)).toContainText('an index has no shares')
  await expect(page.getByTestId('ticket-said')).toHaveCount(1)
  // The word stands in the header; the whole of it opens from there.
  await said(page).getByRole('button').click()
  await expect(page.getByRole('dialog', { name: 'Message of the ticket' })).toContainText(
    'an index has no shares',
  )
  await page.keyboard.press('Escape')
  await panel(page).getByRole('button', { name: 'Close', exact: true }).click()
  await expect(said(page)).toHaveCount(0)
  // The browser reports the refusal itself (422), which is the answer this test asks for.
  expect(errors.filter((text) => !/422/.test(text))).toEqual([])
})

test('a held position is entered with its purchase price, and the switch shows cost or now', async ({
  page,
  baseURL,
  errors,
}) => {
  // A covered call with the stock held: the owner's case of WB-14 and WB-15.
  const { api } = await open(page, baseURL, 'SPY')
  const add = async (fields: (form: Locator) => Promise<void>) => {
    await panel(page).getByRole('button', { name: '+ Held' }).click()
    const form = page.getByRole('dialog', { name: 'A held position' })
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

  // The switch: the held legs at their price now, and back.
  const now = panel(page).getByRole('button', { name: 'now', exact: true })
  await expect(now).toBeEnabled()
  await now.click()
  await expect.poll(async () => (await api.working()).body.basis).toBe('now')
  await expect(stock).not.toContainText('cost')
  await panel(page).getByRole('button', { name: 'cost', exact: true }).click()
  await expect.poll(async () => (await api.working()).body.basis).toBe('cost')

  // Its purchase price is changed from its row.
  await stock.getByTestId('ticket-cost').click()
  const cost = page.getByRole('dialog', { name: 'Purchase price of the held shares' })
  await cost.getByLabel('Purchase price a share').fill('575.5')
  await cost.getByRole('button', { name: 'Set' }).click()
  await expect(stock.getByTestId('ticket-cost')).toHaveText('575.50')
  expect((await api.working()).body.legs[0]).toMatchObject({ held: true, cost: 575.5 })

  // A held leg goes through zero in its place, and on to short, with its purchase price.
  await stock.getByTestId('ticket-quantity').click()
  const fewer = page
    .getByTestId('ticket-quantity-control')
    .getByRole('button', { name: '100 fewer of the held shares' })
  await fewer.click()
  await expect(stock).toHaveClass(/zero/)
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
  await expect(panel(page).locator('header .chip')).toHaveText('Not live: no stream')
  await expect(panel(page).getByTestId('ticket-totals')).toHaveClass(/old/)
  await expect(rows(page).first()).toHaveClass(/old/)
  await expect(numbers(page).locator('header .chip')).toHaveText('Not live: no stream')
  await expect(panel(page).locator('header .chip')).toHaveCount(0, { timeout: 30_000 })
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
  await expect(panel(page).locator('header .chip')).toHaveCount(0)

  holding = true
  await panel(page).getByTestId('ticket-name').fill('Held back')
  await panel(page).getByTestId('ticket-name').press('Enter')
  await expect(panel(page).locator('header .chip')).toHaveText('updating')
  await expect(panel(page).getByTestId('ticket-totals')).toHaveClass(/old/)
  await expect(number(page, 'market_implied', 'POP')).toHaveClass(/old/)

  holding = false
  for (const data of held.splice(0)) deliver(data)
  await expect(panel(page).locator('header .chip')).toHaveCount(0)
  await expect(panel(page).getByTestId('ticket-totals')).not.toHaveClass(/old/)
  expect(errors).toEqual([])
})

test('clear empties the working ticket, and no older ticket of the symbol takes its place', async ({
  page,
  baseURL,
  errors,
}) => {
  await logIn(page)
  const api = new Api(page, baseURL ?? '')
  await api.clear()
  await api.create('SPX', [option(1, 5800, 'put'), option(-1, 5900, 'put')])
  const newer = await api.create('SPX', CONDOR)
  await api.select(newer.id)
  await page.goto('/#/workbench?symbol=SPX')
  await expect(rows(page)).toHaveCount(4)

  await panel(page).getByTestId('limit').fill('2 cr')
  await panel(page).getByTestId('limit').press('Enter')
  await expect.poll(async () => (await api.ticket(newer.id)).body.limit).toBe(2)

  // The owner, 2026-12-07: Clear empties the ticket; it is not deleted, so the older one does
  // not come up in its place.
  await panel(page).getByRole('button', { name: 'Clear' }).click()
  await expect(panel(page)).toContainText('No legs yet')
  const cleared = await api.ticket(newer.id)
  expect(cleared.body).toMatchObject({ legs: [], limit: null, name: null, basis: 'cost' })
  expect(await api.selected()).toBe(newer.id)
  expect((await api.list('SPX')).map((one) => one.id)).toContain(newer.id)
  await expect(panel(page).getByRole('button', { name: 'Clear' })).toBeDisabled()
  expect(errors).toEqual([])
})

test('legs that do not fit are said beneath them', async ({ page, baseURL, errors }) => {
  // Four rows are in view; the others are counted below or above (the owner, 2026-12-07).
  await open(page, baseURL, 'SPX', [...CONDOR, option(1, 5700, 'put'), option(1, 6300, 'call')])
  const more = panel(page).getByTestId('ticket-more')
  await expect(more).toHaveText('▼ 2 more below')
  await panel(page)
    .locator('.legs .body')
    .evaluate((body) => (body.scrollTop = body.scrollHeight))
  await expect(more).toHaveText('▲ 2 more above')
  expect(errors).toEqual([])
})
