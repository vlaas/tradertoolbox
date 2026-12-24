import type { BrowserContext, Locator, Page } from '@playwright/test'
import { Api, expect, logIn, test } from './app.ts'

// The link from the symbol box's pop-up to the screen "Watchlists" (WP-1.8R, session 2, P6; decided
// 2026-12-23, owner): where it stands, what it says, how the keys reach it, and what it does in an
// unlinked window. The pop-up itself is `search.spec.ts`, the screen `watchlists.spec.ts`.

const box = (page: Page): Locator => page.getByLabel('Symbol', { exact: true })
const popup = (page: Page): Locator => page.getByTestId('symbol-popup')
const choice = (page: Page): Locator => page.getByTestId('watchlist')
const link = (page: Page): Locator => popup(page).getByRole('link')
const nameField = (page: Page): Locator => page.getByLabel('Name of the watchlist')
const params = (page: Page) => new URLSearchParams(page.url().split('#')[1]?.split('?')[1] ?? '')
const EQUITIES = (...names: string[]) => names.map((symbol) => ({ symbol, kind: 'equity' }))

async function shows(page: Page, symbol: string): Promise<void> {
  await expect(box(page)).toHaveValue(symbol)
  await expect(page.getByRole('treegrid', { name: `Option chain of ${symbol}` })).toBeVisible()
}

async function windowAt(context: BrowserContext, address: string): Promise<Page> {
  const other = await context.newPage()
  await other.goto(address)
  return other
}

/** Logged in, with no ticket and no list; SPX is what the windows follow. */
async function start(page: Page, baseURL: string | undefined): Promise<Api> {
  await logIn(page)
  const api = new Api(page, baseURL ?? '')
  await api.clear()
  await api.clearLists()
  await api.follow({ symbol: 'SPX' })
  return api
}

test.afterEach(async ({ page, baseURL }) => {
  const api = new Api(page, baseURL ?? '')
  await api.clear().catch(() => {})
  await api.clearLists().catch(() => {})
})

test('the link of the pop-up opens the list that it shows; the way back is the workbench', async ({
  page,
  baseURL,
  errors,
}) => {
  const api = await start(page, baseURL)
  await page.goto('/#/workbench?symbol=SPX')
  await shows(page, 'SPX')
  // Without any list it leads to the screen, where one is made.
  await box(page).click()
  await expect(page.getByTestId('no-watchlist')).toHaveText('No watchlist yet.')
  await expect(link(page)).toHaveText('Make or copy one')
  await expect(link(page)).toHaveAttribute('href', '#/watchlists')
  await link(page).click()
  await expect(page.getByTestId('no-list')).toBeVisible()
  await page.goBack()
  await shows(page, 'SPX')

  await api.makeList('First', EQUITIES('SPY'))
  const second = await api.makeList('Second', EQUITIES('T'))
  await box(page).click()
  await expect(link(page)).toHaveText('Edit lists')
  await choice(page).selectOption({ label: 'Second (1)' })
  await expect(link(page)).toHaveAttribute('href', `#/watchlists?list=${second.id}`)
  await link(page).click()
  await expect(page.getByRole('main', { name: 'Watchlists' })).toBeVisible()
  await expect(nameField(page)).toHaveValue('Second')
  await expect(popup(page)).toHaveCount(0)
  await page.goBack()
  await shows(page, 'SPX')
  await expect(popup(page)).toBeHidden()
  // While a text is typed there is no link: the matches are shown.
  await box(page).fill('aap')
  await expect(popup(page).locator('[data-symbol="AAPL"]')).toBeVisible()
  await expect(link(page)).toHaveCount(0)
  expect(errors).toEqual([])
})

test('Tab goes from the box to the choice of the list and to the link; Shift+Tab back, Esc closes, Enter follows it', async ({
  page,
  baseURL,
  errors,
}) => {
  const api = await start(page, baseURL)
  await page.goto('/#/workbench?symbol=SPX')
  await shows(page, 'SPX')
  await box(page).focus()
  await page.keyboard.press('ArrowDown')
  await expect(link(page)).toHaveText('Make or copy one')
  await page.keyboard.press('Tab')
  await expect(link(page)).toBeFocused()
  await page.keyboard.press('Escape')
  await expect(popup(page)).toBeHidden()
  await expect(box(page)).toBeFocused()

  const list = await api.makeList('Keys', EQUITIES('SPY', 'T'))
  await page.keyboard.press('ArrowDown')
  await expect(choice(page)).toBeVisible()
  await page.keyboard.press('Tab')
  await expect(choice(page)).toBeFocused()
  await page.keyboard.press('Tab')
  await expect(link(page)).toBeFocused()
  await expect(popup(page)).toBeVisible()
  await page.keyboard.press('Shift+Tab')
  await expect(choice(page)).toBeFocused()
  await page.keyboard.press('Shift+Tab')
  await expect(box(page)).toBeFocused()
  await expect(popup(page)).toBeVisible()
  // The rows' keys are as they were.
  await page.keyboard.press('ArrowDown')
  await expect(popup(page).locator('[data-symbol="SPY"]')).toHaveAttribute('aria-selected', 'true')
  // On from the link the pop-up is left, and closes.
  await page.keyboard.press('Tab')
  await page.keyboard.press('Tab')
  await expect(link(page)).toBeFocused()
  await page.keyboard.press('Tab')
  await expect(popup(page)).toBeHidden()

  await box(page).focus()
  await page.keyboard.press('ArrowDown')
  await expect(choice(page)).toBeVisible()
  await page.keyboard.press('Tab')
  await page.keyboard.press('Tab')
  await expect(link(page)).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(nameField(page)).toHaveValue('Keys')
  expect(params(page).get('list')).toBe(list.id)

  // Closed, the pop-up takes no Tab: it goes through the top line as ever.
  await page.goBack()
  await shows(page, 'SPX')
  await box(page).focus()
  await page.keyboard.press('Tab')
  await expect(page.getByTestId('link')).toBeFocused()
  await expect(popup(page)).toBeHidden()
  expect(errors).toEqual([])
})

test('from an unlinked window the link selects nothing, and the way back and the menu give its workbench as it was', async ({
  page,
  baseURL,
  context,
  errors,
}) => {
  const api = await start(page, baseURL)
  await api.makeList('Mine', EQUITIES('SPY', 'T'))
  const chosen: string[] = []
  page.on('request', (request) => {
    if (request.method() === 'PUT' && request.url().endsWith('/api/selection')) {
      chosen.push(request.postData() ?? '')
    }
  })
  await page.goto('/#/workbench?symbol=AAPL&link=off')
  await shows(page, 'AAPL')
  const second = await windowAt(context, '/#/workbench?symbol=SPX')
  await shows(second, 'SPX')
  const back = async () => {
    await shows(page, 'AAPL')
    expect(params(page).get('link')).toBe('off')
    await expect(page.getByTestId('link')).toHaveAttribute('aria-pressed', 'false')
  }
  await box(page).click()
  await link(page).click()
  await expect(nameField(page)).toHaveValue('Mine')
  await page.goBack()
  await back()
  await box(page).click()
  await link(page).click()
  await expect(nameField(page)).toHaveValue('Mine')
  await page.getByTestId('screens').click()
  await page.getByRole('menuitem', { name: 'Workbench', exact: true }).click()
  await back()
  await shows(second, 'SPX')
  expect(chosen).toEqual([])
  expect(errors).toEqual([])
})

for (const size of [
  { width: 1440, height: 900 },
  { width: 1024, height: 600 },
  { width: 800, height: 560 },
]) {
  test(`the link stands at the right end of the pop-up’s head at ${size.width} by ${size.height}, whatever the list’s name`, async ({
    page,
    baseURL,
    errors,
  }) => {
    await page.setViewportSize(size)
    const api = await start(page, baseURL)
    await page.goto('/#/workbench?symbol=SPX')
    await shows(page, 'SPX')
    const placed = async (one: Locator) => {
      const at = await one.boundingBox()
      if (at === null) throw new Error('not drawn')
      return at
    }
    const right: number[] = []
    /** Inside the pop-up and the window, on the line of what stands left of it, which it does not touch. */
    const stands = async (beside: Locator) => {
      const [at, by, around] = [
        await placed(link(page)),
        await placed(beside),
        await placed(popup(page)),
      ]
      expect(Math.abs(at.y + at.height / 2 - (by.y + by.height / 2))).toBeLessThanOrEqual(2)
      expect(at.x).toBeGreaterThanOrEqual(by.x + by.width + 4)
      expect(at.x + at.width).toBeLessThanOrEqual(around.x + around.width - 4)
      expect(at.x + at.width).toBeLessThanOrEqual(size.width)
      expect(at.y).toBeGreaterThanOrEqual(around.y)
      expect(at.y + at.height).toBeLessThanOrEqual(size.height)
      right.push(Math.round(at.x + at.width))
      // Nothing in the head is wider than the pop-up.
      expect(await popup(page).evaluate((el) => el.scrollWidth - el.clientWidth)).toBe(0)
    }
    await box(page).click()
    await stands(page.getByTestId('no-watchlist'))
    await page.keyboard.press('Escape')
    await api.makeList('A', EQUITIES('SPY'))
    await api.makeList('W'.repeat(64), EQUITIES('T'))
    await box(page).click()
    await stands(choice(page))
    await choice(page).selectOption({ index: 1 })
    await stands(choice(page))
    expect(new Set(right).size).toBe(1)
    expect(errors).toEqual([])
  })
}
