import { type APIResponse, test as base, expect, type Page, type Request } from '@playwright/test'
import {
  type OutsideEdit,
  type PayoffQuestion,
  racing,
  ticketOf,
  ticketOfJson,
  type Told,
} from './race.ts'

// What the tests of the app share: the password, a login through the screen, the errors of a
// page, the test control of this engine's backend (backend/tools/e2e_backend.py), and the routes
// of the tickets asked from outside the page.

export const PASSWORD = 'e2e-password-of-the-browser-suite'

/** The control of the backend of this test's engine: on the port after the backend's. */
export class Control {
  private readonly url: string

  constructor(baseURL: string) {
    const backend = new URL(baseURL)
    this.url = `http://${backend.hostname}:${Number(backend.port) + 1}`
  }

  private async send(method: string, path: string): Promise<void> {
    const answer = await fetch(`${this.url}${path}`, { method })
    if (answer.status >= 300) throw new Error(`control ${method} ${path}: ${answer.status}`)
  }

  /** The backend stops (a browser gets the close 1012), stays away, and starts again. */
  restart(downS: number): Promise<void> {
    return this.send('POST', `/restart?down=${downS}`)
  }

  /** The fake broker's next tick sends this bid and ask. */
  quote(symbol: string, bid: number, ask: number): Promise<void> {
    return this.send('POST', `/quote?symbol=${symbol}&bid=${bid}&ask=${ask}`)
  }

  release(symbol: string): Promise<void> {
    return this.send('DELETE', `/quote?symbol=${symbol}`)
  }

  /** The backend's wall clock is that much later from now on: its sessions age by it. The
   * market's time of data stays. */
  age(hours: number): Promise<void> {
    return this.send('POST', `/age?hours=${hours}`)
  }

  /** The fake broker closes its stream sessions, and accepts none for `downS` seconds: the
   * stream is away for that long at least (its next attempt comes after it). */
  dropStream(downS = 0): Promise<void> {
    return this.send('POST', downS > 0 ? `/drop-stream?down=${downS}` : '/drop-stream')
  }

  /** The quote of a symbol is not sent from now on, also not after a reconnect of the stream:
   * what the backend holds of it is confirmed by no session after a drop. `symbol`: the stream's
   * name, `.SPXW261231C6000` for a contract. */
  noQuote(symbol: string): Promise<void> {
    return this.send('POST', `/no-quote?symbol=${symbol}`)
  }

  quoteAgain(symbol: string): Promise<void> {
    return this.send('DELETE', `/no-quote?symbol=${symbol}`)
  }

  /** The summary of a contract states this open interest from now on. `symbol`: the stream's
   * name of the contract, `.SPXW261231C6000`. */
  interest(symbol: string, value: number): Promise<void> {
    return this.send('POST', `/interest?symbol=${symbol}&value=${value}`)
  }

  /** The trade of a contract states this volume of the day from now on. */
  volume(symbol: string, value: number): Promise<void> {
    return this.send('POST', `/volume?symbol=${symbol}&value=${value}`)
  }

  /** Every option's summary states this day from now on, and its open interest stays the fake's
   * own: a summary whose day has turned and whose figure has not, as the live feed's are in the
   * night. `null`: the fake's day again. */
  summaryDay(day: string | null): Promise<void> {
    return day === null
      ? this.send('DELETE', '/summary-day')
      : this.send('POST', `/summary-day?day=${day}`)
  }

  /** The fake broker answers its next `n` REST requests with 503: it cannot be asked. The client
   * tries a read five times. What the backend holds of the day is not asked again. (Not the
   * control's `rest-throttle` with a long time: every later request of the backend waits for it.)
   * `status` 404: it knows nothing of what is asked, and the backend keeps that for the day.
   * With a `path` (`/option-chains/T/nested`): the next `n` requests of that path, and no other. */
  restFail(n: number, status = 503, path?: string): Promise<void> {
    const aim = path === undefined ? '' : `&path=${encodeURIComponent(path)}`
    return this.send('POST', `/rest-fail?n=${n}&status=${status}${aim}`)
  }

  /** No request fails any more. */
  restMend(): Promise<void> {
    return this.send('DELETE', '/rest-fail')
  }
}

/** The stream's name of an option of the fake broker: `.SPXW261231C6000`. `key` is the key of
 * its expiration, `SPXW:2026-12-31`. */
export function streamSymbol(key: string, right: 'C' | 'P', strike: number): string {
  const [root, date] = key.split(':')
  return `.${root}${date.slice(2).replaceAll('-', '')}${right}${strike}`
}

/** The edits that a page's test made of a ticket from outside it (`Api`). */
const edits = new WeakMap<Page, OutsideEdit[]>()

/** The order of the events as the test sees them (`race.ts`). */
let events = 0
const next = () => ++events

/** The payoff panel's own questions (WP-1.7): `grid` and `below` of a ticket. */
const PAYOFF_ROUTE = /\/api\/tickets\/[^/]+\/(grid|below)$/

/** The browser's report of a refusal of a question of the payoff panel that raced an edit from outside
 * (`race.ts`). The page drops such a refusal once its topic tells the new revision, and asks again;
 * the browser has written it to the console all the same (Chromium and WebKit; Firefox writes
 * nothing). Only 404, 422 and 503, and each question once. */
function raced(
  page: Page,
  questions: PayoffQuestion[],
  told: readonly Told[],
  text: string,
  url: string,
): boolean {
  const status = Number(/status of (404|422|503)\b/.exec(text)?.[1])
  if (Number.isNaN(status)) return false
  const question = questions.find(
    (q) =>
      !q.reported &&
      q.url === url &&
      (q.status === null || q.status === status) &&
      racing(q, edits.get(page) ?? [], told),
  )
  if (question === undefined) return false
  question.reported = true
  return true
}

export const test = base.extend<{ control: Control; errors: string[] }>({
  control: async ({ baseURL }, use) => {
    await use(new Control(baseURL ?? ''))
  },
  // The page's own errors. A browser reports an answer of 401 to a request as an error of the
  // console; the app asks for its session that way on purpose, so those are left out. So is the
  // race of the payoff's questions with an edit from outside (`raced`).
  errors: async ({ page }, use) => {
    const errors: string[] = []
    const asked = new Map<Request, PayoffQuestion>()
    const told: Told[] = []
    page.on('websocket', (socket) =>
      socket.on('framereceived', ({ payload }) => {
        const ticket = typeof payload === 'string' ? ticketOfJson(payload) : ticketOf(payload)
        if (ticket !== null) told.push({ ...ticket, at: next() })
      }),
    )
    page.on('request', (request) => {
      const url = request.url()
      if (!PAYOFF_ROUTE.test(new URL(url).pathname)) return
      asked.set(request, { url, sent: next(), at: Infinity, status: null, reported: false })
    })
    page.on('response', (response) => {
      const question = asked.get(response.request())
      if (question === undefined) return
      question.at = next()
      question.status = response.status()
    })
    page.on('pageerror', (e) => errors.push(e.message))
    page.on('console', (m) => {
      if (m.type() !== 'error' || /401|Unauthorized/.test(m.text())) return
      if (raced(page, [...asked.values()], told, m.text(), m.location().url)) return
      errors.push(m.text())
    })
    await use(errors)
  },
})

export { expect }

/** Logs in through the login screen, at `address`, and waits for the screen of that address to
 * show: `screen` is its title. */
export async function logIn(page: Page, address = '/', screen = 'Status'): Promise<void> {
  await page.goto(address)
  await page.getByLabel('Password').fill(PASSWORD)
  await page.getByRole('button', { name: 'Log in' }).click()
  await expect(page.getByRole('main', { name: screen })).toBeVisible()
}

/** The page is hidden, or shown again, as a browser says it of a tab that is not in front
 * (`visibilitychange`). The suite's backend ends what a hidden page shows after 2 s. */
export function hide(page: Page, hidden: boolean): Promise<void> {
  return page.evaluate((hidden) => {
    Object.defineProperty(document, 'hidden', { configurable: true, get: () => hidden })
    document.dispatchEvent(new Event('visibilitychange'))
  }, hidden)
}

/** A subscription as the page asks for it on the JSON wire: its number and its topic. */
export interface AskedTopic {
  id: number
  watchlists?: unknown
  quotes?: { list?: string }
  selection?: unknown
  chain?: { underlying?: string }
  ticket?: { id?: string }
}

/** Stands between the page and the backend, on the JSON wire, and holds what some topics tell between
 * `hold` and `release`: a topic that is open and silent, or slower than the answers of the routes (the
 * review of 2026-12-23). `which` says of a subscription whether its topic is one of them. To be called
 * before the page is opened at an address with `?wire=json`; what comes in another form goes through
 * as it is. `change` can make another message of one of these topics, for what the fake broker does
 * not say. `hold` may be called before the page is opened: the topic then tells nothing from the start.
 * `release(true)` gives the newest of what was held alone, as a backend does that was slow to tell. */
export async function heldTopics<Message = unknown>(
  page: Page,
  which: (asked: AskedTopic) => boolean,
  change?: (message: Message) => void,
): Promise<{ hold(): void; release(newest?: boolean): void }> {
  interface Said {
    id?: number
    subscribe?: AskedTopic
  }
  const read = (data: string | Buffer): Said | null => {
    try {
      return JSON.parse(String(data)) as Said
    } catch {
      return null
    }
  }
  const ids = new Set<number>()
  const held: string[] = []
  let holding = false
  let deliver: (data: string) => void = () => undefined
  await page.routeWebSocket(/\/api\/ws$/, (ws) => {
    const server = ws.connectToServer()
    ids.clear()
    // What an older connection held is of no subscription of this one.
    held.length = 0
    deliver = (data) => ws.send(data)
    ws.onMessage((data) => {
      const asked = read(data)?.subscribe
      if (asked && which(asked)) ids.add(asked.id)
      server.send(data)
    })
    server.onMessage((data) => {
      const message = read(data)
      if (message?.id === undefined || !ids.has(message.id)) {
        ws.send(data)
        return
      }
      change?.(message as Message)
      const told = change ? JSON.stringify(message) : String(data)
      if (holding) held.push(told)
      else ws.send(told)
    })
  })
  return {
    hold: () => {
      holding = true
    },
    release: (newest = false) => {
      holding = false
      for (const data of held.splice(0).slice(newest ? -1 : 0)) deliver(data)
    },
  }
}

/** `heldTopics` for the topics of the lists: `watchlists`, and `quotes` of a list. */
export function listTopics(
  page: Page,
  change?: (message: { quotes?: { metrics?: Record<string, unknown[]> } }) => void,
): Promise<{ hold(): void; release(): void }> {
  return heldTopics(
    page,
    (asked) => asked.watchlists !== undefined || Boolean(asked.quotes?.list),
    change,
  )
}

export interface Leg {
  quantity: number
  expiration?: string
  strike?: number
  right?: 'call' | 'put'
  held: boolean
  cost?: number | null
  /** Left out of the evaluation (WP-1.6Z); a request may leave it away. */
  out?: boolean
}

export interface Ticket {
  id: string
  underlying: string
  revision: number
  body: { legs: Leg[]; basis: string; name: string | null; limit: number | null }
}

export interface SavedCopy {
  id: string
  name: string
  body: Ticket['body']
}

/** What the windows share (API-07). */
export interface Selection {
  symbol: string | null
  ticket: string | null
}

/** An entry of an own watchlist, and the list, as the routes have them. */
export interface ListEntry {
  symbol: string
  kind: string
  collect_open_interest?: boolean | null
}

export interface Watchlist {
  id: string
  name: string
  revision: number
  entries: ListEntry[]
}

/** The symbols whose tickets the tests make. */
const SYMBOLS = ['SPX', 'SPY', 'AAPL', 'T', 'MADEUP']

/** The routes of the tickets, asked from outside the page with the page's session: after the
 * login. */
export class Api {
  private readonly page: Page
  private readonly origin: string

  constructor(page: Page, baseURL: string) {
    this.page = page
    this.origin = new URL(baseURL).origin
  }

  private async ok(answer: APIResponse): Promise<APIResponse> {
    if (!answer.ok()) throw new Error(`${answer.url()}: ${answer.status()} ${await answer.text()}`)
    return answer
  }

  private get headers(): Record<string, string> {
    return { origin: this.origin }
  }

  /** An edit of a ticket from outside the page: the page learns of it by its topic (`raced`).
   * `revision` reads the one it made from its answer; a deletion makes none. */
  private async edited(
    ticket: string,
    request: () => Promise<APIResponse>,
    revision: (answer: APIResponse) => Promise<number | null> = () => Promise.resolve(null),
  ): Promise<APIResponse> {
    const edit: OutsideEdit = { ticket, began: next(), answered: Infinity, revision: null }
    edits.set(this.page, [...(edits.get(this.page) ?? []), edit])
    try {
      const answer = await request()
      edit.revision = answer.ok() ? await revision(answer) : null
      return answer
    } finally {
      edit.answered = next()
    }
  }

  /** Select a ticket, and its symbol with it; `null`: nothing is selected, and no symbol shared. */
  select(ticket: string | null): Promise<void> {
    return this.follow({ ticket })
  }

  /** Set what the windows follow: a symbol or a ticket. */
  async follow({ symbol = null, ticket = null }: Partial<Selection>): Promise<void> {
    await this.ok(
      await this.page.request.put('/api/selection', {
        data: { symbol, ticket },
        headers: this.headers,
      }),
    )
  }

  async selection(): Promise<Selection> {
    const answer = await this.ok(await this.page.request.get('/api/selection'))
    return (await answer.json()) as Selection
  }

  async selected(): Promise<string | null> {
    return (await this.selection()).ticket
  }

  async ticket(id: string): Promise<Ticket> {
    return (await (
      await this.ok(await this.page.request.get(`/api/tickets/${id}`))
    ).json()) as Ticket
  }

  /** The working ticket of the selection. `not`: the selection as it was before the click that
   * makes a ticket; the page marks the leg when the ticket is made and selects it then, so the
   * selection is waited for. */
  async working(not?: string | null): Promise<Ticket> {
    if (not !== undefined) await expect.poll(() => this.selected()).not.toBe(not)
    const id = await this.selected()
    if (id === null) throw new Error('no ticket is selected')
    return this.ticket(id)
  }

  async replace(ticket: Ticket, legs: Leg[]): Promise<Ticket> {
    const answer = await this.edited(
      ticket.id,
      () =>
        this.page.request.put(`/api/tickets/${ticket.id}`, {
          data: { revision: ticket.revision, body: { ...ticket.body, legs } },
          headers: this.headers,
        }),
      async (answer) => ((await answer.json()) as Ticket).revision,
    )
    return (await (await this.ok(answer)).json()) as Ticket
  }

  async create(
    underlying: string,
    legs: Leg[],
    body: Partial<Ticket['body']> = {},
  ): Promise<Ticket> {
    const answer = await this.page.request.post('/api/tickets', {
      data: { underlying, body: { legs, basis: 'cost', ...body } },
      headers: this.headers,
    })
    return (await (await this.ok(answer)).json()) as Ticket
  }

  async delete(id: string): Promise<void> {
    await this.ok(
      await this.edited(id, () =>
        this.page.request.delete(`/api/tickets/${id}`, { headers: this.headers }),
      ),
    )
  }

  /** Keep a working ticket among the saved tickets: the saved copy. */
  async save(id: string): Promise<SavedCopy> {
    const answer = await this.page.request.post(`/api/tickets/${id}/save`, {
      headers: this.headers,
    })
    return (await (await this.ok(answer)).json()) as SavedCopy
  }

  /** The working tickets of an underlying, the one changed last first. */
  async list(underlying: string): Promise<Ticket[]> {
    const answer = await this.ok(
      await this.page.request.get(`/api/tickets?underlying=${underlying}`),
    )
    return ((await answer.json()) as { tickets: Ticket[] }).tickets
  }

  /** The saved tickets of an underlying. */
  async saved(underlying: string): Promise<SavedCopy[]> {
    const answer = await this.ok(
      await this.page.request.get(`/api/saved-tickets?underlying=${underlying}`),
    )
    return ((await answer.json()) as { saved: SavedCopy[] }).saved
  }

  // ---------------------------------------------------------------- the lists (WP-1.8, part 4)

  /** Copy a list of the fake broker's ("Core", "Odd lots", "Empty", "Long list") into an own one of
   * the same name; its id. */
  async copyList(name: string): Promise<string> {
    const answer = await this.page.request.post('/api/watchlists/copy', {
      data: { name },
      headers: this.headers,
    })
    return ((await (await this.ok(answer)).json()) as { watchlist: { id: string } }).watchlist.id
  }

  /** A new own list, made from outside the page (WP-1.8, part 5). */
  async makeList(name: string, entries: ListEntry[] = []): Promise<Watchlist> {
    const answer = await this.page.request.post('/api/watchlists', {
      data: { name, entries },
      headers: this.headers,
    })
    return (await (await this.ok(answer)).json()) as Watchlist
  }

  /** An own list with its entries and their marks. */
  async watchlist(id: string): Promise<Watchlist> {
    const answer = await this.ok(await this.page.request.get(`/api/watchlists/${id}`))
    return (await answer.json()) as Watchlist
  }

  /** An edit of a list from outside the page, from its newest revision. */
  async editList(id: string, change: Partial<Pick<Watchlist, 'name' | 'entries'>>) {
    const { revision, name, entries } = await this.watchlist(id)
    const answer = await this.page.request.put(`/api/watchlists/${id}`, {
      data: { revision, name, entries, ...change },
      headers: this.headers,
    })
    return (await (await this.ok(answer)).json()) as Watchlist
  }

  async deleteList(id: string): Promise<void> {
    await this.ok(
      await this.page.request.delete(`/api/watchlists/${id}`, { headers: this.headers }),
    )
  }

  /** The own lists, in their order. */
  async lists(): Promise<{ id: string; name: string; count: number }[]> {
    const answer = await this.ok(await this.page.request.get('/api/watchlists'))
    return ((await answer.json()) as { lists: { id: string; name: string; count: number }[] }).lists
  }

  /** No own list is left. */
  async clearLists(): Promise<void> {
    for (const { id } of await this.lists()) await this.deleteList(id)
  }

  /** The pairs that the subscriptions of the topic `quotes` want now, from the health route
   * (SUB-07): a list that is shown, or the Status screen's quote list. */
  async quotePairs(): Promise<number> {
    const answer = await this.ok(await this.page.request.get('/api/health'))
    const { subscriptions } = (await answer.json()) as {
      subscriptions: { consumers: { name: string; wanted: number }[] }
    }
    return subscriptions.consumers
      .filter(({ name }) => name.startsWith('quotes:'))
      .reduce((sum, { wanted }) => sum + wanted, 0)
  }

  /** Nothing is selected, and the symbols of the tests have no working and no saved ticket: a
   * symbol keeps its ticket (decided 2026-12-05), also the one that a test before left. */
  async clear(): Promise<void> {
    await this.select(null)
    for (const underlying of SYMBOLS) {
      for (const ticket of await this.list(underlying)) await this.delete(ticket.id)
      for (const saved of await this.saved(underlying)) {
        await this.ok(
          await this.page.request.delete(`/api/saved-tickets/${saved.id}`, {
            headers: this.headers,
          }),
        )
      }
    }
  }
}

/** The row of a symbol in the status screen's quote list. */
export function quoteRow(page: Page, symbol: string) {
  return page.getByTestId(`quote-${symbol}`)
}

/** Before a restart: a quote that the test set is on the screen, so the page's subscription holds
 * its pair and has its value, whatever the page of the test before left behind (plan section 8,
 * the review of 2026-11-28). The restart ends the fixed quote: the backend starts with a new
 * broker. */
export async function fixedQuote(page: Page, control: Control, symbol: string): Promise<void> {
  await control.quote(symbol, 101.01, 101.03)
  await expect(quoteRow(page, symbol).locator('[data-col=bid]')).toHaveText('101.01')
  await expect(quoteRow(page, symbol)).toHaveAttribute('data-state', 'live')
}
