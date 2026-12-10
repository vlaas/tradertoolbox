<script lang="ts">
  // The payoff panel (WB-07, WB-10, WB-16, WB-17; WP-1.7): the graph of the working ticket's P/L
  // over the price, with the date and the volatility controls, the range, the pointer with its
  // readout, and its words. It takes the `.payoff` area of the workbench.
  //
  // - **Every figure is the backend's** (the grid and the probability below a price, asked through
  //   the working ticket's one queue: `stores/payoff.svelte.ts`). Between the prices of an answer
  //   the page reads straight across (WB-10); nothing else is computed here.
  // - **Nothing comes and goes above what is pointed at** (WP-1.6): the readout is a strip of a
  //   fixed height under the legend, not a box beside the pointer; the controls stand in a row of
  //   their own, each with a label of a fixed width; the chip of the header is cut to one line.
  // - **The probabilities are of the model of the switch** (`model`, the workbench's).
  import { onDestroy } from 'svelte'
  import { dayOf, decimal, hmZoned, micros, timeZoned } from '../../lib/format'
  import { readoutAt } from '../../lib/payoff/interpolate'
  import { STROKES } from '../../lib/payoff/draw'
  import { LADDER, ladderIndex, rangeLabel } from '../../lib/payoff/range'
  import {
    dateLabel,
    dateLineName,
    expiryName,
    readoutLines,
    shiftLabel,
    stateWords,
  } from '../../lib/payoff/words'
  import { totalsLine, numberLive } from '../../lib/ticket/live'
  import { MARKET_IMPLIED, type Model, modelName } from '../../lib/ticket/numbers'
  import { placeAt } from '../../lib/place'
  import { liveBasis } from '../../stores/basis'
  import type { ChainStore } from '../../stores/chain.svelte'
  import { PayoffStore } from '../../stores/payoff.svelte'
  import { shownZone } from '../../stores/settings.svelte'
  import type { TicketStore } from '../../stores/ticket.svelte'
  import PanelHeader from '../PanelHeader.svelte'
  import PayoffGraph from './PayoffGraph.svelte'

  let { ticket, chain, model }: { ticket: TicketStore; chain: ChainStore; model: Model } = $props()
  const id = $props.id()
  // svelte-ignore state_referenced_locally
  const store = new PayoffStore(ticket, chain, () => model)
  onDestroy(() => store.close())

  const zone = $derived(shownZone())
  const evaluated = $derived(store.evaluated)
  const payoff = $derived(evaluated?.payoff)
  const plain = $derived(store.plain?.answer ?? null)
  const below = $derived(store.below?.answer ?? null)
  const instants = $derived(plain?.instants ?? [])
  const instantUs = (i: number) => micros(instants[Math.max(0, Math.min(instants.length - 1, i))])
  const last = $derived(store.lastDate)

  /** The expirations of the option legs that count, in their order: for the shifts per expiration. */
  const expirations = $derived(
    [...new Set(store.counted.map((leg) => leg.expiration).filter((k): k is string => !!k))].sort(
      (a, b) => (a.split(':')[1] ?? a).localeCompare(b.split(':')[1] ?? b),
    ),
  )
  const several = $derived(expirations.length > 1)

  // ------------------------------------------------------------------ the names and the words
  const expiryLine = $derived(expiryName(payoff?.horizonUs, several, payoff?.exact ?? true, zone))
  const dateLine = $derived(
    dateLineName(store.shown, last, instantUs(store.shown), store.shift, zone),
  )
  const dateText = $derived(
    dateLabel(store.shown, last, instantUs(store.shown), instantUs(0), zone),
  )
  const shortDate = $derived.by(() => {
    const us = instantUs(store.shown)
    return us === null ? '' : `${dayOf(us, zone)} ${hmZoned(us, zone)}`
  })

  const since = $derived(timeZoned(ticket.liveSinceUs, zone))
  const notLive = $derived.by(() => {
    if (ticket.record === null) return null
    if (ticket.reason !== null) {
      const told = ticket.refused?.reason
      return `Not live: ${ticket.reason}${told ? ` (${told})` : ''}`
    }
    return evaluated === null ? null : totalsLine(ticket.totals, since)
  })
  const chip = $derived(
    stateWords({
      ticket: ticket.record !== null,
      counted: store.counted.length,
      refused: store.refused,
      notLive,
      drawn: plain !== null,
      updating: store.updating,
    }),
  )
  const muted = $derived(
    store.updating ||
      store.refused !== null ||
      ticket.reason !== null ||
      ticket.totals.state === 'stale' ||
      ticket.behind,
  )

  // ------------------------------------------------------------------ the pointer
  let pointer = $state<number | null>(null)
  let focused = $state(false)
  const readout = $derived(
    pointer === null || plain === null
      ? null
      : readoutAt(pointer, plain, store.dated === plain ? null : store.dated, below, store.shown),
  )
  const expiryColumn = $derived(below === null ? null : below.columns[below.columns.length - 1])
  const dateColumn = $derived(
    below === null || store.shown <= 0 || store.shown >= below.columns.length - 1
      ? null
      : below.columns[store.shown],
  )
  /** Whether a column is live (UI-05): judged as the store judges a number of its model. */
  function columnLive(
    column: { fit_at?: string | null; not_live?: number | null } | null,
  ): boolean {
    if (column === null || below === null) return true
    const state = numberLive(
      {
        model: below.model,
        fitAtUs: micros(column.fit_at) ?? undefined,
        notLive: column.not_live ?? undefined,
      },
      ticket.totals,
      liveBasis(),
      ticket.state === 'current',
    )
    return state === 'live'
  }
  const oddsLive = $derived(columnLive(expiryColumn) && columnLive(dateColumn))
  /** The marks of the columns at the pointer: outside the prices of the fit, unreliable. */
  const oddsMarks = $derived.by(() => {
    if (readout === null || below === null) return ''
    const marks: string[] = []
    for (const column of [expiryColumn, dateColumn]) {
      if (column === null || column.values === null) continue
      const outside =
        (column.low !== null && readout.price < column.low) ||
        (column.high !== null && readout.price > column.high)
      if (outside && !marks.includes('extrapolated')) marks.push('extrapolated')
      if (column.unreliable && !marks.includes('unreliable')) marks.push('unreliable')
    }
    return marks.join(', ')
  })
  const oddsTitle = $derived.by(() => {
    const lines: string[] = []
    if (!oddsLive) lines.push(notLive ?? 'The fit of the smile is not live')
    for (const column of [expiryColumn, dateColumn]) {
      if (column === null) continue
      lines.push(...column.assumptions, ...column.notes)
    }
    return lines.join('\n')
  })
  const lines = $derived(
    readoutLines({
      underlying: ticket.underlying,
      readout,
      index: store.shown,
      last,
      dateText: shortDate,
      expiryText: payoff?.horizonUs === undefined ? '' : dayOf(payoff.horizonUs, zone),
      shift: store.shift,
      model: modelName(below?.model ?? model),
      expiryOnly: model !== MARKET_IMPLIED,
      expiryReason: expiryColumn?.values === null ? expiryColumn.reason : null,
      dateReason: dateColumn?.values === null ? dateColumn.reason : null,
    }),
  )
  const valuetext = $derived(readout === null ? 'No price pointed at' : `${lines[0]}. ${lines[1]}`)

  /** The graph in words, for a screen reader (decision D11). */
  const summary = $derived.by(() => {
    if (store.prices === null || plain === null) return 'The payoff graph has no answer yet.'
    const strikes = store.strikes.map((k) => decimal(k, 2)).join(', ')
    const bes = (payoff?.breakeven ?? []).map((b) => decimal(b, 2)).join(', ')
    return (
      `Profit and loss of the ticket by the price of ${ticket.underlying}, from ` +
      `${decimal(store.prices.low, 2)} to ${decimal(store.prices.high, 2)}: ${expiryLine}; ` +
      `${dateLine}; and now. Strikes: ${strikes || 'none'}. Breakevens: ${bes || 'none'}. ` +
      'Move the pointer with the arrow keys for the values at a price.'
    )
  })

  // ------------------------------------------------------------------ the controls
  const rangeIndex = $derived(
    store.choice.kind === 'set'
      ? ladderIndex(store.choice.percent)
      : ladderIndex(Math.max(store.spread.below, store.spread.above)),
  )
  let shiftsBox = $state<HTMLDivElement>()
  let shiftsButton = $state<HTMLButtonElement>()
  function shiftsOpened(event: ToggleEvent): void {
    if (event.newState === 'open' && shiftsBox && shiftsButton) {
      placeAt(shiftsBox, shiftsButton.getBoundingClientRect())
    }
  }
  const bandWords = $derived(
    store.band === null ? null : `Expected move ±${decimal(store.band.move, 2)}`,
  )
  const bandTitle = $derived(
    store.band === null
      ? undefined
      : `The expected move of the first expiry, about its money${store.band.method ? ` (${store.band.method})` : ''}`,
  )
</script>

<section class="payoff" aria-labelledby="payoff-{id}" data-testid="payoff">
  <PanelHeader id="payoff-{id}" title="Payoff" {chip}>
    {#snippet marks()}
      {#if store.refused !== null}
        <button
          type="button"
          class="hush"
          aria-label="Close the message"
          title="Close the message"
          onclick={() => store.hush()}>×</button
        >
      {/if}
    {/snippet}
    {#snippet tools()}
      <button
        type="button"
        class="reset"
        onclick={() => store.reset()}
        title="The date at now, no shift, the range auto">Reset</button
      >
    {/snippet}
    {#snippet info()}
      <p>
        The profit or loss of the whole ticket, in dollars, by the price of {ticket.underlying}.
        Three lines: at expiry (at the first expiry when the legs differ; thin and solid), on the
        selected date with the IV shift (thick), and now (dashed). The tint under the line at expiry
        is profit or loss there.
      </p>
      <p>
        Point at the graph, or focus it and use the arrow keys, for the price, the probability that
        the underlying ends below or above it at expiry and on the selected date, and the P/L of
        each line there. PageUp and PageDown move ten steps, Esc takes the pointer away.
      </p>
      <p>
        Date steps from now to the first expiry. IV shift adds volatility points to every contract's
        IV, or by expiration; the line at expiry and the line of now are without it. Range sets how
        far the price axis reaches; a mark at an edge says where the line at expiry goes on. Reset
        takes all three back.
      </p>
      <p>
        Dashed verticals are strikes, dotted ones breakevens, the solid one the price now; the band
        is the expected move of the first expiry. The probabilities are of the model chosen in the
        probabilities panel. Between two prices of an answer the values are read straight across.
      </p>
    {/snippet}
  </PanelHeader>

  <div class="controls">
    <label class="control">
      <span class="muted">Date</span>
      <input
        type="range"
        min="0"
        max={last}
        step="1"
        value={store.date}
        disabled={last === 0}
        oninput={(e) => store.setDate(Number(e.currentTarget.value))}
        aria-valuetext={dateText}
        data-testid="payoff-date"
      />
      <span class="value date" title={dateText}>{dateText}</span>
    </label>
    <span class="control">
      <label class="control">
        <span class="muted">IV shift</span>
        <input
          type="range"
          min="-30"
          max="30"
          step="1"
          value={store.shift}
          oninput={(e) => store.setShift(Number(e.currentTarget.value))}
          aria-valuetext={shiftLabel(store.shift)}
          data-testid="payoff-shift"
        />
        <span class="value shift">{shiftLabel(store.shift)}</span>
      </label>
      <button
        bind:this={shiftsButton}
        type="button"
        class="small"
        popovertarget="shifts-{id}"
        disabled={!several}
        title={several ? 'A shift for each expiration' : 'The legs that count have one expiration'}
        data-testid="payoff-shifts">Per expiration</button
      >
    </span>
    <label class="control">
      <span class="muted">Range</span>
      <input
        type="range"
        min="0"
        max={LADDER.length - 1}
        step="1"
        value={rangeIndex}
        oninput={(e) =>
          store.setRange({ kind: 'set', percent: LADDER[Number(e.currentTarget.value)] })}
        aria-valuetext={rangeLabel(store.choice, store.spread)}
        data-testid="payoff-range"
      />
      <span class="value range">{rangeLabel(store.choice, store.spread)}</span>
    </label>
  </div>

  <div class="legend" data-testid="payoff-legend">
    <span title={expiryLine}
      ><svg class="sample" aria-hidden="true" viewBox="0 0 24 6"
        ><line
          x1="0"
          y1="3"
          x2="24"
          y2="3"
          class="expiry"
          stroke-width={STROKES.expiry.width}
        /></svg
      >{expiryLine}</span
    >
    <!-- The date itself stands in the control's label above; the legend names the line. -->
    <span class="dated" title={dateLine}
      ><svg class="sample" aria-hidden="true" viewBox="0 0 24 6"
        ><line x1="0" y1="3" x2="24" y2="3" class="date" stroke-width={STROKES.date.width} /></svg
      >Selected date, IV {shiftLabel(store.shift)}</span
    >
    <span
      ><svg class="sample" aria-hidden="true" viewBox="0 0 24 6"
        ><line
          x1="0"
          y1="3"
          x2="24"
          y2="3"
          class="now"
          stroke-width={STROKES.now.width}
          stroke-dasharray={STROKES.now.dash.join(' ')}
        /></svg
      >Now</span
    >
    {#if bandWords}<span title={bandTitle}
        ><span class="swatch band" aria-hidden="true"></span>{bandWords}</span
      >{/if}
  </div>

  <div
    class="readout"
    aria-live={focused ? 'polite' : 'off'}
    data-testid="payoff-readout"
    data-values={readout === null ? undefined : JSON.stringify(readout)}
  >
    <span class="line" title={readout === null ? undefined : lines[0]}>{lines[0]}</span>
    <span class="line odds" class:old={!oddsLive} title={oddsTitle || undefined}
      >{lines[1]}{#if oddsMarks}<span class="marks"> · {oddsMarks}</span>{/if}</span
    >
  </div>

  <PayoffGraph {store} bind:pointer bind:focused {muted} {summary} {valuetext} />
</section>

<!-- The shifts per expiration (PRB-12), from their button. -->
<div
  bind:this={shiftsBox}
  id="shifts-{id}"
  class="menu shifts"
  popover="auto"
  role="dialog"
  aria-label="IV shift per expiration"
  onbeforetoggle={shiftsOpened}
>
  {#each expirations as key (key)}
    {@const own = store.shifts[key]}
    <label class="control">
      <span class="muted key">{key.split(':')[1] ?? key}</span>
      <input
        type="range"
        min="-30"
        max="30"
        step="1"
        value={own ?? store.shift}
        oninput={(e) => store.setShiftOf(key, Number(e.currentTarget.value))}
        aria-valuetext={own === undefined ? `as all, ${shiftLabel(store.shift)}` : shiftLabel(own)}
      />
      <span class="value shift">{own === undefined ? 'as all' : shiftLabel(own)}</span>
    </label>
  {/each}
  <button type="button" onclick={() => (store.shifts = {})}>All the same</button>
</div>

<style>
  .payoff {
    display: flex;
    flex: 1 0 auto;
    flex-direction: column;
    gap: var(--space-2);
    min-width: 0;
    padding-bottom: var(--space-3);
    background: var(--panel);
    border: 1px solid var(--border);
    border-radius: 4px;
  }
  .controls {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: var(--space-2) var(--space-5);
    padding: 0 var(--space-4);
  }
  .control {
    display: inline-flex;
    align-items: center;
    gap: var(--space-3);
    font-size: 12px;
  }
  input[type='range'] {
    width: 120px;
    height: 22px;
    padding: 0;
    border: none;
    background: transparent;
    accent-color: var(--accent);
  }
  /* Each value has a width of its own, so that its words do not move what stands beside it. */
  .value {
    display: inline-block;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .value.date {
    width: 190px;
  }
  .value.shift {
    width: 72px;
  }
  .value.range {
    width: 120px;
  }
  .small {
    height: 22px;
    padding: 0 6px;
    font-size: 12px;
  }
  .reset {
    height: 22px;
    font-size: 12px;
  }
  .hush {
    width: 20px;
    height: 20px;
    padding: 0;
    line-height: 1;
  }
  /* The legend wraps by whole items, by the width alone: the item of the date has the width of
     its longest words, so a change of the shift moves nothing. */
  .legend {
    display: flex;
    flex-wrap: wrap;
    gap: var(--space-1) var(--space-5);
    min-width: 0;
    padding: 0 var(--space-4);
    font-size: 11px;
    line-height: 16px;
    color: var(--muted);
    white-space: nowrap;
  }
  .legend > span {
    display: inline-flex;
    flex: none;
    align-items: center;
    gap: var(--space-3);
  }
  .legend > .dated {
    min-width: 172px;
  }
  .sample {
    flex: none;
    width: 24px;
    height: 6px;
  }
  .sample .expiry {
    stroke: var(--fg);
  }
  .sample .date {
    stroke: var(--accent);
  }
  .sample .now {
    stroke: var(--muted);
  }
  .swatch.band {
    display: inline-block;
    flex: none;
    width: 12px;
    height: 10px;
    background: var(--range);
    border: 1px solid var(--accent);
  }
  /* Two lines of a fixed height: the readout comes and goes in its place, and moves nothing. */
  .readout {
    display: flex;
    flex-direction: column;
    height: 34px;
    padding: 0 var(--space-4);
    font-size: 12px;
  }
  .readout .line {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    line-height: 17px;
  }
  .readout .odds.old {
    color: var(--muted);
    background: var(--stale-row);
  }
  .payoff :global(.graph) {
    margin: 0 var(--space-4) 0 0;
  }
  .menu {
    position: fixed;
    inset: auto;
    margin: 0;
    max-width: calc(100vw - 8px);
    padding: var(--space-4);
    color: var(--fg);
    background: var(--popup);
    border: 1px solid var(--accent);
    border-radius: 6px;
    box-shadow: 0 8px 20px rgb(0 0 0 / 55%);
  }
  .shifts {
    flex-direction: column;
    gap: var(--space-3);
  }
  .shifts:popover-open {
    display: flex;
  }
  .shifts .key {
    width: 84px;
  }
</style>
