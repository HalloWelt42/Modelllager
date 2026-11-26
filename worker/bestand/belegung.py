"""Belegung der Datenträger für die Ringe: NAS-Volumes über SSH, der Mac direkt.

Der Ring der Ablage fällt auf die eingehängte Freigabe zurück, wenn SSH nicht antwortet (etwa solange macOS der App
den Zugriff aufs lokale Netzwerk noch nicht erlaubt hat; die Freigabe läuft über das System).
"""
import shutil

from . import befehle
from .modell import Ringteil


def messen(orte):
    nas_pfade = [r.pfad for r in orte.ringe if r.art == 'nas']
    nas = {}
    if nas_pfade:
        for zeile in befehle.ssh(orte.nas, 'df -k ' + ' '.join(nas_pfade), zeit=15).splitlines()[1:]:
            f = zeile.split()
            if len(f) >= 6 and f[1].isdigit():
                nas[f[-1]] = (int(f[1]) * 1024, int(f[2]) * 1024)
    teile = []
    for r in orte.ringe:
        if r.art == 'nas' and (r.pfad in nas or not r.ablage):
            gesamt, belegt = nas.get(r.pfad, (0, 0))
            teile.append(Ringteil(r.name, r.art, gesamt, belegt, r.ablage, r.pfad in nas))
        else:
            try:
                d = shutil.disk_usage(orte.ablage if r.art == 'nas' else r.pfad)
                teile.append(Ringteil(r.name, r.art, d.total, d.used, r.ablage))
            except OSError:
                teile.append(Ringteil(r.name, r.art, 0, 0, r.ablage, False))
    return teile
