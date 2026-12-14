# The margin's pairing: what `backtester` can take from this repository

Written 2026-12-14, after WP-1.7R, part 1a. For the session that will work in `backtester`.
**Decided 2026-12-14 (owner): that work is a session of its own, in `backtester`. Nothing in
`backtester` is changed from this repository.** This note says what was found here, what there is
to take, and what to check there first. It is to be read with the header of
`backend/src/s3t/pricing/margin.py`.

## 1. Where the two stand

- `s3t.pricing.margin` is a port of `backtester`'s `backtester/broker/margin_model.py` at commit
  `0a296d2`, with its tests (`tests/unit/test_margin_model.py`) and the harness
  (`tests/fixtures/bpr_account.py`). PRC-03.
- On 2026-12-14 `backtester` stood at `0a296d2`, with no commit since (seen with `git log`).
- Until 2026-12-14 the port's rules and their code were the source's. Since commits `538471b` and
  `e203613` of this repository the pairing's solver is another. The rules, their order and every
  formula are still the source's.
- What is not ported was never ported (`series_for_contract`, `stock_group`, three fields of the
  configuration): the port's header lists it. That is not this note's subject.

## 2. What was found

Three things. Each is a fact about the source's code, found on the port while it still was that
code.

### 2.1 The solver's time grows with the cube of the contracts

`pair_group` builds one row for each short contract and one column for each long contract, each
100 shares and each "stay naked", and `_min_cost_assignment` solves it in Python. The cross-right
rules and the stock units walk one list entry for each contract.

| Position | Time of one requirement | How it is known |
|---|---|---|
| Iron condor, 50 units | 0.03 s | computed by the review of 2026-12-14, load average 1.2 to 1.4 |
| 100 units | 0.20 s | the same; 0.21 s computed again in the part's plan |
| 200 units | 1.83 s | the review |
| 300 units | 6.45 s | the review |
| Put credit spread, 1,000 units | 127 s | the review, seen once |
| A whole evaluation of a ticket, 1,000 condors | 270 s | measured, `docs/measurements.md`, 2026-12-14 |

The slow case is the real one, where all rows of a series are equal. Random costs are fast.

What it means there: under the `tastytrade` preset the model pairs again at every bar
(`repair = "every_bar"`), under `ibkr` at every change of a position and at the end of a day.
Whether that costs anything depends on how many contracts of a series a backtest holds. **Not
known:** the sizes of a backtest's book. The source's header says "unit counts are tiny".

### 2.2 Two pairings of the same cost: the requirement is not a function of the position

The pairing minimises the cost of each right. Where two pairings of a right cost the same, the
solver takes one by the order of its unit rows, and not the same one at every size. The
cross-right rules (iron condor, strangle, jade lizard) and the stock units then price the two
differently, in either direction.

Where it happens: one strike short in two expirations; two short calls that both sit on the 10 %
floor of the naked requirement against stock under the IBKR rules, where the add-on of a covered
call is its mark, so covering either saves the same.

- **Found first on 2026-12-05** by the source's own property,
  `test_stock_requirement_is_homogeneous_in_lots`, which asserts that both figures scale with the
  size. On the position `TIED` of section 4 the maintenance is 20 dollars off at twice the size.
- **The source's property can fail in the source.** Its test settings do not fix the drawn
  examples, on purpose (`tests/conftest.py`: "Deliberately NOT `derandomize=True`"), so a run
  that draws such a position fails. **Not seen:** a failure there.
- Counted here on 499,918 drawn positions of up to eight legs, quantities up to 4, strikes on a
  coarse ladder and marks from few values, where ties are common: 51 positions on which the two
  solvers took another pairing, 6 of them with another initial requirement. Real strikes and marks
  tie less often; how often was not measured.

### 2.3 The order of verticals that the rules hold equal

Found on 2026-12-14 by the stronger form of the oracle's property. Units of one short series
against two long series of one strike in two settlements are verticals of one width. `_expand`
sorts by width and by the short, so these are equal for it, and the stable sort leaves them in
the order in which the counter met them: the order in which the unit rows met their columns,
which is the solver's. A jade lizard takes the first and prices the mark of its long.

Counted on the same 499,918 positions: 618 with such an open order, 5 of them with other pieces.
One is pinned in section 4.

### What does not follow

A backtest stays reproducible: the same input gives the same output. What is off is that a
requirement can hang on the size of the position or on the path of the solver. A pre-trade check
near its limit (`accepts_order`) could go the other way on such a position.

## 3. What there is to take

All of it is in `backend/src/s3t/pricing/margin.py` and `backend/tests/pricing/`.

| Piece | What it is |
|---|---|
| `_transport` | The same method as `_min_cost_assignment` (the Hungarian method's shortest augmenting path, the rows in the same order, the lowest column on a tie), with one row for each short series and one column for each long series, one for all stock units and one for "stay naked", each with its units. A path carries as many units as fit. It returns the units and the count of paths |
| `_pairing_costs` | The cost matrix by series: the source's entries, one row and one column a series |
| `pair_group` | The per-right loop on `_transport`; the cross-right rules and the stock units on `[key, units]` runs in the order the source's unit lists had |
| `_runs`, `_zip_runs` | In place of `_expand` and of `zip` over unit lists |
| `tests/pricing/_margin_oracle.py` | The source's `_min_cost_assignment`, `pair_group` and `_expand`, unchanged but for the imports: the oracle |
| In `tests/pricing/test_margin.py`, below the source's tests | The property against the oracle, the pinned positions, the test that the solver's paths do not grow with the quantity, the largest book at once; the source's stock property in the source's form; the test of `TIED` |

What it gives:

- The cost of each right's pairing is always the source's.
- Where the two solvers pair both rights alike and no order is open, every piece and both
  requirements are the source's: 499,249 drawn positions, none different.
- On a tie of 2.2 it takes one pairing by the order of the series, the same at every size. On an
  open order of 2.3 the earlier settlement comes first. So the requirement is a function of the
  position and scales with its size, and the source's stock property holds on every draw.
- Time: 0.06 ms for the requirement of an iron condor at 1, 100 and 1,000 units; 0.17 ms for 16
  series near 1,000 contracts with 1,000,000 shares (computed, load average 1.4 to 1.7).
- `static_total` is summed as units times a figure where the source adds the figure once for
  each unit: the last digits of a sum that is no whole number can differ.

Not for the source: the port's imports, its `MappingProxyType` around the presets, and what the
port left out.

## 4. The pinned positions

One group, multiplier 100, no leverage. Settlements: 2026-01-16 in the afternoon (PM), the same
day in the morning (AM), 2026-02-13 in the afternoon (later). Requirements in dollars, initial
then maintenance.

| Name | Position | Rules | The source | By quantities |
|---|---|---|---|---|
| `TIED` (2.2) | Equity. Short calls 410, 500, 510, one each, PM. 200 shares. Level 451.26138323245675. Marks 0.5 + \|strike − level\| / 50 | IBKR | At one size 54,079.84 and 26,211.63. At twice the size 108,159.69 and 52,403.25: the maintenance 20 short of twice | The same at one size; twice it at twice the size (52,423.25) |
| Another pairing, the maintenance alone | Index. Short calls PM: 102 × 1 (mark 1.00), 106 × 4 (2.00), 104 × 2 (24.02). 200 shares. Level 91.09474740581962 | IBKR | 19,368.21 and 14,413.47 | 19,368.21 and 10,009.47 |
| Another pairing, the initial too | Equity. Short puts 96 × 4 AM (1.00); long calls 106 × 2 AM (1.00); short calls PM: 100 × 2 (13.17), 104 × 3 (1.00). 200 shares. Level 90.47053621451526 | IBKR | 18,713.99 and 12,773.46 | 19,618.70 and 12,461.17 |
| An open order (2.3) | Index, no shares. Short puts PM: 525 × 4 (9.80), 550 × 2 (6.48); long put 500 × 1 PM (29.76); long puts 500 × 4 later (24.83); short calls 475 × 3 AM (24.78). Level 525 | IBKR | 35,869 and 35,869 | 35,376 and 35,376 |

In the tests they are `TIED` and the three entries of `TIES`, with every digit.

## 5. What to check in `backtester` first

1. Whether `margin_model.py` or its tests have changed since `0a296d2`. If so, the port has to be
   compared again before anything is taken back.
2. How many contracts of a series a backtest holds, and under which `repair`. That says whether
   2.1 costs anything there.
3. Whether results are kept that a changed tie would move: stored baselines, reports, anything a
   later run is compared with. A requirement changes only on a position of 2.2 or 2.3; whether a
   kept run met one is found by running it with both pairings.
4. Whether its property `test_stock_requirement_is_homogeneous_in_lots` has failed in a run.

## 6. What the session there decides

- **Take the solver back, or keep the source and write the three points down.** Proposed here,
  not decided: take it back, so that the source and the port are one code again. Two codes for
  one set of rules is what PRC-03 was written to avoid, and a later change of the source's rules
  would have to be merged into the port by hand.
- **If it is taken back:** the oracle stays in the tests there too; the kept results are run with
  both pairings (point 3); the source's header says what changed.
- **Afterwards, here:** the port names the new commit, and its header says "unchanged" again
  against it. A small session in this repository.

## 7. Not known, not verified

- The sizes of a backtest's book and its kept results (section 5).
- The oracle covers drawn positions of up to eight legs and quantities up to 4, not more.
- No figure of this note was compared with a broker's own requirement: the model is an estimate
  (PRC-11).
- The timings of 2.1 other than the evaluation of 1,000 condors were seen once on a machine that
  was not idle, and are no measurements.
