import type { Locator, Page, Route } from '@playwright/test'
import { Api, expect, heldTopics, hide, type Leg, logIn, streamSymbol, test } from './app.ts'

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

/** How long the first probability of a newly selected date may take: its quotes are asked and its
 * smiles fitted first. The backend has it after about 2 s since WP-1.7R, part 1b (45 s were allowed
 * until part 3a, which hid that it took 32). */
const DATED_MS = 10_000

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

/** The auto range has come to rest. While a page opens it moves twice: from the strikes alone, before the
 * expected move has come, then with the first values of that (seen 2026-12-17: −5/+4 %, ±12 %, ±10 %).
 * A pointer set or a table read in between is of another range. */
async function rested(page: Page): Promise<void> {
  await expect(levels(page)).toHaveText(/EM ±/)
  const low = () => graph(page).getAttribute('data-low')
  await expect
    .poll(async () => {
      const before = await low()
      await page.waitForTimeout(300)
      return (await low()) === before
    })
    .toBe(true)
}

/** The workbench of a symbol, from no ticket; with `legs`, a working ticket of them, with the limit
 * given, made and selected first, and its first grid waited for. */
async function open(
  page: Page,
  baseURL: string | undefined,
  legs?: Leg[],
  limit?: number,
  symbol = 'SPX',
) {
  await logIn(page)
  const api = new Api(page, baseURL ?? '')
  await api.clear()
  let id: string | null = null
  if (legs !== undefined) {
    id = (await api.create(symbol, legs, limit === undefined ? {} : { limit })).id
    await api.select(id)
  }
  await page.goto(`/#/workbench?symbol=${symbol}`)
  // Attached: at 1024 by 600 it begins below the fold, and the person may have collapsed it.
  await expect(payoff(page)).toBeAttached()
  if (legs !== undefined) {
    await expect(graph(page)).toHaveAttribute('data-revision', '1')
    await rested(page)
  }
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

/** The range set to ±`percent`, by the keys of its slider. */
async function setRange(page: Page, percent: number): Promise<void> {
  const range = page.getByTestId('payoff-range')
  await range.focus()
  await page.keyboard.press('Home')
  for (let i = 0; i < 20; i++) {
    if ((await range.getAttribute('aria-valuetext')) === `±${percent} %`) break
    await page.keyboard.press('ArrowRight')
  }
  await expect(range).toHaveAttribute('aria-valuetext', `±${percent} %`)
  await expect(chip(page)).toHaveCount(0)
}

/** The pointer moved by the arrow keys to a price on which they stop; what the window says there. */
async function keysTo(page: Page, to: number): Promise<Values> {
  await plot(page).focus()
  await page.keyboard.press('ArrowRight')
  for (let i = 0; i < 60; i++) {
    const now = await values(page)
    if (Math.abs(now.price - to) < 1e-9) return now
    await page.keyboard.press(now.price < to ? 'ArrowRight' : 'ArrowLeft')
  }
  throw new Error(`the keys do not stop at ${to}`)
}

/** The highest value of the line at expiry as it is drawn: its topmost pixel about `price`, read
 * against the labels of the P/L axis; and what one pixel is in dollars. */
async function drawnPeak(page: Page, price: number): Promise<{ value: number; pixel: number }> {
  return graph(page).evaluate((graph, price) => {
    const labels = Array.from(graph.querySelectorAll<HTMLElement>('.ylabels span')).map((one) => ({
      top: parseFloat(one.style.top),
      value: Number(one.dataset.value),
    }))
    const [a, b] = [labels[0], labels[labels.length - 1]]
    const pixel = (b.value - a.value) / (a.top - b.top)
    const canvas = graph.querySelector('canvas')!
    const ratio = canvas.width / canvas.clientWidth
    const [low, high] = [Number(graph.dataset.low), Number(graph.dataset.high)]
    const x = Math.round(((price - low) / (high - low)) * canvas.width)
    const probe = document.createElement('span')
    probe.style.color = getComputedStyle(canvas).getPropertyValue('--fg')
    graph.append(probe)
    const fg = getComputedStyle(probe).color.match(/\d+/g)!.map(Number)
    probe.remove()
    const { data, width } = canvas.getContext('2d')!.getImageData(x - 3, 0, 7, canvas.height)
    for (let i = 0; i < data.length; i += 4) {
      const near = fg.every((c, k) => Math.abs(data[i + k] - c) < 40)
      if (!near || data[i + 3] < 200) continue
      const y = Math.floor(i / 4 / width) / ratio
      return { value: a.value + (a.top - y) * pixel, pixel }
    }
    throw new Error('no pixel of the line at expiry')
  }, price)
}

/** Nothing of a ticket is drawn: no mark of a leg, no level, no value at the pointer, no cell of
 * the table. The rule is CLAUDE.md's: a leg that does not count is in no figure. */
async function nothingDrawn(page: Page): Promise<void> {
  await expect(chip(page)).toHaveText('No leg counts: the ticket has no payoff')
  await expect(page.getByTestId('payoff-strike')).toHaveCount(0)
  await expect(page.getByTestId('payoff-breakeven')).toHaveCount(0)
  await expect(page.getByTestId('payoff-edge-left')).toHaveCount(0)
  await expect(page.getByTestId('payoff-edge-right')).toHaveCount(0)
  await expect(levels(page)).toHaveText('')
  await expect(pointerWindow(page)).toBeHidden()
  await pointAt(page, 0.5)
  await expect(page.getByTestId('payoff-pointer')).toBeVisible()
  await expect(pointerWindow(page)).toBeHidden()
  await expect(plot(page)).toHaveAttribute('aria-valuetext', 'No price pointed at')
  await expect(graph(page).locator('p.sr-only')).toHaveText('The payoff graph has no answer yet.')
  await viewButton(page, 'table').click()
  await expect(tableRegion(page)).toContainText('The payoff table has no answer yet.')
  await expect(page.getByTestId('payoff-row')).toHaveCount(0)
  await viewButton(page, 'graph').click()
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
  // A question under way when the ticket was changed from outside may be refused (`raced` in
  // app.ts). The graph has the answer of the new revision here, so a refusal would have come: none
  // stays said.
  await expect(refusal(page)).toHaveCount(0)
  // Every leg out: no payoff, nothing asked, and nothing of the three legs stays drawn, the
  // window that was pinned on them neither.
  await plot(page).click()
  await expect(pointerWindow(page)).toHaveAttribute('data-pinned', 'true')
  ticket = await api.replace(
    ticket,
    CONDOR.map((leg) => ({ ...leg, out: true })),
  )
  await nothingDrawn(page)
  const before = asked.length
  await page.waitForTimeout(2000)
  expect(asked.length).toBe(before)
  await expect(refusal(page)).toHaveCount(0)
  expect(errors).toEqual([])
})

// The tests' `errors` leave out a refusal of the panel's question that was sent before the page was told
// of an edit from outside (`race.ts`), and no other: this one is sent after it.
test('a refusal of a question asked after the page was told of an edit is an error', async ({
  page,
  baseURL,
  errors,
  browserName,
}) => {
  test.skip(browserName === 'firefox', 'Firefox writes no refusal to its console')
  const { api, id } = await open(page, baseURL, CONDOR, 30)
  const ticket = await api.replace(
    await api.ticket(id!),
    CONDOR.map((leg) => ({ ...leg, quantity: 2 * leg.quantity })),
  )
  await expect(graph(page)).toHaveAttribute('data-revision', String(ticket.revision))
  expect(errors).toEqual([])
  await page.route('**/api/tickets/*/grid', (route) =>
    route.fulfill({ status: 422, json: { code: 'invalid', message: 'made up by the test' } }),
  )
  await page.getByTestId('payoff-range').focus()
  await page.keyboard.press('ArrowRight')
  await expect(chip(page)).toHaveText('The payoff was refused: made up by the test')
  await expect.poll(() => errors.length).toBeGreaterThan(0)
  for (const error of errors) expect(error).toMatch(/status of 422/)
  // Its close takes the words away; the lines stay those of before, and say so.
  await payoff(page).getByRole('button', { name: 'Close the message' }).click()
  await expect(chip(page)).toHaveText('not updated')
  await expect(plot(page)).toHaveClass(/old/)
})

test('after Clear nothing of the ticket stays drawn', async ({ page, baseURL, errors }) => {
  await open(page, baseURL, CONDOR, 30)
  await page.getByTestId('ticket').getByRole('button', { name: 'Clear' }).click()
  await nothingDrawn(page)
  expect(errors).toEqual([])
})

test('a covered call whose call is left out has a line, and no probability', async ({
  page,
  baseURL,
  errors,
}) => {
  const call: Leg = { ...option(-1, 610, 'call', 'SPY:2026-12-18'), held: false }
  const stock: Leg = { quantity: 100, held: false }
  const { api, id } = await open(page, baseURL, [stock, call], undefined, 'SPY')
  await pointAt(page, 0.5)
  const atExpiry = page.getByTestId('payoff-odds-expiry')
  await expect(atExpiry.locator('td').first()).toHaveText(/^\d+\.\d %$/)
  const ticket = await api.replace(await api.ticket(id!), [stock, { ...call, out: true }])
  await expect(graph(page)).toHaveAttribute('data-revision', String(ticket.revision))
  await pointAt(page, 0.51)
  await expect(atExpiry.locator('td')).toHaveText(['—', '—'])
  await expect(atExpiry).toHaveAttribute('title', 'At expiry: no option leg counts')
  expect((await values(page)).belowExpiry).toBeNull()
  expect((await values(page)).expiry).not.toBeNull()
  expect(errors).toEqual([])
})

test('a leg that has no IV is named as what the payoff waits for', async ({
  page,
  baseURL,
  errors,
}) => {
  const asked = watch(page)
  const { api, id } = await open(page, baseURL, CONDOR, 30)
  // A held put on a strike that the chain does not list.
  const ticket = await api.replace(await api.ticket(id!), [
    ...CONDOR,
    { ...option(1, 5802.5, 'put'), held: true, cost: 10 },
  ])
  await expect(page.getByTestId('ticket').getByTestId('ticket-quantity')).toHaveCount(5)
  await expect(chip(page)).toHaveText(
    'The payoff waits: no IV for the held 5802.5 put of 2026-12-31',
  )
  await expect(plot(page)).toHaveClass(/old/)
  const before = asked.length
  await page.waitForTimeout(2000)
  expect(asked.length).toBe(before)
  // Left out it is in the way of nothing.
  const without = await api.replace(
    ticket,
    ticket.body.legs.map((leg) => (leg.strike === 5802.5 ? { ...leg, out: true } : leg)),
  )
  await expect(graph(page)).toHaveAttribute('data-revision', String(without.revision))
  await expect(chip(page)).toHaveCount(0)
  expect(errors).toEqual([])
})

test('a collapsed payoff asks nothing, and asks at once when it is opened', async ({
  page,
  baseURL,
  errors,
}) => {
  test.setTimeout(60_000)
  const asked = watch(page)
  await open(page, baseURL, CONDOR, 30)
  await payoff(page).getByTestId('collapse').click()
  await page.waitForTimeout(500) // a question under way may still come back
  const collapsed = asked.length
  await page.waitForTimeout(11_000) // past the refresh of the grid (5 s) and of below (10 s)
  expect(asked.length).toBe(collapsed)
  const opened = Date.now()
  await payoff(page).getByTestId('collapse').click()
  await expect.poll(() => asked.length).toBeGreaterThanOrEqual(collapsed + 2)
  expect(asked[collapsed].at - opened).toBeLessThan(1000)
  expect(asked.slice(collapsed, collapsed + 2).map((a) => a.path)).toEqual(['grid', 'below'])

  // A page that opens with the payoff collapsed has asked nothing, and its date's row says a date.
  await payoff(page).getByTestId('collapse').click()
  await page.waitForTimeout(500)
  const before = asked.length
  await page.reload()
  const date = page.getByTestId('payoff-date')
  await expect(page.getByTestId('ticket').getByTestId('ticket-quantity')).toHaveCount(4)
  await date.focus()
  await page.keyboard.press('ArrowRight')
  await expect(date).toHaveAttribute(
    'aria-valuetext',
    /^\d{4}-\d\d-\d\d \d\d:\d\d \w+ · \d+\.\d d$/,
  )
  await page.keyboard.press('End')
  await expect(date).toHaveAttribute('aria-valuetext', /^Expiry 2026-12-31 16:00/)
  expect(asked.length).toBe(before)
  expect(errors).toEqual([])
})

// The exact line (WP-1.7R, parts 2 and 3a). The fake's SPX lists every 5 about 6,000. Over ±20 % no
// step of the prices fits the kinks of this butterfly: before its strikes were among the prices the
// pointer said $58, $178 and $109 at them, and the drawn peak was about a third of the maximum.
for (const n of [1, 300]) {
  test(`with strikes on 5 the line at expiry is the payoff over ±20 %: ${n} a leg`, async ({
    page,
    baseURL,
    errors,
  }) => {
    const fly = [option(n, 6000, 'call'), option(-2 * n, 6005, 'call'), option(n, 6010, 'call')]
    await open(page, baseURL, fly, -0.4)
    await setRange(page, 20)
    const said = []
    for (const strike of [6000, 6005, 6010]) said.push((await keysTo(page, strike)).expiry)
    expect(said).toEqual([-40 * n, 460 * n, -40 * n])
    // The ticket's own figure, and the line as it is drawn.
    const dollars = (460 * n).toLocaleString('en-US')
    await expect(page.getByTestId('ticket-totals')).toContainText(`$${dollars}`)
    await page.keyboard.press('Escape')
    const peak = await drawnPeak(page, 6005)
    expect(Math.abs(peak.value - 460 * n)).toBeLessThan(4 * peak.pixel)
    // The table has a row for each strike, with its figures.
    await viewButton(page, 'table').click()
    const drawn = (await drawnTable(page))!
    expect(drawn.rows.length).toBeLessThanOrEqual(25)
    const marked = drawn.rows.filter((row) => row.strike)
    expect(marked.map((row) => row.price)).toEqual(['6,010', '6,005', '6,000'])
    expect(marked.map((row) => row.cells.at(-1)!.text)).toEqual(
      [-40 * n, 460 * n, -40 * n].map(dollarsText),
    )
    // Long and short are told apart on the rows, and as on the graph (the owner, 2026-12-17).
    const edges = (marks: Locator) =>
      marks.evaluateAll((all) =>
        all.map(
          (one) => /rgba?\([^)]+\)|color\([^)]+\)/.exec(getComputedStyle(one).backgroundImage)?.[0],
        ),
      )
    const rows = await edges(tableRegion(page).locator('tbody th.strike-edge'))
    expect(rows).toHaveLength(3)
    expect(rows[0]).toBe(rows[2])
    expect(rows[0]).not.toBe(rows[1])
    await viewButton(page, 'graph').click()
    expect(await edges(page.getByTestId('payoff-strike'))).toEqual([...rows].reverse())
    expect(errors).toEqual([])
  })
}

test('the labels of the P/L axis are whole at seven figures', async ({ page, baseURL, errors }) => {
  // 300 condors of 100 points at a credit of 30: from −$2,100,000 to $900,000.
  const legs = CONDOR.map((leg) => ({ ...leg, quantity: 300 * leg.quantity }))
  await open(page, baseURL, legs, 30)
  await expect(page.getByTestId('ticket-totals')).toContainText('−$2,100,000')
  const labels = await graph(page).evaluate((graph) => {
    const edge = graph.getBoundingClientRect().left
    return Array.from(graph.querySelectorAll('.ylabels span')).map((one) => ({
      text: one.textContent ?? '',
      room: one.getBoundingClientRect().left - edge,
    }))
  })
  expect(labels.length).toBeGreaterThanOrEqual(3)
  for (const label of labels) expect(label.room, label.text).toBeGreaterThanOrEqual(0)
  expect(labels.map((label) => label.text)).toContain('−$2.0M')
  for (const { text } of labels) expect(text).toMatch(/^(\$0|−?\$\d+\.\dM)$/)
  expect(errors).toEqual([])
})

test("the price at the pointer has the decimals of the grid's step", async ({
  page,
  baseURL,
  errors,
}) => {
  await open(page, baseURL, [option(1, 25, 'call', 'T:2026-12-18')], undefined, 'T')
  await setRange(page, 12) // 22 to 28: a step of 0.025
  await keysTo(page, 25)
  await page.keyboard.press('ArrowRight')
  await expect(price(page)).toHaveText('T 25.025')
  await page.keyboard.press('Escape')
  expect(errors).toEqual([])
})

test('the information box describes the table as it is', async ({ page, baseURL, errors }) => {
  await open(page, baseURL)
  await payoff(page).getByRole('button', { name: 'About Payoff' }).click()
  const box = page.getByRole('region', { name: 'About Payoff' })
  await expect(box).toContainText('as many dates from now to the expiry as its width holds')
  await expect(box).toContainText('each strike')
  await expect(box).toContainText('floor')
  await expect(box).toContainText('estimated')
  await expect(box).not.toContainText('five dates')
  await expect(box).not.toContainText('a column of its own')
  await page.keyboard.press('Escape')
  expect(errors).toEqual([])
})

test('a shift that the floor holds says so where the shift is shown', async ({
  page,
  baseURL,
  errors,
}) => {
  await open(page, baseURL, CONDOR, 30)
  const shift = page.getByTestId('payoff-shift')
  const value = page.getByTestId('payoff-shift-value')
  const before = await value.boundingBox()
  await shift.focus()
  await page.keyboard.press('ArrowRight')
  await expect(shift).toHaveAttribute('aria-valuetext', '+1 pts')
  await page.keyboard.press('Home')
  await expect(value).toHaveText('−30 pts')
  await expect(shift).toHaveAttribute(
    'aria-valuetext',
    '−30 pts, held at the floor of 1 % for 4 of 4 legs',
  )
  await expect(value).toHaveClass(/floor/)
  expect(await value.boundingBox()).toEqual(before)
  // The line's name in the pointer window, whole; the count of the legs in its title.
  await pointAt(page, 0.5)
  const line = windowLines(page).nth(1)
  await expect(line.locator('.name')).toHaveText('Selected date, IV −30 (floor)')
  expect(await line.locator('.name').evaluate((one) => one.scrollWidth <= one.clientWidth)).toBe(
    true,
  )
  await expect(line).toHaveAttribute('title', /held at the floor of 1 % for 4 of 4 legs$/)
  await viewButton(page, 'table').click()
  await expect(page.getByTestId('payoff-legend')).toContainText(
    'IV −30 pts, 4 of 4 legs at the floor',
  )
  // Back to none: no word of it.
  await shift.dblclick()
  await expect(shift).toHaveAttribute('aria-valuetext', 'unchanged')
  await expect(value).not.toHaveClass(/floor/)
  await expect(page.getByTestId('payoff-legend')).not.toContainText('floor')
  expect(errors).toEqual([])
})

test('the floor is said for the expiration that it holds', async ({ page, baseURL, errors }) => {
  await open(page, baseURL, [option(-1, 6000, 'call', EARLIER), option(1, 6000, 'call')], -40)
  await page.getByTestId('payoff-shifts').click()
  await page.getByTestId(`payoff-shift-${EARLIER}`).focus()
  await page.keyboard.press('Home')
  await expect(page.getByTestId(`payoff-floor-${EARLIER}`)).toHaveText('floor')
  await expect(page.getByTestId(`payoff-floor-${EARLIER}`)).toHaveAttribute(
    'title',
    'held at the floor of 1 % for 1 of 1 leg',
  )
  await expect(page.getByTestId(`payoff-floor-${FIRST}`)).toHaveText('')
  await expect(page.getByTestId('payoff-shift')).toHaveAttribute(
    'aria-valuetext',
    'unchanged, held at the floor of 1 % for 1 of 2 legs',
  )
  expect(errors).toEqual([])
})

test('a grid that holds an estimate says so', async ({ page, baseURL, control, errors }) => {
  const put = streamSymbol(FIRST, 'P', 5800)
  await control.quote(put, 0, 1.5)
  try {
    // The payoff collapsed until the ticket has its estimate: collapsed it asks nothing. The backend may
    // hold the quote of before from another test, and when its bid goes the leg has no price for a moment,
    // until the smile gives one: a question in that moment is refused (503, seen once, 2026-12-17).
    const { api } = await open(page, baseURL)
    await payoff(page).getByTestId('collapse').click()
    await api.select((await api.create('SPX', CONDOR, { limit: 30 })).id)
    const ticket = page.getByTestId('ticket')
    await expect(ticket.getByTestId('ticket-quantity')).toHaveCount(4)
    await expect(ticket.locator('.price abbr', { hasText: /^e$/ })).toBeVisible()
    await payoff(page).getByTestId('collapse').click()
    await expect(chip(page)).toHaveText('estimated')
    await expect(chip(page)).toHaveAttribute('title', /^A leg is estimated: /)
    // It is no fault of the lines: they are not muted.
    await expect(plot(page)).not.toHaveClass(/old/)
    await viewButton(page, 'table').click()
    await expect(page.getByTestId('payoff-table-view').getByTestId('payoff-state')).toHaveText(
      'estimated',
    )
  } finally {
    await control.release(put)
  }
  await expect(chip(page)).toHaveCount(0, { timeout: 15_000 })
  expect(errors).toEqual([])
})

// A cheap underlying (asked at the owner's look of part B, 2026-12-13): the fake's T at 25, its
// strikes on 0.5.
test('the table of a cheap stock has its strikes, and no price rounded', async ({
  page,
  baseURL,
  errors,
}) => {
  const key = 'T:2026-12-18'
  const fly = [
    option(1, 24.5, 'call', key),
    option(-2, 25, 'call', key),
    option(1, 25.5, 'call', key),
  ]
  await open(page, baseURL, fly, -0.1, 'T')
  await viewButton(page, 'table').click()
  await expect(page.getByTestId('payoff-row').first()).toBeVisible()
  const drawn = (await drawnTable(page))!
  expect(drawn.rows.length).toBeGreaterThanOrEqual(15)
  expect(drawn.rows.length).toBeLessThanOrEqual(25)
  const marked = drawn.rows.filter((row) => row.strike)
  expect(marked.map((row) => Number(row.price))).toEqual([25.5, 25, 24.5])
  expect(marked.map((row) => row.cells.at(-1)!.text)).toEqual(['−10', '40', '−10'])
  // Every price is written with the same decimals, two or more, and no two are the same.
  const decimals = new Set(drawn.rows.map((row) => row.price.split('.')[1]?.length))
  expect(decimals.size).toBe(1)
  expect([...decimals][0]).toBeGreaterThanOrEqual(2)
  expect(new Set(drawn.rows.map((row) => row.price)).size).toBe(drawn.rows.length)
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
  const asked = watch(page)
  /** Whether each answer for the date had its values, in their order. */
  const had: boolean[] = []
  page.on('response', async (response) => {
    if (!/\/below$/.test(new URL(response.url()).pathname) || !response.ok()) return
    if ((response.request().postDataJSON() as { shown?: number }).shown !== 30) return
    const body = (await response.json()) as { columns: { values: number[] | null }[] }
    had.push(body.columns[30].values !== null)
  })
  await open(page, baseURL, CONDOR, 30)
  // At once, not through the dates before it: they would put its expirations in use first.
  await page.getByTestId('payoff-date').fill('30')
  await expect
    .poll(() => asked.filter((a) => a.path === 'below' && a.body.shown === 30).length)
    .toBeGreaterThan(0)
  const first = asked.find((a) => a.path === 'below' && a.body.shown === 30)!
  expect(first.body).toMatchObject({ dates: 61, expiration: FIRST, model: 'market_implied' })
  // The date's own probability comes: asked again until its quotes are there.
  await pointAt(page, 0.5)
  await datedShown(page)
  // By the tries a second apart: the first answer had no values, and each question until the one
  // that had them came soon after the one before. The refresh of 10 s alone would bring them too,
  // within the time allowed above.
  const tries = asked.filter((a) => a.path === 'below' && a.body.shown === 30)
  const until = had.indexOf(true)
  expect(had[0]).toBe(false)
  expect(until).toBeGreaterThan(0)
  for (let i = 1; i <= until; i++) expect(tries[i].at - tries[i - 1].at).toBeLessThan(3000)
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

// The refused grid (decision 10 of 2026-12-19, the page's side; WP-1.8, part 3): the page ends what it
// has asked of a ticket when it leaves it. Until then the answer came to nobody, and where it was a
// refusal the browser wrote it to its console: `make e2e` failed on it now and then (2026-12-18).

/** Holds the first question of the payoff that comes from now on, and lets every other through.
 * `ended`: the questions that the page ended. */
async function holdQuestion(page: Page) {
  const held: Route[] = []
  const ended: string[] = []
  page.on('requestfailed', (request) => {
    const { pathname } = new URL(request.url())
    if (/\/(grid|below)$/.test(pathname)) ended.push(pathname)
  })
  await page.route(/\/api\/tickets\/[^/]+\/(grid|below)$/, async (route) => {
    if (held.length > 0) return route.continue()
    held.push(route)
  })
  return { held, ended }
}

test('a question that is open when the symbol is left is ended, and its refusal is said nowhere', async ({
  page,
  baseURL,
  errors,
}) => {
  const { id } = await open(page, baseURL, CONDOR, 30)
  const { held, ended } = await holdQuestion(page)
  // The grid is asked again every 5 s.
  await expect.poll(() => held.length, { timeout: 15_000 }).toBe(1)
  await page.getByLabel('Symbol').fill('SPY')
  await page.keyboard.press('Enter')
  await expect(page.getByRole('treegrid', { name: 'Option chain of SPY' })).toBeVisible()
  // The answer comes all the same, and is a refusal. (A request that was ended may take none.)
  await held[0]
    .fulfill({ status: 503, json: { code: 'not_valued', message: 'no IV for the 5800 put' } })
    .catch(() => {})
  await page.waitForTimeout(500)
  expect(errors).toEqual([])
  expect(ended).toHaveLength(1)
  expect(ended[0]).toContain(`/api/tickets/${id}/`)
  await expect(refusal(page)).toHaveCount(0)
  await expect(page.getByTestId('ticket-said')).toHaveCount(0)
})

test('a question that is open when another ticket takes the place holds nothing up', async ({
  page,
  baseURL,
  errors,
}) => {
  const { api } = await open(page, baseURL, CONDOR, 30)
  const other = await api.create('SPX', [option(1, 5900, 'put')])
  const { held, ended } = await holdQuestion(page)
  await expect.poll(() => held.length, { timeout: 15_000 }).toBe(1)
  // The held question is never answered: it held the queue until its limit of 10 s.
  const asked = page.waitForRequest((request) => request.url().includes(`/${other.id}/grid`), {
    timeout: 6000,
  })
  await api.select(other.id)
  await asked
  expect(ended).toHaveLength(1)
  await expect(graph(page)).toHaveAttribute('data-revision', String(other.revision))
  await expect(plot(page)).not.toHaveClass(/old/)
  await expect(chip(page)).toHaveCount(0)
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
        // Of the same moment: both were valued at the same price of the underlying, which moves with
        // every tick of the fake. Else a tick came between them, and the next question is taken
        // (under load the line of now of the calendar was $2.41 off in Firefox, 2026-12-16).
        const [shown, beside] = (await Promise.all([answer.json(), other.json()])) as {
          spot: number
        }[]
        if (shown.spot === beside.spot) fresh = beside
        await held.fulfill({ response: answer })
      })
      await expect.poll(() => fresh !== null, { timeout: 25_000 }).toBe(true)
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
  rows: { price: string; nearest: boolean; strike: boolean; cells: DrawnCell[] }[]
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
        // Its own text, without the words of a strike for a screen reader.
        price: tr.querySelector('th')?.firstChild?.textContent?.trim() ?? '',
        nearest: tr.classList.contains('nearest'),
        strike: tr.querySelector('th')?.classList.contains('strike-edge') ?? false,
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
  // The size rounded, the half up, then the sign (WP-1.7R, part 3b): the grid's values are in cents,
  // and a condor's lie on the half dollar.
  const whole = Math.sign(value) * Math.round(Math.abs(value))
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
  // A range of its own: auto changes twice while a page opens, as the expected move comes (within
  // 0.2 s, seen 2026-12-17), and a table read in between had other rows.
  await setRange(page, 10)
  await viewButton(page, 'table').click()
  await expect(viewButton(page, 'table')).toHaveAttribute('aria-pressed', 'true')
  await expect(viewButton(page, 'graph')).toHaveAttribute('aria-pressed', 'false')
  await expect(graph(page)).toHaveCount(0)
  await expect(page.getByTestId('payoff-row').first()).toBeVisible()
  const drawn = (await drawnTable(page))!
  // Rows: 19 to 25, high to low: one round step apart, on multiples of it, and the four strikes
  // among them with the edge of their marks.
  expect(drawn.rows.length).toBeGreaterThanOrEqual(19)
  expect(drawn.rows.length).toBeLessThanOrEqual(25)
  const priceOf = (r: { price: string }) => Number(r.price.replaceAll(',', ''))
  expect(drawn.rows.filter((r) => r.strike).map(priceOf)).toEqual([6200, 6100, 5900, 5800])
  const all = drawn.rows.map(priceOf)
  expect([...all].sort((a, b) => b - a)).toEqual(all)
  const step = all[0] - all[1]
  const prices = all.filter((p) => Math.abs(p / step - Math.round(p / step)) < 1e-9)
  expect(all.length - prices.length).toBeLessThanOrEqual(4)
  expect([10, 12.5, 15, 20, 25, 30, 40, 50]).toContain(step)
  for (let i = 1; i < prices.length; i++) expect(prices[i - 1] - prices[i]).toBeCloseTo(step, 6)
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
  await expect(legend).toContainText('strike')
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

test('Esc takes the pinned window away wherever the focus is, and only then leaves the maximised panel', async ({
  page,
  baseURL,
  errors,
}) => {
  await open(page, baseURL, CONDOR, 30)
  const date = page.getByTestId('payoff-date')
  const pin = async () => {
    await pointAt(page, 0.5)
    await plot(page).click()
    await expect(pointerWindow(page)).toHaveAttribute('data-pinned', 'true')
    // Off the plot, so that no pointer shows a window of its own; the focus on another control.
    await page.mouse.move(0, 0)
    await date.focus()
    await expect(pointerWindow(page)).toBeVisible()
  }
  await pin()
  await page.keyboard.press('Escape')
  await expect(pointerWindow(page)).toBeHidden()
  await expect(date).toBeFocused()
  await maximiseButton(page).click()
  await expect(maximiseButton(page)).toHaveAttribute('aria-pressed', 'true')
  await pin()
  await page.keyboard.press('Escape')
  await expect(pointerWindow(page)).toBeHidden()
  await expect(maximiseButton(page)).toHaveAttribute('aria-pressed', 'true')
  await page.keyboard.press('Escape')
  await expect(maximiseButton(page)).toHaveAttribute('aria-pressed', 'false')
  expect(errors).toEqual([])
})

test('maximised without a ticket it names no hidden chain to click in, and no range', async ({
  page,
  baseURL,
  errors,
}) => {
  await open(page, baseURL)
  await page.goto('/#/workbench?symbol=SPX&payoff=max')
  await page.reload()
  await expect(maximiseButton(page)).toHaveAttribute('aria-pressed', 'true')
  await expect(chip(page)).toHaveText('No ticket: one is made in the chain (Esc shows it)')
  const range = page.getByTestId('payoff-range')
  await expect(range).toHaveAttribute('aria-valuetext', 'auto, —')
  await expect(page.getByTestId('payoff-range-value')).toHaveText('—')
  await page.keyboard.press('Escape')
  await expect(page.getByTestId('chain-grid')).toBeVisible()
  await expect(chip(page)).toHaveText(
    'No ticket: a click on a bid or an ask in the chain makes one',
  )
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

// The review of 2026-12-23 (WP-1.8R, session 3). The third finding of the payoff, the probability
// at the pointer after a settlement, is tested on the store's rig alone (`payoff.svelte.test.ts`): the
// fake broker settles nothing, so no browser shows it.

test('a shift of an expiration whose last leg is left out asks no second grid and is not said, and holds again with the leg', async ({
  page,
  baseURL,
  errors,
}) => {
  // Seen by the review: a second grid, equal to the plain one, at every refresh, and the legend said
  // "per expiration too".
  test.setTimeout(90_000)
  const asked = watch(page)
  const legs = [option(-1, 6000, 'call', EARLIER), option(1, 6000, 'call')]
  const { api, id } = await open(page, baseURL, legs, -40)
  await page.getByTestId('payoff-shifts').click()
  const own = page.getByTestId(`payoff-shift-${EARLIER}`)
  await own.focus()
  await page.keyboard.press('ArrowLeft')
  await expect(own).toHaveAttribute('aria-valuetext', '−1 pts')
  await page.keyboard.press('Escape')
  const shifted = (from: number) =>
    asked
      .slice(from)
      .filter(
        (q) =>
          q.path === 'grid' &&
          (q.body.shift !== 0 ||
            Object.keys((q.body.shifts as object | undefined) ?? {}).length > 0),
      )
  await expect.poll(() => shifted(0).length).toBeGreaterThan(0)
  await viewButton(page, 'table').click()
  await expect(page.getByTestId('payoff-legend')).toContainText('per expiration too')

  // The leg of that expiration is left out, from outside the page.
  const ticket = await api.ticket(id!)
  await api.replace(ticket, [{ ...legs[0], out: true }, legs[1]])
  await expect(page.getByTestId('payoff-legend')).not.toContainText('per expiration too')
  const from = asked.length
  // Over two refreshes of the grid.
  await expect
    .poll(() => asked.slice(from).filter((q) => q.path === 'grid').length, { timeout: 30_000 })
    .toBeGreaterThanOrEqual(2)
  expect(shifted(from)).toEqual([])

  // Taken back in, its shift holds again.
  await api.replace(await api.ticket(id!), legs)
  await expect(page.getByTestId('payoff-legend')).toContainText('per expiration too')
  await expect.poll(() => shifted(from).at(-1)?.body.shifts).toEqual({ [EARLIER]: -1 })
  expect(errors).toEqual([])
})

test('a refusal of the grid on a market that stands is asked again by itself', async ({
  page,
  baseURL,
  errors,
}) => {
  // Computed by the review: a 503 while the evaluation's time stands was not asked again until a
  // control was moved. The ticket's topic is held here, so that the time stands for the page.
  await logIn(page)
  const api = new Api(page, baseURL ?? '')
  await api.clear()
  const ticket = await api.create('SPX', CONDOR, { limit: 30 })
  await api.select(ticket.id)
  const topic = await heldTopics(page, (asked) => asked.ticket !== undefined)
  await page.goto('/?wire=json#/workbench?symbol=SPX')
  await expect(graph(page)).toHaveAttribute('data-revision', '1')
  await rested(page)
  topic.hold()
  await page.waitForTimeout(300)
  const grids: number[] = []
  let refuse = true
  await page.route(/\/api\/tickets\/[^/]+\/grid$/, async (route) => {
    grids.push(Date.now())
    if (refuse) {
      refuse = false
      await route.fulfill({
        status: 503,
        json: { code: 'not_valued', message: 'the test refuses the grid' },
      })
    } else await route.continue()
  })
  // One move of a control makes the question that is refused; nothing is moved after it.
  await page.getByTestId('payoff-range').focus()
  await page.keyboard.press('End')
  await expect(refusal(page)).toContainText('cannot be valued now: the test refuses the grid')
  await expect(refusal(page)).toHaveCount(0)
  expect(grids.length).toBeGreaterThanOrEqual(2)
  expect(grids[1] - grids[0]).toBeGreaterThan(4_000)
  topic.release(true)
  expect(errors.filter((text) => !/503/.test(text))).toEqual([])
})
