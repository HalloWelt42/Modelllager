"""Nichtinvasive Modellvorschau mit ausdrücklicher Auswahl und Abbruch."""
import concurrent.futures
import hashlib
import json
import os
import struct
import threading
import time
from pathlib import Path

from store import uid
from transfers import Paused

EXCLUDED = {'node_modules', 'venv', 'env', '__pycache__', 'Library', 'Applications',
            'target', 'build', 'dist', 'Caches', 'site-packages', 'Frameworks'}
SUFFIXES = {'.safetensors', '.gguf', '.bin', '.pt', '.pth', '.onnx', '.ckpt', '.h5', '.tflite', '.npz', '.npy'}
DOCUMENTS = {'.json', '.yaml', '.yml', '.txt', '.model', '.tiktoken', '.md', '.py'}


def model_config(folder, resolve=None):
    path = resolve(folder / 'config.json') if resolve else folder / 'config.json'
    if path is None or not path.is_file() or path.is_symlink() or path.stat().st_size > 1024 * 1024:
        return False
    try:
        config = json.loads(path.read_text(encoding='utf-8'))
        return (isinstance(config, dict) and isinstance(config.get('model_type'), str)
                and any(k in config for k in ('hidden_size', 'vocab_size', 'd_model', 'n_embd', 'architectures')))
    except (ValueError, OSError, UnicodeError):
        return False


def archivable_name(name):
    from transfers import safe_relative
    try:
        safe_relative(name)
        return True
    except ValueError:
        return False


def weight_reason(path, configured=False, suffix=None, sniff=False):
    """Nur Signaturen und Struktur lesen, niemals Modellcode oder Pickle ausführen."""
    suffix = path.suffix.lower() if suffix is None else suffix.lower()
    if (suffix not in SUFFIXES and not sniff) or path.is_symlink():
        return ''
    try:
        with path.open('rb') as stream:
            prefix = stream.read(24)
            if prefix[:4] == b'GGUF':
                if len(prefix) == 24 and prefix[:4] == b'GGUF' and struct.unpack('<I', prefix[4:8])[0] in (2, 3) and struct.unpack('<Q', prefix[8:16])[0] > 0:
                    return 'Gültige GGUF-Kopfstruktur'
            elif (suffix == '.safetensors' or sniff) and len(prefix) >= 8 and (suffix == '.safetensors' or prefix[8:9] == b'{'):
                size = struct.unpack('<Q', prefix[:8])[0]
                if 2 <= size <= min(16 * 1024 * 1024, path.stat().st_size - 8):
                    stream.seek(8)
                    header = json.loads(stream.read(size))
                    tensors = [value for key, value in header.items() if key != '__metadata__'] if isinstance(header, dict) else []
                    data_size = path.stat().st_size - 8 - size
                    if tensors and all(isinstance(t, dict) and isinstance(t.get('dtype'), str) and isinstance(t.get('shape'), list)
                                       and len(t.get('data_offsets', [])) == 2
                                       and all(isinstance(x, int) for x in t['data_offsets'])
                                       and 0 <= t['data_offsets'][0] <= t['data_offsets'][1] <= data_size for t in tensors):
                        return 'Gültiger Tensorheader mit passenden Datenbereichen'
            elif configured and suffix in ('.bin', '.pt', '.pth', '.ckpt', '.npz') and (prefix.startswith(b'PK\x03\x04') or prefix.startswith(b'\x80')):
                return 'Gewichtsformat mit erkannter Modellkonfiguration'
            elif configured and suffix == '.npy' and prefix.startswith(b'\x93NUMPY'):
                return 'Array-Gewichte mit erkannter Modellkonfiguration'
            elif configured and suffix == '.tflite' and prefix[4:8] == b'TFL3':
                return 'Leichtgewichtsformat mit erkannter Modellkonfiguration'
            elif configured and suffix == '.h5' and prefix.startswith(b'\x89HDF\r\n\x1a\n'):
                return 'Gewichtscontainer mit erkannter Modellkonfiguration'
            elif configured and suffix == '.onnx' and prefix.startswith(b'\x08'):
                return 'Austauschformat mit erkannter Modellkonfiguration'
    except (OSError, ValueError, UnicodeError, struct.error, TypeError):
        pass
    return ''


def discover(path, check, update, inventory=False, warning=lambda message: None):
    root = Path(path).expanduser()
    if not root.is_absolute() or not root.is_dir() or root.is_symlink():
        raise ValueError('Bitte einen vorhandenen Modellordner auswählen.')
    root = root.resolve()
    home = Path.home().resolve()
    if inventory and (root == Path(root.anchor) or root in (Path('/Users'), Path('/System'), Path('/Volumes'))):
        raise ValueError('Bitte Benutzerordner oder einzelne Datenlaufwerke auswählen, keinen gesamten Systemwurzelordner.')
    if not inventory and (root == home or home.is_relative_to(root) or root == home / 'Library'):
        raise ValueError('Der gesamte Benutzer- oder Systemordner ist zu weit gefasst. Bitte gezielt einen Modellordner auswählen.')
    resolved_files = {}
    def resolve(file):
        try:
            target = file.resolve(strict=True)
            if not target.is_relative_to(root) or not target.is_file():
                return None
            if file.is_symlink() and not inventory:
                return None
            return target
        except (OSError, RuntimeError):
            return None
    cache_candidates = {}
    cache_weights = set()
    files = []
    weights = []
    directories = 0
    seen = 0
    skipped = 0
    configs = {}
    def configured(folder):
        if folder not in configs:
            configs[folder] = model_config(folder, resolve if inventory else None)
        return configs[folder]
    def walk_error(error):
        warning('Nicht lesbar: ' + str(error.filename or root))
    for current, dirs, names in os.walk(root, followlinks=False, onerror=walk_error):
        check()
        folder = Path(current)
        directories += 1
        exclusions = {'node_modules', '.git', '.venv', 'venv', '__pycache__', '.Trash', '.Trashes', '.modelllager'} if inventory else EXCLUDED
        accepted = [d for d in dirs if (inventory or not d.startswith('.')) and d not in exclusions and not d.endswith('.app') and not (folder / d).is_symlink()]
        if inventory:
            for name in set(dirs) - set(accepted):
                warning('Ausgelassener Programm-, Papierkorb- oder Verknüpfungsordner: ' + str(folder / name))
        skipped += len(dirs) - len(accepted)
        dirs[:] = sorted(accepted)
        for name in names:
            check()
            seen += 1
            if seen % 64 == 0:
                update(directories=directories, files_seen=seen, skipped=skipped, current=str(folder / name), candidates_found=len(weights))
            if not inventory and seen > 250000:
                raise ValueError('Zu viele Dateien für eine gezielte Modellvorschau. Bitte einen kleineren Modellordner auswählen.')
            file = folder / name
            if name.endswith(('.part', '.part.json')):
                continue
            resolved = resolve(file)
            if resolved is None:
                if inventory: warning('Datei oder Verknüpfung nicht lesbar oder außerhalb des gewählten Bereichs: ' + str(file))
                continue
            suffix = file.suffix.lower()
            if inventory and 'manifests' in file.parts:
                try:
                    index = file.parts.index('manifests')
                    cache_base = Path(*file.parts[:index])
                    if (cache_base / 'blobs').is_dir() and resolved.stat().st_size <= 1024 * 1024:
                        manifest = json.loads(resolved.read_text(encoding='utf-8'))
                        layers = manifest.get('layers', []) if isinstance(manifest, dict) else []
                        config = manifest.get('config') if isinstance(manifest, dict) else None
                        references = [*layers, *([config] if config else [])]
                        linked = [file]
                        model_weights = []
                        import re
                        for layer in references:
                            digest_name = layer.get('digest', '') if isinstance(layer, dict) else ''
                            if not re.fullmatch('sha256:[a-f0-9]{64}', digest_name): continue
                            blob = cache_base / 'blobs' / digest_name.replace(':', '-')
                            target = resolve(blob)
                            if target is None: raise ValueError('Referenzierte Cachedatei fehlt')
                            linked.append(blob)
                            if weight_reason(target, sniff=True): model_weights.append(blob)
                        if model_weights:
                            relative = [item.relative_to(cache_base).as_posix() for item in linked]
                            title = '/'.join(file.parts[index+1:])
                            if '/library/' in title: title = title.split('/library/',1)[1]
                            key = str(file)
                            cache_candidates[key] = {'id':hashlib.sha256(key.encode()).hexdigest()[:24], 'path':str(cache_base), 'name':title,
                                                     'files':relative, 'weight_files':[item.relative_to(cache_base).as_posix() for item in model_weights],
                                                     'reason':'Cachemanifest mit referenzierten, strukturell geprüften Gewichten',
                                                     'size':sum(resolve(item).stat().st_size for item in linked),'source_root':str(root),
                                                     'resolved_files':{item.relative_to(cache_base).as_posix():str(resolve(item)) for item in linked}}
                            cache_weights.update(resolve(item) for item in model_weights)
                except (OSError, ValueError, UnicodeError, TypeError, AttributeError):
                    warning('Cachemanifest nicht vollständig lesbar: ' + str(file))
            try:
                sniff = inventory and ((name.startswith('sha256-') and folder.name == 'blobs') or resolved.stat().st_size >= 1024 * 1024)
            except OSError:
                warning('Datei während der Vorschau nicht mehr lesbar: ' + str(file))
                continue
            if suffix in SUFFIXES or suffix in DOCUMENTS or name.lower().startswith(('license', 'licence', 'notice', 'copying')) or sniff:
                files.append(file)
                resolved_files[file] = resolved
            if suffix not in SUFFIXES and not sniff:
                continue
            bundle = None
            for parent in (folder, *folder.parents):
                if not parent.is_relative_to(root):
                    break
                if configured(parent):
                    bundle = parent
                    break
            reason = weight_reason(resolved, bundle is not None, suffix=suffix, sniff=sniff)
            if reason:
                weights.append((file, bundle, reason))
            else:
                skipped += 1
        update(directories=directories, files_seen=seen, skipped=skipped, current=str(folder), candidates_found=len(weights))
    groups = dict(cache_candidates)
    valid_weights = {w[0] for w in weights}
    package_roots = {w[1] for w in weights if w[1] is not None}
    represented = set(cache_weights)
    weights.sort(key=lambda item: ('snapshots' not in item[0].parts, item[1] is None))
    for file, bundle, reason in weights:
        check()
        base = bundle or file.parent
        key = str(bundle or file)
        if inventory and bundle is None and resolved_files[file] in represented:
            continue
        if key in groups:
            continue
        selected = []
        for index, candidate in enumerate(files):
            if index % 64 == 0: check()
            if bundle:
                if candidate.is_relative_to(base) and not any(other != base and other.is_relative_to(base) and candidate.is_relative_to(other) for other in package_roots):
                    if candidate in valid_weights or candidate.suffix.lower() in DOCUMENTS or candidate.name.lower().startswith(('license', 'licence', 'notice', 'copying')):
                        selected.append(candidate)
            elif candidate == file or (candidate.parent == base and (candidate.name in (file.name + '.json', file.stem + '.json', file.name + '.license') or candidate.name.lower().startswith(('license', 'licence', 'notice', 'copying')))):
                selected.append(candidate)
        unsafe = [p for p in selected if not archivable_name(p.relative_to(base).as_posix())]
        if unsafe:
            warning('Dateinamen mit Zeichen, die im Archiv nicht zulässig sind, ausgelassen: ' + ', '.join(str(p) for p in unsafe[:5]))
            selected = [p for p in selected if p not in unsafe]
            if not any(p in valid_weights for p in selected):
                continue
        represented.update(resolved_files[item] for item in selected if item in valid_weights)
        rel = sorted(p.relative_to(base).as_posix() for p in selected)
        try: group_size = sum(resolved_files[p].stat().st_size for p in selected)
        except OSError:
            warning('Modellpaket während der Vorschau verändert: ' + str(base))
            continue
        missing = set()
        if bundle:
            known_weights = {item.relative_to(base).as_posix() for item in selected if item in valid_weights}
            for index_file in selected:
                if not index_file.name.endswith(('.safetensors.index.json','.bin.index.json','.npz.index.json')): continue
                try:
                    target = resolved_files[index_file]
                    if target.stat().st_size > 8 * 1024 * 1024: raise ValueError('Index zu groß')
                    index_data = json.loads(target.read_text(encoding='utf-8'))
                    mapping = index_data.get('weight_map',{})
                    if not isinstance(mapping,dict): raise ValueError('Ungültiger Gewichtsindex')
                    for name in mapping.values():
                        from transfers import safe_relative
                        if not isinstance(name,str): raise ValueError('Ungültiger Gewichtsindex')
                        safe_relative(name)
                        if name not in known_weights: missing.add(name)
                except (OSError, ValueError, TypeError, UnicodeError, AttributeError):
                    missing.add('Gewichtsindex konnte nicht vollständig geprüft werden')
        if missing: reason += '; Teilbestand: referenzierte Gewichtsdateien fehlen oder sind nicht prüfbar'
        groups[key] = {'id': hashlib.sha256(key.encode()).hexdigest()[:24], 'path': str(base), 'name': base.name if bundle else file.name,
                       'files': rel, 'reason': reason, 'size': group_size, 'incomplete':bool(missing), 'missing_files':sorted(missing)[:100],
                       'weight_files': [p.relative_to(base).as_posix() for p in selected if p in valid_weights], 'source_root': str(root), 'resolved_files': {p.relative_to(base).as_posix(): str(resolved_files[p]) for p in selected} if inventory else {}}
    return list(groups.values())


class Scans:
    def init_scans(self):
        self.scan_lock = threading.RLock()
        self.scan_cancel = threading.Event()
        self.scan_executor = concurrent.futures.ThreadPoolExecutor(max_workers=1)
        self.scan_state = {'status': 'idle', 'candidates': []}
        self.scan_last_update = 0

    def scan_update(self, force=False, **fields):
        with self.scan_lock:
            self.scan_state.update(fields)
            now = time.monotonic()
            if force or now - self.scan_last_update > .15:
                self.scan_last_update = now
                self.scan_state['elapsed'] = time.time() - self.scan_state.get('started', time.time())

    def scan_snapshot(self):
        with self.scan_lock:
            return dict(self.scan_state)

    def scan_check(self):
        if self.scan_cancel.is_set() or self.stop.is_set():
            raise Paused()

    def start_scan(self, path='', category='Sonstige', paths=None, inventory=False):
        if category not in self.snapshot()['categories']:
            raise ValueError('Unbekannte Modellkategorie.')
        chosen = list(dict.fromkeys(str(Path(item).expanduser().absolute()) for item in (paths or [path])))
        chosen = [item for item in chosen if not any(item != other and Path(item).is_relative_to(Path(other)) for other in chosen)]
        if not chosen or len(chosen) > 32 or (not path and not paths):
            raise ValueError('Bitte einen bis 32 Suchbereiche auswählen.')
        with self.scan_lock:
            if self.scan_state['status'] in ('discovering', 'hashing', 'canceling'):
                raise ValueError('Es läuft bereits ein Scan. Diesen zuerst abbrechen oder abschließen.')
            self.scan_cancel.clear()
            self.scan_state = {'id': uid(), 'status': 'discovering', 'path': ', '.join(chosen), 'paths': chosen, 'inventory': bool(inventory), 'category': category, 'warnings': [], 'warning_count': 0, 'roots_done': 0, 'roots_total': len(chosen),
                               'directories': 0, 'files_seen': 0, 'candidates_found': 0, 'skipped': 0,
                               'bytes_done': 0, 'bytes_total': 0, 'current': path, 'candidates': [],
                               'started': time.time(), 'elapsed': 0, 'error': '', 'imported': 0}
            self.scan_executor.submit(self.scan_discover, chosen, bool(inventory))
            return dict(self.scan_state)

    def scan_discover(self, paths, inventory=False):
        try:
            candidates = {}
            failures = 0
            totals = dict(directories=0, files_seen=0, skipped=0, candidates_found=0)
            def warning(message):
                with self.scan_lock:
                    values = self.scan_state['warnings']
                    if len(values) < 100: values.append(message)
                    self.scan_state['warning_count'] += 1
            for index, path in enumerate(paths):
                self.scan_check()
                latest = {}
                def update(**fields):
                    latest.update(fields)
                    self.scan_update(**{key: value + totals[key] if key in totals else value for key, value in fields.items()})
                try:
                    found = discover(path, self.scan_check, update, True, warning) if inventory else discover(path, self.scan_check, update)
                    for candidate in found:
                        candidates[candidate['id']] = candidate
                except (OSError, ValueError) as error:
                    if not inventory: raise
                    failures += 1
                    warning(str(path) + ': ' + str(error))
                totals.update({key: totals[key] + latest.get(key, 0) for key in totals})
                self.scan_update(force=True, roots_done=index + 1)
            self.scan_check()
            if failures == len(paths): raise ValueError('Keiner der gewählten Suchbereiche konnte gelesen werden. Details stehen unter den Suchlücken.')
            self.scan_update(force=True, status='preview', candidates=list(candidates.values()), candidates_found=len(candidates), current='')
        except Paused:
            self.scan_update(force=True, status='canceled', current='')
        except Exception as e:
            self.scan_update(force=True, status='failed', error=str(e), current='')

    def scan_roots(self):
        home = Path.home()
        roots = [{'path': str(home), 'name': 'Benutzerordner einschließlich versteckter Ordner', 'kind': 'home'}]
        if os.name == 'nt':
            choices = [Path(chr(letter) + ':\\') for letter in range(65, 91)]
        else:
            choices = []
            for parent in (Path('/Volumes'), Path('/media') / home.name, Path('/run/media') / home.name, Path('/mnt')):
                try: choices.extend(parent.iterdir())
                except OSError: pass
        for path in choices:
            try:
                if path.is_dir() and not path.is_symlink() and path.stat().st_dev != home.stat().st_dev:
                    roots.append({'path': str(path), 'name': path.name, 'kind': 'volume'})
            except OSError: pass
        return roots

    def cancel_scan(self, id):
        with self.scan_lock:
            if self.scan_state.get('id') != id:
                raise ValueError('Dieser Scan ist nicht mehr aktiv.')
            self.scan_cancel.set()
            self.scan_update(force=True, status='canceling' if self.scan_state['status'] in ('discovering', 'hashing') else 'canceled')
        return {'requested': True}

    def import_scan(self, id, candidates):
        with self.scan_lock:
            if self.scan_state.get('id') != id or self.scan_state['status'] != 'preview':
                raise ValueError('Bitte zuerst eine aktuelle Modellvorschau erstellen.')
            selected = [c for c in self.scan_state['candidates'] if c['id'] in candidates]
            if not selected:
                raise ValueError('Bitte mindestens ein geprüftes Modellpaket auswählen.')
            self.scan_state.update(status='hashing', started=time.time(), bytes_total=sum(c['size'] for c in selected), bytes_done=0)
            self.scan_executor.submit(self.scan_import, selected, self.scan_state['category'])
        return {'started': True}

    def scan_import(self, selected, category):
        try:
            result = self.import_candidates(selected, category, self.scan_check, self.scan_hash_progress)
            self.scan_check()
            self.scan_update(force=True, status='completed', imported=result['imported'], current='')
        except Paused:
            self.scan_update(force=True, status='canceled', current='')
        except Exception as e:
            self.scan_update(force=True, status='failed', error=str(e), current='')

    def scan_hash_progress(self, amount, path):
        with self.scan_lock:
            self.scan_update(bytes_done=self.scan_state['bytes_done'] + amount, current=path)
