<script lang="ts">
  // The probabilities of the working ticket (WP-1.6; PRB-01, PRB-05, PRB-06; product definition
  // 6.3 and 6.4): one column with a switch between the two models, never both at once and never
  // mixed (GEN-06). The market-implied model comes first and the platform's replica second, and
  // every number says whose it is: the caption's title names the model, and each number's title.
  //
  // - **No header, and no main numbers** (WP-1.7S, S3; decided 2026-12-11): the switch and the
  //   information icon are its first row, its state is in its caption, and the model's POP, CVaR
  //   and third number stand in the ticket's compact row (`TicketFigures`), where POP leads
  //   (PRB-01). Their notes, times and assumptions stay in the information box here. The column
  //   keeps the levels and early assignment.
  // - **Collapsed** (WP-1.7S, S5 changed; decided 2026-12-13, owner) only where it stands under the
  //   ticket (the right side narrower than 720 px): the switch row stays, since the payoff's
  //   probabilities follow the switch. Beside the ticket collapsing frees no height, so neither the
  //   button nor a kept collapse acts there.
  //
  // - **What the backend sends is shown with each number:** its value or the reason it has none;
  //   "e" for an estimated input and "!" for a model that is weak here, with their notes; the
  //   time of its data; the broker's figures of a replica number; the fit of a market-implied
  //   one. The long texts, the notes and the assumptions are behind the information icon, as the
  //   chain has them.
  // - **What is live** is the store's (`numberState`): a market-implied number by the time of its
  //   fit, a replica number with the totals. The panel draws it and has no rule of its own.
  // - **The expected P/L is no probability and no edge** (decided 2026-12-01): its note here says
  //   what it is; its own accent is in the ticket's compact row.
  // - **Early assignment** (PRB-06) is of no model: it stands apart, below the levels, and is live
  //   with the totals (WP-1.7R, part 3b): it reads the price of the underlying and of the legs.
  // - **Without a number the column says why** (the same part; it was blank): the reason of the
  //   model's first number, as for shares alone.
  import type { Probability } from '../../gen/s3t/wire/v1/ticket_pb'
  import { unconfirmedWords } from '../../lib/chain/cells'
  import { fixed } from '../../lib/chain/figures'
  import { dateTime, timeZoned } from '../../lib/format'
  import { totalsLine } from '../../lib/ticket/live'
  import {
    assumptionsOf,
    fullName,
    type Level,
    levelCell,
    levelMark,
    levelWords,
    MARKET_IMPLIED,
    type Model,
    modelName,
    notesOf,
    numbersOf,
    numberText,
    numberTitle,
    REPLICA,
    timesOf,
  } from '../../lib/ticket/numbers'
  import { assignmentOf } from '../../lib/ticket/panel'
  import { shownZone } from '../../stores/settings.svelte'
  import type { TicketStore } from '../../stores/ticket.svelte'
  import { scrollable } from '../../lib/scrollable'
  import CollapseButton from '../CollapseButton.svelte'
  import InfoButton from '../InfoButton.svelte'
  import ModelSwitch from './ModelSwitch.svelte'

  let {
    ticket,
    model,
    onmodel,
    collapsed = false,
    oncollapse,
  }: {
    ticket: TicketStore
    model: Model
    onmodel: (model: Model) => void
    /** The person has collapsed the panel: the switch row stays, where it stands under the ticket. */
    collapsed?: boolean
    oncollapse?: (to: boolean) => void
  } = $props()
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

  /** The caption of the block: the time of what its numbers rest on. The switch above names the
   * model (the owner, 2026-12-07: the name did not fit beside the time); the caption's title, and
   * every number's title and accessible name, say it too. Its state follows it (WP-1.7S, S3: the
   * header's chip until then). */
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
  /** The state after the caption: why the model's numbers are not live. */
  const state = $derived.by(() => {
    if (reasonWords !== null) return reasonWords
    if (ticket.behind) return 'updating'
    const lead = shown.main[0]
    return lead !== undefined && old(lead) ? 'not live' : ''
  })
  const captionText = $derived(
    caption === ''
      ? state.charAt(0).toUpperCase() + state.slice(1)
      : state === ''
        ? caption
        : `${caption} · ${state}`,
  )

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
    return totalsLine(ticket.totals, since) ?? unconfirmedWords(since)
  }

  function title(p: Probability | null, above = false): string | undefined {
    return p === null ? undefined : numberTitle(p, whyOld(p), zone, above)
  }

  /** What a level is, for the cell of its price: "A short strike: 5900.00". */
  function levelTitle(level: Level): string {
    const words = levelWords(level.of)
    return `${words.charAt(0).toUpperCase()}${words.slice(1)}: ${fixed(level.level, 2)}`
  }

  /** Why the model has no number to show here; null where it has one. */
  const noNumbers = $derived(
    shown.levels.length === 0 && shown.main.every((p) => numberText(p) === '')
      ? (shown.main.find((p) => p.reason !== '')?.reason ?? null)
      : null,
  )

  /** Why early assignment is not live, in words: it goes with the totals. Null while it is. */
  const assignmentOld = $derived(
    reasonWords ??
      (ticket.behind
        ? 'Of the ticket before the last edit'
        : ticket.totals.state === 'stale'
          ? (totalsLine(ticket.totals, since) ?? unconfirmedWords(since))
          : null),
  )

  function levelOld(level: Level): boolean {
    return [level.below, level.touch].some((p) => p !== null && old(p))
  }
</script>

<section
  class="probabilities"
  class:collapsed
  aria-labelledby="probabilities-{id}"
  data-testid="probabilities"
>
  <h2 id="probabilities-{id}" class="sr-only">Probabilities</h2>
  <div class="first">
    <ModelSwitch {model} {onmodel} />
    <InfoButton label="About Probabilities">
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
    </InfoButton>
    {#if oncollapse}
      <span class="collapsing">
        <CollapseButton
          name="the probabilities"
          {collapsed}
          stays="the switch of the models"
          onchange={oncollapse}
        />
      </span>
    {/if}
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
        {captionText}
      </p>
      {#if noNumbers !== null}
        <p class="muted say" data-testid="no-numbers">No number: {noNumbers}</p>
      {/if}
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
              <tr class:old={levelOld(level)}>
                <td class="text" title={levelTitle(level)}>
                  <abbr title={levelWords(level.of)}>{levelMark(level.of)}</abbr>
                  <span class="mono">{fixed(level.level, 2)}</span>
                  {#if level.below?.estimated || level.touch?.estimated}<abbr
                      title="An input is an estimate">e</abbr
                    >{/if}
                  {#if level.below?.unreliable || level.touch?.unreliable}<abbr
                      title="The model is weak here">!</abbr
                    >{/if}
                </td>
                <td title={title(level.below)}>{levelCell(level.below)}</td>
                <td title={title(level.below, true)}>{levelCell(level.below, true)}</td>
                <td title={title(level.touch)}>{levelCell(level.touch)}</td>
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
          <li
            class:old={assignmentOld !== null}
            title={assignmentOld ?? undefined}
            data-testid="assignment"
          >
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
    position: relative;
    display: flex;
    flex-direction: column;
    min-width: 0;
    min-height: 0;
    background: var(--panel);
    border: 1px solid var(--border);
    border-radius: 4px;
  }
  /* The first row: the switch of the models and the information icon (decided 2026-12-11). */
  .first {
    display: flex;
    flex: none;
    align-items: center;
    gap: var(--space-3);
    margin: var(--space-3) var(--space-4) 0;
  }
  /* Collapsing acts only where the panel stands under the ticket: the nearest container is the
     workbench's right side, which stacks them below 720 px. */
  .collapsing {
    display: none;
  }
  @container (width < 720px) {
    .collapsing {
      display: contents;
    }
    .collapsed > .body {
      display: none;
    }
    .collapsed > .first {
      margin-bottom: var(--space-3);
    }
  }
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
  .assignments li.old {
    color: var(--muted);
    background: var(--stale-row);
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
