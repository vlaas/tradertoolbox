<script lang="ts">
  // The payoff panel (WB-07, WB-10, WB-16, WB-17; WP-1.7): the graph of the working ticket's P/L
  // over the price, with the date and the volatility controls, the range, the pointer with its
  // window, and its words. It takes the `.payoff` area of the workbench.
  //
  // - **Every figure is the backend's** (the grid and the probability below a price, asked through
  //   the working ticket's one queue: `stores/payoff.svelte.ts`). Between the prices of an answer
  //   the page reads straight across (WB-10); nothing else is computed here.
  // - **Nothing comes and goes above what is pointed at** (WP-1.6): the values at the pointer
  //   stand in a window beside the graph, of a fixed size; the controls stand in rows of their
  //   own, each value of a fixed width; the state's badge is cut to one line.
  // - **The probabilities are of the model of the switch** (`model`, the workbench's).
  // - **No header** (WP-1.7S, S2; decided 2026-12-11): the title stays for a screen reader. Two
  //   rows of controls: the date as wide as there is room, Reset and the icon; then the range,
  //   the breakevens and the expected move, the IV shift with the button of its shifts per
  //   expiration. Narrow, the breakevens take a row of their own and the controls wrap whole.
  //   The panel's state is a badge over the plot's top left corner (`PayoffGraph`).
  // - **The pointer window** (WP-1.7S, S4; decided 2026-12-11) in place of part A's legend line
  //   and readout strip (`PointerWindow`): the legend of the lines is there and behind the icon.
  // - **Where the workbench's tabs hide the ticket** (S5), the badge says the ticket's word to the
  //   user first (`sayTicket`): a refused click in the chain is said where the eye is.
  import { onDestroy } from 'svelte'
  import { dayOf, decimal, hmZoned, micros, timeZoned } from '../../lib/format'
  import { readoutAt } from '../../lib/payoff/interpolate'
  import { STROKES } from '../../lib/payoff/draw'
  import { AUTO, LADDER, ladderIndex, rangeLabel, rangeShort } from '../../lib/payoff/range'
  import {
    dateLabel,
    dateLineName,
    expiryName,
    fittingIn,
    levelsCandidates,
    levelsTitle,
    readoutLines,
    shiftLabel,
    shiftShort,
    stateWords,
    windowRows,
  } from '../../lib/payoff/words'
  import { totalsLine, numberLive } from '../../lib/ticket/live'
  import { MARKET_IMPLIED, type Model, modelName } from '../../lib/ticket/numbers'
  import { placeAt } from '../../lib/place'
  import { liveBasis } from '../../stores/basis'
  import type { ChainStore } from '../../stores/chain.svelte'
  import { PayoffStore } from '../../stores/payoff.svelte'
  import { shownZone } from '../../stores/settings.svelte'
  import type { TicketStore } from '../../stores/ticket.svelte'
  import InfoButton from '../InfoButton.svelte'
  import PayoffGraph from './PayoffGraph.svelte'
  import PointerWindow from './PointerWindow.svelte'

  let {
    ticket,
    chain,
    model,
    sayTicket = false,
  }: {
    ticket: TicketStore
    chain: ChainStore
    model: Model
    /** The ticket is hidden (the workbench's Payoff tab): its word to the user is said here. */
    sayTicket?: boolean
  } = $props()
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
  let pinned = $state(false)
  let graphElement = $state<HTMLDivElement>()
  let plotElement = $state<HTMLDivElement>()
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
  const facts = $derived({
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
  })
  const lines = $derived(readoutLines(facts))
  /** The slider's value for a screen reader: the readout's two lines, as before the window. */
  const valuetext = $derived(readout === null ? 'No price pointed at' : `${lines[0]}. ${lines[1]}`)
  const rows = $derived(windowRows({ ...facts, expiryLine, dateLine }))
  /** Where the pointer is across the plot: the window inside the plot keeps away from it. */
  const at = $derived(
    pointer === null || store.prices === null || !(store.prices.high > store.prices.low)
      ? null
      : (pointer - store.prices.low) / (store.prices.high - store.prices.low),
  )
  /** The ticket's word to the user, where the ticket is hidden. */
  const said = $derived(sayTicket ? ticket.said : null)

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
  /** The expirations that have a shift of their own: the shift's button says so. */
  const ownShifts = $derived(expirations.filter((key) => store.shifts[key] !== undefined).length)
  const rangeWords = $derived(rangeLabel(store.choice, store.spread))

  /** A double click or Delete takes a control to its default (WP-1.7S, S2). */
  function deleted(event: KeyboardEvent, back: () => void): void {
    if (event.key !== 'Delete') return
    event.preventDefault()
    back()
  }

  // ------------------------------------------------------------------ the levels of row 2
  /** The breakevens and the expected move: the first text that fits its place (WB-05 amended
   * 2026-12-11). Its place has the width of the row, not of the text, so it is measured once per
   * width; the text by the font of the place. */
  let levelsBox = $state<HTMLSpanElement>()
  let levelsRoom = $state(0)
  let levelsFont = 'system-ui'
  $effect(() => {
    const element = levelsBox
    if (!element) return
    const sizes = new ResizeObserver(() => {
      levelsFont = getComputedStyle(element).fontFamily
      levelsRoom = element.clientWidth
    })
    sizes.observe(element)
    return () => sizes.disconnect()
  })
  const measure = document.createElement('canvas').getContext('2d')
  function widthOf(text: string, size: number): number {
    if (measure === null) return 0
    measure.font = `${size}px ${levelsFont}`
    // A little more than the canvas says: the page's figures are tabular.
    return measure.measureText(text).width + 2
  }
  const breakevens = $derived(payoff?.breakeven ?? [])
  const levels = $derived(
    payoff === undefined
      ? null
      : fittingIn(levelsCandidates(breakevens, store.band?.move ?? null), levelsRoom, widthOf),
  )
  const levelsWords = $derived(
    payoff === undefined ? undefined : levelsTitle(breakevens, store.band),
  )
</script>

<section class="payoff" aria-labelledby="payoff-{id}" data-testid="payoff">
  <h2 id="payoff-{id}" class="sr-only">Payoff</h2>
  <div class="row first">
    <label class="control date">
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
    <button
      type="button"
      class="small"
      onclick={() => store.reset()}
      title="The date at now, no shift, the range auto">Reset</button
    >
    <InfoButton label="About Payoff">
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
        IV, or by expiration (⋯); the line at expiry and the line of now are without it. Range sets
        how far the price axis reaches; a mark at an edge says where the line at expiry goes on. A
        double click or Delete takes the range back to auto and the shift to none; Reset takes all
        three back.
      </p>
      <p>
        BE are the breakevens at the first expiry and EM its expected move about the money: point at
        them for the whole list. Dashed verticals are strikes, dotted ones breakevens, the solid one
        the price now; the band is the expected move. The probabilities are of the model chosen in
        the probabilities panel. Between two prices of an answer the values are read straight
        across.
      </p>
      <p>
        The values at the pointer stand in a window beside the graph. A click on the graph pins it
        there, and so does Enter; a second click, Esc, its close or a click elsewhere takes it away.
      </p>
      <!-- The legend of the lines (UI-11): here and in the pointer window. -->
      <ul class="legend" aria-label="Legend">
        <li>
          <svg class="sample" aria-hidden="true" viewBox="0 0 24 6"
            ><line
              x1="0"
              y1="3"
              x2="24"
              y2="3"
              class="expiry"
              stroke-width={STROKES.expiry.width}
            /></svg
          >{expiryLine}
        </li>
        <li>
          <svg class="sample" aria-hidden="true" viewBox="0 0 24 6"
            ><line
              x1="0"
              y1="3"
              x2="24"
              y2="3"
              class="date"
              stroke-width={STROKES.date.width}
            /></svg
          >Selected date, IV shifted
        </li>
        <li>
          <svg class="sample" aria-hidden="true" viewBox="0 0 24 6"
            ><line
              x1="0"
              y1="3"
              x2="24"
              y2="3"
              class="now"
              stroke-width={STROKES.now.width}
              stroke-dasharray={STROKES.now.dash.join(' ')}
            /></svg
          >Now, IV unchanged
        </li>
        <li><span class="swatch band" aria-hidden="true"></span>Expected move</li>
      </ul>
    </InfoButton>
  </div>

  <div class="row second">
    <!-- Beside a control its value alone; at its default the control and the value are muted,
         and its words say so to a screen reader and in its title (the owner, 2026-12-11). -->
    <label class="control range">
      <span class="muted">Range</span>
      <input
        type="range"
        class:default={store.choice.kind === 'auto'}
        min="0"
        max={LADDER.length - 1}
        step="1"
        value={rangeIndex}
        oninput={(e) =>
          store.setRange({ kind: 'set', percent: LADDER[Number(e.currentTarget.value)] })}
        ondblclick={() => store.setRange(AUTO)}
        onkeydown={(e) => deleted(e, () => store.setRange(AUTO))}
        title="How far the price axis reaches: {rangeWords}. A double click or Delete: auto"
        aria-valuetext={rangeWords}
        data-testid="payoff-range"
      />
      <span class="value range" class:default={store.choice.kind === 'auto'}
        >{rangeShort(store.choice, store.spread)}</span
      >
    </label>
    <span
      bind:this={levelsBox}
      class="levels"
      style:font-size={levels ? `${levels.size}px` : undefined}
      title={levelsWords}
      data-testid="payoff-levels">{levels?.text ?? ''}</span
    >
    <span class="control shift">
      <label class="control">
        <!-- "IV" alone where the panel is narrow (the owner, 2026-12-11). -->
        <span class="muted">IV<span class="long">{' shift'}</span></span>
        <input
          type="range"
          class:default={store.shift === 0}
          min="-30"
          max="30"
          step="1"
          value={store.shift}
          oninput={(e) => store.setShift(Number(e.currentTarget.value))}
          ondblclick={() => store.setShift(0)}
          onkeydown={(e) => deleted(e, () => store.setShift(0))}
          title="Volatility points added to every contract's IV: {shiftLabel(
            store.shift,
          )}. A double click or Delete: none"
          aria-label="IV shift"
          aria-valuetext={shiftLabel(store.shift)}
          data-testid="payoff-shift"
        />
        <span class="value shift" class:default={store.shift === 0}>{shiftShort(store.shift)}</span>
      </label>
      <!-- Accented while an expiration has a shift of its own: there is more behind it. -->
      <button
        bind:this={shiftsButton}
        type="button"
        class="small more"
        class:own={ownShifts > 0}
        popovertarget="shifts-{id}"
        disabled={!several}
        aria-label="IV shift per expiration"
        title={!several
          ? 'IV shift per expiration: the legs that count have one expiration'
          : ownShifts > 0
            ? `IV shift per expiration: ${ownShifts} of ${expirations.length} have a shift of their own`
            : 'IV shift per expiration'}
        data-testid="payoff-shifts">⋯</button
      >
    </span>
  </div>

  {#snippet badge()}
    {#if said !== null}
      <!-- The ticket's word to the user, where the tabs hide the ticket (S5): read out at once, as
           in the ticket's line; its close is the ticket's. -->
      <span class="state said" role="alert" title={said} data-testid="payoff-said">{said}</span>
      <button
        type="button"
        class="hush"
        aria-label="Close the message of the ticket"
        title="Close the message"
        onclick={() => ticket.hush()}>×</button
      >
    {:else}
      <span class="state" title={chip} data-testid="payoff-state">{chip}</span>
    {/if}
    {#if said === null && store.refused !== null}
      <button
        type="button"
        class="hush"
        aria-label="Close the message"
        title="Close the message"
        onclick={() => store.hush()}>×</button
      >
    {/if}
  {/snippet}
  <PayoffGraph
    {store}
    bind:pointer
    bind:pinned
    bind:element={graphElement}
    bind:plot={plotElement}
    {muted}
    {summary}
    {valuetext}
    badge={chip || said !== null ? badge : undefined}
  />
</section>

<PointerWindow
  {rows}
  values={readout === null ? undefined : JSON.stringify(readout)}
  shown={pointer !== null}
  {pinned}
  {muted}
  {oddsLive}
  {oddsTitle}
  marks={oddsMarks}
  {at}
  graph={graphElement}
  plot={plotElement}
  onunpin={() => {
    pinned = false
    pointer = null
  }}
/>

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
        class:default={own === undefined}
        oninput={(e) => store.setShiftOf(key, Number(e.currentTarget.value))}
        ondblclick={() => store.setShiftOf(key, null)}
        onkeydown={(e) => deleted(e, () => store.setShiftOf(key, null))}
        title="A double click or Delete: as all"
        aria-valuetext={own === undefined ? `as all, ${shiftLabel(store.shift)}` : shiftLabel(own)}
        data-testid="payoff-shift-{key}"
      />
      <span class="value shift" class:default={own === undefined}
        >{own === undefined ? 'as all' : shiftLabel(own)}</span
      >
    </label>
  {/each}
  <button type="button" onclick={() => (store.shifts = {})}>All the same</button>
</div>

<style>
  /* Positioned: its title for a screen reader is placed against it, inside the right side's
     scroll area. Placed against the page it made the page scroll at 1024 by 600 (seen
     2026-12-11, as the graph's summary did on 2026-12-10). */
  .payoff {
    position: relative;
    display: flex;
    flex: 1 0 auto;
    flex-direction: column;
    gap: var(--space-2);
    min-width: 0;
    padding: var(--space-3) 0 var(--space-3);
    background: var(--panel);
    border: 1px solid var(--border);
    border-radius: 4px;
    container-type: inline-size;
  }
  .row {
    display: flex;
    align-items: center;
    gap: var(--space-2) var(--space-5);
    min-width: 0;
    padding: 0 var(--space-4);
  }
  /* The date as wide as there is room; its value has a width of its own, so the slider's length
     does not change while it is dragged. */
  /* The label alone grows, and in it the slider: the value beside it keeps its width (it has
     the class `date` too, and grew with it until the owner's second look, 2026-12-11). */
  .first > .date {
    flex: 1 1 auto;
    min-width: 0;
  }
  .first > .date input {
    flex: 1 1 auto;
    width: auto;
    min-width: 80px;
  }
  .first {
    gap: var(--space-4);
  }
  /* Row 2: the range left, the levels in the middle, the shift right. The controls wrap whole. */
  .second {
    flex-wrap: wrap;
  }
  .range {
    flex: none;
  }
  .levels {
    flex: 1 1 0;
    min-width: 0;
    overflow: hidden;
    font-size: 12px;
    line-height: 22px;
    text-align: center;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .shift {
    flex: none;
    gap: var(--space-2);
    margin-left: auto;
  }
  /* Narrow: the levels take a row of their own, under the controls (the three stand in one row
     from about 720 px with two breakevens). Narrower still the sliders of the second row are
     shorter and the shift is "IV", so that the range and the shift keep one row (at 1024 by 600
     the panel is 462 px wide). */
  @container (width < 720px) {
    .levels {
      flex: 1 1 100%;
      order: 3;
      text-align: left;
    }
  }
  @container (width < 560px) {
    .second input[type='range'] {
      width: 96px;
    }
    .long {
      display: none;
    }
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
    flex: none;
    width: 190px;
  }
  .value.shift {
    width: 50px;
  }
  /* A control at its default, and its value: muted. Moved, they take the accent and the weight.
     WebKit draws its sliders without the accent colour: the value says it there. */
  input[type='range'].default {
    accent-color: var(--muted);
  }
  .value.range,
  .value.shift {
    font-weight: 600;
  }
  .value.default {
    font-weight: normal;
    color: var(--muted);
  }
  /* While an expiration has a shift of its own. */
  .more.own {
    background: var(--range);
    border-color: var(--accent);
  }
  .value.range {
    width: 64px;
  }
  .small {
    flex: none;
    height: 22px;
    padding: 0 6px;
    font-size: 12px;
  }
  .more {
    width: 22px;
    padding: 0;
  }
  /* The state over the plot's corner: one line, cut, its whole text in its title. */
  .state {
    display: block;
    min-width: 0;
    height: 22px;
    padding: 0 8px;
    overflow: hidden;
    font-size: 12px;
    line-height: 20px;
    color: var(--muted);
    text-overflow: ellipsis;
    white-space: nowrap;
    background: var(--panel);
    border: 1px solid var(--border);
    border-radius: 999px;
  }
  .hush {
    flex: none;
    width: 22px;
    height: 22px;
    margin-left: var(--space-2);
    padding: 0;
    line-height: 1;
    background: var(--panel);
  }
  /* The legend behind the icon (UI-11). */
  .legend {
    display: flex;
    flex-direction: column;
    gap: var(--space-2);
    margin: var(--space-3) 0 0;
    padding: 0;
    list-style: none;
  }
  .legend li {
    display: flex;
    align-items: center;
    gap: var(--space-3);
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
