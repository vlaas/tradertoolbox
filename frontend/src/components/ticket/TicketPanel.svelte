<script lang="ts">
  // The ticket panel of the workbench (WP-1.6; WB-05, WB-06, WB-08, WB-09, WB-12 to WB-15; product
  // definition 6.3): the working ticket of the symbol, as the store holds it
  // (`stores/ticket.svelte.ts`). It draws what the store gives and has no rule of its own: what is
  // live (`reason`, `legs`, `totals`, `totalsLine`), `behind`, the record and the evaluation.
  //
  // - **One height, whatever it holds** (rule of WP-1.5: nothing that comes and goes may stand
  //   above something that is clicked): the controls stand above the legs, the legs have a place
  //   five rows high that scrolls past five, the word to the user has two lines that are always
  //   there, and the breakevens shrink their type. So nothing below the panel moves either.
  // - **The rows are the record's legs** with the values of the evaluated legs
  //   (`lib/ticket/panel.ts`, `rowsOf`): they follow the chain's marks and the quantity control.
  // - **A leg that does not count has its row** (WP-1.6Z; decided 2026-12-09): one stepped to
  //   zero, and one left out by its quantity control, stay in their place, grey and in italics,
  //   with their quote. Whether a leg counts is `counts` (`lib/ticket/step.ts`), and nothing
  //   here tests a quantity for it. Such a row has no cr or db, no event mark, and no part in
  //   the days to the first expiration; the figures are the backend's, of the legs that count.
  //   Until WP-1.6Z a row at zero was drawn by the panel alone, while its control was open.
  // - **Every change goes through the store's one queue**: the quantity control of a row, stock,
  //   a held position, the basis, the limit, the name, save, load and delete.
  // - **The word to the user** (`said`) stands in the ticket's line, for every edit, from the
  //   chain or from here (decided with the panel; until WP-1.6 it was a line below the chain).
  import { create } from '@bufbuild/protobuf'
  import { GreeksSource } from '../../gen/s3t/wire/v1/chain_pb'
  import { TicketSchema } from '../../gen/s3t/wire/v1/ticket_pb'
  import { fixed, daysBetween } from '../../lib/chain/figures'
  import { staleWords, unconfirmedWords } from '../../lib/chain/cells'
  import { MISSING, timeZoned } from '../../lib/format'
  import { totalsLine } from '../../lib/ticket/live'
  import {
    breakevensOf,
    dateOfKey,
    dividendWords,
    eventsOf,
    figure,
    firstExpiration,
    greeksOf,
    legDetails,
    legsText,
    legWords,
    priceOf,
    quantityText,
    quantityWords,
    type Row,
    rowsOf,
    SIDE_MARK,
    totalsOf,
    unitsText,
  } from '../../lib/ticket/panel'
  import { placeAt } from '../../lib/place'
  import { scrollable } from '../../lib/scrollable'
  import { counts, type LegKey } from '../../lib/ticket/step'
  import type { ChainStore } from '../../stores/chain.svelte'
  import { shownZone } from '../../stores/settings.svelte'
  import type { TicketStore } from '../../stores/ticket.svelte'
  import PanelHeader from '../PanelHeader.svelte'
  import QuantityControl from '../QuantityControl.svelte'
  import HeldForm from './HeldForm.svelte'
  import LimitControl from './LimitControl.svelte'
  import LoadMenu from './LoadMenu.svelte'

  let { ticket, chain }: { ticket: TicketStore; chain: ChainStore } = $props()
  const id = $props.id()
  const NOTHING = create(TicketSchema, {})
  /** px: the height of a leg's row. */
  const ROW = 28

  /** The evaluated ticket, when it is of the record's ticket. */
  const evaluated = $derived(
    ticket.ticket !== null && ticket.record !== null && ticket.ticket.id === ticket.record.id
      ? ticket.ticket
      : null,
  )
  /** The rows: every leg of the record, in its order, also one that does not count. */
  const rows = $derived(rowsOf(ticket.record, ticket.ticket, ticket.legs))
  const totals = $derived(evaluated?.totals)
  const basis = $derived(ticket.record?.body.basis ?? 'cost')
  const anyHeld = $derived(rows.some((row) => row.key.held))
  const events = $derived(eventsOf(ticket.record?.body.legs ?? [], chain.expirations, chain.head))
  const byKey = $derived(new Map(chain.expirations.map((e) => [e.key, e])))

  // What is live, in words (UI-05). The rule is the store's.
  const zone = $derived(shownZone())
  const since = $derived(timeZoned(ticket.liveSinceUs, zone))
  const reasonWords = $derived.by(() => {
    if (ticket.reason === null) return null
    const told = ticket.refused?.reason
    return `Not live: ${ticket.reason}${told ? ` (${told})` : ''}`
  })
  const totalsWords = $derived(
    evaluated === null || ticket.reason !== null ? null : totalsLine(ticket.totals, since),
  )
  /** The header's place for a state; a word to the user takes it while it stands. */
  const chip = $derived(
    ticket.said !== null ? '' : (reasonWords ?? totalsWords ?? (ticket.behind ? 'updating' : '')),
  )
  const totalsOld = $derived(
    ticket.reason !== null || ticket.totals.state === 'stale' || ticket.behind,
  )

  const boxes = $derived(totalsOf(evaluated ?? NOTHING))
  const greeks = $derived(greeksOf(totals))
  const breakevens = $derived(breakevensOf(evaluated?.payoff?.breakeven ?? []))
  const natural = $derived(priceOf(totals?.natural))
  const mid = $derived(priceOf(totals?.mid))
  const notes = $derived(evaluated?.note ?? [])
  /** With a later expiration the figures at the first expiry are values of the pricing model
   * (`TicketPayoff.exact` false), and say so. */
  const model = $derived(evaluated?.payoff !== undefined && !evaluated.payoff.exact)

  /** Days to the first expiration of the legs that count. */
  const days = $derived.by(() => {
    const first = firstExpiration(ticket.record?.body.legs ?? [])
    if (first === null || chain.today === '') return ''
    return String(daysBetween(chain.today, dateOfKey(first)))
  })
  /** How many legs there are, and how many of them do not count. */
  const legsWords = $derived(legsText(ticket.record?.body.legs ?? []))

  /** The side of a leg's price by the sign of its quantity: a sold leg is a credit. A leg that
   * does not count brings no credit and costs no debit as it stands. */
  function legSide(row: Row): string {
    if (!counts(row.leg)) return ''
    return row.leg.quantity < 0 ? 'cr' : 'db'
  }

  /** Why a row is grey: it stands at zero, or is left out. */
  function idleWords(row: Row): string | undefined {
    if (counts(row.leg)) return undefined
    return row.leg.out
      ? 'Left out of the calculation: its quantity control takes it back in'
      : 'At zero: it counts for nothing until a step gives it a side'
  }

  function rowOld(row: Row): boolean {
    return ticket.reason !== null || row.live?.state === 'stale' || (row.values?.stale ?? false)
  }

  function rowTitle(row: Row): string | undefined {
    const parts: string[] = []
    const idle = idleWords(row)
    if (idle !== undefined) parts.push(idle)
    if (reasonWords !== null) parts.push(reasonWords)
    else if (row.live?.state === 'stale') parts.push(unconfirmedWords(since))
    if (row.values?.stale) parts.push(staleWords(chain.head?.staleAfterS))
    if (row.values?.note) parts.push(row.values.note)
    return parts.length === 0 ? undefined : parts.join('. ')
  }

  // ---------------------------------------------------------------- the name

  // The field shows the name the person gave, else the generated one, and starts from it when
  // typed in: a prefix or a suffix is added without typing the rest (the owner, 2026-12-07).
  let nameDraft = $state<string | null>(null)
  let nameAtFocus = ''
  const name = $derived(ticket.record?.body.name ?? '')
  const generated = $derived(evaluated?.generatedName ?? '')
  const nameShown = $derived(name !== '' ? name : generated)

  function nameFocused(): void {
    nameAtFocus = nameShown
    nameDraft = nameShown
  }

  function nameSent(): void {
    const text = nameDraft?.trim() ?? null
    nameDraft = null
    if (text === null || text === nameAtFocus) return
    // Empty, or the generated name itself: the generated name, which follows the legs.
    ticket.name(text === '' || text === generated ? null : text)
  }

  function nameKey(event: KeyboardEvent): void {
    const field = event.currentTarget as HTMLInputElement
    if (event.key === 'Enter') field.blur()
    else if (event.key === 'Escape') {
      nameDraft = null
      field.blur()
    } else return
    event.preventDefault()
  }

  // ---------------------------------------------------------------- save

  /** The ticket as it was saved last from this panel: "Saved" while it is unchanged. */
  let savedAt = $state.raw<{ id: string; revision: number } | null>(null)
  const isSaved = $derived(
    savedAt !== null &&
      ticket.record?.id === savedAt.id &&
      ticket.record.revision === savedAt.revision,
  )

  async function save(): Promise<void> {
    const saved = await ticket.save()
    const record = ticket.record
    if (saved !== null && record !== null) savedAt = { id: record.id, revision: record.revision }
  }

  // ---------------------------------------------------------------- the quantity control

  let control = $state<QuantityControl>()
  /** The row whose control is open, its button, and where the button was when it opened. */
  let controlled = $state.raw<{
    id: string
    key: LegKey
    anchor: HTMLElement
    top: number
  } | null>(null)
  /** The row whose control was open when the pointer went down: that click closes the control
   * (a click outside a pop-up does), and does not open it again. */
  let pressed: string | null = null
  const controlledRow = $derived(
    controlled === null ? undefined : rows.find((row) => row.id === controlled?.id),
  )

  // A scroll that moves the button closes the control: it is placed at the button. The place is
  // compared, not the event: a scroll elsewhere does not close it (the pattern of the chain).
  $effect(() => {
    if (controlled === null) return
    const now = controlled
    const moved = () => {
      if (now.anchor.getBoundingClientRect().top !== now.top) control?.close()
    }
    document.addEventListener('scroll', moved, true)
    return () => document.removeEventListener('scroll', moved, true)
  })

  function openControl(row: Row, event: MouseEvent): void {
    // A click with the pointer has a count; Enter and Space give none.
    const byPointer = event.detail > 0
    if (byPointer && pressed === row.id) return
    const anchor = event.currentTarget as HTMLElement
    controlled = { id: row.id, key: row.key, anchor, top: anchor.getBoundingClientRect().top }
    control?.open(anchor)
  }

  function controlClosed(): void {
    const was = controlled
    if (was === null) return
    controlled = null
    const focus = document.activeElement
    if ((focus === null || focus === document.body) && was.anchor.isConnected) {
      was.anchor.focus({ preventScroll: true })
    }
  }

  /** The leg goes for good, whatever its quantity: at zero it would stay. */
  function removed(): void {
    if (controlled === null) return
    ticket.removeLeg(controlled.key)
    control?.close()
  }

  function stepped(by: number): void {
    if (controlled === null) return
    ticket.stepLeg(controlled.key, by)
  }

  function typedQuantity(quantity: number): void {
    if (controlled === null) return
    ticket.setQuantity(controlled.key, quantity)
  }

  /** Leave the leg of the open control out of the calculation, or take it back in. */
  function leftOut(out: boolean): void {
    if (controlled === null) return
    ticket.leaveOut(controlled.key, out)
  }

  // ---------------------------------------------------------------- the legs that are out of view

  /** The legs scrolled out of view above and below the place of the legs: said beneath it, so
   * that no leg is overlooked (the owner, 2026-12-07). */
  let legsBody = $state<HTMLDivElement>()
  let above = $state(0)
  let below = $state(0)

  function measured(): void {
    const body = legsBody
    if (!body) return
    above = Math.round(body.scrollTop / ROW)
    below = Math.max(0, Math.round((body.scrollHeight - body.clientHeight - body.scrollTop) / ROW))
  }

  $effect(() => {
    void rows.length
    requestAnimationFrame(measured)
  })

  // ---------------------------------------------------------------- the purchase price of a held leg

  let costBox = $state<HTMLDivElement>()
  let costFor = $state.raw<{ key: LegKey; words: string } | null>(null)
  let costDraft = $state('')
  let costWrong = $state<string | null>(null)

  function editCost(row: Row, event: MouseEvent): void {
    if (!costBox) return
    costFor = { key: row.key, words: legWords(row.key) }
    costDraft = row.leg.cost == null ? '' : String(row.leg.cost)
    costWrong = null
    placeAt(costBox, (event.currentTarget as HTMLElement).getBoundingClientRect())
    costBox.showPopover()
    costBox.querySelector('input')?.focus()
  }

  function costSent(event: SubmitEvent): void {
    event.preventDefault()
    const value = Number(costDraft.trim().replace(/^−/, '-'))
    if (costDraft.trim() === '' || !Number.isFinite(value)) {
      costWrong = 'Type the purchase price a share'
      return
    }
    if (costFor !== null) ticket.setCost(costFor.key, value)
    costBox?.hidePopover()
  }

  // ---------------------------------------------------------------- the word to the user

  let saidBox = $state<HTMLDivElement>()

  function saidOpened(event: ToggleEvent): void {
    const anchor = (event.target as HTMLElement).ownerDocument.getElementById(`said-text-${id}`)
    if (event.newState === 'open' && saidBox && anchor) {
      placeAt(saidBox, anchor.getBoundingClientRect())
    }
  }
</script>

<section
  class="ticket"
  aria-labelledby="ticket-{id}"
  aria-busy={ticket.pending > 0}
  data-testid="ticket"
  onpointerdowncapture={() => (pressed = controlled?.id ?? null)}
>
  <PanelHeader id="ticket-{id}" title="Ticket" {chip}>
    {#snippet marks()}
      {#if notes.length > 0}
        <abbr
          class="noted"
          title="{notes.length} {notes.length === 1 ? 'note' : 'notes'}: in the information box"
          data-testid="ticket-noted">!</abbr
        >
      {/if}
      <!-- The word to the user stands in the header (the owner, 2026-12-07): one line, the
           whole of it in a pop-up when clicked, read out at once as an alert. -->
      {#if ticket.said !== null}
        <span class="said" role="alert" data-testid="ticket-said">
          <button
            type="button"
            id="said-text-{id}"
            class="said-text"
            popovertarget="said-{id}"
            title={ticket.said}>{ticket.said}</button
          >
        </span>
        <button
          type="button"
          class="hush"
          aria-label="Close"
          title="Close the message"
          onclick={() => ticket.hush()}>×</button
        >
      {/if}
    {/snippet}
    {#snippet info()}
      <p>
        The working ticket of {ticket.underlying}. Click a bid in the chain to sell one contract and
        an ask to buy one. The quantity button of a row raises, lowers or removes its leg; + Stock
        adds 100 shares, and + Held enters a position you own with its purchase price.
      </p>
      <p>
        <strong>Prices.</strong> A leg's bid, mid and ask are per share of its contract, as the chain
        has them, and never below zero; the sign of the quantity gives the side: a sold leg (−) brings
        a credit (cr), a bought one (+) costs a debit (db). The ticket's natural, mid and limit are per
        share of one unit of the new legs, a credit above zero: 1.25 cr is 125 dollars received for a
        unit of 100. Brokers write these differently; this is the application's way.
      </p>
      <p>
        The limit follows the mid until a price is typed or stepped; it is then the entry price,
        outlined, and keeps its side. MKT makes it follow the mid again. A held leg shows its
        purchase price, which a click on it changes, or the price now: the switch also sets what its
        P/L counts from. The quantity control of stock steps by 1 and by 100, and takes a typed
        number.
      </p>
      <p>
        <strong>Legs that do not count.</strong> A leg stepped to zero stays in its place, grey and in
        italics: it has no side until a step gives it one. The quantity control can also leave a leg out
        of the calculation for a while, with its quantity and its side, and take it back in. Neither is
        in any figure of the ticket: its name, prices, payoff, buying power and probabilities are those
        of the other legs. The bin of the control takes a leg away for good.
      </p>
      <p>
        Save keeps the ticket under its name; a saved ticket of the same name is replaced. Load puts
        a saved ticket in place of this one. Clear empties the working ticket.
      </p>
      <dl class="legend">
        <dt><span class="swatch stale"></span></dt>
        <dd>Not live: why is said when pointed at, and in the header.</dd>
        <dt>e</dt>
        <dd>An estimate: a leg has no usable mid and is valued by the model at the smile's IV.</dd>
        <dt>!</dt>
        <dd>A note: point at it.</dd>
        <dt>b</dt>
        <dd>The broker's Greeks.</dd>
        <dt>m</dt>
        <dd>
          Values of the pricing model: with a later expiration, the figures at the first expiry are
          the model's, not bounds.
        </dd>
        <dt>E, D</dt>
        <dd>An earnings report, an ex-dividend date before the expiration.</dd>
        <dt>AM</dt>
        <dd>An AM-settled expiration.</dd>
        <dt><span class="swatch held">+1</span></dt>
        <dd>
          A held leg: its quantity has a dashed line. It is a position you own, with its purchase
          price; the chain shows it muted and does not change it.
        </dd>
        <dt><span class="swatch idle">0</span></dt>
        <dd>A leg that does not count: at zero, or left out. Its row is grey and in italics.</dd>
      </dl>
      {#if evaluated !== null}
        {#if evaluated.europeanFormula}
          <p class="noted-line">
            An option of this ticket can be exercised early. It is valued as if it could not (the
            European formula): the early-assignment flags of the probabilities say where that
            matters.
          </p>
        {/if}
        {#if notes.length > 0}
          <p class="head">Notes</p>
          <ul>
            {#each notes as note, i (i)}<li>{note}</li>{/each}
          </ul>
        {/if}
      {/if}
      {#if events.size > 0 || (evaluated?.dividend.length ?? 0) > 0}
        <p class="head">Events before the expirations</p>
        <ul data-testid="ticket-events">
          {#each [...events.values()] as one (one.key)}
            <li>
              {dateOfKey(one.key)}:
              {[
                one.earnings === null ? '' : `earnings ${one.earnings}`,
                one.exDividend.length === 0 ? '' : `ex-dividend ${one.exDividend.join('; ')}`,
              ]
                .filter((part) => part !== '')
                .join('; ') || 'none'}
            </li>
          {/each}
          {#each evaluated?.dividend ?? [] as dividend, i (i)}
            <li>The stock is paid {dividendWords(dividend)}</li>
          {/each}
        </ul>
      {/if}
      {#if evaluated !== null && evaluated.leg.some(counts)}
        <p class="head">The legs</p>
        <ul>
          {#each evaluated.leg.filter(counts) as leg, i (i)}
            <li>{legDetails(leg)}</li>
          {/each}
        </ul>
        <p class="muted">
          Valued at the underlying's price {evaluated.spot === undefined
            ? MISSING
            : fixed(evaluated.spot, 2)}
          ({evaluated.spotSource || 'none'}), with the data of {timeZoned(
            evaluated.dataTimeUs,
            zone,
          )}.
        </p>
      {/if}
    {/snippet}
  </PanelHeader>

  <div class="line name-line">
    <input
      class="name"
      class:named={name !== ''}
      class:auto={name === ''}
      aria-label="Name of the ticket"
      data-testid="ticket-name"
      placeholder="New ticket"
      maxlength="120"
      autocomplete="off"
      disabled={ticket.record === null}
      value={nameDraft ?? nameShown}
      onfocus={nameFocused}
      oninput={(event) => (nameDraft = event.currentTarget.value)}
      onblur={nameSent}
      onkeydown={nameKey}
    />
    <!-- No Auto button (the owner, 2026-12-07): an empty name, or the generated one typed back,
         is the generated name. Its place says the days to the first expiration. -->
    <span class="muted days" title="Days to the first expiration" data-testid="ticket-dte"
      >{days === '' ? '' : `DTE: ${days}`}</span
    >
    <LoadMenu {ticket} />
    <button
      type="button"
      class:saved={isSaved}
      disabled={ticket.record === null || rows.length === 0}
      title={isSaved ? 'Saved; unchanged since' : undefined}
      onclick={save}>Save</button
    >
    <button
      type="button"
      title="Empty the working ticket"
      disabled={ticket.record === null || rows.length === 0}
      onclick={() => ticket.clear()}>Clear</button
    >
  </div>

  <div class="line">
    <button
      type="button"
      title="Add 100 shares"
      onclick={() => ticket.stepLeg({ held: false, contract: null }, 100)}>+ Stock</button
    >
    <HeldForm {ticket} {chain} />
    <span class="basis" role="group" aria-label="Held legs at">
      <span class="muted">Held at</span>
      <button
        type="button"
        aria-pressed={basis === 'cost'}
        disabled={!anyHeld}
        title="Held legs at their purchase price, and their P/L from it"
        onclick={() => ticket.basis('cost')}>cost</button
      ><button
        type="button"
        aria-pressed={basis === 'now'}
        disabled={!anyHeld}
        title="Held legs at their price now, and their P/L from now"
        onclick={() => ticket.basis('now')}>now</button
      >
    </span>
    <span class="spacer"></span>
    <span class="muted units" data-testid="ticket-units">{unitsText(totals)}</span>
  </div>

  <div class="line" class:old={totalsOld}>
    <span
      class="price"
      title="Natural: the bids of the sold legs and the asks of the bought ones, a unit"
    >
      <span class="muted word">Natural</span>
      <span class="mono" data-testid="ticket-natural" data-side={natural.side}>{natural.text}</span>
      <span class="side {natural.side}">{natural.side === null ? '' : SIDE_MARK[natural.side]}</span
      >
    </span>
    <span class="price">
      <span class="muted">Mid</span>
      <span class="mono" data-testid="ticket-mid" data-side={mid.side}>{mid.text}</span>
      <span class="side {mid.side}">{mid.side === null ? '' : SIDE_MARK[mid.side]}</span>
      {#if evaluated?.estimated}
        <abbr
          title="A leg is estimated: the prices, the P/L, the Greeks, the payoff and the margin contain the model's value of it"
          >e</abbr
        >
      {/if}
    </span>
    <span class="spacer"></span>
    <LimitControl {ticket} {totals} />
  </div>

  <div class="legs" role="table" aria-label="Legs of the ticket">
    <div class="row head" role="row">
      <span role="columnheader">Qty</span>
      <span role="columnheader">Expiration</span>
      <span role="columnheader" class="num">Strike</span>
      <span role="columnheader">Type</span>
      <span role="columnheader" class="num">Δ</span>
      <span role="columnheader" class="num">Θ / day</span>
      <span role="columnheader" class="num">Bid</span>
      <span role="columnheader" class="num">Mid</span>
      <span role="columnheader" class="num">Ask</span>
    </div>
    <!-- Four rows high; a stop of the Tab key while it scrolls (plan, 3.5). -->
    <div class="body" bind:this={legsBody} onscroll={measured} {@attach scrollable}>
      <div role="rowgroup">
        {#if rows.length === 0}
          <div role="row" class="empty">
            <span role="cell" class="muted">
              No legs yet: click a bid or an ask in the chain, or add stock or a held position.
            </span>
          </div>
        {/if}
        {#each rows as row (row.id)}
          {@const values = row.values}
          {@const idle = !counts(row.leg)}
          {@const expiration = row.key.contract
            ? byKey.get(row.key.contract.expiration)
            : undefined}
          {@const mark =
            row.key.contract && !idle ? events.get(row.key.contract.expiration) : undefined}
          {@const atCost = row.key.held && basis === 'cost'}
          <div
            class="row"
            class:old={rowOld(row)}
            class:idle
            role="row"
            title={rowTitle(row)}
            data-testid="ticket-leg"
            data-leg={row.id}
            data-state={row.live?.state ?? 'none'}
            data-counts={!idle}
          >
            <span role="cell">
              <button
                type="button"
                class="qty"
                class:plus={row.leg.quantity > 0}
                class:held={row.key.held}
                aria-label="Quantity of {legWords(row.key)}: {quantityWords(row.leg)}"
                data-testid="ticket-quantity"
                onclick={(event) => openControl(row, event)}
                >{quantityText(row.leg.quantity)}</button
              >
            </span>
            <span
              role="cell"
              class="expiration"
              title={row.key.contract
                ? `${row.key.contract.expiration}${expiration && chain.today !== '' ? `, ${daysBetween(chain.today, expiration.date)} days` : ''}`
                : undefined}
            >
              {#if row.key.contract}
                <span class="mono">{dateOfKey(row.key.contract.expiration)}</span>
                {#if expiration?.settlement === 'am'}<abbr title="AM-settled">AM</abbr>{/if}
                {#if mark?.earnings}<abbr title="Earnings {mark.earnings}, before this expiration"
                    >E</abbr
                  >{/if}
                {#if mark && mark.exDividend.length > 0}
                  <abbr title="Ex-dividend {mark.exDividend.join('; ')}, before this expiration"
                    >D</abbr
                  >
                {/if}
              {:else}
                <span class="word">Shares</span>
                {#if !idle && (evaluated?.dividend.length ?? 0) > 0}
                  <abbr
                    title="The stock is paid {evaluated?.dividend.map(dividendWords).join('; ')}"
                    >D</abbr
                  >
                {/if}
              {/if}
            </span>
            <span role="cell" class="num strike"
              >{row.key.contract ? row.key.contract.strike : ''}</span
            >
            <span role="cell" class={row.key.contract?.right ?? 'stock'}>
              {row.key.contract ? (row.key.contract.right === 'call' ? 'Call' : 'Put') : 'Stock'}
            </span>
            <span role="cell" class="num mono">
              {values
                ? figure(values.delta, 2)
                : MISSING}{#if values?.greeksSource === GreeksSource.BROKER}<abbr
                  title="the broker's Greeks">b</abbr
                >{/if}
            </span>
            <span role="cell" class="num mono">{values ? figure(values.theta, 2) : MISSING}</span>
            {#if atCost}
              <span role="cell" class="num muted">cost</span>
              <span role="cell" class="num">
                <button
                  type="button"
                  class="cost mono"
                  title="The purchase price a share: click to change it"
                  aria-label="Purchase price of {legWords(row.key)}: {fixed(
                    row.leg.cost,
                    2,
                  )}; change it"
                  data-testid="ticket-cost"
                  onclick={(event) => editCost(row, event)}>{fixed(row.leg.cost, 2)}</button
                ><span class="leg-side" aria-hidden="true">{legSide(row)}</span>
              </span>
              <span role="cell" class="num"></span>
            {:else}
              <span role="cell" class="num mono muted"
                >{values ? fixed(values.bid, 2) : MISSING}</span
              >
              <span role="cell" class="num mono">
                {values ? fixed(values.mid, 2) : MISSING}{#if values?.estimated}<abbr
                    title={values.note || 'an estimate'}>e</abbr
                  >{:else if values?.note}<abbr title={values.note}>!</abbr>{/if}<span
                  class="leg-side"
                  title={legSide(row) === 'cr'
                    ? 'Sold: a credit'
                    : legSide(row) === 'db'
                      ? 'Bought: a debit'
                      : undefined}>{legSide(row)}</span
                >
              </span>
              <span role="cell" class="num mono muted"
                >{values ? fixed(values.ask, 2) : MISSING}</span
              >
            {/if}
          </div>
        {/each}
      </div>
    </div>
    <!-- How many legs there are, and how many of them do not count; and the legs out of view,
         said beneath the place of the legs, never left to be overlooked. Both at once (the owner,
         2026-12-10): the number of legs stays while some are out of view. -->
    <div class="more" data-testid="ticket-more">
      {#if legsWords !== ''}
        <span class="muted" data-testid="ticket-legs-count">{legsWords}</span>
      {/if}
      {#if above > 0}<span>▲ {above} more above</span>{/if}
      {#if below > 0}<span>▼ {below} more below</span>{/if}
    </div>
  </div>

  <div
    class="totals"
    class:old={totalsOld}
    title={totalsWords ??
      reasonWords ??
      (ticket.behind ? 'The figures are of the ticket before the last edit' : undefined)}
    data-testid="ticket-totals"
  >
    <div class="boxes" class:wide={breakevens.wide}>
      {#each [boxes.profit, boxes.loss] as box (box.label)}
        <div class="box {box.tone ?? ''}" title={box.title}>
          <span class="label"
            >{box.label}{#if model}<abbr title="Values of the pricing model">m</abbr>{/if}</span
          >
          <span class="value mono">{box.text}</span>
        </div>
      {/each}
      <div
        class="box breakevens"
        title="Breakevens at the first expiry: {breakevens.rows.join(' / ')}"
      >
        <span class="label"
          >Breakevens{#if model}<abbr title="Values of the pricing model">m</abbr>{/if}</span
        >
        <span
          class="value mono rows"
          style:font-size="{breakevens.size}px"
          data-testid="ticket-breakevens"
        >
          {#each breakevens.rows as line, i (i)}<span>{line}</span>{/each}
        </span>
      </div>
      {#each [boxes.power, boxes.extrinsic] as box (box.label)}
        <div class="box" title={box.title}>
          <span class="label">{box.label}</span>
          <span class="value mono">{box.text}</span>
        </div>
      {/each}
    </div>
    <div class="boxes greeks">
      {#each greeks as box (box.label)}
        <div class="box {box.tone ?? ''}" title={box.title}>
          <span class="label">{box.label}</span>
          <span class="value mono">{box.text}</span>
        </div>
      {/each}
    </div>
  </div>
</section>

<QuantityControl
  bind:this={control}
  quantity={controlledRow?.leg.quantity ?? 0}
  what={controlled ? legWords(controlled.key) : ''}
  big={controlled?.key.contract === null ? 100 : 0}
  testid="ticket-quantity-control"
  onless={() => stepped(-1)}
  onmore={() => stepped(1)}
  onbig={(by) => stepped(by)}
  onset={controlled?.key.contract === null ? typedQuantity : undefined}
  out={controlledRow?.leg.out ?? false}
  onout={leftOut}
  onremove={removed}
  onclose={controlClosed}
/>

<!-- The whole word to the user, from its line in the header. -->
<div
  bind:this={saidBox}
  id="said-{id}"
  class="menu said-box"
  popover="auto"
  role="dialog"
  aria-label="Message of the ticket"
  onbeforetoggle={saidOpened}
>
  <p class="error">{ticket.said ?? ''}</p>
  <button
    type="button"
    onclick={() => {
      ticket.hush()
      saidBox?.hidePopover()
    }}>Close the message</button
  >
</div>

<!-- The purchase price of a held leg (WB-14), from its price in the row. -->
<div
  bind:this={costBox}
  class="menu"
  popover="auto"
  role="dialog"
  aria-label="Purchase price of {costFor?.words ?? 'a held leg'}"
>
  <form onsubmit={costSent}>
    <label>
      <span>Purchase price a share</span>
      <input class="mono" inputmode="decimal" autocomplete="off" bind:value={costDraft} />
    </label>
    {#if costWrong !== null}<p class="error" role="status">{costWrong}</p>{/if}
    <div class="acts">
      <button type="submit">Set</button>
      <button type="button" onclick={() => costBox?.hidePopover()}>Cancel</button>
    </div>
  </form>
</div>

<style>
  .ticket {
    display: flex;
    flex-direction: column;
    gap: var(--space-3);
    min-width: 0;
    container: ticket / inline-size;
    padding-bottom: var(--space-3);
    background: var(--panel);
    border: 1px solid var(--border);
    border-radius: 4px;
  }
  .line {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: var(--space-3);
    padding: 0 var(--space-4);
  }
  button {
    height: 26px;
    padding: 0 var(--space-3);
  }
  .name {
    flex: 1 1 180px;
    min-width: 120px;
    height: 26px;
    font-weight: 600;
  }
  .name.named {
    border-color: var(--accent);
  }
  .days {
    min-width: 4ch;
  }
  button.saved {
    border-color: var(--profit);
    box-shadow: inset 0 0 0 1px var(--profit);
  }
  .basis {
    display: inline-flex;
    align-items: center;
  }
  .basis .muted {
    margin-right: var(--space-3);
  }
  .basis button {
    height: 22px;
    border-radius: 0;
  }
  .basis button:first-of-type {
    border-radius: 3px 0 0 3px;
  }
  .basis button:last-of-type {
    border-left: none;
    border-radius: 0 3px 3px 0;
  }
  .basis button[aria-pressed='true'] {
    color: var(--on-accent);
    background: var(--accent);
    border-color: var(--accent);
  }
  .units {
    font-size: 12px;
  }
  .price {
    display: inline-flex;
    align-items: baseline;
    gap: var(--space-2);
  }
  .price .mono {
    min-width: 6ch;
    text-align: right;
    font-weight: 600;
  }
  .side {
    min-width: 2.6ch;
    padding: 0 3px;
    font-size: 12px;
    color: var(--muted);
    text-align: center;
    border-radius: 3px;
  }
  /* The side of a price: its mark on the tint of a sold or a bought leg (UI-06: the colour with
     a sign, never the colour alone; the semantic colours as text miss 4.5:1 on the light
     panel). */
  .side.credit {
    color: var(--fg);
    background: var(--bought);
  }
  .side.debit {
    color: var(--fg);
    background: var(--sold);
  }
  .line.old .mono {
    color: var(--muted);
  }
  /* The word to the user, in the header: one line, cut, in the colour of an error. */
  .said {
    flex: 0 1 auto;
    min-width: 0;
    overflow: hidden;
  }
  .said-text {
    display: block;
    max-width: 100%;
    height: auto;
    padding: 0;
    overflow: hidden;
    font-size: 12px;
    color: var(--error);
    text-align: left;
    text-overflow: ellipsis;
    white-space: nowrap;
    background: none;
    border: none;
  }
  .hush {
    flex: none;
    height: 20px;
    padding: 0 var(--space-2);
  }
  .menu {
    position: fixed;
    inset: auto;
    margin: 0;
    width: 280px;
    max-width: calc(100vw - 8px);
    padding: var(--space-4);
    color: var(--fg);
    background: var(--popup);
    border: 1px solid var(--accent);
    border-radius: 6px;
    box-shadow: 0 8px 20px rgb(0 0 0 / 55%);
  }
  .said-box p {
    margin: 0 0 var(--space-3);
    white-space: normal;
  }
  .menu form {
    display: grid;
    gap: var(--space-3);
  }
  .menu label {
    display: grid;
    gap: var(--space-2);
  }
  .menu input {
    height: 26px;
  }
  .acts {
    display: flex;
    gap: var(--space-3);
  }
  .name.auto {
    color: var(--muted);
  }
  .legs {
    --cols: 52px minmax(0, 1.6fr) 52px 40px repeat(5, minmax(0, 1fr));
    margin: 0 var(--space-4);
    border: 1px solid var(--grid);
    border-radius: 3px;
  }
  .row {
    display: grid;
    grid-template-columns: var(--cols);
    align-items: center;
    gap: 0 var(--space-2);
    height: 28px;
    padding: 0 var(--space-3);
    border-bottom: 1px solid var(--grid);
    white-space: nowrap;
  }
  .row.head {
    height: 22px;
    font-size: 11px;
    color: var(--muted);
  }
  /* Four rows, and a scroll past four (WB-05; the panel has one height); what is out of view is
     said beneath. */
  .body {
    height: calc(4 * 28px);
    overflow-y: auto;
  }
  .more {
    display: flex;
    justify-content: flex-end;
    gap: var(--space-4);
    height: 16px;
    padding: 0 var(--space-3);
    font-size: 11px;
    line-height: 16px;
    color: var(--accent);
    white-space: nowrap;
    border-top: 1px solid var(--grid);
  }
  /* A leg that does not count, at zero or left out (WP-1.6Z): grey and in italics, its quantity
     without the tint of a side. The muted colour keeps 4.5:1 on the panel and on the stale tint
     (the accessibility tests of the browser suite hold it); the edge is muted too, dotted for a
     new leg and dashed for a held one, as a held leg's is. */
  .row.idle {
    font-style: italic;
    color: var(--muted);
  }
  .row.idle .qty {
    font-style: italic;
    color: var(--muted);
    background: none;
    border-style: dotted;
    border-color: var(--muted);
  }
  .row.idle .qty.held {
    border-style: dashed;
  }
  .leg-side {
    margin-left: 3px;
    font-size: 10px;
    color: var(--muted);
  }
  .cost {
    height: auto;
    padding: 0;
    font: inherit;
    color: inherit;
    text-decoration: underline dotted;
    background: none;
    border: none;
  }
  .body .row:last-child {
    border-bottom: none;
  }
  .empty {
    padding: var(--space-4);
    white-space: normal;
  }
  .row > span {
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .num {
    text-align: right;
  }
  .strike {
    font-weight: 600;
  }
  .expiration {
    display: flex;
    align-items: baseline;
    gap: var(--space-2);
  }
  .row.old {
    color: var(--muted);
    background: var(--stale-row);
  }
  abbr {
    margin-left: 2px;
    font-size: 10px;
    color: var(--muted);
    text-decoration: none;
  }
  .noted {
    font-weight: 600;
    color: var(--warn);
  }
  .qty {
    min-width: 36px;
    height: 22px;
    padding: 0 3px;
    font-size: 12px;
    font-weight: 600;
    color: var(--fg);
    background: var(--sold);
    border: 1px solid var(--loss);
    border-radius: 3px;
  }
  .qty.plus {
    background: var(--bought);
    border-color: var(--profit);
  }
  .qty.held {
    font-weight: 400;
    background: none;
    border-style: dashed;
  }
  .totals {
    display: grid;
    gap: var(--space-2);
    margin: 0 var(--space-4);
  }
  .boxes {
    display: grid;
    grid-template-columns: repeat(5, minmax(0, 1fr));
    gap: var(--space-2);
  }
  .boxes.wide {
    grid-template-columns: 1fr 1fr 1.5fr 1fr 1fr;
  }
  .box {
    display: grid;
    grid-template-rows: 14px minmax(0, 1fr);
    align-content: start;
    gap: 2px;
    min-width: 0;
    padding: var(--space-2) var(--space-3);
    background: var(--bg);
    border: 1px solid var(--grid);
    border-radius: 4px;
  }
  .box .label {
    overflow: hidden;
    font-size: 11px;
    color: var(--muted);
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .box .value {
    overflow: hidden;
    font-weight: 600;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .greeks .value {
    font-weight: 400;
  }
  .breakevens .rows {
    display: grid;
    align-content: start;
    line-height: 1.15;
  }
  /* A profit or a loss: a coloured edge of its box, the words in its label. */
  .box.profit {
    border-left: 3px solid var(--profit);
  }
  .box.loss {
    border-left: 3px solid var(--loss);
  }
  .totals.old .box {
    background: var(--stale-row);
  }
  .totals.old .value {
    color: var(--muted);
  }
  /* A narrow ticket (the right side of a window of 1024 px, or a chain widened): the rows keep
     every column of WB-05 in a smaller type, and the breakevens take more of the first row. */
  /* A narrow ticket: words that another place says go (the Type column says stock, the sign of
     the quantity says the side), their titles stay. */
  @container ticket (width < 600px) {
    .word,
    .leg-side {
      display: none;
    }
  }
  @container ticket (width < 560px) {
    .legs {
      --cols: 40px minmax(0, 1.45fr) 42px 32px repeat(5, minmax(0, 1fr));
      font-size: 11px;
    }
    .row {
      gap: 0 var(--space-1);
      padding: 0 var(--space-2);
    }
    .qty {
      min-width: 32px;
      font-size: 11px;
    }
    .boxes.wide {
      grid-template-columns: 1fr 1fr 1.8fr 1fr 1fr;
    }
    .box {
      padding: var(--space-2);
    }
    .box .value {
      font-size: 12px;
    }
    .breakevens .rows {
      font-size: 11px !important;
    }
  }
  .legend {
    display: grid;
    grid-template-columns: 36px minmax(0, 1fr);
    gap: var(--space-2) var(--space-3);
    margin: 0 0 var(--space-3);
  }
  .legend dt {
    color: var(--muted);
    font-weight: 600;
  }
  .legend dd {
    margin: 0;
  }
  .swatch {
    display: inline-block;
    width: 20px;
    height: 11px;
    vertical-align: middle;
    border-radius: 2px;
  }
  /* The legend's mark of a held leg: the quantity's dashed line (the owner, 2026-12-07: the word
     "held" did not fit beside an option's date). */
  .swatch.held {
    width: auto;
    height: auto;
    padding: 0 3px;
    font-size: 10px;
    color: var(--fg);
    border: 1px dashed var(--border);
  }
  /* The legend's mark of a leg that does not count: as its quantity is drawn in its row. */
  .swatch.idle {
    width: auto;
    height: auto;
    padding: 0 3px;
    font-size: 10px;
    font-style: italic;
    color: var(--muted);
    border: 1px dotted var(--muted);
  }
  .swatch.stale {
    background: linear-gradient(var(--stale-row), var(--stale-row)), var(--panel);
    border: 1px solid var(--border);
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
