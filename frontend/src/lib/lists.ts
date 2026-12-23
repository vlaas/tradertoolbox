/** The edits of the own watchlists (WB-09; WP-1.8, part 5; decided 2026-12-23, P4, P5 and P7): what an
 * edit makes of a list, their one queue, and what is said when one is not made. No store and no screen:
 * the screen "Watchlists" holds one `Editing` and draws what comes back.
 *
 * - **An edit is an intention by symbol or name,** "take SPY out", never by the number of a row: it is
 *   made on the list as it is when its turn comes. One that no longer fits is not sent, and says why.
 * - **One request an edit, one edit at a time,** from the newest revision that is known: the list's topic
 *   (`told`), or the answer of the edit before, which comes sooner. The backend refuses an older one.
 * - **A refused edit is not tried again by itself** (P5): it is not made, and that is said. This differs
 *   from the working ticket, which makes the same step once more (`lib/ticket/working.ts`).
 * - **An entry is sent as its symbol and its kind,** and never with the mark "collect open interest",
 *   which the page does not show: the backend then keeps the stored one (`watchlistReplace`). */
import { CallFailed } from './api'
import { moveBy, putBefore } from './reorder'

export interface ListEntry {
  symbol: string
  /** What the broker said it is (`Kind` of the backend's schema): from a match, or from the list. */
  kind: string
}

/** A list as an edit is made from it. */
export interface ListBase {
  id: string
  name: string
  revision: number
  entries: readonly ListEntry[]
}

/** A list without its entries, as the topic `watchlists` tells it. */
export interface ListHead {
  id: string
  name: string
  revision: number
  count: number
}

/** What an edit makes of a list: its new name and entries; a word where it does not fit any more; null
 * where the list is so already. */
export type Made = { name: string; entries: readonly ListEntry[] } | { word: string } | null

export interface Edit {
  on(list: ListBase): Made
  /** The beginning of the sentence when it is not made: "SPY was not removed". */
  undone: string
}

/** The characters of a name, the backend's rule: for a name that the page proposes. */
const LONGEST_NAME = 64

/** What became of an edit. `gone`: the list is deleted; `taken`: another list has the name. */
export type Outcome =
  | { made: true; list: ListBase | null }
  | { made: false; words: string; why: 'gone' | 'taken' | 'other' }

/** An entry more, at the end. */
export function added(entry: ListEntry): Edit {
  return {
    on: ({ name, entries }) =>
      entries.some((one) => one.symbol === entry.symbol)
        ? { word: `${entry.symbol} is in the list already.` }
        : { name, entries: [...entries, entry] },
    undone: `${entry.symbol} was not added`,
  }
}

export function removed(symbol: string): Edit {
  return {
    on: ({ name, entries }) =>
      entries.some((one) => one.symbol === symbol)
        ? { name, entries: entries.filter((one) => one.symbol !== symbol) }
        : { word: `${symbol} was removed in another window already.` },
    undone: `${symbol} was not removed`,
  }
}

/** An entry in another place: before another one, or at the end where that is null (a drop). */
export function movedBefore(symbol: string, before: string | null): Edit {
  const undone = `${symbol} was not moved`
  return {
    on: (list) => {
      const keys = list.entries.map((one) => one.symbol)
      for (const one of [symbol, before]) {
        if (one !== null && !keys.includes(one)) {
          return { word: `${undone}: ${one} was removed in another window already.` }
        }
      }
      return inOrder(list, putBefore(keys, symbol, before))
    },
    undone,
  }
}

/** An entry some places up or down, from where it stands when the turn comes (a press of a key). */
export function movedBy(symbol: string, by: number): Edit {
  const undone = `${symbol} was not moved`
  return {
    on: (list) => {
      const keys = list.entries.map((one) => one.symbol)
      return keys.includes(symbol)
        ? inOrder(list, moveBy(keys, symbol, by))
        : { word: `${undone}: it was removed in another window already.` }
    },
    undone,
  }
}

function inOrder({ name, entries }: ListBase, order: readonly string[] | null): Made {
  if (order === null) return null
  const held = new Map(entries.map((one) => [one.symbol, one]))
  return { name, entries: order.flatMap((symbol) => held.get(symbol) ?? []) }
}

/** Another name. `from`: the one the person saw when the typing began. One that another window gave
 * meanwhile is not overwritten unseen. */
export function renamed(from: string, to: string): Edit {
  const undone = `The name “${to}” was not taken`
  return {
    on: ({ name, entries }) =>
      name === to
        ? null
        : name !== from
          ? { word: `${undone}: the list was named “${name}” in another window.` }
          : { name: to, entries },
    undone,
  }
}

// ------------------------------------------------------------------ what is said

/** Why a call was refused, as the end of a sentence; and that nobody knows, where no answer came. */
function because(undone: string, e: unknown): string {
  const message = e instanceof Error ? e.message : String(e)
  // Without an answer the change may have been made: the list that is shown says what holds.
  const unknown = !(e instanceof CallFailed) || e.status < 400
  return `${undone}${unknown ? ', as far as is known' : ''}: ${message}.`
}

function isCode(e: unknown, code: string): boolean {
  return e instanceof CallFailed && e.code === code
}

/** At the field where the name was typed. */
export function takenWords(name: string): string {
  return `A list named “${name}” is there already.`
}

/** The same where the field is gone. */
export function takenWhole(name: string): string {
  return `The name “${name}” was not taken: a list of this name is there already.`
}

export function deletedWords(name: string): string {
  return `“${name}” was deleted in another window.`
}

/** Why a list was not made, for its field. */
export function notMade(name: string, e: unknown): string {
  return isCode(e, 'name') ? takenWords(name) : because(`“${name}” was not made`, e)
}

/** Whether a call was refused because the name is taken. */
export function isTaken(e: unknown): boolean {
  return isCode(e, 'name')
}

/** Why a list of the broker's was not copied. */
export function notCopied(name: string, e: unknown): string {
  return because(`“${name}” was not copied`, e)
}

/** What a copy took of a longer list, or of one that names a symbol twice; null where it took all. */
export function copiedWords(name: string, listed: number, copied: number): string | null {
  return copied < listed ? `“${name}” was copied: ${copied} of its ${listed} entries.` : null
}

/** A name of its own for a copy: "Core 2", the first number that is free. */
export function freeName(name: string, taken: readonly string[]): string {
  for (let n = 2; ; n++) {
    const end = ` ${n}`
    const next = `${name.slice(0, LONGEST_NAME - end.length)}${end}`
    if (!taken.includes(next)) return next
  }
}

/** Why a list was not deleted; null where it is gone already. */
export function notDeleted(name: string, e: unknown): string | null {
  return isCode(e, 'watchlist') ? null : because(`“${name}” was not deleted`, e)
}

/** Why the lists were not put into an order. The backend refuses one that does not name every list. */
export function notOrdered(e: unknown): string {
  return isCode(e, 'invalid')
    ? 'The order was not changed: a list was added or deleted in another window at the same moment.'
    : because('The order was not changed', e)
}

function refused(edit: Edit, list: ListBase, name: string, e: unknown): Outcome {
  if (isCode(e, 'watchlist')) {
    return { made: false, why: 'gone', words: `${edit.undone}: ${deletedWords(list.name)}` }
  }
  if (isCode(e, 'name')) return { made: false, why: 'taken', words: takenWords(name) }
  const words = isCode(e, 'conflict')
    ? `${edit.undone}: the list was changed in another window at the same moment.`
    : because(edit.undone, e)
  return { made: false, why: 'other', words }
}

// ------------------------------------------------------------------ the queue

/** Puts a name and entries in place of those of a revision: the route `watchlist_replace`. */
export type Replace = (
  id: string,
  revision: number,
  name: string,
  entries: readonly ListEntry[],
) => Promise<ListBase>

export class Editing {
  private readonly replace: Replace
  /** The end of what waits. */
  private tail: Promise<unknown> = Promise.resolve()
  private running = 0
  /** The lists as their topic told them, and as the edits were answered. */
  private readonly topic = new Map<string, ListBase>()
  private readonly answers = new Map<string, ListBase>()

  constructor(replace: Replace) {
    this.replace = replace
  }

  /** Something is on its way or waits. */
  get busy(): boolean {
    return this.running > 0
  }

  /** The topic says how a list is. */
  told(list: ListBase): void {
    this.topic.set(list.id, list)
    if ((this.answers.get(list.id)?.revision ?? 0) <= list.revision) this.answers.delete(list.id)
  }

  /** The list at the newest revision that is known; null for one that nothing was told of. */
  newest(id: string): ListBase | null {
    return this.answers.get(id) ?? this.topic.get(id) ?? null
  }

  /** Makes an edit when what was asked before it is done. Never throws. */
  edit(id: string, edit: Edit): Promise<Outcome> {
    return this.turn(async () => {
      const list = this.newest(id)
      if (list === null) {
        return {
          made: false,
          why: 'other',
          words: `${edit.undone}: the list has not been read yet.`,
        }
      }
      const next = edit.on(list)
      if (next === null) return { made: true, list }
      if ('word' in next) return { made: false, why: 'other', words: next.word }
      try {
        const answer = await this.replace(id, list.revision, next.name, next.entries)
        this.answered(answer)
        return { made: true, list: answer }
      } catch (e) {
        // What an earlier answer said is no longer sure: the topic says how the list is.
        this.answers.delete(id)
        return refused(edit, list, next.name, e)
      }
    })
  }

  /** A list as a route answered it: also a new one, before its topic speaks. */
  answered(list: ListBase): void {
    if (list.revision > (this.topic.get(list.id)?.revision ?? 0)) this.answers.set(list.id, list)
  }

  /** Runs a job in the order it was asked for: a new list, a deletion, an order, a copy. */
  turn<T>(job: () => Promise<T>): Promise<T> {
    this.running += 1
    const done = this.tail.then(job).finally(() => {
      this.running -= 1
    })
    this.tail = done.catch(() => {})
    return done
  }
}
