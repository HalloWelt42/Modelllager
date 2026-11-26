"""Laufender Ablage-Lauf aus seinem Protokoll (nur gelesen): welches Modell gerade kopiert wird und wie weit."""
import os
from pathlib import Path


def laufend(protokoll):
    """Ziel des Modells, das gerade abgelegt wird, sonst leer."""
    try:
        zeilen = Path(protokoll).read_text(encoding='utf-8', errors='replace').splitlines()
    except (OSError, TypeError):
        return ''
    for z in reversed(zeilen[-400:]):
        if ' beginnt ' in z:
            return z.split(' beginnt ', 1)[1].split(' ', 1)[0]
        if ' fertig ' in z or ' FEHLER ' in z:
            return ''
    return ''


def schon_kopiert(wurzel, ziel):
    """Bytes, die vom laufenden Modell schon in der Ablage liegen."""
    summe = 0
    for cur, _dirs, names in os.walk(Path(wurzel) / ziel):
        for name in names:
            try:
                summe += os.stat(os.path.join(cur, name)).st_size
            except OSError:
                pass
    return summe
