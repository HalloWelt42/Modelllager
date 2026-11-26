"""Tests mit denselben gesperrten Paketen wie der Übertragungsprozess ausführen."""
import pathlib
import subprocess
import sys

root = pathlib.Path(__file__).resolve().parents[1]
python = root / ('.venv/Scripts/python.exe' if sys.platform == 'win32' else '.venv/bin/python')
if not python.is_file():
    sys.exit('Die lokale Entwicklungsumgebung fehlt. Bitte die Einrichtung im Handbuch ausführen.')
sys.exit(subprocess.call([str(python), '-m', 'unittest', 'discover', '-s', 'tests', '-v'], cwd=root))
