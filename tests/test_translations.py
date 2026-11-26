"""Optionaler Textdienst darf weder Namen, Code noch Originale verändern."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock
sys.path.insert(0,str(Path(__file__).resolve().parents[1] / 'worker'))
from service import Service
from translations import description_segments, restore_translation, NoTranslationRedirect

ORIGINAL='''---
license: apache-2.0
model_name: Qwen3-4B
---
# Qwen3-4B
This model is designed for local text with Qwen3-4B and `model.generate()` at https://example.org/model using 4GB.

```python
model_name = "Qwen3-4B"
print("This model is only code")
```
## License
This model is available for use under the original conditions.
### Commercial terms
The model is subject to these conditions.
## Description
This model supports the local generation of text.

Das ist eine deutsche Beschreibung und sie wird nicht übersetzt.
'''


class TranslationTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.service=Service(self.temp.name,start=False)
        self.service.save_translation_settings(True,'https://leitstelle.invalid/v1','internes-modell',token='geschützter-testzugang')
        self.service.translation_service_models=Mock(return_value={'available':True,'models':[{'id':'internes-modell'}]})
        self.document={'id':'beschreibung','repo':'quelle/Qwen3-4B','revision':'a'*40,'original':ORIGINAL,'segments':description_segments(ORIGINAL,['Qwen3-4B'])}
        self.service.store.put('descriptions',self.document)
        self.service.translate_batch=Mock(side_effect=lambda texts,*args:[text.replace('This model','Dieses Modell').replace('The model','Das Modell') for text in texts])

    def tearDown(self):
        self.service.close();self.temp.cleanup()

    def test_only_english_prose_is_sent_in_batches(self):
        result=self.service.translate_description('beschreibung')
        sent=' '.join(self.service.translate_batch.call_args.args[0])
        for protected in ('Qwen3-4B','model.generate','https://example.org','4GB','license:','print(','Das ist','original conditions','Commercial'):
            with self.subTest(protected=protected):self.assertNotIn(protected,sent)
        self.assertEqual(result['original'],ORIGINAL)
        translated=''.join(segment['translated'] or segment['original'] for segment in result['segments'])
        self.assertIn('Qwen3-4B',translated);self.assertIn('model.generate()',translated);self.assertIn('4GB',translated)
        self.assertIn('Dieses Modell',translated)

    def test_raw_document_reassembles_exactly(self):
        self.assertEqual(''.join(segment['original'] for segment in description_segments(ORIGINAL,['Qwen3-4B'])),ORIGINAL)

    def test_changed_placeholders_are_rejected(self):
        segment=next(segment for segment in self.document['segments'] if segment['translate'])
        with self.assertRaises(ValueError):restore_translation(segment,'Nur eine unvollständige Antwort')
        with self.assertRaises(ValueError):restore_translation(segment,segment['masked']+' {p999}')

    def test_translation_outage_does_not_affect_snapshot_or_cached_original(self):
        self.service.translation_service_models.return_value={'available':False,'models':[],'message':'Dienst nicht erreichbar'}
        with self.assertRaises(ValueError):self.service.translate_description('beschreibung')
        self.assertEqual(self.service.description_state('beschreibung')['document']['original'],ORIGINAL)
        self.assertIn('models',self.service.snapshot())

    def test_disabled_service_never_sends_text(self):
        self.service.save_translation_settings(False,'https://leitstelle.invalid/v1','internes-modell')
        with self.assertRaises(ValueError):self.service.translate_description('beschreibung')
        self.service.translate_batch.assert_not_called()

    def test_model_must_be_offered_internally(self):
        self.service.translation_service_models.return_value={'available':True,'models':[]}
        with self.assertRaises(ValueError):self.service.translate_description('beschreibung')
        self.service.translate_batch.assert_not_called()

    def test_manual_correction_requires_final_replace_confirmation(self):
        result=self.service.translate_description('beschreibung')
        segment=next(segment for segment in result['segments'] if segment['translate'])
        corrected=segment['translated']+' Manuell geprüft.'
        self.service.save_description_correction('beschreibung',segment['key'],corrected)
        self.service.translate_batch.reset_mock()
        with self.assertRaises(ValueError):self.service.translate_description('beschreibung',force=True)
        self.service.translate_batch.assert_not_called()
        self.assertTrue(self.service.store.count('translation_history'))
        self.assertEqual(self.service.store.get('descriptions','beschreibung')['original'],ORIGINAL)

    def test_manual_correction_cannot_remove_protected_names(self):
        segment=next(segment for segment in self.document['segments'] if segment['translate'])
        with self.assertRaises(ValueError):self.service.save_description_correction('beschreibung',segment['key'],'Name entfernt')

    def test_technical_segment_is_not_an_editable_translation_field(self):
        segment=next(segment for segment in self.document['segments'] if not segment['translate'])
        with self.assertRaises(ValueError):self.service.save_description_correction('beschreibung',segment['key'],'Geändert')

    def test_application_key_is_not_in_persistent_settings_or_snapshot(self):
        self.assertNotIn('geschützter-testzugang',json.dumps(self.service.translation_snapshot(),ensure_ascii=False))
        self.assertNotIn('geschützter-testzugang',json.dumps(self.service.store.all('translation_settings'),ensure_ascii=False))

    def test_service_status_handles_unavailability(self):
        from translations import Translations
        self.service.translation_open=Mock(side_effect=OSError('offline'))
        result=Translations.translation_service_models(self.service)
        self.assertFalse(result['available']);self.assertIn('nutzbar',result['message'])

    def test_credentials_are_never_forwarded_to_redirects(self):
        self.assertIsNone(NoTranslationRedirect().redirect_request(None,None,302,'','', 'https://example.org'))

    def test_plain_network_address_is_not_accepted(self):
        with self.assertRaises(ValueError):self.service.save_translation_settings(True,'http://example.org/v1','modell')

    def test_metadata_tables_and_nested_fences_are_protected(self):
        text='''\ufeff---
description: This model is metadata.
---
````python
```
This model is still code.
````
  | This model | is metadata |
The model is available for local text.
'''
        segments=description_segments(text)
        translated=''.join(segment['original'] for segment in segments if segment['translate'])
        self.assertNotIn('metadata',translated);self.assertNotIn('still code',translated)
        self.assertIn('available for local',translated)
