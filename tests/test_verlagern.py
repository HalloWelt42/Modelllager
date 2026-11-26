"""KI-47: Auslagern ins Hauptlager, Übertragen, Zurückholen, Aufträge. Nur Wegwerfdateien in einem Probeordner."""
import hashlib
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'worker'))

from store import Store  # noqa: E402
from bestand import ablage, erfassung, orte as orte_modul, orte_mac, rueckweg, schalter, verlagern  # noqa: E402
from bestand.entscheidungen import Entscheidungen  # noqa: E402
from bestand.vorgaenge import Vorgaenge  # noqa: E402


class Fortschritt:
    def __init__(self):
        self.bytes, self.stufen, self.fest = 0, [], False

    def __call__(self, n):
        self.bytes += n

    def stufe(self, name, gesamt=None):
        self.stufen.append(name)

    def unumkehrbar(self):
        self.fest = True

    def pruefen(self):
        pass


def baum(wurzel):
    """Aufbau eines Ordners zum Vergleich: Ordner, Dateien mit Prüfsumme, Links mit ihrem Text."""
    wurzel = Path(wurzel)
    ergebnis = {}
    for cur, dirs, names in os.walk(wurzel):
        for n in dirs + names:
            p = Path(cur) / n
            rel = str(p.relative_to(wurzel))
            if p.is_symlink():
                ergebnis[rel] = ('link', os.readlink(p))
            elif p.is_dir():
                ergebnis[rel] = ('ordner',)
            else:
                ergebnis[rel] = ('datei', hashlib.sha256(p.read_bytes()).hexdigest())
    return ergebnis


class Probe(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = Path(self.tmp.name)
        self.lager, self.mac, self.lms, self.korb = t / 'lager', t / 'mac', t / 'lms', t / 'papierkorb'
        for p in (self.lager / 'bild', self.lager / 'text', self.mac, self.lms, self.korb):
            p.mkdir(parents=True)
        self.zuordnung = t / 'zuordnung.tsv'
        self.zuordnung.write_text('# Kopf\n', encoding='utf-8')
        self.orte = orte_modul.aus_text(f'''
[ablage]
wurzel = "{self.lager}"
zuordnung = "{self.zuordnung}"
protokoll = "{t / 'lauf.log'}"
[lmstudio]
modelle = "{self.lms}"
[holen]
reserve_gb = 0
hf_cache = "{self.mac / 'hf'}"
ordner = "{self.mac / 'neu'}"
''')
        patcher = mock.patch.object(schalter, 'in_den_papierkorb', side_effect=self.wegwerfen)
        patcher.start()
        self.addCleanup(patcher.stop)

    def tearDown(self):
        self.tmp.cleanup()

    def wegwerfen(self, pfad):
        ziel = self.korb / f'{len(list(self.korb.iterdir()))}-{Path(pfad).name}'
        shutil.move(pfad, ziel)
        return str(ziel)

    def ablegen(self, ziel, dateien, art='ordner', fassung='', herkunft=''):
        ordner = self.lager / ziel
        ordner.mkdir(parents=True)
        zeilen = []
        for n, inhalt in dateien.items():
            (ordner / n).parent.mkdir(parents=True, exist_ok=True)
            (ordner / n).write_bytes(inhalt)
            zeilen.append(f'{hashlib.sha256(inhalt).hexdigest()} *./{n}')   # Binärform wie openssl dgst -r
        (ordner / 'pruefsummen.sha256').write_text('\n'.join(zeilen) + '\n', encoding='utf-8')
        (ordner / 'steckbrief.toml').write_text(
            f'art = "{art}"\nfassung = "{fassung}"\nherkunft = "{herkunft}"\ndateien = {len(dateien)}\n'
            f'bytes = {sum(len(i) for i in dateien.values())}\npruefung = "ok"\n', encoding='utf-8')

    def zuordnen(self, art, pfad, ziel):
        with open(self.zuordnung, 'a', encoding='utf-8') as f:
            f.write(f'{art}\t{pfad}\t{ziel}\therkunft\tbehalten\n')


class Ordner(Probe):
    DATEIEN = {'model.safetensors': b'G' * 3000, 'config.json': b'{"a": 1}', 'sub/tok.json': b'tok'}

    def setUp(self):
        super().setUp()
        self.ablegen('bild/acme--Bild-4bit', self.DATEIEN)
        self.quelle = self.mac / 'bild' / 'bild-4bit'
        for n, i in self.DATEIEN.items():
            (self.quelle / n).parent.mkdir(parents=True, exist_ok=True)
            (self.quelle / n).write_bytes(i)
        self.zuordnen('ordner', self.quelle, 'bild/acme--Bild-4bit')
        self.karte = {'id': 'bild/acme--Bild-4bit', 'lmsOrdner': '', 'lmsFaehig': False}

    def test_vorschau_nennt_ort_und_platz(self):
        v = verlagern.auslagern_vorschau(self.orte, self.karte)
        self.assertEqual(v['hindernisse'], [])
        self.assertEqual(v['orte'][0]['pfad'], str(self.quelle))
        self.assertEqual(v['bytes'], sum(len(i) for i in self.DATEIEN.values()))

    def test_auslagern_mit_links_und_zurueckholen_stellt_alles_wieder_her(self):
        vorher = baum(self.quelle)
        f = Fortschritt()
        meldung = verlagern.auslagern(self.orte, self.karte, 'papierkorb', True, f)
        self.assertIn('Alle Prüfsummen gleich', meldung)
        self.assertTrue(f.fest)
        for n in self.DATEIEN:     # am alten Ort nur noch Links aufs Hauptlager
            p = self.quelle / n
            self.assertTrue(p.is_symlink())
            self.assertEqual(os.readlink(p), str(self.lager / 'bild/acme--Bild-4bit' / n))
        self.assertEqual(orte_mac.stand(orte_mac.OrtAmMac(str(self.quelle), 'ordner'), self.lager).form, 'links')
        wege = rueckweg.aus_text((self.lager / 'bild/acme--Bild-4bit/rueckweg.json').read_text(encoding='utf-8'))
        self.assertEqual(wege[0].entfernt, 'papierkorb')
        self.assertEqual(len(wege[0].papierkorb), 1)
        self.assertTrue(Path(wege[0].papierkorb[0]['pfad']).exists())

        v = verlagern.holen_vorschau(self.orte, self.karte)
        self.assertTrue(v['alt'])
        self.assertTrue(v['links'])
        verlagern.zurueckholen(self.orte, self.karte, Fortschritt())
        self.assertEqual(baum(self.quelle), vorher)
        self.assertTrue((self.lager / 'bild/acme--Bild-4bit/model.safetensors').exists())   # Hauptlager behält alles

    def test_abweichung_am_mac_aendert_nichts(self):
        (self.quelle / 'model.safetensors').write_bytes(b'X' * 3000)   # gleiche Größe, anderer Inhalt
        vorher = baum(self.quelle)
        with self.assertRaisesRegex(ValueError, 'weicht vom Hauptlager ab'):
            verlagern.auslagern(self.orte, self.karte, 'endgueltig', False, Fortschritt())
        self.assertEqual(baum(self.quelle), vorher)
        self.assertFalse((self.lager / 'bild/acme--Bild-4bit/rueckweg.json').exists())

    def test_verfaelschtes_hauptlager_aendert_nichts(self):
        (self.lager / 'bild/acme--Bild-4bit/model.safetensors').write_bytes(b'Y' * 3000)
        vorher = baum(self.quelle)
        with self.assertRaisesRegex(ValueError, 'passt nicht mehr zu seiner Prüfsumme'):
            verlagern.auslagern(self.orte, self.karte, 'endgueltig', False, Fortschritt())
        self.assertEqual(baum(self.quelle), vorher)

    def test_grosse_datei_nicht_im_lager_ist_hindernis(self):
        (self.quelle / 'extra.bin').write_bytes(b'Z' * (rueckweg.INLINE_GRENZE + 1))
        v = verlagern.auslagern_vorschau(self.orte, self.karte)
        self.assertTrue(any('extra.bin liegt nicht im Lager' in h for h in v['hindernisse']))
        with self.assertRaises(ValueError):
            verlagern.auslagern(self.orte, self.karte, 'papierkorb', True, Fortschritt())
        self.assertTrue((self.quelle / 'model.safetensors').is_file())

    def test_kleine_datei_nur_am_mac_steht_im_rueckweg(self):
        (self.quelle / 'notiz.txt').write_bytes(b'nur am Mac')
        vorher = baum(self.quelle)
        verlagern.auslagern(self.orte, self.karte, 'endgueltig', False, Fortschritt())
        self.assertFalse(self.quelle.exists())
        verlagern.zurueckholen(self.orte, self.karte, Fortschritt())
        self.assertEqual(baum(self.quelle), vorher)

    def test_erfassung_zeigt_mac_und_ausgelagert(self):
        def karte():
            with mock.patch('bestand.lmstudio.liste', return_value=[]):
                b = erfassung.erfassen(self.orte, Entscheidungen(Store(Path(self.tmp.name) / f'd{time.time_ns()}')), messe_belegung=False)
            return next(k for k in b.karten if k.id == 'bild/acme--Bild-4bit')
        k = karte()
        self.assertTrue(k.mac)
        self.assertFalse(k.ausgelagert)
        self.assertEqual(k.macBytes, sum(len(i) for i in self.DATEIEN.values()))
        verlagern.auslagern(self.orte, self.karte, 'papierkorb', True, Fortschritt())
        k = karte()
        self.assertFalse(k.mac)
        self.assertTrue(k.ausgelagert)
        self.assertEqual(k.macOrte[0].form, 'links')
        self.assertEqual(k.papierkorb, sum(len(i) for i in self.DATEIEN.values()))


class Cache(Probe):
    """Hugging-Face-Cache des Maschinenraums: Daten im gemeinsamen Speicher huggingface/blobs/xx/<hash>."""

    def setUp(self):
        super().setUp()
        self.hf = self.mac / 'hf'
        self.speicher = self.hf / 'blobs'
        self.inhalt = {'transformer/model.safetensors': b'T' * 5000, 'config.json': b'{"x": 2}', 'vae/vae.bin': b'V' * 4000}
        self.ablegen('bild/Qwen--Bild', self.inhalt, art='hf', fassung='abc123', herkunft='Qwen/Bild')
        self.modell = self.hf / 'models--Qwen--Bild'
        self.anderes = self.hf / 'models--Qwen--Anderes'
        for i, (n, inhalt) in enumerate(self.inhalt.items()):
            h = hashlib.sha256(inhalt).hexdigest()
            geteilt = self.speicher / h[:2] / h
            geteilt.parent.mkdir(parents=True, exist_ok=True)
            geteilt.write_bytes(inhalt)
            eigener = self.modell / 'blobs' / f'b{i}'
            eigener.parent.mkdir(parents=True, exist_ok=True)
            os.symlink(f'../../blobs/{h[:2]}/{h}', eigener)
            snap = self.modell / 'snapshots/abc123' / n
            snap.parent.mkdir(parents=True, exist_ok=True)
            os.symlink(os.path.relpath(eigener, snap.parent), snap)
        (self.modell / 'refs').mkdir()
        (self.modell / 'refs/main').write_text('abc123')
        # ein anderes Modell benutzt die VAE mit
        h = hashlib.sha256(self.inhalt['vae/vae.bin']).hexdigest()
        (self.anderes / 'blobs').mkdir(parents=True)
        os.symlink(f'../../blobs/{h[:2]}/{h}', self.anderes / 'blobs/vae')
        self.vae = self.speicher / h[:2] / h
        self.zuordnen('hf', self.modell, 'bild/Qwen--Bild')
        self.karte = {'id': 'bild/Qwen--Bild', 'lmsOrdner': '', 'lmsFaehig': False}

    def test_mitbenutzte_datei_bleibt_und_alles_kommt_genau_zurueck(self):
        vorher_modell, vorher_speicher = baum(self.modell), baum(self.speicher)
        v = verlagern.auslagern_vorschau(self.orte, self.karte)
        self.assertEqual(v['hindernisse'], [])
        self.assertEqual(v['orte'][0]['geteilt'], 4000)
        self.assertEqual(v['bytes'], 5000 + len(b'{"x": 2}') + len('abc123'))
        verlagern.auslagern(self.orte, self.karte, 'endgueltig', False, Fortschritt())
        wege = rueckweg.aus_text((self.lager / 'bild/Qwen--Bild/rueckweg.json').read_text(encoding='utf-8'))
        geteilt = [e for e in wege[0].eintraege if e.geteilt]
        self.assertEqual(sorted(e.lager for e in geteilt), ['config.json', 'transformer/model.safetensors'])
        self.assertTrue(all(not e.inhalt for e in geteilt))      # aus dem Hauptlager, nicht im Rückweg
        self.assertFalse(self.modell.exists())
        self.assertTrue(self.vae.exists())          # vom anderen Modell mitbenutzt
        self.assertEqual(sum(1 for p in self.speicher.rglob('*') if p.is_file()), 1)
        verlagern.zurueckholen(self.orte, self.karte, Fortschritt())
        self.assertEqual(baum(self.modell), vorher_modell)
        self.assertEqual(baum(self.speicher), vorher_speicher)
        self.assertEqual((self.modell / 'snapshots/abc123/transformer/model.safetensors').read_bytes(), b'T' * 5000)

    def test_links_laufen_ueber_den_gemeinsamen_speicher_ins_lager(self):
        verlagern.auslagern(self.orte, self.karte, 'papierkorb', True, Fortschritt())
        snap = self.modell / 'snapshots/abc123/transformer/model.safetensors'
        self.assertEqual(snap.read_bytes(), b'T' * 5000)     # Kette: Snapshot -> blobs -> Speicher -> Hauptlager
        self.assertTrue(os.path.realpath(snap).startswith(os.path.realpath(self.lager)))
        self.assertTrue(self.vae.is_file() and not self.vae.is_symlink())


class Uebertragen(Probe):
    def test_kopie_nur_in_lm_studio_kommt_ins_hauptlager_und_laesst_sich_dann_auslagern(self):
        ordner = self.lms / 'acme' / 'Text-4bit'
        ordner.mkdir(parents=True)
        (ordner / 'model.safetensors').write_bytes(b'M' * 2000)
        (ordner / 'config.json').write_bytes(b'{}')
        karte = {'id': 'text/acme--Text-4bit', 'lmsOrdner': 'acme/Text-4bit', 'lmsFaehig': True, 'herkunft': 'acme/Text-4bit'}
        v = verlagern.uebertragen_vorschau(self.orte, karte)
        self.assertEqual(v['hindernisse'], [])
        verlagern.uebertragen(self.orte, karte, Fortschritt())
        a = ablage.lesen(self.lager)['text/acme--Text-4bit']
        self.assertTrue(a.ok)
        self.assertEqual(dict((p, h) for h, p in a.summen)['model.safetensors'], hashlib.sha256(b'M' * 2000).hexdigest())
        self.assertTrue((ordner / 'model.safetensors').is_file())       # am Mac unverändert
        self.assertFalse(any(p.name.startswith('.') for p in (self.lager / 'text').iterdir()))
        verlagern.auslagern(self.orte, karte, 'papierkorb', True, Fortschritt())
        self.assertTrue((ordner / 'model.safetensors').is_symlink())

    def test_vorhandenes_im_hauptlager_ist_hindernis(self):
        self.ablegen('text/acme--Da', {'a.bin': b'a'})
        (self.lms / 'acme' / 'Da').mkdir(parents=True)
        (self.lms / 'acme' / 'Da' / 'a.bin').write_bytes(b'a')
        v = verlagern.uebertragen_vorschau(self.orte, {'id': 'text/acme--Da', 'lmsOrdner': 'acme/Da'})
        self.assertTrue(v['hindernisse'])


class Neu(Probe):
    def test_nie_am_mac_kommt_im_aufbau_des_caches(self):
        self.ablegen('bild/Qwen--Neu', {'config.json': b'{}', 'unet/w.safetensors': b'W' * 100}, art='hf',
                     fassung='f00', herkunft='Qwen/Neu')
        karte = {'id': 'bild/Qwen--Neu', 'lmsOrdner': '', 'lmsFaehig': False}
        v = verlagern.holen_vorschau(self.orte, karte)
        self.assertFalse(v['alt'])
        self.assertEqual(v['pfad'], str(self.mac / 'hf' / 'models--Qwen--Neu'))
        verlagern.zurueckholen(self.orte, karte, Fortschritt())
        ort = self.mac / 'hf' / 'models--Qwen--Neu'
        self.assertEqual((ort / 'refs/main').read_text(), 'f00')
        self.assertEqual((ort / 'snapshots/f00/unet/w.safetensors').read_bytes(), b'W' * 100)

    def test_bekannter_alter_ort_geht_vor_dem_neuen(self):
        self.ablegen('bild/acme--Alt', {'w.bin': b'w' * 10})
        alt = self.mac / 'woanders' / 'alt'
        self.zuordnen('ordner', alt, 'bild/acme--Alt')      # der Ort ist bekannt, liegt aber nicht mehr am Mac
        karte = {'id': 'bild/acme--Alt', 'lmsOrdner': '', 'lmsFaehig': False}
        v = verlagern.holen_vorschau(self.orte, karte)
        self.assertTrue(v['alt'])
        self.assertEqual(v['pfad'], str(alt))
        verlagern.zurueckholen(self.orte, karte, Fortschritt())
        self.assertEqual((alt / 'w.bin').read_bytes(), b'w' * 10)

    def test_lm_faehiges_kommt_nach_lm_studio(self):
        self.ablegen('text/acme--Klein-GGUF', {'klein-Q4_K_M.gguf': b'q' * 50}, herkunft='acme/Klein-GGUF')
        karte = {'id': 'text/acme--Klein-GGUF', 'lmsOrdner': '', 'lmsFaehig': True}
        verlagern.zurueckholen(self.orte, karte, Fortschritt())
        self.assertEqual((self.lms / 'acme/Klein-GGUF/klein-Q4_K_M.gguf').read_bytes(), b'q' * 50)

    def test_zu_wenig_platz_ist_hindernis(self):
        self.ablegen('text/acme--Gross', {'g.gguf': b'g'})
        o = orte_modul.aus_text(f'''
[ablage]
wurzel = "{self.lager}"
[lmstudio]
modelle = "{self.lms}"
[holen]
reserve_gb = 1000000
''')
        v = verlagern.holen_vorschau(o, {'id': 'text/acme--Gross', 'lmsOrdner': '', 'lmsFaehig': True})
        self.assertIn('Zu wenig Platz', v['hindernisse'][0])


class Auftraege(unittest.TestCase):
    def test_einer_laeuft_die_anderen_warten_und_wartende_lassen_sich_abbrechen(self):
        with tempfile.TemporaryDirectory() as t:
            store = Store(t)
            v = Vorgaenge(store)
            frei = threading.Event()
            reihenfolge = []

            def erster(f):
                f.stufe('Eins', 10)
                frei.wait(5)
                reihenfolge.append('erster')
                return 'ok'
            a = v.starten('auslagern', 'Erster', 10, erster, modell='bild/a--a')
            b = v.starten('auslagern', 'Zweiter', 10, lambda f: reihenfolge.append('zweiter'), modell='bild/b--b')
            c = v.starten('auslagern', 'Dritter', 10, lambda f: reihenfolge.append('dritter'), modell='bild/c--c')
            with self.assertRaises(ValueError):
                v.starten('auslagern', 'Doppelt', 10, lambda f: None, modell='bild/a--a')
            time.sleep(0.2)
            stand = {d['id']: d for d in v.liste()}
            self.assertEqual(stand[a['id']]['zustand'], 'laeuft')
            self.assertEqual(stand[b['id']]['zustand'], 'wartet')
            v.abbrechen(c['id'])
            frei.set()
            for _ in range(50):
                if {d['zustand'] for d in v.liste()} <= {'fertig', 'abgebrochen'}:
                    break
                time.sleep(0.05)
            stand = {d['id']: d for d in v.liste()}
            self.assertEqual(reihenfolge, ['erster', 'zweiter'])
            self.assertEqual(stand[c['id']]['zustand'], 'abgebrochen')
            self.assertEqual(stand[a['id']]['schritte'], ['Eins'])
            store.db.close()


class Pruefsummen(unittest.TestCase):
    def test_beide_formen_werden_gelesen(self):
        h = 'a' * 64
        self.assertEqual(ablage.summen_aus_text(f'{h}  ./x.bin\n{h} *./y.bin\nkaputt\n'), [(h, 'x.bin'), (h, 'y.bin')])


if __name__ == '__main__':
    unittest.main()
