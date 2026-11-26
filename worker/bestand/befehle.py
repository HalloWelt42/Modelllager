"""Äußere Befehle mit Zeitgrenze. Fehlt ein Gerät, kommt leerer Text statt eines Hängers."""
import subprocess


def ausfuehren(*befehl, zeit=30, eingabe=None):
    try:
        r = subprocess.run(befehl, capture_output=True, text=True, timeout=zeit, input=eingabe)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r


def text(*befehl, zeit=30):
    r = ausfuehren(*befehl, zeit=zeit)
    return r.stdout if r and r.returncode == 0 else ''


def ssh(ziel, befehl, zeit=30):
    """Befehl auf dem NAS (Schlüssel, ohne Rückfrage). Leer, wenn das NAS nicht antwortet."""
    if not ziel:
        return ''
    return text('ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=5', ziel, befehl, zeit=zeit)
