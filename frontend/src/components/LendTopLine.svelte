<script lang="ts">
  // Lends its content to the top line while it is mounted (`stores/topline.svelte.ts`). It
  // renders nothing where it stands: the content is drawn in the top bar, with the state of the
  // screen that wrote it.
  import type { Snippet } from 'svelte'
  import { lend } from '../stores/topline.svelte'

  let { children }: { children: Snippet } = $props()
  $effect(() => lend(children))
</script>
