/** The search of the symbol box (WB-09; WP-1.8, part 4, P1 and P2): what is asked while a person
 * types, and what a match says. No store and no screen: the pop-up holds one `Search` and draws
 * what it tells.
 *
 * - **The own matches are asked at every text,** at once: `broker=false`, which asks the broker for
 *   nothing (the own lists and the symbols seen).
 * - **The broker is asked after a pause in the typing** (`PAUSE_MS`), once, for the text as it then
 *   stands. Its answer has the own matches too, which it replaces.
 * - **The last text wins.** A new text ends what was asked for the one before, and an answer to an
 *   older text is dropped, also one that was already on its way.
 * - Without a text nothing is asked; `recent()` asks for the symbols opened last, without the broker.
 * - The own part stays as it was until its next answer, so the rows do not jump at every key; the
 *   broker's part is gone at once, and waits. */
import type { SymbolKind, SymbolRecord, SymbolSearchRecord } from './api'
import { sentence } from './format'

/** ms of typing without a key before the broker is asked (decided 2026-12-21, owner, P1). */
export const PAUSE_MS = 400

/** Asks the backend: the route `symbol_search`. */
export type Ask = (
  text: string,
  broker: boolean,
  signal: AbortSignal,
) => Promise<SymbolSearchRecord>

/** A row that the keys can make active and Enter choose: a match, or a row of a list. */
export interface Choice {
  symbol: string
  /** The id of its element, for the box's `aria-activedescendant`. */
  id: string
}

/** The broker's part of what was found. */
export type BrokerPart =
  /** Not asked: no text. */
  | { state: 'none' }
  /** The pause runs, or the question. */
  | { state: 'waiting' }
  | { state: 'answered'; matches: readonly SymbolRecord[] }
  /** It was not asked, or did not answer: that and why, as a sentence. */
  | { state: 'missing'; note: string }

export interface Found {
  /** The text that is asked about. */
  text: string
  /** The own matches, of `ownText`: the last answer. */
  own: readonly SymbolRecord[]
  ownText: string
  /** Why the own matches are not those of the text; null where they are. */
  ownNote: string | null
  broker: BrokerPart
}

export const NOTHING: Found = {
  text: '',
  own: [],
  ownText: '',
  ownNote: null,
  broker: { state: 'none' },
}

function why(e: unknown): string {
  return e instanceof Error ? e.message : String(e)
}

export class Search {
  private found: Found = NOTHING
  /** The number of the text: an answer of another one is dropped. */
  private number = 0
  private ending = new AbortController()
  private timer: ReturnType<typeof setTimeout> | null = null
  private closed = false
  private readonly ask: Ask
  private readonly told: (found: Found) => void
  private readonly pauseMs: number

  constructor(ask: Ask, told: (found: Found) => void, pauseMs = PAUSE_MS) {
    this.ask = ask
    this.told = told
    this.pauseMs = pauseMs
  }

  /** What was found so far. */
  get now(): Found {
    return this.found
  }

  /** The person has typed this text. */
  type(typed: string): void {
    const text = typed.trim()
    if (this.closed || (text === this.found.text && this.number > 0)) return
    const number = this.end()
    if (text === '') {
      this.tell({ ...NOTHING })
      return
    }
    this.tell({ ...this.found, text, ownNote: null, broker: { state: 'waiting' } })
    void this.own(number, text)
    this.timer = setTimeout(() => {
      this.timer = null
      void this.broker(number, text)
    }, this.pauseMs)
  }

  /** The symbols opened last, without a text and without the broker. */
  recent(): void {
    if (this.closed) return
    const number = this.end()
    this.tell({ ...NOTHING })
    void this.own(number, '')
  }

  /** Nothing more is asked, and what is on its way is ended. */
  close(): void {
    this.closed = true
    this.end()
  }

  /** Ends what was asked for the text before; the number of the next one. */
  private end(): number {
    this.ending.abort()
    this.ending = new AbortController()
    if (this.timer !== null) clearTimeout(this.timer)
    this.timer = null
    this.number += 1
    return this.number
  }

  private current(number: number): boolean {
    return !this.closed && number === this.number
  }

  private async own(number: number, text: string): Promise<void> {
    try {
      const answer = await this.ask(text, false, this.ending.signal)
      if (!this.current(number)) return
      this.tell({ ...this.found, own: answer.own, ownText: text, ownNote: null })
    } catch (e) {
      if (!this.current(number)) return
      this.tell({ ...this.found, ownNote: `Your symbols could not be read: ${why(e)}.` })
    }
  }

  private async broker(number: number, text: string): Promise<void> {
    try {
      const answer = await this.ask(text, true, this.ending.signal)
      if (!this.current(number)) return
      const broker: BrokerPart =
        answer.broker !== null
          ? { state: 'answered', matches: answer.broker }
          : { state: 'missing', note: sentence(answer.broker_note ?? 'the broker was not asked') }
      this.tell({ ...this.found, own: answer.own, ownText: text, ownNote: null, broker })
    } catch (e) {
      if (!this.current(number)) return
      const note = `The broker's matches are missing: ${why(e)}.`
      this.tell({ ...this.found, broker: { state: 'missing', note } })
    }
  }

  private tell(found: Found): void {
    this.found = found
    this.told(found)
  }
}

// ------------------------------------------------------------------ what a match says (P2)

/** The kinds that the box opens: what the topic `quotes` and the chain take (decision 12 of the
 * scope). Any other match is shown muted and is no choice. */
export function opens(kind: SymbolKind | string): boolean {
  return kind === 'equity' || kind === 'index'
}

const KINDS: Record<SymbolKind, string> = {
  equity: 'Stock',
  index: 'Index',
  future: 'Future',
  option: 'Option',
  crypto: 'Crypto',
  unknown: 'Unknown',
}

/** The kind of a match in one word: an ETF where the broker says it is a fund. */
export function kindWord(kind: SymbolKind | string, fund: boolean | null = null): string {
  if (kind === 'equity' && fund === true) return 'ETF'
  return KINDS[kind as SymbolKind] ?? KINDS.unknown
}

/** What stands beside the symbol: the broker's name, else the own lists it is in. */
export function described(found: SymbolRecord): string {
  if (found.name) return found.name
  return found.lists.length ? `in ${found.lists.join(', ')}` : ''
}
