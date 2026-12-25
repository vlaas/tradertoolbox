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
  // - **Collapsed** (WP-1.7S, S5 changed; decided 2026-12-13, owner, in place of the tabs of
  //   2026-12-12): the date's row stays; the second row and the graph hide, and with the graph the
  //   pointer window.
  // - **Graph or Table** (WB-07; WP-1.7, part B, D7): the Table view lists the values of the line
  //   of the selected date by price and date, with its own legend line (UI-11). The view not shown
  //   is not mounted. The choice is the workbench's, kept in the browser.
  // - **Maximised** (WB-07; WP-1.7, part B, D8): the workbench hides the chain and the top of the
  //   right side, and the panel fills the area with the ticket's figures and the switch of the
  //   models above it (`PayoffStrip`). The pointer window stands inside the plot, on the left unless
  //   the person moved it with its button (the owner, 2026-12-13). The ticket's word
  //   to the user is said in the badge, as the tabs of S5 had it (a949e55). It is never collapsed
  //   then, and the person's collapse holds again after. Esc leaves it, when nothing else took
  //   the key, no pop-up was open and no window is pinned.
  // - **The date's row at a narrow panel** (the plan of part B, 2026-12-13): Graph, Table and
  //   maximise are icons with their words as names; below 560 px Reset is "↺" and the date's value
  //   is short, its whole text in its title and in the slider's value text.
  import { onDestroy, tick } from 'svelte'
  import { dayOf, hmZoned, micros, timeZoned } from '../../lib/format'
  import { readoutAt } from '../../lib/payoff/interpolate'
  import { STROKES } from '../../lib/payoff/draw'
  import { AUTO, LADDER, ladderIndex, rangeLabel, rangeShort } from '../../lib/payoff/range'
  import {
    dateLabel,
    dateLineName,
    dateShort,
    ESTIMATED,
    expiryName,
    fittingIn,
    floorShort,
    floorWords,
    graphSummary,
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
  import CollapseButton from '../CollapseButton.svelte'
  import Icon from '../Icon.svelte'
  import PayoffGraph from './PayoffGraph.svelte'
  import PayoffStrip from './PayoffStrip.svelte'
  import PayoffTable from './PayoffTable.svelte'
  import PointerWindow from './PointerWindow.svelte'
  import { priceDecimals, type View } from '../../lib/payoff/table'
  import type { Corner } from '../../lib/payoff/window'

  let {
    ticket,
    chain,
    model,
    collapsed = false,
    oncollapse,
    view = 'graph',
    onview,
    maximised = false,
    onmaximise,
    onmodel,
  }: {
    ticket: TicketStore
    chain: ChainStore
    model: Model
    /** The person has collapsed the panel: the date's row stays. Not while maximised. */
    collapsed?: boolean
    oncollapse?: (to: boolean) => void
    view?: View
    onview?: (to: View) => void
    /** The panel fills the workbench's area. */
    maximised?: boolean
    onmaximise?: (to: boolean) => void
    /** The switch of the models in the maximised strip. */
    onmodel?: (to: Model) => void
  } = $props()
  const id = $props.id()
  // svelte-ignore state_referenced_locally
  const store = new PayoffStore(
    ticket,
    chain,
    () => model,
    () => collapsed && !maximised,
  )
  onDestroy(() => store.close())

  const zone = $derived(shownZone())
  const evaluated = $derived(store.evaluated)
  /** Of the legs that count; none from the moment the record has none. */
  const payoff = $derived(store.figured?.payoff)
  const plain = $derived(store.plain?.answer ?? null)
  const below = $derived(store.below?.answer ?? null)
  const instants = $derived(store.instants)
  const instantUs = (i: number) =>
    instants.length === 0 ? null : instants[Math.max(0, Math.min(instants.length - 1, i))]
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
  /** What the floor of the IV holds of the shift that is drawn (decided 2026-12-16): the word goes
   * with the line, so it is of the answer and not of the control. */
  const floor = $derived(floorWords(store.floored, store.optionLegs))
  const dateLine = $derived(
    dateLineName(store.shown, last, instantUs(store.shown), store.shift, zone, floor),
  )
  const shiftText = $derived(shiftLabel(store.shift) + (floor === null ? '' : `, ${floor}`))
  const dateText = $derived(
    dateLabel(store.shown, last, instantUs(store.shown), instantUs(0), zone),
  )
  /** The date's value where the panel is narrow: no year, no zone (P1 of the plan of part B). */
  const narrowDate = $derived(
    dateShort(store.shown, last, instantUs(store.shown), instantUs(0), zone),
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
      maximised,
      counted: store.counted.length,
      refused: store.refused,
      notLive,
      waits: store.waits,
      drawn: plain !== null,
      grids: store.gridState,
      estimated: store.estimated,
    }),
  )
  const chipTitle = $derived(chip === 'estimated' ? ESTIMATED : chip)
  /** The P/L is of an older answer, or not live: by the grids alone (WP-1.7R, part 3a). */
  const muted = $derived(
    !(store.gridState === 'current' || store.gridState === 'none') ||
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
  /** The probabilities are those of the question as it is now: by `below` alone. */
  const oddsCurrent = $derived(store.oddsState === 'current' || store.oddsState === 'none')
  const oddsLive = $derived(oddsCurrent && columnLive(expiryColumn) && columnLive(dateColumn))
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
    if (!oddsCurrent) lines.push('The probabilities of the question before this one')
    else if (!oddsLive) lines.push(notLive ?? 'The fit of the smile is not live')
    for (const column of [expiryColumn, dateColumn]) {
      if (column === null) continue
      lines.push(...column.assumptions, ...column.notes)
    }
    return lines.join('\n')
  })
  const facts = $derived({
    underlying: ticket.underlying,
    readout,
    decimals: Math.max(2, priceDecimals([store.prices?.step ?? 1])),
    index: store.shown,
    last,
    dateText: shortDate,
    expiryText: payoff?.horizonUs === undefined ? '' : dayOf(payoff.horizonUs, zone),
    shift: store.shift,
    floor,
    model: modelName(below?.model ?? model),
    expiryOnly: model !== MARKET_IMPLIED,
    expiryReason:
      below === null
        ? store.oddsState === 'none'
          ? 'no option leg counts'
          : 'no answer yet'
        : expiryColumn?.values === null
          ? expiryColumn.reason
          : null,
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
  /** Collapsed, unless maximised: the person's collapse holds again after (P3). */
  const folded = $derived(collapsed && !maximised)
  const graphShown = $derived(!folded && view === 'graph')
  // The graph hidden (collapsed, or the Table view): a pinned window goes with it.
  $effect(() => {
    if (graphShown) return
    pinned = false
    pointer = null
  })

  // The lines are gone (nothing counts any more): the window that was pinned on them goes too.
  $effect(() => {
    if (plain !== null || !pinned) return
    pinned = false
    pointer = null
  })

  /** The graph in words, for a screen reader (decision D11); it names the Table view. */
  const summary = $derived(
    graphSummary({
      underlying: ticket.underlying,
      low: store.prices === null || plain === null ? null : store.prices.low,
      high: store.prices === null || plain === null ? null : store.prices.high,
      expiryLine,
      dateLine,
      strikes: store.strikes,
      breakevens: payoff?.breakeven ?? [],
    }),
  )

  // ------------------------------------------------------------------ maximised
  /** The side of the plot the pointer window stands on while maximised: the left unless the
   * person moved it (the owner's look of part B, 2026-12-13), kept in the browser. */
  const SIDE_KEY = 's3t.workbench.window-side'
  let windowSide = $state<Corner>(keptSide())
  function keptSide(): Corner {
    try {
      return localStorage.getItem(SIDE_KEY) === 'right' ? 'right' : 'left'
    } catch {
      return 'left' // no storage: the default
    }
  }
  function chooseSide(to: Corner): void {
    windowSide = to
    try {
      localStorage.setItem(SIDE_KEY, to)
    } catch {
      // kept for this page only
    }
  }
  /** The ticket's word to the user, where the ticket is hidden: maximised (P2). */
  const said = $derived(maximised ? ticket.said : null)
  let maximiseButton = $state<HTMLButtonElement>()
  /** A pop-up was open when Esc came down: the key is the pop-up's. */
  let popupAtEscape = false
  function escapeDown(event: KeyboardEvent): void {
    if (event.key !== 'Escape') return
    popupAtEscape = document.querySelector('[popover="auto"]:popover-open, dialog[open]') !== null
  }
  /** Esc, when nothing else took it: a control and a pop-up have it first. It takes the pinned window
   * away, wherever the focus is (the window is no pop-up that the browser closes), and only then
   * leaves the maximised panel. */
  function escapeUp(event: KeyboardEvent): void {
    if (event.key !== 'Escape' || event.defaultPrevented || popupAtEscape) return
    if (pinned) {
      event.preventDefault()
      pinned = false
      pointer = null
      return
    }
    if (!maximised) return
    event.preventDefault()
    onmaximise?.(false)
    void tick().then(() => maximiseButton?.focus({ preventScroll: true }))
  }
  /** The shift in words, for the table's legend line. */
  const ivWords = $derived(
    [
      `IV ${shiftLabel(store.shift)}`,
      Object.keys(store.ownShifts).length > 0 ? 'per expiration too' : null,
      floorShort(store.floored, store.optionLegs),
    ]
      .filter((part) => part !== null)
      .join(', '),
  )

  // ------------------------------------------------------------------ the controls
  const rangeIndex = $derived(
    store.choice.kind === 'set'
      ? ladderIndex(store.choice.percent)
      : store.spread === null
        ? 0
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

<svelte:window onkeydowncapture={escapeDown} onkeydown={escapeUp} />

<section
  class="payoff"
  class:collapsed={folded}
  class:maximised
  aria-labelledby="payoff-{id}"
  data-testid="payoff"
  data-view={view}
  data-maximised={maximised ? true : undefined}
>
  <h2 id="payoff-{id}" class="sr-only">Payoff</h2>
  {#if maximised && onmodel}
    <PayoffStrip {ticket} {model} {onmodel} />
  {/if}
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
      <span class="value date" title={dateText}
        ><span class="wide">{dateText}</span><span class="narrow">{narrowDate}</span></span
      >
    </label>
    <!-- Graph | Table, and maximise (decided 2026-12-11: in the date's row), as icons with their
         words as names (the plan of part B, 2026-12-13). -->
    <span class="views" role="group" aria-label="View">
      <button
        type="button"
        class="small icon"
        aria-pressed={view === 'graph'}
        aria-label="Graph"
        title="Graph: the lines over the price"
        onclick={() => onview?.('graph')}
        data-testid="payoff-view-graph"><Icon name="graph" /></button
      >
      <button
        type="button"
        class="small icon"
        aria-pressed={view === 'table'}
        aria-label="Table"
        title="Table: the profit and loss by price and date"
        onclick={() => onview?.('table')}
        data-testid="payoff-view-table"><Icon name="table" /></button
      >
    </span>
    {#if onmaximise}
      <button
        bind:this={maximiseButton}
        type="button"
        class="small icon"
        aria-pressed={maximised}
        aria-label="Maximise the payoff"
        title={maximised
          ? 'Back to the chain and the ticket (Esc)'
          : 'Maximise the payoff: the chain and the ticket hide (Esc returns)'}
        onclick={() => onmaximise(!maximised)}
        data-testid="payoff-maximise"><Icon name={maximised ? 'restore' : 'maximise'} /></button
      >
    {/if}
    <button
      type="button"
      class="small reset"
      aria-label="Reset"
      onclick={() => store.reset()}
      title="Reset: the date at now, no shift, the range auto"
      ><span class="wide">Reset</span><span class="narrow" aria-hidden="true">↺</span></button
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
        each line there. The arrows stop on the prices of the graph and on each strike, PageUp and
        PageDown move ten steps, Esc takes the pointer away.
      </p>
      <p>
        Date steps from now to the first expiry. IV shift adds volatility points to every contract's
        IV, or by expiration (⋯); the line at expiry and the line of now are without it. An IV is
        never shifted below 1 %: "floor" says that the shift is held there, and its title for how
        many legs, since a larger shift changes nothing more for those. Range sets how far the price
        axis reaches; a mark at an edge says where the line at expiry goes on. A double click or
        Delete takes the range back to auto and the shift to none; Reset takes all three back.
      </p>
      <p>
        BE are the breakevens at the first expiry and EM its expected move about the money: point at
        them for the whole list. Dashed verticals are strikes, their marks in the colour of calls or
        puts, lighter for long and darker for short; dotted ones breakevens, the solid one the price
        now; the band is the expected move. The probabilities are of the model chosen in the
        probabilities panel. Between two prices of an answer the values are read straight across;
        each strike is one of its prices, so the line at expiry keeps its corners. "estimated" says
        that a leg has no usable mid and is valued by the model.
      </p>
      <p>
        The values at the pointer stand in a window beside the graph. A click on the graph pins it
        there, and so does Enter; a second click, Esc, its close or a click elsewhere takes it away.
      </p>
      <p>
        Table lists the profit and loss of the whole ticket in dollars, by price and date: the line
        of the selected date at prices of the graph, on a round step and at each strike, for as many
        dates from now to the expiry as its width holds. The selected date is one of them, marked by
        its edges. The tints say profit and loss by their size; the row nearest the price and the
        rows of the strikes have an edge.
      </p>
      <p>
        Maximise gives the payoff the whole area, with the ticket's figures and the switch of the
        models above it; the values at the pointer then stand inside the graph, on the left. Pinned,
        a button (→) moves them to the other side. Esc takes a pinned window away, then returns.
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
    {#if oncollapse && !maximised}
      <CollapseButton name="the payoff" {collapsed} stays="the date's row" onchange={oncollapse} />
    {/if}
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
      <span
        class="value range"
        class:default={store.choice.kind === 'auto'}
        data-testid="payoff-range-value">{rangeShort(store.choice, store.spread)}</span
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
          title="Volatility points added to every contract's IV: {shiftText}. A double click or Delete: none"
          aria-label="IV shift"
          aria-valuetext={shiftText}
          data-testid="payoff-shift"
        />
        <!-- At the floor: a tinted edge, the words in the title and the slider's value (UI-06). -->
        <span
          class="value shift"
          class:default={store.shift === 0}
          class:floor={floor !== null}
          title={shiftText}
          data-testid="payoff-shift-value">{shiftShort(store.shift)}</span
        >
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
      <!-- The ticket's word to the user, where the maximised panel hides the ticket (P2; as the
           tabs of S5 had it, a949e55): read out at once, as in the ticket's line; its close is the
           ticket's. -->
      <span class="state said" role="alert" title={said} data-testid="payoff-said">{said}</span>
      <button
        type="button"
        class="hush"
        aria-label="Close the message of the ticket"
        title="Close the message"
        onclick={() => ticket.hush()}>×</button
      >
    {:else}
      <span class="state" title={chipTitle} data-testid="payoff-state">{chip}</span>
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
  {#if view === 'table'}
    {#if !folded}
      <PayoffTable
        {store}
        underlying={ticket.underlying}
        {maximised}
        {muted}
        {ivWords}
        {zone}
        badge={chip || said !== null ? badge : undefined}
      />
    {/if}
  {:else}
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
  {/if}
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
  inside={maximised ? windowSide : null}
  onside={chooseSide}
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
    {@const held = floorWords(
      store.floored.filter((one) => one.expiration === key),
      store.floored.find((one) => one.expiration === key)?.legs ?? 0,
    )}
    {@const points = own === undefined ? `as all, ${shiftLabel(store.shift)}` : shiftLabel(own)}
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
        aria-valuetext={held === null ? points : `${points}, ${held}`}
        data-testid="payoff-shift-{key}"
      />
      <span class="value shift" class:default={own === undefined}
        >{own === undefined ? 'as all' : shiftLabel(own)}</span
      >
      <!-- A place of its own, so that the word moves nothing. -->
      <span class="held" title={held ?? undefined} data-testid="payoff-floor-{key}"
        >{#if held !== null}<span class="floor">floor</span>{/if}</span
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
  /* Collapsed: the date's row alone. */
  .payoff.collapsed {
    flex: none;
  }
  .collapsed > .second,
  .collapsed > :global(.graph) {
    display: none;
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
  /* The range and the shift share the room with the levels: their sliders grow with it, up to
     360 px, and shrink to 96 (the owner's look of part B, 2026-12-13: a longer slider is easier
     to set; finer steps are a decision of their own). */
  .second > .range,
  .second > .shift {
    flex: 1 1 0;
    min-width: 0;
  }
  .second > .shift,
  .second > .shift > .control {
    justify-content: flex-end;
  }
  .second > .shift > .control {
    flex: 1 1 auto;
    min-width: 0;
  }
  .second input[type='range'] {
    flex: 1 1 auto;
    width: auto;
    min-width: 96px;
    max-width: 360px;
  }
  /* A control's name keeps one line while its slider shrinks ("IV shift" broke in two in WebKit,
     seen 2026-12-13). */
  .second .control > .muted {
    flex: none;
    white-space: nowrap;
  }
  .levels {
    flex: 1.2 1 0;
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
     from about 720 px with two breakevens). Narrower still the shift is "IV" and the sliders are
     near their least, so that the range and the shift keep one row (at 1024 by 600 the panel is
     462 px wide). */
  @container (width < 720px) {
    .levels {
      flex: 1 1 100%;
      order: 3;
      text-align: left;
    }
  }
  @container (width < 560px) {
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
  /* A shift that the floor of the IV holds (decided 2026-12-16): a tint and an edge, the text in
     the text's colour (UI-06). */
  .floor {
    background: color-mix(in srgb, var(--warn) 14%, transparent);
    border-radius: 3px;
    box-shadow: inset 0 0 0 1px var(--warn);
  }
  .value.shift.floor {
    text-align: center;
  }
  .held {
    width: 40px;
  }
  .held .floor {
    padding: 1px 6px;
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
  /* Graph | Table: one pair; maximise beside it. Pressed, the accent (as the switch of the models). */
  .views {
    display: inline-flex;
    flex: none;
  }
  .icon {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 26px;
    padding: 0;
  }
  .views .icon:first-child {
    border-radius: 3px 0 0 3px;
  }
  .views .icon:last-child {
    border-left: none;
    border-radius: 0 3px 3px 0;
  }
  .icon[aria-pressed='true'] {
    color: var(--on-accent);
    background: var(--accent);
    border-color: var(--accent);
  }
  /* The narrow forms of the date's row (the plan of part B): shown below 560 px. */
  .narrow {
    display: none;
  }
  @container (width < 560px) {
    .first .wide {
      display: none;
    }
    .first .narrow {
      display: inline;
    }
    .value.date {
      width: 118px;
    }
    .reset {
      width: 26px;
      padding: 0;
      font-size: 14px;
    }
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
