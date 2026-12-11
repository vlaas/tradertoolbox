import type { Locator, Page } from '@playwright/test'
import { expect, fixedQuote, hide, logIn, streamSymbol, test } from './app.ts'
import {
  brokerCall,
  CUT,
  CUT_TEXT,
  EXPIRATIONS,
  FORWARD,
  INTEREST_DAY,
  LOOSE,
  LOOSE_FIT,
  nearest45,
  noGreeksPut,
  NOTE_TEXT,
  OLD_FIT,
  serveMadeUp,
  SMILE_TEXT,
  staleOf,
  STRIKES,
  SWEEPING,
  UNDERLYING,
  UNSENT,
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
  let marked = 0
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
    // The IV of a row is its out-of-the-money side's: from the forward up the call's, and then
    // the broker's where the call's Greeks are (`iv_source`; WP-1.5R).
    const iv = row.locator('[data-col="iv"] abbr')
    if (brokerCall(i) && strike >= FORWARD) {
      marked += 1
      await expect(iv).toHaveText('b')
      await expect(iv).toHaveAttribute('title', "the broker's IV")
      await expect(row.locator('[data-col="iv"]')).toHaveText(/^\d+\.\d\s*b$/)
    } else {
      await expect(iv).toHaveCount(0)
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
  expect(marked).toBeGreaterThan(0)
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
  await page.getByTestId('times').click()
  await page.getByRole('radio', { name: 'UTC', exact: true }).check()
  await page.keyboard.press('Escape')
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
  // A sweep that could not be sent is no collecting (decided 2026-12-05): in the details always,
  // and in the head while the column is shown.
  await expect(listRow(page, UNSENT.key)).toHaveAttribute(
    'title',
    /open interest not collected, asked again/,
  )
  await listRow(page, SWEEPING.key).click()
  await expect(head(page, SWEEPING.key).getByTestId('interest')).toHaveText('OI being collected')
  await grid(page).evaluate((element) => (element.scrollTop = 0))
  await listRow(page, UNSENT.key).click()
  await expect(head(page, UNSENT.key).getByTestId('interest')).toHaveText(
    'OI not collected, asked again',
  )
  expect(errors).toEqual([])
})

test('the IV of an expiration is muted while its fit is not of this session of the stream', async ({
  page,
  errors,
}) => {
  await openMadeUp(page)
  await grid(page).evaluate((element) => (element.scrollTop = 0))
  // The cells of a row after its date: the days, the kind, the IV, the expected move.
  const iv = (key: string) => listRow(page, key).getByRole('gridcell').nth(2)
  // A fit of this session, of quotes that were all live.
  const live = EXPIRATIONS[7]
  await expect(listRow(page, live.key)).toHaveAttribute('data-fit', 'live')
  await expect(iv(live.key)).not.toHaveClass(/(^| )old( |$)/)
  await expect(listRow(page, live.key)).toHaveAttribute('title', /fit of \d\d:\d\d:\d\d ET( ·|$)/)
  // One that was made before the session began.
  await expect(listRow(page, OLD_FIT.key)).toHaveAttribute('data-fit', 'old')
  await expect(iv(OLD_FIT.key)).toHaveClass(/(^| )old( |$)/)
  await expect(listRow(page, OLD_FIT.key)).toHaveAttribute(
    'title',
    /fit of \d\d:\d\d:\d\d ET, older than the stream's session/,
  )
  // One that counted quotes which the session had not confirmed.
  await expect(listRow(page, LOOSE_FIT.key)).toHaveAttribute('data-fit', 'unconfirmed')
  await expect(iv(LOOSE_FIT.key)).toHaveClass(/(^| )old( |$)/)
  await expect(listRow(page, LOOSE_FIT.key)).toHaveAttribute(
    'title',
    /fit of \d\d:\d\d:\d\d ET, with 2 quotes that were not confirmed/,
  )
  // An IV that is the broker's is of no fit: the row says nothing of one.
  await expect(listRow(page, EXPIRATIONS[3].key)).not.toHaveAttribute('data-fit')
  await expect(iv(EXPIRATIONS[3].key)).not.toHaveClass(/(^| )old( |$)/)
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

test('the open interest is of its figure’s day when the summary states a later day', async ({
  page,
  control,
  errors,
}) => {
  test.setTimeout(90_000)
  // The live feed turns the day of its summaries hours before their figure (note B, the addendum
  // of 2026-12-08): in the night a summary states the next day with the figure of the day before.
  // Until 2026-12-08 the head said the summary's day. An expiration that no other test shows the
  // columns of.
  const key = 'SPXW:2026-12-11'
  await control.summaryDay('2026-11-23')
  try {
    await logIn(page, `/#/workbench?symbol=SPX&open=${encodeURIComponent(key)}`, 'Workbench')
    await expect(page.getByTestId('money')).toBeVisible()
    await expect(
      grid(page)
        .locator('[data-col="call.bid"]')
        .filter({ hasText: /^\d+\.\d\d$/ })
        .first(),
    ).toBeVisible()
    await page.getByRole('separator').focus()
    await page.keyboard.press('ArrowRight')
    await page.keyboard.press('ArrowRight')
    await expect(head(page, key).getByTestId('interest')).toHaveText('OI of 2026-11-20', {
      timeout: 40_000,
    })
    await page.getByRole('separator').dblclick()
  } finally {
    await control.summaryDay(null)
  }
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
  await expect(page.getByTestId('chain-state')).toHaveCount(0)

  await control.restart(3)
  // The top line says that the connection is lost, and the chain's state does not say it again
  // (the owner, 2026-12-11); the chain is muted, and the last price says why in its title.
  await expect(page.getByTestId('connection-lost')).toBeVisible()
  await expect(chain).toHaveAttribute('data-old', 'true')
  await expect(page.getByTestId('chain-state')).toHaveCount(0)
  await expect(page.getByTestId('last')).toHaveAttribute('title', 'Not live: connection lost')
  // The values stay on the screen.
  await expect(priced.first()).toBeVisible()
  await expect(page.getByTestId('connection-lost')).toHaveCount(0, { timeout: 30_000 })
  await expect(chain).not.toHaveAttribute('data-old', { timeout: 30_000 })
  await expect(page.getByTestId('chain-state')).toHaveCount(0)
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
  // No engine here can hide its page: the page is made to say so (`app.ts`, `hide`). The backend
  // of the suite ends what a hidden page shows after 2 s. Until then the chain is current.
  await hide(page, true)
  await expect(page.getByTestId('chain-state')).toHaveCount(0)
  await expect(page.getByTestId('chain-state')).toHaveText('paused while hidden')
  await expect(chain).toHaveAttribute('data-old', 'true')
  await expect(page.getByTestId('last')).toHaveAttribute('data-old', 'true')
  await expect(page.getByTestId('status-connection')).toHaveText('Backend ok')
  await hide(page, false)
  await expect(page.getByTestId('chain-state')).toHaveCount(0)
  await expect(chain).not.toHaveAttribute('data-old')
  await expect(page.getByTestId('last')).not.toHaveAttribute('data-old')
  // A page that was hidden for a moment only gives nothing up, and says nothing of it later:
  // the word is the backend's ending of the subscription, not the page's guess (WP-1.5R).
  await hide(page, true)
  await hide(page, false)
  await page.waitForTimeout(3000)
  await expect(page.getByTestId('chain-state')).toHaveCount(0)
})

// The live rule of the chain (UI-05; decided 2026-12-05, WP-1.5R): on the suite's real backend,
// whose fake market sends every quote again after a drop of its stream, but the one that the
// test silences.
test('a chain whose stream is away says so, and then the side that no quote has confirmed', async ({
  page,
  control,
  errors,
}) => {
  test.setTimeout(120_000)
  const key = 'SPXW:2026-12-31'
  await logIn(page, '/#/workbench?symbol=SPX', 'Workbench')
  await expect(page.getByTestId('money')).toBeVisible()
  const chain = page.getByRole('region', { name: 'Option chain' })
  await expect(
    grid(page)
      .locator('[data-col="call.bid"]')
      .filter({ hasText: /^\d+\.\d\d$/ })
      .first(),
  ).toBeVisible()
  const inView = await strikesInView(page, key)
  const [silent, other] = [inView[4], inView[8]]
  await expect(strikeRow(page, key, silent)).not.toHaveAttribute('data-unconfirmed')
  await expect(page.getByTestId('last')).not.toHaveAttribute('data-old')
  const symbol = streamSymbol(key, 'C', silent)
  await control.noQuote(symbol)
  try {
    await control.dropStream(4)
    // No session of the stream: the values stay, muted, and the top line says why.
    await expect(page.getByRole('banner').getByTestId('chain-state')).toHaveText('no stream')
    await expect(chain).toHaveAttribute('data-old', 'true')
    await expect(page.getByTestId('last')).toHaveAttribute('data-old', 'true')
    await expect(page.getByTestId('last')).toHaveAttribute('title', 'Not live: no stream')
    // While nothing is live no side is marked by itself.
    await expect(grid(page).locator('[data-unconfirmed]')).toHaveCount(0)
    // The stream is back: the chain is live again, and every side with its next quote.
    await expect(page.getByTestId('chain-state')).toHaveCount(0, { timeout: 30_000 })
    await expect(chain).not.toHaveAttribute('data-old')
    const row = strikeRow(page, key, silent)
    await expect(row).toHaveAttribute('data-unconfirmed', 'call', { timeout: 30_000 })
    const bid = row.locator('[data-col="call.bid"]')
    await expect(bid).toHaveClass(/(^| )old( |$)/)
    await expect(bid).toHaveText(/^\d+\.\d\d$/)
    await expect(bid).toHaveAttribute(
      'title',
      /^Not confirmed since the stream came back at \d\d:\d\d:\d\d ET$/,
    )
    await expect(bid).toHaveAccessibleName(/^Sell one \d+ call, bid \d+\.\d\d, not confirmed$/)
    await expect(row.locator('[data-col="put.bid"]')).not.toHaveClass(/(^| )old( |$)/)
    await expect(strikeRow(page, key, other)).not.toHaveAttribute('data-unconfirmed')
    await expect(grid(page).locator('[data-unconfirmed]')).toHaveCount(1)
    await expect(page.getByTestId('last')).not.toHaveAttribute('data-old')
  } finally {
    await control.quoteAgain(symbol)
  }
  // Its quote comes again: the side is confirmed.
  await expect(strikeRow(page, key, silent)).not.toHaveAttribute('data-unconfirmed', {
    timeout: 30_000,
  })
  expect(errors).toEqual([])
})

test('the status screen has what judging the rest, the hold and the hidden time needs', async ({
  page,
}) => {
  await logIn(page)
  // Errors of a probability model since the backend started (WP-1.5R): the figure of the process,
  // so other tests may have raised it.
  await expect(page.getByTestId('model-failures')).toHaveText(/^[\d,]+$/)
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
