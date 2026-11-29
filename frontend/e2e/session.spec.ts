import { expect, logIn, test } from './app.ts'

// The end of a session that nobody uses (SEC-01; decided 2026-11-29, WP-1.3R part 3). A session
// ends 48 hours after its last use, and a use is a touch of a page by the person, which the page
// reports. What a page does by itself is none. The control of this engine's backend moves the
// clock of the login (backend/tools/e2e_backend.py); the market's time stays.

const session = (url: string) => new URL(url).pathname === '/api/session/use'

test('a page that nobody touches is logged out after 48 hours, though it reconnects by itself', async ({
  page,
  control,
}) => {
  // The review of 2026-11-28, and what part 3 found beside it: every request was a use, and so was
  // the opening of the WebSocket. A page that opened its connection again, as after a restart of
  // the backend or when a laptop wakes, stayed logged in with nobody there.
  test.setTimeout(90_000)
  const reports: string[] = []
  page.on('request', (request) => {
    if (session(request.url())) reports.push(request.method())
  })
  await logIn(page)
  await expect(page.getByTestId('connections-opened')).toHaveText('1')

  await control.age(47)
  await control.restart(0) // the page opens its connection again and subscribes again
  await expect(page.getByTestId('connections-opened')).toHaveText('2', { timeout: 30_000 })
  await expect(page.getByTestId('status-connection')).toHaveText('Backend ok')

  await control.age(2) // 49 hours after the login, the last touch
  await control.restart(0)
  await expect(page.getByTestId('login-reason')).toHaveText(
    'Logged out: the backend has no session for this browser.',
    { timeout: 30_000 },
  )
  expect(reports).toEqual([]) // the page reported nothing: typing the password is no use
})

test('a page that the person touches stays logged in, and reports it once a minute', async ({
  page,
  control,
}) => {
  test.setTimeout(90_000)
  const reports: number[] = []
  page.on('response', (response) => {
    if (session(response.url())) reports.push(response.status())
  })
  await logIn(page)
  await control.age(47)
  const reported = page.waitForResponse((response) => session(response.url()))
  await page.keyboard.press('Shift') // a touch that does nothing else
  expect((await reported).status()).toBe(200)
  await page.keyboard.press('Shift')
  await page.getByText('Self-3-Trader', { exact: true }).click()

  await control.age(2) // 49 hours after the login, 2 after the touch
  await control.restart(0)
  await expect(page.getByTestId('connections-opened')).toHaveText('2', { timeout: 30_000 })
  await expect(page.getByTestId('status-connection')).toHaveText('Backend ok')
  await expect(page.getByLabel('Password')).toHaveCount(0)
  expect(reports).toEqual([200]) // three touches in a minute, one report
})
