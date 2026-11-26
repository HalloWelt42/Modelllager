<script lang="ts">
  // Gerät "Belegung": Ringe je Datenträger mit Teilen je Fähigkeit, daneben sechs Anzeigen im Glas (KI-47: dazu
  // Ausgelagert und Papierkorb). Jede Anzeige sagt im Hinweis, was ihr Klick tut.
  import type { Bestand } from './typen.ts';
  import {
    bogenPfad,
    esc,
    groesse,
    groesseTeile,
    ringbild,
    summe,
    zaehler,
  } from './sicht.ts';
  import { etikett } from './etikett.svelte.ts';

  let { bestand, klick }: { bestand: Bestand; klick: (art: string) => void } =
    $props();

  const bild = $derived(ringbild(bestand));
  const z = $derived(zaehler(bestand));
  const gesamt = $derived(groesseTeile(summe(bestand.karten)));
  const texte = $derived(
    Object.fromEntries([
      ...bild.ringe.map((r) => [r.id + '-frei', r.text]),
      ...bild.boegen.map((b) => [b.id, b.text]),
    ]),
  );
  const skala = Array.from({ length: 40 }, (_, i) => {
    const a = (i / 40) * Math.PI * 2;
    const r1 = i % 4 === 0 ? 149 : 146;
    return {
      x1: 150 + 143 * Math.sin(a),
      y1: 150 - 143 * Math.cos(a),
      x2: 150 + r1 * Math.sin(a),
      y2: 150 - r1 * Math.cos(a),
    };
  });

  function zeiger(ev: PointerEvent) {
    const t = (ev.target as Element).closest<SVGElement>('[data-ring]');
    if (t)
      etikett.zeigen(
        texte[t.dataset.ring!] ?? '',
        ev.clientX,
        ev.clientY,
        true,
      );
    else etikett.verbergen();
  }
  const prozent = (x: number) => Math.round(x * 100);
  const anzahl = (n: number, eins: string, viele: string) =>
    `${n} ${n === 1 ? eins : viele}`;
  const teile = (b: number) => groesseTeile(b);
  const tasten = (art: string) => (ev: KeyboardEvent) => {
    if (ev.key === 'Enter' || ev.key === ' ') {
      ev.preventDefault();
      klick(art);
    }
  };
</script>

<section class="ml-geraet" aria-label="Belegung">
  <span class="ml-schraube lo"></span><span class="ml-schraube ro"></span><span
    class="ml-schraube lu"
  ></span><span class="ml-schraube ru"></span>
  <div class="ml-glas ml-ringfeld">
    <div class="ml-ringbox">
      <svg
        class="ml-ring"
        viewBox="0 0 300 300"
        role="img"
        aria-label="Belegung von NAS und Mac"
        onpointermove={zeiger}
        onpointerleave={() => etikett.verbergen()}
      >
        <g class="skala">
          {#each skala as s, i (i)}<line
              x1={s.x1}
              y1={s.y1}
              x2={s.x2}
              y2={s.y2}
            />{/each}
        </g>
        {#each bild.ringe as r (r.id)}
          <circle
            class="bahn"
            data-ring="{r.id}-frei"
            cx="150"
            cy="150"
            r={r.r}
            stroke-width="15"
          />
        {/each}
        {#each bild.boegen as b (b.id)}
          <path
            class="teil {b.art}"
            data-ring={b.id}
            d={bogenPfad(b.r, b.a0, b.a1)}
            stroke={b.farbe || undefined}
            stroke-width="15"
          />
        {/each}
      </svg>
      <div class="ml-ring-mitte">
        <b class="ml-zahl"
          >{gesamt[0]}<span style="font-size:.5em;margin-left:.15em"
            >{gesamt[1]}</span
          ></b
        >
        <span>{bestand.karten.length} Modelle</span>
      </div>
    </div>
    <div class="ml-ringlegende ml-zahl">
      {#each bild.legende as l (l.name)}
        <i style="--dicke:{l.dicke}px"></i><span>{l.name}</span>
        <span
          >{#if l.erreichbar}<b>{groesse(l.belegt)}</b> von {groesse(
              l.gesamt,
            )}{:else}nicht erreichbar{/if}</span
        >
      {/each}
    </div>
  </div>

  <div class="ml-zaehlerfeld">
    <div
      class="ml-glas ml-anzeige klick"
      data-karte
      style="--ton:var(--led-mac)"
      data-klick="mac"
      role="button"
      tabindex="0"
      onclick={() => klick('mac')}
      onkeydown={tasten('mac')}
      data-titel="<b>Auf dem Mac</b><br>{groesse(
        z.mac.bytes,
      )} echte Kopien von Modellen auf der internen SSD.<br>Die Platte ist zu {prozent(
        z.mac.voll,
      )} % belegt, frei sind {groesse(
        z.mac.frei,
      )}.<br><i>Klick: nur diese Modelle zeigen</i>"
    >
      <div class="kopfzeile">
        <span class="led"></span><i class="fa-solid fa-laptop"></i>Auf dem Mac
      </div>
      <div class="wert ml-zahl">
        {teile(z.mac.bytes)[0]}<small>{teile(z.mac.bytes)[1]}</small>
      </div>
      <div class="ml-pegel">
        <span style="width:{(z.mac.voll * 100).toFixed(1)}%"></span>
      </div>
      <div class="unter">
        {anzahl(z.mac.anzahl, 'Modell', 'Modelle')} · Platte {prozent(
          z.mac.voll,
        )} % voll
      </div>
    </div>
    <div
      class="ml-glas ml-anzeige klick"
      data-karte
      style="--ton:var(--led-lager)"
      data-klick="ausgelagert"
      role="button"
      tabindex="0"
      onclick={() => klick('ausgelagert')}
      onkeydown={tasten('ausgelagert')}
      data-titel="<b>Ausgelagert</b><br>So viel Platz am Mac haben ausgelagerte Modelle frei gemacht. Sie liegen 1:1 im Hauptlager; die Mac-Leuchte einer Karte holt sie zurück.<br><i>Klick: nur diese Modelle zeigen</i>"
    >
      <div class="kopfzeile">
        <span class="led"></span><i class="fa-solid fa-arrow-up-from-bracket"
        ></i>Ausgelagert
      </div>
      <div class="wert ml-zahl">
        {teile(z.ausgelagert.bytes)[0]}<small
          >{teile(z.ausgelagert.bytes)[1]}</small
        >
      </div>
      <div class="unter">
        {anzahl(z.ausgelagert.anzahl, 'Modell', 'Modelle')} · nur im Hauptlager
      </div>
    </div>
    <div
      class="ml-glas ml-anzeige klick"
      data-karte
      style="--ton:var(--led-lms)"
      data-klick="lms"
      role="button"
      tabindex="0"
      onclick={() => klick('lms')}
      onkeydown={tasten('lms')}
      data-titel="<b>In LM Studio</b><br>Diese Modelle sieht LM Studio. Die Stecker-Leuchte einer Karte schaltet ein Modell frei oder nimmt es heraus.<br><i>Klick: nur diese Modelle zeigen</i>"
    >
      <div class="kopfzeile">
        <span class="led"></span><i class="fa-solid fa-plug"></i>In LM Studio
      </div>
      <div class="wert ml-zahl">{z.lms.anzahl}<small>Modelle</small></div>
      <div class="unter">{groesse(z.lms.bytes)}</div>
    </div>
    <div
      class="ml-glas ml-anzeige"
      class:klick={z.papierkorb.anzahl > 0}
      data-karte
      style="--ton:var(--led-korb)"
      role="button"
      tabindex={z.papierkorb.anzahl ? 0 : -1}
      aria-disabled={!z.papierkorb.anzahl}
      onclick={() => z.papierkorb.anzahl && klick('papierkorb')}
      onkeydown={z.papierkorb.anzahl ? tasten('papierkorb') : undefined}
      data-titel="<b>Papierkorb des Macs</b><br>Ausgelagerte Kopien, die noch im Papierkorb liegen. Der Platz wird frei, wenn du ihn im Finder leerst; bis dahin lassen sie sich dort zurücklegen.{z
        .papierkorb.anzahl
        ? '<br><i>Klick: Papierkorb im Finder zeigen</i>'
        : ''}"
    >
      <div class="kopfzeile">
        <span class="led"></span><i class="fa-solid fa-trash-can"></i>Papierkorb
      </div>
      <div class="wert ml-zahl">
        {teile(z.papierkorb.bytes)[0]}<small
          >{teile(z.papierkorb.bytes)[1]}</small
        >
      </div>
      <div class="unter">
        {z.papierkorb.anzahl
          ? `${anzahl(z.papierkorb.anzahl, 'Kopie', 'Kopien')} · frei nach dem Leeren`
          : 'nichts von ausgelagerten Modellen'}
      </div>
    </div>
    <div
      class="ml-glas ml-anzeige klick"
      data-karte
      style="--ton:var(--led-doppelt)"
      data-klick="doppelt"
      role="button"
      tabindex="0"
      onclick={() => klick('doppelt')}
      onkeydown={tasten('doppelt')}
      data-titel="<b>Doppelt</b><br>So viel Platz belegen gleiche Dateien zweimal auf derselben Seite (am Mac oder im Hauptlager), je Datei gezählt.<br><i>Klick: nur diese Modelle zeigen</i>"
    >
      <div class="kopfzeile">
        <span class="led"></span><i class="fa-solid fa-clone"></i>Doppelt
      </div>
      <div class="wert ml-zahl">
        {teile(z.doppelt.frei)[0]}<small>{teile(z.doppelt.frei)[1]}</small>
      </div>
      <div class="unter">
        {anzahl(z.doppelt.anzahl, 'Modell', 'Modelle')} · wieder frei
      </div>
    </div>
    <div
      class="ml-glas ml-anzeige klick"
      data-karte
      style="--ton:var(--led-ablage)"
      data-klick="ablage"
      role="button"
      tabindex="0"
      onclick={() => klick('ablage')}
      onkeydown={tasten('ablage')}
      data-titel="<b>Hauptlager auf dem NAS</b><br>{groesse(
        z.ablage.fertigBytes,
      )} von {groesse(z.ablage.planBytes)} abgelegt und geprüft.{z.ablage
        .laufend
        ? `<br>Läuft gerade: ${esc(z.ablage.laufend.name)} (${prozent(z.ablage.laufend.fortschritt ?? 0)} %)`
        : ''}<br><i>Klick: Ablage-Lauf in den Aufträgen zeigen</i>"
    >
      <div class="kopfzeile">
        <span class="led"></span><i class="fa-solid fa-box-archive"
        ></i>Hauptlager
      </div>
      <div class="wert ml-zahl">{prozent(z.ablage.anteil)}<small>%</small></div>
      <div class="ml-pegel">
        <span style="width:{(z.ablage.anteil * 100).toFixed(1)}%"></span>
      </div>
      <div class="unter">{z.ablage.fertig} von {z.ablage.plan} abgelegt</div>
    </div>
  </div>
</section>
