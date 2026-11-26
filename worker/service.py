"""Anwendungsdienst und dauerhafte Auftragssteuerung."""
import concurrent.futures
import json
import os
import re
import shutil
import threading
import time
import urllib.error
from pathlib import Path

from store import Store, uid
from transfers import RESERVE, Transfer, Paused, Unavailable, root_available, safe_target, safe_relative, atomic_json
from library import Library, source_path
from sources import Sources
from scans import Scans
from catalogue import Catalogue
from translations import Translations
from backups import Backups
from pools import Pools
from bestand import mehrfach
from bestand.dienst import BestandDienst, BEFEHLE as BESTAND_BEFEHLE
from retries import attempt_limit, retry_delay, retry_plan, transient_error


VERSION = '0.10.0'
CATEGORIES = ['Text', 'Embeddings', 'Reranker', 'Bild', 'Video', 'Sprache', 'Musik', 'Audio', '3D', 'Multimodal', 'OCR', 'Zeitreihen', 'Sonstige']


class Service(BestandDienst, Library, Sources, Scans, Catalogue, Translations, Backups, Pools):
    def __init__(self, folder, start=True, allow_local=False):
        self.store = Store(folder)
        self.stop = threading.Event()
        self.active = set()
        self.lock = threading.RLock()
        self.init_scans()
        self.init_catalogue()
        self.init_translations()
        self.init_bestand(folder)
        self.token = ''
        self.allow_local = allow_local
        self.executor = concurrent.futures.ThreadPoolExecutor(max_workers=4)
        if not self.store.all('settings'):
            self.store.put('settings', {'id': 'main', 'parallel': 2, 'bandwidth': 0, 'retries': 5})
        self.scheduler = threading.Thread(target=self.schedule, daemon=True)
        if start:
            self.scheduler.start()

    def call(self, method, params):
        allowed = {'snapshot', 'add_root', 'save_settings', 'create_batch', 'rename_batch', 'queue_plan',
                   'start_batch', 'job_action', 'set_priority', 'search', 'plan_repository', 'plan_url',
                   'start_scan', 'scan_roots', 'storage_overview', 'set_pool_preferences', 'backup_preview', 'queue_backup', 'cancel_scan', 'import_scan', 'archive', 'edit_model', 'set_token', 'remove_root', 'check_updates', 'edit_root', 'read_document', 'location_path', 'browse_path',
                   'catalogue_page', 'catalogue_archive', 'catalogue_details', 'watch_catalogue_model', 'set_catalogue_exclusion', 'set_catalogue_preferences', 'acknowledge_catalogue_notices', 'start_catalogue_check', 'cancel_catalogue_check',
                   'save_translation_settings', 'translation_service_models', 'read_description', 'description_state', 'translation_progress', 'translate_description', 'cancel_translation', 'save_description_correction'}
        allowed |= set(BESTAND_BEFEHLE) | {'katalog', 'version'}
        if method not in allowed:
            raise ValueError('Unbekannter Befehl.')
        return getattr(self, method)(**params)

    def snapshot(self):
        roots = []
        for root in self.store.all('roots'):
            try:
                root_available(root)
                root['available'] = True
                disk = shutil.disk_usage(root['path'])
                root.update(free=disk.free, total=disk.total)
            except (OSError, Unavailable):
                root.update(available=False, free=0, total=0)
            roots.append(root)
        settings = self.store.get('settings', 'main')
        settings['max_attempts'] = attempt_limit(settings)
        jobs = self.store.all('jobs')
        for job in jobs:
            job['retry_plan'] = retry_plan(job, settings)
            if job['status'] != 'running':
                job['speed'] = 0
        return {'models': self.store.all('models'), 'locations': self.store.all('locations'),
                'jobs': jobs, 'batches': self.store.all('batches'), 'roots': roots, 'pools': self.pool_catalogue(),
                'logs': self.store.latest('logs', 100), 'settings': settings, 'retry_policy': retry_plan({}, settings),
                'scan': self.scan_snapshot(), 'categories': CATEGORIES, 'duplicates': self.duplicates(), 'token_set': bool(self.token), 'catalogue': self.catalogue_snapshot(), 'translation': self.translation_snapshot(), 'version': VERSION}

    def version(self):
        return {'version': VERSION}

    def katalog(self):
        """Schublade Katalog: ungelesene Neuheiten und die zuletzt gezeigten Einträge."""
        k = self.catalogue_snapshot()
        return {'neu_ungelesen': sum(1 for n in k['notices'] if n.get('unread')),
                'zuletzt_geprueft': k['last_checked'], 'pruefung': k['check'],
                'eintraege': [mehrfach.katalog_einordnen(
                    {'repo': m.get('repo', ''), 'format': m.get('format', ''), 'parameter': m.get('parameters') or 0,
                     'kategorie': m.get('category', '')}, self._karten(), self.wissen) for m in k['recent'][:20]]}

    def add_root(self, path, name, role='archive'):
        p = Path(path).expanduser()
        if not p.is_absolute() or not p.is_dir() or p.is_symlink() or not os.access(p, os.W_OK):
            raise ValueError('Bitte einen vorhandenen, beschreibbaren Ordner wählen.')
        path = str(p.resolve())
        if role not in ('archive', 'use'):
            raise ValueError('Unbekannte Speicherrolle.')
        for root in self.store.all('roots'):
            if path == root['path']:
                raise ValueError('Dieser Speicherort ist bereits eingetragen.')
        result = self.store.put('roots', {'id': uid(), 'path': path, 'name': name.strip() or p.name,
                                       'role': role, 'device': p.stat().st_dev, 'pool_id': self.pool_for_path(p)['id']})
        self.classify_locations()
        return result

    def classify_locations(self):
        roots = sorted(self.store.all('roots'), key=lambda root: len(root['path']), reverse=True)
        for location in self.store.all('locations'):
            root = next((root for root in roots if Path(location['path']).is_relative_to(Path(root['path']))), None)
            if root: self.store.patch('locations',location['id'],root_id=root['id'],role=root['role'])

    def remove_root(self, id):
        if any(j['root_id'] == id and j['status'] not in ('completed', 'canceled') for j in self.store.all('jobs')):
            raise ValueError('Diesem Speicherort sind noch offene Aufträge zugeordnet.')
        self.store.remove('roots', id)

    def edit_root(self, id, name, path, role):
        root = self.store.get('roots', id)
        p = Path(path).expanduser()
        if not p.is_absolute() or not p.is_dir() or p.is_symlink() or not os.access(p, os.W_OK):
            raise ValueError('Bitte einen vorhandenen, beschreibbaren Ordner auswählen.')
        if str(p.resolve()) != root['path']:
            raise ValueError('Ein bestehender Speicherort muss am selben Pfad erneut verbunden werden. Für einen anderen Pfad bitte einen neuen Speicherort anlegen.')
        if role not in ('archive', 'use'):
            raise ValueError('Unbekannte Speicherrolle.')
        if any(j['root_id'] == id and j['status'] == 'running' for j in self.store.all('jobs')):
            raise ValueError('Vor dem Bearbeiten bitte laufende Aufträge für diesen Speicherort anhalten.')
        result = self.store.patch('roots', id, name=name.strip() or p.name, role=role, device=p.stat().st_dev)
        self.classify_locations()
        return result

    def save_settings(self, parallel=None, bandwidth=None, retries=None, max_attempts=None):
        current = self.store.get('settings', 'main')
        parallel = current['parallel'] if parallel is None else parallel
        bandwidth = current['bandwidth'] if bandwidth is None else bandwidth
        maximum = attempt_limit({'max_attempts': max_attempts}) if max_attempts is not None else attempt_limit({'retries': retries}) if retries is not None else attempt_limit(current)
        return self.store.put('settings', {'id': 'main', 'parallel': max(1, min(4, int(parallel))),
                                          'bandwidth': max(0, min(10000, float(bandwidth))),
                                          'max_attempts': maximum, 'retries': maximum - 1})

    def set_token(self, token):
        self.token = token.strip()
        return {'saved': True}

    def location_path(self, id):
        location = self.store.get('locations', id)
        path = Path(location['path'])
        if not path.is_dir() or path.is_symlink():
            raise ValueError('Der erfasste Modellordner ist derzeit nicht verfügbar.')
        return {'path': str(path.resolve())}

    def browse_path(self, kind, id, parent=False):
        if kind == 'location':
            path = Path(self.location_path(id)['path'])
        elif kind == 'root':
            root = self.store.get('roots', id)
            root_available(root)
            path = Path(root['path'])
        elif kind == 'job':
            job = self.store.get('jobs', id)
            root = self.store.get('roots', job['root_id'])
            root_available(root)
            path = safe_target(root['path'], job['folder'])
        else:
            raise ValueError('Unbekannte Ordnerzuordnung.')
        if parent:
            path = path.parent
        if not path.is_dir() or path.is_symlink():
            raise ValueError('Dieser Ordner ist noch nicht vorhanden oder derzeit nicht verfügbar. Bei neuen Aufträgen kannst du den Ziel-Speicherort öffnen.')
        return {'path': str(path.resolve())}

    def create_batch(self, name):
        return self.store.put('batches', {'id': uid(), 'name': name.strip() or 'Neue Sammlung', 'created': time.time()})

    def rename_batch(self, id, name):
        return self.store.patch('batches', id, name=name.strip() or 'Sammlung')

    def queue_plan(self, plan, root_id, batch_id, files=None, priority=50, allow_duplicate=False, force_download=False):
        root = self.store.get('roots', root_id)
        self.store.get('batches', batch_id)
        if plan.get('category') not in CATEGORIES:
            raise ValueError('Unbekannte Modellkategorie.')
        items = plan['files']
        if files is not None:
            items = [f for f in items if f['path'] in files or f.get('companion')]
        if not items or not any(not f.get('companion') for f in items):
            raise ValueError('Bitte mindestens eine Modelldatei auswählen.')
        names = [item['path'] for item in items]
        if len(names) != len(set(names)):
            raise ValueError('Mehrere Quelldateien haben denselben Zielnamen. Die Auswahl muss eindeutige Dateipfade enthalten.')
        if any(name.endswith(('.part', '.part.json')) for name in names):
            raise ValueError('Die Dateiendungen .part und .part.json sind für unvollständige Übertragungen reserviert.')
        for item in items:
            safe_relative(item['path'])
            if not item.get('local'):
                from transfers import validate_url
                validate_url(item['url'], self.allow_local)
        identity = plan['identity']
        existing = [l for l in self.store.all('locations') if l['identity'] == identity]
        pending = [j for j in self.store.all('jobs') if j['identity'] == identity and j['root_id'] == root_id and j['status'] not in ('completed', 'canceled')]
        if pending and not force_download:
            raise ValueError('Dieser Modellstand ist für das Ziel bereits eingeplant oder vorhanden.')
        at_target = [l for l in existing if l.get('root_id') == root_id]
        if not force_download and at_target and all(any(f['path'] in l['files'] for l in at_target) for f in items):
            raise ValueError('Alle gewählten Dateien dieses Modellstands sind am Ziel bereits vorhanden.')
        known = {}
        for location in self.store.all('locations'):
            for name, sha in location['files'].items():
                try: path = source_path(location, name)
                except (OSError, ValueError): continue
                if path.is_file() and not path.is_symlink():
                    known[sha] = str(path)
        matching = any(f.get('sha256') in known for f in items)
        recorded_hashes = {sha for location in self.store.all('locations') for sha in location['files'].values()}
        unavailable_known = [file['path'] for file in items if file.get('sha256') in recorded_hashes and file.get('sha256') not in known]
        if unavailable_known and not force_download:
            raise ValueError('Dateien sind bereits erfasst, ihre Speicherorte aber derzeit nicht erreichbar. Laufwerk verbinden oder erneutes Herunterladen ausdrücklich auswählen: ' + ', '.join(unavailable_known[:5]))
        if (existing or matching) and not allow_duplicate and not at_target and not force_download:
            return {'duplicate': True, 'locations': existing,
                    'message': 'Dieser Modellstand ist bereits lokal vorhanden. Für eine gewünschte Archivkopie bitte ausdrücklich bestätigen.'}
        if force_download:
            if any(not item.get('url') for item in items): raise ValueError('Erneutes Herunterladen benötigt eine ursprüngliche Downloadquelle.')
            items = [{key: value for key, value in item.items() if key != 'local'} for item in items]
            known = {}
        items = [dict(f, local=known[f['sha256']]) if not f.get('local') and f.get('sha256') in known else dict(f) for f in items]
        folder = plan.get('folder') or ('/'.join([plan['category'], re.sub(r'[^\w.\-/]', '_', plan.get('repo') or plan['name']), plan['revision'][:16]]))
        if force_download: folder += '/erneut-' + uid()[:12]
        safe_relative(folder)
        prior_model = next((m for m in self.store.all('models') if m['identity'] == identity), None)
        model_id = plan.get('model_id') or (prior_model['id'] if prior_model else uid())
        if not plan.get('model_id'):
            combined = {f['path']: f for f in (prior_model or {}).get('files', [])}
            combined.update({f['path']: f for f in items})
            self.store.put('models', {k: v for k, v in {**plan, **(prior_model or {}), 'id': model_id, 'files': list(combined.values()),
                           'notes': (prior_model or {}).get('notes', ''), 'review': (prior_model or {}).get('review', 'ungeprüft'),
                           'collection': (prior_model or {}).get('collection', ''),
                           'created': (prior_model or {}).get('created', time.time())}.items() if k != 'token'})
        job = {'id': uid(), 'model_id': model_id, 'name': plan['name'], 'identity': identity,
               'batch_id': batch_id, 'root_id': root_id, 'folder': folder, 'files': items,
               'kind': 'copy' if all(f.get('local') for f in items) else 'download', 'priority': max(0, min(100, int(priority))),
               'status': 'draft', 'done': 0, 'total': sum(f.get('size') or 0 for f in items),
               'unknown_size': any(f.get('size') is None for f in items), 'speed': 0,
               'attempt': 0, 'error': '', 'created': time.time(), 'retry_at': 0, 'completed_files': {}}
        self.store.put('jobs', job)
        self.store.log(job['id'], 'Auftrag gesammelt. Noch nicht gestartet.')
        return {'job': job, 'duplicate': False}

    def start_batch(self, id):
        for job in self.store.all('jobs'):
            if job['batch_id'] == id and job['status'] in ('draft', 'paused', 'failed', 'waiting'):
                self.store.patch('jobs', job['id'], status='queued', error='', attempt=0, retry_at=0)

    def job_action(self, id, action):
        with self.lock:
            job = self.store.get('jobs', id)
            if job['status'] in ('completed', 'canceled'):
                raise ValueError('Der Auftrag ist bereits abgeschlossen.')
            if action == 'pause':
                self.store.patch('jobs', id, status='paused', speed=0)
            elif action == 'resume':
                self.store.patch('jobs', id, status='queued', error='', attempt=0, retry_at=0)
            elif action == 'cancel':
                self.store.patch('jobs', id, status='canceled', speed=0)
            else:
                raise ValueError('Unbekannte Auftragsaktion.')
            self.store.log(id, {'pause': 'Auftrag angehalten.', 'resume': 'Auftrag fortgesetzt.', 'cancel': 'Auftrag abgebrochen. Teilstücke bleiben erhalten.'}[action])

    def set_priority(self, id, priority):
        self.store.patch('jobs', id, priority=max(0, min(100, int(priority))))

    def schedule(self):
        last_error = ''
        while not self.stop.wait(.4):
            try:
                self.schedule_once()
                last_error = ''
            except Exception as e:
                # Ein einzelner Fehler darf den Planer nicht still beenden, sonst startet bis zum Neustart nichts mehr.
                # Gleiche Meldungen nur einmal protokollieren, damit der Verlauf nicht vollläuft.
                message = 'Planungsdurchlauf fehlgeschlagen: ' + str(e)[:300]
                if message != last_error:
                    self.store.log('planer', message)
                    last_error = message

    def schedule_once(self):
        with self.lock:
            capacity = self.store.get('settings', 'main')['parallel'] - len(self.active)
            ready = sorted((j for j in self.store.all('jobs') if j['status'] in ('queued', 'retry', 'waiting')
                            and j.get('retry_at', 0) <= time.time() and j['id'] not in self.active),
                           key=lambda j: (-j['priority'], j['created']))
            available_jobs = []
            for job in ready:
                if job['status'] in ('retry', 'waiting') and job.get('attempt', 0) >= attempt_limit(self.store.get('settings', 'main')):
                    self.store.patch('jobs', job['id'], status='failed', retry_at=0, speed=0)
                    self.store.log(job['id'], 'Die eingestellte Versuchsgrenze ist erreicht. Keine weitere automatische Wiederaufnahme.')
                else:
                    available_jobs.append(job)
            for job in available_jobs[:max(0, capacity)]:
                self.active.add(job['id'])
                self.store.patch('jobs', job['id'], status='running', error='', speed=0)
                self.executor.submit(self.execute, job['id'])

    def execute(self, id):
        try:
            self.run_job(id)
        finally:
            # Auch bei Anhalten vor dem Start oder einem frühen Fehler den Platz freigeben,
            # sonst überspringt der Planer den Auftrag dauerhaft.
            with self.lock:
                self.active.discard(id)
                if self.store.get('jobs', id)['status'] == 'running':
                    self.store.patch('jobs', id, status='paused', speed=0)

    def run_job(self, id):
        job = self.store.get('jobs', id)
        if job['status'] != 'running':
            return
        self.store.patch('jobs', id, attempts_total=job.get('attempts_total', job.get('attempt', 0)) + 1)
        root = self.store.get('roots', job['root_id'])
        started = time.monotonic()
        session_done = 0
        last_update = 0
        done = 0

        def check():
            if self.stop.is_set() or self.store.get('jobs', id)['status'] != 'running':
                raise Paused()
            root_available(root)

        def progress(n, reused=False):
            nonlocal done, session_done, last_update
            done += n
            if not reused:
                session_done += n
            now = time.monotonic()
            settings = self.store.get('settings', 'main')
            limit = settings['bandwidth'] * 1024 * 1024 / max(1, settings['parallel'])
            if limit:
                delay = session_done / limit - (now - started)
                while delay > 0:
                    check()
                    time.sleep(min(.1, delay))
                    delay -= .1
            if now - last_update > .2:
                self.store.patch('jobs', id, done=done, speed=session_done / max(.01, now - started))
                last_update = now

        try:
            check()
            base = safe_target(root['path'], job['folder'])
            available = shutil.disk_usage(root['path']).free
            partial = sum((safe_target(base, f['path']).with_name(Path(f['path']).name + '.part').stat().st_size
                           if safe_target(base, f['path']).with_name(Path(f['path']).name + '.part').is_file() else 0) for f in job['files'])
            required = sum((f.get('size') or 0) for f in job['files'] if f['path'] not in job['completed_files'])
            if available < max(0, required - partial) + RESERVE:
                raise Unavailable('Auf dem Ziellaufwerk ist nicht genügend freier Speicher vorhanden.')
            base.mkdir(parents=True, exist_ok=True)
            transfer = Transfer(check, progress, self.token, self.allow_local)
            verified = dict(job['completed_files'])
            # Dateien, die ein früherer Auftrag in diesem revisionsgebundenen Ordner bereits geprüft abgelegt hat
            # (etwa README und config.json bei einer zweiten Quantisierung), gegen die erfasste Prüfsumme abgleichen.
            recorded = next((l.get('files', {}) for l in self.store.all('locations') if l['path'] == str(base)), {})
            for item in job['files']:
                if not item.get('sha256') and recorded.get(item['path']):
                    item = {**item, 'sha256': recorded[item['path']]}
                check()
                self.store.patch('jobs', id, current_file=item['path'])
                target = safe_target(base, item['path'])
                if item['path'] in verified:
                    from transfers import digest
                    if target.is_file() and digest(target, check) == verified[item['path']]:
                        done += target.stat().st_size
                        continue
                    raise ValueError('Eine bereits geprüfte Zieldatei wurde verändert. Der Auftrag wurde angehalten.')
                sha = transfer.receive(item, target)
                verified[item['path']] = sha
                self.store.patch('jobs', id, completed_files=verified, done=done)
            check()
            model = self.store.get('models', job['model_id'])
            metadata = base / '.modelllager'
            if metadata.is_symlink():
                raise ValueError('Unzulässige Verknüpfung im Metadatenordner.')
            metadata.mkdir(exist_ok=True)
            existing_location = next((l for l in self.store.all('locations') if l['path'] == str(base)), None)
            all_files = {**(existing_location or {}).get('files', {}), **verified}
            atomic_json(metadata / 'manifest.json', {'version': 1, 'identity': job['identity'], 'model': model,
                        'files': all_files, 'completed': time.time(), 'role': root['role']})
            self.store.put('locations', {'id': existing_location['id'] if existing_location else uid(), 'model_id': job['model_id'], 'identity': job['identity'],
                           'root_id': root['id'], 'path': str(base), 'role': root['role'], 'device': base.stat().st_dev, 'pool_id': self.pool_for_path(base)['id'],
                           'size': sum(safe_target(base, name).stat().st_size for name in all_files), 'verified': time.time(), 'files': all_files})
            self.store.patch('models', job['model_id'], ever_owned=True)
            with self.lock:
                # Anhalten oder Abbrechen nach dem letzten Prüfpunkt behält Vorrang vor "Vollständig".
                if self.store.get('jobs', id)['status'] == 'running':
                    self.store.patch('jobs', id, status='completed', done=done, speed=0, error='')
            self.store.log(id, 'Alle Dateien geprüft und Manifest geschrieben.')
        except Paused:
            if self.store.get('jobs', id)['status'] == 'running':
                self.store.patch('jobs', id, status='paused', speed=0)
        except Exception as e:
            with self.lock:
                if self.store.get('jobs', id)['status'] != 'running':
                    return
                attempt = job.get('attempt', 0) + 1
                retry = (isinstance(e, Unavailable) or transient_error(e)) and attempt < attempt_limit(self.store.get('settings', 'main'))
                error = str(e)
                if self.token:
                    error = error.replace(self.token, '[Zugangsdaten entfernt]')
                error = re.sub(r'https?://\S+', '[Adresse]', error)[:500]
                header = e.headers.get('Retry-After') if isinstance(e, urllib.error.HTTPError) and e.headers else None
                delay = retry_delay(attempt, header) if retry else 0
                state = ('waiting' if isinstance(e, Unavailable) else 'retry') if retry else 'failed'
                self.store.patch('jobs', id, status=state, error=error, attempt=attempt,
                                 retry_at=time.time() + delay if retry else 0, speed=0)
                self.store.log(id, f'Versuch {attempt} fehlgeschlagen. ' +
                               (f'Wiederaufnahme in {int(delay)} Sekunden: ' if retry else 'Keine automatische Wiederaufnahme: ') + error)

    def close(self):
        self.stop.set()
        self.catalogue_cancel.set()
        self.translation_cancel.set()
        if self.catalogue_thread and self.catalogue_thread.is_alive():
            self.catalogue_thread.join(timeout=1)
        self.scan_cancel.set()
        if self.scheduler.is_alive():
            self.scheduler.join(timeout=2)
        self.scan_executor.shutdown(wait=True, cancel_futures=True)
        self.executor.shutdown(wait=True, cancel_futures=True)
        self.store.db.close()
