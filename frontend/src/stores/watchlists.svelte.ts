/** The watchlists on the page (WB-09; WP-1.8, part 4): two topic stores, each made where a part of a
 * screen shows them and closed with it.
 *
 * - `Watchlists`: the topic `watchlists`, every list without its entries, in their order, and how many
 *   lists and entries there can be. It asks the broker for nothing, and goes on in a hidden window.
 * - `ListQuotes`: the topic `quotes` by a list's id: the list with its entries, the quotes of those
 *   that are quoted and the broker's metrics (`lib/listrows.ts`). Three pairs a quoted entry while
 *   it is held, none once it is closed (SUB-05). A list is asked by its id alone: symbols and a list
 *   together are refused. The Status screen's list by symbols is `QuoteList`. */
import { create } from '@bufbuild/protobuf'
import { QuotesTopicSchema, WatchlistsTopicSchema } from '../gen/s3t/wire/v1/channel_pb'
import {
  type Watchlists as Lists,
  WatchlistsSchema,
  type WatchlistSummary,
} from '../gen/s3t/wire/v1/watchlist_pb'
import { LIST, type ListView } from '../lib/listrows'
import type { Reader } from '../lib/topic'
import { TopicStore } from './topic.svelte'

const LISTS: Reader<Lists> = {
  empty: create(WatchlistsSchema),
  apply(_view, message) {
    if (message.body.case !== 'watchlists') throw new Error('not a message of this topic')
    return message.body.value
  },
}

export class Watchlists extends TopicStore<Lists> {
  constructor() {
    super({ case: 'watchlists', value: create(WatchlistsTopicSchema) }, LISTS)
  }

  /** The lists in their order; none until the first message. */
  get lists(): readonly WatchlistSummary[] {
    return this.value.list
  }

  /** How many lists there can be, and how many entries a list can have; 0 while it is not known. */
  get mostLists(): number {
    return this.value.mostLists
  }

  get mostEntries(): number {
    return this.value.mostEntries
  }
}

export class ListQuotes extends TopicStore<ListView> {
  /** The id of the list. */
  readonly id: string

  constructor(id: string) {
    super({ case: 'quotes', value: create(QuotesTopicSchema, { list: id }) }, LIST)
    this.id = id
  }

  /** The list, its rows and metrics. The values are live only while the store is `fresh`. */
  get view(): ListView {
    return this.value
  }
}
