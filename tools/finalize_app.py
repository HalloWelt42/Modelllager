"""Lokales Anwendungspaket nach dem Einbinden aller Ressourcen signieren und prüfen."""
import subprocess
import sys
from pathlib import Path


if sys.platform == 'darwin':
    package = Path(__file__).resolve().parents[1] / 'src-tauri/target/release/bundle/macos/Modelllager.app'
    if not package.is_dir():
        sys.exit('Das gebaute Anwendungspaket fehlt.')
    subprocess.run(['codesign', '--force', '--deep', '--sign', '-', str(package)], check=True)
    subprocess.run(['codesign', '--verify', '--deep', '--strict', str(package)], check=True)
    print('Lokale Paketsignatur samt Ressourcen geprüft.')
