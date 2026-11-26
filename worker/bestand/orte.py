"""Orte des Bestands aus der Einstellungsdatei orte.toml (eine Wahrheit, nichts fest verdrahtet).

Fehlt die Datei, legt die App sie mit den Vorgaben an; der Nutzer kann sie danach ändern.
"""
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

VORGABE = '''# Orte des Modelllagers. Pfade mit ~ beziehen sich auf den Benutzerordner.

[ablage]
# Freigabe ki-modelle am Mac (eingehängt) und derselbe Ordner auf dem NAS
wurzel = "/Volumes/ki-modelle"
# Benutzer@NAS für Prüfsummen auf dem NAS (SSH mit Schlüssel); leer: der Mac liest über die Freigabe
nas = ""
nas_wurzel = "/volume2/ki-modelle"
# Zuordnung und Protokoll des Ablage-Laufs (Hausdienste, nur gelesen)
zuordnung = ""
protokoll = ""

[lmstudio]
modelle = "~/.lmstudio/models"
lms = "~/.lmstudio/bin/lms"

# Ringe der Belegung, von außen nach innen. art: nas (über SSH gemessen) oder mac (Datenträger am Mac)
[[belegung]]
name = "NAS Festplatten"
art = "nas"
pfad = "/volume2"
ablage = true

[[belegung]]
name = "Mac"
art = "mac"
pfad = "/System/Volumes/Data"

[[belegung]]
name = "NAS SSD"
art = "nas"
pfad = "/volume1"

# Wer ein Modell am Mac nutzt, erkannt an einem Teil des Quellpfads
[genutzt]
# "Teil des Pfads" = "Name des Programms", etwa
# "mein-dienst" = "Mein Dienst"

# Zurückholen aus dem Hauptlager (KI-47): so viel bleibt am Mac mindestens frei, und wohin Modelle kommen, die nie am
# Mac lagen. LM-fähige (GGUF, MLX in Text, Sehen, Einbettung) kommen in den Ordner von LM Studio, Hugging-Face-Fassungen
# (im Steckbrief art = "hf") in diesen Cache, alles andere in <ordner>/<Fach>/<Modell>.
[holen]
reserve_gb = 50
hf_cache = "~/.cache/huggingface/hub"
ordner = "~/Modelle"

# Weitere Kopien am Mac, die nicht in der Zuordnung stehen, etwa
# [[weitere_orte]]
# ziel = "hoeren/anbieter--modell"
# wer = "Programm"
# pfad = "~/pfad/zum/modell"
'''


def pfad(text):
    return Path(text).expanduser() if text else None


@dataclass(frozen=True)
class Ring:
    name: str
    art: str
    pfad: str
    ablage: bool = False


@dataclass(frozen=True)
class WeitererOrt:
    ziel: str
    wer: str
    pfad: Path


@dataclass(frozen=True)
class Holen:
    reserve: int = 50 * 10**9
    hf_cache: Path | None = None
    ordner: Path | None = None


@dataclass(frozen=True)
class Orte:
    ablage: Path
    nas: str
    nas_wurzel: str
    zuordnung: Path | None
    protokoll: Path | None
    lmstudio: Path
    lms: Path | None
    ringe: tuple[Ring, ...] = ()
    genutzt: dict = field(default_factory=dict)
    weitere: tuple[WeitererOrt, ...] = ()
    holen: Holen = Holen()
    datei: Path | None = None


def lesen(ordner):
    """orte.toml im Datenordner lesen, beim ersten Start mit den Vorgaben anlegen."""
    datei = Path(ordner) / 'orte.toml'
    if not datei.exists():
        datei.write_text(VORGABE, encoding='utf-8')
    return aus_text(datei.read_text(encoding='utf-8'), datei)


def aus_text(text, datei=None):
    try:
        d = tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        raise ValueError(f'Die Einstellungsdatei orte.toml ist nicht lesbar: {e}') from None
    a, l = d.get('ablage', {}), d.get('lmstudio', {})
    h = d.get('holen') or tomllib.loads(VORGABE)['holen']   # ältere orte.toml ohne [holen]: die Vorgabe
    if not a.get('wurzel') or not l.get('modelle'):
        raise ValueError('In orte.toml fehlen [ablage] wurzel oder [lmstudio] modelle.')
    return Orte(
        ablage=pfad(a['wurzel']), nas=a.get('nas', ''), nas_wurzel=a.get('nas_wurzel', ''),
        zuordnung=pfad(a.get('zuordnung')), protokoll=pfad(a.get('protokoll')),
        lmstudio=pfad(l['modelle']), lms=pfad(l.get('lms')),
        ringe=tuple(Ring(r['name'], r.get('art', 'mac'), r['pfad'], bool(r.get('ablage'))) for r in d.get('belegung', [])),
        genutzt=dict(d.get('genutzt', {})),
        weitere=tuple(WeitererOrt(w['ziel'], w['wer'], pfad(w['pfad'])) for w in d.get('weitere_orte', [])),
        holen=Holen(int(float(h.get('reserve_gb', 50)) * 10**9), pfad(h.get('hf_cache')), pfad(h.get('ordner'))),
        datei=datei)
