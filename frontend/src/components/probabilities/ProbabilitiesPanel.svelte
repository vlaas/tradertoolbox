<script lang="ts">
  // The probabilities of the working ticket (WP-1.6; PRB-01, PRB-05, PRB-06; product definition
  // 6.3 and 6.4): one column with a switch between the two models, never both at once and never
  // mixed (GEN-06). The market-implied model comes first and the platform's replica second, POP
  // leads in each, and every number says whose it is: the caption of the block names the model,
  // and each number's name and title carry it.
  //
  // - **What the backend sends is shown with each number:** its value or the reason it has none;
  //   "e" for an estimated input and "!" for a model that is weak here, with their notes; the
  //   time of its data; the broker's figures of a replica number; the fit of a market-implied
  //   one. The long texts, the notes and the assumptions are behind the information icon, as the
  //   chain has them.
  // - **What is live** is the store's (`numberState`): a market-implied number by the time of its
  //   fit, a replica number with the totals. The panel draws it and has no rule of its own.
  // - **The expected P/L is no probability and no edge** (decided 2026-12-01): its own accent, and
  //   its note says what it is.
  // - **Early assignment** (PRB-06) is of no model: it stands apart, below the switch's numbers.
  import type { Probability } from '../../gen/s3t/wire/v1/ticket_pb'
  import { ProbabilityKind } from '../../gen/s3t/wire/v1/ticket_pb'
  import { unconfirmedWords } from '../../lib/chain/cells'
  import { fixed } from '../../lib/chain/figures'
  import { dateTime, timeZoned } from '../../lib/format'
  import { totalsLine } from '../../lib/ticket/live'
  import {
    assumptionsOf,
    fullName,
    kindName,
    type Level,
    levelCell,
    levelMark,
    levelWords,
    MARKET_IMPLIED,
    type Model,
    MODELS,
    modelName,
    notesOf,
    numbersOf,
    numberText,
    REPLICA,
    timesOf,
  } from '../../lib/ticket/numbers'
  import { assignmentOf } from '../../lib/ticket/panel'
  import { shownZone } from '../../stores/settings.svelte'
  import type { TicketStore } from '../../stores/ticket.svelte'
  import { scrollable } from '../../lib/scrollable'
  import PanelHeader from '../PanelHeader.svelte'

  let {
    ticket,
    model,
    onmodel,
  }: { ticket: TicketStore; model: Model; onmodel: (model: Model) => void } = $props()
  const id = $props.id()

  const evaluated = $derived(
    ticket.ticket !== null && ticket.record !== null && ticket.ticket.id === ticket.record.id
      ? ticket.ticket
      : null,
  )
  const shown = $derived(numbersOf(evaluated?.probability ?? [], model))
  const own = $derived(
    [...shown.main, ...shown.levels.flatMap((level) => [level.below, level.touch])].filter(
      (p): p is Probability => p !== null,
    ),
  )
  const assignments = $derived((evaluated?.assignment ?? []).map(assignmentOf))

  const zone = $derived(shownZone())
  const since = $derived(timeZoned(ticket.liveSinceUs, zone))
  const reasonWords = $derived(ticket.reason === null ? null : `Not live: ${ticket.reason}`)
  const chip = $derived(reasonWords ?? (ticket.behind ? 'updating' : ''))

  /** The caption of the block: the time of what its numbers rest on. The switch above names the
   * model (the owner, 2026-12-07: the name did not fit beside the time); the caption's title, and
   * every number's title and accessible name, say it too. */
  const caption = $derived.by(() => {
    const lead = shown.main[0]
    if (lead === undefined) return ''
    if (model === MARKET_IMPLIED && lead.fitAtUs !== undefined) {
      return `Smile @ ${timeZoned(lead.fitAtUs, zone)}`
    }
    if (model === REPLICA && lead.ivTimeUs !== undefined) {
      return `IV @ ${dateTime(lead.ivTimeUs, zone)}`
    }
    return ''
  })

  function old(p: Probability): boolean {
    return ticket.behind || ticket.numberState(p) === 'stale'
  }

  /** Why a number is not live, in words; the rule that judged it is the store's. */
  function whyOld(p: Probability): string | undefined {
    if (reasonWords !== null) return reasonWords
    if (ticket.behind) return 'Of the ticket before the last edit'
    if (ticket.numberState(p) !== 'stale') return undefined
    if (p.model === MARKET_IMPLIED) {
      return (p.notLive ?? 0) > 0
        ? `Its fit took ${p.notLive} quotes that the stream has not confirmed since it came back at ${since}`
        : `Its smile was fitted before the stream came back at ${since}`
    }
    return totalsLine(ticket.totals, evaluated?.leg.length ?? 0, since) ?? unconfirmedWords(since)
  }

  function title(p: Probability): string {
    const parts = [fullName(p)]
    if (numberText(p) === '' && p.reason !== '') parts.push(`no value: ${p.reason}`)
    if (p.horizonUs !== undefined) parts.push(`at ${dateTime(p.horizonUs, zone)}, the first expiry`)
    const why = whyOld(p)
    if (why) parts.push(why)
    if (p.estimated) parts.push('an input is an estimate')
    if (p.unreliable) parts.push('the model is weak here')
    for (const note of p.note) parts.push(note)
    return parts.join('. ')
  }

  function levelOld(level: Level): boolean {
    return [level.below, level.touch].some((p) => p !== null && old(p))
  }
</script>

<section class="probabilities" aria-labelledby="probabilities-{id}" data-testid="probabilities">
  <PanelHeader id="probabilities-{id}" title="Probabilities" {chip}>
    {#snippet info()}
      <p>
        Two models, one at a time. <strong>Market-implied</strong>: the risk-neutral distribution of
        the expiration's fitted smile, summed exactly, with no simulation.
        <strong>Platform replica</strong>: the broker platform's rules, replicated from captures of
        its numbers, on the broker's IV figures. Neither is a real-world probability.
      </p>
      <p>
        e: an input is an estimate. !: the model is known to be weak here. Muted: not live, as said
        when pointed at.
      </p>
      {#each shown.main as p (p.kind)}
        <p class="head">{fullName(p)}: {numberText(p) || p.reason}</p>
        {#if p.estimated || p.unreliable}
          <p class="muted">
            {[
              p.estimated ? 'an input is an estimate' : '',
              p.unreliable ? 'the model is weak here' : '',
            ]
              .filter((part) => part !== '')
              .join('; ')}
          </p>
        {/if}
        <ul>
          {#each p.note as note, i (i)}<li>{note}</li>{/each}
          {#each timesOf(p, zone) as time, i (i)}<li class="muted">{time}</li>{/each}
        </ul>
      {/each}
      {#if shown.levels.length > 0}
        <p class="head">Below, above and touch</p>
        <ul>
          {#each notesOf(shown.levels
              .flatMap((l) => [l.below, l.touch])
              .filter((p): p is Probability => p !== null)) as note, i (i)}
            <li>{note}</li>
          {/each}
        </ul>
      {/if}
      {#if own.length > 0}
        <p class="head">What the model assumes</p>
        <ul>
          {#each assumptionsOf(own) as line, i (i)}<li>{line}</li>{/each}
        </ul>
      {/if}
      {#if assignments.length > 0}
        <p class="head">Early assignment</p>
        <p>
          Of the short options that can be exercised early: low, watch or high, with the dollars at
          stake. Never a percentage.
        </p>
        <ul>
          {#each evaluated?.assignment ?? [] as a, i (i)}
            {#each a.note as note, j (j)}<li>{assignmentOf(a).what}: {note}</li>{/each}
          {/each}
        </ul>
      {/if}
    {/snippet}
  </PanelHeader>

  <div class="switch" role="group" aria-label="Model">
    {#each MODELS as one (one)}
      <button
        type="button"
        aria-pressed={model === one}
        data-testid="model-{one}"
        onclick={() => onmodel(one)}>{modelName(one)}</button
      >
    {/each}
  </div>

  <div class="body" data-model={model} {@attach scrollable}>
    {#if evaluated === null}
      <p class="muted say">No ticket yet.</p>
    {:else if own.length === 0}
      <p class="muted say">
        The {modelName(model).toLowerCase()} model has no numbers for this ticket.
      </p>
    {:else}
      <p
        class="caption muted"
        data-testid="model-caption"
        title="{modelName(model)}{shown.main[0] && whyOld(shown.main[0])
          ? `: ${whyOld(shown.main[0])}`
          : ''}"
      >
        {caption}{#if shown.main[0] && old(shown.main[0])}{caption === ''
            ? 'Not live'
            : ' · not live'}{/if}
      </p>
      <dl class="numbers">
        {#each shown.main as p (p.kind)}
          <div
            class="number"
            class:lead={p.kind === ProbabilityKind.POP}
            class:old={old(p)}
            data-testid="number-{p.model}-{ProbabilityKind[p.kind]}"
            data-state={ticket.numberState(p)}
            title={title(p)}
          >
            <!-- A weak model is marked at the name, raised: after the value it looked like a
                 number that did not fit (the owner, 2026-12-07). -->
            <dt>
              {kindName(p.kind)}{#if p.estimated || p.unreliable}<sup
                  >{#if p.estimated}<abbr title="An input is an estimate">e</abbr
                    >{/if}{#if p.unreliable}<abbr title="The model is weak here: see its notes"
                      >!</abbr
                    >{/if}</sup
                >{/if}
            </dt>
            <dd aria-label="{fullName(p)}: {numberText(p) || p.reason}">
              {#if numberText(p) !== ''}
                <span class="value mono" class:accent={p.kind === ProbabilityKind.EXPECTED_PL}
                  >{numberText(p)}</span
                >
              {:else}
                <!-- No value: a dash, and why in the title and the information box. -->
                <span class="value mono none" title={p.reason} data-testid="reason">—</span>
              {/if}
            </dd>
          </div>
        {/each}
      </dl>
      {#if shown.levels.length > 0}
        <p class="caption muted">
          Percent, at {shown.horizonUs === undefined
            ? 'the first expiration'
            : dateTime(shown.horizonUs, zone)}
        </p>
        <table class="figures levels">
          <thead>
            <tr><th class="text">Price</th><th>Below</th><th>Above</th><th>Touch</th></tr>
          </thead>
          <tbody>
            {#each shown.levels as level (`${level.of}|${level.level}`)}
              <tr class:old={levelOld(level)} title={level.below ? title(level.below) : undefined}>
                <td class="text">
                  <abbr title={levelWords(level.of)}>{levelMark(level.of)}</abbr>
                  <span class="mono">{fixed(level.level, 2)}</span>
                  {#if level.below?.estimated || level.touch?.estimated}<abbr
                      title="An input is an estimate">e</abbr
                    >{/if}
                  {#if level.below?.unreliable || level.touch?.unreliable}<abbr
                      title="The model is weak here">!</abbr
                    >{/if}
                </td>
                <td>{levelCell(level.below)}</td>
                <td>{levelCell(level.below, true)}</td>
                <td>{levelCell(level.touch)}</td>
              </tr>
            {/each}
          </tbody>
        </table>
      {/if}
    {/if}
    {#if evaluated !== null && (assignments.length > 0 || evaluated.europeanFormula)}
      <p class="caption muted assignment-head">Early assignment, of no model</p>
      {#if evaluated.europeanFormula}
        <p class="muted small">
          Valued as if no option could be exercised early (the European formula).
        </p>
      {/if}
      <ul class="assignments">
        {#each assignments as line, i (i)}
          <li data-testid="assignment">
            <span class="mono">{line.what}</span>
            <span
              class="level {line.level === 'high'
                ? 'error'
                : line.level === 'watch'
                  ? 'warn'
                  : line.level === 'low'
                    ? 'ok'
                    : ''}">{line.state}</span
            >
            <span class="muted">{line.text}</span>
          </li>
        {/each}
      </ul>
    {/if}
  </div>
</section>

<style>
  .probabilities {
    display: flex;
    flex-direction: column;
    container: probabilities / inline-size;
    min-width: 0;
    min-height: 0;
    background: var(--panel);
    border: 1px solid var(--border);
    border-radius: 4px;
  }
  .switch {
    display: flex;
    flex: none;
    margin: var(--space-3) var(--space-4) 0;
  }
  .switch button {
    flex: 1 1 0;
    min-width: 0;
    height: 26px;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    border-radius: 0;
  }
  .switch button:first-child {
    border-radius: 3px 0 0 3px;
  }
  .switch button:last-child {
    border-left: none;
    border-radius: 0 3px 3px 0;
  }
  .switch button[aria-pressed='true'] {
    color: var(--on-accent);
    background: var(--accent);
    border-color: var(--accent);
  }
  /* The numbers keep a margin from the edge on the right, where their units stand. */
  .body {
    flex: 1 1 auto;
    min-height: 0;
    overflow-y: auto;
    padding: var(--space-3) var(--space-5) var(--space-4) var(--space-4);
  }
  .say,
  .caption {
    margin: 0 0 var(--space-2);
    font-size: 12px;
  }
  .caption {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .numbers {
    margin: 0 0 var(--space-3);
  }
  .number {
    display: flex;
    align-items: baseline;
    justify-content: space-between;
    gap: var(--space-3);
    padding: var(--space-2) 0;
    border-bottom: 1px solid var(--grid);
  }
  .number dt {
    flex: 0 1 auto;
    color: var(--muted);
  }
  .number dd {
    min-width: 0;
    margin: 0;
    text-align: right;
    white-space: nowrap;
  }
  .number dt {
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  /* A narrow column: the values in a smaller type, so that every unit fits. */
  @container probabilities (width < 260px) {
    .value {
      font-size: 13px;
    }
    .lead .value {
      font-size: 15px;
    }
  }
  .value {
    font-size: 15px;
    font-weight: 600;
  }
  .lead .value {
    font-size: 18px;
  }
  .value.none {
    color: var(--muted);
  }
  sup {
    margin-left: 1px;
    line-height: 0;
  }
  /* The expected P/L: its own accent, apart from the probabilities (decided 2026-12-01). */
  .accent {
    color: var(--accent);
  }
  .number.old {
    background: var(--stale-row);
  }
  .number.old .value {
    color: var(--muted);
  }
  abbr {
    margin-left: 2px;
    font-size: 10px;
    color: var(--muted);
    text-decoration: none;
  }
  .levels {
    width: 100%;
    margin-bottom: var(--space-3);
    font-size: 12px;
    table-layout: fixed;
  }
  .levels th,
  .levels td {
    padding: 2px 0 2px var(--space-2);
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .levels th:first-child,
  .levels td:first-child {
    width: 40%;
    padding-left: 0;
  }
  .levels tr.old td {
    color: var(--muted);
    background: var(--stale-row);
  }
  .assignment-head {
    margin-top: var(--space-3);
  }
  .small {
    margin: 0 0 var(--space-2);
    font-size: 11px;
  }
  .assignments {
    display: grid;
    gap: var(--space-2);
    margin: 0;
    padding: 0;
    font-size: 12px;
    list-style: none;
  }
  .assignments li {
    display: flex;
    flex-wrap: wrap;
    gap: var(--space-1) var(--space-3);
  }
  .head {
    margin-top: var(--space-4);
    font-weight: 600;
  }
  ul {
    margin: 0 0 var(--space-3);
    padding-left: var(--space-5);
  }
</style>
