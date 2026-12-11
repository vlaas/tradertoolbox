<script lang="ts">
  // The ticket's figures in two rows (WP-1.7S, S3; WB-05, PRB-01; decided 2026-12-11), one
  // component: the ticket panel shows it under the legs, and part B of WP-1.7 makes it the strip of
  // the maximised payoff.
  //
  // - **The money row:** maximum profit and loss, buying power (BPR), extrinsic value (Ext) and
  //   the P/L now, as boxes; "∞" for unlimited, the signs kept. A profit or a loss is an edge of its
  //   box, never a colour of text (decided 2026-12-07).
  // - **The compact row:** the model's numbers, POP, CVaR and its third (E[P/L] of the
  //   market-implied model, P50 of the replica), each with the tag of its model (MI, PR; the owner,
  //   2026-12-11), then Δ, Γ, Θ and Vega. POP leads, in bold (PRB-01). Boxes as the money row's,
  //   lower: one row of seven at every width, a small label over its value (the owner at the look
  //   of S3, 2026-12-11; until then a line of labels and values, two lines below 720 px).
  // - **A value is never cut:** the figures are of a font of one width, so a value that is longer
  //   than its box holds takes a smaller type, by its count of characters against the box's width
  //   (`--chars`, a container query unit), down to 8 px; a box's title has its value too. The
  //   money row is fitted the same way (until the look of S3 it cut a value of seven figures at
  //   1024 wide). Below 8 px a value would end in "…"; a 300-condor ticket of SPX stays above it.
  // - **What is live:** the money and the Greeks are the totals, one state (the store's `totals`);
  //   each number of a model has its own state (`numberState`): a market-implied one by the time of
  //   its fit, a replica one with the totals. A number without a value is a dash, and why is in its
  //   title.
  // - **The expected P/L keeps its own accent** (decided 2026-12-01): it is no probability and no
  //   edge. The accent is the same whatever its sign, so it says no side.
  import { create } from '@bufbuild/protobuf'
  import { type Probability, ProbabilityKind, TicketSchema } from '../../gen/s3t/wire/v1/ticket_pb'
  import { unconfirmedWords } from '../../lib/chain/cells'
  import { timeZoned } from '../../lib/format'
  import { totalsLine } from '../../lib/ticket/live'
  import {
    compactOf,
    fullName,
    MARKET_IMPLIED,
    type Model,
    modelName,
    modelTag,
    numbersOf,
    numberText,
    numberTitle,
    shortName,
  } from '../../lib/ticket/numbers'
  import { greeksOf, totalsOf } from '../../lib/ticket/panel'
  import { shownZone } from '../../stores/settings.svelte'
  import type { TicketStore } from '../../stores/ticket.svelte'

  let { ticket, model }: { ticket: TicketStore; model: Model } = $props()
  const NOTHING = create(TicketSchema, {})
  const { POP, CVAR, EXPECTED_PL, P50 } = ProbabilityKind

  /** The evaluated ticket, when it is of the record's ticket. */
  const evaluated = $derived(
    ticket.ticket !== null && ticket.record !== null && ticket.ticket.id === ticket.record.id
      ? ticket.ticket
      : null,
  )
  const totals = $derived(evaluated?.totals)
  const zone = $derived(shownZone())
  const since = $derived(timeZoned(ticket.liveSinceUs, zone))
  const reasonWords = $derived(ticket.reason === null ? null : `Not live: ${ticket.reason}`)
  const totalsWords = $derived(
    evaluated === null || ticket.reason !== null ? null : totalsLine(ticket.totals, since),
  )
  const totalsOld = $derived(
    ticket.reason !== null || ticket.totals.state === 'stale' || ticket.behind,
  )
  const totalsTitle = $derived(
    totalsWords ??
      reasonWords ??
      (ticket.behind ? 'The figures are of the ticket before the last edit' : undefined),
  )

  const boxes = $derived(totalsOf(evaluated ?? NOTHING))
  const money = $derived([boxes.profit, boxes.loss, boxes.power, boxes.extrinsic, boxes.pnl])
  const greeks = $derived(greeksOf(totals))
  /** With a later expiration the figures at the first expiry are values of the pricing model. */
  const modelValues = $derived(evaluated?.payoff !== undefined && !evaluated.payoff.exact)

  /** The places of the model's numbers, in the order of the row: a number that is not there yet
   * (no ticket, or none of this model) keeps its place with a dash. */
  const slots = $derived.by(() => {
    const kinds = model === MARKET_IMPLIED ? [POP, CVAR, EXPECTED_PL] : [POP, CVAR, P50]
    const main = compactOf(numbersOf(evaluated?.probability ?? [], model).main)
    const placed = kinds.map((kind) => ({ kind, p: main.find((one) => one.kind === kind) ?? null }))
    const rest = main.filter((one) => !kinds.includes(one.kind))
    return [...placed, ...rest.map((p) => ({ kind: p.kind, p }))]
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
    return totalsLine(ticket.totals, since) ?? unconfirmedWords(since)
  }

  function missingWords(kind: ProbabilityKind): string {
    const name = `${shortName(kind)}, ${modelName(model).toLowerCase()}`
    return evaluated === null ? `${name}: no ticket yet` : `${name}: not given for this ticket`
  }
</script>

<div class="figures" class:old={totalsOld} title={totalsTitle} data-testid="ticket-totals">
  <div class="money">
    {#each money as box, i (box.label)}
      <div class="box {box.tone ?? ''}" title={box.title}>
        <span class="label"
          >{box.label}{#if modelValues && i < 2}<abbr title="Values of the pricing model">m</abbr
            >{/if}</span
        >
        <span class="value mono" style:--chars={box.text.length}>{box.text}</span>
      </div>
    {/each}
  </div>
  <div class="compact">
    <dl class="numbers" aria-label="{modelName(model)} numbers">
      {#each slots as slot (slot.kind)}
        {@const p = slot.p}
        {#if p !== null}
          <div
            class="number"
            class:lead={p.kind === POP}
            class:old={old(p)}
            data-testid="number-{p.model}-{ProbabilityKind[p.kind]}"
            data-state={ticket.numberState(p)}
            title={numberTitle(p, whyOld(p), zone)}
          >
            <dt>
              {shortName(p.kind)}<span class="tag">{modelTag(p.model)}</span
              >{#if p.estimated || p.unreliable}<sup
                  >{#if p.estimated}<abbr title="An input is an estimate">e</abbr
                    >{/if}{#if p.unreliable}<abbr title="The model is weak here: see its notes"
                      >!</abbr
                    >{/if}</sup
                >{/if}
            </dt>
            <dd aria-label="{fullName(p)}: {numberText(p) || p.reason}">
              {#if numberText(p) !== ''}
                <span
                  class="value mono"
                  class:accent={p.kind === EXPECTED_PL}
                  style:--chars={numberText(p).length}>{numberText(p)}</span
                >
              {:else}
                <!-- No value: a dash, and why in the title and the information box. -->
                <span class="value mono none" title={p.reason} data-testid="reason">—</span>
              {/if}
            </dd>
          </div>
        {:else}
          <div
            class="number"
            class:lead={slot.kind === POP}
            data-testid="number-{model}-{ProbabilityKind[slot.kind]}"
            data-state="none"
            title={missingWords(slot.kind)}
          >
            <dt>{shortName(slot.kind)}<span class="tag">{modelTag(model)}</span></dt>
            <dd aria-label={missingWords(slot.kind)}><span class="value mono none">—</span></dd>
          </div>
        {/if}
      {/each}
    </dl>
    <dl class="greeks" class:stale={totalsOld}>
      {#each greeks as box (box.label)}
        <div class="number" title="{box.title}: {box.text}">
          <dt>{box.label}</dt>
          <dd><span class="value mono" style:--chars={box.text.length}>{box.text}</span></dd>
        </div>
      {/each}
    </dl>
  </div>
</div>

<style>
  .figures {
    display: grid;
    gap: var(--space-2);
    min-width: 0;
    container: figures / inline-size;
  }
  .money {
    display: grid;
    grid-template-columns: repeat(5, minmax(0, 1fr));
    gap: var(--space-2);
  }
  .box {
    display: grid;
    grid-template-rows: 13px 17px;
    align-content: start;
    gap: 1px;
    min-width: 0;
    padding: 2px var(--space-3) 3px;
    background: var(--bg);
    border: 1px solid var(--grid);
    border-radius: 4px;
    /* Its own width is what its value is fitted to, as in the compact row. */
    container-type: inline-size;
  }
  .box .label {
    overflow: hidden;
    font-size: 11px;
    line-height: 13px;
    color: var(--muted);
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .box .value {
    overflow: hidden;
    font-size: clamp(8px, calc(100cqi / (var(--chars, 6) * 0.61)), 13px);
    font-weight: 600;
    line-height: 17px;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  /* A profit or a loss: a coloured edge of its box, the words in its label. */
  .box.profit {
    border-left: 3px solid var(--profit);
  }
  .box.loss {
    border-left: 3px solid var(--loss);
  }
  .figures.old .box {
    background: var(--stale-row);
  }
  .figures.old .box .value {
    color: var(--muted);
  }
  /* The compact row: boxes as the money row's, lower (the owner, 2026-12-11): the model's three
     and the four Greeks, one row of seven at every width, a small label over its value. */
  .compact {
    display: grid;
    grid-template-columns: minmax(0, 3.25fr) minmax(0, 3.85fr);
    gap: var(--space-2);
    min-width: 0;
  }
  dl {
    display: grid;
    grid-auto-columns: minmax(0, 1fr);
    grid-auto-flow: column;
    gap: var(--space-2);
    min-width: 0;
    margin: 0;
  }
  /* The widths follow the lengths the figures reach: the CVaR and the Vega of a large ticket are
     the longest, Γ the shortest (a value that is longer still takes a smaller type, below). */
  .numbers {
    grid-template-columns: minmax(0, 1fr) minmax(0, 1.25fr) minmax(0, 1fr);
  }
  .greeks {
    grid-template-columns: minmax(0, 0.9fr) minmax(0, 0.8fr) minmax(0, 1fr) minmax(0, 1.15fr);
  }
  .number {
    display: grid;
    grid-template-rows: 11px 14px;
    min-width: 0;
    padding: 1px var(--space-2);
    white-space: nowrap;
    background: var(--bg);
    border: 1px solid var(--grid);
    border-radius: 4px;
    /* Its own width is what its value is fitted to. */
    container-type: inline-size;
  }
  dt {
    overflow: hidden;
    font-size: 10px;
    line-height: 11px;
    color: var(--muted);
    text-overflow: ellipsis;
  }
  dd {
    margin: 0;
    overflow: hidden;
    line-height: 14px;
    text-overflow: ellipsis;
  }
  /* A mono figure is 0.6 of its type wide a character: the type is what the box holds, at most
     12 px (13 for POP), at least 8. */
  .value {
    font-size: clamp(8px, calc(100cqi / (var(--chars, 6) * 0.61)), 12px);
    font-weight: 600;
  }
  /* POP leads (PRB-01). */
  .lead .value {
    font-size: clamp(8px, calc(100cqi / (var(--chars, 6) * 0.61)), 13px);
    font-weight: 700;
  }
  .value.none {
    color: var(--muted);
    font-weight: 400;
  }
  /* The model's tag: a smaller type on the label's line (the owner, 2026-12-12: lowered, it did
     not fit the box), apart from the raised marks of an estimate and a weak model. */
  .tag {
    margin-left: 1px;
    font-size: 8px;
    /* Its own small line: with the label's, the line was a pixel higher than its row. */
    line-height: 1;
    letter-spacing: 0.02em;
  }
  sup {
    line-height: 0;
  }
  abbr {
    margin-left: 2px;
    font-size: 10px;
    color: var(--muted);
    text-decoration: none;
  }
  .accent {
    color: var(--accent);
  }
  /* Not live: its tint and its value muted, why in its title. A number of a model by its own
     state; the Greeks with the totals. */
  .number.old,
  .greeks.stale .number {
    background: var(--stale-row);
  }
  .number.old .value,
  .greeks.stale .value {
    color: var(--muted);
  }
</style>
