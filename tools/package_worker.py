"""Übertragungsprozess mit Laufzeit als eigenständige Binärdatei bündeln."""
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
PYTHON = ROOT / ('.venv/Scripts/python.exe' if sys.platform == 'win32' else '.venv/bin/python')
triple = subprocess.check_output(['rustc', '-vV'], text=True).split('host: ')[1].splitlines()[0]
name = 'modelllager-worker-' + triple
subprocess.run([str(PYTHON), '-m', 'PyInstaller', '--noconfirm', '--onefile', '--name', name,
                '--collect-all', 'huggingface_hub', '--collect-all', 'hf_xet',
                '--add-data', f"{ROOT / 'worker/runtime_rules.json'}:.",
                '--distpath', str(ROOT / 'src-tauri/binaries'), '--workpath', str(ROOT / 'build/worker'),
                '--specpath', str(ROOT / 'build'), str(ROOT / 'worker/main.py')], cwd=ROOT, check=True)
