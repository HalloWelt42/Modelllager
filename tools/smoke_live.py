"""Kleine öffentliche Modellquelle ausschließlich in einem isolierten Testordner prüfen."""
import json
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'worker'))
from service import Service
from transfers import digest
import transfers


def wait(service, predicate, seconds=180):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        state = service.snapshot()
        if predicate(state):
            return state
        failures = [j for j in state['jobs'] if j['status'] == 'failed']
        if failures:
            raise AssertionError(failures[0]['error'])
        time.sleep(.2)
    raise AssertionError('Zeitgrenze des isolierten Modelltests erreicht.')


def main():
    with tempfile.TemporaryDirectory(prefix='modelllager-live-') as temporary:
        root = Path(temporary)
        use = root / 'nutzung'
        archive = root / 'archiv'
        use.mkdir()
        archive.mkdir()
        service = Service(root / 'daten')
        actual_open = transfers.open_request
        resumed_ranges = []
        def observe(request, **options):
            response = actual_open(request, **options)
            if request.get_header('Range'):
                resumed_ranges.append({'range': request.get_header('Range'), 'status': response.status})
            return response
        observer = patch('transfers.open_request', side_effect=observe)
        observer.start()
        try:
            plan = service.plan_repository('sentence-transformers-testing/stsb-bert-tiny-safetensors', 'Embeddings')
            weights = [f for f in plan['files'] if f['path'].endswith('.safetensors') and f.get('size') and f['size'] < 35 * 1024 * 1024]
            assert weights, 'Keine geeignete kleine Tensor-Datei in der ausgewählten Testquelle.'
            weight = min(weights, key=lambda f: f['size'])
            size = sum((f.get('size') or 0) for f in plan['files'] if f['path'] == weight['path'] or f.get('companion'))
            assert size < 40 * 1024 * 1024, 'Der Test bleibt auf kleine Quellen begrenzt.'
            destination = service.add_root(str(use), 'Isolierte Nutzung', 'use')
            target = service.add_root(str(archive), 'Isoliertes Archiv')
            batch = service.create_batch('Kleines Embedding-Modell')
            service.save_settings(parallel=1, bandwidth=2, retries=3)
            job = service.queue_plan(plan, destination['id'], batch['id'], files=[weight['path']])['job']
            partial = use / job['folder'] / (weight['path'] + '.part')
            service.start_batch(batch['id'])
            wait(service, lambda s: partial.exists() and partial.stat().st_size >= 512 * 1024 and s['jobs'][0]['status'] == 'running')
            service.job_action(job['id'], 'pause')
            wait(service, lambda s: s['jobs'][0]['status'] == 'paused' and not service.active)
            partial_size = partial.stat().st_size
            assert 0 < partial_size < weight['size']
            service.close()
            service = Service(root / 'daten')
            assert service.snapshot()['jobs'][0]['status'] == 'paused', 'Ein Neustart darf einen angehaltenen Auftrag nicht selbst starten.'
            service.job_action(job['id'], 'resume')
            state = wait(service, lambda s: bool(s['jobs']) and s['jobs'][0]['status'] == 'completed')
            assert any(r['status'] == 206 for r in resumed_ranges), 'Die Quelle muss den verbleibenden Bytebereich tatsächlich liefern.'
            service.save_settings(parallel=2, bandwidth=0, retries=3)
            location = state['locations'][0]
            original = Path(location['path']) / weight['path']
            assert digest(original) == weight['sha256']
            service.start_scan(location['path'], 'Embeddings')
            preview = wait(service, lambda s: s['scan']['status'] in ('preview', 'failed'), seconds=20)
            assert preview['scan']['status'] == 'preview', preview['scan']
            assert len(preview['scan']['candidates']) == 1
            assert len(preview['models']) == 1, 'Eine Vorschau darf den Katalog nicht verändern.'
            service.cancel_scan(preview['scan']['id'])
            before = original.stat()
            service.archive(location['id'], target['id'], batch['id'])
            service.start_batch(batch['id'])
            archived = wait(service, lambda s: len(s['jobs']) == 2 and all(j['status'] == 'completed' for j in s['jobs']))
            after = original.stat()
            assert (before.st_size, before.st_mtime_ns) == (after.st_size, after.st_mtime_ns)
            assert archived['duplicates'], 'Die ausdrücklich gewünschte Archivkopie muss als Duplikat erkennbar sein.'
            result = {'quelle': plan['repo'], 'revision': plan['revision'], 'modellbytes': weight['size'],
                      'dateien': len(location['files']), 'pruefsumme': weight['sha256'],
                      'vorschau_kandidaten': 1, 'archivkopien': 1, 'original_unveraendert': True,
                      'teilgroesse_vor_neustart': partial_size, 'fortgesetzte_bytebereiche': resumed_ranges}
            print(json.dumps(result, ensure_ascii=False, indent=2))
        finally:
            service.close()
            observer.stop()


if __name__ == '__main__':
    main()
