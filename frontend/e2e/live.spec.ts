import { expect, fixedQuote, hide, logIn, quoteRow, test } from './app.ts'

// The two sentences of WP-0.8's "done when", in each engine: a quote changed in the fake broker
// appears in the browser; the loss of the connection is shown and recovered from. Then the loss of
// the broker's stream (BRK-06). The control of this engine's backend changes the quote, restarts
// the backend and drops the stream (backend/tools/e2e_backend.py).

// A quote that a test fixes stays fixed in this engine's backend until a restart or a release, and
// the specs after this one share the backend: SPY at 333.33 moved the next spec's chain away from
// its strikes (found 2026-12-11, WP-1.7S S3). Every test leaves the market's quote of SPY behind,
// also one that fails. The backend may be away still after a test of a restart: nothing to do then.
test.afterEach(async ({ control }) => {
  await control.release('SPY').catch(() => {})
})

test('a quote set in the fake broker appears in the browser, and moves again when released', async ({
  page,
  control,
}) => {
  await logIn(page)
  const spy = quoteRow(page, 'SPY')
  await expect(spy).toHaveAttribute('data-state', 'live')
  await control.quote('SPY', 111.11, 111.13)
  await expect(spy.locator('[data-col=bid]')).toHaveText('111.11')
  await expect(spy.locator('[data-col=ask]')).toHaveText('111.13')
  await expect(spy).toHaveAttribute('data-state', 'live')
  await control.release('SPY')
  await expect(spy.locator('[data-col=bid]')).not.toHaveText('111.11')
})

test('the loss of the connection is shown on the screen, and the app recovers', async ({
  page,
  control,
}) => {
  test.setTimeout(60_000)
  await logIn(page)
  const spy = quoteRow(page, 'SPY')
  await expect(spy).toHaveAttribute('data-state', 'live')
  await expect(page.getByTestId('connections-opened')).toHaveText('1')
  await fixedQuote(page, control, 'SPY')

  await control.restart(3)
  // UI-05: the loss on the screen, and the values marked stale until the connection returns.
  await expect(page.getByTestId('connection-lost')).toBeVisible()
  // In the top line, short and cut to its room; the whole sentence is its title (WP-1.7S, S1).
  await expect(page.getByTestId('connection-lost')).toContainText('Backend lost')
  await expect(page.getByTestId('connection-lost')).toHaveAttribute('title', /^Connection lost/)
  await expect(page.getByRole('banner').getByTestId('connection-lost')).toBeVisible()
  await expect(page.getByTestId('status-connection')).toContainText('Backend lost')
  await expect(spy).toHaveAttribute('data-state', 'stale')
  await expect(spy.locator('[data-col=state]')).toHaveText('stale')
  await expect(spy).toHaveClass(/stale/) // the whole row is greyed

  // Back: a fresh connection with fresh snapshots, on the backend that started again.
  await expect(page.getByTestId('connection-lost')).toHaveCount(0, { timeout: 30_000 })
  await expect(page.getByTestId('status-connection')).toHaveText('Backend ok')
  await expect(page.getByTestId('connections-opened')).toHaveText('2')
  await expect(spy).toHaveAttribute('data-state', 'live')
  await expect(spy).not.toHaveClass(/stale/)
  await control.quote('SPY', 222.22, 222.24)
  await expect(spy.locator('[data-col=bid]')).toHaveText('222.22')
})

test('a drop of the broker stream is shown, with its gap', async ({ page, control }) => {
  await logIn(page)
  await expect(page.getByTestId('stream-phase')).toHaveText('connected')
  await expect(page.getByTestId('stream-reconnects')).toHaveText('0')
  await expect(page.getByTestId('stream-gap')).toHaveText('none')
  await control.dropStream()
  await expect(page.getByTestId('stream-reconnects')).toHaveText('1')
  await expect(page.getByTestId('stream-gap')).toHaveText(/ET, /)
  await expect(page.getByTestId('stream-phase')).toHaveText('connected')
  await expect(page.getByTestId('status-stream')).toContainText('gap')
  await expect(page.getByTestId('status-stream')).toHaveAttribute('title', /Last gap .* ET/)
  await expect(quoteRow(page, 'SPY')).toHaveAttribute('data-state', 'live')
})

test('the JSON form for reading along carries the same app', async ({ page, control }) => {
  // API-04: `?wire=json` in the address; the page then speaks s3t.v1.json, and every frame its
  // socket receives is text. Without the switch the frames are binary. Frames are kept per socket:
  // the old page's socket may still deliver one while the next page loads.
  const sockets: Set<string>[] = []
  page.on('websocket', (socket) => {
    const kinds = new Set<string>()
    sockets.push(kinds)
    socket.on('framereceived', (frame) => kinds.add(typeof frame.payload))
  })
  await logIn(page, '/?wire=json#/status')
  await expect(quoteRow(page, 'SPY')).toHaveAttribute('data-state', 'live')
  await control.quote('SPY', 333.33, 333.35)
  await expect(quoteRow(page, 'SPY').locator('[data-col=bid]')).toHaveText('333.33')
  await expect(page.getByTestId('status-stream')).toContainText('Stream ok')
  expect(sockets.map((kinds) => [...kinds])).toEqual([['string']])

  await page.goto('/#/status')
  await expect(quoteRow(page, 'SPY')).toHaveAttribute('data-state', 'live')
  expect(sockets).toHaveLength(2)
  expect([...sockets[1]]).toEqual(['object'])
})

test('the status screen asks the health route when the connection opens, not at every heartbeat', async ({
  page,
}) => {
  // The review of 2026-11-28: the state of the connection was replaced at every heartbeat, so the
  // screen asked every 5 s. It asks at the start, after a reconnect and every 30 s.
  const asked: string[] = []
  page.on('request', (request) => {
    if (new URL(request.url()).pathname === '/api/health') asked.push(request.method())
  })
  await logIn(page)
  await expect(page.getByTestId('rates-source')).toBeVisible() // the first answer is on the screen
  await page.waitForTimeout(11_000) // two heartbeats, and less than the 30 s
  expect(asked).toEqual(['GET'])
})

test('rows of a subscription that the backend ended are not live, and it is asked again', async ({
  page,
}) => {
  // The review of 2026-11-28: such rows stayed on the screen as live. The test stands between the
  // page and the backend, in the JSON form: it ends the quotes subscription as the backend would
  // end one that failed, and holds the page's next question back until it has looked.
  let quotesId = 0
  let end = false
  let ended = 0
  let passing = false
  let forward: (data: string) => void = () => undefined
  const held: string[] = []
  await page.routeWebSocket(/\/api\/ws$/, (ws) => {
    const server = ws.connectToServer()
    forward = (data) => server.send(data)
    ws.onMessage((data) => {
      const message = JSON.parse(String(data))
      if (message.subscribe?.quotes) quotesId = message.subscribe.id
      if (ended && !passing) held.push(String(data))
      else server.send(data)
    })
    server.onMessage((data) => {
      const message = JSON.parse(String(data))
      if (end && !ended && message.id === quotesId) {
        ended = message.id
        const refused = { kind: 'REFUSAL_KIND_FAILED', reason: 'ended by the test' }
        ws.send(JSON.stringify({ id: ended, refused }))
      } else if (message.id !== ended) {
        ws.send(data) // the backend goes on under the ended number; the page hears none of it
      }
    })
  })
  await logIn(page, '/?wire=json#/status')
  const spy = quoteRow(page, 'SPY')
  await expect(spy).toHaveAttribute('data-state', 'live')

  end = true
  await expect(spy).toHaveAttribute('data-state', 'stale')
  await expect(spy.locator('[data-col=state]')).toHaveText('stale')
  await expect(page.getByTestId('quotes-refused')).toHaveText(
    'Failed, asked again: ended by the test',
  )
  // The page asks again by itself, 2 s later, under a new number.
  await expect.poll(() => held.length).toBe(1)
  expect(JSON.parse(held[0]).subscribe.id).toBeGreaterThan(ended)
  passing = true
  for (const data of held.splice(0)) forward(data)
  await expect(spy).toHaveAttribute('data-state', 'live')
  await expect(page.getByTestId('quotes-refused')).toHaveCount(0)
})

// WP-1.4D, decision 7: a hidden page gives up what it shows. The backend of the suite ends the
// subscriptions 2 s after the page said so (`hidden_s`; 10 s by default). No engine here can hide
// its page, so the page is made to say that it is hidden, and the browser's own event is sent.
test('a hidden page gives up its quotes, and has them again when it is shown', async ({
  page,
  control,
}) => {
  await logIn(page)
  const spy = quoteRow(page, 'SPY')
  await expect(spy).toHaveAttribute('data-state', 'live')
  await expect(page.getByTestId('connections-opened')).toHaveText('1')
  await hide(page, true)
  // The backend ended the subscription: its values are no longer current. No refusal is shown,
  // and the connection and the status go on.
  await expect(spy).toHaveAttribute('data-state', 'stale')
  await expect(page.getByTestId('quotes-refused')).toHaveCount(0)
  await expect(page.getByTestId('status-connection')).toHaveText('Backend ok')

  await hide(page, false)
  await expect(spy).toHaveAttribute('data-state', 'live')
  await control.quote('SPY', 333.33, 333.35)
  await expect(spy.locator('[data-col=bid]')).toHaveText('333.33')
  await expect(page.getByTestId('connections-opened')).toHaveText('1') // the same connection
})
