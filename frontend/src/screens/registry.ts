/** The screens and their addresses (UI-01 base). Each is `#/<id>`. Only the screens that exist
 * are listed; the chart comes with R2. The workbench has its chain (WP-1.5 part 1); Status stays
 * the screen of an address that names none until the workbench is whole. */
import type { Component } from 'svelte'
import Status from './Status.svelte'
import Workbench from './Workbench.svelte'

export interface Screen {
  id: string
  title: string
  component: Component
}

export const SCREENS: readonly Screen[] = [
  { id: 'workbench', title: 'Workbench', component: Workbench },
  { id: 'status', title: 'Status', component: Status },
]

export const DEFAULT_SCREEN = 'status'
