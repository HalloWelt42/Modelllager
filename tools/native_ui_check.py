"""Begrenzter Ersatztest für eine eigene native Testinstanz, nur nach ausdrücklichem Auftrag."""
import argparse
import os
import subprocess
import tempfile
import time
import json
import struct
import sys
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description='Eigene App-Instanz mit getrennten künstlichen Testdaten prüfen.')
    parser.add_argument('--run', action='store_true', help='Die ausdrücklich freigegebene native Bedienprüfung ausführen.')
    parser.add_argument('--launch-only', action='store_true', help='Nur den Start der getrennten Testinstanz prüfen, ohne Systemsteuerung.')
    parser.add_argument('--app', default=str(Path.home() / 'Applications/Modelllager.app'))
    args = parser.parse_args()
    if not args.run:
        parser.exit(message='Vorbereitet, nicht ausgeführt. Der Ersatz-Bedienweg benötigt einen ausdrücklichen Auftrag.\n')
    app = Path(args.app).resolve()
    executable = app / 'Contents/MacOS/modelllager'
    if app.name != 'Modelllager.app' or not executable.is_file():
        parser.error('Bitte ausschließlich das lokal gebaute Anwendungspaket wählen.')
    with tempfile.TemporaryDirectory(prefix='modelllager-native-test-') as folder:
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'worker'))
        from service import Service
        root = Path(folder)
        source = root / 'synthetische-testmodelle'
        source.mkdir()
        for name, value in [('Prüfmodell A', 1), ('Prüfmodell B', 2)]:
            model = source / name
            model.mkdir()
            (model / 'config.json').write_text('{"model_type":"test","hidden_size":1}')
            header = json.dumps({'test': {'dtype':'F32', 'shape':[1], 'data_offsets':[0,4]}}).encode()
            (model / 'model.safetensors').write_bytes(struct.pack('<Q', len(header)) + header + struct.pack('<f', value))
            (model / 'README.md').write_text('Synthetische Testdaten ausschließlich für die Bedienprüfung.')
        service = Service(root / 'daten', start=False)
        service.scan(str(source), 'Sonstige')
        service.close()
        env = dict(os.environ, MODELLLAGER_DATA_DIR=str(root / 'daten'))
        process = subprocess.Popen([str(executable)], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        try:
            time.sleep(2)
            if process.poll() is not None:
                raise RuntimeError('Die native Testinstanz wurde vorzeitig beendet.')
            if args.launch_only:
                print('Native Testinstanz mit getrennten künstlichen Daten erfolgreich gestartet.')
                return
            script = Path(__file__).with_name('native_smoke.applescript')
            result = subprocess.run(['osascript', str(script), str(process.pid)], capture_output=True, text=True, timeout=15)
            if result.returncode:
                raise RuntimeError(result.stderr.strip() or 'Die native Bedienprüfung ist fehlgeschlagen.')
            print(result.stdout.strip())
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()


if __name__ == '__main__':
    try:
        main()
    except (RuntimeError, subprocess.TimeoutExpired) as error:
        sys.exit(f'Bedienprüfung nicht bestanden: {error}')
