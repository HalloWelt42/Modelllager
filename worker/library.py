"""Gezielt eingelesene Bestände, Inhaltsgleichheit und Archivkopien."""
import json
import os
import time
from pathlib import Path
from store import uid
from transfers import digest, root_available, safe_relative, safe_target

WEIGHTS = {'.safetensors', '.gguf', '.bin', '.pt', '.pth', '.onnx', '.ckpt', '.h5', '.tflite', '.npz', '.npy'}


def source_path(location, name):
    """Registrierte Cacheverknüpfungen nur innerhalb des bestätigten Suchbereichs lesen."""
    if Path(location['path']).is_symlink():
        raise ValueError('Der erfasste Quellordner wurde durch eine Verknüpfung ersetzt.')
    expected = location.get('resolved_files', {}).get(name)
    if not expected:
        return safe_target(location['path'], name)
    logical = Path(location['path']) / safe_relative(name)
    boundary = Path(location['source_root']).resolve()
    target = logical.resolve(strict=True)
    if not target.is_relative_to(boundary) or str(target) != expected or target.is_symlink():
        raise ValueError('Eine erfasste Cacheverknüpfung wurde verändert oder verlässt den bestätigten Suchbereich.')
    return target


class Library:
    def scan(self, path, category='Sonstige'):
        if category not in self.snapshot()['categories']:
            raise ValueError('Unbekannte Modellkategorie.')
        from scans import discover
        candidates = discover(path, self._scan_check, lambda **values: None)
        return self.import_candidates(candidates, category, self._scan_check, lambda amount, path: None)

    def import_candidates(self, candidates, category, check, progress):
        imported = []
        for candidate in candidates:
            check()
            folder = Path(candidate['path'])
            wanted = set(candidate['files'])
            existing = next((l for l in self.store.all('locations') if l['path'] == str(folder) and l.get('selection') == candidate['id']), None)
            files = []
            hashes = {}
            for rel in candidate['files']:
                check()
                from transfers import safe_target
                p = source_path({**candidate, 'path': str(folder)}, rel)
                if p.is_symlink() or not p.is_file():
                    raise ValueError('Eine ausgewählte Datei fehlt oder wurde ersetzt. Bitte die Vorschau erneuern.')
                safe_relative(rel)
                before = p.stat()
                sha = digest(p, check, lambda amount: progress(amount, str(p)))
                after = p.stat()
                if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
                    raise ValueError('Eine Datei wurde beim Einlesen verändert. Bitte erneut einlesen.')
                hashes[rel] = sha
                files.append({'path': rel, 'size': before.st_size, 'sha256': sha, 'local': str(p)})
            if not files:
                continue
            import hashlib
            identity = 'local:' + hashlib.sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest()
            equal_copy = next((location for location in self.store.all('locations') if location['files'] == hashes), None)
            model = self.store.get('models', equal_copy['model_id']) if equal_copy else next((m for m in self.store.all('models') if m['identity'] == identity), None)
            if model: identity = model['identity']
            manifest = folder / '.modelllager/manifest.json'
            # Ein bestehendes Manifest dient nur als Metadatenquelle. Dateiinhalte wurden unabhängig geprüft.
            original = {}
            if manifest.is_file() and not manifest.is_symlink() and not manifest.parent.is_symlink() and manifest.stat().st_size <= 2 * 1024 * 1024:
                try:
                    original = json.loads(manifest.read_text(encoding='utf-8')).get('model', {})
                except (ValueError, OSError):
                    pass
            cache_parts = folder.parts
            for index, part in enumerate(cache_parts):
                if part.startswith('models--') and len(cache_parts) > index + 2 and cache_parts[index + 1] == 'snapshots':
                    import re
                    revision = cache_parts[index + 2]
                    pieces = part[len('models--'):].split('--', 1)
                    if len(pieces) == 2 and re.fullmatch('[a-f0-9]{40}', revision):
                        original = {**original, 'repo': '/'.join(pieces), 'revision': revision, 'provenance': 'cache_path'}
            if not model:
                model = {'id': uid(), 'name': original.get('name', candidate['name']), 'category': original.get('category', category),
                         'repo': original.get('repo', ''), 'revision': original.get('revision', identity[6:22]),
                         'ever_owned': True, 'incomplete':candidate.get('incomplete',False), 'missing_files':candidate.get('missing_files',[]), 'source': 'local', 'provenance': original.get('provenance', 'manifest' if original.get('repo') else 'local'), 'identity': identity, 'license': original.get('license', 'unbekannt'),
                         'review': 'ungeprüft', 'notes': '', 'collection': '', 'files': files, 'created': time.time()}
                self.store.put('models', model)
            archive_root = next((root for root in sorted(self.store.all('roots'), key=lambda root: len(root['path']), reverse=True) if Path(folder).is_relative_to(Path(root['path']))), None)
            self.store.put('locations', {'id': existing['id'] if existing else uid(), 'model_id': model['id'], 'identity': identity,
                           'path': str(folder), 'selection': candidate['id'], 'root_id': archive_root['id'] if archive_root else '', 'role': archive_root['role'] if archive_root else 'use', 'files': hashes,
                           'source_root': candidate.get('source_root', str(folder)), 'resolved_files': candidate.get('resolved_files', {}), 'weight_files': candidate.get('weight_files', []),
                           'device': folder.stat().st_dev, 'pool_id': self.pool_for_path(folder)['id'], 'size': sum(f['size'] for f in files), 'verified': time.time()})
            imported.append(model['id'])
        return {'imported': len(imported), 'model_ids': imported, 'duplicates': self.duplicates()}

    def _scan_check(self):
        if self.stop.is_set():
            raise ValueError('Das Einlesen wurde beim Beenden angehalten.')

    def duplicates(self):
        groups = {}
        suspects = {}
        for location in self.store.all('locations'):
            for name, sha in location['files'].items():
                if Path(name).suffix.lower() not in WEIGHTS and name not in location.get('weight_files', []):
                    continue
                groups.setdefault(sha, []).append({'location_id': location['id'], 'model_id': location['model_id'],
                                                  'path': str(Path(location['path']) / name), 'role': location['role']})
                suspects.setdefault(Path(name).name, []).append(sha)
        return [{'sha256': sha, 'copies': copies, 'intentional': any(c['role'] == 'archive' for c in copies)}
                for sha, copies in groups.items() if len(copies) > 1]

    def archive(self, location_id, root_id, batch_id, priority=50):
        location = self.store.get('locations', location_id)
        model = self.store.get('models', location['model_id'])
        root = self.store.get('roots', root_id)
        root_available(root)
        if root['role'] != 'archive':
            raise ValueError('Bitte einen Speicherort mit der Rolle Archiv wählen.')
        origin = Path(location['path']).resolve()
        destination = Path(root['path']).resolve()
        if destination.is_relative_to(origin) or origin.is_relative_to(destination):
            raise ValueError('Quelle und Archivziel dürfen nicht ineinander liegen.')
        files = []
        for name, sha in location['files'].items():
            from transfers import safe_target
            p = source_path(location, name)
            if not p.is_file() or p.is_symlink():
                raise ValueError('Eine Quelldatei fehlt. Bitte den Bestand erneut prüfen.')
            files.append({'path': name, 'local': str(p), 'size': p.stat().st_size, 'sha256': sha})
        plan = {**model, 'model_id': model['id'], 'files': files}
        return self.queue_plan(plan, root_id, batch_id, priority=priority, allow_duplicate=True)

    def edit_model(self, id, name, category, collection='', notes='', review='ungeprüft', license_notes=''):
        if category not in self.snapshot()['categories'] or review not in ('ungeprüft', 'privat geprüft', 'kommerziell geprüft', 'eingeschränkt', 'gesperrt'):
            raise ValueError('Unbekannte Kategorie oder Bewertung.')
        result = self.store.patch('models', id, name=name.strip() or 'Unbenannt', category=category,
                                 collection=collection.strip(), notes=notes, review=review,
                                 license_notes=license_notes, reviewed_at=time.time())
        return result

    def read_document(self, location_id, path):
        from transfers import safe_target
        location = self.store.get('locations', location_id)
        if path not in location['files']:
            raise ValueError('Dieses Dokument gehört nicht zum erfassten Modellstand.')
        name = Path(path).name.lower()
        if not name.startswith(('license', 'licence', 'copying', 'notice', 'readme')):
            raise ValueError('Nur Lizenzunterlagen und Modellkarten können hier geöffnet werden.')
        file = source_path(location, path)
        with file.open('rb') as stream:
            content = stream.read(512 * 1024 + 1)
        return {'name': path, 'text': content[:512 * 1024].decode('utf-8', errors='replace'), 'truncated': len(content) > 512 * 1024}
