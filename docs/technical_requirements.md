# Self-3-Trader: technical requirements and technology selection

Status: draft 1, 2026-11-22. Built on `docs/product_definition.md` (what and why),
`docs/research/E_architecture.md` (the architecture decisions with their reasons) and the
research notes B, C and D. Where this document and an older note disagree, this document
holds.

The implementation and testing plan is `docs/implementation_plan.md`.

## 1. How to read this

Each requirement has an identifier, a release and a way to verify it.

- **Release** is the first release that must meet it (product definition, section 6). R0
  requirements hold for everything after.
- **Verify:** T = automated test; M = measurement that is recorded; S = side-by-side
  comparison with a reference tool; R = review of code or configuration.
- "The backend" is the one server process. "The app" is the browser application.
- Figures marked *target* are goals to be measured, not measured facts. Figures marked
  *measured* come from the probes and the chart prototype.

## 2. System

One backend process on a home machine and one single-page web application. The backend holds
the broker credentials, the one streaming session, the stores and all numerics. The browser
draws. A language model reaches the same functions through MCP.

```
 Tastytrade REST ──┐                       ┌── REST (JSON, Arrow for bulk) ──┐
                   ├─ broker ─ market ─────┤                                 ├─ browser
 Tastytrade DXLink ┘  module   state       ├── WebSocket (Protocol Buffers) ─┘
                         │        │        └── MCP over HTTP (read-only) ───── Claude
                    feed and    analysis ── pricing core (pure library)
                  subscriptions    │
                                 store ── SQLite (state), Parquet (series), T3 (read-only)
```

Backend modules: `pricing`, `broker`, `subs`, `market`, `refdata`, `candles`, `analysis`,
`store`, `system`, `api`, `mcp`; later `alerts`, `scanner`, `recorder`. (`system` was added with
WP-0.7; decided 2026-11-27.)

## 3. Technology selection

Versions are pinned at set-up from the then-current stable releases unless a version is given.
Every dependency must carry a permissive licence or be a named exception; QA-07 checks it (the
policy is under QA-07).

| Area | Choice | Decided by |
|---|---|---|
| Backend language | Python 3.13, one locked dependency set with uv | Architecture note, section 2 |
| Numerics | numpy and scipy; no numba at the start | Same |
| Web framework | FastAPI on uvicorn, one asyncio process; a process pool for heavy numerics | Architecture note, section 1 |
| Broker access | httpx (REST), websockets (DXLink); own client based on `tt` | Code audit |
| Data models | pydantic for service inputs and outputs | Architecture note, section 5 |
| State store | SQLite in WAL mode, numbered migration files | Architecture note, section 4 |
| Series store | Parquet files read with DuckDB and polars; pyarrow | Same |
| Live transport | One WebSocket; messages defined in Protocol Buffers with generated Python and TypeScript code | Architecture note, section 3 |
| Protocol Buffers tools | `protoc` from the `grpcio-tools` wheel (a pinned development dependency, no system install) generates both sides. Python: the official `protobuf` runtime with `.pyi` stubs. TypeScript: `protoc-gen-es` with the `@bufbuild/protobuf` runtime. Both implement the canonical proto3 JSON mapping, which API-04's JSON switch relies on. **Decided 2026-11-22** | WP-0.1 |
| Bulk transport | Arrow over REST: pyarrow 26.0.1 in the backend since WP-1.2 (decided 2026-11-28); in the browser `apache-arrow` 21.2.0 since WP-1.5, imported by `lib/arrow.ts` alone and loaded with the first chain (decided 2026-12-04) | Same |
| LLM interface | MCP Python SDK, served over HTTP inside the backend | Architecture note, section 5 |
| Calendars | exchange-calendars for sessions and holidays; the system time-zone database | This document |
| Login | argon2-cffi | Architecture note, section 6 |
| Frontend | Svelte 5, TypeScript and Vite as a single-page application with hash routing | Architecture note, section 7 |
| Price chart | Lightweight Charts 5.3.0 with `lightweight-charts-drawing` 0.11.1, both pinned and wrapped behind an own interface | Charting note, sections 10 and 11 (prototype) |
| Other charts | ECharts: payoff, skew, term structure, histograms | Architecture note, section 7 |
| Chain grid | Written new, on a virtual-row library: `@tanstack/virtual-core` 3.19.11 with an own binding in runes, `lib/virtual.svelte.ts` (decided 2026-12-04, WP-1.5) | Same |
| Backend tools | ruff (lint and format), pyright, pytest, hypothesis, pip-licenses, pip-audit; mpmath for the pricing cross-check (decided 2026-11-22, WP-0.2) | Architecture note, section 8 |
| Frontend tools | vitest, Playwright (Chromium, Firefox, WebKit), openapi-typescript, svelte-check; Prettier with `prettier-plugin-svelte` (WP-0.8). No licence tool since 2026-12-04: `backend/tools/licences.py` reads the lock file (it was license-checker-rseidelsohn) | Same; the prototype |

Not chosen yet: the library for GARCH fitting (stage b of the probabilities), and the reverse
proxy for TLS at the phone step.

Set-up (WP-0.1). Decided 2026-11-22:

- **Version rule.**
  - Direct dependencies are pinned exactly. The versions are chosen to work together; they
    need not be the newest.
  - No package, direct or indirect, is younger than two weeks when the lock is made.
    `[tool.uv] exclude-newer = "14 days"` in `backend/pyproject.toml` and
    `min-release-age=14` in `frontend/.npmrc` apply this to the whole lock (tested
    2026-11-22: a lock made a week earlier still passes `uv sync --locked`). An urgent fix
    that is newer needs a named exception for that one package.
  - An older version is acceptable while it is maintained and has no known exploitable
    vulnerability. A version that becomes very stale is a signal to plan a change, not a
    fault in itself.
  - Two exceptions: TypeScript stays on 5.9, because svelte-check and openapi-typescript do
    not support TypeScript 7. Playwright stays on 1.64, the version of the chart prototype
    and the backtester viewer, so one set of browsers serves all three. Both are in plan
    section 8, to be revisited when the tools allow.
  - The npm lock is re-resolved without `node_modules`. Otherwise npm writes it from the
    installed tree and drops the packages of the other platforms (seen 2026-11-22).
- **Vulnerability audit.** `make audit` (`backend/tools/audit.py`) checks every package of
  both lock files: pip-audit over `uv.lock`, `npm audit` over `package-lock.json`. It needs
  the network, so it is not part of `make check`. It runs before a commit that changes
  dependencies, and at each release acceptance. A known vulnerability judged not exploitable
  here is a named exception by advisory, with its reason, printed on every run; any other
  advisory fails the audit. First run 2026-11-22: Python clean. npm had two moderate
  advisories, both inside the licence checker only, a development tool: GHSA-3g3m-2fjr-6pw4
  (glob) and GHSA-g3hv-75wg-m249 (minimatch). They are named exceptions. Their fixes need
  major versions that the checker does not accept yet.
  **Decided 2026-12-04 (owner): the licence checker is dropped, and with it every exception.**
  The audit failed that day on 22 advisories that the list did not name: 20 in `tar`, one in
  `glob`, one in `minimatch`, all inside license-checker-rseidelsohn 5.0.1. Newer versions did
  not cure them: the packages that bring `tar` and `minimatch` there (npm's own `pacote`,
  `node-gyp` and `@npmcli/arborist`, also in their newest releases) do not take the fixed
  major versions, and the fixed `tar` 8 was under 14 days old. The checker never ran that code:
  it reads the installed tree and extracts no archive. It brought 129 of the 268 locked
  packages. Now `backend/tools/licences.py` reads the licences from
  `frontend/package-lock.json` (QA-07, below). The lock has 139 packages, `npm audit` finds
  nothing in it, and the list of exceptions is empty. Weighed and not taken: 22 named
  exceptions (the next advisory fails the audit again), and npm `overrides` that force major
  versions under packages that do not declare them.
- **Linting.**
  - Python: `ruff check` with the families E, F, I, UP, B and ASYNC, and `ruff format
    --check`. ASYNC had no findings when it was added; it guards the stream reader of WP-0.4.
    Bandit's S family (17 findings in code and tools, none real) and the style families
    (RUF, SIM, PT) were measured and left out.
  - pyright in its standard mode, as `volcalc` uses, so that ported code passes unchanged.
    Strict mode gave 671 errors (474 in the ported `pricing`, where numpy and scipy are not
    fully typed). Strict for `api` and `system` since WP-0.7 (decided 2026-11-27, below).
  - Frontend: `svelte-check --fail-on-warnings` and strict TypeScript settings. A Prettier
    check with its Svelte plugin (`prettier` 3.10.1, `prettier-plugin-svelte` 4.1.1, both MIT) runs
    in `make check` since WP-0.8 (2026-11-27): no semicolons, single quotes, width 100, trailing
    commas, the style the code had. Generated code is left out. No ESLint unless a need shows.
- **Generated code is committed** (QA-05). `make check` regenerates it into a temporary
  directory and fails on any stale, missing or orphaned file. The list of generated trees is
  the root `.gitattributes`, where each is marked `linguist-generated`. A test keeps it equal
  to the trees `backend/tools/generate.py` owns.
- **Configuration** is one TOML file (`config/s3t.example.toml` documents it). Strict types;
  unknown keys are refused; errors name the key, never the value.
- **The package name `s3t` is permanent** as the internal name: the Python package, the
  `S3T_CONFIG` variable, the configuration file and the frontend package. The final product
  name, still open, appears only where people see it: the window title, the screens and the
  documents.

The broker package (WP-0.3). Decided 2026-11-22:

- **Environment file** (GEN-02). The variables are `TASTY_CLIENT_SECRET`,
  `TASTY_REFRESH_TOKEN` and the optional `TASTY_IS_TEST`, the names the chart prototype
  already uses. The sandbox switch stays in the environment file with the credentials,
  because sandbox credentials only work on the sandbox host. The backend warns, and does not
  refuse to start, when group or others can read the file.
- **Request limit** (BRK-04). A token bucket at 2 requests per second with a burst of 4,
  set in the optional `[broker]` section of the configuration. A 429 holds every request,
  not only the refused one, until `Retry-After`. A stated wait over 60 s fails the call at
  once, and the requests stay held until then. Without the header, and for 502, 503, 504 and
  network errors, the waits are exponential: from 1 s, doubling, with full jitter, at most
  30 s, 5 attempts in all. The broker's real limits are measured at WP-0.9, and the defaults
  change then if needed.
- **Token renewal** (BRK-01, BRK-07). The token is renewed when a call needs it and less than
  60 s of its life is left, not by a timer, so it lapses during a quiet spell. Only one
  renewal runs at a time. A 401 on a read leads to one renewal and one retry; a second 401
  is an error. A refused renewal (400, 401 or 403 from the token endpoint) is not retried:
  the client makes no further call until a restart with a new grant. A grant with more than
  read scope is refused the same way, and its token is dropped unused. Amended 2026-11-28: a
  renewal is refused only by what the broker says of the grant itself; any other 4xx is tried
  again ("The review of 2026-11-28", part 1, items 4 to 6).
- **Redaction** (SEC-05, GEN-03). A filter on every log handler masks every registered
  secret, `Bearer` values, JWT-shaped strings, and the secret fields of JSON bodies and query
  strings. It masks too much rather than too little. The registered secrets are the
  environment secrets, the access, id and quote tokens, and the account number taken from
  the token's scope. Tokens issued at run time are kept as the last four of each kind, so a
  quote token that lives 24 hours stays masked however many access tokens follow it. Account
  numbers in `/accounts/<number>` and `accounts:<number>:` are masked in full as `<acct>`.
  Where R5 has to tell several accounts apart, the owner suggests showing the last two
  digits, as Tastytrade's privacy mode does; that is decided at R5.
- **Return types** (GEN-09). The streaming token is typed. Instruments, chains and market
  metrics are returned as the broker's JSON until the package that first uses each one types
  it: WP-0.5 for instruments and chains, WP-1.1 for the dividend fields, WP-1.2 for earnings
  and the IV per expiration. A package may type a document earlier when waiting would
  significantly increase the work to redo or lead to worse code. Checked at decision time:
  waiting costs about ten test assertions; typing now would mean guessing at the model.
  Since WP-1.1 the metrics are a record, `MarketMetrics`, with the dividend fields; WP-1.2 adds
  its fields to it.
- **Broker keys stay in the broker module** (GEN-09). Once a document is typed, the
  interface returns only the typed record, and the broker's JSON stays inside
  `s3t.broker.tastytrade`. Until then, nothing outside `s3t.broker` reads broker keys, except
  the package that is typing the document. A review rule.
- **The fake broker** lives in the backend package (`s3t.broker.fake`), not under `tests/`,
  so that the app can run on it for the end-to-end tests and for work without the broker.
  Its contents are listed in its module docstring and grow with the packages that need more:
  quotes, Greeks and candles at WP-0.4, keys at WP-0.5, holidays at WP-0.6. It uses real
  tickers (SPY, SPX, AAPL, /ES) with invented values, so GEN-11 marks its data.
- **The REST state of BRK-09** as the client gives it (`RestStatus`). The token state is one
  of: none yet, valid, due (inside the 60 s margin), lapsed (expired while nothing was
  called), renewing, refused with its reason. With it come the expiry, the instant from which
  the next call renews, the last renewal and the number of renewals. The limit is shown as
  the configured rate and burst, beside the requests sent in the last 60 s. A 429 shows its
  hold end and the count of 429 answers so far. In the status bar it may be terse and
  technical. An information icon explains the numbers where that is needed (product
  definition 6.3).

The session and the subscription manager (BRK-02, SUB-02). **Decided 2026-11-23 (owner,
WP-0.4 review):**

- **The manager holds the content.** It alone knows which pairs are subscribed and in which
  order. It keeps the budget, removes duplicates, reduces by class, paces the changes and
  counts them. Nothing else calls the session; every other part asks the manager for data.
- **The session does the technical work.** It connects, authorizes, opens the channels,
  keeps the connection alive and renews the quote token. It detects a loss or a stall, waits
  and reconnects without being asked. It reports its phase, the gap, and a rate error of the
  server.
- **The session keeps no subscription set and never resubscribes by itself.** `subscribe`
  and `unsubscribe` mean "send this now on the current connection", in messages of 100. A
  call while the session is not connected is refused, not queued. Amended 2026-11-28: it keeps
  the keys of the pairs of the current connection, for the count of its cap only ("The review
  of 2026-11-28", part 1, item 8).
- **After a reconnect the session is open and empty, and says so.** The manager sends the
  granted set again, the highest class first, by the same rule as any other change: the
  difference between what is granted and what the current connection was sent. A new
  session object is filled the same way.
- **A hard cap in the session** is a backstop. The session counts the pairs sent on the
  current connection and refuses to go beyond a configured figure. The manager never
  reaches it in correct operation.
- **Items go to a sink.** `broker.stream(sink)` gives every item to one synchronous
  function: event batches, phase changes, gaps and notices, numbered by the stream's own
  counter. The session holds no queue; the feed owns the one queueing rule (SUB-01).
- **The broker states its source and the time of its data.** The source is live, fake or
  replay with the date of the recording (GEN-11). The time of the data is the wall clock on
  a live or fake broker and the position in the recording on a replay. Time to expiry and
  the age of a quote are measured against it, never against the system clock.
- **Broker keys stay strictly inside the broker module, for the stream too** (GEN-09). No
  dxFeed field name and no value "as received" crosses the interface. The broker module
  converts every event into the application's own record. This replaces "fields as
  received" in the architecture note, section 3.
- **Recordings** (BRK-05) are at the interface level, not the wire level: a directory under
  `<data_dir>/recordings/` with `meta.json`, `rest.jsonl` and the stream file, with a format
  version (`s3t.broker.recording`). The quote token is never written. A thread writes; a
  full queue loses the item, counts it and marks it in the file.
- **The time of the data is `data_time()`** on the broker, in place of `now()`.
- **The event records** (GEN-09, SUB-01). One record type per event, defined in
  `s3t.broker.interface`, with the application's names:
  - Quote: symbol, bid, ask, bid size, ask size, bid time, ask time.
  - Trade: symbol, price, size, time, day volume.
  - Summary: symbol, day open, high, low and close, previous close, open interest.
  - Greeks: symbol, time, price, IV, delta, gamma, theta, rho, vega. The units are the
    broker's until WP-1.9 has compared them.
  - Profile: symbol, description, trading status, halt start and end, 52-week high and low.
  - Candle: symbol, period, time, open, high, low, close, volume, VWAP, IV, open interest,
    and two marks: end of the snapshot, bar removed.
  - Numbers are floats and a missing number is NaN, never zero and never text. Times are
    UTC. A batch stays columnar: one event type, the receipt time taken before decoding,
    and the rows. A field is added when a package needs it.
- **Symbols.** The stream symbol is the broker's (`streamer-symbol` of the chain document).
  Outside the broker module it is an opaque key: taken from the broker, given back to it,
  never parsed or composed. A candle subscription names the symbol and the period as
  separate values; the broker module builds dxFeed's candle symbol. WP-0.5 puts the
  instrument model on top.
- **The REST documents** stay under the rule of 2026-11-22 above: the broker's JSON until
  the package that first uses a document types it.
- **Compression of the stream file:** zstd, through `backports.zstd` (PSF-2.0; the module of
  Python 3.14's standard library for 3.13, so the dependency goes with the move to 3.14).
  The file is `stream.jsonl.zst`. The writer flushes every few seconds, so a recording
  that was cut off is readable up to there. (Changed 2026-11-24: the flush is a block
  flush inside one frame, not the end of a frame. See below.)
- The code of part 1 was written before these decisions. It was reworked on 2026-11-23,
  with part 2.

The stream package, the rest. **Decided 2026-11-23 (owner, WP-0.4 review):**

- **Dependency.** `websockets` 17.4 (BSD-3-Clause), the library section 3 already names.
- **Events.** Quote, Trade, Summary, Greeks, Profile and Candle, one channel each, in the
  compact format with the field lists of the official SDK. Aggregation period 0.5 s
  (`[stream]`; granted live on 2026-11-23).
- **Pacing** (SUB-02) is the manager's, by the decision above. Removals go first. The
  figures: chunks of 100, 150 changes a second, at most 8,000 in any 60 s (the published
  10,000 less a reserve of 2,000, `[subscriptions]`). On "rate is too high" every change
  waits 5 s (longer when it repeats), the rate is halved, and what was sent on that channel
  in the 2 s before is sent again. The rate recovers after 10 minutes without such an error.
- **Reconnect** (BRK-02). After any loss: waits from 1 s, doubling, at most 30 s, with
  jitter, without an attempt limit. A new quote token is fetched when the server refuses the
  held one, or when it has less than 5 minutes left.
- **Loss and stall** (BRK-03). No message at all for 60 s is a loss at any hour (the
  keepalive runs every 30 s). No data for `stall_after` (60 s, `[stream]`) while the market
  is open and something is subscribed is a stall: the phase `stalled`, then a loss. Each
  stall in a row doubles the wait, up to 15 minutes; data that keeps coming resets it. "The
  market is open" is a rule passed to the session. The backend passes the exchange calendar
  (WP-0.7). Without one, in the tools, it is weekdays 09:30 to 16:00 New York.
- **Gap** (BRK-02, BRK-06). When a session is open again, a gap item goes out before any of
  its data: the number and the receipt time of the last batch before the loss, and the time
  the new session opened. The session is then `connected`. "Resubscribing" (BRK-06) is a
  state of the manager: from the opening of a session until everything granted was sent.
  The feed publishes both. DXLink has no sequence of its own, so "from sequence number to
  sequence number" means the stream's counter.
- **Budget figures** (SUB-02).
  - Subscriptions: the manager grants up to 10,000. The session's hard cap is 11,000. Both
    are configuration: `[subscriptions] limit` is the hard cap, and `reserve` (1,000) is
    taken off it for the manager. Nothing draws on the reserve; it is the distance between
    what the manager grants and where the session refuses.
  - The figures are well below the published 25,000 on purpose. The broker has objected to
    high subscription use on this account before, and its own app and the owner's
    `streamer` (always running, 0DTE SPX) use the same account. They can be raised later.
  - Candles: 100 less a reserve of 5. Changes: 10,000 a minute less a reserve of 2,000.
  - The budget counts symbol and event pairs until WP-0.9 has measured how the broker
    counts, and whether it counts per session (as published) or per account. (2026-11-27: not
    measured, by decision; the budget keeps counting pairs. See "The live measurements" below.)
- **Reduction inside a class** (SUB-03). The consumer that registered first keeps its pairs.
  A consumer gives its pairs in order of importance and is cut from the end.
- **Replay** (BRK-05). REST reads return the recorded document or "not found". The stream
  emits the recorded items for the pairs subscribed now, at the recorded pace, a multiple of
  it, or as fast as they are taken. A pair subscribed late gets its last recorded event. At
  the end the stream is `disconnected` with the reason "end of the recording".
- **Tests of replay** (QA-02, plan 3.1 and 3.2). `make check` holds no market data, so it
  tests the replay broker on a recording made from the fake broker in a temporary directory.

The event records and the feed, as built (WP-0.4, rework and part 2). **Decided 2026-11-23
(owner, review of the WP-0.4 plan).** The signatures are in `s3t.broker.interface` and
`s3t.subs.feed`.

- **A batch is columnar in the strict sense.** `EventBatch.columns` holds one sequence per
  field of the event's record, in the order of the record's fields, all of one length.
  `rows()` gives records, for tests and tools.
- **A time in a record** is a `datetime` in UTC, and `None` where the broker gives none
  (dxFeed sends 0). A missing number is NaN, as decided before. The time of a candle is the
  exception: it is always present (decided 2026-11-24, below).
- **Values have the application's names.** The event types are `quote`, `trade`, `summary`,
  `greeks`, `profile`, `candle`. The trading status is `active`, `halted` or `unknown`. The
  wire names and the whole mapping are in `s3t.broker.tastytrade.convert`.
- **The candle period is a value,** `CandlePeriod(count, unit)`, with the units minute,
  hour, day, week and month. It has no session and no price attribute until R2 needs one.
  Its text form is `15m`, `1h`, `1d`, `1w`, `1mo`.
- **The session refuses by an error** (`StreamRefused`) with a reason: `not_connected`,
  `limit`, `candle_limit`. The whole call is refused before anything is sent. A connection
  lost during the sending gives the same error with `not_connected`.
- **`subscribe` and `unsubscribe` are `async`** and return when their messages were handed
  to the connection. The session opens and sets up all six channels before it says
  `connected` (seen live 2026-11-23: 1.15 s from `connecting` to `connected`).
- **The stall clock** (BRK-03) starts when the first pair is sent on a connection. A session
  that holds nothing cannot stall.
- **The feed separates demand from reading** (SUB-01). A consumer has a name and one
  priority class and states the full set it wants, the most important pair first. A reader
  gets every batch of the event types it names, whoever asked for the pairs.
- **The stream's items pass through the feed unchanged,** with the stream's numbers. The
  feed's own items carry a time and no number: `FillState` (`resubscribing`,
  `resubscribed`; BRK-06), `Reduction` (SUB-03) and `Lost`.
- **A consumer is told of a reduction** by a `Reduction` item, which every reader gets, and
  by the status. `Demand.set()` returns nothing. The grant is computed 0.05 s after the
  first change, so quick changes cost one computation.
- **A reader's queue is bounded:** 2,000 batches by default, set per reader. A full queue
  loses the newest batch, counts it and tells the reader with a `Lost` item. States, gaps,
  notices and the feed's own items are never lost.
- **The budget** (`s3t.subs.budget`, pure). Classes in order; inside a class the consumers
  in the order they registered; each consumer's pairs in its order. A pair that is granted
  already costs nothing and counts for the class that got it first.
- **The order of sending:** removals first, then additions, the highest class first, per
  event type in chunks of 100.
- **The lines of a recording** (format 1; the stream lines are the same in format 2, below). A
  batch line holds the columns. NaN is `null`, an
  instant is microseconds since 1970, a candle period is text. The line with the field
  names of an event type stays, so a field added later leaves older files readable.
- **The replay broker follows the session's contract.** It refuses a call while it is not
  connected. After a recorded reconnect it holds nothing and is filled again by the
  manager. `ReplayBroker(paused=True)` stops after the first `connected` until `resume()`.
- **Not solved:** two consumers that ask the same candle with different start times. The
  start time is part of the identity of a subscription, so they count twice, and one removal
  ends both at the broker. Carried to R2 (plan, section 8).

**Decided 2026-11-24 (owner):**

- **`Candle.time` is never `None`.** A candle event without a time is ignored by the broker
  module, and the session counts it (`ignored_events`). In six days of the owner's streamer
  dumps all 423,183 candle events had a time, the markers included (note B, addendum of
  2026-11-24).
- **The end of a snapshot is either of two dxFeed flags.** `snapshot_end` is set for
  "snapshot end" (0x8, seen live on a history with a start) and for "snapshot snip" (0x10,
  in the streamer dumps on a history cut at 8,000 bars).
- **The stream file of a recording is one zstd frame with a block flush every 3 s,** and
  when the writer falls idle. It replaces the frame end of the decision of 2026-11-23. A
  frame every 3 s made the file larger than gzip did on the synthetic market: 6.9 times
  smaller than the lines, against 8.4 for gzip level 5. The block flush gives 9.9
  (measured, `docs/measurements.md`). A recording that was cut off is still readable up to
  the last flush. The reader reads the file as a stream.
- **A third figure per class in the use report:** `counted`, the pairs that count against
  the budget for the class. `granted` says how many of the class's pairs are held, by this
  class or a higher one. The counts of all classes add up to the total.
- **`meta.json` is written when a recording starts,** with `complete` false, and again at
  the end. Without it a recording that was cut off could not be opened at all.
- **The manager's worker does not end by an error.** An unexpected error is logged with its
  trace, counted (`failures`) and tried again after 5 s.
- **A hard-cap refusal** is counted (`cap_refusals`) and not tried again until the demand
  changes or a new session opens. Both counts are attributes of the feed, not in
  `FeedStatus`. WP-0.7 publishes them.
- **The replay broker has no hard cap.** Its status shows 0 for the limits.
- **The synthetic smile** is kept at a quarter of the at-the-money variance or more. The raw
  slice has no value in the last half hour before an expiry, and the fake failed there.
- **pyright** also searches `tests`, so that the feed tests can use the rig of the broker
  tests.

Nothing of WP-0.4 is left as a proposal.

The market package (WP-0.5). **Decided 2026-11-24 (owner, WP-0.5 review).** The facts behind it
are in note B, addenda "WP-0.5" and "WP-0.5, live". The signatures are in
`s3t.broker.instruments`, `s3t.market` and `s3t.api.rows`.

- **The instrument model** (MKT-01, GEN-09) is part of the broker interface, like the event
  records: `s3t.broker.instruments`. Records are frozen. A missing value is None, never zero
  and never NaN. An expiration date is a calendar date and not an instant.
- **The broker interface returns the records** for instruments and chains. A key that is
  missing or unreadable is a `BrokerProtocolError` that names the key and not the value. One
  expiration that cannot be read is left out, logged, and named in the chain with the reason
  (`left_out`), so that a view says what is missing. A chain of which none can be read is an
  error.
- **An option chain has one form** for equities and futures: one `Expiration` per root and
  date, sorted by date, AM before PM, then root. Strikes are parallel tuples, with no object
  per contract. Each expiration names its own underlying.
- **The exercise style** of an equity or index root is not in the chain. It is read from one
  contract per root and cached. It is not derived from the kind of the underlying. For a
  futures option it is what the broker states, which looks wrong for the weeklies and
  end-of-month options of /ES (note B). It is corrected per root before the assignment flag
  (PRB-06) uses it. Until then it has little effect: prices use the European formula.
- **Dollars per point of a futures option** are `notional-value / display-factor`. An
  expiration whose `strike-factor` is not 1 is left out, as one that cannot be read.
- **The settlement instant** (REF-05, MKT-01): PM-settled equity and index options settle at
  the close of the regular session on the expiration date, AM-settled ones at its open, from
  the calendar (WP-0.6). A date without a session settles with the session before it, at most
  four days back. A date that the calendar does not cover has no instant; the calendar must
  reach the last listed expiration. Futures options settle at the broker's `expires_at`. No IV
  is computed after the settlement instant (WP-1.2). This changes the product definition 11.1.
- **The latest value** (MKT-02) is the last one received, per pair, with its receipt time. An
  event replaces the whole value: a bid that has gone missing is missing.
- **What changed** (MKT-03): a pair counts as changed when an event arrived for it or its value
  was dropped. Values are not compared.
- **The flush** comes at the feed's aggregation period, and not at all when nothing changed.
  Each taker has its own sets of changed pairs. A late taker gets the union in one flush.
- **A pair that is no longer granted** has its value dropped at the next flush after the grant
  changed, and the pair counts as changed. The feed interface has `granted()` for it. A row that
  scrolls out of a view and back is blank until its first event; the grace period of SUB-04
  softens that. Amended 2026-11-28: the value is not served from the moment the grant changed,
  and it is kept aside while the connection still holds the pair ("The review of 2026-11-28",
  part 1, item 7).
- **After a reconnect, and after lost batches, the values stay.** `live_since` says from which
  receipt time on a value is confirmed. After a loss a quiet contract is not confirmed until
  its next event, because only a reconnect subscribes again. If WP-0.9 sees losses, the feed
  subscribes again after one.
- **The market state does not read candles.** Their history arrives newest first. The candle
  module (R2) is their reader.
- **A missing bid or ask** (MKT-07): dxFeed sends it as a price of 0 with a size of NaN. The
  broker module makes it NaN. A price of 0 with a size is kept, and so is a price without a
  size. A number that is not finite is missing.
- **The wire** (MKT-07, GEN-10). Numbers in columns are packed `double`; a missing one is NaN,
  and zero is a value. All columns of a message have one length. An instant is a `double` of
  microseconds since 1970 in UTC, exact until 2255, and NaN when missing. No int64 in product
  messages: `protobuf-es` gives `bigint` for it and cannot be told otherwise. Symbols on the
  wire are the application's.
- **One wire message now,** `QuoteRows`. The envelope and the topics are WP-0.7.
- **The recording format is version 2:** results of REST reads are the typed records. Version 1
  recordings cannot be read; none existed. An item that cannot be encoded is counted as lost
  and does not end the writer. A writer that failed does not mark the recording complete.
- **Linting:** four ruff rules on time zones are added to the families above: DTZ003, DTZ005,
  DTZ006, DTZ011 (GEN-10).
- **The generator** writes the fixtures in a process of its own. One process holds one version
  of a `.proto` file, and the application may have loaded the committed one.

The storage and reference data package (WP-0.6). **Decided 2026-11-25 (owner, WP-0.6 review).** The
facts behind it are in note B, addendum "WP-0.6". The signatures are in `s3t.store`,
`s3t.refdata` and `s3t.instants`.

- **Instants in the store** (GEN-10) are INTEGER microseconds since 1970 in UTC, in columns whose
  names end in `_at_us`. One module converts for the store, the recordings and the wire. Tables
  are STRICT. A calendar date is ISO text.
- **Migrations** (STO-02) are SQL files `NNNN_name.sql` without a gap. Each runs in one transaction
  together with its record: version, name, checksum, instant. A script cannot end its transaction,
  set a pragma or attach a file; an authorizer denies it. Foreign keys are off during a migration
  and checked before its commit.
- **A file that cannot be used is refused before anything in it is changed:** one of another
  program, one of a newer version, one whose applied migration is not the file here now. There are
  no down-migrations. The way back is the copy that is made before a migration of a file with
  content.
- **Tables come with their packages** (STO-01). Now there is `setting` only: key, JSON value,
  instant. WP-0.7 adds the login, WP-1.3 the tickets, and so on. Only `s3t.store` opens a SQLite
  file; a test of the repository holds it.
- **One thread owns the connection.** A function on the tables takes the connection and runs in
  one transaction, for reading or for writing. The write-ahead log is synced at every commit
  (`synchronous=FULL`), because writes are rare. The file and its copies are readable by the owner
  only.
- **The backup** (STO-07) is SQLite's online backup: one consistent state, in one file that needs no
  other, checked before it gets its name. It is a command, `tools/state_backup.py`. Nothing is
  overwritten and nothing is deleted. There is no schedule; a daily copy fits the process of
  WP-0.7 (decided 2026-11-26, below; it deletes nothing either). The wording of STO-07 was changed
  for it (4.9).
- **The calendar** (REF-04) has the trading days and regular sessions of `exchange-calendars`, XNYS
  for stocks, ETFs and indexes and the days of CMES for futures. One module imports the library.
  It covers 1990 to the end of the seventh year ahead. A question about a day outside is refused,
  except by `market_open`, which the stall rule asks and which answers "closed".
- **Sessions by class,** New York time. Stocks and ETFs: overnight from 20:00 the evening before to
  04:00, early to 09:30, regular, late for four hours after the close (20:00; 17:00 on an early
  close). Indexes: regular only. Futures: from 18:00 the evening before to 17:00, to 13:15 when the
  stock market closes early, to 13:00 when it is closed. The overnight session belongs to the
  trading day after it (measured, note B, addendum "WP-0.6"). The end of late on an early close
  (17:00), the futures on an early close (13:15) and on a closed day (13:00, then 18:00): seen in the
  broker's candles of 2026-11-26 and 2026-11-27 (note B, addendum of 2026-12-01). **Not verified:**
  other holidays of the futures.
- **Options have no class.** They settle by the regular session. Their own quoting hours differ by
  symbol: ETF options to 16:15, and since 2026-10-19 longer hours at Cboe for some symbols (search
  excerpts). Nothing needs them before WP-1.2.
- **Configured closures:** `[calendar] closures`. A closure is announced about ten days ahead, and
  the version rule takes no package younger than 14 days. A configured closure closes every class.
- **The 23-hour trading** that NYSE Arca starts on 2026-12-06, and Nasdaq probably with it (overnight
  from 21:00; search excerpts), changes no class. The feed has bars from 20:00 already.
- **The rates** (REF-01) are kept as FRED sent them, one CSV file per series in `data_dir/rates`,
  with the history from 2018. A download replaces a file only if it can be read and loses nothing.
  A complete download is repeated after 12 hours. A failed one is tried again after 10 minutes,
  doubling to 2 hours, for the missing series only.
- **The curve belongs to the time of the data,** so a replay gets the rates of its day. A value of
  day d counts from d+1 (`volcalc`). For a replay that can be some hours early, because Treasury
  values come out in the afternoon of the next business day (from memory). A series older than
  10 days is left out. DTB3 stands in for DGS3MO when that has no usable value.
- **The flat rate** is used when no series has a usable value, and the status says why. Its default
  is 0.04, the rate of the fake broker. `[rates] download = false` switches the network off.
- **The fake broker** has the holidays and early closes of the calendar. An expiration on a closed
  Friday moves to the trading day before. Its session expects data when the calendar has the market
  open, so that the silence of a holiday is not a stall. Assumed: the weekly options of /ES expire
  at 15:00 Chicago on an early close too.
- **pandas** comes with `exchange-calendars` and is held below 3.1 (`constraint-dependencies`): the
  library uses a call that pandas 3.1 deprecates. The schedules are the same on 2.3, 3.0 and 3.1
  (compared 2026-11-25). It is a runtime dependency that nothing else uses. WP-0.2 had refused a
  development library that brings it.

The API package (WP-0.7). The signatures are in `s3t.system` and `s3t.api`, the messages in
`proto/s3t/wire/v1/channel.proto` and `status.proto`.

**Decided 2026-11-26 (owner, WP-0.7 review):**

- **The password** is set by `tools/set_password.py` only, with 12 to 1,024 characters. It ends
  every session. There is no set-up page and no form in the app. argon2id with 64 MiB and three
  passes, one check at a time, in a thread.
- **Wrong passwords.** Five are free; after that each one holds the login, from 1 s doubling to 60 s,
  for everybody. The count is not kept over a restart.
- **A session ends 48 hours after its last use** (`[login] session_hours`, 1 to 8,760, to raise it).
  Changed from the proposal of a fixed 30 days. Use is what the browser does: a request to the API,
  the opening of the WebSocket, a message it sends there. What the backend sends to an open page is
  no use, so a page that nobody touches is logged out too. The end is moved at most once a minute,
  because each move is a write to the state file. It also ends at a logout, and with a new password.
  A session is 256 random bits in a cookie; the state file has their SHA-256.
  **Changed 2026-11-29 (owner, WP-1.3R part 3): a use is a touch of a page by the person,** which
  the page reports; a request, the opening of the WebSocket and a message there are no use any
  more, because a page makes them by itself ("WP-1.3R, part 3", item 1, below).
- **Copies of the state file.** The running backend makes one a day (`[store] daily_copy`), and
  every copy is kept: nothing is deleted, as decided on 2026-11-25. Changed from the proposal of
  keeping 14. All copies lie in a folder per year below `paths.backup_dir`, the daily ones, those of
  `tools/state_backup.py` and those made before a migration. There are a few a day at most, so one
  level is enough. A second copy of a day is not made after a restart.
- **cffi** (MIT-0, through argon2-cffi) is a named exception, and MIT-0 is not on the allowed list.
- **The account's nickname** refuses five digits in a row, which an account number has; "Roth 2025"
  is a name. Changed from the proposal, which refused four digits anywhere.
- **Topic `quotes`.** Stocks, ETFs and indexes, at most 100 symbols. Futures come with a call of the
  broker interface that says what a symbol is (WP-1.8); nothing outside the broker module may read a
  symbol.
  **Changed 2026-12-19 (owner):** futures do not come with WP-1.8 but with the package that shows
  them ("The scope of WP-1.8", decision 12).
- **One state file for every broker** stays for now. Whether the fake and the replay get their own,
  or a mark on what is stored, is decided before WP-1.3 stores tickets. Decided 2026-11-28
  (owner): a mark on what is stored ("The ticket package").

**Decided 2026-11-27 (owner, WP-0.7 review),** as proposed on 2026-11-25:

- **Two new packages of modules.** `s3t.system` is the process as a whole: the composition, the
  login, the features and the health service. `s3t.api` is the edge. A service knows neither the
  API nor MCP (API-01). Tests of the repository hold it, and that only one module carries messages
  (API-08) and that nothing outside `pricing` has the tools for a second pricing (GEN-05).
- **Start and end.** The socket is opened first and listens at once, so a second backend stops
  before it opens a broker session or the state file. Everything is closed in the opposite order on
  SIGINT or SIGTERM. What keeps the backend from starting is one line and exit status 1.
- **What is public** (SEC-02): `POST /api/login` and the files of the built frontend. Everything
  else under `/api/` is closed by one guard, also a route that nobody thought of. The OpenAPI
  schema is not served; nothing reads it at run time.
- **Origin.** The WebSocket, and every request with a method that could change something, must state
  the origin of the listen address or of the host name, with the port. SameSite=Strict is not enough:
  a page on another port of the same host is the same site. Without the check it opened the WebSocket
  in all three browsers (measured 2026-11-25, `frontend/e2e/backend.spec.ts`).
- **Migration 0002** brings the tables `login` and `session`.
- **The cookie** lives as long as a browser keeps one (400 days; with the decision of 2026-11-26 on
  the end of a session), because the backend decides when a session ends, and a cookie of a session
  that has ended opens nothing. HttpOnly, SameSite=Strict, the path `/api`, the port in its name
  (cookies are shared between the ports of a host). No `Secure` mark before the phone step brings
  TLS.
- **The message layer** (API-03, API-08). `ClientMessage` subscribes and unsubscribes under numbers
  that the client chooses; they rise and are used once. `ServerMessage` has the number, a snapshot
  mark and a body. To change a list, subscribe anew and then end the old subscription. A slow client
  gets fewer messages and never old ones; after 30 s without taking any it is given up. What cannot
  be read ends the connection; a topic that fails ends itself with a message. A heartbeat goes out
  every 5 s with the time of the data.
- **The JSON form** (API-04) is chosen by the client per connection, with the WebSocket subprotocol
  `s3t.v1.json` in place of `s3t.v1.protobuf`. No setting of the server. The version is in the name,
  so a page that speaks another one is refused before it is open.
- **Topic `status`.** The whole state in every message: at once when a person would call it a change,
  otherwise every 5 s while the running figures move. It holds the mark of GEN-11, the nickname
  (GEN-03), the stream, the use per class and in total, the REST state, and `live_since_us`.
- **Live or not** (UI-05). A row has no mark. A quote or a trade is live when it was received at
  `live_since_us` of the `status` or later; when that is unset, nothing is live. `prev_close` is a
  value of the day and is not judged by it.
- **A stall is a mark** (BRK-06). The phase `stalled` lasts no time, so a state that is published
  could never show it. `StreamStatus.stalled` holds from a stall until data comes again.
- **Tiers** (GEN-04). A feature is declared once with the tiers it needs and with what the app does
  without them (hidden or unavailable). Every route and topic names its feature or is listed as one of
  the process itself; a test holds it. T1 is absent when the broker refused the grant; T2 until R3
  records; T3 without its directory. One feature now: `quotes`.
- **The health route** gives the status records of the parts as they are, and the counts that should
  be zero. It needs a session like every other route.
- **Rates.** Only the live broker downloads. The fake uses the flat rate and reads no file. A replay
  reads the files, so that a run can be repeated.
- **pyright** is strict for `api`, `system` and `__main__`: 4 findings when it was switched on, all
  fixed. It finds `s3t` in its source now (`extraPaths`), and no longer as an installed package.
- **A content policy** lets the page load code and data from this backend only.
- **What `quotes` sends.** The snapshot comes at once, with empty rows for what is not known yet.
  The instruments are read one at a time, because the request limit is shared with the token that a
  reconnect needs. A symbol without data has a note: unknown, cut by the budget (SUB-03), or the
  broker could not be asked (tried again after 30 s).
- **The choice of broker** (GEN-11): `[broker] source`, `recording`, `fake_start`,
  `account_nickname`. `fake_start` sets the clock of the synthetic market, which moves in the
  regular session only.
- **Dependencies:** uvicorn 0.54.0 (BSD-3-Clause) and argon2-cffi 25.1.0 (MIT). With them click,
  argon2-cffi-bindings, cffi and pycparser.
- **An idle connection is kept 130 s** (`KEEP_ALIVE_S` in `s3t.api.server`; decided 2026-12-12,
  owner, after WP-1.7S S3): longer than the browsers keep one, so that the browser closes it first.
  uvicorn's default of 5 s closed it first, and WebKit lost a PUT or a POST that it sent at that
  moment ("Load failed"; implementation plan, section 8, "From WP-1.7S, S3"). Measured idle times
  in `docs/measurements.md` (2026-12-12). A retry of a lost request in the page is the second way,
  kept in reserve.

The frontend shell (WP-0.8). The code is in `frontend/src`; its parts are named in the plan,
WP-0.8.

**Decided 2026-11-27 (owner, WP-0.8 review):**

- **The status bar** (BRK-09's layout, left open at WP-0.3) is compact and easy to grasp: short
  texts, abbreviated where they can be, in this order: the browser's connection ("Backend ok",
  "Backend lost · retry 3 s"), the stream ("Stream ok · 0.5 s", resubscribing, stalled, down, and
  "gap 2 s" for ten minutes after a gap), the subscriptions ("Subs 9/10,000", with what is pending
  or lost), REST ("REST 5/min ≤2/s · token renews 10:14", and "held 10:00 (429)"), the mark of
  GEN-11; then the time of the data, "Read-only" and an information icon that explains the
  figures. Each part shows its whole sentence when pointed at (its `title`). A part is a dot and
  words, so no state is told by colour alone. Every figure is also on the status screen. The
  mock-ups are not changed.
- **Live values** (UI-05). A row whose values are not all live is greyed as a whole (the token
  `--stale-row`) and says "stale" in its last column. The top bar of every screen says that the
  connection is lost, with the reason and the wait. Live is the rule of 2026-11-27 (above), and
  only while the connection is open and the `status` came on it.
- **Times** (UI-12). The default is the exchange time of the instrument; the user can choose local
  time, UTC or a zone by its name, in the top bar. Every time names its zone: ET and CT for the
  two exchange zones, else the browser's short name (UTC, EET). The choice is kept in the browser.
  The backend's times that belong to no instrument (the token, the stream, the time of the data)
  are in the market's zone, New York, in exchange time. Every symbol of the topic `quotes` is of
  New York (stocks, ETFs, indexes); the zone of an instrument has to come from the backend when
  futures come (plan section 8).
- **The font of prices** is JetBrains Mono, as in the mock-ups: OFL-1.1, a named exception under
  QA-07 (`@fontsource/jetbrains-mono` 5.3.0).

**Decided 2026-11-27 (owner, WP-0.8 review), as proposed:**

- **The login is a state, not an address.** Without a session the login screen stands in for the
  screen of the address, and the address stays. A session that ends while a page is open (`Bye`
  with `SESSION_ENDED`) takes it to the login screen with the reason.
- **Addresses.** `#/status` is the only screen of R0 and the default; an address of no screen is
  replaced by it without a step in the history. The top bar lists only the screens that exist.
- **The connection** (`lib/connection.ts`). After a loss the next attempt waits 0.5 s, doubling to
  8 s, and from 0.5 s again once a connection brought a message. Silence for 15 s is a loss (three
  missed heartbeats). A refused handshake asks `GET /api/session`: none means the login screen; no
  answer means trying again; a session that is there twice in a row means another version of the
  messages, and the page reloads, at most once a minute. Close 1012 reads "the backend restarts".
  The numbers of the subscriptions rise over the life of the page, not only of a connection.
- **The JSON form** (API-04) is `?wire=json` in the page's address.
- **The mark of GEN-11** sits in the top bar, which is the header of every screen window (as in the
  mock-ups), and in the status bar. Its text is the backend's.
- **The exchange zone of an instrument** (UI-12) is the zone of the calendar its sessions come
  from: New York (XNYS) for stocks, ETFs, indexes and their options; Chicago (CMES) for futures and
  their options. It is not the home of the exchange: Cboe lists VIX and SPXW and states its hours
  in Chicago time (from memory, not looked up), and both are New York's here. The backend publishes
  the zone of an instrument when one of another zone comes (WP-1.8, R2); the app does not guess it
  from the symbol.
- **The status screen** lists SPY, SPX and AAPL, which the fake and the live broker know. The list
  can be edited and is kept in the browser. The health and the features routes are asked at each
  connection and every 30 s, for the rates (REF-01), the calendar (REF-04), the state file and the
  data tiers (GEN-04).
- **Layout** (UI-08 base). The window does not scroll at 1024 by 600 and above; below it the areas
  stack and the page scrolls. The spacing scale is 2, 4, 6, 10 and 16 px, with 6 px between panels
  and at the window's edges (UI-10).
- **The information icon** (UI-11 base) is one component on a native popover, so its box is drawn
  above every scrolling area (UI-09 base). It opens towards the side of the window with room.
- **Theme.** The viewer's tokens as they are, dark by default and light by the system's setting,
  with no switch yet.
- **The dev server.** `S3T_BACKEND=http://<address>:<port> npm run dev` sends `/api` and the
  WebSocket to that backend and states the backend's origin (SEC-02). No address is in the code.
- **The browser suite** runs one backend per engine, and one test at a time in each, so that a
  restart in one engine breaks no test of another. Its tool (`backend/tools/e2e_backend.py`) has a
  control on the next port for the tests: restart the backend, drop the stream, set a quote. It is
  not part of the application.

**Decided 2026-11-27 (owner, WP-0.8 review), changed from the proposal:**

- **Accessibility checks** (plan 3.5) now, not with the first screen of R1: the viewer's checks,
  WCAG 2 A and AA with a contrast of 4.5:1, in both themes, on the login screen, the status screen
  with the explanation of its status bar open, and the status screen while the connection is lost
  (`frontend/e2e/a11y.spec.ts`). `@axe-core/playwright` 4.13.0 and `axe-core` 4.13.0, the viewer's
  version, are MPL-2.0 and a named exception under QA-07. Their first run found three faults, all
  fixed: a panel that scrolls could not be reached by the keyboard (it is a stop of the Tab key
  while it overflows), the grey of a stale row left too little contrast (a tint of 10%,
  `--stale-row`, in place of the viewer's 25%), and the status bar's figures of a connection that
  has gone were faded (they are in italics).

The live measurements (WP-0.9). The facts are in note B, addendum "WP-0.9", and the figures in
`docs/measurements.md`. The tools are `backend/tools/live_day.py`, `timings.py`, and the additions
to `broker_check.py` and `stream_check.py`.

**Decided 2026-11-27 (owner, WP-0.9 plan):**

- **No probe past a published limit.** No subscription beyond the cap, no change rate beyond the
  limit, no sixth session, no burst of REST requests. The account is the one the broker objected to
  before, and the owner's `streamer` runs on it. So these are **not measured, by decision**:
  - how the cap counts (symbols, or symbols and event types);
  - whether it counts per session or per account;
  - what the server answers beyond the cap or the change limit, and to a sixth session.
- **The budget keeps counting symbol and event pairs,** the safe reading of a unit the broker does
  not define (note B). The application grants at most 10,000, and the `streamer` holds about 7,500.
  So even a cap of 25,000 per account is not reached by the two together. The broker's own app was
  not counted.
- **The REST limits are read from the documentation and the response headers.**
  - The broker publishes no numbers for REST. No response states a limit, and a 429 carries no
    header for it (note B).
  - The client's default of 2 requests a second with a burst of 4 stays (BRK-04). No 429 has been
    seen at it.
- **PRF-09 is a run across every session, not a trading day.** Instruments trade at different
  hours. Futures run from Sunday 18:00 to Friday 17:00 New York with a daily break, and stocks have
  overnight, early, regular and late sessions, with 23-hour trading from 2026-12-06. Crypto (24/7)
  and forex (24/5) may come later.
  - At R0 it is measured over 25 hours: from Monday 2026-11-30, 08:45 New York, to Tuesday 09:45.
    That crosses every session of stocks and futures, the futures' daily break, the 24-hour life of
    the stream's quote token, two refreshes of the rates and a daily copy of the state file.
  - The demand of the run adds the front /ES future and /ES options near the money, so that the
    night has data.
  - The machine is idle from 09:30 to 16:00 New York for the timings; memory and states need no
    idle machine.
  - A whole week is observed in normal use afterwards, not as a measured run.
  - A rehearsal ran on 2026-11-27, the half day after Thanksgiving.
- **Every timing records its CPU time and the machine** (QA-08), beside the wall time and the load.
  The product moves to a dedicated machine later, which may have another capacity, so the headroom
  has to be judged from the CPU time. The event loop is one thread, so its headroom is the share of
  one core it uses. The owner expects the machine not to be the bottleneck; if it is, the code needs
  optimising.
- **The memory bound of PRF-09 is observed, not a limit.** It is the setting
  `[process] memory_bound_mb`, 1,024 MB, which is enough; it is not set again from the day run.
  - A watch in the backend (`s3t.system.process`) reads the peak resident memory once a minute and
    logs one warning when it goes above the bound.
  - The health route reports the peak, the bound and since when it was exceeded.
  - Nothing else happens. The backend does not restart or refuse anything, and the app does not
    show it yet.

**Proposed 2026-11-27 (WP-0.9) and decided the same day (owner):**

- **The IV cost measured at R0 is that of a stand-in:** `escrowed_iv` on the event loop, at every
  flush, for the options whose quote changed. The design of the flush is WP-1.2's. The capacity of
  the reader is measured by replaying a recording at multiples of its pace, without the DXLink
  decoding. A replay as fast as the loop runs measures nothing: it outruns every reader and ends
  before the first flush.
- **The rate error of the stream is a guess.** The session takes an error as a rate error when its
  text contains "rate" (`dxlink.py`). No document names that text, and none says how an excess is
  reported. The manager paces at 8,000 changes a minute, so it should not arise.
  - The session is left as it is.
  - If an `ERROR` of the code `BAD_ACTION` or `UNKNOWN` is ever seen right after a chunk of
    changes, it is treated as a rate error too (plan, section 8).
- **QA-08 is closed by review:** every timing row of `docs/measurements.md` since WP-0.3 records
  the load average, and each package that took no timing says so.

**Decided 2026-11-30 (owner), during the run of PRF-09:**

- **The run listens on port 8790** (`tools/day_run.sh --port`), so that it meets neither the
  backend's 8740 nor the browser suite's 4178 to 4183, which other captures use.
- **The FRED client sends httpx's default User-Agent,** not `s3t/<version>`, which FRED's server
  has refused since the weekend of 2026-11-28 (note B, addendum of 2026-12-01). Done 2026-12-01 in
  `s3t.refdata.fred` (REF-01).
- **The run takes the first /ES expiration after its last day,** so that the night has /ES options.
  Done 2026-12-01 in `tools/live_day.py`.

**The result, 2026-12-01:** PRF-09 is met on the 25 hours from Monday 2026-11-30, 08:45 New York:
- the peak memory stayed at 215 MB for the last 23 hours;
- no stall and no lost batch;
- every loss came back within about 2 s;
- the event loop used about 1.2% of a core in the regular session.

The figures are in `docs/measurements.md`, the facts in note B.

**Proposed 2026-12-01 (WP-0.9), to be decided:**

- **Renew the quote token before it ends the session.** The server ends a session when its quote
  token expires, 24 hours after it was issued, at the hour the backend started (note B, addendum of
  2026-12-01). The session comes back in about 2 s. The manager then needs 15 s for 2,211 pairs,
  and about 67 s for a full budget of 10,000 (computed). If the backend was started in the regular
  session, that happens in the regular session of the next day.
  - Proposal: when less than an hour of the token's life is left, and the stock market's regular
    session is not open, the session fetches a new token and reconnects on its own. At the latest
    it does so at the expiry, as now.
  - Whether DXLink takes a new `AUTH` on an open connection, which would need no reconnect, is not
    known. It was not tried.
  - For R1 or a fix of its own (plan, section 8).

The surface package (WP-1.1), part 1: forwards, dividends, the surface and its distribution.
**Proposed 2026-11-27 (WP-1.1) and decided the same day (owner): every item as proposed.** The
facts on the broker's dividend fields are in note B, addendum "WP-1.1". The signatures are in `s3t.pricing.parity`,
`svi`, `ssvi`, `surface` and `carry`, `s3t.broker.interface` and `s3t.refdata.dividends`.

- **Which forward an expiration uses** (PRC-05). Put-call parity, wherever three or more strike
  pairs pass the outlier screen: for stocks, ETFs and indexes alike. That is `volcalc`'s rule.
  Else the model forward from the spot, the dividend schedule and the rate curve
  (requirements 4.6). The option of a future takes the price of its future. Each expiration
  records its source: `parity`, `model`, `future` or `none`.
  - The discount factor is fixed from the rate curve. Pairs are the strikes within 5% of the
    model forward; without a spot, of the strike where call and put mids are nearest.
  - A quote counts when both sides are there and the bid is above zero.
  - In-the-money calls are left out within 5 sessions before an ex-date that the expiration
    spans: they are exercised early.
  - Not handled: the early-exercise premium of American puts. It lowers the parity forward of
    a long stock or ETF expiration a little. It goes with the American pricer (plan, section 8).
- **The broker states the last dividend, not the next** (REF-02; measured, note B). The
  metrics hold the latest ex-date the broker knows, which was a past date for every payer, the
  cash of that payment, and no payment frequency. So the schedule is that payment repeated every
  365 / frequency days. The frequency is configuration: `[dividends] default_frequency`, four a
  year, and `frequency` per symbol. REF-02 and the product definition 11.1 said "the broker's
  next ex-date" and are reworded with this decision.
  - Parity does not need the schedule. The schedule centres the pair band, gives the forward
    where parity has too few pairs and at dates that are no expiration, and says which
    expirations span an ex-date. A parity forward that implies a dividend more than 10% off the
    schedule's is flagged.
  - The stream's Profile event has an ex-dividend amount, day and frequency. The session asks
    for them and the conversion drops them. Whether the live feed fills them was not looked at
    (a live check). They could replace the configured frequency.
- **The metrics are a record** (GEN-09): `MarketMetrics` with the symbol and `DividendFacts`.
  The broker's keys are in `s3t.broker.tastytrade.metrics`. A recording is format 3 and holds
  the record; a recording of format 2 is still read, and its metrics documents are parsed at
  the read.
- **The fit of a surface** (PRC-06) is `volcalc`'s, unchanged: out-of-the-money mids inverted on
  the forward; weights from the spread; raw SVI in IV space with the butterfly penalty; a
  consistency filter with one refit; SSVI with a free gamma across the fitted expirations.
  "Per snapshot" is read as: per fit run, all expirations of an underlying at one moment. An
  expiration is a root and a date, so SPX (AM) and SPXW (PM) of one date are two slices.
- **The status of a slice:** `ok` (its own SVI); `sparse` (fewer than 5 strikes, or fewer than 2
  beyond 0.25 delta on a side: this is what "thin" means); `fail` (the SVI fit found no
  arbitrage-free solution); `none` (no forward, or no quote with an IV). A sparse or failed
  slice takes the SSVI smile where the surface has one. Each slice names the model of its smile:
  `svi`, `ssvi` or none (GEN-06). It also carries the RMSE, the quotes offered, fitted and
  dropped, and the range of moneyness the fit saw, so a value outside it can be marked as an
  extrapolation.
- **The arbitrage check** (PRC-06) runs on every final smile, SSVI ones too: the
  Gatheral-Jacquier function g(k) at or above -0.001 on 61 points over 8 at-the-money
  deviations each way, positive variance, and wing slopes within Lee's bound of 2. A second
  check is a flag only: a slice whose total variance falls below the slice before it, at the
  same forward moneyness.
- **Density and cumulative probability** (PRC-07) are closed forms of the smile and its first
  two derivatives: the density of ln(S_T / F) is g(k) n(d2) / sqrt(w), and
  P(S_T < K) = N(-d2) + n(d2) w'(k) / (2 sqrt(w)). They hold for SVI, for SSVI, and for a mix
  of two slices.
- **Interpolation in time** (for PRB-15). Total variance is linear in time at fixed forward
  moneyness between the two expirations around a date. Before the first expiration, that
  slice's IV at the same moneyness is kept. There is nothing after the last one. The forward at
  such a date is the model forward to it times the ratio of fitted to model forward, which is
  1 today and log-linear between the expirations. Earnings days get no extra weight.
  - It replaces the monotone PCHIP curve of `bt_dataset` that 11.1 named. Linear in total
    variance is `volcalc`'s rule and the VIX's, and needs no further part of scipy.
  - The two rules compared before the decision, on five invented term structures (computed,
    not market data): the at-the-money IV differs by 0.05 vol points with expirations a week
    apart, by 0.1 to 0.3 with monthly expirations, and by 0.85 around a month that holds an
    event. The probability of a fall of one deviation differs by 0.1 to 0.9 points. Nothing at
    an expiration differs.
  - The mix of the two neighbouring smiles meets each expiration's own smile. The `bt_dataset`
    rule puts one SSVI shape between them, which would jump at an expiration with its own SVI.
  - Neither rule knows an earnings day. That is the larger error under both, and the
    improvement worth making later (plan, section 8).
  - The choice is one function, `Surface.marginal_at`. Nothing is stored from it.
- **The other two `bt_dataset` items of 11.1 are not built.** A wing freeze would break the
  closed form; the slice reports its fitted range instead. Smoothing in time is left to the warm
  start from the previous fit. Both are in the plan, section 8.
- **Delta and gamma of an index option** (carried from WP-0.2) are against the index level, by
  the factor F / S: an index pays in proportion to its level, so the implied yield is held
  fixed (`s3t.pricing.carry.proportional_greeks`, all eight Greeks). A stock or an ETF pays
  cash: on a parity forward its spot Greeks are the escrowed ones with the dividend PV that
  parity implies, S - F DF. WP-1.2 applies both.
- **The purity rule of `pricing`** allows `scipy.optimize` since this package: the SVI and SSVI
  fits use `least_squares`.
- **Not ported from `volcalc`:** the free-discount-factor fit, the pairing of trade prints, the
  leverage and the surface trade sign, the second level of a fallback slice (its plan F2),
  model-free IV, the moments, the strikes at fixed deltas.
- **The fake market** prices a PM-settled option to the close and an AM-settled one to the open
  (decided 2026-11-24), while its `expires-at` stays 16:15 for SPY and AAPL. SPY and AAPL pay a
  quarterly dividend, and their options are priced on the escrowed forward. The metrics state
  the dividends as the live documents do.

The surface package (WP-1.1), part 2: the pool and the fit service. **Proposed 2026-11-27 and
decided the same day (owner), before it was built. Built 2026-11-28 as decided.** No decided item
had to change. What the decision left open is in the second list: proposed while building and
**decided 2026-11-28 (owner): every item as proposed.** The signatures are in `s3t.system.pool`,
`s3t.analysis.surface` and `s3t.analysis.surface_task`. PRF-05 is measured
(`docs/measurements.md`, 2026-11-28).

- **The pool** (PRF-05): a `ProcessPoolExecutor` with the start method `spawn` on every
  platform, `[numerics] workers = 2`, started by the first fit and not with the backend. Its
  module is `s3t.system.pool`, which imports no numerics. Plain values cross the boundary:
  `SliceInput` records in, a `Surface` back. Everything of a fit runs in the worker: parity,
  the IV of the mids, SVI, SSVI, the checks. A worker gets a null log handler, or the ported
  solver's warnings reach the terminal.
  - As built: the executor itself is built by the first task, and it starts a process only when a
    task finds no idle one. A worker imports `s3t.analysis.surface_task` and the pricing core.
- **The service** (`s3t.analysis.surface`): a view takes a watch on an underlying and releases
  it. While watched, a fit every `[surface] refresh_s = 30`, skipped when no quote of its set
  changed, and a fit on demand. Each fit starts warm from the one before.
- **Its subscriptions:** one consumer, in the class of the views while watched. Every open
  expiration gets `core_strikes = 6` each side of the money, calls and puts: a forward and an
  at-the-money IV. Expirations within `max_dte = 90` also get the out-of-the-money strikes out
  to `wing_deviations = 3`, thinned to `wing_strikes = 30` a side. That is about 2,300 pairs
  for SPY (computed, not measured). A cut by the budget shows as `sparse` slices.
  - As built: of an option only the quote is subscribed, so a contract is one pair. On the
    synthetic chains the sets are 1,460 pairs for SPY, 1,934 for SPX and 591 for AAPL (counted
    in the tests). The synthetic chains list fewer strikes than the live ones.
- **Which quotes a fit uses:** stored values whether live or not; the result carries its data
  time and the count of inputs that were not live. No slice after its settlement instant.
- **Both are in the composition and in the health route** (SEC-08): the records `pool` and
  `surface`. A backend in which no view takes a watch starts no process, registers no consumer
  of the feed and no taker of the market state, runs no task of the service and reads nothing
  from the broker for it (tests, on the composition and on the real process). Nothing takes a
  watch yet: the `chain` topic of WP-1.2 is the first.

**Proposed 2026-11-28 (WP-1.1, part 2) and decided the same day (owner): every item as proposed.**

1. **The set is chosen in steps.** The reach of the wings needs an at-the-money IV, and there is
   none before a fit. So: the quote and the trade of the underlying first, then the cores around
   its price, then the wings from the `atm_iv` of each slice of the first fit. A slice without
   one takes that of the slice nearest in time.
2. **The set is kept stable.** Wings are thinned on a fixed lattice: every n-th listed strike by
   its index, n from the count of strikes in reach. The core of an expiration moves when the
   money has moved by 2 strikes. Its wings are chosen anew when the money has moved by 15% of
   their reach or the reach has changed by 15%. Without these rules every fit would change
   subscriptions.
3. **The order of the demand** is spots, then the cores of all watched underlyings, then the
   wings, each from the nearest expiration on and from the money outwards. A short budget
   (SUB-03) then cuts the farthest wings first, and every expiration keeps its forward.
4. **The spot** is the mid of the quote for a stock or an ETF, else the last trade. For an index
   it is the last trade: its quote is too wide to be a price (note B, section 5).
5. **While a set fills** the service looks every 2 s instead of every `refresh_s`. A set has
   filled when the feed has nothing left to send and 3 looks in a row brought no new value. The
   feed sends 150 changes a second in the order of the demand, so the pairs of one underlying
   can wait for those of another. A first version judged by the looks alone. With three
   underlyings at once it called a set filled while 1,895 pairs were still to be sent (found by
   the timing tool; the count is from the test that now holds the rule).
6. **A fit on demand** runs at once, whatever has changed. Before the first values of a set are
   there it waits for them.
7. **A futures product is not fitted yet.** A watch on `/ES` has a problem and no surface, as an
   unknown symbol has. The pricing side is there (PRC-05: the option of a future takes the price
   of its future); the chain of a futures product and the price of each future are not wired.
8. **The last release of an underlying drops everything of it at once:** the subscriptions, the
   last surface and the warm start. A grace period belongs to the view that holds the watch
   (WP-1.2).
9. **How a view reads:** the latest fit, the next one after a given number, and a fit on demand.
   There is no topic and no route for a surface in this part.
10. **Failures.** A fit that fails is counted and logged (the first and then every hundredth),
    and the last surface stays with its data time. A worker that dies breaks the executor; the
    task fails and the next one builds a new executor. A fit has no time limit: one task cannot
    be ended without ending its process, and the fits are bounded by their iteration limits.
    The broker's documents are read once per New York day of the data; when that fails, it is
    tried again and the documents of the day before stay in use.
11. **A worker ignores SIGINT,** which a terminal sends to every process of the group; the
    backend ends its workers when it closes. **A worker ends when its parent is gone:** it looks
    every 2 s. A worker of a plain executor waited for work for ever after its parent was killed
    (seen 2026-11-27, and a test).
12. **Left out of a set:** an expiration of an option root that is not standard, and one whose
    settlement instant the calendar cannot give. The health record counts them per underlying.
    - A root is standard when the broker's chain type says exactly so. An adjusted root (after a
      split, a special dividend, a merger or a spin-off) delivers something else than 100 shares
      of the underlying. Put-call parity on the underlying's price does not hold for it, and its
      slice would enter the SSVI shape of the whole surface.
    - Weeklies, dailies, quarterlies, end-of-month expirations and the roots SPX, SPXW and SPXO
      are standard.
    - In the 134 chain documents that `tt` captured (9 symbols) every chain type is standard
      (counted 2026-11-28). An adjusted root of the live broker, and the text it has for the
      type, were not seen. A root with an unexpected text is left out and counted.
    - The chain view of WP-1.2 can list such a root. It has no surface IV and no market-implied
      probability, and the view has to say so.
13. **The key of a slice** is the option root and the expiration date, `SPXW:2026-12-18`. The
    result maps each key to the root, the date and the settlement instant.
14. **The fit's own settings** (`s3t.pricing.surface.Settings`) stay `volcalc`'s values. They
    are not in the configuration.

Facts found while building:

- **With `spawn` a worker runs the main module of its parent again,** unless that is the
  `__main__` of a package (the standard library's rule, read in its source). So a worker of
  `python -m s3t` imports nothing of the backend, and a worker of a tool started by its path
  (`tools/live_day.py`, `tools/e2e_backend.py`, `tools/timings.py`) imports that tool. It costs
  start time and memory in those tools only.
- **The memory of the workers is not in PRF-09.** The bound is on the backend's own process. A
  worker's memory is measured with PRF-05 (`docs/measurements.md`).
- **An index without a last trade has no spot,** and then no core is chosen. Not seen; the
  broker sends the last trade on subscription.

The chain package (WP-1.2). **Proposed 2026-11-28 and built the same day; decided the same day
(owner): every item as proposed,** the expected move as Tastytrade's straddle blend among them
(item 11). The signatures are in `s3t.analysis.chain`, `s3t.pricing.chain`, `s3t.pricing.moves`,
`s3t.refdata.metrics`, `s3t.api.chain_rows` and `s3t.arrow`, the messages in
`proto/s3t/wire/v1/chain.proto` and `channel.proto`. The facts on the broker's earnings and IV
fields are in note B, addendum "WP-1.2". PRF-03 is in `docs/measurements.md`.

1. **One service for all chain views** (MKT-04). The views compute nothing. The service holds the
   union of their contracts, has one taker of the market state, and makes one call of the pricing
   core per flush (`contract_values`): Black-76 IV for every contract due, then the spot Greeks
   (`carry.proportional_greeks` for an index, `escrowed_greeks` with `carry.implied_pv` for a stock
   or an ETF, as decided at WP-1.1). No Greeks without an IV. The flush runs on the event loop.
2. **What is due.** A contract whose bid or ask changed (a change of sizes alone is not), whose
   expiration's forward moved by 1 basis point or more since it was computed, or that was computed
   30 s ago or more. The market state flushes only when something changed, so the service's timer
   of 5 s per underlying looks for aged contracts and settled expirations too. From the settlement
   instant on nothing is computed, also on an early close: the quotes are shown without an IV.
3. **The forward of an expiration** (MKT-05): the latest surface fit's, scaled by the spot's move
   since that fit. Without one, a stock or an ETF takes the model forward; an index has none until
   the first fit, a few seconds after the watch. The service takes one surface watch per
   underlying and holds it as long as a view or its grace period lasts.
4. **The topic's arguments** (SUB-05). An underlying and at most `[chain] most_windows = 8`
   windows. A window is an expiration key (`SPXW:2026-12-18`) and a range of strikes, both ends or
   neither; without a range, the `around_strikes = 20` strikes each side of the money (the
   forward). A window holds `most_strikes = 120` at most. More is refused as invalid. A changed
   window is a new subscription, as the protocol says. *Since 2026-12-04 a window is the rows in
   view and changes while the subscription runs; the topic also takes the rows of the list in
   view and whether open interest and volume are shown ("WP-1.4D, part 2").*
5. **The wire.** `Chain` (in `channel.proto`) carries a head (the underlying, its price and
   source, the stale age, the next earnings date), every open expiration in a snapshot and the
   changed ones later, the rows of the windows, and the notes. An expiration carries its key, root,
   date, settlement and instant, kind, multiplier, whether it is standard, its strike count, its
   forward and source, the surface's at-the-money IV, the expected move and its rule, the broker's
   IV, the ex-dividend dates with their projected mark, whether the earnings fall before it, and a
   note. A row carries per side the symbol, bid, ask, sizes, quote time, a stale mark, IV, delta,
   gamma, theta, vega, the source of the Greeks (own, broker, none), volume and open interest; the
   strike's IV is the out-of-the-money side's. Two note kinds are new: left out, and window.
6. **Pairs per contract:** quote, then the broker's Greeks, then summary (open interest) and trade
   (volume). All quotes of the open views first, from the money outwards, so a short budget cuts
   the extras of the far strikes first. The underlying's quote and trade come before everything.
   The chain's consumer is registered before the surface's, so the visible rows come first in the
   class of views.
7. **The grace period** (SUB-04): `[chain] grace_s = 60`. The pairs of a closed view move to a
   second consumer, `chain-held`, in the background class, until it ends. *Gone since 2026-12-03:
   the feed holds the released pairs of every consumer ("WP-1.4D, part 1").*
8. **Stale** (MKT-06): `[chain] stale_after_s = 120`, a guess to be judged in use. The age runs
   from the quote's own bid or ask time where the feed gives one, else from its receipt. Each side
   has its mark; a row is sent again when a mark flips. Not caught: the first event after a
   subscription, which is the broker's current value with a fresh receipt time.
9. **Units:** trader units with a multiplier and a quantity of 1, that is per share (requirements
   4.6). The broker's fallback is taken to be in the same units; WP-1.9 checks them.
10. **The quoting tick** of a contract is the tick of its expiration at the mid; it widens the IV
    gate (from WP-0.2).
11. **The expected move** is Tastytrade's chain number: 0.6 the straddle at the money, 0.3 the
    first strangle, 0.1 the second, from the mids (`backtester` `em_platform`, ported with its
    tests). It is centred on the strike nearest the forward: the source takes the spot, and a long
    expiration's quotes around the spot are not in the surface's core. The at-the-money IV of the
    surface is carried beside it, for an IV form later (R2's cone). That the blend matches the
    platform rests on third parties (`backtester`'s note); WP-1.9 compares it.
12. **Earnings and the IV per expiration** (REF-03, GEN-09). `MarketMetrics` has `EarningsFacts`
    (report date, before the open or after the close, estimated) and `ExpirationIV` (date,
    settlement, IV). A per-day cache of the metrics (`s3t.refdata.metrics`) serves the dividends and
    the chain with one request. An earnings date counts for an expiration when it falls before the
    settlement instant: before the open at 09:30, after the close at 16:00, an unknown time at the
    start of the day. A report date in the past is not shown.
13. **Arrow** (API-06). `pyarrow` 26.0.1 (Apache-2.0; released 2026-11-03; 135 MB installed) is a
    runtime dependency. `GET /api/chain/{underlying}/{expiration}` (since
    2026-12-20 `GET /api/chain?underlying=&expiration=`) sends every listed strike of the
    expiration as one Arrow IPC stream, with the columns of the topic's rows and the expiration's
    figures as the schema's metadata. Values are filled where the backend holds them, NaN
    elsewhere, never null. The route takes no subscription and no watch. The frontend's reader
    comes with WP-1.5.
14. **The solver's warning** is let through the first time and then every hundredth time, with its
    count, by a filter on the logger of `s3t.pricing.bsm` (requirements 4.6, "PRC-01 and logging").
15. **Not served:** a futures product (a note, as the surface has). An adjusted root is listed with
    its quotes and the broker's Greeks, marked; its note says it has no forward, no own IV and no
    surface.
16. **New:** the feature `chain` (T1, unavailable without it); the health record `chain`.

Facts found while building:

- **The fake's theta holds the forward fixed** while its delta and gamma are against the spot. The
  application's theta holds the spot fixed (decided 2026-11-22), so the two differ by the carry
  r S delta / 365: -0.0348 for an at-the-money SPY call 21 days out (computed and seen in a test).
  IV, delta, gamma and vega agree to the third or fourth decimal.
- **A flush has a fixed cost of about 4 ms** beside its cost per contract: the forwards of every
  expiration, and the gathering of the inputs. So the recording's 160 contracts take a median of
  4 ms a flush where the synthetic market's 2,160 take 14 ms. Per contract real quotes cost the
  same as synthetic ones: the call on 1,000 rows made of the recording's contracts takes 6.3 ms,
  on 1,000 synthetic contracts 5.9 ms (`docs/measurements.md`). A guess while building, that the
  solver runs longer on real quotes, was wrong.
- **A view's part was as costly as the flush** for a view of 600 rows, because nearly every row
  changes with the spot: up to 56 ms under load. Two changes brought it to 8.7 ms at most on an
  idle machine (measured): the quote times are read as a column of the market state
  (`MarketState.instants`) and not as records, and a row and its sides are named tuples, not frozen
  dataclasses.
- **The synthetic market's own tick** takes 77 to 175 ms of the event loop each second with about
  12,000 subscribed pairs (seen under load). The lag of a timer on the synthetic market is the
  fake's; the application's own steps are timed apart.
- **Minutes before the close few 0DTE contracts can be inverted:** 2 of 80 four minutes before
  (the rest are unidentifiable or without a bid). They show the broker's Greeks, marked.
- **The replay answered a metrics read only as it was recorded,** and a capture reads several
  symbols at once while the services read one. It now answers from every recorded read that holds
  the symbol. The surface could not run on a recording before this.
- **The bulk route is the first answer that is not a typed record.** The test of API-02 names it
  as the one exception. pyarrow has no type information; `s3t.arrow` is the one module that imports
  it, outside the strictly checked edge.

The ticket package (WP-1.3). The signatures are in `s3t.pricing.payoff`, `s3t.pricing.margin`,
`s3t.analysis.ticket`, `s3t.analysis.strategy`, `s3t.analysis.tickets`, `s3t.store.tickets`,
`s3t.api.ticket_rows` and
`s3t.api.ticket_routes`, the messages in `proto/s3t/wire/v1/ticket.proto` and `channel.proto`, the
tables in migration `0003_ticket.sql`.

**Decided 2026-11-28 (owner, WP-1.3 plan):**

- **A working ticket and saved copies** (STO-05, WB-09), as the mock-up does it. The working ticket
  has an id, lives in the backend, and every window follows it. Save writes a copy under its name
  with the context snapshot; a copy of the same name, underlying and source is replaced and keeps
  its id. Load puts a copy's body in place of the working ticket's. An edit never touches a copy,
  so a copy's snapshot always fits its legs. Two tables: `ticket` and `saved_ticket`. The other
  way, one ticket that is changed in place, was not taken.
- **A mark on each stored ticket** of the source of its data: `live`, `fake` or `replay`. It
  settles the item left open at WP-0.7 ("one state file for every broker"): the state file stays
  one. Lists show the tickets of the running source only. A ticket of another source is refused
  by id, with the reason. The selection is kept per source too. Each later table of this kind
  (drawings, alerts) needs the same column. The other way, a state file per source, was not
  taken: the password and the settings would have been per file.

**Proposed 2026-11-28 (WP-1.3), built the same day, and decided the same day (owner, WP-1.3
review): every item as proposed, except item 14, which the owner changed.** Asked one by one:
items 2, 3, 4, 11 (the bound), 14 and 19. The others were accepted together.

1. **The record.** A ticket belongs to one underlying. A leg is an option (the key of its
   expiration as the chain has it, a strike, a right) or stock, with a signed whole quantity:
   contracts or shares, positive bought. A held leg has its purchase price (WB-14). A held and a
   new leg of one contract are two legs; two legs of the same kind and contract are refused. At
   most `[ticket] most_legs = 16`. **Since WP-1.6Z (decided 2026-12-09):** a quantity may be 0,
   and a leg may be left out (`out`); such a leg is a leg of the record and counts for no figure
   (below, "WP-1.6Z").
2. **One basis for the held legs of a ticket** (WB-15): from the purchase price, or from now.
   WB-15 could be read as a switch per leg; the mock-up has one for the ticket, and so it is.
   WB-15's wording was made exact with this decision.
3. **Prices are per share of one unit, credit positive.** A unit is the new legs divided by what
   their quantities have in common, so two iron condors are quoted as one, as a broker quotes
   them. The mock-up shows twice the price. The ticket carries the units and `per`, the dollars
   of one point of price: 100 times the units, or the shares when the new legs are stock alone.
   Mid, natural and limit cover the new legs only (WB-15).
4. **The limit** (WB-12) is unset while it follows the mid. An entered limit is stored signed, so
   it keeps its side when the mid crosses zero. The mock-up's limit has no side of its own and
   takes the mid's. An entered limit is the entry price: one adjustment in dollars to the P/L of
   the whole ticket.
5. **The marks of the legs come from the chain service** (principle 5). A ticket that is shown
   holds chain views with one window of one strike per option leg, 8 windows a view. Quote, IV,
   Greeks, their source and the stale mark are the chain's. `ChainView.pricing` is new: the
   forward, the remaining time and the discount factor of an expiration as of the last flush.
   There is no second subscription logic. A window subscribes both sides of its strike, so a leg
   costs 8 pairs (counted in the code, not measured).
6. **The IV a leg is valued with** (PRC-13): the own one; else the broker's, marked; else the
   surface's smile at the strike, marked `surface`; else none, and the ticket is not valued
   before its expiry. A stock leg takes the price of the underlying.
7. **The value at another price and date** (PRC-09). Each contract keeps its IV (product
   definition 11.1). An index: the forward is the price times a carry factor that shrinks with the
   time left. A stock or an ETF: `F = (x - PV(t)) e^(r rem)`, with today's PV the one the forward
   implies, as the chain's Greeks take it, and the share still unpaid at t from the dividend
   schedule; without a schedule it falls in a line to nothing. So today's column at today's price
   is each contract's price, and its slope is the chain's delta (tests).
8. **The payoff** (PRC-08) is the P/L at the settlement instant of the first expiration that has
   not settled, without a volatility shift. With one expiration it is a broken line and exact.
   With later expirations the later legs are valued by the model: the figures are then values of
   a model, not bounds, and the ticket says so (`exact` false). Plan 3.4's "exact to the cent"
   holds for one expiration.
9. **Unlimited** is decided by the slope above every strike: the shares and the calls times their
   multiplier do not sum to zero. Towards zero nothing is unlimited; the value at a price of
   zero is carried (WB-17's mark). An unlimited maximum is a flag and no number on the wire.
10. **A breakeven** is a price at which the ticket passes between profit and no profit; a P/L of
    exactly zero is no profit. For several expirations they are found on a scan of 600 steps from
    zero to 3 times the larger of spot and highest strike, each step refined by 64.
11. **The grid** is a REST answer as a typed record: `POST /api/tickets/{id}/grid` with the price
    range, the counts and the shifts. The dates are evenly spaced instants from now to the horizon,
    so a ticket that expires today has a grid. Values are dollars to the cent. It is computed on
    the event loop. Bounds: 400 prices, 100 dates, and `[ticket] grid_values = 120,000` values
    (legs by prices by dates): the grid of PRF-01 for up to 10 legs. **Changed while building:** the plan named the process pool for a
    grid that is too large for the loop. On a loaded machine the largest grid of the first bounds
    (16 legs, 400 by 100, 640,000 values) took 84 ms at the median and one of 198,400 values 53 ms
    at most, against PRF-05's 50 ms (under load, not measurements). On an idle machine the
    largest grid of the bound, 118,400 values, took 12.0 ms at most (measured,
    `docs/measurements.md`). A bound on the size keeps one path; a pool path would add a second
    one and the start of a process. The bound was set under load and is cautious.
12. **What-if** (PRB-12): a shift in volatility points added to each contract's IV, one for all
    legs, and optionally one per expiration key in its place. A shifted IV is floored at 1 point.
    **Since WP-1.7R, part 2 (2026-12-14)** the grid's answer names each expiration with a leg
    that was held there (`floored`; section 3, "WP-1.7R, part 2").
13. **Buying power** (PRC-11): the Reg-T requirement of all legs by the model taken from
    `backtester` (commit 0a296d2, with its tests), with the rules of `[ticket] margin =
    "tastytrade"`, and the effect of the new legs: the requirement of all, less that of the held
    legs alone, less the cash the new legs bring at their entry price, less the value of new
    stock. Both are named "Reg-T estimate". Nothing compares them with the platform yet.
    - Not ported: the functions that read a contract's name, and three settings of the
      backtester's engine. Kept though the application does not call them: the pairing cache and
      the order rule, because the ported lifecycle tests run through them (the plan had named
      them as left out).
    - As in the source: a naked put and a naked call of different expirations are margined as a
      strangle.
14. **The strategy name. Changed by the owner (2026-11-28):** the naming is a module of its
    own, `s3t.analysis.strategy`, so that it can be extended and names a position of the account
    later (R5) by the same rules. Its input is a position, the net shares and net option legs of
    one underlying; its output is the name. The rules are a list of functions tried in order; a
    new structure is a new rule. A held leg and a new leg of one contract are added up first.
    - The names: stock, long and short single options, the four verticals by type and side as
      `tt` has them (put credit spread), calendar, diagonal, straddle, strangle, butterfly, iron
      condor, iron butterfly, covered call, protective put, collar; anything else is "Custom, n
      legs".
    - Sizes matter. Two legs of one right and one expiration in unequal sizes are a **call or put
      ratio spread** when more are sold than bought (+1 at 100, -2 at 105), and a **ratio
      backspread** when more are bought. The proposal had called both custom.
    - **Shares cover options 100 a contract.** A short call is a covered call when the shares
      cover it: 150 shares and one call are a covered call, 50 shares and one call are custom.
      Protective put and collar follow the same rule. The proposal had asked for exactly 100
      shares a contract.
    - The mock-up checks no sizes and names a 1 by 2 a vertical.
15. **The generated name** (WB-09): strategy, symbol, the first expiration, and the last one when
    they differ: "Iron condor SPY 18 Dec". The backend makes it; the record has a name only when
    the user gave one.
16. **Storage** (STO-05). An id is 12 hexadecimal characters. The body is JSON with a version.
    An edit names the revision it was made from, and one made from an older revision is refused
    (409), so two windows cannot overwrite each other unseen. Working tickets are never deleted
    by the application itself; there is a route for it.
17. **The context snapshot** of a saved copy: the time, the underlying's price and its source,
    per leg the symbol, bid, ask, mid, IV and Greeks with their sources and the stale mark, per
    expiration the forward, the surface's and the broker's IV and the expected move, and the
    totals. A number that is missing is null. Save waits at most 5 s for the first values of a
    ticket that no window shows, and stores what there is.
18. **The `ticket` topic** (API-05): by id. Every message is the whole ticket: record, marks,
    totals, payoff, buying power. One evaluation per ticket serves all its subscribers; it is
    made again when the chain says that something of the legs changed, on the event loop. Edits
    go by REST and reach every subscriber. A ticket that is deleted ends its subscriptions.
19. **The selection** (API-07): a new topic `selection` with the symbol and the id of a working
    ticket, read and set by `/api/selection`. A ticket's underlying is the selected symbol. It is
    kept in the settings, per source. API-05's list has no such topic; it is added here. It
    serves no feature: it needs no data.
20. **The routes:** `/api/tickets` (create, list by underlying), `/api/tickets/{id}` (read,
    replace, delete), `.../save`, `.../load`, `.../grid`, `/api/saved-tickets` (list by
    underlying), `/api/saved-tickets/{id}` (read with the snapshot, delete), `/api/selection`.
    A list is a record with one field, as API-02 asks. 404 for a ticket that is not there or of
    another source, 409 for an older revision, 422 for what is no ticket, 503 for one that cannot
    be valued now. Until WP-1.6Z a quantity of 0 was no ticket ("a quantity is not zero"); since
    2026-12-09 it is a leg, and the bound says "a quantity is at most N".
21. **PRC-10:** the ticket says when one of its options can be exercised early and is valued as
    if it could not. The exercise style of a root is read once from one of its contracts, as
    `Instruments.exercise` does; while it is not known, a stock's or an ETF's option counts as
    American. The assignment flag is WP-1.4's.
22. **New:** the feature `ticket` (T1, unavailable without it); the health record `tickets`; the
    section `[ticket]`; the purity rule of `pricing` allows `collections` (the ported model's
    `Counter`).

Facts found while building:

- **PRF-01, measured on an idle machine** (2026-11-28, `docs/measurements.md`): the grid took
  3.7 ms at the median and 5.7 ms at most by the service, 5.8 ms at the median by its route with
  the answer as JSON; an evaluation 0.6 ms (one expiration) and 1.0 ms (a calendar) at the
  median. The first runs of the tool were made under a load average of 15 and took about twice
  as long.
- **Rounding the grid's values to the cent** makes the answer smaller: 12,000 values were 234 kB
  of JSON at full precision and are 87 kB to the cent (seen in two runs of the tool).
- **The mock-up's Load list is not filtered by symbol,** though its heading and WB-09 say so. The
  backend's list is of one underlying.
- **`tt` is not a git repository,** so PRC-03 has no commit to name for it. Its payoff functions
  are scalar and of one expiration; only their rules were taken, and the payoff is written new.

The review of 2026-11-28 (WP-0.1 to WP-1.3). The findings are in the plan, section 8; the fixes
are the package WP-1.3R. **Decided 2026-11-28 (owner):**

1. **The fixes come first.** No new package starts before WP-1.3R.
2. **A leg without a bid** (it has no usable mid) is valued by the pricing model at the
   surface's IV at its strike. The value is shown as an estimate, and so are the ticket's total
   value and its Greeks, because they contain it. Until then such a leg left the whole ticket
   without a value. The detail (the cap at the ask, a leg without a smile, the fields of the
   wire) is proposed by WP-1.3R, part 2.
3. **Broker-neutral design is the goal** (GEN-09, amended). The interface, the wire and the
   screens name what the application needs, not how Tastytrade provides it. A deviation is
   allowed only where the neutral form would cost a significant regression (speed, a function
   that would be lost, a guarantee of safety), and it is written down with its reason where it
   is made. The first changes are WP-1.3R's: the streaming token leaves the `Broker` protocol,
   and the status of the broker's connection becomes a neutral state with the broker's own
   detail beside it.
4. **A first comparison with OptionStrat now,** not only at WP-1.9. The market is closed while
   it is made, so quotes are stale: it covers the figures at expiry from entry prices typed the
   same into both tools. The lines before expiry and the Greeks are compared on a trading day.

Proposed in the review and not decided: a second reference market for the service tests, with
numbers computed outside the application.
**Decided 2026-12-04 (owner):** it is built, as the small package WP-1.4T of the plan: a market of
made-up numbers that differs from the defaults, with expected values from a generator that
imports nothing of the application.

**WP-1.3R, part 1 (2026-11-28): the backend's robustness.** The brief of the part is decided
(plan, section 4). The details below were proposed in the plan of the part and are built so.
**Decided 2026-11-28 (owner): every one of them, items 1 to 12, as proposed.** Item 1 came
with the rule for `make properties`, item 2 after its effect was explained, the rest together.

1. **The property tests draw the same examples on every run** (decided 2026-11-28, owner). Two
   hypothesis profiles in `backend/tests/conftest.py`, chosen by the variable
   `HYPOTHESIS_PROFILE`. `check` is the default and the one of `make check`: no deadline,
   examples derived from the test, the example database not read. `explore` is the one of
   `make properties`: no deadline, new examples, the database kept. A falsifying example found
   there is pinned with `@example` beside its fix. **`make properties` is run before a package
   is closed** (the same decision; plan, section 1, definition of done), on an idle machine or
   with the background jobs niced, the load average recorded. With the deadline off its one
   time limit is hypothesis's check for inputs that take more than 30 s to draw.
2. **Every error of a REST request is a broker error** (decided in the brief). An answer that
   cannot be decoded is retried like a network error and ends as `BrokerUnavailable` (decided
   2026-11-28, owner). The reason: such a body is most likely a transfer that was cut, and
   every call of the client is a read or the token call, so trying again changes nothing at
   the broker. An answer that decodes and is not JSON stays a `BrokerProtocolError` that is
   not retried. Neither was ever seen from Tastytrade.
3. **The stream session's loop survives an error it does not expect** (decided in the brief).
   Decided for "logged once": the trace is logged when the kind of the error is new, and again
   after a session that connected. Every occurrence is counted (`StreamStatus.loop_errors`) and
   is the reason of the phase `disconnected`. The trace is redacted before it is logged.
4. **A token call is final only for the grant** (decided in the brief). Decided: final is HTTP
   400 or 401 with the OAuth error `invalid_grant`, `invalid_client` or `unauthorized_client`
   (RFC 6749, section 5.2). **Not measured:** how Tastytrade answers a revoked grant was never
   seen. If its answer has another shape, the client keeps trying and says why.
5. **The token endpoint is not hammered then** (decided). When a token call has used its five
   tries on a 4xx that is not of the grant, the next token call is not made for 30 s, the
   longest wait of BRK-04. Reads in between fail at once with the error kept. As built, the
   hold follows a 4xx only: after a server error or a network error the next read tries at
   once, as before.
6. **The status says so** (decided): `RestStatus.last_error` and `last_error_at`, in the
   health record. `auth` stays what the token is. The status line of the app shows it with the
   change of `status.proto` in part 2.
7. **A pair that left the grant and came back keeps its value** (decided in the brief, which
   left the way open). Decided: keep, not ask again. The market state serves the values of
   granted pairs only, from the moment the grant changes. The value of a pair that is not
   granted is kept aside while the connection still holds the pair, takes its events, and
   comes back when the pair is granted again in that time. Keeping costs no subscription
   change. Asking again would cost two changes a pair and rest on the server sending a value
   after a remove and an add, which is not measured (seen for one pair on 2026-12-03: "WP-1.4D,
   part 1", the live check). For it the feed interface has `held()`:
   the pairs the connection holds for certain, each with the number of the send that added it,
   so that a value kept under one holding is never served under the next. A removal that a
   rate error followed is in doubt: its pairs are not held, the removal is repeated, and a
   pair of it that is wanted again is added again.
8. **The session counts pairs** (decided in the brief, which left the way open). Decided: the
   session keeps the keys of the current connection, event type and stream symbol, and not
   "the manager counts". The cap is the backstop against a fault of the manager, so it must not
   rest on the manager's count. A candle's start is not in the key.
9. **A refused or failed subscription message** (decided in the brief: counted, and the fill
   not called complete). Decided for what follows: what was sent for that event type in the
   2 s before is not held for certain any more, and the manager sends nothing until the demand
   changes or a new session opens, the rule the hard cap has. What the server refused it
   refuses again, and a loop would spend the change budget. The count is
   `refused_messages` in the health record. As built, the 2 s also take back a message that the
   server did accept just before; it is sent again when the manager sends again.
10. **A chain document has an age limit** (decided in the brief; the value decided with the rest): 1 hour on
    the time of the data, `[instruments] chain_max_age_s`, 60 to 86,400. An estimate: when the
    broker changes a chain document was not measured. As built: the chain service and the
    surface service ask again when their chain is over its age; a document that says the same
    stays the same record, so no view is built anew for it; a read that fails gives the record
    held, is logged, and is tried again after 5 minutes.
11. **The time of a loss** (decided in the brief). Decided: `Lost.at` is the receipt time of
    the last batch lost, and `live_since` is set to it.
12. **Smaller, as the brief says:** the scope guard warns once for a client when the access
    token is not a JWT with a scope, and uses the token; a candle start without a zone is
    refused where the subscription is made (`Sub`), and a missing start is the session's clock.

New in the health record and not on the wire: `stream.loop_errors`, `rest.last_error` and
`last_error_at`, `subscriptions.refused_messages`, `market.aside` (values kept aside). The day
run's samples take them.

**WP-1.3R, part 2 (2026-11-28 and 29): the ticket, the surface and the broker interface.** The
brief of the part is decided (plan, section 4). The details below were proposed in the plan of
the part. **Decided 2026-11-28 (owner): the plan as proposed.** Two things changed while
building: item 6 (a second text beside the note) and the lower bound of the setting in item 5
(0.01, where the plan said 0.1). **Decided 2026-11-29 (owner): both as built.** Items 1 to 12
are built, on the fake broker only.

1. **A changed demand does not wait for a turn** (decided in the brief). The manager's wait for
   a chunk's turn ends when the demand changes, when a session opens or closes, and when the
   server sends a notice. The grant is then computed after the gathering time, whatever the
   pacer holds back. A wait that is ended costs no change: the pacer counts only when it lets a
   chunk through.
2. **One rule for a dividend that the forward implies and the schedule does not hold**
   (PRC-02, PRC-09). On a parity forward the PV of a stock's or an ETF's dividends is the one
   the forward implies. Where the schedule has a dividend before the expiration, that PV
   follows the schedule. Where it has none, it runs out in a line to the settlement:
   `PV(t) = PV e^(r t) (tau - t) / tau`. Theta and charm are the time derivative of that rule
   (`theta += delta PV / tau`, `charm += gamma PV / tau`, raw), so the chain's theta is the
   slope in time of the ticket's grid. Until then theta held such a PV fixed.
   - The reason for the line: held fixed, the value before the settlement does not meet the
     payoff at the settlement. A value without a schedule is mostly carry (a rate that
     differs, a borrow cost), which runs out with time; the index route treats its implied
     yield the same way.
   - Measured on a made-up case (spot 100, 60 days, implied PV 3.00, no schedule): theta was
     -0.0365 a day and the grid's slope -0.0152; both are -0.0152 now. On the synthetic market
     (AAPL with the broker stating no dividend): -0.1495 against -0.1411 before.
   - What it costs: in the last hours the term divides a noisy PV by a short time, as the
     index's implied yield does. The chain's test against the synthetic market's Greeks passes
     with its tolerance unchanged.
   - Not taken: splitting the implied PV into the scheduled part and a rest.
3. **A stock leg on an index is refused** when a ticket is made, changed or loaded: 422, "an
   index has no shares". The broker is asked what the underlying is only for a body with a
   stock leg. If it cannot answer, the edit is refused as not checkable now (503). A symbol the
   broker does not know is left to the evaluation, as before. A ticket stored before the rule is
   valued as it was and carries a note.
4. **A fitted slice says how it ended** (PRC-06). Two marks beside the status: `at_limit` (the
   solver that gave the smile stopped at its limit of evaluations) and `loose` (the RMS
   distance of the smile to its fitted quotes is above the bound). **The status stays what it
   was:** `ok` means free of arbitrage and decides the fallback. Whether a loose slice should
   take the fallback is for the study on real quotes (WP-1.4).
5. **The bound: `[surface] max_rmse_volpts = 1.0`**, 0.01 to 10 (the lower end decided
   2026-11-29, owner: the plan said 0.1, below which the synthetic market has no smile to
   mark). An estimate. Seen on the
   synthetic market: 0.006 to 0.1 points for an own fit, 0.03 to 0.06 for the fallback smile; a
   smile that cannot meet its quotes (a frown) ends `ok` at 1.47 points. Not measured on real
   quotes. Until this part nothing of `[surface]` reached the fit; this setting does.
6. **Where the marks go.** The health record counts them per underlying (`loose`, `at_limit`).
   The chain's expiration has `smile_model`, `smile_rmse`, `smile_loose`, `smile_at_limit`,
   and the Arrow metadata the same. The limit alone is not said in words: on real quotes it is
   the usual end of a fit (687 of 779, `docs/measurements.md`). **Changed while building
   (decided 2026-11-29, owner):** the words are a text of their own, `smile_note`, beside the expiration's
   `note`. The plan had put them into `note`; but `note` means "its contracts have no own IV",
   and the code and a test read its presence that way. `smile_note` says a loose smile with
   its distance and the bound, and a smile that is the fallback of an own fit that failed.
7. **A leg's IV source** has a new value, `surface_loose`: the smile at the strike, of an
   expiration whose smile is marked. A leg whose IV or value comes from the smile carries
   what the smile says of itself in its note, and "beyond the fitted strikes" when its strike
   lies outside the strikes the smile was fitted on.
8. **A leg without a usable mid is valued by the model** (decided 2026-11-28, owner; PRC-08,
   PRC-11, PRC-13). The detail, as built:
   - Which legs: an option that is listed and not settled, whose quote gives no mid (no bid
     above zero, no ask at or above the bid, or no quote yet), on an expiration with a smile
     and a forward. Without a smile or a forward it stays without a value, and the ticket says
     what is missing.
   - The value: Black-76 at the smile's IV at the strike, on the forward, the time and the
     discount factor that the chain holds for the expiration. Not above the ask where there is
     one; not below the bid where there is one (a bid without a usable ask).
   - Its IV is the smile's (source `surface` or `surface_loose`). Its Greeks are the pricing
     core's at that IV, in the chain's units, with the new source `surface`.
   - The marks: `estimated` on the leg, on the ticket and on the grid's record; one note on
     the ticket. The ticket's flag covers its prices, P/L, Greeks, payoff figures and margin.
   - A new leg's entry is the model's value. The natural price stays the quote's.
   - The snapshot of a saved copy has `estimated` per leg and for the ticket. Its version
     stays 1: keys are added, none changes.
   - Accepted: a leg whose first quote has not come yet is estimated for that moment.
9. **Seen while testing it:** with a wing as far as the synthetic market's highest strike, the
   Reg-T estimate of the condor is the short call's own requirement (12,190 dollars), not the
   width of the spread (18,100). That is the ported model's rule for a spread whose long leg
   gives less relief than the naked formula. It is not compared with the platform (WP-1.9).
10. **The broker interface is neutral** (GEN-09 as amended; decided 2026-11-28, owner).
    - `quote_token()` is no call of the `Broker` protocol any more. It is how Tastytrade opens
      its stream, and stays a method of its client. The replay and the recording have none.
    - `rest_status()` is `status()`, and gives `BrokerStatus`: a **state** (`ready`: requests
      are answered, or none was needed yet; `retrying`: the broker could not be asked and the
      next request tries again; `refused`: the broker refuses the access until a restart),
      **since when**, **the last error** with its time, and **the use of the request limit**
      (the configured rate and burst, the requests of the last minute, a wait the broker asked
      for, the times it said the limit was passed). A wait is the use of the limit, no state.
    - **The broker's own detail** is a list of named facts: a name, a text, and optionally an
      instant, so that the app shows a time in the zone the user chose. The app shows them as
      they come and knows no name. Tastytrade's are: Access token (its state as a word), Token
      expires, Token renews from, Last renewal, Renewals.
    - `QuoteToken`, `RestStatus` and `AuthState` live in `s3t.broker.tastytrade.session`. The
      client keeps `rest_status()` as its own method, for its tests and the live check.
    - **The wire** (`status.proto`): `RestState` and `AuthState` are gone; `BrokerState` with
      `BrokerPhase` and `BrokerDetail` is field 8 of `Status`, and field 6 is reserved.
      **Also on the wire now**, from part 1's list: `StreamState.loop_errors` and
      `Subscriptions.refused_messages`, both shown on the status screen; either turns its part
      of the status bar to a warning. `market.aside` stays in the health record: it is no
      fault.
    - **The app:** the bar's part is "Broker 5/min ≤2/s", with "retrying", "refused" or "held
      10:14" when it is so; its sentence has the last error and the broker's detail. The
      status screen's panel "Broker" has the neutral facts and then the detail rows.
    - **The health record:** `rest` is `broker`. The day run's tool samples the new part, and
      its summary still reads a file of an older run.
    - **The recording module** imports no parser of a broker. A recording of format 2 holds
      the metrics as its broker's documents; the composition hands the replay the decoder
      (`RECORDING_DECODERS` of the Tastytrade module), and without one such a read is refused
      with the reason. The other reads of such a recording need none.
    - **A rule of the repository** (a test): no module outside `s3t.broker.tastytrade`,
      `s3t.broker.fake` and the composition (`s3t.system.backend`) imports the module of a
      broker; the protocol has no call named for a token; no name in `status.proto` is of a
      token or a grant.
11. **The fake broker stays the live client on fake transports** (decided 2026-11-28, with the
    plan). An own implementation of the protocol is not cheap: the fake is the Tastytrade
    client by design, so that the code that runs in a test is the live one, and tests and
    tools use its DXLink and REST knobs in about 195 places over 7 directories (counted). An
    own one needs a neutral stream with the same faults (drops, stalls, rate errors, caps,
    refusals), reads as records, and those uses ported, or two fakes kept: a package of its
    own, M to L (estimated). What holds meanwhile: the rule above, and `ReplayBroker`, which
    is a second implementation of the protocol without Tastytrade.
12. **Every column of the chain and ticket messages and of the Arrow table is tested by
    value** (API-05, API-06, QA-05).
    - Two fixtures with a value of its own in every field, `chain_full` and `ticket_full`
      (`backend/tools/generate.py`). The backend's test puts the service's records through the
      builders of the topics and compares the result with them; the frontend's test decodes the
      same bytes and compares every field with the JSON that Python wrote, and reads the put
      side, the Greeks and the estimated leg by name. So a value is stated once and followed
      from the service's record into the app's message.
    - A field that is added to a message fails until it has a value: the generator, the
      backend's test and the frontend's test each walk the message's descriptor and refuse a
      field that is missing or left at a default. Allowed, with the reason beside it: the
      rows' index of a chain with one expiration, and the two "unlimited" flags of a ticket
      whose figures are numbers.
    - **The Arrow table** is tested column by column for both sides, and its metadata entry by
      entry. Four entries were missing and are added (decided with the plan):
      `strikes`, `expiration_kind` (the expiration's kind; `kind` is the underlying's),
      `ex_dividend_projected` and `earnings_estimated`. The metadata now has every field of
      the message's head and expiration but the index, which belongs to a view, and a test
      holds that. The older test read `strikes` with its own default and could not fail.
    - "Both sides" is read as call and put, and for the messages also both languages. Nothing
      in the app reads the Arrow table yet, so it has no frontend test: that comes with the
      grid (WP-1.5).

**WP-1.3R, part 3 (2026-11-29): the app's foundation, and OptionStrat.** The brief of the part is
decided (plan, section 4). The details below were proposed in the plan of the part.
**Decided 2026-11-29 (owner): the plan as proposed.** Items 1 to 11 are built, on the fake broker
only. Three details changed while building and were proposals: the 5 s in item 1, the words of
item 2 on the status screen, and the instant of a column title's zone name in item 9.
**Decided 2026-11-29 (owner): all three as built.** What was weighed against each is said in its
item.

1. **A use of the login session is a touch of a page by the person** (SEC-01). *This changes the
   decision of 2026-11-26,* by which a use was whatever the browser did: a request, the opening
   of the WebSocket, a message there.
   - The reason: a page does those by itself. The status screen asks the health route every
     30 s. A page opens its connection again after a loss and subscribes again: after a restart
     of the backend, or when a laptop wakes. So an open page was never logged out (the review
     named the health route; the WebSocket was found in this part). The backend cannot tell a
     request of the person from one of the page. The page can.
   - A touch is a key, a click or a tap, the wheel (`keydown`, `pointerdown`, `wheel`,
     `touchstart`). Moving the pointer is none.
   - The page reports a touch with `POST /api/session/use`, at most once a minute per window,
     and only while logged in. The route answers with the session's new end. No other request
     and nothing on the WebSocket moves the end: the guard finds the session of a request
     without renewing it, and the WebSocket's look every 60 s only looks.
   - A report that failed is made again at a touch 5 s later or more (decided 2026-11-29,
     owner, as built). The plan said "at the next touch", which would be a request per key
     while the backend is away. Not taken either: a full minute, by which the end could lag
     the last touch by two minutes. Nothing is reported when the connection returns: that
     would move the end at the return, not at the touch.
   - Consequences: the end is 48 hours after the last touch, less a minute at most. Opening a
     page is no use until it is touched. The windows of a browser share the session, so a
     window in the background lives with the one in use. A client that is no page (curl, the
     later MCP server) has 48 hours from its login unless it calls the route, with an `Origin`
     of this backend.
   - No renewal was added, so nothing is weaker than before.
   - Not taken: a mark on the requests that a page makes anyway. Most screens make none.
2. **Every subscription of the app has a state** (UI-03, UI-05): `waiting` for its snapshot,
   `current`, or `refused` with what the backend said. It is kept by the connection module, which
   owns the numbers. After a loss and after a change of its topic a subscription waits again.
   - `current` needs a snapshot under the subscription's current number that its store could
     read.
   - **A message that cannot be read ends that number and leads to a new subscription.** That is
     a message whose columns differ in length, one of another topic, and a first message that
     is no snapshot. The connection ends the number at the backend and treats it as a refusal of
     the kind `FAILED`, made on this side. Until then such a message ended in a line of the
     console, and the old rows stayed.
   - **The rule for asking again:** a subscription refused as `FAILED` is asked again under a new
     number after 2 s, doubling to 60 s, and from 2 s again once it was current for a minute.
     `UNAVAILABLE`, `INVALID` and `UNKNOWN_TOPIC` are not asked again by themselves: the same
     question gets the same answer. `UNAVAILABLE` ends only with a restart of the backend (a
     tier is absent when the broker refuses the access until a restart), and a restart is a
     reconnect. Every subscription is asked again after a reconnect and when its topic changes,
     as before.
   - **One base serves the topic stores:** `lib/topic.ts` (the value, the state, the refusal; a
     reader per topic that turns messages into the value and throws for what it cannot read)
     and its wrapper in runes, `stores/topic.svelte.ts`. The stores of `quotes` and `status` are
     built on it. A store catches nothing.
   - The status screen says "Failed, asked again: <reason>" for a list that failed, and
     "Unavailable" or "Refused" for the kinds that are not asked again (decided 2026-11-29,
     owner, as built). Not taken: the time of the next attempt in the words, for which the
     connection would have to tell the stores when it asks next; and "Refused" for every kind,
     which does not say that the app tries again by itself.
3. **The live rule asks the subscription** (UI-05). A value is live only while the subscription
   that brought it is current. The rows of a subscription that the backend ended, or that waits
   for its snapshot after a change, stay on the screen and are stale. The basis of the rule is
   the `status` subscription's the same way. `rowState` takes the subscription's state as an
   argument that cannot be left out, so that every later store must say it.
4. **Phase and time of data are separate signals.** The state of the connection is replaced
   only when something of it changed. The time of the data, which comes with every heartbeat, is
   a signal of its own. Until then every effect that read the phase ran every 5 s: the status
   screen asked the health and features routes 3 times in 11 s (seen), and now once. It asks
   when the connection opens and every 30 s.
5. **One rule for the REST calls of the app** (`lib/api.ts`).
   - A call has a time limit of 10 s, for the answer and its body. A browser sets none.
   - An answer of 401 leads to the login screen, with "Logged out: the backend has no session
     for this browser". Three calls are left out, because a 401 is their plain answer: the
     login, the logout and the question for the session.
   - **A logout that failed says so.** The page calls the backend first and leaves the screen
     only when the backend took the logout or had no session. Else it stays as it is, the
     connection kept, and says beside the button "The logout failed: <why>. The session is still
     open." Until then it said "You have logged out" while the session and its cookie were
     still there.
   - An answer that is no JSON is a call that failed (`unreadable`), not one that was not
     answered.
6. **Limits of the connection.** A WebSocket that has not opened after 10 s is given up, and a
   question for the session that is not answered in 10 s counts as no answer; both are followed
   by the usual wait and a new attempt. **A `Bye` does not start the wait anew:** a backend that
   takes the connection and ends it at once was asked twice a second for good, and is asked at
   the slowing pace now. **Found while building, and fixed:** an answer to the question for the
   session that came after the connection was stopped and started again ended the new
   connection.
7. **A page of another build than the backend serves reloads.** A build is named by the names
   of its files, in which Vite puts a hash of their content; the document that the backend
   serves lists them. Each time its connection opens, the page asks for that document and
   compares the names with those of its own. *Not by the health record,* as the brief said: its
   version is the Python package's and does not change with a build of the app.
   - A reload at most once a minute, and never twice for the same names.
   - A page of the dev server has no built files and never reloads for this. A document without
     built files (a proxy's page of an error) says nothing.
   - No field was added to the health record and nothing to the build.
   - Accepted: a build that is put in place without a restart of the backend is noticed when
     the connection next opens.
8. **The address carries the parameters of its screen** (UI-01): `#/status?symbols=SPY,SPX`.
   A parameter is a name and a text; a comma stays a comma. The login keeps the address,
   parameters and all.
   - The first parameter is the status screen's list of symbols. The address wins over the list
     kept in the browser. A list that is chosen is written into the address without a step in
     the history. An address that changes while the page is open is followed.
   - **A window builds only its own screen.** The address is read before anything is built.
     Until then the shell built the first screen of the list, with its subscription, and then
     the screen of the address. With one screen that cannot be seen: the rule is tested as a
     function, and the second screen (WP-1.5, WP-1.8) is its first real check.
   - **A setting changed in one window reaches the others at once** (the browser's `storage`
     event): the choice of the time zone, the only setting so far.
9. **The zone label belongs to the instant shown** (UI-12). A time and the name of its zone are
   written together, from the same instant. Until then the label was the zone's name today: a
   summer time of a zone by name was labelled with the winter name (seen: "15:00 GMT+2" for
   15:00 GMT+3). ET, CT and UTC never showed it, their labels are fixed. The title of a column
   of times names the zone as it is called at the time of the data (decided 2026-11-29, owner,
   as built). Accepted with it: on the day of a clock change the rows from before the change
   stand under the new name. Not taken: the name in every cell, which is exact for every row
   and makes the columns wider; and the name of today, which is wrong for a replay of another
   season. The choices in the top bar name the zone as it is called today.
10. **The browser suite.**
    - Its two tests that restart the backend first wait for a quote that the test set.
    - New tests, each seen failing on the code before its fix: the health route is asked once in
      11 s; a subscription that the test ends between the page and the backend
      (`page.routeWebSocket`, in the JSON form) leaves stale rows and is asked again; a logout
      whose request is cut; the 48 hours with and without a touch; a document that names other
      built files; the address with parameters; the time zone across two windows.
    - **The test control can age the backend** (`POST /age?hours=H`, `tools/e2e_backend.py`): the
      wall clock that the login reads is that much later. The fake broker keeps the true clock,
      so the market does not jump. It stays for the rest of that engine's run; every test logs
      in anew.
11. **The first comparison with OptionStrat** (WB-11, QA-06; decided 2026-11-28).
    - WB-11 names no structures. Eight were chosen, all of SPY and of the expiration
      2026-12-18, with strikes around 740: a long call, a put credit spread of 2 lots, a call
      debit spread, a long straddle, a short strangle, an iron condor, a long call butterfly, a
      covered call. They are in `docs/acceptance/r1_structures.toml` with their entry prices.
    - The entry prices are made up and typed: they are no quotes. With one expiration the
      figures at expiry depend on the legs and their entries only.
    - `tools/expiry_figures.py` prints the application's figures from that file: the name, the
      net price, the maximum profit and loss with "unlimited", the breakevens. It calls the
      function that the ticket service calls (`s3t.pricing.payoff.payoff`) and needs no broker.
      It does not run the service's path from a stored ticket to that function.
    - A structure of two expirations is refused: its figures at the first expiry are the
      model's value of the later leg and come from quotes. That, the lines before expiry and
      the Greeks wait for a trading day (WP-1.9).
    - **The result (2026-11-29): the maximum profit, the maximum loss and every breakeven
      agree for all eight structures.** OptionStrat's figures were read from its strategy
      builder, without a login: it takes the legs, the quantities and the typed entry prices in
      its address. The inputs, both sets of figures and what was not compared are in
      `docs/acceptance/R1.md`.
    - **The reading is a tool** (decided 2026-11-29, owner): `frontend/tools/optionstrat.ts`, on
      the browser suite's Playwright. It takes the structures and the application's figures
      from `tools/expiry_figures.py --json`, opens OptionStrat's builder once per structure,
      reads the summary and says for each structure whether the three figures agree to the
      cent. What is known of the site is in one module with unit tests
      (`frontend/tools/optionstrat_read.ts`): the form of an address, the labels of the
      summary, and that the legs the page ends with are the legs that were asked.
      It is a stated check of an outside site, run by hand, never by `make check`: no login,
      it only reads, one page at a time, nothing is stored, and the quotes on the page are not
      read. It rests on how that page is written today; a page it cannot read is an error, not
      a guess. WP-1.9 uses it for the checklist of WB-11.

**WP-1.4, part 1 (2026-11-29): the platform mode on the replica.** The brief is in the plan,
section 4; the findings it answers are in the plan, section 8, "Before WP-1.4". **Decided
2026-11-29 (owner): every item below, as proposed in the plan of the part.** What changed while
building is listed at the end and is a proposal until the owner has said so.

1. **The replica is ported under its version** (PRC-12, PRC-03). `s3t.pricing.tastytrade_replica`
   is `tt/tt_replica.py`, version 0.1 of 2026-11-28, function for function: `pop`, `simulate`,
   `p50`, `cvar` and their pieces. Nothing is derived again, improved or tuned.
   - Two differences, both forced. The zone of the platform's clock is an argument, because the
     pricing library imports no zone database (PRC-01). The profit that counts, the profit
     target and the tail are keyword arguments beside the rate, with the version's values as
     defaults.
   - `tt` is no git repository. The origin is named by the version and by the SHA-256 of the
     source file, which the module holds.
   - **It is pinned without market data** (GEN-07). `tools/freeze_replica_reference.py` runs the
     replica itself on invented inputs and writes
     `tests/pricing/reference/tastytrade_replica_0_1.json`: 23 POP values and 20 simulations.
     The port gives the same numbers to 1e-9.
   - **Against `tt`, at run time only.** Where the directory is there (`[paths] tt_dir`, else
     `tt` beside the repository) three tests marked `captures` run: the version and the hash are
     the ported ones (a failure, not a skip, when `tt` has moved on); the port equals the
     replica on the frozen inputs; and on every capture's inputs it equals the replica to the
     last digit and holds the thresholds of the replica's own test (PRB-02, PRB-03). Elsewhere
     they are skipped with the words "local data", and the run counts such skips in its last
     lines (plan 3.2, built now, with the markers `reference` and `captures`).
   - **A new version of the replica** costs: the freezing tool, the module, the three constants
     of its stated error.
2. **It models one broker's platform and takes neutral inputs** (GEN-09). The model is named
   for what it replicates: `tastytrade_replica`, as the margin model is named
   (`[ticket] margin = "tastytrade"`). Its inputs come through the broker interface under
   neutral names: `MarketMetrics.iv_index` and `iv_updated_at` (new), `ExpirationIV.iv`,
   `Greeks.iv`, the underlying's quote. Any broker that states them feeds it. No key or shape of
   a broker leaves `s3t.broker.tastytrade`; a test of the repository holds the two new keys
   there.
3. **Two models, two sets of inputs.** The platform mode reads only the mid of the underlying,
   the broker's IV of the expiration, its IV index, its IV of each contract, the wall clock and
   `[replica] rate`. It never reads the application's own IV, the surface, the forward, the rate
   curve or the settlement instant; a test changes each of those and sees no number move. The
   market-implied model of part 2 takes exactly those. They are meant to differ, and every
   number names its model and version (GEN-06).
4. **The platform's clocks are the replica's, not the application's.** POP counts the wall clock
   to 16:00 New York on the expiration day, also on a half day, where the application settles at
   13:00. The simulation counts whole calendar days plus the part of today left to 16:00, which
   is zero after 16:00 and at a weekend, and steps at the close of each weekday, holidays
   included. Both get the time of the data: the wall clock on the live and the fake broker, the
   position in the recording on a replay.
5. **The broker's IV figures follow its renewals** (`s3t.refdata.metrics`). Until now the
   metrics were read once a New York day.
   - `Metrics.of` stays the record of the day's first read: the dividends and the surface keep
     one view of the day. `Metrics.latest` is the record as the broker renewed it; the chain
     service asks it for an underlying with an open view, and a new record changes the
     expirations' broker IV and the head's IV index of the views. Nothing is built anew.
   - **The rule** (`[metrics]`): a record is due at the stamp of its IV figures plus 30 minutes
     (`iv_period_s`) plus 2 (`iv_slack_s`), and never sooner than 5 minutes after it was read
     (`iv_recheck_s`). **Changed 2026-12-01 (part 2, item 18): a read is also due at the
     symbol's next slot.** A read that brings the same figures doubles the wait, from 5 minutes to
     30. A record without a stamp is due every 30 minutes. A read that fails keeps the record
     held and is tried again after 5 minutes.
   - **Where the 30 minutes come from:** the 173 metrics documents that `tt` holds have 40
     distinct stamps, at minutes 16 to 28 and 46 to 57 of an hour; successive stamps of a symbol
     and day lie 30 minutes apart or a multiple of it. Every stamp lies on a weekday between
     11:00 and 16:00 New York, also in documents read at a weekend. Counted on 2026-11-29, not
     measured live. **Not verified:** that the stamp also covers the IV per expiration, whose
     entries carry none; and renewals outside the hours of the captures.
   - **What a refresh cannot do.** The replica's fit was measured with the IV read from the
     platform's screen. With the API's IV, 18 of 26 captures matched, and same-day tickets
     missed by up to 6 points (`tt/FINDINGS.md`). The application has the API's only. So every
     number carries the time of the broker's figures beside its own.
   - **A replay answers a read by its position:** the last read at or before it, or the first
     of the recording. Until now the last read stood for the whole recording.
6. **A leg keeps the broker's IV beside its own.** `Side.broker_iv`, `Quote.broker_iv` and
   `LegMark.broker_iv` carry it whatever the source of the leg's IV; the head and the ticket's
   context carry the IV index and the time of the figures. In process only: the chain's wire is
   not changed.
7. **POP is computed at every evaluation, on the event loop** (some tens of microseconds). **The
   simulation runs in the process pool on its own cadence** (PRF-05; `s3t.analysis.tickets`,
   `s3t.analysis.replica_task`):
   - only for a ticket that a window shows (the `ticket` topic), not for a save, a grid or a
     tool's question;
   - at once at the first values of a revision, and when a run became possible;
   - otherwise at most every `[replica] refresh_s` (30 s), and only when what a run hangs on
     has changed: the legs with the broker's IV of each, the start price of CVaR, the mid of the
     underlying, the IV index, the quantity, the New York date. The clock alone counts as a
     change every `clock_step_s` (300 s) on a weekday before 16:00 New York, when the replica's
     time moves;
   - one run at a time for the whole service, because the pool is shared with the surface fits.
     A run whose ticket has a new revision when it ends is dropped, and the new one runs at
     once;
   - until the first run of a revision the two numbers say "not computed yet".
8. **The seed is one setting** (`[replica] seed`, 0), the same for every ticket and revision. It
   is fixed for a revision, an edit changes the numbers by the edit alone, and two tickets share
   their random numbers (PRB-09, later). The seed and the paths are on the number.
9. **Paths:** `[replica] paths = 100000`, the replica's default: the value that the platform's
   own 1,000 paths scatter around. The product definition, 6.4, said 1,000 and is reworded.
10. **The rules that may move are settings** (`[replica]`): `rate = 0.0293` (measured in `tt`,
    November 2026; not the application's curve), `profit_target = 0.5`, `tail = 0.05`,
    `cvar_start = "limit"` or `"mid"` (which one the platform takes is open in `tt`).
11. **What is not computed, with the reason on the number** (PRB-13):
    - the replica has no rule for a stock leg, a held leg, legs of several expirations, or a
      contract of other than 100 shares: none of the three numbers;
    - no IV of the expiration from the broker: no POP. No IV index, or no IV of a leg from the
      broker: no P50 and no CVaR, and the reason names the leg. The application's own IV does
      not stand in: the inputs stay apart;
    - an index option and a ticket that expires today: no P50 and no CVaR, as on the platform;
    - past 16:00 New York on the expiration day: no POP.
12. **What is marked.** `estimated`: the ticket has a leg that the pricing model values, or a
    stock has no two-sided quote and its last trade stands in for the mid (an index has no
    quote; its last value is the price, said in a note, not marked). `unreliable`, by the
    findings of `tt`: a simulation run at a weekend; a horizon beyond 365 days, POP included; a
    CVaR below 300 dollars, unless it is the ticket's maximum loss within 3 dollars, where the
    replica is exact (19 of 19 captures).
13. **The wire** (`ticket.proto`): `repeated Probability probability = 21`, one entry per number
    and model: the model, its version, the kind (POP, P50, CVaR), the value or the reason, the
    time of its data, the time of the broker's IV figures, estimated, unreliable, notes,
    assumptions, paths and seed. A list and no fixed fields, so that the market-implied model is
    more entries. The assumptions end with the replica's measured error (GEN-06). The
    days-to-50 % histogram is not sent. The saved snapshot of a ticket holds the numbers too,
    with the broker's IV of each leg and the IV index.
14. **The health record** has `metrics` (reads again, renewals, failures) and, under `tickets`,
    the runs of the simulation: done, under way, failed, dropped, the last run's times.
15. **The recording tool** `tools/surface_record.py` (before the package): the backend around a
    recorded broker as its own process, with its own port and data directory and
    `[surface] max_dte` raised, so that every expiration gets its wings. It reads the metrics
    every 5 minutes. Quote pairs only unless `--greeks` is given; on the live broker it gives up
    above `--most-pairs` (5,000). Tried on the synthetic market only.

Changed or added while building, each a proposal:

- **The simulation is also woken when a run becomes possible:** the broker's IV of a leg comes
  with its Greeks event, which may be later than the first quote.
- **The capture comparison of `make check` runs 20,000 paths,** where the replica's own test runs
  50,000, with its tolerances widened as that test widens them. It takes about 7 s.
- **A stamp of the IV figures that cannot be read is no stamp;** an IV index that is no number is
  an error of the document, as for the other numbers.
- **The test backends run 2,000 paths.**
- **`[paths] tt_dir`** is a new optional setting that only the tests marked `captures` read.

**WP-1.4, part 2 (2026-12-01): the fit on real quotes, and the market-implied numbers.** The
brief is in the plan, section 4. The part began with a study of the surface fit on the three
recordings of 2026-11-30 (SPY and AMD, wings on every expiration): 164 surfaces, 4,856 slice
fits, replayed through the backend by `tools/surface_study.py`. Its tables are in
`docs/measurements.md` (2026-12-01); only counts and statistics are kept. **Decided 2026-12-01
(owner), after the study's report: items 1 to 9.**

1. **The bound on a smile's distance to its quotes is relative** (PRC-06): a smile is `loose`
   when its RMSE is above 2.5 % of the slice's at-the-money IV (`[surface] max_rmse_share`,
   0.025). It replaces `max_rmse_volpts` (1.0 volatility point, an estimate).
   - Why: volatility points misjudge the two underlyings. AMD at 0.5 to 1 point lies inside the
     bid and the ask on every quote; SPY at 0.14 lies inside on 27 %. Relative to the
     at-the-money IV both are at about 0.7 % (median). A smile 2.5 to 5 % from its quotes was
     off by 1.4 points of P(below) on SPY (median; p99 2.7) and by 0.6 on AMD (the fallback
     smile read as such a smile, the own fit as the truth).
   - Before, at 1.0 point: loose are 0.1 % of SPY's slice fits with an own SVI, 5.0 % of AMD's
     (37.5 % of its 0 to 1 day ones), 81.8 % of the fallback smiles. After, at 2.5 %: 3.0 % of
     SPY's (all beyond a year), 0.4 % of AMD's, 15.3 % of the fallback smiles.
2. **A loose slice keeps its own smile.** The fallback (SSVI) lay closer to the quotes than the
   own SVI in 0.0 % of SPY's 2,856 slice fits and 0.9 % of AMD's 1,824; of AMD's 91 loose ones
   (at 1.0 point) in 5.5 %. **A number read from a fallback smile is marked `unreliable`:** the
   fallback differed from an own fit by 1.7 points of P(below) at the median on SPY, 5.7 at the
   99th percentile.
3. **The fit is not changed.** The solver stopped at its limit of 200 evaluations in 4.4 % of
   SPY's own fits and 18.4 % of AMD's, not in the 88 % seen on a 0DTE slice of SPXW. Run to
   2,000 evaluations no status changed and P(below) moved by 0.08 points at most on SPY and
   0.73 on AMD, for 1.7 to 3.4 times the time. `at_limit` stays a count and marks no number.
   Not taken: a limit of 60 (AMD's surface 1.67 s to 1.08 s, differences under 0.4 points); a
   delta cut of 0.005 for the fitted quotes (SPY's probability above the fitted strikes 1.86 %
   to 0.22 %, the put side unchanged because the set ends at 3 deviations, AMD's failed fits
   doubled).
4. **Every expiration gets its wings:** `[surface] max_dte` is 1100 by default, its upper
   bound (it was 90). On the default set a slice beyond 90 days rested on 12 strikes, took the
   fallback, had 80 to 95 % of its probability outside the fitted strikes, and differed from
   the same slice with wings by 1.0 to 3.7 points of P(below) at the median, 4.7 at most.
   - The cost, counted on the kept fits: an expiration costs 24 quote pairs without wings and
     about 72 with them (32 to 83 seen). From 90 to 1100 days SPY goes from 1,636 to 2,338
     option quotes and AMD from 1,143 to 1,728.
   - **Not covered:** an expiration beyond 1,100 days, which an index may list (no index chain
     was looked at); wings that a short budget cuts. Such a slice is sparse, and its numbers
     carry the mark of item 2.
5. **The guards of the market-implied numbers** (PRB-13):
   - a level (a strike, a breakeven, a price asked) outside the strikes the fit saw: shown,
     `estimated`, with the share of probability beyond the fitted strikes on that side;
   - CVaR whose loss is not flat where the tail lies beyond the fitted strikes: `unreliable`,
     with the share of the tail that lies there. The fit drops quotes below 0.02 delta and the
     set ends at 3 deviations, so about 2 to 3 % of probability lies beyond each end (SPY 3.1 %
     below and 1.9 % above at the median; AMD 4.2 % and 1.5 %), and against the quotes beyond
     the range the extrapolated smile's price is 0.65 of the mid for SPY's calls and 0.91 for
     AMD's puts (medians);
   - a smile that fails its butterfly check: `unreliable`, not hidden. All 50 failures seen
     (38 of SPY, 12 of AMD) were by g, none inside the fitted range, SPY's at a g of -0.0014
     at the median;
   - a loose smile, a fallback smile: `unreliable`;
   - no smile, or a settled expiration: no value, with the reason;
   - an earlier date with an earnings report between it and a neighbouring expiration, or
     whose two smiles cross inside the range both fits saw: `unreliable`. The slice's own
     calendar flag is not used for it: it looks 6 deviations out and was set on 52 % of SPY's
     slice fits and 62 % of AMD's; inside the fitted ranges the smiles crossed in 5.9 % and
     2.7 %.
6. **Expected P/L is shown, and said to be no edge** (GEN-06; product definition 6.4). Under the
   market-implied measure a ticket entered at the smile's value has an expected P/L of about
   zero. The number is the entry price against the smile's value of the payoff: the spread, the
   fit's residual, the early-exercise premium in an American quote, a held leg's cost. It is
   its own kind on the wire with that explanation in its notes; the app gives it its own accent
   and the explanation under the information button (WP-1.6).
7. **The platform model answers P(below a price) at an expiration** (PRB-15, "from the selected
   model"), through the replica's own `pop` of one long put struck a cent above the price at a
   limit of zero. No rule is derived: it is the distribution the platform's POP is summed from,
   and is named so. It is not a figure the platform was seen to show. An earlier date is the
   market-implied model's alone.
   - Platform less fitted smile on the recordings, points of P(below): the largest over the
     fitted strikes 13.3 on SPY and 4.9 on AMD at the median (15.4 and 8.5 at most); at the
     forward +12.1 and +4.2. It is the skew, which the flat model has not.
8. **The parity forwards are taken as they are.** Every forward of the study came from parity.
   Their scatter from fit to fit moves P(below the forward) by 0.02 to 0.4 points. The far
   expirations are biased (SPY beyond a year: basis to the model forward -17 bp, residual 22
   bp, slope of the per-strike forwards -8.9 bp per 1 % of strike; AMD -70 bp), which fits the
   early exercise of American puts that the forward does not handle (plan, section 8); the
   cause was not isolated. The computed effect on P(below the forward) is 0.3 to 0.4 points.
9. **The two open proposals of part 1 are built:** the refresh of the broker's IV figures asks
   at the symbol's next slot, with the short waits starting again after a slot while the
   market is open; a platform number whose figures are older than the session under way is
   `unreliable`.

Built 2026-12-01 on those decisions. The signatures are in `s3t.pricing.implied`,
`s3t.analysis.implied`, `s3t.analysis.ticket` and `s3t.refdata.metrics`.

10. **The model is `market_implied`, version 1** (PRB-01, PRC-12). Its entries stand before the
    replica's in a ticket's list (product definition 6.4); a model is found by its name. It
    reads the slice of the application's surface, the application's forward and its time to
    the settlement instant, and nothing of the broker's IV figures, the IV index or the
    platform's clock. Tests change each of those and see no number move, in both directions;
    a test of the imports holds that neither of its modules knows the replica.
11. **The distribution at an expiration** is the slice's smile in forward moneyness on the
    forward and the time of now (`Marginal.at`): the fit is some seconds old, and the mean has
    to be today's forward. The slice is the one the chain's forwards were made from. A leg
    without a mid is valued at the smile's IV at its strike with the fit's forward (WP-1.3R),
    so between two fits the two read slightly different IVs at one strike; "beyond the fitted
    strikes" is said of the same prices by both.
12. **No simulation and no quadrature** (PRB-04). The P/L at the first expiration is a broken
    line (`s3t.pricing.payoff.line`, which `payoff` itself is now made from). On a piece of it
    an expectation needs two closed forms of the smile at the piece's ends, `surface.masses`:
    P(S < x) = N(-d2) + n(d2) w' / (2 sqrt(w)) and E[S; S < x] = F (N(-d1) + n(d1) w' / (2
    sqrt(w))). They are not clipped inside a sum; what is returned is.
    - POP is one less the probability of a P/L at or below the payoff's own threshold.
    - CVaR is the usual one with an atom: a flat part of the payoff holds probability at one
      result, and a defined-risk ticket whose maximum loss is likelier than the tail has that
      loss as its CVaR. The threshold is looked for among the line's values first.
    - Legs of several expirations: the line runs through the points of the payoff's scan. The
      numbers are `estimated`, and have a reason and no value when a later leg is valued at
      the broker's IV.
    - **Checked against what the module did not produce:** an integration on 400,000 cells
      whose probabilities are second differences of the test's own Black prices on its own
      smile formulas (SVI, SSVI, a date between two slices; ten structures); the static
      replication in the test's own call prices; a call's and a put's Black price at the
      smile's IV; the lognormal's closed forms on a flat smile; quotes of the BSM reference at
      a yield of 3 % and a rate of 7 %, fitted. And on the 4,856 slices fitted to the recorded
      quotes a put entered at the smile's own value has an expected P/L of nothing, to 1e-12
      of its premium (a one-off).
13. **The numbers of a ticket** (`Evaluation.probabilities`; `ticket.proto`): `pop`,
    `expected_pl` and `cvar` at the first expiration; then for each short strike (at its own
    expiration) and each breakeven (at the first) a `below` and a `touch`. A `Probability` has
    three more fields for them: the price, whether it is a strike or a breakeven, and the
    instant. Percent for the probabilities, dollars for the whole ticket for the other two.
    `[implied] tail` (0.05) is the CVaR's tail.
14. **Touch** (PRB-05) is the reflection principle's closed form at a constant volatility, the
    level's own IV on the smile, with the drift of the application's forward. Checked against
    a seeded simulation with a bridge correction, and at zero drift it is twice the
    probability beyond the level.
15. **Marks as built** (PRB-13; item 5): beside those of item 5, a piece of probability
    further below zero than 0.01 % marks every number `unreliable`; the expected P/L is
    `estimated` when the P/L still changes beyond the fitted strikes; a later leg makes the
    numbers `estimated`. No kind exists for a percentage of early assignment, a Kelly fraction
    or an edge, and a test holds the list of kinds.
16. **The probability below a price** (PRB-15): `POST /api/tickets/{id}/below` with a price
    range, a count of prices, a count of dates, optionally an expiration of the ticket and the
    model. One date is the expiration alone; more are instants from now to its settlement,
    spaced as the columns of a P/L grid. The column of now is the step at the price.
    - An expiration takes its slice and the chain's forward, so its column is the ticket's own
      distribution. A date before it takes `Surface.marginal_at` on the model forward to the
      date times the basis of the fitted forwards (`ChainView.dated`).
    - Each column has its marks: whether it is interpolated, the prices between which its
      smiles were fitted, `unreliable` with the notes of item 5.
    - The platform model answers the expiration's column only (item 7). A test pins the
      identity against the lognormal written out.
17. **The assignment flag** (PRB-06; `Evaluation.assignments`, `Assignment` in `ticket.proto`):
    one entry per option that is short on balance (held and new legs together) and can be
    exercised early. In the money: a call's time value against the next dividend that goes ex
    before its expiration, a put's against the interest on its strike to the expiration,
    K (1 - DF); high below it, watch below twice it, else low. Out of the money: low. The
    dollars at stake are the dividend or the interest for all the contracts. `estimated` when
    the time value rests on a model's value of the leg or the dividend is projected. No state
    and a reason without a price. No percentage (product definition 6.4).
18. **The refresh rule as built** (`Metrics._set_due`): the next slot is the stamp plus the
    least whole number of periods, plus the slack, that lies after the read. A read of the
    same figures is due at the sooner of its doubled wait and the next slot; when it was a
    slot's read and the market is open, the wait starts again at the recheck time. New
    figures, a record without a stamp and a failed read are as before. On the stamps of
    2026-11-30 a backend that ran through the night finds SPY's first renewal 7:04 after its
    stamp and AMD's 6:23 after, where the old rule found both 14 to 21 minutes after
    (replayed in a test and a one-off; no live read). AMD's stamp moved 37 s across the
    weekend, so the slot's own read came 8 s before the document: the second read finds it.
19. **The saved snapshot** has the new fields of a number and the assignment flags under its
    present format number, as part 1 added keys.
20. **The cost** (PRF-05; `docs/measurements.md`, 2026-12-01): on the event loop the numbers
    add 1.8 ms to the evaluation of an iron condor, 14.5 ms to that of 16 legs and 15.4 ms to
    a calendar's (median); 200 prices by 60 dates of P(below) take 24 ms. All under 50 ms, so
    nothing of it runs in the pool.

Changed or added while building, each a proposal:

- **A test that counts the set of 90 days names it** (`max_dte = 90` in its configuration);
  one new test holds the default. The synthetic SPX asks 3,155 pairs with wings everywhere
  against 1,934, and SPY, SPX and AAPL together 5,878 of the 10,000 granted.
- **The chain's note on a loose smile** says the share of the at-the-money IV beside the
  volatility points.
- **A later leg at the broker's IV shows no market-implied number,** as the replica refuses the
  application's IV.
- **The slot rule: a failed read at a slot does not use the slot up,** and the day change still
  starts the short waits once.
- **`tools/surface_study.py` is a tool of the repository** with its test (two recordings of the
  fake broker; the backend suite takes about 30 s more than after part 1).

**Decided 2026-12-04 (owner): the five as built.** The first is overtaken: `max_dte` is gone
since WP-1.4D. Decided the same day, on what the part found on real quotes (plan, section 8,
"From WP-1.4, part 2"):

- **A butterfly failure beyond the fitted strikes marks no number.** Items 5 and 15 said that a
  smile that fails its butterfly check makes every number `unreliable`. The check of a slice
  looks eight deviations out, into both extrapolations: 50 of the 4,856 slice fits of
  2026-11-30 failed it, none between the strikes the fit saw. Now a number is `unreliable`
  for it only where the smile breaks the condition between those strikes (a total variance at
  or below zero, or g below the fit's tolerance, on a grid of that range). The same for the
  smile mixed for a date, on the range both fits saw. Without such a range the mark stays.
  A level beyond the fitted strikes is `estimated` as before, and a piece of probability below
  zero is said by its own rule. Built the same day (`s3t.analysis.implied`), on made-up
  smiles; not run again on the recordings.
- **The assumptions of a market-implied number of a stock or ETF expiration beyond a year say
  that its forward is biased low:** parity on American quotes, 17 basis points on SPY and 70
  on AMD in the study, 0.3 to 0.4 points of P(below). With WP-1.6. No American pricer now
  (PRC-10 stands).
- **The dividend flag and the calendar flag of a slice stay diagnostics.** Nothing shows them
  and no number reads them; the study tool counts them.
- **The band of parity stays as ported,** also where it holds 4 pairs (AMD's far
  expirations). The row says when a forward is the model's.
- **PRF-05 on real quotes is taken again with WP-1.9,** on an idle machine and on what the
  application fits since WP-1.4D. A whole surface with wings on every expiration is no case
  of the application any more.
- **The reach of the fit** (it sees about 95 % of the probability) **is studied after a new
  recording** with a wider put side, made on the day SPX is recorded with wings. Wings stand
  for the expirations in use only, so a wider side costs little.
  - **Decided 2026-12-04 (owner), after that recording, and built:** the put side reaches
    `[surface] put_deviations = 5` at-the-money deviations and the call side stays at
    `wing_deviations = 3`. The puts are thinned to the density of the calls, so
    `wing_strikes = 30` calls mean 50 puts at most. The delta cut of the fit stays at 0.02.
  - Measured the same day on SPY and AMD recorded with 5 deviations a side, the same quotes
    fitted as recorded and cut to 3 deviations (plan, section 8, "From WP-1.4, part 2", with
    the table): on SPY the probability below the fitted strikes falls from 3.45 to 1.34 % at
    the median, for 9 option quotes more a slice and 24 failed fits of 408 where 15 failed;
    on AMD nothing changes, since the delta cut ends the fit before 3 deviations. A lower
    delta cut helps AMD and triples SPY's failed fits, so it is not taken.
  - Carried: a cut by the probability beyond a strike in place of the delta. For AMD beyond a
    year a delta of 0.02 leaves 9.6 % of the probability below the fitted strikes. Not tried;
    the fit's rule is the ported one.
- **Two smiles are said to cross only beyond what their fits' own noise explains** (decided
  2026-12-04, owner, and built): a later smile more than twice the sum of the two RMSE
  shares of the at-the-money IV below the earlier one, where both fits saw quotes, and 0.1 %
  at the least as before (`s3t.analysis.implied`). It answers the morning and the afternoon
  expiration of one day, which lie a session apart: on SPX recorded with wings on 2026-12-04
  the three pairs within 45 days never crossed, and the three beyond 75 days crossed in 25
  of 148 fits, by 0.8 % of the variance at most, where the bound is 1.3 to 2.0 % (plan,
  section 8, "From WP-1.4G and a look at SPXO", with the table). None of the 25 is marked now.

**The subscription demand by need (2026-12-02): decided, not built.** The owner asked for a look
at the subscription budget on 2026-12-01 (plan, section 8, "From WP-1.4, part 2"). This is what
the look found and what was decided in it. No code was changed: the application still asks as
described above ("The surface package", "The chain package", item 4 of "WP-1.4, part 2").

What the application asks today:

- **Counted on the fake broker** (synthetic SPY, SPX and AAPL, the default configuration,
  2026-12-02, by a one-off script; counts of pairs, no timing):
  - A chain window of the default 20 strikes each side asks 322 pairs: quote, Greeks, summary
    and trade of 80 contracts, and the spot. 282 of them are new beside the surface of the
    same underlying. The surface thins its wings, holds no in-the-money wing and asks quotes
    only, so 39 of the window's 81 quote pairs are shared.
  - A window of 120 strikes asks 962 (902 new). A view of 8 default windows asks 2,562 (2,249
    new). The four one-strike windows of an iron condor ask 34 (28 new): the call and the put
    at each strike, four events each.
  - Three views closed one after the other left 3,200 pairs in the grace period.
- **Counted on the kept fits of 12:00 on 2026-11-30** (real quotes): the surface of SPY asks
  2,340 pairs with the spot, 816 for the cores of 34 expirations and 1,522 for their wings;
  AMD's asks 1,730, 600 and 1,128 for 25 expirations.
- **The demand is a level, not a spike.** The pairs stand from the first view or ticket of an
  underlying until the last one is closed and its grace period is over. The fit reads them
  every `refresh_s`. Opening an underlying is a spike in the change budget only.
- **Any chain view or ticket takes the whole surface** of its underlying, through the watch of
  the chain's book. A ticket of four legs on SPY asks about 28 pairs and brings 2,340.

What reads the surface's pairs (read in the code, 2026-12-02):

- **The numbers at an expiration** (POP, expected P/L, CVaR, below and touch) read the smile,
  the forward and the time of that expiration alone, when the slice has its own fit. Another
  expiration contributes only through the fallback smile: its shape comes from all slices with
  an own fit, and its level is held between the fitted neighbours.
- **P(below) at a date that is no expiration** (PRB-15) reads the smiles of the two expirations
  around the date, and nothing of the ticket's own when the date lies before them.
- **The row of an expiration in the chain** reads the forward, the at-the-money IV and the
  expected move: the quotes of five strikes, 10 pairs. The rows of a window read no smile.
- **Nothing in R1 reads the wings of an expiration** that holds no ticket leg and lies around
  no shown date. The reason of item 4 of "WP-1.4, part 2" stands for a slice that a number is
  read from: without wings it was off by 1.0 to 3.7 points of P(below).

Decided 2026-12-02 (owner):

1. **Subscriptions are a resource to be spent with care.** The reasons: the broker may lower
   its limits, and another broker in a later release may allow far fewer (GEN-09). A feature
   may need many pairs; nothing else may hold them.
2. **A pair is subscribed when something shown or computed now needs it,** not because it may
   be needed. It is released when the need is over, after the hold of item 6.
3. **Wings on every expiration are taken back** (item 4 of "WP-1.4, part 2", 2026-12-01). The
   owner counts the raised `max_dte` as an error.
4. **An expiration that nothing uses has no wings and no core of 12 strikes.** A better parity
   forward of an expiration that is not in use is not worth its pairs.
5. **The rows of the expiration list.** The quotes of five strikes (10 pairs) are asked for
   the rows that are in view, and released when a row leaves the view: an open expiration may
   hide all the others. It is a setting with a default by broker: the rows in view, the open
   expirations only, or none, with a bound on the number of rows.
   - **A row whose quotes are not subscribed may show an expected move from the broker's IV of
     the expiration** (the market metrics' figure, already on the row). It is another rule
     than the straddle blend of 2026-11-28 and is named so; the figure is the broker's and is
     renewed about every 30 minutes in the session (note B, addendum of 2026-11-30).
6. **The hold before a release is 15 s,** a setting, to be tuned on real use.
7. **A page that is hidden gives up its views after 10 s,** a setting, to be tuned on real
   use. With the hold a return within 25 s costs nothing.
8. **The pairs that nothing needs are a pool with a bound:** 1,000 pairs by default (an
   estimate: twice what one underlying asks under these rules), a setting. Over the bound
   the oldest go at once. The time alone would not bound it when things move fast: an
   underlying left every 2 s would hold about 3,750 pairs (computed).
9. **The feed holds the released pairs, not each service.** A consumer states what it needs
   now. A pair that leaves every demand goes to the feed's pool with the time of its release.
   It leaves the pool when a consumer asks for it again (no change is sent), when it is older
   than the hold, when the pool is over its bound, or first of all when the budget is short.
   The chain's own grace period (`chain-held`, `[chain] grace_s`) goes; SUB-04 holds through
   the feed, for every consumer.
10. **The chain's rows show own IV and Greeks and ask no Greeks event. The broker's Greeks are
    asked for a ticket leg (the replica reads the broker's IV of a leg) and for a row whose own
    inversion fails** (decided 2026-12-03, owner, on the measurement below: "Measured on
    2026-12-03"). On 2026-12-02 this waited for that measurement: own only with no error that
    matters, the broker's for the rows in view with a poor match.
    - The match is close where the broker uses the market's forward (SPX at every expiration,
      SPY and AMD up to 30 days) and poor for the far expirations of SPY and AMD, where the
      broker's own values do not keep put-call parity. So the poor match is no reason to show
      the broker's values there.
    - Beyond 90 days the application's IV and delta of a stock or ETF option differ from the
      platform's screen by a few points. WP-1.9 expects it.
11. **A function that is known to ask many pairs starts on the user's intent** (a button) and
    has a time limit, so that what is left open does not stay subscribed.

Proposed on 2026-12-02; **decided 2026-12-03 (owner): every one as proposed,** with what is
said at each. Built 2026-12-04 (WP-1.4D, part 2), but for the page that states its rows
(WP-1.5).

- **The needs, one by one:**

  | Need | Arises when | Asks | Pairs |
  |---|---|---|---|
  | Spot | the underlying is open | quote and trade | 2 |
  | Row of the list | the row is in view (item 5) | quotes of 5 strikes | 10 a row |
  | Rows of a window | the rows are in view | quotes | 2 a row |
  | Open interest, volume | those columns are shown (WB-02) | summary and trade | 4 a row |
  | Broker's IV of a leg | a ticket leg (the replica) | Greeks | 1 a leg |
  | Own smile | an expiration holds a ticket leg | core of 12 strikes and wings | about 96 |
  | Date before an expiration | the payoff panel shows it | the same, of the two expirations around the date | about 190 |
  | The fallback's shape | a smile in use has no own fit | wings of the neighbours, more until the shape fits | 100 to 400 |

  - An open window is no use of the smile: the wings come with the first leg. The first
    market-implied number then waits for its quotes (expected 3 to 8 s; not measured). The
    other way, wings with every open expiration, was weighed: numbers at once for about 72
    pairs an open expiration.
  - No set of expirations stands for the fallback. On real quotes SPY needed it for no slice
    and AMD for three expirations in one window. **At most 6 expirations are asked to help;**
    a smile that has no shape then gives numbers marked `unreliable`.
  - A ticket leg asks its own contract, not the call and the put of its strike. The core of
    its expiration holds both sides for the forward.
  - The rows of a window and the open interest and volume follow the page's rows in view and
    its shown columns: the values of a column come a moment after it is shown.
  - The broker's Greeks: item 10.
- **`max_dte` is replaced by the needs** and does not follow the free budget: a set that
  widens when there is room makes a number depend on what else is open.
- **A need counts when it has rested for a second,** a setting, so that a date control or a
  scroll that moves across many expirations asks for none of those it passes.
  - *Proposed 2026-12-03, from WP-1.4D, part 1, for the plan of part 2:* a need that comes
    back within the feed's hold does not rest. Its pairs cost no change, so the wait saves
    nothing, and a second would be lost of the value that is there at once (plan, section 4,
    WP-1.4D).
- **A consumer says at its registration whether its pairs are held** on release. A sweep or a
  recording tool is not held: it would push everything else out of the pool. *Decided
  2026-12-03 with the plan of WP-1.4D, part 1, and built: below.*
- **The chain's book** (documents, cells, the surface watch) is made again on a return within
  the hold, or keeps a short life of its own. The documents come from the registry either way.
  *Decided 2026-12-03, the same: made again, and the surface keeps its set and its last fit.*
- **What is gated** (item 11): a view of the whole surface (VOL-04), with a lapse after some
  minutes unless renewed; the daily snapshot and the open interest (VOL-09, SUB-06) as sweeps
  in bounded batches, never standing. The principle is decided; the times and the sizes come
  with R3.
- **The page tells the backend which rows are in view,** and a view's windows can change while
  it runs. Today a changed window is a new subscription of the topic ("The chain package",
  item 4). This belongs to the plan of WP-1.5.
- **The pool's size is in the use report** (SUB-07). *Built 2026-12-03: below.*
- **When it is built:** as a package of its own before WP-1.5, since the grid needs the rows in
  view. The rows of 4.3 get their wording then. *It is WP-1.4D (plan, section 4).*

What it would cost, computed from the counts above and rough: a ticket on one expiration of
SPY with one chain window about 500 pairs, where today it is about 2,650. The surface alone,
with wings and the full core on the expirations in use only and 10 pairs for every other row:
SPY 670 with one in use and 1,030 with eight, AMD 570 and 910. With the rows by view the
demand is bounded by the screen and not by the chain: a closed list of 35 rows about 350
pairs, whichever the underlying.

Measured on 2026-12-03 (WP-1.4G):

- The own Greeks against the broker's (item 10), on recordings with Greeks events made by
  `tools/surface_record.py --greeks`, one underlying a window, since the Greeks double the
  pairs (SPY about 4,680). `tools/greeks_study.py` makes the comparison: it replays the
  recording and compares each Greeks event with the own values at the event's own time.
  - **A first look, not an answer** (2026-12-03, load 2.5): the recording `rh-20261127`, 160
    options of SPY and SPX that expired that day, 10 minutes of a half day, 310 events compared
    at 11 looks after the surface's set had filled.
  - **The broker's Greeks events are old when they come:** their own time lay 53 s (SPX) and
    83 s (SPY) before the receipt at the median, 103 s at most. At that time the price of the
    event lay half a half spread from the mid of SPY's quote (median size), so the time is the
    time of the broker's computation.
  - **The units agree** for the IV, delta, gamma and vega: own over the broker's 1.04, 1.00,
    1.00 and 0.96 at the median, around the money. Theta gave 5.6 and no unit: on the day of
    the expiration it says nothing.
  - **The values do not agree on that day:** the own IV lay 1.8 to 1.9 volatility points above
    the broker's at the median, and the delta within one delta point for 70 % of SPX's events
    and 74 % of SPY's. A different time to the expiration would do that; it is not looked into.
    A day of expiration is the hardest case and the smallest part of a chain.
  - **SPY over all expirations** (2026-12-03, load 1.6 before and 1.1 after): the recording
    `surface-20261203-1200`, 12:00 to 12:15 New York with `--greeks`, 2,404 contracts, 22,094
    events compared. AMD follows below.
    - **The units are the same** for all five: own over the broker's 1.007 (IV), 0.998
      (delta), 0.997 (gamma), 0.972 (theta, so per calendar day) and 0.996 (vega) at the
      median, around the money.
    - **The broker's Greeks come in rounds about 40 s apart and are old:** an event's own time
      lay 74 s before its receipt at the median, 131 s at most. Its price is the mid of that
      time (0.07 half spreads away, median size).
    - **Up to 30 days the two are close:** the own IV lies 0.1 to 0.5 volatility points from
      the broker's (median size by time to expiry) and within half a point for 51 to 85 % of
      the events; the delta within one delta point for 75 to 88 %.
    - **Beyond 90 days they are apart:** 1.9 points of IV from 91 to 365 days and 3.3 beyond a
      year (median size), and 2.4 and 2.8 delta points. Calls lie below the broker's and puts
      above. The difference is the same when the own model inverts the broker's own price, so
      it is the model's and not the time's.
    - **The broker's values do not keep put-call parity; the own do.** At one strike and
      expiration the broker's IV of the call lies above that of the put by 1.1 points at 2 to
      7 days, 2.4 at 31 to 90, 5.8 at 91 to 365 and 10.5 beyond a year (median; 2,779 pairs),
      where the two half spreads together are 0.1 to 0.3. The own IVs of such a pair differ
      by 0.03 at most at the median. The broker's forward is lower than the one the quotes
      imply, as it would be without a carry (not verified what it assumes).
    - **The own inversion gave no IV for 1.2 % of the events** (6.5 to 8.2 % up to 7 days),
      nearly all as unidentifiable; the broker states an IV for every one.
  - **AMD over all expirations** (2026-12-03, load 1.5 before and 1.8 after): the recording
    `surface-20261203-1306`, 13:06 to 13:21 New York with `--greeks`, 1,747 contracts, 16,892
    events compared. The same picture, larger: AMD pays no dividend and its IV is higher.
    - **The units are the same:** 0.986 (IV), 1.009, 1.013, 1.018 and 0.997.
    - **The rounds are 60 s apart and the events younger:** 9 s before the receipt at the
      median, 29 s at most. So the age differs by underlying.
    - **Up to 7 days the two are close:** 0.4 to 0.6 points of IV (median size), inside the
      half spread of the quote for 88 to 96 % of the events, and the delta within one delta
      point for 99 %. From 8 to 30 days 1.1 points and 88 %.
    - **Beyond 30 days they are apart:** 1.6 points at 31 to 90 days, 2.7 at 91 to 365, 4.6
      beyond a year, and 0.4, 0.8 and 1.7 delta points (median sizes).
    - **Parity again:** the broker's IV of the call lies above that of the put at the same
      strike by 2.8 points at 8 to 30 days, 5.1 at 31 to 90, 8.8 at 91 to 365 and 15.9 beyond
      a year (median; 2,761 pairs); the own differ by 0.1 at most at the median, where the
      two half spreads together are 2 to 3.5. With no dividend the carry is the rate alone:
      the size is that of a rate of zero (computed, rough; not verified).
    - **The own inversion gave no IV for 0.6 % of the events,** all without a usable quote.
  - **SPX, an index** (2026-12-03, load 1.7 before and 1.3 after): the recording
    `surface-20261203-1330`, 13:30 to 13:46 New York with `--greeks --max-dte 7`: the core of
    12 strikes on all 60 expirations of SPXW, SPX and SPXO, wings up to 7 days; 1,887
    contracts. 4,682 events compared at 6 looks; 12,609 more came while the set was filling
    and are left out.
    - **The units are the same:** 0.999 (IV), 1.001, 1.002, 1.004 and 1.001.
    - **The two agree at every expiration:** 0.03 volatility points of IV at the median and
      within half a point for 96.7 % of the events; the delta within one delta point for
      97.4 %. Beyond a year 0.18 points and 78 %; on the day of expiration 0.14 and 96 %.
    - **The broker keeps parity on the index:** its IV of a call and of a put at one strike
      are the same (0.00 at the median and at the 10th and 90th percentile, 2,002 pairs), for
      the AM-settled and the PM-settled expirations alike.
    - **So the difference on SPY and AMD is the broker's forward of a stock or ETF option,**
      not the own computation. The own values keep parity by construction (the forward is
      fitted to it), so parity alone did not show that. The index does: where the broker
      takes the market's forward, the two computations give the same values.
    - **By settlement:** 0.07 points of IV (median size) for the AM-settled expirations and
      0.02 for the PM-settled; 0.19 and 0.04 delta points.
    - **The broker's events were 46 s old** at their receipt (median), 58 s at most.
  - **RUT gave nothing.** The recording `surface-20261203-1351` (13:51 to 14:06 New York)
    holds 31 lines and no event: the stream sent neither a quote nor a trade of the index
    `RUT` in 15 minutes (the session stalled every 60 s, as built). Without a price of the
    underlying the surface places no strike, so nothing else was asked. The chain document
    was read: 33 expirations, RUTW (PM, 24) and RUT (AM, 9). Whether the index is not in the
    account's data or has another stream symbol is not known.

Not measured:

- The own Greeks against the broker's on an index other than SPX, around a dividend date and
  on a thin name.
- The parity forward on 5 strikes against 12. *Measured 2026-12-04 on the kept fits of
  2026-11-30, SPY and AMD: "WP-1.4D, part 2".*
- The wait for the first market-implied number after the first leg. *Measured 2026-12-04 on
  the fake broker only: 0.5 s with a window open, 2.9 s with nothing open ("WP-1.4D, part
  2"). Not on real quotes.*
- Whether the broker's IV of an expiration is the IVX on the platform's row, and how far an
  expected move from it lies from the straddle blend (WP-1.9).
- The hold, the hidden page's time and the pool's bound on real use (WP-1.5).
- The surface's fit of an index on real quotes. SPX is recorded with wings up to 7 days only
  (above); an index whose price the stream does not send cannot be opened at all (RUT).

**WP-1.4D, part 1 (2026-12-03): the feed holds released pairs.** Built on the fake broker and
the virtual clock; no live call. **Decided 2026-12-03 (owner, with the plan of the part): items 1
to 6.** The signatures are in `s3t.subs.released`, `s3t.subs.feed` and `s3t.subs.local`; the
message is `Released` in `status.proto`. No need was changed: the chain, the surface, the quotes
topic and a ticket ask for the same pairs as before. In code and in the reports the pool is called
"released": "pool" is the process pool there.

1. **A consumer says whether its pairs are held:** `Feed.consumer(name, priority, hold=...)`.
   Held when the demand follows what a person looks at: `chain`, `surface` and the quotes topic.
   A ticket has no consumer of its own; its legs are chain views. Not held when a program runs
   through it once: every tool (the recorders, the day run's `measure`, whose removal check has
   to unsubscribe). A consumer that says nothing is not held; a test of the repository requires
   every registration in `backend/src` to say it. A pair of several consumers is held when one
   that asks for the hold was among the last to want it. A pair that the budget cut is still
   wanted and is not held.
2. **The chain's book is made again on a return.** The underlying goes with its last view, with
   its contracts and its watch of the surface. The documents come from the registry, the quotes
   are in the market state, and the values are computed in the first flush. **The surface service
   keeps the chosen set and the last fit of a left underlying for the hold,** as data: no demand,
   no taker, no task. A watch taken in that time states the whole set at once, has the last fit
   from the start (with its own time of the data) and fits warm at its first look. The reason was
   counted (below): chosen again in steps, the wings are asked for 4 s after the return, when the
   feed may have let them go.
3. **The released pairs are no class and have no claim on the budget.** They hold what the grant
   leaves over: at most the smaller of their bound and the budget less the granted pairs, and the
   same for candles. The budget's rule does not see them, so no consumer of any class is cut
   while one of them is held, and the session never holds more than the budget for them.
4. **The order in which they go:** older than the hold; then over the bound, the oldest release
   first; then what the grant needs of room. Inside one release the least important goes first,
   the mirror of the budget's rule: the lowest class, the consumer registered last, the end of
   its order. A lost session takes all of them: they are no demand, and a new session is not
   sent them (BRK-02).
5. **Additions go before the removals of what was held.** A pair that went for its age or for
   the bound is removed after the additions of the grant, except as many as the additions need
   to stay inside the budget. Every other removal goes first, as before. Without it, leaving an
   underlying that is larger than the bound puts its removals in front of the next one's quotes:
   SPY's 1,662 over the bound are about 11 s at 150 a second (computed).
6. **The use report** (SUB-07). The health record has `subscriptions.released`: the pairs, the
   bound, the hold, the pairs taken again (each saved a removal and an addition) and the counts of
   those that went, by reason (age, bound, budget, dropped with a session or a doubt); `hold` on
   each consumer; `surface.kept`. The status message has the pairs, the bound, the hold and the
   pairs taken again, and the Status screen shows them. The day run's samples take the record.

Settings: `[subscriptions] hold_s = 15.0` and `most_released = 1000`; 0 in either holds nothing.
`[chain] grace_s` is gone, with the consumer `chain-held`, `ChainStatus.grace_s` and the count of
held views. A configuration file that still sets it is refused at start.

What a pair that comes back has, exactly: the grant follows the demand after the gathering time
of 50 ms, as every grant does, and from then on the market state serves the value, the newest one
received while the pair was held (the rule of "WP-1.3R, part 1", item 7). No message is sent.

**Changed or added while building. Decided 2026-12-03 (owner), one by one: every one as
built,** the second with a live check. What was said at each is at its place:

- The bound's setting is `most_released`, like `most_strikes` and `most_windows` (the plan said
  `released`). **Decided 2026-12-03 (owner): `most_released`.**
- **An addition that a rate error or a refusal followed is in doubt, like a removal.** Found
  while building, in the rule of "WP-1.3R, part 1", item 7: such an addition was taken as not
  held and no more. Let go before it was sent again, it was never removed, and where the server
  had taken it, it stayed subscribed until the next session. Reproduced on the fake broker with
  a consumer that is not held, then fixed: its pairs are in doubt, so one that is wanted is added
  again and one that is not is removed again. A held pair needs it: it sits at the server with
  no removal planned.
  - **Decided 2026-12-03 (owner): as built, with a live check.** The rule rests on one thing:
    that the server does not mind a removal of a pair it does not hold. The repeated removal of
    "WP-1.3R, part 1" rests on the same.
  - **Checked live the same day, 15:15 New York** (a one-off script, read-only; one session of
    48 s, seven subscription messages, at most two pairs held; the trade of SPX as the control;
    counts only). Removed: a quote that was never added, on a channel that held nothing; a
    trade that was never added, on the channel that held the control; a quote a second time,
    7 s after its removal; a quote together with one that was never added, in one message.
    **The server sent no notice for any of them,** the session stayed connected without a
    reconnect, and the control went on at about one trade a second through every step. No event
    came for a pair that was never added.
  - **A pair that is added after its removal gets a value at once:** the first quote came
    0.13 s after the addition, the first time and after two removals alike. The removed quote
    sent nothing in the 7 s after its removal. That is the "not measured" of "WP-1.3R, part 1",
    item 7, for one pair on one afternoon.
  - Not checked: a message of 100 pairs; a candle; a removal on a session that is at its rate
    limit, which is where the rule acts.
- The surface keeps its set by the time of the data, and forgets it when the service is next
  asked something; it has no timer. **Decided 2026-12-03 (owner): as built.**
  - The time of the data is the feed's clock on the live broker. In a replay faster than its
    pace the surface forgets sooner than the feed lets go; a return then finds its pairs and
    chooses its set in steps again.
  - A watch that comes back is served a fit up to the hold and one refresh old (45 s with the
    defaults), under its own time of the data; a new fit follows at the first look.
  - For part 2: what is kept becomes the chosen strikes of each expiration in use, and the
    last fit. The rule stays.
- `Wanted` and `ConsumerUse` carry the consumer's `hold`, so the budget's module changed by one
  field (the plan said it would not change). The grant does not depend on it. **Decided
  2026-12-03 (owner): as built.**
- The status message carries the hold beside the three figures of the plan. **Decided
  2026-12-03 (owner): it stays.** The row of the Status screen reads it; it is a setting, as
  the bound and the budgets in the same message are.
- `tools/timings.py ingest` is new (its timing is in `docs/measurements.md`). **Decided
  2026-12-03 (owner): it stays, without a test of its own,** like the other timing tools. It
  calls the market state's ingest directly, with a stand-in for the feed.

Counted on the fake broker, 2026-12-03 (pairs and subscription changes as the fake server got
them; the tests assert them, `tests/subs/test_feed_hold.py` and
`tests/analysis/test_chain_service.py`):

| Case | With the hold | Without |
|---|---|---|
| A window of 322 pairs let go and asked again after 10 s | 322 changes in all: none for the release, none for the return | 966 |
| The same after 16 s | 966 | 966 |
| Two underlyings of 500 pairs looked at in turns, every 2 s, 20 turns (the pace off) | 1,000 | 19,500 |
| 20 underlyings of 500 pairs, each asked for 2 s (the pace off) | 20,000; at most 1,000 pairs held, 1,500 at the server | 20,000; 500 at the server |
| The same with a bound that never binds | at most 4,000 held, 4,500 at the server | |
| A budget of 100, 60 pairs held, the background class asks 80 | 80 granted, nobody cut; 40 of the held went first; never more than 100 at the server | |
| A chain view of SPY closed and opened again after 5 s and after 12 s (1,149 pairs, small set) | 0 changes; every contract of the window computed and the forward of the kept fit in the snapshot | |
| The same without the surface's kept set | 5 s and 9 s: 0 changes. 12 s: 179 pairs gone and added again, 358 changes. Each time the forward of a fit 4.0 s after the return | |

- **The time alone holds 4,000 pairs, not 3,750,** in the case of decision 8: eight releases are
  younger than 15 s at a time.
- **At the real pace that case is bounded by the change budget, not by the pool:** 500 pairs
  every 2 s are 30,000 changes a minute, against 8,000. The tests switch the pace off to see the
  pool alone.
- **Where nothing comes back the hold saves nothing and costs nothing:** the same removals go
  later.

Found and not done:

- **A chain view that comes back has its quotes in its second message, not its first.** The
  window is asked for when the documents are read, the grant follows 50 ms later, and the topic
  takes its snapshot in between; the rows are filled by the next flush (seen in
  `tests/api/test_chain.py`). With the chain's own grace period the snapshot had them. Two ways,
  neither tried: the topic waits for the grant, or a demand that only takes back held pairs is
  granted without the gathering time.
- **The surface of SPY is larger than the bound until part 2.** On real quotes it asks 2,340
  pairs (counted 2026-11-30); with a window, 2,662 are let go and 1,000 are held, the window and
  the nearest cores first. A return then costs about 1,660 additions, where the 60 s of the
  chain's grace period cost none (computed).
- **Not verified:** nothing live; the hold and the bound on real use (WP-1.5); the Status screen
  was built and its tests pass, the page was not looked at.

**WP-1.4D, part 2 (2026-12-03 and 04): the needs in the services. Built in two sessions:** the
services ask by need (2026-12-03 and 04); then the wire, the hidden page, the app's connection
module, the tools and the measurement after (2026-12-04, "The second session" below). On the fake
broker; no live call. The plan of the part was approved by the owner on
2026-12-03. The signatures are in `s3t.subs.feed`, `s3t.subs.local`, `s3t.analysis.surface`,
`s3t.pricing.surface` (`fit_slices`), `s3t.analysis.chain` (`Asked`, `Contract`,
`ChainView.change`), `s3t.analysis.tickets`, `s3t.pricing.moves`, `s3t.api.channel` (`Mailbox`,
`Topic.shown`) and `channel.proto` (`Change`, `Page`).

**Decided 2026-12-03 (owner, with the plan):**

1. **The broker's Greeks: decision 10 as recorded.** `[chain] broker_greeks = "failed"`: a
   ticket's leg asks its own, and a row in view whose own inversion fails. `"rows"` asks them
   for every row in view, as until now; `"none"` for no row. The brief of the part still said
   "as today"; it was written before the decision.
2. **The rest: the service marks, the feed keeps the clock.** A service marks the pairs that
   follow a control that moves: the rows of a window, the rows of the list, open interest and
   volume, the date. The feed grants a marked pair when it has stood in that demand for
   `[subscriptions] rest_s = 1.0` without a break, and at once when it costs no change (the
   connection holds it, held after a release or granted to anyone). Pair by pair, so of a need
   that is half held that half comes at once. Not marked: the spot, a leg's contract, the
   smile of a leg's expiration, the helpers. This settles the proposal of part 1 (a need that
   comes back within the hold does not rest).
3. **The date: the request states it.** A `below` request about a date before the expiration
   puts the two listed expirations around that date in use for the ticket, in place of those
   of the date before, until the question has not come again for `[ticket] dated_s = 15`.
   Nothing in R1 starts on a button; the gated functions of R3 take the same lapse.
4. **A hidden page: the page tells the backend, and the backend ends the views** after its
   time. *Built 2026-12-04: "The second session" below.*

**Built, and how** (each has its tests: `tests/subs/test_feed_rest.py`,
`tests/analysis/test_surface_service.py`, `test_chain_service.py`, `test_ticket_needs.py`):

- **The feed:** `Demand.set(subs, resting=...)`. A resting pair is left out of what the budget
  sees: it is in no class, nobody is cut for it, no `Reduction` is told. `FeedStatus.resting`,
  and `FeedStatus.changing` while a demand is stated and its grant not computed. `settled()`
  waits for what rests.
- **The surface:** a watch says what it needs, `Watch.ask(rows=, smiles=, resting=)`. A row
  asks 5 strikes around the money, calls and puts: the parity forward, the IV of the quote
  nearest the money, the quotes of the expected move; no smile. A smile asks the core of 12
  and the wings. An expiration in neither asks nothing. The demand's order: spots, cores of
  the smiles, rows, wings. `[surface] max_dte` is gone: a file that sets it is refused.
- **A number does not depend on what else is open.** Three things did, and each is cut:
  - the fallback's shape was pooled over every slice with an own fit. Now every expiration is
    fitted by itself (`fit_slices`), and one without an own fit at the shape of its own
    helpers only: its nearest listed neighbours in time, two at first, two more while fewer
    than two of them have an own fit, `[surface] most_helpers = 6` at most. `fit_surface` is
    unchanged and stays for the tools;
  - the reach of the wings took the at-the-money IV of the nearest slice where the
    expiration had none. Now its own only;
  - a date between two expirations was mixed from the two nearest slices that had a smile,
    and the basis ran over all slices. Now `ChainView.dated` reads the two listed neighbours
    (`ChainView.around`) and no other, or says why not.
- **A smile is read when it is whole** (`Watch.why`; `ExpirationPricing.smile_why`): the
  expiration is in use, its wings are chosen, every pair of its set has a value, or the feed
  has sent all it was asked for and three looks brought none, and the budget cuts none of its
  pairs. Until then a market-implied number has no value and the reason in words: "the quotes
  of the smile of KEY are still coming (n of m)", "the subscription budget cuts its quotes".
  Never a value from a smile without wings.
- **The chain:** a view says what it asks, `Asked(windows, listed, extras, legs, leg_greeks,
  smiles, dated)`, and changes it while it runs, `ChainView.change`. A window is the rows in
  view: quote of call and put. `extras`: summary and trade of those rows. `listed`: the keys
  of the rows of the list in view, at most `[chain] most_listed = 40`; `[chain] list_quotes =
  "view"` or `"open"`. The rows that came in with a change are sent as changed rows.
- **The expected move** of a row whose five strikes have no quotes is the underlying's price
  times the broker's IV of the expiration times the root of the time to the settlement,
  method `"broker iv"` (`s3t.pricing.moves.from_iv`).
- **A ticket** holds one chain view with its own contracts (one quote each, and the Greeks
  event while the replica is configured) and the smiles of its legs' expirations. The windows
  of one strike a leg are gone.

**What each number of "WP-1.4, part 2" reads now:**

| Number | Reads | While its quotes come |
|---|---|---|
| POP, expected P/L, CVaR | the first expiration's own smile, fitted alone, its parity forward scaled by the spot | no value, the reason |
| `below`, `touch` of a short strike | the smile of the strike's own expiration | the same |
| `below`, `touch` of a breakeven | the first expiration's smile | the same |
| P(below) at an expiration | that expiration's smile | no values, the reason |
| P(below) at an earlier date | the two listed expirations around it, both whole | no values, the reason; always at the first question |
| A number from a fallback smile | the expiration's quotes at the shape of its helpers; `unreliable` | no value until a helper is whole |
| The platform model's numbers | the broker's figures only, as before; the leg's Greeks event comes with the leg | "the broker states no IV of ..." |
| A row's own IV and Greeks | the forward from 5 strikes; from 12 when in use | the model forward of a stock or ETF; none of an index |

**Changed or added while building, in the first session. Decided 2026-12-04 (owner): every one
as built.** They were proposals until then:

- **A row without a forward or without a quote has not failed its inversion.** Otherwise
  every row asked the broker's Greeks at each opening. So under the default an index shows no
  Greeks on its rows in the seconds before its first forward; `"rows"` shows the broker's.
- **A smile that was whole at a fit stays whole when the money moves** and it gets other
  strikes. It is read on from the strikes it has, and does not go for the seconds its new
  quotes take.
- **The surface looks every 0.25 s while something asked waits** for strikes or values, and
  fits at once when a set has got its values. Otherwise every 2 s while a set fills.
- **`BelowRequest.shown`** names the column whose date is shown (WB-16). The request's dates
  are evenly spaced, so the selected date needs an index. Without it: the first date after now.
- **`list_quotes` has no value "none"** (decision 5 names three): an open window needs the
  forward of its expiration. And one default, not one per broker: there is one broker.
- **The strikes of an expiration that went out of use are kept for the hold,** each by itself,
  not only those of an underlying that was left.
- `most_listed = 40`, the helpers' steps of two, and `[server] hidden_s` (no `[api]` section).

**Counted on the fake broker before any change, 2026-12-03** (real clock, real pool, default
settings, load 1.4 to 1.9; pairs granted and subscription changes as the fake server got them):

| Case | Pairs | Changes |
|---|---|---|
| A ticket of four legs of SPY with one chain window | 2,273 (chain 322, surface 1,991) | 2,273 |
| The surface of SPY alone, 28 expirations | 1,990 | 1,990 |
| A closed list of SPX, 43 rows | 3,160 | 3,160 |
| The first market-implied POP after the first leg, a window open and settled | 0.01 to 0.02 s, three runs | 0 |
| The same with nothing open | 4.5 s, three runs | 1,996 once settled |

The 4.5 s were a number from a smile on its core, before its wings had come. In the tests, on
the virtual clock and with 8 wing strikes a side: a ticket of four legs asks at most 46 pairs, a
window of 20 rows 40 and 10 of the surface.

**The second session (2026-12-04): the wire, the hidden page, the app, the tools.** Each has its
tests: `tests/api/test_channel.py`, `test_chain.py`, `test_page.py`, `test_ticket.py`,
`tests/analysis/test_independence.py`, `tests/pricing/test_surface.py`, the three tool tests,
`frontend/src/lib/connection.test.ts` and `channel.test.ts`.

- **The wire, one change.** `ClientMessage` has `Change` (the number of a running subscription
  and a chain topic) and `Page` (`hidden`). The chain topic has `listed` and `extras`. The
  refusal kinds have `HIDDEN`. The fixtures `chain_change` and `page` hold both directions
  together (`proto/fixtures`).
- **A change of a running chain subscription.** The message is the whole of what the
  subscription asks from then on. The subscription keeps its number and gets no snapshot: the
  rows that came in are in its next message, each whole, and a row that went is not told. The
  connection gives every subscription a mailbox (`s3t.api.channel.Mailbox`); the chain topic
  takes the changes from it and hands them to `ChainView.change`.
- **A hidden page** (decision 7). The client says `Page(hidden)`. After `[server] hidden_s = 10`
  the connection ends its `quotes`, `chain` and `ticket` subscriptions as `HIDDEN` and refuses
  a new one the same way, until the client says that the page is shown. `status` and
  `selection` go on: they ask the broker for nothing (`Topic.shown`). The feed holds the pairs
  for its own time after that, so a return within 25 s costs no subscription change (counted:
  `tests/api/test_page.py`).
- **The route of `below` takes `shown`** (`BelowQuery.shown`): the column whose date the page
  shows.
- **The app's connection module** (`frontend/src/lib/connection.ts`). `Handle.change` sends a
  `Change` for a chain subscription that is current and keeps its underlying; every other
  change is a new subscription, as before. The page's word goes out after every open and on
  `visibilitychange`. A subscription that the backend ended as `HIDDEN` waits and is asked
  again when the page is shown. No chain screen yet (WP-1.5).
- **The health record has `subscriptions.resting` and `changing`.** The status message has
  neither: both last a second or less, and a status bar would only flicker with them.
- **The tools.** `--max-dte` is an option of `surface_record`, `surface_windows`,
  `surface_study` and `greeks_study`, no setting: the expirations up to that many days ahead
  are asked as smiles, the later ones as rows (`surface_record.ask_by_dte`).
  `tools/timings.py demand` counts the cases of the table above with the new calls.
- **The independence of a number is a test** (`tests/analysis/test_independence.py`). The same
  ticket valued alone and beside another window, another ticket, a question about a date and
  1,000 held pairs, at the same instant of a market that does not move:
  - the `SliceInput` of its expiration that the fit was handed is the same to the last bit;
  - a cold fit of it, the other expirations beside it, gives the same smile to the last bit;
  - the ticket's numbers are the same within 0.01 percentage points and 5 cents. Measured:
    0.0001 points and 0.0001 dollars at most. They are not the same to the bit, since a fit
    starts from the one before.
  - A budget of 30 pairs, too short for the smile: every market-implied number has no value
    and the reason "the subscription budget cuts its quotes".
- **`fit_slices` has its own tests** (`tests/pricing/test_surface.py`): a slice is the same to
  the bit whatever is fitted beside it; a thin slice has no smile without helpers and the
  shape of its helpers alone with them; a slice that is fitted beside and is no helper does not
  move it, where `fit_surface` let it.

**Changed or added while building, in the second session. Decided 2026-12-04 (owner): every
one as built.** They were proposals until then:

1. **A change that cannot be served ends the subscription** as `INVALID`: one of another
   underlying, of another topic, or out of the bounds of a view. The chain service keeps such a
   view on what it asked before; the topic ends it all the same, because the protocol has one
   word for a refusal, and that word ends a subscription. The page subscribes anew.
2. **Only the newest change counts.** The mailbox holds one. A change that the next one
   overtakes is never served, as a state that the next one overtakes is never sent.
3. **A change for a number that does not run is ignored,** like the end of one: the
   subscription may have ended by itself a moment before.
4. **The time of a hidden page runs from the first word.** Said again, it does not start anew.
   A subscription made while it runs is served, and ends with the others. `hidden_s = 0` ends
   them at once. A connection that never says anything counts as shown, so a client that does
   not know the message loses nothing.
5. **`HIDDEN` is no refusal for a store of the app.** The subscription's state is `waiting`,
   and its last value stays, marked as not current. It is not asked while the page is hidden,
   also not after a reconnect. One that is refused as hidden although the page is shown is
   asked again at the pace of a failure (2 s, doubling), not at once: a guard against a loop.
6. **The page's word is sent after every open, also when the page is shown.** The backend
   keeps nothing of a connection that ended.
7. **`resting` and `changing` on the health record only** (above). The plan had left both
   ways open.
8. **Beyond `--max-dte` a tool asks rows of five strikes,** where it asked cores of 12 until
   now. The option takes 0 to 1,100 days.
9. **`surface_record` counts the whole smiles before it starts its time.** Between the first
   fit and the choice of the wings the surface's status says "not filling" for a moment (found,
   below); the tool took that for the end of the filling in one test of four.
10. **`greeks_study` takes a surface watch of its own** and has `--max-dte`: a chain view
    without windows asks the surface for nothing now.
11. **`surface_study` keeps with every fit whether it was fitted by slices,** and fits it again
    the same way; a file kept before 2026-12-03 is fitted together, as it was made. Its table 4
    (the fallback at the surface's shape) is empty for a replay made since: such a surface has
    no shape.
12. **`tools/timings.py demand` counts the list through a chain view** with every row stated,
    so it is bounded by `most_listed`: 40 of SPX's 43 rows.
13. **The tolerance of the independence test:** 0.01 percentage points and 5 cents, a
    hundred times what was measured.

**Counted on the fake broker after the change, 2026-12-04** (`tools/timings.py demand`: real
clock, real pool, default settings, a backend of its own per case, load 2.1 before and 1.1
after; pairs granted and subscription changes as the fake server got them):

| Case | Before | After | Changes after |
|---|---|---|---|
| A chain window of SPY, 20 strikes each side | 322 | 82 (the surface's 12 are among them) | 82 |
| A ticket of four legs of SPY with one chain window | 2,273 | 126 (chain 86, surface 80) | 126 |
| The same ticket with nothing open | 1,996 | 84 (chain 10, surface 80) | 84 |
| The list of SPY, 28 rows, one expiration in use | 1,990 (the whole surface) | 338 | 338 |
| The same with eight in use | 1,990 | 815 | 815 |
| A closed list of SPX, 40 of 43 rows | 3,160 | 382 | 382 |
| The first market-implied POP, a window open and settled | 0.01 to 0.02 s | 0.54 s (0.55 at most, three runs) | |
| The same with nothing open | 4.5 s, from a smile on its core | 2.9 s (three runs), from the whole smile | |

- **The synthetic chains are smaller than the real ones:** SPY has 28 expirations there and 34
  on 2026-11-30. The estimate of 2026-12-02 for real quotes was 670 pairs with one expiration in
  use and 1,030 with eight; it is not counted on real quotes.
- **With a window open the first number waits half a second,** where it was there at once: the
  window no longer brings the smile. Until then the number says "the quotes of the smile of
  KEY are still coming (n of m)".
- **With nothing open** it says, in turn: no price for a leg; the wings wait for the
  at-the-money IV; the quotes are still coming; the smile is being fitted. Never a value.
- **The fake server answers at once.** On the live broker the first quote of a pair came 0.13 s
  after its addition (one pair, 2026-12-03), and a set of 80 pairs is 0.5 s at 150 changes a
  second. The wait on real quotes is not measured.

**The parity forward on 5 strikes against 12, measured 2026-12-04** on the kept fits of the
three recordings of 2026-11-30 (a one-off script, every fourth fit that was not filling: 43
fits, 1,255 slices of SPY and AMD; load 1.7): both forwards computed again by
`parity.parity_forward`, on the five strikes of a row and on the 12 of a core.

- **No row fell to the model forward** where the core had a parity forward: both were from
  parity in every slice.
- **SPY up to a year:** the two differ by 0.03 to 0.6 basis points at the median and 3.3 at
  most in the 99th percentile. The forward's own step from one kept fit to the next is 0.3 to
  1.0 basis points there, on 5 strikes as on 12.
- **SPY beyond a year:** 3.3 basis points at the median, 13 at most, the forward of 5 strikes
  lower by 2.8 at the median; the step is 1.8 to 2.0.
- **AMD:** 0.0 to 1.4 at the median, 14 in the 99th percentile at 8 to 30 days; the step is 1.5
  to 13. Beyond 90 days the two are the same number: the band of the parity fit holds the
  same few strikes either way.
- So a row's forward on 5 strikes lies within the forward's own noise, except SPY beyond a
  year, where it is lower by about 3 basis points. Not looked at: an index, a day with an
  ex-dividend date near, where the in-the-money calls are dropped.

**Found and not done:**

- **The surface's status says "not filling" for a moment before the wings are chosen.** The
  first fit of the cores ends, and the wings are chosen at the next look, 0.25 s later. What
  reads `filling` in between takes the set for whole (the recording tool, a test of the health
  route; both count the whole smiles now). `Watch.why` is not affected: it reads whether the
  smile is whole.
- **A row of the list that comes into view shows the broker's expected move for up to 6 s.**
  Its quotes rest for a second and come at once after that; the figures of the expirations are
  made again every 5 s (`HEAD_S`). For WP-1.5: make them again when a row gets its forward.
- **A `below` question is a REST request and does not end with a hidden page.** A page that
  goes on asking while hidden keeps the date's two expirations in use. For WP-1.7: the panel
  stops asking when the page is hidden.
- **The rows of a window that are among the five strikes of the expiration's own row have
  their quotes at once** after a scroll, the others after the rest: the surface holds those
  pairs already. It is as decided (a pair that costs no change is granted at once), and it
  shows as rows near the money filling before the others.

**Not verified:** nothing live. Whether the broker sends a Greeks event at once on a
subscription (the platform numbers of a new leg wait for it). The expected move from the
broker's IV against the platform's row (WP-1.9). The wait for the first market-implied number on
real quotes. The counts on real chains. A page that a browser really hides: the browser suite
makes the page say that it is hidden and sends the browser's own `visibilitychange`, in three
engines, and the quotes end and come back on the same connection; no engine there can put a tab
in the background. No page shows a chain yet, so a change in place was sent by tests only.

**The order of the priority classes (2026-12-04): decided, and the order built.** The owner
looked at the proposed wording of SUB-03 and changed the order of its classes; the four details
that this left open were decided the same day (below).

Decided 2026-12-04 (owner):

1. **The order, the most important first: open positions and alerts, visible views, the
   recorder, background work.** Until now the recorder came first.
2. **When the budget is tight the classes give way from the end.** Background work is delayed
   first, "to some sensible amount"; then the recorder is reduced; then the views; open
   positions and alerts last.
3. **A day on which the recorder was reduced is marked in that day's metadata.**

The owner's reasons:

- Background work has no tight time budget, so it can be delayed. It can likely not be delayed
  without end.
- What the recorder misses can be bought from a data vendor. The recorder is a way to have
  the history of the options that expire the same day without paying for it; an incomplete day
  is no great worry as long as it is known.
- Alerts and open positions matter more than views. It may be sensible to let the user decide
  otherwise and put the interactive views first.

What it means, read in the code and the documents (2026-12-04):

- **Nothing a user sees changes today.** Every consumer of the application is in the class of
  the views (`chain`, `surface`, the quotes topic). No recorder, no positions, no alerts and no
  background work exist yet.
- **It decides who gives way once the recorder is a module of the backend.** The recorder takes
  about 7,800 subscriptions (product definition, section 9) of a budget of 10,000. With the
  recorder first, a view found 2,200 pairs. With the views first, the recorder is reduced by
  what the views ask, which is some hundred pairs now that the demand follows the need
  (counted on the fake broker: 126 for a ticket with a window, 338 to 815 for a list).
- **In the code the order is the order of `s3t.subs.feed.Priority`.** Three tools register as
  the recorder on a feed of their own (`capture.py`, `timings.py reader`,
  `recording_size.py`), where the class decides nothing.

Decided 2026-12-04 (owner), the four details that the order left open, each as proposed:

1. **The order is built now, as a change of its own.** *Built 2026-12-04:* `Priority` is
   positions and alerts, views, recorder, background. The budget, the order in which additions
   are sent, the order in which held pairs go, the health record and the Status screen follow
   it without a change of their own: they read the order of `Priority`, or the order of the
   grant that the budget made from it. The numbers of
   `DemandClass` on the wire stay; they are names. Two tests stated the old order and state
   the new one (`tests/subs/test_budget.py`, `tests/subs/test_feed.py`).
2. **The bound on the delay of background work: 15 minutes by default.** A piece of
   background work states how long it may wait. When that time is over it is granted ahead of
   the recorder, and of the recorder alone: it never takes pairs from a view or from positions
   and alerts. Not built: with the first background function (R3).
3. **The mark of a reduced recorder.** The day's metadata lists every time span in which the
   recorder had fewer pairs than it asked for, with the pairs asked and granted. Not built:
   with the Recorder release, as a requirement of its own beside REC-01 and REC-02. The
   reduction is told to the consumer today (`Reduction`), so the recorder has what it needs.
4. **Views before positions and alerts is a setting,** positions first by default
   (`[subscriptions] first = "positions"` or `"views"`, proposed name). Not built: with the
   first consumer of positions (R5); until then there is nothing to put in order. For that
   package: the order is read from the values of `Priority` in three places (the budget twice,
   and the order in which additions are sent), so the setting needs a rank that the feed hands
   to them. The held pairs follow the budget's order.

**Open interest once a day (2026-12-04): decided; built for an opened expiration on 2026-12-05
(WP-1.5, part 2, below).** The owner looked at the proposed
wording of SUB-06 and decided how the open interest is collected; the wording written from it
and the details below were agreed the same day.

Decided 2026-12-04 (owner):

1. **Open interest does not change during the day, so it is enough to catch it once a day.**
   A value that was collected is kept and used for the whole day.
2. **When it is collected: if open interest is shown in a view, right when an expiration is
   opened for the first time that day,** by a quick sweep or together with other data.
3. **Named at first as maybe nice for the use of the screens:** to collect the open
   interest of all expirations by itself for the underlyings that are marked for it in a
   watchlist, as a kind of background work that sweeps over the symbols at a sensible rate and
   builds the cache. (The owner wrote "whitelist" and corrected it the same day.) It is a
   sentence of SUB-06 as agreed, for R3.

What it changes against what is built (WP-1.4D, part 2):

- **Today a view that shows the columns asks the summary and the trade of its rows in view,**
  4 pairs a row, for as long as the columns are shown (`Asked.extras`). The summary carries the
  open interest, the trade the day's volume.
- **With the decision the summary is no standing need.** The open interest of a row comes from
  what was collected that day. The volume changes all day and stays a need of the rows in
  view: 2 pairs a row instead of 4.
- **A scroll then shows the open interest at once,** where it now comes a second after the row.

Decided 2026-12-04 (owner), what the decision left open, each as proposed:

- **The sweep of an opened expiration:** the summary of every contract of the expiration, both
  sides, in batches of at most 200 pairs; a contract is let go when its event has come, or
  after 5 s without one. It runs in the class of the views, behind every quote, and is not
  held after its release, as no sweep is (decision of 2026-12-03). An expiration of SPX has
  about 500 contracts on average (estimated: 31,158 contracts, product definition, section 9,
  over the 60 expirations counted on 2026-12-03), so about three batches. Not counted by
  expiration and not timed.
- **Only when the column is shown.** An expiration that is opened with the columns hidden is
  swept when they are first shown.
- **The day is the New York trading day of the data.** When the feed's summary turns to the
  new day's open interest is not known: a search of note B for it found no measurement. Until
  it is measured,
  a value collected before 09:30 New York is collected again at the first opening after it.
  **Replaced 2026-12-08** (below, "The backend session, second half", decision 1): the figure of
  a trading day is the feed's from 07:45 New York.
- **Where it is kept:** in the backend's memory and in the state file, by contract and day, so
  that a restart does not sweep again. The values of the day before are dropped.
- **The wire:** `extras` stays one switch for both columns. The row's open interest is filled
  from what was collected; the topic sends it with the row.
- **The marked underlyings.** Proposed: a mark "collect open interest" on a symbol of a
  watchlist (WP-1.8 builds the watchlists). The
  sweep over all expirations of the marked symbols is background work: the last class, at a
  bounded rate, delayed first when the budget is tight ("The order of the priority classes").
- **When it is built:** the collection for an opened expiration with WP-1.5, part 2, which
  shows the columns (WB-02); the marked underlyings with R3, beside the daily snapshot
  (VOL-09). Until then the columns are served as built.

Not verified on 2026-12-04: that the open interest of the feed's summary stands still during the
session, which the decision rests on. It is what the exchanges publish (one figure a day, before
the open); the feed was not watched for it. **Measured the same evening on the owner's stream
dumps, for SPXW: it stands still** (below, "WP-1.5, part 2", "What the recordings say").

**WP-1.5, part 1 (2026-12-04): the option chain, laid out.** The first screen of R1: the chain of
the workbench with its list of expirations, its strikes from the Arrow route and its rows in view
stated to the backend. Built in `frontend/` alone; the backend, the wire and `proto/` are as they
were. The modules: `lib/arrow.ts`, `lib/chain/` (`table`, `book`, `layout`, `figures`, `cells`,
`keys`), `lib/virtual.svelte.ts`, `stores/chain.svelte.ts`, `components/chain/`,
`components/Divider.svelte`, `components/PanelHeader.svelte`, `screens/Workbench.svelte`. Tests:
the unit tests beside the modules, `frontend/e2e/chain.spec.ts`, `a11y.spec.ts`, and a made-up
chain of real size served through the browser suite's routes (`frontend/e2e/madeup.ts`).

**Decided 2026-12-04 (owner, with the plan of the part): every item as proposed.**

1. **The two libraries** (QA-07, the version rule). `@tanstack/virtual-core` 3.19.11: MIT,
   released 2026-11-03, no dependencies; used through an own binding in runes, not through
   `@tanstack/svelte-virtual`, whose binding is built on stores. `apache-arrow` 21.2.0: Apache-2.0,
   released 2026-07-21; with it `flatbuffers` (Apache-2.0), `tslib` (0BSD), `json-with-bigint`
   3.5.12 (MIT) and a second copy of `@types/node`, 25.9.9 (MIT, types only). No exception was
   needed. The lock gained these six packages and changed in nothing else.
2. **Where the package is cut.** Part 1 lays the screen out and states the rows in view. It also
   writes the rows of the topic's messages into its columns and empties the rows it no longer
   asks: a snapshot and a change have one form, and without it a row that scrolls into view
   would stay empty. Part 2 has what a streaming value means on the screen (stale, the source of
   the Greeks, waiting, hidden, refused, lost), PRF-08, and everything a click does.
3. **The screen** is `workbench`, with `symbol` and `open` (the keys of the open expirations)
   in its address. The width of the chain and the last symbol are kept in the browser. Status
   stays the screen of an address that names none.
4. **The first open expiration** (WB-01): the nearest to 45 days, counted as calendar days from
   the New York date of the data to the date of the expiration; of the standard roots; of two
   equally near the earlier; of an AM-settled and a PM-settled one of the same day the PM.
5. **The money of an expiration is its forward,** and the price of the underlying while it has
   none. The line, the shade of the side in the money and the tint of the expected range follow
   it, and the mark on the line says which it is ("Fwd", "Spot"). The mock-up took the spot.
6. **An expiration that is opened shows its money:** its rows open scrolled to the line. The
   mock-up scrolled once in the life of the page.
7. **The IV of a row of the list** is the surface's at the money, the application's own. Without
   one it is the broker's IV of the expiration, marked "b"; an expected move by the broker's IV
   has the same mark. The legend says what the mark means.
8. **The keyboard** (WCAG 2.1.1; the table is in `lib/chain/keys.ts`). The grid is one stop of
   the Tab key and a tree grid for a screen reader. The arrow keys move a position: the row of
   an expiration or a cell of a strike row. Right and Left open and close an expiration; Right
   on an open one leads to its strike row at the money; Page Up and Page Down move a screen;
   Home and End go to the ends of a row, with Ctrl to the ends of the list; Enter and Space
   open and close. The row of the position stays in the page while it is out of view, so the
   focus is not lost to a scroll.
9. **Exactly the rows in view are stated,** without a margin, 200 ms after the last scroll. *The
   owner asked for a margin as a setting the same day, after the look: below.*
10. **Open interest and volume** are whole numbers with separators, not "1.2k".
11. **`PanelHeader`** is taken out of `Panel`, for an area that is no panel.
12. **The made-up chain** reaches the page through Playwright's routes, in the wire's own forms.
    No test code is in the app.

**How it is built:**

- **The chain is held in columns** (`lib/chain/book.ts`): a typed array per figure and side for
  each open expiration, written in place by a message. What changed is kept as a set of rows
  until the grid takes it, once a frame. A rendered row holds one number of the store that
  rises when that row changed; nothing of the chain is deep state. The store is on the base of
  the topic stores, with the book as its value.
- **The grid is no `Panel`.** One element scrolls. The titles of the list and the head of the
  open expiration in view are sticky inside it; the head sticks inside the box of its own
  expiration, so it leaves with its last strike. Every height is a constant of
  `lib/chain/layout.ts`, and where an item lies is arithmetic.
- **What the page asks:** first the underlying alone (the snapshot lists the expirations; 2
  pairs); the strikes of an open expiration from the Arrow route; then a `Change` with a window
  per open expiration with rows in view, the keys of the list rows in view, and `extras` while
  open interest or volume is shown. The bounds of the topic are kept by what is nearest the
  middle of the view. Of the Arrow table the page takes the strikes and the symbols; the values
  of a row come from the topic alone, and only while the row is asked.
- **A window below 1024 by 600** stacks the chain above the right side, and the page scrolls
  (UI-08); the chain keeps a height of its own there.

**Changed or added while building. Decided 2026-12-04 (owner, with the plan of part 2): every one
as built.** The plan listed each with what else it could be.

1. **The root is written in a row of the list** where another expiration has the same date and
   the same settlement (SPX and SPXO on one morning), and in the row of an open expiration. The
   decision of 2026-12-03 has it in the row's details, which is its title.
2. **The widths.** A revealed column is at least 60 px, so a step of the divider is 120 px, not
   the mock-up's 112. The width at which the chain opens is at least 540 px and follows its
   longest price and strike. Beside a right side of 380 px, a window of 1440 px shows all four
   revealed columns for SPX and three for a chain of five-digit strikes with halves; a window of
   1024 px shows none.
3. **Formats.** Gamma has four decimals (with three, SPX shows 0.001 at every strike around the
   money). A count of a
   million or more is written in millions, "1.23M". The revealed columns are a type size
   smaller, 12 px. Prices and Greeks have no grouping.
4. **The row of an open expiration counts as a row of the list in view:** its key is stated in
   `listed`, so its expected move does not hang on where its strikes are scrolled to.
5. **When the page states.** Nothing before the first expiration has scrolled to its money. An
   opened expiration when its strikes have come, after the rest of 200 ms; a closed one at
   once.
6. **The mark of the focus** shows after a click as well as after a key: it is the mark of the
   position.
7. **The empty cells beside the strike** (the quantity marks of part 2) are stops of the arrow
   keys already.
8. **A table whose strikes are older than the chain** (a row of the topic has a strike it lacks)
   is read again, at most every 10 s.
9. **The top bar lists Workbench before Status.**
10. **The test of the Arrow table in the browser** is not "every cell against the rows of the
    topic", as the plan said: the fake broker's values move every second, and the suite's
    TypeScript settings refuse the generated enums. It reads the route's bytes with the Arrow
    library alone (32 columns by kind, 33 entries, 337 rows) and holds the page to those strikes
    from the first to the last. The unit test of the app's reader runs on bytes that the
    library's own writer made.

**The owner's look, 2026-12-04,** on the fake broker, after the part was built (the browser and
the window were not recorded): the app works well as a whole. Seen and found good: the chain
while the divider is dragged, and the double click that puts the divider back. **Asked for, none
of it urgent, none built:**

1. **The dates of the expirations in numbers,** `2026-12-31`. The list has "31 Dec" and "15 Jan
   27" today, as the mock-up.
2. **A snap of the divider at the width the chain opens with,** from both sides, so that this
   width is easy to find again by dragging.
3. **A margin of rows beyond the view, as a setting.** Where the broker has subscriptions to
   spare, the page asks for rows that are not in view yet, so that a scroll shows values at
   once and rows that just left are not forgotten. The owner found the rows forgotten too soon
   on SPX, less so on AAPL with its few strikes. To start with: one more view on each side, or
   to the end of the expiration; on by default for Tastytrade; off where a broker allows few
   subscriptions, which is today's behaviour. How much is to be found by trying. It changes
   item 9 above and adds to SUB-05.
   *Proposed for the plan of part 2. Decided 2026-12-04 (owner, with that plan): each as
   proposed, to be built in part 2 (`[chain] margin_views`, 1 by default):*
   - The setting is the backend's, which knows the broker and its budget, and the page reads
     it. That needs a field on the wire or in a record the page already asks.
   - The page states a wider window: the rows in view and the margin, within the 120 strikes of
     a window. At 27 px a row a view of 900 px has about 28 rows, so three views are 84 rows and
     168 pairs for an expiration (computed), 336 while open interest and volume are shown.
   - The book keeps the values of the rows it asks, so a row inside the margin comes back as
     it was. Today a row is emptied when it leaves the view, because nothing is told of it.
4. **Room for the IV rank** in the bar above the chain, near the last price. The broker states
   an IV rank in its metrics; it is not typed and not on the wire (note B: its units are not
   settled), and the application's own rank comes with R3 (VOL-04).

**What the backend or the wire does not give:**

- **The last trading instant of an expiration** (decided 2026-12-03: the row shows it): no
  field in `ChainExpiration`, and the chain's parser sets none. Not shown.
- **An Arrow fixture written by the backend's builder,** as the other fixtures of
  `proto/fixtures/` are: a small addition to `backend/tools/generate.py`. Until then the app's
  reader is tested as item 10 says.
- **The IV rank** (above).

**Not verified:** nothing live and no real quotes; PRF-08; touch; a hidden page and a lost
connection on this screen (the mark "not current" is built and was not seen); the divider
dragged by a test (the owner dragged it); the browser suite ran green once in full on the
finished tree, not ten times.

**WP-1.5, part 2 (2026-12-04 and 05): streaming values, the clicks, open interest once a day.**
The plan of the part was decided by the owner on 2026-12-04. **The backend and the wire were built
first (2026-12-05), then the screen (the same day; below, "WP-1.5, part 2, the screen half").**
What the screen shows was decided here, before either half. **The part is closed (owner,
2026-12-05), with one thing carried:** the rule of the day of the open interest, which waits for
the live check.

**The two side packages** were looked at first (the owner's brief): neither WP-1.4T nor WP-1.4F
was started, so there was no test of a reference market to keep passing and no finding of the
feed study to read. What this part changes for WP-1.4T is in its package text (plan, section 4).

**Decided 2026-12-04 (owner, by four questions before the plan):**

1. **A stated live check of the feed's open interest,** from the evening of 2026-12-04 to
   2026-12-08, 09:40 New York (below).
2. **Of the owner's four notes of the look at part 1, three are built in this part:** the dates in
   numbers, the snap of the divider at its opening width, the margin of rows as a setting of the
   backend. The IV rank gets no element; its place beside the last price stays free.
3. **The page reads the working ticket from the topics `selection` and `ticket`.** The backend then
   values the ticket although no panel shows its numbers before WP-1.6. The other way, the REST
   record alone, would have shown an edit of another window only at the next click.
4. **The last trading instant of an expiration** is read for every expiration with a window, and
   for each row of the list in view that expires within 7 days: one REST read of one contract,
   kept for the day. The other ways: opened expirations only; every row in view (up to 40 reads).

**Decided 2026-12-04 (owner, with the plan): every proposal of the plan as proposed.** In short;
the plan's numbers are kept:

- *Open interest.* 1: the summary record carries its day. 2: the collection is a module of its
  own with a table in the state file. 3: the sweep, in batches of at most 200 pairs, a contract
  let go on its answer or after 5 s, in the class of the views behind every quote, not held, not
  resting, one sweep at a time. 4: when a view with the columns has a window on an expiration that
  was not collected for the day. 5: `extras` asks the trade of the rows alone; a row has its open
  interest whenever it is known. 6: the expiration says of which day its figures are, and that a
  sweep runs. 7: the fake broker turns its figures with the day, and a test can fix them.
- *The rest of the backend.* 8: `ChainExpiration.stops_trading_at_us`. 9: a row of the list on
  the broker's figure is figured again when the quotes of its five strikes come. 10: a view that
  comes back has its quotes in its snapshot. 11: the margin as `[chain] margin_views`, read by
  the page with the chain's head. 12: the status message carries what judging the rest, the hold,
  the hidden time and the bound needs. 20: an Arrow fixture written by the backend's builder.
- *The screen (built 2026-12-05; where it was built otherwise, the block of the screen half says
  so).* 13: a stale side is muted on the stale tint, a row with both
  sides stale as a whole; the word and the age limit are in the cells' titles and the legend.
  14: the broker's Greeks carry the mark "b" on the delta cell; none is the dash. 15: the view's
  notes in the words of their kind; an expiration with a note has a mark in its row, and the
  texts of the open expirations are lines above the grid and in the information box. 16: the
  last trading instant in the row's details always, in the row on its last day ("until 16:00")
  and after it ("closed"). 17: waiting, refused, hidden and lost each say which. 18: a click on
  a bid sells one and on an ask buys one, on the new leg of that contract; at zero the leg is
  removed; a held leg is not changed from the chain; an empty cell does nothing; the bid cell of
  a sold leg and the ask cell of a bought one are tinted and the quantity cell shows "+1" or
  "−2"; a closed expiration shows the count of its legs; the quantity mark opens the control
  (less, more, remove) as a native pop-up, one component for the ticket of WP-1.6 too; Enter and
  Space do the same; no bound of the page's own. 19: the working ticket is the selection's when
  its underlying is the workbench's symbol, and else the first click makes one and selects it;
  one edit at a time; an older revision (409) is answered by the newest ticket and the same step
  once more, then by a word to the user; two legs of one contract (422) cannot come from a click
  and are shown if they do; a ticket that is gone (404) is made anew.
- *PRF-08.* 21: a kept measurement (`make prf08`), on the fake broker's SPX in the binary wire
  and on the made-up chain with streaming rows, in three engines, a late frame being one longer
  than 1.5 times the engine's own median.

**What the recordings say about the feed's open interest** (2026-12-04; looked at read-only,
counts and times only; none of it is in the repository):

- **The application's recordings** do not answer it: one of them holds summary events, ten
  minutes inside a session, without a change; and the summary record kept no day.
- **The owner's stream dumps of SPXW, seven days (2026-11-16 to 11-24), the API's session
  (measured):**
  - 1,570 to 2,616 contracts were held from 09:25 to 16:15 New York, with 28,000 to 55,000
    summary events a day. **No contract changed its open interest, and none its day id.**
  - **At 09:25 the day id was the day's** on every event of every day.
  - On two days the whole SPXW universe was asked twice (20,408 and 21,634 contracts; 09:25 to
    09:42, and again at 14:2x and at 12:3x). **None had changed.**
  - From one day to the next 7,500 to 10,500 of about 20,000 contracts had another figure.
  - A subscription of a summary was answered at once: the sweep of 17,000 to 20,000 contracts in
    batches of 300 took about two minutes with a pause of 2 s between batches.
- **So the figure stands still in the session, for SPXW, and has turned by 09:25.** Not looked
  at: an option of a stock or an ETF. **When it turns in the night the recordings do not say.**
  A hint only: in the day run of 2026-11-30 the summaries of SPY, SPX and /ES were quiet overnight
  but for bursts at 18:01 to 18:09, at 22:00 and from 05:41 to 06:42 New York (counted).

**The stated live check** (owner's go-ahead 2026-12-04; `backend/tools/interest_check.py`): one
read-only stream session, started 2026-12-04 at 16:11 New York, to run until 2026-12-08, 09:40.
It holds the summary of 20 option contracts (SPY and SPXW, the five strikes nearest the money,
calls and puts, of the expiration of 2026-12-14) and the trade of SPY and SPX as a control: 22
subscriptions, two chain reads. Every 30 minutes the 20 summaries are let go and asked again, so
that a turn which the feed does not push is seen within half an hour. Each summary event is
written with its receipt time, its day and its open interest to `<data_dir>/measurements/`.
**Its result is not in yet.** The first 20 events all stated the day 2026-12-04 and an open
interest (seen).

**The rule of the day, until the check is read** (`OpenInterest._turn`, one function): a kept
value serves from its collection to the next opening of the regular session (the decision of
2026-12-04), and no longer than until a summary states a later day. The second half is new and
costs nothing: whenever the feed turns, the first sweep after it ends the values of the day
before. **Replaced 2026-12-08, after the check was read** (below, "The backend
session, second half"): the summary turns its day hours before its figure.

**How the backend is built:**

- **`Summary.day`** (`s3t.broker.interface`): the feed's day id as a number of days since
  1970-01-01, NaN where the broker states none, 0 being no day. A number, because the columns of
  an event hold numbers, text and instants; `s3t.instants.day_of` gives the date. A recording made
  before reads back without it.
- **`s3t.analysis.interest.OpenInterest`:** what is kept by contract (the stream's name of it)
  with the day it is of, the sweeps, and the rule of the day. Kept in memory and in the table
  `open_interest` (`0004_open_interest.sql`, with the mark of the broker the figure came from, as
  a ticket has). What is no longer the day's is dropped with the next sweep. Without a sweep it
  holds no consumer, no reader and no task.
- **The sweep** asks the summary of the contracts of an expiration that have no value of the day,
  through a consumer `interest` and a reader of its own, which exist while a sweep runs.
- **The chain service** asks for the sweep of each expiration that a view with `extras` has a
  window on, at every change of a view and at every turn of its 5 s timer. It fills
  `open_interest` of every row from the collection, in the topic and in the Arrow route, and
  sends the rows of an expiration again when its sweep ends. `extras` asks `Trade` alone.
- **`ChainExpiration`** has `stops_trading_at_us`, `open_interest_day` and
  `open_interest_sweeping`; **`ChainHead`** has `margin_views`. The Arrow table's metadata has
  the same four entries (37 in all).
- **The last trading instant:** `Instruments.stops_trading` reads one contract of the expiration
  from the middle of its strikes, once a day, and takes the chain's own statement where it has
  one (a futures chain).
- **Finding of WP-1.4D, the list row:** the service keeps the contracts whose quotes an
  expiration on the broker's figure waits for, and figures the expirations again at the flush
  that brings one of them, at most once a second.
- **Finding of WP-1.4D, the view that comes back:** `Feed.regranted()` waits until the demand as
  it stands has been through a grant. The chain's topic waits for it before the snapshot
  (`ChainView.granted`, 1 s at most) and computes what is due, so the snapshot has the quotes
  and their values.
- **The status message** has, under `subscriptions`: `resting` and `rest_s`; of the released
  pairs `aged`, `over_bound`, `for_budget` and `dropped`; the use of each consumer; and `pages`
  (open, hidden, subscriptions ended as hidden, `hidden_s`). The health record has
  `open_interest` (the day, contracts, expirations, sweeps, asked, unanswered, the time of the
  last sweep).
- **Settings:** `[interest] batch = 200`, `wait_s = 5.0`, `retry_s = 600.0`; `[chain]
  margin_views = 1.0`, `stops_within_days = 7`.

**Changed or added while building the backend. Decided 2026-12-05 (owner): every one as built.**
The owner was shown each with what else it could be. Two were named as having a cost, and are
kept as built with it: item 1 (a consumer that registers while a sweep runs stands behind the
sweep for those seconds; a rank in the budget would have closed that) and item 7 (a ticket's own
view does not wait for the grant, so a ticket that comes back within the hold can still have its
legs' quotes in its second message).

1. **The sweep's consumer is registered when a sweep starts and closed when it ends.** The plan
   had a rank in the budget. Registered so, it stands behind the chain's and the surface's
   consumers, which exist before any sweep; a consumer that is registered while a sweep runs (the
   quote list of the Status screen) stands behind the sweep for those seconds.
2. **A batch is let go as a whole,** when its last contract has answered or the wait is over, not
   contract by contract: fewer and larger changes for the same pairs.
3. **The 5 s run from when the batch was sent,** which the feed tells. A batch that is not sent
   within 30 s (the budget, a lost session) is given up and its contracts are asked again with
   the next opening.
4. **A contract that gave no answer is asked again when its expiration is opened 10 minutes later
   or more** (`retry_s`). The plan said "with the next opening"; a scroll is such an opening, and
   a contract without a summary would be asked at every one.
5. **An expiration counts as collected when its sweep has ended,** also where a contract gave no
   answer: its row says the day, and the contract shows no value.
6. **A later day in any summary ends the values of the day before** (above). **Replaced
   2026-12-08** (below, "The backend session, second half", decision 3).
7. **The snapshot waits in the topic, not in the view's `ready`:** the tests of the services read
   a snapshot without letting time pass. A `Change` is as it was.
8. **A read of a last trading instant that fails is asked again** with the next change of the
   view or turn of the timer. Its reads end with the underlying.
9. **`open_interest_sweeping` is a field of its own** beside the day, which stays empty until a
   sweep has ended.
10. **The pages are counted by the connections of the API,** not by the feed: `pages` reaches the
    status message and not the health record.
11. **The fake broker's summary turns with the opening of the session,** as it did before; a
    test sets another time (`ticks.interest_turn`). It also has `fixed_interest`, `fixed_volume`
    and `no_summary`.
12. **The Arrow fixture is a JSON file** like the other fixtures: the bytes as hex, the columns
    and the metadata as they were given to the builder.

**Found while building:**

- **A view now makes a REST read more,** for its last trading instant. A helper of the tests
  that read a chain without letting the virtual clock pass waited for ever behind it at the
  request limiter. The helper was at fault.
- **Tests that changed, each to what was decided:** the demand of `extras` (the trade alone);
  the two of the chain's topic that said "the quotes of a view that comes back are in its second
  message" and "wait 8 s for the row of the list"; the field lists of the wire, the status and
  the settings; the two that named schema version 3.

**Not verified:** nothing of the collection ran on the live broker: not the sweep's time on a
real expiration, not a contract without an answer, not the turn. The open interest of a stock
option was not watched through a session. No page shows any of it yet.

**WP-1.5, part 2, the screen half (2026-12-05): the clicks, the marks, PRF-08.** The second half
of the part above: what a streaming value means on the screen, and everything a click does. Built
in `frontend/` alone, but for the test control of `backend/tools/e2e_backend.py`; the backend, the
wire and `proto/` are as the backend half left them. New modules: `lib/ticket/` (`step`,
`working`), `stores/selection.svelte.ts`, `stores/ticket.svelte.ts`,
`components/QuantityControl.svelte`, `lib/chain/notes.ts`, `lib/divider.ts`. Tests: the unit tests
beside the modules, `frontend/e2e/clicks.spec.ts`, `marks.spec.ts`, more of `a11y.spec.ts`, and
the kept measurement `frontend/e2e/measure/prf08.spec.ts` (`make prf08`). No ticket panel: that is
WP-1.6's.

**Decided 2026-12-05 (owner, with the plan of the half): every proposal as proposed.** The plan
listed each with what else it could be. Two were changed later the same day, as marked.

1. **A click while an edit is under way is queued.** The edits go one at a time, in their order,
   each from the record that the one before it left. A mark follows the record (the answer of a
   route, then the topic), never the click alone.
2. **A held leg shows in the chain and is no control of its own.** Its quantity stands beside the
   strike, muted, and tints nothing. A new leg of the same contract has the mark and the tint, and
   the cell's title names both. The count of a closed expiration counts both.
3. **The word to the user is a line of the chain's area,** with a button that closes it; the next
   edit that succeeds takes it away. It says a 409 after the second try, a 422, a 503 and a call
   without an answer. Nothing is tried again by itself. *Its place changed while building: below
   the grid (item 1 of the changes).*
4. **A ticket that is gone (404) is made anew with the leg of the click alone,** and selected.
5. **The quantity control stays open after less and more.** The grid holds one control, placed at
   the mark that opened it. *Changed by the owner at the look: it stays open at zero too (item 3
   of the changes).*
6. **Small ones.** The margin (`margin_views`) widens the strike windows only, within their 120
   strikes; the rows of the expiration list are stated as they are in view. The dragged divider
   is caught within 12 px each side of the opening width; the keys are not caught. "until 16:00"
   is written with its zone, "until 16:00 ET" (UI-12). The day of the open interest stands in the
   head of an open expiration while the column is shown ("OI of 2026-12-04", "OI being
   collected"), and in the details of the row always.
7. **PRF-08 is measured at two sizes,** at the backend's flush rate: as used (1440 by 900), and
   at the requirement's 400 rows, read as the rows the page holds values for (in view and in the
   margin), in a window of 1440 by 3,840.

**How it is built:**

- **The working ticket** (`lib/ticket/working.ts`, in runes `stores/ticket.svelte.ts`). It is the
  ticket that the topic `selection` names, when its underlying is the workbench's symbol. Its
  record is the newest that was told, by the topic `ticket` or by the answer of a route. The
  page subscribes to `ticket` while it has one, so the backend values it; the whole evaluated
  ticket is kept for the panels of WP-1.6. The workbench makes one store per symbol.
- **An edit** is a function from the legs to the legs (`lib/ticket/step.ts`: a step of +1 or −1
  on the new leg of a contract, zero removes it, a held leg is left alone). The answers: a 409
  reads the newest ticket and makes the same edit once more; a 404 makes the ticket anew; a 422,
  a 503 and no answer are a word to the user.
- **The grid** asks the column of a cell what a click does (`cells.ts`, `actionOf`): a bid sells
  one, an ask buys one, the place of the quantity opens the control. Enter and Space do the same
  (`keys.ts`). A cell that acts has a name for a screen reader: "Sell one 6000 call, bid 12.30".
- **The marks** (`StrikeRow.svelte`, `cells.ts`): a stale side is muted on the stale tint, a row
  whose sides are all stale as a whole; the title of such a cell says "Stale: the quote is older
  than 120 s", with the backend's age. Greeks of the broker carry "b" on the delta. The bid of a
  sold leg and the ask of a bought one are tinted (`--sold`, `--bought`), and the quantity stands
  beside the strike as "+1" or "−2".
- **The notes** (`lib/chain/notes.ts`): a note of the view in the words of its kind with the
  backend's text after them, and the notes of the expirations themselves. An expiration with a
  note has "!" in its row, with the texts in its title.
- **The row of an expiration:** the date in numbers; "until 16:00 ET" on its last day and
  "closed" after its last trading instant, the instant itself in the details; the count of the
  legs of a closed expiration; the day of the open interest as item 6 has it.
- **A chain that is not current says why** in its header: "connection lost", "ended", "paused
  while hidden", "waiting". The values stay, muted.
- **The margin:** `viewOf` (`lib/chain/layout.ts`) takes it; the store reads it from the chain's
  head. The book keeps the values of every row it asks, so a row inside the margin comes back as
  it was.
- **The Status screen** has the pairs that rest and the rest, the released pairs by why they
  went, the pages, and the use per consumer.
- **The test control** of the browser suite's backend fixes an open interest and a volume of a
  contract and silences a summary (`/interest`, `/volume`, `/no-summary`). The made-up chain of
  the suite streams, and has stale sides and rows, the broker's Greeks, notes, last trading
  instants and the day of the open interest (`frontend/e2e/madeup.ts`, `marks`).

**Changed or added while building. Decided 2026-12-05 (owner): every one as built.** Items 1 to 3
at the look; items 4 to 12 after it, from the list with what else each could be. Most of items 4
to 12 the look could not show, because the fake market makes no stale quote, no Greeks of the
broker and no lasting note: they are decided as described, not as seen.

1. **The lines that come and go stand below the grid, not above it** (the plan of 2026-12-04,
   item 15, and item 3 above had them above). They are the notes, the word on the ticket and a
   table that did not come. A note of an open expiration ("no forward yet") stands for the first
   seconds after the backend starts and then goes; above the grid it moved every row by 27 px,
   under the pointer of a person who is about to click a bid. The browser tests found it: a
   click landed on another row. What is said while there is no row to click stays above. *The
   owner, 2026-12-05: below is good.* Else: above, in a strip that is always there.
2. **The quantity control has keys of its own:** Left and Right between its buttons, Home and
   End, plus and minus for a step, Delete to remove, Esc to close. Safari does not reach a
   button with the Tab key unless the person has asked for it. A click on the mark of an open
   control closes it. *The owner, 2026-12-05: the keyboard is good, also in Safari.*
3. **The owner's two changes at the look (2026-12-05), built the same day:** the control stays
   open when its leg reaches zero, and one step more makes the leg on the other side; and the
   empty place beside the strike opens the control at 0, where a step makes the leg. *The owner
   tried both: good.*
4. **Remove closes the control.** At 0 it removes nothing and makes no ticket. Follows from item
   3. Else: it stays open at 0 as after a step.
5. **The place of a held leg opens the control at 0, for a new leg of the contract.** Follows
   from item 3; before it that place did nothing. The held leg is still not changed from the
   chain. Else: that place does nothing.
6. **A dash can be clicked; only a side that is not listed does nothing.** A dash is a listed
   contract without that value. Else: a dash does nothing either.
7. **A stale cell with a leg has a frame in the leg's colour, not a tint,** and the quantity
   marks are in the text colour on the tint, with a border. Muted text on the tint, and the
   profit colour as text in the light theme, are below 4.5:1 (computed by hand).
8. **The IV of a row is muted only with the whole row,** not with its out-of-the-money side
   alone; the strike is never muted, because it is no value.
9. **The information box takes the focus.** With the new instructions it is longer than its
   height and scrolls; a region that scrolls must be reachable by the keys (WCAG 2.1.1).
10. **The notes of expirations that are not open** are behind the "!" of their row and in the
    information box only. The lines of the chain's area take at most four lines of its height.
11. **The words of a chain that is not current:** "connection lost", "ended", "paused while
    hidden", "waiting". The plan of 2026-12-04, item 17, said only that each says which.
12. **The browser tests of the marks and the states are a file of their own,**
    `e2e/marks.spec.ts`, beside `clicks.spec.ts`.

**The owner's look, 2026-12-05,** on the fake broker, in Safari and with several windows, after
the half was built. Found good: the feel of a click, the keyboard, the quantity control, a second
window that follows the ticket, the ticket across symbols, the dates in numbers and "until 16:00
ET", the open interest (it comes all at once, it is kept, "OI being collected" was seen), the
Status screen, the loss of the backend and the return without a login. **Asked for, and built:**
the two changes of item 3. **Said, and nothing changed for it:**

- *The margin of rows* is good for normal roots. For SPX it is better, and some lag is accepted:
  the chain is that large.
- *The snap of the divider* works and feels slightly too subtle. Not to be changed before it is
  tried on other screen sizes (WP-1.9).
- *"paused while hidden"* was not noticed: the values were back at once. *"no forward yet"* was
  not seen: it stands only for the first seconds after the backend starts.

**PRF-08, measured** (`make prf08`; `docs/measurements.md`). At 1440 by 900 no frame was late in
any of the three engines, with 83 rows changed every 0.5 s. At the requirement's size (397 rows
asked, 148 drawn, 1440 by 3,840) Chromium had 2 late frames, both while scrolling, and Firefox
none; WebKit had about one late frame for each update. Two trials say that the cost there is the drawing of 148
rows at once, not the reading of 400. The engines were headless, and the machine was not idle.
**Decided 2026-12-05 (owner): PRF-08 is closed** by this measurement, for the screen as it is
used. The 400 drawn rows in WebKit stay a point to watch, and the measurement is taken again on
an idle machine and in Safari with WP-1.9 (section 4.18).

**Found while building:**

- **The backend takes the selection's ticket away when that ticket is deleted,** so the page
  learns it from the topic, and a 404 on an edit comes only in a race. The browser test puts the
  answer in the route's place.
- **The mark of a first click comes with the answer of the creation;** the selection is set
  after it. Another window follows a moment later.
- **The sweep of one expiration of SPX took about 10 s on the fake broker** (674 contracts, four
  batches; seen in the browser tests, not measured). The figures come when it has ended, and the
  head says "OI being collected" until then.
- **The strike of a stale row was muted by a rule of the row's style.** Seen in the session's
  screenshots, and put right; not seen since.
- **Firefox and WebKit draw 30 frames a second under Playwright here,** headless, as at part 1.
- **The backend of the browser suite cannot be logged into with the owner's password:** every
  start makes a new state file with the suite's own. For the look a configuration with a state
  file of its own was written into the git-ignored `tmp/`; a password set there stays.

**Not verified:** nothing live and no real quotes. Touch. A stale side, the Greeks of the broker,
a lasting note, a held leg, and the answers 409, 422, 404 and 503 were seen in the tests and in
the session's screenshots of the made-up chain, not by the owner. The contrast of the new tints
passed the accessibility check in both themes; whether that check can judge a colour made with
`color-mix` was not looked at. Safari itself was not measured for PRF-08. The rule of the day of
the open interest waits for the live check: carried (plan, section 8).

**WP-1.5R, part 1 (2026-12-05): the backend's fixes from the review of 2026-12-05.** The findings
are in the plan, section 8, "From the review of 2026-12-05". Each fix began with a test that
failed for the reason found; where the tests' own tools hid a fault, the test got what it needed
to show it (below, "Test tools"). The wire, the API and the page are not changed: part 2 does
that, with the fields listed at the end of this block. On the fake broker and on made-up inputs:
nothing live, no real quotes, no page.

**Decided 2026-12-05 (owner), with the plan of the part: the four decisions below, each as
proposed.**

1. **A market-implied number on a closed market: the surface fits again by age.** A fit is read
   with its IV kept and the time of now (`Marginal.at`; "WP-1.4, part 2", item 11), which is
   right for seconds. The surface fitted again only when a quote of its set had changed, so on a
   closed market Friday's fit was read on Sunday with a third of its time: a short put that
   expires on Monday had a POP of 96.9 where its quotes price 85.9 (the review's example). A
   distribution at an expiration hangs on the prices, not on the time that has passed. Now a
   look skips only while the latest fit is younger than `[surface] max_age_s = 300`: the same
   quotes are fitted again with the time of now. Every market-implied number carries the time
   of its fit and the count of the quotes of its smile that the current session had not
   confirmed (`Probability.fit_at`, `not_live`; `smile_at` and `not_live` were carried and read
   by nothing). A number whose fit is older than `max_age_s` and two turns of `refresh_s` (360 s
   by default) keeps its value and is `unreliable`, with the fit's time in its note: the fit
   could not be made again. Not taken: reading an old fit with its total variance kept, which
   would change the reading rule for every reader and leave the fit's time old.
2. **A stock leg is credited with its dividends.** The forward has the dividends taken out, and
   so has every distribution read from the options; the stock leg's P/L was the price alone.
   Now the value of a share at a date is the price and the cash of every dividend of the
   schedule that goes ex after today and up to that date, at face value, no interest
   (`s3t.pricing.payoff.values`). So the payoff's line and figures, the grid from each ex-date
   on and the market-implied numbers agree. Short stock is debited. A note on the ticket names
   each dividend; a projected one makes the market-implied numbers `estimated`. The replica has
   no rule for a stock leg and is not touched. PRC-08 and WB-13 are met as before; the figures
   of a ticket with stock across an ex-date are better by the dividend.
3. **The mark "CVaR below 300 dollars" is taken per unit of the order,** and the exception "it
   is the maximum loss, within 3 dollars" per unit too. `tt` took the limit on orders of one
   contract (all 15 small values) and found the CVaR proportional to the quantity. "WP-1.4,
   part 1", item 12 is changed in this.
4. **The failed property of the margin model: the model is at fault, and it is the source's
   own.** Model and property are `backtester`'s text (commit 0a296d2). The pairing minimises
   the initial requirement; where two pairings cost the same the solver takes either, and the
   maintenance differs between them. Under the IBKR rules any two short calls on the 10 % floor
   tie. Computed 2026-12-05: three short calls (410, 500, 510) against 200 shares at 451.2613,
   IBKR rules: the maintenance per size is 26,211.62, 26,201.62 and 26,198.29 at 1, 2 and 3
   times the position, the initial 54,079.83 each time. Under the tastytrade rules, which the
   application runs, the two do not tie in this example, and nothing in `s3t` reads the
   maintenance. The ported model stays as its source has it. The property asserts the initial
   requirement always and the maintenance where the pairing repeats; the example is pinned
   (`tests/pricing/test_margin.py`). Nothing was changed in `backtester`; the finding is
   written down for it (plan, section 8).

**The rule of the evaluation** (owner's instruction for the part). An error in one model's
numbers does not take the ticket with it. `evaluate` makes each model's numbers inside a guard:
an error gives that model's three main numbers with no value and the reason "the model failed
here (ErrorName)", is counted and logged, and the legs, the totals, the Greeks, the payoff, the
margin and the other model's numbers stand. The same holds for the merge of the simulation's
run and for each model's column of P(below). A value that is not finite never leaves a model:
one function (`s3t.analysis.probability.sound`) turns it into no value and the reason. The test
makes each model raise, and return NaN and infinities, and compares the rest of the evaluation
with the one without the fault.

**The feed tells a consumer of its own pairs** (`Demand.own() -> Own`; proposed in the plan,
built). Three sets of exceptions among the pairs of its demand, at this moment: `cut` (the
budget cuts them, as its `Reduction` says), `resting` (marked and not counting yet), `unsent`
(every other pair that the connection does not hold for certain: stated since the last grant,
not sent yet, in doubt after a notice, refused, of a lost session). A pair in none of them is
granted and held: its value can come. Plain data, no callback, no question per pair, so a
socket can carry it; no flag for "a change waits", because the surface states one demand for
all its underlyings and such a flag would let one page delay another again. `FeedStatus` is
unchanged. SUB-01 names the fact since 2026-12-05 (section 4.3).

**Built on it, in the surface service:**

- **A cut that comes later is seen.** The cut is judged at every look, with no wait between it
  and the taking of the quotes, and a `Reduction` of the consumer wakes the look of every
  underlying: a smile stops being whole within the feed's gathering time. An expiration that
  was cut loses "was whole once" and "has its values": when the cut ends it waits for its
  quotes again, because the market state does not keep the values of a cut pair. The cut was
  also forgotten at every look that found the feed changing; that is gone.
- **A fill that other pages cannot delay.** An expiration counts its quiet looks by itself;
  only its own sending, its own new values and new strikes of its own start the count anew.
  Nothing of `FeedStatus` is read for it. A lost session changes nothing for a set that has its
  values, as before.
- **The rest of a date with the list's row in view.** An expiration that turns from a row into
  a smile rests again where its watch marks it. A row that only got back the pairs it had at
  the last fit starts no fit.
- **A new fit is told to the chain** (`Watch.listen`): the chain takes it in the same turn of
  the loop, and marks every expiration in use whose reason changed, so a ticket is evaluated
  when the fit is back and when a cut takes its smile.
- **The chain gives a smile only of an expiration that was whole in the fit it holds.** Found by
  the design check of the plan and reproduced: between a new fit of the surface and the chain's
  taking of it, the chain paired the permission of the new fit with the slice of the one
  before, which can be a core without wings (seen: a slice with no fitted quote).

**The feed, a notice inside a send.** A notice of the server that arrives while a chunk is being
sent may be about that chunk. The chunk was left out of the count, because the notice had made
the plan anew: a removal's pair stayed "held for certain" and was gone at the server; an
addition's pair, let go before it was sent again, stayed at the server. Now such a chunk's pairs
are in doubt, as those sent a moment before are. A notice about another event type leaves the
chunk counted, and the plan is made once more.

**The open interest, what does not hang on the rule of the day.**

- **A batch that was never sent** (the stream is away, the budget cuts it) leaves its expiration
  not collected: it counts as waiting and is swept again when it is stated 30 s later or more.
  "WP-1.5, part 2", item 5 of the details ("an expiration counts as collected when its sweep has
  ended") holds for a sweep whose batches were sent.
- **A pause before an expiration is swept again:** an expiration whose sweep ended with values
  that are not the day's (its contracts state an earlier day than another summary did) is not
  swept again within `retry_s`. The first sweep after a later day is at once, as decided.
- **Carried, with the rule of the day:** the latest day per underlying. The live check ends on
  2026-12-08, 09:40 New York.

**Details, as built. Decided 2026-12-05 (owner): every one as built,** five of them one by one
(1, 3, 5, 9 and 12), the others together.

1. A ticket with a settled leg and an entered limit has no payoff, and says "the limit covers a
   leg that has settled: nothing is left to count it from". With a settled leg and no limit its
   market-implied numbers are `estimated`, with the note "n settled legs are left out: the
   number is of the legs that are left".
2. The count of a model's failures is kept in the process and logged every hundredth time. It
   is in no status yet: the API is not changed in this part.
3. An ex-dividend date inside the life of a ticket marks the replica's three numbers
   `unreliable` (`tt/FINDINGS.md`: dividends inside the simulation are "unknown"). The
   application's schedule marks; it is no input. **A holiday on a weekday is not marked:** the
   findings state it as an ordinary weekday of the platform, seen on three captures. The
   review's line on it does not hold. *The owner, 2026-12-05:* marked and shown is right for
   now. What an ex-dividend date really does to the numbers is to be backtested, and this part
   of the replica is not settled (below, "The replica is a usable version").
4. With `cvar_start = "mid"` and no mid of the new legs, the CVaR has no value and the reason
   "the ticket has no mid, and the CVaR is counted from the mid"; the P50 has its value. The
   signature of a run takes a missing start as one value, so the simulation is not run again
   every 30 s.
5. The dividends that a stock leg is paid are those of the schedule of the ticket's last
   expiration; the note names those up to the first one, which the payoff has. A dividend that
   goes ex today is not ahead. A ticket of stock alone has no expiration and so no schedule: it
   is paid none. Shares that sum to nothing get no note.
6. `Own` is kept per consumer until a demand, the grant or what the connection holds changes;
   an answer with resting pairs is made anew, because their rest ends by the clock.
7. The reader of the surface's reductions lives with its consumer: no task without a watch.
8. `[surface] max_age_s` is 5 to 86,400 s. The age is that of the data time of the latest fit.
9. An expiration whose batch was never sent says "being collected" until a view states it
   again, also when no view does. Whether the page needs a third state ("not collected: the
   stream was away"), which needs a field, is part 2's to propose.
10. `tools/timings.py demand` prints the part of each wait that came after the fit was back,
    and has `--closed`; `tools/timings.py grant` is new.
11. The test of the independence of a number waits for its own views' pairs to be held, with
    `Demand.own`, in place of a moment in which nothing of the feed is pending.
12. The bound for the mark of an old fit is `max_age_s` and two turns of `refresh_s` (360 s by
    default). The mark is `unreliable`, and the number keeps its value.

**The replica is a usable version, not a settled one** (owner, 2026-12-05). The rules behind
`tt` are still worked on and change as new captures come in; `tt` on this machine is updated
with them, and a new version is ported again, as decided ("WP-1.4, part 1", item 1). So the
marks here say what the present version was not checked on, and are no last word. **To do at
some point (owner, 2026-12-05): backtest how reliable the POP, the P50 and the CVaR really are
over different market conditions,** each model's, the effect of an ex-dividend date inside the
life among them. It is a study on historical data (product definition, 11.2, item 5); until
then "reliable" and "unreliable" are judgements from captures and from the models' assumptions,
not from outcomes.

**Test tools** (what each test needed, and no more): a pool whose task waits on the virtual
clock before it computes (`tests/analysis/conftest.py`, `Slow`); a consumer that states its
demand on a timer of its own, off the quarter second (`restating`); a consumer of a higher
class that takes the room of a small budget; a made-up stream whose send waits where the test
says (`tests/subs/test_feed_own.py`); one knob of the fake stream, `no_quote`, beside
`no_summary`. The later day of the open interest is set by hand in its test: the fake states
one day for every contract.

**Measured 2026-12-05** (`docs/measurements.md`). The wait of a ticket for its first
market-implied POP, on the synthetic market with the real clock and the real pool: with
nothing open 2.98 s before and 1.91 s after on a moving market, 5.12 s before and 1.91 s after
on a closed one; the part after the fit was back 0.93 s and 3.05 s before, 0.006 s after. With
a window open and settled: 0.66 s and 0.79 s before, 0.29 s after. The recorded 0.54 s of
2026-12-04 was taken with the real pool too; what it lacked was the closed market and the part
after the fit. The manager's step for one change of a view: 2.3 ms at 1,240 pairs, 5.2 at
3,240, 9.7 at 6,240, 14.2 at 9,240 (medians), of which the grant alone is a little over half.

**The cost of a change of a view. Decided 2026-12-05 (owner): not built now.** The step grows
by about 1.5 ms for every 1,000 pairs held, and a scroll step costs two of them. With what the
screens ask today (a ticket and a chain: some hundred pairs) it is under 2 ms. It is left until
a recorder or a watchlist sweep adds standing pairs, and decided with that package between two
changes:
the grant only of the consumer that changed, where the whole demand fits the budget; and a plan
made from that consumer's difference. Until then the figure to watch is 5 ms at 3,000 pairs.

**Fields for part 2** (kept ready in the backend; the wire is unchanged in part 1):

- `Probability`: the time of the fit (`fit_at`), and the count of quotes of its smile that were
  not live at that fit (`not_live`).
- `ChainExpiration`: the time of the fit that its figures are of, and the same count
  (`ExpirationPricing.smile_at`, `smile_not_live`).
- The columns of P(below): the same two (`Column.fit_at`, `not_live`).
- The ticket: the dividends credited to its stock, each with its ex-date, its cash and whether
  it is projected (`Evaluation.dividends`); today they are in the notes, in words.
- The status: the count of model failures (`s3t.analysis.ticket.model_failures`).

**Found while building, not done** (plan, section 8): a sweep of the open interest of many
expirations uses the whole change budget; sweeps go on for expirations whose views were closed;
a lasting cut keeps the surface looking every 2 s. **Decided 2026-12-05 (owner) for the first:
the sweeps take at most a share of the change budget, half of it to start with, as a setting.**
Not built yet: it is built with the rule of the day and the latest day per underlying, after
the live check of 2026-12-08, as one change of the sweep.

**Not verified:** nothing live, no real quotes, no page. The fit by age was run on the
synthetic closed market for a minute, not over a weekend. A notice inside a send was shown on a
made-up stream, not on the broker's. Two days of open interest at one moment were set by hand.
The margin example was computed here and not run in `backtester`.

**WP-1.5R, part 2, the wire half (2026-12-05 and 06): one change of the wire.** The second part of
the package mends the workbench screen (plan, section 8, "The workbench screen"). It was cut in
two at the wire: this half is the backend, `proto/` and the generated code, with the tests; the
page half is not built (plan, section 4, WP-1.5R, "Part 2, the wire half, for the page half").
The page works on the new wire as it did before: it reads none of the new fields yet. On the fake
broker: nothing live, no real quotes.

**Decided 2026-12-05 (owner, with the plan of the part): the three decisions, each as proposed.**

1. **The live rule of the chain and the ticket is the quote list's, from the same two facts**
   (UI-05). A value is live when the page's connection is open and the `status` came on it, the
   subscription that brought it is current, and the backend received what it is made of at
   `live_since_us` or later. Every topic states receipt times and the page judges, in one
   place. Not taken: a `live` flag made by the backend, which needs every row sent again at a
   drop and gives two forms of one rule.
   - A side of the chain carried the quote's own time (`quote_us`), which stays old for a quiet
     contract that the feed confirms again. So the wire has the receipt: per side, for the
     price of the underlying, per leg of a ticket.
   - **A derived value is as old as the oldest of what it is made of.** A side whose IV and
     Greeks are the broker's states the older of its quote and its Greeks event. A leg whose
     mid is read from the smile states the time of that fit. A stock leg states the receipt of
     the price.
   - **On the screen, the chain:** while the stream has no session the whole chain is muted and
     its header says "no stream"; after the return a side is muted, as a stale side is, until
     the feed confirms it, with "Not confirmed since the stream came back at HH:MM:SS ET" in
     its title. The IV of a row follows its out-of-the-money side. The price in the bar is
     muted with the chain and by its own receipt. The figures of an expiration's row that come
     from the fit are muted while the fit is older than the session or counted quotes that
     were not live; the row's details name the fit's time.
   - **A ticket with a leg that is not live:** the leg's row is not live, by its own quote; a
     leg without a quote is neither. The totals have one state for the block: not live when
     any leg or the price is not, the values kept and muted, with one line ("1 of 4 legs not
     confirmed since the stream came back at HH:MM:SS ET"). A market-implied number is judged
     by the time of its fit, as its receipt, and `not_live == 0`. A number of the replica goes
     with the totals. The store says all this; the panel of WP-1.6 draws it.
   - **Two consequences, by the rule:** after every return of the stream a market-implied
     number is not live until the next fit, about `refresh_s` (30 s; read in the code, to be
     measured); and a quote of its smile that the feed never confirms again keeps the number
     not live. Proposed, not built (it is the surface's rule): a fit due at the return.
2. **A symbol keeps its working ticket, and the page finds it again.** The working ticket of a
   symbol is the one the selection names when it is of that symbol; else the newest working
   ticket of the symbol (`GET /api/tickets?underlying=`, by `updated_at`). Opening a symbol
   writes no selection; the first edit selects the ticket. So a ticket of a symbol that was
   left is reached again, and the next click adds to it. Starting afresh is the panel's
   (WP-1.6: delete, through the store's queue). Tickets orphaned before stay in the state
   file. Not taken: deleting the ticket when its symbol is left.
3. **The open interest of an expiration has one more state, "not collected, asked again".**
   An expiration that no view asked says nothing, as before. One whose sweep could not be sent
   (the stream away, the budget's cut) said "being collected": it now has a field of its own
   (`open_interest_unsent`), and the page's words for it are "OI not collected, asked again",
   in the head while the column is shown and in the row's details. The rule of `sweeping` is
   part 1's and unchanged. A sweep that no contract answered is not told apart from "no view
   asked".

**The rule of a change** (`channel.proto`, `Change`; API-03; for every topic that takes one).
Until now a `Change` was never answered. The page dropped the rows it no longer asked when it
sent the change; when the backend never took that change up, rows stayed empty until their
next quote.

1. A statement has a number. The `Subscribe` and every `Change` carry one that the client
   chooses, rising within the subscription. Every message names the statement it is made with
   (`ServerMessage.statement`).
2. Only the newest change counts. One that is overtaken is never served and never named.
3. Every change that the backend takes up is answered: the next message of the subscription
   names it, and is sent also when nothing else changed.
4. That message brings, whole, everything that came into the statement since the client was
   last told: at least what the named statement has and the one named before it had not, and
   anything the backend let go of in between.
5. The client changes what it holds when the number comes, not when it sends.
6. A change that cannot be served ends the subscription as `INVALID`, as before.

**Found with it, and mended:** the chain view kept the rows that wait to be sent by their place
among its rows, and a change makes the places anew. A row that was marked before a change was
another row after it, or none. Reproduced: after two changes, three of ten rows were never
sent (`tests/analysis/test_chain_statement.py`). The rows are kept by the key of their
expiration and their strike.

**The fields** (one `make gen`):

| Message | Field | Holds |
|---|---|---|
| `Subscribe`, `Change` | `statement` | the client's number of what it states |
| `ServerMessage` | `statement` | the number of the statement the message is made with |
| `ChainHead` | `spot_received_us` | the receipt of the event that the price is of |
| `ChainHead` | `most_windows`, `most_strikes`, `most_listed` | the bounds of a view, from `[chain]` |
| `ChainExpiration` | `smile_at_us`, `smile_not_live` | the fit that its figures are of; unset without a slice |
| `ChainExpiration` | `open_interest_unsent` | decision 3 |
| `ChainRows` | `iv_source` | whose IV the row's is: the source of its out-of-the-money side |
| `ChainSide` | `received_us` | the receipt of what the side shows |
| `TicketLeg` | `received_us` | the receipt of what the leg shows |
| `Ticket` | `spot_received_us`, `dividend` | the price's receipt; the dividends credited to its stock |
| `Probability` | `fit_at_us`, `not_live` | of a market-implied number; unset for the replica's |
| `Status` | `model_failures` | the count of the process |
| REST `BelowColumn` | `fit_at`, `not_live` | the same two, for the payoff panel |
| REST `Health.tickets` | `model_failures` | the same figure as the status |

The Arrow table has the same columns (`iv_source`, `call_received_us`, `put_received_us`) and
entries (the receipt of the price, the bounds, the fit, the unsent sweep).

**Part 1's list of fields, against what was needed.** Its five fields were right in what they
mean. `ExpirationPricing.smile_at` was on what a ticket is given, not on the chain's list: it
is carried to `ExpirationInfo` from the fit. Not on the list, and added: the receipts, the
source of a row's IV, the bounds, the unsent sweep, the statement's number. No rule and no
number of part 1 was changed.

**Details, as built. Decided 2026-12-06 (owner, with the plan of the page half): each as built;
item 4 with one line more, the count in the Status screen.**

1. The price of the underlying is told again when its event comes again unchanged: the head
   of the chain is sent for a new receipt. On a market that does not move it is otherwise
   confirmed by nothing after a drop. A ticket is evaluated again for it.
2. A client that numbers nothing (statement 0) is not answered where a change changed
   nothing. Every other change is answered as the rule says.
3. A change that is refused leaves the view's statement as it was.
4. The count of model failures is read from the process in both places
   (`s3t.analysis.ticket.model_failures`), so the status and the health route cannot differ.
   A change of it is a change of the status and is sent at once.
5. An estimated leg states the time of its fit also when that fit counted quotes that were
   not live. The count is on the market-implied numbers, not on a leg.

**Test tools.** The fake stream can be held away: `drop(down=5)` accepts no session for 5 s of
its clock, and the session comes back at its next attempt after that (its waits grow), so the
stream is away for at least the time asked. The control of the browser suite's backend has
`POST /drop-stream?down=S` and `/no-quote?symbol=` (the fake's `no_quote` of part 1: the quote
is not sent again, also not after a reconnect). The hand-made messages of the app's unit tests
and the made-up chain of the browser suite carry the new columns.

**Found while building** (plan, section 8): a test of part 1 that read "sweeping" in the moment
the day is set failed one run in three on the unchanged tree at a load average of 16; its wait
is changed, no rule.

**Not verified:** nothing live and no real quotes. The page reads none of the new fields. A
change that is overtaken was forced on a socket of the tests, not from a browser. How long a
market-implied number stays not live after a drop was read in the code and not measured. The
chain's flush with the new columns was not timed: a figure from before the change exists, at a
load average of 15, which is no measurement.

**WP-1.5R, part 2, the page half (2026-12-06): the page follows the wire.** The second half of
the part above. Built in `frontend/`, but for one line of the backend (below, "The lost
snapshot"). No `.proto` file was changed and `make gen` was not run. New modules:
`stores/basis.ts`, `lib/ticket/live.ts`; new tests: `lib/chain/cells.test.ts`,
`lib/ticket/live.test.ts`, `frontend/e2e/change.spec.ts`. On the fake broker and a made-up
chain: nothing live, no real quotes. With it the part is closed.

**Decided 2026-12-06 (owner, with the plan of the half):**

- **The five details as built of the wire half: each as built** (the block above). With item
  4, the count of model failures is shown: one line in the Backend panel of the Status screen,
  marked when it is above 0.
- **The lost snapshot is mended in this half,** from a test that fails first.

**The lost snapshot** (found by the design check of the plan, in the wire half's backend). A
`Change` that came in the moment of a new day or a relisting took the place of the snapshot.
`ChainView.change` resolved the view by the new documents and set the view's version to the
book's; `next` makes a snapshot only when the two differ. The rows then went out by the new
list's indexes without the list. Reproduced: the part after such a change was no snapshot
(`tests/analysis/test_chain_statement.py`,
`test_a_change_does_not_take_the_place_of_the_snapshot_of_a_new_list`). `_resolve` now marks
that a snapshot is due whenever it moves the version. The moment is narrow: a few turns of the
loop, at a day turn or a new strike. Not seen on a running backend.

**How it is built:**

- **The base of the topic stores** (UI-05). `lib/live.ts` has the rule as it was, and
  `reasonOf`: why nothing that a subscription said is live, in the words of a screen ("ended",
  "connection lost", "paused while hidden", "waiting", "no stream"). `stores/topic.svelte.ts`
  has `fresh`, `reason`, `live(receivedUs)`, `rowState(received)`, `liveSinceUs`, the
  statement's number, and a hook per message. The basis of the rule comes through
  `stores/basis.ts`, which the status store provides, so the base does not import it. The
  stores of the chain, the selection, the status and the quote list are this class; the ticket
  store holds one per followed ticket. The Status screen and the chain read the rule from
  their stores.
- **A hidden page is a state of the subscription,** `away` (`lib/connection.ts`), in place of a
  private flag. The chain's word "paused while hidden" comes from it. Before, the chain
  guessed it from `visibilitychange` and could say it where "waiting" was right.
- **The rule of a change on the page** (API-03):
  - `lib/connection.ts`: what a subscription states has a number, from 1, one rising sequence
    for the life of the subscription on the page. It goes out in the `Change`, or in the
    `Subscribe` when the change is a new subscription (not current, hidden, after a
    reconnect). `Handle.change` returns it.
  - `lib/chain/book.ts`: `ask` only records the windows of a number. The rows outside the
    windows of a statement are emptied when a message names it, not when the page states it.
    A message of a statement that was never recorded, or of an older one than the last named,
    cannot be read. A closed expiration is held on, out of sight, until a statement without
    it is named. A table that is read again takes over every value by its strike, and gives
    the rows that came for a strike without a place their place.
  - `stores/chain.svelte.ts`: a table that is read again stays ready, so the grid stays drawn.
- **The bounds and the mend.** `viewOf` takes the bounds from the chain's head
  (`lib/chain/layout.ts`, `boundsOf`); its constants hold only where a head states none. A
  view refused as `INVALID` mends itself once: the underlying alone is subscribed, the open
  tables are read again, and when that snapshot has come the view is stated by its head. A
  second refusal before a message names the new view says "ended", as before.
- **The live state on the screen** (decision 1 of the wire half):
  - While nothing of the chain is live, its header says why and every value is muted.
  - Else a side that was received before the session of the stream began is muted as a stale
    side is, and its title says "Not confirmed since the stream came back at HH:MM:SS ET". A
    row whose every side is stale or not confirmed is muted as a whole. The IV follows the
    side it is taken from (`lib/chain/cells.ts`, `rowMarks`).
  - The price in the bar is muted with the chain and by its own receipt, and its title says
    why.
  - The IV of an expiration's row is muted while its fit is older than the session or counted
    quotes that were not live; the details name the fit's time (`fitState`).
  - An IV of a row that is the broker's carries "b" (`iv_source`). An expiration whose sweep
    was never sent says "OI not collected, asked again".
- **The quantity control** remembers where the grid was scrolled to when it opened, and a
  scroll closes it only when the grid is elsewhere. The scroll that the page made itself to
  bring the clicked row into view no longer closes it.
- **The working ticket** (`lib/ticket/working.ts`, `stores/ticket.svelte.ts`, `lib/api.ts`):
  - *One guard.* The module reaches the routes only through `guarded`. An answer, or an
    error, that comes after the store was closed or told to follow another ticket is dropped
    with a signal. A change of the followed ticket that a job made itself does not count. The
    queue's runner alone takes the signal and says nothing. The test holds each of 13 calls at
    its await, once with the store closed and once with the selection moved.
  - *One queue.* An `Edit` is a function of the body. The limit, the name, the basis, load,
    save, delete and the look for the symbol's ticket go through it.
  - *Decision 2.* Where the selection names no ticket of the symbol, the newest working
    ticket of the symbol is followed (`GET /api/tickets?underlying=`). No selection is written
    for it. After an edit that succeeded the ticket is selected, when the selection told last
    does not name it.
  - *The store* opens no subscription after `close`, and `behind` says that the evaluated
    ticket is of an older revision than the record.
  - `lib/api.ts` has the routes of list, delete, load, save and the saved tickets.
- **What of a ticket is live** (`lib/ticket/live.ts`, pure; the store says it as `legs`,
  `totals`, `numberState`, `reason`): a leg by its receipt; the totals not live when any leg
  or the price is not, with the line "1 of 4 legs not confirmed since the stream came back at
  HH:MM:SS ET"; a market-implied number by the time of its fit and `not_live`; a number of the
  replica with the totals. No screen draws it yet: the panel of WP-1.6 does.
- **Test tools.** The made-up chain of the browser suite (`frontend/e2e/madeup.ts`) names the
  statement in every message and answers every change. It reads `live_since_us` from the real
  backend's `status` and stamps its receipts with it. Its mode `delta` sends only what
  changed, and can skip a change, refuse a statement, state other bounds, list a new strike
  and hold a receipt back. `e2e/app.ts` has `hide`, `dropStream(downS)` and `noQuote`.

**Changed from the plan of the half:**

1. A closed expiration is held on and written, not kept aside: kept aside it would miss what
   is sent meanwhile (the design check).
2. The mend states nothing until its snapshot has come: else it would state the old bounds
   again and end itself (the design check).
3. The control compares the place of the scroll, and remembers no scroll that is to come: an
   event that never comes would stay remembered (the design check).
4. The fit's state mutes the IV of an expiration's row only. The expected move by straddle is
   of the quotes, not of the fit.
5. A table that is older than the chain is read again by a timer too. Before, it waited for
   the next message, which on a market that does not move never comes.
6. `stores/basis.ts` is a plain module with a provider, not a module of runes: what the status
   store gives it is state already.
7. **The stale tint of the light theme is stronger** (the owner's remark at the look,
   2026-12-06: the mark was much more visible in the dark theme). It was the same grey at 10 %
   in both themes: 1.10:1 from the panel in the light one, against 1.15:1 in the dark one, and
   nearly the colour of the in-the-money shade. It is 22 % in the light theme now: 1.23:1 from
   the panel, and muted text has 4.89:1 on it (computed by hand; the accessibility check
   passes). The same tint marks a row of the quote list.

**Details, as built. Decided 2026-12-06 (owner, at the close and after the commit of the half):
every one as built.**

1. While nothing of the chain is live, no side is marked by itself: the header says why.
2. The IV of a row is judged with the side that the page takes as out of the money, by the
   money it shows: the call at the money or above, the put below and where there is no money.
   That is the backend's rule, made again on the page.
3. "paused while hidden" is said only when the backend ended the subscription. A page that
   was hidden for a shorter time says nothing.
4. An edit waits up to 10 s for the selection to be told, and makes no ticket before the
   symbol's own was looked for. A look that fails is a word at the edit; the look that the
   page makes by itself fails without a word.
5. A ticket that was made while its store was closed stays: it is the symbol's working
   ticket, and is found again. One that was made while another ticket of the symbol was
   selected is deleted, and the click is said not to be taken.
6. After a delete the symbol's next newest working ticket is followed. That can be a ticket
   that was orphaned before this part.
7. A selection that fails is a word of its own ("The ticket was changed, but it is not the
   selected one"), and the next edit makes it.
8. An edit of the limit, the name or the basis makes no ticket where there is none. A load
   makes an empty one and loads into it.
9. A reading of a table again that fails keeps the table that is there; it is tried again
   after 10 s.
10. Every subscription carries a statement's number, also of a topic that takes no change.
    The backend ignores it there.
11. A message of the chain that names a statement the page never made cannot be read: the
    subscription ends as failed and is asked again.

**The owner's look, 2026-12-06,** on the fake broker, at two backends (the look configuration,
and one of `tools/e2e_backend.py` with the test control). Found good: a drop of the stream is
recognised; a contract that was silenced, after a drop, keeps its values and its mark; a leg
stays marked when the workbench goes to another root and comes back; a tab that was hidden has
its values again when it is shown; the Status screen counts the hidden page. **Remarked, and
built:** the stale tint in the light theme (item 7 of the changes). **Asked, and nothing
changed for it:** a contract that was silenced shows dashes after its page was hidden and
shown. That is the rule of 2026-11-28 (only the value of a granted pair is served): the pairs
of a hidden page are let go, and a contract that the test tool has silenced answers no new
subscription. On the live feed a pair that was added after its removal got its current value
at once (note B, the day run; not measured again in this part).

**Found while building** (plan, section 8):

- The receipts of the made-up chain were a constant, older than every session of the stream:
  under the live rule nothing of it would have been live.
- Enter on the quantity of a row that was scrolled out of view opens the control at a place
  out of view. Not done.
- The whole chain is muted by the colour of its text alone. In the session's screenshots the
  word in the header was the clear sign, not the grey. Not changed.

**Not verified:** nothing live and no real quotes. Decision 2 is a new rule and has no test
that failed first. The book's unit tests were written with the new book; that the old one
failed is shown by the browser tests, which were run on the old page first. The ticket's live
rule and the jobs load, save and delete are read by no screen yet: they are tested as modules.
The wrappers of the routes of delete, load, save and the saved tickets are typed by the
generated schema and called by no test. The word "ended" after a second refusal, and the
price in the bar in the dark theme, were seen by the tests and not in the session's
screenshots. How long a market-implied number stays not live after a drop is still not
measured. Safari itself and touch were not tried.

**WP-1.4T (2026-12-06): the reference market of the service tests.** Decided as a package on
2026-12-04 (above, "Decided 2026-12-04"). Tests only: nothing under `backend/src` is changed. The
plan of the package, with the market, the list of quantities and the convention each rests on,
was approved by the owner on 2026-12-06, and the four differences it found were decided by the
owner the same day (below). On the fake broker and on made-up numbers: nothing live, no real
quotes.

**What it is.** `backend/tools/reference_market.py` makes a market of made-up numbers, its quotes
and every number the tests expect. It imports the standard library and mpmath (40 digits) and
nothing else; `tests/reference/test_reference_rules.py` holds that, and that the frozen file
`tests/reference/market.json` is this generator's (the SHA-256 of its source). Each formula names
its source in the generator: Black 1976, Merton 1973, Hull's known cash dividends, Stoll 1969,
Gatheral 2004, Breeden and Litzenberger 1978, Rockafellar and Uryasev 2002, Shreve II 7.2, the
money market's yield conventions. Every Greek is mpmath's derivative of its price function, and a
probability is the derivative of a call price in the strike, not the application's closed form.
The generator was written before any of the application's numerics was read.

**The market.** Time of the data: Saturday 2026-11-21, 15:00 UTC, so that an index's last trade
is exactly its given price.

| | Index `RFX` | Stock `RFS` |
|---|---|---|
| Price | 2,487.50, the last trade | 84.39, the mid of 84.37 and 84.41 |
| Carry | a dividend yield of 1.8 %, only in the quotes | 0.55 a share, last ex-date 2026-09-25, `frequency = 5`: ex 2026-12-07 and 2027-02-18, both projected |
| Expirations | `RFXW` 2026-12-11 PM, `RFX` 2027-01-15 AM, `RFXW` 2027-03-31 PM (after the clock change) | 2026-12-18, 2027-01-15, 2027-03-19, PM |
| Strikes | 13 each | 13 each |
| Smile | raw SVI per expiration, at-the-money 17.0, 17.5 and 18.1 %, rho -0.6 | the same, 31.9, 31.2 and 30.1 %, rho -0.3 |
| Quotes | the mid on the smile at full precision, 0.25 either side | the same, 0.02 either side |

The curve: continuous rates of 5.20, 5.05, 4.80, 4.50 and 4.15 % at 1, 30, 91, 182 and 365 days.
Six tickets: a put credit spread of two lots, a call debit spread with an entered limit on the
AM-settled expiration, a put spread whose bought leg has no bid (twice: the ask above and below
the model's value), a covered call across the ex-date, a call calendar, a short put deep in the
money.

**How it reaches the services.** The two underlyings are set into the fake's `UNDERLYINGS` and
its listing is patched for them, in the tests; every quote is one of the fake stream's
`fixed_quotes`; the curve is handed over in the application's `RateCurve` shape in place of the
flat rate that the fake runs on (`tests/reference/conftest.py`).

**What is compared** (79 tests, 30 s): the settlement instant and the time to it; the discount
factor; the forward by parity, and a stock's model forward before any fit; IV, delta, gamma, theta
and vega of all 156 contracts, both sides; the expected move; the fitted smile and its
at-the-money IV; a ticket's prices and their signs, the Greeks of its position, its payoff
figures, the dividends of its stock, its grid on both sides of an ex-date and of a calendar; a
leg without a bid; the flag of an early assignment; POP, expected P/L, CVaR, below and touch; the
probability below a price at an expiration and before it; a number of a fit that could not be
made again, half a day old; the same values in the `chain` and `ticket` messages (binary and
JSON), the Arrow table, and the answers of the grid and the below route; the curve from
FRED-style files of made-up yields (an addition to the package text).

**The tolerances, each with its reason** (the constants are in `tests/reference/conftest.py` and
in the test modules, with the same words):

| What | Tolerance | Reason |
|---|---|---|
| An instant | none | The settlement instants are equal to the microsecond |
| Sums and products of doubles: prices, the discount factor, the expected move, the curve's knots | relative 1e-12 | The reference is 40 digits rounded to a double |
| Dollar figures of a ticket | 1e-9 dollars | The same, on figures of the size of 10,000 dollars |
| A breakeven | 1e-9 in price | The application rounds a breakeven to nine decimals |
| IV of a contract | 1e-12 of the forward over the vega | The inversion's stopping rule (`s3t.pricing.black76.POLISH_TOL`); 5.6e-12 in IV seen at most |
| A Greek of a contract | that IV tolerance times the Greek's slope in the IV, which the generator states, and relative 1e-9 | The pricing core's closed forms against mpmath, as its own tests hold them |
| Reading a frozen value at the application's instant | relative 1e-10 | The parabola through three frozen instants; 2.7e-11 at most on a fourth instant that the generator gives for it |
| The forward | none: a range | After the reference's instant the quotes stand while the discount factor moves, so the strike pairs imply forwards that differ (1e-9 of the forward at 6 s). No weighting is assumed: the application's lies between the lowest and the highest |
| The fitted smile | 1e-8 in IV at every quoted strike | The quotes lie on a smile of the fit's own family; 9.3e-10 measured at most |
| A number of the fitted smile | what an error of the fit of 1e-8 in IV does to it, from the generator's values for 1e-4 (level, tilt, bend); and 1e-6 percentage points or 1e-4 dollars for the reading between four corners | Measured on a middle value: 3.7e-7 points and 1.7e-5 dollars at most |
| A value of the grid | half a cent, and 1e-4 dollars for the reading | The grid is stated in cents (PRC-09); 2.6e-5 measured |
| A calendar's maximum profit and breakevens | 100 F (DF now - DF then) dollars, 4.5e-4 at 36 s; over the slope for a breakeven | The dividends' value that the later leg's forward implies drifts from the schedule's after the reference's instant, for the same reason as the forward |
| A probability at a date that is no expiration | 1e-6 percentage points a second since the reference's instant | The same drift, times the largest density (9.2e-7 a second computed) |
| A value on the wire | the range of the reference over the 36 s it can be of, and relative 1e-9 | A message states the time of its data, not the instant of each value; a contract is computed again every 30 s on a timer of 5 s |

No tolerance stands for a tick: the mids are not on a tick grid and are inverted as they are
stored.

**The tests catch what they are for** (shown 2026-12-06 on the final tree, in a copy of
`backend/src` run with `PYTHONPATH`; the copy is deleted and no error is kept):

| Error | Where | Tests that fail |
|---|---|---|
| An index treated as a stock | `analysis/chain.py`, the index flag of an expiration | 9: the Greeks of the index rows, the Greeks of T1 and T2, the grid of T1, and the same on the wire. The IVs pass, as they must |
| A year of 365.25 days | `pricing/clocks.py` | 48: everything that hangs on the time. The prices and the payoff figures of one expiration pass, as they must |
| A missing multiplier in the size of a position | `analysis/ticket.py`, the totals | 8: the Greeks of every position, in the service and on the wire. Put into the payoff's legs instead: 22, the payoff figures, the grid and the market-implied numbers |
| An AM-settled expiration taken at the close (the session's own choice) | `market/settlement.py` | 12: the time, the discount factor, the forward, the IVs, the Greeks, the smile and the at-the-money IV of `RFX`, and T2, which is on that expiration. Nothing of the stock, and nothing of T1 |

**Differences found, and decided 2026-12-06 (owner).** Four. Each was written down with both
numbers and with what each side assumes, and neither side was changed before the decision.

1. **The at-the-money IV of an expiration that no ticket uses. Decided: as the application has
   it.** Such an expiration has no smile, and its at-the-money IV is the IV of the quoted
   strike nearest the forward in log-moneyness: 16.84 % at 2500 for `RFXW:2026-12-11`, where
   the given smile has 16.99 % at the forward of 2492.06. With a smile in use it is the smile's
   IV at the forward, and the two sides agreed to 1e-8 from the start. The reference states
   both now.
2. **The expected P/L. Decided: as the application has it.** It is the mean, under the smile's
   distribution, of the P/L at the expiration as the payoff has it: the entry is not carried
   forward and the payoff is not discounted. A ticket entered at the smile's own value has the
   interest on its premium, not nothing: -6.36 dollars for T1, -10.23 for T6, 29.06 for the
   covered call T4. The reference had the discounted value of the payoff against the entry
   (0.00, 0.00 and -0.09), the plan's reading, marked there as not settled; it is taken out.
   The note of the number goes on saying "about zero".
3. **The forward of an index at a date before its first expiration. Decided: the reference was
   wrong, and is corrected.** It had the price times the first forward's carry in proportion to
   the time. The application takes the model forward to the date at the curve's rate of that
   date, times the basis of the first expiration in proportion to the time, as the surface
   package says. On a curve that is not flat the two differ: 23.493 % against 23.477 % below
   2450 a third of the way to the expiration. The generator takes the market's own forward now,
   S exp((r(t) - q) t), and the application agrees with it.
4. **The dollars at stake of a short option that is out of the money. Decided: none are
   stated,** as the application has it. The reference had 55.00, the dividend before the
   expiration. The state, low, agreed.

After the decisions the generator was run again: the frozen file changed in these places and
in no other (compared key by key). 79 tests, all pass, none marked.

**Details as built. Decided 2026-12-06 (owner): every one as built.** With detail 6 the two
conventions are written into the requirements (section 4.5). They are the changes from the
approved plan, and what was settled while building:

1. T2 is on the strikes 2500 and 2575 with a limit of -30.00, T3 on 2400 and 2350, T4's call is
   77.5 and T6's put 97.5: the plan's strikes were not all listed, the leg without a bid has to
   lie between quoted strikes, and the two flags have to say something (watch, high).
2. The far expiration of the index has other strikes than the plan's: its forward lay midway
   between two of them.
3. The below route is asked for four dates. Its first column is now, which has no distribution.
4. A value is compared at the application's own instant where that can be read: of a contract,
   from the chain's book (`_books`, as `ChainRig` reads it already); of the chain's clock, from
   the time to the settlement that the chain states. Only on the wire it is a range.
5. A ticket on the stock is read 36 s after it is valued: its contracts are first computed on
   the model forward, before any fit.
6. The time to a dividend (whole days over 365) and the curve's interpolation were stated in
   docstrings only. The reference rests on them, and they agree. They are requirements since
   this decision (section 4.5).
7. The number of an old fit is tested with the clock jumped by 12 hours, as a machine that
   slept, and a pool that raises: the virtual clock cannot be stepped that far.
8. The generator is `backend/tools/reference_market.py` and its output
   `backend/tests/reference/market.json` (370 kB), as the two other frozen references are laid
   out.

**Not covered:** the platform replica; buying power; the broker's Greeks as fallback; the
expected move by the broker's IV; early exercise (the stock's quotes are European prices); a
declared dividend; earnings; futures options; the rounding of a dividend step (a frequency of 5
gives a whole 73 days); a smile that the fit cannot recover; quotes on a tick grid; the
weighting of the parity pairs; the marks `estimated` and `unreliable` beyond the three named in
the tests. **Seen and not checked:** the expected P/L of T1 is marked `estimated` with the note
that 9.2 % of the probability lies beyond the fitted strikes "where the P/L still changes with
the price", but a put spread's P/L is flat there.

**WP-1.6 (2026-12-06 and 07): the ticket and probability panels.** Built in `frontend/` alone: no
`.proto` file, no route and nothing under `backend/` is changed. New modules: `lib/ticket/panel.ts`,
`lib/ticket/numbers.ts`, `lib/place.ts`, `lib/scrollable.ts`; new components under
`components/ticket/` (`TicketPanel`, `LimitControl`, `LoadMenu`, `HeldForm`) and
`components/probabilities/ProbabilitiesPanel.svelte`; new tests `lib/ticket/panel.test.ts`,
`lib/ticket/numbers.test.ts`, `frontend/e2e/ticket.spec.ts` and a measuring spec
(`e2e/measure/notlive.spec.ts`, `make notlive`). On the fake broker: nothing live, no real quotes.

**Decided 2026-12-06 (owner, with the plan):** the plan as proposed, with one question answered:
three texts that the documents give WP-1.6 to show are not made by the backend (the AM-settled
assumption of a market-implied number and the AM-settled `unreliable` mark of a replica number,
decided 2026-12-03; the forward biased low beyond a year for a stock or ETF, 2026-12-04; a number
on quotes that no longer trade, 2026-12-03). **They are carried to the backend session** that also
mends the "estimated" slope fault and the rule of the day of the open interest. The panel shows
whatever notes and assumptions come.

**Decided 2026-12-07 (owner, at two looks on the fake broker), and built the same day:**

1. *A leg at zero.* In the ticket the quantity control stays open at zero, as the chain's does;
   the row stays in its place, grey and in italics, while the control is open, and a step makes
   the leg again there, on either side, with its purchase price. A record holds no leg of no
   quantity (the backend's rule), so the row goes when the control closes. A held leg passes
   zero and can go short. **A leg kept at zero in the record, and a control that leaves a leg out
   of the evaluation, need the backend and the wire: a package of their own** (plan, WP-1.6Z).
2. *Stock's control:* −100, −1, a field for a typed quantity (below zero is short), +1, +100.
   `QuantityControl` has a larger step and a typed quantity for it; the chain's control is as it
   was.
3. *Load, Save, Clear,* in that order. **Clear empties the working ticket** (no legs, the limit
   following the mid, the generated name, the basis of cost) and keeps it, so no older ticket of
   the symbol comes up in its place. Until then the page's way to start afresh was a delete
   (WP-1.5R, decision 6 of the page half); the page no longer deletes a working ticket.
   **Changed 2026-12-20 (owner; "WP-1.8, part 3b, the brainstorm", decision 4): Clear starts a new
   empty ticket, and the old one keeps its legs among the symbol's working tickets. Not built yet.**
4. *Vertical space:* the controls stand above the legs; the legs have four rows and a line beneath
   that says how many there are, or how many are out of view above and below, in the accent
   colour; the boxes of the totals take the height of what they hold. "Good for a first version";
   a session on the use of screen space is wanted later (plan, section 8).
5. *The word to the user* (`said`) stands in the ticket's header on one line, in the colour of an
   error, with a close; a click opens the whole of it. The line below the chain is gone. While a
   word stands, it takes the place of the header's state.
6. *The name* field shows the given name, else the generated one, and typing starts from it: a
   prefix or a suffix is added. Empty, or the generated name typed back, is the generated name.
7. *A held leg's purchase price* is changed from its row (a click on it, at "cost"), in a small
   window.
8. *Prices:* a leg's mid says cr (sold) or db (bought); the ticket's information box states the
   convention: a leg's prices are per share of its contract and never below zero, the sign of the
   quantity gives the side, and the ticket's natural, mid and limit are per share of one unit of
   the new legs, a credit above zero.
9. *A narrow ticket* (below 600 px): the words "Natural", "Limit" and "Shares" and the legs' cr/db
   give way, their titles stay; below 560 px the rows take a smaller type and the breakevens more
   of their row. A limit longer than five characters takes a smaller type in its field.
10. *The probabilities:* a margin on the right; a smaller type in a column below 260 px; the mark
    of a weak model ("!") raised beside the number's name, not after its unit; a number without a
    value shows a dash, with its reason in its title and the information box; "Expected P/L at
    expiry", with its date in its title.
11. *P/L now* stays, with a title that says what it is: the ticket's P/L at today's prices
    against its entries; with held legs how they stand, with new legs alone what an entered limit
    gains or gives up against the mid.
12. *A fit due at the return of the stream:* agreed, as proposed from the measurement below. A
    change of the surface in the backend, for the backend session (plan, section 8).
13. *Separate sessions,* not this package: beta-weighted delta, gamma, theta, vega and risk, shown
    by a click on a box that switches it between the raw and the beta-weighted figure (max loss
    doubling as beta-weighted risk), the formulas to be found there; how the expected P/L is
    shown; a way to combine the two models; the use of screen space.

**How it is built:**

- **The panels draw what the store gives and have no live rule of their own** (UI-05; decision 1
  of 2026-12-05): `reason` in the headers, each leg by its state, the totals by theirs with
  `totalsLine`, each number by `numberState`, and `behind` as "updating" with the figures muted.
  Muted values stand on the stale tint, with the reason in a title.
- **The rows are the record's legs,** each joined to the evaluated leg of the same key (held or
  new, the contract or stock; one of each in a ticket, the backend's rule) for its values: the
  rows follow the chain's marks and the quantity control (the design check of the plan).
- **Every change goes through the store's one queue:** steps, typed quantities, a held position
  and its price, the limit (a step is an edit made from the record's limit when its turn comes,
  so quick clicks are each a cent), the name, the basis, Clear, load and save. The saved list and
  the delete of a saved copy are quiet jobs of the working ticket behind its guard, with their
  answer for the one who asked; a list dropped because another ticket was followed is asked once
  more. The panel's own words (a limit without a side) stand where the edits' words stand
  (`TicketStore.say`).
- **The limit** takes the side typed with it ("cr", "db", a sign), else the side of the mid; with
  no mid, a mid of 0, or the figures behind the record, it says so and sends nothing. A step keeps
  the side of an entered limit and never takes its size below 0.
- **The two models are never mixed:** the switch shows one at a time, market-implied first and by
  default, POP first in each; the block's caption names the model, and each number's title and
  accessible name carry it. The choice is kept in the browser, as the chain's width.
- **Early assignment** stands in the probabilities column under its own heading, apart from the
  switch, with the line that the ticket is valued as if no option could be exercised early
  (PRC-10).
- **Events (WB-08)** are marked on the expiration of a leg ("E", "D") from the chain's list, and
  listed in the ticket's information box with the dividends that the payoff pays the stock.
- **Layout:** the ticket and the probabilities side by side, the probabilities taking the
  ticket's height and scrolling inside it; one container query on the right side stacks them
  below 720 px, and the place of the payoff (WP-1.7) takes the rest of the height. Every area that
  scrolls is a stop of the Tab key while it overflows (`lib/scrollable.ts`, Panel's attachment
  moved out of it).

**Details as built. Decided 2026-12-07 (owner, after the close): six as built, one changed.**

1. Credit and debit, profit and loss, are shown by tinted marks (cr and db on the tint of a bought
   or a sold leg) and coloured box edges, never as coloured text: the semantic colours of the
   viewer miss 4.5:1 as text on the light theme's panel (found by the accessibility check).
   **Decided: as built, and the way for every screen where a side or a profit is shown** (UI-06).
2. Buying power is what the new legs take (`margin.effect`); the requirement of all legs is in its
   title. **As built.**
3. "m" beside the payoff figures when they are values of the pricing model (a later expiration).
   **As built.**
4. Saved copies can be deleted from the Load list; Save read "Saved" until the ticket changed.
   **Changed: Save keeps its word; a green line around it says that the ticket is unchanged since
   it was saved.** The delete in the list stays.
5. The replica's POP and P50 are written as the platform writes them: a whole percent, and
   "> 99.5 %" above. The market-implied ones have one decimal. **As built.**
6. The days to an expiration are in the title of a leg's date. **As built.**
7. The measuring tool has its own configuration and port (4188), apart from `make prf08`. **As
   built.**

**Changed after the close, on the owner's word of 2026-12-07** (tested in the three engines, below):
no Auto button (an emptied name, or the generated one typed back, is the generated name); its
place says "DTE: 41", the days to the first expiration, with its title. The caption of the
probabilities says only the time of what the numbers rest on, "Smile @ 14:04:50 ET" or "IV @
2026-11-20 09:31:01 ET": the switch names the model, and the caption's title says it. "e" (an
estimated input) stands raised beside the number's name, as "!" does. The owner tried the panels
in Safari too: everything worked. **Last, the same day:** a held leg is marked by the dashed line
of its quantity alone; the word "held" beside the date did not fit beside an option's date, and is
gone. The ticket's information box explains the dashed line.

**Found while building:**

- The browser reports a refusal of the backend (422) as an error of its console; a test that
  asks for one leaves it out.
- After a failed attempt the fake's stream waits 15 s before the next: a test that holds the
  stream away for seconds waits about 16 s for its return.
- A Playwright page takes one route of its WebSocket: a test that holds back the ticket topic
  cannot also use the made-up chain.

**Measured** (`docs/measurements.md`): how long a market-implied number is not live after the
stream comes back, on the fake broker: from 0.8 to 28.7 s, median 17.8 s, over 10 drops spread
over the fit's cycle; the wait is the rest of the 30 s cycle.

**Not verified:** nothing live, no real quotes, no touch. Safari itself was tried by the owner,
not by a test. The three texts of the backend are not shown, because the backend does not make them. The panels' cost to the
chain's frames (PRF-08) was not measured; it is measured again with WP-1.9.

**The backend session, first half (2026-12-08): the slope of a flat piece, three texts, a fit due
at the return of the stream.** It belongs to no package and changes the backend alone (plan,
section 10). The open interest's rule of the day is the other half. **The plan was approved by the
owner on 2026-12-08, with every proposal in it as proposed:**

1. **A slope counts when it moves the P/L by more than a cent over the width of the fitted range**
   (`s3t.pricing.implied`, `part`; `CENT`). The width is `high − low`; without a fitted bound above
   it is the price of the bound below; without either there is no outside part. The slope of a flat
   piece is a quotient of two computed P/L values, about 1e-13 dollars a point; the threshold, about
   5e-6 dollars a point for a range of 2,000, lies seven orders of magnitude from it and from the
   smallest real slope of one expiration (a share, a dollar a point). The values are unchanged: only
   the flag reads it. Weighed and not taken: exact slopes from the legs (a new field of the line,
   and a curve of later legs still needs a tolerance); a tolerance of rounding (a real but
   negligible slope would still mark); a cent of the expected value (a new rule of what rests on the
   extrapolation); a cent of the P/L's own change outside, piece by piece (closest to the note's
   words, the same answer on every case thought of, harder to state). It mends the expected P/L
   `estimated` and the CVaR `unreliable` of a defined-risk ticket "where the P/L still changes"
   (plan, section 8, "From WP-1.4T").
2. **The AM-settled assumption of a market-implied number** (decided 2026-12-03), on POP, the
   expected P/L, the CVaR, `below` and the expiration's column, not on `touch`, which is about the
   path: "{key} is AM-settled: it settles to the opening settlement price of {date}, made from the
   opening trades of the index's members, which can differ from the index's first value that
   morning".
3. **The replica's numbers of an AM-settled expiration are `unreliable`** (decided 2026-12-03), POP,
   P50, CVaR and the `below` column, put on in the adapter (`s3t.analysis.replica`; the port is not
   changed): "{key} is AM-settled: the replica counts the time to 16:00 New York on the expiration
   day, and the platform's rule of time was not compared for an AM-settled expiration".
4. **The forward biased low beyond a year** (decided 2026-12-04), an assumption where the options are
   American (`Expiry.american`), the forward is parity's and the expiration lies more than a year
   away (tau > 1): "the forward of {key} is biased low: it comes from put-call parity on American
   quotes, whose puts can be exercised early, and the expiration lies more than a year away (in a
   study of SPY and AMD on 2026-11-30, a few tenths of a point of P(below the forward))". **The
   condition is American exercise and not "stock or ETF":** the bias comes from parity on American
   quotes; today the two pick the same expirations. **The 17 and 70 basis points are not in the
   text:** they were measured on two symbols on one day, and stay in item 8 of "WP-1.4, part 2".
5. **A number on quotes that no longer trade** (decided 2026-12-03), a note on every number of a
   ticket with a value, of both models, and on the expiration's column of either, from the broker's
   last trading instant of an expiration of a leg until it settles: "the options of {key} stopped
   trading at {HH:MM} New York on {date} (the broker's time): this number rests on their last
   quotes". In New York time, said in words. Values and marks stay. It is said in
   `s3t.analysis.ticket`, where the application has both models' numbers; the run of the replica's
   simulation gets it too (`with_run`). The chain reads the instant for the expiration of a ticket's
   leg within `stops_within_days` as for a row of the list in view, and a shown ticket is evaluated
   again at the instant.
6. **A fit due at the return of the stream** (agreed 2026-12-07): the words of the module's header of
   `s3t.analysis.surface`, "When it fits", **with the whole set waited for, rows too,** since the
   chain's figures of a row come from the same fit. Confirmed is two things: the feed holds each
   pair (`Demand.own`), and each value was received in the session; the feed counts a pair as held
   when it was sent, before its value comes. A contract that sends nothing again holds the fit
   `FILL_LOOKS` looks, `FILL_S` apart. **The fits that a return makes due pass a gate of
   `[numerics] workers` less one, at least one** (PRF-05); ordinary fits are not gated.

**Built the same day on those decisions,** each fix from a test that failed for the reason found
(the test of A on a flat piece of 1e-13, T1 of the reference market, a property of vertical
spreads on the application's own payoff line; the four texts in `tests/analysis/test_implied.py`,
`test_replica.py` and `test_ticket_service.py`; the fit at the return in
`tests/analysis/test_surface_return.py`). Each part of C was taken out again in a run of its own:
without C all six tests of the return fail, without the gate the one of PRF-05 (three fits in the
pool at once), without the check of the receipts (detail 1 below) the two of the turn that follows,
in most runs.

**Details as built. Decided 2026-12-08 (owner): every one as built.**

1. **A turn judges a change by the receipts the last fit took** (`s3t.analysis.surface`,
   `_changed`). Found by the test of C: after the fit at the return, the turn that followed fitted
   the same quotes again on a market that does not move. The market's flush that carried the last
   quotes sent again reached the service after the fit had taken them. The rule of "When it fits"
   is not changed: a flush that brings only quotes the fit took does not count.
2. **The quiet looks of the wait count only once the session has confirmed a quote:** a session
   that sends nothing is a stalled one, and a fit of the values before it would make no number live.
3. **The wait lasts one turn of the timer at most;** after it the timer's rule stands.
4. **The judging of a look is a step of `loop_ms_max`** (the status, PRF-05); it was not timed.
5. **`Expiry.stops_trading_at`** is a field of the ticket's expiration (not of the wire), and
   `stopped_trading`, `stopped_of` and `with_run(..., said)` are the functions of
   `s3t.analysis.ticket` that say it.
6. **The test of PRF-05 measures the longest step of a task of the backend in CPU time,** with the
   fake broker's and the test's own steps left out: a turn of the virtual clock wakes many sleepers
   in one turn of the loop, as no real timer does, and the fake sends a minute's worth of quotes
   again in one step of 80 ms (seen). It makes the three underlyings due at once with a large
   change budget, and its pool's fits take 3 s, so that they would overlap without the gate.
7. **A column of P(below) at a date, not an expiration, carries none of the three texts:** the
   decisions name an expiration.

**Measured** (`docs/measurements.md`, 2026-12-08): a market-implied number is not live for 0.77 to
0.78 s after a return of the stream (median 0.78 s, 10 drops; before 0.8 to 28.7 s, median 17.8 s),
on the fake broker, load 1.2 to 1.8.

**Found:**

- **After a return the feed sends the set again at its own pace:** `[subscriptions]
  changes_per_minute` less the reserve, about 133 pairs a second. Three underlyings of 1,730 pairs
  were back after some 13 s on the fake, and each was due when its last pair came. With a day's
  demand of about 2,200 pairs (WP-0.9) that is some 16 s before every number is live again, and
  the surface cannot shorten it. Seen on the fake broker; the live pace was not looked at.
- **The returns of `make notlive` took longer than before** (0.7 to 24.6 s, against 0.15 to
  1.2 s): the client waits between attempts until a session has lasted 30 s, and the sessions are
  shorter now that the number is live within a second. Outside the figure.
- **Without the alarm the note of B3 came at the next turn of the surface** (5 s in the test),
  since every fit tells the ticket. With it, at the instant.

**Not verified:** nothing live, no real quotes. The texts were read in tests, not on a page; the
panel shows what comes, and no page was looked at. The resend's pace was not seen on the live
broker. `make notlive` ran once, on a machine that was not wholly idle.

**Decided 2026-12-08 (owner), after the close: a return of the stream gets more of the change
budget, within sane limits, with a backoff against a connection that flaps.** Not built; with
the second half of the backend session, which changes the same budget (the sweeps of the open
interest at half of it). **Built 2026-12-09** (below, "The backend session, second half", B); its
live check passed the same day: 2,211 pairs in 2.14 s, no rate error.

- **The refill of a new session goes at 1,000 changes a second** (2,200 pairs in about 2.2 s, where
  150 a second took 14.0 and 14.7 s live on 2026-12-01). Ordinary changes stay at 150 a second.
  The cap of 8,000 changes in any 60 s (the published 10,000 less the reserve) holds for both, and
  a "rate is too high" error pauses and halves the rate as before. The 150 a second is `tt`'s
  safety margin; the broker publishes only the minute's limit.
- **The fast rate only after a steady session:** when the session before lasted at least 60 s.
  After a shorter one the refill goes at 150 a second. With the minute's cap and the client's
  reconnect waits (1 s doubling to 30 s), that is the backoff against a connection that flaps.
- **The views' pairs already go first:** the feed sends the highest class first. Nothing to change.
- **A stated live check of the faster rate** comes with the build, when the owner allows it: a
  forced drop with a day's demand, and whether the server answers "rate is too high".

**The backend session, second half (2026-12-08): the open interest's day, and the change budget.**
It belongs to no package and changes the backend alone (plan, section 10). **The plan was approved
by the owner on 2026-12-08, with every proposal in it as proposed** (seven decisions, below). It is
cut at A: A is the open interest, B the change budget, C the live check of the faster rate.

**What the live check found** (note B, the addendum of 2026-12-08; `docs/measurements.md`): the
summary of an option turns its day before its open interest. SPXW states the next trading day from
20:05 New York on the evening before, SPY from 03:00 of the day; both turn their open interest at
06:30, pushed. Between the two, 600 events stated the new day with the figure of the day before,
and none another figure. Nothing turned on Friday evening or on Saturday. So neither the opening of
the session nor "the first summary that states a later day" is the turn: the rule of 2026-12-04 and
2026-12-05 (above, "WP-1.5, part 2", "The rule of the day, until the check is read") would have
ended every value of SPY at 20:05 by a summary of SPXW, and labelled SPXW's figure of the day before
with the next day.

**Decided 2026-12-08 (owner), as proposed:**

1. **The rule of the day.** The figure of a trading day is the feed's from 07:45 New York of that
   day (`[interest] turn`) until 07:45 of the next trading day. A value carries the day of its
   figure: the day its summary states, but never later than the trading day of the last turn before
   it was collected. It is the day's while that is the rule's day now. **Why 07:45:** measured
   06:30; an hour more because a winter measurement cannot tell whether the feed keeps 06:30 New
   York or 11:30 UTC (07:30 New York in summer time); a quarter of an hour more. A turn too early
   would serve a wrong figure all day without a sign; one too late collects again and shows the day
   before for at most 75 minutes. After a measurement in summer time it can move to 07:00.
   **Measured:** the turn of the figure at 06:30, the day before it, by root, the weekend.
   **Assumed:** on a holiday nothing turns, as on the weekend; a half day, the day of expiry, a
   stock, a thin name and a futures option turn as measured; the figure never comes after 07:45; a
   contract without a figure gives no answer. SUB-06's first sentence is reworded (section 4.3). It
   replaces "a value collected before 09:30 New York is collected again at the first opening after
   it" (2026-12-04) and detail 6 of 2026-12-05, "a later day in any summary ends the values of the
   day before".
2. **Between the day's turn and the figure's** a value is the figure of the trading day before, and
   shows that day. Nothing on the page changes at 20:05 or 03:00; at 07:45 the values are no longer
   the day's, an open view's expirations are swept again within 5 s, and the head shows the new day.
3. **The latest day is taken from nothing:** the process-wide latest day goes. The day the values
   must have comes from the rule's clock, one for every underlying; a summary's day only lowers the
   day of its own value (a feed that has not turned). The health record's `open_interest.day` is
   "the day the figures are of now" (it was "the latest day a summary stated"). A latest summary day
   per underlying was weighed and not taken: it would still end SPXW's values at 20:05 for the same
   figure, and label it with the wrong day.
4. **A sweep that no contract answered** is not collected, and says what an unsent sweep says, "OI
   not collected, asked again" (`open_interest_unsent`). It is swept again when a view states it
   `retry_s` (10 minutes) later, not 30 s: an index whose summaries never come (RUT is silent on
   the API) would be swept every 30 s. The comment of the field in `chain.proto` says so; nothing
   else of the wire changes, and the page not at all. A sweep that some contracts answered stays
   collected (detail 5 of 2026-12-05).
5. **The sweeps' share of the change budget:** `[interest] change_share = 0.5`, the share of
   `[subscriptions] change_budget` (8,000) that the sweeps take at most in any 60 s, **as a
   reserve**: they never take more than 4,000 changes in a minute, so a view, or a refill after a
   return, always finds the other half free at once. Within its half a sweep goes at the full rate
   when no view waits, and a waiting view's chunks go before it. A sweep that took more while no
   view waits was weighed and not taken: the window slides, so a view or a refill that came then
   would find the minute used and go at the pace that old changes leave it (about 133 a second).
   Built in the feed and the pacer for any consumer that is given a share.
6. **A "rate is too high" at the fast rate** ends the fast rate for the rest of the refill and
   leaves the ordinary rate halved, 75 a second, as any rate error does (the pause of 5 s, longer
   after more); the fast rate is not used again until 600 s pass without a rate error. 150 a second
   is `tt`'s rate that worked; halving from 1,000 could take three errors and their pauses before it
   is below it. The fast rate is a setting, `[subscriptions] refill_rate = 1000`. The first session
   of the process is no return: its fill goes at 150 a second.
7. **The live check of the faster rate:** `tools/live_day.py` through `tools/day_run.sh --now`, the
   tool's own demand of about 2,200 pairs, one session at a time, one forced drop at +5 minutes
   (the session before it longer than 60 s), 15 minutes in all, in the regular session on an idle
   machine. Read: the refill's own time, the time to the first data, the changes in that minute,
   every rate error. On "rate is too high": the pause, the rest at 75 a second, the error written
   down; not repeated. Only when the owner allows it at that moment; if not, it is carried to
   WP-1.9.

**A, built the same day,** each fix from a test that failed for the reason found:

- **The fake broker's summary turns as measured** (`s3t.broker.fake.ticks`): its day at 20:05 the
  evening before for an index's options and at 03:00 for the others, its open interest at 06:30 of
  a trading day (`day_turn`, `interest_turn`), from the instant itself and not the one held inside
  the session, which could never turn in the night. `fixed_summary_day` fixes the day every
  option's summary states; the control of the browser suite sets it (`POST /summary-day`).
- **The rule** (`s3t.analysis.interest`, `_turn` and `_figure_day`; `[interest] turn`). The tests
  that failed first: a value of SPX collected on Sunday at 20:05 said Monday; a value of SPY
  collected at 07:44 on Monday said Monday, and was not collected again after 07:45; a sweep across
  the turn was not asked again; a sweep that no contract answered counted as collected; a summary
  that stated Thursday on Friday was the day's (`tests/analysis/test_interest.py`); a browser test
  read "OI of 2026-11-23" where the figure was of 2026-11-20 (`frontend/e2e/marks.spec.ts`).
  Two tests whose decisions were replaced went (the value collected before the open; a later day
  ending the values of the day before), and the one that set the latest day by hand states the
  earlier day through the fake now.
- **What the file keeps:** each value with the day of its figure; a file written before reads by
  the same rule. The table is unchanged.
- **The summary of the live check** prints by root, the events between the two turns, and the
  sessions of the stream (`tools/interest_check.py --summary`): what the documents say of the check
  is what it prints.

**B, built 2026-12-09** (`s3t.broker.limits.ChangePacer`, `s3t.subs.local`, `s3t.subs.feed`;
`[subscriptions] refill_rate`, `[interest] change_share`), from tests written first
(`tests/broker/test_limits.py`, `tests/subs/test_feed_refill.py`, `tests/subs/test_feed_share.py`).
On the committed code before it, six of the eight tests of the feed failed for their reason (the
refill at 150, no share); two passed, as they must: a return after a short session goes at 150,
and a connection that flaps keeps to the minute (the pacer's minute spanned the sessions already).

- **The pacer** is told by the feed when a session opens and ends and when its fill is sent; a
  fill after a session of 60 s or more goes at `refill_rate`. A share counts its changes in a
  minute of its own. A rate error ends the fast rate and keeps it off for `recover_after`.
- **The feed** plans the pairs of a share after the other pairs of their class, and lets the next
  chunk go first when a share's chunk has no room. The sweep registers with `change_share`.
- **Found and mended: a chunk that had waited the exact time for its tokens waited 0.01 s more,**
  a hair short of them in floating point: about 148 changes a second for 150, and about 909 for
  1,000 (seen in the pacer's test). A tolerance of a millionth of a token. It moved the timing of
  `tests/analysis/test_surface_service.py::test_a_set_is_not_filled_while_the_feed_still_sends_its_pairs`,
  which read the feed's whole pending at the fill and found 0 by the timing: half a second later
  the pairs that the first fits ask (592 wings) were pending, none of the set's (a probe). It reads
  the set's own pairs now, as its name says.
- **The test of PRF-05 does not see the fast refill:** its session before the drop is shorter than
  60 s. A probe of its scenario after a steady session (not kept; `docs/measurements.md`): the
  longest step of the backend 3.6 ms at 1,000 a second and 5.1 ms at 150, of the fake 44.3 and
  43.0 ms; in the test as it is, 3.2 and 84.5 ms. The fake's step did not grow with the rate.
- **The browser suite's backend** keeps the defaults: its refills go fast after a steady session.
  `make e2e` passed in full with it (273 of 273, 2026-12-09).

**C, 2026-12-09:** `make notlive` after B, a market-implied number not live for 0.762 to 0.773 s
(median 0.768 s; before 0.77 to 0.78 s): no change, as most of its refills follow a short session
(`docs/measurements.md`). **The stated live check of the faster rate, run by the owner the same
day** (09:49 to 10:04 New York, 2,211 pairs, one forced drop after a session of about five
minutes): the refill took 2.14 s, 1,034 a second, everything sent again 3.38 s after the drop; the
server answered no "rate is too high". At 150 a second the same demand took 15.9 and 16.1 s
(2026-11-30). Measured once, for one demand of 2,211 pairs: not near the minute's cap, not two
refills close together. On the fake broker the tool's drop had refilled the same in 2.12 s.

**Found while planning:** the decision on the refill above quotes "150 a second took 14.0 and 14.7 s
live on 2026-12-01"; the measurements have 14.02 and 14.71 s on 2026-11-27 with 2,008 pairs, and
15.9 and 16.1 s on 2026-11-30 with 2,211 (`docs/measurements.md`). **"About 133 pairs a second"
after a return** is put down above to the minute's cap less the reserve; for 1,730 pairs the cap does
not bind, and the pacer's 150 a second does.

**WP-1.6Z (2026-12-09 and 10): legs at zero, and legs left out.** The one package on both sides:
the record and the evaluation (`s3t.analysis.ticket`), the service (`s3t.analysis.tickets`), the REST
record and the wire (`LegRecord.out`, `TicketLeg.out = 28`, one `make gen`), and the page
(`lib/ticket/step.ts`, `live.ts`, `panel.ts`, the store, `QuantityControl`, `TicketPanel`, the chain's
grid and rows). `s3t.pricing.tastytrade_replica`, the reference tool and its frozen market, the chain
service, the demand of the feed, the schema of the state file and the mock-ups are not changed. On
the fake broker: nothing live, no real quotes.

**The rule that holds the package:** a ticket with a leg that does not count gives what the ticket
without that leg gives, in every figure: the name, the units, the prices and totals, the payoff, the
margin, the numbers of both models, the dividends, the assignment flags, the notes, the grid, the
probability below a price, and what the replica's simulation is handed.

**Decided 2026-12-09 (owner, with the plan):**

1. *Two facts, one rule, one look.* The record holds the quantity, where 0 is allowed and has no
   side, and a flag `out`: the leg is left out and keeps its quantity and its side. **A leg counts
   when its quantity is not 0 and it is not left out.** Both are drawn grey and in italics; the
   quantity ("0", "+2") and the pressed control tell them apart. A step changes the quantity and
   never the flag.
2. *The control that leaves a leg out is in the quantity control,* the pop-up, in the ticket and in
   the chain. The rows keep their columns.
3. *Out for good:* the quantity control's remove (and Delete, Backspace), in the ticket and in the
   chain, at any quantity; and Clear. Zero keeps the leg everywhere, also after a click in the chain.
4. *The chain's mark* of such a leg is its quantity in grey italics, with a dotted edge and no tint;
   its bid or ask is not tinted. A click on its bid or ask steps the quantity as on any leg and
   leaves the flag. A closed expiration counts the legs that count.
5. *The row and the feed: everything, as for a leg that counts.* The proposal was the leg's own
   contract alone. The contract and the smile of its expiration stay asked, the row shows all it
   showed, a model's estimate included, and the leg is back at once. The ticket's demand of the feed
   is not changed.
6. *A ticket whose legs all do not count* is evaluated as the empty ticket is ("New ticket", no
   payoff, no number with a value), with its rows. **Save is allowed:** the record has legs. The
   proposal was to refuse it.
7. *Such legs count towards `[ticket] most_legs`:* the bound is of the record.
8. *Save keeps them.* The saved body is the ticket as it stands. The snapshot's list of legs stays
   one entry per leg of the body, in its order; everything else in it is of the legs that count. The
   stored form keeps its version (`v: 1`): one optional key `out`, as `held` is.

**What follows from the decisions** (said in the plan, which the owner approved on 2026-12-09):

- *From 5:* under a subscription budget that cuts, such a leg's pairs compete as a counting leg's
  do, and the chain's note of cut quotes counts them. The rule above is shown where the budget does
  not cut. The chain is not told which contracts count.
- *From 8:* a build before this package misreads a body with such a leg. It counts a left-out leg,
  and a leg at zero breaks its evaluation (a division by the units; read in the code, not run).
  Going back to an older build needs the backup of the state file.
- *From 3:* a buy and a sell in the chain leave a leg at zero. It is one of the 16, holds its pairs,
  and a closed expiration does not say it.
- *From 1:* "+ Stock" on a left-out stock leg steps it and no figure moves; its row says why.

**One place where a leg counts, on each side.**

- **The backend:** `Leg.counts`, and `counted(ticket, context)`: the ticket of the legs that count
  and the market of them alone, their quotes and the expirations they are in. `evaluate`, `grid`,
  `below`, `stopped_of` and `snapshot` begin with it; what follows is the code of before, on the
  reduced pair. So the rule holds by construction, and no reader tests a quantity.
- **The page:** `counts(leg)` in `lib/ticket/step.ts`, for a leg of the record and of the wire.
- The rule is stated once on each side because the chain is marked from the REST record, before
  the evaluation speaks. Both headers say so, and a test on each side pins it.

**Every reader of the legs, and what it does with a leg that does not count.**

| Reader | With such a leg |
|---|---|
| `s3t.analysis.ticket.check` | accepts it; the bound of a quantity, the one leg of a contract and `most_legs` include it |
| `to_json`, `from_json` | stored with `out` where it is set; a body without the key reads as before |
| `_marks` | makes its mark, as for any leg (decision 5) |
| `strategy`, `generated_name`, `units_of`, `_totals`, `_payoff`, `_credited`, `_margin`, `_early_exercise`, `_assignments`, the note "estimated: n legs", both models' numbers, `stopped_of` | never see it: they run on the counted pair |
| `grid` | not in the grid |
| `below` | an expiration that only such legs are in is no expiration of the ticket (422) |
| `snapshot` | an entry in `legs`; the rest, its expirations too, is of the legs that count |
| `s3t.analysis.tickets.save` | kept in the body; the generated name is of the legs that count |
| `._checked` | stock on an index is refused at any quantity |
| `.grid` (bound, cells) | not counted |
| `.below` (the default expiration, the date in use), `._set_alarm` | read the reduced context |
| `._context` (the note of shares on an index) | from the legs that count |
| `._follow`, `._facts`, `._context` (quotes, expirations) | as any leg: not changed (decision 5) |
| `._simulate`, `._with_run` | the marks of the legs that count; `stopped_of` reduces |
| `s3t.api.ticket_rows.ticket_message` | sends `Evaluation.rows`: every leg, with `out` |
| `s3t.api.ticket_routes` | `LegRecord.out`, passed both ways |
| `s3t.analysis.strategy`, `.implied`, `.replica`, `.replica_task`, `.chain`, `s3t.pricing.payoff`, `.margin`, `.tastytrade_replica` | not changed: never handed such a leg (the chain is handed contracts without a quantity) |
| `lib/ticket/step.ts` `step`, `stepLeg`, `setQuantity` | keep it at zero where it stands; `Place` is gone |
| `without`, `removeLeg` | take it away for good |
| `setOut` | sets the flag and nothing else |
| `marksOf` | a mark with its quantity, null where there is no leg, and whether it counts |
| `legCounts` | not counted |
| `lib/ticket/panel.ts` `rowsOf` | a row, joined to its leg of the wire as any |
| `eventsOf`, `firstExpiration`, `legsText`, the list "Valued at" | read the legs that count |
| `lib/ticket/live.ts` `totalsLive`, `totalsLine` | none of the legs that are judged or said |
| `lib/ticket/working.ts` `legOf`, `heldOf` | carry `out` |
| `TicketPanel`, `QuantityControl`, `ChainGrid`, `StrikeRow`, `ExpirationRow`, `LoadMenu`, `ProbabilitiesPanel` | draw what the above say; none tests a quantity for it |

**How it is built.**

- **`Evaluation.legs` is the marks of the legs that count,** so a new reader of the legs gets the
  right ones unasked. **`Evaluation.rows`** (new, without a default) is a mark of every leg of the
  record in its order: for the wire and for the list of a snapshot.
- **The page makes its record again from every message of the topic** (`working.ts`, `told`). So
  the message has every leg, and `legOf` carries `out`: a test on each side holds it. A list of
  the legs that count alone would lose the others at the next edit.
- **The stand-in of WP-1.6 is gone:** `drawn` in `TicketPanel.svelte`, `Place` in `step.ts`. Every
  edit, the new one too (`TicketStore.leaveOut`), goes through the one queue and guard of
  `lib/ticket/working.ts`.
- **The 422 "a quantity is not zero and at most N" is now "a quantity is at most N".** Three backend
  tests and seven browser tests leaned on the old rule and were turned over.

**The tests.** Each change of a rule began with a test that failed for the reason.

- **A property test of six properties** (`tests/analysis/test_ticket_counted.py`; `make properties`
  draws it): a ticket and its market are drawn, with legs that count in two expirations, stock and
  held legs, and among them at any place legs that do not count: at zero, left out or both; of the
  same expirations, of one that has settled, of one that the market does not have; with a quote,
  with none, with one that is no number or is crossed. The evaluation but its `ticket` and `rows`,
  the grid, the probability below a price of both models, `stopped_of`, the snapshot but its `legs`,
  and the replica's inputs, need and signature are those of the ticket without them, to the last
  bit. All six failed before the reduction, each on a figure that took the leg.
- **On the reference market** (`tests/reference/test_reference_counted.py`): T1, T2, T4, T5 and T6,
  each beside a copy with legs that do not count put in (a strike more, a leg of an earlier or a
  later expiration, shares, a held leg), by the service. Both are shown on one chain and one fit
  and evaluated at one instant, and compared without a tolerance: every figure, the replica's
  simulated numbers of T6 with the pool, the grid, the probability below a price asked twice. Once
  on the wire (T4): the message has every leg, and the rest of it is the plain ticket's field by
  field. `tools/reference_market.py` and `market.json` are not touched.
- **With the old rule put back** (every leg counts, by a throw-away plugin) 17 of the new tests
  fail; the one that passes is the test of the demand, which must be the same either way.
- **A state file of before.** A committed SQLite file fails the repository's own guard (GEN-07,
  `tests/test_repo.py`), so the test is not the one the starting prompt asked for. Before any change
  a state file was written by the service of 2026-12-09 on the fake broker, and the rows of its two
  ticket tables are kept as they were stored (`tests/analysis/ticket_rows_2026-12-09.json`: two
  working tickets, a saved copy with its snapshot; synthetic quotes). The test puts them into a new
  state file and reads them through the service: the bodies as they were, every leg counting, the
  stored text the same when written again, the copy loaded, the ticket valued.
- **The service:** the row of such a leg and no figure changed, the demand of the feed, Save and
  Load, the bound of a grid, the expiration and the date of a question below a price, shares on an
  index, the alarm (`tests/analysis/test_ticket_service.py`, seven tests).
- **The page:** `step.test.ts`, `live.test.ts`, `panel.test.ts`, `working.test.ts`. **The browser
  suite:** a leg stepped to zero stays through a closed control and a reload, and is removed for
  good; a leg left out and taken back in, with the chain's mark; a ticket whose legs all do not
  count, saved, cleared and loaded; a held leg at zero and left out; the chain's control. **The
  accessibility tests** (`a11y.spec.ts`) see such rows and marks on both themes, also on the stale
  tint after a drop of the stream, and the controls open and pressed: no violation.

**Details as built. Decided 2026-12-10 (owner): every one as built, but detail 4, which was
changed.** With them the test of a state file of before, which keeps rows and not a file ("The
tests", above): as built.

1. The row of a leg that does not count shows no cr or db: it brings no credit and costs no debit as
   it stands. The plan gave another reason, a tinted mark; the cr and db of a leg's row are muted
   text.
2. Its quantity has an edge in the muted colour: dotted for a new leg, dashed for a held one. The
   chain's held mark keeps its own dashed edge.
3. The names and titles say "not counted" for a leg at zero and "left out" for a leg left out: grey
   and italics say nothing to a screen reader.
4. The line beneath the legs says "2 legs, 1 not counted"; the Load list says the same of a saved
   ticket. As built, the line said the legs out of view in place of it while some were out of
   view. **Changed (owner, 2026-12-10): both at once,** "4 legs, 2 not counted ▲ 1 more above ▼ 1
   more below". Built the same day, from a browser test that failed for it and that also holds
   that the longest line fits its place at 800 by 560.
5. The event marks (WB-08), "DTE", the list "Valued at" of the information box and the "D" of the
   shares read the legs that count. The switch of cost and now stays enabled for any held leg: it
   changes what its row shows.
6. The control's button is a circle with a stroke through it. Pressed, it has an edge and a tint in
   the accent colour. Where the chain's control is open on a contract without a leg, it is off.
7. In the pop-up the quantity of such a leg is in italics, without the tint of a side, in the full
   text colour: the muted one misses 4.5:1 on the dark theme's pop-up (computed, not seen).
8. A step to zero of a leg that is not there makes no leg; leaving out a leg that is not there does
   nothing. The form of a held position with a quantity of 0 makes a held leg at zero.
9. `out` is stated on every leg of the REST record and of the wire, as `held` is; the page states it
   on every leg it builds. Only the stored form leaves it away where it is not set.
10. The snapshot's list of expirations is of the legs that count. Before, it was whatever the
    context held, which in the service was the same thing; one test of the pure function changed.
11. `Mark` of the chain has `fresh` and `held` as null where the ticket has no such leg, and
    `freshCounts`, `heldCounts`, `freshOut`. `TotalsLive.legs` is the count of the legs that count,
    and `totalsLine` takes it from there, not from the panels.
12. `below` asked at an expiration that only such legs are in answers 422, "no expiration of this
    ticket". The grid of a ticket whose legs all do not count answers 503, as an empty ticket's.
13. A stock leg on an index is refused at any quantity: a rule of the record.
14. The reference test wakes the service's own tasks to evaluate two tickets at one instant
    (`at_one_instant`): the service's turns come when the chain speaks, which is not at one instant
    for two tickets. A test's tool only.

**Found, and not repaired** (plan, section 8, "From WP-1.6Z"): the scrolling place of the legs
inside the table fails an accessibility rule once a ticket has more than four legs; any edit asks
the replica's simulation again; `save` can pair a body with the snapshot of the revision before;
a strike of zero is asked of a smile (seen once, as warnings); three texts of the code and the
documents are out of date.

**The runs of the close (2026-12-10):** `make check` twice (2,209 backend tests, 2,154 before; 391
of the app, 379 before), `make properties` twice (40 tests, 34 before), `make e2e` in full (279 of
279 in three engines, 273 before). All passed; the load averages are in the plan, section 8.

**Looked at by the session** (2026-12-10, the fake broker, SPY): Chromium, Firefox and WebKit at
1440 by 900, 1024 by 600 and 800 by 560, the light theme at the largest. A leg that counts, one at
zero, one left out, held shares left out; the control open and pressed in the ticket; the chain's
control on a leg at zero; a ticket in which nothing counts. The three engines agree. The change
of detail 4 was tested in the three engines and not looked at by the session. **The owner closed
the look, and with it the package, on 2026-12-10.**

**The backend fix session (2026-12-10): the CVaR of a line with a flat piece, and a level at a
price of zero.** It belongs to no package and changes the backend alone (plan, section 10): no
change of the wire, the page, the replica or the reference tool. It was proposed by the
coordinating session, because `make properties` failed in every session (plan, section 8, "From
the coordinating session's check after WP-1.6Z"). **The plan was approved by the owner on
2026-12-10, with every proposal in it as proposed:**

1. **The value of the CVaR does not hang on the level that the search finds**
   (`s3t.pricing.implied`, `cvar`). The formula is `q - E[(q - P/L)+] / tail`, which is largest
   at the true level. So the outcomes below the found level may hold more than the tail, and
   what they hold too much is counted out at the level. Until then it was cut off at zero
   (`max(tail - under.prob, 0)`). No rule of levels is needed for the value, and none would
   mend it: with flat pieces made one level and the cut kept, a piece whose ends lie 2e-6 to
   1e-3 dollars apart still gave a wrong mean (6 of 8 cases of the kept test).
2. **The two ends of a piece that lie less than a millionth of a dollar apart are one level, and
   the piece is flat** (`LEVEL = 1e-6`, in `_pieces`, the one place that `part`, `prob_profit`
   and `cvar` go through). It is for the atom and what reads it: the note that the worst
   outcomes are all the same result, and the tail's share outside the fitted strikes.
   - **The slope's measure does not serve** (item 1 of "The backend session, first half"). A
     cent over the width of the fitted range needs the fitted range: a value would hang on
     where the fit saw quotes, and `cvar` without a range has no width. The flag keeps its
     rule; a piece that is flat by this rule has a slope of exactly 0 for it.
   - **A cent between two values is not the measure either.** On one expiration it would merge
     nothing that a listed chain has: two values of the line differ by whole shares times a
     distance of strikes, a cent at the least in theory, 50 cents in practice. On the curve of
     later legs it would merge real, different values: the refined scan steps about 0.03
     points near a turning point (estimated from `SCAN`, `FINE` and `REACH`), and every piece
     flatter than a third of a dollar a point would become a step.
   - **1e-6** lies four orders below the least real distance and six above the rounding seen
     (1.8e-12 at 15,000 dollars, measured on the failing input). A value moves by less than
     that. Its limit: where the P/L is near a hundred billion dollars the rounding passes it
     (seen at 1.5e11); the value stays right by item 1, and the atom is not seen.
3. **`below` at a level of 0 is a value, 0 %** (`s3t.analysis.implied`, `_at_levels`). No price
   lies below zero under any smile. The number reads nothing of the smile and carries no mark of
   it: not `unreliable` on a weak smile, no "beyond the fitted strikes". It says "no price lies
   below zero: this number reads nothing of the smile". It keeps the time of the fit, so that
   the page judges the row as the others.
4. **`touch` at a level of 0 is a reason and no value:** "a price of zero is not reached in this
   model: it has no jump and no default". The model's own answer is 0 %, and that is its blind
   spot and nothing else.
5. **A breakeven at 0 stays a level.** The payoff's rule is not touched (it is `tt`'s rule and
   the comparison with OptionStrat). The page makes a row from the numbers that come: a level
   that is left out gives no row and cannot say why; a number can. Weighed and not taken: leave
   it out where the levels are chosen (`_levels`).
6. **POP is not marked for a breakeven at 0.** The note of a level beyond the fitted strikes is
   said of a breakeven above zero only.

**What was wrong, A** (seen in the failing tests unless said otherwise). The input of the plan:
the case `between`, a bought call at 412, a bought put at 464, a bought call at 309, the entry
0.9664808416212433. Its line is flat from 309 to 412, and the P/L at the two ends is two
neighbouring floats. Such a piece was no atom (`strict` read a slope of exactly 0), so the level
was searched between the two floats, and the search returns the end that lies nearer to the
tail. At the upper end the outcomes below the level held 47.7 % against a tail of 40 %: a mean
of 18,496.32 above a level of 15,499.03. A second input, at the application's own tail of 5 %:
two bought puts at 368, two bought calls at 458, two sold puts at 535, the entry
1714.2387908559567: -57,636.64 on a line whose least value is -35,114.24. The fault is of the
module's first version (`8ccfa09`, 2026-12-01, WP-1.4, part 2). The atom of the first input was 0 at every tail, also where the
value was right.

**What was wrong, B.** The input, which WP-1.6Z saw and did not keep: 100 bought shares and a
sold call at 510, typed at a net price of 0. The P/L at a price of zero is exactly 0 and rises
from there, so the breakeven is 0; every ticket of bought shares and calls at a typed net price
of 0 has one. The smile was asked for the probability below 0 and for its IV there, and took the
logarithm of 0 (five or six warnings of numpy an evaluation on a skewed and on an SSVI smile;
computed). `below`
and `touch` at 0 had no value and said "the model gives no number here"; POP was 100 % and
marked `estimated` for a level beyond the fitted strikes (computed). With numpy's warnings as
errors the evaluation's guard caught the error, and every market-implied number of the ticket
said "the model failed here" (seen in the test, on four smiles).

**The tests** (`tests/pricing/test_implied.py`, `tests/analysis/test_implied.py`):

- The plan's input is pinned with `@example` on `test_the_numbers_keep_their_order`; no
  tolerance of it changed.
- A new property, 600 examples: for the tail of 5 % and two drawn tails, the mean of the worst
  outcomes is not above their level and not below the least value of a line that is bounded
  below. Both inputs above are pinned on it. The values of the drawn line are each moved by one
  to three floats, and the drawn tails end inside the probability of a flat piece.
- A second property in the same test, because the bound cannot see a wrong mean at a level
  inside the line that is a loss (it lies below its level and above the least value): the
  outcomes between two tails have a mean between the two levels.
- **What the property found on the code as it was** (counted by a script that ran the test's
  own body without the pinned inputs; the script is not kept): 44 of 600 tickets in the
  examples that `make check` draws, 3 of them by the bound at 5 %; 37 of 600 and 2 in one draw
  of new examples.
- A nearly flat piece (ends 2e-6 to 1e-3 apart, either end, 60 tails each): the mean lies
  between the two ends. A flat piece whose ends are a float apart: the atom, the share outside
  and the strict part. Two flat pieces a float apart: the value.
- The buy-write for nothing on a flat, a falling, a rising and an SSVI smile, with numpy's
  warnings as errors.

**Found beside it, and not mended** (plan, section 8, "From the backend fix session"): a flat
piece at a P/L of zero in a very large ticket can read as a profit (`PROFIT_TOL` is 1e-9 dollars,
in the payoff and in POP); the note of the same result reads a difference below 1e-9 dollars and
is lost on two flat pieces a float apart in a ticket of millions; the atom of two such pieces is
that of one; `Marginal.prob_below`, `iv` and `density` still take the logarithm of what they are
given, and no caller gives them 0 now.

**The reference market did not move:** its tests passed after each of the two fixes, with their
tolerances as they were. The reference tool is not changed.

**The runs of the close (2026-12-10):** `make check` twice on the final code (2,224 backend
tests, 2,209 before; 391 of the app), `make properties` five times (41 tests, 40 before), `make
e2e` in full (279 of 279 in three engines). All passed; the load averages are in the plan,
section 8. **Not verified:** nothing live, no real quotes; the page was not looked at.

**WP-1.7, part A (2026-12-10): the payoff graph with its lines, band, marks, pointer line and
controls.** Built in `frontend/` alone: no `.proto` file, no route and nothing under `backend/` is
changed. New: `lib/payoff/` (`sizes`, `range`, `scale`, `interpolate`, `asking`, `marks`, `words`,
`draw`, each but `draw` with its unit tests), `stores/payoff.svelte.ts`,
`components/payoff/PayoffPanel.svelte` and `PayoffGraph.svelte`, `e2e/payoff.spec.ts`, a test of
the panel in `e2e/a11y.spec.ts`; `ticketGrid` and `ticketBelow` in `lib/api.ts`, `Working.ask`
with `grid` and `below` in `Calls`, `connection.hidden`, `dayOf` in `lib/format.ts`. Part B (the
table, the maximised panel, PRF-02) is not built. On the fake broker: nothing live, no real quotes.

**Decided 2026-12-10 (owner): the plan of the package, with every proposal in it as proposed**
(D1 to D14, B1, B2, and ten differences from the mock-up; the plan's text is in the plan, section
4, WP-1.7, "Part A built"). The rules, as built:

1. **D1, the renderer: an own canvas** (owner, 2026-12-10, after a trial of both). The canvas
   draws what has no text; every text, the pointer line and the edge marks are DOM above it. The
   trial, on one grid of the fake broker, the pointer moved for 10 s with the data swapped every
   second, load 1.6 to 1.9: no difference in frames (WebKit 0 late of 301 for both, Firefox 0,
   Chromium 1 of 600 each); ECharts 6.1.0 needed workarounds (its edge marks as `markPoint`
   labels without a symbol did not show; its breakeven labels turned vertical; its pointer put a
   dot on every line; the keys need a pointer dispatched at a computed pixel) and adds 496 kB
   (168 kB gzip) to a script of 374 kB (`docs/measurements.md`). ECharts is not installed.
2. **D2, the lines:** at expiry thin and solid with the profit and loss tinted under it, without
   the shift ("At the first expiry, DATE" with later legs, "(model values)" when the payoff is not
   exact); the selected date with the shift, thick, on top; now dashed, without the shift. Told
   apart by width and dash; the legend draws each stroke beside its name.
3. **D3, the range:** auto by default, from the strikes that count, the breakevens above zero
   and the money ± 2 expected moves of the first expiry, a tenth wider on each side, rounded up
   to a step of the ladder on each side; a moved control sets ±1, 2, 3, 4, 5, 6, 8, 10, 12, 15,
   20, 25, 30, 40, 50, 60, 75 or 90 %; the centre is the price when it was set, moved when the
   price leaves a quarter of the half-width; never zero; Reset takes it back to auto.
4. **D4, the date:** a slider over the grid's 61 instants, now to the first expiry; no
   interpolation in time; `below`'s column is the one of the same index, seconds apart. **Changed
   2026-12-16** (WP-1.7R, part 3a): 61, or `[ticket] grid_dates` where that is less.
5. **D5, the shift:** −30 to +30 points; per expiration in a pop-up, each "as all" until moved.
6. **D6, the grid** (**changed 2026-12-16**, WP-1.7R, part 3a: the strikes are among the prices of the
   answer, and the ladder makes round prices alone): the prices step by the least step of a ladder
   that
   divides every strike that counts, so the line at expiry of one expiration is exact between two
   prices; 61 dates and at
   most min(400, 120,000 / (legs × 61)) prices; `below` with the same range, prices and dates,
   `expiration` the payoff's horizon and `shown` always sent; the replica at the expiration alone.
7. **D9, when asked:** a control at once, behind what is in flight; a new revision once its
   evaluation has come with a payoff; the grids again at most every 5 s while the evaluation
   moves, `below` every 10 s, a date without values every second up to 20 tries (10 since 2026-12-16,
   WP-1.7R, part 3a); nothing while the page is hidden or before its ticket's topic speaks again;
   nothing known to be refused.
   Interpolated in price only.
8. **D10 to D12:** the panel's words in its header's chip; the readout a strip of two lines of a
   fixed height; the plot a slider for the keys; the edge marks read from the grid's line and the
   legs, the number at zero the payoff's `at_zero`. **Changed by WP-1.7S** (decided 2026-12-11,
   built 2026-12-11 and 12): the chip is a badge over the plot's top left corner (S2); the legend
   line and the readout strip are replaced by the pointer window beside the graph (S4: a pop-up
   in the top layer, `components/payoff/PointerWindow.svelte`, with the readout's JSON in
   `data-values`); the plot stays the keys' slider and keeps the readout's two lines as its value
   text (implementation plan, section 8, "From WP-1.7S, S4 and S5").
9. **D13:** each question a quiet job of the working ticket's one queue (`Working.ask`), dropped
   when the store moved on or the record's id or revision changed.
10. **B1:** the grid's bounds are the backend's defaults, kept as constants in `lib/payoff/sizes.ts`
    (not on the wire). **B2:** the right edge of a bounded line has no number. **Changed by
    WP-1.7R, part 2** (decided 2026-12-14): the bounds are on the ticket's topic
    (`Ticket.grid_bounds`), and a grid asked with `strikes` has its strikes among its prices, so
    the ladder of D6 no longer has to divide them. The page uses both from part 3 on.

**Changed while building** (each from a fault seen, each held by a test):

1. **A payoff does not promise a grid.** Right after a click the evaluation had a payoff from the
   mids while a leg had no IV yet, and the grid was refused: "no IV for the 5800 put of
   SPXW:2026-12-31" (503, in the browser suite, six tests in two engines). The panel asks only
   when every option leg that counts and has not settled has its IV and the underlying a price
   (`priced`, `lib/payoff/asking.ts`).
2. **The summary of the graph for a screen reader made the page scroll:** an element placed
   absolutely against the page, far down the right side's own scrolling area (four layout tests
   of the chain, in two engines). The graph is the place it is set against now.
3. **The interpolation test asks its fresh answer beside the page's own,** at the same moment:
   asked a moment later it differed by the fake market's move, $1.81 and $6.01 on the line of
   now and 0.27 to 0.32 points of the probability below.

**Details as built, not decided:** the legend names the date's line "Selected date, IV …" (the
date stands in the control's label); the method of the expected move in its title; legs on one
strike share one mark ("6000 −1C +1C"); the controls wrap into two or three rows by the width;
the payoff's area at least 300 px high, 380 px where the areas stack; the date's first values may
take 45 s in the browser tests (once more than 20 s with three engines at a load of 3.4).
**Decided 2026-12-11 (owner, with the plan of WP-1.7S S1 and S2):** three of them stay as built:
the method of the expected move in its title (since S2 the title of "EM ±…" in the payoff's second
row), legs on one strike sharing one mark, the 45 s. The other three were overtaken by the
decisions of the session on vertical space (product definition 6.3, "Decided 2026-12-11").

**Verified:** `make check` passed (2,224 backend tests, 484 of the app); the payoff's browser tests
36 of 36 in three engines; `make e2e` 320 of 321 before the last change of the interpolation test,
which then passed alone in three engines; looked at by the session in the three engines at
1440 by 900, 1024 by 600 and 800 by 560, both themes. **Not verified:** the owner's look; nothing
live, no real quotes, no touch, Safari itself; `make properties` was not run (nothing of the
backend changed); PRF-02 is not measured.

**Seen at the split (the owner, 2026-12-10): vertical space is the main challenge,** and likely a
change of every screen: for a session of its own, a brainstorm first, before part B (plan, section
10).

**WP-1.7, part B (2026-12-13): the table, the maximised panel, PRF-02.** Built in `frontend/` alone,
after WP-1.7S: no `.proto` file, no route and nothing under `backend/` is changed. New:
`lib/payoff/table.ts` with its unit tests, `components/payoff/PayoffTable.svelte` and
`PayoffStrip.svelte`, `e2e/measure/prf02.spec.ts`, `playwright.prf02.config.ts` and `make prf02`.
`Icon.svelte` moved from `components/ticket/` to `components/` with four more icons. Changed:
`PayoffPanel.svelte`, `PayoffGraph.svelte` (`data-drawn-at`, `data-answered`),
`PointerWindow.svelte` and `lib/payoff/window.ts` (the place inside the plot, forced),
`lib/payoff/words.ts` (`dateShort`, `graphSummary`), `stores/payoff.svelte.ts` (`answered`),
`screens/Workbench.svelte`, and the tests' `e2e/app.ts`. On the fake broker: nothing live, no real
quotes.

**Decided 2026-12-13 (owner): the plan of part B, its proposals P1 to P8 as proposed** (the plan
approved; P7's rows changed while building, below). The decisions of 2026-12-11 hold where D7 and D8
said "in the header": the panel has no header. The rules, as built:

1. **The table (D7, P7).** The Table view lists the line of the selected date (`store.dated`: the
   grid with the shift while a shift is asked) by price and date, in whole dollars with "−". Rows
   are prices of the answer, high to low, at most 25 in the panel and 50 maximised. Columns are the
   price (sticky on the left), Move %, now, five dates between, the expiry, and the selected date as
   an eighth with an accent edge where it is none of them (the dates by the width since the owner's
   look, below). Five tints of profit and loss by the size
   against the largest in the table, the strongest the quantity mark's (`--bought`, `--sold`); the
   text is `--fg`. The row nearest the price of the answer has an edge and a heavier weight. Muted
   (an older answer, or not live) the cells lose their tints for `--stale-row` and the text is
   `--muted`. A native `<table>` with a sticky head in a `div role="region"` with `scrollable`: the
   scroll is around the table (the fault of WP-1.6Z). Rows are keyed by price and columns by the
   date's index, so Svelte writes only the cells whose text or tint changed (a browser test counts
   the writes). The view not shown is not mounted.
2. **Its legend line (UI-11):** the panel's state first while it has words, then profit, loss,
   the row nearest the price, the selected date, the shift ("IV unchanged", "IV +3 pts", "…, per
   expiration too"), "dollars, whole ticket"; one line, cut, the whole in its title. The graph's
   summary for a screen reader ends by naming the Table view.
3. **Graph | Table and maximise (P1, P4)** stand in the date's row as icon buttons with
   `aria-pressed`, their words their names and titles. Below 560 px of the panel Reset is "↺" and
   the date's value drops the year and the zone, its whole text in its title and the slider's value
   text. The choice of the view is kept in the browser (`s3t.workbench.payoff-view`).
4. **Maximised (D8, P3, P5):** `payoff=max` in the address. The chain and the divider are hidden in
   place (`visibility: hidden`, out of the flow at their size, the chain `inert`), so the chain keeps
   its scroll, the view it stated and its subscriptions; the top of the right side is hidden. The
   payoff fills the area at every size and the page does not scroll, also where the areas stack.
   The strip above it is `TicketFigures` with `ModelSwitch` (the workbench's `model`). The pointer
   window stands inside the plot, away from the pointer. The payoff is open whatever the person
   collapsed and has no chevron; the kept choice holds again after.
5. **Esc leaves the maximised panel** when the key was not taken (`defaultPrevented`) and no
   pop-up was open when it came down: the pointer, then the pinned window, then a pop-up take it
   first. The focus goes back to the maximise button.
6. **The ticket's word to the user while maximised (P2):** the payoff's badge says `ticket.said`
   first, as an alert, its close the ticket's (`ticket.hush()`), as the tabs of S5 had it.
7. **Part A's races (P6), mended in the tests:** the page already drops a refusal of an older
   revision once the topic tells the new one, and asks again; the browser writes the refusal to its
   console all the same (Chromium and WebKit; Firefox writes nothing). The tests' `errors` leave out
   only a 404, 422 or 503 of the panel's own `grid` or `below`, by the message's location, within
   3 s of an edit made through `Api`; the test of a leg left out checks that no refusal stays said.
8. **PRF-02 (D14, P8):** from the input event's `timeStamp` to the frame that draws the change, in
   the page's clock: the date, the shift, the range, the model, a leg step on the graph at 1440 by
   900; the date, the shift and the range on the Table view maximised. Measured on 2026-12-13
   (`docs/measurements.md`): every step within 96 ms in the three engines on the loopback address.

**Changed while building** (each from a fault seen):

1. **The hidden chain took its full height:** out of the flow with only `top: 0` it was as high as
   its content, so it lost its scroll and stated a larger view to the backend. It has `bottom: 0`;
   a test holds the scroll.
2. **The rows of P7:** the plan's multiples of the grid's step (1, 2, 4, 5, 10, 20, …) gave 15 rows
   for a range of 700 points (25 points gave 29). The rows step by a round number that is a multiple
   of the grid's step, 1, 1.25, 1.5, 2, 2.5, 3, 4, 5, 6, 7.5 or 8 times a power of ten, the least
   that keeps them within their most: 19 to 25 rows in the panel. Prices can then be multiples of
   30 or 12.5. **As built, not decided.**

**Changed at the owner's look (2026-12-13), and built the same day** (product definition 6.3,
"Decided by the owner at the look of WP-1.7 part B"):

1. **The date columns follow the table's width** (in place of the seven of D7): as many as fit
   beside the price and the move, by the longest figure of the answer at the rows over every date
   (`columnCount`, `longestCell`), evenly spaced from now to the expiry, at least three, at most
   every date of the grid; one place is kept for the selected date. The table does not scroll
   sideways at the three sizes.
2. **The price and the move take only their width** (`width: 1%` in the table's own layout).
3. **A price is written with the decimals it needs** (`priceDecimals`): none where every row is
   whole, else two or more, three on an eighth (the rows of a cheap underlying step by 0.125 or
   0.075; two decimals rounded them). Tested on grids of 15, 25 and 50.
4. **Maximised, the pointer window stands on the left of the plot** whatever the pointer does
   (`placeWindow`'s `inside` is the side now); pinned, a button in its head moves it to the other
   side, kept as `s3t.workbench.window-side`. Esc on that button unpins the window, as on its close.
5. **The range and the shift grow with the room:** their sliders flex between 96 and 360 px beside
   the levels (measured 104 to 314 px at the three sizes). Their steps are unchanged.
6. **No column moves as the date changes:** the selected date is one of the evenly spaced dates, or
   takes the place of the nearer of the two between which it lies that is neither now nor the
   expiry (`columnsOf`); columns are keyed by their place, so the count and the places stay, in
   the order of the dates. Until then it was added among them and shifted the columns after it; a
   place of its own first after the move was tried and not wanted (the owner). The table is laid
   out by its heads' widths (`table-layout: fixed`, the price and the move set to their figures'
   widths), so no figure moves a column; a browser test holds the places of the heads while the
   date steps. With no place kept for the selected date, one more date fits (12 at 1440 by 900).

**Details as built, not decided:** the switch of the models 240 px at the strip's right, level with
the money row; the strip's name for a screen reader with the ticket's name; rows of 20 px and a
head of two lines (the day, the time in small type; "Now", "Expiry"); the muted table without its
tints; the information box's two paragraphs on the table and maximising; the maximise button's
title says Esc; the hidden chain keeps streaming its rows (PRF-02 measured with it); the first
probability of a new date waits up to about 39 s where the backend fills its column after the
page's 20 tries (D9; the backend's side not looked into).

**Verified (2026-12-13):** `make check` twice (2,225 backend tests, 519 of the app), `make
properties` twice (41), `make e2e` in full, 399 of 399 in the three engines; `make prf02` on an idle
machine (`docs/measurements.md`); looked at by the session in the three engines at 1440 by 900, 1024
by 600 and 800 by 560, light and dark. After the owner's look: the changed tests in the three
engines; `make e2e` in full 396 of 399 at a load of 5 to 16 (two timeouts of the load, one test
mended; plan, section 8, "From WP-1.7, part B"); on the final tree, the machine quiet, `make e2e`
in full 399 of 399 and `make check` (528 tests of the app). **Not verified:** nothing live, no real quotes, no
touch, Safari itself; a LAN; a screen reader beyond the tests' accessibility checks; the changes of
the owner's look, by the owner; PRF-02's Table view maximised with its new count of columns.

**WP-1.7R, part 1a (2026-12-14): the backend's numbers.** Built in `backend/` alone: no change of
the wire, the page, the replica or the reference tool, and nothing of the surface, the open
interest or the feed. The findings are in the plan, section 8, "From the review of 2026-12-14";
what was built and seen is in section 8, "From WP-1.7R, part 1a". **The plan was approved by the
owner on 2026-12-14, with its five proposals as proposed.** Each fix began with a test that failed
for the reason found, but where the plan's section 8 says otherwise. **The ten details as built
were decided by the owner the same day, after the part was committed: every one as built, but the
oracle's property, which had a gap and was mended on the owner's word** (item 1, "Against the
source"; plan, section 8, "From WP-1.7R, part 1a").

1. **The margin is paired by the legs' quantities, and by nothing else** (`s3t.pricing.margin`,
   `_transport`; PRC-11, PRC-03). Not off the event loop and without a lower bound of a quantity:
   the reason for both is gone. The method is the source's (the Hungarian method's shortest
   augmenting path, the rows in the same order, the lowest column on a tie), with one row for each
   short series and one column for each long series, one for all stock units and one for "stay
   naked", each with its units. The cross-right rules and the stock units run on counts in the
   order that the source's unit lists had. The rules, their order and every formula are the
   source's; the module's header says what was changed and why.
   - **Against the source.** The source's pairing is kept, unchanged, as the oracle of a property
     test (`tests/pricing/_margin_oracle.py`). The cost of each right's pairing is always the
     source's. Where the two solvers pair both rights alike and that pairing leaves no order open,
     every piece and both requirements are the source's. **The source's result hangs on its solver
     in two places, and there the result can differ, in either direction:**
     - two pairings of a right cost the same: the source takes one by the order of its unit rows,
       and not the same one at every size; the pairing by quantities takes one by the order of
       the series, the same at every size;
     - the pairing is the same, with units of one short series against two long series of one
       strike in two settlements: those verticals are equal in the order of the cross-right
       rules. The source takes them in the order in which its unit rows met their columns; the
       pairing by quantities takes the earlier settlement first. A jade lizard takes the first
       and prices the mark of its long.

     Computed on 499,918 drawn positions of up to eight legs with strikes on a coarse ladder,
     where ties are common: 499,249 paired alike without an open order, and none of them differed
     in a piece or a requirement; 51 of the first kind, 6 of them with another initial
     requirement; 5 of the second kind with other pieces. Three such positions are pinned with
     what each pairing gives.
   - **The property as first built had a gap** (found while the proposals were put to the owner,
     2026-12-14): it took any other pieces for a tie and compared nothing more, so a fault of the
     rules after the pairing that kept the cost would have passed. It compares the two solvers'
     pairings themselves now. The second kind above was found by it; until then the header said
     that only a tie between two pairings could differ.
   - **So the requirement is a function of the position and scales with its size.** The source's
     stock property, which asserts that for both figures, holds again in the source's form; the
     tie of 2026-12-05 (`TIED`) is settled the same way at every size, and its test says so. That
     test was ours, not the source's. The source's own tests pass unchanged.
   - **For the source** (`backtester` is not changed from here): its solver's time at large unit
     counts, that its requirement hangs on the solver's choice between tied pairings, and on the
     order of its unit rows where the cross-right rules hold verticals equal. **Decided 2026-12-14
     (owner): what the source gets is a session of its own in `backtester`.** What that session
     needs is in `docs/notes/margin_pairing_for_backtester.md`: the three findings with how each
     is known, what there is to take, the pinned positions, and what to check there first.
     Proposed in the note, not decided: the solver is taken back, so that the source and the port
     are one code again.
   - Measured, an evaluation of an iron condor (`docs/measurements.md`): 203 ms at 100 units and
     270 s at 1,000 before; 2.3 ms at 1, 100 and 1,000 after.
2. **A profit is a P/L above the line's own threshold** (`s3t.pricing.payoff`, `Line.zero`,
   `PROFIT_REL`, `in_profit`): 1e-12 of the gross dollars of the line's terms, which are the
   limit's dollars and each leg's size times its entry and its largest value at the line's points.
   The scan, the figures, the breakevens and POP read the one threshold. `PROFIT_TOL` (1e-9
   dollars) stays as the threshold of a line that names none, one written by hand in a test.
   - Counted on 288,000 lines of typed net prices (a put butterfly at 0, a put debit spread and a
     box at their width, a call credit spread at 0; prices of 50, 400 and 6,000; 1 to 1,000
     contracts; mids on half cents; the exact P/L in fractions): of the 96,000 with a flat piece on
     zero, 1e-9 dollars misread 2,260, from 10 contracts at 6,000 and 100 at 400. 1e-6 dollars,
     1e-12 and 1e-10 of the gross and half a cent misread none, nor any of 192,000 lines a cent a
     share beside zero.
   - Why relative: the largest rounding seen is 1.4e-16 of the gross, and a cent a share of one
     unit at 6,000 is about 4e-7 of it. 1e-6 dollars stops holding near a gross of 1e10 dollars;
     half a cent would swallow a real half cent of one share.
   - **What moves:** a POP whose breakeven lies on a slope, by some 1e-10 (seen: 4.4e-10 on a
     calendar). The threshold is some millionths of a dollar where it was 1e-9. The figures of
     `tools/expiry_figures.py`, of `docs/acceptance/R1.md` and of the reference market did not
     move: their tests pass unchanged.
3. **Values within `LEVEL` are one level over the whole line** (`s3t.pricing.implied`,
   `levelled`): of the values in rising order a level begins at a value and takes those less
   than `LEVEL` above it. Every sum of the module is made on the levelled line. The note that the
   worst outcomes are all the same result reads `LEVEL` and not a bare 1e-9. The CVaR's fix of
   2026-12-10 stands: its pinned examples and its two properties are unchanged and pass.
   **One test of that session changed, on the owner's word:** the two wings of an iron condor a
   float apart are one atom now, where the test recorded the atom of one wing.
4. **A level is compared with the fit's range in the logarithm** (`s3t.analysis.implied`,
   `_Smile._side`, `ON_THE_EDGE` = 1e-9 in forward moneyness). The fit keeps its range as
   logarithms against its forward; its last strike read back as a price lay a float below itself
   in one fit of seven.
5. **The short strikes are those of what is short on balance,** a contract's held and new legs
   together, as the assignment flags take them (`_levels`).
6. **The expected P/L and the CVaR of a line with later legs are summed on points of their own**
   (`s3t.pricing.implied`, `curve`, `part_of_curve`, `cvar_of_curve`). 32 points a standard
   deviation of the distribution at the first expiration, 8 deviations each way of the forward;
   the deviation is the smile's at-the-money IV times the root of the time, the application's own.
   The sum is made on these points and on every second one, and combined as 4/3 of the first less
   1/3 of the second. **POP stays on the line through the payoff's scan and does not move with
   this.** The threshold, the atom and the share outside the fitted strikes are the finer line's.
   - **As built, two things more than the plan said** (decided as built): the points are laid out
     between the strikes, an even count of steps on each stretch, so that every strike is a point
     of both sums; and they go on to 24 deviations each way at 4 a deviation, for a smile whose
     wing has more deviation than its money. With one grid and the strikes put into it, 30 against
     60 days was 0.012 dollars off; laid out between the strikes it is 0.00004.
   - Against the curve's own sum, which the test file makes from its own Black formula and its own
     density (computed): the expected P/L within 0.0002 dollars on every case tried, where the
     scan said +8.97 (7 against 14 days), +3.59 (1 against 2), +6.09 (30 against 60), +4.13 (30
     against 31), +0.90 at 600; the CVaR within 0.005 dollars, where the scan was up to 25.7 off.
     At 1,000 calendars within 1e-8 of the debit.
7. **Without a new leg that counts a ticket has no units, no dollars of a point and no limit**
   (`s3t.analysis.ticket`, `units_of`, `limit_of`). A limit belongs to the new legs that count: a
   body without one has none when it is made ready to store (`check`) and none when it is read
   (`from_json`; decided as built, for a body stored before). Kept with the field off was weighed: it
   comes back to life on legs it was not typed for. **No field of the wire is new:** `units`,
   `limit` and `limit_entered` are there, and the page reads `units === 0` as "no new legs"
   already.
8. **A warning of numpy's fails the backend test that meets it** (`backend/pyproject.toml`,
   `filterwarnings = ["error::RuntimeWarning"]`). The eight `np.errstate` blocks stay as decided.
   **Not seen by it:** a worker of the real process pool starts without the filter, so a warning
   inside a surface fit or a simulation that only the pool's path reaches is no error. The same
   functions are tested in the test's own process.

**Verified (2026-12-14):** `make check` twice on the final tree (2,267 backend tests with numpy's
warnings as errors, 2,234 before the part; 528 of the app, unchanged); `make properties` five
times, 44 tests each (41 before), in 33.6 to 34.5 s at a load average of 1.6 to 2.1, no failing
input and none that named `too_slow`; `make e2e` once in full, 399 of 399 in the three engines
(load average 1.7 before, 2.6 after): no browser test failed on a changed number. The timings are
in `docs/measurements.md`. The tests of `tools/expiry_figures.py` and of the reference market pass
unchanged. **Not verified:** nothing live and no real quotes; no page was looked at; the four tests
at 1,000 units a leg were not seen failing on the old pairing, where one call takes minutes (the
timing before is that evidence); the pairing by quantities against the source's beyond drawn
positions of up to eight legs and quantities up to four; the curve's sums on a smile that is not
flat, against a sum of their own (the tests of a smile cover one expiration); the cost of the
curve's sums on real quotes.

**WP-1.7R, part 1b (2026-12-14): the backend's concurrency.** Built in `backend/` alone: no change
of the wire, the page or the replica. The findings are in the plan, section 8, "From the review of
2026-12-14", "The backend's concurrency"; what was built and seen is in section 8, "From WP-1.7R,
part 1b". **The plan was approved by the owner on 2026-12-14, with its five proposals as
proposed.** Each fix began with a test that failed for the reason found.

1. **A set that has got its values is fitted at once, judged by what the fit before took**
   (`s3t.analysis.surface`, `fit_took`, `_judge`, `_fitting`). The words are the header's, "When
   it fits": an expiration is due at the look that finds a value of every pair of its set, unless
   the fit before took a value of each of them. What that fit took counts, not what it was begun
   with: on a market that moves, the look that an ask wakes fits before the new pairs have a
   value, and the expiration is due again when they come. An expiration that only got back values
   the fit before took (a row that a date control passed) makes no fit due. So a set that is
   asked beside others waits for its quotes, as a first one does, and not for the timer. It
   replaces "the pairs of each expiration at the last fit that was begun" (WP-1.5R, part 1),
   which counted pairs without a value as fitted. No other rule of the module moved: a change is
   judged by the receipts the last fit took, the fit by age, the fit at a return and the gate of
   the pool are as decided on 2026-12-05 and 2026-12-08.
2. **How long a batch of a sweep is waited for** (`s3t.analysis.interest`, `SEND_S`, `TURN_S`,
   `_kept_away`). A batch that the feed cannot send, because the stream is away or the budget
   cuts a pair of it, is given up as "not sent" after 30 s of that without a break, as before. A
   batch that the connection could take and that waits for its turn at the change budget (the
   sweeps' share of the minute, the minute itself, a pause after a rate error) is waited for,
   90 s in all: the share's window of a minute and half as much again. Then it is given up in
   the same way: what is left by then is a page that uses every change of the minute for that
   long, and a feed that the server blocked. Meanwhile its expiration says what one in the queue
   says, "being collected" (`sweeping` true, `unsent` false). No new word and no field of the
   wire.
3. **The fill after a return is what was granted when the session opened and counts in no share
   of the change budget** (`s3t.subs.local`, `_fill`, `_fill_sent`; the header, "It says where it
   is"). `resubscribing` when a session opens with such pairs, `resubscribed` when they are sent.
   A pair that is asked later is no part of the fill, and one that left the grant is not waited
   for. The pairs of a share go in their place of the plan while their share has room; a chunk
   of them that waits for its share holds no fill open. The fast rate ends with the fill. The
   package text said "what was granted at the session's start"; the share is left out because a
   sweep's batch that was granted at that moment, with its share used up, held the fill open the
   same way. The minute's cap and the sweeps' share are as decided on 2026-12-08.
4. **The least share that loads holds a batch and its removal, and a chunk** (`s3t.config`,
   `Config._share_holds_a_batch`, `CHUNK`): `[interest] change_share` times `[subscriptions]
   change_budget` is at least twice `[interest] batch`, and at least 100. With the defaults 400
   of 8,000, a share of 0.05. A smaller one is refused at the load, with the field named. A share
   that holds a chunk and not a batch would keep a batch waiting for more than its window, and
   decision 2 would give it up. The feed's own refusal of a share without a chunk stays.
5. **`tools/timings.py demand` takes the wait of a newly chosen date:** the probability below a
   price at a date between two expirations that nothing uses, for a ticket that is shown and
   settled, asked 5 s after a fit of the surface's timer and then every 0.1 s, on the moving
   synthetic market with the real clock and pool.

**Built the same day on those decisions,** each fix from a test that failed for the reason found
(the names are in the plan, section 8, "From WP-1.7R, part 1b"): the surface's in
`tests/analysis/test_surface_beside.py`, on the moving synthetic market with the timer at its
default of 30 s; the open interest's in `tests/analysis/test_interest.py`; the feed's in
`tests/subs/test_feed_fill_end.py`; the share's in `tests/test_config.py`. Each fix was taken out
again in a run of its own, and its tests failed again. Each new test ran 20 times in a row alone
and 20 times in its file, four loops at a time: no failure in 500 runs.

**What the first half of the backend session built stays** (decided 2026-12-08, above): no second
fit of the same quotes on a market that does not move, the fit by age, the fit at a return, the
gate of the pool. Decision 1 changes only what a set that got its values is compared with. Their
tests are unchanged and pass, with and without the fix; a new one holds the first of them for a
set that is asked beside others.

**Details as built. Decided 2026-12-14 (owner), after the part was committed: every one as
built.** For the first the owner weighed keeping the fast rate for a share's pairs that have room:
about a second sooner for one batch of open interest, at most once a return, against a rule of
the fill that hangs on the clock.

1. **A share's pairs that stand behind the last pair of the fill go at the ordinary rate.** The
   fast rate ends with the fill (decision 3). A sweep's batch with room in its share, with
   nothing of a lower class behind it, went at 1,000 a second and goes at 150 now: 200 pairs
   about a second later. With pairs of a lower class behind them they go inside the fill, as
   before.
2. **The `resubscribed` item says how many changes still wait** (`FillState.pending`; it was
   always 0). A session that opens with nothing granted outside a share says neither word.
3. **The fill is read from the plan:** a pair of it that a notice of the server took back counts
   again until it is sent again.
4. **The 30 s of a batch that cannot be sent count without a break** (decision 2): a stream that
   comes and goes starts them anew, and the 90 s end the wait.
5. **The sweep asks the feed's status at each look at a batch that is not held,** four times a
   second, one sweep at a time.
6. **The share is counted as the pacer counts it,** the whole number below `change_share` times
   the budget; the chunk is a constant of the configuration (`CHUNK`, 100) that a test holds to
   the pacer's burst.
7. **The tests of the surface ask 5 s after a fit of the timer, and assert 3 s.** Asked within
   2 s of a fit, the look that the ask wakes fits nothing and the fault does not show.
8. **The tool asks the date's question every 0.1 s,** where the page asks once a second: its
   figure is the backend's wait, not the page's.

**Measured** (`docs/measurements.md`, 2026-12-14; the fake broker, the real clock and pool, three
runs each): the first probability of a newly chosen date 31.36 s before and 1.66 s after
(medians; the runs within 0.01 s). The first market-implied POP did not move (0.30 s with a
window open, 1.91 s with nothing open), nor the pairs and changes of the six cases. The longest
step of a task of the backend at a return with a calendar shown: 19.8 to 21.7 ms of CPU time in
five runs, the ticket's evaluation, against the 50 ms of PRF-05.

**Found, not done** (plan, section 8, the same block): a turn of the surface's timer can come up
to one turn late after a look that something woke between two turns (seen: 47 s between two fits;
the header says so; proposed: the pause gives what is left of the turn); a return while a batch
that was sent waits for its answers lets the batch go as unanswered (read, not reproduced); the
comment of `open_interest_unsent` in `chain.proto` names two of the three causes (for part 2).
**Decided 2026-12-14 (owner): the first two get a small backend session of their own;** what it
needs is in the plan, the same block.

**Verified (2026-12-14):** `make check` twice (2,284 backend tests, 2,267 before the part; 528 of
the app, unchanged); `make properties` twice, 44 tests each, in 35.6 and 35.2 s at a load average
of 2.7 and 2.3, no failing input and none that named `too_slow`; `make e2e` once in full, 399 of
399 in the three engines: no browser test failed on a changed text or time. Each new test 20 times
in a row alone and in its file. **Not verified:** nothing live and no real quotes; no page was
looked at. The times of the tests are of the virtual clock. The refill's live check of 2026-12-09
was not taken again: the rate and the minute's cap are as they were, and the fast rate ends sooner
than it did, never later. The share was seen on the virtual clock only, as before. `make notlive`
was not taken again.

**WP-1.7R, part 2 (2026-12-14): the wire.** Built in `backend/`, the `.proto` files and the
generated trees: no file of the page is changed, and the page works as it did (the browser suite
passes unchanged). The findings are in the plan, section 8, "From the review of 2026-12-14", "The
screens: the payoff", and "From WP-1.7, part A" (B1); what was built and seen is in section 8,
"From WP-1.7R, part 2", with the list of what part 3 must change on the page. **The plan was
approved by the owner on 2026-12-14, with its five proposals as proposed.** Each fix began with a
test that failed for the reason found. One change of the wire, one `make gen`.

1. **The exact line: the backend puts the strikes among the answer's prices** (`GridQuery.strikes`,
   `s3t.analysis.ticket.with_strikes`). Asked with `strikes: true`, the prices of a grid's answer
   are the evenly spaced ones and the strikes of the option legs of the grid, those that count
   and have not settled (`counted`, `_arrays`), within `low` and `high`: rising, each once. So a
   kink of the line at expiry lies on a price of the answer at any range, and the line that the
   page draws straight between the answer's points is the payoff of one expiration. Not given, the
   answer is as before. It replaces, for part 3, the ladder's duty of D6 ("the prices step by the
   least step of a ladder that divides every strike that counts"): the ladder is left to make
   round prices. Not taken: prices listed by the question (the page would say which legs count,
   a second place for that rule), and a word on the panel in place of the line.
2. **The added prices are on top of the bounds.** `prices` of the question stays the count of the
   evenly spaced prices and is checked as before, against `grid_prices` and, with the legs that
   count and the dates, against `grid_values`. The answer has one price more for each strike in
   the range, one for each option leg at the most (16 at `most_legs`). So the count the page
   asked is the count it gets of even prices, and a leg that is added makes no question a 422.
   The cost: 13 % more values at the worst (16 legs, 122 prices, 61 dates), 14.3 ms at most
   against 50 ms (measured, `docs/measurements.md`).
3. **`below` is not asked with strikes.** A probability below a price has no kink at a strike, and
   the page reads it over the prices of its own answer. `BelowQuery` is unchanged. D6's "`below`
   with the same range, prices and dates" reads, from part 3 on: the same range, the same count of
   evenly spaced prices, the same dates.
4. **The floor is said for each expiration, from its first leg that is held**
   (`GridRecord.floored`, `s3t.pricing.payoff.held`). A shifted IV is floored at one volatility
   point (item 12 of "The ticket package"); the answer now names each expiration with an option
   leg that was valued at the floor: its key, how many of its option legs were (`held`), how many
   it has in the grid (`legs`), and the floor in points (`floor`, 1.0). In the order of the dates;
   empty without a shift and where no shift reached the floor. With `held` equal to `legs` a
   larger shift downward changes nothing more for that expiration; with fewer the values still
   move, by less than the shift that is shown. A leg is held when its shift is not 0 and its IV
   with the shift is below the floor: the rule that `values` prices it with, in one place
   (`shifted`, `held`). Not taken: one flag for the whole grid, which would not say which of two
   shifted expirations.
5. **The grid's bounds travel on the ticket's topic** (`Ticket.grid_bounds`, field 25:
   `TicketGridBounds` with `prices`, `dates`, `values`), as `margin_views` travels on the chain's
   head: `[ticket] grid_prices`, `grid_dates` and `grid_values`, in every message. The page has
   the ticket's message before it asks a grid, so there is no request more and no race. It
   changes B1 of WP-1.7, part A ("kept as constants ... not on the wire"): from part 3 on the
   page's constants are what it falls back to when the field is unset. Not on the wire:
   `most_legs`, the bound of a shift (100 points).
6. **The fake broker has a cheap stock,** `T` at 25.00 (synthetic, as every value of the fake):
   strikes on 0.5 from 22.5 to 27.5 and on 1 from 17 to 32, weeklies and monthlies, an IV of 24 %,
   no dividend, no earnings date. Asked at the owner's look of WP-1.7, part B, for the browser
   tests of part 3. It is the last of the fake's list, so no instrument id of the fake moved.
   Strikes on 5 on an index near 6,000 were there already: the fake's SPX lists every 5 from 5,400
   to 6,600 (the route's test of decision 1 runs on them). The browser test of WB-10 had chosen
   strikes on 100.
7. **The comment of `open_interest_unsent`** (`chain.proto`, field 29) names the three causes of a
   batch that is not sent: the stream away, the budget's cut, and no turn at the change budget
   for 90 s (WP-1.7R, part 1b, decision 2). No field.

**How a new field is shaped so that the page compiles unchanged** (found while planning, held by
`make check`): the generated type of the page makes a field with a plain default required, and
the page writes `GridQuery` and `GridRecord` by hand (`lib/payoff/asking.ts`, a unit test). So a
new field of a REST record is `X | None = None` or a list with a default factory, which come out
optional: `strikes` is `bool | None`, `floored` a list. A new field of the `Ticket` message has
its value in the generator's full fixture (`TICKET_FULL_VALUES`), which the page's test of the
fixture reads.

**Details as built. Decided 2026-12-15 (owner), each put as a question with its context and what
the other answer would change: every one as built.**

1. **A strike within 1e-9 of an evenly spaced price takes its place** (relative to the strike; of
   1 below a strike of 1), so that the price is the strike itself and no price is there twice:
   `linspace` puts a price that is meant to be a strike about 1e-13 off. The two ends stay the
   numbers that were asked; a strike that near an end adds no price.
2. **The strikes are those of every option leg of the grid,** the legs of a later expiration
   among them. A later leg's strike is no kink of the line at the first expiry; the page marks it.
3. **`floor` is in each entry of `floored`,** not a field of the answer: 1.0 today, the constant
   `SIGMA_FLOOR` of `s3t.pricing.payoff`.
4. **An IV that the shift takes to the floor itself is not held.** An IV below the floor stays as
   it is without a shift, and counts as held with any shift that leaves it below (it is raised to
   the floor), as `values` has priced it since WP-1.3.
5. **The bounds are an argument of the message's builder** (`ticket_message(found, bounds)`), from
   `TicketService.grid_bounds`: the evaluation does not hold them.
6. **The timing tool has three rows more** (`tools/timings.py grid`): the grid of PRF-01 with its
   strikes, and a ticket with a strike for each of its 16 legs without and with them.

**Measured** (`docs/measurements.md`, 2026-12-14; the fake broker, one run before and one after,
load average 1.0 to 1.7): the grid of PRF-01 by the service 3.6 ms at the median before and 3.7 ms
after, 6.1 and 5.8 ms at most; with its four strikes 3.8 ms, 7.2 ms at most. The grid that gains
the most by its strikes, 16 legs on 16 strikes: 8.6 ms without them and 9.3 ms with them at the
median, 12.3 and 14.3 ms at most. Against 50 ms (PRF-01, PRF-05).

**Verified (2026-12-14):** `make check` twice (2,295 backend tests, 2,284 before the part; 528 of
the app, unchanged, with the type check of the unchanged page and the stale check of the
generated trees); `make properties` twice, 46 tests each (44 before), in 42.4 and 44.2 s at a load
average of 1.9 and 1.8, no failing input and none that named `too_slow`; `make e2e` once in full,
399 of 399 in the three engines, no file of the page or of its tests changed. The two properties
of the strikes fail when the strikes are not added (run once so). **Not verified:** nothing live
and no real quotes; no page was looked at, and nothing on the page reads a new field. The timings
are one run each, on the fake broker.

**WP-1.7R, part 3a (2026-12-16): the payoff, on the page.** Built in `frontend/` alone. The findings
are in the plan, section 8, "From the review of 2026-12-14"; what was built and its tests are in
"From WP-1.7R, part 3a". **The plan was approved by the owner on 2026-12-16, with its seven
proposals as proposed:**

1. **A collapsed payoff asks nothing, and at once when it is opened.** Until that answer comes the
   last one is drawn muted. Maximised counts as open. Its date's row says the date from the ticket's
   time and its first expiry, evenly spaced, since it has no answer to read it from. It replaces
   "current when opened" (as built with WP-1.7S, S5).
2. **The chain behind the maximised payoff keeps its view.** SUB-05 says so now.
3. **The word for a shift held at the floor is "floor".** The control's value gets a tint and an
   edge, its title and its spoken value say "held at the floor of 1 % for 2 of 4 legs"; the pointer
   window names the line "Selected date, IV −30 (floor)"; the table's legend says "2 of 4 legs at
   the floor"; the pop-up per expiration has the word beside the value. It is read from the drawn
   grid, so it goes with the line.
4. **The word for a grid that holds an estimate is "estimated",** in the badge after every other
   word. It mutes nothing.
5. **Each strike that counts has a row of its own in the table,** with the edge of its mark on the
   graph, within the 25 (50) rows; the others stay on a round step. **The arrow keys stop on each
   evenly spaced price and on each strike;** PageUp and PageDown move ten even prices. It completes
   P7 of WP-1.7, part B.
6. **A newly chosen date has ten tries a second apart** (20 before), then one every 10 s. Changes
   D9.
7. **The page asks as many dates as `[ticket] grid_dates` allows, 61 at the most and 2 at the
   least.** Changes D4. With `grid_dates = 1` the backend refuses, and the badge says so.

**The rules of the store** (`stores/payoff.svelte.ts`, `lib/payoff/asking.ts`). An answer is given
to the screen only while its question is wanted: a grid with a leg that counts, the shifted grid
with a shift, the probability with an option leg that counts. It is dropped otherwise, with its
attempt. The grids mute the lines and the table, `below` the probabilities. Each line is drawn over
the prices of its own answer. A new snapshot of the ticket, and an opening of the collapsed panel,
make every question due at once. A grid is asked with `strikes`, `below` is not: at a price that
only the grid has, the pointer reads the probability straight between the two even prices of
`below`'s own answer around it. The bounds are those of the ticket (`grid_bounds`); the page's
constants are the fallback.

**Details as built** (the owner's look of 2026-12-17 asked no change of them):

1. A step of the date does not mute the probabilities: `below`'s answer holds every date.
2. The badge's words: "The payoff waits: no IV for the 5800 put of 2026-12-31" (or "the ticket has
   no payoff yet", "the underlying has no price"), "waiting for the ticket's figures", and "not
   updated" where a refusal was closed.
3. The answers of before a new snapshot are muted until the new ones come, and those are asked at
   once, not within the 5 s of the refresh.
4. A grid with an estimate that the ticket no longer has is asked again after one second.
5. From a million on the labels of the P/L axis are in millions, all with one count of decimals
   ("−$2.0M"); the pointer window and the table keep whole dollars.
6. Esc takes a pinned window away wherever the focus is, maximised or not; the focus stays.
7. The table's legend begins with the shift, since a narrow panel cuts its end.
8. Maximised without a ticket: "No ticket: one is made in the chain (Esc shows it)"; the range
   without a price says "auto, —".

**Decided 2026-12-17 (owner, at the look: "All behaves right"), and built the same day:** the
strikes of long and short legs are told apart on the marks of the graph and the rows of the table.
The colour stays that of the right, call or put; its lightness is the side's, lighter for long and
darker for short. The sign stands in the mark's text and, in the table, in the row's title and its
words for a screen reader.

**Verified (before the look):** `make check` twice, 2,299 backend tests and 587 of the app (528
before) each time, in 594 and 783 s (load average 1.6 at the start of the first; 8.9 of the second,
about 18 while it ran: the owner's data job). `make e2e` in full, 446 of 446 in the three engines in
12.8 minutes (2.0 before, 2.1 after, 2026-12-17); one test is skipped in Firefox, which writes no
refusal to its console. The run before it, beside the data job (load average up to 24), had 437
passed and 9 failed, every one a time limit of `a11y.spec.ts` and none of a payoff test; Chromium
alone ran into the same limits while the job ran, and the tests passed when it had ended. Looked at
by the session in the three engines at the three sizes, light and dark. **Measured**
(`docs/measurements.md`, 2026-12-17, the fake broker on the loopback address): PRF-02 again, every
step of every control within 63 ms in the three engines, on the graph and on the Table view
maximised; a newly chosen date has its probability after about 2.05 s. **On the final tree
(2026-12-17):** `make e2e` in full, 446 of 446 in the three engines in 13.3 minutes, one test
skipped in Firefox (load average 2.5 before, 2.9 after); then `make check`, 2,299 backend tests and
598 of the app in 532 s (2.8 after). Two full runs before it had one failure each, in tests of this
part; each was read in its trace and mended in the test ("Found", plan, section 8, "From WP-1.7R,
part 3a"). **Not verified:** nothing live, no real quotes, no touch, no LAN; the edges of the
strikes in the palette for the colour-blind.

**WP-1.7R, part 3b (2026-12-17 and 18): the ticket, on the page.** Built in `frontend/` alone: no
`.proto` file, no route and nothing under `backend/` is changed. The findings are in the plan, section
8, "From the review of 2026-12-14"; what was built and its tests are in "From WP-1.7R, part 3b". **The
plan was approved by the owner on 2026-12-17, with its six proposals as proposed:**

1. **Save asks before it replaces a saved ticket of other legs** (WB-09). A copy of the same name is
   still replaced, and the generated name keeps its form (no strikes). Where the saved copy of that
   name has other legs (another list of contracts, held or new, quantities and legs left out, in any
   order), nothing is saved and a pop-up at the button says so: "“Iron condor SPX 31 Dec” is saved
   already, with other legs. Saving replaces it.", with "Replace it" and "Give this one a name"; Esc
   saves nothing. The same legs at another limit, basis or purchase price are replaced without a
   question. Not taken: the strikes in the generated name, a change of the backend that misses two
   tickets of one set of strikes in other quantities and every name typed by hand.
2. **Where no new leg counts the limit's field shows "—"** (WB-12), as the natural and the mid do; the
   field, its steps and MKT are off, and MKT is not pressed. It follows the record through `counts`.
   As decided in part 1a: a limit stays while at least one new leg counts.
3. **One rule of rounding on the page** (UI-07): the size of a number is rounded, the half up, and its
   sign is put on after it, for credits and debits, profits and losses alike. A share of a millionth
   of the last digit is taken for the noise of the arithmetic. `rounded` in `lib/format.ts`; `decimal`
   and `fixed`, the page's two formatters, read it, and so does every rounding of a price or of
   dollars (`priceOf`, `dollars`, the tone of P/L now, the limit's cents and steps, the payoff table's
   cells and tints). A step of the limit starts from the cents that are shown. So a bought call
   quoted 1.06 at 1.07 is 1.07 db in its row and in the ticket (1.06 before), and a loss of $412.50
   is −$413 (−$412). Not changed: a move in percent (`moveWords`), the strikes of the marks, sizes in
   px.
4. **A working ticket that was deleted elsewhere gives its place to the symbol's next one, and that is
   said** (WB-04): "The ticket shown here was deleted elsewhere", and "; this is the last changed of
   the others" where another takes its place, in the line under the legs until it is closed or the
   next edit is taken. An edit that meets the 404 itself says "…; this is a new one, with the last
   change alone" (it is made anew with that change alone, as decided on 2026-12-04).
5. **The smaller findings of the review, nine taken and one carried:** the stock row's mid is never
   cut; no "−0.00"; gamma's title; a quantity that is no whole number refused in plain words; a title
   for each cell of a level; early assignment muted with the totals; a sentence where a model has no
   number; the information box no higher than its room; the replica's percentages capped as the
   platform writes them. Carried to the session on held positions: a new leg at zero hides the held
   mark in the chain. "Platform repli…" taken too: a smaller type mends it.
6. **The quantity control of stock** takes the focus on its first button when it opens; Esc closes it
   and sets nothing; Enter on a text that is no whole number keeps the text and says so at the edge of
   the pop-up, "“12.5” is not a whole number: type 100, or −100 for short", and leaving the field
   with it says so in the line under the legs.

**Changed from the plan while building, to be decided:** the words of decision 4. The plan said "this
is the one changed before it"; that is false where the ticket deleted was not the newest, so the
words are "this is the last changed of the others".

**How it is built.**

- **The look for the followed ticket** (`lib/ticket/working.ts`, `find`, `ended`): the symbol's list
  says which tickets there are, whatever made the page look. The selection makes it look where it
  named the ticket (the backend clears it), and the end of the ticket's topic as no ticket
  (`INVALID`) makes it look otherwise (`TicketStore`). A ticket that was shown and is not in the list
  is gone. A topic that ends for another reason finds the ticket there and changes nothing. The word
  stands also over an edit that was asked before it and lands on the next ticket.
- **Save** reads the saved list in the same job of the queue (`Working.save`, `sameLegs` in
  `lib/ticket/step.ts`); `save(replace)` names the one copy that may be replaced. Without a name of
  its own the generated name is taken from the evaluation of the record's revision, waited for up to
  2 s (`NAME_MS`) after a fresh edit. The button and its question are `SaveButton.svelte`.
- **A typed quantity** is a whole number with or without a sign (`wholeNumber`), for the control of
  stock and for the held form; the words are `notWhole`.
- **What is typed goes with its ticket:** a price or a name being typed is dropped when another ticket
  takes the place of the one it was begun on; a price also when the field goes off. A quantity
  control whose row is gone closes.

**Details as built, not decided:**

1. The question's focus is on "Give this one a name", the answer that loses nothing; the focus goes
   back to Save when the question closes.
2. A save whose generated name does not come within 2 s saves nothing and says "The ticket was not
   changed: its generated name has not come yet: give it a name, or save it again in a moment".
3. A purchase price is no other leg for the question of Save.
4. In the control of stock only what was typed is sent: a field entered and left untouched sent the
   quantity it had at the focus, over one changed elsewhere since (read in the code, then seen).
5. A quantity of 1e21 or more is no whole number for the page (it is written with an exponent); a
   large one below it is the backend's to refuse, in its plain words.
6. The prices of a leg's row take a smaller type where they are longer than their cell, by their count
   of characters and one more of room (the figures' rule, `TicketFigures`); Δ and Θ have 0.85 of a
   price's column, the mid 1.3.
7. The information box is at most 60 % of the window and the room at its button, less 8 px.
8. The model's switch has a 12 px type and 2 px of padding.
9. The replica's POP and P50: "> 99.5 %" from 99.5, "< 0.5 %" below 0.5.
10. A level's price cell says what it is, "A short strike: 5900.00"; the cell above says "Above,
    market-implied: 85.3 %" with the number's marks and notes.
11. Early assignment is muted with the totals, its title saying why.
12. Where a model has no number with a value and no level the column says "No number: " and the
    reason of its first number.
13. Gamma's title: "the change of its delta, in shares, when the price moves by a dollar".
14. Loading a saved ticket that was deleted elsewhere leaves the working ticket as it is, and says
    "The ticket was not changed: there is no such saved ticket" (found in this part: an empty ticket
    took the working ticket's place).

**Verified:** see the plan, section 8, "From WP-1.7R, part 3b", "The runs of the close". Looked at by
the session in the three engines at 1440 by 900, 1024 by 600 and 800 by 560, light and dark, and by
the owner on 2026-12-18 ("All works very well"). **Not verified:** nothing live and no real quotes;
no touch, no LAN, Safari itself, a screen reader beyond the accessibility tests; a ticket deleted by
anything but the REST route (the page has no delete).

**The small backend session (2026-12-15): the timer's turn, a batch at a return.** Built in
`backend/` alone: no change of the wire or the page. It belongs to no package (decided 2026-12-14,
owner; its brief is in the plan, section 8, "From WP-1.7R, part 1b", "Found, not done"). What was
built and seen is in section 8, "From the small backend session". **The plan was approved by the
owner on 2026-12-15, with its eight proposals as proposed.** Each fix began with a test that
failed for the reason found.

1. **A turn of the surface's timer begins when a fit begins, or when a turn is skipped**
   (`s3t.analysis.surface`, `_pause`; the header, "When it fits"). A look that something woke
   between two turns, a watch that changed what it needs, fits nothing and leaves the turn where
   it was: the wait after it is what is left of the turn. Until then the wait began anew with
   the whole `refresh_s` at every such look, and a turn came up to one turn late (seen: 47 s and
   50 s between two fits where 30 were due).
2. **Two fits of the timer are `refresh_s` apart from beginning to beginning.** The fit's own
   duration came on top until now, since the wait began when the fit had ended.
3. **When nothing is left of the turn, the wait is a whole turn,** as before: a fit that took
   longer than a turn, and a look that failed before it counted one. No look follows another
   without a wait.
4. **The looks of a set that fills are not changed.** They have the same shape at 2 s (`FILL_S`):
   a woken look starts the 2 s anew. Written in the plan as found, not done.
5. **The bound for the mark of an old fit stays `max_age_s` and two turns** (`old_after_s`, 360 s
   by default). The timer no longer needs the second turn: a fit by age begins one turn after
   `max_age_s` at the latest. The second covers the fit's own duration, the gate of the pool at
   a return and decision 3.
6. **A batch of a sweep that was sent and is no longer held waits for its send again**
   (`s3t.analysis.interest`, `_sweep`; the words are the header's, "The sweep"): the session that
   had it was lost, or the server's notice took a pair of it back. It is then a batch that is
   not sent yet, and waits as one: `SEND_S` (30 s) while the stream is away or the budget cuts a
   pair of it, `TURN_S` (90 s) in all for its turn. Its `wait_s` count from the send that the
   connection holds. Until then the batch was let go `wait_s` after its first send, whatever the
   new session had sent again: its contracts counted as silent for `retry_s`, and an expiration
   of which others had answered read as collected for the day, with empty cells (reproduced on
   the fake broker: 200 of 338 for ten minutes). The three causes of a batch that is not sent,
   the 30 s and the 90 s are as decided on 2026-12-14.
7. **The 30 s and the 90 s count anew from the loss,** as for a batch that is newly stated, and
   not from the batch's first statement. A stream that takes the batch and drops within `wait_s`,
   again and again, holds the sweep and the queue behind it for as long as it does.
8. **"No longer held" is any loss of the holding,** read from what the connection holds and the
   number of each pair's send (`Feed.held()`): a lost session, and a pair that the feed took back
   after a notice of the server, which now waits for its turn as the header says of a pause
   after a rate error. A batch that was sent again between two looks of the sweep counts its
   `wait_s` from the look that sees it. The demand of the batch is not stated again, and the
   answers that came before the loss are kept.

**Details as built. Decided 2026-12-15 (owner), after the session was committed, each put as a
question with its context and what the other answer would change: every one as built.**

1. **What was kept for the hold is dropped at the next ask or look,** up to a turn of the timer
   after the hold ends. Until the fix an ask began the turn anew, and a look fell on the hold's
   end. It is data: no demand and no pair at the feed, and an ask drops what is too old before it
   reads. The one test that read it at the end of the hold waits for the next look. Not taken: a
   pause bounded by the earliest end of a hold.
2. **The sweep reads what the connection holds at every look of a batch** (`Feed.held()` with the
   number of each pair's send), four times a second, also while the batch waits for its answers.
   Not taken: the loss read from the stream's state, which would not see a pair taken back after
   a notice of the server (decision 8).
3. **A lost batch counts its 30 s and its 90 s from the look that sees the loss,** a quarter
   second after it at most. Not taken: from the time of the stream's change of state.
4. **The tests hold the stream away for 3 s,** so that the 5 s of the first send end without a
   session: the fake answers a summary inside the send, and with a return at once the fault
   shows in part or not at all. Not taken: a switch of the fake that delays its summaries, with
   a test of a return at once and of a batch sent again between two looks.

**Verified (2026-12-15):** `make check` twice (2,299 backend tests, 2,295 before the session; 528
of the app, unchanged); `make properties` twice, 46 tests each, in 42.9 and 45.3 s at a load
average of 1.9 and 1.7, no failing input and none that named `too_slow`; `make e2e` once in full,
399 of 399 in the three engines: no browser test failed on a changed text or time. Each fix was
taken out again in a run of its own, and its tests failed again. Each new test 20 times in a row
alone and in its file, 140 runs without a failure. **Not verified:** nothing live and no real quotes; no page was
looked at. The times of the tests are of the virtual clock, and nothing was measured: with the
real pool the effect of decision 2 was not timed. Two halves of decision 8 have no test (read): a
pair taken back after a notice of the server, and a batch sent again between two looks. `make
notlive` was not taken again.

**The scope of WP-1.8 (2026-12-19): symbols, watchlists, windows.** Decided by the owner on
2026-12-19, each put as a question with a proposal and what the other answer would cost. **Nothing
is built.** The plan in parts, the live check of 2026-12-19 and what was seen are in the plan,
section 8, "From the session on the scope of WP-1.8". Decisions 2, 3 and 4 are not as proposed.

1. **A search gives the application's own symbols first, then the broker's** (WB-09). The own lists
   and the symbols seen answer at once; the broker's matches stand under them. The broker's search
   is read-only and takes a symbol, a part of it or a company's name; it gives the name, the kind
   and whether options are listed, 20 matches at most (measured 2026-12-19, note B). It is one
   neutral call of the interface, one entry of the allow-list and one document of the fake (GEN-09).
   Not taken: the own symbols alone (no broker call, but a symbol never used is not found and no
   name is shown before it is opened); the broker alone (every look waits for a request, and nothing
   is found while the broker cannot be asked).
2. **The broker's watchlists are copied by a click** into an own list (WB-09). They are read through
   the neutral interface, when the person asks and not through the day. **No call that writes one
   exists** (GEN-01). Proposed was the application's own lists alone, which costs no call. Not
   taken: the broker's lists shown beside the own ones, which cannot be edited or marked.
3. **A row shows last, the change in percent, bid, ask, the broker's IV rank and the next earnings
   date** (WB-09). The first four figures are the rows of the topic `quotes` as they are: three
   pairs a symbol (quote, trade, summary) while the list is shown and none while it is closed, so
   300 of the 10,000 for the most symbols, 100 (SUB-05). The rank and the date come from the market
   metrics: no pair, one request for 50 symbols. Proposed was the row without these two, which needs
   no change of the backend. Not taken: last and change alone, at two pairs.
4. **A list is opened and chosen in the symbol box's pop-up, and created and edited on a screen of
   its own, "Watchlists",** with an address, so that it can stand in a window of its own (UI-01).
   Proposed was everything in the pop-up, one screen less. Not taken: editing on the Status screen.
5. **Every window follows the shared symbol, and one can be unlinked** (API-07). The link is in the
   address. **An unlinked window does not write the selection:** today every edit that succeeds
   selects its ticket, and a ticket's symbol is the selection's, so one click in a window of SPY
   would move every window of SPX once they follow. Not taken: all follow always (two symbols side
   by side, which work today, would go); none follows until it is linked by hand.
6. **The address wins at the opening, and it moves nobody** (UI-01). A linked window that is opened
   or loaded again shows its address's symbol, writes nothing, and follows from the next choice on.
   Without a symbol it takes the shared one, in place of the one typed last in this browser. So two
   linked windows can differ until the next choice. Not taken: the shared symbol wins (an address
   would not say what its window shows); the address moves all (a reload would too).
7. **When another ticket takes the place of the one shown, an open quantity control closes, and an
   edit that waited for its turn is not made, and that is said** (WB-04). An edit belongs to the
   ticket it was made on. This changes a detail of WP-1.7R, part 3b: an edit that waited through a
   deletion landed on the symbol's next ticket. A ticket edited elsewhere is followed by its topic,
   as today; one deleted elsewhere as decided on 2026-12-17. Not taken: the edit made unseen on the
   ticket it was meant for; the control closed alone.
8. **`ticket=ID` in an address opens that ticket once** (UI-02): its symbol and the ticket, which is
   selected, as after a load. Then the window follows as any other, and the id leaves the address.
   No address carries an id today. Not taken: an id that stays in the address (it needs a rule for
   when the selection names another); UI-02 moved to R4.
9. **A hidden window that follows changes at once and asks for nothing until it is shown** (SUB-04).
   It hears the selection, which asks the broker for nothing. Not taken: the change when it is
   shown; loading the new chain while hidden.
10. **The refused grid is mended on both sides.** The cause written down on 2026-12-18 was not the
    cause (the plan, section 8). *The page* ends its open requests when it leaves a ticket. *The
    backend*: a grid, a probability below a price and a save of a ticket that no window shows wait
    up to 5 s until the ticket can be valued. Today they wait for its first evaluation, which comes
    before its quotes. Not taken: the page alone, with the backend's fault kept until R4; the
    backend alone; a rule of the browser tests that hides the refusal.
11. **The place of the IV rank in the top line is filled with the broker's figure** (GEN-06), named
    as the broker's, with the time of its figures. The chain reads the document already, so it costs
    no request and no pair. It is the broker's main rank, times 100, and it can be above 100. The
    application's own rank is R3's (VOL-04). Not taken: the place kept empty until then.
12. **An entry of a list that the application does not quote stays as a muted row** (a future, an
    option, crypto) and costs nothing. **Futures do not join the topic `quotes` with WP-1.8;** they
    come with the package that shows them, and with it the call that says what a symbol is and the
    zone of an instrument on the wire (UI-12). Not taken: futures quoted now, whose rows would open
    no chain; such entries left out of the copy.

Approved with the plan of the session (2026-12-19, owner): the shared selection takes only a symbol
that the broker knows, so that a wrong one moves no window; a wrong symbol is no longer kept as the
browser's last one; the windows are built before the lists on the page. **Proposed, for the plans of
the parts to decide:** the list in section 8 of the plan, "Left to the plans of the parts".

**WP-1.8, part 1 (2026-12-19): the broker's side.** Built in the backend alone: no route, no wire,
no page, no state file, and no live call. What was built and what part 2 can lean on are in the
plan, section 8, "From WP-1.8, part 1". Decided by the owner in the part's plan, each put as a
question with a proposal; decisions 1 and 2 are not as proposed.

1. **A symbol of a search or of a list has one of six kinds, and a match has a fund mark**
   (GEN-09): `equity` (a stock or an ETF, not told apart), `index`, `future`, `option` (on
   anything), `crypto`, `unknown` (the broker says none, or one the broker module does not know:
   never an error). A match also says whether the broker marks it as a fund, where the broker
   says it. **Measured the same day (the owner's run): the broker's mark is true or absent, never
   false,** so the mark of a match is true or nothing, and nothing does not mean "a stock". A
   list's entry has no such mark: the broker's lists never say stock or ETF. Proposed
   was the six kinds without the mark, since what the broker's `etf` means where it is false was
   not checked. Not taken: stock and ETF as two kinds, which would call every fund of a copied
   list a stock.
2. **The published lists of the broker are read for their names and sizes only** (GEN-01, GEN-09):
   one more entry of the allow-list, always asked with the broker's `counts-only`, and a neutral
   call. R1 shows nothing of them. Proposed was not to read them at all. Not taken: read whole,
   636 KB a read. How the broker states a size there was not known when this was decided. **The
   owner's run of the check showed it the same day** (note B, addendum "the owner's run"): a list
   is its `id`, its name and a number of entries, 65 lists in about 5 KB. It states no group with
   them, so `PublicWatchlist.group` is empty at this broker. **Decided 2026-12-19 (owner, with the
   plan of part 2): the field goes;** it is out since that part.
3. **A search that cannot be asked raises** the broker's error, as every read does. An empty answer
   means only that the broker knows no match, so a route can say that the broker's matches are
   missing. Nothing is kept in the broker module. Not taken: the last answers kept and given
   again, unmarked as old; an empty answer for a failure.
4. **A symbol is the broker's name of the instrument, an opaque key** (GEN-09): `/ES`, `BRK/B`.
   Nothing outside the broker module reads or composes one; what an instrument is says its kind,
   never its slash. To the broker it goes as one encoded segment of a path. **Measured the same
   day (the owner's run): `BRK/B` is read under that name,** its instrument, its option chain and
   its metrics. **Inside the
   application a symbol never travels as a segment of a path:** a query parameter or a field of a
   message. One route has a symbol in its path today (`/chain/{underlying}/{expiration}`); it is
   part 2's. Not taken: a neutral name with a point (`BRK.B`) turned into the slash and back in
   every read and record, which would rest on reads that were never checked live.
5. **The allow-list has three more entries, each with the owner's word** (GEN-01):
   `GET /symbols/search/{symbol}`, `GET /watchlists`, `GET /public-watchlists` with the query
   `counts-only`. The broker has calls that create, replace and delete a list; none has an entry,
   and no entry names one list. The word `watchlist` left the fragments that no entry may hold;
   a test of its own took its place.

Proposed in the plan and approved with it (2026-12-19, owner):

- **The names.** `search_symbols(text)`, `watchlists()`, `public_watchlists()`; the records
  `SymbolMatch` (symbol, name, kind, options, fund), `BrokerWatchlist` (name, entries),
  `WatchlistEntry` (symbol, kind), `PublicWatchlist` (name, group, count). No identifier of a list
  and none of the person: a list is known by its name.
- **The broker's IV rank in `MarketMetrics`** (decision 11 of the scope): `broker_iv_rank` on the
  scale of 0 to 100, which it can pass and is not cut at, and `broker_iv_rank_updated_at`, the
  rank's own stamp. That Tastytrade states a fraction stays in its module. The scale and the stamp
  rest on a count of 173 stored documents (note B, addendum "WP-1.8, part 1"), not on a live read.
- **A text that cannot be asked gives no match and no request:** an empty one, and one with a
  character that the allow-list refuses in a path (`&`, more than 64 characters). So an empty
  answer has two meanings there, and the second is the same to a person: nothing to find.
- **A replay answers a search or a list that its recording holds, and raises "cannot be asked" for
  another,** not "not found": a live search never says that.
- **The format of a recording stays 3.** It gets three more reads and two more fields of the
  metrics; an older recording has neither and reads as before. **A recording made while the
  person's lists are read holds their names and symbols:** it is local data, as every recording.
- **A match is not cut at 20 by the application.** The limit is the broker's, and inferred.

Verified by tests: GEN-01 for the lists (the frozen allow-list, no entry that names one list,
`match` refusing the paths that write, the interface's calls frozen and none whose name writes);
GEN-09 for the three documents (no key of them outside the broker module; the recording holds none
of them and nothing of the lists' owner). **Verified live by the owner's run of
`tools/broker_check.py` on 2026-12-19** (32 requests, all answered; note B): the three new reads
and their parsers on the live answers, the share class under its name, the rank and its stamp in
50 documents. From that run the parser got the key of a published list's size, and the fake the
broker's forms (the fund mark true or absent, the id of a list a text, the identifier of the person
a number). **Not verified:** a rank above 100 live; a search while the market is open; nothing of
the application, which has no route for any of this yet.

**WP-1.8, part 2 (2026-12-19 and 20): the lists and the wire.** Built in the backend and on the
wire; the page is not changed. What was built, the tests and the exact list for parts 3 to 5 are
in the plan, section 8, "From WP-1.8, part 2". Decided by the owner with the part's plan on
2026-12-19, each put as a proposal; every one as proposed.

1. **A symbol counts as seen once its option chain was read** (WB-09): the instrument, the chain
   and the metrics. A wrong symbol is never seen. The symbols seen are kept per source of the data
   with their kind, the fund mark and the broker's description.
2. **A symbol that is chosen for the windows to follow has to be one that the broker knows**
   (API-07). `PUT /selection` with a symbol and no ticket: the symbol that is followed already is
   taken; a symbol seen is taken without a request; any other is asked of the broker once (the
   registry holds a day's reads). Unknown: 404, code `symbol`, and nothing is set and no window is
   told. The broker cannot be asked and the symbol was not seen: 503, in words. **With a ticket the
   symbol is the ticket's and is not asked about:** every edit that succeeds selects its ticket, so
   a refusal there would make an edit fail. A ticket of a symbol that the broker does not know can
   still be selected: it exists, and its chain says why it is empty. **Changed 2026-12-20 (owner;
   "WP-1.8, part 3b, the brainstorm", decision 3): a symbol without a ticket selects the ticket that
   was selected last for it, where it is still there. Not built yet.**
3. **The first showing of a list reads the metrics first** (2 requests for 100 symbols), then one
   instrument a symbol at the client's rate, as the topic `quotes` always did: about 50 s for 100
   symbols that were not read that day (computed). Nothing more is built for it in R1.
4. **A list has 100 entries at most,** as many as one subscription of `quotes` takes (one
   constant), **and there are 50 lists at most.** Of a longer list at the broker the first 100 are
   copied, each symbol once, and the answer states how many the broker's list has.
5. **A second copy of a list is refused with 409, code `name`,** where an own list of that name
   exists. The page asks, as Save does: replace it (the entries replaced, the id and the marks of
   the entries that stay kept, the revision up) or another name.
6. **An edit reaches the other windows by the topic `watchlists`** (API-05): every list without
   its entries, in their order, at once and at every change. It asks the broker for nothing and
   goes on in a hidden window, as `selection`. A subscription to a list that is shown sends a new
   snapshot when its list was edited, and ends when it was deleted.
7. **Three tables** (STO-01; migration `0005_watchlist.sql`): `watchlist` (id, source, name,
   position, revision; one name per source), `watchlist_entry` (the list, the symbol, its position,
   its kind, the mark "collect open interest"; a symbol is in a list once; the entries go with
   their list, the schema's first foreign key) and `symbol_seen` (source and symbol, kind, fund
   mark, name, first and last time). Each row has the mark of its source, as a ticket. No column
   says "copied from": the conflict of a copy is by name.
8. **The routes,** none with a symbol or the name of a list in its path: `GET`, `POST` and `PUT
   /watchlists` (the lists, a new one, their order); `GET`, `PUT` and `DELETE /watchlists/{id}`;
   `GET /broker-watchlists`; `POST /watchlists/copy`; `GET /symbols`; `GET /chain`. An edit is one
   `PUT` with the revision it was made from, the name and every entry in order: a rename, an entry
   more or less and another order are the same call, and a second window that edited an older
   revision is refused with 409, as with a ticket. An entry carries the kind that the broker stated
   for it; who adds one has it from a match or from a list. The mark "collect open interest" is
   stored and answered and not shown; an edit that does not state it leaves it as it is.
9. **A search answers 200 with the own symbols also while the broker's part is missing:** `broker`
   is null then and `broker_note` says why (decision 3 of part 1). `broker=false` asks the own
   symbols alone, without a request, for every key stroke; the page asks the broker after a pause
   in the typing. An empty text gives the symbols seen last. The own symbols are the entries of
   the own lists and the symbols seen, the exact symbol first, 20 at most.
10. **`PublicWatchlist.group` goes** (GEN-09): the broker states none with the sizes, nothing reads
    it, and no recording holds one.
11. **A list that is shown is a subscription of `quotes` by the list's id** (SUB-05, WB-09). The
    backend holds the kinds, so it decides what is asked: the quote, the trade and the summary of
    an entry of kind `equity` or `index`, and for any other entry nothing, no pair and no read of
    an instrument. A snapshot carries the list, the rows, the notes and the figures of the market
    metrics. Not taken: the page stating the symbols, which puts the rule of the kinds into the
    page.
12. **The wait of a question about a ticket counts from when the service began to hold the
    ticket** (decision 10 of the scope): 5 s in all, until every leg that counts has its price and
    its IV and every expiration its forward. So a grid, a probability below a price, a save and a
    tool's evaluation of a ticket that no window shows wait for the quotes they have just asked
    for. A ticket that a window has shown for longer and that cannot be valued is refused at once,
    as before. Not taken: 5 s from every question, which holds a request of the page open for 5 s at
    each asking of a ticket that can never be valued. What waiting cannot mend ("no leg is left to
    value") is not waited for. A save is never refused for it: it waits and then keeps what is
    known. A deleted ticket is answered 404 at once, also when it is deleted during the wait.
13. **Both routes of a whole expiration live until part 3:** `GET /chain?underlying=&expiration=`
    is the new one; `/chain/{underlying}/{expiration}` is marked deprecated in the schema and goes
    with the commit of part 3 that moves the page.
14. **The broker's rank is `broker_iv_rank` with `broker_iv_rank_at_us`,** in the head of the
    `chain` topic and in a row of a list, from one store of the metrics, so that they agree. The
    Arrow answer of a whole expiration is not changed.

**The unstable test of the open interest** (the plan, section 8, "From the coordinating session's
check after WP-1.8, part 1"; decided with the plan, as proposed). Its bound of 20 s rested on no
rule and counted two things that are not the sweep's: the wait of the stream's reconnect, a random
draw, and the write of the state file on a real thread while the test moves its clock. The rig was
at fault, not the rule of 2026-12-15. The two tests now count from the return of the stream, one
`wait_s` (5 s) a batch, and the rig's `until` lets the store's thread end its work after each step
of the clock. What was measured is in the plan, section 8, "From WP-1.8, part 2".

**As built: sixteen details of part 2, decided by the owner on 2026-12-20,** each put as a
question with its context and what the other answer would change. Every one as built but 6.

1. **A tool's evaluation of a ticket waits as a grid does** (`TicketService.evaluation`). Not
   taken: as it was, which gives a tool legs without a price.
2. **A save evaluates the ticket again after its wait,** always: the snapshot is of the moment of
   saving. Not taken: only where the last evaluation is stale; never.
3. **A symbol seen is written beside the chain's read,** as a task, once a day a symbol in one
   process; a read of a whole expiration over REST counts as a read of the chain. Not taken: the
   write inside the read, which puts the state file into the opening of a chain; a view only.
4. **The symbol that is followed already is taken without a check:** it moves no window. Not
   taken: every symbol checked, which can refuse the current one while the broker is away.
5. **The requests of the metrics of a list go out together,** so that both stand before the first
   instrument. Not taken: one after the other.
6. **A list that is shown looks whether metrics of its rows are due by a setting,** `[metrics]
   look_s`, 60 s by default. **Not as built:** it was a constant. A look asks the broker only for
   the symbols that are due. Not taken: a timer for the earliest due time.
7. **A snapshot of a list always has its `metrics`,** also before they were read. Not taken:
   unset until read.
8. **A row of a list has no mark that its earnings date is an estimate;** the chain's head has
   it. Not taken: a column for it now.
9. **`GET /broker-watchlists` states how many entries a copy takes** (`most`).
10. **A copy that replaces keeps the marks of the entries that stay.** Not taken: marks cleared.
11. **The name of a list is unique as written:** the case counts. Not taken: no case.
12. **"The broker has no list of this name" is 404 with the code `watchlist`.** Not taken: a code
    of its own.
13. **The fixtures of the three new messages are written now,** before a test of the page reads
    them.
14. **The fake broker can take back the failures it was told to make** (`FakeTastytrade.mend`).
15. **The two services are tested through their routes,** and the store's functions on their own.
    Not taken: a second set of tests at the level of the services.
16. **Seven tests of other packages were brought up to the new schema and the new routes,** as
    they are. Not taken: the rank in the Arrow answer too (it is part 4's, since it changes what
    the page reads); the exact schema version in the ticket service's test of stored rows.

**Found in part 2 and not built, decided by the owner on 2026-12-20.** The instruments registry
keeps "the broker does not know it" for the day, so that an unknown entry of a list is not asked
again at every showing: built with part 4, the backend's lines before its page session. The API
tests' rig, which runs the surface's fits in the real process pool against the virtual clock: a
note for the coordinating session, nothing changed. The fake's reconnect draw stays unseeded.
The health record does not state the lists in R1.

**WP-1.8, part 2b (2026-12-20): the registry keeps "not found".** Built in the backend alone: no
route, no wire, no page. What was built and measured is in the plan, section 8, "From WP-1.8, part
2b". Decided by the owner with the part's plan on 2026-12-20, each put as a proposal; every one as
proposed.

1. **"The broker does not know it" is kept for the registry's day,** as its other documents:
   until the New York date of the data changes, and until a restart. No setting. Not taken: an
   age, which is a setting more and lets a list with many unknown names ask them all again.
2. **A symbol that is chosen at the box asks again** (API-07). `PUT /selection` of a symbol that
   was not seen asks the broker at every choice, one request, as before; what the broker says
   then takes the place of the kept answer for every reader. A row of a list, a chain, a ticket
   and the surface take the kept answer and ask nothing. The reason: the broker's search does not
   go through the registry, so a symbol that is listed during the day can stand among its
   matches, and a choice of it must not be refused from a kept answer. Not taken: wait or restart
   alone; a route or a control of its own.
3. **A row of an unknown symbol says what it said:** the note of the kind `NOTE_KIND_UNKNOWN`, "the
   broker does not know this symbol", now at once and without a request. No time in the text and
   no field. A row that is on the screen keeps its note until its list is shown again.
4. **Every document of the registry:** an instrument, a future, an option chain, a futures chain,
   a contract. One rule in one place. An option chain that is not found has no age: the day alone
   forgets it. Not taken: the instruments alone.

**Only the broker's own answer is kept** (the brief of the part): the neutral error `NotFound` of
the broker interface. A broker that could not be reached, a rate limit, a refused grant and an
answer that the client does not expect say nothing about the symbol and are asked again, as
before. A text that is no symbol is refused by the client before a request and is not kept. The
registry and its readers test the class of the error and read neither the broker's status nor
its text (GEN-09). **Not measured:** when the broker begins to know a symbol on its first day.

**The API tests' rig runs the tasks of the process pool in place** (decided by the owner on
2026-12-20, after the look of part 2b; QA-02, results that are repeatable). The surface's fits
and the replica's simulations of a test on `tests/api/conftest.py` run where they are asked, as
the rig of the services' tests always did. A worker of the real pool answers in real time while
the test moves a virtual clock:
the start of a worker, half a second, was read as 42 to 45 s of that clock, and a fit that took
200 ms more failed one test (measured; the plan, section 8, "From WP-1.8, part 2b").

- **The real pool where a test is about it,** asked for by a stated argument (`real_pool`), with
  the wait for the worker in real time and nothing counted on the clock: the surface's fits
  (`tests/api/test_health.py`, PRF-05) and, new, a ticket's simulation (`tests/api/test_ticket.py`).
  The pool's own tests (`tests/system/test_pool.py`) and the timings of `tools/timings.py` are as
  they were.
- **No bound was changed.** The one assertion that allowed two outcomes ("the simulation's
  numbers are there, or not yet") states one. The fixture `steady` of part 2 is gone: the rig does
  for every test what it did for four.
- **Not taken:** a rig that waits for the worker after each step of the clock. It gives the same
  determinism, keeps the start of a process in 21 tests, and a test that moves the clock itself
  passes it by.
- **What it costs:** between a task and its answer nothing else of the backend runs in these
  tests, where a warm worker takes up to 70 ms (measured). The tests that are about that order use the pool `Slow`
  of `tests/analysis/conftest.py`, on the virtual clock, as before. The browser suite's backends
  (`tools/e2e_backend.py`) use the real pool, in real time, as before.

**WP-1.8, part 3 (2026-12-20): the windows.** Built in the page; of the backend one thing, the old
route of the chain taken out. What was built, the tests and what parts 4 and 5 can lean on are in the
plan, section 8, "From WP-1.8, part 3". Decided by the owner with the part's plan on 2026-12-20, each
put as a proposal; every one as proposed. They fill in what decisions 5 to 10 of the scope left open.

1. **An unlinked window follows a ticket of its own symbol that is selected elsewhere** (API-07), as
   every window did before. Not taken: standing still for tickets too.
2. **`ticket=ID` in an unlinked window opens the ticket there and writes no selection** (UI-02). With
   it a rule for every window: **a look at the symbol's list keeps the ticket that is shown while it
   is in the list.** Until then the symbol's newest took its place at the next word of the selection.
3. **The link button** stands right of the symbol box, 26 px wide. The box gave it its room (138 px
   where it had 168), so the top line is as wide as before. Linked: a chain, with a plain edge;
   unlinked: a broken chain on an accent tint, with an accent edge (UI-10: a state is a tint or an
   edge). Its name is "Follow the other windows", pressed while the window is linked. Not taken: 30 px
   from the states of the line; the button inside the box.
4. **The address says `link=off`;** a linked window has no such parameter (UI-01). **Linked again by the
   button, a window shows the shared symbol at once.** Not taken: staying until the next choice, where
   the button would say "linked" beside another symbol.
5. **What moves a linked window** (API-07): the selection names another symbol, or another ticket,
   than when it was told last. A ticket that was deleted, a selection of nothing and the same one told
   again after a reconnect move nobody. A symbol chosen at the box that is shared already is shown
   there without a request, so that the ticket that is selected stays so.
6. **A wrong symbol is said in a small pop-up under the box:** "NOPE was not opened: the broker knows no
   stock, ETF or index of this symbol." Nothing moves for it; the box has an error edge and keeps the
   text to be mended. Esc, a click elsewhere or leaving the box gives the window's symbol back. A
   symbol that another window chooses does not overwrite what is being typed. Not taken: a word
   among the states of the line, which is cut at 1024 wide.
7. **A broker that cannot be asked is said in the same place:** "... : the broker cannot be asked now,
   and this symbol was not opened here before." **The choice of a symbol waits 20 s,** where every other
   call of the page waits 10: the broker's client tries five times with waits of up to 15 s in all
   (computed from its settings), and a page that gave up at 10 would say "not opened" while the windows
   could still move. The box is muted meanwhile.
8. **A symbol typed in an unlinked window is checked by the topic `chain`.** Such a window writes no
   selection, so the route that refuses a wrong symbol is not for it. The page asks the chain of the
   symbol beside the one it shows, and moves when the broker knows it. No change of the backend. One
   limit: the chain takes a "not found" that is kept for the day (part 2b), which the box of a linked
   window asks again. Not taken: opening at once, with the chain saying that the symbol is wrong.
9. **What the person did belongs to the ticket it was done on** (WB-04; decision 7 of the scope). An
   edit, a load or a save that still waited when another ticket took the place is not made, and the
   ticket's line says so: "Another ticket has taken the place of the one shown: a change that still
   waited was not made."; after a deletion elsewhere its sentence and then "A change that still waited
   was not made."; where the window followed another symbol "This window moved from SPX to SPY: a change
   of the SPX ticket that still waited was not made."; for a save "The ticket was not saved: another
   ticket has taken its place." An edit that meets the 404 of its own ticket is made anew, as decided
   on 2026-12-17.
10. **The page looks at the symbol's list once more before it makes the symbol's first ticket.** An
    unlinked window selects nothing, so nobody is told of the ticket that its first click made, and a
    click in another window made a second one that nothing led back from. One that is found is shown,
    and the click is not made and said (9).
11. **A ticket of an address that is gone is said** ("The ticket of this address is not there any
    more."), the window shows the address's symbol or the shared one, and the id leaves the address.
    For any other failure the id stays, so a reload tries again.
12. **An unlinked window finds its workbench as it left it** when it comes back from another screen by
    the menu. A linked one takes the shared symbol.
13. **The page ends what it only reads** when it leaves a ticket or a symbol (decision 10 of the
    scope): the grid, the probability below a price, the lists, the read of a ticket, the table of an
    expiration. **A change is never ended:** one that was cut off may have been made.

With them: the browser's last symbol is kept only once the broker knew it, and is used only where the
windows share none; then SPY.

**At the owner's look (2026-12-20):** the link by the symbol "works very well". The sentence of 9 stays as
it is, though the ticket's line cuts it before its end (the whole is in its title and its pop-up).
**Decided the same day: a link by the ticket is a part of its own (3b), with a brainstorm first,** so that
an unlinked window can work on another ticket of the symbol that the others show. It will change
decision 1, and may change 10 and decision 8 of the scope; what is open is in the plan, section 8, "From
WP-1.8, part 3", "For part 3b". Nothing of it is designed yet.

**As built: five details, decided by the owner on 2026-12-20, every one as built.**

1. **An unlinked window whose symbol cannot be asked about says "NOPE was not opened: the broker cannot be
   asked now."**, and not the rest of 7: it cannot know whether the symbol was opened here before.
2. **Esc closes a refusal at the box before it leaves a maximised payoff:** the key is the box's.
3. **A browser's window that loses the focus keeps what is being typed in the box;** leaving the box
   itself drops it.
4. **Enter on the symbol that is shown tells it to the other windows** where they share another one; where
   they share it, nothing is asked.
5. **The box of a purchase price closes with the quantity control** when another ticket takes the place.

**WP-1.8, part 3b, the brainstorm (2026-12-20): a link by the ticket.** Decided by the owner on
2026-12-20 in a session that built nothing, each put as a question with a proposal and what the other
answer would cost. **Nothing is built.** Decision 4 is the owner's own, evaluated in the session;
decision 8 is not as proposed; the others are as proposed. The details a to h at the end were agreed
as proposed. What two windows do today (seen on the fake
broker), and the plan of the build with its tests and its size, are in the plan, section 8, "From the
brainstorm of WP-1.8, part 3b".

1. **One link, by both** (API-07, UI-01). A linked window follows the shared symbol and its ticket, as
   before. An unlinked window keeps its own symbol and its own ticket: nothing selected elsewhere moves
   it. This takes back decision 1 of part 3. The link button keeps its place, its look and its name,
   "Follow the other windows"; its title says that the symbol and the ticket are followed. The address
   of an unlinked window says `link=off` and `ticket=ID`. Not taken: a link by the symbol or by the
   ticket, by choice (three states, a memory of a ticket for each window and symbol, about twice the
   link's tests, and part 4 would wait for the button beside its box); a link by the ticket alone,
   which is what a linked window does already.
2. **An unlinked window keeps the ticket it showed** (UI-02). When a window is unlinked, the ticket it
   shows stays, and its id goes into the address. It changes only by the person: Clear, New, Copy, a
   ticket taken from the list, an address with `ticket=ID`, or another symbol. A window unlinked to hold
   another symbol, which works today, makes no ticket. Not taken: New without Copy; an empty ticket, or
   a copy, at every unlink (a ticket made each time, also where the window was unlinked for its symbol
   alone).
3. **A linked window that comes to a symbol shows the ticket selected last for that symbol** (API-07).
   The backend keeps that ticket for each symbol, by the source of the data. A choice of a symbol
   without a ticket selects it, where it is still there; else no ticket is named, and a window shows
   the symbol's newest, as before. Not taken: a map kept by the browser (no change of the backend, but
   another browser does not know it); the newest, as today (the ticket of an unlinked window, which it
   edits, is often the newest, so the linked windows would take it after a visit to another symbol and
   share it again).
4. **Clear starts a new empty ticket** (WB-04, WB-09). In a linked window the new ticket is selected,
   so every linked window shows it; an unlinked window holds it. The old ticket keeps its legs and stays
   among the symbol's working tickets, so a Clear can be undone from the list. Clear stays disabled on
   an empty ticket, so it leaves no empty ticket behind. This takes back the rule of 2026-12-07 that
   Clear empties the working ticket and keeps it ("WP-1.6", "Decided 2026-12-07", item 3). The reason
   of that rule holds: no older ticket of the symbol comes up in its place, since the new one is shown.
   Not taken: Clear as before, which would empty the ticket for an unlinked window that shares it.
5. **New and Copy stand at the head of the Load menu** (WB-09). New makes an empty ticket, Copy one with
   the legs of the ticket shown and the generated name. A linked window selects the new ticket; an
   unlinked one selects nothing (decision 5 of the scope). Nothing is added to the ticket's first row,
   which wraps for a moment at 1024 by 600 already, or to the top line. Not taken: an icon in the first
   row (the row would have to be measured with it after its remedy, and could still wrap); the top line
   beside the box (part 4 would wait, and the line's states would lose about 36 of their 231 px at
   1024).
6. **The symbol's working tickets are listed in that menu, above its saved ones** (WB-09), the one
   changed last first. A row has the ticket's name, its legs in short, as the row of a saved ticket has
   them, and when it was changed; the one the window shows is marked. A click shows it in the window,
   and a linked window selects it. A bin deletes it after a second click in its row; there is no
   browser dialog. A window that showed it says so, as decided on 2026-12-17. Not taken: a screen of
   its own for the tickets (more to build; later, if the lists grow long); the strikes in the generated
   name (the rule of WB-09, the names of Save and every saved name would change).
7. **A working ticket that no window shows is kept until the person deletes it** (STO-05), also the one
   that a Clear leaves behind. An unlinked window that is opened again by its address finds its ticket
   by the id: for an unlinked window this takes back decision 8 of the scope, by which the id left the
   address. A ticket that no window shows asks no pairs. Not taken: the backend deletes, at its start,
   a ticket unchanged for 30 days and selected last for no symbol (work deleted unseen); the newest 10
   of a symbol kept (an older one deleted unseen, also one that a window holds).
8. **An unlinked window whose ticket is deleted elsewhere shows none,** and says "The ticket shown here
   was deleted elsewhere." Its first click makes a ticket of its own, without the look of decision 10 of
   part 3, and the id leaves its address. Not as proposed: the symbol's ticket changed last was
   proposed, as a linked window takes today, with the sentence that says so; it could be the shared
   ticket, which the window would then share without being asked.

**What these take back, and what stays.** Decision 1 of part 3, wholly. Decision 8 of the scope for an
unlinked window; a linked window opens `ticket=ID` once and selects it, as decided. The rule of
2026-12-07 on Clear. Of part 2, the rule of `PUT /selection` with a symbol and no ticket ("WP-1.8, part
2", 2), which now names the ticket selected last for the symbol. Decision 4 of part 3 grows: a window
linked again shows the shared symbol and its ticket at once, and the id leaves its address. The rule
that a look keeps the ticket shown (decision 2 of part 3) stays for a linked window; an unlinked window
has no look that replaces its ticket. Decision 5 of the scope stays: an unlinked window writes no
selection, also by Clear, New, Copy or the list. Decision 10 of part 3 stays, but for 8. UI-02, API-07
and WB-09 are reworded, and UI-02 and API-07 are open again until the build closes them (4.10, 4.12).

**The pairs of two tickets of one symbol side by side (SUB-05).** Today two windows of one symbol show
one ticket. After the build a second ticket asks what nothing asks already: on the expiration of the
first, its own contracts that are not among the first's legs or the chain's rows, a handful; on another
expiration, that expiration's smile as well, about 84 to 88 pairs; a date shown between two
expirations, the smiles of the two. **Estimated** from the counts measured on the fake broker on
2026-12-04 and 05 (a ticket of four legs of SPY alone 84 to 88 pairs, about 80 of them its expiration's
smile; a chain window 82; the two 126 to 130), **not measured for two tickets.** Against 10,000 it is
small. A ticket kept in the list and shown by no window asks none. Each ticket that is shown is one
more evaluation on the event loop (PRF-05). A copy asks nothing new until its legs differ.

**The details of the build, a to h:** proposed by the session and agreed by the owner at its end, the
same day (2026-12-20); the plan of the build applies them.

- a. An unlinked window that chooses a symbol shows that symbol's newest ticket, and holds it.
- b. An unlinked window whose address names a ticket that is gone shows none, as in 8, with the
  sentence of decision 11 of part 3.
- c. New on an empty ticket makes no ticket.
- d. The ticket shown, deleted from the window's own list: in a linked window the symbol's next ticket
  takes its place, as a delete did until 2026-12-07; in an unlinked one none, as in 8.
- e. The menu's button is named "Tickets"; its icon stays.
- f. A ticket taken from the list closes what stands open on the ticket shown (the quantity controls,
  the question of Save); an edit asked before it is made on the old ticket, by the order of the queue.
- g. The tickets kept for 3 are bounded: 500 symbols a source, the oldest choice goes first.
- h. Decision 10 of part 3 stays, but for 8: a window that shows no ticket looks at the symbol's list
  once more before its first click makes one.

**WP-1.8, part 3b, the build (2026-12-21): a link by the ticket.** Built in one session on Opus 5.5,
with a checkpoint after steps 1 to 5 (the owner's `/context`: 32 %). The owner approved the plan on
2026-12-21 with its eight proposals, every one as proposed. The three existing tests it named as
changing beyond the brief's list were approved with it. What was built, the runs, the measurement and
what was verified are in the plan, section 8, "From WP-1.8, part 3b, the build".

1. **SUB-05 for two tickets of one symbol is measured on the fake broker** (P1): a throw-away script
   read the feed's counts from the health route with one window and then two. The figures are in
   section 8 and `docs/measurements.md`.
2. **A symbol chosen again while it is followed keeps its ticket** (P2). `select(symbol, None)` names
   the ticket selected last for the symbol, which is the ticket already selected. Nothing changes and
   nobody is told. Until then the ticket was dropped.
3. **A working ticket in the menu is named by its own name, or by its legs in short** (P3). The list
   route has no generated name, which comes with the evaluation, and the wire did not change. The
   short form is `+1 6200 C −1 6250 C · 31 Dec`, with stock as `+100 sh`. The second line is a saved
   row's, with "changed" and its time. The ticket the window shows is marked "shown here".
4. **New and Copy are offered on a ticket with legs** (P4), as Clear is.
5. **Copy takes the legs and the basis** (P5). The limit follows the mid, and the name is the
   generated one.
6. **The ticket an unlinked window shows, deleted from its own list, leaves none, with no word**
   (P6). Its first click makes a ticket without a look at the list.
7. **A ticket taken from the list, and Clear, New and Copy, are jobs of the one queue** (P7). Each
   raises the place of the ticket shown, and an edit asked before it is made on the old ticket. Clear
   and Copy are not made where another ticket took the place before their turn, with the word of
   decision 7 of part 2. A ticket taken from the list is made whatever was shown.
8. **The map is a setting of its own** (P8): `selection.<source>.last`, `[symbol, ticket]` pairs, the
   oldest choice first, at most 500. `selection.<source>` is as it was. The menu's file is
   `TicketsMenu.svelte`.

**As built, not in the plan: decided by the owner on 2026-12-21, every one as built**, at the look.

- a. `Working.follow` reads whether the window is linked. An unlinked window's store takes only that
  the selection was told. `Following` hands every selection on as before; the plan had two calls.
- b. An unlinked window's store looks at the symbol's list once, when it first hears the selection.
  The ticket it holds is read there, or found gone (decision 8). Where it holds none, the newest is
  taken (detail a). A store that holds none by what happened (8, b, d) looks for none. This kept the
  assertions of an existing unit test that the plan had not named.
- c. An edit asked after the click of Clear, New or Copy, and before its turn comes, is not made either,
  and that is said: it was asked on the ticket shown then (decision 7 of part 2). The time between is
  one request.
- d. The test of the first row failed first in all three engines, not in WebKit and Firefox alone.
  With a note that stays (a leg without a bid gives the note of an estimate), the row wrapped in
  Chromium as well. Part 3 had measured the note of the opening, which goes. The remedy is the one
  read in part 3: the name's basis is 120 px.

**WP-1.8, part 4 (2026-12-21 and 22): the box's pop-up.** Built in one session on Opus 5.5, in the page
alone: no change of the backend, the wire or the generated trees, no `make gen`, no live call. A
checkpoint after the matches and their keys (the owner's `/context`: 31 %). The owner approved the plan
on 2026-12-21 with its eight proposals, every one as proposed. At the look on 2026-12-22 the owner
changed the earnings date of a row, and with it the pop-up's width, and added a label to the list's
choice and a watchlist's button left of the box (decisions 3, 4, 6 and 8 below). What was built, the
runs and what was verified are in the plan, section 8, "From WP-1.8, part 4".

1. **The broker is asked after a pause of 400 ms in the typing** (P1, WB-09). The own matches are asked
   at every text, at once, with `broker=false`, which asks the broker for nothing. After the pause the
   page asks with `broker=true` once, for the text as it then stands; that answer's own matches replace
   the earlier ones. A newer text ends the older requests, and an answer to an older text is dropped.
   The broker's part waits up to 20 s, as a choice does. The own matches stay until their next answer;
   the broker's go at once and wait.
2. **A match shows the symbol, the broker's name and the kind in a word** (P2): Stock, ETF where the
   broker says it is a fund, Index, Future, Option, Crypto, Unknown. An own symbol without a name, a
   list entry never opened, shows its lists ("in Core"). "no options" is shown, muted, where the broker
   says none, and hides no match. A match has no price and costs no pair. The groups are "Yours", then
   "Broker"; under them "Asking the broker…", the broker's note, or "No other match at the broker". A
   match of a kind that is not opened is muted, says "not shown yet", and is no choice.
3. **The list is chosen at the head of the pop-up and kept in this browser** (P3). A native `<select>`
   of the lists by name and count, from the topic `watchlists`, held only while the list is shown. The
   chosen id is kept in `localStorage` (`s3t.workbench.watchlist`), the same for every window of the
   browser; the first list where none is chosen or the chosen one is gone. Without any list the pop-up
   says "No watchlist yet." and shows the symbols opened last, asked of nobody. **Changed at the look
   (2026-12-22, owner):** the choice is labelled "Watchlist:".
4. **A row of the list shows Symbol, Last, Chg %, Bid, Ask, IVR and Earnings** (P4). The change is
   against the previous close, signed, two decimals, without colour (UI-06). The earnings date was
   short in the plan ("Jan 28"); **changed at the look (2026-12-22, owner):** it is whole, with the
   calendar days to it from the New York day of the data, "2026-11-29 (9d)", and its time in its title
   ("Earnings 2026-11-29, after the close"). The day is the status topic's (`data_time_us`), not the
   browser's clock: the fake's market stands on 2026-11-20. A row that is not
   live is muted by the quote list's rule; a quoted symbol without data says why in place of its values,
   in the note's words. An entry that is not quoted is muted, says its kind and "not shown yet", and is
   no choice. Metrics that could not be read are said in one line under the rows.
5. **The rank is the broker's and says so, with its time** (P5, GEN-06, UI-12). The top line shows "IVR
   31": the word muted, the figure rounded to a whole number and not cut above 100. Its title: "The
   broker's IV rank: 31.4, of 2026-12-21 15:31 ET. The application's own rank comes with R3.", the time
   in the zone shown. Without a figure "IVR —", titled "The broker states no IV rank for T". A row's IVR
   cell has the same title. The place keeps its 44 px; "IVR 114" fits it in the three engines.
6. **The pop-up opens under the box** (P6), its left edge at the box's, kept inside the window. It is
   556 px wide (480 in the plan; the earnings date whole needed 116 px), or the window less 8 px, as tall
   as its rows up to the window's bottom less 8 px, and it scrolls inside. At 800 by 560 it stands
   about 19 px left of the box, so that it stays 4 px inside the window. **At 800 by 560 the top line is one row** (seen in the three engines), not two as the
   plan had computed: the pop-up covers nothing of it.
7. **The box is the pop-up's combobox** (P7). It opens on typing, on a click in the box or on ArrowDown;
   a focus by Tab alone opens nothing. ArrowDown and ArrowUp move the active row around the ends and
   skip what is no choice; Enter chooses the active row, else the typed text as before. Esc closes it
   and gives the window's symbol back, also from the list's choice. Tab or a click elsewhere closes it
   and drops the text. A choice closes it at once and goes through `following.choose(symbol)`. It is a
   `popover="manual"`: the box's refusal, an automatic popover, is left as it was. A press inside keeps
   the focus in the box, but on the list's choice. A hidden page closes it, and a question that waited
   for the pause is not asked.
8. **A watchlist's button left of the box** (added at the look, 2026-12-22, owner: nothing on the
   workbench said that a click in the box opens a list). An icon of its own, the lines of a list with
   an eye at their foot (inspired by a picture the owner named, not taken from it), drawn in
   `Icon.svelte` as the others are. It shows the list, or closes it, and puts the focus in the box.
   **The box gave it its room,** as for the link button in part 3: 138 px became 108 px, and the top
   line kept its width. At 800 by 560 the line had about 30 px to spare (seen in the look), so a wider
   line would have wrapped. The top line is one row at 1024 by 600 and 800 by 560 with the button,
   tested by position.
9. **The code** (P8): `lib/search.ts`, `lib/listrows.ts`, `stores/watchlists.svelte.ts`,
   `components/ListRows.svelte` and `components/SymbolPopup.svelte` are new; `SymbolBox.svelte`,
   `Workbench.svelte`, `Icon.svelte`, `lib/api.ts` (`symbolSearch`) and `e2e/app.ts` changed. `QuoteList` and the
   Status screen are as they were. `ListRows` takes a list's id, the id of its listbox, what a click on
   a quoted row does and the active row, and gives back its choosable rows; it knows no `Following`.

**As built, not in the plan: decided by the owner on 2026-12-22, every one as built** ("Everything else
works and looks very good"), at the look: the list's choice shows each list's count, "Core (5)"; an
entry that is not quoted reads "Future · not shown yet" in place of its values; while a text is typed
the own matches of the text before stay until the new ones come, and the broker's go at once; with no
list and nothing opened the pop-up says "No watchlist yet." and "No symbol opened yet."; a symbol
longer than its column is cut, with the whole in its title; the bid and ask of a row are 66 px with
gaps of 8 px. The one detail taken otherwise is the earnings date (decision 4).

**Asked at the look and left for later sessions (2026-12-22, owner):** the top line to show Last, Chg %,
Bid, Ask and IVR, Last and IVR larger with their labels beside, Chg %, Bid and Ask smaller with their
labels above; and a watchlist screen where columns can be added, sorted and filtered, which a pop-up
does not suit. Neither is decided; the plan, section 8, "From WP-1.8, part 4", hands them on.

**WP-1.8, part 5 (2026-12-23): the screen "Watchlists".** Built in one session on Opus 5.6, in the page
alone: no change of the backend, the wire or the generated trees, no `make gen`, no live call. A checkpoint
after new, rename, delete, add and remove (the owner's `/context`: 41 %). The owner approved the plan with its
twelve proposals, every one as proposed, and at the look the same day asked for one thing more, the double
click (decision 13). What was built, the runs and what was verified are in the plan, section 8, "From
WP-1.8, part 5".

1. **The address is `#/watchlists?list=ID`** (P1, UI-01), between Workbench and Status in the menu. The id,
   so that a rename keeps it. A list that is chosen goes into it without a step in the history. Without an
   id the screen opens on the list that the box's pop-up shows in this browser, else on the first; it reads
   that choice and never writes it. An id that is not there is said, and the first list is shown. The menu
   leads back to the list that the window showed.
2. **The screen cannot be unlinked** (P2, API-07). Nothing moves it, so it has no link button and no
   `Following`. The row of the symbol that the windows share carries the mark of the link, from the topic
   `selection`: a click has no other effect in this window. Not taken: a link button whose "off" would make
   a click do nothing.
3. **A click on a quoted row is `PUT /selection` with the symbol** (P3), one at a time, and the last click
   wins. A 404 or a 503 is said in a pop-up at the row, in the words of the box's refusal. No row moves. A
   row that is not quoted is no choice.
4. **An entry is added from a match** (P4), since it needs its kind. The search is the box's: the own symbols
   at every key, the broker's after 400 ms. A click or Enter on the active match adds it at the end. Enter
   without one takes the match whose symbol is the text, waits for the broker's answer where that is to
   come, and else says "No match is named XYZ: choose one." A symbol that the list has is muted, "in this
   list". A future, an option or crypto can be added, as a copy brings them. Not taken: only what is quoted.
5. **Every edit is one request, one at a time, from the newest revision that the page knows** (P5): the
   list's topic, or the answer of the edit before. An edit is an intention by symbol or name, never by the
   number of a row. **A 409 `conflict` is not tried again by itself:** the edit is not made, and a line says
   which one and why. This differs from the working ticket, which makes the step once more. An edit that no
   longer fits is not sent and says why; a name that another window gave is not overwritten unseen. A list
   deleted elsewhere is said with the edit that was not made, and the first list takes its place. The line
   has a kept height, and its words stay until they are closed or until the next edit.
6. **The order is changed by a drag of the row's grip, and by Alt with ↑ or ↓** (P6), one request a drop or
   a press. A line shows where the row lands, Esc gives it back, and at the edge the rows scroll on. The
   lists are put into another order the same way; an order that misses a list (422) is said. The rows are
   one stop of the Tab key: ↑ ↓ Home End move, Enter chooses, Delete removes. Not taken: buttons up and
   down, 90 requests for 90 places.
7. **New, rename, delete** (P7). New by a name in a field at the head of the lists. The list's name is a
   field: Enter or leaving it sends, Esc gives it back. A name that is taken is said at its field, and the
   text stays. The 51st list and the 101st entry are refused in the backend's words; the page keeps no limit
   of its own. Delete asks by a second click on the same button, "Delete “Core” (5)"; Esc, leaving it or a
   change of the list takes the question back. An entry is removed by one click. There is no undo.
8. **The copy from the broker** (P8, decision 2 of the scope) is a pop-up that reads the broker's lists once,
   as it opens. Where the name is taken it asks, with nothing copied: "Copy as" with a free name proposed, or
   "Replace its entries". A longer list says before the click how many are copied, and after it how many
   were ("100 of its 120 entries").
9. **While the broker is away every edit works** (P9): the lists are the application's. The rows are muted,
   and the header says "not live: no stream". The copy, the broker's part of the matches and a click on a
   symbol that was not opened before say so where they are asked.
10. **Two panels** (P10, UI-08): the lists left, 260 px, the chosen one right. Each scrolls inside at 1440 by
    900 and 1024 by 600. At 800 by 560 they stack and the page scrolls.
11. **The shared components** (P11). `ListRows` has four properties more, which the pop-up does not give:
    `tools`, `onkey`, `shown` and `onopen`. The matches of `SymbolPopup` are `SymbolMatches.svelte` now, used
    by both. `search.spec.ts` passes unchanged.
12. **No edit sends the mark "collect open interest"** and the screen shows none (P11, SUB-06): an entry goes
    as its symbol and its kind, in one place (`watchlistReplace` of `lib/api.ts`), so the stored mark stays.
    The Status screen's quote list stays as it is, kept in the browser (the owner, with the part's brief).
13. **A double click on a quoted row opens the workbench of its symbol in this window** (asked at the look,
    2026-12-23, owner). Its first click is the choice, so the windows that follow move too.

**As built, not in the plan: decided by the owner on 2026-12-23, every one as built** ("Everything else looks
very good"), at the look: a double click on the bins removes one entry and deletes no list; the sentences of
several refused edits stand side by side; after a deletion here the first list is shown; a copy does not hold
up the edits while the broker is slow; the titles of the columns stay in view over a long list, on this screen
alone; at 800 by 560 the lists keep six rows and scroll inside.

**As built with the double click: decided by the owner on 2026-12-23, every one as built** (proposed by the
part; put to the owner by the coordinating session with the other way of each): the workbench is a step of the
history, so the browser's way back is the list; a symbol that is not opened is said at its row and the window
stays; a window whose workbench was unlinked keeps it unlinked, and the click moves the others all the same; by
the keys it is Shift+Enter. The owner had not tried the double click when deciding; it is built and tested on
the fake broker.

**Asked at the look and left for later sessions (2026-12-23, owner):** more columns, a choice of the columns
and their order, sorting and filtering by a column. None is decided. What each column needs is in the plan,
section 8, "From WP-1.8, part 5".

**The review of 2026-12-23: decided by the owner on 2026-12-23,** each as the reviewing session proposed it.
The findings are in the plan, section 8, "From the review of 2026-12-23"; nothing of this is built. The other
proposals of that block are not decided.

1. **The fixes are a package, WP-1.8R, in three sessions:** the backend with the wire as its last step and
   the package's one `make gen`; the page's lists (part 3a); the windows, the workbench and the chain's mark
   (part 3b). The backend's session has a checkpoint with `/context` before the wire: where it reads high,
   the wire goes to a fresh session. The coordinating session places the package (plan, sections 2 and 4).
2. **The held mark of the chain is mended in part 3b, with the cut mark.** A new leg of a contract, at zero,
   left out or counting, takes the cell's one mark today, and a held leg stays in the title alone. The rule:
   a held leg of a contract is always marked in the chain, and a new leg's mark never replaces it. The form
   (the held edge kept around the new leg's text is one) is the part's to propose and the owner's to look
   at. The cell is changed once, for the width of the mark and for this. The rest of held positions stays a
   session after R1.
3. **A kept "not found" is dropped at a person's choice of its symbol.** It amends the decision of
   2026-12-20 (WP-1.8, part 2b), which stays for the rest: "not found" is kept for the New York day. When a
   person chooses a symbol (the box, a click on a row), every kept "not found" of it is dropped: of the
   security, the chain and the contract behind the exercise style and the last trading instant, also for a
   symbol that was opened here before. One request for each at a choice. A list costs nothing more. No
   bound of time.
4. **While the metrics cannot be read, the list says so until a read succeeds.** The text at one look in
   five was not meant. `Metrics.many` reports the failure of a symbol until a read of it succeeds; the
   requests stay as they are, one try in the recheck time.
5. **A copy of a broker's list leaves out the entries that are refused, and names them.** As a list of more
   than 100 is copied in part and says so. The answer of the copy carries the names; that field is the
   wire's and goes with the package's `make gen`.
6. **The decimals of a price below 1 wait until after R1,** for the watchlist's table and its description of
   a column (decided 2026-12-23, plan, section 5). R1 keeps UI-07: two decimals in a list's row, so a stock
   below a dollar shows rounded prices there.
7. **After the shared ticket is deleted, the linked windows show the symbol's newest ticket, whoever works
   on it: as built.** An unlinked window's ticket is its own only while no linked window selects it: where
   it is the symbol's newest, the linked windows take it, and the next click in one of them edits and
   selects it. Nothing is lost by it: an edit names its revision and every window is told. No code. Looked
   at again with held positions, after R1.

**WP-1.8R, session 1 (2026-12-23): the backend's fixes of the fourth review, and the wire.** Built in one
session on Fable 5.2 (plan, section 8, "From WP-1.8R, session 1"). Decisions 3, 4 and 5 of the block above
are built; decision 1's checkpoint was held (38 % of the window after part 1, and the wire went on in the
same session). The session's plan put 17 proposals to the owner, **approved with that plan on 2026-12-23
(owner), each as proposed:**

1. **The batches of the metrics go one at a time for each view** (P1), as the brief had it, and no queue for
   the whole store. Measured after it on the virtual clock: a chain asked a second after 50 lists of 100 in
   three windows waited 74.0 s (138.0 s before). Ahead of it at the limiter were 153 requests, counted: 100
   of the metrics and 53 of the instruments. All 100 batches stand there at once, since the second window of
   a list finds its first 50 symbols under way and asks the next 50 itself. With one window: 52 and 53, and
   50.0 s. A queue for the whole store would leave one batch there, so about 27 s in both cases (computed
   from the client's rate, not measured); it does nothing for the instruments. Not built.
2. **A metrics document that cannot be read is logged once for its symbol since the start** (P2), as a
   warning with the parser's reason; the client remembers 500 of them.
3. **A log line may name a symbol** (P3). A symbol is a public name. What is the person's is the name of a
   list and the fact that a symbol is in one: no line says either. The header of `s3t.analysis.watchlists`
   says so now. A symbol from a document is cut at 32 characters in a line.
4. **An entry without a symbol and a list without a name are left out of the broker's lists** (P4), counted,
   and the counts logged once a read. The interface's record is unchanged; `listed` counts the entries that
   were read.
5. **A choice drops the kept "not found" also for the symbol that is followed already** (P5, with decision
   3). The check of the symbol stays skipped for it. `Instruments.security(..., again=True)` stays (P6).
6. **"Not asked" is a question of the interface, not a raise** (P7): `Broker.searchable(text)`, without a
   request. The search's answer has no broker's part then, and `broker_note` says "the broker's search
   takes no such text: it was not asked". What may be sent is as it was: widening it waits for a live check.
7. **A match that the broker gives twice is one row** (P8), the first of them. Not seen live.
8. **The selection and its map are read when the backend starts** (P9), and a read sets its value only
   where nobody set it meanwhile.
9. **An entry's symbol is printable and holds no comma** (P10). `..` and `spy` beside `SPY` are still taken.
10. **A name that a copy leaves out** (P11, with decision 5) is as the broker wrote it, cut at 32 characters,
    with U+FFFD for what cannot be shown; each once, 100 at the most.
11. **The sweep's 90 s count from the first loss of a batch** (P12). **`floored` is in the order of the
    dates and then of the keys** (P13).
12. **`MetricRows.missing`** (P14): a text a row, empty where the row has a rank; `unread`, `none`,
    `unstated`. **`Watchlists.most_lists` and `most_entries`** (P15). **`CopyRecord.left_out`** (P16).
13. **The two texts** (P17, decision 4 of 2026-12-23 in the plan's section 10): the OpenAPI text of
    `PUT /selection` says that a symbol without a ticket brings the ticket selected last for it, and that a
    choice drops a kept "not found"; the comment of `ticket.proto` says that the totals' gamma is in share
    equivalents for a dollar of the underlying.

**As built, not in the plan, for the owner to know:** the read at the start is `TicketService.read_selection`
(`load` is the name of the saved copy's load). A list reads a symbol whose record of the day is held, or is
being read for the dividends, without a request of its own, as `Metrics.latest` does. A symbol whose
metrics document was left out reads as one the broker has no metrics of (`none`): the interface has no
third answer, and the log has the reason.

**Older tests that changed, each with the owner's word (2026-12-23):** `tests/refdata/test_metrics.py`,
`test_a_read_of_many_that_fails_keeps_what_was_held_and_says_so`: the look before the recheck time says
`True` (decision 4). `tests/api/test_quotes.py`, `test_the_metrics_of_a_list_cost_two_requests_and_no_pair`:
the two metrics requests are the first and the third request, no longer the first two.
`tests/broker/test_symbols.py`, `test_an_answer_of_the_lists_that_is_no_list`: three of nine parameters went
(a list without a name, twice, and an entry without a symbol), which a new test asserts as left out.
`tests/broker/test_allow_list.py`: `searchable` in the two reviewed sets of names; the allow-list itself is
unchanged.

No requirement is reworded: none states what a fix changed. SUB-05, UI-01, UI-02, API-07, WB-09 and UI-04
stay closed on the fake broker.

**WP-1.8R, session 2 (2026-12-23 and 24): the page's lists, and the link from the box's pop-up.** Built in one session
on Opus 5.6, in the page alone (plan, section 8, "From WP-1.8R, session 2"). Four things were decided before: the
link, the entries that a copy left out said in its dialog, the sentence that said the same twice, and an edit that
waits when the screen is left no longer refused without a word. The session's plan gave them their form and put
the other fixes of part 3a to the owner: fifteen points, **approved with that plan on 2026-12-23 (owner), each as
proposed:**

1. **A held Delete or Backspace removes one entry** (P1). Let go and pressed again it removes the next.
2. **An edit is made from a base that is sure** (P2): the newest of what the list's topic says and the answer of
   the edit before. After a conflict, or without an answer, the next edit takes the topic's list where that is
   newer than the refused base, and else reads the list first (`GET /api/watchlists/{id}`). A name that is taken
   and a 422 leave the last answer as it is. Not taken: waiting for the topic, as the review proposed. After a
   lost answer the topic may have nothing to tell, so that wait needs a bound of time, and it does nothing for a
   list that is not shown. A refused edit is still not tried again (WP-1.8, part 5, point 5).
3. **A drag ends when its row or its list goes** (P3). Nothing is moved and nothing is said.
4. **An edit that waits when the screen is left, or while another list is shown, is made in its turn** (P4), each
   from a read of the list, since no topic tells it. What is refused all the same is said where the person then
   is: in a pop-up under the menu of the screens, with the list's name and a link to it, until it is closed or the
   screen is shown again. So are a new list, a deletion, an order and a copy that fail then, and a copy whose
   dialog was closed while it ran. The queue and its words are the window's (`stores/listedits.svelte.ts`).
   **Limit:** a window that is closed or loaded anew drops what waits, and nothing says so.
5. **The order of the lists names no revision** (P5). On the screen it is made from what the topic says, as before;
   one that waits when the screen is left reads the lists first (`GET /api/watchlists`). An order that is made
   elsewhere between that read and the request is overwritten. Only a revision would tell: the backend's, not built.
6. **The link from the pop-up** (P6): "Edit lists" at the right end of the pop-up's head, to the list that it shows;
   without any list "Make or copy one". It goes there in this window, as a step of the history. Not while a text is
   typed. **Tab goes from the box into the pop-up's head,** to the choice of the list and on to the link, Shift+Tab
   back; before, no key reached the choice. From an unlinked window it selects nothing, and the way back and the
   menu give its workbench as it was.
7. **A double breaks nothing** (P7): the rows of the copy's lists and of the matches are kept by their places. Of two
   broker lists of one name the backend copies the first; the second is no choice and says so.
8. **A half-typed name goes with its list** (P8) and is asked of no other.
9. **A second name typed while the first is on its way** is made after it (P9), and the text typed since stays.
10. **"In another window" only where it is so** (P10): an entry "is not in the list any more"; an order was not changed
    since "a list was added or deleted at the same moment"; an edit that comes after this window's own deletion of
    the list says nothing.
11. **The refusal of a new list** stands under the button "Copy from the broker…", not over it (P11).
12. **What the wire has since session 1** (P12): "…" for a rank and an earnings date whose metrics were not read yet,
    with the reason in the titles and the row's accessible name; the 101st entry and the 51st list refused by the
    page, in the backend's words and without a request, also for a copy; the entries that a copy left out, one a
    line, in its dialog, which stays open for them.
13. **The broker's note is one sentence** (P13): "The broker could not be asked: its matches are missing.", "The
    broker's search takes no such text: it was not asked."
14. **A row without a quote says "no quote yet"** in place of its four prices, after a second (P14). The page cannot
    tell an instrument that is being read from a quote that never came, so the word claims neither.
15. **A price that its column cuts has its whole figure as title** (P15).

**Asked at the look and built, 2026-12-24 (owner):**

16. **A half-typed name of a list is dropped by the browser's way back,** in every engine. Enter, or leaving the field
    by a click or by Tab, sends it, and the list on the left then has it: what is not to be seen there is not made.
    Until then Chromium sent it, since it alone takes the focus from a field that leaves the document.
17. **The place of the link beside a quoted row is a button** that does what a click on the row does: the windows
    that follow show the symbol, and this window stays. It shows its icon faintly while the pointer is at the row's
    controls. A double click on it is one choice and leads nowhere. A click on the row moves the link as before, and
    a double click also opens the workbench: both tried by the owner on 2026-12-24, and kept.
18. **The row under the pointer is fainter than the marked one, and grey** (`--pointed`, 7 % of the text's colour,
    beside `--range`, 16 % of the accent's): in the rows and the lists of the screen, in the matches and in the
    pop-up. Both had one tint.

"Everything else looks good", and after the three were built "Now everything looks good" (owner, 2026-12-24).

**As built, not in the plan, for the owner to know:** the change in percent has that title too. Where a dialog of a
copy was closed, the line names the first five entries left out. The old name typed again takes back one that is on
its way.

**Older tests that changed, with the owner's word (the plan of 2026-12-23):** two sentences of
`e2e/watchlists.spec.ts` (points 10 and 13); in `src/lib/lists.test.ts` the three words of an entry that is gone and
the order's sentence, "the list has not been read yet", which is a read now, and "does not leave the later one on an
answer that no longer holds", which became the test of point 2; one text of `src/lib/search.test.ts`. **One more, not
named in the plan:** `src/lib/listrows.test.ts` compares a whole record of the metrics, which has one field more
(`missing`). `search.spec.ts` passes unchanged.

No requirement is reworded: none states what a fix changed. WB-09, UI-01, UI-04 and API-07 stay closed on the fake
broker.

**WP-1.8R, session 3 (2026-12-25): the windows, the workbench and the chain's mark.** Built in one session on
Fable 5.2, in the page alone (plan, section 8, "From WP-1.8R, session 3"). Decided before: the held mark of the
chain is always shown, a new leg's mark never replaces it, and the cell is changed once, with the cut mark
(decision 2 of the review); and that the three things found after the review are built here. The session's plan
gave the mark its form, with the widths measured, and put the other fixes of part 3b to the owner: seventeen
points, **approved with that plan on 2026-12-25 (owner), each as proposed but for the width of point 1, which was
decided again the same day; three by an answer of their own (2, 7 twice):**

1. **The column of the quantity mark is 42 px, and a mark is never cut** (P1; 34 px until then). Its type is fitted
   to its count of characters against the width of the cell, as the ticket's prices are: 12 px up to three
   characters, 11.6 px at four, 9.3 px at five, the longest that the backend takes ("−1000"; the sizes computed
   from the measured widths). Measured on 2026-12-25 in Chromium, Firefox and WebKit, which agree to 0.1 px (macOS,
   `system-ui`, tabular figures): a character is 7.9 px wide at 12 px, 6.7 px at 10 px and 6.1 px at 9 px. The
   chain's least width is 16 px more: with SPX it opens at 558 px. **Decided 2026-12-25 (owner): 42 px, not the
   46 px of the plan.** At 46 px the chain opened at 566 px, and at 1440 by 900 only three of the four revealed
   columns fitted: the workbench leaves the chain 1,040 px at the most there (measured), and the four columns need
   480 px beside the opening width. Found by the browser suite, not by the plan. At 42 px, 2 px are to spare.
2. **A held leg and a new leg of one contract are both marked, one above the other, the held one first** (P2;
   decided by the owner's answer: stacked). Each at 10 px, 9.3 px at five characters, in the row's 27 px. Side by
   side they fit two characters each and no more. One leg alone looks as before. The title, the accessible name
   and the two test ids stay.
3. **An unlinked window whose address ticket could not be read takes no other ticket** (P3; a 503, no answer). The
   id is handed to the store of the ticket all the same: it follows that id, shows no legs and the word until the
   ticket's topic or the symbol's list tells it, and a click reads the ticket first. The address keeps the id. The
   word "The ticket of this address was not opened: …" goes when the ticket is told after all. `Working` takes no
   record of another underlying: the symbol's list is looked at instead. A linked window follows the selection, as
   before. UI-02 holds as worded.
4. **Every wait of `Following` for the topic is one of a set** (P4): the opening of `ticket=ID` and a choice at the
   box can wait at the same time. A telling wakes them; a new choice, the link button and the end of the screen
   drop them.
5. **A wait for the topic has a limit of 2 s** (P5; `TOLD_MS`). The route has answered by then: where the topic
   tells nothing, the window moves by the answer, and a ticket of the address is handed to the store by its id.
   What the topic tells later moves the window as ever. API-07 holds as worded: the order of the choices is the
   topic's wherever it tells.
6. **A second choice in an unlinked window ends the first** (P6): its check is closed, and the window neither waits
   for the first symbol (up to 20 s until then) nor passes through it. **A window that is linked while its unlinked
   choice is asked drops that choice:** it shows the shared symbol, nothing is refused and nothing is sent.
7. **A choice of the symbol that is shown reaches the backend** (P7; decision 3 of the review, which the page did
   not send where the person needs it). **Linked:** the box always sends `PUT /selection` with the symbol, also for
   the shared one; the backend drops what it kept as "not found" and reads the chain again, and the selection and
   its ticket stay. **The screen "Watchlists":** a click on a row, and on its mark, sends it for the shared symbol
   too (decided by the owner's answer; the file is session 2's). **Unlinked: not built** (decided by the owner's
   answer). The one place of the backend that drops a kept "not found" is behind the route that sets the selection,
   and an unlinked window writes no selection. Proposed for the backend: a request that drops the kept answers of a
   symbol and reads its chain again, and sets nothing.
8. **`wordToSay` says every part** (P8): what was not made when the workbench was left, the word of the address,
   and what was not made when the symbol was left. Until then the last was dropped where the address had a word.
9. **An edit that still waited when the workbench was left is said** (P9). It is not made, as before: its store is
   closed with the screen. The words are the window's (`stores/benchsaid.svelte.ts`): on another screen they stand
   in the pop-up under the menu of the screens, which the lists' edits have, with a way back to the workbench;
   back on the workbench they are the ticket's word. "The workbench was left: a change of the SPX ticket that
   still waited was not made." **Limit:** a window that is closed or loaded anew drops them.
10. **An answer takes away only a word that stood before its own job was asked** (P10). "Until the next edit"
    means an edit that the person made after the word. Until then every answer of the queue emptied the word, so
    the word of a click that was refused, or not made, was gone some milliseconds later where another click had
    been waiting behind it.
11. **The word of a ticket that was deleted elsewhere goes when a selection brings another ticket** (P11). Other
    words stay.
12. **The probability at the pointer needs a horizon** (P12): once the evaluation of the record has a payoff and
    no first expiration that counts, `below` is not wanted, its answer is dropped, and nothing is shown as
    current. Tested on the store's rig alone: the fake broker settles nothing, and no browser saw it.
13. **A shift per expiration counts while its expiration has an option leg that counts** (P13). The value is
    kept and holds again when a leg of that expiration counts again.
14. **A refusal of 503, or no answer, on a market whose time stands is asked again after 5 s, six times at the
    most** (P14); then as before, at the next evaluation or a moved control.
15. **The tests' rule for a raced refusal reads the JSON wire too** (P15; `e2e/race.ts`).
16. **`setParams` writes nothing while the address names another screen** (P16): the browser's way back is not
    undone by a screen that writes its parameters in the same moment.
17. **A half-typed name, limit or quantity of the ticket goes with its field** (P17; the rule of session 2's look
    for the name of a list). Tried first on 2026-12-25: no engine sent it on the browser's way back. Chromium
    asked it of a store that was closed with the screen, which point 9 would have said as a change that was not
    made; so the three fields send nothing where the field itself has left the document. Enter, Tab and a click
    elsewhere send as before.

**Older tests that changed, each with the owner's word:** one line of `src/lib/payoff/asking.test.ts` (the 503 on
a standing market, with the plan); two lines of `e2e/watchlists.spec.ts` (the shared symbol is asked: one with
the plan, one asked on 2026-12-25); one line of `src/lib/chain/figures.test.ts` (the old width of the column in
a template, asked on 2026-12-25).

**WP-1.8H (2026-12-25): the broker's IV rank kept by day.** Built in one session on Fable 5.2, in the backend alone
(plan, section 8, "From WP-1.8H"). The broker gives no series of its rank (note B, addendum of 2026-12-25), so the rank
of a day that is not kept is lost. The session's plan put ten proposals to the owner, **approved with that plan on
2026-12-25 (owner), each as proposed:**

1. **Which symbols:** the quoted entries (a stock, an ETF, an index) of every own list of the source the backend runs
   on, each symbol once. No future: the broker has no metrics of one. No symbol of a ticket or of a chain that is on no
   list. Not taken: a hook in the store of the metrics that keeps every record any read brings.
2. **The backend reads by itself, once a day, at 16:45 New York** (`[rank] read_at`), on the time of the data, on every
   calendar day. 16:45 lies after the last renewal of a session (the last slot before the close; a document is served
   under 4 minutes after its stamp; the rank's stamp lay up to 35 minutes after the one of the IV figures in 1 of 173
   documents: note B). Every calendar day, since what the rank of the metrics does on a closed day is not known; a read
   that brings the stamp that is kept writes nothing.
   - *The cost:* one request for 50 symbols: 2 for 70 symbols, 100 at the most (50 lists of 100). A record that the
     store of the metrics holds and counts as not due costs none. Two requests are 2 s apart (`pause_s`): a quarter of
     the default REST rate, and its burst stays free.
   - *A read is owed* when the latest 16:45 that has passed has no complete row among the reads. So a backend that was
     not running then reads at its next start, once, and a restart after a read asks nothing.
   - *A part that failed* is tried again after 300 s (`retry_s`), doubled up to 1,800 s, until the next day's read
     begins. The parts that were read are not asked again.
3. **The day of a figure is the New York date of the rank's own stamp,** never the day of the read. A later stamp of
   the same day takes the row's place; the same stamp and an earlier one write nothing. A record without a rank or
   without the rank's stamp is no row. The rank is kept as the application holds it (the broker's field times 100),
   also below 0 and above 100. The broker's IV index and the stamp of its IV figures are kept beside it: the two stamps
   can lie sessions apart (2026-12-24).
4. **A day without a running backend** has no row, and nothing is filled in, carried on or interpolated. The broker's
   document keeps its last figure until the broker renews it, so the read at the next start keeps a missed day under
   its own day where it comes before that renewal. After it the day is a hole: a trading day between a symbol's first
   and last row that has none. The row of each daily read tells a day without a read from a symbol without a figure.
5. **A day on which no window shows a list** is kept as any other: the read does not depend on a window. Not kept on
   any day: a symbol put on a list after that day's read (it comes with the next), the lists of another source, and a
   day whose 16:45 and whose next start both missed the broker's renewal.
6. **The fake is read as the live broker; a replay is not read.** Every row has the mark of its source.
7. **Nothing on the wire,** so no figure in the health route. The record's state is one log line a read (counts, never
   a symbol or a list's name) and the tool of point 8.
8. **`tools/rank_days.py`** prints what is kept, from the state file, read-only: the reads, the rows of each day, the
   New York times of the stamps, the holes. Counts and times; the figures of one symbol with `--symbol`.
9. **VOL-09, STO-01 and STO-03 are worded for it** (section 4). VOL-09 stays a requirement of R3.
10. **How R3's daily record builds on it.** The daily moment (a New York time, a row a run, the read that is owed at a
    start, parts with a pause, the retry) is what R3's snapshot and its sweep of the open interest need; R3 lifts the
    schedule out of `s3t.analysis.ranks`, and the rank's read is its first job. The table is what R3 reads for the
    broker's rank over time, named as the broker's (VOL-04), beside the application's own rank (VOL-03); for RUT it is
    the only series. It stays in the state file, and the snapshot goes to Parquet (STO-03). The symbols are the same.

**As built, not in the plan, for the owner to know:**

- `read_at` is written as a TOML time, `read_at = 16:45:00`, without quotes: the configuration takes no text for a
  time.
- `Metrics.many` gives a symbol whose record of the day is held for the dividends, and whose latest record was never
  asked, that first record without a request. The plan made this a stop. Checked: in the application only the chain
  service takes a watch on the surface, and it asks for the latest record of every underlying it opens, so nothing
  reads the one without the other. The tools that watch a surface themselves run a backend of their own. No second
  look was built.
- A tool may not import `sqlite3` (a rule of the repository's tests), so the tool reads through `s3t.store.ranks.look`.
- A read that ends in an error of the state file is logged and tried again after `retry_s`.

**The one older test that changed:** `tests/api/test_health.py` states the schema version, 6 now.

No requirement is closed by it. `s3t.refdata.metrics`, the topics, the wire and the allow-list are as they were.

**WP-1.8Q (2026-12-26 and 27): the symbol's quote in the workbench's top line.** Built in one session on Opus 5.6, in the page
alone (plan, section 8, "From WP-1.8Q"). The owner asked for it at the look of WP-1.8, part 4. Three points were put to
the owner with the measured widths before the plan, **decided 2026-12-26 (owner), each as proposed** (1 to 3); the others
were approved with the plan the same day, each as proposed (4 to 11). **At the look on 2026-12-27 the owner changed the
arrangement of the figures (4 and 5):**

1. **The room: one row at laptop size, and a row of its own below 1024 px of width.** The words "(trade)" and "index"
   left the line for titles; the application's name stays. The bar is 38 px high at 1440 by 900 and 1024 by 600 as
   before, and 66 px at 800 by 560 (38 before), where the page scrolls. At 1024 the mark of a lost connection is cut
   ("Backend lost …"); its title and the status bar have it whole. Not taken: the name out of the line at 1024; one
   row at every size, without the name below 1440 and without Bid and Ask at 800.
2. **The source: a subscription of the topic `quotes`** of the one symbol, on the page. It wants three pairs, the quote,
   the trade and the summary. An open chain has the first two, so the feed holds one more (measured: 180 and 181 with SPX,
   83 and 84 with AAPL). Not taken: fields of the chain's head, which cost the same pair and a `make gen`.
3. **Last is the last trade,** as in a watchlist's row, and the change is counted from it. Until then the line showed the
   price that the chain computes with, which is the middle of bid and ask for a stock or an ETF. The title of Last
   names that price: "Last trade of AAPL, a stock. The chain computes with 200.13, the middle of bid and ask."
4. **The look: five figures in two lines, all alike.** Every label stands over its figure, the label at 10 px, the figure
   at 13 px, both at the right end of their column. The change has no colour, as in the lists (UI-06). **Changed at the
   look (2026-12-27, owner).** Built first after the owner's words of 2026-12-22: Last and IVR at 15 px with their labels
   beside them, the others at 11 px with their labels above. The distances were then uneven, and the one before IVR was
   too narrow (8 px, where the others had 24 to 52). The owner asked for two lines for every figure, tried on a branch
   beside the other, then for the right end instead of the left.
5. **Every figure has a place of fixed width:** 9 characters for a price ("25,004.28") and for the change, so that the
   columns are of one width, and 6 for the rank, which needs 3: it then stands as far from Ask as prices of six
   characters from one another (29 px, computed from the widths). A longer figure is cut there and is whole in its
   title, as in a list.
6. **An index has a dash for Bid and for Ask,** titled "SPX is an index: it has no bid and no ask". The feed sends two
   numbers for some, which are no prices (note B, section 5).
7. **What is not live is muted** (UI-05): the four figures of the stream together, by the rule of a list's row, and the
   title of Last says why. Two things differ from a row. An index is judged by its trade alone, since its quote is not
   shown. The rank is not muted: it is no value of the stream, and its title has its time.
8. **Until the first quote there are dashes,** titled "No quote yet", or with the backend's word for a symbol without data.
9. **It asks once the chain's head names the kind of the symbol.** So a symbol that the broker does not know asks for no
   pair, and the numbers of an index's quote are never shown for a moment. A hidden page gives the subscription up.
10. **The row of its own is a matter of the width alone:** a low window of 1024 px or more keeps the one row, where the
    other rules for small windows look at the height too. The chain's state goes to that row with the quote.
11. **WB-18 is new, and SUB-05 has a sentence more** (sections 4.13 and 4.3).

## 4. Requirements

### 4.1 General

| ID | Requirement | Release | Verify |
|---|---|---|---|
| GEN-01 | The backend sends no order and calls no broker endpoint that changes account state. The broker client has no code path for such calls. | R0 | R, T |
| GEN-02 | Broker secrets exist only in the backend's environment file. They never reach the browser, the logs, the stores or an MCP result. | R0 | T, R |
| GEN-03 | The account number is masked in logs and never sent to the browser; the app shows a nickname. | R0 | T |
| GEN-04 | Every feature declares the data tier it needs (T1, T2, T3). When the tier is absent the feature is hidden or shown as unavailable with the reason; it never fails silently. | R0 | T |
| GEN-05 | One implementation of pricing, IV, Greeks and forwards serves the chain, the payoff views, the simulations, the REST routes and the MCP tools. | R0 | R, T |
| GEN-06 | Every probability and risk number carries the name of its model and its assumptions, on screen and in tool results. | R1 | T, R |
| GEN-07 | The repository contains no market data and no credentials. Downloaded data directories and environment files are git-ignored. | R0 | R, T |
| GEN-08 | Machine-specific values (listen address, host name, paths to the stores, the T3 location) are configuration, not code. | R0 | R |
| GEN-09 | The broker is reached through one interface. Everything the application asks of a broker is listed in that interface, so another broker can be judged against it. Broker-specific keys and shapes stay inside the broker module (decided 2026-11-22, section 3). Broker-neutral design is the goal: a deviation needs a significant regression as its reason, written down where it is made (decided 2026-11-28, section 3, "The review of 2026-11-28"). | R0 | R |
| GEN-10 | All timestamps inside the backend, in the stores and on the wire are UTC instants. Conversion to a zone happens only at display. | R0 | T |
| GEN-11 | When the backend does not run on the live broker, the app says so everywhere: a permanent mark in the status bar and in the header of every screen, and in every MCP result. On the fake broker it reads "SYNTHETIC DATA"; on the replay broker "REPLAY" with the date of the recording. The choice of broker is configuration, live by default, and logged at start. Decided 2026-11-22 (owner, WP-0.3 review). Amended 2026-12-11 (owner, at the look of WP-1.7S S1 and S2): on the screens the mark stands in the status bar, which every screen window has, and no longer in the top line, where it said the same twice. | R0 | T |

### 4.2 Broker connection

| ID | Requirement | Release | Verify |
|---|---|---|---|
| BRK-01 | The backend authenticates with OAuth2 using a refresh token and renews the access token before it expires (15 minutes). | R0 | T |
| BRK-02 | The backend holds one DXLink session. It reconnects after a drop, resubscribes the full demand and reports the gap. | R0 | T |
| BRK-03 | A stalled stream (connected, no data for a configured time while the market is open) is detected and treated as a drop. | R0 | T |
| BRK-04 | REST calls respect the broker's rate limits: a limiter in the client, and exponential back-off on HTTP 429. | R0 | T |
| BRK-05 | A replay implementation of the broker interface serves a recorded session, for tests and for work outside market hours. | R0 | T |
| BRK-06 | The connection state (connected, resubscribing, stalled, gap) is published to the app and shown. | R0 | T |
| BRK-07 | The backend works with a grant of scope `read` only. | R0 | M |
| BRK-08 | The client reads: instruments and option chains, market metrics, quote tokens, candles, and for the account: positions, balances and transactions. | R0 (market), R5 (account) | T |
| BRK-09 | The state of the broker's connection for requests is published to the app and shown in the status bar: a state that every broker has (ready, retrying, refused) with the time since when and the last error; the configured request rate beside the requests of the last minute; a wait that the broker asked for. What is the broker's own of its session is shown as named text beside it: with Tastytrade the access token's state, the time from which the next request renews it, and its renewals. Decided 2026-11-22 (owner, WP-0.3 review); made neutral 2026-11-28 (GEN-09, section 3, "WP-1.3R, part 2"). | R0 | T |

### 4.3 Feed and subscriptions

| ID | Requirement | Release | Verify |
|---|---|---|---|
| SUB-01 | The rest of the backend reaches the stream only through the feed interface: declarative demand (the full wanted set with a priority), data as plain batches, connection state in the stream, and for each consumer what the feed does with its own pairs: which the budget cuts, which rest, which the connection does not hold yet. Reworded 2026-12-05 (WP-1.5R; owner): the consumer's own pairs added. | R0 | R, T |
| SUB-02 | The subscription manager is the only caller of subscribe and unsubscribe. It keeps the session inside the configured subscription limit (10,000 granted and a hard cap of 11,000 by default, decided 2026-11-23; 25,000 are published), 100 candle subscriptions and the change-rate limit, with a configured reserve. | R0 | T |
| SUB-03 | Demand has priority classes, the most important first: open positions and alerts, visible views, the recorder, background work. When the budget is short the classes give way from the end: background work is delayed first; then the recorder is reduced; then the views; open positions and alerts last. The consumer is told. Background work is not delayed without end: a piece of it that has waited for its time (15 minutes by default) is granted ahead of the recorder, and of the recorder alone. A day on which the recorder was reduced says so in its metadata: every time span in which it had fewer pairs than it asked for, with the pairs asked and granted. Its data can be bought again, as long as the gap is known. Whether the views come before the positions and alerts is a setting; they do not by default. Two kinds of pair are in no class and nobody is reduced for them: pairs that the feed holds after a release (SUB-04), which give way first, and pairs that rest. A pair rests when its consumer marked it as following a control that moves (a scroll, a date) and it has stood in the demand for less than a configured time (1 s by default); it is granted at once when the connection holds it already. A number whose quotes the budget cuts has no value and says so. Reworded 2026-12-04 (owner): the order of the classes, which was recorder, positions and alerts, views, background; the rest; the bound of the delay; the recorder's mark; the setting. | R0; the bound of the delay with R3, the setting with R5, the recorder's mark with the Recorder release | T |
| SUB-04 | A pair that left every demand stays subscribed for a hold (15 s by default) when its consumer asked for that at its registration, so that a view, a ticket or a list that comes back costs no subscription change and has its values without a wait for the broker. The feed holds such pairs for every consumer, at most a configured number (1,000 by default), the oldest going first, and never beyond the budget. A page that stays hidden for a configured time (10 s by default) gives up what it shows: its quotes, chain and ticket subscriptions end, their pairs go into the hold, and they are asked again when the page is shown. Reworded 2026-12-04 (WP-1.4D; owner): the hidden page added. | R1 | T |
| SUB-05 | A pair is subscribed when something shown or computed now needs it, and released when the need is over. A chain view asks the quotes of the rows in view of its open expirations; five strikes of each expiration whose row of the list is in view; open interest and volume of the rows while those columns are shown; the broker's Greeks of a row only where the own inversion fails. It states this again when it changes, on the same subscription. A ticket asks its own contracts, and the smile (a core of 12 strikes and the wings) of each expiration that a leg is in and of the two expirations around a date that is shown. Nothing is asked of an expiration that nothing shows or uses, and never a whole chain of a large root. The chain that the maximised payoff hides counts as shown: it keeps the view it stated, so that it comes back as it was (2026-12-16, owner; WP-1.7R, part 3a). A number is the same whatever else is open. The figures here and the times of SUB-03 and SUB-04 are where the work starts: they are settings, to be tuned when the screens are used. Reworded 2026-12-04 (WP-1.4D; owner); it was "a chain view subscribes by expiration and strike window, never a whole chain of a large root". Added 2026-12-19 (owner; section 3, "The scope of WP-1.8"; built with its part 2, on the fake broker): a watchlist asks the quote, the trade and the summary of its symbols while it is shown, of all of them, and nothing while it is closed; an entry that the application does not quote asks nothing. Added 2026-12-26 (owner; section 3, "WP-1.8Q"): the workbench asks the quote, the trade and the summary of its symbol while it is shown. | R1 | T |
| SUB-06 | Open interest is one figure a trading day: the feed publishes it once, before the session (06:30 New York, measured), and it stands still until the next day's. So it is collected once a day and kept: a value collected after the figure's turn (07:45 New York by default, a setting) serves every view until the next trading day's turn and is shown as the figure of that day; a value collected before it is the figure of the trading day before. It is never held as a standing subscription. It is collected for an expiration when that expiration is opened for the first time that day in a view that shows open interest, by a quick sweep of its contracts or together with other data that is read then. For the underlyings that are marked for it in a watchlist, the open interest of every expiration is collected by background work that sweeps at a bounded rate. A function that is known to ask many pairs (such a sweep, the view of a whole surface, the daily snapshot) runs with a time limit or in bounded batches and leaves nothing subscribed. Reworded 2026-12-04 (owner); it was "open interest is collected by a daily sweep and not held as a standing subscription". Reworded 2026-12-08 (owner): the day of a figure; it was "Open interest does not change during a day, so it is collected once a day and kept: a value that was collected serves every view for the rest of that day, and is never held as a standing subscription". | R1 for an opened expiration; R3 for the marked underlyings and the other functions | T |
| SUB-07 | The manager reports its use (per class and in total) to the app, and the pairs it holds after a release beside it. The health record has the same per consumer, with the consumer's hold, why released pairs went, and the pairs that rest. Reworded 2026-12-04 (WP-1.4D; owner): the health record's part added. | R0 | T |

To measure in R0: whether the cap counts symbols or symbol-event pairs. (Not measured, by
decision of 2026-11-27: section 3, "The live measurements". The budget counts pairs.)

State after WP-1.2 (2026-11-28): SUB-04 and SUB-05 are closed by tests on the synthetic market
(`tests/analysis/test_chain_service.py`, `tests/api/test_chain.py`), with the decisions of section 3,
"The chain package" (2026-11-28).

State on 2026-12-02: decided and not built, a demand that follows the need, with a hold and a
bounded pool of released pairs in the feed (section 3, "The subscription demand by need"). The
grace period of SUB-04 becomes the feed's hold. The rows of this table get their wording with the
package that builds it.

State after WP-1.4D, part 1 (2026-12-03): SUB-04 is the feed's and is closed by tests on the fake
broker (`tests/subs/test_released.py`, `tests/subs/test_feed_hold.py`, `tests/market/test_state.py`,
`tests/analysis/test_chain_service.py`, `tests/analysis/test_surface_service.py`,
`tests/api/test_chain.py`), with the decisions of section 3,
"WP-1.4D, part 1". SUB-03 and SUB-07 have their new wording for the held pairs. SUB-05 and SUB-06
get theirs with part 2. Not verified live.

State after WP-1.4D, part 2 (2026-12-04): the demand follows the need (section 3, "WP-1.4D,
part 2"), and the owner decided the details of both sessions of the part on 2026-12-04, as built.

**The wording, looked at by the owner on 2026-12-04, one requirement after the other:**

- **SUB-04, SUB-05 and SUB-07: agreed as proposed.** They are in the table above with that date.
  For SUB-05 the owner said that how the demand and the release work will likely need tuning
  when the screens are used, and that the figures are good to start with.
- **SUB-03: the order of its classes was changed and decided, and its four details after it**
  (section 3, "The order of the priority classes"). It is in the table above with that date,
  and the order is built.
- **SUB-06: decided in its substance, and other than proposed** (section 3, "Open interest once
  a day"). The wording written from that decision, and its details, were agreed by the owner the
  same day; it is in the table above. Built for an opened expiration on 2026-12-05 (below).

**Closed 2026-12-04, on the fake broker, not verified live:**

- **SUB-04** by `tests/subs/test_released.py`, `test_feed_hold.py`, `tests/api/test_page.py` and
  `test_channel.py`, and in three browsers by `frontend/e2e/live.spec.ts` (a page that says it is
  hidden).
- **SUB-05** by `tests/analysis/test_chain_service.py`, `test_ticket_needs.py`,
  `test_surface_service.py`, `test_independence.py` and `tests/api/test_chain.py`; **for a
  watchlist since WP-1.8, part 2 (2026-12-19)** by `tests/api/test_quotes.py`, on the fake's lists:
  three pairs for each entry that is quoted while the list is shown; none in the demand when it is
  closed, and none at the server after the feed's hold; two windows with one symbol hold it once;
  a future, an option, a crypto pair and an entry without a kind ask for nothing, no pair and no
  read of an instrument; the metrics of 100 entries are two requests and no pair; a hidden page
  gives the pairs up. On the fake broker only. Two notes:
  - The page that states its rows in view is built (WP-1.5 part 1, 2026-12-04): the chain of the
    workbench states its windows, its list rows and `extras` with a `Change` of its
    subscription, seen in three browsers on the fake broker (`frontend/e2e/chain.spec.ts`).
  - **A margin of rows beyond the view, as a setting** (owner, 2026-12-04, after the first look
    at the chain): asked for, not built. It adds to "the rows in view" here, where the broker
    has subscriptions to spare (section 3, "WP-1.5, part 1", "The owner's look").
  - **Tuning may be needed later, for how the screens feel** (owner, 2026-12-04): the rest of
    1 s, the hold of 15 s, the hidden time of 10 s, the bound of 1,000 held pairs, the five
    strikes of a row, the core and the wings of a smile, the 40 rows of the list. All are
    settings but the five strikes, which is a constant of `s3t.analysis.surface`.
  - Its words on open interest say what is built: asked with the volume while the columns are
    shown. SUB-06 as decided the same day replaces that for the open interest, once built.
- **SUB-07** by `tests/api/test_health.py` and `test_status.py`.
- **SUB-03, for what exists:** the order of the classes and who gives way by
  `tests/subs/test_budget.py` and `test_feed.py`; the pairs that rest by `test_feed_rest.py`;
  the held pairs by `test_feed_hold.py`; the number without a value by
  `tests/analysis/test_independence.py`. Three of its sentences wait for what they speak of,
  and are not built: the bound on the delay of background work (R3), the setting that puts the
  views first (R5), the recorder's mark (the Recorder release).

**SUB-06, for an opened expiration: built 2026-12-05 (WP-1.5, part 2), on the fake broker.** By
`tests/analysis/test_interest.py`, `tests/store/test_interest.py` and
`tests/api/test_chain.py`: an opened expiration with the columns shown is swept once, in batches;
nothing of the sweep stays subscribed or held; a second opening and a restart sweep nothing; a
value collected before the open is collected again after it; a contract without an answer is let
go. A view asks the trade of its rows alone while the columns are shown: SUB-05's words on open
interest are replaced by this. Not verified live, and the rule of the day waits for the live
check (section 3, "WP-1.5, part 2"). **It is closed for R1 (2026-12-05):** the screen of that part
shows the column, the day its figures are of and "being collected" while a sweep runs
(`frontend/e2e/marks.spec.ts`; seen by the owner on the fake broker). The marked underlyings and
the other functions come with R3. **The rule of the day from the live check, 2026-12-08** (section 3, "The backend
session, second half"): the figure of a trading day from 07:45 New York, and a value of the day of
its figure; "a value collected before the open is collected again after it" is replaced. By
`tests/analysis/test_interest.py`, `tests/broker/test_fake_stream.py` and, in three browsers,
`frontend/e2e/marks.spec.ts` (a summary that states a later day than its figure), on the fake broker.

### 4.4 Market state and instruments

| ID | Requirement | Release | Verify |
|---|---|---|---|
| MKT-01 | The instrument model covers stocks, ETFs, indexes and their options, and is shaped to take futures and futures options: per-expiry underlying, exercise style, settlement type, settlement instant, multiplier, tick rules. | R0 | T, R |
| MKT-02 | The backend keeps the latest value per symbol and event type in memory, with the receipt time. | R0 | T |
| MKT-03 | Changed symbols are flushed to the app at the feed's aggregation period. A flush sends only the rows that changed. | R0 | T |
| MKT-04 | Own IV and Greeks are recomputed for changed contracts in each flush, as one array operation. | R1 | T, M |
| MKT-05 | An index has no usable quote: its price comes from trades, and its forward from put-call parity. | R1 | T |
| MKT-06 | A quote is marked stale when it is older than a configured age, and stale values are shown as such. | R1 | T |
| MKT-07 | A missing bid or ask is carried as missing, never as zero, through the wire format. | R0 | T |

State after WP-1.2 (2026-11-28): MKT-04 to MKT-06 are closed by tests on the synthetic market, and
MKT-04's measurement is PRF-03 (`docs/measurements.md`). Not verified live: the age of a real quote
(MKT-06), a real index without a trade (MKT-05).

State after WP-1.5 part 2 (2026-12-05): the chain shows a stale value as such (MKT-06): a stale
side muted on the stale tint, a row whose sides are all stale as a whole, the word and the age in
the title of the cell and in the legend. Tested on a made-up chain (`frontend/e2e/marks.spec.ts`);
the fake market makes no stale quote, so it was not seen on a market.

### 4.5 Reference data and time

| ID | Requirement | Release | Verify |
|---|---|---|---|
| REF-01 | A continuous rate curve is built from SOFR and Treasury yields downloaded from FRED without a key; a flat configured rate is the fallback, and the app shows which is in use. | R0 | T |
| REF-02 | Dividends are discrete: the broker's last ex-date and amount, repeated by the payment frequency, which is configured (reworded 2026-11-27: the broker states the last dividend, not the next, and no frequency; section 3, "The surface package"). | R1 | T |
| REF-03 | Earnings and ex-dividend dates come from the broker's market metrics. | R1 | T |
| REF-04 | Sessions (overnight, early, regular, late), holidays and early closes come from an exchange calendar, per instrument class. | R0 | T |
| REF-05 | Time to expiry is calendar time to the contract's settlement instant, in a 365-day year. | R0 | T |
| REF-06 | Zone offsets are taken per instant from the time-zone database, so each region's own daylight-saving dates apply. | R2 | T |

State after WP-1.2 (2026-11-28): REF-03 is closed by tests: the earnings date and the ex-dividend
dates of the chain come from the market metrics, read once a day (`s3t.refdata.metrics`).

Decided 2026-12-06 (owner, with the details of WP-1.4T; until then both were stated in docstrings
of the code only, and built so):

- **How the rate curve is read (REF-01).** Its knots are continuous rates per 365-day year at
  tenors in calendar days. The rate for a time of tau years is read at tau times 365 days:
  linear between the knots, and flat beyond the first and the last. The discount factor is
  e^(-r(tau) tau) (`s3t.pricing.rates.RateCurve`).
- **The time to a dividend (REF-02, PRC-02).** It is the whole days from the New York date of
  the data to the ex-date, over 365. No time of day enters it. The present value of a dividend
  is its cash times e^(-r t) at the one rate of the expiration (4.6).

The reference market of WP-1.4T holds both: the discount factor of six expirations on a curve
that is not flat agrees to a relative 1e-12, and so do a stock's model forward and its grid
across an ex-date within their stated tolerances. Not tested there: a time beyond the first or
the last knot (the six expirations lie between 20 and 130 days), and an ex-date on today or on
the expiration date.

### 4.6 Pricing core

The conventions are those of the product definition, section 11.1.

| ID | Requirement | Release | Verify |
|---|---|---|---|
| PRC-01 | `pricing` is a pure library: no I/O, no global state, array inputs and outputs. | R0 | R |
| PRC-02 | It provides price, IV inversion, delta, gamma, theta, vega, rho, vanna, charm and volga for European options under Black-Scholes with discrete dividends and under Black-76. | R0 | T |
| PRC-03 | Code taken from `volcalc`, `backtester` and `tt` records its source repository and commit, and its tests are ported with it. | R0 | R |
| PRC-04 | Units inside are raw; the service layer converts to trader units: theta per calendar day, vega per volatility point, dollars per position. | R0 | T |
| PRC-05 | The forward per expiry comes from put-call parity over quoted strikes. | R1 | T |
| PRC-06 | A volatility surface is fitted per snapshot: SVI per expiry, free-gamma SSVI as fallback for thin expiries, with a check for butterfly arbitrage and a fit status per slice. | R1 | T |
| PRC-07 | The surface gives a risk-neutral density and cumulative probability per expiry in closed form. | R1 | T |
| PRC-08 | Payoff, breakevens, maximum profit and maximum loss are computed for any ticket, including stock legs and legs of several expirations, with the first expiry as horizon. A stock leg is paid the dividends that go ex up to the horizon, and short stock owes them. Unlimited profit or loss is reported as such, not as a number. Reworded 2026-12-05 (WP-1.5R; owner): the dividends of stock added. | R1 | T |
| PRC-09 | A P/L grid over price and date is computed for a ticket in one call. | R1 | T, M |
| PRC-10 | In-the-money values of American options use the European formula plus the assignment flag until an American pricer exists; the app says so where it matters. | R1 | R |
| PRC-11 | Buying power is a Reg-T estimate from the margin model taken from `backtester`, labelled as an estimate. | R1 | T |
| PRC-12 | A platform mode holds the conventions of the Tastytrade replicas and is used by nothing else. | R1 | T |
| PRC-13 | Own Greeks are used everywhere; the broker's are a cross-check and the fallback when the own inversion fails, and a fallback value is marked. | R1 | T |

State after WP-1.2 (2026-11-28): PRC-13 is closed for the chain by tests (the source of each
side's Greeks is on the wire). The cross-check of the units against Tastytrade's chain is WP-1.9.

State after WP-1.3 (2026-11-28): PRC-08 and PRC-09 are closed by tests (hand-computed cases to the
cent for one expiration; the model's own values for several). PRC-10 is closed by review: the
ticket carries the mark, and the frontend has to show it (WP-1.6). PRC-11 is closed by the ported
tests and hand-computed cases; the figures are not compared with the platform. PRC-13 holds for
the ticket's legs too: they are the chain's. On the synthetic market only.

Decided 2026-11-22 (WP-0.2, reviewed with the owner):

- **Discrete dividends (PRC-02)** use `volcalc`'s escrowed model: F = (S − PV(div)) e^{rτ},
  priced with Black-76 on that forward. It applies to stock and ETF options wherever the
  forward is built from the spot and the dividend schedule. A continuous yield was rejected:
  it is wrong around the ex-dates that fall inside short options. Early exercise waits for
  the American pricer (plan, section 8).
- **What the Greeks hold fixed.** The spot Greeks follow by the chain rule and hold the spot
  fixed while time passes, so theta and charm include the carry, as platforms show them for
  equity options. The Black-76 Greeks (indexes on the parity forward, futures options) hold
  the forward fixed.
- **One rate** discounts the strike and the dividends.
- **Raw units (PRC-04).** Values are per unit of the underlying. Theta and charm are per year of
  the calendar clock. Vega, vanna and volga are per unit of σ, rho per unit of r. The list is in
  `s3t/pricing/__init__.py`.
- **Trader units per position (PRC-04)**, in `s3t/analysis/units.py`: multiplier times signed
  quantity. Value in dollars; delta in share equivalents; gamma per one-dollar move; theta
  and charm per calendar day; vega, vanna and rho per point; volga per volatility point
  squared. A key without a defined unit is refused.
- **Trader units per contract**, for the option chain (WP-1.2, WP-1.5): the same conversion
  with multiplier and quantity 1. Delta as a fraction (0.30); theta per share in dollars a
  calendar day; vega per share in dollars a vol point. To be checked against Tastytrade's
  chain at the R1 acceptance (WP-1.9).
- **PRC-01 and logging.** The standard-library logger is allowed in `pricing`. It does no I/O
  without a handler, and only the application attaches one. The ported solver keeps its
  three log lines. The service layer that runs it on every flush (WP-1.2) limits a repeated
  warning.
- **The rate download is not in `pricing`.** The FRED download and the stored rate history
  belong to `refdata` (WP-0.6, REF-01); `pricing` has the conversions and the curve only. The
  architecture note's extraction table was corrected to match.
- **The independent cross-check (QA-01, plan 3.4)** is mpmath at 40 digits, a development
  dependency. The reference prices are written fresh in mpmath, and every reference Greek is
  mpmath's numerical derivative of that price. It replaces `volcalc`'s py-vollib, which brings
  numba and pandas.

### 4.7 Probability and risk

The numbers and their stages are those of the product definition, section 6.4.

| ID | Requirement | Release | Verify |
|---|---|---|---|
| PRB-01 | POP is offered from two models through one switch: market-implied (from the fitted smile) first, platform replica second. POP is the leading number on the ticket. | R1 | T |
| PRB-02 | The platform replica of POP matches the `tt` capture set as well as the replica in `tt` does: the port gives the same value as `tt_replica.py` for every capture, and holds the threshold of the replica's own test (version 0.1: within rounding in 93 % of the captures whose IV was read from the screen; measured 132 of 139). Reworded 2026-11-29 (section 3, "WP-1.4, part 1"): until then it named 86 of 87 captures, an earlier count. | R1 | T |
| PRB-03 | The platform replicas of P50 and CVaR stay within the tolerances of the replica's own test on the capture set (version 0.1: P50 rms at most 2.3 points and 85 % within 3; CVaR rms at most 17 % and 80 % within 20 %; every value at the maximum loss within 3 dollars), and give the same values as `tt_replica.py` from the same seed. Reworded 2026-11-29 (section 3, "WP-1.4, part 1"). | R1 | T |
| PRB-04 | Numbers at one date (POP, expected P/L, CVaR at expiry under the own model) are integrals over the distribution, not simulations. | R1 | T |
| PRB-05 | Probability of touch is given per short strike and breakeven, closed form, with the strike's own IV. | R1 | T |
| PRB-06 | The early-assignment flag has three states with the dollars at stake. No percentage is shown. | R1 | T |
| PRB-07 | Path numbers (reaching 25, 50 or 75% of maximum profit before the management date; the outcome mix with the mean result per outcome) come from a simulation whose path count is a setting, default 20,000. | R1b | T, M |
| PRB-08 | The management date and targets default by strategy class as in section 6.4. "Loss limit first" appears only when the user has set a loss limit. | R1b | T |
| PRB-09 | A simulation is seeded: the same inputs give the same result, and two tickets compared side by side share their random numbers. | R1b | T |
| PRB-10 | The sampling error of a simulated number is estimated and shown when it exceeds a configured size. | R1b | T |
| PRB-11 | The stress grid revalues the ticket fully over fixed price points with volatility shifts tied to the price move, and reports the worst loss. | R1b | T |
| PRB-12 | What-if keeps each contract's IV and applies one volatility shift; with several expirations the shift can be set per expiration. | R1 | T, S |
| PRB-13 | A number listed as "not shown" in section 6.4 is not computed for display under any setting. | R1 | R |
| PRB-15 | The probability of the underlying being below or above a given price is available at each expiration, from the selected model, and at any earlier date, from the surface interpolated in time. | R1 | T |
| PRB-14 | A stage b number is released only with a recorded validation against the T3 store: reliability curve, Brier score and PIT test, split by volatility regime. | R7b | M, R |

State after WP-1.3 (2026-11-28): PRB-12 is closed for the backend by tests: one shift for all
contracts, or one per expiration. Its side-by-side check (S) is WP-1.9's.

State after WP-1.7R, part 2 (2026-12-14; section 3, "WP-1.7R, part 2"): the floor of a shifted IV
is said by the grid's answer, for each expiration with a leg that is held there (by tests). The
page says it since part 3a (2026-12-16).

State after WP-1.4 (2026-12-01): PRB-02 and PRB-03 were closed by part 1 (the port against the
captures). Part 2 closes for the backend, by tests: PRB-01 (two models in one list, the
market-implied one first; the switch itself is the app's, WP-1.6), PRB-04 (the sums against an
independent integration), PRB-05 (touch against a simulation), PRB-06 (the flag, three states
and the dollars), PRB-13 (a reason in place of every number that is not shown; no kind for what
is never shown) and PRB-15 (below a price at an expiration from either model, at an earlier
date from the surface). On the synthetic market and on given marks; the fit behind them was
studied on recordings of SPY and AMD of one day. Not verified: live, on a page, or beside the
platform's screen (WP-1.9).

### 4.8 Candles and the time model

| ID | Requirement | Release | Verify |
|---|---|---|---|
| CND-01 | Offered resolutions: 1, 5, 15 and 30 minutes, 1 and 4 hours, 1 day. Weekly and monthly later. | R2 | T |
| CND-02 | Intraday candles cover the 24-hour feed. Each bar carries its session, taken from the exchange clock. | R2 | T |
| CND-03 | **Bar building rule:** when the broker's bars of a resolution do not start at the regular open, the backend builds that resolution from the finest aligned broker bars. Today that is 1 hour and 4 hours, built from 30-minute bars. Broker bars are used as they are where they align. | R2 | T |
| CND-04 | A built bar is marked as built, and its values equal the aggregation of its source bars (open of the first, high and low over all, close of the last, volume summed). | R2 | T |
| CND-05 | A daily bar's instant is the regular open of its session. | R2 | T |
| CND-06 | The backend keeps the intraday bars it has downloaded (a candle cache, T2), so the history of a symbol grows with use beyond the broker's depth. | R2 | T |
| CND-07 | Where the T3 underlying store has a symbol, history beyond the broker's depth is read from it. | R2 | T |
| CND-08 | A bar whose range is implausible against its neighbours is flagged as suspect; the chart can hide or mark suspect bars. The rule and its threshold are configuration. | R2 | T |
| CND-09 | Live candles are sent as last-bar updates and new bars on the `candles` topic, within the 100 candle subscriptions of the session. | R2 | T |
| CND-10 | Whitespace times for the future are generated by the backend from the session calendar, including holidays and early closes. | R2 | T |
| CND-11 | The daily candle's implied-volatility value is stored as a series per underlying, with its gaps as gaps. | R3 | T |

Measured depth of broker candles (SPY): 1 minute about 6 trading days, 5 minutes about 28
trading days, 15 and 30 minutes about 90 days, 1 and 4 hours about 9 months, daily since 1995.
Bars built from 30-minute bars therefore reach back 90 days on broker data alone.

Open detail: whether built bars are also cut at the regular close, so that no bar straddles
16:00.

### 4.9 Storage

| ID | Requirement | Release | Verify |
|---|---|---|---|
| STO-01 | Application state lives in one SQLite file in WAL mode: login, settings, tickets, watchlists, drawings, range templates, alerts, instrument cache, the broker's IV rank by day (2026-12-25, WP-1.8H). | R0 | T |
| STO-02 | The schema changes only through numbered migration files, applied at start-up, with the version recorded. | R0 | T |
| STO-03 | Recorded series are Parquet files partitioned by date and underlying. Files written during the day are compacted into one per day after the close. The broker's IV rank by day (VOL-09) is no such series: a row a symbol and a day in the state file, copied with it (STO-07) (2026-12-25, WP-1.8H). | R3 | T |
| STO-04 | The T3 store and the `volcalc` lake are read-only and optional; their paths are configuration. | R3 | T, R |
| STO-05 | A ticket is stored in the backend and addressed by id. Saving a ticket stores a context snapshot with it: underlying price, IV figures, the legs' quotes and Greeks, the time. | R1 | T |
| STO-06 | Drawings are stored per symbol with anchors as UTC instants and prices, in a versioned record. | R2 | T |
| STO-07 | A consistent copy of the state file can be taken while the backend runs. | R0 | T |
| STO-08 | The IV-history set is one compact Parquet file per root, derived from the lake's surfaces: at-the-money IV at fixed maturities, model-free IV, skew measures and realised-volatility windows, per day and per intraday snapshot. | R3 | T |

Decided 2026-11-25 (owner, WP-0.6 review):

- **STO-07** was reworded. Until then it read "The state file can be backed up by copying while the
  backend runs." A plain copy of a SQLite file in WAL mode is not a backup: the newest transactions
  are in the file beside it, and the file can change while it is copied (sqlite.org, "How To
  Corrupt An SQLite Database File" and "SQLite Backup API"; search excerpts). A test shows a plain
  copy that lacks them.
- **STO-01** is closed for the file, its mode and the rule that nothing else opens a SQLite file.
  The tables it lists come with their packages. **The watchlists since WP-1.8, part 2
  (2026-12-19):** migration 0005 brings `watchlist`, `watchlist_entry` and `symbol_seen`; a state
  file of version 4 with rows opens at version 5 and keeps them (STO-02), and a copy taken while
  the store runs holds the lists (STO-07): `tests/store/test_watchlists.py`.

State after WP-1.3 (2026-11-28): STO-05 is closed by tests. Migration 0003 brings the tables
`ticket` and `saved_ticket`.

### 4.10 API and transport

| ID | Requirement | Release | Verify |
|---|---|---|---|
| API-01 | Each service is a plain function with typed input and output. REST routes and MCP tools are thin wrappers over the same functions. | R0 | R, T |
| API-02 | TypeScript types for REST are generated from the OpenAPI schema; hand-written copies are not allowed. | R0 | T |
| API-03 | Live data uses one WebSocket. The client subscribes to topics; the server sends a snapshot, then changes. After a reconnect the client resends its topics and gets fresh snapshots. | R0 | T |
| API-04 | WebSocket messages are defined in `.proto` files with generated code on both sides. A development switch sends the same messages as readable JSON. | R0 | T |
| API-05 | Topics: `chain`, `quotes`, `ticket`, `selection`, `watchlists`, `candles`, `status`; later `positions`, `alerts`. `selection` was added at WP-1.3 for API-07 (decided 2026-11-28). `watchlists` was added at WP-1.8, part 2, so that every window hears of an edit of a list (decided 2026-12-19, owner). | R0 to R6 | T |
| API-06 | Bulk snapshots (candle history, a whole expiry) travel as Arrow over REST. | R1 | T |
| API-07 | The selected symbol and ticket are shared through the backend, so several windows follow each other. Every window follows the shared symbol and its ticket unless it is unlinked; an unlinked window keeps its own symbol and its own ticket, neither follows them nor writes the selection, by a choice or by an edit. A symbol chosen without a ticket brings the ticket selected last for it. Reworded 2026-12-19 (owner; section 3, "The scope of WP-1.8"); the first sentence was the whole. Reworded 2026-12-20 (owner; section 3, "WP-1.8, part 3b, the brainstorm"): the ticket of an unlinked window, and the ticket of a chosen symbol. | R1 | T |
| API-08 | The message layer does not depend on the carrier, so the WebSocket can be replaced later. | R0 | R |

### 4.11 Security and deployment

| ID | Requirement | Release | Verify |
|---|---|---|---|
| SEC-01 | One user. The password is stored as an argon2 hash. A session is a cookie with HttpOnly and SameSite=Strict. It ends a configured time after its last use, and a use is a touch of a page by the person, which the page reports: a page that is open and not touched is logged out, whatever it shows (decided 2026-11-29, section 3, "WP-1.3R, part 3"). | R0 | T |
| SEC-02 | Every REST route, the WebSocket and the MCP endpoint require authentication. The WebSocket also checks the origin. | R0 | T |
| SEC-03 | The backend listens on one configured address, never on all interfaces. | R0 | T |
| SEC-04 | MCP uses its own bearer token, separate from the browser session, and can be revoked without changing the password. | R4 | T |
| SEC-05 | Logs redact tokens. | R0 | T |
| SEC-06 | The backend runs on macOS (development) and Linux (target) as an ordinary user process or system service, without a container. | R0 | M |
| SEC-07 | The backend serves the built frontend itself. | R0 | T |
| SEC-08 | A health route reports broker connection, stream state, subscription use, store versions and the reference data in use. | R0 | T |

State after WP-0.7 (2026-11-25):

- **SEC-06** is measured on macOS only (`docs/measurements.md`). Linux was not run.
- **API-05** is closed for `status` and `quotes`; for `chain` since WP-1.2 (2026-11-28); for
  `ticket` and `selection` since WP-1.3 (2026-11-28); for `watchlists` since WP-1.8, part 2
  (2026-12-19). **API-06** is closed for a whole expiration
  since WP-1.2; candle history follows in R2.
- **API-07** is closed for the backend since WP-1.3 by tests: two connections follow one
  selection and one ticket. The windows of the app follow with WP-1.6 and WP-1.8. Since WP-1.8,
  part 2 (2026-12-19) a symbol that the broker does not know is not selected and moves no window,
  and every way of selecting a ticket works whatever the broker says
  (`tests/api/test_ticket.py`). **Closed for the app since WP-1.8, part 3 (2026-12-20)** by
  `frontend/e2e/windows.spec.ts` in the three engines, with two and three windows: a symbol chosen and a
  ticket clicked in one are shown by every linked window, and an unlinked one neither follows nor
  writes the selection, by a choice or by an edit; and by `src/lib/following.test.ts`. On the fake
  broker. **Open again for the app on 2026-12-20** (section 3, "WP-1.8, part 3b, the brainstorm"), and
  **closed again by the build of part 3b (2026-12-21)**. In `frontend/e2e/windows.spec.ts`, in the
  three engines, with two and three windows: an unlinked window keeps its own ticket while another of
  its symbol is selected elsewhere, and its Clear, New, Copy and choice of a symbol move nobody. A
  linked window follows the selection's ticket, and comes back to a symbol with the ticket selected
  last there, not the newest. Also by `src/lib/ticket/working.test.ts` and `src/lib/following.test.ts`,
  and in the backend by `tests/analysis/test_ticket_service.py` and `tests/api/test_ticket.py` (the
  ticket selected last for each symbol: per source, kept over a restart, at most 500 symbols). On the
  fake broker.
- **SEC-02**: the login and the files of the built frontend are public, as they must be (decided
  2026-11-27, section 3).

### 4.12 Frontend, general

| ID | Requirement | Release | Verify |
|---|---|---|---|
| UI-01 | Each screen has an address (hash route) and can run in its own browser window. The address carries the parameters of its screen, and a window builds the screen of its address and no other (2026-11-29, section 3, "WP-1.3R, part 3"). A window that is opened or loaded again shows the symbol of its address and moves no other window; without one it shows the shared symbol. That a window is unlinked is in its address. Added 2026-12-19 (owner; section 3, "The scope of WP-1.8"). | R1 | T |
| UI-02 | A ticket is addressed by its id in the URL (`ticket=ID`). In a linked window such an address opens the ticket with its symbol once and selects it; then the window follows as any other, and the id leaves the address. An unlinked window keeps the id of the ticket it shows in its address, so that a reload finds it again. Reworded 2026-12-19 (owner; section 3, "The scope of WP-1.8"); it was "A ticket is addressed by id in the URL; any screen can open it". Reworded 2026-12-20 (owner; section 3, "WP-1.8, part 3b, the brainstorm"): the unlinked window. | R1 | T |
| UI-03 | One WebSocket client module, one store per topic. | R0 | R |
| UI-04 | The app works in current Chromium, Firefox and WebKit browsers on a laptop. Phone layouts are later. | R1 | T |
| UI-05 | Loss of the connection is visible on every screen, and live values are marked stale until it returns. A value is live only while the subscription that brought it is current: not after the backend ended it, and not while it waits for its snapshot (2026-11-29, section 3, "WP-1.3R, part 3"). | R0 | T |
| UI-06 | Colours come from the design tokens of the backtester viewer; a side is shown by colour and sign, not by words alone, and never by colour alone. | R1 | R |
| UI-07 | Numbers use tabular figures and fixed decimals per column. A number is rounded by its size, the half up, and its sign put on after it, in one place for the whole page (decided 2026-12-17, section 3, "WP-1.7R, part 3b"). | R1 | R |
| UI-08 | At laptop size the window does not scroll: the top bars and the status bar stay in place and each area that can overflow scrolls on its own. Below a stated width the areas stack and the page scrolls as a whole. | R1 | T |
| UI-09 | Pop-ups and menus are drawn above the scrolling areas and are never cut off by them. | R1 | T |
| UI-10 | Gaps between panels and margins at the window edges are small and come from one spacing scale. | R1 | R |
| UI-11 | Instructions and explanations open from an information icon in the header of their panel, one component used everywhere. A legend needed to read a view stays visible and follows the view (graph or table). Amended 2026-12-11 (owner): a panel without a title has the icon in its first row (built 2026-12-11 for the chain and the payoff, WP-1.7S S1 and S2, and for the ticket and the probabilities, S3); the legend of the payoff graph's lines is shown in its pointer window with the values it explains and behind its icon (built 2026-12-12, WP-1.7S S4), and the table keeps its legend line (built 2026-12-13, WP-1.7 part B) (implementation plan, section 8, "From the session on vertical space" and "From WP-1.7S, S4 and S5"). | R1 | T, R |
| UI-12 | A time is shown by default in the exchange time of its instrument. The user can choose local time, UTC or a time zone by its name instead, and every time says its zone. Times are compared as instants, never as written. Decided 2026-11-27 (owner, WP-0.8 review). | R0 | T |

State after WP-1.8, part 3 (2026-12-20), on the fake broker, in the three engines:

- **UI-01** is met. The screens, their addresses and their windows by `frontend/e2e/shell.spec.ts`; the
  symbol of an address at the opening and after a reload, that it moves no other window, the shared
  symbol where an address has none, and `link=off` by `frontend/e2e/windows.spec.ts`.
- **UI-02** is met by the same spec: the ticket of an address with its symbol, once, selected in a
  linked window and not in an unlinked one, and a ticket that is gone. **Open again on 2026-12-20**
  (section 3, "WP-1.8, part 3b, the brainstorm"), and **closed again by the build of part 3b
  (2026-12-21)** in the same spec. An unlinked window keeps the id of its ticket in its address, also
  after Clear, Copy and a choice of a symbol. A reload finds that ticket again, also beside another
  one that is selected. Linked again, the id leaves. An address whose ticket is gone leaves the window
  with no ticket and a word.
- **SUB-04 for a window that follows while it is hidden** by the same spec: no subscription and no
  request until it is shown, and then none for the symbol it has left.

State after WP-1.8, part 5 (2026-12-23), on the fake broker:

- **UI-04 is closed.** The whole browser suite passes in Chromium, Firefox and WebKit: 758 passed and 1 skipped by its own rule, none run again. The
  engines are Playwright's; Safari itself is looked at in WP-1.9.
- **UI-01 holds for the screen "Watchlists"** (`frontend/e2e/watchlists.spec.ts`): the list of its address
  at the opening and after a reload, and in a window of its own.

### 4.13 Trade workbench

The layout is that of the product definition, section 6.3.

| ID | Requirement | Release | Verify |
|---|---|---|---|
| WB-01 | The option chain lists all strikes of an expiration in a virtual grid; several expirations can be open; the chain opens at the expiration nearest 45 DTE. It fills the height of the window and scrolls inside its panel, with its header, the row of the open expiration and the column titles staying in view, and it opens with the at-the-money line in view. | R1 | T |
| WB-02 | Default columns are delta, bid and ask per side with strike and IV in the middle. Dragging the divider reveals open interest, volume, theta and gamma, in that order. | R1 | T |
| WB-03 | The at-the-money position is a line between two rows; the expected range is a tint on the strike and IV cells. Instructions and the legend open from one information icon and take no permanent space. | R1 | T |
| WB-04 | A click on a bid sells one contract and on an ask buys one. The quantity mark opens a control to raise, lower or remove, in the chain and in the ticket. In the chain the place of the mark opens it also where there is no leg, at 0, and the control steps through zero from bought to sold (amended 2026-12-05, owner). | R1 | T |
| WB-05 | A ticket row shows signed quantity, expiration, strike, type, delta, theta, bid, mid and ask. The ticket shows its totals: price at natural and mid, maximum profit and loss, breakevens, buying power, extrinsic value and position Greeks. All breakevens are shown, however many: two to a row, never broken across lines, with the box widening and the type size shrinking as needed. Amended 2026-12-11 (owner): the breakevens move to the payoff panel's second row of controls, with the expected move; the type shrinks, and beyond what fits "+n" with the whole list in its title (built 2026-12-11, WP-1.7S S2; they left the ticket in S3). The ticket's figures are two rows: money (maximum profit and loss, buying power, extrinsic value, P/L now) and a compact row of lower boxes, a label over its value (the model's POP, CVaR and third number, each tagged with its model, then the position Greeks) (built 2026-12-11, WP-1.7S S3; boxes at the owner's look) (implementation plan, section 8, "From the session on vertical space" and "From WP-1.7S, S3"). | R1 | T |
| WB-06 | A ticket can mix expirations. | R1 | T |
| WB-07 | The payoff panel shows a graph and a table over price and date, with date and volatility controls, and can be maximised to carry the ticket and probability figures. | R1 | T, S |
| WB-08 | Earnings and ex-dividend dates that fall before an expiration are shown on that expiration and on the ticket. | R1 | T |
| WB-09 | A ticket has one name, generated from strategy, symbol and expiration until the user edits it, with a way back to the generated name. Save stores the ticket under its name; Load lists the saved tickets of the symbol and reopens one. The symbol's working tickets are listed with them, told apart by their legs, and can be shown, copied and deleted; New and Clear start an empty one. The symbol box finds a symbol: the application's own lists and the symbols seen first, the broker's matches under them. Watchlists are opened and chosen from the symbol box, and created and edited on a screen of their own. A row shows last, the change in percent, bid, ask, the broker's IV rank and the next earnings date; of an index it shows no bid and no ask, as the top line (WB-18; 2026-12-27, owner). A list of the broker's can be copied into an own one; nothing is written to the broker. An entry that the application does not quote stays as a muted row. Reworded 2026-12-19 (owner; section 3, "The scope of WP-1.8"); of watchlists it said "can be created and edited". Reworded 2026-12-20 (owner; section 3, "WP-1.8, part 3b, the brainstorm"): the working tickets of a symbol. | R1 | T |
| WB-10 | Changing a leg, the date, the volatility shift or the model updates the panel without a full reload; the browser interpolates the grid between requests. | R1 | T, M |
| WB-11 | Payoff values agree with OptionStrat for the same legs and inputs within a stated tolerance, on a checklist of structures. **The tolerance, decided 2026-12-31 (owner):** at expiry to the cent for the same entry prices; before expiry within 2 % of the structure's larger of maximum profit and maximum loss, where the two tools' IVs are within half a point. Met at expiry (eight structures, 2026-11-29 and 2026-12-30). On live quotes (2026-12-30) met before expiry for a credit spread and an iron condor of SPY, at the edge for a calendar of puts now, and **not met for that calendar at its first expiration below the money,** where the application puts the loss beyond the debit (the later put is valued by the European formula). **Open** until that is mended or decided as a stated limit (decided 2026-12-31, owner; `docs/acceptance/R1.md`, 3.3, 3.6 and 3.8). | R1 | S |
| WB-12 | The limit price is editable by typing and by one-cent steps. Untouched, it follows the market mid of the new legs. An entered value stays fixed, is visibly marked as entered, and is the entry price for the payoff and the ticket totals. One control returns it to following the market. | R1 | T |
| WB-13 | Stock can be a leg, in shares, and takes part in payoff, Greeks, breakevens and probabilities. | R1 | T |
| WB-14 | A held position (stock or option) can be added to a ticket and is marked as held. In R1 it is entered by hand with its purchase price; from R5 it can be picked from the account's positions. | R1, R5 | T |
| WB-15 | A held leg shows its purchase price by default, with a switch to the current price. The switch is one for all held legs of the ticket (made exact 2026-11-28). It also sets the basis of their profit and loss: from the purchase price, or from now. Net, natural and limit prices cover the new legs only, and are of one unit: the new legs divided by what their quantities have in common (decided 2026-11-28). | R1 | T |
| WB-16 | Pointing at a price in the payoff graph shows the price, the probability of the underlying being below and above it at expiry and on the selected date, and the P/L there. | R1 | T |
| WB-17 | A range control sets how far the price axis of the payoff graph and table reaches. Where the expiry line leaves the graph still rising or falling, a mark states it: unlimited, or the value reached at a price of zero. | R1 | T |
| WB-18 | The workbench's top line shows the quote of its symbol: the last trade, its change in percent against the previous close, bid, ask and the broker's IV rank. An index shows no bid and no ask. A figure that is not live is marked as in a watchlist's row. No button moves and nothing wraps when a figure changes its width; below 1024 px of width the quote has a row of its own. New 2026-12-26 (owner; section 3, "WP-1.8Q"). | R1 | T |

State after WP-1.3 (2026-11-28): the backend part of WB-12 to WB-15 is closed by tests: the limit
that follows the mid or is entered and is then the entry price; stock as a leg; held legs with
their purchase price; the basis from cost or from now; net, natural and limit over the new legs
only. The basis is one for the ticket, the prices are per unit, and an entered limit keeps its
side when the mid crosses zero: decided 2026-11-28 (section 3, "The ticket package", items 2 to
4). The strategy of WB-09's generated name comes from `s3t.analysis.strategy` (item 14). The
frontend part is WP-1.6's.

State after WP-1.5 part 1 (2026-12-04; section 3, "WP-1.5, part 1"): on the fake broker and a
made-up chain, in three browsers, and seen by the owner on the fake broker.
- WB-01 and WB-03 are met and tested (`frontend/e2e/chain.spec.ts`). The row of the open
  expiration that stays in view is the one whose strikes are in view.
- WB-02: the columns and the divider are met and tested. The open interest of the daily
  collection (SUB-06) is part 2's.
- WB-04 is part 2's.
- UI-08 and UI-09 hold for this screen; UI-11's icon is in the chain's header, with the legend
  of what part 1 draws.

State after WP-1.5 part 2 (2026-12-05; section 3, "WP-1.5, part 2, the screen half"): on the fake
broker and a made-up chain, in three browsers, and seen by the owner on the fake broker.
- WB-02 is met: the open interest is that of the daily collection, the volume that of the
  trade, both while the columns are shown (`frontend/e2e/marks.spec.ts`).
- WB-04 is met for the chain and tested (`frontend/e2e/clicks.spec.ts`). The control is one
  component, `QuantityControl.svelte`; its use in the ticket is WP-1.6's.
- UI-05 holds for this screen: a chain that is not current says why, and its values are muted.
  **Since WP-1.5R (2026-12-06; section 3, "WP-1.5R, part 2, the page half"):** the chain and
  the price in the bar are judged by the live rule of the quote list, from the receipts of
  their topics: "no stream" while the backend has no session of the stream, and after its
  return a side is muted until its next quote. The working ticket's store says the same of a
  ticket; the panel of WP-1.6 draws it.
- UI-09: the quantity control is a native pop-up, drawn above the scrolling grid. UI-11: the
  instructions for the clicks and the legend of the marks are in the chain's one information
  box, which lists every note too.
- Not verified live or on real quotes.

State after WP-1.6 (2026-12-07; section 3, "WP-1.6"): on the fake broker, in three browsers, and
seen by the owner on the fake broker at two looks.
- WB-05 is met and tested (`frontend/e2e/ticket.spec.ts`): the rows, the totals, every breakeven
  two to a row, the type smaller and the box wider as they grow.
- WB-06: a calendar was seen with its two expirations; the payoff figures say when they are the
  model's.
- WB-08: the ticket marks the earnings and the ex-dividend dates before an expiration on its legs,
  and lists them; the chain's row shows them since WP-1.5.
- WB-09 for tickets: the name generated until typed, and again when it is emptied (the way back,
  since the Auto button went on 2026-12-07), Save, Load of the symbol's saved tickets. Watchlists are WP-1.8's.
  The list of a symbol's working tickets, New, Copy, the delete and Clear as a new ticket, decided
  2026-12-20 (section 3, "WP-1.8, part 3b, the brainstorm"), are **built since 2026-12-21** (part 3b,
  the build). They are met by `frontend/e2e/windows.spec.ts` and `ticket.spec.ts` in the three engines,
  and by `src/lib/ticket/working.test.ts` and `panel.test.ts`. The menu of tickets lists the working
  tickets above the saved ones, told apart by their legs, with the one shown marked. A ticket is shown
  from it, copied, and deleted by a second click in its row. Clear starts a new ticket, and the old
  one comes back from the list.
- **The search of WB-09 is met since 2026-12-22** (WP-1.8, part 4; section 3, "WP-1.8, part 4"), on
  the fake broker, by `frontend/e2e/search.spec.ts` in the three engines and by
  `src/lib/search.test.ts` and `listrows.test.ts`. The symbol box finds a symbol while it is typed: the
  application's own lists and the symbols seen at once, the broker's matches under them after a pause
  of 400 ms. Its pop-up shows the chosen watchlist with the rows that WB-09 names, an entry that is not
  quoted muted. The chosen list is kept in the browser. Watchlists created and edited, and the copy of
  the broker's, are part 5's. Not verified live.
- **WB-09 is met for watchlists since 2026-12-23** (WP-1.8, part 5; section 3, "WP-1.8, part 5"), on the
  fake broker, by `frontend/e2e/watchlists.spec.ts` in the three engines and by `src/lib/lists.test.ts` and
  `reorder.test.ts`. A list is made, renamed, filled, thinned, put into another order, deleted, and copied
  from the broker on the screen "Watchlists", and each edit is seen in a second window and in the box's
  pop-up. What the backend refuses is said, and no edit is lost without a word. Nothing is written to the
  broker. **With it WB-09 is closed.** Not verified live.
- **WB-18 is met since 2026-12-27** (WP-1.8Q; section 3, "WP-1.8Q"), on the fake broker, by
  `frontend/e2e/topquote.spec.ts` in the three engines and by `src/lib/topquote.test.ts`; the sentence that SUB-05
  gained by the same spec. Not verified live.
- WB-12 to WB-15, the frontend part: the limit typed and stepped by cents, marked when entered,
  MKT; stock as a leg; held positions entered by hand with their purchase price, which can be
  changed; the switch of cost and now.
- UI-06: a side by colour and sign, never by colour alone; tinted marks, not coloured text
  (section 3, "WP-1.6", detail 1). UI-07: fixed decimals per kind of figure, tabular figures.
- PRB-01 on the screen: one column, a switch, market-implied first, POP first. PRB-06 on the
  screen: the state with the dollars at stake, never a percentage.
- Not verified live or on real quotes.

State after WP-1.6Z (2026-12-10; section 3, "WP-1.6Z"): on the fake broker, in three browsers;
looked at by the session and by the owner, who closed the package the same day.
- WB-04 and WB-05: a leg stepped to zero stays in the ticket, and a leg can be left out of the
  calculation by its quantity control, in the ticket and in the chain. Such a leg has its row and
  its mark, grey and in italics, and is in no figure. Remove and Clear take it away.
- WB-13 and WB-14: stock and held legs the same.
- UI-06: the state is italics, a muted colour and an edge, and words in the names and titles; the
  accessibility tests see it on both themes.
- Not verified live or on real quotes.

State after WP-1.7, part A (2026-12-10; section 3, "WP-1.7, part A"): on the fake broker, in three
browsers, looked at by the session; not yet by the owner. None of the four is closed before part B.
- WB-07: the graph over price with the date and volatility controls is built and tested
  (`frontend/e2e/payoff.spec.ts`); the table and the maximised panel are part B's.
- WB-10: a change of a leg, the date, the shift or the model redraws the panel without a reload;
  between two prices of an answer the page reads straight across, tested against fresh answers of
  the backend (the condor's line at expiry within $0.02, curves within $1 or a thousandth of their
  span, the probability below within 0.2 points). Its M is PRF-02, part B's.
- WB-16: the pointer line with the price, below and above at expiry and on the date, and the P/L
  of the three lines, by the mouse and by the keys; tested.
- WB-17: the range control and the edge marks (unlimited; the value at zero; a line that goes on
  beyond a range cut short); tested.

State after WP-1.7, part B (2026-12-13; section 3, "WP-1.7, part B"): on the fake broker, in three
browsers, looked at by the session and by the owner (2026-12-13: five points, built the same day).
Each of the four with part A's.
- WB-07 is met and tested (`frontend/e2e/payoff.spec.ts`): the Table view of the profit and loss by
  price and date, and the maximised panel with the ticket's figures and the switch of the models.
- WB-10 is met: its M is PRF-02, measured (4.18).
- WB-16 is met: the pointer's window also inside the plot when maximised; tested.
- WB-17 is met: the range reaches the table's rows too.
- UI-11: the table keeps its legend line; tested in both themes for accessibility.

State after WP-1.7R, part 3a (2026-12-16; section 3, "WP-1.7R, part 3a"): on the fake broker, in
three browsers, looked at by the session and by the owner (2026-12-17).
- WB-07: the table has a row for each strike, and nothing of a ticket in which nothing counts.
- WB-10: the line at expiry of one expiration is exact between two prices at any range (strikes on 5
  over ±20 %, 1 and 300 contracts a leg); tested. Its M, PRF-02, was taken again (4.18).
- WB-16: the keys reach each strike; a probability is shown only with an option leg that counts;
  tested.
- PRB-12 on the page: a shift held at the floor says so.

State after WP-1.7R, part 3b (2026-12-18; section 3, "WP-1.7R, part 3b"): on the fake broker, in
three browsers, looked at by the session and by the owner (2026-12-18).
- WB-04, since WP-1.8, part 3 (2026-12-20): what the person did belongs to the ticket it was done on. An
  open quantity control closes when another ticket takes the place, and an edit that waited is not made
  and that is said (`frontend/e2e/windows.spec.ts`, two windows; `src/lib/ticket/working.test.ts`).
- WB-04: a working ticket deleted elsewhere goes from the page with a word, in every case of the
  selection; tested with two windows.
- WB-09: Save asks before it replaces a saved ticket of other legs; tested.
- WB-12: where no new leg counts the limit is off and shows a dash; a step starts from the price
  shown; tested on mids on the half cent.
- WB-13: the control of stock by the keys, and its prices whole at the three sizes; tested.
- UI-07: one rule of rounding; tested in units and in the browser.

### 4.14 Chart

Requirements are those of the product definition, section 6.1; the time model is that of the
charting note, section 11.

| ID | Requirement | Release | Verify |
|---|---|---|---|
| CH-01 | Candles with volume in the price pane; SMA 15, 50, 100 and 200; RSI and ATR in panes of their own, each switchable. | R2 | T |
| CH-02 | The chart library and the drawing plugin are used only through an own interface module, so either can be replaced. | R2 | R |
| CH-03 | Drawing tools: trendline, horizontal line, vertical line, ruler (price, percent, bars, elapsed time). Select, move, delete and undo. | R2 | T |
| CH-04 | The ruler's elapsed time is computed from the instants, not from chart times. | R2 | T |
| CH-05 | Drawings are saved per symbol and shown on every resolution. A drawing made on the daily chart is anchored at the regular open. | R2 | T |
| CH-06 | The time axis shows exchange time by default and can be switched to UTC, local time or a time zone by its name (UI-12, 2026-11-27). Daily charts always show the trading date. | R2 | T |
| CH-07 | Chart times rise strictly in every zone. Where a zone sets its clocks back while bars keep coming, the earlier offset is carried until the data has a gap. | R2 | T |
| CH-08 | Sessions outside regular hours are tinted: early and late hours lightly, overnight a little more. | R2 | T |
| CH-09 | Future time exists on the axis as whitespace in a series of its own, far enough for the longest expiration of the shown ticket. | R2 | T |
| CH-10 | The ticket is drawn on the chart as switchable layers: strikes, breakevens, expected-range cone with the expiry line, payoff profile at the right edge. Layers take no pointer input. The profile is scaled to the prices in view. The layers are switched from the chart's legend line. | R2 | T |
| CH-11 | Strike lines take part in the autoscale only while the latest bar is on screen, and this can be switched off. | R2 | T |
| CH-12 | Range templates draw a defined intraday range and its critical moments automatically for the current day. | R2 | T |
| CH-13 | Horizontal lines at the short strikes of open positions. | R5 | T |
| CH-14 | Functions in daily use in TradingView are present, on a checklist. | R2 | S |
| CH-15 | The library's attribution requirement is met. | R2 | R |

### 4.15 Volatility tools

| ID | Requirement | Release | Verify |
|---|---|---|---|
| VOL-01 | IV against realised volatility per symbol: the IV series, realised volatility over chosen windows, their difference, and where today's difference stands in the symbol's own history. | R3 | T |
| VOL-02 | The comparison is always made within one IV series. The broker's series and own IV are never mixed in one percentile. | R3 | T, R |
| VOL-03 | With broker data alone the IV series is the daily candle value since 2016. Where the IV-history set exists, IV matched to DTE and delta is offered as well. | R3 | T |
| VOL-04 | Skew and term structure from the fitted surface; IV rank and percentile. The rank here is the application's own; the broker's, shown from WP-1.8 on, is named as the broker's (2026-12-19, owner). | R3 | T |
| VOL-05 | Expected range and its estimated change over time. | R3 | T |
| VOL-06 | Bid/ask width per expiration and strike. | R3 | T |
| VOL-07 | Open interest by strike, from the daily sweep, labelled with its date. | R3 | T |
| VOL-08 | Earnings implied move against past realised earnings moves. | R3 | T |
| VOL-09 | The backend records a daily chain and surface snapshot for the symbols on the watchlists (T2). The broker's IV rank of those symbols is kept by day since WP-1.8H (2026-12-25): one figure a symbol and a New York day, under the day of the broker's own stamp, read once a day by the backend itself, in the state file (STO-01). A day without a figure is a hole; nothing is filled in. Nothing shows it before R3. | R3 | T |

### 4.16 LLM tools

| ID | Requirement | Release | Verify |
|---|---|---|---|
| MCP-01 | Tools are read-only. No write tool is registered at all. | R4 | T, R |
| MCP-02 | Two tool sets, market and account. The account set is offered only when the user has switched it on; it is off by default. | R4 | T |
| MCP-03 | Tools work at task level (evaluate a ticket, chain slice, skew and term structure, expected move, IV against realised volatility, watchlists); none returns a whole chain. | R4 | T |
| MCP-04 | Every number in a result carries its unit, its as-of time, its data tier and, for a probability, its model. | R4 | T |
| MCP-05 | A tool that produces a trade idea returns a ticket id that the app can open. | R4 | T |
| MCP-06 | A daily digest is offered as an MCP resource. | R5 | T |
| MCP-07 | A tool result equals the REST result for the same inputs. | R4 | T |

### 4.17 Later releases

Stated at the level known today; each is detailed before its release starts.

| ID | Requirement | Release | Verify |
|---|---|---|---|
| POS-01 | Positions, balances and transactions are read from Tastytrade and shown as they are; the view states that it covers this account only. | R5 | T |
| POS-02 | Position marks and Greeks come from the stream and the own pricing core. | R5 | T |
| POS-03 | Transactions are grouped into campaigns: the legs, rolls and assignments of one trade, with net credit, total result and days in trade. Grouping can be corrected by hand. | R5 | T |
| POS-04 | Roll comparator: candidates side by side with credit, breakevens, days added and the changes in delta, buying power and probabilities. | R5 | T |
| POS-05 | Each position shows its status against the management rules. | R5 | T |
| POS-06 | Portfolio view: beta-weighted delta, theta, concentration by underlying and expiry week, buying-power use, and a scenario grid. | R5 | T |
| REV-01 | Performance by strategy, tag, DTE, delta and IV rank at entry, and by exit reason. | R5b | T |
| SCN-01 | A scanner filters on market metrics first, then sweeps chains in rotation within the background budget, and shows the age of each result. | R6 | T |
| SCN-02 | IV against realised volatility is a scanner criterion. | R6 | T |
| SCN-03 | Alerts are evaluated in the backend and delivered to the app; the management rules of R5 are alert conditions. | R6 | T |
| REC-01 | The recorder module reproduces the `streamer` output contract exactly, and replaces the streamer only after its output is shown equal on parallel runs. | Recorder | T, M |
| REC-02 | A full recorder queue is logged and counted and never blocks forwarding. | Recorder | T |

### 4.18 Performance

Targets unless marked measured. Each is measured in the release named and recorded.

| ID | Requirement | Release | Verify |
|---|---|---|---|
| PRF-01 | A P/L grid for a four-leg ticket (200 prices, 60 dates) is computed in under 50 ms of server time. Server time is read as the service's call, the gathering of the legs' marks included; the route with its JSON answer is timed beside it. Measured at WP-1.3 (2026-11-28) on the synthetic market, on an idle machine: median 3.7, p95 5.0, max 5.7 ms by the service (200 runs); by the route 22.8 ms at most (`docs/measurements.md`). **Closed for R1 2026-12-30 (owner)** on the acceptance's run of 2026-12-28, on an idle machine: median 3.6, p95 4.1, max 5.2 ms by the service, 27.2 ms at the most by the route (`docs/acceptance/R1.md`, section 2). | R1 | M |
| PRF-02 | From a changed control to the redrawn payoff panel: under 200 ms on the LAN. Measured at WP-1.7 part B (2026-12-13) on the fake broker, on the loopback address and an idle machine, 20 steps of each control in Chromium, Firefox and WebKit: every step of the date, the shift, the range, the model and a leg step within 96 ms, the medians 1.8 to 63 ms, on the graph and on the Table view maximised (`docs/measurements.md`; `make prf02`). Taken again on 2026-12-17 (WP-1.7R, part 3a), with the strikes among the grid's prices and the maximised table's date columns by its width: every step within 63 ms, the medians 1.4 to 47 ms, none missed. Proposed: met for the loopback address, to be taken again on a LAN and in Safari with WP-1.9. **Closed for R1 2026-12-30 (owner)** on the acceptance's measurements: headless on the loopback address every step within 98 ms (2026-12-28, an idle machine); in Safari itself on the machine within 67 ms, and in Safari on a second machine on the LAN over Wi-Fi within 152 ms (2026-12-30, the owner's readings, the date, the shift, the range and a leg step; `docs/acceptance/R1.md`, section 2). | R1 | M |
| PRF-03 | A flush that recomputes IV and Greeks for 1,000 changed contracts takes under 100 ms and never delays the stream reader. Measured at WP-1.2 (2026-11-28), on the synthetic market and a local recording: a flush of 900 to 1,725 contracts took 15.8 ms at most, no batch was lost, and the longest step of the chain on the event loop was 18.0 ms (PRF-05). **Closed for R1 2026-12-30 (owner)** on the acceptance's run of 2026-12-28, on an idle machine: a flush of 900 to 1,771 contracts 19.8 ms at the most on the synthetic market, 8.4 ms at the most on the recording, no batch lost (`docs/acceptance/R1.md`, section 2). | R1 | M |
| PRF-04 | A path simulation with 20,000 paths, 45 daily steps and four legs finishes in under 1 s. | R1b | M |
| PRF-05 | A surface fit for one underlying runs in the process pool; the event loop is never blocked for more than 50 ms by numerics. Measured at WP-1.1 on the synthetic market (2026-11-28): the fit runs in a worker, and the longest block of the event loop was 5.6 ms. **Closed for R1 2026-12-30 (owner)** on the acceptance's run of 2026-12-28: a real surface on an idle machine fits in the worker in a median of 338 ms (SPY) and 1,146 ms (AMD), with 16.4 ms at the most on the loop; the longest numerics seen on the loop was an evaluation of 24.5 ms. A timer's lag above 50 ms was seen beside the synthetic market's own tick only; the day run of WP-1.9, part 2, records the loop's lag on the live stream (`docs/acceptance/R1.md`, section 2). **Confirmed on the live stream** by the day run of 2026-12-30: the loop's lag 15.9 ms at the most in 75 minutes, 2.1 ms at the median (`docs/acceptance/R1.md`, 3.4). | R1 | M |
| PRF-06 | The chart shows 8,000 bars with four moving averages and two indicator panes in under 300 ms after the data has arrived. Measured in the prototype: 50 to 145 ms across three browsers. | R2 | M |
| PRF-07 | A live candle update costs under 10 ms in the browser and delays no frame at two updates a second. Measured in the prototype: 1 to 5 ms, no late frame. | R2 | M |
| PRF-08 | The chain grid scrolls and updates without late frames at one update a second for 400 visible-or-buffered rows. Measured at WP-1.5 part 2 (2026-12-05), in headless engines, on a machine that was not idle, at two updates a second: at 1440 by 900 no frame was late in Chromium, Firefox or WebKit; with 397 rows asked and 148 drawn Chromium had 2 late frames, both while scrolling, and Firefox none, and WebKit about one for each update, from the drawing of 148 rows at once (`docs/measurements.md`). **Closed 2026-12-05 (owner)** for the screen as it is used; the 400 drawn rows in WebKit stay a point to watch, and the measurement is taken again on an idle machine and in Safari (WP-1.9). Taken again 2026-12-28 on an idle machine: as before, and 3 late frames in Chromium standing still at 400 rows. **In Safari itself (2026-12-30, the owner's reading, 60 rows drawn): 5 late frames of 3,597 standing still and 148 of 1,608 while scrolling,** a frame of 33 ms being late at the screen's pace. Decided 2026-12-30 (owner): it stays closed as it was; the scroll in Safari is taken up at the look of WP-1.9, part 2, with a second reading that counts the frames above 50 ms (`docs/acceptance/R1.md`, section 2). **The second reading (2026-12-30, the owner's hand, Safari on a second machine over the LAN, the live chain of SPX, the inspector closed, 45 rows drawn): no frame above 50 ms of 1,801 standing still and of 1,800 while scrolling, one above 25 ms in each.** It is another machine and window than the first reading's. It stays closed (decided 2026-12-31, owner; `docs/acceptance/R1.md`, 3.4 and 3.8). | R1 | M |
| PRF-09 | The backend runs without restart across every session and the weekend, without growth of memory beyond a configured bound. The bound is `[process] memory_bound_mb`, 1,024 MB, observed and not a limit. Measured at R0 over 25 hours (reworded from "a full trading day" and decided 2026-11-27, WP-0.9; section 3, "The live measurements"). Met 2026-11-30 to 12-01: 25 hours, peak memory 215 MB (`docs/measurements.md`). | R0 | M |

### 4.19 Quality

| ID | Requirement | Release | Verify |
|---|---|---|---|
| QA-01 | The pricing core has unit tests, property tests (parity, monotonicity, bounds) and the frozen reference values from `volcalc`. | R0 | T |
| QA-02 | Services and routes are tested against the replay broker, so results are repeatable. | R0 | T |
| QA-03 | The app is tested with Playwright against the backend in replay mode, in Chromium, Firefox and WebKit. **Closed for R1 2026-12-30 (owner):** the browser suite passed in full in one run in the three engines on 2026-12-28 (956 passed, 1 skipped by its own rule). Its backend runs on the fake broker's synthetic market, not on a replayed recording; the owner took that as meeting the requirement (`docs/acceptance/R1.md`, section 2). | R1 | T |
| QA-04 | Type checks (pyright, TypeScript) and linting pass before a change is merged. | R0 | T |
| QA-05 | Generated code (OpenAPI types, Protocol Buffers) is checked to be current. | R0 | T |
| QA-06 | R1 and R2 are accepted against side-by-side checklists with OptionStrat and TradingView. For R1 the side by side was made on 2026-12-30, on six structures, with OptionStrat and with the platform (`docs/acceptance/R1.md`, section 3). It closes for R1 together with WB-11, not before (decided 2026-12-31, owner). | R1, R2 | S |
| QA-07 | A licence check runs over all dependencies, runtime and development, of both projects. It uses an allow-list of permissive licences, and anything else must be a named exception with its reason. Decided 2026-11-22. The policy is under this table. | R0 | T |
| QA-08 | Timing checks are run on an idle machine and record the machine load with the result. They also record the CPU time beside the wall time, and the machine they ran on, so that the headroom can be judged for another machine (added 2026-11-27, owner, WP-0.9). | R0 | R |

State after WP-1.4T (2026-12-06; section 3, "WP-1.4T"): above the pricing core, a share of QA-01
is met by service tests on a market whose expected numbers a generator outside the application
made. Four differences that these tests found were decided by the owner the same day.

Licence policy of QA-07, implemented in `backend/tools/licences.py`:

- The check evaluates the SPDX expression of each package. With AND, every part must be
  allowed; with OR, one part is enough. The collecting tools are not trusted with this: the
  npm checker passes `MIT AND CC-BY-3.0` because one part is allowed.
- **Where the licences come from.** The backend's: pip-licenses over its environment. The
  frontend's, since 2026-12-04 (owner; "Vulnerability audit" in section 3): the lock file,
  which states the licence of every package it locks. That is every package of every platform,
  139 on that day, where the checker saw the 115 installed on the machine. A package without
  a licence in the lock is unknown and fails. Where a package is installed, its own
  `package.json` must state the same licence as the lock, or the check fails. Compared on
  2026-12-04: the lock and license-checker-rseidelsohn gave the same licence for all 238
  packages then installed. Not the same as before: the checker also read licence files where
  a package stated no licence; no package needed that.
- Allowed, decided 2026-11-22: MIT, Apache-2.0, BSD-2-Clause, BSD-3-Clause, ISC, 0BSD, Zlib and
  PSF-2.0, with the metadata spellings Python packages use for them. Also decided 2026-11-22,
  found at set-up:
  - Python-2.0, the PSF licence under another identifier. Used by `argparse`, a
    development package.
  - BlueOak-1.0.0, a permissive, OSI-approved licence with a patent grant. Used by 11 npm
    development packages: glob, minimatch, tar and their relatives. They all came with the
    licence checker; since 2026-12-04 no package has this licence. It stays allowed.
  - CC0-1.0, a public-domain dedication. It grants no patent rights. numpy, a runtime
    dependency, needs it: its expression is `BSD-3-Clause AND 0BSD AND MIT AND Zlib AND
    CC0-1.0`.
- Named exceptions, each for the licence exactly as reported, so a change of licence ends the
  exception:

| Package | Licence | Reason | Status |
|---|---|---|---|
| hypothesis | MPL-2.0 | Development only, used unmodified | Decided 2026-11-22 |
| lightningcss and its platform binaries | MPL-2.0 | A build tool of Vite, used unmodified, and not part of the built app | Decided 2026-11-22. Since 2026-12-04 the list names all eleven binaries of the lock, not only the six of macOS and Linux: the check reads every platform's packages now |
| spdx-exceptions, spdx-ranges | CC-BY-3.0 | Licence-list data inside the licence checker itself; development only; not redistributed | Decided 2026-11-22. Ended 2026-12-04: the packages went with the checker |
| certifi | MPL-2.0 (reported as `Mozilla Public License 2.0 (MPL 2.0)`) | The CA certificate bundle of httpx, data used unmodified; a runtime dependency | Decided 2026-11-22 (WP-0.3) |
| cffi | MIT-0 | The binding of argon2-cffi to its C code, used unmodified; a runtime dependency. MIT-0 is MIT without the duty to name the author | Decided 2026-11-26 (WP-0.7) |
| @axe-core/playwright, axe-core | MPL-2.0 | The accessibility checks of the browser suite (plan 3.5), as the backtester viewer has them; development only, used unmodified, not part of the built app | Decided 2026-11-27 (owner, WP-0.8 review) |
| @fontsource/jetbrains-mono | OFL-1.1 | The font of prices, as in the mock-ups. Its files are part of the built app, used unmodified. OFL-1.1 lets a font be shipped with software, and asks that every copy carries the copyright notice and the licence. Whether the metadata of the font files is enough for that was not checked: before publication (plan section 8) | Decided 2026-11-27 (owner, WP-0.8 review) |

## 5. Open points

To measure:

- ~~Whether the subscription cap counts symbols or symbol-event pairs (R0).~~ Not measured, by
  decision of 2026-11-27; the budget counts pairs (section 3, "The live measurements").
- ~~REST rate limits~~ (R0): not published and not stated in the headers; not probed, by decision
  of 2026-11-27. ~~Stream behaviour in regular hours~~ (R0): measured on 2026-11-30, a normal day
  (note B, addendum of 2026-12-01; `docs/measurements.md`).
- ~~Throughput of the stream reader together with per-flush IV inversion~~ (R0): measured.
  - Live on 2026-11-30, on an idle machine: 500 events a second at the median, with IV for 272
    contracts a flush, cost 1.2% of one core.
  - A replay of a regular-hours recording took about 49,000 events a second without a loss
    (2026-11-27, without the DXLink decoding).
- The grid round trip and the simulation time against PRF-01, PRF-02 and PRF-04 (R1, R1b).
- Touch on a real tablet or phone (before the phone step).
- Whether the IV index of the market metrics is the same series as the candle value, and at
  what time of day the daily value is taken (R3).

To decide:

- Whether built bars are cut at the regular close (CND).
- The open-source licence and the final name.

To do, outside the releases: read the broker's API terms of use before publication; the
margin dry-run test; the studies of the product definition, section 11.2.

## 6. Requirements by release

| Release | Requirement groups that start there |
|---|---|
| R0 Foundation | GEN, BRK, SUB-01 to 03 and 07, MKT-01 to 03 and 07, REF-01, 04 and 05, PRC-01 to 04, STO-01, 02 and 07, API-01 to 05 and 08, SEC (except 04), UI-03, 05 and 12, PRF-09, QA (except 03 and 06) |
| R1 Trade workbench | SUB-04 and 05, MKT-04 to 06, REF-02 and 03, PRC-05 to 13, PRB-01 to 06, 12, 13 and 15, STO-05, API-06 and 07, UI, WB, PRF-01 to 03, 05 and 08, QA-03 and 06 |
| R1b Path numbers and stress | PRB-07 to 11, PRF-04 |
| R2 Chart | REF-06, CND-01 to 10, STO-06, CH (except 13), PRF-06 and 07 |
| R3 Volatility | SUB-06, CND-11, STO-03, 04 and 08, VOL |
| R4 LLM tools | SEC-04, MCP (except 06) |
| R5 Positions and risk, R5b Review | BRK-08 (account), POS, REV, MCP-06, CH-13 |
| R6 Scanners and alerts | SCN |
| R7b Probabilities, stage b | PRB-14 |
| Recorder | REC |
