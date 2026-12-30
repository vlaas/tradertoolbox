# Self-3-Trader: implementation and testing plan

Status: draft 1, 2026-11-22. Built on `docs/technical_requirements.md` (requirement
identifiers such as `PRC-08` refer to it), `docs/product_definition.md` and
`docs/research/E_architecture.md`.

## 1. How the work is organised

The work is cut into **work packages**. A package is sized to be done in one working session
with a fresh context: it names what to read first, what to build, how it is tested and when
it is done. Packages of one release are numbered with it (`WP-1.3` is the third package of
R1).

Rules that hold for every package:

1. **Replay first.** Everything is built and tested against the fake broker and synthetic
   market data (section 3.2). The live broker is used for stated checks only, read-only and
   rate-limited.
2. **A vertical slice early.** R0 ends with a live quote travelling from the broker to a
   browser window through every layer, so that each later package adds to a working system.
3. **Measure the risky things first.** Each release starts with the measurements that could
   change its design (section 7).
4. **Requirements are closed explicitly.** A package lists the requirements it closes; it is
   not done until each has its test, measurement or review recorded.
5. **Decisions go into the documents.** A decision taken during a package is written into
   the product definition or the technical requirements with its date, not only into code.

### Definition of done for a package

- The listed requirements are met and their verification exists.
- `make check` passes: lint, type checks, unit and integration tests, generated-code checks,
  licence check.
- `make properties` passes: the property tests with new examples (decided 2026-11-28, owner).
  `make check` draws the same examples on every run, so it finds no new failing input; this
  step is where one is looked for. Run it on an idle machine, or with the background jobs
  niced, and record the load average with the result. The time limit per example is off, but
  one limit is left: hypothesis fails a test whose inputs take more than 30 s to draw (its
  `too_slow` check; read in the library, not seen to fail). The whole run takes about 10 s
  idle, so only heavy load reaches that. Such a failure names `HealthCheck.too_slow` and is
  not a fault of the code: run it again when the machine is free. A failing input that it
  finds is pinned with `@example` beside its fix, and the fix belongs to the package.
- New measurements are added to `docs/measurements.md` with date, machine load and method.
- The status table in section 2 is updated, and anything found but not done is added to
  section 8.
- The owner is offered a commit.

Sizes are relative: **S** fits easily in one session, **M** fills one, **L** may need two and
names its split point.

## 2. Status

| Package | Title | Size | Status |
|---|---|---|---|
| WP-0.1 | Repository skeleton and tooling | S | done 2026-11-22 |
| WP-0.2 | Pricing core: extraction | M | done 2026-11-22 |
| WP-0.3 | Broker interface and REST client | M | done 2026-11-22 |
| WP-0.4 | Stream, feed interface, subscriptions | L | done 2026-11-23 |
| WP-0.5 | Market state and instruments | M | done 2026-11-24 |
| WP-0.6 | Storage, configuration, reference data | M | done 2026-11-25 |
| WP-0.7 | API shell, login, WebSocket | M | done 2026-11-25; SEC-06 open for Linux |
| WP-0.8 | Frontend shell | M | done 2026-11-27 |
| WP-0.9 | R0 live measurements and acceptance | S | done 2026-12-01 |
| WP-1.1 | Forwards and surface | L | done 2026-11-28: part 1 (numerics, dividends, the fake) 2026-11-27; part 2 (pool, fit service, PRF-05 measured) 2026-11-28. On the synthetic market only: not verified live or on real quotes |
| WP-1.2 | Chain service | M | done 2026-11-28: the service, the `chain` topic and the Arrow route; every proposal decided by the owner the same day. On the synthetic market and one recording only: not verified live |
| WP-1.3 | Ticket model and evaluation | L | done 2026-11-28, both parts in one session; PRF-01 measured the same day on an idle machine (5.7 ms at most against 50 ms). Every proposal of the package decided by the owner the same day, item 14 changed: the strategy names are a module of their own (requirements, section 3, "The ticket package"). On the synthetic market only: not verified live |
| WP-1.3R | Fixes from the review of 2026-11-28 | L | done 2026-11-29, all three parts: part 1 (the backend's robustness) done 2026-11-28, on the fake broker only, every detail of it decided by the owner the same day (requirements, section 3, "WP-1.3R, part 1"). Part 2 (the ticket, the surface, the broker interface) done 2026-11-29, every item, on the fake broker only: not verified live or on real quotes (requirements, section 3, "WP-1.3R, part 2"); carried from it: the fake broker as its own implementation, the RMSE bound on real quotes (WP-1.4), and a frontend test of the Arrow table (WP-1.5); the two changes from the plan of the part were decided by the owner the same day (section 8). Part 3 (the app's foundation): items 1 to 8 done 2026-11-29, every one, on the fake broker and in three browsers, the plan of the part decided by the owner the same day (requirements, section 3, "WP-1.3R, part 3"); the browser suite passed ten times of ten; three details changed while building and were decided by the owner the same day, as built (section 8). Item 9, the first comparison with OptionStrat, done the same day: the maximum profit, the maximum loss and the breakevens at expiry of eight structures agree (`docs/acceptance/R1.md`). Not verified live or on real quotes; no page of the app was looked at |
| WP-1.4 | Probabilities, stage a | L | part 1 (the platform mode on the replica) done 2026-11-29, with the recording tool that came before it: the replica's rules ported under version 0.1 and pinned, the broker's IV figures typed and renewed, POP on the event loop, P50 and CVaR by a seeded simulation in the process pool, the numbers on the wire as a list. The plan of the part was decided by the owner the same day (requirements, section 3, "WP-1.4, part 1"); five details changed while building are proposals (section 8). On the fake broker and against `tt`'s stored captures only: not verified live, no renewal of the broker's figures was seen, and no page shows the numbers yet. Part 2 (the fit on real quotes, and the market-implied numbers) done 2026-12-01: the study of the fit on the three recordings of 2026-11-30 first, its nine decisions by the owner the same day (requirements, section 3, "WP-1.4, part 2"), then the model `market_implied` (POP, expected P/L and CVaR as exact sums, below and touch per short strike and breakeven), the probability below a price at an expiration and before it from either model, the assignment flag, and the two open proposals of part 1. Five details changed while building are proposals (section 8). On the synthetic market, on given marks and on recorded quotes: not verified live, a real surface was not timed on an idle machine, and no page shows the numbers yet |
| WP-1.4D | Subscription demand by need | L | part 1 (the feed holds released pairs) done 2026-12-03: the hold of 15 s and the bound of 1,000 pairs in the feed, for every consumer that asks for it; the order in which the held pairs go; additions before their removals; the chain's own grace period gone; the surface keeps its set and its last fit for the hold; the held pairs in the health record, the status message and the Status screen. The plan of the part, with its six proposals, was decided by the owner the same day (requirements, section 3, "WP-1.4D, part 1"); six details changed while building were decided by the owner the same day, one by one, as built, one of them with a live check of the stream (section 8). No need was changed: part 2 does that. On the fake broker, but for that one check: the hold itself was not run live, and the Status screen was not looked at. Part 2 (the needs in the services) done 2026-12-04, in two sessions. The first (2026-12-03 and 04): the feed's rest, the surface by rows and smiles, the chain by what a view asks, the ticket on its own contracts and the date of a question. The second (2026-12-04): the wire (`Change`, `Page`, `listed`, `extras`, `HIDDEN`), a change of a running chain subscription, the hidden page, the app's connection module, the tools' `--max-dte`, `tools/timings.py demand`, the test that a number does not depend on what else is open, and the measurement after: a ticket with one window asks 126 pairs where it asked 2,273, a closed list of SPX 382 where it asked 3,160 (fake broker). The plan's four decisions were taken by the owner on 2026-12-03; the seven details of the first session and the thirteen of the second were decided by the owner on 2026-12-04, every one as built (requirements, section 3, "WP-1.4D, part 2"). The wording of SUB-04, SUB-05 and SUB-07 was agreed by the owner on 2026-12-04 and they are closed on the fake broker; SUB-03 was decided with another order of its classes the same day, and the order built; SUB-06 was decided otherwise than proposed, its wording agreed, and is open, not built: open interest once a day, with WP-1.5, part 2 (4.3; section 8). On the fake broker: nothing live, the counts and the wait for the first number are not taken on real quotes, and no page states its rows yet (WP-1.5). Proposed as a package on 2026-12-03; its rules were decided on 2026-12-02 (requirements, section 3, "The subscription demand by need") |
| WP-1.4G | Own Greeks against the broker's: recording and study | S | done 2026-12-03: the tool (`tools/greeks_study.py`), four recordings made by the owner the same day (SPY, AMD, SPX; RUT gave no data) and their comparison (requirements, section 3, "The subscription demand by need", "Measured on 2026-12-03"). Decision 10 taken by the owner the same day: own values on the rows, the broker's Greeks for ticket legs and for rows whose own inversion fails. Not covered: another index, a dividend date, a thin name |
| WP-1.4F | What the platform's stream carries: a study of the owner's capture | S | done (below). Proposed as a package on 2026-12-04; the question was parked on 2026-12-03 (section 8, "From WP-1.4G and a look at SPXO"). **Decided as a package on 2026-12-23 (owner):** on Opus 5.5, beside the fourth review; it changes no code of the application. **Done 2026-12-25** on a capture that the owner made on 2026-12-24 (note B, addendum of 2026-12-25; section 8, "From WP-1.4F"). Its stated live checks were run the same night on the owner's word, but for a half that waits for 2026-12-28. Its six proposals were decided by the owner on 2026-12-25, each as the coordinating session recommended (section 10); one follows from them as a package, WP-1.8H |
| WP-1.4T | A reference market for the service tests | S | done 2026-12-06. The plan of the package, with the market and the convention of each quantity, was approved by the owner the same day. Built: the generator (`backend/tools/reference_market.py`, the standard library and mpmath only, each formula from its source), its frozen output, and 79 service tests on it: the clock, the discount factor of a curve that is not flat, the forward of an index with a yield and of a stock with cash dividends, IV and Greeks of 156 contracts on both sides, the expected move, the smile, a ticket's prices, Greeks, payoff, dividends and grid, a leg without a bid, the assignment flag, the market-implied numbers and one of an old fit, and the same on the wire. **Four differences between the application and the reference were found and decided by the owner the same day:** the at-the-money IV without a smile and the expected P/L as the application has them, the forward of an index at a date corrected in the reference, no dollars at stake out of the money (section 8, "From WP-1.4T"). All 79 pass. Each tolerance has its reason (requirements, section 3, "WP-1.4T"). Five errors of convention put into a copy of the code were each caught, and none is kept. The eight details as built were decided by the owner the same day, every one as built; with them the curve's reading and the time to a dividend became requirements (4.5). Nothing under `backend/src` is changed. On the fake broker and made-up numbers: nothing live, no real quotes. Decided as a small package by the owner on 2026-12-04; proposed in the review of 2026-11-28 (section 8) |
| WP-1.5 | Option chain grid | L | part 1 (the chain laid out) done 2026-12-04, in the frontend alone: the workbench screen with its address, the list of expirations, several open at once, the strikes from the Arrow route (`apache-arrow` 21.2.0), the virtual rows (`@tanstack/virtual-core` 3.19.11) with the pinned titles and head, opening at the expiration nearest 45 days and at the money, the divider with the four revealed columns, the line of the money, the tint and the shade, the keyboard, the accessibility checks, and the rows in view stated with `Change`. The plan of the part, with its twelve proposals, was decided by the owner the same day; ten details changed while building are proposals, to be decided with the plan of part 2 (requirements, section 3, "WP-1.5, part 1"). On the fake broker and on a made-up chain of 60 expirations of 735 strikes, in three browsers; looked at by the session in the three engines at three window sizes, and by the owner on the fake broker, who found it good and asked for four things, none urgent (section 8). WB-01 and WB-03 are met; PRF-08 is not measured. Not verified live or on real quotes. Three things waited for the backend or the wire: the last trading instant of an expiration, an Arrow fixture written by the backend, the IV rank. Part 2 (streaming values, the clicks, open interest once a day, PRF-08): **done 2026-12-05, both halves; closed by the owner the same day with one thing carried, the rule of the day of the open interest, which waits for a live check that ends 2026-12-08 (section 8).** The backend half: the plan of the part was decided by the owner on 2026-12-04, with it the open details of part 1, every one as built (requirements, section 3, "WP-1.5, part 2"). Built: the open interest collected once a day by a sweep of an opened expiration and kept in the state file (SUB-06 for R1, on the fake broker); `extras` asks the trade alone; the last trading instant of an expiration; a row of the list has its own figure a flush after its quotes; a view that comes back has its quotes in its snapshot; the margin of rows as a setting on the wire; the status message with what judging the rest, the hold, the hidden time and the bound needs; the Arrow fixture. Twelve details changed while building were decided by the owner on 2026-12-05, every one as built. The screen half (2026-12-05, in the frontend alone): the working ticket read from the topics `selection` and `ticket` and edited over REST, one edit at a time, with the answers 409, 422, 404 and 503; a click on a bid sells one and on an ask buys one; the quantity control, one component for WP-1.6 too; Enter and Space; stale sides and rows; the source of the Greeks; the notes; the last trading instant; the day of the open interest and "being collected"; the dates in numbers; the snap of the divider; the margin of rows from `margin_views`; why a chain is not current; the new figures of the Status screen. The plan of the half, with its seven proposals, was decided by the owner the same day. Looked at by the session in the three engines, and by the owner on the fake broker, in Safari and with several windows: found good, two changes to the quantity control asked for and built (it stays open at zero and steps through; the empty place opens it at 0). Twelve details changed while building were decided by the owner the same day, every one as built: three at the look (the lines below the grid, the keys of the control, the two changes), nine after it (requirements, section 3, "WP-1.5, part 2, the screen half"). WB-02 and WB-04 (for the chain) are met; SUB-06 is closed for R1. **PRF-08 is measured and closed (owner, 2026-12-05) for the screen as it is used:** no late frame at 1440 by 900 in the three engines; at the requirement's 400 rows Chromium and Firefox keep it and WebKit does not, about one late frame for each update when 148 rows are drawn, which stays a point to watch (`docs/measurements.md`; headless, the machine not idle; again with WP-1.9). A stated live check of when the feed's open interest turns runs until 2026-12-08, 09:40 New York; its result is not in: the rule of the day and the addendum to note B wait for it. On the fake broker and a made-up chain, in three browsers. Not verified live or on real quotes |
| WP-1.5R | Fixes from the review of 2026-12-05 | M | part 1 (the backend) done 2026-12-05: the rule of the evaluation (an error of one model stays on its numbers), the replica's marks, the dividends of a stock leg, the feed's fact about a consumer's own pairs (`Demand.own`) and a notice inside a send, the surface on its own pairs (a cut that comes later, a fill that other pages cannot delay, the rest of a date, a fit told to the chain, the fit by age), the open interest's unsent batch and its pause, the margin property. The plan's four decisions were taken by the owner the same day, each as proposed (requirements, section 3, "WP-1.5R, part 1"); the twelve details as built were decided by the owner the same day, every one as built, with three more: the cost of a change of a view is left until a package adds standing pairs, the sweeps of the open interest get half of the change budget at most (to build with the rule of the day), and SUB-01 and PRC-08 are reworded. Each fix from a test that failed for the reason found. The wire and the page are not changed: part 2, with the fields listed there. Carried: the latest day of the open interest per underlying, with the rule of the day, after the live check that ends 2026-12-08. On the fake broker and made-up inputs: not verified live or on real quotes. **Part 2 was cut in two at the wire (owner, 2026-12-06). The wire half is done 2026-12-06:** the plan's three decisions taken by the owner on 2026-12-05, each as proposed (the live rule of the chain and the ticket from receipt times, as the quote list's; a symbol keeps its working ticket; a state of its own for a sweep of the open interest that was never sent); one change of the wire with part 1's fields, the receipts, the bounds of a view, the source of a row's IV and the count of model failures; the rule of a `Change`, with a statement's number on every message; the chain view's waiting rows kept by key (a fault found with it); a drop of the fake stream that can be held (requirements, section 3, "WP-1.5R, part 2, the wire half"). **The page half is done 2026-12-06, and with it the package:** the five details as built of the wire half decided by the owner with its plan, each as built; a `Change` that could take the place of a snapshot found in the wire half's backend and mended on the owner's word; the base of the topic stores with the live rule and its reason; the rule of a change on the page (numbered statements, a book that takes a statement's windows when it is named, a table read again that keeps its values); the bounds from the head and a refused view that mends itself; the live state of a side, of the price in the bar and of a fit; the control that closed itself; the working ticket behind one guard and one queue, and the symbol that keeps its ticket; the made-up chain of the browser suite in a mode that sends only what changed. Each fix from a test that failed for the reason found, but decision 2, which is a new rule. Looked at by the owner on the fake broker on 2026-12-06: found good, with the stale tint of the light theme made stronger. The eleven details as built were decided by the owner the same day, every one as built (requirements, section 3, "WP-1.5R, part 2, the page half"). Carried: the latest day of the open interest per underlying with the rule of the day, after the live check that ends 2026-12-08; a fit due at the return of the stream. On the fake broker and a made-up chain: not verified live or on real quotes. Proposed as a package on 2026-12-05 (section 8, "From the review of 2026-12-05") |
| WP-1.6 | Ticket and probability panels | M | done 2026-12-07 and closed by the owner the same day, in the frontend alone (requirements, section 3, "WP-1.6"). The plan was approved by the owner on 2026-12-06, with one question answered: three texts that the documents gave WP-1.6 to show and the backend does not make are carried to the backend session. Built: the ticket panel (rows from the record with the evaluated values, totals, every breakeven, the signed limit, the name, Load, Save, Clear, stock and held positions with their price, the switch of cost and now, event dates) and the probabilities column (one model at a time, market-implied first, POP first, each number with its marks, reason, times and notes, the levels, early assignment), drawing the store's live states and `behind`. Looked at by the session in three engines at three sizes, and by the owner twice on 2026-12-07: the feedback of the first look built and seen at the second, the second's built the same day (13 decisions). WB-05, WB-06, WB-08, WB-09 (tickets), WB-12 to WB-15 (frontend part), UI-06 and UI-07 are met. Measured: a market-implied number is not live for up to 28.7 s after a return of the stream (median 17.8 s); a fit due at the return was agreed, for the backend session. Carried: legs kept at zero and left out of the evaluation (WP-1.6Z), beta-weighted figures, and three more sessions the owner named (section 8). On the fake broker: not verified live or on real quotes |
| WP-1.6Z | Legs at zero, and legs left out | S | done 2026-12-10 and closed by the owner the same day, after the owner's look; built 2026-12-09 and 10, on both sides in one session, and looked at by the session in three engines at three sizes. The plan's eight decisions were taken by the owner on 2026-12-09, two of them not as proposed (the feed is asked for such a leg as for any; a ticket in which nothing counts can be saved): requirements, section 3, "WP-1.6Z". Built: a quantity of 0 and the flag `out` in the record, the REST record and the wire (`TicketLeg.out`, one `make gen`); one place on each side where a leg counts (`Leg.counts` with `counted`, and `counts` in `lib/ticket/step.ts`); every figure made from the legs that count, the rows from every leg; the control that leaves a leg out in the quantity pop-up of the ticket and of the chain; the leg kept at zero, removed by the control and by Clear; the stand-in of WP-1.6 gone. Held by a property test of six properties and by the reference market, compared without a tolerance: a ticket with such a leg gives what the ticket without it gives. The 14 details as built were decided by the owner on 2026-12-10, every one as built but the line beneath the legs, which now says the number of legs and the legs out of view at once (built). Found and not repaired: a fault of the accessibility of a ticket with more than four legs (section 8, "From WP-1.6Z"). On the fake broker: not verified live or on real quotes |
| WP-1.7 | Payoff panel | L | **done 2026-12-13.** Part A (the graph with its lines, band, marks, pointer line and controls) built 2026-12-10, the plan approved with every proposal as proposed and D1 decided after a trial: an own canvas, not ECharts (requirements, section 3, "WP-1.7, part A"). Between the parts, WP-1.7S (the workbench's vertical space, 2026-12-11 to 13). **Part B (the table, the maximised panel, PRF-02, the close) built 2026-12-13** in one session, in the frontend alone, the plan approved by the owner with its proposals P1 to P8 as proposed, a checkpoint before PRF-02 (requirements, section 3, "WP-1.7, part B"; section 8, "From WP-1.7, part B"). PRF-02 measured: every step within 96 ms in the three engines, on the loopback address, on an idle machine (`docs/measurements.md`). `make check` twice, `make properties` twice, `make e2e` in full (399 of 399); looked at by the session in three engines at three sizes, light and dark; committed on the owner's word (84c4f0c). The owner's look the same day: five points, built the same day (section 8, "From WP-1.7, part B"). Sized M in the plan; it took two sessions and WP-1.7S between them. On the fake broker: not verified live or on real quotes, nor on a LAN |
| WP-1.7S | The workbench's vertical space | L | all five stages built: S1, S2 and S3 2026-12-11, S4 and S5 2026-12-12; S4 and S5 committed on the owner's word the same day; at the owner's look the tabs of S5 were replaced by panels the person collapses (decided and built 2026-12-13; section 8, "From WP-1.7S, S5 changed"), looked at by the owner ("Collapsable windows look good") and committed on the owner's word the same day. Decided as a package on 2026-12-11 (owner): the five stages of the session on vertical space, between the two parts of WP-1.7, in the frontend alone. What is built is decided (product definition 6.3, "Decided 2026-12-11"); the stages are in section 4 and their briefs in section 8, "From the session on vertical space". **S1 (the top line and the chain) and S2 (the payoff's rows) built 2026-12-11** in one session, in the frontend alone, with four decisions of the owner on its plan (product definition 6.3); at 1440 by 900 the plot is 268 px high (204 before; measured); `make check` twice and `make e2e` in full (336 of 336) on the final tree, looked at by the session in three engines at three sizes; committed (706cddf). The owner looked the same day (Safari too): ten points, then one more at a second look, built after it in the same session and committed (section 8, "From WP-1.7S, S1 and S2"); **S3 (the ticket and the probabilities) built 2026-12-11** in a session of its own, in the frontend alone, with three decisions of the owner on its plan (product definition 6.3); at 1440 by 900 the ticket is 293 px high (399 before) and the plot 374 px (268; measured); looked at by the session in three engines at three sizes, then by the owner the same day: the compact row became boxes, built the same day ("otherwise the decisions made are good"); not committed (section 8, "From WP-1.7S, S3"); **S4 (the pointer window) and S5 (tabs on a narrow or short right side) built 2026-12-12** in a session of their own, in the frontend alone, the plan's proposals approved by the owner (product definition 6.3); at 1440 by 900 the plot is 432 px (374; estimated 430), at 1024 by 600 375 px on the Payoff tab (142 below the ticket; estimated 340; measured, the three engines alike); `make check` twice, `make e2e` in full (363 of 363) and `make properties` on the final tree; looked at by the session in three engines, light and dark; committed on the owner's word the same day; the owner looked at the final tree after S5 changed (2026-12-13, "Collapsable windows look good"). Part B of WP-1.7 builds on it (2026-12-13). Held in three sessions, as proposed |
| WP-1.7R | Fixes from the review of 2026-12-14 | L | **done 2026-12-18, all five parts:** parts 1a, 1b and 2 done 2026-12-14, part 3a 2026-12-17, part 3b 2026-12-18 (below). **Decided as a package on 2026-12-14 (owner), in the parts the review and the coordinating session proposed** (section 8, "From the review of 2026-12-14"; section 4): **part 1a (the backend's numbers) done 2026-12-14** in one session, in the backend alone, the plan approved by the owner with its five proposals as proposed (requirements, section 3, "WP-1.7R, part 1a"; section 8, "From WP-1.7R, part 1a"): the margin paired by the legs' quantities (an evaluation of 1,000 condors 2.3 ms where it took 270 s, measured), the threshold of a profit carried by the line, one level over the whole line, a level compared in the logarithm, the short strikes on balance, the sums of a line with later legs on points of their own, no units and no limit without a new leg that counts, numpy's warnings as errors; ten details as built were decided by the owner the same day, every one as built but the oracle's property, which had a gap and was mended (section 8); on made-up inputs and the fake broker: not verified live or on real quotes, no page looked at; **part 1b (the backend's concurrency) done 2026-12-14** in one session, in the backend alone, the plan approved by the owner with its five proposals as proposed (requirements, section 3, "WP-1.7R, part 1b"; section 8, "From WP-1.7R, part 1b"): a set of the surface that is asked beside others judged by the values the last fit took (a newly chosen date has its probability after 1.66 s where it took 31.36 s, measured on the fake broker), a batch of a sweep that waits for its turn at the change budget waited for 90 s and not given up at 30, the fill after a return over when what was granted at the session's opening outside a share is sent, the sweeps' share refused at the load when it holds no batch with its removal; eight details as built were decided by the owner the same day, every one as built (section 8); on the fake broker and the virtual clock: nothing live, no real quotes, no page looked at; **part 2 (the wire) done 2026-12-14** in one session, in the backend, the `.proto` files and the generated trees, the plan approved by the owner with its five proposals as proposed (requirements, section 3, "WP-1.7R, part 2"; section 8, "From WP-1.7R, part 2"): a grid asked with `strikes` has the strikes of its legs among its prices, on top of the bounds (the reviewer's SPX butterfly reads −$40, $460, −$40 at its strikes at ±20 %, through the route), the grid's answer names each expiration with a leg whose shifted IV was held at the floor, the grid's bounds travel on the ticket's topic, the comment of `open_interest_unsent` names its three causes, and the fake broker has a cheap stock; every field an addition with a default that keeps the answer of before, the page unchanged and its browser suite passing as it was; six details as built were decided by the owner on 2026-12-15, every one as built (section 8); on the fake broker and made-up inputs: nothing live, no real quotes, no page looked at; part 3 (the page) in two sessions (decided 2026-12-15, owner): 3a the payoff, 3b the ticket; **part 3a (the payoff) done 2026-12-17** in one session, in `frontend/` alone, the plan approved by the owner with its seven proposals as proposed (requirements, section 3, "WP-1.7R, part 3a"; section 8, "From WP-1.7R, part 3a"): nothing of a ticket that is gone stays drawn, a collapsed payoff asks nothing, the badge says what the asking waits for, the line at expiry exact at any range (the reviewer's butterfly reads −$40, $460, −$40 at its strikes at ±20 %, with 1 and with 300 contracts a leg), a row of the table and a stop of the keys for each strike, the words "floor" and "estimated", the P/L axis whole at seven figures, the payoff's store under unit tests, a new date's probability within 10 s in the browser tests; on the fake broker: nothing live, no real quotes; PRF-02 taken again on 2026-12-17, every step within 63 ms; looked at by the owner on 2026-12-17 ("All behaves right"), with one change asked and built: long and short strikes told apart; **part 3b (the ticket) done 2026-12-18** in one session, in `frontend/` alone, the plan approved by the owner with its six proposals as proposed (requirements, section 3, "WP-1.7R, part 3b"; section 8, "From WP-1.7R, part 3b"): the limit off where no new leg counts, one rule of rounding (a mid on the half cent is one price in the row, the ticket and the limit's steps; half dollars by their size, the payoff's too), the control of stock by the keys, Save asking before it replaces a saved ticket of other legs, a ticket deleted elsewhere going from the page with a word (reproduced first with two windows), nine of the smaller findings, 90 s for the accessibility test; a load of a saved ticket deleted elsewhere no longer empties the working ticket (found); on the fake broker: nothing live, no real quotes; looked at by the owner on 2026-12-18 ("All works very well"). Each part a session of its own, and its open decisions put to the owner in its plan. Proposed, not decided: the whole package before WP-1.8 (the review named the margin's pairing, the payoff's store and a working ticket that is deleted elsewhere as what must come before it); before WP-1.9 all but what its text lets wait until after R1 |
| WP-1.8 | Symbols, watchlists, windows | L | **done 2026-12-23, all seven parts** (1, 2, 2b, 3, 3b, 4 and 5), each a session of its own. **The scope was decided by the owner on 2026-12-19** in a session that built nothing (twelve decisions: requirements, section 3, "The scope of WP-1.8"; product definition 6.3, "Decided 2026-12-19"; API-07, SUB-05, UI-01, UI-02, VOL-04 and WB-09 reworded), with a stated live check of the broker's search and watchlists run the same day (note B, addendum 2026-12-19) and the session's plan approved, placed by the coordinating session the same day (section 4; the briefs in section 8, "From the session on the scope of WP-1.8"): **part 1 (the broker's side) built 2026-12-19** in one session, in the backend alone, the plan approved by the owner with four decisions, two of them not as proposed (requirements, section 3, "WP-1.8, part 1"; section 8, "From WP-1.8, part 1"): the search of symbols, the person's lists and the published lists' names and sizes as neutral calls, three entries of the allow-list, the fake's documents, the recording and the replay, the broker's IV rank in the market metrics, 14 more requests in `tools/broker_check.py`. `make check` twice (2,399 backend tests and 620 of the frontend each time; load average 2.6 to 3.1 and 3.3 to 1.7), `make properties` twice (46 passed each time; load average 1.7 to 2.1 and 2.1), `make e2e` once in full (512 of 512, none run again; load average 2.1 to 3.3): nothing of the page changed, and the known 503 of a page that has left its symbol did not show. No live call in the build. **The owner ran the check the same day (32 requests, all answered) and it settled what was open:** the published lists state a size under `watchlist-entry-count`, a share class is read under its name `BRK/B`, the broker's fund mark is true or absent; the parser and the fake follow (section 8, "From WP-1.8, part 1", "The owner's run"; note B); **part 2 (the lists and the wire) built 2026-12-19 and 20** in one session, in the backend and on the wire, the page unchanged, the plan approved by the owner with its fourteen proposals and the one on the unstable test, every one as proposed (requirements, section 3, "WP-1.8, part 2"; section 8, "From WP-1.8, part 2"): migration 0005 (the lists, their entries with a kind and the mark "collect open interest", the symbols seen), the routes of the lists, of the copy from the broker and of the search with the own symbols first, the metrics of a whole list 50 symbols a request, the broker's rank and the next earnings date in a list's rows and the rank in the chain's head, the topic `watchlists`, a list shown as a subscription of `quotes` by its id, a selection that refuses a symbol the broker does not know, the wait of a grid, a probability and a save until the ticket can be valued (24 grids of 24 of tickets that no window shows were refused, and are answered), a chain route without a symbol in its path beside the old one, `PublicWatchlist.group` gone, three words of the browser suite's test control, and the unstable test of the open interest mended in its rig, its bound not widened; one `make gen`. `make check` twice (2,475 backend tests and 620 of the frontend each time; load average 1.2 to 1.3), `make properties` twice (46 passed each time; 1.0 to 1.3), `make e2e` once in full (512 passed, 1 skipped by its own rule, none run again; 1.2 to 2.2), and no 503 of a page that has left its symbol. SUB-05 is closed for the lists on the fake broker. On the fake broker and the virtual clock: nothing live, and no page reads any of it yet; the sixteen details as built were decided by the owner on 2026-12-20, every one as built but one, the list's look for due metrics, which became a setting and was built the same day; of four things found and not built one is to be placed before part 4 (the registry keeps "not found" for the day) and one is a note for the coordinating session (the API tests' rig runs the fits in the real pool against the virtual clock): section 8; **part 2b (the registry keeps "not found"; the API tests' rig) built 2026-12-20** in one session, in the backend and its tests alone, no route, no wire, no page, the plan approved by the owner with its four decisions as proposed (requirements, section 3, "WP-1.8, part 2b"; section 8, "From WP-1.8, part 2b"): the instruments registry keeps the broker's "not found" for its day, for every document, and a symbol chosen at the box asks again ("Long list" shown again asks no instrument, where it asked 96; a broker that could not be asked is asked again, as before); then a look at the API tests' rig by probes (of 368 tests 21 ran a task of the real pool, 15 of them never saw its answer, four waited 42 to 45 s of the virtual clock for the half second a worker takes to start, and one failed when a fit took 200 ms more), and on the owner's word the rig runs the pool's tasks in place, with the real pool in two tests that are about it; no bound widened; `make check` twice (2,486 backend tests and 620 of the frontend each time; load average 1.25 to 1.58), `make properties` twice (46 passed each time; 1.36 to 1.58), `make e2e` once in full (512 passed, 1 skipped by its own rule, none run again; 1.44 to 3.31); on the fake broker and the virtual clock: nothing live; **part 3 (the windows) done 2026-12-20** in one session, in the page, and of the backend the chain's old route taken out, the plan approved by the owner with its thirteen proposals, every one as proposed (requirements, section 3, "WP-1.8, part 3"; section 8, "From WP-1.8, part 3"): every window follows the shared symbol and one can be unlinked (`link=off` in its address), the address at the opening, `ticket=ID` once, a hidden window that asks for nothing, a wrong symbol and a broker that cannot be asked said at the box and moving no window, an edit that waited not made on another ticket and that said, the page's open requests ended when it leaves a ticket (the refused grid of 2026-12-18, reproduced on demand and mended), one ticket of a symbol also from two windows; UI-01, UI-02 and API-07 are closed on the fake broker; `make check` twice (2,482 backend tests and 644 of the frontend each time; load average 0.9 to 1.1 and 4.1 to 2.0), `make e2e` in full three times (592 passed and 1 failed, then 593 and 593 passed; the failure comes most likely from a button that jumps while a row wraps, which is older than the part and is written down with its remedy), `make properties` once (46 passed; 3.4 to 3.0); looked at by the session in three engines at three sizes and by the owner the same day ("it all works very well", of a link by the symbol); the five details as built decided by the owner the same day, every one as built; on the fake broker: nothing live, no real quotes; **part 3b (a link by the ticket) decided as a part of its own at that look,** with a brainstorm first: **the brainstorm done 2026-12-20** in a session that built nothing, with eight decisions of the owner and the details a to h of the build agreed (requirements, section 3, "WP-1.8, part 3b, the brainstorm"; product definition 6.3; section 8, "From the brainstorm of WP-1.8, part 3b"); UI-02 and API-07 are open again until the build closes them; **the build done 2026-12-21** in one session with a checkpoint (the owner's `/context` there: 32 %), on Opus 5.5, in the page and, of the backend, the ticket selected last for each symbol, with no change of the wire and no `make gen`; the plan approved by the owner with its eight proposals, every one as proposed (requirements, section 3, "WP-1.8, part 3b, the build"; section 8, "From WP-1.8, part 3b, the build"). An unlinked window keeps its own symbol and its own ticket, with the id in its address. Clear, New and Copy make a new ticket, and the old one stays in the list. The menu "Tickets" lists the symbol's working tickets above the saved ones, with a delete. A linked window comes back to a symbol with the ticket selected last there. The ticket's first row stays one line at 1024 by 600. SUB-05 of two tickets side by side was measured on the fake broker: +4 pairs on the same expiration, +98 on another. UI-02, API-07 and the working tickets of WB-09 are closed again. `make check` twice (2,485 backend tests and 668 of the frontend each time; load average 2.74 to 2.69 and 2.69 to 1.10), `make properties` once (46 passed; 1.12 to 1.18), `make e2e` in full (617 passed, 1 skipped by its own rule, none run again; 3.79 to 2.74), after four full runs with one failure each, read and mended (section 8). Looked at by the session in three engines at three sizes, light and dark. Looked at by the owner the same day ("Everything in the look works good"), and the four details as built decided by the owner, every one as built; one older test was mended on the owner's word. On the fake broker: nothing live, no real quotes; **part 4 (the box's pop-up) done 2026-12-22** in one session with a checkpoint (the owner's `/context` there: 31 %), on Opus 5.5, in the page alone, with no change of the backend or the wire and no `make gen`; the plan approved by the owner with its eight proposals, every one as proposed (requirements, section 3, "WP-1.8, part 4"; section 8, "From WP-1.8, part 4"). The symbol box finds a symbol while it is typed: the own lists and the symbols seen at once, the broker's matches under them after a pause of 400 ms. Its pop-up shows the chosen watchlist, kept in the browser, with its rows; what is not quoted is muted. The broker's rank fills the top line, named as the broker's with its time. The search of WB-09 is closed. SUB-05 of a list in the pop-up was tested on the fake broker: 9 pairs for "Core", none once it is closed or the page is hidden. `make check` twice, `make properties` once, `make e2e` in full (677 passed, 1 skipped by its own rule, none run again), then after the look's changes `make check` twice and `make e2e` in full again, the same; load averages in section 8. Looked at by the session in three engines at three sizes, light and dark, and by the owner on 2026-12-22 ("Everything else works and looks very good"), who asked three changes, built the same night (a watchlist's button left of the box, the label "Watchlist:", the earnings date whole with its days), and two wishes for later sessions (section 8). On the fake broker: nothing live, no real quotes; **part 5 (the screen "Watchlists") done 2026-12-23** in one session with a checkpoint (the owner's `/context` there: 41 %), on Opus 5.6, in the page alone, with no change of the backend or the wire and no `make gen`; the plan approved by the owner with its twelve proposals, every one as proposed (requirements, section 3, "WP-1.8, part 5"; section 8, "From WP-1.8, part 5"). The own lists are made, renamed, filled, thinned, put into another order, deleted, and copied from the broker, each edit one request with the list's revision; what is refused is said and not made again by itself. A click on a row moves the windows that follow, a double click also opens the workbench in this window (asked at the look). A fault of part 4 was found and mended: the rows of a shown list were asked for anew at every edit of any list, also in the box's pop-up. WB-09 and UI-04 are closed. On the final tree of the code, one run after the other: `make properties` once (46 passed; load average 3.39 to 2.49), `make check` twice (2,485 backend tests and 710 of the frontend each time; 2.49 to 2.54, and 2.25 to 1.71), `make e2e` in full between them (758 passed, 1 skipped by its own rule, none run again, 21.8 minutes; 2.54 to 2.25). Looked at by the session in three engines at three sizes, light and dark, and by the owner on 2026-12-23 ("Everything else looks very good"), whose wishes for columns, sorting and filtering are written down for the coordinating session (section 8). On the fake broker: nothing live, no real quotes. Sized S in the plan of 2026-11-22; nothing of a watchlist or a symbol search existed (found 2026-12-18) |
| WP-1.8R | Fixes from the review of 2026-12-23 | L | **done 2026-12-25, all three sessions.** **Session 1 done 2026-12-23** (the backend and the wire, with the package's one `make gen`; section 8, "From WP-1.8R, session 1", which lists what the page can read now); **session 2 done 2026-12-24** (the page's lists, and the link from the box's pop-up to the screen "Watchlists"; in the page alone; section 8, "From WP-1.8R, session 2", with what session 3 is to know and a fault of the browser's way back that it found); **session 3 done 2026-12-25** (the windows, the workbench and the chain's mark, with the three things found after the review; in the page alone; section 8, "From WP-1.8R, session 3"); PRF-08 and PRF-02 taken again and the owner's look the same day ("Everything seems to be good on the look"). **Decided as a package on 2026-12-23 (owner), in three sessions** (requirements, section 3, "The review of 2026-12-23"; section 8, "From the review of 2026-12-23"; section 4): session 1, the backend (part 1) with the wire and the package's one `make gen` as its last step (part 2), on Fable 5.2; session 2, the page's lists (part 3a), on Opus 5.5; session 3, the windows, the workbench and the chain's mark (part 3b), on Fable 5.2. The fixes named in each part are proposals but for the six points decided with the package; each part's plan puts them to the owner. The order: session 1, then 2, then 3 (decided 2026-12-23, owner) |
| WP-1.8H | The broker's IV rank kept by day | S | done 2026-12-25 (below; section 8, "From WP-1.8H"). On the fake broker: no live read was made, and the first one is the owner's backend on a trading day. **Decided as a package on 2026-12-25 (owner):** in the backend alone, on Fable 5.2, right after session 3 of WP-1.8R where that ends before the close of Monday 2026-12-28, else before it: a day that is not kept is lost. From WP-1.4F (note B, addendum of 2026-12-25, proposal 3); the first piece of R3's daily record (section 4) |
| WP-1.8Q | The symbol's quote in the top line | S | **done 2026-12-27,** on Opus 5.6, in the page alone (section 8, "From WP-1.8Q"; WB-18 is new); at the owner's look the five figures became two lines each, right-aligned; the closing runs passed on that page. **Decided as a package on 2026-12-23 (owner): in R1,** after the fixes of the fourth review and before WP-1.9; the room of the line, the source of the figures and what Last is were put to the owner first (2026-12-26). Asked by the owner at the look of WP-1.8, part 4 (section 8, "From WP-1.8, part 4"; section 4) |
| WP-1.9 | R1 acceptance | L | **part 1 done 2026-12-30** (the suites and the measurements 2026-12-28, the owner's readings in Safari and OptionStrat 2026-12-30), in one session that changed no code: the suites pass (2,575 and 753; 46; the browser suite 956 passed, 1 skipped); PRF-01, PRF-02, PRF-03 and PRF-05 are within their requirements on an idle machine, PRF-02 also on a LAN over Wi-Fi in Safari itself (152 ms at the most); PRF-08 has late frames at 400 rows in WebKit as before and, new, while scrolling in Safari itself; the eight structures agree with OptionStrat at expiry again. Twelve differences are written down and none is mended (`docs/acceptance/R1.md`, section 2; section 8, "From WP-1.9, part 1"). **Decided 2026-12-30 (owner), as the session proposed:** PRF-01, PRF-02, PRF-03, PRF-05 and QA-03 are closed for R1; PRF-08 stays closed, Safari's scroll is taken up in part 2; WB-11 and QA-06 wait for part 2 (2.7 there). **Part 2: the trading day of 2026-12-30 done, the morning sitting to come.** One session with the owner at the screen that changed no code: the application looked at on the live broker for the first time (the look, two forced drops, the close, the rank's read at 16:45 and the late session), compared with OptionStrat and the platform on six structures, the feed counted, PRF-08 read again in Safari itself (no frame above 50 ms); three stated checks on the owner's word. **Nine differences are written down and none is mended** (`docs/acceptance/R1.md`, 3.6; section 8, "From WP-1.9, part 2"). Not seen: the morning of a trading day (the open interest over 07:45, the open), which is a sitting of its own. **Decided 2026-12-31 (owner), as the session proposed:** WB-11's tolerance is stated (to the cent at expiry; 2 % before it), WB-11 and QA-06 stay open until the put calendar's loss beyond its debit is mended or decided, **M3 is not reached,** and of the nine differences four come before M3 (the calendar's loss; the ticket without its option of the day from 16:00 to 16:15; the bound of held pairs and the change budget, with the hidden time) and five after it; the coordinating session places them. **In two parts (decided 2026-12-27, owner):** part 1 without a market (the suites, the measurements on an idle machine, OptionStrat at expiry), part 2 the trading day with the owner at the screen, and the record; sized M in the plan of 2026-11-22. What the packages left for it is gathered in its text (section 4, 2026-12-27). On Fable 5.2 (decided 2026-12-23, owner). Before it: the fourth review and its fixes, WP-1.4F and WP-1.8Q (section 10) |

Later releases are planned in section 5 at a coarser grain and get their packages when the
release before them is accepted.

## 3. Testing plan

### 3.1 Layers

| Layer | What is tested | Tools | Runs |
|---|---|---|---|
| Unit | Pure functions: pricing, payoff, probabilities, time model, bar building, stores | pytest, hypothesis; vitest | Every `make check` |
| Properties, new examples | The property tests of the unit layer with inputs drawn anew (`backend/tests/conftest.py`) | pytest, hypothesis with the profile `explore` | `make properties`, before a package is closed, on an idle machine |
| Component | One backend module against the fake broker or a temporary database | pytest with asyncio | Every `make check` |
| Service | Services and routes against the replay broker, with fixed inputs and expected outputs | pytest, HTTP and WebSocket test clients | Every `make check` |
| End to end | The app in a browser against the backend in replay mode | Playwright: Chromium, Firefox, WebKit | `make e2e`, before a package is closed |
| Numerical reference | Agreement with frozen values, an independent library and the platform captures | pytest, marked `reference` | Every `make check`; the capture set only where present |
| Performance | The PRF targets | Scripts that write to `docs/measurements.md` | At the packages named in section 4 |
| Live broker | Behaviour that only the real service shows | Scripts, read-only, rate-limited, run by hand | At WP-0.9, WP-1.9 and release acceptance |
| Side by side | Agreement with OptionStrat and TradingView | Checklists in `docs/acceptance/` | Release acceptance of R1 and R2 |

### 3.2 Test data

The repository holds no market data (GEN-07), so the tests cannot depend on recordings.

- **Synthetic market.** A deterministic generator, committed as code, produces instruments,
  chains, quotes, Greeks, candles and market metrics from a fixed smile and seeded paths. The
  fake broker serves it over the same REST and DXLink shapes as the real one. Every test in
  `make check` uses this source only.
- **Local recordings.** A capture tool stores real sessions in a git-ignored data directory
  named by configuration. The replay broker can serve them. They are used for performance
  runs and for looking at real behaviour, never by `make check`.
- **Platform captures.** The POP, P50 and CVaR captures stay in the `tt` repository. Tests
  that need them are marked `captures`, take the path from configuration and are skipped,
  visibly, when it is absent.
- **Frozen references.** Reference values for the pricing core come with the extracted
  code. They are numbers computed from formulas, not market data, and are committed.

A test run prints how many tests were skipped for missing local data, so a green run is never
mistaken for a full one.

### 3.3 The fake broker

Taken from `tt/tests/fake_tt.py` and extended. It must be able to play these on request:

- token expiry during a session; HTTP 429 with a retry time;
- a dropped stream; a stream that stays connected and falls silent;
- a subscription request beyond the cap; a missing bid or ask; an index without a quote;
- candle history with a gap, a suspect bar and a clock change;
- delayed and out-of-order messages.

### 3.4 Numerical tests

| Subject | Method | Tolerance |
|---|---|---|
| Price, IV, Greeks | Ported tests; frozen `volcalc` values; an independent library as a development-only cross-check | As in the source tests |
| Properties | Put-call parity; monotonicity in strike, volatility and time; bounds; IV round trip | Exact within floating point, or stated per property |
| Surface | Fit recovers a known SVI; butterfly-arbitrage check fires on a constructed case; density integrates to one | Stated per test |
| Payoff | Hand-computed cases for each named structure, with stock and mixed expirations; unlimited flags | Exact to the cent |
| Integrals against simulation | POP, expected P/L and CVaR at expiry: the integral equals a large seeded simulation | Within the simulation's own error |
| Simulation | Same seed, same result; error shrinks with the square root of the path count; common random numbers reduce the difference error | Stated per test |
| Platform replicas | The `tt` capture set | PRB-02 and PRB-03 |
| Time model | The cases of the chart prototype's sixth check, ported: zones, clock changes, the weekday clock change, sessions | Exact |

### 3.5 Frontend tests

- **Unit:** stores, the WebSocket client's reconnect logic, formatting, the time model.
- **End to end:** each workbench and chart behaviour of section 4.13 and 4.14 of the
  requirements as a Playwright test against synthetic data, in three browsers. The prototype's
  checks are the starting point for the chart.
- **Layout assertions:** no page scroll at laptop size, panes scroll on their own, pinned
  rows stay pinned, pop-ups are not clipped, no text overflows its box at the smallest
  supported width.
- **Accessibility:** the automated checks the backtester viewer already uses.

### 3.6 Security tests

- Every route, enumerated from the application, refuses an unauthenticated request; a new
  route without a test fails the suite.
- The WebSocket refuses a wrong origin and a missing session.
- A canary value placed in the environment file never appears in logs, responses, stored
  files or tool results.
- The broker client can only issue requests from an allow-list of methods and paths; the test
  fails if a path that changes account state is added.
- The MCP server lists no tool outside its read-only registry, and the account tools are
  absent when the setting is off.

### 3.7 Performance protocol

Timing runs are made on an idle machine, record the load average, use the synthetic market or
a named local recording, and report median, 95th percentile and maximum. Since 2026-11-27 they also
record the CPU time beside the wall time and the machine they ran on (QA-08), so that the headroom
can be judged for the dedicated machine the product moves to later. The chart prototype
showed that a loaded machine inflates results several times over.

### 3.8 What is not automated

Touch on a real device; the look of a screen; agreement with the reference tools; behaviour of
the real broker in regular hours. Each has a checklist and a named point in the plan.

## 4. R0 and R1 packages

### R0 Foundation

**WP-0.1 Repository skeleton and tooling** (S)
- *Read first:* architecture note, section 8; requirements, sections 3 and 4.19.
- *Build:* `backend/` (Python 3.13, uv, ruff, pyright, pytest, hypothesis) and `frontend/`
  (Svelte 5, TypeScript, Vite, vitest, Playwright) as empty but working projects; `proto/`
  with one message and the generation step for both sides; OpenAPI-to-TypeScript generation;
  `make check` and `make e2e`; the licence check; configuration loading with a documented
  example file.
- *Decide here:* the Protocol Buffers tools for Python and TypeScript. Decided 2026-11-22:
  protoc from `grpcio-tools` with the official Python runtime, and `protoc-gen-es` with
  `@bufbuild/protobuf` (requirements, section 3).
- *Done when:* `make check` is green on the skeleton and fails when generated code is stale.
- *Closes:* QA-04, QA-05, QA-07, GEN-07, GEN-08.

**WP-0.2 Pricing core: extraction** (M)
- *Read first:* code audit, section 1; architecture note, "Extraction of the pricing code";
  product definition, 11.1; then the `volcalc` files named there.
- *Build:* `pricing` with price, IV, Greeks (adding vanna, charm, volga), Black-76, clocks,
  the rate curve and the dividend schedule; the unit conversion at the service edge; each file
  records its source repository and commit.
- *Tests:* the ported tests, the frozen references, property tests.
- *Done when:* the reference values match and no module of `pricing` imports I/O.
- *Closes:* PRC-01 to PRC-04, REF-05, QA-01.

**WP-0.3 Broker interface and REST client** (M)
- *Read first:* broker capability note; code audit, section 2; `tt/tt_capture.py` and
  `tt/tests/fake_tt.py`.
- *Build:* the broker interface; the Tastytrade REST client with token renewal, rate limiter
  and back-off; instruments, chains, market metrics, quote token; the allow-list of calls;
  log redaction; the fake broker's REST side on the synthetic market.
- *Done when:* the client passes against the fake broker including token expiry and 429, and
  the security tests of 3.6 for secrets and the allow-list pass.
- *Closes:* BRK-01, BRK-04, BRK-07, BRK-08 (market part), GEN-01 to GEN-03, GEN-09, SEC-05;
  BRK-09 (the data, `rest_status()`; added 2026-11-22).

**WP-0.4 Stream, feed interface, subscriptions** (L; split after the stream client)
- *Read first:* architecture note, sections 1 and 3; code audit, section 2; requirements,
  section 3, "The session and the subscription manager" and "The stream package, the rest"
  (the decisions of 2026-11-23); section 8 of this plan, "From WP-0.4".
- *Build, part 1:* the DXLink session with reconnect, loss and stall detection; the fake
  broker's stream side with the failure scenarios of 3.3; the capture tool for local
  recordings and the replay broker.
- *Build, rework of part 1* (decided 2026-11-23; requirements, section 3): the session without
  a subscription set and without pacing, with a hard cap; the application's own event
  records; `data_time()`; zstd for recordings.
- *Build, part 2:* the feed interface (declarative demand, plain batches, connection state)
  with its in-process implementation; the subscription manager with budget, reserve, priority
  classes, pacing, the refill of a session by class, and use reporting.
- *Done when:* a dropped or silent stream recovers with the full demand restored and the gap
  reported; demand beyond the budget reduces the lowest class first.
- *Closes:* BRK-02, BRK-03, BRK-05, BRK-06, SUB-01 to SUB-03, SUB-07. BRK-06 and SUB-07 are
  closed here for the data (`StreamStatus`, the state items, the use report); WP-0.7
  publishes them and WP-0.8 shows them, as with BRK-09 (decided 2026-11-23).
- *Part 1, done 2026-11-23:* BRK-03 and BRK-05 have their tests, and BRK-06 its data. As
  built, the session restores the subscriptions itself, and the first "done when" sentence
  holds at the session (`tests/broker/test_stream_recovery.py`). After the rework the
  manager restores them, and the sentence is tested on manager and session together. Part 2
  brings SUB-01 to SUB-03 and SUB-07 and the second sentence.
- *Rework and part 2, done 2026-11-23:* the session holds no subscription set and has the
  hard cap; the event records with their conversion (`s3t.broker.tastytrade.convert`);
  `data_time()`; recordings in zstd; the feed interface, the budget and the in-process feed
  (`s3t.subs`). Both "done when" sentences are tests of manager and session together
  (`tests/subs/test_feed_recovery.py`, `tests/subs/test_feed.py`). SUB-01 has its rule test
  (`tests/test_repo.py`). The decisions are in the requirements, section 3; the proposals
  of the package were confirmed on 2026-11-24. One live check of the session ran after the rework (note B, addendum). The
  manager was not run against the live server: WP-0.9.

**WP-0.5 Market state and instruments** (M)
- *Read first:* broker capability note, sections 3 to 5; requirements 4.4; `s3t.subs.feed`
  and the records in `s3t.broker.interface` (the market state is the reader of everything).
- *Build:* the instrument model for stocks, ETFs, indexes and their options, shaped for
  futures; the latest-value store; the dirty set and the flush at the feed's period; the rule
  for a missing bid or ask through to the wire format.
- *Done when:* instruments of SPY, SPX and one futures option root parse into the model, and
  a flush sends only changed rows.
- *Closes:* MKT-01 to MKT-03, MKT-07, GEN-10. MKT-03 and MKT-07 are closed here for the data
  and the wire message (`QuoteRows`); WP-0.7 sends it. GEN-10 is closed for the backend and
  the wire; the stores are WP-0.6.
- *Review of MKT-01 (R), 2026-11-24, by Claude:* each item of its list has its place in the
  model. Per-expiry underlying, exercise style, settlement type, multiplier and tick rules are
  fields of `Expiration`; the settlement instant is `settles_at`. Two limits: an equity chain
  states no exercise style (`Instruments.exercise` reads it), and the style that the broker
  states for /ES weeklies looks wrong (section 8). Seen on the documents of /ES only for
  futures.
- *Done 2026-11-24:* the instrument model (`s3t.broker.instruments`) and the reading of the six
  documents, so that the broker interface returns typed records except for the metrics; the
  market state and the flush (`s3t.market.state`); the registry and the settlement rule; the
  missing-bid rule from the broker's wire to `proto/s3t/wire/v1/market.proto`, checked in both
  languages. SPY, SPX (three roots) and all 54 expirations of the /ES options parsed from the
  live documents (two read-only runs, note B, addendum "WP-0.5, live"). One reading fault was
  found in the first, fixed offline, and confirmed fixed in the second. The proposals of the
  package were confirmed on 2026-11-24, with two changes: the settlement rule for a date
  without a session, and a chain that names what it leaves out (requirements, section 3).

**WP-0.6 Storage, configuration, reference data** (M)
- *Read first:* architecture note, section 4; requirements 4.5 and 4.9.
- *Build:* the SQLite state store with numbered migrations and a backup that works while
  running; the exchange calendar with sessions, holidays and early closes per instrument
  class; the FRED download with cache and the flat-rate fallback.
- *Done when:* migrations apply from empty and from the previous version; the calendar
  answers session questions for a holiday week and both clock changes.
- *Closes:* STO-01, STO-02, STO-07, REF-01, REF-04. STO-01 is closed for the file and its rule; the
  tables come with their packages. REF-01 and REF-04 are closed for the data; WP-0.7 publishes it
  and WP-0.8 shows it. GEN-10 is closed for the stores.
- *Done 2026-11-25:* the state store with its migrations, its backup and the settings (`s3t.store`);
  the exchange calendar (`s3t.refdata.calendar`), which also is the `SessionTimes` of the settlement
  rule; the rates with download, cache, selection and fallback (`s3t.refdata.rates`); holidays and
  early closes in the fake broker; `[calendar]`, `[rates]` and `paths.backup_dir`. Both "done when"
  sentences are tests: `tests/store/test_migrate.py`, `tests/refdata/test_calendar.py`. "From the
  previous version" is shown on a list of the test's own, because there is one real migration, and
  a standing test covers each real one that is added. The calendar placed all 17,193 real SPY bars
  of the chart prototype in a session, and FRED answered one live check (note B, addendum
  "WP-0.6"). The proposals of the package were confirmed on 2026-11-25 (requirements, section 3,
  and the wording of STO-07 in 4.9).

**WP-0.7 API shell, login, WebSocket** (M)
- *Read first:* architecture note, sections 3, 5 and 6; requirements 4.10 and 4.11.
- *Build:* the FastAPI application; login with an argon2 hash and a session cookie; the
  listen address from configuration; the health route; serving the built frontend; the
  WebSocket with Protocol Buffers messages, the JSON development mode, topics with snapshot,
  changes and resubscribe; the `status` and `quotes` topics, with the REST state of BRK-09 in
  `status` and in the health route; the tier declaration that hides or marks features
  (GEN-04); the choice of the live, the fake or the replay broker in the configuration (the
  replay needs the name of a recording), with the mark of GEN-11 in `status`; the stream
  state of BRK-06 and the subscription use of SUB-07 in `status` and in the health route.
- *Decide here:* whether pyright's strict mode applies to `api` (requirements, section 3,
  linting).
- *Done when:* the security tests of 3.6 for routes and the WebSocket pass, and a client that
  reconnects gets fresh snapshots.
- *Closes:* API-01 to API-05, API-08, SEC-01 to SEC-03, SEC-06 to SEC-08, GEN-04, GEN-05
  (structure), QA-02; BRK-06, BRK-09, SUB-07 and GEN-11 (published).
- *Review of API-08 (R), 2026-11-25, by Claude:* the message layer (`s3t.api.channel`) knows a
  carrier of two methods and a codec. Its tests run on a carrier in memory. A rule test keeps the
  web framework out of it and out of the topics. What another carrier would replace is `s3t.api.ws`,
  and on the browser's side the connection module of WP-0.8.
- *Review of GEN-05 (R), 2026-11-25, by Claude:* only the structure. `pricing` is imported by the
  fake broker and by `refdata.rates`; a rule test keeps scipy and the error function out of every
  other module, and numpy and `pricing` out of `api` and `system`. The services that compute come
  with R1.
- *Done 2026-11-25:* the composition (`s3t.system.backend`), the process (`python -m s3t`), login and
  sessions with migration 0002, the guard, five routes, the built frontend, the message layer with
  both codecs, the topics `status` and `quotes`, the tier declaration, the health route, the choice
  of broker, a daily copy of the state file. Both "done when" sentences are tests:
  `tests/api/test_security.py` and `test_quotes.py` ("a client that comes back gets fresh
  snapshots"). The guard, the login, the topics, the message layer and the composition were checked by
  changing them: 48 faults were put in one at a time. The tests missed four, and have a case for each
  since; one made its test hang, and it fails now. The browser suite runs against the real backend in
  three engines; with the origin check switched off, its test of another origin failed in all three.
  **Open:** SEC-06 on Linux; API-05 for the topics of later packages. The proposals of the package
  were reviewed with the owner on 2026-11-26 and 2026-11-27, and decided with three changes
  (requirements, section 3, "The API package").
  Two things of earlier packages were changed: a fault of `Instruments` (a failed read was kept when
  its caller had gone), and `StreamStatus` has `stalled` and three fault counts.

**WP-0.8 Frontend shell** (M)
- *Read first:* code audit, section 3; product definition, 6.3 ("All screens"); the
  backtester viewer's shell, tokens and stores.
- *Build:* the shell with top bars and status bar; hash routing with one address per screen;
  the WebSocket client module and one store per topic; the login screen; the design tokens;
  a status screen showing connection, subscription use and a live quote list; the REST state
  of BRK-09 in the status bar; the "SYNTHETIC DATA" mark of GEN-11 in the status bar and
  every screen header; a Prettier check with its Svelte plugin in `make check`, added first.
- *Done when:* a quote changed in the fake broker appears in the browser, the connection
  loss is shown and recovered from, in three browsers.
- *Closes:* UI-03, UI-05, BRK-06, BRK-09, SUB-07 and GEN-11 (shown); the base for UI-01,
  UI-04, UI-08 and UI-10. Added in the review (2026-11-27): UI-12 for the screens of R0, and
  REF-01, REF-04 and GEN-03 (shown), which WP-0.6 and section 8 had given to WP-0.8.
- *Review of UI-03 (R), 2026-11-27, by Claude:* one module opens the WebSocket,
  `frontend/src/lib/connection.ts`, and only `src/stores/connection.svelte.ts` uses it. A store of
  a topic subscribes there and never sees the socket: `status.svelte.ts` for `status`,
  `quotes.svelte.ts` for `quotes`. The carrier is an interface of two calls, so another carrier
  would replace `webSocket()` and nothing else (API-08, the browser's side).
- *Done 2026-11-27:* the Prettier check, first (the existing files already followed it); the
  connection module with its rules (subscription numbers, resubscription after a reconnect, the
  15 s silence, the wait from 0.5 s to 8 s, `Bye`, a refused handshake, `Refused`, the JSON form
  by `?wire=json`); the stores of `status` and `quotes`; the login screen; hash routing; the
  viewer's tokens with one spacing scale; the shell with top bar and status bar; the status screen
  with the stream, the subscription use, the REST state, the rates, the calendar, the data tiers
  and a live quote list with its stale marks; the information icon as a native popover; the dev
  server's proxy. For the browser suite: one backend per engine, and a test control in
  `backend/tools/e2e_backend.py` (restart the backend, drop the stream, set a quote), with
  `serve(stop=)` and the fake's `fixed_quotes`. Both "done when" sentences are tests in three
  engines (`frontend/e2e/live.spec.ts`): a bid and ask set in the fake show on the screen to the
  cent; a restart of the backend shows the loss in the top bar and the status bar, marks the
  quotes stale, and the app comes back with fresh snapshots. A drop of the broker's stream shows
  its reconnect and gap, and `?wire=json` gives text frames and the same screen. The JSON test
  failed once in Firefox, by a race in the test itself (a frame of the page before); it keeps the
  frames per socket since, and passed nine runs in a row. The test of the loss failed with a fault put in the loss mark, and again
  with one put in the live rule; three faults put in the connection module each failed a unit test. The status screen was looked
  at once, in Chromium at 1440 by 900; that look found an explanation box cut off at the window's
  edge, which is fixed and is now a test. M0 holds on the fake broker: **nothing of this package
  ran against the live broker** (WP-0.9). The proposals are in the requirements, section 3, "The
  frontend shell".
- *Review, 2026-11-27, with the owner:* four proposals decided, two of them changed (requirements,
  section 3, and product definition 6.3). The status bar keeps its order and is compact: short
  texts, each with its whole sentence when pointed at. A row that is not live is greyed as a whole.
  Times are the exchange time of the instrument by default, and the user can choose local time,
  UTC or a zone by its name (UI-12, new; CH-06 widened). JetBrains Mono is the font of prices, a
  named exception for OFL-1.1. Built the same day: the time choice in the top bar, every time with
  its zone, and tests for each in three engines. In WebKit, Enter in the field of a zone went to
  the open list of suggestions, so a listed name applies as soon as it is typed or picked. Later
  the same day the other proposals were decided as proposed, the exchange zone of an instrument
  among them, except one: the accessibility checks came now (`frontend/e2e/a11y.spec.ts`, WCAG 2 A
  and AA, both themes, three engines), with `axe-core` as a named exception. They found three
  faults, all fixed: a panel that scrolls was out of the keyboard's reach, the grey of a stale row
  and the faded old figures of the status bar had too little contrast.

**WP-0.9 R0 live measurements and acceptance** (S)
- *Do, read-only and rate-limited, on a trading day:* how the subscription cap counts; REST
  rate limits; stream behaviour in regular hours; a full day without restart with memory
  recorded; reconnect after a forced drop; throughput of the reader together with IV
  inversion for a subscribed expiration.
- *Write:* the results into the broker capability note and `docs/measurements.md`; changes to
  budgets or limits into the requirements.
- *Closes:* PRF-09, QA-08, and the "to measure" points of the requirements for R0.
- *Decided at the start, 2026-11-27, by the owner:*
  - Nothing goes past a published limit: no probe of the cap, of the change limit or of a sixth
    session, and no burst of REST requests. How the cap counts is not measured, by decision, and
    the budget keeps counting pairs (requirements, section 3, "The live measurements").
  - The REST limits come from the documentation and the response headers.
  - A rehearsal on 2026-11-27, the half day after Thanksgiving; the measured day on Monday
    2026-11-30, with the machine idle.
  - The owner looks at the app during a run.
- *Decided later the same day, by the owner:*
  - The memory bound is observed, not a limit, and 1,024 MB stays.
  - PRF-09 is a run across every session, not a trading day: 25 hours from Monday 08:45 New York,
    with /ES in the demand.
  - Every timing records its CPU time and the machine, for the headroom on another machine.
  - The three proposals of part 1 as proposed:
    - the IV figure is the cost of a stand-in;
    - the stream's rate-error rule stays;
    - QA-08 is closed by review.
- *Split:* part 1 builds the tools and the memory bound and makes the short checks and a rehearsal.
  Part 2 is the day run of 2026-11-30 and its write-up.
- *Part 1, done 2026-11-27:*
  - **The memory bound of PRF-09,** which did not exist: `[process] memory_bound_mb`, a watch in
    `s3t.system.process` and `process` in the health route. Decided by the owner the same day: the
    bound is observed and limits nothing, and 1,024 MB stays.
  - **The day run,** `backend/tools/live_day.py`, with `tools/day_measures.py`. It runs the backend
    with a consumer of about 2,200 pairs (2,008 in the rehearsal, before /ES was added) and
    measures every minute. It forces drops at set times,
    takes a pair out of the demand once, and summarises a run (`--summary`).
  - **`tools/timings.py`:** the calendar, the parse of the chains, and the capacity of the reader by
    replaying a recording at multiples of its pace.
  - **Additions to the checks:** `broker_check.py` (the headers, 50 symbols of metrics, an AM /ES
    option, the chains of /NQ, /CL and /GC) and `stream_check.py` (the field lists before a
    subscription, `--candles DAY`).
  - **Read live** (note B, addendum "WP-0.9"):
    - the extended broker check (18 requests, no 429, no header that states a limit);
    - the stream check in regular hours;
    - a recording of 10 minutes;
    - the rehearsal from 10:00 to 13:30 New York: 2,008 pairs, two forced drops, one removal; no
      loss, no stall, no rate error. Memory 140 to 163 MB.
  - **Read in documents:** the broker's published limits, and the DXLink errors, which name no rate
    or cap error.
  - **Timed at 13:30 New York, idle by the 1-minute load:** the calendar, the chains (15 ms at most
    for SPX, against PRF-05's 50 ms) and the reader (about 49,000 events a second without a loss).
  - The rehearsal's timings were taken under load and are not measurements.
  - **Not done yet:**
    - PRF-09 itself (a full day);
    - the candle check of the early close;
    - the owner's look at the app on the live broker.
- *Part 2, for 2026-11-30:*
  - **The owner** starts `cd backend && tools/day_run.sh` (added 2026-11-30) at any time before
    08:45 New York (15:45 local). It waits until then, keeps the machine awake and runs
    `tools/live_day.py`, for 25 hours by default. The run listens on port 8790, so that it does not
    meet the backend's 8740 or the browser suite's 4178 to 4183 (decided 2026-11-30, owner).
    - The machine is idle from 09:30 to 16:00 New York; the night needs no idle machine.
    - The owner looks at the app at the drops, 10:30 and 14:30, and once in the late session.
  - **The follow-up session:**
    - `live_day.py --summary` over the whole run and over 09:30 to 16:00, with the CPU per event
      and the loop's share of a core;
    - `timings.py` again, with CPU time, on an idle machine;
    - `stream_check.py --candles 2026-11-27`;
    - the rows of `docs/measurements.md`;
    - PRF-09 closed, and the status set to done. QA-08 is closed by review, decided 2026-11-27.
    - Two fixes found during the run of 2026-11-30, to be made after it ends (owner, 2026-11-30):
      - **FRED refuses the rates client's User-Agent** `s3t/<version>`: since the weekend the
        server resets the stream at once, while the same request with curl's agent or httpx's
        default `python-httpx/0.28.1` is answered 200 (single requests, 2026-11-30, 14:30 New
        York). Every refresh of the run failed; the rates of 2026-11-27 were used. Fix: send
        httpx's default agent (`s3t.refdata.fred`).
      - **The day run took an /ES expiration that ended the same day** (EW 2026-11-30, at 16:00),
        so the night had the /ES future but no /ES options. Fix: `live_day.py` takes the first /ES
        expiration after the run's end.
- *Part 2, done 2026-12-01:*
  - **The run of PRF-09:** 25 hours from Monday 2026-11-30, 08:45 New York, without a restart, with
    2,211 pairs. **PRF-09 is met:**
    - the peak memory was 215 MB from 10:48 on Monday to the end, 23 hours later;
    - no stall, no lost batch, no failure, no rate error.
  - **The regular session on an idle machine** (337 minutes):
    - about 500 events a second at the median, 658 at most;
    - a batch waited 0.9 ms at the p95;
    - IV for 272 contracts a flush in 4.3 ms;
    - the event loop used 1.2% of one core, about 80 times headroom (computed).
  - **Five losses, each connected again within about 2 s:**
    - the two forced drops (all pairs sent again after about 16 s);
    - a close without a close frame after the futures' daily break;
    - a "Service Restart" of the server;
    - **the quote token's expiry 24 hours after the start,** which the session handled as built.
  - **Fixed after the run** (decided 2026-11-30):
    - the FRED client's User-Agent; `rates_check.py` downloads all six series again;
    - the choice of the /ES expiration in `live_day.py`.
    - Also added: `--load-below` for `--summary`.
  - **The early close in the candles:** the late session ended at 17:00 on 2026-11-27, and the
    futures at 13:15; on Thanksgiving the futures stopped at 13:00 and reopened at 18:00. The
    calendar says the same.
  - **The timings again, with CPU time, on an idle machine** (2026-12-01, 17:46 New York): the
    calendar 1.3 s and 88 MB; the parse of the SPX chain 13 ms at the median, 18.7 ms at most; the
    reader replay up to about 49,000 events a second without a loss. Each CPU time equals its
    wall time.
  - PRF-09 and QA-08 are closed; the "to measure" points of R0 are answered or closed by decision.
    M1 is reached.
  - **Not done:** nobody looked at the app on the live broker during the run. That look, with what
    to test and what to pay attention to, is carried to WP-1.9 (decided 2026-12-02, owner).
  - Facts in note B, addendum of 2026-12-01; figures in `docs/measurements.md`; a new proposal in
    the requirements, section 3: renew the quote token before it ends the session.

Order: WP-0.1 first. Then WP-0.2, WP-0.3 and WP-0.6 are independent of each other. WP-0.4
needs WP-0.3; WP-0.5 needs WP-0.4; WP-0.7 needs WP-0.5 and WP-0.6; WP-0.8 needs WP-0.7;
WP-0.9 closes the release.

### R1 Trade workbench

**WP-1.1 Forwards and surface** (L; split after the numerics. It was sized M; the split was
added on 2026-11-27, when part 1 filled a session)
- *Read first:* `volcalc` `iv/forward.py` and `surface/`; product definition, 11.1. For part 2:
  requirements, section 3, "The surface package" (both parts); `s3t/pricing/surface.py`;
  `s3t/system/process.py` and `s3t/api/topics.py` (`_QuotesView`) as patterns.
- *Build, part 1 (done 2026-11-27):* the forward per expiry from quote mids; the dividend
  schedule from broker data; SVI per expiry with the SSVI fallback, the arbitrage check and a
  fit status; density and cumulative probability; interpolation in time. All in `pricing`, as
  one call that a worker process can run. The fake market with dividends and the settlement
  clock.
- *Build, part 2 (done 2026-11-28):* the process pool (`s3t.system.pool`); the fit service
  (`s3t.analysis.surface`) with its watches, its refresh timer and its own subscriptions; both
  in the backend's composition and in the health route; tests on the fake broker for SPY, SPX
  and AAPL; one test through a real pool.
- *Measure, part 2 (done 2026-11-28):* PRF-05 with a new `tools/timings.py surface`: a fit per
  underlying and per slice in the pool, the steps on the event loop, and the lag of a short
  timer while fits run.
- *Closes:* PRC-05 to PRC-07 and REF-02 (part 1, by tests); PRF-05 (part 2).

**WP-1.2 Chain service** (M)
- *Build:* the chain view by expiration and strike window; own IV and Greeks per flush as one
  array call; expected move per expiration; earnings and ex-dividend dates; index handling;
  stale marks; the grace period for closed views; the `chain` topic and the Arrow snapshot;
  Greeks in trader units per contract (requirements 4.6); a limit on the repeats of the IV
  solver's warning, which it logs on every flush (requirements 4.6, logging).
- *Measure:* PRF-03 on the synthetic market and on a local recording.
- *Closes:* MKT-04 to MKT-06, REF-03, SUB-04, SUB-05, API-06, PRC-13, PRF-03.

**WP-1.3 Ticket model and evaluation** (L; split after the payoff functions)
- *Read first:* product definition, 6.3 (ticket items); the mock-up logic in
  `docs/mockups/project/Main.dc.html` as a worked example of the rules, not as code to port.
- *Build, part 1 (done 2026-11-28):* the ticket with option legs, stock legs and held legs with
  purchase price and basis; payoff, breakevens, maximum profit and loss with the unlimited flags;
  the P/L grid over price and date; what-if with one volatility shift or one per expiration.
  All in `s3t.pricing.payoff`, on arrays.
- *Build, part 2 (done 2026-11-28):* totals and Greeks; the Reg-T estimate (`s3t.pricing.margin`,
  ported from `backtester` with its tests); the strategy name; the limit price rule (follows the
  mid, or entered and then the entry price); storage with the context snapshot; save, load and
  list; the `ticket` topic; the shared selection across windows (the `selection` topic). The
  service is `s3t.analysis.tickets`; it takes the marks of the legs from the chain service.
- *Measure (done 2026-11-28):* PRF-01, with the new `tools/timings.py grid`, on an idle machine
  (`docs/measurements.md`).
- *Closes:* PRC-08 to PRC-11, PRB-12, STO-05, API-07, WB-12 to WB-15 (backend part), PRF-01.

**WP-1.3R Fixes from the review of 2026-11-28** (L; three parts, each a session of its own
with a commit offered at its end. Decided 2026-11-28, owner: no new package starts before it)
- *Read first:* section 8, "From the review of 2026-11-28": it has every finding, where it is
  and how it was established. Requirements, section 3, "The review of 2026-11-28": the owner's
  decisions. Then the files a part names.
- *How:* each fix begins with a test that fails for the reason found, on the fake broker and
  the virtual clock. Where the fake cannot show a fault, give the fake what it lacks, and no
  more. No live broker call is needed. A detail that the findings leave open is proposed in the
  reply and written as a proposal.
- *Part 1, the backend's robustness (before 2026-11-30; done 2026-11-28, every item; what each
  became is in the requirements, section 3, "WP-1.3R, part 1", and in section 8):*
  1. `make check` green and the same on every run: the tolerance of
     `test_the_figures_bound_the_line` grows with the slope; one hypothesis profile for
     `make check` (no deadline, examples that do not change from run to run), and a way to run
     the property tests with new examples on request.
  2. The stream session's loop survives an error it does not expect: logged once, redacted,
     then the same wait and retry as a lost connection (`dxlink.py`, `_run`). The REST client
     turns every `httpx` request error into a broker error.
  3. A refused token call is final only for what the broker says of the grant itself; any other
     4xx is tried again with the waits of BRK-04, and the status says so.
  4. A pair that left the grant and came back is asked for again, or its value is kept while
     the connection still holds it (`market/state.py`, `subs/local.py`). The test is the
     reviewer's case: 600 pairs on a closed market, a view changed and changed back within a
     second; afterwards every value is there. A snapshot does not serve the value of a pair that
     is not granted.
  5. The session counts pairs, not sends, or leaves the count to the manager.
  6. Smaller: a refused or failed subscription message is counted and the fill is not called
     complete; `live_since` after a loss is the time of the loss; the scope guard warns when it
     cannot read the token; a chain document has an age limit (propose it); a candle start
     without a zone is refused and a missing one takes the injected clock.
- *Part 2, the ticket, the surface and the broker interface (one change of the wire; done
  2026-11-29, every item but the fake broker as its own implementation, which is carried; what
  each became is in the requirements, section 3, "WP-1.3R, part 2", and in section 8):*
  1. **A leg without a usable mid is valued by the model at the surface's IV at its strike**
     (decided). Proposed detail: on the forward and the time of its expiration; not above its
     ask where it has one; its Greeks from the pricing core at that IV; marked on the leg, and
     the ticket is marked as estimated when any leg is, which covers its prices, its P/L, its
     Greeks, its payoff figures and its margin. Without a smile it stays as it is, with its
     note. New fields in `ticket.proto` and in the snapshot of a saved copy.
  2. One rule for a stock's implied dividend that the schedule does not hold, in the chain's
     theta and in the grid (propose it). A stock leg on an index (propose: refused).
  3. A fitted slice says how it ended: whether the solver stopped at its limit, and a mark when
     its RMSE is above a bound (`[surface]`, propose the value). The chain's note of the
     expiration and the IV source of a leg carry it. The study on real quotes stays with WP-1.4.
  4. **Broker-neutral** (decided; GEN-09 as amended): `quote_token()` leaves the `Broker`
     protocol; the status has a neutral state of the broker's connection (state, since when,
     the last error, the use of the request limit) and the broker's own detail as named text
     that the app shows without knowing it. `status.proto`, the status line of the app and the
     fixtures follow. The recording module does not import a Tastytrade parser. The fake broker
     as its own implementation of the protocol if that is cheap; else say what it would take.
  5. The tests the review missed: the ticket's gamma, theta and vega with values that could
     fail; a ticket's grid across an ex-date, through the service; a calendar on a stock with
     numbers; every column of the chain and ticket messages and of the Arrow table, both sides;
     the fallback of a failed slice.
  6. **A changed demand does not wait behind the manager's wait for its turn** (added
     2026-11-28, owner; found in part 1, section 8). The wait for a chunk's turn ends when the
     demand changes, so the grant is computed at once (`subs/local.py`, `_work`). The test: a
     pacer at its cap of changes, or in the pause after a rate error, and a demand that
     changes; the new grant, its reduction notice and what the market state serves follow
     within the gathering time, not after the wait. It is not of the ticket or the wire; it is
     here because part 1 is closed.
- *Part 3, the app's foundation, and OptionStrat (done 2026-11-29, every item; what each became
  is in the requirements, section 3, "WP-1.3R, part 3", and in section 8; the comparison is in
  `docs/acceptance/R1.md`):*
  1. The connection module knows the state of each subscription (waiting, current, refused),
     one base serves the topic stores, and the live rule asks it. A topic that failed is asked
     again by a rule. A message whose columns differ ends in a new subscription, not in a log
     line.
  2. Phase and time of data are separate signals; the status screen asks every 30 s again.
  3. A page that is open and not touched is logged out after 48 hours, whatever screen it
     shows: state which requests are a use of the session, and test it.
  4. One rule for REST calls: a 401 leads to the login screen, every call has a time limit, a
     failed logout says so.
  5. The address carries parameters; a window builds only its own screen; a setting changed in
     one window reaches the others.
  6. A page of an older build than the backend reloads (the health record has the version).
  7. Connect and probe have time limits; the wait before a retry does not start anew on a
     `Bye`; the zone label belongs to the instant shown.
  8. The browser suite: its restart tests wait for a fixed quote first. Ten full runs on an
     idle machine, the count recorded.
  9. **A first comparison with OptionStrat** (decided). The market is closed, so quotes are
     stale: compare what does not depend on them. For about eight structures (the ones of
     WB-11) with entry prices typed the same into both: maximum profit, maximum loss and the
     breakevens at expiry. A small tool prints the application's figures from the typed
     entries. The owner reads OptionStrat's, or allows the session the browser for it. The
     lines before expiry and the Greeks wait for a trading day (WP-1.9). The result opens
     `docs/acceptance/R1.md`.
- *Not in this package:* the replica's inputs (the IV index, a refresh of the metrics, the
  broker's IV of a leg, the platform's clock, the pool): they are WP-1.4's. A second reference
  market for the service tests: proposed in the review, not decided.
- *Done when:* `make check` passes twice in a row; every finding of section 8 has its test, or
  a line that says why it is carried; the decisions and the proposals are in the requirements.

**WP-1.4 Probabilities, stage a** (L; split after the platform mode)
- *Read first:* product definition, 6.4; `tt/FINDINGS.md`, `tt/tt_replica.py` and
  `tt/tests/test_replica.py`; the research D report, sections Q1, Q2 and Q5; section 8 of this
  plan, "From the review of 2026-11-28", the items for WP-1.4.
- *Given since 2026-11-28:* `tt/tt_replica.py` (version 0.1) is the replica of the platform's
  POP, P50 and CVaR: pure functions on numpy and scipy, no I/O. Its fit to the stored captures,
  from `tt/FINDINGS.md` and the owner (not run again here): POP 132 of 139 within rounding; P50
  rms 2.0 points, 112 of 126 within 3; CVaR rms 13 %, 77 of 89 within 20 %, and 19 of 19 exact
  at the maximum loss. It is expected to change as captures come in, so part 1 is built to take
  a new version cheaply (proposal, section 8).
- *Build, part 1:* the platform mode on the replica: its rules brought into `pricing` under
  their version; an adapter that gives them the platform's own inputs (the mid of the
  underlying, the broker's IV of the expiration, the broker's IV index, the broker's IV of each
  leg, the wall clock to 16:00 New York); the rules' parameters as settings; the simulation in
  the process pool, on its own cadence; a check against `tt` and its captures that runs where
  `../tt` is there and is skipped, visibly, where it is not.
  **Done 2026-11-29,** with a recording tool before it (`tools/surface_record.py`, for the
  owner's run of 2026-11-30). What each became is in the requirements, section 3, "WP-1.4,
  part 1", and in section 8. It closes PRC-12, PRB-02 and PRB-03, and its share of GEN-06 and
  PRB-13.
- *Build, part 2:* market-implied POP; expected P/L and CVaR at expiry as integrals; the
  probability below and above a price at an expiration and at an earlier date; probability of
  touch; the assignment flag; the model name and assumptions on every result; the guard for
  numbers that are not shown. *From part 1:* the numbers are entries of `Evaluation.probabilities`
  and of the wire's list, so this model adds entries under its own name; the study of the fit on
  real quotes reads the recordings of 2026-11-30 (section 8).
  **Done 2026-12-01,** the study first (`tools/surface_study.py`; `docs/measurements.md`). What
  each became is in the requirements, section 3, "WP-1.4, part 2", and in section 8.
- *Closes:* PRC-12, PRB-01 to PRB-06, PRB-13, PRB-15, GEN-06.

**WP-1.4D Subscription demand by need** (L; proposed 2026-12-03, split after the feed's pool)
- *Read first:* requirements, section 3, "The subscription demand by need": the eleven
  decisions of 2026-12-02, the proposals that are open, the counts and what is not measured.
  `s3t.subs`, `s3t.analysis.surface`, `s3t.analysis.chain`, `s3t.analysis.tickets`.
- *Decide in its plan:* each open proposal of that section (the list of needs, the rest of a
  need for a second, which consumers are held, the chain's book on a return, what is gated).
  **All decided by 2026-12-03:** those of part 1 with its plan, the others by the owner the
  same day as proposed (the list of needs with at most 6 helper expirations for the fallback,
  `max_dte` gone, the rest of a second, the rows in view, the principle of the gates).
- *Build, part 1:* the feed holds released pairs: the hold, the bounded pool, the order in
  which it gives pairs up, a consumer that says whether its pairs are held, the pool in the use
  report. The chain's own grace period goes (SUB-04 through the feed).
  **Done 2026-12-03.** What each became is in the requirements, section 3, "WP-1.4D, part 1",
  and in section 8. It writes the wording of SUB-04 and SUB-07 and the held pairs' part of
  SUB-03.
- *Build, part 2:* the needs in the services: the surface asks cores and wings for the
  expirations in use only, a ticket leg its own contract, the rows of the expiration list by
  view with the expected move from the broker's IV where their quotes are not asked; the chain
  topic takes the rows in view and a change of windows while it runs; a hidden page's views
  end after their time. `max_dte` goes.
- *For the plan of part 2, from part 1 (added 2026-12-03; a proposal, not decided):*
  **a need that comes back within the hold does not rest for a second first.** The rest keeps
  a need that is only passed from costing subscription changes. A pair that the feed still
  holds costs none, so the wait saves nothing there, and it would turn "its value at once"
  (the gathering time of 50 ms, part 1) into "after a second". To settle in that plan:
  - where the rest lives. The feed knows which pairs it holds; a service does not. A rest in
    the services needs a way to ask, a rest in the feed does not;
  - a need of which only a part is held (a set larger than the bound, or wings that went):
    the held pairs at once and the others after the rest, or all of it after the rest;
  - a test of it beside the cases of part 1: with the rest at its default, a pair asked again
    within the hold is served within the gathering time, and no change is sent.
  Also from part 1: what the surface keeps for the hold becomes the chosen strikes of each
  expiration in use and the last fit (requirements, section 3, "WP-1.4D, part 1").
  **Half built 2026-12-03 and 04** (requirements, section 3, "WP-1.4D, part 2": the four
  decisions taken with its plan, what is built, the proposals, the counts before).
- *For the session that finishes part 2.* Read that block first, then `s3t.analysis.chain`
  (`Asked`, `ChainView.change`), `s3t.api.channel`, `s3t.api.topics`,
  `frontend/src/lib/connection.ts`. To do, in this order:
  1. **The wire, one change** (`proto/s3t/wire/v1/channel.proto`, then `make gen`):
     `ClientMessage` gets `Change change = 3` (`id`, `oneof topic { ChainTopic chain = 4 }`)
     and `Page page = 4` (`bool hidden`); `ChainTopic` gets `repeated string listed = 3` and
     `bool extras = 4`; `RefusalKind` gets `REFUSAL_KIND_HIDDEN = 5`. The header's rule on a
     changed subscription is reworded. Fixtures `chain_change` and `page` in
     `tools/generate.py`. The status message: `FeedStatus.resting` and `changing` reach it, or
     the test of the fields names them as left out.
  2. **Channel and topics:** a subscription gets a mailbox and `Topic.run` gets it; the chain
     topic maps the message to `Asked` and calls `view.change`; a change of the underlying, or
     to a topic that takes none, is refused as invalid. `Page(hidden)` starts
     `[server] hidden_s = 10`; then the chain, quotes and ticket subscriptions of that
     connection end with `HIDDEN`, and a new one is refused the same way until the page is
     shown. The route of `below` takes `shown`.
  3. **The app's connection module:** `Handle.change` sends `Change` for a chain topic that is
     current and keeps its underlying; `Page` on `visibilitychange` and after every open; on
     `HIDDEN` the entry waits and is asked again when the page is shown. No chain screen.
  4. **The tools:** `--max-dte` stays their own option: the expirations within it are asked as
     smiles (`Watch.ask`), the others as rows. `tools/timings.py demand`: the cases of the
     table "counted before" in the requirements, with the new calls.
  5. **Tests:** a number is the same with and without another window, another ticket and 1,000
     held pairs (the `SliceInput` handed to the fit identical, a cold fit identical, the
     numbers within a stated tolerance: a fit starts from the one before); a short budget
     gives a reason, not another value; `fit_slices` in `tests/pricing`; the 17 failing tests.
  6. **Measure after**, the same cases; if the kept fits of 2026-11-30 are on the machine, the
     parity forward on 5 strikes against 12. Then SUB-03 to SUB-07 as a proposal,
     `docs/measurements.md`, `CLAUDE.md`, the product definition's line on `max_dte`, and what
     WP-1.5, WP-1.7 and WP-1.8 need to know.

  **All six done 2026-12-04.** What each became, the thirteen details of the session (decided
  by the owner the same day, as built), the counts after and the forward on 5 strikes are in
  the requirements, section 3, "WP-1.4D, part 2", "The second session"; what was found and what
  the next packages need is in section 8.
- *The broker's Greeks on the chain's rows* (decision 10; decided 2026-12-03 after WP-1.4G):
  the rows ask none. A ticket leg asks its own, and a row whose own inversion fails asks its
  own. It stays one need behind a setting.
- *Measure:* the pairs of the cases counted on 2026-12-02 again (a ticket with one window, the
  surface with one and with eight expirations in use, a closed list), and the wait for the
  first market-implied number after the first leg.
- *Closes:* the new wording of SUB-03 to SUB-07 in 4.3, which it writes. **Written 2026-12-04 as
  a proposal; the owner looked at it the same day.** SUB-04, SUB-05 and SUB-07: agreed, in the
  table, closed on the fake broker. SUB-03: the order of the classes changed and decided, and
  built the same day; three of its sentences wait for later releases. SUB-06: open interest
  once a day, decided, not built. What is left of both is carried (section 8).

**WP-1.4G Own Greeks against the broker's** (S; proposed 2026-12-03)
- *The owner, on a trading day:* `tools/surface_record.py NAME --symbols SPY --greeks` in one
  or two windows of 30 minutes, one underlying a window (SPY about 4,680 pairs, computed).
- *Then, a session:* `tools/greeks_study.py` on the recordings; the differences of IV, delta,
  gamma, theta and vega by time to expiry and by moneyness, and what explains them (the first
  look of 2026-12-03 found the broker's events 53 to 83 s old and the own IV 1.8 to 1.9 points
  above the broker's on a day of expiration). The result decides decision 10: own Greeks only
  on the rows, or the broker's for the rows in view. Counts and statistics only in the
  repository.
- *Closes:* decision 10 of 2026-12-02; a share of WP-1.9's comparison of the Greek units.
  **Done 2026-12-03.** The windows were 15 minutes; SPX was recorded with `--max-dte 7`, since
  its 60 expirations with wings and Greeks would have asked 8,400 to 9,700 pairs (computed).
  The results and what is carried are in the requirements and in section 8.

**WP-1.4F What the platform's stream carries** (S; a study, proposed 2026-12-04. It changes no
code of the application)
- *Given:* the owner's capture of the web platform's own stream (2026-12-03, and more where the
  study asks for them). It holds the tokens of the owner's platform session.
- *Rules:* the capture stays outside the repository. No token, no account number and no price
  goes into a file or a reply. The application makes no connection to the platform's host, and
  its stream client is not changed. No live call without the owner's word for that check.
- *Read first:* note B (the stream, and its addenda of 2026-11-24, 2026-11-30 and 2026-12-01);
  section 8, "From WP-1.4G and a look at SPXO", the items on RUT.
- *Find:*
  - the host, the set-up and the rights of the platform's session against the API's: channels,
    the fields it accepts, the aggregation period, what it authenticates with (by kind, not
    by value);
  - which event types and fields the platform asks for each thing it shows: the rows of a
    chain, the list of expirations, the price of an index, open interest and volume, the IV
    figures, the numbers of a ticket;
  - for each, whether the API's session is known to carry it (note B), was silent (the daily
    candle of RUT) or was never tried;
  - where the page takes "XCBO" from, and whether the price of an index has another source
    than its daily candle.
- *Write:* an addendum to note B with that table; the stated live checks on the API's session
  that would settle what was never tried, each small, for the owner to allow; and as proposals
  what follows for an index without a price (RUT), the candle module (R2), open interest
  (SUB-06) and the IV figures.
- *Not here:* any use of the platform's stream by the application. Whether that is allowed is a
  question of the broker's terms, which are not read yet (section 8, the first item).
- *Closes:* the item parked on 2026-12-03.
- *Done 2026-12-25* (note B, the addendum of that day; section 8, "From WP-1.4F"). The stated live
  checks were run the same night, on the owner's word. The proposals are the owner's to decide.

**WP-1.4T A reference market for the service tests** (S; decided 2026-12-04, owner. Tests
only: a difference it finds is reported, not repaired in passing)
- *Why:* above the pricing core the tests compare the application with a synthetic market that
  prices with the application's own functions, at its default rate, with an index without a
  yield (section 8, "From the review of 2026-11-28"). An error of convention that both sides
  share passes.
- *Read first:* that item of section 8; `tests/analysis/conftest.py` and the fake stream's
  `fixed_quotes`; how `tests/pricing` checks the core against mpmath.
- *Build:*
  - **A small market of made-up numbers** that differs from the defaults where a shared error
    could hide: an index with a dividend yield; a stock with a cash dividend inside the life
    of its options and one between two expirations; a rate that is not the configured one and
    a curve that is not flat; a smile that is not flat. Two or three expirations each, a few
    strikes. None of it is market data.
  - **Its expected numbers come from outside the application:** a generator that imports
    nothing of `s3t`, with the formulas written from their sources in mpmath, run once; its
    output is frozen in the repository with the generator beside it. A rule test holds the
    import.
  - **Service tests on it,** with the quotes given to the fake broker: the forward of each
    expiration; the IV and the Greeks of the chain's rows in trader units, both sides; the
    expected move; a ticket's prices, totals and Greeks; its payoff figures; its P/L grid at
    dates on both sides of an ex-date, and of a calendar; the market-implied numbers; and the
    same values in the messages of the wire.
  - **Each tolerance is stated with its reason.** The quotes are given exactly, so no tolerance
    stands for rounding to a tick.
- *Show once, and record:* that the tests catch what they are for. Put three errors of
  convention into a copy of the code, one at a time (an index treated as a stock, a wrong day
  count, a missing multiplier) and name the test that fails for each. The errors are not kept.
- *A difference between the application and the reference* is written down with both numbers
  and decided with the owner: the reference can be the one that is wrong.
- *From WP-1.5, part 2 (2026-12-05), which changed the chain service while this was not
  started:* no IV, Greek, forward or expected move changed. A row's `open_interest` comes from
  the day's collection (`s3t.analysis.interest`) and no longer from a subscription of the view;
  it is NaN until an expiration was swept. `ChainExpiration` has three fields more and
  `ChainHead` one. A view makes one REST read more, for the last trading instant: a test that
  reads a document must let the clock pass (`ChainRig.call`). The fake stream takes fixed
  figures for a summary and a trade (`fixed_interest`, `fixed_volume`).
- *Closes:* the review's item on the tests above the pricing core; a share of QA-01.
- *Done 2026-12-06* (requirements, section 3, "WP-1.4T"; section 8, "From WP-1.4T"). Four
  differences were found and decided by the owner the same day.

**WP-1.5 Option chain grid** (L; split after the static grid)
- *Read first:* product definition, 6.3; the workbench mock-up; code audit, section 3
  (`DataTable` verdict and the recorded lessons).
- *Build, part 1:* the virtual grid keyed by strike with calls, strike and puts; several open
  expirations; pinned header, expiration row and column titles; opening at the money; the
  divider with the extra columns; the at-the-money line and the range tint.
- *Build, part 2:* streaming cell updates; click to buy or sell; the quantity control; the
  information icon component; stale and missing values.
- *Measure:* PRF-08.
- *Closes:* WB-01 to WB-04, UI-08, UI-09, UI-11, PRF-08.
- *From WP-1.4D (2026-12-04): the page states what it has in view.* Read `channel.proto`
  (`ChainTopic`, `Change`) and the header of `frontend/src/lib/connection.ts`.
  - The chain subscription asks nothing that it does not state. `window`: the rows in view of
    each open expiration, by its strike range (at most 8 windows of 120 strikes). `listed`: the
    keys of the rows of the expiration list in view (at most 40). `extras`: true while the
    columns of open interest and volume are shown.
  - The strikes of an expiration come from the Arrow route, which subscribes nothing.
  - On a scroll the store calls `change` of its topic with the new topic. The connection sends
    a `Change` when the subscription is current and the underlying stays: no new snapshot
    comes. The rows that came in are in the next message, each whole, first without quotes;
    their quotes follow after a second, at once where the backend still holds them. **A row
    that went is not told: the store drops the rows outside what it asked.**
  - A change of the underlying is a new subscription. A change that the backend refuses
    (another underlying, more than a view holds) ends the subscription as `INVALID`.
  - A row of the list that is not stated has its expected move from the broker's IV
    (`expected_move_method` is `broker iv`), and its forward from the model or none.
  - A hidden page: the connection handles it. The store sees `waiting`, keeps its last value
    as not current, and gets a snapshot when the page is shown.
  - Found, to do here: a row of the list that comes into view shows the broker's figure for up
    to 6 s (section 8); a view that comes back has its quotes in its second message (section
    8, from part 1).
  - To judge on real use here: the rest of 1 s, the hold of 15 s, the hidden time of 10 s, the
    bound of 1,000 held pairs (the owner, 2026-12-04: good to start with, tuning likely).
  - Open interest (decided 2026-12-04, not built; requirements, section 3, "Open interest once
    a day"; section 8): caught once a day and kept. **Part 2 of this package builds its
    collection for an opened expiration,** with the columns of WB-02, and closes SUB-06 for
    R1. Then `extras` asks the trade of the rows alone, 2 pairs a row; until then the summary
    too. Measure first when the feed's open interest turns to the new day (section 8).

- *From part 1 (done 2026-12-04; requirements, section 3, "WP-1.5, part 1"; section 8), for part 2:*
  - Read first: that block; `frontend/src/lib/chain/book.ts`, `layout.ts`, `keys.ts`,
    `stores/chain.svelte.ts`, `components/chain/ChainGrid.svelte`.
  - Built already, so not part 2's: the rows of a message are written into the columns and
    drawn, a row that changed alone; the rows outside what is asked are emptied; a chain that
    is not current is muted as a whole and its header says so.
  - To build: stale per side and per row (MKT-06, UI-05); the source of the Greeks; what the
    screen shows while the subscription waits, is refused, or its page was hidden, with the
    browser tests (they restart the backend: wait for a fixed quote first); the clicks and the
    quantity control, on Enter too, in the cells beside the strike that are empty today; the
    instructions for them in the legend; PRF-08.
  - The owner's four notes of the look (section 8): the dates in numbers; a snap of the divider
    at its opening width; a margin of rows beyond the view as a setting, which changes how the
    page states its rows and adds to SUB-05; room for the IV rank beside the last price.
  - **The plan of part 2 puts the open details of part 1 to the owner, each to be decided**
    (owner, 2026-12-04: they are decided with that plan, not before). They are the ten of the
    requirements, section 3, "WP-1.5, part 1", "Changed or added while building", and the three
    proposals on the margin of rows under "The owner's look" there. List each with what was
    built and what else it could be, and build nothing on one that is still open.
  - Needs the backend or the wire, each to be agreed first: the last trading instant of an
    expiration; an Arrow fixture from `backend/tools/generate.py`; the setting of the margin;
    the IV rank; and the three items above (the list row's figure for up to 6 s, the quotes of
    a view that comes back, open interest once a day).

- *Part 2, the backend half (done 2026-12-05; requirements, section 3, "WP-1.5, part 2"), for
  the screen half:*
  - Read first: that block, with its list of what is decided for the screen (items 13 to 19 and
    21) and the twelve details of the build, which are decided (2026-12-05); the block of part 1
    above.
  - **The wire has what the screen needs.** `ChainExpiration`: `stops_trading_at_us`,
    `open_interest_day`, `open_interest_sweeping`. `ChainHead.margin_views`. `ChainSide`:
    `stale`, `source` and `quote_us` as before; `open_interest` is filled from the day's
    collection for every row, with or without `extras`; `volume` only while `extras` is asked.
    `Status.subscriptions`: `resting`, `rest_s`, `consumers`, `pages`, and of `released` the
    counts `aged`, `over_bound`, `for_budget` and `dropped`.
  - **The app reads the four new entries of the Arrow table already** (`lib/chain/table.ts`),
    and its test reads the backend's own bytes (`proto/fixtures/chain_table.json`). The made-up
    chain of the browser suite states them.
  - **A view that comes back has its quotes in its first message,** and a row of the list has
    its own expected move within about 3 s of coming into view (fake broker). The page needs
    nothing for either.
  - **To build:** the stores `selection` and `ticket` with the ticket and selection calls in
    `lib/api.ts`; the step on the legs as a pure module; `QuantityControl.svelte`; the marks,
    tints and titles of `cells.ts` and `StrikeRow.svelte`; the row of an expiration (the date in
    numbers, the note's mark, the last trading instant, the legs' count, "being collected"); the
    notes above the grid; the margin in `layout.ts` and the store; the snap of the divider; the
    new figures on the Status screen; the made-up chain that streams, sends stale sides, the
    broker's Greeks and notes; `e2e/clicks.spec.ts`; `e2e/measure/prf08.spec.ts` and
    `make prf08`.
  - **The fake broker for the browser tests:** `fixed_interest`, `fixed_volume` and
    `no_summary` exist on the fake stream; the control of `tools/e2e_backend.py` does not offer
    them yet.
  - **Then:** measure PRF-08, look at the screen in three engines with the market moving, say
    what was seen, and stop for the owner's look before the part is closed.
  - **Before the part is closed:** read the live check
    (`tools/interest_check.py --summary FILE`), put the rule of the day to the owner, and write
    the addendum to note B.

- *Part 2, the screen half (built 2026-12-05; requirements, section 3, "WP-1.5, part 2, the
  screen half"; section 8):*
  - Built and tested on the fake broker and a made-up chain, in three browsers; seen by the
    owner. PRF-08 is measured with a kept tool (`make prf08`).
  - **Closed by the owner on 2026-12-05, with one thing carried:** the live check ends
    2026-12-08, 09:40 New York. Then, as above: its summary, the rule of the day
    (`OpenInterest._turn`) as a proposal to the owner, the addendum to note B. No other live
    call. It is in section 8, and belongs to no package.
  - **Decided by the owner the same day:** the twelve details of the half, every one as built;
    the wording of WB-04; PRF-08 closed for the screen as it is used (requirements, 4.18).
  - What WP-1.6 and WP-1.7 need of it is in their package texts; what to watch is in WP-1.9's.

**WP-1.5R Fixes from the review of 2026-12-05** (M; two parts; proposed 2026-12-05)
- *Read first:* section 8, "From the review of 2026-12-05": every finding, where it is and how
  it was established. Each fix begins with a test that fails for the reason found.
- *Decide in its plan, with the owner:* what a market-implied number does with a fit that is
  older than its quotes' last change (the closed market); whether a stock leg is credited with
  its dividends; the CVaR mark per unit; what the page does with working tickets that no path
  reaches; the property of the margin model that failed.
- *Part 1, the backend:* the numbers at the edges of time (an old fit, a settled leg, a model's
  error that takes the whole evaluation with it, the replica's marks); the surface's view of
  its own pairs (a cut that comes later, the fill judged by its own pairs, a new fit told to
  the chain, the rest of a date with the list in view); the open interest (the day by
  underlying, a pause before a second sweep, a batch that was never sent), together with the
  rule of the day once the live check of 2026-12-08 is read; the removal under a notice.
  **Done 2026-12-05** (requirements, section 3, "WP-1.5R, part 1"; section 8, "From WP-1.5R,
  part 1"), but the day by underlying and the rule of the day, which wait for the live check.
- *Part 2, the wire and the page (one change of the wire, with part 1's fields: requirements,
  section 3, "WP-1.5R, part 1", "Fields for part 2"):* a live rule
  for the chain and the ticket (UI-05), the view's bounds in the chain's head and a refused
  window that mends itself, the working ticket after an await, a table that is read again,
  the mark of a broker's IV, a `Change` that was never served, the control that closes itself,
  the price in the bar; the browser tests that would have shown these.
- *Done when:* `make check` and `make properties` pass twice in a row, and every finding has
  its test or a line that says why it is carried.

- *Part 2, the page half: done 2026-12-06* (requirements, section 3, "WP-1.5R, part 2, the
  page half"; section 8, "From WP-1.5R, part 2, the page half"). Built as the brief below has
  it, with the changes that the requirements list: a closed expiration is held on and not kept
  aside, the mend waits for its snapshot, the control compares the place of the scroll. What
  WP-1.6 and WP-1.7 can read is in their package texts.
- *Part 2, the wire half (done 2026-12-06; requirements, section 3, "WP-1.5R, part 2, the wire
  half"), for the page half:*
  - **Read first:** that block, with the three decisions (taken 2026-12-05, each as proposed),
    the rule of a change and the table of fields; section 8, "From the review of 2026-12-05",
    "The workbench screen", and "From WP-1.5R, part 2, the wire half"; the screen half of
    WP-1.5 in the requirements. Then the code: `lib/connection.ts`, `lib/topic.ts`,
    `lib/live.ts`, `lib/chain/book.ts`, `stores/chain.svelte.ts`, `lib/ticket/working.ts`,
    `stores/ticket.svelte.ts`.
  - **The wire is settled: no `.proto` file is to be changed and `make gen` is not to be run
    again** without saying why first. The page works on the new wire as before and reads none
    of the new fields. `lib/chain/table.ts` does not read the new columns and entries of the
    Arrow table yet.
  - **The owner's instructions for the part hold for the page half** (2026-12-05): each fix
    begins with a test that fails for the reason found; a row that is not sent again or that
    keeps an old value is tested on the suite's real backend or on a made-up chain that sends
    only what changed; part 1's rules and numbers stay; look at the screen in three engines,
    with a drop of the stream and with a hidden page, say what was seen, then stop for the
    owner's look before the part is closed.
  - **To build, the base of the topic stores:**
    - `lib/live.ts`: the rule as it is, and the reason that a store's values are not live as a
      whole ("connection lost", "no stream", "ended", "paused while hidden", "waiting"), which
      is in `Chain.svelte` today.
    - `lib/topic.ts` and `stores/topic.svelte.ts`: `state`, `refused`, `fresh`,
      `live(receivedUs)`, `rowState(received)`, the reason, and `change(topic)` giving the
      statement's number. The basis (connection open, status fresh, `live_since_us`) through a
      small module that the status store writes, so that the base does not import the status
      store.
    - `ChainStore`, `TicketStore` and `SelectionStore` come onto that base (they are on
      `TopicFeed` directly, each with a state of its own). `Status.svelte` reads the rule from
      its store.
  - **To build, the rule of a change on the page:**
    - `lib/connection.ts`: a statement's number per subscription entry, one rising sequence
      whether a statement goes out as a `Change` or inside a `Subscribe`, now or after a
      reconnect. `Handle.change` returns it. The backend echoes it, so nothing is mapped.
    - `lib/chain/book.ts`: `ask` only records the windows of a number; `apply` empties the rows
      outside the windows of the statement that the message names. The rows of a closed
      expiration are kept aside until a statement without it is named, and come back when it
      is opened again before that. `setTable` on an expiration that is held carries the values
      over by strike, keeps what is filled, and places the rows that had no place in the old
      table. The grid stays drawn while a table is read again (`ChainStore.read` sets
      "loading" today).
  - **To build, the chain's other fixes** (each finding is in section 8):
    - the bounds of the head in `viewOf` and `topicOf` (`lib/chain/layout.ts` has them as
      constants); on `INVALID`, once per stated view: subscribe the underlying alone, read the
      open tables again, state the view by the new head; a second refusal is shown as today.
      The first subscription is the underlying alone already, so the bounds are known before
      a view is stated;
    - "b" on the IV of a row from `iv_source` (`cells.ts`, `StrikeRow.svelte`);
    - the quantity control that closes at once: the scroll that the page made itself
      (`ChainGrid.svelte`, `moveTo` then `scrolled`) must not close it;
    - the price in the bar muted with the chain and by its own receipt (`Workbench.svelte`);
    - the words of the open interest with `open_interest_unsent` (`ExpirationRow.svelte`);
    - the live state of a side beside `stale` (`cells.ts`, `StrikeRow.svelte`), the chip
      (`Chain.svelte`), the fit's state in the row of an expiration.
  - **To build, the working ticket** (`lib/ticket/working.ts`, `stores/ticket.svelte.ts`,
    `lib/api.ts`):
    - *Look again after every await, as a rule of the module:* the module reaches the routes
      only through one guard made in its constructor. The answer of every call is dropped with
      a signal when the store is closed or follows another ticket than at the call; a change
      of the followed ticket that the edit made itself does not count. The queue's runner is
      the one place that takes the signal. `TicketStore.sync` opens no subscription after
      `close` (today `fed` is not reset and a late answer can open one). The test: every call,
      at every place it is awaited, with the store closed or the selection moved while it is
      under way.
    - *One queue:* `Edit` becomes a function of the body; the limit, the name and the basis,
      and load, save and delete go through it. `lib/api.ts` has no wrapper for the routes of
      list, delete, load, save and the saved tickets; the generated types have them.
    - *Record and evaluation:* the store says whether the topic's ticket is of an older
      revision than the record (`Ticket.revision` against `record.revision`).
    - *Decision 2:* the newest working ticket of the symbol where the selection names none of
      it; no selection is written until the first edit.
    - `lib/ticket/live.ts`, pure: the state of a leg, of the totals, of a number (decision 1).
  - **The test tools that are there:** `POST /drop-stream?down=S` and `/no-quote?symbol=` on
    the control of the suite's backend (`e2e/app.ts` has no helper for them yet, and none for
    the hidden page: two specs each make their own). **To build:** a mode of the made-up chain
    (`frontend/e2e/madeup.ts`) that sends only what changed and follows the rule of a change;
    that can skip a change, refuse once, state other bounds, list a new strike and hold a
    receipt back. Today it sends every row at every tick and answers a change with every row.
  - **The browser tests to write:** the chain across a held drop of the stream with one
    contract silenced (the suite's backend); bounds of 60 and a refusal that mends; a table
    read again; a change that is skipped; "b" on an IV; the control on a row half under the
    head; the bar with the backend away.
  - **Measure:** the chain's flush with the new columns (`tools/timings.py chain`, fake
    broker), on a machine that is idle enough to compare; the size of a chain message; how
    long the chain and a market-implied number are not live after a drop. A figure of the
    flush from before the change was taken at a load average of 15 and is no measurement (a
    view's part 7.2 ms in the median, its message encoded 3.2 ms, 480 rows).
  - **Then:** the look in three engines (`tools/e2e_backend.py` on ports 4186 and 4187: Firefox
    refuses 4190), the stop for the owner's look (`tmp/look/s3t.toml`), and the closing as
    the part's brief has it: `make check` and `make properties` twice, `make e2e` in full, the
    status table, section 8 with each finding done or carried, `docs/measurements.md`, what
    WP-1.6 and WP-1.7 can read, the five details of the wire half put to the owner.
  - **The live check** of the open interest runs until 2026-12-08, 09:40 New York. A session
    after that does its summary first (section 8). Until then: its file in
    `<data_dir>/measurements/` is not touched, and the Python environment is not synced
    (`UV_NO_SYNC=1` before `make` and `uv run`).

**WP-1.6 Ticket and probability panels** (M)
- *Build:* the ticket rows and totals with the breakevens rule; the name with save and load;
  the limit control; stock and held legs with the cost and now switch; event dates; the
  probabilities column with the model switch and its notes.
- *Closes:* WB-05, WB-06, WB-08, WB-09 (tickets), WB-12 to WB-15 (frontend part), UI-06,
  UI-07.
- *From WP-1.5, part 2 (2026-12-05): the working ticket is in the page already.* Read
  `frontend/src/lib/ticket/working.ts` and `stores/ticket.svelte.ts` first.
  - **The store** (`TicketStore`, one per symbol, made by the workbench and given to the chain):
    `record` is the ticket's id, revision and body; `ticket` is the whole evaluated ticket as
    the topic told it last, with its legs' marks, totals, payoff, margin and probabilities:
    the panels read that. `state` is the subscription's. The backend values the ticket while
    the page subscribes, and a hidden page loses the subscription and gets it again.
  - **An edit goes through the store,** one at a time, from the newest record, with the answers
    409, 422, 404 and 503 handled in one place. **Today an edit is a function of the legs
    alone** (`Edit`). The limit, the name, the basis, a held leg and stock are edits of the
    body: widen `Edit` to the body, and keep the one queue.
  - **Which ticket:** the one the selection names when it is of the workbench's symbol; else
    none, and the first edit makes one and selects it. A ticket deleted elsewhere takes the
    selection's ticket with it (the backend does that).
  - **`QuantityControl.svelte`** is the pop-up alone: `open(anchor)`, `close()`, the quantity
    and what the leg is called, and what less, more and remove do. The mark that opens it is
    the caller's: a cell of the grid in the chain, a button in the ticket. The owner's word
    (2026-12-05): it stays open at zero and steps on into the other side, and it opens at 0
    where there is no leg. It has its own keys, because Safari does not reach a button with Tab.
  - **A held leg** is entered in the panel (WB-14). The chain shows its quantity muted, counts
    it among the legs of a closed expiration, and does not change it.
  - **The word to the user** (`said`) is a line below the chain's grid today. With a panel it
    may belong there: decide it with the panel.
  - **Nothing that comes and goes may stand above something that is clicked:** a line above the
    chain's grid moved every row under the pointer (requirements, the screen half, item 1).
  - **No bound of the page's own** on quantities or legs: the backend says what a ticket is, and
    its 422 is shown.
  - **The browser tests** (`e2e/clicks.spec.ts`) have a helper that asks the ticket's routes
    from outside the page. The backend of an engine keeps its tickets and its selection from
    test to test: a test selects nothing first.
- *From WP-1.5R (2026-12-06): what is said above of the store is older in four points.* Read
  the head of `lib/ticket/working.ts` first, then `lib/ticket/live.ts`.
  - **An `Edit` is a function of the body now** (`onLegs` wraps one of the legs). The store
    has `limit`, `name`, `basis`, `load`, `save` and `delete`, all through the one queue.
    `save` gives the saved ticket. `lib/api.ts` has the saved tickets' routes (`savedList`,
    `savedRead`, `savedDelete`); they are typed by the schema and called by no test yet.
  - **Which ticket:** the selection's when it is of the symbol, else the newest working
    ticket of the symbol. Opening a symbol selects nothing; the first edit selects. **Starting
    afresh is the panel's:** `delete`. After it the symbol's next newest ticket is followed,
    which can be one that was orphaned before WP-1.5R (decided as built, 2026-12-06).
  - **Every answer is looked at again when it comes.** A panel that adds a call of its own to
    the ticket's routes makes it a job of the working ticket, behind the guard, and not a call
    beside it.
  - **`behind`** says that `ticket` (the evaluation) is of an older revision than `record`:
    the numbers on the screen are of the ticket before the last edit. To draw.
  - **What is live** (UI-05; decided 2026-12-05): the store has `reason` (nothing of the
    ticket is live, and why), `legs` (each leg: live, not, or without a quote; and whether it
    is estimated), `totals` (one state for the block, with the count of legs that are not
    live) and `numberState(probability)`. `totalsLine` in `lib/ticket/live.ts` makes the line
    "1 of 4 legs not confirmed since the stream came back at HH:MM:SS ET". The panel draws
    these and has no rule of its own. The chain's marks are the pattern: muted on the stale
    tint, the reason in a title (`StrikeRow.svelte`).
  - **After every return of the stream a market-implied number is not live until the next
    fit,** about 30 s. Read in the code, not measured. The panel will show it: measure it
    there, and decide then on a fit due at the return (section 8).
  - **`Ticket.dividend`** has the dividends that the payoff pays a stock leg (part 1), and
    `Probability.fit_at_us` and `not_live` the fit of a market-implied number: for the notes
    of the probabilities column.
  - **The browser tests:** `Api.clear()` in `e2e/clicks.spec.ts` deletes the working tickets
    of the symbols of the tests. A symbol keeps its ticket, so a test must start from none.
    The made-up chain has a mode that sends only what changed (`e2e/madeup.ts`, `delta`):
    whatever the panel holds between messages is to be tested there or on the real backend,
    not on the mode that sends every row.

- *Done 2026-12-07* (requirements, section 3, "WP-1.6"; section 8, "From WP-1.6"). What WP-1.7
  can read is in its package text; what is carried is WP-1.6Z's and section 8's.

**WP-1.6Z Legs at zero, and legs left out** (S; proposed 2026-12-07, the owner's look of WP-1.6)
- *Why:* a leg stepped to zero should stay in the ticket, grey and in italics, so that a short
  leg can become long (and back) without being lost; and a leg should be left out of the
  calculation for a while, keeping its quantity and side, by a small control in its row or in the
  quantity control. Today a record holds no leg of no quantity (422, "a quantity is not zero"):
  WP-1.6 keeps the row only while its control is open.
- *Build:* in the backend, a leg of quantity 0 and a flag that leaves a leg out (`LegRecord`, the
  checks of `s3t.analysis.ticket.check`), and every user of the legs skipping such a leg: the
  strategy name, the units, the prices and totals, the payoff, the margin, both models of
  probability, the dividends of stock, the assignment flags, a saved copy's snapshot. On the wire
  the flag of a `TicketLeg` (one change of `ticket.proto`, `make gen`). On the page: the row of
  such a leg grey and in italics, the control of exclusion, the control that no longer lets a leg
  go at zero; for stock and held legs too.
- *Decide in its plan:* whether a leg at zero and a leg left out are one state or two; what the
  chain's mark shows of them; whether Save keeps them.
- *Read first:* the requirements, section 3, "WP-1.6", items 1 and 2 of the owner's decisions;
  `lib/ticket/step.ts` (`Place`), `components/ticket/TicketPanel.svelte` (`drawn`).
- *Built 2026-12-09 and 10* (requirements, section 3, "WP-1.6Z"; section 8, "From WP-1.6Z"). The
  three points to decide became eight in its plan, each decided by the owner on 2026-12-09; the
  details as built were decided on 2026-12-10. **Closed by the owner on 2026-12-10,** after the
  owner's look.

**WP-1.7 Payoff panel** (M)
- *Build:* the graph with the three lines, the expected-move band, strikes and breakevens;
  the pointer line with probabilities; the range control and the edge marks; the table with
  its own legend; date and volatility controls; maximise; interpolation of the grid between
  requests.
- *Decide here:* ECharts or an own canvas for this graph, by whether ECharts carries the
  pointer line and edge marks without workarounds.
- *Measure:* PRF-02.
- *Closes:* WB-07, WB-10, WB-16, WB-17, PRF-02.
- *From WP-1.4D (2026-12-04): the date of the panel is a need.* The route of `below` takes
  `shown`, the column whose date the panel shows. Only that date's two expirations are put in
  use; the other columns between expirations that nothing uses have no values and say why.
  - The first answer of a date has a reason and no values. Ask again: the quotes rest for a
    second, then fill; on the fake broker the values were there within 4 s.
  - The need lasts `[ticket] dated_s = 15` after the last question. A panel that shows a date
    asks again within that time, and stops asking when its page is hidden: the request is
    REST, and the hidden page does not end it.
  - A date between an AM and a PM expiration of one day: decided 2026-12-03, later (section 8).
- *From WP-1.5, part 2 (2026-12-05):*
  - **The panel reads the working ticket from the store that the chain edits**
    (`stores/ticket.svelte.ts`): `ticket` for the figures at the first expiry, `record.revision`
    to know that the legs changed and the grid is to be asked again. Until the first click
    there is no ticket.
  - **PRF-02 has a pattern in PRF-08's tool:** `frontend/e2e/measure/`, a Playwright
    configuration of its own, a make target, the engines one after the other, the load average
    with every row. Firefox and WebKit draw 30 frames a second under Playwright here; a late
    frame is judged against the engine's own median.
  - **What cost frames in WebKit was drawing many cells at once, not reading many values:**
    148 rows redrawn with every update. The payoff table has many cells: change only those
    whose text changed, and keep what is drawn small.
  - **Where things stand:** nothing that comes and goes above something that is clicked or
    pointed at. The information box takes the focus now, so a long legend can be scrolled by
    the keys.
- *From WP-1.5R (2026-12-06):*
  - **`BelowColumn.fit_at` and `not_live`** (REST) say of which fit a column of the
    probability below a price is. Judge them as the store judges a market-implied number
    (`lib/ticket/live.ts`, `numberLive`): by the fit's time against `liveSinceUs`, and not
    live while `not_live` is above 0. The basis is `stores/basis.ts`.
  - **The payoff pays a stock leg its dividends** (part 1): `Ticket.dividend` lists them. The
    figures at the first expiry have them already.
  - **`behind`** of the ticket store: the evaluated ticket is of an older revision than the
    record. The grid is asked again by `record.revision`; until its answer the graph is of
    the ticket before the edit, and says so.
  - **A request of the panel is REST, and no topic's rule covers it.** Look at its answer
    again when it comes: drop it when the store was closed or the revision moved on (the
    pattern is the guard of `lib/ticket/working.ts`).
  - **The page's own scroll must not close what a click opened** (`ChainGrid.svelte`,
    `scrolled`): compare the place, do not wait for an event.
- *From WP-1.6 (2026-12-07):*
  - **Where the panel goes:** `screens/Workbench.svelte` has the right side as a column: `.top`
    (the ticket and the probabilities) and `.payoff`, an empty area that takes the rest of the
    height (at least 220 px). One container query on the right side stacks the probabilities
    under the ticket below 720 px; the owner found that order good. The ticket has one height
    whatever it holds, so the payoff does not move when legs come and go.
  - **The model of the switch** is `model` in `Workbench.svelte` (`MARKET_IMPLIED` or `REPLICA`
    of `lib/ticket/numbers.ts`, kept in the browser under `s3t.workbench.model`): give it to the
    panel for the route of `below`.
  - **When maximised the payoff carries the ticket and probability figures** (WB-07): the pure
    modules have them (`lib/ticket/panel.ts`: `totalsOf`, `greeksOf`, `breakevensOf`, `priceOf`;
    `lib/ticket/numbers.ts`: `numbersOf`, `numberText`, `fullName`).
  - **Colours:** the semantic colours (`--profit`, `--loss`, `--call`, `--put`) miss 4.5:1 as
    text on the light theme's panel. Lines and areas of the graph may use them; text uses
    `--fg` with a tint or an edge.
  - **What is shown already:** the ticket's boxes say "Unlimited" and "m" (model values); the
    edge marks of WB-17 (`payoff.at_zero`) are the payoff's. The expected P/L is labelled "at
    expiry"; how it is shown is to be thought over in a session of its own (the owner).
  - **Pop-ups:** `lib/place.ts` places one at its anchor; `lib/scrollable.ts` makes an area that
    scrolls a stop of the Tab key while it overflows.
- *From WP-1.6Z (2026-12-10): which legs the payoff reads.*
  - **The payoff is of the legs that count.** A ticket's record can hold a leg at zero and a leg
    left out (`out`). Neither is in a figure: `Ticket.payoff`, the breakevens, the probabilities,
    the grid (`POST .../grid`) and the probability below a price (`.../below`) are all of the
    ticket without them. The backend makes them so; the panel has nothing to leave out there.
  - **What the panel draws of the legs themselves** (strikes on the price axis, a legend of the
    legs) it filters with `counts(leg)` of `lib/ticket/step.ts`, the one place of that rule on
    the page. `ticket.leg` of the store has every leg of the record, with its marks.
  - **What the store gives:** `record` with every leg and its `out`; `ticket.leg` the same legs
    with their marks; `ticket.payoff.horizon`, the first expiration of the legs that count (read
    this, not the earliest date among the legs); `totals.legs`, how many legs count.
  - **`record.revision` rises with every edit,** also one that changes no leg that counts: a step
    of a leg that is left out, or the flag of a leg at zero. A grid asked again by the revision is
    then the same grid. The panel may ask again all the same, or compare the legs that count.
  - **A ticket in which no leg counts** has no payoff (`payoff` unset), as an empty ticket: its
    grid answers 503 and its `below` 422. A question below a price at an expiration that only
    such legs are in answers 422 too.
  - **Each edit asks the replica's simulation again,** so its P50 and CVaR say "not computed yet"
    for a moment after a leg is switched out or in (section 8).
- *From the backend fix session (2026-12-10): the CVaR, and a level at a price of zero.*
  - **A breakeven can be 0.** Bought shares and calls at a typed net price of 0:
    `payoff.breakevens` holds 0 and `payoff.at_zero` is 0. A mark of it lies on the left edge
    of the price axis, or outside a range that does not start at zero.
  - **Its row of the probabilities comes as any other:** `below` with the value 0 (so "above"
    is 100), and `touch` without a value and with the reason "a price of zero is not reached in
    this model: it has no jump and no default". `levelCell` writes a dash for it. Show a number
    with a reason as it comes; do not leave the row out.
  - **The pointer line cannot ask at 0:** the route of `below` refuses a range that does not
    rise from above zero (422). A range control that reaches zero asks from a price above it.
  - **The CVaR needs nothing of the panel.** It is the mean of the worst outcomes, never above
    their level and never below the maximum loss of a defined-risk ticket; until this session
    it could be either, about once in 600 to 2,000 made-up tickets at 5 %. The note "the worst
    outcomes are all the same result: a flat part of the payoff" now also comes where the two
    ends of the flat part differ by a rounding.
  - **Not mended, and seen in the figures the panel shows:** in a very large ticket (a thousand
    index spreads typed at a net price of 0) a flat part at a P/L of zero can read as a profit:
    a breakeven and POP then differ by the flat part (section 8).
- *Part A built 2026-12-10* (requirements, section 3, "WP-1.7, part A"; section 8, "From WP-1.7,
  part A"). The plan of the session, with its fourteen decisions and the ten differences from the
  mock-up, was approved by the owner the same day, every proposal as proposed; what it decided is
  in the requirements block, and what part B needs of it below. **Split at the plan's
  point** (the graph done; the table, the maximised panel and PRF-02 not): the owner chose a fresh
  session at 59 % of the context, and before part B a session on vertical space (section 10).
- *For part B* (the plan's decisions hold; read the requirements block first, then
  `stores/payoff.svelte.ts` and `components/payoff/PayoffPanel.svelte`):
  - **The table (D7):** rows are prices of the grid at a step that is a multiple of the grid's
    (`store.prices.step`; about 25 rows, 50 maximised; high to low; the row nearest the price
    with an edge, not orange text); columns 7 of the grid's dates, now, five between, the expiry,
    and the selected date as an eighth where it is none of them; cells from `store.dated` (the
    shifted grid while a shift is asked), whole dollars, five tints of profit and loss. A native
    `<table>` with a sticky head in a `div role="region"` with `scrollable`: the scroll around
    the table, not inside it (the fault of WP-1.6Z). Only the cells whose text or tint changed
    are written: count the writes in a browser test (a `MutationObserver`). The accessibility
    test with the table overflowing, both themes. A Graph and Table switch in the header; the
    legend line of the table (profit, loss, the nearest price, the shift). The summary for a
    screen reader then names the Table view.
  - **The maximised panel (D8):** a toggle in the header and Esc; `payoff=max` in the address;
    hides the chain, the divider and the top of the right side; a strip of the ticket's and the
    probabilities' figures from the pure modules, with the model switch (`model` and
    `chooseModel` of `Workbench.svelte`). What the session on vertical space decides may change
    where these stand: build part B after it.
  - **PRF-02 (D14):** `e2e/measure/prf02.spec.ts`, `playwright.prf02.config.ts` on port 4192
    (control 4193), `make prf02` in the Makefile and in `CLAUDE.md`; the engines one after the
    other, the load average with every row; from the input event to the first frame drawn from
    the new answer, for the date, the shift, the range, the model and a leg step. The graph has
    `data-drawn` (a count of canvas draws) and `data-revision`; a mark of the time of a draw is
    still to add. The first probability of a newly chosen date waits for its quotes and is
    reported on a line of its own (proposed with the plan, approved).
  - **The close of the package** as the starting prompt of WP-1.7 has it (its item 15): the runs
    twice, `make properties` twice, `make e2e` in full, the documents, milestone M2.
  - **Part B comes after WP-1.7S** (decided 2026-12-11, owner). What the stages change for it is
    in section 8, "From the session on vertical space", "For part B of WP-1.7": the maximised
    panel's strip is the ticket's two rows of figures (S3), Graph | Table and maximise stand in
    the date's row (S2), the pointer window goes inside the plot (S4). Where that differs from
    D7 and D8 above (a switch "in the header", a toggle "in the header"), the decisions of
    2026-12-11 hold: the panel has no header then. **WP-1.7S is built** (2026-12-12): what part B
    finds of S4 and S5 is in section 8, "From WP-1.7S, S4 and S5", "For part B of WP-1.7" (the
    window's place inside the plot is written, `placeWindow`; maximised, the ticket is hidden, so its
    word to the user needs a place, as the payoff's badge had it under the tabs of S5, a949e55;
    the tabs were replaced by collapsible panels on 2026-12-13, section 8, "From WP-1.7S, S5
    changed").
- *Part B built 2026-12-13* (requirements, section 3, "WP-1.7, part B"; section 8, "From WP-1.7,
  part B"): the table, the maximised panel and PRF-02's tool, in the frontend alone; the plan
  approved by the owner the same day with its proposals P1 to P8 as proposed, a checkpoint before
  PRF-02. **PRF-02 measured** (every step within 96 ms in the three engines, on the loopback
  address). `make check` twice, `make properties` twice, `make e2e` in full (399 of 399). Closes
  WB-07, WB-10, WB-16, WB-17 and PRF-02 (requirements, 4.13 and 4.18).

**WP-1.7S The workbench's vertical space** (L; five stages in three sessions; decided as a package
on 2026-12-11, owner. Frontend only)
- *Why:* at 1440 by 900 the payoff's plot is 204 px high, and at 1024 by 600 the payoff begins
  320 px below the fold (measured 2026-12-11, fake broker, Chromium). The owner found vertical
  space the main challenge at the split of WP-1.7 (2026-12-10). With every stage built the plot
  is about 430 px high at 1440 by 900 and about 340 px in the Payoff tab at 1024 by 600
  (estimated, not measured).
- *Decided:* what is built is in the product definition, 6.3, "Decided 2026-12-11" (owner). UI-11
  and WB-05 are amended there and in the requirements. The stages and what each reads and tests
  are in section 8, "From the session on vertical space", "The staged plan": that text is the
  stage's brief. No decision is taken again in a stage; a stage's plan puts only what the
  decisions leave open.
- *The stages:*

  | Stage | Builds | Size | Needs | Session | Status |
  |---|---|---|---|---|---|
  | S1 | The top line with the menu of the screens and the workbench's controls; the symbol bar gone; the chain without its header | S | nothing | first | built 2026-12-11 (section 8, "From WP-1.7S, S1 and S2") |
  | S2 | The payoff's two rows of controls, the breakevens and the expected move in the second, the state as a badge in the plot; no header | S | nothing | first | built 2026-12-11 (the same block) |
  | S3 | The ticket's two rows of controls and two rows of figures, the legs' rows of 24 px, the line under the legs; the probabilities panel; no headers | M | S2 (the breakevens leave the ticket for the payoff's row) | second | built 2026-12-11 (section 8, "From WP-1.7S, S3") |
  | S4 | The pointer window in place of the legend line and the readout | S to M | S2 (the legend line and the readout stay until here) | third | built 2026-12-12 (section 8, "From WP-1.7S, S4 and S5") |
  | S5 | Tabs "Ticket · Payoff" on a narrow right side | S | S1, S2 and S3 (their heights decide when the side is too short) | third | built 2026-12-12 (the same block); replaced 2026-12-13 by panels the person collapses (owner; section 8, "From WP-1.7S, S5 changed") |

- *Rules of every stage* (the session's, kept): plan mode first; the tests change with the
  layout, in the same stage; the chain's layout tests (`pageScrolls`, three sizes) and
  `e2e/a11y.spec.ts` in both themes pass; a look by the session in the three engines at
  1440 by 900, 1024 by 600 and 800 by 560, then the owner's, before the stage is closed;
  `make check` twice and `make e2e` in full. `make properties` is not needed where nothing of
  the backend changes. The heights before and after are measured and written into
  `docs/measurements.md` with the window, the engine and the load average: the figures of the
  session are estimates until then. The backend is not changed; a stage that finds it needs
  something of it stops and asks.
- *Amends:* UI-11 and WB-05 (their wording of 2026-12-11 is "not built yet": the stage that
  builds a part says so there). Holds: UI-06, UI-09 (the pointer window is a pop-up), GEN-11 (its
  mark stays in the top line; in the status bar alone since the owner's look of S1 and S2,
  2026-12-11), PRB-01 (POP leads on the ticket), WB-10 (its tests read
  `data-values`, which moves to the pointer window in S4).
- *Proposed by the coordinating session (2026-12-11), not decided:*
  - **Three sessions:** S1 and S2; S3; S4 and S5 (the session on vertical space suggested the
    same). S1 and S2 change no file in common. Opus 5.5. **Held so** (2026-12-11 and 12).
  - **The fault of accessibility of a ticket with more than four legs** (section 8, "From
    WP-1.6Z": `aria-required-children` once the legs scroll) is mended in S3, which changes the
    height of those rows and the tests that scroll them. It was left for the review. **Mended in
    S3** (2026-12-11, with its plan): the area that scrolls holds the whole table; the
    accessibility test has a fifth leg.
  - **The details of part A of WP-1.7 that are built and not decided** (requirements, section 3,
    "WP-1.7, part A"): three are overtaken by the decisions of 2026-12-11 (the name of the date's
    line in the legend, the wrap of the controls, the least heights of the payoff's area). The
    other three are put to the owner with the plan of S2: the method of the expected move in its
    title, legs on one strike sharing one mark, the 45 s that the browser tests allow for the
    first values of a date.
  - **WP-1.8 does not run beside a stage, and comes after S1 at the earliest:** both change the
    top line, the symbol box and how a screen opens in a window.
- *Not here:* the table and the maximised panel (part B of WP-1.7); held positions, the
  beta-weighted figures and the name of the expected P/L (sessions of their own); the Status
  screen, which keeps its titles; the mock-ups, which are not changed or published.

**WP-1.7R Fixes from the review of 2026-12-14** (L; four parts, each a session of its own;
proposed by the review on 2026-12-14 and decided as a package by the owner the same day, with
part 1 cut in two as the coordinating session proposed)
- *The parts:*

  | Part | Holds | Side | Needs | Model (suggested) | Status |
  |---|---|---|---|---|---|
  | 1a | The numbers: the margin's pairing, the threshold of a profit, one level over the line, the levels, a line with later legs, the units and the limit, numpy's warnings | backend | nothing | Fable 5.2 | done 2026-12-14 |
  | 1b | The concurrency: the surface's set, the sweeps' batches, the end of the fill after a return, the share at the load | backend | nothing; after 1a, since the margin's stall hides what the event loop does | Fable 5.2 | done 2026-12-14 |
  | 2 | The grid's floor and its question for the exact line, the grid's bounds | backend and wire | after 1a and 1b, so that the wire changes once, with any field they find they need | Fable 5.2 | done 2026-12-14 |
  | 3a | The payoff: its store, the new fields of part 2, its screen, its tests | page | 1a, 1b and 2 | Opus 5.5 | done 2026-12-17 |
  | 3b | The ticket: the limit, the rounding of a price, the stock row, Save, a working ticket deleted elsewhere; the 90 s of the accessibility test | page | 1a; after 3a, one screen a session | Opus 5.5 | done 2026-12-18 |

- *Read first:* section 8, "From the review of 2026-12-14": every finding, where it is and how
  it was established. Each fix begins with a test that fails for the reason found; where the
  test tools hide a fault (a still market, one contract a leg, strikes on 100), the test gets
  what it needs to show it.
- *Decide in its plan, with the owner:*
  - how the margin is kept from stalling the backend: paired by the legs' quantities, off the
    event loop, a lower bound of a quantity, or more than one of these. `pricing/margin.py` is
    a port of `backtester`'s `margin_model.py` at commit `0a296d2`, "the rules and their code
    unchanged" (PRC-03): the plan says what it changes against the source, the rules and the
    source's tests stay, and the owner decides what the source gets (that repository is not
    changed from here);
  - the threshold of a profit: one tolerance that the line carries, relative to the gross
    dollars of its terms, in place of `PROFIT_TOL`; it is the payoff's rule too, and the
    breakevens of `docs/acceptance/R1.md` are read with it;
  - what an entered limit is when no new leg counts: dropped, or kept with the field off;
  - how the line at expiry stays exact where no step of the ladder fits: the strikes that count
    among the grid's prices (a change of the grid's question), or a word on the panel;
  - whether a collapsed payoff asks: proposed nothing, and at once when opened ("current when
    opened" is as built, not decided);
  - whether the chain behind the maximised payoff keeps its view: proposed yes, with a sentence
    in SUB-05 (the requirement's wording is the owner's);
  - Save under a name that another saved ticket of other legs has: say it, or put the strikes
    into the generated name.
- *Part 1a, the backend's numbers:*
  - the margin's pairing (`pricing/margin.py`), with a timing of an evaluation at a large
    quantity beside PRF-01;
  - the market-implied numbers: the threshold of a profit as decided; values within `LEVEL` one
    level over the whole line, and the note reading `LEVEL`; a level on the fit's first or last
    strike compared in the logarithm; the short strikes from what is short on balance; the
    expected P/L and the CVaR of a line with later legs summed on points that lie where the
    probability lies, with a test against the curve's own sum;
  - `units_of` where no new leg counts, with the limit as decided;
  - numpy's warnings as errors in the backend's tests.
- *Part 1b, the backend's concurrency:*
  - the surface: a set that got its values is judged by the values the last fit took, not by
    the pairs it was begun with (`analysis/surface.py`); a service test on a moving market
    with the real `refresh_s`;
  - the open interest: a batch that waits for the sweeps' own share is not "not sent";
    `[interest] change_share` refused at the load when it holds no chunk;
  - the feed: the fill after a return ends when what was granted at the session's start is
    sent (`subs/local.py`).
- *Part 2, the wire (one change, one `make gen`), with part 1's fields:* the grid's answer says
  that a shift was held at the floor; the grid's question as decided for the exact line; the
  grid's `estimated` is already there. Proposed with it, since it was asked before and is the
  cause of one finding: the grid's bounds on the wire (From WP-1.7, part A, B1).
  Parts 1a and 1b need no field (2026-12-14). From part 1b, with the same `make gen`: the
  comment of `open_interest_unsent` in `chain.proto` names two causes of a batch that is not
  sent, and there are three now (no turn for 90 s).
  **Built 2026-12-14** (section 8, "From WP-1.7R, part 2"; requirements, section 3, "WP-1.7R,
  part 2"): `GridQuery.strikes`, `GridRecord.floored`, `Ticket.grid_bounds`, the comment, and a
  cheap stock of the fake broker. The page is not changed and reads none of them: the list of
  what part 3 changes for each is in section 8.
- *Part 3, the page* (3a, the payoff's store and screen and their tests, built 2026-12-16: section 8,
  "From WP-1.7R, part 3a"; 3b, the ticket and the 90 s, built 2026-12-17 and 18: section 8, "From
  WP-1.7R, part 3b"):
  - the payoff's store: an answer is given to the screen only while its question is wanted (no
    leg counts, no option leg counts, Clear); the refusal that is shown is the one that closes;
    the badge says what blocks the asking; a new snapshot of the ticket counts as moved; the
    P/L muted by the grids alone, the probabilities by `below`; the date's line over the prices
    of its own answer; a collapsed panel as decided; unit tests of the store;
  - the payoff's screen: the exact line as decided; the floor's and the estimate's word; the
    axis' labels at seven figures; Esc with a pinned window; maximised without a ticket; the
    information box's text;
  - the ticket: the limit as decided; a price rounded in one place and stepped from what is
    shown; the stock row's control (the focus, Esc, a typed text that is no whole number); the
    stock row's mid; Save as decided; a working ticket that is deleted elsewhere;
  - the tests: `RACE_MS` narrowed to a request that was sent before the edit's answer;
    `DATED_MS` near 10 s once part 1 is in; 90 s for the accessibility test of the made-up
    chain; `prf02.spec.ts` asserting what its header says; a browser test with strikes on 5, a
    wide range and some hundred contracts.
- *May wait until after R1, each small and none a wrong number on a screen:* the run of the
  replica keyed by its inputs' signature; `save` evaluating again when the evaluation's revision
  is not the ticket's; the two loops of the surface and the chain's timer that would end
  silently on an error; an expiration whose answers state an earlier day, and strikes listed
  after a sweep (both wait for what the live feed does); the hysteresis of the auto range (to
  be watched on the live forward at WP-1.9 first); the canvas' identity and the pixel ratio;
  the small texts and roundings listed in section 8; `BELOW_REFRESH_MS` against `dated_s`;
  uvicorn's ping written down.
- *Done when:* `make check`, `make properties` and `make e2e` pass twice in a row, every finding
  has its test or a line that says why it is carried, and the screens that changed were looked
  at in the three engines and by the owner.

**WP-1.8 Symbols, watchlists, windows** (S)
- *Build:* symbol search; watchlists with the `quotes` topic; each screen in its own window
  following the shared symbol and ticket.
- *Closes:* UI-01, UI-02, UI-04, WB-09 (watchlists).
- *From WP-1.4D (2026-12-04): each window is a connection of its own, with its own word on
  whether it is hidden.* A window that is hidden for 10 s loses its `quotes`, `chain` and
  `ticket` subscriptions and gets them again when it is shown; another window of the same
  session keeps its own. `status` and `selection` go on in a hidden window, so it still follows
  the shared symbol and ticket. A watchlist asks the quotes of its symbols as the `quotes`
  topic does today, all of them: the rows in view of a long list are not a need yet.
- *From SUB-06 (decided 2026-12-04):* a symbol of a watchlist can be marked "collect open
  interest"; the background sweep that reads the mark comes with R3. Here: store a watchlist
  so that a symbol can carry such a mark. The mark itself need not be shown yet.
- *What later packages left for it* (gathered by the coordinating session on 2026-12-18; each is
  in section 8 under the block named):
  - **The top line** (From WP-1.7S, S1 and S2): the symbol box stands in the top line, lent by
    the workbench (`LendTopLine`), and the menu of the screens has "in a new window". A window
    opened that way was seen by the tests only. A watchlist opened from the symbol box is this
    package's (product definition 6.3, "Decided 2026-12-11").
  - **The payoff** (From WP-1.7, part B; From WP-1.7R, part 3a): a window keeps `payoff=max` in
    its address, and the view of Graph or Table is the browser's; each window has a payoff store
    of its own, a hidden window asks nothing, nor does one whose payoff is collapsed; the chain
    behind a maximised payoff keeps its view in each window (SUB-05).
  - **The working ticket** (From WP-1.7R, part 3b): each window has its own and looks by its own
    topic; a deletion elsewhere is said in every window that showed the ticket. **Two faults of
    two windows, carried here and not built:** the chain's quantity control on a contract stays
    open when another ticket takes the place of the followed one, and a step then makes a leg
    there; a queued edit lands on the ticket that is followed when its turn comes.
  - **The open interest** (From the backend session, second half): a symbol marked "collect open
    interest" is swept for the day's figures from 07:45 New York on a trading day, within the
    sweeps' share of the change budget.
- *Found by the coordinating session on 2026-12-18 (read in the code and the documents):* nothing
  of a watchlist or of a symbol search exists. The state file has no table of watchlists and no
  migration for one; no route serves them; the broker interface has no search of symbols, and
  note B holds no measurement of one (it names the broker's own `/watchlists` and
  `/public-watchlists` and nothing more). The symbol box takes a typed symbol. No requirement
  says what the search is, and WB-09 says of watchlists only that they "can be created and
  edited". So the package is not S, and it is not the frontend's alone.
- *The scope, decided 2026-12-19 (owner)* in a session of its own that built nothing: twelve
  decisions in the requirements, section 3, "The scope of WP-1.8", and the product definition,
  6.3, "Decided 2026-12-19". What that session saw of the page, the live check of the broker's
  search and lists, and the brief of each part are in section 8, "From the session on the scope
  of WP-1.8": that text is the part's brief. It takes the place of the three parts that the
  coordinating session proposed on 2026-12-18, and of its list of what was to decide. No
  decision is taken again in a part; a part's plan puts what the block lists under "Left to the
  plans of the parts", and what else the decisions leave open.
- *The parts* (the session's plan, approved by the owner with it; placed 2026-12-19):

  | Part | Builds | Side | Needs | Size | Model (suggested) | Status |
  |---|---|---|---|---|---|---|
  | 1 | The broker's side: the search of symbols and the reading of the broker's lists as neutral calls, their entries of the allow-list, the fake's documents, the recording and the replay, the broker's IV rank in the market metrics | backend | nothing: the live check is done | M | Fable 5.2 | **done 2026-12-19**, with the owner's run of the check and what followed from it |
  | 2 | The lists and the wire: migration 0005, the routes of the lists, the copy and the search, the metrics of a whole list, the rank and the earnings date on the wire, a selection that refuses an unknown symbol, the wait of `grid`, `below` and `save` until the ticket can be valued | backend, wire | part 1 | M | Fable 5.2 | **done 2026-12-20**; the exact list for parts 3 to 5 is in section 8, "From WP-1.8, part 2" |
  | 2b | A small backend session, added 2026-12-20: the registry of instruments keeps "not found" for the day (decided by the owner on 2026-12-20, to be built before part 4); a look at the API tests' rig, which runs the surface's fits in the real process pool against the virtual clock | backend | part 2 | S | Fable 5.2 | **done 2026-12-20**: both built, the second after a look and on the owner's word; section 8, "From WP-1.8, part 2b" |
  | 3 | The windows: the symbol followed, the link in the address, `ticket=ID`, the hidden window, the two faults of two windows carried from WP-1.7R, the requests ended when the page leaves a ticket, a wrong symbol said at the box | page | part 2 | M | Opus 5.5 | **done 2026-12-20**, with the chain's old route taken out of the backend; section 8, "From WP-1.8, part 3" |
  | 3b | A link by the ticket, added 2026-12-20 (owner, at the look of part 3): an unlinked window works on a ticket of its own, also of the symbol that the others show. **A brainstorm with the owner first,** then a plan; what is known and what is open is in section 8, "From WP-1.8, part 3", "For part 3b" | page; of the backend the ticket selected last for each symbol, with no change of the wire (the brainstorm, 2026-12-20) | part 3 | M, estimated: the backend S, the page M | Opus 5.5 | **the brainstorm done 2026-12-20** (section 8, "From the brainstorm of WP-1.8, part 3b"); **the build done 2026-12-21** (section 8, "From WP-1.8, part 3b, the build"). Placed 2026-12-20 in two steps: the brainstorm, a session that builds nothing and ends with the owner's decisions and a plan; the build after it. The brainstorm showed that part 4 need not wait; the build comes before it all the same (decided 2026-12-21, owner: below) |
  | 4 | The box's pop-up: the matches while typing, the chosen list with its rows, the broker's rank in the top line | page | parts 2 and 3 | M | Opus 5.5 | **done 2026-12-22**, with three changes of the owner's look; section 8, "From WP-1.8, part 4" |
  | 5 | The screen "Watchlists": new, rename, add, remove, reorder, delete, the copy from the broker | page | part 4 | S to M | Opus 5.5 | **done 2026-12-23**, on Opus 5.6, with a double click of the owner's look; section 8, "From WP-1.8, part 5" |

- *Part 3b, as the coordinating session places it (2026-12-20; proposed, not decided).* The owner
  asked for it at the look of part 3 and agreed to a brainstorm first. It is new scope in R1: it
  takes back decision 1 of part 3 and decision 8 of the scope, and perhaps the rule that a symbol
  has one working ticket for the page.
  - *The brainstorm first, as a session of its own that builds nothing,* as the sessions on the
    vertical space and on the scope did. Its questions are in section 8, "From WP-1.8, part 3",
    "For part 3b", "To talk over with the owner". It also says whether part 4 has to wait.
  - *Part 4 leans on little of it:* a match or a row that is clicked calls
    `following.choose(symbol)`, which is there. It has to wait only if the brainstorm changes
    what the link button says, what a choice of a symbol does to a window's ticket, or the top
    line beside the box, where both would build. Until that is known the order of the part's
    session stands: 3b before part 4.
  - *With it, or with whichever part of the page is built first:* the ticket's first row, which
    wraps for a moment at 1024 by 600 so that its buttons jump (section 8, "From WP-1.8, part 3",
    "Found"). A click that meets the jump does nothing, and it most likely failed one browser
    test of part 3's close in WebKit. The remedy is read and not built: the basis of the name's
    width in `TicketPanel.svelte`. A "New ticket" in that row would make it worse.
- *The build of part 3b, as the coordinating session places it after the brainstorm (proposed
  2026-12-20; **decided 2026-12-21, owner:** the build before part 4, in one session with a
  checkpoint, on Opus 5.5).* The brainstorm is done (2026-12-20, `3e50c3c`: three documents, no
  code). The owner's eight decisions and the details a to h are in the requirements, section 3,
  "WP-1.8, part 3b, the brainstorm". The plan of the build, with its steps 1 to 9, its tests and
  what to read first, is in section 8, "From the brainstorm of WP-1.8, part 3b": that text is
  the build's brief. The decisions and the details are the owner's, and so are the place of
  the build, its one session and its model (2026-12-21). The steps of the brief stay a
  proposal until the build's own plan is approved.
  - *Next, and before part 4.* The brainstorm found that part 4 need not wait: the link button
    and the top line stay as they are, and part 4 only calls `following.choose(symbol)`. The two
    share `SymbolBox.svelte` and `Workbench.svelte`, so they are built one after the other in
    the shared tree, in either order. The build comes first for three reasons. UI-02 and API-07
    are open again until it closes them. It changes what a choice of a symbol does to a window's
    ticket, so part 4's tests then run on the rule that stays. Its first step is the remedy of
    the ticket's first row, the one thing known to fail `make e2e` now and then, and two more
    parts of the page run that suite after it.
  - *One session with a checkpoint,* as the brainstorm proposes: after steps 1 to 5 and their
    unit tests the owner runs `/context`; should it not fit, steps 1 to 5 and then 6 to 9. Opus
    5.5, as for the parts of the page so far. The case for Fable 5.2 is the working ticket's
    store (`lib/ticket/working.ts`: one guard, one queue, and with this build two modes), on
    which part 4 and every later screen of the ticket build; the review of 2026-12-14 found
    faults in the page's stores that their tests had not shown. The owner chose Opus 5.5
    (2026-12-21).
  - *It changes the backend* in one place (step 2: the ticket selected last for each symbol, in
    `analysis/tickets.py`), with no change of the wire and no `make gen`. That is in the brief,
    so the session need not ask for it; anything else of the backend it writes down and does
    not build.
  - *For part 4's brief:* its tests assert the symbol after a choice, not the ticket.
  - *Checked by the coordinating session on 2026-12-20, read in the code:* the files that the
    brief names are there (`lib/following.ts`, `stores/following.svelte.ts`,
    `lib/ticket/working.ts` with `working.test.ts`, `stores/ticket.svelte.ts`, `LoadMenu.svelte`,
    `TicketPanel.svelte`, `SymbolBox.svelte`, `Workbench.svelte`, `windows.spec.ts`,
    `ticket.spec.ts`, and `select` and `delete` in `analysis/tickets.py`). **One place of the
    brief reads wrongly:** it names the name's `flex: 1 1 120px` in `TicketPanel.svelte`. The
    code has `flex: 1 1 180px` with `min-width: 120px` (`.name`); 120 px as the basis is the
    remedy, as "From WP-1.8, part 3", "Found" says. What two windows do today is the
    brainstorm's own look, in Chromium at one size; it was not repeated. No suite was run: the
    tree's code is that of part 3's close (`e914b56`), and the two commits after it changed
    documents alone.
- *Rules of every part* (the session's, kept): plan mode first; `make check` twice at its close;
  `make properties` for the two parts of the backend; `make e2e` in full for parts 2 to 5; for
  the page a look in the three engines at the three sizes and then the owner's.
- *Closes:* part 2 SUB-05 for the lists; part 3 UI-01, UI-02 and API-07 for the app; part 4 the
  search of WB-09; part 5 WB-09 for watchlists, UI-04, and the package. UI-02 and API-07 are
  open again since the brainstorm of part 3b (2026-12-20); its build closes them again, with
  the list of the symbol's tickets of WB-09. Closed again by the build on 2026-12-21.
- *The refused grid* (section 8, "From the coordinating session's check after WP-1.7R") is mended
  on both sides (decision 10): the backend's wait in part 2, the page's ended requests in part 3.
  Until part 2 is in, `make e2e` can fail on it now and then: a 503 in the console of a page that
  has left its symbol is that fault and no new one.
- *Not here:* futures in the topic `quotes` (decision 12); the application's own IV rank (R3,
  VOL-04); the public lists of the broker (proposed for part 1's plan: not copied in R1); the
  Status screen's quote list, which stays as it is (proposed for part 5's plan).

**WP-1.8R Fixes from the review of 2026-12-23** (L)
- *Decided as a package on 2026-12-23 (owner), in three sessions.* The review is the fourth, of
  the code from `df01812` to `354cb22` (WP-1.7R, the small backend session, WP-1.8). Its record
  is section 8, "From the review of 2026-12-23": every finding, where it is, how it was found
  and whether the reviewing session confirmed it. The end of that block, "Proposed: WP-1.8R",
  names the fixes of each part: that text is the part's brief. The owner's seven decisions are
  in the requirements, section 3, "The review of 2026-12-23". Placed by the coordinating
  session on 2026-12-23.
- *The sessions:*

  | Session | Parts of the brief | Side | Needs | Size | Model | Status |
  |---|---|---|---|---|---|---|
  | 1 | Part 1, the backend; then part 2, the wire with the package's one `make gen`, as the session's last step after a checkpoint with `/context` (decided; where that reads high, a fresh session) | backend, `.proto`, the generated trees; the page made whole, not changed otherwise | nothing | M, then S | Fable 5.2 | done 2026-12-23 (section 8, "From WP-1.8R, session 1"); the checkpoint read 38 %, and part 2 went on in the same session |
  | 2 | Part 3a, the page: the lists; and a link from the box's pop-up to the screen "Watchlists" (decided 2026-12-23, owner) | page | session 1: the reason of a row without figures, the limits of the lists and the entries that a copy left out come over the wire | M | Opus 5.5 | **done 2026-12-24**, on Opus 5.6 (section 8, "From WP-1.8R, session 2"); the checkpoint read 38 %; three wishes of the look built with it |
  | 3 | Part 3b, the page: the windows, the workbench and the chain's mark | page | nothing of session 1; after session 2 in the shared tree | M | Fable 5.2 | **done 2026-12-25** (section 8, "From WP-1.8R, session 3"); the checkpoint read 46 %, and the mark was built in the same session; the width of the mark's column decided again the same day (42 px); PRF-08 and PRF-02 taken again; the owner's look the same day |

- *Rules of every session:* plan mode first. Each fix begins with a test that fails for the
  reason found, from the finding's own case; a finding that the reviewing session did not
  confirm is reproduced first, and written down as not reproduced where it cannot be. The fixes
  named in a part are proposals but for the six points decided with the package: the part's
  plan puts them to the owner. No bound of a test is widened. The close: `make check` twice,
  `make properties` for session 1, `make e2e` in full; for sessions 2 and 3 a look in the three
  engines and then the owner's, at the chain's mark above all.
- *The order, decided 2026-12-23 (owner), as proposed:* session 1, then 2, then 3. Sessions 2 and 3
  touch different files of the page (the lists' components; the stores of the windows, the
  payoff and the chain's row), but each runs the browser suite on the whole tree, so they are
  not built side by side.
- *In it from the owner's decision 4 of 2026-12-23* (section 10): the two texts of the wire
  (part 2), and the two of the page (part 3a).
- *A link from the box's pop-up to the screen "Watchlists":* in session 2, with part 3a
  (decided 2026-12-23, owner: "would be good to have"). Part 5 found that only the menu leads
  there. Where the link stands in the pop-up and what it says is put to the owner in the
  session's plan.
- *For session 3, found by the coordinating session on 2026-12-23 (read in the code; **decided
  2026-12-25, owner: in session 3,** how it is mended in its plan).* Decision 3 of the review drops a kept "not found" when a person chooses the
  symbol, and session 1 built it behind `PUT /selection`. The page does not send that request
  in the two cases where the person needs it. A linked window whose symbol is shared already
  asks nothing (`stores/following.svelte.ts`, `share`: "It is shared already: nothing is
  asked"; decision 4 of part 3's details). An unlinked window never sends it: its choice asks
  the topic `chain`. So a person whose open chain says "unknown" and who types the symbol
  again gets nothing of the decision; only another symbol and the way back would do it.
  Proposed: session 3 puts to the owner how such a choice reaches the backend, with its
  failing test first (the review's case: SPY read, then one 404 for its chain), and without
  an unlinked window writing the selection.
- *For session 3, from session 2 (2026-12-24; section 8, "From WP-1.8R, session 2"; **decided
  2026-12-25, owner: both in session 3,** how each is mended in its plan).* The browser's way back can be undone by the page: `setParams` in
  `stores/route.svelte.ts` writes the address of the screen it still takes for the shown one
  (forced in the three engines by a script; that it was the cause of one failure of an older
  test is likely and not proven). Proposed there: it writes nothing while the address names
  another screen. And the rule of session 2's look, that the way back drops a half-typed
  text, is built for the name of a list alone: the ticket's name and its limit are sent by
  `onblur` too, so Chromium most likely sends them (read, not tried). Session 3 tries it and
  puts the rule to the owner.
- *Session 3 has grown by these three.* Its checkpoint stands after the fixes of the stores
  (`Following`, `Working`) with their tests, before the payoff's, the chain's mark and the
  address; where `/context` reads high there, the chain's mark with its look goes into a
  session of its own (decided 2026-12-25, owner).
- *Not here:* what the block lists under "May wait until after R1". What it lists "For the text
  of WP-1.9" goes into that text.
- *Closes:* no requirement is open for it; SUB-05, UI-01, UI-02, API-07, WB-09 and UI-04 stay
  closed on the fake broker, and a fix that changes what one of them says rewords it.

**WP-1.8H The broker's IV rank kept by day** (S)
- *Decided as a package on 2026-12-25 (owner),* the owner's wish of the same day: in the backend
  alone, on Fable 5.2, plan mode first. Right after session 3 of WP-1.8R where that ends
  before the close of Monday 2026-12-28, the next trading day; else before it. The name is
  the coordinating session's.
- *Why now:* the broker's own series of the rank cannot be had, since the API's session does
  not carry it (note B, addendum of 2026-12-25, "The IV rank in the stream" and proposal 3).
  The rank of a day that is not kept is lost. VOL-09 has a daily record in R3; this is its
  first piece, and its plan says how R3 builds on it.
- *Build:* one record a symbol and a day of the broker's rank, with the broker's own stamp
  (`MarketMetrics.broker_iv_rank` and `broker_iv_rank_updated_at`), kept in the state file by
  a migration (the next is 0006). A rank below 0 or above 100 is kept as it is.
- *To put to the owner in its plan:*
  - *Which symbols:* the study says those of the own lists. Their metrics are read today only
    while a list is shown (`Metrics.many`, asked by a list's subscription), so a day on which
    no window shows a list would have no record. So: whether the backend reads them once a
    day by itself, when, and what that costs (one request for 50 symbols; 50 lists of 100 are
    100 requests at the most), within the REST rate.
  - *Which day a figure is of:* the day of its stamp and not the day of the read. On 2026-12-24
    the IV figures of 67 of 70 documents were of 2026-12-22, with a rank's stamp of 2026-12-24.
  - *A day on which the backend did not run* is a hole, and is said as one.
- *Tests:* on the virtual clock: one record a day; a stamp of an earlier day kept under its own
  day and written once; a read that failed tried again; a restart; the copy of the state file
  holds it.
- *Rules:* no change of the allow-list (the metrics' GET is there); no page and no wire, since
  nothing reads the record before R3; no live call but a stated check that the owner allows.
- *Not here:* the application's own rank from the daily candle's IV (R3, VOL-03 and VOL-04);
  the chain and surface snapshot of VOL-09; any screen.
- *Closes:* nothing. The plan proposes how VOL-09 is worded for the piece that is built.
- *Done 2026-12-25,* in one session, planned in plan mode: ten proposals put to the owner with the plan and
  taken as proposed (requirements, section 3, "WP-1.8H"; section 8, "From WP-1.8H"). The backend reads by
  itself at 16:45 New York on every calendar day and at a start where a read is owed; a figure is kept under
  the New York date of the rank's own stamp. VOL-09, STO-01 and STO-03 are worded for it. Not verified: anything
  on the live broker.

**WP-1.8Q The symbol's quote in the top line** (S)
- *Decided as a package on 2026-12-23 (owner): in R1,* after the fixes of the fourth review and
  before WP-1.9. The owner asked for it at the look of WP-1.8, part 4 (2026-12-22; section 8,
  "From WP-1.8, part 4", "For the coordinating session to place"). Nothing of it is designed
  or built. Suggested: Opus 5.5, plan mode first.
- *Build:* in the workbench's top line the quote of its symbol: Last, Chg %, Bid, Ask and the
  broker's IV rank. The owner's words for the look: Last and IVR larger with their labels
  beside them; Chg %, Bid and Ask smaller with their labels above, to save room.
- *First, in its plan: the room.* The line has about 30 px to spare at 800 by 560 (part 4,
  seen). So the plan puts to the owner, with the widths measured at 1440 by 900, 1024 by 600
  and 800 by 560, where the room comes from: from other parts of the line, or a second row
  below the size of a laptop.
- *Where the figures come from, to decide in the plan.* The chain's head carries the last
  price and its source, not the bid, the ask or the previous close (`ChainHead` in
  `chain.proto`, read by part 4). Either a `quotes` subscription of the symbol on the page,
  with no change of the backend, or fields on the wire with one `make gen`. With the
  subscription the plan counts the pairs it adds beside an open chain (SUB-05).
- *Tests:* by position at the three sizes, as part 4's of the rank; a side without a quote (an
  index has no bid and no ask); a stale quote (UI-05); a hidden window asks nothing.
- *Closes:* no requirement names it yet; the plan proposes the wording.
- *Done 2026-12-27,* in one session begun on 2026-12-26, planned in plan mode: three points decided by the owner before
  the plan and eight with it, each as proposed; the arrangement of the figures changed at the owner's look
  (requirements, section 3, "WP-1.8Q"; section 8, "From WP-1.8Q"). It closes WB-18, which is new. Not verified: anything
  on the live broker.

**WP-1.9 R1 acceptance** (L; in two parts, decided 2026-12-27, owner; M in the plan of 2026-11-22)
- *Do:* the OptionStrat checklist over the named structures; the end-to-end suite in three
  browsers; the layout assertions; the PRF measurements of R1 on an idle machine; a trial on
  a trading day with the real broker; the chain's Greek units against Tastytrade's chain.
- *Write:* `docs/acceptance/R1.md` with inputs, results and the differences found.
- *Closes:* WB-11, QA-03, QA-06 (R1).
- *Also, carried from WP-0.9 (decided 2026-12-02, owner): the first look at the app on the live
  broker.* Nothing of the app has been seen on the live broker yet; WP-0.8 saw it on the fake
  broker only. Do it on the trading day of the trial, in regular hours and once in the late
  session, in Chromium and in Safari, at a window of 1440 by 900. Write what was seen, with the
  time, the browser and a screenshot of each point, into `docs/acceptance/R1.md`.
  - **Set-up.**
    - Run the backend on the live broker. Either `python -m s3t`, or `tools/day_run.sh --now
      -- --until +120`, which gives a measured demand and forced drops at set times (`--drops`).
    - The day run listens on port 8790. Log in with the password of `tools/set_password.py`.
  - **No mark of other data (GEN-11).** On the live broker no "SYNTHETIC DATA" and no "REPLAY"
    appears: not in the status bar, and not in the header of any screen. So far this is shown by a
    unit test only.
  - **The status bar** (UI-03, BRK-06, BRK-09, SUB-07; its layout of 2026-11-27):
    - "Backend ok".
    - "Stream ok · 0.5 s", with the period the server granted.
    - "Subs N/10,000": N is what the status screen and the health route say, and nothing is
      pending once the demand has settled.
    - "REST n/min ≤2/s · token renews HH:MM". Between reads the token goes from valid to due to
      lapsed, and the next read renews it; that is as built, not a fault.
    - "Read-only".
    - The time of the data, in New York time with its zone (UI-12).
    - Each part shows its whole sentence when pointed at. The information icon's box opens fully
      inside the window.
  - **The status screen:**
    - The stream: phase, reconnects, the last gap.
    - The use per class and per consumer.
    - The REST state.
    - The rates: the source is "curve" with SOFR and Treasury dates of the last business day, not
      "flat". FRED refused the application's User-Agent until 2026-12-01; if it is flat, look at
      the last error there.
    - The calendar and its version, and the data tiers.
    - The quote list, for example with SPY, SPX and QQQ: the rows move in regular hours. In the late session a quiet symbol
      may be stale for minutes, which is right (UI-05).
  - **A forced drop of the stream,** with the page open (`--drops`, or wait for one):
    - the status bar shows the reconnect, then "gap N s" for ten minutes;
    - the rows are greyed as a whole until their next event, then live again;
    - the page needs no reload.
    - The same is to be expected once a day when the quote token expires (note B, addendum of
      2026-12-01).
  - **The browser's connection:** stop the backend for 10 s and start it again. The bar shows
    "Backend lost · retry N s", the rows go stale, and the page comes back with fresh snapshots,
    without a new login.
  - **The choice of time zone** (UI-12): local time, UTC and a zone by its name each change every
    time shown, and each time keeps its zone.
  - **From WP-1.5, part 2 (2026-12-05), on the chain:**
    - *Never seen on a market, only on a made-up chain:* a stale side and a stale row in the
      late session; "b" on a delta where the own inversion failed; a note that the budget cut
      an expiration; "until 16:00 ET" and "closed" on a day of expiry; a click on a dash.
    - *The open interest:* "OI being collected" in the head of an opened expiration, how long
      the sweep of an SPX expiration takes (about 10 s for 674 contracts on the fake broker,
      seen, not measured), and the day its figures are of, against the rule of the day.
    - *PRF-08 again,* on an idle machine (`make prf08`), and in Safari itself: several
      expirations open in a tall window, values streaming, while scrolling. Headless WebKit was
      late about once for each update when 148 rows were drawn.
    - *The owner's two judgements to take up again:* the snap of the divider feels slightly too
      subtle, to be tried on other screen sizes; the margin of rows is good for normal roots,
      and some lag is accepted on SPX.
    - *Two windows on one ticket:* a click in each at the same moment (the 409 and its second
      try were only forced in a test).
    - *Touch,* which nothing has tried.
  - **Pay attention to:**
    - any figure that disagrees between the status bar, the status screen and `/api/health`;
    - any text cut off at the window's edge;
    - a row that stays live although its symbol has stopped moving;
    - any request in the browser's console that fails, and any error in the backend's log.
- *Gathered by the coordinating session on 2026-12-27: what the packages since WP-1.4 left for
  the acceptance.* Each line names the block of section 8 that has the detail ("From" and the
  package). Nothing here is new work: it is what was built and never seen on a market, what
  was estimated and never measured, and what a session asked to be looked at. What a line
  expects is what its block says; a difference is written into `docs/acceptance/R1.md` and
  mended in a package of its own, not in passing. The results of 2026-12-28, the first run
  with lists on the live broker, are in section 10 under that date: the lists' kinds, the
  open interest, the first read of the rank and the stamps of the IV figures were seen in the
  state file; no screen was seen by a session. Part 2 looks at 1,075 contracts of 2,998 whose
  open interest was zero, and at SPLG, whose rank the broker stamped last on 2025-11-10.
  - **Two parts, and the size L (proposed and decided 2026-12-27, owner).** Part 1 needs no market: the suites,
    the measurements on an idle machine and the comparison at expiry. Part 2 is the trading
    day with the owner at the screen, in regular hours and once in the late session, and the
    record. The lists below are in that order.
  - **Part 1, the suites** (QA-03): `make check`, `make properties` and the browser suite in
    full in one run, in the three engines, each with the load average. The last full runs on
    the tree are WP-1.8Q's (950 browser tests passed, 1 skipped).
  - **Part 1, the measurements, on an idle machine** (QA-08: the load, the CPU time beside the
    wall time, the machine):
    - PRF-01 (`tools/timings.py grid`) and an evaluation by its size (`sized`), after the
      margin's pairing of WP-1.7R, part 1a.
    - PRF-02 (`make prf02`), also on a LAN and in Safari, with its CPU time (WP-1.7, part B).
      It was 97 ms at the most on 2026-12-25 and 63 ms on 2026-12-17, on the loopback address.
    - PRF-03 (`tools/timings.py chain`, also on a recording).
    - PRF-05 on a real surface (`tools/surface_study.py replay ... --speed 1 --refresh 30
      --minutes 10`): a real surface was never timed on an idle machine (WP-1.4, part 2).
    - PRF-08 (`make prf08`): with the top line's subscription added (WP-1.8Q); Chromium's 6 late
      frames of 1,794 at 400 rows while scrolling, seen in one run on 2026-12-25 (WP-1.8R,
      session 3); and in Safari itself, as the list above says.
    - How long a market-implied number is not live after the stream comes back (`make
      notlive`; 28.7 s at the most on the fake broker, WP-1.6).
    - The counts and the waits of the demand (`tools/timings.py demand`), for the comparison
      with the day's counts below.
  - **Part 1, OptionStrat at expiry** (WB-11, QA-06): the eight structures again with the kept
    tools (`tools/expiry_figures.py`, `frontend/tools/optionstrat.ts`; `docs/acceptance/R1.md`,
    section 1). A stated check of an outside site, by hand only. Mids on the half cent: the
    application has one rule for them now, and OptionStrat rounds the prices it shows (WP-1.7R,
    part 3b).
  - **Part 1 is done 2026-12-30** (section 8, "From WP-1.9, part 1"; `docs/acceptance/R1.md`,
    section 2). For part 2 it leaves: PRF-08 in Safari itself while the live chain is scrolled,
    with a second reading that counts the frames above 50 ms with the inspector closed (148
    late frames of 1,608 at Safari's own pace of 17 ms, by the owner's hand); the day run's
    record of the loop's lag on the live stream, as the look at PRF-05 that part 1 could not
    give; and the list of the comparison with an expiration that has not passed.
  - **Part 2, with live quotes, against OptionStrat and the platform** (`docs/acceptance/R1.md`,
    1.2, names what waited for them): the lines before expiry; the Greeks; a calendar or a
    diagonal; the chain's Greek units against the platform's chain (they need no conversion;
    beyond 90 days the application's IV and delta of a stock or ETF option differ from the
    platform's by a few points, and that is expected: WP-1.4G). Beside every platform number
    the stamp of the broker's IV figures is written: on 2026-12-24 the platform itself worked
    with figures of two sessions before (WP-1.4F). The margin's estimate against the broker's
    figure on a position with two short strikes of one cost (the review of 2026-12-23,
    reviewer C).
  - **Part 2, the counts of the feed** (`/api/health`, `subscriptions`, and the Status screen):
    - The pairs of a ticket with one window and of a list, and the time of a ticket's first
      market-implied number, against the fake broker's 130 pairs, 349 to 877, 0.30 s and 1.84 s,
      as part 1 measured them on 2026-12-28 (WP-1.4D, part 2, had 126, 338 to 815, 0.5 s and
      2.9 s, which this text named until 2026-12-30). A second ticket of the symbol in an unlinked window: 4 pairs more on
      the same expiration and 98 on another, on the fake (WP-1.8, part 3b, the build). The top
      line's quote: one pair more beside an open chain (WP-1.8Q).
    - The four figures to judge, as their block says how: the rest of 1 s, the hold of 15 s,
      the bound of 1,000 held pairs, the hidden time of 10 s (WP-1.5, part 2, the backend
      half). The pairs of a window that moves to another symbol stay for the hold (WP-1.8,
      part 3).
  - **Part 2, the chain** (beside the list of WP-1.5 above):
    - The open interest: the head of an opened expiration says the day before until 07:45 New
      York and the day after it; a view open over 07:45 sweeps again within 5 s; the time of
      the sweep of an SPX expiration (the backend session, second half).
    - The last trading instant of an AM-settled index option: `stops-trading-at` was 17:00 on
      the day before for an SPX and an SPXO contract on 2026-12-19, where November saw 16:15
      and 16:00. What the chain's head then says is to be looked at (WP-1.8, part 1).
    - Quantities of three and four digits in the chain's mark, and a held leg with a new one
      of its contract, on the owner's screen and fonts (WP-1.8R, session 3).
    - A chain that says "Not known to the broker": the symbol typed again in a linked window,
      and by a click on its row of a list, reads it again; an unlinked window cannot, which is
      placed after R1. Whether the live broker ever answers 404 for a symbol it knows (the
      review of 2026-12-23, reviewer A; WP-1.8R, session 3).
  - **Part 2, at the forced drop** (beside the list above):
    - The refill's own time and pace and the rate errors of the drop are written by the day
      run. Not measured yet: a refill near the minute's cap, two refills close together, a
      drop at the open (the backend session, second half, "from B").
    - An expiration of more than 200 contracts with the OI column shown, so that its sweep
      runs when the drop comes: "being collected" through the return, then the day with every
      cell filled; away for 30 s or more, "OI not collected, asked again". Not good: a day
      with empty cells, or "not collected" for ten minutes while the stream is connected (the
      small backend session).
    - A second drop soon after the first, with a sweep under way (the review of 2026-12-23).
  - **Part 2, the ticket, the probabilities and the payoff:**
    - How many of the ten tries a newly chosen date needs; how long "estimated" stands after a
      click, and whether a wide quote makes it last; whether the IVs of real legs reach the
      floor at ordinary shifts; the auto range on a forward that jitters (WP-1.7R, part 3a).
    - The prices of a stock's row, fitted to their cells, seen on made-up quotes to 1,234.56
      only (WP-1.7R, part 3b).
    - A ticket with stock and an option of the day, the page open across the settlement: the
      probability at the pointer goes. No browser has seen it (WP-1.8R, session 3).
    - A refusal of the grid outside market hours: asked again six times in half a minute, then
      not. The grids of a minute while a leg's quote comes and goes (the review of 2026-12-23;
      WP-1.8R, session 3).
  - **Part 2, the windows:**
    - A wrong symbol, and a match of the search that the box then refuses; how long the choice
      of a symbol that was not seen before takes; the 20 s of a choice while the broker is
      slow (WP-1.8, part 3).
    - Several windows on two monitors through the day: whether a click in a window of another
      symbol, which moves every linked window, is what the owner wants, or whether windows are
      mostly unlinked (WP-1.8, part 3).
    - A choice in an unlinked window that is linked a moment later; Clear and the first clicks
      after it; a reload of an unlinked window on its own ticket over a slow link; windows
      that the browser restores with old addresses; a window opened at `ticket=ID` while the
      backend starts; a choice while the topic `selection` is slow, where the window moves
      after 2 s by the answer; an edit that waits when the workbench is left (the review of
      2026-12-23; WP-1.8R, session 3).
  - **Part 2, the search:** how the pause of 400 ms feels to type with; the matches on a moving
    market; a long own list that leaves the broker's group empty (WP-1.8, part 4). A search for
    `S&P` and `AT&T`, which the application does not send and says so, and whether the broker's
    search would take them; whether a search names a symbol twice; `spy` in small letters in
    the box and as an entry (the review of 2026-12-23; WP-1.8R, session 1).
  - **Part 2, the owner's lists:**
    - The copy of the real lists: their futures, options and crypto, a list of more than 100
      entries, `listed` against `copied`, an entry that is none here and is named in the
      dialog, an entry over 32 characters, two lists of one name at the broker (WP-1.8, part
      5; WP-1.8R, sessions 1 and 2).
    - How long the first showing of a copied list takes (about 50 s for 100 symbols, computed)
      and how long "no quote yet" stands; "…" and the reasons of a missing rank; a rank above
      100 against the platform; rows of NDX or BRK/A and of a stock below 1; an index's row,
      whose bid and ask are a dash (WP-1.8, part 5; WP-1.8R, session 2; WP-1.8Q).
    - A list of about 100 shown for an hour in one window and in two, with the count of the
      metrics requests; how long a chain waits that is opened while a list of 100 new symbols
      is first shown (behind 150 views it waited 74 s on the virtual clock; one list was not
      measured); the time of a message with 100 quoted rows; a click into the box while that
      list is shown, where 300 pairs are given up at the first key (the review of 2026-12-23;
      WP-1.8R, session 1).
    - The days to an earnings date, counted from the data's day (WP-1.8, part 4).
    - A double click on a symbol that was not opened before; the drag with a real mouse and a
      trackpad, in Safari too; a key held with the system's own repeat, on a list that can be
      spared; two machines that edit one list (WP-1.8, part 5; the review of 2026-12-23).
    - In the backend's log, none of these is expected: "metrics: those of N symbols could not
      be read"; "kept for the day" naming a symbol that exists; "market metrics: the document
      of ... was left out"; "watchlists: N entries without a symbol and M lists without a name
      left out" (the review of 2026-12-23; WP-1.8R, session 1).
  - **Part 2, the quote in the top line:** SPX, an ETF and a stock beside the platform's; RUT,
    which has no price on the API's stream, and VIX, whose quote has no prices; the change
    before the open and after the close, when the previous close turns to the new day; the
    title of Last while the price moves (WP-1.8Q).
  - **Part 2, after 16:45 New York:** `tools/rank_days.py` says what the day's read of the
    broker's IV rank kept, and at which hours the broker stamped the ranks (WP-1.8H). Then the
    comparing check (decided 2026-12-25 and 2026-12-30, owner): the broker's metrics are read
    once more, as a stated check, and compared with what the record kept: the stamps, and
    whether each figure is the same.
  - **Part 2, a stated check outside the application, for the owner to allow that day:** how
    often the broker's REST quote of RUT is renewed in the session (`/market-data/by-type`,
    which is not on the allow-list; a one-off script, as WP-1.4F's were). The price of RUT is
    built after R1 and its pace hangs on this (decided 2026-12-25, owner).
  - **Where a day offers it, not on one day:** a stock's options, a half day, a holiday, the day
    of expiry and a futures option, for the rule of the day of the open interest; in summer
    time (from 2027-03-14) whether the figure still turns at 06:30 New York (the backend
    session, second half). A ticket that a tool deletes goes from every window with the word:
    R1 has no such tool (WP-1.7R, part 3b).

Order: WP-1.1 and WP-1.5 part 1 can start at once. WP-1.2 needs WP-1.1. WP-1.3 needs only
the pricing core. WP-1.3R comes before every package below it (decided 2026-11-28). WP-1.4 needs
WP-1.1, WP-1.3 and WP-1.3R. WP-1.5 part 2 needs WP-1.2 and WP-1.4D
(the rows in view; proposed 2026-12-03); WP-1.7 and WP-1.8 follow WP-1.4D too (the date of the
payoff panel and a hidden page are needs). WP-1.4D is done (2026-12-04). WP-1.4G is done
(2026-12-03) and blocks nothing. WP-1.4F (proposed 2026-12-04) is a study beside the build: it
blocks no package of R1, and is wanted before WP-1.9 and before the candle backend of R2 is planned. WP-1.4T (decided 2026-12-04) touches the
backend's tests alone. It was meant to come before WP-1.5 part 2, which was built first
(2026-12-05); it now comes before WP-1.6 and WP-1.7 build on the numbers it checks. WP-1.5R (proposed 2026-12-05) comes before WP-1.6 and WP-1.7, which
show the numbers and build on the stores it mends. WP-1.6 needs
WP-1.3 and WP-1.4. WP-1.6Z (proposed 2026-12-07) needs WP-1.6, and changes the backend, the wire
and the page. WP-1.7 needs WP-1.3. WP-1.8 is independent. WP-1.9 closes the release.
WP-1.7S (decided 2026-12-11) comes between the two parts of WP-1.7: it needs part A, and part B
builds on its stages S2, S3 and S4. Within it S1 and S2 need nothing, S3 and S4 need S2, and S5
comes last. WP-1.8 changes the same top line as S1: after S1, and not beside a stage (proposed
2026-12-11). WP-1.7R (decided 2026-12-14) follows the review at M2: part 1a, then 1b, then part 2,
which comes after both so that the wire changes once, then part 3, which needs all three. Proposed 2026-12-14, not
decided: all of it before WP-1.8; before WP-1.9 all but what its text lets wait until after R1.
WP-1.7R is done (2026-12-18). WP-1.8 (its scope decided 2026-12-19) is five parts in a row: part 2
needs part 1, part 3 needs part 2, part 4 needs parts 2 and 3, part 5 needs part 4. Parts 2b
(2026-12-20) and 3b (the owner, 2026-12-20) were added on the way: 2b came before part 3; 3b, a
brainstorm and then a build, is proposed before part 4. The brainstorm is done (2026-12-20): part
4 need not wait for the build, and the two are not built side by side; the build comes first
(decided 2026-12-21, owner). A fourth review comes before WP-1.9 (decided 2026-12-21, owner;
section 10), after part 5 (decided 2026-12-23, owner), and its fixes are a package of their own.
WP-1.4F is decided as a package (2026-12-23, owner) and runs beside the review. WP-1.8Q (decided
2026-12-23, owner) comes after the review's fixes and before WP-1.9. The review is done
(2026-12-23). WP-1.8R (decided 2026-12-23, owner) is three sessions: session 2 needs session 1,
and session 3 comes after session 2 (decided 2026-12-23, owner). WP-1.4F is done (2026-12-25).
WP-1.8H (decided 2026-12-25, owner) needs nothing; it comes right after session 3 of WP-1.8R, or
before it where session 3 would end after the close of 2026-12-28, and not beside it: it changes
the backend under the page's browser suite. WP-1.7R (proposed 2026-12-14, not decided) needs nothing. Proposed: of its part 1
the margin's pairing, and of its part 3 the payoff's store and a working ticket that is deleted
elsewhere, before WP-1.8, which opens more windows onto the one event loop and the same stores;
the rest of its three parts before WP-1.9, which measures an evaluation, compares the
breakevens with OptionStrat and looks at the screens on a moving market. Its part 2 comes
between part 1 and part 3, as the wire half of WP-1.5R did.

## 5. Later releases

Each gets its packages when the release before it is accepted. The entry in "First" is what
the release starts with.

Placed after R1 on 2026-12-23 (owner), each a session to be planned when R1 is accepted
(section 10, "Decided by the owner on 2026-12-23"): the watchlist's table with more columns,
their choice and order, sorting and filtering, and with it the beta-weighted figures, since
both need the broker's beta; how the expected P/L is shown and named and the two models
together on the screen, with R1b; held positions; the payoff's UX and behaviour; a revision
for the delete of a list and for a copy that replaces one. Placed there on 2026-12-25 (owner):
a revision for the order of the lists; the second of two broker lists of one name; "The
broker's matches are missing" that stays for the same text after the broker is back; the
edits that a closed window drops without a word, and the word of a workbench that was left;
a request by which an unlinked window drops a kept "not found" (WP-1.8R, session 3); the
payoff's strike marks that are cut with many large legs, with the payoff's UX; a mark on a
platform number whose broker figures are older than the session before (WP-1.4F; decided
2026-12-28); and the price
of RUT from the broker's REST
quote, as a small package of the backend with one entry more on the allow-list (the source
decided 2026-12-25; WP-1.4F, note B, addendum of 2026-12-25, proposal 1).

Placed after R1 on 2026-12-30 (owner, at the close of WP-1.9, part 1), each a small package of
the tools: the list of the comparison with OptionStrat takes its expiration when it runs, so
that it does not age; the three browser measurements (`make prf02`, `make prf08`, `make
notlive`) record the CPU time themselves (QA-08); the timing tools tell the synthetic market's
own tick from the application's work in the timer's lag.

For the planning of R2 (decided 2026-12-25, owner): the four rules of WP-1.4F for the candle
module are its inputs (note B, addendum of 2026-12-25, proposal 2): one history per
resolution; completeness read from the number of bars and the oldest bar, not from the flags;
no tick bars; the broker's hourly bars looked at for the depth of CND-03.

| Release | Content of the plan | First |
|---|---|---|
| R1b Path numbers and stress | The seeded path simulator with a path-count setting, shared random numbers and an error estimate; management defaults by strategy class; the stress grid; the smile-dynamics selector; their panels (PRB-07 to PRB-11, PRF-04) | Measure PRF-04 with a bare simulator before building around it |
| R2 Chart | Candles in the backend: download, cache, the bar-building rule, sessions, suspect bars, future whitespace (CND-01 to CND-10). The chart behind an own interface with the prototype's time model and its checks ported (CH-01, CH-02, CH-06 to CH-09). Drawings with storage and undo (CH-03 to CH-05, STO-06). Ticket layers and range templates (CH-10 to CH-12). Acceptance against the TradingView checklist and touch on a real device (CH-14) | The candle backend, because the chart depends on its bar and session rules |
| R3 Volatility | IV against realised volatility from the broker's daily series (VOL-01 to VOL-03, CND-11), then the daily snapshot recorder (VOL-09, STO-03), skew and term structure, expected range, bid/ask width, the open-interest sweep, earnings moves, and the IV-history set from the lake (STO-04, STO-08) | The two open checks on the broker's IV series |
| R4 LLM tools | The MCP server over the existing services, its token, the account switch, the tool tests (MCP-01 to MCP-05, MCP-07, SEC-04) | Confirm which Claude clients can reach a host on the VPN |
| R5 Positions and risk, R5b Review | Account reads, marks and Greeks, campaigns, the roll comparator, rule status, the portfolio view; then the review screens (POS, REV, MCP-06, CH-13) | How far back the broker's transactions reach |
| R6 Scanners and alerts | The two-stage scanner within the background budget, the IV-against-realised criterion, alert evaluation and delivery (SCN) | The rotation time for a watchlist of realistic size |
| R7 History, R7b Probabilities stage b | Correlation, simulation on history, the backtester hand-off; then the stage b models, each with its recorded validation (PRB-14) | The studies of the product definition, section 11.2 |
| Recorder | The recorder module, run beside the streamer until the outputs are shown equal (REC) | A byte-level comparison tool for the two outputs |

## 6. Milestones

| Milestone | Reached when | What it proves |
|---|---|---|
| M0 Live path | WP-0.8 done | A quote travels from the broker to a browser through every layer |
| M1 R0 accepted | WP-0.9 done | The foundation runs across every session without a restart, and the limits are known |
| M2 First ticket | WP-1.3 and WP-1.7 done | A ticket can be built by hand and its payoff seen. **Reached 2026-12-13** with part B of WP-1.7, on the fake broker, after the owner's look |
| M3 R1 accepted | WP-1.9 done | The workbench replaces OptionStrat for daily use |
| M4 R2 accepted | R2 acceptance | The chart replaces the TradingView subset |

## 7. Risks and the measurement that answers each

| Risk | Answered by | If it goes badly |
|---|---|---|
| The stream reader cannot keep up once IV is inverted on every flush | WP-0.9, WP-1.2. Result, 2026-11-28: see PRF-03 in `docs/measurements.md`. The chain inverts only the contracts of open windows, and only those whose bid or ask changed | Invert on a slower timer, or only for rows in view |
| The subscription cap counts symbol-event pairs | WP-0.9 | Halve the chain budgets; fewer event types per contract |
| Regular-hours message rates differ much from the after-hours probe | WP-0.9 | Raise the aggregation period; revisit the flush design |
| The Protocol Buffers tool chain is awkward in one of the two languages | WP-0.1. Result, 2026-11-22: not awkward in either language. Bytes and canonical JSON written by Python decode and re-encode identically in TypeScript, in Node and in the three browsers | JSON messages with the same schema discipline, as the architecture note allows |
| The chain grid drops frames with streaming cells | WP-1.5 | Update only visible rows; coarser update batches |
| The surface fit is too slow or unstable on thin expirations | WP-1.1. Result, 2026-11-28. Speed: a fit of SPX takes 150 ms in a worker and the event loop is blocked for at most 5.6 ms (measured, synthetic market); a real slice takes about 85 ms, so a real surface takes seconds, in a worker (one slice seen, the surface computed). Stability: the real 0DTE slice of SPXW kept its own SVI in every minute of two days (a one-off). An expiration with few quotes, far-dated or of a small stock, is not answered (section 8) | SSVI only for those expirations; longer refresh timer |
| The platform replicas drift from the platform | WP-1.4, and a recurring capture check. Result, 2026-11-29: the port equals `tt_replica.py` 0.1 on every stored capture, and a test fails when `tt` holds another version; the measured error is on every number. The capture check runs wherever `tt` is there; nothing takes new captures by itself | Mark the replica as approximate with the measured error |
| The drawing plugin breaks its interface again (it did once) | The own interface module of R2 and the pinned version | Stay on the pinned version; the fallback of the charting note |
| Scope grows inside a release | The requirement list per package | Move the item to section 8, not into the package |

## 8. Carried items

Found but not planned into a package yet.

- Read the broker's API terms of use before publication.
- The margin dry-run test (deferred, product definition 6.4).
- Whether built bars are cut at the regular close.
- The open-source licence and the final name.
- The studies of the product definition, section 11.2.
- An American pricer for in-the-money values of stock and ETF options.
- From WP-0.1 (2026-11-22):
  - The set-up proposals (requirements section 3) and the licence additions and exceptions
    under QA-07 were decided with the owner on 2026-11-22. `make audit` was added the same day.
  - The two npm audit exceptions (glob, minimatch) are revisited when
    license-checker-rseidelsohn 6 is stable (only a release candidate on 2026-11-22).
  - The fallback, if more advisories pile up on the npm licence checker: drop it, and let
    `backend/tools/licences.py` read the licence fields from `frontend/node_modules` itself.
    It already applies the policy and uses the checker only to collect. Packages that state
    their licence only in a LICENSE file then fail, and each needs a named exception.
    **Taken 2026-12-04 (owner):** 22 more advisories had piled up. The checker is dropped and
    both exceptions with it; the tool reads the lock file and compares it with what is
    installed (below, "From WP-1.5, part 1"; requirements, section 3, "Vulnerability audit").
  - Move to TypeScript 7 when svelte-check and openapi-typescript support it.
  - Upgrade Playwright together with the chart prototype and the backtester viewer.
  - In TypeScript, int64 fields arrive as `bigint`. `protobuf-es` 2.17 cannot turn that off: it
    knows `JS_STRING` only (read in its source, 2026-11-24). So product messages use no int64;
    an instant is a `double` of microseconds (decided 2026-11-24, WP-0.5). WP-0.7 follows it.
  - The OpenAPI schema is generated offline and not served (decided 2026-11-27, WP-0.7).
  - There is no CI. QA-04's "before a change is merged" means `make check` before a commit.
  - The protobuf Python code generated by the bundled protoc (35.1) needs a runtime of the
    same major version and no older. `uv.lock` keeps the two together. A `grpcio-tools`
    upgrade means `make gen`.
- From WP-0.2 (2026-11-22):
  - The proposals under the pricing core (requirements 4.6) and the CC0-1.0 allowance that
    numpy needs (QA-07) were decided with the owner on 2026-11-22.
  - REF-05 is closed for the clock. Which instant a contract settles at is a rule in
    `s3t.market.settlement` since WP-0.5 (the broker's `expires-at` is not that instant for
    stocks and ETFs; product definition, 11.1). It has its calendar since WP-0.6.
  - The quoting tick per contract, which widens the IV gate, is to come from the broker's chain
    (WP-1.2). `volcalc`'s tick tables per root were not ported.
  - Two service rules from `volcalc` were not ported into `pricing`. One: no Greeks where there
    is no IV (`enforce_iv_greeks_contract`). Two: PRC-13's fallback to the broker's Greeks. Both
    belong to the chain service (WP-1.2).
  - Index options priced on the parity forward get forward Greeks from `black76`. Delta and
    gamma against the index level need the factor F/S. Decided at WP-1.1 (2026-11-27): the
    factor F/S with the implied yield held fixed, `s3t.pricing.carry`; WP-1.2 applies it.
  - The trading-time clock (`volcalc` `tau_bus`) when it is wanted, on the WP-0.6 calendar.
  - The frozen `volcalc` values match bit for bit with numpy 2.5.4 and scipy 1.18.1. A numpy or
    scipy upgrade can break that; `tests/pricing/test_reference.py` says what to do then.
- From WP-0.3 (2026-11-22):
  - The proposals of the broker package were reviewed with the owner on 2026-11-22 and
    decided (requirements, section 3; the certifi exception under QA-07).
  - BRK-09 was added in the review of the proposals (2026-11-22). The client gives the data
    (`rest_status()`), the topic `status` publishes it (WP-0.7), and WP-0.8 shows it in the status
    bar. How the status bar lays it out is proposed at WP-0.8 (requirements, section 3, "The
    frontend shell"); the mock-ups were not changed.
  - Closed for the broker side only:
    - GEN-02 and SEC-05: the canary test (`tests/broker/test_canary.py`) covers the stream
      token since WP-0.4. The routes and the topics have their own since WP-0.7
      (`tests/api/test_canary_routes.py`). The MCP results follow in R4.
    - GEN-03: the nickname is configured and published since WP-0.7; shown in the top bar since
      WP-0.8.
    - GEN-09: reviewed for the stream at WP-0.4 and for the instruments at WP-0.5. A test
      (`tests/test_repo.py`) holds the keys of the instrument documents inside the broker
      module. The metrics are a record since WP-1.1, with the dividend fields; the same test
      holds their keys. WP-1.2 adds the earnings and the IV per expiration.
  - uvicorn's loggers: done at WP-0.7. The server gets no logging configuration of its own, so they
    reach the one handler of the process, which redacts.
  - The broker's REST limits are not known. The defaults (2 requests per second, burst 4) are
    in `[broker]`. WP-0.9 measures the real limits. The batch of 50 symbols per metrics call
    is untried: the live check asked for two.
  - Whether the quote-token response states an expiry: it does (`expires-at`, seen
    2026-11-23 at WP-0.4). The client reads it. Closed.
  - The expiry instant of a contract (`expires-at`) comes only from the per-contract
    instrument call. It is not needed per contract (WP-0.5): the settlement rule does not use it
    for equity options, and the exercise style is read from one contract per root. The
    allow-list did not grow.
  - The fake broker:
    - has the holidays and early closes of the calendar since WP-0.6;
    - has ES weeklies on Fridays only (live has other weekdays too);
    - carries fewer keys than the live documents. A package that parses more keys adds them
      to the fake. The keys that WP-0.5 reads are in it.
  - For the packages that type the broker's documents (note B, addendum "WP-0.3"):
    - The IV index rank can be above 1, and an entry of the IV list per expiration can lack
      its value (WP-1.1, WP-1.2).
    - SPY's dividend fields in the metrics were 0.0. The dividend schedule of an ETF may need
      another source (WP-1.1). **Corrected at WP-1.1:** that was SPX's document; SPY's amount
      is above zero (note B, addendum "WP-1.1"). No other source is needed for the amount.
  - `../tt` is not a git repository. The ported files name `tt` version 1.6.0 instead of a
    commit.
  - GEN-11 was added in the review of the proposals (2026-11-22). The broker choice and the mark
    in `status` and in the health route are there since WP-0.7; WP-0.8 shows it; R4 puts it in the
    MCP results. WP-0.4 gives the replay broker the recording's date for its "REPLAY" mark.
  - R5, when several accounts are read: account numbers may be shown with their last two
    digits, as in Tastytrade's privacy mode (the owner's suggestion, 2026-11-22), beside the
    nicknames of GEN-03.
  - `config/s3t.toml` was created from the example for the live check. It is git-ignored.
- From WP-0.4 (2026-11-23; part 1, the rework and part 2):
  - The proposals of the package were confirmed by the owner on 2026-11-24 (requirements,
    section 3). The stream file of a recording is one zstd frame with a block flush every
    3 s since then.
  - A reader's queue holds 2,000 batches by default, also the market state's. Whether that
    suits the real rates is judged with the measurements of WP-0.9.
  - For MKT-06 (WP-1.2): the quotes of SPXW options carried no bid or ask time in the
    streamer dumps (note B, addendum of 2026-11-24), so `bid_time` and `ask_time` are `None`
    there. The age of such a quote can only come from the receipt time.
  - The items for WP-0.7 are done. For whoever shows the use: `pending` is 0 while the session is
    down, because nothing is planned for a session that is not there. `granted` less `sent` says
    what is outstanding.
  - **For R2, the candle module:**
    - Two consumers that ask the same candle with different start times count twice, and
      one removal ends both at the broker. The start time is part of the identity of a
      subscription. Decide the rule with the candle module, its only user.
    - A candle subscription is sent again with its original start after a reconnect, so the
      whole history comes again. The candle module may narrow the start.
    - A snapshot ends with a marker: an event with both marks, `snapshot_end` and
      `removed`. It has a time and no prices. The candle module drops events with
      `removed`. The fake sends the same.
    - The marker comes in two kinds, which the record does not tell apart (note B, addendum
      of 2026-11-24). A history that is complete from the start asked for ends at dxFeed's
      "snapshot end". One that was cut at 8,000 bars ends at "snapshot snip", and its time
      is a midnight before the oldest bar. Add a mark if the chart has to know that the
      history was cut.
    - The server states the snip marker again during the day, after an update of the bar in
      progress that carries "transaction pending". So `snapshot_end` comes more than once:
      only the first one after a subscription ends the history. The conversion drops the
      "transaction pending" flag. Add it to the record if the candle module needs it.
    - A candle event without a time is ignored and counted (`ignored_events`; decided
      2026-11-24). The count is in the health route (WP-0.7).
    - `CandlePeriod` has no session and no price attribute (`tho=true`, `price=mark`, the
      alignment `a=s`). Add what CND-03 needs.
  - **For WP-0.9, with `streamer` running:** whether the subscription cap and the change
    limit count per session or per account, and the server's answer to a sixth session (5
    are published).
  - **Not verified live, all for WP-0.9:**
    - The manager against the live server: the refill after a drop, the pacing against the
      real change limit. The live checks ran the session alone.
    - The session in regular hours. A full day. The stall rule on real silence.
    - The server's answer beyond the subscription cap and beyond the change limit. The
      fake's cap answer is invented.
    - Removal in regular hours. In the late session it worked: SPY sent 37 quotes in 32 s
      before the removal and none in the 13 s after it (one run, 2026-11-23).
    - Whether the server states its field lists before the first subscription of a channel.
      The session does not depend on it: it needs the list only before the first data.
  - The stall rule (BRK-03) asks the exchange calendar in the backend (WP-0.7). The tools, which
    run without one, keep the stand-in: weekdays 09:30 to 16:00 New York, without holidays.
  - The fake stream:
    - moves only in the regular session; the live intraday feed runs around the clock on
      weekdays;
    - prices options on a flat 4% rate; since WP-1.1 with the quarterly dividends of SPY and
      AAPL, on the escrowed forward. The rate is a constant of the fake and equals the default
      of `[rates] flat_rate`; a configuration with another flat rate makes the app's model
      forward differ from the fake's;
    - states its Greeks in assumed units: theta per day, vega and rho per percentage point
      (WP-1.9 compares the live units);
    - serves candles in minutes, hours and days only, and needs about a second for the
      first 8,000 daily bars of a symbol;
    - keeps its smile at a quarter of the at-the-money variance or more, so that a 0DTE
      option has a price until it expires (fixed 2026-11-23; before, the fake failed after
      the close of an expiration day).
  - The replay broker does not loop at the end of a recording, and a pair subscribed late
    gets its last recorded event, not a candle history. It has no hard cap. Add any of
    these when a package needs it.
  - A recording is replayed at the interface level, so neither the DXLink decoding nor the
    conversion into records is in a replayed run. The reader's throughput is measured live
    at WP-0.9.
  - `backports.zstd` 1.8.0 is in the lock. The licence check and `make audit` passed with
    it (2026-11-23). It goes with the move to Python 3.14.
  - GEN-02 and SEC-05: the canary test covers the stream token and the recording
    (`tests/broker/test_canary.py`, `test_replay.py`). GEN-09 was reviewed for the stream:
    no dxFeed name crosses the interface, and a test reads a recording for it.
  - `tools/stream_check.py` talks to the session without the feed and reaches into it to
    close its own socket. That is the only way to force a drop from outside, and it stays
    inside the tool. The rule test names the tool as an exception.
  - An untracked `package-lock.json` lies in the repository root. It is not from a package
    of this plan. The owner decides whether it goes.
- From WP-0.5 (2026-11-24):
  - The proposals of the package were confirmed by the owner on 2026-11-24 (requirements,
    section 3, "The market package"). The settlement instant changes the product definition
    11.1. Nothing uses it before WP-1.1.
  - **To be seen live, a few requests (WP-0.9, or earlier if the owner wants):**
    - One future option read alone was refused in the run of 2026-11-23 and parses since the
      second run of 2026-11-24 (note B): `settlement-type` is `Future`, and AM or PM comes from
      `future-option-product.is-am-settled`. Seen with false only; an AM-settled quarterly was
      not read alone. Nothing uses the call yet: the chain has its own AM and PM.
    - Whether all contracts of one equity root have one exercise style (assumed by
      `Instruments.exercise`).
    - Dollars per point and strike factor of products other than /ES.
  - The items for WP-0.6 are done: `SessionTimes` on the calendar, its end (the end of the seventh
    year ahead), and configured closures. Holidays far ahead are rules, not announcements.
  - The items for WP-0.7 are done. The row carries no mark for a value that is not live: the
    `status` says from when on values are (decided 2026-11-27, requirements section 3).
  - **Done at WP-1.1:** the synthetic market priced SPY options to 16:15, the broker's
    `expires-at`, and the settlement rule says 16:00. The fake now prices to the settlement
    instant and quotes until `expires-at`, as the live feed does.
  - **Before the assignment flag (PRB-06):** correct the exercise style of /ES options per root.
    The broker states American for all of them, in the chain and in the document of one weekly
    (E2C). CME and CFTC documents have the weeklies and the end-of-month options as European
    and the quarterlies as American (note B; search excerpts, the current rulebook was not
    read). A further broker call cannot settle it.
  - **For WP-0.9:** watch `MarketStatus.lost`. After a loss no value counts as live until its
    next event, and only a reconnect subscribes again. If losses are seen, the feed subscribes
    again after one (decided 2026-11-24).
  - **For WP-1.2:**
    - No IV after the settlement instant. `tau_cal` stops at one minute, so a quote after the
      close of an expiring option would give a meaningless one.
    - The chain view says which expirations are left out (`OptionChain.left_out`).
    - Of 2.9 million real quotes 29.7% changed sizes only. IV need not be computed for those.
    - The first event after a subscription is the broker's current value, which can be hours
      old, with a fresh receipt time. The age of a value (MKT-06) is not the age of its
      receipt.
    - A price with a size of NaN occurs (10,371 bids and 30,269 asks of 2.9 million). What it
      means was not looked at. The conversion keeps the price.
  - A value that arrives for a pair already released lives until the next sweep (5 s at most).
  - The reading of chains (12,478 and 33,358 contracts live) runs on the event loop and was
    not timed. Judge it at WP-0.9 against the 50 ms of PRF-05.
  - The fake's futures-option ticks have two steps and the live /ES chain four. Left as it is.
- From WP-0.6 (2026-11-25):
  - The proposals of the package were confirmed by the owner on 2026-11-25 (requirements, section
    3, "The storage and reference data package", and the wording of STO-07 in 4.9).
  - The items for WP-0.7 are done. Left: a backend that runs for a year has a calendar that ends a
    year sooner. Seven years are ahead at its start, so a restart now and then is enough.
  - **For WP-0.9:**
    - The feed on 2026-11-27, an early close: whether late ends at 17:00, and the futures at 13:15.
      The 15-minute candles reach back 90 days, so it can be read until February.
    - The feed from 2026-12-06 on: whether the hour from 20:00 to 21:00 keeps its bars, and what a
      holiday evening looks like. The next holidays are 2026-12-25 and 2027-01-01.
    - The start of the calendar and the memory of pandas, on an idle machine.
  - **For R2:** the sessions of CND-02 and the future times of CND-10 are `sessions(day, class)`.
    A 4-hour bar spans two sessions. The futures' holiday hours are not verified, and whether the
    broker counts a holiday's shortened futures session to that day or to the next was not looked
    at.
  - **Versions:** pandas is held below 3.1 until `exchange-calendars` has a release for it.
  - A national day of mourning closes the stock market and shortens the futures day. The calendar
    closes both.
  - **FRED does not answer everything.** The application's client was answered every time (seven
    requests), and `curl` with another start date was not (two requests; note B). If the refresh
    fails in use, look there first. The status has the last error.
  - `exchange-calendars` holds the holidays as code. Its version is in `CalendarStatus`.
- From WP-0.7 (2026-11-25):
  - **Reviewed with the owner** (requirements, section 3, "The API package"). On 2026-11-26: the
    password, the wrong passwords, cffi, `quotes` and the state file as proposed; three changed.
    A session ends 48 hours after its last use, and the time can be raised. Every copy of the state
    file is kept, in a folder per year. The nickname refuses five digits in a row. On 2026-11-27 the
    rest as proposed, migration 0002 among them. A migration file that is in a state file is never
    changed; a correction is a new file.
  - Done at WP-0.8: a page that is open and not touched is logged out after 48 hours. The connection
    module takes `Bye` with `SESSION_ENDED` to the login screen, which says why.
  - **SEC-06 on Linux:** the backend was not run there. A unit file for a system service was not
    written, because it could not be tried. Do both when the target machine is there, or at WP-0.9.
  - **Not verified live:** nothing of this package ran against the real broker. The tests and the
    hand run are on the fake broker and on replays of it. WP-0.9 runs the backend for a day.
  - **For WP-0.8, the connection module** (each item done at WP-0.8, in
    `frontend/src/lib/connection.ts`, `frontend/vite.config.ts` and their tests):
    - The subprotocol is `s3t.v1.protobuf`; `s3t.v1.json` for reading along. A page that speaks an
      unknown one is refused, and reloads. A browser is told no status for a refused WebSocket: ask
      `GET /api/session` (401) whether a login is needed.
    - The numbers of the subscriptions rise and are not used again on a connection. A changed list:
      subscribe under a new number first, then end the old one. Ignore messages of an unknown number.
    - A heartbeat comes every 5 s. A browser is not told when its network has gone, so silence is the
      sign; 15 s would be three missed ones.
    - `Bye` says why the backend ends a connection; the close code 1012 means it stops or restarts.
    - The live rule (UI-05) needs `status` beside every other topic. Without a connection nothing is
      live, whatever the last `status` said.
    - A `Refused` ends the subscription. With `UNAVAILABLE` it is the tier rule: show the reason.
    - The content policy allows no inline script. Inline styles are allowed.
    - `npm run dev` on another port is another origin. Its proxy has to set the `Origin` of the
      backend.
    - The suite's backend is `backend/tools/e2e_backend.py`: the fake broker on a clock that starts in
      a regular session, so its quotes move every second. The hold after wrong passwords is for all
      browsers of the suite: try them in one project only, and fewer than five.
  - **For WP-0.9:**
    - The resident memory was 200 MB after a minute on the fake broker. One look on a loaded machine,
      not a measurement; it is the place to start for PRF-09.
    - A page that stops taking data (a suspended laptop). The backend gives it up after 30 s and
      releases what it asked for; the kernel keeps its socket until TCP gives up. Seen in tests only.
    - Reconnects with browsers open; the copy of the state file on a running day.
  - **For WP-1.3, before tickets are stored:** the state file is the same one whichever broker is
    chosen. Tickets of the synthetic market would lie among the real ones. A state file per source, or
    a mark on what is stored. **Decided 2026-11-28 (owner): a mark on what is stored.** Each later
    table of this kind (drawings, alerts) needs the same column.
  - **For WP-1.8:**
    - Futures in `quotes`: the broker interface needs a call that says what a symbol is.
    - One request per symbol at 2 a second: a list of 100 symbols that were not read before takes
      about 50 s (computed, not measured). The broker has a call for several symbols (not on the
      allow-list, not looked at).
    - A row that is scrolled out of a list and back is empty until its first event (SUB-04).
  - **For R3:** `Features` reports tier T2 as absent until the recorder is there.
  - **For R4:** MCP is to be outside `/api/`, with its own token. `Site` sends everything outside to the
    frontend's files today.
  - **For the phone step:** the `Secure` mark of the cookie, `https` origins, and the host name of the
    proxy in `ServerConfig.origins`.
  - **Not built:** a limit on the number of connections or of requests beyond the login; a list of the
    open sessions (a new password ends them all); a way to set the password in the app.
  - The rule test of GEN-05 looks for scipy, `statistics` and the names of the error and normal
    functions. A second implementation by hand would pass it; it is a guard and not a proof.
  - FastAPI no longer lists the routes of included routers in `app.routes`
    (`fastapi.routing.iter_route_contexts` does). `starlette.testclient` is deprecated with httpx, so
    the tests reach the application over `httpx.ASGITransport` and a WebSocket client of their own
    (`tests/api/conftest.py`).
  - A WebSocket that is refused gets 403 for every reason. A denial with a response of its own makes
    uvicorn 0.54 log an error each time.
  - `json_format` takes an empty JSON list for an empty message. It is ignored, as every message
    without a known body is.
- From WP-0.8 (2026-11-27):
  - **Reviewed with the owner on 2026-11-27** (requirements, section 3, "The frontend shell"):
    every proposal decided. Changed: a compact status bar, a stale row greyed as a whole, times by
    zone with the choice of the user (UI-12, new), JetBrains Mono, and the accessibility checks now.
  - **The exchange zone of an instrument** (UI-12) is the zone of its calendar: New York for stocks,
    ETFs, indexes and their options, Chicago for futures (decided 2026-11-27). The topic `quotes`
    has New York symbols only, so nothing shows a difference yet. **For WP-1.8** (futures in
    `quotes`) and R2: the backend publishes the zone of an instrument; the app does not guess it
    from the symbol.
  - **OFL-1.1 before publication:** the licence asks that every copy of the font carries its
    copyright notice and the licence. Whether the font file's own metadata is enough was not
    checked; else ship the licence text beside it.
  - **Not verified live:** the app never ran against the live broker. The mark of GEN-11 is absent
    on the live broker by a unit test only. WP-0.9 runs the backend for a day: look at the status
    bar and the status screen then, in regular hours.
  - **Seen in a browser only on the fake broker, and some not at all.** Tested without a browser
    (unit tests on fake timers): a stall in the status bar, a hold after a 429, a refused grant, the
    reload when the backend speaks another version, a silent connection, a topic refused with
    `UNAVAILABLE` (GEN-04; the fake has every tier). The replay broker's mark was not seen.
  - **The look** was seen in Chromium at 1440 by 900: the light theme once, and after the review the
    dark theme, connected and during a restart of the backend. Firefox, WebKit and windows below
    1024 by 600 were not looked at. The compact status bar fits one line at 1440 px; at smaller
    widths it was not seen.
  - **Accessibility checks** (plan 3.5) run in the browser suite since the review: every new screen
    or state adds itself to `frontend/e2e/a11y.spec.ts`. A panel that scrolls is a stop of the Tab
    key while it overflows; the chain grid of WP-1.5 needs its own answer for the keyboard.
  - **For WP-1.8:** the symbols of the status screen's quote list are kept in the browser (local
    storage). Watchlists replace them. A row received before a reconnect stays stale until its next
    event, by the live rule; a symbol that rarely trades says "stale" for a long time.
  - The status screen shows two clocks: the browser's and the backend's wall clock (the connection,
    the start) and the time of the data (everything of the market). On the fake broker they are days
    apart; both are written in the zone the user chose (UI-12).
  - **The browser suite** runs one backend per engine (ports 4178, 4180, 4182, each with its control
    on the next port) and one test at a time per engine. A restart of the e2e backend starts the
    fake market's clock again at `fake_start`.
  - `serve()` has a stop event (`s3t.api.server`) and the fake stream the scenario `fixed_quotes`,
    both for the browser suite. The test control is in the tool, not in the application.
  - The information box is a native popover. It needs about Chromium 114, Firefox 125 and Safari 17
    or later (from memory, not looked up); the three engines of the suite have it.
- From WP-0.9 (2026-11-27, part 1). What happened to the items above that were marked "for WP-0.9":
  - **Done:**
    - The batch of 50 symbols per metrics call (from WP-0.3).
    - The session in regular hours, and removal on a ticking symbol in regular hours (from WP-0.4).
    - The manager against the live server: the first fill, and the refill after two forced drops,
      with 2,008 pairs (from WP-0.4).
    - Whether the server states its field lists before the first subscription of a channel: it does
      not (from WP-0.4).
    - The queue of 2,000 batches against real rates: far from full on a thin day. Monday judges it
      on a normal one (from WP-0.4).
    - The AM-settled /ES quarterly read alone; one exercise style per equity root; the dollars per
      point and strike factors of /NQ, /CL and /GC (from WP-0.5).
    - The parse of the chains against the 50 ms of PRF-05: 15 ms at most for SPX (from WP-0.5).
    - The calendar's start and memory: 1.1 s and 67 MB (from WP-0.6).
    - A daily copy of the state file in a running backend (from WP-0.7).
  - **Not measured, by decision of 2026-11-27:**
    - how the cap counts, per session or per account;
    - the server's answer beyond the cap, beyond the change limit, and to a sixth session;
    - the real REST limits.
    The client's defaults stay (requirements, section 3, "The live measurements").
  - **Part 2, done 2026-12-01:**
    - PRF-09: 25 hours, met (above, WP-0.9).
    - The stall rule on real silence: no stall came in 25 hours. In the regular session the data
      never paused for 60 s, and outside it the rule does not apply. Not seen live, still.
    - `MarketStatus.lost` over 25 hours: 0. Since nothing was lost, the feed's resubscribing after a
      loss (decided 2026-11-24) did not arise.
    - Rates on a normal day: about 500 events a second at the median for 2,211 pairs, per pair the
      same as the half day.
    - The early close of 2026-11-27 and Thanksgiving, from the candles: as the calendar says.
    - **Not done, carried to WP-1.9** (decided 2026-12-02, owner): the look at the status bar and
      the status screen on the live broker, with a browser open during a forced drop, and the
      GEN-11 mark absent there (from WP-0.7 and WP-0.8). Nobody looked at the app during the run.
      WP-1.9 lists what to test and what to pay attention to.
  - **From part 2, carried:**
    - **Renew the quote token before it ends the session:** proposed 2026-12-01, not decided
      (requirements, section 3). Until then the session is lost once a day, at the hour the
      backend started, and comes back in about 2 s.
    - **The server ends sessions by itself:** a close without a close frame after the futures'
      daily break, and a "Service Restart", on one day. Handled by the reconnect. Whether that is
      usual is to be seen with longer use.
    - The week of normal use after the run (decided 2026-11-27) is still to come.
  - **Carried, with their dates:**
    - The broker's feed from 2026-12-06 on: whether the hour from 20:00 to 21:00 keeps its bars,
      and a holiday evening (2026-12-25, 2027-01-01). For R2, or a check after the first of them
      (from WP-0.6).
    - SEC-06 on Linux and its unit file, when the target machine is there (from WP-0.7).
    - A page that stops taking data, a suspended laptop: seen in tests only (from WP-0.7).
  - **The rate error of the stream is a guess.**
    - The session treats an error as a rate error when its text holds "rate" (`dxlink.py`). Neither
      dxFeed's protocol nor Tastytrade's documents name a text or a code for an excess. The
      broker says only that an excess "fails rather than throttles".
    - Decided 2026-11-27 (owner): leave it. If an `ERROR` with `BAD_ACTION` or `UNKNOWN` is ever
      seen right after a chunk of changes, treat it as a rate error too. The manager stays at 8,000
      changes a minute, below the published 10,000.
  - **The refill after a drop** takes the manager's pace: 2,008 pairs in 14 s. The budget of
    10,000 would take about 67 s at 150 a second (computed). If that is too slow for a view, the
    pace can rise towards the published 10,000 a minute; the recorder class goes first anyway.
  - **The app does not show the process's memory against its bound.** The health route has it.
    Showing it in the status screen needs a field in the wire's status message: with R1's status
    work, or WP-1.9.
  - **The owner's state file was created by the rehearsal** of 2026-11-27, without a password. Set
    one with `tools/set_password.py`, also while the backend runs.
  - **Instruments that trade around the clock** (crypto, 24/7) or nearly so (forex, 24/5) are not
    in the product definition. Whether the broker serves them through this API was not checked.
    If they come:
    - the calendar needs a class without closed hours, or with only the weekend closed;
    - the stall rule needs "open" per class of what is subscribed (today it asks the stock market's
      regular session only, `ExchangeCalendar.market_open`);
    - nothing may assume a quiet night. Nothing does now: the daily copy works while the backend
      runs, the rates refresh every 12 hours, and the calendar reaches seven years ahead.
  - **A whole week** of the backend is observed in normal use after the day run, not measured
    (decided 2026-11-27).
  - The IV stand-in fails for 35% of the contracts, because it prices on the spot without
    dividends. That says nothing of R1. WP-1.2 measures its own flush against PRF-03.
  - On an early close the options of SPY and SPXW are quoted until 13:15 New York, the close plus
    15 minutes. The settlement rule settles them at 13:00, the close, as decided on 2026-11-24.
    WP-1.2 stops their IV at the settlement instant.
  - `tools/timings.py reader` replays at multiples of the pace. Above about 300 times the replay
    itself cannot keep up, so the capacity found (about 49,000 events a second) is a lower bound.

- From WP-1.1 (2026-11-27, part 1):
  - **The proposals** of part 1 and of part 2 were decided by the owner on 2026-11-27, every
    one as proposed (requirements, section 3, "The surface package"). REF-02 and the rows
    "Dividends", "Greeks" and "Surface" of the product definition 11.1 were reworded with them.
  - **Event days between expirations.** Total variance is spread evenly over the days between
    two expirations. An earnings day holds more of it, so a date just before earnings gets too
    much variance and one just after too little. It is the improvement worth making to the
    interpolation in time (agreed 2026-11-27); the earnings date comes with WP-1.2.
  - **Part 2 was open** when part 1 closed: the pool, the fit service and PRF-05. It is built
    since 2026-11-28 (the items "From WP-1.1, part 2" below).
  - **Not verified live, and not on real quotes.** The fit ran on quotes made from known
    smiles only. Whether it is stable on thin real expirations (section 7) is not answered.
    Ways to answer it without a live call: the streamer dumps of SPXW 0DTE quotes, fed to
    `fit_surface` by a one-off script; or a recording that holds the wings.
  - **A live look at a surface** needs about 2,300 subscriptions for SPY (computed), which is
    more than "a few at a time". It is a stated check for the owner to allow, in part 2 or at
    WP-1.9.
  - **The dividend frequency is configuration,** four a year unless a symbol is named. A
    monthly payer that is not named gets a wrong schedule; its parity forward is still right,
    and the flag for an implied dividend off the schedule shows it. The Profile event of the
    stream has an amount, a day and a frequency that the conversion drops; whether the live
    feed fills them needs one Profile subscription to see.
  - **An ex-date that is projected is an estimate.** Whether `dividend-ex-date` moves to a
    declared date before it arrives was not seen. SPY's next one should be 2026-12-18: read the
    metrics once in the weeks before it.
  - **The values that note B lists as SPY's units** (addendum "WP-0.3") may be SPX's: the check
    took the first document for SPY's, and the broker's order is its own. WP-1.2 reads them
    again when it types them.
  - **PRF-03 against PRF-05** (for WP-1.2). PRF-03 allows a flush of 100 ms and the flush runs
    on the event loop; PRF-05 allows the loop no block above 50 ms. One of the two has to give,
    or the flush leaves the loop.
  - **For WP-1.2:**
    - The forward of a fit belongs to the spot of that moment. Between fits, scale it by the
      spot: the ratio F / S moves little in 30 s.
    - `Slice.atm_iv` is there for a slice without a smile too (the quote nearest the money),
      for the expected move.
    - The spot Greeks of P9: `carry.proportional_greeks` for an index, `escrowed_greeks` with
      `carry.implied_pv` for a stock or an ETF on a parity forward. The rate derivative of an
      implied PV is not defined; rho then takes the schedule's or zero.
  - **For WP-1.4:**
    - `Surface.marginal_at(tau, forward)` needs the forward at the date: the model forward to
      it times `Surface.basis_at(tau)`.
    - A probability outside `k_min` to `k_max` of a slice is an extrapolation of the smile.
      Mark it, or do not show it (PRB-13).
    - A `Marginal` names its model: `svi`, `ssvi`, or both for a date between two slices.
    - Probabilities are clipped to 0 and 1. A slice whose butterfly check fails can have a
      negative density; its flag says so, the clip does not.
    - *All four carried to WP-1.4, part 2 (2026-11-29):* they are of the market-implied model.
      Part 1 reads nothing of the surface.
      **Done 2026-12-01 (part 2):** a date's forward is the model forward times the basis
      (`ChainView.dated`); a level outside the fitted strikes is marked `estimated` with the
      share of probability that lies there; a number names the smile it rests on; a failed
      butterfly check and a piece of probability below zero mark a number `unreliable`.
  - **Not built, by the decision of 2026-11-27:** the wing freeze with quality gates and the
    smoothing of the parameters in time (`bt_dataset`).
  - **Not handled:** the early-exercise premium of American puts in the parity forward of a
    long stock or ETF expiration. With the American pricer.
  - **The SVI fit warns** through the ported IV solver's logger for quotes it cannot invert.
    In a worker process without a handler these go to the terminal: part 2 gives the workers
    a null handler. **Done at part 2**, with a test.
  - **The pytest markers `reference` and `captures`** of sections 3.1 and 3.2 do not exist.
    Tests on real documents are still one-off runs: the metrics parser read the 133 captured
    documents and the recording of 2026-11-27 that way.
    **Done 2026-11-29 (WP-1.4, part 1):** both markers are registered, the tests of the replica
    carry them, and a run ends with the count of tests skipped for missing local data.
  - `tests/pricing` takes about 80 s of the suite's 140 s (seen, not measured on an idle
    machine). Most of it was there before this package.

- From WP-1.1 (2026-11-28, part 2):
  - **The fourteen proposals of part 2 were decided by the owner on 2026-11-28, every one as
    proposed** (requirements, section 3, "The surface package", part 2, the second list): the
    steps in which a set is chosen, the rules that keep it stable, the order of the demand, the
    spot, the filling, the fit on demand, futures products, the last release, how a view reads,
    failures, the worker's signals and its parent, what is left out of a set, the key of a
    slice, the fit's settings.
  - **Nothing takes a watch yet.** The service and the pool are in the composition and idle: no
    process, no consumer, no taker, no task (tests on the composition and on the real process).
    So the day run of WP-0.9 is not changed by part 2 either, and `make e2e` does not reach the
    service. The `chain` topic of WP-1.2 is the first to take a watch.
  - **PRF-05 is measured** (2026-11-28, `docs/measurements.md`): on the synthetic market, whose
    chains are smaller and whose smiles are cleaner than the live ones. WP-1.9 measures it again
    with the R1 figures, on a recording or live.
  - **An adjusted option root is left out of a set and counted** in the health record
    (`left_out`). No real one was seen: the 134 captured chain documents hold standard roots
    only. The chain view of WP-1.2 has to say that such a root has no surface IV.
  - **Not verified live.** The service ran on the synthetic market only. A live look at a
    surface needs about 2,300 subscriptions for SPY (computed) and is the owner's to allow.
  - **The fit on real quotes: a one-off on the streamer dumps** (2026-11-28;
    `docs/measurements.md`). The 0DTE slice of SPXW, at every minute of 2026-11-17 and
    2026-11-20: 780 of 780 fits kept their own SVI on every quoted strike, and all but the first
    minute of each day on the strikes the service would subscribe. That answers the risk for an
    expiration that is short in time and well quoted. It does not answer it for an expiration
    with few quotes, far-dated or of a small stock: the dumps hold none.
  - **On real quotes the SVI solver stops at its limit of 200 evaluations** in 88% of its calls
    (687 of 779, counted on one day), so a real slice takes about 85 ms, whatever its strikes:
    5 times a synthetic one. The slice is `ok`, because the solution passes the arbitrage
    check. How close it lies to the quotes was not looked at: the one-off kept counts and
    timings only. The limit and the tolerances are `volcalc`'s. Worth a look before WP-1.4
    builds probabilities on the smile: the RMSE of real slices, and whether a looser tolerance
    or a better start ends the fit sooner.
  - **A whole real surface was not timed.** At 85 ms a slice, a surface with 45 slices of
    their own SVI would take about 4 s a fit (computed; the count is assumed for SPX, not taken
    from a live chain). It runs in a worker, so PRF-05 holds; while a set fills, the fits come
    one after the other and not every 2 s.
  - **How many subscription changes a set makes over a day is not known.** The rules that keep
    a set stable are built on reasoning, not on a measurement: the synthetic market moves
    little in a test. A day of a live or a recorded market answers it, against the change
    budget of 8,000 a minute (SUB-02).
  - **A futures product is not fitted.** The service reads the chain of a stock, an ETF or an
    index. For `/ES` it needs the futures chain and the price of each future as the given
    forward of its expirations (`SliceInput.forward`), which the pricing side has since part 1.
  - **An index without a last trade has no spot,** and then nothing is chosen for it. Not seen.
    If it shows live, the Summary event's previous close is the stand-in.
  - **A worker of a tool imports the tool** (`spawn` runs the parent's main module again, unless
    it is the `__main__` of a package). It matters for no tool today, because none takes a
    watch but the timing tool.
  - **The workers' memory is outside PRF-09,** whose bound is on the backend's own process.
  - **A fit has no time limit.** A worker that hangs would hold one of the two workers until the
    backend is restarted. The fits are bounded by their iteration limits, so it should not
    arise; if it does, the pool can end its processes and start anew.
  - **The health record has `pool` and `surface`.** The generated types of the frontend changed
    with it. The app shows neither.
  - **The end of the backend with a fit under way** waits for that fit. Tested with the pool
    alone, not with the real process, which has no watch.
  - **The re-reading of the documents on a new day** is tested by setting the day back, not by
    letting a day pass.
  - **For WP-1.2:**
    - Take the watch when the view opens and release it in the view's `finally`, as the quotes
      view does with its demand. The grace period for a closed view is to hold the watch for
      that long.
    - The pairs of the chain view and of the surface overlap, and a pair counts once in the
      budget. How much the two cost together is not measured.
    - A first fit comes a few seconds after the watch, on the cores alone: every slice has its
      forward, and the slices are `sparse` or `none` until the wings are there. The status
      says `filling` until then.
    - `SurfaceFit.expirations` maps the key of a slice to its root, date and settlement
      instant. `SurfaceFit.spot` is the spot the forwards belong to.
  - The backend's suite took 117 s on a quiet machine (seen 2026-11-28, load average 2; not a
    measurement) and about 165 s under load; the tests of the service are about a third of it.
    The slowest is the one with three underlyings at once.
  - **The browser suite fails now and then on a quiet machine, and did so before this part.**
    The tests that restart the backend and wait for the stale rows (`live.spec.ts`, "the loss of
    the connection"; `a11y.spec.ts`, "while the connection is lost") sometimes never see them:
    the row is empty and then live again, within the 10 s of the wait. Seen 2026-11-28, load
    average 2 to 4: with part 2, 2 of 5 full runs failed (Chromium); on the commit of part 1,
    1 of 5 (Chromium and WebKit, the other test). The first test alone passed 24 of 24, and
    under load on 2026-11-27 and 2026-11-28 the suite passed. The numbers are too few to say
    that part 2 changed the rate. The cause is not found. A guess, not checked: the app's first
    attempt to reconnect reaches the old server while it shuts down, and the app drops its rows
    for a snapshot that never comes. It belongs to WP-0.8's code; look at it before WP-1.5
    adds tests of the same kind.

- From WP-1.2 (2026-11-28):
  - **The proposals of the package were decided by the owner on 2026-11-28, every one as
    proposed** (requirements, section 3, "The chain package", items 1 to 16): among them the
    expected move as Tastytrade's straddle blend 0.6 / 0.3 / 0.1, centred on the forward (item 11),
    the defaults of `[chain]`, and the chain before the surface in the budget (item 6). The stale
    age of 120 s stays a value to judge in use.
  - **What this package did with the items addressed to it:**
    - Done: the quoting tick per contract and the two service rules of WP-0.2 (no Greeks without
      an IV; the broker's as the fallback, marked); index Greeks by F/S; no IV from the settlement
      instant on; the expirations that are left out are notes; a change of sizes alone is not
      computed; the forward of a fit scaled by the spot; the watch taken by the view and held for
      the grace period; the adjusted root says it has no surface IV; the earnings date is in the
      metrics record; PRF-03 measured against PRF-05.
    - Stated, not worked around: the age of a quote without a quote time runs from its receipt, so
      the first event after a subscription, which can be hours old, is not marked stale.
    - Not looked at: what a price with a size of NaN means (WP-0.5). The chain shows the price.
    - The early close: the settlement rule gives 13:00, so the chain stops the IV there; tested at
      a normal close only.
    - Still open: an earnings day in the interpolation in time (WP-1.1); the units of the IV index
      and its rank (note B; not typed); how much the pairs of the chain and of the surface cost
      together over a day.
  - **Not verified live.** Everything ran on the synthetic market and on the replay of one local
    recording (`rh-20261127`, 160 options). Not seen: the broker's Greeks units against own ones
    (WP-1.9), a real index without a trade, real quote ages, the stale age on a real quiet strike,
    a short budget on a real day.
  - **The fake's theta holds the forward fixed,** its delta and gamma the spot. The application's
    theta differs from it by r S delta / 365. Leave the fake as it is, or give it spot theta; the
    tests compare with the carry taken out.
  - **The synthetic market's own tick** takes 77 to 175 ms of the event loop each second with
    about 12,000 pairs (seen under load). It is the fake's work; a timer's lag on the synthetic
    market is mostly that. A test or a timing that needs a quiet loop stops the market, as WP-1.1's
    did.
  - **Per contract, real quotes cost what synthetic ones cost** (6.3 against 5.9 ms for 1,000;
    `docs/measurements.md`); a flush has a fixed cost of about 4 ms beside it. If a flush ever
    comes near PRF-05's 50 ms (with several thousand contracts held), the call can be split.
  - **For WP-1.5 (the grid):**
    - Read the Arrow route for the whole expiration (all strikes, `apache-arrow` in the frontend:
      a dependency to add and check under QA-07), then subscribe the visible window.
    - A window around the money is placed when the view opens and does not follow the money; the
      grid subscribes a new range as it scrolls.
    - Show the source of the Greeks (own, broker), the stale mark (UI-05's rule is the
      connection's; MKT-06's is per side), and the notes, two of whose kinds are new.
    - Each view of 600 rows sends nearly every row every flush, because the spot moves every row's
      values; the part and its encoding are timed in `docs/measurements.md`.
  - **For WP-1.6:** the earnings and ex-dividend dates per expiration are on the wire (WB-08).
  - **The bulk route without a view** reads the underlying's documents (three requests a new
    underlying a day) and takes no watch, so an index has no forward and no own IV there until a
    view holds it.
  - **A futures product has no chain view,** as it has no surface: its chain and the price of each
    future are not wired.
  - **Open interest and volume** come from the view's own Summary and Trade subscriptions while it
    is open, not from a standing one; SUB-06's daily sweep replaces them in R3.
  - **The replay answers a metrics read from every recorded read that holds the symbol** (it gave
    `NotFound` before, and the surface could not run on a recording). A recording of format 3 made
    before WP-1.2 has no earnings and no IV per expiration in its records; one of format 2 is
    parsed at the read and has them.
  - **pyarrow** (26.0.1, 135 MB installed) is a runtime dependency; `make licences` and `make audit`
    passed with it (2026-11-28). It has no type information: `s3t.arrow` is the only module that
    imports it.
  - **The health record has `chain`;** the app shows nothing of it.
  - The backend's suite took 215 s under load (load average about 20; seen, not measured), the
    chain's tests about 60 s of it.

- From WP-1.3 (2026-11-28):
  - **Every proposal of the package was decided by the owner on 2026-11-28** (requirements,
    section 3, "The ticket package", items 1 to 22, and the two items of the plan before them: a
    working ticket with saved copies, and a mark of the data's source on every stored ticket). As
    proposed: one basis per ticket (item 2, WB-15), prices per unit (item 3), a signed limit
    (item 4), the bound of 120,000 values on a grid (item 11), the topic `selection` (item 19),
    and the rest. **Changed: item 14.** The strategy names are a module of their own,
    `s3t.analysis.strategy`, with a list of rules that can be extended; an unequal vertical is a
    ratio spread or a ratio backspread; shares cover options 100 a contract, and extra shares do
    not change a name.
  - **The mock-up's logic still has the earlier rules** (`docs/mockups/project/Main.dc.html`): it
    shows twice the price for two units, its limit has no side of its own, it checks no sizes for
    a name, and its Load list is not filtered by symbol. Change it when the ticket panel is built
    (WP-1.6), or before, if the owner wants the mock-up to stay the reference.
  - **Structures without a name yet,** each one a rule to add in `s3t.analysis.strategy`: jade
    lizard, broken-wing butterfly, long and short butterfly apart, long iron condor, call and put
    condor, covered put, risk reversal.
  - **Changed from the plan of this package:**
    - A grid is bounded in size (`[ticket] grid_values`, 120,000 values) and always computed on the
      event loop. The plan had named the process pool for a grid too large for the loop.
    - The margin model's pairing cache and its order rule are ported though nothing calls them:
      the lifecycle tests run through them.
  - **PRF-01 is measured** on an idle machine (`docs/measurements.md`). The bound on a grid's size
    (120,000 values) was set from runs under load and is cautious: idle, 118,400 values took
    12.0 ms at most against PRF-05's 50 ms. Raise it in `[ticket]` if a grid of more than 10 legs
    at 200 by 60 is wanted.
  - **Not verified.** Everything ran on the synthetic market. Not seen: a ticket on the live
    broker or on real quotes; the Reg-T figures against the platform's buying power; payoff values
    against OptionStrat (WP-1.9, WB-11); a leg that takes the surface's IV in a running backend
    (tested with made-up values); an early close; a day's change with a ticket shown.
  - **For WP-1.4 (probabilities):**
    - `s3t.pricing.payoff.payoff` gives the breakevens and the P/L at zero: the profit windows
      follow from them. `Payoff.exact` says whether the line at the first expiry is a model's.
    - The legs' IV and its source are in `Evaluation.legs`; the expiration's smile is in
      `ChainView.pricing(key).smile`.
    - The ticket says that an option can be exercised early (PRC-10). The assignment flag with its
      dollars (PRB-06) is to be added to the evaluation and to `ticket.proto`.
    - POP and the other numbers belong in the `ticket` topic's message, beside the payoff.
    - *2026-11-29 (WP-1.4, part 1):* the last one is done: the message has a list of numbers,
      one entry per number and model. The assignment flag and the use of the breakevens and of
      the smile are carried to part 2. The platform mode needs neither: the replica has its own
      profit windows, from the limit.
  - **For WP-1.6 (ticket panel):**
    - An edit is `PUT /api/tickets/{id}` with the whole body and the revision it was made from. On
      409 take the ticket of the topic and try again. Two legs of one contract are refused: the
      editor adds their quantities, and a quantity of zero removes the leg.
    - The limit goes signed, credit positive: the panel gives a typed number the side of the mid
      at that moment. One-cent steps and the "MKT" control (limit unset) are the panel's.
    - Prices are per unit; `units` and `per` are on the wire. The Greeks of a leg are per share,
      those of the totals for the position.
    - `european_formula` has to be shown where it matters (PRC-10), and the notes of the ticket.
    - A name that is unset means the generated name, which is on the wire.
    - The earnings and ex-dividend dates of an expiration are in the `chain` topic, not in the
      `ticket` topic (WB-08).
    - The working tickets of a symbol are listed by `GET /api/tickets?underlying=`; which of them
      a window opens is the selection.
  - **For WP-1.7 (payoff panel):**
    - The grid's dates are evenly spaced instants from now to the first expiry; the table's date
      columns come by interpolation, or from a second small grid. Values are dollars to the cent.
    - `payoff.at_zero` and the two flags give the edge marks of WB-17. With `exact` false the
      line at the first expiry is a model's and should say so.
    - Today's line at today's price is the mid only for a leg with an own IV; with the broker's or
      the surface's IV it differs a little.
    - A grid of a ticket that has no value yet answers 503 with the reason.
  - **For WP-1.8:** the `selection` topic and `/api/selection`. A selected ticket sets the symbol;
    a symbol alone clears the ticket. The selection is per source of data.
  - **For R4 (MCP):** `TicketService.evaluation(id)` waits up to 5 s for the first values of a
    ticket that no window shows; `create` returns the id that the app can open (MCP-05).
  - **For R5:** held legs come from the account then. The Reg-T estimate here is of the ticket's
    legs alone, not of the account.
  - **Not built, or known gaps:**
    - No ticket on a futures product: it has no chain view. Futures options are margined by SPAN,
      which the model does not cover.
    - A leg whose expiration is no longer open has no values, and the ticket then has no payoff. A
      saved copy keeps its snapshot. Nothing marks a working ticket as expired.
    - Nothing deletes working tickets. They are small; a rule comes when their number matters.
    - Every ticket of a replay carries `replay`, whatever the recording.
    - A breakeven above 3 times the larger of spot and highest strike is not found for a ticket of
      several expirations.
    - The margin model takes 100 shares a unit; an adjusted root is not handled.
    - A dividend counts as paid from the start of its ex-date in the grid (the day count of
      `s3t.pricing.forward`).
    - A stock leg's bid and ask are the underlying's quote; an index has none, so its natural
      price is missing.
    - A shown ticket is evaluated at every part of its chain views, up to twice a second while the
      market moves: 0.6 to 1.0 ms each at the median (measured, `docs/measurements.md`).
    - One test accepts either outcome: a grid of a ticket that nobody shows gets its values within
      the wait, or says what is missing (`test_ticket_service.py`).
  - **The health record has `tickets`;** the app shows nothing of it.
  - The backend's suite has 1,474 tests and took 210 to 243 s under load (load average about 15;
    seen, not measured); the tests of this package about 30 s of it. The browser suite passed once
    in three browsers (51 tests, 2026-11-28); this package changed nothing that it looks at.

- From the review of 2026-11-28 (WP-0.1 to WP-1.3, asked for by the owner). Read by the session
  that planned the work and by three reviewers (broker, subscriptions and market state; the
  frontend; the backend's tests). Each item says how it was established. Nothing was changed in
  the code. The order within a group is the order of weight. **Decided by the owner on
  2026-11-28:** the fixes come before any new package (WP-1.3R, section 4); a leg without a bid
  takes the model's value at the surface IV, marked as estimated with the ticket's totals and
  Greeks; the broker interface becomes neutral now; a first comparison with OptionStrat now, on
  figures that stale quotes do not touch. The rest is a proposal.
  - **`make check` fails on this machine since 2026-11-28** (run, and run again): 1 of 1,501
    backend tests. `tests/pricing/test_payoff.py`, `test_the_figures_bound_the_line`, allows
    1e-6 dollars at a breakeven, and a breakeven is rounded to 9 decimals: with 22 calls the
    slope is 2,200 dollars a point and the P/L there is 1.000004e-6. The product is right; the
    tolerance has to grow with the slope. Hypothesis found it by chance and keeps it in
    `backend/.hypothesis`, so it fails on every run here now. Behind it: the property tests draw
    new examples on every run, and there is no hypothesis profile (several tests keep the default
    deadline of 200 ms, which a loaded machine can miss). The other steps pass: lint, types, 73
    frontend tests, the generated-code check, the licence check.
    **Done 2026-11-28 (WP-1.3R, part 1).** Reproduced: 22 calls, 1.000004e-6. The tolerance
    grows with the slope and the example is pinned. `backend/tests/conftest.py` has two
    profiles: `make check` draws the same examples on every run and does not read the example
    database; `make properties` draws new ones. `make check` passed twice in a row, 1,533
    backend tests each time.
  - **Before the day run of WP-0.9 (2026-11-30):**
    - The stream session's loop ends without a word on an error it does not expect
      (`dxlink.py`, `_run`: it catches the session's own errors and `BrokerError` only). The
      phase then says "connecting" until a restart. One real way in: the REST client wraps
      `httpx.TransportError` only, and a decoding error of the token call is not one. Reproduced
      on the fake by the reviewer; the loop read by the planning session.
      **Done 2026-11-28 (part 1).** Reproduced: the phase stayed `connecting`. The loop takes
      such an error as a lost connection, counts it (`loop_errors`, health record) and logs
      its trace, redacted, when its kind is new. The REST client turns every `httpx` request
      error into a broker error; the fake can garble an answer for it.
    - Any 4xx but 429 on the token call is taken as a refused grant and ends all REST calls
      until a restart (`rest.py`). A passing 403 or 408 would do that to a day run. Read, not
      run. Proposed: final only for the OAuth errors of a bad grant, or after several in a row.
      **Done 2026-11-28 (part 1).** Reproduced on the fake with a 403 and a 408. Final only
      for `invalid_grant`, `invalid_client` and `unauthorized_client` on a 400 or 401. Any
      other 4xx is retried; after five tries the token endpoint is left alone for 30 s, and
      the health record says why (`rest.last_error`). **Not verified:** what Tastytrade
      answers to a revoked grant was never seen; the fake's answer is an assumption.
  - **Before WP-1.4:**
    - The replica needs inputs that are not there: the broker's IV index is not typed in
      `MarketMetrics` (nor in the fake, nor in a recording); the metrics are read once a New York
      day (`s3t.refdata.metrics`) while the platform's IV of an expiration moves through the day
      (`tt/FINDINGS.md`: with the API's IV, same-day tickets miss by up to 6 points); the chain
      gives a leg one IV, the own one where the inversion worked, and the replica values a leg at
      the broker's. How often the broker renews the metrics is not known: read them twice, some
      minutes apart, on a trading day. *Carried: WP-1.4.*
      **Done 2026-11-29 (WP-1.4, part 1).** Reproduced, and found narrower than stated: the fake
      and the two local recordings hold the IV index in their raw documents; only the typed
      record dropped it. `MarketMetrics` has `iv_index` and `iv_updated_at`. The latest record
      follows the broker's renewals by a rule on the stamp of its figures, and an open chain
      view takes the new IV of each expiration and the new index without being built anew. A
      side, a ticket's quote and a leg's mark keep the broker's IV beside the own one. **The
      renewal was answered without a live read** (owner, 2026-11-29): the 173 documents in `tt`
      hold 40 distinct stamps, at minutes 16 to 28 and 46 to 57, 30 minutes or a multiple apart,
      all on weekdays between 11:00 and 16:00 New York. **Not verified:** a renewal seen live;
      that the stamp is also the one of the IV per expiration; whether anything is renewed
      outside the session. The recordings of 2026-11-30 read the metrics every 5 minutes and
      will show the first.
      **Seen live on 2026-11-30,** all three, for SPY and AMD on that day (below, "From
      WP-1.4, part 1", and note B, addendum of 2026-11-30).
    - The replica counts time to 16:00 New York on the wall clock, also on a half day. The
      application's settlement rule (13:00 on an early close, the morning for AM) is not its
      clock. *Carried: WP-1.4.*
      **Done 2026-11-29 (part 1).** The replica's clock comes with the port: 16:00 New York on
      the wall clock for POP, and for the simulation the part of today left to 16:00 with a
      step at each weekday's close. A test gives a ticket an expiration that settles at 13:00
      and sees the horizon of 16:00. **Found:** "the wall clock to 16:00" is POP's clock only;
      the simulation's stands still after 16:00 and at a weekend. **Left open:** from 13:00 to
      16:00 on a half day the application has the expiration as settled and the ticket has no
      values, so the platform mode gives nothing, where the platform still shows a POP; and
      which day the platform counts to for an AM-settled index option was not captured.
    - The replica's simulation is too slow for the event loop: 100,000 paths by weekdays by
      legs. The ticket is evaluated on the loop at every part of its chain views. The slow
      numbers need their own way: the pool, their own cadence, their own time of data.
      *Carried: WP-1.4.*
      **Done 2026-11-29 (part 1).** Reproduced, and measured afterwards through the pool
      (`docs/measurements.md`): 100,000 paths take 50 ms for one leg and 14 days, 454 ms for
      four legs and 45 days, 3.9 s for four legs and 400 days; POP takes 16 to 60
      microseconds. POP is computed at every evaluation on the loop. The simulation runs in
      the process pool for a ticket that a window shows: at once for a new revision, else at
      most every 30 s and only when an input changed, one run at a time. Each number has the
      time of its own data. A test holds a run in the pool and sees the evaluations go on.
    - A fitted slice is `ok` when it is free of arbitrage, whatever its distance to the quotes:
      nothing reads `Slice.rmse`, and the solver's answer is taken when it stopped at its limit
      (88 % of the calls on real quotes, above). One test slice is `ok` with an RMSE of 1.5
      volatility points (the reviewer's probe). A market-implied POP read from such a slice is
      wrong without a mark. Proposed: a bound on the RMSE, in the status of the slice.
      *Carried: WP-1.3R, part 2, item 3; the study on real quotes WP-1.4.*
      **Done 2026-11-29 (part 2).** Reproduced: the frown slice of the pricing tests is `ok` at
      1.47 points. A slice has two marks beside its status, `loose` (RMSE above
      `[surface] max_rmse_volpts`, 1.0 by default, an estimate) and `at_limit`. The status is
      unchanged, so no smile changes. The chain's expiration, the Arrow metadata, the health
      record and a leg's IV source carry them. **Not reproduced:** the 88 %; on the synthetic
      slices of the pricing tests no solver stops at its limit, through the service some do.
      **Carried to WP-1.4:** the bound's value on real quotes, and whether a loose slice should
      take the fallback.
      *Carried to WP-1.4, part 2 (2026-11-29):* both need real quotes of a whole chain. The
      recordings that the owner makes on 2026-11-30 with `tools/surface_record.py` are for it.
      **Done 2026-12-01 (part 2), decided by the owner:** the bound is 2.5 % of the slice's
      at-the-money IV (`[surface] max_rmse_share`), and a loose slice keeps its own smile: the
      fallback lay closer in 0.0 % of SPY's slice fits and 0.9 % of AMD's.
    - A leg without a bid has no mid, and then the whole ticket has no payoff and no margin
      (asserted as intended in `test_ticket.py`). The far wing of a real condor often has no bid.
      The owner's to decide: the ask's half, the model's value at the surface IV, or as it is.
      *Decided 2026-11-28: the model's value. Carried: WP-1.3R, part 2, item 1.*
      **Done 2026-11-29 (part 2).** Such a leg is valued by Black-76 at the smile's IV at its
      strike, inside its quote, with the core's Greeks at that IV; the leg, the ticket, the
      grid and the saved snapshot say `estimated`. On the synthetic market the highest strike
      has no bid by itself: the condor with it has its payoff and margin, and without the fix
      the test waits in vain. The test that the review named asserted the missing payoff for
      another leg, the one with no quote at all; it still holds, because without a smile
      nothing changes.
  - **Before WP-1.5 and WP-1.8, in the foundation they build on:**
    - A value is lost and not asked for again when its pair leaves the grant and comes back
      before the removal was sent: the market state drops it, the manager sees nothing to send
      (`market/state.py`, `_sweep`; `subs/local.py`, `_replan`). Reproduced on the fake: after a
      change of view and back within a second, 100 of 300 quotes and every summary were missing
      two minutes later. Open interest comes once a day, so it stays missing. The chain's grace
      period hides it for closed views; the `quotes` topic has none.
      **Done 2026-11-28 (part 1).** Reproduced with 600 pairs on a closed market: 400 values
      missing after 120 s (100 quotes and the 300 summaries), none after the fix. The market
      state serves the values of granted pairs only, from the moment the grant changes, and
      keeps a value aside while the connection still holds its pair (`Feed.held()`); a pair
      that comes back in that time has its value at once and costs no subscription change. A
      second way in was found and closed with it: a removal that a rate error followed
      counted as not sent, so a pair the server had dropped was taken as held (reproduced: 50
      pairs missing at the fake's server).
    - The app's live rule knows the connection and not the subscription (`lib/live.ts`,
      `stores/quotes.svelte.ts`): rows of a subscription that was refused, or that waits for its
      snapshot after a change, stay on the screen as live. Every later store would copy it.
      Proposed: the state of each subscription in the connection module, and one base for the
      topic stores. *Carried: WP-1.3R, part 3, item 1.*
      **Done 2026-11-29 (part 3).** Reproduced in a browser: the test ends the quotes
      subscription between the page and the backend, and the row stayed `live`. Every
      subscription has a state in the connection module (waiting, current, refused); a value is
      live only while its subscription is current; one base serves the stores of `quotes` and
      `status`. A subscription that failed is asked again after 2 s, doubling to 60 s. A message
      that cannot be read (columns of different lengths, a first message that is no snapshot)
      ends its number and leads to a new subscription; it ended in a line of the console
      (requirements, section 3, "WP-1.3R, part 3", items 2 and 3).
    - `connection.state` is one object, replaced at every heartbeat, so every effect that reads
      the phase runs every 5 s. Today: the status screen asks `/api/health` every 5 s and not
      every 30 s. Every request with the cookie is a use of the session, so **an open status
      screen is never logged out after 48 hours**, against the item "Done at WP-0.8" above.
      Both read in the code by the planning session. *Carried: part 3, items 2 and 3.*
      **Done 2026-11-29 (part 3).** Reproduced in a browser: 3 requests to `/api/health` in 11 s,
      1 after the fix. The time of the data is a signal of its own, and the state of the
      connection is replaced only when it changed. **The 48 hours: the decision of 2026-11-26 is
      changed** (owner, with the plan of the part). A use of a session is a touch of a page by
      the person, which the page reports (`POST /api/session/use`); no request and nothing on the
      WebSocket is a use. **More ways in than the finding named:** the opening of the WebSocket
      and every subscription were uses too, so a page that reconnected by itself stayed logged
      in (reproduced on the backend and in a browser: logged in after 49 hours). Requirements,
      section 3, "WP-1.3R, part 3", items 1 and 4.
    - The REST layer of the app has no common rule: a 401 does not lead to the login screen, no
      call has a time limit, and "You have logged out" is said when the call failed.
      *Carried: part 3, item 4.*
      **Done 2026-11-29 (part 3).** One rule in `lib/api.ts`: 10 s for every call, a 401 leads to
      the login screen, and a logout that failed leaves the page as it is and says so
      (reproduced in a browser: the login screen with "You have logged out." after a request
      that was cut). Item 5 there.
    - The address holds the screen only, no parameter; every window first builds the status
      screen with its subscription; a setting changed in one window reaches the others on reload.
      *Carried: part 3, item 5.*
      **Done 2026-11-29 (part 3).** `#/status?symbols=SPY,SPX`: the address carries the
      parameters of its screen, and the login keeps them (reproduced: the parameter was
      ignored). The time zone chosen in one window shows in the others at once (reproduced: the
      other window kept ET). The address is read before anything is built. **That a window
      built the status screen first could not be seen and still cannot:** there is one screen.
      The rule is tested as a function; the second screen is its first real check. Item 8 there.
    - A page of an older build is noticed only when the name of the wire changes.
      *Carried: part 3, item 6.*
      **Done 2026-11-29 (part 3), not as the brief said.** The health record's version is the
      Python package's (0.0.1) and does not change with a build of the app. A build is named by
      the names of its files; the page compares its own with those of the document that the
      backend serves, each time its connection opens, and reloads once (reproduced: no reload).
      Item 7 there.
    - **The browser suite's failures** (above, "From WP-1.1, part 2"). The recorded guess does
      not hold: the server closes its socket before it ends the connections, and the app never
      drops rows by itself. Most likely (the reviewer, about two in three, not run): the page of
      the test before closes, the grant drops its pair, and a page that subscribes in the 50 ms
      before the next sweep gets the old values and then an empty row. Proposed for the test:
      wait for a fixed quote before the restart. It is the item two above seen from the browser.
      *Carried: part 3, item 8.* Read again in part 1 (not run): the time in which a page gets
      the old value is from the new grant to the next flush, up to 0.5 s, not 50 ms; and for one
      pair the value came back, because its removal goes out at once and the add brings a new
      one. What a test could see was an empty row for a moment. Part 1 took the cause of that
      moment away: a value of a pair that is not granted is not served. `make e2e` ran once
      after it, 51 of 51 passed; one run says little about a fault that came at times.
      **Done 2026-11-29 (part 3).** The two tests that restart the backend first wait for a
      quote that the test set. **Ten full runs, ten passed:** 75 of 75 tests each (25 tests in
      three browsers), no retry (`docs/measurements.md`). **Not reproduced:** the failure was
      not seen again by anybody since part 1 took its likely cause away, so no test could fail
      first here. Ten green runs say that the suite is stable now; they do not say that the
      wait cured anything.
  - **Cheap now, dearer with every screen:** Tastytrade's session is part of the `Broker`
    protocol and of the wire: `quote_token()`, and `RestStatus` with the life of an OAuth token,
    which is a message of the status topic. The fake broker is a subclass of `Tastytrade`.
    *Carried: WP-1.3R, part 2, item 4.*
    **Done 2026-11-29 (part 2), but for the fake.** `quote_token()` left the protocol;
    `status()` gives a neutral state with the broker's own detail as named text; `status.proto`,
    the health record, the status bar and the status screen follow; the recording module
    imports no parser of a broker (requirements, section 3, "WP-1.3R, part 2", item 10). Three
    tests of the repository hold it. **Carried, not done: the fake broker as its own
    implementation.** It is not cheap: about 195 uses of its DXLink and REST knobs in tests and
    tools; a package of its own, M to L (estimated; item 11 there). `ReplayBroker` is a second
    implementation of the protocol already.
  - **Smaller, each read and not run unless said:**
    - The session's count of subscriptions counts sends and not pairs: 10,500 against 10,000
      held after three rate errors (reproduced on the fake). At a full budget it reaches the cap
      and blocks every addition until a reconnect.
      **Done 2026-11-28 (part 1).** Reproduced: 1,500 counted for 300 held. The session keeps
      the keys of the current connection for its count; a pair sent twice counts once.
    - The manager acts on a `rate` notice only; a refused subscription message leaves its pairs
      as sent.
      **Done 2026-11-28 (part 1).** Reproduced on the fake's cap. Such a notice is counted
      (`refused_messages`, health record); what was sent for that event type in the 2 s before
      is not taken as held; nothing is sent until the demand changes or a new session opens;
      the fill is not called complete. **Not verified:** whether the real server sends such an
      error at all; only the rate message was ever seen live.
    - A chain document is kept for the New York day from its first read.
      **Done 2026-11-28 (part 1).** A chain over its age, 1 hour by default, is read again;
      the chain service and the surface service ask again too, because each kept its own copy
      for the day. A document that says the same stays the same record. The limit is an
      estimate: when the broker changes a chain document was not measured.
    - A candle subscription without a start takes the system clock, and a start without a zone
      is taken; fix with the candle module (R2).
      **Done 2026-11-28 (part 1):** a start without a zone is refused, a missing one is the
      session's clock.
    - After a loss, batches still in a reader's queue count as not live.
      **Done 2026-11-28 (part 1):** `Lost.at` is the receipt time of the last batch lost, and
      `live_since` is set to it.
    - The guard on the grant's scope says nothing when the token cannot be read.
      **Done 2026-11-28 (part 1):** one warning for a client; the token is used.
    - Theta and the P/L grid disagree for a stock whose forward implies a dividend that the
      schedule does not hold: the chain's theta holds that value fixed, the grid lets it run out
      in a line (-0.041 against -0.058 a day in a made-up case with a large implied value;
      equal with the dividend on the schedule; run by the planning session).
      *Carried: WP-1.3R, part 2, item 2.*
      **Done 2026-11-29 (part 2).** Reproduced on a case of this session: -0.0365 against
      -0.0152 a day. One rule: such a value runs out in a line to the settlement, and theta
      and charm are its time derivative (requirements, section 3, "WP-1.3R, part 2", item 2).
      Both are -0.0152 now; with the dividend on the schedule nothing changed.
    - A stock leg on an index is accepted. *Carried: part 2, item 2.*
      **Done 2026-11-29 (part 2):** refused with 422 when a ticket is made, changed or loaded;
      503 while the broker cannot say what the underlying is.
  - **The tests above the pricing core prove agreement with a market made from the
    application's own code.** The fake prices with the application's Black-76, clock, calendar
    and dividend functions, at the application's default rate; its index has no yield, so the
    index route and the cash route give the same numbers. No service test holds a fixed number.
    Not asserted with a value that could fail: the ticket's gamma, theta and vega; dividends in
    a ticket's grid; a calendar on a stock; the put side and most columns of the wire's chain
    and ticket messages; the fallback of a failed SVI slice. The pricing core itself is tested
    against independent references. Proposed: a second, plain reference market for a few service
    tests (an index with a yield, a rate that is not the application's, a curve that is not
    flat) with numbers computed outside the application and frozen; and a first comparison with
    OptionStrat on a few structures now, not at WP-1.9.
    *Carried: the missing tests to WP-1.3R, part 2, item 5; the comparison with OptionStrat to
    part 3, item 9. The second reference market is not decided.*
    **Decided 2026-12-04 (owner): a small package of its own, WP-1.4T (section 4).**
    **The comparison with OptionStrat: done 2026-11-29 (part 3).** Eight structures of SPY with
    one expiration and typed entry prices: the maximum profit, the maximum loss and every
    breakeven agree (`docs/acceptance/R1.md`). OptionStrat was read from its builder without a
    login. It is the first number of the payoff that was checked against a tool the
    application's code had no part in. The reading is a tool of the repository
    (`frontend/tools/optionstrat.ts`; decided 2026-11-29, owner), for WP-1.9 to use again; it
    rests on how OptionStrat's page is written today. **Carried to WP-1.9:** the lines before
    expiry, the Greeks, a calendar, an index, the margin estimate.
    **Done 2026-11-29 (part 2), four of the five; none found a fault in the code:**
    - The ticket's gamma, theta and vega: totals worked out by hand from unequal Greeks
      (`test_ticket.py`), and on the synthetic market against the market's own Greeks of a put
      and two calls sold, where nothing cancels (`test_ticket_service.py`).
    - A ticket's grid across an ex-date, through the service: an AAPL call over the ex-date of
      1 December, every value against Black-76 written out in the test on the market's
      dividend and rate, within 2 dollars. The hour of the day at which the dividend leaves is
      not tested (below).
    - A calendar on a stock: frozen numbers from a formula outside the application
      (`test_payoff.py`), and AAPL through the service with the ex-date between the
      expirations.
    - The fallback of a failed slice: at pricing level against the true smile, and through
      the service to the chain's expiration. A slice that fails by its quotes alone could not
      be made (a bad smile ends `ok` and loose), so both tests force the failure where the
      solver's answer is judged. **The old test never ran its fallback:** it accepted `fail` or
      `ok`, and the slice was `ok`.
    - Every column of the chain and ticket messages and of the Arrow table: **done
      2026-11-29.** Two fixtures with a value in every field are what the backend's builders
      make of the service's records, and what the frontend decodes; each side refuses a field
      without a value (requirements, section 3, "WP-1.3R, part 2", item 12). The builders had
      no fault in a column. **Found and fixed:** the Arrow metadata lacked four entries of the
      message, and the Arrow test read one of them with its own default. **Carried to WP-1.5:**
      a frontend test of the Arrow table; nothing in the app reads it yet.
  - **From part 3's item 7, which section 8 did not list (done 2026-11-29):** a WebSocket that
    did not open and a question for the session that was not answered had no time limit: 10 s
    each now. A `Bye` started the wait before a retry anew, so a backend that took the
    connection and ended it at once was asked twice a second; reproduced, three waits of 0.5 s,
    now 0.5, 1 and 2 s. The label of a time's zone was the zone's name today; reproduced:
    "15:00 GMT+2" for a summer instant of Tallinn that is 15:00 GMT+3. The time and the label
    are written together now (requirements, section 3, "WP-1.3R, part 3", items 6 and 9).
  - **Found in WP-1.3R, part 3:**
    - **Fixed with it: an old answer ended a new connection.** The answer to the question for
      the session, when it came after the connection was stopped and started again, sent the
      page to the login screen. Found by a test of the new time limit.
    - **Changed while building:** a report of a touch that failed is made again at a touch
      5 s later or more, where the plan said "at the next touch"; the status screen says
      "Failed, asked again" for a list that failed; the title of a column of times names its
      zone as it is called at the time of the data. **Decided 2026-11-29 (owner): all three as
      built** (requirements, section 3, "WP-1.3R, part 3", items 1, 2 and 9, with what was
      weighed against each).
    - **The stores in runes have no unit test.** Their rules are in plain modules that have
      (`lib/topic.ts`, `lib/connection.ts`, `lib/live.ts`, `lib/api.ts`, `lib/activity.ts`,
      `lib/build.ts`, `lib/route.ts`); the wiring is seen by the browser suite only.
    - **"At most 64 subscriptions" is a refusal of the kind `INVALID`,** which is not asked
      again by itself. A change of topic can meet it for a moment. Not seen; a connection has 2
      subscriptions today.
    - **A build put in place without a restart of the backend** is noticed when the connection
      next opens, not before.
    - **A client that is no page** (curl, the later MCP server) keeps a session for 48 hours
      from its login and cannot extend it but by `POST /api/session/use` with an `Origin` of
      this backend. The MCP server's access is its own package's question.
    - **A touch is reported at most once a minute,** so a session ends 48 hours after the last
      touch less a minute at most.
    - **The aged clock of the browser suite's backend stays** for the rest of that engine's
      run. Every test logs in anew, and no test reads the wall clock of the backend.
    - **Not looked at:** the words of a failed logout beside the button, and the status screen
      with a list that failed. The browser suite asserts the texts.
    - **Not verified on a device:** `touchstart` as a touch. The unit test dispatches the event;
      the browser tests use a key and a click.
  - **Found in WP-1.3R, part 2, and not done:**
    - **A dividend leaves the forward at the hour of the data on its ex-date,** not at the
      start of that day: the grid counts the years to an ex-date from the New York date and
      the dates of the grid from the instant of the data (`analysis/tickets.py`, `_context`).
      At 10:00 the step is at 10:00 on the ex-date. Read, not measured; under a day.
    - **The fallback smile sits beside the own fit on the synthetic market:** 0.37 points at
      the money for one SPY expiration (seen in the test). The synthetic smiles are not of one
      SSVI family. Whether that holds on real quotes is WP-1.4's study.
    - **The Reg-T estimate of a spread with a far wing** is the short leg's own requirement,
      below the width (12,190 against 18,100 dollars on the synthetic market). The ported
      model's rule; not compared with the platform (WP-1.9).
    - **The words of a smile are a text of their own** (`smile_note`), not in the expiration's
      note as the plan of the part said: the note means "no own IV". **Decided 2026-11-29
      (owner): as built,** and so the lower bound of the RMSE setting, 0.01 (requirements,
      section 3, "WP-1.3R, part 2", items 5 and 6).
    - **One view's part of the chain took 54 ms in one of two timing runs,** above the 50 ms of
      PRF-05; 8.6 ms at most in the other (`docs/measurements.md`). Not explained: the tool
      does not say which part it was. WP-1.9 times the path again.
    - **The day run of 2026-11-30 is the first live use of the neutral broker status.** Its tool
      was tried on the synthetic market only.
    - **The status screen's new panel was not looked at:** the browser suite asserts its texts.
  - **Found in WP-1.3R, part 1, and not done:**
    - **A changed demand waits behind the manager's wait for its turn.** The worker looks at
      the demand only after the pacer let the chunk in turn through (`subs/local.py`, `_work`).
      At the cap of changes a minute that wait is up to 60 s, after a rate error 5 s and more.
      Until then the grant is the old one: a reduction is not told, and the market state serves
      by the old grant. Seen while the test of the returning pair was written (a pacer that the
      test held stopped every new grant); read, not measured at a real pace. Proposed: the wait
      for a turn ends when the demand changes. *Decided 2026-11-28 (owner): done in WP-1.3R,
      part 2, item 6.*
      **Done 2026-11-29 (part 2).** Reproduced by three tests: at the cap of changes, in the
      pause after a rate error, and with a pacer that the test stops, the new grant and its
      reduction came only after the wait. The wait for a turn now ends when the demand
      changes, a session opens or closes, or the server sends a notice.
    - **What the fixes rest on and nobody has seen:** Tastytrade's answer to a revoked grant;
      whether the stream's server sends an error for a subscription message other than the rate
      message; when the broker changes a chain document. The day run can show the third if it
      compares the chain it reads each hour; that is not built.
    - **The new figures are in the health record only:** `stream.loop_errors`,
      `rest.last_error`, `subscriptions.refused_messages`, `market.aside`. The status line of
      the app can show them with part 2's change of the wire.
      **Done 2026-11-29 (part 2):** the last error, the loop's errors and the refused messages
      are on the wire, on the status screen and in the status bar. `market.aside` stays in the
      health record: it is no fault.
    - **`Instruments.current` knows the chain of a stock, an ETF or an index.** No service keeps
      a futures chain yet; the one that does needs it there too.
    - **The 2 s that a refused message takes back** hold also a message that the server did
      accept just before. Its pairs are sent again later, which costs changes and no value.
  - **Proposed for WP-1.4, so that a new version of the replica costs little:**
    1. The replica's rules come into `pricing` under their version, as close to `tt_replica.py`
       as the rules of this repository allow, function for function. A test compares the two on
       the same inputs where `../tt` is there. The version is on every result (GEN-06) and in
       the snapshot of a saved ticket.
    2. Everything that is likely to move is a parameter and not code: the rate (2.93 %,
       measured in November 2026), the paths, the seed, the profit target, the tail, the start
       price of CVaR (limit or mid, open in `tt`).
    3. What the platform does not show is not shown (PRB-13): no P50 and no CVaR for an index
       option or a ticket that expires today. Marked as unreliable, by the findings: a CVaR
       below about 300 dollars, a value computed at a weekend, a horizon beyond a year.
    4. On the wire the probabilities are a list of results, each with its model, version,
       assumptions and time of data, not fixed fields of the ticket: the market-implied model
       and the models of stage b are then more entries, not a new message.
    5. The measured fit is recorded with the version in `docs/measurements.md`, and shown as
       the replica's error.
    **Done 2026-11-29 (WP-1.4, part 1), all five,** as the requirements have them (section 3,
    "WP-1.4, part 1", items 1, 10, 11 to 13). With these differences: the start price of CVaR
    is a setting with the limit as its default; a CVaR below 300 dollars is not marked when it
    is the maximum loss, where the replica is exact; the version is on every number and in the
    saved snapshot, with the seed and the paths.

- From WP-1.4, part 1 (2026-11-29):
  - **The plan of the part was decided by the owner on 2026-11-29,** every proposal as made
    (requirements, section 3, "WP-1.4, part 1", items 1 to 15). **Five details changed or were
    added while building and are proposals:** the simulation is also woken when a run becomes
    possible; the capture comparison of `make check` runs 20,000 paths; an unreadable stamp of
    the IV figures is no stamp; the test backends run 2,000 paths; `[paths] tt_dir`.
  - **The recording tool** `tools/surface_record.py` is tried on the synthetic market: 2
    minutes as a real process, SPY (28 expirations, 1,990 quote pairs) and AAPL (21, 731) with
    the Greeks of the same contracts, filled after 30 s, nothing lost, a recording that a
    replay opens. **Not verified by that:** one more streaming session on the same credentials
    beside the backend and the `streamer`; the pair counts of the real chains (SPY at most
    2,690, computed; AMD not known); what the account's cap does with them. AMD is not of the
    synthetic market; AAPL stood in. Four of AAPL's 21 synthetic expirations stayed sparse
    with wings asked for, not looked into.
  - **For the windows of 2026-11-30:** the day run drops the stream at 10:30 and 14:30 New York
    and removes a quote at 11:00, each watched for some minutes. The tool's time counts from
    the moment every set has its wings.
    **A wrapper starts it at its times** (2026-11-30, asked for by the owner):
    `tools/surface_windows.py` waits for each window on the wall clock and runs the recorder
    as its own process, into `<data_dir>/surface` and on the configured port plus one, so that
    nothing of the day run's is written to. Its windows are 09:45, 12:00 and 15:15 New York
    by default, 30 minutes each; it refuses a plan in which a window, with five minutes for the
    filling, meets one of the day run's times. A time of day is of the next weekday that still
    has a window, so it can be started the evening before. Tried on the synthetic market: two
    windows, two complete recordings. **Not verified:** a live window; the five minutes for
    the filling are an estimate (30 s on the synthetic market); an exchange holiday is not
    known to it.
  - **The broker's renewals of its IV figures were seen live on 2026-11-30,** in the three
    recordings of that day (SPY and AMD; 27 reads of the metrics, 5 minutes apart within a
    window; note B, addendum of 2026-11-30, has the stamps). Read from the recordings; no
    call was made for it.
    - **The period is 30 minutes:** successive stamps of a symbol within a window lie 29:59
      or 30:00 apart (four cases). Each symbol has its own minute and keeps it, also across
      the weekend: AMD at 18 and 48 past the hour, SPY at 26 and 56.
    - **The stamp covers the IV per expiration,** which part 1 had to assume: with each of
      the 6 new stamps the IV index and the IV of every expiration changed; in the 36 reads
      that brought the same stamp again, nothing did.
    - **A new document is served within about a minute and a half:** AMD's three renewals
      were read 85 to 91 s after their stamp. SPY's were first read 222 to 229 s after theirs,
      and the read before was made before the stamp, so for SPY it is only known to be under
      4 minutes. The slack of 2 minutes (`[metrics] iv_slack_s`) would have found AMD's new
      figures each time; for SPY the recordings do not say.
    - **Nothing is renewed outside the session.** At 09:45 on Monday both documents still had
      the stamps of Friday's last slots before its early close (12:47 and 12:56; the close was
      13:00). The first stamps of Monday are 09:48:33 and 09:56:21.
    - **The parser reads a live document:** all 27 reads have the IV index and the stamp.
    - **Not seen:** the hours between the windows and after 15:45; a slot that is left out;
      any other symbol or day; an index.
  - **Found with it, not done:**
    - **The refresh rule is slow at the open.** Figures that are not renewed are asked for
      less and less often, down to every 30 minutes, so a backend that ran through the night
      can find the first renewal of the day up to 30 minutes late. A symbol keeps its minute,
      so the rule could ask at its next slot: the last stamp plus a whole number of periods,
      plus the slack. Proposed for part 2 or a fix of its own; not decided.
      **Done 2026-12-01 (part 2), decided by the owner,** with the short waits starting again
      after a slot while the market is open (requirements, section 3, "WP-1.4, part 2", item
      18).
    - **For the first 18 to 26 minutes of a session the platform mode rests on the figures of
      the session before.** Each number says the time of the broker's figures; nothing marks
      figures of another day. Proposed: mark a number whose figures are older than the
      session as unreliable. Not decided.
      **Done 2026-12-01 (part 2), decided by the owner.**
    - **An expiration listed anew has no IV from the broker until the first renewal of the
      day:** SPY's document had 32 entries against 34 expirations in the chain until 09:56,
      then 34. The platform mode gives no POP for such an expiration until then, with the
      reason. Which expirations the three new ones were was not looked at.
  - **Not verified, still:** a ticket's numbers beside the platform's screen. The fit to the
    screen is the stored captures', where the IV of the expiration was read from the screen:
    with the API's IV, which is all the application has, `tt` found 18 of 26 and same-day
    tickets up to 6 points off. **That comparison, side by side on a trading day, belongs to
    WP-1.9.**
  - **The Greeks pairs are the first that a short budget cuts** (the chain asks for them after
    the quotes). A leg without the broker's IV has no P50 and no CVaR, with the reason. On the
    fake a Greeks event comes once a minute, so the first run of a ticket can wait that long.
  - **A long horizon takes seconds a run** (3.9 s for four legs and 400 days, measured).
    Nothing bounds a run, and the pool cannot end one. One run at a time for the service
    bounds the load on the two workers that the surface fits share.
  - **The simulation is measured** (`docs/measurements.md`): 50 ms to 3.9 s a run in a worker
    at 100,000 paths, by legs and weekdays; the event loop beside it late by 2.2 ms at most.
    The 1-minute load was 2.3, minutes after the owner's data jobs were paused, so the machine
    was not idle by the protocol. To be taken again on an idle machine before it is relied on:
    `tools/timings.py simulation`.
  - **A ticket that no window shows has no P50 and no CVaR:** a tool's question
    (`TicketService.evaluation`) and a save of such a ticket get "not computed yet". The MCP
    package decides whether a tool may ask for a run.
  - **The underlying's quote has no age.** The platform mode takes its mid as it stands, also
    when it is old; an option leg has a stale mark, the underlying has none.
  - **`tt`'s captures are compared in `make check` on this machine** (about 7 s), because the
    directory lies beside the repository. On another machine the three tests are skipped and
    the run says so.
  - **A simulation's numbers hang on numpy's random stream,** which numpy does not promise to
    keep across versions. The frozen file names its versions (numpy 2.5.4); after an upgrade
    that moves them, freeze again and look at what changed. Not run on Linux.
  - **For WP-1.6 (the probabilities column):** the numbers are `ticket.probability`, three
    entries of the model `tastytrade_replica` in the order POP, P50, CVaR. A number has a value
    or a reason, never both; `estimated` and `unreliable` with their notes; the assumptions,
    whose last line is the replica's error; `data_time_us` of its own, which for P50 and CVaR
    is earlier than the ticket's; `iv_time_us`, the time of the broker's figures, which is
    worth showing because old figures are the replica's largest error in the app. The platform
    rounds POP to a whole percent and writes "> 99.5%" above it; the wire has the number.
  - **For part 2:** the market-implied model adds its entries to the same list under its own
    name, from `Marginal` and the forward. `s3t.analysis.replica` reads nothing it needs.
  - **The health record has `metrics`** and the simulation's counters under `tickets`; the app
    shows neither.

- From WP-1.4, part 2 (2026-12-01):
  - **The nine decisions of the part were taken by the owner on 2026-12-01,** after the
    study's report (requirements, section 3, "WP-1.4, part 2", items 1 to 9). **Five details
    changed or were added while building and are proposals** (the end of that list): a test
    that counts the 90-day set names it; the chain's note on a loose smile says the share; a
    later leg at the broker's IV shows no market-implied number; a failed read does not use a
    slot up; the study tool is a tool of the repository. **Decided 2026-12-04 (owner): as
    built;** the first is overtaken, `max_dte` is gone. What follows in this item was looked
    at the same day; each decision is said at its place and in the requirements, section 3,
    "WP-1.4, part 2", at its end.
  - **The study is of two underlyings and one day** (SPY and AMD, 2026-11-30). Not looked at:
    an index (two roots, and expirations that may lie beyond the 1,100 days of `max_dte`), a
    day with an event, a thin name, a wider set than 3 deviations.
  - **A whole real surface was not timed on an idle machine.** Under a load of 20: SPY 0.66 s
    and AMD 1.96 s in the worker at the median, the longest step on the loop 35.5 ms and a
    10 ms timer late by 40.4 ms at most, against the 50 ms of PRF-05. Take it again:
    `tools/surface_study.py replay surface-20261130-0945 --speed 1 --refresh 30 --minutes 10`.
    AMD costs 79 ms a slice against SPY's 19: its fits end at the limit more often.
    **Decided 2026-12-04:** not taken again as worded. The application fits wings for the
    expirations in use only since WP-1.4D; PRF-05 on real quotes is timed on that, on an idle
    machine, with WP-1.9.
  - **Every expiration has wings now** (`max_dte` 1100). A surface costs 45 to 50 % more
    pairs: SPY 2,338, AMD 1,728 (counted), the synthetic SPX 3,155. Four to five underlyings
    of that size fit the 10,000 granted pairs (computed); how the pairs of the chain views
    overlap with the surface's was not measured, nor how many changes the wider set makes
    when the money moves (the change budget, SUB-02). **Overtaken:** the wings on every
    expiration were taken back on 2026-12-02 and `max_dte` went with WP-1.4D.
  - **The fit sees about 95 % of the probability.** It drops quotes below 0.02 delta and the
    set ends at 3 deviations, so 2 to 3 % lie beyond each end, more for the far slices of
    AMD. A 5 % CVaR of a loss that is not flat there rests on the extrapolated smile and is
    marked so (the median share of the tail beyond the fitted strikes was 67 % for a put
    struck where 16 % lie below). To see more: `wing_deviations` above 3 on the put side and
    a lower delta cut, with a new recording to study them. Not proposed now: the lower cut
    doubled AMD's failed fits. **Decided 2026-12-04:** studied after a new recording with a
    wider put side, which the owner makes on the day SPX is recorded with wings (that
    recording also answers the AM and the PM slices of one day, below). The recording tool
    still asks the smile of every expiration up to `--max-dte` days, with its wings, and the
    row of a later one (read in `tools/surface_record.py`, 2026-12-04). The wider side is a
    setting of the configuration it is given: `[surface] wing_deviations` and `wing_strikes`,
    for both sides. Recorded by the owner on 2026-12-04, 15 minutes each, quotes only, nothing
    lost: SPX with the usual set at 10:00 New York (`surface-20261204-1000`; the last fit took
    4,193 option quotes), and SPY at 11:10 and AMD at 11:35 with 5 deviations and 50 strikes a
    side (`wide-spy-20261204-1110`, 3,360 quotes; `wide-amd-20261204-1135`, 2,420).
    - **The reach, measured 2026-12-04** (load 1.4; the kept fits after the sets had filled,
      12 surfaces each, fitted again by a one-off script: as recorded, with the strikes cut to
      3 deviations a side as the application asks, and with a lower delta cut). Medians over
      the slices with an own fit:

      | | SPY, 3 dev. | SPY, 5 dev. | SPY, 5 dev., cut 0.01 | AMD, 3 dev. | AMD, 5 dev. | AMD, 5 dev., cut 0.01 |
      |---|---|---|---|---|---|---|
      | Lowest fitted strike, deviations | -2.91 | -4.11 | -4.92 | -2.25 | -2.30 | -2.78 |
      | P below the fitted strikes, % | 3.45 | 1.34 | 1.17 | 3.73 | 3.71 | 1.96 |
      | P above them, % | 1.64 | 1.75 | 0.63 | 1.16 | 1.18 | 0.74 |
      | Failed fits, of 408 and of 312 | 15 | 24 | 63 | 17 | 19 | 11 |
      | RMSE, volatility points | 0.13 | 0.21 | 0.24 | 0.60 | 0.60 | 0.67 |
      | Option quotes a slice | 73 | 82 | 82 | 73 | 78 | 78 |

      - **A wider put side helps SPY:** the probability the fit does not see below falls
        from 3.45 to 1.34 %, for 9 quotes more a slice and 9 more failed fits of 408 (six of
        them at 2 to 7 days, where 14 of 60 fail on the narrow set too that day). On the call
        side nothing changes: the delta cut ends the fit at 1.6 deviations.
      - **It does nothing for AMD:** there the delta cut ends the fit before 3 deviations.
      - **A lower delta cut helps AMD and hurts SPY:** at 0.01 AMD's unseen probability
        halves and its failed fits fall from 19 to 11; SPY's rise from 24 to 63. At 0.005
        both are worse (76 and 28 failed).
      - **A cut in delta is not a cut in probability.** For AMD beyond a year a delta of 0.02
        is reached at 1.8 deviations, where 9.6 % of the probability lie below (and 4.1 %
        above the last fitted call). A cut by the probability beyond a strike was not tried:
        the fit's rule is the ported one. Carried.
      - **Decided 2026-12-04 (owner) and built:** the put side reaches 5 deviations
        (`[surface] put_deviations`), the call side stays at 3, the puts thinned to the
        calls' density; the delta cut stays. The synthetic SPY with every expiration in use
        asks about 2,385 pairs where it asked about 1,990 (the tests' bounds follow).
    - **The fit of an index, the same day** (SPX, 5 surfaces after the set had filled, 305
      slice fits): every one of the 58 expirations within 1,100 days had its own smile in
      every fit, none failed, no butterfly check failed. RMSE 0.09 volatility points at the
      median; loose by the bound of 2.5 % are 5.5 % of the smiles, 4 of the 5 of the day's
      own expiration and 20 % at 2 to 7 days. Parity used 11 of 12 pairs with a residual of
      0.4 basis points. A fit of the 61 slices took 0.35 s in the worker at the median, at ten
      times the pace and a load of 1.4: no timing run.
  - **Found on real quotes, not done:**
    - The parity forward of a far expiration is biased (SPY beyond a year -17 bp to the model
      forward, AMD -70 bp; a slope of the per-strike forwards against the strike), which
      fits the early exercise of American puts (above, "Not handled"). About 0.3 to 0.4
      points of P(below the forward), computed. **Decided 2026-12-04:** no pricer now; the
      assumptions of a number of a stock or ETF expiration beyond a year say it (WP-1.6).
    - AMD's far expirations give parity 4 pairs inside its band, one above the minimum.
      **Decided 2026-12-04:** the ported rule stays.
    - SPY's dividend flag is set on 56 % of the slice fits with a dividend ahead: the implied
      dividend is more than 10 % off the schedule (the last payment repeated). **Decided
      2026-12-04:** the flag stays a diagnostic; nothing shows it.
    - The calendar flag of a slice looks 6 deviations out and is set on half the slices. A
      check inside the fitted ranges is in `s3t.analysis.implied` for a date between two
      expirations; the slice's own flag is as it was, and nothing reads it for a number.
      **Decided 2026-12-04:** it stays a diagnostic too.
    - 50 `ok` slice fits failed the butterfly check of the surface, none inside the fitted
      range: the fit accepts on its own grid, the slice is checked on another. **Decided
      and built 2026-12-04:** such a failure marks a number `unreliable` only between the
      strikes the fit saw. Not run again on the recordings.
    - Three expirations of AMD had no own smile through a window: one failed in 16 of 80
      fits, two were sparse (too few strikes beyond 0.25 delta on a side). **Closed
      2026-12-04:** the fallback asks its helpers by need since WP-1.4D.
  - **The numbers cost more than expected on the loop:** 1.8 ms for a condor, about 15 ms for
    16 legs and for a calendar, whose line has some 700 points (measured, load 1.9). Under
    50 ms, so they stay on the loop. If a ticket is evaluated more often than once a second
    it is worth a look: the CVaR's threshold search sums over the whole line a dozen times.
    **Decided 2026-12-04:** left as it is.
  - **Not verified:** anything live; a page; a ticket's market-implied numbers beside
    OptionStrat's or the platform's (WP-1.9); the platform model's P(below) against anything
    the platform shows (it is the distribution behind its POP, by the replica's own rule);
    the assignment flag on a real dividend; `make e2e` reads no new number.
  - **The MCP package** gets the numbers through `TicketService.evaluation` and
    `TicketService.below`; nothing is built for it here.
  - **The label of a date** in an assumption is its UTC day; a settlement in the New York
    afternoon has the same day in both.
  - **For WP-1.6 (the probabilities column and the model switch):**
    - `ticket.probability` is one list for both models; find a model by `model`, not by its
      place. `market_implied` comes first: POP, `EXPECTED_PL`, CVaR, then for each short
      strike and each breakeven a `BELOW` and a `TOUCH` with `level`, `level_of` and
      `horizon_us`. `tastytrade_replica`: POP, P50, CVaR, as before.
    - A number has a value or a reason, never both. `estimated` and `unreliable` with their
      notes; the notes say how much probability lies beyond the fitted strikes.
    - **The expected P/L is not shown as a probability or an edge** (decided 2026-12-01): its
      own accent, and its first note (the text of `s3t.analysis.implied.NO_EDGE`) under the
      information button. It is the entry price against the smile's value of the payoff.
    - `BELOW` is the probability below the price; above is the rest of 100, and the number's
      note says so.
    - `iv_time_us` is unset on every market-implied number: nothing of the broker's figures
      is in it. A platform number on figures from before today's open is `unreliable`.
    - `ticket.assignment`: one entry per short option that can be exercised early, with
      `state` (low, watch, high; unspecified with a `reason`), the dollars at stake, the time
      value, the ex-date of a call, `estimated` and notes. Never a percentage.
    - The pointer line of the payoff panel (WP-1.7): `POST /api/tickets/{id}/below` with the
      grid's price range, prices and dates gives P(below) for the same columns as the grid,
      from the model of the switch. The platform model has the expiration's column only.
      Each column says whether it is interpolated, between which prices its smiles were
      fitted, and whether it is unreliable (an earnings report between the expirations
      around it, smiles that cross).
    - The chain's expiration says `smile_loose` by the new bound; its note names the share.
  - **For a look at the subscription budget** (asked for by the owner, 2026-12-01; nothing
    here is decided). **Looked at on 2026-12-02:** the owner decided that a pair follows a need,
    took the wings on every expiration back, and set a hold of 15 s, a bounded pool of released
    pairs in the feed and 10 s for a hidden page (requirements, section 3, "The subscription
    demand by need", with the counts of the chain views, the proposals that are open and what
    is not measured). Not built; proposed as a package of its own before WP-1.5. The levers at
    the end of this item are answered there. What the surface asks, as counted in this part:
    - **The price of an expiration.** Every open expiration of a standard root costs 24 quote
      pairs: `core_strikes` (6) each side of the money, a call and a put each. With wings it
      costs 72 at the median (32 to 83 seen on SPY and AMD): the out-of-the-money strikes out
      to `wing_deviations` (3) at-the-money deviations, one side each, at most `wing_strikes`
      (30) a side, thinned to every n-th listed strike above that. The underlying adds 2. The
      surface asks quotes only; Greeks of the same contracts would double it.
    - **`max_dte` decides how many pay the larger price.** Option quotes of the set, counted on
      the kept fits of 12:00 on 2026-11-30 (the counts at 90 and 1100 are those the replays
      asked, within 1 %):

      | `max_dte` | SPY, expirations with wings of 34 | SPY, quotes | AMD, of 25 | AMD, quotes |
      |---|---|---|---|---|
      | 30 | 13 | 1,335 | 9 | 956 |
      | 90 | 19 | 1,636 | 13 | 1,143 |
      | 180 | 24 | 1,857 | 16 | 1,286 |
      | 365 | 28 | 2,061 | 19 | 1,418 |
      | 730 | 32 | 2,235 | 22 | 1,573 |
      | 1100 | 34 | 2,338 | 25 | 1,728 |

      On the synthetic market at 1100: SPY 1,990, SPX 3,155 (two roots, 41 expirations), AAPL
      733; the three together 5,878 of the 10,000 that the budget grants (the limit is 11,000).
    - **The nearest expiration is the cheapest:** 3 deviations of a day are few strikes. SPY's
      0DTE slice held 52, 35 and 26 symbols in the three windows of the day.
    - **About an eighth of the set is asked and not fitted.** The fit drops quotes below 0.02
      delta; the set reaches 3 at-the-money deviations each way. With a skew the two do not
      meet. On SPY's call side the fit ends at 1.5 deviations and about 7.5 quotes a slice lie
      beyond it, asked and unused (19,838 in 2,650 slice fits); on its put side the set ends at
      3 deviations while the delta is still above 0.02, so 3 % of the probability lies beyond
      and almost no quote does (73 in all). AMD: 4.5 unused quotes a slice below and 6.4 above.
      A reach per side, in delta and not in deviations, would spend the same pairs where the
      fit reads them: fewer calls, more puts. Not tried; the put side needs a new recording.
    - **The set moves with the money.** Over a window of 30 minutes the recorder sent 49 to 65
      subscribe lines and 7 to 24 unsubscribe lines, and held 2,381 to 2,413 distinct option
      symbols of SPY against about 2,340 at one moment (counted in the recordings; lines, not
      pairs). In a replay the set counted as filling again after such a move. How many changes
      a day that is, against the change budget (SUB-02), is still not measured.
    - **Not measured:** how the pairs of the chain views and of a ticket overlap with the
      surface's (the budget counts symbol and event pairs; a view asks quotes and Greeks of
      its window); an index on real quotes; what the broker's session does near its own cap.
    - **Levers, as questions:** wings only for the expirations that a view or a ticket uses,
      and the core for the rest (the far slices then take the fallback and are marked, as
      before this part); `wing_strikes` and `wing_deviations` by time to expiry (a far
      expiration has wide strikes and little use for 30 a side); the reach per side in delta;
      fewer core strikes where the parity band holds only 4 of the 12 anyway (AMD's far
      expirations); a bound per underlying, so that one wide chain cannot starve the next.
      Each changes what the fit sees: the study tool answers what it costs in the smile
      (`tools/surface_study.py`, on the kept fits or a new recording).

- From WP-1.4D, part 1 (2026-12-03):
  - **The six proposals of the part's plan were decided by the owner on 2026-12-03** (with the
    plan; requirements, section 3, "WP-1.4D, part 1", items 1 to 6): which consumers are held,
    the chain's book made again with the surface keeping its set, the held pairs outside the
    classes, the order in which they go, additions before their removals, the use report.
    **Six details changed or were added while building. The owner decided them one by one
    on 2026-12-03, every one as built** (the same section):
    the setting is `most_released`; an addition that a rate error followed is in doubt; the
    surface keeps its set by the time of the data and without a timer; the budget's records
    carry the consumer's `hold`; the status message carries the hold; `tools/timings.py ingest`.
  - **The tests of WP-1.3R, part 1, stand unchanged** (`tests/subs/test_feed.py`,
    `test_feed_recovery.py`, `tests/market/test_state.py`, `tests/broker/test_stream_session.py`):
    their consumers do not ask for the hold. The tests that changed are the grace period's own
    (`test_chain_service.py`, `tests/api/test_chain.py`, `test_ticket_service.py`,
    `test_config.py`), two of `tests/api/test_quotes.py` that looked at the server 1 to 3 s after
    a release, and the guards and records of the report (`test_status.py`, `test_health.py`,
    `tests/system/test_backend.py`).
  - **Found and fixed: an addition in doubt that is let go was never removed.** In the rule of
    WP-1.3R, part 1: what was sent in the 2 s before a rate error or a refusal is not held for
    certain. A removal among it was put in doubt and repeated; an addition was only taken as
    not held. Let go before it was sent again, it was neither held nor in doubt, no removal
    went out, and where the server had taken it, it stayed subscribed until the next session.
    Reproduced on the fake broker with a consumer that is not held
    (`test_an_addition_in_doubt_that_is_let_go_is_removed`). The fault was not seen live.
    **Decided 2026-12-03 (owner): as built.** What the fix rests on was checked live the same
    day: the server sent no notice for a removal of a pair it did not hold, in four forms, and
    the session went on (requirements, section 3, "WP-1.4D, part 1"). Not checked: a message
    of 100 pairs, a candle, a session at its rate limit.
  - **Found, not done: a chain view that comes back has its quotes in its second message.** The
    window is asked for when the documents are read, the grant follows after the gathering time
    of 50 ms, and the topic takes its snapshot in between. The rows fill with the next flush,
    within a second (seen in `tests/api/test_chain.py`). With the chain's grace period they were
    in the snapshot. Two ways, neither tried: the topic waits for the grant; or a demand that
    only takes back held pairs is granted without the gathering time. *For WP-1.5, part 2,
    which changes how the topic takes its windows.*
  - **Until part 2 the surface of a large underlying does not fit under the bound.** SPY's set
    on real quotes is 2,340 pairs (counted 2026-11-30) against a bound of 1,000. Of 2,662 let go
    with a window, 1,000 are held, the window and the nearest cores first; a return adds about
    1,660 again, where the 60 s of the chain's grace period added none (computed). Part 2 brings
    the set to 670 to 1,030 pairs (computed 2026-12-02), which the bound was estimated for.
  - **The bound's case is one of the change budget at the real pace.** An underlying of 500
    pairs left every 2 s asks 30,000 changes a minute against 8,000. The tests switch the pace
    off to see the held pairs alone. What the queue of changes does under such use was not
    looked at; the proposal that a need counts after it has rested for a second (part 2) is the
    answer to it.
  - **The time alone holds 4,000 pairs in that case, not 3,750** (counted; the decision's figure
    was computed as 7.5 releases, and 8 are younger than 15 s at a time).
  - **The market state takes a batch with a held pair row by row.** Timed (`docs/measurements.md`):
    111 microseconds for 1,000 rows when all are granted, 267 with one row in ten of a held
    pair. Nothing was changed for it.
  - **Not done here, by the part's bounds:** the needs (part 2); a hidden page (decision 7);
    what is gated (decision 11).
  - **Not verified:** nothing was run against the real broker. That the broker goes on sending
    for a pair while its removal has not gone out is how every subscription works, and was
    seen on the fake only for the kept value. The hold of 15 s and the bound of 1,000 are the
    decision's figures, to be judged on real use (WP-1.5). The row of the Status screen is
    built and type-checked and the browser suite passes; the page was not looked at.

- From WP-1.4D, part 2, its first session (2026-12-03 and 04; half built):
  - **Decided with the plan, 2026-12-03 (owner):** decision 10 as recorded for the Greeks; the
    rest marked by the service and timed by the feed; the date stated by the `below` request
    with a lapse; a hidden page ended by the backend (requirements, section 3, "WP-1.4D,
    part 2").
  - **Proposals from the build. Decided 2026-12-04 (owner): every one as built** (the same
    block): a row without a forward or a quote has not failed its inversion; a smile stays
    whole when the money moves; the surface
    looks every 0.25 s while something waits; `BelowRequest.shown`; `list_quotes` without
    "none"; the strikes of an expiration kept for the hold; `most_listed`, the helpers' steps.
  - **Found: the first number of a ticket with nothing open came after 4.5 s from a smile on
    its core** (counted before the change, fake broker). That is the value "from a smile
    without wings" that this part ends.
  - **Found: many tests counted pairs to the unit.** The count of the wing strikes hangs on the
    price at the moment they are chosen, and that moment moved with the faster looks. Those
    tests now take a band of a few pairs.
  - **A mistake of the session:** a careless edit cut a large piece out of
    `tests/analysis/test_surface_service.py`. It was restored from the commit before and the
    whole adaptation applied again; the file's tests pass.
  - **For WP-1.5:** a window is the rows in view of an open expiration, stated by its strike
    range; the strikes come from the Arrow route. Rows and list rows follow a scroll: their
    quotes come after a second, at once when held. A row out of view gets no updates.
  - **For WP-1.7:** `below` with `shown` for the selected date; the first answer of a date has
    a reason and no values; ask again within 15 s to keep the need.
  - **For the MCP package:** a ticket that nothing shows answers with reasons at first; the
    question keeps it shown for the lapse.

- From WP-1.4D, part 2, its second session (2026-12-04; the part is done):
  - **Thirteen details were settled while building. Decided 2026-12-04 (owner): every one as
    built** (requirements, section 3, "WP-1.4D, part 2", "Changed or added while building, in
    the second session", items 1 to 13): a change that cannot be served ends the subscription; only
    the newest change counts; a change for a number that does not run is ignored; the time of
    a hidden page runs from the first word; `HIDDEN` is no refusal for a store; the page's word
    after every open; `resting` and `changing` on the health record only; rows of five strikes
    beyond `--max-dte`; the recording tool counts whole smiles; the Greeks study's own watch;
    the study keeps how a fit was made; the list counted through a chain view; the tolerance
    of the independence test. **The seven of the first session were decided with them, as
    built.** Still a proposal: the wording of SUB-03 to SUB-07 (4.3), which the decision did
    not name.
  - **The 17 failing tests of the first session pass,** each adapted to what the application
    asks now, none switched off: the chain topic's two (a window asks quotes, and open interest
    and volume only with `extras`), the health route's two, the status message's one (`resting`
    and `changing` named as left out), the `below` route's one (the first answer of a date has
    a reason), and the eleven of the three tools.
  - **Found, not done: the surface says "not filling" for a moment before the wings are
    chosen.** 0.25 s between the first fit and the next look. The recording tool and a test of
    the health route read it so; both count the whole smiles now. To do: the set fills until
    the wings of every smile in use are chosen. Nothing that a number is read from is affected.
  - **Found, not done: a row of the list that comes into view shows the broker's expected move
    for up to 6 s,** since the figures of the expirations are made again every 5 s. *For
    WP-1.5.*
  - **Found: the feed sends at its own pace, so a pair that was granted and let go before it
    was sent is not held.** A view of 1,900 pairs closed 4 s after its opening left 882 held,
    not 1,000 (seen while writing a test). It is right: the connection never had them.
  - **The study tool's table 4 is empty for a replay made from now on:** the service fits every
    expiration by itself, and such a surface has no shape to compare a slice with. A file kept
    before 2026-12-03 gives the table as before. To do if the table is wanted again: fit the
    kept inputs together in the tool.
  - **A recording made from now on holds rows of five strikes beyond `--max-dte`,** not cores
    of 12. With the default of 1,100 days every expiration is a smile, as before. The
    recordings of 2026-11-30 and 2026-12-03 replay as they are.
  - **`tools/surface_windows.py` is unchanged:** it passes `--max-dte` on.
  - **Measured: the parity forward on 5 strikes lies within the forward's own noise** on the
    kept fits of 2026-11-30 (SPY and AMD), but for SPY beyond a year, where it is about 3 basis
    points lower. No row fell to the model forward. Not looked at: an index, an ex-dividend
    date near (requirements, the same block).
  - **Not verified:** nothing live. The counts and the wait for the first number on real
    quotes. A page that a browser really puts in the background: the browser suite sends the
    browser's event to a page that says it is hidden, in three engines. A change in place from
    a page: no page shows a chain yet.
  - **For WP-1.5, WP-1.7 and WP-1.8:** what each needs to know is in its package text (section
    4, "From WP-1.4D").
  - **For WP-1.9:** the trial on the live broker should count the pairs of a ticket with one
    window and of a list (`/api/health`, `subscriptions`), and time the first market-implied
    number of a ticket, against the fake broker's 126, 338 to 815, 0.5 s and 2.9 s
    (`docs/measurements.md`).

- From the owner's look at the wording of SUB-03 (2026-12-04):
  - **Decided 2026-12-04 (owner): the order of the priority classes is open positions and
    alerts, visible views, the recorder, background work.** The recorder came first until now.
    When the budget is tight, background work is delayed first, then the recorder is reduced,
    then the views, then positions and alerts. A day on which the recorder was reduced is marked
    in its metadata. The reasons are in the requirements, section 3, "The order of the priority
    classes".
  - **The order is built** (2026-12-04, a commit of its own): `s3t.subs.feed.Priority`. Nothing
    that runs today is affected: every consumer of the application is in the class of the
    views.
  - **Decided 2026-12-04 (owner), each as proposed, and carried to their releases** (the same
    block): background work waits 15 minutes at most by default and is then granted ahead of
    the recorder alone (R3); a reduced recorder lists the time spans in its day's metadata
    (the Recorder release, as a requirement beside REC-01 and REC-02); a setting puts the
    views before positions and alerts (R5).
  - **SUB-04, SUB-05 and SUB-07: agreed by the owner on 2026-12-04 as proposed,** and closed
    on the fake broker (4.3). For SUB-05 the owner noted that its figures and times are good to
    start with and will likely be tuned when the screens are used.
  - **Decided 2026-12-04 (owner): open interest is caught once a day and kept for the day**
    (requirements, section 3, "Open interest once a day"). It is collected when an expiration
    is first opened that day in a view that shows it. The same by background work, for the
    underlyings that are marked for it in a watchlist, is part of SUB-06 for R3. **Not built:**
    today a view asks the summary and the trade of its rows while the columns are shown.
  - **Decided 2026-12-04 (owner), each as proposed, and to do** (the same block): the sweep of
    an opened expiration in batches of at most 200 pairs, in the class of the views behind
    every quote and not held; only when the column is shown; kept in memory and in the state
    file by contract and day; the day is the New York trading day; `extras` stays one switch.
    Built with WP-1.5, part 2, which shows the columns; the marked underlyings with R3.
  - **To measure first:** when the feed's open interest turns to the new day, and that it
    stands still during the session, which the decision rests on. Until it is measured, a
    value collected before 09:30 New York is collected again at the first opening after it.
    A stated live check: the summary of a few contracts, read-only, before the open and
    during the session.
  - **Open of 4.3 after this:** SUB-06 alone, decided and not built.

- From WP-1.4G and a look at SPXO (2026-12-03):
  - **Decision 10 is taken** (owner, 2026-12-03): own IV and Greeks on the chain's rows; the
    broker's Greeks for a ticket leg and for a row whose own inversion fails (requirements,
    section 3, "The subscription demand by need", item 10 and "Measured on 2026-12-03").
  - **What the study found, in short.** The units are the same for IV, delta, gamma, theta and
    vega. On SPX the two agree at every expiration (0.03 volatility points at the median). On
    SPY and AMD they agree up to 30 days and are 2 to 5 points apart beyond 90: the broker's
    values of a stock or ETF option do not keep put-call parity there. The broker's Greeks
    events are 9 to 83 s old at their receipt, by underlying.
  - **For WP-1.9:** beyond 90 days the application's IV and delta of a stock or ETF option
    differ from the platform's screen by a few points, and that is expected. The Greek units
    need no conversion.
  - **An index whose price the stream does not send cannot be opened** (RUT, 2026-12-03: no
    quote and no trade of the index in 15 minutes). The surface waits for a price before it
    places a strike. To look at: whether RUT is missing from the account's data or has another
    stream symbol; and a place for the money without a price of the underlying (the pair of a
    call and a put whose mids are nearest, as parity already does without a model forward).
    - **A stated live check on 2026-12-03, 14:41 New York** (decided by the owner the same
      day; a one-off script, read-only): one session, 60 seconds, Quote, Trade, Summary and
      Profile of `RUT` and the Trade of SPX as a control; one read of the instrument. The
      instrument is an index with the stream symbol `RUT`. **No event of any of the four types
      came for it;** SPX sent 61 trades from 1.8 s on. A symbol the feed knows sends its
      profile and summary at once, so the feed does not carry `RUT` under this symbol for
      this account. Which of the two it is, the data or the symbol, is still open: another
      symbol was not tried.
    - So a previous close from the summary cannot place the strikes either. What is left: a
      price from a REST read of the broker, or the money from the options themselves.
    - **The platform shows the index from its daily candle** (the owner's capture of the web
      platform's own stream, 2026-12-03): `RUT{=d}`, today's bar, whose close is the value of
      the index, and option quotes under the usual symbols. The symbol is right. *Corrected
      2026-12-25 (WP-1.4F): not from the candle alone; its session sends Trade, Summary and Profile
      of `RUT` with values.*
    - **The API's session does not get that candle.** Two stated live checks the same day,
      14:53 and 14:54 New York (read-only, one session of 60 seconds each): the daily candle
      of `RUT` brought no event and no marker of a snapshot, from today and from ten days
      back. The control in the second, the daily candle of SPX from ten days back, brought 68
      events, 62 of today's bar: about one a second. So the difference is the session, not
      the symbol and not the event type: what the account's API feed carries is not what the
      platform's feed carries.
    - **The options of RUT are quoted on the API's session.** A third stated check, 14:58 New
      York (read-only, one session of 30 seconds): the calls and puts at the five strikes
      nearest the money of the RUTW expiration of the next day, the money taken from the
      owner's capture. All ten sent quotes with a bid and an ask, 13 to 17 events each, the
      first 0.1 s after the subscription; SPX, the control, sent 31 trades.
    - **So RUT can be opened once the application finds the money without a price of the
      index.** Parity gives the forward from pairs of a call and a put; what is missing is
      the first guess of which strikes to ask. Ways to look at: a price from a REST read of
      the broker; or a first ladder of one expiration, every n-th strike with both sides, and
      the strike where the call's mid and the put's cross. Not decided.
    - **Parked on 2026-12-03 (owner).** A session of its own is to read the owner's capture of
      the web platform's stream. What is known for it: the platform asks the candle as the
      checks did, by the same symbol and type (`{"type":"Candle","symbol":"RUT{=d}"}` on its
      candle channel, with a start two years back; the checks asked from today and from ten
      days back). So the request is not the difference. To find there: the host and the
      rights of the platform's session against the API's; where the page takes "XCBO" from,
      which the owner saw on it beside RUT; and whether the platform reads a price of the
      index from anything but that candle. No token of the capture goes into a file.
      **It is WP-1.4F** (2026-12-04). What led to it is gathered in note B, the addendum of
      2026-12-04: the checks, the owner's four messages and the other leads of the day. **Done
      2026-12-25:** the block "From WP-1.4F" at the end of this section.
    - **A daily candle is a source of an index's price** where the feed carries it and sends
      no trade: it moves about once a second (SPX, counted). The market state keeps no candle
      today, so it is not wired.
  - **Not covered by the study:** another index; a dividend date; a thin name. SPX has 6 looks
    after its set had filled: three quarters of its events came while it filled.
  - **SPXO** (AM-settled weeklies of SPX; in the chain since 2026-11-23 and handled as a root).
    Cboe's post of 2026-11-09 says: two expirations now, five consecutive daily ones and then
    an AM and a PM expiration on each day later (no dates); trading stops the day before the
    expiration, and is to go on until 09:25 of the expiration day later. What follows here:
    - **The platform replica counts time to 16:00 New York on the expiration day,** and `tt`
      holds no capture of an AM-settled ticket. A platform number of an AM-settled expiration
      (SPXO, and the SPX monthlies already) follows a rule that nobody compared with the
      platform, 6.5 hours past the settlement. The replica is not changed here. **Decided
      2026-12-03 (owner):** such a number is marked `unreliable`, with a note that its rule
      of time was not compared with the platform for an AM-settled expiration (WP-1.6 shows
      it). The captures in `tt` are the owner's; a new port follows them.
    - **Nothing reads the last trading time.** `stops_trading_at` is in the instrument records
      only. An expiring AM-settled option counts as open until 09:30 with quotes that stopped
      the afternoon before. **Decided 2026-12-03 (owner):** the chain's expiration carries
      the broker's instant and the row shows it (WP-1.5); a number of a ticket on quotes that
      no longer trade says so (WP-1.6).
      Read the field, state no rule: Cboe moves the time, and its post says 17:00 where the
      broker's document said 16:00 on 2026-11-23.
    - **An AM and a PM expiration of one day lie a session apart, and their smiles cross at
      the money within the noise.** Measured on the SPX recording of 2026-12-03, own values,
      strikes around the money only, 3 looks: on 6 days with both, the PM slice's total
      variance lay 0.4 to 0.5e-4 above the AM slice's on four and below it on two (2027-02-19
      and 2027-03-19), with the half spreads worth 0.1 to 0.9e-4. A date between two such
      slices gets the mark "the smiles cross" by noise. For the date of the payoff panel
      (WP-1.4D, part 2; WP-1.7): mix across the pair, or take one of the two. **Decided
      2026-12-03 (owner): later,** after a recording of SPX with wings on such expirations;
      the mark stays as it is until then.
      - **With wings, measured 2026-12-04** (`surface-20261204-1000`, all 77 fits, the pairs
        where both slices had an own smile; the date mix's own rule, a later smile more than
        0.1 % below the earlier one where both fits saw quotes):

        | Day | Fits | Cross | Lowest of PM over AM variance less one: median, lowest | Twice the two RMSE shares |
        |---|---|---|---|---|
        | 2026-12-16 (SPXO and SPXW) | 64 | 0 | +4.9 %, +3.2 % | 2.7 % |
        | 2026-12-18 (SPX and SPXW) | 64 | 0 | +2.4 %, +1.9 % | 2.5 % |
        | 2027-01-15 | 55 | 0 | +1.1 %, +0.5 % | 1.4 % |
        | 2027-02-19 | 51 | 1 | +0.5 %, -0.2 % | 1.3 % |
        | 2027-03-19 | 50 | 14 | +0.1 %, -0.8 % | 1.6 % |
        | 2027-04-16 | 47 | 10 | +0.0 %, -0.6 % | 2.0 % |

      - So the near pairs never cross, and the pairs beyond 100 days cross in a fifth to a
        quarter of the fits, never by 1 % of the variance. A session is 0.1 to 0.5 % of the
        variance out there; the two fits' own distance to their quotes is worth 1.3 to 2.0 %.
        The at-the-money look of 2026-12-03 without wings overstated it for the near pairs.
      - **Decided 2026-12-04 (owner) and built:** the date mix says "the smiles cross" only
        beyond what the two fits' own noise explains: a later smile more than twice the sum
        of the two RMSE shares below the earlier one (never less than the 0.1 % of before).
        On this recording that marks none of the 25. Tested on made-up smiles; not run on
        the recording through the application.
    - **A row of the chain shows the root or AM and PM** (WP-1.5): SPXO and SPXW weeklies have
      the same kind and may have the same date. A text search found no such mark in the
      mock-ups' source; the page was not looked at. **Decided 2026-12-03 (owner):** an "AM"
      mark on the rows of AM-settled expirations only, and the root in the row's details.
    - **An AM-settled option settles to the opening settlement price,** which is made from the
      opening trades of the index's members and can differ from the index's first print.
      **Decided 2026-12-03 (owner):** the assumptions of a market-implied number of an
      AM-settled expiration say so (WP-1.6).
    - **More expirations of SPX are coming,** most of them in the first week. That is one more
      reason for the demand by need: under the set of 2026-12-01 each costs about 72 pairs.

- From WP-1.5, part 1 (2026-12-04):
  - **The twelve proposals of the part's plan were decided by the owner on 2026-12-04, with the
    plan, every one as proposed** (requirements, section 3, "WP-1.5, part 1", items 1 to 12):
    the two libraries, the cut, the screen and its address, the rule of 45 days, the money as
    the forward, an opened expiration at its money, the IV of a list row, the keyboard, exactly
    the rows in view, the counts as whole numbers, `PanelHeader`, the made-up chain.
  - **Ten details changed or were added while building. Decided 2026-12-04 (owner, with the
    plan of part 2): every one as built** (the same block, "Changed or added while
    building"): the root where two rows would look the same; the
    widths and the step of the divider; four decimals for gamma, "1.23M", the size of the
    revealed columns; the row of an open expiration stated as listed; when the page states;
    the mark of the focus after a click; the empty cells as stops of the arrow keys; a table
    read again when it is older than the chain; Workbench before Status in the top bar; the
    test of the Arrow table in the browser.
  - **Two findings of the review of 2026-11-28 that this list did not hold** (the owner named
    them in the brief of the part; they are done):
    - Do not build the chain's store as the quote list is built: hold the chain in columns and
      keep a set of what changed. Done: `lib/chain/book.ts`.
    - Do not put the grid inside the `Panel` component. Done: the chain is an area of its own
      with the panel's header (`PanelHeader.svelte`).
  - **Where the mock-up differs from what is decided,** and the decisions were followed
    (`docs/mockups/project/Main.dc.html`; the mock-up is not changed): the first open
    expiration is a fixed row there; the money is the spot; the expected range has a formula of
    its own; the row of an expiration has no AM mark, no root and one IV; every open row pins at
    one place; no value is ever missing; every row has every value; colours and fonts are
    written in place; a narrow window never scrolls as a page; the bars; a scroll to the money
    once in the life of the page; the rules of a click (part 2).
  - **The owner's look, 2026-12-04, on the fake broker:** the app works well as a whole; the
    chain while the divider is dragged and the double click on the divider were found good.
    **Asked for, none urgent, none built** (requirements, the same block, "The owner's look"):
    1. The dates of the expirations in numbers, `2026-12-31`.
    2. A snap of the divider at the width the chain opens with.
    3. A margin of rows beyond the view, as a setting: on by default for Tastytrade, one more
       view on each side to start with, the amount to be found by trying. It changes "exactly
       the rows in view" (item 9 of the plan) and adds to SUB-05.
    4. Room for the IV rank beside the last price.
  - **Found and fixed while building:**
    - A strike row that stayed in the page while the range of rendered rows changed gave up its
      number of changes and took none back, so its values stood still. Found by the test on the
      made-up chain, not by the tests on the fake broker. A row takes its number once now, and
      the store counts the holders.
    - The effect that mounts the virtual list read what it wrote, ran again with every range,
      and the grid stopped telling the store where it was scrolled to. Seen as rows without
      values after the first scroll.
  - **Found, not done:**
    - **`make audit` fails, and failed before this part:** 22 advisories in `tar`, `glob` and
      `minimatch`, all inside `license-checker-rseidelsohn`, a development tool, that the list
      of exceptions does not name (the audit passed on 2026-11-28, WP-1.2); and the exception
      GHSA-3g3m-2fjr-6pw4 is no longer needed. The two new libraries add none (the audit of the
      lock before and after gives the same 14 packages).
      **Done 2026-12-04, the same session, after the part's commit (owner: drop the checker).**
      Newer versions did not cure it: npm's own packages inside the checker do not take the
      fixed `tar` 8 and `minimatch` 11, in their newest releases either, and `tar` 8 was
      under 14 days old. `backend/tools/licences.py` reads the licences from
      `frontend/package-lock.json` and holds each installed package's own `package.json` to
      it; `license-checker-rseidelsohn` left `package.json`. The lock went from 268 to 139
      packages and nothing else in it changed. `make audit` finds nothing and has no
      exception left; `make licences` passes with 139 npm packages, those of every platform.
      Before the change the lock and the checker gave the same licence for all 238 installed
      packages. Ended with it: the licence exceptions of `spdx-exceptions` and `spdx-ranges`.
      Added: the five platform binaries of `lightningcss` that the old check never saw, under
      the exception decided on 2026-11-22.
    - **The first script of the app grew from 205 to 282 kB** (measured,
      `docs/measurements.md`), and every screen loads it. The screens are not split; splitting
      them is a small change of `screens/registry.ts`.
    - **A chain of five-digit strikes with halves shows three of the four revealed columns** at
      1440 px beside a right side of 380 px (seen on the made-up chain). The fourth needs a
      wider window or a narrower right side.
    - **The legend's mark for "in the money" is faint in the dark theme,** as the shade itself
      is: both are the mock-up's colour.
    - **The address is read once for the open expirations.** Typed into the address of an open
      window, other keys of the same symbol are not taken until a reload.
    - **Firefox does not load a page from port 4190** (its list of blocked ports). A backend of
      `tools/e2e_backend.py` started by hand needs another port; the suite's own are fine.
  - **What the backend or the wire does not give** (requirements, the same block): the last
    trading instant of an expiration; an Arrow fixture written by the backend; the IV rank.
  - **Not verified:** nothing live, no real quotes. PRF-08 (part 2). Touch. A hidden page and a
    lost connection on this screen. The divider dragged by a test. The browser suite ran green
    once in full on the finished tree (138 of 138), after a run with two failures that were the
    tests' own.
  - **For WP-1.6, WP-1.7 and WP-1.8:** the right side of the workbench is an empty area of
    `screens/Workbench.svelte`, 380 px at least, that scrolls by itself. The symbol of the
    workbench is its address parameter; nothing follows the topic `selection` yet. A screen
    that scrolls by its own rules takes `PanelHeader` and not `Panel`.

- From WP-1.5, part 2, the backend half (2026-12-04 and 05):
  - **The plan of the part was decided by the owner on 2026-12-04:** four questions before it
    (the live check, three of the four notes of the look, the ticket read from its topics, the
    last trading instant for opened and near expirations), every proposal of the plan, and with
    it the ten open details of part 1 and the three on the margin of rows, each as built or as
    proposed (requirements, section 3, "WP-1.5, part 2").
  - **Twelve details changed or were added while building the backend. Decided 2026-12-05
    (owner): every one as built** (the same block, "Changed or added while building the
    backend"; two are kept with a cost that the block names): the sweep's consumer
    registered per sweep; a batch let go as a whole; the wait counted from the sending, and 30 s
    for the sending; a silent contract asked again after 10 minutes; an expiration collected
    when its sweep has ended; a later day in a summary ends the day before; the snapshot waits
    in the topic; a failed read of the last trading instant asked again; the field
    `open_interest_sweeping`; the pages counted by the API; the fake's turn; the fixture as JSON.
  - **Neither side package was started,** so nothing was taken from them. What this part
    changes for WP-1.4T is in its package text. For WP-1.4F: what the owner's dumps say on the
    open interest is in the requirements; the addendum to note B is written with the result of
    the live check.
  - **Measured on the owner's stream dumps (SPXW, seven days):** the open interest of a contract
    does not change between 09:25 and 16:15 New York, and the day id is the day's at 09:25
    (`docs/measurements.md`). When it turns in the night is not in any recording.
  - **A stated live check runs** (owner, 2026-12-04; `tools/interest_check.py`): one session
    from 2026-12-04, 16:11 New York, until 2026-12-08, 09:40; the summary of 20 contracts, asked
    again every 30 minutes. **To do when it has ended:** `--summary` on its file in
    `<data_dir>/measurements/`, the rule of the day from it (`OpenInterest._turn`), the owner's
    word on it, the addendum to note B.
  - **Found and fixed: a test helper read a chain without letting the virtual clock pass.** A
    view makes one REST read more now (the last trading instant), and the helper waited for
    ever behind it at the request limiter (`ChainRig.key`).
  - **Found, not done:**
    - **The control of the browser suite's backend cannot fix an open interest or a volume,**
      and cannot silence a summary. The fake stream can (`fixed_interest`, `fixed_volume`,
      `no_summary`).
    - **The sweep of a large expiration was not timed.** On the fake broker an expiration of SPY
      (338 contracts, two batches) was swept within a few seconds of virtual time; the feed's
      change budget (8,000 a minute) bounds a real one. To time at WP-1.9 on SPX.
    - **A view that stays open is asked for its sweep every 5 s,** which costs a look at the
      contracts of each open expiration (hundreds of look-ups). Not timed.
    - **`tools/timings.py demand` has no case with the columns shown,** so the 2 pairs a row
      of `extras` are counted by the tests alone.
  - **For WP-1.9, what to watch to judge the four figures** (the owner, 2026-12-04: good to
    start with, tuning likely). All on the Status screen once the screen half is built, and in
    the status message now:
    - *The rest of 1 s* (`rest_s`): `resting` while scrolling, and the changes of the last
      minute against their budget. A rest that is too long shows as rows that stay empty after
      a scroll has ended; one that is too short as changes near the budget while scrolling.
    - *The hold of 15 s* (`hold_s`): `taken_again` against `aged`. Many aged and few taken
      again: the hold saves little. Rows that come back empty after a short look elsewhere: it
      is too short.
    - *The bound of 1,000 held pairs:* `over_bound`. Not zero means that pairs went for the
      bound and not for their age; with the margin of rows a view lets more go at once.
    - *The hidden time of 10 s* (`hidden_s`): `pages.ended` and `pages.hidden`, with
      `taken_again` after a return. A page that comes back within the hold costs nothing; one
      that is ended while it was only covered for a moment is the sign of a time too short.
    - With them: the use per consumer (`consumers`), which names who asks what, and the health
      record's `open_interest` (sweeps, asked, unanswered, the time of the last sweep).
  - **Not verified:** nothing of this half ran on the live broker but the check's own session.
    No page shows any of it. The browser suite was run once in full against the changed
    backend: 135 of 138 passed, and the three were one test in three engines whose own filter
    took a status message for a chain's (the status names the consumer `chain` now); with the
    filter put right it passes in the three. `make properties` was not run: the part is not
    closed.

- From WP-1.5, part 2, the screen half (2026-12-05):
  - **The plan of the half was decided by the owner on 2026-12-05,** with its seven proposals,
    every one as proposed (requirements, section 3, "WP-1.5, part 2, the screen half").
  - **Twelve details changed or were added while building. Decided 2026-12-05 (owner): every
    one as built.** Three at the look: the lines that come and go stand below the grid; the
    quantity control has keys of its own; it stays open at zero and steps on into the other
    side, and the empty place beside the strike opens it at 0 (the owner's own two changes,
    built the same day). Nine after it, from the list: remove closes the control; the place of
    a held leg opens it at 0; a dash can be clicked; a stale cell with a leg has a frame; the
    IV is muted only with the whole row; the information box takes the focus; the notes of
    expirations that are not open are behind their mark; the four words of a chain that is not
    current; the file of the marks' tests. Most of the nine the look could not show. The
    wording of WB-04 with the two changes was agreed the same day.
  - **The owner's look (2026-12-05):** good, on the fake broker, in Safari and with several
    windows. The margin of rows is good for normal roots, and some lag is accepted on SPX. The
    snap of the divider feels slightly too subtle and is left until other screen sizes were
    tried.
  - **Found, the reason for the lines below the grid:** a note of an open expiration stands
    for the first seconds after the backend starts and then goes. Above the grid it moved
    every row by 27 px, and a click of the browser tests landed on another row.
  - **PRF-08 is measured, and closed by the owner on 2026-12-05 for the screen as it is
    used.** Met at 1440 by 900 in three engines. At 400 rows asked, of which 148 are drawn in a window of 1440 by 3,840, headless
    WebKit is late about once for each update; Chromium and Firefox are not. The cost is the
    drawing, not the reading (two trials). The machine was not idle. The 400 drawn rows stay
    a point to watch, and the measurement is taken again with WP-1.9. Not profiled; what could
    be tried if it is ever needed: a flush to the page once a second in place of twice, or
    drawing only the cells whose text changed in a pass of their own.
  - **Carried, by the owner's word of 2026-12-05 (the part is closed without it): the live
    check of the open interest,** until 2026-12-08, 09:40 New York. Then
    `tools/interest_check.py --summary` on its file in `<data_dir>/measurements/`, the rule of
    the day (`OpenInterest._turn`) as a proposal to the owner, the addendum to note B, and the
    row in `docs/measurements.md`. No other live call. It belongs to no package: the session
    that starts after the check has ended does it first. **With it (2026-12-05, WP-1.5R,
    part 1): the latest day per underlying, and the sweeps' share of the change budget (half,
    a setting; decided by the owner the same day).**
  - **Found, not done:**
    - **An edit of the working ticket is a function of the legs alone.** The panel of WP-1.6
      needs edits of the limit, the name and the basis through the same queue.
    - **The width that the person chose for the chain holds for every symbol.** A chain with
      longer prices then scrolls sideways until the divider is moved (seen on the made-up
      chain after SPX). Part 1's behaviour. It could be kept as columns revealed, not as px.
    - **The Subscriptions panel of the Status screen is longer than its place** with the new
      figures, and scrolls inside it. The owner found the screen good.
    - **The quantity control covers part of the neighbouring row** while it is open.
    - **The test control can silence a summary** (`/no-summary`), and no browser test uses it.
    - **The backend of the browser suite cannot be logged into with the owner's password.**
      For a look, a configuration on the fake broker with a state file of its own was written
      into the git-ignored `tmp/`. Proposed: an example of it beside `config/s3t.example.toml`.
    - **Whether the accessibility check can judge a colour made with `color-mix`** was not
      looked at. The contrast of the new tints was computed by hand and passed the check.
    - Carried from the backend half, unchanged: the sweep of a large expiration is not timed;
      `tools/timings.py demand` has no case with the columns shown.
  - **Not verified:** nothing live, no real quotes, no touch. What the fake market does not
    make (a stale quote, the broker's Greeks, a lasting note) and the answers 409, 422, 404 and
    503 were seen by the tests and in the session's screenshots of a made-up chain, not by the
    owner. The fix of the strike of a stale row was not seen. Safari itself was not measured.
  - **The runs of the closing (2026-12-05):** `make properties` passed (33 tests), `make e2e`
    passed in full (186 of 186), and `make check` passed on its second run. **Its first run
    had one failure of 2,011:** `tests/analysis/test_independence.py` (WP-1.4D), "it did not
    come in time". Nothing of the backend was changed by this half. The test passed in the two
    full runs before and after that one, 3 times by itself and 8 times at once. **Found, not
    done; a guess, not looked into:** the test opens views with the columns shown, which start
    a sweep of the open interest since the backend half, and it waits for a moment in which
    nothing of the feed is pending.

- From the review of 2026-12-05 (the code since the review of 2026-11-28: WP-1.3R to WP-1.5;
  asked for by the owner). Read by three reviewers (the probabilities; the demand by need and
  the open interest; the workbench screen), the suites run and the main findings confirmed by
  the planning session. Nothing was changed in the code. **All of it is a proposal; the fixes
  are WP-1.5R (section 4).** No fault of the architecture was found.
  - **The suites, 2026-12-05, load average 2 to 4:** `make check` passed (2,011 backend tests,
    243 of the app, generated code, licences); `make e2e` passed (186 of 186).
    **`make properties` failed, 1 of 33:** `tests/pricing/test_margin.py`,
    `test_stock_requirement_is_homogeneous_in_lots`. Three short calls (410, 500, 510) against
    200 shares at 451.26: twice the position has a maintenance requirement of 52,403.25, and
    twice the requirement is 52,423.25. It fails on every run with that example (kept in
    `backend/.hypothesis`). The ticket shows the initial requirement, which passes. The ported
    model or its ported property is wrong by 20 dollars; not looked into. **Done 2026-12-05
    (WP-1.5R, part 1; decided by the owner): the model is at fault, and it is the source's own.
    Two pairings tie on the initial requirement and differ in the maintenance; the property is
    restated and the example pinned. Below, "From WP-1.5R, part 1".**
  - **The numbers at the edges of time** (reviewer; scripts on made-up inputs):
    - **An old fit is read with today's time and its IV kept** (`pricing/surface.py`,
      `Marginal.at`; `analysis/implied.py`). The surface fits again only when a quote of its
      set changed. A short put that expires on Monday, quotes unchanged since Friday's close:
      POP 85.9 on a fresh fit, 96.9 on Sunday from Friday's fit, 85.9 when the same quotes are
      fitted anew on Sunday; CVaR -871 against -101. No mark, and the number's time is now.
      `smile_at` and `not_live` are carried and read by nothing. Run again by the planning
      session. A test pins the rule for a fit that is minutes old. **Done 2026-12-05 (decided
      by the owner): the surface fits again by age (`[surface] max_age_s = 300`), a number
      carries the time of its fit and the count of quotes that were not live, and a fit that
      could not be made again is said on the number. Tests:
      `test_on_a_closed_market_the_fit_is_made_again_by_its_age`,
      `test_an_old_fit_read_with_its_iv_kept_is_not_what_its_quotes_price`,
      `test_a_number_carries_the_time_of_its_fit_and_an_old_fit_is_said`.**
    - **A settled leg with an entered limit makes every evaluation of the ticket fail**
      (`analysis/ticket.py`, `pricing/implied.py`): the limit's adjustment is NaN and the root
      finder raises, so the window keeps the last values from before the settlement. An error
      in one model's numbers takes the prices, the Greeks and the payoff with it. Without a
      limit the market-implied numbers describe the legs that are left, with no mark on them.
      **Done 2026-12-05: reproduced (the root search raises `ValueError`); the rule of the
      evaluation, a model's error stays on its numbers; the payoff says that the limit covers a
      settled leg; without a limit the numbers are marked and say so
      (`tests/analysis/test_evaluation_rule.py`).**
    - **The replica's marks:** "CVaR below 300 dollars" is taken on the whole order and not
      per unit (-108 at quantity 1 is marked, -1,077 at quantity 10 is not); a holiday on a
      weekday and an ex-dividend date inside the life are not marked, though `tt`'s findings
      call both unchecked; with `cvar_start = "mid"` a CVaR can be NaN with no value and no
      reason, and the simulation then runs again every 30 s. **Done 2026-12-05: per unit
      (decided by the owner); an ex-dividend date inside the life marks the three numbers; no
      mid gives the reason and no run every 30 s (`tests/analysis/test_replica.py`, the last
      three tests). The holiday is not marked, and the finding does not hold there:
      `tt/FINDINGS.md` states a holiday as an ordinary weekday of the platform, seen on three
      captures, and calls only dividends unchecked.**
    - **A stock leg is not credited with its dividends,** while the distribution has them
      taken out: 100 shares and a short call across one dividend of 1.80 lose 3.7 points of POP
      and 124 dollars of expected P/L to it. A test holds the behaviour. **Done 2026-12-05
      (decided by the owner: credited): the payoff pays a stock leg the dividends that go ex up
      to a date, so the figures, the grid and the market-implied numbers have them
      (`test_a_stock_leg_is_paid_the_dividends_that_go_ex_up_to_a_date`,
      `test_a_stock_leg_is_credited_with_its_dividends_and_the_ticket_says_so`,
      `test_a_covered_call_across_a_dividend_is_not_charged_for_it`). In the tests the expected
      P/L and the CVaR rise by the whole dividend, 180 dollars for 100 shares, and the POP by 2
      to 6 points on a made-up smile; the review's 124 dollars were of its own script.**
    - **Clean:** the port equals `tt_replica.py` on 300 random tickets; the sums of the
      market-implied numbers agree with the reviewer's own integration for 13 structures; no
      input of one model in the other; a run is published for the revision it was made of;
      the refresh rule of the broker's figures.
  - **The demand by need** (reviewer; scripts on the fake broker and the virtual clock):
    - **A budget cut that comes after a smile was whole is not seen** (`analysis/surface.py`:
      `short` is computed while the set fills only; read by the planning session). With a
      budget of 70 pairs a chain page took 8 of a smile's 45 pairs; the smile stayed "whole"
      and was fitted without its put wing, with no reason. Against the rule "never a value
      from a smile without wings". **Done 2026-12-05: reproduced; the cut is judged at every
      look from the consumer's own pairs, and a reduction wakes the look
      (`test_a_cut_that_comes_after_a_smile_was_whole_takes_the_smile`,
      `test_a_view_is_told_when_a_cut_takes_its_smile`).**
    - **Whether a smile becomes whole depends on what other pages do:** the fill is judged
      from the whole feed, and any change by any consumer starts the count of quiet looks
      anew. One contract without a quote: readable after 8.5 s alone, not after 90 s beside a
      page that scrolls. A sweep of the open interest does the same. **Done 2026-12-05:
      reproduced (7.25 s alone, not within 40 s beside a scroll and a sweep); the fill is
      judged per expiration from its own pairs, on the feed's new fact `Demand.own`
      (`test_a_smile_with_a_silent_contract_is_whole_whatever_other_pages_do`,
      `tests/subs/test_feed_own.py`).**
    - **The chain learns of a new fit at its own next flush:** the first whole smile reached a
      ticket after 1.5 s on a moving market and 4.6 s on a closed one, with a fit of 0.13 s in
      a worker. The recorded 0.5 s is of the tests' pool, which fits in place. **Done
      2026-12-05: the surface tells the chain of a fit in the same turn of the loop
      (`test_a_ticket_has_its_number_when_the_fit_is_back`, on a pool that takes 0.13 s, moving
      and closed). Measured with the real pool: the part of the wait after the fit was back
      fell from 0.93 s (moving) and 3.05 s (closed) to 0.006 s (`docs/measurements.md`). The
      recorded 0.54 s was of the real pool too: the tool opens the backend with its own. What
      it lacked was the closed market and the part after the fit.**
    - **A date control does not rest when the list's row of the expiration is in view:** 271
      changes for a date moved across 16 positions in 4 s, none with the list hidden. The
      workbench shows the list beside the payoff panel. **Done 2026-12-05: reproduced (540
      changes for 16 positions); a row that turns into a smile rests again
      (`test_a_date_that_moves_over_listed_rows_asks_nothing_of_the_broker`).**
    - **The open interest.** One summary with a later day ends the kept values of every
      underlying (one latest day for the process), and an expiration that still states the
      earlier day is then swept again every 5 s without a pause: 58 sweeps and 7,994 of 8,000
      changes a minute for 5 minutes on the fake. It needs two days at one moment on the feed,
      which is not measured. A batch that was never sent (the stream away, a cut, a pause)
      marks its expiration collected for the day, against the decision that it is asked
      again; read by the planning session. **Done 2026-12-05, but the day by underlying:
      a batch that was never sent leaves its expiration waiting, and it is swept again 30 s
      later; an expiration whose sweep ended with values that are not the day's is not swept
      again within `retry_s` (reproduced: 12 sweeps in a minute;
      `test_a_batch_that_was_never_sent_is_asked_again`,
      `test_an_expiration_that_states_an_earlier_day_is_not_swept_without_a_pause`).
      Carried: the latest day per underlying, with the rule of the day, after the live check
      of 2026-12-08.**
    - **A notice that arrives while a removal is sent** leaves the pair held at the manager
      and gone at the server (a made-up stream; the fake's send cannot show it). **Done
      2026-12-05: reproduced on a made-up stream whose send waits, for a removal and for an
      addition; such a chunk's pairs are in doubt
      (`test_a_send_that_a_notice_overtook_is_in_doubt`).**
    - **The cost of a change of a view grows with the pairs the feed holds:** the grant is
      computed whole each time, 15 ms at 9,000 pairs, twice a scroll step; no single block of
      tens of milliseconds. To decide before a recorder adds standing pairs. **Measured again
      2026-12-05 (`tools/timings.py grant`): 2.3 ms at 1,240 pairs, 14.2 ms at 9,240, about
      1.5 ms for every 1,000 pairs. Not built. Proposed: decide with the package that adds
      standing pairs (requirements, section 3, "WP-1.5R, part 1").**
  - **The workbench screen** (reviewer; read, not run):
    - **The chain and the ticket have no live rule** (UI-05). A side carries the time of its
      quote and a stale mark by age (120 s); nothing says whether the value is of the current
      session of the stream. After a drop the chain's quotes look live until they are 120 s
      old; the quote list greys its rows. The wire has no field for it. Confirmed by the
      planning session: neither the chain service nor the page reads `live_since`. **Done
      2026-12-06 (WP-1.5R, part 2): the wire states receipts, and the page judges the chain,
      the price in the bar and the ticket by the rule of the quote list, in the base of the
      topic stores (`e2e/change.spec.ts`, "a side that the new session of the stream has not
      confirmed says so"; `e2e/marks.spec.ts`, "a chain whose stream is away says so";
      `lib/ticket/live.test.ts`). The ticket's states are drawn by WP-1.6.**
    - **The bounds of a view are constants in the page and settings in the backend** (120
      strikes, 8 windows, 40 rows). With `most_strikes = 60` every scroll is refused and the
      chain says "ended". A window refused as invalid is never asked again. **Done
      2026-12-06: the bounds are in the chain's head and the page states its view by them; a
      refused view mends itself once (`e2e/change.spec.ts`, "the page states its view within
      the bounds that the head states", "a view that is refused is stated again, once").**
    - **The working ticket does not look again after an await:** a store that was closed can
      open a ticket subscription that nothing ends and set the selection back; an answer can
      set the record of a ticket that is no longer followed. **Done 2026-12-06: both
      reproduced on the old module; the module reaches the routes through one guard, and every
      call is tested at its await with the store closed and with the selection moved
      (`lib/ticket/working.test.ts`, "an answer that comes after the store has moved on").**
    - **A table that is read again** leaves its rows blank until their next quote and loses
      track of which rows hold values. **A `Change` that the backend never served** (two in
      one turn of its loop) leaves rows empty. **The IV of a row can be the broker's** without
      a mark. **The quantity control closes at once** when its row was partly out of view.
      **The price in the bar is not muted** with the chain. **Done 2026-12-06, each from a
      browser test that failed on the old page: a table read again keeps its values and
      places the row that waited; a statement's windows are taken when it is named, so a
      change that was never served empties nothing; "b" on the IV from `iv_source`; the
      control compares the place of the scroll; the price is muted with the chain and by its
      own receipt (`e2e/change.spec.ts`, `e2e/clicks.spec.ts`, `e2e/marks.spec.ts`).**
    - **For the panel of WP-1.6:** the record (REST) and the evaluated ticket (the topic) are
      of different revisions for a moment and nothing says so; load and delete have no place
      in the queue of edits; a ticket of a symbol that was left is reached by no path of the
      page, and the next click makes another. **Done 2026-12-06: the store says `behind`;
      load, save, delete and the edits of the body go through the one queue; a symbol keeps
      its working ticket and the page finds it again (decision 2; `e2e/clicks.spec.ts`, "a
      symbol keeps its working ticket").**
  - **What the tests cannot show:** the pool of the service tests fits in place and every
    timer fires on a quarter of a second, so orderings never vary; the fake stream answers
    inside its send; the made-up chain of the browser tests sends every row at every tick;
    every contract of the fake answers a summary at once with one day. **Part 1 (2026-12-05)
    gave its tests a pool that takes time, a consumer on a timer of its own and a stream whose
    send waits, each where a fault needed it; the plain tools are as they were. The made-up
    chain of the browser tests is part 2's. Done 2026-12-06: it has a mode that sends only
    what changed and follows the rule of a change (`frontend/e2e/madeup.ts`, `delta`).**

- From WP-1.5R, part 1 (2026-12-05):
  - **The plan's four decisions were taken by the owner on 2026-12-05,** each as proposed: the
    fit by age, the dividends credited, the CVaR mark per unit, the margin property
    (requirements, section 3, "WP-1.5R, part 1"). **The twelve details as built were decided
    by the owner the same day, every one as built,** five of them one by one: the ticket with
    a settled leg, the mark of an ex-dividend date, which dividends a stock leg is paid, what
    an expiration says whose batch was never sent, and the bound for the mark of an old fit.
  - **Decided with them (owner, 2026-12-05):**
    - **The replica is a usable version, not a settled one.** Its rules change as `tt` gets
      new captures; a new version is ported again. **To do at some point: backtest how
      reliable the POP, the P50 and the CVaR really are over different market conditions,**
      the effect of an ex-dividend date among them (product definition, 11.2, item 5).
    - **The cost of a change of a view is not built now.** Decided with the package that adds
      standing pairs; 5 ms at 3,000 pairs is the figure to watch.
    - **The sweeps of the open interest take at most half of the change budget,** a setting,
      to start with. **Carried, not built:** with the rule of the day and the latest day per
      underlying, after the live check of 2026-12-08, as one change of the sweep.
    - **SUB-01 and PRC-08 are reworded** (the consumer's own pairs; the dividends of stock).
  - **The one failure of `tests/analysis/test_independence.py` (2026-12-05) is explained, and
    not by the surface's fill.** The test waited for a moment in which nothing of the whole
    feed was pending. Its views show the columns, so 16 expirations of SPX and AAPL are swept:
    the feed stood at 7,990 of its 8,000 changes a minute until about 95 s. A quiet moment
    first came after 72.5 s, 72.5 s and 50.5 s in three runs of a probe, against the 90 s of
    the wait; the instant moves with the state file's own thread, which the sweeps write
    through. The failure itself was not seen again. The test now waits for its own views'
    pairs, with `Demand.own`, and passed five times of five in 17 s each.
  - **Found, not done:**
    - **A sweep of the open interest of many expirations uses the whole change budget.** Two
      pages of eight windows with the columns shown: 16 sweeps, 95 s at the change budget (the
      probe above, fake broker). The quotes of a view are planned before the summaries, but
      share the 60 s window. **Decided 2026-12-05 (owner): half of the change budget at most;
      carried, above.**
    - **Sweeps go on for expirations whose views were closed:** the queue is not cut.
    - **A lasting cut keeps the surface looking every 2 s,** and fitting as often on a moving
      market: a set with cut pairs counts as filling. As before this part.
    - **An expiration whose batch was never sent says "being collected" until a view states
      it again,** also when none does. Decided as built; whether the page needs a third
      state is part 2's to propose. **Done 2026-12-06: it has a state of its own, and the
      page says "OI not collected, asked again".**
    - **The count of model failures is in no status:** the API is not changed in this part.
      **Done 2026-12-06: in the status and the health route (the wire half), and a line of
      the Status screen (the page half).**
    - **The service tests step the virtual clock while a real thread works** (the state
      file): an instant can differ from run to run. Seen in the probe above.
    - **For `backtester`:** the maintenance of `margin_model.py` hangs on the solver's choice
      between pairings of the same initial requirement (the example of the property above,
      IBKR rules). The source's own property should fail on it; not run there. Nothing was
      changed in `backtester`.
  - **Not verified:** nothing live, no real quotes, no page. The fit by age ran for a minute
    of a synthetic closed market, not over a weekend. A notice inside a send was shown on a
    made-up stream. Two days of open interest at one moment were set by hand in the test.

- From WP-1.5R, part 2, the wire half (2026-12-05 and 06):
  - **The plan's three decisions were taken by the owner on 2026-12-05, each as proposed**
    (requirements, section 3, "WP-1.5R, part 2, the wire half"). The part was cut in two at
    the wire on the owner's word of 2026-12-06, at 40 % of the session's window.
  - **Of the review's findings on the workbench screen, the backend's side is done:**
    - *The chain and the ticket have no live rule:* the wire has the receipts. The page's
      rule is the page half's.
    - *The bounds of a view:* in the chain's head. The page reads constants still.
    - *A `Change` that was never served:* the rule of a change, with a statement's number on
      every message of the chain; every change that is taken up is answered. The page does
      not number its statements yet, so it is served as before.
    - *The IV of a row can be the broker's:* the row names its source. No mark yet.
    - *The count of model failures* (part 1, found, not done): in the status and in the
      health route.
    - *An expiration whose batch was never sent says "being collected":* it has a field of
      its own. The page's words are the page half's.
    - Not touched, all of the page: a refused window that mends itself, the working ticket
      after an await, a table that is read again, the control that closes itself, the price
      in the bar, what the store needs for the panel of WP-1.6.
  - **Found, and mended: the chain view kept its waiting rows by their place.** Any change of
    what a view asks while a row waited to be sent made that mark point at another row, or at
    none: an `IndexError` would have ended the subscription as failed where the new view had
    fewer rows. Seen in a test: after two changes, three rows of ten were never sent. No
    earlier test changed a view while a row waited.
  - **Found, and mended: the price of the underlying was told only when its value changed.**
    After a drop on a market that does not move it would have stayed not live for the page.
  - **Found, a test of part 1 that fails under load:**
    `test_a_batch_that_was_never_sent_is_asked_again` read "sweeping" in the moment the day
    is set, while the sweep's values are written by the state file's thread. One run in three
    failed on the unchanged tree at a load average of 16. Its wait covers both now. The same
    kind as "the service tests step the virtual clock while a real thread works" above.
  - **Found, not done:**
    - **After every return of the stream a market-implied number is not live until the next
      fit,** about `refresh_s` (30 s), by the rule of decision 1. Read in the code, not
      measured. Proposed: a fit due at the return, which is a change of the surface's rule.
      **Carried 2026-12-06: no screen shows such a number yet. To measure and decide with the
      panel of WP-1.6.**
    - **A sweep of the open interest that no contract answered** reads as "no view asked".
      **Carried: with the rule of the day, after the live check of 2026-12-08.**
    - **An estimated leg states the time of its fit** also when that fit counted quotes that
      were not live. **Decided 2026-12-06 (owner): as built. The store names such a leg as
      estimated.**
    - **The fake has a market that does not move only by its start time,** so the browser
      suite's backend cannot be given one while it runs. Rows that are not sent again are to
      be tested on the made-up chain. **Done 2026-12-06 so: `e2e/change.spec.ts`.**
    - **The count of model failures is of the process:** a test that reads it cannot expect
      0, since other tests make models fail.
  - **Five details as built are to be decided** with the page half (requirements, the same
    block). **Decided 2026-12-06 (owner): each as built; the count of model failures is shown
    in the Status screen.**
  - **The runs of the half (2026-12-06, load average 1.6 to 3.3):** `make check` passed (2,060
    backend tests, 243 of the app, generated code, licences); `make properties` passed (33
    tests); `make e2e` passed 183 of 186, and the three that failed were one test in three
    engines, which counted the columns and entries of the Arrow table (32 and 37; now 35 and
    44). Its counts were put right and it passed in the three engines by itself; the full
    suite was not run again after that. Each of the three was run once, not twice: the part
    is not closed.
  - **Not verified:** nothing live, no real quotes. The page reads none of the new fields. A
    change that is overtaken was forced on a socket of the tests. The chain's flush with the
    new columns was not timed.

- From WP-1.5R, part 2, the page half (2026-12-06):
  - **Decided by the owner with its plan:** the five details as built of the wire half, each
    as built; the count of model failures shown; the lost snapshot mended in this half
    (requirements, section 3, "WP-1.5R, part 2, the page half").
  - **Found, and mended: a `Change` could take the place of the snapshot of a new day or a
    relisting** (the wire half's backend; found by the design check of the plan). Reproduced
    in a test; one line in `ChainView._resolve`. Not seen on a running backend.
  - **Found, and mended: a table that was older than the chain was read again only when the
    next message came.** On a market that does not move none comes. A timer looks again.
  - **Found, and mended: the made-up chain of the browser suite stated one constant receipt,**
    older than every session of the stream. It takes `live_since_us` from the real backend's
    status now.
  - **The owner's look (2026-12-06):** found good. The stale tint of the light theme was made
    stronger on the owner's remark (10 % to 22 %; the contrast computed by hand).
  - **Found, not done:**
    - **Enter on the quantity of a row that was scrolled out of view** opens the control at a
      place out of view. A click brings its row into view first; the key does not.
    - **The whole chain is muted by the colour of its text alone.** The word in its header is
      the clear sign. To look at again with the panels (WP-1.6), which get the same rule.
    - **After a delete the symbol's next newest working ticket is followed,** which can be a
      ticket orphaned before this part. Decided as built (owner, 2026-12-06); it shows only
      when WP-1.6 builds the delete.
    - **The suite's backend and the look's backend log each other out in one browser,** it
      seems: a browser keeps one set of cookies for an address across its ports. Not
      confirmed. A private window for one of them avoids it.
    - **`tools/e2e_backend.py` has no option for a password.** The owner asked for one at the
      look and then used the suite's constant. Proposed with the example configuration of
      the look (above, "The backend of the browser suite cannot be logged into").
    - Carried, unchanged: the quantity control covers part of the neighbouring row; the
      width that the person chose for the chain holds for every symbol.
  - **The eleven details as built were decided by the owner on 2026-12-06, every one as
    built** (requirements, the same block).
  - **The runs of the close (2026-12-06):** `make check` passed twice in a row (2,061
    backend tests and 327 of the app, generated code, licences; load average 1.3 to 2.2),
    `make properties` passed twice (33 tests; 1.9 to 2.2), `make e2e` passed in full (216 of
    216 in the three engines; 2.1 to 2.8). `make prf08` once (1.0 to 2.7, not idle): as on
    2026-12-05, but one late frame in Firefox at 1440 by 900 (`docs/measurements.md`). Before
    the look the suites had passed once each on the tree of that moment.
  - **Not verified:** nothing live, no real quotes, no touch, not Safari itself. The ticket's
    live rule and the jobs load, save and delete are read by no screen yet. Decision 2 has no
    test that failed first: it is a new rule. The word "ended" after a second refusal was
    seen by the test, not in a screenshot.

- From WP-1.4T (2026-12-06):
  - **The plan was approved by the owner on 2026-12-06,** with the market, the six tickets, the
    list of quantities and the convention each rests on, seven of them marked as not settled by
    the documents.
  - **Built:** the generator, its frozen output, the rig and 79 tests (requirements, section 3,
    "WP-1.4T", which has the market, the tolerances with their reasons, and what the five
    injected errors made fail). The generator was written and frozen before any of the
    application's numerics was read; the search agents of the planning were told to leave
    formulas out, and two rules came back from them all the same (the dividend step in whole
    days, the time to a dividend in whole days over 365), which the plan named.
  - **What agreed from the start:** everything in the list of the requirements' block but the
    four below. The
    IV of every contract agrees to 6e-12 and its Greeks to a relative 1e-10 once the
    contract's own instant and forward are read; the fit comes back to the given smile to
    1e-9 in IV; POP, CVaR, below and touch agree within 1e-5 percentage points and 1e-3
    dollars, which is what the fit and the reading of the frozen values allow; the
    payoff figures to 1e-11 dollars; the stock's dividend is credited in the payoff, the grid
    and the market-implied numbers; a number of a fit half a day old is read with the IV kept
    and the time of now, and says so; the model's value of a leg without a bid is the smile's.
  - **Four differences were found, and decided by the owner on 2026-12-06.** Neither side was
    changed before the decision (requirements, the same block, with both numbers of each).
    1. *The at-the-money IV of an expiration that no ticket uses:* the reference 16.99 % (the
       smile at the forward), the application 16.84 % (the strike nearest the forward).
       **Decided: the application's.** The reference states both.
    2. *The expected P/L:* the reference 0.00 dollars for a ticket entered at the smile's own
       value (the discounted value of the payoff against the entry), the application -6.36
       (the mean of the P/L at the expiration). **Decided: the application's.** The other
       reading is out of the reference.
    3. *The forward of an index at a date before its first expiration,* on a curve that is not
       flat: 23.493 % against 23.477 % below 2450. **Decided: the reference was wrong.** Its
       generator takes the market's own forward now, and the application agrees.
    4. *The dollars at stake of a short call that is out of the money:* the reference 55.00,
       the application none. **Decided: none.**
    After the decisions the frozen file changed in these places and in no other. No test is
    marked any more.
  - **The eight details as built were decided by the owner on 2026-12-06, every one as built**
    (requirements, the same block). With the sixth, two conventions that only docstrings
    stated are requirements now: how the rate curve is read, and the time to a dividend
    (requirements, section 4.5).
  - **Found, not done:**
    - **After the instant of the reference the made-up market is not consistent with itself:**
      the quotes stand while the discount factor moves. Three tolerances come from that, each
      computed (the forward as a range, a calendar's payoff, a probability at a date). A
      reference that moved its quotes with the clock would not need them; the fake's
      `fixed_quotes` are constants.
    - **The chain states no instant for a contract's values.** The tests read it from the
      chain's book. On the wire a value can only be compared over the 36 s it can be of.
    - **The expected P/L of the put spread T1 is marked `estimated`** with the note that 9.2 %
      of the probability lies beyond the fitted strikes "where the P/L still changes with the
      price". A put spread's P/L is flat there. Seen, not looked into.
      **Looked into on 2026-12-06 (the planning session): a fault of the application, small.**
      `pricing/implied.py`, `part`, calls a piece of the line sloped when its slope is not
      exactly zero (`b != 0.0`), and the slope of a flat piece is a quotient of two computed
      P/L values. Of 4,000 flat pieces of 2,000 made-up put spreads, 576 had a slope that was
      not zero, 1.1e-13 at most (a one-off script on `pnl_grid`). So the expected P/L, and by
      the same test the CVaR's note, of a defined-risk ticket is marked `estimated` about one
      time in four when probability lies beyond the fitted strikes. Not fixed. Proposed: a
      slope counts when it moves the P/L by more than a cent over the fitted range; with the
      session that does the open interest's rule of the day, since both are backend fixes.
    - **A ticket on a stock has its first Greeks on the model forward,** for the seconds
      before the first fit: 1e-7 of a delta away from those on the parity forward here.
    - **The fake stream's `no_bid` is undone by a fixed quote of the same contract:** the fixed
      prices are written after it. The test gives a bid of zero.
  - **Not verified:** nothing live, no real quotes. The quotes lie exactly on a smile of the
    fit's own family, and the stock's are European prices. The rounding of a dividend step, a
    declared dividend, earnings, the platform replica and buying power are not in the market.
    No page was looked at.

- From WP-1.6 (2026-12-06 and 07):
  - **Decided by the owner:** the plan on 2026-12-06, with the three texts that the backend does
    not make carried (below); at two looks on 2026-12-07, thirteen decisions, each built the same
    day (requirements, section 3, "WP-1.6"). The seven details as built were decided after the
    close the same day, six as built and one changed (Save keeps its word, a green line says it
    is saved); with them three small changes, built and tested in a second commit: no Auto
    button and "DTE:" in its place, the probabilities' caption shorter, "e" raised beside the
    name. The owner tried the panels in Safari: everything worked. **The tinted marks and
    coloured edges in place of coloured text are the way for every screen** (UI-06).
  - **What the documents addressed to WP-1.6, and what became of it:**
    - The panels, the store's one queue, which ticket, the quantity control as a pop-up, a held
      leg entered in the panel, the word to the user, nothing that comes and goes above what is
      clicked, no bound of the page's own, browser tests from no ticket, `behind`, the live states,
      `Ticket.dividend`, `fit_at_us` and `not_live`: **built**.
    - WB-08's dates (From WP-1.2, WP-1.3): **built,** from the chain's list.
    - The mock-up's older logic (From WP-1.3): **not changed or published** (owner, 2026-12-06);
      the screen follows the decisions, and the differences were listed in the plan of the
      package: the name row below the header, prices per unit, the signed limit, the backend's
      names, dates in numbers, the two models with their own numbers, the marks, events and
      assignment, held legs by a form, an information icon in the ticket, Clear that empties.
    - The replica's and the market-implied model's entries, the switch, the expected P/L apart
      and never an edge, `ticket.assignment` (From WP-1.4, parts 1 and 2): **built**.
    - **Three texts that the backend does not make** (From WP-1.4, part 2; From WP-1.4G): the
      AM-settled assumption and `unreliable` mark, the forward biased low beyond a year, a number
      on quotes that no longer trade. **Carried (owner, 2026-12-06) to the backend session,**
      with the slope fault below and the rule of the day. The panel shows them when they come.
    - The chain muted by the colour of its text alone (From WP-1.5R, the page half): the panels
      mute by colour and by the stale tint, with a word in their header. The chain was looked at
      beside them and **not changed**; to propose with the session on the use of screen space.
    - After a delete the next newest working ticket was followed (the same block): **overtaken**,
      the page deletes no working ticket since Clear empties it (owner, 2026-12-07).
    - The expected P/L and the CVaR of a defined-risk ticket sometimes `estimated` without cause
      (From WP-1.4T): **shown as sent;** seen on a condor in WebKit. Still the backend's.
    - The quantity control covers part of the neighbouring row (From WP-1.5, part 2): unchanged.
  - **A fit due at the return of the stream: agreed (owner, 2026-12-07), for the backend
    session.** Measured: a market-implied number is not live for 0.8 to 28.7 s after the
    stream's return, median 17.8 s, on the fake broker (`docs/measurements.md`, `make notlive`):
    the rest of the 30 s cycle of `refresh_s`. To build: at the start of a session of the stream,
    a smile's fit is due as soon as its own pairs (`Demand.own`) are confirmed by the session, not
    at the next turn. Where: `s3t.analysis.surface`, `_look` and `_judge`, from the stream's state
    (`market/state.py`, where `live_since` is set). The measurement is taken again after it with
    the same tool.
  - **For the backend session** (it also has the open interest's rule of the day, after the live
    check of 2026-12-08): the three texts above; the slope of a flat piece (From WP-1.4T); the
    fit due at the return.
  - **Wanted by the owner, each for a session of its own (2026-12-07):**
    - **Legs at zero and legs left out:** the package WP-1.6Z (section 4).
    - **Beta-weighted figures:** beta-weighted delta, gamma, theta and vega, and if there is room
      beta-weighted risk. Shown without new room: a click on a box switches it between the raw
      and the beta-weighted figure, and max loss doubles as beta-weighted risk. The formulas, the
      beta's source and its index are to be found in that session; the backend gives the figures.
    - **The use of screen space:** vertical space especially; the ticket is good for a first
      version.
    - **The expected P/L:** how it is shown and named needs thought.
    - **The two models together:** a way to combine market-implied and the replica on the
      screen.
  - **Found while building:** the semantic colours as text miss 4.5:1 on the light theme's panel
    (requirements, the same block, detail 1); the browser reports a 422 as an error of its
    console; the fake's stream waits 15 s after a failed attempt; a page takes one route of its
    WebSocket.
  - **Seen at the looks:** the word "held" did not fit beside an option's date; **it is gone
    (owner, 2026-12-07), and the dashed line of the quantity marks a held leg alone,** explained in
    the ticket's information box (a third commit). Left as it is: the fake market after its close has far puts
    without a bid, which then are estimated, and a ticket of them shows large model values.
  - **The runs of the close (2026-12-07):** `make check` passed twice (2,140 backend tests and 379
    of the app each time; load average 9.9 at the start of the first, the machine busy, and 2.1
    at the second), `make properties` passed twice (33 tests; 2.3 and 1.9), `make e2e` passed in
    full (270 of 270 in the three engines; 1.8 to 2.6). **The second commit** (the owner's
    decisions on the details and three small changes, the same day): `make check` passed once
    (2,140 and 379; load average 2.4), the ticket's and the accessibility browser tests passed in
    the three engines (90 of 90; 3.2 to 5.9); `make properties` and the rest of `make e2e` were
    not run again: nothing they test changed.
  - **Not verified:** nothing live, no real quotes, no touch. Safari itself was tried by the owner
    (2026-12-07), not by a test. The panels' cost to the chain's frames (PRF-08) is not measured;
    again with WP-1.9.

- From the backend session, first half (2026-12-08):
  - **The plan was approved by the owner on 2026-12-08, every proposal in it as proposed**
    (requirements, section 3, "The backend session, first half"): the threshold of a slope, the
    wording of the four texts (without the basis points; the time in New York), American exercise
    as the condition of the biased forward, the rule of a fit at the return in the words of the
    module, the whole set waited for, the gate of the pool. It belongs to no package; the status
    table has no row of it. The open interest is the other half.
  - **Built:** the slope of a flat piece (`s3t.pricing.implied`, `part`); the AM-settled assumption
    and the forward biased low (`s3t.analysis.implied`), the replica's AM mark
    (`s3t.analysis.replica`), the note on quotes that no longer trade (`s3t.analysis.ticket`), the
    chain's instant for a ticket's leg and the ticket evaluated again at it (`s3t.analysis.chain`,
    `s3t.analysis.tickets`); the fit due at the return, its gate, and the receipts of a turn
    (`s3t.analysis.surface`). The wire and the page are not changed; `s3t.pricing.tastytrade_replica`
    is not touched. Each fix from a test that failed for the reason found.
  - **What the items addressed to the session became:**
    - The expected P/L and the CVaR of a defined-risk ticket marked without cause (From WP-1.4T;
      From WP-1.6): **mended.** T1 has no mark now; a property of vertical spreads on the
      application's own payoff line holds it, and failed under the old rule.
    - The three texts (From WP-1.6, From WP-1.4, part 2, From WP-1.4G): **built.** The panel shows
      what comes; no page was looked at.
    - A fit due at the return of the stream (From WP-1.6): **built. Measured: a number is not live
      for 0.77 to 0.78 s after a return (median 0.78 s; before 0.8 to 28.7 s, median 17.8 s),** on
      the fake broker, `make notlive`, load 1.2 to 1.8 (`docs/measurements.md`).
  - **Seven details as built, decided by the owner on 2026-12-08, every one as built**
    (requirements, the same block): a turn judges a change by the receipts the last fit took; the
    quiet looks of the wait count once a quote is confirmed; the wait lasts one turn at most; the
    judging of a look is a step of `loop_ms_max`; the functions that say the note; the measure of
    the test of PRF-05; a column at a date carries none of the three texts.
  - **Found:**
    - **The turn after the fit at the return fitted the same quotes again** on a market that does
      not move: the flush that carried the last quotes sent again reached the surface after the fit
      had taken them. Mended with detail 1. Its test shows it when it runs alone (four runs of
      four), not always in a run of the whole file: when the flush comes varies with the store's
      threads.
    - **After a return the feed sends the set again at its own pace,** about 133 pairs a second
      (`[subscriptions] changes_per_minute` less the reserve). Three underlyings of 1,730 pairs
      were back after some 13 s on the fake; at a day's demand of about 2,200 pairs that is some
      16 s before every number is live, and the surface cannot shorten it. The views' pairs go
      first already (the highest class first). **Decided 2026-12-08 (owner), after the close:** a
      refill after a steady session (at least 60 s) goes at 1,000 changes a second, after a shorter
      one at 150; the cap of 8,000 in any minute holds (requirements, the same block). Not built.
    - **The returns of `make notlive` took 0.7 to 24.6 s** (before 0.15 to 1.2 s): the client waits
      between attempts until a session has lasted 30 s, and the drops now come sooner after one
      another, since the number is live within a second. Outside the figure.
    - **Without the alarm the note on quotes that no longer trade came at the next turn of the
      surface,** which tells the ticket at every fit (5 s in the test, 30 by default).
    - **The fake sends a minute's worth of quotes again in one step of 80 ms** after a return with a
      large change budget. The fake is not in the backend's process in production; the test of
      PRF-05 leaves its steps out.
  - **Left as the brief said:** the 422 in the browser's console, the chain's muted text and the
    estimated far puts of the fake after its close stay as "From WP-1.6" has them.
  - **For WP-1.6Z:** the note on quotes that no longer trade reads the expirations of every leg of the
    record (`stopped_of`): a leg kept at zero or left out still names its expiration there, unless
    the package gives it the legs that are evaluated. The note comes last among a number's notes,
    after the model's own; the replica's AM mark comes with its other marks of what was not checked
    (`Gathered.unchecked`).
  - **For WP-1.7:** a column of P(below) at an expiration carries the AM-settled and the biased
    forward assumptions (market-implied), the replica's AM mark, and the note on quotes that no
    longer trade; a column at a date carries none of them, since the decisions name an expiration.
    After a return the market-implied figures are live again within a second on the fake, or when
    the set has been sent again, where much is watched.
  - **The runs of the close (2026-12-08):** `make check` passed twice (2,154 backend tests, 2,140
    before, in 324 and 327 s; 379 of the app; load average 1.4 and 1.3 at their starts),
    `make properties` passed twice (34 tests, 33 before; 1.7 and 1.9), `make e2e` passed in full
    (270 of 270 in the three engines, 7.3 minutes; 2.0 at the start, 2.8 at the end). No browser
    test failed on a new text.
  - **For the second half of the backend session:** the faster refill as decided, in
    `s3t.broker.limits.ChangePacer` and the feed, together with the sweeps of the open interest at
    half of the change budget, so that the pacer is changed once; a stated live check of the
    faster rate with it, when the owner allows it. After it `make notlive` is taken again.
  - **Not verified:** nothing live, no real quotes, no page looked at. The pace of the resend was not
    seen live. `make notlive` ran once, on a machine that was not wholly idle.
- From the backend session, second half (2026-12-08):
  - **The plan was approved by the owner on 2026-12-08, every proposal in it as proposed**
    (requirements, section 3, "The backend session, second half"): the rule of the day and SUB-06's
    new first sentence; a value between the day's turn and the figure's as the figure of the day
    before; no latest day, the rule's clock for every underlying; a sweep without an answer said as
    an unsent one; the sweeps' share as a reserve; the rate after an error at the fast rate; the
    shape of the live check. It belongs to no package; the status table has no row of it. Cut at A
    (the open interest), with the owner's word before B (the change budget) after the context was
    looked at (366.8k of 1M after A).
  - **What the live check says** (`tools/interest_check.py --summary`; `docs/measurements.md`; note
    B, the addendum of 2026-12-08): the summary turns its day before its figure. SPXW states the
    next trading day from 20:05 New York the evening before, SPY from 03:00; both figures turn at
    06:30, pushed. 600 events between the two turns carried the new day with the figure of before,
    none another. Nothing turned on Friday evening or Saturday. The session was lost every evening
    at about 19:08.
  - **A, built** (requirements, the same block): the fake's summary turns as measured, and the
    browser suite's control can fix the day it states (`POST /summary-day`); the rule of the day,
    07:45 New York (`[interest] turn`), each value of its figure's day, the process-wide latest day
    gone; a sweep that no contract answered says "OI not collected, asked again" and is asked again
    after `retry_s`; the comment of `open_interest_unsent` in `chain.proto` (`make gen`); the
    summary of the check by root. Each fix from a test that failed for the reason found: five
    service tests and a browser test that read "OI of 2026-11-23" where the figure was of 2026-11-20.
    The wire's fields and the page are not changed; the health record's `open_interest.day` is a
    date always ("the day the figures are of now").
  - **Found:**
    - **The fake's summary could never turn in the night:** it was made from the instant held inside
      the session. It takes the instant itself now.
    - **The decision on the refill quotes 14.0 and 14.7 s "live on 2026-12-01"** for a refill at 150
      a second; the measurements have them on 2026-11-27 with 2,008 pairs (15.9 and 16.1 s on
      2026-11-30 with 2,211). Said in the new block, not changed in the decision.
    - **The configuration is strict:** a time is written as a TOML time (`turn = 07:45:00`), not
      as text.
  - **For WP-1.8:** the mark "collect open interest" starts a sweep that collects the day's figures
    from 07:45 New York on a trading day; one that runs before collects the day before's, and is
    collected again after the turn. It takes the sweeps' share of the change budget (B).
  - **For WP-1.9, on a trading day:** the head of an opened expiration says the day before until
    07:45 and the day after it, also where the summary states the new day from 20:05 or 03:00; a
    view open over 07:45 sweeps again within 5 s; the time of an SPX expiration's sweep. What the
    rule assumes is to be looked at where a day offers it: a stock's options, a half day, a
    holiday, the day of expiry, a futures option. In summer time (from 2027-03-14) whether the
    figure still turns at 06:30 New York; then 07:45 can become 07:00.
  - **For R3:** the background sweep of the marked underlyings and the daily snapshot (VOL-09) read
    the open interest by the same rule: after 07:45 New York for the day's figures. A background
    sweep gets a share of the change budget as the sweep of an opened expiration does
    (`Feed.consumer(..., share=)`); whether it shares the half or has its own is for R3.
  - **A was committed on the owner's word (2026-12-09, `af92d5a`)** after `make check` passed once
    (2,166 backend tests, 379 of the app; load average 6.9 at the start, 9.7 at the end).
  - **B, built 2026-12-09** (requirements, the same block): the refill at 1,000 a second after a
    session of 60 s or more, at 150 after a shorter one and in the first session; the minute's cap
    over every session; a rate error ends the fast rate for 600 s and halves the ordinary one; a
    consumer's share of the change budget, the sweep's half, a reserve, its pairs planned after the
    others of their class and passed by the next chunk when its share is used. Tests written first;
    six of the eight of the feed failed on the code before, the other two hold what held already.
  - **Found in B:**
    - **The pacer lost 0.01 s a chunk to rounding:** a chunk that had waited the exact time for
      its tokens found a hair less and waited again; about 148 a second for 150, 909 for 1,000.
      Mended with a tolerance. It moved a test of the surface that had read the feed's whole
      pending at a fill and found 0 by the timing; it reads the set's own pairs now (said in the
      test, with the probe that showed it).
    - **The feed's tests need a ticking stream for a minute of virtual time:** without it the
      session is taken for stalled after 60 s, and a return comes that the test did not make.
    - **The test of PRF-05 does not see the fast refill** (its session before the drop is under
      60 s). A probe after a steady session: the backend's longest step 3.6 ms at 1,000 a second,
      the fake's 44.3 ms; the fake's 80 ms after a return comes in the test as it is (84.5 ms),
      not from the rate (`docs/measurements.md`).
    - **`tools/live_day.py` on the fake broker** (2026-12-08, 18:07 New York, one drop at +2
      minutes): the first fill of 2,211 pairs in 14.11 s, the refill in 2.12 s, 1,043 a second, no
      rate error. The fake refuses only beyond 10,000 a minute: whether the live server takes 1,000
      a second is what the live check is for.
  - **C:** `make notlive` again after B: a number is not live for 0.762 to 0.773 s (median 0.768 s;
    before 0.77 to 0.78 s); the returns 0.33 to 24.8 s (before 0.7 to 24.6 s), the client's waits.
    No change, as expected: its drops come 0 to 30 s apart, so most refills there follow a short
    session (`docs/measurements.md`; load 2.2 to 3.9, not idle). **The stated live check of the
    faster rate, run by the owner on 2026-12-09** (09:49 to 10:04 New York, 2,211 pairs, one
    forced drop after about five minutes; load 1.1): the refill took 2.14 s, 1,034 a second,
    everything sent again 3.38 s after the drop, the first data after 1.37 s; no "rate is too
    high". At 150 a second the same demand took 15.9 and 16.1 s (2026-11-30). It was added to the
    documents after the commit of B and C.
  - **For WP-1.9, from B:** a forced drop on a trading day (`tools/day_run.sh --now -- --drops`)
    now writes the refill's own time and pace, and the rate errors of the drop. Measured once on
    2026-12-09 (2,211 pairs in 2.14 s, no rate error); not measured: a refill near the minute's cap,
    two refills close together, a drop at the open (the check of the open interest saw two at
    09:30 on 2026-12-07). The Status
    screen's "Changes, last minute" shows the refill as before; the sweeps' share used and the
    pacer's rate are not on any screen (proposed for later, not decided).
  - **The runs of the close (2026-12-09):** `make check` passed twice (2,180 backend tests, 2,166
    after A; 379 of the app; 336 and 336 s; load average 3.2 and 2.6 at their starts),
    `make properties` passed twice (34 tests; 2.7 and 3.0), `make e2e` passed in full (273 of 273
    in the three engines, 7.3 minutes; 2.8 at the start, 3.0 at the end). Not an idle machine.
  - **Not verified (the half):** on the live broker only the check of 2026-12-04 to 08 and the one
    refill of 2026-12-09; no page looked at (the browser test read the head's text). The rule's
    assumptions (a holiday, a half day, the day of expiry, a stock, a thin name, a futures option,
    summer time) are assumptions. The share was seen on the fake broker's virtual clock only.

- From WP-1.6Z (2026-12-09 and 10):
  - **Decided by the owner on 2026-12-09, with the plan: eight decisions** (requirements, section
    3, "WP-1.6Z"), two not as proposed: the feed is asked for a leg that does not count as for any
    leg, the smile of its expiration too (the proposal was its own contract alone); a ticket in
    which nothing counts can be saved (the proposal was to refuse it). The other six as proposed:
    two facts and one rule, the control in the quantity pop-up, remove and Clear, the chain's
    muted mark and a click that steps, the bound of the record, Save keeps them.
  - **The 14 details as built were decided by the owner on 2026-12-10: every one as built, but
    one changed** (requirements, the same block): the line beneath the legs says the number of
    legs and the legs out of view at once, where it said the one or the other. Built the same
    day. **Decided as built with them,** though it differs from the starting prompt: the test of
    a state file of before keeps the rows of the two ticket tables as the service of 2026-12-09
    stored them, not a state file, since a committed SQLite file fails the repository's guard
    (GEN-07, `tests/test_repo.py`).
  - **What the documents addressed to WP-1.6Z, and what became of it:**
    - The row that lives only while its control is open (requirements, "WP-1.6", decision 1; the
      package text): **gone.** `drawn` and `Place` are out, and nothing stands beside the new
      state.
    - `stopped_of` reads the expirations of every leg of the record (From the backend session,
      first half): **mended.** It reads the legs that count, as every figure does; a property
      holds it.
    - A fit due at the return, the rule of the day, the texts: not this package's.
  - **Found, and not repaired:**
    - **The place of the legs is a fault of accessibility once it scrolls.** With more than four
      legs the scrolling area inside the table of the legs becomes a stop of the Tab key
      (`lib/scrollable.ts`), and axe then reports `aria-required-children` (critical) on the
      table. Seen in Chromium on both themes when a fifth leg was put into the accessibility test
      of the ticket. That test had four legs since WP-1.6, and "legs that do not fit" is tested
      without axe, so it was not seen before. The markup is as WP-1.6 left it; it was not run at
      the commit before. The test keeps four rows.
    - **Any edit asks the replica's simulation again,** also one that changes no leg that counts
      (a step of a left-out leg, the flag of a leg at zero): P50 and CVaR say "not computed yet"
      until the run. A rename did that before; switching a leg out and in does it more often. The
      run is keyed by the revision (`s3t.analysis.tickets`, `_simulate`).
    - **`save` pairs the ticket's body with the snapshot of the last evaluation.** After an edit
      whose evaluation failed, the snapshot's legs are of the revision before. Read in the code,
      not seen.
    - **Out of date:** the header of `s3t/analysis/tickets.py` and item 5 of "The ticket package"
      still say that a shown ticket holds "one window of one strike per option leg" (since
      WP-1.4D it asks its own contracts); the header of `TicketPanel.svelte` says five rows where
      there are four.
    - **A ticket in which no leg counts says "the ticket has no payoff yet"** on its numbers, as
      an empty ticket does. "Yet" reads oddly there.
    - **The dashed edge of a held quantity in the chain** stands about 1.4:1 from the panel
      (computed from the colours, not measured in a browser): weak as the only sign of a held leg.
    - **The quantity control still covers part of the neighbouring row** (carried from WP-1.5,
      part 2); with one button more it is a little wider.
    - **The plan's reason for proposal c was wrong:** the cr and db of a leg's row are muted text,
      not a tinted mark. The proposal was built for another reason (detail 1).
    - **A strike of zero is asked of a smile.** Seen once, as three warnings of numpy in the first
      run of `make properties` at the close: `Slice` took the logarithm of a strike of 0
      (`s3t/pricing/surface.py`, line 219), and the SVI formula then gave values that are no
      numbers (`svi.py`, line 67), in a market-implied number of a drawn ticket. The property
      held: the ticket with the legs that do not count and the one without gave the same. The
      drawn input was not kept. A level at a price of zero is the likely cause (a breakeven at 0
      of a ticket with shares); what the number then says was not looked at.
  - **For the owner's look:** the icon of the control (a circle with a stroke); "0 legs, 3 not
    counted" where nothing counts; a buy and a sell in the chain leave a "0" that is removed by
    the control; "+ Stock" on shares that are left out. **The owner closed the look on
    2026-12-10** and asked for nothing more; what the owner saw of these four was not said.
  - **`CLAUDE.md` has the rule since 2026-12-10** (the owner's word): the figures of a ticket are
    of the legs that count, and one place on each side says whether a leg counts.
  - **The split point** (after the backend and the wire, 2026-12-09): `make check` passed (2,209
    backend tests, 2,154 before; 380 of the app; load average 2.3 at its start), after a first run
    that stopped at two type errors in the new tests. The session went on with the page on its own
    guess of the context, 35 to 40 %; the owner was not asked to stop.
  - **The runs of the close (2026-12-10, the machine not idle):** `make check` passed twice (2,209
    backend tests in 362 and 354 s, 391 of the app, 379 before; load average 2.1 and 1.8 at their
    starts), `make properties` passed twice (40 tests, 34 before, in 24 and 25 s; 2.3 and 2.3),
    `make e2e` passed in full (279 of 279 in the three engines, 273 before, 8.5 minutes; 2.3 at
    its start, 2.9 at its end). No measurement was taken: `docs/measurements.md` is not changed.
    **After the owner's change of the line beneath the legs (2026-12-10):** the page's type check,
    its 391 unit tests and the formatting passed, and the five browser tests that read that line
    or the rows passed in the three engines (18 of 18; load average 1.9 to 2.8). `make check`,
    `make properties` and the rest of `make e2e` were not run again: nothing of the backend and
    no other test changed.
  - **Not verified:** nothing live, no real quotes, no touch. Safari itself was not tried. The
    equality under a subscription budget that cuts is not shown, and does not hold for the chain's
    note of cut quotes (requirements, "What follows"). A build before this package was not run on
    a body with such a leg. The colours of the grey rows are held by the accessibility tests in
    headless engines, not judged by eye beyond the session's screenshots.
- From the coordinating session's check after WP-1.6Z (2026-12-10):
  - **`make check` passed** (2,209 backend tests, 391 of the app; load average 1.2 at its start).
  - **`make properties` fails, and will fail in every session on this machine until the fault is
    mended:** the profile keeps its database, so the example repeats. The test is
    `test_the_numbers_keep_their_order` (`tests/pricing/test_implied.py`), the input the case
    `between`, a bought call at 412, a bought put at 464 and a bought call at 309, the entry
    0.9664808416212433, no shares. Seen twice, 2026-12-10, load average 2.3.
  - **The fault is in `cvar` of `s3t.pricing.implied`, and it is old.** The line of that ticket is
    flat between 309 and 412, and the P/L at the two ends differs by a rounding
    (15499.033519158378 and 15499.03351915838). At a tail of 40 % the level falls between the
    two: the function returns a mean of 18,496.32 for the worst outcomes with a level of
    15,499.03, and the mean of every outcome is 16,778.86. A mean of the worst outcomes cannot
    lie above their level. The tails of 5 % and 20 % give 15,499.03, which is right. The code of
    2026-12-08 before the backend session (`aeba803`) gives the same numbers: the session's
    change of the slope did not make it, and does not mend it. It is the same kind of fault: a
    flat piece that is not flat to the last digit.
  - **It reaches the application's own tail of 5 %, rarely.** Of 6,000 made-up tickets of two to
    four legs on the test's four marginals, 680 had two values of the line a rounding apart, and
    3 had a CVaR at 5 % above its level, the worst by 20 % of the line's largest value (a one-off
    script, computed, not kept). So a market-implied CVaR on a screen can be wrong by much, about
    once in 2,000 such tickets.
  - **Not fixed: the coordinating session builds nothing.** Proposed: a small backend session
    before WP-1.7, since no package can close while `make properties` fails. In it the values of
    the line that lie a rounding apart become one level, by a rule in the words of the slope's
    (requirements, section 3, "The backend session, first half"); the input above is pinned with
    `@example`; a test holds that the mean of the worst outcomes is not above their level.
    Proposed with it, since WP-1.7 shows both: the strike of zero that is asked of a smile (From
    WP-1.6Z). `Smile._k` takes the logarithm of the strike over the forward without a guard, and
    `_at_levels` of `s3t.analysis.implied` asks the smile for `below` and for the IV of the touch
    at every breakeven as it comes, also one at a price of 0 (read in the code; what a number
    then says was not computed). **Corrected the same day:** this block first said that the
    route of `below` takes a lowest price of 0. It does not: `check_below` refuses a range that
    does not rise from above zero. The way to a strike of 0 is a level, not the route.
- From the backend fix session (2026-12-10): the CVaR of a line with a flat piece, and a level
  at a price of zero. It belongs to no package and changed the backend alone. The six decisions
  are in the requirements, section 3, "The backend fix session"; the owner approved the plan
  with every proposal as proposed.
  - **`make properties` failed first, as the block above says** (1 failed, 39 passed, 22.6 s,
    load average 1.4): the same test, the same input.
  - **The fault was one line of `cvar`, and the proposed rule would not have mended it.** The
    found level can lie a rounding above the true one; the outcomes below it then hold more than
    the tail, and the excess was cut off at zero instead of counted out. With the cut gone the
    value is right for every line. The rule that the block above proposed (values a rounding
    apart become one level) was built too, at a millionth of a dollar and for the two ends of
    one piece: it gives the atom, not the value. With the rule alone and the cut kept, 6 of the
    8 cases of the nearly flat piece still failed (seen).
  - **How often it was wrong** (computed by one-off scripts, not kept; the machine not idle,
    load average 1.4 to 1.6). Of 6,000 made-up tickets of two to four legs without shares, on
    the test's three marginals: 10 wrong at 5 %, 38 at a drawn tail; the coordinating session
    counted 3 of 6,000 at 5 % on its own draw. Some lie below the least value of the line: a
    CVaR of -57,636.64 on a maximum loss of -35,114.24, and -1,214.29 on a put spread whose
    maximum loss is 850. After the fix: 0 and 0 on the same draws.
  - **The new property finds it on the code as it was** (counted by running the test's own body
    without the pinned inputs): 44 of 600 tickets in the examples that `make check` draws, 3 of
    them by the bound at 5 %; 37 of 600 and 2 in one draw of new examples. It took three tries
    to get there. Drawn as the old test draws, the tickets mostly had shares, and with shares
    nothing is flat (19 of 300 lines had a flat piece); a rounding drawn as a number from -3 to
    3 was mostly 0; and the bound of the plan (not above the level, not below the least value)
    cannot see a wrong mean at a level inside the line that is a loss. So: mostly no shares, a
    rounding that is never none, and a second property in the same test (the outcomes between
    two tails have a mean between the two levels).
  - **The places beside it, each looked at:**
    - `part` with a level: right. `part` with `strict`: it read a slope of exactly 0, so the
      probability strictly below the upper of two values a float apart held the whole piece
      (0.477 on the input). Mended by the rule of one level; a test holds it.
    - The atom of the tail: 0 on the input at every tail, also where the value was right; so
      the note "the worst outcomes are all the same result" was not said. Mended by the rule.
    - `beyond`, the tail's share outside the fitted strikes: counted without the atom's part.
      Mended by the rule; the same test.
    - `prob_profit`: **not mended.** It counts a P/L at or below `PROFIT_TOL`, 1e-9 dollars, and
      the payoff's breakevens use the same constant. A call spread typed at a net price of 0 is
      flat at a P/L of zero below its lower strike. On the application's own payoff line that
      flat part was off zero by at most 5.8e-11 dollars for 100 spreads at 400, 9.3e-10 for 100
      at 6,000, and 7.5e-9 for 1,000 at 6,000, where it read as a profit in 316 of 2,000 made-up
      entries (computed). POP then gains the flat part, and a breakeven moves. The rule of one
      level does not help: it makes the piece flat at a value that is still above the
      threshold. **Proposed:** a threshold of a profit that grows with the size of the ticket,
      decided with the payoff's rule, since the page and the comparison with OptionStrat read
      the same breakevens.
    - The values of the line taken as distinct (`np.unique` in `cvar`): two flat pieces a float
      apart, as the wings of an iron condor, are two atoms. The value is right (a test holds
      it); the atom that the tail names is that of one wing (0.082 against 0.161 on the test's
      condor). **Not mended:** the atom is read by the note alone.
    - The note of the same result (`s3t.analysis.implied`): it reads a difference of value and
      level below 1e-9 dollars. On one flat piece the difference is 0 at every size tried. On
      two wings a float apart it was 1.1e-13 for a loss of 940 dollars and 1.9e-9 for one of 9.4
      million: the note is lost there (computed). **Not mended.**
    - The rule's own limit: with the input's line times ten million (a P/L of 1.5e11 dollars)
      the two ends of the flat piece lie more than a millionth apart and the atom is 0 again;
      the value stays right (computed).
  - **A level at a price of zero:** the input is a buy-write typed at a net price of 0. What it
    said before, and what it says now, is in the requirements. The fix is where the smile is
    asked (`_at_levels`) and where POP is marked. **`Marginal` is not changed:** its
    `prob_below`, `iv` and `density` take the logarithm of what they are given. No caller gives
    them 0 now (read): the column of the probability below a price comes after `check_below`,
    which refuses a range that does not rise from above zero; the IV of a leg's strike comes
    after `check`, which refuses a strike that is not positive; `density` and `prob_above` have
    no caller.
  - **The suite does not make numpy's warnings errors,** and the evaluation's guard would hide
    such an error as "the model failed here" on three numbers. That is how WP-1.6Z saw warnings
    and no failure. One test does it now, for one ticket. **Proposed for the review:** whether
    the backend's tests should run with numpy's warnings as errors throughout; not tried, and
    it may find more.
  - **The row of a breakeven at 0 on the page was not looked at.** Read in `numbersOf` and
    `levelCell`: the level and the value travel as 0 (both fields are optional on the wire), the
    row says 0.0 below, 100.0 above and a dash for the touch.
  - **For WP-1.7:** in its package text, "From the backend fix session".
  - **The runs of the close (2026-12-10, the machine not idle):** `make check` passed three
    times (2,224 backend tests, 2,209 before, in 372, 370 and 370 s; 391 of the app; load
    average 1.5, 1.7 and 1.5 at their starts). A text of a test changed during the first, so the
    two that count are the second and the third. `make properties` passed five times (41 tests,
    40 before, in 29 to 30 s each; 22.6 s before, the new property draws 600 examples; load
    average 1.6, 1.6, 1.9, 1.9 and 2.0 at their starts). `make e2e` passed in full (279 of 279
    in the three engines, 8.5 minutes; 1.9 at its start, 2.1 at its end). No failure named
    `too_slow`. No measurement was taken: `docs/measurements.md` is not changed.
  - **The reference market:** its tests passed after each of the two fixes and in every run of
    `make check`, with their tolerances as they were. No reference value moved; the tool is
    not changed. `s3t.pricing.tastytrade_replica` is not touched.
  - **Not verified:** nothing live, no real quotes. The page was not looked at, in no engine:
    it is not changed, and the browser suite has no ticket with a breakeven at 0. The counts of
    wrong tickets are of made-up tickets on three made-up smiles, not of real chains. A curve
    of later legs was not tried with the CVaR: the nearly flat piece of the test is made by
    hand on a put spread. The rule of one level was not tried on the application's own payoff
    line beyond what the existing tests of the slope hold.
- From WP-1.7, part A (2026-12-10):
  - **Decided by the owner on 2026-12-10:** the plan, every proposal as proposed; D1 after a
    trial in the session's scratch directory: an own canvas, not ECharts 6.1.0 (no difference in
    frames; four workarounds; 168 kB gzip more; `docs/measurements.md`). ECharts is not
    installed. The rules as built are in the requirements, section 3, "WP-1.7, part A".
  - **What the documents addressed to WP-1.7, and what became of it (part A):** `shown` for the
    selected date, the first answer of a date asked again, the need kept within 15 s, a hidden
    page that asks nothing (From WP-1.4D): **built**. The panel reads the store the chain edits,
    `record.revision` asks again, `behind` drawn, REST answers looked at when they come (From
    WP-1.5, part 2; WP-1.5R): **built**, the questions as jobs of the working ticket's one queue.
    `BelowColumn.fit_at` and `not_live` judged with `numberLive`: **built**. The legs drawn are
    those that count (`counts`), a ticket in which nothing counts asks nothing (From WP-1.6Z):
    **built**. A breakeven at 0 named in the left edge mark, and no question from a price of zero
    (From the backend fix session): **built**, held by unit tests; the browser suite has no
    ticket with a breakeven at 0. The table, the maximised panel, PRF-02 and the cost of drawing
    many cells in WebKit: **part B's**.
  - **Found and mended while building** (requirements, the same block): the grid refused with 503
    ("no IV for …") while the evaluation had a payoff, so the panel waits for the IV of every leg;
    the summary for a screen reader made the page scroll; a fresh answer asked a moment after the
    page's differs by the fake market's move, so the interpolation test asks beside the page.
  - **Found, and not repaired:**
    - **A ticket deleted while the panel asks** gives a 404 in the browser's console (seen once,
      in a test that cleared its tickets). The edits of the working ticket have the same race.
    - **The first probability of a newly chosen date** took more than 20 s once in WebKit with
      three engines and their backends running (load 3.4); alone a few seconds. The tests allow
      45 s. Not looked into on the backend's side.
    - **Each evaluation of the ticket redraws the canvas** (12 to 49 draws in 2.5 to 8 s of a
      look): cheap, but it is every message of the ticket's topic. To watch with PRF-02.
    - **The grid's bounds are the page's constants** (B1): a smaller bound in the configuration
      gives a 422 that the panel shows. To put on the wire if the owner wants it (a backend change).
  - **Seen at the split by the owner: vertical space is the main challenge,** of the workbench
    and likely of every screen. At 1440 by 900 the plot is about 190 px high under the ticket and
    the probabilities, the controls take two rows; at 1024 by 600 the payoff lies below the
    stacked probabilities and the right side scrolls to it (the layout WP-1.6 left). The owner's
    wish of 2026-12-07, "the use of screen space", becomes the next session (section 10).
  - **For the session on vertical space:** the payoff's parts and their heights at 1440 by 900,
    about, read from the session's screenshots: header 30 px, controls 26 px a row (two rows), legend 16 to 34, readout 34, the plot the rest
    (at least 160), the price ticks 18. The ticket keeps one height (WP-1.6); the probabilities
    take its height side by side and 320 px stacked; the payoff's area is at least 300 px, 380 px
    where the areas stack (`Workbench.svelte`). The maximised panel of part B (D8) is one answer
    to the height of the graph, and depends on what the session decides.
  - **The runs (2026-12-10, the machine not idle):** `make check` passed three times on the way,
    the last on the final code (2,224 backend tests, 484 of the app, 391 before; load average
    1.80 at its start, 1.82 at its end); the first stopped at an unused import of a test.
    `make e2e` ran twice in full: 305 of 321 (the 503s and the scrolling page, both mended), then
    320 of 321 (the interpolation test, mended); the payoff's tests then 36 of 36 in three
    engines (load 2.5 at the start, 1.9 at the end). `make e2e` was not run in full after that
    last change, which touched that test alone. `make properties` was not run: nothing of the
    backend changed.
  - **Not verified:** the owner's look; nothing live, no real quotes, no touch, Safari itself;
    PRF-02.
- From the session on vertical space (2026-12-10 and 11): a brainstorm, the owner's decisions and
  a staged plan. **Nothing was built:** the owner asked for a staged plan for the coordinating
  session to place (2026-12-11). Documents only.
  - **What was seen** (fake broker, Chromium, light theme, an SPX iron condor; measured with a
    scratch script against `tools/e2e_backend.py`; load average 1.17 to 1.34, not a timing). At
    1440 by 900: top bar 39 px, symbol bar 28 and its gap 6, areas 788, status bar 27; the ticket
    399 (header 29, three lines of controls 102, legs 162, totals 92), the probabilities beside it
    at its height; the payoff 383 (header 31, controls 56 in two rows, legend 16, readout 34, price
    labels 18): **the plot 204 by 802**. At 1024 by 600 the right side (462 px wide) holds 1,098 px
    in 488 and the payoff begins 320 px below the fold; the plot is 142 by 386. At 800 by 560 the
    page is 1,343 px. The Status screen has no symbol bar; at 1024 by 600 its upper panels are cut
    at about 250 px and scroll inside.
  - **Decided by the owner on 2026-12-11** (product definition 6.3, "Decided 2026-12-11"; UI-11
    and WB-05 amended), each as the session proposed: the top line with a menu of the screens and
    the screen's own controls; the workbench's panels without titles, their icons and states in
    new places; the ticket's two rows of controls with "+H", "+S" and icons; its figures in two
    rows, the model's numbers in the compact one by the model (POP, CVaR, and E[P/L] or P50);
    breakevens and the expected move in the payoff's second row; the payoff's two rows of
    controls; the pointer window with the legend in place of the legend line and the readout
    (part A's D11 reversed); tabs on a narrow right side; the legs' rows 24 px. Pushed back by the
    session and agreed by the owner: no Buy and Sell in the top line (they read as orders in a
    read-only application, and an index has no shares); natural and mid both shown (their gap is
    what a limit is set against); no click switches for the model's numbers (P50 exists only in the
    replica and E[P/L] only in the market-implied model, so a switch would show a dash on one side);
    signs kept on maximum loss and CVaR (both can be a gain); "Vega", not 𝒱 (the font of figures
    has no such glyph); "E[P/L]", not "Exp P/L" (ambiguous); the legend in the pointer window, not
    only behind the icon (UI-11).
  - **The staged plan (proposed; the coordinating session places it).** One package, working name
    WP-1.7S, five stages, all before part B of WP-1.7, whose maximised panel builds on stages 3
    and 4. Frontend only. Each stage: plan mode first; the tests changed with the layout; the
    chain's layout tests (`pageScrolls`, three sizes) and `e2e/a11y.spec.ts` in both themes pass;
    a look in the three engines at 1440 by 900, 1024 by 600 and 800 by 560, then the owner's;
    `make check` twice and `make e2e` in full; `make properties` is not needed (no backend
    change). Suggested: S1 and S2 in one session, S3 alone, S4 and S5 in one; Opus 5.5.
    - **S1, the top line and the chain** (S). The menu "☰ Workbench" (each screen here or in a new
      window); a place in the top line for the screen's own controls: on the workbench the symbol
      box, the last price with its source, the kind, room for the IV rank, then the chain's state;
      the time choice "ET ▾"; the account's name and Log out as one menu "main ▾"; the loss of the
      connection in a place of its own, cut to its room; the mark of GEN-11 stays. The symbol bar
      goes. The chain without its header: its icon over the first column of its titles row,
      outside the grid, so that the grid's keys do not change. Read: `Shell.svelte`,
      `TopBar.svelte`, `TimePicker.svelte`, `ConnectionMark.svelte`, `screens/Workbench.svelte`,
      `components/chain/Chain.svelte`. Tests: `shell.spec`, `session.spec` (Log out in a menu),
      `chain.spec` (the symbol box's place, the chain's state), `live.spec`, `a11y.spec`.
    - **S2, the payoff's rows** (S). No header. Row 1: the date as wide as there is room, its value
      of a fixed width (else the slider changes its length while dragged); Reset; the icon. Row 2:
      the range on the left; "BE 5,870 / 6,130 · EM ±226.82" in the middle (the type shrinks, then
      "+n" with the whole list in its title); the IV shift on the right with a small "⋯" for the
      shift per expiration. A double click and Delete take the range and the shift to their
      default, and their titles say so; Reset stays. Narrow, row 2 wraps by whole controls and the
      breakevens take a row. The state in a badge at the plot's top left, through which the pointer
      passes except at its close. The hint on pointing behind the icon. The legend line and the
      readout stay until S4; the breakevens stand in both places until S3. Read:
      `PayoffPanel.svelte`, `lib/payoff/words.ts`. Tests: `payoff.spec` (the chip is
      `header .chip` today), `a11y.spec`.
    - **S3, the ticket and the probabilities** (M). No headers. The ticket's row 1: the name, "+H",
      "+S" (none for an index), "DTE", Load, Save and Clear as outline icons (inline SVG, no
      package; Clear not the bin of the quantity control, which removes a leg; Save keeps its green
      edge; each keeps its name for a screen reader), the mark of notes, the icon. Row 2 as now.
      Cost and now in the pop-up of "+H" (`HeldForm.svelte`). The legs' rows 24 px, the head 20
      (`ROW` 28 in `TicketPanel.svelte`; tests scroll by it). The line under the legs: left the
      word to the user (`said`: every refused edit, from the chain or the ticket; the held form
      keeps its own errors) with its close, and the state words; right "1 unit · ×100" (the whole
      in its title), the count, "▲ / ▼ more"; it must fit at 1024 and at 800 wide (the test of
      WP-1.6Z). The figures: money boxes (maximum profit, maximum loss, BPR, Ext, P/L now; "∞";
      signs) and the compact row (POP in bold, CVaR, E[P/L] or P50 by the model, each with a mark
      of its model, its own live state from `numberState` and a dash with its reason; Δ, Γ, Θ,
      Vega). The probabilities panel: the switch with the icon, the caption with the state, the
      levels, early assignment; the notes of the main numbers stay in its information box. PRB-01
      ("POP is the leading number on the ticket") holds. Read: `TicketPanel.svelte`,
      `ProbabilitiesPanel.svelte`, `lib/ticket/panel.ts`, `lib/ticket/numbers.ts`. Tests:
      `ticket.spec`, `clicks.spec` (the word after a click in the chain), `live.spec`, `a11y.spec`.
    - **S4, the pointer window** (S to M). A component beside `PayoffGraph.svelte`, in the top
      layer (a pop-up, UI-09): left of the graph over the chain's edge where the chain stands
      beside; above the graph where the areas stack; inside the plot away from the pointer when
      maximised (part B). A small table: the price and its move; each line's stroke, name and P/L;
      below and above at expiry and on the date; the model; the marks; the tint of not live. A
      click on the graph pins it and focuses the graph; a second click, Esc, its close or a click
      elsewhere unpins it, and that click still acts on its target; the keys keep it; Tab away hides
      it unless pinned. The legend line and the readout strip go; the legend of the lines is in
      the window and behind the icon. The slider keeps its value text. `data-values` moves to the
      window: the WB-10 tests read it. Tests: `payoff.spec` (the pointer, pinning, the keys, "the
      pointer moves nothing"), `a11y.spec` with the window open, both themes.
    - **S5, tabs on a narrow right side** (S). Where the right side is below 720 px (the container
      query that stacks today) or too short for the ticket and a payoff: "Ticket · Payoff", always
      there; the ticket with the probabilities under it, or the payoff filling the side; the
      choice kept in the browser. Read: `screens/Workbench.svelte`. Tests: `chain.spec` at 1024 by
      600 (no page scroll; the payoff in view by its tab), `payoff.spec` at a narrow size,
      `a11y.spec`.
  - **Expected when all is built** (estimated, not measured): at 1440 by 900 the ticket about 290 px,
    the payoff's controls and labels about 92, the plot about 430 by 800; at 1024 by 600 the plot
    of the Payoff tab about 340 by 386.
  - **For part B of WP-1.7 (D8), after the stages:** the maximised panel's strip is the ticket's
    two rows of figures with the switch of the models, one component; Graph | Table and maximise
    stand in the date's row; the pointer window goes inside the plot; the table keeps its own
    legend line (UI-11: the legend follows the view).
  - **Open, for sessions of their own:** held positions ("+H" may change; the owner, 2026-12-11);
    the beta-weighted figures (a click on a box); how the expected P/L is shown and named.
  - **Not verified:** nothing was built. Every height after the change is an estimate from the
    measured parts. The fit of the top line at 1024 (about 40 px to spare on the fake broker, read
    from a screenshot) and of the ticket's line under the legs are estimates. Only Chromium was
    looked at, in the light theme.
- From WP-1.7S, S1 and S2 (2026-12-11): the top line and the chain, then the payoff's rows. Built
  in the frontend alone, in one session; no backend, wire or `.proto` change.
  - **Decided by the owner on 2026-12-11, with the plan** (product definition 6.3, "Decided
    2026-12-11"): the application's name heads the menu of the screens, and "Symbol" is the box's
    placeholder (with every piece the line left 56 px at 1024 for the states; now 198, measured);
    a screen opens in a window of its own, not a tab; the chain's state is not repeated while the
    top line says that the connection is lost; part A's three open details stay as built
    (requirements, section 3, "WP-1.7, part A").
  - **What is built:** `components/TopBar.svelte` (the line), `PopupButton.svelte` (a button and
    its native pop-up, placed by `placeAt`; the button has `tabindex="0"`, which WebKit's Tab
    reaches where it passes over a plain button: seen in the three engines), `LendTopLine.svelte`
    and `stores/topline.svelte.ts` (a screen lends the line its controls as a snippet; the bar
    imports no store of a screen), `TimePicker.svelte` as "ET ▾" with radios, `ConnectionMark`
    short ("Backend lost · retry 4 s", the sentence in its title, cut to its place);
    `Workbench.svelte` lends the symbol box, Last, the kind, an empty place of 44 px for the IV
    rank and the chain's state (`chain-state`); `Chain.svelte` without its header, the icon over
    the first column of the titles row and before the grid; `PayoffPanel.svelte` without its
    header, two rows, the levels (`payoff-levels`: `levelsCandidates`, `levelsTitle`, `fittingIn`
    in `lib/payoff/words.ts`, measured on a canvas), a double click and Delete on the range and
    the shift; the state in a badge (`payoff-state`) beside the plot in `PayoffGraph.svelte`, which
    the pointer passes through. `PanelHeader` stays for the ticket, the probabilities and Status.
  - **Found and mended while building:** the payoff's title for a screen reader made the page
    scroll at 1024 by 600, placed against the page as the graph's summary was in part A: the
    panel is positioned now. The chain's test of a head that leaves with its last strike needs a
    view shorter than the rest of the list (780 px after the first open expiration of SPX; the
    view is 797 px at 1440 by 900 now): it runs at 1440 by 800. The first full `make e2e` found
    two more: the test of a row cut by the grid's lower edge (`clicks.spec`, three engines)
    scrolled by a fixed 13 px, which left the edge between two rows in the taller chain, and now
    puts the edge in the middle of a row; and a race of the pop-ups (Chromium, at a load of about
    3): the focus went back to the button when the toggle event came, after a Tab pressed behind
    Esc had moved it on. It goes back now only from inside the pop-up; the test passed 18 of 18
    times in a row after it.
  - **As built, not decided:** a double click or Delete on the shift takes the shift for all to
    none and keeps the shifts per expiration ("All the same" is theirs); the breakevens with two
    decimals, as on the graph; at 1024 by 600 the range, the shift (on the right) and the
    breakevens take a row each; a failed logout is said in the account's menu, which stays open,
    and the name gets a wavy underline; the current screen's item and its new window keep its
    address's parameters; Tab closes a menu and gives the focus to its button; the place of the IV
    rank is empty.
  - **For the next stages:** S3 takes the breakevens out of the ticket (they stand in both places
    now) and can use `PopupButton` for "+H"; its panels' titles for a screen reader need a
    positioned panel. S4 replaces the legend line and the readout, whose empty state is blank now
    (the hint is behind the icon). WP-1.8 finds the symbol box in the top line, lent by the
    workbench (`LendTopLine`), and the menu of the screens with "in a new window".
  - **Heights** (`docs/measurements.md`, 2026-12-11): at 1440 by 900 the plot 268 by 802 (204
    before); at 1024 by 600 the payoff from y 773 (808), its plot 142 by 386; at 800 by 560 the
    page 1,335 px (1,343). The same in the three engines and both themes.
  - **The runs (2026-12-11, the machine not idle):** the S1 and S2 specs in three engines while
    building (144, 135 and 93 passed after their fixes). Then `make check` twice (2,224 backend
    tests, 489 of the app, 484 before; load 2.22 to 1.56, 1.44 to 1.56) and `make e2e` in full:
    332 of 336, the four failures above. After their fixes, on the final tree: `make e2e` in full
    336 of 336 in 11.3 minutes (load 3.93 at the start, 3.02 at the end), then `make check` twice
    (load 3.02 to 1.24, 1.24 to 1.31). `make properties` was not run: nothing of the backend
    changed.
  - **Looked at by the session** in Chromium, Firefox and WebKit at 1440 by 900, 1024 by 600 and
    800 by 560, light and dark, with an SPX iron condor and without a ticket, and the three
    pop-ups of the line: nothing cut, the line one row at 1024 and two at 800.
  - **The owner's look (2026-12-11), after the commit of S1 and S2 (706cddf):** "everything else
    seems to be very good", and Safari works. Ten points, each built in the same session and
    written into the product definition 6.3 ("Decided by the owner at the look of S1 and S2"):
    the name back at the top left with the screen shown, in the button of the menu; the mark of
    GEN-11 in the status bar alone (GEN-11 amended); the line wraps only where its room ends; a
    placeholder "IVR —"; room between the chain's icon and "Expiration" (the list's first column
    26 px); beside the range and the shift their value alone ("±8 %", "0 pts"), the default told
    by a muted control and value; "IV" where the panel is narrow, with shorter sliders, so that
    the range and the shift keep one row at 1024 by 600; the button of the shifts per expiration
    accented while one has its own; a double click or Delete in that pop-up. Kept: a double click
    on the shift leaves the shifts per expiration; several breakevens may take a row of their
    own. The measured heights after it are in `docs/measurements.md` (2026-12-11): at 1024 by 600
    the payoff is 336 px high (366), at 800 by 560 its plot 230 (204) and the top line one row.
  - **The runs after the look:** the changed specs in three engines (195 passed after one
    assertion of the tests was mended); `make e2e` in full 338 of 339 (load 1.89 at the start, 2.12
    at the end), then `make check` twice (2,224 backend tests, 489 of the app; load 2.12 to 2.34,
    2.34 to 3.53). The one failure: **a race of part A, found and not repaired** (WebKit, once):
    "a leg left out takes its strike away…" left every leg out through the API, from outside the
    page, while the panel asked `below` for the expiration of the legs that counted a moment
    before; the backend answered 422, "SPXW:2026-12-31 is no expiration of this ticket", and the
    browser wrote it to the console. The page drops a question when it knows of a new revision; an
    edit it does not know of yet passes. The same kind as the 404 of a ticket deleted while the
    panel asks (section 8, "From WP-1.7, part A"). The test passed 10 of 10 times alone after it.
    For the review, or part B. `make e2e` in full again on the same tree: 339 of 339 in 11.5
    minutes (load 2.47 at the start, 2.18 at the end).
  - **The owner's second look (2026-12-11):** "it all looks very good". One change, built: the
    date's slider takes all the room of its row (the value beside it, which has the class `date`
    too, grew with it and left a gap of about 680 px at 1440 wide; a test holds it now). **Wished,
    for a session of its own:** a finer step of the date than a day. The slider steps through the
    grid's 61 instants from now to the first expiry (D4: no interpolation in time), so the step is
    the time to the first expiry over 60, 0.7 days for 41 days: a finer step needs more dates in
    the grid (a backend bound, `lib/payoff/sizes.ts`) or interpolation in time. **Seen once and not
    explained:** the WB-10 test of the condor ("between two prices…") failed once in WebKit on an
    error of the browser's console, in the payoff's and accessibility specs run together (load
    2.5); its trace was lost to the next run, so the error is not known. It then passed 8 of 8
    times in WebKit. On the final tree: `make e2e` in full 339 of 339 in 11.5 minutes (load 2.01 at
    the start, 2.63 at the end), then `make check` twice (2,224 backend tests, 489 of the app; load
    2.63 to 2.51, 2.51 to 2.17).
  - **Not verified:** nothing live, no real quotes, no touch; a window opened by "in a new window"
    was seen by the tests only (headless); a ticket with more than two breakevens on the page
    (the "+n" is held by unit tests). The changes after the owner's look were looked at by the
    session in Chromium and WebKit only, not yet by the owner.
- From WP-1.7S, S3 (2026-12-11): the ticket and the probabilities. Built in the frontend alone, in
  a session of its own; no backend, wire or `.proto` change.
  - **Decided by the owner on 2026-12-11, with the plan** (product definition 6.3, "Decided by the
    owner on 2026-12-11, with the plan of S3"), each as proposed: a small lowered tag of its model
    on each number of the compact row (MI, PR; on the label's line in a smaller type since the
    owner's look of 2026-12-12); the compact row two lines where the ticket is
    narrower than 720 px, one where it is wider (at 1024 its text needs 544 px of about 440,
    measured); the form of "+H" for options only on an index, by the rule of "+S".
  - **Read in the code for "+S"** (not guessed): the chain's head says `kind` `index` for SPX
    (`ChainHead.kind`: stock, etf or index, empty until the broker is asked), and the backend
    refuses a stock leg on an index with 422, "an index has no shares" (`s3t/analysis/tickets.py`,
    `_checked`). "+S" is shown where the kind is `stock` or `etf` (`hasShares`), so it comes with the
    chain's head, left of what does not move.
  - **What is built:** `TicketFigures.svelte` (the two rows of figures, one component: the money
    boxes and the compact row, each number of the model with its own `numberState`, a dash with
    its reason, POP first and in bold, then CVaR and the model's third, then the Greeks), which
    part B's maximised strip is to reuse with `ModelSwitch.svelte` (the switch, out of the
    probabilities panel); `Icon.svelte` (Load an open folder, Save a floppy disk, Clear an eraser:
    paths drawn here, `currentColor`, no package; the buttons keep their words as names);
    `TicketPanel.svelte` without its header (two rows of controls, rows of 24 px with a head of 20,
    `ROW` 24, the line under the legs with the word to the user or the state on the left and the
    units, the count and the legs out of view on the right, the breakevens gone);
    `HeldForm.svelte` on `PopupButton` (dialog "Held positions", the switch of cost and now under
    the form; `PopupButton` has an `onopen` now); `ProbabilitiesPanel.svelte` without its header
    and its main numbers (the switch and the icon in its first row, the state in its caption, the
    numbers' notes still in its information box); in `lib/ticket/panel.ts` `unitsTitle`,
    `moreText`, `hasShares`, the money row with "∞" and P/L now, `breakevensOf` gone; in
    `lib/ticket/numbers.ts` `shortName`, `modelTag`, `compactOf`, `numberTitle`. Stacked, the
    probabilities are 200 px high (320).
  - **Mended:** the fault of accessibility of a ticket with more than four legs (section 8, "From
    WP-1.6Z"): the area that scrolls holds the whole table, its head sticky, and the accessibility
    test has a fifth leg. **Found and mended while building:** the information box's rule for its
    headings (`.head`, a top margin of 10 px) also took the legs' head row, which stood 10 px low
    since WP-1.6 (the gap above "Qty"); inside the new area it cut the fourth row. The rule is
    `p.head` now.
  - **Found and not repaired** (tests only): two tests of `live.spec` fix SPY's quote at 333.33
    and never release it ("the JSON form…", "a hidden page…"). A run of a few specs with no restart
    of the backend after them leaves SPY there, and "a held position is entered…" of `ticket.spec`
    then fails in every engine: its strike 610 is not drawn in the chain. In `make e2e` a later
    spec restarts the backend first. Proposed: `control.release('SPY')` at the end of the two.
    **Repaired 2026-12-12 on the owner's word:** three tests left SPY fixed, not two ("the loss of
    the connection…" sets 222.22 after its restart); `live.spec` releases SPY after every test
    now (`test.afterEach`, also after one that fails). `live.spec` then `ticket.spec` in three
    engines: 75 of 75 (load 1.87 at the start, 3.47 at the end); before, the held test failed in
    each.
  - **Seen once and not explained:** "a market-implied number whose fit took a quote…" failed once
    in WebKit (load about 3.9): 30 s after the stream came back the ticket's state still said "The
    price of the underlying is not confirmed since the stream came back"; the top line's Last said
    the same, so the price of SPX was not confirmed again in that time. The rule and the text are
    the header chip's of before; the trace is kept in the session's scratch directory. The test
    passed in the three engines in the next run.
  - **As built, not decided:** in product definition 6.3, "As built with S3, not decided".
  - **For the next stages:** S4 replaces the legend line and the readout; nothing of S3 stands in
    its way. S5 can count on a ticket of 308 px and, stacked, probabilities of 200. Part B shows
    `TicketFigures` with `ModelSwitch` as the maximised panel's strip; they read the ticket store
    and the model only. (S5: 293 px since the owner's look.)
  - **Heights** (`docs/measurements.md`, 2026-12-11, S3): at 1440 by 900 the ticket 308 px (399),
    the plot 359 by 802 (268); at 1024 by 600 the payoff from y 564 (773), its plot 142 by 386; at
    800 by 560 the page 1,219 px (1,308). The same in the three engines and both themes.
  - **The runs (2026-12-11, the machine not idle):** the unit tests of the ticket while building
    (493 of the app, 489 before). The changed specs in Chromium (4 of 43 failed on old
    expectations of the tests, mended), then six specs in three engines: 236 of 240, the four
    above (`live.spec`'s fixed quote, three engines; the WebKit return of the stream); `ticket.spec`
    alone then 54 of 54. `make check` (2,224 backend tests, 493 of the app; load 2.07 to 2.51).
    `make e2e` in full: 337 of 339 in 11.5 minutes (load 2.39 at the start, 2.16 at the end); the
    two failures were WebKit's, in `payoff.spec`, which S3 does not change, each an error of the
    browser's console from the payoff's own `grid` request: a 503 in "a leg left out takes its
    strike away…" (the race of part A of section 8, "From WP-1.7S, S1 and S2", with a 503 in place
    of the 422: the grid of a ticket in which nothing counts), and "Failed to load resource: The
    network connection was lost" in "between two prices…: a calendar" (the kind S1 and S2 saw once
    and could not read; its trace is kept in the session's scratch directory this time). Both
    passed 4 of 4 times alone in WebKit. On the same tree: `make e2e` in full 339 of 339 in 11.6
    minutes (load 2.10 at the start, 2.38 at the end), then `make check` (load 2.38 to 1.59).
    `make properties` was not run: nothing of the backend changed.
  - **Looked at by the session** in Chromium, Firefox and WebKit at 1440 by 900, 1024 by 600 and
    800 by 560, light and dark, with an SPX iron condor, six legs scrolled with a word to the user,
    both models, SPY with held stock and "+S", the two forms of "+H", the information box, a drop
    of the stream, and no ticket: nothing cut, the line under the legs one row at the three sizes.
  - **The owner's look (2026-12-11):** "Bottom row of the ticket does not have the boxes like top
    row does. The idea is to fit the bottom row metrics into the boxes like the top row but consume
    less vertical space for them. Otherwise the decisions made are good." Built the same day
    (product definition 6.3, "Decided by the owner at the look of S3"): the compact row is seven
    boxes in one row at every width, a label over its value, 29 px high (the money boxes 38); the
    rule of two lines below 720 px went with it. A value too long for its box takes a smaller type,
    down to 8 px, by its count of characters against the box's width (a container query unit; the
    figures' font has one width), and the boxes' widths follow the lengths their figures reach;
    the money row is fitted the same way, where a value of seven figures was cut at 1024 before.
    `numberTitle` gives the value after the name now. A test holds it: five and seven boxes, each
    row one line, the compact boxes lower, nothing cut, at the three sizes. Heights after it
    (`docs/measurements.md`): at 1440 by 900 the ticket 293 px, the plot 374 by 802; at 1024 by 600
    the payoff from y 549; at 800 by 560 the page 1,204 px. Looked at by the session in Chromium,
    Firefox and WebKit, with a ticket of 300 SPX condors too (nothing cut, the smallest type
    8.7 px at 1024).
  - **The runs after the look (2026-12-11 and 12, the machine not idle):** `ticket.spec`,
    `a11y.spec` and `clicks.spec` in three engines, 129 of 129 (load 2.13 at the start, 3.14 at the
    end). On the final tree: `make e2e` in full 339 of 339 in 11.7 minutes (load 2.97 at the start,
    3.06 at the end), then `make check` twice (2,224 backend tests, 493 of the app; load 3.06 to
    1.77, 1.77 to 2.92). `make properties` was not run: nothing of the backend changed.
  - **Committed** on the owner's word (3ee1990, 2026-12-12).
  - **The owner's second look (2026-12-12):** "On bottom metrics row subscripts (PR, etc) does not
    fit. Maybe it makes sense to have them just with smaller font." Built the same day: the tag is
    a `span` on the label's line, 8 px against the label's 10, with a line height of its own (with
    the label's it made the line a pixel higher than its 11 px row); a pixel less before the tag and
    before the raised "e" or "!", so that "E[P/L] MI e" fits its box at 1024 wide. Measured in the
    three engines at 1440 and 1024, with the condor, the replica and the ticket of 300 condors: no
    label wider or higher than its row in Chromium and WebKit; Firefox counts every label, the
    Greeks' too, a pixel higher than its row, and its screenshot shows nothing cut.
  - **Found, and not repaired (the backend's; for the owner):** a request of WebKit is lost when it
    goes out on a connection the backend closes as idle. The backend runs uvicorn with its default
    `timeout_keep_alive` of 5 s (`s3t/api/server.py`, uvicorn 0.54.0). In the first full run after
    the second look, "the workbench: a made-up chain of real size…" of `a11y.spec` (light theme)
    sent the edit that leaves a leg out 5.0 s after the edit before it (22:52:58.761 and
    22:53:03.764 UTC); WebKit gave it no answer (status −1 after 6 ms), and the chain's mark stayed
    as it was. The trace is kept in the session's scratch directory. The same kind as the WebKit
    error "Failed to load resource: The network connection was lost" of the payoff's calendar test
    in this stage's first full run, and likely the WebKit error that S1 and S2 saw once and could
    not read. Proposed, not done (it is a change of the backend): a keep-alive longer than the
    browsers keep an idle connection, or a retry of a lost request in the page. **Repaired
    2026-12-12, the first way, on the owner's word:** the backend keeps an idle connection 130 s
    (`KEEP_ALIVE_S`; requirements, section 3, "The API package (WP-0.7)"). Measured
    (`docs/measurements.md`, 2026-12-12): WebKit closes an idle connection after 29 s, Firefox after
    120 s, Chromium kept one over 400 s; with 5 s WebKit lost 3 of 41 PUTs sent about 5 s after the
    one before, with 130 s none (each engine). A test of the server holds it: a second request on
    one connection after 6 s is answered (it fails with 5 s). `make check` (2,225 backend tests,
    493 of the app; load 1.27 to 1.99) and `make e2e` in full, 339 of 339 in 11.8 minutes (load
    1.99 at the start, 2.17 at the end). Safari itself was not measured.
  - **The runs after the second look (2026-12-12, the machine not idle):** `ticket.spec` and
    `a11y.spec` in three engines, 102 of 102 (load 1.67 at the start, 2.80 at the end). `make e2e`
    in full: 337 of 339 in 11.5 minutes (load 2.80 to 2.76), both failures WebKit's: the lost
    request above, and "a ticket whose evaluation is behind its record…" of `ticket.spec`, whose
    new check looked for "updating" in the probabilities' caption where it stood alone and with a
    capital, "Updating" (no time of a smile yet): the check takes either case now. `make check`
    twice (2,224 backend tests, 493 of the app; load 2.76 to 2.12, 2.12 to 3.70). After the
    mend of the check: `make e2e` in full 339 of 339 in 11.7 minutes (load 2.38 at the start,
    2.46 at the end). `make properties` was not run: nothing of the backend changed.
  - **Not verified:** nothing live, no real quotes, no touch; the change of the second look not
    yet seen by the owner.

- From WP-1.7S, S4 and S5 (2026-12-12): the pointer window and the tabs, and the package's close.
  Built in the frontend alone, in one session; no backend, wire or `.proto` change.
  - **Decided by the owner on 2026-12-12, with the plan** (the plan approved, each proposal as
    proposed; product definition 6.3, "Decided by the owner on 2026-12-12, with the plan of S4 and
    S5"):
    - The tabs come where the chain stands beside the right side and that side is narrower than
      720 px or lower than 600 px (`SHORT`, from the measured heights). There are no tabs where
      the areas stack, so none at 800 by 560.
    - Under the Payoff tab, a refused click is said in the payoff's badge.
    - Enter pins the window. Pinned, the mouse does not move the pointer.
    - Ticket is the first tab.
    - Under the Ticket tab, stacked, the probabilities take the rest of the height.
    - Where the areas stack, the payoff keeps its 380 px.
  - **Measured before planning** (`docs/measurements.md`, 2026-12-12):
    - The right side is the window's height less 77 px. The ticket is 293 px at every width.
    - Without the legend and the readout, the payoff takes 92 px besides its plot (118 where its
      second row is two rows).
    - At 1280 wide the right side is 718 px, so 1280 by 800 gets tabs by the width.
  - **What is built:**
    - `components/payoff/PointerWindow.svelte`. It is a native pop-up shown by hand
      (`popover="manual"`), so it is in the top layer (UI-09) and moves no focus. It always has
      the same rows: the price and its move; the three lines, each with its stroke, name and P/L;
      below and above at expiry and on the date; the model and its marks; the not-live tint.
      `data-values` carries the readout's JSON for the WB-10 tests. Until it is pinned the mouse
      passes through it.
    - In `lib/payoff/words.ts`, `windowRows`. In `lib/payoff/window.ts`, `placeWindow`: left of the
      graph over the chain's edge, above it, or inside the plot away from the pointer.
    - `PayoffGraph.svelte` pins: a click, a second click, Enter and Esc. Pinned, the price stays;
      unpinned, the focus leaving the plot takes the pointer away. A click elsewhere is seen by a
      `pointerdown` listener in the capture phase and is not stopped, so a click on a bid still
      sells (a test holds it).
    - The legend line, the readout strip and the readout's `aria-live` are gone. The slider keeps
      the readout's two lines as its value text. The "About Payoff" box has the strokes of the
      lines and the band's swatch.
    - In `screens/Workbench.svelte`, the tab list "Ticket · Payoff", by `lib/tabs.ts` (`tabbed`).
      It uses the right side's own box (`offsetWidth`, `offsetHeight`) and the media query of the
      stacking. Both panels stay mounted and are hidden by `hidden`; roving `tabindex`; the arrows,
      Home and End choose a tab. The choice is kept as `s3t.workbench.tab`.
    - `PayoffPanel` takes `sayTicket`. While the tabs hide the ticket, the badge says
      `ticket.said` first, as an alert, and its close is `ticket.hush()`.
    - `TicketPanel` counts the legs out of view again when the place of the legs changes size
      (a ResizeObserver). A panel hidden by the tabs measured 0 when a leg came.
  - **Found and mended while building:**
    - **The window's contrast in the dark theme.** Muted headers on the not-live tint over the
      pop-ups' colour fell below 4.5:1 (`a11y.spec`, Chromium). The window has the panel's colour.
    - **The close in WebKit.** Its Tab passed over the close: it has an explicit `tabindex`, as
      `PopupButton` has.
    - **The Ticket tab of a short, wide side** (1440 by 660) stretched the ticket and the
      probabilities to 553 px, as the measurement showed. The rest of the height goes to the
      probabilities only where they stack.
    - **The window's width.** At 264 px it cut "Selected date, IV unchanged" (seen in the look). It
      is 300 px now, and a test holds that no name of a line is cut.
    - **The case "inside the plot" cannot be reached at 800 by 560:** the page cannot scroll the
      graph high enough. Its test runs at 800 by 420.
  - **As built, not decided:** listed in product definition 6.3, "As built with S4 and S5, not
    decided".
  - **Heights** (`docs/measurements.md`, 2026-12-12; the same in the three engines):
    - At 1440 by 900 the plot is 432 by 802 (374 after S3, 204 before WP-1.7S; estimated 430).
    - At 1024 by 600 the Payoff tab's plot is 375 by 386 (142 below the ticket; estimated 340).
      On the Ticket tab the probabilities are 194 px and nothing scrolls.
    - At 800 by 560 there are no tabs; the plot is 288 by 712 (230) and the page 1,204 px.
    - 1440 by 660: tabs, plot 461. 1366 by 768: no tabs, plot 300. 1280 by 800: tabs, plot 575.
  - **The runs (2026-12-12, the machine not idle):**
    - While building: the app's unit tests, 501 (493 before). The `payoff`, `a11y` and `chain`
      specs in Chromium: 48 of 54 the first time, then 54 of 54 after the fixes (load 1.75 to
      2.17). The six failures: four from the tests' `open`, which waited for the payoff to be
      visible while the Ticket tab hid it; the contrast; the place inside the plot.
    - Five specs (those three, `ticket` and `clicks`) in Firefox and WebKit: 161 of 162. The one
      failure was the WebKit Tab; that test then passed 3 of 3 in the three engines (load 2.81 to
      3.27).
    - On the final tree: `make check` (2,225 backend tests, 501 of the app; load 2.25 to 3.99).
      `make e2e` in full, 363 of 363 in 12.1 minutes (load 3.82 at the start, 2.87 at the end).
      `make check` again (load 2.67 to 1.65). `make properties`, 41 passed in 30 s (load 1.79 at
      the start and at the end), though nothing of the backend changed (CLAUDE.md).
  - **Committed** on the owner's word (2026-12-12).
  - **Looked at by the session** in Chromium, Firefox and WebKit, light and dark. Shown: the window
    following the pointer at 1440 by 900; pinned on the Payoff tab at 1024 by 600; the Ticket tab
    at 1024 by 600; the window above the graph at 800 by 560. The three engines draw the same. One
    fault was found, the cut name above.
  - **For part B of WP-1.7:**
    - `placeWindow` has the "inside, away from the pointer" place that the maximised panel needs.
    - Maximised, the chain is hidden and the right side is wide, so the tabs go. The maximised
      panel hides the ticket, so it needs `sayTicket` as the Payoff tab has it. (The tabs and
      `sayTicket` went on 2026-12-13: section 8, "From WP-1.7S, S5 changed".)
    - The table keeps its own legend line (UI-11).
    - The payoff asks while the Ticket tab hides it, a cost for PRF-02 to see.
  - **Not verified:**
    - Nothing live, no real quotes, no touch.
    - Safari itself, and a window opened by "in a new window" with tabs.
    - A screen reader: the value text and the alert in the badge are read by the tests'
      accessibility checks only.
    - The owner's look.

- From WP-1.7S, S5 changed (2026-12-13): panels the person collapses, in place of the tabs.
  Built in the frontend alone, in the session of S4 and S5; no backend, wire or `.proto` change.
  - **Asked by the owner at the look of S5:** "Ticket/payoff tab is nice but not too convenient
    feature." They asked instead for a probabilities window that collapses where the right side
    is narrow, so that the payoff under it gets bigger.
  - **Measured first** (`docs/measurements.md`, 2026-12-13): collapsing the probabilities alone
    does not make 1024 by 600 fit. The side still scrolls 76 px with the plot at its least of 142;
    with no probabilities panel at all, 36 px.
  - **Decided by the owner on 2026-12-13** (product definition 6.3, "The person collapses
    panels"): "Collapse option everywhere where it makes sense is good but the user needs to be
    able to select which windows to collapse." Then three answers, each as recommended:
    - The ticket, the probabilities and the payoff each collapse.
    - A collapsed ticket keeps its first row and its figures (PRB-01).
    - The probabilities collapse only where they stand under the ticket.
    The tabs go. The plan of the change was approved the same day.
  - **What is built:**
    - `components/CollapseButton.svelte`: a chevron at the end of a panel's first row, with
      `aria-expanded`, a name for a screen reader and an explicit `tabindex`.
    - `lib/collapse.ts`: the kept choice, `s3t.workbench.collapsed`, read in try/catch.
    - `TicketPanel`, `ProbabilitiesPanel` and `PayoffPanel` take `collapsed` and `oncollapse`. The
      ticket keeps its name row and figures, and the line under the legs while it holds a word.
      The probabilities keep their switch, and only under the container query of 720 px. The
      payoff keeps its date's row; a pinned pointer window is unpinned.
    - In `Workbench.svelte`, the payoff's least height of 300 px is gone. Where the probabilities
      stack, a collapsed payoff gives them the rest of the side.
    - Gone: `lib/tabs.ts`, the tab list, and `PayoffPanel`'s `sayTicket`.
  - **Found and mended while building:**
    - **The count of the legs out of view in WebKit.** At a load of 19 it was not refreshed when
      the collapsed ticket opened again: the size of the place shown again was not reported. The
      opening measures by itself now, and the test passed 9 of 9 in the three engines.
    - **A collapsed payoff at 1440 by 900** let the top grow, and stretched the ticket and the
      probabilities beside it to 777 px.
    - **A collapsed payoff at 1024 by 600:** the side scrolled 22 px. The top grows only where
      the probabilities stack, and they shrink there and scroll inside.
  - **Heights** (`docs/measurements.md`, 2026-12-13; Chromium, the look in three engines):
    - The collapsed ticket is 117 px, the collapsed probabilities 40, the collapsed payoff 40.
    - At 1024 by 600, with the ticket and the probabilities collapsed, the plot is 236 and
      nothing scrolls.
    - At 1280 by 800 the plot is 436 with both collapsed. At 1440 by 900, with the ticket
      collapsed, it is 608.
  - **The runs (2026-12-13; the owner's jobs ran, load 15 to 32):**
    - The collapse tests in three engines: 18 of 18. Four specs in Chromium: 70 of 72, two
      accessibility tests of the chain timing out at 30 s.
    - `make check`: 2,225 backend tests and 502 of the app, in 17 minutes (6 when idle); load
      17.70 to 21.31.
    - `make e2e` in full: 353 of 363 in 21.3 minutes (load 16.97 at the start, 32.41 at the end).
      All ten failures were in `a11y.spec` and were timeouts of 30, 60 or 90 s, or a wait of
      10 s inside one, in tests that passed in the full run of 2026-12-12 at a load of about 3.
      The failures are kept in the session's scratch directory.
    - `make check` again: 2,225 and 502, in 12 minutes (load 29.90 at the start, 2.93 at the end).
    - Once the owner's jobs had ended: `make e2e` in full, 363 of 363 in 12.2 minutes (load 2.55
      at the start, 2.61 at the end).
  - **Looked at by the session** in Chromium, Firefox and WebKit. Shown at 1024 by 600: the ticket
    and the probabilities collapsed with the window over the chain; the payoff collapsed. Also the
    ticket collapsed at 1440 by 900, dark, and both collapsed at 800 by 560, dark. The three engines
    draw the same.
  - **For part B:** maximised, the ticket is hidden, so its word to the user needs a place again.
    The payoff's badge did it under the tabs (a949e55).
  - **The owner's look (2026-12-13):** "Collapsable windows look good." **Committed** on the
    owner's word the same day.
  - **Not verified:** nothing live, no touch, Safari itself.

- From WP-1.7, part B (2026-12-13): the table, the maximised panel, PRF-02, and the close of WP-1.7.
  Built in the frontend alone, in one session; no backend, wire or `.proto` change.
  - **Decided by the owner on 2026-12-13, with the plan:** the plan approved, its proposals P1 to P8
    as proposed (requirements, section 3, "WP-1.7, part B"; product definition 6.3, "Decided by the
    owner on 2026-12-13, with the plan of WP-1.7 part B"):
    - P1: Graph | Table and maximise are icon buttons in the date's row; below 560 px of the panel
      Reset is "↺" and the date's value drops the year and the zone.
    - P2: maximised, the ticket's word to the user is said in the payoff's badge.
    - P3: maximised, the payoff is open whatever the person collapsed, and the kept choice holds
      again after.
    - P4: the choice of Graph or Table is kept in the browser; only `payoff=max` is in the address.
    - P5: the chain and the divider are hidden in place, keeping their size, scroll and
      subscriptions; the top of the right side is hidden.
    - P6: part A's two races are mended in the tests (below).
    - P7: the table's rows, columns, cells, tints, nearest row, muted state and legend line.
    - P8: what PRF-02 times.
  - **What is built:**
    - `lib/payoff/table.ts`: the rows (`rowIndices`), the columns (`columnsOf`), the cells' texts
      and tints, the table of an answer (`tableOf`); unit tests.
    - `components/payoff/PayoffTable.svelte`: a native table with a sticky head and a sticky price
      column in a region that scrolls (`scrollable`), keyed rows and columns, its legend line with
      the panel's badge first, `data-answered`.
    - `components/payoff/PayoffStrip.svelte`: `TicketFigures` and `ModelSwitch`, a region named
      with the ticket's name.
    - `PayoffPanel.svelte`: the views, maximise, the strip, the ticket's word in the badge
      (`ticket.said`, as a949e55 had it), Esc, the narrow forms of the date's row, two paragraphs
      of its information box. The graph's summary for a screen reader names the Table view
      (`graphSummary`).
    - `Workbench.svelte`: `payoff=max`, the hiding in place, no page scroll at any size, the kept
      view (`s3t.workbench.payoff-view`).
    - `placeWindow(…, inside)` and `PointerWindow`'s `inside`; `data-drawn-at` and `data-answered`
      on the graph; `answered` in the payoff store; `Icon.svelte` in `components/` with Graph,
      Table, Maximise and Restore.
    - PRF-02: `e2e/measure/prf02.spec.ts`, `playwright.prf02.config.ts` (port 4192, control 4193),
      `make prf02` in the Makefile and `CLAUDE.md`.
  - **Part A's races, mended in the tests (P6):** the page already does the right thing: every
    question's key holds the revision, so the refusal of an older revision is no longer shown once
    the topic tells the new one, and the new revision is asked. The browser writes the refusal to
    its console all the same: Chromium and WebKit with the request's address as the message's
    location, Firefox nothing (seen 2026-12-13). `Api` of the tests notes each edit it makes
    (`replace`, `delete`, `clear`), and `errors` leaves out only a 404, 422 or 503 of the panel's
    own `grid` or `below` within 3 s of one. The test of a leg left out checks that no refusal stays
    said. The `api.clear()` of `a11y.spec` that the plan named stands at the end of its test, and
    that spec does not read the console: nothing to mend there.
  - **Found and mended while building:**
    - **The hidden chain took its full height:** out of the flow with only `top: 0` it was as high
      as its content; it lost its scroll (0 in place of 5,208 px, the browser test) and stated a
      larger view to the backend. It has `bottom: 0`, and a test holds the scroll.
    - **The rows of P7 were too few:** the plan's multiples of the grid's step gave 15 rows for a
      range of 700 points. The rows step by a round number (1, 1.25, 1.5, 2, 2.5, 3, 4, 5, 6, 7.5
      or 8 times a power of ten) that is a multiple of the grid's step: 19 to 25 rows in the panel,
      38 to 50 maximised. Prices can then be multiples of 30 or 12.5. **As built, not decided:**
      shown to the owner at the checkpoint, not answered.
  - **As built, not decided:** in product definition 6.3, "As built with WP-1.7 part B, not
    decided".
  - **The checkpoint** (the plan's step 5, 2026-12-13): the table and the maximised panel built with
    their tests, reported to the owner, who said to build PRF-02's tool (context at 39 %).
  - **PRF-02, measured** (`docs/measurements.md`, 2026-12-13; the owner paused the background job,
    load 1.2 to 2.2): on the loopback address, 20 steps of each control in each engine, none missed.
    Every step came within 96 ms; the medians on the graph at 1440 by 900 were 1.8 to 46.6 ms in
    Chromium, 2 to 40 in Firefox, 20 to 63 in WebKit, and on the Table view maximised 5.9 to 37 ms.
    The slowest is a leg step (the edit, its evaluation, the grid of the new revision): a median of
    46.6, 27 and 63 ms from the click. **PRF-02 is met on the loopback address;** a LAN adds its
    round trip to each answer.
  - **Beside PRF-02 (lines of their own):**
    - **The first probability of a new date:** of five dates, two came in about 2.05 s in each
      engine and three (13.7, 20.6 and 27.5 days on) in about 39.2 s. The page asks a date without
      values every second for 20 tries, then every 10 s (D9), so the backend had those values after
      more than 20 s. The backend's side was not looked into: for the review or WP-1.9. The browser
      tests allow 45 s.
    - **The canvas draws 2.5 to 2.6 times a second with nothing changed** (part A saw it): every
      evaluation of the ticket redraws. Cheap at this rate; not changed.
    - **The panel asks 12 grids and 6 probabilities below a price a minute, open and collapsed
      alike** (S4 and S5 saw it: it asks while collapsed, so it is current when opened).
  - **Heights** (`docs/measurements.md`, 2026-12-13; the same in the three engines, both themes):
    maximised, the plot is 656 by 1,352 at 1440 by 900, 356 by 936 at 1024 by 600 and 294 by 712 at
    800 by 560 (estimated 610, 345, 305), and the page does not scroll. At 1024 by 600 the date's
    slider is 83.5 px (estimated 95; its least 80).
  - **The runs (2026-12-13):**
    - At the checkpoint (the owner's job ran, load 4 to 8): five specs in three engines, 277 of
      279. Both failures were Firefox's accessibility test of the made-up chain (both themes), a
      timeout of 30 s in a dozen axe checks of a chain of real size. Alone it failed 3 of 4 times
      on part B's build and 2 of 4 on the committed tree's, at the same load: the load, not part B.
    - PRF-02's tool tried with 3 steps in the three engines (load 1.3 to 2.9), then `make prf02`
      (15.0 minutes, 9 of 9).
    - The close, the owner's job paused: `make check` (2,225 backend tests, 519 of the app, 502
      before; 7 minutes; load 1.68 at the start, 2.55 at the end); `make properties` twice, 41
      passed in 29 and 30 s (load 2.55 to 2.36); `make e2e` in full, **399 of 399** in 13.2 minutes
      (363 before; load 2.33 at the start, 2.27 at the end); `make check` again (load 2.16 to 1.32).
  - **Looked at by the session** in Chromium, Firefox and WebKit at 1440 by 900, 1024 by 600 and
    800 by 560, light and dark: the Table view beside the ticket, collapsed at 1024 and stacked at
    800; the graph maximised with the pinned window inside; the table maximised. The three engines
    draw the same, to the pixel. Seen: at 1024 by 600 maximised the window in the plot's top corner
    covers the far strike's mark, as decided (inside, away from the pointer). In WebKit, a reload
    while the panel asked wrote two errors to the page ("access control checks"); none in the suite.
  - **Found, and not part B's:** the status bar wraps to two lines at 800 wide (the screenshot of
    the tree before part B shows it too).
  - **For WP-1.8, WP-1.9 and the review:**
    - A screen opened in a window of its own keeps `payoff=max` (the address); the view is the
      browser's.
    - PRF-02 is to be taken again on a LAN and in Safari with the R1 measurements (WP-1.9), and its
      CPU time recorded (QA-08).
    - The first probability of a new date, about 39 s for three of five dates: the backend's side.
    - The hidden chain keeps streaming its rows while maximised (P5), a cost PRF-02 measured with.
  - **Committed** on the owner's word (84c4f0c, 2026-12-13), before the owner's look.
  - **The owner's look (2026-12-13),** on the look backend (`tmp/look/s3t.toml`, port 4186):
    "Everything else seems to be very good." Five points, each built the same day (product
    definition 6.3, "Decided by the owner at the look of WP-1.7 part B"; requirements, section 3,
    "WP-1.7, part B", "Changed at the owner's look"):
    - **The rows** "may be very good"; to be tested on a cheap underlying (15 to 50). Unit tests on
      grids of 15, 25 and 50 and an eighth found one fault: a row on 0.125 was written with two
      decimals, rounded. A price takes the decimals it needs now. **Asked, not done:** a browser
      test needs a cheap symbol of the fake broker, a backend change.
    - **The date columns follow the table's width:** 11 beside the ticket at 1440 by 900, 21
      maximised, 4 at 1024 by 600 collapsed; never a scroll sideways.
    - **The price and the move stand close together,** the dates sharing the rest.
    - **Maximised, the pointer window stays on the left;** pinned, a button moves it to the other
      side, and the choice is kept.
    - **The range and the shift grow with the room** (96 to 360 px). **Wished, for a session of its
      own:** finer steps of both.
    - **Asked at the same look, before the commit:** the columns shifted as the date was dragged
      (the selected date was added among the dates in their order, and a figure's width moved the
      columns). First built: a place of its own, first after the move. The owner asked for the
      dates' order instead: the selected date takes the place of the nearest date between (never
      now or the expiry), the columns keyed by their place, and the table is laid out by its heads'
      widths. A test holds the heads' places and their order while the date steps.
    - **The runs (2026-12-13, the owner's job paused):** with the place of its own, `make e2e` in
      full 399 of 399 (load 3.20 to 2.60) and `make check` (527 of the app; load 2.55 to 1.94). On
      the final tree, the dates' order: the table's tests in the three engines, 9 of 9; `make e2e`
      in full, **399 of 399** in 12.9 minutes (load 3.75 at the start, 3.27 at the end); `make
      check` (2,225 backend tests, 528 of the app; load 3.27 to 1.53). `make properties` was not
      run again: nothing of the backend changed since its two runs of the close.
    - **PRF-02's Table view maximised was measured with 7 date columns;** it now has 21. To be
      measured again (the owner's word before measuring).
    - **The runs after the look (2026-12-13; the owner's job ran again, load 5 to 16):** the changed
      tests in Chromium, 12 of 12. `make e2e` in full, 396 of 399 in 15.4 minutes (load 8.26 at the
      start, 5.27 at the end): Firefox's accessibility test of the made-up chain timed out in both
      themes, as it did on the committed tree at a load of 4 to 8 (above), and the new test of the
      window's side failed once in WebKit: after a reload it pointed before the first grid had come,
      so no window showed. The test now waits for the grid; the maximised tests then passed 63 of 63
      (three times each in the three engines, load 5 to 12). `make check` passed (2,225 backend
      tests, 527 of the app; load 11.33 at the start, 11.43 at the end).
    - **Found at the session's look of the changes, and mended:** in WebKit the name "IV shift"
      broke onto two lines once its slider could shrink, and the row grew. The names of the row
      keep one line; a test holds it at the three sizes. Then the payoff's tests in the three
      engines, 96 of 96 (load 6.56 to 11.25). Firefox and WebKit show 12 date columns beside the
      ticket at 1440 by 900 where Chromium shows 11 (their move column is 57 and 58 px against
      64); the other counts are the same.
  - **The owner's look of the final tree (2026-12-13):** "Table view works very good now." Further
    feedback, not critical, **for a session of its own on the payoff's UX and behaviour** (the
    owner, 2026-12-13): the granularity of the range (and of the IV shift, wished above); how the
    pointer window's left and right button works when the payoff is maximised. Not described
    further here: the owner brings it to that session.
  - **Open:** PRF-02's Table view maximised, measured with 7 date columns, now has 12 to 21; to be
    measured again on the owner's word. A browser test on a cheap underlying needs a cheap symbol
    of the fake broker (a backend change; asked, not answered). **Both closed by WP-1.7R, parts 2 and
    3a** (2026-12-14 to 17).
  - **Not verified:** nothing live, no real quotes, no touch; Safari itself; a LAN; a screen
    reader beyond the tests' accessibility checks.
- From the review of 2026-12-14 (milestone M2; the code since the review of 2026-12-05, `50f4233`
  to `df01812`: WP-1.5R, WP-1.6, the backend session, WP-1.6Z, the backend fix session, WP-1.7,
  WP-1.7S, the idle connection; asked for by the owner). Read by five reviewers (the backend's
  numerics; the backend's concurrency; the page's stores and requests; the ticket, the
  probabilities and the top line; the payoff), each told what was known, the property tests run
  and the main findings confirmed by the reviewing session. Nothing was changed in the code.
  **All of it is a proposal; the fixes are WP-1.7R (section 4).** No fault of the architecture
  was found. Two findings lie in code older than the range (the margin's pairing, WP-1.3; the
  short strikes of a held leg that is closed, WP-1.4): the review asked for large tickets and
  met them.
  - **How to read it.** "Reproduced", "computed" and "read" say how the reviewer found a thing.
    "Confirmed" says that the reviewing session ran the reproduction again or read the lines; a
    finding without it is the reviewer's, not confirmed. Every browser reproduction is of
    Chromium on the fake broker; every backend one is on made-up inputs, the fake broker or the
    tests' virtual clock. A time was seen once on a busy machine (load average 1.2 to 9) and is
    no measurement. The scripts were in the session's scratch directory and are not kept: each
    finding says enough to write its failing test.
  - **The suites.** The tree was `df01812`, unchanged, so `make check` and `make e2e` were not
    run again: the coordinating session ran them on this tree on 2026-12-14 (`make check` 2,225
    backend tests and 528 of the app, `make properties` twice with 41 tests, `make e2e` 399 of
    399; its figures, not this session's). **`make properties` three times more, 2026-12-14: 41
    passed each time,** in 34.8, 34.4 and 35.7 s; the load average was 4.20 before the first,
    4.86 after it, 6.27 after the second and 10.01 after the third. Not an idle machine; no
    failure, none that named `too_slow`.
  - **The backend's numerics** (reviewer A; scripts on made-up inputs, through the application's
    own functions):
    - **A ticket of some hundred contracts stalls the whole backend** (`pricing/margin.py`,
      `pair_group`, lines 470 to 503, and `_min_cost_assignment`, line 298; reached from
      `analysis/ticket.py`, `_requirement`, in every evaluation, on the event loop:
      `analysis/tickets.py`, `_evaluate`). The margin pairs one row for each short contract, not
      for each leg, in pure Python, and the time grows with the cube of the count. Found twice,
      by the numerics' reviewer and from the page by the ticket's. **Confirmed, computed by the
      reviewing session** through `group_requirement`, an SPX iron condor of q units (load 1.2 to
      1.4): 50 units 0.03 s, 100 0.20 s, 200 1.83 s, 300 6.45 s for one evaluation. The
      reviewers' figures: a put credit spread of 1,000 took 127.4 s; from the page `/api/health`
      was silent 0.5 s at 100 condors, 2.6 s at 200, 8.3 s at 300; 300 condors with a held leg of
      1,000 gave no answer for 3.5 minutes and the process had to be killed. Every window
      freezes, the chain too. A quantity is bounded at 1,000 contracts a leg (`ticket.py`, line
      101), far above where it stalls. Read, not tried: the working ticket is in the state file,
      so the backend blocks again after a restart once a page shows the symbol. Random costs are
      fast; the slow case is the real one, where all rows are equal. Every timing of an
      evaluation in `docs/measurements.md` is of one contract a leg, and no test has a quantity
      above a few units. The code is WP-1.3's. Proposed: pair by the legs' quantities, keep the
      margin off the loop or bound it, and time a large quantity where PRF-01 is taken.
    - **POP gains a flat piece that lies on a P/L of zero, from 10 index contracts on**
      (`pricing/implied.py`, lines 129 and 190; `pricing/payoff.py`, `PROFIT_TOL`, line 65, and
      `_crossings`, lines 301 to 305). Ten put butterflies 5950/6000/6050 typed at a net price of
      0 say POP 61.68 %; one butterfly says 22.33 %; the breakevens are the same (5950 and 6050),
      and the probability below 5950 is 39.35 %. The computed P/L at a price of zero is 1.86e-9
      dollars, above the threshold of 1e-9, so the flat piece from 0 to 5950 reads as a profit.
      **Confirmed: reproduced again.** Of 2,000 made-up entries each: a put butterfly at 0 is
      misread 39 times at 10 contracts at 6,000, 440 times at 100; a put debit spread typed at
      its width and a box 0 times at 10 and about 300 at 100; never at 1 contract, never at a
      price of 50. It needs a typed price: a market's mids do not make one. This is the item
      "the profit threshold of a very large ticket" of section 10, found nearer and wider.
    - **The expected P/L of a ticket with later legs is biased by the scan's step**
      (`pricing/payoff.py`, lines 62 to 64 and 256 to 270: 600 steps from 0 to three times the
      price, half a percent of the price each). A long call calendar at the money at 6,000, 7
      against 14 days, entered at the model's own value on a flat smile of 16 %, says an expected
      P/L of +8.97 dollars where the sum over the curve itself is 0.00; a short put calendar
      -7.19; 1 against 2 days +3.59; 30 against 60 +6.10; at 600 a tenth of these. The CVaR at
      5 % of a calendar that expires in 3 hours is 48.6 dollars too mild. POP does not move.
      **Confirmed: the computation run again, the same figures.** A few tenths of a percent of
      the debit, always towards the later legs that are bought: near the model's value the sign
      of the number is the scan's. The sums are tested against an independent integration for one
      expiration only.
    - **A short strike on the highest fitted strike is "beyond the fitted strikes" in one fit of
      seven** (`analysis/implied.py`, `_prices`, lines 203 to 206, and line 175): the strike read
      back from the forward and the logarithm is 6599.999999999999. A short 6600 call has
      `estimated` and "6600 lies above the fitted strikes" on `below` and `touch` in 87 of 600
      fits, by the fit's forward alone; the mark comes and goes. **Confirmed: reproduced again.**
      Only a level exactly on the fit's first or last strike.
    - **The note "the worst outcomes are all the same result" is lost at ordinary sizes**
      (`pricing/implied.py`, line 129, and lines 241 to 248; `analysis/implied.py`, line 610,
      the bare 1e-9). A put credit spread 5900/5800 whose maximum loss holds 21 % of the
      probability: the note is missing in 72 of 500 made-up credits at 3 contracts, 74 at 50, 63
      at 100; none at 1, 10 or 30. The kink beside the flat piece has a value some floats lower
      than the piece, and the rule of one level joins the two ends of one piece only. The CVaR
      then lies above its level by up to 3.4e-7 dollars. **Confirmed: reproduced again.** The
      value is right to a millionth of a dollar; the note is what is lost. Not the known case of
      two wings, and not at 9.4 million dollars: 16,000 are enough.
    - **A held leg that a new leg of the same contract closes still has its "short strike"
      rows** (`analysis/implied.py`, `_levels`, lines 498 to 502, takes every leg below zero; the
      assignment flags net a contract first). Two rows too many. Confirmed by reading. WP-1.4's.
    - **Doubts of the reviewer, not confirmed:** `units_of` gives 100 dollars a point whatever
      the multiplier (`analysis/ticket.py`, lines 762 to 773), which is wrong for the first
      contract of another size; no served kind has one today.
  - **The backend's concurrency** (reviewer B; the whole backend on the fake broker and the
    virtual clock, through the tests' own rigs):
    - **A set that is asked beside others waits for the turn of the timer, 30 s, on a moving
      market** (`analysis/surface.py`, `_judge`, line 1234; `_fitting`, line 1319; the look, line
      1145). The ask wakes the look, which fits at once, before the new pairs have a value, and
      writes them into `fit_subs`. When the values come a second later, "a set that only got
      back the pairs it had at the last fit" makes no fit due, and the core's at-the-money IV,
      which the wings wait for, comes with the next turn of `refresh_s`. A newly chosen date of
      the payoff has no probability for 31.75 s (5 of 5 dates on a moving market; 1 of 5 on a
      still one); a calendar whose leg is moved to another expiration has no market-implied POP
      for 30.5 s; rows of the expiration list that scroll into view wait 31.5 s for their forward
      and their own at-the-money IV. The reason said meanwhile: "its wings wait for its
      at-the-money IV". **Confirmed: the dates and the calendar run again, the same counts;**
      the rows are the reviewer's. With `fit_subs` holding only the pairs that had a value (a
      trial in a copy) every date took 1.75 s. On a real process and a real clock the stores'
      reviewer saw 32.0 to 33.0 s in four runs, and 2 s with the chain open on the expiration.
      An expiration whose row already has an at-the-money IV is not held up. The rule is of
      WP-1.5R, part 1. The service tests run on a still market with `refresh_s = 5` and wait up
      to 90 s; the browser tests allow 45 s. This is the item "the first probability of a newly
      chosen date" of section 10.
    - **A queue of sweeps longer than the share of a minute gives a batch up as "not sent"**
      (`analysis/interest.py`, `SEND_S = 30`, lines 93 and 404, against the share in
      `broker/limits.py`, lines 262 to 278). Ten batches of 200 use the 4,000 changes of the
      share in about 30 s; the eleventh waits 30 to 36 s for its share and is given up at 30.
      With twelve expirations of SPX asked, three read "not collected, asked again" on the way,
      with 474 or 574 of 674 figures, the stream connected and no rate error. It mends itself
      when a view states the expiration again; if the view was closed, 200 contracts stay
      without a figure. **Confirmed: reproduced again.** The share was seen on the virtual clock
      only (known); this is that run going wrong.
    - **After a return of the stream "resubscribing" and the fast rate last until a waiting
      sweep's chunk has gone** (`subs/local.py`, lines 772 to 776 and 846 to 854): every pair of
      the views was sent 0.5 s after the return, and the status said "Stream resubscribing", with
      every change at 1,000 a second, for 27 s more. **Confirmed: reproduced again.** The
      minute's cap holds all the same.
    - **The reviewer's, not confirmed:** `[interest] change_share` below 0.0125 loads and then
      every sweep fails with a trace in the log (`config.py`, line 452; reproduced by it). An
      expiration whose answers state an earlier day after 07:45 reads as one that no view asked
      (`interest.py`, lines 201 to 207; read, a doubt: the fake cannot say whether the feed does
      it). Strikes listed after an expiration's sweep are not asked that day (lines 238 to 240;
      read). uvicorn's own WebSocket ping, 20 s and 20 s by default, closes a client that
      answers no ping before the channel's own 30 s, and is written nowhere (read).
    - **Bearing on what was found right:** the fit at a return and the feed's ingest assume
      that the event loop runs. With the margin's stall they were not tried.
  - **The page's stores and requests** (reviewer C; the page driven in Chromium against the
    suite's backend):
    - **The payoff keeps the answers of a ticket that no longer asks them**
      (`stores/payoff.svelte.ts`, `drop`, line 378, and `take`, line 388: an answer goes only
      when another ticket comes or the next of its kind does). After Clear, or with every leg
      left out, the badge says "No leg counts: the ticket has no payoff" and the graph still
      draws the condor's lines, the pointer window still says "At expiry $3,000" and "36.0 % /
      64.0 %", and the Table view keeps its 25 rows, for good. A covered call whose call is left
      out keeps "At expiry 39.5 % / 60.5 %, Market-implied" of the ticket before, read at the
      new price, without a date and **not muted**, while the probabilities panel beside it shows
      dashes. Found by the stores' and the payoff's reviewers. **Confirmed: the lines read, both
      screenshots seen.** Against the rule that a leg that does not count is in no figure. The
      browser test checks the badge and that nothing is asked, not what stays drawn; the store
      has no unit test.
    - **The close button of a refusal does nothing when two questions are refused** (the same
      file, `hush`, line 247, takes the key of the last refusal held; `refused`, line 237, shows
      the first). The known 422 of a smaller `grid_prices` refuses the grid and `below`
      together. Confirmed by reading; reproduced by the reviewer with made-up refusals.
    - **"asking…" for ever while nothing is asked, and why is not said** (`lib/payoff/asking.ts`,
      `blocked`, line 83; `lib/payoff/words.ts`, line 280). A ticket with a leg without values
      (a strike the chain does not list, typed as a held leg) shows "asking…" and asks nothing;
      with an older grid drawn the word is "updating" and the old lines stay. Before part A's
      gate the 503 said the reason. Confirmed by reading; reproduced by the reviewer.
    - **After a restart of the backend on the fake or a replay the grid is not asked again**
      until the new time of the data passes the old one (`asking.ts`, line 146: "greater", not
      "other"): 39.8 s seen, and the old lines are drawn as current. Not on the live broker.
      Confirmed by reading.
    - **The reviewer's, not confirmed:** a working ticket deleted in another window stays on the
      page with its legs and its marks where the selection did not name it
      (`lib/ticket/working.ts`, line 225; reproduced by it, and seen once by the ticket's
      reviewer). The auto range has no hysteresis: where a side stands on a step of its ladder
      the range goes back and forth with the ticks, each change a grid and a `below` at once
      (`lib/payoff/range.ts`, line 54; computed on a made-up market, 89 to 458 changes in one
      crossing; not reproduced on the fake, whose forward does not jitter: the size hangs on the
      real forward). `BELOW_REFRESH_MS` of 10 s is a constant of the page against `[ticket]
      dated_s`, which may be set down to 1 s (read). A queued edit lands on the ticket that is
      followed when its turn comes (read; it needs two windows and two tickets of one symbol).
  - **The screens: the ticket, the probabilities, the top line** (reviewer D; the page driven in
    Chromium, screenshots read):
    - **An entered limit outlives its legs and prices the next ones**
      (`components/ticket/LimitControl.svelte`, line 21: "no new legs" is `units === 0`;
      `analysis/ticket.py`, `units_of`, line 762, never gives 0; `lib/ticket/step.ts`,
      `removeLeg`, keeps the limit). A put spread with a limit of 12.50 cr; both legs removed
      with the bin; one click on the ask of a call at 169.45 db. The ticket then shows the limit
      "12.50 cr", max loss "$1,250" (positive), BPR "−$1,250", P/L now "$18,195", POP "100.0 %":
      the bought call is counted as sold for 12.50. On held legs alone, or where no leg counts,
      the field is enabled, shows nothing of what is typed and keeps it for the first new leg.
      **Confirmed: the lines read, the screenshot seen.** The limit is outlined as entered, so it
      can be seen; every figure of the panels and the payoff is wrong until MKT.
    - **The ticket's mid of a debit is rounded to the bid's side** (`lib/ticket/panel.ts`,
      `priceOf`, line 186, rounds the signed value; `limitStep`, line 415, steps the unrounded
      one). A call quoted 1.06 at 1.07: the row says mid "1.07 db", the ticket "1.06 db"; "one
      cent more" gives 1.08. 100 shares of SPY at 599.61 and 599.62: the ticket's mid is the
      bid. **Confirmed: computed again.** One cent, on the first step from the mid, on about
      three of four single legs of a one-cent market and nearly every ticket of stock. The unit
      tests use mids off the half cent.
    - **The stock row's quantity control opens without the focus, and Esc in its field sets
      what was typed** (`components/QuantityControl.svelte`, lines 99 to 100, 111 to 121, 185;
      `TicketPanel.svelte`, line 802). The keys do nothing until a Tab; +100 shares, 700 typed,
      Esc: the leg is +700. Esc confirmed by reading; the focus is the reviewer's, reproduced.
      The browser tests of stock use clicks and `fill`.
    - **Save under a generated name replaces another saved ticket, without a word.** Two
      decisions together: a copy of the same name, underlying and source is replaced, and the
      generated name holds no strikes. Two condors of one expiration: the first is gone. The
      reviewer's, reproduced; each rule is as decided.
    - **Smaller, the reviewer's:** the stock row's mid is cut with "…" at 1440 by 900, and from
      $1,000 its last digit is lost (`TicketPanel.svelte`, lines 1016 and 1126); early
      assignment is not muted with the rest; the probabilities panel is blank for shares alone
      or where nothing counts; a level's row says the title of Below on every cell; gamma's
      title says "in dollars"; "−0.00" on a Greek; a new leg at zero hides the held mark in the
      chain; the information box is cut 11 px at 1024 by 600; a refusal's raw words
      ("body.body.legs.4.quantity: Input should be a valid integer"); the replica's POP at
      exactly 99.5 is "100 %", and below 0.5 "0 %" where `tt` expects "< 0.5%"; "Platform
      repli…" at 1440 wide.
  - **The screens: the payoff** (reviewer E; the page's own modules run on made-up tickets, and
    the page driven in Chromium):
    - **With strikes on 5 the line at expiry is not the payoff from a range of ±20 %**
      (`lib/payoff/sizes.ts`, the ladder at line 26 and the fallback at line 72). The prices
      step by a step of a ladder that divides every strike, 5 then 10 then 25; when no step
      keeps the count within 400, the grid is 400 evenly spaced prices and the kinks are cut. An
      SPX butterfly 6000/6005/6010 at a debit of 0.40: the ticket says max profit $460 and max
      loss −$40; at ±15 % the pointer at the three strikes says −$40, $460, −$40; at ±20 % it
      says $62, $174, $109, and the drawn peak is about $225. A 5-lot vertical 6005/6030 is $751
      off at ±20 %; a condor $124; NDX with strikes on 10 already at ±10 %. A step of 5 fits up
      to ±16.7 % with four legs, ±10.2 % with eight. **Confirmed: the computation run again,
      the screenshot seen.** The table's cells stay exact, but its rows then stand on prices
      such as 8,744.3609. The requirements say the line is exact (WP-1.7, part A, D6); the
      module's header says the cut of adjusted strikes only; the WB-10 test has strikes on 100.
    - **The floor of the IV shift is reached without a word** (`pricing/payoff.py`, line 154;
      the grid's answer has no field for it). At an IV near 14 % the shifts −14, −20 and −30
      give the same values to the cent, and the control, the line's name and the table's legend
      say "−30 pts". Confirmed by reading; reproduced by the reviewer.
    - **The line of the date of an older shifted answer is drawn over a newer grid's prices**
      (`PayoffGraph.svelte`, lines 82 and 137: the prices from the plain grid, the values from
      `store.dated`). With a shift set and the range changed, the old line is stretched until
      the shifted grid answers: a frame or two unheld, for as long as that answer is slow or
      refused. Confirmed by reading.
    - **Each step of the date and each switch of the model mutes the lines and the table**
      (`stores/payoff.svelte.ts`, `updating`, line 233, counts the key of `below`). The table
      holds no probability. One frame on the loopback; for the 32 s above when the date is new.
      Confirmed by reading.
    - **The P/L axis loses the minus sign of a loss of seven figures** (`PayoffGraph.svelte`,
      line 365: a column of 64 px). The reviewer's, reproduced.
    - **Esc leaves the maximised panel while the window is pinned** (`PayoffPanel.svelte`, lines
      296 to 300: a manual popover does not count as open). Confirmed by reading.
    - **The grid's `estimated` is read by nothing on the page** (`api/ticket_routes.py`, line
      135). Confirmed by a search.
    - **Smaller, the reviewer's:** maximised without a ticket the panel says to click in the
      chain, which is hidden, and the range says "±90 %"; the information box describes the
      table of before the owner's look ("five dates between"); "−0.0 %"; half dollars rounded
      towards profit; the pointer's price in two decimals on a grid of 0.025; a table of 4 rows
      where a round step of 800 fits; `prf02.spec.ts` asserts `missed < steps`, so 19 of 20
      steps may be missed, while its header says each step was seen.
  - **The verdicts on what the sessions left for the review** (section 10, the list of
    2026-12-14):
    - *The profit threshold of a very large ticket typed at a net price of 0:* a fault, nearer
      than known: from 10 index contracts, and any typed price that puts a flat piece on zero.
      Rare in use; when it happens POP is wrong by the whole flat piece. Proposed: one tolerance
      that the line carries, relative to the gross dollars of its terms, read alike by the
      line's figures, the breakevens and POP (the reviewer's rule misread none of 216,000
      lines, where 1e-9 misread 3,191). To decide with the payoff's rule, since the comparison
      with OptionStrat reads the same breakevens.
    - *The atom of two flat pieces a float apart, and its note:* the value is right. The atom
      named is that of one wing (12.11 % said, 24.87 % for both); nobody reads it today. The
      note is lost far below 9.4 million dollars by another cause (above). Small. Proposed:
      values within `LEVEL` are one level over the whole line, and the note reads `LEVEL`.
    - *numpy's warnings as errors:* not a fault. With `-W error::RuntimeWarning` 2,147 backend
      tests passed and none failed (the reviewer's runs, in pieces). Proposed: the suite runs
      so, one line of the pytest settings. The eight `np.errstate` blocks stay quiet by their
      decision, and a worker of the real pool does not inherit the filter.
    - *The replica's simulation asked again at every edit:* no wrong number; P50 and CVaR say
      "not computed yet" and one run more goes to the pool for inputs that are the same.
      Small. Proposed: the run is keyed by the signature of its inputs, not by the revision. May
      wait until after R1.
    - *Save's snapshot after an evaluation that failed:* reproduced only with an error put in
      by hand: the body of 2 legs was saved with a snapshot of 4. What a person loads is right;
      the stored record of the market is not. No error left `evaluate` by itself in 10,000
      ordinary tickets. Small. Proposed: `save` evaluates again, or refuses, when the
      evaluation's revision is not the ticket's. May wait until after R1.
    - *The first probability of a newly chosen date, about 39 s:* a fault of the surface, not
      the design, and the same rule delays a calendar's POP and the list's rows (above). The
      backend has the values after about 32 s; the page's 20 tries a second apart end just
      before and its next question comes 10 s later. In market hours every time.
    - *The canvas drawn again at every evaluation:* not a fault. 26 draws in 10 s, 0.2 ms of
      script each (seen); collapsed it paints nothing, hidden it draws nothing, and the table
      does not follow the evaluations. The steady redraw is what makes the canvas sharp again
      after a move to another screen: nothing listens for the pixel ratio. Proposed, small:
      keep the identity of the strikes, the breakevens and the band while their content is the
      same, then listen for the ratio.
    - *The panel asking 12 grids and 6 probabilities a minute while collapsed:* waste, and
      against SUB-05 where a date is chosen. `collapsed` never reaches the store. Each grid's
      answer was 133 kB. With the date at now no pair more is held; with a date chosen the
      collapsed panel holds the smiles around it, 422 pairs against 237 (seen once), for as
      long as it stays collapsed. Proposed: a collapsed panel asks nothing and asks at once
      when opened. That changes "current when opened", which is as built and not decided.
    - *The status bar on two lines at 800 wide:* not a fault of the live screen. The mark
      "SYNTHETIC DATA" takes 129 px and makes the bar 817 px; without it 672 (computed from the
      measured parts, not seen: nothing is live). Maximised, it costs 22 px of the payoff and
      cuts nothing. Proposed: leave it.
    - *Firefox's accessibility test of the made-up chain:* the test's budget, not the page. It
      runs seven analyses of axe under the default 30 s, where its neighbours set 60 and 90 s.
      A timed copy in Chromium at a load of 7.4 took 20.6 s, 19.1 s of it in axe and 0.9 s in
      the page's steps. Firefox itself was not run. Proposed: 90 s for this test.
    - *Asked beside the list:* the fault of accessibility of more than four legs (From WP-1.6Z)
      is gone on today's markup, with five and six legs; the area that scrolls is one more stop
      of the Tab key.
  - **The owner's questions, across the areas:**
    - *The legs that count:* no reader on either side tests a quantity to decide whether a leg
      counts; the readers that test one read its sign or a sum, behind `counted` and `counts`.
      The rule is broken in its effect in three places: the payoff's kept answers, the limit
      kept for legs that are gone, and `units` of 1 where no leg counts.
    - *Two models, and the replica as it is:* held. The replica reads the broker's figures and
      the mid of a leg without a quote (marked); nothing of the broker's IV reaches
      `market_implied`; each number names its model on the wire and on the screen, also an older
      answer after a switch. `pricing/tastytrade_replica.py` is unchanged since `50f4233`; it
      was not compared with `../tt` by a reviewer (the tests marked `captures` do that).
    - *GEN-09:* outside `s3t.broker.tastytrade` stand the pacer's defaults (`broker/limits.py`)
      and the 07:45 of the open interest's day (`analysis/interest.py`), each with its reason
      written there, and the replica's model name.
    - *The constants of a rounding.* `CENT` (0.01): `_moves` alone; holds at every size tried.
      `LEVEL` (1e-6 dollars): the two ends of one piece, not a kink beside it (the lost note),
      and the atom is gone again near a P/L of 1.5e11 (known). `PROFIT_TOL` (1e-9): four uses
      that do not agree on a flat piece (POP reads its lower end, the breakevens both ends);
      stops holding at 10 contracts at 6,000 and 100 at 400. The bare 1e-9 of the note: stops
      at 3 contracts at 6,000. `1e-12` and the rounding of a breakeven to 9 decimals: hold. The
      page works out no breakeven and no POP of its own; its constants are relative (`ON_STEP`
      1e-7, `interpolate.ts` 1e-9 of the top price) or of drawing (`marks.ts` half a cent a
      step, `scale.ts` one dollar), and its roundings disagree only on the half cent (above).
      The grid is rounded to the cent, so a flat piece that POP takes for a profit is drawn at
      0.00.
    - *What a test allows.* The 45 s of `DATED_MS` hides the surface's wait, and the test passes
      if the one-second tries do not work at all. The 3 s of `RACE_MS` leaves out any 404, 422
      or 503 of `grid` or `below` after an edit of the test, whatever its cause; a check for "no
      refusal" right after an edit passes before one could come. The CVaR's properties allow
      1e-7 of the line's scale, and draw quantities up to 3 at a price of 412. `errors` leaves
      out every console error whose text holds "401". The figures on the page are mostly matched
      by their shape. The clearing after a browser test swallows its own failure. The stores in
      runes have no unit test.
    - *While nobody looks.* A hidden page holds: 60 s hidden, no REST call, the pairs to 0, all
      back when shown (the Status screen asks `health` and `features` every 30 s while hidden;
      no broker). A collapsed payoff asks as an open one (above). The chain behind the
      maximised payoff keeps its view: 180 pairs and its rows written; as decided (P5), and
      against the letter of SUB-05's "shown". Proposed: keep it and say so in SUB-05. The
      backend has no notion of a hidden page for REST: a `below` at a date keeps the expirations
      around it asked for 15 s, whoever asks.
    - *"As built" against the code.* The line exact between two prices (requirements, WP-1.7
      part A, D6): not without a step of the ladder. The surface's header, "waits for its quotes
      and not for a timer": not for a set asked beside others. The note of the same result "also
      where the two ends differ by a rounding": not at the kink beside. The feed's header,
      "resubscribing until everything granted was sent": until the plan is empty. The
      interest's header names two causes of an unsent batch; the share is a third.
      `lib/live.ts`, "no screen has a rule of its own": the chain's cells and the payoff panel
      each write it once more, with the same meaning. The information box of the payoff's table;
      the comment of `Workbench.svelte` on which ticket is followed; the comment of the limit
      control; WP-1.6, detail 5, "as the platform writes them", at 99.5 and below 0.5.
  - **Read and found clean:** the sums of one expiration against an independent integration (13
    structures, POP within 0.0015 points), tails on the edge of an atom, `touch` against mpmath,
    bounds and order on 10,000 ordinary tickets, a level at a price of 0, the three texts on the
    numbers they belong to, the units and signs of the wire; the fit at a return against the
    fit by age (seven orders of drops, no fit said live on quotes older than the session), the
    minute's cap of the pacer, `Demand.own`, the day's rule across a restart, the rule of a
    `Change`, the 130 s; the connection, the topic stores and the live rule (it reads no clock
    of the page), the working ticket's queue (it cannot stall; a late answer is dropped), the
    book; the rows keyed by contract, the typed limit, the Tab order, axe with six legs; with a
    step of the ladder the pointer, the marks and the table agree with the exact payoff to the
    cent, and the window and the table agree to the last digit.
  - **What the tests cannot show:** every quantity of the suites is a few units, so nothing
    that grows with size is seen (the pairing, the constants, a seven-figure axis); the service
    tests run on a still market with a short `refresh_s` and long waits, so a wait for the
    timer passes; the fake's forward does not jitter and its time of data starts again at a
    restart; the browser tests use SPX with strikes on 100 and one contract; no test samples
    the frames between a control and its answer; the stock control is tested by clicks, the
    limit by steps from an entered limit, the mids off the half cent; the payoff's store is
    held by the browser suite alone.
  - **Not reviewed:** Firefox and WebKit (every reproduction is Chromium's), the light theme
    beyond the suite, touch, Safari itself, a screen reader, a LAN; anything live or on real
    quotes; `analysis/chain.py` beyond its view and its flush, the fake's ticks beyond their
    diff, the Status screen and the chain's components beyond their diffs, the generated code,
    the tools, the browser specs in full; the documents' "as built" beyond where a reviewer
    passed. The WB-10 test's console error in WebKit (From WP-1.7S, S1 and S2): no cause
    found. The margin's stall on the fit at a return and on the feed's ingest: not tried.
- From WP-1.7R, part 1a (2026-12-14; the backend's numbers, in `backend/` alone: no wire, no
  page, no replica, nothing of the surface, the open interest or the feed). The plan was approved
  by the owner the same day with its five proposals as proposed; the decisions are in the
  requirements, section 3, "WP-1.7R, part 1a". Built in one session, in the order A, then B, C,
  D, F, G and E. Each fix began with a test that failed for the reason found, but where a line
  below says otherwise.
  - **Every finding of the part, and its test.**
    - *A ticket of some hundred contracts stalls the whole backend* (A). The margin is paired by
      the legs' quantities (`pricing/margin.py`, `_transport`). Tests, `tests/pricing/test_margin.py`:
      `test_the_pairing_by_quantities_gives_what_the_pairing_by_contract_gives` (a property; the
      source's pairing, kept unchanged in `_margin_oracle.py`, is the oracle),
      `test_where_the_source_hangs_on_its_solver_the_order_of_the_series_decides` (three pinned
      positions with what each pairing gives), `test_the_work_of_the_pairing_does_not_grow_with_the_quantity`
      (the solver's paths counted at 1, 100 and 1,000 units, no clock),
      `test_the_largest_book_a_ticket_can_hold_is_paired_at_once`;
      `tests/analysis/test_ticket.py`, `test_the_most_contracts_a_ticket_takes_are_evaluated_at_once`;
      `tests/analysis/test_ticket_service.py`,
      `test_a_working_ticket_of_the_most_contracts_in_a_state_file_opens` (written by one run of
      the backend, opened by the next). **Not seen failing:** the four tests at 1,000 units, on the
      old code: one call takes minutes there. The timing before is that evidence (270 s for one
      evaluation; `docs/measurements.md`).
    - *POP gains a flat piece that lies on a P/L of zero* (B). `tests/pricing/test_implied.py`,
      `test_ten_butterflies_typed_at_a_net_price_of_zero_have_the_pop_of_one` (seen failing: 59.86 %
      for ten against 18.42 % for one, on the test's flat smile; the computed P/L at zero is the
      review's 1.862645149230957e-09); `tests/pricing/test_payoff.py`,
      `test_a_flat_piece_on_zero_is_no_profit_at_ten_contracts` and the property
      `test_a_typed_net_price_is_read_as_exact_arithmetic_reads_it` (against fractions).
    - *The note "the worst outcomes are all the same result" is lost at ordinary sizes* (C).
      `tests/analysis/test_implied.py`, `test_the_note_of_the_same_result_is_said_at_every_size`
      (seen failing at 3, 50 and 100 contracts, passing at 1, 10 and 1,000, as the review said).
      `test_two_flat_pieces_a_float_apart_are_one_atom_and_the_value_is_right` is the test of
      2026-12-10 that recorded the atom of one wing: changed on the owner's word (the plan's D5).
      The pinned examples and the two properties of the CVaR are unchanged and pass.
    - *A short strike on the highest fitted strike is "beyond the fitted strikes" in one fit of
      seven* (D). `test_a_short_strike_on_the_last_fitted_strike_is_not_beyond_the_fitted_strikes`
      (seen failing: 105 of 600 forwards). It needs a price of 6,000: at 500 the strike reads back
      exactly, which is why a first form of the test at 500 passed on the old code.
    - *A held leg that a new leg of the same contract closes still has its "short strike" rows*
      (D). `test_a_held_short_leg_that_a_new_leg_closes_has_no_short_strike_rows` (seen failing).
    - *The expected P/L of a ticket with later legs is biased by the scan's step* (E).
      `tests/pricing/test_implied.py`: `test_the_sums_of_a_line_with_later_legs_are_the_curves_own`
      (eight spreads in time; each asserts what the scan said, +8.97 for 7 against 14 days, and
      that the sums on the curve's own points are the test file's own sum to half a cent),
      `test_the_mean_of_the_worst_of_a_calendar_that_expires_in_hours`,
      `test_the_sums_of_a_curve_at_some_hundred_contracts`,
      `test_the_probability_of_profit_of_a_calendar_is_the_scans`,
      `test_a_curve_without_a_distribution_to_lay_points_on_keeps_the_scan`;
      `tests/analysis/test_implied.py`,
      `test_a_calendar_at_the_models_own_value_expects_nothing_to_the_cent` (the evaluation of a
      ticket, at 1 and 300 units). The curve and its sum in the pricing test are the file's own:
      its own Black formula and the lognormal's density on 400,001 points.
    - *An entered limit outlives its legs and prices the next ones* (F; the backend's half).
      `tests/analysis/test_ticket.py`, `test_a_limit_does_not_outlive_the_new_legs_it_was_entered_for`
      and five new cases of `test_the_units_of_the_new_legs` (seen failing). Two old cases of it
      said one unit of 100 dollars for no new leg and were changed. The page's half is part 3.
    - *numpy's warnings as errors* (G). One line of `backend/pyproject.toml`. No test of its own:
      the whole suite runs under it.
    - *The constants of a rounding.* `PROFIT_TOL` is the default of a line written by hand only;
      the bare 1e-9 of the note is `LEVEL`; `LEVEL` is one level over the whole line. **Carried,
      known:** `LEVEL` is 1e-6 dollars at every size, so the atom is not seen near a P/L of 1e11
      dollars (the value stays right).
    - *What a test allows.* The CVaR's two properties stay as they are (1e-7 of the scale,
      quantities up to 3 at 412). Beside them,
      `test_the_numbers_keep_their_order_at_some_hundred_contracts`: quantities up to 500, prices
      of 412 and 6,000, mids on half cents, a typed net price, the line as the pricing core makes
      it, 1e-9 of the scale, and twice the ticket made as twice the quantities.
    - **Carried, not built:** the reviewer's doubt that `units_of` gives 100 dollars a point
      whatever the multiplier (not confirmed; no served kind has another multiplier).
  - **Measured** (`docs/measurements.md`, four rows of 2026-12-14). An evaluation of an iron
    condor: 2.2 ms at 1 unit, 203 ms at 100, 270 s at 1,000 and 239 s at 300 with a held leg of
    1,000 before; 2.2, 2.3, 2.3 and 5.5 ms after. What the market-implied numbers add to an
    evaluation of a calendar of SPX: 15.0 ms before the curve's sums, 23.3 ms after, the longest
    evaluation 27.9 ms against the 50 ms of PRF-05. The plan estimated 4 ms more; it is 8.
  - **As built: ten details, decided by the owner on 2026-12-14 after the part was committed,
    each put as a question with its background and what it changes. Every one as built, but
    the ninth, which was mended.**
    1. The points of a curve's sums are laid out between the strikes, an even count of steps on
       each stretch, and go on to 24 deviations each way at 4 a deviation. The plan had one grid
       of 8 deviations with the strikes put in. It took the error of 30 against 60 days from
       0.012 dollars to 0.00004.
    2. The curve's sums cost 7 to 8 ms an evaluation and not the 4 estimated. Proposed: leave it.
       If it is to be less: the second sum's search for the level could start from the first's.
    3. A body is read without a limit that has no new leg to belong to (`from_json`), not only
       stored without one (`check`): for a body stored before.
    4. `units_of` asks `Leg.counts` itself, so a leg at zero or left out is in no unit whoever
       calls it.
    5. The threshold of a profit moves a POP whose breakeven lies on a slope by some 1e-10 (seen:
       4.4e-10 on a calendar): the threshold is some millionths of a dollar where it was 1e-9.
    6. `PROFIT_TOL` stays, as the threshold of a line that names none (the tests' own lines).
    7. The gross of a curve's threshold is taken at the scan's points before its refinement.
    8. A level is "on" the fit's first or last strike within 1e-9 of forward moneyness
       (`ON_THE_EDGE`).
    9. The oracle's property. **As first built it had a gap,** found while this question was
       written: it held that the cost of each right's pairing is the source's, and that with the
       same pieces both requirements are the source's; a position with other pieces it took for
       a tie and compared no further. A fault of the rules after the pairing (the condor, the
       strangle, the lizard, the stock units, all rewritten on counts) that kept the cost would
       have passed as a tie. **Mended on the owner's word, in the tests alone:** the property
       compares the two solvers' pairings themselves, counted by series. Where they pair alike
       and no order is open, the pieces and both requirements must be the source's. A search of
       499,918 drawn positions found no fault: 499,249 such positions, none different. **It
       found a second place where the source hangs on its solver,** which the header had not
       said: the order of verticals of one short series against two long series of one strike
       in two settlements (5 positions with other pieces; one of the three pinned cases is of
       this kind, and was taken for a tie of pairings before). The header of `pricing/margin.py`
       and the requirements say both kinds now. `make check` once more on that tree: the line
       below.
    10. A new command, `tools/timings.py sized`, with its line in `CLAUDE.md`.
  - **The runs of the close (2026-12-14):** `make check` twice on the final tree, 2,267 backend
    tests (2,234 before the part) and 528 of the app each time; `make properties` five times, 44
    passed each time, in 34.5, 33.6, 34.0, 34.2 and 34.4 s; the load average was 2.11 before the
    first, 1.74, 1.78, 1.62 and 1.68 before the others and 1.77 after the last; no failure, none
    that named `too_slow`. `make e2e` once in full: 399 of 399 in the three engines, 12.9 minutes
    (load average 1.71 before, 2.63 after). No browser test failed on a changed number.
    **After the oracle's property was mended (the same day):** the margin's properties five
    times with new examples, 10 passed each time (load average 1.7); `make check` once, on the
    tree with the mended tests and the header's text: 2,267 backend tests and 528 of the app
    passed (load average 1.3 before).
  - **Not verified:** nothing live, no real quotes, no page looked at. The four tests at 1,000
    units were not seen failing on the old pairing (above). The oracle covers drawn positions of
    up to eight legs and quantities up to four. The curve's sums were compared with a sum of
    their own on a flat smile only. The 7 to 8 ms that they cost were measured on the synthetic
    market, once.
  - **For `backtester`. Decided 2026-12-14 (owner): a session of its own there;** nothing of it
    is changed from here. Its note is `docs/notes/margin_pairing_for_backtester.md`. On that day
    `backtester` stood at `0a296d2`, the commit the port names, so the two differ by what this
    part changed. Its test settings do not fix the drawn examples, so its own stock property
    can fail there on a drawn tie (read in its `tests/conftest.py`; not seen to fail). After
    that session, a small one here: the port names the new commit. Not started; it waits for
    the owner.
  - **For part 1b.** Nothing of the surface, the open interest or the feed was touched. The margin
    no longer holds the event loop, so what the loop does at a return of the stream can be seen.
    Its tests run with numpy's warnings as errors. An evaluation of a ticket with later legs
    takes about 24 ms on the loop.
  - **For part 2.** No field of the wire is needed by this part. `Line.zero` and the curve's lines
    stay inside the backend. The grid is rounded to the cent as before; a flat piece on zero is
    no profit for POP now, so the two agree.
  - **For part 3.** The limit's field: `units` is 0 where no new leg counts, and the page reads
    that as "no new legs" already (`LimitControl.svelte`, `panel.ts`). The backend answers an edit
    that leaves no new leg that counts with a record without a limit, so `removeLeg` may go on
    sending the limit it has; the page shows what comes back. A new leg that is set to zero or
    left out as the last one takes the limit with it, and stepping it back does not bring it
    back. `per` is 0 there too: nothing may divide by it. The expected P/L and the CVaR of a
    ticket with later legs changed by some tenths of a percent of the debit; POP did not.
- From WP-1.7R, part 1b (2026-12-14; the backend's concurrency, in `backend/` alone: no wire, no
  page). The plan was approved by the owner the same day with its five proposals as proposed; the
  decisions are in the requirements, section 3, "WP-1.7R, part 1b". Built in one session, in the
  order A, D, B, C. Each fix began with a test that failed for the reason found; each was taken out
  again in a run of its own, and its tests failed again.
  - **Every finding of the part, and its test.**
    - *A set that is asked beside others waits for the turn of the timer* (A). The fit keeps the
      pairs that had a value when it took its inputs (`analysis/surface.py`, `fit_took`), and a set
      that got its values is judged by them. Tests, `tests/analysis/test_surface_beside.py`, on the
      moving market with the timer at its default of 30 s, each thing asked 5 s after a fit of the
      timer: `test_a_newly_chosen_date_has_its_probability_without_the_timer` (five dates: 32.0 s
      each before, 2.0 s each after),
      `test_a_calendars_leg_moved_to_another_expiration_has_its_pop_without_the_timer` (30.5 s
      before, 1.0 s after),
      `test_rows_of_the_list_that_come_into_view_have_their_forward_without_the_timer` (31.0 s, 1.0
      s), `test_a_smile_asked_beside_another_is_whole_without_the_timer` (the service alone, with a
      pool whose fit takes time: 31.0 s, 1.0 s). Times of the virtual clock, on a rig that steps by
      half a second; each asserts 3 s.
    - *What the first half of the backend session built stays* (instruction of the part). The
      reviewer's trial is what was built, and it keeps the four. No second fit of the same quotes
      on a market that does not move: `test_the_turn_that_follows_fits_by_its_own_rule_only`,
      `test_a_return_that_fails_and_comes_again` (`test_surface_return.py`), and new,
      `test_on_a_still_market_a_set_asked_beside_another_is_fitted_once_and_not_again` (two or
      three fits for the new smile, none in the two turns after, the turns skipped). The fit by
      age: `test_on_a_closed_market_the_fit_is_made_again_by_its_age` (`test_surface_own.py`). The
      fit at a return: the six tests of `test_surface_return.py`. The gate of the pool:
      `test_every_underlying_due_at_once_leaves_a_worker_and_the_loop_free`. What the rule of
      WP-1.5R was for: `test_a_date_that_moves_over_listed_rows_asks_nothing_of_the_broker`. All
      unchanged, all pass; with the fix taken out the four new tests of A fail and these pass.
    - *Which existing tests would have passed with the fault.* Found by a probe on the unfixed
      source (not kept): at every look at which a set got its values while the fit before had been
      begun with a pair of it that had no value, the time until that set was next fitted. The
      backend's service tests ran once with it (802 tests). In 44 tests such a look came; in 41 of
      them the set was fitted within 2.5 s all the same (read: something else of the underlying
      still filled, and a set that fills is fitted every 2 s). In three a set waited for the timer
      and the test passed:
      - `tests/api/test_ticket.py::test_the_route_of_the_probability_below_a_price`: its date
        waited 30.0 s, on the moving market with the timer at 30. It asked every second, forty
        times. **Tightened:** five times;
      -
        `tests/analysis/test_ticket_needs.py::test_a_question_about_a_date_puts_the_expirations_around_it_in_use`:
        both of its dates, 5.0 s each (the timer's turn there), on the market that does not move.
        It waited 4 s and then 10 s. **Tightened:** 3 s for each, and the second date, which was
        read only 10 s later, is read after 3 s too;
      -
        `tests/analysis/test_independence.py::test_a_number_is_the_same_with_and_without_everything_else`:
        four rows of SPX and AAPL of what it opens beside the ticket, 5.0 to 6.25 s. Nothing in it
        reads those rows' fit: it waits for the feed's sending. Not changed.
    - *Each tightened test fails with the fault put back and passes without it.* So the fault
      showed on a market that does not move too, in the second of them. Read, not traced: the new
      set's own first values count as a change of a quote, and a look between them fits.
    - *A batch that waits for the sweeps' own share is given up as "not sent"* (B). The wait of a
      batch tells a feed that cannot send it from one that will (`analysis/interest.py`,
      `_kept_away`, `SEND_S`, `TURN_S`). Tests, `tests/analysis/test_interest.py`:
      `test_a_batch_that_waits_for_the_sweeps_share_is_not_given_up` (twelve expirations of SPX on
      two pages; before, one read "not collected, asked again" 67 s in, the stream connected and no
      rate error; after, all twelve collected with every figure, the share never above 4,000 in a
      minute, nothing refused by the fake server),
      `test_a_batch_that_has_no_turn_for_ninety_seconds_is_given_up` (a page that scrolls without a
      pause: waited for 90 s, where it was given up at 30),
      `test_the_least_share_that_loads_collects_an_expiration` (a share of 0.05: the second batch
      waits a minute and is collected; before, given up).
    - *Both causes of a batch that really was not sent keep their tests.* The stream away:
      `test_a_batch_that_was_never_sent_is_asked_again`, unchanged. The budget's cut had no test of
      its own: `test_a_batch_that_the_budget_cuts_is_given_up_and_asked_again`, new (it passes
      before and after the fix, as it must).
    - *After a return "resubscribing" and the fast rate last until a waiting sweep's chunk has
      gone* (C). The fill is what was granted when the session opened and counts in no share
      (`subs/local.py`, `_fill`, `_fill_sent`). Tests, `tests/subs/test_feed_fill_end.py`, on the
      virtual clock: `test_a_sweeps_chunk_that_waits_for_its_share_holds_no_fill_open` (900 pairs
      of a view and a sweep that has used its 4,000: the view's pairs at the server and
      "resubscribed" within a second, a view's change after it at 150 a second, the sweep's 800
      when its minute frees),
      `test_a_batch_that_is_stated_after_the_session_opened_is_no_part_of_the_fill`,
      `test_the_pairs_of_a_share_with_room_go_in_their_place_and_are_not_waited_for`,
      `test_a_fill_that_waits_for_the_minute_is_not_over_and_a_pair_let_go_is_not_waited_for`
      (passes before and after: the minute's cap holds the fill open, as it must). Through the
      whole backend: `test_after_a_return_the_fill_is_over_when_the_views_pairs_are_back`
      (`test_interest.py`). The tests of the refill, the share and the refused message pass
      unchanged.
    - *`[interest] change_share` loads with a value that holds no chunk* (D). Refused at the load
      (`config.py`, `Config._share_holds_a_batch`). Tests, `tests/test_config.py`:
      `test_the_sweeps_share_holds_a_batch_and_its_removal`,
      `test_a_chunk_of_the_configuration_is_the_pacers`.
    - *What the event loop does at a return with a ticket of later legs shown* (asked of the part:
      the margin no longer holds the loop). A calendar of SPY shown on the moving market, a return
      after a steady session, the fits in a pool that computes nothing in the loop:
      `test_a_return_with_a_ticket_of_later_legs_shown_leaves_the_loop_free`
      (`test_surface_return.py`). The longest step of a task of the backend is the ticket's
      evaluation, 19.8 to 21.7 ms in five runs in CPU time, against the 50 ms of PRF-05. The step
      timer of the PRF-05 test is a helper of the rig now (`tests/analysis/conftest.py`,
      `backend_steps`).
  - **Measured** (`docs/measurements.md`, 2026-12-14). The first probability of a newly chosen
    date, on the fake broker with the real clock and pool, three runs each: 31.36 s before and 1.66
    s after (medians; the runs of each within 0.01 s). Asked within 2 s of a fit it took 1.66 s
    before the fix too: the fault needs a look that fits. The first market-implied POP and the
    counts of the demand did not move: 0.30 s with a window open and settled and 1.91 s with
    nothing open, before and after; 82, 130, 88, 349, 877 and 382 pairs in the six cases.
  - **The three headers** say what the code does: `s3t.analysis.surface` ("When it fits"),
    `s3t.analysis.interest` (three causes of a batch that is not sent, and the least share),
    `s3t.subs.local` ("It says where it is"), and with it the sentence of `s3t.subs.feed` and the
    record of `open_interest_unsent` in `s3t.analysis.chain`.
  - **As built: eight details, decided by the owner on 2026-12-14 after the part was committed,
    every one as built** (requirements, section 3, "WP-1.7R, part 1b"). For the first the owner
    weighed keeping the fast rate for a share's pairs that have room, and kept it as built.
    1. *A share's pairs that stand behind the last pair of the fill go at the ordinary rate.* The
       fast rate ends with the fill, as decided. A sweep's batch with room in its share, behind the
       views' pairs and with nothing of a lower class behind it, went at 1,000 a second and goes at
       150 now: 200 pairs about a second later than before. With pairs of a lower class behind them
       they go inside the fill, as before.
    2. *The `resubscribed` item says how many changes still wait* (`FillState.pending`; it was
       always 0). A session that opens with nothing granted outside a share says neither word.
    3. *The fill is read from the plan.* A pair of the fill that a notice of the server took back
       counts again until it is sent again, as it did while the plan had to be empty.
    4. *The 30 s of a batch that cannot be sent count without a break.* A stream that comes and
       goes starts them anew each time it is there; the 90 s end the wait then.
    5. *The sweep asks the feed's status at each look at a batch that is not held,* four times a
       second, one sweep at a time.
    6. *The share is counted as the pacer counts it,* `int(share x budget)`, and the chunk is a
       constant of the configuration (`CHUNK` = 100) that a test holds to the pacer's burst.
    7. *The tests of A ask 5 s after a fit of the timer, and assert 3 s.* Asked within 2 s of a
       fit, the look that the ask wakes fits nothing and the fault does not show (the tool's first
       form measured 1.66 s on the unfixed source that way).
    8. *`tools/timings.py demand` asks the date's question every 0.1 s,* where the page asks once a
       second: its figure is the backend's wait, not the page's.
  - **Found, not done.**
    - **A turn of the surface's timer can come up to one turn late.** A look that something woke
      between two turns (a watch that changed what it needs, here a date that lapsed) fits nothing,
      and the wait for the turn starts anew with the whole `refresh_s` (`analysis/surface.py`,
      `_pause`). Seen: 47 s between two fits on a moving market, where 30 were due. Bounded by two
      turns, which is what `old_after_s` allows. The header says so now. Proposed, small: `_pause`
      gives what is left of the turn. **Mended 2026-12-15** ("From the small backend session",
      below).
    - **A return while a batch that was sent waits for its answers** (read, not reproduced: the
      fake answers inside the send). The batch is let go `wait_s` after it was sent, whatever the
      new session has sent again; its contracts then count as silent for `retry_s`. If other
      contracts of the expiration answered, it reads as collected for the day, with empty cells.
      **Reproduced on the fake and mended 2026-12-15** (the same block below).
    - **Decided 2026-12-14 (owner): these two get a small backend session of their own.** No
      wire and no page; it belongs to no part of WP-1.7R and blocks none. What it needs:
      - *Read first:* this block; the headers of `s3t.analysis.surface` ("When it fits") and
        `s3t.analysis.interest`; `_run`, `_pause`, `_wait` and `_look` of the surface;
        `_sweep` of the open interest.
      - *The timer:* a failing test first, on the moving market with the timer at 30 s
        (`tests/analysis/test_surface_beside.py` has the rig and `between_two_turns`): a watch
        that lets something go 20 s after a fit, and the next fit comes 30 s after the one
        before, not 50. Then `_pause` gives what is left of the turn. The sentence in the header
        that says a turn can come late goes again, and the helper's wait of two turns in that
        test file goes back to one. What the first half of the backend session built stays:
        its tests are named above.
      - *The batch:* first try to reproduce it. The fake has a switch that makes a session send
        nothing (`silent`, used by `test_surface_return.py`): a batch that is sent while it is
        on, a drop, and the switch off. Not tried; whether it holds the summaries back is not
        known. If a test shows the fault: when a batch that was sent is no longer held, the
        sweep waits for its send again. If it cannot be shown on the fake, nothing is built,
        and it goes to the forced drop of WP-1.9, where the live feed can show it.
      - *The close:* as of any package (section 1), with each new test 20 times in a row alone
        and in its file, since these are tests of timing.
    - **The comment of `open_interest_unsent` in `chain.proto` names two causes** (the stream away,
      the budget's cut). The third, no turn for 90 s, is not there. For part 2; no field.
    - **`make notlive` and the PRF-05 probe were not taken again.** The fill ends sooner now only
      where a share's chunk waited; the surface's fit at a return is not changed.
  - **The runs of the close (2026-12-14):** `make check` twice, 2,284 backend tests (2,267 before
    the part) and 528 of the app each time, in 461 and 465 s (load average 1.4 at the start of the
    first, 1.7 of the second; the second on the final tree with these documents, but for these
    figures); `make properties` twice, 44 tests each, in 35.6 and 35.2 s at a load average of 2.7
    and 2.3, not an idle machine: no failing input and none that named `too_slow`; `make e2e` once
    in full, 399 of 399 in the three engines in 13.0 minutes (2.4 before, 2.6 after): no browser
    test failed on a changed text or a changed time. Each new test 20 times in a row alone and 20
    times in its file, four loops at a time (18 tests, 7 files, 500 runs, load average 1.6 to 2.6):
    no failure. `tools/timings.py demand` before and after.
  - **Not verified:** nothing live and no real quotes; no page looked at. The refill's live check
    of 2026-12-09 (2,211 pairs in 2.14 s) was not taken again. This session's view: for the rate it
    need not be. The rate and the minute's cap are as they were, and the fast rate now ends sooner,
    never later, so fewer changes go at 1,000 a second than on that day. What the forced drop of WP-1.9
    can show is the word: "resubscribing" over when the views' pairs are back, while a sweep waits.
    The times of the tests are of the virtual clock, counts and no measurements; the tool's are
    measured on the fake broker, whose server answers at once. The share was seen on the virtual
    clock only, as before.
  - **For part 2.** No field of the wire is needed by this part. The comment of field 29 of
    `chain.proto` (above).
  - **For part 3.** **A newly chosen date has its probability about 2 s after its first question:**
    1.66 s measured on the fake broker with the real clock, 2.0 s on the virtual clock (five dates
    of five). It is the rest of its pairs (1 s, `[subscriptions] rest_s`), their sending and two
    fits. Before: 31 to 32 s. A leg moved to an expiration that nothing uses has its market-implied
    POP after about 1 s, and rows of the list that come into view their forward after about 1 s
    (virtual clock). So of the page's tries a second apart the third finds the values, and
    `DATED_MS` near 10 s, as the package text has it, leaves room; how many tries the page keeps is
    part 3's to say. On the live broker the broker's own answer comes on top: the fake answers at
    once (not seen live). What the column says meanwhile is as before: "its wings wait for its
    at-the-money IV", then "are still coming (n of m)", then "is being fitted". The backend's test
    of the route asks five times now (`tests/api/test_ticket.py`, `asked_until`). For the rest the
    page sees three things less often or sooner: "OI not collected, asked again" no longer for a
    batch that waits its turn; "Stream resubscribing" over when the views' pairs are back; and a
    configuration with a share below the least does not start.
- From WP-1.7R, part 2 (2026-12-14; the wire: the backend, the `.proto` files and the generated
  trees. No file of the page is changed). The plan was approved by the owner the same day with
  its five proposals as proposed; the decisions are in the requirements, section 3, "WP-1.7R,
  part 2". Built in one session, in the order: the timing before, the failing tests, A and B, C
  and D, one `make gen`, the fake's stock, the properties, the timing after.
  - **Every finding of the part, and its test.**
    - **With strikes on 5 the line at expiry is not the payoff from a range of ±20 %** (the
      review, "The screens: the payoff"). The backend's half: `GridQuery.strikes`. A grid asked
      with it has the strikes of its option legs among its prices (`s3t.analysis.ticket`,
      `with_strikes`, in `grid`). The reviewer's case through the route, on the fake's SPX
      (`tests/api/test_ticket.py`, `test_the_grid_puts_the_strikes_that_count_among_its_prices`):
      the butterfly 6000/6005/6010 at a typed debit of 0.40 over ±20 % has −40.00, 460.00 and
      −40.00 at its strikes in the row at expiry, and its largest and least value there are 460
      and −40; a vertical of 5 contracts 6005/6030 at a typed debit of 10.00 has −5,000.00 and
      7,500.00 at its strikes; a leg at a quantity of 0 and a leg left out add no price; a strike
      outside the range adds none; a strike that is a price already is there once; without the
      field the answer is the 400 evenly spaced prices of before. It failed first on "6000.0 is
      not in list", with the field read by the route and not used. Beside it: the unit cases
      (`tests/analysis/test_ticket.py`, `test_the_strikes_among_the_prices_of_a_grid`: a
      settled leg, stock, a strike a float away from a price), and two properties
      (`tests/analysis/test_ticket_counted.py`): the strikes are added and nothing else of the
      answer moves; and the line read straight between the prices of a grid with its strikes is
      the value that the grid gives at that price itself, at any range and count, to the cent,
      for every drawn ticket of one expiration. Both fail with `with_strikes` taken out (seen:
      $50 off at 445.5).
    - **The floor of the IV shift is reached without a word** (the same block). `GridRecord.floored`
      (`s3t.pricing.payoff`, `shifted` and `held`; `s3t.analysis.ticket`, `_floored`). The test
      (`tests/analysis/test_ticket.py`, `test_a_shift_that_is_held_at_the_floor_is_said`): with
      IVs of 13.9 and 14.9 %, shifts of −14, −20 and −30 points give the same values to the cent,
      and each answer names the expiration with 2 of 2 legs held; at −13, 1 of 2; at −12 and at
      +5, nothing. It failed first on the empty answer, the equal values standing.
      `test_the_floor_is_said_for_each_expiration`: with a shift per expiration the answer says
      which, in the order of the dates, and a leg that does not count is in no entry. Through the
      route once (`tests/api/test_ticket.py`,
      `test_the_grid_says_where_a_shift_was_held_at_the_floor`). In the pricing core
      (`tests/pricing/test_payoff.py`, `test_the_legs_that_a_shift_holds_at_the_floor_are_named`):
      a leg that is named has the value of the floor's IV, one that is not the value of its own
      IV with the shift.
    - **The grid's bounds are the page's constants** (From WP-1.7, part A, B1).
      `Ticket.grid_bounds`, in every message of the ticket's topic. The test
      (`tests/api/test_ticket.py`, `test_a_ticket_says_the_bounds_of_its_questions`): a backend
      with `grid_prices = 50`, `grid_dates = 20` and `grid_values = 3000` says them in the first
      message of a ticket, and refuses by them (51 prices; 4 legs by 50 prices by 16 dates; 51
      prices of `below`). The defaults are asserted in `test_the_grid_route`, the builder's field
      in `tests/api/test_columns.py`.
    - **The comment of `open_interest_unsent`** (From WP-1.7R, part 1b): three causes, the third
      "no turn at the change budget for 90 s", and that the expiration is being collected while
      such a batch waits. A comment: no test.
    - **The grid's `estimated` is read by nothing on the page:** it was on the wire already
      (`GridRecord.estimated`), and is unchanged. Part 3's.
  - **The fake broker.** Strikes on 5 on an index near 6,000 were there: SPX lists every 5 from
    5,400 to 6,600 and every 25 from 4,200 to 7,800 at a spot of 6,000. New: `T`, a stock at
    25.00 with strikes on 0.5 from 22.5 to 27.5 and on 1 from 17 to 32, the Fridays up to 63 days
    and the monthlies (no dailies), an IV of 24 %, no dividend, no earnings date. The last of the
    list: the ids of AAPL, SPX and SPY are 1000 to 1002 as before
    (`tests/broker/test_fake_market.py`, `test_the_cheap_stock`). A ticket of it is valued and
    its grid has the strikes (`tests/api/test_ticket.py`, `test_a_grid_of_the_cheap_stock`: a
    butterfly on 0.5 reads −10.00, 40.00, −10.00). No fixture, no recorded figure and no test of
    another symbol moved.
  - **Measured** (`docs/measurements.md`, 2026-12-14; `tools/timings.py grid`, one run before on
    the untouched tree and one after; load average 1.4 to 1.7 before, 1.0 to 1.7 after). The grid
    of PRF-01 by the service: median 3.6, p95 4.8, max 6.1 ms before; 3.7, 5.0, 5.8 ms after; with
    its four strikes 3.8, 5.2, 7.2 ms. The largest grid of the bound: 8.2, 11.5, 12.3 ms before;
    8.3, 11.8, 12.4 ms after. The grid that gains the most by its strikes, 16 legs on 16 strikes
    over 122 prices and 61 dates: 8.6, 11.8, 12.3 ms without them; 9.3, 12.6, 14.3 ms with them
    (13 % more values). All against 50 ms. The route's answer is 13 bytes longer without a shift
    (the empty list).
  - **As built: six details, decided by the owner on 2026-12-15, every one as built**
    (requirements, section 3, "WP-1.7R, part 2", "Details as built"). A strike within 1e-9 of an evenly spaced price takes its place, and the two ends
    stay the numbers asked; the strikes of the legs of a later expiration are added too; `floor`
    stands in each entry; an IV that the shift takes to the floor itself is not held; the bounds
    are an argument of the message's builder; three rows more in the timing tool.
  - **Found.**
    - **A new field of a REST record with a plain default breaks the page's type check.** The
      generated type makes such a field required (`GridQuery.dates`, `GridRecord.estimated`), and
      the page writes both records by hand. So `strikes` is `bool | None`, not given by default,
      and `floored` a list with a default factory: both come out optional. For every later
      addition to a record that the page writes.
    - **With strikes, two grids of different revisions have different prices.** The graph takes
      its prices from the plain grid and the date's values from the shifted one
      (`PayoffGraph.svelte`, the finding "the line of the date of an older shifted answer"). When
      the counts differ, `draw.ts` draws no line of the date (read, not seen). Part 3 mends it
      with the line over the prices of its own answer, which the package text has already.
    - **A configured `grid_dates` below 61** is refused today (the page asks 61). With the bounds
      on the wire the page can ask fewer; D4 says 61 instants. Part 3's, small.
  - **The runs of the close (2026-12-14):** `make check` twice, 2,295 backend tests (2,284 before the
    part) and 528 of the app each time, in 483 and 476 s (load average 1.1 at the start of the
    first, 2.3 of the second; the second on the final tree, but for these figures in the
    documents): the type check of the unchanged page and the stale check of the generated trees
    are in it. `make properties` twice, 46 tests each (44 before), in 42.4 and 44.2 s at a load
    average of 1.9 and 1.8, not an idle machine: no failing input and none that named
    `too_slow`. `make e2e` once in full, 399 of 399 in the three engines in 12.8 minutes (1.6
    before, 2.3 after): no file under `frontend/` changed but the generated ones. One `make gen`.
    The reference market's tests and `tests/test_expiry_figures.py` pass as they were.
  - **Not verified:** nothing live and no real quotes; no page looked at, and nothing of the
    page reads a new field. The fake's SPX and `T` are synthetic. The timings are one run each on
    a machine that was not idle by much (load average 1.0 to 1.7).
  - **For part 3: each new field, its default, what it means, and what the page must change.**
    - **`GridQuery.strikes`** (REST, the question of `POST /api/tickets/{id}/grid`; `boolean`,
      optional). *Default:* not given, or `null` or `false`: the evenly spaced prices alone, as
      before. *Means:* with `true` the answer's `prices` are the evenly spaced prices and the
      strikes of the option legs that count and have not settled, within `low` and `high`,
      rising, each once; `prices` of the question is still the count of the evenly spaced ones,
      and the answer has up to one price more for each option leg. Every row of `values` has the
      answer's count. *The page:*
      - `lib/payoff/asking.ts`, `questions`: `strikes: true` in the plain and in the shifted
        question (it is part of the key). `below` is not asked with it: `BelowQuery` has no such
        field, and its prices stay the evenly spaced ones of the same range and count.
      - `lib/payoff/sizes.ts`, `pricesOf`: the ladder no longer has to divide the strikes. It
        takes the least step that keeps the count within the most, for round prices alone; the
        fallback to prices that are only evenly spaced is left for a range that no step of the
        ladder holds. Its header says "the strikes lie on grid prices" by the ladder and "they
        are not on the wire": both to rewrite.
      - `lib/payoff/interpolate.ts` (`valueAt`), `lib/payoff/draw.ts`, `lib/payoff/marks.ts`:
        no change. They read the answer's own prices, and with a kink on a price the straight
        line between two prices is the payoff.
      - `lib/payoff/table.ts`, `rowIndices`: it takes the step from the two ends and the count,
        and the rows at whole multiples of an index. With strikes among the prices the rows are
        chosen by the value of each price. Whether a strike has a row of its own is part 3's.
      - `PayoffGraph.svelte`: the step of the keys and `snapped` read the question (`store.prices`)
        and stay right; whether the keys stop on a strike is part 3's. The prices of the date's
        line: above, "Found".
      - The browser tests: any that counts the prices of an answer, and the new one of the
        package text (strikes on 5, a wide range, some hundred contracts) on the fake's SPX.
    - **`GridRecord.floored`** (REST, the answer of the same route; a list, optional in the
      page's type). *Default:* empty: no shift, or no shift reached the floor. Always empty for
      the plain grid. *Means:* one entry for each expiration with an option leg whose shifted IV
      was valued at the floor, in the order of the dates: `expiration` (the key), `held` (how
      many of its option legs), `legs` (how many it has in the grid), `floor` (volatility
      points, 1.0). `held` equal to `legs`: a larger shift downward changes nothing more there.
      Fewer: the values move by less than the shift shown. *The page:* the control of the shift,
      the name of the date's line, the table's legend and the pop-up of the shifts per
      expiration say "−30 pts" today; they get the floor's word from the shifted grid's answer
      (`store.dated`). The answer does not say from which shift on a leg is held: a leg is held
      when its IV in points and its shift are below `floor` together, and the IVs are in the
      ticket's message (`TicketLeg.iv`), should the control want to say it before it asks.
    - **`Ticket.gridBounds`** (the `ticket` topic, field 25; `TicketGridBounds` with `prices`,
      `dates`, `values`). *Default:* unset from a backend of before this part; the page's
      constants then (400, 100, 120,000). *Means:* `[ticket] grid_prices`, `grid_dates` and
      `grid_values` of the backend that answers, in every message; `prices` and `values` count
      the evenly spaced prices, the strikes come on top. *The page:* `GRID_PRICES`, `GRID_DATES`
      and `GRID_VALUES` of `sizes.ts` become what `mostPrices` falls back to, and
      `stores/payoff.svelte.ts` hands it the bounds of the evaluated ticket; `DATES` (61) is at
      most `dates`.
    - **`GridRecord.estimated`:** not new, unchanged, read by nothing on the page (the review).
    - **`chain.proto`, field 29:** a comment; the generated file of the page changed in that
      comment alone.
    - **The fake broker for the browser tests:** SPX with strikes on 5 around 6,000 (there
      before), and `T` at 25 with strikes on 0.5 and 1. `tools/e2e_backend.py` serves both.
- From the small backend session (the timer's turn, a batch at a return) (2026-12-15; in
  `backend/` alone: no wire, no page; it belongs to no package and has no row in section 2). Its
  brief is in "From WP-1.7R, part 1b", "Found, not done". The plan was approved by the owner the
  same day with its eight proposals as proposed; the decisions are in the requirements, section
  3, "The small backend session". Each fix began with a test that failed for the reason found;
  each was taken out again in a run of its own, and its tests failed again.
  - **A. The turn of the surface's timer.**
    - *The fault.* The wait between two looks was the whole `refresh_s` whenever the set did not
      fill (`analysis/surface.py`, `_pause`). A look that something woke between two turns fits
      nothing, and the whole turn was then waited for again.
    - *The test,* `tests/analysis/test_surface_beside.py`,
      `test_a_look_between_two_turns_leaves_the_turn_where_it_was`: the moving market, the timer
      at 30 s, a watch with two smiles that lets one go 20 s after a fit of the timer. Before:
      50.35 s between the two fits. After: 30.0 s. Times of the virtual clock, read from the two
      fits.
    - *The fix,* in `_pause` alone: what is left of the turn, counted from `fitted_at` (when the
      last fit began, or the last turn was skipped). `_look`, `_wait` and `_run` are unchanged.
    - *The header* ("When it fits") says when a turn begins; the sentence about the late turn is
      gone. *The helper* `between_two_turns` waits one turn again (`TURN + 10`). With the fix
      taken out and the helper at one turn,
      `test_a_newly_chosen_date_has_its_probability_without_the_timer` fails too: its dates that
      lapse are the case that was seen.
    - *What the first half of the backend session built stays.* Unchanged and passing, with the
      fix and with it taken out: the six tests of `test_surface_return.py` (among them
      `test_the_turn_that_follows_fits_by_its_own_rule_only` and
      `test_a_return_that_fails_and_comes_again`),
      `test_on_a_still_market_a_set_asked_beside_another_is_fitted_once_and_not_again`,
      `test_on_a_closed_market_the_fit_is_made_again_by_its_age`,
      `test_every_underlying_due_at_once_leaves_a_worker_and_the_loop_free`,
      `test_a_date_that_moves_over_listed_rows_asks_nothing_of_the_broker`. The four tests of
      part 1b's A pass with the fix; without it one fails, as said above.
    - *One existing test was changed.*
      `tests/analysis/test_surface_service.py::test_a_smile_that_comes_back_within_the_hold_has_its_strikes_at_once`
      read the kept strikes as gone 16 s after they were let go, with a hold of 15 s and a timer
      of 5 s. They are dropped where the set is chosen: at an ask and at a look. Until now the
      ask began the turn anew, so a look came at the very end of the hold. Now the next look is
      up to a turn later, and the test waits for it, a turn at most. Nothing reads the kept
      strikes in between without dropping the old ones first (`_select`; read). It is the only
      test of the backend's 2,295 that failed on the changed time.
    - *`old_after_s` stays at two turns* (proposal A4, decided). It no longer needs the second
      turn for the timer: a fit by age begins one turn after `max_age_s` at the latest (reasoned
      from `_look`; the test of the fit by age holds two turns and was not tightened). The second
      turn covers the fit's own duration, the gate of the pool at a return, and a fit that took
      longer than a turn. Changing it would change when a number is marked as old.
  - **B. A return while a batch that was sent waits for its answers.**
    - *Reproduced on the fake as it is.* The switch `silent` holds the summaries back: the answer
      to a subscription goes through the same `push` as a tick (`broker/fake/stream.py`). The
      fake was not changed. A view of an expiration of SPY with 338 contracts, the session
      silent, the first batch of 200 at the server, the stream dropped 4 s later and away for
      3 s. **Seen with the fault:** the batch was let go 5 s after its first send, with the
      stream away; the sweep ended with 200 of 338 unanswered; the expiration read as collected
      for the day (2026-11-20) with 200 cells empty, "not collected" nowhere; it was still so
      590 s later, and swept again by 620 s (`retry_s`, 600 s). With the whole expiration in one
      batch all 338 were unanswered (seen), with the stream back after 3 s; such an expiration
      says "not collected, asked again" for `retry_s` (read).
    - *The rule* (decided with the plan, B1 to B4; the header of `s3t.analysis.interest`, "The
      sweep"). A batch that was sent and is no longer held waits for its send again: the session
      that had it was lost, or the server's notice took a pair of it back. It is then a batch
      that is not sent yet, and waits as one: `SEND_S` (30 s) while the stream is away or the
      budget cuts a pair of it, `TURN_S` (90 s) in all for its turn, both counted from the loss.
      Its `wait_s` count from the send that the connection holds. What answered before stays.
    - *The build,* in the loop of `_sweep` alone: at each look, four times a second, the sweep
      reads what the connection holds (`Feed.held()`) with the number of each pair's send. A pair
      that is not held: the send is taken back and the two waits begin anew. Every pair held
      under another number than the one noted: sent again, and `wait_s` count from that look.
      `SEND_S`, `TURN_S`, `_kept_away` and what a sweep leaves behind are unchanged. The demand
      of the batch is not stated again.
    - *Tests,* `tests/analysis/test_interest.py`, on the virtual clock:
      `test_a_batch_whose_session_is_lost_waits_for_its_send_again` (the case above: one sweep,
      338 asked, none unanswered, every figure, within 20 s of the drop; before: 200 unanswered),
      `test_an_expiration_whose_only_batch_lost_its_session_is_collected_at_the_return`
      (`batch = 400`; before: 338 unanswered and "not collected, asked again"),
      `test_a_batch_whose_session_is_lost_for_long_is_given_up_as_not_sent` (the stream stays
      away: nothing given up 25 s after the drop, "not collected, asked again" after 55 to 75 s,
      two batches of 30 s each, no contract unanswered, and every figure when the stream is
      back; before: "not collected" 31.5 s after the drop, the first batch let go as unanswered).
    - *The three causes of a batch that is not sent keep their tests,* unchanged and passing:
      `test_a_batch_that_was_never_sent_is_asked_again`,
      `test_a_batch_that_the_budget_cuts_is_given_up_and_asked_again`,
      `test_a_batch_that_has_no_turn_for_ninety_seconds_is_given_up`; and with them
      `test_a_batch_that_waits_for_the_sweeps_share_is_not_given_up` and
      `test_after_a_return_the_fill_is_over_when_the_views_pairs_are_back`.
  - **As built: four details, decided by the owner on 2026-12-15 after the session was
    committed (`dd8f4fb`), each put as a question with its context and what the other answer
    would change: every one as built** (requirements, section 3, "The small backend session").
    1. *What was kept for the hold is dropped up to a turn of the timer later* (A; the changed
       test above). It is data: no demand, no pair at the feed. The other answer: a look at the
       hold's end, by a pause that the earliest end of a hold bounds.
    2. *The sweep reads what the connection holds at every look of a batch,* also while the batch
       waits for its answers: one lookup for each pair, four times a second, one sweep at a time.
       Detail 5 of part 1b (the feed's status, for a batch that is not held) stands. The other
       answer: the loss read from the stream's state items, which does not see a pair taken back
       after a notice of the server.
    3. *A batch that is lost counts its 30 s and its 90 s from the look that sees the loss,* a
       quarter second after it at most. The other answer: from the time of the stream's change
       of state.
    4. *The tests drop the stream 4 s after the batch is at the server and hold it away for 3 s,*
       so that the 5 s of the first send end while the stream is away. A stream that is back
       sooner sends the batch again within the 5 s on the fake, which answers inside the send,
       and the fault then shows for a part of the batch or not at all. The other answer: a
       switch of the fake that sends a summary some time after its subscription, with a test of
       a return at once and of a batch sent again between two looks. Not built: the fake stays
       as it is, and the two halves of B3 stay read, not tested (below).
  - **Found, not done.**
    - **The looks of a set that fills have the same shape at 2 s** (`FILL_S`; proposal A3,
      decided: not changed here). A look that something woke starts the 2 s anew. Bounded by 4 s.
      Many tests count those seconds.
    - **A batch sent to a session that has stalled** (read, not reproduced). The session is
      given up after `[stream] stall_after` (60 s), the batch after `wait_s` (5 s): its contracts
      count as silent for `retry_s`, and an expiration that no contract answered says "not
      collected, asked again" for ten minutes. The rule of B does not reach it: that session
      still holds the batch. For the forced drop of WP-1.9 to look at, or a rule of its own.
    - **Two halves of B3 have no test** (read): a pair that the feed took back after a notice of
      the server, and a batch that was sent again between two looks of the sweep. The fake
      answers inside the send, so the second cannot be shown on it.
  - **No measurement.** The times above are of the virtual clock: counts, no measurements, and
    `docs/measurements.md` has no new row. Not measured: with the real pool two fits of the timer
    are now `refresh_s` apart from beginning to beginning, where the fit's own duration came on
    top (proposal A1). `make notlive`, `make prf08` and `tools/timings.py` were not taken again.
  - **The runs of the close (2026-12-15):** `make check` twice, 2,299 backend tests (2,295 before
    the session) and 528 of the app each time, in 518 and 516 s (load average 1.4 at the start of
    the first, 2.5 of the second; the second on the final tree with these documents, but for
    these figures). `make properties` twice, 46 tests each, in 42.9 and 45.3 s at a load average
    of 1.9 and 1.7, not an idle machine: no failing input and none that named `too_slow`. `make
    e2e` once in full, 399 of 399 in the three engines in 12.9 minutes (1.9 before, 2.6 after):
    no browser test failed on a changed text or a changed time. Each new test 20 times in a row
    alone and 20 times in its file, and the changed test 20 times alone, four loops at a time (4
    new tests, 2 files, 140 runs, load average 1.4 to 3.8): no failure.
  - **Not verified:** nothing live and no real quotes; no page looked at. On the live feed a
    summary comes a moment after its subscription and not inside the send (note B; not seen
    here).
  - **A text for people:** none was changed. What a person can see change: "OI not collected,
    asked again" now also after a drop that lasts 30 s or more while an expiration is swept,
    where the row read a day with empty cells; and after a shorter drop the day with every
    figure. A market-implied number is made again 30 s after the fit before it also when a date
    or a leg was changed in between.
  - **For part 3.** Nothing of the wire and no text. The page's tries for a newly chosen date
    (`DATED_MS`) are not touched: a set that is asked is fitted without the timer, as since part
    1b.
  - **For WP-1.9, at the forced drop.** Open an expiration with more than 200 contracts with the
    OI column shown, so that its sweep runs when the drop comes. Its row should say "being
    collected" through the return, then the day with every cell filled, and the Status screen
    one sweep more with no contract unanswered. Away for 30 s or more: "OI not collected, asked
    again", and it is swept again when its view states it 30 s after that or later, with the
    stream back. Not good: a day with empty cells, or "not collected" for ten minutes while the
    Status screen says the stream is connected. The stalled session above is the case that can
    still give the second.

- From WP-1.7R, part 3a (the payoff, on the page) (2026-12-16; in `frontend/` alone: no `.proto`
  file, no route and nothing under `backend/` is changed). The plan was approved by the owner the
  same day with its seven proposals as proposed; the decisions are in the requirements, section 3,
  "WP-1.7R, part 3a". Built in one session, in the order: the store's test environment, A, B, the
  split (`make check`; the owner asked to go on), C, D.
  - **Every finding of the part, and its test.** "Store" is `src/stores/payoff.svelte.test.ts`,
    "browser" is `e2e/payoff.spec.ts`. The first 20 tests of the store were run against the code of
    before under the new names: 18 failed, each on its finding.
    - **The payoff keeps the answers of a ticket that no longer asks them.** An answer is given to
      the screen only while its question is wanted (`wanted`, `lib/payoff/asking.ts`), and dropped
      with its attempt when it is not. Store: after Clear, at once and when its evaluation comes;
      every leg left out; a covered call whose call is left out; an answer that comes late; a shift
      taken back and set again; Clear while a question is under way. Browser: after Clear and with
      every leg left out no mark, no level, no value at the pointer (a pinned window goes too) and
      no cell of the table; the covered call has its line and dashes for the probability.
    - **The close button of a refusal does nothing when two questions are refused.** Each kind has
      its own close. Store: two refusals, closed one after the other.
    - **"asking…" for ever while nothing is asked.** The badge says "The payoff waits: no IV for the
      held 5802.5 put of 2026-12-31" (`missingOf`, `waitWords`, `lib/payoff/words.ts`). Store and
      browser (a held put on a strike that the chain does not list).
    - **After a restart of the backend on the fake the grid is not asked again.** A new snapshot of
      the ticket makes every question due at once (`epoch`). Store: the time of the data goes back,
      and stays the same. Not run in a browser with a restart.
    - **The panel asks while collapsed** (the verdicts). Decided: it asks nothing, and at once when
      opened. Store and browser (11 s collapsed, no question; a page opened collapsed has its date).
    - **With strikes on 5 the line at expiry is not the payoff from a range of ±20 %.** The grid is
      asked with `strikes`. Store: the butterfly 6000/6005/6010 at 1 and at 300 a leg; it read 110,
      194 and 42 before. Browser, at 1 and at 300 a leg: −$40, $460 and −$40 by the keys, the
      highest pixel of the drawn line within 4 px of the ticket's maximum profit, and a row of the
      table for each strike. The page of before said $58, $178 and $109 (seen in Chromium).
    - **The floor of the IV shift is reached without a word.** The word "floor" at the control, in
      the pointer window, the table's legend and the pop-up per expiration. Store; browser at −30
      for one expiration and for one of two.
    - **The line of the date of an older shifted answer is drawn over a newer grid's prices.** The
      store gives each line with the prices of its own answer (`PayoffStore.lines`), and `draw.ts`
      takes only such lines. Store: two revisions with different prices.
    - **Each step of the date and each switch of the model mutes the lines and the table.** Two
      states, `gridState` and `oddsState`. Store.
    - **The P/L axis loses the minus sign at seven figures.** In millions from a million on
      (`axisTexts`). Unit; browser with 300 condors. It stuck out 10 px before.
    - **Esc leaves the maximised panel while the window is pinned.** Browser, with the focus on the
      date, maximised and not.
    - **The grid's `estimated` is read by nothing.** "estimated" in the badge. Store; browser with a
      quote without a bid.
    - **The grid's bounds are the page's constants** (From WP-1.7, part A, B1). Read from the
      ticket. Store: 50 prices, 20 dates, 3,000 values.
    - **Smaller:** maximised without a ticket, and the range without a price; the information box;
      "−0.0 %"; the pointer's price on a step of 0.025 (each in a browser or a unit test); a table
      of 4 rows (a unit test over 231 ranges: never fewer than 15 rows where there are 15 prices).
      **Half dollars rounded towards profit: carried to part 3b.** `dollars` is the ticket's too,
      and both change together.
    - **The tests** (the owner's question "What a test allows"). `DATED_MS` is 10 s, and the test
      asserts that the first answer had no values and that the next questions came within 3 s of
      each other; with the tries set to 10 s it fails, and so does the store's. `RACE_MS` is gone: a
      refusal is left out only where its question was sent before the page was told of the edit
      (below); a browser test holds that a later one is an error (it was hidden before).
      `prf02.spec.ts` asserts that no step is missed and that the collapsed panel asks nothing. The
      store has its unit tests.
  - **Carried, not built.** As the package text has it, after R1: the hysteresis of the auto range,
    the canvas' identity and the pixel ratio, `BELOW_REFRESH_MS` against `[ticket] dated_s`. Not of
    this part: a queued edit that lands on the ticket that is followed when its turn comes (read by
    the review; it needs two windows: WP-1.8); `errors` of the browser tests still leaves out every
    console error whose text holds "401"; the payoff panel's own writing of the live rule.
  - **Found.**
    - **The first grid of a new ticket often holds an estimate** for 5 s: it is asked before the
      quote of every leg has come, and the ticket beside it has them (7 of 8 openings on the fake
      broker; nothing said it until `estimated` was read). Mended: such a grid is asked again after
      a second once the ticket has no estimate (about 1.35 s after the opening, where it was 5.3 s;
      seen, no measurement). Store and unit.
    - **A closed refusal of 422 left "updating" for ever.** The badge says "not updated". Store and
      browser.
    - **An answer of before a new snapshot, or of before the panel was collapsed, was drawn as
      current until the new one came.** It is muted as one under way. Store.
    - **Three strikes close together: the mark of the first is hidden behind the third** on the
      graph (two rows of marks, `stagger`). As before this part; for the session on the payoff's UX.
    - **With shifts per expiration alone the pointer window names the date's line "IV unchanged"**
      (read; "IV 0 (floor)" where one is held). The table's legend says "per expiration too". As
      before this part; for the same session.
    - **Vitest 5 reads no environment from a test file.** The stores in runes have a test project of
      their own in `vite.config.ts` (`*.svelte.test.ts`, `src/stores/runes.environment.ts`),
      compiled as for the browser; in node's they compile for the server, where no effect runs. No
      new dependency.
    - **The test of WB-10 failed once in Firefox under load** (11 to 13), the calendar's line of now
      $2.41 off where $2.14 is allowed; then 6 of 6 alone and in every run since. Not proven: a tick
      of the fake between its two answers. The test now takes only two answers at the same price of
      the underlying; its tolerance is unchanged.
  - **Found at the last full run, and decided by the owner on 2026-12-17: a question sent between
    the answer of an edit from outside and the topic's word of it.** "A leg left out takes its
    strike away" failed in Chromium on a 503 in the console: the test's edit was answered at 16.744
    s, the page sent a grid question at 16.745, which a page that knew of it would not send, since
    no leg counted any more. 2 of 15 repeats in Chromium. The page is right: it drops the refusal
    and asks again. The rule of the tests is now that a refusal is left out where its question was
    **sent before the page was told of the edit**, by the message of the ticket's topic with the new
    revision, and answered after the edit began: an event bounds it, and no time (`e2e/race.ts`,
    with its unit tests in `src/race.test.ts`, whose messages are encoded with the page's own
    schema; `app.ts` reads the page's WebSocket). It replaces the rule of 2026-12-16, which ended at
    the edit's own answer. A deletion makes no revision, and its answer bounds it. Repeated 30 times
    each in Chromium and WebKit, the three tests with such an edit and the one that holds that a
    later refusal is an error: 240 of 240.
  - **As built, not decided:** the list in the requirements, "Details as built".
  - **The looks.** By the session in the three engines at 1440 by 900, 1024 by 600 and 800 by 560,
    light and dark, after B and after C: pictures of fourteen cases at every size, of each case one
    size read closely in the three engines and both themes. Seen and mended: at 1024 by 600 the
    table's legend cut the word of the floor.
  - **The owner's look (2026-12-17):** "All behaves right." One change asked, and built the same
    day: the strikes of long and short legs are told apart, since purple and blue, the colours of
    puts and calls, could be read as short and long. The colour stays the right's; its lightness is
    the side's, lighter for long and darker for short, on the marks of the graph and the rows of the
    table (`edgeVars`, `lib/payoff/marks.ts`; `.strike-edge`, `app.css`; tokens `--call-long`,
    `--call-short`, `--put-long`, `--put-short`). Long and short legs of one right on one strike, as
    of a calendar, split the edge. The table's legend has "long strike" and "short strike". A mark
    names its calls before its puts now, so that each edge stands beside its legs. Unit tests, and a
    browser test that the edges of long and short differ and are the same on the graph and in the
    table. Looked at by the session close up in the three engines, light and dark; not in the
    palette for the colour-blind.
  - **Found in the full runs after the look, each read in its trace.**
    - **The auto range moves twice while a page opens,** within 0.3 s (0.9 s at a first opening):
      from the strikes alone (−5/+4 %) before the expected move has come, then with its first values
      (±12 %), then ±10 %. Two tests met it: the Table view's rows, and a pointer set at the low end
      of the first range. Every payoff test starts now from a page whose range has come to rest
      (`rested`, `e2e/payoff.spec.ts`). For the hysteresis of the auto range (after R1) to have in
      view.
    - **A pointer kept in place while the range narrows past it** stays there, and its window shows
      dashes until it is moved. As before this part (read in its code); for the session on the
      payoff's UX.
    - **A leg whose bid goes has no price for about 0.2 s,** until the smile gives an estimate, and
      a grid asked in that moment is refused: 503, "no price for the 5800 put", asked again at the
      next evaluation. The page is right. The test of "estimated", which takes a bid away, opens the
      payoff once the ticket has its estimate.
  - **PRF-02, measured again** on the owner's word (2026-12-17, `docs/measurements.md`; load average
    1.1 to 2.3, the owner's job not running): every step of the date, the shift, the range, the
    model and a leg step within 63 ms in the three engines (96 on 2026-12-13), none missed; the
    Table view maximised, whose columns had changed since, within 53 ms. It closes what part B of
    WP-1.7 left open. A newly chosen date has its probability after about 2.05 s, none missed (39 s
    before for 3 of 5); the collapsed panel asks nothing in a minute.
  - **The runs of the close** (before the owner's look): `make check` twice, 2,299 backend tests and
    587 of the app (528 before) each time, in 594 and 783 s (load average 1.6 at the start of the
    first; 8.9 of the second, about 18 while it ran: the owner's data job). `make e2e` in full, 446
    of 446 in the three engines in 12.8 minutes (2.0 before, 2.1 after, 2026-12-17); one test is
    skipped in Firefox, which writes no refusal to its console. The run before it, beside the data
    job (load average up to 24), had 437 passed and 9 failed, every one a time limit of
    `a11y.spec.ts` and none of a payoff test; Chromium alone ran into the same limits while the job
    ran, and the tests passed when it had ended. `make properties` was not run: nothing of the
    backend changed. **On the final tree** (2026-12-17, after the owner's look and the rule of the
    race): `make e2e` in full, 446 of 446 in the three engines in 13.3 minutes, one test skipped in
    Firefox (load average 2.5 before, 2.9 after); then `make check`, 2,299 backend tests and 598 of
    the app in 532 s (2.8 after). Two full runs before it had one failure each, in tests of this
    part; each was read in its trace and mended in the test ("Found", plan, section 8, "From
    WP-1.7R, part 3a").
  - **Not verified:** nothing live and no real quotes; no touch, no LAN, Safari itself, a screen
    reader beyond the accessibility tests; a restart of the backend in a browser; a backend with
    smaller bounds in a browser.
  - **For part 3b.** The half dollars (above). `TicketStore.snapshots` is new (`TopicStore` counts
    them): a page that must know of a new snapshot reads it. `T` is among the symbols that
    `Api.clear` empties. The browser tests' `errors` are stricter: an edit made through `Api` hides
    only the refusal of a question that the page sent before it was told of the edit. The 90 s for
    the accessibility test of the made-up chain are not the only limit that a busy machine reaches:
    the test of the ordinary chain (30 s) and the one of the ticket's states (90 s) ran out at a
    load average of about 20; on a quiet machine they pass.
  - **For WP-1.8.** Each window has a payoff store of its own: a hidden window asks nothing, nor
    does one whose payoff is collapsed. The chain behind a maximised payoff keeps its view in each
    window (SUB-05).
  - **For WP-1.9, on the live broker.** How many of the ten tries a newly chosen date needs (the
    fake has its values at the third). How long "estimated" stands after a click, and whether a wide
    quote makes it last. Whether the IVs of real legs reach the floor at ordinary shifts. The auto
    range on a forward that jitters, as before.

- From WP-1.7R, part 3b (the ticket, on the page) (2026-12-17 and 18; in `frontend/` alone: no
  `.proto` file, no route and nothing under `backend/` is changed). The plan was approved by the owner
  on 2026-12-17 with its six proposals as proposed; the decisions are in the requirements, section 3,
  "WP-1.7R, part 3b". Built in one session, in the order F, B, A, C, D, E, the smaller findings. The
  checkpoint the plan set after C was passed over (the app's own checks ran there, `make check` did
  not); said to the owner at the look.
  - **Every finding of the part, and its test.** "Unit" is the test beside the module, "browser"
    `e2e/ticket.spec.ts` unless named. **The browser tests of A to E were run first against a build of
    the committed tree (`408250e`) and failed there in the three engines, each on its finding** (15
    tests, 45 failures); those of the smaller findings failed on the tree before their own fix, and
    the unit tests the same way. The new accessibility test is coverage, not a finding.
    - **An entered limit outlives its legs.** Run first as the review had it, on the committed tree:
      the numbers were already right (part 1a drops the limit with the last new leg; the call then
      cost its own mid, a maximum loss of −$10,475). What was left was the field: empty with MKT lit
      where no new leg counts, and off only when the evaluation came. Built as decided. Browser: the
      reviewer's case whole (a put spread at 12.50 cr, both legs removed by the bin, one click on an
      ask), the last new leg left out and taken back in, held legs alone, and a price being typed
      when the leg goes elsewhere (no edit, no word). Unit: `per` is read by two texts alone, behind
      `units === 0`.
    - **The ticket's mid of a debit is rounded to the bid's side; "one cent more" steps from what is
      not shown.** One rule (decision 3). Unit: 1.06 at 1.07, 599.61 at 599.62, 1.13 at 1.14, 2.14 at
      2.15, 1.005, ±412.5, −0.001, each first step of the limit. Browser: the call quoted 1.06 at 1.07
      bought and sold, and 100 shares at 599.61 and 599.62 (`Control.quote`): row, mid, limit and a
      step each way. **Found while planning, computed:** the row itself was a cent off on 8 % of the
      mids on a half cent (1.13 at 1.14 is held as 1.1349999…), and the ticket's mid on 22 % of
      300,000 drawn tickets of 1 to 4 legs; the rule on none. **The half dollars of part 3a** are the
      same rule: `dollars`, and the payoff table's cells and tints with it (unit). The payoff's
      browser test had its own copy of the old rounding in its oracle; it rounds the size now.
    - **The stock row's quantity control opens without the focus; Esc in its field sets what was
      typed.** Both seen on the committed tree in the three engines (the focus on `<body>`; Esc set
      700). The focus went to a button that Svelte replaced a moment later, as the one control of the
      ticket turned from an option's into stock's (read, then seen). Browser, by the keys alone: Enter
      opens it on "100 fewer", + and − step, Esc sets nothing, Enter sets 700, "12.5" is refused where
      it was typed and no button moves, "many" left by a click is said under the legs. **Found, read
      in the code, then seen:** a field entered and left untouched sent its old quantity over one
      changed elsewhere. Browser.
    - **The stock row's mid is cut** (1440 by 900; "1234.56db" needed 70 px of 60). Browser at the
      three sizes, 599.62 and 1,234.56, every cell of the row. At 1024 and 800 the cells were not cut
      before (the side is hidden there); the test failed there on the half cent. **Seen at the look:**
      at 1024 a bid of 1234.55 touched the Θ beside it, "0.001234.55" (as before this part); the
      fitted type keeps a character of room.
    - **Save under a generated name replaces another saved ticket without a word.** Decision 1. Unit:
      the question, a word for another copy, the same legs again, the generated name of a fresh edit
      waited for, and not coming. Browser: two condors, Esc, a name of its own, then "Replace it".
    - **A working ticket deleted in another window** (the reviewer's, not confirmed). **Reproduced
      2026-12-17 with two windows, in the three engines, eight cases:**

      | The selection names | The page after the deletion | After one click |
      |---|---|---|
      | this ticket | moves to the symbol's next ticket or to none, without a word | adds to it |
      | another symbol's ticket | keeps the legs under "Not live: ended (the ticket was deleted)" | a new ticket of the click alone, beside the symbol's other one |
      | nothing (the symbol opened, not edited since) | the same | the same |
      | another symbol's, the page hidden at the deletion | the same, "(there is no such ticket)" | the same |

      Decision 4. Unit: seven tests (`working.test.ts`). Browser: the four cases with an older ticket,
      the control of a removed row closed and the ticket's height unchanged, and the only ticket of a
      symbol with a name being typed. `clicks.spec.ts`, "a ticket that is gone…", now holds the word
      after a 404 at an edit; it held that nothing was said.
    - **90 s for the accessibility test of the made-up chain.** Set.
    - **The smaller findings** (decision 5): gamma's title (unit); a held quantity of 1.5 refused in
      plain words (unit); a level's cells (browser); early assignment muted (browser, a drop of the
      stream); "No number" for shares alone, and where nothing counts (browser, both models); the
      information boxes whole at the three sizes (browser, four boxes); the replica's caps (unit); no
      "−0.00" (unit); the model's names whole (browser, three sizes). **Wider than the review said:**
      the payoff's information box was cut too, 17 px at 1440 by 900 and 70 at 800 by 560, and both
      names of the switch at 800 by 560.
    - **Accessibility:** a new test of both themes sees the question of Save, a refused quantity, the
      limit off and "No number" (`a11y.spec.ts`).
  - **Found.**
    - **A load of a saved ticket that was deleted elsewhere put an empty ticket in place of the
      working one,** and said "The ticket was not changed" (read in the code, then a unit test that
      failed: the route's 404 was taken for the working ticket's). Mended: the working ticket is read,
      and stays where it is there. Unit.
    - **The comment of `ticket.proto` says that the Greeks of the totals but delta are in dollars;**
      gamma is in shares for a dollar (`_totals` sums size by the leg's gamma). The page's title is
      mended; the comment is the wire's, and waits for the owner's word.
    - **At 1024 by 600 the ticket's first row wraps,** the collapse "▾" on a second line, for options
      and shares alike (measured: the row 54 px, the ticket 321 px; 26 and 293 at 1440 and 800). As
      before this part, and the ticket keeps one height.
    - **A test of this part left SPY at 1,234.56** for the test after it, whose chain then opened at
      the top strikes. The test waits for the market's price before it ends.
    - **WebKit gives a clicked button no focus,** so a pop-up closed by Esc had nothing to give it back
      to; the button of Save takes it before its question opens.
  - **Carried, not built.** To the session on held positions: a new leg at zero hides the held mark in
    the chain. To the owner: the comment of `ticket.proto` (above). To WP-1.8: the chain's quantity
    control on a contract stays open when another ticket takes the place of the followed one (it shows
    the new ticket's quantity, 0, and a step makes a leg there); a queued edit lands on the ticket that
    is followed when its turn comes (as from part 3a). To the session on the payoff's UX: a move in
    percent rounds its half up whatever the sign ("+2.3 %" and "−2.2 %" for ±2.25), beside the three
    points of part 3a.
  - **The looks.** By the session in the three engines at 1440 by 900, 1024 by 600 and 800 by 560,
    light and dark: eight cases (the half cent, an entered limit, the limit off, stock at 1,234.56 with
    a leg left out, a refused quantity, the question of Save, a ticket deleted elsewhere, the
    information box), read closely one size each in both themes. Seen and mended: the bid touching
    the Θ at 1024. **The owner's look (2026-12-18):** "All works very well." No change asked.
  - **The runs of the close** (2026-12-18, on the final tree, one after the other; the owner's data
    job not running, the machine's own services taking some cores during the browser runs): `make
    check`, 2,299 backend tests and 620 of the app (598 at the close of part 3a) in 571 s (load
    average 1.9 before, 2.8 after); `make e2e` in full, 512 of 512 in the three engines in 14.7
    minutes (446 before), the one test skipped in Firefox as before (2.8 before, 6.5 after); `make
    e2e` again, 512 of 512 in 15.2 minutes (6.5 before, 6.4 after); `make check` again, 2,299 and 620
    in 528 s (6.4 before, 4.2 after); `make properties`, 46 passed in 43.9 s (4.2 before, 5.3
    after), no failing input and none that named `too_slow`. No failure in any of them. Nothing of
    the backend changed. No measurement was taken: `docs/measurements.md` is unchanged.
  - **Not verified:** nothing live and no real quotes; no touch, no LAN, Safari itself, a screen
    reader beyond the accessibility tests; a ticket deleted by anything but the REST route, which is
    the only way today (the page has no delete since WP-1.6).
  - **What WP-1.7R as a whole leaves for after R1** (the package text, section 4, "May wait until
    after R1", with what the parts found): the run of the replica keyed by its inputs' signature;
    `save` evaluating again when the evaluation's revision is not the ticket's; the two loops of the
    surface and the chain's timer that would end silently on an error; an expiration whose answers
    state an earlier day, and strikes listed after a sweep (both wait for the live feed); the
    hysteresis of the auto range (first watched on the live forward at WP-1.9); the canvas' identity
    and the pixel ratio; `BELOW_REFRESH_MS` against `[ticket] dated_s`; uvicorn's ping written down;
    `errors` of the browser tests leaving out every console error whose text holds "401"; the payoff
    panel's own writing of the live rule. Not of R1's tail but sessions of their own: `backtester`'s
    margin (part 1a) and then the port naming its commit; held positions (with the held mark above);
    the payoff's UX (the three points of part 3a and the move in percent); beta-weighted figures; the
    name of the expected P/L.
  - **For WP-1.8.** Each window has its own working ticket and looks by its own topic: a deletion
    elsewhere is said in every window that showed the ticket. The two points carried above are of
    windows. A topic of a ticket refused as `INVALID` for another cause (a connection's most
    subscriptions) makes the page look at the list and change nothing.
  - **For WP-1.9, on the live broker.** Mids on the half cent are common in a market a cent wide:
    the row, the ticket and the limit agree on them by one rule now, and the comparison with
    OptionStrat reads prices that it rounds (`docs/acceptance/R1.md`). The prices of a stock row are
    fitted to their cells; seen on made-up quotes to 1,234.56 only. A ticket deleted by a tool (R1 has
    none; the LLM tools later) goes from every window with the word.
- From the coordinating session's check after WP-1.7R (2026-12-18):
  - **The suites on the final tree (`27cf690`):** `make check` passed (2,299 backend tests, 620
    of the app; load average 2.2 at its start); `make properties` passed twice (46 tests; 2.7 and
    2.6); `make e2e` in full: **511 passed, 1 failed, 1 skipped** of 513 in 15.3 minutes (2.6 at
    its start, 3.7 at its end). The owner's data job was not running.
  - **The one failure,** in Chromium: `e2e/clicks.spec.ts`, "a symbol keeps its working ticket:
    it is found again, and the next click adds to it", on a 503 in the browser's console. Read in
    its trace and in the backend's log of the run, before anything was run again: the page's own
    click made a new ticket of SPX; 39 ms later the page asked its first grid; the test then
    opened SPY; the grid was answered 503 after 198 ms, in the same 10 ms as the first request
    of the SPY page. Firefox and WebKit passed it in that run. **Alone it passed 30 times of 30**
    in Chromium (load average 3.3 to 4.0), and part 3b's two full runs passed.
  - **The cause, read in the code, not reproduced:** the grid's question waits for the first
    evaluation of its ticket (`s3t.analysis.tickets`, `ready`, up to `READY_WAIT_S`, 5 s), and
    the wait ends when the ticket's view is closed. The page that leaves the symbol closes it,
    and the question is then answered "the ticket has no values yet", 503. Nobody sees that
    answer: the page is on another symbol and drops it. The browser writes it to its console,
    and the tests' `errors` hide a refusal only around an edit made through `Api`.
  - **Corrected 2026-12-19: that was not the cause.** The session on the scope of WP-1.8
    reproduced the refusal (1 in 32 tries) and read the code further: a question about a ticket
    holds a view of its own, so a page that closes its view cannot end the question's wait. The
    wait ends at the ticket's first evaluation, which comes before its quotes, and a question
    about a ticket that no window shows is refused at once (24 of 24 over REST). Its block
    below has what was seen; decision 10 of the scope mends it on both sides.
  - **Not a wrong figure on a screen. It makes `make e2e` fail now and then,** once in three
    full runs on 2026-12-18. Proposed, not decided: mended with the part of WP-1.8 that is about
    windows, since it is a page that leaves a ticket while a question is under way. The plan of
    that part says which side gives: the backend's answer to a question whose view was closed,
    the page, which could end the request when it leaves, or the tests' rule.
- From the session on the scope of WP-1.8 (2026-12-19): what is there, the owner's decisions, a plan
  in parts, and a live check that the owner allowed and that was run the same day. **Nothing was
  built:** documents only, for the coordinating session to place.
  - **What is there today.** *Seen* on the fake broker, in Chromium alone, light theme, with a
    scratch script against `tools/e2e_backend.py`; *read* in the code, the tests and the documents.
    - *Seen, the symbol box:* a typed symbol is made upper case, goes into this window's address and
      opens its chain at once; nothing is checked first, and the shared selection is not told. A
      wrong one leaves an empty chain and the line "NOPE: Not known to the broker: the broker knows
      no stock, ETF or index of this symbol", which says it twice; `/ES` gets the same words. **The
      wrong symbol is kept as the browser's last one: the next window without a symbol in its
      address opens on it.** An index opens as any symbol, its kind beside the price and no "+S".
    - *Seen, a second window:* on one symbol a click in one shows in the other. A symbol typed in
      one moves no other and leaves the selection as it was. **A click on a ticket writes the
      selection with the ticket's symbol** (`Working.choose`): it went from SPX to SPY, and the
      window of SPX stayed, because no window follows a symbol yet.
    - *Seen, "in a new window":* the Workbench opens with the address it came from, at the same
      size; Status without parameters; the Workbench from Status on the browser's last symbol.
    - *Seen, the top line:* one row at 1440 and at 1024 wide. The place of the IV rank is 44 px; at
      1024 the states have 231 px, from which a link button takes its width.
    - *Read:* no address carries the id of a ticket, so UI-02 is not met; a hidden window still
      hears the selection; the topic `quotes` takes 100 symbols and reads one instrument a request.
  - **Decided by the owner on 2026-12-19** (twelve decisions; requirements, section 3, "The scope of
    WP-1.8"; product definition 6.3, "Decided 2026-12-19"; API-07, SUB-05, UI-01, UI-02, VOL-04 and
    WB-09 reworded). Not as proposed: the broker's lists copied by a click, the IV rank and the
    earnings date in a row, the lists edited on a screen of their own. These three make the package
    larger than the three parts of 2026-12-18.
  - **The plan in parts (proposed; the coordinating session places it): five, each a session of its
    own.** Other than proposed on 2026-12-18, the backend is two parts by its size, and the windows
    come before the lists on the page: a click in a list means "choose the shared symbol", which the
    windows define, and the refused grid is mended before two more parts of the page close on `make
    e2e`.

    | Part | Side | Needs | Size | Model |
    |---|---|---|---|---|
    | 1 The broker's side | backend | nothing: the live check is done | M | Fable 5.2: an interface that later releases and brokers build on |
    | 2 The lists and the wire | backend, wire | part 1 | M | Fable 5.2: a schema, and the wait of the ticket service |
    | 3 The windows | page | part 2, for a symbol that is refused | M | Opus 5.5 |
    | 4 The box's pop-up | page | parts 2 and 3 | M | Opus 5.5 |
    | 5 The screen "Watchlists" | page | part 4 | S to M | Opus 5.5 |

    - **Part 1, the broker's side.** *Builds:* a search of symbols and the reading of the broker's
      lists as calls of the neutral interface with neutral records (symbol, name, kind, options
      listed; a list's name and its entries with their kind); their entries of the allow-list and
      their parsers in `s3t.broker.tastytrade`, where the broker's names stay (GEN-09); the fake's
      documents of both, with a future and an option among the entries; the recording and the
      replay; the broker's IV rank in `MarketMetrics`; the three reads added to
      `tools/broker_check.py`, which reads each entry of the allow-list once; an addendum to note B
      with the scale of the IV rank. *Tests:* the frozen copy of the allow-list; a test that no call
      which writes a list exists; the parsers on the shapes that the check saw; an answer of
      nothing, a 403, a 429; the `user-id` of a list in no record, log or recording. *Closes:*
      nothing alone.
    - **Part 2, the lists and the wire.** *Builds:* migration 0005 (the lists with their order; the
      entries with their kind and the mark "collect open interest", stored and not shown; the
      symbols seen), each with the mark of its source as a ticket has it; the routes of the lists,
      of the copy and of the search, the own symbols first; the market metrics read for a whole
      list, 50 symbols a request; the rank and the earnings date on the wire for a list's rows, the
      rank in the chain's head; the selection refuses a symbol that the broker does not know; the
      wait of `grid`, `below` and `save` until the ticket can be valued, 5 s at most; one `make
      gen`. *Tests:* the migration, the store, the routes; three pairs a symbol while a list is
      shown and none when it is closed, two windows with one symbol asking for it once; the same
      rank in a list and in the head; a grid of a ticket that no window shows, which fails today.
      *Closes:* SUB-05 for the lists.
    - **Part 3, the windows.** *Builds:* the symbol followed, the link button and its place in the
      address, the opening of a window, `ticket=ID`, the hidden window; an unlinked window that
      writes no selection; the quantity control that closes and the edit that is dropped when
      another ticket takes the place (the two faults carried from WP-1.7R, part 3b); the requests
      aborted when the page leaves a ticket; a wrong symbol said at the box, moving no window and
      not kept. *Reads:* `Workbench.svelte`, `stores/selection.svelte.ts` (it lives inside the
      ticket's store, one a symbol, and has to outlive it), `lib/ticket/working.ts`, `lib/api.ts`,
      `ChainGrid.svelte`. *Tests:* two and three windows in the browser for each case of decisions 5
      to 9; units of the working ticket; a grid held by the test and refused after the page has
      left, with nothing in the console. `clicks.spec` and `ticket.spec` select a ticket of another
      symbol beside a window that stays where it is: that window is unlinked there. *Closes:* UI-01,
      UI-02, API-07 for the app.
    - **Part 4, the box's pop-up.** *Builds:* the matches while typing, the broker asked after a
      pause in the typing; the chosen list with its rows, as one component that part 5 uses again;
      the broker's rank in the top line. *Uses:* `PopupButton`, `LendTopLine`, `QuoteList`. *Tests:*
      the keys, a pop-up that closes lets its pairs go, a symbol without data, the three sizes, both
      themes (`a11y.spec`). *Closes:* the search of WB-09.
    - **Part 5, the screen "Watchlists".** *Builds:* the screen and its address; new, rename, add,
      remove, reorder, delete; the copy from the broker; muted rows for what is not quoted. *Tests:*
      each edit seen in a second window, a click there that moves a workbench, the copy on the fake,
      `a11y.spec`. *Closes:* WB-09 for watchlists, UI-04, and the package.
    - Each part: plan mode first, `make check` twice at its close, `make properties` for the two of
      the backend, `make e2e` in full for parts 2 to 5, and for the page a look in the three engines
      at the three sizes and then the owner's.
  - **The live check, run on 2026-12-19, 10:42 New York, a Saturday (the owner allowed it).** 10
    requests at 1 a second, one attempt each, and one renewal of the token; every one answered 200.
    It ran from a scratch script on the application's client, with three paths added to the
    allow-list in that process alone: the repository's list is unchanged until part 1. What was
    measured is in note B, addendum 2026-12-19. What follows from it:
    - *Decision 1 stands, and gets more than the schema promised:* a company's name is found too
      ("apple" gives AAPL). An answer has 20 matches at most, so one letter can be asked.
    - *The own symbols first is needed:* "SP" gives 20 matches, all stocks and ETFs, SPY third and
      SPX not among them.
    - *The kind is stated,* Index and Future among the values, so a list's entries need no request
      to tell what is quoted. The mark "has options" is shown as the broker's and hides no match:
      BRK/B has it false.
    - *A share class is written with a slash,* `BRK/B`, and found as `BRK.B`. Whether the instrument
      is then read under that name was not checked.
    - *Decision 2 stands:* the owner's lists are read whole in one answer, with stocks, indexes and
      futures among the entries.
  - **The refused grid: reproduced, and the cause of 2026-12-18 was not the cause.** A question
    about a ticket holds a view of its own (`TicketService.grid`), so a page that closes its view
    cannot end its wait.
    - *Seen (fake broker, Chromium; load average 0.8 to 1.1):* 1 refusal in 32 tries in which the
      page left its symbol at its first grid or 60 ms after, none in 12 in which it stayed. The
      text: "no IV for the 5805 put of SPXW:2026-12-31".
    - *Seen over REST:* a grid of a ticket that no window shows was refused 24 times of 24 (8
      tickets, 3 grids each), all but the first within 12 ms: "no price", "no IV", "no settlement
      instant or no forward yet". The text of `READY_WAIT_S` says that it waits 5 s for such a
      ticket.
    - *Read:* the wait ends at the first evaluation, which comes with the chain's first snapshot and
      before the ticket's quotes. The page leaves, the ticket's last view closes, and the question
      that comes after it begins the ticket anew. That this is the order in the one refusal was not
      observed.
    - *Measured for decision 10:* a request that was aborted before its 503 wrote nothing to the
      console in Chromium, Firefox and WebKit (a small server of the script, not the app).
    - Until part 2 a tool that asks about a ticket nobody shows gets the refusal; R1 has none but
      the page that leaves.
  - **The scale of the broker's IV rank is known.** Note B calls the units of the ranks unsettled.
    `tt` compares the platform's screen with the main field times 100 and saw 125.6 on the screen.
    In the 173 stored documents the main field is the one named `tos`, above 1 in 12; the one named
    `tw` is held at 1 there (counted 2026-12-19, no values kept). Part 1 writes the addendum.
  - **Left to the plans of the parts, as proposals:**
    - *Part 1:* the public lists of the broker are not copied in R1: one read brings 65 lists with
      14,030 entries (636 KB), and the largest has 3,384, where a list shows 100.
    - *Part 2:* a symbol counts as seen once its chain was read, so a wrong one never does. A chosen
      symbol that the broker cannot be asked about is taken where it was seen before, and else
      refused in words. The first showing of a list reads one instrument a symbol at 2 requests a
      second, about 50 s for 100 that were not read that day (computed): the metrics come first, and
      nothing more is built for it in R1. A list has 100 entries at most, the most of the topic
      `quotes`; of a longer one at the broker the first 100 are copied, and that is said. A second
      copy of a list asks, as Save does: replace it, or a new name. An edit of a list reaches the
      other windows by a small topic of its own (API-05), as the selection does.
    - *Part 3:* an unlinked window still follows a ticket of its own symbol that is selected
      elsewhere, as every window does today; an address with `ticket=ID` in an unlinked window opens
      the ticket there and writes no selection.
    - *Part 5:* the Status screen keeps its quote list in R1, kept in the browser as now.
      "Watchlists replace them" (From WP-0.8) is then not done.
  - **The source for the broker's search and lists** is its published schema, read on 2026-12-19
    (`developer.tastytrade.com/openapi/symbol-search.json` and `watchlists.json`), and then the live
    check, which differs from it in four points (note B).
  - **Not verified:** nothing of the app live; the check is one run on a closed market. Firefox and
    WebKit, the dark theme and a hidden window were not looked at. The sizes of the parts are
    estimates.
- From WP-1.8, part 1 (2026-12-19): the broker's side. Built in the backend alone, in one session,
  on Fable 5.2: no route, no wire, no page, no state file, **no live call.** The decisions are in the
  requirements, section 3, "WP-1.8, part 1"; what the stored documents and the published schemas
  say is in note B, addendum "WP-1.8, part 1".
  - **Built.**
    - *The interface* (`s3t.broker.interface`): `search_symbols(text)`, `watchlists()`,
      `public_watchlists()`; the records `SymbolMatch`, `BrokerWatchlist`, `WatchlistEntry`,
      `PublicWatchlist` and the six kinds of `SymbolKind`; `MarketMetrics.broker_iv_rank` and
      `broker_iv_rank_updated_at`.
    - *The broker module:* three entries of the allow-list; `tastytrade/symbols.py`, which holds
      every key of the three documents and never takes the identifier of the person out of one;
      the three reads of the client; the rank in `tastytrade/metrics.py`.
    - *The fake:* a search over its four underlyings, SPX, `/ES` with its contracts and 31 names
      that nothing else knows; four lists of one made-up person; two published lists; a rank that
      equals the one named `tos`, with its stamp, above 1 for AAPL.
    - *The recording and the replay:* the three reads, format 3 as before.
    - *`tools/broker_check.py`:* 14 more requests. It was run against the fake broker from a
      scratch script, not against the broker.
  - **For part 2, the exact list.**
    - **`Broker.search_symbols(text) -> list[SymbolMatch]`.** One request a call. Nothing is kept
      and nothing is held back but by the client's limit (`[broker] rest_rate`, 2 a second by
      default, burst 4): the route or the page spaces the typing. The broker's order, the exact
      symbol first; 20 at most at Tastytrade, and `SP` gives 20 without SPY and SPX, on the fake
      too, so **the own symbols first is the route's work.** `[]` means that the broker knows no
      match; it is also the answer, without a request, to an empty text and to one with a
      character outside letters, digits, blank and `. / : _ -`, or of more than 64 characters. **It
      raises while the broker cannot be asked:** `BrokerUnavailable`, `RateLimited`, `AuthError`
      (a 403 of this read; the grant is not refused by it), `BrokerProtocolError`. On a replay:
      `BrokerUnavailable` for a text that the recording does not hold.
    - **`SymbolMatch`:** `symbol` (the broker's name: what `equity`, `option_chain` and
      `market_metrics` take), `name` (empty where the broker states none), `kind`, `options`
      (`bool | None`: the broker's mark, to show, never to hide a match by: it was false live for a
      share class with a chain), `fund` (`bool | None`: true for a fund; None for everything else,
      which is no word that a match is a stock; never false live).
    - **`SymbolKind`:** `equity`, `index`, `future`, `option`, `crypto`, `unknown`. `equity` and
      `index` are what the topic `quotes` takes today; every other kind is a muted row (decision
      12). **A kind of `equity` does not say that the instrument can be read:** the fake's 31 names
      and its share class are found and raise `NotFound` at `equity`, which is the case of "a
      symbol counts as seen once its chain was read". No reader looks at a slash.
    - **`Broker.watchlists() -> list[BrokerWatchlist]`.** One request for all lists, whole, in the
      broker's order. `BrokerWatchlist`: `name`, `entries`; `WatchlistEntry`: `symbol`, `kind`. No
      identifier: a list is chosen by its name for the copy. An entry can be a future contract, an
      option (its symbol has blanks and 21 characters), a share class with its slash, a crypto
      pair, or of no kind. A list can have more than 100 entries. Raises as the search does.
    - **`Broker.public_watchlists() -> list[PublicWatchlist]`** (`name`, `group`, `count`). Nothing
      of R1 needs it. `count` is stated, live and on the fake; `group` is empty, since the broker
      states none with the sizes.
    - **`MarketMetrics.broker_iv_rank`** (0 to 100, **and above**; None where the broker states
      none) and **`broker_iv_rank_updated_at`** (the rank's own time; None where there is none).
      `s3t.refdata.metrics.Metrics.of(symbol)` gives the whole record of an underlying with an
      open chain, so the chain's head has the rank without a request. For a list,
      `Broker.market_metrics(symbols)` asks 50 symbols a request already and leaves out a symbol
      that the broker does not know; `Metrics` reads one symbol at a time and has no read of many.
      `EarningsFacts.report_date` is the date as stated: the next report only where it lies ahead.
    - **The fake, for the tests of parts 2 to 5** (`s3t.broker.fake.market`). The search: the exact
      symbol, the symbols that begin with the text, those that hold it, the names that hold it,
      by symbol within each, 20 at most, no case. `T` gives T first; `apple` gives AAPL; `SP` gives
      20 names without SPY and SPX; `/ES` the product and its contracts; `BRK.B` and `BRK/B` the
      share class, with `options` false. The lists: "Odd lots" (T, the share class, a crypto pair,
      an entry without a kind), "Core" (SPY, SPX, AAPL, the front future, an option of SPY),
      "Empty", "Long list" (120: the four underlyings, 30 names, 86 symbols that nobody knows).
      AAPL's rank is above 100. `FakeBroker.rest.fail`, `.throttle` and `.disconnect` make any of
      the reads fail; the test control of `tools/e2e_backend.py` has no word for it yet.
    - **A symbol in a path.** `/chain/{underlying}/{expiration}` is the one route with a symbol
      in its path; `/ES` and `BRK/B` cannot be asked there (requirements, "WP-1.8, part 1",
      decision 4).
  - **Tests** (`tests/broker/`): `test_symbols.py` (new, 65 cases: the parsers on the shapes of
    the live check and of the published schema, the reads on the fake, a 403, a 429, a document
    that is no list, the lists' owner in no record and no log line); `test_allow_list.py` (the
    frozen copy with the three entries, the paths that write refused, the interface's calls
    frozen, no call whose name writes); `test_metrics.py` (the rank); `test_replay.py` (the
    recording holds no key of the broker and nothing of the lists' owner; the replay);
    `test_fake_market.py`; `test_instruments.py` (the new records survive a recording);
    `tests/test_repo.py` (no key of the three documents outside the broker module).
  - **The check** (`tools/broker_check.py`, a stated live check, read-only): **32 requests at 1 a
    second, 14 of them new.** 9 searches, for `SPY`, `SP`, `aapl`, `apple inc`, `SPX`, `/ES`,
    `BRK.B`, `BRK/B` and `ZZZZQQ`; `GET /watchlists` once, of which it prints counts and key names
    and no name, no symbol and no value of an identifier; `GET /public-watchlists?counts-only=true`
    once; and, if the search found the share class, its instrument, its option chain and its
    metrics under that name.
  - **The owner's run, 2026-12-19, 13:14 New York, market closed: 32 of 32 answered 200.** What it
    measured is in note B, addendum "WP-1.8, part 1, the owner's run". What follows from it:
    - *The published lists state a size:* three keys under `counts-only`, `id`, `name` and
      `watchlist-entry-count`, and no group. **Built after the run:** the parser reads the key, and
      the fake states the same three.
    - *Decision 4 holds live for a share class:* `BRK/B` is read under that name, instrument, chain
      and metrics. **For part 2:** a symbol with a slash is a real case of a copied list and of a
      chosen match, not only of a future.
    - *`options` of a match is wrong there:* false for `BRK/B`, whose chain has 15 expirations.
      **For part 4:** show it as the broker's word at most; never grey out or hide a match by it.
    - *The fund mark is true or absent, never false.* **Built after the run:** the fake's funds
      all have it and nothing else has the key. **For part 4:** "ETF" where it is true, and no
      word where it is not.
    - *The search is wider than the symbol:* `aapl` gave funds on the stock whose symbols do not
      hold the text, and what is not exact is in the broker's own order. The fake's order (by
      symbol) is the fake's; **no test of parts 2 to 4 should lean on the order beyond "the exact
      symbol first".** Small letters and a name of two words are found.
    - *The forms of a list:* its `id` a text, the identifier of the person a number. **Built after
      the run:** the fake follows; the canary of the tests is a number now.
    - *The rank:* equal to `tos` and stamped in 50 of 50; none above 100 on the day.
    - **Found beside it, not planned into a package:** `stops-trading-at` of an AM-settled index
      option was 17:00 New York on the day before for one SPX and one SPXO contract, where the
      check of 2026-11-23 saw 16:15 and 16:00 (note B). The fake states 16:15. Nothing of the
      application's settlement instant reads the field; whether anything shown does was not
      looked into. And keys of the instrument and the metrics that the fake does not have (note
      B), none of them read.
    - **Proposed, not decided:** take `PublicWatchlist.group` out of the record, since the broker
      states none with the sizes and nothing reads it.
  - **The close of the build.** `make check` twice (2,399 backend tests and 620 of the frontend each time; load average 2.6 to 3.1 and 3.3 to 1.7), `make properties` twice (46 passed each time; load average 1.7 to 2.1 and 2.1), `make e2e` once in full (512 of 512, none run again; load average 2.1 to 3.3): nothing of the page changed, and the known 503 of a page that has left its symbol did not show.
  - **The close of what followed the run.** `make check` three times, each with 2,400 backend
    tests and 620 of the frontend (load average 1.7 to 2.6, 2.6 to 2.7 and 3.0 to 2.8): one line of
    a module's text changed while the first ran, so the second and the third are of the final
    tree. `make properties` twice (46 passed each time; load average 2.7 to 2.6 and 2.6 to 3.3).
    `make e2e` was not run again: no route serves the fake's lists or its search, and the fake's
    quotes and metrics values did not move.
  - **Not verified:** *written before the owner's run; what the run settled is above.* Every shape
    of the search and the lists rested on the first check of 2026-12-19, and the answer under
    `counts-only` on nothing. *Still not verified after it:* a rank above 100 live; a search while
    the market is open; a list with an option or a crypto pair among its entries. The rank's scale and stamp rest on 173 stored documents of November, not on a live
    read. The published schemas were read through a summary. Nothing of the page: no route serves
    any of this yet.
- From the coordinating session's check after WP-1.8, part 1 (2026-12-19):
  - **The suites on the final tree (`c4c7b69`):** `make check`: every check passed but one
    backend test, **1 failed and 2,399 passed** (load average 2.1 at its start, 2.8 at its end);
    `make properties` passed twice (46 tests; 1.9 to 2.3). `make e2e` was not run: nothing of the
    page changed.
  - **The one failure:** `tests/analysis/test_interest.py`,
    `test_a_batch_whose_session_is_lost_waits_for_its_send_again` (the small backend session's,
    2026-12-15). Every figure was right: one sweep, 338 asked, none unanswered. It failed on its
    last line, the time: 20.5 s of the virtual clock from the drop to the end of the sweep, where
    the test allows less than 20.
  - **Repeated the same evening:** alone, 20 passed of 20. Its file on the current tree: 1 failed
    of 3 (load average 2.9 rising to 5.9), then 8 passed of 8 (about 2.0). Its file on the tree
    of before part 1 (`632d552`, a copy in the scratch directory): 8 passed of 8 (5.9 falling to
    2.1). So 2 failures in 12 runs on the current tree, both while the machine was busier, and
    none in 8 on the tree before. **Not settled** whether part 1 moved it (the fake's market
    changed) or the load did; the file's own text and `s3t.analysis.interest` are unchanged
    since 2026-12-15.
  - **Read, not shown:** the test's clock is virtual, and the state file's writes run on a real
    thread (`s3t.store.state`), so how many steps of half a second pass before the sweep ends can
    hang on the machine. The small backend session ran the test 20 times alone and 20 times in
    its file without a failure, and the block of the first half of the backend session names
    the same kind of thing ("when the flush comes varies with the store's threads").
  - **No wrong figure, and no fault of the application is shown by it.** It makes `make check`
    fail now and then. Proposed, not decided: part 2 of WP-1.8, the next backend session, looks
    at it first: what the 20 s rest on (the rule gives 30 s before a batch is given up), and
    whether the bound is the fix's own or the rig's pace.
  - **Settled 2026-12-19 by part 2 of WP-1.8** (its block below): the rig was at fault, twice,
    and neither part 1 nor the rule. The 20 s counted the reconnect's random wait and a write of
    the state file on a real thread while the virtual clock ran on. The two tests count from the
    stream's return now, and the rig waits for the store's thread after each step of the clock.
- From WP-1.8, part 2 (2026-12-19 and 20): the lists and the wire. Built in the backend and on the
  wire, in one session, on Fable 5.2; **the page is not changed** (under `frontend/` only the
  generated files of `src/gen/`), and **no live call.** The decisions are in the requirements,
  section 3, "WP-1.8, part 2": the plan's fourteen proposals and the one on the unstable test,
  approved by the owner with the plan, every one as proposed.
  - **The unstable test, before anything else** (the block above). *Measured* (2026-12-19, load
    average 0.8 to 1.0; `docs/measurements.md`): of 30 runs all passed; from the drop to the return
    of the stream 3.06 to 10.12 s, from the return to the sweep's end 3.13 s every time. **The 20 s
    rested on no rule.** They counted two things that are not the sweep's. *The reconnect's wait:*
    a random draw, since the rig gives the fake broker no seeded source; computed, it alone passes
    the bound in 0.68 % of runs. *The write of the state file on a real thread,* while `until`
    moves the virtual clock: 100 ms of real time were read as about 8 s, and 200 ms failed the
    test alone. **The rig was at fault, twice; not the rule of 2026-12-15 and not part 1.** Which
    of the two it was in the two failures cannot be said: their timeline is gone.
    - *Built, the bound not widened:* the two tests that counted from the drop count from the
      return of the stream, against the rule: under 10 s for two batches (3.0 to 3.5 s in 12 runs),
      under 5 s for one (1.5 to 2.0 s). `SurfaceRig.until` (`tests/analysis/conftest.py`) waits
      for the store's thread after each step of the clock.
    - *My first form of it was wrong, and a test showed it:* `until` waited for the store before
      its first look, so a call that needs no time returned with the clock unmoved, and
      `test_a_newly_chosen_date_has_its_probability_without_the_timer`, which asks in a loop,
      never ended. The wait now comes after the step. Every test that uses `until` gets it.
    - *Checked:* the three tests of the block with the write slowed by 200 ms and by 400 ms
      pass. The three tests 200 times on the final tree: none failed (load average 2.2 falling
      to 1.2). A first loop of 200 was stopped and is void: it ran while the tree was being
      edited, and five of its runs met the backend half-built.
  - **Built.**
    - *E, the wait of a question about a ticket* (`s3t.analysis.tickets`, `_valued`; `ticket.py`,
      `not_valued`). A grid, a probability below a price, a save and a tool's evaluation wait
      until every leg that counts has its price and its IV and every expiration its forward, at
      most `READY_WAIT_S` (5 s) from when the service began to hold the ticket. A deleted ticket
      is 404 at once, also when deleted during the wait. *Seen to fail first:* 24 grids of 24 of
      tickets that no window shows refused ("no price for the 591 put of SPY:2026-12-11" the
      first); a save with legs without a price. *After:* 24 of 24 answered, each within a second
      of the virtual clock; a ticket of an expiration that is gone refused after 5.0 to 6.0 s with
      its reason, and at once when a window has shown it for 6 s. `tools/timings.py grid` before
      and after: no difference (`docs/measurements.md`).
    - *A, the store:* migration `0005_watchlist.sql` and `s3t.store.watchlists`. A state file at
      version 4 with a ticket, a saved copy, the selection and open interest opens at version 5
      with every row, and a copy of it is made before (`tests/store/test_watchlists.py`); a copy
      taken while the store runs holds the lists and passes the check of the foreign key.
    - *B, the services and the routes:* `s3t.analysis.symbols` (seen, the check of a chosen
      symbol, the search), `s3t.analysis.watchlists` (the lists, their order, the copy, a number
      that rises with every change), `s3t.api.watchlist_routes`. The chain service tells of an
      instrument whose documents it has read (`seen`).
    - *D, the selection:* `TicketService.select` asks the check for a symbol without a ticket.
    - *F:* `GET /api/chain?underlying=&expiration=`; the old route is marked deprecated.
    - *C:* `Metrics.many` (50 symbols a request, every request at once, each record the latest
      one of its symbol); one rule of the next report for the head and the rows (`next_report`);
      the rank in the chain's head; the topic `watchlists`; a subscription of `quotes` by a list.
    - *G:* one `make gen`. `watchlist.proto` is new; `channel.proto` and `chain.proto` got fields.
    - *`PublicWatchlist.group` is gone:* the interface, the parser, the check tool and their
      tests. The fake's whole document keeps the key, as the broker's does.
    - *The test control of `tools/e2e_backend.py`* has three more words (below), with a test.
  - **For parts 3 to 5, the exact list.** Every record and type is generated
    (`frontend/src/gen/api.ts`, `s3t/wire/v1/`). An answer that refuses is `{code, message}`.
    - **REST, the lists** (no feature: read and edited while the broker is away).
      `GET /api/watchlists` (`watchlist_list`): `WatchlistList {lists}` of `WatchlistSummary {id,
      name, revision, count, updated_at}`, in their order. `POST /api/watchlists`
      (`watchlist_create`), `{name, entries = []}`: 201 `WatchlistRecord {id, name, revision,
      entries, created_at, updated_at}`; 409 `name`; 422 `invalid`. `PUT /api/watchlists`
      (`watchlist_order`), `{order: [id]}`: `WatchlistList`; 422 unless the ids are exactly the
      lists. `GET /api/watchlists/{list_id}` (`watchlist_read`): 404 `watchlist`.
      `PUT /api/watchlists/{list_id}` (`watchlist_replace`), `{revision, name, entries}`: the
      record; 404; 409 `conflict` (the message names the revision it is at) or `name`; 422.
      `DELETE /api/watchlists/{list_id}` (`watchlist_delete`): 204; 404.
    - **`EntryRecord {symbol, kind, collect_open_interest = null}`.** `kind` is one of `equity`,
      `index`, `future`, `option`, `crypto`, `unknown`, and is required: who adds an entry has it
      from a match or from a list. An answer always states the mark; **a page that does not show
      the mark sends none, and the stored one stays.** A list has 100 entries at most, a name of 1
      to 64 characters, one name once (the case counts); there are 50 lists at most.
    - **REST, the broker's lists.** `GET /api/broker-watchlists` (`broker_watchlists`):
      `BrokerLists {lists: [{name, count, quoted}], most}`, one read of the broker, in its order;
      `most` is 100; 503 `unavailable`. `POST /api/watchlists/copy` (`watchlist_copy`), `{name,
      into = null, replace = false}`: 201 `CopyRecord {watchlist, listed, copied}`; 404
      `watchlist` (the broker has no list of this name); 409 `name` (an own list of that name:
      ask, then `replace: true` or `into`); 422; 503. `listed` above `copied` is to be said.
    - **REST, the search.** `GET /api/symbols?text=&broker=true` (`symbol_search`):
      `SymbolSearch {own, broker, broker_note}` of `SymbolRecord {symbol, name, kind, options,
      fund, lists, seen}`. `own` without a request, the exact symbol first, 20 at most. `broker`
      is null with a `broker_note` while the broker cannot be asked, null without one when it was
      not asked (`broker=false`, or no text), and a list, also an empty one, when it answered.
      `options` and `fund` are null for what is not known. No text: the symbols seen last. 422
      above 64 characters.
    - **REST, the selection.** `PUT /api/selection` is as it was for `{ticket}`. With `{symbol}`
      alone it can now answer 404 with the code `symbol` and 503 with the code `unavailable`;
      nothing is set and nothing is told then. **The page never sent a symbol alone:** part 3
      does, and says the refusal at the box.
    - **REST, a whole expiration.** `GET /api/chain?underlying=&expiration=` (`chain_rows`), the
      same answer as the old route. **Part 3 moves `lib/api.ts` (`CHAIN_TABLE`), `e2e/madeup.ts`
      (its route pattern) and the paths that `chain.spec.ts` and `shell.spec.ts` name; then the
      old route goes:** `chain_expiration` in `s3t/api/routes.py`, its lines in
      `tests/api/test_chain.py`, `test_security.py` (`SYMBOL_IN_ITS_PATH` becomes empty) and
      `test_health.py` (`BULK`), and one `make gen`.
    - **REST, the questions about a ticket** (`grid`, `below`, `save`): no field changed. A
      question about a ticket that the service has just begun to hold is answered up to 5 s later
      instead of refused. **Part 3 still ends the page's requests when it leaves a ticket**
      (decision 10: both sides).
    - **The wire, the lists.** `Subscribe.watchlists = 8` (`WatchlistsTopic {}`) and
      `ServerMessage.watchlists = 12`: `Watchlists {list}` of `WatchlistSummary {id, name,
      revision, count}`, every message the whole, at once and at every change; it goes on in a
      hidden window.
    - **The wire, a list that is shown.** `QuotesTopic.list = 2` (the id; empty by default, and
      then the topic is as it was). Symbols and a list together are refused. `Quotes.list = 3`
      (`Watchlist {id, name, revision, entry}` of `WatchlistEntry {symbol, kind}`), in every
      snapshot; `Quotes.metrics = 4` (`MetricRows`), in every snapshot and when the figures were
      read again. **`rows` and `metrics` hold the quoted entries alone, in the list's order: an
      entry of another kind has no row, no note and no figure, and the page draws it muted from
      `list.entry`.** `MetricRows {symbol, broker_iv_rank, broker_iv_rank_at_us, earnings,
      earnings_time, problem}`: columns; a rank or a time that is missing is NaN, a date an empty
      text, and `problem` says why figures are missing (empty where they were read). An edit of
      the list, in any window, gives a new snapshot; a deleted list ends the subscription as
      `INVALID` ("the list was deleted"); a hidden page ends it as `HIDDEN`, as any `quotes`.
    - **The wire, the rank.** `ChainHead.broker_iv_rank = 15` and `broker_iv_rank_at_us = 16`,
      both unset where the broker states none. The same figure as a row's. It can be above 100
      (AAPL on the fake). To be named as the broker's, with its time (decision 11). The Arrow
      answer of a whole expiration does not carry it.
    - **Fixtures** (`proto/fixtures/`): `watchlists.json`, `list_subscribe.json` and
      `list_quotes.json` are new, and no test of the page reads them yet; `chain_full.json` has
      the two fields of the head.
    - **The test control** (`tools/e2e_backend.py`): `POST /rest-fail?n=&status=` (the fake's next
      `n` REST requests fail, 503 unless given), `POST /rest-throttle?n=&retry_after=` (429),
      `DELETE /rest-fail` (none fails any more). The client tries a read five times, so `n=5`
      fails one read. **No method was added to `frontend/e2e/app.ts`:** it is a file of the page.
    - **The fake for the tests.** Its lists and its search are as part 1 left them. `BRK/B` is
      found by the search and has no instrument: a list with it shows the note "the broker does
      not know this symbol". `FakeTastytrade.mend()` is new.
  - **The pairs of a list (SUB-05), held by tests on the fake's lists** (`tests/api/test_quotes.py`):
    "Core" shown asks 9 pairs, the quote, the trade and the summary of SPY, SPX and AAPL, and
    reads 3 instruments, none for its future and its option; closed, its demand is none at once
    and the feed's held pairs go after the hold. "Odd lots" asks 3 pairs, for T, and reads 2
    instruments. Two windows with one symbol hold it once at the server (9 pairs where each
    window wants 6). The first 100 of "Long list": the two requests of the metrics are the first
    two, then 100 instruments one at a time, 12 pairs; shown for an hour
    it makes 12 requests of the metrics in all, 2 at first and 10 as figures fall due, and reads no
    instrument again. A hidden page gives the pairs up.
  - **As built: sixteen details, decided by the owner on 2026-12-20,** each put as a question with
    its context and what the other answer would change: **every one as built but detail 6, which
    became a setting** (requirements, section 3, "WP-1.8, part 2", "As built").
    1. *A tool's evaluation of a ticket (`TicketService.evaluation`) waits the same way.* The
       brief named a grid, a probability and a save. It has the same fault and the same helper.
    2. *A save evaluates the ticket again after its wait,* with the context of that moment: the
       last evaluation can be of before the quotes.
    3. *A symbol that is seen is written beside the chain's read,* once a day a symbol in one
       process: a chain does not wait for the state file. A read of a whole expiration over REST
       counts as a read of the chain.
    4. *The symbol that is followed already is taken without a check.* So a wrong symbol that
       the settings hold from before part 2 can be chosen again; it moves nothing.
    5. *The requests of the metrics of a list go out together,* so that both stand before the
       first instrument at the client's limit.
    6. *A list that is shown looks every 60 s whether metrics are due:* a look asks the broker
       only for the symbols that are. **Not as built:** it was a constant; the owner asked for a
       setting. Built the same day: `[metrics] look_s`, 60 s by default, 5 s to an hour, in the
       configuration and its example, with a test (a list with the setting at 600 s asks for
       figures that could not be read at its next look and not before).
    7. *A snapshot of a list always has `metrics`,* also before they were read: rows without
       values.
    8. *A row's metrics have no mark "estimated" for the earnings date.* The chain's head has it.
    9. *`GET /broker-watchlists` states `most`,* so that the page can say "the first 100".
    10. *A copy that replaces keeps the marks of the entries that stay,* as an edit does.
    11. *The name of a list is unique as written* (the case counts), per source of the data.
    12. *The broker has no list of the name: 404 with the code `watchlist`,* as for an own list
        that is not there.
    13. *Three fixtures of the new messages now,* before a test of the page reads them.
    14. *`FakeTastytrade.mend()`* for the control's `DELETE /rest-fail` and one test.
    15. *The services have no tests of their own beside their routes* (`tests/analysis/
        test_watchlists.py` and `test_symbols.py` of the plan were not written): 20 tests of the
        routes and 10 of the store's functions hold them.
    16. *Tests of other packages changed, each for the new schema or the new routes:* the store's
        version in `test_health.py` (5) and in the ticket service's test of a state file of
        2026-12-09 (at least 4); the lists of routes in `test_security.py`, `test_features.py`
        and `test_health.py`; `group-name` out of the keys of `test_repo.py`; the Arrow
        metadata in `test_columns.py` without the two fields of the rank.
  - **Found, not built; each decided by the owner on 2026-12-20.**
    - *An instrument that the broker does not know is read again at every showing of a list:*
      the registry keeps no failed read. The 96 unknown names of "Long list" are 96 requests, 48 s
      of the client's rate, each time it is shown. A real list has few such entries. **Decided: the
      registry keeps "not found" for the day, built with part 4.** Part 4 is a session of the
      page, so the backend's lines and their test come before it starts. **For the coordinating
      session to place.** To weigh there: a symbol that is listed during a day is then not found
      until the next day or a restart.
    - *The API tests' rig runs the surface's fits in the real process pool against the virtual
      clock* (`tests/api/conftest.py`): a fit that takes real time is read as many seconds. E's
      test of 24 grids failed for 4 of SPX on it, and passes with the fits in place (the fixture
      `steady`). The same kind of fault as the unstable test's. Not looked for elsewhere.
      **Decided: nothing changed here; a note for the coordinating session, which places a look
      at the rig.** No test fails on it today.
    - *The reconnect's wait of the fake is a random draw in every test with a drop.* **Decided:
      not seeded:** a seed with a long draw would fail the same test every run. A test that
      counts the wait is mended where it shows, by counting from the stream's return.
    - *The health record says nothing of the lists.* **Decided: not in R1.** The lists have a
      screen of their own in part 5; the Status screen stays as it is.
  - **The close.** `make check` twice, each with 2,475 backend tests and 620 of the frontend
    (load average 1.20 to 1.34 and 1.23 to 1.19); `make properties` twice, 46 passed each time (0.97
    to 1.27 and 1.27 to 1.23); `make e2e` once in full, 512 passed and 1 skipped by its own rule
    (Firefox writes no refusal to its console), none run again, in 14.5 minutes (1.19 at its start,
    2.16 at its end). **No 503 in the log of any of the suite's three backends:** the refused grid of
    a page that has left its symbol did not show. Before these, at the split point, the whole
    backend suite once: 2,456 passed and 3 failed, each for the new schema or the new routes (16
    above). Under `frontend/` the tree differs in `src/gen/` alone. **After the owner's decisions of 2026-12-20** (the
    setting of detail 6, with its test): `make check` once, 2,476 backend tests and 620 of the
    frontend (load average 1.07 to 1.40). `make properties` and `make e2e` were not run again: the
    change is one setting read in one place, and no property test and no page reads it.
  - **Not verified:** nothing live: no search, no copy and no metrics of many against the broker,
    and no list of the owner's was read by this session. The wait of a ticket's question in real
    time (the tests hold it on the virtual clock, with the fits in place). No page reads any of
    this yet: the muted rows, the search's two calls and the refusals at the box are parts 3 to
    5. The request counts of a list are the fake's; the broker's limit of 50 symbols a request
    for the metrics is note B's, not measured again.
- From WP-1.8, part 2b (2026-12-20): the registry keeps "not found", and the API tests' rig. Built
  in the backend and its tests alone, in one session, on Fable 5.2: **no route, no wire, no page,
  no `make gen`, no live call.** The decisions are in the requirements, section 3, "WP-1.8, part
  2b": four on the registry, approved by the owner with the plan, every one as proposed, and one
  on the rig, taken after the look.
  - **A. The registry keeps "the broker does not know it"** (`s3t.market.registry`).
    - *Seen to fail first, each for the reason found:* an instrument, a future, a chain and a
      futures chain that the broker does not know, each asked three times, were 3 requests each;
      "Long list" shown a second time had 6 of its 96 notes after a second, the rest at the
      client's rate; a chain of an unknown underlying opened twice read its instrument twice.
    - *Built:* a read that ended with the interface's `NotFound` stays held until the registry's
      day changes (`_ended`, which was `_drop_a_failure`); every other failure is dropped, as
      before. `Instruments.security(symbol, again=True)` asks a kept "not found" once more, and
      `Symbols.check`, the check of `PUT /selection`, passes it. One line of the log at INFO when
      an answer is first kept. Nothing else changed: no reader, no topic, no text.
    - *After:* each of the four documents is 1 request for three askings, also 13 hours later,
      and 2 after the day changed. "Long list": 100 instrument requests at its first showing, 96
      of them answered 404; shown again, no instrument request in 63 s and its 96 notes within a
      second of the clock. That second rests on no request being made: nothing waits at the
      limiter.
    - *Only the broker's answer is kept,* each case held by a test of the registry: a broker
      that was away, a rate limit, a refused grant and an answer that the client does not expect
      go to the client again at the next request. After a refused grant the client itself makes
      no call until a restart; that is its own rule (WP-0.3). A caller that gives up: the
      test of WP-0.7 stands.
    - *The box asks again:* a wrong symbol chosen twice is two requests and two answers 404; a
      row of a list that names it afterwards asks nothing and has its note; when the broker
      knows the symbol at a later choice, the choice is taken and the registry gives the
      instrument to every reader at once.
    - *Not as the plan's text said:* a text with a space ("a b") is not refused by the client's
      allow-list. It is asked, answered 404 and kept, as any unknown symbol. What the allow-list
      refuses before a request (a text such as "a*b") costs nothing and is not kept.
    - *`tools/timings.py demand` was not taken before and after:* none of its cases holds a list,
      and A changes no first showing.
    - *Tests:* `tests/market/test_registry.py` (17, 11 before: kept for the day, four cases of a
      read that could not be asked, a text that is no symbol, asked again on word; `test_an_error_
      is_not_kept` is cut into these), `tests/api/test_quotes.py` (the list shown again),
      `tests/api/test_chain.py` (an unknown underlying), `tests/api/test_ticket.py` (the choice).
  - **B. The look at the rig** (`tests/api/conftest.py`; nothing changed for it). *Method:* a
    throw-away pytest plugin outside the repository wrapped `NumericsPool.run` and wrote a line a
    task: the test, how the task ended, its real time, and the seconds of the test's clock that
    passed meanwhile. `tests/api`, 368 tests, eight runs in two rounds: the pool as it is (twice),
    each task 200 ms slower (twice) and 400 ms slower, each task in place (twice), each task in
    two warm worker processes. Load average 0.85 to 1.7 (`docs/measurements.md`).
    - *21 tests ran a task of the real pool.* A test starts worker processes of its own, and
      the first answer of one comes after about half a second of real time (0.52 to 0.56 s).
    - *15 of them never saw the answer:* eight of `test_chain.py`, six of `test_ticket.py`,
      `test_page.py::test_another_window_keeps_what_it_shows`. The test was over after 0.03 to
      0.35 s of real time and the first fit was cut off with the backend. They assert nothing
      of a fit, so nothing failed, slowed or not; with the tasks in place or in warm workers,
      where every fit lands, they pass too. A comment of one ("all of them with the first fit")
      described a fit that the test never saw.
    - *Four waited for the worker on the clock.* `test_the_ticket_topic_sends_the_whole_ticket`,
      `test_a_leg_without_a_bid_is_estimated_on_the_wire` and `test_the_grid_puts_the_strikes_
      that_count_among_its_prices` wait in `last`, 120 s of the clock at most, for the first
      market-implied value or the IV of a leg: 42 to 45 s idle, 56 to 60.5 s at 200 ms more,
      71.5 to 75 s at 400 ms. On a machine where a worker's start takes three times as long they
      would say "it did not come in time"; no wrong figure. `test_the_route_of_the_probability_
      below_a_price` waits the same way and then asks five times a second apart for the fit of a
      newly asked date: **it failed in both runs at 200 ms more and in the run at 400 ms** ("its
      wings wait for its at-the-money IV"). A warm worker answers that fit in 0.01 to 0.02 s;
      the margin is about a tenth of a second of real time.
    - *`test_page.py::test_a_hidden_page_lets_its_subscriptions_go`* compares counts of pairs,
      and the surface chooses its wings after its first fit. It passed in all eight runs, with
      two fits landed (plain), none (slowed) and all (in place, warm). Not shown to fail.
    - *`test_health.py::test_a_watched_surface_is_fitted_in_worker_processes_and_reported`* is
      about the pool and waits for the worker in real time, 180 s at most. Its text called it
      "the one test through the real pool"; it was one of 21.
    - *No test asserted that a simulation comes back from a worker:* the one place said "its
      numbers are there, or not yet".
    - *Read, not probed:* `tests/system/test_backend.py` and `tests/reference/` start no task
      of the real pool (no view takes a watch in the first; the second has the pool in place).
  - **B. Built on the owner's word** (2026-12-20, as proposed; requirements, section 3).
    - *The rig runs the pool's tasks in place by default:* `running()` gives the backend
      `InPlace()` unless a test hands it a pool of its own or asks for the real one
      (`real_pool=True`). `InPlace` moved to `tests/api/conftest.py`; `tests/analysis/conftest.py`
      takes it from there, and every import of it stands.
    - *The real pool in two tests that are about it:* the health test, as it was, and
      `test_the_simulation_of_a_ticket_comes_back_from_a_worker_process`, new: a ticket shown, its
      P50 and CVaR with 2,000 paths from a worker whose process id is not the backend's, waited
      for in real time (180 s at most, as the health test), nothing counted on the clock.
    - *`steady` is gone;* its four tests use `rig`, and a comment above them says what their
      wait of 5 s rests on.
    - *The topic test states one outcome:* it waits for the simulation's numbers and asserts
      them. `last` and `call` say in their text what they wait for. **No bound was changed.**
    - *Repeated:* the eleven changed or new tests 20 times alone each, then `test_ticket.py`,
      `test_health.py`, `test_quotes.py`, `test_chain.py` and `test_registry.py` 20 times each:
      320 runs, none failed (load average 0.8 to 1.9).
    - *Faster by the way:* `tests/api` took 119 s as it was and 109 s with the tasks in place
      (the probes' runs; 15 tests no longer start a worker to no end).
  - **For parts 3 to 5.**
    - *A row of an unknown symbol says what it said:* the note of kind `NOTE_KIND_UNKNOWN`, "the
      broker does not know this symbol". No new field, no time in the text. At a list's first
      showing it comes when the symbol's turn at the client's rate comes (one instrument a
      symbol, two a second); at every later showing that day within one flush.
    - *The row keeps its note until its list is shown again,* also after the box has found the
      symbol. The page that wants the row to mend sooner subscribes again.
    - *The box:* `PUT /selection` of a symbol that was not seen asks the broker at every choice.
      Unknown is 404 with the code `symbol` every time, one request each; the broker away is 503.
      So a test of the page that types a wrong symbol twice makes two requests, and the test
      control's `rest-fail` counts each.
    - *"Not found" lives in the backend's memory:* the New York day of the data or a restart
      forgets it (the test control's `restart` too, since it builds the backend anew; read, not
      run). A list with unknown entries is slow once a day a backend, not once a showing.
    - *The fake:* `BRK/B` is found by the search and has no instrument, so it is the case of a
      match that the box then refuses, every time it is chosen.
    - *What the tests of the page can lean on:* nothing of B reaches them. The browser suite's
      backends (`tools/e2e_backend.py`) use the real pool in real time, as before, and a page's
      wait for a market-implied number is a wait of real time there. In `tests/api` a figure
      that needs a fit or a simulation is there in the turn of the loop that asked for it, on
      every machine: a new backend test of a route for the page can count its waits on the
      clock.
  - **Found, not built.**
    - *The 15 tests that never saw a fit now see every fit.* They pass, and nothing in them was
      changed; what their comments say of a first fit is true now. Not gone through one by one
      for assertions that a landed fit would allow to be stronger.
    - *A kept "not found" is not in the health record,* nor is its count. Not proposed for R1.
    - *After a choice that the broker could not answer* (away, a rate limit) the kept "not
      found" of that symbol is gone, and its next reader asks once. One request; left as it is.
  - **The close,** on the final tree of the code, one run after the other. `make check` twice,
    each with 2,486 backend tests (2,476 before the part, 9 of A, 1 of B) and 620 of the
    frontend, every check passed (load average 1.25 to 1.40 and 1.40 to 1.58); `make properties`
    twice, 46 passed each time (1.58 to 1.36 and 1.36 to 1.44); `make e2e` once in full, 512
    passed and 1 skipped by its own rule, none run again, in 14.4 minutes (1.44 at its start,
    3.31 at its end). No answer 503 in the log of the suite's backends. Before these: the whole
    backend suite once after A alone, 2,485 passed (1.1 to 1.2). Nothing under `frontend/` and
    nothing under `proto/` changed.
  - **Not verified:** nothing live. When the broker begins to know a symbol on its first day,
    and so how often the box's second asking finds what the first did not. The registry's rule
    on a replayed recording (the replay answers `NotFound` for a call that was not recorded; it
    is kept the same way; read, not run). The probes' figures are of one machine on one day,
    not idle to the standard of a timing. The four tests that waited for a worker were not
    shown to fail under a real load, only with a slowed task. No page reads any of this.
- From WP-1.8, part 3 (2026-12-20): the windows. Built in the page, in one session, on Opus 5.5; of
  the backend one thing, the old route of the chain with its tests and one `make gen`. **No live
  call.** The decisions are in the requirements, section 3, "WP-1.8, part 3": thirteen, approved by
  the owner with the plan, every one as proposed; and in the product definition, 6.3, "Decided
  2026-12-20".
  - **Where the selection went, before anything was built on it.** It was read inside the store of the
    ticket, one a symbol. It is the window's now: `stores/following.svelte.ts` (`Following`), one for
    the life of the workbench screen, with the one subscription of `selection`; the store of a ticket
    hears it from there (`Selections.listen`). That move alone changed nothing: the four specs that
    touch it passed as they were (213 in the three engines) before a window followed anything.
    - *The address stays the one place that says what a window shows.* `Following` moves a window by
      `setParams` and reads the symbol from `route.params`. *A linked window moves by the topic alone,*
      also after its own choice: an answer of a route has no order among the choices of several windows.
    - The rules are plain functions with unit tests (`lib/following.ts`: `choiceOf`, `openingSymbol`,
      `isLinked`, `symbolOf`).
  - **Built.**
    - *A, B: the windows.* `SymbolBox.svelte` (the box, the link button, the pop-up of a refusal); the
      opening by the address; `ticket=ID`; `link=off`; the menu that leads an unlinked window back
      (`backTo`, `stores/route.svelte.ts`). *A hidden window:* its address and its box change at once; the
      stores of the symbol it leaves close, and those of the new one are made when it is shown, so it
      asks for nothing, not even for the list of the symbol's tickets.
    - *C: a wrong symbol.* `symbolChoose` (`lib/api.ts`) sends `{symbol}` with a limit of 20 s. An
      unlinked window asks the topic `chain` for the symbol beside the one it shows.
    - *D: what belongs to a ticket* (`lib/ticket/working.ts`). `Working.place` rises when another ticket
      takes the place from outside, and every edit, load and save carries the number it was asked under.
      The quantity controls of the chain and of the ticket, the box of a purchase price and the question
      of Save close on it (`QuantityControl.dismiss` drops what is being typed first). `close()` says
      whether something still waited, and the next symbol's ticket says it.
    - *E: the requests.* The reads of `lib/api.ts` take a signal; `Working` aborts them where its epoch
      rises, and `ChainStore.close` its tables. An aborted call throws `CallFailed` of the code `ended`,
      which the guard turns into "moved on": nothing is said, no question stays under way, and the queue
      goes on at once, where a held answer kept it for up to 10 s.
    - *F: the chain's route.* The page and its tests ask `GET /api/chain?underlying=&expiration=`. After a
      full `make e2e` in which the backends were asked the old path 0 times, `chain_expiration` went, with
      its lines in `test_chain.py`, `test_security.py` and `test_health.py`, **and in
      `tests/reference/test_reference_wire.py`, which the list of part 2 did not name.**
  - **Seen to fail first** (the tree without D and E, three engines): the chain's control stayed open on
    another ticket; the ticket's control stayed open after a deletion, where the next ticket has a row of
    the same contract (*found here*: the row alone does not say whose it is); an edit that waited
    landed on the next ticket; two windows, one of them unlinked, made two tickets of one symbol; a
    grid held by the test and refused with 503 after the page had left its symbol was written to the
    console by Chromium and WebKit (Firefox writes none), **which is the refused grid of 2026-12-18 on
    demand**; a held grid kept the next ticket's questions waiting. The rule of the tests' `errors` is not
    changed.
  - **Found.**
    - *A filter of `shell.spec` would have matched nothing after the move* (`/api/chain/` with its last
      slash) and passed for no reason; it was changed with the route.
    - *The control's `rest-throttle` with a long time holds every later request of that backend* (the
      client pauses its whole bucket). The page's tests use `rest-fail` (`Control.restFail`,
      `restMend`).
    - *Three of the new browser tests passed, or failed for another reason, on the tree without the
      fix,* and were corrected before it: one waited as long as the page's own limit of 10 s.
    - **The ticket's first row wraps for a moment at 1024 by 600, and its buttons jump.** Older than this
      part (the panel's row is not touched by it; "From WP-1.7R, part 3b" names the wrap). *Measured* in
      six openings of a condor (WebKit and Firefox): while the mark of notes and "DTE: 41" both stand in
      the row it takes a second line, and the collapse button goes from x 985, y 53 to 567, 83 and back
      when the note goes, up to 1.4 s later; in three of the six after the graph was drawn. Chromium did
      not wrap in four. A click that meets the jump does nothing. **It is what most likely failed one test
      of the close** (below); the trace of that run was lost, so it is not shown. *The remedy, read and not
      built:* the name's `flex: 1 1 180px` (`TicketPanel.svelte`, `.name`) asks for the width at which the
      row is broken; its least width is 120 px, and with that as the basis the row has room. Proposed for
      the next part that touches the page, since the owner had agreed to close this one as it is.
  - **As built, not in the plan: decided by the owner on 2026-12-20, every one as built.**
    1. *An unlinked window whose symbol cannot be asked about says "NOPE was not opened: the broker cannot
       be asked now."* and not the rest of decision 7's sentence: it cannot know whether the symbol was
       opened here before.
    2. *A refusal of the box is closed by Esc before a maximised payoff is left* (the key is the box's).
    3. *A browser's window that loses the focus keeps what is being typed in the box:* the person is in
       another window of the application. Leaving the box itself drops it.
    4. *Enter on the symbol that is shown* tells it to the others where they share another one; where they
       share it, nothing is asked.
    5. *The box of a purchase price closes with the quantity control* when another ticket takes the place.
  - **For part 4, the box's pop-up.**
    - *The box is `SymbolBox.svelte`,* lent to the top line by the workbench; it knows `Following` alone.
      A match or a row that is clicked calls `following.choose(symbol)`: linked it sets the selection,
      unlinked it checks by the chain; a refusal comes back as `following.refusal` (the symbol and the
      words), the symbol under way as `following.asking`. Two choices at once: the last one wins.
    - *The box drops what is typed when it is left,* so a click in a pop-up has to keep the focus or take
      its symbol before the blur. The refusal is a popover of its own (`popover="auto"`): a second one
      closes it.
    - *The box is 138 px wide now,* and the states of the line have what they had (231 px at 1024).
    - *The broker's rank* replaces "IVR —" in `Workbench.svelte` (`.rank`, 44 px).
    - *`GET /api/chain` is the one route of a whole expiration.*
  - **For part 5, the screen "Watchlists".** A click on a symbol there is a choice for the windows that
    follow: a `Following` of its own for the screen would hold a symbol and an address that the screen
    does not have; `symbolChoose` of `lib/api.ts` is enough, with its 404 and 503 said on the row or beside
    it. Whether that screen can be unlinked is not decided. The menu leads a linked window back to
    the shared symbol, so a click there and then "Workbench" shows it.
  - **For WP-1.9, on the live broker.** A wrong symbol and a search's match that the box refuses; how long
    the choice of a symbol that was not seen takes (one instrument request, and the chain after it); the
    20 s of the choice while the broker is slow; several windows on two monitors through a trading day:
    whether a click in a window of another symbol, which moves every linked window, is what the owner
    wants, or whether windows are mostly unlinked; the pairs of a window that moves (SUB-05: those of the
    symbol it left stay for the hold of 15 s).
  - **For part 3b, a link by the ticket** (decided by the owner on 2026-12-20, at the look: "could the
    linking be ticket based not symbol based? So that in new unlinked window the user can work on the
    different ticket with the same root"; agreed as a part of its own with a brainstorm first). Nothing of
    it is built or designed.
    - *Why it cannot be done today* (read in the code, seen in the tests): an unlinked window follows a
      ticket of its own symbol that is selected elsewhere (decision 1), and the page has no way to
      start a second ticket. Both windows look for the symbol's newest ticket, so both edit the same
      one. `ticket=ID` opens another one in an unlinked window, until one of that symbol is selected
      elsewhere. Load puts a saved ticket in place of the working one, so it changes every window that
      shows it.
    - *What is there for it:* the backend keeps several working tickets of a symbol (`POST /tickets`,
      `GET /tickets?underlying=`, `DELETE /tickets/{id}`), and the page deals with them since WP-1.5R;
      `Working.open`, the rule that a look keeps the ticket shown, `Working.place`.
    - *What it would change:* decision 1 of this part; decision 8 of the scope (an unlinked window would
      keep `ticket=ID` in its address, or a reload does not find its ticket again); perhaps decision 10
      of this part (a symbol gets one ticket).
    - *To talk over with the owner:* whether an unlinked window goes on with the shared ticket until a
      new one is asked for (proposed), or begins with one of its own, empty or a copy; where "New ticket"
      stands (the ticket's first row wraps at 1024 by 600 already), and whether a linked window has it;
      **which ticket a linked window shows when it comes to a symbol with several** (today the one
      changed last, which could be the unlinked window's); how such tickets are listed, told apart (the
      generated name has no strikes) and deleted, since the page has no delete; what becomes of them
      when their window is closed; what is linked then, the symbol, the ticket or either by choice; the
      pairs of two tickets side by side (SUB-05).
    - *For the coordinating session to place.* Proposed: before part 4, whose pop-up chooses a symbol for
      a window and so rests on what a link is.
  - **The looks.** By the session in the three engines at 1440 by 900, 1024 by 600 and 800 by 560, light
    and dark: linked, unlinked, refused, asked about, the broker away, the word of an edit that was not
    made (108 pictures, read joined). Measured: the top line 38 px at the three sizes in every state, the
    box 138 px, the button 26, 4 between; from the rank to the right group 251 px at 1024, which is the
    231 px of the states and two gaps of 10. *Seen and mended:* the unlinked icon read as "</>"; it is
    the chain struck out. *Seen and kept:* the word of an edit that was not made is cut in the ticket's
    line before "was not made", at 1440 and at 1024; the whole is in its title and in its pop-up. Another
    order was offered to the owner, who keeps the sentence ("good and clear").
    **The owner's look (2026-12-20),** on the look backend: following, the link and the wrong symbol "work
    very well"; the message reproduced with two windows by the steps of the session. No change asked but
    part 3b.
  - **The runs of the close** (2026-12-20, on the final tree, one after the other): `make
    check`, 2,482 backend tests (2,486 before the part: the four of the old path are gone) and 644 of the
    frontend (620 before), in 9 minutes (load average 0.91 at its start, 1.09 at its end); `make e2e` in
    full, **592 passed, 1 failed** and 1 skipped by its own rule (513 tests before the part, 594 now) in
    16.5 minutes (1.09 to 3.39); `make properties`, 46 passed in 42 s (3.39 to 3.02), no failing input and
    none that named `too_slow`; `make e2e` again, 593 passed and the 1 skipped in 16.6 minutes (3.02 to
    4.05); `make check` again, 2,482 and 644 (4.05 to 2.03); and since one run had failed `make e2e` a
    third time, 593 passed in 20.1 minutes (2.03 to 20.7: another job of the machine began).
    **The failure:** WebKit, `payoff.spec.ts`, "a refused click in the chain is said in the line of a
    collapsed ticket": the click on the collapse button had done nothing. Its trace was cleared by the
    next run, which the session had chained to it (the rule to read a trace first was broken). Alone it
    passed 60 times of 60 in WebKit (load average about 4). The likely cause was then found by measuring
    ("Found", the ticket's first row). Before them:
    `make e2e` in full at the split point, without D and E and with the old route still there, 560 passed
    and 1 skipped by its own rule in 15.8 minutes (load average 2.5 to 2.6), the old path asked 0 times,
    and three answers 503 in the backends' log, each the new test's of a broker that cannot be asked.
  - **Not verified:** nothing live and no real quotes. Two monitors, a window in the background of a real
    browser (the tests say "hidden" to the page as a browser does), Safari itself, a screen reader beyond
    the accessibility tests. The store `Following` has no unit tests of its own: its rules have, and the
    browser tests hold the rest. A choice that the topic tells late or in another order than the answers
    was read through, not run. The 15 s of the broker client's five tries are computed from its settings;
    the browser tests of a broker that is away took 5 to 13 s each as a whole, and the limit of 20 s is
    held by a unit test.
- From the brainstorm of WP-1.8, part 3b (2026-12-20): a link by the ticket. A session of its own that
  built nothing, on Opus 5.5: **no code, no live call, no mock-up changed.** The owner's eight decisions
  are in the requirements, section 3, "WP-1.8, part 3b, the brainstorm", with what each takes back, the
  pairs and the details a to h of the build, agreed by the owner at the end; and in the product definition, 6.3, "Decided
  2026-12-20 (owner, the brainstorm of WP-1.8, part 3b)". For the coordinating session to place: the
  build below.
  - **What two windows do today, seen** on the fake broker (`tools/e2e_backend.py` on port 4187, Chromium
    at 1440 by 900, a throw-away script in the scratchpad; load average about 10, the owner's jobs: no
    timing was taken). Window A linked and window B unlinked, both on SPX; the selection SPX and no
    ticket; no ticket of SPX. Every case went as read in the code before.
    - *A click in B first:* B made T1 and selected nothing; A showed no leg. A click in A then showed T1,
      was not made, and said "Another ticket has taken the place of the one shown: a change that still
      waited was not made." A's next click was made on T1 and selected it, and B showed it. From then on
      both edit T1.
    - *A click in A first:* A made T1 and selected it; B showed it, and B's click was made on it (+2 in
      both).
    - *`ticket=T0` in B, T0 another ticket of SPX:* while the selection named T1, **B showed T1 at once and
      not T0** (the store opens T0 and then hears the selection, which names another ticket of its
      symbol; part 3's suite had seen only a ticket of another symbol). With the selection on SPX and no
      ticket, B showed T0 until A's next click selected T1, and then T1. In A the address selected T0, and
      both showed T0. The id left both addresses.
    - *Load in B:* the saved copy went into the one ticket that both showed, and both showed it; nothing
      was selected.
    - *A reload of B after `ticket=T0`:* B showed the symbol's newest; T0 was not found again. A reload of
      A showed the same.
    - *Read, not tried:* the page has no New ticket and no delete of a working ticket (`TicketStore.delete`
      is there, and no control calls it); the application deletes no working ticket; a choice of a symbol
      selects it without a ticket, so a linked window shows the symbol's newest.
  - **The decisions, in short.** One link, by both: an unlinked window keeps its own symbol and its own
    ticket (decision 1 of part 3 taken back). An unlinked window keeps the ticket it showed, its id in its
    address (decision 8 of the scope taken back for it). A linked window that comes to a symbol shows the
    ticket selected last for it, kept by the backend. Clear starts a new empty ticket, and the old one
    stays in the list (the rule of 2026-12-07 taken back; the owner's own idea, evaluated in the session).
    New and Copy at the head of the Load menu, the symbol's working tickets listed above its saved ones,
    with a delete. Tickets kept until the person deletes them. An unlinked window whose ticket is deleted
    elsewhere shows none (not as proposed).
  - **Part 4, the box's pop-up, need not wait for the build.** The link button keeps its name, its look and
    its place; only its title changes. Nothing new stands in the top line: New and Copy are in the Load
    menu, and Clear keeps its place. What a choice of a symbol does to a window's ticket does change
    (decision 3; detail a), but behind `following.choose(symbol)`, in the backend's `select` and in the
    ticket store: part 4 only calls it. *For part 4's brief:* its tests assert the symbol after a choice,
    not the ticket. The two parts share `SymbolBox.svelte` and `Workbench.svelte`: one after the other, in
    either order, not side by side in the shared tree.
  - **The ticket's first row does not get worse,** since nothing is added to it. Its remedy ("From WP-1.8,
    part 3", "Found": the name's `flex: 1 1 120px` in `TicketPanel.svelte`) is still the build's first
    step, with its own test: the build's browser tests click the Load menu and Clear in that row many
    times in three engines, and the jump failed one WebKit test at part 3's close.
  - **The build of part 3b, proposed** (the backend S with no change of the wire and no `make gen`, the page
    M; one session, Opus 5.5, plan mode first). It applies the details a to h of the requirements'
    block, agreed by the owner on 2026-12-20.
    1. *The row's remedy* (one line). Test: at 1024 by 600 a ticket with the mark of notes and the DTE
       stays one line, and the collapse button does not move when the note goes; three engines.
    2. *The backend: the ticket selected last for each symbol* (`analysis/tickets.py`). The selection's
       setting keeps a map of symbol to ticket, written whenever a ticket is selected, its entry dropped by
       `delete`. `select(symbol, None)` names the map's ticket where it is still there, else none. Tests
       (`tests/analysis/`, `tests/api/test_ticket.py`): AAPL and then SPX bring T1 back; a deleted ticket
       brings none; the map is read again after a restart; it is per source; it is bounded (g).
    3. *The rules* (`lib/following.ts`, unit tests): the address of an unlinked window holds its ticket; a
       selection is no choice for it.
    4. *`Following`* (`stores/following.svelte.ts`): the selection's ticket goes to the store of a linked
       window's ticket only; the store of an unlinked one hears only that the selection was told (an edit
       still waits for that). `openTicket` keeps the id in an unlinked window's address. `link(false)`
       writes the id of the ticket shown; `link(true)` takes it away and shows the shared symbol and
       ticket at once.
    5. *`Working`* (`lib/ticket/working.ts`, about 25 unit tests in `working.test.ts`): an unlinked mode
       that holds its ticket; `fresh(body)` behind Clear, New and Copy (a linked window selects the new
       ticket, an unlinked one reports its id for the address); a ticket taken from the list; the symbol's
       working tickets as a quiet job; a delete of any of them; decision 8 (none, and a first ticket made
       without the look); the details a to d and f.
    6. *`TicketStore` and `Workbench.svelte`:* the new calls wrapped; Clear is `fresh` of an empty body; an
       unlinked window's address follows the id of its ticket.
    7. *`LoadMenu.svelte`* becomes the menu of the symbol's tickets: New and Copy, the working tickets
       (decision 6), the saved ones as now. `TicketPanel.svelte`: Clear's title and the information text.
       `SymbolBox.svelte`: the link button's title.
    8. *Browser tests* (`windows.spec.ts`, `ticket.spec.ts`; three engines).
       - *Two windows, A linked and B unlinked on one symbol:* unlinking keeps T1 and puts its id in B's
         address. Clear in B gives B T2, while A keeps T1 with its legs; neither window's edits move the
         other, and the selection stays T1. A reload of B shows T2 again; B linked again shows T1, and the
         id leaves. Clear in A selects a new T3, and B keeps T2; Clear is disabled on an empty ticket. The
         menu lists T1, T2 and T3, told apart, the one shown marked; a click on T1 in A selects it. Copy in
         B makes T4 with T2's legs. T2 deleted from A's list: B shows none and says so, and B's next click
         makes a ticket of its own, not T1 or T3. A chooses AAPL and then SPX and gets T1 again, not B's
         newest. `ticket=T1` in B while the selection names T3 shows T1 and keeps it (today's case of
         "seen", above, turned round).
       - *Three windows, A and C linked, B unlinked:* Clear or New in A: C follows, B does not. B's Copy
         and B's choice of SPY move nobody; B shows SPY's newest, held in its address (a). B's ticket
         taken from the list in C is selected, and A follows. C hidden while A clears: C changes at once
         and asks for nothing until it is shown (SUB-04).
       - *Changed:* "an unlinked window still shows a ticket of its own symbol that is selected elsewhere"
         turns round; the unlinked `ticket=ID` test keeps the id in the address; Clear's tests expect a
         new id and the old ticket in the list; the tests that use the name "Load" follow detail e; "a
         symbol gets one ticket from two windows" stays (h).
    9. *The close:* `make check` twice, `make properties` once (the backend changed), `make e2e` in full;
       a look in the three engines at 1440 by 900, 1024 by 600 and 800 by 560, light and dark; then the
       owner's look; the requirements closed again (UI-02, API-07, the list of WB-09), and a block in
       this section.
    - *Size, estimated:* M in context, the backend small and the page's store intricate. One session, with
      a checkpoint after steps 1 to 5 and their unit tests where the owner runs `/context` (part 3 ended
      at 64 %; the session's guesses err both ways). Should it not fit: steps 1 to 5, then 6 to 9.
    - *Read first:* this block; the requirements' block "WP-1.8, part 3b, the brainstorm"; "From WP-1.8,
      part 3" above; `lib/following.ts`, `stores/following.svelte.ts`, `lib/ticket/working.ts` with
      `working.test.ts`, `stores/ticket.svelte.ts`, `LoadMenu.svelte`, `windows.spec.ts`.
  - **Not verified.** The look was in Chromium alone, at one size; Firefox and WebKit have seen part 3's
    cases only through its suite. The pairs of two tickets side by side are estimated from the counts of
    2026-12-04 and 05, not measured. Nothing of the decisions is built or tried; the room the remedy gives
    the first row is part 3's measurement, not measured again.
- From WP-1.8, part 3b, the build (2026-12-21): a link by the ticket. Built in one session on Opus 5.5,
  with a checkpoint after steps 1 to 5. The owner ran `/context` there: 32 %, and the session went on.
  It changed the page, and in the backend `analysis/tickets.py` alone. **No change of the wire, no
  `make gen`, no live call.** The plan was approved by the owner on 2026-12-21 with its eight proposals
  as proposed. Its decisions, and four details as built that the owner decided the same day as built, are
  in the requirements, section 3, "WP-1.8, part 3b, the build". The brainstorm's decisions and the details a
  to h were applied as agreed, and none was taken again.
  - **Built.**
    - *The first row* (`TicketPanel.svelte`): the name's basis is 120 px; it was 180 px. At 1024 by 600
      the row stays one line while the mark of notes and "DTE" stand in it, and the collapse button
      stays where it is when the note goes.
    - *The backend* (`analysis/tickets.py`): the ticket selected last for each symbol, kept by source in
      the setting `selection.<source>.last`, at most 500 symbols, the oldest choice going first. A
      symbol chosen without a ticket selects that ticket where it is still there. A deleted ticket
      leaves the map. The route's text in the OpenAPI schema is untouched.
    - *The rules* (`lib/following.ts`): a selection is no choice for an unlinked window, and an unlinked
      window's address holds its ticket.
    - *`Following`* (`stores/following.svelte.ts`). `ticket=ID` stays in an unlinked window's address
      (`hold`), and a ticket of an address that is gone leaves that window with none (`noneToHold`).
      Linked again, the window shows the shared symbol and its ticket at once, and the id leaves.
    - *`Working`* (`lib/ticket/working.ts`). An unlinked mode, read from `selects`: it holds its ticket,
      and shows the symbol's newest once (a). A ticket it holds that is gone leaves none, with the word
      (8). `fresh` makes a ticket for Clear, New and Copy; `show` takes one from the list; `tickets` is
      the list; `discard` deletes one (d). `remove` is unchanged.
    - *`TicketStore` and `Workbench.svelte`.* The store wraps the new calls, its `id` is state, and Clear
      is `fresh`. An effect writes an unlinked window's ticket into its address.
    - *`TicketsMenu.svelte`* (it was `LoadMenu.svelte`). The button is "Tickets", with the same icon (e).
      At its head are New and Copy. Then come the working tickets, the one changed last first, each
      named by its own name or by its legs in short (`legsShort` in `lib/ticket/panel.ts`), with the
      one shown marked and a bin that deletes on a second click in its row. The saved tickets follow,
      as before. Clear's title, the information text and the link button's titles say what changed.
  - **Seen to fail first.** The first row's test failed in all three engines on the tree of part 3,
    not only in WebKit and Firefox: the note of an estimate stays, and with it Chromium wrapped as
    well (detail d of the requirements' block). The brainstorm's five cases on two windows were
    written first, as four browser tests. Each failed in the three engines for the reason the
    brainstorm saw: B showed the selected ticket and not its own; a reload lost it; Load went into the
    shared ticket; A's first click came up in B at once. The three new backend tests failed with no
    ticket coming back and no map stored.
  - **Tests changed** (each named; all others pass as they were):
    - *By the brief's step 8, "Changed".* In `windows.spec.ts`: "an unlinked window still shows a ticket
      of its own symbol that is selected elsewhere" turned round, as "an unlinked window keeps its
      ticket while another ticket of its symbol is selected elsewhere"; and "an address with a ticket
      in an unlinked window opens it there and writes no selection" now keeps the id in the address. In
      `ticket.spec.ts`: "clear empties the working ticket, and no older ticket of the symbol takes its
      place" turned round, as "clear starts a new empty ticket and selects it; the old one keeps its
      legs in the list, and comes back from it". The name "Tickets" for "Load" and the dialog "Tickets
      of SPX" (e) went into `ticket.spec.ts`, "a ticket whose legs all do not count is an empty ticket
      with its rows, and is saved and loaded with them", and "save keeps the ticket, load puts it back,
      and a saved ticket can be deleted",
      and into `a11y.spec.ts`, the workbench's ticket in both themes. "A symbol gets one ticket from
      two windows, also where one of them is unlinked" stays as it was (h). The first of the two Load
      tests also waits now for the selection that Clear makes. In the first full run it read the
      selection before it had moved, since Clear now makes a ticket and then selects it.
    - *Named to the owner with the plan, and approved with it.* In `tests/api/test_ticket.py`,
      `test_every_way_to_select_a_ticket_works_whatever_the_broker_says`: one line, the symbol
      followed keeps its ticket (P2). In `ticket.spec.ts`, the two variants "the selection names the
      ticket of another symbol" (and ", the page is hidden") of "a ticket deleted in another window
      gives its place to the symbol's next one, and that is said": the page is unlinked there, so it
      shows none (8). In `working.test.ts`, "is the one that the address named, also when the symbol
      has a newer one": its last three lines (decision 1).
    - *Mended on the owner's word during the close.* In `windows.spec.ts`, "a click on a ticket in one
      window brings its symbol and its ticket to every window that follows". The first click takes an
      ask in the middle of the view, and the window that followed clicks the strike that this click
      made; until then each clicked its first ask in view. The test is older than this part and failed
      in two full runs, once in Chromium and once in Firefox, at load averages of 3 to 4.4. A window
      that had just moved to SPY was centred a row away, so its first ask in view was another contract
      (the 578 call against the 577). A first mend clicked the 577 there and failed once more in a full
      run: that row was not among the window's rows. Alone, the test passed every time (10, 15 and 15
      runs).
    - *New:* 3 backend tests, 2 of the rules, 20 of `Working`, 2 of `legsShort`, 1 test of the first
      row, and 8 browser tests in `windows.spec.ts`: the four seen cases and the four of the brief's
      step 8 (two windows, the menu, the symbol chosen again, three windows with one hidden). The
      suite's `Api` has a `save`.
  - **The runs of the close** (2026-12-21, on the final tree, one after the other, each with the load
    average). `make check` twice: 2,485 backend tests and 668 of the frontend each time, at 2.74 to 2.69
    and 2.69 to 1.10. `make properties` once: 46 passed, at 1.12 to 1.18; the backend has not changed
    since. `make e2e` in full: 617 passed and 1 skipped by its own rule, none run again, at 3.79 to 2.74,
    after the owner's `convert_nbbo` job had ended. Before that came four full runs with one failure
    each, every one read in its log, its trace or its snapshot before anything ran again. The first was
    the Load test's read of the selection after Clear. The other three were the older test mended above,
    the third of them after its first mend. The machine was at load averages of 3 to 4.8 then, and a
    `pytest` of `bt_dataset` ran beside the last of them.
  - **SUB-05 of two tickets side by side, measured** (P1; on the fake broker, in Chromium, one run, at
    load averages of 2.12 and then 1.60; `docs/measurements.md`). One window with the SPX chain and a
    condor of 31 Dec held 203 pairs. A second window, unlinked, with a second ticket of 31 Dec on strikes
    outside the chain's rows, added 4. On a ticket of 24 Dec it added 98 instead, about that
    expiration's smile. When it was closed the count went back to 203. The brainstorm had estimated,
    for SPY, a handful and 84 to 88. Against 10,000 it is small, as estimated.
  - **The looks.** By the session on 2026-12-21, after the runs, on the final app: Chromium, Firefox and
    WebKit at 1440 by 900, 1024 by 600 and 800 by 560, light and dark. Three pictures each: the
    workbench with a condor, the menu of tickets with a bin asking, and an unlinked window on the
    ticket of its address. That is 54 pictures, joined three engines to an image. Five of the 18 joined
    images were read: the menu at 1440 dark, 800 dark and 1024 light, the workbench at 1024 dark, and
    the unlinked window at 800 light. The others were not read. The first row is one line at 1024 in
    the three engines. The menu stands whole at 800 by 560, where it opens above its button. A
    condor's long name is cut with an ellipsis, "Delete" stands in red in its row, and the unlinked
    window's button is tinted. The owner's look, the same day on the look backend: "Everything in the look works good."
  - **Found, written down and not built.**
    - *The OpenAPI text of `PUT /selection`* does not say that a symbol without a ticket brings the
      ticket selected last for it. Saying so changes the generated schema, so it waits for a session
      with `make gen`.
    - *A hidden page sends a new subscription, and the backend refuses it at once* once the page has
      been hidden for its time (`s3t.api.channel`, decision 7 of 2026-12-02). A linked window that
      follows a new ticket of its own symbol while it is hidden therefore sends one `subscribe`, which
      is refused as hidden and asked again when the page is shown; it asks the broker for nothing.
      The three-window test asserts that. It is older than this part and is not a fault.
  - **For part 4, the box's pop-up.** `following.choose(symbol)` does in a linked window what it did:
    `PUT /selection` with the symbol, and the window moves when the topic tells it. The backend now
    names the ticket selected last for that symbol where it is still there, so a linked window shows
    that ticket, or the symbol's newest where there is none. In an unlinked window it asks the topic
    `chain` whether the broker knows the symbol, then moves the window itself. The window's new
    ticket store shows the symbol's newest and holds it, with its id in the address (a). One choice is
    asked at a time, and the last one wins. `asking` and `refusal` are for the box. Part 4's tests
    assert the symbol after a choice, not the ticket. `SymbolBox.svelte` changed only in the link
    button's titles.
  - **Not verified:** nothing live and no real quotes. The pairs are those of the fake broker's market.
    The time a second ticket takes on the event loop (PRF-05) was not measured, nor PRF-02
    or PRF-08 again, though the first row changed by one line. Two monitors and a window in the
    background of a real browser were not tried: the hidden window is the suite's emulation. 13 of the
    18 joined images of the look were not read.

- From WP-1.8, part 4 (2026-12-21 and 22): the box's pop-up. Built in the page, in one session, on Opus 5.5,
  with a checkpoint after the matches (the owner's `/context`: 31 %). **No change of the backend, the wire
  or the generated trees; no `make gen`; no live call.** The decisions are in the requirements, section 3,
  "WP-1.8, part 4": the plan's eight proposals, approved by the owner every one as proposed, and what the
  owner's look changed and added on 2026-12-22.
  - **What was built.** The matches while typing (`lib/search.ts`, `SymbolPopup.svelte`); the box as their
    combobox, with a watchlist's button left of it (`SymbolBox.svelte`, `Icon.svelte`); the chosen list
    with its rows (`ListRows.svelte`, `stores/watchlists.svelte.ts`, `lib/listrows.ts`); the broker's rank
    in the top line (`Workbench.svelte`); `symbolSearch` in `lib/api.ts`. A choice goes through
    `following.choose(symbol)` alone; `Following`, `Working` and the ticket's store are unchanged.
  - **Tests.** `src/lib/search.test.ts` (15: the requests counted on fake timers, the last text wins, an
    older answer dropped, also one on its way) and `src/lib/listrows.test.ts` (9). `e2e/search.spec.ts`,
    18 tests: the two the brief named came first and were seen failing in the three engines (12 runs of
    12, for the missing pop-up); then the keys, the requests counted in the page with its own clock, an
    older answer not shown, a hidden window, the watchlist's button, the list's rows, the kept choice, the
    pairs from the health route, the rank by position at 1024 by 600 and 800 by 560, the pop-up's place
    at the three sizes. `e2e/a11y.spec.ts`: the pop-up with matches, with a list and with none, in both
    themes. The tests assert the symbol after a choice, not the ticket.
  - **Measured by the tests, on the fake broker, in the three engines:**
    - *The requests:* "spx" typed at 40 ms a key asked `s`, `sp` and `spx` without the broker, then the
      broker once, for `spx`, at least 399 ms after the last of them (the page's clock).
    - *The pairs (SUB-05):* "Core" shown wants 9 (SPY, SPX and AAPL, three each; none for its future and
      its option); none at once after Esc, and none after the page is hidden; no list asks for none.
    - *The top line:* with SPX ("IVR 24") and with AAPL ("IVR 114") the bar's height, the rank's box and
      the middles of the watchlist's button's neighbours (the link button, the menu of the screens, the
      time, the account) are the same at 1024 by 600 and at 800 by 560, and the line is one row at both.
      The figure does not overflow its 44 px.
  - **Older tests changed:** one. `shell.spec`, "the menu of the screens, by the mouse and by the keys":
    its Shift+Tab began at the box, and now begins at the watchlist's button, which stands between the
    menu and the box. Before that, the pop-up's list was named "Symbols opened last", which
    `getByLabel('Symbol')` (not exact) of `a11y.spec` and `shell.spec` found beside the box: 9 failures
    in one run, mended by the name ("Opened last"), not in the tests. The test of part 3b's close ("a
    click on a ticket in one window brings its symbol and its ticket…") passed in every run.
  - **Found while building:**
    - *A long own list crowds out the broker's matches.* With the fake's "Long list" copied, all 20 of
      the broker's matches of "sp" are own symbols already; the broker's group is empty and says "No other
      match at the broker". The own part has 20 at most (`MOST_OWN`). Written down, not changed: it is the
      rule of decision 1 of the scope.
    - *The top line had about 30 px to spare at 800 by 560* (seen in the look): the watchlist's button
      took its room from the box (138 px to 108 px), as the link button did in part 3.
    - *The plan computed two rows for the top line at 800 by 560;* it is one, seen and now tested.
    - *Playwright does not click a row marked `aria-disabled`, and `pressSequentially` types in front of
      the box's symbol:* the tests click such a row with `force` and select the box's text first.
    - *At 1440 wide the open pop-up covers the ticket's name:* a click there lands in the pop-up.
  - **Found in the backend, not built:** nothing. The search, the topics and the metrics answered as part
    2's block says.
  - **For part 5, the screen "Watchlists".**
    - *The rows are `ListRows.svelte`:* `list` (the id), `id` (of its listbox), `onchoose(symbol)` (a
      click on a quoted row), `active` (the row the keys made active, or null), `bind:choices` (the
      choosable rows, `{symbol, id}`, for `aria-activedescendant`). It holds the list's `ListQuotes`
      while it is mounted and knows no `Following`; it reads the market's day from the status store for
      the days to an earnings date. Its header row is `aria-hidden`; a row has `data-symbol`,
      `data-state` (`live`, `stale`, `none`, `unquoted`) and cells by `data-col` (`last`, `change`,
      `bid`, `ask`, `rank`, `earnings`, `said`). It is 532 px wide and has no edit: the screen adds its
      own controls beside it.
    - *The stores:* `Watchlists` (the topic `watchlists`) and `ListQuotes(id)` in
      `stores/watchlists.svelte.ts`; the reader and the words of a row (`changeWords`, `earningsWords`,
      `rankWords`, `unquotedWords`) in `lib/listrows.ts`; `Choice` in `lib/search.ts`.
    - *The chosen list* of the pop-up is `localStorage` `s3t.workbench.watchlist`. A list made or deleted
      on the screen reaches the pop-up by the topic `watchlists`; a chosen one that is deleted falls to
      the first.
    - *A click on a row there* is `symbolChoose` of `lib/api.ts` with its 404 and 503 (section 8, "From
      WP-1.8, part 3", "For part 5").
    - *The tests' `Api`* (`e2e/app.ts`) has `copyList(name)`, `lists()`, `clearLists()` and
      `quotePairs()` (the `quotes:` consumers of the health route). `e2e/search.spec.ts` deletes every
      own list after each test; a spec of part 5 should do the same.
    - *Until part 5 no list can be made on the page:* the owner's look made them from the page's console.
  - **For the coordinating session to place: the owner's wishes at the look, 2026-12-22,** "ok to record
    it and defer to later sessions"; neither decided, neither built:
    - *The top line with the quote of the symbol:* Last, Chg %, Bid, Ask and IVR; Last and IVR larger
      with their labels beside, Chg %, Bid and Ask smaller with their labels above, to save room. The line
      has about 30 px to spare at 800 by 560 now (part 4), so this needs room from elsewhere or a second
      row below laptop size. The chain's head carries the last price and its source, not the bid, the ask
      or the previous close (`ChainHead` in `chain.proto`, read): the wire or a `quotes` subscription of
      the symbol would have to bring them.
    - *A watchlist screen with columns to add, and sorting and filtering by them:* "things which likely
      are not suitable for pop-up window". Part 5's screen "Watchlists" is the place it could grow from;
      its brief has the edits alone.
  - **The close.** Before the look's changes: `make check` twice (2,485 backend tests and 692 of the frontend
    each time; load average 2.08 to 2.68, and 9.19 to 5.38), `make properties` once (46 passed; 12.59 to
    9.19), `make e2e` in full (677 passed, 1 skipped by its own rule, none run again, 20.0 minutes; 2.68 to
    12.59, a job of the owner's beside it). After the look's three changes: `make check` twice (the same
    counts; 2.34 to 2.53, and 2.87 to 2.06) and `make e2e` in full again (677 passed, 1 skipped by its own
    rule, none run again, 19.2 minutes; 2.53 to 2.87). `make properties` was not run again: nothing of the
    backend changed in the part.
  - **Looked at.** By the session, in the three engines at 1440 by 900, 1024 by 600 and 800 by 560, light
    and dark: three rounds of 24 joined images (the matches, the list, "Odd lots", the top line with AAPL),
    9 of the 72 read. The first round brought wider bid and ask columns and a title on a cut symbol; the
    third the earnings column at 116 px. By the owner on 2026-12-22, on the look backend: "Everything else
    works and looks very good", with three changes asked (the watchlist's button, the label "Watchlist:",
    the earnings date whole with its days), built and tested the same night, and two wishes for later.
  - **Not verified:** nothing live and no real quotes; the fake's search and lists alone. How the pause of
    400 ms feels to type with. A real mouse on the list's choice outside Playwright (its click held the
    pop-up open in the three engines). **The owner has not seen the three changes of the look;** the
    session saw them in its third round. The days to an earnings date are counted from the data's day,
    which on the fake is 2026-11-20, not from the browser's clock.

- From WP-1.8, part 5 (2026-12-23): the screen "Watchlists". Built in the page, in one session, on Opus 5.6,
  with a checkpoint after new, rename, delete, add and remove (the owner's `/context`: 41 %). **It closes
  WP-1.8. No change of the backend, the wire or the generated trees; no `make gen`; no live call.** The
  decisions are in the requirements, section 3, "WP-1.8, part 5": the plan's twelve proposals, approved by the
  owner every one as proposed, the double click asked at the look, and the details as built.
  - **What was built.** The screen (`screens/Watchlists.svelte`), its panels (`components/watchlists/`:
    `ListsPanel`, `ListPanel`, `AddEntry`, `CopyLists`, `Refusal`), the edits with their one queue and their
    words (`lib/lists.ts`), another order (`lib/reorder.ts`, `lib/drag.svelte.ts`), the matches as a component
    of their own (`SymbolMatches.svelte`), four properties of `ListRows`, seven calls in `lib/api.ts`.
  - **Tests.** `lib/lists.test.ts` (12), `lib/reorder.test.ts` (4) and two of `lib/api.test.ts`.
    `e2e/watchlists.spec.ts`, 25 tests. The four cases of the brief came first and were seen failing in the
    three engines (15 runs of 15, for the missing screen): two windows that edit one list at the same moment,
    a list deleted elsewhere, a name that is taken, the 101st entry with the 51st list. One window's request
    is held in them until the other's is answered. Then: each edit in a second window and in the pop-up of a
    workbench in a third; the requests as they are sent; the stored mark "collect open interest"; the pairs
    from the health route; the drag and the keys; the copy; the broker away; the three sizes by position.
    `e2e/a11y.spec.ts`: the screen in its states, in both themes. Every test deletes the own lists after it.
  - **Older tests changed:** one expectation of `shell.spec`, "the menu of the screens, by the mouse and by
    the keys": there is one screen more. `search.spec.ts` passes unchanged. The older test of
    `windows.spec.ts` that part 3b mended ("a click on a ticket in one window brings its symbol and its
    ticket…") passed in the three engines at the close.
  - **Found while building, and mended:**
    - *A fault of part 4, in the pop-up too:* `ListRows` asked for its list anew at every message of the topic
      `watchlists`, also with the same id. Svelte runs an effect again when the object behind a property is a
      new one. The rows were gone for some milliseconds after each edit of any list, and a key pressed then
      was lost, in up to 6 of 12 tries of three quick presses (`docs/measurements.md`); 0 of 36 since.
      Nothing showed it while no list could be edited on the page. The id is read as a value now, and a test
      counts the subscriptions. The other places of the page that open a subscription in an effect read a
      value of their own (read in the code): `ListRows` was the only one of this shape.
    - *In WebKit a list could not have been deleted by the mouse:* a press takes the focus from a button, so
      the question was withdrawn before the second click.
    - *Muted text on the tint of an active row* had 4.26:1 in the dark theme (axe). The pop-up never makes a
      muted row active.
  - **Found and not built:**
    - *A delete, and a copy that replaces, name no revision* (`DELETE /watchlists/{id}`, `POST
      /watchlists/copy` with `replace`). An edit that another window makes at that moment is lost with them,
      and nobody is told. The page's two questions state the number of entries and are taken back when the
      list changes, so only the moment of the click itself is left. The backend's; not proposed for R1.
    - *A sentence of part 4 says the same twice,* in the box's pop-up and here: "The broker's matches are
      missing: the broker could not be asked: its matches are missing." One line of the page.
    - *An edit that waits when the screen is left is still made,* and a refusal of it is then said nowhere.
    - *No link leads from the pop-up to this screen:* the menu does.
  - **For the coordinating session to place: the owner's wishes at the look, 2026-12-23.** Asked to be judged
    by their size, and all but the double click left out of this session. They are one design, not five
    small changes: columns, their choice, their order, sorting and filtering all rest on the same description
    of a column. *Proposed: one session of the page for the table with the figures that are there, after one
    small session of the backend for the figures of the metrics.*
    - *The columns, and where each figure is.* The counts are of the 173 stored metrics documents of `tt`, of
      9 symbols, read on 2026-12-23; no values were kept.

      | Column | Where it is | Needs |
      |---|---|---|
      | Volume | on the wire and in the page's row already (`QuoteRows.day_volume`) | the page alone |
      | Beta | `beta` of `/market-metrics`, filled in 173 of 173 | backend and wire; no request more |
      | Dividend yield | `dividend-yield` there, filled in 151 | the same; its unit is to be checked |
      | Correlation to SPY | `corr-spy-3month` there, filled in 173: the broker's, of 3 months | the same, named as the broker's; an own one needs a price history and a session of its own |
      | Liquidity, as stars | `liquidity-rating` there, filled in 173, with 0, 3 and 4 among them | the same; what 0 means is to be checked |
      | Sector | `sector` there, filled in 23 | the same; empty for funds and indexes, most likely |
      | Name | the instrument's `description`, which is read for every quoted entry and kept in `symbol_seen` | backend and wire; no request more |
      | Part of index (S&P 500, Russell 2000, Nasdaq-100) | no source is known | a source of the members and its upkeep: a data package |

      The metrics are read already for the rank and the earnings date, one request for 50 symbols, so five of
      the eight cost no request and no pair.
    - *To put to the owner first.* **Sorting on a live figure:** rows that sort again while they stream move
      under the pointer, and a wrong click moves every window that follows. Sorted at the click on the title
      and held until the next is one answer. **A sort and the list's own order:** the drag and Alt with an
      arrow would rest while a sort is on. **Where the choice is kept:** in the browser, as the widths are,
      or with the list. **Columns without data as placeholders:** an empty column says why (GEN-04), or waits
      for its figure (proposed).
    - *What the page has for it:* the edits name symbols and not rows, so they hold on a sorted or filtered
      view. The seven cells of `ListRows` become a list of column descriptions, which the pop-up keeps as it
      is. The right panel has about 550 px to spare at 1440 wide and 160 px at 1024 (read off the
      pictures).
  - **What is left for WP-1.9, on the live broker:** the copy of the owner's real lists, with their futures
    and a list of more than 100 entries; how long the first showing of a copied list takes (one instrument a
    symbol, two a second: about 50 s for 100, computed); a double click on a symbol that was not opened
    before, which waits for the broker; two windows on two machines that edit one list; the drag with a real
    mouse and a trackpad, in Safari too.
  - **The close.** On the final tree of the code, one run after the other: `make properties` once (46
    passed; load average 3.39 to 2.49), `make check` twice (2,485 backend tests and 710 of the frontend each
    time; 2.49 to 2.54, and 2.25 to 1.71), `make e2e` in full between them (758 passed, 1 skipped by its own
    rule, none run again, 21.8 minutes; 2.54 to 2.25). Before the look, at a load of about 11 with a job of
    the owner's beside it, two older tests of `a11y.spec.ts` ran into their 30 s in Firefox (their traces show
    steps of 3 to 5 s and no violation); both passed in the close's run.
  - **Looked at.** By the session, in the three engines at 1440 by 900, 1024 by 600 and 800 by 560, light and
    dark: about 190 pictures taken in three rounds, 24 of them read. The first round brought the lists' own
    scroll and the matches above the box at the small size; the second the titles of the columns in view; the
    third the focus on the active row. **1440 by 900 was read in the first round alone.** By the owner on
    2026-12-23, on the look backend: "Everything else looks very good", with the double click asked, built and
    tested after it. The look took in the three changes of part 4 that the owner had not seen.
  - **Not verified:** nothing live and no real quotes; the fake's lists and search alone. The owner has not
    seen the double click as built. A real mouse outside Playwright: a double click in its own timing, and a
    drag. Two machines.

- From the review of 2026-12-23 (the fourth; the code since the review of 2026-12-14, `df01812` to `354cb22`:
  WP-1.7R with its five parts, the small backend session, WP-1.8 with its seven parts; asked for by the owner
  before the acceptance of R1). Read by six reviewers (A the broker's side and the registry; B the lists, the
  search, the selection and the wire; C WP-1.7R's fixes in the backend; D the payoff and the ticket's panel on
  the page; E the windows and the working ticket; F the search, the pop-up and the screen "Watchlists"), each
  told what was known, the property tests run and the main findings confirmed by the reviewing session, on
  Fable 5.2. Nothing was changed in the code. **All of it was written as a proposal, the package of fixes
  (WP-1.8R, at the end of this block) too; seven points were decided by the owner the same day ("Decided",
  below, and where each stands), and the rest is a proposal still. No row was added to sections 2 and 4: the
  coordinating session places the package.** No fault of the architecture was found, and
  no rule of CLAUDE.md is broken. WP-1.7R's fixes hold. The weight is in WP-1.8, as expected: 69 findings by
  the reviewers' count, 12 of a wrong or stale thing shown or an edit lost, 7 of a stall or a leak, 50 smaller.
  - **How to read it.** "Reproduced", "computed" and "read" say how the reviewer found a thing. "Confirmed"
    says that the reviewing session ran the reviewer's script again and saw the same, or read the lines; it
    says which. A finding without it is the reviewer's, not confirmed. Every browser reproduction is of
    Chromium on the fake broker; every backend one is on made-up inputs, the fake broker or the tests' virtual
    clock. No live call was made. The reviewers ran beside each other and beside a job of the owner's (load
    average 17 to 35); the reviewing session's own runs were at 2 to 10. A time is seen once and is no
    measurement: `docs/measurements.md` has no new row. The scripts were in the session's scratch directory
    and are not kept: each finding says enough to write its failing test.
  - **The suites.** The tree was `354cb22` with section 10 alone changed since, so `make check` and `make e2e`
    were not run again: their figures are part 5's (2,485 backend tests and 710 of the frontend; 758 browser
    tests passed and 1 skipped by its own rule), not this session's. **`make properties` three times,
    2026-12-23: 46 passed each time,** in 42.3, 43.7 and 43.5 s; the load average was 1.54 before the first,
    1.87 after it, 1.86 after the second and 2.05 after the third. Not an idle machine to the standard of a
    timing; no failing input, none that named `too_slow`.
  - **The rules of CLAUDE.md, each read for by a reviewer; none is broken.**
    - *Read-only towards the broker* (A): the allow-list has 11 GETs and the token's POST. The three new
      entries (`symbol_search`, `watchlists`, `public_watchlists`) are GETs and name no list.
      `/watchlists/Core`, `POST /watchlists`, `/public-watchlists/x` and an extra query key are refused where
      the path is built. Every path parameter is checked in `Endpoint.path`, so no caller can skip it: `BRK/B`
      goes as `BRK%2FB`, `../watchlists` as one segment. Through the client, 5 calls by 28 texts: nothing but
      the expected GET left. The copy of a broker's list made GET requests only (B).
    - *The account number and the secrets* (A): the lists' parser never reads the user's id; no body is
      logged; a recording holds list names and symbols, as documented, and no id. `tools/broker_check.py`
      prints counts, key names and types (each print read; one edge under "smaller" below).
    - *Tastytrade's names inside `s3t.broker.tastytrade` alone* (A, B, F): no key or kind word of the three
      new documents outside it and the fake, in `backend/src/s3t` and `frontend/src`. One number of the
      broker's stands in neutral code (`MANY = 50`, below).
    - *`Leg.counts` and `counts`* (C, D): no reader on either side tests a quantity or `out` to decide whether
      a leg counts. With a leg at zero and two left out among them, margin, totals, payoff, strategy and name
      were identical (C, computed).
    - *Two models, two sets of inputs* (C, D): no crossing in `analysis/implied.py` and `analysis/ticket.py`;
      the page puts no figure under the other model's name. The rank is named the broker's everywhere (F).
    - *The new routes against `tests/api/test_security.py`* (B): each is in `ROUTES`; the five writing routes
      and `PUT /selection` answered 403 to four wrong origins, 413 to 17 KB and 411 without a length, and
      changed nothing; the reads 401 without a session; no route has a symbol in its path; every body field
      and query is bounded.
  - **The broker's side and the registry** (reviewer A; scripts through the real client and parsers on made-up
    documents and the fake):
    - **One metrics document that the parser refuses costs its whole batch of 50 their figures, at every
      look** (`broker/tastytrade/rest.py`, `market_metrics`, lines 220 to 221: one comprehension over the
      batch; the raising parsers in `broker/tastytrade/metrics.py`, lines 76 to 150; `refdata/metrics.py`,
      `many`, lines 203 to 214). 70 symbols, the document of the 50th with an IV per expiration of a
      settlement type the parser does not know: `failed` true, 20 of 70 with a record, the first 49 never
      found, one request and one warning a look, for ever. The same for an ex-date or a report date with a
      time, `earnings` that is no object, an IV index that is a text. **Confirmed, run again:** the same at
      three looks. Before WP-1.8 a document cost its own symbol alone; the parser was seen on 173 stored
      documents of nine symbols, and a list widens that to whatever a person lists. Proposed, backend: the
      client parses each document by itself, leaves out the one it cannot read and logs it once.
    - **Any 404 is kept for the day, and only a security has a way back** (`market/registry.py`, `_ended`,
      lines 183 to 191; `security`, lines 70 to 77, the one reader with `again`). SPY read, then one 404 for
      its chain: `NotFound` at +0, +1, +6 and +12.9 hours with one request in all, until New York midnight.
      The same for the one contract behind the exercise style and the last trading instant. **Confirmed, run
      again.** Worse than the decision of 2026-12-20 weighed: that was of a symbol the broker does not know;
      this is of a symbol that is open, whose chain then says "unknown" until a restart. Whether the live
      broker ever answers 404 for a known symbol is not measured. Proposed, backend, as a choice of two: a
      kept "not found" ends after a bounded time (the chain's age limit), or a person's choice of the symbol
      drops every kept answer of it. **Decided 2026-12-23 (owner): dropped at a choice;** no bound of time,
      which would cost a list with unknown names its requests every hour.
    - **While the broker is away, "the metrics could not be read" is said at one look in five**
      (`refdata/metrics.py`, `many`, lines 189 to 214). A failed read moves the due time on by the recheck
      time, and the four looks between find "held and not due" and say `failed` false. **Confirmed, run
      again:** 16 looks a minute apart, failed at 0, 5, 10 and 15. The list's problem text is on for a minute
      and off for four over figures that were not renewed; no number is wrong, since the rank has its own
      stamp. `tests/refdata/test_metrics.py`, line 277, asserts the `False` beside its point, which is that
      nothing is asked again before the recheck time. Proposed: `failed` stands until a read of those symbols
      succeeds. **Decided 2026-12-23 (owner): not meant; the text stands until a read succeeds.**
    - **`many` can raise where it should say `failed`** (lines 193 to 194: `pending.done()` and then
      `pending.result()` of a read that failed). A look in the one loop turn between a failed read of a chain
      and the callback that drops it raises the `BrokerError`. **Confirmed, run again:** 1 of 12 turns.
      Nothing in `api/topics.py`, `_read_metrics` (line 480), catches it, so the list's subscription would end
      as failed where it should show its problem text (B, read). Rare live.
    - **On a replay, a read of many decodes every recorded metrics line on the event loop**
      (`broker/replay.py`, lines 394 to 417; the fallback is WP-1.2's, reached now at every look of every
      list). The reviewer's, computed, seen once at a load of 19.8: 23 ms with 400 recorded lines, 428 ms with
      4,000. Not confirmed. Proposed: index the recorded metrics by symbol when the recording is opened. Of
      the study tools, not of the application on the live broker.
    - **Smaller, the reviewer's:** one entry without a symbol, or one list without a name, fails the read of
      all the broker's lists (`broker/tastytrade/symbols.py`, lines 87 to 91, 116 to 125, 138 to 144;
      computed); the parser passes any text as an entry's symbol (500 characters, a line break); the replay
      finds a search by its exact text, so `sp` after `SP` is "away"; the rank is always times 100
      (`"45.67"` gives 4567.0, as designed); `.` and `..` pass `Endpoint.path` and are stopped by httpx and
      the request hook, not by the path; `market_metrics` puts its symbols into the query unchecked (`a,b` is
      two symbols to the broker; a GET of the same path either way); `tools/broker_check.py`, lines 192 to
      206, would print the lists' names if they ever came keyed by name (live they came as items); the API
      tests' `InPlace.run` never yields, so no test of `tests/api` can show anything between asked and
      answered; `MANY = 50` in `refdata/metrics.py` beside `METRICS_BATCH = 50` in the client, held together
      by no test; the log line of `registry.py`, line 189, says "of of" for a contract.
    - **What tests on the fake cannot show** (A): the fake's metrics always answer 200 and leave out what
      they do not know; a live batch with an unknown symbol, a text that is no symbol or a share class among
      others was not measured, and a refused batch would fail 50 rows by the first finding's path. The fake
      matches a symbol with its case; if the broker answers `spy` with SPY's document, the metrics find no
      record under `spy`. The fake's search always answers 200. The fake has no instrument with a slash.
  - **The lists, the search, the selection and the wire** (reviewer B; everything in process on the API
    tests' rig):
    - **A search that the broker module will not send is answered "no match", and the broker was not asked**
      (`broker/tastytrade/rest.py`, `search_symbols`, lines 238 to 246, returns an empty list for a text the
      allow-list would refuse, by design; `analysis/symbols.py`, `Symbols.search`, lines 177 to 190;
      `api/watchlist_routes.py`, lines 159 to 161 and 334 to 352: "an empty list says that the broker knows
      none"). `GET /api/symbols?text=S%26P`, and `AT&T`, `%`, `a?b`, `a#b`, `ÄÖ`: 200, no match, no note, no
      request. **Confirmed, run again** for `S&P`, `AT&T`, `..` and `.`. The broker finds by name, and names
      hold `&` (the fake's own "S&P GLOBAL INC"). Nothing reaches a path: that part holds. Whether the live
      search takes `&` is not measured. Proposed, backend: "not asked" is told apart from "no match" and the
      box says so; what may be sent is widened only after the live check.
    - **The first two selections after a start, made at the same moment, lose one symbol's "selected last"**
      (`analysis/tickets.py`, `_kept`, lines 808 to 817, with `_set_selection`, lines 833 to 843: `_kept`
      awaits the store while the map is not loaded, and the second caller puts its dictionary in place of the
      one the first has changed). A state file with a ticket of SPY and one of AAPL, the backend started, the
      two `PUT /api/selection` together: both 200, the map holds AAPL alone, and SPY chosen again brings no
      ticket. **Confirmed, run again: 3 of 3 starts.** Narrow: once the map is loaded it cannot happen. It
      is what two restored windows do at a start. Proposed, backend: load the map when the service starts.
    - **The metrics of a list are asked once for each reader, and all at once in front of every other read**
      (`refdata/metrics.py`, `many`, lines 189 to 200: it marks nothing as under way for the symbols it asks;
      `api/topics.py`, `_read_metrics`, lines 475 to 495, one call a subscription). One list of SPY, AAPL and
      T, the limiter's burst used up, three windows that subscribe at the same moment: three requests of the
      same three symbols where one would do. **Confirmed, run again;** the lines read. The suite cannot see
      it: without a wait at the limiter the fake answers inside one step of the clock. The large case is the
      reviewer's, not run again: 50 lists of 100 shown by three windows made 374 metrics requests in 400 s of
      the virtual clock where 100 cover the 5,000 symbols, and a chain asked a second after the lists was
      answered 83 s later (72 s with one window and 49 lists). One list of 100 is not touched by it: 2
      requests, as the plan has it. The health figure `reads_again` counts the doubles (110 with nothing due;
      A). Proposed, backend: `many` holds a read under way for each symbol it asks, as a chain's read is
      held, and the batches of a view go one at a time, as its instruments do.
    - **Smaller, the reviewer's:** an entry's symbol is not asked what a name is asked: a line break, a NUL,
      `SPY,AAPL`, `..` and `spy` beside `SPY` are stored (`analysis/watchlists.py`, `checked`, lines 150 to
      158), and with the kind `equity` such a text goes into the metrics' query; "Café" in the two Unicode
      forms gives two lists that read alike; one entry of a broker's list that `checked` refuses (33
      characters, a blank at an end) refuses the whole copy and does not say which (**decided 2026-12-23,
      owner: the copy leaves such an entry out and names it**); of two broker lists of
      one name the second can never be copied; the header of `analysis/watchlists.py` says no log line holds
      a symbol of a list, and `market/registry.py`, line 189, logs one that the broker does not know; a row
      before its first read, a row the broker has no metrics of and a row without a stated rank read alike
      on the wire (NaN, no problem text: GEN-04), for over two minutes in the large case; `GET /symbols`
      reads every entry of every list at each call (19 ms with 5,000 entries, seen once); nothing of the
      search is given up or kept, so 40 texts at once had their last answer after 18.5 s of the clock;
      `revision: "1"` and `replace: "yes"` are taken, and a copy that replaces answers 201.
  - **WP-1.7R's fixes in the backend** (reviewer C; scripts through the application's own functions, and two
    scratch tests on the suite's rig). **Every fix holds at its finding's own case and beside it;** no
    finding of a wrong number, a stall or a rule.
    - *The margin's pairing* against two solvers of the reviewer's own (an assignment of one row a contract
      over 31,991 drawn positions; a transport problem over 3,000 books of up to 16 series and quantities to
      1,000): never dearer, always feasible. A condor at 1, 100 and 1,000 units in 1.3 to 1.7 ms an
      evaluation, 300 condors with a held leg of 1,000 in 1.3 ms, a put credit spread of 1,000 in 1.0 ms
      (seen once, load 17.6), where the review of 2026-12-14 had 6.45 s and 127 s. The requirement scales
      exactly. It still runs on the loop, bounded by the legs and the quantities and no longer by time.
    - *POP and a flat piece on zero:* ten butterflies at a price of 0 have the same POP at 1, 10, 100 and
      1,000 units; 2,700 drawn cases within 1e-8 points. *The timer's turn:* every gap between fits 30.0 to
      30.25 s with looks woken at eleven instants. *A batch at a return, with a second drop while it waits:*
      collected once, none unanswered. *The grid's strikes, `floored`, the bounds:* as part 2 wrote them.
    - **A stream that drops again and again holds a sweep "being collected" without a bound**
      (`analysis/interest.py`, `_sweep`, lines 436 to 448: each loss of a batch that was sent sets `begun`
      anew, so `TURN_S` counts from the last loss). **Confirmed, the scratch test run again:** six sessions
      in a row that answer nothing, each lost a few seconds after the batch was sent; the expiration said
      "sweeping" at 107.6 s, where 90 s is the bound, and ended right at 139.1 s (one sweep, 338 asked, none
      unanswered). The end is right, and it is detail 3 of the small session as decided; new is that the 90 s
      are then no bound. Proposed, small: count from the first loss, or say so in the header.
    - **Smaller, the reviewer's, computed:** where two pairings of a right cost the same, the requirement is
      not always the least of them (31 of 19,996 drawn positions, by up to $60,000 on a made-up book of an
      index at 6,000; known in kind, the count is new; nothing proposed but that the owner knows it when the
      estimate is compared with the broker's figure); `floored` of two expirations of one date comes in the
      order of the legs (`analysis/ticket.py`, `_floored`, line 1485); at `[ticket] most_legs = 64`, the top
      the configuration takes, one requirement took 31 ms (4 ms at the default of 16).
  - **The payoff and the ticket's panel on the page** (reviewer D; Chromium, and unit tests on a copy of the
    store's rig). **Every fix of 2026-12-14 that was checked holds at its own case.**
    - **The chain's quantity mark is cut: −1000 reads "−100"** (`components/chain/StrikeRow.svelte`,
      `.quantity` and `.mark`, lines 410 to 425, in a column of 34 px: `lib/chain/cells.ts`, `QUANTITY`, line
      103). The mark is 30 px wide and "−1000" needs 44, new and held alike, so −1000 and −100 show the
      same text; "−999" and "−250" lose half a digit. The title, the accessible name and the ticket's rows are
      right. **Confirmed, read:** the reviewer's picture and its measured widths, and the lines. Older than
      the range (WP-1.5); no test has a quantity above a few units. The payoff's strike marks do the same
      with 16 legs of 1,000 ("5500 +10" for "5500 +1000P"; the reviewer's): the known "strikes close
      together", worse than written, since the cut text reads as another quantity. Proposed, page: fit the
      mark's type to its characters, as the ticket's prices are fitted, or widen the column.
    - **The probability at the pointer stays, as current, after the option legs of a ticket with stock have
      settled** (`lib/payoff/asking.ts`, `wanted`, lines 133 to 143, against `questions`, line 200;
      `stores/payoff.svelte.ts`, `stateOf`, lines 375 to 390, and `below`, lines 301 to 303). `below` is
      wanted while the record has an option leg that counts, and asked only while the evaluation has a
      horizon. Without a horizon there is no question of that kind, so the state says "current" and the last
      answer stays on the screen, not muted. Computed by the reviewer on the store's rig (a covered call, 12
      evaluations without a horizon: asked 0 times, the answer still given). **Confirmed, read: the page's
      lines.** The backend's half is the reviewer's reading (no horizon when every option leg has settled).
      Not reproduced in a browser: the fake settles nothing. Proposed, page: `wanted` asks for the horizon
      too.
    - **Smaller, the reviewer's:** `e2e/race.ts` on the JSON wire: `e2e/app.ts`, line 149, reads binary
      frames alone, so after one outside edit every later refusal of that ticket's questions is left out to
      the end of a test (no test of today does both); a refusal of 503 on a market whose data time stands is
      not asked again until a control is moved (`asking.ts`, `dueAt`, line 231); the estimate's retry has no
      bound of its own (61 grids in 60 s while a grid says `estimated` and the ticket does not); a shift per
      expiration outlives its expiration (a second grid equal to the plain one at every refresh, the legend
      says "per expiration too"); after a switch of the model the date's row can say the other model's
      reason until the new answer; `rowIndices` gives 26 rows of 25 with 24 strikes in range; `pricesOf`
      raises a low end below one step.
    - *Seen sound and left unverified by part 3a:* after a restart of the backend the grid is asked again
      (5.7 s after the socket opened, seen once at a load of 34).
  - **The windows and the working ticket** (reviewer E; Chromium, up to three pages of one context, requests
    and the topic's frames held where an order was wanted). No loop of choices between windows, no request
    that repeats without end, and no leaked subscription, listener or timer was found.
    - **An unlinked window whose address ticket cannot be read takes another ticket, and its clicks land
      there** (`stores/following.svelte.ts`, `openTicket`, the branch at lines 153 to 157, which sets `given`
      and no `found`, and `hold`, lines 181 to 189). SPX has Tb, the window's own, and Ta, made later. A page
      opened at `symbol=SPX&link=off&ticket=<Tb>` whose first `GET /api/tickets/<Tb>` is answered 503, or not
      at all: the window shows Ta, the address is rewritten to `ticket=<Ta>`, the word is "The ticket of this
      address was not opened: …", a click on the 6100 call makes Ta revision 2 with three legs, and a reload
      stays on Ta. The comment at line 154 says "The id stays in the address: a reload tries again".
      **Confirmed, run again:** the same, for a 503 and for no answer. Proposed, page: the id is handed to
      the ticket's store all the same, and `hold` does not replace an id that was never opened.
    - **The word of a change that was not made is taken away by the next edit of the queue**
      (`lib/ticket/working.ts`, `take`, lines 1018 to 1023, `hush = true`, called from `step`; the words are
      set by `enqueue` and `unmade`, lines 796 to 808). Three forms, the reviewer's, reproduced: a refusal of
      the first of two clicks (the word stood 11 ms); the place taken by a selection elsewhere with one edit
      in flight and one waiting, then a click (29 ms, and the waiting click went onto neither ticket); a
      click before the answer of Clear, which decision 7 does not make, then a click that is made. In each a
      leg is missing and nothing remains to say so. **Confirmed, read:** `take` empties `said` for every
      answer. The times are not confirmed. Proposed, page: an answer hushes only a word that stood before its
      own job was asked.
    - **An edit that waited when the workbench is left is dropped, and nothing says so**
      (`screens/Workbench.svelte`, lines 184 to 186, with `following.leftUndone`, lines 192 to 194: the
      `Following` that is told is closed with the screen). Two clicks, the first `PUT` held, to the Status
      screen and back: the ticket has the first leg alone and no word. Where the symbol changes instead, the
      word comes. **Confirmed, run again.** The workbench's twin of the waiting edit of the screen
      "Watchlists" (decision 4). Proposed, page: the word outlives the screen.
    - **One slot for two waits: a window stays blank** (`following.svelte.ts`, `hears`, lines 336 to 341,
      `this.heard = resolve`; `openTicket`, lines 126 to 127). A linked window opened at `ticket=<Tb>` while
      the topic `selection` tells nothing, then a choice at the box: the first wait is lost, `opening` stays,
      and the same address typed again shows no symbol and no chain until a choice elsewhere. Reproduced by
      the reviewer with the topic's frames held. **Confirmed, read:** the one slot. And **the wait for the
      topic after a choice has no limit** (`share`, line 251): for 24 s the box showed the symbol as busy
      while the selection had moved. Both need a topic that is open and silent; a new connection tells
      again. Proposed, page: a set of waiters, and where the route answered and the topic is silent, move by
      the answer after a short time.
    - **Smaller, the reviewer's:** a window linked while its unlinked choice is still asked about moves to
      that symbol afterwards as a linked window, with no `PUT`, while the selection and the other windows
      stay (`check`, line 292, tests neither `linked` nor `wanted`; reproduced with a request throttled 4
      s); a second unlinked choice does not end the first's check (read; up to 20 s, and the window passes
      through the first symbol); after the shared ticket is deleted in a linked window, the linked windows
      take an unlinked window's own ticket, the one changed last, and the next click edits and selects it
      (detail (d) as built; the consequence was written nowhere; **decided 2026-12-23, owner: as built, and
      written into the requirements**);
      "The ticket shown here was deleted elsewhere" stays above the ticket that a later selection brings;
      `wordToSay` drops `undone` where a `word` is there too (read); a click during the look after `discard`
      lands on the next ticket (read; one request wide); a hidden unlinked window's choice by a key stays
      busy until shown or 20 s; `symbol=spy` stays in lower case in the address and `link=OFF` reads as
      linked.
  - **The search, the pop-up and the screen "Watchlists"** (reviewer F; Chromium, and the page's modules
    computed):
    - **A held Delete or Backspace empties a list** (`components/watchlists/ListPanel.svelte`, `key`, lines
      291 to 294, and `remove`, lines 243 to 255). `remove` moves the active row on at once, and `key` does
      not look at `event.repeat` for Delete and Backspace, as it does for Alt with an arrow (line 271). A
      list of 30 entries, a click on a row, Delete held for a second: 28 requests and 2 entries left in the
      reviewer's run. **Confirmed, run again: 30 requests, 0 of 30 left, nothing said.** No way back.
      Proposed, page: a repeated Delete or Backspace does nothing.
    - **After a refusal in the queue the next edits go from a stale base** (`lib/lists.ts`, `Editing.edit`,
      lines 259 to 270: `answers.delete(id)` at every refusal, also at a name that is taken and a 422, where
      the earlier answer is still sure; and an edit that changes nothing on its base counts as made). The
      list SPY, AAPL, T with the topic's messages held 2 s: Alt+Up on T (made, revision 2); a rename to a
      taken name (409); Alt+Down on T: no request, taken as made on the topic's old base; Delete on T: sent
      with revision 1, refused, said "T was not removed: the list was changed in another window at the same
      moment", with one window. **Confirmed, run again:** the three requests, the removal's stale revision
      and the sentence. Not reproduced without the delay: locally the topic tells before the next answer.
      It needs a topic slower than the answers, or a left screen. Proposed, page: the answer is dropped only
      at a conflict and at no answer; after those the queue waits for the topic.
    - **A drag whose row goes during it never ends** (`lib/drag.svelte.ts`, lines 64 to 77: the pointer's
      end is heard on the handle alone, and a handle that has left the document is told nothing). A row
      dragged, another window removes it, the pointer released: the list stays "dragging", a new drag draws
      no line and sends nothing, the frame loop runs on, and the first Esc anywhere is swallowed; that Esc
      mends it. The same for a dragged list deleted elsewhere. Reproduced by the reviewer. **Confirmed,
      read:** the listeners. Proposed, page: the drag ends when its handle is not connected.
    - **Bid and ask from 10,000 are cut, with no title** (`components/ListRows.svelte`, lines 154 to 155;
      columns of 66 px): "712,345…" for 712,345.67; the row's accessible name has the figure. And **a price
      below 0.005 shows as 0.00** (two decimals, as UI-07 asks; the instruments state increments of 0.0001
      below 1). Both the reviewer's, reproduced, not confirmed. **Decided 2026-12-23 (owner): the decimals
      below 1 wait until after R1,** for the watchlist's table.
    - **The waiting edit of decision 4, exactly** (reproduced by the reviewer): five edits asked, the first
      on its way, the screen left, another window adds an entry. The first was made; the second removal, a
      move and a rename were each sent with the old revision and refused, said nowhere; a new list was made
      unseen. Nothing worse than a silent refusal followed, and by reading none can for a list's edits. One
      thing beyond what is written: the lists' order names no revision, and `order`
      (`screens/Watchlists.svelte`, line 163) reads the lists after they were closed, so an order made
      elsewhere in that moment is overwritten (read, not reproduced).
    - **Smaller, the reviewer's:** two broker lists of one name, or a symbol twice in the broker's matches,
      break the list with `each_key_duplicate`, and "Reading the broker's lists…" or "Asking the broker…"
      stays (`CopyLists.svelte`, line 182; `SymbolMatches.svelte`, lines 96 and 102; the backend takes out
      own symbols, not doubles); a half-typed name is asked of another list when its own goes, and only the
      `from` rule stops it; a second name typed while the first is on its way is refused as "named in
      another window"; "removed in another window" for the window's own edit; the pop-up's chosen list is
      not the same in two open windows; the refusal of a new list lies over "Copy from the broker…" (by
      position); "The broker's matches are missing" stays for the same text after the broker is back; a row
      says nothing while its instrument is read (13.6 s for 30 unknown symbols, seen once); with the socket
      away the pop-up without a text is an empty box (read); the page asks what must be refused (the 101st
      entry, the 51st list: the words are right, the limits are not on the wire); Alt with an arrow held 2 s
      made 59 requests, each with a snapshot to every window; an order of the lists holds the one queue up
      to a second (read).
  - **The held mark that a new leg at zero hides: judged a fault, of the display and of no figure, and wider
    than it was written.** The chain's cell has one mark, and a new leg of the contract takes it
    (`StrikeRow.svelte`, lines 243 to 255: the new leg's mark where there is one, else the held one;
    `marksOf`, `lib/ticket/step.ts`, lines 185 to 208, hands both). **Confirmed, the reviewer's script run
    again and the lines read.** A ticket with a held +3 of the 6100 call: the cell says "+3", dashed. With a
    new leg at zero it says "0" in grey; with a new +1 left out "+1" in grey; with a new +1 that counts
    "+1". In all three the held +3 is in the title and the accessible name alone. The totals with the new
    leg at zero are those without it (max loss −$583,465, POP 81.0 % both times), and the ticket's rows show
    both legs. So zero is not the cause: any new leg hides the held mark. Why a fault: a leg that counts for
    nothing takes from the chain the mark of a leg that counts, and with a new leg that counts the cell
    says +1 where the position of the contract is +4. Why small: no figure is wrong and the ticket says
    all. The remedy is of the cell and not of the legs: a held leg is always marked and a new leg's mark
    never replaces it (the held edge kept around the new leg's text is one form). It needs the cell's width,
    as the cut mark above does, and a look by the owner. Proposed into WP-1.8R, part 3b, with the cut mark
    (decision 4 of 2026-12-23); the session on held positions keeps the rest. **Decided 2026-12-23 (owner):
    into part 3b, with the cut mark, the cell changed once.**
  - **Read or run, and found sound** (so that it is not read again): the store of the lists (two edits of
    one revision: 200 and 409; the 101st entry, the 51st list, every wrong order: 422; every SQLite call off
    the loop; 50 lists of 100 made in 0.18 s); the topics of the lists (a slow page gets the newest state
    alone, no queue grows, nothing stays subscribed after a close; no step of the loop above 20 ms with 50
    lists of 100 in one window); the selection's map but for its first read (bounded at 500, survives a
    restart, a deleted ticket leaves it); the registry's kept answer for an unknown symbol (one request for
    five readers, forgotten with the day, a failed read that is not "not found" is not kept); the search on
    the page (the last text wins, Esc aborts the request); the subscriptions of the pop-up and the screen
    (the same count after 20 openings, 10 switches and 5 trips); hidden windows (0 frames and 0 requests
    while hidden; right when shown); 15 forms of the address; back and forward (0 `PUT`); a restart with two
    windows; three windows through edit, delete, New, Copy, link and reload; the payoff store's orders of
    answers that its tests do not try; the half cent on 285,715 mids; a ticket of 16 legs of 1,000 on the
    page (no long task, grids in 21 to 45 ms, seen once).
  - **Not verified.** Nothing live. Firefox and WebKit: every reproduction is Chromium's. The smaller
    findings and the times are the reviewers'. Not run again by the reviewing session: the large case of the
    lists (374 requests, 83 s), the replay's decode, the settled option in a unit test, the three forms of
    the hushed word, the blank window, the drag, the cut prices. Not looked at by anyone: the page's
    accessibility beyond what was touched, `broker/fake/market.py` beyond the search, the lists and the
    rank, the migration on a real older state file, the browser specs in full. Seen once and not explained:
    a chain row that was not in the page for 30 s after the workbench opened (D, load 27.8); one click that
    failed for 30 s on a detached element while an edit was held (E); `ResizeObserver` objects that rose by
    one per build of the workbench while the heap levelled (E).
  - **Proposed: WP-1.8R, the fixes, in parts; each fix begins with a test that fails for the reason found.**
    The four things of decision 4 are in it. **Decided 2026-12-23 (owner): a package in three sessions,**
    the wire as the last step of the backend's session; the fixes named in each part are proposals but for
    the six points decided with it (requirements, section 3, "The review of 2026-12-23"). The coordinating
    session places it.
    - **Part 1, the backend** (no `.proto`, no page; M; Fable 5.2, since it is concurrency and the broker's
      rate). `Metrics.many`: a read under way for each symbol asked, the batches of a view one at a time, no
      raise, `failed` until a read succeeds (decided), `reads_again` right. The client parses each metrics
      document by itself; an entry without a symbol and a list without a name are left out and counted. A
      person's choice of a symbol drops every kept "not found" of it, of the security, the chain and the
      contract, also for a symbol that was opened before (decided). The search tells "not asked" from "no
      match" in the note it has, and takes doubles out of the broker's matches. The selection's map is
      loaded at the start. An entry's symbol is asked what a name is asked (no control character, no comma),
      and a copy leaves out the entries it refuses and names them (decided). The sweep's 90 s from the first
      loss; `floored` by date and key; the header of `analysis/watchlists.py` or the log line of the
      registry. Last, and apart: `InPlace.run` yields once, with 20 repeats of `tests/api`; what it turns up
      is written down, and mended there only where small.
    - **Part 2, the wire, with the package's one `make gen`** (S; **decided: the last step of part 1's
      session,** on its model, after a checkpoint with `/context`; where that reads high, a fresh session).
      Decision 4's two texts: the OpenAPI text of `PUT /selection`, the comment of `ticket.proto` on gamma.
      From the review: why a row of a list has no figures (not read yet, the broker has none, no rank
      stated), as a field of `MetricRows`; the limits of the lists (100 entries, 50 lists) where the page
      can read them; the names of the entries that a copy left out, in its answer. The tree is made whole
      for the page.
    - **Part 3a, the page: the lists** (M; Opus 5.5; a look by the owner). A repeated Delete or Backspace;
      the queue after a refusal; a drag whose handle is gone; the keys of the copy's lists and of the
      matches; a name bound to its list; a second name on its way; "in another window" for the window's own
      edit; the refusal that lies over the copy's button; the word of a row whose instrument is being read,
      and the row's reason from part 2; a title on a cut price; the entries that a copy left out, said in
      its dialog. Decision 4's two: the sentence that says the same twice, and the edit that waits when the
      screen is left, with the lists' order that names no revision.
    - **Part 3b, the page: the windows, the workbench and the chain's mark** (M; Fable 5.2, since the faults
      are of orders in the stores; a look by the owner at the mark). The address ticket that cannot be read;
      the hushed word; the edit that waits when the workbench is left; the waiters of `Following` and the
      limit of a wait; a window linked during its unlinked choice, and a second choice that ends the first;
      the word of a loss above a later ticket; `wordToSay`. The probability at the pointer after a
      settlement; a shift per expiration that outlives its expiration; a 503 on a standing market. The
      chain's mark: its width, and the held mark beside a new leg (decided; the form is the part's to
      propose). `e2e/race.ts` on the JSON wire.
    - **May wait until after R1:** the replay's index of the metrics; dots refused in `Endpoint.path` and
      the metrics' query checked there; `broker_check.py`'s keys; the one constant for 50; the two Unicode
      forms of a name; the search kept or given up, and its read of every entry; strict types of the bodies;
      the pairing's tie; a sentence at `most_legs`; `rowIndices`, `pricesOf`, the bound of the estimate's
      retry, the model's reason for a moment; a click during the look after `discard`; a hidden window's
      choice by a key; the address in capitals; the pop-up's chosen list in two windows; the pop-up with the
      socket away; Alt with an arrow held; the order that holds the queue; the decimals of a price below 1
      (decided: with the watchlist's table); what linked windows take after a deletion (decided: as built;
      looked at again with held positions).
    - **Decided by the owner on 2026-12-23,** each as the reviewing session proposed it, with its text in
      the requirements, section 3, "The review of 2026-12-23": the package in three sessions; the held mark
      into part 3b; a kept "not found" dropped at a choice; the metrics' failure said until a read succeeds;
      a copy that leaves out and names what it refuses; the decimals below 1 after R1; the linked windows'
      fall-back as built.
    - **For the text of WP-1.9, on the live broker.** *The broker:* one metrics request for a known symbol,
      an unknown one and `BRK/B` together; `equities/spy` in small letters, once, and `spy` in the box and
      as an entry; a search for `S&P` and `AT&T`, and whether a search names a symbol twice; whether a 404
      ever comes for a known symbol. *The owner's lists:* the log for "metrics: those of N symbols could not
      be read" and for "kept for the day" naming a symbol that exists; `listed` against `copied`, the kinds
      of futures, options and crypto, an entry over 32 characters, two lists of one name; a list of about
      100 shown for an hour in one window and in two, with the count of metrics requests; how long a chain
      waits that is opened while a list of 100 new symbols is first shown; the time of a message with 100
      quoted rows; a click into the box while that list is shown (300 pairs given up at the first key); a
      rank above 100 against the platform; rows of NDX or BRK/A and of a stock below 1. *The ticket and the
      payoff:* the margin's estimate against the broker's figure on a position with two short strikes of one
      cost; a ticket with stock and an option of the day, the page open across the settlement; quantities of
      three and four digits in the chain and on the payoff's marks; the grids a minute while a leg's quote
      comes and goes; a refusal outside market hours. *The windows:* a choice of a symbol not seen before in
      an unlinked window that is linked a moment later; Clear and the first clicks after it; a reload of an
      unlinked window on its own ticket over a slow link; windows that the browser restores with old
      addresses; a key held with the system's own repeat on a list that can be spared. *At the forced
      drop:* a second drop soon after the first, with a sweep under way.
- From WP-1.8R, session 1 (2026-12-23): the backend's fixes of the fourth review, and the wire. Built in one
  session on Fable 5.2, planned in plan mode: 17 proposals put to the owner with the plan and taken as
  proposed (requirements, section 3, "WP-1.8R, session 1"). Each fix began with a test that failed for the
  reason found, from the finding's own case; every one was seen to fail on the code of before. No bound of a
  test was widened. Nothing moved in the reference market, the replica, `docs/acceptance/R1.md` or the
  margin's pairing. No live call, and the allow-list is as it was.
  - **Built, part 1 (the backend).**
    - *`Metrics.many`, one design* (`refdata/metrics.py`). A batch holds a read under way for each of its
      symbols, where a second reader of many, a chain's `latest` and `of` find it; it is a task of its own.
      The batches of one call go one at a time. A failed read never raises out of it. `failed` stands until
      a read of the symbol succeeds, whichever read it is (decided, decision 4): the store notes the symbols
      whose last read failed. `reads_again` counts a symbol once where its batch begins. A symbol whose
      record of the day is held, or being read for the dividends, costs a list no request.
    - *The client reads each metrics document by itself* (`broker/tastytrade/metrics.py`,
      `parse_documents`; `rest.py`). One that cannot be read is left out and logged once since the start,
      with its symbol cut at 32 characters. The replay's decoder uses the same helper.
    - *The broker's lists* (`broker/tastytrade/symbols.py`): an entry without a symbol and a list without a
      name are left out, counted, and the counts logged once a read.
    - *A choice drops every kept "not found"* (decided, decision 3): `Instruments.forget_unknown`,
      `ChainService.again`, called by `TicketService.select` for a symbol without a ticket, also for the one
      that is followed already.
    - *The search:* `Broker.searchable(text)`, a question without a request; `Symbols.search` says "the
      broker's search takes no such text: it was not asked" in `broker_note`, and takes a match that comes
      twice once. What may be sent is as it was.
    - *The selection:* `TicketService.read_selection` at the start of the backend, and the two reads set
      their value only where nobody set it while the store was read.
    - *An entry's symbol* is printable and holds no comma. *A copy* leaves out what is no entry here and
      names it (decided, decision 5).
    - *The sweep:* `TURN_S` counts from the first loss of a batch. *`floored`:* by date, then key. The log
      line of a kept "not found" for a contract says "contract of SPY SPY", no longer "of of".
    - *`InPlace.run` yields once* (`tests/api/conftest.py`).
  - **Built, part 2 (the wire; the package's one `make gen`).** Every field is an addition.
    `MetricRows.missing` (`watchlist.proto`, field 7); `Watchlists.most_lists` and `most_entries` (fields 2
    and 3); `CopyRecord.left_out` (REST, optional in the page's types); the OpenAPI text of
    `PUT /selection`; the comment of `ticket.proto` on the totals' Greeks. The page is not changed: no
    file of `frontend/src` but the generated tree, and no browser test.
  - **The large case of the lists, reproduced and measured** (item 5 of the session's brief; the review had
    not run it again). On the API rig's virtual clock, 50 lists of 100 made-up symbols, each shown by three
    windows at the same moment, 400 s, and a chain asked one second after the lists
    (`tests/api/test_lists_load.py`). **Before the fix: 296 metrics requests with 14,800 symbols among them,
    and the chain waited 138.0 s.** The review's 374 requests and 83 s were of its own script, which is not
    kept; the fault is the same, each symbol asked about three times. **After: 100 requests, each of the
    5,000 symbols once, and the chain waited 74.0 s.** The session's plan had estimated 25 s for that wait:
    wrong twice. The lists' instruments (one request a symbol, one at a time a view) wait at the limiter
    beside the metrics; and all 100 batches wait there at once, not 50, since the second window of a list
    finds its first 50 symbols under way and asks the next 50 itself. Counted in the fake's record, ahead
    of the chain's request: 100 of the metrics and 53 of the instruments with three windows (74.0 s), 52
    and 53 with one (50.0 s). The test asserts the count and not the wait, for which nothing is decided.
  - **Found on the way.**
    - *`TicketService.load` exists* (it loads a saved copy); the read at the start is `read_selection`.
    - *The sweep's bound is of a batch, not of an expiration.* With two batches the expiration says "being
      collected" for the first batch's 90 s and then for the second's time. The new test makes the
      expiration one batch (`[interest] batch = 400`) to see the bound. As decided on 2026-12-14; written
      here so that 90 s is not read as the expiration's bound.
    - *The review's 107.6 s* came again in the session's first form of the test, with the fix in: it looked
      for the give-up only between two drops, and the last reconnect took long. The give-up itself was at
      90 s. The kept test watches from a task of its own.
    - *An earlier order was asserted by an older test:* the two metrics batches of a list as its first two
      requests. One at a time they are the first and the third (below, "Older tests").
  - **`InPlace.run` yields once: it turned up nothing.** `tests/api` 20 times with `-v`, each run 384 passed
    in 127 to 129 s, load average 0.9 to 1.8. The tests of `tests/analysis` and `tests/reference` that stand
    on the same rig passed with it in every full run of the close.
  - **Not reproduced: nothing.** Every finding of part 1 that the reviewing session had not confirmed was
    reproduced by its failing test: the large case, an entry without a symbol and a list without a name, an
    entry's symbol with a line break, a NUL or a comma, `floored` of two roots of one date. A match that the
    broker gives twice was not a finding of a run: the test makes the answer up.
  - **Older tests that changed, each with the owner's word** (requirements, section 3, "WP-1.8R, session
    1"): one line of `tests/refdata/test_metrics.py`, one of `tests/api/test_quotes.py`, three parameters of
    `tests/broker/test_symbols.py`, one name in two sets of `tests/broker/test_allow_list.py`.
  - **For sessions 2 and 3: what the page can read now, exactly.**
    - *`MetricRows.missing`* (the topic `quotes` of a list; `repeated string`, one a row, in the order of
      `symbol`): `""` the row has a rank; `"unread"` its metrics were not read yet, or could not be
      (`problem` then has the text, and stands until a read succeeds); `"none"` the broker has no metrics of
      the symbol (also a symbol whose document could not be read); `"unstated"` the broker has its metrics
      and states no rank. Under `unread` and `none` an empty `earnings` says nothing either. A
      message that is sent before the first read has `unread` for every row. An entry that is not quoted
      has no row in `MetricRows`, as before.
    - *`MetricRows.problem`* is on at every look until a read succeeds, no longer at one look in five.
    - *`Watchlists.most_lists` (50) and `Watchlists.most_entries` (100)*, in every message of the topic
      `watchlists`. `BrokerLists.most` of `GET /broker-watchlists` stays.
    - *`CopyRecord.left_out`* (`POST /watchlists/copy`): the symbols a copy left out because they are no
      entry here, each once in the broker's order, cut at 32 characters, U+FFFD for what cannot be shown,
      100 at the most; `[]` for a list copied whole or only too long. `copied` counts what the own list
      holds, so `listed - copied` is still doubles, the entries beyond 100 and these together. A copy with
      such an entry answers 201 now, where it answered 422.
    - *`SymbolSearch.broker_note`* has a second text: "the broker's search takes no such text: it was not
      asked", with `broker: null`, for a text with `&`, `%`, `?`, `#`, a letter outside ASCII, or dots
      alone. "No match" is `broker: []` with no note, as before. `own` is found either way.
    - *`SymbolSearch.broker`* holds a symbol once.
    - *`PUT /selection` with a symbol and no ticket* drops every kept "not found" of the symbol, also when
      it is the symbol that is followed already, and a chain that is shown and said "unknown" reads again:
      its subscription gets a snapshot with the chain, without a new subscription. **Whether the page sends
      that `PUT` for the symbol it follows already was not looked at:** if it does not, a person who types
      the open symbol again gets nothing of this.
    - *An entry's symbol with a comma or a character that cannot be shown* is refused with 422, "an entry is
      not a symbol", at create and replace.
    - *Not on the wire:* the counts of the entries without a symbol and the lists without a name that the
      broker's parser left out (logged); which metrics documents were left out (logged).
  - **The suites, 2026-12-23, each with the load average before and after.** `make check` three times: at
    the checkpoint after part 1, 2,530 backend tests and 710 of the frontend passed (1.57, 1.51); at the
    close twice, **2,533 and 710 passed** each time (1.16 and 1.43; 1.70 and 1.57), 48 backend tests more
    than before the session. **`make properties` twice: 46 passed each time,** in 42.7 and 43.1 s (1.43 and
    1.51; 2.19 and 1.70); no failing input, none that named `too_slow`. **`make e2e` in full: 758 passed
    and 1 skipped by its own rule** in 22.1 minutes (1.51 before, 2.19 after; the 5-minute figure rose to
    3.27 during it), the counts of part 5: the browser suite passes as it was. Not an idle machine to the
    standard of a timing: no time of these runs is a measurement.
  - **Verified.** Each fix by its test, seen to fail on the code of before and to pass on the fix; the
    sweep's new test 12 times; `tests/api` 20 times with the yielding `InPlace.run`; the suites above.
    The counts of the large case are exact on the virtual clock.
  - **Not verified.** Nothing live: what the broker answers for an unknown symbol in a batch of metrics,
    whether its search takes `&`, whether it ever gives a match twice, whether it ever answers 404 for a
    symbol it knows, whether a list of the broker's ever has an entry without a symbol. The page's use of
    the new fields, which is sessions 2 and 3: no screen was looked at, and nothing of the page was
    changed. The replay of a recording with a metrics document that cannot be read (the helper is shared,
    its use in the decoder is not tested by a recording). The chain's wait of 74 s is of 150 views, which
    no person opens; what a chain waits behind one list of 100 new symbols was not measured here.
  - **For the text of WP-1.9, on the live broker,** beside the review's list: the log line "market metrics:
    the document of ... was left out" (it names a symbol; none is expected); "watchlists: N entries without
    a symbol and M lists without a name left out" (none expected); a copy of an own list at the broker
    with `left_out` empty.
- From WP-1.8R, session 2 (2026-12-23 and 24): the page's lists, and the link from the box's pop-up. Built in one session
  on Opus 5.6 (the plan had suggested Opus 5.5), planned in plan mode, with a checkpoint after the fixes of the
  screen (the owner's `/context`: 38 %). Fifteen points put to the owner with the plan and taken as proposed
  (requirements, section 3, "WP-1.8R, session 2"), and three things asked at the look. **In the page alone: no change of the backend, the wire or the
  generated trees, no `make gen`, no live call.** No bound of a test was widened.
  - **Each fix began with a browser test that failed for the reason found, in the three engines, on the code of
    before.** The review had reproduced in Chromium alone.

    | Finding | Chromium | Firefox | WebKit |
    |---|---|---|---|
    | A held Delete or Backspace (20 repeats: 20 of 30 entries gone) | shows | shows | shows |
    | The queue after a name that is taken, with a slow topic | shows | shows | shows |
    | The queue after another window's edit, with a slow topic | shows | shows | shows |
    | A drag whose row, or list, goes | shows | shows | shows |
    | An edit, an order, a new list or a copy that waits when the screen is left | shows | shows | shows |
    | A half-typed name asked of another list | shows | **does not** | **does not** |
    | A second name while the first is on its way | shows | shows | shows |
    | "In another window" for the window's own edit | shows | shows | shows |
    | The refusal over the button of the copy, at three sizes | shows | shows | shows |
    | Two broker lists of one name; a match twice | shows | shows | shows |
    | A request for the 101st entry and the 51st list | shows | shows | shows |
    | A row that says nothing while its instrument is read; no reason of a missing rank | shows | shows | shows |
    | A cut price without a title; the sentence that says the same twice | shows | shows | shows |
    | *The look:* a half-typed name sent by the browser's way back | shows | **does not** | **does not** |
    | *The look:* the link's place that does nothing; one tint for the pointer and the mark | shows | shows | shows |

    The half-typed name, twice in the table: Chromium alone takes the focus from a field that leaves the document,
    and so sent it. The panel now waits a microtask and sends nothing where it was taken down itself.
    Of the test with two findings (the doubles) the run on the old code stopped at the first, the copy's lists;
    that a double match breaks the list was read there, and is tested on the new code.
  - **What the tests hold back.** `listTopics` in `e2e/app.ts` stands between the page and the backend on the JSON
    wire: it holds what the topics of the lists tell, and can change it. `answering` in `watchlists.spec.ts` holds
    an answer that the backend has given. The dragged row is removed by a second window's keys: Firefox gives a
    second window no click while the first one's button is pressed. The key's repeat is a key that goes down again.
  - **What was built.** `lib/lists.ts` (`Editing`: the sure base; the words; the limits), `lib/api.ts` (two reads of
    routes that exist), `stores/listedits.svelte.ts` (new: the queue and the words of the window),
    `components/watchlists/EditSaid.svelte` (new, drawn by `TopBar`), the screen and its panels, `lib/drag.svelte.ts`,
    `ListRows`, `SymbolMatches`, `SymbolPopup`, `SymbolBox` (Tab alone), `lib/listrows.ts`, `lib/search.ts`,
    `stores/watchlists.svelte.ts` (the limits).
  - **Tests.** 10 unit tests more (720); in `watchlists.spec.ts` 23 more, of three engines each; `e2e/listlink.spec.ts`,
    new, 6; two more states' runs in `a11y.spec.ts`, one a theme. Every spec deletes the own lists after each test.
    `search.spec.ts` passes unchanged. The older tests that changed are in the requirements.
  - **Found on the way, and mended:** the first name's answer wiped the text typed since (with point 9); a copy whose
    dialog was closed while it ran was refused without a word (with point 4); no key reached the choice of the list
    in the pop-up (with point 6).
  - **Found and not built:**
    - *The order of the lists needs a revision,* the backend's: an order made elsewhere between the read and the
      request is overwritten.
    - *The second of two broker lists of one name cannot be copied:* the route takes a name. The backend's.
    - *"The broker's matches are missing" stays for the same text after the broker is back* (the review; neither in
      part 3a nor under "May wait"). A letter more asks again.
    - *The browser's way back can be undone by the page* (older than this session; found by a failure of an older test
      in Firefox at a load of 20, "a double click on a row opens the workbench…"). `setParams` in
      `stores/route.svelte.ts` writes the address of the screen that it still takes for the shown one. Where a screen
      calls it after the browser's step back and before `hashchange`, it writes its own address over the entry that
      was gone back to: the window stays on the workbench and the list's address is lost. **Forced in the three
      engines** by a script that writes the address at `popstate`; the plain way back is right in each. That the
      failure was this is likely and not proven: the test went back 50 ms after the workbench had opened, which is
      when the chain writes its open expiration into the address; it did not come again in 12 runs on the committed
      page and 12 on this one. Proposed for session 3, which has the address in it: `setParams` writes nothing
      while the address already names another screen.
    - *A window that is closed or loaded anew* drops the edits that wait, without a word.
  - **For session 3 to know.** `SymbolBox.svelte` was touched for Tab alone: while the pop-up shows the list, Tab goes
    into it (`SymbolPopup.enter`, `onback`). `TopBar.svelte` draws `EditSaid` after the header, only while the words
    of `listEdits` are there and the screen "Watchlists" is not. `Following`, `Working` and the stores of the
    workbench were not touched. An edit that waits when the workbench is left has the same shape as point 4: the
    window's store, and a pop-up that can take its words too (`EditSaid` reads `listEdits`, so it would need a
    property). `listTopics` holds the lists' topics; its rule for another topic is one line. The proposed work on a
    choice that drops a kept "not found" (section 4) is untouched: the page still sends no `PUT` for the symbol
    that is shared. **The rule of the look for a half-typed text** (the way back drops it, in every engine) is built
    for the name of a list alone. The ticket's name and its limit are sent by `onblur` too (`TicketPanel`,
    `LimitControl`), so Chromium most likely sends them there as well: read, not tried, and not decided.
  - **The suites.** Each with the load average before and after. **On the final tree, 2026-12-24: `make check` twice,
    2,533 backend tests and 720 of the frontend passed each time** (5.95 and 5.36; 3.68 and 1.58), 10 unit tests
    more than before the session and no backend test. **The browser suite in full: 851 passed and 1 skipped by its
    own rule, none run again** (5.95 before, 3.8 to 5.2 after its parts), 93 more than before the session. It ran as
    three parts side by side, each engine of a part on a backend of its own, and not as one `make e2e`: every test
    of it, on the page built from the final code. One comment of `ListPanel` was wrapped before that. **`make
    properties` once, 2026-12-23: 46 passed** in 45.2 s (4.52 and 3.31), before the three changes of the look; no
    file of the backend was touched in the session. No failing input, none that named `too_slow`. The tree before the
    look passed the same runs on 2026-12-23 (842 and 1; 2,533 and 720 twice), with a job of the owner's beside the
    last part of the browser suite. **One run is void:** five parts at once on 2026-12-24 took the load to 70 with
    their fifteen backends, `a11y.spec.ts` ran into its time limits (read in the traces: limits and no wrong value),
    and it was stopped. None of these times is a measurement: `docs/measurements.md` has no new row.
  - **Looked at.** By the session: 108 pictures of six states (the link with and without a list, the rows, the two
    dialogs of the copy, the refusal on the workbench) in the three engines at 1440 by 900, 1024 by 600 and 800 by
    560, light and dark, 48 of them read, each state in two or three of its six forms; then 18 of the pointer's tint
    and the link's place at 1024 by 600, all read. By the owner on 2026-12-24, on the look backend (in
    which browser was not asked): the back button, the link, the double click and the tints, with the three wishes; and
    again after they were built: "Now everything looks good".
  - **Verified.** Each fix by its test, seen to fail on the code of before and to pass in the three engines.
  - **Not verified.** Nothing live. The entries that a copy left out, two broker lists of one name, a match twice, and
    the reasons `unstated` and `none` of a row that has quotes were tested on answers made up in the browser: the
    fake broker has none of them. The way from the backend to those fields is session 1's. A real mouse and a real
    keyboard's repeat outside Playwright, but for the owner's look. Safari itself.
  - **For the text of WP-1.9, on the live broker:** a copy of an own list with an entry that is none here (the dialog
    names it); how long "no quote yet" stands on a list of new symbols; "…" and the reasons of a rank on the
    owner's lists; two lists of one name at the broker.

- From WP-1.4F (2026-12-25), the study of the owner's capture of the platform's stream. A study: no
  code. Everything it found, the live checks among it, is in note B, the addendum of 2026-12-25; here
  is what is open.
  - **Found, in short:**
    - The platform's session carries the index RUT whole (Trade, Summary, Profile, every candle). The
      API's session was asked the same and stayed silent. The platform reads its stream token elsewhere,
      with the level `live` where the API's is `api`: the difference is taken to be one of rights.
    - The broker's IV rank is a symbol of the stream (`SPY.IVR`), with its history as candles.
    - "XCBO" is the listed market in the broker's REST documents and not in the stream.
    - A candle history that was cut at 8,000 bars can end with the marker of a complete one.
    - On the evening of 2026-12-24 the IV figures of 67 of 70 metrics documents were of 2026-12-22.
  - **The stated live checks, run 2026-12-25 on the owner's word** (one stream session of 60 s with 17
    subscriptions, 7 REST requests; the market closed):
    - The API's session does not carry `.IVR`, neither the figure nor its history, nor RUT, nor
      TradeETH. It carries VIX, tick bars and the trades of an option.
    - **The REST quote `/market-data/by-type` has the price of RUT,** the same as the platform's.
    - The IV figures of the API's metrics had the stamps of the page's, of 2026-12-22.
    - **To do on 2026-12-28 after 10:30 New York:** the stamps once more, 2 requests.
  - **Proposed** (the reasons are in note B). **Decided by the owner on 2026-12-25, each as the
    coordinating session recommended: section 10, "Decided by the owner on 2026-12-25".** As the study
    wrote them:
    - *RUT:* its price from the REST quote places the strikes and can stand in the top line, named
      with its time. One entry more on the allow-list. How often the quote is renewed in the
      session is to be seen first.
    - *The candle module (R2):* one history per resolution; completeness is read from the number
      and the start of the bars and not from the flags; no tick bars; the broker's hourly bars
      aligned to the open are looked at for the depth of CND-03.
    - *The history of the IV rank, a wish of the owner of 2026-12-25:* the broker's series cannot be
      had. The broker's rank of each day kept from the metrics, early, since a day not kept is lost;
      the application's own rank from the daily candle's IV in R3. A rank can be below 0 and above
      100.
    - *Open interest (SUB-06):* no change; the platform has no better source.
    - *The IV figures:* the same source as the platform; a mark on a platform number whose broker
      figures are older than the session before.
    - *The holds of the feed:* no change.
  - **For WP-1.9:** a comparison of a platform number needs the stamp of the IV figures beside it. On
    2026-12-24 the platform's page itself worked with figures of two sessions before.
  - **Verified:** the counts, by scripts on the capture; the live checks, once.
    **Not verified:** that the difference of RUT is one of rights; what the page draws from which
    field, but for what its script says; anything of an open market: the capture and the checks were
    made after the close. How often the platform's quotes and Greeks come, and what a hidden page
    lets go, needs a second capture in regular hours.
  - `make properties` once, 2026-12-25: 46 passed in 41.5 s, niced (load 1.25 before). No other suite
    was run, since no code changed.

- From WP-1.8H (2026-12-25): the broker's IV rank kept by day. Built in one session on Fable 5.2, in the backend
  alone, planned in plan mode: ten proposals put to the owner with the plan and taken as proposed (requirements,
  section 3, "WP-1.8H"). No change of the allow-list, of the wire or of a page, no `make gen`, no live call. Nothing
  moved in the reference market, the replica or `docs/acceptance/R1.md`. `s3t.refdata.metrics` and the topics are as
  session 1 of WP-1.8R left them.
  - **Built.**
    - *The record* (`store/migrations/0006_broker_iv_rank.sql`, `store/ranks.py`): `broker_iv_rank`, one row a source,
      a symbol and a day, with the rank, its stamp, the broker's IV index, the stamp of its IV figures and the time of
      the read; `broker_iv_rank_read`, one row a source and a day whose read was made, with its counts and whether it
      is complete. A later stamp of a day takes the row's place; the same and an earlier one write nothing.
    - *The keeper* (`analysis/ranks.py`, `RankRecord`): a task that looks whether a read is owed (the latest 16:45
      New York that has passed has no complete row), reads the quoted symbols of the own lists through
      `Metrics.many`, 50 a call with 2 s between two calls, and writes the rows and the read's row. A part that
      failed is tried again after 300 s, doubled up to 1,800 s, and it alone. Not on a replay. One log line a try:
      counts, no symbol.
    - *The settings:* `[rank]` with `daily_read`, `read_at` (a TOML time, `16:45:00`), `pause_s`, `retry_s`.
    - *The tool:* `tools/rank_days.py`, read-only on the state file, also beside a running backend.
  - **The first test** was written before the keeper and failed for want of its module: a rank read on the evening
    of 2026-12-24 with a stamp of 2026-12-22 is a row of 2026-12-22, and none of 2026-12-24; read again a day later,
    nothing is written. With it the case as it was seen: a rank's stamp of 2026-12-24 over IV figures of 2026-12-22 is
    a row of 2026-12-24 that states both stamps.
  - **A day on which no window shows a list:** kept as any other, by the read at 16:45. Tested on the whole backend
    with no WebSocket open: a list made over REST has its rows at the time of day, one request, the future not in it.
  - **Measured, on the virtual clock** (`docs/measurements.md`, 2026-12-25): a chain of SPY opened while the read of
    the most that the lists can hold goes (50 lists of 100, 100 requests, 198 s) has its snapshot after 0.15 or
    0.20 s, the same as without a read at the four moments where both were taken. The same read without the pause:
    2.90 to 3.15 s. The test holds the wait beside the read to the wait alone at three moments, and shows the wait
    without the pause.
  - **The stop of the plan did not come:** `Metrics.many` gives a symbol whose record of the day is held for the
    dividends alone that first record without a request. In the application only the chain service takes a watch on
    the surface, and it asks for the latest record of every underlying it opens. No second look was built.
  - **Verified:** every rule by a test; three of them by breaking the code once and seeing tests fail (the day taken
    from the read: 2 tests; every read writing its row: 2; every kind asked and a retry asking every part: 3), the
    files put back. The copy of the state file holds the record (`backup`, opened as a state file). The migration of
    a file of 0005 with a list in it.
  - **Not verified:** anything on the live broker. When the broker stamps the rank outside the session, and whether
    a closed weekday has a stamp of its own. That 16:45 lies after the last stamp of every symbol: the rank's stamp
    lay up to 35 minutes after the one of the IV figures in 1 of 173 documents, and the IV figures' last slot of a
    day is 15:46 to 15:57. That the two tables keep their size: 100 symbols for a year of trading days are about
    25,000 rows (computed, not measured). The record's own stamps answer the first three, and
    `tools/rank_days.py` prints their hours.
  - **For the owner to know:**
    - The state file is migrated to schema 6 at the next start of a backend on this code, with a copy made before,
      as always. Code of before refuses a file of schema 6.
    - Nothing is kept until a backend runs on the live broker with the lists of that source in its state file. The
      first read is at its start, of what the broker's documents state then.
    - A backend that the tools start on the configured state file (`tools/live_day.py`) reads too.
  - **Found beside it, not the package's, for the coordinating session to place:** a test of WP-1.8R, session 1,
    is unstable: `tests/analysis/test_interest.py`,
    `test_a_stream_that_drops_again_and_again_does_not_hold_a_batch_past_its_turn`. It failed once in the first
    `make check` of the close: the batch was given up 49.05 s after the first loss, where the test asks 90 s.
    - *Not this package's:* run alone 30 times with the new task and 30 times with its start switched off, turn by
      turn (load average 1.5 to 1.9): 29 of 30 passed each way. So about 1 run in 30, with and without it.
    - *The cause, shown once:* the stream session's wait before a reconnect is a random draw that the rig does not
      seed (`Backoff.delay`; the test's helper `back` says so). With the draws forced (five quick tries that fail
      while the fake is away, then the longest wait of 30 s) the same line fails, at 30.05 s: the stream is away for
      30 s without a break, and the sweep gives the batch up by its other rule (`SEND_S`), as it should.
    - *Proposed, not built:* the rig of that test gives the session a seeded draw, or the test allows the end by
      `SEND_S`. The service is right as it is. Nothing was changed for it here.
    - *Mended 2026-12-25,* in the test alone: the waits of its stream session before a reconnect are fixed at 1 s
      (`ShortDraws`), the assertions as they were. Alone 100 of 100 passed (load average 0.89 to 1.92), the file
      10 of 10 (30 tests; 1.13 to 1.62), `make check` once with 2,574 and 720 tests (1.42 before, 1.58 after).
  - **For R3** (VOL-09, VOL-04): the schedule is lifted out of the keeper for the snapshot and the sweep of the open
    interest; the table is read for the broker's rank over time; a health figure of the record comes with the screen
    that shows it.
  - **For WP-1.9:** on the trading day, `tools/rank_days.py` after 16:45 New York says what the first live read kept,
    and at which hours the broker stamped the ranks.
  - **Open, small:** a symbol put on a list after the day's read waits for the next; a read at the moment of the
    edit was not proposed. A hook that keeps every record any read brings (a chain, a shown list) was the other way
    of proposal 1, not taken.
  - **The close, 2026-12-25, on the final tree.** `make check` passed twice: 2,574 backend tests and 720 of the app
    each time, in 576 s and 553 s (load average 2.2 at the start and 3.5 at the end; 6.4 falling to 1.5). A run
    before them failed on the one unstable test above and is not counted. `make properties` passed twice: 46 tests
    in 41.6 s and 41.1 s (1.5 to 1.8; 1.4). `make e2e` passed in full: 851 passed and 1 skipped in the three
    engines, 22.9 minutes (3.5 at the start, 6.4 at the end: the suite's own load).

- From WP-1.8R, session 3 (2026-12-25): the windows, the workbench and the chain's mark. Built in one session on Fable
  5.2, planned in plan mode, with a checkpoint after the fixes of `Following` and `Working` (the owner's `/context`:
  46 %; the mark was then built in the same session). Seventeen points put to the owner with the plan and taken as
  proposed, three of them by an answer of their own (requirements, section 3, "WP-1.8R, session 3"). **In the page
  alone: no change of the backend, the wire or the generated trees, no `make gen`, no live call.** No bound of a test
  was widened. Nothing moved in the reference market, the replica or `docs/acceptance/R1.md`.
  - **Each fix began with a test that failed for the reason found, on the page of the last commit, in the three
    engines.** The review had reproduced in Chromium alone. Every finding that a browser can show shows in all three.

    | Finding | Chromium | Firefox | WebKit |
    |---|---|---|---|
    | An unlinked window's address ticket that cannot be read (a 503; no answer): another ticket taken | shows | shows | shows |
    | One slot for two waits: a window left blank | shows | shows | shows |
    | A wait for a silent topic without a limit | shows | shows | shows |
    | A second unlinked choice that does not end the first (read by the review) | shows | shows | shows |
    | A window linked during its unlinked choice | shows | shows | shows |
    | A choice of the shown symbol that sends nothing: the chain stays "unknown" after one 404 | shows | shows | shows |
    | `wordToSay` drops the change that was not made (read by the review) | shows | shows | shows |
    | An edit that waited when the workbench is left, and no word | shows | shows | shows |
    | The hushed word, the review's three forms | shows | shows | shows |
    | The word of a deleted ticket above a later one | shows | shows | shows |
    | A shift per expiration that outlives its expiration | shows | shows | shows |
    | A 503 on a market that stands, never asked again | shows | shows | shows |
    | `setParams` undoes the browser's way back (a write at `popstate`) | shows | shows | shows |
    | "−1000" cut to "−100"; a new leg that hides the held mark | shows | shows | shows |
    | A half-typed name or limit of the ticket, sent by the way back | **does not** | **does not** | **does not** |

    The last row, tried first as the brief asked: no engine sends the text. Chromium alone takes the focus from a
    field that leaves the document, and so asked it of a store that was closed with the screen: never sent, but
    counted as a change that still waited, which the word of the workbench that was left would have said. So the
    three fields of the ticket (name, limit, typed quantity) send nothing where the field itself has gone.
    **Tested on a rig alone, and seen by no browser:** the probability at the pointer after a settlement (the fake
    settles nothing); `e2e/race.ts` on the JSON wire (a tool of the tests).
  - **The review's case of the kept "not found" is a browser test.** The suite's control takes a status, so the
    fake answers one request with 404: the backend is started anew, the symbol chosen, the 404 set, and the chain
    then says "Not known to the broker". **The 404 meets the fake's next request, whatever it asks:** right after a
    start the backend reads for some seconds, and in a long run the 404 met another request in two engines. The test
    waits until the count of the broker's requests has stood for 1.5 s (`brokerQuiet`), and where it fails its
    backend is started anew, so that nothing is kept for the tests after it.
    **Aimed since later the same day** (decision 1 of 2026-12-25): the 404 meets `/option-chains/T/nested` and no
    other request. `brokerQuiet` and the start anew after a failure are gone. **Passed 20 of 20 in each of the
    three engines** (load average 1.5 before, 3.9 after), and once in each inside the whole browser suite, which
    passed in one run: **914 passed, 1 skipped** (load 3.0 before, 3.1 after, with the backend's repeats below
    beside it for its first 16 minutes).
  - **What the tests hold back.** `heldTopics` in `e2e/app.ts` (the core of `listTopics`, which keeps its name)
    takes the topic by a predicate on the subscription: `selection`, `chain` of a symbol, `ticket`. `release(true)`
    gives the newest held message alone, as a backend does that was slow to tell. `Control.restFail(n, status)`.
  - **What was built.** `stores/following.svelte.ts` (the set of waiters, `TOLD_MS`, the dropped choice, the unread
    ticket handed on, the request for the shared symbol, `wordToSay`), `stores/benchsaid.svelte.ts` (new),
    `components/watchlists/EditSaid.svelte` (its sayings as a property) and `TopBar.svelte`, `lib/ticket/working.ts`
    (`spoke`, `quiet`, `readFollowed`, the word that goes when the ticket is told), `stores/ticket.svelte.ts`,
    `screens/Workbench.svelte`, `lib/payoff/asking.ts`, `stores/payoff.svelte.ts`, `PayoffPanel.svelte` (one
    line), `stores/route.svelte.ts`, `TicketPanel.svelte`, `LimitControl.svelte`, `QuantityControl.svelte`,
    `lib/chain/cells.ts`, `components/chain/StrikeRow.svelte`, `components/watchlists/ListPanel.svelte` (the short
    cut taken out), `e2e/race.ts`, `e2e/app.ts`.
  - **Beyond the plan's words:** the word "The ticket of this address was not opened: …" goes when the ticket is
    told after all; `Working` takes no record of another underlying; the typed quantity has the rule of the name
    and the limit; a click on the mark of the shared symbol's row asks as the row does (the owner's answer).
  - **Measured.** The width of a quantity's text, 2026-12-25, in the three engines, which agree to 0.1 px (macOS,
    `system-ui`, tabular figures; load average 1.3): at 12 px and 600 "+1" 15.8 px, "−10" 23.7, "−100" 31.6,
    "−1000" 39.5; at 10 px and 600 13.4, 20.1, 26.8, 33.5; at 9 px and 600 "−1000" 30.4. The column was 34 px and
    left 22 to the text. At 42 px it leaves 32. **The room of the workbench, measured in Chromium at 1440 by 900:**
    1,428 px, of which the chain can take 1,040 at the most; with the divider at its end the chain of SPX had 31
    column headers at a column of 46 px, where SPY had 33; at 42 px the older tests of the four revealed
    columns pass with SPX. Seen by the look's script: the chain's grid is 556 px
    wide at 1440 by 900 and at 1024 by 600 with SPX, 786 at 800 by 560, and does not scroll sideways.
  - **The width was built twice.** The plan's 46 px took 24 px of the chain's least width; the plan computed that
    and did not look at the revealed columns. The full browser suite did: at 1440 by 900 gamma could not be reached
    with SPX (9 failures of two older tests, `a11y.spec.ts` and `chain.spec.ts`, in the three engines). Put to the
    owner with the measured room, and decided: 42 px. The two older tests pass unchanged.
  - **The suites, 2026-12-25, each with the load average before and after.** The owner's data job ran through part
    of the afternoon, so the loads are high and two runs are void; none of these times is a measurement.
    - **`make check` on the final tree twice: 2,574 backend tests and 744 of the frontend passed each time** (2.6
      and 8.2; 8.2 and 2.5), 24 unit tests more than before the session (720) and no backend test of its own. At
      the checkpoint, before the payoff and the mark: 2,574 and 732 (3.0 and 3.2).
    - **`make properties` once: 46 passed** in 43.9 s (2.5 and 2.8). No failing input, none that named `too_slow`.
      No file of the backend was touched in the session.
    - **The browser suite in full on the final tree: 905 passed and 1 skipped by its own rule; 9 ran into their
      time limits, all of `a11y.spec.ts`** (9.4 before, 13.6 after, up to 18 between, with the owner's job at five
      cores; read in the log: "Test timeout", no wrong value). **`a11y.spec.ts` run again by itself: 96 passed**
      (10.4 falling to 2.9). So every test of the suite passed on the final tree, 914 and 1 skipped, in two runs
      and not in one; 63 more than before the session (21 tests in the three engines).
    - **Void, and why:** two runs of `make check` beside the browser suite and the owner's job (loads of 10 and of
      18) each failed on one test of `tests/api/test_ranks.py` (below); the suite at a column of 46 px (905 passed,
      9 failed on the revealed columns, above).
    - **PRF-08 and PRF-02 taken again, 2026-12-25, on an idle machine by the owner's word** (`make prf08`, `make
      prf02`; `docs/measurements.md`, two rows and their notes; load 1.2 to 3.5). PRF-08: no late frame at 1440 by
      900 in the three engines, as before; at 400 rows asked Chromium had 6 late frames of 1,794 while scrolling
      (0 and 2 in the rows before), not looked into, and WebKit is late about once an update, as before. Its cases
      draw no mark. PRF-02: no step missed, every step within 97 ms (63 on 2026-12-17), far under the 200 ms.
      One run each.
  - **Found beside it, not the package's, for the coordinating session to place:** two tests of WP-1.8H wait in
    real time for the state file's thread and fail under load, each seen once on 2026-12-25 in `make check` beside
    the browser suite and the owner's job: `test_the_whole_read_of_fifty_lists_is_a_hundred_requests_two_seconds_apart`
    ("it did not happen" after its 2 s, load 10) and `test_a_chain_that_a_person_opens_does_not_wait_for_the_daily_read`
    (a step of 2.05 s where 2.0 is expected, load 18). Both passed in the three runs at loads of 3 to 8. Not
    changed: the backend's, and no bound is widened here.
    **Mended later the same day, in the two tests alone.** One cause for both: the virtual clock moved while the
    state file's thread was still working. The whole read then began late on that clock, and its 198 s no longer
    fitted. In the other test the first request could go just before a step of the clock and the pause after it
    begin just after, so one step was 2.05 s. Each was shown before the mend, in the process and with no edit of
    the tree: every read of the state file 20 ms slower; the thread's answer held until a chosen turn of the loop
    (2.05 s in 2 of 3 tries). The loop of the two tests now waits for each transaction itself (`store_in_step`),
    as `InPlace` does for the pool. No bound is widened and no assertion is taken away. Reads 0.1 s slower, or one
    0.5 s slower, now pass; the hold by turns cannot be made any more, since no turn passes during a transaction.
    **Each of the two, one process a run:** 100 of 100 alone (load 1.0 to 3.5), 100 of 100 beside the whole
    browser suite (3.0 to 9.0), 30 of 30 beside 20 busy processes (13 to 21). `make check` once: 2,575 backend
    tests and 744 of the frontend passed (15.5 before, falling from the busy processes, 1.8 after).
    **A third test of the file has the same fault, found and not changed** (the session was for two):
    `test_the_lists_symbols_are_kept_at_the_time_of_day_with_no_window_open` fails with reads 20 ms slower, its
    `read_at` one second late. With the fixture's runner put in, in the process only, it passes.
    **Mended 2026-12-26 with `store_in_step` alone:** with reads 20 ms slower it fails without it and passes with it.
    100 of 100 alone (load 1.9 to 4.0), 100 of 100 with 20 busy processes and other work (20 to 116); file: 4 of 4 (14).
  - **Found and not built:**
    - *An unlinked window cannot drop a kept "not found"* (P7; decided 2026-12-25, owner: not here). The one place
      of the backend that drops it is `Tickets.select`, behind the route that sets the selection. Proposed for a
      backend session: a request that drops the kept answers of a symbol and reads its chain again, and sets
      nothing; the page then sends it for an unlinked choice, also of the symbol that is shown. Until then such a
      symbol opens in a linked window, or the next New York day.
    - *The payoff's strike marks are cut with many large legs* ("5500 +10" for "5500 +1000P"; the review). Not in
      part 3b. The known "strikes close together", worse than written.
    - *A failure of the test control cannot be aimed at one request* (`rest-fail` takes a count and a status). A
      path would make the 404 test sure without its wait. The backend's tool, not changed here.
      **Built later the same day:** `rest-fail` takes `path=`, a request's path without its query; without it, as
      before. It is in the tool (`Aimed`), not in the fake, so no file under `backend/src` changed. One test of
      the tool more.
    - *A window that is closed or loaded anew* drops the word of the workbench that was left, as it drops the
      lists' edits that wait.
    - *A refusal's word stays above a ticket that a later selection brings.* Only the word of a loss goes (P11): a
      refusal is of an edit that the person made, and is theirs to close.
    - *A linked window whose address ticket could not be selected* (a 503) shows the selected ticket with the word
      and keeps the id in its address, as before: it follows the selection.
  - **Looked at.** By the session, 2026-12-25, at 46 px and again at 42 px: 60 pictures of three states (the marks of a ticket with one leg, long
    quantities, held legs alone and held with new; the pop-up of the workbench that was left; the ticket's line
    with that word) in the three engines at 1440 by 900, 1024 by 600 and 800 by 560, light and dark. Read at 42
    px: the marks of the three engines at 1440 by 900 dark and at 800 by 560 light. Read at 46 px, where nothing
    but the column's width differs: the marks at 1440 by 900 light, the whole window at 1024 by 600 dark in
    Chromium, the pop-up at 1024 by 600 dark and the ticket's line at 800 by 560 light, each of the three engines.
    The others were taken and not read. At 800 by 560 the ticket's line cuts the word of the workbench that was
    left, with the whole word in its title and its pop-up, as it does every long word. **By the owner on 2026-12-25,**
    on the look backend on the fake broker, at the committed page (`962dd63`; in which browser was not asked):
    "Everything seems to be good on the look". Nothing was asked to be changed.
  - **Verified.** Each fix by its test, seen to fail on the code of before and to pass in the three engines; the
    unit tests of `Working`, `asking` and the payoff's store likewise on the module of before. The unit tests of
    the column's width were written with it and seen on no older code.
  - **Not verified.** Nothing live. The settlement in a browser. A topic that is silent on a real link: `heldTopics`
    holds its frames, and the 2 s were chosen, not measured. The mark on another system's fonts: the widths are
    macOS's, where `system-ui` is among the widest; the type is fitted by the count of characters, not by a
    measurement of the text. A real mouse and Safari itself, but for the owner's look.
  - **For the text of WP-1.9, on the live broker:** a chain that says "Not known to the broker" and the symbol
    typed again in a linked window, and by a click on its row of a list; the same in an unlinked window, which
    cannot (above); quantities of three and four digits in the chain, and a held leg with a new one of its
    contract, on the owner's screen and fonts; a ticket with stock and an option of the day, the page open across
    the settlement: the probability at the pointer goes (seen by no browser); a refusal of the grid outside market
    hours: asked again six times in half a minute, then not; an edit that waits when the workbench is left, on a
    slow link; a window opened at `ticket=ID` while the backend starts; a choice while the topic `selection` is
    slow (the window moves after 2 s by the answer).

- From WP-1.8Q (2026-12-26 and 27): the symbol's quote in the workbench's top line. Built in one session on Opus 5.6, planned
  in plan mode. Three points were put to the owner before the plan with the measured widths (the room, the source, what
  Last is) and eight with it, all taken as proposed; at the look the owner changed the arrangement of the figures
  (requirements, section 3, "WP-1.8Q"). **In the page alone: no change of the backend, the wire or the generated trees,
  no `make gen`, no live call.** WB-18 is new; SUB-05 has a sentence more.
  - **What was built.** `lib/topquote.ts` (the figures, the titles, which receipts count), `SymbolQuote.svelte` (draws
    them and holds a `QuoteList` of the one symbol), `Workbench.svelte` (the component in place of Last, the kind and the
    rank; the quote and the chain's state in one wrapper), `TopBar.svelte` (below 1024 px of width the lent controls
    are items of the line, so that the wrapper can have a row of its own). `ChainStore.spotLive` went: nothing read it.
  - **Measured, 2026-12-26,** on the fake broker, in the three engines, which agree to 1 px (load 1.6 to 3.3 for the line
    of before; the line as built was measured beside other jobs, which a width does not depend on):

    | px | 1440 by 900 | 1024 by 600 | 800 by 560 |
    |---|---|---|---|
    | Free before, SPX | 646 | 230 | 6 (21 with AAPL), not the about 30 written in part 4 |
    | Free with the quote | 542 | 126 | 264, beside the buttons |
    | The bar's height, before and now | 38, 38 | 38, 38 | 38, 66 |

    The parts of the line before: the menu of the screens 209, the watchlist's button 26, the box 108, the link button
    26, Last 151, the kind 32, the rank 44, the time 43, the account 56. The words of an edit take nothing: a pop-up of
    228 by 64 px under the line. The quote is 352 px wide. "Backend lost · connecting" needs 184 px, "no stream" 74.
  - **The owner's look changed the arrangement (2026-12-27).** Built first: Last and IVR larger with their labels beside
    them, the others smaller with their labels above, as asked on 2026-12-22. The visible distances were uneven (AAPL: 42,
    28, 28 and 8 px; SPX: 24, 52, 50 and 8, measured in Chromium). The owner asked for two lines for all five, on a branch;
    "actually much better", then right-aligned: "This version is very good. Lets keep it." At the right end the rank's
    narrow column would have stood close to Ask again, so it has room for six characters: with prices of six characters
    every distance is the same (tested, to 1 px). The first arrangement was kept on a local branch,
    `wp-1.8q-two-lines`, until the owner had decided; the branch was deleted on 2026-12-27.
  - **The pairs (SUB-05):** the subscription wants 3, and an open chain has two of them. Counted beside an open chain: 180
    and 181 pairs of the feed with SPX, 83 and 84 with AAPL. The browser test counts the same: one pair more, none for a
    hidden window, none for a symbol that is not known.
  - **Tests.** `e2e/topquote.spec.ts` (10 tests in three engines): the line by position at the three sizes with prices of
    four, six and eight digits and a rank above 100, and at even distances; the same without the stream and without the
    backend; an index; a stock against its row in a list; a quote that no session confirms again; the pairs. **Seen failing
    on the page of before in the three engines, 30 of 30** (but for the even distances, which came with the look). Three of those failed first for a fault of the test (it counted the pairs of
    the Status screen's own list); mended, and seen failing again for the missing subscription.
    `src/lib/topquote.test.ts` (9), written with the module. `a11y.spec.ts`: the line live and not, in one row and
    in two, in both themes.
  - **Older tests changed, each because of the quote:**
    - the pairs in `search.spec.ts` and `watchlists.spec.ts`: 3 more while a workbench is shown;
    - "index" in the line, now in the title of Last (`chain.spec.ts`; and `ticket.spec.ts`, which the plan did not name and
      the first full run of the suite found);
    - the made-up chain answers the quote of its symbol (`madeup.ts`);
    - **not foreseen by the plan:** "the workbench subscribes no quotes" in `chain.spec.ts` and `shell.spec.ts` is now "the
      one of its symbol alone"; the line's one row at 800 by 560 in `chain.spec.ts` is two (38 px, now 66).
  - **Found and not built, for the coordinating session to place:** *a watchlist's row shows the two numbers of an index's
    quote as Bid and Ask* (SPX on the fake: 5,955.68 and 6,051.74 beside a last trade of 6,003.71). They are no prices
    (`market.proto`; note B, section 5), and the top line now says "—" for them. Proposed: the same dash in the rows of a list.
    - **Built 2026-12-27,** on Sonnet 5.6, in the page alone (WB-09). A list's row uses the line's two functions of
      `lib/topquote.ts`, `sideOf` and `receiptsOf`: an index has a dash for Bid and for Ask with the line's title, the
      row's accessible name says the same, and the row is judged live by its trade alone. A stock's row is as it was.
      Two tests in `e2e/topquote.spec.ts`, seen failing on the page of before in the three engines, 6 of 6; no older test
      changed. `topquote` 36, `watchlists` 144, `search` 54 and `a11y` 102 passed (load average 1.9 to 5.2);
      `make check` once: 2,575 backend tests and 753 of the frontend (2.9 before, 1.8 after).
    - **Not covered:** the row tells an index by its entry's kind, the broker's word at the search or the copy; the line
      by the instrument. An index stored as `equity` would still show the two numbers (note B: `/market-data/by-type` says
      `Equity` for SPX and RUT; what a watchlist states for them was not measured). Closing that needs the instrument's
      kind in the list's rows: the backend and the wire. The Status screen's quote list shows the two numbers as before.
      Not verified: nothing live; the rows were not looked at by eye.
  - **The suites, 2026-12-26 and 27, each with the load average before and after.**
    - **On the final page, 2026-12-27** (the tree's checksum the same before and after them): **the browser suite in full in
      one run, alone: 950 passed, 1 skipped by its own rule,** in 26.6 minutes (2.9 before, 3.5 after);
      **`make check` twice: 2,575 backend tests and 753 of the frontend each time** (3.5 and 1.6; 1.6 and 1.7). That is 36
      browser tests more than before the package (12 in the three engines) and 9 unit tests.
    - **`make properties` once, 2026-12-26: 46 passed** in 45.8 s (3.0 and 2.2). Not run again: no file of the backend was
      touched in the package.
    - **On the page of the first arrangement, 2026-12-26:** the browser suite in full 950 passed, 1 skipped (2.3 and 2.6),
      and `make check` twice (2.6 and 1.3; 1.3 and 1.7).
    - **The round before it:** `make check` passed (7.8 and 3.0), and the browser suite in full had 947 passed and 3 failed
      (2.2 and 3.2): one test in the three engines, the word "index" in the line (above). So the suite ran again whole.
    - **Beside other sessions' jobs** (a load of up to 120): a first run of the older specs was stopped and is void. Run again
      (5.8 before, 10.9 after): 629 of 630 passed, and one test of `a11y.spec.ts` ran into its 30 s in Firefox (its trace read:
      four slow scans, no wrong value). It passed in every full run.
  - **Looked at.** By the session: rounds of 90 pictures of the line and 18 of the whole window (SPX, T, AAPL, without the
    stream, without the backend; three engines, three sizes, light and dark). **Of the final page four joined pictures were
    read, each with the three engines and the five states: 1440 light, 1440 dark, 1024 dark and 800 light.** The others were
    taken and not read. Three rounds before were of the first arrangement. **By the owner on 2026-12-27,** on the look
    backend on the fake broker (in which browser was not asked): the first arrangement, the trial and the final one.
  - **Verified.** On the fake broker, in the three engines: the places of the figures and the buttons, the titles, what is
    muted and when, and the pairs, by the tests named above; the look of it by the pictures read.
  - **Not verified.** Nothing live. RUT: the API's stream sends it no price, so the line should show dashes with "No quote
    yet"; not tried, the fake has no such index. PRF-08 with the subscription added: not measured, proposed for the
    measurements of WP-1.9. Another system's fonts: the widths are macOS's.
  - **For the text of WP-1.9, on the live broker:** the quote of SPX, of an ETF and of a stock beside the platform's; RUT,
    which has no price, and VIX, whose quote has no prices; the change before the open and after the close, when the
    previous close turns to the new day; the title of Last while the price moves.

- From WP-1.9, part 1 (2026-12-28 and 30): the acceptance of R1 without a market. One session on Fable 5.2, planned in plan
  mode; the plan approved by the owner with two answers (a second Mac for the LAN and Safari; a copy of the comparison's list
  with a later date). **No code was changed and nothing was mended.** No live broker call. The record is
  `docs/acceptance/R1.md`, section 2; the rows are in `docs/measurements.md` under 2026-12-28 and 30.
  - **The suites, 2026-12-28, on `dfdc7ba`, one after the other** (load average before and after): `make check` passed, 2,575
    backend tests and 753 of the frontend (2.00 and 1.82); `make properties` passed, 46 (1.82 and 2.06); **the browser suite
    in full in one run, three engines: 956 passed, 1 skipped by its own rule,** none failed and none at a second try, 25.1
    minutes (1.97 and 2.38). 956 where WP-1.8Q had 950: the index row's two tests in three engines. No failure to read.
  - **The measurements, 2026-12-28, 01:32 to 02:36 local time, on an idle machine by the owner's word** (load 0.9 to 2.3),
    one after the other, nothing beside, nothing on port 8740; one run each:
    - PRF-01: the grid by the service median 3.6, p95 4.1, max 5.2 ms; by its route 27.2 ms at the most. Within 50 ms.
    - An evaluation by its size: 2.5 ms at 1, 100 and 1,000 units; 6.9 ms with a held leg of 1,000.
    - PRF-03: on the synthetic market a flush of 900 to 1,771 contracts 11.4, 18.9, 19.8 ms, no batch lost; on the
      recording `rh-20261127` 6.3, 6.9, 8.4 ms. Within 100 ms.
    - PRF-05 on a real surface, idle for the first time (`surface-20261130-0945`, ten minutes at its pace): in the worker
      SPY 338, 406, 510 ms and AMD 1,146, 1,451, 1,486 ms; on the loop the timer's lag 16.4 ms at the most. The run under
      load of 2026-12-01 had 657 and 1,965 ms at the median. Within.
    - PRF-08, headless: no late frame at 1440 by 900 in any engine; at 400 rows Chromium 3 standing still and 2
      scrolling, Firefox none, WebKit 120 of 1,796 and 60 of 884, as before.
    - PRF-02, headless, loopback: every step within 98 ms in the three engines, none missed.
    - Not live after a return: 0.770 to 0.781 s. The demand: 82, 130, 88, 349, 877 and 382 pairs; the first POP 0.30
      and 1.84 s; a new date 1.66 s. All as on 2026-12-14.
    - The CPU time of the three browser measurements, which record none: read from outside with `ps` every 5 s (the
      backend 1.2 %, 4.5 to 4.7 % and 2.5 % of a core).
  - **By the owner's hand, 2026-12-30, in Safari itself** (a backend on the fake broker on the machine's LAN address; a
    snippet of the session pasted into the console, tried in Playwright's WebKit first; the PRF-02 snippet makes its 20
    steps of each control by itself):
    - PRF-02 on the machine: every step within 67 ms. **PRF-02 on a LAN, Safari on a MacBook Pro over Wi-Fi: every step
      within 152 ms** (date 6, 9, 9; shift 32, 116, 116; range 32, 44, 44; a leg step 72, 152, 152). Within 200 ms.
    - **PRF-08 on the machine, 60 rows drawn: 5 late frames of 3,597 standing still, 148 of 1,608 while the owner
      scrolled** (p95 28, max 65 ms). Safari draws every 17 ms, so a frame of 33 ms is late there; the headless counts are
      of frames above 50 ms. How many of the 148 were above 50 ms was not counted; the inspector was open.
    - A backend of the owner listened on port 8740 just after each reading.
  - **OptionStrat at expiry, 2026-12-30, on the owner's word:** eight pages, read-only, no login. **8 of 8 structures agree,
    to the cent.** The list's expiration (2026-12-18) had passed and a test holds the list to it, so the tools were given
    a copy with 2027-01-15. No entry price of the list is on the half cent: that rule was not set against OptionStrat's.
  - **Differences found, none mended** (`docs/acceptance/R1.md`, 2.5, has each with how it was seen):
    - Safari's late frames while the chain is scrolled; PRF-08 was closed on headless figures.
    - Chromium's 3 late frames standing still at 400 rows, where every earlier run had none.
    - The timer's lag above 50 ms in the two runs on the synthetic market (58 and 103 ms), beside the fake market's own
      tick on the same loop (to 108 ms); the tools do not tell them apart. On the recordings 20.1 ms at the most.
    - The timer's median lag is 2.1 ms where November had 0.25 ms: the machine's, a bare timer shows the same.
    - The market-implied numbers of a curve add 4 to 6 ms more to an evaluation than on 2026-12-14 (20.2 ms for the
      largest ticket); the evaluation with a held leg 6.9 ms against 5.5; the recording's flush 6.3 ms against 4.1.
      All within their limits. Which package added the time was not looked for.
    - The comparison's list ages; the browser measurements record no CPU time; the package text of WP-1.9 names the fake
      broker's figures of WP-1.4D (126, 338 to 815, 0.5 and 2.9 s) where they are 130, 349 to 877, 0.30 and 1.84 s.
  - **Not done, with the reason:** `tools/timings.py chains` (three live calls); PRF-08 at 400 rows in Safari itself (the
    made-up chain exists under Playwright only); PRF-02 on the LAN in the headless engines (the tool is fixed to the
    loopback address); the model's step and the maximised table in Safari; the CPU time and the load at the moment of the
    readings by hand; a second run of anything; the surface on the other recordings.
  - **Decided 2026-12-30 (owner), every point as the session proposed it** (`docs/acceptance/R1.md`, 2.7; the
    requirements' rows): PRF-01, PRF-02, PRF-03 and PRF-05 are closed for R1; QA-03 is closed for R1, the suite's backend on
    the fake broker's synthetic market taken as meeting "in replay mode". PRF-08 stays as the owner closed it, with
    Safari's scroll taken up at the look of part 2 and a second reading that counts the frames above 50 ms with the
    inspector closed. WB-11 and QA-06 wait for part 2.
  - **Decided the same day, for packages of their own after R1, not placed in the plan yet** (the coordinating session
    places them): a list of the comparison that does not age (its expiration given when it runs); the CPU time recorded by
    the three browser measurements themselves; the timing tools telling the synthetic market's tick from the
    application's work in the timer's lag.
  - **For part 2:** the day's counts are compared with 130 pairs, 349 to 877, 0.30 s and 1.84 s; the day run's own
    record of the loop's lag on the live stream is the look at PRF-05 that part 1 could not give; PRF-08 in Safari while
    scrolling, on the live chain.
  - **Verified:** every figure above is measured and read from a kept log of the session or from the lines the owner
    pasted. **Not verified:** anything live or on real quotes but the two recordings; the cause of any difference; that
    the two long steps on the LAN were the Wi-Fi's (likely, not recorded).

- From WP-1.9, part 2 (2026-12-30): the acceptance of R1 on a trading day, the owner at the screen. One session on Fable
  5.2, planned in plan mode; the plan approved by the owner with three answers (the day is the day itself from 11:20 New
  York, the morning on a later day; the record holds relative terms only; another device is seen, the owner sets the
  listen address). **No code was changed and nothing was mended.** The record is `docs/acceptance/R1.md`, section 3; the
  rows are in `docs/measurements.md` under 2026-12-30, "WP-1.9, part 2"; the figures themselves and the pictures are in
  the git-ignored `tmp/r1-day/` (the worksheet there has every point as it came).
  - **How it was run.** The owner's backend as it ran until 12:02; the day run from 12:02:21 to 13:17:24 on the backend's
    own port (proposed in the plan and agreed for the day, not 8790: the windows stay, the restart is the test of the
    browser's connection, a second backend cannot start on the state file); the owner's backend again from 13:19:47 with
    its log kept, on a LAN address. The session saw no screen: the owner's word, 36 screenshots, the health document saved
    from a logged-in tab, four console snippets tried on the fake broker first, the state file read-only, the day run's
    files and the log.
  - **The stated checks, each on the owner's word, all read-only:** the day run (75 minutes, 2,211 pairs of its own, 2
    forced drops); the REST quote of RUT (192 requests, 3 token requests, a one-off script); the comparing check of the
    rank (4 requests, 2 token requests, a one-off script on the application's client). The scripts lay in the session's
    scratchpad and are not kept.
  - **Seen as written, on the live broker for the first time:** no mark of other data; the status bar and the Status
    screen; the rates as a curve; the time zones; "Backend lost" and the return without a login; two forced drops, back
    in under 2 s with a refill of 2,673 pairs in 2.6 s and no rate error; the lists, the search, the windows (19 points);
    "OI being collected", the day of the open interest, "b" on a value, "until HH:MM ET" and "closed" at the close; no
    error line and no 5xx in any log since 2026-12-28.
  - **Measured** (rows): the loop's lag on the live stream 15.9 ms at the most (the look at PRF-05 that part 1 left); the
    sweep of an SPXW expiration 3.2 to 6.9 s; the surface of a closed list of SPX 382 pairs, as on the fake; the first
    POP 509 ms on the page; PRF-08 in Safari itself with the inspector closed, on a second machine: no frame above 50 ms
    of 1,800 standing still or scrolling; over a mobile link the payoff's shift 306 ms at the most; the REST quote of RUT
    renewed every 5 s in the session and not after about 16:02.
  - **The comparisons** (six structures; OptionStrat and the platform read by the owner from their screens): the lines
    before expiry within 2 % for a spread and a condor; POP of the platform model within 1 point of the platform's on
    five structures, each with the stamp of the broker's IV figures, which were of the day itself (13:54 to 15:54); the
    margin of a short straddle $2 from the platform's; the open interest: 12 of 12 sampled contracts agree and a new
    expiration is zero in both, so the zeros of 2026-12-28 (1,463 of 3,544 by the daily copy) read as new weeklies and
    deep calls.
  - **The rank after 16:45:** the read was made at 16:45:02 (63 symbols, 62 rows written); the broker stated every kept
    figure unchanged at 16:49 and at 17:30 (63 of 63, rank and IV index). The read asked 63 where it asked 64: the list
    that held RUT was gone, so RUT has no row of the day (as built; the owner removed it on purpose for the day's tests,
    and it can be put back). SPLG's figures
    stand at the broker as stamped in 2025; why was not found.
  - **Nine differences, none mended, each for a package of its own** (`docs/acceptance/R1.md`, 3.6, has each with how
    it was seen): 1 a gap's length after a night without subscriptions reads as half a day; 2 the bound of 1,000 held
    pairs is passed in ordinary use; 3 the change budget of 8,000 a minute is reached, and a covered window asks
    everything again; 4 P50 of the platform model up to 7 points from the platform's; 5 the ticket's delta against the
    platform's, of opposite signs on a straddle; 6 a half dollar rounded two ways on one screen; 7 a calendar of puts
    loses more than its debit (the European formula); 8 from 16:00 to 16:15 a ticket is drawn without its option of the
    day; 9 the rows of a closed expiration grey in bands.
  - **Seen, to judge:** the quote token ends at about 07:42 New York every day whatever the backend's start, three
    minutes before the open interest's 07:45 (a fact for note B; not written there by this session); a click on a dash
    opens a leg; `S&P` shows an own symbol beside the refusal's sentence; a grid is asked about every 5 s while a ticket
    is shown, 3,189 in four hours; a later access token does not end an earlier one.
  - **The owner's wishes, for the coordinating session to place:** symbols and their names fetched ahead for the
    search; unlinked as a window's default; a session on where the subscription budget goes; the divider a little
    snappier; the sentence for a wrong symbol. **The owner's word on the replica:** it has been developed further
    outside this repository, and a new version is presented in a later session (to be ported again, as the rule of the
    platform mode has it).
  - **The handover: the morning sitting,** on a trading day that the owner names (the session's plan had 2026-12-31).
    Its points: an expiration with the OI column open over 07:45, with the stream's own drop at about 07:42 before it
    (a sweep under way at a drop was not seen); the top line before the open and the turn of the previous close; the
    grid's refusal before the open; the open, with a day-run window and a drop at 09:31 as a stated check; a third read
    of the comparing check before the open (2 requests), which says when a stamp moves; the platform's chain in Table
    mode for the delta near and beyond 90 days; the head of an AM-settled index expiration, its tooltip; SPLG beside the
    fund's present ticker on the platform. What else was not reached is in the record, 3.7.
  - **Decided 2026-12-31 (owner), every point as the session proposed it** ("Agreed with recommendations";
    `docs/acceptance/R1.md`, 3.8; the requirements' rows of WB-11, QA-06, PRF-05 and PRF-08): WB-11's tolerance is to
    the cent at expiry, and before it 2 % of the larger of maximum profit and loss with the IVs within half a point;
    WB-11 and QA-06 stay open until difference 7 is mended or decided as a stated limit; PRF-08 stays closed and PRF-05
    is confirmed on the live stream; **M3 is not reached:** the morning sitting and the differences stand between.
  - **For the coordinating session to place, as decided:** before M3, each a package of its own: difference 7 (the
    calendar's loss beyond its debit); difference 8 (a ticket without its option of the day between the settlement
    instant and the last trading instant); differences 2 and 3 with the hidden time (the feed's figures, with the
    owner's wish for a session on the subscription budget). After M3: differences 1, 4 (with the replica's new
    version), 5, 6 and 9. This session added no package to sections 2 and 4.
  - **The close:** `make properties` once, 46 passed (load 2.24 before, 2.32 after); the other suites are part 1's, on
    the same code. The diff of `backend`, `frontend`, `proto` and `config` against `dfdc7ba` is empty.
  - **Verified:** every figure above is measured by a tool, read from a file, or the owner's word, and the record says
    which. **Not verified:** the cause of any difference (each "Reading" in 3.6); on which machine Brave ran; the mobile
    link's latency; that the development machine was idle from 14:42 to 15:10 (it was not: another project's tests).

## 9. Starting a package in a fresh session

1. Read `CLAUDE.md`, then this plan's section for the package, then the documents it names
   under "Read first". Do not read the whole documentation set.
2. Check the status table and that the packages it depends on are done.
3. Work to the definition of done in section 1.
4. Before stopping: run `make properties` (definition of done, section 1), update the status
   table, `docs/measurements.md` and section 8, and say what was verified and what was not.

## 10. Coordinating the work

One session coordinates and builds nothing: it keeps this plan, and the packages are built in
sessions of their own. Written on 2026-12-08, when the coordination was handed to a fresh
session; it describes how the work was run until then, and the owner can change any of it.

**What the coordinating session does, on the owner's word:**

- **Says where the work stands.** From the status table (section 2), the commits since the last
  look and the newest blocks of section 8. The answer is a short table of the open items with
  the model for each, and one suggested next step with its reason.
- **Keeps the plan.** A new piece of work becomes a package in section 4 with a row in section
  2 and a place in the order; what the owner has not decided is written as a proposal. A
  decision is recorded with its date here or in the requirements. It commits its own edits when
  the owner says so.
- **Writes the starting prompt of a package.** Short, because `CLAUDE.md` and section 9 carry
  the rest: the package and the part; what to read; then numbered special instructions, each
  one something that the package text does not say and that went wrong before or would. It
  says the mode and suggests the model.
- **Reviews at a milestone** (so far: after WP-1.3, and after WP-1.5). The suites are run
  (`make check`, `make properties`, `make e2e`); reviewers read the code written since the last
  review, one per area, read-only, each told what is already known; the main findings are
  confirmed in the code before they are passed on. The findings go into section 8 and the fixes
  into a package of their own (WP-1.3R, WP-1.5R). Both reviews found faults that the packages'
  own tests could not show.

**What the starting prompts have held to:**

- Plan mode first, then the build in auto mode. A live broker call only as a stated check that
  the owner allows at that moment.
- The decisions that a package needs are put to the owner in its plan, each with a proposal.
- A fix begins with a test that fails for the reason found. Where the test tools hide a fault,
  the test gets what it needs to show it.
- One part a session. A screen is looked at by the session in the three engines and then by
  the owner before the part is closed.
- A session stays on its side: a frontend package does not change the backend without asking,
  and nothing is repaired in passing.
- The close: the suites twice, the status table, section 8, `docs/measurements.md`, what the
  next packages need to know, what was verified and what was not, and a commit offered and not
  made.
- The model by the cost of an error: Fable 5.2 for numerics, concurrency and anything several
  packages build on; Opus 5.5 for the screens and the studies; Sonnet 5.5 for small, fully
  specified work.

**Open on 2026-12-08, beside the packages of the status table:**

- **A backend session** that belongs to no package, cut in two on 2026-12-08 (owner, as the
  coordinating session proposed), since the live check of the open interest had not ended.
  - **The first half is done 2026-12-08:** the slope of a flat piece, the three texts that
    WP-1.6 could not show, a fit due when the stream comes back (section 8, "From the backend
    session, first half").
  - **The second half is done 2026-12-09:** the open interest's day from the live check (the
    rule of the day at 07:45 New York, a sweep that no contract answered), and the change
    budget (the sweeps' share, the faster refill after a return of the stream, its stated live
    check run by the owner on 2026-12-09), with the addendum to note B (section 8, "From the
    backend session, second half"). **Nothing of the backend session is left.** What it leaves
    for WP-1.8, WP-1.9 and R3 is in its two blocks.
- **The owner's wishes of 2026-12-07,** each for a session of its own and none a package yet:
  beta-weighted figures; the use of screen space; how the expected P/L is shown and named; the
  two models together on the screen. To be placed with the owner: in R1, or after it. **The use
  of screen space** was brainstormed and decided on 2026-12-11; its staged plan is in section 8
  (below). **Added 2026-12-11 (owner):** held positions, a session of their own ("+H" may
  change).
- **A third review** is due before WP-1.9, of the code since 2026-12-05 (WP-1.5R, WP-1.6 and
  what follows).
- **Not decided:** how the strikes of an index without a price are placed (RUT). **Not read:**
  the broker's API terms. **Open since the start:** the licence and the final name.
- The order as the last coordinating session would take it: the backend session (done
  2026-12-09); WP-1.6Z, which changes what a leg is, before WP-1.7 reads the legs (done
  2026-12-10); WP-1.7; WP-1.8; the review; WP-1.9. WP-1.4F beside any of them.
- **Found on 2026-12-10, and proposed before WP-1.7:** a small backend session for the CVaR of
  a line with a flat piece, which makes `make properties` fail (section 8, "From the
  coordinating session's check after WP-1.6Z"). **Done 2026-12-10, the backend fix session**
  (section 8, "From the backend fix session"; requirements, section 3): `make properties`
  passes again. What it leaves for WP-1.7 is in that package's text.
- **WP-1.7 was split on 2026-12-10, and a session on vertical space comes between its parts**
  (the owner, at the split): part A (the graph) is built and committed; the owner found vertical
  space the main challenge, likely of every screen, and asked for a fresh session that
  brainstorms first and then makes the changes. Its input: the owner's wish of 2026-12-07 ("the
  use of screen space"), the heights in section 8, "From WP-1.7, part A", and the screens as they
  are. Part B of WP-1.7 (the table, the maximised panel, PRF-02, the close) comes after it. The
  order as proposed now: the session on vertical space; WP-1.7, part B; WP-1.8; the review;
  WP-1.9. To be placed with the owner.
  - **The session on vertical space is done 2026-12-11** (section 8, "From the session on vertical
    space"; product definition 6.3, "Decided 2026-12-11"): the owner's decisions and a staged
    plan, nothing built. The owner asked for the plan to be placed by this coordinating session.
    Proposed: one package, working name WP-1.7S, in five stages (S1 the top line and the chain, S2
    the payoff's rows, S3 the ticket and the probabilities, S4 the pointer window, S5 tabs on a
    narrow right side), all before WP-1.7 part B, whose maximised panel builds on S3 and S4. It
    needs a row in section 2 and a place in section 4.
  - **Placed 2026-12-11 (owner: into the plan as a staged package):** WP-1.7S has its row in
    section 2, its text with the table of the stages in section 4 after WP-1.7, and its place in
    the order at the end of section 4. The order now: WP-1.7S (S1 and S2; S3; S4 and S5);
    WP-1.7, part B; WP-1.8; the review; WP-1.9. WP-1.4F beside any of them. Proposed with it and
    not decided: the three sessions, the fault of accessibility of more than four legs into S3,
    the open details of part A with the plan of S2, WP-1.8 not beside a stage (section 4,
    WP-1.7S).
  - **The base it starts from, run by the coordinating session on 2026-12-11** at the commit of
    the session on vertical space: `make check` passed (2,224 backend tests, 484 of the app; load
    average 1.4 at its start), and `make e2e` passed in full, 321 of 321 in the three engines in
    11.0 minutes (2.1 at its start, 2.9 at its end). That is the full run that part A of WP-1.7
    had not made after its last change. `make properties` was not run: nothing of the backend
    changed since it passed on 2026-12-10.


**Open on 2026-12-14, beside the packages of the status table.** Written by the coordinating
session after WP-1.7. The list of 2026-12-08 above is kept as it was written and is not carried
further; this one takes its place.

- **Done since 2026-12-08:** the backend session in two halves (2026-12-08 and 09), WP-1.6Z
  (2026-12-10), the backend fix session (2026-12-10), WP-1.7 in two parts (2026-12-10 and 13)
  with WP-1.7S between them (2026-12-11 to 13), and the idle connection kept 130 s (2026-12-12,
  the one change of the backend since the fix session). **Milestone M2 was reached on
  2026-12-13,** on the fake broker.
- **Open packages:** WP-1.8, WP-1.4F, WP-1.9.
- **The third review is due, and proposed now, at M2, before WP-1.8** (the coordinating session,
  2026-12-14; not decided). The order of 2026-12-08 has it after WP-1.8. The reasons: the code
  since the review of 2026-12-05 is 17,333 added lines of the backend, the app and the wire
  (counted with git from `50f4233`, generated code among them), against three or four packages
  before each of the two reviews so far; both reviews were held at a milestone; WP-1.8 builds on
  the top line, the connection of a window and the stores that this code changed; and the items
  below wait for it. WP-1.8 is small and would then be read with the fixes' package or at WP-1.9.
- **Left for the review by the sessions** (each in section 8 under its block):
  - the profit threshold of a very large ticket typed at a net price of 0 (`prob_profit`), the
    atom of two flat pieces a float apart and its note, and numpy's warnings as errors in the
    backend's tests (From the backend fix session);
  - the replica's simulation asked again at every edit, and Save's snapshot after an evaluation
    that failed (From WP-1.6Z);
  - the first probability of a newly chosen date, about 39 s for three of five dates, on the
    backend's side (From WP-1.7, part A and part B);
  - the canvas drawn again at every evaluation, and the panel asking 12 grids and 6 probabilities
    a minute also while collapsed (From WP-1.7, part B);
  - the status bar on two lines at 800 wide (From WP-1.7, part B);
  - Firefox's accessibility test of the made-up chain, which times out at a load of 4 to 8
    (From WP-1.7, part B).
- **Built and not decided by the owner** (product definition 6.3): the details of S3, of S4 and
  S5, and of part B of WP-1.7, among them the table's rows on round steps.
- **Open and small:** PRF-02's Table view maximised, measured with 7 date columns where it now
  has 12 to 21, to be measured again on the owner's word; a cheap symbol of the fake broker for a
  browser test of the table (a backend change; asked, not answered).
- **Sessions the owner wished, none a package:** the beta-weighted figures; how the expected P/L
  is shown and named; the two models together on the screen (2026-12-07); held positions
  (2026-12-11); the payoff's UX and behaviour, with finer steps of the range, of the IV shift
  and of the date, and the side button of the pointer window (2026-12-13). To be placed with the
  owner: in R1, or after it.
- **Not decided:** how the strikes of an index without a price are placed (RUT). **Not read:**
  the broker's API terms. **Open since the start:** the licence and the final name; SEC-06 on
  Linux.
- **The order as proposed now:** the review, with WP-1.4F beside it; the fixes' package; WP-1.8;
  WP-1.9.
- **The review was held on 2026-12-14** (section 8, "From the review of 2026-12-14"): five
  reviewers, the property tests three times more, the main findings confirmed. Each item of the
  list above has its verdict there. The fixes are proposed as WP-1.7R (section 4, with its row
  in section 2), in three parts by side. Nothing of it is decided, and no requirement was
  changed. What it puts to the owner is in the package's "Decide in its plan".
- **The review was held on 2026-12-14** (section 8, "From the review of 2026-12-14"; committed
  as `c997891`): five reviewers, nothing changed in the code, no fault of the architecture. Its
  fixes are proposed as WP-1.7R (section 4), in three parts by side. **Looked at by the
  coordinating session the same day:**
  - **The margin's stall is confirmed a third time** (computed, `group_requirement` on an SPX
    iron condor under the Tastytrade preset, load average 1.5): 50 units 0.03 s, 100 0.20 s, 200
    1.77 s. The reviewing session had 0.03, 0.20 and 1.83 s.
  - **`pricing/margin.py` is a port** of `backtester`'s `margin_model.py` at commit `0a296d2`,
    "the rules and their code unchanged" (PRC-03), and its header says "unit counts are tiny".
    A fix of the pairing changes the ported code, and the fault is the source's too. That
    repository is the owner's and is not changed from here: the plan of the fix says what it
    changes against the source, and the owner decides what the source gets.
  - **Decided 2026-12-14 (owner): WP-1.7R is a package, in the parts as suggested,** with part
    1 in two sessions, since it holds two kinds of work in files that do not overlap (section 4,
    the table of the parts; section 2). **Part 1a, the numbers:** the margin's pairing with its
    timing beside PRF-01, the threshold of a profit, one level over the whole line and its
    note, a level on the fit's first or last strike, the short strikes on balance, the expected
    P/L and the CVaR of a line with later legs, `units_of` with the limit as decided, numpy's
    warnings as errors. **Part 1b, the concurrency:** the surface's set judged by the values the
    last fit took, a batch that waits for the sweeps' share, the end of the fill after a return,
    `[interest] change_share` refused at the load.
  - **The next action:** part 1a, on Fable 5.2. The margin's stall is the one finding that takes the whole backend down, for every
    window, and it comes back after a restart while the ticket is in the state file. The order
    after it: part 1b; part 2 (the wire); part 3 (the page); WP-1.8; WP-1.9. WP-1.4F beside any
    of them.
- **Part 1a of WP-1.7R is done 2026-12-14** (section 8, "From WP-1.7R, part 1a"), and checked by
  the coordinating session the same day on the final tree (`a6c1712`): `make check` passed
  (2,267 backend tests, 528 of the app; load average 1.7 at its start), `make properties` passed
  three times more (44 tests; 1.9 to 1.7), and the margin of an iron condor under the Tastytrade
  preset takes under a millisecond at 1, 50, 100, 200 and 1,000 units with the requirement in
  proportion (computed; 1.77 s at 200 units before). `make e2e` was not run again. **The next
  action: part 1b.** **New and open, the owner's:** a session in `backtester` on the margin's
  pairing (`docs/notes/margin_pairing_for_backtester.md`), and after it a small one here in which
  the port names the new commit.
- **Part 1b of WP-1.7R is done 2026-12-14** (section 8, "From WP-1.7R, part 1b"), and checked by
  the coordinating session the same day on the final tree (`077ec36`): `make check` passed
  (2,284 backend tests, 528 of the app; load average 1.1 at its start); the tests of timing of
  the part (`test_surface_beside.py`, `test_feed_fill_end.py`, `test_surface_return.py`) passed
  five times of five, 16 tests each time, and the open interest's 26 once (load average 2.0 to
  1.5). `make properties` and `make e2e` were not run again.
- **Added to the plan by part 1b, and placed here (2026-12-14):** a small backend session that
  belongs to no package (decided by the owner the same day; its brief is in section 8, "From
  WP-1.7R, part 1b", "Found, not done"). Two things: a turn of the surface's timer that can
  come up to one turn late, to be mended; a return of the stream while a batch of the open
  interest that was sent waits for its answers, to be reproduced on the fake first, and carried
  to the forced drop of WP-1.9 if it cannot be. No wire and no page; it blocks no part.
  Suggested: Fable 5.2. As the backend sessions of 2026-12-08 it has no row in section 2.
- **The order as proposed now (the coordinating session, 2026-12-14; not decided):** part 2 of
  WP-1.7R, since part 3 waits for it and holds the faults a person sees (the payoff's kept
  answers, the limit, the line at expiry); then the small backend session, before part 3, so
  that the backend stands still while the page's browser tests are changed; part 3; WP-1.8;
  WP-1.9. WP-1.4F and the owner's session in `backtester` beside any of them.
- **Part 2 of WP-1.7R is done 2026-12-14, its details decided on 2026-12-15** (section 8, "From
  WP-1.7R, part 2"), and checked by the coordinating session on 2026-12-15 on the final tree
  (`2a57ca3`): `make check` passed (2,295 backend tests, 528 of the app; load average 1.9 at its
  start), `make properties` passed twice (46 tests; 1.4 to 2.4), and `make e2e` passed in full,
  399 of 399 in the three engines in 12.9 minutes (2.4 at its start, 3.4 at its end), with no
  file of the page changed but the generated ones. Not an idle machine.
- **Proposed 2026-12-15 by the coordinating session, not decided: part 3 of WP-1.7R in two
  sessions,** since it holds two screens whose files do not overlap, and each has its own look
  by the owner. **Part 3a, the payoff:** its store (an answer only while its question is wanted,
  the refusal that closes, what blocks the asking, a new snapshot, what mutes what, the date's
  line over its own prices, the collapsed panel as decided, unit tests of the store), the new
  fields of part 2 (`strikes`, `floored`, `gridBounds`, `estimated`), the axis at seven figures,
  Esc with a pinned window, maximised without a ticket, the information box, and the payoff's
  tests (`DATED_MS`, `RACE_MS`, `prf02.spec.ts`, the browser test with strikes on 5). **Part 3b,
  the ticket:** the limit, the price rounded in one place, the stock row's control and its mid,
  Save, a working ticket that is deleted elsewhere, and the 90 s of the accessibility test.
- **The order as proposed now (2026-12-15; not decided):** the small backend session (the timer's
  turn, a batch at a return), so that the backend stands still while the page's browser tests
  are changed; part 3a; part 3b; WP-1.8; WP-1.9. WP-1.4F and the owner's session in `backtester`
  beside any of them.
- **The small backend session is done 2026-12-15** (section 8, "From the small backend session"),
  both of its things built, and checked by the coordinating session the same day on the final
  tree (`3b3905b`): `make check` passed (2,299 backend tests, 528 of the app; load average 1.9 at
  its start); the surface's and the open interest's tests of timing (`test_surface_beside.py`,
  `test_surface_return.py`, `test_interest.py`) passed five times of five, 42 tests each time (load
  average 1.6 to 1.8). `make properties` and `make e2e` were not run again. **Nothing of the backend is open before
  part 3.** What it leaves for the forced drop of WP-1.9 is in its block: a batch sent to a
  session that has stalled, and what the rows of the open interest should say through a drop.
- **The next action as proposed (2026-12-15):** part 3a of WP-1.7R, the payoff, on Opus 5.5; then
  part 3b, the ticket. The cut of part 3 in two is still a proposal.
- **Decided 2026-12-15 (owner, by asking for the start of part 3a): part 3 of WP-1.7R in two
  sessions,** 3a the payoff and 3b the ticket, as proposed above. The table of the parts in
  section 4 has both.
- **Part 3a of WP-1.7R is done 2026-12-17** (section 8, "From WP-1.7R, part 3a"), looked at by
  the owner the same day, and checked by the coordinating session that evening on the final tree
  (`408250e`): `make check` passed (2,299 backend tests, 598 of the app; load average 1.5 at its
  start), and `make e2e` passed in full, 446 of 446 in the three engines in 13.3 minutes with one
  test skipped in Firefox as the part says (2.8 at its start, 3.2 at its end). `make properties`
  was not run: nothing of the backend changed since it passed on 2026-12-15. **The next action:
  part 3b, the ticket,** on Opus 5.5. It closes WP-1.7R. After it WP-1.8, then WP-1.9; WP-1.4F
  and the owner's session in `backtester` beside any of them.
- **For the owner's session on the payoff's UX** (wished 2026-12-13), found by part 3a and not
  repaired: the mark of the first of three strikes close together hidden behind the third; the
  pointer window's "IV unchanged" with shifts per expiration alone; a pointer that stays outside
  a range that narrowed past it.
- **WP-1.7R is done 2026-12-18, all five parts** (section 8, "From WP-1.7R, part 3b"), looked at
  by the owner the same day ("All works very well"), and checked by the coordinating session
  that evening (section 8, "From the coordinating session's check after WP-1.7R"): `make check`
  and `make properties` pass; `make e2e` had one failure of 513, a refusal in the console when a
  page leaves a symbol while its first grid is asked, which is no wrong figure and is proposed
  for WP-1.8.
- **WP-1.8 is next, and it is larger than its text said** (found 2026-12-18; section 4, WP-1.8):
  nothing of a watchlist or a symbol search exists, and no requirement says what the search is.
  **The next action as proposed, not decided:** a session on the scope of WP-1.8 that builds
  nothing, as the session on vertical space did: the owner's decisions, and a plan in parts for
  the coordinating session to place. Opus 5.5. Then its parts; then WP-1.9. WP-1.4F is wanted
  before WP-1.9 and can run beside any of them, as can the owner's session in `backtester`.
- **The scope of WP-1.8 was decided on 2026-12-19** (section 8, "From the session on the scope of
  WP-1.8"): twelve decisions of the owner, a live check of the broker's search and lists that
  the owner allowed, and a plan in five parts. Nothing was built, and no code changed since the
  suites of 2026-12-18. **Placed by the coordinating session the same day:** the row in section
  2, the table of the parts in section 4, the order at its end. The three parts proposed on
  2026-12-18 are overtaken, and so is the cause that the coordinating session wrote down for
  the refused grid (corrected in its block).
- **The order now:** WP-1.8, parts 1 to 5, in a row; then WP-1.9. WP-1.4F and the owner's session
  in `backtester` beside any of them. **The next action:** part 1 of WP-1.8, the broker's side, on
  Fable 5.2. Five sessions stand between today and the acceptance; the three decisions that were
  not as proposed (the copy of the broker's lists, the rank and the earnings date in a row, a
  screen of its own) are what made the package this size.
- **Part 1 of WP-1.8 is done 2026-12-19** (section 8, "From WP-1.8, part 1"), with the owner's
  run of the broker check the same day (32 of 32 answered), and checked by the coordinating
  session that evening (section 8, "From the coordinating session's check after WP-1.8, part
  1"): `make properties` passes; `make check` had one failure of 2,400 backend tests, a test of
  timing of the open interest that was 0.5 s of the virtual clock over its bound, 2 times in 12
  runs. **The next action:** part 2 of WP-1.8, the lists and the wire, on Fable 5.2. Two things
  it takes on beside its brief: that unstable test, and the chain's route, the one route with a
  symbol in its path, which part 1's decision 4 gives to part 2.
- **Part 2 of WP-1.8 is done 2026-12-20** (section 8, "From WP-1.8, part 2"), its sixteen details
  decided by the owner the same day, and checked by the coordinating session that morning on
  the final tree (`13effd6`): `make check` passed (2,476 backend tests, 620 of the app; load
  average 1.3 at its start, 6.1 at its end), `make properties` passed twice (46 tests), and
  `make e2e` passed in full, 512 of 513 with the one test skipped in Firefox by its own rule, in
  15.6 minutes (3.4 at its start, 8.7 at its end; not an idle machine). No 503 in the log of the
  suite's backends: the refused grid of 2026-12-18 did not show. The unstable test of the open
  interest is settled (the rig, not the code).
- **Two things that part 2 handed to the coordinating session, placed 2026-12-20 as one small
  backend session, part 2b of WP-1.8** (section 4, the table of the parts):
  - *The registry keeps "not found" for the day* (decided by the owner on 2026-12-20; "built
    with part 4", which is a session of the page, so the backend's lines come before it). Today
    an instrument that the broker does not know is read again at every showing of a list: the
    96 unknown names of the fake's "Long list" are 96 requests, 48 s at the client's rate. To
    weigh in its plan: a symbol that is listed during a day is not found until the next day or
    a restart.
  - *A look at the API tests' rig* (decided by the owner on 2026-12-20: nothing changed in part
    2, the coordinating session places a look). `tests/api/conftest.py` runs the surface's fits
    in the real process pool against the virtual clock, so a fit that takes real time is read
    as many seconds; part 2's test of 24 grids failed on it for 4 of SPX and passes with the
    fits in place. The same kind of fault as the unstable test's. No test fails on it today.
  - **Proposed, not decided: before part 3,** and not beside it. Part 3 is no session of the
    page alone: when the page has moved to the chain's new route it takes the old route out of
    the backend and runs `make gen`. And a rig that reads real time as virtual seconds is what
    made `make check` fail on 2026-12-19; three sessions of the page close on that suite.
- **The order as proposed now:** part 2b; part 3 (the windows); part 4 (the box's pop-up); part 5
  (the screen "Watchlists"); WP-1.9. WP-1.4F and the owner's session in `backtester` beside any
  of them.

**Open on 2026-12-20, beside the packages of the status table.** Written by the coordinating
session for the handover of the coordination to a fresh session. It takes the place of the list
of 2026-12-14 and of every note after it; they are kept as they were written and need not be
read.

- **Done since 2026-12-14:** the third review (2026-12-14); WP-1.7R, its five parts and a small
  backend session (2026-12-14 to 18); the session on the scope of WP-1.8 (2026-12-19); WP-1.8,
  parts 1, 2, 2b and 3 (2026-12-19 and 20). R1 has no fault open that a review or a check found
  and that is not placed below.
- **Open packages:** WP-1.8, parts 3b, 4 and 5 (a link by the ticket, added by the owner on
  2026-12-20; the box's pop-up; the screen "Watchlists"), each of the page on Opus 5.5, in that
  order as proposed; WP-1.4F (a study, beside anything, wanted before WP-1.9); WP-1.9.
- **The tree was checked on 2026-12-20 after part 2b (`b82d504`):** `make check` passed (2,486
  backend tests, 620 of the app; load average 1.5 at its start), `make properties` passed (46
  tests), and `make e2e` passed in full, 512 with the one test skipped in Firefox by its own
  rule, in 14.4 minutes (1.1 at its start, 2.8 at its end); no answer 503 in the log of the
  suite's backends.
- **Part 3 of WP-1.8 is done 2026-12-20** (section 8, "From WP-1.8, part 3"), looked at by the
  owner the same day. The coordinating session read its block and the list of its files and
  ran nothing again, on the owner's word (below): the part's own close on the final tree was
  `make check` twice, `make properties` once and `make e2e` three times in full, one of them
  with one failure in WebKit whose trace was lost and whose likely cause is the ticket's first
  row that wraps at 1024 by 600. Those are the part's figures.
- **The next action:** the brainstorm of part 3b, a session that builds nothing (section 4,
  WP-1.8, "Part 3b, as the coordinating session places it"). Then its plan is placed; then its
  build, part 4 and part 5.
- **After the handover, the same day (the fresh coordinating session): the brainstorm of part 3b
  is done** (`3e50c3c`; section 8, "From the brainstorm of WP-1.8, part 3b"), and its build is
  placed (section 4, WP-1.8, "The build of part 3b, as the coordinating session places it").
  **Decided by the owner on 2026-12-21:** the build before part 4; one session with a
  checkpoint, on Opus 5.5; a fourth review before WP-1.9. **The next action is now that
  build,** then part 4 and part 5, then the review (after part 5: decided 2026-12-23). The
  session read the brainstorm's blocks and the commit, looked for the files the brief names,
  and ran no suite: the brainstorm changed documents alone. One place of the brief names a
  value that the code does not have yet (the name's basis of 120 px; the code has 180 px).
- **Part 3b of WP-1.8 is done 2026-12-21** (`1b5a36b`; section 8, "From WP-1.8, part 3b, the
  build"), looked at by the owner the same day. The coordinating session read its block, the
  list of its 23 files and the backend's change (`analysis/tickets.py`), and ran nothing again:
  the part's close on the final tree was `make check` twice, `make properties` once and `make
  e2e` once in full (617 passed, 1 skipped by its own rule). Those are the part's figures. The
  counts agree with the tests added, counted with git: 3 of the backend, 24 of the app, and 8
  browser tests in three engines (the block's "1 test of the first row, and 8" counts the test
  that turned round among the new ones). `LoadMenu` is named nowhere in the app any more.
  - **To watch in part 4's runs:** four full runs of `make e2e` before the last had one failure
    each. Three were an older test of `windows.spec.ts`, "a click on a ticket in one window
    brings its symbol and its ticket to every window that follows", mended twice in the close.
    Its cause was read in a snapshot (a window that had just moved was centred a row away);
    alone it passed 40 times of 40, and after its second mend it has one full run, which
    passed. A failure of it is read in its trace first and not mended a third time in passing.
  - **The next action: part 4, the box's pop-up** (Opus 5.5), then part 5, then the review.
    Read in the code for its starting prompt: `PopupButton.svelte`, `LendTopLine.svelte` and
    `SymbolBox.svelte` are there; `QuoteList`, which the scope's brief lists under "Uses", is a
    store (`stores/quotes.svelte.ts`) that asks by symbols, not a component; the page has no
    call of the search yet and no subscription of a list by its id; "IVR —" stands in
    `Workbench.svelte` (`.rank`, 44 px, the width of "IVR 100", and a rank can be above 100).
- **Part 4 of WP-1.8 is done 2026-12-22** (`d3ea061`; section 8, "From WP-1.8, part 4"), looked at
  by the owner the same day. The coordinating session read its block and the list of its 19
  files, and ran nothing again: after the look's three changes the part ran `make check` twice
  and `make e2e` in full (677 passed, 1 skipped by its own rule, none run again), and nothing
  changed after. Those are the part's figures. The counts agree with the tests added, counted
  with git: 24 of the app, and 20 browser tests in three engines. The backend, the wire and
  the generated trees are untouched (the diff's list). The older test of `windows.spec.ts`
  that part 3b mended passed in every run of the part. **The owner has not seen the look's
  three changes** (the watchlist's button, the label "Watchlist:", the earnings date whole);
  the session saw them. They can be seen at part 5's look.
  - **The owner's two wishes at that look, placed as proposals (2026-12-22; not decided).**
    The owner's word was to record them and defer them to later sessions.
    - *The top line with the quote of the symbol* (Last, Chg %, Bid, Ask, IVR): a session of
      its own, with the room of the line put to the owner first, since about 30 px are spare at
      800 by 560. The chain's head has no bid, ask or previous close, so it needs a `quotes`
      subscription of the symbol on the page, or fields on the wire. Proposed: it joins the
      sessions the owner wished (the list of 2026-12-20, above), not part 5.
    - *A watchlist screen with columns to add, and sorting and filtering by them:* proposed
      for the same list. Part 5 builds the screen with the edits, as its brief says, and its
      plan says how the screen's rows would take more columns, a sort and a filter later; it
      builds none of them.
    - *Proposed for both, and for the five sessions wished before:* they are placed with the
      owner after the fourth review, when the size of its fixes is known, and before WP-1.9:
      which of them are in R1 and which after it.
  - **For WP-1.9, from part 4** (to gather with the rest): how the pause of 400 ms feels to type
    with; the search and a list's rows on a moving market; the days to an earnings date, which
    are counted from the data's day; a long own list that leaves the broker's group empty.
  - **The next action: part 5, the screen "Watchlists"** (Opus 5.5); it closes WP-1.8. Then the
    review. Read in the code for its starting prompt: the screens are named in
    `screens/registry.ts` and the addresses in `lib/route.ts`; `lib/api.ts` has no call of the
    lists' routes yet (it has `symbolSearch` and `symbolChoose`); `ListRows.svelte` is 532 px
    wide and has no edit.
- **Part 5 of WP-1.8 is done 2026-12-23, and with it the package** (`354cb22`; section 8, "From
  WP-1.8, part 5"), looked at by the owner the same day. The coordinating session read its
  block and the list of its 27 files, and ran nothing again: the part's close on the final tree
  was `make properties` once, `make check` twice and `make e2e` in full (758 passed, 1 skipped
  by its own rule, none run again). Those are the part's figures. The counts agree with the
  tests the block names (18 of the app; 27 browser tests in three engines, 25 of them in
  `watchlists.spec.ts`), computed from the block and not counted with git. No file of the
  backend, the wire or the generated trees is in the commit. The part found and mended a fault
  of part 4 (`ListRows` asked for its list anew at every message of `watchlists`). The block
  and the commit name Opus 5.6 as the model; the plan had suggested Opus 5.5.
- **Decided by the owner on 2026-12-23,** each as the coordinating session proposed it:
  1. *The fourth review is the next step,* now that WP-1.8 is whole: of the code since the
     review of 2026-12-14 (`df01812`), in a session of its own on Fable 5.2. Its fixes get a
     package of their own, sized by the review (WP-1.8R, as the packages of fixes before it
     were named).
  2. *WP-1.4F is a package,* on Opus 5.5, beside the review.
  3. *WP-1.9 runs on Fable 5.2.*
  4. *Into the package of the review's fixes,* beside what the review finds: the sentence of
     the pop-up and the screen that says the same twice; an edit of a list that still waits
     when the screen "Watchlists" is left, whose refusal is said nowhere (section 8, "From
     WP-1.8, part 5", "Found and not built"); and, as the package's one `make gen`, the OpenAPI
     text of `PUT /selection` ("From WP-1.8, part 3b, the build") and the comment of
     `ticket.proto` on the totals' Greeks (gamma is in shares for a dollar; "From WP-1.7R, part
     3b"). The held mark that a new leg at zero hides goes there too if the review confirms it
     as a fault.
  5. *WP-1.8Q, the symbol's quote in the top line, is in R1,* after the fixes and before WP-1.9
     (section 4).
  6. *After R1* (section 5): the watchlist's table (more columns, their choice and order,
     sorting, filtering; section 8, "From WP-1.8, part 5", with its four questions for the
     owner and the source of each column) and with it the beta-weighted figures; how the
     expected P/L is shown and named and the two models together on the screen, with R1b; held
     positions; the payoff's UX and behaviour; a revision for the delete of a list and for a
     copy that replaces one.
- **Still open after 2026-12-23:**
  - *The four details of the double click as built* (requirements, section 3, "WP-1.8, part 5",
    "As built with the double click, not decided"): to be decided as built once the owner has
    tried the double click, which the owner has not seen.
  - *A link from the box's pop-up to the screen "Watchlists":* into the package of fixes if the
    owner wants it; the owner has not said.
  - *The owner's own,* as on 2026-12-20, less the comment of `ticket.proto`: the strikes of an
    index without a price (RUT); the broker's API terms; the licence and the final name;
    SEC-06 on Linux; the session in `backtester`.
- **The order from here:** the fourth review, with WP-1.4F beside it; the package of its fixes;
  WP-1.8Q; then the coordinating session gathers what the packages left for the acceptance
  into the text of WP-1.9 (the list of 2026-12-20 above, and "For WP-1.9" of parts 3b, 4 and
  5); WP-1.9.
- **For the review, counted with git on 2026-12-23** (`df01812` to `354cb22`, generated code
  left out): 3,611 added lines in 35 files of `backend/src`, 9,962 in 77 files of
  `frontend/src` (its unit tests among them), 124 in the `.proto` files, 492 in the backend's
  tools; and of tests 5,166 added lines of the backend's and 4,813 of the browser suite. The
  generated trees have 2,566 more.
- **The fourth review is done 2026-12-23** (`c0712b7`, and the owner's decisions `eb71164`; section
  8, "From the review of 2026-12-23"), in a session of its own on Fable 5.2 with six
  reviewers. Its outcome, as its block says: no fault of the architecture, no rule of
  `CLAUDE.md` broken, WP-1.7R's fixes hold; 69 findings by the reviewers' count, 12 of a wrong
  or stale thing shown or an edit lost, 7 of a stall or a leak, 50 smaller; the held mark that
  a new leg hides judged a fault of the display. `make properties` three times, 46 passed each
  time; `make check` and `make e2e` were not run again, and nor did the coordinating session
  run them: the tree's code is still part 5's. **The owner decided seven points the same
  day,** the package in three sessions among them.
  - **Placed by the coordinating session on 2026-12-23:** WP-1.8R with a row in section 2 and
    its text in section 4. It read the block's head, the rules, the three areas of the backend,
    the held mark, what was found sound, what was not verified and the proposed package, and
    looked for the places that part 1 names (`Metrics.many`, the registry's `_ended`, `_kept`
    of the ticket service, `InPlace` of the API tests, `checked` of the lists, `TURN_S` of the
    sweep, `_floored`): all are there. **Not read yet: the three areas of the page** (reviewers
    D, E and F); they are read before the starting prompts of sessions 2 and 3. No finding was
    confirmed again by the coordinating session.
  - **The order of the sessions, 1, then 2, then 3:** proposed, and decided by the owner the same
    day.
  - **Decided by the owner on 2026-12-23, after the package was placed:** a link from the box's
    pop-up to the screen "Watchlists", built in session 2; and the four details of the double
    click, every one as built (requirements, section 3, "WP-1.8, part 5"). Both were open in
    the list of 2026-12-23 above. The owner had not tried the double click; the look of
    session 2 is on that screen and can take it in. **Nothing that the coordinating session
    proposed is open now;** what is left is the owner's own, and what the plans of the
    sessions to come put to the owner.
- **Session 1 of WP-1.8R is done 2026-12-23** (`fcaceea`, `211de30`; section 8, "From WP-1.8R,
  session 1"). The coordinating session read its block and the diff's list, and ran nothing
  again: the session's close was `make check` twice (2,533 backend tests and 710 of the
  frontend), `make properties` twice (46 each time) and `make e2e` in full (758 passed, 1
  skipped by its own rule, the counts of part 5). Those are the session's figures. Counted
  with git: 26 new test functions of the backend and none taken away (the session's 48 tests
  more count their parameters); no file of `frontend/src` outside the generated tree, and no
  browser test, is in the two commits. Its 17 proposals were taken by the owner as proposed.
  Sessions 2 and 3 were not started then (written 2026-12-23).
  - **Found by the coordinating session, read in the code:** the page does not send the choice
    that drops a kept "not found" where a person needs it (a linked window on the symbol that
    is shared already; an unlinked window always). Session 1's block had said that this was
    not looked at. Proposed for session 3, with the windows (section 4, WP-1.8R).
  - **To know for WP-1.9:** a chain that is opened behind 150 views of lists waited 74 s on the
    virtual clock after the fix (138 s before); nothing is decided for that wait, and what a
    chain waits behind one list of 100 new symbols was not measured.
  - **The next action: session 2 of WP-1.8R,** the page's lists with the link from the pop-up
    (Opus 5.5). Read for its starting prompt: the review's area F, and session 1's list of
    what the page can read now. WP-1.4F has not started; it can still run beside.
- **Session 2 of WP-1.8R is done 2026-12-24** (`d79dd52`; section 8, "From WP-1.8R, session 2"),
  looked at by the owner twice ("Now everything looks good"). The coordinating session read
  its block and the diff's list, and ran nothing again: the session's close on the final tree
  was `make check` twice (2,533 backend tests and 720 of the frontend) and the browser suite
  in full as three parts side by side (851 passed, 1 skipped by its own rule); `make
  properties` once, before the look's three changes, with no file of the backend touched.
  Those are the session's figures. The counts agree with the tests it names (10 of the app;
  31 browser tests in three engines). No file of the backend, the wire or the generated trees
  is in the commit. It ran on Opus 5.6; the plan had said Opus 5.5.
  - **What it found and did not build, placed as proposals (2026-12-25; not decided):** the way
    back that the page can undo, and a half-typed name or limit of the ticket, for session 3
    (section 4); a revision for the order of the lists, and the second of two broker lists of
    one name, after R1 with the lists' other points of the backend (section 5); "The broker's
    matches are missing" that stays for the same text, and the edits that a closed window
    drops, after R1.
- **WP-1.4F is done 2026-12-25** (`9adf562`, `ab228cf`; section 8, "From WP-1.4F"; note B, addendum of
  2026-12-25), on Opus 5.6. No code. Its stated live checks were run on the owner's word: one
  stream session of 60 s with 17 subscriptions and 7 REST requests, on a closed market. The
  coordinating session read the plan's block and not the addendum. **One half of a check is
  due on 2026-12-28 after 10:30 New York** (the stamps of the IV figures once more, 2
  requests), for the owner to allow.
  - **Its six proposals wait for the owner.** As the coordinating session would place them
    (2026-12-25; proposed):
    1. *The price of RUT from the REST quote:* the source as proposed. Built after R1, as a
       small package of the backend with one entry more on the allow-list; how often the quote
       is renewed is seen first, on the trading day of WP-1.9. It settles the owner's open
       point on the strikes of an index without a price.
    2. *The rules for the candle module:* carried to the planning of R2; nothing to decide now.
    3. *The broker's IV rank of each day, kept* (the owner's wish of 2026-12-25): a small
       package of the backend now, beside the page's sessions, since a day that is not kept is
       lost. Each figure is kept with the broker's own stamp: on 2026-12-24 the figures of 67
       of 70 documents were two sessions old. Which symbols, and where it is kept, in its plan.
    4. *Open interest* and 6. *the holds of the feed:* no change, as proposed.
    5. *A mark on a platform number whose broker figures are old:* decided after the check of
       2026-12-28; until then the comparison of WP-1.9 notes the stamp beside each number.
- **The next action: session 3 of WP-1.8R** (Fable 5.2): the windows, the workbench and the
  chain's mark, with the three things found since (section 4). Read for its starting prompt:
  the review's areas D and E. After it WP-1.8Q, the gathering of WP-1.9's text, WP-1.9.
- **Decided by the owner on 2026-12-25,** each as the coordinating session recommended it, put as
  eleven questions with the other way of each:
  1. *The price of RUT comes from the broker's REST quote* (`/market-data/by-type`, with one
     entry more on the allow-list, a GET). Not taken: a first ladder of a near expiration and
     the strike where the two mids cross.
  2. *It is built after R1* (section 5). How often the document is renewed in a session is
     looked at on the trading day of WP-1.9, as a stated check outside the application.
  3. *The four rules for the candle module* are inputs for the planning of R2 (section 5).
  4. *The broker's IV rank of each day is kept, now:* WP-1.8H (sections 2 and 4).
  5. *Its place:* right after session 3 of WP-1.8R where that ends before the close of
     2026-12-28, else before it; on Fable 5.2; which symbols in its plan.
  6. *Open interest and the holds of the feed:* no change.
  7. *A mark on a platform number whose broker figures are old:* decided after the check of
     2026-12-28.
  8. *The second half of the study's check is allowed:* on 2026-12-28 after 10:30 New York, 2
     read-only REST requests for the stamps of the IV figures of SPY, SPX and RUT; counts and
     stamps, no value. A short session runs it that day.
  9. *After R1* (section 5): a revision for the order of the lists; the second of two broker
     lists of one name; "The broker's matches are missing" that stays; the edits that a closed
     window drops.
  10. *The three things found since the review are in session 3 of WP-1.8R* (section 4): the
      choice that drops a kept "not found", `setParams`, a half-typed name or limit of the
      ticket. How each is mended is put to the owner in the session's plan.
  11. *Where session 3's checkpoint reads high,* the chain's mark with its look gets a session
      of its own.
- **Open after 2026-12-25:** the mark of decision 7, until the check of 2026-12-28; the owner's
  own, as before, less the strikes of an index without a price, which decision 1 settles.
- **The order from here:** session 3 of WP-1.8R; WP-1.8H (or first, by decision 5); the check of
  2026-12-28; WP-1.8Q; the gathering of WP-1.9's text, with the look at RUT's quote of
  decision 2; WP-1.9.
- **WP-1.8H is done 2026-12-25** (`bec38a9`; section 8, "From WP-1.8H"), on Fable 5.2, before
  session 3 of WP-1.8R, which has not started. The coordinating session read its block and
  the diff's list, and ran nothing again: the close on the final tree was `make check` twice
  (2,574 backend tests and 720 of the app), `make properties` twice (46 each time) and `make
  e2e` in full (851 passed, 1 skipped by its own rule). Those are the package's figures.
  Counted with git: 36 new test functions of the backend (the package's 41 tests more count
  their parameters). The backend alone: no file of the page, the wire or the generated trees
  is in the commit; `CLAUDE.md` has the command of `tools/rank_days.py`. Its ten proposals
  were taken by the owner as proposed.
  - **What it means for the owner, as the block says:** nothing is kept until a backend runs
    on the live broker with own lists of that source in its state file; the first read is at
    its start. The state file goes to schema 6 at the next start, and code of before refuses
    it. So the rank of 2026-12-28 is kept only if such a backend runs that day or before the
    broker stamps the next one. **Nothing of the application has run on the live broker with
    lists yet; whether it does before WP-1.9 is the owner's to decide.**
  - **An unstable test, found beside it, placed as a proposal (2026-12-25), taken by the owner and
    mended the same day** (`2c07d42`, a small session on Sonnet 5.6, in the test alone: fixed
    draws in its rig, `ShortDraws`; alone 100 of 100 passed, its file 10 of 10, `make check`
    once with 2,574 and 720 tests; the session's figures). As it was proposed:
    `tests/analysis/test_interest.py`,
    `test_a_stream_that_drops_again_and_again_does_not_hold_a_batch_past_its_turn`, of WP-1.8R,
    session 1: about 1 run in 30 fails (29 of 30 passed, twice), so about one `make check` in
    thirty is void. The cause was shown once by forcing it: the session's wait before a
    reconnect is a random draw that the rig does not seed, and a long draw ends the batch by
    the sweep's other rule, rightly. Proposed: the rig of that test gives its session fixed
    draws, so that the case it is about is the one that runs; not the other remedy, a test
    that allows either end, which would no longer show the 90 s. In a small session of the
    backend's tests alone, on Sonnet 5.5, before session 3 of WP-1.8R closes with its runs. It
    is one test's rig, and not the seed for the fake's reconnect that was decided against.
  - **For WP-1.9, from WP-1.8H:** on the trading day, `tools/rank_days.py` after 16:45 New York
    says what the first live read kept and at which hours the broker stamped the ranks.
  - **Decided by the owner on 2026-12-25, after WP-1.8H,** put as three questions:
    1. *A backend runs on the live broker with the owner's lists from Monday 2026-12-28,* so
       that the rank is kept: once a trading day after 16:45 New York is enough, and no window
       is needed once a list is there. It is the first run of the application on the live
       broker with lists, ahead of WP-1.9, read-only. What is seen to be odd on it is written
       down for WP-1.9 and not mended in passing.
    2. *The check of 2026-12-28 is made both ways* (not as recommended, which was the record
       alone): the stamps are read from the record (`tools/rank_days.py --symbol`), and the
       broker's metrics are read again and compared with what the record kept, since that may
       tell something new: whether a kept row is what the broker states later, and when a
       stamp moves. The owner's word: the 2 requests of the check can be more where it needs
       them. It stays a stated check: the session says its number of requests before it runs,
       and the owner allows it then. It prints stamps, counts and whether a figure is the
       same; no value goes into a file.
    3. *The two small points that WP-1.8H left open stay as they are until R3:* a symbol put on
       a list after the day's read waits for the next day's; a rank that a chain or a shown
       list reads outside the daily read is not written into the record.
  - **The next action:** session 3 of WP-1.8R. On 2026-12-28: the owner's live backend, and the
    check of decision 2 in a short session; then the mark of an old platform number is
    decided (decision 7 of 2026-12-25).
- **Session 3 of WP-1.8R is done 2026-12-25, and with it the package** (`962dd63`, closed after the
  owner's look in `a329fb4`; section 8, "From WP-1.8R, session 3"), on Fable 5.2, the chain's
  mark in the same session (the owner's `/context` at the checkpoint: 46 %). The owner's look:
  "Everything seems to be good on the look". The coordinating session read its block and the
  diff's list, and ran nothing again. The session's close on the final tree: `make check`
  twice (2,574 backend tests and 744 of the frontend), `make properties` once (46), PRF-08 and
  PRF-02 again, and the browser suite, which passed in two runs and not in one: 905 passed
  and 9 of `a11y.spec.ts` ran into their time limits beside a job of the owner's (load 9 to
  18), then `a11y.spec.ts` by itself, 96 passed. Those are the session's figures; the cause is
  the known one and is explained, so nothing was run again. The counts agree with the tests
  it names (24 of the app; 21 browser tests in three engines). No file of the backend, the
  wire or the generated trees is in the commits. **No single run of the whole browser suite
  has passed on this tree;** the close of WP-1.8Q runs it next.
  - **What it found and did not build, placed as proposals on 2026-12-25 and decided by the
    owner the same day, each as proposed:**
    1. *Two tests of WP-1.8H wait in real time for the state file's thread* and failed once each
       under load (`tests/api/test_ranks.py`: the whole read of fifty lists; a chain that does
       not wait for the daily read). And *the test control's `rest-fail` cannot be aimed at one
       request,* so the browser test of the kept "not found" waits until the broker's requests
       have stood for 1.5 s. Proposed: one small session of the backend's tests and its test
       tool, on Sonnet 5.5, before WP-1.8Q closes with its runs: the two tests wait for the
       store and not for the clock, with no bound widened; `rest-fail` takes a path, and that
       browser test uses it. Three sources of a void run fewer before the acceptance.
    2. *An unlinked window cannot drop a kept "not found"* (the owner's decision of the
       session: not there). It needs a request of the backend that drops the kept answers of a
       symbol, reads its chain again and sets nothing. Proposed: after R1 (section 5). Until
       then such a symbol opens in a linked window, or the next New York day; and whether the
       live broker ever answers 404 for a symbol it knows is looked at in WP-1.9.
    3. *The payoff's strike marks cut with many large legs:* to the session on the payoff's UX,
       after R1, which has "strikes close together" already.
    4. *A window that is closed or loaded anew drops the word of the workbench that was left:*
       after R1, with the same of the lists' edits.
  - **For WP-1.9, from session 3:** the block's list; and PRF-08 once more on an idle machine,
    where Chromium had 6 late frames of 1,794 at 400 rows while scrolling (0 and 2 in the rows
    before; one run, not looked into).
  - **The next action:** the small session of decision 1; then WP-1.8Q (Opus 5.5). On 2026-12-28 the owner's live backend and the comparing check.
- **The small session of decision 1 is done 2026-12-26** (`dbfc6f1`, on Sonnet 5.6; its lines stand in
  section 8, "From WP-1.8R, session 3", under the items it mended). The two tests of
  `tests/api/test_ranks.py` wait for each transaction of the state file (`store_in_step`);
  `rest-fail` takes a path (`Aimed`, in the tool alone), and the browser test of the kept "not
  found" aims its 404 at the chain's request; `brokerQuiet` is gone. No file under
  `backend/src` or `frontend/src` is in the commit (the diff's list, and the diff of the tool
  and the two tests read). Its figures: each of the two tests 100 of 100 alone and 100 of 100
  beside the browser suite; that browser test 20 of 20 in each engine; `make check` once,
  2,575 backend tests and 744 of the frontend; **and the whole browser suite in one run: 914
  passed, 1 skipped by its own rule** (load 3.0 to 3.1). That is the single run of the whole
  suite that the tree did not have after session 3.
  - **Seen by the coordinating session, 2026-12-26:** the tree is clean and holds `dbfc6f1`; no
    test process runs; the three test files that the two small sessions changed
    (`tests/api/test_ranks.py`, `tests/tools/test_e2e_backend.py`,
    `tests/analysis/test_interest.py`) passed once, 36 tests in 80 s (load average 1.07 before,
    0.94 after). Nothing else was run: the suites' figures are the session's.
  - **Found by that session and not changed, placed as a proposal and decided by the owner on
    2026-12-26, as proposed:** a third test
    of the file has the same fault,
    `test_the_lists_symbols_are_kept_at_the_time_of_day_with_no_window_open`: it fails with
    the state file's reads 20 ms slower, shown in the process only; it has not failed in a
    run. Proposed: the same fixture on it, one line, with 100 runs alone and beside a load,
    by the same small session taken up again or with the next work on the backend's tests.
    It does not hold up WP-1.8Q.
  - **WP-1.8Q can start.**
- **The third test is mended 2026-12-26** (`908cc3e`, on Sonnet 5.6: the fixture on it, one line; 100 of
  100 alone and 100 of 100 beside a load of 20 to 116; the session's figures). Its load run
  went beside WP-1.8Q's work; WP-1.8Q's block names the run that it stopped for it.
- **WP-1.8Q is done 2026-12-27** (`e0f4fa1`; the trial branch deleted, `a21139d`; section 8, "From
  WP-1.8Q"), on Opus 5.6, in the page alone, with a `quotes` subscription of the symbol. The
  owner's look changed the arrangement to two lines for all five figures, right-aligned
  ("This version is very good. Lets keep it."). WB-18 is new. The coordinating session read
  its block and the diff's list, and ran nothing again: on the final page the session ran
  the browser suite in full in one run, alone (950 passed, 1 skipped by its own rule) and
  `make check` twice (2,575 backend tests and 753 of the frontend); `make properties` once
  the day before, with no file of the backend touched. Those are the session's figures. The
  counts agree with the tests it names (9 of the app; 12 browser tests in three engines). No
  file of the backend, the wire or the generated trees is in the commits. The tree is clean
  and no test process runs (seen 2026-12-27).
  - **What it found and did not build, placed as a proposal on 2026-12-27 and decided by the
    owner the same day, as proposed:** a row
    of a watchlist shows the two numbers of an index's quote as Bid and Ask (SPX on the fake:
    5,955.68 and 6,051.74 beside a last trade of 6,003.71). They are no prices, and the top
    line says "—" for them since this package. Proposed: the same dash in a list's rows
    (`ListRows`, the pop-up's and the screen's), with its title, in a small session of the
    page before the owner's lists are looked at on the live broker; on Sonnet 5.5, since it
    is one rule that is written down.
  - **For WP-1.9, from WP-1.8Q:** the block's list; PRF-08 with the subscription added.
- **Every package before WP-1.9 is done** (2026-12-27): WP-1.8, the fourth review, WP-1.8R, WP-1.4F,
  WP-1.8H, WP-1.8Q. **Left before the acceptance:** the small session above; on 2026-12-28 the owner's backend on the live broker with lists, the comparing check and
  the decision on the mark of an old platform number; and the coordinating session's own
  work, the gathering of what the packages left into the text of WP-1.9 (section 4).
- **The text of WP-1.9 is gathered, 2026-12-27** (section 4, WP-1.9, "Gathered by the coordinating
  session"): what the packages since WP-1.4 left for the acceptance, each line with the block
  of section 8 it comes from, in the order of the work. Read for it: the 23 places of this
  plan that leave something for WP-1.9, and the blocks of WP-1.7, part B, and WP-1.8, part 1,
  which say it in other words. Nothing was added that no block says. **Proposed with it and
  decided by the owner the same day:** WP-1.9 in two parts and of the size L (it is M in the plan of 2026-11-22): part
  1 without a market (the suites, the measurements on an idle machine, OptionStrat at
  expiry), part 2 the trading day with the owner at the screen, and the record. The results
  of 2026-12-28 are added after that day. **Not looked for:** what the blocks before WP-1.4D
  left; the text of WP-1.9 as it was has what WP-0.9 and WP-1.5 carried.
- **The small session on an index's row is done 2026-12-27** (`3bb5fe4`, on Sonnet 5.6; its lines stand
  in section 8, "From WP-1.8Q", under "Found and not built"). In the page alone: a list's row
  uses the top line's two functions (`sideOf`, `receiptsOf` of `lib/topquote.ts`), so the
  rule is in one place (the diff read). Its figures: two new browser tests seen failing on
  the page of before in the three engines; `topquote`, `watchlists`, `search` and `a11y`
  passed in the three engines; `make check` once (2,575 and 753). The whole browser suite was
  not run after it; part 1 of WP-1.9 runs it.
  - **What it did not cover, for the look of 2026-12-28:** a row tells an index by its entry's
    kind, which is the broker's word at the search or the copy. An index that a list stores as
    `equity` would still show the two numbers. The live check of 2026-12-19 saw indexes stated
    as such among the entries of the owner's lists (section 8, "From the session on the scope
    of WP-1.8"), so it is not expected; the row of SPX in a copied list says it on the first
    look. Mending it otherwise needs the instrument's kind in the list's rows, the backend and
    the wire: not placed unless the look shows it. The Status screen's own quote list shows
    the two numbers as before; nothing is proposed for it.
  - **The commit before it** (`4886d65`, the coordinating session's) was made through a temporary
    index, since the small session had staged its own files in the shared index; its staging
    was put back and compared, the same before and after.
- **2026-12-28, the first day of the application on the live broker with lists** (the owner's run,
  decided 2026-12-25). The backend was started at 07:54 New York on the committed tree
  (`dfdc7ba`) and ran through the session. **How each thing is known:** the owner's word for
  the screens and the log; for the rest the coordinating session's own look at the process and
  a read-only look at the state file, with no call to the broker and none to the backend.
  - *The start:* the state file went from schema 4 to 6, with its copy made before
    (`state-v0004-…`). Memory 174 MiB a minute after the start, 338 MiB after 8 h 37 min; the
    bound is 1,024.
  - *The owner's word:* no error line in the backend's log through the day.
  - *The lists:* one list copied from the broker, 70 entries (61 stocks and ETFs, 7 futures, 2
    indexes), and a list "Test" made for RUT. **SPX, VIX and RUT are stored as indexes,** so
    the row's dash for Bid and Ask holds for them; what the small session of 2026-12-27 left
    open did not show.
  - *The open interest:* none stored until the owner showed the column at 16:26 New York; then
    2,998 contracts of several expirations in five minutes, under the day 2026-12-28, as the
    rule of 07:45 has it. 1,075 of them are zero: not judged; to be looked at against the
    platform in WP-1.9.
  - *The broker's IV rank (WP-1.8H), its first live read:* the read at the start found no list
    and wrote a read of 0 symbols. The read at 16:45 New York asked 64 symbols; 64 had a rank
    and 64 rows were written. 63 rows are of 2026-12-28, stamped between 15:46 and 15:57 New
    York, so 16:45 lay after every stamp of the day. **One row is of 2025-11-10** (SPLG): the
    broker's rank of that symbol was stamped last then, and the record keeps it under the day
    of its stamp, as built. Why the broker's figure is that old was not looked into.
  - *The stamps of the IV figures (the second half of WP-1.4F's check), read from the record:*
    SPY, SPX and RUT have a rank and an IV index stamped 2026-12-28, 15:55 to 15:57 New York.
    The figures are of the last session again; on 2026-12-24 they were two sessions old. The
    comparing check, which reads the broker once more, is still to run (decided 2026-12-25).
  - *Not seen by the coordinating session:* any screen, the status bar, the log itself, the
    stream. The owner made 6 tickets on 3 underlyings; what was odd on the screens is the
    owner's list for WP-1.9.
  - **Proposed on 2026-12-28 and decided by the owner, as proposed:** the mark on a platform
    number whose broker figures are old (decision 7 of 2026-12-25) waits until after R1
    (section 5): on an ordinary day the figures are of the
    last session, so the mark is for the days around a holiday, and each number states the
    time of its figures already.
- **Part 1 of WP-1.9 is done 2026-12-30** (`ea0a363`; section 8, "From WP-1.9, part 1";
  `docs/acceptance/R1.md`, section 2), on Fable 5.2. Documents alone are in the commit. The
  coordinating session read its block and ran nothing. Its figures, in short: the suites
  passed on `dfdc7ba` (2,575 and 753; 46; the browser suite in one run, 956 passed and 1
  skipped); PRF-01, PRF-02, PRF-03 and PRF-05 are within their limits, PRF-05 on a real surface
  on an idle machine for the first time; PRF-02 on a LAN in Safari within 152 ms, by the
  owner's hand; OptionStrat at expiry, 8 of 8 to the cent.
  - **Decided by the owner in that session (2026-12-30):** PRF-01, PRF-02, PRF-03, PRF-05 and
    QA-03 are closed for R1; PRF-08 stays as closed, with Safari's scroll taken up in part 2;
    WB-11 and QA-06 wait for part 2.
  - **Placed by the coordinating session, as that session asked:** its three packages of the
    tools for after R1 (section 5); and in the text of WP-1.9 the fake broker's figures as
    part 1 measured them, and what part 1 leaves for part 2.
  - **Differences that part 1 found and nobody looked into,** all within their limits
    (`docs/acceptance/R1.md`, 2.5): 4 to 6 ms more in an evaluation's market-implied numbers
    than on 2026-12-14, and smaller rises beside it; Chromium's 3 late frames standing still
    at 400 rows; Safari's late frames while scrolling. Not placed: part 2 looks at Safari on
    the live chain first.
  - **The live backend, seen 2026-12-29, 18:45 New York:** started anew about 15:00 New York that
    day and up since; the record of the rank has its second day (64 symbols asked, 64 with a
    rank, 63 rows written: the one stamp of 2025-11-10 is not written twice, as built).
  - **Still to run:** the comparing check of the rank (decided 2026-12-25). It is made in part 2
    after 16:45 New York, and no session of its own is started for it (proposed and decided
    2026-12-30, owner).
  - **The next action: part 2 of WP-1.9,** on a trading day that the owner names.
  - **The next action: session 1 of WP-1.8R** (Fable 5.2). WP-1.4F, a study that changes no code,
    can run beside it; it has not started.
  - **For WP-1.9:** the block's list "For the text of WP-1.9" joins what is to be gathered.
- **Where the coordination is handed over: here, after part 3 (proposed 2026-12-20; the owner
  decides).** The proposal of the morning was the close of WP-1.8, with three parts left. Part
  3b adds a brainstorm to place and a build to check, and its outcome may move part 4: that is
  more than this session should still take on, and a brainstorm whose plan is to be placed is a
  clean first job for a fresh one. Nothing is under way and nothing is known to this session
  alone.
- **Before WP-1.9, for the fresh coordinating session:**
  - *Gather what the packages left for the acceptance into the text of WP-1.9* (section 4). It
    stands in section 8 under "For WP-1.9" in these blocks: From WP-1.4D, part 2 (the pairs of a
    ticket), From WP-1.4G (IV and delta beyond 90 days), From WP-1.5, part 2 (the four figures to
    judge), From the backend session, second half (the day of the open interest; a forced
    drop), From WP-1.7, part B (PRF-02 on a LAN and in Safari, its CPU time), From the small
    backend session (the rows of the open interest through a drop; a session that has stalled),
    From WP-1.7R, parts 3a and 3b (the tries of a new date, "estimated", the floor, the auto
    range on a forward that jitters; mids on the half cent), From WP-1.8, part 1
    (`stops-trading-at` of an AM-settled index option read 17:00 the day before, where November
    saw 16:15 and 16:00; a rank above 100; a search while the market is open), From WP-1.8, parts
    2 and 2b (nothing of the lists was seen live), From WP-1.8, part 3 (a wrong symbol, the
    time of a choice, several windows through a trading day), and what parts 3b to 5 will add.
  - *A fourth review, proposed 2026-12-20 and **decided 2026-12-21 (owner):** before WP-1.9.
    Proposed with it and decided on 2026-12-23 (owner): after part 5, when the code of WP-1.8
    is whole, and its fixes in a package of their own, as after the reviews before it.* Of the code since the
    review of 2026-12-14
    (`df01812`), before the acceptance. On 2026-12-20, with parts 3 to 5 not yet built, it was
    9,891 added lines of the backend, the app and the wire (counted with git, generated code
    among them), 5,271 of them WP-1.8's. WP-1.7R's fixes each began with a failing test;
    WP-1.8's code is new and unread. The three reviews so far each found faults that the
    packages' tests could not show, and a trading day is better spent on what only a live
    market shows.
- **Left for after R1:** the list in section 8, "From WP-1.7R, part 3b", "What WP-1.7R as a whole
  leaves for after R1"; from WP-1.8 so far: futures in the topic `quotes` (decision 12 of the
  scope), the application's own IV rank (R3), the background sweep of marked symbols (R3), the
  health record of the lists and of a kept "not found", a seed for the fake's reconnect (decided:
  not seeded).
- **Sessions the owner wished, none a package** (to be placed with the owner, in R1 or after it):
  the beta-weighted figures; how the expected P/L is shown and named; the two models together on
  the screen (2026-12-07); held positions, with the held mark that a new leg at zero hides
  (2026-12-11); the payoff's UX and behaviour (2026-12-13), with what the parts found for it
  (section 8, "From WP-1.7R, part 3a" and "part 3b": finer steps, the pointer window's side
  button, three strikes close together, "IV unchanged", a pointer outside a narrowed range, a
  move in percent).
- **The owner's own:** a session in `backtester` on the margin's pairing
  (`docs/notes/margin_pairing_for_backtester.md`), and after it a small one here in which the
  port names the new commit; the comment of `ticket.proto` on the totals' Greeks (gamma is in
  shares for a dollar; found in WP-1.7R, part 3b, it waits for the owner's word); how the strikes
  of an index without a price are placed (RUT); the broker's API terms, not read; the licence
  and the final name; SEC-06 on Linux.
- **Known of the suites:** beside the owner's data job the accessibility tests of the browser
  suite run into their time limits (a load average above about 8): look at the load before a
  failure is called a fault, and never stop the job. The refused grid of 2026-12-18 is mended on
  both sides (parts 2 and 3). **One thing can still fail `make e2e` now and then:** the ticket's
  first row that wraps at 1024 by 600 (above, and section 4, WP-1.8); a click on a button of
  that row that does nothing, in WebKit or Firefox, is that.

**How the coordinating session has worked since 2026-12-08** (beside what the head of this
section says; the owner can change any of it):

- **After each part it checks before it proposes.** It reads the part's block in section 8 and
  the diff's list of files, then runs the suites itself on the final tree (`make check`, `make
  properties`, `make e2e`), in the background, each written to a file, with the load average.
  That found what the parts' own runs had not: the CVaR of a flat piece (2026-12-10), the
  refused grid (2026-12-18), the rig that read real time as virtual seconds (2026-12-19). A
  failure is read in its log and its trace before anything is run again, then repeated alone
  and in its file, and on the tree of before where that can tell. **Since 2026-12-20 (the
  owner's word, to save time): it does not run again what the part's own session has just run
  on the final tree,** unless there is doubt: a failure in the part's close that is not
  explained, a change after its runs, or a tree that moved since. It then says that the figures
  are the part's.
- **It says how each thing is known:** seen, computed, read, or the part's own figure. Its own
  reading of a cause was wrong twice (the route of `below`, 2026-12-10; the refused grid,
  2026-12-18): a cause that was read and not reproduced is written as such, the session that
  builds reproduces it first, and the correction stands where the error was written.
- **It looks into the code before it writes a starting prompt:** that the places the package text
  names exist, and that the text still holds. WP-1.8 was sized S and nothing of it existed.
  Where a package's scope is open, a session that builds nothing comes first (the vertical
  space, 2026-12-11; the scope of WP-1.8, 2026-12-19): it puts the decisions to the owner and
  writes a plan in parts, and the coordinating session places it.
- **A starting prompt** names the part, what to read and what not, what to build, then numbered
  instructions: what the plan puts to the owner; the failing test of each finding, with the
  reviewer's or the session's own case; what must not move (the reference market, the figures
  of the acceptance, the replica); a split point; what is not here; the shared working tree;
  the close with its runs and its documents. It says the mode and suggests the model.
- **It places what a session hands over** (a staged plan, a thing found and decided for later)
  as a row or a part in sections 2 and 4 and a note here, marked as proposed until the owner
  has said so. A part that finds work outside its side stops and writes it down; it does not
  build it.
- **It edits this plan alone, and commits its own hunks on the owner's word.** Other sessions
  commit around its uncommitted lines; before a commit it compares the diff with what it wrote.
