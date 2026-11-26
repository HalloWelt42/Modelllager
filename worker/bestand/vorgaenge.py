"""Lange Vorgänge im Hintergrund als Aufträge: was, welcher Schritt, Fortschritt, Zeiten. Der Verlauf bleibt sichtbar.

Einer läuft, die übrigen warten in der Reihenfolge ihres Starts (das Netz zum NAS ist der Engpass). Abbrechen wirkt bei
wartenden sofort und bei laufenden am nächsten Prüfpunkt; ein Schritt, der nicht halb stehen bleiben darf (etwa
Entfernen am Mac), meldet sich als unumkehrbar, dann bietet die Oberfläche kein Abbrechen an.
"""
import queue
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field

ART = 'bestand_vorgang'


@dataclass
class Vorgang:
    id: str
    art: str
    titel: str
    zustand: str = 'wartet'     # wartet, laeuft, fertig, fehler, abgebrochen
    erledigt: int = 0           # Bytes des aktuellen Schritts mit Fortschritt
    gesamt: int = 0
    begonnen: float = 0.0       # Zeit des Starts der Arbeit (beim Warten: des Einreihens)
    beendet: float = 0.0
    meldung: str = ''
    modell: str = ''            # Karte, an der der Auftrag arbeitet (fach/Anbieter--Modell)
    schritte: list = field(default_factory=list)   # Namen der Schritte in Reihenfolge
    schritt: int = 0            # Nummer des laufenden Schritts
    abbrechbar: bool = True
    eingereiht: float = 0.0


class Abgebrochen(Exception):
    pass


class Fortschritt:
    """Wird der Arbeit übergeben. Aufruf mit Bytes zählt den Fortschritt (wie bisher schritt(n)); stufe() wechselt den
    Schritt; unumkehrbar() schaltet Abbrechen für den laufenden Schritt aus; pruefen() wirft bei Abbruch."""

    def __init__(self, v, signal, sichern):
        self.v, self.signal, self._sichern = v, signal, sichern
        self.lock = threading.Lock()     # Mac und NAS zählen gleichzeitig
        self.zuletzt = 0.0

    def __call__(self, n):
        self.pruefen()
        with self.lock:
            self.v.erledigt += n
            jetzt = time.monotonic()
            if jetzt - self.zuletzt < 0.5 and self.v.erledigt < self.v.gesamt:
                return    # höchstens zweimal je Sekunde in den Speicher
            self.zuletzt = jetzt
            self._sichern(self.v)

    def stufe(self, name, gesamt=None):
        self.pruefen()
        v = self.v
        if name in v.schritte:
            v.schritt = v.schritte.index(name)
        else:
            v.schritte.append(name)
            v.schritt = len(v.schritte) - 1
        v.erledigt = 0
        if gesamt is not None:
            v.gesamt = gesamt
        v.abbrechbar = True
        self._sichern(v)

    def unumkehrbar(self):
        self.pruefen()
        self.v.abbrechbar = False
        self._sichern(self.v)

    def pruefen(self):
        if self.signal.is_set() and self.v.abbrechbar:
            raise Abgebrochen()


class Vorgaenge:
    def __init__(self, store, beendet=None):
        self.store = store
        self.lock = threading.Lock()
        self.abbruch = {}
        self.warteschlange = queue.Queue()
        self.beendet = beendet or (lambda v: None)
        for d in store.all(ART):     # nach einem Neustart läuft nichts mehr, und Wartendes hat seine Arbeit verloren
            if d.get('zustand') in ('laeuft', 'wartet'):
                store.put(ART, {**d, 'zustand': 'abgebrochen', 'beendet': d.get('beendet') or time.time(),
                                'meldung': 'Beim Beenden der App unterbrochen. Neu starten über das Modell.'})
        threading.Thread(target=self._abarbeiten, daemon=True).start()

    def starten(self, art, titel, gesamt, arbeit, modell='', schritte=()):
        """Auftrag einreihen. Läuft für dasselbe Modell schon einer, wird abgewiesen."""
        with self.lock:
            if modell and any(d.get('modell') == modell and d['zustand'] in ('laeuft', 'wartet') for d in self.store.all(ART)):
                raise ValueError('Für dieses Modell läuft schon ein Auftrag.')
            if not modell and any(d['zustand'] in ('laeuft', 'wartet') and not d.get('modell') for d in self.store.all(ART)):
                raise ValueError('Es läuft schon ein Vorgang. Bitte warten, bis er fertig ist.')
            jetzt = time.time()
            v = Vorgang(uuid.uuid4().hex, art, titel, gesamt=gesamt, begonnen=jetzt, eingereiht=jetzt, modell=modell,
                        schritte=list(schritte))
            self.abbruch[v.id] = threading.Event()
            self._sichern(v)
        self.warteschlange.put((v, arbeit))
        return asdict(v)

    def _abarbeiten(self):
        while True:
            v, arbeit = self.warteschlange.get()
            signal = self.abbruch.get(v.id)
            if signal is None or signal.is_set():
                continue    # vor dem Start abgebrochen
            v.zustand, v.begonnen = 'laeuft', time.time()
            self._sichern(v)
            fortschritt = Fortschritt(v, signal, self._sichern)
            try:
                v.meldung = arbeit(fortschritt) or ''
                v.zustand = 'fertig'
            except Abgebrochen:
                v.zustand = 'abgebrochen'
                v.meldung = v.meldung or 'Abgebrochen, nichts verändert.'
            except Exception as e:   # noqa: BLE001 - jede Ursache landet lesbar im Vorgang
                v.zustand, v.meldung = 'fehler', str(e)[:500]
            v.beendet = time.time()
            v.abbrechbar = False
            self._sichern(v)
            self.abbruch.pop(v.id, None)
            self.beendet(v)

    def abbrechen(self, id):
        signal = self.abbruch.get(id)
        if not signal:
            return False
        signal.set()
        with self.lock:
            try:
                d = self.store.get(ART, id)
            except ValueError:
                return False
            if d['zustand'] == 'wartet':
                self.store.put(ART, {**d, 'zustand': 'abgebrochen', 'beendet': time.time(), 'abbrechbar': False,
                                     'meldung': 'Abgebrochen, bevor er begann. Nichts verändert.'})
                self.abbruch.pop(id, None)
        return True

    def liste(self):
        return sorted(self.store.all(ART), key=lambda d: d.get('eingereiht') or d['begonnen'], reverse=True)

    def _sichern(self, v):
        self.store.put(ART, asdict(v))
