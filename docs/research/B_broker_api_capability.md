# Research B: Tastytrade API capability

Live read-only probe on 2026-11-19, 19:17 ET (market closed), production API, one call per
second, with the personal OAuth grant used by `streamer`. One run, one evening. Everything
here is measured unless marked otherwise.

Not tested: regular-hours behaviour, REST rate limits, futures streaming symbols, candles of
expired contracts, origins other than `http://localhost:5173`.

## 1. Authentication

- `POST /oauth/token` with the refresh token and client secret returns an access token valid
  for 900 s and an `id_token`.
- The access token is a JWT. Its `scope` claim is `read openid accounts:<acct>:owner`.
  **The existing grant is read-only**: there is no `trade` scope, so the application cannot
  send an order with these credentials.
- The streaming token from `GET /api-quote-tokens` is valid for 24 h, level `api`.

## 2. Browser access

| Request | Result |
|---|---|
| `GET /market-metrics` with a valid token, no `Origin` header | 200 |
| The same request with `Origin: http://localhost:5173` | **403** |
| `OPTIONS /market-metrics` preflight from that origin | 403 |
| `OPTIONS /oauth/token` preflight from that origin | 204 |
| DXLink websocket with that `Origin` | accepted |

The REST API refused a request that carried a browser origin, although the response headers
advertise `access-control-allow-origin: *`. The streaming websocket did not object.

**Consequence:** REST calls must go through the backend. A browser-only application is not
possible with this origin; other origins were not tried.

## 3. REST content

| Endpoint | What it gives |
|---|---|
| `/market-metrics?symbols=` | IV index, IV rank (three variants), IV percentile, 5-day IV change, IV per expiration (24 for the first symbol), HV 30/60/90, IV minus HV, liquidity rating/rank/value, beta, 3-month correlation to SPY, dividend dates and amounts, earnings date with time of day and estimate flag, market cap, sector, industry, borrow rate |
| `/market-data/by-type` | Snapshot quote per symbol: bid, ask, mid, mark, last, open, day high/low, previous close, year high/low, halt state |
| `/option-chains/{u}/nested` | Roots, expirations (type, date, DTE, settlement), strikes with OCC and streamer symbols, tick sizes, deliverables |
| `/instruments/equity-options/{occ}` | Exercise style, `expires-at`, `stops-trading-at`, settlement type |
| `/futures-option-chains/ES/nested` | 22 futures; 54 option expirations with their own underlying future, exercise style, `cash-settled`, `notional-value`, `display-factor`, `strike-factor` |
| `/accounts/{a}/positions` | 23 fields: symbol, quantity and direction, average open price, close price, multiplier, realized day gain. **No mark and no Greeks**; those come from the stream |
| `/accounts/{a}/transactions` | Fills with fees, commission, order id, execution time: enough for a trade journal |
| `/watchlists`, `/public-watchlists` | Own lists and 65 public lists |
| `/market-time/equities/sessions/current` | Session open, close, extended close, next and previous session, state |

`/market-metrics` is a ready pre-filter for scanners.

## 4. Chain sizes

| Underlying | Contracts | Detail |
|---|---|---|
| SPY | 12,326 | 32 expirations, up to 792 DTE |
| SPX | 31,158 | SPXW 20,408 (39 expirations); SPX 10,058 (20 expirations, AM-settled, up to 1,855 DTE); SPXO 692 |
| ES options | 20,282 | 54 expirations |

A full SPX chain exceeds the 25,000-subscription session cap with a single event type.
Chain views must subscribe by expiration and strike window.

## 5. Streaming events (default field lists)

| Event | Fields of use |
|---|---|
| Quote | bid/ask price, size, exchange code |
| Trade | price, size, change, day volume, day turnover, extended-hours flag |
| Summary | day open/high/low/close, previous close, previous day volume, **openInterest** |
| Greeks | price, volatility, delta, gamma, theta, rho, vega |
| TheoPrice | price, underlyingPrice, delta, gamma, dividend, interest (both 0.0 on the sample) |
| Profile | description, trading status, halt times, 52-week high/low, beta, ex-dividend amount and day, shares |
| TimeAndSale | price, size, bid and ask at the trade, sale conditions, **aggressorSide**, spreadLeg |
| Candle | open, high, low, close, volume, vwap, bidVolume, askVolume, **impVolatility**, openInterest |

- The server granted the requested aggregation period (0.5 s).
- No `Underlying`, `Series` or `TradeETH` event arrived in 12 s for SPY, SPX or the option.
- SPX delivers Quote and Trade without sizes; its Quote was 7113.84 / 7226.78 after hours, so
  an index quote is not a usable price. Use Trade.
- The stream Greeks carry no vanna, charm or volga.

## 6. Candle history depth

All subscribed from time 0.

| Symbol and period | Candles | First candle | Limit |
|---|---|---|---|
| `SPY{=d}` | 8,001 | 1995-02-06 | 8,000 candles |
| `SPX{=d}` | 8,001 | 1995-02-07 | 8,000 candles |
| `SPY{=h}` | 4,748 | 2026-02-08 | about 9 months |
| `SPY{=15m}` | 6,025 | 2026-08-22 | about 90 days |
| `SPY{=15m,tho=true}` | 1,639 | 2026-08-22 | about 90 days |
| `SPX{=15m}` | 1,829 | 2026-08-22 | about 90 days |
| `SPY{=m}` | 8,001 | 2026-10-08 | 8,000 candles. **Corrected 2026-11-22:** that is about 6 trading days on the 24-hour feed; the first date here came from a stray event. See the addendum |

Option contracts (SPY puts at the money, 29, 35 and 393 DTE):

| Period | Result |
|---|---|
| `{=d}` | 0 or 1 candle: **no daily history for a contract** |
| `{=15m}` | 72 to 437 candles since 2026-08-22: only bars with trades, so sparse |
| `{=m}` | 73 to 757 candles since 2026-10-08, sparse |
| `{=15m,price=mark}` | about 350 candles since 2026-11-06: continuous, but **two weeks only** |
| `{=d,price=mark}` | nothing |

**Consequences:**

- The 1-day chart is fully served by the broker (31 years).
- The 15-minute chart gets about 90 days from the broker. Anything longer comes from the
  local underlying store or from what the backend records.
- Option price charts from the broker are either sparse (trades) or two weeks deep (mark).
  A useful option or position chart needs the local store or own recording.

## 7. Published limits (from the documentation, not measured)

5 concurrent streaming sessions; 25,000 subscriptions per session; 10,000 subscription
changes per minute; 100 candle subscriptions.

## Addendum 2026-11-22: implied volatility on candles, backtester API, margin dry-run

One more read-only run, on a Sunday.

**`impVolatility` on underlying candles.** Daily candles subscribed from time 0:

| Symbol | Daily candles | With IV | First IV | Holes after the first IV |
|---|---|---|---|---|
| SPX | 8,000 | 2,519 | 2016-11-14 | none |
| SPY | 8,000 | 2,362 | 2016-11-14 | 2022-12-30 to 2023-08-11; 2025-10-20 to 22 |
| AAPL | 8,000 | 2,362 | 2016-11-14 | 157 days (not located; same count as SPY) |
| IWM | 6,658 | 2,315 | 2016-11-14 | 2022-12-30 to 2023-10-20 with two days present; 2025-10-20 to 22 |
| GDX | 5,156 | 2,362 | 2016-11-14 | 2022-12-30 to 2023-08-11; 2025-10-20 to 22 |
| SLV | 5,173 | 2,503 | 2016-11-14 | several short ones in 2023; 2025-10-20 to 22 |
| SOFI | 1,376 | 1,321 | 2021-06-02 | 2023-08-14 to 2023-10-20 and shorter ones |

- Values are plausible: SPY 0.81 on 2020-03-16, 0.39 on 2018-02-05.
- Hourly SPY candles carry the value too (4,723 of 4,748 since 2026-02-10).
- The daily value of 2026-11-20 (0.354) equals the after-hours hourly values; the last
  regular-hours hour showed 0.390.
- Against the `volcalc` lake's 30-day at-the-money IV the broker value is 2 to 5 vol points
  higher. The table is in the product definition, section 6.5.
- The definition of the value is not documented by Tastytrade; the docs defer to dxFeed.

**Backtester API** (from the developer docs, not called): host
`backtester.vast.tastyworks.com`; `POST /backtests`, `GET /backtests/{id}`, `/logs`,
`/cancel`, `GET /available-dates`, `POST /simulate-trade`. Responses hold trials and snapshots
with P/L and the underlying price; a simulated trade returns price and delta of the given
legs. No IV, IV rank or per-contract series. The required scope, the symbol list, the
resolution and the limits are not stated.

**Margin** (from the docs, not called): `GET /margin/accounts/{account}/requirements` for the
current state, `POST /margin/accounts/{account}/dry-run` for a hypothetical order without
placing it. The scope needed for the dry-run is not stated. Not tried (decision of
2026-11-22).

**Official MCP server** (from the docs): `github.com/tastytrade/tastytrade-mcp`, self-hosted,
84 tools, resources and prompts; `TASTYTRADE_READ_ONLY=1` withholds and refuses the 14 write
tools.

**Candle depth and alignment per resolution** (SPY, measured 2026-11-22):

- 1 minute and 5 minutes are limited to 8,000 candles: about 6 and 28 trading days on the
  24-hour feed. 15 and 30 minutes reach back about 90 days, 1 hour and 4 hours about 9 months,
  weekly and monthly to 1993.
- The intraday feed runs around the clock on weekdays (96 15-minute bars a day).
- 1-hour bars start on the hour. 4-hour bars are aligned to UTC. Daily, weekly and monthly
  bars are stamped at midnight UTC of the day, the Monday and the first of the month.
- `a=s` aligns bars to the session open (09:30, 10:30…) and delivers the regular session only.
- The table and the consequences are in `C_charting.md`, section 11.


## Addendum 2026-11-22 (WP-0.3): the REST client with the read-only grant

One run of `backend/tools/broker_check.py` on Sunday 2026-11-22, evening, market closed.
Production API, one request per second, 10 requests: one token renewal and nine reads. All
measured.

- Every read on the client's allow-list answered 200 with the existing grant. Its scopes
  were `read openid accounts:<acct>:owner`, as in section 1. No 429 at one request per
  second (BRK-07).
- Paths that were accepted:
  - futures symbols without the leading slash (`/instruments/futures/ESM7`,
    `/futures-option-chains/ES/nested`);
  - a future-option symbol percent-encoded as one segment (`./ESH7 E4BZ6 261222C6550`);
  - an OCC symbol with its spaces encoded.
- Quote token: level `api`. The address host is `tasty-openapi-dxlink-md-ws.dxfeed.com`. The
  keys of the response were not compared, so whether it states an expiry was not seen.
- Keys compared with the fake broker:
  - The SPY chain and the equity option are equal key for key.
  - The live documents carry more keys than the fake. Equities: aggregated trading sessions,
    cusip, instrument sub-type. Futures: exchange data, roll rules, cut-off times. Metrics:
    a 15-day IV index, earnings per share, P/E, liquidity running state.
  - The fake had three keys that the live documents lack. They were removed: tick sizes on
    SPX, `roll-target-symbol` on a future, and `dividend-updated-at` in the metrics.
  - Two keys of the futures chain were missing from the fake and were added:
    `futures[].streamer-symbol` and `expirations[].cash-settled`.
- Instants are written as `2026-12-24T18:15:00.000+00:00`.
- The SPY weekly of Christmas week falls on Thursday 24 December, with `expires-at` at
  18:15 UTC (13:15 ET). That is the early close plus 15 minutes, as 16:15 is on a normal day.
- ES options have weeklies on other weekdays than Friday too, for example root `E4B` on a
  Tuesday.
- The list of futures in the futures chain is not in date order. The first entry was `/ESM7`.
- Units of the SPY metrics:
  - Fractions: the IV index (0.395), its 5-day change (0.209) and the percentile.
  - Percent: the 30-day IV (33.53), HV 30 (24.07) and IV minus HV (9.46).
  - **The IV index rank was above 1**: 1.443 in the main and the `tos` field, 1.0 in the
    `tw` field. A typed model must not assume that a rank lies between 0 and 1.
  - The first entry of the IV list per expiration had no `implied-volatility` value. It was
    dated 2026-11-20, two days earlier.
  - SPY's `dividend-rate-per-share` and `dividend-yield` were 0.0.


## Addendum 2026-11-23 (WP-0.4): the streaming session

One run of `backend/tools/stream_check.py` on Sunday 2026-11-22, 18:55 New York (2026-11-23
in UTC), market closed. Production API, one session, 9 subscriptions, 88 seconds. All
measured, on one run.

- **The quote-token response states its expiry.** Its keys are `dxlink-url`, `expires-at`,
  `issued-at`, `level` and `token`. This closes the open point of the WP-0.3 addendum.
- The session opened with the sequence of the client: SETUP, AUTH after the first
  `UNAUTHORIZED`, one channel per event type, the compact format.
- The server granted the aggregation period asked, 0.5 s, on every channel.
- The server accepted the field lists as asked for all six event types, Candle included, and
  kept their order.
- Every subscription delivered its current value at once on a closed market: Quote, Trade,
  Summary and Profile of SPY, Quote and Trade of SPX, Quote and Greeks of one SPY option.
- **A candle snapshot** (`SPY{=d}` from ten days back) came in one message, newest first.
  The first event carried the flag 4 (snapshot begin). The last event carried 10: snapshot
  end and remove. So the last event of a snapshot is a marker, not a bar. Its other values
  were not looked at.
- The SPX quote sizes arrive as text (`NaN`), as section 5 says.
- **Removal:** after `remove` of the SPY quote no SPY quote came in 13 s. On a closed market
  none would have come anyway, so this shows only that the server accepts the message. After
  the reconnect the removed pair was not subscribed again and stayed silent.
- **Forced drop:** the tool closed its own socket. The server answered with close code 1000.
  The session was authorized again 1.08 s after the close, and the first data came 1.34 s
  after it (`docs/measurements.md`). The gap item named the last batch before the drop.
- No rate error, no parse error and no error message from the server.

Not tested: regular hours; removal on a ticking symbol; the subscription cap; the change
limit; a stall; a token that expires during a session. All are for WP-0.9.

## Addendum 2026-11-23 (WP-0.4, after the rework): the session without a subscription set

One run of `backend/tools/stream_check.py` on Monday 2026-11-23, 16:28 New York, in the late
session. Production API, one session, 9 subscriptions, 87 seconds. All measured, on one run.

- **All six channels opened at once.** The session asks for the six channels right after
  the authorization and sets each one up. It was `connected` 1.15 s after `connecting`.
- The server granted 0.5 s and accepted the six field lists as asked, in their order.
  Every one of the six channels had a subscription in this run. Whether the server states a
  field list before the first subscription of a channel was not looked at.
- **Removal on a ticking symbol.** SPY sent 37 quotes in the 32 s before the removal and
  none in the 13 s after it. In regular hours this is still to be seen (WP-0.9).
- **The marker that ends a candle snapshot** (flags 10) has a time and no prices. The
  snapshot of `SPY{=d}` from ten days back had 7 events: 6 bars and the marker, newest
  first.
- **After a forced drop the new session is empty.** The tool closed its own socket (close
  code 1000). The session was connected again 1.64 s later and held nothing. The tool sent
  its 8 subscriptions again itself, and the first data came 1.78 s after the close.
- The SPX quote sizes, text on the wire, arrive in the application as NaN.
- No rate error, no parse error and no error message from the server.

Not tested: the subscription manager against the live server (the tool talks to the session
alone); regular hours; the subscription cap; the change limit; a stall. All are for WP-0.9.

## Addendum 2026-11-24: what the owner's streamer dumps show about the events

Read on 2026-11-24: the dumps the owner's `streamer` wrote on six trading days, 2026-11-16
to 2026-11-23. They hold SPXW options with 0 DTE (Quote, Greeks, Summary) and the candles
`SPX{=s}` and `SPX{=m}`. They are not DXLink messages: each event went through the
streamer and is written with its field names. Today's DXLink sends the compact format only.
Only counts and value types were taken, no prices. All measured.

**Candles** (every candle event of the six days, 423,183 in all):

- **Every event has a time**, the markers included. None was 0 or missing.
- The flags seen: 0 (plain), 4 (snapshot begin), 1 (transaction pending) and 18 (snapshot
  snip with remove). The flags 8 and 10 (snapshot end) did not occur.
- **A history asked from the start is cut at 8,000 bars** and ends differently from the one
  of the WP-0.4 live check. The first event has the flag 4. 8,000 bars follow, newest first.
  The last event has the flags 18, no prices, a count of 0, and a time at a midnight before
  the oldest bar: about 3 days before it for `SPX{=s}`, about 16 days for `SPX{=m}`
  (2026-11-23). The rule behind that midnight is not known.
- So a snapshot ends in one of two ways: "snapshot end" with remove (10) when the history
  is complete from the start asked for (seen live 2026-11-23), "snapshot snip" with remove
  (18) when it was cut. *Narrowed 2026-12-25: one history that was cut ended with 10.*
- **The snip marker comes again during the day.** An update of the bar in progress carries
  the flag 1, and the next event of the symbol is the marker with the flags 18 and the
  same time as before. Per day between 1 and 7,907 such pairs.
- On these index candles volume, VWAP, bid and ask volume and open interest are always
  NaN, written as text. The implied volatility is present on about half of the events.

**Quotes, Greeks and Summary** (the first three million lines of 2026-11-23):

- Quote of an SPXW option: the bid time, the ask time, the event time and the sequence
  are always 0. A size is a number or the text `NaN`: 5.0% of the bid sizes and 1.0% of the
  ask sizes were `NaN`. The ask's exchange code was empty on exactly those events; the
  bid's was empty on 0.6% of the events.
- Greeks: the time is always present; the flags are 0.
- Summary: the day's open, high and low are `NaN` on 15% of the events; the day's close is
  always `NaN` during the day; the previous close is `NaN` on 6.5%. The open interest is a
  whole number.
- Trade and Profile do not occur: the streamer does not subscribe them.

**Consequences taken on 2026-11-24:** a candle's time is always present in the application's
record, and an event without one is ignored and counted. The end of a snapshot is read from
either flag. The fake sends the snip marker when it cuts a history at 8,000 bars.

Not looked at: the order of the fields on the wire (the dumps are not wire data); whether
the time of the "snapshot end" marker is the start asked for; other symbols than SPX and
SPXW.

## Addendum 2026-11-24 (WP-0.5): what the owner's captures and dumps show about instruments and quotes

Read on 2026-11-24, counts and value types only. Two sources, both the owner's:
`tt` captures of 2026-11-11 to 2026-11-19 (133 of them hold the documents; stocks, ETFs, SPX, XSP)
and the streamer dump of 2026-11-23 (the first three million lines, 2,895,906 quotes of SPXW
options).

**Quotes.**

- **A missing bid arrives as price 0 with size `NaN`:** 133,773 times. A bid of 0 never came with
  a numeric size. No price of `NaN` came, and no infinity. No ask came as 0. (MKT-07)
- A price with a size of `NaN` occurs: 10,371 bids and 30,269 asks. What it means is not known.
- **Consecutive quotes of a symbol are never identical** (0.00% of 2,893,802). In 29.7% the bid and
  the ask are the same and only sizes moved.

**Instruments and chains.**

- **`expires-at` is not the settlement instant of a stock or ETF option.** For AAPL, AMD, GLD,
  NVDA, QQQ, SPY and TSLA it is 16:15 New York and equals `stops-trading-at` (13:15 on an early
  close: GLD and SPY). For SPXW and XSP both are 16:00. The streamer dump shows 13:00 for SPXW on
  2026-11-27. `tt` measured that the platform counts to 16:00 for SPY (its ticket notes of
  2026-11-16).
- The nested chain states no exercise style and no instant of expiry. A contract read alone does:
  `exercise-style` American for stocks and ETFs, European for SPXW and XSP.
- `active` is false for SPX and XSP.
- The deliverable of an index option is of the type `Cash`, amount `0.0`, without symbol and
  without instrument type. `market-time-instrument-collection` is "Cash Settled Equity Option"
  for stock options too.
- `option-tick-sizes` of AAPL, AMD, GLD, NVDA and TSLA: 0.01 below 3 and 0.05 above. SPY and QQQ:
  0.01. `tick-sizes` is absent for the indexes.
- SPX lists three roots in the chain: SPXW, SPXO, SPX, in this order. `expiration-type` seen in the
  streamer's instrument lines: Weekly, End-Of-Month, and Regular and Quarterly in the captures.

Not looked at: whether a price without a size is usable; AM-settled contracts (seen in the run
below); prices of any kind.

## Addendum 2026-11-24 (WP-0.5, live): the documents against the instrument model

One run of `backend/tools/broker_check.py` on Monday 2026-11-23, 18:03 New York (23:03 UTC), after the
close. Production API, one request per second, 13 requests, one token renewal. All measured, on
one run. Load average 1.85, 1.93, 8.45 before and 1.74, 1.90, 8.32 after. No 429.

- **SPY, SPX and /ES parsed into the model:** 31 expirations of SPY (12,478 contracts); SPXW 39
  (23,104), SPXO 2 (862) and SPX 19 (9,392); all 54 of the /ES options, each with its own future.
- **SPXO is AM-settled and weekly,** European, cash settled, multiplier 100. Two expirations.
  **SPX is AM-settled and monthly** (19 expirations, all `Regular`).
- **An AM-settled option:** `expires-at` is 09:30 New York on the expiration date, and
  `stops-trading-at` is the afternoon before: 16:15 for SPX, 16:00 for SPXO.
- SPXW has no `Regular` expirations: 31 Weekly, 4 End-Of-Month, 4 Quarterly. SPY has Regular,
  Weekly and Quarterly.
- **Dollars per point of /ES: 50,** from the future and from its options
  (notional-value / display-factor). `strike-factor` is 1.0 for all 54 expirations.
- The /ES chain has one option-chains item, with the style American for all 54. Weekly E-mini
  options are European as far as is known outside the API; no weekly contract was read alone,
  so the chain's style is not confirmed for them. The quarterly is `Regular` and
  AM-settled, the weeklies `Weekly`, EW `End-Of-Month`.
- Ticks of /ES options have four steps: 0.05 below 5, 0.1 below 20, 0.25 below 100, 0.5 above.
- **One document was refused by the parser:** a future option read alone has a `settlement-type`
  that is neither AM nor PM. The value was not looked at. The document has
  `future-option-product.is-am-settled`. The parser reads that key since then; a second run
  confirmed it, below.
- `active` is false for SPX and true for SPY, as in the captures.
- Keys only in the live documents, beyond the list of the WP-0.3 addendum: `roll-target-symbol`
  on /ESZ6. The WP-0.3 check had read /ESM7, which lacks it, so the key is optional. Nothing
  reads it.

Not tested: other products than ES; a contract whose exercise style differs inside a root; the SPX
chain timed.

**Second run, Tuesday 2026-11-24,** 05:48 New York (10:48 UTC), before the open. Again 13 requests at
one per second, one token renewal, no 429 and no failed read. Load average 2.12, 1.62, 1.63 before
and 2.25, 1.67, 1.64 after.

- **The future option read alone now parses.** One contract of the root E2C, a Wednesday weekly
  expiring 2026-12-09: `settlement-type` is `Future`, `is-am-settled` is false. The record equals the
  one of the chain in every field.
- **Its own document says `American` too.** So the broker states American for a weekly both in the
  chain and in the contract. **Documents of the exchange say otherwise:** the weeklies and the
  end-of-month options on E-mini S&P 500 futures are European, the ES quarterlies American, and
  there are European quarterlies with PM settlement (code EYC). Sources, web search of 2026-11-24,
  excerpts only, the current rulebook was not read: CME rulebook chapter 358A; CFTC filings of CME
  from 2016 and 2022 (files `ptc091016cmedcm004`, `ptc041122cmedcm001`, `ptc122122cmedcm001`).
- The counts follow the calendar: SPY 31 expirations (12,538 contracts), SPXW 38 (22,546), SPXO 2
  (862), SPX 19 (9,392), /ES 53, all parsed. `strike-factor` is 1.0 for all 53.
- In the documents compared, the fake has no key that the live one lacks.

Not tested in either run: a future option with `is-am-settled` true (the quarterly), read alone.

## Addendum 2026-11-25 (WP-0.6): sessions in the broker's candles, and the FRED check

**The sessions,** read from the chart prototype's local candles of SPY (git-ignored, downloaded
2026-11-22): 6,122 bars of 15 minutes and 3,071 of 30 minutes from 2026-08-23 to 2026-11-20, and 8,000
of 5 minutes from 2026-10-13. Counts only. All measured, on these files.

- The calendar of the application places all 17,193 bars in a session. None lies outside.
- Each of the 64 trading days has bars in all four sessions and in every hour of its 24. The 15-minute
  file has 1,664 bars in the regular session, which is 26 for each day. (The 5-minute file begins
  inside a day.)
- The week runs from Sunday 20:00 to Friday 20:00, New York time. The last bar of every Friday starts
  before 20:00, and the first bar of every Sunday at or after it.
- **A holiday has no overnight session before it.** Labor Day, Monday 2026-09-07: no bar from Friday
  2026-09-04 20:00 to Monday 20:00. So the overnight session belongs to the trading day after it. One
  holiday was in the range, and no early close.

Not seen: an early close (the next are 2026-11-27 and 2026-12-24); futures; anything after the
exchanges start their overnight sessions on 2026-12-06.

**FRED,** one run of `backend/tools/rates_check.py`, 2026-11-24, 17:40 New York. Public, without a key;
no broker call. All six series answered (SOFR, DTB3, DGS1MO, DGS3MO, DGS6MO, DGS1), 2,158 to 2,223
values each. The latest value of every series was of the day before, 2026-11-23. The history begins
2018-01-02, and 2018-04-03 for SOFR. One more request some ten minutes later, for DGS1 through the same
client, was answered in 0.1 s: the first column is `observation_date`, 97 days are blank and none has a
dot. Between the two, two requests of `curl` for DGS1 from another start date failed: an HTTP/2 stream
error, and a timeout of 30 s over HTTP/1.1. Whether the client or the start date made the difference
was not looked at. Not tested: a refusal with a status code, and repeated complete downloads.

## Addendum 2026-11-27 (WP-0.9): REST limits, more documents, and what the broker publishes

**Owner decisions of 2026-11-27** (requirements, section 3): no request and no subscription goes past
a published limit. There is no probe of the subscription cap, of the change limit or of a sixth
session, and no burst of REST requests. What the limits are is read from the broker's documentation
and the response headers.

**The broker's documentation, read 2026-11-27** (web, no broker call):

- From Tastytrade's guide "Rate limits and backoff" (`developer.tastytrade.com/docs/guides/rate-limits-and-backoff/`)
  and its streaming concepts page:
  - The streamer's limits: 5 concurrent sessions, 25,000 subscriptions per session, 100 each for
    Candle, Order and Series, and 10,000 subscription changes per minute.
  - The 5 sessions are "per set of credentials", and the 25,000 are "per session".
  - The pages do not define the unit of a subscription: a symbol, or a symbol and an event type.
  - "Exceeding them fails rather than throttles." How the failure is reported is not stated.
- REST:
  - There are no published numbers. The broker throttles at "reasonable thresholds".
  - A 429 carries "no rate-limit headers", so the bare status is "the only signal".
  - The guide asks for exponential back-off with jitter and a capped number of attempts, which is
    what the client does (BRK-04).
  - `market-data/by-type` takes up to 100 symbols (not on the allow-list).
  - Too many failed logins block the IP address for about 8 hours (the token endpoint).
- dxFeed's DXLink protocol (`github.com/dxFeed/dxLink`, `dxlink-specification/asyncapi.yml`):
  - An `ERROR` message has `channel`, `type`, `error` and `message`.
  - The codes are `UNSUPPORTED_PROTOCOL`, `TIMEOUT`, `UNAUTHORIZED`, `INVALID_MESSAGE`, `BAD_ACTION`
    and `UNKNOWN`. The message is "for informational purposes only".
  - **No code or text is given for a subscription cap or a change rate.** Tastytrade's own
    streaming AsyncAPI lists no `ERROR` message at all.
  - So the word "rate" that the session looks for in an error's text (`dxlink.py`) is not
    confirmed by any document. It was never seen live either (requirements, section 3, the
    decision of 2026-11-27; plan section 8).

**One run of `backend/tools/broker_check.py`,** Friday 2026-11-27, 08:05 New York (13:05 UTC),
before the open on the half day after Thanksgiving.
- Production API, one request per second, 18 requests with one token renewal. All answered 200; no 429.
- Load average 21.12, 22.57, 21.45 before and 24.16, 23.16, 21.69 after.
- All measured, on one run.

- **No response header states a limit.** The names seen on all 18 answers were the CORS headers,
  `cache-control`, `connection`, `content-encoding`, `content-length`, `content-type`, `date`,
  `expires`, `pragma`, `referrer-policy`, `set-cookie`, `strict-transport-security`,
  `transfer-encoding`, `vary`, `x-amz-cf-id`, `x-amz-cf-pop`, `x-content-type-options`,
  `x-frame-options`, `x-request-id` and `x-xss-protection`. None names a rate, a limit or a retry.
  That agrees with the guide.
- **The metrics of 50 symbols came in one request,** one document per symbol, none missing. This is
  the client's batch (`METRICS_BATCH`), tried for the first time.
- **An AM-settled /ES quarterly, read alone** (root ES, expiring 2027-03-19):
  - `settlement-type` is `Future`, `future-option-product.is-am-settled` is true, and
    `exercise-style` is `American`.
  - The model reads it as AM, with `expires-at` 09:30 New York, and the record equals the one of
    the chain.
  - The /ES chain has 5 AM-settled expirations, all of the root ES.
- **Three more futures products** parse into the model, with nothing left out. Each has a strike
  factor of 1.0 on every expiration, and the broker states American for all of them:

  | Product | Expirations | Dollars per point of the options |
  |---|---|---|
  | /NQ | 25 | 20 |
  | /CL | 25 | 1,000 |
  | /GC | 44 | 100 |

  The roots are many. /NQ and /CL each have a Regular root (NQ AM-settled, LO PM-settled) and
  weekly roots; /NQ also has an end-of-month root.
- The counts of the day: SPY 32 expirations (12,726 contracts); SPXW 39 (22,042), SPXO 2 (862) and
  SPX 19 (9,392); /ES 53, all with strike factor 1.0.

**Exercise style within a root,** read offline from the owner's `tt` captures (174 documents of
single contracts of 9 roots, 2026-11-11 to 2026-11-19; counts only):

- Every root has one style:
  - American for AAPL, AMD, GLD, NVDA, QQQ, SPY and TSLA;
  - European for SPXW and XSP.
- The 133 expirations of the captures' expiry table agree.
- So the assumption of `Instruments.exercise`, one style per equity root, held on everything read.
  Futures were not in the captures.

**The stream in regular hours, the session alone:** one run of `backend/tools/stream_check.py`,
2026-11-27, 09:35 New York.
- One session, 9 pairs, 87 s. Load average 17.46, 17.56, 18.52 before and 18.79, 18.06, 18.62 after.
- No parse error, no ignored event, no error message. All measured, on one run.

- The server granted 0.5 s and accepted the six field lists as asked, as in the late session.
- **The server states no field list before the first subscription.** Right after the six channels
  were open, no channel had one. The session needs a list only before the first data, so this
  costs nothing.
- **Removal on a ticking symbol in regular hours works.** No SPY quote came in the 55 s after its
  removal; before it, SPY sent 61 quotes in about 32 s.
- **A pair's quotes come at most every 0.5 s.** 61 quotes in 32 s is about two a second, the
  aggregation period. Seen for one pair, and again for 2,008 pairs below.
- A forced drop came back as in the late session: connected and empty 1.56 s after the close, first
  data at 1.70 s (`docs/measurements.md`).
- The daily candle of SPY sent 181 events in the run: the snapshot of 8 (7 bars and the marker), then
  updates of the day's bar.

**The backend on the live broker, a rehearsal of the day run:** `backend/tools/live_day.py`,
2026-11-27, 10:00 to 13:30 New York.
- One session, with the demand of the tool's consumer only: 2,008 pairs.
  - Quote, Trade, Summary and Profile of SPY and SPX.
  - Quote and Greeks of 1,000 options near the money: SPY 2026-11-27 and 2026-11-30, and SPXW
    2026-11-27, which expired at the early close.
- The machine was loaded (load average up to 91), so its timings are not measurements. The figures
  are in `docs/measurements.md`. Counts and states measured, on one run.

- **The subscription manager against the live server, for the first time.**
  - It sent the 2,008 pairs in 12.7 s at its pace of 150 a second.
  - It filled the session again after each of two forced drops, in 14.0 s and 14.7 s. Granted, sent
    and subscribed were 2,008 after each.
  - No rate error, no cap refusal, no failure. Of the change limit, 2,008 changes in 13 s is the most
    that was asked.
- **Removal through the manager in regular hours:** with the SPY quote out of the demand, no SPY
  quote came in 60 s. Taken in again, 20 came in 10 s.
- **No batch was lost** by any reader, the market state's included (`MarketStatus.lost` stayed 0).
  The queue of 2,000 batches was far from full: about 8 batches a second came, and the wait of the
  slowest batch was 17 ms.
- **No stall,** and no loss other than the two forced. Since there was none, whether the feed should
  subscribe again after a loss (decided 2026-11-24) did not arise.
- **Rates of a thin day:** about 470 events a second at the median and 590 at most, 97% of them
  quotes, for 2,008 pairs. Each option quote is aggregated to 0.5 s, so 2,008 pairs can give at most
  about 4,000 events a second (computed, not seen).
- **The early close:** the options of SPY and SPXW were quoted until 13:15 New York, the regular
  close of 13:00 plus the 15 minutes they trade after it on any day. From 13:16 almost no option
  quote came. Trades and the broker's Greeks went on, so the stall rule did not fire.
  - The trades: SPY and SPX, 0.2 to 1.6 a second.
  - The Greeks: those of the options of 2026-11-30, about 5 a second.
- **The REST client:** one token renewal at the start. Then nothing was read for 3.5 hours, and the
  token lapsed, as built (BRK-01, renewal on demand). No 429.
- **The daily copy** of the state file was made at the start: the state file was new, made by this
  run.

Not tested here: a full day, regular-hours rates on a normal day, a stall, a 429, the late session's
end on an early close (the candle check, `stream_check.py --candles 2026-11-27`), and how the app
looked during the run.


## Addendum 2026-11-27 (WP-1.1): the dividend fields of the market metrics

No live call was made. Read: the 133 `market_metrics` documents that `tt` captured from
2026-11-11 to 2026-11-19 (AAPL 1, AMD 5, GLD 8, NVDA 11, QQQ 1, SPX 3, SPY 95, TSLA 6, XSP 3),
and the two documents (SPY, SPX) of the recording made with `tools/capture.py` on 2026-11-27.
The application's parser read all of them without an error (a one-off run, not a test of the
suite: the repository holds no market data).

- **`dividend-ex-date` is the last ex-date, not the next.** For every payer it was a past date:
  SPY 2026-09-18 in all 95 documents and again on 2026-11-27, NVDA 2026-09-10, QQQ 2026-09-21,
  AAPL 2026-11-12 in a document of 2026-11-19. Whether the field moves to a declared date
  before that date arrives was not seen: no document was taken between a declaration and its
  ex-date.
- **`dividend-rate-per-share` is the cash of that payment,** above zero for the four payers.
  `dividend-pay-date` belongs to the same payment.
- **`dividend-next-date` is not a next date.** It held 2022-12-16 for SPY, 2022-09-07 for NVDA,
  2022-12-19 for QQQ and 2022-08-05 for AAPL.
- **`annual-dividend-per-share` was 0.0 for every symbol,** payers too. There is no key for
  the payment frequency.
- **A stock or ETF that pays none** (AMD, GLD, TSLA) has `dividend-ex-date` 1970-01-01 and a
  rate of 0.0. XSP has a rate of 0.0 and no date keys at all.
- **SPX** carries dates of 2020 (`dividend-ex-date` 2020-05-30), a rate of 0.0 and no
  `dividend-updated-at`.
- **The documents do not come in the order asked for.** On 2026-11-27 the request named SPY
  and then SPX, and SPX's document came first.

**A correction to the addendum "WP-0.3".** That check printed the first document of the
answer as SPY's. With the order above it was most likely SPX's.

- "SPY's `dividend-rate-per-share` and `dividend-yield` were 0.0" is SPX's. SPY's are above
  zero.
- "`dividend-updated-at` is in the fake and not in the live documents" is true of SPX only.
  SPY and the other payers have the key. The fake has it again, for payers.
- The other values listed there as SPY's units (the IV index, its rank above 1, the 30-day
  IV, the first entry of the IV list) may be SPX's too. They are read again when WP-1.2 types
  those fields. `tools/broker_check.py` now picks each document by its symbol.

Projected from the last payment at four a year, SPY's next ex-dates are 2026-12-18,
2027-03-19, 2027-06-18, 2027-09-17 and 2027-12-17 (computed). All are third Fridays, which is
SPY's habit; the real dates are not known yet.

## Addendum 2026-11-28 (WP-1.2): earnings and the IV per expiration in the market metrics

Read on 2026-11-28 from the 133 market-metrics documents that `tt` captured from 2026-11-11 to
2026-11-19 (nine symbols: SPY, QQQ, GLD, AAPL, AMD, NVDA, TSLA, SPX, XSP). Keys, value types and
counts only; no value was kept. They are typed since WP-1.2 (`s3t.broker.tastytrade.metrics`).

- **`earnings`** is an object in 119 documents and null in 14.
  - `expected-report-date` is there in 23 of them: a date ahead of the capture in 10, a past one
    in 13 (the report before). The other 96, ETFs and indexes among them, have no date and
    `visible` false.
  - `time-of-day` is `AMC` in 18 and absent in the rest. `BMO`, the platform's other text, was
    not seen.
  - `estimated` is a boolean, false in all 119. `late-flag` is a whole number. `visible`,
    `quarter-end-date`, `actual-eps` and `consensus-estimate` are not read.
- **`option-expiration-implied-volatilities`** is a list in every document: 4,288 entries in
  all, one per expiration date and settlement type, never two alike in a document.
  - Each entry has `expiration-date`, `settlement-type` (`AM` in 66, `PM` in 4,222),
    `option-chain-type` (`Standard` in all) and `implied-volatility`.
  - There is no root key: SPX's monthly (AM) and SPXW (PM) of one date are told apart by the
    settlement type only.
  - `implied-volatility` is text; all 4,287 present values are below 3, so it is a fraction and
    not percent. One entry lacked the key.
- **On the correction above:** the IV index, its rank and the 30-day IV were not typed in
  WP-1.2, so their units were not read again. The IV per expiration is a fraction in every
  document, SPY's among them.
- **`dividend-next-date`** was a past date or today in 111 documents, before `dividend-ex-date`
  in 108 of them, and absent in 22. It stays unread.

## Addendum 2026-11-29 (WP-1.4): the IV index and the time of the IV figures in the market metrics

Read from the 173 `market_metrics.json` documents that `tt` holds now (nine symbols, captures
of 11 to 28 November 2026). Types, counts and times only; no values. No live call was made.

- **`implied-volatility-index`** is in every document, as text, and below 3 in every one: a
  fraction per year. That settles the doubt of the addendum "WP-1.1" for this key: it is a
  fraction for every symbol, not only for the one whose document was printed then.
- **`implied-volatility-updated-at`** is in every document: an instant with `Z` and
  milliseconds. It is never equal to the document's `updated-at`.
- **The broker renews its IV figures about every 30 minutes in the regular session.** The 173
  documents hold 40 distinct stamps. Their minutes of the hour are 16, 17, 19, 23, 24, 25, 26
  and 28, and 46, 49, 53, 55, 56 and 57: two clusters, half an hour apart. Between successive
  stamps of one symbol on one day lie 30 minutes (6 times), 60 (2), 90, 120, 210 (2) and 240:
  30 or a multiple, as far as the captures were apart.
- **No stamp lies outside the session.** Every one is on a weekday between 11:00 and 16:00 New
  York, also in the documents captured after the close and at a weekend, which carry a stamp of
  the session before. No stamp is of the first 90 minutes of a session: whether the broker
  renews then, the documents do not show.
- **The entries of `option-expiration-implied-volatilities` have no time of their own** (5,550
  entries, four keys each). That the document's stamp is theirs too is assumed, not shown.
- **Not measured:** a renewal seen live; how long after its stamp a new document is served.
  `tools/surface_record.py` reads the metrics every 5 minutes and records each read with its
  time, so the recordings of 2026-11-30 will show both. *They did: the next addendum.*

The application types both keys since WP-1.4 (`MarketMetrics.iv_index`, `iv_updated_at`) and
reads the metrics of an underlying with an open chain view again by the stamp
(`s3t.refdata.metrics`; requirements, section 3, "WP-1.4, part 1", item 5).

## Addendum 2026-11-30 (WP-1.4): the renewals of the IV figures, seen live

Read from the three recordings that `tools/surface_record.py` made on Monday 2026-11-30 (SPY
and AMD; 09:45 to 10:15, 12:00 to 12:30 and 15:15 to 15:45 New York; production API). Each holds
9 reads of the market metrics with the time of the read: 7 by the tool, 5 minutes apart, and 2
by its backend. The reads went through the application's parser, so the IV index and the stamp
of a live document are typed as the addendum before assumed: all 27 reads have both, for both
symbols. Times and counts only; no value was kept here. No call was made for this note.

The broker's stamps of its IV figures (`iv_updated_at`), in New York time:

| | Before the first window | 09:45 to 10:15 | 12:00 to 12:30 | 15:15 to 15:45 |
|---|---|---|---|---|
| AMD | Friday 27 Nov 12:47:56 | 09:48:33 | 11:48:34, then 12:18:33 | 14:48:37, then 15:18:37 |
| SPY | Friday 27 Nov 12:56:25 | 09:56:21 | 11:56:17, then 12:26:17 | 14:56:21, then 15:26:21 |

- **The period is 30 minutes.** Where two successive stamps of a symbol fell into one window
  they lie 29:59 or 30:00 apart (four cases). Between the windows the stamps lie whole
  multiples of 30 minutes apart, within 4 seconds.
- **Each symbol has its own minute and keeps it:** AMD at 18 and 48 past the hour, SPY at 26 and
  56, also across the weekend (Friday's 12:47 and 12:56). Both lie in the two clusters of the
  addendum before. So the next renewal of a symbol can be told from any of its stamps.
- **The stamp is the one of the IV per expiration too.** With each of the 6 new stamps the IV
  index changed and so did the IV of every expiration that the document before also had (24
  of 24, 31 of 31, 25 of 25, 34 of 34, 25 of 25, 34 of 34). In the 36 reads that brought the
  stamp of the read before, nothing changed: not the index and no IV of an expiration. This
  settles what the addendum before left as assumed, for these two symbols on this day.
- **How soon a new document is served.** AMD's three renewals were read 85, 89 and 91 seconds
  after their stamp, each at the first read after it. SPY's three were read 222 to 229 seconds
  after theirs; the read before each of them was made before the stamp, so for SPY the reads
  bound it to under 4 minutes and no closer. A document is served 91 seconds after its stamp
  at the latest in three cases of three where the reads could tell.
- **The first renewal of a day comes after the open.** At 09:45, a quarter of an hour into the
  session, both documents still had Friday's stamp. The first stamps of Monday are 09:48:33
  and 09:56:21: each symbol's first slot after 09:30. So there is no renewal before the open
  and none at a weekend, and for the first 18 to 26 minutes of the session the figures are
  those of the session before.
- **The last renewal of a day is the last slot before the close, also on a half day.** Friday
  27 November closed at 13:00, and its last stamps are 12:47:56 and 12:56:25.
- **The list of expirations is renewed with the figures.** SPY's document with Friday's stamp
  had 32 entries, while the chain read in the same minute listed 34 expirations. After the
  first renewal it had 34: 31 of the 32 were still there and 3 were new. AMD's had 25 before
  and after, 24 of them the same. Until the first renewal of a day an expiration that is new
  has no IV from the broker.
- **Not seen:** the hours between the windows (10:15 to 12:00, 12:30 to 15:15) and after
  15:45, so whether a slot is ever left out, and what the document says after the close; any
  symbol but these two; any day but this one; an index.

What it means for the application (`s3t.refdata.metrics`; nothing was changed for it):

- The period of 30 minutes and the slack of 2 hold: a read 2 minutes after a stamp was due
  would have found AMD's new document each time. For SPY the recordings do not say.
- **The rule is slow at the open.** Figures that are not renewed are asked for less and less
  often, down to every 30 minutes. A backend that ran through the night is at that pace when
  the first renewal of the day comes, and can find it up to 30 minutes late. Since a symbol
  keeps its minute, the rule could ask at the next of its slots instead: the last stamp plus a
  whole number of periods, plus the slack. Proposed, not built.
- In the first half hour of a session the platform mode's numbers rest on the figures of the
  session before, and an expiration listed anew has no POP in that mode. Each number says the
  time of the broker's figures.

## Addendum 2026-12-01 (WP-0.9, part 2): 25 hours on the live broker, and the early close in the candles

**The run of PRF-09:** `backend/tools/day_run.sh` started `tools/live_day.py` on Monday 2026-11-30 at
08:45 New York. It ran without a restart until Tuesday 09:45, 1,515 minutes.
- One session, with 2,211 pairs:
  - Quote, Trade, Summary and Profile of SPY and SPX, and Quote, Trade and Summary of the front
    /ES future;
  - Quote and Greeks of 1,100 options near the money: SPY 2026-11-30 and 2026-12-01, SPXW 2026-11-30,
    and /ES EW 2026-11-30.
- All measured, on one run. The figures are in `docs/measurements.md`.

- **The quote token ends the session 24 hours after it was issued.** At 08:45:25 on Tuesday the
  server sent `ERROR` with the code `UNAUTHORIZED` on channel 0, "Your authentication token has
  expired, reauthentication is required", then refused the session's state. The session fetched a
  new token and was connected again 2.0 s later, as built (BRK-02). The manager then sent the 2,211
  pairs again; that took about 15 s at its pace. **Nothing renews the token before that moment,** so
  a backend that runs for days loses its session once a day, at the hour it was started.
- **The server ends sessions by itself.**
  - Monday 18:07: closed without a close frame, a few minutes after the futures' daily break.
  - Tuesday 07:37: close code 1012 "Service Restart".
  - Both times the session was connected again within 1.6 s. Two losses in a day of the server's
    own, besides the token, on one day; whether that is usual was not seen.
- **No stall in 25 hours.** The stall rule asks the regular session of the stock market only, and
  the data never paused for 60 s within it.
- **No batch was lost** by any reader in 25 hours, the market state's included.
- **No rate error,** no failure, no parse error, no ignored event. Of the change limit, 2,211
  changes in about 15 s, five times, is the most that was asked.
- **The night carries little.** From 20:00 to 04:00 about 4 events a second came, nearly all from
  the /ES future and the overnight quotes of SPY. The /ES options of the run had expired at 16:00
  on Monday, so the night had none (fixed since: the run takes the first expiration after its last
  day).
- **Regular-hours rates of a normal day,** for these 2,211 pairs: about 500 events a second at the
  median, at most 658. The thin half day of 2026-11-27 gave 471 for 2,008 pairs: per pair about the
  same (0.23 events a second). Each pair is still at most two events a second, the aggregation
  period.
- **The REST client** renewed its access token twice: at the start, and when the stream needed a
  new quote token after 24 hours. No 429 in 25 hours.
- **The daily copy** of the state file was made at the start and again 24 hours and 10 minutes
  later (it is checked every 10 minutes).

**FRED refused the application's User-Agent.** Every refresh of the rates in the run failed, 16
times, with `ReadError` or `ReadTimeout`. Single requests with `curl` on 2026-11-30, 14:30 New York:
- HTTP 200 with curl's own agent, and with `python-httpx/0.28.1`;
- the stream reset at once (HTTP/2 `INTERNAL_ERROR`) with `s3t/0`, with or without
  `Accept: text/csv`, and with `s3t-rates/0.1 (FRED CSV download)`.

On 2026-11-27 the same client had been answered. The client now sends httpx's default agent
(`s3t.refdata.fred`, 2026-12-01). `tools/rates_check.py` then got all six series: 2026-12-01,
17:31 New York, six requests in 9.4 s, values up to 2026-11-30.

**The early close of 2026-11-27 and Thanksgiving in the broker's 15-minute candles:**
`tools/stream_check.py --candles`, 2026-12-01, 17:33 New York. Two runs, each one session with two
candle subscriptions and one REST request. Times only.

| Day | SPY | /ES front (/ESZ6) |
|---|---|---|
| Thu 2026-11-26, Thanksgiving | 20:00 to 23:45 | 00:00 to 12:45, then 18:00 to 23:45 |
| Fri 2026-11-27, early close | 00:00 to 16:45, no gap | 00:00 to 13:00 |

The times are the starts of the first and last bars.

- **On an early close the stock market's late session ends at 17:00,** four hours after the 13:00
  close.
- **The futures end at 13:15 on an early close,** and at 13:00 on a day the stock market is closed.
  They reopen at 18:00 for the next day.
- **A holiday has no overnight session before it:** no SPY bar from 00:00 to 04:00 on Thanksgiving.
  The overnight belongs to the trading day after it: Friday's began at 20:00 on Thursday.

All of this is what the calendar of the application says (requirements, section 3, "Sessions by
class"). Its "not verified" for the late session on an early close, and for the futures on a
holiday and an early close, is closed for these two days.

## Addendum 2026-12-03 (WP-1.4D): a removal of a pair that the session does not hold

A stated live check, read-only, 15:15 New York: one session of 48 seconds, seven subscription
messages, at most two pairs held, the trade of SPX as the control. Asked by the rule for a
subscription change that a rate error followed (requirements, section 3, "WP-1.4D, part 1").

- **The server says nothing to a removal of a pair it does not hold.** Four forms, no notice on
  any channel and no close: a quote that was never added, on a channel that held nothing; a trade
  that was never added, on the channel that held the control; a quote removed a second time, 7 s
  after the first; a quote removed in one message with a quote that was never added.
- **The other subscriptions are not disturbed:** the control sent 5 to 7 trades in every step of
  5 to 7 seconds. No event came for a pair that was never added.
- **A pair added after its removal gets its current value at once:** the first quote of AAPL came
  0.13 s after the addition, the first time and again after two removals.
- **A removed pair stops:** no quote in the 7 s after the removal, as in the addenda of WP-0.4 and
  WP-0.9 above.

Single observations of one afternoon. Not checked: a message of 100 pairs, a candle, and a
session that is at its rate limit.

## Addendum 2026-12-04 (WP-1.4F, before the study): what led to the study of the platform's stream

The start of WP-1.4F: what was found on 2026-12-03 that the API's session alone does not explain.
The sources, each named where it is used:

- **Three stated live checks** on the API's session, read-only, by one-off scripts that are not in
  the repository. Each printed counts and seconds, no value.
- **The recordings of the day** and their comparison (requirements, section 3, "The subscription
  demand by need", "Measured on 2026-12-03").
- **The owner's capture of the web platform's own stream.** The owner gave four of its messages:
  two events and two subscriptions. Nothing of the capture is in the repository. What is said of
  it here is read from those four messages and is no more than that.
- **The owner's observations of the platform's page.** They are marked as such.

### The index RUT: silent on the API's session, shown by the platform

The API's session, measured on 2026-12-03 (New York times):

| Check | Asked | Came |
|---|---|---|
| The recording `surface-20261203-1351`, 13:51, 15 minutes | Quote and Trade of `RUT` | nothing; the session stalled every 60 s |
| 14:41, one session of 60 s | Quote, Trade, Summary and Profile of `RUT` | nothing |
| the same | Trade of SPX, the control | 61 events, the first after 1.8 s |
| 14:53, one session of 60 s | the daily candle of `RUT` from the day's midnight UTC | nothing, no marker of a snapshot |
| 14:54, one session of 60 s | the daily candle of `RUT` from ten days back | nothing, no marker |
| the same | the daily candle of SPX from ten days back, the control | 68 events, 62 of the day's bar: about one a second |
| 14:58, one session of 30 s | Quote of ten options of RUTW, the next day's expiration, five strikes around the money | all ten, each with a bid and an ask, 13 to 17 events, the first after 0.1 s |

- The instrument document names `RUT` an index with the stream symbol `RUT`. The chain was read:
  33 expirations, 24 of RUTW (PM-settled) and 9 of RUT (AM-settled).
- A symbol the session knows sends its current value at once (the addendum of 2026-11-23 above).
  `RUT` sent none of five event types. So the API's session does not carry the index, while it
  carries the options on it.

The platform's stream, from the owner's four messages:

- **It asks the daily candle of the index as the checks did:** a subscription of the type
  `Candle` for the symbol `RUT{=d}` on its candle channel, with a start two years back. The
  request is not the difference.
- **It holds one such candle for the open underlying:** one message removes the candle of SPX and
  adds that of RUT.
- **A candle event of `RUT{=d}` came:** the bar of the day (its time is the day's midnight UTC),
  with four prices, the last between the low and the high, a count in the thousands, and no
  volume. The page showed a price of RUT; the close of that bar is the likely source (*corrected
  2026-12-25: its session carries the index's Trade and Summary too; the last addendum*). The order
  of the fields is read from the values: the capture's own field list was not given.
- **Quotes came compact with five values each:** the symbol, two prices and two sizes. The
  application asks twelve fields of a quote, the times among them.
- **One quote message held 25 options of 15 expirations of RUT and RUTW,** calls and puts near
  the money, one or two an expiration. That is what a list of expirations needs for a number
  per row. Whether the platform asks them for that, the subscription messages say; they were
  not given.

Not explained:

- **Why the two sessions differ.** The host of the platform's stream, what it authenticates
  with, and its rights are not known here.
- **"XCBO",** which the owner saw on the page beside RUT. It is in none of the four messages.

*Both are answered in the addendum of 2026-12-25, the first as far as a capture can.*

### Other leads of the same day

- **The broker's Greeks events are old when they come** (measured, the recordings): in rounds
  40 to 60 s apart, with an own time 9 s (AMD), 46 s (SPX) and 74 s (SPY) before the receipt at
  the median, 131 s at most. The price of an event is the mid of that time. For the study:
  whether the page shows these values as they come.
- **The broker's IV and delta of a stock or ETF option do not keep put-call parity** beyond 30
  days; those of an SPX option do (measured). The application shows own values, so its far
  expirations of a stock or ETF differ from the page (decision 10 of 2026-12-03).
- **A daily candle moves about once a second** where the session carries it (SPX, the check of
  14:54). It is a source of an index's price that the application does not use: the market
  state keeps no candle.
- **The IV of each expiration** comes to the application from the market metrics, renewed about
  every 30 minutes (the addenda of 2026-11-28 and 2026-11-30). The page shows an IV for every
  expiration (the owner's observation). Whether the two are the same figure, and whether the
  page reads its own from the stream, is not known.
- **The page seems to ask the rows in view and to let go of the others after a delay** (the
  owner's observation). The application does so since WP-1.4D, with a hold of 15 s and 10 s for
  a hidden page, both set without a measurement. The capture can say what the platform's
  delays are.

### What the study is asked

The brief is in the plan, section 4, WP-1.4F, with its rules: the capture stays outside the
repository; no token, account number or price goes into a file or a reply; the application makes
no connection to the platform's host. Its questions, with what the above adds:

- The host, the set-up and the rights of the platform's session against the API's. The capture's
  first messages hold them: the set-up of the channels and the field lists it accepts.
- Which events and fields the page asks for each thing it shows. Leads: five values a quote; one
  daily candle for the open underlying; options near the money of every expiration.
- For each, whether the API's session carries it. Known silent: every event of the index RUT.
  Never tried: an index other than SPX and RUT.
- Where "XCBO" comes from, and whether an index has another source of its price than the candle.

What the application does about an index without a price is not the study's to decide. Two ways
are noted in the plan, section 8: a price from a REST read of the broker, or the money from the
options themselves.

## Addendum 2026-12-08 (the backend session, second half): when the summary's day and open interest turn

The stated live check of SUB-06 (`backend/tools/interest_check.py`, the owner's go-ahead of
2026-12-04): one read-only stream session from 2026-12-04 16:11 to 2026-12-08 09:40 New York,
holding the Summary of 20 options (SPY and SPXW, the five strikes nearest the money on each side,
the expiration of 2026-12-14) and the Trade of SPY and SPX as a control. Every 30 minutes the 20
summaries were let go and asked again, so that a turn the feed does not push would be seen
(178 renewals). Read with `--summary`: times and counts only, by root; no figure. Measured.

- **The Summary turns its day before its open interest.** The day (`dayId`) of an SPXW option
  turned to the next trading day at 20:05:00 to 20:05:02 on the evening before (Sunday 12-06 for
  Monday, Monday 12-07 for Tuesday); that of an SPY option at 03:00:00 to 03:00:18 of the day.
  The open interest of all 20 turned at 06:30:01 to 06:30:03 on both trading days. Every turn was
  pushed: a subscription that stays sees it at once.
- **Between the two, a Summary states the new day with the figure of the day before.** 600
  events came in those hours (SPXW 440, SPY 160; 40 pushed, 560 the answers of a new
  subscription), every one with the figure of before. So the day of a Summary is not the day of its
  open interest for 3 h 30 min (SPY) to 10 h 25 min (SPXW) a night, and a subscription made then answers
  with yesterday's figure under today's day.
- **Nothing turned on Friday evening or on Saturday:** Friday's day stood until Sunday 20:05
  (SPXW) and Monday 03:00 (SPY). Nothing changed in the session, as the owner's dumps of SPXW
  showed (addendum of 2026-11-24; requirements, section 3, "WP-1.5, part 2").
- **The session was lost every evening at about 19:08 New York** (19:08:23, 19:08:44, 19:09:06,
  19:09:27 on four days in a row, about 21 s later each day), and also at 12-04 18:11, 12-07
  07:24, 09:30:07 and 09:31:32 (a session of 84 s at the open), 12-08 07:39. On Saturday 12-05
  16 attempts to connect failed, from 20:21 to 20:23 and at 20:50. Twelve sessions in all; the
  longest lasted 24.0 hours. Why the session ends at about 19:08 is not known.

**Not covered:** a holiday, a half day, the day of expiry, a stock's options, a thin name, a
futures option, a new listing, summer time (EST only), a second expiration of the same root.

**Consequences taken on 2026-12-08 (owner):** the application's rule of the day takes the figure
of a trading day from 07:45 New York (06:30 measured, an hour for a feed that might keep its time
in UTC in summer, a quarter of an hour more), and a value carries the day of its figure, never the
later day of its Summary (requirements, section 3, "The backend session, second half";
`s3t.analysis.interest`). The fake broker's Summary turns as measured.

## Addendum 2026-12-09 (the backend session, second half): a refill at 1,000 subscription changes a second

The stated live check of the faster refill (decided 2026-12-08, owner; run by the owner with
`tools/day_run.sh`): one stream session with 2,211 pairs (Quote, Trade, Summary and Profile of SPY
and SPX, of the front /ES without Profile; Quote and Greeks of 1,100 options), its socket closed
after about five minutes, and the whole set sent again on the new session at 1,000 changes a
second, in messages of 100. Measured, 2026-12-09, 09:54 New York:

- **The server took it without a "rate is too high":** 2,211 additions in 2.14 s (1,034 a
  second); every pair was held again, and the first data came 1.37 s after the drop.
- The first fill of the same session went at 150 a second: 14.13 s.
- The broker publishes a limit of 10,000 changes a minute and no limit by the second (section 7).
  This is one burst of 2,211 within a minute; a burst near 10,000, or several close together, was
  not tried.

## Addendum 2026-12-19 (the session on the scope of WP-1.8): the search of symbols and the watchlists

A stated live check, allowed by the owner: 10 GET requests at 1 a second and one renewal of the
token, on Saturday 2026-12-19, 10:42 New York, market closed. One run, with the read-only grant.
Measured; no name and no symbol of the owner's lists was printed or kept. The published schemas were
read the same day (`developer.tastytrade.com/openapi/symbol-search.json` and `watchlists.json`).

- **`GET /symbols/search/{symbol}`** answers with `data.items`, in 151 to 277 ms and at most 5.4 KB.
  Every request had 200, also for a text that nothing matches (`ZZZZQQ`: an empty list, no 404).
  - **It finds by symbol, by a part of a symbol and by name:** `apple` gave 4 matches, AAPL first,
    none of whose symbols holds the text.
  - **At most 20 matches came** (`SP`, `A` and `/ES` gave exactly 20; that 20 is the limit is
    inferred). An exact symbol comes first. `SP` gave SPY third and no index at all, so SPX is not
    found by it.
  - A match has `symbol`, `description`, `instrument-type`, `options` (a boolean) and, but for an
    index, `listed-market`; stocks and ETFs also `price-increments` and `trading-hours`, and about
    half of them `etf` (a boolean, absent in the others).
  - `instrument-type` was `Equity`, `Index` (SPX, XSP) and `Future`. SPXW, a root of options, was
    not among the 15 matches of `SPX`.
  - A future is found with its slash, encoded in the path: `/ES` gave the product first and then its
    contracts.
  - **A share class is written `BRK/B`;** `BRK.B` found it, first. Its `options` was false. Whether
    the mark is right there was not checked, so it is no reason to hide a match.
- **`GET /watchlists`** gives the owner's lists whole, in one answer. A list has `id`, `name`,
  `order-index`, `is-automated`, `user-id` and `watchlist-entries`, an array of `symbol` and
  `instrument-type`; here stocks, indexes and futures. **`user-id` is an identifier of the person**
  and stays inside the broker module.
- **`GET /public-watchlists`** gave 65 lists with 14,030 entries in one answer of 636 KB, the
  longest with 3,384. The same keys and `group-name`. The kinds: `Equity` 13,459, `Unknown` 273,
  `Future` 248, `Cryptocurrency` 30, `Index` 20. Its parameter `counts-only` (published) was not
  tried.
- **Other than the published schema says:** the answers of the search have no `context`; a match can
  have `etf`; an index is of the kind `Index`; the entries of a list are an array and not an object.
- No header about a rate or a limit came with any answer. Not covered: an index or a future by its
  name, a search during the session, a text of two words, other grants.

## Addendum 2026-12-19 (WP-1.8, part 1): the scale and the time of the IV rank, and the published schemas of the search and the lists

No live call was made. Two readings, both of 2026-12-19.

**The IV rank, counted in the 173 `market_metrics.json` documents that `tt` holds** (nine symbols,
captures of 11 to 28 November 2026). Read-only; types and counts, no values.

- **`implied-volatility-index-rank`** is in every document, a fraction as text with 7 to 9
  decimals. It equals `tos-implied-volatility-index-rank` in all 173, and
  `implied-volatility-index-rank-source` says `tos` in all 173.
- **It is above 1 in 12 documents and below 0 in none.** So a rank is not a number between 0 and 1:
  it is the place of the IV in the range of a year, and the IV can stand above that range.
- **`tw-implied-volatility-index-rank`** equals the main field in none of the 173. Where the main
  field is above 1 it is exactly 1 (12 of 12); in the other 161 it lies between 0 and 1. It is the
  rank held at 1, by another computation. It is not read.
- **The scale of the platform is the main field times 100.** `tt` checks the rank that it reads off
  the platform's screen against this field times 100, within 5 points (`tt_capture.py`, the check
  `iv_rank_vs_api`). That the screen showed 125.6 is what the session on the scope wrote down; it
  was not read again here.
- **The rank has a stamp of its own:** `tos-implied-volatility-index-rank-updated-at` is in all 173,
  an instant with `Z` and milliseconds, 40 distinct ones, as many as there are stamps of the IV
  figures. It is later than `implied-volatility-updated-at` by less than a minute in 172 and by 1
  to 35 minutes in one, on the same day in all, and equal to it in none. No document has a key
  `tw-implied-volatility-index-rank-updated-at`.
- `implied-volatility-percentile` lies between 0 and 1 in all 173. It is not typed.
- This settles what the addenda "WP-0.3" and "WP-1.1" left open for the rank: whichever symbol the
  document printed then was of, the count holds for nine symbols.
- **Typed since this part:** `MarketMetrics.broker_iv_rank`, the main field times 100 and not cut
  at 100, and `broker_iv_rank_updated_at`, the stamp of the field that the source names. A rank
  that cannot be read is no rank and does not cost the dividend of its document.
- **Not measured:** a rank below 0; a source other than `tos`; whether the platform rounds what it
  shows; anything live. `tools/broker_check.py` prints the fields of SPY and the counts over 50
  symbols at its next run.

**The published schemas, read again** (`developer.tastytrade.com/openapi/symbol-search.json`,
version 1.0.0, and `watchlists.json`, version 2.2.0). Fetched as documents: no call of the broker's
API. Read through a summary of the two files, not quoted.

- **The search:** one path, `GET /symbols/search/{symbol}`, no query. It describes its parameter as
  a symbol or a fragment of one: a search by name is not promised, and was seen live. Its answers
  are 200, 401, 403 and 429. The schema calls `data` one object, though its own text says an
  array, and requires `context`. A match has `symbol`, `description`, `listed-market`,
  `price-increments`, `trading-hours`, `options` and `instrument-type`, a text without a fixed set
  of values; it names Equity, Equity Option, Future, Future Option and Cryptocurrency. No `etf`.
- **The lists:** `GET /public-watchlists` with the query `counts-only` (a boolean, false by
  default); `GET /public-watchlists/{name}`; `GET` and **`POST /watchlists`**; `GET`,
  **`PUT`** (a full replacement) and **`DELETE /watchlists/{name}`**; `GET /pairs-watchlists` and
  `/pairs-watchlists/{name}`. A list has `name`, `watchlist-entries` (an object whose inside is not
  described), `cms-id`, `group-name` and `order-index`. The schema has no `id`, no identifier of
  the person and no `is-automated`, which the live answer has.
- **The broker has three calls that write a list.** None is on the allow-list, and no entry names
  one list, so a list's name is never in a path. Tests hold both (`tests/broker/test_allow_list.py`).
- **`counts-only` belongs to the public lists alone, and the schema does not say what the answer
  holds with it.** It was never tried live.

**What the application asks since this part** (the allow-list, three entries with the owner's
word): `GET /symbols/search/{symbol}`, `GET /watchlists`, and `GET /public-watchlists` always with
`counts-only=true`. The parsers take the live shapes of the addendum above, and the published ones
where they differ (`s3t.broker.tastytrade.symbols`).

**Open until the owner's run of `tools/broker_check.py`** (32 requests, 14 of them new). *It was
run the same day, and answered all five: the next addendum.*

- **How the public lists state a size under `counts-only`.** Until then the entries are counted
  where they come, and the size is unknown where they do not; the fake leaves them out, which is
  assumed.
- Whether a share class is read under the name the search gives (`BRK/B`): its instrument, its
  option chain and its metrics, 3 requests.
- Whether a symbol in small letters is found, and a name of two words.
- What `etf` is where it is false, by the symbols that have it.
- Whether the person's lists come in the order of `order-index`.

## Addendum 2026-12-19 (WP-1.8, part 1, the owner's run): the search, the lists and the rank, live

One run of `backend/tools/broker_check.py` by the owner on Saturday 2026-12-19, 13:14 New York
(18:14 UTC), market closed. A stated live check, read-only: 32 requests at 1 a second, 14 of them
new with this part, **every one answered 200**, no 429, no header about a rate or a limit.
Measured, one run. Of the owner's lists the tool prints counts and key names only; none of their
counts, names or symbols is written here.

- **The published lists under `counts-only`: three keys.** `id` (a text), `name` and
  **`watchlist-entry-count`** (a number). No `group-name`, no `order-index`, no `is-automated`, no
  entries. 65 lists in about 5 KB, where the whole read was 636 KB. So a size is stated, a group is
  not, and there is no index to order by. The parser reads the key since this run; the fake states
  the same three keys.
- **The person's lists** have the keys the first check saw. `id` is a text and the identifier of
  the person a number; the fake had them the other way and follows now. A list without entries
  has an empty array. The answer was in the order of `order-index`, which a few lists do not
  prove. The kinds among the entries were `Equity`, `Index` and `Future`.
- **A share class is read under the name the search gives.** `BRK/B`: the instrument (a stock; its
  stream symbol is the same text), the option chain (root `BRKB`, 15 expirations) and the market
  metrics (one document, for `BRK/B`). So the symbol can travel as it is, encoded as one segment
  (requirements, "WP-1.8, part 1", decision 4). One share class, one run.
- **`options` is wrong for that share class:** the search said false for `BRK/B`, whose chain the
  same run read. It is a mark to show and never a reason to hide a match. It was also false for
  `BRK/A` and for some funds, which was not looked into.
- **`etf` is true or absent, never false.** In the about 100 matches of the nine texts it was true
  for every fund and absent for the stocks, for an exchange-traded note (`SPYU`), for the indexes
  and for the futures. The addendum above said "about half of them": that was a share of one
  answer, not a meaning. So an absent mark says nothing; it does not say "a stock".
- **Small letters are found as capitals:** `aapl` gave AAPL first, 11 matches. Ten of them are
  funds on the stock whose symbols do not hold the text, so the search looks beyond the symbol
  there too.
- **A name of two words is found:** `apple inc` gave 2 matches, AAPL first.
- **The exact symbol came first** for `SPY`, `SPX`, `/ES`, `aapl` and `BRK/B`. `BRK.B` and
  `BRK/B` gave the same 11 matches in the same order. **What is not exact is in the broker's own
  order, not by symbol:** `SP` gave 20 with SPY third and no SPX, as on the first check. `SPX`
  gave 15, three of them of the kind `Index`. `/ES` gave 20: the product, then its contracts in
  the order of their months, five years out. `ZZZZQQ` gave none, with 200.
- **The IV rank, live.** The main field equals the one named `tos` in 50 of 50 documents, and the
  source says `tos` in 50. None was above 1 on this day and none below 0, so the scale above 100
  still rests on the stored documents and on what `tt` read off the screen. Every one of the 50
  has the rank's stamp; for SPY and SPX it is 14 and 15 milliseconds after the stamp of the IV
  figures, both of Friday's session. The field named `tw` differs from the main one, as counted.
- **Seen beside it, not followed up.** The documents hold keys that the fake does not have and the
  application does not read: of an instrument `aggregated-trading-sessions` with its rules,
  `cusip`, `overnight-trading-permitted` and others; of the metrics
  `implied-volatility-index-15-day`, `liquidity-running-state`, `price-earnings-ratio`,
  `earnings-per-share` and `listed-market`. **`stops-trading-at` of an AM-settled index option was
  17:00 New York on the day before** for one SPX contract (June 2027) and one SPXO contract
  (February 2027); the check of 2026-11-23 saw 16:15 for SPX and 16:00 for SPXO (addendum "WP-0.5,
  live"). Other contracts, one run each; the difference is not explained. The application's
  settlement instant does not read that field.
- **Not covered:** a search during the session; an index or a future by its name; the option chain
  of a share class other than this one; a list with an option or a crypto pair among its entries
  (the kinds `Equity Option`, `Future Option` and `Cryptocurrency` of an entry were not seen in a
  person's list); a rank above 100 live.

## Addendum 2026-12-25 (WP-1.4F): what the platform's stream carries

Read from one capture that the owner made of the web platform's page: 2026-12-24, 18:39 to 18:50 New
York, market closed since 13:00 (an early close). The capture lies outside the repository. It was
read by scripts that print kinds, names, counts and times, and they are not in the repository
either. The application made no connection to the platform's hosts. One page, one evening. The
stated checks on the API's session came after it, the same night (below, "The stated live checks").
Counts are measured on this capture; what is inferred says so.

**What a closed market hides:** every option sent exactly one event per subscription and type, its
current value. So the capture says what is asked and what is carried. It says nothing about how
often a quote or a Greeks event comes.

### In short

- **The platform's session carries the index RUT whole:** Trade, Summary and Profile with values,
  and every candle asked. The daily candle is not its only source of a price, as the addendum of
  2026-12-04 took for likely. The requests are of the kinds the API's session was asked on
  2026-12-03 and left unanswered, so the difference lies in what the two sessions may see.
- **The IV rank is a symbol of the stream:** `SPY.IVR`, with a Trade event for the current figure
  and candles for its history. **The API's session does not carry it** (live, 2026-12-25).
- **The API's REST quote of RUT has the index's price,** the same as the platform's (live,
  2026-12-25).
- **"XCBO" is the listed market** in the broker's REST documents, the code of Cboe. It is not in the
  stream.
- **The broker's IV figures were two sessions old** in 67 of 70 metrics documents that the page
  read.
- **A candle history that was cut at 8,000 bars can end with the marker of a complete one.**

### The two sessions

| | The platform's page (the capture) | The API's session (this note; the application) |
|---|---|---|
| Stream host | `tasty-live-dxlink-md-ws.dxfeed.com`, path `/realtime` | `tasty-openapi-dxlink-md-ws.dxfeed.com` |
| Token | `GET /quote-streamer-tokens`; level `live`; valid 24 h; opaque, no JWT | `GET /api-quote-tokens`; level `api`; valid 24 h |
| REST host | `api.tastytrade.com`, after a login of the person (`/sessions/validate`, `/sessions/short-lived-tokens`) | the same host, with an OAuth grant that is read-only |
| Sessions | two at once on one token: the page and the chart window | one |
| Client version | `0.1-DXF-JS/0.3.0`, keepalive 60 s; the server says `1.0-2.8.3` | the same client version; the server's was not noted |
| Channels | the page: three, one for candles, one for everything else, one with the contract `HISTORY` that was never used. The chart: one | six, one per event type |
| Aggregation period | the page asks 0.1 s and is granted 0.1 s; the chart asks none and is told 0 | asks 0.5 s and is granted 0.5 s |
| Field lists | short (below); accepted as asked, but for `eventId` of the candle, which the server left out | the full lists; accepted as asked |
| Pairs | at most 4,028 held at once | 2,211 held in the day run |
| Changes | 13,733, 11,760 and 10,197 in its first three minutes, at most 258 additions in a message; no error came | 1,000 a second tried once, within the published 10,000 a minute |

- **What differs and could explain RUT is the level of the token and the host.** That the level
  `live` carries what `api` does not is inferred from RUT; no document says it.
- **The platform's page went over 10,000 changes a minute without an error.** That is its session,
  not the API's. The application stays inside the published limit (decided 2026-11-27).
- **How the page's REST requests authenticate was not seen:** the export leaves out the
  authorization header and the cookies.

### What the page asks for what it shows

"Capture" means seen in the capture. "Note B" means read in this note, with the date of the addendum
or the section. "Live" means one of the stated checks below. "Never tried" means that no check of the
API's session asked it.

| What the page shows | What it asks | On the platform's session (capture) | On the API's session |
|---|---|---|---|
| Price of a stock or ETF | Trade and TradeETH (price, day volume, size), Quote (4 fields), Summary (day's open, high, low, previous close), Profile (10 fields), Greeks | all but Greeks; the first answer after 0.14 s | Quote, Trade, Summary and Profile: carried (note B, 2026-11-23). TradeETH: silent in a probe of 12 s (note B, section 5) and in one of 60 s (live, 2026-12-25) |
| Price of the index SPX | the same six | Trade, Summary and Profile with values, Quote with both prices; no TradeETH | Trade and Quote: carried (note B, section 5); all four were held in the day run (2026-12-01) |
| **Price of the index RUT** | the same six | **Trade, Summary and Profile with values;** a Quote without prices; no TradeETH | **silent:** Quote, Trade, Summary and Profile (note B, 2026-12-04); Trade and Summary again (live, 2026-12-25) |
| The index VIX | the same six | as RUT | Trade, Summary and the daily candle: carried (live, 2026-12-25) |
| Daily chart beside the chain | Candle `RUT{=d}` from two years back, one at a time, for the open symbol | 501 bars and the marker | SPX: carried. RUT: silent (note B, 2026-12-04) |
| Chart window, 1, 5, 15 minutes and 1 hour | Candle `RUT{=15m,tho=true,a=s}` and the like: regular session only, aligned to the open | carried, with an IV on nearly every bar | the attributes: carried for SPY (note B, section 6 and 2026-11-22). RUT: silent at 15 minutes (live, 2026-12-25) |
| Chart window, tick bars | Candle `RUT{=2t,a=s}`, `RUT{=144t,a=s}`, from five days back | carried: 8,000 and 117 bars, without IV | carried for SPY: 8,000 bars, without IV (live, 2026-12-25) |
| **IV rank** | Trade on `SPY.IVR`, for every symbol of the lists and the open one | carried: 67 of 68 symbols | **silent** for SPY, SPX and RUT (live, 2026-12-25) |
| **History of the IV rank** | Candle `RUT.IVR{=d}`, `{=h,…}`, `{=15m,…}` | carried: 522, 1,428 and 868 bars | **silent:** the daily candle for SPY and RUT (live, 2026-12-25) |
| A row of the chain | per contract six types: Quote (bid, ask, sizes), Greeks (IV and five Greeks), Summary, Trade, TradeETH, TheoPrice (price) | all; TradeETH for 1,131 of 2,898 symbols asked | Quote, Greeks and Summary of options: carried (note B, 2026-11-24, 2026-12-01). TheoPrice: carried (section 5). Trade of an option: carried; TradeETH: silent (live, 2026-12-25, one SPY option) |
| Open interest | Summary, `openInterest`, held while the row is in view | a number for every contract | carried (note B, 2026-12-08) |
| Volume | `dayVolume` of Trade and of TradeETH | carried; missing where nothing traded | Trade: carried (section 5) |
| The list of expirations | for **every** expiration the same six types of 6 contracts, the calls and puts of 3 strikes; for SPX 63 expirations, 378 contracts | carried | the same types as a row |
| IV of an expiration | no event: REST `/market-metrics`, `option-expiration-implied-volatilities`, one read when the symbol opens | 63 entries for SPX, 32 for RUT | the same document (note B, 2026-11-28) |
| The numbers of a ticket | nothing new from the stream. Two REST requests of the margin dry-run, which the page sends by itself | no answer has a key for a POP, a P50 or a CVaR | the dry-run: never tried, and not to be tried yet |
| "XCBO" | REST: `listed-market` of `/instruments/equities/RUT` and of the metrics, `exchange` of `/instruments/search` | the same for SPX | `listed-market`: seen in the metrics of the API (note B, 2026-12-19) |

- **The Greeks of an underlying were asked for 76 symbols and none was answered,** a stock, an ETF
  or an index. An unanswered pair is no error.
- **What the three strikes of an expiration are for** was not seen. The page's own script has a
  calculator of an expected move that is given the quotes, and a row of the list has a field for its
  range; that the strikes serve it is inferred.
- **That a row of the list shows the IV of the metrics** is read in the page's script, which puts
  that list into its expirations. It was not compared with the screen.
- **The numbers of the ticket are computed in the page** (inferred from the missing requests). That
  agrees with how `tt` reproduces them from the broker's figures.

### Candles

- **One request per resolution, and zooming out asks nothing more.** Each choice of a resolution
  removed one candle and added one. The starts asked: 90 days for 1 and 5 minutes, 43 days for 15
  minutes, 285 days for 1 hour, 5 days for ticks, two years for the daily chart.
- **The marker with the flags 10 has exactly the time of the start asked,** to the millisecond, in
  all 11 histories that ended so. That was open since 2026-11-24.
- **Flags 10 do not prove that a history is complete.** `RUT{=2t}` was asked from 2026-12-19, sent
  8,000 bars, the oldest of 2026-12-21, 15:17 UTC, and ended with 10. The bars of 144 ticks begin at
  14:30 on that day, so there were older ticks. The 1-minute histories that were cut at 8,000 ended
  with 18, as measured before. This narrows the rule of the addendum of 2026-11-24.
- **The 1-hour bars with `a=s` and `tho=true` start at the regular open** and reached back to the
  start asked, 285 days (1,380 bars of RUT).
- Bars of an index have no volume, VWAP, bid or ask volume. The page's own daily candle does not ask
  the IV; the chart window does, and every bar of RUT from 5 minutes to 1 hour had one, and all but
  one of 1 minute.

### The IV rank in the stream

- **The figure is the broker's main rank times 100:** within 5 points of the metrics document read
  in the same minutes for 67 of 67 symbols, within 1 point for 41, and with the same sign for all.
  The field named `tw` is within 5 for 15.
- **It can be below 0:** for 10 of the 67, in the stream and in the metrics document alike. The
  addendum of 2026-12-19 had counted none below 0 in its documents.
- **It is sent again about every 10 s, changed or not,** also on the closed market: 62 symbols did,
  5 were answered once and no more (RUT and VIX among them). The figure changed for 10 symbols in
  the eleven minutes.
- **The history:** the daily bars of `RUT.IVR` were asked from two years back, and all came. How far
  back it reaches is not known. Of its 522 bars 7 closed below 0 and 3 above 100. **It has a bar for
  every weekday,** also for the 21 on which the market was closed and RUT itself has none.

### The IV figures of the metrics

- **On the evening of 2026-12-24, 67 of the 70 documents had `implied-volatility-updated-at` of
  2026-12-22,** 20:46 to 20:57 UTC, two had 2026-12-23, and one was more than a year old. SPX, SPY
  and RUT are among the 67. Their lists still held the expirations of 22 and 23 December.
- In those 69 the rank's stamp and the document's own were of 2026-12-24. So the two stamps, which
  lay milliseconds apart on 2026-12-19, can lie two sessions apart.
- The rhythm of 30 minutes (2026-11-30) did therefore not hold on 23 and 24 December. Why is not
  known: a fault of the broker's, or its rule before the holidays. The API's documents of SPY, SPX
  and RUT had the same stamps to the second (live, 2026-12-25), so it is the broker's document and
  not the page.
- **The page read each document once** and did not renew it in the eleven minutes.

### What the page holds and lets go

- **The rows of an open expiration:** 26 to 58 contracts where nothing moved for 3 s, and never more
  than 58 (29 strikes), while a scroll touched several hundred of an SPXW expiration. While the owner
  scrolled, most rows went in the messages that added others. So a row out of view is not held for
  seconds, as the application holds it. When it left the view is not in the capture; this is
  inferred from the count that stays small.
- **An expiration that is closed** falls back to its 6 contracts of the list in one message.
- **The list of the symbol before** is let go 10 to 18 s after the change of the symbol. Its candle
  goes at once.
- **A row that is let go loses all six types,** its open interest too.
- **No release for a hidden page was seen.** The last subscription message came 111 s before the
  end, while the stream went on. Whether the page was hidden in that time is not in the capture.

### The stated live checks, run on 2026-12-25

Allowed by the owner. One-off scripts outside the application, read-only; they printed counts,
seconds, names of fields, dates and stamps, and no value. 2026-12-24, 20:36 New York, market closed:
one stream session of 60 s with 17 subscriptions (6 candles), and 7 REST requests in two runs.
Measured, one evening. The application's stream client was not changed.

1. **The API's session against the table.** The token had the level `api`, the server the version of
   the platform's (`1.0-2.8.3`). No error came. What answered did so within 0.6 s.
   - *Silent for the whole minute:* Trade of `SPY.IVR`, `SPX.IVR` and `RUT.IVR`; the daily candles
     `SPY.IVR{=d}` (from time 0) and `RUT.IVR{=d}`; Trade, Summary and `RUT{=15m,tho=true,a=s}` of
     RUT; TradeETH of SPY and of one SPY option.
   - *Carried:* Trade of SPX and VIX, Summary of VIX, the daily candles of SPX and VIX (7 bars each,
     each with an IV), Trade of the option with its day volume.
   - *Tick bars:* `SPY{=2t}`, asked from 2026-12-23, 00:00 New York, sent 8,000 bars, the oldest of
     2026-12-24, 12:39 New York, and ended with the flags 10. So **a cut history ends with the
     marker of a complete one on the API's session too.** The 8,000 bars have 6,608 different times:
     a time does not tell one tick bar from another.
   - *What it says:* the platform's session had answered `.IVR`, RUT and TradeETH at once, two hours
     earlier on the same closed market. The daily candles were asked with their history and sent not
     even a marker, which does not hang on the hour. So the silence is that of the API's session. The
     check was not made in regular hours.
2. **A price of RUT over REST.** `/market-data/by-type?index=RUT,SPX,VIX` answered with three
   documents.
   - **RUT has `last`, `mark`, `prev-close`, `open`, the day's and the year's range,** and no bid, ask
     or mid, like VIX. `last` is the price that the platform's stream had, and lies within the day's
     range; so it is for SPX and VIX.
   - The document of RUT was updated at 20:15 New York and already stood on the next day: its
     `prev-close` was the last close. SPX and VIX still stood on the day.
   - `instrument-type` says `Equity` for RUT and SPX and `Index` for VIX. It is no way to know an
     index.
   - *Not seen:* how often the document is renewed in the session. The path is not on the
     application's allow-list.
3. **The age of the IV figures, first half.** The stamps of SPY, SPX and RUT were those of the page:
   2026-12-22, 20:48 to 20:57 UTC, with a rank's stamp of 2026-12-24. **Open: the second half,** the
   same read on Monday 2026-12-28 after 10:30 New York (2 requests), which says whether the renewals
   have come back.

### Proposals (none is decided)

1. **An index without a price (RUT).** No other symbol or event type is left to try on the API's
   session: the platform asks the same ones.
   - *Proposed:* the price from the REST quote (check 2). It chooses which strikes to ask, and the
     forward then comes from parity, as for every index. The top line can show it, named as the
     broker's REST quote with its time. It takes one entry on the allow-list, `/market-data/by-type`
     with `index` alone, and a pace that is set after a look at how often the document is renewed in
     the session.
   - *Left as the way without REST:* a first ladder of one near expiration, every n-th strike with
     both sides, and the strike where the call's and the put's mids cross.
2. **The candle module (R2).**
   - Ask one history per resolution, at its full depth; zooming asks nothing.
   - Do not read completeness from the flags: compare the number of bars with 8,000 and the oldest
     bar with the start asked.
   - Leave tick bars out of R2, as CND-01 does. They are carried, but 8,000 bars of 2 ticks of SPY
     were about four hours, and a time is not a key for them.
   - Consider the broker's hourly bars with `a=s` for the depth of CND-03: 9 months of the regular
     session, against 90 days of bars built from 30 minutes. They have no extended hours, so they
     complete the built bars and do not replace them.
3. **The history of the IV rank (R3; the owner's wish of 2026-12-25).** The broker's own series cannot
   be had: the API's session does not carry `.IVR`.
   - *Proposed, first:* keep the broker's rank of each day from the metrics, for the symbols of the
     lists, from now on. It is one small record a symbol and a day, and every day that is not kept is
     lost. VOL-09 has such a daily record in R3; this part of it could come before.
   - *Proposed, in R3:* the application's own rank from the daily candle's IV (VOL-03, VOL-04). That
     IV begins in November 2016 and a rank needs a year of it, so the rank begins in late 2017. It
     has the holes of the IV (SPY: 2022-12-30 to 2023-08-11; addendum 2026-11-22). It is another
     figure than the broker's and is named so (VOL-02).
   - For RUT only the first way is open, since its candles are silent.
   - A rank below 0 or above 100 is a value and not a fault. Whether the application shows one below
     0 rightly was not looked at.
4. **Open interest (SUB-06): no change.** The platform has no better source: it holds the Summary of
   each contract in view, and no REST answer in the capture has a key for open interest.
5. **The IV figures.**
   - The source is the right one: the page reads the same metrics document, and no event carries an
     IV of an expiration.
   - Say it on a platform number when the broker's IV figure is older than the session before. Today
     each number states the time of the figures; an age of two sessions deserves a mark.
   - The rule of renewal (2026-11-30) asks less often while nothing changes. That is right for such
     days; nothing is to be changed for them.
6. **The holds of the feed (15 s; 10 s for a hidden page): no change.** The 10 to 18 s that the page
   keeps the list of the symbol before are near the 15 s. That it holds no rows after a scroll costs
   it a new subscription for each way back; the application's hold saves that.

**Not covered:** the rates of quotes and Greeks and whether the page shows the Greeks as they come
(a capture in regular hours would say); futures and their options; what the page does when it is
hidden; the terms of the broker for its streams, which are still not read.
