"""Regressionen für Abbruch, Wiederaufnahme und unveränderte Originale."""
import hashlib
import http.client
import urllib.error
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'worker'))
from retries import transient_error
from transfers import Transfer, Paused, safe_target, safe_relative, digest, root_available, Unavailable, SafeRedirect, atomic_json


class Response(io.BytesIO):
    def __init__(self, content, status=200, **headers):
        super().__init__(content)
        self.status = status
        self.headers = headers


class TransferTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.dest = self.root / 'model.gguf'
        self.content = b'gepruefter Modellinhalt' * 100
        self.sha = hashlib.sha256(self.content).hexdigest()
        self.item = {'path': 'model.gguf', 'url': 'https://example.org/model.gguf', 'size': len(self.content), 'sha256': self.sha}
        self.progress = []
        self.transfer = Transfer(lambda: None, lambda n, reused=False: self.progress.append((n, reused)))

    def tearDown(self):
        self.temp.cleanup()

    def response(self, content=None, status=200, **headers):
        content = self.content if content is None else content
        return Response(content, status, **{'Content-Length': str(len(content)), 'ETag': '"fassung-1"', **headers})

    def partial(self, count, validator='"fassung-1"'):
        self.dest.with_name('model.gguf.part').write_bytes(self.content[:count])
        self.dest.with_name('model.gguf.part.json').write_text(json.dumps({'url': self.item['url'], 'validator': validator}))

    def test_download_publishes_only_verified_file(self):
        with patch('transfers.open_request', return_value=self.response()):
            self.assertEqual(self.transfer.receive(self.item, self.dest), self.sha)
        self.assertEqual(self.dest.read_bytes(), self.content)
        self.assertFalse(self.dest.with_name('model.gguf.part').exists())

    def test_resume_requests_exact_remaining_range(self):
        self.partial(123)
        with patch('transfers.open_request', return_value=self.response(self.content[123:], 206, **{'Content-Range': f'bytes 123-{len(self.content)-1}/{len(self.content)}'})) as send:
            self.transfer.receive(self.item, self.dest)
        req = send.call_args.args[0]
        self.assertEqual(req.get_header('Range'), 'bytes=123-')
        self.assertEqual(req.get_header('If-range'), '"fassung-1"')
        self.assertEqual(self.dest.read_bytes(), self.content)

    def test_server_ignoring_range_restarts_without_concatenation(self):
        self.partial(123)
        with patch('transfers.open_request', return_value=self.response()):
            self.transfer.receive(self.item, self.dest)
        self.assertEqual(self.dest.read_bytes(), self.content)

    def test_wrong_content_range_cannot_corrupt_partial(self):
        self.partial(123)
        with patch('transfers.open_request', return_value=self.response(self.content[123:], 206, **{'Content-Range': 'bytes 0-10/11'})):
            with self.assertRaises(ValueError):
                self.transfer.receive(self.item, self.dest)
        self.assertFalse(self.dest.exists())
        self.assertEqual(self.dest.with_name('model.gguf.part').stat().st_size, 123)

    def test_changed_validator_discards_old_partial(self):
        self.partial(123)
        with patch('transfers.open_request', return_value=self.response(self.content[123:], 206, **{'ETag': '"fassung-2"', 'Content-Range': f'bytes 123-{len(self.content)-1}/{len(self.content)}'})):
            with self.assertRaises(ValueError):
                self.transfer.receive(self.item, self.dest)
        self.assertFalse(self.dest.exists())
        self.assertFalse(self.dest.with_name('model.gguf.part').exists())

    def test_unknown_validator_forces_clean_download(self):
        self.partial(123, '')
        with patch('transfers.open_request', return_value=self.response()) as send:
            self.transfer.receive(self.item, self.dest)
        self.assertIsNone(send.call_args.args[0].get_header('Range'))

    def test_bad_checksum_is_never_published(self):
        self.item['sha256'] = '0' * 64
        with patch('transfers.open_request', return_value=self.response()):
            with self.assertRaises(ValueError):
                self.transfer.receive(self.item, self.dest)
        self.assertFalse(self.dest.exists())
        self.assertFalse(self.dest.with_name('model.gguf.part').exists())

    def test_truncated_response_is_never_published(self):
        with patch('transfers.open_request', return_value=self.response(self.content[:123], **{'Content-Length': str(len(self.content))})):
            with self.assertRaises(http.client.IncompleteRead) as raised:
                self.transfer.receive(self.item, self.dest)
        self.assertFalse(self.dest.exists())
        # Ein vorzeitig beendeter Empfang ist eine Netzstörung: automatisch fortsetzen, Teilstück behalten.
        self.assertTrue(transient_error(raised.exception))
        self.assertEqual(self.dest.with_name('model.gguf.part').stat().st_size, 123)

    def test_complete_partial_without_checksum_finishes_after_416(self):
        item = {**self.item, 'sha256': None}
        self.partial(len(self.content))
        error = urllib.error.HTTPError(item['url'], 416, 'Range Not Satisfiable', {'Content-Range': f'bytes */{len(self.content)}'}, None)
        with patch('transfers.open_request', side_effect=error):
            self.assertEqual(self.transfer.receive({**item, 'size': None}, self.dest), self.sha)
        self.assertEqual(self.dest.read_bytes(), self.content)

    def test_complete_partial_with_known_size_finishes_after_416(self):
        item = {**self.item, 'sha256': None}
        self.partial(len(self.content))
        error = urllib.error.HTTPError(item['url'], 416, 'Range Not Satisfiable', {}, None)
        with patch('transfers.open_request', side_effect=error):
            self.transfer.receive(item, self.dest)
        self.assertEqual(self.dest.read_bytes(), self.content)

    def test_unknown_size_keeps_free_space_reserve_while_writing(self):
        item = {**self.item, 'size': None, 'sha256': None}
        content = b'x' * (70 * 1024 * 1024)
        response = Response(content, 200, ETag='"fassung-1"')
        full = type('Belegung', (), {'free': 1024 * 1024})()
        with patch('transfers.open_request', return_value=response), patch('transfers.shutil.disk_usage', return_value=full):
            with self.assertRaises(Unavailable):
                self.transfer.receive(item, self.dest)
        self.assertFalse(self.dest.exists())
        self.assertTrue(self.dest.with_name('model.gguf.part').exists())

    def test_existing_different_file_is_never_overwritten(self):
        self.dest.write_bytes(b'vorhanden')
        with self.assertRaises(FileExistsError):
            self.transfer.receive(self.item, self.dest)
        self.assertEqual(self.dest.read_bytes(), b'vorhanden')

    def test_existing_verified_file_requires_no_network(self):
        self.dest.write_bytes(self.content)
        with patch('transfers.open_request') as send:
            self.transfer.receive(self.item, self.dest)
        send.assert_not_called()

    def test_pause_does_not_publish_unfinished_file(self):
        def pause():
            raise Paused()
        with self.assertRaises(Paused):
            Transfer(pause, self.progress.append).receive(self.item, self.dest)
        self.assertFalse(self.dest.exists())

    def test_copy_verifies_content_and_keeps_original(self):
        source = self.root / 'original.gguf'
        source.write_bytes(self.content)
        item = {**self.item, 'local': str(source)}
        self.transfer.receive(item, self.dest)
        self.assertEqual(source.read_bytes(), self.content)
        self.assertEqual(digest(self.dest), self.sha)

    def test_path_traversal_and_reserved_folder_rejected(self):
        for name in ('../secret', '/secret', 'a/../../b', 'a\\b', 'C:/secret', '.modelllager/manifest.json', 'a/./b'):
            with self.subTest(name=name), self.assertRaises(ValueError):
                safe_target(self.root, name)

    def test_symlink_cannot_escape_destination(self):
        outside = self.root / 'outside'
        outside.mkdir()
        inside = self.root / 'inside'
        inside.mkdir()
        (inside / 'link').symlink_to(outside)
        with self.assertRaises(ValueError):
            safe_target(inside, 'link/model.gguf')

    def test_missing_or_replaced_volume_waits(self):
        root = {'path': str(self.root), 'device': self.root.stat().st_dev + 1}
        with self.assertRaises(Unavailable):
            root_available(root)

    def test_partial_symlink_cannot_overwrite_external_file(self):
        original = self.root / 'original'
        original.write_text('Original')
        self.dest.with_name('model.gguf.part').symlink_to(original)
        with self.assertRaises(ValueError):
            self.transfer.receive(self.item, self.dest)
        self.assertEqual(original.read_text(), 'Original')

    def test_redirect_does_not_forward_credentials_to_another_host(self):
        from urllib.request import Request
        request = Request('https://huggingface.co/datei', headers={'Authorization': 'Bearer vertraulich', 'Cookie': 'privat'})
        redirected = SafeRedirect().redirect_request(request, None, 302, '', {}, 'https://storage.example.org/datei')
        self.assertFalse(redirected.has_header('Authorization'))
        self.assertFalse(redirected.has_header('Cookie'))

    def test_redirect_cannot_downgrade_to_unencrypted_transport(self):
        from urllib.request import Request
        with self.assertRaises(ValueError):
            SafeRedirect().redirect_request(Request('https://example.org/datei'), None, 302, '', {}, 'http://example.org/datei')

    def test_metadata_symlink_cannot_overwrite_original(self):
        original = self.root / 'original'
        original.write_text('Original')
        (self.root / 'manifest.json.tmp').symlink_to(original)
        with self.assertRaises(ValueError):
            atomic_json(self.root / 'manifest.json', {'test': True})
        self.assertEqual(original.read_text(), 'Original')


if __name__ == '__main__':
    unittest.main()
