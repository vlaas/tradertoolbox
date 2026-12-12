// When the right side has tabs (WP-1.7S, S5), at the sizes measured on 2026-12-12: the right side
// is the window's height less 77 px, and 878 px wide at 1440, 718 at 1280, 462 at 1024.
import { describe, expect, it } from 'vitest'
import { tabbed } from './tabs'

describe('the tabs of the right side', () => {
  it('come where it is narrow or short, while the chain stands beside it', () => {
    expect(tabbed(true, 878, 823)).toBe(false) // 1440 by 900
    expect(tabbed(true, 804, 691)).toBe(false) // 1366 by 768
    expect(tabbed(true, 878, 623)).toBe(false) // 1440 by 700
    expect(tabbed(true, 878, 583)).toBe(true) // 1440 by 660: too short
    expect(tabbed(true, 718, 723)).toBe(true) // 1280 by 800: narrow
    expect(tabbed(true, 462, 523)).toBe(true) // 1024 by 600
  })

  it('never come where the areas stack, nor before the side is measured', () => {
    expect(tabbed(false, 788, 679)).toBe(false) // 800 by 560
    expect(tabbed(false, 600, 400)).toBe(false)
    expect(tabbed(true, 0, 0)).toBe(false)
  })
})
