// Gestaltungsprüfung mit künstlichem Bestand: keine Netzabfragen, keine Dateizugriffe, keine echten Ordner.
// Jeder Zustand der Oberfläche kommt mindestens einmal vor (Hauptlager, LM Studio, Doppel, Aufträge, Katalog, KI-47:
// am Mac, ausgelagert mit und ohne Links, Papierkorb, 16 Bit, laufender und wartender Auftrag).
import type { Bestand, Entfernt, Gruppe, Karte, LagerVorschau, MacOrt, Stufe, Vorgang } from '../src/lib/bestand/typen.ts';

export const native = false;
export const preview = true;

const FAECHER = ['text', 'sehen', 'bild', '3d', 'musik', 'sprechen', 'hoeren', 'sprecher-trennung', 'einbettung'];
const ANBIETER = ['pruef-labor', 'muster-werk', 'beispiel-ai', 'test-community'];
const STUFEN = [['MLX', '4bit'], ['MLX', '8bit'], ['GGUF', 'Q4 K M'], ['GGUF', 'Q8 0'], ['safetensors'], ['MLX', 'bf16']];
const ABLAGEN = ['ok', 'ok', 'ok', 'wartet', 'ok', 'wartet', 'fehler', 'ok', 'leer', 'ok'] as const;
// Herkunft der künstlichen Anbieter (KI-49); beispiel-ai ist noch nicht eingestuft
const HERKUNFT: Record<string, Stufe> = { 'pruef-labor': 'hersteller', 'muster-werk': 'umwandler', 'test-community': 'umwandler', 'eigen-werk': 'eigen', 'fremd-a': 'dritte' };

function karte(i: number): Karte {
  const f = FAECHER[i % FAECHER.length];
  const anbieter = ANBIETER[i % ANBIETER.length];
  const marken = STUFEN[i % STUFEN.length];
  const name = `Probe-${['Alpha', 'Beta', 'Gamma', 'Delta', 'Omega'][i % 5]}-${(i % 7) * 4 + 1}B`;
  const ablage = i === 3 ? 'laeuft' : i % 23 === 5 ? 'nein' : ABLAGEN[i % ABLAGEN.length];
  const lmsFaehig = ['text', 'sehen', 'einbettung'].includes(f) && ['MLX', 'GGUF'].includes(marken[0]);
  const lms = lmsFaehig && (i % 4 === 0 || ablage === 'nein');
  return {
    id: `${f}/${anbieter}--${name}-${marken.join('-')}`,
    f,
    anbieter,
    name,
    voll: `${name}-${marken.join('-')}`,
    marken: [...marken],
    familie: name.toLowerCase().replace(/[^a-z0-9]/g, ''),
    bytes: ablage === 'leer' ? 0 : Math.round(10 ** (7.5 + ((i * 37) % 45) / 10)),
    dateien: ablage === 'leer' ? 0 : 1 + (i % 12),
    ablage,
    ort: ablage === 'nein' ? 'lmstudio' : i % 3 === 0 ? 'ssd' : 'extern',
    mac: i % 3 === 0 || lms,
    lms,
    lmsFaehig,
    herkunft: `${anbieter}/${name}`,
    genutzt: i % 6 === 0 ? 'Prüfdienst' : '',
    quelleDa: true,
    fortschritt: ablage === 'laeuft' ? 0.42 : null,
    lmsForm: lms ? (i % 8 === 0 ? 'kopie' : 'verweis') : '',
    lmsOrdner: lms ? `${anbieter}/${name}` : '',
    vorgemerkt: !lms && lmsFaehig && i % 11 === 2,
    arbeitskopie: false,
    doppelt: [],
    stufe: HERKUNFT[anbieter] ?? 'dritte',
    eingestuft: anbieter in HERKUNFT,
    grundmodell: '',
    macBytes: 0,
    macOrte: [],
    ausgelagert: false,
    papierkorb: 0,
    ausgelagertBytes: 0,
    bits: 0,
    kleinere: [],
  };
}

// Orte am Mac (künstlich): eine Kopie am Mac, ausgelagert mit Links, ausgelagert ohne Links
function orte(k: Karte, i: number) {
  const ort = (form: MacOrt['form']): MacOrt => ({ pfad: k.ort === 'lmstudio' || k.lms ? `/Prüfrechner/lmstudio/${k.anbieter}/${k.name}` : `/Prüfrechner/modelle/${k.f}/${k.voll}`,
    art: k.lms ? 'lmstudio' : 'ordner', wer: k.lms ? 'LM Studio' : k.genutzt, form, bytesMac: form === 'kopie' ? k.bytes : 0, bytesLager: form === 'links' ? k.bytes : 0, dateien: k.dateien });
  if (k.mac) {
    k.macBytes = k.bytes;
    k.macOrte = [ort('kopie')];
  } else if (k.ablage === 'ok' && i % 13 === 1) {
    Object.assign(k, { ausgelagert: true, ausgelagertBytes: k.bytes, papierkorb: i % 2 ? k.bytes : 0, macOrte: [ort(i % 2 ? 'fehlt' : 'links')] });
  }
  const t = (k.marken[1] ?? '').toLowerCase().replace(/\s+/g, '');
  k.bits = /^(bf16|fp16)$/.test(t) ? 16 : /^\d+bit$/.test(t) ? parseInt(t, 10) : /^q\d/.test(t) ? parseInt(t.slice(1), 10) : 0;
}

// Zwei Grundmodelle mit mehreren Fassungen (künstlich)
function fassung(f: string, anbieter: string, name: string, marken: string[], bytes: number, ablage: Karte['ablage'], extra: Partial<Karte> = {}): Karte {
  return { ...karte(1), id: `${f}/${anbieter}--${name}-${marken.join('-')}`, f, anbieter, name, voll: `${name}-${marken.join('-')}`, marken, familie: name.toLowerCase().replace(/[^a-z0-9]/g, ''), bytes, dateien: 4, ablage, ort: 'extern', mac: false, lms: false, lmsFaehig: f === 'text', herkunft: `${anbieter}/${name}`, genutzt: '', lmsForm: '', lmsOrdner: '', vorgemerkt: false, doppelt: [], stufe: HERKUNFT[anbieter] ?? 'dritte', eingestuft: anbieter in HERKUNFT, ...extra };
}
const ZETA = [
  fassung('bild', 'pruef-labor', 'Probe-Zeta', ['safetensors'], 20.3e9, 'wartet', { ort: 'ssd', mac: true, genutzt: 'Prüfdienst' }),
  fassung('bild', 'fremd-a', 'Probe-Zeta', ['MLX', 'bf16'], 17e9, 'ok'),
  fassung('bild', 'fremd-a', 'Probe-Zeta', ['MLX', 'Q4'], 7.1e9, 'ok'),
  fassung('bild', 'eigen-werk', 'Probe-Zeta', ['MLX', '8bit'], 9.9e9, 'wartet', { ort: 'ssd', mac: true }),
];
const ETA = [
  fassung('text', 'muster-werk', 'Probe-Eta-Instruct', ['GGUF', 'Q4 K S', 'Q6 K', 'Q8 0'], 29e9, 'ok'),
  fassung('text', 'beispiel-ai', 'Probe-Eta-Instruct', ['GGUF', 'fp16', 'Q5 0', 'Q5 K M', 'Q6 K', 'Q8 0'], 12.5e9, 'ok'),
];

const karten = [...Array.from({ length: 72 }, (_, i) => karte(i)), ...ZETA, ...ETA];
karten.forEach(orte);
ZETA[1].kleinere = [ZETA[2].id]; // bf16 neben Q4 desselben Grundmodells
const grundmodelle: Gruppe[] = [
  { schluessel: 'bild|probezeta', f: 'bild', name: 'Probe Zeta', hersteller: 'pruef-labor', original: 'pruef-labor/Probe-Zeta', originalDa: true, originalFehlt: false, bekannt: true, ids: ZETA.map((k) => k.id), bytes: ZETA.reduce((s, k) => s + k.bytes, 0), spart: ZETA[1].bytes + ZETA[2].bytes,
    vorschlag: { [ZETA[0].id]: { weg: false, grund: 'genutzt von Prüfdienst' }, [ZETA[1].id]: { weg: true, grund: 'selbst erzeugbar aus dem Original' }, [ZETA[2].id]: { weg: true, grund: 'selbst erzeugbar aus dem Original' }, [ZETA[3].id]: { weg: false, grund: 'eigene Umwandlung' } } },
  { schluessel: 'text|probeetainstruct', f: 'text', name: 'Probe Eta Instruct', hersteller: 'pruef-labor', original: 'pruef-labor/Probe-Eta-Instruct', originalDa: false, originalFehlt: true, bekannt: true, ids: ETA.map((k) => k.id), bytes: ETA.reduce((s, k) => s + k.bytes, 0), spart: ETA[1].bytes,
    vorschlag: { [ETA[0].id]: { weg: false, grund: 'beste Fassung dieser Art' }, [ETA[1].id]: { weg: true, grund: 'unbekannter Dritter, muster-werk liegt schon da' } } },
];
for (const g of grundmodelle) for (const k of karten) if (g.ids.includes(k.id)) k.grundmodell = g.schluessel;
const entfernt: Entfernt[] = [
  { eintrag: 'e1', id: 'text/fremd-a--Probe-Alt-GGUF', name: 'Probe-Alt', bytes: 13.4e9, zeit: Date.now() / 1000 - 5400, papierkorb: '/Prüf-NAS/ki-modelle/#recycle/text/fremd-a--Probe-Alt-GGUF', mac: [], zuordnung: [] },
];
for (const k of karten.filter((x) => x.lmsForm === 'kopie' && x.ablage === 'ok').slice(0, 2))
  k.doppelt.push({ art: 'gleich', wo: 'LM Studio (eigene Kopie)', bytes: k.bytes, pruefung: 'Namen und Größen gleich', dateien: ['modell-00001-of-00002.safetensors', 'modell-00002-of-00002.safetensors', 'config.json'], mit: '', aufloesung: 'verweis' });
const [a, b] = karten.filter((x) => x.f === 'bild' && x.ablage === 'ok');
a.doppelt.push({ art: 'teile', wo: 'Ablage: ' + b.voll, bytes: 7.2e9, pruefung: 'gleiche Prüfsummen je Datei', dateien: ['text_encoder/model.safetensors'], mit: b.id, aufloesung: 'zusammenlegen' });
b.doppelt.push({ art: 'teile', wo: 'Ablage: ' + a.voll, bytes: 7.2e9, pruefung: 'gleiche Prüfsummen je Datei', dateien: ['text_encoder/model.safetensors'], mit: a.id, aufloesung: 'zusammenlegen' });
karten[7].doppelt.push({ art: 'gleich', wo: 'Prüfprogramm (eigene Kopie)', bytes: 3.1e9, pruefung: 'Namen und Größen gleich', dateien: ['weights.npz'], mit: '', aufloesung: '' });

const daten: Bestand = {
  stand: Date.now() / 1000,
  karten,
  belegung: [
    { name: 'NAS Festplatten', art: 'nas', gesamt: 60e12, belegt: 9.4e12, ablage: true, erreichbar: true },
    { name: 'Mac', art: 'mac', gesamt: 2e12, belegt: 1.6e12, ablage: false, erreichbar: true },
    { name: 'NAS SSD', art: 'nas', gesamt: 4e12, belegt: 0.3e12, ablage: false, erreichbar: true },
  ],
  lauf: { laufend: karten[3].id, eintraege: 70, abgelegt: 40, wartet: 25, fehler: 5, bytes_offen: 4e12 },
  ablage_erreichbar: true,
  hinweise: [],
  grundmodelle,
  doppeltFrei: 10.3e9,
};
const zuletzt = (k: Karte) => `${k.name} ${k.marken.slice(1).join(' ')}`.trim();
const lauf = karten.find((x) => x.mac && x.ablage === 'ok' && !x.lms)!;
const wartend = karten.find((x) => x.ablage === 'nein')!;
const vorgaenge: Vorgang[] = [
  { id: 'v3', art: 'uebertragen', titel: `Ins Hauptlager übertragen: ${zuletzt(wartend)}`, zustand: 'wartet', erledigt: 0, gesamt: wartend.bytes, begonnen: Date.now() / 1000 - 60, beendet: 0, meldung: '', modell: wartend.id, schritte: ['Kopieren ins Hauptlager', 'Prüfsummen auf dem NAS', 'Steckbrief schreiben'], schritt: 0, abbrechbar: true, eingereiht: Date.now() / 1000 - 60 },
  { id: 'v2', art: 'auslagern', titel: `Auslagern: ${zuletzt(lauf)}`, zustand: 'laeuft', erledigt: lauf.bytes * 0.8, gesamt: lauf.bytes * 2, begonnen: Date.now() / 1000 - 140, beendet: 0, meldung: '', modell: lauf.id, schritte: ['Prüfsummen am Mac und im Hauptlager', 'Rückweg schreiben', 'Kopie am Mac entfernen', 'Links aufs Hauptlager', 'Rückweg nachtragen'], schritt: 0, abbrechbar: true, eingereiht: Date.now() / 1000 - 140 },
  { id: 'v1', art: 'verweis', titel: `${karten[0].name}: Kopie in LM Studio durch Links ersetzen`, zustand: 'fertig', erledigt: 5e9, gesamt: 5e9, begonnen: Date.now() / 1000 - 4000, beendet: Date.now() / 1000 - 3900, meldung: '3 Dateien liegen im Papierkorb, LM Studio liest jetzt aus dem Hauptlager.', modell: '', schritte: [], schritt: 0, abbrechbar: false, eingereiht: Date.now() / 1000 - 4000 },
];
function vorschau(k: Karte, art: string): LagerVorschau {
  const schritte = { auslagern: ['Prüfsummen am Mac und im Hauptlager', 'Rückweg schreiben', 'Kopie am Mac entfernen', 'Links aufs Hauptlager', 'Rückweg nachtragen'], uebertragen: ['Kopieren ins Hauptlager', 'Prüfsummen auf dem NAS', 'Steckbrief schreiben'], zurueckholen: ['Platz prüfen', 'Kopieren mit Prüfsumme', 'Aufbau wie vorher'] }[art] ?? [];
  const basis = { id: k.id, lager: `/Prüf-NAS/ki-modelle/${k.id}`, hindernisse: [] as string[], schritte, bytes: k.bytes };
  if (art === 'auslagern')
    return { ...basis, orte: k.macOrte.filter((o) => o.form === 'kopie').map((o) => ({ pfad: o.pfad, art: o.art, wer: o.wer, form: o.form, bytes: o.bytesMac, dateien: o.dateien, gemeinsam: 0, geteilt: 0 })) };
  if (art === 'uebertragen')
    return { ...basis, pfad: k.macOrte[0]?.pfad ?? `/Prüfrechner/lmstudio/${k.anbieter}/${k.name}`, wer: 'LM Studio', dateien: k.dateien, frei: 50e12 };
  const alt = k.macOrte[0];
  return { ...basis, pfad: alt?.pfad ?? `/Prüfrechner/modelle/${k.f}/${k.voll}`, wer: alt?.wer ?? '', alt: !!alt, art: 'ordner', links: alt?.form === 'links', frei: 400e9, reserve: 50e9 };
}

export async function request(method: string, params: Record<string, any> = {}): Promise<any> {
  const k = karten.find((x) => x.id === params.id);
  switch (method) {
    case 'bestand':
      return structuredClone({ daten, erfassung: false, fehler: '', orte: '/Prüfrechner/orte.toml' });
    case 'vorgaenge':
      return structuredClone(vorgaenge);
    case 'bestand_erfassen':
      return { erfassung: false };
    case 'katalog':
      return {
        neu_ungelesen: 12,
        zuletzt_geprueft: Date.now() / 1000 - 7200,
        eintraege: [
          { repo: 'test-community/Probe-Zeta-MLX-4bit', format: 'mlx', parameter: 9e9, kategorie: 'Bild', stufe: 'umwandler', eingestuft: true, schonDa: 4, grundmodell: 'bild|probezeta', selbstUmwandelbar: true, originalFehlt: false },
          { repo: 'pruef-labor/Probe-Eta-Instruct', format: 'safetensors', parameter: 1.03e12, kategorie: 'Text', stufe: 'hersteller', eingestuft: true, schonDa: 2, grundmodell: 'text|probeetainstruct', selbstUmwandelbar: false, originalFehlt: true },
          ...karten.slice(0, 12).map((x, i) => ({ repo: `${x.anbieter}/${i % 2 ? x.name : 'Neu-Modell-' + i}-MLX-4bit`, format: 'mlx', parameter: (i + 1) * 3e9, kategorie: 'Text', stufe: x.stufe, eingestuft: x.eingestuft, schonDa: i % 2 ? 1 : 0, grundmodell: '', selbstUmwandelbar: false, originalFehlt: false })),
        ],
      };
    case 'lms_schalten':
      if (!k) throw new Error('Unbekanntes Modell.');
      if (params.an) {
        if (k.ablage !== 'ok' && !k.mac) return (k.vorgemerkt = true), { zustand: 'vorgemerkt' };
        Object.assign(k, { lms: true, lmsForm: 'verweis', vorgemerkt: false });
        return { zustand: 'an', quelle: k.mac ? 'mac' : 'ablage' };
      }
      if (k.ablage === 'nein') throw new Error('Das Modell liegt nur in LM Studio. Herausnehmen geht erst, wenn es abgelegt ist.');
      Object.assign(k, { lms: false, lmsForm: '', vorgemerkt: false });
      return { zustand: 'aus' };
    case 'doppel_vorschau':
      return {
        ablage: `/Prüf-NAS/ki-modelle/${params.id}`,
        lmstudio: k?.lmsOrdner ? `/Prüfrechner/lmstudio/${k.lmsOrdner}` : '',
        ersetzbar: k?.ablage === 'ok',
        grund: '',
        dateien: [],
        zusammenlegen: (k?.doppelt ?? []).filter((d) => d.mit).map((d) => ({ mit: d.mit, dateien: 1, grund: 'Der Ablage-Lauf ist gerade aktiv. Zusammenlegen geht erst, wenn er fertig ist.' })),
      };
    case 'arbeitskopie_behalten':
      if (k) k.doppelt = k.doppelt.filter((d) => d.aufloesung !== 'verweis');
      return { arbeitskopie: true };
    case 'durch_verweis_ersetzen':
    case 'zusammenlegen':
    case 'vorgang_abbrechen':
      return {};
    case 'im_finder_zeigen':
      return { pfad: `/Prüfquelle/${params.id}` };
    case 'entfernt':
      return structuredClone(entfernt);
    case 'herkunft_einstufen':
      HERKUNFT[params.anbieter] = params.stufe;
      for (const x of karten) if (x.anbieter === params.anbieter) Object.assign(x, { stufe: params.stufe, eingestuft: true });
      return { anbieter: params.anbieter, stufe: params.stufe };
    case 'entfernen_vorschau':
      return (params.ids as string[]).map((id) => {
        const x = karten.find((y) => y.id === id)!;
        if (x.lms) return { id, schritte: [], grund: 'Liegt in LM Studio. Erst dort herausnehmen, dann entfernen.' };
        if (x.genutzt) return { id, schritte: [], grund: `Wird von ${x.genutzt} genutzt und bleibt.` };
        const schritte = [{ art: 'zuordnung', text: 'wird nicht mehr abgelegt, die Zeile der Zuordnung wird auskommentiert', pfad: '/Prüfrechner/zuordnung.tsv: Zeile 12', bytes: 0 }];
        if (x.ablage === 'ok') schritte.push({ art: 'ablage', text: 'kommt in den Papierkorb der Ablage', pfad: `/Prüf-NAS/ki-modelle/${id}`, bytes: x.bytes });
        else schritte.push({ art: x.mac ? 'mac' : 'bleibt', text: x.mac ? 'Quelle am Mac kommt über den Finder in den Papierkorb' : 'Quelle bleibt liegen, sie wird nur nicht abgelegt', pfad: `/Prüfquelle/${x.voll}`, bytes: x.bytes });
        return { id, schritte, grund: '' };
      });
    case 'entfernen':
      for (const id of params.ids as string[]) karten.splice(karten.findIndex((y) => y.id === id), 1);
      return { entfernt: ['e2'], bytes: 24e9, mac: [] };
    case 'entfernen_zuruecknehmen':
      return { mac: [] };
    case 'lager_vorschau':
      return k ? vorschau(k, params.art) : { hindernisse: ['Unbekanntes Modell.'] };
    case 'auslagern':
    case 'uebertragen':
    case 'zurueckholen': {
      const v: Vorgang = { id: `v${vorgaenge.length + 1}`, art: method, titel: `${method === 'auslagern' ? 'Auslagern' : method === 'uebertragen' ? 'Ins Hauptlager übertragen' : 'Zurückholen'}: ${zuletzt(k!)}`, zustand: 'wartet', erledigt: 0, gesamt: k!.bytes, begonnen: Date.now() / 1000, beendet: 0, meldung: '', modell: k!.id, schritte: vorschau(k!, method).schritte, schritt: 0, abbrechbar: true, eingereiht: Date.now() / 1000 };
      vorgaenge.unshift(v);
      return structuredClone(v);
    }
    case 'papierkorb_zeigen':
      return { offen: true };
  }
  throw new Error('Unbekannter Befehl.');
}
