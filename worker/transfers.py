"""Geprüfte Übertragungen mit wiederaufnehmbaren Teilstücken am Ziel."""
import hashlib
import http.client
import json
import os
import re
import shutil
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path, PurePosixPath


class Paused(Exception):
    pass


class Unavailable(Exception):
    pass


#: Freier Speicher, der auf dem Ziellaufwerk immer übrig bleiben muss
RESERVE = 16 * 1024 * 1024


def safe_relative(name):
    parts = PurePosixPath(name).parts
    if (not name or '\\' in name or ':' in name or name.startswith('/')
            or any(p in ('..', '.') for p in name.split('/')) or not parts
            or any(ord(c) < 32 for c in name)):
        raise ValueError('Unzulässiger relativer Dateipfad.')
    if parts[0] == '.modelllager':
        raise ValueError('Dieser Ordnername ist für Archivmetadaten reserviert.')
    return Path(*parts)


def safe_target(base, name):
    base = Path(base).resolve()
    target = base / safe_relative(name)
    if not target.resolve().is_relative_to(base) or target.is_symlink():
        raise ValueError('Der Zielpfad verlässt den gewählten Ordner.')
    return target


def digest(path, check=lambda: None, progress=lambda amount: None):
    h = hashlib.sha256()
    with open(path, 'rb') as stream:
        while block := stream.read(4 * 1024 * 1024):
            check()
            h.update(block)
            progress(len(block))
    return h.hexdigest()


def root_available(root):
    p = Path(root['path'])
    if not p.is_dir() or p.is_symlink() or p.stat().st_dev != root['device']:
        raise Unavailable('Ziellaufwerk fehlt oder wurde durch ein anderes Laufwerk ersetzt.')
    if not os.access(p, os.W_OK):
        raise Unavailable('Der Zielordner ist nicht beschreibbar.')


def validate_url(url, allow_local=False):
    p = urllib.parse.urlsplit(url)
    if (p.scheme != 'https' and not (allow_local and p.scheme == 'http' and p.hostname == '127.0.0.1')) or not p.hostname or p.username or p.password:
        raise ValueError('Bitte eine HTTPS-Adresse ohne eingebettete Zugangsdaten verwenden.')
    return url


def atomic_json(path, data):
    path = Path(path)
    temp = path.with_name(path.name + '.tmp')
    if path.is_symlink() or temp.is_symlink():
        raise ValueError('Metadaten dürfen keine symbolischen Verknüpfungen sein.')
    with open(temp, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.flush()
        os.fsync(f.fileno())
    os.replace(temp, path)


class SafeRedirect(urllib.request.HTTPRedirectHandler):
    def __init__(self, allow_local=False):
        self.allow_local = allow_local

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        validate_url(newurl, self.allow_local)
        redirected = super().redirect_request(req, fp, code, msg, headers, newurl)
        if redirected and urllib.parse.urlsplit(req.full_url).netloc != urllib.parse.urlsplit(newurl).netloc:
            redirected.remove_header('Authorization')
            redirected.remove_header('Cookie')
        return redirected


def open_request(request, timeout=20, allow_local=False):
    try:
        import certifi
        context = ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        context = ssl.create_default_context()
    return urllib.request.build_opener(SafeRedirect(allow_local), urllib.request.HTTPSHandler(context=context)).open(request, timeout=timeout)


class Transfer:
    def __init__(self, check, progress, token='', allow_local=False):
        self.check = check
        self.progress = progress
        self.token = token
        self.allow_local = allow_local

    def receive(self, item, destination):
        self.check()
        dest = Path(destination)
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists():
            expected = item.get('sha256')
            if expected and digest(dest, self.check) == expected:
                self.progress(dest.stat().st_size, reused=True)
                return expected
            raise FileExistsError('Am Ziel liegt bereits eine andere oder ungeprüfte Datei. Sie wird nicht überschrieben.')
        if item.get('local'):
            return self.copy(item, dest)
        validate_url(item['url'], self.allow_local)
        part = dest.with_name(dest.name + '.part')
        metadata = dest.with_name(dest.name + '.part.json')
        for path in (part, metadata):
            if path.is_symlink():
                raise ValueError('Teilstücke dürfen keine symbolischen Verknüpfungen sein.')
        old = json.loads(metadata.read_text()) if metadata.exists() else {}
        offset = part.stat().st_size if part.exists() else 0
        if offset and (old.get('url') != item['url'] or not old.get('validator')):
            offset = 0
        headers = {'User-Agent': 'Modelllager/0.1.0', 'Accept-Encoding': 'identity'}
        if self.token and urllib.parse.urlsplit(item['url']).hostname == 'huggingface.co':
            headers['Authorization'] = 'Bearer ' + self.token
        if offset:
            headers.update({'Range': f'bytes={offset}-', 'If-Range': old['validator']})
        try:
            response = open_request(urllib.request.Request(item['url'], headers=headers), allow_local=self.allow_local)
        except urllib.error.HTTPError as e:
            if e.code == 416 and offset:
                # 416 auf "ab Ende" heißt meist: das Teilstück ist bereits vollständig (etwa nach Anhalten in der
                # Abschlussprüfung). Dann normal abschließen statt ein womöglich großes, fertiges Teilstück zu verwerfen.
                total = re.fullmatch(r'bytes \*/(\d+)', (e.headers.get('Content-Range', '') if e.headers else '').strip())
                if item.get('size') == offset or (total and int(total[1]) == offset):
                    self.progress(offset, reused=True)
                    return self.finish(item, part, dest, metadata, offset)
                part.unlink(missing_ok=True)
                metadata.unlink(missing_ok=True)
            raise
        with response:
            if response.status == 206:
                match = re.fullmatch(r'bytes (\d+)-(\d+)/(\d+|\*)', response.headers.get('Content-Range', ''))
                if not match or int(match[1]) != offset:
                    raise ValueError('Der Server meldet einen ungültigen Fortsetzungspunkt.')
            elif response.status == 200:
                offset = 0
            else:
                raise ValueError('Unerwartete Serverantwort.')
            validator = response.headers.get('ETag', '')
            if validator.startswith('W/'):
                validator = ''
            validator = validator or response.headers.get('Last-Modified', '')
            if offset and validator and validator != old.get('validator'):
                part.unlink(missing_ok=True)
                metadata.unlink(missing_ok=True)
                raise ValueError('Die Serverdatei wurde während der Übertragung geändert. Bitte erneut starten.')
            atomic_json(metadata, {'url': item['url'], 'validator': validator})
            length = response.headers.get('Content-Length')
            expected = offset + int(length) if length is not None else item.get('size')
            if offset:
                self.progress(offset, reused=True)
            with open(part, 'ab' if offset else 'wb') as stream:
                written = 0
                while block := response.read(256 * 1024):
                    self.check()
                    written += len(block)
                    if written >= 64 * 1024 * 1024:
                        written = 0
                        if shutil.disk_usage(part.parent).free < RESERVE + len(block):
                            raise Unavailable('Auf dem Ziellaufwerk ist nicht genügend freier Speicher vorhanden. Das Teilstück bleibt erhalten.')
                    stream.write(block)
                    self.progress(len(block))
                stream.flush()
                os.fsync(stream.fileno())
        received = part.stat().st_size
        if expected is not None and received < expected:
            # Verbindung vorzeitig beendet: Teilstück behalten und als vorübergehende Störung melden,
            # damit die automatische Wiederaufnahme mit einem Bytebereich fortsetzt.
            raise http.client.IncompleteRead(b'', expected - received)
        return self.finish(item, part, dest, metadata, expected)

    def finish(self, item, part, dest, metadata, expected):
        self.check()
        size = part.stat().st_size
        if (expected is not None and size != expected) or (item.get('size') is not None and size != item['size']):
            raise ValueError('Die empfangene Dateigröße stimmt nicht mit der erwarteten Größe überein.')
        sha = digest(part, self.check)
        if item.get('sha256') and sha != item['sha256']:
            part.unlink(missing_ok=True)
            metadata.unlink(missing_ok=True)
            raise ValueError('Prüfsumme stimmt nicht. Das fehlerhafte Teilstück wurde verworfen.')
        if dest.exists():
            raise FileExistsError('Die Zieldatei wurde zwischenzeitlich angelegt.')
        os.replace(part, dest)
        metadata.unlink(missing_ok=True)
        return sha

    def copy(self, item, dest):
        source = Path(item['local'])
        if source.is_symlink() or not source.is_file():
            raise ValueError('Die Quelldatei fehlt oder ist eine symbolische Verknüpfung.')
        before = source.stat()
        part = dest.with_name(dest.name + '.part')
        meta = dest.with_name(dest.name + '.part.json')
        if part.is_symlink() or meta.is_symlink():
            raise ValueError('Unzulässige Verknüpfung am Ziel.')
        # Lokale Kopien beginnen nach Abbruch erneut; ungeprüfte Teilstücke werden nie als vollständig behandelt.
        with source.open('rb') as inp, part.open('wb') as out:
            while block := inp.read(256 * 1024):
                self.check()
                out.write(block)
                self.progress(len(block))
            out.flush()
            os.fsync(out.fileno())
        after = source.stat()
        if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
            raise ValueError('Die Quelldatei wurde während des Kopierens verändert.')
        return self.finish(item, part, dest, meta, before.st_size)
