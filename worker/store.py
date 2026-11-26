"""Dauerhafter Zustand der Bibliothek und ihrer Aufträge."""
import json
import sqlite3
import threading
import time
import uuid
from pathlib import Path


def uid():
    return uuid.uuid4().hex


class Store:
    def __init__(self, folder):
        Path(folder).mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.db = sqlite3.connect(Path(folder) / 'bibliothek.sqlite', check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute('PRAGMA journal_mode=WAL')
        self.db.execute('PRAGMA foreign_keys=ON')
        self.db.executescript('''
          CREATE TABLE IF NOT EXISTS documents (
            kind TEXT NOT NULL, id TEXT NOT NULL, data TEXT NOT NULL,
            PRIMARY KEY(kind,id)
          );
        ''')
        self.db.commit()
        for job in self.all('jobs'):
            if job['status'] == 'running':
                self.patch('jobs', job['id'], status='paused', speed=0,
                           error='Nach dem Neustart angehalten. Fortsetzen ist möglich.')

    def all(self, kind):
        with self.lock:
            return [json.loads(r[0]) for r in self.db.execute(
                'SELECT data FROM documents WHERE kind=? ORDER BY rowid', (kind,))]

    def latest(self, kind, limit):
        with self.lock:
            rows = self.db.execute('SELECT data FROM documents WHERE kind=? ORDER BY rowid DESC LIMIT ?', (kind, limit)).fetchall()
            return [json.loads(r[0]) for r in reversed(rows)]

    def count(self, kind):
        with self.lock:
            return self.db.execute('SELECT COUNT(*) FROM documents WHERE kind=?',(kind,)).fetchone()[0]

    def get(self, kind, key):
        with self.lock:
            row = self.db.execute('SELECT data FROM documents WHERE kind=? AND id=?', (kind, key)).fetchone()
            if not row:
                raise ValueError('Eintrag nicht gefunden.')
            return json.loads(row[0])

    def put(self, kind, value):
        with self.lock:
            self.db.execute('INSERT INTO documents VALUES(?,?,?) ON CONFLICT(kind,id) DO UPDATE SET data=excluded.data',
                            (kind, value['id'], json.dumps(value, ensure_ascii=False)))
            self.db.commit()
        return value

    def patch(self, kind, key, **values):
        with self.lock:
            data = self.get(kind, key)
            data.update(values)
            return self.put(kind, data)

    def remove(self, kind, key):
        with self.lock:
            self.db.execute('DELETE FROM documents WHERE kind=? AND id=?', (kind, key))
            self.db.commit()

    def log(self, job_id, text):
        self.put('logs', {'id': uid(), 'job_id': job_id, 'text': text, 'time': time.time()})
