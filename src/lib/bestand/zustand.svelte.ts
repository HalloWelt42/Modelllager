// Zustand der App: Bestand vom Worker, Katalog, Vorgänge. Eine Stelle für alle Abrufe und Befehle.
import { request } from '../api';
import type {
  BestandAntwort,
  Bestand,
  DoppelVorschau,
  Entfernt,
  EntfernenVorschau,
  Gruppe,
  Karte,
  Katalog,
  LagerArt,
  LagerVorschau,
  Stufe,
  Vorgang,
} from './typen.ts';
import { groesse, offen } from './sicht.ts';

type Meldung = {
  zeichen: string;
  text: string;
  rueckgaengig?: () => void;
  fehler?: boolean;
};

class Zustand {
  daten = $state<Bestand | null>(null);
  erfassung = $state(false);
  fehler = $state('');
  orte = $state('');
  katalog = $state<Katalog | null>(null);
  vorgaenge = $state<Vorgang[]>([]);
  entfernt = $state<Entfernt[]>([]);
  // Wahl des Nutzers im Aufräumen (id -> weg), gegen den Vorschlag umgestellt
  wahl = $state<Record<string, boolean>>({});
  meldung = $state<Meldung | null>(null);
  #uhr = 0;
  #meldungUhr = 0;

  get laufenderVorgang() {
    return this.vorgaenge.find((v) => v.zustand === 'laeuft');
  }

  // Zahl am Reiter Aufträge: laufende und wartende Aufträge, dazu der Ablage-Lauf, wenn er gerade kopiert
  get offeneAuftraege() {
    return (
      this.vorgaenge.filter(offen).length +
      (this.daten?.karten.some((k) => k.ablage === 'laeuft') ? 1 : 0)
    );
  }

  get lagerDa() {
    return !!this.daten?.ablage_erreichbar;
  }

  async starten() {
    await this.abrufen();
    this.katalogLaden();
  }

  // Häufig abrufen, solange etwas läuft; sonst ruhig (Datenfrische je Bereich)
  #planen() {
    clearTimeout(this.#uhr);
    const schnell = this.erfassung || this.vorgaenge.some(offen);
    this.#uhr = window.setTimeout(() => this.abrufen(), schnell ? 1500 : 60000);
  }

  async abrufen() {
    try {
      const [b, v, e] = await Promise.all([
        request<BestandAntwort>('bestand'),
        request<Vorgang[]>('vorgaenge'),
        request<Entfernt[]>('entfernt'),
      ]);
      this.entfernt = e;
      if (b.daten) this.daten = b.daten;
      this.erfassung = b.erfassung;
      this.fehler = b.fehler;
      this.orte = b.orte;
      this.#beendeteMelden(v);
      this.vorgaenge = v;
    } catch (e) {
      this.fehler = String((e as Error).message ?? e);
    }
    this.#planen();
  }

  // Ein Auftrag, der seit dem letzten Abruf fertig wurde oder scheiterte, meldet sein Ergebnis
  #beendeteMelden(neu: Vorgang[]) {
    const vorher = new Map(this.vorgaenge.map((v) => [v.id, v.zustand]));
    for (const v of neu) {
      const war = vorher.get(v.id);
      if (!war || !offen({ zustand: war } as Vorgang) || offen(v)) continue;
      if (v.zustand === 'fertig')
        this.melden('fa-check', `${v.titel}: ${v.meldung}`);
      else if (v.zustand === 'fehler')
        this.melden(
          'fa-triangle-exclamation',
          `${v.titel}: ${v.meldung}`,
          undefined,
          true,
        );
    }
  }

  async neuErfassen() {
    this.erfassung = true;
    await request('bestand_erfassen');
    this.#planen();
  }

  async katalogLaden() {
    try {
      this.katalog = await request<Katalog>('katalog');
    } catch {
      this.katalog = null;
    }
  }

  melden(
    zeichen: string,
    text: string,
    rueckgaengig?: () => void,
    fehler = false,
  ) {
    this.meldung = { zeichen, text, rueckgaengig, fehler };
    clearTimeout(this.#meldungUhr);
    if (fehler) return; // ein Fehler bleibt stehen, bis er weggeklickt wird
    this.#meldungUhr = window.setTimeout(
      () => (this.meldung = null),
      rueckgaengig ? 6000 : 4200,
    );
  }

  #setzen(id: string, werte: Partial<Karte>) {
    const k = this.daten?.karten.find((x) => x.id === id);
    if (k) Object.assign(k, werte);
  }

  // Klick auf die Karte: für LM Studio freischalten oder herausnehmen, ohne Rückfrage, mit Rückgängig
  async schalten(k: Karte, an: boolean, rueckgaengig = true) {
    try {
      const r = await request<{
        zustand: string;
        quelle?: string;
        ordner?: string;
      }>('lms_schalten', { id: k.id, an });
      if (r.zustand === 'vorgemerkt') this.#setzen(k.id, { vorgemerkt: true });
      else if (r.zustand === 'an')
        this.#setzen(k.id, {
          lms: true,
          lmsForm: 'verweis',
          vorgemerkt: false,
        });
      else this.#setzen(k.id, { lms: false, lmsForm: '', vorgemerkt: false });
      const zurueck = rueckgaengig
        ? () => this.schalten(k, !an, false)
        : undefined;
      if (r.zustand === 'vorgemerkt')
        this.melden(
          'fa-clock',
          `${k.name}: vorgemerkt, die Links entstehen, sobald es im Hauptlager liegt`,
          zurueck,
        );
      else if (r.zustand === 'an')
        this.melden(
          'fa-plug-circle-check',
          r.quelle === 'mac'
            ? `${k.name}: in LM Studio, lädt von der Kopie am Mac`
            : `${k.name}: in LM Studio, Links aufs Hauptlager`,
          zurueck,
        );
      else
        this.melden(
          'fa-plug-circle-minus',
          `${k.name}: aus LM Studio genommen, die Dateien bleiben`,
          zurueck,
        );
    } catch (e) {
      this.melden(
        'fa-shield-halved',
        String((e as Error).message ?? e),
        undefined,
        true,
      );
    }
    this.#planen();
  }

  doppelVorschau(id: string) {
    return request<DoppelVorschau>('doppel_vorschau', { id });
  }

  async arbeitskopie(k: Karte) {
    await request('arbeitskopie_behalten', { id: k.id, an: true });
    this.#setzen(k.id, {
      arbeitskopie: true,
      doppelt: k.doppelt.filter((d) => d.aufloesung !== 'verweis'),
    });
    this.melden(
      'fa-laptop',
      `${k.name}: als Arbeitskopie geführt`,
      async () => {
        await request('arbeitskopie_behalten', { id: k.id, an: false });
        this.neuErfassen();
      },
    );
  }

  async ersetzen(k: Karte) {
    try {
      await request('durch_verweis_ersetzen', { id: k.id });
      this.melden(
        'fa-arrows-rotate',
        `${k.name}: wird geprüft und ersetzt, Fortschritt unter Aufträge`,
      );
    } catch (e) {
      this.melden(
        'fa-shield-halved',
        String((e as Error).message ?? e),
        undefined,
        true,
      );
    }
    await this.abrufen();
  }

  async zusammenlegen(k: Karte, mit: string) {
    try {
      await request('zusammenlegen', { id: k.id, mit });
      this.melden(
        'fa-arrows-rotate',
        `${k.name}: gleiche Dateien werden zusammengelegt, Fortschritt unter Aufträge`,
      );
    } catch (e) {
      this.melden(
        'fa-shield-halved',
        String((e as Error).message ?? e),
        undefined,
        true,
      );
    }
    await this.abrufen();
  }

  async vorgangAbbrechen(id: string) {
    await request('vorgang_abbrechen', { id });
    await this.abrufen();
  }

  async papierkorbZeigen() {
    await request('papierkorb_zeigen');
  }

  // ── Hauptlager: Auslagern, Übertragen, Zurückholen (KI-47) ──
  lagerVorschau(id: string, art: LagerArt) {
    return request<LagerVorschau>('lager_vorschau', { id, art });
  }

  // Erst nach der Folgenvorschau und dem langen Drücken; der Auftrag prüft selbst noch einmal alles
  async lagerStarten(
    k: Karte,
    art: LagerArt,
    wahl: { entfernen?: string; links?: boolean } = {},
  ) {
    try {
      const params: Record<string, unknown> = { id: k.id };
      if (art === 'auslagern') Object.assign(params, wahl);
      const v = await request<Vorgang>(art, params);
      this.vorgaenge = [v, ...this.vorgaenge];
      this.melden(
        'fa-list-check',
        `${v.titel}: ${v.zustand === 'laeuft' ? 'Auftrag läuft' : 'Auftrag eingereiht'}`,
      );
    } catch (e) {
      this.melden(
        'fa-shield-halved',
        String((e as Error).message ?? e),
        undefined,
        true,
      );
    }
    await this.abrufen();
  }

  // ── Mehrfach vorhanden (KI-49) ──
  async imFinderZeigen(k: Karte) {
    try {
      await request('im_finder_zeigen', { id: k.id });
    } catch (e) {
      this.melden(
        'fa-shield-halved',
        String((e as Error).message ?? e),
        undefined,
        true,
      );
    }
  }

  async einstufen(anbieter: string, stufe: Stufe) {
    try {
      await request('herkunft_einstufen', { anbieter, stufe });
      await Promise.all([this.abrufen(), this.katalogLaden()]);
    } catch (e) {
      this.melden(
        'fa-shield-halved',
        String((e as Error).message ?? e),
        undefined,
        true,
      );
    }
  }

  entfernenVorschau(ids: string[]) {
    return request<EntfernenVorschau>('entfernen_vorschau', { ids });
  }

  // Erst nach der Folgenvorschau und dem Klick auf den roten Knopf
  async entfernen(g: Gruppe, ids: string[]) {
    try {
      const r = await request<{
        entfernt: string[];
        bytes: number;
        mac: string[];
      }>('entfernen', { ids });
      for (const id of ids) delete this.wahl[id];
      this.melden(
        'fa-trash-can',
        `${g.name}: ${ids.length} ${ids.length === 1 ? 'Fassung' : 'Fassungen'} entfernt, ${groesse(r.bytes)} weniger`,
        () => this.zuruecknehmen(r.entfernt),
      );
    } catch (e) {
      this.melden(
        'fa-shield-halved',
        String((e as Error).message ?? e),
        undefined,
        true,
      );
    }
    await this.abrufen();
  }

  async zuruecknehmen(eintraege: string[]) {
    try {
      const r = await request<{ mac: string[] }>('entfernen_zuruecknehmen', {
        eintraege,
      });
      this.melden(
        'fa-rotate-left',
        r.mac.length
          ? 'Zurückgenommen. Die Quelle am Mac liegt im Papierkorb, dort im Finder zurücklegen.'
          : 'Zurückgenommen, die Fassung ist wieder im Bestand.',
      );
    } catch (e) {
      this.melden(
        'fa-shield-halved',
        String((e as Error).message ?? e),
        undefined,
        true,
      );
    }
    await this.abrufen();
  }
}

export const zustand = new Zustand();
