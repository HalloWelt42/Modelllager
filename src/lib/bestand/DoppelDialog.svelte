<script lang="ts">
  // Doppel auflösen: Folgenvorschau mit beiden Orten und den betroffenen Dateien, dann ausdrückliche Bestätigung.
  import type { Doppel, DoppelVorschau, Karte } from './typen.ts';
  import { dauer, groesse, ORT } from './sicht.ts';
  import { zustand } from './zustand.svelte.ts';
  import HalteKnopf from './HalteKnopf.svelte';

  let { karte: k, zu }: { karte: Karte; zu: () => void } = $props();

  let vorschau = $state<DoppelVorschau | null>(null);
  // Vorgabe des Nutzers (KI-47, Frage 3): die Kopie in LM Studio als Arbeitskopie behalten
  let wahl = $state<'arbeitskopie' | 'verweis'>('arbeitskopie');

  $effect(() => {
    zustand
      .doppelVorschau(k.id)
      .then((v) => (vorschau = v))
      .catch(() => (vorschau = null));
  });

  const istLms = (d: Doppel) =>
    d.aufloesung === 'verweis' || d.wo.startsWith('LM Studio');
  const nachId = (id: string) => zustand.daten?.karten.find((x) => x.id === id);
  const zusammen = (d: Doppel) =>
    vorschau?.zusammenlegen.find((z) => z.mit === d.mit);
  const stufe = (x: Karte | undefined) =>
    x ? `${x.name} ${x.marken.slice(1).join(' ')}` : '';

  function anwenden(d: Doppel) {
    if (istLms(d)) {
      if (wahl === 'arbeitskopie') zustand.arbeitskopie(k);
      else zustand.ersetzen(k);
    } else zustand.zusammenlegen(k, d.mit);
    zu();
  }
</script>

{#snippet dateiliste(namen: string[], zeichen: string)}
  {#if namen.length}
    <div class="ml-folgen">
      {#each namen.slice(0, 40) as n (n)}<div>
          <i class="fa-solid {zeichen}"></i><code>{n}</code><span></span>
        </div>{/each}
      {#if namen.length > 40}<div>
          <i></i><span>und {namen.length - 40} weitere</span><span></span>
        </div>{/if}
    </div>
  {/if}
{/snippet}

<h2>
  <i class="fa-solid fa-clone"></i>{k.name}
  <span class="ml-chip">{k.marken.join(' ')}</span>
</h2>

{#each k.doppelt as d, i (d.wo + d.mit)}
  {#if i > 0}<hr style="border:0;height:1px;background:var(--rand)" />{/if}
  {#if istLms(d)}
    {@const bereit = k.ablage === 'ok' && !!vorschau?.ersetzbar}
    <div class="ml-orte">
      <div data-karte class="ml-ort">
        <i class="fa-solid fa-laptop geraet"></i><b>LM Studio am Mac</b><span
          >{vorschau?.lmstudio ?? ''}</span
        ><span class="ml-zahl">{groesse(d.bytes)} · eigene Kopie</span>
      </div>
      <div class="ml-gleich" title={d.pruefung}>
        <i class="fa-solid fa-equals"></i>
      </div>
      <div data-karte class="ml-ort behalten">
        <i class="fa-solid fa-server geraet"></i><b>Hauptlager auf dem NAS</b
        ><span>{vorschau?.ablage ?? ''}</span><span
          >{k.ablage === 'ok'
            ? 'abgelegt und geprüft'
            : 'wartet auf das Ablegen'}</span
        >
      </div>
    </div>
    <div class="ml-segment">
      <button
        class:aktiv={wahl === 'arbeitskopie'}
        onclick={() => (wahl = 'arbeitskopie')}
        ><i class="fa-solid fa-laptop"></i>Als Arbeitskopie behalten</button
      >
      <button
        class:aktiv={wahl === 'verweis'}
        onclick={() => (wahl = 'verweis')}
        ><i class="fa-solid fa-link"></i>Durch Links ersetzen</button
      >
    </div>
    {#if wahl === 'verweis'}
      <div class="ml-gewinn">
        <b class="ml-zahl">{groesse(d.bytes)}</b><span
          >frei am Mac, sobald der Papierkorb geleert ist. LM Studio lädt dann
          vom NAS, erstes Laden etwa {dauer(d.bytes)}.</span
        >
      </div>
      <div>
        <b>Was passiert</b> ({d.dateien.length} Dateien in LM Studio werden gegen
        die Prüfsummen des Hauptlagers geprüft, kommen in den Papierkorb und werden
        zu Links aufs Hauptlager)
      </div>
      {@render dateiliste(d.dateien, 'fa-link')}
      {#if !bereit}
        <div class="ml-zeile">
          <span class="symbol" style="--fa:var(--led-ablage)"
            ><i class="fa-solid fa-hourglass-half"></i></span
          >
          <span
            >{vorschau?.grund ||
              'Erst wenn das Modell geprüft im Hauptlager liegt, lässt sich ersetzen.'}</span
          ><span></span>
        </div>
      {/if}
    {:else}
      <div class="ml-gewinn">
        <b class="ml-zahl"><i class="fa-solid fa-bolt"></i></b><span
          >Bleibt am Mac und lädt schnell. Das Modelllager führt sie als
          Arbeitskopie; sie zählt nicht mehr als Doppel.</span
        >
      </div>
    {/if}
    <div class="knoepfe">
      <button class="ml-knopf" onclick={zu}>Abbrechen</button>
      {#if wahl === 'verweis'}
        <HalteKnopf
          zeichen="fa-link"
          text="Halten: Prüfen und ersetzen"
          gesperrt={!bereit}
          ausloesen={() => anwenden(d)}
        />
      {:else}
        <button class="ml-knopf primaer" onclick={() => anwenden(d)}
          ><i class="fa-solid fa-check"></i>Als Arbeitskopie führen</button
        >
      {/if}
    </div>
  {:else if d.aufloesung === 'zusammenlegen'}
    {@const plan = zusammen(d)}
    <div class="ml-orte">
      <div data-karte class="ml-ort behalten">
        <i class="fa-solid fa-server geraet"></i><b>{stufe(k)}</b><span
          >{vorschau?.ablage ?? ''}</span
        >
      </div>
      <div class="ml-gleich" title={d.pruefung}>
        <i class="fa-solid fa-equals"></i>
      </div>
      <div data-karte class="ml-ort">
        <i class="fa-solid fa-server geraet"></i><b
          >{stufe(nachId(d.mit)) || d.wo}</b
        ><span>ki-modelle/{d.mit}</span>
      </div>
    </div>
    <div class="ml-gewinn">
      <b class="ml-zahl">{groesse(d.bytes)}</b><span
        >frei auf dem NAS. Beide Fassungen bleiben vollständig, gleiche Dateien
        liegen nur noch einmal auf der Platte (harte Links).</span
      >
    </div>
    <div>
      <b>Was passiert</b> ({d.dateien.length} Dateien mit gleichen Prüfsummen werden
      zu einer Datei mit zwei Namen)
    </div>
    {@render dateiliste(d.dateien, 'fa-equals')}
    {#if plan?.grund}
      <div class="ml-zeile">
        <span class="symbol" style="--fa:var(--led-ablage)"
          ><i class="fa-solid fa-hourglass-half"></i></span
        ><span>{plan.grund}</span><span></span>
      </div>
    {/if}
    <div class="knoepfe">
      <button class="ml-knopf" onclick={zu}>Abbrechen</button>
      <HalteKnopf
        zeichen="fa-equals"
        text="Halten: Zusammenlegen"
        gesperrt={!plan || !!plan.grund}
        ausloesen={() => anwenden(d)}
      />
    </div>
  {:else}
    <div class="ml-orte">
      <div data-karte class="ml-ort">
        <i class="fa-solid fa-hard-drive geraet"></i><b>{d.wo}</b><span
          class="ml-zahl">{groesse(d.bytes)}</span
        >
      </div>
      <div class="ml-gleich" title={d.pruefung}>
        <i class="fa-solid fa-equals"></i>
      </div>
      <div data-karte class="ml-ort behalten">
        <i class="fa-solid fa-laptop geraet"></i><b>{ORT[k.ort] || 'Mac'}</b
        ><span>{k.genutzt}</span>
      </div>
    </div>
    <div class="ml-gewinn">
      <b class="ml-zahl">{groesse(d.bytes)}</b><span
        >{d.wo.includes('Kopie')
          ? 'belegt diese zweite Kopie am Mac. Sie gehört einem anderen Programm und bleibt unverändert.'
          : 'Der Ablage-Lauf vergleicht die Prüfsummen. Sind sie gleich, kommt diese Quelle in den Papierkorb.'}</span
      >
    </div>
    {@render dateiliste(d.dateien, 'fa-link')}
    <div class="knoepfe">
      <button class="ml-knopf" onclick={zu}>Schließen</button>
    </div>
  {/if}
{/each}
