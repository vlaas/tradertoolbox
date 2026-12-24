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
  notCopied,
  notDeleted,
  notMade,
  notMadeWhole,
  notOrdered,
  removed,
  renamed,
  roomForOne,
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

/** A backend that answers when the test says; its answer is the list as asked, one revision on. `reads`: the
 * lists that were read, each answered at once with `held`, or with an error where there is none. */
function backend() {
  const asked: Asked[] = []
  const reads: string[] = []
  const held = new Map<string, ListBase>()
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
    (id) => {
      reads.push(id)
      const one = held.get(id)
      if (one !== undefined) return Promise.resolve(one)
      return Promise.reject(new CallFailed(404, 'watchlist', 'there is no such list'))
    },
  )
  return { asked, reads, held, editing }
}

/** Every promise that is settled has told its followers. */
const settled = () => new Promise((resolve) => setTimeout(resolve))

const conflict = new CallFailed(409, 'conflict', 'the list is at revision 7 now')
const taken = new CallFailed(409, 'name', 'a list of this name exists')
const timeout = new CallFailed(0, 'timeout', 'the backend did not answer in 10 s')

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
    const { asked, reads, editing } = backend()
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
    expect(reads).toEqual([])
  })

  it('for a change elsewhere, or never answered, has the next one read the list where the topic has told no newer one', async () => {
    for (const [e, newest] of [
      [conflict, list(7, ['T', 'X'])],
      // The answer was lost, and the edit was made, or was not.
      [timeout, list(6, ['X'])],
      [timeout, list(5, ['T', 'X'])],
      [new CallFailed(503, 'http', 'HTTP 503'), list(5, ['T', 'X'])],
    ] as const) {
      const { asked, reads, held, editing } = backend()
      editing.told(list(4, ['SPY', 'T', 'X']))
      void editing.edit('a', removed('SPY'))
      const second = editing.edit('a', removed('T'))
      await settled()
      asked[0].answer()
      await settled()
      expect(asked[1]).toMatchObject({ revision: 5, symbols: ['X'] })
      asked[1].fail(e)
      expect(await second).toMatchObject({ made: false })
      held.set('a', newest)
      const third = editing.edit('a', added({ symbol: 'Y', kind: 'equity' }))
      const fourth = editing.edit('a', removed('X'))
      await settled()
      expect(reads).toEqual(['a'])
      expect(asked[2]).toMatchObject({
        revision: newest.revision,
        symbols: [...newest.entries.map((one) => one.symbol), 'Y'],
      })
      asked[2].answer()
      expect(await third).toMatchObject({ made: true })
      await settled()
      // Sure again: from the answer, and not read.
      expect(asked[3]).toMatchObject({ revision: newest.revision + 1 })
      expect(reads).toEqual(['a'])
      asked[3].answer()
      expect(await fourth).toMatchObject({ made: true })
    }
  })

  it('for a name that is taken, or as no list, leaves the last answer as it is', async () => {
    for (const e of [taken, new CallFailed(422, 'invalid', 'a list has at most 100 entries')]) {
      const { asked, reads, editing } = backend()
      editing.told(list(1, ['SPY', 'AAPL', 'T']))
      void editing.edit('a', movedBy('T', -1))
      const second = editing.edit('a', renamed('Core', 'Other'))
      const third = editing.edit('a', movedBy('T', 1))
      await settled()
      asked[0].answer()
      await settled()
      asked[1].fail(e)
      expect(await second).toMatchObject({ made: false })
      await settled()
      expect(asked[2]).toMatchObject({ revision: 2, symbols: ['SPY', 'AAPL', 'T'] })
      asked[2].answer()
      expect(await third).toMatchObject({ made: true, list: { revision: 3 } })
      expect(reads).toEqual([])
    }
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
    expect(await said(renamed('Core', 'Other'), taken)).toEqual({
      made: false,
      why: 'taken',
      words: 'A list named “Other” is there already.',
    })
    expect(
      await said(
        added({ symbol: 'BRK/B', kind: 'equity' }),
        new CallFailed(422, 'invalid', 'a list has at most 100 entries'),
      ),
    ).toMatchObject({ words: 'BRK/B was not added: a list has at most 100 entries.' })
    // No answer: it may have been made.
    expect(await said(removed('SPY'), timeout)).toMatchObject({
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
    expect(await words(removed('T'))).toBe('T is not in the list any more.')
    expect(await words(added({ symbol: 'SPY', kind: 'equity' }))).toBe(
      'SPY is in the list already.',
    )
    expect(await words(movedBy('T', 1))).toBe('T was not moved: it is not in the list any more.')
    expect(await words(movedBefore('T', null))).toBe(
      'T was not moved: it is not in the list any more.',
    )
    expect(await words(movedBefore('SPY', 'T'))).toBe(
      'SPY was not moved: T is not in the list any more.',
    )
    // At the end already.
    expect(await words(movedBy('SPY', 1))).toBeNull()
    expect(await words(movedBefore('SPY', null))).toBeNull()
    // Renamed elsewhere while this window typed: the other name is not overwritten unseen.
    expect(await words(renamed('Core', 'Mine'))).toBe(
      'The name “Mine” was not taken: the list was named “Theirs” in another window.',
    )
    // One that this window has sent itself meanwhile is its own.
    editing.told(list(3, ['SPY'], 'Mine too', 'c'))
    void editing.edit('c', renamed('Core', 'Mine', ['Mine too', 'Mine']))
    await settled()
    expect(asked.pop()).toMatchObject({ id: 'c', revision: 3, name: 'Mine' })
  })

  it('has nothing to do where the list is so already', async () => {
    const { asked, editing } = backend()
    editing.told(list(2, ['SPY'], 'Theirs'))
    const words = async (edit: Parameters<Editing['edit']>[1]) => {
      const outcome = await editing.edit('a', edit)
      return outcome.made ? null : outcome.words
    }
    expect(await words(renamed('Core', 'Theirs'))).toBeNull()
    expect(asked).toEqual([])
  })
})

describe('the limits', () => {
  it('refuse an entry more in the backend’s words, without asking it', async () => {
    const { asked, editing } = backend()
    editing.told(list(1, ['SPY', 'T']))
    const one = { symbol: 'X', kind: 'equity' }
    expect(await editing.edit('a', added(one, 2))).toEqual({
      made: false,
      why: 'other',
      words: 'X was not added: a list has at most 2 entries.',
    })
    // One that the list has is said to be that.
    expect(await editing.edit('a', added({ symbol: 'T', kind: 'equity' }, 2))).toMatchObject({
      words: 'T is in the list already.',
    })
    expect(asked).toEqual([])
    // The limit is not known, or there is room.
    void editing.edit('a', added(one, 0))
    await settled()
    expect(asked).toHaveLength(1)
  })

  it('refuse a list more in the backend’s words', () => {
    expect(() => roomForOne(['a', 'b'], 3)).not.toThrow()
    expect(() => roomForOne(['a', 'b'], 0)).not.toThrow()
    let refused: unknown
    try {
      roomForOne(['a', 'b'], 2)
    } catch (e) {
      refused = e
    }
    expect(notMade('X', refused)).toBe('“X” was not made: there are at most 2 lists.')
    expect(notCopied('X', refused, 'Y')).toBe(
      '“X” was not copied as “Y”: there are at most 2 lists.',
    )
  })
})

describe('a list that no topic tells', () => {
  it('is read before each edit: it is not shown any more, or not told yet', async () => {
    const { asked, reads, held, editing } = backend()
    editing.told(list(1, ['SPY', 'AAPL', 'T']))
    void editing.edit('a', removed('SPY'))
    void editing.edit('a', removed('AAPL'))
    void editing.edit('a', removed('T'))
    await settled()
    editing.untold('a') // the screen is left
    asked[0].answer()
    // Another window's edit, before the second one's turn.
    held.set('a', list(3, ['AAPL', 'T', 'X']))
    await settled()
    expect(asked[1]).toMatchObject({ revision: 3, symbols: ['T', 'X'] })
    held.set('a', list(4, ['T', 'X']))
    asked[1].answer()
    await settled()
    expect(asked[2]).toMatchObject({ revision: 4, symbols: ['X'] })
    expect(reads).toEqual(['a', 'a'])
  })

  it('says why an edit was not made that was never sent: the list is gone, or cannot be read', async () => {
    const { asked, editing } = backend()
    editing.told(list(1, ['SPY']))
    editing.untold('a')
    expect(await editing.edit('a', removed('SPY'))).toEqual({
      made: false,
      why: 'gone',
      words: 'SPY was not removed: “Core” was deleted in another window.',
    })
    const away = new Editing(
      () => Promise.reject(new Error('not asked')),
      () => Promise.reject(new CallFailed(0, 'unreachable', 'the backend does not answer')),
    )
    // It is known that it was not made.
    expect(await away.edit('a', removed('SPY'))).toEqual({
      made: false,
      why: 'other',
      words: 'SPY was not removed: the backend does not answer.',
    })
    expect(asked).toEqual([])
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
    expect(copiedWords('Core', 7, 5, ['A,B', 'C'])).toBe(
      '“Core” was copied: 5 of its 7 entries. Left out: “A,B”, “C”.',
    )
    expect(copiedWords('Core', 9, 2, ['1', '2', '3', '4', '5', '6', '7'])).toBe(
      '“Core” was copied: 2 of its 9 entries. Left out: “1”, “2”, “3”, “4”, “5” and 2 more.',
    )
  })
})

describe('what is said of a list', () => {
  it('that was not made or not deleted', () => {
    expect(notMade('Core', taken)).toBe('A list named “Core” is there already.')
    expect(notMadeWhole('Core', taken)).toBe(
      '“Core” was not made: a list of this name is there already.',
    )
    expect(notCopied('Core', taken)).toBe(
      '“Core” was not copied: a list of this name is there already.',
    )
    expect(notMade('X', new CallFailed(422, 'invalid', 'there are at most 50 lists'))).toBe(
      '“X” was not made: there are at most 50 lists.',
    )
    expect(notOrdered(new CallFailed(422, 'invalid', 'an order names every list once'))).toBe(
      'The order was not changed: a list was added or deleted at the same moment.',
    )
    expect(notDeleted('X', new CallFailed(404, 'watchlist', 'there is no such list'))).toBeNull()
    expect(notDeleted('X', new CallFailed(0, 'unreachable', 'the backend does not answer'))).toBe(
      '“X” was not deleted, as far as is known: the backend does not answer.',
    )
  })
})
