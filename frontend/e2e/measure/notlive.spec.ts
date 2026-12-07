import { mkdirSync, writeFileSync } from 'node:fs'
import os from 'node:os'
import { Api, expect, logIn, test } from '../app.ts'

// How long a market-implied number is not live after the stream comes back (`make notlive`;
// WP-1.6; the plan's WP-1.5R block: "After every return of the stream a market-implied number is
// not live until the next fit"). On the fake broker, through the suite's backend tool on a port of
// its own, in Chromium: what is timed is the backend's.
//
// **The rule that makes the wait** (decision 1 of 2026-12-05, `lib/ticket/live.ts`): a
// market-implied number is live when its fit is of the stream's session or later and that fit
// took no quote that the session had not confirmed. The surface fits again about every
// `refresh_s` (30 s) while its quotes move; nothing makes a fit due at the return.
//
// **What is measured, per drop of the stream** (`/drop-stream`; S3T_NOTLIVE_DOWN_S keeps it away
// that many seconds, 0 by default), by the times at which the page got its frames, never by the
// backend's own instants:
//
// - `return`: from the drop to the status frame that states the new session (`liveSinceUs`);
// - `wire`: from that frame to the first ticket frame whose market-implied POP has its fit at or
//   after the new session and `notLive` 0 (unset counts as 0 only beside a fit);
// - `panel`: from that frame to the moment the panel's POP says `live`.
//
// The drops are spread over the fit's cycle: the pause before drop i is (7 i mod 31) s. The
// figures are printed with the load average, and written to `test-results/notlive.json`.

const DROPS = Number(process.env.S3T_NOTLIVE_DROPS ?? 10)
const DOWN_S = Number(process.env.S3T_NOTLIVE_DOWN_S ?? 0)

interface Pop {
  at: number
  fitAtUs?: number
  notLive?: number
}

interface Drop {
  drop: number
  pauseS: number
  returnMs: number
  wireMs: number
  panelMs: number
}

function quantile(values: number[], q: number): number {
  const sorted = [...values].sort((a, b) => a - b)
  return sorted[Math.min(sorted.length - 1, Math.floor(q * sorted.length))]
}

test('a market-implied number after a return of the stream', async ({ page, baseURL, control }) => {
  test.setTimeout(DROPS * 150_000)
  const sessions: { at: number; since: number }[] = []
  const pops: Pop[] = []
  page.on('websocket', (ws) =>
    ws.on('framereceived', (frame) => {
      const at = Date.now()
      let message: {
        status?: { liveSinceUs?: number }
        ticket?: {
          probability?: { model: string; kind: string; fitAtUs?: number; notLive?: number }[]
        }
      }
      try {
        message = JSON.parse(String(frame.payload))
      } catch {
        return
      }
      const since = message.status?.liveSinceUs
      if (since !== undefined && sessions.at(-1)?.since !== since) sessions.push({ at, since })
      const pop = message.ticket?.probability?.find(
        (p) => p.model === 'market_implied' && p.kind === 'PROBABILITY_KIND_POP',
      )
      if (pop !== undefined) pops.push({ at, fitAtUs: pop.fitAtUs, notLive: pop.notLive })
    }),
  )

  await logIn(page, '/?wire=json#/status')
  const api = new Api(page, baseURL ?? '')
  await api.clear()
  const leg = (quantity: number, strike: number, right: 'call' | 'put') => ({
    quantity,
    expiration: 'SPXW:2026-12-31',
    strike,
    right,
    held: false,
  })
  const condor = await api.create('SPX', [
    leg(1, 5800, 'put'),
    leg(-1, 5900, 'put'),
    leg(-1, 6100, 'call'),
    leg(1, 6200, 'call'),
  ])
  await api.select(condor.id)
  await page.goto('/?wire=json#/workbench?symbol=SPX')
  const pop = page.getByTestId('number-market_implied-POP')
  await expect(pop).toHaveAttribute('data-state', 'live', { timeout: 90_000 })
  // Every change of the POP's state, with the time it was drawn.
  await pop.evaluate((element) => {
    const seen: { at: number; state: string | null }[] = []
    ;(window as unknown as { popStates: typeof seen }).popStates = seen
    new MutationObserver(() =>
      seen.push({ at: Date.now(), state: element.getAttribute('data-state') }),
    ).observe(element, { attributes: true, attributeFilter: ['data-state'] })
  })

  const rows: Drop[] = []
  try {
    for (let i = 0; i < DROPS; i++) {
      const pauseS = (7 * i) % 31
      await page.waitForTimeout(pauseS * 1000)
      await expect(pop).toHaveAttribute('data-state', 'live', { timeout: 90_000 })
      const before = sessions.length
      const dropped = Date.now()
      await control.dropStream(DOWN_S)
      await expect.poll(() => sessions.length, { timeout: 60_000 }).toBeGreaterThan(before)
      const session = sessions[before]
      await expect
        .poll(
          () =>
            pops.find(
              (p) =>
                p.at >= session.at &&
                p.fitAtUs !== undefined &&
                p.fitAtUs >= session.since &&
                (p.notLive ?? 0) === 0,
            ) !== undefined,
          { timeout: 120_000 },
        )
        .toBe(true)
      const wire = pops.find(
        (p) =>
          p.at >= session.at &&
          p.fitAtUs !== undefined &&
          p.fitAtUs >= session.since &&
          (p.notLive ?? 0) === 0,
      ) as Pop
      await expect(pop).toHaveAttribute('data-state', 'live', { timeout: 30_000 })
      const states = await page.evaluate(
        () => (window as unknown as { popStates: { at: number; state: string }[] }).popStates,
      )
      const live = states.find((s) => s.at >= session.at && s.state === 'live')
      rows.push({
        drop: i + 1,
        pauseS,
        returnMs: session.at - dropped,
        wireMs: wire.at - session.at,
        panelMs: (live?.at ?? Date.now()) - session.at,
      })
      console.log(JSON.stringify(rows.at(-1)))
    }
  } finally {
    await api.clear()
  }

  const summary = (key: 'returnMs' | 'wireMs' | 'panelMs') => {
    const values = rows.map((row) => row[key])
    return {
      medianS: quantile(values, 0.5) / 1000,
      p95S: quantile(values, 0.95) / 1000,
      maxS: Math.max(...values) / 1000,
      minS: Math.min(...values) / 1000,
    }
  }
  const result = {
    drops: rows.length,
    downS: DOWN_S,
    load: os.loadavg(),
    machine: `${os.cpus()[0]?.model ?? 'unknown'} × ${os.cpus().length}, ${os.platform()}`,
    return: summary('returnMs'),
    wire: summary('wireMs'),
    panel: summary('panelMs'),
    rows,
  }
  console.log(JSON.stringify(result, null, 2))
  mkdirSync('test-results', { recursive: true })
  writeFileSync('test-results/notlive.json', JSON.stringify(result, null, 2))
  expect(rows).toHaveLength(DROPS)
})
