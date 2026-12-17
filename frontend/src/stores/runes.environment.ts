/** The environment of the unit tests of a store in runes (WP-1.7R, part 3a): node, with the
 * modules compiled as the browser gets them. In vitest's own node environment the Svelte plugin
 * compiles for the server, where `$effect` does nothing, so a store that asks by its effects
 * never asks. It gives no document: a store that reads one has it made up by its test. The tests
 * named `*.svelte.test.ts` run in it (`vite.config.ts`). */
import type { Environment } from 'vitest/runtime'

export default {
  name: 'runes',
  viteEnvironment: 'client',
  setup: () => ({ teardown: () => {} }),
} satisfies Environment
