"""Revisionsgebundene Repository-Pläne und frei ergänzbare HTTPS-Quellen."""
import hashlib
import json
import re
import urllib.parse
import urllib.request
from pathlib import PurePosixPath
from transfers import validate_url, safe_relative, open_request

TASKS = {'Text': 'text-generation', 'Embeddings': 'feature-extraction', 'Reranker': 'text-ranking',
         'Bild': 'text-to-image', 'Video': 'text-to-video', 'Sprache': 'automatic-speech-recognition',
         'Musik': 'text-to-audio', 'Audio': 'audio-to-audio', '3D': 'image-to-3d',
         'Multimodal': 'image-text-to-text', 'OCR': 'image-to-text', 'Zeitreihen': 'time-series-forecasting'}


def companion(name):
    base = PurePosixPath(name).name.lower()
    return (base.startswith(('readme', 'license', 'licence', 'notice', 'copying', 'citation'))
            or base.endswith(('.json', '.yaml', '.yml', '.txt', '.model', '.tiktoken')))


class Sources:
    def hub(self):
        from huggingface_hub import HfApi
        return HfApi(token=self.token or False)

    def search(self, query='', category='', limit=40):
        api = self.hub()
        rows = api.list_models(search=query.strip() or None, pipeline_tag=TASKS.get(category),
                               sort='downloads', limit=min(80, int(limit)), cardData=True)
        results = []
        for model in rows:
            card = model.card_data.to_dict() if model.card_data else {}
            results.append({'repo': model.id, 'downloads': model.downloads or 0, 'likes': model.likes or 0,
                            'task': model.pipeline_tag or '', 'license': card.get('license', 'unbekannt'),
                            'gated': bool(model.gated), 'updated': str(model.last_modified or '')})
        return results

    def plan_repository(self, repo, category='Text', revision='main'):
        from huggingface_hub import hf_hub_url
        repo = repo.strip()
        if '://' in repo:
            page = urllib.parse.urlsplit(repo)
            if page.scheme != 'https' or page.hostname not in ('huggingface.co', 'www.huggingface.co') or page.username or page.password:
                raise ValueError('Bitte eine Modellseite aus dem Modellkatalog verwenden. Für andere Quellen wähle die direkte Datei-Adresse.')
            parts = [urllib.parse.unquote(part) for part in page.path.split('/') if part]
            if len(parts) < 2 or parts[0] in ('datasets', 'spaces', 'api'):
                raise ValueError('Die Adresse muss auf eine Modellseite zeigen.')
            repo = '/'.join(parts[:2])
            if len(parts) >= 4 and parts[2] in ('tree', 'blob', 'resolve'):
                revision = parts[3]
        if not re.fullmatch(r'[\w.-]+/[\w.-]+', repo):
            raise ValueError('Bitte die Repository-Kennung als Eigentümer/Modell eingeben.')
        info = self.hub().model_info(repo, revision=revision, files_metadata=True)
        commit = info.sha
        if not commit or not re.fullmatch('[a-f0-9]{40}', commit):
            raise ValueError('Die Modellversion konnte nicht eindeutig bestimmt werden.')
        card = json.loads(json.dumps(info.card_data.to_dict(), default=str)) if info.card_data else {}
        files = []
        for f in info.siblings or []:
            if f.rfilename.startswith('.'):
                continue
            safe_relative(f.rfilename)
            sha = getattr(f.lfs, 'sha256', None) if f.lfs else None
            files.append({'path': f.rfilename, 'size': f.size, 'sha256': sha,
                          'url': hf_hub_url(repo, f.rfilename, revision=commit), 'companion': companion(f.rfilename)})
        if not files:
            raise ValueError('Das Repository enthält keine herunterladbaren Dateien.')
        license_link = card.get('license_link')
        if license_link and isinstance(license_link, str) and license_link.startswith('https://'):
            files.append({'path': 'LICENSE.external.source', 'size': None, 'sha256': None,
                          'url': validate_url(license_link), 'companion': True})
        identity = 'hub:' + repo + '@' + commit
        existing = [l for l in self.store.all('locations') if l['identity'] == identity]
        # Bei lokalen Importen werden bekannte Gewichte zusätzlich anhand ihrer Inhaltsprüfsumme erkannt.
        known = {sha: l for l in self.store.all('locations') for sha in l['files'].values()}
        matching = [{'path': f['path'], 'location': known[f['sha256']]['path']} for f in files if f.get('sha256') in known]
        return {'name': repo.split('/')[-1], 'repo': repo, 'revision': commit, 'source': 'hub',
                'identity': identity, 'category': category, 'license': str(card.get('license', 'unbekannt')),
                'license_link': card.get('license_link', ''), 'files': files, 'existing': existing,
                'matching_files': matching, 'gated': bool(info.gated), 'card': card}

    def plan_url(self, url, name, category='Sonstige', filename='', sha256='', license_url=''):
        validate_url(url, self.allow_local)
        filename = filename.strip() or urllib.parse.unquote(PurePosixPath(urllib.parse.urlsplit(url).path).name)
        safe_relative(filename)
        if sha256 and not re.fullmatch('[a-fA-F0-9]{64}', sha256):
            raise ValueError('Die SHA-256-Prüfsumme muss aus 64 Hexadezimalzeichen bestehen.')
        size = None
        etag = ''
        try:
            with open_request(urllib.request.Request(url, method='HEAD', headers={'Accept-Encoding': 'identity'}), timeout=15, allow_local=self.allow_local) as r:
                if r.headers.get('Content-Length'):
                    size = int(r.headers['Content-Length'])
                etag = r.headers.get('ETag') or r.headers.get('Last-Modified') or ''
        except Exception:
            pass
        identity = 'url:' + hashlib.sha256((url + '|' + sha256.lower() + '|' + etag).encode()).hexdigest()
        files = [{'path': filename, 'url': url, 'size': size, 'sha256': sha256.lower() or None}]
        if license_url:
            validate_url(license_url, self.allow_local)
            files.append({'path': 'LICENSE.source.txt', 'url': license_url, 'size': None, 'sha256': None, 'companion': True})
        return {'name': name.strip() or filename, 'repo': '', 'revision': identity[4:20], 'source': 'url',
                'identity': identity, 'category': category, 'license': 'ungeprüft', 'license_link': license_url,
                'files': files, 'existing': [], 'matching_files': []}

    def check_updates(self, id):
        model = self.store.get('models', id)
        if model['source'] != 'hub':
            raise ValueError('Automatische Versionsprüfung ist für diese Quelle nicht verfügbar.')
        latest = self.hub().model_info(model['repo']).sha
        return {'available': latest != model['revision'], 'current': model['revision'], 'latest': latest}
