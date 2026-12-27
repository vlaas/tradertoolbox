import type { Locator, Page } from '@playwright/test'
import { Api, expect, heldTopics, hide, logIn, test } from './app.ts'

// The symbol's quote in the workbench's top line (WP-1.8Q; WB-18; product definition 6.3, "Decided
// 2026-12-26"): Last, Chg %, Bid, Ask and the broker's IV rank, by position at the three sizes; an
// index, a quote that is not live, and the pairs that the quote asks. And that a watchlist's row holds an
// index to the same rule as the line does.

const SIZES = [
  { width: 1440, height: 900 },
  { width: 1024, height: 600 },
  { width: 800, height: 560 },
]
const COLUMNS = ['last', 'change', 'bid', 'ask', 'rank'] as const

const box = (page: Page): Locator => page.getByLabel('Symbol', { exact: true })
const quote = (page: Page): Locator => page.getByTestId('quote')
const figure = (page: Page, column: (typeof COLUMNS)[number]): Locator =>
  quote(page).locator(`[data-col="${column}"]`)
const last = (page: Page): Locator => page.getByTestId('last')

/** The window shows the chain of a symbol and its quote, which is live. */
async function shows(page: Page, symbol: string): Promise<void> {
  await expect(page.getByRole('treegrid', { name: `Option chain of ${symbol}` })).toBeVisible()
  await expect(page.getByTestId('money').first()).toBeVisible()
  await expect(quote(page)).toHaveAccessibleName(`Quote of ${symbol}`)
  await expect(quote(page)).toHaveAttribute('data-state', 'live')
  await expect(figure(page, 'change')).toHaveText(/^[+-]?\d+\.\d\d%$/)
}

async function choose(page: Page, symbol: string): Promise<void> {
  await box(page).fill(symbol)
  await page.keyboard.press('Enter')
}

/** Logged in, with no ticket, and a symbol that the windows follow. */
async function start(page: Page, baseURL: string | undefined, symbol: string): Promise<Api> {
  await logIn(page)
  const api = new Api(page, baseURL ?? '')
  await api.clear()
  await api.follow({ symbol })
  return api
}

interface Line {
  bar: number
  /** Every button of the line and the symbol box: left, top, width and height, in px. */
  controls: number[][]
  /** The places of the five figures. */
  figures: number[][]
  /** The columns whose figure is longer than its place. */
  cut: string[]
}

/** The top line by position, to a tenth of a px. */
function line(page: Page): Promise<Line> {
  return page.evaluate((columns) => {
    const bar = document.querySelector('header.topbar')
    if (bar === null) throw new Error('no top line')
    const place = (one: Element) => {
      const at = one.getBoundingClientRect()
      return [at.left, at.top, at.width, at.height].map((x) => Math.round(x * 10) / 10)
    }
    const figures = columns.map((column) => {
      const one = bar.querySelector<HTMLElement>(`[data-testid="quote"] [data-col="${column}"]`)
      if (one === null) throw new Error(`no figure ${column}`)
      return one
    })
    const buttons = Array.from(bar.querySelectorAll('button, input.symbol'))
    return {
      bar: bar.getBoundingClientRect().height,
      controls: buttons.filter((one) => one.getClientRects().length > 0).map(place),
      figures: figures.map(place),
      cut: columns.filter((_, i) => figures[i].scrollWidth > figures[i].clientWidth),
    }
  }, COLUMNS)
}

/** The visible distances between the columns, px: from the end of a text, the label's or the figure's,
 * to the beginning of the next. */
function distances(page: Page): Promise<number[]> {
  return page.evaluate(() => {
    const ends = Array.from(document.querySelectorAll('[data-testid="quote"] > *')).map(
      (column) => {
        const texts = Array.from(column.children).map((one) => {
          const range = document.createRange()
          range.selectNodeContents(one)
          return range.getBoundingClientRect()
        })
        return [Math.min(...texts.map((t) => t.left)), Math.max(...texts.map((t) => t.right))]
      },
    )
    return ends.slice(1).map(([left], i) => left - ends[i][1])
  })
}

/** One row at laptop size; below 1024 px the quote has a row of its own, under the buttons. The five
 * figures stand level, and the right ends of the prices and the change at even distances (the owner's
 * look, 2026-12-27). */
function laidOut(at: Line, width: number): void {
  const ends = at.figures.slice(0, 4).map(([left, , wide]) => left + wide)
  const steps = ends.slice(1).map((end, i) => end - ends[i])
  for (const step of steps) expect(Math.abs(step - steps[0])).toBeLessThanOrEqual(0.2)
  expect(new Set(at.figures.map(([, top]) => top)).size, 'the figures stand level').toBe(1)
  const bottoms = at.controls.map(([, top, , height]) => top + height)
  const middles = new Set(at.controls.map(([, top, , height]) => Math.round(top + height / 2)))
  expect(middles.size, 'the buttons stand level').toBe(1)
  for (const [left, top, wide, height] of at.figures) {
    expect(left).toBeGreaterThanOrEqual(0)
    expect(left + wide).toBeLessThanOrEqual(width)
    expect(top + height).toBeLessThanOrEqual(at.bar)
    if (width < 1024) expect(top).toBeGreaterThanOrEqual(Math.max(...bottoms))
  }
  if (width >= 1024) {
    expect(at.bar).toBe(38)
    // Between the link button and the menus on the right: over none of them.
    const right = Math.max(...at.figures.map(([left, , wide]) => left + wide))
    const left = Math.min(...at.figures.map(([x]) => x))
    for (const [x, , wide] of at.controls) {
      expect(x + wide <= left || x >= right, 'a figure stands over a button').toBe(true)
    }
  }
}

/** The rows of a `quotes` message on the JSON wire. */
interface QuotesSaid {
  quotes?: { rows?: Record<string, unknown[]> }
}

for (const size of SIZES) {
  test(`no button moves and nothing wraps, whatever the figures' width, at ${size.width} by ${size.height}`, async ({
    page,
    baseURL,
    errors,
  }) => {
    test.setTimeout(60_000)
    await page.setViewportSize(size)
    await start(page, baseURL, 'SPX')
    let dear = false
    const quotes = await heldTopics<QuotesSaid>(
      page,
      (asked) => asked.quotes !== undefined,
      (message) => {
        const rows = message.quotes?.rows
        if (!dear || rows === undefined) return
        rows.last = [750_000]
        rows.prevClose = [600_000]
        rows.bid = [749_999.5]
        rows.ask = [750_000.5]
      },
    )
    quotes.hold()
    await page.goto('/?wire=json#/workbench?symbol=SPX')
    await expect(page.getByTestId('money').first()).toBeVisible()
    // Before the first quote: dashes, in the places that the figures will have.
    await expect(quote(page)).toHaveAttribute('data-state', 'none')
    for (const column of ['last', 'change', 'bid', 'ask'] as const) {
      await expect(figure(page, column)).toHaveText('—')
    }
    await expect(last(page)).toHaveAttribute('title', 'No quote yet')
    const before = await line(page)
    laidOut(before, size.width)
    expect(before.cut).toEqual([])
    quotes.release()

    // Six digits; four; a rank above 100.
    await shows(page, 'SPX')
    await expect(figure(page, 'last')).toHaveText(/^\d,\d{3}\.\d\d$/)
    expect(await line(page)).toEqual(before)
    await choose(page, 'T')
    await shows(page, 'T')
    await expect(figure(page, 'last')).toHaveText(/^\d\d\.\d\d$/)
    expect(await line(page)).toEqual(before)
    await choose(page, 'AAPL')
    await shows(page, 'AAPL')
    await expect(figure(page, 'rank')).toHaveText(/^1\d\d$/)
    expect(await line(page)).toEqual(before)
    // With prices of six characters and a rank of three, every distance is the same.
    await expect(figure(page, 'last')).toHaveText(/^\d{3}\.\d\d$/)
    await expect(figure(page, 'change')).toHaveText(/^[+-]\d\.\d\d%$/)
    const between = await distances(page)
    for (const one of between) expect(Math.abs(one - between[0])).toBeLessThanOrEqual(1)

    // A price longer than its place is cut there, and its title has it whole.
    dear = true
    await expect(figure(page, 'last')).toHaveText('750,000.00')
    await expect(figure(page, 'change')).toHaveText('+25.00%')
    await expect(figure(page, 'ask')).toHaveText('750,000.50')
    await expect(last(page)).toHaveAttribute('title', /^750,000\.00\. Last trade of AAPL, /)
    await expect(figure(page, 'ask')).toHaveAttribute('title', '750,000.50')
    const long = await line(page)
    expect(long.cut).toEqual(['last', 'bid', 'ask'])
    expect({ ...long, cut: [] }).toEqual(before)
    expect(errors).toEqual([])
  })
}

test('the row of its own begins below 1024 px of width, and not at a low window', async ({
  page,
  baseURL,
}) => {
  await start(page, baseURL, 'SPX')
  await page.goto('/#/workbench?symbol=SPX')
  await shows(page, 'SPX')
  await page.setViewportSize({ width: 1440, height: 560 })
  laidOut(await line(page), 1440)
  await page.setViewportSize({ width: 1023, height: 900 })
  laidOut(await line(page), 1023)
})

test('while the stream is away, and while the backend is, the line stays as it is at the three sizes', async ({
  page,
  baseURL,
  control,
}) => {
  test.setTimeout(120_000)
  await start(page, baseURL, 'SPX')
  await page.goto('/#/workbench?symbol=SPX')
  await shows(page, 'SPX')
  const lines = async (mark?: Locator) => {
    const found: Line[] = []
    for (const size of SIZES) {
      await page.setViewportSize(size)
      found.push(await line(page))
      laidOut(found[found.length - 1], size.width)
      if (mark === undefined) continue
      // The mark has a place of its own: inside the line, and over no button.
      const at = await mark.boundingBox()
      if (at === null) throw new Error('the mark is not drawn')
      const bar = found[found.length - 1]
      expect(at.y + at.height).toBeLessThanOrEqual(bar.bar)
      for (const [x, y, wide, high] of [...bar.controls, ...bar.figures]) {
        const beside = at.x >= x + wide || at.x + at.width <= x
        const under = at.y >= y + high || at.y + at.height <= y
        expect(beside || under, 'the mark stands over a part of the line').toBe(true)
      }
    }
    return found
  }
  const before = await lines()

  await control.dropStream(8)
  await expect(page.getByTestId('chain-state')).toHaveText('no stream')
  await expect(quote(page)).toHaveAttribute('data-state', 'stale')
  await expect(last(page)).toHaveAttribute('data-old', 'true')
  await expect(last(page)).toHaveAttribute('title', 'Not live: no stream')
  expect(await lines(page.getByTestId('chain-state'))).toEqual(before)
  await expect(page.getByTestId('chain-state')).toHaveCount(0, { timeout: 40_000 })
  await expect(quote(page)).toHaveAttribute('data-state', 'live')

  await control.restart(6)
  await expect(page.getByTestId('connection-lost')).toBeVisible()
  await expect(last(page)).toHaveAttribute('title', 'Not live: connection lost')
  // The values stay on the screen.
  await expect(figure(page, 'last')).toHaveText(/^\d,\d{3}\.\d\d$/)
  expect(await lines(page.getByTestId('connection-lost'))).toEqual(before)
  await expect(page.getByTestId('connection-lost')).toHaveCount(0, { timeout: 40_000 })
  await expect(quote(page)).toHaveAttribute('data-state', 'live', { timeout: 30_000 })
})

test('a stock shows the figures of its row in a list, and names the price that the chain computes with', async ({
  page,
  baseURL,
  control,
  errors,
}) => {
  const api = await start(page, baseURL, 'AAPL')
  await api.makeList('One', [{ symbol: 'AAPL', kind: 'equity' }])
  try {
    await control.quote('AAPL', 200.11, 200.15)
    await page.goto('/#/workbench?symbol=AAPL')
    await shows(page, 'AAPL')
    await expect(figure(page, 'bid')).toHaveText('200.11')
    await expect(figure(page, 'ask')).toHaveText('200.15')
    await expect(last(page)).toHaveAttribute(
      'title',
      'Last trade of AAPL, a stock. The chain computes with 200.13, the middle of bid and ask.',
    )
    await box(page).click()
    const row = page.getByTestId('list-rows').locator('[data-symbol="AAPL"]')
    await expect(row).toHaveAttribute('data-state', 'live')
    // The two are two subscriptions: the same figures once both have told the newest trade.
    await expect
      .poll(() =>
        page.evaluate((columns) => {
          const read = (root: string) =>
            columns.map((c) => document.querySelector(`${root} [data-col="${c}"]`)?.textContent)
          const line = read('[data-testid="quote"]')
          const row = read('[data-testid="list-rows"] [data-symbol="AAPL"]')
          return line.every((text, i) => Boolean(text) && text === row[i])
        }, COLUMNS),
      )
      .toBe(true)
  } finally {
    await control.release('AAPL')
    await api.clearLists()
  }
  expect(errors).toEqual([])
})

test('an index has no bid and no ask, and says so; its last trade is the price of the chain', async ({
  page,
  baseURL,
  errors,
}) => {
  await start(page, baseURL, 'SPX')
  await page.goto('/#/workbench?symbol=SPX')
  await shows(page, 'SPX')
  for (const column of ['bid', 'ask'] as const) {
    await expect(figure(page, column)).toHaveText('—')
    await expect(figure(page, column)).toHaveAttribute(
      'title',
      'SPX is an index: it has no bid and no ask',
    )
  }
  await expect(last(page)).toHaveAttribute(
    'title',
    'Last trade of SPX, an index. The chain computes with it.',
  )
  expect(errors).toEqual([])
})

/** The rows of the list in view: SPX has no bid and no ask and says so as the top line does; AAPL, a
 * stock, has its two prices and no title on them. */
async function indexHasNoSides(page: Page): Promise<void> {
  const row = (symbol: string): Locator =>
    page.getByTestId('list-rows').locator(`[role="option"][data-symbol="${symbol}"]`)
  const cell = (symbol: string, column: string): Locator =>
    row(symbol).locator(`[data-col="${column}"]`)
  for (const symbol of ['SPX', 'AAPL']) {
    await expect(row(symbol)).toHaveAttribute('data-state', 'live')
    await expect(cell(symbol, 'last')).toHaveText(/^[\d,]+\.\d\d$/)
  }
  for (const column of ['bid', 'ask']) {
    await expect(cell('SPX', column)).toHaveText('—')
    await expect(cell('SPX', column)).toHaveAttribute(
      'title',
      'SPX is an index: it has no bid and no ask',
    )
  }
  await expect(row('SPX')).toHaveAccessibleName(
    /^SPX: last [\d,]+\.\d\d, change [+-]?\d+\.\d\d%, bid —, ask —, /,
  )
  await expect(cell('AAPL', 'bid')).toHaveText('200.11')
  await expect(cell('AAPL', 'ask')).toHaveText('200.15')
  for (const column of ['bid', 'ask']) {
    await expect(cell('AAPL', column)).not.toHaveAttribute('title')
  }
  await expect(row('AAPL')).toHaveAccessibleName(
    /^AAPL: last [\d,]+\.\d\d, change [+-]?\d+\.\d\d%, bid 200\.11, ask 200\.15, /,
  )
}

const INDEX_AND_STOCK = [
  { symbol: 'SPX', kind: 'index' },
  { symbol: 'AAPL', kind: 'equity' },
]

test("a list's row of an index has a dash for bid and for ask, in the pop-up and on the screen of the lists", async ({
  page,
  baseURL,
  control,
  errors,
}) => {
  const api = await start(page, baseURL, 'SPX')
  await api.clearLists()
  const list = await api.makeList('One', INDEX_AND_STOCK)
  try {
    await control.quote('AAPL', 200.11, 200.15)
    await page.goto('/#/workbench?symbol=SPX')
    await shows(page, 'SPX')
    await box(page).click()
    await indexHasNoSides(page)
    await page.goto(`/#/watchlists?list=${list.id}`)
    await indexHasNoSides(page)
  } finally {
    await control.release('AAPL')
    await api.clearLists()
  }
  expect(errors).toEqual([])
})

test("a list's row of an index is judged live by its trade alone, as the top line is", async ({
  page,
  baseURL,
  control,
}) => {
  test.setTimeout(90_000)
  const api = await start(page, baseURL, 'SPX')
  await api.clearLists()
  const list = await api.makeList('One', INDEX_AND_STOCK)
  const row = (symbol: string): Locator =>
    page.getByTestId('list-rows').locator(`[role="option"][data-symbol="${symbol}"]`)
  try {
    await page.goto(`/#/watchlists?list=${list.id}`)
    for (const symbol of ['SPX', 'AAPL']) {
      await expect(row(symbol)).toHaveAttribute('data-state', 'live')
    }
    await control.noQuote('SPX')
    await control.dropStream(3)
    await expect(row('SPX')).toHaveAttribute('data-state', 'stale')
    // The stream is back once the stock's row is live again.
    await expect(row('AAPL')).toHaveAttribute('data-state', 'live', { timeout: 40_000 })
    await expect(row('SPX')).toHaveAttribute('data-state', 'live')
  } finally {
    await control.quoteAgain('SPX')
    await api.clearLists()
  }
})

for (const [symbol, stale] of [
  ['AAPL', true],
  ['SPX', false],
] as const) {
  test(`a quote that no session confirms again ${stale ? 'mutes the figures of a stock' : 'is no matter of an index'}`, async ({
    page,
    baseURL,
    control,
  }) => {
    test.setTimeout(90_000)
    await start(page, baseURL, symbol)
    await page.goto(`/#/workbench?symbol=${symbol}`)
    await shows(page, symbol)
    await expect(last(page)).not.toHaveAttribute('data-old')
    await control.noQuote(symbol)
    try {
      await control.dropStream(3)
      await expect(page.getByTestId('chain-state')).toHaveText('no stream')
      await expect(quote(page)).toHaveAttribute('data-state', 'stale')
      await expect(page.getByTestId('chain-state')).toHaveCount(0, { timeout: 40_000 })
      if (stale) {
        await expect(last(page)).toHaveAttribute(
          'title',
          /^Not confirmed since the stream came back at \d\d:\d\d:\d\d ET$/,
        )
        // The four figures of the stream are muted, as in a list's row; the broker's rank is not.
        const colour = (column: (typeof COLUMNS)[number]) =>
          figure(page, column).evaluate((el) => getComputedStyle(el).color)
        const muted = await last(page)
          .locator('.muted')
          .evaluate((el) => getComputedStyle(el).color)
        for (const column of ['last', 'change', 'bid', 'ask'] as const) {
          expect(await colour(column)).toBe(muted)
        }
        expect(await colour('rank')).not.toBe(muted)
      } else {
        await expect(quote(page)).toHaveAttribute('data-state', 'live', { timeout: 30_000 })
        await expect(last(page)).not.toHaveAttribute('data-old')
      }
    } finally {
      await control.quoteAgain(symbol)
    }
    await expect(quote(page)).toHaveAttribute('data-state', 'live', { timeout: 30_000 })
  })
}

/** The pairs that the feed holds for every demand, each once (SUB-07). */
async function granted(page: Page): Promise<number> {
  const answer = await page.request.get('/api/health')
  return ((await answer.json()) as { subscriptions: { granted: number } }).subscriptions.granted
}

test('the quote asks three pairs, of which the chain has two; none when the window is hidden, and none for a symbol that is not known', async ({
  page,
  baseURL,
}) => {
  test.setTimeout(60_000)
  const api = await start(page, baseURL, 'SPX')
  // The page's question for the quote is held back until the chain has all of its own pairs.
  const waiting: (() => void)[] = []
  let holding = true
  await page.routeWebSocket(/\/api\/ws$/, (ws) => {
    const server = ws.connectToServer()
    ws.onMessage((data) => {
      if (holding && /"subscribe".*"quotes"/.test(String(data))) {
        waiting.push(() => server.send(data))
      } else server.send(data)
    })
  })
  await page.goto('/?wire=json#/workbench?symbol=SPX')
  await expect(page.getByTestId('money').first()).toBeVisible()
  await expect.poll(() => waiting.length).toBe(1)
  // Those of the Status screen, where the login leads, have gone with it.
  await expect.poll(() => api.quotePairs()).toBe(0)
  let without = 0
  await expect(async () => {
    without = await granted(page)
    await page.waitForTimeout(2500)
    expect(await granted(page)).toBe(without)
  }).toPass({ timeout: 25_000 })
  expect(without).toBeGreaterThan(50)
  holding = false
  for (const send of waiting.splice(0)) send()
  await expect.poll(() => api.quotePairs()).toBe(3)
  await expect.poll(() => granted(page)).toBe(without + 1)

  await hide(page, true)
  await expect.poll(() => api.quotePairs()).toBe(0)
  // Another window's choice meanwhile asks nothing here either.
  await api.follow({ symbol: 'AAPL' })
  await expect(box(page)).toHaveValue('AAPL')
  await page.waitForTimeout(1000)
  expect(await api.quotePairs()).toBe(0)
  await hide(page, false)
  await shows(page, 'AAPL')
  // Those of the new symbol alone.
  await expect.poll(() => api.quotePairs()).toBe(3)

  await page.goto('/?wire=json#/workbench?symbol=NOPE&link=off')
  await expect(page.getByTestId('money')).toHaveCount(0)
  await expect.poll(() => api.quotePairs()).toBe(0)
  await page.waitForTimeout(1500)
  expect(await api.quotePairs()).toBe(0)
  await expect(quote(page)).toHaveAttribute('data-state', 'none')
})
