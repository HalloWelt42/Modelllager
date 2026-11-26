"""Doppel finden: gleiche Dateien an mehreren Orten.

- LM Studio hat eine eigene Kopie eines Modells der Ablage oder einer Quelle am Mac (Namen und Größen gleich)
- in der Ablage teilen verschiedene Modellordner Dateien mit gleicher Prüfsumme
- weitere bekannte Orte am Mac (orte.toml) und dieselbe Zielmappe aus zwei Quellen
"""
from collections import defaultdict

from .modell import Doppel

GRENZE_DATEI = 1_000_000       # kleinere gemeinsame Dateien (Konfiguration, Tokenizer) zählen nicht als Doppel
GRENZE_MODELL = 50_000_000


def gleiche_dateien(a, b):
    """(Name, Größe) aus zwei Listen, die in beiden gleich vorkommen."""
    vergleich = dict(b)
    return [(p, g) for p, g in a if g and vergleich.get(p) == g]


def mit_kopie(gewichte, kopie, wo, aufloesung=''):
    gleich = gleiche_dateien(gewichte, kopie)
    if not gleich:
        return None
    ganz = len(gleich) == len(gewichte)
    return Doppel('gleich' if ganz else 'teile', wo, sum(g for _, g in gleich), 'Namen und Größen gleich',
                  [p for p, _ in gleich], aufloesung=aufloesung)


def ueberzaehlig_im_lager(abgelegt, groesse, zusammengelegt=lambda a, b: False):
    """Platz, den gleiche Dateien im Lager mehrfach belegen: je Prüfsumme (Anzahl der Modelle - 1) mal die Größe.
    Paarweise gezählt wäre eine Datei in vier Ordnern sechsmal doppelt. Zusammengelegte Ordner teilen sich die Datei
    schon (harter Link) und zählen nicht mit."""
    nach_hash = defaultdict(set)
    for ziel, a in abgelegt.items():
        for h, p in a.summen:
            nach_hash[h].add((ziel, p))
    summe = 0
    for orte in nach_hash.values():
        ziele = sorted({z for z, _ in orte})
        if len(ziele) < 2:
            continue
        g = groesse(*next(iter(orte)))
        if g < GRENZE_DATEI:
            continue
        getrennt = [z for i, z in enumerate(ziele) if not any(zusammengelegt(z, y) for y in ziele[:i])]
        summe += (len(getrennt) - 1) * g
    return summe


def in_der_ablage(abgelegt, groesse):
    """{ziel: [Doppel]} für Modellordner, die Dateien mit gleicher Prüfsumme teilen. groesse(ziel, pfad) misst."""
    nach_hash = defaultdict(list)
    for ziel, a in abgelegt.items():
        for h, p in a.summen:
            nach_hash[h].append((ziel, p))
    geteilt = defaultdict(lambda: defaultdict(lambda: [0, []]))
    for orte in nach_hash.values():
        ziele = {z for z, _ in orte}
        if len(ziele) < 2:
            continue
        g = groesse(*orte[0])
        if g < GRENZE_DATEI:
            continue
        for z in ziele:
            name = next(p for zz, p in orte if zz == z)
            for anderes in ziele - {z}:
                eintrag = geteilt[z][anderes]
                eintrag[0] += g
                eintrag[1].append(name)
    ergebnis = defaultdict(list)
    for z, andere in geteilt.items():
        for anderes, (b, namen) in sorted(andere.items()):
            if b > GRENZE_MODELL:
                ergebnis[z].append(Doppel('teile', anderes, b, 'gleiche Prüfsummen je Datei', sorted(namen),
                                          mit=anderes, aufloesung='zusammenlegen'))
    return ergebnis
