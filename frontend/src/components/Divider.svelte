<script lang="ts">
  // A divider between two areas that is dragged to give the first one another width (WB-02: the
  // chain's divider reveals columns). A separator that takes the focus: the arrow keys move it by
  // a step, Home and End to its ends, and a double click puts it back. While it is dragged it is
  // caught at its initial width from both sides, so that this width is easy to find again (the
  // owner, 2026-12-04); the keys are not caught.
  import { caught } from '../lib/divider'

  let {
    width = $bindable(),
    least,
    most,
    stride,
    initial,
    snap = 0,
    label,
  }: {
    /** The width of the area before the divider, in px. */
    width: number
    least: number
    most: number
    /** px a press of an arrow key moves it. */
    stride: number
    /** The width a double click gives. */
    initial: number
    /** px each side of the initial width within which a drag is caught; 0 for none. */
    snap?: number
    label: string
  } = $props()

  let from: { x: number; width: number } | null = null

  function set(to: number): void {
    width = Math.round(Math.max(least, Math.min(most, to)))
  }

  function down(event: PointerEvent): void {
    if (event.button !== 0) return
    from = { x: event.clientX, width }
    ;(event.currentTarget as HTMLElement).setPointerCapture(event.pointerId)
    event.preventDefault()
  }

  function move(event: PointerEvent): void {
    if (from !== null) set(caught(from.width + event.clientX - from.x, initial, snap))
  }

  function up(): void {
    from = null
  }

  function key(event: KeyboardEvent): void {
    const to =
      event.key === 'ArrowLeft'
        ? width - stride
        : event.key === 'ArrowRight'
          ? width + stride
          : event.key === 'Home'
            ? least
            : event.key === 'End'
              ? most
              : null
    if (to === null) return
    event.preventDefault()
    set(to)
  }
</script>

<!-- A separator that can be moved is a control (the ARIA pattern of a window splitter): it takes
     the focus and has a value. -->
<!-- svelte-ignore a11y_no_noninteractive_tabindex, a11y_no_noninteractive_element_interactions -->
<div
  class="divider"
  role="separator"
  tabindex="0"
  aria-orientation="vertical"
  aria-label={label}
  aria-valuenow={Math.round(width)}
  aria-valuemin={Math.round(least)}
  aria-valuemax={Math.round(most)}
  title="{label}: drag, or use the arrow keys; a double click puts it back"
  data-testid="divider"
  onpointerdown={down}
  onpointermove={move}
  onpointerup={up}
  onpointercancel={up}
  ondblclick={() => set(initial)}
  onkeydown={key}
>
  <span class="grip"></span>
</div>

<style>
  .divider {
    display: flex;
    flex: 0 0 8px;
    align-items: center;
    justify-content: center;
    min-height: 160px;
    cursor: col-resize;
    touch-action: none;
  }
  .grip {
    width: 3px;
    height: 64px;
    border-radius: 2px;
    background: var(--border);
  }
  .divider:hover .grip,
  .divider:focus-visible .grip {
    background: var(--accent);
  }
</style>
