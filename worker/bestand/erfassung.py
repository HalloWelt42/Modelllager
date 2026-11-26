"""Bestand zusammensetzen: Ablage, Zuordnung mit Quellen am Mac, LM Studio, Doppel, Belegung. Liest nur."""
import os
import time
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from . import ablage, belegung, doppel, lauf, lmstudio, orte_mac, quellen
from .modell import LMS_FAEHIG, Bestand, Doppel, Karte, Lauf, MacOrt
from .namen import familie, format_von, kurzname, marken, stufe_aus_config, stufen_aus_dateien, zerlegen

ORT_ANZEIGE = {'extern': 'externe Platte', 'sd': 'SD-Karte', 'ssd': 'interne SSD', 'mac': 'interne SSD'}


@dataclass
class Eintrag:
    ziel: str
    herkunft: str = ''
    ort: str = 'ablage'
    quelle_da: bool = False
    quelle: str = ''
    genutzt: str = ''
    bytes: int = 0
    dateien: int = 0
    formate: dict = field(default_factory=dict)
    gewichte: list | None = None
    ablage: str = 'wartet'
    fortschritt: float | None = None
    lms: lmstudio.LmOrdner | None = None
    doppelt: list = field(default_factory=list)
    stufen: list = field(default_factory=list)   # Quantisierungen aus den Dateien (GGUF-Namen, MLX-Bits)
    datentyp: str = ''                            # aus config.json, gilt nur ohne Stufe im Namen
    orte_mac: list = field(default_factory=list)  # [(OrtAmMac, Stand)]
    rueckwege: list = field(default_factory=list) # Rückwege aus dem Lager (rueckweg.json)


def stufen_ermitteln(namen, config_lesen):
    """(Stufen, Datentyp): Stufen aus den Dateinamen der GGUF-Gewichte, sonst die Bits aus config.json."""
    namen = [n.removeprefix('./') for n in namen]
    stufen = stufen_aus_dateien(namen)
    if stufen:
        return stufen, ''
    for rel in ('config.json', 'transformer/config.json'):
        if rel in namen:
            try:
                bits, typ = stufe_aus_config(config_lesen(rel))
            except OSError:
                bits, typ = '', ''
            if bits or typ:
                return ([bits] if bits else []), typ
    return [], ''


def stufen_der_ablage(orte, ziel, a):
    return stufen_ermitteln([p for _h, p in a.summen],
                            lambda rel: (orte.ablage / ziel / rel).read_text(encoding='utf-8', errors='replace'))


def erfassen(orte, entscheidungen, messe_belegung=True):
    abgelegt = ablage.lesen(orte.ablage)
    erreichbar = abgelegt is not None
    abgelegt = abgelegt or {}
    hinweise = [] if erreichbar else [f'Die Ablage ist nicht eingehängt ({orte.ablage}). Gezeigt wird, was am Mac liegt.']
    zuordnungen = quellen.zuordnung_lesen(orte.zuordnung)
    if orte.zuordnung and not zuordnungen:
        hinweise.append('Die Zuordnung des Ablage-Laufs ist nicht lesbar.')
    jetzt_laufend = lauf.laufend(orte.protokoll)

    eintraege = {}
    for z in zuordnungen:
        e = aus_zuordnung(z, abgelegt.get(z.ziel), jetzt_laufend, orte)
        if z.ziel in eintraege:   # dieselbe Zielmappe aus einer zweiten Quelle
            if e.quelle_da:        # eine Quelle, die der Ablage-Lauf schon weggelegt hat, ist kein Doppel mehr
                eintraege[z.ziel].doppelt.append(Doppel('gleich', ORT_ANZEIGE.get(e.ort, e.ort), e.bytes,
                                                        'Name gleich, Prüfsummen vergleicht der Ablage-Lauf'))
            continue
        eintraege[z.ziel] = e
    for ziel, a in abgelegt.items():
        if ziel not in eintraege:
            quelle_da = bool(a.quelle_mac) and Path(a.quelle_mac).exists()
            stufen, datentyp = stufen_der_ablage(orte, ziel, a)
            eintraege[ziel] = Eintrag(ziel, a.herkunft, 'ablage', quelle_da, a.quelle_mac, a.genutzt_von,
                                      a.bytes, a.dateien, formate_aus(a), None, 'ok' if a.ok else 'fehler',
                                      stufen=stufen, datentyp=datentyp)

    lms_einordnen(eintraege, lmstudio.lesen(orte.lmstudio), lmstudio.liste(orte.lms), abgelegt, orte)

    for ziel, liste in doppel.in_der_ablage(abgelegt, lambda z, p: ablage.groesse(orte.ablage, z, p)).items():
        if ziel in eintraege:
            for d in liste:
                if not entscheidungen.zusammengelegt(ziel, d.mit):
                    d.wo = 'Ablage: ' + zerlegen(d.mit)[2]
                    eintraege[ziel].doppelt.append(d)

    for w in orte.weitere:
        e = eintraege.get(w.ziel)
        if e and w.pfad.exists():
            d = doppel.mit_kopie(gewichte_von(e, abgelegt, orte), quellen.messen(quellen.snapshot(w.pfad)).gewichte,
                                 f'{w.wer} (eigene Kopie)')
            if d:
                e.doppelt.append(d)

    fremd = {}
    for e in eintraege.values():
        a = abgelegt.get(e.ziel)
        e.rueckwege = a.rueckwege if a else []
        e.orte_mac = orte_am_mac(orte, e, a, zuordnungen, fremd)

    karten = [karte(e, entscheidungen) for e in eintraege.values()]
    karten.sort(key=lambda k: (k.f, k.anbieter.lower(), k.name.lower()))
    frei = doppel.ueberzaehlig_im_lager(abgelegt, lambda z, p: ablage.groesse(orte.ablage, z, p), entscheidungen.zusammengelegt)
    frei += sum(d.bytes for k in karten for d in k.doppelt if not d.wo.startswith(('Ablage:', 'LM Studio')))
    return Bestand(time.time(), karten, belegung.messen(orte) if messe_belegung else [],
                   lauf_zusammenfassen(zuordnungen, eintraege, jetzt_laufend), erreichbar, hinweise, frei)


def orte_am_mac(orte, e, a, zuordnungen, fremd):
    """Orte des Modells am Mac mit ihrer Form. fremd merkt sich je Hugging-Face-Ort, was andere Modelle mitbenutzen."""
    ergebnis = []
    for o in orte_mac.orte_von(orte, e.ziel, a, zuordnungen, e.lms):
        if o.art == 'hf' and o.pfad not in fremd:
            fremd[o.pfad] = orte_mac.fremd_genutzt(o.pfad)
        ergebnis.append((o, orte_mac.stand(o, orte.ablage, fremd.get(o.pfad, frozenset()))))
    return ergebnis


def ausgelagert_bytes(rueckwege):
    return sum(x.get('bytes', 0) for r in rueckwege for x in r.get('eintraege', []) if x.get('typ') == 'datei')


def im_papierkorb(rueckwege):
    """Bytes ausgelagerter Kopien, deren Ort im Papierkorb des Macs noch da ist."""
    summe = 0
    for r in rueckwege:
        if r.get('entfernt') == 'papierkorb':
            summe += sum(t.get('bytes', 0) for t in r.get('papierkorb') or [] if os.path.lexists(t.get('pfad', '')))
    return summe


def aus_zuordnung(z, a, jetzt_laufend, orte):
    e = Eintrag(z.ziel, z.herkunft, quellen.ort_art(z.quelle, z.danach), z.pfad.exists(), str(z.pfad),
                quellen.genutzt_von(z.quelle, orte.genutzt))
    if a:
        e.bytes, e.dateien, e.formate = a.bytes, a.dateien, formate_aus(a)
        e.stufen, e.datentyp = stufen_der_ablage(orte, z.ziel, a)
        e.ablage = 'ok' if a.ok else 'fehler'
        if a.genutzt_von and a.genutzt_von != 'offen':
            e.genutzt = a.genutzt_von
    elif e.quelle_da:
        m = quellen.messen(quellen.wurzel(z), z.muster)
        e.bytes, e.dateien, e.formate, e.gewichte = m.bytes, m.dateien, m.formate, m.gewichte
        echt = dict(m.liste)
        e.stufen, e.datentyp = stufen_ermitteln(
            list(echt), lambda rel: Path(echt[rel]).read_text(encoding='utf-8', errors='replace'))
        e.ablage = 'laeuft' if z.ziel == jetzt_laufend else 'wartet'
        if e.ablage == 'laeuft' and m.bytes:
            e.fortschritt = min(lauf.schon_kopiert(orte.ablage, z.ziel) / m.bytes, 0.999)
    else:
        e.ablage = 'fehlt'
    return e


def formate_aus(a):
    zaehler = Counter(f for f in (format_von(p) for _h, p in a.summen) if f)
    return dict(zaehler)


def gewichte_von(e, abgelegt, orte):
    """Dateien mit Größe eines Eintrags: gemessen an der Quelle, sonst aus der Ablage (nur bei Bedarf, über das Netz)."""
    if e.gewichte is None:
        a = abgelegt.get(e.ziel)
        e.gewichte = ablage.gewichte(orte.ablage, a) if a else []
    return e.gewichte


def zeigt_auf(o, wurzeln):
    """True, wenn ein Verweis des LM-Studio-Ordners in einen der Ordner zeigt."""
    for d in o.dateien:
        if d.verweis:
            ziel = os.path.normpath(os.path.join(o.pfad, os.path.dirname(d.rel), d.verweis))
            if any(w and (ziel + '/').startswith(str(w).rstrip('/') + '/') for w in wurzeln):
                return True
    return False


def lms_einordnen(eintraege, ordner, lms_liste, abgelegt, orte):
    nach_name = {}
    for e in eintraege.values():
        nach_name.setdefault(lmstudio.ordnername(e.ziel, e.herkunft).lower(), e)
        nach_name.setdefault(e.ziel.split('/', 1)[1].lower().replace('--', '/', 1), e)
    for name, o in ordner.items():
        e = nach_name.get(name.lower()) or next(
            (x for x in eintraege.values() if zeigt_auf(o, [orte.ablage / x.ziel, x.quelle if x.quelle_da else ''])), None)
        if e:
            e.lms = o
            if o.form != 'verweis':
                wo = 'LM Studio (eigene Kopie)'
                d = doppel.mit_kopie(gewichte_von(e, abgelegt, orte), o.gross(), wo,
                                     'verweis' if e.ablage == 'ok' else '')
                if d:
                    e.doppelt.append(d)
            continue
        info = next((m for m in lms_liste if str(m.get('path', '')).lower().startswith(name.lower())), {})
        anbieter, repo = name.split('/', 1)
        klein = repo.lower()
        f = 'einbettung' if 'embedding' in klein or info.get('type') == 'embedding' else \
            'sehen' if 'vl' in klein.split('-') or info.get('vision') else 'text'
        stufen, datentyp = stufen_ermitteln(
            [d.rel for d in o.dateien], lambda rel, o=o: (o.pfad / rel).read_text(encoding='utf-8', errors='replace'))
        eintraege[f'{f}/{anbieter}--{repo}'] = Eintrag(
            f'{f}/{anbieter}--{repo}', name, 'lmstudio', True, str(o.pfad), '', o.bytes, len(o.dateien),
            dict(Counter(ff for ff in (format_von(d.rel) for d in o.dateien) if ff)), o.gross(), 'nein', lms=o,
            stufen=stufen, datentyp=datentyp)


def karte(e, entscheidungen):
    f, anbieter, modell = zerlegen(e.ziel)
    mk = marken(modell, anbieter, e.formate or {}, e.stufen, e.datentyp)
    lms_form = e.lms.form if e.lms else ''
    arbeitskopie = bool(e.lms) and lms_form != 'verweis' and entscheidungen.arbeitskopie(e.ziel)
    # Eine Kopie in LM Studio neben dem Hauptlager ist eine Arbeitskopie, kein Doppel (die Mac-Leuchte lagert sie aus).
    # Doppelt ist sie nur, wenn am Mac noch eine zweite echte Kopie liegt.
    kopien_am_mac = sum(1 for _o, st in e.orte_mac if st.bytes_mac)
    doppelt = [d for d in e.doppelt if not (d.aufloesung == 'verweis' and (arbeitskopie or kopien_am_mac < 2))]
    mac_bytes = sum(st.bytes_mac for _o, st in e.orte_mac)
    mac_orte = [MacOrt(o.pfad, o.art, o.wer, st.form, st.bytes_mac, st.bytes_lager, st.dateien) for o, st in e.orte_mac]
    return Karte(
        id=e.ziel, f=f, anbieter=anbieter, name=kurzname(modell), voll=modell, marken=mk, familie=familie(modell),
        bytes=e.bytes, dateien=e.dateien,
        ablage='leer' if e.dateien == 0 and e.ablage not in ('nein', 'fehlt') else e.ablage,
        ort=e.ort, mac=mac_bytes > 0, lms=bool(e.lms),
        lmsFaehig=f in LMS_FAEHIG and (bool({'GGUF', 'MLX'} & set(mk)) or e.ort == 'lmstudio'),
        herkunft=e.herkunft, genutzt=e.genutzt, quelleDa=e.quelle_da, fortschritt=e.fortschritt,
        lmsForm=lms_form, lmsOrdner=e.lms.name if e.lms else '', vorgemerkt=entscheidungen.vorgemerkt(e.ziel) and not e.lms,
        arbeitskopie=arbeitskopie, doppelt=doppelt, macBytes=mac_bytes, macOrte=mac_orte,
        ausgelagert=bool(e.rueckwege) and mac_bytes == 0, papierkorb=im_papierkorb(e.rueckwege),
        ausgelagertBytes=ausgelagert_bytes(e.rueckwege) if mac_bytes == 0 else 0)


def lauf_zusammenfassen(zuordnungen, eintraege, jetzt_laufend):
    ziele = {z.ziel for z in zuordnungen}
    zustand = Counter(eintraege[z].ablage for z in ziele if z in eintraege)
    offen = sum(eintraege[z].bytes for z in ziele if z in eintraege and eintraege[z].ablage in ('wartet', 'laeuft'))
    return Lauf(jetzt_laufend, len(ziele), zustand['ok'], zustand['wartet'] + zustand['laeuft'], zustand['fehler'], offen)
