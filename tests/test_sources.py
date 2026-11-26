"""Quellenpläne gegen die tatsächlich verwendete Bibliothek prüfen."""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import create_autospec, patch
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'worker'))
from huggingface_hub import HfApi
from service import Service


class SourceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.service = Service(self.temp.name, start=False)
        self.api = create_autospec(HfApi, instance=True)
        self.service.hub = lambda: self.api
        self.info = SimpleNamespace(sha='a' * 40, card_data=SimpleNamespace(to_dict=lambda: {'license': 'apache-2.0'}),
                                    gated=False, siblings=[SimpleNamespace(rfilename='model.safetensors', size=100, lfs=SimpleNamespace(sha256='b' * 64)),
                                    SimpleNamespace(rfilename='LICENSE', size=20, lfs=None)])
        self.api.model_info.return_value = self.info

    def tearDown(self):
        self.service.close()
        self.temp.cleanup()

    def test_oversized_model_is_downloadable_to_archive_without_ram_gate(self):
        # Nur Metadaten: kein großer Speicherbereich und keine Gewichte werden angelegt.
        self.info.siblings[0].size = 3 * 1024 ** 4
        root = self.service.add_root(self.temp.name, 'Prüfarchiv')
        batch = self.service.create_batch('Große Archivmodelle')
        plan = self.service.plan_repository('quelle/Archivmodell-2800B')
        result = self.service.queue_plan(plan, root['id'], batch['id'])
        job = result['job']
        self.assertEqual(job['total'], 3 * 1024 ** 4 + 20)
        self.assertEqual(job['kind'], 'download')
        self.assertEqual(job['status'], 'draft')
        self.assertIn('Text/quelle/Archivmodell-2800B/', job['folder'])
        self.assertEqual({file['path'] for file in job['files']}, {'model.safetensors', 'LICENSE'})
        self.service.start_batch(batch['id'])
        self.assertEqual(self.service.store.get('jobs', job['id'])['status'], 'queued')
        self.assertFalse((Path(root['path']) / job['folder']).exists())

    def test_search_matches_installed_api_signature(self):
        self.api.list_models.return_value = []
        self.assertEqual(self.service.search('modell', limit=2), [])
        self.api.list_models.assert_called_once()

    def test_repository_downloads_are_pinned_to_full_commit(self):
        plan = self.service.plan_repository('eigentuemer/modell')
        self.assertEqual(plan['revision'], 'a' * 40)
        self.assertTrue(all('/' + 'a' * 40 + '/' in f['url'] for f in plan['files']))
        self.assertTrue(next(f for f in plan['files'] if f['path'] == 'LICENSE')['companion'])

    def test_external_license_is_archived_as_original(self):
        self.info.card_data = SimpleNamespace(to_dict=lambda: {'license': 'other', 'license_link': 'https://example.org/LICENSE'})
        plan = self.service.plan_repository('eigentuemer/modell')
        self.assertEqual(plan['files'][-1]['url'], 'https://example.org/LICENSE')
        self.assertTrue(plan['files'][-1]['companion'])

    def test_invalid_revision_is_rejected(self):
        self.info.sha = 'main'
        with self.assertRaises(ValueError):
            self.service.plan_repository('eigentuemer/modell')

    def test_bad_repository_path_is_rejected(self):
        with self.assertRaises(ValueError):
            self.service.plan_repository('../../datei')

    def test_direct_source_requires_https(self):
        with self.assertRaises(ValueError):
            self.service.plan_url('file:///private/datei', 'Modell')

    def test_direct_source_checks_sha256_format(self):
        with self.assertRaises(ValueError):
            self.service.plan_url('https://example.org/model.gguf', 'Modell', sha256='falsch')

    def test_model_page_address_is_accepted(self):
        plan = self.service.plan_repository(' https://huggingface.co/eigentuemer/modell/ ')
        self.assertEqual(plan['repo'], 'eigentuemer/modell')

    def test_model_page_revision_is_respected(self):
        self.service.plan_repository('https://huggingface.co/eigentuemer/modell/tree/pruefung')
        self.api.model_info.assert_called_once_with('eigentuemer/modell', revision='pruefung', files_metadata=True)

    def test_foreign_page_is_not_mistaken_for_model_catalogue(self):
        with self.assertRaises(ValueError):
            self.service.plan_repository('https://example.org/eigentuemer/modell')
        self.api.model_info.assert_not_called()

    def test_dataset_page_is_not_mistaken_for_model(self):
        with self.assertRaises(ValueError):
            self.service.plan_repository('https://huggingface.co/datasets/eigentuemer/daten')
        self.api.model_info.assert_not_called()

    def test_whitespace_around_identifier_is_accepted(self):
        self.assertEqual(self.service.plan_repository(' eigentuemer/modell ')['repo'], 'eigentuemer/modell')
