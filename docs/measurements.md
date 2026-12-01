# Measurements

Every timing or resource measurement of the project is recorded here (definition of done,
implementation plan section 1; QA-08). Results from the research notes stay in those notes.

## How to record

- One row per result: the date, the package, what was measured, the result and the method
  (script, data source, number of runs).
- Timings are taken on an idle machine and the load average (1, 5 and 15 minutes) is recorded
  with each one. The owner runs heavy data jobs on the development machine, and the chart
  prototype showed that load inflates results several times over (plan 3.7).
- Report the median, the 95th percentile and the maximum, and say whether the data was the
  synthetic market or a named local recording.
- Record the CPU time beside the wall time, and the machine (added 2026-11-27, QA-08). The product
  moves to a dedicated machine later, so the headroom is judged from the CPU time: the event loop is
  one thread, and its headroom is the share of one core it uses.
- A figure that was estimated, not measured, does not belong here. A headroom computed from a
  measured CPU time is marked "computed".

**The machine** of every row, unless the row says otherwise: the development machine, an Intel Core
i9-10850K at 3.6 GHz, 10 cores and 20 threads, 64 GB, macOS 15.7 (recorded 2026-11-27).

## Results

| Date | Package | What | Result | Load average | Method |
|---|---|---|---|---|---|
| 2026-11-23 | WP-0.4 | Live stream: recovery after a forced drop (the tool closes its own socket) | First data again 1.34 s after the close. All 8 subscriptions sent again after 1.85 s: 0.13 s to see the loss, 0.30 s reconnect wait (drawn below 1 s), 0.65 s to open and authorize, 0.77 s to send the subscriptions | 2.37, 1.75, 1.57 before; 1.51, 1.64, 1.54 after | `tools/stream_check.py`, production API, market closed (Sunday 18:55 New York). **One run**, so no median or percentile |
| 2026-11-23 | WP-0.4 | Live stream: from start to all subscriptions sent | 2.5 s: 0.8 s for the access token and the chain over REST, 1.0 s for the quote token and the handshake, 0.7 s to send 7 subscriptions | as above | Same run |
| 2026-11-23 | WP-0.4 | Live stream after the rework: opening, and recovery after a forced drop | From `connecting` to `connected`, with all six channels open: 1.15 s. After the drop: connected again, and empty, 1.64 s after the close; 8 subscriptions sent again by the tool at 1.65 s; first data 1.78 s after the close | 1.97, 11.89, 27.14 before; 2.17, 9.46, 24.68 after. The 5 and 15 minute figures show earlier load: not an idle machine | `tools/stream_check.py`, production API, Monday 16:28 New York (late session). **One run**, so no median or percentile |
| 2026-11-23 | WP-0.4 | Recording: size of the stream file, zstd against gzip. Sizes, not timings | 493 subscriptions, 10 minutes: the lines are 5,232,559 bytes. zstd with a frame every 3 s (as built, 201 frames): 760,065 bytes, 6.9 times smaller. zstd in one frame with a block flush every 3 s: 528,330, 9.9 times. zstd in one frame: 515,753, 10.1 times. gzip level 5 in one stream (part 1): 626,603, 8.4 times. **As built, the file is 1.21 times the size of gzip's** | 1.58, 2.49, 12.29 (sizes do not depend on it) | `tools/recording_size.py`: the fake broker through the feed on a virtual clock, Friday 2026-11-20 from 10:00 New York. Synthetic data; one run, and the data is the same on every run |
| 2026-11-23 | WP-0.4 | The same, smaller | 133 subscriptions, 3 minutes: lines 514,484 bytes. zstd in frames (61): 88,166, 5.8 times. Block flush: 62,771, 8.2 times. One frame: 60,119, 8.6 times. gzip level 5: 67,625, 7.6 times. As built, 1.30 times the size of gzip's | as above | `tools/recording_size.py --minutes 3 --strikes 10` |
| 2026-11-24 | WP-0.4 | Recording: the same sizes after the change to a block flush (decided 2026-11-24). Sizes, not timings | 493 subscriptions, 10 minutes, lines 5,232,559 bytes. As built now, one frame with a block flush every 3 s: 528,330 bytes, 9.9 times smaller, 0.84 of gzip's size. The other figures are those of the row of 2026-11-23: the data is the same | not taken (sizes do not depend on it) | `tools/recording_size.py`, one run. The tool computes each variant from the recorded lines, with a flush every 3 s of the data's time |
| 2026-11-27 | WP-0.8 | The built frontend (`npm run build`, Vite 8.3.6). Sizes, not timings | Script 181.74 kB (57.58 kB gzip), stylesheet 7.60 kB (2.35 kB gzip), page 0.39 kB. What the script is made of was not looked at | 24.42, 25.56, 21.20 (sizes do not depend on it) | Vite's own report of one build, 2026-11-27 01:30 local time |
| 2026-11-27 | WP-0.8 | The built frontend after the review: the font of prices and the choice of time zone. Sizes, not timings | Script 187.71 kB (59.71 kB gzip), stylesheet 8.21 kB (2.53 kB gzip), font file 21.16 kB (JetBrains Mono, Latin, regular), page 0.39 kB | 20.38, 22.80, 18.73 (sizes do not depend on it) | Vite's own report of one build, 2026-11-27 02:08 local time |
| 2026-11-27 | WP-0.9 | Live stream in regular hours, **rehearsal under load**: events and batches a second, for 2,008 pairs (SPY and SPX; Quote and Greeks of 1,000 options near the money: SPY 2026-11-27 and 2026-11-30, SPXW 2026-11-27). Counts, not timings | All events: median 471, p95 556, max 588 a second. Quote 454, 540, 576; Greeks 12, 17, 30; Trade 3.0. Batches: 7.9, 8.9, 9.3 a second. Each pair's quote comes at most every 0.5 s (the aggregation period) | 1-minute load median 14.2, p95 80.7, max 91.2; above 70 from 10:24 to 10:45 and 12:56 to 13:13 | `tools/live_day.py --until 13:30 --drops 11:00,12:30 --removal-at 11:30`, production API, the half day after Thanksgiving, 182 minutes from 10:01 to 12:59 New York; one run. A thin day: Monday's run is the measurement |
| 2026-11-27 | WP-0.9 | The same run: the reader, the event loop, IV per flush and the CPU. **Under load: not a measurement** | Wait of a batch from receipt to take: median 0.4, p95 1.9, max 16.7 ms (84,018 batches). Lag of a 100 ms timer: median 0.4, p95 2.3, max 248 ms (the maximum at 10:35, load 72). IV per flush (stand-in for MKT-04): median 214 contracts in 4.2 ms, p95 569 in 8.7 ms, max 876 contracts and 31.7 ms (20,205 flushes). CPU: median 1.7%, max 2.6% of one core. No batch lost by any reader | as above | Same run |
| 2026-11-27 | WP-0.9 | The same run: CPU per event, for the headroom. **Under load** | CPU time of the process per event, all its work included (decoding, the market state, IV per flush, the server): median 36, p95 50, max 67 µs. At the median one core takes about 28,000 events a second (computed), against at most 588 seen. The share of the event loop's thread alone was not recorded in this run | as above | Same run, `live_day.py --summary`; minutes with events (179 of 182) |
| 2026-11-27 | WP-0.9 | The same run: memory (PRF-09). Not a full day | Resident memory: median 143, p95 163, max 163 MB. Peak (the high-water mark): 157 MB at the start, 159 MB after a minute, 163 MB at the end. The bound is 1,024 MB | as above (memory does not depend on it) | `ps` and `getrusage` once a minute; 3.5 hours, not a day |
| 2026-11-27 | WP-0.9 | Live: two forced drops of the backend's session, with the manager filling it again (2,008 pairs) | 11:00: connected again 1.29 s after the close, first data 1.42 s, everything sent again 14.02 s. 12:30: 1.99 s, 2.12 s, 14.71 s. The refill is the manager's pace of 150 changes a second (2,008 / 150 = 13.4 s, computed) | 1-minute load about 20 at 11:00 and 25 at 12:30 | Same run; the tool closes the session's socket. Two runs, so no percentile |
| 2026-11-27 | WP-0.9 | Live stream in regular hours, the session alone: recovery after a forced drop | Connected again, and empty, 1.56 s after the close; 8 subscriptions sent again at 1.58 s; first data 1.70 s after the close | 17.46, 17.56, 18.52 before; 18.79, 18.06, 18.62 after | `tools/stream_check.py`, production API, 09:35 New York. One run |
| 2026-11-27 | WP-0.9 | The calendar: import and build in a fresh process, and its memory | Import of `s3t.refdata.calendar`: median 54, p95 64, max 64 ms. `load_calendar` with the import of the library: median 1,132, p95 1,225, max 1,225 ms. Peak memory 10 MB before; growth median 67, max 68 MB | 2.35, 7.40, 23.21 before; 2.99, 7.37, 23.01 after. Idle by the 1-minute figure; the 15-minute one still holds the load of the day | `tools/timings.py calendar`, 5 processes, 13:30 New York |
| 2026-11-27 | WP-0.9 | Parsing a live option chain on the event loop, against the 50 ms of PRF-05 | SPY, 12,726 contracts: median 5.3, p95 5.6, max 5.8 ms. SPX, 32,296 contracts (SPXW, SPXO, SPX): median 13.8, p95 14.3, max 15.2 ms | 2.99, 7.37, 23.01 before and after | `tools/timings.py chains`, one live read of each chain (3 requests), 20 parses each |
| 2026-11-27 | WP-0.9 | Capacity of the reader with IV per flush: a regular-hours recording replayed at multiples of its pace through the feed, the market state and the IV taker. Without the DXLink decoding | The recording: 488 pairs, 70,608 events in 603 s (117 a second). No batch lost at any multiple. 10 times: 1,135 events a second, 2% of a core; 100 times: 9,145, 6%; 300 times: 19,880, 12%; 1,000 times: 35,246, 19%; 10,000 times: 49,399, 24%. Above 300 times the replay does not keep its pace, so about 49,000 a second is the replay's limit, not the reader's. IV per flush: 160 contracts, median 2.6 ms, max 3.1 ms | 3.15, 7.33, 22.90 before; 2.65, 5.60, 20.08 after | `tools/timings.py reader rh-20261127`, a local recording of `tools/capture.py` (10 minutes from 09:40 New York, SPY and SPX, 40 strikes of one expiration). One run per multiple |
| 2026-11-27 | WP-0.9 | Recording: size of a regular-hours stream file. Sizes, not timings | 488 subscriptions, 10 minutes, 3,123 batches: 880,780 bytes in zstd; `rest.jsonl` 2.1 MB (the two chains) | 16.21, 16.83, 17.96 before (sizes do not depend on it) | `tools/capture.py rh-20261127 --symbols SPY,SPX --expirations 1 --strikes 40 --minutes 10`, production API |
| 2026-11-30 | WP-0.9 | **PRF-09, the 25-hour run:** the backend on the live broker without a restart, from Monday 08:45 to Tuesday 09:45 New York, with 2,211 pairs (SPY and SPX; Quote and Greeks of 1,100 options near the money: SPY 2026-11-30 and 2026-12-01, SPXW 2026-11-30, /ES EW 2026-11-30; the front /ES future). Memory | Peak resident memory (the high-water mark): 208.6 MB at the start, once the chains were read; 215.2 MB from 10:48 on Monday; **215.2 MB at the end, 23 hours later**. The bound of 1,024 MB was never near. The current memory from `ps` was 82 MB at the median: macOS compresses memory that is not in use | 1-minute load median 1.53, p95 22.1, max 28.4 over the run (memory does not depend on it) | `tools/day_run.sh`, then `tools/live_day.py --summary`, 1,515 minutes; one run |
| 2026-11-30 | WP-0.9 | The same run, the regular session of Monday on an idle machine: stream, reader, event loop, IV per flush, CPU | All events: median 500, p95 621, max 658 a second (quote 485, 606, 635; Greeks 13, 18, 26; trade 4.7). Wait of a batch from receipt to take: median 0.3, p95 0.9, max 7.7 ms (170,096 batches). Lag of a 100 ms timer: median 0.3, p95 1.3, max 7.9 ms. IV per flush (stand-in for MKT-04): median 272 contracts in 4.3 ms, p95 735 in 6.6 ms, max 1,039 contracts and 13.2 ms; its CPU time is the same at the median and the p95, and 12.4 ms at most. CPU of the process, all in the event loop's thread: median 1.24%, p95 1.6%, max 1.8% of one core | 337 of the 393 minutes from 09:30 to 16:00, those with a 1-minute load below 4: median 1.48, p95 2.12, max 3.96 | Same run, `--summary --from "2026-11-30 09:30" --to "2026-11-30 16:00" --load-below 4`. The 56 minutes left out had loads up to 27 (10:32 to 11:01, 12:23 to 12:47) |
| 2026-11-30 | WP-0.9 | The same: the headroom on this machine. **Computed** from the measured CPU time | The event loop's thread used 1.24% of a core at the median: about 80 times less than one core gives. The process used 24.6 µs of CPU per event at the median (p95 32 µs), all its work included: one core takes about 40,700 events a second at that cost, against at most 658 seen. Over the night (20:00 to 04:00) about 4 events a second came, and the process used 0.42% of a core: its own timers and flushes | as above | Same run. A headroom is a quotient of measured figures, not a run at that rate |
| 2026-11-30 | WP-0.9 | The same: the stream's losses and their recovery over 25 hours | Forced drops at 10:30 and 14:30: connected again 1.79 s and 2.03 s after the close, first data 1.93 s and 2.18 s, all 2,211 pairs sent again after 15.9 s and 16.1 s (the manager's pace of 150 a second: 14.7 s, computed). Three losses by the server, each connected again within 2.0 s (from the log): Monday 18:07, closed without a close frame; Tuesday 07:37, close code 1012 "Service Restart"; Tuesday 08:45, the quote token expired 24 hours after the start. No stall, no lost batch, no failure, no rate error | 1-minute load about 1.5 at the drops | Same run and its log |
| 2026-12-01 | WP-0.9 | The calendar, again, with CPU time | Import of `s3t.refdata.calendar`: median 53, max 55 ms; CPU the same. `load_calendar` with the import of the library: median 1,287, max 1,295 ms; CPU 1,285 and 1,294 ms, so all of it is computation. Peak memory 10 MB before; growth median 88, max 90 MB (67 MB on 2026-11-27; the cause was not looked at) | 2.30, 3.94, 7.34 before; 2.28, 3.91, 7.31 after | `tools/timings.py calendar`, 5 processes, 17:46 New York |
| 2026-12-01 | WP-0.9 | Parsing a live option chain, again, with CPU time, against the 50 ms of PRF-05 | SPY, 12,260 contracts: median 5.2, p95 6.1, max 6.3 ms. SPX, 31,604 contracts: median 13.0, p95 15.8, max 18.7 ms. The CPU time equals the wall time to 0.01 ms | 2.26, 3.88, 7.28 before and after | `tools/timings.py chains`, one live read of each chain (3 requests), 20 parses each |
| 2026-12-01 | WP-0.9 | Capacity of the reader with IV per flush, again, with CPU per event. Without the DXLink decoding | The recording `rh-20261127` (488 pairs, 117 events a second as recorded). No batch lost at any multiple. Events a second and CPU per event: 10 times 1,127 and 16.6 µs; 30 times 3,153 and 11.8 µs; 100 times 8,727 and 9.6 µs; 300 times 18,708 and 7.3 µs; 1,000 times 33,704 and 5.9 µs; 10,000 times 49,223 and 4.9 µs, at 24% of a core. The CPU per event falls with the pace because the flushes cost per time, not per event. IV per flush: 160 contracts, median 2.6 to 2.9 ms, max 5.2 ms | 2.26, 3.88, 7.28 before; 1.94, 3.19, 6.55 after | `tools/timings.py reader rh-20261127 --speeds 10,30,100,300,1000,10000`, one run per multiple |
| 2026-11-28 | WP-1.1 | PRF-05: a surface fit in the process pool, warm from the fit before, as the service runs it. Synthetic market, default settings, 2 workers | SPY (1,462 pairs, 28 slices, 17 with their own SVI): in the worker median 104, p95 109, max 110 ms; there and back as the event loop sees it 106, 110, 112 ms. SPX (1,946 pairs, 41 slices, 19 with SVI): 150, 223, 225 ms; there and back 152, 226, 227 ms. AAPL (590 pairs, 21 slices, 9 with SVI): 78, 80, 82 ms; there and back 79, 81, 83 ms. The worker's CPU time equals its wall time to the millisecond: a fit is one core for that long. All three at once on the 2 workers, a round: 185, 188, 191 ms. 273 tasks, none failed | 1.55, 2.71, 14.70 before; 1.79, 2.54, 13.75 after. Idle by the 1-minute figure; the 15-minute one still holds a data job that had ended. An `rclone` copy of the owner ran beside it at about 12% of a core | `tools/timings.py surface`, 04:56 New York; the fake's clock is Friday 2026-11-20 from 10:00 New York. 20 fits on demand per underlying, after the sets had filled and the synthetic market was stopped |
| 2026-11-28 | WP-1.1 | The same run: a fit per slice, and cold | Warm, the fit's time over its slices (median): 3.7 ms a slice for all three; over the slices with their own SVI 6.1 (SPY), 7.9 (SPX), 8.6 ms (AAPL). A whole surface cold, without the fit before (median of 3): SPY 178, SPX 283, AAPL 105 ms. One slice alone in a task of its own, cold, with its own SVI: SPY median 16.8, p95 19.1, max 19.1 ms (17 slices); SPX 17.0, 80.4, 80.4 ms (19); AAPL 13.1, 14.8, 14.8 ms (9). Without an SVI of its own: 2.0 ms, max 2.3 ms (45 slices) | as above | Same run. The cold fits take the inputs as the service gathers them |
| 2026-11-28 | WP-1.1 | The same run: the event loop (PRF-05: no block above 50 ms) | Steps of the service, per fit (median, p95, max). Quotes to inputs: SPY 1.6, 2.8, 3.2 ms; SPX 1.9, 2.2, 2.4; AAPL 0.9, 1.5, 1.8. The set chosen again: SPY 0.9, 1.2, 1.2 ms; SPX 1.1, 1.4, 1.5; AAPL 0.7, 0.9, 1.1. The feed's grant of the 3,998 pairs: 3.4, 5.0, 5.6 ms. The longest step since the watch began, the filling included: SPY 3.4, SPX 5.0, AAPL 2.6 ms. Lag of a 10 ms timer: with nothing running 0.24, 1.21, 2.27 ms; while the fits of one underlying ran, at most 0.25, 1.35, 2.12 ms (SPX); with all three at once 0.25, 1.42, 4.36 ms. The event loop's thread used 2.7 to 4.7% of a core while fits were asked for back to back. **The longest block seen is 5.6 ms** | as above | Same run. The steps are timed inside the service, the grant by 20 calls of `s3t.subs.budget.allocate`, the lag by a timer task. The synthetic market was stopped for all of it: its ticks are the fake's own work on the loop |
| 2026-11-28 | WP-1.1 | The same run: a worker process | What a worker of the backend imports for its first task, in a fresh process: median 455, p95 457, max 457 ms, all of it CPU; peak memory after it 61 MB (max 61). The first fit of the run with the start of a worker of this tool: 849 ms there and back (one observation). Peak memory of a worker of this tool after the fits: 90 MB; such a worker also imports the tool (requirements, section 3) | as above | Same run: 5 fresh processes for the import; `getrusage` in the workers at the end |
| 2026-11-28 | WP-1.1 | A one-off on real quotes: the 0DTE slice of SPXW fitted at every minute of two regular sessions (2026-11-17 and 2026-11-20), each fit warm from the minute before, in one process. Counts and timings; no price was kept | Per day 390 fits on every quoted strike (270 and 507 strikes): all 780 `ok` with their own SVI, the forward from parity in all; the butterfly check failed in 1; 9 quotes dropped as outliers in all. On the strikes the service would subscribe (46 and 59 at the median): 778 `ok`, and the first minute of each day `sparse`, which has no wings yet by the service's steps; the butterfly check failed in 6. **A fit took median 85 to 88, p95 104 to 110, max 186 ms, the same on both sets of strikes**: 5 times a synthetic slice. The solver stopped at its limit of 200 evaluations in 687 of 779 calls (counted on 2026-11-17) | 2.9, 3.3, 6.5 and 2.1, 2.8, 5.8 before; 2.4, 2.9, 5.9 and 2.5, 2.7, 5.1 after. Not idle: the 1-minute figure is 2 to 3 | A script outside the repository over the owner's streamer dumps, read as a stream: the latest quote of each contract at each minute from 09:31 to 16:00 New York, `fit_surface` on the one slice, the spot from the dump's minute candle, a flat rate of 4% |
| 2026-11-28 | WP-1.2 | PRF-03: the chain's flush on the synthetic market. Views of SPY (4 expirations) and SPX (5 SPXW expirations), each window 120 strikes, 2,160 contracts held, while the market moves every second; 120 s | Contracts computed per flush: median 300, p95 1,624, max 1,725 (138 flushes). A flush with contracts due: median 8.6, p95 14.2, max 15.8 ms. **The 53 flushes with 900 or more contracts: median 12.7, p95 15.3, max 15.8 ms**, 8.9 µs a contract at the median. CPU time equals wall time to the tenth of a millisecond: the flush is one core for that long | 1.86, 5.69, 10.14 before; 2.00, 4.31, 8.92 after. Idle by the 1-minute figure; the 5- and 15-minute ones still hold a data job of the owner that had ended at 15:02. An `rclone` copy ran beside it at about 15% of a core | `tools/timings.py chain --seconds 120 --runs 50`, 15:04 local time; the fake's clock is Friday 2026-11-20 from 10:00 New York. The flush is timed inside the service (`ChainService.timings`: the gathering of the inputs and the one call of the pricing core) |
| 2026-11-28 | WP-1.2 | The same run: the call alone and a whole flush | The pricing core's call on 1,000 held contracts: median 5.9, p95 7.2, max 7.5 ms (50 runs). A whole flush with all 2,160 contracts due: median 13.7, p95 17.0, max 18.0 ms (50 runs). CPU equals wall | as above | Same run, after the 120 s, with the market still moving |
| 2026-11-28 | WP-1.2 | The same run: what the views make, and the loop (PRF-05) | A view's part (480 to 600 rows; nearly every row changes with the spot): median 4.4, p95 6.7, max 8.7 ms; its wire message encoded: 2.1, 3.2, 5.3 ms. The wait of a batch from its receipt to its take by a reader of the feed: median 7.8, p95 13.7, max 18.0 ms (2,811 batches); no batch lost. **The longest step of the chain on the event loop is 18.0 ms**, against PRF-05's 50 ms. The lag of a 10 ms timer reached 209 ms: the synthetic market's own tick, timed in the same run at median 157, p95 167, max 202 ms a second with about 12,000 pairs, is the fake's work on the same loop and not the application's | as above | Same run. The parts are timed by wrapping the view's own method in the tool; the fake's tick by wrapping its `tick` |
| 2026-11-28 | WP-1.2 | PRF-03 on a local recording: the chain on the windows that `rh-20261127` holds (SPY and SPX, 40 strikes of one expiration each, 160 options), replayed through the whole backend | At its own pace (10 minutes, 1,051 flushes with contracts due): contracts per flush median 80, p95 137, max 160; a flush median 4.1, p95 6.5, max 9.4 ms; a view's part median 0.3, max 1.0 ms; the lag of a 10 ms timer median 0.25, p95 1.4, max 20.0 ms; no batch lost. At 10 times its pace (131 flushes): a flush median 4.7, p95 9.1, max 10.4 ms; timer lag max 14.8 ms. **1,000 rows of real quotes** (the 160 contracts repeated) in one call: median 6.3, p95 7.1, max 7.3 ms, as on synthetic quotes. A whole flush of the 160: median 4.2 ms, most of it the fixed cost of a flush (the forwards of every expiration, the gathering) | 1.92, 4.18, 8.79 before; 1.48, 1.84, 4.80 after | `tools/timings.py chain rh-20261127 --config ../config/s3t.toml --speeds 1,10`, 15:06 to 15:18 local time. The replay's clock stands at the time of each batch, so the wait of a batch is 0 by construction and is not a figure. Without the DXLink decoding, as every replay |
| 2026-11-28 | WP-1.3 | PRF-01: the P/L grid of a four-leg ticket, an iron condor of SPY, 200 prices by 60 dates (48,000 values), on the synthetic market while it moves | **By the service's call, the gathering of the legs' marks included: median 3.7, p95 5.0, max 5.7 ms** (200 runs), against the 50 ms allowed. Of it the pricing core's call alone: median 3.2, p95 4.2, max 4.8 ms. CPU time equals wall time to a hundredth of a millisecond: the grid is one core for that long | 1.51, 4.65, 9.35 before; 1.47, 3.72, 8.44 after. Idle by the 1-minute figure; the 5- and 15-minute ones still hold the owner's data jobs, which had ended | `tools/timings.py grid` (200 runs, 60 s), 18:44 local time; the fake's clock is Friday 2026-11-20, 10:00 New York. The backend's own composition on the fake broker, the ticket shown, its legs with own IVs |
| 2026-11-28 | WP-1.3 | The same run: the same grid by its route | `POST /api/tickets/{id}/grid` through the guard, the answer made into JSON (86,533 bytes): median 5.8, p95 8.4, max 22.8 ms (200 runs). No network is in it | as above | Same run; the request goes to the application in the same process (ASGI), with a session |
| 2026-11-28 | WP-1.3 | The same run: the largest grid a request may ask, against PRF-05's 50 ms on the event loop | 16 legs over two expirations, 200 prices by 37 dates (118,400 values; the bound is 120,000): median 8.3, p95 11.5, max 12.0 ms (40 runs); CPU equals wall. **Under load, not measurements** (three runs between 17:59 and 18:14, load average 15 to 17): the same 118,400 values took median 13.7, max 31.5 ms; 198,400 values median 32.1, p95 50.3, max 53.0 ms; 640,000 values median 84.3, max 120.6 ms. The loaded runs led to the bound | as above for the idle figures | Same tool. The loaded runs were made with `[ticket] grid_values` at 120,000, at 200,000, and before the bound existed |
| 2026-11-28 | WP-1.3 | The same run: the evaluation of a shown ticket, made again when a quote of a leg changes, and the event loop (PRF-05) | An iron condor (one expiration): median 0.60, p95 1.2, max 1.3 ms (34 evaluations in 30 s). A calendar of SPX (two expirations, the payoff scanned): median 0.98, p95 1.3, max 1.4 ms (35). **The longest step of the ticket service on the event loop is 12.0 ms**, the largest grid. The lag of a 10 ms timer: while the grids ran median 2.1, p95 9.8, max 30 ms; beside the evaluations median 0.2, p95 1.1, max 45 and 143 ms. The larger lags are not the ticket's: no step of it is that long, and the synthetic market's own tick runs on the same loop (timed at WP-1.2) | as above | Same run. `TicketService.evaluate_timings` and `grid_timings` are the service's own clocks. The fake's tick was not timed in this run |
| 2026-11-28 | WP-1.3R, part 1 | The chain's flush after the market state looks at the grant before every batch and every read (PRF-03, PRF-05), on the synthetic market: the run of WP-1.2 again, 2,160 contracts held, 120 s | The 53 flushes with 900 or more contracts: median 12.1, p95 14.8, max 15.3 ms; CPU equals wall. The wait of a batch from its receipt to its take by a reader: median 7.4, p95 12.8, max 21.5 ms (2,841 batches); no batch lost. A view's part: median 4.4, p95 6.2, max 7.9 ms. The lag of a 10 ms timer: max 209 ms, the fake's own tick as before (median 152 ms a second). **Against WP-1.2's run (12.7, 15.3, 15.8 ms a flush; 7.8, 13.7, 18.0 ms a wait): no cost that one run shows.** The longest wait is 3.5 ms above; one run each, so no conclusion from it | 2.27, 2.21, 1.98 before; 2.11, 2.15, 1.99 after. Not as idle as WP-1.2's run (1.86 before): this session's own test runs had ended a minute before | `tools/timings.py chain --seconds 120 --runs 50`, 21:54 local time, one run |
| 2026-11-28 | WP-1.3R, part 1 | `make check`, twice in a row (the package's definition of done). Counts and durations, not a performance figure | Both runs passed every step. Backend: 1,533 tests passed, none skipped, in 191.1 s and 191.0 s. Frontend: 73 tests in 10 files. Before the part: 1,501 backend tests, one of them failing on this machine | 2.67, 1.92, 1.71 before the first; 1.96, 2.13, 1.86 before the second; 2.32, 2.21, 1.96 after | `make check`, 21:45 and 21:49 local time |
| 2026-11-28 | WP-1.3R, part 1 | The faults of the review, as counts on the fake broker and the virtual clock, before and after each fix. Seen in the tests, not timings | A view of 600 pairs changed and changed back within a second on a closed market: 400 values missing after 120 s before, 0 after. A removal followed by a rate error, the pairs wanted again: 50 of 50 missing at the fake's server before, 0 after. The session's count after rate errors: 1,500 for 300 pairs held before, 300 after. A refused subscription message: 300 pairs counted as sent and the fill called complete before; after, 0 counted as held for certain, 1 refusal counted, the fill not complete | not a timing | The tests named in the plan, section 8: each was seen failing before its fix |
| 2026-11-28 | WP-1.3R, part 1 | The browser suite, once, after the market state's change | 51 of 51 passed in three browsers, 60 s | 2.08, 2.17, 1.95 before | `make e2e`, 21:53 local time, one run. The review asks for ten runs on an idle machine: that is part 3 |
| 2026-11-29 | WP-1.3R, part 2 | The chain's flush after part 2 (PRF-03, PRF-05), on the synthetic market: the run of WP-1.2 again, 2,160 contracts held, 120 s, made twice. The flush has one more input, which says whether an expiration's schedule holds a dividend, and theta has one more term | First run: the 55 flushes with 900 or more contracts: median 11.7, p95 13.7, max 15.4 ms; CPU equals wall. A whole flush with all 2,160 contracts due: median 13.9, p95 14.3, max 14.6 ms. The call alone on 1,000 contracts: median 6.1, p95 6.3, max 7.1 ms. The wait of a batch: median 7.9, p95 13.3, max 19.6 ms (2,888 batches); no batch lost. Second run: 53 flushes: 11.8, 14.1, 15.4 ms; a whole flush 13.9, 14.4, 14.5 ms; the call alone 5.9, 6.3, 7.3 ms; the wait 6.1, 11.4, 18.5 ms. **Against part 1's run (12.1, 14.8, 15.3 ms a flush): no cost that the runs show.** A view's part: median 4.3, p95 6.7 ms in both runs; **its maximum was 54.3 ms in the first run (one of 322 parts, above the 50 ms of PRF-05) and 8.6 ms in the second (312 parts)**. What that one part was is not known: the tool times a part and does not say which. The lag of a 10 ms timer: max 210 ms, the fake's own tick as before (median 151 and 154 ms a second) | 1.52, 1.61, 1.64 before and 1.59, 1.62, 1.64 after the first; 1.34, 1.57, 1.62 before and 1.49, 1.46, 1.56 after the second | `tools/timings.py chain --seconds 120 --runs 50`, 09:50 and 09:52 local time, two runs |
| 2026-11-29 | WP-1.3R, part 2 | PRF-01 after part 2: the grid and the evaluation of a ticket, as at WP-1.3. An evaluation now reads the smile's IV at the strike of every option leg, for a leg that has no mid | The grid of 48,000 values by the service: median 3.6, p95 4.0, max 6.9 ms (200 runs; WP-1.3: 3.7, 5.0, 5.7); the core's call alone 3.2, 3.7, 4.9 ms; by its route as JSON (86,551 bytes) 5.8, 7.2, 23.2 ms. The largest grid, 118,400 values: 8.2, 10.3, 11.2 ms (40 runs; WP-1.3: 8.3, 11.5, 12.0). An evaluation of an iron condor: median 0.72, p95 1.24, max 1.80 ms (36; WP-1.3: 0.60, 1.2, 1.3); of a calendar of SPX: 1.02, 1.31, 2.22 ms (34; WP-1.3: 0.98, 1.3, 1.4). CPU equals wall. No evaluation failed. The evaluation is about 0.1 ms dearer at the median; one run each, so no more is said | 1.49, 1.46, 1.56 before; 1.42, 1.46, 1.55 after | `tools/timings.py grid`, 09:55 local time, one run. None of its legs is estimated: the cost of a model value was not timed apart |
| 2026-11-29 | WP-1.3R, part 2 | `make check`, twice in a row (the package's definition of done), `make properties` and the browser suite. Counts and durations, not a performance figure | `make check`: both runs passed every step; backend 1,574 tests in 203.1 s and 200.2 s, none skipped; frontend 78 tests in 10 files. Before the part: 1,533 and 73. `make properties`: 27 property tests with new examples, all passed, 10.5 s, no falsifying input. `make e2e`: 51 of 51 in three browsers, 1.0 minute, once, after the status line changed and before the tests of every column were added (which change no screen) | `make check`: 1.47, 1.65, 1.64 before the first; 1.84, 1.79, 1.70 between; 1.30, 1.58, 1.63 after. `make properties`: 1.30, 1.58, 1.63 before; 1.39, 1.58, 1.63 after. `make e2e`: 1.93, 1.88, 1.64 before; 2.21, 1.97, 1.69 after | `make check` at 09:42 and 09:46 local time, `make properties` at 09:49, `make e2e` at 09:28 |
| 2026-11-29 | WP-1.3R, part 2 | The faults of the review that this part fixed, as figures on the fake broker and in made-up cases. Not timings | Theta against the slope in time of the ticket's grid, for a dividend that the forward implies and no schedule holds: a made-up case (spot 100, 60 days, implied PV 3.00) -0.0365 against -0.0152 dollars a day before, both -0.0152 after; AAPL of the synthetic market with the broker stating no dividend: -0.1495 against -0.1411 before. A smile that cannot meet its quotes (a frown): `ok` at an RMSE of 1.47 volatility points, now marked loose. The synthetic market's own smiles: 0.006 to 0.1 points for an own fit, 0.03 to 0.06 for the fallback (SPY, 28 slices, one fit). The fallback of a failed slice: 0.37 points beside the own fit at the money (one SPY expiration). A changed demand at the cap of changes: its reduction came after the wait of up to a minute, now within the gathering time of 0.05 s. The day run's tool on the synthetic market: 3 minutes, 2,211 pairs, the neutral state of the broker in every sample | not recorded for these: they are no timings | Tests of the part and three probes: `tests/pricing/test_chain.py`, `tests/analysis/test_ticket_service.py`, `tests/pricing/test_surface.py`, `tests/analysis/test_chain_service.py`, `tests/subs/test_feed.py`; `tools/live_day.py --fake --until +3` |
| 2026-11-29 | WP-1.3R, part 3 | The browser suite, ten full runs in a row (the review's item; plan, section 4, part 3, item 8). Counts, not a performance figure | **10 of 10 runs passed.** Each: 75 of 75 tests (25 tests in Chromium, Firefox and WebKit), 1.4 or 1.5 minutes. No test failed in any run; retries are off, so none was run twice. Before the part: 51 tests (17 in three browsers), 1.0 minute | 1-minute figure before each run: 1.62, 2.93, 4.17, 3.61, 2.91, 2.85, 3.64, 3.26, 2.71, 3.19; 3.91 after the last. 5 and 15 minutes: 1.79 and 1.77 before the first, 3.38 and 2.80 after the last. **Idle before the first run only:** from the second on the load is the suite's own (three backends and three browsers) | `make e2e` ten times, 11:10 to 11:25 local time, nothing else started meanwhile. One more run at 10:39, with the changed restart tests only: 51 of 51, 1.0 minute, load 1.42, 1.42, 1.41 |
| 2026-11-29 | WP-1.3R, part 3 | `make check`, twice in a row (the package's definition of done), and `make properties`. Counts and durations, not a performance figure | `make check`: both runs passed every step; backend 1,596 tests in 203.6 s and 203.3 s, none skipped; frontend 131 tests in 14 files; each run 3 min 52 s in all. Before the part: 1,574 and 78 tests. `make properties`: 27 property tests with new examples, all passed, 11.0 s, no falsifying input | `make check`: 3.01, 3.21, 2.75 before the first (right after the ten browser runs); 1.57, 2.34, 2.48 between; 1.84, 2.08, 2.32 after. `make properties`: 1.84, 2.08, 2.32 before; 1.79, 2.06, 2.31 after | `make check` at 11:25 and 11:29 local time, `make properties` at 11:33. Two comments were corrected after that (the configuration example and one docstring); `make check` passed a third time at 11:35 with the same counts, 203.8 s, load 1.59, 1.92, 2.23 before. **With the tool that reads OptionStrat added** (one backend test, 11 frontend tests, two configuration files of the frontend): `make check` twice in a row at 11:57 and 12:01, 1,597 backend tests in 202.7 s and 204.6 s, 142 frontend tests in 15 files, load 2.64, 2.12, 2.00 before the first, 1.79, 2.00, 1.98 between, 1.81, 1.90, 1.93 after; the browser suite once more at 12:05, 75 of 75, 1.5 minutes, load 1.67, 1.87, 1.92 before |
| 2026-11-29 | WP-1.3R, part 3 | The faults of the review that this part fixed, as counts before and after each fix. Seen in the tests, not timings | The status screen's requests to `/api/health` in 11 s after the login: 3 before, 1 after (Chromium before; three browsers after). A page that nobody touched, 49 hours after its login, with one reconnect at 47 hours: logged in before, at the login screen after (backend test and browser). A page that asked the health route every half hour: logged in at 48 hours before, refused after. The waits before a retry when the backend takes the connection and ends it with a `Bye`: 0.5, 0.5, 0.5 s before; 0.5, 1, 2 s after. A subscription that failed: never asked again on the same connection before; after 2, 4, 8, 16, 32, 60, 60 s after. The rows of a subscription that the backend ended: `live` before, `stale` after. Loads of the page when the backend serves another build: 1 before, 2 after | not recorded for these: they are no timings | `frontend/src/lib/connection.test.ts`, `live.test.ts`, `api.test.ts`; `backend/tests/api/test_login_routes.py`; `frontend/e2e/live.spec.ts`, `shell.spec.ts`, `session.spec.ts`. Each was seen failing on the code before its fix |
| 2026-11-29 | WP-1.4, part 1 | The simulation behind the platform replica's P50 and CVaR, in the process pool as the ticket service runs it (PRF-05), with invented inputs: wall time in a worker, by legs and by days to the expiration (weekday steps), at 100,000 paths. CPU equals wall in every row | One leg: 14 days (10 steps) median 50.1, max 56.1 ms; 45 days (33) 153.3, 158.1 ms; 400 days (286) 1,287, 1,302 ms. Four legs: 14 days 144.5, 147.7 ms; 45 days 453.8, 461.6 ms; 400 days 3,908, 3,924 ms. There and back through the pool adds under 1 ms. **The lag of a 10 ms timer on the event loop beside them: median 0.29, p95 1.92, max 2.25 ms** (5,724 turns), against the 50 ms of PRF-05 | 2.26, 20.84, 33.05 before; 2.26, 17.46, 30.95 after. The owner's data jobs had been paused some minutes before: the 1-minute figure is near idle, the others still show them | `tools/timings.py simulation --runs 10`, two workers, no broker and no market. 10 runs each, one after the other; with 10 runs the 95th percentile is the maximum. The first task of the pool, which starts a worker, is left out |
| 2026-11-29 | WP-1.4, part 1 | The same at 1,000 paths, the number the platform itself runs | One leg: 0.9, 2.7 and 21.5 ms at the median for 14, 45 and 400 days; four legs: 2.1, 6.5 and 55.0 ms; the maximum at most 1.9 ms above the median. There and back adds 0.4 to 0.6 ms | as above | Same run |
| 2026-11-29 | WP-1.4, part 1 | POP of the platform replica on the event loop, a closed form, 45 days | One leg: median 16.2, p95 18.6, max 134.8 microseconds. Four legs: 60.3, 70.9, 99.9 microseconds | as above | Same run, 2,000 calls each |
| 2026-11-29 | WP-1.4, part 1 | The port of the replica against `tt_replica.py` 0.1 and against what the platform showed, on the captures that `tt` holds (PRB-02, PRB-03). A fit, not a timing | **Equal to the replica to the last digit** on 165 POP values and 139 simulations, from the same seed. Against the screen: POP 132 of 139 within rounding (the captures whose IV of the expiration was read from the screen); P50 rms 2.01 points, 112 of 126 within 3; CVaR rms 13 %, 75 of 89 within 20 %; 19 of 19 values at the maximum loss within 3 dollars. The replica's own test at 50,000 paths states 77 of 89 for the CVaR | 1.80, 1.75, 1.74 (it does not depend on it) | `tests/pricing/test_tastytrade_replica.py -m captures -s`, 20,000 paths a simulation, 7 s. The captures stay in `tt`; nothing of them is kept here |
| 2026-11-29 | WP-1.4, part 1 | How often the broker renews its IV figures, counted from the stamps in the 173 market-metrics documents that `tt` holds. Counts, not a live measurement | 40 distinct stamps. Minutes of the hour: 16 to 28 (18 stamps) and 46 to 57 (22). Between successive stamps of a symbol and day: 30 minutes 6 times, 60 twice, 90, 120, 210 twice, 240. Every stamp on a weekday between 11:00 and 16:00 New York, also in documents read at a weekend. The IV index is a fraction in all 173 | not a timing | A one-off read of the documents where they lie: times and types only, no value kept. Note B, addendum "WP-1.4" |
| 2026-11-29 | WP-1.4, part 1 | The recording tool, tried on the synthetic market as a real process with the real pool: SPY and AAPL with wings up to 1,100 days and the Greeks of the same contracts, 2 minutes. Counts and sizes, not timings | Every set had its wings 30 s after the start. SPY: 28 expirations, 1,990 quote pairs (all 28 slices with their own SVI); AAPL: 21 expirations, 731 pairs (17 own, 4 sparse). With the Greeks 5,438 pairs asked and granted. The metrics read 5 times by the tool (every 30 s in the trial). 2,027 batches, nothing lost, recording complete: stream file 1.9 MB in zstd, `rest.jsonl` 0.5 MB | 1.74, 1.66, 1.61 before; 2.00, 1.73, 1.63 after | `tools/surface_record.py trial --fake --symbols SPY,AAPL --minutes 2 --greeks --metrics-minutes 0.5`, into a temporary directory. **Not the live broker:** real chains, the pair counts and a session beside the others are not tried |
| 2026-11-29 | WP-1.4, part 1 | `make check`, twice in a row (the package's definition of done), `make properties` and the browser suite. Counts and durations, not a performance figure | `make check`: both runs passed every step; backend 1,714 tests in 246.0 s and 245.4 s, none skipped for missing local data (the three tests on `tt`'s captures ran); frontend 142 tests in 15 files, which this part did not change. `make properties`: 29 property tests with new examples, all passed, 11.3 s. `make e2e`: 75 of 75 in three browsers, 1.4 minutes, one run | `make check`: 14.33, 50.84, 45.39 before the first and 2.31, 21.48, 33.42 after; 2.16, 17.18, 30.78 before the second and 2.22, 8.10, 22.84 after. `make properties`: 2.03, 7.86, 22.58 before, 1.95, 7.65, 22.34 after. `make e2e`: 1.95, 7.56, 22.22 before, 5.11, 7.29, 20.73 after | From 15:19 to 15:31 local time. The owner's data jobs ran until about 15:20 and were paused then. One whole backend suite before that took 833 s at a load of 15 to 77: the load, not the code |
| 2026-12-01 | WP-1.4, part 2 | The surface fit on real quotes of whole chains: the status of the slices | SPY: 2,856 of 2,856 `ok`, each with its own SVI. AMD: 1,824 `ok`, 160 `sparse` (two expirations, 8 to 30 days and beyond a year), 16 `fail` (one expiration of 2 to 7 days, 16 of its 80 fits); the 176 took the SSVI fallback. No slice was without a smile. 50 `ok` slice fits fail the butterfly check of the surface (SPY 38, AMD 12), all by g and none inside the fitted range; SPY's g is -0.0014 at the median and 9 of the 38 have more than 0.1 % of probability beyond the point; AMD's lie at 8 deviations. The calendar flag is set on 1,474 of SPY's and 1,234 of AMD's; inside the range both fits saw the smiles cross in 168 and 53 | 16 to 27 through the replays and the tables (the owner's jobs). The counts and distances do not hang on it | `tools/surface_study.py replay` of the three recordings `surface-20261130-0945`, `-1200` and `-1515` (SPY and AMD, quotes and trades, wings on every expiration) at 10 times their pace, a fit about every 50 s of recording, rates from the rate files, no batch lost; then `tables` on the kept fits. Fits made while a set was still filling are left out. 164 surfaces, 4,856 slice fits (SPY 2,856; AMD 2,000) |
| 2026-12-01 | WP-1.4, part 2 | The same: the RMSE of the own SVI to its fitted quotes, volatility points, by days to the settlement (median, p90, max) | SPY: 0 to 1 d 0.17, 0.44, 1.18; 2 to 7 d 0.12, 0.17, 0.24; 8 to 30 d 0.13, 0.15, 0.18; 31 to 90 d 0.12, 0.15, 0.17; 91 to 365 d 0.16, 0.23, 0.27; beyond 0.30, 0.61, 0.79; all 0.14, 0.27, 1.18. AMD: 0.84, 2.00, 4.06; 0.51, 0.86, 2.55; 0.46, 1.04, 2.43; 0.58, 0.82, 1.44; 0.36, 0.63, 1.09; 0.52, 0.70, 0.86; all 0.47, 0.81, 4.06. The fallback smiles of AMD: 1.30, 2.25, 6.19. **As a share of the at-the-money IV (median, p90): SPY 0.77 %, 1.38 %; AMD 0.67 %, 1.10 %.** Quotes whose smile price lies inside the bid and the ask: SPY 27 % at the median slice (1.7 half spreads from the mid), AMD 100 % (0.26 half spreads). The tool's own RMSE, from the quotes again, equals the fit's where no quote was dropped | as above | Same run |
| 2026-12-01 | WP-1.4, part 2 | The same: loose slices, and the solver at its limit of 200 evaluations (own SVI) | Loose at 1.0 volatility point: SPY 0.1 %, AMD 5.0 % (37.5 % of its 0 to 1 d), the fallback smiles 81.8 %. At 0.5: SPY 3.4 %, AMD 46.4 %. **At 2.5 % of the at-the-money IV: SPY 3.0 % (all beyond a year: 16.7 % of them), AMD 0.4 %, the fallback smiles 15.3 %.** At the limit: SPY 4.4 % (0 to 1 d 25.0 %, 2 to 7 d 23.2 %, beyond 30 days none), AMD 18.4 % (0 to 1 d 50.0 %, 31 to 90 d 57.2 %) | as above | Same run |
| 2026-12-01 | WP-1.4, part 2 | The same: the fallback (SSVI at the surface's shape, theta from the slice's own quotes) against the own SVI, on the same quotes | RMSE at the median: SPY 0.79 against 0.14, AMD 0.88 against 0.48; worst at 0 to 1 d (1.91 against 0.17; 5.05 against 0.96). The fallback closer than the own fit: SPY 0.0 % of 2,856, AMD 0.9 % of 1,824; of AMD's 91 loose at 1.0 point 5.5 %. Largest difference in P(below) over the fitted range, points (median, p99): SPY 1.7, 5.7; AMD 0.5, 1.7. Read as a smile at a distance: a fallback 2.5 to 5 % of the at-the-money IV from the quotes is 1.4 points off on SPY (p99 2.7), 0.6 on AMD (p99 2.2) | as above | Same run and a one-off on the kept fits. The shape is the one fitted with the slice among the others, which flatters the fallback a little |
| 2026-12-01 | WP-1.4, part 2 | The same: the parity forwards (medians by days to the settlement) | Every forward came from parity. Pairs used of offered: SPY 11 or 12 of 12; AMD 10 of 12 to 30 days, 5 of 6 to 90, 4 of 4 beyond (the minimum is 3). Residual, bp of the forward: SPY 0.1 (0 to 1 d), 0.5 (8 to 30 d), 3.9 (91 to 365 d), 21.6 (beyond); AMD 1.0, 4.2, 5.4, 7.9. Basis to the model forward, bp: SPY -0.4, 0.3, -1.7, -17.3; AMD -0.3, 0.1, -7.9, -70.2. Slope of the per-strike forwards, bp per 1 % of strike: SPY 0.0, -0.6, -3.5, -8.9; AMD -0.3, -0.2, -0.6, -2.6. The forward of the pair nearest the money alone, against the fitted one: SPY 0.4 bp, AMD 3.1 bp. Scatter of the basis from fit to fit, bp: SPY 0.4 to 1.4, AMD 1.9 to 7.8, which moves P(below the forward) by 0.31 (SPY 0 to 1 d) to 0.02 points and 0.40 to 0.04 (computed from the density). SPY's dividend flag is set on 1,090 of 1,932 slice fits | as above | Same run. The nearest pair and the slope are the tool's own readings of the quotes |
| 2026-12-01 | WP-1.4, part 2 | The same: the strikes the fit saw, and the probability outside them | Fitted range in at-the-money deviations (median): SPY -2.95 to 1.50, AMD -2.28 to 1.90. Probability below and above it (median; p99): SPY 3.1 %, 8.2 % and 1.9 %, 5.7 %; AMD 4.2 %, 19.1 % and 1.5 %, 27.4 %. At least 5 % below the range: 7.4 % of SPY's slice fits, 42.5 % of AMD's (all of its beyond a year). Quotes beyond the range (below 0.02 delta, not fitted) against the extrapolated smile, smile price over the mid (median of the slices): SPY calls 0.65, AMD puts 0.91, AMD calls 0.96; SPY has almost no put quotes beyond (the set ends at 3 deviations) | as above | Same run |
| 2026-12-01 | WP-1.4, part 2 | The same on the set the application asked by default until now (wings to 90 days) | Every slice beyond 90 days is `sparse` on 12 strikes and takes the fallback: 80 to 95 % of its probability lies outside the fitted strikes. Against the same slice with wings, largest difference in P(below) over the range the wings fit saw (median; max), points: SPY 91 to 365 d 3.7; 4.7, beyond 1.7; 3.8. AMD 1.0; 2.3 and 2.2; 4.1. Option quotes in the set at 90 and at 1,100 days: SPY 1,636 and 2,338; AMD 1,143 and 1,728 (24 for an expiration without wings, about 72 with them) | as above, to 27 | The replays again with `--max-dte 90`, and a one-off that pairs the two runs by time |
| 2026-12-01 | WP-1.4, part 2 | The same: the fit run to 2,000 evaluations, and to 60, against the limit of 200, on every third kept surface (56) | To 2,000: no status changed; largest difference in P(below), points: SPY 0.08, AMD 0.73 (p99 0.19); a surface takes 3.4 times (SPY) and 1.7 times (AMD) as long at the median. To 60: no status changed; SPY 0.26, AMD 0.37 at most; AMD's surface 1,667 to 1,076 ms at the median, SPY's 691 to 598 | 13 to 20 | `tools/surface_study.py tables --every 3 --against max_nfev=2000` and `=60`, the fits in 5 or 6 processes of their own |
| 2026-12-01 | WP-1.4, part 2 | **Not a measurement: the machine was loaded.** A whole real surface in the process pool, as the service fits it, warm, against PRF-05: ten minutes of the 09:45 recording at its own pace, default settings but wings on every expiration | In the worker: SPY (34 slices) median 657, p95 800, max 822 ms; AMD (25 slices) 1,965, 2,740, 2,807 ms (79 ms a slice against SPY's 19). On the event loop: quotes to inputs 31.9 ms at most, the set chosen again 35.5 ms; the lag of a 10 ms timer median 0.49, p95 2.31, max 40.4 ms (56,687 turns). Under the 50 ms of PRF-05, under load | 20.19, 19.33, 19.82 before; 21.55, 18.54, 19.13 after | `tools/surface_study.py replay surface-20261130-0945 --speed 1 --refresh 30 --minutes 10`, two workers. To be taken again on an idle machine |
| 2026-12-01 | WP-1.4, part 2 | The platform model's P(below a price) at an expiration (the replica's `pop` of one long put) less the fitted smile's, on every fourth kept surface (674 SPY and 523 AMD slice fits) | Largest over the fitted strikes, points (median; max): SPY 13.3; 15.4, AMD 4.9; 8.5. At the forward: +12.1 and +4.2. Where the smile says 16 %: +7.1 and +1.7. The broker's IV of the expiration less the fitted at-the-money IV: 3.6 and 4.5 volatility points at the median | as above | A one-off on the kept fits with the metrics of the recordings; the IV of the last read before each fit |
| 2026-12-01 | WP-1.4, part 2 | What the market-implied numbers add to one evaluation of a shown ticket on the event loop (PRF-05): the same ticket on the same context, evaluated without them and with them. Synthetic market | An iron condor (11 numbers): 0.56 ms without, 2.41 ms with at the median; they add median 1.84, p95 2.08, max 2.32 ms. The largest ticket, 16 legs (21 numbers): 2.24 and 16.84 ms; they add 14.48, 16.10, 16.83 ms. A calendar of SPX (9 numbers; its line has about 700 points): 0.90 and 16.34 ms; they add 15.41, 16.88, 17.82 ms. CPU equals wall. **All under the 50 ms of PRF-05: they stay on the event loop** | 1.94, 1.73, 1.66 before; 1.90, 1.76, 1.68 after | `tools/timings.py grid --runs 100 --seconds 30`: `evaluate` called twice a run on the context of the shown ticket, once the surface has its first fit |
| 2026-12-01 | WP-1.4, part 2 | The same run: the probability below a price over a grid's prices and dates (PRB-15), by the service, on the event loop | 200 prices by 60 dates, every column valued, market-implied: median 24.2, p95 25.8, max 26.8 ms; CPU the same. The platform model at the expiration (200 prices, one date): median 3.1, max 3.8 ms. The grid of PRF-01 in the same run: median 3.5, p95 4.9, max 8.5 ms by the service (it was 3.7, 5.0, 5.7). The lag of a 10 ms timer while these ran: median 2.1, p95 16.0, max 46.9 ms; beside the evaluations that follow 62.5 and 162.0 ms at most, as on 2026-11-28 (45 and 143 ms), when the fake market's own tick on the same loop was named as the cause | as above | Same run; `TicketService.below_timings` is the service's own clock |
| 2026-12-01 | WP-1.4, part 2 | The surface service on the synthetic market with wings on every expiration, the default since this part (PRF-05) | SPY 1,990 pairs (28 slices, all with an own SVI), SPX 3,155 (41), AAPL 733 (21; 4 sparse); the feed grants 5,878 of 10,000. On the loop: quotes to inputs 4.3 ms at most (SPX), the set chosen again 1.9 ms, the feed's grant 8.7 ms; the longest step since the watch began 7.8 ms; the lag of a 10 ms timer 4.6 ms at most | 1.58, 1.70, 1.66 before; 1.49, 1.63, 1.63 after | `tools/timings.py surface --runs 10` |
| 2026-12-01 | WP-1.4, part 2 | The market-implied sums on the 4,856 slices fitted to the recorded quotes: a short put struck where the smile has 16 % below it, entered at the smile's own value | Its expected P/L is nothing: at most 1e-12 of the premium on every slice. POP 86.3 % at the median (86.8 at most). CVaR at 5 %: 12.2 premiums at the median. Of that tail 66.9 % lie beyond the fitted strikes at the median, all of it at the 90th percentile. No piece of probability below -0.01 % | not timed | A one-off on the kept fits of the study |
| 2026-12-01 | WP-1.4, part 2 | `make check` twice, `make properties` and `make e2e` (the package's definition of done) | `make check`: 1,868 backend tests in 273 and 276 s, 142 frontend tests, types, the generated code and the licences, both times without a failure and without a skip. `make properties`: 31 tests with new examples in 12.7 s, no failing input found. `make e2e`: 75 of 75 in three browsers, 1.5 minutes | 1.67, 1.74, 1.70 before the second check; 1.88, 1.82, 1.75 after it; 1.42, 1.70, 1.69 at the properties; 2.78, 2.12, 1.87 after the browser suite | The targets as they are. The backend suite grew by 154 tests and about 30 s since part 1 (1,714 tests in 246 s): the study tool's test records the fake broker twice, and the default set with wings on every expiration makes the tests on the synthetic market fit more |

WP-0.1 has no performance requirement and took no timings.

WP-0.2 has no performance requirement and took no timings. The throughput of IV inversion is
measured with the stream reader at WP-0.9 (plan, section 7). The pricing agreement figures of
WP-0.2 are accuracy results, not timings. They are in the tests:
`tests/pricing/test_reference.py` and `test_greeks_mpmath.py`.

WP-0.3 has no performance requirement and took no timings. Its live check of the REST client
was a capability check, not a timing. The results are in note B, addendum "WP-0.3". The
machine was not idle at the time. The load averages (1, 5 and 15 minutes) were 76.74, 61.66
and 36.12 just before the run, and 66.88, 70.82 and 52.68 just after it. No timing would have
been valid. The fake-broker tests run on a fake clock and measure nothing.

WP-0.5 has no performance requirement and took no timings. The reading of the chains and the
ingest of events were not timed. The counts of quotes it used are in note B, addendum
"WP-0.5" (counts, not timings). The two live checks of the instrument model were capability
checks of 13 requests each: 2026-11-23, 18:03 New York, with load averages 1.85, 1.93 and 8.45
before and 1.74, 1.90 and 8.32 after; and 2026-11-24, 05:48 New York, with 2.12, 1.62 and 1.63
before and 2.25, 1.67 and 1.64 after. The market tests run on a virtual clock and measure
nothing.

WP-0.6 has no performance requirement and took no timings. Importing `exchange-calendars` and
building the calendar took more than a second while the machine was loaded (load averages above 14).
That is not a measurement. The time and the memory are measured at WP-0.9 on an idle machine. The
live check of the rate download was a capability check of one run: six requests to FRED, all
answered, 2026-11-24, 17:40 New York, with load averages 6.40, 7.43 and 23.65 before and 5.72, 7.25
and 23.40 after. It took 10.3 s, of which 5 s are the pauses between the requests; the network and
the load decide the rest. Two requests of `curl` a few minutes later failed (note B, addendum
"WP-0.6"). The files had 35,714 to 36,756 bytes. The refresh tests run on a virtual
clock and measure nothing.

Since WP-0.6 the fake broker has holidays, and the larger of the two size runs above gives slightly
other bytes: 5,241,114 for the lines (5,232,559 before) and 529,325 as built (528,330 before). The
ratios to one decimal are the same. The smaller run gives the same bytes as before (both run
again 2026-11-25).

WP-0.7 has no performance requirement and took no timings. SEC-06 (M) is recorded here for macOS:
the backend ran as an ordinary process of an ordinary user (not root, no container) on macOS 15.7.4,
2026-11-25, 03:28 to 03:29 local time, on the fake broker. It listened on the one configured address
(`lsof`), answered the login, the health route and the page, refused a second instance, had no
connection to another machine after a minute, and ended on SIGTERM with exit status 0 and its state
file closed. The resident memory after that minute was 200 MB (`ps`): one look, not a measurement.
Load averages (1, 5 and 15 minutes): 18.13, 19.13 and 21.46 before, 16.85, 18.60 and 21.08 after, so
nothing here is a timing. **Linux was not run.** The same run is a test
(`tests/api/test_server.py`), with a WebSocket open at the end. The topic tests run on a virtual clock
and measure nothing. The browser suite (`make e2e`) passed in Chromium, Firefox and WebKit the same
night under the same load.

WP-0.8 has no performance requirement and took no timings. The size of the built frontend is the row
above. The browser suite took 37 s to 52 s for its 27 and, at the end, 30 tests, with load averages
from 11.8 to 26.4: run times of a loaded machine, not measurements. Through the suite
the app's reconnect after a restart of the backend with 3 s away took 5.6 s (Chromium) to 8.0 s
(Firefox, WebKit) of test time, under the same load; not a measurement either. The time from a
quote in the broker to the screen was not timed. On the fake broker it should be at most a tick of
1 s plus a flush of 0.5 s: computed from the two periods, not seen.

WP-0.4 has no performance requirement. The three live rows above are single observations
from the live check, not a performance run. The stream and feed tests run on a virtual clock
and measure nothing. The throughput of the reader is measured live at WP-0.9 (plan,
section 7). The two size rows are on synthetic data: a real session can compress
differently. They show that a frame every 3 s costs about a third of the compression. The
recorder was changed to a block flush on 2026-11-24 for that reason; "as built" in the rows
of 2026-11-23 means the frames of that day.

WP-0.9 is the package of the live measurements. Its rehearsal of 2026-11-27 ran on the half day after
Thanksgiving, with the machine loaded by other work (the rows above say how much). Its stream figures
are counts of a thin day, and its timings are not measurements. The run of PRF-09 was the 25 hours
from Monday 2026-11-30, 08:45 New York, with the machine idle in the regular session except for two
stretches that the rows leave out (requirements, section 3, "The live measurements"). Also seen on
2026-11-27:

- On the half day the options of SPY and SPXW were quoted until 13:15 New York. From 13:16 almost no
  option quote came. Trades and the broker's Greeks went on, so no stall was declared.
- The IV of the stand-in failed for 35% of the contracts: 851,303 below the intrinsic value, 32,625
  above the cap, 359,644 not identifiable, 473,199 invalid (an input that is not finite, most likely a missing bid or
  ask; not looked at), of 4,864,627. Its
  forward is the spot without dividends, so this says nothing of R1's IV; the cost is the same for a
  failed contract.
- The day run writes only counts, times and states, into the git-ignored data directory.

QA-08 is closed by review on 2026-11-27: every timing row since WP-0.3 records the load average, and
each package that took no timing says so.

WP-1.1, part 1 (2026-11-27) took no timings. PRF-05, the surface fit in the process pool and the
longest block of the event loop, is measured in part 2 (`tools/timings.py surface`). The accuracy
results of part 1 are in the tests, not here: the fit recovers a known smile and
forward (`tests/pricing/test_surface.py`), and the density integrates to one within 1e-8 over 30
at-the-money deviations.

WP-1.1, part 2 (2026-11-28) measured PRF-05: the four rows above. What they are and are not:

- **PRF-05 is met on the synthetic market.** The fit runs in a worker, and the longest block of
  the event loop was 5.6 ms against the 50 ms allowed, with the sets of three underlyings held.
- **The 30 ms per SVI slice** of the architecture note, from `volcalc`'s documents, is now measured
  here. On the synthetic market a slice alone and cold takes 13 to 17 ms at the median, and one
  slice of 45 took 80 ms; inside a warm surface a slice with its own SVI costs 6 to 9 ms. A real
  slice took 85 ms (below).
- **Headroom on the synthetic market, computed from the measured CPU time.** One fit every 30 s
  per underlying is 0.3 to 0.5% of one core for SPY or SPX, on a worker's core and not on the
  event loop's.
- **The synthetic chains are smaller than the live ones.** SPY's set is 1,462 pairs here and about
  2,300 live (computed, not measured). The steps on the event loop grow with the pairs; at the
  measured 3.2 ms for 1,462 pairs they stay far below 50 ms (computed).
- **The synthetic smiles are clean, and a real slice costs more.** On real SPXW 0DTE quotes a fit
  of the one slice took 85 to 88 ms at the median, 5 times a synthetic one (the last row: a
  one-off, on a machine that was not idle). The solver ran to its limit of 200 evaluations in
  most calls, so the time is that of the limit and does not grow with the strikes.
- **A whole real surface was not timed.** If each slice with its own SVI took those 85 ms, a
  surface with 45 such slices would take about 4 s a fit (computed; 45 is an assumed count for
  SPX within 90 days, not counted on a live chain), in a worker. That is 13% of one worker's core
  at a fit every 30 s. PRF-05 does not depend on it: nothing of the fit runs on the event loop.
- **Not in these figures:** the work of the live stream reader, which runs on the same event loop
  (the WP-0.9 rows), and the lag while a set fills, when the fake's own ticks load the loop.
- **The filling, on the fake, not a measurement of the product:** with the three underlyings
  watched at once a first fit came 7 to 17 s after the watch and the sets had filled after 37 to
  40 s. The manager sends 150 subscriptions a second, so 3,998 pairs take 27 s (computed).
- A first run of the tool on 2026-11-27 was made under load (load average 16) to see that it works.
  Its figures are in no document.

WP-1.2 (2026-11-28) measured PRF-03: the four rows above. What they are and are not:

- **PRF-03 is met on the synthetic market and on the recording.** A flush with 900 to 1,725
  contracts due took 15.8 ms at most against the 100 ms allowed, and the call of the pricing core
  on 1,000 contracts 7.5 ms at most. No batch was lost, and a batch waited 18 ms at most from its
  receipt to its take, beside the fake's own work on the loop.
- **PRF-05 holds for the chain.** Its longest step on the event loop was 18.0 ms (a whole flush of
  2,160 contracts); a view's part of 600 rows 8.7 ms. The block of 209 ms that a timer saw is the
  synthetic market's own tick, the fake's work and not the product's.
- **Headroom, computed from the measured CPU time:** at one flush every 0.5 s, the measured median
  flush with 900 or more contracts (12.7 ms) is 2.5% of one core, and the parts of two views of
  about 500 rows (4.4 ms each) another 1.8%.
- **Real quotes cost per contract what synthetic ones cost** (6.3 against 5.9 ms for 1,000). A
  flush has a fixed cost of about 4 ms (the forwards of every expiration and the gathering), which
  a small flush is mostly made of. The recording holds 160 options, so a flush of 1,000 real
  contracts was not seen; the 1,000 rows of real quotes are its 160 contracts repeated.
- **The synthetic chains and windows are not the live ones.** Every view's row changes with every
  move of the spot, so the views send nearly all their rows each flush; whether real markets do
  the same was not looked at.
- **Not in these figures:** the DXLink decoding of a live stream (a replay and the fake skip it),
  the surface's fits (in their workers), the browser.
- Eight runs of the tool on 2026-11-28 before these were made under load (load average 8 to 24)
  to see that it works and to find the cost of the views' parts. Their figures are in no
  document, except where the requirements say what they led to.

WP-1.3 (2026-11-28) measured PRF-01: the four rows above. What they are and are not:

- **PRF-01 is met on the synthetic market.** The grid of a four-leg ticket, 200 prices by 60
  dates, took 5.7 ms at most against the 50 ms allowed; by its route with the answer as JSON
  22.8 ms at most.
- **PRF-05 holds for the ticket.** Its longest step on the event loop was 12.0 ms: the largest
  grid a request may ask (118,400 values). An evaluation took 1.4 ms at most.
- **The bound on a grid's size was set under load and is cautious.** Under a load average of 15,
  198,400 values reached 53 ms, so the bound became 120,000. Idle, a value costs about 0.07 µs
  (computed: 48,000 in 3.2 to 3.7 ms, 118,400 in 8.3 ms), so 200,000 values would take about
  14 ms at the median (computed, not measured). The bound can be raised in `[ticket]` if a grid
  of more legs is wanted.
- **Headroom, computed from the measured CPU time:** a shown ticket is evaluated at most twice a
  second; at 1.0 ms each that is 0.2% of one core.
- **The first runs were made under load** (17:59 to 18:14 local time, load average 14 to 17, and
  72 an hour before; seen with `uptime`). Their figures are in the third row only, marked. One of
  them showed a timer lag of 1 s that was the tool's own loop, which did not yield between its
  runs; it was corrected before the runs recorded here.
- **Not in these figures:** the network and the browser (PRF-02, WP-1.7); a ticket on real quotes;
  the fake's own tick, which is in the timer's lag and was not timed apart in this run.

WP-1.3R, part 1 (2026-11-28) has no performance requirement of its own. It took one timing, the
first of the four rows above, because the market state now looks at the grant before every batch
and every read. What the rows are and are not:

- **The chain's flush costs what it cost** (PRF-03), within what one run shows. The machine was
  less idle than at WP-1.2's run, by a load average of 2.3 against 1.9.
- **The counts are of the fake broker.** Nothing of this part was run against the real broker,
  and no recording was replayed.
- **`make properties`** ran once: 27 property tests with new examples, all passed, 10.6 s
  (21:53 local time). The 1-minute load average was 2.32 just before it and 2.08 just after;
  it was not read for the run itself. From 2026-11-28 the run is a step of every package's
  definition of done.

WP-1.3R, part 2 (2026-11-29) has no performance requirement of its own either. It took the
timings of the two paths that it touched, the chain's flush and the ticket's evaluation. What the
rows are and are not:

- **The flush and the grid cost what they cost** (PRF-03, PRF-01), within what two runs and one
  run show. The evaluation of a ticket is about 0.1 ms dearer at the median.
- **One view's part took 54 ms in one of two runs,** above the 50 ms of PRF-05. It did not come
  again, and the tool does not say which part it was. The largest before was 8.7 ms (WP-1.2).
  It is recorded and not explained; the R1 measurements (WP-1.9) time the same path again.
- **The cost of a model value was not timed apart:** the timed tickets have a mid on every leg.
- **The counts are of the fake broker.** Nothing of this part was run against the real broker
  or on real quotes: the RMSE bound of 1.0 point is an estimate, and how often the solver
  stops at its limit there was not counted again.
- **The browser suite ran once.** It asserts the new texts of the status bar and of the status
  screen's panel; the layout was not looked at.

WP-1.3R, part 3 (2026-11-29) has no performance requirement. It changed no numeric path of the
backend and took no timing. What its rows are and are not:

- **Ten green runs of the browser suite are a count, not a proof.** The failures that the review
  asked about were not reproduced by anybody since part 1. The machine was idle before the
  first run only; the later runs ran under the suite's own load, up to 4.2 at one minute, and
  passed too.
- **The suite grew from 17 to 25 tests** and from 1.0 to 1.4 minutes. Of the 0.4 minutes, 11 s
  are the test that counts the requests to the health route.
- **Every figure of the third row was seen in a test that failed before its fix.** The unit
  tests of two new modules (`lib/activity.ts`, `lib/build.ts`) could fail only for the missing
  module; their faults were shown by the backend's tests and in a browser.
- **Nothing of the app was looked at:** no page of it was opened by a person or rendered for a
  picture.
- **Nothing of this part was run against the real broker.**
- **The comparison with OptionStrat is no measurement of this document:** its inputs and both
  sets of figures are in `docs/acceptance/R1.md`. The tool that reads OptionStrat was run three
  times on 2026-11-29: the eight structures (8 of 8 agree), one structure with two figures
  changed by hand (both named as differing), and an empty list (refused).

WP-1.4, part 1 (2026-11-29): the platform mode on the replica. What its rows are and are not:

- **The simulation's place is settled by its first row.** At 100,000 paths a run takes 50 ms to
  3.9 s in a worker, by its legs and its weekdays, and the event loop beside it is late by 2.2 ms
  at most. On the loop it would break PRF-05 for every ticket but the smallest. The time is
  the product of paths, steps and legs: four legs cost about three times one leg.
- **A long horizon is seconds a run.** Nothing bounds a run. The service makes one at a time and
  at most every 30 s a ticket, so a ticket of four legs and 400 days takes a worker for an
  eighth of the time (computed from the row). The two workers are shared with the surface fits.
- **The machine was not idle in the sense of the protocol.** The 1-minute load was 2.3; the 5
  and 15 minute figures still showed the owner's jobs, paused minutes before. The figures agree
  with a first look taken an hour earlier at a load of 1.6 (the replica alone, not through
  the pool: 0.06 s, 0.43 s and 4.0 s for the first, fifth and sixth case). Take them again on
  an idle machine before they are relied on: `tools/timings.py simulation`.
- **The fit is the stored captures', and it is the replica's, not the application's.** The
  port gives the replica's numbers; the row says how those fit what the platform showed when
  the IV of the expiration was read from its screen. The application reads that IV from the
  API, about every 30 minutes. With the API's IV `tt` found 18 of 26 captures within rounding
  and same-day tickets up to 6 points off. No ticket of the application was put beside the
  platform's screen: that is WP-1.9's.
- **CVaR within 20 %: 75 of 89 here, 77 of 89 in `tt`.** The difference is the path count
  (20,000 here, 50,000 there), which moves two values across the 20 % line. The threshold of 80 %
  holds in both.
- **The renewal of the broker's figures is a count of stamps in stored documents.** Nobody saw
  a renewal. The stamps cover 11:00 to 16:00 New York on weekdays.
- **Nothing was run against the real broker,** and no page of the app was looked at: the app
  shows none of these numbers yet (WP-1.6).

WP-1.4, part 2 (2026-12-01): the study of the fit on real quotes. What its rows are and are not:

- **Two underlyings and one day.** SPY and AMD on 2026-11-30, three windows of 30 minutes. No
  index, no other day, no day with an event. The recordings hold what the recorder subscribed:
  wings to 3 deviations, so nothing is known of a wider set.
- **A slice fit is no independent sample.** The same 59 expirations are fitted about 28 times a
  window, each fit warm from the one before; a share is a share of slice fits.
- **Fits made while a set was still filling are left out** (136 of 286): at 10 times the pace
  the filling takes about 4 minutes of recording at the start of a window, and it comes again
  when the money moves. Those fits saw nearly the whole set; leaving them out is the cautious
  reading.
- **The rates were the application's rate files,** where the recorder itself ran on the flat
  rate. A replay asks its own set, so a pair the recorder never asked has no value.
- **The timings are under load** and say only that nothing was far off. `replay` prints them
  again on an idle machine.
- **No price or quote is kept in the repository.** The kept fits (the inputs of every fit) are
  market data and lie in the git-ignored `<data_dir>/surface/study`.

WP-1.4, part 2 (2026-12-01): the market-implied numbers. What their rows are and are not:

- **The cost is measured on the synthetic market,** at a load of 1.9: the owner's jobs had
  ended, but the machine was not checked for being idle beyond that figure.
- **It is the cost of one call, not of a second.** A shown ticket is evaluated when a part of
  its chain views comes, about once a second while quotes move.
- **The larger lags of the timer are not these numbers':** no step of the ticket service is
  longer than 27 ms in the run. The same lags were there on 2026-11-28, before the numbers.
- **The check on real smiles is of the sums, not of the market:** it says that the code's
  expectation of a payoff equals its Black value on every fitted smile. Whether the smile is
  right is the study's question, above.
- **Nothing was run against the real broker,** and no page shows the numbers yet (WP-1.6).
