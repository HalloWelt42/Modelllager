<script lang="ts">
  // Darstellung: Hell, Dunkel, System und Schriftstufe; dieselbe Logik wie das native Menü.
  import {
    appearanceAction,
    scaleSteps,
    type Appearance,
    type ThemeMode,
  } from '../appearance';

  let {
    wert,
    aendern,
    oben,
    rechts,
  }: {
    wert: Appearance;
    aendern: (a: Appearance) => void;
    oben: number;
    rechts: number;
  } = $props();

  const THEMEN: { id: ThemeMode; name: string; zeichen: string }[] = [
    { id: 'light', name: 'Hell', zeichen: 'fa-sun' },
    { id: 'dark', name: 'Dunkel', zeichen: 'fa-moon' },
    { id: 'system', name: 'System', zeichen: 'fa-display' },
  ];
</script>

<div
  class="ml-darstellung offen"
  style:top="{oben}px"
  style:right="{rechts}px"
  role="dialog"
  aria-label="Darstellung"
  tabindex="-1"
  onclick={(ev) => ev.stopPropagation()}
  onkeydown={() => {}}
>
  <div>
    <h4>Thema</h4>
    <div class="ml-segment">
      {#each THEMEN as t (t.id)}
        <button
          class:aktiv={wert.mode === t.id}
          onclick={() => aendern({ ...wert, mode: t.id })}
          ><i class="fa-solid {t.zeichen}"></i>{t.name}</button
        >
      {/each}
    </div>
  </div>
  <div>
    <h4>Schrift</h4>
    <div class="ml-stufen">
      <button
        class="ml-rund"
        aria-label="Schrift kleiner"
        disabled={wert.scale <= scaleSteps[0]}
        onclick={() => aendern(appearanceAction(wert, 'font-decrease'))}
        ><i class="fa-solid fa-minus"></i></button
      >
      <b class="ml-zahl">{wert.scale} %</b>
      <button
        class="ml-rund"
        aria-label="Schrift größer"
        disabled={wert.scale >= scaleSteps[scaleSteps.length - 1]}
        onclick={() => aendern(appearanceAction(wert, 'font-increase'))}
        ><i class="fa-solid fa-plus"></i></button
      >
    </div>
  </div>
</div>
