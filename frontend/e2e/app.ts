import { type APIResponse, test as base, expect, type Page } from '@playwright/test'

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
}

/** The stream's name of an option of the fake broker: `.SPXW261231C6000`. `key` is the key of
 * its expiration, `SPXW:2026-12-31`. */
export function streamSymbol(key: string, right: 'C' | 'P', strike: number): string {
  const [root, date] = key.split(':')
  return `.${root}${date.slice(2).replaceAll('-', '')}${right}${strike}`
}

export const test = base.extend<{ control: Control; errors: string[] }>({
  control: async ({ baseURL }, use) => {
    await use(new Control(baseURL ?? ''))
  },
  // The page's own errors. A browser reports an answer of 401 to a request as an error of the
  // console; the app asks for its session that way on purpose, so those are left out.
  errors: async ({ page }, use) => {
    const errors: string[] = []
    page.on('pageerror', (e) => errors.push(e.message))
    page.on('console', (m) => {
      if (m.type() === 'error' && !/401|Unauthorized/.test(m.text())) errors.push(m.text())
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

/** The symbols whose tickets the tests make. */
const SYMBOLS = ['SPX', 'SPY', 'AAPL', 'MADEUP']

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

  async select(ticket: string | null): Promise<void> {
    await this.ok(
      await this.page.request.put('/api/selection', {
        data: { symbol: null, ticket },
        headers: this.headers,
      }),
    )
  }

  async selected(): Promise<string | null> {
    const answer = await this.ok(await this.page.request.get('/api/selection'))
    return ((await answer.json()) as { ticket: string | null }).ticket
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
    const answer = await this.page.request.put(`/api/tickets/${ticket.id}`, {
      data: { revision: ticket.revision, body: { ...ticket.body, legs } },
      headers: this.headers,
    })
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
    await this.ok(await this.page.request.delete(`/api/tickets/${id}`, { headers: this.headers }))
  }

  /** The working tickets of an underlying, the one changed last first. */
  async list(underlying: string): Promise<Ticket[]> {
    const answer = await this.ok(
      await this.page.request.get(`/api/tickets?underlying=${underlying}`),
    )
    return ((await answer.json()) as { tickets: Ticket[] }).tickets
  }

  /** The saved tickets of an underlying. */
  async saved(underlying: string): Promise<{ id: string; name: string }[]> {
    const answer = await this.ok(
      await this.page.request.get(`/api/saved-tickets?underlying=${underlying}`),
    )
    return ((await answer.json()) as { saved: { id: string; name: string }[] }).saved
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
