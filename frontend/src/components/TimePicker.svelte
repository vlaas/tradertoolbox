<script lang="ts">
  // Which time the screens show (UI-12): the exchange time of each instrument (the default),
  // local time, UTC, or a zone by its name. Every time on a screen says its zone. A name of the
  // browser's list of zones applies as soon as it is typed or picked; any other name on Enter or
  // when the field is left. (WebKit gives Enter to the open list of suggestions.)
  //
  // In the top line it is "ET ▾" (WP-1.7S, S1): the short name of the zone shown, and a pop-up
  // with the choices as radios, which the arrow keys move between in every engine, and the field
  // of a zone's name.
  import { untrack } from 'svelte'
  import { isZone, localZone, MARKET_ZONE, zoneName } from '../lib/zones'
  import { setTimes, settings } from '../stores/settings.svelte'
  import PopupButton from './PopupButton.svelte'

  const id = $props.id()
  const FIXED = ['exchange', 'local', 'UTC']
  let mode = $state(FIXED.includes(settings.times) ? settings.times : 'zone')
  let typed = $state(FIXED.includes(settings.times) ? '' : settings.times)
  let bad = $state(false)
  // A choice that another window made is shown here too (stores/settings.svelte.ts).
  $effect(() => {
    const times = settings.times
    untrack(() => {
      if (FIXED.includes(times)) {
        if (mode !== 'zone' || typed.trim() === '' || isZone(typed.trim())) mode = times
      } else {
        mode = 'zone'
        typed = times
        bad = false
      }
    })
  })
  // A choice is for now: its label is the zone's name today.
  const today = new Date()
  const zones = Intl.supportedValuesOf('timeZone')
  const known = new Set(zones)
  const choices = [
    { value: 'exchange', words: `Exchange (${zoneName(MARKET_ZONE, today)})` },
    { value: 'local', words: `Local (${zoneName(localZone(), today)})` },
    { value: 'UTC', words: 'UTC' },
    { value: 'zone', words: 'A zone…' },
  ]

  /** The zone of the choice that applies, by its short name: what the button says. */
  const short = $derived(
    settings.times === 'exchange'
      ? zoneName(MARKET_ZONE, today)
      : settings.times === 'local'
        ? zoneName(localZone(), today)
        : zoneName(settings.times, today),
  )
  const words = $derived(
    settings.times === 'exchange'
      ? `exchange time (${short})`
      : settings.times === 'local'
        ? `local time (${short})`
        : `${settings.times} (${short})`,
  )

  function pick(value: string): void {
    mode = value
    bad = false
    if (value !== 'zone') setTimes(value)
  }

  function apply(): void {
    const name = typed.trim()
    bad = !isZone(name)
    if (!bad) setTimes(name)
  }

  /** A name of the browser's list applies at once: picking a suggestion is enough. */
  function typing(): void {
    if (known.has(typed.trim())) apply()
  }

  function enter(event: SubmitEvent): void {
    event.preventDefault()
    apply()
  }
</script>

<PopupButton
  haspopup="dialog"
  boxRole="dialog"
  boxLabel="Times"
  testid="times"
  label="Times: {words}"
  title="Times: {words}"
>
  {#snippet trigger()}{short}<span aria-hidden="true" class="caret">▾</span>{/snippet}
  {#snippet children()}
    <fieldset>
      <legend>Times</legend>
      {#each choices as choice (choice.value)}
        <label>
          <input
            type="radio"
            name="times-{id}"
            value={choice.value}
            checked={mode === choice.value}
            onchange={() => pick(choice.value)}
          />
          {choice.words}
        </label>
      {/each}
    </fieldset>
    {#if mode === 'zone'}
      <form onsubmit={enter}>
        <input
          bind:value={typed}
          list="time-zones"
          oninput={typing}
          onchange={apply}
          placeholder="Europe/Tallinn"
          aria-label="Time zone by its name"
          aria-invalid={bad}
          spellcheck="false"
          autocomplete="off"
          data-testid="time-zone"
        />
        <datalist id="time-zones">
          {#each zones as zone (zone)}<option value={zone}></option>{/each}
        </datalist>
      </form>
    {/if}
  {/snippet}
</PopupButton>

<style>
  .caret {
    color: var(--muted);
    font-size: 10px;
  }
  fieldset {
    display: grid;
    gap: var(--space-2);
    margin: 0;
    padding: 0;
    border: none;
  }
  legend {
    margin-bottom: var(--space-3);
    padding: 0;
    font-weight: 600;
  }
  label {
    display: flex;
    align-items: center;
    gap: var(--space-3);
    white-space: nowrap;
  }
  input[type='radio'] {
    height: auto;
    margin: 0;
    padding: 0;
    accent-color: var(--accent);
  }
  form {
    margin-top: var(--space-3);
  }
  form input {
    width: 180px;
    height: 24px;
    font-size: 12px;
  }
  form input[aria-invalid='true'] {
    border-color: var(--error);
  }
</style>
