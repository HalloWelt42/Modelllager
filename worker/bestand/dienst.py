"""Befehle des Bestands für den App-Kern. Die Erfassung läuft im Hintergrund; der letzte Stand ist sofort da."""
import threading
from pathlib import Path
import time
from dataclasses import asdict

from . import ablage, befehle, erfassung, mehrfach, orte as orte_modul, quellen, schalter, verlagern, wissen as wissen_modul
from .entscheidungen import Entscheidungen
from .vorgaenge import Vorgaenge

STAND = 'bestand_stand'
ENTFERNT = 'bestand_entfernt'
BEFEHLE = ('bestand', 'bestand_erfassen', 'lms_schalten', 'doppel_vorschau', 'arbeitskopie_behalten',
           'durch_verweis_ersetzen', 'zusammenlegen', 'vorgaenge', 'vorgang_abbrechen',
           'herkunft_einstufen', 'entfernen_vorschau', 'entfernen', 'entfernt', 'entfernen_zuruecknehmen',
           'im_finder_zeigen', 'lager_vorschau', 'auslagern', 'uebertragen', 'zurueckholen', 'papierkorb_zeigen')
ALTER = 600   # Sekunden, nach denen ein gespeicherter Stand beim Abruf neu erfasst wird


class BestandDienst:
    def init_bestand(self, ordner):
        self.orte = orte_modul.lesen(ordner)
        self.wissen = wissen_modul.lesen(ordner)
        self.entscheidungen = Entscheidungen(self.store)
        self.vorgaenge_liste = Vorgaenge(self.store, beendet=lambda _v: self.bestand_erfassen())
        self.erfassung_lock = threading.Lock()
        self.erfassung_laeuft = False
        self.erfassung_nochmal = False      # während einer Erfassung angefordert: danach noch einmal
        self.erfassung_fehler = ''

    # ── Lesen ──
    def bestand(self):
        stand = self.store.all(STAND)
        daten = stand[0]['daten'] if stand else None
        if not daten or time.time() - daten['stand'] > ALTER:
            self.bestand_erfassen()
        return {'daten': mehrfach.anreichern(daten, self.wissen) if daten else None, 'erfassung': self.erfassung_laeuft, 'fehler': self.erfassung_fehler,
                'orte': str(self.orte.datei or '')}

    def bestand_erfassen(self):
        with self.erfassung_lock:
            if self.erfassung_laeuft:
                self.erfassung_nochmal = True
                return {'erfassung': True}
            self.erfassung_laeuft = True
        threading.Thread(target=self._erfassen, daemon=True).start()
        return {'erfassung': True}

    def _erfassen(self):
        while True:
            try:
                b = erfassung.erfassen(self.orte, self.entscheidungen)
                self._vorgemerkte_freischalten(b)
                self.store.put(STAND, {'id': 'letzter', 'daten': self._mit_letztem_lager(b.als_dict())})
                self.erfassung_fehler = ''
            except Exception as e:   # noqa: BLE001 - die Oberfläche zeigt den Grund, der letzte Stand bleibt
                self.erfassung_fehler = f'Erfassung fehlgeschlagen: {e}'[:400]
            with self.erfassung_lock:
                if not self.erfassung_nochmal:
                    self.erfassung_laeuft = False
                    return
                self.erfassung_nochmal = False

    def _mit_letztem_lager(self, neu):
        """Ist das Hauptlager nicht eingehängt, bliebe von seinen Modellen nichts übrig. Dann bleibt der letzte Stand
        mit erreichbarem Hauptlager stehen, als solcher gekennzeichnet; Aktionen am Hauptlager sperrt die Oberfläche."""
        if neu.get('ablage_erreichbar'):
            return neu
        stand = self.store.all(STAND)
        alt = stand[0]['daten'] if stand else None
        if not alt or not (alt.get('ablage_erreichbar') or alt.get('lager_stand')):
            return neu
        zeit = time.strftime('%d.%m.%Y %H:%M', time.localtime(alt.get('lager_stand') or alt['stand']))
        return {**alt, 'ablage_erreichbar': False, 'lager_stand': alt.get('lager_stand') or alt['stand'],
                'stand': neu['stand'], 'hinweise': [f'Das Hauptlager ist nicht eingehängt. Gezeigt wird der Stand vom {zeit}.']}

    def _vorgemerkte_freischalten(self, b):
        """Vorgemerktes kommt nach LM Studio, sobald es abgelegt ist oder am Mac liegt."""
        for k in b.karten:
            if k.vorgemerkt and not k.lms and k.ablage == 'ok':
                try:
                    an = schalter.freischalten(self.orte, k.id, k.herkunft, k.f)['zustand'] == 'an'
                except (OSError, ValueError) as e:   # eine gescheiterte Vormerkung hält die Erfassung nicht auf
                    b.hinweise.append(f'{k.name}: Freischalten für LM Studio gescheitert ({e}).')
                    continue
                if an:
                    self.entscheidungen.vormerken(k.id, False)
                    k.vorgemerkt, k.lms, k.lmsForm = False, True, 'verweis'

    def _karte(self, id):
        stand = self.store.all(STAND)
        karte = next((k for k in (stand[0]['daten']['karten'] if stand else []) if k['id'] == id), None)
        if not karte:
            raise ValueError('Das Modell ist im Bestand nicht bekannt. Bitte neu erfassen.')
        return karte

    def _karte_setzen(self, id, **werte):
        """Gespeicherten Stand sofort nachziehen, damit die Oberfläche nicht auf die nächste Erfassung warten muss."""
        stand = self.store.all(STAND)
        if stand:
            for k in stand[0]['daten']['karten']:
                if k['id'] == id:
                    k.update(werte)
            self.store.put(STAND, stand[0])

    # ── LM Studio ──
    def lms_schalten(self, id, an):
        k = self._karte(id)
        if an:
            if k['lms']:
                return {'zustand': 'an'}
            ergebnis = schalter.freischalten(self.orte, id, k['herkunft'], k['f'])
            if ergebnis['zustand'] == 'vorgemerkt':
                self.entscheidungen.vormerken(id, True)
                self._karte_setzen(id, vorgemerkt=True)
            else:
                self._karte_setzen(id, lms=True, lmsForm='verweis', vorgemerkt=False,
                                   lmsOrdner=ergebnis['ordner'].removeprefix(str(self.orte.lmstudio) + '/'))
            self.bestand_erfassen()
            return ergebnis
        if k['vorgemerkt'] and not k['lms']:
            self.entscheidungen.vormerken(id, False)
            self._karte_setzen(id, vorgemerkt=False)
            return {'zustand': 'aus'}
        if k['ablage'] == 'nein':
            raise ValueError('Das Modell liegt nur in LM Studio. Herausnehmen geht erst, wenn es abgelegt ist.')
        ergebnis = schalter.herausnehmen(self.orte, k['lmsOrdner'])
        self._karte_setzen(id, lms=False, lmsForm='', lmsOrdner='')
        self.bestand_erfassen()
        return ergebnis

    # ── Doppel ──
    def doppel_vorschau(self, id):
        """Folgenvorschau mit echten Pfaden, bevor etwas verändert wird."""
        k = self._karte(id)
        vorschau = {'ablage': str(self.orte.ablage / id), 'lmstudio': '', 'ersetzbar': False, 'grund': '',
                    'zusammenlegen': []}
        if k['lmsOrdner']:
            vorschau['lmstudio'] = str(self.orte.lmstudio / k['lmsOrdner'])
            try:
                _a, _o, _s, echte = schalter.ersetzen_vorpruefung(self.orte, id, k['lmsOrdner'])
                vorschau['ersetzbar'] = True
                vorschau['dateien'] = [{'name': d.rel, 'bytes': d.bytes} for d in echte]
            except ValueError as e:
                vorschau['grund'] = str(e)
        for d in k['doppelt']:
            if d.get('aufloesung') == 'zusammenlegen':
                try:
                    plan = schalter.zusammenlegen_plan(self.orte, id, d['mit'])
                    vorschau['zusammenlegen'].append({'mit': d['mit'], 'dateien': len(plan), 'grund': ''})
                except ValueError as e:
                    vorschau['zusammenlegen'].append({'mit': d['mit'], 'dateien': 0, 'grund': str(e)})
        return vorschau

    def arbeitskopie_behalten(self, id, an=True):
        self.entscheidungen.arbeitskopie_setzen(id, an)
        self.bestand_erfassen()
        return {'arbeitskopie': an}

    def durch_verweis_ersetzen(self, id):
        k = self._karte(id)
        _a, _o, _s, echte = schalter.ersetzen_vorpruefung(self.orte, id, k['lmsOrdner'])
        self.entscheidungen.arbeitskopie_setzen(id, False)
        return self.vorgaenge_liste.starten(
            'verweis', f'{k["name"]}: Kopie in LM Studio durch Verweise ersetzen', sum(d.bytes for d in echte),
            lambda schritt: schalter.durch_verweis_ersetzen(self.orte, id, k['lmsOrdner'], schritt))

    def zusammenlegen(self, id, mit):
        k = self._karte(id)
        plan = schalter.zusammenlegen_plan(self.orte, id, mit)

        def arbeit(schritt):
            meldung = schalter.zusammenlegen(self.orte, id, mit, schritt)
            self.entscheidungen.zusammenlegen_merken(id, mit)
            return meldung
        gesamt = sum(ablage.groesse(self.orte.ablage, mit, p) for p, _q, _h in plan)
        return self.vorgaenge_liste.starten('zusammenlegen', f'{k["name"]}: gleiche Dateien in der Ablage zusammenlegen',
                                            gesamt, arbeit)

    def vorgaenge(self):
        return self.vorgaenge_liste.liste()

    def vorgang_abbrechen(self, id):
        self.vorgaenge_liste.abbrechen(id)
        return {'abbruch': True}

    # ── Mehrfach vorhanden (KI-49) ──
    def _karten(self):
        stand = self.store.all(STAND)
        return stand[0]['daten']['karten'] if stand else []

    def herkunft_einstufen(self, anbieter, stufe):
        self.wissen = wissen_modul.einstufen(self.wissen, anbieter, stufe)
        return {'anbieter': anbieter, 'stufe': stufe}

    def entfernen_vorschau(self, ids):
        """Folgenvorschau je Fassung mit echten Pfaden; was bleiben muss, kommt mit Grund zurück."""
        ergebnis = []
        for id in ids:
            try:
                schritte = schalter.entfernen_plan(self.orte, self._karte(id))
                ergebnis.append({'id': id, 'schritte': [asdict(s) for s in schritte], 'grund': ''})
            except ValueError as e:
                ergebnis.append({'id': id, 'schritte': [], 'grund': str(e)})
        return ergebnis

    def entfernen(self, ids):
        """Nach der Bestätigung: Fassung für Fassung; bei einem Fehler bleibt der Rest unverändert."""
        erledigt = []
        for id in ids:
            eid = f'{int(time.time() * 1000)}-{id}'
            r = schalter.entfernen(self.orte, self._karte(id),
                                   merken=lambda r, eid=eid: self.store.put(ENTFERNT, {'id': eid, 'ruecknahme': r}))
            eintrag = {'id': eid, 'ruecknahme': r}
            self.store.put(ENTFERNT, eintrag)
            erledigt.append(eintrag)
            self._karte_entfernen(id)
        self.bestand_erfassen()
        return {'entfernt': [e['id'] for e in erledigt], 'bytes': sum(e['ruecknahme']['bytes'] for e in erledigt),
                'mac': [p for e in erledigt for p in e['ruecknahme']['mac']]}

    def _karte_entfernen(self, id):
        stand = self.store.all(STAND)
        if stand:
            stand[0]['daten']['karten'] = [k for k in stand[0]['daten']['karten'] if k['id'] != id]
            self.store.put(STAND, stand[0])

    def entfernt(self):
        """Zuletzt entfernte Fassungen, zum Zurücknehmen (Schublade Downloads)."""
        return [{'eintrag': e['id'], **e['ruecknahme']}
                for e in sorted(self.store.all(ENTFERNT), key=lambda e: -e['ruecknahme']['zeit'])[:30]]

    def entfernen_zuruecknehmen(self, eintraege):
        ergebnis = {'mac': []}
        for e in eintraege:
            r = self.store.get(ENTFERNT, e)['ruecknahme']
            ergebnis['mac'] += schalter.zuruecknehmen(self.orte, r)['mac']
            self.store.remove(ENTFERNT, e)
        self.bestand_erfassen()
        return ergebnis

    # ── Hauptlager: Auslagern, Übertragen, Zurückholen (KI-47) ──
    VORSCHAU = {'auslagern': verlagern.auslagern_vorschau, 'uebertragen': verlagern.uebertragen_vorschau,
                'zurueckholen': verlagern.holen_vorschau}

    def lager_vorschau(self, id, art):
        """Folgenvorschau mit echten Pfaden, Platz und Hindernissen. Ändert nichts."""
        if art not in self.VORSCHAU:
            raise ValueError('Unbekannte Art der Vorschau.')
        return {**self.VORSCHAU[art](self.orte, self._karte(id)), 'schritte': verlagern.schritte(art)}

    def _lager_auftrag(self, art, id, titel, gesamt, arbeit, links=True):
        k = self._karte(id)
        return self.vorgaenge_liste.starten(art, f'{titel}: {k["name"]} {" ".join(k.get("marken", [])[1:])}'.strip(),
                                            gesamt, arbeit, modell=id, schritte=verlagern.schritte(art, links))

    def auslagern(self, id, entfernen='papierkorb', links=True):
        k = self._karte(id)
        v = verlagern.auslagern_vorschau(self.orte, k)
        if v['hindernisse']:
            raise ValueError(v['hindernisse'][0])
        return self._lager_auftrag('auslagern', id, 'Auslagern', v['bytes'],
                                   lambda f: verlagern.auslagern(self.orte, k, entfernen, bool(links), f), bool(links))

    def uebertragen(self, id):
        k = self._karte(id)
        v = verlagern.uebertragen_vorschau(self.orte, k)
        if v['hindernisse']:
            raise ValueError(v['hindernisse'][0])
        return self._lager_auftrag('uebertragen', id, 'Ins Hauptlager übertragen', v['bytes'],
                                   lambda f: verlagern.uebertragen(self.orte, k, f))

    def zurueckholen(self, id):
        k = self._karte(id)
        v = verlagern.holen_vorschau(self.orte, k)
        if v['hindernisse']:
            raise ValueError(v['hindernisse'][0])
        return self._lager_auftrag('zurueckholen', id, 'Zurückholen', v['bytes'],
                                   lambda f: verlagern.zurueckholen(self.orte, k, f))

    def papierkorb_zeigen(self):
        """Den Papierkorb des Macs im Finder öffnen. Leeren entscheidet der Nutzer dort; die App leert nie."""
        befehle.ausfuehren('open', str(Path.home() / '.Trash'))
        return {'offen': True}

    def im_finder_zeigen(self, id):
        """Kopie am Mac im Finder zeigen: die Quelle auf der internen SSD, sonst der Ordner in LM Studio. Ändert nichts."""
        k = self._karte(id)
        pfad = next((Path(o['pfad']) for o in k.get('macOrte', []) if o.get('form') in ('kopie', 'gemischt', 'links')
                     and Path(o['pfad']).exists()), None)
        for z in ([] if pfad else quellen.zuordnung_lesen(self.orte.zuordnung)):
            if z.ziel == id and z.pfad.exists() and quellen.ort_art(z.quelle, z.danach) in ('ssd', 'mac'):
                pfad = z.pfad
                break
        if not pfad and k.get('lmsOrdner') and (self.orte.lmstudio / k['lmsOrdner']).exists():
            pfad = self.orte.lmstudio / k['lmsOrdner']
        if not pfad:
            raise ValueError('Am Mac liegt keine Kopie dieses Modells.')
        befehle.ausfuehren('open', '-R', str(pfad))
        return {'pfad': str(pfad)}
