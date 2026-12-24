/** The edits of the own watchlists (WB-09; WP-1.8, part 5; decided 2026-12-23, P4, P5 and P7): what an
 * edit makes of a list, their one queue, and what is said when one is not made. No store and no screen:
 * the screen "Watchlists" holds one `Editing` and draws what comes back.
 *
 * - **An edit is an intention by symbol or name,** "take SPY out", never by the number of a row: it is
 *   made on the list as it is when its turn comes. One that no longer fits is not sent, and says why.
 * - **One request an edit, one edit at a time, from a base that is sure** (WP-1.8R, session 2, P2 and P4):
 *   the newest of what the list's topic says (`told`) and the answer of the edit before, which comes sooner.
 *   The backend refuses an older one. Where nothing sure is known the list is read first: after an edit that
 *   another window's change refused, or whose answer never came, until the topic tells a newer one; and
 *   while no topic tells the list, because it is not shown (`untold`).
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

/** An entry more, at the end. `most`: the entries that a list can have, 0 where that is not known. One
 * more is not asked for, and refused in the backend's words. */
export function added(entry: ListEntry, most = 0): Edit {
  const undone = `${entry.symbol} was not added`
  return {
    on: ({ name, entries }) =>
      entries.some((one) => one.symbol === entry.symbol)
        ? { word: `${entry.symbol} is in the list already.` }
        : most > 0 && entries.length >= most
          ? { word: `${undone}: a list has at most ${most} entries.` }
          : { name, entries: [...entries, entry] },
    undone,
  }
}

/** Refuses a list more where there are as many as there can be, as the backend would, which is then not
 * asked. `most`: 0 where it is not known. */
export function roomForOne(lists: readonly unknown[], most: number): void {
  if (most > 0 && lists.length >= most) {
    throw new CallFailed(422, 'invalid', `there are at most ${most} lists`)
  }
}

/** Of an entry that an edit names: this window or another one has removed it. */
const GONE = 'is not in the list any more'

export function removed(symbol: string): Edit {
  return {
    on: ({ name, entries }) =>
      entries.some((one) => one.symbol === symbol)
        ? { name, entries: entries.filter((one) => one.symbol !== symbol) }
        : { word: `${symbol} ${GONE}.` },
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
          return { word: `${undone}: ${one === symbol ? 'it' : one} ${GONE}.` }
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
        : { word: `${undone}: it ${GONE}.` }
    },
    undone,
  }
}

function inOrder({ name, entries }: ListBase, order: readonly string[] | null): Made {
  if (order === null) return null
  const held = new Map(entries.map((one) => [one.symbol, one]))
  return { name, entries: order.flatMap((symbol) => held.get(symbol) ?? []) }
}

/** Another name. `from`: the one the person saw when the typing began; `given`: those that this window has
 * sent since. One that another window gave meanwhile is not overwritten unseen. */
export function renamed(from: string, to: string, given: readonly string[] = []): Edit {
  const undone = `The name “${to}” was not taken`
  return {
    on: ({ name, entries }) =>
      name === to
        ? null
        : name !== from && !given.includes(name)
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

/** Whether a call that failed leaves open how the list is: another window has changed it, or no answer said
 * whether the change was made. A name that is taken and a list that is refused leave it as it was. */
function leavesOpen(e: unknown): boolean {
  if (!(e instanceof CallFailed)) return true
  return e.status < 400 || e.status >= 500 || e.code === 'conflict' || e.code === 'watchlist'
}

/** At the field where the name was typed. */
export function takenWords(name: string): string {
  return `A list named “${name}” is there already.`
}

const TAKEN = 'a list of this name is there already'

/** The same where the field is gone. */
export function takenWhole(name: string): string {
  return `The name “${name}” was not taken: ${TAKEN}.`
}

/** What is said of a list that is not the one shown: it is named. */
export function inList(name: string, words: string): string {
  return `In “${name}”: ${words}`
}

export function deletedWords(name: string): string {
  return `“${name}” was deleted in another window.`
}

/** Why a list was not made, for its field. */
export function notMade(name: string, e: unknown): string {
  return isCode(e, 'name') ? takenWords(name) : because(`“${name}” was not made`, e)
}

/** The same where the field is gone. */
export function notMadeWhole(name: string, e: unknown): string {
  return isCode(e, 'name') ? `“${name}” was not made: ${TAKEN}.` : notMade(name, e)
}

/** Whether a call was refused because the name is taken. */
export function isTaken(e: unknown): boolean {
  return isCode(e, 'name')
}

/** Why a list of the broker's was not copied. */
export function notCopied(name: string, e: unknown, into?: string): string {
  const undone = `“${name}” was not copied${into === undefined ? '' : ` as “${into}”`}`
  return isCode(e, 'name') ? `${undone}: ${TAKEN}.` : because(undone, e)
}

/** Of the entries that a copy left out, how many are named in a line. */
const NAMED = 5

/** What a copy took of a longer list, of one that names a symbol twice, or of one with entries that are
 * none here, which are named (`left`); null where it took all. */
export function copiedWords(
  name: string,
  listed: number,
  copied: number,
  left: readonly string[] = [],
): string | null {
  if (copied >= listed) return null
  const words = `“${name}” was copied: ${copied} of its ${listed} entries.`
  if (left.length === 0) return words
  const named = left.slice(0, NAMED).map((symbol) => `“${symbol}”`)
  const more = left.length > NAMED ? ` and ${left.length - NAMED} more` : ''
  return `${words} Left out: ${named.join(', ')}${more}.`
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
    ? 'The order was not changed: a list was added or deleted at the same moment.'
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

/** The list could not be read before the edit, which was therefore not sent. */
function unread(edit: Edit, name: string, e: unknown): Outcome {
  if (isCode(e, 'watchlist')) {
    return { made: false, why: 'gone', words: `${edit.undone}: ${deletedWords(name)}` }
  }
  const message = e instanceof Error ? e.message : String(e)
  return { made: false, why: 'other', words: `${edit.undone}: ${message}.` }
}

// ------------------------------------------------------------------ the queue

/** Puts a name and entries in place of those of a revision: the route `watchlist_replace`. */
export type Replace = (
  id: string,
  revision: number,
  name: string,
  entries: readonly ListEntry[],
) => Promise<ListBase>

/** Reads a list as it is now: the route `watchlist_read`. */
export type Read = (id: string) => Promise<ListBase>

export class Editing {
  private readonly replace: Replace
  private readonly read: Read
  /** The end of what waits. */
  private tail: Promise<unknown> = Promise.resolve()
  private running = 0
  /** The lists as their topic tells them, while it does, and as the edits were answered. */
  private readonly topic = new Map<string, ListBase>()
  private readonly answers = new Map<string, ListBase>()
  /** The revision from which an edit was refused, or never answered: only a newer one is sure. */
  private readonly doubted = new Map<string, number>()
  private readonly names = new Map<string, string>()

  constructor(replace: Replace, read: Read) {
    this.replace = replace
    this.read = read
  }

  /** Something is on its way or waits. */
  get busy(): boolean {
    return this.running > 0
  }

  /** The topic says how a list is. */
  told(list: ListBase): void {
    this.topic.set(list.id, list)
    this.names.set(list.id, list.name)
    if ((this.answers.get(list.id)?.revision ?? 0) <= list.revision) this.answers.delete(list.id)
  }

  /** No topic tells the list from now on: another one is shown, or another screen. */
  untold(id: string): void {
    this.topic.delete(id)
  }

  /** The list at the newest revision that is known; null for one that nothing was told of. */
  newest(id: string): ListBase | null {
    return this.answers.get(id) ?? this.topic.get(id) ?? null
  }

  /** The name that a list had last; empty for one that nothing was told of. */
  nameOf(id: string): string {
    return this.names.get(id) ?? ''
  }

  /** The list that an edit is made from: what is known where that is sure, else read now. */
  private async base(id: string): Promise<ListBase> {
    const known = this.newest(id)
    if (known !== null && this.topic.has(id) && known.revision > (this.doubted.get(id) ?? 0)) {
      return known
    }
    const list = await this.read(id)
    this.doubted.delete(id)
    this.answered(list)
    return this.newest(id) ?? list
  }

  /** Makes an edit when what was asked before it is done. Never throws. */
  edit(id: string, edit: Edit): Promise<Outcome> {
    return this.turn(async () => {
      let list: ListBase
      try {
        list = await this.base(id)
      } catch (e) {
        return unread(edit, this.nameOf(id), e)
      }
      const next = edit.on(list)
      if (next === null) return { made: true, list }
      if ('word' in next) return { made: false, why: 'other', words: next.word }
      try {
        const answer = await this.replace(id, list.revision, next.name, next.entries)
        this.answered(answer)
        return { made: true, list: answer }
      } catch (e) {
        if (leavesOpen(e)) {
          this.answers.delete(id)
          this.doubted.set(id, list.revision)
        }
        return refused(edit, list, next.name, e)
      }
    })
  }

  /** A list as a route answered it: also a new one, before its topic speaks. */
  answered(list: ListBase): void {
    this.names.set(list.id, list.name)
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
