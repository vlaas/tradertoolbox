import { test as base, expect, type Page } from '@playwright/test'

// What the tests of the app share: the password, a login through the screen, the errors of a
// page, and the test control of this engine's backend (backend/tools/e2e_backend.py).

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
