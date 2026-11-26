"""Mehrfach vorhandene Modelle (KI-49): Fassungen je Grundmodell, Aufräumvorschlag, Einordnung des Katalogs.

Rechnet beim Abruf aus dem gespeicherten Bestand und der Wissensbibliothek, damit eine neue Einstufung sofort wirkt
(ohne neue Erfassung). Ändert nichts; Entfernen liegt in schalter.py.

Regeln des Vorschlags (vom Nutzer abgenommen, KI-49):
1. Bleibt: Original des Herstellers, alles in LM Studio oder von einer App genutzt, eigene Umwandlungen, Ableitungen.
2. Weg: leere Ordner; fremde Umwandlungen in einem selbst erzeugbaren Format, wenn das Original da ist.
3. Sonst bleibt je Format die beste Fassung: bekannter Umwandler vor unbekanntem Dritten, dann die höhere Stufe.
"""
import re
from dataclasses import asdict, dataclass, field

from .namen import familie as familie_von


@dataclass
class Vorschlag:
    weg: bool
    grund: str


@dataclass
class Gruppe:
    schluessel: str        # fähigkeit|Vergleichsschlüssel
    f: str
    name: str
    hersteller: str
    original: str
    originalDa: bool
    originalFehlt: bool
    bekannt: bool          # steht in der Wissensbibliothek
    ids: list
    bytes: int
    spart: int
    vorschlag: dict = field(default_factory=dict)   # id -> Vorschlag


def gruppen_schluessel(karte, wissen):
    return f'{karte["f"]}|{wissen.schluessel(karte["familie"])}' if karte.get('familie') else ''


def _original_da(liste, wissen):
    return any(wissen.stufe(k['anbieter']) == 'hersteller' and k['ablage'] != 'leer' for k in liste)


def vorschlagen(liste, wissen):
    v, offen = {}, []
    original = _original_da(liste, wissen)
    for k in liste:
        stufe = wissen.stufe(k['anbieter'])
        if k['ablage'] == 'leer':
            v[k['id']] = Vorschlag(True, 'leerer Ordner')
        elif k['lms'] or k.get('vorgemerkt'):
            v[k['id']] = Vorschlag(False, 'in LM Studio')
        elif k.get('genutzt'):
            v[k['id']] = Vorschlag(False, f'genutzt von {k["genutzt"]}')
        elif stufe == 'hersteller':
            v[k['id']] = Vorschlag(False, 'Original des Herstellers')
        elif stufe == 'eigen':
            v[k['id']] = Vorschlag(False, 'eigene Umwandlung')
        elif k['id'] in wissen.ableitungen:
            v[k['id']] = Vorschlag(False, 'eigenes Training, kein Ersatz')
        elif original and k['marken'][:1] and k['marken'][0] in wissen.selbst_erzeugbar:
            v[k['id']] = Vorschlag(True, 'selbst erzeugbar aus dem Original')
        else:
            offen.append(k)

    def rang(k):
        return 1 if wissen.stufe(k['anbieter']) == 'umwandler' else 0
    nach_art = {}
    for k in offen:
        nach_art.setdefault(k['marken'][0] if k['marken'] else '', []).append(k)
    for liste_art in nach_art.values():
        liste_art.sort(key=lambda k: (-rang(k), -k['bytes'], k['id']))
        beste, *rest = liste_art
        v[beste['id']] = Vorschlag(False, 'beste Fassung dieser Art' if rest else 'einzige Fassung dieser Art')
        for k in rest:
            if rang(k) < rang(beste):
                v[k['id']] = Vorschlag(True, f'unbekannter Dritter, {beste["anbieter"]} liegt schon da')
            else:
                stufe = ' '.join(beste['marken'][1:]) or 'die größere'
                v[k['id']] = Vorschlag(True, f'kleinere Stufe, {stufe} liegt schon da')
    return v


def gruppen(karten, wissen):
    """Alle Grundmodelle mit mehr als einer Fassung."""
    nach = {}
    for k in karten:
        s = gruppen_schluessel(k, wissen)
        if s:
            nach.setdefault(s, []).append(k)
    ergebnis = []
    for s, liste in nach.items():
        if len(liste) < 2:
            continue
        f, fam = s.split('|', 1)
        g = wissen.grundmodelle.get(fam)
        vorschlag = vorschlagen(liste, wissen)
        da = _original_da(liste, wissen)
        name = g.name if g and g.name else min((k['name'] for k in liste), key=len)
        ergebnis.append(Gruppe(
            s, f, name, g.hersteller if g else '', g.original if g else '', da, bool(g and g.original) and not da,
            bool(g), [k['id'] for k in liste], sum(k['bytes'] for k in liste),
            sum(k['bytes'] for k in liste if vorschlag[k['id']].weg), vorschlag))
    ergebnis.sort(key=lambda g: (-g.spart, -g.bytes, g.schluessel))
    return ergebnis


def anreichern(daten, wissen):
    """Kopie des gespeicherten Bestands mit Herkunft je Karte und den Gruppen (der Speicher bleibt unverändert)."""
    karten = [dict(k) for k in daten['karten']]
    for k in karten:
        k['stufe'] = wissen.stufe(k['anbieter'])
        k['eingestuft'] = wissen.eingestuft(k['anbieter'])
        k['grundmodell'] = gruppen_schluessel(k, wissen)
    gs = gruppen(karten, wissen)
    mehrfach = {i for g in gs for i in g.ids}
    for k in karten:
        if k['id'] not in mehrfach:
            k['grundmodell'] = ''
    kleinere_stufen(karten)
    return {**daten, 'karten': karten, 'grundmodelle': [asdict(g) for g in gs]}


def bits(marken):
    """Stufe in Bit aus den Marken: bf16 und fp16 16, fp32 32, 8bit 8, mxfp8 8, Q4 K M 4; 0 ohne Angabe."""
    best = 0
    for m in marken[1:]:
        t = m.lower().replace(' ', '')
        if t in ('bf16', 'fp16', 'f16'):
            b = 16
        elif t in ('fp32', 'f32'):
            b = 32
        elif re.fullmatch(r'(mx)?fp8', t):
            b = 8
        elif re.fullmatch(r'\d+bit', t):
            b = int(t[:-3])
        elif re.match(r'(t|i)?q\d', t):
            b = int(re.match(r'(?:t|i)?q(\d)', t).group(1))
        else:
            b = 0
        best = max(best, b)
    return best


def kleinere_stufen(karten):
    """16-Bit-Fassungen (und größer), zu denen eine kleinere Stufe desselben Grundmodells im selben Format da ist
    ("16b-Varianten", KI-47): je Karte `bits` und `kleinere` (die Ids der kleineren Fassungen)."""
    je = {}
    for k in karten:
        k['bits'] = bits(k.get('marken', []))
        if k.get('grundmodell'):
            je.setdefault(k['grundmodell'], []).append(k)
    for k in karten:
        k['kleinere'] = [x['id'] for x in je.get(k.get('grundmodell'), [])
                         if x is not k and k['bits'] >= 16 and 0 < x['bits'] < k['bits']
                         and x.get('marken', [''])[:1] == k.get('marken', [''])[:1]] if k['bits'] >= 16 else []


def katalog_einordnen(eintrag, karten, wissen):
    """Herkunft eines Katalogeintrags und ob sein Grundmodell schon im Bestand liegt."""
    repo = eintrag.get('repo', '')
    anbieter, _, name = repo.partition('/')
    stufe = wissen.stufe(anbieter)
    fam = wissen.schluessel(familie_von(name or repo))
    gleich = [k for k in karten if k.get('familie') and wissen.schluessel(k['familie']) == fam]
    if not gleich and len(fam) > 4:
        # ähnlich: längste Familie des Bestands, die im Namen steckt (etwa "qwen3tts12hz1.7b" in "...1.7bbase")
        treffer = sorted((k for k in karten if k.get('familie') and len(k['familie']) > 4 and k['familie'] in fam),
                         key=lambda k: -len(k['familie']))
        if treffer:
            ziel = wissen.schluessel(treffer[0]['familie'])
            gleich = [k for k in karten if k.get('familie') and wissen.schluessel(k['familie']) == ziel
                      and k['f'] == treffer[0]['f']]
    art = {'mlx': 'MLX', 'gguf': 'GGUF'}.get(str(eintrag.get('format', '')).lower(), '')
    original = _original_da(gleich, wissen)
    return {**eintrag, 'stufe': stufe, 'eingestuft': wissen.eingestuft(anbieter), 'schonDa': len(gleich),
            'grundmodell': gruppen_schluessel(gleich[0], wissen) if gleich else '',
            'selbstUmwandelbar': bool(gleich) and stufe != 'hersteller' and original and art in wissen.selbst_erzeugbar,
            'originalFehlt': bool(gleich) and stufe == 'hersteller' and not original}
