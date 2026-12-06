<script lang="ts">
  // The row of an expiration in the chain's list (WB-01): the date, the days to it, its kind, an
  // IV and the expected move. The same row heads the strikes of an open expiration. A click and
  // the keys are the grid's (`ChainGrid.svelte`): the row only says where it is, `data-at`.
  //
  // - "AM" marks an AM-settled expiration, and nothing marks a PM-settled one; the root and the
  //   rest are in the row's details, its title (decided 2026-12-03). The root is also written in
  //   the row of an open expiration, and where two expirations have the same date and settlement.
  // - The IV is the surface's at the money, the application's own. Where there is none it is the
  //   broker's IV of the expiration, marked "b": the two are never mixed, so the row says which
  //   it shows. The expected move by the broker's IV is marked the same way (a row that is not
  //   stated has no other; WP-1.4D).
  // - The date is written in numbers, `2026-12-18` (the owner, 2026-12-04).
  // - The last trading instant (decided 2026-12-04, item 16) is in the details always; on the
  //   last day the row says "until 16:00" with its zone, and after that instant "closed".
  // - A note of the expiration is a mark in its row, with the texts in its title (item 15).
  // - A closed expiration says how many legs of the working ticket it has (item 18).
  // - The open interest is collected once a day (SUB-06): the head of an open expiration says of
  //   which day its figures are, or that they are being collected, while the column is shown. A
  //   sweep that could not be sent says "not collected, asked again" (decided 2026-12-05).
  // - The IV of the app's own is of a fit (UI-05; decided 2026-12-05): it is muted while that fit
  //   is older than the session of the stream or counted quotes that were not live, and the
  //   details name the fit's time.
  import type { ChainExpiration } from '../../gen/s3t/wire/v1/chain_pb'
  import { fitState } from '../../lib/chain/cells'
  import {
    daysBetween,
    fixed,
    ivText,
    kindText,
    kindWords,
    lastTrading,
  } from '../../lib/chain/figures'
  import { dateTime, hmZoned, MISSING, timeZoned } from '../../lib/format'
  import { shownZone } from '../../stores/settings.svelte'

  let {
    expiration,
    today,
    nowUs = undefined,
    open,
    interest = false,
    since = null,
    legs = 0,
    notes = undefined,
    root = false,
    index,
    active,
    top = null,
  }: {
    expiration: ChainExpiration
    /** The New York date of the data. */
    today: string
    /** The time of the data, for the last trading instant. */
    nowUs?: number
    open: boolean
    /** The column of the open interest is shown: the row says of which day it is. */
    interest?: boolean
    /** Since when a receipt is live; null while nothing of the chain is judged by its receipt. */
    since?: number | null
    /** The legs of the working ticket in this expiration; shown by a closed one. */
    legs?: number
    /** The texts of its notes: its own and those of the view. */
    notes?: readonly string[]
    /** Show the root in the row: another expiration has the same date and settlement. An open
     * expiration shows it always. */
    root?: boolean
    /** Its place among the items of the list, from 0. */
    index: number
    /** The keyboard's position is on this row. */
    active: boolean
    /** Where the row lies in the list, in px; null for the head of an open expiration. */
    top?: number | null
  } = $props()

  const days = $derived(today === '' ? null : daysBetween(today, expiration.date))
  const own = $derived(expiration.atmIv !== undefined)
  const iv = $derived(own ? expiration.atmIv : expiration.brokerIv)
  const byBroker = $derived(expiration.expectedMoveMethod === 'broker iv')
  const trading = $derived(lastTrading(expiration.stopsTradingAtUs, nowUs, today))
  const collected = $derived(
    expiration.openInterestUnsent
      ? 'not collected, asked again'
      : expiration.openInterestSweeping
        ? 'being collected'
        : expiration.openInterestDay !== ''
          ? `of ${expiration.openInterestDay}`
          : '',
  )
  const fit = $derived(fitState(expiration, since))
  const fitWords = $derived.by(() => {
    if (expiration.smileAtUs === undefined) return ''
    const at = `fit of ${timeZoned(expiration.smileAtUs, shownZone())}`
    if (fit === 'old') return `${at}, older than the stream's session`
    const quotes = expiration.smileNotLive === 1 ? 'quote' : 'quotes'
    return fit === 'unconfirmed'
      ? `${at}, with ${expiration.smileNotLive} ${quotes} that were not confirmed`
      : at
  })
  const details = $derived.by(() => {
    const parts = [`${expiration.root}, ${expiration.settlement.toUpperCase()}-settled`]
    if (expiration.stopsTradingAtUs !== undefined) {
      parts.push(`trades until ${dateTime(expiration.stopsTradingAtUs, shownZone())}`)
    }
    if (expiration.settlesAtUs !== undefined) {
      parts.push(`settles ${dateTime(expiration.settlesAtUs, shownZone())}`)
    }
    if (kindWords(expiration.kind)) parts.push(kindWords(expiration.kind))
    if (expiration.multiplier !== 100) parts.push(`multiplier ${expiration.multiplier}`)
    if (!expiration.standard) parts.push('an adjusted root')
    if (expiration.forward !== undefined) {
      parts.push(`forward ${fixed(expiration.forward, 2)} (${expiration.forwardSource})`)
    }
    if (expiration.expectedMove !== undefined) {
      parts.push(`expected move by ${expiration.expectedMoveMethod}`)
    }
    if (fitWords !== '') parts.push(fitWords)
    if (collected !== '') parts.push(`open interest ${collected}`)
    for (const text of notes ?? []) parts.push(text)
    return parts.join(' · ')
  })
</script>

<div
  class="expiration"
  class:open
  class:placed={top !== null}
  role="row"
  aria-level="1"
  aria-expanded={open}
  aria-rowindex={index + 2}
  tabindex={active ? 0 : -1}
  title={details}
  data-at="{expiration.key}||"
  data-fit={fit === 'none' ? undefined : fit}
  data-testid="expiration-{expiration.key}"
  style:transform={top === null ? undefined : `translateY(${top}px)`}
>
  <span class="chevron" role="gridcell" aria-hidden="true">
    <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor">
      <path d={open ? 'M6 9l6 6 6-6' : 'M9 6l6 6-6 6'} stroke-width="2.5" />
    </svg>
  </span>
  <span class="date" role="rowheader">
    <span>{expiration.date}</span>
    {#if expiration.settlement === 'am'}<span class="mark">AM</span>{/if}
    {#if !expiration.standard}<span class="mark">adj</span>{/if}
    {#if notes !== undefined && notes.length > 0}
      <span class="mark note" data-testid="note-mark" aria-label="Note: {notes.join('; ')}">!</span>
    {/if}
    {#if trading === 'closed'}
      <span class="mark" data-testid="trading">closed</span>
    {:else if trading === 'last day'}
      <span class="mark" data-testid="trading"
        >until {hmZoned(expiration.stopsTradingAtUs, shownZone())}</span
      >
    {/if}
    {#if !open && legs > 0}
      <span class="mark legs" data-testid="legs">{legs} {legs === 1 ? 'leg' : 'legs'}</span>
    {/if}
    {#if open || root}<span class="root">{expiration.root}</span>{/if}
    {#if open && interest && collected !== ''}
      <span class="root" data-testid="interest">OI {collected}</span>
    {/if}
  </span>
  <span class="num" role="gridcell">{days === null ? MISSING : `${days} d`}</span>
  <span class="kind" role="gridcell">{kindText(expiration.kind)}</span>
  <span class="num" class:old={own && (fit === 'old' || fit === 'unconfirmed')} role="gridcell">
    {#if iv === undefined}{MISSING}{:else}{ivText(iv)}%{#if !own}<abbr
          title="the broker's IV of the expiration">b</abbr
        >{/if}{/if}
  </span>
  <span class="num" role="gridcell">
    {#if expiration.expectedMove === undefined}{MISSING}{:else}±{fixed(
        expiration.expectedMove,
        1,
      )}{#if byBroker}<abbr title="by the broker's IV of the expiration">b</abbr>{/if}{/if}
  </span>
</div>

<style>
  .expiration {
    display: grid;
    grid-template-columns: var(--list-cols);
    align-items: center;
    width: 100%;
    height: var(--list-row);
    padding: 0 var(--space-3);
    border-bottom: 1px solid var(--grid);
    background: var(--panel);
    white-space: nowrap;
    cursor: pointer;
  }
  .placed {
    position: absolute;
    top: 0;
    left: 0;
  }
  .open {
    font-weight: 600;
    background: var(--popup);
  }
  .expiration:hover {
    background: var(--popup);
  }
  /* The row of the keyboard's position, however the focus came to it. */
  .expiration:focus {
    outline: 2px solid var(--accent);
    outline-offset: -2px;
  }
  .chevron {
    display: flex;
    color: var(--muted);
  }
  .open .chevron {
    color: var(--accent);
  }
  .date {
    display: flex;
    align-items: center;
    gap: var(--space-3);
    min-width: 0;
    overflow: hidden;
  }
  .date > * {
    flex: none;
  }
  .mark {
    padding: 0 4px;
    font-size: 10px;
    font-weight: 600;
    line-height: 14px;
    color: var(--muted);
    border: 1px solid var(--border);
    border-radius: 3px;
  }
  .note {
    color: var(--warn);
    border-color: var(--warn);
  }
  .legs {
    color: var(--fg);
    border-color: var(--accent);
  }
  .root {
    font-size: 11px;
    font-weight: 400;
    color: var(--muted);
  }
  /* What gives way first when the row is narrow. */
  .root:last-child {
    flex: 0 1 auto;
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .num {
    text-align: right;
  }
  /* A figure of a fit that is not of this session of the stream (UI-05). */
  .old {
    color: var(--muted);
  }
  .kind {
    padding-left: var(--space-4);
    color: var(--muted);
  }
  abbr {
    margin-left: 2px;
    font-size: 10px;
    color: var(--muted);
    text-decoration: none;
  }
</style>
