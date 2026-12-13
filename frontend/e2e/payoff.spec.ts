import type { Locator, Page } from '@playwright/test'
import { Api, expect, hide, type Leg, logIn, test } from './app.ts'

// The payoff panel (WP-1.7; WB-07, WB-10, WB-16, WB-17): on the fake broker, against the suite's
// real backend. The panel asks the grid and the probability below a price over REST, through the
// working ticket's one queue; these tests read what it draws and what it asks.
//
// The tickets whose figures are compared have an entered limit: without one the entry follows
// the mids, and the line moves between two answers.
//
// Nothing the backend is known to refuse is asked: every test ends with no error in the console,
// where the browser writes each refusal.

const FIRST = 'SPXW:2026-12-31'
const EARLIER = 'SPXW:2026-12-18'
const option = (
  quantity: number,
  strike: number,
  right: 'call' | 'put',
  expiration = FIRST,
): Leg => ({ quantity, expiration, strike, right, held: false })
const CONDOR = [
  option(1, 5800, 'put'),
  option(-1, 5900, 'put'),
  option(-1, 6100, 'call'),
  option(1, 6200, 'call'),
]

/** How long the first probability of a newly selected date may take: its smiles are fitted first. */
const DATED_MS = 45_000

const payoff = (page: Page): Locator => page.getByTestId('payoff')
const graph = (page: Page): Locator => page.getByTestId('payoff-graph')
const plot = (page: Page): Locator => page.getByTestId('payoff-plot')
/** The panel's state, in a badge over the plot's corner since WP-1.7S, S2. */
const chip = (page: Page): Locator => page.getByTestId('payoff-state')
const levels = (page: Page): Locator => page.getByTestId('payoff-levels')
/** The values at the pointer, in a window beside the graph since WP-1.7S, S4 (the readout strip
 * of part A before): `data-values` is the readout's JSON. */
const pointerWindow = (page: Page): Locator => page.getByTestId('payoff-window')
const price = (page: Page): Locator => page.getByTestId('payoff-window-price')
const windowLines = (page: Page): Locator => page.getByTestId('payoff-window-line')

/** The window shows the probability of a selected date: its row is named by the date, and its
 * cells have values. */
async function datedShown(page: Page): Promise<void> {
  const row = page.getByTestId('payoff-odds-date')
  await expect(row.locator('th')).toHaveText(/^On \d{4}-\d\d-\d\d \d\d:\d\d \w+$/)
  await expect(row.locator('td').first()).toHaveText(/^\d+\.\d %$/, { timeout: DATED_MS })
}

interface Asked {
  path: 'grid' | 'below'
  body: Record<string, unknown>
  at: number
}

/** The questions the page asks of the payoff's routes, as they go out. */
function watch(page: Page): Asked[] {
  const seen: Asked[] = []
  page.on('request', (request) => {
    const m = /\/api\/tickets\/[^/]+\/(grid|below)$/.exec(new URL(request.url()).pathname)
    if (m && request.method() === 'POST') {
      seen.push({ path: m[1] as Asked['path'], body: request.postDataJSON(), at: Date.now() })
    }
  })
  return seen
}

/** The workbench of SPX, from no ticket; with `legs`, a working ticket of them, with the limit
 * given, made and selected first, and its first grid waited for. */
async function open(page: Page, baseURL: string | undefined, legs?: Leg[], limit?: number) {
  await logIn(page)
  const api = new Api(page, baseURL ?? '')
  await api.clear()
  let id: string | null = null
  if (legs !== undefined) {
    id = (await api.create('SPX', legs, limit === undefined ? {} : { limit })).id
    await api.select(id)
  }
  await page.goto('/#/workbench?symbol=SPX')
  // Attached: at 1024 by 600 it begins below the fold, and the person may have collapsed it.
  await expect(payoff(page)).toBeAttached()
  if (legs !== undefined) await expect(graph(page)).toHaveAttribute('data-revision', '1')
  return { api, id }
}

interface Values {
  price: number
  move: number | null
  expiry: number | null
  date: number | null
  now: number | null
  belowExpiry: number | null
  belowDate: number | null
}

async function values(page: Page): Promise<Values> {
  const text = await pointerWindow(page).getAttribute('data-values')
  if (text === null) throw new Error('the pointer window has no values')
  return JSON.parse(text) as Values
}

/** Point at a part of the plot, from 0 at its left edge to 1 at its right. */
async function pointAt(page: Page, part: number): Promise<void> {
  const box = (await plot(page).boundingBox())!
  await page.mouse.move(box.x + box.width * part, box.y + box.height / 2)
}

test.afterEach(async ({ page, baseURL }) => {
  await new Api(page, baseURL ?? '').clear().catch(() => {})
})

test('without a ticket the panel says so, and asks nothing', async ({ page, baseURL, errors }) => {
  const asked = watch(page)
  await open(page, baseURL)
  await expect(chip(page)).toHaveText(
    'No ticket: a click on a bid or an ask in the chain makes one',
  )
  await page.waitForTimeout(1500)
  expect(asked).toEqual([])
  expect(errors).toEqual([])
})

test('an iron condor is drawn with the strikes and breakevens of its legs and its figures', async ({
  page,
  baseURL,
  errors,
}) => {
  await open(page, baseURL, CONDOR, 30)
  await expect(page.getByTestId('payoff-strike')).toHaveText([
    '5800 +1P',
    '5900 −1P',
    '6100 −1C',
    '6200 +1C',
  ])
  // The breakevens are the ticket's: a credit of 30.00 on wings of 100.
  await expect(page.getByTestId('payoff-breakeven')).toHaveText(['BE 5,870.00', 'BE 6,130.00'])
  // Flat at both edges, every strike inside the auto range: no edge mark.
  await expect(page.getByTestId('payoff-edge-left')).toHaveCount(0)
  await expect(page.getByTestId('payoff-edge-right')).toHaveCount(0)
  await expect(chip(page)).toHaveCount(0)
  // The breakevens and the expected move in the second row, between the range and the shift
  // (WP-1.7S, S2), the whole list and the method in its title.
  await expect(levels(page)).toHaveText(/^BE 5,870\.00 \/ 6,130\.00 · EM ±[\d,]+\.\d\d$/)
  await expect(levels(page)).toHaveAttribute(
    'title',
    /^Breakevens at the first expiry: 5,870\.00 \/ 6,130\.00\nExpected move of the first expiry/,
  )
  const [atLevels, atRange, atShift] = await Promise.all(
    [levels(page), page.getByTestId('payoff-range'), page.getByTestId('payoff-shift')].map(
      async (one) => (await one.boundingBox())!,
    ),
  )
  for (const control of [atRange, atShift]) {
    expect(
      Math.abs(control.y + control.height / 2 - (atLevels.y + atLevels.height / 2)),
    ).toBeLessThan(4)
  }
  expect(atRange.x + atRange.width).toBeLessThan(atLevels.x)
  expect(atLevels.x + atLevels.width).toBeLessThan(atShift.x)
  // The date's slider takes the room of its row: between it and Reset stands its value alone,
  // 190 px, and two gaps (the owner, 2026-12-11).
  const [slider, reset] = await Promise.all([
    page.getByTestId('payoff-date').boundingBox(),
    payoff(page).getByRole('button', { name: 'Reset' }).boundingBox(),
  ])
  expect(reset!.x - (slider!.x + slider!.width)).toBeLessThan(190 + 2 * 16 + 1)
  // The line at expiry between the short strikes is the credit, and beyond the wings the loss.
  await plot(page).focus()
  await page.keyboard.press('Home')
  expect((await values(page)).expiry).toBe(-7000)
  // The legend of the lines is in the pointer window, each line with its stroke (WP-1.7S, S4).
  await expect(windowLines(page).locator('.name')).toHaveText([
    'At expiry',
    'Selected date, IV unchanged',
    'Now',
  ])
  await expect(windowLines(page).first().locator('.value')).toHaveText('−$7,000')
  await expect(windowLines(page).locator('svg line')).toHaveCount(3)
  expect(
    await windowLines(page)
      .locator('.name')
      .evaluateAll((names) => names.every((one) => one.scrollWidth <= one.clientWidth)),
  ).toBe(true)
  await page.keyboard.press('End')
  expect((await values(page)).expiry).toBe(-7000)
  expect(errors).toEqual([])
})

test('a leg left out takes its strike away, and a ticket in which nothing counts asks nothing', async ({
  page,
  baseURL,
  errors,
}) => {
  const asked = watch(page)
  const { api, id } = await open(page, baseURL, CONDOR, 30)
  let ticket = await api.ticket(id!)
  ticket = await api.replace(
    ticket,
    CONDOR.map((leg) => (leg.strike === 6200 ? { ...leg, out: true } : leg)),
  )
  await expect(graph(page)).toHaveAttribute('data-revision', String(ticket.revision))
  await expect(page.getByTestId('payoff-strike')).toHaveText(['5800 +1P', '5900 −1P', '6100 −1C'])
  // A short call is left above: the loss has no bound.
  await expect(page.getByTestId('payoff-edge-right')).toHaveText('Loss unlimited ▸')
  // Every leg out: no payoff, nothing asked.
  ticket = await api.replace(
    ticket,
    CONDOR.map((leg) => ({ ...leg, out: true })),
  )
  await expect(chip(page)).toHaveText('No leg counts: the ticket has no payoff')
  const before = asked.length
  await page.waitForTimeout(2000)
  expect(asked.length).toBe(before)
  expect(errors).toEqual([])
})

test('the edge marks say where the line goes on: unlimited, and its value at a price of zero', async ({
  page,
  baseURL,
  errors,
}) => {
  // A bought put, at a debit of 50.00: at zero it is worth its strike less the debit.
  await open(page, baseURL, [option(1, 5900, 'put')], -50)
  await expect(page.getByTestId('payoff-edge-left')).toHaveText('◂ rises to $585,000 at 0')
  await expect(page.getByTestId('payoff-edge-right')).toHaveCount(0)
  expect(errors).toEqual([])
})

test('the pointer reads the lines and the probabilities, by the mouse and by the keys', async ({
  page,
  baseURL,
  errors,
}) => {
  await open(page, baseURL, CONDOR, 30)
  // The hint on pointing is behind the icon (WP-1.7S, S2); the window is hidden until a price is
  // pointed at (S4).
  await expect(pointerWindow(page)).toBeHidden()
  await pointAt(page, 0.5)
  await expect(pointerWindow(page)).toBeVisible()
  await expect(price(page)).toHaveText(/^SPX [\d,]+\.\d\d$/)
  const atExpiry = page.getByTestId('payoff-odds-expiry')
  await expect(atExpiry.locator('th')).toHaveText('At expiry 2026-12-31')
  await expect(atExpiry.locator('td')).toHaveText([/^\d+\.\d %$/, /^\d+\.\d %$/])
  await expect(pointerWindow(page).locator('.model')).toHaveText('Market-implied')
  await expect(page.getByTestId('payoff-pointer')).toBeVisible()
  // The mouse leaving takes it away.
  await page.mouse.move(0, 0)
  await expect(page.getByTestId('payoff-pointer')).toHaveCount(0)
  await expect(pointerWindow(page)).toBeHidden()
  // The keys move by one price of the grid, and the window takes no focus from the plot.
  await plot(page).focus()
  await page.keyboard.press('Home')
  await expect(pointerWindow(page)).toBeVisible()
  await expect(plot(page)).toBeFocused()
  const low = Number(await graph(page).getAttribute('data-low'))
  expect((await values(page)).price).toBe(low)
  await page.keyboard.press('ArrowRight')
  const step = (await values(page)).price - low
  expect(step).toBeGreaterThan(0)
  await page.keyboard.press('PageUp')
  expect((await values(page)).price).toBeCloseTo(low + 11 * step, 6)
  await expect(plot(page)).toHaveAttribute('aria-valuetext', /^SPX /)
  await expect(plot(page)).toBeFocused()
  await page.keyboard.press('Escape')
  await expect(page.getByTestId('payoff-pointer')).toHaveCount(0)
  await expect(pointerWindow(page)).toBeHidden()
  // Tab away takes it away while it is not pinned.
  await page.keyboard.press('Home')
  await expect(pointerWindow(page)).toBeVisible()
  await page.keyboard.press('Tab')
  await expect(pointerWindow(page)).toBeHidden()
  expect(errors).toEqual([])
})

test('a click pins the window; a second click, Esc, its close or a click elsewhere take it away', async ({
  page,
  baseURL,
  errors,
}) => {
  // WP-1.7S, S4 (decided 2026-12-11). The click elsewhere still acts on what it hits.
  const { api, id } = await open(page, baseURL, CONDOR, 30)
  const win = pointerWindow(page)
  const box = (await plot(page).boundingBox())!
  const clickAt = (part: number) =>
    page.mouse.click(box.x + box.width * part, box.y + box.height / 2)
  await clickAt(0.4)
  await expect(win).toHaveAttribute('data-pinned', 'true')
  await expect(plot(page)).toBeFocused()
  const pinnedAt = (await values(page)).price
  // Pinned, the mouse moves nothing, and leaving keeps the window.
  await pointAt(page, 0.8)
  expect((await values(page)).price).toBe(pinnedAt)
  await page.mouse.move(0, 0)
  await expect(win).toBeVisible()
  expect((await values(page)).price).toBe(pinnedAt)
  // The keys move the price and keep the pin.
  await page.keyboard.press('ArrowRight')
  expect((await values(page)).price).toBeGreaterThan(pinnedAt)
  await expect(win).toHaveAttribute('data-pinned', 'true')
  // Tab away keeps it: the next stop is its close. Esc there takes it away, and the focus goes
  // back to the plot.
  await page.keyboard.press('Tab')
  await expect(page.getByTestId('payoff-window-close')).toBeFocused()
  await expect(win).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(win).toBeHidden()
  await expect(plot(page)).toBeFocused()
  // A second click unpins it: it follows the mouse again.
  await clickAt(0.4)
  await expect(win).toHaveAttribute('data-pinned', 'true')
  await clickAt(0.6)
  await expect(win).not.toHaveAttribute('data-pinned')
  await expect(win).toBeVisible()
  await pointAt(page, 0.7)
  expect((await values(page)).price).toBeGreaterThan(pinnedAt)
  // Enter pins it as a click does, and Esc takes it away.
  await page.keyboard.press('Enter')
  await expect(win).toHaveAttribute('data-pinned', 'true')
  await page.keyboard.press('Escape')
  await expect(win).toBeHidden()
  // Its close.
  await clickAt(0.4)
  await page.getByTestId('payoff-window-close').click()
  await expect(win).toBeHidden()
  // A click elsewhere takes it away, and a click on a bid still sells.
  await clickAt(0.4)
  await expect(win).toHaveAttribute('data-pinned', 'true')
  const bid = page
    .getByTestId('chain-grid')
    .locator('[data-col="call.bid"]')
    .filter({ hasText: /^\d+\.\d\d$/ })
    .first()
  await bid.click()
  await expect(win).toBeHidden()
  await expect.poll(async () => (await api.ticket(id!)).revision).toBe(2)
  await expect(graph(page)).toHaveAttribute('data-revision', '2')
  expect(errors).toEqual([])
})

test('the window stands left of the graph over the chain, above it where the areas stack', async ({
  page,
  baseURL,
  errors,
}) => {
  await open(page, baseURL, CONDOR, 30)
  const win = pointerWindow(page)
  const boxOf = async (one: Locator) => (await one.boundingBox())!
  await pointAt(page, 0.5)
  await expect(win).toHaveAttribute('data-side', 'left')
  let [at, area, chain] = await Promise.all([
    boxOf(win),
    boxOf(graph(page)),
    boxOf(page.getByTestId('chain-grid')),
  ])
  expect(at.x + at.width).toBeLessThanOrEqual(area.x)
  expect(at.x).toBeGreaterThanOrEqual(0)
  expect(at.x).toBeLessThan(chain.x + chain.width)
  expect(Math.abs(at.y - (await boxOf(plot(page))).y)).toBeLessThan(1)
  // Stacked (800 by 560), at the end of the page: above the graph, inside the window.
  await page.setViewportSize({ width: 800, height: 560 })
  await page.mouse.move(0, 0)
  await page.evaluate(() => scrollTo(0, document.documentElement.scrollHeight))
  await pointAt(page, 0.5)
  await expect(win).toHaveAttribute('data-side', 'above')
  ;[at, area] = await Promise.all([boxOf(win), boxOf(graph(page))])
  expect(at.y + at.height).toBeLessThanOrEqual(area.y)
  expect(at.y).toBeGreaterThanOrEqual(0)
  // With no room above (a lower window, where the graph cannot scroll far enough down): inside
  // the plot, on the side away from the pointer.
  await page.setViewportSize({ width: 800, height: 420 })
  await page.mouse.move(0, 0)
  await page.evaluate(() => scrollTo(0, document.documentElement.scrollHeight))
  await pointAt(page, 0.25)
  await expect(win).toHaveAttribute('data-side', 'inside')
  const inside = await boxOf(plot(page))
  at = await boxOf(win)
  expect(at.x).toBeGreaterThan(inside.x + inside.width / 2)
  expect(at.x + at.width).toBeLessThanOrEqual(inside.x + inside.width)
  expect(errors).toEqual([])
})

test('a date asks below with its index, again while its column has no values, until it has', async ({
  page,
  baseURL,
  errors,
}) => {
  test.setTimeout(90_000)
  const asked = watch(page)
  await open(page, baseURL, CONDOR, 30)
  const date = page.getByTestId('payoff-date')
  await date.focus()
  for (let i = 0; i < 30; i++) await page.keyboard.press('ArrowRight')
  await expect
    .poll(() => asked.filter((a) => a.path === 'below' && a.body.shown === 30).length)
    .toBeGreaterThan(0)
  const first = asked.find((a) => a.path === 'below' && a.body.shown === 30)!
  expect(first.body).toMatchObject({ dates: 61, expiration: FIRST, model: 'market_implied' })
  // The date's own probability comes: asked again until its quotes are there. With three
  // engines and their backends at once (load 3.4) the first fit of the smiles around a date took
  // more than 20 s once in WebKit, 2026-12-10; alone it took a few seconds.
  await pointAt(page, 0.5)
  await datedShown(page)
  // Without a shift the date's line asks no grid with a shift.
  expect(asked.filter((a) => a.path === 'grid' && a.body.shift !== 0)).toEqual([])
  expect(errors).toEqual([])
})

test('a shift asks a grid with it; the model of the switch asks below of its own', async ({
  page,
  baseURL,
  errors,
}) => {
  const asked = watch(page)
  await open(page, baseURL, CONDOR, 30)
  const shift = page.getByTestId('payoff-shift')
  await shift.focus()
  for (let i = 0; i < 3; i++) await page.keyboard.press('ArrowRight')
  await expect.poll(() => asked.some((a) => a.path === 'grid' && a.body.shift === 3)).toBe(true)
  await pointAt(page, 0.5)
  await expect(windowLines(page).nth(1).locator('.name')).toHaveText('Selected date, IV +3 pts')
  await page.getByTestId('model-tastytrade_replica').click()
  await expect
    .poll(
      () => asked.find((a) => a.path === 'below' && a.body.model === 'tastytrade_replica')?.body,
    )
    .toMatchObject({ dates: 1, shown: 0, expiration: FIRST })
  await pointAt(page, 0.5)
  await expect(pointerWindow(page).locator('.model')).toHaveText('Platform replica')
  expect(errors).toEqual([])
})

test('a double click or Delete takes the range and the shift back to their default', async ({
  page,
  baseURL,
  errors,
}) => {
  // WP-1.7S, S2: the range to auto and the shift to none; Reset stays for all three.
  await open(page, baseURL, CONDOR, 30)
  const range = page.getByTestId('payoff-range')
  const shift = page.getByTestId('payoff-shift')
  await expect(range).toHaveAttribute('title', /A double click or Delete: auto$/)
  await expect(shift).toHaveAttribute('title', /A double click or Delete: none$/)
  // Beside a control its value alone, muted at its default (the owner, 2026-12-11); the words
  // with "auto" are its value for a screen reader.
  const rangeValue = payoff(page).locator('.value.range')
  const shiftValue = payoff(page).locator('.value.shift')
  await expect(rangeValue).toHaveText(/^(±\d+|−\d+\/\+\d+) %$/)
  await expect(rangeValue).toHaveClass(/default/)
  await expect(shiftValue).toHaveText('0 pts')
  await expect(shiftValue).toHaveClass(/default/)
  await range.focus()
  await page.keyboard.press('ArrowLeft')
  await expect(range).not.toHaveAttribute('aria-valuetext', /^auto/)
  await expect(rangeValue).not.toHaveClass(/default/)
  await page.keyboard.press('Delete')
  await expect(range).toHaveAttribute('aria-valuetext', /^auto/)
  await expect(rangeValue).toHaveClass(/default/)
  await page.keyboard.press('ArrowRight')
  await expect(range).not.toHaveAttribute('aria-valuetext', /^auto/)
  await range.dblclick()
  await expect(range).toHaveAttribute('aria-valuetext', /^auto/)

  await shift.focus()
  await page.keyboard.press('ArrowRight')
  await page.keyboard.press('ArrowRight')
  await expect(shift).toHaveAttribute('aria-valuetext', '+2 pts')
  await expect(shiftValue).toHaveText('+2 pts')
  await expect(shiftValue).not.toHaveClass(/default/)
  await page.keyboard.press('Delete')
  await expect(shift).toHaveAttribute('aria-valuetext', 'unchanged')
  await page.keyboard.press('ArrowLeft')
  await expect(shift).toHaveAttribute('aria-valuetext', '−1 pts')
  await shift.dblclick()
  await expect(shift).toHaveAttribute('aria-valuetext', 'unchanged')
  expect(errors).toEqual([])
})

test('a shift of its own per expiration marks its button, and goes back by a double click', async ({
  page,
  baseURL,
  errors,
}) => {
  // The owner, 2026-12-11: the button says that there is more behind the shift, and a double
  // click or Delete in the pop-up takes an expiration back to the shift for all.
  await open(page, baseURL, [option(-1, 6000, 'call', EARLIER), option(1, 6000, 'call')], -40)
  const button = page.getByTestId('payoff-shifts')
  await expect(button).not.toHaveClass(/own/)
  await button.click()
  const own = page.getByTestId(`payoff-shift-${EARLIER}`)
  await own.focus()
  await page.keyboard.press('ArrowLeft')
  await expect(own).toHaveAttribute('aria-valuetext', '−1 pts')
  await expect(button).toHaveClass(/own/)
  await expect(button).toHaveAttribute('title', /1 of 2 have a shift of their own$/)
  await page.keyboard.press('Delete')
  await expect(own).toHaveAttribute('aria-valuetext', 'as all, unchanged')
  await expect(button).not.toHaveClass(/own/)
  await page.keyboard.press('ArrowRight')
  await expect(own).toHaveAttribute('aria-valuetext', '+1 pts')
  await own.dblclick()
  await expect(own).toHaveAttribute('aria-valuetext', 'as all, unchanged')
  await expect(button).not.toHaveClass(/own/)
  expect(errors).toEqual([])
})

test('a hidden page asks nothing, and asks again once shown', async ({ page, baseURL, errors }) => {
  test.setTimeout(60_000)
  const asked = watch(page)
  await open(page, baseURL, CONDOR, 30)
  await hide(page, true)
  await page.waitForTimeout(500) // a question under way may still come back
  const hidden = asked.length
  await page.waitForTimeout(12_000) // past the refresh of below (10 s)
  expect(asked.length).toBe(hidden)
  await hide(page, false)
  await expect.poll(() => asked.length, { timeout: 20_000 }).toBeGreaterThan(hidden)
  expect(errors).toEqual([])
})

test('a drop of the stream mutes the panel and says why', async ({
  page,
  baseURL,
  control,
  errors,
}) => {
  test.setTimeout(60_000)
  await open(page, baseURL, CONDOR, 30)
  await control.dropStream(2)
  await expect(chip(page)).toHaveText('Not live: no stream')
  await expect(plot(page)).toHaveClass(/old/)
  // The badge stands over the plot's top left corner, and the pointer passes through it.
  const [badge, area] = [(await chip(page).boundingBox())!, (await plot(page).boundingBox())!]
  expect(badge.x).toBeGreaterThanOrEqual(area.x)
  expect(badge.y).toBeGreaterThanOrEqual(area.y)
  expect(badge.y + badge.height).toBeLessThan(area.y + area.height / 4)
  await page.mouse.move(badge.x + badge.width / 2, badge.y + badge.height / 2)
  await expect(page.getByTestId('payoff-pointer')).toBeVisible()
  await expect(price(page)).toHaveText(/^SPX /)
  await expect(chip(page)).toHaveCount(0, { timeout: 30_000 })
  await expect(plot(page)).not.toHaveClass(/old/)
  expect(errors).toEqual([])
})

test('the panel takes the rest of the right side, and the pointer moves nothing', async ({
  page,
  baseURL,
  errors,
}) => {
  await open(page, baseURL, CONDOR, 30)
  const right = page.getByRole('region', { name: 'Ticket, probabilities and payoff' })
  const ticketBox = (await page.getByTestId('ticket').boundingBox())!
  const before = (await plot(page).boundingBox())!
  const area = (await right.boundingBox())!
  // At 1440 by 900 the panel ends inside the right side: the window does not scroll.
  expect(before.y + before.height).toBeLessThanOrEqual(area.y + area.height)
  await pointAt(page, 0.3)
  await expect(pointerWindow(page)).toBeVisible()
  await expect(price(page)).toHaveText(/^SPX /)
  await pointAt(page, 0.8)
  expect(await plot(page).boundingBox()).toEqual(before)
  expect(await page.getByTestId('ticket').boundingBox()).toEqual(ticketBox)
  expect(errors).toEqual([])
})

// WB-10: between two prices of an answer the page reads straight across. What it shows there is
// compared with a fresh answer of the backend at that very price, for the same date and shift.
// The fresh question is asked beside the page's own, at the same moment (the page's request is
// held while both are asked): the fake's market moves, and a fresh answer asked a moment later
// differs by that move too (seen 2026-12-10: $1.81 on the line of now of the condor; $6.01 on the
// calendar's in Firefox; 0.27 to 0.32 points of the probability below, ten seconds on).
// The tolerances: the line at expiry of one expiration is exact between two prices whose step
// holds its strikes, up to the cents of the two answers ($0.02); a curve is cut by at most a step's
// square times its curvature over eight: $1 or a thousandth of the line's span; the probability
// below 0.2 points. Measured on 2026-12-10 in Chromium, with the fresh answer asked right after the
// page's: the condor's line at expiry $0.0044 at most, the calendar's $0.16; the lines of now and
// of the date $0.17 at most; the probability below 0.04 points at most.
for (const [name, legs, limit] of [
  ['an iron condor', CONDOR, 30],
  ['a calendar', [option(-1, 6000, 'call', EARLIER), option(1, 6000, 'call')], -40],
] as const) {
  test(`between two prices the page shows the backend's answer at that price: ${name}`, async ({
    page,
    baseURL,
    errors,
  }) => {
    test.setTimeout(120_000)
    const { id } = await open(page, baseURL, [...legs], limit)
    const date = page.getByTestId('payoff-date')
    await date.focus()
    for (let i = 0; i < 20; i++) await page.keyboard.press('ArrowRight')
    await pointAt(page, 0.5)
    await datedShown(page)
    const origin = { origin: new URL(baseURL ?? '').origin }

    /** The page's next question of a route, held while the same question at `price` alone is
     * asked beside it; then what the page shows with its answer, and the fresh answer. */
    async function sameMoment(route: 'grid' | 'below', price: number) {
      let fresh: unknown = null
      const pattern = `**/api/tickets/*/${route}`
      const mine = (body: Record<string, unknown>) =>
        route === 'grid' ? body.shift === 0 : body.shown === 20
      await page.route(pattern, async (held) => {
        const body = held.request().postDataJSON() as Record<string, unknown>
        if (fresh !== null || !mine(body)) return held.continue()
        const [answer, other] = await Promise.all([
          held.fetch(),
          page.request.post(held.request().url(), {
            data: { ...body, low: price, high: price + 0.01, prices: 2 },
            headers: origin,
          }),
        ])
        expect(other.ok()).toBe(true)
        fresh = await other.json()
        await held.fulfill({ response: answer })
      })
      await expect.poll(() => fresh !== null, { timeout: 15_000 }).toBe(true)
      await page.unroute(pattern)
      await page.waitForTimeout(300) // the page reads its answer in the next frame
      return { shown: await values(page), fresh }
    }

    // How far each line reaches over the axis, for the tolerance of a curve.
    const axis = await page.request.post(`/api/tickets/${id}/grid`, {
      data: {
        low: Number(await graph(page).getAttribute('data-low')),
        high: Number(await graph(page).getAttribute('data-high')),
        prices: 121,
        dates: 61,
        shift: 0,
      },
      headers: origin,
    })
    const rows = ((await axis.json()) as { values: number[][] }).values
    const spanOf = (row: number) => Math.max(...rows[row]) - Math.min(...rows[row])
    const tolerance = (row: number) => Math.max(1, 0.001 * spanOf(row))

    for (const part of [0.37, 0.52, 0.61]) {
      await pointAt(page, part)
      const price = (await values(page)).price
      const { shown, fresh } = await sameMoment('grid', price)
      expect(shown.price).toBe(price)
      const grid = fresh as { values: number[][] }
      const at = (row: number) => grid.values[row][0]
      if (name === 'an iron condor')
        expect(Math.abs(shown.expiry! - at(60))).toBeLessThanOrEqual(0.02)
      else expect(Math.abs(shown.expiry! - at(60))).toBeLessThanOrEqual(tolerance(60))
      expect(Math.abs(shown.now! - at(0))).toBeLessThanOrEqual(tolerance(0))
      expect(Math.abs(shown.date! - at(20))).toBeLessThanOrEqual(tolerance(20))
    }
    for (const part of [0.37, 0.61]) {
      await pointAt(page, part)
      const price = (await values(page)).price
      const { shown, fresh } = await sameMoment('below', price)
      const columns = (fresh as { columns: { values: number[] | null }[] }).columns
      expect(Math.abs(shown.belowExpiry! - columns[60].values![0])).toBeLessThanOrEqual(0.2)
      expect(Math.abs(shown.belowDate! - columns[20].values![0])).toBeLessThanOrEqual(0.2)
    }
    expect(errors).toEqual([])
  })
}

// The two rows of controls on a narrower panel (WP-1.7S, S2; the owner's look, 2026-12-11): at
// 800 by 560 the range, the levels and the shift stand in one row; at 1024 by 600 (a panel of
// 462 px) the range and the shift share a row, the shift named "IV", and the levels take a row of
// their own.
for (const [width, height, levelsBelow] of [
  [1024, 600, true],
  [800, 560, false],
] as const) {
  test.describe(`at ${width} by ${height}`, () => {
    test.use({ viewport: { width, height } })

    test('the controls wrap whole, and the levels fit their row', async ({
      page,
      baseURL,
      errors,
    }) => {
      await open(page, baseURL, CONDOR, 30)
      await expect(levels(page)).toHaveText(/^BE 5,870\.00 \/ 6,130\.00 · EM ±/)
      expect(await levels(page).evaluate((e) => e.scrollWidth <= e.clientWidth)).toBe(true)
      const panel = (await payoff(page).boundingBox())!
      const boxes = await Promise.all(
        ['payoff-date', 'payoff-range', 'payoff-shift', 'payoff-shifts'].map(
          async (id) => (await page.getByTestId(id).boundingBox())!,
        ),
      )
      for (const box of boxes) {
        expect(box.x).toBeGreaterThanOrEqual(panel.x)
        expect(box.x + box.width).toBeLessThanOrEqual(panel.x + panel.width)
      }
      const [, range, shift] = boxes
      const middle = (box: { y: number; height: number }) => box.y + box.height / 2
      // The range and the shift share a row.
      expect(Math.abs(middle(range) - middle(shift))).toBeLessThan(4)
      const at = (await levels(page).boundingBox())!
      if (levelsBelow) {
        expect(at.y).toBeGreaterThanOrEqual(range.y + range.height)
        await expect(payoff(page).locator('.long')).toBeHidden() // "IV" alone
      } else {
        expect(Math.abs(middle(at) - middle(range))).toBeLessThan(4)
        await expect(payoff(page).locator('.long')).toBeVisible() // "IV shift"
      }
      expect(errors).toEqual([])
    })
  })
}

// The panels the person collapses (WP-1.7S, S5 changed; decided 2026-12-13, owner, in place of
// the tabs of 2026-12-12): the ticket to its name row and figures, the probabilities to their
// switch where they stand under the ticket, the payoff to its date's row. The choice is kept.
const panelOf = (page: Page, name: 'ticket' | 'probabilities' | 'payoff') => page.getByTestId(name)
const collapseOf = (page: Page, name: 'ticket' | 'probabilities' | 'payoff') =>
  panelOf(page, name).getByTestId('collapse')
const right = (page: Page) => page.getByRole('region', { name: 'Ticket, probabilities and payoff' })
/** Whether the page and the right side scroll. */
const scrolls = (page: Page) =>
  right(page).evaluate((side) => [
    document.documentElement.scrollHeight > innerHeight,
    side.scrollHeight > side.clientHeight,
  ])

test.describe('the panels collapse at 1024 by 600', () => {
  test.use({ viewport: { width: 1024, height: 600 } })

  test('each panel collapses and opens, and the choice is kept', async ({
    page,
    baseURL,
    errors,
  }) => {
    await open(page, baseURL, CONDOR, 30)
    // Nothing collapsed: the payoff begins below the fold, and the side scrolls to it.
    expect(await scrolls(page)).toEqual([false, true])
    for (const name of ['ticket', 'probabilities', 'payoff'] as const) {
      await expect(collapseOf(page, name)).toHaveAttribute('aria-expanded', 'true')
    }
    // The ticket keeps its name row and its figures (POP leads, PRB-01); the legs hide.
    await collapseOf(page, 'ticket').click()
    await expect(collapseOf(page, 'ticket')).toHaveAttribute('aria-expanded', 'false')
    await expect(collapseOf(page, 'ticket')).toHaveAccessibleName('Expand the ticket')
    await expect(panelOf(page, 'ticket').getByLabel('Legs of the ticket')).toBeHidden()
    await expect(panelOf(page, 'ticket').getByTestId('ticket-more')).toBeHidden()
    await expect(page.getByTestId('ticket-totals')).toBeVisible()
    // The probabilities keep their switch.
    await collapseOf(page, 'probabilities').click()
    await expect(page.getByTestId('model-market_implied')).toBeVisible()
    await expect(panelOf(page, 'probabilities').locator('.levels')).toBeHidden()
    // Both collapsed: the payoff fits the side, nothing scrolls.
    expect(await scrolls(page)).toEqual([false, false])
    expect((await plot(page).boundingBox())!.height).toBeGreaterThanOrEqual(200)
    // Kept in the browser.
    await page.reload()
    await expect(collapseOf(page, 'ticket')).toHaveAttribute('aria-expanded', 'false')
    await expect(collapseOf(page, 'probabilities')).toHaveAttribute('aria-expanded', 'false')
    await expect(collapseOf(page, 'payoff')).toHaveAttribute('aria-expanded', 'true')
    // The payoff keeps its date's row; the stacked probabilities, opened, fill the rest of the side
    // (178 px here, scrolling inside).
    await collapseOf(page, 'probabilities').click()
    await collapseOf(page, 'payoff').click()
    await expect(page.getByTestId('payoff-date')).toBeVisible()
    await expect(plot(page)).toBeHidden()
    expect(await scrolls(page)).toEqual([false, false])
    const [side, panel, row] = await Promise.all(
      [right(page), panelOf(page, 'probabilities'), payoff(page)].map(
        async (one) => (await one.boundingBox())!,
      ),
    )
    // The collapsed payoff ends the side, right under the probabilities and their gap.
    expect(Math.abs(row.y + row.height - (side.y + side.height))).toBeLessThan(2)
    expect(Math.abs(panel.y + panel.height + 6 - row.y)).toBeLessThan(2)
    // All open again.
    await collapseOf(page, 'payoff').click()
    await collapseOf(page, 'ticket').click()
    await expect(plot(page)).toBeAttached()
    await expect(panelOf(page, 'ticket').getByLabel('Legs of the ticket')).toBeVisible()
    expect(errors).toEqual([])
  })

  test('a refused click in the chain is said in the line of a collapsed ticket', async ({
    page,
    baseURL,
  }) => {
    // The line under the legs stays while it holds a word, also with the payoff collapsed.
    await open(page, baseURL, CONDOR, 30)
    await collapseOf(page, 'ticket').click()
    await collapseOf(page, 'payoff').click()
    await page.route('**/api/tickets/*', async (route) => {
      if (route.request().method() !== 'PUT') return route.continue()
      await route.fulfill({
        status: 422,
        json: { code: 'invalid', message: 'two legs of one contract: add their quantities' },
      })
    })
    await page
      .getByTestId('chain-grid')
      .locator('[data-col="call.bid"]')
      .filter({ hasText: /^\d+\.\d\d$/ })
      .first()
      .click()
    const said = page.getByTestId('ticket-said')
    await expect(said).toContainText('The ticket was not changed: two legs of one contract')
    await expect(said).toHaveRole('alert')
    await expect(panelOf(page, 'ticket').getByLabel('Legs of the ticket')).toBeHidden()
    await page
      .getByTestId('ticket-more')
      .getByRole('button', { name: 'Close', exact: true })
      .click()
    await expect(said).toHaveCount(0)
    await expect(page.getByTestId('ticket-more')).toBeHidden()
  })

  test('the legs out of view are counted again when the ticket opens again', async ({
    page,
    baseURL,
    errors,
  }) => {
    const five = [...CONDOR, option(1, 5700, 'put')]
    const { api, id } = await open(page, baseURL, five, 30)
    const more = page.getByTestId('ticket-more')
    await expect(more).toContainText('▼ 1 more')
    // A leg comes while the legs are hidden.
    await collapseOf(page, 'ticket').click()
    await api.replace(await api.ticket(id!), [...five, option(1, 6300, 'call')])
    await expect(graph(page)).toHaveAttribute('data-revision', '2')
    await collapseOf(page, 'ticket').click()
    await expect(more).toContainText('▼ 2 more')
    expect(errors).toEqual([])
  })
})

test('beside the ticket the probabilities do not collapse, and a kept collapse does nothing there', async ({
  page,
  baseURL,
  errors,
}) => {
  // Beside the ticket collapsing frees no height (the owner, 2026-12-13).
  await page.addInitScript(() =>
    localStorage.setItem('s3t.workbench.collapsed', '{"probabilities":true}'),
  )
  await open(page, baseURL, CONDOR, 30)
  await expect(collapseOf(page, 'probabilities')).toBeHidden()
  await expect(panelOf(page, 'probabilities').locator('.levels')).toBeVisible()
  // The same choice acts where they stand under the ticket.
  await page.setViewportSize({ width: 1024, height: 600 })
  await expect(collapseOf(page, 'probabilities')).toHaveAttribute('aria-expanded', 'false')
  await expect(panelOf(page, 'probabilities').locator('.levels')).toBeHidden()
  expect(errors).toEqual([])
})
