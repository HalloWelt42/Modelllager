"""Datenmodell des Bestands. Die Oberfläche bekommt genau diese Felder (Typen in src/lib/bestand/typen.ts)."""
from dataclasses import asdict, dataclass, field

# Gliederung der Ablage (NETZ-24); Reihenfolge ist die der Fächer
FAEHIGKEITEN = ('text', 'sehen', 'bild', '3d', 'musik', 'sprechen', 'hoeren', 'sprecher-trennung', 'einbettung')
# Fähigkeiten, deren Modelle LM Studio laden kann
LMS_FAEHIG = frozenset({'text', 'sehen', 'einbettung'})
# Rückwege der Orte am Mac eines Modells (KI-47 Auslagern), liegt im Modellordner der Ablage
RUECKWEG = 'rueckweg.json'
# Dateien der Ablage, die zum Steckbrief gehören und nie in LM Studio verwiesen werden
VERWALTUNG = frozenset({'steckbrief.toml', 'pruefsummen.sha256', RUECKWEG})

# Zustand eines Modells in der Ablage
ABLAGE = ('ok', 'laeuft', 'wartet', 'fehler', 'nein', 'leer', 'fehlt')
# Form in LM Studio: Verweise auf die Ablage oder eine Arbeitskopie, eigene Kopie, gemischt
LMS_FORM = ('verweis', 'kopie', 'gemischt')


@dataclass
class Doppel:
    art: str            # gleich (alle Gewichte) oder teile
    wo: str             # Anzeige des anderen Orts
    bytes: int          # frei werdender Platz
    pruefung: str       # wie die Gleichheit festgestellt wurde
    dateien: list = field(default_factory=list)
    mit: str = ''       # anderes Modell in der Ablage (art teile)
    aufloesung: str = ''  # verweis (LM Studio), zusammenlegen (Ablage) oder leer (nur Hinweis)


@dataclass
class Karte:
    id: str             # fähigkeit/Anbieter--Modell, wie der Ordner in der Ablage
    f: str
    anbieter: str
    name: str
    voll: str
    marken: list
    familie: str
    bytes: int
    dateien: int
    ablage: str
    ort: str            # ssd, mac, sd, extern, lmstudio
    mac: bool
    lms: bool
    lmsFaehig: bool
    herkunft: str = ''
    genutzt: str = ''
    quelleDa: bool = False
    fortschritt: float | None = None
    lmsForm: str = ''
    lmsOrdner: str = ''    # anbieter/repo in LM Studio
    vorgemerkt: bool = False
    arbeitskopie: bool = False
    doppelt: list = field(default_factory=list)
    macBytes: int = 0        # echte Bytes am Mac über alle Orte (Links zählen nicht)
    macOrte: list = field(default_factory=list)   # [MacOrt] Orte am Mac mit ihrer Form
    ausgelagert: bool = False   # lag am Mac, liegt jetzt nur im Hauptlager (Rückweg vorhanden)
    papierkorb: int = 0      # Bytes ausgelagerter Kopien, die noch im Papierkorb des Macs liegen
    ausgelagertBytes: int = 0  # Platz, den das Auslagern am Mac freigemacht hat (oder nach dem Leeren freimacht)


@dataclass
class MacOrt:
    pfad: str
    art: str            # hf, ordner, datei, lmstudio
    wer: str            # wer ihn nutzt
    form: str           # kopie, links, gemischt, fehlt
    bytesMac: int = 0
    bytesLager: int = 0
    dateien: int = 0


@dataclass
class Ringteil:
    name: str
    art: str
    gesamt: int
    belegt: int
    ablage: bool = False
    erreichbar: bool = True


@dataclass
class Lauf:
    laufend: str = ''
    eintraege: int = 0
    abgelegt: int = 0
    wartet: int = 0
    fehler: int = 0
    bytes_offen: int = 0


@dataclass
class Bestand:
    stand: float
    karten: list
    belegung: list
    lauf: Lauf
    ablage_erreichbar: bool
    hinweise: list = field(default_factory=list)
    doppeltFrei: int = 0     # Platz, der frei würde, wenn jede doppelte Datei nur einmal läge (je Prüfsumme gezählt)

    def als_dict(self):
        return asdict(self)
