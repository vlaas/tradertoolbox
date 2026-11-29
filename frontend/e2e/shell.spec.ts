import { expect, logIn, PASSWORD, quoteRow, test } from './app.ts'

// The shell in each engine (UI-01, UI-05, UI-08 base, GEN-03, GEN-11, SEC-01): the login screen,
// the screen of the address, the marks, the status bar, the logout. Against this engine's backend.

test('the login screen, then the status screen with its marks, and no page scroll', async ({
  page,
  errors,
}) => {
  await page.goto('/#/status')
  await expect(page.getByRole('heading', { name: 'Self-3-Trader' })).toBeVisible()
  // One wrong password: the hold after five is for the backend of this engine.
  await page.getByLabel('Password').fill('not the password')
  await page.getByRole('button', { name: 'Log in' }).click()
  await expect(page.getByTestId('login-error')).toHaveText('The password is wrong.')
  await page.getByLabel('Password').fill(PASSWORD)
  await page.getByRole('button', { name: 'Log in' }).click()

  await expect(page.getByRole('main', { name: 'Status' })).toBeVisible()
  await expect(page).toHaveURL(/#\/status$/)
  await expect(page).toHaveTitle('Status · Self-3-Trader')
  await expect(page.getByTestId('source-mark-top')).toHaveText('SYNTHETIC DATA')
  await expect(page.getByTestId('source-mark-status')).toHaveText('SYNTHETIC DATA')
  await expect(page.getByTestId('account')).toHaveText('main')
  // The status bar is compact; each part has its whole sentence as its title.
  await expect(page.getByTestId('status-connection')).toHaveText('Backend ok')
  // A gap of an earlier test of this engine's backend may be in the bar for ten minutes.
  await expect(page.getByTestId('status-stream')).toHaveText(/^Stream ok · 0\.5 s( · gap \d+ s)?$/)
  await expect(page.getByTestId('status-stream')).toHaveAttribute('title', /quotes every 0.5 s/)
  await expect(page.getByTestId('status-subscriptions')).toHaveText(/^Subs \d+\/[\d,]+$/)
  await expect(page.getByTestId('status-broker')).toHaveText(/^Broker \d+\/min ≤2\/s$/)
  await expect(page.getByTestId('status-broker')).toHaveAttribute(
    'title',
    /2\.0 a second, 4 at once\. Access token: valid; .*Token renews from: \d\d:\d\d:\d\d ET/,
  )
  // The status screen shows the neutral state, and the broker's own detail as it names it.
  await expect(page.getByTestId('broker-state')).toHaveText('ready')
  await expect(page.getByTestId('broker-detail')).toContainText('Access token')
  await expect(page.getByTestId('connection-lost')).toHaveCount(0)
  await expect(page.getByTestId('rates-source')).toHaveText('the flat rate, 4.00%')
  await expect(page.getByTestId('calendar-source')).toContainText('exchange-calendars')

  // UI-08 base: at 1440 by 900 the window does not scroll.
  const scrolls = await page.evaluate(() => {
    const root = document.documentElement
    return [root.scrollHeight > innerHeight, root.scrollWidth > innerWidth]
  })
  expect(scrolls).toEqual([false, false])

  // UI-09 base: an explanation opens above everything and inside the window.
  await page.getByRole('button', { name: 'What the status bar says' }).click()
  const box = page.getByText('Point at a part of the bar').locator('xpath=ancestor::*[@popover]')
  await expect(box).toBeVisible()
  const at = await box.boundingBox()
  expect(at).not.toBeNull()
  if (at) {
    expect(at.x).toBeGreaterThanOrEqual(0)
    expect(at.y).toBeGreaterThanOrEqual(0)
    expect(at.x + at.width).toBeLessThanOrEqual(1440)
    expect(at.y + at.height).toBeLessThanOrEqual(900)
  }
  await page.keyboard.press('Escape')
  await expect(box).toBeHidden()
  expect(errors).toEqual([])
})

test('an address of no screen is replaced, and a reload keeps the session and the screen', async ({
  page,
}) => {
  await logIn(page, '/#/nosuch')
  await expect(page).toHaveURL(/#\/status$/)
  await page.reload()
  await expect(page.getByRole('main', { name: 'Status' })).toBeVisible()
  await expect(page.getByLabel('Password')).toHaveCount(0)
})

test('a logout ends the session here and in the other page of the browser', async ({ page }) => {
  await logIn(page)
  const other = await page.context().newPage()
  await other.goto('/')
  await expect(other.getByRole('main', { name: 'Status' })).toBeVisible() // the same session
  await expect(other.getByTestId('status-connection')).toHaveText('Backend ok')

  await other.getByRole('button', { name: 'Log out' }).click()
  await expect(other.getByTestId('login-reason')).toHaveText('You have logged out.')
  // The first page is told by its connection, and says why.
  await expect(page.getByTestId('login-reason')).toHaveText(
    'Logged out: the login session has ended.',
  )
  await page.reload()
  await expect(page.getByLabel('Password')).toBeVisible()
})

test('the times follow the chosen zone, and the choice is kept in the browser', async ({
  page,
}) => {
  // UI-12: exchange time by default; local, UTC or a zone by its name. The fake market starts at
  // 10:00 New York, so its time of data is 10 hours something ET for the minutes of a test.
  await logIn(page)
  const time = page.getByTestId('data-time')
  await expect(time).toHaveText(/^10:\d\d ET$/)
  await expect(page.getByRole('columnheader', { name: 'Quote at (ET)' })).toBeVisible()

  await page.getByTestId('times').selectOption('UTC')
  await expect(time).toHaveText(/^15:\d\d UTC$/)
  await expect(page.getByRole('columnheader', { name: 'Quote at (UTC)' })).toBeVisible()
  await page.reload()
  await expect(time).toHaveText(/^15:\d\d UTC$/)

  await page.getByTestId('times').selectOption('zone')
  const zone = page.getByTestId('time-zone')
  await zone.fill('Mars/Base')
  await zone.press('Enter')
  await expect(zone).toHaveAttribute('aria-invalid', 'true')
  await expect(time).toHaveText(/UTC$/) // nothing changed
  await zone.fill('America/Chicago')
  await zone.press('Enter')
  await expect(time).toHaveText(/^09:\d\d CT$/)

  await page.getByTestId('times').selectOption('exchange')
  await expect(time).toHaveText(/^10:\d\d ET$/)
})

test('a logout that failed says so, and the page stays as it is', async ({ page }) => {
  // The review of 2026-11-28: "You have logged out" was said when the call had failed, while the
  // session and its cookie were still there.
  await logIn(page)
  await page.route('**/api/logout', (route) => route.abort())
  await page.getByRole('button', { name: 'Log out' }).click()
  await expect(page.getByTestId('logout-error')).toHaveText(
    'The logout failed: the backend does not answer. The session is still open.',
  )
  await expect(page.getByRole('main', { name: 'Status' })).toBeVisible()
  await expect(page.getByTestId('status-connection')).toHaveText('Backend ok')
  await expect(page.getByLabel('Password')).toHaveCount(0)

  await page.unroute('**/api/logout')
  await page.getByRole('button', { name: 'Log out' }).click()
  await expect(page.getByTestId('login-reason')).toHaveText('You have logged out.')
})

test('a page of another build than the backend serves loads the new one, once', async ({
  page,
}) => {
  // The review of 2026-11-28: a page of an older build was noticed only when the name of the
  // wire changed. The page asks for the document the backend serves now, each time its connection
  // opens, and compares the names of the built files with its own. Here the first answer names
  // other files, as after a new build; every later one is the backend's.
  let asked = 0
  await page.route(
    (url) => url.pathname === '/',
    async (route) => {
      if (route.request().resourceType() === 'document') return route.continue()
      asked += 1
      if (asked > 1) return route.continue()
      const response = await route.fetch()
      const body = (await response.text()).replaceAll('assets/index-', 'assets/index-newer-')
      await route.fulfill({ response, body })
    },
  )
  let loads = 0
  page.on('load', () => (loads += 1))
  await logIn(page)
  await expect.poll(() => loads).toBe(2)
  await expect(page.getByRole('main', { name: 'Status' })).toBeVisible() // the session stayed
  await expect(page.getByTestId('status-connection')).toHaveText('Backend ok')
  await expect.poll(() => asked).toBe(2) // the page that loaded asked too, and is of this build
  await page.waitForTimeout(1500)
  expect(loads).toBe(2)
})

test('the address carries the parameters of its screen, over the login too', async ({ page }) => {
  // The review of 2026-11-28: the address held the screen only. The status screen's list of
  // symbols is the first parameter; the address wins over the list kept in the browser.
  await logIn(page, '/#/status?symbols=AAPL,SPX')
  await expect(page).toHaveURL(/#\/status\?symbols=AAPL,SPX$/)
  await expect(quoteRow(page, 'AAPL')).toBeVisible()
  await expect(quoteRow(page, 'SPX')).toBeVisible()
  await expect(quoteRow(page, 'SPY')).toHaveCount(0)

  // A list that is chosen is written into the address, without a step in the history.
  const steps = await page.evaluate(() => history.length)
  await page.getByLabel('Symbols').fill('spy')
  await page.getByRole('button', { name: 'Show' }).click()
  await expect(page).toHaveURL(/#\/status\?symbols=SPY$/)
  await expect(quoteRow(page, 'SPY')).toBeVisible()
  await expect(quoteRow(page, 'AAPL')).toHaveCount(0)
  expect(await page.evaluate(() => history.length)).toBe(steps)
  await page.reload()
  await expect(quoteRow(page, 'SPY')).toBeVisible()
  await expect(quoteRow(page, 'AAPL')).toHaveCount(0)

  // An address that is typed or followed is taken while the page is open.
  await page.evaluate(() => (location.hash = '#/status?symbols=SPX'))
  await expect(quoteRow(page, 'SPX')).toBeVisible()
  await expect(quoteRow(page, 'SPY')).toHaveCount(0)
  await expect(page.getByLabel('Symbols')).toHaveValue('SPX')
})

test('a time zone chosen in one window shows in the other, without a reload', async ({ page }) => {
  // The review of 2026-11-28: a setting changed in one window reached the others on reload.
  await logIn(page)
  const other = await page.context().newPage()
  await other.goto('/')
  await expect(other.getByTestId('data-time')).toHaveText(/^10:\d\d ET$/)
  await page.getByTestId('times').selectOption('UTC')
  await expect(page.getByTestId('data-time')).toHaveText(/^15:\d\d UTC$/)
  await expect(other.getByTestId('data-time')).toHaveText(/^15:\d\d UTC$/)
  await expect(other.getByTestId('times')).toHaveValue('UTC')
  await expect(other.getByRole('columnheader', { name: 'Quote at (UTC)' })).toBeVisible()
})
