<script lang="ts">
  // The control that collapses a panel of the workbench's right side, and opens it again (WP-1.7S,
  // S5 changed; decided 2026-12-13, owner): at the end of the panel's first row, after its
  // information icon. The panel says what stays; the person's choice is kept by the workbench.
  //
  // An explicit tabindex: WebKit's Tab passes over a plain button (`PopupButton`).
  let {
    name,
    collapsed,
    stays,
    onchange,
  }: {
    /** The panel, for the button's name: "the ticket". */
    name: string
    collapsed: boolean
    /** What stays of the panel when collapsed, for the title. */
    stays: string
    onchange: (to: boolean) => void
  } = $props()
</script>

<button
  type="button"
  class="collapse"
  tabindex="0"
  aria-expanded={!collapsed}
  aria-label="{collapsed ? 'Expand' : 'Collapse'} {name}"
  title={collapsed ? `Expand ${name}` : `Collapse ${name}: ${stays} stay`}
  onclick={() => onchange(!collapsed)}
  data-testid="collapse">{collapsed ? '▸' : '▾'}</button
>

<style>
  .collapse {
    flex: none;
    width: 22px;
    height: 22px;
    padding: 0;
    font-size: 12px;
    line-height: 1;
  }
</style>
