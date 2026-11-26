"""Bestand aus Ablage, Quellen und LM Studio; Freischalten, Herausnehmen, Doppel auflösen. Nur künstliche Ordner."""
import hashlib
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'worker'))

from store import Store  # noqa: E402
from bestand import erfassung, orte as orte_modul, schalter  # noqa: E402
from bestand.entscheidungen import Entscheidungen  # noqa: E402
from bestand.namen import kurzname, marken  # noqa: E402


def schreiben(pfad, inhalt):
    pfad.parent.mkdir(parents=True, exist_ok=True)
    pfad.write_bytes(inhalt)
    return hashlib.sha256(inhalt).hexdigest()


class Aufbau(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = Path(self.tmp.name)
        self.ablage, self.lms, self.mac, self.daten = t / 'ablage', t / 'lms', t / 'mac', t / 'daten'
        for p in (self.ablage / 'text', self.lms, self.mac, self.daten):
            p.mkdir(parents=True)
        (t / 'zuordnung.tsv').write_text(
            f'# Kopf\nordner\t{self.mac}/qwen\ttext/acme--Qwen-7B-GGUF\tacme/Qwen-7B-GGUF\tbehalten\n'
            f'ordner\t{self.mac}/fehlt\ttext/acme--Weg-GGUF\tacme/Weg-GGUF\tpapierkorb\n', encoding='utf-8')
        (t / 'lauf.log').write_text('2026-11-15 04:00:00 fertig text/x: 1 Dateien\n', encoding='utf-8')
        self.orte = orte_modul.aus_text(f'''
[ablage]
wurzel = "{self.ablage}"
zuordnung = "{t / 'zuordnung.tsv'}"
protokoll = "{t / 'lauf.log'}"
[lmstudio]
modelle = "{self.lms}"
''')
        self.store = Store(self.daten)
        self.entscheidungen = Entscheidungen(self.store)

    def tearDown(self):
        self.store.db.close()
        self.tmp.cleanup()

    def ablegen(self, ziel, dateien, herkunft='', ok=True):
        ordner = self.ablage / ziel
        summen = [f'{schreiben(ordner / n, i)}  ./{n}' for n, i in dateien.items()]
        (ordner / 'pruefsummen.sha256').write_text('\n'.join(summen) + '\n', encoding='utf-8')
        (ordner / 'steckbrief.toml').write_text(
            f'herkunft = "{herkunft}"\ndateien = {len(dateien)}\nbytes = {sum(len(i) for i in dateien.values())}\n'
            f'pruefung = "{"ok" if ok else "fehler"}"\n', encoding='utf-8')

    def erfassen(self):
        with mock.patch('bestand.lmstudio.liste', return_value=[]):
            b = erfassung.erfassen(self.orte, self.entscheidungen, messe_belegung=False)
        return {k.id: k for k in b.karten}, b


class Erfassung(Aufbau):
    def test_ablage_quelle_und_lmstudio_ergeben_karten(self):
        self.ablegen('text/acme--Qwen-7B-GGUF', {'qwen-q4_k_m.gguf': b'g' * 3000}, 'acme/Qwen-7B-GGUF')
        schreiben(self.lms / 'other' / 'Solo-GGUF' / 'solo.gguf', b's' * 2000)
        karten, b = self.erfassen()
        self.assertTrue(b.ablage_erreichbar)
        self.assertEqual(karten['text/acme--Qwen-7B-GGUF'].ablage, 'ok')
        self.assertEqual(karten['text/acme--Weg-GGUF'].ablage, 'fehlt')
        solo = karten['text/other--Solo-GGUF']
        self.assertEqual((solo.ablage, solo.ort, solo.lms, solo.lmsForm), ('nein', 'lmstudio', True, 'kopie'))
        self.assertEqual(b.lauf.eintraege, 2)

    def test_nicht_eingehaengte_ablage_wird_gemeldet(self):
        self.orte = orte_modul.aus_text(f'[ablage]\nwurzel = "{self.ablage}/gibtsnicht"\n[lmstudio]\nmodelle = "{self.lms}"\n')
        _karten, b = self.erfassen()
        self.assertFalse(b.ablage_erreichbar)
        self.assertTrue(b.hinweise)

    def test_kopie_in_lmstudio_neben_dem_hauptlager_ist_arbeitskopie_kein_doppel(self):
        # KI-47 Entwurf 2: Kopie am Mac neben dem Hauptlager ist eine Arbeitskopie, die Mac-Leuchte lagert sie aus
        inhalt = b'w' * 4000
        self.ablegen('text/acme--Qwen-7B-GGUF', {'qwen.gguf': inhalt}, 'acme/Qwen-7B-GGUF')
        schreiben(self.lms / 'acme' / 'Qwen-7B-GGUF' / 'qwen.gguf', inhalt)
        karten, _ = self.erfassen()
        k = karten['text/acme--Qwen-7B-GGUF']
        self.assertEqual(k.doppelt, [])
        self.assertTrue(k.mac)
        self.assertEqual(k.macBytes, 4000)

    def test_zweite_kopie_am_mac_neben_lm_studio_ist_doppel(self):
        inhalt = b'w' * 4000
        self.ablegen('text/acme--Qwen-7B-GGUF', {'qwen.gguf': inhalt}, 'acme/Qwen-7B-GGUF')
        schreiben(self.lms / 'acme' / 'Qwen-7B-GGUF' / 'qwen.gguf', inhalt)
        schreiben(self.mac / 'qwen' / 'qwen.gguf', inhalt)   # Quelle der Zuordnung am Mac
        karten, _ = self.erfassen()
        k = karten['text/acme--Qwen-7B-GGUF']
        self.assertEqual([(d.aufloesung, d.bytes) for d in k.doppelt], [('verweis', 4000)])
        self.assertEqual(k.macBytes, 8000)
        self.entscheidungen.arbeitskopie_setzen(k.id)
        karten, _ = self.erfassen()
        self.assertEqual(karten[k.id].doppelt, [])
        self.assertTrue(karten[k.id].arbeitskopie)

    def test_gleiche_pruefsummen_in_zwei_ordnern_sind_doppel_der_ablage(self):
        gross = b'x' * 2_000_000
        with mock.patch('bestand.doppel.GRENZE_MODELL', 1000):
            self.ablegen('text/a--Eins', {'gemeinsam.safetensors': gross, 'eigen.json': b'1'})
            self.ablegen('text/a--Zwei', {'gemeinsam.safetensors': gross, 'eigen.json': b'2'})
            karten, _ = self.erfassen()
        d = karten['text/a--Eins'].doppelt
        self.assertEqual((d[0].aufloesung, d[0].mit, d[0].bytes), ('zusammenlegen', 'text/a--Zwei', 2_000_000))


class Schalten(Aufbau):
    def test_freischalten_legt_verweise_auf_die_ablage_und_herausnehmen_entfernt_nur_sie(self):
        self.ablegen('text/acme--Qwen-7B-GGUF', {'qwen.gguf': b'g' * 100, 'sub/tok.json': b'{}'}, 'acme/Qwen-7B-GGUF')
        # ohne Quelle am Mac liest LM Studio aus der Ablage
        r = schalter.freischalten(self.orte, 'text/acme--Qwen-7B-GGUF', 'acme/Qwen-7B-GGUF', 'text')
        self.assertEqual((r['zustand'], r['quelle']), ('an', 'ablage'))
        datei = self.lms / 'acme' / 'Qwen-7B-GGUF' / 'qwen.gguf'
        self.assertTrue(datei.is_symlink())
        self.assertEqual(os.readlink(datei), str(self.ablage / 'text/acme--Qwen-7B-GGUF/qwen.gguf'))
        self.assertFalse((self.lms / 'acme' / 'Qwen-7B-GGUF' / 'steckbrief.toml').exists())
        schalter.herausnehmen(self.orte, 'acme/Qwen-7B-GGUF')
        self.assertFalse((self.lms / 'acme').exists())
        self.assertTrue((self.ablage / 'text/acme--Qwen-7B-GGUF/qwen.gguf').is_file())

    def test_noch_nicht_abgelegtes_wird_vorgemerkt(self):
        r = schalter.freischalten(self.orte, 'text/acme--Weg-GGUF', 'acme/Weg-GGUF', 'text')
        self.assertEqual(r['zustand'], 'vorgemerkt')

    def test_arbeitskopie_auf_der_internen_ssd_hat_vorrang(self):
        self.ablegen('text/acme--Qwen-7B-GGUF', {'qwen.gguf': b'g' * 100}, 'acme/Qwen-7B-GGUF')
        schreiben(self.mac / 'qwen' / 'qwen.gguf', b'g' * 100)
        r = schalter.freischalten(self.orte, 'text/acme--Qwen-7B-GGUF', 'acme/Qwen-7B-GGUF', 'text')
        self.assertEqual(r['quelle'], 'mac')
        self.assertEqual(os.readlink(self.lms / 'acme/Qwen-7B-GGUF/qwen.gguf'), os.path.realpath(self.mac / 'qwen/qwen.gguf'))

    def test_herausnehmen_verweigert_echte_kopien(self):
        schreiben(self.lms / 'acme' / 'Echt' / 'm.gguf', b'1')
        with self.assertRaises(ValueError):
            schalter.herausnehmen(self.orte, 'acme/Echt')
        self.assertTrue((self.lms / 'acme' / 'Echt' / 'm.gguf').is_file())

    def test_bild_modelle_lassen_sich_nicht_freischalten(self):
        with self.assertRaises(ValueError):
            schalter.freischalten(self.orte, 'bild/a--b', '', 'bild')

    def test_ordner_ausserhalb_von_lmstudio_wird_abgelehnt(self):
        with self.assertRaises(ValueError):
            schalter.herausnehmen(self.orte, '../ablage')


class Ersetzen(Aufbau):
    def test_kopie_wird_nach_pruefung_durch_verweise_ersetzt(self):
        inhalt = b'm' * 5000
        self.ablegen('text/acme--Qwen-7B-GGUF', {'qwen.gguf': inhalt, 'andere-stufe.gguf': b'q'}, 'acme/Qwen-7B-GGUF')
        kopie = self.lms / 'acme' / 'Qwen-7B-GGUF' / 'qwen.gguf'
        schreiben(kopie, inhalt)
        papierkorb = []
        with mock.patch('bestand.schalter.in_den_papierkorb', side_effect=lambda p: (papierkorb.append(p), Path(p).unlink())):
            schalter.durch_verweis_ersetzen(self.orte, 'text/acme--Qwen-7B-GGUF', 'acme/Qwen-7B-GGUF', lambda n: None)
        self.assertEqual(papierkorb, [kopie])
        self.assertTrue(kopie.is_symlink())
        self.assertFalse((kopie.parent / 'andere-stufe.gguf').exists())

    def test_abweichende_kopie_bleibt_unveraendert(self):
        self.ablegen('text/acme--Qwen-7B-GGUF', {'qwen.gguf': b'a' * 10}, 'acme/Qwen-7B-GGUF')
        kopie = self.lms / 'acme' / 'Qwen-7B-GGUF' / 'qwen.gguf'
        schreiben(kopie, b'b' * 10)
        with mock.patch('bestand.schalter.in_den_papierkorb') as korb, self.assertRaises(ValueError):
            schalter.durch_verweis_ersetzen(self.orte, 'text/acme--Qwen-7B-GGUF', 'acme/Qwen-7B-GGUF', lambda n: None)
        korb.assert_not_called()
        self.assertFalse(kopie.is_symlink())

    def test_zusammenlegen_wartet_auf_das_ende_des_ablage_laufs(self):
        Path(self.orte.protokoll).write_text('2026-11-15 04:00:00 beginnt text/x (aus /q)\n', encoding='utf-8')
        with self.assertRaises(ValueError):
            schalter.zusammenlegen_plan(self.orte, 'text/a', 'text/b')


class Namen(unittest.TestCase):
    def test_marken_und_kurzname(self):
        self.assertEqual(marken('Qwen3-Next-80B-A3B-Instruct-MLX-8bit', 'lmstudio-community', {}), ['MLX', '8bit'])
        self.assertEqual(marken('Llama-3.2-1B-Instruct-Q8_0-GGUF', 'hugging-quants', {}), ['GGUF', 'Q8 0'])
        self.assertEqual(kurzname('Llama-3.2-1B-Instruct-Q8_0-GGUF'), 'Llama-3.2-1B-Instruct')


class Stufen(unittest.TestCase):
    """KI-49: Quantisierung aus den Dateien, auch mehrere Stufen je GGUF-Ordner."""

    def test_gguf_dateinamen_ergeben_alle_stufen(self):
        from bestand.namen import stufen_aus_dateien
        self.assertEqual(stufen_aus_dateien(['m.Q4_K_S.gguf', 'm.Q6_K.gguf', 'm.Q8_0.gguf', 'mmproj-F16.gguf']),
                         ['Q4 K S', 'Q6 K', 'Q8 0'])
        self.assertEqual(stufen_aus_dateien([f'K-UD-TQ1_0-0000{i}-of-00005.gguf' for i in range(1, 6)]), ['TQ1 0'])
        self.assertEqual(stufen_aus_dateien(['bge-m3-FP16.gguf', 'x-BF16.gguf']), ['fp16', 'bf16'])

    def test_config_ergibt_bits_oder_datentyp(self):
        from bestand.namen import stufe_aus_config
        self.assertEqual(stufe_aus_config('{"quantization": {"bits": 4, "group_size": 64}}'), ('4bit', ''))
        self.assertEqual(stufe_aus_config('{"torch_dtype": "bfloat16"}'), ('', 'bf16'))
        self.assertEqual(stufe_aus_config('kein json'), ('', ''))

    def test_dateien_gehen_vor_dem_ordnernamen(self):
        self.assertEqual(marken('claude-3.7-12B-GGUF', 'mradermacher', {'GGUF': 3}, ['Q4 K S', 'Q8 0']),
                         ['GGUF', 'Q4 K S', 'Q8 0'])
        self.assertEqual(marken('Modell-MLX-4bit', 'mlx-community', {'safetensors': 1}), ['MLX', '4bit'])
        # Datentyp aus config.json nur ohne Stufe im Namen (dort steht oft der des ursprünglichen Modells)
        self.assertEqual(marken('bge-m3-mlx-fp16', 'mlx-community', {}, [], 'fp32'), ['MLX', 'fp16'])
        self.assertEqual(marken('Modell-mlx', 'mlx-community', {}, [], 'bf16'), ['MLX', 'bf16'])

    def test_erfassung_liest_stufen_aus_der_ablage(self):
        with tempfile.TemporaryDirectory() as t:
            ordner = Path(t) / 'text' / 'acme--Mehr-GGUF'
            for n in ('m.Q4_K_M.gguf', 'm.Q8_0.gguf'):
                schreiben(ordner / n, n.encode())
            from bestand.ablage import Abgelegt
            a = Abgelegt('text/acme--Mehr-GGUF', summen=[('x', 'm.Q4_K_M.gguf'), ('y', 'm.Q8_0.gguf')])
            o = orte_modul.aus_text(f'[ablage]\nwurzel = "{t}"\n[lmstudio]\nmodelle = "{t}/lms"\n')
            self.assertEqual(erfassung.stufen_der_ablage(o, 'text/acme--Mehr-GGUF', a), (['Q4 K M', 'Q8 0'], ''))
            schreiben(Path(t) / 'sehen' / 'acme--Mlx' / 'config.json', b'{"quantization": {"bits": 8}}')
            b = Abgelegt('sehen/acme--Mlx', summen=[('z', 'config.json'), ('w', 'model.safetensors')])
            self.assertEqual(erfassung.stufen_der_ablage(o, 'sehen/acme--Mlx', b), (['8bit'], ''))


if __name__ == '__main__':
    unittest.main()
