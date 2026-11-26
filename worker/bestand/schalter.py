"""Die einzigen Änderungen am Bestand. Jede prüft ihre Bedingungen vorher und löscht nie Modelldaten endgültig.

- freischalten: LM-Studio-Ordner mit symbolischen Verweisen je Datei (wie `lms import -l`, auch für MLX-Ordner)
- herausnehmen: nur diese Verweise entfernen; echte Dateien bleiben
- durch_verweis_ersetzen: eigene Kopie in LM Studio gegen die Prüfsummen der Ablage prüfen, in den Papierkorb, Verweise
- zusammenlegen: gleiche Dateien zweier Modellordner der Ablage auf dem NAS als harte Verweise
- entfernen (KI-49): eine Fassung aus dem Bestand nehmen. Der Ordner der Ablage kommt in den Papierkorb der Freigabe
  (#recycle auf dem NAS), die Zeile der Zuordnung wird auskommentiert (gleiche Länge, der laufende Ablage-Lauf
  überspringt sie sofort), eine Quelle auf der internen SSD kommt über den Finder in den Papierkorb. Quellen auf der
  externen Platte oder SD-Karte bleiben liegen. Alles lässt sich zurücknehmen, nur der Papierkorb des Macs über den Finder.
"""
import hashlib
import os
import re
import shlex
import time
from dataclasses import dataclass
from pathlib import Path

from . import ablage, befehle, lauf, lmstudio, quellen
from .modell import LMS_FAEHIG, VERWALTUNG

BLOCK = 64 * 1024 * 1024


def _innerhalb(pfad, wurzel):
    p, w = os.path.realpath(pfad), os.path.realpath(wurzel)
    return p.startswith(w.rstrip('/') + '/')


def _zuordnung(orte, ziel):
    return next((z for z in quellen.zuordnung_lesen(orte.zuordnung) if z.ziel == ziel), None)


def _abgelegt(orte, ziel):
    ordner = orte.ablage / ziel
    if not (ordner / 'steckbrief.toml').is_file():
        return None
    a = ablage.steckbrief_lesen(ziel, ordner / 'steckbrief.toml')
    a.summen = ablage.summen_lesen(ordner / 'pruefsummen.sha256')
    return a


def quelle_waehlen(orte, ziel):
    """Woher LM Studio liest: Arbeitskopie auf der internen SSD (schnell), sonst die geprüfte Ablage. None: noch nicht da."""
    z = _zuordnung(orte, ziel)
    if z and quellen.ort_art(z.quelle, z.danach) in ('ssd', 'mac') and z.pfad.exists():
        return 'mac', quellen.messen(quellen.wurzel(z), z.muster).liste
    a = _abgelegt(orte, ziel)
    if a and a.ok and a.summen and (orte.ablage / ziel).is_dir():
        return 'ablage', [(p, str(orte.ablage / ziel / p)) for _h, p in a.summen if Path(p).name not in VERWALTUNG]
    return None, []


def lms_ordner_fuer(orte, ziel, herkunft):
    ordner = orte.lmstudio / lmstudio.ordnername(ziel, herkunft)
    if not _innerhalb(ordner, orte.lmstudio) and ordner.resolve() != orte.lmstudio.resolve():
        raise ValueError('Der Ordner für LM Studio läge außerhalb des Modellordners.')
    return ordner


def verweise_anlegen(ordner, liste):
    ordner = Path(ordner)
    for rel, echt in liste:
        if Path(rel).is_absolute() or '..' in Path(rel).parts:
            raise ValueError(f'Unzulässiger Dateiname: {rel}')
        ziel = ordner / rel
        if ziel.is_symlink():
            if os.readlink(ziel) == echt:
                continue
            ziel.unlink()
        elif ziel.exists():
            raise ValueError(f'In LM Studio liegt schon eine echte Datei {rel}. Sie bleibt unverändert.')
        ziel.parent.mkdir(parents=True, exist_ok=True)
        os.symlink(echt, ziel)


def freischalten(orte, ziel, herkunft, faehigkeit):
    if faehigkeit not in LMS_FAEHIG:
        raise ValueError('LM Studio lädt diese Art von Modell nicht.')
    art, liste = quelle_waehlen(orte, ziel)
    if not art:
        return {'zustand': 'vorgemerkt'}
    ordner = lms_ordner_fuer(orte, ziel, herkunft)
    verweise_anlegen(ordner, liste)
    return {'zustand': 'an', 'quelle': art, 'ordner': str(ordner)}


def herausnehmen(orte, lms_name):
    ordner = orte.lmstudio / lms_name
    if not lms_name or not _innerhalb(ordner, orte.lmstudio) or not ordner.is_dir():
        raise ValueError('Das Modell liegt nicht in LM Studio.')
    o = lmstudio.lesen(orte.lmstudio).get(lms_name)
    if o and o.form != 'verweis':
        raise ValueError('In LM Studio liegt eine eigene Kopie. Herausnehmen würde Daten löschen; '
                         'über das Doppel-Zeichen lässt sie sich durch Verweise ersetzen.')
    for cur, dirs, names in os.walk(ordner, topdown=False):
        for name in names:
            p = Path(cur) / name
            if p.is_symlink():
                p.unlink()
            elif name in ('.DS_Store',) or name.startswith('._'):
                p.unlink()
        for d in dirs:
            try:
                (Path(cur) / d).rmdir()
            except OSError:
                pass
    for leer in (ordner, ordner.parent):
        try:
            if leer.resolve() != orte.lmstudio.resolve():
                ds = leer / '.DS_Store'
                if ds.exists() and len(list(leer.iterdir())) == 1:
                    ds.unlink()
                leer.rmdir()
        except OSError:
            break
    return {'zustand': 'aus'}


def sha256(pfad, schritt):
    h = hashlib.sha256()
    with open(pfad, 'rb') as f:
        while block := f.read(BLOCK):
            h.update(block)
            schritt(len(block))
    return h.hexdigest()


def ersetzen_vorpruefung(orte, ziel, lms_name):
    """Was durch Verweise ersetzt würde. Fehler, wenn nicht alles sicher in der Ablage liegt."""
    a = _abgelegt(orte, ziel)
    if not a or not a.ok:
        raise ValueError('Das Modell ist noch nicht geprüft abgelegt.')
    o = lmstudio.lesen(orte.lmstudio).get(lms_name)
    if not o:
        raise ValueError('Das Modell liegt nicht in LM Studio.')
    summen = {p: h for h, p in a.summen}
    echte = [d for d in o.dateien if not d.verweis]
    fehlt = [d.rel for d in echte if d.rel not in summen]
    if fehlt:
        raise ValueError('Diese Dateien aus LM Studio fehlen in der Ablage, darum bleibt die Kopie: ' + ', '.join(fehlt[:5]))
    return a, o, summen, echte


def in_den_papierkorb(pfad):
    """Über den Finder, damit "Zurücklegen" geht. Nie endgültig löschen. Gibt den Ort im Papierkorb zurück (leer, wenn
    der Finder ihn nicht nennt)."""
    skript = f'tell application "Finder" to return POSIX path of ((delete (POSIX file {_applescript(str(pfad))})) as alias)'
    r = befehle.ausfuehren('osascript', '-e', skript, zeit=120)
    if not r or r.returncode != 0:
        raise ValueError('Der Finder konnte die Kopie nicht in den Papierkorb legen. Es wurde nichts verändert.')
    return (r.stdout or '').strip()


def _applescript(text):
    return '"' + text.replace('\\', '\\\\').replace('"', '\\"') + '"'


def durch_verweis_ersetzen(orte, ziel, lms_name, schritt):
    a, o, summen, echte = ersetzen_vorpruefung(orte, ziel, lms_name)
    for d in echte:
        if sha256(o.pfad / d.rel, schritt) != summen[d.rel]:
            raise ValueError(f'{d.rel} weicht von der Ablage ab. Die Kopie bleibt unverändert.')
    for d in echte:
        in_den_papierkorb(o.pfad / d.rel)
    # genau die Dateien, die LM Studio vorher hatte (die Ablage kann weitere Stufen desselben Modells enthalten)
    verweise_anlegen(o.pfad, [(d.rel, str(orte.ablage / ziel / d.rel)) for d in echte])
    frei = sum(d.bytes for d in echte)
    return f'{len(echte)} Dateien liegen im Papierkorb, LM Studio liest jetzt aus der Ablage. Frei nach dem Leeren: {frei} Bytes.'


def zusammenlegen_plan(orte, ziel, mit):
    """Paare (Datei in mit, gleiche Datei in ziel, Prüfsumme) mit gleicher Prüfsumme."""
    if lauf.laufend(orte.protokoll):
        raise ValueError('Der Ablage-Lauf ist gerade aktiv. Zusammenlegen geht erst, wenn er fertig ist.')
    a, b = _abgelegt(orte, ziel), _abgelegt(orte, mit)
    if not (a and b and a.ok and b.ok):
        raise ValueError('Beide Modelle müssen geprüft abgelegt sein.')
    von_a = {}
    for h, p in a.summen:
        von_a.setdefault(h, p)
    return [(p, von_a[h], h) for h, p in b.summen if h in von_a]


def zusammenlegen(orte, ziel, mit, schritt):
    """Auf dem NAS: jede gleiche Datei von `mit` wird ein harter Verweis auf die von `ziel`, nach Prüfung beider Summen."""
    if not orte.nas or not orte.nas_wurzel:
        raise ValueError('In orte.toml fehlt der Zugang zum NAS.')
    plan = zusammenlegen_plan(orte, ziel, mit)
    q = shlex.quote
    for p_mit, p_ziel, h in plan:
        quelle = f'{orte.nas_wurzel}/{ziel}/{p_ziel}'
        kopie = f'{orte.nas_wurzel}/{mit}/{p_mit}'
        befehl = (f'set -e; a={q(quelle)}; b={q(kopie)}; '
                  f'[ "$(stat -c %i "$a")" = "$(stat -c %i "$b")" ] && echo schon && exit 0; '
                  f'[ "$(sha256sum "$a" | cut -d" " -f1)" = {q(h)} ] && [ "$(sha256sum "$b" | cut -d" " -f1)" = {q(h)} ] '
                  f'&& ln -f "$a" "$b" && echo ok')
        antwort = befehle.ssh(orte.nas, befehl, zeit=3600).strip()
        if antwort not in ('ok', 'schon'):
            raise ValueError(f'{p_mit}: Prüfsumme auf dem NAS weicht ab oder NAS nicht erreichbar. Bisher Zusammengelegtes bleibt gültig.')
        schritt(ablage.groesse(orte.ablage, mit, p_mit))
    return f'{len(plan)} Dateien teilen sich jetzt den Platz auf dem NAS.'


# ── Entfernen (KI-49) ──
GUELTIGES_ZIEL = re.compile(r'^[a-z0-9-]+/[^/]+$')


@dataclass
class Schritt:
    art: str      # ablage, zuordnung, mac, bleibt
    text: str
    pfad: str
    bytes: int = 0


def _ziel_pruefen(ziel):
    if not GUELTIGES_ZIEL.match(ziel or '') or '..' in ziel or ziel.startswith('#'):
        raise ValueError(f'Unzulässiges Modell: {ziel}')


def _zuordnung_zeilen(datei, ziel):
    """(Nummer ab 1, Zeile) aller nicht auskommentierten Zeilen der Zuordnung für dieses Ziel."""
    if not datei or not Path(datei).is_file():
        return []
    treffer = []
    for nr, zeile in enumerate(Path(datei).read_text(encoding='utf-8').split('\n'), 1):
        t = zeile.split('\t')
        if zeile and not zeile.startswith('#') and len(t) >= 5 and t[2] == ziel:
            treffer.append((nr, zeile))
    return treffer


def entfernen_plan(orte, karte):
    """Folgenvorschau: was mit einer Fassung geschieht. Fehler mit Grund, wenn sie bleiben muss."""
    ziel = karte['id']
    _ziel_pruefen(ziel)
    if karte.get('lms') or karte.get('vorgemerkt'):
        raise ValueError('Liegt in LM Studio. Erst dort herausnehmen, dann entfernen.')
    if karte.get('genutzt'):
        raise ValueError(f'Wird von {karte["genutzt"]} genutzt und bleibt.')
    if lauf.laufend(orte.protokoll) == ziel:
        raise ValueError('Wird gerade abgelegt. Entfernen geht erst, wenn dieses Modell fertig ist.')
    schritte = []
    zeilen = _zuordnung_zeilen(orte.zuordnung, ziel)
    for nr, _zeile in zeilen:
        schritte.append(Schritt('zuordnung', 'wird nicht mehr abgelegt, die Zeile der Zuordnung wird auskommentiert',
                                f'{orte.zuordnung}: Zeile {nr}'))
    if (orte.ablage / ziel).is_dir():
        if not orte.nas or not orte.nas_wurzel:
            raise ValueError('In orte.toml fehlt der Zugang zum NAS.')
        schritte.append(Schritt('ablage', 'kommt in den Papierkorb der Ablage', f'{orte.nas_wurzel}/{ziel}',
                                karte.get('bytes', 0) if karte.get('ablage') == 'ok' else 0))
    for nr, zeile in zeilen:
        t = zeile.split('\t')
        pfad = Path(t[1]).expanduser()
        art = quellen.ort_art(t[1], t[4])
        if not pfad.exists():
            continue
        if art in ('ssd', 'mac'):
            schritte.append(Schritt('mac', 'Quelle am Mac kommt über den Finder in den Papierkorb', str(pfad),
                                    0 if karte.get('ablage') == 'ok' else karte.get('bytes', 0)))
        else:
            schritte.append(Schritt('bleibt', 'Quelle bleibt liegen, sie wird nur nicht abgelegt', str(pfad),
                                    0 if karte.get('ablage') == 'ok' else karte.get('bytes', 0)))
    if not schritte:
        raise ValueError('Für dieses Modell gibt es weder einen Ordner in der Ablage noch eine Zeile der Zuordnung.')
    return schritte


def zuordnung_auskommentieren(datei, ziel, jetzt=None):
    """Zeilen des Ziels in der Zuordnung mit # beginnen lassen, an Ort und Stelle und in gleicher Länge: der laufende
    Ablage-Lauf liest die Datei zeilenweise und überspringt sie dann. Am Ende ein Vermerk. Rückgabe für die Rücknahme."""
    zeit = time.strftime('%d.%m.%Y %H:%M', time.localtime(jetzt))
    ergebnis = []
    with open(datei, 'r+b') as f:
        daten = f.read()
        versatz = 0
        for nr, zeile in enumerate(daten.split(b'\n'), 1):
            t = zeile.decode('utf-8', errors='replace').split('\t')
            if zeile and not zeile.startswith(b'#') and len(t) >= 5 and t[2] == ziel:
                f.seek(versatz)
                f.write(b'#')
                ergebnis.append({'zeile': zeile[1:].decode('utf-8'), 'zeichen': zeile[:1].decode('utf-8'), 'nr': nr})
            versatz += len(zeile) + 1
        if ergebnis:
            f.seek(0, 2)
            vermerk = ''.join(f'# Modelllager {zeit}: Zeile {e["nr"]} auskommentiert ({ziel}), vorher "{e["zeichen"]}", '
                              f'zurücknehmen in der App\n' for e in ergebnis)
            f.write((b'' if daten.endswith(b'\n') else b'\n') + vermerk.encode('utf-8'))
    return ergebnis


def zuordnung_zuruecknehmen(datei, ziel, eintraege, jetzt=None):
    """Auskommentierte Zeilen wiederherstellen (gleiche Länge, an Ort und Stelle)."""
    zeit = time.strftime('%d.%m.%Y %H:%M', time.localtime(jetzt))
    offen = {e['zeile']: e['zeichen'] for e in eintraege}
    erledigt = 0
    with open(datei, 'r+b') as f:
        daten = f.read()
        versatz = 0
        for zeile in daten.split(b'\n'):
            rest = zeile[1:].decode('utf-8', errors='replace')
            if zeile.startswith(b'#') and rest in offen:
                f.seek(versatz)
                f.write(offen.pop(rest).encode('utf-8'))
                erledigt += 1
            versatz += len(zeile) + 1
        if erledigt:
            f.seek(0, 2)
            f.write((b'' if daten.endswith(b'\n') else b'\n')
                    + f'# Modelllager {zeit}: {ziel} wieder aufgenommen\n'.encode('utf-8'))
    return erledigt


def _nas_verschieben(orte, von, nach):
    q = shlex.quote
    befehl = (f'set -e; a={q(von)}; z={q(nach)}; [ -d "$a" ] || {{ echo fehlt; exit 0; }}; '
              f'if [ -e "$z" ]; then z="$z--$(date +%Y%m%d-%H%M%S)"; fi; mkdir -p "$(dirname "$z")"; '
              f'mv "$a" "$z"; echo "ok $z"')
    antwort = befehle.ssh(orte.nas, befehl, zeit=120).strip()
    if antwort == 'fehlt':
        return ''
    if not antwort.startswith('ok '):
        raise ValueError('Das NAS hat nicht geantwortet. Der Ordner der Ablage ist unverändert.')
    return antwort[3:]


def entfernen(orte, karte, jetzt=None, merken=lambda r: None):
    """Plan ausführen: erst die Zuordnung (der Lauf greift nicht mehr zu), dann die Ablage, dann die Quelle am Mac.
    merken bekommt den Stand für die Rücknahme vor dem ersten Schritt und nach jedem Schritt, damit auch ein mittendrin
    gescheitertes Entfernen zurückgenommen werden kann. Rückgabe: was für die Rücknahme nötig ist."""
    ziel = karte['id']
    schritte = entfernen_plan(orte, karte)
    ruecknahme = {'id': ziel, 'name': karte.get('name', ziel), 'bytes': karte.get('bytes', 0),
                  'zeit': jetzt or time.time(), 'zuordnung': [], 'papierkorb': '', 'mac': []}
    merken(ruecknahme)
    if any(s.art == 'zuordnung' for s in schritte):
        ruecknahme['zuordnung'] = zuordnung_auskommentieren(orte.zuordnung, ziel, jetzt)
        merken(ruecknahme)
    if any(s.art == 'ablage' for s in schritte):
        ruecknahme['papierkorb'] = _nas_verschieben(orte, f'{orte.nas_wurzel}/{ziel}',
                                                    f'{orte.nas_wurzel}/#recycle/{ziel}')
        merken(ruecknahme)
    for s in schritte:
        if s.art == 'mac':
            in_den_papierkorb(s.pfad)
            ruecknahme['mac'].append(s.pfad)
            merken(ruecknahme)
    return ruecknahme


def zuruecknehmen(orte, r):
    """Zuordnung und Ablage wiederherstellen. Quellen im Papierkorb des Macs legt der Nutzer im Finder zurück."""
    ziel = r['id']
    _ziel_pruefen(ziel)
    if r.get('papierkorb'):
        ort = r['papierkorb']
        if not ort.startswith(f'{orte.nas_wurzel}/#recycle/'):
            raise ValueError('Unerwarteter Ort im Papierkorb der Ablage.')
        if (orte.ablage / ziel).exists():
            raise ValueError('In der Ablage liegt wieder ein Ordner mit diesem Namen. Es wurde nichts verändert.')
        if _nas_verschieben(orte, ort, f'{orte.nas_wurzel}/{ziel}') == '':
            raise ValueError('Der Ordner liegt nicht mehr im Papierkorb der Ablage (geleert?). Es wurde nichts verändert.')
    if r.get('zuordnung'):
        zuordnung_zuruecknehmen(orte.zuordnung, ziel, r['zuordnung'])
    return {'mac': r.get('mac', [])}
