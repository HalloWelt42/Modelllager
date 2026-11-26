<script lang="ts">
  // Schublade rechts: Katalog (Neues finden, mit Herkunft und "schon da", KI-49) und Aufträge (KI-47: Auslagern,
  // Übertragen, Zurückholen und Doppel auflösen mit Schritt, Fortschritt und Zeiten; der Ablage-Lauf; zuletzt entfernte
  // Fassungen zum Zurücknehmen). Hier wird nichts heruntergeladen, darum heißt es nicht mehr "Downloads".
  import type { KatalogEintrag, Karte, Vorgang } from './typen.ts';
  import {
    anteil,
    esc,
    FACH,
    farbe,
    groesse,
    offen,
    STUFEN,
    zaehler,
  } from './sicht.ts';
  import { zustand } from './zustand.svelte.ts';

  let {
    art,
    wechseln,
    zu,
  }: {
    art: 'katalog' | 'auftraege';
    wechseln: (a: 'katalog' | 'auftraege') => void;
    zu: () => void;
  } = $props();

  let katalogSuche = $state('');
  let ohneDritte = $state(false);
  const z = $derived(zustand.daten ? zaehler(zustand.daten) : null);
  const eintraege = $derived(
    (zustand.katalog?.eintraege ?? []).filter(
      (m) =>
        (!katalogSuche ||
          m.repo.toLowerCase().includes(katalogSuche.toLowerCase())) &&
        (!ohneDritte || m.stufe !== 'dritte'),
    ),
  );
  const prozent = (x: number) => Math.round(x * 100);
  const zeit = (s: number) =>
    s
      ? new Date(s * 1000).toLocaleString('de-DE', {
          dateStyle: 'short',
          timeStyle: 'short',
        })
      : '';
  const schonDaText = (m: KatalogEintrag) => {
    const g = zustand.daten?.grundmodelle.find(
      (x) => x.schluessel === m.grundmodell,
    );
    return `<b>Grundmodell schon da</b><br>${esc(g?.name ?? m.repo)}: ${m.schonDa === 1 ? '1 Fassung' : `${m.schonDa} Fassungen`}${g ? `, ${groesse(g.bytes)}` : ''}`;
  };
  // Zeiten eines Auftrags: begonnen, seit, Rest (aus dem Fortschritt geschätzt)
  const uhr = (s: number) =>
    s
      ? new Date(s * 1000).toLocaleTimeString('de-DE', {
          hour: '2-digit',
          minute: '2-digit',
        })
      : '';
  const spanne = (s: number) =>
    s < 60
      ? 'unter 1 Min.'
      : s < 3600
        ? `${Math.round(s / 60)} Min.`
        : `${Math.floor(s / 3600)} Std. ${Math.round((s % 3600) / 60)} Min.`;
  let jetzt = $state(Date.now() / 1000);
  $effect(() => {
    const t = setInterval(() => (jetzt = Date.now() / 1000), 1000);
    return () => clearInterval(t);
  });
  const rest = (v: Vorgang) => {
    const a = anteil(v);
    const seit = jetzt - v.begonnen;
    return a > 0.02 ? spanne((seit / a) * (1 - a)) : 'wird geschätzt';
  };
  const ART: Record<string, { zeichen: string; ton: string }> = {
    auslagern: { zeichen: 'fa-arrow-up-from-bracket', ton: 'var(--led-lager)' },
    uebertragen: { zeichen: 'fa-server', ton: 'var(--led-ablage)' },
    zurueckholen: { zeichen: 'fa-laptop', ton: 'var(--led-mac)' },
    verweis: { zeichen: 'fa-link', ton: 'var(--led-lms)' },
    zusammenlegen: { zeichen: 'fa-equals', ton: 'var(--led-doppelt)' },
  };
  const ZUSTAND: Record<string, string> = {
    wartet: 'wartet',
    laeuft: 'läuft',
    fertig: 'fertig',
    fehler: 'Fehler',
    abgebrochen: 'abgebrochen',
  };
  const auftraege = $derived(zustand.vorgaenge.slice(0, 20));
  // dieselbe Zahl wie am Reiter Aufträge: auch der Ablage-Lauf zählt, solange er kopiert
  const offeneZahl = $derived(zustand.offeneAuftraege);
  const milliarden = (p: number) =>
    p > 1e6
      ? ` · ${(p / 1e9).toLocaleString('de-DE', { maximumFractionDigits: p < 1e10 ? 1 : 0 })} Mrd. Parameter`
      : '';
</script>

{#snippet zeile(k: Karte, zeichen: string, rechts: string, warn = false)}
  <div class="ml-zeile" style="--fa:{farbe(k.f)}">
    <span class="symbol"><i class="fa-solid {zeichen}"></i></span>
    <span
      ><div class="titel">{k.name}</div>
      <div class="klein">
        {FACH[k.f]?.name ?? k.f} · {groesse(k.bytes)}
      </div></span
    >
    <span
      ><span
        class="ml-chip ml-zahl"
        style:color={warn ? 'var(--warn-text)' : undefined}>{rechts}</span
      ></span
    >
  </div>
{/snippet}

<aside class="ml-neben offen" aria-label="Nebenbereich">
  <div class="ml-neben-kopf">
    <div class="ml-segment">
      <button
        class:aktiv={art === 'katalog'}
        onclick={() => wechseln('katalog')}
        ><i class="fa-solid fa-compass"></i>Katalog</button
      >
      <button
        class:aktiv={art === 'auftraege'}
        onclick={() => wechseln('auftraege')}
        ><i class="fa-solid fa-list-check"></i>Aufträge</button
      >
    </div>
    <div class="ml-luecke"></div>
    <button class="ml-rund" aria-label="Schließen" onclick={zu}
      ><i class="fa-solid fa-xmark"></i></button
    >
  </div>
  <div class="ml-neben-werkzeug">
    {#if art === 'katalog'}
      <label class="ml-suche" style="width:100%"
        ><i class="fa-solid fa-magnifying-glass"></i><input
          name="katalog-suche"
          type="search"
          placeholder="Im Katalog suchen"
          bind:value={katalogSuche}
        /></label
      >
      <div class="ml-segment ml-katalog-auswahl" aria-label="Auswahl">
        <button class:aktiv={!ohneDritte} onclick={() => (ohneDritte = false)}
          ><i class="fa-solid fa-border-all"></i>Alle</button
        >
        <button class:aktiv={ohneDritte} onclick={() => (ohneDritte = true)}
          ><i class="fa-solid fa-filter"></i>Ohne unbekannte Dritte</button
        >
      </div>
    {/if}
  </div>
  <div class="ml-neben-inhalt">
    {#if art === 'auftraege'}
      <div class="ml-auftragliste">
        <div class="ml-abschnitt-titel">
          <i class="fa-solid fa-list-check"></i>Aufträge<span
            class="ml-chip ml-zahl">{offeneZahl} offen</span
          >
        </div>
        {#each auftraege as v (v.id)}
          {@const a = ART[v.art] ?? ART.verweis}
          {@const fertig = v.zustand === 'fertig'}
          <div
            class="ml-auftrag ml-lagerauftrag {v.zustand}"
            style="--ton:{a.ton}"
          >
            <div class="kopfzeile">
              <i class="fa-solid {a.zeichen}" style="color:{a.ton}"></i><span
                class="titel">{v.titel}</span
              ><span class="ml-luecke"></span><span class="ml-chip ml-zahl"
                >{ZUSTAND[v.zustand]}{v.zustand === 'laeuft'
                  ? ` · ${Math.round(anteil(v) * 100)} %`
                  : ''}</span
              >
            </div>
            {#if v.schritte?.length}
              <div class="ml-schritte">
                {#each v.schritte as name, i (name)}
                  {@const erledigt = fertig || i < v.schritt}
                  <span
                    class="ml-schritt"
                    class:erledigt
                    class:jetzt={!erledigt &&
                      i === v.schritt &&
                      v.zustand === 'laeuft'}
                    ><i
                      class="fa-solid {erledigt
                        ? 'fa-check'
                        : i === v.schritt && v.zustand === 'laeuft'
                          ? 'fa-arrows-rotate'
                          : 'fa-circle'}"
                    ></i>{name}</span
                  >
                {/each}
              </div>
            {/if}
            <div class="rinne" style="--fa:{a.ton}">
              <span style="width:{(anteil(v) * 100).toFixed(1)}%"></span>
            </div>
            <div class="werte">
              <div>
                <b class="ml-zahl"
                  >{v.zustand === 'laeuft' && v.gesamt
                    ? groesse(v.erledigt)
                    : groesse(v.gesamt)}</b
                ><span
                  >{v.zustand === 'laeuft' && v.gesamt
                    ? `von ${groesse(v.gesamt)} im Schritt`
                    : 'Größe'}</span
                >
              </div>
              <div>
                <b class="ml-zahl"
                  >{v.zustand === 'wartet' ? '-' : uhr(v.begonnen)}</b
                ><span
                  >{v.zustand === 'laeuft'
                    ? `begonnen, seit ${spanne(jetzt - v.begonnen)}`
                    : v.zustand === 'wartet'
                      ? `eingereiht ${uhr(v.eingereiht)}`
                      : `begonnen, Dauer ${spanne(v.beendet - v.begonnen)}`}</span
                >
              </div>
              <div>
                <b class="ml-zahl"
                  >{v.zustand === 'laeuft'
                    ? rest(v)
                    : v.zustand === 'wartet'
                      ? '-'
                      : uhr(v.beendet)}</b
                ><span
                  >{v.zustand === 'laeuft'
                    ? 'Rest'
                    : v.zustand === 'wartet'
                      ? 'nach dem laufenden'
                      : ZUSTAND[v.zustand]}</span
                >
              </div>
            </div>
            {#if v.meldung && !offen(v)}<div
                class="ergebnis"
                class:warn={v.zustand === 'fehler'}
              >
                {v.meldung}
              </div>{/if}
            {#if offen(v)}
              <div class="knoepfe">
                <button
                  class="ml-knopf"
                  disabled={!v.abbrechbar}
                  data-titel={v.abbrechbar
                    ? '<b>Abbrechen</b><br>Bis hierher ist nichts verändert.'
                    : '<b>Läuft zu Ende</b><br>Dieser Schritt darf nicht halb stehen bleiben.'}
                  onclick={() => zustand.vorgangAbbrechen(v.id)}
                  ><i class="fa-solid fa-xmark"></i>Abbrechen</button
                >
              </div>
            {/if}
          </div>
        {:else}
          <div class="ml-zeile">
            <span class="symbol"><i class="fa-solid fa-list-check"></i></span>
            <span
              ><div class="titel">Keine Aufträge</div>
              <div class="klein">
                Auslagern, Übertragen und Zurückholen erscheinen hier, mit
                Schritt, Fortschritt und Zeiten
              </div></span
            ><span></span>
          </div>
        {/each}
      </div>
      {#each zustand.entfernt as e (e.eintrag)}
        <div class="ml-zeile" style="--fa:var(--led-doppelt)">
          <span class="symbol"><i class="fa-solid fa-trash-can"></i></span>
          <span
            ><div class="titel">{e.name}</div>
            <div class="klein">
              entfernt {zeit(e.zeit)} · {groesse(e.bytes)}{e.mac.length
                ? ' · Quelle im Papierkorb des Macs'
                : ''}
            </div></span
          >
          <span
            ><button
              class="ml-knopf"
              onclick={() => zustand.zuruecknehmen([e.eintrag])}
              ><i class="fa-solid fa-rotate-left"></i>Zurücknehmen</button
            ></span
          >
        </div>
      {/each}
      {#if z}
        <div class="ml-auftrag" style="--ton:var(--led-ablage)">
          <div class="kopfzeile">
            <i class="fa-solid fa-box-archive" style="color:var(--led-ablage)"
            ></i>Ablegen ins Hauptlager<span class="ml-luecke"></span><span
              class="ml-chip ml-zahl">{prozent(z.ablage.anteil)} %</span
            >
          </div>
          <div class="rinne" style="--fa:var(--led-ablage)">
            <span style="width:{(z.ablage.anteil * 100).toFixed(1)}%"></span>
          </div>
          <div class="werte">
            <div>
              <b class="ml-zahl"
                >{z.ablage.fertig}<small
                  style="font-size:.6em;color:var(--text-3)"
                >
                  / {z.ablage.plan}</small
                ></b
              ><span>Modelle</span>
            </div>
            <div>
              <b class="ml-zahl">{groesse(z.ablage.fertigBytes)}</b><span
                >von {groesse(z.ablage.planBytes)}</span
              >
            </div>
            <div>
              <b
                class="ml-zahl"
                style:color={z.ablage.fehler.length
                  ? 'var(--warn-text)'
                  : 'inherit'}>{z.ablage.fehler.length}</b
              ><span>Fehler</span>
            </div>
          </div>
        </div>
        {#if z.ablage.laufend}{@render zeile(
            z.ablage.laufend,
            'fa-arrows-rotate',
            `${prozent(z.ablage.laufend.fortschritt ?? 0)} %`,
          )}{/if}
        {#each z.ablage.fehler as k (k.id)}{@render zeile(
            k,
            'fa-triangle-exclamation',
            'Fehler',
            true,
          )}{/each}
        {#each z.ablage.wartend.slice(0, 6) as k (k.id)}{@render zeile(
            k,
            'fa-hourglass-half',
            'wartet',
          )}{/each}
      {/if}
    {:else}
      <div class="ml-zeile">
        <span class="symbol" style="--fa:var(--akzent)"
          ><i class="fa-solid fa-bell"></i></span
        >
        <span
          ><div class="titel ml-zahl">
            {zustand.katalog?.neu_ungelesen ?? 0} neue Einträge
          </div>
          <div class="klein">
            {zustand.katalog?.zuletzt_geprueft
              ? `zuletzt geprüft ${zeit(zustand.katalog.zuletzt_geprueft)}`
              : 'noch nicht geprüft'}
          </div></span
        ><span></span>
      </div>
      {#each eintraege.slice(0, 20) as m (m.repo)}
        {@const st = STUFEN[m.stufe] ?? STUFEN.dritte}
        <div class="ml-zeile katalog" class:dritte={m.stufe === 'dritte'}>
          <span class="symbol"
            ><i
              class="fa-solid {m.stufe === 'dritte'
                ? 'fa-circle-question'
                : 'fa-cloud-arrow-down'}"
            ></i></span
          >
          <span
            ><div class="titel">{m.repo.split('/')[1] || m.repo}</div>
            <div class="klein">
              {m.repo.split('/')[0]}{milliarden(m.parameter)}
            </div></span
          >
          <span class="ml-chips">
            <span
              class="ml-chip herkunft {m.stufe}"
              data-titel="<b>{st.lang}</b>{m.eingestuft
                ? ''
                : '<br>Noch nicht eingestuft. In der Ansicht Herkunft einstufen.'}"
              ><i class="fa-solid {st.zeichen}"></i> {st.name}</span
            >
            {#if m.format}<span class="ml-chip">{m.format.toUpperCase()}</span
              >{/if}
            {#if m.schonDa}<span
                class="ml-chip warn"
                data-titel={schonDaText(m)}
                ><i class="fa-solid fa-code-branch"></i> schon da · {m.schonDa}</span
              >{/if}
            {#if m.selbstUmwandelbar}<span
                class="ml-chip hinweis"
                data-titel="<b>Selbst umwandelbar</b><br>Das Original liegt im Hauptlager. Diese Fassung lässt sich daraus selbst erzeugen."
                ><i class="fa-solid fa-hammer"></i> selbst umwandelbar</span
              >{/if}
            {#if m.originalFehlt}<span
                class="ml-chip da"
                data-titel="<b>Das fehlende Original</b><br>Damit lassen sich die {m.schonDa} vorhandenen Fassungen selbst erzeugen."
                ><i class="fa-solid fa-certificate"></i> Original fehlt noch</span
              >{/if}
          </span>
        </div>
      {/each}
    {/if}
  </div>
</aside>
