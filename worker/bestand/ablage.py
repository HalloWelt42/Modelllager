"""Ablage ki-modelle lesen: je Modellordner Steckbrief, Prüfsummen und Rückwege (über die eingehängte Freigabe, nur lesend)."""
import json
import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from .modell import FAEHIGKEITEN, RUECKWEG


@dataclass
class Abgelegt:
    ziel: str                 # fähigkeit/Anbieter--Modell
    herkunft: str = ''
    art: str = ''             # hf, ordner, datei (wie die Quelle aussah)
    fassung: str = ''         # bei hf der Stand (Snapshot) der Quelle
    quelle_mac: str = ''
    dateien: int = 0
    bytes: int = 0
    abgelegt_am: str = ''
    genutzt_von: str = ''
    pruefung: str = ''
    summen: list = field(default_factory=list)   # [(sha256, relativer Pfad)]
    rueckwege: list = field(default_factory=list)   # Rückwege der Orte am Mac (rueckweg.json)

    @property
    def ok(self):
        return self.pruefung == 'ok'


def erreichbar(wurzel):
    return Path(wurzel).is_dir() and any((Path(wurzel) / f).is_dir() for f in FAEHIGKEITEN)


def lesen(wurzel):
    """Alle Modellordner mit Steckbrief. None, wenn die Freigabe nicht eingehängt ist."""
    wurzel = Path(wurzel)
    if not erreichbar(wurzel):
        return None
    ergebnis = {}
    for faehigkeit in FAEHIGKEITEN:
        ordner = wurzel / faehigkeit
        if not ordner.is_dir():
            continue
        for modell in sorted(ordner.iterdir()):
            steckbrief = modell / 'steckbrief.toml'
            if not steckbrief.is_file():
                continue
            a = steckbrief_lesen(f'{faehigkeit}/{modell.name}', steckbrief)
            a.summen = summen_lesen(modell / 'pruefsummen.sha256')
            a.rueckwege = rueckwege_lesen(modell / RUECKWEG)
            ergebnis[a.ziel] = a
    return ergebnis


def steckbrief_lesen(ziel, datei):
    try:
        s = tomllib.loads(Path(datei).read_text(encoding='utf-8'))
    except (OSError, tomllib.TOMLDecodeError):
        return Abgelegt(ziel, pruefung='fehler')
    return Abgelegt(ziel, herkunft=s.get('herkunft', ''), art=s.get('art', ''), fassung=s.get('fassung', ''),
                    quelle_mac=s.get('quelle_mac', ''),
                    dateien=int(s.get('dateien') or 0), bytes=int(s.get('bytes') or 0),
                    abgelegt_am=s.get('abgelegt_am', ''), genutzt_von=s.get('genutzt_von', ''),
                    pruefung=s.get('pruefung', ''))


def summen_lesen(datei):
    """[(sha256, relativer Pfad)] aus pruefsummen.sha256. Beide Formen kommen vor: Textform `hash  ./pfad`
    (sha256sum) und Binärform `hash *./pfad` (sha256sum -b, openssl dgst -r)."""
    try:
        return summen_aus_text(Path(datei).read_text(encoding='utf-8'))
    except OSError:
        return []


def summen_aus_text(text):
    summen = []
    for z in text.splitlines():
        h, p = z[:64], z[64:]
        if len(h) != 64 or not p.startswith((' *', '  ')) or not all(c in '0123456789abcdef' for c in h.lower()):
            continue
        summen.append((h.lower(), p[2:].removeprefix('./')))
    return summen


def rueckwege_lesen(datei):
    """Rückwege der Orte am Mac (rueckweg.json, KI-47 Auslagern). Leer, wenn es keine gibt oder sie unlesbar sind."""
    try:
        d = json.loads(Path(datei).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return []
    return [o for o in d.get('orte', []) if isinstance(o, dict) and o.get('pfad')] if isinstance(d, dict) else []


def groesse(wurzel, ziel, relativ):
    try:
        return os.stat(Path(wurzel) / ziel / relativ).st_size
    except OSError:
        return 0


def gewichte(wurzel, a):
    """(Name, Größe) aller Dateien eines abgelegten Modells außer Steckbrief und Prüfsummen."""
    return sorted((p, groesse(wurzel, a.ziel, p)) for _h, p in a.summen)
