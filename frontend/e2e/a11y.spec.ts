import { AxeBuilder } from '@axe-core/playwright'
import type { Page } from '@playwright/test'
import { expect, fixedQuote, logIn, quoteRow, test } from './app.ts'
import { nearest45, serveMadeUp, staleOf, STRIKES, UNDERLYING } from './madeup.ts'

// The accessibility checks of plan 3.5, as the backtester viewer has them: WCAG 2 A and AA, with a
// contrast of 4.5:1 for text, in both themes, on every screen and state of the shell (decided
// 2026-11-27, owner, WP-0.8 review).

async function violations(page: Page): Promise<string[]> {
  const { violations } = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa']).analyze()
  return violations.map(
    (v) =>
      `${v.id} (${v.impact}): ${v.nodes
        .slice(0, 3)
        .map((n) => n.target.join(' '))
        .join(' | ')}`,
  )
}

for (const colorScheme of ['dark', 'light'] as const) {
  test.describe(`the ${colorScheme} theme`, () => {
    test.use({ colorScheme })

    test('the login screen, with an error', async ({ page }) => {
      await page.goto('/')
      await expect(page.getByLabel('Password')).toBeVisible()
      await page.getByLabel('Password').fill('not the password')
      await page.getByRole('button', { name: 'Log in' }).click()
      await expect(page.getByTestId('login-error')).toBeVisible()
      expect(await violations(page)).toEqual([])
    })

    test('the status screen, and the explanation of the status bar', async ({ page }) => {
      await logIn(page)
      await expect(quoteRow(page, 'SPY')).toHaveAttribute('data-state', 'live')
      await expect(page.getByTestId('rates-source')).toBeVisible()
      expect(await violations(page)).toEqual([])
      await page.getByRole('button', { name: 'What the status bar says' }).click()
      await expect(page.getByText('Point at a part of the bar')).toBeVisible()
      expect(await violations(page)).toEqual([])
    })

    test('the workbench: a chain, its explanation, its revealed columns', async ({ page }) => {
      await logIn(page, '/#/workbench?symbol=SPX', 'Workbench')
      const grid = page.getByTestId('chain-grid')
      await expect(page.getByTestId('money')).toBeVisible()
      await expect(
        grid
          .locator('[data-col="put.ask"]')
          .filter({ hasText: /^\d+\.\d\d$/ })
          .first(),
      ).toBeVisible()
      expect(await violations(page)).toEqual([])
      await page.getByRole('button', { name: 'About Option chain' }).click()
      await expect(page.getByText('At the money: the forward of the expiration')).toBeVisible()
      expect(await violations(page)).toEqual([])
      await page.keyboard.press('Escape')
      // Every revealed column, the list above the open expiration, and a cell with the focus.
      await page.getByRole('separator').focus()
      await page.keyboard.press('End')
      await expect(page.getByRole('columnheader', { name: 'put gamma' })).toBeVisible()
      await grid.evaluate((element) => (element.scrollTop = 300))
      await expect(page.getByTestId('expiration-SPXW:2026-12-18')).toBeInViewport()
      expect(await violations(page)).toEqual([])
      await page.keyboard.press('Shift+Tab')
      await page.keyboard.press('ArrowRight')
      await expect(page.locator('[data-col="strike"]:focus')).toBeVisible()
      expect(await violations(page)).toEqual([])
    })

    test('the workbench: a symbol that is not known', async ({ page }) => {
      await logIn(page, '/#/workbench?symbol=NOPE', 'Workbench')
      await expect(page.getByRole('status').filter({ hasText: /^NOPE: / })).toBeVisible()
      expect(await violations(page)).toEqual([])
    })

    test('the workbench: a made-up chain of real size, its marks and missing values', async ({
      page,
    }) => {
      // With the marks of part 2: stale sides and rows, the broker's Greeks, the notes.
      await serveMadeUp(page, { marks: true })
      await logIn(page, `/?wire=json#/workbench?symbol=${UNDERLYING}`, 'Workbench')
      const grid = page.getByTestId('chain-grid')
      await expect(page.getByTestId('money')).toBeVisible()
      await expect(
        grid
          .locator('[data-col="call.bid"]')
          .filter({ hasText: /^\d+\.\d\d$/ })
          .first(),
      ).toBeVisible()
      await expect(grid.locator('[data-stale="row"]').first()).toBeVisible()
      expect(await violations(page)).toEqual([])
      // The legs of a ticket: a sold bid on a stale side, a bought ask, their quantities, and
      // the control of one of them.
      // Rows well inside the view: a click scrolls nothing.
      const inView = await grid.evaluate((element) => {
        const view = element.getBoundingClientRect()
        return Array.from(element.querySelectorAll('[data-testid="strike-row"]'))
          .filter((row) => {
            const box = row.getBoundingClientRect()
            return box.top > view.top + 140 && box.bottom < view.bottom - 60
          })
          .map((row) => ({
            strike: Number(row.getAttribute('data-strike')),
            stale: row.getAttribute('data-stale'),
          }))
      })
      const stale = inView.find((row) => staleOf(STRIKES.indexOf(row.strike)) === 'call')?.strike
      const plain = inView.find((row) => row.stale === null && row.strike % 1 === 0)?.strike
      const sold = grid.locator(`[data-strike="${stale}"]`)
      await sold.locator('[data-col="call.bid"]').click()
      await expect(sold.locator('[data-col="call.bid"]')).toHaveClass(/sold/)
      const fresh = grid.locator(`[data-strike="${plain}"]`)
      await fresh.locator('[data-col="call.ask"]').click()
      await expect(fresh.locator('[data-col="call.ask"]')).toHaveClass(/bought/)
      expect(await violations(page)).toEqual([])
      await fresh.locator('[data-col="call.quantity"]').click()
      await expect(page.getByTestId('quantity-control')).toBeVisible()
      expect(await violations(page)).toEqual([])
      await page.keyboard.press('Escape')
      // The list: AM marks, roots, the broker's figures, an adjusted root further down.
      await grid.evaluate((element) => (element.scrollTop = 0))
      await expect(page.getByTestId('expiration-MADEUPO:2026-11-20')).toBeInViewport()
      expect(await violations(page)).toEqual([])
      await page.getByTestId('expiration-MADEUPW:2026-11-27').click()
      await expect(page.getByTestId('money').first()).toBeInViewport()
      await expect(page.getByTestId(`head-${nearest45().key}`)).toHaveCount(0)
      expect(await violations(page)).toEqual([])
    })

    test('the status screen while the connection is lost', async ({ page, control }) => {
      test.setTimeout(60_000)
      await logIn(page)
      await fixedQuote(page, control, 'SPY')
      await control.restart(4)
      await expect(quoteRow(page, 'SPY')).toHaveClass(/stale/)
      await expect(page.getByTestId('connection-lost')).toBeVisible()
      // Soft: the test waits for the backend to come back either way, for the next test.
      expect.soft(await violations(page)).toEqual([])
      await expect(page.getByTestId('connection-lost')).toHaveCount(0, { timeout: 30_000 })
    })
  })
}
