import type { BrowserContext, Locator, Page } from '@playwright/test'
import { Api, expect, hide, logIn, type Selection, test } from './app.ts'

// The symbol box's pop-up (WP-1.8, part 4; WB-09; product definition 6.3, "Decided 2026-12-19"): the
// matches while typing, the application's own first and the broker's under them. A choice goes through
// the window's `Following`, as a symbol typed whole does: the tests assert the symbol after it, not the
// ticket. The suite's backend keeps the symbols seen from test to test.

const box = (page: Page): Locator => page.getByLabel('Symbol', { exact: true })
const popup = (page: Page): Locator => page.getByTestId('symbol-popup')
const refused = (page: Page): Locator => page.getByTestId('symbol-refused')
const params = (page: Page) => new URLSearchParams(page.url().split('#')[1]?.split('?')[1] ?? '')
/** A match of the open pop-up, in either group. */
const match = (page: Page, symbol: string): Locator =>
  popup(page).locator(`[role="option"][data-symbol="${symbol}"]`)
const group = (page: Page, name: 'Yours' | 'Broker'): Locator =>
  popup(page).getByRole('group', { name })

/** The window shows the chain of a symbol, its box and its address say so. */
async function shows(page: Page, symbol: string): Promise<void> {
  await expect(box(page)).toHaveValue(symbol)
  await expect(page.getByRole('treegrid', { name: `Option chain of ${symbol}` })).toBeVisible()
  await expect(page.getByTestId('money').first()).toBeVisible()
  expect(params(page).get('symbol')).toBe(symbol)
}

async function windowAt(context: BrowserContext, address: string): Promise<Page> {
  const other = await context.newPage()
  await other.goto(address)
  return other
}

/** The selections that a page sets over REST, as it sends them. */
function choices(page: Page): unknown[] {
  const sent: unknown[] = []
  page.on('request', (request) => {
    if (request.method() === 'PUT' && new URL(request.url()).pathname === '/api/selection') {
      sent.push(request.postDataJSON())
    }
  })
  return sent
}

/** Logged in, with no ticket and nothing selected. `shared`: what the windows follow. */
async function start(page: Page, baseURL: string | undefined, shared?: Partial<Selection>) {
  await logIn(page)
  const api = new Api(page, baseURL ?? '')
  await api.clear()
  if (shared !== undefined) await api.follow(shared)
  return api
}

/** What the page asked of the search, with the page's own clock (ms): counted in the page, so that
 * the pause is measured where it is kept. */
interface Asked {
  text: string
  broker: boolean
  at: number
}

async function counting(page: Page): Promise<() => Promise<Asked[]>> {
  await page.addInitScript(() => {
    const asked: [string, number][] = []
    Object.defineProperty(window, 's3tAsked', { value: asked })
    const fetched = window.fetch.bind(window)
    window.fetch = (input: RequestInfo | URL, init?: RequestInit) => {
      const url = input instanceof Request ? input.url : String(input)
      if (url.includes('/api/symbols?')) asked.push([url, performance.now()])
      return fetched(input, init)
    }
  })
  return async () =>
    (
      await page.evaluate(() => (window as unknown as { s3tAsked: [string, number][] }).s3tAsked)
    ).map(([url, at]) => {
      const query = new URL(url, 'http://page').searchParams
      return { text: query.get('text') ?? '', broker: query.get('broker') === 'true', at }
    })
}

const BROKER = (url: URL) =>
  url.pathname === '/api/symbols' && url.searchParams.get('broker') === 'true'

test.afterEach(async ({ page, baseURL }) => {
  const api = new Api(page, baseURL ?? '')
  await api.clear().catch(() => {})
  await api.clearLists().catch(() => {})
})

for (const linked of [true, false]) {
  const how = linked ? 'linked' : 'unlinked'

  test(`a click on a match opens its symbol: ${how}`, async ({
    page,
    baseURL,
    context,
    errors,
  }) => {
    const api = await start(page, baseURL, { symbol: 'SPX' })
    await page.goto(`/#/workbench?symbol=SPX${linked ? '' : '&link=off'}`)
    const second = await windowAt(context, '/#/workbench?symbol=SPX')
    await shows(page, 'SPX')
    await shows(second, 'SPX')
    const sent = choices(page)

    await box(page).fill('aap')
    await expect(popup(page)).toBeVisible()
    await match(page, 'AAPL').click()
    await expect(popup(page)).toBeHidden()
    await shows(page, 'AAPL')
    await shows(second, linked ? 'AAPL' : 'SPX')
    expect(sent).toEqual(linked ? [{ symbol: 'AAPL' }] : [])
    expect((await api.selection()).symbol).toBe(linked ? 'AAPL' : 'SPX')
    expect(errors).toEqual([])
  })

  test(`a match that the box then refuses is said there and moves no window: ${how}`, async ({
    page,
    baseURL,
    context,
    errors,
  }) => {
    const api = await start(page, baseURL, { symbol: 'SPX' })
    await page.goto(`/#/workbench?symbol=SPX${linked ? '' : '&link=off'}`)
    const second = await windowAt(context, '/#/workbench?symbol=SPX')
    await shows(page, 'SPX')
    await shows(second, 'SPX')
    const sent = choices(page)

    // The fake broker finds BRK/B and has no instrument of it (section 8, "From WP-1.8, part 2b").
    await box(page).fill('brk')
    await expect(group(page, 'Broker').locator('[data-symbol="BRK/B"]')).toBeVisible()
    await match(page, 'BRK/B').click()
    await expect(refused(page)).toHaveText(
      'BRK/B was not opened: the broker knows no stock, ETF or index of this symbol.',
    )
    await expect(popup(page)).toBeHidden()
    await expect(box(page)).toHaveValue('BRK/B')
    await expect(box(page)).toHaveAttribute('aria-invalid', 'true')
    await expect(box(page)).toBeFocused()
    expect(sent).toEqual(linked ? [{ symbol: 'BRK/B' }] : [])
    expect(await api.selection()).toEqual({ symbol: 'SPX', ticket: null })
    for (const one of [page, second]) {
      await expect(one.getByRole('treegrid', { name: 'Option chain of SPX' })).toBeVisible()
      expect(params(one).get('symbol')).toBe('SPX')
    }
    // The browser reports the refusal of a linked window's choice itself.
    expect(errors.filter((text) => !/404/.test(text))).toEqual([])
  })
}

test('the arrows move the active row past what is not opened, around the ends; Esc closes and gives the symbol back', async ({
  page,
  baseURL,
  errors,
}) => {
  await start(page, baseURL, { symbol: 'SPX' })
  await page.goto('/#/workbench?symbol=SPX')
  await shows(page, 'SPX')
  // The fake's /ES and its contracts are futures: shown muted, "not shown yet", and no choice.
  await box(page).fill('es')
  const future = match(page, '/ES')
  await expect(future).toBeVisible()
  await expect(future).toHaveAttribute('aria-disabled', 'true')
  await expect(future).toContainText('not shown yet')
  await expect(future).toContainText('Future')
  await expect(page.getByTestId('broker-said')).toBeHidden()
  const open = popup(page).locator('[role="option"]:not([aria-disabled="true"])')
  const count = await open.count()
  expect(count).toBeGreaterThan(1)
  const first = await open.first().getAttribute('data-symbol')
  const last = await open.last().getAttribute('data-symbol')
  const activeSymbol = async () => {
    const id = await box(page).getAttribute('aria-activedescendant')
    return id === null ? null : page.locator(`[id="${id}"]`).getAttribute('data-symbol')
  }
  expect(await activeSymbol()).toBeNull()
  await expect(box(page)).toHaveAttribute('aria-expanded', 'true')
  await page.keyboard.press('ArrowDown')
  expect(await activeSymbol()).toBe(first)
  await expect(match(page, first ?? '')).toHaveAttribute('aria-selected', 'true')
  await page.keyboard.press('ArrowUp')
  expect(await activeSymbol()).toBe(last)
  await page.keyboard.press('ArrowDown')
  expect(await activeSymbol()).toBe(first)
  // A click on a muted row does nothing. (Playwright waits for a row marked disabled to be enabled.)
  await future.click({ force: true })
  await expect(popup(page)).toBeVisible()
  await expect(box(page)).toHaveValue('es')

  await page.keyboard.press('Escape')
  await expect(popup(page)).toBeHidden()
  await expect(box(page)).toHaveValue('SPX')
  await expect(box(page)).toHaveAttribute('aria-expanded', 'false')
  await expect(box(page)).not.toHaveAttribute('aria-activedescendant')
  await expect(page.getByRole('treegrid', { name: 'Option chain of SPX' })).toBeVisible()
  expect(errors).toEqual([])
})

test('Enter chooses the active row, else the text as typed; Tab and a click elsewhere close the pop-up and drop the text', async ({
  page,
  baseURL,
  errors,
}) => {
  await start(page, baseURL, { symbol: 'SPX' })
  await page.goto('/#/workbench?symbol=SPX')
  await shows(page, 'SPX')
  // A company's name finds its symbol (decision 1 of the scope).
  await box(page).fill('apple')
  await expect(match(page, 'AAPL')).toBeVisible()
  await page.keyboard.press('Enter')
  await expect(refused(page)).toHaveText(
    'APPLE was not opened: the broker knows no stock, ETF or index of this symbol.',
  )
  await expect(popup(page)).toBeHidden()
  await box(page).fill('apple')
  await expect(match(page, 'AAPL')).toBeVisible()
  await page.keyboard.press('ArrowDown')
  await expect(match(page, 'AAPL')).toHaveAttribute('aria-selected', 'true')
  await page.keyboard.press('Enter')
  await expect(popup(page)).toBeHidden()
  await shows(page, 'AAPL')

  await box(page).fill('sp')
  await expect(popup(page)).toBeVisible()
  await page.keyboard.press('Tab')
  await expect(popup(page)).toBeHidden()
  await expect(box(page)).toHaveValue('AAPL')
  await expect(page.getByTestId('link')).toBeFocused()

  await box(page).fill('sp')
  await expect(popup(page)).toBeVisible()
  // Where nothing is: the top line's room between its controls and its menus.
  await page.locator('header.topbar').click({ position: { x: 1000, y: 19 } })
  await expect(popup(page)).toBeHidden()
  await expect(box(page)).toHaveValue('AAPL')
  expect(errors.filter((text) => !/404/.test(text))).toEqual([])
})

test('a click in the box or ArrowDown opens the pop-up, a focus alone does not; without a text it shows the symbols opened last', async ({
  page,
  baseURL,
  errors,
}) => {
  await start(page, baseURL, { symbol: 'SPX' })
  await page.goto('/#/workbench?symbol=SPX')
  await shows(page, 'SPX')
  await box(page).focus()
  await page.waitForTimeout(500)
  await expect(popup(page)).toBeHidden()
  await page.keyboard.press('ArrowDown')
  await expect(popup(page)).toBeVisible()
  // No list is there: that is said, and the symbols opened last stand in its place.
  await expect(page.getByTestId('no-watchlist')).toHaveText('No watchlist yet.')
  await expect(popup(page).getByRole('group', { name: 'Opened last' })).toBeVisible()
  // SPX was opened: it is among them, and no broker is asked for them.
  await expect(match(page, 'SPX')).toBeVisible()
  await expect(page.getByTestId('broker-said')).toHaveCount(0)
  await page.keyboard.press('Escape')
  await expect(popup(page)).toBeHidden()
  await box(page).click()
  await expect(popup(page)).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(popup(page)).toBeHidden()

  // The watchlist's button left of the box (the owner's look, 2026-12-22): it shows the list, a
  // second click closes it, and the focus is in the box for its keys. Over a typed text it shows the
  // list in place of the matches.
  const button = page.getByTestId('watchlist-button')
  await expect(button).toHaveAccessibleName('Watchlist')
  await expect(button).toHaveAttribute('aria-expanded', 'false')
  await button.click()
  await expect(page.getByTestId('no-watchlist')).toBeVisible()
  await expect(button).toHaveAttribute('aria-expanded', 'true')
  await expect(box(page)).toBeFocused()
  await button.click()
  await expect(popup(page)).toBeHidden()
  await box(page).fill('aap')
  await expect(match(page, 'AAPL')).toBeVisible()
  await button.click()
  await expect(page.getByTestId('no-watchlist')).toBeVisible()
  await expect(box(page)).toHaveValue('SPX')
  await page.keyboard.press('Escape')
  await expect(popup(page)).toBeHidden()
  expect(errors).toEqual([])
})

test('the own symbols come at once and ask nobody; the broker is asked after the pause, once, for the last text', async ({
  page,
  baseURL,
  errors,
}) => {
  const asked = await counting(page)
  // The broker's answers are held: the own matches do not wait for them.
  const held: (() => Promise<void>)[] = []
  await page.route(BROKER, (route) => {
    held.push(() => route.continue().catch(() => {}))
  })
  await start(page, baseURL, { symbol: 'SPX' })
  await page.goto('/#/workbench?symbol=SPX')
  await shows(page, 'SPX')
  await box(page).selectText()
  await box(page).pressSequentially('spx', { delay: 40 })
  await expect(group(page, 'Yours').locator('[data-symbol="SPX"]')).toBeVisible()
  await expect(page.getByTestId('broker-said')).toHaveText('Asking the broker…')
  await expect.poll(() => held.length).toBe(1)
  const own = (await asked()).filter((a) => !a.broker)
  expect(own.map((a) => a.text)).toEqual(['s', 'sp', 'spx'])
  const broker = (await asked()).filter((a) => a.broker)
  // Typed within the pause, so asked once, for the last text; and the pause was kept.
  expect(broker.map((a) => a.text)).toEqual(['spx'])
  expect(broker[0].at - own[2].at).toBeGreaterThanOrEqual(399)
  for (const release of held.splice(0)) await release()
  await expect(group(page, 'Broker').locator('[data-symbol="SPXC"]')).toBeVisible()
  await expect(page.getByTestId('broker-said')).toBeHidden()
  // The own symbol is not among the broker's.
  await expect(group(page, 'Broker').locator('[data-symbol="SPX"]')).toHaveCount(0)
  expect(errors).toEqual([])
})

test("an answer of the broker to an older text is not shown: the newer text's is", async ({
  page,
  baseURL,
  errors,
}) => {
  const asked = await counting(page)
  let older: (() => Promise<void>) | null = null
  await page.route(BROKER, (route, request) => {
    const text = new URL(request.url()).searchParams.get('text')
    if (text === 'sp') older = () => route.continue().catch(() => {})
    else void route.continue()
  })
  await start(page, baseURL, { symbol: 'SPX' })
  await page.goto('/#/workbench?symbol=SPX')
  await shows(page, 'SPX')
  await box(page).fill('sp')
  await expect.poll(() => older !== null).toBe(true)
  await box(page).fill('spy')
  // SPYG is a match of both texts; SPAB of the older one alone.
  await expect(group(page, 'Broker').locator('[data-symbol="SPYG"]')).toBeVisible()
  await (older as unknown as () => Promise<void>)()
  await page.waitForTimeout(500)
  await expect(match(page, 'SPAB')).toHaveCount(0)
  expect((await asked()).filter((a) => a.broker).map((a) => a.text)).toEqual(['sp', 'spy'])
  expect(errors).toEqual([])
})

test('a hidden window closes the pop-up and asks the broker nothing', async ({
  page,
  baseURL,
  errors,
}) => {
  const asked = await counting(page)
  await start(page, baseURL, { symbol: 'SPX' })
  await page.goto('/#/workbench?symbol=SPX')
  await shows(page, 'SPX')
  await box(page).fill('aap')
  await hide(page, true)
  await expect(popup(page)).toBeHidden()
  await page.waitForTimeout(1000)
  expect((await asked()).map((a) => [a.text, a.broker])).toEqual([['aap', false]])
  await hide(page, false)
  await expect(popup(page)).toBeHidden()
  // What was typed stays, as in a window that has lost the focus.
  await expect(box(page)).toHaveValue('aap')
  expect(errors).toEqual([])
})

// The chosen list in the pop-up (P3, P4): the lists are copies of the fake broker's, made over REST.

const rows = (page: Page): Locator => popup(page).getByTestId('list-rows')
const row = (page: Page, symbol: string): Locator =>
  rows(page).locator(`[role="option"][data-symbol="${symbol}"]`)

test('without a text the pop-up shows the chosen list: its rows, what is not quoted muted, the broker’s rank; a click on a row moves the windows', async ({
  page,
  baseURL,
  context,
  errors,
}) => {
  const api = await start(page, baseURL, { symbol: 'SPX' })
  await api.copyList('Core')
  await page.goto('/#/workbench?symbol=SPX')
  const second = await windowAt(context, '/#/workbench?symbol=SPX')
  await shows(page, 'SPX')
  await shows(second, 'SPX')
  await box(page).click()
  await expect(page.getByLabel('Watchlist:')).toHaveValue(/.+/)
  await expect(page.getByTestId('watchlist').locator('option:checked')).toHaveText('Core (5)')
  await expect(rows(page).getByRole('listbox', { name: 'Watchlist Core' })).toBeVisible()
  const symbols = await rows(page)
    .locator('[role="option"]')
    .evaluateAll((all) => all.map((one) => one.getAttribute('data-symbol')))
  expect(symbols.slice(0, 3)).toEqual(['SPY', 'SPX', 'AAPL'])
  expect(symbols).toHaveLength(5)
  for (const symbol of ['SPY', 'SPX', 'AAPL']) {
    await expect(row(page, symbol)).toHaveAttribute('data-state', 'live')
    await expect(row(page, symbol).locator('[data-col="last"]')).toHaveText(/^[\d,]+\.\d\d$/)
    await expect(row(page, symbol).locator('[data-col="change"]')).toHaveText(
      /^([+-]\d+\.\d\d|0\.00)%$/,
    )
  }
  // The future and the option are rows of the list, muted, and no choice.
  const [future, option] = symbols.slice(3) as string[]
  await expect(row(page, future).locator('[data-col="said"]')).toHaveText('Future · not shown yet')
  await expect(row(page, option).locator('[data-col="said"]')).toHaveText('Option · not shown yet')
  for (const one of [future, option]) {
    await expect(row(page, one)).toHaveAttribute('aria-disabled', 'true')
  }
  // AAPL's rank is above 100 on the fake, and is not cut; it is named the broker's, with its time.
  const rank = row(page, 'AAPL').locator('[data-col="rank"]')
  await expect(rank).toHaveText(/^\d+$/)
  expect(Number(await rank.textContent())).toBeGreaterThan(100)
  await expect(rank).toHaveAttribute(
    'title',
    /^The broker's IV rank: \d+\.\d, of \d{4}-\d\d-\d\d \d\d:\d\d ET\. The application's own rank comes with R3\.$/,
  )
  // The earnings date whole, with the days to it from the market's day (the owner's look, 2026-12-22).
  const earnings = row(page, 'AAPL').locator('[data-col="earnings"]')
  await expect(earnings).toHaveText(/^\d{4}-\d\d-\d\d \(\d+d\)$/)
  await expect(earnings).toHaveAttribute('title', /^Earnings \d{4}-\d\d-\d\d/)
  // The keys move past what is not quoted, around the ends.
  for (const symbol of ['SPY', 'SPX', 'AAPL', 'SPY']) {
    await page.keyboard.press('ArrowDown')
    await expect(row(page, symbol)).toHaveAttribute('aria-selected', 'true')
  }
  await row(page, 'AAPL').click()
  await expect(popup(page)).toBeHidden()
  await shows(page, 'AAPL')
  await shows(second, 'AAPL')
  expect((await api.selection()).symbol).toBe('AAPL')
  expect(errors).toEqual([])
})

test('another list is chosen and kept in this browser; a symbol without data says why; crypto and an entry of no kind are muted', async ({
  page,
  baseURL,
  errors,
}) => {
  const api = await start(page, baseURL, { symbol: 'SPX' })
  await api.copyList('Core')
  const odd = await api.copyList('Odd lots')
  await page.goto('/#/workbench?symbol=SPX')
  await shows(page, 'SPX')
  await box(page).click()
  const choice = page.getByTestId('watchlist')
  await expect(choice.locator('option')).toHaveText(['Core (5)', 'Odd lots (4)'])
  // A click on the choice keeps the pop-up open: the focus goes into it, and the text stays dropped.
  await choice.click()
  await expect(popup(page)).toBeVisible()
  await choice.selectOption({ label: 'Odd lots (4)' })
  await expect(rows(page).getByRole('listbox', { name: 'Watchlist Odd lots' })).toBeVisible()
  await expect(row(page, 'T')).toHaveAttribute('data-state', 'live')
  await expect(row(page, 'BRK/B').locator('[data-col="said"]')).toHaveText(
    'the broker does not know this symbol',
    {
      timeout: 20_000,
    },
  )
  await expect(row(page, 'BTC/USD').locator('[data-col="said"]')).toHaveText(
    'Crypto · not shown yet',
  )
  await expect(row(page, 'ZVZZT').locator('[data-col="said"]')).toHaveText(
    'Unknown · not shown yet',
  )
  expect(await page.evaluate(() => localStorage.getItem('s3t.workbench.watchlist'))).toBe(odd)
  // Esc from the choice closes the pop-up and gives the focus back to the box.
  await choice.focus()
  await page.keyboard.press('Escape')
  await expect(popup(page)).toBeHidden()
  await expect(box(page)).toBeFocused()

  await page.reload()
  await shows(page, 'SPX')
  await box(page).click()
  await expect(choice.locator('option:checked')).toHaveText('Odd lots (4)')
  await expect(row(page, 'T')).toBeVisible()
  expect(errors).toEqual([])
})

test('a list that is shown asks for its pairs, and lets them go when the pop-up closes or the page is hidden', async ({
  page,
  baseURL,
  errors,
}) => {
  const api = await start(page, baseURL, { symbol: 'SPX' })
  await api.copyList('Core')
  await page.goto('/#/workbench?symbol=SPX')
  await shows(page, 'SPX')
  // The three of the symbol's quote in the top line (WP-1.8Q).
  const line = 3
  await expect.poll(() => api.quotePairs()).toBe(line)
  // Three pairs each for SPY, SPX and AAPL; none for the future and the option (SUB-05).
  await box(page).click()
  await expect(row(page, 'SPY')).toBeVisible()
  await expect.poll(() => api.quotePairs()).toBe(line + 9)
  await page.keyboard.press('Escape')
  await expect(popup(page)).toBeHidden()
  await expect.poll(() => api.quotePairs()).toBe(line)
  await page.keyboard.press('ArrowDown')
  await expect(row(page, 'SPY')).toBeVisible()
  await expect.poll(() => api.quotePairs()).toBe(line + 9)
  await hide(page, true)
  await expect(popup(page)).toBeHidden()
  await expect.poll(() => api.quotePairs()).toBe(0)
  await hide(page, false)
  await expect.poll(() => api.quotePairs()).toBe(line)
  await page.waitForTimeout(1000)
  expect(await api.quotePairs()).toBe(line)

  // Without any list the pop-up asks for no pair.
  await api.clearLists()
  await box(page).click()
  await expect(page.getByTestId('no-watchlist')).toBeVisible()
  await page.waitForTimeout(1000)
  expect(await api.quotePairs()).toBe(line)
  expect(errors).toEqual([])
})

// The broker's rank in the top line (P5), and where the pop-up opens (P6), by position.

async function middle(one: Locator): Promise<{ x: number; y: number }> {
  const at = await one.boundingBox()
  if (at === null) throw new Error('not drawn')
  return { x: Math.round(at.x + at.width / 2), y: Math.round(at.y + at.height / 2) }
}

for (const size of [
  { width: 1024, height: 600 },
  { width: 800, height: 560 },
]) {
  test(`the broker’s rank above 100 wraps nothing and moves no button of the top line at ${size.width} by ${size.height}`, async ({
    page,
    baseURL,
    errors,
  }) => {
    await page.setViewportSize(size)
    await start(page, baseURL, { symbol: 'SPX' })
    await page.goto('/#/workbench?symbol=SPX')
    await shows(page, 'SPX')
    const rank = page.getByTestId('rank')
    await expect(rank).toHaveText(/^IVR \d{1,2}$/)
    await expect(rank).toHaveAttribute('title', /^The broker's IV rank: \d+\.\d, of .+ ET\. /)
    const line = async () => ({
      bar: (await page.locator('header.topbar').boundingBox())?.height,
      rankHeight: (await rank.boundingBox())?.height,
      rankWidth: (await rank.boundingBox())?.width,
      link: await middle(page.getByTestId('link')),
      screens: await middle(page.getByTestId('screens')),
      times: await middle(page.getByTestId('times')),
      account: await middle(page.getByTestId('account-menu')),
    })
    const before = await line()
    // One row, with the watchlist's button: the first control and the last stand level.
    expect(before.account.y).toBe(before.screens.y)
    await box(page).fill('AAPL')
    await page.keyboard.press('Enter')
    await shows(page, 'AAPL')
    await expect(rank).toHaveText(/^IVR 1\d\d$/)
    expect(await line()).toEqual(before)
    // The figure stays inside its place.
    expect(await rank.evaluate((el) => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(0)
    expect(errors).toEqual([])
  })
}

for (const size of [
  { width: 1440, height: 900 },
  { width: 1024, height: 600 },
  { width: 800, height: 560 },
]) {
  test(`the pop-up opens under the box and inside the window at ${size.width} by ${size.height}`, async ({
    page,
    baseURL,
    errors,
  }) => {
    await page.setViewportSize(size)
    const api = await start(page, baseURL, { symbol: 'SPX' })
    await api.copyList('Long list')
    await page.goto('/#/workbench?symbol=SPX')
    await shows(page, 'SPX')
    const inside = async () => {
      const at = await popup(page).boundingBox()
      const under = await box(page).boundingBox()
      if (at === null || under === null) throw new Error('not drawn')
      expect(at.y).toBeGreaterThanOrEqual(under.y + under.height)
      expect(at.x).toBeGreaterThanOrEqual(0)
      expect(at.x + at.width).toBeLessThanOrEqual(size.width)
      expect(at.y + at.height).toBeLessThanOrEqual(size.height)
      return { at, under }
    }
    // A long list scrolls inside the pop-up, and the page does not scroll for it.
    await box(page).click()
    await expect(row(page, 'SPY')).toBeVisible()
    const { at, under } = await inside()
    // At the box's left edge, or moved left so that it stays 4 px inside the window.
    expect(Math.abs(at.x - under.x) < 1 || size.width - (at.x + at.width) <= 4.5).toBe(true)
    expect(await popup(page).evaluate((el) => el.scrollHeight > el.clientHeight)).toBe(true)
    await page.keyboard.press('Escape')
    // The matches, the broker's answered: with "Long list" copied, all of its 20 for "sp" are among
    // the own symbols already, and that is said.
    await box(page).fill('sp')
    await expect(group(page, 'Yours')).toBeVisible()
    await expect(page.getByTestId('broker-said')).toHaveText('No other match at the broker.')
    await inside()
    expect(errors).toEqual([])
  })
}
