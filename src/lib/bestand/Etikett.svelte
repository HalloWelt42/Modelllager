<script lang="ts">
  import { etikett } from './etikett.svelte.ts';

  let feld: HTMLDivElement;
  let links = $state(0);
  let oben = $state(0);

  // Am Zeiger, aber immer ganz im Fenster
  $effect(() => {
    if (!etikett.sichtbar || !feld) return;
    void etikett.html;
    const r = feld.getBoundingClientRect();
    links = Math.min(Math.max(8, etikett.x + 16), innerWidth - r.width - 8);
    oben =
      etikett.y + 18 + r.height > innerHeight - 8
        ? Math.max(8, etikett.y - r.height - 14)
        : etikett.y + 18;
  });
</script>

<div
  class="ml-etikett"
  class:sichtbar={etikett.sichtbar}
  role="tooltip"
  bind:this={feld}
  style:left="{links}px"
  style:top="{oben}px"
>
  {@html etikett.html}
</div>
