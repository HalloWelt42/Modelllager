"""LM Studio lesen: Modellordner <anbieter>/<repo> mit Dateien, und ob sie Verweise oder eigene Kopien sind."""
import json
import os
from dataclasses import dataclass, field
from pathlib import Path

from . import befehle


@dataclass
class LmDatei:
    rel: str
    bytes: int
    verweis: str = ''      # Ziel des symbolischen Verweises, leer bei einer echten Datei


@dataclass
class LmOrdner:
    name: str              # anbieter/repo
    pfad: Path
    dateien: list = field(default_factory=list)

    @property
    def bytes(self):
        return sum(d.bytes for d in self.dateien if not d.verweis)

    @property
    def form(self):
        verweise = sum(1 for d in self.dateien if d.verweis)
        if verweise == len(self.dateien):
            return 'verweis'
        return 'kopie' if verweise == 0 else 'gemischt'

    def gross(self):
        """(Name, Größe) aller Dateien, Verweise mit der Größe ihres Ziels."""
        return sorted((d.rel, d.bytes) for d in self.dateien)


def lesen(modelle):
    modelle = Path(modelle)
    ordner = {}
    if not modelle.is_dir():
        return ordner
    for anbieter in sorted(p for p in modelle.iterdir() if p.is_dir() and not p.name.startswith('.')):
        for repo in sorted(p for p in anbieter.iterdir() if p.is_dir() and not p.name.startswith('.')):
            o = LmOrdner(f'{anbieter.name}/{repo.name}', repo)
            for cur, _dirs, names in os.walk(repo):
                for name in names:
                    if name == '.DS_Store' or name.startswith('._'):
                        continue
                    voll = Path(cur) / name
                    rel = str(voll.relative_to(repo))
                    if voll.is_symlink():
                        ziel = os.readlink(voll)
                        try:
                            groesse = voll.stat().st_size
                        except OSError:
                            groesse = 0    # Ziel fehlt (NAS nicht eingehängt)
                        o.dateien.append(LmDatei(rel, groesse, ziel))
                    else:
                        o.dateien.append(LmDatei(rel, voll.stat().st_size))
            if o.dateien:
                o.dateien.sort(key=lambda d: d.rel)
                ordner[o.name] = o
    return ordner


def liste(lms):
    """Was LM Studio selbst kennt (`lms ls --json`), für Art und Anzeigename."""
    if not lms or not Path(lms).exists():
        return []
    try:
        return json.loads(befehle.text(str(lms), 'ls', '--json', zeit=20) or '[]')
    except json.JSONDecodeError:
        return []


def ordnername(karte_id, herkunft):
    """Ordner in LM Studio für ein Modell der Ablage: aus der Herkunft (anbieter/repo), sonst aus dem Ordnernamen."""
    if herkunft and herkunft.count('/') == 1 and '..' not in herkunft:
        return herkunft
    ordner = karte_id.split('/', 1)[1]
    anbieter, _, modell = ordner.partition('--')
    return f'{anbieter}/{modell}' if modell else f'modelllager/{ordner}'
