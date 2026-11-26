"""Poolmessung ohne doppelte Ordnerkapazität mit künstlichen Modellen prüfen."""
import os
import struct
import sys
import tempfile
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'worker'))
from service import Service


def make(folder, content=b'Gewichte'):
    folder.mkdir(parents=True)
    (folder/'model.gguf').write_bytes(b'GGUF'+struct.pack('<IQQ',3,1,0)+content)


class PoolTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.base=Path(self.temp.name)
        self.service=Service(self.base/'daten',start=False)

    def tearDown(self):
        self.service.close();self.temp.cleanup()

    def test_two_folders_on_same_device_are_one_pool_and_capacity_is_not_summed(self):
        make(self.base/'eins');make(self.base/'zwei',b'Andere Gewichte')
        self.service.scan(str(self.base/'eins'));self.service.scan(str(self.base/'zwei'))
        report=self.service.storage_overview()
        self.assertEqual(len(report['pools']),1)
        self.assertEqual(report['pools'][0]['package_count'],2)
        import shutil
        self.assertEqual(report['pools'][0]['capacity'],shutil.disk_usage(self.base).total)
        self.assertEqual(report['total_packages'],2)

    def test_same_content_counts_once_globally_but_keeps_all_physical_files(self):
        make(self.base/'eins');make(self.base/'zwei')
        self.service.scan(str(self.base/'eins'));self.service.scan(str(self.base/'zwei'))
        report=self.service.storage_overview()
        self.assertEqual(report['total_packages'],1)
        size=(self.base/'eins'/'model.gguf').stat().st_size
        self.assertEqual(report['unique_bytes'],size)
        self.assertEqual(report['pools'][0]['logical_bytes'],2*size)

    def test_hardlinks_do_not_double_count_file_blocks(self):
        make(self.base/'eins');(self.base/'zwei').mkdir()
        os.link(self.base/'eins'/'model.gguf',self.base/'zwei'/'model.gguf')
        self.service.scan(str(self.base/'eins'));self.service.scan(str(self.base/'zwei'))
        report=self.service.storage_overview()
        self.assertEqual(report['pools'][0]['file_count'],1)
        self.assertEqual(report['pools'][0]['logical_bytes'],(self.base/'eins'/'model.gguf').stat().st_size)

    def test_missing_copy_changes_when_real_archive_copy_completes(self):
        make(self.base/'quelle');(self.base/'backup').mkdir()
        self.service.scan(str(self.base/'quelle'))
        root=self.service.add_root(str(self.base/'backup'),'Backup')
        self.assertEqual(self.service.storage_overview()['missing_packages'],1)
        plan=self.service.backup_preview(root['id'])
        result=self.service.queue_backup(root['id'],[plan['packages'][0]['key']])
        job=result['created'][0];self.service.store.patch('jobs',job,status='running');self.service.execute(job)
        report=self.service.storage_overview()
        self.assertEqual(report['missing_packages'],0)
        self.assertEqual(report['secured_packages'],1)
        self.assertEqual(report['total_packages'],1)

    def test_pool_name_and_kind_survive_restart(self):
        make(self.base/'eins');self.service.scan(str(self.base/'eins'))
        pool=self.service.storage_overview()['pools'][0]
        self.service.set_pool_preferences(pool['id'],'Mein Prüfpool','removable')
        self.service.close();self.service=Service(self.base/'daten',start=False)
        pool=self.service.storage_overview()['pools'][0]
        self.assertEqual((pool['name'],pool['kind']),('Mein Prüfpool','removable'))

    def test_orphaned_old_owned_model_is_visible_as_missing(self):
        self.service.store.put('models',{'id':'früher','name':'Früheres Modell','ever_owned':True,'files':[{'path':'model.gguf','sha256':'a'*64,'size':123}]})
        report=self.service.storage_overview()
        self.assertEqual(report['total_packages'],1);self.assertEqual(report['missing_packages'],1)

    def test_disconnected_archive_remains_recorded(self):
        make(self.base/'backup'/'modell');self.service.scan(str(self.base/'backup'))
        self.service.add_root(str(self.base/'backup'),'Prüfbackup')
        self.service.storage_overview()
        (self.base/'backup').rename(self.base/'nicht-verbunden')
        for record in self.service.store.all('pool_records'): self.service.store.patch('pool_records',record['id'],device=record['device']+999)
        report=self.service.storage_overview()
        self.assertEqual(report['secured_packages'],1)
        self.assertEqual(report['missing_packages'],0)

    def test_missing_backup_folder_on_connected_volume_is_not_reported_as_secured(self):
        make(self.base/'backup'/'modell');self.service.scan(str(self.base/'backup'))
        self.service.add_root(str(self.base/'backup'),'Prüfbackup')
        (self.base/'backup').rename(self.base/'verschoben')
        report=self.service.storage_overview()
        self.assertEqual(report['secured_packages'],0)
        self.assertEqual(report['missing_packages'],1)
