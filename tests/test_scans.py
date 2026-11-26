"""Regressionen für gemischte Ordner, Vorschau und wirksamen Scan-Abbruch."""
import json
import struct
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'worker'))
from scans import discover, weight_reason
from service import Service
from transfers import Paused


class ScanTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / 'gemischter-bestand'
        self.root.mkdir()
        self.model = self.root / 'echtes-modell'
        self.model.mkdir()
        (self.model / 'model.gguf').write_bytes(b'GGUF' + struct.pack('<IQQ', 3, 1, 0) + b'Gewichte')
        (self.model / 'config.json').write_text('{"model_type":"bert","hidden_size":4}')
        (self.model / 'LICENSE').write_text('Originalbedingungen')
        self.service = Service(Path(self.temp.name) / 'daten', start=False)

    def tearDown(self):
        self.service.close()
        self.temp.cleanup()

    def wait_for(self, status):
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            state = self.service.scan_snapshot()
            if state['status'] == status:
                return state
            if state['status'] == 'failed':
                self.fail(state['error'])
            time.sleep(.01)
        self.fail('Der Scan hat den erwarteten Zustand nicht erreicht: ' + status)

    def test_generic_binary_and_config_are_not_models(self):
        (self.root / 'daten.bin').write_bytes(b'Allgemeine Daten')
        (self.root / 'config.json').write_text('{"theme":"dark"}')
        (self.root / 'tabelle.h5').write_bytes(b'Allgemeine Tabelle')
        (self.root / 'musik.pt').write_bytes(b'Kein Modell')
        candidates = discover(self.root, lambda: None, lambda **values: None)
        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0]['name'], 'echtes-modell')

    def test_file_extension_alone_is_not_sufficient(self):
        for suffix in ('.gguf', '.safetensors', '.bin', '.pt', '.h5'):
            path = self.root / ('falsch' + suffix)
            path.write_bytes(b'Keine Modelldatei')
            self.assertEqual(weight_reason(path, True), '')

    def test_entire_user_directory_is_rejected_before_traversal(self):
        with patch('os.walk') as walk, self.assertRaises(ValueError):
            discover(Path.home(), lambda: None, lambda **values: None)
        walk.assert_not_called()

    def test_program_directories_are_excluded(self):
        folder = self.root / 'node_modules'
        folder.mkdir()
        (folder / 'model.gguf').write_bytes((self.model / 'model.gguf').read_bytes())
        found = discover(self.root, lambda: None, lambda **values: None)
        self.assertEqual(len(found), 1)

    def test_standalone_weight_does_not_import_neighboring_user_data(self):
        (self.root / 'standalone.gguf').write_bytes((self.model / 'model.gguf').read_bytes())
        (self.root / 'steuererklaerung.txt').write_text('Private Angaben')
        found = discover(self.root, lambda: None, lambda **values: None)
        standalone = next(c for c in found if c['name'] == 'standalone.gguf')
        self.assertEqual(standalone['files'], ['standalone.gguf'])

    def test_preview_never_changes_catalogue(self):
        self.service.start_scan(str(self.root))
        state = self.wait_for('preview')
        self.assertEqual(state['candidates_found'], 1)
        self.assertGreater(state['files_seen'], 0)
        self.assertEqual(self.service.store.all('models'), [])
        self.assertEqual(self.service.store.all('locations'), [])

    def test_only_explicit_selection_is_imported(self):
        self.service.start_scan(str(self.root))
        state = self.wait_for('preview')
        with self.assertRaises(ValueError):
            self.service.import_scan(state['id'], [])
        self.service.import_scan(state['id'], [state['candidates'][0]['id']])
        done = self.wait_for('completed')
        self.assertEqual(done['imported'], 1)
        self.assertEqual(done['bytes_done'], done['bytes_total'])

    def test_cancel_interrupts_discovery_and_leaves_catalogue_empty(self):
        entered = threading.Event()
        def slow_discover(path, check, update):
            entered.set()
            while True:
                check()
                time.sleep(.005)
        with patch('scans.discover', side_effect=slow_discover):
            state = self.service.start_scan(str(self.root))
            self.assertTrue(entered.wait(1))
            self.service.cancel_scan(state['id'])
            self.wait_for('canceled')
        self.assertEqual(self.service.store.all('models'), [])

    def test_shutdown_cancels_background_scan(self):
        entered = threading.Event()
        def slow_discover(path, check, update):
            entered.set()
            while True:
                check()
                time.sleep(.005)
        with patch('scans.discover', side_effect=slow_discover):
            self.service.start_scan(str(self.root))
            self.assertTrue(entered.wait(1))
            before = time.monotonic()
            self.service.close()
            self.assertLess(time.monotonic() - before, 1)
            self.service = Service(Path(self.temp.name) / 'neu', start=False)

    def test_symlinks_are_not_followed(self):
        outside = Path(self.temp.name) / 'nicht-scannen'
        outside.mkdir()
        (outside / 'model.gguf').write_bytes((self.model / 'model.gguf').read_bytes())
        (self.root / 'verknuepfung').symlink_to(outside)
        found = discover(self.root, lambda: None, lambda **values: None)
        self.assertEqual(len(found), 1)

    def test_names_not_allowed_in_archive_are_left_out_of_preview(self):
        odd = self.root / 'einzeln'
        odd.mkdir()
        (odd / 'teil:eins.gguf').write_bytes((self.model / 'model.gguf').read_bytes() + b'anders')
        warnings = []
        found = discover(self.root, lambda: None, lambda **values: None, warning=warnings.append)
        names = [name for group in found for name in group['files']]
        self.assertNotIn('teil:eins.gguf', names)
        self.assertEqual(len(found), 1)
        self.assertTrue(any('teil:eins.gguf' in message for message in warnings))

    def test_cancel_interrupts_hashing_before_catalogue_change(self):
        self.service.start_scan(str(self.root))
        state = self.wait_for('preview')
        entered = threading.Event()
        def slow_digest(path, check, progress):
            entered.set()
            while True:
                check()
                time.sleep(.005)
        with patch('library.digest', side_effect=slow_digest):
            self.service.import_scan(state['id'], [state['candidates'][0]['id']])
            self.assertTrue(entered.wait(1))
            self.service.cancel_scan(state['id'])
            self.wait_for('canceled')
        self.assertEqual(self.service.store.all('models'), [])
        self.assertTrue((self.model / 'model.gguf').exists())

    def test_nested_packages_do_not_import_each_others_files(self):
        nested = self.model / 'weiteres-modell'
        nested.mkdir()
        (nested / 'config.json').write_text('{"model_type":"bert","hidden_size":8}')
        (nested / 'model.gguf').write_bytes((self.model / 'model.gguf').read_bytes())
        found = discover(self.root, lambda: None, lambda **values: None)
        self.assertEqual(len(found), 2)
        parent = next(c for c in found if c['name'] == 'echtes-modell')
        self.assertNotIn('weiteres-modell/model.gguf', parent['files'])
