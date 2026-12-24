/** The edits of the own watchlists in this window, and what is said of one that was not made (WB-09; WP-1.8R,
 * session 2, P4 and P5, 2026-12-23). They are the window's and not the screen's: an edit that waits when the
 * screen "Watchlists" is left is still made in its turn, and a refusal is said where the person then is.
 *
 * - **On the screen** the words stand in the line of the shown list. An edit of a list that is not shown any
 *   more names it.
 * - **On another screen** they stand in a pop-up under the top line (`EditSaid`), until they are closed or
 *   the screen is shown again. What was said on the screen goes with it: it was seen there.
 * - **The lists' order has no revision.** On the screen it is made from what the topic says; without it the
 *   lists are read first. An order made elsewhere between that read and the request is overwritten: only a
 *   revision, which is the backend's, would say so.
 * - A window that is closed or loaded anew drops what still waits, and nothing says so. */
import { watchlistList, watchlistOrder, watchlistRead, watchlistReplace } from '../lib/api'
import {
  deletedWords,
  type Edit,
  Editing,
  inList,
  type ListHead,
  notOrdered,
  type Outcome,
} from '../lib/lists'

/** The topic `watchlists` as the screen holds it (`Watchlists`). */
interface Told {
  readonly fresh: boolean
  readonly lists: readonly ListHead[]
}

/** ms that an order waits to be told, before the next one is made from what the topic said last. */
const TELLING_MS = 1000

class ListEdits {
  readonly editing = new Editing(watchlistReplace, watchlistRead)
  /** What was not made, and a list that went: said until it is closed or the next edit. */
  said = $state.raw<readonly string[]>([])
  /** What is said is no refusal: how much of a list was copied. */
  calm = $state(false)
  /** The list that the words are of, for the way to it; empty for none. */
  about = $state('')
  /** The lists as the screen is told them; null while another screen is shown. */
  topic = $state.raw<Told | null>(null)
  /** The list that the screen shows. */
  shown = ''
  /** The lists that are gone and need no word more: deleted here, or said with an edit. */
  readonly unsaid = new Set<string>()
  /** Those among them that this window deletes: an edit that comes after it has nothing to say. */
  readonly deleted = new Set<string>()
  /** Called when the topic has told the lists, and when the screen is left. */
  private heard: (() => void) | null = null

  /** The screen "Watchlists" is shown, with this topic. */
  enter(topic: Told): void {
    this.topic = topic
  }

  leave(topic: Told): void {
    if (this.topic !== topic) return
    this.topic = null
    this.shown = ''
    this.close()
    this.heard?.()
  }

  /** The topic has told the lists. */
  told(): void {
    this.heard?.()
  }

  say(words: string, { calm = false, about = '' } = {}): void {
    this.said = calm || this.calm ? [words] : [...this.said, words]
    this.calm = calm
    this.about = about
  }

  /** The words were read. */
  close(): void {
    this.said = []
    this.calm = false
    this.about = ''
  }

  /** The next edit takes the words away, but not those of an edit it was asked after in one go. */
  hush(): void {
    if (!this.editing.busy) this.close()
  }

  /** What to say of a list: it is named where it is not the one shown. */
  private of(id: string, words: string): string {
    return id === this.shown ? words : inList(this.editing.nameOf(id), words)
  }

  /** Something of a list that its panel has no place for. */
  sayOf(id: string, words: string): void {
    this.say(this.of(id, words), { about: id })
  }

  async edit(id: string, change: Edit): Promise<Outcome> {
    this.hush()
    const outcome = await this.editing.edit(id, change)
    if (outcome.made || outcome.why === 'taken') return outcome
    if (outcome.why === 'gone') {
      if (this.deleted.has(id)) return outcome
      // One sentence for both: the edit's names the deletion too.
      this.unsaid.add(id)
      const deleted = deletedWords(this.editing.nameOf(id))
      this.said = this.said.filter((words) => words !== deleted)
      this.say(outcome.words)
    } else {
      this.sayOf(id, outcome.words)
    }
    return outcome
  }

  /** Puts the lists into another order, made of the one they are in when the turn comes. The next change
   * of it waits until this one was told: it has no revision. */
  async order(change: (ids: readonly string[]) => readonly string[] | null): Promise<void> {
    this.hush()
    await this.editing.turn(async () => {
      try {
        const lists = this.topic?.fresh ? this.topic.lists : await watchlistList()
        const next = change(lists.map((one) => one.id))
        if (next === null) return
        await watchlistOrder(next)
        await this.telling(next)
      } catch (e) {
        this.say(notOrdered(e))
      }
    })
  }

  private async telling(order: readonly string[]): Promise<void> {
    const told = () =>
      this.topic === null || this.topic.lists.map((one) => one.id).join() === order.join()
    if (told()) return
    await new Promise<void>((done) => {
      const timer = setTimeout(done, TELLING_MS)
      this.heard = () => {
        if (!told()) return
        clearTimeout(timer)
        done()
      }
    })
    this.heard = null
  }
}

export const listEdits = new ListEdits()
