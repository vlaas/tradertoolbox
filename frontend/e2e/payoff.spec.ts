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
/** A refusal said in the badge. */
const refusal = (page: Page): Locator =>
  chip(page).filter({ hasText: /refused|cannot be valued|not answered/ })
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
  // The date's slider takes the room of its row: between it and Graph | Table stands its value
  // alone, 190 px, and two gaps (the owner, 2026-12-11; the views since part B).
  const [slider, views] = await Promise.all([
    page.getByTestId('payoff-date').boundingBox(),
    page.getByTestId('payoff-view-graph').boundingBox(),
  ])
  expect(views!.x - (slider!.x + slider!.width)).toBeLessThan(190 + 2 * 16 + 1)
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
  // A question in flight when the ticket was changed from outside may be refused (the race of part
  // A, mended in the tests with part B: `raced` in app.ts); once the page knows the new revision,
  // no refusal stays said.
  await expect(refusal(page)).toHaveCount(0)
  // Every leg out: no payoff, nothing asked.
  ticket = await api.replace(
    ticket,
    CONDOR.map((leg) => ({ ...leg, out: true })),
  )
  await expect(chip(page)).toHaveText('No leg counts: the ticket has no payoff')
  const before = asked.length
  await page.waitForTimeout(2000)
  expect(asked.length).toBe(before)
  await expect(refusal(page)).toHaveCount(0)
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

// ------------------------------------------------------------------ part B: the Table view
// WB-07, D7 (WP-1.7, part B; the plan of 2026-12-13): the profit and loss of the whole ticket by
// price and date, from the grid of the selected date's line. Its own legend line (UI-11).

const tableRegion = (page: Page): Locator => page.getByTestId('payoff-table')
const viewButton = (page: Page, view: 'graph' | 'table'): Locator =>
  page.getByTestId(`payoff-view-${view}`)

interface DrawnCell {
  text: string
  tint: string
  selected: boolean
}

interface DrawnTable {
  /** The first line of each head: "Price", "Move", "Now", "11-27", …, "Expiry". */
  heads: string[]
  /** The index of the grid's date of each date column. */
  dates: number[]
  /** px the table is wider than its region: it scrolls sideways. */
  sideways: number
  rows: { price: string; nearest: boolean; cells: DrawnCell[] }[]
}

/** The table as it is drawn. */
async function drawnTable(page: Page): Promise<DrawnTable | null> {
  return tableRegion(page).evaluate((region) => {
    const table = region.querySelector('table')
    if (table === null) return null
    return {
      heads: Array.from(table.querySelectorAll('thead th')).map(
        (th) => th.firstChild?.textContent?.trim() ?? '',
      ),
      dates: Array.from(table.querySelectorAll('thead th[data-index]')).map((th) =>
        Number(th.getAttribute('data-index')),
      ),
      sideways: region.scrollWidth - region.clientWidth,
      rows: Array.from(table.querySelectorAll('tbody tr')).map((tr) => ({
        price: tr.querySelector('th')?.textContent ?? '',
        nearest: tr.classList.contains('nearest'),
        cells: Array.from(tr.querySelectorAll('td.cell')).map((td) => ({
          text: td.textContent ?? '',
          tint: Array.from(td.classList).find((c) => /^[pl][1-5]$/.test(c)) ?? '',
          selected: td.classList.contains('selected'),
        })),
      })),
    }
  })
}

/** Whole dollars with a minus sign, as the table writes them. */
function dollarsText(value: number): string {
  const whole = Math.round(value)
  if (whole === 0) return '0'
  return `${whole < 0 ? '−' : ''}${Math.abs(whole).toLocaleString('en-US')}`
}

interface GridAnswer {
  prices: number[]
  values: number[][]
}

/** Whether the table drawn holds the values of `answer` at its rows and its dates. */
function holds(drawn: DrawnTable, answer: GridAnswer): boolean {
  const columns = drawn.dates
  return drawn.rows.every((row) => {
    const price = Number(row.price.replaceAll(',', ''))
    const i = answer.prices.findIndex((p) => Math.abs(p - price) < 1e-6)
    if (i < 0) return false
    return columns.every((c, j) => row.cells[j]?.text === dollarsText(answer.values[c][i]))
  })
}

test('the Table view lists the payoff by price and date from the answer, and is kept', async ({
  page,
  baseURL,
  errors,
}) => {
  const answers: GridAnswer[] = []
  page.on('response', (response) => {
    const path = new URL(response.url()).pathname
    if (!/\/api\/tickets\/[^/]+\/grid$/.test(path) || !response.ok()) return
    // A body is gone once the page is reloaded: those answers are not needed.
    void response
      .json()
      .then((json: GridAnswer) => answers.push(json))
      .catch(() => {})
  })
  await open(page, baseURL, CONDOR, 30)
  // The graph's summary for a screen reader names the Table view.
  await expect(graph(page).locator('p.sr-only')).toContainText(
    'The Table view lists the profit and loss by price and date.',
  )
  await viewButton(page, 'table').click()
  await expect(viewButton(page, 'table')).toHaveAttribute('aria-pressed', 'true')
  await expect(viewButton(page, 'graph')).toHaveAttribute('aria-pressed', 'false')
  await expect(graph(page)).toHaveCount(0)
  await expect(page.getByTestId('payoff-row').first()).toBeVisible()
  const drawn = (await drawnTable(page))!
  // Rows: 19 to 25, high to low, one step apart, on multiples of it (a round step of the grid's).
  expect(drawn.rows.length).toBeGreaterThanOrEqual(19)
  expect(drawn.rows.length).toBeLessThanOrEqual(25)
  const prices = drawn.rows.map((r) => Number(r.price.replaceAll(',', '')))
  const step = prices[0] - prices[1]
  expect([10, 12.5, 15, 20, 25, 30, 40, 50]).toContain(step)
  for (let i = 1; i < prices.length; i++) expect(prices[i - 1] - prices[i]).toBeCloseTo(step, 6)
  for (const p of prices) expect(Math.abs(p / step - Math.round(p / step))).toBeLessThan(1e-9)
  expect(drawn.rows.filter((r) => r.nearest)).toHaveLength(1)
  // Columns: the price, the move, then as many dates as the width holds (the owner's look of part
  // B), evenly spaced from now to the expiry, without a scroll sideways; the price and the move
  // take only their width. The selected date (now, at first) is one of them, marked.
  const dates = drawn.dates.length
  expect(dates).toBeGreaterThanOrEqual(9)
  expect(drawn.heads.slice(0, 3)).toEqual(['Price', 'Move', 'Now'])
  expect(drawn.heads.at(-1)).toBe('Expiry')
  for (const head of drawn.heads.slice(3, -1)) expect(head).toMatch(/^\d\d-\d\d$/)
  expect(drawn.dates[0]).toBe(0)
  expect(drawn.dates.at(-1)).toBe(60)
  const selectedHead = tableRegion(page).locator('thead th.selected')
  await expect(selectedHead).toHaveAttribute('title', /^The selected date: now, /)
  await expect(selectedHead).toHaveAttribute('data-index', '0')
  expect(drawn.sideways).toBeLessThanOrEqual(0)
  const narrow = await tableRegion(page)
    .locator('thead th.price, thead th.move')
    .evaluateAll((heads) => heads.map((h) => h.getBoundingClientRect().width))
  for (const w of narrow) expect(w).toBeLessThan(80)
  // The cells are the backend's: the values of an answer at its prices, in whole dollars.
  await expect
    .poll(async () => {
      const now = await drawnTable(page)
      return now !== null && answers.some((answer) => holds(now, answer))
    })
    .toBe(true)
  // The tints by size against the largest, −7,000 at expiry: the maximum profit 3/5 of it.
  const flat = drawn.rows.find((r) => ['5,950', '6,000', '6,050'].includes(r.price))!
  expect(flat.cells.at(-1)).toEqual({ text: '3,000', tint: 'p3', selected: false })
  const top = drawn.rows[0]
  expect(top.cells.at(-1)).toEqual({ text: '−7,000', tint: 'l5', selected: false })
  // Its legend line (UI-11): what the tints and edges say, the shift, the unit.
  const legend = page.getByTestId('payoff-legend')
  await expect(legend).toContainText('profit')
  await expect(legend).toContainText('nearest the price')
  await expect(legend).toContainText('IV unchanged')
  await expect(legend).toContainText('dollars, whole ticket')
  // As the date moves it takes the place of the nearest date between, in their order, and no
  // column moves (the owner, 2026-12-13: added among the dates it shifted the columns after it).
  const places = () =>
    tableRegion(page)
      .locator('thead th')
      .evaluateAll((heads) => heads.map((h) => Math.round(h.getBoundingClientRect().x)))
  const before = await places()
  await page.getByTestId('payoff-date').focus()
  for (let i = 0; i < 3; i++) {
    await page.keyboard.press('ArrowRight')
    await expect(selectedHead).toHaveAttribute('data-index', String(i + 1))
    expect(await places()).toEqual(before)
    const order = (await drawnTable(page))!.dates
    expect([...order].sort((a, b) => a - b)).toEqual(order)
  }
  await expect(selectedHead).toHaveCount(1)
  await expect(selectedHead).toHaveAttribute('title', /^The selected date: \d{4}-\d\d-\d\d /)
  await expect(tableRegion(page).locator('thead th')).toHaveCount(dates + 2)
  await expect(tableRegion(page).locator('tbody tr').first().locator('td.selected')).toHaveCount(1)
  expect((await drawnTable(page))!.sideways).toBeLessThanOrEqual(0)
  // A shift: the table reads the shifted grid, and its legend says so.
  const shift = page.getByTestId('payoff-shift')
  await shift.focus()
  for (let i = 0; i < 3; i++) await page.keyboard.press('ArrowRight')
  await expect(legend).toContainText('IV +3 pts')
  // Kept in the browser. Maximised the table is wider: more dates.
  await page.reload()
  await expect(viewButton(page, 'table')).toHaveAttribute('aria-pressed', 'true')
  await expect(page.getByTestId('payoff-row').first()).toBeVisible()
  await page.getByTestId('payoff-maximise').click()
  await expect
    .poll(async () => (await drawnTable(page))?.dates.length ?? 0)
    .toBeGreaterThan(dates + 5)
  expect((await drawnTable(page))!.sideways).toBeLessThanOrEqual(0)
  await page.getByTestId('payoff-maximise').click()
  await viewButton(page, 'graph').click()
  await expect(graph(page)).toBeVisible()
  expect(errors).toEqual([])
})

test('the table writes only the cells whose text or tint changed', async ({
  page,
  baseURL,
  errors,
}) => {
  // The many cells of WebKit (WP-1.5, part 2). From one answer to the next the fake market moves the
  // line of now; the condor's line at expiry (an entered limit) stays, so its column is not written.
  test.setTimeout(90_000)
  await open(page, baseURL, CONDOR, 30)
  await viewButton(page, 'table').click()
  await expect(page.getByTestId('payoff-row').first()).toBeVisible()
  const answered = async () => Number(await tableRegion(page).getAttribute('data-answered'))
  let changed = 0
  for (let round = 0; round < 4 && changed === 0; round++) {
    const start = await answered()
    await tableRegion(page).evaluate((region) => {
      const table = region.querySelector('table')!
      const cells = () => {
        const out: Record<string, string> = {}
        for (const tr of Array.from(table.querySelectorAll('tbody tr'))) {
          const price = tr.querySelector('th')?.textContent ?? ''
          Array.from(tr.querySelectorAll('td')).forEach((td, j) => {
            out[`${price}|${j}`] = `${td.className}|${td.textContent}`
          })
        }
        return out
      }
      const records: MutationRecord[] = []
      const observer = new MutationObserver((list) => records.push(...list))
      observer.observe(table, {
        subtree: true,
        childList: true,
        characterData: true,
        attributes: true,
      })
      ;(window as unknown as { written: unknown }).written = {
        observer,
        records,
        before: cells(),
        cells,
      }
    })
    await expect.poll(answered, { timeout: 20_000 }).toBeGreaterThan(start)
    await page.waitForTimeout(300)
    const result = await tableRegion(page).evaluate(() => {
      const w = (
        window as unknown as {
          written: {
            observer: MutationObserver
            records: MutationRecord[]
            before: Record<string, string>
            cells: () => Record<string, string>
          }
        }
      ).written
      w.observer.disconnect()
      const after = w.cells()
      const keyOf = (node: Node): string | null => {
        const element = node.nodeType === Node.TEXT_NODE ? node.parentElement : (node as Element)
        const td = element?.closest('td')
        const tr = td?.closest('tr')
        if (!td || !tr) return null
        const price = tr.querySelector('th')?.textContent ?? ''
        return `${price}|${Array.from(tr.querySelectorAll('td')).indexOf(td)}`
      }
      const written = new Set<string>()
      for (const r of w.records) {
        const key = keyOf(r.target)
        if (key !== null) written.add(key)
      }
      const columns = Math.max(...Object.keys(after).map((k) => Number(k.split('|')[1])))
      const same = [...written].filter((k) => k in w.before && w.before[k] === after[k])
      const changedCells = Object.keys(after).filter(
        (k) => k in w.before && w.before[k] !== after[k],
      )
      return {
        same,
        changed: changedCells.length,
        expiry: [...written].filter((k) => Number(k.split('|')[1]) === columns).length,
        written: written.size,
      }
    })
    // No cell is written whose text and tint stayed; the column at expiry is not written.
    expect(result.same).toEqual([])
    expect(result.expiry).toBe(0)
    expect(result.written).toBeLessThanOrEqual(result.changed)
    changed = result.changed
  }
  expect(changed).toBeGreaterThan(0)
  expect(errors).toEqual([])
})

test('without a ticket the Table view says so in its line', async ({ page, baseURL, errors }) => {
  await open(page, baseURL)
  await viewButton(page, 'table').click()
  await expect(page.getByTestId('payoff-table-view').getByTestId('payoff-state')).toHaveText(
    'No ticket: a click on a bid or an ask in the chain makes one',
  )
  await expect(tableRegion(page)).toContainText('The payoff table has no answer yet.')
  expect(errors).toEqual([])
})

// ------------------------------------------------------------------ part B: maximised
// WB-07, D8 (WP-1.7, part B; the plan of 2026-12-13): `payoff=max` in the address; the chain, the
// divider and the top of the right side hidden; the ticket's figures and the switch of the models
// above the payoff; the pointer window inside the plot; Esc returns.

const maximiseButton = (page: Page): Locator => page.getByTestId('payoff-maximise')
const strip = (page: Page): Locator => page.getByTestId('payoff-strip')
const pageScrolls = (page: Page) =>
  page.evaluate(() => document.documentElement.scrollHeight > innerHeight)

test('maximised by its button and from the address; Esc returns after the pointer and a pop-up', async ({
  page,
  baseURL,
  errors,
}) => {
  await open(page, baseURL, CONDOR, 30)
  const chain = page.getByTestId('chain-grid')
  await chain.evaluate((grid) => (grid.scrollTop += 300))
  await page.waitForTimeout(500)
  const scrolled = await chain.evaluate((grid) => grid.scrollTop)
  await maximiseButton(page).click()
  await expect(maximiseButton(page)).toHaveAttribute('aria-pressed', 'true')
  expect(page.url()).toContain('payoff=max')
  await expect(chain).toBeHidden()
  await expect(page.getByTestId('ticket')).toBeHidden()
  await expect(page.getByTestId('probabilities')).toBeHidden()
  await expect(strip(page).getByTestId('ticket-totals')).toBeVisible()
  await expect(strip(page).getByTestId('number-market_implied-POP')).toHaveText(/\d+\.\d %/)
  // The payoff fills the area: the page does not scroll, and the plot is taller.
  expect(await pageScrolls(page)).toBe(false)
  expect((await plot(page).boundingBox())!.height).toBeGreaterThan(550)
  // No collapse while maximised.
  await expect(payoff(page).getByTestId('collapse')).toHaveCount(0)

  // Esc takes the pointer away first, then the pinned window, then closes a pop-up; only then it
  // returns.
  await plot(page).focus()
  await page.keyboard.press('ArrowRight')
  await expect(pointerWindow(page)).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(pointerWindow(page)).toBeHidden()
  await expect(maximiseButton(page)).toHaveAttribute('aria-pressed', 'true')
  await pointAt(page, 0.5)
  await plot(page).click()
  await expect(pointerWindow(page)).toHaveAttribute('data-pinned', 'true')
  await page.keyboard.press('Escape')
  await expect(pointerWindow(page)).toBeHidden()
  await expect(maximiseButton(page)).toHaveAttribute('aria-pressed', 'true')
  await payoff(page).getByRole('button', { name: 'About Payoff' }).click()
  await expect(page.getByRole('region', { name: 'About Payoff' })).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(page.getByRole('region', { name: 'About Payoff' })).toBeHidden()
  await expect(maximiseButton(page)).toHaveAttribute('aria-pressed', 'true')
  await page.mouse.move(0, 0)
  await page.keyboard.press('Escape')
  await expect(maximiseButton(page)).toHaveAttribute('aria-pressed', 'false')
  await expect(maximiseButton(page)).toBeFocused()
  expect(page.url()).not.toContain('payoff=max')
  // Back as it was: the chain where it was scrolled to, the ticket, no strip.
  await expect(chain).toBeVisible()
  expect(await chain.evaluate((grid) => grid.scrollTop)).toBe(scrolled)
  await expect(page.getByTestId('ticket')).toBeVisible()
  await expect(strip(page)).toHaveCount(0)

  // From the address.
  await page.goto('/#/workbench?symbol=SPX&payoff=max')
  await page.reload()
  await expect(maximiseButton(page)).toHaveAttribute('aria-pressed', 'true')
  await expect(strip(page)).toBeVisible()
  await expect(page.getByTestId('chain-grid')).toBeHidden()
  expect(errors).toEqual([])
})

test('maximised, the switch of the models is in the strip, the window inside the plot on a side', async ({
  page,
  baseURL,
  errors,
}) => {
  const asked = watch(page)
  await open(page, baseURL, CONDOR, 30)
  await maximiseButton(page).click()
  await expect(strip(page)).toBeVisible()
  // The window stands inside the plot on the left, wherever the pointer is (the owner's look of
  // part B, 2026-12-13); pinned, its button moves it to the right, and the choice is kept.
  const win = pointerWindow(page)
  const inside = (await plot(page).boundingBox())!
  for (const part of [0.2, 0.8]) {
    await pointAt(page, part)
    await expect(win).toHaveAttribute('data-side', 'inside')
    const at = (await win.boundingBox())!
    expect(at.x).toBeGreaterThanOrEqual(inside.x)
    expect(at.x).toBeLessThan(inside.x + inside.width / 2)
    expect(at.y).toBeGreaterThanOrEqual(inside.y)
  }
  await expect(page.getByTestId('payoff-window-side')).toHaveCount(0)
  await plot(page).click()
  await expect(win).toHaveAttribute('data-pinned', 'true')
  const side = page.getByTestId('payoff-window-side')
  await expect(side).toHaveAccessibleName('Move the values to the right of the graph')
  await side.click()
  await expect(win).toHaveAttribute('data-pinned', 'true')
  await expect
    .poll(async () => (await win.boundingBox())!.x)
    .toBeGreaterThan(inside.x + inside.width / 2)
  let at = (await win.boundingBox())!
  expect(at.x + at.width).toBeLessThanOrEqual(inside.x + inside.width)
  await expect(side).toHaveAccessibleName('Move the values to the left of the graph')
  await page.keyboard.press('Escape')
  await page.reload()
  await expect(strip(page)).toBeVisible()
  // The pointer reads a grid: point once the first has come.
  await expect(graph(page)).toHaveAttribute('data-revision', /\d+/)
  await pointAt(page, 0.8)
  await expect(win).toHaveAttribute('data-side', 'inside')
  at = (await win.boundingBox())!
  expect(at.x).toBeGreaterThan(inside.x + inside.width / 2)
  // The switch of the models: the same model as the probabilities panel's.
  await strip(page).getByTestId('model-tastytrade_replica').click()
  await expect(strip(page).getByTestId('model-tastytrade_replica')).toHaveAttribute(
    'aria-pressed',
    'true',
  )
  await expect
    .poll(() => asked.some((a) => a.path === 'below' && a.body.model === 'tastytrade_replica'))
    .toBe(true)
  await expect(strip(page).getByTestId('number-tastytrade_replica-POP')).toBeVisible()
  await maximiseButton(page).click()
  await expect(
    page.getByTestId('probabilities').getByTestId('model-tastytrade_replica'),
  ).toHaveAttribute('aria-pressed', 'true')
  // Back to the market-implied model, as the tests after this one expect it.
  await page.getByTestId('model-market_implied').click()
  expect(errors).toEqual([])
})

test.describe('maximised at 1024 by 600', () => {
  test.use({ viewport: { width: 1024, height: 600 } })

  test('a collapsed payoff opens maximised, and is collapsed again after', async ({
    page,
    baseURL,
    errors,
  }) => {
    await open(page, baseURL, CONDOR, 30)
    await collapseOf(page, 'payoff').click()
    await expect(graph(page)).toBeHidden()
    await maximiseButton(page).click()
    await expect(graph(page)).toBeVisible()
    await expect(payoff(page).getByTestId('collapse')).toHaveCount(0)
    expect(await pageScrolls(page)).toBe(false)
    await maximiseButton(page).click()
    await expect(collapseOf(page, 'payoff')).toHaveAttribute('aria-expanded', 'false')
    await expect(graph(page)).toBeHidden()
    expect(errors).toEqual([])
  })

  test("maximised, the ticket's word to the user is said in the badge", async ({
    page,
    baseURL,
    errors,
  }) => {
    // The ticket is hidden: a word that comes, or stands, is said in the payoff's badge (as the
    // tabs of S5 had it), read out at once; its close is the ticket's.
    await open(page, baseURL, CONDOR, 30)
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
    await expect(page.getByTestId('ticket-said')).toContainText('The ticket was not changed')
    await maximiseButton(page).click()
    const said = page.getByTestId('payoff-said')
    await expect(said).toContainText('The ticket was not changed: two legs of one contract')
    await expect(said).toHaveRole('alert')
    await payoff(page).getByRole('button', { name: 'Close the message of the ticket' }).click()
    await expect(said).toHaveCount(0)
    await maximiseButton(page).click()
    await expect(page.getByTestId('ticket-said')).toHaveCount(0)
    // The refused PUT is the browser's error of the console, by design of the test.
    expect(errors.filter((e) => !/status of 422/.test(e))).toEqual([])
  })
})

// The date's row (the plan of part B, 2026-12-13): Graph, Table and maximise as icons beside the
// date, which keeps one line and a slider of 80 px or more; narrow, Reset is "↺" and the date short.
for (const [width, height, narrow] of [
  [1440, 900, false],
  [1024, 600, true],
  [800, 560, false],
] as const) {
  test.describe(`the date's row at ${width} by ${height}`, () => {
    test.use({ viewport: { width, height } })

    test('is one line with its slider, and maximised the page does not scroll', async ({
      page,
      baseURL,
      errors,
    }) => {
      await open(page, baseURL, CONDOR, 30)
      const row = payoff(page).locator('.row.first')
      for (const id of ['payoff-date', 'payoff-view-graph', 'payoff-maximise', 'collapse']) {
        const box = (await row.getByTestId(id).boundingBox())!
        const line = (await row.boundingBox())!
        expect(box.y).toBeGreaterThanOrEqual(line.y - 1)
        expect(box.y + box.height).toBeLessThanOrEqual(line.y + line.height + 1)
      }
      expect((await page.getByTestId('payoff-date').boundingBox())!.width).toBeGreaterThanOrEqual(
        80,
      )
      const reset = payoff(page).getByRole('button', { name: 'Reset' })
      await expect(reset).toHaveText(narrow ? '↺' : 'Reset', { useInnerText: true })
      await page.getByTestId('payoff-date').focus()
      await page.keyboard.press('ArrowRight')
      await expect(row.locator('.value.date')).toHaveAttribute('title', / ET · /)
      await expect(row.locator('.value.date')).toHaveText(
        narrow ? /^\d\d-\d\d \d\d:\d\d · \d+\.\d d$/ : /^\d{4}-\d\d-\d\d \d\d:\d\d ET · /,
        { useInnerText: true },
      )
      // The range and the shift grow with the room, and keep 96 px at least (the owner's look of
      // part B, 2026-12-13).
      const sliders = () =>
        Promise.all(
          ['payoff-range', 'payoff-shift'].map(
            async (id) => (await page.getByTestId(id).boundingBox())!.width,
          ),
        )
      const before = await sliders()
      for (const w of before) expect(w).toBeGreaterThanOrEqual(96)
      // Each name of the row keeps one line.
      for (const name of await payoff(page).locator('.row.second .control > .muted').all()) {
        expect((await name.boundingBox())!.height).toBeLessThan(20)
      }
      await maximiseButton(page).click()
      await expect(strip(page)).toBeVisible()
      expect(await pageScrolls(page)).toBe(false)
      expect((await plot(page).boundingBox())!.height).toBeGreaterThanOrEqual(250)
      const after = await sliders()
      for (const [i, w] of after.entries()) {
        if (width > 800) expect(w).toBeGreaterThan(before[i])
        else expect(w).toBeGreaterThanOrEqual(before[i] - 1)
      }
      expect(errors).toEqual([])
    })
  })
}
