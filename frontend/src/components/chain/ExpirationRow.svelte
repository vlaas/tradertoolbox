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
  import type { ChainExpiration } from '../../gen/s3t/wire/v1/chain_pb'
  import {
    dateText,
    daysBetween,
    fixed,
    ivText,
    kindText,
    kindWords,
  } from '../../lib/chain/figures'
  import { dateTime, MISSING } from '../../lib/format'
  import { shownZone } from '../../stores/settings.svelte'

  let {
    expiration,
    today,
    open,
    root = false,
    index,
    active,
    top = null,
  }: {
    expiration: ChainExpiration
    /** The New York date of the data. */
    today: string
    open: boolean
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
  const details = $derived.by(() => {
    const parts = [`${expiration.root}, ${expiration.settlement.toUpperCase()}-settled`]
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
    if (expiration.note) parts.push(expiration.note)
    if (expiration.smileNote) parts.push(expiration.smileNote)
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
  data-testid="expiration-{expiration.key}"
  style:transform={top === null ? undefined : `translateY(${top}px)`}
>
  <span class="chevron" role="gridcell" aria-hidden="true">
    <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor">
      <path d={open ? 'M6 9l6 6 6-6' : 'M9 6l6 6-6 6'} stroke-width="2.5" />
    </svg>
  </span>
  <span class="date" role="rowheader">
    <span>{dateText(expiration.date, today || expiration.date)}</span>
    {#if expiration.settlement === 'am'}<span class="mark">AM</span>{/if}
    {#if !expiration.standard}<span class="mark">adj</span>{/if}
    {#if open || root}<span class="root">{expiration.root}</span>{/if}
  </span>
  <span class="num" role="gridcell">{days === null ? MISSING : `${days} d`}</span>
  <span class="kind" role="gridcell">{kindText(expiration.kind)}</span>
  <span class="num" role="gridcell">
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
  .mark {
    padding: 0 4px;
    font-size: 10px;
    font-weight: 600;
    line-height: 14px;
    color: var(--muted);
    border: 1px solid var(--border);
    border-radius: 3px;
  }
  .root {
    font-size: 11px;
    font-weight: 400;
    color: var(--muted);
  }
  .num {
    text-align: right;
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
