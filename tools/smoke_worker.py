"""Gebündelten Prozess mit isolierten Testdateien durchgehend prüfen."""
import argparse
import json
import queue
import struct
import subprocess
import tempfile
import threading
import time
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('binary')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='modelllager-pruefung-') as temp:
        root = Path(temp)
        source = root / 'quelle'
        archive = root / 'archiv'
        source.mkdir()
        archive.mkdir()
        (source / 'config.json').write_text('{"model_type":"bert","hidden_size":4}')
        (source / 'model.gguf').write_bytes(b'GGUF' + struct.pack('<IQQ', 3, 1, 0) + b'Pruefdaten' * 1000)
        (source / 'LICENSE').write_text('Originalbedingungen')
        process = subprocess.Popen([args.binary, '--data-dir', str(root / 'daten')], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        replies = queue.Queue()
        def read():
            for line in process.stdout:
                replies.put(json.loads(line))
        threading.Thread(target=read, daemon=True).start()
        number = 0
        def request(method, **params):
            nonlocal number
            number += 1
            process.stdin.write(json.dumps({'id': number, 'method': method, 'params': params}) + '\n')
            process.stdin.flush()
            reply = replies.get(timeout=15)
            if 'error' in reply:
                raise AssertionError(reply['error'])
            assert reply['id'] == number
            return reply['result']
        def wait(predicate):
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline:
                state = request('snapshot')
                if predicate(state):
                    return state
                time.sleep(.05)
            raise AssertionError('Der erwartete Zustand wurde nicht erreicht.')
        try:
            assert request('snapshot')['models'] == []
            request('start_scan', path=str(source), category='Embeddings')
            state = wait(lambda s: s['scan']['status'] in ('preview', 'failed'))
            assert state['scan']['status'] == 'preview', state['scan']
            assert not state['models']
            request('import_scan', id=state['scan']['id'], candidates=[state['scan']['candidates'][0]['id']])
            state = wait(lambda s: s['scan']['status'] in ('completed', 'failed'))
            assert state['scan']['status'] == 'completed', state['scan']
            assert len(state['locations']) == 1
            location = state['locations'][0]
            assert request('read_document', location_id=location['id'], path='LICENSE')['text'] == 'Originalbedingungen'
            destination = request('add_root', path=str(archive), name='Testarchiv', role='archive')
            batch = request('create_batch', name='Isolierte Prüfung')
            job = request('archive', location_id=location['id'], root_id=destination['id'], batch_id=batch['id'])['job']
            assert job['status'] == 'draft'
            request('start_batch', id=batch['id'])
            state = wait(lambda s: s['jobs'][0]['status'] in ('completed', 'failed'))
            assert state['jobs'][0]['status'] == 'completed', state['jobs'][0]
            assert len(state['locations']) == 2
            assert len(state['duplicates']) == 1
            assert (source / 'LICENSE').read_text() == 'Originalbedingungen'
            print('Gebündelter Prozess geprüft: Vorschau, Auswahl, Fortschritt, Import, Lizenz, Batch, Archivkopie und Duplikate.')
        finally:
            process.stdin.close()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
            assert process.returncode == 0, 'Der Prozess wurde nicht regulär beendet.'


if __name__ == '__main__':
    main()
