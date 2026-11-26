// Reine Logik der Bestandsansicht: Fächer, Filter, Größen, Ring, Zähler, Etikett. Ohne DOM, getestet in
// tests/test_bestand_sicht.ts.
import type {
  Bestand,
  Doppel,
  Gruppe,
  Karte,
  Stufe,
  Vorgang,
} from './typen.ts';

// 1 Gbit/s abzüglich Protokoll, gemessene Größenordnung am Mac
export const NETZ_BYTES_JE_S = 112e6;

export const FAECHER = [
  { id: 'text', name: 'Text', zeichen: 'fa-align-left' },
  { id: 'sehen', name: 'Sehen', zeichen: 'fa-eye' },
  { id: 'bild', name: 'Bild', zeichen: 'fa-image' },
  { id: '3d', name: '3D', zeichen: 'fa-cube' },
  { id: 'musik', name: 'Musik', zeichen: 'fa-music' },
  { id: 'sprechen', name: 'Sprechen', zeichen: 'fa-volume-high' },
  { id: 'hoeren', name: 'Hören', zeichen: 'fa-ear-listen' },
  {
    id: 'sprecher-trennung',
    name: 'Sprecher trennen',
    zeichen: 'fa-people-arrows',
  },
  { id: 'einbettung', name: 'Einbettung', zeichen: 'fa-diagram-project' },
] as const;
export const FACH: Record<string, (typeof FAECHER)[number]> =
  Object.fromEntries(FAECHER.map((f) => [f.id, f]));
export const farbe = (f: string) => `var(--f-${f})`;

export type FilterId =
  | 'alle'
  | 'mac'
  | 'ausgelagert'
  | 'lms'
  | 'doppelt'
  | 'mehrfach'
  | '16bit'
  | 'wartet';
export const FILTER: {
  id: FilterId;
  name: string;
  zeichen: string;
  passt: (k: Karte) => boolean;
}[] = [
  { id: 'alle', name: 'Alle', zeichen: 'fa-border-all', passt: () => true },
  { id: 'mac', name: 'Auf dem Mac', zeichen: 'fa-laptop', passt: (k) => k.mac },
  {
    id: 'ausgelagert',
    name: 'Ausgelagert',
    zeichen: 'fa-arrow-up-from-bracket',
    passt: (k) => k.ausgelagert,
  },
  {
    id: 'lms',
    name: 'In LM Studio',
    zeichen: 'fa-plug',
    passt: (k) => lmsZustand(k) !== 'aus',
  },
  {
    id: 'doppelt',
    name: 'Doppelt',
    zeichen: 'fa-clone',
    passt: (k) => k.doppelt.length > 0,
  },
  {
    id: 'mehrfach',
    name: 'Mehrfach',
    zeichen: 'fa-code-branch',
    passt: (k) => !!k.grundmodell,
  },
  {
    id: '16bit',
    name: '16 Bit',
    zeichen: 'fa-weight-hanging',
    passt: (k) => (k.kleinere ?? []).length > 0,
  },
  {
    id: 'wartet',
    name: 'Nicht abgelegt',
    zeichen: 'fa-hourglass-half',
    passt: (k) => ['wartet', 'laeuft', 'fehler', 'nein'].includes(k.ablage),
  },
];
export type Sortierung = 'groesse' | 'name';
export type Ansicht = {
  filter: FilterId;
  fach: string;
  sort: Sortierung;
  suche: string;
};

export const ORT: Record<string, string> = {
  ssd: 'interne SSD',
  mac: 'interne SSD',
  sd: 'SD-Karte',
  extern: 'externe Platte',
  lmstudio: 'LM Studio',
  ablage: 'NAS',
};

// Ort mit Artikel "der" (Etikett: "Quelle auf der externen Platte")
export const ORT_AUF_DER: Record<string, string> = {
  sd: 'SD-Karte',
  extern: 'externen Platte',
};

// KI-49: Stufen der Herkunft aus der Wissensbibliothek
export const STUFEN: Record<
  Stufe,
  { name: string; lang: string; zeichen: string }
> = {
  hersteller: {
    name: 'Hersteller',
    lang: 'Original des Herstellers',
    zeichen: 'fa-certificate',
  },
  umwandler: {
    name: 'Umwandler',
    lang: 'Bekannter Umwandler',
    zeichen: 'fa-screwdriver-wrench',
  },
  dritte: {
    name: 'Dritter',
    lang: 'Unbekannter Dritter',
    zeichen: 'fa-circle-question',
  },
  eigen: { name: 'Eigene', lang: 'Eigene Umwandlung', zeichen: 'fa-hammer' },
};
export const WAEHLBAR: Stufe[] = ['hersteller', 'umwandler', 'dritte'];

export const esc = (t: unknown) =>
  String(t ?? '').replace(
    /[&<>"]/g,
    (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]!,
  );
const zahl = (x: number, n = 1) =>
  x.toLocaleString('de-DE', {
    minimumFractionDigits: n,
    maximumFractionDigits: n,
  });

export function groesseTeile(b: number): [string, string] {
  if (!b) return ['0', 'B'];
  if (b >= 1e12) return [zahl(b / 1e12, b >= 1e13 ? 1 : 2), 'TB'];
  if (b >= 1e9) return [zahl(b / 1e9, b >= 1e11 ? 0 : 1), 'GB'];
  if (b >= 1e6) return [zahl(b / 1e6, 0), 'MB'];
  return [zahl(b / 1e3, 0), 'kB'];
}
export const groesse = (b: number) => groesseTeile(b).join(' ');

export function dauer(b: number): string {
  const s = b / NETZ_BYTES_JE_S;
  if (s < 60) return 'unter 1 Min.';
  if (s < 3600) return `${Math.round(s / 60)} Min.`;
  const h = Math.floor(s / 3600);
  const m = Math.round((s % 3600) / 60);
  return m ? `${h} Std. ${m} Min.` : `${h} Std.`;
}

// Balken logarithmisch von 10 MB bis 3 TB, damit kleine und riesige Modelle beide lesbar bleiben
export const balken = (b: number) =>
  Math.max(
    0.03,
    Math.min(1, (Math.log10(Math.max(b, 1e7)) - 7) / (Math.log10(3e12) - 7)),
  );

// ── KI-47: die Mac-Leuchte schaltet "am Mac" ──
// an: echte Kopie am Mac. hohl: nur im Hauptlager. laeuft: ein Auftrag arbeitet am Modell. aus: weder noch.
export type MacZustand = 'an' | 'hohl' | 'laeuft' | 'aus';
export const offen = (v: Vorgang) =>
  v.zustand === 'laeuft' || v.zustand === 'wartet';
export const auftragVon = (vorgaenge: Vorgang[], k: Karte) =>
  vorgaenge.find((v) => v.modell === k.id && offen(v));
export function macZustand(k: Karte, auftrag?: Vorgang): MacZustand {
  if (auftrag) return 'laeuft';
  if (k.mac) return 'an';
  return k.ablage === 'ok' ? 'hohl' : 'aus';
}
// Was ein Klick auf die Mac-Leuchte (oder den Stecker einer eigenen Kopie) öffnet
export const lagerArt = (k: Karte) =>
  k.mac ? (k.ablage === 'ok' ? 'auslagern' : 'uebertragen') : 'zurueckholen';
export const anteil = (v: Vorgang) => {
  const n = Math.max(v.schritte.length, 1);
  const teil = v.gesamt ? Math.min(v.erledigt / v.gesamt, 1) : 0;
  return v.zustand === 'fertig' ? 1 : Math.min((v.schritt + teil) / n, 0.999);
};

export type LmsZustand = 'an' | 'aus' | 'vorgemerkt';
export const lmsZustand = (k: Karte): LmsZustand =>
  k.lms ? 'an' : k.vorgemerkt ? 'vorgemerkt' : 'aus';

// Größe der Doppel einer Karte (Etikett, Hinweis); die Summe im Gerät rechnet der Worker je Prüfsumme (doppeltFrei)
export const doppeltBytes = (k: Karte) =>
  k.doppelt.reduce(
    (s, d) => s + (d.aufloesung === 'zusammenlegen' ? d.bytes / 2 : d.bytes),
    0,
  );
export const summe = (liste: Karte[]) => liste.reduce((s, k) => s + k.bytes, 0);

export function sichtbar(k: Karte, a: Ansicht): boolean {
  if (a.fach && k.f !== a.fach) return false;
  if (!(FILTER.find((x) => x.id === a.filter) ?? FILTER[0]).passt(k))
    return false;
  if (a.suche) {
    const t =
      `${k.voll} ${k.anbieter} ${k.herkunft} ${k.marken.join(' ')}`.toLowerCase();
    if (
      !a.suche
        .toLowerCase()
        .split(/\s+/)
        .every((w) => t.includes(w))
    )
      return false;
  }
  return true;
}

export function gruppen(karten: Karte[], a: Ansicht) {
  const vergleich =
    a.sort === 'name'
      ? (x: Karte, y: Karte) => x.name.localeCompare(y.name, 'de')
      : (x: Karte, y: Karte) => y.bytes - x.bytes;
  return FAECHER.map((f) => ({
    fach: f,
    karten: karten
      .filter((k) => k.f === f.id && sichtbar(k, a))
      .sort(vergleich),
  })).filter((g) => g.karten.length);
}

export function geschwister(karten: Karte[], k: Karte) {
  return k.grundmodell
    ? karten.filter((x) => x !== k && x.grundmodell === k.grundmodell)
    : [];
}

// Wahl je Fassung: die des Nutzers (im Aufräumen umgestellt), sonst der Vorschlag
export const istWeg = (
  g: Gruppe,
  id: string,
  wahl: Record<string, boolean> = {},
) => (id in wahl ? wahl[id] : (g.vorschlag[id]?.weg ?? false));

// Gruppen der Ansicht Mehrfach mit den sichtbaren Karten, größter Gewinn zuerst
export function mehrfachGruppen(b: Bestand, a: Ansicht) {
  const vergleich =
    a.sort === 'name'
      ? (x: Karte, y: Karte) => x.name.localeCompare(y.name, 'de')
      : (x: Karte, y: Karte) => y.bytes - x.bytes;
  const nach = new Map(b.karten.map((k) => [k.id, k]));
  return b.grundmodelle
    .map((g) => ({
      gruppe: g,
      karten: g.ids
        .map((i) => nach.get(i))
        .filter((k): k is Karte => !!k && sichtbar(k, a))
        .sort(vergleich),
    }))
    .filter((x) => x.karten.length);
}

// ── Ring: Ringe der Belegung von außen nach innen, Teile je Fähigkeit ──
export type Bogen = {
  id: string;
  r: number;
  a0: number;
  a1: number;
  farbe: string;
  art: '' | 'geplant' | 'belegt';
  text: string;
};
export type Ringbild = {
  ringe: { id: string; r: number; name: string; text: string }[];
  boegen: Bogen[];
  legende: {
    name: string;
    dicke: number;
    belegt: number;
    gesamt: number;
    erreichbar: boolean;
  }[];
};

export function ringbild(b: Bestand): Ringbild {
  const TAU = Math.PI * 2;
  const LUECKE = 0.006;
  const RADIEN = [132, 108, 84];
  const DICKE = [8, 6, 4];
  const bild: Ringbild = { ringe: [], boegen: [], legende: [] };
  b.belegung.slice(0, 3).forEach((teil, i) => {
    const id = `ring${i}`;
    const r = RADIEN[i];
    const gesamt = Math.max(teil.gesamt, 1);
    // NAS mit Ablage: Abgelegtes und Geplantes; Mac: was am Mac liegt; andere NAS-Volumes: nur Belegung
    const teile = (f: string) =>
      !teil.erreichbar
        ? []
        : teil.ablage
          ? b.karten.filter((k) => k.f === f && k.ablage !== 'nein')
          : teil.art === 'mac'
            ? b.karten.filter((k) => k.f === f && k.mac)
            : [];
    let a = 0;
    let modelle = 0;
    for (const f of FAECHER) {
      const liste = teile(f.id);
      const fertig = teil.ablage
        ? summe(liste.filter((k) => k.ablage === 'ok'))
        : summe(liste);
      const geplant = teil.ablage
        ? summe(liste.filter((k) => k.ablage !== 'ok'))
        : 0;
      modelle += fertig;
      for (const [bytes, art] of [
        [fertig, ''],
        [geplant, 'geplant'],
      ] as const) {
        if (!bytes) continue;
        const d = Math.max((bytes / gesamt) * TAU, 0.012);
        const wie = art
          ? 'noch nicht abgelegt'
          : teil.ablage
            ? 'abgelegt und geprüft'
            : 'auf dem Mac';
        bild.boegen.push({
          id: `${id}-${f.id}-${art || 'da'}`,
          r,
          a0: a,
          a1: Math.min(a + d - LUECKE, TAU - 0.0001),
          farbe: farbe(f.id),
          art,
          text: `<b>${esc(teil.name)}: ${f.name}</b><br>${groesse(bytes)} ${wie}`,
        });
        a += d;
      }
    }
    const rest = Math.max(teil.belegt - modelle, 0);
    if (teil.erreichbar && rest > 0 && a < TAU) {
      bild.boegen.push({
        id: `${id}-rest`,
        r,
        a0: a,
        a1: Math.min(a + (rest / gesamt) * TAU, TAU - 0.0001),
        farbe: '',
        art: 'belegt',
        text: `<b>${esc(teil.name)}</b><br>${groesse(rest)} anderes (keine Modelle)`,
      });
    }
    bild.ringe.push({
      id,
      r,
      name: teil.name,
      text: teil.erreichbar
        ? `<b>${esc(teil.name)}</b><br>${groesse(teil.gesamt - teil.belegt)} frei von ${groesse(teil.gesamt)}`
        : `<b>${esc(teil.name)}</b><br>nicht erreichbar`,
    });
    bild.legende.push({
      name: teil.name,
      dicke: DICKE[i],
      belegt: teil.belegt,
      gesamt: teil.gesamt,
      erreichbar: teil.erreichbar,
    });
  });
  return bild;
}

export function bogenPfad(
  r: number,
  a0: number,
  a1: number,
  cx = 150,
  cy = 150,
) {
  const p = (a: number) => [cx + r * Math.sin(a), cy - r * Math.cos(a)];
  const [x0, y0] = p(a0);
  const [x1, y1] = p(a1);
  return `M ${x0.toFixed(2)} ${y0.toFixed(2)} A ${r} ${r} 0 ${a1 - a0 > Math.PI ? 1 : 0} 1 ${x1.toFixed(2)} ${y1.toFixed(2)}`;
}

// ── Zähler im Glas ──
export function zaehler(b: Bestand) {
  const mac = b.karten.filter((k) => k.mac);
  const aus = b.karten.filter((k) => k.ausgelagert);
  const korb = b.karten.filter((k) => k.papierkorb > 0);
  const platte = b.belegung.find((r) => r.art === 'mac');
  const macVoll = platte && platte.gesamt ? platte.belegt / platte.gesamt : 0;
  const lms = b.karten.filter((k) => lmsZustand(k) !== 'aus');
  const doppelt = b.karten.filter((k) => k.doppelt.length);
  const plan = b.karten.filter((k) => k.ablage !== 'nein');
  const fertig = plan.filter((k) => k.ablage === 'ok');
  const laufend = plan.find((k) => k.ablage === 'laeuft');
  const planBytes = summe(plan);
  const fertigBytes =
    summe(fertig) + (laufend ? laufend.bytes * (laufend.fortschritt ?? 0) : 0);
  return {
    mac: {
      anzahl: mac.length,
      bytes: mac.reduce((s, k) => s + (k.macBytes ?? k.bytes), 0),
      voll: macVoll,
      frei: platte ? platte.gesamt - platte.belegt : 0,
    },
    lms: { anzahl: lms.length, bytes: summe(lms) },
    ausgelagert: {
      anzahl: aus.length,
      bytes: aus.reduce((s, k) => s + (k.ausgelagertBytes ?? 0), 0),
    },
    papierkorb: {
      anzahl: korb.length,
      bytes: korb.reduce((s, k) => s + k.papierkorb, 0),
    },
    doppelt: {
      anzahl: doppelt.length,
      frei: b.doppeltFrei ?? b.karten.reduce((s, k) => s + doppeltBytes(k), 0),
    },
    ablage: {
      anteil: planBytes ? fertigBytes / planBytes : 0,
      fertig: fertig.length,
      plan: plan.length,
      fertigBytes,
      planBytes,
      fehler: plan.filter((k) => k.ablage === 'fehler'),
      wartend: plan.filter((k) => k.ablage === 'wartet'),
      laufend,
    },
  };
}

// ── Etikett: Text nur beim Draufzeigen ──
export const ABLAGE_TEXT: Record<string, (k: Karte) => string> = {
  ok: () => 'Abgelegt und geprüft (Prüfsummen je Datei auf dem NAS)',
  laeuft: (k) =>
    `Wird gerade abgelegt: ${Math.round((k.fortschritt ?? 0) * 100)} %`,
  wartet: () => 'Wartet auf das Ablegen ins Hauptlager',
  fehler: () => 'Prüfung beim Ablegen fehlgeschlagen, die Quelle bleibt liegen',
  nein: () => 'Noch nicht im Hauptlager, liegt nur in LM Studio',
  leer: () => 'Ordner ohne Dateien',
  fehlt: () => 'Quelle nicht gefunden',
};

export function karteText(
  karten: Karte[],
  k: Karte,
  grundmodelle: Gruppe[] = [],
): string {
  const zeilen: string[] = [];
  const z = (zeichen: string, html: string) =>
    zeilen.push(`<dt><i class="fa-solid ${zeichen}"></i></dt><dd>${html}</dd>`);
  z(
    'fa-weight-hanging',
    `<b>${groesse(k.bytes)}</b> in ${k.dateien} ${k.dateien === 1 ? 'Datei' : 'Dateien'}${k.marken.length ? ' · ' + esc(k.marken.join(' ')) : ''}`,
  );
  z('fa-box-archive', ABLAGE_TEXT[k.ablage]?.(k) ?? '');
  const echte = (k.macOrte ?? []).filter((o) => o.bytesMac > 0);
  if (echte.length)
    for (const o of echte)
      z(
        'fa-laptop',
        `<b>${groesse(o.bytesMac)}</b> am Mac: <code>${esc(heimkurz(o.pfad))}</code>${o.wer ? `, genutzt von <b>${esc(o.wer)}</b>` : ''}`,
      );
  else if (k.mac) z('fa-laptop', `Auf dem Mac: ${ORT[k.ort] || 'interne SSD'}`);
  else if (k.ausgelagert)
    z(
      'fa-arrow-up-from-bracket',
      `<b>Ausgelagert</b>, ${groesse(k.ausgelagertBytes)} frei am Mac${k.papierkorb ? `, ${groesse(k.papierkorb)} davon noch im Papierkorb` : ''}`,
    );
  else if (k.quelleDa && ['sd', 'extern'].includes(k.ort))
    z(
      'fa-hard-drive',
      `Quelle auf der ${ORT_AUF_DER[k.ort]}, kommt nach der Prüfung in den Papierkorb`,
    );
  else if (k.ablage === 'ok')
    z('fa-laptop', `Nur im Hauptlager, zurückholen etwa ${dauer(k.bytes)}`);
  else z('fa-laptop', 'Nicht auf dem Mac');
  for (const o of (k.macOrte ?? []).filter((o) => o.form === 'links'))
    z(
      'fa-link',
      `Am Mac nur Links aufs Hauptlager: <code>${esc(heimkurz(o.pfad))}</code>`,
    );
  if ((k.kleinere ?? []).length) {
    const kl = karten.filter((x) => k.kleinere.includes(x.id));
    z(
      'fa-weight-hanging',
      `<b>${k.bits} Bit</b>, kleinere Stufe da: ` +
        kl
          .map(
            (x) => `${esc(x.marken.slice(1).join(' '))} (${groesse(x.bytes)})`,
          )
          .join(', '),
    );
  }
  const lz = lmsZustand(k);
  if (k.ablage === 'leer') {
    /* nichts zu schalten */
  } else if (!k.lmsFaehig)
    z('fa-plug', 'LM Studio lädt diese Art Modell nicht');
  else if (lz === 'an')
    z(
      'fa-plug',
      `In LM Studio${k.lmsForm === 'verweis' ? ' über Links' : ', eigene Kopie am Mac'}${k.ablage === 'nein' || k.lmsForm !== 'verweis' ? '' : '. Die Stecker-Leuchte nimmt es heraus, die Dateien bleiben'}`,
    );
  else if (lz === 'vorgemerkt')
    z(
      'fa-plug',
      'Für LM Studio vorgemerkt, die Links entstehen, sobald es im Hauptlager liegt',
    );
  else z('fa-plug', 'Die Stecker-Leuchte schaltet es für LM Studio frei');
  if (!k.mac && k.bytes && k.lmsFaehig && k.ablage === 'ok')
    z('fa-gauge-high', `Laden vom NAS etwa ${dauer(k.bytes)}`);
  for (const d of k.doppelt)
    z(
      'fa-clone',
      `<b>${d.art === 'gleich' ? 'Doppelt' : 'Teils doppelt'}</b>: ${esc(d.wo)} (${groesse(d.bytes)})`,
    );
  const st = STUFEN[k.stufe] ?? STUFEN.dritte;
  z(
    st.zeichen,
    `<b>${st.lang}</b>${k.eingestuft ? '' : ', noch nicht eingestuft'}`,
  );
  const gs = geschwister(karten, k);
  const g = grundmodelle.find((x) => x.schluessel === k.grundmodell);
  if (gs.length)
    z(
      'fa-code-branch',
      `${gs.length} weitere ${gs.length === 1 ? 'Fassung' : 'Fassungen'}: ` +
        gs
          .slice(0, 4)
          .map((x) =>
            esc([x.anbieter, x.marken.join(' ')].filter(Boolean).join(' ')),
          )
          .join(', ') +
        (gs.length > 4 ? ' ...' : ''),
    );
  if (g?.vorschlag[k.id])
    z(
      'fa-list-check',
      g.vorschlag[k.id].weg
        ? `Vorschlag: <b>entbehrlich</b>, ${esc(g.vorschlag[k.id].grund)}`
        : `Vorschlag: bleibt, ${esc(g.vorschlag[k.id].grund)}`,
    );
  return `<h3>${esc(k.voll)}</h3><div class="unter">${esc(k.herkunft)}</div><dl>${zeilen.join('')}</dl>`;
}

// Katalog: ähnliches Modell schon im Bestand?
export const doppelArt = (d: Doppel) =>
  d.aufloesung === 'verweis'
    ? 'lmstudio'
    : d.aufloesung === 'zusammenlegen'
      ? 'ablage'
      : 'hinweis';

// ── Zeichen der Karte (KI-49): jedes erklärt sich beim Draufzeigen und sagt, was der Klick tut ──
export type KartenAktion =
  'lms' | 'doppel' | 'aufraeumen' | 'herkunft' | 'ablage' | 'lager';

// Pfade im Etikett ab dem Benutzerordner kürzen
export const heimkurz = (p: string) => p.replace(/^\/Users\/[^/]+/, '~');

// Die Ablage-Leuchte und der Balken öffnen die Aufträge nur, wo der Ablage-Lauf das Modell zeigt
export const ablageKlickbar = (k: Karte) =>
  ['wartet', 'laeuft', 'fehler'].includes(k.ablage);

const KLICK = (text: string) => `<br><i>Klick: ${text}</i>`;

export function zeichenTexte(
  k: Karte,
  gruppe?: Gruppe,
  grund = '',
  auftrag?: Vorgang,
  lagerDa = true,
) {
  const st = STUFEN[k.stufe] ?? STUFEN.dritte;
  const lz = lmsZustand(k);
  const mz = macZustand(k, auftrag);
  const glatt = ['ok', 'nein'].includes(k.ablage);
  const ablageKlick = ablageKlickbar(k)
    ? KLICK('Ablage-Lauf in den Aufträgen zeigen')
    : '';
  // Freischalten verweist auf eine Kopie am Mac, wenn eine Quelle auf der internen SSD liegt (schalter.quelle_waehlen)
  const kopieAmMac =
    (k.macOrte ?? []).some((o) => o.bytesMac > 0 && o.art !== 'lmstudio') ||
    (k.mac && ['ssd', 'mac'].includes(k.ort));
  const ohneLager = lagerDa ? '' : '<br>Das Hauptlager ist nicht eingehängt.';
  return {
    herkunft:
      `<b>${st.lang}</b>${k.eingestuft ? '' : '<br>Noch nicht eingestuft, gilt als unbekannter Dritter.'}` +
      KLICK('in der Herkunft einstufen'),
    vorschlag:
      `<b>Vorschlag: entbehrlich</b><br>${esc(grund)}` +
      KLICK('Aufräumen öffnen'),
    ablage:
      `<b>Hauptlager</b><br>${ABLAGE_TEXT[k.ablage]?.(k) ?? ''}` + ablageKlick,
    groesse:
      `<b>${groesse(k.bytes)}</b> in ${k.dateien} ${k.dateien === 1 ? 'Datei' : 'Dateien'}<br>` +
      (glatt
        ? k.ablage === 'nein'
          ? 'Glatter Balken: liegt nur in LM Studio.'
          : 'Glatter Balken: im Hauptlager abgelegt und geprüft.'
        : 'Gestreifter Balken: noch nicht fertig abgelegt.') +
      '<br>Die Länge zeigt die Größe.' +
      ablageKlick,
    mac:
      mz === 'laeuft'
        ? `<b>${esc(auftrag!.titel)}</b><br>${auftrag!.zustand === 'wartet' ? 'wartet auf den laufenden Auftrag' : `${esc(auftrag!.schritte[auftrag!.schritt] ?? '')} · ${Math.round(anteil(auftrag!) * 100)} %`}` +
          KLICK('Aufträge zeigen')
        : mz === 'an'
          ? `<b>Auf dem Mac</b>, ${groesse(k.macBytes ?? k.bytes)}<br>` +
            (k.ablage === 'ok'
              ? 'Liegt 1:1 im Hauptlager.' +
                (lagerDa ? KLICK('Folgenvorschau zum Auslagern') : ohneLager)
              : 'Noch nicht im Hauptlager.' +
                (lagerDa
                  ? KLICK('ins Hauptlager übertragen, auslagern danach')
                  : ohneLager))
          : mz === 'hohl'
            ? `<b>Nur im Hauptlager</b>${(k.macOrte ?? []).some((o) => o.form === 'links') ? ', am Mac Links aufs Hauptlager' : ''}<br>Zurückholen etwa ${dauer(k.bytes)}.` +
              (lagerDa ? KLICK('Vorschau zum Zurückholen') : ohneLager)
            : k.ablage === 'laeuft'
              ? '<b>Wird gerade abgelegt</b><br>Noch nicht am Mac und noch nicht ganz im Hauptlager.'
              : k.quelleDa && ['sd', 'extern'].includes(k.ort)
                ? `<b>Nicht am Mac</b><br>Liegt auf der ${ORT_AUF_DER[k.ort]} und wartet auf das Ablegen.`
                : '<b>Nicht am Mac</b><br>Und noch nicht im Hauptlager.',
    lms: !k.lmsFaehig
      ? '<b>LM Studio</b><br>LM Studio lädt diese Art Modell nicht.'
      : k.ablage === 'leer'
        ? '<b>LM Studio</b><br>Ordner ohne Dateien, nichts zu schalten.'
        : lz === 'an' && k.lmsForm !== 'verweis'
          ? k.ablage === 'ok'
            ? '<b>In LM Studio</b>, eigene Kopie am Mac' +
              KLICK(
                'herausnehmen heißt auslagern ohne Links, mit Folgenvorschau',
              )
            : '<b>In LM Studio</b>, liegt nur dort' +
              KLICK('erst ins Hauptlager übertragen, herausnehmen danach')
          : lz === 'an'
            ? '<b>In LM Studio</b> über Links' +
              KLICK('herausnehmen, nur die Links gehen, die Dateien bleiben')
            : lz === 'vorgemerkt'
              ? '<b>Vorgemerkt</b><br>Die Links entstehen, sobald es im Hauptlager liegt.' +
                KLICK('Vormerkung zurücknehmen')
              : '<b>Nicht in LM Studio</b>' +
                KLICK(
                  kopieAmMac
                    ? 'freischalten, LM Studio bekommt Links auf die Kopie am Mac'
                    : k.ablage === 'ok'
                      ? 'freischalten, LM Studio bekommt Links aufs Hauptlager'
                      : 'vormerken, die Links entstehen, sobald es im Hauptlager liegt',
                ),
    doppel: k.doppelt.length
      ? `<b>Doppelt</b><br>Gleiche Dateien an einem weiteren Ort (${groesse(doppeltBytes(k))}).` +
        KLICK(
          k.doppelt.some((d) => d.aufloesung)
            ? 'Doppel ansehen und auflösen'
            : 'Doppel ansehen',
        )
      : '<b>Nicht doppelt</b><br>Keine gleichen Dateien an anderen Orten derselben Seite.',
    fassungen: gruppe
      ? `<b>${gruppe.ids.length} Fassungen</b><br>Dasselbe Grundmodell in anderen Fassungen (${esc(gruppe.name)}).` +
        KLICK('Aufräumen öffnen')
      : '<b>Einzige Fassung</b><br>Kein weiteres Modell mit diesem Grundmodell.',
  };
}
