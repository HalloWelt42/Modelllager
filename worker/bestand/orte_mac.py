"""Orte eines Modells am Mac und ihre Form (KI-47 Auslagern). Liest nur.

Ein Modell kann an mehreren Orten am Mac liegen: als Quelle der Zuordnung (etwa ein Hugging-Face-Cache des
Maschinenraums), im Ordner von LM Studio, an weiteren bekannten Orten (orte.toml) und an Orten, die ein Rückweg kennt,
weil sie ausgelagert wurden. Je Ort zählt, was dort wirklich liegt:

- kopie: echte Dateien am Mac
- links: nur Links auf das Lager (ausgelagert mit Links, oder für LM Studio freigeschaltet)
- gemischt: beides
- fehlt: der Ort ist leer oder weg (ausgelagert ohne Links)

Gemeinsamer Speicher: Im Hugging-Face-Cache des Maschinenraums liegen die Daten mancher Modelle nicht in ihrem
Ordner, sondern in einem gemeinsamen Ordner daneben (huggingface/blobs/xx/<hash>); der Modellordner hat nur Links
dorthin. Diese Dateien gehören zum Ort, solange kein anderes Modell sie mitbenutzt; mitbenutzte bleiben immer liegen.
"""
import fnmatch
import os
from dataclasses import dataclass
from pathlib import Path

from . import quellen

FORMEN = ('kopie', 'links', 'gemischt', 'fehlt')


def ignoriert(name):
    return name == '.DS_Store' or name.startswith('._')


@dataclass(frozen=True)
class OrtAmMac:
    pfad: str            # Wurzel am Mac, absolut (bei hf der Ordner models--Anbieter--Modell)
    art: str             # hf, ordner, datei, lmstudio
    muster: str = ''     # nur passende Dateinamen im Ordner gehören zum Modell
    wer: str = ''        # wer ihn nutzt (LM Studio, Maschinenraum, ...)
    bekannt: str = ''    # woher der Ort bekannt ist: zuordnung, steckbrief, lmstudio, weitere, rueckweg


@dataclass
class Stand:
    form: str            # kopie, links, gemischt, fehlt
    bytes_mac: int = 0   # echte Bytes am Mac
    bytes_lager: int = 0 # über Links aus dem Lager
    dateien: int = 0


@dataclass(frozen=True)
class Teil:
    rel: str             # relativ zur Wurzel des Orts
    typ: str             # ordner, datei, link
    voll: str            # absoluter Pfad am Mac
    bytes: int = 0
    ziel: str = ''       # Text des Links
    modus: int = 0
    mtime: float = 0.0
    geteilt: bool = False   # liegt im gemeinsamen Speicher neben dem Modellordner
    fremd: bool = False     # wird auch von einem anderen Modell benutzt und bleibt darum liegen


def innerhalb(pfad, wurzel):
    p, w = os.path.normpath(str(pfad)), os.path.normpath(str(wurzel))
    return p == w or p.startswith(w.rstrip('/') + '/')


def ist_hf(pfad):
    return (Path(pfad) / 'snapshots').is_dir()


def teile(ort, fremd=frozenset()):
    """Alles, was am Ort zum Modell gehört, ohne Links zu folgen, dazu bei hf die Dateien im gemeinsamen Speicher.
    fremd: echte Pfade, die andere Modelle benutzen. Leer, wenn der Ort fehlt."""
    wurzel = Path(ort.pfad)
    if os.path.islink(wurzel) or wurzel.is_file():
        if not os.path.lexists(wurzel):
            return []
        return [_teil(wurzel, wurzel.name)]
    if not wurzel.is_dir():
        return []
    ergebnis = []
    # Links im Ort, die in den gemeinsamen Speicher zeigen, sind Teil des Orts; die Dateien dort kommen unten dazu
    for cur, dirs, names in os.walk(wurzel, followlinks=False):
        rel_cur = os.path.relpath(cur, wurzel)
        dirs.sort()
        for d in list(dirs):
            voll = Path(cur) / d
            rel = os.path.normpath(os.path.join(rel_cur, d))
            if ort.muster:
                dirs.remove(d)     # mit Muster gehören nur Dateien der obersten Ebene dazu
                continue
            if voll.is_symlink():
                ergebnis.append(_teil(voll, rel))
            else:
                ergebnis.append(Teil(rel, 'ordner', str(voll), modus=_modus(voll)))
        for n in sorted(names):
            if ignoriert(n) or (ort.muster and not fnmatch.fnmatch(n, ort.muster)):
                continue
            ergebnis.append(_teil(Path(cur) / n, os.path.normpath(os.path.join(rel_cur, n))))
    if ort.art == 'hf':
        ergebnis += geteilte(wurzel, ergebnis, fremd)
    return ergebnis


def speicher_von(wurzel):
    """Gemeinsamer Speicher eines Hugging-Face-Caches: der Ordner blobs neben den Modellordnern."""
    return os.path.join(os.path.dirname(os.path.normpath(str(wurzel))), 'blobs')


def geteilte(wurzel, tt, fremd):
    """Dateien im gemeinsamen Speicher, auf die Links des Orts zeigen (je Datei einmal)."""
    speicher, basis, gesehen, ergebnis = os.path.realpath(speicher_von(wurzel)), os.path.realpath(wurzel), set(), []
    for t in tt:
        if t.typ != 'link':
            continue
        echt = os.path.realpath(t.voll)
        if echt in gesehen or not innerhalb(echt, speicher) or not os.path.isfile(echt):
            continue
        gesehen.add(echt)
        st = os.stat(echt)
        ergebnis.append(Teil(os.path.relpath(echt, basis), 'datei', echt, st.st_size, modus=st.st_mode & 0o7777,
                             mtime=st.st_mtime, geteilt=True, fremd=echt in fremd))
    return ergebnis


def fremd_genutzt(wurzel):
    """Echte Pfade im gemeinsamen Speicher, auf die andere Modellordner desselben Caches zeigen."""
    wurzel = os.path.normpath(str(wurzel))
    speicher, cache = os.path.realpath(speicher_von(wurzel)), os.path.dirname(wurzel)
    genutzt = set()
    try:
        andere = [os.path.join(cache, n) for n in os.listdir(cache) if n.startswith('models--')]
    except OSError:
        return genutzt
    for anderer in andere:
        if anderer == wurzel:
            continue
        for cur, _dirs, names in os.walk(anderer):
            for n in names:
                p = os.path.join(cur, n)
                if os.path.islink(p):
                    echt = os.path.realpath(p)
                    if innerhalb(echt, speicher):
                        genutzt.add(echt)
    return genutzt


def _modus(p):
    try:
        return os.lstat(p).st_mode & 0o7777
    except OSError:
        return 0


def _teil(voll, rel):
    st = os.lstat(voll)
    if os.path.islink(voll):
        return Teil(rel, 'link', str(voll), ziel=os.readlink(voll))
    return Teil(rel, 'datei', str(voll), st.st_size, modus=st.st_mode & 0o7777, mtime=st.st_mtime)


def link_ziel(t):
    """Absolutes Ziel eines Links (ein Schritt, nicht aufgelöst)."""
    return os.path.normpath(os.path.join(os.path.dirname(t.voll), t.ziel))


def stand(ort, lager, fremd=frozenset()):
    """Form des Orts jetzt: echte Bytes am Mac (ohne mitbenutzte), Links ins Lager."""
    tt = teile(ort, fremd)
    lager = os.path.realpath(lager)
    mac = sum(t.bytes for t in tt if t.typ == 'datei' and not t.fremd)
    aus_lager, dateien = 0, sum(1 for t in tt if t.typ == 'datei')
    for t in tt:
        if t.typ != 'link':
            continue
        echt = os.path.realpath(t.voll)
        if innerhalb(echt, lager):
            dateien += 1
            try:
                aus_lager += os.stat(echt).st_size
            except OSError:
                pass   # Lager gerade nicht eingehängt: der Link zählt trotzdem als Link ins Lager
        elif not os.path.exists(echt) and innerhalb(link_ziel(t), lager):
            dateien += 1
    links = any(t.typ == 'link' and (innerhalb(os.path.realpath(t.voll), lager) or innerhalb(link_ziel(t), lager))
                for t in tt)
    if mac and links:
        form = 'gemischt'
    elif mac:
        form = 'kopie'
    elif links:
        form = 'links'
    else:
        form = 'fehlt'
    return Stand(form, mac, aus_lager, dateien)


def wurzel_aus_quelle(quelle):
    """Steckbriefe nennen bei hf den Snapshot; der Ort ist der Ordner models--... darüber."""
    p = Path(quelle)
    if p.parent.name == 'snapshots':
        return p.parent.parent
    return p


def orte_von(orte, ziel, a, zuordnungen, lms_ordner):
    """Alle bekannten Orte eines Modells am Mac, ohne Doppel. Externe Platten und SD-Karten zählen nicht."""
    gefunden = []

    def dazu(pfad, art, muster='', wer='', bekannt=''):
        pfad = os.path.normpath(str(Path(str(pfad)).expanduser()))
        if pfad.startswith('/Volumes/') or any(o.pfad == pfad for o in gefunden):
            return
        if art not in ('hf', 'ordner', 'datei', 'lmstudio'):
            art = 'hf' if ist_hf(pfad) else 'ordner'
        gefunden.append(OrtAmMac(pfad, art, muster, wer, bekannt))

    for z in zuordnungen:
        if z.ziel == ziel and quellen.ort_art(z.quelle, z.danach) in ('ssd', 'mac'):
            dazu(z.pfad, z.art, z.muster, quellen.genutzt_von(z.quelle, orte.genutzt), 'zuordnung')
    if a and a.quelle_mac:
        dazu(wurzel_aus_quelle(a.quelle_mac), a.art, '', quellen.genutzt_von(a.quelle_mac, orte.genutzt), 'steckbrief')
    if lms_ordner is not None:
        dazu(lms_ordner.pfad, 'lmstudio', '', 'LM Studio', 'lmstudio')
    for w in orte.weitere:
        if w.ziel == ziel:
            dazu(w.pfad, '', '', w.wer, 'weitere')
    for r in (a.rueckwege if a else []):
        dazu(r['pfad'], r.get('art', ''), r.get('muster', ''), r.get('wer', ''), 'rueckweg')
    return gefunden
