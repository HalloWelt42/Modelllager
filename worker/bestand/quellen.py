"""Quellen am Mac: Zuordnung des Ablage-Laufs lesen und Ordner richtig messen.

Größe mit aufgelösten Verweisen, jede Zieldatei einmal. Bei Hugging-Face-Caches zählt nur der neueste Snapshot;
`du -L` zählt dort Verweise und Dateien doppelt.
"""
import fnmatch
import os
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from .namen import format_von, ist_gewicht


@dataclass(frozen=True)
class Zuordnung:
    art: str          # hf, ordner, datei
    quelle: str       # wie in der Datei (mit ~)
    pfad: Path        # aufgelöst
    ziel: str
    herkunft: str
    danach: str       # behalten oder papierkorb
    muster: str = ''


@dataclass
class Messung:
    bytes: int = 0
    dateien: int = 0
    formate: dict = field(default_factory=dict)
    gewichte: list = field(default_factory=list)   # [(relativer Pfad, Größe)] nur Gewichte
    liste: list = field(default_factory=list)      # [(relativer Pfad, echter Pfad)] alle Dateien


def zuordnung_lesen(datei):
    if not datei or not Path(datei).is_file():
        return []
    ergebnis = []
    for z in Path(datei).read_text(encoding='utf-8').splitlines():
        if not z.strip() or z.startswith('#'):
            continue
        t = z.split('\t')
        if len(t) < 5:
            continue
        ergebnis.append(Zuordnung(t[0], t[1], Path(t[1]).expanduser(), t[2], t[3], t[4], t[5] if len(t) > 5 else ''))
    return ergebnis


def snapshot(q):
    q = Path(q)
    if (q / 'snapshots').is_dir():
        snaps = sorted((p for p in (q / 'snapshots').iterdir() if p.is_dir()), key=lambda p: p.stat().st_mtime)
        return snaps[-1] if snaps else q
    return q


def wurzel(z):
    """Der eigentlich zu messende Ordner einer Zuordnung."""
    return snapshot(z.pfad) if z.art == 'hf' else z.pfad


def messen(q, muster=''):
    q = Path(q)
    m, gesehen, fmt = Messung(), set(), Counter()
    if q.is_file():
        laeufe = [(str(q.parent), [], [q.name])]
        basis = q.parent
    else:
        laeufe = os.walk(q, followlinks=True)
        basis = q
    for cur, _dirs, names in laeufe:
        for name in names:
            if name == '.DS_Store' or name.startswith('._') or (muster and not fnmatch.fnmatch(name, muster)):
                continue
            voll = os.path.join(cur, name)
            try:
                echt = os.path.realpath(voll)
                groesse = os.stat(echt).st_size
            except OSError:
                continue
            if echt in gesehen:
                continue
            gesehen.add(echt)
            rel = os.path.relpath(voll, basis)
            m.bytes += groesse
            m.dateien += 1
            m.liste.append((rel, echt))
            f = format_von(name)
            if f:
                fmt[f] += groesse
            if '.mlmodelc' in cur:
                fmt['CoreML'] += groesse
            if ist_gewicht(name):
                m.gewichte.append((rel, groesse))
    m.formate = dict(fmt)
    m.gewichte.sort()
    m.liste.sort()
    return m


def ort_art(quelle, danach):
    if quelle.startswith('/Volumes/macbook'):
        return 'sd'
    if quelle.startswith('/Volumes/'):
        return 'extern'
    return 'ssd' if danach == 'behalten' else 'mac'


def genutzt_von(quelle, tabelle):
    return next((name for teil, name in tabelle.items() if teil in quelle), '')
