"""Vereinigungsmenge erfasster Pakete ohne automatische Löschung sichern."""
import hashlib
import json
from pathlib import Path
from library import source_path
from transfers import root_available, Unavailable


def package_key(files):
    return hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()


class Backups:
    def backup_preview(self, root_id):
        root = self.store.get('roots', root_id)
        if root['role'] != 'archive': raise ValueError('Bitte ein Archivziel auswählen.')
        try:
            root_available(root)
            target_available = True
        except (OSError, ValueError, Unavailable):
            # Ein getrenntes Ziel bleibt als erfasster Bestand sichtbar.
            target_available = False
        record = next((item for item in self.store.all('pool_records') if item['id']==root.get('pool_id')), {})
        try: volume_present = bool(record.get('mount')) and Path(record['mount']).stat().st_dev == record.get('device')
        except OSError: volume_present = False
        groups = {}
        jobs = self.store.all('jobs')
        models = {model['id']: model for model in self.store.all('models')}
        roots = {item['id']: item for item in self.store.all('roots')}
        for location in self.store.all('locations'):
            key = package_key(location['files'])
            model = models.get(location['model_id'])
            if not model: continue
            state = {'id': location['id'], 'path': location['path'], 'role': location['role'], 'available': True, 'reason': ''}
            try:
                folder = Path(location['path'])
                if folder.is_symlink() or not folder.is_dir(): raise ValueError('Ort nicht erreichbar')
                if location.get('device') is not None and folder.stat().st_dev != location['device']: raise ValueError('Anderes Laufwerk am erfassten Pfad')
                if location.get('root_id') in roots:
                    source_root = roots[location['root_id']]
                    if Path(source_root['path']).stat().st_dev != source_root['device']: raise ValueError('Erfasstes Laufwerk wurde ersetzt')
                sizes = {file['path']: file.get('size') for file in model.get('files', [])}
                for name in location['files']:
                    file = source_path(location, name)
                    stat = file.stat()
                    if not file.is_file(): raise ValueError('Datei fehlt')
                    if sizes.get(name) is not None and sizes[name] != stat.st_size: raise ValueError('Dateigröße seit Erfassung verändert')
                    if stat.st_mtime > location.get('verified', 0) + 2: raise ValueError('Datei seit letzter Inhaltsprüfung verändert')
            except (OSError, ValueError, RuntimeError, Unavailable) as error:
                state.update(available=False, reason=str(error))
            in_target = Path(location['path']).is_relative_to(Path(root['path']))
            state['in_target'] = in_target
            group = groups.setdefault(key, {'key': key, 'name': model['name'], 'model_id': model['id'], 'repo': model.get('repo',''),
                                            'size': location['size'], 'file_count': len(location['files']), 'files': location['files'], 'copies': [], 'location_id': '', 'secured': False, 'planned': False})
            group['copies'].append(state)
            if in_target and (state['available'] or (not target_available and not volume_present)): group['secured'] = True
            if state['available'] and not in_target and not group['location_id']: group['location_id'] = location['id']
            if any(job['root_id'] == root_id and job['status'] not in ('completed','canceled','failed') and
                   all(any(file['path'] == name and file.get('sha256') == sha for file in job['files']) for name, sha in location['files'].items()) for job in jobs):
                group['planned'] = True
        represented = {location['model_id'] for location in self.store.all('locations')}
        for model in models.values():
            if model['id'] in represented or not model.get('ever_owned'): continue
            hashes = {file['path']: file['sha256'] for file in model.get('files', []) if file.get('sha256')}
            if not hashes: continue
            if any(all(copy['files'].get(name)==sha for name,sha in hashes.items()) for copy in self.store.all('locations')): continue
            key = package_key(hashes)
            groups.setdefault(key, {'key': key, 'name': model['name'], 'model_id': model['id'], 'repo': model.get('repo',''),
                                   'size': sum(file.get('size') or 0 for file in model.get('files', [])), 'file_count': len(hashes),
                                   'files': hashes, 'copies': [], 'location_id': '', 'secured': False, 'planned': False})
        rows = list(groups.values())
        for row in rows:
            row['status'] = 'offline' if row['secured'] and not target_available else 'secured' if row['secured'] else 'planned' if row['planned'] else 'missing' if row['location_id'] else 'unavailable'
            del row['files']
        return {'root': root, 'target_available': target_available, 'packages': rows,
                'total': len(rows), 'secured': sum(row['secured'] for row in rows),
                'missing_bytes': sum(row['size'] for row in rows if row['status'] == 'missing'),
                'missing': sum(row['status'] == 'missing' for row in rows),
                'unavailable': sum(row['status'] == 'unavailable' for row in rows)}

    def queue_backup(self, root_id, keys, batch_id=''):
        if not isinstance(keys, list) or len(keys) > 10000: raise ValueError('Ungültige Paketauswahl.')
        preview = self.backup_preview(root_id)
        if not preview['target_available']: raise ValueError('Das Archivziel ist nicht erreichbar. Bitte zuerst verbinden.')
        wanted = {row['key']: row for row in preview['packages'] if row['status'] == 'missing'}
        if not keys or any(key not in wanted for key in keys): raise ValueError('Die Auswahl ist nicht mehr aktuell. Bitte den Backupplan erneut prüfen.')
        if not batch_id: batch_id = self.create_batch('Backup vervollständigen')['id']
        self.store.get('batches', batch_id)
        created, errors = [], []
        for key in dict.fromkeys(keys):
            try:
                result = self.archive(wanted[key]['location_id'], root_id, batch_id)
                created.append(result['job']['id'])
            except (OSError, ValueError) as error:
                errors.append({'name': wanted[key]['name'], 'message': str(error)})
        return {'created': created, 'errors': errors, 'batch_id': batch_id}
