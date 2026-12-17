import { mkdirSync, writeFileSync } from 'node:fs'
import os from 'node:os'
import type { Locator, Page } from '@playwright/test'
import { Api, expect, type Leg, logIn, test } from '../app.ts'

// PRF-02, measured (`make prf02`; decision D14 of WP-1.7, made exact with the plan of part B,
// 2026-12-13): from a changed control to the redrawn payoff panel, under 200 ms on the LAN.
//
// **What is measured:** from the input event (its `timeStamp`) to the first frame that draws what
// the change asked for, all in the page's own clock (`performance.now()`). An init script records
// the inputs, when each answer of the panel's routes and of an edit of the ticket arrives (it wraps
// `fetch`), each draw of the canvas with the count of grids the store had taken then
// (`data-drawn-at`, `data-answered`), and the frame after the table or the pointer window changed.
// A draw seen with more grids taken than before the input shows them.
//
// - **The date:** to the first draw after the input (the grid held: nothing is asked for the line).
// - **The shift** (+1 and +2 points in turn, so that each step asks): to the draw of its grid.
// - **The range** (one step of the ladder each way): to the draw of its grid without the shift;
//   and when all its answers are in (the grid and the probability below a price).
// - **The model** (by the keys, so that the pinned window stays): to the frame in which the window
//   names the new model, its probabilities come with it.
// - **A leg step** (the long call of the condor, one more then one less, in the ticket's control):
//   from the click, and from the answer of the edit (the new revision), to the draw of the grid of
//   the new revision.
//
// **The cases:** the graph at 1440 by 900 beside the chain and the ticket; the Table view
// maximised, 50 rows (the many cells of WebKit, WP-1.5 part 2): the date, the shift and the range
// (the table has no probability, and maximised the ticket is hidden).
//
// **Lines of their own:** the first probability of a newly chosen date, which waits for its quotes
// by the backend's rule (proposed with the plan of part A, approved); the draws of the canvas a
// second while nothing is changed (part A: every evaluation redraws); the questions of the panel a
// minute, open and collapsed (none since WP-1.7R, part 3a; it asked while collapsed before).
//
// It runs on the loopback address, not on a LAN. The test asserts that every step was seen, none
// missed, and that the collapsed panel asks nothing; nothing of the times: it prints them with the load average and writes them to
// `test-results/prf02-<engine>.json`. Run it on an idle machine, and write the figures into
// `docs/measurements.md`. S3T_PRF02_N sets the steps of each control (20); a trial takes 3.

const N = Number(process.env.S3T_PRF02_N ?? 20)
/** How long a step may take before it is counted as missed. */
const STEP_MS = 15_000
/** How long the first probability of a new date is waited for, so that a slow one is measured and
 * not lost: no allowance (the browser test allows 10 s). */
const DATED_MS = 60_000
/** The quiet after a step, before the next. */
const QUIET_MS = 500

const FIRST = 'SPXW:2026-12-31'
const option = (quantity: number, strike: number, right: 'call' | 'put'): Leg => ({
  quantity,
  expiration: FIRST,
  strike,
  right,
  held: false,
})
const CONDOR = [
  option(1, 5800, 'put'),
  option(-1, 5900, 'put'),
  option(-1, 6100, 'call'),
  option(1, 6200, 'call'),
]

// ------------------------------------------------------------------ the page's probe

interface Input {
  type: string
  t: number
  id: string
}
interface Asked {
  kind: 'grid' | 'below' | 'put'
  sent: number
  at: number | null
  status: number | null
  body: string | null
}
interface Draw {
  at: number
  answered: number
}
interface Frame {
  changed: number
  frame: number
  table: boolean
  window: boolean
  answered: number
  model: string
  dateOdds: string
}
interface Probe {
  inputs: Input[]
  requests: Asked[]
  draws: Draw[]
  frames: Frame[]
}

/** Installed before the page's own script: the records above, and `watch()` for the panel. */
function install(): void {
  const probe = { inputs: [], requests: [], draws: [], frames: [] } as unknown as Probe & {
    watch: () => void
    stop: () => void
  }
  ;(window as unknown as { prf02: typeof probe }).prf02 = probe
  const now = () => performance.now()
  for (const type of ['input', 'click']) {
    addEventListener(
      type,
      (event) => {
        const target = event.target instanceof Element ? event.target : null
        const id = target?.closest('[data-testid]')?.getAttribute('data-testid') ?? ''
        probe.inputs.push({ type, t: event.timeStamp, id })
      },
      true,
    )
  }
  const original = window.fetch
  window.fetch = async function (input: RequestInfo | URL, init?: RequestInit) {
    const url = typeof input === 'string' ? input : input instanceof URL ? input.href : input.url
    const path = new URL(url, location.href).pathname
    const m = /^\/api\/tickets\/[^/]+(?:\/(grid|below))?$/.exec(path)
    const method = (init?.method ?? 'GET').toUpperCase()
    if (m === null || (m[1] === undefined && method !== 'PUT')) return original(input, init)
    const entry: Asked = {
      kind: (m[1] as 'grid' | 'below' | undefined) ?? 'put',
      sent: now(),
      at: null,
      status: null,
      body: typeof init?.body === 'string' ? init.body : null,
    }
    probe.requests.push(entry)
    const response = await original(input, init)
    entry.at = now()
    entry.status = response.status
    return response
  }
  probe.watch = () => {
    const section = document.querySelector('[data-testid="payoff"]')
    const pointerWindow = document.querySelector('[data-testid="payoff-window"]')
    if (section === null) throw new Error('no payoff panel')
    const answeredOf = (selector: string) =>
      Number(section.querySelector(selector)?.getAttribute('data-answered') ?? -1)
    const seen = (list: MutationRecord[]) => {
      const at = now()
      let table = false
      let inWindow = false
      for (const r of list) {
        if (r.type === 'attributes' && r.attributeName === 'data-drawn') {
          const graph = r.target as Element
          probe.draws.push({
            at: Number(graph.getAttribute('data-drawn-at')),
            answered: Number(graph.getAttribute('data-answered')),
          })
          continue
        }
        const node = r.target.nodeType === Node.TEXT_NODE ? r.target.parentElement : r.target
        if (!(node instanceof Element)) continue
        if (node.closest('[data-testid="payoff-table"] table')) table = true
        else if (pointerWindow?.contains(node)) inWindow = true
      }
      if (!table && !inWindow) return
      const answered = answeredOf('[data-testid="payoff-table"]')
      const model = pointerWindow?.querySelector('.model')?.textContent?.trim() ?? ''
      const dateOdds =
        pointerWindow?.querySelector('[data-testid="payoff-odds-date"] td')?.textContent ?? ''
      requestAnimationFrame(() =>
        probe.frames.push({
          changed: at,
          frame: now(),
          table,
          window: inWindow,
          answered,
          model,
          dateOdds,
        }),
      )
    }
    const observer = new MutationObserver(seen)
    const what = { subtree: true, childList: true, characterData: true, attributes: true }
    observer.observe(section, what)
    if (pointerWindow !== null) observer.observe(pointerWindow, what)
    probe.stop = () => observer.disconnect()
  }
}

interface Marks {
  inputs: number
  requests: number
  draws: number
  frames: number
  answered: number
}

async function marks(page: Page): Promise<Marks> {
  return page.evaluate(() => {
    const p = (window as unknown as { prf02: Probe }).prf02
    const answered = Number(
      document
        .querySelector('[data-testid="payoff-graph"], [data-testid="payoff-table"]')
        ?.getAttribute('data-answered') ?? -1,
    )
    return {
      inputs: p.inputs.length,
      requests: p.requests.length,
      draws: p.draws.length,
      frames: p.frames.length,
      answered,
    }
  })
}

interface Since {
  inputs: Input[]
  requests: Asked[]
  draws: Draw[]
  frames: Frame[]
}

async function since(page: Page, from: Marks): Promise<Since> {
  return page.evaluate((from) => {
    const p = (window as unknown as { prf02: Probe }).prf02
    return {
      inputs: p.inputs.slice(from.inputs),
      requests: p.requests.slice(from.requests),
      draws: p.draws.slice(from.draws),
      frames: p.frames.slice(from.frames),
    }
  }, from)
}

/** What a step measured: from the input to its end, and to the answer it waited for. */
interface Step {
  ms: number | null
  answerMs: number | null
  /** A second figure where the control has one: all answers in; from the new revision. */
  extraMs: number | null
}

/** The end of a step, from what was recorded since its start; null while it is not there. */
type Ending = (s: Since, from: Marks, t0: number) => Step | null

/** Waits for the end of a step. */
async function ended(
  page: Page,
  from: Marks,
  inputId: string,
  ending: Ending,
  within = STEP_MS,
): Promise<Step> {
  const deadline = Date.now() + within
  for (;;) {
    const s = await since(page, from)
    const input = s.inputs.filter((i) => i.id === inputId).at(-1)
    if (input !== undefined) {
      const step = ending(s, from, input.t)
      if (step !== null) return step
    }
    if (Date.now() > deadline) return { ms: null, answerMs: null, extraMs: null }
    await page.waitForTimeout(100)
  }
}

/** The grid answers that arrived since the start, in their order, with their bodies read. */
function gridAnswers(s: Since): (Asked & { query: Record<string, unknown> })[] {
  return s.requests
    .filter((r) => r.kind === 'grid' && r.status === 200 && r.at !== null)
    .sort((a, b) => a.at! - b.at!)
    .map((r) => ({ ...r, query: JSON.parse(r.body ?? '{}') as Record<string, unknown> }))
}

/** The first draw (or table frame) after the `k`-th grid taken since the start. */
function shownAfter(s: Since, from: Marks, k: number, view: 'graph' | 'table'): number | null {
  const want = from.answered + k
  if (view === 'graph') return s.draws.find((d) => d.answered >= want)?.at ?? null
  return s.frames.find((f) => f.table && f.answered >= want)?.frame ?? null
}

// ------------------------------------------------------------------ the rows

interface Row {
  engine: string
  case: string
  control: string
  steps: number
  missed: number
  median: number | null
  p95: number | null
  max: number | null
  /** Median from the input to the answer waited for. */
  answer: number | null
  /** Median of the second figure, where the control has one. */
  extra: number | null
  extraName: string
  load: string
}

const rows: Row[] = []
const lines: string[] = []

const load = (): string =>
  os
    .loadavg()
    .map((x) => x.toFixed(2))
    .join(', ')

function quantile(xs: number[], q: number): number | null {
  if (xs.length === 0) return null
  const sorted = [...xs].sort((a, b) => a - b)
  const v = sorted[Math.min(sorted.length - 1, Math.floor(q * sorted.length))]
  return Math.round(v * 10) / 10
}

function row(
  engine: string,
  name: string,
  control: string,
  steps: Step[],
  before: string,
  extraName = '',
): Row {
  const ms = steps.map((s) => s.ms).filter((x): x is number => x !== null)
  const answers = steps.map((s) => s.answerMs).filter((x): x is number => x !== null)
  const extras = steps.map((s) => s.extraMs).filter((x): x is number => x !== null)
  const r: Row = {
    engine,
    case: name,
    control,
    steps: steps.length,
    missed: steps.length - ms.length,
    median: quantile(ms, 0.5),
    p95: quantile(ms, 0.95),
    max: quantile(ms, 1),
    answer: quantile(answers, 0.5),
    extra: quantile(extras, 0.5),
    extraName,
    load: `${before} / ${load()}`,
  }
  rows.push(r)
  console.log(JSON.stringify(r))
  return r
}

// ------------------------------------------------------------------ the page

async function opened(page: Page, baseURL: string | undefined, address: string): Promise<void> {
  await page.addInitScript(install)
  await logIn(page)
  const api = new Api(page, baseURL ?? '')
  await api.clear()
  const ticket = await api.create('SPX', CONDOR, { limit: 30 })
  await api.select(ticket.id)
  await page.goto(address)
  await expect(page.getByTestId('payoff')).toBeVisible()
}

/** The control's input: an arrow key on a focused slider. */
async function key(page: Page, control: Locator, key: string): Promise<void> {
  await control.focus()
  await page.keyboard.press(key)
}

/** Nothing of the panel in flight, then a short quiet. */
async function quiet(page: Page): Promise<void> {
  await expect
    .poll(() =>
      page.evaluate(() =>
        (window as unknown as { prf02: Probe }).prf02.requests.every((r) => r.at !== null),
      ),
    )
    .toBe(true)
  await page.waitForTimeout(QUIET_MS)
}

/** Steps of a control: `act(i)` makes the i-th change; `ending` says when it is drawn. */
async function measure(
  page: Page,
  inputId: string,
  act: (i: number) => Promise<void>,
  ending: Ending,
): Promise<Step[]> {
  const steps: Step[] = []
  for (let i = 0; i < N; i++) {
    await quiet(page)
    const from = await marks(page)
    await act(i)
    steps.push(await ended(page, from, inputId, ending))
  }
  return steps
}

/** The step of a slider whose new question is a grid: its grid's draw, by `isTarget`. */
function gridEnding(
  view: 'graph' | 'table',
  isTarget: (query: Record<string, unknown>) => boolean,
  withBelow = false,
): Ending {
  return (s, from, t0) => {
    // Every grid taken since the mark counts; the target is the first asked after the input.
    const answers = gridAnswers(s)
    const k = answers.findIndex((a) => a.sent >= t0 - 1 && isTarget(a.query))
    if (k < 0) return null
    const shown = shownAfter(s, from, k + 1, view)
    if (shown === null) return null
    let extraMs: number | null = null
    if (withBelow) {
      const below = s.requests.find(
        (r) => r.kind === 'below' && r.sent >= t0 - 1 && r.status === 200 && r.at !== null,
      )
      if (below === undefined) return null
      extraMs = Math.max(below.at!, answers[k].at!) - t0
    }
    return { ms: shown - t0, answerMs: answers[k].at! - t0, extraMs }
  }
}

/** The plain grid's range of a question. */
const rangeOf = (q: Record<string, unknown>) => `${q.low}|${q.high}|${q.prices}`
const shiftOf = (q: Record<string, unknown>) =>
  Number(q.shift ?? 0) + Object.keys((q.shifts as object | undefined) ?? {}).length * 1000

test.describe.configure({ mode: 'serial' })

test('the graph at 1440 by 900: the date, the shift, the range, the model, a leg step', async ({
  page,
  baseURL,
}, info) => {
  const engine = info.project.name
  const name = 'graph'
  await opened(page, baseURL, '/#/workbench?symbol=SPX')
  await expect(page.getByTestId('payoff-graph')).toHaveAttribute('data-revision', '1')
  await page.waitForTimeout(3000)
  await page.evaluate(() => (window as unknown as { prf02: { watch: () => void } }).prf02.watch())
  const date = page.getByTestId('payoff-date')
  const shift = page.getByTestId('payoff-shift')
  const range = page.getByTestId('payoff-range')

  // The date: from the grid held.
  await key(page, date, 'End')
  await key(page, date, 'Home')
  for (let i = 0; i < 20; i++) await page.keyboard.press('ArrowRight')
  let before = load()
  let steps = await measure(
    page,
    'payoff-date',
    (i) => key(page, date, i % 2 === 0 ? 'ArrowRight' : 'ArrowLeft'),
    (s, _from, t0) => {
      const draw = s.draws.find((d) => d.at > t0)
      return draw === undefined ? null : { ms: draw.at - t0, answerMs: null, extraMs: null }
    },
  )
  row(engine, name, 'date', steps, before)

  // The shift: +1 and +2 in turn.
  await key(page, shift, 'ArrowRight')
  await quiet(page)
  before = load()
  steps = await measure(
    page,
    'payoff-shift',
    (i) => key(page, shift, i % 2 === 0 ? 'ArrowRight' : 'ArrowLeft'),
    gridEnding('graph', (q) => shiftOf(q) !== 0),
  )
  row(engine, name, 'shift', steps, before)
  await key(page, shift, 'Delete')

  // The range: a step of the ladder each way.
  await quiet(page)
  const plainBefore = async () =>
    page.evaluate(() => {
      const p = (window as unknown as { prf02: Probe }).prf02
      const last = p.requests.filter((r) => r.kind === 'grid' && r.status === 200).at(-1)
      return last?.body ?? '{}'
    })
  before = load()
  steps = []
  for (let i = 0; i < N; i++) {
    await quiet(page)
    const old = rangeOf(JSON.parse(await plainBefore()))
    const from = await marks(page)
    await key(page, range, i % 2 === 0 ? 'ArrowRight' : 'ArrowLeft')
    steps.push(
      await ended(
        page,
        from,
        'payoff-range',
        gridEnding('graph', (q) => shiftOf(q) === 0 && rangeOf(q) !== old, true),
      ),
    )
  }
  row(engine, name, 'range', steps, before, 'all answers')
  await key(page, range, 'Delete')

  // The model: the window pinned at the middle, the switch by the keys.
  await quiet(page)
  const plot = page.getByTestId('payoff-plot')
  const box = (await plot.boundingBox())!
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2)
  await plot.click()
  await expect(page.getByTestId('payoff-window')).toHaveAttribute('data-pinned', 'true')
  const models = ['tastytrade_replica', 'market_implied'] as const
  const names = { tastytrade_replica: 'Platform replica', market_implied: 'Market-implied' }
  before = load()
  steps = []
  for (let i = 0; i < N; i++) {
    await quiet(page)
    const to = models[i % 2]
    const from = await marks(page)
    const button = page.getByTestId('probabilities').getByTestId(`model-${to}`)
    await button.focus()
    await page.keyboard.press('Enter')
    steps.push(
      await ended(page, from, `model-${to}`, (s, _from, t0) => {
        const below = s.requests.find(
          (r) =>
            r.kind === 'below' &&
            r.sent >= t0 - 1 &&
            r.status === 200 &&
            r.at !== null &&
            (JSON.parse(r.body ?? '{}') as { model?: string }).model === to,
        )
        if (below === undefined) return null
        const frame = s.frames.find(
          (f) => f.window && f.changed >= below.at! && f.model.startsWith(names[to]),
        )
        return frame === undefined
          ? null
          : { ms: frame.frame - t0, answerMs: below.at! - t0, extraMs: null }
      }),
    )
  }
  row(engine, name, 'model', steps, before)
  await page.getByTestId('probabilities').getByTestId('model-market_implied').focus()
  await page.keyboard.press('Enter')
  await page.keyboard.press('Escape')

  // A leg step: the long call, one more and one less, in the ticket's control.
  await quiet(page)
  const legRow = page.getByTestId('ticket').locator(`[data-leg="new|${FIRST}|6200|call"]`)
  await legRow.getByTestId('ticket-quantity').click()
  const control = page.getByTestId('ticket-quantity-control')
  await expect(control).toBeVisible()
  const more = control.getByRole('button', { name: `One more of the 6200 call of 2026-12-31` })
  const less = control.getByRole('button', { name: `One less of the 6200 call of 2026-12-31` })
  before = load()
  steps = await measure(
    page,
    'ticket-quantity-control',
    (i) => (i % 2 === 0 ? more : less).click(),
    (s, from, t0) => {
      const put = s.requests.find((r) => r.kind === 'put' && r.sent >= t0 - 1 && r.at !== null)
      if (put === undefined) return null
      const answers = gridAnswers(s)
      const k = answers.findIndex((a) => a.sent > put.at!)
      if (k < 0) return null
      const shown = shownAfter(s, from, k + 1, 'graph')
      return shown === null
        ? null
        : { ms: shown - t0, answerMs: answers[k].at! - t0, extraMs: shown - put.at! }
    },
  )
  row(engine, name, 'leg step', steps, before, 'from the new revision')
  await page.keyboard.press('Escape')

  for (const r of rows.filter((one) => one.engine === engine && one.case === name)) {
    expect(r.missed, `${r.control}: steps not seen`).toBe(0)
  }
})

test('the Table view maximised, 50 rows: the date, the shift, the range', async ({
  page,
  baseURL,
}, info) => {
  const engine = info.project.name
  const name = 'table, maximised'
  await page.addInitScript(() => localStorage.setItem('s3t.workbench.payoff-view', 'table'))
  await opened(page, baseURL, '/#/workbench?symbol=SPX&payoff=max')
  await expect(page.getByTestId('payoff-row').first()).toBeVisible()
  await page.waitForTimeout(3000)
  await page.evaluate(() => (window as unknown as { prf02: { watch: () => void } }).prf02.watch())
  const date = page.getByTestId('payoff-date')
  const shift = page.getByTestId('payoff-shift')
  const range = page.getByTestId('payoff-range')

  await key(page, date, 'Home')
  for (let i = 0; i < 20; i++) await page.keyboard.press('ArrowRight')
  let before = load()
  let steps = await measure(
    page,
    'payoff-date',
    (i) => key(page, date, i % 2 === 0 ? 'ArrowRight' : 'ArrowLeft'),
    (s, _from, t0) => {
      const frame = s.frames.find((f) => f.table && f.changed > t0)
      return frame === undefined ? null : { ms: frame.frame - t0, answerMs: null, extraMs: null }
    },
  )
  row(engine, name, 'date', steps, before)

  await key(page, shift, 'ArrowRight')
  await quiet(page)
  before = load()
  steps = await measure(
    page,
    'payoff-shift',
    (i) => key(page, shift, i % 2 === 0 ? 'ArrowRight' : 'ArrowLeft'),
    gridEnding('table', (q) => shiftOf(q) !== 0),
  )
  row(engine, name, 'shift', steps, before)
  await key(page, shift, 'Delete')

  await quiet(page)
  before = load()
  steps = []
  for (let i = 0; i < N; i++) {
    await quiet(page)
    const old = await page.evaluate(() => {
      const p = (window as unknown as { prf02: Probe }).prf02
      return p.requests.filter((r) => r.kind === 'grid' && r.status === 200).at(-1)?.body ?? '{}'
    })
    const was = rangeOf(JSON.parse(old))
    const from = await marks(page)
    await key(page, range, i % 2 === 0 ? 'ArrowRight' : 'ArrowLeft')
    steps.push(
      await ended(
        page,
        from,
        'payoff-range',
        gridEnding('table', (q) => shiftOf(q) === 0 && rangeOf(q) !== was, true),
      ),
    )
  }
  row(engine, name, 'range', steps, before, 'all answers')

  for (const r of rows.filter((one) => one.engine === engine && one.case === name)) {
    expect(r.missed, `${r.control}: steps not seen`).toBe(0)
  }
})

test('lines of their own: a new date, the draws while nothing changes, the questions', async ({
  page,
  baseURL,
}, info) => {
  const engine = info.project.name
  await opened(page, baseURL, '/#/workbench?symbol=SPX')
  await expect(page.getByTestId('payoff-graph')).toHaveAttribute('data-revision', '1')
  await page.waitForTimeout(3000)
  await page.evaluate(() => (window as unknown as { prf02: { watch: () => void } }).prf02.watch())

  // The first probability of a newly chosen date: the window pinned, the date moved by ten steps.
  const plot = page.getByTestId('payoff-plot')
  const box = (await plot.boundingBox())!
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2)
  await plot.click()
  await expect(page.getByTestId('payoff-window')).toHaveAttribute('data-pinned', 'true')
  const date = page.getByTestId('payoff-date')
  const tries = Math.min(5, N)
  const waits: number[] = []
  const each: { date: string; ms: number | null }[] = []
  let missed = 0
  let before = load()
  for (let i = 0; i < tries; i++) {
    await quiet(page)
    const from = await marks(page)
    await date.focus()
    for (let k = 0; k < 10; k++) await page.keyboard.press('ArrowRight')
    const step = await ended(
      page,
      from,
      'payoff-date',
      (s, _from, t0) => {
        const frame = s.frames.find(
          (f) => f.window && f.changed > t0 && /^\d+\.\d %$/.test(f.dateOdds),
        )
        return frame === undefined ? null : { ms: frame.frame - t0, answerMs: null, extraMs: null }
      },
      DATED_MS,
    )
    each.push({
      date: (await date.getAttribute('aria-valuetext')) ?? '',
      ms: step.ms === null ? null : Math.round(step.ms),
    })
    if (step.ms === null) missed += 1
    else waits.push(step.ms)
  }
  const dated = {
    engine,
    line: 'the first probability of a new date',
    tries,
    missed,
    median: quantile(waits, 0.5),
    max: quantile(waits, 1),
    each,
    load: `${before} / ${load()}`,
  }
  lines.push(JSON.stringify(dated))
  console.log(JSON.stringify(dated))
  await page.keyboard.press('Escape')
  await plot.press('Escape')
  await page.mouse.move(0, 0)

  // The draws of the canvas while nothing is changed: the market moves the evaluation.
  const quietS = N >= 20 ? 20 : 5
  await quiet(page)
  before = load()
  let from = await marks(page)
  await page.waitForTimeout(quietS * 1000)
  let s = await since(page, from)
  const draws = {
    engine,
    line: 'draws of the canvas a second, nothing changed',
    seconds: quietS,
    perS: Math.round((s.draws.length / quietS) * 10) / 10,
    load: `${before} / ${load()}`,
  }
  lines.push(JSON.stringify(draws))
  console.log(JSON.stringify(draws))

  // The questions of the panel a minute, open and collapsed.
  const minuteS = N >= 20 ? 60 : 10
  for (const collapsed of [false, true]) {
    if (collapsed) await page.getByTestId('payoff').getByTestId('collapse').click()
    await page.waitForTimeout(2000)
    before = load()
    from = await marks(page)
    await page.waitForTimeout(minuteS * 1000)
    s = await since(page, from)
    const count = (kind: string) => s.requests.filter((r) => r.kind === kind).length
    const asked = {
      engine,
      line: `questions of the panel a minute, ${collapsed ? 'collapsed' : 'open'}`,
      seconds: minuteS,
      grid: Math.round((count('grid') * 60) / minuteS),
      below: Math.round((count('below') * 60) / minuteS),
      load: `${before} / ${load()}`,
    }
    lines.push(JSON.stringify(asked))
    console.log(JSON.stringify(asked))
    if (collapsed) expect([asked.grid, asked.below]).toEqual([0, 0])
  }
  expect(missed, 'new dates without a probability').toBe(0)
})

test.afterAll(async ({ browser }, info) => {
  const engine = info.project.name
  const mine = rows.filter((r) => r.engine === engine)
  if (mine.length === 0) return
  mkdirSync('test-results', { recursive: true })
  writeFileSync(
    `test-results/prf02-${engine}.json`,
    `${JSON.stringify({ at: new Date().toISOString(), n: N, rows: mine, lines: lines.map((l) => JSON.parse(l) as unknown).filter((l) => (l as { engine: string }).engine === engine) }, null, 2)}\n`,
  )
  const line = (cells: (string | number | null)[]) => `| ${cells.join(' | ')} |`
  console.log(
    [
      `PRF-02 in ${engine} (${browser.version()}), on the loopback address, not a LAN; ms from the input`,
      line([
        'case',
        'control',
        'steps',
        'missed',
        'median',
        'p95',
        'max',
        'to the answer',
        'second figure',
        'load before / after',
      ]),
      ...mine.map((r) =>
        line([
          r.case,
          r.control,
          r.steps,
          r.missed,
          r.median,
          r.p95,
          r.max,
          r.answer,
          r.extra === null ? '' : `${r.extraName} ${r.extra}`,
          r.load,
        ]),
      ),
      ...lines.filter((l) => (JSON.parse(l) as { engine: string }).engine === engine),
    ].join('\n'),
  )
})
