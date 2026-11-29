/** Reads OptionStrat's figures at expiry for structures with typed entry prices and compares
 * them with the application's (WB-11, QA-06; `docs/acceptance/R1.md`).
 *
 *     cd backend && uv run python tools/expiry_figures.py --json > /tmp/figures.json
 *     cd frontend && node tools/optionstrat.ts /tmp/figures.json
 *
 * or in one line, the figures on the standard input:
 *
 *     cd backend && uv run python tools/expiry_figures.py --json | (cd ../frontend && node tools/optionstrat.ts)
 *
 * The structures, their entry prices and the application's figures come from
 * `backend/tools/expiry_figures.py`, so the inputs are stated once. This tool opens OptionStrat's
 * strategy builder once per structure, in the Chromium of the browser suite, and reads the
 * summary above its table (`optionstrat_read.ts` has what is known of the site).
 *
 * A stated check of an outside site, to be run by hand:
 *
 * - No login and nothing of an account: the builder shows these figures to anybody.
 * - It reads. Nothing is typed, clicked or sent but the addresses, which hold the legs and the
 *   made-up entry prices of the list.
 * - One page at a time, a pause between two, a page per structure.
 * - Nothing is stored. The page also shows quotes; they are not read and not printed.
 * - It depends on how an outside page is written today. When the page cannot be read, it says so
 *   and ends with an error; it does not guess. A page that asks whether a person is there is
 *   such a page: the tool goes no further.
 *
 * It ends with 0 when every figure of every structure agrees, 1 when one differs or a page could
 * not be read, 2 when it was called wrongly. */
import { readFile } from 'node:fs/promises'
import { text } from 'node:stream/consumers'
import { chromium } from '@playwright/test'
import {
  address,
  differences,
  figuresText,
  legsOf,
  readSummary,
  type Structure,
} from './optionstrat_read.ts'

const PAUSE_MS = 3000
const PAGE_MS = 30_000

async function structures(file: string | undefined): Promise<Structure[]> {
  const raw = file === undefined ? await text(process.stdin) : await readFile(file, 'utf8')
  const made: unknown = JSON.parse(raw)
  if (!Array.isArray(made) || made.length === 0) throw new Error('no structures')
  return made as Structure[]
}

async function main(): Promise<number> {
  const [file, ...more] = process.argv.slice(2)
  if (more.length > 0 || file?.startsWith('-')) {
    console.error('usage: node tools/optionstrat.ts [FILE.json]   (see the head of the file)')
    return 2
  }
  let asked: Structure[]
  try {
    asked = await structures(file)
  } catch (e) {
    console.error(`the figures of expiry_figures.py --json cannot be read: ${String(e)}`)
    return 2
  }
  let agreeing = 0
  const browser = await chromium.launch()
  try {
    for (const [i, structure] of asked.entries()) {
      if (i > 0) await new Promise((resolve) => setTimeout(resolve, PAUSE_MS))
      const url = address(structure)
      console.log(`${i + 1}. ${structure.name}`)
      console.log(`     ${url}`)
      const page = await browser.newPage({ viewport: { width: 1700, height: 1000 } })
      try {
        await page.goto(url, { waitUntil: 'domcontentloaded', timeout: PAGE_MS })
        await page.getByText('MAX PROFIT:').first().waitFor({ timeout: PAGE_MS })
        await page.waitForTimeout(1500) // the page writes its own form of the address
        const summary = readSummary(await page.evaluate(() => document.body.innerText))
        const kept = JSON.stringify(legsOf(page.url())) === JSON.stringify(legsOf(url))
        if (summary === null) {
          console.log('     NOT READ: the page has no summary that this tool knows')
        } else if (!kept) {
          console.log(`     NOT READ: the page changed the legs: ${page.url()}`)
        } else {
          const found = differences(structure, summary)
          const ours = [
            structure.profit_unlimited ? 'unlimited' : Math.abs(structure.max_profit ?? 0),
            structure.loss_unlimited ? 'unlimited' : Math.abs(structure.max_loss ?? 0),
          ] as const
          console.log(
            `     the application: ${figuresText(ours[0], ours[1], structure.breakevens)}`,
          )
          console.log(
            `     OptionStrat:     ${figuresText(summary.maxProfit, summary.maxLoss, summary.breakevens)}`,
          )
          for (const difference of found) console.log(`     DIFFERS  ${difference}`)
          if (found.length === 0) {
            console.log('     agree')
            agreeing += 1
          }
        }
      } catch (e) {
        const why = e instanceof Error ? e.message.split('\n', 1)[0] : String(e)
        console.log(`     NOT READ: ${why}`)
      } finally {
        await page.close()
      }
    }
  } finally {
    await browser.close()
  }
  console.log(
    `\n${agreeing} of ${asked.length} structures agree, to the cent, a loss as an amount.`,
  )
  return agreeing === asked.length ? 0 : 1
}

process.exit(await main())
