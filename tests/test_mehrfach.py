"""KI-49: Wissensbibliothek, Aufräumvorschlag, Katalog, Entfernen und Zurücknehmen. Nur künstliche Ordner."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'worker'))

from bestand import mehrfach, orte as orte_modul, schalter, wissen as wissen_modul  # noqa: E402


def karte(id, anbieter, marken, bytes, familie, ablage='ok', lms=False, genutzt='', name=None):
    f = id.split('/', 1)[0]
    return {'id': id, 'f': f, 'anbieter': anbieter, 'name': name or id.split('--', 1)[1], 'marken': marken,
            'bytes': bytes, 'familie': familie, 'ablage': ablage, 'lms': lms, 'genutzt': genutzt, 'vorgemerkt': False}


WISSEN = wissen_modul.aus_text(wissen_modul.VORGABE)


class Wissensbibliothek(unittest.TestCase):
    def test_vorgabe_und_stufen(self):
        self.assertEqual(WISSEN.stufe('Qwen'), 'hersteller')
        self.assertEqual(WISSEN.stufe('unsloth'), 'umwandler')
        self.assertEqual(WISSEN.stufe('mflux'), 'eigen')
        self.assertEqual(WISSEN.stufe('unbekannt'), 'dritte')
        self.assertFalse(WISSEN.eingestuft('unbekannt'))
        self.assertEqual(WISSEN.schluessel('qwen3235ba22bthireusspecialsplit'), 'qwen3235ba22b')

    def test_einstufen_schreibt_die_datei_und_liest_sie_gleich_zurueck(self):
        with tempfile.TemporaryDirectory() as t:
            w = wissen_modul.lesen(t)
            neu = wissen_modul.einstufen(w, 'nightmedia', 'umwandler')
            wieder = wissen_modul.lesen(t)
            self.assertEqual(wieder.stufe('nightmedia'), 'umwandler')
            self.assertEqual(wieder.herkunft, neu.herkunft)
            self.assertEqual(wieder.grundmodelle, {k: v for k, v in w.grundmodelle.items()})
            self.assertEqual(wieder.ableitungen, w.ableitungen)
            with self.assertRaises(ValueError):
                wissen_modul.einstufen(w, 'x', 'eigen')

    def test_kaputte_datei_meldet_klar(self):
        with self.assertRaisesRegex(ValueError, 'wissen.toml'):
            wissen_modul.aus_text('[herkunft\n')


class Vorschlag(unittest.TestCase):
    def test_flux_original_da_fremde_umwandlungen_selbst_erzeugbar(self):
        liste = [karte('bild/black-forest-labs--flux-3-image-klein', 'black-forest-labs', ['safetensors'], 20, 'flux3imageklein', 'wartet', genutzt='Maschinenraum'),
                 karte('bild/devin-lai--flux-3-image-klein-mlx-bf16', 'devin-lai', ['MLX', 'bf16'], 17, 'flux3imageklein'),
                 karte('bild/devin-lai--flux-3-image-klein-mlx-q4', 'devin-lai', ['MLX', 'Q4'], 7, 'flux3imageklein'),
                 karte('bild/mflux--flux3-image-klein-8bit', 'mflux', ['MLX', '8bit'], 10, 'flux3imageklein')]
        v = mehrfach.vorschlagen(liste, WISSEN)
        self.assertFalse(v['bild/black-forest-labs--flux-3-image-klein'].weg)
        self.assertTrue(v['bild/devin-lai--flux-3-image-klein-mlx-bf16'].weg)
        self.assertIn('selbst erzeugbar', v['bild/devin-lai--flux-3-image-klein-mlx-q4'].grund)
        self.assertEqual(v['bild/mflux--flux3-image-klein-8bit'].grund, 'eigene Umwandlung')

    def test_ohne_original_bleibt_der_bekannte_umwandler(self):
        liste = [karte('text/unsloth--Kimi-K2-Instruct-GGUF', 'unsloth', ['GGUF'], 244, 'kimik2', 'wartet'),
                 karte('text/bobchenyx--Kimi-K2-Instruct-GGUF', 'bobchenyx', ['GGUF'], 212, 'kimik2', 'wartet')]
        v = mehrfach.vorschlagen(liste, WISSEN)
        self.assertFalse(v['text/unsloth--Kimi-K2-Instruct-GGUF'].weg)
        self.assertTrue(v['text/bobchenyx--Kimi-K2-Instruct-GGUF'].weg)
        self.assertIn('unbekannter Dritter, unsloth', v['text/bobchenyx--Kimi-K2-Instruct-GGUF'].grund)

    def test_gleiche_herkunft_kleinere_stufe_faellt_weg_lms_und_leer(self):
        liste = [karte('sprechen/mlx-community--TTS-bf16', 'mlx-community', ['MLX', 'bf16'], 5, 'tts'),
                 karte('sprechen/mlx-community--TTS-4bit', 'mlx-community', ['MLX', '4bit'], 2, 'tts'),
                 karte('sprechen/mlx-community--TTS-8bit', 'mlx-community', ['MLX', '8bit'], 3, 'tts', lms=True),
                 karte('sprechen/mlx-community--TTS-leer', 'mlx-community', ['MLX'], 0, 'tts', 'leer')]
        v = mehrfach.vorschlagen(liste, WISSEN)
        self.assertFalse(v['sprechen/mlx-community--TTS-bf16'].weg)
        self.assertTrue(v['sprechen/mlx-community--TTS-4bit'].weg)
        self.assertIn('bf16', v['sprechen/mlx-community--TTS-4bit'].grund)
        self.assertEqual(v['sprechen/mlx-community--TTS-8bit'].grund, 'in LM Studio')
        self.assertEqual(v['sprechen/mlx-community--TTS-leer'].grund, 'leerer Ordner')

    def test_anreichern_gruppiert_auch_ueber_schreibweisen(self):
        daten = {'stand': 1, 'karten': [
            karte('text/Thireus--Qwen3-235B-A22B-SPECIAL', 'Thireus', ['Q3 K'], 101, 'qwen3235ba22bthireusspecialsplit'),
            karte('text/unsloth--Qwen3-235B-A22B-Instruct-2507-GGUF', 'unsloth', ['GGUF'], 0, 'qwen3235ba22b', 'leer'),
            karte('text/acme--Allein-GGUF', 'acme', ['GGUF'], 5, 'allein')]}
        r = mehrfach.anreichern(daten, WISSEN)
        self.assertEqual(len(r['grundmodelle']), 1)
        g = r['grundmodelle'][0]
        self.assertEqual(g['name'], 'Qwen3 235B A22B Instruct 2507')
        self.assertTrue(g['originalFehlt'])
        allein = next(k for k in r['karten'] if k['id'] == 'text/acme--Allein-GGUF')
        self.assertEqual((allein['grundmodell'], allein['stufe'], allein['eingestuft']), ('', 'dritte', False))
        self.assertNotIn('stufe', daten['karten'][0])   # der gespeicherte Stand bleibt unverändert

    def test_katalog(self):
        karten = [karte('bild/black-forest-labs--flux-3-image-klein', 'black-forest-labs', ['safetensors'], 20, 'flux3imageklein', 'wartet'),
                  karte('sprechen/mlx-community--Qwen3-TTS-12Hz-1.7B-Base-bf16', 'mlx-community', ['MLX', 'bf16'], 5, 'qwen3tts12hz1.7b')]
        a = mehrfach.katalog_einordnen({'repo': 'mlx-community/flux-3-image-klein-4bit', 'format': 'mlx'}, karten, WISSEN)
        self.assertEqual((a['stufe'], a['schonDa'], a['selbstUmwandelbar']), ('umwandler', 1, True))
        b = mehrfach.katalog_einordnen({'repo': 'Qwen/Qwen3-TTS-12Hz-1.7B-Base', 'format': 'safetensors'}, karten, WISSEN)
        self.assertTrue(b['originalFehlt'])
        c = mehrfach.katalog_einordnen({'repo': 'jemand/ganz-neu-GGUF', 'format': 'gguf'}, karten, WISSEN)
        self.assertEqual((c['stufe'], c['eingestuft'], c['schonDa']), ('dritte', False, 0))


class Entfernen(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = Path(self.tmp.name)
        self.ablage, self.mac, self.extern = t / 'ablage', t / 'mac', t / 'extern'
        (self.ablage / 'text' / 'acme--Weg-GGUF').mkdir(parents=True)
        (self.ablage / 'text' / 'acme--Weg-GGUF' / 'steckbrief.toml').write_text('x', encoding='utf-8')
        (self.mac / 'weg').mkdir(parents=True)
        (self.extern / 'dritt').mkdir(parents=True)
        self.zuordnung = t / 'zuordnung.tsv'
        self.inhalt = (f'# Kopf\n'
                       f'ordner\t{self.mac}/weg\ttext/acme--Weg-GGUF\tacme/Weg-GGUF\tbehalten\n'
                       f'hf\t{self.extern}/dritt\ttext/fremd--Dritt-GGUF\tfremd/Dritt-GGUF\tpapierkorb\n'
                       f'ordner\t{self.mac}/bleibt\ttext/acme--Bleibt-GGUF\tacme/Bleibt-GGUF\tbehalten\n')
        self.zuordnung.write_text(self.inhalt, encoding='utf-8')
        self.log = t / 'lauf.log'
        self.log.write_text('2026-11-16 04:00:00 fertig text/x: 1 Dateien\n', encoding='utf-8')
        self.orte = orte_modul.aus_text(f'''
[ablage]
wurzel = "{self.ablage}"
nas = "nutzer@nas"
nas_wurzel = "/volume2/ki-modelle"
zuordnung = "{self.zuordnung}"
protokoll = "{self.log}"
[lmstudio]
modelle = "{t / 'lms'}"
''')

    def tearDown(self):
        self.tmp.cleanup()

    def test_auskommentieren_gleiche_laenge_und_zuruecknehmen(self):
        r = schalter.zuordnung_auskommentieren(self.zuordnung, 'text/fremd--Dritt-GGUF', 0)
        text = self.zuordnung.read_text(encoding='utf-8')
        zeilen = text.split('\n')
        self.assertTrue(zeilen[2].startswith('#f\t'))
        self.assertEqual(len(zeilen[2]), len(self.inhalt.split('\n')[2]))
        self.assertIn('Zeile 3 auskommentiert (text/fremd--Dritt-GGUF), vorher "h"', text)
        self.assertNotIn('text/fremd--Dritt-GGUF', [z.ziel for z in __import__('bestand.quellen', fromlist=['x']).zuordnung_lesen(self.zuordnung)])
        self.assertEqual(r, [{'zeile': self.inhalt.split('\n')[2][1:], 'zeichen': 'h', 'nr': 3}])
        self.assertEqual(schalter.zuordnung_zuruecknehmen(self.zuordnung, 'text/fremd--Dritt-GGUF', r, 0), 1)
        nachher = self.zuordnung.read_text(encoding='utf-8')
        self.assertTrue(nachher.startswith(self.inhalt))
        self.assertIn('wieder aufgenommen', nachher)

    def test_plan_verweigert_lms_genutzt_und_laufend(self):
        k = {'id': 'text/acme--Weg-GGUF', 'lms': True}
        with self.assertRaisesRegex(ValueError, 'LM Studio'):
            schalter.entfernen_plan(self.orte, k)
        with self.assertRaisesRegex(ValueError, 'genutzt'):
            schalter.entfernen_plan(self.orte, {'id': 'text/acme--Weg-GGUF', 'genutzt': 'Maschinenraum'})
        self.log.write_text('2026-11-16 04:00:00 beginnt text/acme--Weg-GGUF (aus /x)\n', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'gerade abgelegt'):
            schalter.entfernen_plan(self.orte, {'id': 'text/acme--Weg-GGUF'})
        with self.assertRaisesRegex(ValueError, 'Unzulässig'):
            schalter.entfernen_plan(self.orte, {'id': '../x'})

    def test_plan_zeigt_alle_folgen(self):
        s = schalter.entfernen_plan(self.orte, {'id': 'text/acme--Weg-GGUF', 'ablage': 'ok', 'bytes': 7})
        self.assertEqual([x.art for x in s], ['zuordnung', 'ablage', 'mac'])
        self.assertEqual(s[1].pfad, '/volume2/ki-modelle/text/acme--Weg-GGUF')
        extern = lambda quelle, danach: 'extern' if 'extern' in quelle else 'ssd'   # noqa: E731 - /Volumes im Test
        with mock.patch.object(schalter.quellen, 'ort_art', extern):
            dritt = schalter.entfernen_plan(self.orte, {'id': 'text/fremd--Dritt-GGUF', 'ablage': 'wartet', 'bytes': 9})
        self.assertEqual([x.art for x in dritt], ['zuordnung', 'bleibt'])
        self.assertEqual(dritt[1].bytes, 9)

    def test_entfernen_und_zuruecknehmen(self):
        befehle = []

        def ssh(_nas, befehl, zeit=0):
            befehle.append(befehl)
            return 'ok /volume2/ki-modelle/#recycle/text/acme--Weg-GGUF\n'
        with mock.patch.object(schalter.befehle, 'ssh', ssh), \
                mock.patch.object(schalter, 'in_den_papierkorb') as korb:
            r = schalter.entfernen(self.orte, {'id': 'text/acme--Weg-GGUF', 'ablage': 'ok', 'bytes': 7, 'name': 'Weg'}, 0)
        self.assertIn("'/volume2/ki-modelle/#recycle/text/acme--Weg-GGUF'", befehle[0])
        korb.assert_called_once_with(str(self.mac / 'weg'))
        self.assertEqual(r['papierkorb'], '/volume2/ki-modelle/#recycle/text/acme--Weg-GGUF')
        self.assertTrue(self.zuordnung.read_text(encoding='utf-8').split('\n')[1].startswith('#rdner'))
        # Ordner aus der Ablage ist auf dem NAS verschoben; im Test entfernen wir ihn am Mac nachgebildet
        (self.ablage / 'text' / 'acme--Weg-GGUF' / 'steckbrief.toml').unlink()
        (self.ablage / 'text' / 'acme--Weg-GGUF').rmdir()
        with mock.patch.object(schalter.befehle, 'ssh', lambda *_a, **_k: 'ok /volume2/ki-modelle/text/acme--Weg-GGUF'):
            z = schalter.zuruecknehmen(self.orte, r)
        self.assertEqual(z['mac'], [str(self.mac / 'weg')])
        self.assertTrue(self.zuordnung.read_text(encoding='utf-8').startswith(self.inhalt))

    def test_zuruecknehmen_verweigert_fremde_orte(self):
        with self.assertRaisesRegex(ValueError, 'Unerwarteter Ort'):
            schalter.zuruecknehmen(self.orte, {'id': 'text/acme--Weg-GGUF', 'papierkorb': '/etc/x'})


if __name__ == '__main__':
    unittest.main()
