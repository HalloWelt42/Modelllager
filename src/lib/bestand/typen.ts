// Felder genau wie im Worker (worker/bestand/modell.py).
export type Ablage =
  'ok' | 'laeuft' | 'wartet' | 'fehler' | 'nein' | 'leer' | 'fehlt';
export type Ort = 'ssd' | 'mac' | 'sd' | 'extern' | 'lmstudio' | 'ablage';

export type Doppel = {
  art: 'gleich' | 'teile';
  wo: string;
  bytes: number;
  pruefung: string;
  dateien: string[];
  mit: string;
  aufloesung: '' | 'verweis' | 'zusammenlegen';
};

export type Karte = {
  id: string;
  f: string;
  anbieter: string;
  name: string;
  voll: string;
  marken: string[];
  familie: string;
  bytes: number;
  dateien: number;
  ablage: Ablage;
  ort: Ort;
  mac: boolean;
  lms: boolean;
  lmsFaehig: boolean;
  herkunft: string;
  genutzt: string;
  quelleDa: boolean;
  fortschritt: number | null;
  lmsForm: '' | 'verweis' | 'kopie' | 'gemischt';
  lmsOrdner: string;
  vorgemerkt: boolean;
  arbeitskopie: boolean;
  doppelt: Doppel[];
  // KI-49: aus der Wissensbibliothek, beim Abruf berechnet
  stufe: Stufe;
  eingestuft: boolean;
  grundmodell: string; // Schlüssel der Gruppe, leer bei nur einer Fassung
  // KI-47 Auslagern
  macBytes: number; // echte Bytes am Mac über alle Orte (Links zählen nicht)
  macOrte: MacOrt[];
  ausgelagert: boolean; // lag am Mac, liegt jetzt nur im Hauptlager
  papierkorb: number; // Bytes ausgelagerter Kopien, die noch im Papierkorb liegen
  ausgelagertBytes: number; // Platz, den das Auslagern frei gemacht hat
  bits: number; // Stufe in Bit (bf16 16, 8bit 8), 0 ohne Angabe
  kleinere: string[]; // Ids kleinerer Stufen desselben Grundmodells (nur ab 16 Bit)
};

export type MacOrt = {
  pfad: string;
  art: 'hf' | 'ordner' | 'datei' | 'lmstudio';
  wer: string;
  form: 'kopie' | 'links' | 'gemischt' | 'fehlt';
  bytesMac: number;
  bytesLager: number;
  dateien: number;
};

export type LagerArt = 'auslagern' | 'uebertragen' | 'zurueckholen';

export type LagerVorschau = {
  id: string;
  lager: string;
  hindernisse: string[];
  schritte: string[];
  bytes: number;
  // Auslagern
  orte?: {
    pfad: string;
    art: string;
    wer: string;
    form: string;
    bytes: number;
    dateien: number;
    gemeinsam: number;
    geteilt: number;
  }[];
  // Übertragen und Zurückholen
  pfad?: string;
  wer?: string;
  dateien?: number;
  frei?: number;
  // Zurückholen
  art?: string;
  alt?: boolean;
  links?: boolean;
  reserve?: number;
};

export type Stufe = 'hersteller' | 'umwandler' | 'dritte' | 'eigen';

export type Gruppe = {
  schluessel: string;
  f: string;
  name: string;
  hersteller: string;
  original: string;
  originalDa: boolean;
  originalFehlt: boolean;
  bekannt: boolean;
  ids: string[];
  bytes: number;
  spart: number;
  vorschlag: Record<string, { weg: boolean; grund: string }>;
};

export type EntfernenSchritt = {
  art: 'ablage' | 'zuordnung' | 'mac' | 'bleibt';
  text: string;
  pfad: string;
  bytes: number;
};

export type EntfernenVorschau = {
  id: string;
  schritte: EntfernenSchritt[];
  grund: string;
}[];

export type Entfernt = {
  eintrag: string;
  id: string;
  name: string;
  bytes: number;
  zeit: number;
  papierkorb: string;
  mac: string[];
  zuordnung: { zeile: string; zeichen: string; nr: number }[];
};

export type Ringteil = {
  name: string;
  art: 'nas' | 'mac';
  gesamt: number;
  belegt: number;
  ablage: boolean;
  erreichbar: boolean;
};

export type Lauf = {
  laufend: string;
  eintraege: number;
  abgelegt: number;
  wartet: number;
  fehler: number;
  bytes_offen: number;
};

export type Bestand = {
  stand: number;
  karten: Karte[];
  belegung: Ringteil[];
  lauf: Lauf;
  ablage_erreichbar: boolean;
  lager_stand?: number; // Hauptlager nicht eingehängt: Zeit des gezeigten Stands
  hinweise: string[];
  grundmodelle: Gruppe[];
  doppeltFrei: number; // je Prüfsumme gezählt
};

export type BestandAntwort = {
  daten: Bestand | null;
  erfassung: boolean;
  fehler: string;
  orte: string;
};

export type Katalog = {
  neu_ungelesen: number;
  zuletzt_geprueft: number;
  eintraege: KatalogEintrag[];
};

export type KatalogEintrag = {
  repo: string;
  format: string;
  parameter: number;
  kategorie: string;
  stufe: Stufe;
  eingestuft: boolean;
  schonDa: number;
  grundmodell: string;
  selbstUmwandelbar: boolean;
  originalFehlt: boolean;
};

export type Vorgang = {
  id: string;
  art: 'verweis' | 'zusammenlegen' | LagerArt;
  titel: string;
  zustand: 'wartet' | 'laeuft' | 'fertig' | 'fehler' | 'abgebrochen';
  erledigt: number; // Bytes des laufenden Schritts
  gesamt: number;
  begonnen: number;
  beendet: number;
  meldung: string;
  modell: string; // Karte, an der der Auftrag arbeitet
  schritte: string[];
  schritt: number;
  abbrechbar: boolean;
  eingereiht: number;
};

export type DoppelVorschau = {
  ablage: string;
  lmstudio: string;
  ersetzbar: boolean;
  grund: string;
  dateien?: { name: string; bytes: number }[];
  zusammenlegen: { mit: string; dateien: number; grund: string }[];
};
