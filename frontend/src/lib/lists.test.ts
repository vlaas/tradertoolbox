// The edits of the own watchlists (WP-1.8, part 5): one request at a time from the newest revision that is
// known, an edit that no longer fits, and what is said of one that was not made.
import { describe, expect, it } from 'vitest'
import { CallFailed } from './api'
import {
  added,
  copiedWords,
  Editing,
  freeName,
  type ListBase,
  type ListEntry,
  movedBefore,
  movedBy,
  notDeleted,
  notMade,
  notOrdered,
  removed,
  renamed,
} from './lists'

const entries = (...symbols: string[]): ListEntry[] =>
  symbols.map((symbol) => ({ symbol, kind: 'equity' }))
const list = (revision: number, symbols: string[], name = 'Core', id = 'a'): ListBase => ({
  id,
  name,
  revision,
  entries: entries(...symbols),
})

interface Asked {
  id: string
  revision: number
  name: string
  symbols: string[]
  answer(): void
  fail(e: unknown): void
}

/** A backend that answers when the test says; its answer is the list as asked, one revision on. */
function backend() {
  const asked: Asked[] = []
  const editing = new Editing(
    (id, revision, name, wanted) =>
      new Promise((resolve, reject) => {
        const symbols = wanted.map((one) => one.symbol)
        asked.push({
          id,
          revision,
          name,
          symbols,
          answer: () => resolve({ id, name, revision: revision + 1, entries: wanted }),
          fail: reject,
        })
      }),
  )
  return { asked, editing }
}

/** Every promise that is settled has told its followers. */
const settled = () => new Promise((resolve) => setTimeout(resolve))

const conflict = new CallFailed(409, 'conflict', 'the list is at revision 7 now')

describe('the queue', () => {
  it('sends one edit at a time, each from the answer of the one before', async () => {
    const { asked, editing } = backend()
    editing.told(list(4, ['SPY', 'SPX', 'T']))
    const first = editing.edit('a', removed('SPY'))
    const second = editing.edit('a', added({ symbol: '/ES', kind: 'future' }))
    await settled()
    expect(asked).toHaveLength(1)
    expect(asked[0]).toMatchObject({ revision: 4, name: 'Core', symbols: ['SPX', 'T'] })
    expect(editing.busy).toBe(true)
    asked[0].answer()
    expect(await first).toMatchObject({ made: true, list: { revision: 5 } })
    await settled()
    expect(asked[1]).toMatchObject({ revision: 5, symbols: ['SPX', 'T', '/ES'] })
    asked[1].answer()
    expect(await second).toMatchObject({ made: true })
    await settled()
    expect(editing.busy).toBe(false)
  })

  it('is made from the topic where that is newer than the last answer, and not from an older one', async () => {
    const { asked, editing } = backend()
    editing.told(list(1, ['SPY', 'T']))
    void editing.edit('a', removed('T'))
    await settled()
    asked[0].answer()
    await settled()
    // An older message of the topic, still on its way, takes nothing back.
    editing.told(list(1, ['SPY', 'T']))
    expect(editing.newest('a')).toMatchObject({ revision: 2, entries: entries('SPY') })
    // Another window's edit.
    editing.told(list(3, ['SPY', 'AAPL']))
    void editing.edit('a', removed('SPY'))
    await settled()
    expect(asked[1]).toMatchObject({ revision: 3, symbols: ['AAPL'] })
  })

  it('moves a row from where it stands when its turn comes, one request a press', async () => {
    const { asked, editing } = backend()
    editing.told(list(1, ['A', 'B', 'C', 'D']))
    for (let i = 0; i < 2; i++) void editing.edit('a', movedBy('A', 1))
    void editing.edit('a', movedBefore('D', 'B'))
    for (let i = 0; i < 3; i++) {
      await settled()
      asked[i].answer()
    }
    expect(asked.map((one) => one.symbols.join(''))).toEqual(['BACD', 'BCAD', 'DBCA'])
    expect(asked.map((one) => one.revision)).toEqual([1, 2, 3])
  })

  it('makes an edit of another list in its turn, from that list', async () => {
    const { asked, editing } = backend()
    editing.told(list(1, ['SPY']))
    editing.told(list(9, ['T', 'SPX'], 'Other', 'b'))
    void editing.edit('a', removed('SPY'))
    void editing.edit('b', removed('T'))
    await settled()
    asked[0].answer()
    await settled()
    expect(asked[1]).toMatchObject({ id: 'b', revision: 9, name: 'Other', symbols: ['SPX'] })
  })

  it('goes on after a job that failed', async () => {
    const { editing } = backend()
    const failed = editing.turn(() => Promise.reject(new Error('no')))
    const next = editing.turn(() => Promise.resolve('done'))
    await expect(failed).rejects.toThrow('no')
    expect(await next).toBe('done')
  })
})

describe('an edit that is refused', () => {
  it('for a change elsewhere is not sent again, and the next one is made from what the topic says', async () => {
    const { asked, editing } = backend()
    editing.told(list(4, ['SPY', 'T']))
    const edit = editing.edit('a', removed('SPY'))
    await settled()
    asked[0].fail(conflict)
    expect(await edit).toEqual({
      made: false,
      why: 'other',
      words: 'SPY was not removed: the list was changed in another window at the same moment.',
    })
    await settled()
    expect(asked).toHaveLength(1)
    editing.told(list(7, ['SPY']))
    void editing.edit('a', removed('SPY'))
    await settled()
    expect(asked[1]).toMatchObject({ revision: 7, symbols: [] })
  })

  it('does not leave the later one on an answer that no longer holds', async () => {
    const { asked, editing } = backend()
    editing.told(list(4, ['SPY', 'T', 'X']))
    void editing.edit('a', removed('SPY'))
    const second = editing.edit('a', removed('T'))
    await settled()
    asked[0].answer()
    await settled()
    asked[1].fail(conflict)
    expect(await second).toMatchObject({ made: false })
    // The state file was put back to an older one, say: the topic is what holds.
    expect(editing.newest('a')).toMatchObject({ revision: 4 })
  })

  it('says which list is gone, which name is taken, and the backend’s own words else', async () => {
    const said = async (edit: Parameters<Editing['edit']>[1], e: unknown) => {
      const { asked, editing } = backend()
      editing.told(list(1, ['SPY']))
      const outcome = editing.edit('a', edit)
      await settled()
      asked[0].fail(e)
      return outcome
    }
    expect(
      await said(removed('SPY'), new CallFailed(404, 'watchlist', 'there is no such list')),
    ).toEqual({
      made: false,
      why: 'gone',
      words: 'SPY was not removed: “Core” was deleted in another window.',
    })
    expect(
      await said(
        renamed('Core', 'Other'),
        new CallFailed(409, 'name', 'a list of this name exists'),
      ),
    ).toEqual({ made: false, why: 'taken', words: 'A list named “Other” is there already.' })
    expect(
      await said(
        added({ symbol: 'BRK/B', kind: 'equity' }),
        new CallFailed(422, 'invalid', 'a list has at most 100 entries'),
      ),
    ).toMatchObject({ words: 'BRK/B was not added: a list has at most 100 entries.' })
    // No answer: it may have been made.
    expect(
      await said(
        removed('SPY'),
        new CallFailed(0, 'timeout', 'the backend did not answer in 10 s'),
      ),
    ).toMatchObject({
      words: 'SPY was not removed, as far as is known: the backend did not answer in 10 s.',
    })
  })
})

describe('an edit that no longer fits', () => {
  it('is not sent, and says why', async () => {
    const { asked, editing } = backend()
    editing.told(list(2, ['SPY'], 'Theirs'))
    const words = async (edit: Parameters<Editing['edit']>[1]) => {
      const outcome = await editing.edit('a', edit)
      return outcome.made ? null : outcome.words
    }
    expect(await words(removed('T'))).toBe('T was removed in another window already.')
    expect(await words(added({ symbol: 'SPY', kind: 'equity' }))).toBe(
      'SPY is in the list already.',
    )
    expect(await words(movedBy('T', 1))).toBe(
      'T was not moved: it was removed in another window already.',
    )
    expect(await words(movedBefore('SPY', 'T'))).toBe(
      'SPY was not moved: T was removed in another window already.',
    )
    // At the end already.
    expect(await words(movedBy('SPY', 1))).toBeNull()
    expect(await words(movedBefore('SPY', null))).toBeNull()
    // Renamed elsewhere while this window typed: the other name is not overwritten unseen.
    expect(await words(renamed('Core', 'Mine'))).toBe(
      'The name “Mine” was not taken: the list was named “Theirs” in another window.',
    )
    // The name it has already: nothing to do and nothing to say.
    expect(await words(renamed('Core', 'Theirs'))).toBeNull()
    expect(asked).toEqual([])
    expect(await editing.edit('b', removed('SPY'))).toMatchObject({
      made: false,
      words: 'SPY was not removed: the list has not been read yet.',
    })
  })
})

describe('a copy of a list of the broker', () => {
  it('proposes the first free name, no longer than a name can be', () => {
    expect(freeName('Core', ['Core'])).toBe('Core 2')
    expect(freeName('Core', ['Core', 'Core 2', 'Core 3'])).toBe('Core 4')
    const long = 'x'.repeat(64)
    expect(freeName(long, [long])).toBe(`${'x'.repeat(62)} 2`)
  })

  it('says how much of a longer list it took, and nothing where it took all', () => {
    expect(copiedWords('Long list', 120, 100)).toBe(
      '“Long list” was copied: 100 of its 120 entries.',
    )
    expect(copiedWords('Core', 5, 5)).toBeNull()
  })
})

describe('what is said of a list', () => {
  it('that was not made or not deleted', () => {
    expect(notMade('Core', new CallFailed(409, 'name', 'a list of this name exists'))).toBe(
      'A list named “Core” is there already.',
    )
    expect(notMade('X', new CallFailed(422, 'invalid', 'there are at most 50 lists'))).toBe(
      '“X” was not made: there are at most 50 lists.',
    )
    expect(notOrdered(new CallFailed(422, 'invalid', 'an order names every list once'))).toBe(
      'The order was not changed: a list was added or deleted in another window at the same moment.',
    )
    expect(notDeleted('X', new CallFailed(404, 'watchlist', 'there is no such list'))).toBeNull()
    expect(notDeleted('X', new CallFailed(0, 'unreachable', 'the backend does not answer'))).toBe(
      '“X” was not deleted, as far as is known: the backend does not answer.',
    )
  })
})
