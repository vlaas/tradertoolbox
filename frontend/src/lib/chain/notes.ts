/** The notes of the chain in words (decided 2026-12-04, item 15): what the subscription does not
 * get and why, and what an expiration says of itself.
 *
 * - A note of the view (`Chain.notes`) names the underlying or the key of an expiration, and has
 *   a kind: it is written in the words of that kind, with the backend's text after them.
 * - An expiration has notes of its own (`note`, `smile_note`).
 * - An expiration with any of them has a mark in its row. The texts of the open expirations and
 *   of the underlying are lines of the chain's area, below the grid (`Chain.svelte` says why
 *   below); every text is in the information box. */
import type { ChainExpiration } from '../../gen/s3t/wire/v1/chain_pb'
import { type Note, NoteKind } from '../../gen/s3t/wire/v1/channel_pb'

const WORDS: Record<number, string> = {
  [NoteKind.UNKNOWN]: 'Not known to the broker',
  [NoteKind.CUT]: 'Not quoted, the subscription budget is used up',
  [NoteKind.UNREACHABLE]: 'The broker could not be asked, it is tried again',
  [NoteKind.LEFT_OUT]: 'Left out, the expiration could not be read',
  [NoteKind.WINDOW]: 'Its rows are not shown',
}

/** The kind of a note in words. */
export function kindWords(kind: NoteKind): string {
  return WORDS[kind] ?? 'Note'
}

export interface Line {
  /** The key of the expiration it is of; empty for the underlying or what is not listed. */
  key: string
  /** What it is about, for people: the date and root of an expiration, or the symbol. */
  about: string
  text: string
}

function aboutOf(expiration: ChainExpiration): string {
  return `${expiration.date} ${expiration.root}`
}

/** Every note as a line: those of the view first, then those of the expirations in their
 * order. A note on a window is left out when its expiration is not listed: it is of an
 * expiration that has just gone, and the store closes it. */
export function linesOf(notes: readonly Note[], expirations: readonly ChainExpiration[]): Line[] {
  const byKey = new Map(expirations.map((e) => [e.key, e]))
  const lines: Line[] = []
  for (const note of notes) {
    const expiration = byKey.get(note.symbol)
    if (note.kind === NoteKind.WINDOW && expiration === undefined) continue
    const words = kindWords(note.kind)
    lines.push({
      key: expiration?.key ?? '',
      about: expiration === undefined ? note.symbol : aboutOf(expiration),
      text: note.text === '' ? words : `${words}: ${note.text}`,
    })
  }
  for (const expiration of expirations) {
    for (const text of [expiration.note, expiration.smileNote]) {
      if (text !== '') lines.push({ key: expiration.key, about: aboutOf(expiration), text })
    }
  }
  return lines
}

/** The texts of the notes of each expiration, by its key: for the mark in its row. */
export function byExpiration(lines: readonly Line[]): Map<string, string[]> {
  const found = new Map<string, string[]>()
  for (const line of lines) {
    if (line.key === '') continue
    const texts = found.get(line.key)
    if (texts === undefined) found.set(line.key, [line.text])
    else texts.push(line.text)
  }
  return found
}

/** The lines beside the grid: of the underlying and of what is not listed, and of the open
 * expirations. The others are behind the mark of their row and in the information box. */
export function shownLines(lines: readonly Line[], open: readonly string[]): Line[] {
  const shown = new Set(open)
  return lines.filter((line) => line.key === '' || shown.has(line.key))
}
