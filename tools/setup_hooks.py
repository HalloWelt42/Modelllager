"""Aktiviert die versionierten Prüfungen im lokalen Repository."""
import pathlib
import subprocess

root = pathlib.Path(__file__).resolve().parents[1]
for path in (root / '.githooks').iterdir():
    path.chmod(0o755)
subprocess.run(['git', 'config', '--local', 'core.hooksPath', '.githooks'], cwd=root, check=True)
print('Git-Hooks für dieses Repository aktiviert.')
