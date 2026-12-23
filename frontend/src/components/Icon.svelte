<script lang="ts">
  // The workbench's icons, small outlines. The ticket's Load, Save and Clear (WP-1.7S, S3; decided
  // 2026-12-11); the payoff's Graph, Table, Maximise and Restore (WP-1.7, part B; the plan of
  // 2026-12-13). Drawn here as paths, no icon package (the licence policy); the stroke is the
  // text's colour, so one drawing serves both themes. Clear is an eraser, not the bin that removes
  // a leg in the quantity control. The button that holds an icon keeps its word as its name. The
  // window's link (WP-1.8, part 3): two halves of a chain with their bar, and the same struck out.
  // The watchlist (WP-1.8, part 4; the owner's look, 2026-12-22): the lines of a list, shorter down,
  // with an eye at their foot. The bin (WP-1.8, part 5): removes an entry of a list, or the list. The grip: a row is
  // dragged by it.
  type Name =
    | 'load'
    | 'save'
    | 'clear'
    | 'graph'
    | 'table'
    | 'maximise'
    | 'restore'
    | 'link'
    | 'unlink'
    | 'watchlist'
    | 'bin'
    | 'grip'
  let { name, size = 15 }: { name: Name; size?: number } = $props()

  const PATHS: Record<typeof name, string[]> = {
    // An open folder.
    load: ['M3 19V5.5A1.5 1.5 0 0 1 4.5 4H9l2 2h6.5A1.5 1.5 0 0 1 19 7.5V10', 'M3 19l3-9h15l-3 9z'],
    // A floppy disk.
    save: [
      'M5 3h11l4 4v12a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2z',
      'M7 3v5h8V3',
      'M7 21v-7h10v7',
    ],
    // An eraser on its line.
    clear: ['M14.5 4.5l5 5L10 19H6l-2.5-2.5a1.5 1.5 0 0 1 0-2.1z', 'M9.5 9.5l5 5', 'M10 19h10'],
    // A line over its axes.
    graph: ['M3 3v18h18', 'M6 16l4-6 4 3 6-8'],
    // A table: its frame, its head and its columns.
    table: ['M3 4h18v16H3z', 'M3 9h18', 'M3 14.5h18', 'M9 4v16'],
    // Four corners pointing out.
    maximise: ['M4 9V4h5', 'M15 4h5v5', 'M20 15v5h-5', 'M9 20H4v-5'],
    // Four corners pointing in.
    restore: ['M9 4v5H4', 'M20 9h-5V4', 'M15 20v-5h5', 'M4 15h5v5'],
    link: ['M10 7.5H7a4.5 4.5 0 0 0 0 9h3', 'M14 7.5h3a4.5 4.5 0 0 1 0 9h-3', 'M8 12h8'],
    watchlist: [
      'M3 5.5h15',
      'M3 10.5h10',
      'M3 15.5h5',
      'M10.5 17c1.7-2.7 3.8-4 6.25-4s4.55 1.3 6.25 4c-1.7 2.7-3.8 4-6.25 4s-4.55-1.3-6.25-4z',
      'M16.75 15.4a1.6 1.6 0 1 0 0 3.2a1.6 1.6 0 1 0 0-3.2z',
    ],
    bin: ['M4 7h16', 'M10 11v6', 'M14 11v6', 'M6 7l1 13h10l1-13', 'M9 7V4h6v3'],
    // Six dots.
    grip: ['M9 6h.01', 'M15 6h.01', 'M9 12h.01', 'M15 12h.01', 'M9 18h.01', 'M15 18h.01'],
    unlink: [
      'M10 7.5H7a4.5 4.5 0 0 0 0 9h3',
      'M14 7.5h3a4.5 4.5 0 0 1 0 9h-3',
      'M8 12h8',
      'M4 3l16 18',
    ],
  }
</script>

<svg aria-hidden="true" width={size} height={size} viewBox="0 0 24 24">
  {#each PATHS[name] as d (d)}<path {d} />{/each}
</svg>

<style>
  svg {
    display: block;
    fill: none;
    stroke: currentColor;
    stroke-width: 1.8;
    stroke-linecap: round;
    stroke-linejoin: round;
  }
</style>
