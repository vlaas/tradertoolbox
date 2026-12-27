import { AxeBuilder } from '@axe-core/playwright'
import type { Page } from '@playwright/test'
import { Api, expect, fixedQuote, type Leg, logIn, quoteRow, test } from './app.ts'
import { nearest45, serveMadeUp, staleOf, STRIKES, UNDERLYING } from './madeup.ts'

// The accessibility checks of plan 3.5, as the backtester viewer has them: WCAG 2 A and AA, with a
// contrast of 4.5:1 for text, in both themes, on every screen and state of the shell (decided
// 2026-11-27, owner, WP-0.8 review).

/** `within`: a part of the page alone, by its selector. */
async function violations(page: Page, within?: string): Promise<string[]> {
  const axe = new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa'])
  const { violations } = await (within === undefined ? axe : axe.include(within)).analyze()
  return violations.map(
    (v) =>
      `${v.id} (${v.impact}): ${v.nodes
        .slice(0, 3)
        .map((n) => n.target.join(' '))
        .join(' | ')}`,
  )
}

// A symbol keeps its working ticket (decided 2026-12-05), and the ticket panel shows it: what a
// test here makes is not left for the tests after it.
test.afterEach(async ({ page, baseURL }) => {
  await new Api(page, baseURL ?? '').clear().catch(() => {})
})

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
      await page.keyboard.press('Escape')
      // The menus of the top line (WP-1.7S, S1), and the field of a zone's name.
      await page.getByTestId('screens').click()
      await expect(page.getByTestId('screens-popup')).toBeVisible()
      expect(await violations(page)).toEqual([])
      await page.keyboard.press('Escape')
      await page.getByTestId('times').click()
      await page.getByRole('radio', { name: 'A zone…' }).check()
      await expect(page.getByTestId('time-zone')).toBeVisible()
      expect(await violations(page)).toEqual([])
      await page.keyboard.press('Escape')
      await page.getByTestId('account-menu').click()
      await expect(page.getByRole('menuitem', { name: 'Log out' })).toBeVisible()
      expect(await violations(page)).toEqual([])
      await page.keyboard.press('Escape')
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

    test('the workbench: the quote in the top line, live and not, in one row and in two', async ({
      page,
      control,
    }) => {
      test.setTimeout(60_000)
      await logIn(page, '/#/workbench?symbol=AAPL', 'Workbench')
      const quote = page.getByTestId('quote')
      for (const state of ['live', 'stale']) {
        if (state === 'stale') await control.dropStream(12)
        await expect(quote).toHaveAttribute('data-state', state)
        for (const width of [1440, 800]) {
          await page.setViewportSize({ width, height: 900 })
          expect(await violations(page, 'header.topbar')).toEqual([])
        }
      }
      // For the tests after it: the stream is there again.
      await expect(quote).toHaveAttribute('data-state', 'live', { timeout: 40_000 })
    })

    test('the workbench: a symbol that is not known', async ({ page }) => {
      await logIn(page, '/#/workbench?symbol=NOPE', 'Workbench')
      await expect(page.getByRole('status').filter({ hasText: /^NOPE: / })).toBeVisible()
      expect(await violations(page)).toEqual([])
    })

    test('the workbench: an unlinked window, and a symbol that was not opened', async ({
      page,
    }) => {
      await logIn(page, '/#/workbench?symbol=SPX&link=off', 'Workbench')
      await expect(page.getByTestId('money')).toBeVisible()
      await expect(page.getByTestId('link')).toHaveAttribute('aria-pressed', 'false')
      await page.getByLabel('Symbol').fill('NOPE')
      await page.keyboard.press('Enter')
      await expect(page.getByTestId('symbol-refused')).toBeVisible()
      await expect(page.getByTestId('symbol-refused').getByRole('alert')).toBeVisible()
      await expect(page.getByLabel('Symbol')).toHaveAccessibleDescription(/^NOPE was not opened: /)
      expect(await violations(page)).toEqual([])
    })

    // WP-1.8, part 4: the symbol box's pop-up, with the matches, with a list whose rows are muted,
    // not quoted or say why they have no data, and with no list. The lists are copies of the fake's.
    test("the workbench: the symbol box's pop-up, its matches and a list", async ({
      page,
      baseURL,
    }) => {
      await logIn(page, '/#/workbench?symbol=SPX', 'Workbench')
      const api = new Api(page, baseURL ?? '')
      await api.clearLists()
      const box = page.getByLabel('Symbol', { exact: true })
      const popup = page.getByTestId('symbol-popup')
      await expect(page.getByTestId('money')).toBeVisible()
      try {
        await box.click()
        await expect(page.getByTestId('no-watchlist')).toBeVisible()
        expect(await violations(page)).toEqual([])
        await page.keyboard.press('Escape')
        await box.fill('es')
        await expect(popup.getByRole('group', { name: 'Broker' })).toBeVisible()
        await page.keyboard.press('ArrowDown')
        expect(await violations(page)).toEqual([])
        await page.keyboard.press('Escape')
        await api.copyList('Core')
        await api.copyList('Odd lots')
        await box.click()
        await expect(popup.locator('[data-symbol="SPY"][data-state="live"]')).toBeVisible()
        await page.keyboard.press('ArrowDown')
        expect(await violations(page)).toEqual([])
        await page.getByTestId('watchlist').selectOption({ label: 'Odd lots (4)' })
        await expect(popup.locator('[data-symbol="BRK/B"] [data-col="said"]')).toBeVisible({
          timeout: 20_000,
        })
        expect(await violations(page)).toEqual([])
      } finally {
        await api.clearLists()
      }
    })

    // WP-1.8, part 5: the screen in its states. The lists are copies of the fake's.
    test('the watchlists: none, the rows, the matches, the questions and what is refused', async ({
      page,
      baseURL,
    }) => {
      test.setTimeout(60_000)
      await logIn(page, '/#/watchlists', 'Watchlists')
      const api = new Api(page, baseURL ?? '')
      await api.clearLists()
      try {
        await expect(page.getByTestId('no-list')).toBeVisible()
        expect(await violations(page)).toEqual([])
        await api.copyList('Core')
        await api.follow({ symbol: 'SPX' })
        const rows = page.getByTestId('list-rows')
        await expect(rows.locator('[data-symbol="SPX"][data-state="live"]')).toBeVisible()
        await rows.getByRole('listbox').focus()
        await page.keyboard.press('Home')
        expect(await violations(page)).toEqual([])
        await page.getByRole('button', { name: 'About the watchlist' }).click()
        await expect(page.getByText('A click on a symbol shows it in every window')).toBeVisible()
        expect(await violations(page)).toEqual([])
        await page.keyboard.press('Escape')
        // The matches: one that the list has, one that is not quoted, and the word of an Enter.
        await page.getByLabel('Add a symbol').fill('es')
        const matches = page.getByTestId('add-popup')
        await expect(matches.getByRole('group', { name: 'Broker' })).toBeVisible()
        await page.keyboard.press('Enter')
        await expect(page.getByTestId('add-said')).toBeVisible()
        await page.keyboard.press('ArrowDown')
        expect(await violations(page)).toEqual([])
        await page.keyboard.press('Escape')
        // The question of the deletion, a name that is taken, and the question of the copy.
        await page.getByTestId('list-delete').click()
        await expect(page.getByTestId('list-delete')).toHaveText('Delete “Core” (5)')
        expect(await violations(page)).toEqual([])
        await page.keyboard.press('Escape')
        await page.getByLabel('Name of a new watchlist').fill('Core')
        await page.keyboard.press('Enter')
        await expect(page.getByTestId('new-said').getByRole('alert')).toBeVisible()
        expect(await violations(page)).toEqual([])
        await page.keyboard.press('Escape')
        await page.getByTestId('copy').click()
        const copy = page.getByRole('dialog', { name: 'Copy a list from the broker' })
        await expect(copy.getByRole('list')).toBeVisible()
        expect(await violations(page)).toEqual([])
        await copy.getByRole('button', { name: /^Core / }).click()
        await expect(page.getByTestId('copy-question')).toBeVisible()
        expect(await violations(page)).toEqual([])
        await page.keyboard.press('Escape')
        // A symbol that is not opened, said at its row, and the line of what was not made.
        const odd = await api.copyList('Odd lots')
        await page.goto(`/#/watchlists?list=${odd}`)
        await rows.locator('[role="option"][data-symbol="BRK/B"]').click()
        await expect(page.getByTestId('row-said').getByRole('alert')).toBeVisible()
        expect(await violations(page)).toEqual([])
        await page.keyboard.press('Escape')
        await api.deleteList(odd)
        await expect(page.getByTestId('list-said')).toHaveText(/^“Odd lots” was deleted/)
        expect(await violations(page)).toEqual([])
      } finally {
        await api.clearLists()
      }
    })

    test('the watchlists: rows without figures, what a copy left out, and a refusal said on another screen', async ({
      page,
      baseURL,
    }) => {
      await logIn(page, '/#/watchlists', 'Watchlists')
      const api = new Api(page, baseURL ?? '')
      await api.clearLists()
      try {
        // New symbols that the broker does not know are read one after the other: the last ones wait.
        const at = Date.now().toString(36).slice(-4).toUpperCase()
        const unknown = Array.from({ length: 12 }, (_, i) => `A${at}${i}`)
        const list = await api.makeList(
          'Waits',
          ['SPY', ...unknown].map((symbol) => ({ symbol, kind: 'equity' })),
        )
        await page.goto(`/#/watchlists?list=${list.id}`)
        const last = page.locator(`[role="option"][data-symbol="${unknown[11]}"]`)
        await expect(last.locator('[data-col="waits"]')).toBeVisible()
        await page.getByTestId('list-rows').getByRole('listbox').focus()
        await page.keyboard.press('End')
        expect(await violations(page)).toEqual([])
        await page.route('**/api/watchlists/copy', async (route) => {
          const response = await route.fetch()
          const answer = (await response.json()) as { listed: number }
          await route.fulfill({
            response,
            json: { ...answer, listed: answer.listed + 1, left_out: ['A,B'] },
          })
        })
        await page.getByTestId('copy').click()
        const copy = page.getByRole('dialog', { name: 'Copy a list from the broker' })
        await copy.getByRole('button', { name: /^Core / }).click()
        await expect(page.getByTestId('copy-left-out')).toBeVisible()
        expect(await violations(page)).toEqual([])
        await page.keyboard.press('Escape')

        let go: () => void = () => {}
        const held = new Promise<void>((done) => (go = done))
        let asked = false
        await page.route(`**/api/watchlists/${list.id}`, async (route) => {
          asked = asked || route.request().method() === 'PUT'
          if (route.request().method() === 'PUT') await held
          await route.continue()
        })
        await page.locator(`[data-list="${list.id}"]`).click()
        await page.getByRole('button', { name: 'Remove SPY', exact: true }).click()
        await expect.poll(() => asked).toBe(true)
        await page.goto('/#/status')
        await api.editList(list.id, { entries: [{ symbol: 'SPY', kind: 'equity' }] })
        go()
        await expect(page.getByTestId('edit-said')).toBeVisible()
        expect(await violations(page)).toEqual([])
      } finally {
        await api.clearLists()
      }
    })

    test('the workbench: the word of an edit that was not made', async ({ page, baseURL }) => {
      await logIn(page)
      const api = new Api(page, baseURL ?? '')
      await api.clear()
      const call = (strike: number): Leg => ({
        quantity: 1,
        expiration: 'SPXW:2026-12-31',
        strike,
        right: 'call',
        held: false,
      })
      const one = await api.create('SPX', [call(6200)])
      const other = await api.create('SPX', [call(6250)])
      await api.select(one.id)
      await page.goto('/#/workbench?symbol=SPX')
      await expect(page.getByTestId('ticket-leg')).toHaveCount(1)
      let go: () => void = () => {}
      const gate = new Promise<void>((resolve) => (go = resolve))
      await page.route(/\/api\/tickets\/[^/]+$/, async (route) => {
        if (route.request().method() === 'PUT') await gate
        await route.continue()
      })
      const ask = page
        .getByTestId('chain-grid')
        .locator('[data-expiration="SPXW:2026-12-31"][data-strike="6050"] [data-col="call.ask"]')
      await ask.click()
      await ask.click()
      await api.select(other.id)
      await expect(page.getByTestId('ticket-leg')).toHaveAttribute('data-leg', /6250/)
      go()
      await expect(page.getByTestId('ticket-said')).toHaveText(
        /^Another ticket has taken the place/,
      )
      expect(await violations(page)).toEqual([])
      await api.clear()
    })

    test('the workbench: a made-up chain of real size, its marks and missing values', async ({
      page,
    }) => {
      // Seven analyses of axe: near the 30 s of a test on a busy machine (the review of
      // 2026-12-14), so it has the time that its neighbours have.
      test.setTimeout(90_000)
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
      // WP-1.6Z: a leg left out by the control, its mark in grey italics with its quantity and
      // the control pressed; then a leg at zero on the stale side. Grey must keep 4.5:1.
      await page
        .getByTestId('quantity-control')
        .getByRole('button', { name: /^Leave .* out/ })
        .click()
      const muted = fresh.locator('[data-col="call.quantity"]').getByTestId('quantity')
      await expect(muted).toHaveClass(/idle/)
      await expect(fresh.locator('[data-col="call.ask"]')).not.toHaveClass(/bought/)
      expect(await violations(page)).toEqual([])
      await page.keyboard.press('Escape')
      await sold.locator('[data-col="call.ask"]').click()
      await expect(sold.locator('[data-col="call.quantity"]')).toHaveText('0')
      await expect(sold.locator('[data-col="call.bid"]')).not.toHaveClass(/sold/)
      expect(await violations(page)).toEqual([])
      // The list: AM marks, roots, the broker's figures, an adjusted root further down.
      await grid.evaluate((element) => (element.scrollTop = 0))
      await expect(page.getByTestId('expiration-MADEUPO:2026-11-20')).toBeInViewport()
      expect(await violations(page)).toEqual([])
      await page.getByTestId('expiration-MADEUPW:2026-11-27').click()
      await expect(page.getByTestId('money').first()).toBeInViewport()
      await expect(page.getByTestId(`head-${nearest45().key}`)).toHaveCount(0)
      expect(await violations(page)).toEqual([])
    })

    test('the workbench: the ticket and the probabilities in their states', async ({
      page,
      baseURL,
      control,
    }) => {
      // WP-1.6: an iron condor in both models, the information boxes, the pop-ups, a word to
      // the user, the ticket after a drop of the stream, and the empty ticket.
      test.setTimeout(90_000)
      await logIn(page)
      const api = new Api(page, baseURL ?? '')
      await api.clear()
      try {
        const condor = await api.create('SPX', [
          { quantity: 1, expiration: 'SPXW:2026-12-31', strike: 5800, right: 'put', held: false },
          { quantity: -1, expiration: 'SPXW:2026-12-31', strike: 5900, right: 'put', held: false },
          { quantity: -1, expiration: 'SPXW:2026-12-31', strike: 6100, right: 'call', held: false },
          // A held leg at zero (WP-1.6Z) where the condor had its wing: its row grey and in
          // italics, its dashed line kept.
          {
            quantity: 0,
            expiration: 'SPXW:2026-12-31',
            strike: 6200,
            right: 'call',
            held: true,
            cost: 12,
          },
          // A fifth leg: the legs scroll. The area that scrolls holds the whole table since
          // WP-1.7S, S3; inside the table it was a fault of its own (`aria-required-children`;
          // plan, section 8, "From WP-1.6Z").
          { quantity: 1, expiration: 'SPXW:2026-12-31', strike: 6300, right: 'call', held: false },
        ])
        await api.select(condor.id)
        await page.goto('/#/workbench?symbol=SPX')
        const ticket = page.getByTestId('ticket')
        const numbers = page.getByTestId('probabilities')
        await expect(ticket.getByTestId('ticket-mid')).toHaveText(/^\d+\.\d\d$/)
        await expect(ticket.getByTestId('number-market_implied-POP')).toContainText('%')
        await expect(ticket.getByTestId('ticket-out-of-view')).toHaveText('▼ 1 more')
        await expect(ticket.getByRole('region', { name: 'Legs of the ticket' })).toHaveAttribute(
          'tabindex',
          '0',
        )
        await expect(page.getByTestId('money')).toBeVisible()
        expect(await violations(page)).toEqual([])

        await ticket.getByRole('button', { name: 'About Ticket' }).click()
        await expect(page.getByRole('region', { name: 'About Ticket' })).toBeVisible()
        expect(await violations(page)).toEqual([])
        await page.keyboard.press('Escape')
        await numbers.getByRole('button', { name: 'About Probabilities' }).click()
        await expect(page.getByRole('region', { name: 'About Probabilities' })).toBeVisible()
        expect(await violations(page)).toEqual([])
        await page.keyboard.press('Escape')

        await page.getByTestId('model-tastytrade_replica').click()
        await expect(ticket.getByTestId('number-tastytrade_replica-POP')).toBeVisible()
        expect(await violations(page)).toEqual([])
        await page.getByTestId('model-market_implied').click()

        await ticket.getByRole('button', { name: 'Save' }).click()
        await expect(ticket.getByRole('button', { name: 'Save', exact: true })).toHaveClass(/saved/)
        await ticket.getByRole('button', { name: 'Tickets', exact: true }).click()
        await expect(page.getByRole('dialog', { name: 'Tickets of SPX' })).toContainText(
          '4 legs, 1 not counted',
        )
        expect(await violations(page)).toEqual([])
        await page.keyboard.press('Escape')
        await ticket.getByRole('button', { name: '+H: held positions' }).click()
        await expect(page.getByRole('dialog', { name: 'Held positions' })).toBeVisible()
        expect(await violations(page)).toEqual([])
        await page.keyboard.press('Escape')
        await ticket.getByTestId('ticket-quantity').first().click()
        const quantity = page.getByTestId('ticket-quantity-control')
        await expect(quantity).toBeVisible()
        expect(await violations(page)).toEqual([])
        // WP-1.6Z: the first leg left out (the control pressed, its row grey with its
        // quantity), the second stepped to zero, beside the held one at zero. They stay through
        // the states below: an entered limit, and the stale tint after a drop of the stream.
        await quantity.getByRole('button', { name: /^Leave .* out/ }).click()
        await expect(ticket.getByTestId('ticket-leg').first()).toHaveClass(/idle/)
        expect(await violations(page)).toEqual([])
        await page.keyboard.press('Escape')
        await ticket.getByTestId('ticket-quantity').nth(1).click()
        await quantity.getByRole('button', { name: /^One more/ }).click()
        await expect(ticket.getByTestId('ticket-leg').nth(1)).toHaveClass(/idle/)
        expect(await violations(page)).toEqual([])
        await page.keyboard.press('Escape')
        await expect(ticket.locator('.row.idle')).toHaveCount(3)
        expect(await violations(page)).toEqual([])

        // A word to the user, and an entered limit.
        await ticket.getByTestId('limit').fill('abc')
        await ticket.getByTestId('limit').press('Enter')
        await expect(ticket.getByTestId('ticket-said')).toBeVisible()
        await ticket.getByTestId('limit').fill('1.05')
        await ticket.getByTestId('limit').press('Enter')
        await expect(ticket.locator('.field.entered')).toHaveCount(1)
        expect(await violations(page)).toEqual([])

        // Not live: the whole ticket muted, the probabilities too, and the chain's state in the
        // top line.
        await control.dropStream(2)
        await expect(ticket.getByTestId('ticket-state')).toHaveText('Not live: no stream')
        await expect(page.getByTestId('chain-state')).toHaveText('no stream')
        expect(await violations(page)).toEqual([])
        await expect(ticket.getByTestId('ticket-state')).toHaveCount(0, { timeout: 30_000 })

        await ticket.getByRole('button', { name: 'Clear' }).click()
        await expect(ticket).toContainText('No legs yet')
        expect(await violations(page)).toEqual([])
      } finally {
        await api.clear()
      }
    })

    test('the workbench: the question of Save, a refused quantity, a limit without an order', async ({
      page,
      baseURL,
    }) => {
      // WP-1.7R, part 3b.
      test.setTimeout(60_000)
      await logIn(page)
      const api = new Api(page, baseURL ?? '')
      await api.clear()
      const ticket = page.getByTestId('ticket')
      const shares = await api.create('SPY', [{ quantity: 100, held: false }])
      await page.goto('/#/workbench?symbol=SPY')
      await expect(ticket.getByTestId('ticket-mid')).toHaveText(/\d/)
      await expect(page.getByTestId('no-numbers')).toBeVisible()
      await ticket.getByRole('button', { name: 'Save', exact: true }).click()
      await expect.poll(async () => (await api.saved('SPY')).length).toBe(1)
      await ticket.getByTestId('ticket-quantity').click()
      const control = page.getByTestId('ticket-quantity-control')
      const field = control.getByLabel('Quantity', { exact: true })
      await field.fill('12.5')
      await field.press('Enter')
      await expect(control.getByRole('alert')).toBeVisible()
      expect(await violations(page)).toEqual([])
      await field.fill('300')
      await field.press('Enter')
      await expect(ticket.getByTestId('ticket-quantity')).toHaveText('+300')
      await page.keyboard.press('Escape')
      await ticket.getByRole('button', { name: 'Save', exact: true }).click()
      await expect(page.getByTestId('save-question')).toBeVisible()
      expect(await violations(page)).toEqual([])
      await page.keyboard.press('Escape')
      await api.replace(await api.ticket(shares.id), [{ quantity: 300, held: true, cost: 590 }])
      await expect(ticket.getByTestId('limit')).toBeDisabled()
      expect(await violations(page)).toEqual([])
      await api.clear()
    })

    test('the workbench: the payoff graph, its pointer and its pop-ups', async ({
      page,
      baseURL,
    }) => {
      // WP-1.7: a calendar, so that the shifts per expiration open; the pointer by the keys with
      // its window, then the window pinned by a click with its close (WP-1.7S, S4), the
      // information box, the pop-up of the shifts.
      test.setTimeout(60_000)
      await logIn(page)
      const api = new Api(page, baseURL ?? '')
      await api.clear()
      // Without a ticket: the panel's state in its badge over the plot (WP-1.7S, S2).
      await page.goto('/#/workbench?symbol=SPY')
      await expect(page.getByTestId('payoff-state')).toHaveText(/^No ticket/)
      expect(await violations(page)).toEqual([])
      const calendar = await api.create(
        'SPX',
        [
          { quantity: -1, expiration: 'SPXW:2026-12-18', strike: 6000, right: 'call', held: false },
          { quantity: 1, expiration: 'SPXW:2026-12-31', strike: 6000, right: 'call', held: false },
        ],
        { limit: -40 },
      )
      await api.select(calendar.id)
      await page.goto('/#/workbench?symbol=SPX')
      const payoff = page.getByTestId('payoff')
      await expect(page.getByTestId('payoff-graph')).toHaveAttribute('data-revision', '1')
      expect(await violations(page)).toEqual([])

      await page.getByTestId('payoff-plot').focus()
      await page.keyboard.press('ArrowRight')
      const pointerWindow = page.getByTestId('payoff-window')
      await expect(pointerWindow).toBeVisible()
      await expect(page.getByTestId('payoff-window-price')).toHaveText(/^SPX /)
      // The slider keeps its value text.
      await expect(page.getByTestId('payoff-plot')).toHaveAttribute('aria-valuetext', /^SPX /)
      expect(await violations(page)).toEqual([])
      await page.getByTestId('payoff-plot').click()
      await expect(pointerWindow).toHaveAttribute('data-pinned', 'true')
      await expect(page.getByTestId('payoff-window-close')).toBeVisible()
      expect(await violations(page)).toEqual([])
      await page.keyboard.press('Escape')
      await expect(pointerWindow).toBeHidden()

      await payoff.getByRole('button', { name: 'About Payoff' }).click()
      await expect(page.getByRole('region', { name: 'About Payoff' })).toBeVisible()
      expect(await violations(page)).toEqual([])
      await page.keyboard.press('Escape')

      await page.getByTestId('payoff-shifts').click()
      await expect(page.getByRole('dialog', { name: 'IV shift per expiration' })).toBeVisible()
      expect(await violations(page)).toEqual([])
      await page.keyboard.press('Escape')
    })

    test('the workbench: the payoff table overflowing, and the payoff maximised', async ({
      page,
      baseURL,
    }) => {
      // WP-1.7, part B: the Table view with more rows than its region shows (the scroll around the
      // table, a stop of the Tab key), its tints and its legend line; then maximised, with the
      // ticket's figures and the switch of the models above it, and the pinned window inside the
      // plot.
      test.setTimeout(60_000)
      await logIn(page)
      const api = new Api(page, baseURL ?? '')
      await api.clear()
      const condor = await api.create(
        'SPX',
        [
          { quantity: 1, expiration: 'SPXW:2026-12-31', strike: 5800, right: 'put', held: false },
          { quantity: -1, expiration: 'SPXW:2026-12-31', strike: 5900, right: 'put', held: false },
          { quantity: -1, expiration: 'SPXW:2026-12-31', strike: 6100, right: 'call', held: false },
          { quantity: 1, expiration: 'SPXW:2026-12-31', strike: 6200, right: 'call', held: false },
        ],
        { limit: 30 },
      )
      await api.select(condor.id)
      await page.goto('/#/workbench?symbol=SPX')
      await expect(page.getByTestId('payoff-graph')).toHaveAttribute('data-revision', '1')
      await page.getByTestId('payoff-view-table').click()
      const region = page.getByTestId('payoff-table')
      await expect(page.getByTestId('payoff-row').first()).toBeVisible()
      expect(await region.evaluate((e) => e.scrollHeight > e.clientHeight)).toBe(true)
      await expect(region).toHaveAttribute('tabindex', '0')
      expect(await violations(page)).toEqual([])

      await page.getByTestId('payoff-maximise').click()
      await expect(page.getByTestId('payoff-strip')).toBeVisible()
      await expect.poll(() => page.getByTestId('payoff-row').count()).toBeGreaterThan(37)
      expect(await violations(page)).toEqual([])
      await page.getByTestId('payoff-view-graph').click()
      const plot = page.getByTestId('payoff-plot')
      const box = (await plot.boundingBox())!
      await page.mouse.move(box.x + box.width * 0.3, box.y + box.height / 2)
      await plot.click()
      const pointerWindow = page.getByTestId('payoff-window')
      await expect(pointerWindow).toHaveAttribute('data-pinned', 'true')
      await expect(pointerWindow).toHaveAttribute('data-side', 'inside')
      expect(await violations(page)).toEqual([])
    })

    test('the workbench: the panels collapsed and opened again', async ({ page, baseURL }) => {
      // WP-1.7S, S5 changed (2026-12-13): at 1024 by 600 the probabilities stand under the ticket,
      // so all three panels collapse.
      await page.setViewportSize({ width: 1024, height: 600 })
      await logIn(page)
      await new Api(page, baseURL ?? '').clear()
      await page.goto('/#/workbench?symbol=SPY')
      await expect(page.getByTestId('payoff-state')).toHaveText(/^No ticket/)
      const buttons = page
        .getByRole('region', { name: 'Ticket, probabilities and payoff' })
        .getByTestId('collapse')
      await expect(buttons).toHaveCount(3)
      for (let i = 0; i < 3; i++) await buttons.nth(i).click()
      await expect(page.getByRole('button', { name: 'Expand the payoff' })).toBeVisible()
      expect(await violations(page)).toEqual([])
      for (let i = 0; i < 3; i++) await buttons.nth(i).click()
      await expect(page.getByRole('button', { name: 'Collapse the payoff' })).toBeVisible()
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
