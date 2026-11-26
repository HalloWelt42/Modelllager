"""Prüft den vorgemerkten Stand, ohne vertrauliche Inhalte auszugeben."""
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def git(*args):
    return subprocess.check_output(['git', *args], cwd=ROOT)


def validate_message(message):
    if not re.match(r'^KI-[1-9][0-9]*: \S', message):
        raise ValueError('Der Commit muss mit einer Ticketkennung beginnen, zum Beispiel KI-7: Beschreibung.')
    if re.search(r'co-authored-by:|\b(?:automatisch|maschinell) generiert\b', message, re.I):
        raise ValueError('Die Commitnachricht enthält einen unzulässigen Zusatz.')


def check():
    names = git('diff', '--cached', '--name-only', '--diff-filter=ACMR', '-z').decode().split('\0')
    names = [n for n in names if n]
    changed = git('diff', '--name-only', '-z').decode().split('\0')
    for name in names:
        path = Path(name)
        if any(p in {'.venv', 'node_modules', 'target', '__pycache__'} for p in path.parts) or path.suffix in {'.sqlite', '.db', '.part', '.safetensors', '.gguf', '.ckpt', '.pth'} or path.name == '.env' or 'schluessel' in path.name:
            raise ValueError(f'Vertrauliche oder erzeugte Datei darf nicht versioniert werden: {name}')
        raw = git('show', ':' + name)
        if b'\x00' not in raw:
            text = raw.decode('utf-8', errors='replace')
            patterns = [r'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----', r'\bhf_[A-Za-z0-9]{25,}\b', r'\bgh[pousr]_[A-Za-z0-9]{25,}\b']
            if any(re.search(pattern, text) for pattern in patterns):
                raise ValueError(f'Mögliche Zugangsdaten gefunden: {name}. Der Inhalt wird nicht ausgegeben.')
    if any(n.startswith(('src/', 'worker/', 'tests/', 'tools/', 'src-tauri/src/')) for n in changed):
        raise ValueError('Nicht vorgemerkte Quelltextänderungen vorhanden. Vor der Prüfung alle beabsichtigten Änderungen vormerken.')
    subprocess.run(['git', 'diff', '--cached', '--check'], cwd=ROOT, check=True)
    return names


if __name__ == '__main__':
    try:
        if len(sys.argv) > 1:
            validate_message(Path(sys.argv[1]).read_text())
        else:
            check()
    except (ValueError, subprocess.CalledProcessError) as e:
        sys.exit(str(e))
