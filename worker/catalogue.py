"""Fortlaufender Modellkatalog, Größenmetadaten und gespeicherte Änderungshinweise."""
import concurrent.futures
import datetime
import hashlib
import json
import re
import threading
import time
import urllib.parse
import urllib.request
from runtime import assess
from sources import TASKS
from store import uid
from transfers import open_request

GIB = 1024 ** 3
ARCHIVE_FAMILIES = [('Kimi', 'moonshotai/Kimi'), ('DeepSeek', 'deepseek-ai/DeepSeek'),
                    ('Qwen', 'Qwen/Qwen'), ('GLM', 'zai-org/GLM'), ('MiniMax', 'MiniMaxAI/MiniMax'),
                    ('Llama', 'meta-llama/Llama'), ('Mistral', 'mistralai/'), ('gpt-oss', 'openai/gpt-oss')]
EXPAND = ['safetensors', 'cardData', 'config', 'pipeline_tag', 'downloads', 'library_name', 'createdAt', 'lastModified', 'sha', 'tags']


def family_of(name):
    """Familienname einer Variante: Name ohne Quantisierungs- und Formatzusätze."""
    return re.sub(r'[-_](?:Q\d\w*|\d+(?:\.\d+)?[-_]?(?:bit|bpw)|bf16|fp16|f16|fp32|f32|mlx|gguf)(?=$|[-_])', '', name.split('/')[-1], flags=re.I)


def catalogue_row(model, format='mlx'):
    repo = model.get('id') or model.get('modelId') or ''
    name = repo.split('/')[-1]
    config = model.get('config') or {}
    quant = config.get('quantization_config') or config.get('quantization') or {}
    bit_match = re.search(r'(?:^|[-_])(\d+(?:\.\d+)?)[-_]?(?:bit|bpw)(?:$|[-_])|(?:^|[-_])Q(\d)(?:[_-]|$)', name, re.I)
    bits = quant.get('bits') if isinstance(quant, dict) else None
    if not isinstance(bits, (int, float)) and bit_match:
        bits = float(bit_match.group(1) or bit_match.group(2))
    if not isinstance(bits, (int, float)):
        bits = 16 if re.search(r'(?:bf16|fp16|f16)', name, re.I) else 32 if re.search(r'(?:fp32|f32)', name, re.I) else None
    tensors = model.get('safetensors') or {}
    parameters = tensors.get('total')
    basis = 'Metadaten'
    if not isinstance(parameters, (int, float)) or parameters <= 0:
        match = re.search(r'(\d+(?:\.\d+)?)\s*([BMT])(?:[-_.]|$|A\d)', name, re.I)
        parameters = float(match.group(1)) * ({'T': 1e12, 'B': 1e9, 'M': 1e6}[match.group(2).upper()]) if match else None
        basis = 'Aus Modellkennung abgeleitet' if parameters else 'Nicht angegeben'
    estimate = int(parameters * bits / 8) if parameters and bits and 0 < bits <= 64 else None
    family = family_of(name)
    card = model.get('cardData') or {}
    license = card.get('license', 'unbekannt')
    if isinstance(license, list): license = ', '.join(str(value) for value in license)
    task = model.get('pipeline_tag') or ''
    category = next((category for category, tag in TASKS.items() if tag == task), 'Sonstige')
    return {'repo': repo, 'name': name, 'family': family, 'format': format, 'category': category,
            'task': task, 'parameters': parameters, 'parameter_basis': basis, 'bits': bits,
            'weight_estimate': estimate, 'weight_bytes': None, 'planning_bytes': int(estimate * 1.25 + 4 * GIB) if estimate else None,
            'license': str(license), 'downloads': model.get('downloads') or 0, 'revision': model.get('sha') or '',
            'created': model.get('createdAt') or '', 'updated': model.get('lastModified') or '',
            'base_models': card.get('base_model') if isinstance(card.get('base_model'), list) else [card['base_model']] if isinstance(card.get('base_model'), str) else [],
            'compatibility': 'Mac-Format, Laufzeitversion prüfen' if format in ('mlx', 'gguf') else 'Mac-Laufzeit und Modellunterstützung prüfen',
            'runtime_assessment': assess(config, tensors.get('parameters'), model.get('tags'), model.get('library_name') or '', estimate, repo)}


class Catalogue:
    def init_catalogue(self):
        self.catalogue_lock = threading.RLock()
        self.catalogue_cursors = {}
        self.catalogue_cancel = threading.Event()
        self.catalogue_thread = None
        self.catalogue_check = {'status': 'idle', 'checked': 0, 'total': 0, 'current': '', 'errors': []}

    def catalogue_snapshot(self):
        settings = self.store.all('catalogue_preferences')
        meta = self.store.all('catalogue_meta')
        recent = self.store.all('catalogue_recent')
        return {'auto_enabled': settings[0]['enabled'] if settings else True,
                'last_checked': meta[0].get('last_checked', 0) if meta else 0,
                'watching': self.store.all('catalogue_watch'),
                # Ausgeblendetes bleibt gespeichert, wird aber nicht angeboten; "Wieder anzeigen" bringt es zurück.
                'notices': [notice for notice in self.store.all('catalogue_notices') if not self.catalogue_excluded(notice.get('repo', ''))],
                'recent': [model for model in (recent[0]['models'] if recent else []) if not self.catalogue_excluded(model.get('repo', ''))],
                'exclusions': self.store.all('catalogue_exclusions'), 'check': dict(self.catalogue_check)}

    def catalogue_excluded(self, repo):
        keys = {(entry['kind'], entry['key']) for entry in self.store.all('catalogue_exclusions')}
        return ('repo', repo) in keys or ('family', family_of(repo)) in keys

    def set_catalogue_exclusion(self, kind, key, label='', excluded=True):
        if kind not in ('repo', 'family'): raise ValueError('Unbekannte Art des Ausblendens.')
        key = str(key).strip()
        if kind == 'repo' and (not re.fullmatch(r'[\w.-]+/[\w.-]+', key) or any(part in ('.', '..') for part in key.split('/'))):
            raise ValueError('Ungültige Modellkennung.')
        if kind == 'family' and not re.fullmatch(r'[\w.\- ]{1,200}', key): raise ValueError('Ungültiger Familienname.')
        ident = kind + ':' + key
        if not excluded:
            self.store.remove('catalogue_exclusions', ident)
            return None
        label = re.sub(r'[\x00-\x1f]', '', str(label or key))[:200]
        return self.store.put('catalogue_exclusions', {'id': ident, 'kind': kind, 'key': key, 'label': label, 'created': time.time()})

    def catalogue_url(self, query='', category='', format='mlx', sort='downloads', limit=60):
        if format not in ('mlx', 'gguf', 'diffusers', 'all') or sort not in ('downloads', 'createdAt', 'lastModified'):
            raise ValueError('Unbekannte Katalogansicht.')
        params = {'sort': sort, 'direction': -1, 'limit': max(1, min(60, int(limit))), 'expand': EXPAND}
        if format != 'all': params['filter'] = format
        if query.strip():
            # Quellenkennungen als Autor und Namenssuche abfragen, damit fremde Kopien die Originale nicht verdrängen.
            source = re.fullmatch(r'([\w.-]+)/([\w.-]*)', query.strip())
            if source:
                params['author'] = source.group(1)
                if source.group(2): params['search'] = source.group(2)
            else:
                params['search'] = query.strip()
        if category in TASKS: params['pipeline_tag'] = TASKS[category]
        return 'https://huggingface.co/api/models?' + urllib.parse.urlencode(params, doseq=True)

    def catalogue_request(self, url):
        parsed = urllib.parse.urlsplit(url)
        if parsed.scheme != 'https' or parsed.netloc != 'huggingface.co' or parsed.path != '/api/models' or parsed.username:
            raise ValueError('Ungültige Katalogfortsetzung.')
        headers = {'Accept': 'application/json'}
        if self.token: headers['Authorization'] = 'Bearer ' + self.token
        with open_request(urllib.request.Request(url, headers=headers), timeout=15) as response:
            payload = response.read(8 * 1024 * 1024 + 1)
            if len(payload) > 8 * 1024 * 1024: raise ValueError('Die Metadaten sind zu umfangreich. Bitte die Suche eingrenzen.')
            models = json.loads(payload)
            match = re.search(r'<([^>]+)>\s*;\s*rel="?next"?', response.headers.get('Link', ''))
            return models, match.group(1) if match else ''

    def catalogue_page(self, query='', category='', format='mlx', sort='downloads', cursor='', limit=60):
        with self.catalogue_lock:
            entry = self.catalogue_cursors.get(cursor) if cursor else None
        if cursor:
            if not entry or time.time() - entry['time'] > 3600:
                raise ValueError('Die Katalogansicht ist abgelaufen. Bitte die Suche erneut starten.')
            url, format = entry['url'], entry['format']
        else:
            url = self.catalogue_url(query, category, format, sort, limit)
        cache_id = hashlib.sha256(url.encode()).hexdigest()
        try:
            models, next_url = self.catalogue_request(url)
        except Exception:
            cached = next((entry for entry in self.store.all('catalogue_cache') if entry['id'] == cache_id), None)
            if not cached: raise
            return {'models': cached['rows'], 'cursor': '', 'checked': cached['checked'], 'warning': 'Online-Katalog nicht erreichbar. Angezeigt wird die zuletzt gespeicherte Metadatenansicht.'}
        rows = [catalogue_row(model, format) for model in models if model.get('id') or model.get('modelId')]
        next_cursor = ''
        if next_url:
            next_cursor = uid()
            with self.catalogue_lock:
                self.catalogue_cursors = {key: value for key, value in self.catalogue_cursors.items() if time.time() - value['time'] < 3600}
                self.catalogue_cursors[next_cursor] = {'url': next_url, 'format': format, 'time': time.time()}
        self.store.put('catalogue_cache', {'id': cache_id, 'rows': rows, 'checked': time.time()})
        return {'models': rows, 'cursor': next_cursor, 'checked': time.time()}

    def catalogue_archive(self):
        """Große Originalmodelle unabhängig von Mac-Format und RAM-Budget anbieten."""
        def family_entry(family):
            name, query = family
            entry = {'name': name, 'query': query, 'models': [], 'warning': ''}
            try:
                page = self.catalogue_page(query=query, format='all', sort='createdAt', limit=30)
                candidates = [row for row in page['models'] if row['repo'].lower().startswith(query.lower())]
                # Unter den jüngsten Originalen die größte bekannte Parameterzahl wählen.
                candidates.sort(key=lambda row: (row.get('parameters') or 0, row.get('created') or ''), reverse=True)
                entry['models'] = candidates[:1]
                entry['warning'] = page.get('warning', '')
                if not candidates:
                    entry['warning'] = 'Kein passender Metadatensatz verfügbar. Die Familiensuche bleibt erreichbar.'
            except Exception:
                entry['warning'] = 'Metadaten derzeit nicht erreichbar. Die Familiensuche bleibt erreichbar.'
            return entry
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            return {'families': list(pool.map(family_entry, ARCHIVE_FAMILIES)), 'checked': time.time()}

    def catalogue_details(self, repo, revision=''):
        if not re.fullmatch(r'[\w.-]+/[\w.-]+', repo): raise ValueError('Ungültige Modellkennung.')
        if revision and not re.fullmatch('[a-f0-9]{40}', revision): raise ValueError('Ungültiger Versionsstand.')
        cached = None
        if revision:
            try: cached = self.store.get('catalogue_file_metadata',repo+'@'+revision)
            except ValueError: pass
        if cached:
            metadata = cached
        else:
            info = self.hub().model_info(repo, revision=revision, files_metadata=True, timeout=12) if revision else self.hub().model_info(repo, files_metadata=True)
            if revision and info.sha != revision: raise ValueError('Die Quelle meldet eine andere als die angefragte Revision.')
            groups = []
            safe_files = [file for file in info.siblings or [] if file.size is not None]
            def variant(label, files):
                hashes = {file.rfilename: getattr(getattr(file,'lfs',None),'sha256',None) for file in files}
                return {'label':label,'bytes':sum(file.size for file in files),'files':[file.rfilename for file in files],'hashes':hashes}
            tensors = [file for file in safe_files if file.rfilename.endswith(('.safetensors', '.npz'))]
            if tensors: groups.append(variant('Tensor-Gewichte zusammen', tensors))
            for file in safe_files:
                if file.rfilename.lower().endswith(('.gguf', '.bin', '.pt', '.pth', '.ckpt')): groups.append(variant(file.rfilename,[file]))
            metadata = {'id':repo+'@'+str(info.sha),'repo':repo,'revision':info.sha,'variants':groups}
            self.store.put('catalogue_file_metadata',metadata)
        known = {}
        for location in self.store.all('locations'):
            for sha in location['files'].values(): known.setdefault(sha,[]).append(location['role'])
        groups = []
        for item in metadata['variants']:
            hashes = list(item['hashes'].values())
            present = bool(hashes) and all(sha and sha in known for sha in hashes)
            archived = present and all('archive' in known[sha] for sha in hashes)
            groups.append({**item,'present':present,'archived':archived})
        return {'repo':repo,'revision':metadata['revision'],'variants':groups,
                'presence':{'all_weights':bool(groups) and all(item['present'] for item in groups),'some_weights':any(item['present'] for item in groups),
                            'archived_weights':bool(groups) and all(item['archived'] for item in groups)},
                'note':'SHA-256-Abgleich mit allen erfassten Orten. Gewichte und vollständige Modellpakete werden unterschieden; Begleitdateien können noch fehlen.'}

    def watch_catalogue_model(self, repo, revision='', enabled=True):
        if not re.fullmatch(r'[\w.-]+/[\w.-]+', repo): raise ValueError('Ungültige Modellkennung.')
        if revision and not re.fullmatch('[a-f0-9]{40}', revision): raise ValueError('Ungültiger Versionsstand.')
        if not enabled:
            self.store.remove('catalogue_watch', repo)
            return None
        return self.store.put('catalogue_watch', {'id': repo, 'repo': repo, 'baseline': revision, 'added': time.time()})

    def set_catalogue_preferences(self, enabled):
        return self.store.put('catalogue_preferences', {'id': 'main', 'enabled': bool(enabled)})

    def acknowledge_catalogue_notices(self):
        for notice in self.store.all('catalogue_notices'): self.store.patch('catalogue_notices', notice['id'], unread=False)

    def cancel_catalogue_check(self):
        self.catalogue_cancel.set()
        return dict(self.catalogue_check)

    def start_catalogue_check(self, force=True):
        with self.catalogue_lock:
            if self.catalogue_thread and self.catalogue_thread.is_alive(): return dict(self.catalogue_check)
            snapshot = self.catalogue_snapshot()
            if not force and (not snapshot['auto_enabled'] or time.time() - snapshot['last_checked'] < 86400): return dict(self.catalogue_check)
            self.catalogue_cancel.clear()
            self.catalogue_check = {'status': 'running', 'checked': 0, 'total': 0, 'current': '', 'errors': []}
            self.catalogue_thread = threading.Thread(target=self.check_catalogue, daemon=True)
            self.catalogue_thread.start()
            return dict(self.catalogue_check)

    def check_catalogue(self):
        try:
            old = self.catalogue_snapshot()['last_checked']
            watched = {entry['repo']: entry.get('baseline', '') for entry in self.store.all('catalogue_watch')}
            saved = {}
            for model in self.store.all('models'):
                if model.get('source') == 'hub' and model.get('repo'):
                    saved.setdefault(model['repo'], set()).add(model['revision'])
                    watched.setdefault(model['repo'], model['revision'])
            self.catalogue_check['total'] = len(watched) + 1
            for repo, baseline in watched.items():
                if self.stop.is_set() or self.catalogue_cancel.is_set(): break
                self.catalogue_check['current'] = repo
                try:
                    latest = self.hub().model_info(repo).sha
                    if self.stop.is_set() or self.catalogue_cancel.is_set(): break
                    if latest and baseline and latest != baseline and latest not in saved.get(repo, set()):
                        key = hashlib.sha256((repo + '@' + latest).encode()).hexdigest()
                        if not any(notice['id'] == key for notice in self.store.all('catalogue_notices')):
                            self.store.put('catalogue_notices', {'id': key, 'repo': repo, 'kind': 'update', 'title': 'Neuer Repository-Stand', 'revision': latest, 'time': time.time(), 'unread': True})
                    if repo not in saved:
                        self.store.put('catalogue_watch', {'id': repo, 'repo': repo, 'baseline': latest or baseline, 'added': time.time()})
                except Exception:
                    self.catalogue_check['errors'].append('Versionsstand für ' + repo + ' konnte nicht geprüft werden.')
                self.catalogue_check['checked'] += 1
            if self.stop.is_set() or self.catalogue_cancel.is_set():
                self.catalogue_check['status'] = 'canceled'
                return
            self.catalogue_check['current'] = 'Neue Veröffentlichungen'
            recent = []
            for format in ('mlx', 'gguf'):
                next_url = self.catalogue_url(format=format, sort='createdAt', limit=40)
                visited = set()
                while next_url:
                    if self.stop.is_set() or self.catalogue_cancel.is_set(): break
                    if next_url in visited: raise ValueError('Die Quelle wiederholt dieselbe Katalogseite.')
                    visited.add(next_url)
                    rows, next_url = self.catalogue_request(next_url)
                    recent.extend(catalogue_row(row, format) for row in rows)
                    if not old or not rows: break
                    try: oldest = datetime.datetime.fromisoformat((rows[-1].get('createdAt') or '').replace('Z', '+00:00')).timestamp()
                    except (ValueError, TypeError): break
                    if oldest <= old: break
            if self.stop.is_set() or self.catalogue_cancel.is_set():
                self.catalogue_check['status'] = 'canceled'
                return
            for model in recent:
                try: created = datetime.datetime.fromisoformat(model['created'].replace('Z', '+00:00')).timestamp()
                except (ValueError, TypeError): continue
                if old and created > old:
                    key = 'new-' + hashlib.sha256(model['repo'].encode()).hexdigest()
                    if not any(notice['id'] == key for notice in self.store.all('catalogue_notices')):
                        self.store.put('catalogue_notices', {'id': key, 'repo': model['repo'], 'kind': 'new', 'title': 'Neu veröffentlichtes Mac-Repository', 'revision': model['revision'], 'time': time.time(), 'unread': True})
            self.store.put('catalogue_recent', {'id': 'main', 'models': sorted({model['repo']: model for model in recent}.values(), key=lambda model: model['created'], reverse=True)})
            self.store.put('catalogue_meta', {'id': 'main', 'last_checked': time.time()})
            self.catalogue_check.update(status='completed', current='', checked=len(watched) + 1)
        except Exception:
            self.catalogue_check.update(status='failed', current='')
            self.catalogue_check['errors'].append('Die Online-Prüfung ist fehlgeschlagen. Verbindung und Zugang prüfen; später erneut versuchen.')
