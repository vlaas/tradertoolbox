// The notes of the chain in words (decided 2026-12-04, item 15).
import { create } from '@bufbuild/protobuf'
import { describe, expect, it } from 'vitest'
import { ChainExpirationSchema } from '../../gen/s3t/wire/v1/chain_pb'
import { NoteKind, NoteSchema } from '../../gen/s3t/wire/v1/channel_pb'
import { byExpiration, kindWords, linesOf, shownLines } from './notes'

const expiration = (key: string, note = '', smileNote = '') => {
  const [root, date] = key.split(':')
  return create(ChainExpirationSchema, { key, root, date, note, smileNote })
}
const note = (symbol: string, kind: NoteKind, text = '') =>
  create(NoteSchema, { symbol, kind, text })

const LIST = [
  expiration('SPXW:2026-12-18'),
  expiration('SPX:2026-12-18', 'an adjusted root', 'the smile is loose'),
  expiration('SPXW:2026-12-31'),
]

describe('the notes of a chain', () => {
  it('are written in the words of their kind, with the text of the backend', () => {
    const lines = linesOf(
      [
        note('SPX', NoteKind.UNREACHABLE, 'timeout'),
        note('SPXW:2026-12-31', NoteKind.CUT, '240 pairs over'),
        note('SPXQ:2026-12-31', NoteKind.LEFT_OUT),
      ],
      LIST,
    )
    expect(lines.slice(0, 3)).toEqual([
      { key: '', about: 'SPX', text: 'The broker could not be asked, it is tried again: timeout' },
      {
        key: 'SPXW:2026-12-31',
        about: '2026-12-31 SPXW',
        text: 'Not quoted, the subscription budget is used up: 240 pairs over',
      },
      { key: '', about: 'SPXQ:2026-12-31', text: 'Left out, the expiration could not be read' },
    ])
  })

  it('have the notes of the expirations themselves after them', () => {
    expect(linesOf([], LIST)).toEqual([
      { key: 'SPX:2026-12-18', about: '2026-12-18 SPX', text: 'an adjusted root' },
      { key: 'SPX:2026-12-18', about: '2026-12-18 SPX', text: 'the smile is loose' },
    ])
  })

  it('leave out a window of an expiration that is no longer listed', () => {
    const notes = [
      note('GONE:2026-12-01', NoteKind.WINDOW, 'not open'),
      note('SPXW:2026-12-18', NoteKind.WINDOW, 'not open'),
    ]
    expect(linesOf(notes, LIST).map((line) => line.key)).toEqual([
      'SPXW:2026-12-18',
      'SPX:2026-12-18',
      'SPX:2026-12-18',
    ])
  })

  it('mark the rows of their expirations', () => {
    const lines = linesOf([note('SPXW:2026-12-31', NoteKind.CUT)], LIST)
    expect([...byExpiration(lines)]).toEqual([
      ['SPXW:2026-12-31', ['Not quoted, the subscription budget is used up']],
      ['SPX:2026-12-18', ['an adjusted root', 'the smile is loose']],
    ])
  })

  it('are lines of the chain for the underlying and the open expirations only', () => {
    const lines = linesOf(
      [note('SPX', NoteKind.UNKNOWN), note('SPXW:2026-12-31', NoteKind.CUT)],
      LIST,
    )
    expect(shownLines(lines, ['SPXW:2026-12-18']).map((line) => line.about)).toEqual(['SPX'])
    expect(shownLines(lines, ['SPX:2026-12-18'])).toHaveLength(3)
  })

  it('have a word for a kind that this version does not know', () => {
    expect(kindWords(99 as NoteKind)).toBe('Note')
  })
})
