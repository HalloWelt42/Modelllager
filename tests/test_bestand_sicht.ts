import test from 'node:test';
import assert from 'node:assert/strict';
import { ablageKlickbar, anteil, auftragVon, balken, dauer, doppeltBytes, groesse, gruppen, istWeg, karteText, lagerArt, lmsZustand, macZustand, mehrfachGruppen, ringbild, sichtbar, zaehler, zeichenTexte } from '../src/lib/bestand/sicht.ts';
import type { Bestand, Gruppe, Karte, Vorgang } from '../src/lib/bestand/typen.ts';

function karte(werte: Partial<Karte>): Karte {
  return {
    id: 'text/a--m', f: 'text', anbieter: 'a', name: 'm', voll: 'm', marken: ['GGUF'], familie: 'm', bytes: 1e9, dateien: 1,
    ablage: 'ok', ort: 'extern', mac: false, lms: false, lmsFaehig: true, herkunft: 'a/m', genutzt: '', quelleDa: true,
    fortschritt: null, lmsForm: '', lmsOrdner: '', vorgemerkt: false, arbeitskopie: false, doppelt: [],
    stufe: 'umwandler', eingestuft: true, grundmodell: '', macBytes: werte.mac ? 1e9 : 0, macOrte: [], ausgelagert: false,
    papierkorb: 0, ausgelagertBytes: 0, bits: 0, kleinere: [], ...werte,
  };
}
const ansicht = { filter: 'alle' as const, fach: '', sort: 'groesse' as const, suche: '' };

test('Größen in deutscher Schreibweise mit passender Einheit', () => {
  assert.equal(groesse(0), '0 B');
  assert.equal(groesse(7.2e9), '7,2 GB');
  assert.equal(groesse(8.18e12), '8,18 TB');
  assert.equal(groesse(463e6), '463 MB');
});
test('Ladedauer über das Netz und Balken bleiben in ihren Grenzen', () => {
  assert.equal(dauer(1e6), 'unter 1 Min.');
  assert.equal(dauer(50e9), '7 Min.');
  assert.equal(balken(1), 0.03);
  assert.equal(balken(1e15), 1);
});
test('LM-Studio-Zustand: an, vorgemerkt, aus', () => {
  assert.equal(lmsZustand(karte({ lms: true })), 'an');
  assert.equal(lmsZustand(karte({ vorgemerkt: true })), 'vorgemerkt');
  assert.equal(lmsZustand(karte({})), 'aus');
});
test('Filter, Fach und Suche wirken zusammen; Größe sortiert absteigend', () => {
  const ks = [karte({ id: '1', bytes: 1, mac: true }), karte({ id: '2', bytes: 5, voll: 'Qwen Coder' }), karte({ id: '3', f: 'bild' })];
  assert.deepEqual(gruppen(ks, ansicht)[0].karten.map((k) => k.id), ['2', '1']);
  assert.equal(sichtbar(ks[0], { ...ansicht, filter: 'mac' }), true);
  assert.equal(sichtbar(ks[1], { ...ansicht, filter: 'mac' }), false);
  assert.equal(sichtbar(ks[1], { ...ansicht, suche: 'qwen cod' }), true);
  assert.equal(sichtbar(ks[2], { ...ansicht, fach: 'text' }), false);
});
test('Doppel in der Ablage zählen je Paar nur einmal', () => {
  const d = { art: 'teile' as const, wo: '', bytes: 10, pruefung: '', dateien: [], mit: 'x', aufloesung: 'zusammenlegen' as const };
  assert.equal(doppeltBytes(karte({ doppelt: [d] })), 5);
  assert.equal(doppeltBytes(karte({ doppelt: [{ ...d, aufloesung: 'verweis' }] })), 10);
});
test('Ring und Zähler aus einem Bestand, auch mit unerreichbarem NAS', () => {
  const b: Bestand = {
    stand: 0, ablage_erreichbar: true, hinweise: [],
    lauf: { laufend: '', eintraege: 2, abgelegt: 1, wartet: 1, fehler: 0, bytes_offen: 0 },
    karten: [karte({ bytes: 3e12 }), karte({ id: 'w', ablage: 'wartet', bytes: 1e12, mac: true })],
    belegung: [
      { name: 'NAS', art: 'nas', gesamt: 60e12, belegt: 5e12, ablage: true, erreichbar: true },
      { name: 'Mac', art: 'mac', gesamt: 2e12, belegt: 1.5e12, ablage: false, erreichbar: true },
      { name: 'SSD', art: 'nas', gesamt: 0, belegt: 0, ablage: false, erreichbar: false },
    ],
  };
  const r = ringbild(b);
  assert.equal(r.ringe.length, 3);
  assert.ok(r.boegen.some((x) => x.art === 'geplant'));
  assert.ok(r.boegen.some((x) => x.id === 'ring0-rest'));
  assert.match(r.ringe[2].text, /nicht erreichbar/);
  const z = zaehler(b);
  assert.equal(z.ablage.anteil, 0.75);
  assert.equal(z.mac.voll, 0.75);
});
test('Etikett maskiert Namen und nennt die Orte am Mac mit ihrer Größe (KI-47)', () => {
  const k = karte({ voll: '<b>x</b>', mac: true, lms: true, lmsForm: 'kopie',
    macOrte: [{ pfad: '/Users/nutzer/.lmstudio/models/a/m', art: 'lmstudio', wer: 'LM Studio', form: 'kopie', bytesMac: 2e9, bytesLager: 0, dateien: 3 }] });
  const t = karteText([k], k);
  assert.ok(t.includes('&lt;b&gt;x&lt;/b&gt;'));
  assert.match(t, /2,0 GB<\/b> am Mac: <code>~\/\.lmstudio\/models\/a\/m<\/code>, genutzt von <b>LM Studio<\/b>/);
  assert.match(t, /eigene Kopie am Mac/);
});

test('Mehrfach: Gruppen je Grundmodell, Wahl des Nutzers vor dem Vorschlag, Etikett mit Herkunft (KI-49)', () => {
  const a = karte({ id: 'text/u--k', grundmodell: 'text|k', bytes: 9e9 });
  const b = karte({ id: 'text/d--k', anbieter: 'd', stufe: 'dritte', eingestuft: false, grundmodell: 'text|k', bytes: 8e9 });
  const c = karte({ id: 'text/x--y' });
  const g: Gruppe = { schluessel: 'text|k', f: 'text', name: 'K', hersteller: '', original: '', originalDa: false,
    originalFehlt: false, bekannt: false, ids: [a.id, b.id], bytes: 17e9, spart: 8e9,
    vorschlag: { [a.id]: { weg: false, grund: 'beste Fassung dieser Art' }, [b.id]: { weg: true, grund: 'unbekannter Dritter, u liegt schon da' } } };
  const bestand = { karten: [a, b, c], grundmodelle: [g] } as unknown as Bestand;
  const m = mehrfachGruppen(bestand, { ...ansicht, filter: 'mehrfach' });
  assert.equal(m.length, 1);
  assert.deepEqual(m[0].karten.map((k) => k.id), [a.id, b.id]);
  assert.equal(istWeg(g, b.id), true);
  assert.equal(istWeg(g, b.id, { [b.id]: false }), false);
  assert.equal(sichtbar(c, { ...ansicht, filter: 'mehrfach' }), false);
  const t = karteText([a, b, c], b, [g]);
  assert.match(t, /Unbekannter Dritter<\/b>, noch nicht eingestuft/);
  assert.match(t, /Vorschlag: <b>entbehrlich<\/b>/);
});

test('Jedes Zeichen der Karte erklärt sich und sagt, was der Klick tut (KI-49)', () => {
  const t = zeichenTexte(karte({ ablage: 'wartet', mac: true, ort: 'ssd', eingestuft: false, stufe: 'dritte' }));
  assert.match(t.herkunft, /Noch nicht eingestuft/);
  assert.match(t.herkunft, /Klick: in der Herkunft einstufen/);
  assert.match(t.groesse, /Gestreifter Balken: noch nicht fertig abgelegt/);
  assert.match(t.mac, /Klick: ins Hauptlager übertragen, auslagern danach/);
  assert.match(t.lms, /Klick: freischalten/);
  assert.doesNotMatch(t.doppel, /Klick/);
  assert.match(zeichenTexte(karte({ ablage: 'ok' })).groesse, /Glatter Balken: im Hauptlager abgelegt und geprüft/);
  assert.match(zeichenTexte(karte({ lmsFaehig: false })).lms, /lädt diese Art Modell nicht/);
});

test('Mac-Leuchte (KI-47): an, hohl, läuft, aus und was ein Klick öffnet', () => {
  const amMac = karte({ mac: true, ablage: 'ok' });
  const nurLager = karte({ ablage: 'ok' });
  const nirgends = karte({ ablage: 'wartet', ort: 'extern' });
  const v = { id: 'v', modell: amMac.id, zustand: 'laeuft', schritte: ['a', 'b'], schritt: 1, erledigt: 5, gesamt: 10,
    titel: 'Auslagern: m', begonnen: 0, beendet: 0, meldung: '', abbrechbar: true, eingereiht: 0, art: 'auslagern' } as Vorgang;
  assert.equal(macZustand(amMac), 'an');
  assert.equal(macZustand(nurLager), 'hohl');
  assert.equal(macZustand(nirgends), 'aus');
  assert.equal(macZustand(amMac, auftragVon([v], amMac)), 'laeuft');
  assert.equal(auftragVon([{ ...v, zustand: 'fertig' }], amMac), undefined);
  assert.equal(anteil(v), 0.75);
  assert.equal(lagerArt(amMac), 'auslagern');
  assert.equal(lagerArt(karte({ mac: true, ablage: 'nein' })), 'uebertragen');
  assert.equal(lagerArt(nurLager), 'zurueckholen');
  assert.match(zeichenTexte(amMac).mac, /Klick: Folgenvorschau zum Auslagern/);
  assert.match(zeichenTexte(nurLager).mac, /Nur im Hauptlager.*Klick: Vorschau zum Zurückholen/);
  assert.match(zeichenTexte(nurLager, undefined, '', undefined, false).mac, /nicht eingehängt/);
  assert.doesNotMatch(zeichenTexte(nirgends).mac, /Klick/);
});

test('Stecker einer eigenen Kopie verspricht kein Löschen, sondern Auslagern ohne Links (Bedienlogik)', () => {
  assert.match(zeichenTexte(karte({ lms: true, lmsForm: 'kopie', mac: true })).lms, /auslagern ohne Links/);
  assert.match(zeichenTexte(karte({ lms: true, lmsForm: 'kopie', mac: true, ablage: 'nein' })).lms, /erst ins Hauptlager übertragen/);
  assert.match(zeichenTexte(karte({ lms: true, lmsForm: 'verweis' })).lms, /nur die Links gehen/);
  assert.match(zeichenTexte(karte({ ablage: 'wartet' })).lms, /vormerken/);
});

test('Ablage-Leuchte öffnet die Aufträge nur, wo der Ablage-Lauf das Modell zeigt', () => {
  assert.equal(ablageKlickbar(karte({ ablage: 'ok' })), false);
  assert.equal(ablageKlickbar(karte({ ablage: 'laeuft' })), true);
  assert.doesNotMatch(zeichenTexte(karte({ ablage: 'ok' })).ablage, /Klick/);
});

test('Filter Ausgelagert und 16 Bit, Zähler mit frei gewordenem Platz, Papierkorb und Doppel je Prüfsumme', () => {
  const gross = karte({ id: 'sprechen/m--tts-bf16', bits: 16, kleinere: ['sprechen/m--tts-8bit'], marken: ['MLX', 'bf16'] });
  const aus = karte({ id: 'bild/q--edit', ausgelagert: true, ausgelagertBytes: 58e9, papierkorb: 58e9, ablage: 'ok' });
  assert.equal(sichtbar(gross, { ...ansicht, filter: '16bit' }), true);
  assert.equal(sichtbar(aus, { ...ansicht, filter: '16bit' }), false);
  assert.equal(sichtbar(aus, { ...ansicht, filter: 'ausgelagert' }), true);
  const b = { karten: [gross, aus, karte({ id: 'x', mac: true, macBytes: 3e9 })], belegung: [], doppeltFrei: 21e9 } as unknown as Bestand;
  const z = zaehler(b);
  assert.equal(z.ausgelagert.bytes, 58e9);
  assert.equal(z.papierkorb.bytes, 58e9);
  assert.equal(z.mac.bytes, 3e9);
  assert.equal(z.doppelt.frei, 21e9);
});
