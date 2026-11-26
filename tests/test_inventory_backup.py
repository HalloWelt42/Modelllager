"""Verteilte synthetische Bestände, Cacheverknüpfungen und Backup-Vereinigung prüfen."""
import hashlib
import json
import os
import shutil
import struct
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'worker'))
from service import Service
from scans import discover


def create_model(folder, content=b'Gewichte'):
    folder.mkdir(parents=True,exist_ok=True)
    (folder/'config.json').write_text('{"model_type":"test","hidden_size":4}')
    (folder/'model.gguf').write_bytes(b'GGUF'+struct.pack('<IQQ',3,1,0)+content)
    (folder/'LICENSE').write_text('Künstliche Originalbedingungen')


class InventoryBackupTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.base=Path(self.temp.name)
        self.home=self.base/'benutzer';self.home.mkdir()
        self.sd=self.base/'karte';self.sd.mkdir()
        self.backup=self.base/'backup';self.backup.mkdir()
        self.service=Service(self.base/'daten',start=False)

    def tearDown(self):
        self.service.close();self.temp.cleanup()

    def finish_scan(self, **params):
        self.service.start_scan(**params)
        limit=time.monotonic()+3
        while time.monotonic()<limit:
            state=self.service.scan_snapshot()
            if state['status'] in ('preview','failed'): return state
            time.sleep(.01)
        self.fail('Vorschau wurde nicht rechtzeitig abgeschlossen.')

    def test_explicit_inventory_includes_home_hidden_and_library_without_import(self):
        create_model(self.home/'.cache'/'versteckt')
        create_model(self.home/'Library'/'Caches'/'modell')
        before={str(file):file.stat().st_mtime_ns for file in self.home.rglob('*') if file.is_file()}
        with patch('scans.Path.home',return_value=self.home):
            found=discover(self.home,lambda:None,lambda **values:None,inventory=True)
        self.assertEqual(len(found),2)
        self.assertEqual(self.service.store.all('models'),[])
        self.assertEqual(before,{str(file):file.stat().st_mtime_ns for file in self.home.rglob('*') if file.is_file()})

    def test_multiple_devices_preview_and_overlapping_roots_are_not_repeated(self):
        create_model(self.home/'eins');create_model(self.sd/'zwei',b'Andere Gewichte')
        state=self.finish_scan(paths=[str(self.home),str(self.home/'eins'),str(self.sd)],inventory=True)
        self.assertEqual(state['status'],'preview',state['error'])
        self.assertEqual(state['roots_total'],2)
        self.assertEqual(state['roots_done'],2)
        self.assertEqual(len(state['candidates']),2)

    def cache(self):
        repository=self.home/'.cache'/'hub'/'models--quelle--modell'
        blobs=repository/'blobs';blobs.mkdir(parents=True)
        snapshot=repository/'snapshots'/('a'*40);snapshot.mkdir(parents=True)
        create_model(self.base/'original')
        for file in (self.base/'original').iterdir():
            target=blobs/hashlib.sha256(file.read_bytes()).hexdigest()
            target.write_bytes(file.read_bytes())
            (snapshot/file.name).symlink_to(target)
        return repository,snapshot

    def test_cache_file_links_are_hashed_and_archived_with_correct_names(self):
        repository,snapshot=self.cache()
        found=discover(self.home,lambda:None,lambda **values:None,inventory=True)
        self.assertEqual(len(found),1)
        result=self.service.import_candidates(found,'Text',lambda:None,lambda *args:None)
        location=self.service.store.all('locations')[0]
        model=self.service.store.get('models',result['model_ids'][0])
        self.assertEqual(model['repo'],'quelle/modell');self.assertEqual(model['revision'],'a'*40)
        root=self.service.add_root(str(self.backup),'Backup')
        batch=self.service.create_batch('Kopie')
        job=self.service.archive(location['id'],root['id'],batch['id'])['job']
        self.service.store.patch('jobs',job['id'],status='running');self.service.execute(job['id'])
        copied=self.service.store.get('jobs',job['id'])
        self.assertEqual(copied['status'],'completed',copied['error'])
        self.assertEqual((self.backup/job['folder']/'model.gguf').read_bytes(),(snapshot/'model.gguf').read_bytes())
        self.assertTrue((snapshot/'model.gguf').is_symlink())

    def test_link_outside_scope_is_not_read_or_imported(self):
        create_model(self.base/'fremd')
        (self.home/'model.gguf').symlink_to(self.base/'fremd'/'model.gguf')
        warnings=[]
        found=discover(self.home,lambda:None,lambda **values:None,True,warnings.append)
        self.assertEqual(found,[]);self.assertTrue(warnings)

    def test_changed_cache_link_after_preview_is_rejected(self):
        repository,snapshot=self.cache()
        found=discover(self.home,lambda:None,lambda **values:None,True)
        link=snapshot/'model.gguf';link.unlink();link.symlink_to(self.base/'original'/'model.gguf')
        with self.assertRaises(ValueError):self.service.import_candidates(found,'Text',lambda:None,lambda *args:None)
        self.assertEqual(self.service.store.all('models'),[])

    def test_extensionless_cache_blob_is_recognized_by_signature(self):
        blob=self.home/'.modelcache'/'blobs';blob.mkdir(parents=True)
        (blob/('sha256-'+'b'*64)).write_bytes(b'GGUF'+struct.pack('<IQQ',3,1,0)+b'Gewichte')
        self.assertEqual(len(discover(self.home,lambda:None,lambda **values:None,True)),1)

    def test_permission_gap_is_reported_without_false_completeness(self):
        warnings=[]
        def walk(root,followlinks,onerror):
            onerror(PermissionError(13,'Keine Leserechte',str(self.home/'privat')))
            yield str(root),[],[]
        with patch('scans.os.walk',side_effect=walk):
            self.assertEqual(discover(self.home,lambda:None,lambda **values:None,True,warnings.append),[])
        self.assertIn('privat',warnings[0])

    def import_pair(self, different=False):
        create_model(self.home/'modell');create_model(self.sd/'modell',b'Andere Gewichte' if different else b'Gewichte')
        self.service.scan(str(self.home));self.service.scan(str(self.sd))
        return self.service.add_root(str(self.backup),'Backup')

    def test_union_groups_identical_packages_and_queues_only_one_local_copy(self):
        root=self.import_pair()
        preview=self.service.backup_preview(root['id'])
        self.assertEqual(preview['total'],1);self.assertEqual(preview['missing'],1)
        self.assertEqual(len(preview['packages'][0]['copies']),2)
        result=self.service.queue_backup(root['id'],[preview['packages'][0]['key']])
        self.assertEqual(len(result['created']),1)
        job=self.service.store.get('jobs',result['created'][0])
        self.assertEqual((job['kind'],job['status']),('copy','draft'))
        self.assertTrue(all(file.get('local') and not file.get('url') for file in job['files']))
        self.assertEqual(self.service.backup_preview(root['id'])['packages'][0]['status'],'planned')
        self.service.store.patch('jobs',job['id'],status='running');self.service.execute(job['id'])
        done=self.service.store.get('jobs',job['id']);self.assertEqual(done['status'],'completed',done['error'])
        preview=self.service.backup_preview(root['id']);self.assertEqual((preview['secured'],preview['missing']),(1,0))
        with self.assertRaises(ValueError):self.service.queue_backup(root['id'],[preview['packages'][0]['key']])

    def test_different_variants_are_not_collapsed(self):
        root=self.import_pair(different=True)
        self.assertEqual(self.service.backup_preview(root['id'])['total'],2)

    def test_different_configuration_is_preserved_even_for_same_weights(self):
        create_model(self.home/'modell');create_model(self.sd/'modell')
        (self.sd/'modell'/'config.json').write_text('{"model_type":"test","hidden_size":8}')
        self.service.scan(str(self.home));self.service.scan(str(self.sd))
        root=self.service.add_root(str(self.backup),'Backup')
        self.assertEqual(self.service.backup_preview(root['id'])['total'],2)

    def test_imported_backup_and_later_root_assignment_count_as_secured(self):
        create_model(self.backup/'vorhanden')
        self.service.scan(str(self.backup))
        root=self.service.add_root(str(self.backup),'Backup')
        self.assertEqual(self.service.store.all('locations')[0]['role'],'archive')
        self.assertEqual(self.service.backup_preview(root['id'])['secured'],1)

    def test_disconnected_backup_is_recorded_not_offered_as_fresh_download(self):
        create_model(self.backup/'vorhanden');self.service.scan(str(self.backup))
        root=self.service.add_root(str(self.backup),'Backup')
        self.backup.rename(self.base/'getrennt')
        for record in self.service.store.all('pool_records'): self.service.store.patch('pool_records',record['id'],device=record['device']+999)
        preview=self.service.backup_preview(root['id'])
        self.assertFalse(preview['target_available']);self.assertEqual(preview['packages'][0]['status'],'offline')
        self.assertEqual(preview['secured'],1)
        with self.assertRaises(ValueError):self.service.queue_backup(root['id'],[preview['packages'][0]['key']])

    def test_explicit_redownload_uses_new_folder_and_keeps_existing_copy(self):
        create_model(self.home/'modell');self.service.scan(str(self.home))
        location=self.service.store.all('locations')[0]
        root=self.service.add_root(str(self.backup),'Backup');batch=self.service.create_batch('Prüfung')
        model=self.service.store.all('models')[0]
        plan={**model,'identity':'hub:quelle/modell@'+'a'*40,'source':'hub','repo':'quelle/modell','revision':'a'*40,
              'files':[{**file,'url':'https://example.org/'+file['path']} for file in model['files']]}
        for file in plan['files']:file.pop('local',None)
        first=self.service.queue_plan(plan,root['id'],batch['id'],allow_duplicate=True)['job']
        self.service.store.patch('jobs',first['id'],status='running');self.service.execute(first['id'])
        self.assertEqual(self.service.store.get('jobs',first['id'])['status'],'completed')
        original=(self.backup/first['folder']/'model.gguf').read_bytes()
        second=self.service.queue_plan(plan,root['id'],batch['id'],force_download=True)['job']
        self.assertEqual(second['kind'],'download');self.assertNotEqual(second['folder'],first['folder'])
        self.assertTrue(all(not file.get('local') for file in second['files']))
        self.assertEqual((self.backup/first['folder']/'model.gguf').read_bytes(),original)
        self.assertFalse((self.backup/second['folder']).exists())

    def test_manifest_cache_keeps_name_configuration_and_referenced_blobs(self):
        cache=self.home/'.cache-modelle'/'models';blobs=cache/'blobs';blobs.mkdir(parents=True)
        content=b'GGUF'+struct.pack('<IQQ',3,1,0)+b'Gewichte'
        sha=hashlib.sha256(content).hexdigest();(blobs/('sha256-'+sha)).write_bytes(content)
        config=b'{"model_family":"pruefmodell"}';config_sha=hashlib.sha256(config).hexdigest();(blobs/('sha256-'+config_sha)).write_bytes(config)
        manifest=cache/'manifests'/'registry.example'/'library'/'Prüfmodell'/'4bit';manifest.parent.mkdir(parents=True)
        manifest.write_text(json.dumps({'config':{'digest':'sha256:'+config_sha},'layers':[{'digest':'sha256:'+sha}]}))
        found=discover(self.home,lambda:None,lambda **values:None,True)
        self.assertEqual(len(found),1);self.assertEqual(found[0]['name'],'Prüfmodell/4bit')
        self.assertEqual(len(found[0]['files']),3)
        self.service.import_candidates(found,'Text',lambda:None,lambda *args:None)
        root=self.service.add_root(str(self.backup),'Backup')
        preview=self.service.backup_preview(root['id'])
        self.assertEqual(preview['packages'][0]['file_count'],3)

    def test_offline_recorded_content_requires_explicit_redownload(self):
        create_model(self.home/'modell');self.service.scan(str(self.home))
        model=self.service.store.all('models')[0]
        root=self.service.add_root(str(self.backup),'Backup');batch=self.service.create_batch('Prüfung')
        plan={**model,'identity':'hub:quelle/modell@'+'a'*40,'repo':'quelle/modell','revision':'a'*40,
              'files':[{key:value for key,value in {**file,'url':'https://example.org/'+file['path']}.items() if key!='local'} for file in model['files']]}
        (self.home/'modell').rename(self.home/'getrennt')
        with self.assertRaisesRegex(ValueError,'bereits erfasst'):self.service.queue_plan(plan,root['id'],batch['id'],allow_duplicate=True)
        result=self.service.queue_plan(plan,root['id'],batch['id'],force_download=True)
        self.assertEqual(result['job']['kind'],'download')

    def test_missing_shard_is_kept_as_partial_package_not_complete_model(self):
        create_model(self.home/'modell')
        (self.home/'modell'/'model.safetensors.index.json').write_text(json.dumps({'weight_map':{'tensor':'fehlender-shard.safetensors'}}))
        found=discover(self.home,lambda:None,lambda **values:None,True)
        self.assertTrue(found[0]['incomplete']);self.assertEqual(found[0]['missing_files'],['fehlender-shard.safetensors'])
        self.service.import_candidates(found,'Text',lambda:None,lambda *args:None)
        self.assertTrue(self.service.store.all('models')[0]['incomplete'])
