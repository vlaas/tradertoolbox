import type { BrowserContext, Locator, Page } from '@playwright/test'
import { Api, expect, heldTopics, hide, type Leg, logIn, type Selection, test } from './app.ts'

// The windows of the workbench (WP-1.8, part 3; API-07, UI-01, UI-02; decisions 5 to 9 of
// 2026-12-19 and the plan of 2026-12-20): two and three windows of one session, against the suite's
// real backend. `page` is one window; the others are opened by a test and close with it.
//
// The backend of an engine keeps its tickets and its selection from test to test: every test starts
// from none, with nothing shared.

const FIRST = 'SPXW:2026-12-31'
const option = (quantity: number, strike: number, right: 'call' | 'put'): Leg => ({
  quantity,
  expiration: FIRST,
  strike,
  right,
  held: false,
})
const shares = (quantity: number): Leg => ({ quantity, held: false })

const box = (page: Page): Locator => page.getByLabel('Symbol', { exact: true })
const link = (page: Page): Locator => page.getByTestId('link')
const refused = (page: Page): Locator => page.getByTestId('symbol-refused')
const legs = (page: Page): Locator => page.getByTestId('ticket').getByTestId('ticket-leg')
const said = (page: Page): Locator => page.getByTestId('ticket-said')
const params = (page: Page) => new URLSearchParams(page.url().split('#')[1]?.split('?')[1] ?? '')
const ticketPanel = (page: Page): Locator => page.getByTestId('ticket')
/** The menu of the symbol's tickets, opened (WP-1.8, part 3b). */
async function tickets(page: Page, symbol = 'SPX'): Promise<Locator> {
  await ticketPanel(page).getByRole('button', { name: 'Tickets', exact: true }).click()
  const menu = page.getByRole('dialog', { name: `Tickets of ${symbol}` })
  await expect(menu).toBeVisible()
  return menu
}
/** The working tickets in the open menu, once they are read. */
async function workingList(page: Page, symbol = 'SPX'): Promise<Locator> {
  const list = page.getByRole('list', { name: `Working tickets of ${symbol}` })
  await expect(list).toBeVisible()
  return list
}

/** The window shows the chain of a symbol, its box and its address say so. */
async function shows(page: Page, symbol: string): Promise<void> {
  await expect(box(page)).toHaveValue(symbol)
  await expect(page.getByRole('treegrid', { name: `Option chain of ${symbol}` })).toBeVisible()
  await expect(page.getByTestId('money').first()).toBeVisible()
  expect(params(page).get('symbol')).toBe(symbol)
}

async function choose(page: Page, symbol: string): Promise<void> {
  await box(page).fill(symbol)
  await page.keyboard.press('Enter')
}

/** Buys one contract by a click on the first ask in view. */
async function buyOne(page: Page): Promise<void> {
  await page
    .getByTestId('chain-grid')
    .locator('[data-col="call.ask"]')
    .filter({ hasText: /^\d+\.\d\d$/ })
    .first()
    .click()
}

/** Buys one call of a strike of SPX by a click on its ask: the same leg in every window. */
async function buyAt(page: Page, strike: number): Promise<void> {
  await page
    .getByTestId('chain-grid')
    .locator(`[data-expiration="${FIRST}"][data-strike="${strike}"] [data-col="call.ask"]`)
    .click()
}

async function windowAt(context: BrowserContext, address: string): Promise<Page> {
  const other = await context.newPage()
  await other.goto(address)
  return other
}

/** The selections that a page sets over REST, as it sends them. */
function choices(page: Page): unknown[] {
  const sent: unknown[] = []
  page.on('request', (request) => {
    if (request.method() === 'PUT' && new URL(request.url()).pathname === '/api/selection') {
      sent.push(request.postDataJSON())
    }
  })
  return sent
}

/** Logged in, with no ticket and nothing selected. `shared`: what the windows follow. */
async function start(page: Page, baseURL: string | undefined, shared?: Partial<Selection>) {
  await logIn(page)
  const api = new Api(page, baseURL ?? '')
  await api.clear()
  if (shared !== undefined) await api.follow(shared)
  return api
}

test.afterEach(async ({ page, baseURL }) => {
  await new Api(page, baseURL ?? '').clear().catch(() => {})
})

test('a symbol chosen in one window is shown by every window that follows, and not by an unlinked one', async ({
  page,
  baseURL,
  context,
  errors,
}) => {
  const api = await start(page, baseURL)
  await page.goto('/#/workbench?symbol=SPX')
  const second = await windowAt(context, '/#/workbench?symbol=SPX')
  const alone = await windowAt(context, '/#/workbench?symbol=SPX&link=off')
  for (const one of [page, second, alone]) await shows(one, 'SPX')
  await expect(link(page)).toHaveAttribute('aria-pressed', 'true')
  await expect(link(alone)).toHaveAttribute('aria-pressed', 'false')

  await choose(page, 'spy')
  await shows(page, 'SPY')
  await shows(second, 'SPY')
  expect(await api.selection()).toEqual({ symbol: 'SPY', ticket: null })
  // And the other way round.
  await choose(second, 'AAPL')
  await shows(second, 'AAPL')
  await shows(page, 'AAPL')
  await shows(alone, 'SPX')
  expect(params(alone).get('link')).toBe('off')
  expect(params(page).has('link')).toBe(false)
  expect(errors).toEqual([])
})

test('a click on a ticket in one window brings its symbol and its ticket to every window that follows', async ({
  page,
  baseURL,
  context,
  errors,
}) => {
  const api = await start(page, baseURL, { symbol: 'SPX' })
  await page.goto('/#/workbench?symbol=SPX')
  const alone = await windowAt(context, '/#/workbench?symbol=SPX&link=off')
  // Opened by its address beside them: it moves nobody.
  const second = await windowAt(context, '/#/workbench?symbol=SPY')
  for (const [one, symbol] of [
    [page, 'SPX'],
    [alone, 'SPX'],
    [second, 'SPY'],
  ] as const) {
    await shows(one, symbol)
  }
  expect(await api.selection()).toEqual({ symbol: 'SPX', ticket: null })

  // An ask in the middle of the view, which the window that follows has too: a window that has just
  // moved can be centred a row away (mended 2026-12-21, WP-1.8, part 3b, on the owner's word).
  await second
    .getByTestId('chain-grid')
    .locator('[data-col="call.ask"]')
    .filter({ hasText: /^\d+\.\d\d$/ })
    .nth(10)
    .click()
  await expect(legs(second)).toHaveCount(1)
  await shows(page, 'SPY')
  await expect(legs(page)).toHaveCount(1)
  const made = await api.working()
  expect(made.underlying).toBe('SPY')
  // The next click, in the window that followed, is on the same ticket and the same contract. Not
  // its first ask in view, which was another row twice under load.
  const [bought] = made.body.legs
  await page
    .getByTestId('chain-grid')
    .locator(
      `[data-expiration="${bought.expiration}"][data-strike="${bought.strike}"] [data-col="call.ask"]`,
    )
    .click()
  await expect(page.getByTestId('chain-grid').getByTestId('quantity')).toHaveText('+2')
  await expect(second.getByTestId('chain-grid').getByTestId('quantity')).toHaveText('+2')
  expect(await api.list('SPY')).toHaveLength(1)
  await shows(alone, 'SPX')
  await expect(legs(alone)).toHaveCount(0)
  expect(errors).toEqual([])
})

test('an unlinked window stands on its own: it moves no other, keeps its link over a reload, and is linked again', async ({
  page,
  baseURL,
  context,
  errors,
}) => {
  const api = await start(page, baseURL, { symbol: 'SPX' })
  await page.goto('/#/workbench?symbol=SPX')
  const second = await windowAt(context, '/#/workbench?symbol=SPX')
  await shows(page, 'SPX')
  await shows(second, 'SPX')
  const sent = choices(page)
  await link(page).click()
  await expect(link(page)).toHaveAttribute('aria-pressed', 'false')
  await expect(link(page)).toHaveAttribute('title', /^Unlinked: /)
  expect(params(page).get('link')).toBe('off')

  // Neither its symbol nor an edit of its ticket writes the selection.
  await choose(page, 'AAPL')
  await shows(page, 'AAPL')
  await buyOne(page)
  await expect(legs(page)).toHaveCount(1)
  await expect.poll(async () => (await api.list('AAPL')).length).toBe(1)
  await page.waitForTimeout(500)
  expect(sent).toEqual([])
  expect(await api.selection()).toEqual({ symbol: 'SPX', ticket: null })
  await shows(second, 'SPX')

  // It does not follow, also not after a reload and not after another screen.
  await choose(second, 'SPY')
  await shows(second, 'SPY')
  await shows(page, 'AAPL')
  await page.reload()
  await shows(page, 'AAPL')
  await expect(legs(page)).toHaveCount(1)
  await page.getByTestId('screens').click()
  await page.getByRole('menuitem', { name: 'Status', exact: true }).click()
  await expect(page.getByRole('main', { name: 'Status' })).toBeVisible()
  await page.getByTestId('screens').click()
  await page.getByRole('menuitem', { name: 'Workbench', exact: true }).click()
  await shows(page, 'AAPL')
  await expect(link(page)).toHaveAttribute('aria-pressed', 'false')

  // Linked again it shows the shared symbol at once, and tells nobody anything.
  await link(page).click()
  await shows(page, 'SPY')
  expect(params(page).has('link')).toBe(false)
  expect(sent).toEqual([])
  await choose(second, 'SPX')
  await shows(page, 'SPX')
  // A linked window comes back from another screen to the shared symbol.
  await page.goto('/#/status')
  await expect(page.getByRole('main', { name: 'Status' })).toBeVisible()
  await choose(second, 'SPY')
  await shows(second, 'SPY')
  await page.getByTestId('screens').click()
  await page.getByRole('menuitem', { name: 'Workbench', exact: true }).click()
  await shows(page, 'SPY')
  expect(errors).toEqual([])
})

test('an unlinked window keeps its ticket while another ticket of its symbol is selected elsewhere', async ({
  page,
  baseURL,
  errors,
}) => {
  // Turned round 2026-12-21 (WP-1.8, part 3b; decision 1 of its brainstorm takes back decision 1 of
  // part 3): until then an unlinked window showed a ticket of its own symbol selected elsewhere.
  const api = await start(page, baseURL)
  const own = await api.create('SPX', [option(1, 6200, 'call')])
  await page.goto('/#/workbench?symbol=SPX&link=off')
  await shows(page, 'SPX')
  await expect(legs(page)).toHaveCount(1)
  const other = await api.create('SPX', [option(1, 6200, 'call'), option(-1, 6250, 'call')])
  await api.select(other.id)
  await page.waitForTimeout(500)
  await expect(legs(page)).toHaveCount(1)
  await api.follow({ symbol: 'SPY' })
  await page.waitForTimeout(500)
  await shows(page, 'SPX')
  await expect(legs(page)).toHaveCount(1)
  // Its address holds its ticket (UI-02, reworded 2026-12-20).
  await expect.poll(() => params(page).get('ticket')).toBe(own.id)
  expect(errors).toEqual([])
})

test('a window shows the symbol of its address, opened or loaded again, and follows from the next choice on', async ({
  page,
  baseURL,
  context,
  errors,
}) => {
  const api = await start(page, baseURL, { symbol: 'SPX' })
  await page.goto('/#/workbench?symbol=SPX')
  await shows(page, 'SPX')
  const second = await context.newPage()
  const sent = choices(second)
  await second.goto('/#/workbench?symbol=SPY')
  await shows(second, 'SPY')
  await second.reload()
  await shows(second, 'SPY')
  await page.waitForTimeout(500)
  await shows(page, 'SPX')
  expect(sent).toEqual([])
  expect(await api.selection()).toEqual({ symbol: 'SPX', ticket: null })

  // Without a symbol it is the shared one, and the address says so then; not the one that this
  // browser had last (SPY here).
  const third = await windowAt(context, '/#/workbench')
  await shows(third, 'SPX')
  // The next choice moves all of them.
  await choose(page, 'AAPL')
  for (const one of [page, second, third]) await shows(one, 'AAPL')
  // Where nothing is shared it is the browser's last one, and nobody is told.
  await api.select(null)
  await page.waitForTimeout(300)
  await shows(page, 'AAPL')
  const fourth = await windowAt(context, '/#/workbench')
  await shows(fourth, 'AAPL')
  expect(await api.selection()).toEqual({ symbol: null, ticket: null })
  expect(errors).toEqual([])
})

test('an address with a ticket opens that ticket with its symbol, once, and selects it', async ({
  page,
  baseURL,
  context,
  errors,
}) => {
  const api = await start(page, baseURL, { symbol: 'SPX' })
  const older = await api.create('SPY', [shares(300)])
  await api.create('SPY', [shares(100), { ...shares(200), held: true, cost: 1 }])
  await page.goto('/#/workbench?symbol=SPX')
  await shows(page, 'SPX')
  const second = await windowAt(context, `/#/workbench?symbol=AAPL&ticket=${older.id}`)
  // The ticket's symbol, whatever the address says beside it, and that ticket, not the newest.
  await shows(second, 'SPY')
  await expect(legs(second)).toHaveCount(1)
  expect(params(second).has('ticket')).toBe(false)
  expect(await api.selection()).toEqual({ symbol: 'SPY', ticket: older.id })
  await shows(page, 'SPY')
  await expect(legs(page)).toHaveCount(1)
  // Then it follows as any other.
  await choose(page, 'SPX')
  await shows(second, 'SPX')
  expect(errors).toEqual([])
})

test('an address with a ticket in an unlinked window opens it there and writes no selection', async ({
  page,
  baseURL,
  context,
  errors,
}) => {
  const api = await start(page, baseURL, { symbol: 'SPX' })
  const older = await api.create('SPY', [shares(300)])
  await api.create('SPY', [shares(100), { ...shares(200), held: true, cost: 1 }])
  await page.goto('/#/workbench?symbol=SPX')
  await shows(page, 'SPX')
  const second = await windowAt(context, `/#/workbench?link=off&ticket=${older.id}`)
  await shows(second, 'SPY')
  await expect(legs(second)).toHaveCount(1)
  // The id stays in its address: a reload finds it again (UI-02, reworded 2026-12-20; until then it
  // left the address).
  expect([...params(second).keys()].sort()).toEqual(['link', 'open', 'symbol', 'ticket'])
  expect(params(second).get('ticket')).toBe(older.id)
  expect(await api.selection()).toEqual({ symbol: 'SPX', ticket: null })
  // What is selected elsewhere does not put the symbol's newest ticket in its place.
  await choose(page, 'AAPL')
  await shows(page, 'AAPL')
  await second.waitForTimeout(500)
  await shows(second, 'SPY')
  await expect(legs(second)).toHaveCount(1)
  expect(errors).toEqual([])
})

// The cases that the brainstorm of WP-1.8, part 3b saw on two windows (2026-12-20), as decided
// (decisions 1, 2 and 7, detail h): each failed first on the tree of part 3, as seen there.

test('an unlinked window opened on a ticket keeps it beside the selected one, also over a reload', async ({
  page,
  baseURL,
  context,
  errors,
}) => {
  // Seen 2026-12-20: B showed the selected ticket at once and not its own, and a reload lost it.
  const api = await start(page, baseURL)
  const older = await api.create('SPX', [option(1, 6200, 'call')])
  const selected = await api.create('SPX', [option(1, 6200, 'call'), option(-1, 6250, 'call')])
  await api.select(selected.id)
  await page.goto('/#/workbench?symbol=SPX')
  await expect(legs(page)).toHaveCount(2)
  const alone = await windowAt(context, `/#/workbench?link=off&ticket=${older.id}`)
  await shows(alone, 'SPX')
  await expect(legs(alone)).toHaveCount(1)
  expect(params(alone).get('ticket')).toBe(older.id)
  await alone.waitForTimeout(500)
  await expect(legs(alone)).toHaveCount(1)
  await alone.reload()
  await shows(alone, 'SPX')
  await expect(legs(alone)).toHaveCount(1)
  expect(params(alone).get('ticket')).toBe(older.id)
  // A's next click is on the selected ticket; B keeps its own.
  await buyAt(page, 6050)
  await expect(legs(page)).toHaveCount(3)
  await alone.waitForTimeout(500)
  await expect(legs(alone)).toHaveCount(1)
  expect(await api.selection()).toEqual({ symbol: 'SPX', ticket: selected.id })
  expect(errors).toEqual([])
})

test("a saved ticket loaded in an unlinked window goes into that window's ticket alone", async ({
  page,
  baseURL,
  context,
  errors,
}) => {
  // Seen 2026-12-20: Load in B went into the one ticket that both windows showed.
  const api = await start(page, baseURL)
  const shared = await api.create('SPX', [option(1, 6200, 'call')])
  const own = await api.create('SPX', [option(1, 6300, 'call')])
  const kept = await api.create('SPX', [option(1, 6050, 'call'), option(-1, 6100, 'call')], {
    name: 'A spread to load',
  })
  await api.save(kept.id)
  await api.delete(kept.id)
  await api.select(shared.id)
  await page.goto('/#/workbench?symbol=SPX')
  await expect(legs(page)).toHaveCount(1)
  const alone = await windowAt(context, `/#/workbench?link=off&ticket=${own.id}`)
  await shows(alone, 'SPX')
  await expect(legs(alone)).toHaveCount(1)
  await tickets(alone)
  await alone
    .getByRole('list', { name: 'Saved tickets of SPX' })
    .getByRole('button', { name: /^A spread to load/ })
    .click()
  await expect(legs(alone)).toHaveCount(2)
  await expect.poll(async () => (await api.ticket(own.id)).body.legs.length).toBe(2)
  expect((await api.ticket(shared.id)).body.legs).toHaveLength(1)
  await page.waitForTimeout(500)
  await expect(legs(page)).toHaveCount(1)
  expect(await api.selection()).toEqual({ symbol: 'SPX', ticket: shared.id })
  expect(errors).toEqual([])
})

test("an unlinked window without a ticket takes none from another window's first click, and finds it at its own", async ({
  page,
  baseURL,
  context,
  errors,
}) => {
  // Seen 2026-12-20: A's first click made T1 and selected it, and B showed it at once. B's first
  // click looks at the symbol's list once more (detail h), so the symbol still gets one ticket.
  const api = await start(page, baseURL)
  await page.goto('/#/workbench?symbol=SPX')
  const alone = await windowAt(context, '/#/workbench?symbol=SPX&link=off')
  await shows(page, 'SPX')
  await shows(alone, 'SPX')
  await buyAt(page, 6050)
  await expect(legs(page)).toHaveCount(1)
  await alone.waitForTimeout(500)
  await expect(legs(alone)).toHaveCount(0)
  await buyAt(alone, 6050)
  await expect(legs(alone)).toHaveCount(1)
  await expect(said(alone)).toHaveText(
    'Another ticket has taken the place of the one shown: a change that still waited was not made.',
  )
  const made = await api.list('SPX')
  expect(made).toHaveLength(1)
  await expect.poll(() => params(alone).get('ticket')).toBe(made[0].id)
  expect(errors).toEqual([])
})

test('an address with a ticket that is gone says so, and shows its symbol or the shared one', async ({
  page,
  baseURL,
  errors,
}) => {
  await start(page, baseURL, { symbol: 'SPX' })
  const gone = 'The ticket of this address is not there any more.'
  await page.goto('/#/workbench?symbol=SPY&ticket=000000000000')
  await shows(page, 'SPY')
  await expect(said(page)).toHaveText(gone)
  expect(params(page).has('ticket')).toBe(false)
  for (const address of ['/#/workbench?ticket=000000000000', '/#/workbench?link=off&ticket=0']) {
    await page.goto(address)
    await shows(page, 'SPX')
    await expect(said(page)).toHaveText(gone)
    expect(params(page).has('ticket')).toBe(false)
  }
  // The browser reports the 404 itself: the answer that was looked for.
  expect(errors.filter((text) => !/404/.test(text))).toEqual([])
})

test('a hidden window changes at once, and asks for nothing until it is shown', async ({
  page,
  baseURL,
  context,
  errors,
}) => {
  const api = await start(page, baseURL, { symbol: 'SPX' })
  const ticket = await api.create('SPX', [option(1, 6200, 'call')])
  await api.select(ticket.id)
  await page.goto('/#/workbench?symbol=SPX')
  const second = await context.newPage()
  const asked: string[] = []
  second.on('request', (request) => {
    const { pathname, search } = new URL(request.url())
    if (pathname.startsWith('/api/')) asked.push(`${request.method()} ${pathname}${search}`)
  })
  second.on('websocket', (ws) =>
    ws.on('framesent', ({ payload }) => {
      if (/"(subscribe|change)"/.test(String(payload))) asked.push(String(payload))
    }),
  )
  await second.goto('/?wire=json#/workbench?symbol=SPX')
  await shows(second, 'SPX')
  await expect(legs(second)).toHaveCount(1)
  await hide(second, true)
  // The suite's backend ends what a hidden page shows after 2 s.
  await second.waitForTimeout(3000)
  asked.length = 0
  await choose(page, 'SPY')
  await shows(page, 'SPY')
  await expect(box(second)).toHaveValue('SPY')
  expect(params(second).get('symbol')).toBe('SPY')
  await second.waitForTimeout(1500)
  expect(asked).toEqual([])

  await hide(second, false)
  await shows(second, 'SPY')
  // The symbol it left is not asked for again.
  expect(asked.filter((what) => what.includes('SPX'))).toEqual([])
  expect(asked.some((what) => what.includes('"chain":{"underlying":"SPY"}'))).toBe(true)
  expect(errors).toEqual([])
})

for (const linked of [true, false]) {
  test(`a wrong symbol is said at the box and moves no window: ${linked ? 'linked' : 'unlinked'}`, async ({
    page,
    baseURL,
    context,
    errors,
  }) => {
    const api = await start(page, baseURL, { symbol: 'SPX' })
    await page.goto(`/#/workbench?symbol=SPX${linked ? '' : '&link=off'}`)
    const second = await windowAt(context, '/#/workbench?symbol=SPX')
    await shows(page, 'SPX')
    await shows(second, 'SPX')
    const sent = choices(page)
    const height = async () => (await page.locator('header.topbar').boundingBox())?.height
    const before = await height()
    const wrong = ['NOPE', '/ES', 'BRK/B']
    for (const symbol of wrong) {
      await choose(page, symbol.toLowerCase())
      await expect(refused(page)).toHaveText(
        `${symbol} was not opened: the broker knows no stock, ETF or index of this symbol.`,
      )
      await expect(refused(page)).toBeInViewport({ ratio: 1 })
      // What was typed stays, to be mended.
      await expect(box(page)).toHaveValue(symbol)
      await expect(box(page)).toHaveAttribute('aria-invalid', 'true')
      await expect(box(page)).toBeFocused()
    }
    // A symbol is a field of the message, as it is named: one request a choice, also for one that
    // was refused before. An unlinked window sends none.
    await choose(page, 'NOPE')
    if (linked) await expect.poll(() => sent.length).toBe(4)
    await expect(refused(page)).toBeVisible()
    expect(sent).toEqual(linked ? [...wrong, 'NOPE'].map((symbol) => ({ symbol })) : [])
    expect(await height()).toBe(before)

    // No window has moved, and the browser keeps no wrong one.
    expect(await api.selection()).toEqual({ symbol: 'SPX', ticket: null })
    for (const one of [page, second]) {
      await expect(one.getByRole('treegrid', { name: 'Option chain of SPX' })).toBeVisible()
      expect(params(one).get('symbol')).toBe('SPX')
    }
    expect(await page.evaluate(() => localStorage.getItem('s3t.workbench.symbol'))).toBe('SPX')

    // Esc gives the window's symbol back; so does leaving the box.
    await page.keyboard.press('Escape')
    await expect(refused(page)).toBeHidden()
    await expect(box(page)).toHaveValue('SPX')
    await expect(box(page)).toHaveAttribute('aria-invalid', 'false')
    await choose(page, 'NOPE')
    await expect(refused(page)).toBeVisible()
    await page.getByTestId('ticket-name').click({ force: true })
    await expect(refused(page)).toBeHidden()
    await expect(box(page)).toHaveValue('SPX')
    // A right one opens as ever, and the typing takes the word away.
    await choose(page, 'NOPE')
    await expect(refused(page)).toBeVisible()
    await box(page).fill('SP')
    await expect(refused(page)).toBeHidden()
    await choose(page, 'SPY')
    await shows(page, 'SPY')
    await shows(second, linked ? 'SPY' : 'SPX')
    expect(errors.filter((text) => !/404/.test(text))).toEqual([])
  })

  test(`a symbol while the broker cannot be asked is said at the box: ${linked ? 'linked' : 'unlinked'}`, async ({
    page,
    baseURL,
    control,
    errors,
  }) => {
    test.setTimeout(60_000)
    const api = await start(page, baseURL, { symbol: 'SPX' })
    await page.goto(`/#/workbench?symbol=SPX${linked ? '' : '&link=off'}`)
    await shows(page, 'SPX')
    // The broker's client tries five times, with waits of up to 15 s in all: more than the 10 s of
    // every other call of the page.
    await control.restFail(50)
    try {
      const unseen = linked ? 'AWAYA' : 'AWAYB'
      await choose(page, unseen)
      await expect(box(page)).toHaveAttribute('aria-busy', 'true')
      await expect(box(page)).toHaveValue(unseen)
      await expect(refused(page)).toContainText(`${unseen} was not opened: the broker`, {
        timeout: 20_000,
      })
      await expect(refused(page)).toContainText(
        linked
          ? 'the broker cannot be asked now, and this symbol was not opened here before.'
          : 'the broker cannot be asked now.',
      )
      await expect(box(page)).toHaveAttribute('aria-busy', 'false')
      expect(await api.selection()).toEqual({ symbol: 'SPX', ticket: null })
      expect(params(page).get('symbol')).toBe('SPX')
    } finally {
      await control.restMend()
    }
    expect(errors.filter((text) => !/503/.test(text))).toEqual([])
  })
}

test('what is being typed stays while another window moves this one', async ({
  page,
  baseURL,
  context,
  errors,
}) => {
  await start(page, baseURL, { symbol: 'SPX' })
  await page.goto('/#/workbench?symbol=SPX')
  const second = await windowAt(context, '/#/workbench?symbol=SPX')
  await shows(page, 'SPX')
  await shows(second, 'SPX')
  await box(page).fill('AAP')
  await choose(second, 'SPY')
  await expect(page.getByRole('treegrid', { name: 'Option chain of SPY' })).toBeVisible()
  await expect(box(page)).toHaveValue('AAP')
  await box(page).press('End')
  await page.keyboard.type('L')
  await page.keyboard.press('Enter')
  await shows(page, 'AAPL')
  await shows(second, 'AAPL')
  await box(page).fill('x')
  await page.keyboard.press('Escape')
  await expect(box(page)).toHaveValue('AAPL')
  expect(errors).toEqual([])
})

// What stands open on a ticket, and what still waits, when another ticket takes its place (decision 7
// of 2026-12-19; WB-04). The first two are the faults of two windows carried from WP-1.7R, part 3b.

test('an open quantity control closes when another ticket takes the place, also where that has the same leg', async ({
  page,
  baseURL,
  errors,
}) => {
  const api = await start(page, baseURL)
  const one = await api.create('SPX', [option(1, 6200, 'call')])
  const other = await api.create('SPX', [option(-3, 6200, 'call')])
  await api.select(one.id)
  await page.goto('/#/workbench?symbol=SPX')
  await shows(page, 'SPX')
  await expect(legs(page)).toHaveCount(1)

  // In the ticket: the row of the other ticket is of the same contract, so the row alone does not say
  // that the control is another ticket's.
  const inTicket = page.getByTestId('ticket-quantity-control')
  await legs(page).getByTestId('ticket-quantity').click()
  await expect(inTicket).toBeVisible()
  await api.select(other.id)
  await expect(legs(page).getByTestId('ticket-quantity')).toHaveText('−3')
  await expect(inTicket).toBeHidden()

  // In the chain, on a contract that neither ticket has: at 0, where a step makes a leg.
  const inChain = page.getByTestId('quantity-control')
  await page
    .getByTestId('chain-grid')
    .locator(`[data-expiration="${FIRST}"][data-strike="6050"] [data-col="call.quantity"]`)
    .click()
  await expect(inChain).toBeVisible()
  await api.select(one.id)
  await expect(legs(page).getByTestId('ticket-quantity')).toHaveText('+1')
  await expect(inChain).toBeHidden()
  expect((await api.ticket(one.id)).revision).toBe(1)
  expect((await api.ticket(other.id)).revision).toBe(1)
  await expect(said(page)).toHaveCount(0)
  expect(errors).toEqual([])
})

for (const how of ['selected', 'deleted'] as const) {
  test(`a quantity that is being typed is sent to no ticket when another one takes the place: ${how} elsewhere`, async ({
    page,
    baseURL,
    errors,
  }) => {
    const api = await start(page, baseURL)
    const other = await api.create('SPY', [shares(300)])
    const one = await api.create('SPY', [shares(100)])
    await api.select(one.id)
    await page.goto('/#/workbench?symbol=SPY')
    await expect(legs(page).getByTestId('ticket-quantity')).toHaveText('+100')
    // Collapsed, the payoff asks nothing of the ticket that goes.
    await page.getByTestId('payoff').getByTestId('collapse').click()
    const control = page.getByTestId('ticket-quantity-control')
    await legs(page).getByTestId('ticket-quantity').click()
    await control.getByLabel('Quantity', { exact: true }).fill('250')
    // After a deletion the next ticket comes in one step, with a row of shares as this one had.
    if (how === 'selected') await api.select(other.id)
    else await api.delete(one.id)
    await expect(legs(page).getByTestId('ticket-quantity')).toHaveText('+300')
    await expect(control).toBeHidden()
    await page.waitForTimeout(500)
    if (how === 'selected') expect((await api.ticket(one.id)).revision).toBe(1)
    const now = await api.ticket(other.id)
    expect([now.revision, now.body.legs[0].quantity]).toEqual([1, 300])
    expect(errors).toEqual([])
  })
}

/** The first edit of a page waits at the door until it is let through: what is clicked after it
 * waits for its turn. */
async function holdEdit(page: Page): Promise<{ come: Promise<void>; go: () => void }> {
  let go: () => void = () => {}
  let came: () => void = () => {}
  const come = new Promise<void>((resolve) => (came = resolve))
  const gate = new Promise<void>((resolve) => (go = resolve))
  let first = true
  await page.route(/\/api\/tickets\/[^/]+$/, async (route) => {
    if (route.request().method() === 'PUT' && first) {
      first = false
      came()
      await gate
    }
    await route.continue()
  })
  return { come, go }
}

test('an edit that still waited when another ticket took the place is made on neither, and that is said', async ({
  page,
  baseURL,
  errors,
}) => {
  const api = await start(page, baseURL)
  const one = await api.create('SPX', [option(1, 6200, 'call')])
  const other = await api.create('SPX', [option(-1, 5800, 'put')])
  await api.select(one.id)
  await page.goto('/#/workbench?symbol=SPX')
  await shows(page, 'SPX')
  await expect(legs(page)).toHaveCount(1)
  const held = await holdEdit(page)
  await buyOne(page)
  await held.come
  await buyOne(page)
  await buyOne(page)
  await api.select(other.id)
  await expect(legs(page).getByTestId('ticket-quantity')).toHaveText('−1')
  held.go()
  await expect(said(page)).toHaveText(
    'Another ticket has taken the place of the one shown: a change that still waited was not made.',
  )
  // The first had gone out: it is made on its own ticket. The two that waited are nowhere.
  await expect.poll(async () => (await api.ticket(one.id)).revision).toBe(2)
  await page.waitForTimeout(500)
  expect((await api.ticket(one.id)).body.legs.map((leg) => leg.quantity)).toEqual([1, 1])
  expect((await api.ticket(other.id)).revision).toBe(1)
  // The next click is of the ticket that is shown.
  await buyOne(page)
  await expect(legs(page)).toHaveCount(2)
  await expect(said(page)).toHaveCount(0)
  expect((await api.ticket(other.id)).revision).toBe(2)
  expect(errors).toEqual([])
})

test('an edit that still waited when the window followed another symbol is not made, and that is said there', async ({
  page,
  baseURL,
  context,
  errors,
}) => {
  const api = await start(page, baseURL)
  const one = await api.create('SPX', [option(1, 6200, 'call')])
  await api.select(one.id)
  await page.goto('/#/workbench?symbol=SPX')
  const second = await windowAt(context, '/#/workbench?symbol=SPX')
  await shows(page, 'SPX')
  await shows(second, 'SPX')
  await expect(legs(page)).toHaveCount(1)
  const held = await holdEdit(page)
  await buyOne(page)
  await held.come
  await buyOne(page)
  await choose(second, 'SPY')
  await shows(page, 'SPY')
  held.go()
  await expect(said(page)).toHaveText(
    'This window moved from SPX to SPY: a change of the SPX ticket that still waited was not made.',
  )
  await expect(said(second)).toHaveCount(0)
  await expect.poll(async () => (await api.ticket(one.id)).revision).toBe(2)
  await page.waitForTimeout(500)
  expect((await api.ticket(one.id)).body.legs.map((leg) => leg.quantity)).toEqual([1, 1])
  expect(await api.list('SPY')).toEqual([])
  expect(errors).toEqual([])
})

// A link by the ticket (WP-1.8, part 3b; decided 2026-12-20, the brainstorm's decisions 1 to 8 and the
// details a to h): an unlinked window keeps its own symbol and its own ticket.

test('two windows on a symbol, one unlinked: Clear there starts a ticket of its own, and neither moves the other', async ({
  page,
  baseURL,
  context,
  errors,
}) => {
  const api = await start(page, baseURL, { symbol: 'SPX' })
  await page.goto('/#/workbench?symbol=SPX')
  const alone = await windowAt(context, '/#/workbench?symbol=SPX')
  await shows(page, 'SPX')
  await shows(alone, 'SPX')
  await buyAt(page, 6050)
  await expect(legs(alone)).toHaveCount(1)
  await expect.poll(() => api.selected()).not.toBeNull()
  const t1 = await api.selected()
  // Unlinked, it keeps the ticket it showed, and holds its id in its address (decision 2).
  await link(alone).click()
  await expect.poll(() => params(alone).get('ticket')).toBe(t1)
  await expect(legs(alone)).toHaveCount(1)

  // Clear there: a ticket of its own; the other keeps T1 with its leg, and the selection stays.
  await ticketPanel(alone).getByRole('button', { name: 'Clear' }).click()
  await expect(legs(alone)).toHaveCount(0)
  await expect.poll(() => params(alone).get('ticket')).not.toBe(t1)
  const t2 = params(alone).get('ticket')
  expect(t2).toBeTruthy()
  await expect(legs(page)).toHaveCount(1)
  // Neither window's edits move the other.
  await buyAt(alone, 6100)
  await buyAt(page, 6150)
  await expect(legs(alone)).toHaveCount(1)
  await expect(legs(page)).toHaveCount(2)
  await page.waitForTimeout(500)
  await expect(legs(alone)).toHaveCount(1)
  expect(await api.selection()).toEqual({ symbol: 'SPX', ticket: t1 })
  // A reload finds its ticket again.
  await alone.reload()
  await shows(alone, 'SPX')
  await expect(legs(alone)).toHaveCount(1)
  expect(params(alone).get('ticket')).toBe(t2)

  // Clear in the linked window selects a new ticket; the unlinked one keeps its own.
  await ticketPanel(page).getByRole('button', { name: 'Clear' }).click()
  await expect(legs(page)).toHaveCount(0)
  await expect.poll(() => api.selected()).not.toBe(t1)
  const t3 = await api.selected()
  expect([t1, t2]).not.toContain(t3)
  await expect(ticketPanel(page).getByRole('button', { name: 'Clear' })).toBeDisabled()
  await page.waitForTimeout(500)
  await expect(legs(alone)).toHaveCount(1)
  // Linked again it shows the shared ticket at once, and the id leaves its address.
  await link(alone).click()
  await expect(legs(alone)).toHaveCount(0)
  expect(params(alone).has('ticket')).toBe(false)
  expect(await api.selection()).toEqual({ symbol: 'SPX', ticket: t3 })
  expect((await api.list('SPX')).map((one) => one.id).sort()).toEqual([t1, t2, t3].sort())
  expect(errors).toEqual([])
})

test("the menu of tickets lists the symbol's working tickets, told apart; one is shown from it, copied, and deleted", async ({
  page,
  baseURL,
  context,
  errors,
}) => {
  const api = await start(page, baseURL)
  const t1 = await api.create('SPX', [option(1, 6200, 'call')])
  const t2 = await api.create('SPX', [option(1, 6200, 'call'), option(-1, 6250, 'call')])
  const t3 = await api.create('SPX', [option(-1, 6100, 'put')])
  await api.select(t3.id)
  await page.goto('/#/workbench?symbol=SPX')
  await expect(legs(page)).toHaveCount(1)
  const alone = await windowAt(context, `/#/workbench?link=off&ticket=${t2.id}`)
  await expect(legs(alone)).toHaveCount(2)

  // The one changed last first, told apart by their legs; the one shown is marked.
  await tickets(page)
  const list = await workingList(page)
  const items = list.getByRole('listitem')
  await expect(items).toHaveCount(3)
  await expect(items.nth(0)).toContainText('−1 6100 P · 31 Dec')
  await expect(items.nth(0)).toContainText('shown here')
  await expect(items.nth(1)).toContainText('+1 6200 C −1 6250 C · 31 Dec')
  await expect(items.nth(2)).toContainText('+1 6200 C · 31 Dec')
  await expect(items.nth(0).getByRole('button').first()).toHaveAttribute('aria-current', 'true')
  await expect(items.nth(1).getByRole('button').first()).not.toHaveAttribute('aria-current')
  // A click shows one in the linked window and selects it; the unlinked one keeps its own.
  await items.nth(2).getByRole('button').first().click()
  await expect.poll(() => api.selected()).toBe(t1.id)
  await expect(ticketPanel(page).locator(`[data-leg="new|${FIRST}|6200|call"]`)).toBeVisible()
  await expect(legs(page)).toHaveCount(1)
  await page.waitForTimeout(500)
  await expect(legs(alone)).toHaveCount(2)

  // Copy in the unlinked window: a ticket with its legs, held there; nobody else moves.
  const menu = await tickets(alone)
  await menu.getByRole('button', { name: 'Copy', exact: true }).click()
  await expect.poll(() => params(alone).get('ticket')).not.toBe(t2.id)
  const t4 = params(alone).get('ticket') ?? ''
  expect([t1.id, t2.id, t3.id]).not.toContain(t4)
  const copy = await api.ticket(t4)
  expect(copy.body.legs.map((one) => [one.quantity, one.strike])).toEqual([
    [1, 6200],
    [-1, 6250],
  ])
  expect(copy.body.name ?? null).toBeNull()
  await expect(legs(alone)).toHaveCount(2)
  expect(await api.selected()).toBe(t1.id)

  // Its ticket, deleted from the other window's list (a second click in its row): it shows none
  // and says so, and its next click makes a ticket of its own (decision 8).
  await tickets(page)
  const first = (await workingList(page)).getByRole('listitem').nth(0)
  await expect(first).toContainText('+1 6200 C −1 6250 C · 31 Dec')
  const bin = first.getByRole('button', { name: /^Delete the ticket/ })
  await bin.click()
  await expect(bin).toHaveText('Delete')
  await bin.click()
  await expect.poll(async () => (await api.list('SPX')).map((one) => one.id)).not.toContain(t4)
  await expect(said(alone)).toHaveText('The ticket shown here was deleted elsewhere')
  await expect(legs(alone)).toHaveCount(0)
  await expect.poll(() => params(alone).has('ticket')).toBe(false)
  await buyAt(alone, 6050)
  await expect(legs(alone)).toHaveCount(1)
  await expect.poll(() => params(alone).get('ticket')).toBeTruthy()
  const t5 = params(alone).get('ticket') ?? ''
  expect([t1.id, t2.id, t3.id, t4]).not.toContain(t5)
  expect(await api.selected()).toBe(t1.id)
  expect(errors).toEqual([])
})

test('a window that follows comes back to a symbol with the ticket selected last there, not the newest', async ({
  page,
  baseURL,
  context,
  errors,
}) => {
  // Decision 3: the newest is often an unlinked window's, which the linked ones would then share.
  const api = await start(page, baseURL)
  const t1 = await api.create('SPX', [option(1, 6200, 'call')])
  await api.select(t1.id)
  await page.goto('/#/workbench?symbol=SPX')
  const alone = await windowAt(context, '/#/workbench?symbol=SPX&link=off')
  await expect(legs(alone)).toHaveCount(1)
  await ticketPanel(alone).getByRole('button', { name: 'Clear' }).click()
  await expect(legs(alone)).toHaveCount(0)
  await buyAt(alone, 6050)
  await expect(legs(alone)).toHaveCount(1)
  expect((await api.list('SPX'))[0].id).toBe(params(alone).get('ticket'))
  await choose(page, 'AAPL')
  await shows(page, 'AAPL')
  await choose(page, 'SPX')
  await shows(page, 'SPX')
  await expect(ticketPanel(page).locator(`[data-leg="new|${FIRST}|6200|call"]`)).toBeVisible()
  expect(await api.selection()).toEqual({ symbol: 'SPX', ticket: t1.id })
  expect(errors).toEqual([])
})

test('three windows, two of them linked: what those do moves each other and not the third, and what the third does moves nobody', async ({
  page,
  baseURL,
  context,
  errors,
}) => {
  const api = await start(page, baseURL, { symbol: 'SPX' })
  const t1 = await api.create('SPX', [option(1, 6200, 'call')])
  await api.select(t1.id)
  await page.goto('/#/workbench?symbol=SPX')
  const alone = await windowAt(context, `/#/workbench?link=off&ticket=${t1.id}`)
  const third = await context.newPage()
  const asked: string[] = []
  third.on('request', (request) => {
    const { pathname, search } = new URL(request.url())
    if (pathname.startsWith('/api/')) asked.push(`${request.method()} ${pathname}${search}`)
  })
  third.on('websocket', (ws) => {
    ws.on('framesent', ({ payload }) => {
      if (/"(subscribe|change)"/.test(String(payload))) asked.push(String(payload))
    })
    ws.on('framereceived', ({ payload }) => {
      if (/REFUSAL_KIND_HIDDEN/.test(String(payload))) asked.push(`refused: ${String(payload)}`)
    })
  })
  await third.goto('/?wire=json#/workbench?symbol=SPX')
  for (const one of [page, alone, third]) await expect(legs(one)).toHaveCount(1)

  // New in one linked window: the other follows, the unlinked one does not.
  const menu = await tickets(page)
  await menu.getByRole('button', { name: 'New', exact: true }).click()
  await expect(legs(page)).toHaveCount(0)
  await expect(legs(third)).toHaveCount(0)
  await expect.poll(() => api.selected()).not.toBe(t1.id)
  const t2 = await api.selected()
  await page.waitForTimeout(500)
  await expect(legs(alone)).toHaveCount(1)

  // The unlinked window's Copy and its choice of SPY move nobody; it shows SPY's newest, held in its
  // address (detail a).
  await (await tickets(alone)).getByRole('button', { name: 'Copy', exact: true }).click()
  await expect.poll(() => params(alone).get('ticket')).not.toBe(t1.id)
  const t3 = params(alone).get('ticket') ?? ''
  const spy = await api.create('SPY', [shares(100)])
  await choose(alone, 'SPY')
  await shows(alone, 'SPY')
  await expect(legs(alone)).toHaveCount(1)
  await expect.poll(() => params(alone).get('ticket')).toBe(spy.id)
  await shows(page, 'SPX')
  await shows(third, 'SPX')
  expect(await api.selection()).toEqual({ symbol: 'SPX', ticket: t2 })

  // Its copy, taken from the list in a linked window, is selected, and the other linked one follows.
  await tickets(third)
  const first = (await workingList(third)).getByRole('listitem').nth(0)
  await expect(first).toContainText('+1 6200 C · 31 Dec')
  await first.getByRole('button').first().click()
  await expect.poll(() => api.selected()).toBe(t3)
  await expect(legs(page)).toHaveCount(1)
  await expect(legs(third)).toHaveCount(1)

  // Hidden while the other clears: it changes at once and asks the broker for nothing until it is
  // shown (SUB-04). A subscription it sends then is refused at once by the backend.
  await hide(third, true)
  await third.waitForTimeout(3000)
  asked.length = 0
  await ticketPanel(page).getByRole('button', { name: 'Clear' }).click()
  await expect(legs(page)).toHaveCount(0)
  await expect(legs(third)).toHaveCount(0)
  await expect.poll(() => api.selected()).not.toBe(t3)
  const t4 = (await api.selected()) ?? ''
  await third.waitForTimeout(1500)
  expect(asked.filter((what) => what.startsWith('GET') || what.startsWith('POST'))).toEqual([])
  expect(asked.filter((what) => /"(chain|quotes)"/.test(what))).toEqual([])
  const sent = asked.filter((what) => !what.startsWith('refused'))
  expect(sent.every((what) => what.includes(t4))).toBe(true)
  expect(asked.filter((what) => what.startsWith('refused'))).toHaveLength(sent.length)
  await hide(third, false)
  await expect
    .poll(() => asked.some((what) => what.includes(t4) && /"subscribe"/.test(what)))
    .toBe(true)
  await expect(legs(third)).toHaveCount(0)
  expect(errors).toEqual([])
})

test('a symbol gets one ticket from two windows, also where one of them is unlinked', async ({
  page,
  baseURL,
  context,
  errors,
}) => {
  // Found with the plan (2026-12-20): an unlinked window's first click makes a ticket that no other
  // window is told of, and a click in another made a second one, which nothing led back from.
  const api = await start(page, baseURL)
  await page.goto('/#/workbench?symbol=SPX')
  const alone = await windowAt(context, '/#/workbench?symbol=SPX&link=off')
  await shows(page, 'SPX')
  await shows(alone, 'SPX')
  await buyAt(alone, 6050)
  await expect(legs(alone)).toHaveCount(1)
  await expect(legs(page)).toHaveCount(0)
  await buyAt(page, 6050)
  await expect(legs(page)).toHaveCount(1)
  await expect(said(page)).toHaveText(
    'Another ticket has taken the place of the one shown: a change that still waited was not made.',
  )
  expect(await api.list('SPX')).toHaveLength(1)
  await buyAt(page, 6050)
  await expect(legs(page).getByTestId('ticket-quantity')).toHaveText('+2')
  await expect(legs(alone).getByTestId('ticket-quantity')).toHaveText('+2')
  expect(errors).toEqual([])
})

// The review of 2026-12-23 (WP-1.8R, session 3; plan, section 8, "From the review of 2026-12-23",
// the windows and the working ticket). Each case is the finding's own and failed first on the code
// of before, in the three engines. Where a topic has to be open and silent, the page is on the JSON
// wire and `heldTopics` stands between it and the backend.

const NOT_MADE =
  'Another ticket has taken the place of the one shown: a change that still waited was not made.'

test('an unlinked window whose address ticket could not be read takes no other ticket: its clicks land on its own', async ({
  page,
  baseURL,
  errors,
}) => {
  // Seen by the review: the window took the symbol's newest ticket, wrote its id into the address,
  // and a click changed that one.
  const api = await start(page, baseURL)
  const own = await api.create('SPX', [option(1, 6200, 'call')])
  const newer = await api.create('SPX', [option(-1, 5800, 'put')])
  // The ticket's topic is silent and the symbol's list fails once too, so that nothing tells the
  // ticket but the read of a click.
  const topic = await heldTopics(page, (asked) => asked.ticket !== undefined)
  topic.hold()
  const refused = {
    status: 503,
    json: { code: 'unavailable', message: 'the test holds the ticket back' },
  }
  const failed = new Set<string>()
  await page.route(/\/api\/tickets(\/[^/?]+|\?underlying=SPX)$/, async (route) => {
    const { pathname } = new URL(route.request().url())
    const mine = pathname === '/api/tickets' || pathname.endsWith(`/${own.id}`)
    if (route.request().method() === 'GET' && mine && !failed.has(pathname)) {
      failed.add(pathname)
      await route.fulfill(refused)
    } else await route.continue()
  })
  await page.goto(`/?wire=json#/workbench?symbol=SPX&link=off&ticket=${own.id}`)
  await shows(page, 'SPX')
  await expect(said(page)).toHaveText(
    'The ticket of this address was not opened: the test holds the ticket back',
  )
  await page.waitForTimeout(500)
  await expect(legs(page)).toHaveCount(0)
  expect(params(page).get('ticket')).toBe(own.id)
  expect([...failed].sort()).toEqual(['/api/tickets', `/api/tickets/${own.id}`])
  // A click reads the ticket first, and is made on it.
  await buyAt(page, 6050)
  await expect.poll(async () => (await api.ticket(own.id)).revision).toBe(2)
  await expect(legs(page)).toHaveCount(2)
  await expect(said(page)).toHaveCount(0)
  expect((await api.ticket(newer.id)).revision).toBe(1)
  expect(params(page).get('ticket')).toBe(own.id)
  // A reload finds it again; the topic is still silent, so the page asks nothing that the reload
  // could cut off.
  await page.reload()
  await shows(page, 'SPX')
  await expect(legs(page)).toHaveCount(2)
  expect(params(page).get('ticket')).toBe(own.id)
  topic.release()
  expect(await api.selection()).toEqual({ symbol: null, ticket: null })
  expect(errors.filter((text) => !/503/.test(text))).toEqual([])
})

test('an unlinked window whose address ticket got no answer shows that ticket when it is told, and no other', async ({
  page,
  baseURL,
  errors,
}) => {
  const api = await start(page, baseURL)
  const own = await api.create('SPX', [option(1, 6200, 'call'), option(1, 6250, 'call')])
  const newer = await api.create('SPX', [option(-1, 5800, 'put')])
  let first = true
  await page.route(`**/api/tickets/${own.id}`, async (route) => {
    if (route.request().method() === 'GET' && first) {
      first = false
      await route.abort()
    } else await route.continue()
  })
  await page.goto(`/#/workbench?symbol=SPX&link=off&ticket=${own.id}`)
  await shows(page, 'SPX')
  // Its topic tells it: the word of the opening goes with that.
  await expect(legs(page)).toHaveCount(2)
  await expect(said(page)).toHaveCount(0)
  expect(params(page).get('ticket')).toBe(own.id)
  await buyAt(page, 6050)
  await expect(legs(page)).toHaveCount(3)
  expect((await api.ticket(own.id)).revision).toBe(2)
  expect((await api.ticket(newer.id)).revision).toBe(1)
  expect(
    errors.filter((text) => !/Failed to load|ERR_FAILED|NetworkError|cancell?ed/i.test(text)),
  ).toEqual([])
})

test('a window that waits for its address ticket and for a choice at once is not left blank, and a silent topic holds no choice', async ({
  page,
  baseURL,
  errors,
}) => {
  // Seen by the review: one slot for two waits. The opening's wait was lost, the window showed no
  // symbol and no chain, and the same address typed again did nothing; and the box stayed busy for
  // as long as the topic told nothing, though the selection had moved.
  test.setTimeout(60_000)
  const api = await start(page, baseURL, { symbol: 'AAPL' })
  const ticket = await api.create('SPX', [option(1, 6200, 'call')])
  const topic = await heldTopics(page, (asked) => asked.selection !== undefined)
  topic.hold()
  await page.goto(`/?wire=json#/workbench?ticket=${ticket.id}`)
  await expect.poll(() => api.selection()).toEqual({ symbol: 'SPX', ticket: ticket.id })
  await choose(page, 'SPY')
  // The route has answered: after a short time the window moves by its answer.
  await shows(page, 'SPY')
  await expect(box(page)).toHaveAttribute('aria-busy', 'false')
  expect((await api.selection()).symbol).toBe('SPY')
  // The same address again: the ticket with its symbol, the topic still silent.
  await page.evaluate((id) => (location.hash = `#/workbench?ticket=${id}`), ticket.id)
  await shows(page, 'SPX')
  await expect(legs(page)).toHaveCount(1)
  expect(params(page).has('ticket')).toBe(false)
  expect(await api.selection()).toEqual({ symbol: 'SPX', ticket: ticket.id })
  // What the topic tells then moves nothing more.
  topic.release(true)
  await page.waitForTimeout(700)
  await shows(page, 'SPX')
  await expect(legs(page)).toHaveCount(1)
  expect(errors).toEqual([])
})

test('a choice in a linked window whose topic is silent is taken by the answer of its route', async ({
  page,
  baseURL,
  errors,
}) => {
  const api = await start(page, baseURL, { symbol: 'SPX' })
  const topic = await heldTopics(page, (asked) => asked.selection !== undefined)
  await page.goto('/?wire=json#/workbench?symbol=SPX')
  await shows(page, 'SPX')
  topic.hold()
  await choose(page, 'SPY')
  await expect(box(page)).toHaveAttribute('aria-busy', 'true')
  await shows(page, 'SPY')
  await expect(box(page)).toHaveAttribute('aria-busy', 'false')
  expect(await api.selection()).toEqual({ symbol: 'SPY', ticket: null })
  topic.release(true)
  await page.waitForTimeout(700)
  await shows(page, 'SPY')
  expect(errors).toEqual([])
})

test('a second choice in an unlinked window ends the first: the window does not wait for it, nor pass through it', async ({
  page,
  baseURL,
  errors,
}) => {
  // Read by the review: the first check went on for up to 20 s, and the window moved to its symbol
  // before it moved to the second.
  await start(page, baseURL, { symbol: 'SPX' })
  const chains: string[] = []
  const topic = await heldTopics(page, (asked) => {
    if (asked.chain?.underlying) chains.push(asked.chain.underlying)
    return asked.chain?.underlying === 'AAPL'
  })
  await page.goto('/?wire=json#/workbench?symbol=SPX&link=off')
  await shows(page, 'SPX')
  const sent = choices(page)
  topic.hold()
  await choose(page, 'AAPL')
  await expect(box(page)).toHaveAttribute('aria-busy', 'true')
  await expect.poll(() => chains.filter((symbol) => symbol === 'AAPL')).toHaveLength(1)
  await choose(page, 'SPY')
  await shows(page, 'SPY')
  await expect(box(page)).toHaveAttribute('aria-busy', 'false')
  topic.release()
  await page.waitForTimeout(700)
  await shows(page, 'SPY')
  // The chain of the first was asked about once, by its check, and never shown.
  expect(chains.filter((symbol) => symbol === 'AAPL')).toHaveLength(1)
  expect(sent).toEqual([])
  expect(errors).toEqual([])
})

test('a window that is linked while its unlinked choice is asked drops that choice, and shows the shared symbol', async ({
  page,
  baseURL,
  errors,
}) => {
  // Reproduced by the review: the window moved to the symbol of its unlinked choice afterwards, as a
  // linked window and with no request, while the selection and the other windows stayed.
  const api = await start(page, baseURL, { symbol: 'SPY' })
  const topic = await heldTopics(page, (asked) => asked.chain?.underlying === 'AAPL')
  await page.goto('/?wire=json#/workbench?symbol=SPX&link=off')
  await shows(page, 'SPX')
  const sent = choices(page)
  topic.hold()
  await choose(page, 'AAPL')
  await expect(box(page)).toHaveAttribute('aria-busy', 'true')
  await link(page).click()
  await shows(page, 'SPY')
  await expect(box(page)).toHaveAttribute('aria-busy', 'false')
  topic.release()
  await page.waitForTimeout(700)
  await shows(page, 'SPY')
  await expect(refused(page)).toBeHidden()
  expect(params(page).has('link')).toBe(false)
  expect(await api.selection()).toEqual({ symbol: 'SPY', ticket: null })
  expect(sent).toEqual([])
  expect(errors).toEqual([])
})

/** The backend asks the broker nothing more: the count of its requests has stood for a second and a
 * half. After a start it reads for a while, and a failure that a test aims at one request would meet
 * another one. */
async function brokerQuiet(page: Page): Promise<void> {
  const count = async () => {
    const health = (await (await page.request.get('/api/health')).json()) as {
      broker: { requests_last_minute: number }
    }
    return health.broker.requests_last_minute
  }
  let last = await count()
  let stood = 0
  await expect
    .poll(
      async () => {
        const now = await count()
        stood = now === last ? stood + 1 : 0
        last = now
        return stood
      },
      { intervals: [500], timeout: 30_000 },
    )
    .toBeGreaterThanOrEqual(3)
}

test.describe('a choice of the symbol that the window shows (decision 3 of the review)', () => {
  test.afterEach(async ({ page, baseURL, control }, info) => {
    // Nothing that the backend kept as "not found" outlives the test: the failure that was not
    // used is taken away, and the symbol is chosen, which drops what was kept of it. Where the test
    // failed, the 404 may have met another request: the backend starts anew, with nothing kept.
    await control.restMend()
    await new Api(page, baseURL ?? '').follow({ symbol: 'T' }).catch(() => {})
    if (info.status !== info.expectedStatus && info.title.startsWith('reaches the backend')) {
      await control.restart(0)
      await expect
        .poll(
          async () => (await page.request.get('/api/health').catch(() => null))?.ok() ?? false,
          {
            timeout: 30_000,
          },
        )
        .toBe(true)
    }
  })

  test('reaches the backend: a chain that said "unknown" is read again', async ({
    page,
    baseURL,
    control,
    errors,
  }) => {
    // The review's case: the symbol is read, then one 404 for its chain, which the backend keeps for
    // the day. Until this session the page sent nothing for the symbol that is shared already.
    test.setTimeout(90_000)
    await logIn(page)
    // A backend that holds nothing of the day: the next request of the broker is the chain's.
    await control.restart(0)
    await expect(page.getByTestId('connections-opened')).toHaveText('2', { timeout: 30_000 })
    // What the browser reported while the backend was away is the restart's, by design of the test.
    errors.length = 0
    const api = new Api(page, baseURL ?? '')
    await api.clear()
    await api.follow({ symbol: 'T' })
    await brokerQuiet(page)
    await control.restFail(1, 404)
    await page.goto('/#/workbench?symbol=T')
    await expect(box(page)).toHaveValue('T')
    const notes = page.getByTestId('chain-notes')
    const unknown = notes.getByText('the broker knows no stock, ETF or index of this symbol')
    await expect(unknown).toBeVisible()
    const sent = choices(page)
    await choose(page, 'T')
    await shows(page, 'T')
    await expect(unknown).toHaveCount(0)
    expect(sent).toEqual([{ symbol: 'T' }])
    expect(errors.filter((text) => !/404/.test(text))).toEqual([])
  })

  test('leaves the selection and its ticket as they are, and moves no window', async ({
    page,
    baseURL,
    context,
    errors,
  }) => {
    const api = await start(page, baseURL)
    const ticket = await api.create('SPX', [option(1, 6200, 'call')])
    await api.create('SPX', [option(-1, 5800, 'put')])
    await api.select(ticket.id)
    await page.goto('/#/workbench?symbol=SPX')
    const second = await windowAt(context, '/#/workbench?symbol=SPX')
    await shows(page, 'SPX')
    await shows(second, 'SPX')
    await expect(legs(page).getByTestId('ticket-quantity')).toHaveText('+1')
    const sent = choices(page)
    await choose(page, 'spx')
    await expect.poll(() => sent).toEqual([{ symbol: 'SPX' }])
    await expect(box(page)).toHaveAttribute('aria-busy', 'false')
    await expect(box(page)).toHaveValue('SPX')
    expect(await api.selection()).toEqual({ symbol: 'SPX', ticket: ticket.id })
    await page.waitForTimeout(500)
    for (const one of [page, second]) {
      await shows(one, 'SPX')
      await expect(legs(one).getByTestId('ticket-quantity')).toHaveText('+1')
    }
    expect(errors).toEqual([])
  })
})

test('an address whose ticket is gone, typed while a change still waited, says both', async ({
  page,
  baseURL,
  errors,
}) => {
  // Read by the review: `wordToSay` dropped the change that was not made where the address had a
  // word too.
  const api = await start(page, baseURL)
  const one = await api.create('SPX', [option(1, 6200, 'call')])
  await api.select(one.id)
  await page.goto('/#/workbench?symbol=SPX')
  await shows(page, 'SPX')
  await expect(legs(page)).toHaveCount(1)
  const held = await holdEdit(page)
  await buyOne(page)
  await held.come
  await buyOne(page)
  await page.evaluate(() => (location.hash = '#/workbench?symbol=SPX&ticket=000000000000'))
  await expect(said(page)).toHaveText(
    'The ticket of this address is not there any more. This window opened the SPX chain anew: a change of the SPX ticket that still waited was not made.',
  )
  held.go()
  await expect.poll(async () => (await api.ticket(one.id)).revision).toBe(2)
  await page.waitForTimeout(500)
  expect((await api.ticket(one.id)).body.legs).toHaveLength(2)
  expect(errors.filter((text) => !/404/.test(text))).toEqual([])
})

test('an edit that still waited when the workbench was left is not made, and that is said on the screen that is shown and back on the workbench', async ({
  page,
  baseURL,
  errors,
}) => {
  // Seen by the review: two clicks, the first one held, to the Status screen and back: the ticket
  // had the first leg alone, and nothing said so.
  const api = await start(page, baseURL)
  const one = await api.create('SPX', [option(1, 6200, 'call')])
  await api.select(one.id)
  await page.goto('/#/workbench?symbol=SPX')
  await shows(page, 'SPX')
  await expect(legs(page)).toHaveCount(1)
  const words = 'The workbench was left: a change of the SPX ticket that still waited was not made.'
  const popup = page.getByTestId('edit-said')
  const held = await holdEdit(page)
  await buyAt(page, 6050)
  await held.come
  await buyAt(page, 6100)
  await page.goto('/#/status')
  await expect(page.getByRole('main', { name: 'Status' })).toBeVisible()
  await expect(popup).toBeVisible()
  await expect(popup.getByRole('alert')).toHaveText(words)
  held.go()
  await expect.poll(async () => (await api.ticket(one.id)).revision).toBe(2)
  // Its way leads back, where the ticket's line says it; the pop-up is gone.
  await popup.getByRole('link', { name: 'Show the workbench' }).click()
  await shows(page, 'SPX')
  await expect(popup).toHaveCount(0)
  await expect(said(page)).toHaveText(words)
  await expect(legs(page)).toHaveCount(2)
  // It was read there: another screen does not say it again.
  await page.goto('/#/status')
  await expect(page.getByRole('main', { name: 'Status' })).toBeVisible()
  await page.waitForTimeout(300)
  await expect(popup).toHaveCount(0)

  // Closed on the other screen, it is not said on the workbench.
  await page.goto('/#/workbench?symbol=SPX')
  await shows(page, 'SPX')
  await expect(legs(page)).toHaveCount(2)
  const again = await holdEdit(page)
  await buyAt(page, 6100)
  await again.come
  await buyAt(page, 6150)
  await page.goto('/#/status')
  await expect(popup.getByRole('alert')).toHaveText(words)
  await popup.getByRole('button', { name: 'Close' }).click()
  await expect(popup).toHaveCount(0)
  again.go()
  await page.goto('/#/workbench?symbol=SPX')
  await shows(page, 'SPX')
  await expect(legs(page)).toHaveCount(3)
  await expect(said(page)).toHaveCount(0)
  expect(errors).toEqual([])
})

// The word of a change that was not made (the review's three forms): the next answer of the queue
// took it away, after 11 and 29 ms, and nothing was left to say that a leg is missing.

test('the word of a refused click stays when a click made before it was said is answered', async ({
  page,
  baseURL,
  errors,
}) => {
  const api = await start(page, baseURL)
  const one = await api.create('SPX', [option(1, 6200, 'call')])
  await api.select(one.id)
  await page.goto('/#/workbench?symbol=SPX')
  await shows(page, 'SPX')
  await expect(legs(page)).toHaveCount(1)
  let refuse: () => void = () => {}
  let came: () => void = () => {}
  const come = new Promise<void>((resolve) => (came = resolve))
  const gate = new Promise<void>((resolve) => (refuse = resolve))
  let first = true
  await page.route(/\/api\/tickets\/[^/]+$/, async (route) => {
    if (route.request().method() === 'PUT' && first) {
      first = false
      came()
      await gate
      await route.fulfill({
        status: 503,
        json: { code: 'unavailable', message: 'the test refuses the first click' },
      })
    } else await route.continue()
  })
  await buyAt(page, 6050)
  await come
  await buyAt(page, 6100)
  refuse()
  // The second click is made; the first is not, and that stays said.
  await expect.poll(async () => (await api.ticket(one.id)).revision).toBe(2)
  await expect(legs(page)).toHaveCount(2)
  await page.waitForTimeout(300)
  await expect(said(page)).toHaveText(
    'The ticket was not changed: the test refuses the first click',
  )
  // A click made after the word takes it away, as ever.
  await buyAt(page, 6050)
  await expect(legs(page)).toHaveCount(3)
  await expect(said(page)).toHaveCount(0)
  expect(errors.filter((text) => !/503/.test(text))).toEqual([])
})

test('the word of a click that was not made stays when a click on the ticket that took the place is answered', async ({
  page,
  baseURL,
  errors,
}) => {
  const api = await start(page, baseURL)
  const one = await api.create('SPX', [option(1, 6200, 'call')])
  const other = await api.create('SPX', [option(-1, 5800, 'put')])
  await api.select(one.id)
  await page.goto('/#/workbench?symbol=SPX')
  await shows(page, 'SPX')
  await expect(legs(page)).toHaveCount(1)
  const held = await holdEdit(page)
  await buyAt(page, 6050)
  await held.come
  await buyAt(page, 6100)
  await api.select(other.id)
  await expect(legs(page).getByTestId('ticket-quantity')).toHaveText('−1')
  // A click on the ticket that is shown now, before the word of the one that waited is said.
  await buyAt(page, 6150)
  held.go()
  await expect.poll(async () => (await api.ticket(other.id)).revision).toBe(2)
  await expect(legs(page)).toHaveCount(2)
  await page.waitForTimeout(300)
  await expect(said(page)).toHaveText(NOT_MADE)
  expect((await api.ticket(one.id)).body.legs).toHaveLength(2)
  expect(errors).toEqual([])
})

test('the word of a click that Clear overtook stays when a click on the new ticket is answered', async ({
  page,
  baseURL,
  errors,
}) => {
  const api = await start(page, baseURL)
  const one = await api.create('SPX', [option(1, 6200, 'call')])
  await api.select(one.id)
  await page.goto('/#/workbench?symbol=SPX')
  await shows(page, 'SPX')
  await expect(legs(page)).toHaveCount(1)
  // Clear makes its ticket and then selects it: both are held, one after the other.
  const gates = { made: () => {}, selected: () => {} }
  const comes = { made: () => {}, selected: () => {} }
  const made = new Promise<void>((resolve) => (comes.made = resolve))
  const selected = new Promise<void>((resolve) => (comes.selected = resolve))
  const makeGate = new Promise<void>((resolve) => (gates.made = resolve))
  const selectGate = new Promise<void>((resolve) => (gates.selected = resolve))
  await page.route('**/api/tickets', async (route) => {
    if (route.request().method() === 'POST') {
      comes.made()
      await makeGate
    }
    await route.continue()
  })
  let firstSelect = true
  await page.route('**/api/selection', async (route) => {
    if (route.request().method() === 'PUT' && firstSelect) {
      firstSelect = false
      comes.selected()
      await selectGate
    }
    await route.continue()
  })
  await ticketPanel(page).getByRole('button', { name: 'Clear' }).click()
  await made
  // Before the answer of Clear: this click is of the ticket that Clear leaves, and is not made.
  await buyAt(page, 6050)
  gates.made()
  await selected
  await expect(legs(page)).toHaveCount(0)
  // On the new ticket, before the word of the first is said.
  await buyAt(page, 6100)
  gates.selected()
  await expect(legs(page)).toHaveCount(1)
  await page.waitForTimeout(300)
  await expect(said(page)).toHaveText(NOT_MADE)
  expect((await api.ticket(one.id)).revision).toBe(1)
  expect(errors).toEqual([])
})

test('the word of a ticket that was deleted elsewhere goes when a selection brings another ticket', async ({
  page,
  baseURL,
  errors,
}) => {
  const api = await start(page, baseURL)
  const one = await api.create('SPX', [option(1, 6200, 'call')])
  await api.select(one.id)
  await page.goto('/#/workbench?symbol=SPX')
  await shows(page, 'SPX')
  await expect(legs(page)).toHaveCount(1)
  await api.delete(one.id)
  await expect(said(page)).toHaveText('The ticket shown here was deleted elsewhere')
  const later = await api.create('SPX', [option(-1, 5800, 'put')])
  await api.select(later.id)
  await expect(legs(page).getByTestId('ticket-quantity')).toHaveText('−1')
  await expect(said(page)).toHaveCount(0)
  expect(errors).toEqual([])
})

// The address (WP-1.8R, session 3; found by session 2 on 2026-12-24).

test('the browser’s way back is not undone by a screen that writes its address in the same moment', async ({
  page,
  baseURL,
  errors,
}) => {
  // `setParams` wrote the address of the screen that it still took for the shown one: between the
  // browser's step back and `hashchange` it put its own address over the entry that was gone back to,
  // and the window stayed. Forced here by a write at `popstate`: the link button, which writes
  // `link=off`.
  await start(page, baseURL, { symbol: 'SPX' })
  const before = page.url()
  await page.goto('/#/workbench?symbol=SPX')
  await shows(page, 'SPX')
  await page.evaluate(() =>
    addEventListener(
      'popstate',
      () => document.querySelector<HTMLElement>('[data-testid="link"]')?.click(),
      { once: true },
    ),
  )
  await page.goBack()
  await expect(page.getByRole('main', { name: 'Status' })).toBeVisible()
  expect(page.url()).toBe(before)
  // The entry that was left is as it was: nothing was written over it either.
  await page.goForward()
  await shows(page, 'SPX')
  expect(params(page).has('link')).toBe(false)
  expect(errors).toEqual([])
})

// A half-typed text of the ticket (the rule of session 2's look, 2026-12-24, for the name of a list):
// the browser's way back drops it and says nothing. Tried first on 2026-12-25: no engine sent it, so
// nothing was built, and this holds it.
for (const [field, typed, read] of [
  ['ticket-name', 'Half typed', (body: { name: string | null }) => body.name],
  ['limit', '7.77', (body: { limit: number | null }) => body.limit],
] as const) {
  test(`a half-typed text of the ticket is dropped by the browser’s way back, and nothing is said: ${field}`, async ({
    page,
    baseURL,
    errors,
  }) => {
    const api = await start(page, baseURL)
    const ticket = await api.create('SPX', [option(1, 6200, 'call')])
    await api.select(ticket.id)
    await page.goto('/#/workbench?symbol=SPX')
    await shows(page, 'SPX')
    await expect(legs(page)).toHaveCount(1)
    await expect(page.getByTestId('limit')).not.toHaveValue('')
    const sent: unknown[] = []
    page.on('request', (request) => {
      if (request.method() === 'PUT' && /\/api\/tickets\/[^/]+$/.test(request.url())) {
        sent.push(request.postDataJSON())
      }
    })
    await page.getByTestId(field).fill(typed)
    await page.goBack()
    await expect(page.getByRole('main', { name: 'Status' })).toBeVisible()
    await page.waitForTimeout(500)
    expect(sent).toEqual([])
    expect((await api.ticket(ticket.id)).revision).toBe(1)
    // It was no change that waited: the window has nothing to say of it.
    await expect(page.getByTestId('edit-said')).toHaveCount(0)
    await page.goForward()
    await shows(page, 'SPX')
    // The field shows the ticket's again: its generated name, the limit that follows the mid.
    await expect(page.getByTestId(field)).not.toHaveValue(typed)
    await expect(page.getByTestId(field)).not.toHaveValue('')
    await expect(said(page)).toHaveCount(0)
    // Enter sends it, also where the way back comes at once.
    await page.getByTestId(field).fill(typed)
    await page.keyboard.press('Enter')
    await page.goBack()
    await expect.poll(async () => read((await api.ticket(ticket.id)).body)).not.toBeNull()
    await expect.poll(async () => (await api.ticket(ticket.id)).revision).toBe(2)
    await page.waitForTimeout(300)
    await expect(page.getByTestId('edit-said')).toHaveCount(0)
    expect(errors).toEqual([])
  })
}
