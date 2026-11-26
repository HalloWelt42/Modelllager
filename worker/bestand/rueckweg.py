"""Rückweg eines Orts am Mac (KI-47 Auslagern): alles, was nötig ist, um den Ort exakt so wiederherzustellen, wie er
war, bevor die Kopie am Mac entfernt wurde. Liest und plant nur; geschrieben wird in verlagern.py.

Je Bestandteil des Orts ein Eintrag:
- ordner: wird wieder angelegt (auch leere Ordner)
- datei mit `lager`: derselbe Inhalt liegt im Modellordner des Lagers (gleiche Größe, gleiche SHA-256)
- datei mit `inhalt`: kleine Datei, die nicht im Lager liegt (etwa refs/main eines Hugging-Face-Caches), steht im
  Rückweg selbst (base64)
- link: Link mit genau diesem Text (etwa snapshots/<Stand>/config.json -> ../../blobs/<hash>)

Der Rückweg liegt im Lager neben Steckbrief und Prüfsummen (rueckweg.json), damit er mit dem Modell lebt und auch ohne
den Mac lesbar bleibt. Was sich nicht 1:1 aus dem Lager herstellen lässt, ist ein Hindernis: dann wird nicht ausgelagert.
"""
import base64
import hashlib
import json
import os
import time
from pathlib import Path
from dataclasses import asdict, dataclass, field

from . import orte_mac

VERSION = 1
INLINE_GRENZE = 1 << 20     # Dateien bis 1 MiB, die nicht im Lager liegen, stehen im Rückweg selbst


@dataclass
class Eintrag:
    rel: str
    typ: str                 # ordner, datei, link
    bytes: int = 0
    sha256: str = ''         # erwartete Prüfsumme (aus dem Lager) oder die der kleinen Datei
    lager: str = ''          # Datei im Modellordner des Lagers mit demselben Inhalt
    inhalt: str = ''         # base64 der kleinen Datei, sonst leer
    ziel: str = ''           # Text des Links
    modus: int = 0
    mtime: float = 0.0
    geteilt: bool = False    # liegt im gemeinsamen Speicher neben dem Ort (rel beginnt mit ../blobs/)


@dataclass
class Rueckweg:
    ziel: str                # Modell im Lager: fach/Anbieter--Modell
    pfad: str                # Wurzel am Mac
    art: str
    muster: str = ''
    wer: str = ''
    eintraege: list = field(default_factory=list)
    zeit: float = 0.0
    rechner: str = ''
    entfernt: str = ''       # papierkorb oder endgueltig
    links: bool = False      # am alten Ort liegen Links auf das Lager
    papierkorb: list = field(default_factory=list)   # [{pfad, bytes}] Teile im Papierkorb des Macs

    @property
    def bytes(self):
        return sum(e.bytes for e in self.eintraege if e.typ == 'datei')

    def dateien(self):
        return [e for e in self.eintraege if e.typ == 'datei']

    def als_dict(self):
        return asdict(self)


def aus_dict(d):
    r = Rueckweg(**{k: v for k, v in d.items() if k in Rueckweg.__dataclass_fields__ and k != 'eintraege'})
    r.eintraege = [Eintrag(**{k: v for k, v in e.items() if k in Eintrag.__dataclass_fields__}) for e in d.get('eintraege', [])]
    return r


def datei_text(rueckwege):
    return json.dumps({'version': VERSION, 'orte': [r.als_dict() for r in rueckwege]}, ensure_ascii=False, indent=1) + '\n'


def aus_text(text):
    d = json.loads(text)
    if not isinstance(d, dict) or d.get('version') != VERSION:
        raise ValueError('Unbekannte Form des Rückwegs.')
    return [aus_dict(o) for o in d.get('orte', [])]


@dataclass
class Plan:
    rueckweg: Rueckweg
    hindernisse: list = field(default_factory=list)   # Sätze: warum nicht 1:1 aus dem Lager herstellbar
    bytes_mac: int = 0                                # echte Bytes, die am Mac frei werden
    geteilt_bleibt: int = 0                           # mitbenutzt von anderen Modellen, bleibt liegen


def _lager_namen(ort, tt):
    """Datei am Mac -> Name im Lager. Bei hf über die Links der Snapshots: die Datei, auf die snapshots/<Stand>/<name>
    am Ende zeigt (im eigenen blobs-Ordner oder im gemeinsamen Speicher), heißt im Lager <name>. Sonst der Pfad relativ
    zur Wurzel."""
    if ort.art != 'hf':
        return {t.rel: (os.path.basename(t.rel) if ort.art == 'datei' else t.rel) for t in tt if t.typ == 'datei'}
    namen = {}
    basis = os.path.realpath(ort.pfad)     # wie orte_mac.geteilte: relativ zur aufgelösten Wurzel
    for t in tt:
        if t.typ != 'link' or not t.rel.startswith('snapshots/'):
            continue
        teile = t.rel.split('/', 2)
        if len(teile) == 3:
            namen.setdefault(os.path.relpath(os.path.realpath(t.voll), basis), teile[2])
    return namen


def planen(ort, a, groesse_im_lager, fremd=frozenset()):
    """Rückweg für einen Ort mit echten Dateien und die Hindernisse. groesse_im_lager(rel) misst eine Datei im Lager;
    fremd sind Dateien im gemeinsamen Speicher, die andere Modelle benutzen: sie bleiben und stehen nicht im Rückweg."""
    tt = orte_mac.teile(ort, fremd)
    summen = {p: h for h, p in (a.summen if a else [])}
    namen = _lager_namen(ort, tt)
    r = Rueckweg(a.ziel if a else '', ort.pfad, ort.art, ort.muster, ort.wer)
    plan = Plan(r)
    if not a or not a.ok:
        plan.hindernisse.append('Das Modell liegt noch nicht geprüft im Lager.')
    if not tt:
        plan.hindernisse.append(f'Am Ort {ort.pfad} liegt nichts.')
    for t in tt:
        if t.fremd:
            plan.geteilt_bleibt += t.bytes
            continue
        if t.typ == 'ordner':
            r.eintraege.append(Eintrag(t.rel, 'ordner', modus=t.modus))
            continue
        if t.typ == 'link':
            r.eintraege.append(Eintrag(t.rel, 'link', ziel=t.ziel))
            continue
        plan.bytes_mac += t.bytes
        name = namen.get(t.rel, '')
        if name in summen and groesse_im_lager(name) == t.bytes:
            r.eintraege.append(Eintrag(t.rel, 'datei', t.bytes, summen[name], lager=name, modus=t.modus, mtime=t.mtime,
                                       geteilt=t.geteilt))
        elif t.bytes <= INLINE_GRENZE:
            e = klein(t.rel, Path(t.voll).read_bytes(), t.modus, t.mtime)
            e.geteilt = t.geteilt
            r.eintraege.append(e)
        elif name in summen:
            plan.hindernisse.append(f'{t.rel} ist im Lager anders groß.')
        else:
            plan.hindernisse.append(f'{t.rel} liegt nicht im Lager.')
    return plan


def klein(rel, daten, modus=0o644, mtime=0.0):
    """Eintrag einer kleinen Datei, die mit ihrem Inhalt im Rückweg steht."""
    return Eintrag(rel, 'datei', len(daten), hashlib.sha256(daten).hexdigest(),
                   inhalt=base64.b64encode(daten).decode('ascii'), modus=modus, mtime=mtime)


def inhalt_von(e):
    daten = base64.b64decode(e.inhalt)
    if hashlib.sha256(daten).hexdigest() != e.sha256:
        raise ValueError(f'Der Rückweg ist beschädigt: {e.rel} passt nicht zu seiner Prüfsumme.')
    return daten


def neu_fuer_lager(a, ort, groesse_im_lager):
    """Rückweg für ein Modell, das nie an diesem Ort lag (Zurückholen "auch neue"): alle Dateien des Lagers.
    Bei hf im Aufbau eines Hugging-Face-Caches mit dem Stand aus dem Steckbrief; die Dateien liegen direkt im Snapshot."""
    r = Rueckweg(a.ziel, ort.pfad, ort.art, '', ort.wer, zeit=time.time())
    if ort.art == 'hf':
        if not a.fassung:
            raise ValueError('Im Steckbrief fehlt der Stand des Hugging-Face-Caches.')
        basis = f'snapshots/{a.fassung}'
        ordner = {'refs', 'snapshots', basis}
        kopf = [klein('refs/main', a.fassung.encode('ascii'))]
    else:
        basis, ordner, kopf = '', set(), []
    dateien = []
    for h, p in a.summen:
        rel = f'{basis}/{p}' if basis else p
        teil = os.path.dirname(rel)
        while teil:
            ordner.add(teil)
            teil = os.path.dirname(teil)
        dateien.append(Eintrag(rel, 'datei', groesse_im_lager(p), h, lager=p, modus=0o644))
    r.eintraege = [Eintrag(o, 'ordner', modus=0o755) for o in sorted(ordner)] + kopf + dateien
    return r
