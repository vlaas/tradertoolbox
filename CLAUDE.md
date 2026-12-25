# Self-3-Trader (repo `tradertoolbox`)

A self-hosted, single-user options-analysis application: a Python backend that holds the
broker connection and all numerics, and a Svelte web application. The repository skeleton
(`backend/`, `frontend/`, `proto/`, `config/`) is in place since WP-0.1; product code starts
with WP-0.2. Besides it there are a throw-away chart prototype and the screen mock-ups.

## Documents

Read only what the task needs. When two documents disagree, the one higher in this list
holds.

| Document | Holds |
|---|---|
| `docs/implementation_plan.md` | Work packages, their order, the testing plan, the status table. Section 9 says how to start a package; section 10 how the work is coordinated |
| `docs/technical_requirements.md` | Technology selection and the numbered requirements (`PRC-08`, `WB-12`, ...) |
| `docs/product_definition.md` | Purpose, principles, data tiers, releases, screen layout (6.3), probability stages (6.4), decisions with dates |
| `docs/research/E_architecture.md` | The architecture decisions and their reasons |
| `docs/research/B_broker_api_capability.md` | Measured facts about the Tastytrade API |
| `docs/research/C_charting.md` | Charting choice; prototype results (10) and the time model (11) |
| `docs/research/E_code_audit.md` | What can be reused from the owner's other repositories |
| `docs/research/reports/` | Two outside research reports (feature landscape, probability methods). Their claims are not all verified |
| `docs/acceptance/` | The acceptance records of the releases: inputs, results, differences found. `R1.md` is opened by the first comparison with OptionStrat |
| `docs/mockups/` | Source of the screen mock-ups, with its own readme |
| `docs/notes/` | Notes for work outside this repository. `margin_pairing_for_backtester.md`: what `backtester` can take of the margin's pairing, and what to check there first |

## Rules that always hold

- **Read-only towards the broker.** No call that places, changes or cancels an order, and no
  other call that changes account state. The margin dry-run is not to be tried yet.
- **Live broker calls** are allowed for stated checks only: read-only, rate-limited, a few
  subscriptions at a time. Prefer the fake broker and synthetic data for everything else.
- **Secrets.** Credentials are in a git-ignored `.env` (variable names are listed in
  `prototypes/chart/README.md`). Never print, log, store or quote their values, and do not
  read the file to look at it.
- **The account number never appears** in output, logs, files or replies. Mask it.
- **No market data in the repository.** Downloads go to git-ignored directories.
- **No machine-specific values in documents or code:** addresses, host names and local paths
  are configuration.
- **The owner's other repositories** (`volcalc`, `tt`, `backtester`, `bt_dataset`,
  `streamer`, beside this one) are sources to read and port from. Never change them.
- **Two probability models, two sets of inputs.** `market_implied` reads the application's own
  surface, forward and settlement instant and nothing of the broker's IV figures;
  `tastytrade_replica` reads the broker's figures only. Each number names its model.
- **The platform mode is `tt`'s replica as it is.** `s3t.pricing.tastytrade_replica` is a port of
  `tt/tt_replica.py` under its version: its rules are not derived again, improved or tuned here.
  It takes the broker's figures only; the application's own IV, surface, forward and settlement
  instant belong to the market-implied model. A new version of the replica is ported again; the
  tests marked `captures` say when (they run where `../tt` is there).
- **The figures of a ticket are of the legs that count.** A leg at a quantity of 0 and a leg that
  is left out (`out`) stay in the record and have their rows; they are in no figure. One place on
  each side says whether a leg counts: `Leg.counts` with `counted` in `s3t.analysis.ticket`, and
  `counts` in `lib/ticket/step.ts`. No reader tests a quantity.

## How to work here

- Work by package from the implementation plan, to its definition of done.
- A decision is written into the product definition or the requirements with its date. What
  the owner has not confirmed is written as a proposal and listed in the reply.
- Broker-neutral design is the goal (GEN-09). Tastytrade's names, shapes and session mechanics
  stay inside `s3t.broker.tastytrade`. Deviate only where the neutral form would cost a
  significant regression, and write the reason where the deviation is made.
- State what was verified and what was not. A result that was only computed, not seen, is
  reported as such.
- Timing measurements need an idle machine: the owner runs heavy data jobs on it. Record the
  load average with every timing.
- Before a package is closed, run `make properties`, on an idle machine or with the background
  jobs niced, and record the load average. A failure that names `HealthCheck.too_slow` is the
  load, not the code: run it again. A failing input it finds is pinned with `@example`.
- Offer a commit when a package or a document is complete; commit when the owner says so.
- Documents are written plainly: short sentences, requirement identifiers where they exist,
  no figure without saying whether it was measured or estimated.

## Commands

```
make setup      # uv sync --locked in backend/, npm ci --ignore-scripts in frontend/
make gen        # regenerate Protocol Buffers code, OpenAPI schema and types, the wire fixture
make check      # ruff, Prettier, pyright, pytest, svelte-check, tsc, vitest, stale check, licences
make properties # the property tests with new examples; make check draws the same ones every run
make e2e        # build the frontend; Playwright in 3 browsers, each against its own backend on the
                # fake broker (backend/tools/e2e_backend.py, with a test control on the next port:
                # restart, drop the stream and hold it away, fix or silence a quote, fix an open
                # interest or a volume, age the login's clock, make the fake's next REST
                # requests fail or be throttled; a hidden page gives up its subscriptions after
                # 2 s there, 10 s by default)
make prf08      # the kept measurement of PRF-08: the frames of the chain grid while its cells
                # stream, in the 3 engines one after the other, about a quarter of an hour, on an
                # idle machine (frontend/e2e/measure/, port 4184); it prints the load average
make prf02      # the kept measurement of PRF-02: from a changed control of the payoff panel to its
                # redrawn frame (the date, the shift, the range, the model, a leg step; the graph,
                # and the table maximised), in the 3 engines one after the other, about a quarter of
                # an hour, on an idle machine (frontend/e2e/measure/prf02.spec.ts, port 4192); it
                # prints the load average
make notlive    # the kept measurement of how long a market-implied number of a ticket is not live
                # after the stream comes back: 10 drops of the fake stream in Chromium, about five
                # minutes (frontend/e2e/measure/notlive.spec.ts, port 4188); it prints the load average
make licences   # the licence check alone (policy in backend/tools/licences.py)
make audit      # known vulnerabilities in both lock files; needs the network

# configuration: copy config/s3t.example.toml to config/s3t.toml (git-ignored)

# set the password of the app (asks for it), then run the backend; it serves frontend/dist.
# [broker] source = "fake" in the configuration runs it without the broker
cd backend && uv run python tools/set_password.py --config ../config/s3t.toml
cd backend && uv run python -m s3t --config ../config/s3t.toml

# the app from Vite's dev server, against a running backend (its address and port); ?wire=json in
# the page's address makes its WebSocket speak readable JSON
cd frontend && S3T_BACKEND=http://<listen address>:<port> npm run dev

# live read-only check of the broker client: a stated check, 32 requests at 1 per second. Since
# WP-1.8 it also searches 9 texts and reads the owner's lists and the published lists' sizes; of
# the owner's lists it prints counts and key names only
cd backend && uv run python tools/broker_check.py --config ../config/s3t.toml

# live read-only check of the stream: a stated check, one session, 9 subscriptions, 90 seconds;
# --candles DAY instead gives the 15-minute bars of SPY and the front /ES of a day (2 candles, 20 s)
cd backend && uv run python tools/stream_check.py --config ../config/s3t.toml

# the day run (WP-0.9): the backend on the live broker for 25 hours with a measured demand of about
# 2,200 pairs, forced drops and a removal at New York times; writes to <data_dir>/measurements
# (git-ignored). --fake tries it on the synthetic market; --summary FILE summarises a run
cd backend && uv run python tools/live_day.py --config ../config/s3t.toml
# the same at the right time: waits for 08:45 New York on the next weekday (--at HH:MM, --now),
# keeps the machine awake (caffeinate, systemd-inhibit) and listens on port 8790, away from 8740 and
# the browser suite's 4178 to 4183 (--port); options after -- go to live_day.py
cd backend && tools/day_run.sh

# timings for an idle machine: the calendar, the chains (3 live requests), a recording replayed,
# the surface fit in the process pool (PRF-05; on the fake broker, no network; with --config
# it takes [numerics] and [surface] from that file), the chain's flush, a ticket's grid, the
# replica's simulation, the ingest and the counts of the demand
cd backend && uv run python tools/timings.py calendar
cd backend && uv run python tools/timings.py chains --config ../config/s3t.toml
cd backend && uv run python tools/timings.py reader NAME --config ../config/s3t.toml
cd backend && uv run python tools/timings.py surface
# the chain's flush (PRF-03): on the fake broker, and on a local recording replayed at multiples of
# its pace (the recording from <data_dir>/recordings; the state file is a temporary one)
cd backend && uv run python tools/timings.py chain
cd backend && uv run python tools/timings.py chain NAME --config ../config/s3t.toml --speeds 1,10
# a ticket's P/L grid (PRF-01), also with its strikes among the prices, its evaluation, what the
# market-implied numbers add to it and the probability below a price over the grid (PRB-15), on
# the fake broker
cd backend && uv run python tools/timings.py grid
# one evaluation of a ticket by its size: an iron condor at 1, 100 and 1,000 units, and at 300 with
# a held leg of 1,000, each call under a cap of time, on the fake broker
cd backend && uv run python tools/timings.py sized
# the platform replica's simulation in the process pool, and POP: made-up inputs, no broker
cd backend && uv run python tools/timings.py simulation
# the market state's ingest of quotes with pairs among them that the feed holds after a release
# (SUB-04): rows made up, no broker
cd backend && uv run python tools/timings.py ingest
# what a chain window, a ticket and an expiration list ask of the broker (pairs and subscription
# changes), the wait of a ticket for its first market-implied POP (SUB-05) and of a newly chosen
# date for its first probability: on the fake broker, a backend per case, about seven minutes.
# --closed: the two waits of the first POP alone, on a market that does not move
cd backend && uv run python tools/timings.py demand
# the feed's step for one change of a view, by the pairs it holds (1,000 to 9,000): made-up pairs
cd backend && uv run python tools/timings.py grant

# the application's payoff figures at expiry for structures with typed entry prices (the comparison
# with OptionStrat, docs/acceptance/R1.md): no broker, no market; --markdown gives a table
cd backend && uv run python tools/expiry_figures.py

# the same figures read from OptionStrat's builder and compared: a stated check of an outside site,
# no login, read-only, one page per structure (8), by hand only
cd backend && uv run python tools/expiry_figures.py --json | (cd ../frontend && node tools/optionstrat.ts)

# record a session into <data_dir>/recordings/NAME (git-ignored); --fake needs no broker
cd backend && uv run python tools/capture.py NAME --fake --minutes 1 --config ../config/s3t.toml

# record the surface set of some underlyings with wings for every expiration, as a process of its
# own beside a running backend: its own port and data directory (DIR/recordings/NAME). On the live
# broker it is a stated check for the owner to run: one more session, some thousand subscriptions,
# given up above --most-pairs. --fake tries it on the synthetic market (SPY, SPX, AAPL, T).
# --max-dte N (1100 unless given) is the tool's own: wings up to N days ahead, five strikes of
# every later expiration. The application itself asks by need and has no such setting
cd backend && uv run python tools/surface_record.py NAME --symbols SPY,AMD --minutes 30 --port N --data-dir DIR --config ../config/s3t.toml

# the same at given New York times, one window after the other (default 09:45, 12:00 and 15:15, away
# from the day run's drops; started the evening before, it waits for the next weekday). It records
# into <data_dir>/surface on the configured port plus one. --dry-run prints the plan and starts
# nothing; --fake --windows +0,+7 --minutes 1 --symbols SPY,AAPL tries it
cd backend && uv run python tools/surface_windows.py --config ../config/s3t.toml

# the fit of the surface on such recordings: replay them through the backend and keep what every
# fit was handed (in <data_dir>/surface/study, git-ignored: market data), then print counts and
# statistics by underlying and time to expiry; --set and --against fit the kept inputs again
# with other settings of the fit. --speed 1 --refresh 30 --minutes 10 times a real surface (PRF-05).
# replay takes --max-dte as the recording tool does
cd backend && uv run python tools/surface_study.py replay NAME... --config ../config/s3t.toml
cd backend && uv run python tools/surface_study.py tables FILE... [--set max_nfev=60] [--against ...]

# own IV and Greeks against the broker's (PRC-13), on a recording that holds Greeks events (made
# with --greeks, or by tools/capture.py; --recordings DIR for another directory): replay it, compare
# each Greeks event with the own values at the event's own time, keep the events (in
# <data_dir>/greeks/study, git-ignored: market data) and print counts, units and differences.
# replay takes --max-dte too: a parity forward of 12 strikes up to it, of 5 beyond
cd backend && uv run python tools/greeks_study.py replay NAME... --symbols SPY --config ../config/s3t.toml
cd backend && uv run python tools/greeks_study.py tables FILE... [--gap 5] [--filling]

# size of a recording's stream file, zstd against gzip, on the fake broker (keeps nothing)
cd backend && uv run python tools/recording_size.py

# copy the state file, also while the backend runs (writes to paths.backup_dir). The running
# backend makes a copy a day by itself
cd backend && uv run python tools/state_backup.py --config ../config/s3t.toml

# what is kept of the broker's IV rank by day (VOL-09, WP-1.8H), read from the state file, also
# while the backend runs: the daily reads, the rows of each day, the New York times of the broker's
# stamps, the trading days without a read; counts and times, no symbol. --symbol SPY prints the
# figures of one symbol. No broker, and nothing is written
cd backend && uv run python tools/rank_days.py --config ../config/s3t.toml

# live read-only check of when the feed's open interest turns to the new day (SUB-06): a stated
# check for the owner to allow, one session held until a New York time, the summary of 20 option
# contracts asked again every 30 minutes; writes to <data_dir>/measurements (git-ignored).
# --fake --minutes 1 tries it; --summary FILE prints when the day and the open interest changed
cd backend && uv run python tools/interest_check.py --config ../config/s3t.toml --until "YYYY-MM-DD HH:MM"

# live check of the rate download from FRED: a stated check, 6 keyless requests, no broker
cd backend && uv run python tools/rates_check.py --config ../config/s3t.toml

# the reference market of the service tests (tests/reference): made-up numbers, their quotes and
# every expected value, from formulas written from their sources. It imports nothing of s3t
# (standard library and mpmath). Run it after a change of the tool, and look at what changed
cd backend && uv run python tools/reference_market.py

# freeze the outputs of tt's replica of the platform's POP, P50 and CVaR for made-up inputs: the
# frozen file pins the port (s3t.pricing.tastytrade_replica). It reads ../tt and writes nothing
# there. Run it for a new version of the replica, then port the module again
cd backend && uv run python -B tools/freeze_replica_reference.py --tt ../../tt

# chart prototype (throw-away): see prototypes/chart/README.md
cd prototypes/chart && npm install --ignore-scripts && npx playwright test

# screen mock-ups: run a screen's logic outside the browser
cd docs/mockups && node check_logic.js project/Main.dc.html
```

Generated code is committed and owned by `backend/tools/generate.py`. The list of generated
trees is the root `.gitattributes`: `backend/src/s3t/wire/`, `frontend/src/gen/`,
`proto/fixtures/`. Never edit them by hand; change the `.proto` file or the API and run
`make gen`.

## Mock-ups

The mock-ups are published as a Claude Design artifact (link in `docs/mockups/README.md`). To
change them: edit the files in `docs/mockups/project/`, run the logic check, and publish only
the changed files in one call with `docs/mockups` as the root. Do not render or open the page
to verify unless the owner asks; say that the layout was not seen.
