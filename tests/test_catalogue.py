"""Katalogmetadaten, Fortsetzung und Hinweise ohne Modelldownload prüfen."""
import datetime
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'worker'))
from service import Service
from catalogue import catalogue_row


def model(repo='quelle/Modell-70B-4bit', bits=4, created=101):
    return {'id':repo,'config':{'quantization_config':{'bits':bits}},'safetensors':{'total':70_000_000_000},
            'cardData':{'license':'apache-2.0'},'createdAt':datetime.datetime.fromtimestamp(created,datetime.timezone.utc).isoformat(),
            'lastModified':'2026-11-13T12:00:00Z','sha':'a'*40,'pipeline_tag':'text-generation','downloads':7}


class CatalogueTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.service=Service(self.temp.name,start=False)
        self.api=Mock()
        self.service.hub=lambda:self.api
        self.api.model_info.return_value=SimpleNamespace(sha='b'*40)
        self.service.catalogue_request=Mock(return_value=([model()],''))

    def test_exclusion_hides_notices_and_survives_restart_until_undone(self):
        self.service.store.put('catalogue_notices',{'id':'n1','repo':'quelle/Familie-8B-4bit','kind':'new','title':'x','revision':'a'*40,'time':1,'unread':True})
        self.service.store.put('catalogue_notices',{'id':'n2','repo':'quelle/Andere-8B','kind':'new','title':'x','revision':'a'*40,'time':1,'unread':True})
        self.service.set_catalogue_exclusion('family','Familie-8B','Familie Familie-8B')
        self.assertEqual([n['id'] for n in self.service.catalogue_snapshot()['notices']],['n2'])
        self.service.close()
        self.service=Service(self.temp.name,start=False)
        self.assertEqual(len(self.service.catalogue_snapshot()['exclusions']),1)
        self.assertTrue(self.service.catalogue_excluded('quelle/Familie-8B-8bit'))
        self.service.set_catalogue_exclusion('family','Familie-8B',excluded=False)
        self.assertEqual(len(self.service.catalogue_snapshot()['notices']),2)

    def test_exclusion_rejects_invalid_keys(self):
        with self.assertRaises(ValueError): self.service.set_catalogue_exclusion('repo','../x')
        with self.assertRaises(ValueError): self.service.set_catalogue_exclusion('alles','x')
        self.service.set_catalogue_exclusion('repo','quelle/Modell-8B')
        self.assertTrue(self.service.catalogue_excluded('quelle/Modell-8B'))
        self.assertFalse(self.service.catalogue_excluded('quelle/Modell-8B-Instruct'))

    def tearDown(self):
        self.service.close();self.temp.cleanup()

    def test_archive_families_use_all_formats_without_memory_limit(self):
        from catalogue import ARCHIVE_FAMILIES
        from urllib.parse import urlsplit, parse_qs
        def reply(url):
            query = parse_qs(urlsplit(url).query)
            self.assertNotIn('filter', query)
            prefix = query['author'][0]+'/'+query.get('search',[''])[0]
            small = model(prefix+'-8B'); small['safetensors']['total'] = 8e9
            huge = model(prefix+'-2800B'); huge['safetensors']['total'] = 2800e9
            return [small, huge], ''
        self.service.catalogue_request.side_effect = reply
        result = self.service.call('catalogue_archive', {})
        self.assertEqual(len(result['families']), len(ARCHIVE_FAMILIES))
        self.assertEqual(result['families'][0]['name'], 'Kimi')
        for family in result['families']:
            self.assertEqual(family['models'][0]['parameters'], 2800e9)
            self.assertEqual(family['models'][0]['format'], 'all')

    def test_archive_keeps_every_family_when_network_is_unavailable(self):
        from catalogue import ARCHIVE_FAMILIES
        self.service.catalogue_request.side_effect = OSError('offline')
        result = self.service.catalogue_archive()
        self.assertEqual(len(result['families']), len(ARCHIVE_FAMILIES))
        self.assertTrue(all(family['warning'] and family['query'] for family in result['families']))

    def test_archive_does_not_select_similarly_named_foreign_repository(self):
        self.service.catalogue_request.return_value = ([model('andere/Kimi-2800B')], '')
        result = self.service.catalogue_archive()
        self.assertTrue(all(not family['models'] for family in result['families']))

    def test_archive_uses_cached_originals_offline(self):
        from urllib.parse import urlsplit, parse_qs
        self.service.catalogue_request.side_effect = lambda url: ([model(parse_qs(urlsplit(url).query)['author'][0]+'/'+parse_qs(urlsplit(url).query).get('search',[''])[0]+'-1000B')], '')
        self.service.catalogue_archive()
        self.service.catalogue_request.side_effect = OSError('offline')
        result = self.service.catalogue_archive()
        self.assertTrue(all(family['models'] and family['warning'] for family in result['families']))

    def test_source_query_filters_by_original_author(self):
        from urllib.parse import urlsplit, parse_qs
        query = parse_qs(urlsplit(self.service.catalogue_url(query='Qwen/Qwen')).query)
        self.assertEqual(query['author'], ['Qwen'])
        self.assertEqual(query['search'], ['Qwen'])
        query = parse_qs(urlsplit(self.service.catalogue_url(query='mistralai/')).query)
        self.assertEqual(query['author'], ['mistralai'])
        self.assertNotIn('search', query)

    def test_trillion_parameters_use_total_instead_of_active_expert_count(self):
        row = catalogue_row({'id': 'quelle/Prüfmodell-1T-A52B-NVFP4'})
        self.assertEqual(row['parameters'], 1e12)

    def test_quantizations_share_family_but_keep_repository_identity(self):
        first=catalogue_row(model())
        second=catalogue_row(model('quelle/Modell-70B-8bit',8))
        self.assertEqual(first['family'],second['family'])
        self.assertNotEqual(first['repo'],second['repo'])
        self.assertEqual(second['weight_estimate'],first['weight_estimate']*2)
        self.assertIsNone(first['weight_bytes'])

    def test_unknown_size_stays_unknown(self):
        result=catalogue_row({'id':'quelle/Modell-ohne-Größenangabe'})
        self.assertIsNone(result['weight_estimate']);self.assertIsNone(result['planning_bytes'])

    def test_parameter_name_is_marked_as_derived(self):
        result=catalogue_row({'id':'quelle/Modell-8B-Q4_K_M'})
        self.assertEqual(result['parameters'],8e9);self.assertEqual(result['bits'],4)
        self.assertIn('abgeleitet',result['parameter_basis'])

    def test_cursor_preserves_server_query_and_can_be_retried(self):
        next_url=self.service.catalogue_url(query='Fortsetzung')
        self.service.catalogue_request.side_effect=[([model()],next_url),([model('quelle/Weitere-8B')],''),([model('quelle/Weitere-8B')],'')]
        first=self.service.catalogue_page(query='Start',limit=2)
        self.assertTrue(first['cursor'])
        self.service.catalogue_page(cursor=first['cursor'])
        self.service.catalogue_page(cursor=first['cursor'])
        self.assertEqual(self.service.catalogue_request.call_args.args[0],next_url)

    def test_unknown_cursor_is_rejected_without_network(self):
        with self.assertRaises(ValueError):self.service.catalogue_page(cursor='unbekannt')
        self.service.catalogue_request.assert_not_called()

    def test_offline_catalogue_uses_saved_metadata(self):
        self.service.catalogue_page()
        self.service.catalogue_request.side_effect=OSError('offline')
        result=self.service.catalogue_page()
        self.assertEqual(len(result['models']),1);self.assertIn('gespeicherte',result['warning']);self.assertFalse(result['cursor'])

    def test_cursor_cannot_address_another_host(self):
        from catalogue import Catalogue
        for address in ('https://example.org/api/models','file:///tmp/datei','https://huggingface.co/datei'):
            with self.subTest(address=address),self.assertRaises(ValueError):Catalogue.catalogue_request(self.service,address)

    def test_details_keep_alternative_weight_files_separate(self):
        self.api.model_info.return_value=SimpleNamespace(sha='b'*40,siblings=[SimpleNamespace(rfilename='model-Q4_K_M.gguf',size=4),SimpleNamespace(rfilename='model-Q8_0.gguf',size=8),SimpleNamespace(rfilename='README.md',size=2)])
        result=self.service.catalogue_details('quelle/modell')
        self.assertEqual([variant['bytes'] for variant in result['variants']],[4,8])
        self.api.model_info.assert_called_once_with('quelle/modell',files_metadata=True)

    def test_checksum_presence_links_unknown_local_content_without_family_guessing(self):
        sha='c'*64
        self.service.store.put('locations',{'id':'cache','files':{'anderer-name.gguf':sha},'role':'archive'})
        self.api.model_info.return_value=SimpleNamespace(sha='b'*40,siblings=[SimpleNamespace(rfilename='model.gguf',size=8,lfs=SimpleNamespace(sha256=sha))])
        result=self.service.catalogue_details('quelle/modell',revision='b'*40)
        self.assertTrue(result['presence']['all_weights']);self.assertTrue(result['presence']['archived_weights'])
        self.service.catalogue_details('quelle/modell',revision='b'*40)
        self.assertEqual(self.api.model_info.call_count,1)
        self.service.store.patch('locations','cache',files={'anderer-name.gguf':'d'*64})
        self.assertFalse(self.service.catalogue_details('quelle/modell',revision='b'*40)['presence']['all_weights'])

    def test_partial_quantization_presence_does_not_mark_all_variants_present(self):
        self.service.store.put('locations',{'id':'cache','files':{'datei':'c'*64},'role':'use'})
        self.api.model_info.return_value=SimpleNamespace(sha='b'*40,siblings=[SimpleNamespace(rfilename='model-Q4.gguf',size=4,lfs=SimpleNamespace(sha256='c'*64)),SimpleNamespace(rfilename='model-Q8.gguf',size=8,lfs=SimpleNamespace(sha256='d'*64))])
        result=self.service.catalogue_details('quelle/modell')
        self.assertTrue(result['presence']['some_weights']);self.assertFalse(result['presence']['all_weights'])
        self.assertTrue(result['variants'][0]['present']);self.assertFalse(result['variants'][1]['present'])

    def test_first_news_check_creates_no_new_publication_alarm(self):
        self.service.check_catalogue()
        self.assertEqual(self.service.store.all('catalogue_notices'),[])
        self.assertTrue(self.service.catalogue_snapshot()['recent'])

    def test_update_notice_is_persistent_and_not_repeated_after_reading(self):
        self.service.watch_catalogue_model('quelle/modell','a'*40)
        self.service.check_catalogue()
        notices=self.service.catalogue_snapshot()['notices']
        self.assertEqual(len(notices),1);self.assertEqual(notices[0]['kind'],'update')
        self.service.acknowledge_catalogue_notices();self.service.check_catalogue()
        self.assertEqual(len(self.service.catalogue_snapshot()['notices']),1)
        self.assertFalse(self.service.catalogue_snapshot()['notices'][0]['unread'])

    def test_already_saved_latest_revision_does_not_trigger_update(self):
        for index,revision in enumerate(('a'*40,'b'*40)):
            self.service.store.put('models',{'id':str(index),'source':'hub','repo':'quelle/modell','revision':revision})
        self.service.check_catalogue()
        self.assertEqual(self.service.store.all('catalogue_notices'),[])

    def test_new_publications_are_followed_to_previous_check(self):
        self.service.store.put('catalogue_meta',{'id':'main','last_checked':100})
        self.service.catalogue_request.side_effect=[([model(created=101)],self.service.catalogue_url(query='Seite2')),([model('quelle/alt',created=50)],''),([model('quelle/ebenfalls-alt',created=75)],'')]
        self.service.check_catalogue()
        self.assertEqual(self.service.catalogue_check['status'],'completed')
        self.assertEqual(len(self.service.store.all('catalogue_notices')),1)
        self.assertEqual(self.service.catalogue_request.call_count,3)

    def test_canceled_check_does_not_add_update_notice(self):
        self.service.watch_catalogue_model('quelle/modell','a'*40)
        def cancel(*args,**kwargs):
            self.service.catalogue_cancel.set();return SimpleNamespace(sha='b'*40)
        self.api.model_info.side_effect=cancel
        self.service.check_catalogue()
        self.assertEqual(self.service.catalogue_check['status'],'canceled')
        self.assertEqual(self.service.store.all('catalogue_notices'),[])

    def test_disabled_automatic_check_does_not_start_network(self):
        self.service.set_catalogue_preferences(False)
        self.service.start_catalogue_check(force=False)
        self.service.catalogue_request.assert_not_called()

    def test_failed_online_check_is_visible(self):
        self.service.catalogue_request.side_effect=OSError('offline')
        self.service.check_catalogue()
        self.assertEqual(self.service.catalogue_check['status'],'failed')
        self.assertTrue(self.service.catalogue_check['errors'])
