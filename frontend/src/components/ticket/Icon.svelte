<script lang="ts">
  // The ticket's icons (WP-1.7S, S3; decided 2026-12-11): Load, Save and Clear as small outline
  // icons. Drawn here as paths, no icon package (the licence policy); the stroke is the text's
  // colour, so one drawing serves both themes. Clear is an eraser, not the bin that removes a leg in
  // the quantity control. The button that holds an icon keeps its word as its name.
  let { name, size = 15 }: { name: 'load' | 'save' | 'clear'; size?: number } = $props()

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
