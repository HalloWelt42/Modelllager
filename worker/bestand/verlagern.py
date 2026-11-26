"""Auslagern ins Hauptlager, Übertragen und Zurückholen (KI-47). Neben schalter.py die einzige Stelle, die am Mac oder im
Hauptlager etwas verändert.

Grundsatz: erst prüfen, dann ändern.
- Auslagern entfernt am Mac erst, wenn jede Datei am Mac und im Hauptlager dieselbe SHA-256 hat (das NAS rechnet neu)
  und der Rückweg gegengelesen im Hauptlager liegt. Vorher scheitert alles ohne Änderung.
- Zurückholen und Übertragen schreiben jede Datei zuerst unter einem Teilnamen und benennen sie erst nach bestandener
  Prüfsumme um. Das Hauptlager behält beim Zurückholen alles.
- Nie endgültig löschen, außer der Nutzer wählt es ausdrücklich je Modell; Halbes im Hauptlager kommt in dessen
  Papierkorb (#recycle).
"""
import hashlib
import json
import os
import shlex
import shutil
import socket
import threading
import time
import uuid
from pathlib import Path
from types import SimpleNamespace

from . import ablage, befehle, lauf, lmstudio, orte_mac, quellen, rueckweg, schalter
from .modell import RUECKWEG

BLOCK = 8 * 1024 * 1024
TEIL = '.modelllager-teil'
ENTFERNEN = ('papierkorb', 'endgueltig')

# Schritte der Aufträge, eine Wahrheit für den Ablauf und die Anzeige
PRUEFEN, RUECKWEG_SCHREIBEN, ENTFERNEN_MAC = 'Prüfsummen am Mac und im Hauptlager', 'Rückweg schreiben', 'Kopie am Mac entfernen'
LINKS, NACHTRAGEN = 'Links aufs Hauptlager', 'Rückweg nachtragen'
KOPIEREN_LAGER, PRUEFEN_NAS, STECKBRIEF = 'Kopieren ins Hauptlager', 'Prüfsummen auf dem NAS', 'Steckbrief schreiben'
PLATZ, KOPIEREN_MAC, AUFBAU = 'Platz prüfen', 'Kopieren mit Prüfsumme', 'Aufbau wie vorher'


def schritte(art, links=True):
    return {'auslagern': [PRUEFEN, RUECKWEG_SCHREIBEN, ENTFERNEN_MAC] + ([LINKS] if links else []) + [NACHTRAGEN],
            'uebertragen': [KOPIEREN_LAGER, PRUEFEN_NAS, STECKBRIEF],
            'zurueckholen': [PLATZ, KOPIEREN_MAC, AUFBAU]}[art]


def gb(b):
    return f'{b / 1e9:.1f} GB'.replace('.', ',')


# ── Lesen ──
def _lager_pruefen(orte):
    if not ablage.erreichbar(orte.ablage):
        raise ValueError(f'Das Hauptlager ist nicht eingehängt ({orte.ablage}). Es wurde nichts verändert.')


def _abgelegt(orte, ziel):
    ordner = orte.ablage / ziel
    if not (ordner / 'steckbrief.toml').is_file():
        return None
    a = ablage.steckbrief_lesen(ziel, ordner / 'steckbrief.toml')
    a.summen = ablage.summen_lesen(ordner / 'pruefsummen.sha256')
    a.rueckwege = ablage.rueckwege_lesen(ordner / RUECKWEG)
    return a


def _orte(orte, karte, a):
    lms = SimpleNamespace(pfad=orte.lmstudio / karte['lmsOrdner']) if karte.get('lmsOrdner') else None
    return orte_mac.orte_von(orte, karte['id'], a, quellen.zuordnung_lesen(orte.zuordnung), lms)


def _fremd(ort):
    return orte_mac.fremd_genutzt(ort.pfad) if ort.art == 'hf' else frozenset()


def pfad_am_ort(ort, e):
    """Absoluter Pfad eines Eintrags. Nur innerhalb des Orts, gemeinsame Dateien nur im gemeinsamen Speicher."""
    if ort.art == 'datei':
        return os.path.normpath(ort.pfad)
    p = os.path.normpath(os.path.join(ort.pfad, e.rel))
    if orte_mac.innerhalb(p, ort.pfad) or (e.geteilt and orte_mac.innerhalb(p, orte_mac.speicher_von(ort.pfad))):
        return p
    raise ValueError(f'Unzulässiger Pfad im Rückweg: {e.rel}')


def sha256_datei(pfad, zaehlen=lambda n: None):
    h = hashlib.sha256()
    with open(pfad, 'rb') as f:
        while block := f.read(BLOCK):
            h.update(block)
            zaehlen(len(block))
    return h.hexdigest()


def nas_pruefsummen(orte, ordner_nas, ordner_mac, rels, zaehlen):
    """SHA-256 je Datei, auf dem NAS gerechnet (SSH, je Datei ein Aufruf: das gibt Fortschritt und keine zu langen
    Befehle). Ohne Zugang zum NAS in orte.toml liest der Mac die Dateien über die Freigabe."""
    ergebnis = {}
    for rel in rels:
        groesse = os.stat(os.path.join(ordner_mac, rel)).st_size
        if not (orte.nas and orte.nas_wurzel):
            ergebnis[rel] = sha256_datei(os.path.join(ordner_mac, rel), zaehlen)
            continue
        antwort = befehle.ssh(orte.nas, f'sha256sum -b -- {shlex.quote(ordner_nas + "/" + rel)}',
                              zeit=int(groesse / 30e6) + 120)
        h = antwort.split(' ', 1)[0].strip().lower() if antwort else ''
        if len(h) != 64:
            raise ValueError(f'Das NAS hat die Prüfsumme von {rel} nicht geliefert. Es wurde nichts verändert.')
        ergebnis[rel] = h
        zaehlen(groesse)
    return ergebnis


# ── Rückweg im Hauptlager ──
def rueckweg_schreiben(orte, ziel, neue):
    """Rückwege eines Modells schreiben (gleicher Ort ersetzt den alten Eintrag) und gegenlesen."""
    datei = orte.ablage / ziel / RUECKWEG
    alte = []
    if datei.exists():
        try:
            alte = rueckweg.aus_text(datei.read_text(encoding='utf-8'))
        except (OSError, ValueError) as e:
            raise ValueError(f'Der vorhandene Rückweg im Hauptlager ist unlesbar ({e}). Es wurde nichts verändert.') from None
    orte_neu = {r.pfad for r in neue}
    text = rueckweg.datei_text([r for r in alte if r.pfad not in orte_neu] + list(neue))
    neu = datei.with_name(RUECKWEG + '.neu')
    neu.write_text(text, encoding='utf-8')
    try:
        os.replace(neu, datei)
    except OSError:
        datei.unlink(missing_ok=True)
        neu.rename(datei)
    if datei.read_text(encoding='utf-8') != text:
        raise ValueError('Der Rückweg im Hauptlager ließ sich nicht gegenlesen. Am Mac wurde nichts entfernt.')


# ── Auslagern ──
def _auslagern_plaene(orte, karte):
    _lager_pruefen(orte)
    ziel = karte['id']
    schalter._ziel_pruefen(ziel)
    a = _abgelegt(orte, ziel)
    hindernisse = []
    if not a or not a.ok:
        hindernisse.append('Das Modell liegt noch nicht geprüft im Hauptlager. Zuerst ins Hauptlager übertragen.')
    if lauf.laufend(orte.protokoll) == ziel:
        hindernisse.append('Der Ablage-Lauf kopiert dieses Modell gerade.')
    plaene = []
    for o in _orte(orte, karte, a):
        fremd = _fremd(o)
        st = orte_mac.stand(o, orte.ablage, fremd)
        if st.form not in ('kopie', 'gemischt'):
            continue
        p = rueckweg.planen(o, a, lambda rel: ablage.groesse(orte.ablage, ziel, rel), fremd) if a and a.ok else None
        if p:
            hindernisse += [f'{o.pfad}: {h}' for h in p.hindernisse]
        plaene.append((o, st, p))
    if not plaene:
        hindernisse.append('Am Mac liegt keine Kopie dieses Modells.')
    return a, plaene, hindernisse


def auslagern_vorschau(orte, karte):
    """Folgenvorschau mit echten Pfaden: was am Mac frei wird, was bleibt, was hindert. Ändert nichts."""
    _a, plaene, hindernisse = _auslagern_plaene(orte, karte)
    liste = []
    for o, st, p in plaene:
        liste.append({'pfad': o.pfad, 'art': o.art, 'wer': o.wer, 'form': st.form, 'bytes': st.bytes_mac,
                      'dateien': len(p.rueckweg.dateien()) if p else st.dateien,
                      'gemeinsam': sum(e.bytes for e in p.rueckweg.dateien() if e.geteilt) if p else 0,
                      'geteilt': p.geteilt_bleibt if p else 0})
    return {'id': karte['id'], 'lager': str(orte.ablage / karte['id']), 'orte': liste,
            'bytes': sum(o['bytes'] for o in liste), 'hindernisse': hindernisse}


def auslagern(orte, karte, entfernen, links, f):
    """Prüfen, Rückweg schreiben, am Mac entfernen, Links setzen. f ist der Fortschritt des Auftrags."""
    if entfernen not in ENTFERNEN:
        raise ValueError('Unbekannte Wahl für die Kopie am Mac.')
    ziel = karte['id']
    a, plaene, hindernisse = _auslagern_plaene(orte, karte)
    if hindernisse:
        raise ValueError(hindernisse[0])
    wege = [(o, p.rueckweg) for o, _st, p in plaene]
    dateien = [(o, e) for o, r in wege for e in r.dateien()]
    gesamt = sum(e.bytes for _o, e in dateien)

    # 1. Prüfsummen am Mac und neu auf dem NAS, gleichzeitig
    f.stufe(PRUEFEN, gesamt + sum(e.bytes for _o, e in dateien if e.lager))
    erwartet = {e.lager: e.sha256 for _o, e in dateien if e.lager}
    nas, fehler = {}, []

    def nas_lauf():
        try:
            nas.update(nas_pruefsummen(orte, f'{orte.nas_wurzel}/{ziel}', str(orte.ablage / ziel), sorted(erwartet), f))
        except BaseException as x:   # noqa: BLE001 - auch ein Abbruch kommt im Hauptlauf an
            fehler.append(x)
    t = threading.Thread(target=nas_lauf, daemon=True)
    t.start()
    try:
        for o, e in dateien:
            if sha256_datei(pfad_am_ort(o, e), f) != e.sha256:
                raise ValueError(f'{e.rel} am Mac weicht vom Hauptlager ab. Es wurde nichts verändert.')
    finally:
        t.join()
    if fehler:
        raise fehler[0]
    for rel, h in erwartet.items():
        if nas.get(rel) != h:
            raise ValueError(f'{rel} im Hauptlager passt nicht mehr zu seiner Prüfsumme. Es wurde nichts verändert.')

    # 2. Rückweg schreiben und gegenlesen
    f.stufe(RUECKWEG_SCHREIBEN)
    jetzt, rechner = time.time(), socket.gethostname()
    for _o, r in wege:
        r.zeit, r.rechner, r.entfernt, r.links, r.papierkorb = jetzt, rechner, entfernen, bool(links), []
    rueckweg_schreiben(orte, ziel, [r for _o, r in wege])

    # 3. Kopie am Mac entfernen: ab hier läuft der Auftrag zu Ende
    f.stufe(ENTFERNEN_MAC)
    f.unumkehrbar()
    for o, r in wege:
        r.papierkorb = _entfernen(o, r, entfernen)

    # 4. Links aufs Hauptlager am alten Ort
    if links:
        f.stufe(LINKS)
        for o, r in wege:
            links_anlegen(orte, ziel, o, r)

    # 5. Rückweg mit den Orten im Papierkorb nachtragen
    f.stufe(NACHTRAGEN)
    rueckweg_schreiben(orte, ziel, [r for _o, r in wege])
    frei = sum(e.bytes for _o, e in dateien)
    return (f'Alle Prüfsummen gleich. {gb(frei)} frei am Mac'
            + (' nach dem Leeren des Papierkorbs.' if entfernen == 'papierkorb' else '.')
            + (' Am alten Ort liegen Links aufs Hauptlager.' if links else ''))


def _entfernen(o, r, entfernen):
    """Kopie am Ort entfernen. Papierkorb: der Ort als Ganzes (bei Muster je Datei), dazu je Datei im gemeinsamen
    Speicher; Rückgabe: [{pfad, bytes}] der Teile im Papierkorb. Endgültig: genau die Einträge des Rückwegs."""
    eigene = [e for e in r.eintraege if not e.geteilt]
    if entfernen == 'papierkorb':
        teile = [(pfad_am_ort(o, e), e.bytes) for e in r.eintraege if e.geteilt and e.typ == 'datei']
        if o.muster:
            teile += [(pfad_am_ort(o, e), e.bytes) for e in eigene if e.typ in ('datei', 'link')]
        else:
            teile.append((o.pfad, sum(e.bytes for e in eigene if e.typ == 'datei')))
        ergebnis = []
        for pfad, b in teile:
            if os.path.lexists(pfad):
                ergebnis.append({'pfad': schalter.in_den_papierkorb(pfad), 'bytes': b})
        return ergebnis
    for e in r.eintraege:
        if e.typ in ('datei', 'link'):
            p = pfad_am_ort(o, e)
            if os.path.lexists(p):
                os.unlink(p)
    if o.art == 'datei' or o.muster:
        return []
    ordner = sorted((pfad_am_ort(o, e) for e in eigene if e.typ == 'ordner'), key=lambda p: -p.count('/'))
    for p in ordner + [os.path.normpath(o.pfad)]:
        _leeren_ordner_entfernen(p)
    return []


def _leeren_ordner_entfernen(p):
    try:
        for n in os.listdir(p):
            if orte_mac.ignoriert(n):
                os.unlink(os.path.join(p, n))
        os.rmdir(p)
    except OSError:
        pass   # nicht leer: was dort sonst liegt, gehört nicht zum Modell und bleibt


def links_anlegen(orte, ziel, o, r):
    """Am alten Ort denselben Aufbau, jede Datei als Link auf ihr Gegenstück im Hauptlager."""
    for e in sorted((e for e in r.eintraege if e.typ == 'ordner'), key=lambda e: e.rel.count('/')):
        Path(pfad_am_ort(o, e)).mkdir(parents=True, exist_ok=True)
    for e in r.eintraege:
        if e.typ == 'ordner':
            continue
        p = Path(pfad_am_ort(o, e))
        p.parent.mkdir(parents=True, exist_ok=True)
        if os.path.lexists(p):
            if not p.is_symlink():
                raise ValueError(f'Am alten Ort liegt wieder eine echte Datei {e.rel}; sie bleibt unverändert.')
            p.unlink()
        if e.typ == 'link':
            os.symlink(e.ziel, p)
        elif e.lager:
            os.symlink(str(orte.ablage / ziel / e.lager), p)
        else:
            _schreiben(p, rueckweg.inhalt_von(e), e)


def _schreiben(p, daten, e):
    teil = Path(str(p) + TEIL)
    teil.write_bytes(daten)
    os.chmod(teil, e.modus or 0o644)
    os.replace(teil, p)


# ── Zurückholen ──
def _holen_ort(orte, karte, a):
    """(Ort, Rückweg, alt): der letzte ausgelagerte Ort (Rückweg), sonst ein bekannter alter Ort am Mac ohne Kopie (Links
    aufs Hauptlager, oder leer: Zuordnung und Steckbrief nennen ihn), sonst neu je Fach."""
    vorhanden = {o.pfad: o for o in _orte(orte, karte, a)}
    groesse = lambda rel: ablage.groesse(orte.ablage, a.ziel, rel)  # noqa: E731
    for d in sorted(a.rueckwege, key=lambda d: -float(d.get('zeit') or 0)):
        r = rueckweg.aus_dict(d)
        o = vorhanden.get(os.path.normpath(r.pfad)) or orte_mac.OrtAmMac(r.pfad, r.art, r.muster, r.wer, 'rueckweg')
        if orte_mac.stand(o, orte.ablage, _fremd(o)).form != 'kopie':
            return o, r, True
    for form in ('links', 'fehlt'):
        for o in vorhanden.values():
            if orte_mac.stand(o, orte.ablage).form == form:
                return o, rueckweg.neu_fuer_lager(a, o, groesse), True
    o = neuer_ort(orte, karte, a)
    return o, rueckweg.neu_fuer_lager(a, o, groesse), False


def neuer_ort(orte, karte, a):
    """Wohin ein Modell kommt, das nie am Mac lag (orte.toml, [holen])."""
    f, ordner = karte['id'].split('/', 1)
    if karte.get('lmsFaehig'):
        return orte_mac.OrtAmMac(str(orte.lmstudio / lmstudio.ordnername(karte['id'], a.herkunft)), 'lmstudio', wer='LM Studio')
    if a.art == 'hf' and a.fassung and a.herkunft.count('/') == 1 and orte.holen.hf_cache:
        name = 'models--' + a.herkunft.replace('/', '--')
        return orte_mac.OrtAmMac(str(orte.holen.hf_cache / name), 'hf', wer=quellen.genutzt_von(str(orte.holen.hf_cache), orte.genutzt))
    if not orte.holen.ordner:
        raise ValueError('In orte.toml fehlt unter [holen] der Ordner für Modelle, die nie am Mac lagen.')
    return orte_mac.OrtAmMac(str(orte.holen.ordner / f / ordner), 'ordner', wer=quellen.genutzt_von(str(orte.holen.ordner), orte.genutzt))


def _noch_zu_holen(o, r):
    """Dateien des Rückwegs, die am Ort noch nicht als gleich große echte Datei liegen."""
    fehlt = []
    for e in r.dateien():
        p = pfad_am_ort(o, e)
        if not (os.path.isfile(p) and not os.path.islink(p) and os.path.getsize(p) == e.bytes):
            fehlt.append(e)
    return fehlt


def _frei(pfad):
    p = Path(pfad)
    while not p.exists() and p != p.parent:
        p = p.parent
    return shutil.disk_usage(p).free


def holen_vorschau(orte, karte):
    _lager_pruefen(orte)
    ziel = karte['id']
    schalter._ziel_pruefen(ziel)
    a = _abgelegt(orte, ziel)
    if not a or not a.ok:
        return {'id': ziel, 'hindernisse': ['Das Modell liegt nicht geprüft im Hauptlager.']}
    o, r, alt = _holen_ort(orte, karte, a)
    noetig = sum(e.bytes for e in _noch_zu_holen(o, r))
    frei = _frei(o.pfad)
    hindernisse = []
    if frei - noetig < orte.holen.reserve:
        hindernisse.append(f'Zu wenig Platz am Mac: frei {gb(frei)}, danach blieben {gb(max(frei - noetig, 0))}, '
                           f'die Reserve ist {gb(orte.holen.reserve)}.')
    if not alt and orte_mac.stand(o, orte.ablage).form == 'kopie':
        hindernisse.append(f'Am Ziel {o.pfad} liegt schon etwas.')
    return {'id': ziel, 'lager': str(orte.ablage / ziel), 'pfad': o.pfad, 'art': o.art, 'wer': o.wer, 'alt': alt,
            'links': orte_mac.stand(o, orte.ablage).form in ('links', 'gemischt'), 'bytes': noetig, 'frei': frei,
            'reserve': orte.holen.reserve, 'hindernisse': hindernisse}


def zurueckholen(orte, karte, f):
    """Jede Datei vom Hauptlager an ihren Ort, geprüft; Links werden echte Dateien; der Aufbau wie im Rückweg."""
    v = holen_vorschau(orte, karte)
    if v['hindernisse']:
        raise ValueError(v['hindernisse'][0])
    ziel = karte['id']
    a = _abgelegt(orte, ziel)
    o, r, _alt = _holen_ort(orte, karte, a)
    f.stufe(PLATZ)
    fehlt = _noch_zu_holen(o, r)
    f.stufe(KOPIEREN_MAC, sum(e.bytes for e in fehlt))
    for e in sorted((e for e in r.eintraege if e.typ == 'ordner'), key=lambda e: e.rel.count('/')):
        p = Path(pfad_am_ort(o, e))
        p.mkdir(parents=True, exist_ok=True)
        if e.modus:
            os.chmod(p, e.modus)
    for e in r.dateien():
        _holen_datei(orte, ziel, o, e, f)
    f.stufe(AUFBAU)
    for e in r.eintraege:
        if e.typ != 'link':
            continue
        p = Path(pfad_am_ort(o, e))
        if os.path.lexists(p):
            if not p.is_symlink():
                raise ValueError(f'Am Ort liegt eine echte Datei statt des Links {e.rel}; sie bleibt unverändert.')
            if os.readlink(p) == e.ziel:
                continue
            p.unlink()
        p.parent.mkdir(parents=True, exist_ok=True)
        os.symlink(e.ziel, p)
    return f'{gb(sum(e.bytes for e in fehlt))} vom Hauptlager geholt, jede Datei geprüft. Das Hauptlager behält alles.'


def _holen_datei(orte, ziel, o, e, f):
    p = Path(pfad_am_ort(o, e))
    if p.is_file() and not p.is_symlink():
        if p.stat().st_size == e.bytes and sha256_datei(p) == e.sha256:
            return    # liegt schon richtig da (etwa nach einem abgebrochenen Lauf)
        raise ValueError(f'Am Ort liegt eine andere Datei {e.rel}; sie bleibt unverändert.')
    p.parent.mkdir(parents=True, exist_ok=True)
    teil = Path(str(p) + TEIL)
    try:
        h = hashlib.sha256()
        with open(teil, 'wb') as aus:
            if e.lager:
                with open(orte.ablage / ziel / e.lager, 'rb') as ein:
                    while block := ein.read(BLOCK):
                        f.pruefen()
                        h.update(block)
                        aus.write(block)
                        f(len(block))
            else:
                daten = rueckweg.inhalt_von(e)
                h.update(daten)
                aus.write(daten)
            aus.flush()
            os.fsync(aus.fileno())
        if h.hexdigest() != e.sha256:
            raise ValueError(f'{e.rel} kam verändert an. Die Datei am Ort bleibt, wie sie war.')
        os.chmod(teil, e.modus or 0o644)
        if e.mtime:
            os.utime(teil, (e.mtime, e.mtime))
        os.replace(teil, p)
    finally:
        if teil.exists():
            teil.unlink()


# ── Übertragen ins Hauptlager ──
def _uebertragen_quelle(orte, karte):
    for o in _orte(orte, karte, None):
        st = orte_mac.stand(o, orte.ablage)
        if st.form == 'kopie':
            wurzel = quellen.snapshot(o.pfad) if o.art == 'hf' else Path(o.pfad)
            return o, wurzel, quellen.messen(wurzel, o.muster)
    return None, None, None


def uebertragen_vorschau(orte, karte):
    _lager_pruefen(orte)
    ziel = karte['id']
    schalter._ziel_pruefen(ziel)
    hindernisse = []
    if (orte.ablage / ziel).exists():
        hindernisse.append('Im Hauptlager liegt schon ein Ordner mit diesem Namen.')
    if lauf.laufend(orte.protokoll) == ziel:
        hindernisse.append('Der Ablage-Lauf kopiert dieses Modell gerade.')
    o, _w, m = _uebertragen_quelle(orte, karte)
    if not o:
        hindernisse.append('Am Mac liegt keine echte Kopie dieses Modells.')
    frei = shutil.disk_usage(orte.ablage).free if ablage.erreichbar(orte.ablage) else 0
    return {'id': ziel, 'lager': str(orte.ablage / ziel), 'pfad': o.pfad if o else '', 'wer': o.wer if o else '',
            'bytes': m.bytes if m else 0, 'dateien': m.dateien if m else 0, 'frei': frei, 'hindernisse': hindernisse}


def uebertragen(orte, karte, f):
    """Kopie am Mac ins Hauptlager: kopieren mit Prüfsumme beim Lesen, das NAS rechnet nach, Steckbrief und
    Prüfsummen wie beim Ablage-Lauf, erst dann unter dem richtigen Namen. Am Mac ändert sich nichts."""
    v = uebertragen_vorschau(orte, karte)
    if v['hindernisse']:
        raise ValueError(v['hindernisse'][0])
    ziel = karte['id']
    fach, ordner = ziel.split('/', 1)
    o, wurzel, m = _uebertragen_quelle(orte, karte)
    name = f'.{ordner}{TEIL}-{uuid.uuid4().hex[:8]}'
    teil, teil_nas = orte.ablage / fach / name, f'{orte.nas_wurzel}/{fach}/{name}'
    summen = {}
    try:
        f.stufe(KOPIEREN_LAGER, m.bytes)
        for rel, echt in m.liste:
            if Path(rel).is_absolute() or '..' in Path(rel).parts:
                raise ValueError(f'Unzulässiger Dateiname: {rel}')
            aus_pfad = teil / rel
            aus_pfad.parent.mkdir(parents=True, exist_ok=True)
            h = hashlib.sha256()
            with open(echt, 'rb') as ein, open(aus_pfad, 'wb') as aus:
                while block := ein.read(BLOCK):
                    f.pruefen()
                    h.update(block)
                    aus.write(block)
                    f(len(block))
            summen[rel] = h.hexdigest()
        f.stufe(PRUEFEN_NAS, m.bytes)
        nas = nas_pruefsummen(orte, teil_nas, str(teil), sorted(summen), f)
        for rel, h in summen.items():
            if nas.get(rel) != h:
                raise ValueError(f'{rel} kam im Hauptlager verändert an.')
        f.stufe(STECKBRIEF)
        (teil / 'pruefsummen.sha256').write_text(''.join(f'{summen[r]}  ./{r}\n' for r in sorted(summen)), encoding='utf-8')
        (teil / 'steckbrief.toml').write_text(steckbrief(ziel, karte, o, wurzel, m), encoding='utf-8')
        f.unumkehrbar()
        os.rename(teil, orte.ablage / ziel)
    except BaseException:
        if teil.exists() and orte.nas and orte.nas_wurzel:
            try:   # das Halbe kommt in den Papierkorb des Hauptlagers, nie endgültig weg
                schalter._nas_verschieben(orte, teil_nas, f'{orte.nas_wurzel}/#recycle/{fach}/{name}')
            except ValueError:
                pass
        raise
    return f'{gb(m.bytes)} liegen 1:1 im Hauptlager, mit Steckbrief und Prüfsummen. Am Mac hat sich nichts geändert.'


def steckbrief(ziel, karte, o, wurzel, m):
    fach, ordner = ziel.split('/', 1)
    hf = o.art == 'hf'
    werte = {'name': ordner, 'faehigkeit': fach, 'art': 'hf' if hf else 'ordner',
             'herkunft': karte.get('herkunft') or lmstudio.ordnername(ziel, ''),
             'fassung': Path(wurzel).name if hf else '', 'quelle_mac': str(wurzel)}
    zeilen = ['# Steckbrief eines abgelegten KI-Modells (Ablage ki-modelle, docs/dienste/ki-modelle-ablegen.md)']
    zeilen += [f'{k} = {json.dumps(v, ensure_ascii=False)}' for k, v in werte.items()]
    zeilen += [f'dateien = {m.dateien}', f'bytes = {m.bytes}',
               f'abgelegt_am = "{time.strftime("%Y-%m-%d %H:%M")}"', 'genutzt_von = "offen"', 'strom_sha256 = ""',
               'pruefung = "ok"', 'abgelegt_von = "Modelllager"']
    return '\n'.join(zeilen) + '\n'
