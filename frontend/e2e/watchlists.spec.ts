import type { BrowserContext, Locator, Page } from '@playwright/test'
import { Api, expect, hide, listTopics, logIn, test } from './app.ts'

// The screen "Watchlists" (WP-1.8, part 5; WB-09, UI-01; product definition 6.3, "Decided 2026-12-19"
// and "Decided 2026-12-23"): the own lists made and edited, against the suite's real backend. `page` is
// one window; the others are opened by a test and close with it.
//
// The backend of an engine keeps its lists from test to test: every test starts from none and leaves
// none.

const rows = (page: Page): Locator => page.getByTestId('list-rows')
const row = (page: Page, symbol: string): Locator =>
  rows(page).locator(`[role="option"][data-symbol="${symbol}"]`)
const remove = (page: Page, symbol: string): Locator =>
  rows(page).getByRole('button', { name: `Remove ${symbol}`, exact: true })
/** The line of the shown list: what was not made, and a list that went. */
const said = (page: Page): Locator => page.getByTestId('list-said')
const nameField = (page: Page): Locator => page.getByLabel('Name of the watchlist')
const newField = (page: Page): Locator => page.getByLabel('Name of a new watchlist')
/** A list in the panel on the left, by its id. */
const listed = (page: Page, id: string): Locator =>
  page.getByTestId('lists').locator(`[data-list="${id}"]`)
const adding = (page: Page): Locator => page.getByLabel('Add a symbol')
const addPopup = (page: Page): Locator => page.getByTestId('add-popup')
const match = (page: Page, symbol: string): Locator =>
  addPopup(page).locator(`[role="option"][data-symbol="${symbol}"]`)
const params = (page: Page) => new URLSearchParams(page.url().split('#')[1]?.split('?')[1] ?? '')

/** The symbols of the shown list, in their order. */
function symbols(page: Page): Promise<(string | null)[]> {
  return rows(page)
    .locator('[role="option"]')
    .evaluateAll((all) => all.map((one) => one.getAttribute('data-symbol')))
}

async function windowAt(context: BrowserContext, address: string): Promise<Page> {
  const other = await context.newPage()
  await other.goto(address)
  return other
}

/** Logged in, with no ticket, no list and nothing selected. */
async function start(page: Page, baseURL: string | undefined): Promise<Api> {
  await logIn(page)
  const api = new Api(page, baseURL ?? '')
  await api.clear()
  await api.clearLists()
  return api
}

const EQUITIES = (...names: string[]) => names.map((symbol) => ({ symbol, kind: 'equity' }))

/** Holds the requests of a page of this method and path until `release`: what another window does
 * meanwhile comes first at the backend, whatever the engine. */
async function holding(page: Page, method: string, path: string) {
  const held: (() => Promise<void>)[] = []
  const at = (url: URL) => url.pathname === path
  await page.route(at, (route, request) => {
    if (request.method() !== method) return route.continue()
    held.push(() => route.continue().catch(() => {}))
  })
  return {
    waits: () => expect.poll(() => held.length).toBe(1),
    release: async () => {
      await page.unroute(at)
      for (const one of held.splice(0)) await one()
    },
  }
}

/** Deletes the shown list by the mouse: the question, and a second click once it is read. (Two clicks
 * in quick succession are a double click, and that is no answer.) */
async function discard(page: Page, question: string): Promise<void> {
  const button = page.getByTestId('list-delete')
  await button.click()
  await expect(button).toHaveText(question)
  await page.waitForTimeout(700)
  await expect(button).toHaveText(question)
  await button.click()
}

/** The browser reports an answer of 4xx to the console itself; the page's own errors stay. */
const own = (errors: string[]) => errors.filter((text) => !/\b(404|409|422)\b/.test(text))

test.afterEach(async ({ page, baseURL }) => {
  const api = new Api(page, baseURL ?? '')
  await api.clear().catch(() => {})
  await api.clearLists().catch(() => {})
})

// The four cases of the brief, written first (2026-12-23): what the backend refuses is said, and
// nothing is lost without a word.

test('two windows edit one list at the same moment: the later edit is not made and says so, and a second click makes it', async ({
  page,
  baseURL,
  context,
  errors,
}) => {
  const api = await start(page, baseURL)
  const list = await api.makeList('Both', EQUITIES('SPY', 'AAPL', 'T'))
  await page.goto(`/#/watchlists?list=${list.id}`)
  const second = await windowAt(context, `/#/watchlists?list=${list.id}`)
  for (const one of [page, second]) await expect(row(one, 'T')).toBeVisible()

  const held = await holding(page, 'PUT', `/api/watchlists/${list.id}`)
  await remove(page, 'SPY').click()
  await held.waits()
  await remove(second, 'AAPL').click()
  for (const one of [page, second]) await expect(row(one, 'AAPL')).toHaveCount(0)
  await held.release()

  await expect(said(page)).toHaveText(
    'SPY was not removed: the list was changed in another window at the same moment.',
  )
  // The other window's edit stands, and SPY is there in both.
  for (const one of [page, second]) expect(await symbols(one)).toEqual(['SPY', 'T'])
  expect((await api.watchlist(list.id)).entries.map((e) => e.symbol)).toEqual(['SPY', 'T'])
  await expect(said(second)).toHaveText('')

  await remove(page, 'SPY').click()
  for (const one of [page, second]) await expect.poll(() => symbols(one)).toEqual(['T'])
  await expect(said(page)).toHaveText('')
  expect(own(errors)).toEqual([])
})

test('two windows rename one list at the same moment: the first name stands, and the other window says which one was not taken', async ({
  page,
  baseURL,
  context,
  errors,
}) => {
  const api = await start(page, baseURL)
  const list = await api.makeList('Both', EQUITIES('SPY'))
  await page.goto(`/#/watchlists?list=${list.id}`)
  const second = await windowAt(context, `/#/watchlists?list=${list.id}`)
  for (const one of [page, second]) await expect(nameField(one)).toHaveValue('Both')

  const held = await holding(page, 'PUT', `/api/watchlists/${list.id}`)
  await nameField(page).fill('Mine')
  await page.keyboard.press('Enter')
  await held.waits()
  await nameField(second).fill('Theirs')
  await second.keyboard.press('Enter')
  await expect(listed(page, list.id)).toContainText('Theirs')
  await held.release()

  await expect(said(page)).toHaveText(
    'The name “Mine” was not taken: the list was changed in another window at the same moment.',
  )
  for (const one of [page, second]) await expect(nameField(one)).toHaveValue('Theirs')
  expect((await api.watchlist(list.id)).name).toBe('Theirs')
  expect(own(errors)).toEqual([])
})

test('a list deleted in another window goes from this one and that is said, also for an edit on its way', async ({
  page,
  baseURL,
  context,
  errors,
}) => {
  const api = await start(page, baseURL)
  const first = await api.makeList('First', EQUITIES('SPY'))
  const gone = await api.makeList('Gone', EQUITIES('AAPL', 'T'))
  const late = await api.makeList('Late', EQUITIES('AAPL', 'T'))
  await page.goto(`/#/watchlists?list=${gone.id}`)
  const second = await windowAt(context, `/#/watchlists?list=${gone.id}`)
  for (const one of [page, second]) await expect(row(one, 'T')).toBeVisible()

  await discard(second, 'Delete “Gone” (2)')
  await expect(said(page)).toHaveText('“Gone” was deleted in another window.')
  for (const one of [page, second]) {
    await expect(listed(one, gone.id)).toHaveCount(0)
    await expect(nameField(one)).toHaveValue('First')
    await expect.poll(() => params(one).get('list')).toBe(first.id)
  }
  // Where it was deleted there is nothing to say.
  await expect(said(second)).toHaveText('')

  await listed(page, late.id).click()
  await expect(row(page, 'T')).toBeVisible()
  const held = await holding(page, 'PUT', `/api/watchlists/${late.id}`)
  await remove(page, 'AAPL').click()
  await held.waits()
  await api.deleteList(late.id)
  await expect(nameField(page)).toHaveValue('First')
  await held.release()
  await expect(said(page)).toHaveText('AAPL was not removed: “Late” was deleted in another window.')
  // The edit went to no other list.
  expect((await api.watchlist(first.id)).entries.map((e) => e.symbol)).toEqual(['SPY'])

  // The last one gone: that is said too, and the screen says what can be done.
  await page.getByRole('button', { name: 'Close the words' }).click()
  await expect(said(page)).toHaveText('')
  await api.deleteList(first.id)
  await expect(said(page)).toHaveText('“First” was deleted in another window.')
  await expect(page.getByTestId('no-list')).toHaveText(
    'No watchlist yet. Make one, or copy one from the broker.',
  )
  expect(own(errors)).toEqual([])
})

test('a name that is taken is said at its field, and the text stays to be mended', async ({
  page,
  baseURL,
  errors,
}) => {
  const api = await start(page, baseURL)
  await api.makeList('Core', EQUITIES('SPY'))
  const other = await api.makeList('Other', EQUITIES('T'))
  await page.goto(`/#/watchlists?list=${other.id}`)
  await expect(nameField(page)).toHaveValue('Other')

  await newField(page).fill('Core')
  await page.keyboard.press('Enter')
  await expect(page.getByTestId('new-said')).toHaveText('A list named “Core” is there already.')
  await expect(newField(page)).toHaveValue('Core')
  await expect(newField(page)).toHaveAttribute('aria-invalid', 'true')
  await expect(nameField(page)).toHaveValue('Other')
  expect(await api.lists()).toHaveLength(2)
  // Mended, it is made.
  await newField(page).fill('Core too')
  await expect(page.getByTestId('new-said')).toHaveText('')
  await page.keyboard.press('Enter')
  await expect(nameField(page)).toHaveValue('Core too')
  await expect(newField(page)).toHaveValue('')

  await listed(page, other.id).click()
  await expect(nameField(page)).toHaveValue('Other')
  await nameField(page).fill('Core')
  await page.keyboard.press('Enter')
  await expect(page.getByTestId('name-said')).toHaveText('A list named “Core” is there already.')
  await expect(nameField(page)).toHaveValue('Core')
  await expect(nameField(page)).toHaveAttribute('aria-invalid', 'true')
  expect((await api.watchlist(other.id)).name).toBe('Other')
  // Esc gives the list's name back.
  await nameField(page).press('Escape')
  await expect(nameField(page)).toHaveValue('Other')
  await expect(page.getByTestId('name-said')).toHaveText('')
  expect(own(errors)).toEqual([])
})

test('the 101st entry and the 51st list are refused in words, and what was there stays', async ({
  page,
  baseURL,
  errors,
}) => {
  test.setTimeout(60_000)
  const api = await start(page, baseURL)
  // The fake's "Long list" has 120 entries, of which a copy takes 100; BRK/B is not among them.
  const long = await api.copyList('Long list')
  await page.goto(`/#/watchlists?list=${long}`)
  await expect(row(page, 'SPY')).toBeVisible()
  await adding(page).fill('brk')
  await match(page, 'BRK/B').click()
  await expect(said(page)).toHaveText('BRK/B was not added: a list has at most 100 entries.')
  await expect(row(page, 'BRK/B')).toHaveCount(0)
  expect((await api.watchlist(long)).entries).toHaveLength(100)

  for (let n = 2; n <= 50; n++) await api.makeList(`List ${n}`)
  await expect(page.getByTestId('lists').locator('[data-list]')).toHaveCount(50)
  await newField(page).fill('One more')
  await page.keyboard.press('Enter')
  await expect(page.getByTestId('new-said')).toHaveText(
    '“One more” was not made: there are at most 50 lists.',
  )
  await expect(newField(page)).toHaveValue('One more')
  expect(await api.lists()).toHaveLength(50)
  expect(own(errors)).toEqual([])
})

// What each edit does, here and in the other windows.

const popup = (page: Page): Locator => page.getByTestId('symbol-popup')
const popupRow = (page: Page, symbol: string): Locator =>
  popup(page).locator(`[role="option"][data-symbol="${symbol}"]`)
const popupChoice = (page: Page): Locator => page.getByTestId('watchlist').locator('option')
const box = (page: Page): Locator => page.getByLabel('Symbol', { exact: true })
const mark = (page: Page, symbol: string): Locator =>
  rows(page).locator(`[data-tools="${symbol}"]`).getByTestId('mark')

/** The window shows the chain of a symbol. */
async function shows(page: Page, symbol: string): Promise<void> {
  await expect(box(page)).toHaveValue(symbol)
  await expect(page.getByRole('treegrid', { name: `Option chain of ${symbol}` })).toBeVisible()
}

/** What a page sends to change the lists, as it sends it. */
function sent(page: Page): { method: string; path: string; body: unknown }[] {
  const all: { method: string; path: string; body: unknown }[] = []
  page.on('request', (request) => {
    const path = new URL(request.url()).pathname
    if (path.startsWith('/api/watchlists') && request.method() !== 'GET') {
      const body: unknown = request.postData() === null ? null : request.postDataJSON()
      all.push({ method: request.method(), path, body })
    }
  })
  return all
}

test('a list is made, filled, renamed, thinned and deleted: each edit is one request, and is seen in a second window and in the pop-up of a workbench', async ({
  page,
  baseURL,
  context,
  errors,
}) => {
  test.setTimeout(60_000)
  const api = await start(page, baseURL)
  await api.follow({ symbol: 'SPX' })
  await page.goto('/#/watchlists')
  const second = await windowAt(context, '/#/watchlists')
  const bench = await windowAt(context, '/#/workbench?symbol=SPX')
  await shows(bench, 'SPX')
  await box(bench).click()
  await expect(bench.getByTestId('no-watchlist')).toBeVisible()
  for (const one of [page, second]) await expect(one.getByTestId('no-list')).toBeVisible()
  const edits = sent(page)

  // New: the empty list is shown, and "Add a symbol" has the focus.
  await newField(page).fill('Mine')
  await page.getByRole('button', { name: 'New', exact: true }).click()
  await expect(nameField(page)).toHaveValue('Mine')
  await expect(adding(page)).toBeFocused()
  await expect(rows(page)).toContainText('This list is empty.')
  await expect(nameField(second)).toHaveValue('Mine')
  await expect(popupChoice(bench)).toHaveText(['Mine (0)'])

  // Add: by Enter with the symbol typed whole, and by a click on a match that is not quoted. The box
  // empties and keeps the focus.
  await adding(page).fill('spy')
  await page.keyboard.press('Enter')
  await expect(row(page, 'SPY')).toHaveAttribute('data-state', 'live')
  await expect(adding(page)).toHaveValue('')
  await expect(adding(page)).toBeFocused()
  await adding(page).fill('/es')
  await expect(match(page, '/ES')).toContainText('not shown yet')
  await match(page, '/ES').click()
  await expect(adding(page)).toBeFocused()
  await adding(page).fill('aapl')
  await page.keyboard.press('Enter')
  for (const one of [page, second])
    await expect.poll(() => symbols(one)).toEqual(['SPY', '/ES', 'AAPL'])
  await expect(row(second, '/ES').locator('[data-col="said"]')).toHaveText('Future · not shown yet')
  await expect(popupRow(bench, 'AAPL')).toHaveAttribute('data-state', 'live')
  await expect(popupChoice(bench)).toHaveText(['Mine (3)'])
  await expect(page.getByTestId('list-count')).toHaveText('3 entries')

  // Rename, by leaving the field.
  await nameField(page).fill('Yours')
  await adding(page).focus()
  await expect(nameField(second)).toHaveValue('Yours')
  await expect(nameField(page)).toHaveValue('Yours')
  await expect(popupChoice(bench)).toHaveText(['Yours (3)'])

  // Remove.
  await remove(page, 'SPY').click()
  for (const one of [page, second]) await expect.poll(() => symbols(one)).toEqual(['/ES', 'AAPL'])
  await expect(popupRow(bench, 'SPY')).toHaveCount(0)
  await expect(popupRow(bench, 'AAPL')).toBeVisible()

  // Delete: Esc takes the question back, and so does an edit elsewhere.
  const id = params(page).get('list')
  const button = page.getByTestId('list-delete')
  await button.click()
  await expect(button).toHaveText('Delete “Yours” (2)')
  await button.press('Escape')
  await expect(button).toHaveText('')
  await button.click()
  await expect(button).toHaveText('Delete “Yours” (2)')
  await remove(second, 'AAPL').click()
  await expect(row(page, 'AAPL')).toHaveCount(0)
  await expect(button).toHaveText('')
  expect(await api.lists()).toHaveLength(1)
  await discard(page, 'Delete “Yours” (1)')
  for (const one of [page, second]) await expect(one.getByTestId('no-list')).toBeVisible()
  await expect(bench.getByTestId('no-watchlist')).toBeVisible()
  await expect(said(page)).toHaveText('')
  await expect(said(second)).toHaveText('“Yours” was deleted in another window.')
  expect(await api.lists()).toEqual([])

  const entry = (symbol: string, kind = 'equity') => ({ symbol, kind })
  const all = [entry('SPY'), entry('/ES', 'future'), entry('AAPL')]
  const path = `/api/watchlists/${id}`
  expect(edits).toEqual([
    { method: 'POST', path: '/api/watchlists', body: { name: 'Mine' } },
    { method: 'PUT', path, body: { revision: 1, name: 'Mine', entries: all.slice(0, 1) } },
    { method: 'PUT', path, body: { revision: 2, name: 'Mine', entries: all.slice(0, 2) } },
    { method: 'PUT', path, body: { revision: 3, name: 'Mine', entries: all } },
    { method: 'PUT', path, body: { revision: 4, name: 'Yours', entries: all } },
    { method: 'PUT', path, body: { revision: 5, name: 'Yours', entries: all.slice(1) } },
    { method: 'DELETE', path, body: null },
  ])
  expect(errors).toEqual([])
})

test('an edit of the page leaves the stored mark "collect open interest" as it is, and sends none', async ({
  page,
  baseURL,
  errors,
}) => {
  const api = await start(page, baseURL)
  const list = await api.makeList('Marked', [
    { symbol: 'SPY', kind: 'equity', collect_open_interest: true },
    { symbol: 'T', kind: 'equity' },
  ])
  await page.goto(`/#/watchlists?list=${list.id}`)
  await expect(row(page, 'T')).toBeVisible()
  const edits = sent(page)
  await remove(page, 'T').click()
  await expect(row(page, 'T')).toHaveCount(0)
  await adding(page).fill('aapl')
  await page.keyboard.press('Enter')
  await expect(row(page, 'AAPL')).toBeVisible()
  await nameField(page).fill('Still marked')
  await page.keyboard.press('Enter')
  await expect.poll(async () => (await api.watchlist(list.id)).name).toBe('Still marked')
  expect((await api.watchlist(list.id)).entries).toEqual([
    { symbol: 'SPY', kind: 'equity', collect_open_interest: true },
    { symbol: 'AAPL', kind: 'equity', collect_open_interest: false },
  ])
  expect(edits).toHaveLength(3)
  expect(JSON.stringify(edits)).not.toContain('collect')
  await expect(page.getByRole('main')).not.toContainText(/collect|open interest/i)
  expect(errors).toEqual([])
})

test('a click on a quoted row moves the windows that follow and not an unlinked one, and the row carries the mark', async ({
  page,
  baseURL,
  context,
  errors,
}) => {
  const api = await start(page, baseURL)
  await api.follow({ symbol: 'SPX' })
  const list = await api.copyList('Core')
  await page.goto(`/#/watchlists?list=${list}`)
  const bench = await windowAt(context, '/#/workbench?symbol=SPX')
  const alone = await windowAt(context, '/#/workbench?symbol=SPX&link=off')
  for (const one of [bench, alone]) await shows(one, 'SPX')
  await expect(mark(page, 'SPX')).toContainText('shown by the windows that follow')
  await expect(mark(page, 'AAPL')).toHaveText('')

  await row(page, 'AAPL').click()
  await shows(bench, 'AAPL')
  await expect(mark(page, 'AAPL')).toContainText('shown by the windows that follow')
  await expect(mark(page, 'SPX')).toHaveText('')
  expect(await api.selection()).toEqual({ symbol: 'AAPL', ticket: null })
  await shows(alone, 'SPX')

  // What is not quoted is no choice. (Playwright waits for a row marked disabled to be enabled.)
  const muted = (await symbols(page))[3] ?? ''
  await expect(row(page, muted)).toHaveAttribute('aria-disabled', 'true')
  await row(page, muted).click({ force: true })
  await page.waitForTimeout(500)
  expect((await api.selection()).symbol).toBe('AAPL')

  // The keys: the rows are one stop, the arrows move over every row, Enter chooses, Delete removes.
  const list_ = rows(page).getByRole('listbox')
  await page.reload()
  await expect(row(page, 'AAPL')).toBeVisible()
  await adding(page).focus()
  await page.keyboard.press('Tab')
  await expect(list_).toBeFocused()
  await expect(row(page, 'SPY')).toHaveAttribute('aria-selected', 'true')
  await page.keyboard.press('ArrowDown')
  await expect(row(page, 'SPX')).toHaveAttribute('aria-selected', 'true')
  await page.keyboard.press('Home')
  await expect(row(page, 'SPY')).toHaveAttribute('aria-selected', 'true')
  await page.keyboard.press('Enter')
  await shows(bench, 'SPY')
  await page.keyboard.press('End')
  await page.keyboard.press('ArrowUp')
  await expect(row(page, muted)).toHaveAttribute('aria-selected', 'true')
  await page.keyboard.press('Delete')
  await expect(row(page, muted)).toHaveCount(0)
  // The keys go on at the row after it.
  const after = (await symbols(page))[3] ?? ''
  await expect(row(page, after)).toHaveAttribute('aria-selected', 'true')
  expect(errors).toEqual([])
})

test('a symbol that is not opened is said at its row: the broker does not know it, or cannot be asked', async ({
  page,
  baseURL,
  context,
  control,
  errors,
}) => {
  test.setTimeout(60_000)
  const api = await start(page, baseURL)
  await api.follow({ symbol: 'SPX' })
  const list = await api.makeList('Unopened', EQUITIES('SPY', 'BRK/B', 'AWAYC', 'T'))
  await page.goto(`/#/watchlists?list=${list.id}`)
  const bench = await windowAt(context, '/#/workbench?symbol=SPX')
  await shows(bench, 'SPX')
  const refused = page.getByTestId('row-said')

  await expect(row(page, 'T')).toHaveAttribute('data-state', 'live')
  const before = await row(page, 'T').boundingBox()
  await row(page, 'BRK/B').click()
  await expect(refused).toHaveText(
    'BRK/B was not opened: the broker knows no stock, ETF or index of this symbol.',
  )
  // It stands at its row, and no row has moved for it.
  const at = await row(page, 'BRK/B').boundingBox()
  const words = await refused.boundingBox()
  expect(Math.abs((words?.y ?? 0) - ((at?.y ?? 0) + (at?.height ?? 0)))).toBeLessThan(8)
  expect(await row(page, 'T').boundingBox()).toEqual(before)
  await page.keyboard.press('Escape')
  await expect(refused).toBeHidden()

  await control.restFail(50)
  try {
    await row(page, 'AWAYC').click()
    await expect(mark(page, 'AWAYC')).toContainText('asked')
    await expect(refused).toHaveText(
      'AWAYC was not opened: the broker cannot be asked now, and this symbol was not opened here before.',
      { timeout: 20_000 },
    )
    await expect(mark(page, 'AWAYC')).toHaveText('')
  } finally {
    await control.restMend()
  }
  expect((await api.selection()).symbol).toBe('SPX')
  await shows(bench, 'SPX')
  // The next choice takes the words away.
  await row(page, 'SPY').click()
  await expect(refused).toBeHidden()
  await shows(bench, 'SPY')
  expect(errors.filter((text) => !/\b(404|503)\b/.test(text))).toEqual([])
})

test('the shown list holds its pairs while the screen is shown, and none when it is hidden or left', async ({
  page,
  baseURL,
  errors,
}) => {
  const api = await start(page, baseURL)
  await api.follow({ symbol: 'SPX' })
  const core = await api.copyList('Core')
  const odd = await api.copyList('Odd lots')
  await page.goto('/#/workbench?symbol=SPX')
  await shows(page, 'SPX')
  // The three of the symbol's quote in the workbench's top line (WP-1.8Q), and none of a list.
  await expect.poll(() => api.quotePairs()).toBe(3)
  await page.goto(`/#/watchlists?list=${core}`)
  await expect(row(page, 'SPY')).toHaveAttribute('data-state', 'live')
  // Three each for SPY, SPX and AAPL; none for the future and the option (SUB-05).
  await expect.poll(() => api.quotePairs()).toBe(9)
  await hide(page, true)
  await expect.poll(() => api.quotePairs()).toBe(0)
  await hide(page, false)
  await expect.poll(() => api.quotePairs()).toBe(9)
  await expect(row(page, 'SPY')).toHaveAttribute('data-state', 'live')
  // Another list: its own pairs alone, those of T.
  await listed(page, odd).click()
  await expect(row(page, 'T')).toHaveAttribute('data-state', 'live')
  await expect.poll(() => api.quotePairs()).toBe(3)
  // T's go with the list, and the workbench asks those of its symbol.
  await page.goto('/#/workbench?symbol=SPX')
  await shows(page, 'SPX')
  await expect(page.getByTestId('quote')).toHaveAttribute('data-state', 'live')
  await page.waitForTimeout(1000)
  expect(await api.quotePairs()).toBe(3)
  expect(errors).toEqual([])
})

test('the address says which list, over a reload; without one it is the pop-up’s choice, else the first; one that is not there is said', async ({
  page,
  baseURL,
  errors,
}) => {
  const api = await start(page, baseURL)
  await api.follow({ symbol: 'SPX' })
  const first = await api.makeList('First', EQUITIES('SPY'))
  const second = await api.makeList('Second', EQUITIES('T'))
  const third = await api.makeList('Third', EQUITIES('AAPL'))
  await page.goto('/#/watchlists')
  await expect(page).toHaveTitle('Watchlists · Self-3-Trader')
  await expect(nameField(page)).toHaveValue('First')
  await expect.poll(() => params(page).get('list')).toBe(first.id)
  // A choice goes into the address without a step in the history.
  const steps = await page.evaluate(() => history.length)
  await listed(page, second.id).click()
  await expect(row(page, 'T')).toBeVisible()
  expect(params(page).get('list')).toBe(second.id)
  expect(await page.evaluate(() => history.length)).toBe(steps)
  await page.reload()
  await expect(nameField(page)).toHaveValue('Second')
  // The menu leads back to the list that this window showed.
  const menu = async (name: string) => {
    await page.getByTestId('screens').click()
    await page.getByRole('menuitem', { name, exact: true }).click()
    await expect(page.getByRole('main', { name })).toBeVisible()
  }
  await menu('Workbench')
  await shows(page, 'SPX')
  await menu('Watchlists')
  await expect(nameField(page)).toHaveValue('Second')
  expect(params(page).get('list')).toBe(second.id)
  // The screen never writes the pop-up's choice, and opens on it without an id.
  expect(await page.evaluate(() => localStorage.getItem('s3t.workbench.watchlist'))).toBeNull()
  await page.evaluate((id) => localStorage.setItem('s3t.workbench.watchlist', id), third.id)
  await page.goto('/#/watchlists')
  await expect(nameField(page)).toHaveValue('Third')

  await page.goto('/#/watchlists?list=nosuch')
  await expect(said(page)).toHaveText('The list of this address is not there.')
  await expect(nameField(page)).toHaveValue('First')
  await expect.poll(() => params(page).get('list')).toBe(first.id)
  // The lists by the keys: one stop, the arrows move, Enter shows.
  await listed(page, first.id).focus()
  await page.keyboard.press('ArrowDown')
  await expect(listed(page, second.id)).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(nameField(page)).toHaveValue('Second')
  await expect(said(page)).toHaveText('')
  expect(errors).toEqual([])
})

const BROKER = (url: URL) =>
  url.pathname === '/api/symbols' && url.searchParams.get('broker') === 'true'

test('an entry is added from a match alone: Enter waits for the broker’s answer, takes the symbol typed whole, and says where there is none', async ({
  page,
  baseURL,
  errors,
}) => {
  const api = await start(page, baseURL)
  const list = await api.makeList('Adding', EQUITIES('SPY'))
  await page.goto(`/#/watchlists?list=${list.id}`)
  await expect(row(page, 'SPY')).toBeVisible()
  const word = page.getByTestId('add-said')
  const held: (() => Promise<void>)[] = []
  await page.route(BROKER, (route) => {
    held.push(() => route.continue().catch(() => {}))
  })
  // SPOT is the broker's alone: Enter comes before its answer and is kept.
  await adding(page).fill('spot')
  await page.keyboard.press('Enter')
  await expect.poll(() => held.length).toBe(1)
  await expect(page.getByTestId('broker-said')).toHaveText('Asking the broker…')
  expect(await symbols(page)).toEqual(['SPY'])
  await page.unroute(BROKER)
  for (const release of held.splice(0)) await release()
  await expect.poll(() => symbols(page)).toEqual(['SPY', 'SPOT'])
  await expect(addPopup(page)).toBeHidden()
  await expect(adding(page)).toHaveValue('')

  // No match of the name: nothing is added, and the text stays.
  await adding(page).fill('spdr')
  await page.keyboard.press('Enter')
  await expect(word).toHaveText('No match is named SPDR: choose one.')
  await expect(adding(page)).toHaveValue('spdr')
  await expect(match(page, 'SPAB')).toBeVisible()
  await adding(page).fill('spy')
  await expect(word).toHaveCount(0)
  // One that the list has is muted, says so, and is no choice.
  await expect(match(page, 'SPY')).toContainText('in this list')
  await expect(match(page, 'SPY')).toHaveAttribute('aria-disabled', 'true')
  await page.keyboard.press('Enter')
  await expect(word).toHaveText('SPY is in the list already.')
  // The arrows skip it; Enter takes the active match.
  await expect(match(page, 'SPYG')).toBeVisible()
  await page.keyboard.press('ArrowDown')
  const active = addPopup(page).locator('[role="option"][aria-selected="true"]')
  const chosen = await active.getAttribute('data-symbol')
  expect(chosen).not.toBe('SPY')
  await page.keyboard.press('Enter')
  await expect.poll(() => symbols(page)).toEqual(['SPY', 'SPOT', chosen])
  // Esc and leaving the box drop the text and add nothing.
  await adding(page).fill('aap')
  await expect(match(page, 'AAPL')).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(addPopup(page)).toBeHidden()
  await expect(adding(page)).toHaveValue('')
  await adding(page).fill('aap')
  await nameField(page).focus()
  await expect(addPopup(page)).toBeHidden()
  await expect(adding(page)).toHaveValue('')
  expect(await api.lists()).toMatchObject([{ count: 3 }])
  expect(errors).toEqual([])
})

test('a double click removes one entry and deletes no list', async ({ page, baseURL, errors }) => {
  const api = await start(page, baseURL)
  const list = await api.makeList('Double', EQUITIES('SPY', 'AAPL', 'T'))
  await page.goto(`/#/watchlists?list=${list.id}`)
  await expect(row(page, 'T')).toBeVisible()
  await remove(page, 'SPY').dblclick()
  await expect.poll(() => symbols(page)).toEqual(['AAPL', 'T'])
  await page.getByTestId('list-delete').dblclick()
  await expect(page.getByTestId('list-delete')).toHaveText('Delete “Double” (2)')
  await page.waitForTimeout(500)
  expect(await symbols(page)).toEqual(['AAPL', 'T'])
  expect(await api.lists()).toHaveLength(1)
  // Left, the question is taken back.
  await nameField(page).focus()
  await expect(page.getByTestId('list-delete')).toHaveText('')
  expect(errors).toEqual([])
})

// Another order (P6): a drag by the grip, and Alt with an arrow. A drop is one request, a press one.

const grip = (page: Page, name: string): Locator =>
  page.getByRole('button', { name: `Move ${name}`, exact: true })
const dropLine = (page: Page): Locator => page.getByTestId('drop-line')

async function middle(one: Locator): Promise<{ x: number; y: number }> {
  const at = await one.boundingBox()
  if (at === null) throw new Error('not drawn')
  return { x: at.x + at.width / 2, y: at.y + at.height / 2 }
}

/** Takes a grip and moves the pointer to a height; the button stays pressed. */
async function dragTo(page: Page, from: Locator, y: number): Promise<void> {
  const at = await middle(from)
  await page.mouse.move(at.x, at.y)
  await page.mouse.down()
  await page.mouse.move(at.x, (at.y + y) / 2)
  await page.mouse.move(at.x, y)
}

test('an entry is moved by a drag and by the keys, one request each, and every window shows the order', async ({
  page,
  baseURL,
  context,
  errors,
}) => {
  const api = await start(page, baseURL)
  await api.follow({ symbol: 'SPX' })
  const list = await api.makeList('Order', EQUITIES('SPY', 'AAPL', 'T', 'BRK/B'))
  await page.goto(`/#/watchlists?list=${list.id}`)
  const second = await windowAt(context, `/#/watchlists?list=${list.id}`)
  const bench = await windowAt(context, '/#/workbench?symbol=SPX')
  await shows(bench, 'SPX')
  await box(bench).click()
  for (const one of [page, second]) await expect(row(one, 'BRK/B')).toBeVisible()
  await expect(popupRow(bench, 'BRK/B')).toBeVisible()
  const edits = sent(page)
  const order = () =>
    edits.map(({ body }) =>
      (body as { entries: { symbol: string }[] }).entries.map((e) => e.symbol),
    )

  // Up: over the upper half of a row it lands before that row, and a line says so.
  const top = async (symbol: string) => (await row(page, symbol).boundingBox())?.y ?? 0
  await dragTo(page, grip(page, 'T'), (await top('SPY')) + 4)
  const line = await dropLine(page).boundingBox()
  expect(Math.abs((line?.y ?? 0) + 1 - (await top('SPY')))).toBeLessThanOrEqual(1)
  await page.mouse.up()
  await expect(dropLine(page)).toHaveCount(0)
  for (const one of [page, second]) {
    await expect.poll(() => symbols(one)).toEqual(['T', 'SPY', 'AAPL', 'BRK/B'])
  }
  await expect
    .poll(() =>
      popup(bench)
        .locator('[role="option"]')
        .evaluateAll((all) => all.map((one) => one.getAttribute('data-symbol'))),
    )
    .toEqual(['T', 'SPY', 'AAPL', 'BRK/B'])
  // Down, below the last row: to the end.
  await dragTo(page, grip(page, 'T'), (await top('BRK/B')) + 60)
  await page.mouse.up()
  await expect.poll(() => symbols(page)).toEqual(['SPY', 'AAPL', 'BRK/B', 'T'])
  expect(edits).toHaveLength(2)

  // Let go where it stands, or given back by Esc: nothing is asked.
  await dragTo(page, grip(page, 'AAPL'), (await top('AAPL')) + 20)
  await expect(dropLine(page)).toHaveCount(0)
  await page.mouse.up()
  await dragTo(page, grip(page, 'AAPL'), (await top('SPY')) + 4)
  await expect(dropLine(page)).toHaveCount(1)
  await page.keyboard.press('Escape')
  await expect(dropLine(page)).toHaveCount(0)
  await page.mouse.up()
  await page.waitForTimeout(300)
  expect(edits).toHaveLength(2)

  // The keys: three presses in a row are three requests, each from the answer of the one before.
  await rows(page).getByRole('listbox').focus()
  await page.keyboard.press('Home')
  for (let i = 0; i < 3; i++) await page.keyboard.press('Alt+ArrowDown')
  for (const one of [page, second]) {
    await expect.poll(() => symbols(one)).toEqual(['AAPL', 'BRK/B', 'T', 'SPY'])
  }
  await expect(row(page, 'SPY')).toHaveAttribute('aria-selected', 'true')
  await page.keyboard.press('Alt+ArrowDown') // at the end: nothing to move
  await page.keyboard.press('Alt+ArrowUp')
  await expect.poll(() => symbols(page)).toEqual(['AAPL', 'BRK/B', 'SPY', 'T'])
  expect(order()).toEqual([
    ['T', 'SPY', 'AAPL', 'BRK/B'],
    ['SPY', 'AAPL', 'BRK/B', 'T'],
    ['AAPL', 'SPY', 'BRK/B', 'T'],
    ['AAPL', 'BRK/B', 'SPY', 'T'],
    ['AAPL', 'BRK/B', 'T', 'SPY'],
    ['AAPL', 'BRK/B', 'SPY', 'T'],
  ])
  await expect(said(page)).toHaveText('')

  // Moved while another window edits: not made, and said.
  const held = await holding(page, 'PUT', `/api/watchlists/${list.id}`)
  await page.keyboard.press('Alt+ArrowUp')
  await held.waits()
  await api.editList(list.id, { entries: EQUITIES('AAPL', 'SPY', 'T') })
  await expect(row(page, 'BRK/B')).toHaveCount(0)
  await held.release()
  await expect(said(page)).toHaveText(
    'SPY was not moved: the list was changed in another window at the same moment.',
  )
  expect(await symbols(page)).toEqual(['AAPL', 'SPY', 'T'])
  expect(own(errors)).toEqual([])
})

test('a row dragged to the edge of a long list scrolls it on, and lands far down in one request', async ({
  page,
  baseURL,
  errors,
}) => {
  await page.setViewportSize({ width: 1024, height: 600 })
  const api = await start(page, baseURL)
  const list = await api.makeList(
    'Tall',
    Array.from({ length: 60 }, (_, i) => ({ symbol: `/F${i}`, kind: 'future' })),
  )
  await page.goto(`/#/watchlists?list=${list.id}`)
  await expect(row(page, '/F0')).toBeVisible()
  const edits = sent(page)
  const bottom = await page.getByRole('main').boundingBox()
  await dragTo(page, grip(page, '/F0'), (bottom?.y ?? 0) + (bottom?.height ?? 0) - 12)
  await expect(row(page, '/F59')).toBeInViewport()
  await page.mouse.up()
  await expect.poll(async () => (await symbols(page)).indexOf('/F0')).toBeGreaterThan(50)
  expect(edits).toHaveLength(1)
  // The titles of the columns stay in view, and a row that the keys bring into view stands under them.
  const titles = rows(page).getByText('Chg %')
  await expect(titles).toBeInViewport()
  await rows(page).getByRole('listbox').focus()
  await page.keyboard.press('Home')
  await expect(row(page, '/F1')).toBeInViewport({ ratio: 1 })
  await page.keyboard.press('End')
  for (let i = 0; i < 25; i++) await page.keyboard.press('ArrowUp')
  const active = await rows(page).locator('[aria-selected="true"]').boundingBox()
  const under = await titles.boundingBox()
  expect(active?.y ?? 0).toBeGreaterThanOrEqual((under?.y ?? 0) + (under?.height ?? 0) - 1)
  expect(errors).toEqual([])
})

test('the lists are put into another order, by a drag and by the keys; the pop-up opens on the first; an order that misses a list is said', async ({
  page,
  baseURL,
  context,
  errors,
}) => {
  const api = await start(page, baseURL)
  await api.follow({ symbol: 'SPX' })
  const a = await api.makeList('A', EQUITIES('SPY'))
  const b = await api.makeList('B', EQUITIES('AAPL'))
  const c = await api.makeList('C', EQUITIES('T'))
  await page.goto(`/#/watchlists?list=${b.id}`)
  const second = await windowAt(context, '/#/watchlists')
  const bench = await windowAt(context, '/#/workbench?symbol=SPX')
  await shows(bench, 'SPX')
  const names = (one: Page) =>
    one.getByTestId('lists').locator('[data-list] .name').allTextContents()
  for (const one of [page, second]) await expect.poll(() => names(one)).toEqual(['A', 'B', 'C'])

  const at = await listed(page, a.id).boundingBox()
  await dragTo(page, grip(page, 'C'), (at?.y ?? 0) + 4)
  await page.mouse.up()
  for (const one of [page, second]) await expect.poll(() => names(one)).toEqual(['C', 'A', 'B'])
  // A drag shows no other list.
  await expect(nameField(page)).toHaveValue('B')
  await box(bench).click()
  await expect(popupChoice(bench)).toHaveText(['C (1)', 'A (1)', 'B (1)'])
  await expect(popupRow(bench, 'T')).toBeVisible()

  // By the keys, on the list that has the focus; it keeps the focus.
  await listed(page, b.id).focus()
  await page.keyboard.press('Alt+ArrowUp')
  await expect.poll(() => names(page)).toEqual(['C', 'B', 'A'])
  await expect(listed(page, b.id)).toBeFocused()
  await page.keyboard.press('Alt+ArrowUp')
  await expect.poll(() => names(second)).toEqual(['B', 'C', 'A'])
  await expect(listed(page, b.id)).toBeFocused()

  // A list more in another window at the same moment.
  const held = await holding(page, 'PUT', '/api/watchlists')
  await page.keyboard.press('Alt+ArrowDown')
  await held.waits()
  await api.makeList('D')
  await held.release()
  await expect(said(page)).toHaveText(
    'The order was not changed: a list was added or deleted at the same moment.',
  )
  for (const one of [page, second])
    await expect.poll(() => names(one)).toEqual(['B', 'C', 'A', 'D'])
  expect((await api.lists()).map(({ id }) => id).slice(0, 3)).toEqual([b.id, c.id, a.id])
  expect(own(errors)).toEqual([])
})

test('an edit keeps the subscription of the shown list, here and in a pop-up: no row goes and comes back', async ({
  page,
  baseURL,
  context,
  errors,
}) => {
  // Until 2026-12-23 the rows asked for the list anew at every message of the topic `watchlists`, so they
  // were gone for some milliseconds after each edit, and a key pressed then did nothing.
  const api = await start(page, baseURL)
  await api.follow({ symbol: 'SPX' })
  const list = await api.makeList('Kept', EQUITIES('SPY', 'AAPL', 'T'))
  const asked = (one: Page) => {
    const all: string[] = []
    one.on('websocket', (socket) =>
      socket.on('framesent', ({ payload }) => {
        if (String(payload).includes(`"list":"${list.id}"`)) all.push(String(payload))
      }),
    )
    return all
  }
  const here = asked(page)
  await page.goto('about:blank')
  await page.goto(`/?wire=json#/watchlists?list=${list.id}`)
  const bench = await context.newPage()
  const there = asked(bench)
  await bench.goto('/?wire=json#/workbench?symbol=SPX')
  await shows(bench, 'SPX')
  await box(bench).click()
  await expect(popupRow(bench, 'T')).toBeVisible()
  await expect(row(page, 'T')).toHaveAttribute('data-state', 'live')

  await rows(page).getByRole('listbox').focus()
  let order = ['SPY', 'AAPL', 'T']
  for (let n = 0; n < 4; n++) {
    await page.keyboard.press('Home')
    for (let i = 0; i < 3; i++) await page.keyboard.press('Alt+ArrowDown')
    order = [...order.slice(1), order[0]]
    await expect.poll(() => symbols(page)).toEqual(order)
  }
  await nameField(page).fill('Kept still')
  await page.keyboard.press('Enter')
  await expect(popupChoice(bench)).toHaveText(['Kept still (3)'])
  // Three rows: the first goes to the end by two places, and the third press has nothing to move.
  await expect.poll(async () => (await api.watchlist(list.id)).revision).toBe(1 + 4 * 2 + 1)
  expect(here).toHaveLength(1)
  expect(there).toHaveLength(1)
  expect(errors).toEqual([])
})

// The copy of a list of the broker's (P8), and the broker away (P9).

const copyBox = (page: Page): Locator =>
  page.getByRole('dialog', { name: 'Copy a list from the broker' })
const atBroker = (page: Page, name: string): Locator =>
  copyBox(page).getByRole('button', { name: new RegExp(`^${name} `) })

test('a list of the broker’s is copied by a click; a longer one says what was taken; every window has it', async ({
  page,
  baseURL,
  context,
  errors,
}) => {
  const api = await start(page, baseURL)
  await api.follow({ symbol: 'SPX' })
  await page.goto('/#/watchlists')
  await expect(page.getByTestId('no-list')).toBeVisible()
  const second = await windowAt(context, '/#/watchlists')
  const bench = await windowAt(context, '/#/workbench?symbol=SPX')
  await shows(bench, 'SPX')
  await box(bench).click()
  let reads = 0
  page.on('request', (request) => {
    if (new URL(request.url()).pathname === '/api/broker-watchlists') reads += 1
  })

  await page.getByTestId('copy').click()
  await expect(atBroker(page, 'Core')).toContainText('5 entries · 3 quoted')
  await expect(atBroker(page, 'Long list')).toContainText('120 entries, the first 100 are copied')
  await expect(copyBox(page).getByRole('listitem').first().getByRole('button')).toBeFocused()
  expect(reads).toBe(1)
  await atBroker(page, 'Core').click()
  await expect(copyBox(page)).toBeHidden()
  for (const one of [page, second]) {
    await expect(nameField(one)).toHaveValue('Core')
    await expect(row(one, 'AAPL')).toHaveAttribute('data-state', 'live')
  }
  await expect(popupChoice(bench)).toHaveText(['Core (5)'])
  await expect(popupRow(bench, 'AAPL')).toBeVisible()
  await expect(said(page)).toHaveText('')

  await page.getByTestId('copy').click()
  await atBroker(page, 'Long list').click()
  await expect(nameField(page)).toHaveValue('Long list')
  await expect(said(page)).toHaveText('“Long list” was copied: 100 of its 120 entries.')
  await expect(page.getByTestId('list-count')).toHaveText('100 entries')
  expect(reads).toBe(2)
  expect(errors).toEqual([])
})

test('a copy whose name is taken asks: another name, or the entries replaced; a change of the own list takes the question back', async ({
  page,
  baseURL,
  errors,
}) => {
  const api = await start(page, baseURL)
  const core = await api.makeList('Core', EQUITIES('T'))
  await page.goto('/#/watchlists')
  await expect(row(page, 'T')).toBeVisible()
  const question = page.getByTestId('copy-question')
  const name = page.getByLabel('Name of the copy')

  await page.getByTestId('copy').click()
  await atBroker(page, 'Core').click()
  await expect(question).toHaveText('“Core” is here already, with 1 entry.')
  // The answer that loses nothing has the focus, with a name that is free.
  await expect(name).toBeFocused()
  await expect(name).toHaveValue('Core 2')
  expect((await api.watchlist(core.id)).entries.map((e) => e.symbol)).toEqual(['T'])
  // A name that is taken too is said at its field.
  await name.fill('Core')
  await page.keyboard.press('Enter')
  await expect(copyBox(page).getByRole('alert')).toHaveText('A list named “Core” is there already.')
  await name.fill('Core 2')
  await page.keyboard.press('Enter')
  await expect(copyBox(page)).toBeHidden()
  await expect(nameField(page)).toHaveValue('Core 2')
  await expect(page.getByTestId('list-count')).toHaveText('5 entries')
  expect(await api.lists()).toMatchObject([
    { name: 'Core', count: 1 },
    { name: 'Core 2', count: 5 },
  ])

  await page.getByTestId('copy').click()
  await atBroker(page, 'Core').click()
  await expect(question).toBeVisible()
  await expect(name).toHaveValue('Core 3')
  // The own list is edited elsewhere: the question was of another one.
  await api.editList(core.id, { entries: EQUITIES('T', 'AAPL') })
  await expect(question).toHaveCount(0)
  await atBroker(page, 'Core').click()
  await expect(question).toHaveText('“Core” is here already, with 2 entries.')
  await copyBox(page).getByRole('button', { name: 'Replace its entries' }).click()
  await expect(copyBox(page)).toBeHidden()
  await expect(nameField(page)).toHaveValue('Core')
  expect(params(page).get('list')).toBe(core.id)
  await expect.poll(async () => (await symbols(page)).slice(0, 3)).toEqual(['SPY', 'SPX', 'AAPL'])
  expect(await api.lists()).toHaveLength(2)
  expect(own(errors)).toEqual([])
})

test('while the broker is away the lists are edited as ever, and what needs it says so where it is asked', async ({
  page,
  baseURL,
  control,
  errors,
}) => {
  test.setTimeout(90_000)
  const api = await start(page, baseURL)
  const list = await api.makeList('Away', EQUITIES('SPY', 'AAPL'))
  await api.makeList('Beside', EQUITIES('SPLG'))
  await page.goto(`/#/watchlists?list=${list.id}`)
  await expect(row(page, 'SPY')).toHaveAttribute('data-state', 'live')
  await expect(page.getByTestId('list-reason')).toHaveCount(0)
  await control.restFail(200)
  await control.dropStream(12)
  try {
    // The rows are not live, and the header says why.
    await expect(page.getByTestId('list-reason')).toHaveText('not live: no stream')
    await expect(row(page, 'SPY')).toHaveAttribute('data-state', 'stale')
    // The copy and the broker's matches ask at once: both waits are the client's.
    await page.getByTestId('copy').click()
    await expect(copyBox(page)).toContainText("Reading the broker's lists…")
    await expect(copyBox(page).getByRole('alert')).toHaveText(
      "The broker's lists could not be read now.",
      { timeout: 25_000 },
    )
    await control.restMend()
    await copyBox(page).getByRole('button', { name: 'Try again' }).click()
    await expect(atBroker(page, 'Core')).toBeVisible()
    await page.keyboard.press('Escape')
    await expect(copyBox(page)).toBeHidden()

    // The edits need no broker: an own symbol is found, added, moved and removed, the list renamed.
    await control.restFail(200)
    await adding(page).fill('splg')
    await page.keyboard.press('Enter')
    await expect.poll(() => symbols(page)).toEqual(['SPY', 'AAPL', 'SPLG'])
    await rows(page).getByRole('listbox').focus()
    await page.keyboard.press('End')
    await page.keyboard.press('Alt+ArrowUp')
    await expect.poll(() => symbols(page)).toEqual(['SPY', 'SPLG', 'AAPL'])
    await remove(page, 'SPY').click()
    await expect.poll(() => symbols(page)).toEqual(['SPLG', 'AAPL'])
    await nameField(page).fill('Still here')
    await page.keyboard.press('Enter')
    await expect.poll(async () => (await api.watchlist(list.id)).name).toBe('Still here')
    // The broker's part of the matches says that it is missing.
    await adding(page).fill('spot')
    await page.keyboard.press('Enter')
    await expect(page.getByTestId('broker-said')).toHaveText(
      'The broker could not be asked: its matches are missing.',
      { timeout: 25_000 },
    )
    await expect(page.getByTestId('add-said')).toHaveText('No match is named SPOT: choose one.')
  } finally {
    await control.restMend()
  }
  await page.keyboard.press('Escape')
  await expect(row(page, 'AAPL')).toHaveAttribute('data-state', 'live', { timeout: 20_000 })
  await expect(page.getByTestId('list-reason')).toHaveCount(0)
  expect(errors.filter((text) => !/\b503\b/.test(text))).toEqual([])
})

// The layout (P10; UI-08, UI-09), by position.

for (const size of [
  { width: 1440, height: 900 },
  { width: 1024, height: 600 },
  { width: 800, height: 560 },
]) {
  const stacked = size.width < 1024

  test(`the two panels at ${size.width} by ${size.height}: ${stacked ? 'stacked, and the page scrolls' : 'side by side, and each scrolls inside'}`, async ({
    page,
    baseURL,
    errors,
  }) => {
    await page.setViewportSize(size)
    const api = await start(page, baseURL)
    const long = await api.copyList('Long list')
    const taken = await api.makeList('Taken')
    await page.goto(`/#/watchlists?list=${long}`)
    await expect(row(page, 'SPY')).toBeVisible()
    const placed = async (one: Locator) => {
      const at = await one.boundingBox()
      if (at === null) throw new Error('not drawn')
      return at
    }
    const lists = await placed(page.getByRole('region', { name: 'Watchlists' }))
    const panel = await placed(page.getByRole('region', { name: 'The watchlist Long list' }))
    if (stacked) expect(panel.y).toBeGreaterThanOrEqual(lists.y + lists.height)
    else expect(panel.x).toBeGreaterThanOrEqual(lists.x + lists.width)
    const scrolls = await page.evaluate(() => {
      const root = document.documentElement
      return [root.scrollHeight > innerHeight, root.scrollWidth > innerWidth]
    })
    expect(scrolls).toEqual([stacked, false])
    // The controls of a row stand level with it and inside the window.
    const at = await placed(row(page, 'SPX'))
    const bin = await placed(remove(page, 'SPX'))
    expect(Math.abs(bin.y + bin.height / 2 - (at.y + at.height / 2))).toBeLessThanOrEqual(1)
    expect(bin.x).toBeGreaterThanOrEqual(at.x + at.width)
    expect(bin.x + bin.width).toBeLessThanOrEqual(size.width)

    // What is asked and said moves nothing: the question, a refusal, the line of what was not made.
    const before = await placed(row(page, 'SPX'))
    await page.getByTestId('list-delete').click()
    await expect(page.getByTestId('list-delete')).toHaveText('Delete “Long list” (100)')
    expect(await placed(row(page, 'SPX'))).toEqual(before)
    const asks = await placed(page.getByTestId('list-delete'))
    expect(asks.x + asks.width).toBeLessThanOrEqual(size.width)
    await page.keyboard.press('Escape')
    await nameField(page).fill('Taken')
    await page.keyboard.press('Enter')
    const refusal = page.getByTestId('name-said')
    await expect(refusal).toBeVisible()
    expect(await placed(row(page, 'SPX'))).toEqual(before)
    await page.keyboard.press('Escape')
    await adding(page).fill('brk')
    await expect(match(page, 'BRK/B')).toBeVisible()
    const matches = await placed(addPopup(page))
    expect(matches.x + matches.width).toBeLessThanOrEqual(size.width)
    expect(matches.y + matches.height).toBeLessThanOrEqual(size.height)
    await match(page, 'BRK/B').click()
    await expect(said(page)).not.toHaveText('')
    expect(await placed(row(page, 'SPX'))).toEqual(before)

    // The pop-up of the copy stays inside the window.
    await page.getByTestId('copy').click()
    await expect(atBroker(page, 'Core')).toBeVisible()
    const copy = await placed(copyBox(page))
    expect(copy.x + copy.width).toBeLessThanOrEqual(size.width)
    expect(copy.y + copy.height).toBeLessThanOrEqual(size.height)
    await page.keyboard.press('Escape')
    await expect(listed(page, taken.id)).toBeVisible()

    if (stacked) {
      // Many lists push the chosen one no further down: they scroll in their panel.
      for (let n = 0; n < 12; n++) await api.makeList(`More ${n}`)
      await expect(page.getByTestId('lists').locator('[data-list]')).toHaveCount(14)
      await page.evaluate(() => scrollTo(0, 0))
      expect((await placed(adding(page))).y).toBeLessThan(size.height - 100)
      // The box at the window's bottom: the matches open above it.
      const at = await placed(adding(page))
      await page.setViewportSize({ width: size.width, height: Math.ceil(at.y + at.height + 24) })
      const low = await placed(adding(page))
      await adding(page).fill('brk')
      await expect(match(page, 'BRK/B')).toBeVisible()
      const over = await placed(addPopup(page))
      expect(over.y).toBeGreaterThanOrEqual(0)
      expect(over.y + over.height).toBeLessThanOrEqual(low.y)
    }
    expect(own(errors)).toEqual([])
  })
}

// A double click (the owner's look, 2026-12-23): the symbol is chosen, as by a click, and this window goes
// on to the workbench with it.

test('a double click on a row opens the workbench of its symbol in this window; the way back is the list', async ({
  page,
  baseURL,
  context,
  errors,
}) => {
  const api = await start(page, baseURL)
  await api.follow({ symbol: 'SPX' })
  const list = await api.copyList('Core')
  await page.goto(`/#/watchlists?list=${list}`)
  const bench = await windowAt(context, '/#/workbench?symbol=SPX')
  await shows(bench, 'SPX')
  await expect(row(page, 'AAPL')).toHaveAttribute('data-state', 'live')
  const chosen: unknown[] = []
  page.on('request', (request) => {
    if (request.method() === 'PUT' && request.url().endsWith('/api/selection')) {
      chosen.push(request.postDataJSON())
    }
  })

  // What is not quoted opens nothing.
  const muted = (await symbols(page))[3] ?? ''
  await row(page, muted).dblclick({ force: true })
  await page.waitForTimeout(400)
  await expect(page.getByRole('main', { name: 'Watchlists' })).toBeVisible()
  expect(chosen).toEqual([])

  await row(page, 'AAPL').dblclick()
  await shows(page, 'AAPL')
  expect(params(page).get('symbol')).toBe('AAPL')
  expect(params(page).has('link')).toBe(false)
  await shows(bench, 'AAPL')
  // One choice, though it was two clicks.
  expect(chosen).toEqual([{ symbol: 'AAPL' }])

  await page.goBack()
  await expect(nameField(page)).toHaveValue('Core')
  expect(params(page).get('list')).toBe(list)
  // The symbol that the windows show already is asked all the same, once: the backend then drops what
  // it kept as "not found" of it (decision 3 of the review of 2026-12-23; until WP-1.8R, session 3,
  // nothing was asked). And by the keys.
  await row(page, 'AAPL').dblclick()
  await shows(page, 'AAPL')
  expect(chosen).toEqual([{ symbol: 'AAPL' }, { symbol: 'AAPL' }])
  await page.goBack()
  await expect(row(page, 'SPY')).toBeVisible()
  await rows(page).getByRole('listbox').focus()
  await page.keyboard.press('Home')
  await page.keyboard.press('Shift+Enter')
  await shows(page, 'SPY')
  await shows(bench, 'SPY')
  expect(errors).toEqual([])
})

test('a double click on a symbol that is not opened stays and says so; a window with an unlinked workbench keeps it unlinked', async ({
  page,
  baseURL,
  context,
  errors,
}) => {
  const api = await start(page, baseURL)
  await api.follow({ symbol: 'SPX' })
  const list = await api.makeList('Double', EQUITIES('SPY', 'BRK/B', 'AAPL'))
  await page.goto('/#/workbench?symbol=SPX&link=off')
  await shows(page, 'SPX')
  const bench = await windowAt(context, '/#/workbench?symbol=SPX')
  await shows(bench, 'SPX')
  await page.goto(`/#/watchlists?list=${list.id}`)
  await expect(row(page, 'AAPL')).toHaveAttribute('data-state', 'live')

  await row(page, 'BRK/B').dblclick()
  await expect(page.getByTestId('row-said')).toHaveText(
    'BRK/B was not opened: the broker knows no stock, ETF or index of this symbol.',
  )
  await page.waitForTimeout(400)
  await expect(page.getByTestId('row-said')).toBeVisible()
  await expect(page.getByRole('main', { name: 'Watchlists' })).toBeVisible()
  await shows(bench, 'SPX')
  await page.keyboard.press('Escape')

  await row(page, 'AAPL').dblclick()
  await shows(page, 'AAPL')
  expect(params(page).get('link')).toBe('off')
  await shows(bench, 'AAPL') // the click on the list is a choice for the windows that follow
  expect(own(errors)).toEqual([])
})

// The fixes of the review of 2026-12-23 (WP-1.8R, session 2), each from the finding's own case and seen to
// fail on the code of before.

/** Rows that ask the broker for nothing. */
const FUTURES = (n: number) =>
  Array.from({ length: n }, (_, i) => ({ symbol: `/F${i}`, kind: 'future' }))

test('a held Delete or Backspace removes one entry; pressed again it removes the next', async ({
  page,
  baseURL,
  errors,
}) => {
  const api = await start(page, baseURL)
  const list = await api.makeList('Held', FUTURES(30))
  await page.goto(`/#/watchlists?list=${list.id}`)
  await expect(row(page, '/F29')).toBeVisible()
  const edits = sent(page)
  await rows(page).getByRole('listbox').focus()
  await page.keyboard.press('Home')
  for (const [n, key] of ['Delete', 'Backspace'].entries()) {
    // A key that goes down again without having come up is the system's repeat (`event.repeat`).
    for (let i = 0; i < 20; i++) {
      await page.keyboard.down(key)
      await page.waitForTimeout(30)
    }
    await page.keyboard.up(key)
    await expect.poll(async () => (await api.watchlist(list.id)).entries.length).toBe(29 - n)
    await page.waitForTimeout(300)
    expect(edits).toHaveLength(n + 1)
    expect((await api.watchlist(list.id)).entries).toHaveLength(29 - n)
  }
  expect((await symbols(page)).slice(0, 2)).toEqual(['/F2', '/F3'])
  expect(errors).toEqual([])
})

test('after a name that is taken the next edits go on from the last answer, also while the topic is slow', async ({
  page,
  baseURL,
  errors,
}) => {
  const api = await start(page, baseURL)
  await api.makeList('Taken')
  const list = await api.makeList('Slow', EQUITIES('SPY', 'AAPL', 'T'))
  const topics = await listTopics(page)
  await page.goto('about:blank')
  await page.goto(`/?wire=json#/watchlists?list=${list.id}`)
  await expect(row(page, 'T')).toBeVisible()
  const edits = sent(page)
  const listbox = rows(page).getByRole('listbox')

  topics.hold()
  await listbox.focus()
  await page.keyboard.press('End')
  await page.keyboard.press('Alt+ArrowUp')
  await expect.poll(async () => (await api.watchlist(list.id)).revision).toBe(2)
  await nameField(page).fill('Taken')
  await page.keyboard.press('Enter')
  await expect(page.getByTestId('name-said')).toHaveText('A list named “Taken” is there already.')
  await nameField(page).press('Escape')
  await listbox.focus()
  await page.keyboard.press('Alt+ArrowDown')
  await expect.poll(async () => (await api.watchlist(list.id)).revision).toBe(3)
  await page.keyboard.press('Delete')
  await expect.poll(async () => (await api.watchlist(list.id)).revision).toBe(4)
  topics.release()

  await expect.poll(() => symbols(page)).toEqual(['SPY', 'AAPL'])
  await expect(said(page)).toHaveText('')
  // The rename and the move after it both name the revision of the last answer.
  expect(edits.map(({ body }) => (body as { revision: number }).revision)).toEqual([1, 2, 2, 3])
  expect(own(errors)).toEqual([])
})

test('after an edit of another window the next one is made from the list as it is, also while the topic is slow', async ({
  page,
  baseURL,
  errors,
}) => {
  const api = await start(page, baseURL)
  const list = await api.makeList('Slow', EQUITIES('SPY', 'AAPL', 'T'))
  const topics = await listTopics(page)
  await page.goto('about:blank')
  await page.goto(`/?wire=json#/watchlists?list=${list.id}`)
  await expect(row(page, 'T')).toBeVisible()

  topics.hold()
  await api.editList(list.id, { entries: EQUITIES('SPY', 'AAPL', 'T', 'QQQ') })
  await remove(page, 'SPY').click()
  await expect(said(page)).toHaveText(
    'SPY was not removed: the list was changed in another window at the same moment.',
  )
  await remove(page, 'T').click()
  await expect
    .poll(async () => (await api.watchlist(list.id)).entries.map((e) => e.symbol))
    .toEqual(['SPY', 'AAPL', 'QQQ'])
  await expect(said(page)).toHaveText('')
  topics.release()
  await expect.poll(() => symbols(page)).toEqual(['SPY', 'AAPL', 'QQQ'])
  expect(own(errors)).toEqual([])
})

test('a drag whose row or list another window takes away ends, and the next one is made', async ({
  page,
  baseURL,
  context,
  errors,
}) => {
  const api = await start(page, baseURL)
  const list = await api.makeList('Dragged', EQUITIES('SPY', 'AAPL', 'T'))
  const b = await api.makeList('B')
  const c = await api.makeList('C')
  await page.goto(`/#/watchlists?list=${list.id}`)
  const second = await windowAt(context, `/#/watchlists?list=${list.id}`)
  for (const one of [page, second]) await expect(row(one, 'T')).toBeVisible()
  const top = async (one: Locator) => (await one.boundingBox())?.y ?? 0
  const edits = sent(page)

  await dragTo(page, grip(page, 'T'), (await top(row(page, 'SPY'))) + 4)
  await expect(dropLine(page)).toHaveCount(1)
  // By the keys: Firefox gives a second window no click while the first one's button is pressed.
  await rows(second).getByRole('listbox').focus()
  await second.keyboard.press('End')
  await second.keyboard.press('Delete')
  await expect(row(page, 'T')).toHaveCount(0)
  await page.mouse.up()
  await expect(page.locator('.content.dragging')).toHaveCount(0)
  await expect(dropLine(page)).toHaveCount(0)
  expect(edits).toEqual([])
  // Esc is the field's again, and another row can be dragged.
  await nameField(page).fill('Half')
  await page.keyboard.press('Escape')
  await expect(nameField(page)).toHaveValue('Dragged')
  await dragTo(page, grip(page, 'AAPL'), (await top(row(page, 'SPY'))) + 4)
  await expect(dropLine(page)).toHaveCount(1)
  await page.mouse.up()
  await expect.poll(() => symbols(page)).toEqual(['AAPL', 'SPY'])

  // The same for a list, whose panel stays.
  const lists = page.getByTestId('lists')
  await dragTo(page, grip(page, 'C'), (await top(listed(page, list.id))) + 4)
  await expect(lists.locator('.line')).toHaveCount(1)
  await api.deleteList(c.id)
  await expect(listed(page, c.id)).toHaveCount(0)
  await page.mouse.up()
  await expect(lists.locator('.line')).toHaveCount(0)
  await dragTo(page, grip(page, 'B'), (await top(listed(page, list.id))) + 4)
  await expect(lists.locator('.line')).toHaveCount(1)
  await page.mouse.up()
  await expect.poll(async () => (await api.lists()).map(({ id }) => id)).toEqual([b.id, list.id])
  await expect(said(page)).toHaveText('')
  expect(errors).toEqual([])
})

/** Holds the answers to a page's requests of this method and path until `release`: the backend has made
 * them, and the page does not know. */
async function answering(page: Page, method: string, path: string) {
  const held: (() => Promise<void>)[] = []
  const at = (url: URL) => url.pathname === path
  await page.route(at, async (route, request) => {
    if (request.method() !== method) return route.continue()
    const response = await route.fetch()
    held.push(() => route.fulfill({ response }).catch(() => {}))
  })
  return {
    waits: () => expect.poll(() => held.length).toBe(1),
    release: async () => {
      // Before the route goes: a request that it leaves unanswered would be sent again.
      for (const one of held.splice(0)) await one()
      await page.unroute(at)
    },
  }
}

/** To the Status screen by its address: the page stays, and its screen "Watchlists" goes. */
async function leave(page: Page): Promise<void> {
  await page.goto('/#/status')
  await expect(page.getByRole('main', { name: 'Status' })).toBeVisible()
}

/** What was not made, said on another screen. */
const elsewhere = (page: Page): Locator => page.getByTestId('edit-said')

test('edits that wait when the screen is left, or another list is shown, are made beside what another window did meanwhile', async ({
  page,
  baseURL,
  errors,
}) => {
  const api = await start(page, baseURL)
  const other = await api.makeList('Other', EQUITIES('SPY'))
  for (const how of ['left', 'another list']) {
    const list = await api.makeList(`Waits, ${how}`, EQUITIES('SPY', 'AAPL', 'T', 'QQQ'))
    await page.goto(`/#/watchlists?list=${list.id}`)
    await expect(row(page, 'QQQ')).toBeVisible()
    const held = await answering(page, 'PUT', `/api/watchlists/${list.id}`)
    await remove(page, 'SPY').click()
    await held.waits()
    await remove(page, 'AAPL').click()
    await rows(page).getByRole('listbox').focus()
    await page.keyboard.press('End')
    await page.keyboard.press('Alt+ArrowUp')
    await nameField(page).fill(`Named, ${how}`)
    await page.keyboard.press('Enter')
    if (how === 'left') await leave(page)
    else {
      await listed(page, other.id).click()
      await expect(nameField(page)).toHaveValue('Other')
    }
    const { entries } = await api.watchlist(list.id)
    expect(entries.map((e) => e.symbol)).toEqual(['AAPL', 'T', 'QQQ'])
    await api.editList(list.id, { entries: [...entries, { symbol: 'IWM', kind: 'equity' }] })
    await held.release()

    await expect.poll(async () => (await api.watchlist(list.id)).name).toBe(`Named, ${how}`)
    expect((await api.watchlist(list.id)).entries.map((e) => e.symbol)).toEqual(['QQQ', 'T', 'IWM'])
    await expect(elsewhere(page)).toHaveCount(0)
  }
  await expect(said(page)).toHaveText('')
  expect(own(errors)).toEqual([])
})

test('an edit that is refused after the screen was left is said where the person is, until it is closed or the screen is shown', async ({
  page,
  baseURL,
  errors,
}) => {
  const api = await start(page, baseURL)
  const list = await api.makeList('Core', EQUITIES('SPY', 'AAPL', 'T'))
  const words =
    'In “Core”: SPY was not removed: the list was changed in another window at the same moment.'
  for (const how of ['closed', 'shown']) {
    await page.goto(`/#/watchlists?list=${list.id}`)
    await expect(row(page, 'SPY')).toBeVisible()
    const held = await holding(page, 'PUT', `/api/watchlists/${list.id}`)
    await remove(page, 'SPY').click()
    await held.waits()
    await leave(page)
    await api.editList(list.id, {
      entries: EQUITIES('SPY', 'T', ...(how === 'closed' ? ['QQQ'] : [])),
    })
    await held.release()
    await expect(elsewhere(page).getByRole('alert')).toHaveText(words)
    if (how === 'closed') {
      await elsewhere(page).getByRole('button', { name: 'Close' }).click()
      await expect(elsewhere(page)).toHaveCount(0)
    } else {
      // Its link leads to the list, whose line says it on.
      await elsewhere(page).getByRole('link').click()
      await expect(nameField(page)).toHaveValue('Core')
      expect(params(page).get('list')).toBe(list.id)
      await expect(elsewhere(page)).toHaveCount(0)
      await expect(said(page)).toHaveText(words)
    }
  }
  expect((await api.watchlist(list.id)).entries.map((e) => e.symbol)).toEqual(['SPY', 'T'])
  expect(own(errors)).toEqual([])
})

test('a new list, an order and a copy that wait when the screen is left are made or said too', async ({
  page,
  baseURL,
  errors,
}) => {
  const api = await start(page, baseURL)
  const [a, b, c, d] = [
    await api.makeList('A', EQUITIES('SPY', 'T')),
    await api.makeList('B'),
    await api.makeList('C'),
    await api.makeList('D'),
  ].map(({ id }) => id)
  const ids = async () => (await api.lists()).map(({ id }) => id)

  // An order that waits behind an edit: made on the order that another window gave meanwhile.
  await page.goto(`/#/watchlists?list=${a}`)
  await expect(row(page, 'T')).toBeVisible()
  const edit = await answering(page, 'PUT', `/api/watchlists/${a}`)
  await remove(page, 'T').click()
  await edit.waits()
  await listed(page, a).focus()
  await page.keyboard.press('Alt+ArrowDown')
  await leave(page)
  await page.request.put('/api/watchlists', {
    data: { order: [a, b, d, c] },
    headers: { origin: new URL(baseURL ?? '').origin },
  })
  expect(await ids()).toEqual([a, b, d, c])
  await edit.release()
  await expect.poll(ids).toEqual([b, a, d, c])
  await expect(elsewhere(page)).toHaveCount(0)

  // A new list whose name another window took meanwhile.
  await page.goto(`/#/watchlists?list=${a}`)
  const post = await holding(page, 'POST', '/api/watchlists')
  await newField(page).fill('Fresh')
  await page.keyboard.press('Enter')
  await post.waits()
  await leave(page)
  await api.makeList('Fresh')
  await post.release()
  await expect(elsewhere(page).getByRole('alert')).toHaveText(
    '“Fresh” was not made: a list of this name is there already.',
  )

  // A copy, and one whose dialog was closed while it ran.
  for (const how of ['left', 'closed']) {
    await page.goto(`/#/watchlists?list=${a}`)
    await expect(row(page, 'SPY')).toBeVisible()
    const copy = await holding(page, 'POST', '/api/watchlists/copy')
    const name = how === 'left' ? 'Core' : 'Empty'
    await page.getByTestId('copy').click()
    await atBroker(page, name).click()
    await copy.waits()
    await page.keyboard.press('Escape')
    await expect(copyBox(page)).toBeHidden()
    if (how === 'left') await leave(page)
    await api.makeList(name)
    await copy.release()
    const at = how === 'left' ? elsewhere(page).getByRole('alert') : said(page)
    await expect(at).toHaveText(`“${name}” was not copied: a list of this name is there already.`)
    await (how === 'left' ? elsewhere(page) : page).getByRole('button', { name: /^Close/ }).click()
    await expect(at).toHaveCount(how === 'left' ? 0 : 1)
  }
  expect(own(errors)).toEqual([])
})

test('a half-typed name goes with its list and is asked of no other one', async ({
  page,
  baseURL,
  errors,
}) => {
  const api = await start(page, baseURL)
  const first = await api.makeList('First', EQUITIES('SPY'))
  const gone = await api.makeList('Gone', EQUITIES('T'))
  await page.goto(`/#/watchlists?list=${gone.id}`)
  await expect(row(page, 'T')).toBeVisible()
  const edits = sent(page)
  await nameField(page).fill('Half a na')
  await api.deleteList(gone.id)
  await expect(nameField(page)).toHaveValue('First')
  await expect(said(page)).toHaveText('“Gone” was deleted in another window.')
  await page.waitForTimeout(300)
  await expect(said(page)).toHaveText('“Gone” was deleted in another window.')
  expect(edits).toEqual([])
  expect((await api.watchlist(first.id)).name).toBe('First')
  expect(errors).toEqual([])
})

test('a second name typed while the first is on its way is made after it, and one that is typed on stays', async ({
  page,
  baseURL,
  errors,
}) => {
  const api = await start(page, baseURL)
  const list = await api.makeList('Zero', EQUITIES('SPY'))
  await page.goto(`/#/watchlists?list=${list.id}`)
  await expect(row(page, 'SPY')).toBeVisible()
  const path = `/api/watchlists/${list.id}`
  let held = await holding(page, 'PUT', path)
  await nameField(page).fill('One')
  await page.keyboard.press('Enter')
  await held.waits()
  await nameField(page).fill('Two')
  await page.keyboard.press('Enter')
  await held.release()
  await expect.poll(async () => (await api.watchlist(list.id)).name).toBe('Two')
  await expect(nameField(page)).toHaveValue('Two')
  await expect(said(page)).toHaveText('')

  held = await holding(page, 'PUT', path)
  await nameField(page).fill('Three')
  await page.keyboard.press('Enter')
  await held.waits()
  await nameField(page).fill('Fo')
  await held.release()
  await expect(listed(page, list.id)).toContainText('Three')
  await page.waitForTimeout(300)
  await expect(nameField(page)).toHaveValue('Fo')
  await nameField(page).pressSequentially('ur')
  await page.keyboard.press('Enter')
  await expect.poll(async () => (await api.watchlist(list.id)).name).toBe('Four')
  await expect(said(page)).toHaveText('')

  // One that another window gave is still not overwritten unseen.
  await nameField(page).fill('Mine')
  await api.editList(list.id, { name: 'Theirs' })
  await expect(listed(page, list.id)).toContainText('Theirs')
  await page.keyboard.press('Enter')
  await expect(said(page)).toHaveText(
    'The name “Mine” was not taken: the list was named “Theirs” in another window.',
  )
  expect(errors).toEqual([])
})

test('what this window did itself is not said to be another window’s', async ({
  page,
  baseURL,
  errors,
}) => {
  const api = await start(page, baseURL)
  const list = await api.makeList('Own', EQUITIES('SPY', 'AAPL', 'T'))
  await api.makeList('Next')
  await page.goto(`/#/watchlists?list=${list.id}`)
  await expect(row(page, 'T')).toBeVisible()
  const path = `/api/watchlists/${list.id}`
  const top = async (symbol: string) => (await row(page, symbol).boundingBox())?.y ?? 0

  // T is dragged while its own removal is on its way.
  const put = await holding(page, 'PUT', path)
  await remove(page, 'T').click()
  await put.waits()
  await dragTo(page, grip(page, 'T'), (await top('SPY')) + 4)
  await page.mouse.up()
  await put.release()
  await expect(said(page)).toHaveText('T was not moved: it is not in the list any more.')
  expect(await symbols(page)).toEqual(['SPY', 'AAPL'])

  // An entry is removed from a list whose deletion is on its way: the list is gone, as was asked.
  const deletion = await holding(page, 'DELETE', path)
  await discard(page, 'Delete “Own” (2)')
  await deletion.waits()
  await remove(page, 'SPY').click()
  await deletion.release()
  await expect(nameField(page)).toHaveValue('Next')
  await page.waitForTimeout(300)
  await expect(said(page)).toHaveText('')
  expect(own(errors)).toEqual([])
})

for (const size of [
  { width: 1440, height: 900 },
  { width: 1024, height: 600 },
  { width: 800, height: 560 },
]) {
  test(`the refusal of a new list leaves the button of the copy free at ${size.width} by ${size.height}`, async ({
    page,
    baseURL,
    errors,
  }) => {
    await page.setViewportSize(size)
    const api = await start(page, baseURL)
    await api.makeList('Core')
    await page.goto('/#/watchlists')
    await expect(nameField(page)).toHaveValue('Core')
    await newField(page).fill('Core')
    await page.keyboard.press('Enter')
    await expect(page.getByTestId('new-said')).toBeVisible()
    const words = await page.getByTestId('new-said').boundingBox()
    const button = await page.getByTestId('copy').boundingBox()
    if (words === null || button === null) throw new Error('not drawn')
    expect(words.y).toBeGreaterThanOrEqual(button.y + button.height)
    expect(words.y - button.y - button.height).toBeLessThan(16)
    expect(words.y + words.height).toBeLessThanOrEqual(size.height)
    // One click opens the copy.
    await page.getByTestId('copy').click()
    await expect(atBroker(page, 'Core')).toBeVisible()
    expect(own(errors)).toEqual([])
  })
}

test('two lists of one name at the broker, and a match that comes twice, break nothing', async ({
  page,
  baseURL,
  errors,
}) => {
  // Made-up answers: the fake broker has no doubles, and the backend takes those of the matches out.
  const api = await start(page, baseURL)
  await api.makeList('Mine')
  await page.goto('/#/watchlists')
  await page.route('**/api/broker-watchlists', async (route) => {
    const response = await route.fetch()
    const answer = (await response.json()) as { lists: { name: string }[] }
    const core = answer.lists.find((one) => one.name === 'Core')
    await route.fulfill({ response, json: { ...answer, lists: [...answer.lists, core] } })
  })
  await page.getByTestId('copy').click()
  await expect(atBroker(page, 'Core')).toHaveCount(2)
  await expect(atBroker(page, 'Core').first()).toBeEnabled()
  await expect(atBroker(page, 'Core').last()).toBeDisabled()
  await expect(atBroker(page, 'Core').last()).toContainText(
    'same name: only the first can be copied',
  )
  await atBroker(page, 'Core').first().click()
  await expect(nameField(page)).toHaveValue('Core')

  await page.route(BROKER, async (route) => {
    const response = await route.fetch()
    const answer = (await response.json()) as { broker: unknown[] }
    await route.fulfill({
      response,
      json: { ...answer, broker: [...answer.broker, answer.broker[0]] },
    })
  })
  await adding(page).fill('spot')
  await expect(match(page, 'SPOT')).toHaveCount(2)
  await expect(page.getByTestId('broker-said')).toBeHidden()
  await match(page, 'SPOT').last().click()
  await expect.poll(async () => (await symbols(page)).at(-1)).toBe('SPOT')
  expect(errors).toEqual([])
})

test('the page asks for no 101st entry and no 51st list, and says what the backend would', async ({
  page,
  baseURL,
  errors,
}) => {
  test.setTimeout(60_000)
  const api = await start(page, baseURL)
  const long = await api.copyList('Long list')
  for (let n = 2; n <= 50; n++) await api.makeList(`List ${n}`)
  await page.goto(`/#/watchlists?list=${long}`)
  await expect(row(page, 'SPY')).toBeVisible()
  await expect(page.getByTestId('lists').locator('[data-list]')).toHaveCount(50)
  const edits = sent(page)
  await adding(page).fill('brk')
  await match(page, 'BRK/B').click()
  await expect(said(page)).toHaveText('BRK/B was not added: a list has at most 100 entries.')
  await newField(page).fill('One more')
  await page.keyboard.press('Enter')
  await expect(page.getByTestId('new-said')).toHaveText(
    '“One more” was not made: there are at most 50 lists.',
  )
  await page.keyboard.press('Escape')
  await page.getByTestId('copy').click()
  await atBroker(page, 'Core').click()
  await expect(page.getByTestId('copy-said')).toHaveText(
    '“Core” was not copied: there are at most 50 lists.',
  )
  expect(edits).toEqual([])
  // One that replaces is no list more.
  await atBroker(page, 'Long list').click()
  await copyBox(page).getByRole('button', { name: 'Replace its entries' }).click()
  await expect(copyBox(page)).toBeHidden()
  await expect(said(page)).toHaveText('“Long list” was copied: 100 of its 120 entries.')
  expect(await api.lists()).toHaveLength(50)
  expect(own(errors)).toEqual([])
})

test('a copy that left entries out names them in its dialog, and the new list is shown', async ({
  page,
  baseURL,
  errors,
}) => {
  // A made-up answer: the fake broker's lists have no entry that is none here.
  const api = await start(page, baseURL)
  await api.makeList('Mine')
  await page.goto('/#/watchlists')
  await expect(nameField(page)).toHaveValue('Mine')
  await page.route('**/api/watchlists/copy', async (route) => {
    const response = await route.fetch()
    const answer = (await response.json()) as { listed: number }
    await route.fulfill({
      response,
      json: { ...answer, listed: answer.listed + 2, left_out: ['A,B', 'BAD\uFFFDNAME'] },
    })
  })
  await page.getByTestId('copy').click()
  await atBroker(page, 'Core').click()
  const left = copyBox(page).getByTestId('copy-left-out')
  await expect(left).toContainText('“Core” was copied: 5 of its 7 entries.')
  await expect(left.getByRole('listitem')).toHaveText(['A,B', 'BAD\uFFFDNAME'])
  await expect(nameField(page)).toHaveValue('Core')
  await expect(row(page, 'AAPL')).toBeVisible()
  // Said once: not in the line too.
  await expect(said(page)).toHaveText('')
  const close = copyBox(page).getByRole('button', { name: 'Close' })
  await expect(close).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(copyBox(page)).toBeHidden()
  // The next opening starts afresh.
  await page.getByTestId('copy').click()
  await expect(atBroker(page, 'Core')).toBeVisible()
  await expect(left).toHaveCount(0)
  expect(errors).toEqual([])
})

test('what the broker’s search does not take is said once, as what it is', async ({
  page,
  baseURL,
  errors,
}) => {
  const api = await start(page, baseURL)
  await api.makeList('Mine')
  await page.goto('/#/watchlists')
  await adding(page).fill('s&p')
  await expect(page.getByTestId('broker-said')).toHaveText(
    "The broker's search takes no such text: it was not asked.",
  )
  expect(errors).toEqual([])
})

test('a row whose instrument is still read says so in place of its prices, and why it has no rank', async ({
  page,
  baseURL,
  errors,
}) => {
  const api = await start(page, baseURL)
  // Symbols that the broker does not know, new ones each time: they are asked one after the other.
  const at = Date.now().toString(36).slice(-4).toUpperCase()
  const unknown = Array.from({ length: 12 }, (_, i) => `Z${at}${i}`)
  const list = await api.makeList('Unread', EQUITIES('SPY', ...unknown))
  await page.goto(`/#/watchlists?list=${list.id}`)
  const last = row(page, unknown[11])
  await expect(last.locator('[data-col="waits"]')).toHaveText('no quote yet')
  await expect(last.locator('[data-col="waits"]')).toBeVisible()
  await expect(last.locator('[data-col="rank"]')).toHaveText('—')
  await expect(last.locator('[data-col="rank"]')).toHaveAttribute(
    'title',
    `The broker has no metrics of ${unknown[11]}`,
  )
  await expect(last).toHaveAccessibleName(
    `${unknown[11]}: no quote yet, the broker has no metrics of it`,
  )
  // Read, it says that the broker does not know it.
  await expect(last.locator('[data-col="said"]')).toHaveText(
    'the broker does not know this symbol',
    { timeout: 20_000 },
  )
  await expect(row(page, 'SPY')).toHaveAttribute('data-state', 'live')
  await expect(row(page, 'SPY').locator('[data-col="waits"]')).toHaveCount(0)
  expect(errors).toEqual([])
})

test('a row without a rank says why: not read yet, none, or not stated', async ({
  page,
  baseURL,
  errors,
}) => {
  // Made up on the wire: the fake broker states a rank for every symbol that it knows.
  const api = await start(page, baseURL)
  const list = await api.makeList('Reasons', EQUITIES('SPY', 'AAPL', 'T'))
  const reasons = ['unread', 'none', 'unstated']
  await listTopics(page, (message) => {
    const metrics = message.quotes?.metrics
    if (metrics === undefined) return
    metrics.brokerIvRank = ['NaN', 'NaN', 'NaN']
    metrics.brokerIvRankAtUs = ['NaN', 'NaN', 'NaN']
    metrics.earnings = ['', '', '']
    metrics.earningsTime = ['', '', '']
    metrics.missing = reasons
  })
  await page.goto('about:blank')
  await page.goto(`/?wire=json#/watchlists?list=${list.id}`)
  await expect(row(page, 'T')).toHaveAttribute('data-state', 'live')
  const none = 'No earnings date stated ahead'
  for (const [symbol, shown, rank, earnings] of [
    ['SPY', '…', "The broker's metrics of SPY were not read yet", null],
    ['AAPL', '—', 'The broker has no metrics of AAPL', null],
    ['T', '—', 'The broker states no IV rank for T', none],
  ] as const) {
    const cells = row(page, symbol)
    await expect(cells.locator('[data-col="rank"]')).toHaveText(shown)
    await expect(cells.locator('[data-col="rank"]')).toHaveAttribute('title', rank)
    await expect(cells.locator('[data-col="earnings"]')).toHaveText(shown)
    await expect(cells.locator('[data-col="earnings"]')).toHaveAttribute('title', earnings ?? rank)
  }
  await expect(row(page, 'SPY')).toHaveAccessibleName(
    /, the broker's metrics of it were not read yet$/,
  )
  await expect(row(page, 'T')).toHaveAccessibleName(
    /, no IV rank of the broker's, no earnings date$/,
  )
  expect(errors).toEqual([])
})

test('a price that its column cuts has its whole figure as title', async ({
  page,
  baseURL,
  control,
  errors,
}) => {
  const api = await start(page, baseURL)
  const list = await api.makeList('Dear', EQUITIES('SPY', 'AAPL'))
  await page.goto(`/#/watchlists?list=${list.id}`)
  await expect(row(page, 'AAPL')).toHaveAttribute('data-state', 'live')
  await control.quote('SPY', 712345.67, 712346.01)
  try {
    for (const [column, figure] of [
      ['bid', '712,345.67'],
      ['ask', '712,346.01'],
    ]) {
      const cell = row(page, 'SPY').locator(`[data-col="${column}"]`)
      await expect(cell).toHaveText(figure)
      expect(await cell.evaluate((el) => el.scrollWidth > el.clientWidth)).toBe(true)
      await expect(cell).toHaveAttribute('title', figure)
    }
    // One that is not cut has none, up to the longest that fits, and none that is cut goes without.
    for (const [bid, figure, cut] of [
      [150.25, '150.25', false],
      [9999.99, '9,999.99', false],
      [10000.25, '10,000.25', true],
    ] as const) {
      await control.quote('AAPL', bid, bid)
      for (const column of ['bid', 'ask']) {
        const cell = row(page, 'AAPL').locator(`[data-col="${column}"]`)
        await expect(cell).toHaveText(figure)
        expect(await cell.evaluate((el) => el.scrollWidth > el.clientWidth)).toBe(cut)
        if (cut) await expect(cell).toHaveAttribute('title', figure)
        else await expect(cell).not.toHaveAttribute('title')
      }
    }
  } finally {
    for (const symbol of ['SPY', 'AAPL']) await control.release(symbol)
  }
  expect(errors).toEqual([])
})

// The owner's look of 2026-12-24.

test('a half-typed name is dropped by the browser’s way back; Enter, or a click elsewhere, sends it', async ({
  page,
  baseURL,
  errors,
}) => {
  const api = await start(page, baseURL)
  const list = await api.makeList('Before', EQUITIES('SPY'))
  const other = await api.makeList('Other')
  const name = async () => (await api.watchlist(list.id)).name
  await page.goto(`/#/watchlists?list=${list.id}`)
  await expect(nameField(page)).toHaveValue('Before')
  const edits = sent(page)
  await nameField(page).fill('Half typed')
  await page.goBack()
  await expect(page.getByRole('main', { name: 'Status' })).toBeVisible()
  await page.waitForTimeout(500)
  expect(edits).toEqual([])
  expect(await name()).toBe('Before')
  await expect(elsewhere(page)).toHaveCount(0)
  await page.goForward()
  await expect(nameField(page)).toHaveValue('Before')

  // Sent by Enter it is made, also where the way back comes at once.
  await nameField(page).fill('By Enter')
  await page.keyboard.press('Enter')
  await page.goBack()
  await expect.poll(name).toBe('By Enter')
  await page.goForward()
  await expect(nameField(page)).toHaveValue('By Enter')
  await nameField(page).fill('By a click')
  await listed(page, other.id).click()
  await expect.poll(name).toBe('By a click')
  await listed(page, list.id).click()
  await nameField(page).fill('By the menu')
  await page.getByTestId('screens').click()
  await expect.poll(name).toBe('By the menu')
  expect(errors).toEqual([])
})

test('a click on the place of the link moves it there, as a click on the row does, and stays on the screen', async ({
  page,
  baseURL,
  context,
  errors,
}) => {
  const api = await start(page, baseURL)
  await api.follow({ symbol: 'SPX' })
  const list = await api.makeList('Links', [
    ...EQUITIES('SPY', 'AAPL', 'BRK/B', 'T'),
    { symbol: '/ES', kind: 'future' },
  ])
  await page.goto(`/#/watchlists?list=${list.id}`)
  const bench = await windowAt(context, '/#/workbench?symbol=SPX')
  await shows(bench, 'SPX')
  const chosen: unknown[] = []
  page.on('request', (request) => {
    if (request.method() === 'PUT' && request.url().endsWith('/api/selection')) {
      chosen.push(request.postDataJSON())
    }
  })
  await mark(page, 'AAPL').click()
  await shows(bench, 'AAPL')
  await expect(mark(page, 'AAPL')).toContainText('shown by the windows that follow')
  await expect(row(page, 'AAPL')).toHaveAttribute('aria-selected', 'true')
  await expect(mark(page, 'AAPL')).toHaveAccessibleName('AAPL shown by the windows that follow')
  await expect(mark(page, 'SPY')).toHaveAccessibleName('Show SPY in the windows that follow')
  // The keys go on from that row.
  await page.keyboard.press('ArrowUp')
  await expect(row(page, 'SPY')).toHaveAttribute('aria-selected', 'true')
  // Two clicks are one choice and no way to the workbench. Where the link stands the symbol is asked
  // all the same, once: the backend then drops what it kept as "not found" of it (decision 3 of the
  // review of 2026-12-23; until WP-1.8R, session 3, nothing was asked there).
  await mark(page, 'T').dblclick()
  await shows(bench, 'T')
  await mark(page, 'T').click()
  await page.waitForTimeout(400)
  await expect(page.getByRole('main', { name: 'Watchlists' })).toBeVisible()
  expect(chosen).toEqual([{ symbol: 'AAPL' }, { symbol: 'T' }, { symbol: 'T' }])
  // A symbol that is not opened is said at its row, and the link stays.
  await mark(page, 'BRK/B').click()
  await expect(page.getByTestId('row-said')).toHaveText(
    'BRK/B was not opened: the broker knows no stock, ETF or index of this symbol.',
  )
  await expect(mark(page, 'T')).toContainText('shown by the windows that follow')
  await page.keyboard.press('Escape')
  // What is not quoted has no such place.
  await expect(
    rows(page)
      .locator('[data-tools="/ES"]')
      .getByRole('button', { name: /windows that follow/ }),
  ).toHaveCount(0)
  expect(own(errors)).toEqual([])
})

test('the row under the pointer is told from the marked one, here and in the pop-up', async ({
  page,
  baseURL,
  errors,
}) => {
  const api = await start(page, baseURL)
  await api.follow({ symbol: 'SPX' })
  const list = await api.makeList('Tints', EQUITIES('SPY', 'AAPL', 'T'))
  const other = await api.makeList('Other')
  const tint = (one: Locator) => one.evaluate((el) => getComputedStyle(el).backgroundColor)
  const none = 'rgba(0, 0, 0, 0)'
  /** One row is marked; another one under the pointer has a tint of its own, and the marked one keeps its. */
  const told = async (marked: Locator, pointed: Locator) => {
    const before = await tint(marked)
    expect(before).not.toBe(none)
    await pointed.hover()
    await expect.poll(() => tint(pointed)).not.toBe(none)
    expect(await tint(pointed)).not.toBe(before)
    await marked.hover()
    await expect.poll(() => tint(pointed)).toBe(none)
    expect(await tint(marked)).toBe(before)
  }
  await page.goto(`/#/watchlists?list=${list.id}`)
  await expect(row(page, 'T')).toHaveAttribute('data-state', 'live')
  await row(page, 'SPY').click()
  await expect(mark(page, 'SPY')).toContainText('shown')
  await told(row(page, 'SPY'), row(page, 'T'))
  await told(listed(page, list.id), listed(page, other.id))
  await adding(page).fill('sp')
  await expect(addPopup(page).getByRole('group', { name: 'Broker' })).toBeVisible()
  await page.keyboard.press('ArrowDown')
  const matches = addPopup(page).locator('[role="option"]')
  await told(
    addPopup(page).locator('[role="option"][aria-selected="true"]'),
    matches.and(page.locator('[aria-selected="false"]')).last(),
  )

  await page.goto('/#/workbench?symbol=SPY')
  await shows(page, 'SPY')
  await box(page).click()
  await expect(popupRow(page, 'T')).toHaveAttribute('data-state', 'live')
  await page.keyboard.press('ArrowDown')
  await expect(popupRow(page, 'SPY')).toHaveAttribute('aria-selected', 'true')
  await told(popupRow(page, 'SPY'), popupRow(page, 'T'))
  expect(errors).toEqual([])
})
