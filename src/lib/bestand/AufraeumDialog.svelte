<script lang="ts">
  // Aufräumen je Grundmodell (KI-49): Vorschlag vorgewählt, jede Fassung umstellbar, Folgenvorschau mit echten Pfaden
  // aus dem Worker, erst langes Drücken auf den roten Knopf entfernt. Nichts wird endgültig gelöscht. Ohne gültige
  // Folgenvorschau bleibt der Knopf gesperrt (Bedienlogik); Abbrechen verwirft die Umstellungen dieses Dialogs.
  import type { EntfernenVorschau, Gruppe, Karte } from './typen.ts';
  import { groesse, istWeg, ORT, STUFEN } from './sicht.ts';
  import { zustand } from './zustand.svelte.ts';
  import HalteKnopf from './HalteKnopf.svelte';

  let {
    gruppe: g,
    karten,
    zu,
  }: { gruppe: Gruppe; karten: Karte[]; zu: () => void } = $props();

  let vorschau = $state<EntfernenVorschau>([]);
  let laedt = $state(true);
  let arbeitet = $state(false);
  let vorschauFehler = $state('');
  // Wahl beim Öffnen: Abbrechen stellt sie wieder her
  const wahlVorher = $state.snapshot(zustand.wahl);

  const liste = $derived(
    g.ids
      .map((i) => karten.find((k) => k.id === i))
      .filter((k): k is Karte => !!k)
      .sort((a, b) => b.bytes - a.bytes),
  );
  const weg = $derived(liste.filter((k) => istWeg(g, k.id, zustand.wahl)));
  const plan = (id: string) => vorschau.find((v) => v.id === id);
  const gesperrt = $derived(weg.filter((k) => plan(k.id)?.grund));
  // Jede Fassung, die weg soll, braucht ihre Folgenvorschau
  const ohneVorschau = $derived(weg.filter((k) => !plan(k.id)));
  const schritte = $derived(
    weg.flatMap((k) =>
      (plan(k.id)?.schritte ?? []).map((s) => ({ karte: k, ...s })),
    ),
  );
  const nas = $derived(
    schritte.filter((s) => s.art === 'ablage').reduce((n, s) => n + s.bytes, 0),
  );
  const rest = $derived(
    schritte
      .filter((s) => s.art === 'mac' || s.art === 'bleibt')
      .reduce((n, s) => n + s.bytes, 0),
  );
  const ZEICHEN = {
    ablage: 'fa-trash-can',
    zuordnung: 'fa-ban',
    mac: 'fa-trash-can',
    bleibt: 'fa-hard-drive',
  };

  $effect(() => {
    const ids = g.ids;
    laedt = true;
    zustand
      .entfernenVorschau(ids)
      .then((v) => {
        vorschau = v;
        vorschauFehler = '';
      })
      .catch((e) => {
        vorschau = [];
        vorschauFehler = String((e as Error).message ?? e);
      })
      .finally(() => (laedt = false));
  });

  function waehlen(k: Karte, w: boolean) {
    zustand.wahl[k.id] = w;
  }

  function ortText(k: Karte) {
    if (k.ablage === 'leer') return 'leer';
    if (k.ablage === 'ok') return 'im Hauptlager';
    if (k.lms) return 'in LM Studio';
    return `${ORT[k.ort] || 'Quelle'}, nicht abgelegt`;
  }

  async function entfernen() {
    arbeitet = true;
    await zustand.entfernen(
      g,
      weg.map((k) => k.id),
    );
    arbeitet = false;
    zu();
  }

  function abbrechen() {
    zustand.wahl = wahlVorher;
    zu();
  }
</script>

<h2 class="ml-aufraeumen-kopf">
  <i class="fa-solid fa-code-branch"></i>{g.name}
  <span class="ml-chip ml-zahl"
    >{g.ids.length} Fassungen · {groesse(g.bytes)}</span
  >
</h2>
{#if g.originalFehlt}
  <div class="ml-zeile">
    <span class="symbol" style="--fa:var(--akzent)"
      ><i class="fa-solid fa-circle-exclamation"></i></span
    >
    <span
      >Das Original <b>{g.original}</b> fehlt. Liegt es im Hauptlager, lassen sich
      MLX- und GGUF-Fassungen selbst erzeugen.</span
    ><span></span>
  </div>
{/if}

<div class="ml-fassungen">
  {#each liste as k (k.id)}
    {@const w = istWeg(g, k.id, zustand.wahl)}
    {@const p = plan(k.id)}
    {@const umgestellt =
      k.id in zustand.wahl && zustand.wahl[k.id] !== g.vorschlag[k.id]?.weg}
    <div class="ml-fassung" class:weg={w}>
      <span class="ml-herkunft gross {k.stufe}" aria-hidden="true"
        ><i class="fa-solid {(STUFEN[k.stufe] ?? STUFEN.dritte).zeichen}"
        ></i></span
      >
      <span
        ><div class="titel">
          {k.anbieter || 'ohne Anbieter'}
          <span class="marken"
            >{#each k.marken as m (m)}<span class="ml-marke-chip">{m}</span
              >{/each}</span
          >
        </div>
        <div class="klein">
          {#if p?.grund}{p.grund}{:else}{umgestellt
              ? 'von dir umgestellt'
              : g.vorschlag[k.id]?.grund} · {ortText(k)}{/if}
        </div></span
      >
      <b class="ml-zahl">{k.ablage === 'leer' ? 'leer' : groesse(k.bytes)}</b>
      <div class="ml-segment" aria-label="Bleibt oder weg">
        <button class:aktiv={!w} onclick={() => waehlen(k, false)}
          ><i class="fa-solid fa-check"></i>Bleibt</button
        >
        <button
          class:aktiv={w}
          class:weg={w}
          disabled={!!p?.grund && !w}
          onclick={() => waehlen(k, true)}
          ><i class="fa-solid fa-trash-can"></i>Weg</button
        >
      </div>
    </div>
  {/each}
</div>

{#if weg.length}
  <div class="ml-gewinn">
    <b class="ml-zahl">{groesse(nas + rest)}</b><span
      >{#if nas + rest === 0}Nur leere Ordner, es wird kein Platz frei.{:else}weniger
        im Bestand{#if nas}: {groesse(nas)} frei auf dem NAS{/if}{#if rest}{nas
            ? ','
            : ':'}
          {groesse(rest)} müssen nicht mehr abgelegt werden{/if}.{/if}</span
    >
  </div>
  <div>
    <b>Was passiert</b> ({weg.length}
    {weg.length === 1 ? 'Fassung' : 'Fassungen'}, nichts wird endgültig
    gelöscht)
  </div>
  <div class="ml-folgen ml-folgen-weg">
    {#if laedt}
      <div>
        <i class="fa-solid fa-arrows-rotate"></i><span
          >Folgen werden geprüft</span
        ><span></span>
      </div>
    {:else if vorschauFehler || ohneVorschau.length}
      <div>
        <i class="fa-solid fa-circle-exclamation"></i><span
          ><b>Ohne Folgenvorschau wird nichts entfernt.</b>
          {vorschauFehler}</span
        ><span></span>
      </div>
    {/if}
    {#each gesperrt as k (k.id)}
      <div>
        <i class="fa-solid fa-shield-halved"></i><span
          ><b>{k.anbieter} {k.marken.join(' ')}</b> bleibt: {plan(k.id)
            ?.grund}</span
        ><span></span>
      </div>
    {/each}
    {#each schritte as s, i (i)}
      <div>
        <i class="fa-solid {ZEICHEN[s.art]}"></i><span
          ><b>{s.karte.anbieter} {s.karte.marken.join(' ')}</b>
          {s.text}<br /><code>{s.pfad}</code></span
        ><span class="ml-zahl">{s.bytes ? groesse(s.bytes) : ''}</span>
      </div>
    {/each}
  </div>
{:else}
  <div class="ml-gewinn">
    <b class="ml-zahl"><i class="fa-solid fa-check"></i></b><span
      >Alle Fassungen bleiben. Es ändert sich nichts.</span
    >
  </div>
{/if}

<div class="knoepfe">
  <button class="ml-knopf" onclick={abbrechen}>Abbrechen</button>
  <HalteKnopf
    zeichen="fa-trash-can"
    text={weg.length
      ? `Halten: ${weg.length} ${weg.length === 1 ? 'Fassung' : 'Fassungen'} entfernen`
      : 'Nichts zu entfernen'}
    gesperrt={!weg.length ||
      laedt ||
      arbeitet ||
      gesperrt.length > 0 ||
      ohneVorschau.length > 0 ||
      !!vorschauFehler}
    ausloesen={entfernen}
  />
</div>
