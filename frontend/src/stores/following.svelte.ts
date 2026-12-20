/** What this window follows (API-07, UI-01, UI-02; decided 2026-12-19, WP-1.8). One for the life of
 * the workbench screen in its window: made when the screen is built, closed when it is left; the
 * stores of a symbol come and go with it. The rules are in `lib/following.ts`.
 *
 * - **It holds the window's one subscription of the topic `selection`,** the symbol and the ticket
 *   that the windows share. The store of the ticket hears it from here (`listen`).
 * - **The address is the one place that says what the window shows.** This store moves the window by
 *   writing the address (`setParams`) and reads the symbol from it.
 * - **A linked window moves by the topic alone,** also after a choice of its own (`choose`): the
 *   backend puts the choices of all windows in one order, and an answer of a route has none.
 * - **A chosen symbol is one that the broker knows.** A linked window sets the selection, which
 *   refuses a wrong one, and no window moves. An unlinked one writes no selection, so it asks the
 *   topic `chain` first, whose notes say the same, and moves itself.
 * - One choice is asked at a time, and the last one wins: two on their way could be taken in the
 *   other order.
 * - **`ticket=ID`** opens that ticket with its symbol, once (`openTicket`): a linked window selects
 *   it, an unlinked one hands it to the next store of a ticket (`ticketToOpen`). Until then the
 *   window shows no symbol, so that nothing is built for another one. */
import { create } from '@bufbuild/protobuf'
import { untrack } from 'svelte'
import { ChainTopicSchema, NoteKind } from '../gen/s3t/wire/v1/channel_pb'
import type { Selection } from '../gen/s3t/wire/v1/ticket_pb'
import { CallFailed, CHOICE_MS, selectionSet, symbolChoose, ticketRead } from '../lib/api'
import type { Handle } from '../lib/connection'
import { choiceOf, isLinked, notOpened, openingSymbol, symbolOf } from '../lib/following'
import { subscribe } from './connection.svelte'
import { route, setParams } from './route.svelte'
import { SelectionStore } from './selection.svelte'

/** Where the store of a ticket hears the selection from. */
export interface Selections {
  /** The window is linked: its edits select their ticket. */
  readonly linked: boolean
  /** Calls `listener` with the selection as it was told last, at once where it was told, and then
   * with every one that does not move the window to another symbol. Returns what ends that. */
  listen(listener: (selection: Selection) => void): () => void
}

/** Why an unlinked window did not open a symbol while the broker was away. */
const UNASKED = 'the broker cannot be asked now'

function why(e: unknown): string {
  return e instanceof Error ? e.message : String(e)
}

export class Following implements Selections {
  /** The symbol that is being asked about, for the box; null for none. */
  asking = $state<string | null>(null)
  /** The symbol that was not opened last, and why, for the box; null for none. */
  refusal = $state.raw<{ symbol: string; words: string } | null>(null)

  private readonly topic: SelectionStore
  /** The selection as it was told last. State: the opening waits for it. */
  private last = $state.raw<Selection | null>(null)
  /** How many selections were told. */
  private tellings = 0
  private readonly listeners = new Set<(selection: Selection) => void>()
  private readonly kept: () => string | null
  /** The symbol that is to be asked next. */
  private wanted: string | null = null
  private choosing = false
  /** Ends the wait for the topic after a choice that was taken. */
  private heard: () => void = () => {}
  /** The id of the address that is being opened, and the one that could not be. */
  private opening: string | null = null
  private given = $state<string | null>(null)
  private found: { id: string; symbol: string } | null = null
  private word: string | null = null
  /** The symbol that was left while something the person did on its ticket still waited. */
  private undone: string | null = null
  private closed = false

  /** `kept`: the symbol that this browser had last. */
  constructor(kept: () => string | null) {
    this.kept = kept
    this.topic = new SelectionStore((selection) => this.told(selection))
  }

  linked = $derived(isLinked(route.params))

  /** The symbol this window shows; empty until it is known. */
  symbol = $derived(
    route.params.ticket && route.params.ticket !== this.given ? '' : symbolOf(route.params.symbol),
  )

  listen(listener: (selection: Selection) => void): () => void {
    this.listeners.add(listener)
    const last = untrack(() => this.last)
    if (last !== null) listener(last)
    return () => this.listeners.delete(listener)
  }

  // ------------------------------------------------------------------ the opening

  /** What the address leaves to be found: the ticket it names, or the symbol it does not. For an
   * effect: it runs again when the address or the selection changes. */
  open(): void {
    const { ticket, symbol } = route.params
    if (!ticket) untrack(() => (this.given = null))
    if (ticket && ticket !== this.given) {
      untrack(() => void this.openTicket(ticket))
      return
    }
    const told = this.last
    if (symbolOf(symbol) === '' && told !== null) {
      untrack(() => setParams({ symbol: openingSymbol(told, this.kept()) }))
    }
  }

  private async openTicket(id: string): Promise<void> {
    if (this.opening === id) return
    this.opening = id
    // Another address was typed meanwhile, or the screen was left.
    const over = () => this.closed || route.params.ticket !== id
    try {
      if (this.linked) {
        const before = this.tellings
        await selectionSet({ ticket: id })
        if (over()) return
        // The order of the choices is the topic's: the window shows what it tells after this one.
        await this.hears(before, (selection) => selection.ticket === id)
        if (over()) return
        setParams({ ticket: '', symbol: this.last?.symbol ?? '' })
      } else {
        const { underlying } = await ticketRead(id)
        if (over()) return
        this.found = { id, symbol: underlying }
        setParams({ ticket: '', symbol: underlying })
      }
    } catch (e) {
      if (over() || (e instanceof CallFailed && e.status === 401)) return
      if (e instanceof CallFailed && e.status === 404) {
        this.word = 'The ticket of this address is not there any more.'
        setParams({ ticket: '' })
      } else {
        // The id stays in the address: a reload tries again.
        this.word = `The ticket of this address was not opened: ${why(e)}`
        this.given = id
      }
    } finally {
      this.opening = null
    }
  }

  /** The ticket that the store of a symbol's ticket is to open with, once; null for none. */
  ticketToOpen(symbol: string): string | null {
    const found = this.found
    this.found = null
    return found?.symbol === symbol ? found.id : null
  }

  /** The store of a symbol's ticket was closed while something that the person did still waited. */
  leftUndone(symbol: string): void {
    this.undone = symbol
  }

  /** A word to the person on the ticket, for the next store of one, once; null for none. */
  wordToSay(symbol: string): string | null {
    const { word, undone } = this
    this.word = this.undone = null
    if (word !== null || undone === null) return word
    const moved =
      undone === symbol
        ? `This window opened the ${symbol} chain anew`
        : `This window moved from ${undone} to ${symbol}`
    return `${moved}: a change of the ${undone} ticket that still waited was not made.`
  }

  // ------------------------------------------------------------------ a choice

  /** Choose a symbol at the box. */
  async choose(symbol: string): Promise<void> {
    this.refusal = null
    this.wanted = symbol
    this.asking = symbol
    if (this.choosing) {
      this.heard()
      return
    }
    this.choosing = true
    while (this.wanted !== null && !this.closed) {
      const next = this.wanted
      this.wanted = null
      this.asking = next
      const problem = await (this.linked ? this.share(next) : this.check(next))
      if (problem !== null && this.wanted === null && !this.closed) {
        this.refusal = { symbol: next, words: notOpened(next, problem) }
      }
    }
    this.choosing = false
    this.asking = null
  }

  /** The person has read the refusal, or types on. */
  hush(): void {
    this.refusal = null
  }

  /** Set the symbol that the windows share; gives why it was not taken, or null. */
  private async share(symbol: string): Promise<string | null> {
    if (this.topic.fresh && this.last?.symbol === symbol) {
      // It is shared already: nothing is asked, and the ticket that is selected stays so.
      this.move(symbol)
      return null
    }
    const before = this.tellings
    try {
      await symbolChoose(symbol)
    } catch (e) {
      return why(e)
    }
    await this.hears(before, (selection) => selection.symbol === symbol)
    // Where the selection named it all along (the topic was not current) it tells no choice.
    if (this.linked && this.last?.symbol === symbol) this.move(symbol)
    return null
  }

  /** Ask for a symbol beside the one that is shown, and move there when the broker knows it. The
   * chain asks for nothing but the price of the underlying, which the window shows next. */
  private async check(symbol: string): Promise<string | null> {
    if (symbol === this.symbol) return null
    const problem = await new Promise<string | null>((done) => {
      const topic = create(ChainTopicSchema, { underlying: symbol })
      const end = (problem: string | null) => {
        clearTimeout(timer)
        // The listener is called while the connection works on its message.
        queueMicrotask(() => handle.close())
        done(problem)
      }
      const timer = setTimeout(
        () => end(`the backend did not answer in ${CHOICE_MS / 1000} s`),
        CHOICE_MS,
      )
      const handle: Handle = subscribe(
        { case: 'chain', value: topic },
        {
          message: ({ body }) => {
            if (body.case !== 'chain') throw new Error('not a message of this topic')
            const against = body.value.notes?.note.find(
              ({ symbol: about, kind }) =>
                about === symbol && (kind === NoteKind.UNKNOWN || kind === NoteKind.UNREACHABLE),
            )
            if (against === undefined) end(null)
            // The chain's own text says that it is tried again, which this question is not.
            else end(against.kind === NoteKind.UNKNOWN ? against.text : UNASKED)
          },
          state: (state, refused) => {
            if (state === 'refused') end(refused?.reason ?? 'its chain has ended')
          },
        },
      )
    })
    if (problem === null && !this.closed) this.move(symbol)
    return problem
  }

  // ------------------------------------------------------------------ the link

  /** Let the window stand on its own, or link it again: it then shows the shared symbol at once. */
  link(to: boolean): void {
    if (!to) {
      setParams({ link: 'off' })
      return
    }
    setParams({ link: '' })
    const shared = this.last?.symbol
    if (shared) this.move(shared)
  }

  // ------------------------------------------------------------------ the selection

  private told(selection: Selection): void {
    const before = this.last
    this.last = selection
    this.tellings += 1
    const to = this.linked ? choiceOf(before, selection) : null
    // The store of the ticket is of the symbol that is left: it looks for nothing more.
    if (to === null || !this.move(to)) {
      for (const listener of [...this.listeners]) listener(selection)
    }
    this.heard()
  }

  /** Show a symbol. False where it is shown already. */
  private move(symbol: string): boolean {
    if (symbol === this.symbol) return false
    setParams({ symbol, open: '', ticket: '' })
    return true
  }

  /** Until the topic has told a selection since the `before`th, or the one told last is it. A new
   * choice of the person ends the wait too. */
  private async hears(before: number, it: (selection: Selection) => boolean): Promise<void> {
    if (this.tellings > before || (this.last !== null && it(this.last))) return
    if (this.wanted !== null || this.closed) return
    await new Promise<void>((resolve) => (this.heard = resolve))
    this.heard = () => {}
  }

  close(): void {
    this.closed = true
    this.heard()
    this.listeners.clear()
    this.topic.close()
  }
}
