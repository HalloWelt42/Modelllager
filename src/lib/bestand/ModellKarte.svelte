<script lang="ts">
  // Karte je Modell: Herkunft, Anbieter, Name, Marken, Größenbalken, Leuchte des Hauptlagers, Zeichen Mac, LM Studio,
  // Doppel und Fassungen desselben Grundmodells (KI-49). Jedes Zeichen ist ein Knopf mit eigenem Hinweis; graue,
  // inaktive Zeichen erklären nur. Ein Klick auf die übrige Karte zeigt das Etikett und schaltet nichts.
  // KI-47: Die Mac-Leuchte schaltet "am Mac": an = Kopie am Mac (Auslagern), hohl = nur im Hauptlager (Zurückholen).
  import type { Gruppe, Karte, Vorgang } from './typen.ts';
  import {
    ablageKlickbar,
    anteil,
    balken,
    farbe,
    groesseTeile,
    istWeg,
    lmsZustand,
    macZustand,
    STUFEN,
    zeichenTexte,
    type KartenAktion,
  } from './sicht.ts';

  let {
    karte: k,
    aktion,
    gruppe,
    vorschlagZeigen = false,
    wahl = {},
    auftrag,
    lagerDa = true,
  }: {
    karte: Karte;
    aktion: (art: KartenAktion, k: Karte, g?: Gruppe) => void;
    gruppe?: Gruppe;
    vorschlagZeigen?: boolean;
    wahl?: Record<string, boolean>;
    auftrag?: Vorgang;
    lagerDa?: boolean;
  } = $props();

  const entbehrlich = $derived(
    vorschlagZeigen && !!gruppe && istWeg(gruppe, k.id, wahl),
  );
  const st = $derived(STUFEN[k.stufe] ?? STUFEN.dritte);
  // Grund am Papierkorb-Zeichen: der Vorschlag oder die eigene Wahl
  const grund = $derived(
    gruppe && k.id in wahl && wahl[k.id] !== gruppe.vorschlag[k.id]?.weg
      ? 'von dir umgestellt'
      : (gruppe?.vorschlag[k.id]?.grund ?? ''),
  );
  const texte = $derived(zeichenTexte(k, gruppe, grund, auftrag, lagerDa));
  const mz = $derived(macZustand(k, auftrag));
  const ablageKnopf = $derived(ablageKlickbar(k));

  // Format und bis zu drei Stufen; weitere Stufen eines Ordners (etwa viele GGUF-Dateien) im Hinweis
  const MARKEN_SICHTBAR = 4;
  const lz = $derived(lmsZustand(k));
  const schaltbar = $derived(k.lmsFaehig && k.ablage !== 'leer');
  const g = $derived(groesseTeile(k.bytes));

  const klick = (art: KartenAktion) => (ev: MouseEvent) => {
    ev.stopPropagation();
    aktion(art, k, gruppe);
  };
</script>

<div
  class="ml-karte"
  class:leer={k.ablage === 'leer'}
  class:nicht-lms={k.ablage !== 'leer' && !k.lmsFaehig}
  class:lms-an={lz === 'an'}
  class:vorgemerkt={lz === 'vorgemerkt'}
  class:entbehrlich
  class:nur-lager={mz === 'hohl'}
  data-karte
  data-id={k.id}
  style="--fa:{farbe(k.f)}"
  role="group"
  aria-label={k.voll}
>
  <div class="oben">
    <button
      class="ml-herkunft {k.stufe}"
      aria-label="{st.lang}: in der Herkunft einstufen"
      data-titel={texte.herkunft}
      onclick={klick('herkunft')}><i class="fa-solid {st.zeichen}"></i></button
    ><span class="anbieter">{k.anbieter || 'ohne Anbieter'}</span
    >{#if entbehrlich && gruppe}<button
        class="vorschlag"
        aria-label="Vorschlag: entbehrlich. Aufräumen öffnen"
        data-titel={texte.vorschlag}
        onclick={klick('aufraeumen')}
        ><i class="fa-solid fa-trash-can"></i></button
      >{/if}{#if ablageKnopf}<button
        class="ml-ablage-knopf"
        aria-label="Hauptlager: Ablage-Lauf zeigen"
        data-titel={texte.ablage}
        onclick={klick('ablage')}
        ><span class="ml-ablage {k.ablage}"></span></button
      >{:else}<span
        class="ml-ablage-knopf"
        role="img"
        aria-label="Hauptlager"
        data-titel={texte.ablage}
        ><span class="ml-ablage {k.ablage}"></span></span
      >{/if}
  </div>
  <div class="name">{k.name}</div>
  <div class="marken">
    {#each k.marken.slice(0, MARKEN_SICHTBAR) as m (m)}<span
        class="ml-marke-chip">{m}</span
      >{/each}
    {#if k.marken.length > MARKEN_SICHTBAR}<span
        class="ml-marke-chip mehr"
        data-titel="<b>Stufen in diesem Ordner</b><br>{k.marken
          .slice(1)
          .join(', ')}">+{k.marken.length - MARKEN_SICHTBAR}</span
      >{/if}
  </div>
  <svelte:element
    this={ablageKnopf ? 'button' : 'div'}
    class="groesse"
    role={ablageKnopf ? undefined : 'img'}
    aria-label={ablageKnopf ? 'Größe: Ablage-Lauf zeigen' : 'Größe'}
    data-titel={texte.groesse}
    onclick={ablageKnopf ? klick('ablage') : undefined}
  >
    <span class="rinne"
      ><span
        class={['ok', 'nein'].includes(k.ablage) ? '' : 'wartet'}
        style="width:{(balken(k.bytes) * 100).toFixed(1)}%"
      ></span></span
    >
    <b class="ml-zahl"
      >{#if k.ablage === 'leer'}leer{:else}{g[0]}<small>{g[1]}</small>{/if}</b
    >
  </svelte:element>
  <div class="ml-leds" data-fuss>
    {#if mz === 'aus'}
      <span
        class="ml-led mac"
        role="img"
        aria-label="Nicht auf dem Mac"
        data-titel={texte.mac}><i class="fa-solid fa-laptop"></i></span
      >
    {:else}
      <!-- Der Schalter für "am Mac" (KI-47): auslagern, zurückholen, oder den laufenden Auftrag zeigen -->
      <button
        class="ml-led mac schalter"
        class:an={mz !== 'hohl'}
        class:hohl={mz === 'hohl'}
        class:puls={mz === 'laeuft'}
        class:gesperrt={!lagerDa && mz !== 'laeuft'}
        aria-label={mz === 'laeuft'
          ? 'Auftrag ansehen'
          : mz === 'hohl'
            ? 'Zurückholen'
            : k.ablage === 'ok'
              ? 'Auslagern'
              : 'Ins Hauptlager übertragen'}
        data-titel={texte.mac}
        onclick={klick('lager')}><i class="fa-solid fa-laptop"></i></button
      >
    {/if}
    {#if schaltbar}
      <!-- Der einzige Schalter für LM Studio (KI-49) -->
      <button
        class="ml-led lms schalter"
        class:an={lz !== 'aus'}
        class:puls={lz === 'vorgemerkt'}
        role="switch"
        aria-checked={lz !== 'aus'}
        aria-label="In LM Studio"
        data-titel={texte.lms}
        onclick={klick('lms')}><i class="fa-solid fa-plug"></i></button
      >
    {:else}
      <span
        class="ml-led lms"
        class:aus-gestrichelt={!k.lmsFaehig}
        role="img"
        aria-label="LM Studio: nicht schaltbar"
        data-titel={texte.lms}><i class="fa-solid fa-plug"></i></span
      >
    {/if}
    {#if k.doppelt.length}
      <button
        class="ml-led doppelt an"
        aria-label="Doppel ansehen"
        data-titel={texte.doppel}
        onclick={klick('doppel')}><i class="fa-solid fa-clone"></i></button
      >
    {:else}
      <span
        class="ml-led doppelt"
        role="img"
        aria-label="Nicht doppelt"
        data-titel={texte.doppel}><i class="fa-solid fa-clone"></i></span
      >
    {/if}
    {#if gruppe}
      <button
        class="ml-led fassungen an"
        aria-label="{gruppe.ids.length} Fassungen: Aufräumen öffnen"
        data-titel={texte.fassungen}
        onclick={klick('aufraeumen')}
        ><i class="fa-solid fa-code-branch"></i><span class="n ml-zahl"
          >{gruppe.ids.length}</span
        ></button
      >
    {:else}
      <span
        class="ml-led fassungen"
        role="img"
        aria-label="Einzige Fassung"
        data-titel={texte.fassungen}
        ><i class="fa-solid fa-code-branch"></i></span
      >
    {/if}
    {#if auftrag}<span class="lauf ml-zahl"
        >{auftrag.zustand === 'wartet'
          ? 'wartet'
          : `${Math.round(anteil(auftrag) * 100)} %`}</span
      >{:else if k.ablage === 'laeuft'}<span class="lauf ml-zahl"
        >{Math.round((k.fortschritt ?? 0) * 100)} %</span
      >{/if}
  </div>
</div>
