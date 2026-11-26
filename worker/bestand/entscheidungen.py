"""Entscheidungen des Nutzers, die nicht aus den Dateien ablesbar sind (im Speicher der App).

- arbeitskopie: die eigene Kopie in LM Studio ist gewollt und gilt nicht mehr als Doppel
- vorgemerkt: soll in LM Studio, sobald es abgelegt ist (oder am Mac liegt)
- zusammengelegt: zwei Modellordner der Ablage teilen ihre gleichen Dateien als harte Verweise
"""
ART = 'bestand_entscheidung'


class Entscheidungen:
    def __init__(self, store):
        self.store = store

    def _hat(self, schluessel):
        try:
            self.store.get(ART, schluessel)
            return True
        except ValueError:
            return False

    def _setzen(self, schluessel, an):
        if an:
            self.store.put(ART, {'id': schluessel})
        else:
            self.store.remove(ART, schluessel)

    def arbeitskopie(self, ziel):
        return self._hat('arbeitskopie:' + ziel)

    def arbeitskopie_setzen(self, ziel, an=True):
        self._setzen('arbeitskopie:' + ziel, an)

    def vorgemerkt(self, ziel):
        return self._hat('vorgemerkt:' + ziel)

    def vormerken(self, ziel, an=True):
        self._setzen('vorgemerkt:' + ziel, an)

    def alle_vorgemerkt(self):
        return [d['id'].split(':', 1)[1] for d in self.store.all(ART) if d['id'].startswith('vorgemerkt:')]

    def zusammengelegt(self, a, b):
        return self._hat('zusammengelegt:' + '|'.join(sorted((a, b))))

    def zusammenlegen_merken(self, a, b):
        self._setzen('zusammengelegt:' + '|'.join(sorted((a, b))), True)
