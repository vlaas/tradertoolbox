import type { Locator, Page } from '@playwright/test'
import { Api, expect, type Leg, logIn, type Ticket, test } from './app.ts'

// The clicks of the option chain (WP-1.5 part 2; WB-04; decided 2026-12-04, items 18 and 19): a
// click on a bid sells one contract and a click on an ask buys one, on the working ticket; the
// mark of the quantity opens its control; the keyboard does the same; and what the page does with
// each answer of the ticket's routes. On the fake broker's SPX, against the real backend: the
// ticket is read back over its routes, and edited from outside the page over them.
//
// The backend of an engine keeps its tickets and its selection from test to test, so every test
// starts by selecting nothing.

const FIRST = 'SPXW:2026-12-31'

const grid = (page: Page): Locator => page.getByTestId('chain-grid')
const row = (page: Page, strike: number): Locator =>
  grid(page).locator(`[data-expiration="${FIRST}"][data-strike="${strike}"]`)
const cell = (page: Page, strike: number, column: string): Locator =>
  row(page, strike).locator(`[data-col="${column}"]`)
const control = (page: Page): Locator => page.getByTestId('quantity-control')

/** The legs of a ticket as the tests name them: `−1 6000 call`. */
function legs(ticket: Ticket): string[] {
  return ticket.body.legs.map(
    (leg) => `${leg.quantity} ${leg.strike} ${leg.right}${leg.held ? ' held' : ''}`,
  )
}

/** The workbench of SPX with nothing selected, its first expiration open at the money and
 * quoted. Gives the routes, and two strikes in view: below and above the middle. */
async function open(page: Page, baseURL: string | undefined) {
  await logIn(page)
  const api = new Api(page, baseURL ?? '')
  await api.clear()
  await page.goto('/#/workbench?symbol=SPX')
  await expect(page.getByRole('main', { name: 'Workbench' })).toBeVisible()
  await expect(page.getByTestId('money')).toBeVisible()
  await expect(
    grid(page)
      .locator('[data-col="call.bid"]')
      .filter({ hasText: /^\d+\.\d\d$/ })
      .first(),
  ).toBeVisible()
  await expect(grid(page).getByTestId('quantity')).toHaveCount(0)
  const strikes = await page.evaluate((key) => {
    const view = document.querySelector('[data-testid="chain-grid"]')?.getBoundingClientRect()
    const top = document.querySelector(`[data-testid="head-${key}"]`)?.getBoundingClientRect()
    if (!view || !top) return []
    const found: number[] = []
    for (const one of Array.from(document.querySelectorAll(`[data-expiration="${key}"]`))) {
      const box = one.getBoundingClientRect()
      if (box.top > top.bottom + 30 && box.bottom < view.bottom - 30) {
        found.push(Number(one.getAttribute('data-strike')))
      }
    }
    return found.sort((a, b) => a - b)
  }, FIRST)
  expect(strikes.length).toBeGreaterThan(8)
  return { api, low: strikes[2], high: strikes[strikes.length - 3] }
}

// A symbol keeps its working ticket: what these tests make would mark the chain of the specs
// that run after them on the same backend.
test.afterEach(async ({ page, baseURL }) => {
  await new Api(page, baseURL ?? '').clear().catch(() => {})
})

test('a click on a bid sells one contract and a click on an ask buys one', async ({
  page,
  baseURL,
  errors,
}) => {
  const { api, low, high } = await open(page, baseURL)
  // A cell says what a click on it does.
  await expect(cell(page, low, 'call.bid')).toHaveAccessibleName(
    new RegExp(`^Sell one ${low} call, bid `),
  )
  await expect(cell(page, high, 'put.ask')).toHaveAccessibleName(
    new RegExp(`^Buy one ${high} put, ask `),
  )

  // The first click makes the working ticket and selects it.
  expect(await api.selected()).toBeNull()
  await cell(page, low, 'call.bid').click()
  await expect(cell(page, low, 'call.quantity')).toHaveText('−1')
  await expect(cell(page, low, 'call.bid')).toHaveClass(/sold/)
  await expect(cell(page, low, 'call.ask')).not.toHaveClass(/bought/)
  const made = await api.working(null)
  expect(legs(made)).toEqual([`-1 ${low} call`])
  expect(made.body.legs[0].expiration).toBe(FIRST)

  // Two clicks on an ask: two contracts of one leg, on the same ticket.
  await cell(page, high, 'put.ask').click()
  await cell(page, high, 'put.ask').click()
  await expect(cell(page, high, 'put.quantity')).toHaveText('+2')
  await expect(cell(page, high, 'put.ask')).toHaveClass(/bought/)
  await expect(cell(page, high, 'put.quantity')).toHaveAccessibleName(
    `Quantity of the ${high} put: +2; Enter changes it`,
  )
  expect(legs(await api.working())).toEqual([`-1 ${low} call`, `2 ${high} put`])
  expect((await api.working()).id).toBe(made.id)

  // A leg that reaches zero stays in the ticket (WP-1.6Z; until then it was removed): its mark
  // is grey and in italics, its bid is not tinted, and it says that it does not count.
  await cell(page, low, 'call.ask').click()
  await expect(cell(page, low, 'call.quantity')).toHaveText('0')
  await expect(cell(page, low, 'call.quantity').getByTestId('quantity')).toHaveClass(/idle/)
  await expect(cell(page, low, 'call.bid')).not.toHaveClass(/sold/)
  await expect(cell(page, low, 'call.ask')).not.toHaveClass(/bought/)
  await expect(cell(page, low, 'call.quantity')).toHaveAccessibleName(
    `Quantity of the ${low} call: 0, not counted; Enter changes it`,
  )
  await expect(cell(page, low, 'call.quantity')).toHaveAttribute('title', /new leg at zero/)
  expect(legs(await api.working())).toEqual([`0 ${low} call`, `2 ${high} put`])

  // The strike, the IV and a Greek do nothing.
  await cell(page, low, 'strike').click()
  await cell(page, low, 'call.delta').click()
  await cell(page, low, 'iv').click()
  await expect(grid(page).getByTestId('quantity')).toHaveCount(2)
  expect((await api.working()).revision).toBe(4)

  // A closed expiration says how many legs that count it has: the one at zero is not one.
  await page.getByTestId(`head-${FIRST}`).getByRole('row').first().click()
  await expect(page.getByTestId(`expiration-${FIRST}`).getByTestId('legs')).toHaveText('1 leg')
  expect(errors).toEqual([])
})

test('the mark of a quantity opens its control: less, more and remove', async ({
  page,
  baseURL,
  errors,
}) => {
  const { api, high } = await open(page, baseURL)
  const mark = cell(page, high, 'put.quantity')
  const what = `the ${high} put of 2026-12-31`
  const less = control(page).getByRole('button', { name: `One less of ${what}` })
  const more = control(page).getByRole('button', { name: `One more of ${what}` })
  const shown = control(page).getByRole('status')
  // Without a leg the place of the mark opens the control at 0 (the owner, 2026-12-05). Remove
  // has nothing to remove there: it closes the control, and no ticket is made for it.
  await expect(mark).toHaveAccessibleName(`Quantity of the ${high} put: 0; Enter changes it`)
  await mark.click()
  await expect(control(page)).toBeVisible()
  await expect(control(page)).toBeInViewport({ ratio: 1 })
  await expect(shown).toHaveText('0')
  await expect(control(page)).toHaveAccessibleName(`Quantity of ${what}`)
  // Nor is there a leg to leave out.
  await expect(control(page).getByRole('button', { name: `Leave ${what} out` })).toBeDisabled()
  await control(page)
    .getByRole('button', { name: `Remove ${what}` })
    .click()
  await expect(control(page)).toBeHidden()
  expect(await api.selected()).toBeNull()
  // A step from 0 makes the leg, and the ticket with it.
  await mark.click()
  await more.click()
  await expect(shown).toHaveText('+1')
  await expect(mark).toHaveText('+1')
  await api.working(null)

  // It stays open after more and less.
  await more.click()
  await expect(shown).toHaveText('+2')
  await expect(mark).toHaveText('+2')
  await less.click()
  await expect(mark).toHaveText('+1')
  await expect(control(page)).toBeVisible()
  expect(legs(await api.working())).toEqual([`1 ${high} put`])

  // Esc closes it, and the focus is on the cell again.
  await page.keyboard.press('Escape')
  await expect(control(page)).toBeHidden()
  await expect(mark).toBeFocused()

  // A click on the mark closes the control that it opened.
  await mark.click()
  await expect(control(page)).toBeVisible()
  await mark.click()
  await expect(control(page)).toBeHidden()

  // A leg that reaches zero stays, and so does its control: one step more is the other side
  // (the owner, 2026-12-05; the leg is in the record at zero since WP-1.6Z).
  await mark.click()
  await less.click()
  await expect(shown).toHaveText('0')
  await expect(mark).toHaveText('0')
  await expect(mark.getByTestId('quantity')).toHaveClass(/idle/)
  await expect(control(page)).toBeVisible()
  expect(legs(await api.working())).toEqual([`0 ${high} put`])
  await less.click()
  await expect(shown).toHaveText('−1')
  await expect(mark).toHaveText('−1')
  await expect(cell(page, high, 'put.bid')).toHaveClass(/sold/)
  expect(legs(await api.working())).toEqual([`-1 ${high} put`])
  await more.click()
  await more.click()
  await expect(mark).toHaveText('+1')
  await expect(cell(page, high, 'put.ask')).toHaveClass(/bought/)
  await less.click()
  await expect(shown).toHaveText('0')
  await page.keyboard.press('Escape')
  await expect(control(page)).toBeHidden()
  expect(legs(await api.working())).toEqual([`0 ${high} put`])

  // The control leaves a leg out of the calculation and takes it back in, in the chain as in the
  // ticket: the mark is muted, with its quantity, and the ask is not tinted. A click on the ask
  // steps it and leaves it out (decided 2026-12-09).
  const out = control(page).getByRole('button', { name: `Leave ${what} out` })
  await cell(page, high, 'put.ask').click()
  await expect(mark).toHaveText('+1')
  await mark.click()
  await expect(out).toHaveAttribute('aria-pressed', 'false')
  await out.click()
  await expect(out).toHaveAttribute('aria-pressed', 'true')
  await expect(mark.getByTestId('quantity')).toHaveClass(/idle/)
  await expect(mark).toHaveText('+1')
  await expect(cell(page, high, 'put.ask')).not.toHaveClass(/bought/)
  await expect(mark).toHaveAccessibleName(
    `Quantity of the ${high} put: +1, left out; Enter changes it`,
  )
  await page.keyboard.press('Escape')
  await cell(page, high, 'put.ask').click()
  await expect(mark).toHaveText('+2')
  await expect(mark.getByTestId('quantity')).toHaveClass(/idle/)
  expect((await api.working()).body.legs.map((leg) => [leg.quantity, leg.out])).toEqual([[2, true]])
  await mark.click()
  await expect(out).toHaveAttribute('aria-pressed', 'true')
  await out.click()
  await expect(mark.getByTestId('quantity')).not.toHaveClass(/idle/)
  await expect(cell(page, high, 'put.ask')).toHaveClass(/bought/)
  // Remove at any quantity takes the leg away for good.
  await less.click()
  await less.click()
  await expect(shown).toHaveText('0')
  await control(page)
    .getByRole('button', { name: `Remove ${what}` })
    .click()
  await expect(control(page)).toBeHidden()
  await expect(mark).toHaveText('')
  expect(legs(await api.working())).toEqual([])

  // Remove takes the leg whatever its quantity, and closes the control.
  await cell(page, high, 'put.bid').click()
  await cell(page, high, 'put.bid').click()
  await expect(mark).toHaveText('−2')
  await mark.click()
  await control(page)
    .getByRole('button', { name: `Remove ${what}` })
    .click()
  await expect(control(page)).toBeHidden()
  await expect(mark).toHaveText('')
  expect(legs(await api.working())).toEqual([])

  // A scroll of the chain closes it: the mark has moved away from under it.
  await cell(page, high, 'put.ask').click()
  await mark.click()
  await expect(control(page)).toBeVisible()
  await grid(page).hover()
  await page.mouse.wheel(0, 200)
  await expect(control(page)).toBeHidden()
  expect(errors).toEqual([])
})

test('the control of a row that is partly out of view opens, and stays open', async ({
  page,
  baseURL,
  errors,
}) => {
  // The review of 2026-12-05: a click brings its row into view, which is a scroll that the page
  // makes itself. The browser tells of it after the control has opened, and every scroll closed
  // the control: it closed at once.
  await open(page, baseURL)
  // The lower edge of the grid in the middle of a row, whatever the grid's height (it changed
  // with the top line, WP-1.7S S1; a fixed scroll of 13 px left the edge between two rows).
  await grid(page).evaluate((element, key) => {
    const bottom = element.getBoundingClientRect().bottom
    for (const row of Array.from(element.querySelectorAll(`[data-expiration="${key}"]`))) {
      const box = row.getBoundingClientRect()
      if (box.top <= bottom && box.bottom > bottom) {
        element.scrollTop += box.top + box.height / 2 - bottom
        return
      }
    }
  }, FIRST)
  // The row that the lower edge of the grid cuts, and a point of its put's quantity in view.
  const cut = await page.evaluate((key) => {
    const view = document.querySelector('[data-testid="chain-grid"]')?.getBoundingClientRect()
    if (!view) return null
    for (const row of Array.from(document.querySelectorAll(`[data-expiration="${key}"]`))) {
      const box = row.getBoundingClientRect()
      if (box.top > view.bottom - 5 || box.bottom < view.bottom + 5) continue
      const mark = row.querySelector('[data-col="put.quantity"]')?.getBoundingClientRect()
      if (!mark) return null
      return {
        strike: Number(row.getAttribute('data-strike')),
        x: mark.left + mark.width / 2,
        y: (box.top + view.bottom) / 2,
      }
    }
    return null
  }, FIRST)
  if (cut === null) throw new Error('no row is cut by the lower edge of the grid')
  const top = () => grid(page).evaluate((element) => element.scrollTop)
  const before = await top()
  // By the pointer where it is: a click of the test's own would scroll the row into view first.
  await page.mouse.click(cut.x, cut.y)
  await expect.poll(top).toBeGreaterThan(before)
  await expect(control(page)).toBeVisible()
  await expect(control(page)).toHaveAccessibleName(
    `Quantity of the ${cut.strike} put of 2026-12-31`,
  )
  // The scroll's event has come by now, and more than a frame has passed.
  await page.waitForTimeout(500)
  await expect(control(page)).toBeVisible()
  await expect(control(page)).toBeInViewport({ ratio: 1 })
  // A scroll by the person closes it, as before.
  await grid(page).hover()
  await page.mouse.wheel(0, 200)
  await expect(control(page)).toBeHidden()
  expect(errors).toEqual([])
})

test('Enter and Space do what a click does', async ({ page, baseURL, errors }) => {
  const { api, low } = await open(page, baseURL)
  // The strike takes the position and does nothing; three cells to the right is the put's bid.
  await cell(page, low, 'strike').click()
  await expect(cell(page, low, 'strike')).toBeFocused()
  for (let i = 0; i < 3; i++) await page.keyboard.press('ArrowRight')
  await expect(cell(page, low, 'put.bid')).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(cell(page, low, 'put.quantity')).toHaveText('−1')
  await page.keyboard.press('ArrowRight')
  await page.keyboard.press(' ')
  await expect(cell(page, low, 'put.quantity')).toHaveText('0', { timeout: 10_000 })
  await page.keyboard.press('Enter')
  await expect(cell(page, low, 'put.quantity')).toHaveText('+1')

  // The control from the keyboard: it takes the focus, and gives it back.
  await page.keyboard.press('ArrowLeft')
  await page.keyboard.press('ArrowLeft')
  await expect(cell(page, low, 'put.quantity')).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(control(page)).toBeVisible()
  await expect(control(page).getByRole('button', { name: /^One less/ })).toBeFocused()
  // Not the Tab key: Safari does not reach a button with it. The arrow keys move in the control.
  await page.keyboard.press('ArrowRight')
  await expect(control(page).getByRole('button', { name: /^One more/ })).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(cell(page, low, 'put.quantity')).toHaveText('+2')
  await page.keyboard.press('+')
  await expect(cell(page, low, 'put.quantity')).toHaveText('+3')
  await page.keyboard.press('-')
  await expect(cell(page, low, 'put.quantity')).toHaveText('+2')
  await page.keyboard.press('End')
  await expect(control(page).getByRole('button', { name: /^Remove/ })).toBeFocused()
  await page.keyboard.press('Escape')
  await expect(control(page)).toBeHidden()
  await expect(cell(page, low, 'put.quantity')).toBeFocused()
  expect(legs(await api.working())).toEqual([`2 ${low} put`])
  // The page did not scroll for the Space.
  expect(await page.evaluate(() => document.documentElement.scrollTop)).toBe(0)
  expect(errors).toEqual([])
})

test('the working ticket is the one of the selection, and follows what is done elsewhere', async ({
  page,
  baseURL,
  context,
  errors,
}) => {
  const { api, low, high } = await open(page, baseURL)
  // A ticket of SPX that is selected elsewhere, with a held leg: the chain marks its legs.
  const held: Leg = {
    quantity: 3,
    expiration: FIRST,
    strike: high,
    right: 'call',
    held: true,
    cost: 1.5,
  }
  const sold: Leg = { quantity: -1, expiration: FIRST, strike: low, right: 'put', held: false }
  const ticket = await api.create('SPX', [held, sold])
  await api.select(ticket.id)
  await expect(cell(page, low, 'put.quantity')).toHaveText('−1')
  await expect(cell(page, low, 'put.bid')).toHaveClass(/sold/)
  // A held leg shows its quantity and tints nothing. Its place opens the control for a new leg
  // of the contract, at 0: the held one is not changed from the chain.
  await expect(cell(page, high, 'call.quantity').getByTestId('quantity-held')).toHaveText('+3')
  await expect(cell(page, high, 'call.ask')).not.toHaveClass(/bought/)
  await expect(cell(page, high, 'call.quantity')).toHaveAccessibleName(
    `Quantity of the ${high} call: 0, held +3; Enter changes it`,
  )
  await cell(page, high, 'call.quantity').click()
  await expect(control(page).getByRole('status')).toHaveText('0')
  await page.keyboard.press('Escape')
  await expect(control(page)).toBeHidden()
  // A click beside a held leg makes the new leg of the contract, and leaves the held one.
  await cell(page, high, 'call.bid').click()
  await expect(cell(page, high, 'call.quantity').getByTestId('quantity')).toHaveText('−1')
  await expect(cell(page, high, 'call.quantity')).toHaveAttribute('title', /held \+3/)
  expect(legs(await api.working())).toEqual([
    `3 ${high} call held`,
    `-1 ${low} put`,
    `-1 ${high} call`,
  ])
  expect((await api.working()).id).toBe(ticket.id)

  // A second window of the session shows the same ticket, and a click there shows here.
  const second = await context.newPage()
  await second.goto('/#/workbench?symbol=SPX')
  await expect(cell(second, low, 'put.quantity')).toHaveText('−1')
  await cell(second, low, 'put.bid').click()
  await expect(cell(second, low, 'put.quantity')).toHaveText('−2')
  await expect(cell(page, low, 'put.quantity')).toHaveText('−2')
  await second.close()

  // A selection of another underlying, beside a window that stays where it is: it is unlinked, since
  // a linked one follows the symbol (decided 2026-12-19; `windows.spec.ts`). The symbol keeps its
  // working ticket (decided 2026-12-05; before, this workbench then had none, and its next click
  // made another).
  await page.getByTestId('link').click()
  await expect(page.getByTestId('link')).toHaveAttribute('aria-pressed', 'false')
  const other = await api.create('SPY', [])
  await api.select(other.id)
  await expect.poll(() => api.selected()).toBe(other.id)
  await page.waitForTimeout(500)
  await expect(cell(page, low, 'put.quantity')).toHaveText('−2')
  await expect(cell(page, high, 'call.quantity')).toHaveAttribute('title', /held \+3/)
  // The next click adds to it, and selects nothing: an unlinked window moves no other. (In a linked
  // one it selects its ticket: the next test.)
  await cell(page, low, 'call.ask').click()
  await expect(cell(page, low, 'call.quantity')).toHaveText('+1')
  const own = await api.ticket(ticket.id)
  expect(legs(own)).toHaveLength(4)
  expect(legs(own)).toContain(`1 ${low} call`)
  expect(await api.selected()).toBe(other.id)
  expect(await api.list('SPX')).toHaveLength(1)
  expect(errors).toEqual([])
})

test('a symbol keeps its working ticket: it is found again, and the next click adds to it', async ({
  page,
  baseURL,
  errors,
}) => {
  // The review of 2026-12-05: a ticket of a symbol that was left was reached by no path of the
  // page, and the next click made another.
  const { api, low, high } = await open(page, baseURL)
  await cell(page, low, 'put.bid').click()
  await expect(cell(page, low, 'put.quantity')).toHaveText('−1')
  const first = await api.working(null)

  // Another symbol, and a click there: the selection is that symbol's ticket now.
  await page.goto('/#/workbench?symbol=SPY')
  await expect(page.getByTestId('money')).toBeVisible()
  const ask = grid(page)
    .locator('[data-col="call.ask"]')
    .filter({ hasText: /^\d+\.\d\d$/ })
    .first()
  await ask.click()
  await expect(grid(page).getByTestId('quantity')).toHaveText('+1')
  const there = await api.working(first.id)
  expect(there.underlying).toBe('SPY')

  // Back: the ticket of the symbol is there, and opening the symbol wrote no selection.
  await page.goto('/#/workbench?symbol=SPX')
  await expect(cell(page, low, 'put.quantity')).toHaveText('−1')
  expect(await api.selected()).toBe(there.id)
  // The next click adds to it and selects it; the symbol has one ticket still.
  await cell(page, high, 'call.ask').click()
  await expect(cell(page, high, 'call.quantity')).toHaveText('+1')
  const again = await api.working(there.id)
  expect(again.id).toBe(first.id)
  expect(legs(again)).toEqual([`-1 ${low} put`, `1 ${high} call`])
  expect(await api.list('SPX')).toHaveLength(1)
  expect(errors).toEqual([])
})

test('an older revision is answered by the newest ticket and the same step once more', async ({
  page,
  baseURL,
  errors,
}) => {
  const { api, low, high } = await open(page, baseURL)
  await cell(page, low, 'call.ask').click()
  await expect(cell(page, low, 'call.quantity')).toHaveText('+1')
  await api.working(null)
  // The next edit of the page waits at the door while the ticket is edited from elsewhere, so
  // the page names an older revision.
  let conflicts = 0
  await page.route('**/api/tickets/*', async (route) => {
    if (route.request().method() !== 'PUT' || conflicts > 0) return route.continue()
    conflicts += 1
    const now = await api.working()
    await api.replace(now, [
      ...now.body.legs,
      { quantity: -3, expiration: FIRST, strike: high, right: 'put', held: false },
    ])
    const answer = await route.fetch()
    expect(answer.status()).toBe(409)
    await route.fulfill({ response: answer })
  })
  await cell(page, low, 'call.ask').click()
  await expect(cell(page, low, 'call.quantity')).toHaveText('+2')
  await expect(cell(page, high, 'put.quantity')).toHaveText('−3')
  expect(conflicts).toBe(1)
  expect(legs(await api.working())).toEqual([`2 ${low} call`, `-3 ${high} put`])
  await expect(page.getByTestId('ticket-said')).toHaveCount(0)
  // A browser reports the 409 as an error of the console: it is the answer that was looked for.
  expect(errors.filter((text) => !/409/.test(text))).toEqual([])
})

test('a ticket that is gone is made anew with the leg of the click alone', async ({
  page,
  baseURL,
  errors,
}) => {
  const { api, low, high } = await open(page, baseURL)
  await cell(page, low, 'call.ask').click()
  await cell(page, high, 'put.bid').click()
  await expect(cell(page, high, 'put.quantity')).toHaveText('−1')
  const first = await api.working(null)

  // Deleted elsewhere: the selection has no ticket any more, and the marks go.
  await api.delete(first.id)
  await expect(grid(page).getByTestId('quantity')).toHaveCount(0)
  await cell(page, high, 'put.ask').click()
  await expect(cell(page, high, 'put.quantity')).toHaveText('+1')
  const second = await api.working(null)
  expect(second.id).not.toBe(first.id)
  expect(legs(second)).toEqual([`1 ${high} put`])

  // Gone at the moment of the edit (404): the same, with the leg of that click.
  let gone = 0
  await page.route('**/api/tickets/*', async (route) => {
    if (route.request().method() !== 'PUT' || gone > 0) return route.continue()
    gone += 1
    await route.fulfill({ status: 404, json: { code: 'ticket', message: 'no such ticket' } })
  })
  await cell(page, low, 'call.bid').click()
  await expect(cell(page, low, 'call.quantity')).toHaveText('−1')
  await expect(cell(page, high, 'put.quantity')).toHaveText('')
  const third = await api.working(second.id)
  expect(third.id).not.toBe(second.id)
  expect(legs(third)).toEqual([`-1 ${low} call`])
  // The other legs went from the page with it, so it is said (decided 2026-12-17).
  await expect(page.getByTestId('ticket-said')).toHaveText(
    'The ticket shown here was deleted elsewhere; this is a new one, with the last change alone',
  )
  expect(errors.filter((text) => !/404/.test(text))).toEqual([])
})

test('an answer that the page cannot mend is said, and the ticket stays as it was', async ({
  page,
  baseURL,
}) => {
  const { api, low } = await open(page, baseURL)
  await cell(page, low, 'call.ask').click()
  await expect(cell(page, low, 'call.quantity')).toHaveText('+1')
  const said = page.getByTestId('ticket-said')

  let answer: { status: number; json: { code: string; message: string } } | null = {
    status: 422,
    json: { code: 'invalid', message: 'two legs of one contract: add their quantities' },
  }
  await page.route('**/api/tickets/*', async (route) => {
    if (route.request().method() !== 'PUT' || answer === null) return route.continue()
    await route.fulfill(answer)
  })
  await cell(page, low, 'call.ask').click()
  await expect(said).toContainText(
    'The ticket was not changed: two legs of one contract: add their quantities',
  )
  await expect(said).toHaveRole('alert')
  await expect(cell(page, low, 'call.quantity')).toHaveText('+1')
  // The word stands in the ticket panel since WP-1.6, in the line under the legs since WP-1.7S
  // S3, its Close beside it.
  const line = page.getByTestId('ticket-more')
  await expect(line.getByTestId('ticket-said')).toBeVisible()
  await line.getByRole('button', { name: 'Close' }).click()
  await expect(said).toHaveCount(0)

  // 503: the broker's data is not there.
  answer = { status: 503, json: { code: 'unavailable', message: "the broker's data is not there" } }
  await cell(page, low, 'call.ask').click()
  await expect(said).toContainText("The ticket was not changed: the broker's data is not there")
  await expect(cell(page, low, 'call.quantity')).toHaveText('+1')
  // Nothing was tried again; the next click that is taken takes the word away.
  answer = null
  await cell(page, low, 'call.ask').click()
  await expect(cell(page, low, 'call.quantity')).toHaveText('+2')
  await expect(said).toHaveCount(0)
  expect(legs(await api.working())).toEqual([`2 ${low} call`])
})

// The quantity mark of the chain (WP-1.8R, session 3; the review of 2026-12-23). Its column was 34 px
// wide and its type 12 px: "−1000" read "−100", and "−999" lost half a digit. And the cell had one
// mark: a new leg of a contract, at zero, left out or counting, took it from the held leg, which stayed
// in the title alone (decided 2026-12-23, owner: a held leg is always marked).

/** Where a mark stands: inside its cell, its text inside the mark, and the size of its type in px. */
async function fitted(mark: Locator): Promise<{ inCell: boolean; textIn: boolean; size: number }> {
  return mark.evaluate((element) => {
    const cell = element.closest('[data-col]')!.getBoundingClientRect()
    const box = element.getBoundingClientRect()
    const range = document.createRange()
    range.selectNodeContents(element)
    const text = range.getBoundingClientRect()
    const within = (a: DOMRect, b: DOMRect) =>
      a.left >= b.left - 0.1 &&
      a.right <= b.right + 0.1 &&
      a.top >= b.top - 0.1 &&
      a.bottom <= b.bottom + 0.1
    return {
      inCell: within(box, cell),
      textIn: text.left >= box.left && text.right <= box.right,
      size: Number.parseFloat(getComputedStyle(element).fontSize),
    }
  })
}

test('a quantity mark is never cut: a thousand contracts are read whole, new and held', async ({
  page,
  baseURL,
  errors,
}) => {
  const { api, low, high } = await open(page, baseURL)
  const option = (quantity: number, strike: number, right: 'call' | 'put', held = false): Leg => ({
    quantity,
    expiration: FIRST,
    strike,
    right,
    held,
    ...(held ? { cost: 1.5 } : {}),
  })
  const ticket = await api.create('SPX', [
    option(-1000, low, 'put'),
    option(1000, low, 'call'),
    option(-999, high, 'call'),
    option(250, high, 'put', true),
  ])
  await api.select(ticket.id)
  const marks: [Locator, string][] = [
    [cell(page, low, 'put.quantity').getByTestId('quantity'), '−1000'],
    [cell(page, low, 'call.quantity').getByTestId('quantity'), '+1000'],
    [cell(page, high, 'call.quantity').getByTestId('quantity'), '−999'],
    [cell(page, high, 'put.quantity').getByTestId('quantity-held'), '+250'],
  ]
  for (const [mark, text] of marks) {
    await expect(mark).toHaveText(text)
    const { inCell, textIn, size } = await fitted(mark)
    expect([text, inCell, textIn]).toEqual([text, true, true])
    // Four characters near the full size; five smaller, and never below 9 px.
    if (text.length <= 4) expect(size).toBeGreaterThanOrEqual(11.5)
    else expect(size).toBeGreaterThanOrEqual(9)
  }
  // A short one is as it was.
  await api.replace(await api.ticket(ticket.id), [option(1, low, 'call')])
  const short = cell(page, low, 'call.quantity').getByTestId('quantity')
  await expect(short).toHaveText('+1')
  expect(await fitted(short)).toEqual({ inCell: true, textIn: true, size: 12 })
  expect(errors).toEqual([])
})

test('a held leg is marked beside every new leg of its contract: at zero, left out and counting', async ({
  page,
  baseURL,
  errors,
}) => {
  const { api, low, high } = await open(page, baseURL)
  const held = (quantity: number, strike: number): Leg => ({
    quantity,
    expiration: FIRST,
    strike,
    right: 'call',
    held: true,
    cost: 1.5,
  })
  const fresh = (quantity: number, strike: number, out = false): Leg => ({
    quantity,
    expiration: FIRST,
    strike,
    right: 'call',
    held: false,
    out,
  })
  const ticket = await api.create('SPX', [held(3, high), held(-1000, low)])
  await api.select(ticket.id)
  const at = (strike: number) => cell(page, strike, 'call.quantity')
  await expect(at(high).getByTestId('quantity-held')).toHaveText('+3')
  await expect(at(high).getByTestId('quantity')).toHaveCount(0)
  // The review's three: a new leg at zero, a new leg left out, a new leg that counts.
  const cases: [Leg, string, RegExp | null][] = [
    [fresh(0, high), '0', /idle/],
    [fresh(1, high, true), '+1', /idle/],
    [fresh(1, high), '+1', null],
  ]
  for (const [leg, text, idle] of cases) {
    await api.replace(await api.ticket(ticket.id), [held(3, high), held(-1000, low), leg])
    const mark = at(high).getByTestId('quantity')
    await expect(mark).toHaveText(text)
    if (idle) await expect(mark).toHaveClass(idle)
    else await expect(mark).not.toHaveClass(/idle/)
    const kept = at(high).getByTestId('quantity-held')
    await expect(kept).toHaveText('+3')
    await expect(kept).toBeVisible()
    // Both are read whole, the held one above the new one.
    for (const one of [kept, mark]) {
      const { inCell, textIn, size } = await fitted(one)
      expect([inCell, textIn, size]).toEqual([true, true, 10])
    }
    const [above, below] = await Promise.all([kept.boundingBox(), mark.boundingBox()])
    expect(above!.y + above!.height).toBeLessThanOrEqual(below!.y + 0.1)
    await expect(at(high)).toHaveAttribute('title', /held \+3/)
  }
  // The longest of both: a held −1000 that a new +1000 closes.
  await api.replace(await api.ticket(ticket.id), [
    held(3, high),
    held(-1000, low),
    fresh(1000, low),
  ])
  for (const [testid, text] of [
    ['quantity-held', '−1000'],
    ['quantity', '+1000'],
  ]) {
    const mark = at(low).getByTestId(testid)
    await expect(mark).toHaveText(text)
    const { inCell, textIn, size } = await fitted(mark)
    expect([text, inCell, textIn]).toEqual([text, true, true])
    expect(size).toBeGreaterThanOrEqual(9)
  }
  await expect(at(low)).toHaveAccessibleName(
    `Quantity of the ${low} call: +1000, held −1000; Enter changes it`,
  )
  expect(errors).toEqual([])
})
