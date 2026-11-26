"""Ordneraktionen lösen nur bekannte Ziele auf und verändern keine Dateien."""
import sys
import tempfile
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'worker'))
from service import Service
from transfers import Unavailable


class BrowsePathTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name).resolve()
        self.root = self.base / 'Ziel mit Leerzeichen & Zeichen'
        self.root.mkdir()
        self.service = Service(self.base / 'daten', start=False)
        self.record = self.service.add_root(str(self.root), 'Prüfziel')
        self.service.store.put('locations', {'id':'copy','path':str(self.root)})
        self.service.store.put('jobs', {'id':'job','root_id':self.record['id'],'folder':'Text/noch-nicht-vorhanden'})

    def tearDown(self):
        self.service.close()
        self.temp.cleanup()

    def test_known_location_and_parent_are_exact(self):
        self.assertEqual(self.service.browse_path('location','copy')['path'],str(self.root))
        self.assertEqual(self.service.browse_path('location','copy',True)['path'],str(self.base))

    def test_root_is_checked_before_parent(self):
        self.root.rmdir()
        with self.assertRaises(Unavailable): self.service.browse_path('root',self.record['id'],True)

    def test_missing_job_directory_is_not_created(self):
        with self.assertRaises(ValueError): self.service.browse_path('job','job')
        self.assertFalse((self.root / 'Text').exists())

    def test_job_parent_is_exact(self):
        (self.root / 'Text').mkdir()
        self.assertEqual(self.service.browse_path('job','job',True)['path'],str(self.root / 'Text'))

    def test_job_cannot_leave_registered_root(self):
        self.service.store.patch('jobs','job',folder='../daten')
        with self.assertRaises(ValueError): self.service.browse_path('job','job')

    def test_unknown_kind_and_symbolic_location_are_rejected(self):
        with self.assertRaises(ValueError): self.service.browse_path('arbitrary','copy')
        link=self.base / 'verknüpfung';link.symlink_to(self.root,target_is_directory=True)
        self.service.store.patch('locations','copy',path=str(link))
        with self.assertRaises(ValueError): self.service.browse_path('location','copy')
