"""Fachliche Regressionen für Aufträge, Bestand und Archivierung."""
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'worker'))
from service import Service
from store import Store


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name)
        self.source = self.base / 'quelle'
        self.target = self.base / 'archiv'
        self.source.mkdir()
        self.target.mkdir()
        (self.source / 'config.json').write_text('{"model_type":"bert","hidden_size":4}')
        (self.source / 'model.gguf').write_bytes(b'GGUF' + __import__('struct').pack('<IQQ', 3, 1, 0) + b'eindeutiger Inhalt')
        (self.source / 'LICENSE').write_text('Unveränderte Originalbedingungen')
        (self.source / 'extras').mkdir()
        (self.source / 'extras/tokenizer.json').write_text('{"tokenizer":1}')
        self.service = Service(self.base / 'daten', start=False)
        self.root = self.service.add_root(str(self.target), 'Archiv')
        self.batch = self.service.create_batch('Sammlung')

    def tearDown(self):
        self.service.close()
        self.temp.cleanup()

    def import_source(self):
        result = self.service.scan(str(self.source), 'Text')
        self.assertEqual(result['imported'], 1)
        return self.service.store.all('locations')[0]

    def archive_job(self):
        location = self.import_source()
        return self.service.archive(location['id'], self.root['id'], self.batch['id'])['job']

    def execute(self, job):
        self.service.store.patch('jobs', job['id'], status='running')
        self.service.execute(job['id'])
        return self.service.store.get('jobs', job['id'])

    def test_batch_starts_only_after_explicit_request(self):
        job = self.archive_job()
        self.assertEqual(job['status'], 'draft')
        self.assertEqual(list(self.target.iterdir()), [])
        self.service.start_batch(self.batch['id'])
        self.assertEqual(self.service.store.get('jobs', job['id'])['status'], 'queued')

    def test_archive_keeps_tree_license_and_originals(self):
        job = self.archive_job()
        done = self.execute(job)
        self.assertEqual(done['status'], 'completed', done['error'])
        target = self.target / job['folder']
        self.assertEqual((target / 'extras/tokenizer.json').read_text(), '{"tokenizer":1}')
        self.assertEqual((target / 'LICENSE').read_text(), (self.source / 'LICENSE').read_text())
        self.assertTrue((self.source / 'model.gguf').exists())
        manifest = json.loads((target / '.modelllager/manifest.json').read_text())
        self.assertEqual(manifest['role'], 'archive')
        self.assertEqual(len(self.service.store.all('locations')), 2)

    def test_archive_copy_is_intentional_duplicate(self):
        self.execute(self.archive_job())
        groups = self.service.duplicates()
        self.assertEqual(len(groups), 1)
        self.assertTrue(groups[0]['intentional'])
        self.assertEqual(len(groups[0]['copies']), 2)

    def test_same_filename_different_content_not_duplicate(self):
        self.import_source()
        other = self.base / 'zweites-modell'
        other.mkdir()
        (other / 'model.gguf').write_bytes(b'GGUF' + __import__('struct').pack('<IQQ', 3, 1, 0) + b'anderer Inhalt')
        self.service.scan(str(other), 'Text')
        self.assertEqual(self.service.duplicates(), [])

    def test_reimport_does_not_duplicate_catalogue(self):
        self.import_source()
        self.service.scan(str(self.source), 'Text')
        self.assertEqual(len(self.service.store.all('models')), 1)
        self.assertEqual(len(self.service.store.all('locations')), 1)

    def test_same_archive_not_queued_twice(self):
        job = self.archive_job()
        location = self.service.store.all('locations')[0]
        with self.assertRaises(ValueError):
            self.service.archive(location['id'], self.root['id'], self.batch['id'])
        self.execute(job)
        with self.assertRaises(ValueError):
            self.service.archive(location['id'], self.root['id'], self.batch['id'])

    def test_priority_is_editable_while_running(self):
        job = self.archive_job()
        self.service.store.patch('jobs', job['id'], status='running')
        self.service.set_priority(job['id'], 100)
        self.assertEqual(self.service.store.get('jobs', job['id'])['priority'], 100)

    def test_missing_volume_waits_and_does_not_create_folder(self):
        job = self.archive_job()
        self.target.rmdir()
        done = self.execute(job)
        self.assertEqual(done['status'], 'waiting')
        self.assertFalse(self.target.exists())

    def test_changed_source_is_not_published(self):
        job = self.archive_job()
        (self.source / 'model.gguf').write_bytes(b'manipulierter Inhalt')
        done = self.execute(job)
        self.assertEqual(done['status'], 'failed')
        self.assertFalse((self.target / job['folder'] / 'model.gguf').exists())

    def test_copy_inside_source_is_rejected(self):
        location = self.import_source()
        nested = self.source / 'archiv'
        nested.mkdir()
        root = self.service.add_root(str(nested), 'Falsches Archiv')
        with self.assertRaises(ValueError):
            self.service.archive(location['id'], root['id'], self.batch['id'])

    def test_job_paused_before_start_frees_its_slot(self):
        job = self.archive_job()
        self.service.active.add(job['id'])
        self.service.store.patch('jobs', job['id'], status='paused')
        self.service.execute(job['id'])
        self.assertNotIn(job['id'], self.service.active)
        self.assertEqual(self.service.store.get('jobs', job['id'])['status'], 'paused')

    def test_early_failure_frees_slot_and_never_stays_running(self):
        job = self.archive_job()
        self.service.store.patch('jobs', job['id'], status='running', root_id='fehlt')
        self.service.active.add(job['id'])
        with self.assertRaises(ValueError):
            self.service.execute(job['id'])
        self.assertNotIn(job['id'], self.service.active)
        self.assertEqual(self.service.store.get('jobs', job['id'])['status'], 'paused')

    def test_scheduler_survives_a_failing_round(self):
        calls = []
        def failing_round():
            calls.append(1)
            if len(calls) >= 3:
                self.service.stop.set()
            raise RuntimeError('Planungsfehler')
        self.service.schedule_once = failing_round
        self.service.schedule()
        self.assertEqual(len(calls), 3)
        planner = [row for row in self.service.store.all('logs') if row['job_id'] == 'planer']
        self.assertEqual(len(planner), 1)

    def test_second_job_reuses_companion_files_recorded_in_same_folder(self):
        first = self.archive_job()
        self.assertEqual(self.execute(first)['status'], 'completed')
        second = {**self.service.store.get('jobs', first['id']), 'id': 'zweiter-auftrag', 'status': 'draft',
                  'completed_files': {}, 'done': 0, 'attempt': 0,
                  'files': [{k: v for k, v in item.items() if k != 'sha256'} for item in first['files']]}
        self.service.store.put('jobs', second)
        done = self.execute(second)
        self.assertEqual(done['status'], 'completed', done['error'])

    def test_snapshot_shows_only_latest_log_entries(self):
        for number in range(150):
            self.service.store.log('auftrag', f'Eintrag {number}')
        logs = self.service.snapshot()['logs']
        self.assertEqual(len(logs), 100)
        self.assertEqual(logs[-1]['text'], 'Eintrag 149')
        self.assertEqual(logs[0]['text'], 'Eintrag 50')

    def test_running_job_becomes_paused_after_restart(self):
        job = self.archive_job()
        self.service.store.patch('jobs', job['id'], status='running')
        self.service.close()
        self.service = Service(self.base / 'daten', start=False)
        self.assertEqual(self.service.store.get('jobs', job['id'])['status'], 'paused')

    def test_manual_license_review_preserves_original(self):
        location = self.import_source()
        self.service.edit_model(location['model_id'], 'Umbenannt', 'Text', notes='Eigene Notiz',
                                review='kommerziell geprüft', license_notes='Eigene Prüfung')
        self.assertEqual((self.source / 'LICENSE').read_text(), 'Unveränderte Originalbedingungen')
        self.assertEqual(self.service.store.get('models', location['model_id'])['review'], 'kommerziell geprüft')

    def test_token_is_not_stored_in_database(self):
        self.service.set_token('test-zugang-nur-im-speicher')
        self.assertNotIn(b'test-zugang-nur-im-speicher', (self.base / 'daten/bibliothek.sqlite').read_bytes())

    def test_reimport_detects_changed_local_content(self):
        location = self.import_source()
        before = location['files']['model.gguf']
        (self.source / 'model.gguf').write_bytes(b'GGUF' + __import__('struct').pack('<IQQ', 3, 1, 0) + b'Neue Fassung')
        self.service.scan(str(self.source), 'Text')
        locations = self.service.store.all('locations')
        self.assertEqual(len(locations), 1)
        self.assertNotEqual(locations[0]['files']['model.gguf'], before)

    def test_known_content_is_copied_instead_of_downloaded(self):
        location = self.import_source()
        sha = location['files']['model.gguf']
        plan = {'name': 'Bekanntes Modell', 'source': 'url', 'repo': '', 'identity': 'url:bekannt',
                'revision': 'fassung1', 'category': 'Text', 'license': 'ungeprüft',
                'files': [{'path': 'model.gguf', 'size': (self.source / 'model.gguf').stat().st_size,
                           'sha256': sha, 'url': 'https://example.org/model.gguf'}]}
        warning = self.service.queue_plan(plan, self.root['id'], self.batch['id'])
        self.assertTrue(warning['duplicate'])
        job = self.service.queue_plan(plan, self.root['id'], self.batch['id'], allow_duplicate=True)['job']
        self.assertEqual(job['kind'], 'copy')
        self.assertEqual(self.execute(job)['status'], 'completed')

    def test_original_license_is_readable_without_modification(self):
        location = self.import_source()
        document = self.service.read_document(location['id'], 'LICENSE')
        self.assertEqual(document['text'], 'Unveränderte Originalbedingungen')
        with self.assertRaises(ValueError):
            self.service.read_document(location['id'], '../../datei')

    def test_reconnect_updates_volume_identity_explicitly(self):
        self.service.store.patch('roots', self.root['id'], device=-1)
        self.assertFalse(self.service.snapshot()['roots'][0]['available'])
        self.service.edit_root(self.root['id'], 'Wieder verbunden', str(self.target), 'archive')
        self.assertTrue(self.service.snapshot()['roots'][0]['available'])

    def test_duplicate_source_names_cannot_silently_replace_license_or_weights(self):
        self.import_source()
        model = self.service.store.all('models')[0]
        item = next(f for f in model['files'] if f['path'] == 'model.gguf')
        plan = {**model, 'files': [item, dict(item)]}
        with self.assertRaises(ValueError):
            self.service.queue_plan(plan, self.root['id'], self.batch['id'], allow_duplicate=True)
        self.assertEqual(list(self.target.iterdir()), [])

    def test_source_cannot_collide_with_partial_download_names(self):
        self.import_source()
        model = self.service.store.all('models')[0]
        item = next(f for f in model['files'] if f['path'] == 'model.gguf')
        plan = {**model, 'files': [dict(item, path='model.gguf.part')]}
        with self.assertRaises(ValueError):
            self.service.queue_plan(plan, self.root['id'], self.batch['id'], allow_duplicate=True)

    def test_quantized_variants_are_kept_as_separate_files(self):
        first=self.source / 'model-Q4_K_M.gguf'
        second=self.source / 'model-Q8_0.gguf'
        first.write_bytes(b'Quantisierung vier')
        second.write_bytes(b'Quantisierung acht')
        plan={'name':'Prüfvarianten','identity':'varianten@gleich','category':'Text','source':'hub','repo':'pruefung/varianten','revision':'a'*40,'license':'Prüfbedingungen',
              'files':[{'path':path.name,'local':str(path),'size':path.stat().st_size,'sha256':hashlib.sha256(path.read_bytes()).hexdigest()} for path in (first,second)]}
        one=self.service.queue_plan(plan,self.root['id'],self.batch['id'],files=[first.name],allow_duplicate=True)['job']
        self.execute(one)
        before=(self.target / one['folder'] / first.name).read_bytes()
        two=self.service.queue_plan(plan,self.root['id'],self.batch['id'],files=[second.name],allow_duplicate=True)['job']
        self.execute(two)
        self.assertEqual((self.target / one['folder'] / first.name).read_bytes(),before)
        self.assertEqual((self.target / two['folder'] / second.name).read_bytes(),b'Quantisierung acht')

    def test_visible_history_is_not_automatically_removed(self):
        for index in range(1002): self.service.store.put('logs',{'id':str(index),'job_id':'pruefung','time':index,'text':'Prüfeintrag'})
        self.service.store.log('pruefung','Neuer Eintrag')
        self.assertEqual(self.service.store.count('logs'),1003)



if __name__ == '__main__':
    unittest.main()
