<script lang="ts">
  // The ticket panel of the workbench (WP-1.6; WB-05, WB-06, WB-08, WB-09, WB-12 to WB-15; product
  // definition 6.3): the working ticket of the symbol, as the store holds it
  // (`stores/ticket.svelte.ts`). It draws what the store gives and has no rule of its own: what is
  // live (`reason`, `legs`, `totals`, `totalsLine`), `behind`, the record and the evaluation.
  //
  // - **One height, whatever it holds** (rule of WP-1.5: nothing that comes and goes may stand
  //   above something that is clicked): the controls stand above the legs, the legs have a place
  //   four rows high that scrolls past four, and the word to the user comes and goes in the line
  //   under the legs, left of a spacer and cut to one line, so nothing right of it moves either
  //   (WP-1.7S, S3). So nothing below the panel moves.
  // - **No header** (WP-1.7S, S3; decided 2026-12-11): the first row holds the name, "+H", "+S",
  //   the days to expiry, Tickets, Save and Clear as icons, the mark of notes and the information icon;
  //   the second the natural, the mid and the limit. The title stays for a screen reader. The
  //   ticket's state stands in the line under the legs, where the word to the user stands.
  // - **The figures are `TicketFigures`**, two rows of them, which part B of WP-1.7 shows in the
  //   maximised payoff too. The breakevens are in the payoff's second row (S2), not here.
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
  // - **The word to the user** (`said`) stands in the line under the legs, for every edit that is
  //   refused, from the chain or from here (decided 2026-12-11; until WP-1.7S S3 it stood in the
  //   header, and until WP-1.6 in a line below the chain). The held form keeps its own errors.
  // - **Collapsed** (WP-1.7S, S5 changed; decided 2026-12-13, owner): the name row and the figures
  //   stay, so POP still leads (PRB-01); the second row and the legs hide. While a word to the user
  //   stands, the line under the legs stays, so that a refused click is said here.
  // - **The legs scroll around their table** (WP-1.7S, S3): the area that scrolls holds the whole
  //   table, its head sticky, so that the table's rows are its own children (the fault of WP-1.6Z,
  //   `aria-required-children`, once a fifth leg made the place inside the table scroll).
  import { untrack } from 'svelte'
  import { GreeksSource } from '../../gen/s3t/wire/v1/chain_pb'
  import { fixed, daysBetween } from '../../lib/chain/figures'
  import { staleWords, unconfirmedWords } from '../../lib/chain/cells'
  import { MISSING, timeZoned } from '../../lib/format'
  import { totalsLine } from '../../lib/ticket/live'
  import type { Model } from '../../lib/ticket/numbers'
  import {
    dateOfKey,
    dividendWords,
    eventsOf,
    figure,
    firstExpiration,
    hasShares,
    legDetails,
    legsText,
    legWords,
    moreText,
    priceOf,
    quantityText,
    quantityWords,
    type Row,
    rowsOf,
    SIDE_MARK,
    unitsText,
    unitsTitle,
  } from '../../lib/ticket/panel'
  import { placeAt } from '../../lib/place'
  import { scrollable } from '../../lib/scrollable'
  import { counts, type LegKey } from '../../lib/ticket/step'
  import type { ChainStore } from '../../stores/chain.svelte'
  import { shownZone } from '../../stores/settings.svelte'
  import type { TicketStore } from '../../stores/ticket.svelte'
  import CollapseButton from '../CollapseButton.svelte'
  import InfoButton from '../InfoButton.svelte'
  import QuantityControl from '../QuantityControl.svelte'
  import HeldForm from './HeldForm.svelte'
  import Icon from '../Icon.svelte'
  import LimitControl from './LimitControl.svelte'
  import TicketsMenu from './TicketsMenu.svelte'
  import SaveButton from './SaveButton.svelte'
  import TicketFigures from './TicketFigures.svelte'

  let {
    ticket,
    chain,
    model,
    collapsed = false,
    oncollapse,
  }: {
    ticket: TicketStore
    chain: ChainStore
    model: Model
    /** The person has collapsed the panel: the name row and the figures stay. */
    collapsed?: boolean
    oncollapse?: (to: boolean) => void
  } = $props()
  const id = $props.id()
  /** px: the height of a leg's row (decided 2026-12-11: 24, four in view). */
  const ROW = 24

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
  /** Stock is offered where the underlying has shares: not on an index (decided 2026-12-11). */
  const shares = $derived(hasShares(chain.head?.kind))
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
  /** The ticket's state, in the line under the legs; a word to the user takes its place while it
   * stands. */
  const stateWords = $derived(
    ticket.said !== null ? '' : (reasonWords ?? totalsWords ?? (ticket.behind ? 'updating' : '')),
  )
  const totalsOld = $derived(
    ticket.reason !== null || ticket.totals.state === 'stale' || ticket.behind,
  )

  const natural = $derived(priceOf(totals?.natural))
  const mid = $derived(priceOf(totals?.mid))
  const notes = $derived(evaluated?.note ?? [])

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

  /** How many characters wide a price of a row is, for the type it is fitted to: its digits, what
   * stands beside them in a smaller type (a mark and the side), and one of room, so that a price
   * that fills its cell does not touch the figure left of it (seen at 1024 wide: "0.001234.55"). */
  function priceChars(text: string, marked = false, side = ''): number {
    return text.length + 1 + (marked ? 1.2 : 0) + (side === '' ? 0 : 2)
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

  /** A name that is being typed is of the ticket it was begun on, and goes with it. */
  const ticketId = $derived(ticket.record?.id)
  $effect(() => {
    void ticketId
    nameDraft = null
  })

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

  /** The field is left: what was typed is sent. Not where the field itself went, with the screen or
   * by the browser's way back: Chromium alone takes the focus from a field that leaves the document,
   * and nothing was left by the person then. That is known a microtask later. The rule of the look of
   * 2026-12-24 for the name of a list (WP-1.8R, session 3: until then the text was asked of a store
   * that was closed with the screen, never sent, and counted as a change that still waited). */
  function nameLeft(event: FocusEvent): void {
    const field = event.currentTarget as HTMLInputElement
    queueMicrotask(() => {
      if (field.isConnected) nameSent()
      else nameDraft = null
    })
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

  let nameField = $state<HTMLInputElement>()

  /** To the name, to type another: from the question of Save. */
  function rename(): void {
    nameField?.focus()
    nameField?.select()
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

  // The control goes with its row: where the leg was removed elsewhere its next step would make a leg
  // that nobody asked for (WP-1.7R, part 3b). It goes with its ticket too: another one that takes the
  // place can have a leg of the same contract (decided 2026-12-19, WP-1.8). So does the box of a
  // purchase price.
  let place = untrack(() => ticket.place)
  $effect(() => {
    const moved = ticket.place !== place
    place = ticket.place
    if (controlled !== null && (moved || controlledRow === undefined)) control?.dismiss()
    if (moved && costBox?.matches(':popover-open')) costBox.hidePopover()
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
  const more = $derived(moreText(above, below))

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

  // Measured again when the place changes size, and when the collapsed panel opens again: hidden,
  // it measured nothing when a leg came (WP-1.7S, S5). WebKit did not always report the size of
  // the place shown again (seen 2026-12-13, at a load of 19), so the opening measures by itself.
  $effect(() => {
    const body = legsBody
    if (!body) return
    const sizes = new ResizeObserver(() => measured())
    sizes.observe(body)
    return () => sizes.disconnect()
  })
  $effect(() => {
    if (!collapsed) requestAnimationFrame(measured)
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
  class:collapsed
  class:saying={ticket.said !== null}
  aria-labelledby="ticket-{id}"
  aria-busy={ticket.pending > 0}
  data-testid="ticket"
  onpointerdowncapture={() => (pressed = controlled?.id ?? null)}
>
  <!-- No header (decided 2026-12-11): the title for a screen reader; the panel is positioned, so
       the title is placed in it and not against the page (WP-1.7S, S2). -->
  <h2 id="ticket-{id}" class="sr-only">Ticket</h2>

  <div class="line name-line">
    <input
      bind:this={nameField}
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
      onblur={nameLeft}
      onkeydown={nameKey}
    />
    <HeldForm {ticket} {chain} />
    <!-- 100 shares; not on an index, which has none (decided 2026-12-11). It stands left of what
         does not move when it comes with the chain's head. -->
    {#if shares}
      <button
        type="button"
        class="add"
        aria-label="+S: add 100 shares"
        title="Add 100 shares"
        onclick={() => ticket.stepLeg({ held: false, contract: null }, 100)}>+S</button
      >
    {/if}
    <!-- No Auto button (the owner, 2026-12-07): an empty name, or the generated one typed back,
         is the generated name. Its place says the days to the first expiration. -->
    <span class="muted days" title="Days to the first expiration" data-testid="ticket-dte"
      >{days === '' ? '' : `DTE: ${days}`}</span
    >
    <TicketsMenu {ticket} />
    <SaveButton {ticket} onrename={rename} />
    <button
      type="button"
      class="icon"
      aria-label="Clear"
      title="A new empty ticket; this one stays among the tickets"
      disabled={ticket.record === null || rows.length === 0}
      onclick={() => ticket.clear()}><Icon name="clear" /></button
    >
    {#if notes.length > 0}
      <abbr
        class="noted"
        title="{notes.length} {notes.length === 1 ? 'note' : 'notes'}: in the information box"
        data-testid="ticket-noted">!</abbr
      >
    {/if}
    <InfoButton label="About Ticket">
      <p>
        The working ticket of {ticket.underlying}. Click a bid in the chain to sell one contract and
        an ask to buy one. The quantity button of a row raises, lowers or removes its leg. +S adds
        100 shares where the underlying has them (an index has none). +H enters a position you own
        with its purchase price, and holds the switch of cost and now.
      </p>
      <p>
        The icons: Tickets (New, Copy, the working tickets of {ticket.underlying} and its saved ones),
        Save this one under its name (a green edge while it is unchanged since), Clear (a new empty ticket).
        The bin of a quantity control removes one leg.
      </p>
      <p>
        <strong>Prices.</strong> A leg's bid, mid and ask are per share of its contract, as the chain
        has them, and never below zero; the sign of the quantity gives the side: a sold leg (−) brings
        a credit (cr), a bought one (+) costs a debit (db). The ticket's natural, mid and limit are per
        share of one unit of the new legs, a credit above zero: 1.25 cr is 125 dollars received for a
        unit of 100. Brokers write these differently; this is the application's way. Under the legs, "1
        unit · ×100" says the units of the new legs and the dollars of one point of their prices.
      </p>
      <p>
        The limit follows the mid until a price is typed or stepped; it is then the entry price,
        outlined, and keeps its side. MKT makes it follow the mid again. A held leg shows its
        purchase price, which a click on it changes, or the price now: the switch in +H also sets
        what its P/L counts from. The quantity control of stock steps by 1 and by 100, and takes a
        typed number.
      </p>
      <p>
        <strong>Legs that do not count.</strong> A leg stepped to zero stays in its place, grey and in
        italics: it has no side until a step gives it one. The quantity control can also leave a leg out
        of the calculation for a while, with its quantity and its side, and take it back in. Neither is
        in any figure of the ticket: its name, prices, payoff, buying power and probabilities are those
        of the other legs. The bin of the control takes a leg away for good.
      </p>
      <p>
        <strong>The figures.</strong> Money first: maximum profit and loss at the first expiry (∞ where
        unlimited), the buying power reduction (BPR), the extrinsic value (Ext) and the P/L now. Then
        the numbers of the model chosen in the probabilities: POP, CVaR and the expected P/L (E[P/L])
        of the market-implied model (MI), or POP, CVaR and P50 of the platform replica (PR), each tagged
        with its model; then the position's Greeks. The breakevens are in the payoff's second row.
      </p>
      <p>
        Save keeps the ticket under its name; a saved ticket of the same name is replaced, and where
        it has other legs Save asks before. In Tickets, a saved ticket chosen goes in place of this
        one; a working ticket chosen is shown here, and its bin deletes it after a second click. New
        and Clear start an empty ticket, Copy one with these legs; the ticket shown before stays in
        the list. A window that follows the others shows the ticket they share; an unlinked one
        keeps its own.
      </p>
      <dl class="legend">
        <dt><span class="swatch stale"></span></dt>
        <dd>Not live: why is said when pointed at, and in the line under the legs.</dd>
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
        <dt>MI, PR</dt>
        <dd>The model of a number: market-implied, or the platform replica.</dd>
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
    </InfoButton>
    {#if oncollapse}
      <CollapseButton
        name="the ticket"
        {collapsed}
        stays="the name row and the figures"
        onchange={oncollapse}
      />
    {/if}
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

  <div class="legs">
    <!-- Four rows in view; past four the area scrolls, and it is a stop of the Tab key then (plan,
         3.5). It holds the whole table, so that the table's rows are its own (WP-1.7S, S3). -->
    <div
      class="body"
      role="region"
      aria-label="Legs of the ticket"
      bind:this={legsBody}
      onscroll={measured}
      {@attach scrollable}
    >
      <div role="table" aria-label="Legs">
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
                {@const bid = values ? fixed(values.bid, 2) : MISSING}
                {@const mid = values ? fixed(values.mid, 2) : MISSING}
                {@const ask = values ? fixed(values.ask, 2) : MISSING}
                {@const marked = values ? values.estimated || values.note !== '' : false}
                <span role="cell" class="num price-cell mono muted"
                  ><span class="fit" style:--chars={priceChars(bid)}>{bid}</span></span
                >
                <span role="cell" class="num price-cell mono"
                  ><span class="fit" style:--chars={priceChars(mid, marked, legSide(row))}
                    >{mid}{#if values?.estimated}<abbr title={values.note || 'an estimate'}>e</abbr
                      >{:else if values?.note}<abbr title={values.note}>!</abbr>{/if}<span
                      class="leg-side"
                      title={legSide(row) === 'cr'
                        ? 'Sold: a credit'
                        : legSide(row) === 'db'
                          ? 'Bought: a debit'
                          : undefined}>{legSide(row)}</span
                    ></span
                  ></span
                >
                <span role="cell" class="num price-cell mono muted"
                  ><span class="fit" style:--chars={priceChars(ask)}>{ask}</span></span
                >
              {/if}
            </div>
          {/each}
        </div>
      </div>
    </div>
    <!-- The line under the legs (decided 2026-12-11). Left of the spacer, what comes and goes: the
         word to the user with its close (read out at once as an alert; the whole of it in a pop-up
         when clicked), else the ticket's state; cut to one line, so that nothing right of it
         moves. Right, the units, the number of legs and the legs out of view (the owner,
         2026-12-10: both at once). -->
    <div class="more" data-testid="ticket-more">
      <span class="left">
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
        {:else if stateWords !== ''}
          <span class="state" title={stateWords} data-testid="ticket-state">{stateWords}</span>
        {/if}
      </span>
      <span class="spacer"></span>
      <span class="right">
        {#if totals !== undefined && totals.units > 0}
          <span class="muted" title={unitsTitle(totals)} data-testid="ticket-units"
            >{unitsText(totals)}</span
          >
        {/if}
        {#if legsWords !== ''}
          <span class="muted" data-testid="ticket-legs-count">{legsWords}</span>
        {/if}
        {#if more.text !== ''}
          <span class="out-of-view" title={more.title} data-testid="ticket-out-of-view"
            >{more.text}</span
          >
        {/if}
      </span>
    </div>
  </div>

  <div class="figures">
    <TicketFigures {ticket} {model} />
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
  onwrong={(words) => ticket.say(words)}
  out={controlledRow?.leg.out ?? false}
  onout={leftOut}
  onremove={removed}
  onclose={controlClosed}
/>

<!-- The whole word to the user, from its place in the line under the legs. -->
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
    position: relative;
    display: flex;
    flex-direction: column;
    gap: var(--space-3);
    min-width: 0;
    container: ticket / inline-size;
    padding: var(--space-3) 0;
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
  /* 120 px is its basis too (WP-1.8, part 3b): with 180 px the row broke at 1024 by 600 while the
     mark of notes and the days both stood in it, and its buttons jumped when the note went. */
  .name {
    flex: 1 1 120px;
    min-width: 120px;
    height: 26px;
    font-weight: 600;
  }
  .name.named {
    border-color: var(--accent);
  }
  .days {
    min-width: 4ch;
    white-space: nowrap;
  }
  /* "+S", and "+H" beside it (HeldForm): short words of their own. */
  .add {
    padding: 0 var(--space-3);
    white-space: nowrap;
  }
  /* Clear, and as it Tickets and Save (TicketsMenu, SaveButton): outline icons, their words their names
     (decided 2026-12-11). */
  .icon {
    display: inline-flex;
    flex: none;
    align-items: center;
    justify-content: center;
    width: 28px;
    padding: 0;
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
  /* The word to the user, in the line under the legs: one line, cut, in the colour of an error. */
  .said {
    flex: 0 1 auto;
    min-width: 0;
    overflow: hidden;
  }
  .said-text {
    display: block;
    max-width: 100%;
    height: 20px;
    padding: 0;
    overflow: hidden;
    font-size: 11px;
    line-height: 20px;
    color: var(--error);
    text-align: left;
    text-overflow: ellipsis;
    white-space: nowrap;
    background: none;
    border: none;
  }
  .hush {
    flex: none;
    height: 16px;
    padding: 0 var(--space-2);
    font-size: 11px;
    line-height: 14px;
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
  .figures {
    margin: 0 var(--space-4);
  }
  /* Collapsed: the name row and the figures stay; the line under the legs while it holds a word. */
  .collapsed > .line:not(.name-line),
  .collapsed:not(.saying) > .legs,
  .collapsed .legs > .body {
    display: none;
  }
  .legs {
    /* Δ, Θ, bid, mid and ask. The mid carries its side and its marks, so it has the most (WP-1.7R,
       part 3b: the mid of stock was cut). */
    --figures: minmax(0, 0.85fr) minmax(0, 0.85fr) minmax(0, 1fr) minmax(0, 1.3fr) minmax(0, 1fr);
    --cols: 52px minmax(0, 1.6fr) 52px 40px var(--figures);
    flex: none;
    margin: 0 var(--space-4);
    border: 1px solid var(--grid);
    border-radius: 3px;
  }
  .row {
    display: grid;
    grid-template-columns: var(--cols);
    align-items: center;
    gap: 0 var(--space-2);
    height: 24px;
    padding: 0 var(--space-3);
    border-bottom: 1px solid var(--grid);
    white-space: nowrap;
  }
  /* The head stays in view while the legs scroll under it. */
  .row.head {
    position: sticky;
    top: 0;
    z-index: 1;
    height: 20px;
    font-size: 11px;
    color: var(--muted);
    background: var(--panel);
  }
  /* The head and four rows, and a scroll past four (WB-05; decided 2026-12-11: rows of 24 px; the
     panel has one height); what is out of view is said beneath. */
  .body {
    height: calc(20px + 4 * 24px);
    overflow-y: auto;
  }
  .more {
    display: flex;
    align-items: center;
    gap: var(--space-4);
    height: 20px;
    padding: 0 var(--space-3);
    font-size: 11px;
    line-height: 20px;
    white-space: nowrap;
    border-top: 1px solid var(--grid);
  }
  /* What comes and goes gives way first, cut to its room: what stands right of it keeps its
     place. */
  .more .left {
    display: flex;
    flex: 0 1 auto;
    align-items: center;
    gap: var(--space-1);
    min-width: 0;
    overflow: hidden;
  }
  .more .spacer {
    min-width: 0;
  }
  .more .right {
    display: flex;
    flex: none;
    gap: var(--space-4);
  }
  .state {
    display: block;
    min-width: 0;
    overflow: hidden;
    color: var(--muted);
    text-overflow: ellipsis;
  }
  .out-of-view {
    color: var(--accent);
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
  /* A price is never cut: one that is longer than its place takes a smaller type, by its count of
     characters against the width of the cell, as the figures under the legs do (TicketFigures). */
  .price-cell {
    container-type: inline-size;
  }
  .fit {
    font-size: max(8px, min(1em, calc(100cqi / (var(--chars, 6) * 0.61))));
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
    height: 20px;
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
      --cols: 40px minmax(0, 1.45fr) 42px 32px var(--figures);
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
  /* A heading of the information box; not the head row of the legs. */
  p.head {
    margin-top: var(--space-4);
    font-weight: 600;
  }
  ul {
    margin: 0 0 var(--space-3);
    padding-left: var(--space-5);
  }
</style>
