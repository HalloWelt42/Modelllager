"""Lokales Nachrichtenprotokoll für den nativen App-Kern."""
import argparse
import concurrent.futures
import json
import os
import sys
import threading
from pathlib import Path
from service import Service


def main():
    parser = argparse.ArgumentParser(description='Lokaler Übertragungsprozess')
    parser.add_argument('--data-dir', required=True)
    args = parser.parse_args()
    os.environ.setdefault('HF_HUB_DISABLE_TELEMETRY', '1')
    os.environ.setdefault('HF_HUB_DISABLE_PROGRESS_BARS', '1')
    os.environ.setdefault('HF_HOME', str(Path(args.data_dir) / 'metadaten-cache'))
    service = Service(args.data_dir)
    output_lock = threading.Lock()

    def respond(request):
        try:
            result = service.call(request['method'], request.get('params', {}))
            response = {'id': request['id'], 'result': result}
        except Exception as e:
            # Fehlermeldungen dürfen keine Zugangsdaten oder signierten Quelladressen preisgeben.
            import re
            text = str(e)
            if service.token:
                text = text.replace(service.token, '[Zugangsdaten entfernt]')
            if service.translation_token:
                text = text.replace(service.translation_token, '[Zugangsdaten entfernt]')
            text = re.sub(r'https?://\S+', '[Quelladresse]', text)[:700]
            response = {'id': request.get('id'), 'error': text or 'Der Vorgang ist fehlgeschlagen.'}
        with output_lock:
            sys.stdout.write(json.dumps(response, ensure_ascii=False) + '\n')
            sys.stdout.flush()

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as requests:
        for line in sys.stdin:
            try:
                request = json.loads(line)
            except ValueError:
                continue
            requests.submit(respond, request)
    service.close()


if __name__ == '__main__':
    main()
