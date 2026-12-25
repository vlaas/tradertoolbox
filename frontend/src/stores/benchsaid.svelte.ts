/** What was not made on the workbench of this window, said after the screen was left (WP-1.8R, session 3;
 * the review of 2026-12-23: an edit that still waited when the workbench was left was dropped, and nothing
 * said so). The twin of the lists' edits that wait when their screen is left (`stores/listedits.svelte.ts`),
 * but for one thing: an edit of a ticket that waited is not made, since its store is closed with the
 * screen (`lib/ticket/working.ts`).
 *
 * - `Following` says it here when the screen is left (`stores/following.svelte.ts`).
 * - **On another screen** the words stand in the pop-up under the top line (`EditSaid`), until they are
 *   closed.
 * - **Back on the workbench** they are the ticket's word, in the line under its legs: the next `Following`
 *   takes them (`take`), and the pop-up has nothing more to say.
 * - A window that is closed or loaded anew drops them. */
class BenchSaid {
  /** The words; null for none. */
  said = $state<string | null>(null)

  say(words: string): void {
    this.said = words
  }

  /** The words were read. */
  close(): void {
    this.said = null
  }

  /** The words, for the workbench that is shown again: they are its own from here on. */
  take(): string | null {
    const { said } = this
    this.said = null
    return said
  }
}

export const benchSaid = new BenchSaid()
