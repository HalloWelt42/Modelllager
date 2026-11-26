"""Speicherübersicht je Dateisystem statt mehrfach je Ordner."""
import hashlib
import os
import plistlib
import shutil
import subprocess
import sys
import time
from pathlib import Path
from backups import package_key
from library import source_path


def volume_reachable(record):
    try:
        return bool(record.get('mount')) and Path(record['mount']).is_dir() and Path(record['mount']).stat().st_dev == record.get('device')
    except OSError:
        return False


class Pools:
    def pool_for_path(self, path):
        path = Path(path)
        device = path.stat().st_dev
        cache = getattr(self, '_pool_cache', {})
        if device in cache: return cache[device]
        mount = path.resolve()
        while mount.parent != mount:
            try:
                if mount.parent.stat().st_dev != device: break
                mount = mount.parent
            except OSError: break
        info = {}
        if sys.platform == 'darwin':
            try:
                answer = subprocess.run(['/usr/sbin/diskutil','info','-plist',str(path)], capture_output=True, timeout=2, check=True)
                info = plistlib.loads(answer.stdout)
            except (OSError, ValueError, subprocess.SubprocessError): pass
        uuid = info.get('VolumeUUID') or ''
        kind = 'local' if device == Path.home().stat().st_dev else 'external'
        identifier = 'volume:' + uuid if uuid else 'mount:' + hashlib.sha256(str(mount).encode()).hexdigest()[:24]
        name = 'Lokaler Speicher' if kind == 'local' else info.get('VolumeName') or mount.name or 'Datenlaufwerk'
        record = {'id': identifier, 'device': device, 'name': name, 'kind': kind, 'mount': str(mount)}
        self.store.put('pool_records', record)
        cache[device] = record
        self._pool_cache = cache
        return record

    def pool_catalogue(self):
        preferences = {item['id']: item for item in self.store.all('pool_preferences')}
        return [{**record, **preferences.get(record['id'], {})} for record in self.store.all('pool_records')]

    def set_pool_preferences(self, pool_id, name, kind):
        self.store.get('pool_records', pool_id)
        if kind not in ('local','nas','removable','external'): raise ValueError('Unbekannte Poolart.')
        self.store.put('pool_preferences', {'id':pool_id,'name':name.strip()[:120] or 'Speicherpool','kind':kind})
        return {'saved':True}

    def storage_overview(self):
        models = {model['id']:model for model in self.store.all('models')}
        roots = self.store.all('roots')
        pools, groups, globally_secured = {}, {}, set()
        physical_files = set()
        unique_content = {}
        catalogue = {item['id']:item for item in self.pool_catalogue()}
        def pool(record):
            label = catalogue.get(record['id'], record)
            return pools.setdefault(record['id'], {**label, 'packages':set(),'archive_packages':set(),'known_bytes':0,'logical_bytes':0,
                                                   'capacity':None,'free':None,'available':False,'paths':set(),'archive_roots':[],'file_count':0})
        for root in roots:
            try:
                if Path(root['path']).stat().st_dev != root['device']: raise OSError('Anderes Laufwerk')
                record = self.pool_for_path(root['path'])
                if root.get('pool_id') != record['id']: self.store.patch('roots',root['id'],pool_id=record['id'])
                entry = pool(record)
                entry['available'] = True
                entry['paths'].add(root['path'])
                if entry['capacity'] is None:
                    disk = shutil.disk_usage(root['path']);entry.update(capacity=disk.total,free=disk.free)
                if root['role']=='archive': entry['archive_roots'].append({'id':root['id'],'name':root['name']})
            except OSError:
                record = catalogue.get(root.get('pool_id')) or {'id':root.get('pool_id') or 'device:'+str(root['device']), 'name':'Nicht verbundenes Laufwerk','kind':'external','mount':''}
                entry = pool(record)
                entry['paths'].add(root['path'])
                if root['role']=='archive': entry['archive_roots'].append({'id':root['id'],'name':root['name']})
        for location in self.store.all('locations'):
            model = models.get(location['model_id'])
            if not model: continue
            available = False
            try:
                folder = Path(location['path'])
                if folder.is_symlink() or not folder.is_dir(): raise OSError('Ort fehlt')
                if location.get('device') is not None and folder.stat().st_dev != location['device']: raise OSError('Anderes Laufwerk')
                record = self.pool_for_path(folder)
                available = True
                if location.get('pool_id') != record['id']:
                    self.store.patch('locations',location['id'],pool_id=record['id'])
            except OSError:
                record = catalogue.get(location.get('pool_id')) or {'id':location.get('pool_id') or 'device:'+str(location.get('device','unknown')),
                                                                  'name':'Nicht verbundenes Laufwerk','kind':'external','mount':''}
            entry = pool(record)
            entry['paths'].add(location['path'])
            entry['available'] = entry['available'] or available
            if available and entry['capacity'] is None:
                try:
                    disk = shutil.disk_usage(location['path']);entry.update(capacity=disk.total,free=disk.free)
                except OSError: pass
            key = package_key(location['files'])
            entry['packages'].add(key)
            groups.setdefault(key,location['size'])
            sizes = {file['path']:file.get('size') or 0 for file in model.get('files',[])}
            intact = available
            for name, sha in location['files'].items():
                unique_content.setdefault(sha,sizes.get(name,0))
                if not available: continue
                try:
                    file = source_path(location,name);stat=file.stat()
                    if not file.is_file() or (sizes.get(name) and sizes[name]!=stat.st_size) or stat.st_mtime>location.get('verified',0)+2: intact=False
                    inode=(stat.st_dev,stat.st_ino)
                    unique_content[sha] = max(unique_content.get(sha,0),stat.st_size)
                    if inode not in physical_files:
                        physical_files.add(inode);entry['known_bytes']+=stat.st_blocks*512 if hasattr(stat,'st_blocks') else stat.st_size
                        entry['logical_bytes']+=stat.st_size;entry['file_count']+=1
                except (OSError,ValueError,RuntimeError): intact=False
            is_archive=location['role']=='archive' or any(root['role']=='archive' and Path(location['path']).is_relative_to(Path(root['path'])) for root in roots)
            if (intact or (not available and not volume_reachable(record))) and is_archive:
                entry['archive_packages'].add(key);globally_secured.add(key)
        represented = {location['model_id'] for location in self.store.all('locations')}
        for model in models.values():
            if model.get('ever_owned') and model['id'] not in represented:
                hashes={file['path']:file['sha256'] for file in model.get('files',[]) if file.get('sha256')}
                if hashes and not any(all(copy['files'].get(name)==sha for name,sha in hashes.items()) for copy in self.store.all('locations')): groups.setdefault(package_key(hashes),sum(file.get('size') or 0 for file in model.get('files',[])))
        result=[]
        for entry in pools.values():
            own = entry.pop('packages');secured = entry.pop('archive_packages')
            entry.update(package_count=len(own), secured_count=len(secured),
                         missing_count=len(set(groups)-secured) if entry['archive_roots'] else len(own-globally_secured),
                         paths=sorted(entry['paths']))
            result.append(entry)
        result.sort(key=lambda entry:(entry['kind']!='local',entry['name']))
        return {'pools':result,'total_packages':len(groups),'secured_packages':len(globally_secured),
                'missing_packages':len(set(groups)-globally_secured),'unique_bytes':sum(unique_content.values()),
                'missing_bytes':sum(size for key,size in groups.items() if key not in globally_secured),'checked':time.time()}
