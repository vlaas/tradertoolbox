import type { Locator, Page, Route } from '@playwright/test'
import { tableFromIPC } from 'apache-arrow'
import { expect, logIn, test } from './app.ts'
import { EXPIRATIONS, nearest45, serveMadeUp, STRIKES, UNDERLYING } from './madeup.ts'

// The option chain of the workbench (WP-1.5 part 1; WB-01 to WB-03, UI-08, UI-09): on the fake
// broker's SPX, which has 43 expirations of 337 strikes at the suite's date, and on a made-up
// chain of 60 expirations of 735 strikes with the widest values (`madeup.ts`).
//
// The values of the fake broker move every second, so a test here never compares a price with
// a number. What a streaming value means on the screen (stale, the source of the Greeks, a lost
// connection) is in `marks.spec.ts`, and the clicks are in `clicks.spec.ts` (part 2).

/** The expiration of SPX nearest 45 days at the suite's date, 2026-11-20: 41 days. */
const FIRST = 'SPXW:2026-12-31'
const SPX_EXPIRATIONS = 43
const SPX_STRIKES = 337
/** px: a strike row, the head of an open expiration, the titles of the list
 * (`lib/chain/layout.ts`). */
const STRIKE_ROW = 27
const HEAD = 54
const LIST_TITLES = 26

const grid = (page: Page): Locator => page.getByTestId('chain-grid')
const head = (page: Page, key: string): Locator => page.getByTestId(`head-${key}`)
const listRow = (page: Page, key: string): Locator => page.getByTestId(`expiration-${key}`)
const money = (page: Page, key: string): Locator =>
  page.locator(`[data-expiration="${key}"] [data-testid="money"]`)

async function openWorkbench(page: Page, symbol: string, wire = ''): Promise<void> {
  await logIn(page, `/${wire}#/workbench?symbol=${symbol}`, 'Workbench')
}

/** The workbench of SPX, with its first expiration open at the money and quoted. */
async function openSpx(page: Page, wire = ''): Promise<void> {
  await openWorkbench(page, 'SPX', wire)
  await expect(money(page, FIRST)).toBeVisible()
  await expect(
    grid(page)
      .locator('[data-col="call.bid"]')
      .filter({ hasText: /^\d+\.\d\d$/ })
      .first(),
  ).toBeVisible()
}

/** The strikes of the rows of an expiration that are in view below its head. */
function strikesInView(page: Page, key: string): Promise<number[]> {
  return page.evaluate((key) => {
    const view = document.querySelector('[data-testid="chain-grid"]')?.getBoundingClientRect()
    const top = document.querySelector(`[data-testid="head-${key}"]`)?.getBoundingClientRect()
    if (!view || !top) return []
    const strikes: number[] = []
    for (const row of Array.from(document.querySelectorAll(`[data-expiration="${key}"]`))) {
      const box = row.getBoundingClientRect()
      if (box.bottom > top.bottom + 0.5 && box.top < view.bottom - 0.5) {
        strikes.push(Number(row.getAttribute('data-strike')))
      }
    }
    return strikes.sort((a, b) => a - b)
  }, key)
}

/** The cells and titles in view whose text does not fit them, and the marks of the money that
 * leave their row. */
function clipped(page: Page): Promise<string[]> {
  return page.evaluate(() => {
    const found = new Set<string>()
    const root = document.querySelector('[data-testid="chain-grid"]')
    if (!root) return ['no grid']
    const view = root.getBoundingClientRect()
    const inView = (box: DOMRect) =>
      box.bottom > view.top && box.top < view.bottom && box.width > 0 && box.height > 0
    const cells = '[role="gridcell"], [role="rowheader"], [role="columnheader"]'
    for (const cell of Array.from(root.querySelectorAll(cells))) {
      const box = cell.getBoundingClientRect()
      if (!inView(box)) continue
      const range = document.createRange()
      range.selectNodeContents(cell)
      const text = range.getBoundingClientRect()
      if (text.width === 0) continue
      if (text.left < box.left - 0.5 || text.right > box.right + 0.5) {
        found.add(`${cell.getAttribute('data-col') ?? 'list'}: ${cell.textContent?.trim()}`)
      }
    }
    for (const mark of Array.from(root.querySelectorAll('[data-testid="money"]'))) {
      const box = mark.getBoundingClientRect()
      const row = mark.parentElement?.getBoundingClientRect()
      if (inView(box) && row && (box.left < row.left || box.right > row.right)) {
        found.add(`money: ${mark.textContent?.trim()}`)
      }
    }
    return [...found]
  })
}

function pageScrolls(page: Page): Promise<boolean[]> {
  return page.evaluate(() => {
    const root = document.documentElement
    return [root.scrollHeight > innerHeight, root.scrollWidth > innerWidth]
  })
}

/** The top line (WP-1.7S, S1): its height, and what of it stands outside it. */
function topLine(page: Page): Promise<{ height: number; outside: string[] }> {
  return page.evaluate(() => {
    const bar = document.querySelector('header.topbar')
    if (!bar) return { height: 0, outside: ['no top line'] }
    const box = bar.getBoundingClientRect()
    const outside: string[] = []
    for (const element of Array.from(bar.querySelectorAll('*'))) {
      const at = element.getBoundingClientRect()
      if (at.width === 0 || at.height === 0) continue
      if (at.left < box.left - 0.5 || at.right > box.right + 0.5 || at.bottom > box.bottom + 0.5) {
        outside.push(element.textContent?.trim() || element.tagName)
      }
    }
    if (bar.scrollWidth > bar.clientWidth) outside.push('the line scrolls')
    return { height: box.height, outside }
  })
}

/** The messages of the connection in its JSON form, as the page sent and got them. */
function frames(page: Page): { sent: string[]; got: string[] } {
  const seen = { sent: [] as string[], got: [] as string[] }
  page.on('websocket', (ws) => {
    ws.on('framesent', (frame) => seen.sent.push(String(frame.payload)))
    ws.on('framereceived', (frame) => seen.got.push(String(frame.payload)))
  })
  return seen
}

test('the chain opens at the expiration nearest 45 days, with the money in view', async ({
  page,
  errors,
}) => {
  await openSpx(page)
  await expect(head(page, FIRST).getByRole('row').first()).toHaveAttribute('aria-expanded', 'true')
  await expect(head(page, FIRST)).toContainText('41 d')
  await expect(head(page, FIRST)).toContainText('SPXW')
  await expect(money(page, FIRST)).toHaveText(/^(Fwd|Spot) \d+\.\d\d$/)
  // The line lies between two rows, inside the view of the grid and below the head.
  const [mark, view, top] = await Promise.all([
    money(page, FIRST).boundingBox(),
    grid(page).boundingBox(),
    head(page, FIRST).boundingBox(),
  ])
  if (!mark || !view || !top) throw new Error('not laid out')
  expect(mark.y).toBeGreaterThan(top.y + top.height)
  expect(mark.y + mark.height).toBeLessThan(view.y + view.height)
  // The address says what the window shows (UI-01), and the window does not scroll (UI-08).
  await expect(page).toHaveURL(/symbol=SPX&open=SPXW%3A2026-12-31$/)
  expect(await pageScrolls(page)).toEqual([false, false])
  // The symbol box and the last price stand in the top line, the kind in its title (WP-1.7S, S1;
  // WP-1.8Q).
  const banner = page.getByRole('banner')
  await expect(banner.getByLabel('Symbol')).toHaveValue('SPX')
  await expect(banner.getByTestId('last')).toContainText(/^Last [\d,]+\.\d\d/)
  await expect(banner.getByTestId('last')).toHaveAttribute(
    'title',
    /^Last trade of SPX, an index\. /,
  )
  expect(await topLine(page)).toEqual({ height: 38, outside: [] })
  // Every item of the list is counted, though few are in the page: 43 rows, 337 strikes, titles.
  await expect(grid(page)).toHaveAttribute(
    'aria-rowcount',
    String(SPX_EXPIRATIONS + SPX_STRIKES + 1),
  )
  expect(await grid(page).getByTestId('strike-row').count()).toBeLessThan(80)
  expect(errors).toEqual([])
})

test('the titles and the head of the open expiration stay while its strikes scroll', async ({
  page,
}) => {
  // The head leaves with the last strike only where the rest of the list is longer than the
  // view: the 26 expirations after the first open one take 780 px, and since the top line took
  // the symbol bar and the chain's header (WP-1.7S, S1) the view is 797 px at 1440 by 900.
  await page.setViewportSize({ width: 1440, height: 800 })
  await openSpx(page)
  const titles = grid(page).getByRole('columnheader', { name: 'Expiration' })
  const before = await head(page, FIRST).boundingBox()
  const view = await grid(page).boundingBox()
  if (!before || !view) throw new Error('not laid out')
  // The head sits right under the titles of the list.
  expect(before.y).toBeCloseTo(view.y + 26, 0)
  const first = (await strikesInView(page, FIRST))[0]
  await grid(page).hover()
  await page.mouse.wheel(0, 1200)
  await expect.poll(async () => (await strikesInView(page, FIRST))[0]).toBeGreaterThan(first)
  expect((await head(page, FIRST).boundingBox())?.y).toBeCloseTo(before.y, 0)
  await expect(titles).toBeInViewport()
  await expect(head(page, FIRST).getByRole('columnheader', { name: 'strike' })).toBeInViewport()

  // At the top of the list the head is where the list has it, below the rows before it.
  await grid(page).evaluate((element) => (element.scrollTop = 0))
  await expect(listRow(page, 'SPX:2026-11-20')).toBeInViewport()
  await expect
    .poll(async () => (await head(page, FIRST).boundingBox())?.y)
    .toBeGreaterThan(before.y + 100)
  // Past its last strike the head has left, and the list goes on.
  await grid(page).evaluate((element) => (element.scrollTop = element.scrollHeight))
  await expect(page.getByTestId(/^expiration-SPX:2028/).last()).toBeInViewport()
  await expect(head(page, FIRST)).not.toBeInViewport()
  await expect(titles).toBeInViewport()
})

test('several expirations are open at once, each at its money, and the address keeps them', async ({
  page,
}) => {
  await openSpx(page)
  const second = 'SPX:2026-12-18'
  await grid(page).evaluate((element) => (element.scrollTop = 0))
  // An AM-settled expiration says so, and a PM-settled one says nothing.
  await expect(listRow(page, second)).toContainText('AM')
  await expect(listRow(page, 'SPXW:2026-12-18')).not.toContainText('AM')
  await listRow(page, second).click()
  await expect(head(page, second).getByRole('row').first()).toHaveAttribute('aria-expanded', 'true')
  await expect(money(page, second)).toBeInViewport()
  await expect(page).toHaveURL(/open=SPX%3A2026-12-18,SPXW%3A2026-12-31$/)
  await expect(grid(page)).toHaveAttribute(
    'aria-rowcount',
    String(SPX_EXPIRATIONS + 2 * SPX_STRIKES + 1),
  )

  // A window opened from the address shows the same again.
  await page.reload()
  await expect(money(page, FIRST)).toBeVisible()
  await expect(page).toHaveURL(/open=SPX%3A2026-12-18,SPXW%3A2026-12-31$/)
  await grid(page).evaluate((element) => (element.scrollTop = 0))
  await expect(head(page, second)).toBeInViewport()

  // Closed from its head while scrolled into its strikes: its row stays where the head was.
  await grid(page).hover()
  await page.mouse.wheel(0, 2000)
  await expect(head(page, second)).toBeInViewport()
  await head(page, second).getByRole('row').first().click()
  await expect(listRow(page, second)).toHaveAttribute('aria-expanded', 'false')
  await expect(listRow(page, second)).toBeInViewport()
  await expect(page).toHaveURL(/open=SPXW%3A2026-12-31$/)
})

test('the divider reveals open interest, volume, theta and gamma, in that order', async ({
  page,
}) => {
  const seen = frames(page)
  await openSpx(page, '?wire=json')
  const columns = () =>
    grid(page)
      .getByTestId('strike-row')
      .first()
      .locator('[data-col]')
      .evaluateAll((cells) => cells.map((cell) => cell.getAttribute('data-col')))
  const middle = [
    'call.delta',
    'call.bid',
    'call.ask',
    'call.quantity',
    'strike',
    'iv',
    'put.quantity',
    'put.bid',
    'put.ask',
    'put.delta',
  ]
  expect(await columns()).toEqual(middle)
  const divider = page.getByRole('separator', { name: 'Width of the option chain' })
  const revealed = ['openInterest', 'volume', 'theta', 'gamma']
  for (let n = 1; n <= revealed.length; n++) {
    await divider.focus()
    await page.keyboard.press('ArrowRight')
    const shown = revealed.slice(0, n)
    await expect
      .poll(columns)
      .toEqual([
        ...[...shown].reverse().map((name) => `call.${name}`),
        ...middle,
        ...shown.map((name) => `put.${name}`),
      ])
    expect(await clipped(page)).toEqual([])
  }
  await expect(head(page, FIRST).getByRole('columnheader', { name: 'call gamma' })).toBeVisible()
  // The columns of open interest and volume are shown: the page says so, and their values come.
  await expect
    .poll(() => seen.sent.filter((text) => text.includes('"change"')).at(-1))
    .toContain('"extras":true')
  await expect(
    grid(page)
      .locator('[data-col="put.openInterest"]')
      .filter({ hasText: /^[\d,]+$/ })
      .first(),
  ).toBeVisible()
  expect(await pageScrolls(page)).toEqual([false, false])

  // The width is the person's choice: a window opened anew has it.
  await page.reload()
  await expect(money(page, FIRST)).toBeVisible()
  expect(await columns()).toHaveLength(middle.length + 2 * revealed.length)
  // A double click puts the divider back, and Home and End take it to its ends.
  await divider.dblclick()
  await expect.poll(columns).toEqual(middle)
  await divider.focus()
  await page.keyboard.press('End')
  await expect.poll(columns).toHaveLength(middle.length + 2 * revealed.length)
  await page.keyboard.press('Home')
  await expect.poll(columns).toEqual(middle)
  await expect
    .poll(() => seen.sent.filter((text) => text.includes('"change"')).at(-1))
    .not.toContain('"extras"')
})

test('a scroll states the rows in view, and their values come without a snapshot', async ({
  page,
}) => {
  const seen = frames(page)
  await openSpx(page, '?wire=json')
  const sent = (what: string) =>
    seen.sent.filter((text) => text.includes('"chain"') && text.includes(`"${what}"`))
  const stated = () => {
    const last = sent('change').at(-1)
    return last === undefined ? null : JSON.parse(last).change.chain
  }
  // The subscription asked for the underlying alone; what is in view came as a change of it.
  expect(sent('subscribe').map((text) => JSON.parse(text).subscribe.chain)).toEqual([
    { underlying: 'SPX' },
  ])
  // The rows in view and a margin of one view each way, which is the backend's setting
  // (`[chain] margin_views`, 1 by default): the rows under the head are within it.
  const answer = await page.request.get(
    `/api/chain?underlying=SPX&expiration=${encodeURIComponent(FIRST)}`,
  )
  const strikes = [
    ...(tableFromIPC(await answer.body())
      .getChild('strike')
      ?.toArray() ?? []),
  ]
  const window = async () => {
    const view = await strikesInView(page, FIRST)
    // In rows: where the view starts among the strikes of the open expiration, and its height.
    const { top, rows } = await grid(page).evaluate(
      (element, [row, head, titles]) => {
        const group = element.querySelector<HTMLElement>('.group')
        if (group === null) throw new Error('no open expiration in the page')
        return {
          top: (element.scrollTop - group.offsetTop - head) / row,
          rows: (element.clientHeight - titles) / row,
        }
      },
      [STRIKE_ROW, HEAD, LIST_TITLES],
    )
    // From a view above the top of the view to a view below its bottom, in whole rows.
    const low = strikes[Math.max(0, Math.floor(top - rows))]
    const high = strikes[Math.min(strikes.length, Math.ceil(top + 2 * rows)) - 1]
    expect(low).toBeLessThan(view[0])
    expect(high).toBeGreaterThan(view.at(-1) ?? 0)
    return { view, asked: [{ expiration: FIRST, low, high }] }
  }
  const before = await window()
  await expect.poll(stated).toEqual({
    underlying: 'SPX',
    window: before.asked,
    listed: [FIRST],
  })
  const inView = before.view

  const received = seen.got.length
  await grid(page).hover()
  await page.mouse.wheel(0, 1500)
  await expect.poll(async () => (await strikesInView(page, FIRST))[0]).toBeGreaterThan(inView[0])
  const after_ = await window()
  const now = after_.view
  await expect.poll(() => stated()?.window).toEqual(after_.asked)
  // The rows that came into view fill, and no snapshot was needed for it.
  await expect(grid(page).locator(`[data-strike="${now.at(-1)}"] [data-col="put.ask"]`)).toHaveText(
    /^\d+\.\d\d$/,
  )
  // The messages of the chain: the status names the chain's consumer too (WP-1.5, part 2).
  const after = seen.got.slice(received).filter((text) => JSON.parse(text).chain !== undefined)
  expect(after.some((text) => text.includes('"rows"'))).toBe(true)
  expect(after.filter((text) => text.includes('"snapshot"'))).toEqual([])
  expect(sent('subscribe')).toHaveLength(1)
  // The chain's subscription is the one that was changed: every change names its number.
  const id = JSON.parse(sent('subscribe')[0]).subscribe.id
  expect(new Set(sent('change').map((text) => JSON.parse(text).change.id))).toEqual(new Set([id]))
})

test('the workbench builds its own screen and no other', async ({ page }) => {
  const seen = frames(page)
  const asked: string[] = []
  page.on('request', (request) => {
    const { pathname, search } = new URL(request.url())
    asked.push(pathname + search)
  })
  await openSpx(page, '?wire=json')
  // The Status screen asks the health and the features and subscribes its quote list. The one
  // subscription of quotes here is the top line's, of the window's symbol alone (WP-1.8Q).
  await expect(page.getByTestId('quote')).toHaveAttribute('data-state', 'live')
  expect(asked.filter((path) => /\/api\/(health|features)/.test(path))).toEqual([])
  const quotes = seen.sent.filter((text) => text.includes('"quotes"'))
  expect(quotes.map((text) => JSON.parse(text).subscribe.quotes)).toEqual([{ symbol: ['SPX'] }])
  expect(asked.filter((path) => path.startsWith('/api/chain'))).toEqual([
    '/api/chain?underlying=SPX&expiration=SPXW%3A2026-12-31',
  ])
  await expect(page).toHaveTitle('Workbench · Self-3-Trader')
})

test('the explanation of the chain opens inside the window', async ({ page }) => {
  await openSpx(page)
  // The chain has no header (WP-1.7S, S1): its icon stands over the first column of the titles
  // row, outside the grid, so that the grid's keys stay its own.
  const icon = page.getByRole('button', { name: 'About Option chain' })
  await expect(grid(page).getByRole('button', { name: 'About Option chain' })).toHaveCount(0)
  const [mark, column, row] = await Promise.all([
    icon.boundingBox(),
    grid(page).getByRole('columnheader').first().boundingBox(),
    grid(page).getByRole('row').first().boundingBox(),
  ])
  if (!mark || !column || !row) throw new Error('not laid out')
  expect(mark.x).toBeGreaterThanOrEqual(column.x - 0.5)
  expect(mark.x + mark.width).toBeLessThanOrEqual(column.x + column.width + 0.5)
  expect(mark.y).toBeGreaterThanOrEqual(row.y - 0.5)
  expect(mark.y + mark.height).toBeLessThanOrEqual(row.y + row.height + 0.5)
  await icon.click()
  const box = page.getByText('At the money: the forward of the expiration')
  await expect(box).toBeVisible()
  const at = await page.locator('.info-box:popover-open').boundingBox()
  const size = page.viewportSize()
  if (!at || !size) throw new Error('not laid out')
  expect(at.x).toBeGreaterThanOrEqual(0)
  expect(at.y).toBeGreaterThanOrEqual(0)
  expect(at.x + at.width).toBeLessThanOrEqual(size.width)
  expect(at.y + at.height).toBeLessThanOrEqual(size.height)
  await page.keyboard.press('Escape')
  await expect(box).toBeHidden()
})

test('the grid is one stop of the Tab key, and the arrow keys move in it', async ({ page }) => {
  await openSpx(page)
  const focused = () =>
    page.evaluate(() => {
      const element = document.activeElement
      const row = element?.closest('[data-testid="strike-row"]')
      return {
        at: element?.getAttribute('data-at') ?? null,
        strike: row ? Number(row.getAttribute('data-strike')) : null,
        inGrid: element?.closest('[data-testid="chain-grid"]') !== null,
      }
    })
  // One element of the grid takes the Tab key, however many rows it has.
  expect(await grid(page).locator('[tabindex="0"]').count()).toBe(1)
  // From the divider back with the Tab key: WebKit's Tab passes over buttons, so the stops
  // before the grid are not the same in every engine; the one after it is.
  await page.getByRole('separator').focus()
  await page.keyboard.press('Shift+Tab')
  expect(await focused()).toMatchObject({ at: `${FIRST}||`, inGrid: true })

  // Right from the row of an open expiration: its strike row at the money, in the strike column.
  await page.keyboard.press('ArrowRight')
  const start = await focused()
  expect(start.at).toMatch(/\|strike$/)
  const forward = Number((await money(page, FIRST).textContent())?.replace(/[^\d.]/g, ''))
  expect(start.strike).toBeGreaterThanOrEqual(forward)
  expect(start.strike).toBeLessThan(forward + 30)
  await page.keyboard.press('ArrowRight')
  expect((await focused()).at).toMatch(/\|iv$/)
  await page.keyboard.press('ArrowDown')
  expect((await focused()).strike).toBeGreaterThan(start.strike ?? 0)
  await page.keyboard.press('End')
  expect((await focused()).at).toMatch(/\|put\.delta$/)
  await page.keyboard.press('Home')
  expect((await focused()).at).toMatch(/\|call\.delta$/)
  await page.keyboard.press('PageDown')
  const paged = await focused()
  expect(paged.strike).toBeGreaterThan((start.strike ?? 0) + 50)
  await expect(page.locator(':focus')).toBeInViewport()

  // The position stays in the page while it is scrolled out of view: the focus is not lost,
  // and the next key brings it back.
  await grid(page).hover()
  await page.mouse.wheel(0, -4000)
  await expect
    .poll(async () => (await strikesInView(page, FIRST)).at(-1))
    .toBeLessThan(paged.strike ?? 0)
  expect(await focused()).toEqual(paged)
  await page.keyboard.press('ArrowUp')
  expect((await focused()).strike).toBeLessThan(paged.strike ?? 0)
  await expect(page.locator(':focus')).toBeInViewport()

  // Left from the first cell: the row of the expiration. Left again closes it; Enter opens it.
  await page.keyboard.press('ArrowLeft')
  expect((await focused()).at).toBe(`${FIRST}||`)
  await page.keyboard.press('ArrowLeft')
  await expect(listRow(page, FIRST)).toHaveAttribute('aria-expanded', 'false')
  expect((await focused()).at).toBe(`${FIRST}||`)
  await page.keyboard.press('ArrowUp')
  expect((await focused()).at).toBe('SPXW:2026-12-24||')
  await page.keyboard.press('Enter')
  await expect(head(page, 'SPXW:2026-12-24').getByRole('row').first()).toHaveAttribute(
    'aria-expanded',
    'true',
  )
  // The ends of the list, and out of the grid with one Tab.
  await page.keyboard.press('Control+End')
  expect((await focused()).at).toBe('SPXW:2028-12-15||')
  await expect(page.locator(':focus')).toBeInViewport()
  await page.keyboard.press('Tab')
  await expect(page.getByRole('separator')).toBeFocused()
})

test('the table of the backend reads as the page shows it', async ({ page }) => {
  await openSpx(page)
  const answer = await page.request.get('/api/chain?underlying=SPX&expiration=SPXW%3A2026-12-31')
  expect(answer.status()).toBe(200)
  expect(answer.headers()['content-type']).toContain('application/vnd.apache.arrow.stream')
  const table = tableFromIPC(await answer.body())
  // What pyarrow wrote, read by the Arrow library alone: the columns of the app's reader
  // (`lib/chain/table.ts`), each of its kind, and the entries of its metadata.
  const kinds: Record<string, string[]> = {
    Float64: ['strike', 'iv'],
    Utf8: ['iv_source'],
    Bool: [],
  }
  for (const side of ['call', 'put']) {
    for (const name of [
      'bid',
      'ask',
      'bid_size',
      'ask_size',
      'quote_us',
      'received_us',
      'iv',
      'delta',
      'gamma',
      'theta',
      'vega',
      'volume',
      'open_interest',
    ]) {
      kinds.Float64.push(`${side}_${name}`)
    }
    kinds.Utf8.push(`${side}_symbol`, `${side}_source`)
    kinds.Bool.push(`${side}_stale`)
  }
  for (const [kind, names] of Object.entries(kinds)) {
    for (const name of names) {
      expect([name, String(table.getChild(name)?.type)]).toEqual([name, kind])
    }
  }
  // With the receipt of each side and the source of the row's IV, and seven entries more: the
  // receipt of the price, the three bounds of a view, the fit and its count, the unsent sweep
  // (WP-1.5R, part 2). The page reads none of them yet.
  expect(table.schema.fields).toHaveLength(35)
  expect(table.schema.metadata.size).toBe(44)
  expect(table.schema.metadata.get('key')).toBe(FIRST)
  expect(table.schema.metadata.get('strikes')).toBe(String(SPX_STRIKES))
  expect(table.numRows).toBe(SPX_STRIKES)
  const strikes = [...(table.getChild('strike')?.toArray() as Float64Array)]

  // The page read the same bytes in this engine: it has that many rows, they are those strikes
  // from the first to the last, and it did not refuse the table.
  await expect(page.getByText('did not come')).toHaveCount(0)
  const inView = await strikesInView(page, FIRST)
  const from = strikes.indexOf(inView[0])
  expect(from).toBeGreaterThan(0)
  expect(inView).toEqual(strikes.slice(from, from + inView.length))
  await grid(page).locator('[tabindex="0"]').focus()
  await page.keyboard.press('ArrowDown')
  await expect.poll(async () => (await strikesInView(page, FIRST))[0]).toBe(strikes[0])
  await grid(page).evaluate((element) => {
    // To the end of the open expiration: its last strikes, and the list going on below them.
    const group = element.querySelector<HTMLElement>('.group')
    if (group === null) throw new Error('no open expiration in the page')
    element.scrollTop = group.offsetTop + group.offsetHeight - element.clientHeight + 60
  })
  await expect.poll(async () => (await strikesInView(page, FIRST)).at(-1)).toBe(strikes.at(-1))
})

test('a table that is on its way when the chain is left is ended', async ({ page, errors }) => {
  // With the questions of the payoff (WP-1.8, part 3; decision 10 of 2026-12-19).
  const held: Route[] = []
  const ended: string[] = []
  page.on('requestfailed', (request) => ended.push(new URL(request.url()).search))
  await page.route(
    (url) => url.pathname === '/api/chain' && url.searchParams.get('underlying') === 'SPX',
    (route) => void held.push(route),
  )
  await openWorkbench(page, 'SPX')
  await expect.poll(() => held.length).toBe(1)
  await page.getByLabel('Symbol').fill('SPY')
  await page.keyboard.press('Enter')
  await expect(page.getByTestId('money')).toBeVisible()
  // At once, and not at the limit of 10 s that every call has.
  await expect
    .poll(() => ended, { timeout: 4000 })
    .toEqual(['?underlying=SPX&expiration=SPXW%3A2026-12-31'])
  await held[0].fulfill({ status: 503, json: { code: 'chain', message: 'away' } }).catch(() => {})
  await page.waitForTimeout(300)
  await expect(page.getByText('did not come')).toHaveCount(0)
  expect(errors).toEqual([])
})

test('a symbol that the broker does not know says so', async ({ page, errors }) => {
  await openWorkbench(page, 'NOPE')
  await expect(page.getByRole('status').filter({ hasText: /^NOPE: / })).toBeVisible()
  await expect(grid(page).getByTestId('strike-row')).toHaveCount(0)
  // Another symbol is another chain.
  await page.getByLabel('Symbol').fill('spx')
  await page.keyboard.press('Enter')
  await expect(money(page, FIRST)).toBeVisible()
  await expect(page).toHaveURL(/symbol=SPX&open=SPXW%3A2026-12-31$/)
  await expect(page.getByRole('status').filter({ hasText: /^NOPE: / })).toHaveCount(0)
  expect(errors).toEqual([])
})

test.describe('at the smallest window that does not scroll', () => {
  test.use({ viewport: { width: 1024, height: 600 } })

  test('the chain scrolls inside its area', async ({ page }) => {
    await openSpx(page)
    expect(await pageScrolls(page)).toEqual([false, false])
    // The top line holds one row (WP-1.7S, S1).
    expect(await topLine(page)).toEqual({ height: 38, outside: [] })
    expect(await clipped(page)).toEqual([])
    await expect(money(page, FIRST)).toBeInViewport()
    await expect(page.getByRole('separator')).toBeVisible()
    const scrolls = await grid(page).evaluate(
      (element) => element.scrollHeight > element.clientHeight,
    )
    expect(scrolls).toBe(true)
  })
})

test.describe('below that size', () => {
  test.use({ viewport: { width: 800, height: 560 } })

  test('the areas stack and the page scrolls as a whole', async ({ page }) => {
    await openSpx(page)
    expect((await pageScrolls(page))[0]).toBe(true)
    // The buttons of the top line are one row still (the owner, 2026-12-11), and the quote has a row
    // of its own under them (the owner, 2026-12-26; `topquote.spec.ts`).
    expect(await topLine(page)).toEqual({ height: 66, outside: [] })
    const chain = await grid(page).boundingBox()
    const right = await page
      .getByRole('region', { name: 'Ticket, probabilities and payoff' })
      .boundingBox()
    if (!chain || !right) throw new Error('not laid out')
    expect(right.y).toBeGreaterThanOrEqual(chain.y + chain.height)
    await expect(page.getByRole('separator')).toBeHidden()
    expect(await clipped(page)).toEqual([])
    // The chain still scrolls by itself, with its money in view.
    await expect(money(page, FIRST)).toBeVisible()
  })
})

// The layout at the size of a real chain, with the widest values (WP-1.5, instruction of the
// owner): the made-up chain, served to the page in the wire's forms.
for (const [width, height] of [
  [1440, 900],
  [1024, 600],
]) {
  test.describe(`a made-up chain of real size at ${width} by ${height}`, () => {
    test.use({ viewport: { width, height } })

    test('fits its cells at every width of the chain', async ({ page, errors }) => {
      const made = await serveMadeUp(page)
      await openWorkbench(page, UNDERLYING, '?wire=json')
      const first = nearest45().key
      await expect(money(page, first)).toBeVisible()
      await expect(money(page, first)).toHaveText(/^Fwd 250\d\d\.\d\d$/)
      await expect(grid(page)).toHaveAttribute(
        'aria-rowcount',
        String(EXPIRATIONS.length + STRIKES.length + 1),
      )
      expect(await pageScrolls(page)).toEqual([false, false])
      // The widest last price in the top line.
      expect(await topLine(page)).toEqual({ height: 38, outside: [] })
      const divider = page.getByRole('separator')
      const widest = Number(await divider.getAttribute('aria-valuemax'))

      for (let step = 0; step <= 4; step++) {
        // At the money: halves among the strikes, a side that is not listed, missing bids.
        await expect(
          grid(page)
            .locator('[data-col="call.bid"]')
            .filter({ hasText: /^\d+\.\d\d$/ })
            .first(),
        ).toBeVisible()
        expect([step, await clipped(page)]).toEqual([step, []])
        // The first strikes: calls of 13,000 dollars, a volume in millions, the largest count.
        // By the keyboard: to the row of the expiration, then down to its first strike.
        const stop = grid(page).locator('[tabindex="0"]')
        await stop.focus()
        if (!(await stop.getAttribute('data-at'))?.endsWith('||')) {
          await page.keyboard.press('Home')
          await page.keyboard.press('ArrowLeft')
        }
        await page.keyboard.press('ArrowDown')
        await expect(grid(page).locator('[data-strike="12000"] [data-col="call.bid"]')).toHaveText(
          '13003.77',
        )
        if (step >= 2) {
          await expect(
            grid(page).locator('[data-strike="12000"] [data-col="call.volume"]'),
          ).toHaveText('1.23M')
        }
        expect([step, await clipped(page)]).toEqual([step, []])
        // Back to the money, and a step wider while there is room.
        await page.keyboard.press('ArrowUp')
        await page.keyboard.press('ArrowRight')
        await expect(money(page, first)).toBeInViewport()
        if (Number(await divider.getAttribute('aria-valuenow')) >= widest) break
        await divider.focus()
        await page.keyboard.press('ArrowRight')
      }
      // A chain of five-digit strikes with halves needs wider columns than the mock-up's: beside
      // a right side of 380 px, 1440 px of window have room for three of the four revealed
      // columns, and 1024 px for none.
      const shown = await grid(page).getByTestId('strike-row').first().locator('[data-col]').count()
      expect(shown).toBe(width >= 1440 ? 10 + 2 * 3 : 10)

      // The list: 60 rows, two AM expirations of one morning that only their root tells apart,
      // the broker's figures marked, an adjusted root.
      await grid(page).evaluate((element) => (element.scrollTop = 0))
      await expect(listRow(page, 'MADEUP:2026-11-20')).toContainText('MADEUP')
      await expect(listRow(page, 'MADEUPO:2026-11-20')).toContainText('MADEUPO')
      await expect(listRow(page, 'MADEUPO:2026-11-20')).toContainText('AM')
      await expect(listRow(page, EXPIRATIONS[0].key).locator('abbr')).toHaveCount(2)
      expect(await clipped(page)).toEqual([])
      expect(await pageScrolls(page)).toEqual([false, false])

      // Whatever was in view, the page stated it within the bounds of the topic.
      expect(made.topics.length).toBeGreaterThan(2)
      for (const topic of made.topics) {
        expect(topic.underlying).toBe(UNDERLYING)
        expect(topic.window?.length ?? 0).toBeLessThanOrEqual(8)
        expect(topic.listed?.length ?? 0).toBeLessThanOrEqual(40)
        for (const window of topic.window ?? []) {
          const inside = STRIKES.filter(
            (k) => k >= (window.low ?? Infinity) && k <= (window.high ?? -Infinity),
          )
          expect(inside.length).toBeGreaterThan(0)
          expect(inside.length).toBeLessThanOrEqual(120)
        }
      }
      expect(errors).toEqual([])
    })
  })
}
