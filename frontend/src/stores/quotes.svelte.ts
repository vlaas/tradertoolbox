/** The store of the topic `quotes` (UI-03): a list of symbols and their latest values. Each part of
 * a screen that shows quotes has its own list; the backend keeps what all of them want. */
import { create } from '@bufbuild/protobuf'
import { QuotesTopicSchema } from '../gen/s3t/wire/v1/channel_pb'
import type { Topic } from '../lib/connection'
import { QUOTES, type QuotesView } from '../lib/quoterows'
import { TopicStore } from './topic.svelte'

function topicOf(symbols: readonly string[]): Topic {
  return { case: 'quotes', value: create(QuotesTopicSchema, { symbol: [...symbols] }) }
}

export class QuoteList extends TopicStore<QuotesView> {
  symbols = $state.raw<readonly string[]>([])

  constructor(symbols: readonly string[]) {
    super(topicOf(symbols), QUOTES)
    this.symbols = symbols
  }

  /** The rows. They are live only while the list is `fresh` (`lib/live.ts`). */
  get view(): QuotesView {
    return this.value
  }

  /** Ask for other symbols: subscribe anew, then end the old subscription. */
  setSymbols(symbols: readonly string[]): void {
    this.symbols = symbols
    this.change(topicOf(symbols))
  }
}
