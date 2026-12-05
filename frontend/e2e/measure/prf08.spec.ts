import { mkdirSync, writeFileSync } from 'node:fs'
import os from 'node:os'
import type { Page } from '@playwright/test'
import { expect, logIn, test } from '../app.ts'
import { EXPIRATIONS, type MadeUp, serveMadeUp, UNDERLYING } from '../madeup.ts'

// PRF-08, measured (`make prf08`; decided 2026-12-04, item 21): the chain grid scrolls and
// updates without late frames at one update a second for 400 visible-or-buffered rows.
//
// **What is measured:** the time between two frames of the page (`requestAnimationFrame`) while
// the cells of the chain stream, per engine, 60 s with the chain standing still and 30 s with a
// scroll under way. **A late frame** is one longer than 1.5 times the median of its own run: the
// headless engines of Firefox and WebKit draw at their own pace here, not at the screen's.
//
// **The cases:**
//
// - `spx`: the fake broker's SPX through the real backend, on the binary wire, at 1440 by 900.
//   The backend flushes at the period of the feed (0.5 s), and the fake market moves every second.
// - `made-up`: the made-up chain of 60 expirations of 735 strikes at 1440 by 900, with a margin
//   of one view. Every row that the page asks comes again every 0.5 s, each with other values:
//   more than a market does. It is on the JSON form of the wire, which costs the page more than
//   the binary one.
// - `made-up 400`: the size of the requirement. A window of 1440 by 3,840 on five open
//   expirations of 100 strikes, so that about 400 rows are asked (in view and in the margin) and
//   about 130 drawn; as above, every one changed every 0.5 s.
//
// **The scroll:** eight turns of the wheel 40 ms apart (1,080 px, 40 rows), a pause of 600 ms in
// which the page states its rows and they fill, and again; three such bursts down, then three up,
// so that the view stays among the strikes.
//
// The test asserts that frames were taken and rows streamed, and nothing of the frames: it prints
// them, with the load average, and writes them to `test-results/prf08-<engine>.json`. Run it on an
// idle machine, and write the figures into `docs/measurements.md`.

// The lengths in seconds; S3T_PRF_STILL_S and S3T_PRF_SCROLL_S shorten a trial of the tool.
const STILL_MS = Number(process.env.S3T_PRF_STILL_S ?? 60) * 1000
const SCROLL_MS = Number(process.env.S3T_PRF_SCROLL_S ?? 30) * 1000
const STREAM_MS = 500
const LATE = 1.5

interface Frames {
  frames: number
  median: number
  p95: number
  max: number
  late: number
}

interface Row extends Frames {
  engine: string
  case: string
  phase: 'still' | 'scroll'
  /** Messages per second: of the whole connection as the page got them where the backend
   * sends the chain (the status and the heartbeat are among them), of the chain alone where
   * the chain is made up. */
  messagesPerS: number
  /** Rows of the chain per message; null where the wire is binary and they are not read. */
  rowsPerMessage: number | null
  /** Strike rows in the page. */
  drawn: number
  load: string
}

const rows: Row[] = []

function summary(intervals: number[]): Frames {
  const sorted = [...intervals].sort((a, b) => a - b)
  const at = (q: number) => sorted[Math.min(sorted.length - 1, Math.floor(q * sorted.length))] ?? 0
  const median = at(0.5)
  const round = (x: number) => Math.round(x * 10) / 10
  return {
    frames: sorted.length,
    median: round(median),
    p95: round(at(0.95)),
    max: round(sorted.at(-1) ?? 0),
    late: sorted.filter((x) => x > LATE * median).length,
  }
}

const load = (): string =>
  os
    .loadavg()
    .map((x) => x.toFixed(2))
    .join(', ')

/** The intervals between the frames of the page for `ms`, while `during` runs. */
async function frames(page: Page, ms: number, during?: (until: number) => Promise<void>) {
  await page.evaluate(() => {
    const state = { intervals: [] as number[], on: true }
    ;(window as unknown as { prf08: typeof state }).prf08 = state
    let last = 0
    const tick = (now: number) => {
      if (last !== 0) state.intervals.push(now - last)
      last = now
      if (state.on) requestAnimationFrame(tick)
    }
    requestAnimationFrame(tick)
  })
  const until = Date.now() + ms
  if (during) await during(until)
  await page.waitForTimeout(Math.max(0, until - Date.now()))
  return page.evaluate(() => {
    const state = (window as unknown as { prf08: { intervals: number[]; on: boolean } }).prf08
    state.on = false
    return state.intervals
  })
}

/** A scroll under way until `until`: three bursts down, three up, and again. */
async function scroll(page: Page, until: number): Promise<void> {
  await page.getByTestId('chain-grid').hover()
  for (let burst = 0; Date.now() < until - 1000; burst++) {
    const by = burst % 6 < 3 ? 135 : -135
    for (let i = 0; i < 8; i++) {
      await page.mouse.wheel(0, by)
      await page.waitForTimeout(40)
    }
    await page.waitForTimeout(600)
  }
}

/** Counts the messages that the page gets on its connection. Call it before the page opens. */
function counted(page: Page): { messages: number } {
  const seen = { messages: 0 }
  page.on('websocket', (socket) => socket.on('framereceived', () => (seen.messages += 1)))
  return seen
}

async function measure(
  page: Page,
  engine: string,
  name: string,
  made: MadeUp | null,
  seen: { messages: number } | null = null,
): Promise<void> {
  const messages = () => (made !== null ? made.sent.messages : (seen?.messages ?? 0))
  const grid = page.getByTestId('chain-grid')
  await expect(
    grid
      .locator('[data-col="call.bid"]')
      .filter({ hasText: /^\d+\.\d\d$/ })
      .first(),
  ).toBeVisible()
  // What is in view is stated, and the stream runs.
  await page.waitForTimeout(3000)
  for (const phase of ['still', 'scroll'] as const) {
    const before = load()
    const got = messages()
    const sent = made === null ? null : { ...made.sent }
    const ms = phase === 'still' ? STILL_MS : SCROLL_MS
    const intervals = await frames(
      page,
      ms,
      phase === 'scroll' ? (until) => scroll(page, until) : undefined,
    )
    const chainMessages = sent === null || made === null ? 0 : made.sent.messages - sent.messages
    const row: Row = {
      engine,
      case: name,
      phase,
      ...summary(intervals),
      messagesPerS: Math.round(((messages() - got) / (ms / 1000)) * 10) / 10,
      rowsPerMessage:
        sent === null || made === null || chainMessages === 0
          ? null
          : Math.round((made.sent.rows - sent.rows) / chainMessages),
      drawn: await grid.getByTestId('strike-row').count(),
      load: `${before} / ${load()}`,
    }
    rows.push(row)
    console.log(JSON.stringify(row))
    expect(row.frames).toBeGreaterThan(ms / 100)
    if (made !== null) expect(chainMessages).toBeGreaterThan(ms / STREAM_MS / 2)
  }
}

test.describe('at 1440 by 900', () => {
  test.use({ viewport: { width: 1440, height: 900 } })

  test("the fake broker's SPX on the binary wire", async ({ page }, info) => {
    const seen = counted(page)
    await logIn(page, '/#/workbench?symbol=SPX', 'Workbench')
    await expect(page.getByTestId('money')).toBeVisible()
    await measure(page, info.project.name, 'spx', null, seen)
  })

  test('the made-up chain, every asked row changed every 0.5 s', async ({ page }, info) => {
    const made = await serveMadeUp(page, { streamMs: STREAM_MS, marginViews: 1 })
    await logIn(page, `/?wire=json#/workbench?symbol=${UNDERLYING}`, 'Workbench')
    await expect(page.getByTestId('money')).toBeVisible()
    await measure(page, info.project.name, 'made-up', made)
  })
})

test.describe('at the size of the requirement', () => {
  test.use({ viewport: { width: 1440, height: 3840 } })

  test('400 rows asked of five short expirations, changed every 0.5 s', async ({ page }, info) => {
    // A hundred strikes around the money, whole numbers: every one has a call and a put.
    const strikes = Array.from({ length: 100 }, (_, i) => 24500 + 10 * i)
    const made = await serveMadeUp(page, { streamMs: STREAM_MS, marginViews: 1, strikes })
    const open = EXPIRATIONS.slice(19, 24).map((e) => e.key)
    await logIn(
      page,
      `/?wire=json#/workbench?symbol=${UNDERLYING}&open=${encodeURIComponent(open.join(','))}`,
      'Workbench',
    )
    await expect(page.getByTestId('money').first()).toBeVisible()
    // The middle of the five: the view has two of them, the margin reaches the others.
    const grid = page.getByTestId('chain-grid')
    await expect.poll(() => grid.evaluate((e) => e.scrollHeight)).toBeGreaterThan(14_000)
    await grid.evaluate((element) => {
      element.scrollTop = (element.scrollHeight - element.clientHeight) / 2
    })
    await measure(page, info.project.name, 'made-up 400', made)
  })
})

test.afterAll(({}, info) => {
  if (rows.length === 0) return
  mkdirSync('test-results', { recursive: true })
  const file = `test-results/prf08-${info.project.name}.json`
  writeFileSync(file, `${JSON.stringify({ at: new Date().toISOString(), rows }, null, 2)}\n`)
  const line = (cells: (string | number | null)[]) => `| ${cells.join(' | ')} |`
  console.log(
    [
      line([
        'engine',
        'case',
        'phase',
        'frames',
        'median',
        'p95',
        'max',
        'late',
        'msg/s',
        'rows/msg',
        'drawn',
        'load before / after',
      ]),
      ...rows.map((r) =>
        line([
          r.engine,
          r.case,
          r.phase,
          r.frames,
          r.median,
          r.p95,
          r.max,
          r.late,
          r.messagesPerS,
          r.rowsPerMessage ?? '',
          r.drawn,
          r.load,
        ]),
      ),
    ].join('\n'),
  )
})
