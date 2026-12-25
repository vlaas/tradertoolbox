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
 *   other order. **A new choice ends what the one before it waits for** (WP-1.8R, session 3): the
 *   wait for the topic, and the check of an unlinked choice, so the window neither waits for the
 *   first symbol nor passes through it. So do the link button and the end of the screen: a window
 *   that is linked while its unlinked choice is asked drops that choice and shows the shared symbol.
 * - **A choice at the box always reaches the backend** in a linked window, also for the symbol that
 *   is shared already (decision 3 of the review of 2026-12-23): the backend drops what it kept as
 *   "not found" of it and reads its chain again; the selection and its ticket stay as they are. An
 *   unlinked window cannot: the one route that does it sets the selection (the backend's to mend).
 * - **Every wait for the topic is one of a set** (`waits`): the opening of `ticket=ID` and a choice
 *   at the box can wait at the same time. Until then they shared one slot, and the first was lost.
 * - **A wait for the topic has a limit** (`TOLD_MS`): where the route has answered and the topic
 *   tells nothing, the window moves by the answer. What the topic tells later moves it as ever.
 * - **`ticket=ID`** opens that ticket with its symbol, once (`openTicket`): a linked window selects
 *   it, and the id leaves the address; an unlinked one hands it to the next store of a ticket
 *   (`ticketToOpen`) and keeps it in its address. Until then the window shows no symbol, so that
 *   nothing is built for another one. **An unlinked window whose ticket could not be read** (a 503,
 *   no answer) hands the id to the store all the same: it shows no other ticket in its place, and a
 *   click reads the ticket first. Until then the store took the symbol's newest, and the address and
 *   the clicks went there.
 * - **An unlinked window keeps its own symbol and its own ticket** (decided 2026-12-20, WP-1.8, part
 *   3b, decisions 1 and 2): no selection moves it, and the store of its ticket takes only that the
 *   selection was told (`Working.follow`). Its address holds the id of the ticket it shows (`hold`),
 *   so that a reload finds it again (UI-02). An address whose ticket is gone leaves it with none
 *   (`noneToHold`, detail b). Linked again it shows the shared symbol and its ticket at once.
 * - **What was not made is said, also after the screen was left** (`stores/benchsaid.svelte.ts`): an
 *   edit that still waited when the workbench was left is the window's to say, on the screen that is
 *   shown then, and here when the workbench is shown again. */
import { create } from '@bufbuild/protobuf'
import { untrack } from 'svelte'
import { ChainTopicSchema, NoteKind } from '../gen/s3t/wire/v1/channel_pb'
import type { Selection } from '../gen/s3t/wire/v1/ticket_pb'
import {
  CallFailed,
  CHOICE_MS,
  selectionSet,
  type SelectionRecord,
  symbolChoose,
  ticketRead,
} from '../lib/api'
import type { Handle } from '../lib/connection'
import {
  choiceFor,
  heldTicket,
  isLinked,
  notOpened,
  openingSymbol,
  symbolOf,
} from '../lib/following'
import { benchSaid } from './benchsaid.svelte'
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

/** ms that a window waits for the topic to tell what a route has answered; then it moves by the
 * answer. The topic tells within some milliseconds where it tells at all. */
export const TOLD_MS = 2_000

/** How a wait ended: the topic told a selection; its time ran out; or a new choice, the link button
 * or the end of the screen ended it. */
type Ended = 'told' | 'time' | 'dropped'

/** An unlinked choice that was dropped before its answer. */
const DROPPED = Symbol('the choice was dropped')

/** A sentence, with its full stop. */
function sentence(words: string): string {
  return /[.!?]$/.test(words) ? words : `${words}.`
}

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
  /** What waits: for the topic to tell, or for the answer of an unlinked choice. Each is called with
   * how it is ended. */
  private readonly waiters = new Set<(how: Ended) => void>()
  /** The id of the address that is being opened, and the one that could not be. */
  private opening: string | null = null
  private given = $state<string | null>(null)
  /** The ticket for the next store of a ticket; `symbol` null: of whatever symbol the window shows,
   * since the ticket could not be read. */
  private found: { id: string; symbol: string | null } | null = null
  /** The word is of a ticket that could not be read, and goes when it is told after all. */
  private unread = false
  /** An unlinked window's address named a ticket that is gone: the next store holds none. */
  private none = false
  private word: string | null = null
  /** The symbol that was left while something the person did on its ticket still waited. */
  private undone: string | null = null
  /** What was not made when the workbench was left last, for the first store of a ticket. */
  private left: string | null
  private closed = false

  /** `kept`: the symbol that this browser had last. */
  constructor(kept: () => string | null) {
    this.kept = kept
    this.left = benchSaid.take()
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
        const answer = await selectionSet({ ticket: id })
        if (over()) return
        // The order of the choices is the topic's: the window shows what it tells after this one.
        const how = await this.hears(before, (selection) => selection.ticket === id)
        if (over()) return
        if (how === 'time' && answer.symbol) {
          // The topic is silent: by the answer, and the store of the ticket opens it by its id.
          this.found = { id, symbol: answer.symbol }
          setParams({ ticket: '', symbol: answer.symbol })
        } else setParams({ ticket: '', symbol: this.last?.symbol ?? '' })
      } else {
        const { underlying } = await ticketRead(id)
        if (over()) return
        this.found = { id, symbol: underlying }
        // The id stays: the window holds its ticket (UI-02, reworded 2026-12-20).
        this.given = id
        setParams({ ticket: id, symbol: underlying })
      }
    } catch (e) {
      if (over() || (e instanceof CallFailed && e.status === 401)) return
      if (e instanceof CallFailed && e.status === 404) {
        this.word = 'The ticket of this address is not there any more.'
        this.none = !this.linked
        setParams({ ticket: '' })
      } else {
        // The id stays in the address: a reload tries again. An unlinked window's store gets it all
        // the same, so that no other ticket takes its place (the review of 2026-12-23).
        this.word = `The ticket of this address was not opened: ${why(e)}`
        if (!this.linked) {
          this.found = { id, symbol: null }
          this.unread = true
        }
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
    if (found === null || (found.symbol !== null && found.symbol !== symbol)) return null
    return found.id
  }

  /** The next store of a ticket holds none: the address of this unlinked window named a ticket that
   * is gone (detail b). Once. */
  noneToHold(): boolean {
    const none = this.none
    this.none = false
    return none && !this.linked
  }

  /** The ticket that this window shows, from the store of its ticket: an unlinked window's address
   * holds its id (UI-02), as one that was opened, so nothing is opened again. Nothing while an
   * address is being opened, and nothing in a linked window. */
  hold(id: string | null): void {
    if (this.closed || this.linked) return
    const { ticket } = route.params
    if (ticket && ticket !== this.given) return
    const held = heldTicket(false, id)
    if ((ticket ?? '') === held) return
    this.given = id
    setParams({ ticket: held })
  }

  /** The store of a symbol's ticket was closed while something that the person did still waited. */
  leftUndone(symbol: string): void {
    this.undone = symbol
    // The screen is left with it: the window says it (`close`).
    if (this.closed) this.leave()
  }

  /** A word to the person on the ticket, for the next store of one, once; null for none. Each part
   * that is there is said: what was not made when the workbench was left, the word of the address,
   * and what was not made when the symbol was left (until WP-1.8R, session 3, the last was dropped
   * where the address had a word). */
  wordToSay(symbol: string): { word: string | null; unread: boolean } {
    const { left, word, undone } = this
    this.left = this.word = this.undone = null
    const unread = this.unread && left === null && undone === null
    this.unread = false
    const parts: string[] = []
    if (left !== null) parts.push(left)
    if (word !== null) parts.push(word)
    if (undone !== null) {
      const moved =
        undone === symbol
          ? `This window opened the ${symbol} chain anew`
          : `This window moved from ${undone} to ${symbol}`
      parts.push(`${moved}: a change of the ${undone} ticket that still waited was not made.`)
    }
    if (parts.length === 0) return { word: null, unread: false }
    // A word that stands alone is said as it is.
    const said = parts.length === 1 ? parts[0] : parts.map(sentence).join(' ')
    return { word: said, unread }
  }

  /** The screen is left: what was not made is the window's to say from here on. */
  private leave(): void {
    if (this.undone === null) return
    benchSaid.say(
      `The workbench was left: a change of the ${this.undone} ticket that still waited was not made.`,
    )
    this.undone = null
  }

  // ------------------------------------------------------------------ a choice

  /** Choose a symbol at the box. */
  async choose(symbol: string): Promise<void> {
    this.refusal = null
    this.wanted = symbol
    this.asking = symbol
    if (this.choosing) {
      // The choice before it waits no longer: for the topic, or for the answer of its check.
      this.end()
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

  /** Set the symbol that the windows share; gives why it was not taken, or null. Also for the one
   * that is shared already: the backend then sets what is set, tells nobody, and drops what it kept
   * as "not found" of the symbol (decision 3 of the review of 2026-12-23; until WP-1.8R, session 3,
   * nothing was asked then). */
  private async share(symbol: string): Promise<string | null> {
    const before = this.tellings
    let answer: SelectionRecord
    try {
      answer = await symbolChoose(symbol)
    } catch (e) {
      return why(e)
    }
    const how = await this.hears(before, (selection) => selection.symbol === symbol)
    if (!this.linked) return null
    // Where the selection named it all along it tells no choice; where the topic tells nothing, the
    // answer of the route says that it was taken.
    if (this.last?.symbol === symbol || (how === 'time' && answer.symbol === symbol)) {
      this.move(symbol)
    }
    return null
  }

  /** Ask for a symbol beside the one that is shown, and move there when the broker knows it. The
   * chain asks for nothing but the price of the underlying, which the window shows next. */
  private async check(symbol: string): Promise<string | null> {
    if (symbol === this.symbol) return null
    const problem = await new Promise<string | null | typeof DROPPED>((done) => {
      const topic = create(ChainTopicSchema, { underlying: symbol })
      const end = (problem: string | null | typeof DROPPED) => {
        clearTimeout(timer)
        this.waiters.delete(dropped)
        // The listener is called while the connection works on its message.
        queueMicrotask(() => handle.close())
        done(problem)
      }
      // A new choice, the link button and the end of the screen end it; what the topic of the
      // selection tells does not.
      const dropped = (how: Ended) => {
        if (how === 'dropped') end(DROPPED)
      }
      this.waiters.add(dropped)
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
    if (problem === DROPPED) return null
    if (problem === null && !this.closed && !this.linked) this.move(symbol)
    return problem
  }

  // ------------------------------------------------------------------ the link

  /** Let the window stand on its own, with the ticket it shows (its id comes by `hold`), or link it
   * again: it then shows the shared symbol and its ticket at once, and the id leaves its address. */
  link(to: boolean): void {
    // A choice that is asked about was asked of the window as it was: it is dropped.
    this.end()
    if (!to) {
      setParams({ link: 'off' })
      return
    }
    setParams({ link: '', ticket: '' })
    this.given = null
    const last = this.last
    if (last === null || (last.symbol && this.move(last.symbol))) return
    // The same symbol: the store of its ticket hears the selection once more, now as linked.
    for (const listener of [...this.listeners]) listener(last)
  }

  // ------------------------------------------------------------------ the selection

  private told(selection: Selection): void {
    const before = this.last
    this.last = selection
    this.tellings += 1
    const to = choiceFor(this.linked, before, selection)
    // The store of the ticket is of the symbol that is left: it looks for nothing more.
    if (to === null || !this.move(to)) {
      for (const listener of [...this.listeners]) listener(selection)
    }
    for (const waiter of [...this.waiters]) waiter('told')
  }

  /** Show a symbol. False where it is shown already. */
  private move(symbol: string): boolean {
    if (symbol === this.symbol) return false
    setParams({ symbol, open: '', ticket: '' })
    return true
  }

  /** Until the topic has told a selection since the `before`th, or the one told last is it. A new
   * choice of the person, the link button and the end of the screen end the wait too, and so does
   * its limit, `TOLD_MS`: the route has answered by then, so a topic that tells nothing holds
   * nobody. Says how it ended. */
  private async hears(before: number, it: (selection: Selection) => boolean): Promise<Ended> {
    if (this.tellings > before || (this.last !== null && it(this.last))) return 'told'
    if (this.wanted !== null || this.closed) return 'dropped'
    return new Promise<Ended>((resolve) => {
      const end = (how: Ended) => {
        clearTimeout(timer)
        this.waiters.delete(end)
        resolve(how)
      }
      const timer = setTimeout(() => end('time'), TOLD_MS)
      this.waiters.add(end)
    })
  }

  /** What waits is dropped: by a new choice, by the link button, by the end of the screen. */
  private end(): void {
    for (const waiter of [...this.waiters]) waiter('dropped')
  }

  close(): void {
    this.closed = true
    this.end()
    this.leave()
    this.listeners.clear()
    this.topic.close()
  }
}
