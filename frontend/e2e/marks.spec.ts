import type { Locator, Page } from '@playwright/test'
import { expect, fixedQuote, logIn, streamSymbol, test } from './app.ts'
import {
  brokerCall,
  CUT,
  CUT_TEXT,
  EXPIRATIONS,
  INTEREST_DAY,
  LOOSE,
  nearest45,
  noGreeksPut,
  NOTE_TEXT,
  serveMadeUp,
  SMILE_TEXT,
  staleOf,
  STRIKES,
  SWEEPING,
  UNDERLYING,
} from './madeup.ts'

// What a streaming value means on the screen (WP-1.5 part 2; MKT-06, UI-05, SUB-06; decided
// 2026-12-04, items 13 to 17): stale sides and rows, the source of the Greeks, the notes, the
// last trading instant, the day of the open interest, and a chain that is not current. With them
// the owner's notes of the look at part 1: the dates in numbers and the catch of the divider.
//
// The marks are read on the made-up chain, which says which row has which (`madeup.ts`, `marks`);
// the open interest and the states on the fake broker's SPX, against the real backend.

const grid = (page: Page): Locator => page.getByTestId('chain-grid')
const head = (page: Page, key: string): Locator => page.getByTestId(`head-${key}`)
const listRow = (page: Page, key: string): Locator => page.getByTestId(`expiration-${key}`)
const strikeRow = (page: Page, key: string, strike: number): Locator =>
  grid(page).locator(`[data-expiration="${key}"][data-strike="${strike}"]`)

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

async function openMadeUp(page: Page): Promise<string> {
  await serveMadeUp(page, { marks: true, streamMs: 500 })
  await logIn(page, `/?wire=json#/workbench?symbol=${UNDERLYING}`, 'Workbench')
  const key = nearest45().key
  await expect(page.getByTestId('money')).toBeVisible()
  await expect(
    grid(page)
      .locator('[data-col="call.bid"]')
      .filter({ hasText: /^\d+\.\d\d$/ })
      .first(),
  ).toBeVisible()
  return key
}

test('a stale side is marked, a row with both sides stale as a whole', async ({ page, errors }) => {
  const key = await openMadeUp(page)
  const inView = await strikesInView(page, key)
  expect(inView.length).toBeGreaterThan(20)
  const seen = new Set<string>()
  for (const strike of inView) {
    const i = STRIKES.indexOf(strike)
    // The made-up chain lists no put at a strike with a half: a row whose one side is stale is
    // stale as a whole.
    const putListed = strike % 1 === 0
    const said = staleOf(i)
    const call = said === 'call' || said === 'row'
    const put = putListed && (said === 'put' || said === 'row')
    const expected = call && (put || !putListed) ? 'row' : call ? 'call' : put ? 'put' : null
    seen.add(String(expected))
    const row = strikeRow(page, key, strike)
    if (expected === null) await expect(row).not.toHaveAttribute('data-stale')
    else await expect(row).toHaveAttribute('data-stale', expected)
    const bid = (side: string) => row.locator(`[data-col="${side}.bid"]`)
    const title = 'Stale: the quote is older than 120 s'
    for (const side of ['call', 'put']) {
      const old = expected === 'row' || expected === side
      if (old) await expect(bid(side)).toHaveAttribute('title', title)
      else await expect(bid(side)).not.toHaveAttribute('title')
      await expect(bid(side)).toHaveClass(old ? /(^| )old( |$)/ : /^(?!.*(^| )old( |$))/)
    }
    // The strike is no value: it is never muted. The IV is, with the row.
    await expect(row.locator('[data-col="strike"]')).not.toHaveClass(/(^| )old( |$)/)
    if (expected === 'row')
      await expect(row.locator('[data-col="iv"]')).toHaveClass(/(^| )old( |$)/)
  }
  // The view holds each kind.
  expect([...seen].sort()).toEqual(['call', 'null', 'put', 'row'])
  // A stale bid still says what a click on it does, and that it is stale.
  const stale = inView.find((strike) => staleOf(STRIKES.indexOf(strike)) === 'call') ?? 0
  await expect(strikeRow(page, key, stale).locator('[data-col="call.bid"]')).toHaveAccessibleName(
    /^Sell one \d+(\.5)? call, bid \d+\.\d\d, stale$/,
  )
  expect(errors).toEqual([])
})

test('the Greeks of the broker carry their mark, and none are a dash', async ({ page, errors }) => {
  const key = await openMadeUp(page)
  const inView = await strikesInView(page, key)
  let broker = 0
  let none = 0
  for (const strike of inView) {
    const i = STRIKES.indexOf(strike)
    const row = strikeRow(page, key, strike)
    const mark = row.locator('[data-col="call.delta"] abbr')
    if (brokerCall(i)) {
      broker += 1
      await expect(mark).toHaveText('b')
      await expect(mark).toHaveAttribute('title', "the broker's Greeks")
      await expect(row.locator('[data-col="call.delta"]')).toHaveText(/^0\.\d\d\s*b$/)
    } else {
      await expect(mark).toHaveCount(0)
    }
    if (noGreeksPut(i) && strike % 1 === 0) {
      none += 1
      await expect(row.locator('[data-col="put.delta"]')).toHaveText('—')
      // Its quote is there all the same.
      await expect(row.locator('[data-col="put.ask"]')).toHaveText(/^\d+\.\d\d$/)
    }
  }
  expect(broker).toBeGreaterThan(0)
  expect(none).toBeGreaterThan(0)
  // The rows stream: a price in view changes without anything being done.
  const cell = strikeRow(page, key, inView[3]).locator('[data-col="call.ask"]')
  const before = await cell.textContent()
  await expect(cell).not.toHaveText(before ?? '')
  // The legend says what the marks mean.
  await page.getByRole('button', { name: 'About Option chain' }).click()
  const box = page.getByRole('region', { name: 'About Option chain' })
  await expect(box).toContainText('Stale: the quote is older than 120 s')
  await expect(box).toContainText("on a delta the broker's Greeks of that contract")
  await expect(box).toContainText('Click a bid to sell one contract and an ask to buy one')
  expect(errors).toEqual([])
})

test('the notes: lines for the underlying and the open expirations, a mark in a row', async ({
  page,
  errors,
}) => {
  const key = await openMadeUp(page)
  const lines = page.getByTestId('chain-notes')
  // Of the underlying, in the words of its kind. The notes of the expirations that are not open
  // are behind the mark of their row.
  await expect(lines.getByRole('status')).toHaveText([
    `${UNDERLYING}: The broker could not be asked, it is tried again: ${NOTE_TEXT}`,
  ])
  // The lines stand below the grid: a line that comes or goes moves no row.
  const [gridBox, linesBox] = await Promise.all([grid(page).boundingBox(), lines.boundingBox()])
  if (!gridBox || !linesBox) throw new Error('not laid out')
  expect(linesBox.y).toBeGreaterThanOrEqual(gridBox.y + gridBox.height - 0.5)

  await grid(page).evaluate((element) => (element.scrollTop = 0))
  const cut = listRow(page, CUT.key)
  await expect(cut.getByTestId('note-mark')).toHaveText('!')
  const cutText = `Not quoted, the subscription budget is used up: ${CUT_TEXT}`
  await expect(cut).toHaveAttribute('title', new RegExp(`${cutText}$`))
  await expect(listRow(page, LOOSE.key).getByTestId('note-mark')).toBeVisible()
  await expect(listRow(page, EXPIRATIONS[3].key).getByTestId('note-mark')).toHaveCount(0)

  // Opened, its note is a line; closed again, the line goes.
  await listRow(page, LOOSE.key).click()
  await expect(lines.getByRole('status')).toHaveCount(2)
  await expect(lines).toContainText(`${LOOSE.date} ${LOOSE.root}: ${SMILE_TEXT}`)
  await head(page, LOOSE.key).getByRole('row').first().click()
  await expect(lines.getByRole('status')).toHaveCount(1)

  // Every note is in the information box.
  await page.getByRole('button', { name: 'About Option chain' }).click()
  const box = page.getByRole('region', { name: 'About Option chain' })
  await expect(box.getByRole('listitem')).toHaveText([
    `${UNDERLYING}: The broker could not be asked, it is tried again: ${NOTE_TEXT}`,
    `${CUT.date} ${CUT.root}: ${cutText}`,
    `${LOOSE.date} ${LOOSE.root}: ${SMILE_TEXT}`,
    /an adjusted root/,
  ])
  expect(key).toBe(nearest45().key)
  expect(errors).toEqual([])
})

test('an expiration says its date in numbers, until when it trades, and the day of its open interest', async ({
  page,
  errors,
}) => {
  const key = await openMadeUp(page)
  // The dates are written in numbers, in the list and in the head of an open expiration.
  await expect(head(page, key).getByRole('rowheader')).toContainText('2027-01-01')
  await grid(page).evaluate((element) => (element.scrollTop = 0))
  // The data is of 10:00 New York on 2026-11-20. The AM expirations of that day stopped trading
  // the evening before; the PM one trades until 16:00; the next day's says nothing in its row.
  await expect(listRow(page, EXPIRATIONS[0].key).getByRole('rowheader')).toContainText('2026-11-20')
  await expect(listRow(page, EXPIRATIONS[0].key).getByTestId('trading')).toHaveText('closed')
  await expect(listRow(page, EXPIRATIONS[1].key).getByTestId('trading')).toHaveText('closed')
  await expect(listRow(page, EXPIRATIONS[2].key).getByTestId('trading')).toHaveText(
    'until 16:00 ET',
  )
  await expect(listRow(page, EXPIRATIONS[3].key).getByTestId('trading')).toHaveCount(0)
  // The instant is in the details of each, and of none that was not read.
  await expect(listRow(page, EXPIRATIONS[3].key)).toHaveAttribute(
    'title',
    /trades until 2026-11-23 16:00:00 ET/,
  )
  await expect(listRow(page, EXPIRATIONS[12].key)).not.toHaveAttribute('title', /trades until/)
  // Another zone: the row follows it (UI-12).
  await page.getByTestId('times').selectOption('UTC')
  await expect(listRow(page, EXPIRATIONS[2].key).getByTestId('trading')).toHaveText(
    'until 21:00 UTC',
  )

  // The day of the open interest: in the head of an open expiration while the column is shown.
  await expect(head(page, key).getByTestId('interest')).toHaveCount(0)
  await page.getByRole('separator').focus()
  await page.keyboard.press('ArrowRight')
  await grid(page).evaluate((element) => {
    const group = element.querySelector<HTMLElement>('.group')
    if (group !== null) element.scrollTop = group.offsetTop + 400
  })
  await expect(head(page, key).getByTestId('interest')).toHaveText(`OI of ${INTEREST_DAY}`)
  await expect(head(page, key).getByRole('row').first()).toHaveAttribute(
    'title',
    new RegExp(`open interest of ${INTEREST_DAY}`),
  )
  await grid(page).evaluate((element) => (element.scrollTop = 0))
  await listRow(page, SWEEPING.key).click()
  await expect(head(page, SWEEPING.key).getByTestId('interest')).toHaveText('OI being collected')
  expect(errors).toEqual([])
})

test('the open interest of an opened expiration is collected when its column is shown', async ({
  page,
  control,
  errors,
}) => {
  test.setTimeout(90_000)
  // An expiration that no other test shows the columns of: its open interest is not collected
  // yet in this engine's backend.
  const key = 'SPXW:2026-12-18'
  await logIn(page, `/#/workbench?symbol=SPX&open=${encodeURIComponent(key)}`, 'Workbench')
  await expect(page.getByTestId('money')).toBeVisible()
  await expect(
    grid(page)
      .locator('[data-col="call.bid"]')
      .filter({ hasText: /^\d+\.\d\d$/ })
      .first(),
  ).toBeVisible()
  const strike = (await strikesInView(page, key))[4]
  await control.interest(streamSymbol(key, 'C', strike), 1234)
  await control.volume(streamSymbol(key, 'P', strike), 77)
  await expect(head(page, key).getByTestId('interest')).toHaveCount(0)

  await page.getByRole('separator').focus()
  await page.keyboard.press('ArrowRight')
  await page.keyboard.press('ArrowRight')
  const row = strikeRow(page, key, strike)
  // The sweep of the expiration runs (674 contracts in four batches, about 10 s here): the head
  // says so, and the figures come when it has ended.
  await expect(head(page, key).getByTestId('interest')).toHaveText('OI being collected')
  await expect(row.locator('[data-col="call.openInterest"]')).toHaveText('—')
  await expect(row.locator('[data-col="put.volume"]')).toHaveText('77')
  await expect(row.locator('[data-col="call.openInterest"]')).toHaveText('1,234', {
    timeout: 40_000,
  })
  // Collected: the head says of which day the figures are, the day of the data.
  await expect(head(page, key).getByTestId('interest')).toHaveText('OI of 2026-11-20')
  // The figure stays when the columns go and come back: it is kept, not subscribed.
  const divider = page.getByRole('separator')
  await divider.dblclick()
  await expect(row.locator('[data-col="call.openInterest"]')).toHaveCount(0)
  await divider.focus()
  await page.keyboard.press('ArrowRight')
  await expect(row.locator('[data-col="call.openInterest"]')).toHaveText('1,234')
  await divider.dblclick()
  expect(errors).toEqual([])
})

test('the dragged divider is caught at the width the chain opens with', async ({ page }) => {
  await logIn(page, '/#/workbench?symbol=SPX', 'Workbench')
  await expect(page.getByTestId('money')).toBeVisible()
  const divider = page.getByRole('separator', { name: 'Width of the option chain' })
  await divider.dblclick()
  const width = async () => Number(await divider.getAttribute('aria-valuenow'))
  const opening = await width()
  const box = await divider.boundingBox()
  if (!box) throw new Error('not laid out')
  const x = box.x + box.width / 2
  const y = box.y + box.height / 2
  await page.mouse.move(x, y)
  await page.mouse.down()
  await page.mouse.move(x + 60, y, { steps: 6 })
  await expect.poll(width).toBe(opening + 60)
  // Within 12 px from above: caught.
  await page.mouse.move(x + 12, y, { steps: 4 })
  await expect.poll(width).toBe(opening)
  await page.mouse.move(x + 13, y)
  await expect.poll(width).toBe(opening + 13)
  // And from below.
  await page.mouse.move(x - 40, y, { steps: 4 })
  await expect.poll(width).toBe(opening - 40)
  await page.mouse.move(x - 12, y, { steps: 3 })
  await expect.poll(width).toBe(opening)
  await page.mouse.move(x - 13, y)
  await expect.poll(width).toBe(opening - 13)
  await page.mouse.move(x + 5, y)
  await page.mouse.up()
  await expect.poll(width).toBe(opening)
  // The keys are not caught: a step is a step.
  await divider.focus()
  await page.keyboard.press('ArrowRight')
  await expect.poll(width).toBe(opening + 120)
  await page.keyboard.press('ArrowLeft')
  await expect.poll(width).toBe(opening)
})

// A chain that is not current says why (UI-05; item 17). The values stay, muted.
test('a chain whose connection is lost says so, and is current again when it is back', async ({
  page,
  control,
}) => {
  test.setTimeout(60_000)
  await logIn(page)
  // Before a restart: a fixed quote on the screen (plan section 8, the review of 2026-11-28).
  await fixedQuote(page, control, 'SPY')
  await page.goto('/#/workbench?symbol=SPX')
  await expect(page.getByRole('main', { name: 'Workbench' })).toBeVisible()
  await expect(page.getByTestId('money')).toBeVisible()
  const chain = page.getByRole('region', { name: 'Option chain' })
  const priced = grid(page)
    .locator('[data-col="call.bid"]')
    .filter({ hasText: /^\d+\.\d\d$/ })
  await expect(priced.first()).toBeVisible()
  await expect(chain.locator('.chip')).toHaveCount(0)

  await control.restart(3)
  await expect(chain.locator('.chip')).toHaveText('connection lost')
  await expect(chain).toHaveAttribute('data-old', 'true')
  // The values stay on the screen.
  await expect(priced.first()).toBeVisible()
  await expect(chain.locator('.chip')).toHaveCount(0, { timeout: 30_000 })
  await expect(chain).not.toHaveAttribute('data-old')
  await expect(priced.first()).toBeVisible()
})

test('a chain whose page was hidden says so until it has its values again', async ({ page }) => {
  await logIn(page, '/?wire=json#/workbench?symbol=SPX', 'Workbench')
  await expect(page.getByTestId('money')).toBeVisible()
  const chain = page.getByRole('region', { name: 'Option chain' })
  await expect(
    grid(page)
      .locator('[data-col="call.bid"]')
      .filter({ hasText: /^\d+\.\d\d$/ })
      .first(),
  ).toBeVisible()
  // No engine here can hide its page: the page is made to say so (`live.spec.ts`). The backend
  // of the suite ends what a hidden page shows after 2 s.
  const show = (hidden: boolean) =>
    page.evaluate((hidden) => {
      Object.defineProperty(document, 'hidden', { configurable: true, get: () => hidden })
      document.dispatchEvent(new Event('visibilitychange'))
    }, hidden)
  await show(true)
  await expect(chain.locator('.chip')).toHaveText('paused while hidden')
  await expect(chain).toHaveAttribute('data-old', 'true')
  await expect(page.getByTestId('status-connection')).toHaveText('Backend ok')
  await show(false)
  await expect(chain.locator('.chip')).toHaveCount(0)
  await expect(chain).not.toHaveAttribute('data-old')
})

test('the status screen has what judging the rest, the hold and the hidden time needs', async ({
  page,
}) => {
  await logIn(page)
  await expect(page.getByTestId('subs-resting')).toHaveText(/^\d+, for 1 s$/)
  await expect(page.getByTestId('subs-pages')).toHaveText(
    /^\d+ open, \d+ hidden; ended \d+, after 2 s$/,
  )
  await expect(page.getByTestId('subs-gone')).toHaveText(
    /^aged [\d,]+, over the bound [\d,]+, for the budget [\d,]+, dropped [\d,]+$/,
  )
  await expect(page.getByTestId('subs-taken-again')).toHaveText(/^[\d,]+$/)
  const consumers = page.getByTestId('subs-consumers')
  // The quote list of this screen is one of them.
  await expect(consumers.getByRole('row').nth(1)).toBeVisible()
  await expect(consumers.getByRole('columnheader')).toHaveText([
    'Consumer',
    'Class',
    'Wanted',
    'Granted',
    'Held when let go',
  ])
})
