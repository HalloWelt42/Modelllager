<script lang="ts">
  // Modelllager: Bestand der KI-Modelle als Übersicht. Grafik zuerst, Text nur beim Draufzeigen. Die Stecker-Leuchte
  // schaltet LM Studio, die Mac-Leuchte "am Mac" (Auslagern ins Hauptlager, Zurückholen, KI-47). Katalog und Aufträge
  // als Schublade.
  import { onMount, tick } from 'svelte';
  import { native } from './lib/api';
  import {
    applyAppearance,
    appearanceAction,
    readAppearance,
    writeAppearance,
    type Appearance,
  } from './lib/appearance';
  import Geraet from './lib/bestand/Geraet.svelte';
  import ModellKarte from './lib/bestand/ModellKarte.svelte';
  import DoppelDialog from './lib/bestand/DoppelDialog.svelte';
  import AufraeumDialog from './lib/bestand/AufraeumDialog.svelte';
  import LagerDialog from './lib/bestand/LagerDialog.svelte';
  import HerkunftDialog from './lib/bestand/HerkunftDialog.svelte';
  import Neben from './lib/bestand/Neben.svelte';
  import Darstellung from './lib/bestand/Darstellung.svelte';
  import Etikett from './lib/bestand/Etikett.svelte';
  import { etikett } from './lib/bestand/etikett.svelte.ts';
  import { zustand } from './lib/bestand/zustand.svelte.ts';
  import {
    anteil,
    auftragVon,
    FAECHER,
    FILTER,
    lagerArt,
    farbe,
    groesse,
    groesseTeile,
    gruppen,
    karteText,
    lmsZustand,
    mehrfachGruppen,
    summe,
    type KartenAktion,
    type Ansicht,
    type FilterId,
    type Sortierung,
  } from './lib/bestand/sicht.ts';
  import type { Gruppe, Karte, LagerArt } from './lib/bestand/typen.ts';

  const adresse = new URLSearchParams(location.search);
  let ansicht = $state<Ansicht>({
    filter: (adresse.get('filter') as FilterId) || 'alle',
    fach: adresse.get('fach') || '',
    sort: (adresse.get('sort') as Sortierung) || 'groesse',
    suche: '',
  });
  let neben = $state<'katalog' | 'auftraege' | ''>('');
  let doppelKarte = $state<Karte | null>(null);
  // KI-47: Dialog Auslagern, Übertragen oder Zurückholen
  let lager = $state<{ karte: Karte; art: LagerArt; links: boolean } | null>(
    null,
  );
  let aufraeumen = $state(''); // Schlüssel der Gruppe im Aufräumen (KI-49)
  let herkunftOffen = $state(false);
  let herkunftReiter = $state<'anbieter' | 'grundmodelle'>(
    adresse.get('reiter') === 'grundmodelle' ? 'grundmodelle' : 'anbieter',
  );
  let darstellung = $state<Appearance>(readAppearance());
  let darstellungOffen = $state<{ oben: number; rechts: number } | null>(null);
  let faecherFeld = $state<HTMLElement>();

  const karten = $derived(zustand.daten?.karten ?? []);
  const sichtbareGruppen = $derived(gruppen(karten, ansicht));
  const grundmodelle = $derived(zustand.daten?.grundmodelle ?? []);
  const gruppeVon = $derived(
    new Map(grundmodelle.map((g) => [g.schluessel, g])),
  );
  const mehrfach = $derived(
    zustand.daten && ansicht.filter === 'mehrfach'
      ? mehrfachGruppen(zustand.daten, ansicht)
      : [],
  );
  const mehrfachSumme = $derived({
    gruppen: mehrfach.length,
    fassungen: mehrfach.reduce((n, x) => n + x.gruppe.ids.length, 0),
    bytes: mehrfach.reduce((n, x) => n + x.gruppe.bytes, 0),
    spart: mehrfach.reduce((n, x) => n + x.gruppe.spart, 0),
    mitVorschlag: mehrfach.filter((x) => x.gruppe.spart > 0).length,
  });
  const aufraeumGruppe = $derived(gruppeVon.get(aufraeumen));
  const fassungenOeffnen = (g: Gruppe) => (aufraeumen = g.schluessel);
  let herkunftAnbieter = $state('');

  // Klick auf ein Zeichen der Karte (KI-49): jedes Zeichen hat genau eine Wirkung
  function kartenAktion(art: KartenAktion, k: Karte, g?: Gruppe) {
    etikett.verbergen();
    if (art === 'lms') schalten(k);
    else if (art === 'doppel') doppelKarte = k;
    else if (art === 'aufraeumen' && g) fassungenOeffnen(g);
    else if (art === 'ablage') neben = 'auftraege';
    else if (art === 'lager') lagerOeffnen(k, lagerArt(k));
    else if (art === 'herkunft') {
      herkunftAnbieter = k.anbieter;
      herkunftReiter = 'anbieter';
      herkunftOffen = true;
    }
  }
  const angeheftet = adresse.has('etikett');

  function darstellungSetzen(a: Appearance) {
    darstellung = a;
    applyAppearance(a);
    writeAppearance(a);
  }
  matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () =>
    applyAppearance(darstellung),
  );

  // Mac-Leuchte (KI-47): läuft ein Auftrag am Modell, zeigt sie ihn; sonst die Folgenvorschau
  function lagerOeffnen(k: Karte, art: LagerArt, links = true) {
    if (auftragVon(zustand.vorgaenge, k)) {
      neben = 'auftraege';
      return;
    }
    if (!zustand.lagerDa) {
      zustand.melden(
        'fa-server',
        'Das Hauptlager ist nicht eingehängt. Auslagern und Zurückholen gehen erst wieder mit dem NAS.',
        undefined,
        true,
      );
      return;
    }
    lager = { karte: k, art, links };
  }

  // Nur über die Stecker-Leuchte der Karte (KI-49), am Telefon wie am Mac. Eine eigene Kopie in LM Studio herausnehmen
  // heißt sie auslagern ohne Links (liegt sie nur dort, zuerst übertragen); Links nimmt der Stecker sofort heraus.
  function schalten(k: Karte) {
    if (!k.lmsFaehig || k.ablage === 'leer') return;
    const an = lmsZustand(k) === 'aus';
    if (!an && k.lms && k.lmsForm !== 'verweis') {
      lagerOeffnen(k, k.ablage === 'ok' ? 'auslagern' : 'uebertragen', false);
      return;
    }
    zustand.schalten(k, an);
  }

  function anzeigeKlick(art: string) {
    if (art === 'ablage') {
      neben = 'auftraege';
      return;
    }
    if (art === 'papierkorb') {
      zustand.papierkorbZeigen();
      return;
    }
    ansicht.filter = art as FilterId;
    ansicht.fach = '';
    faecherFeld?.scrollIntoView({ behavior: 'smooth' });
  }

  function fachWaehlen(id: string) {
    ansicht.fach = ansicht.fach === id ? '' : id;
  }

  function darstellungUmschalten(ev: MouseEvent) {
    ev.stopPropagation();
    if (darstellungOffen) {
      darstellungOffen = null;
      return;
    }
    const r = (ev.currentTarget as HTMLElement).getBoundingClientRect();
    darstellungOffen = {
      oben: r.bottom + 8,
      rechts: Math.max(8, innerWidth - r.right),
    };
  }

  // Etikett beim Draufzeigen (Maus), beim Tippen (Telefon)
  function zeigerUeber(ev: PointerEvent) {
    if (ev.pointerType !== 'mouse' || angeheftet) return;
    const t = ev.target as Element;
    const karte = t.closest<HTMLElement>('.ml-karte');
    const anzeige = t.closest<HTMLElement>('[data-titel]');
    const k = karte && karten.find((x) => x.id === karte.dataset.id);
    // Ein Hinweis in der Karte (etwa "entbehrlich") geht vor dem Text der ganzen Karte
    if (anzeige && karte?.contains(anzeige))
      etikett.zeigen(anzeige.dataset.titel ?? '', ev.clientX, ev.clientY);
    else if (k)
      etikett.zeigen(
        karteText(karten, k, grundmodelle),
        ev.clientX,
        ev.clientY,
      );
    else if (anzeige)
      etikett.zeigen(anzeige.dataset.titel ?? '', ev.clientX, ev.clientY);
    else if (!t.closest('[data-ring]')) etikett.verbergen();
  }
  function tippen(ev: MouseEvent) {
    darstellungOffen = null;
    // Ein Klick auf die Karte (außer auf ihre Knöpfe) zeigt das Etikett, er schaltet nichts. Ein graues Zeichen
    // erklärt sich selbst.
    const t = ev.target as Element;
    const karte = t.closest<HTMLElement>('.ml-karte');
    const k = karte && karten.find((x) => x.id === karte.dataset.id);
    const zeichen = t.closest<HTMLElement>('[data-titel]');
    if (k && zeichen && karte.contains(zeichen) && !t.closest('button')) {
      etikett.zeigen(zeichen.dataset.titel ?? '', ev.clientX, ev.clientY, true);
      return;
    }
    if (k && !t.closest('button'))
      etikett.zeigen(
        karteText(karten, k, grundmodelle),
        ev.clientX,
        ev.clientY,
        true,
      );
  }
  function taste(ev: KeyboardEvent) {
    if (ev.key !== 'Escape') return;
    doppelKarte = null;
    lager = null;
    aufraeumen = '';
    herkunftOffen = false;
    neben = '';
    darstellungOffen = null;
    etikett.verbergen();
  }

  // Natives Menü: Darstellung, Bereiche, neu erfassen
  async function menueVerbinden() {
    if (!native) return;
    const { listen } = await import('@tauri-apps/api/event');
    await listen<string>('desktop-action', (e) => {
      const a = e.payload;
      if (a.startsWith('font-') || a.startsWith('theme-'))
        darstellungSetzen(appearanceAction(darstellung, a));
      else if (a === 'bestand') neben = '';
      else if (a === 'katalog' || a === 'auftraege') neben = a;
      else if (a === 'erfassen') zustand.neuErfassen();
      else if (a === 'settings') darstellungOffen = { oben: 64, rechts: 16 };
    });
  }

  onMount(() => {
    if (native) document.documentElement.dataset.nativ = '';
    menueVerbinden();
    zustand.starten().then(async () => {
      // Zustände per Adresse, für die Ansichtsprüfung und Direktlinks
      const n = adresse.get('neben');
      if (n === 'katalog' || n === 'auftraege') neben = n;
      const id = adresse.get('id');
      if (adresse.get('zustand') === 'doppel' && id)
        doppelKarte = karten.find((k) => k.id === id) ?? null;
      const za = adresse.get('zustand');
      const lk = id ? karten.find((k) => k.id === id) : undefined;
      if (
        lk &&
        (za === 'auslagern' || za === 'uebertragen' || za === 'zurueckholen')
      )
        lager = { karte: lk, art: za, links: adresse.get('links') !== 'nein' };
      if (adresse.get('zustand') === 'aufraeumen')
        aufraeumen = adresse.get('gruppe') ?? '';
      if (adresse.get('zustand') === 'herkunft') herkunftOffen = true;
      if (adresse.has('darstellung'))
        darstellungOffen = { oben: 64, rechts: 16 };
      await tick();
      const e = adresse.get('etikett');
      const k = e && karten.find((x) => x.id === e);
      const feld =
        k &&
        document.querySelector<HTMLElement>(
          `.ml-karte[data-id="${CSS.escape(e)}"]`,
        );
      if (k && feld) {
        feld.scrollIntoView({ block: 'center' });
        const r = feld.getBoundingClientRect();
        etikett.zeigen(
          karteText(karten, k, grundmodelle),
          r.left + r.width * 0.6,
          r.top + r.height * 0.5,
          true,
        );
      }
      if (ansicht.fach)
        document.getElementById('fach-' + ansicht.fach)?.scrollIntoView();
    });
  });

  const laufend = $derived(zustand.offeneAuftraege);
  const laufAnteil = $derived(
    zustand.laufenderVorgang ? anteil(zustand.laufenderVorgang) : 0,
  );
  const zeitStand = $derived(
    zustand.daten
      ? new Date(zustand.daten.stand * 1000).toLocaleString('de-DE', {
          dateStyle: 'short',
          timeStyle: 'short',
        })
      : '',
  );
</script>

<svelte:window onkeydown={taste} />
<svelte:document
  onpointerover={zeigerUeber}
  onclick={tippen}
  oncontextmenu={(ev) => {
    // Kein Menü der Browser-Engine (Kopieren, Alles auswählen); in Eingabefeldern bleibt es
    if (!(ev.target as Element).closest('input, textarea')) ev.preventDefault();
  }}
/>

<div class="ml-app">
  <header class="ml-kopf" data-tauri-drag-region="deep">
    <div class="ml-marke"><img src="/zeichen.png" alt="" />Modelllager</div>
    <div class="ml-segment" role="tablist" aria-label="Bereich">
      <button class:aktiv={!neben} onclick={() => (neben = '')}
        ><i class="fa-solid fa-layer-group"></i>Bestand</button
      >
      <button
        class:aktiv={neben === 'katalog'}
        onclick={() => (neben = 'katalog')}
        ><i class="fa-solid fa-compass"></i>Katalog</button
      >
      <button
        class="ml-reiter-auftraege"
        class:aktiv={neben === 'auftraege'}
        onclick={() => (neben = 'auftraege')}
        ><i class="fa-solid fa-list-check"></i>Aufträge
        <span class="ml-anzahl">{laufend || ''}</span><span
          class="ml-tab-balken"
          class:an={!!zustand.laufenderVorgang}
          ><span style="width:{(laufAnteil * 100).toFixed(1)}%"></span></span
        ></button
      >
    </div>
    <div class="ml-luecke"></div>
    <label class="ml-suche"
      ><i class="fa-solid fa-magnifying-glass"></i><input
        name="suche"
        type="search"
        placeholder="Modell suchen"
        autocomplete="off"
        bind:value={ansicht.suche}
      /></label
    >
    <button
      class="ml-rund"
      class:dreht={zustand.erfassung}
      aria-label="Bestand neu erfassen"
      data-titel="<b>Neu erfassen</b><br>Stand {zeitStand}{zustand.erfassung
        ? '<br>Erfassung läuft'
        : ''}"
      onclick={() => zustand.neuErfassen()}
      ><i class="fa-solid fa-arrows-rotate"></i></button
    >
    <button
      class="ml-rund"
      aria-label="Darstellung: Thema und Schriftgröße"
      onclick={darstellungUmschalten}
      ><i class="fa-solid fa-circle-half-stroke"></i></button
    >
  </header>

  <div class="ml-rollfeld" onscroll={() => !angeheftet && etikett.verbergen()}>
    <main class="ml-haupt">
      {#if zustand.fehler || zustand.daten?.hinweise.length}
        <div class="ml-zeile" style="--fa:var(--led-ablage)">
          <span class="symbol"
            ><i class="fa-solid fa-triangle-exclamation"></i></span
          >
          <span
            >{[zustand.fehler, ...(zustand.daten?.hinweise ?? [])]
              .filter(Boolean)
              .join(' ')}</span
          ><span></span>
        </div>
      {/if}

      {#if zustand.daten}
        <Geraet bestand={zustand.daten} klick={anzeigeKlick} />

        <nav
          class="ml-faecher"
          aria-label="Fähigkeiten"
          bind:this={faecherFeld}
        >
          {#each FAECHER as f (f.id)}
            {@const liste = karten.filter((k) => k.f === f.id)}
            {@const b = summe(liste)}
            {@const max = Math.max(
              ...FAECHER.map((x) => summe(karten.filter((k) => k.f === x.id))),
              1,
            )}
            {@const g = groesseTeile(b)}
            <button
              class="ml-fachtaste"
              class:aktiv={ansicht.fach === f.id}
              class:leer={!liste.length}
              style="--fa:{farbe(f.id)}"
              aria-pressed={ansicht.fach === f.id}
              disabled={!liste.length}
              onclick={() => fachWaehlen(f.id)}
            >
              <span class="zeichen"><i class="fa-solid {f.zeichen}"></i></span>
              <span class="name">{f.name}</span>
              <span class="zahl ml-zahl"
                >{liste.length}<small>{g[0]} {g[1]}</small></span
              >
              <span class="rinne"
                ><span
                  style="width:{Math.max(3, Math.sqrt(b / max) * 100).toFixed(
                    1,
                  )}%"
                ></span></span
              >
            </button>
          {/each}
        </nav>

        <div class="ml-leiste">
          <div class="ml-segment" aria-label="Auswahl">
            {#each FILTER as f (f.id)}
              <button
                class:aktiv={ansicht.filter === f.id}
                onclick={() => (ansicht.filter = f.id)}
                ><i class="fa-solid {f.zeichen}"></i>{f.name}<span
                  class="ml-anzahl ml-zahl"
                  >{karten.filter(
                    (k) =>
                      (!ansicht.fach || k.f === ansicht.fach) && f.passt(k),
                  ).length}</span
                ></button
              >
            {/each}
          </div>
          <div class="ml-luecke"></div>
          <div class="ml-segment" aria-label="Reihenfolge">
            <button
              class:aktiv={ansicht.sort === 'groesse'}
              onclick={() => (ansicht.sort = 'groesse')}
              ><i class="fa-solid fa-arrow-down-wide-short"></i>Größe</button
            >
            <button
              class:aktiv={ansicht.sort === 'name'}
              onclick={() => (ansicht.sort = 'name')}
              ><i class="fa-solid fa-arrow-down-a-z"></i>Name</button
            >
          </div>
          <button
            class="ml-knopf"
            aria-label="Herkunft: Anbieter und Grundmodelle"
            onclick={() => (herkunftOffen = true)}
            ><i class="fa-solid fa-book-bookmark"></i>Herkunft</button
          >
        </div>

        <div class="ml-gruppen">
          {#if ansicht.filter === 'mehrfach'}
            {#if mehrfach.length}
              <div
                class="ml-auftrag ml-mehrfach-ueberblick"
                style="--ton:var(--akzent)"
              >
                <div class="kopfzeile">
                  <i class="fa-solid fa-code-branch" style="color:var(--akzent)"
                  ></i>Mehrfach vorhanden
                </div>
                <div class="werte">
                  <div>
                    <b class="ml-zahl">{mehrfachSumme.gruppen}</b><span
                      >Grundmodelle</span
                    >
                  </div>
                  <div>
                    <b class="ml-zahl"
                      >{mehrfachSumme.fassungen}<small
                        style="font-size:.6em;color:var(--text-3)"
                      >
                        · {groesse(mehrfachSumme.bytes)}</small
                      ></b
                    ><span>Fassungen</span>
                  </div>
                  <div>
                    <b class="ml-zahl" style="color:var(--led-gut)"
                      >{groesse(mehrfachSumme.spart)}</b
                    ><span
                      >weniger nach Vorschlag ({mehrfachSumme.mitVorschlag} Gruppen)</span
                    >
                  </div>
                </div>
              </div>
            {/if}
            {#each mehrfach as { gruppe: g, karten: liste } (g.schluessel)}
              <section class="ml-fach ml-grundmodell">
                <div class="ml-fachkopf">
                  <span class="ml-schild" style="--fa:{farbe(g.f)}"
                    ><i
                      class="fa-solid {FAECHER.find((f) => f.id === g.f)
                        ?.zeichen}"
                    ></i>{g.name}</span
                  >
                  {#if g.hersteller}<span
                      class="ml-chip"
                      data-titel="<b>Hersteller</b><br>{g.original ||
                        g.hersteller}"
                      ><span class="ml-herkunft klein hersteller"
                        ><i class="fa-solid fa-certificate"></i></span
                      >{g.hersteller}</span
                    >{/if}
                  {#if g.originalFehlt}<span
                      class="ml-chip hinweis"
                      data-titel="<b>Original fehlt</b><br>{g.original}<br>Liegt es im Hauptlager, lassen sich Umwandlungen selbst erzeugen."
                      ><i class="fa-solid fa-circle-exclamation"></i> Original fehlt</span
                    >{/if}
                  <span class="summe ml-zahl"
                    >{g.ids.length} Fassungen · {groesse(g.bytes)}</span
                  ><span class="linie"></span>
                  {#if g.spart || Object.values(g.vorschlag).some((v) => v.weg)}
                    <span class="ml-chip gewinn ml-zahl"
                      ><i class="fa-solid fa-broom"></i>
                      {groesse(g.spart)} weniger</span
                    >
                  {:else}
                    <span class="ml-chip"
                      ><i class="fa-solid fa-check"></i> passt so</span
                    >
                  {/if}
                  <button class="ml-knopf" onclick={() => fassungenOeffnen(g)}
                    ><i class="fa-solid fa-list-check"></i>Aufräumen</button
                  >
                </div>
                <div class="ml-raster">
                  {#each liste as k (k.id)}<ModellKarte
                      karte={k}
                      aktion={kartenAktion}
                      gruppe={g}
                      vorschlagZeigen
                      wahl={zustand.wahl}
                      auftrag={auftragVon(zustand.vorgaenge, k)}
                      lagerDa={zustand.lagerDa}
                    />{/each}
                </div>
              </section>
            {:else}
              <div class="ml-zeile">
                <span class="symbol"><i class="fa-solid fa-check"></i></span
                ><span class="titel">Nichts mehrfach vorhanden</span><span
                ></span>
              </div>
            {/each}
          {:else}
            {#each sichtbareGruppen as g (g.fach.id)}
              <section class="ml-fach" id="fach-{g.fach.id}">
                <div class="ml-fachkopf">
                  <span class="ml-schild" style="--fa:{farbe(g.fach.id)}"
                    ><i class="fa-solid {g.fach.zeichen}"></i>{g.fach
                      .name}</span
                  >
                  <span class="summe ml-zahl"
                    >{g.karten.length} · {groesse(summe(g.karten))}</span
                  ><span class="linie"></span>
                </div>
                <div class="ml-raster">
                  {#each g.karten as k (k.id)}<ModellKarte
                      karte={k}
                      aktion={kartenAktion}
                      gruppe={gruppeVon.get(k.grundmodell)}
                      auftrag={auftragVon(zustand.vorgaenge, k)}
                      lagerDa={zustand.lagerDa}
                    />{/each}
                </div>
              </section>
            {:else}
              <div class="ml-zeile">
                <span class="symbol"
                  ><i class="fa-solid fa-magnifying-glass"></i></span
                ><span class="titel">Nichts gefunden</span><span></span>
              </div>
            {/each}
          {/if}
        </div>
      {:else}
        <div class="ml-zeile">
          <span class="symbol"><i class="fa-solid fa-arrows-rotate"></i></span>
          <span class="titel">Bestand wird erfasst</span><span></span>
        </div>
      {/if}
    </main>
  </div>
</div>

{#if neben}
  <Neben art={neben} wechseln={(a) => (neben = a)} zu={() => (neben = '')} />
{/if}

{#if doppelKarte}
  <div
    class="ml-schleier offen"
    role="presentation"
    onclick={(ev) => ev.target === ev.currentTarget && (doppelKarte = null)}
  >
    <div class="ml-dialog" role="dialog" aria-modal="true">
      <DoppelDialog karte={doppelKarte} zu={() => (doppelKarte = null)} />
    </div>
  </div>
{/if}

{#if lager}
  <div
    class="ml-schleier offen"
    role="presentation"
    onclick={(ev) => ev.target === ev.currentTarget && (lager = null)}
  >
    <div class="ml-dialog" role="dialog" aria-modal="true">
      <LagerDialog
        karte={lager.karte}
        art={lager.art}
        links={lager.links}
        zu={() => (lager = null)}
      />
    </div>
  </div>
{/if}

{#if aufraeumGruppe}
  <div
    class="ml-schleier offen"
    role="presentation"
    onclick={(ev) => ev.target === ev.currentTarget && (aufraeumen = '')}
  >
    <div class="ml-dialog" role="dialog" aria-modal="true">
      <AufraeumDialog
        gruppe={aufraeumGruppe}
        {karten}
        zu={() => (aufraeumen = '')}
      />
    </div>
  </div>
{/if}

{#if herkunftOffen && zustand.daten}
  <div
    class="ml-schleier offen"
    role="presentation"
    onclick={(ev) => ev.target === ev.currentTarget && (herkunftOffen = false)}
  >
    <div class="ml-dialog" role="dialog" aria-modal="true">
      <HerkunftDialog
        bestand={zustand.daten}
        bind:reiter={herkunftReiter}
        markiert={herkunftAnbieter}
        zu={() => {
          herkunftOffen = false;
          herkunftAnbieter = '';
        }}
      />
    </div>
  </div>
{/if}

{#if darstellungOffen}
  <Darstellung
    wert={darstellung}
    aendern={darstellungSetzen}
    oben={darstellungOffen.oben}
    rechts={darstellungOffen.rechts}
  />
{/if}

<Etikett />

<div
  class="ml-meldung"
  class:sichtbar={!!zustand.meldung}
  class:fehler={zustand.meldung?.fehler}
  role="status"
>
  {#if zustand.meldung}
    <i class="fa-solid {zustand.meldung.zeichen}"></i><span
      >{zustand.meldung.text}</span
    >
    {#if zustand.meldung.rueckgaengig}
      <button
        class="ml-knopf"
        onclick={() => {
          zustand.meldung?.rueckgaengig?.();
          zustand.meldung = null;
        }}>Rückgängig</button
      >
    {:else if zustand.meldung.fehler}
      <button
        class="ml-rund"
        aria-label="Meldung schließen"
        onclick={() => (zustand.meldung = null)}
        ><i class="fa-solid fa-xmark"></i></button
      >
    {/if}
  {/if}
</div>
