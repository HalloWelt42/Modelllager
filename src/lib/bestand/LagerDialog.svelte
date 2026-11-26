<script lang="ts">
  // KI-47: Auslagern ins Hauptlager, Übertragen und Zurückholen. Folgenvorschau mit echten Pfaden aus dem Worker,
  // Wahl je Modell, dann Bestätigung: Auslagern nur mit langem Drücken, endgültig zusätzlich mit Eintippen des Namens.
  // Der Auftrag prüft vor jeder Änderung noch einmal selbst.
  import { tick } from 'svelte';
  import type { Karte, LagerArt, LagerVorschau } from './typen.ts';
  import { dauer, groesse, heimkurz } from './sicht.ts';
  import { zustand } from './zustand.svelte.ts';
  import HalteKnopf from './HalteKnopf.svelte';

  let {
    karte: k,
    art,
    links: linksVorgabe = true,
    zu,
  }: {
    karte: Karte;
    art: LagerArt;
    links?: boolean;
    zu: () => void;
  } = $props();

  let vorschau = $state<LagerVorschau | null>(null);
  let fehler = $state('');
  let entfernen = $state<'papierkorb' | 'endgueltig'>('papierkorb');
  let links = $state(true);
  let name = $state('');
  let namensfeld = $state<HTMLInputElement>();

  // Wer "Endgültig löschen" wählt, sieht das neue Pflichtfeld sofort (auch am Telefon, wo es sonst unten läge)
  async function endgueltigWaehlen() {
    entfernen = 'endgueltig';
    await tick();
    namensfeld?.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
    namensfeld?.focus({ preventScroll: true });
  }

  $effect(() => {
    links = linksVorgabe;
    vorschau = null;
    fehler = '';
    zustand
      .lagerVorschau(k.id, art)
      .then((v) => (vorschau = v))
      .catch((e) => (fehler = String((e as Error).message ?? e)));
  });

  const orte = $derived(vorschau?.orte ?? []);
  const wer = $derived.by(() => {
    const w = [...new Set(orte.map((o) => o.wer).filter(Boolean))];
    return w.length ? w.join(' und ') : 'Programme am Mac';
  });
  // Verb passend zur Zahl: "LM Studio findet", "LM Studio und Maschinenraum finden"
  const verb = (wer: string, eins: string, viele: string) =>
    wer.includes(' und ') || wer === 'Programme am Mac' ? viele : eins;
  const hindernisse = $derived(
    fehler ? [fehler] : (vorschau?.hindernisse ?? []),
  );
  const endgueltig = $derived(entfernen === 'endgueltig');
  const bereit = $derived(
    !!vorschau &&
      !hindernisse.length &&
      zustand.lagerDa &&
      (!endgueltig || name.trim() === k.name),
  );
  const marken = $derived(k.marken.join(' '));
  const dateien = $derived(orte.reduce((s, o) => s + o.dateien, 0));
  const geteilt = $derived(orte.reduce((s, o) => s + o.geteilt, 0));

  function starten() {
    zustand.lagerStarten(
      k,
      art,
      art === 'auslagern' ? { entfernen, links } : {},
    );
    zu();
  }
</script>

{#snippet schritte(liste: [string, string, string][])}
  <ol class="ml-pruefschritte">
    {#each liste as [zeichen, text, klein], i (i)}
      <li>
        <span class="symbol"><i class="fa-solid {zeichen}"></i></span><span
          ><b>{text}</b>{#if klein}<span class="klein">{klein}</span>{/if}</span
        >
      </li>
    {/each}
  </ol>
{/snippet}

{#snippet sperren()}
  {#if !vorschau && !fehler}
    <div class="ml-zeile">
      <span class="symbol"><i class="fa-solid fa-arrows-rotate"></i></span><span
        >Folgenvorschau wird gelesen</span
      ><span></span>
    </div>
  {:else if hindernisse.length}
    <div class="ml-zeile warnung">
      <span class="symbol"><i class="fa-solid fa-circle-exclamation"></i></span>
      <span
        ><b>Geht so nicht</b>, darum ändert sich nichts:{#each hindernisse.slice(0, 4) as h (h)}<br
          />{h}{/each}</span
      ><span></span>
    </div>
  {/if}
{/snippet}

{#if art === 'auslagern'}
  <h2 class="ml-lager-kopf">
    <i class="fa-solid fa-arrow-up-from-bracket"></i>Auslagern: {k.name}
    <span class="ml-chip">{marken}</span>
  </h2>
  <div class="ml-orte">
    <div data-karte class="ml-ort">
      <i class="fa-solid fa-laptop geraet"></i><b>Mac</b>
      {#each orte as o (o.pfad)}
        <span><code>{heimkurz(o.pfad)}</code></span>
        <span class="ml-zahl"
          >{o.wer ? `${o.wer} · ` : ''}{groesse(o.bytes)}{o.gemeinsam
            ? `, davon ${groesse(o.gemeinsam)} im gemeinsamen Speicher des Caches`
            : ''}</span
        >
      {/each}
    </div>
    <div class="ml-gleich">
      <i class="fa-solid fa-equals"></i>
    </div>
    <div data-karte class="ml-ort behalten">
      <i class="fa-solid fa-server geraet"></i><b>Hauptlager</b>
      <span><code>{heimkurz(vorschau?.lager ?? '')}</code></span>
      <span>bleibt, abgelegt und geprüft</span>
    </div>
  </div>
  {@render sperren()}
  <div class="ml-wahlzeile">
    <span class="titel">Kopie am Mac</span>
    <div class="ml-segment" aria-label="Kopie am Mac">
      <button
        class:aktiv={!endgueltig}
        onclick={() => (entfernen = 'papierkorb')}
        ><i class="fa-solid fa-trash-can"></i>Papierkorb</button
      >
      <button
        class:aktiv={endgueltig}
        class:weg={endgueltig}
        onclick={endgueltigWaehlen}
        ><i class="fa-solid fa-fire"></i>Endgültig löschen</button
      >
    </div>
  </div>
  <div class="ml-wahlzeile">
    <span class="titel">{wer}</span>
    <div class="ml-segment" aria-label="Programme am Mac">
      <button class:aktiv={links} onclick={() => (links = true)}
        ><i class="fa-solid fa-link"></i>Links aufs Hauptlager</button
      >
      <button class:aktiv={!links} onclick={() => (links = false)}
        ><i class="fa-solid fa-ban"></i>Herausnehmen</button
      >
    </div>
  </div>
  <div class="ml-gewinn">
    <b class="ml-zahl">{groesse(vorschau?.bytes ?? k.macBytes)}</b><span
      >frei am Mac{endgueltig ? ' sofort' : ' nach dem Leeren des Papierkorbs'}.
      {links
        ? `${wer} ${verb(wer, 'findet', 'finden')} es weiter und ${verb(wer, 'lädt', 'laden')} vom NAS, erstes Laden etwa ${dauer(vorschau?.bytes ?? k.bytes)}`
        : `${wer} ${verb(wer, 'sieht', 'sehen')} es erst nach dem Zurückholen wieder.`}{geteilt
        ? ` ${groesse(geteilt)} teilt es mit anderen Modellen, das bleibt am Mac.`
        : ''}</span
    >
  </div>
  <div>
    <b>Was der Auftrag tut</b> (der Reihe nach; weicht eine Prüfsumme ab, bleibt alles,
    wie es ist)
  </div>
  {@render schritte([
    [
      'fa-fingerprint',
      'Prüfsumme jeder Datei am Mac',
      `${dateien} Dateien, ${groesse(vorschau?.bytes ?? 0)}`,
    ],
    [
      'fa-server',
      'Prüfsumme jeder Datei im Hauptlager',
      'auf dem NAS neu gebildet, gleichzeitig',
    ],
    [
      'fa-route',
      'Rückweg ins Hauptlager schreiben und gegenlesen',
      'hält fest, wie jeder Ort genau wiederhergestellt wird',
    ],
    endgueltig
      ? ['fa-fire', 'Kopie am Mac endgültig löschen', 'nicht zurücklegbar']
      : [
          'fa-trash-can',
          'Kopie am Mac in den Papierkorb',
          'im Finder zurücklegbar',
        ],
    links
      ? [
          'fa-link',
          'Links aufs Hauptlager am alten Ort',
          `${wer} ${verb(wer, 'findet', 'finden')} es weiter`,
        ]
      : [
          'fa-ban',
          `${wer} ${verb(wer, 'sieht', 'sehen')} es nicht mehr`,
          'bis zum Zurückholen',
        ],
  ])}
  {#if endgueltig}
    <label class="ml-bestaetigen"
      ><span
        >Endgültig heißt: am Mac nicht zurücklegbar. Zum Bestätigen <b
          >{k.name}</b
        > eintippen.</span
      ><input
        type="text"
        name="name-bestaetigen"
        autocomplete="off"
        spellcheck="false"
        bind:this={namensfeld}
        bind:value={name}
      /></label
    >
  {/if}
  <div class="knoepfe">
    <button class="ml-knopf" onclick={() => zustand.imFinderZeigen(k)}
      ><i class="fa-solid fa-folder-open"></i>Im Finder zeigen</button
    >
    <span class="ml-luecke"></span>
    <button class="ml-knopf" onclick={zu}>Abbrechen</button>
    <HalteKnopf
      text="Halten: Auslagern"
      zeichen="fa-hand-pointer"
      gesperrt={!bereit}
      ausloesen={starten}
    />
  </div>
{:else if art === 'uebertragen'}
  <h2 class="ml-lager-kopf uebertragen">
    <i class="fa-solid fa-server"></i>Ins Hauptlager übertragen: {k.name}
    <span class="ml-chip">{marken}</span>
  </h2>
  <div class="ml-orte">
    <div data-karte class="ml-ort behalten">
      <i class="fa-solid fa-laptop geraet"></i><b>Mac</b>
      <span><code>{heimkurz(vorschau?.pfad ?? '')}</code></span>
      <span class="ml-zahl"
        >{vorschau?.wer ? `${vorschau.wer} · ` : ''}{groesse(
          vorschau?.bytes ?? 0,
        )}</span
      >
    </div>
    <div class="ml-gleich pfeil"><i class="fa-solid fa-arrow-right"></i></div>
    <div data-karte class="ml-ort">
      <i class="fa-solid fa-server geraet"></i><b>Hauptlager</b>
      <span><code>{heimkurz(vorschau?.lager ?? '')}</code></span>
      <span class="ml-zahl">{groesse(vorschau?.frei ?? 0)} frei</span>
    </div>
  </div>
  {@render sperren()}
  <div class="ml-gewinn">
    <b class="ml-zahl">{dauer(vorschau?.bytes ?? 0)}</b><span
      >Am Mac ändert sich nichts. Danach liegt es 1:1 im Hauptlager, und die
      Mac-Leuchte lagert es aus, mit eigener Folgenvorschau und Bestätigung.</span
    >
  </div>
  <div><b>Was der Auftrag tut</b></div>
  {@render schritte([
    [
      'fa-copy',
      'Jede Datei ins Hauptlager kopieren',
      `${groesse(vorschau?.bytes ?? 0)}, die Prüfsumme am Mac entsteht beim Lesen`,
    ],
    [
      'fa-server',
      'Prüfsumme jeder Datei auf dem NAS',
      'muss mit der am Mac übereinstimmen, sonst kommt das Halbe in den Papierkorb des Hauptlagers',
    ],
    [
      'fa-id-card',
      'Steckbrief und Prüfsummen schreiben',
      'dieselbe Form wie beim Ablage-Lauf',
    ],
  ])}
  <div class="knoepfe">
    <button class="ml-knopf" onclick={() => zustand.imFinderZeigen(k)}
      ><i class="fa-solid fa-folder-open"></i>Im Finder zeigen</button
    >
    <span class="ml-luecke"></span>
    <button class="ml-knopf" onclick={zu}>Abbrechen</button>
    <button class="ml-knopf primaer" disabled={!bereit} onclick={starten}
      ><i class="fa-solid fa-server"></i>Übertragen</button
    >
  </div>
{:else}
  {@const frei = vorschau?.frei ?? 0}
  {@const danach = Math.max(frei - (vorschau?.bytes ?? 0), 0)}
  <h2 class="ml-lager-kopf holen">
    <i class="fa-solid fa-laptop"></i>Zurückholen: {k.name}
    <span class="ml-chip">{marken}</span>
  </h2>
  <div class="ml-orte">
    <div data-karte class="ml-ort behalten">
      <i class="fa-solid fa-server geraet"></i><b>Hauptlager</b>
      <span><code>{heimkurz(vorschau?.lager ?? '')}</code></span>
      <span>bleibt vollständig</span>
    </div>
    <div class="ml-gleich pfeil"><i class="fa-solid fa-arrow-right"></i></div>
    <div data-karte class="ml-ort">
      <i class="fa-solid fa-laptop geraet"></i><b>Mac</b>
      <span><code>{heimkurz(vorschau?.pfad ?? '')}</code></span>
      <span
        ><span class="ml-chip" class:da={vorschau?.alt}
          >{vorschau?.alt
            ? 'alter Ort, alter Aufbau'
            : 'neu, Ort je Fach'}</span
        >{vorschau?.wer ? ` ${vorschau.wer}` : ''}</span
      >
    </div>
  </div>
  {@render sperren()}
  <div class="ml-gewinn">
    <b class="ml-zahl">{dauer(vorschau?.bytes ?? 0)}</b><span
      >{groesse(vorschau?.bytes ?? 0)} kommen auf den Mac, danach frei {groesse(
        danach,
      )}. Das Hauptlager behält alles.</span
    >
  </div>
  <div><b>Was der Auftrag tut</b></div>
  {@render schritte([
    [
      'fa-gauge',
      'Platz am Mac prüfen',
      `Reserve ${groesse(vorschau?.reserve ?? 0)} (orte.toml)`,
    ],
    [
      'fa-copy',
      'Jede Datei vom Hauptlager kopieren',
      'Prüfsumme beim Schreiben, muss mit dem Hauptlager übereinstimmen',
    ],
    vorschau?.alt
      ? [
          'fa-route',
          'Aufbau wie vorher, aus dem Rückweg',
          'Ordner, Links des Caches und kleine Dateien genau wie vorher',
        ]
      : [
          'fa-sitemap',
          'Ordner neu anlegen',
          vorschau?.wer === 'LM Studio'
            ? 'im Ordner von LM Studio, je Anbieter und Modell'
            : vorschau?.art === 'hf'
              ? 'im Aufbau des Hugging-Face-Caches, mit dem Stand aus dem Steckbrief'
              : 'im Ordner des Fachs (orte.toml)',
        ],
    vorschau?.links
      ? [
          'fa-link',
          'Links am Mac werden echte Dateien',
          'Datei für Datei, erst nach ihrer Prüfung',
        ]
      : [
          'fa-plug',
          vorschau?.wer
            ? `${vorschau.wer} ${verb(vorschau.wer, 'findet', 'finden')} es ${vorschau.alt ? 'wieder' : 'dort'}`
            : 'Danach liegt es am Mac',
          vorschau?.alt
            ? 'am selben Ort wie vorher'
            : 'lädt dann schnell vom Mac',
        ],
  ])}
  <div class="knoepfe">
    <span class="ml-luecke"></span>
    <button class="ml-knopf" onclick={zu}>Abbrechen</button>
    <button class="ml-knopf primaer" disabled={!bereit} onclick={starten}
      ><i class="fa-solid fa-laptop"></i>Zurückholen</button
    >
  </div>
{/if}
