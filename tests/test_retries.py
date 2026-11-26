"""Störungsfolgen ohne Netzverkehr und ohne echte Wartezeiten prüfen."""
import email.utils
import http.client
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'worker'))
from retries import retry_delay, retry_plan, transient_error
from service import Service


class RetryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name)
        self.service = Service(self.base / 'daten', start=False)
        self.root = self.service.add_root(self.temp.name, 'Prüfarchiv')
        self.batch = self.service.create_batch('Störungsprüfung')
        plan = self.service.plan_url('https://example.org/model.gguf', 'Prüfmodell')
        self.job = self.service.queue_plan(plan, self.root['id'], self.batch['id'])['job']

    def tearDown(self):
        self.service.close()
        self.temp.cleanup()

    def fail(self, error):
        self.service.store.patch('jobs', self.job['id'], status='running')
        with patch('service.Transfer.receive', side_effect=error), patch('service.time.time', return_value=1000):
            self.service.execute(self.job['id'])
        return self.service.store.get('jobs', self.job['id'])

    def test_intervals_grow_until_one_hour_and_stay_capped(self):
        self.assertEqual([retry_delay(i) for i in range(1, 12)], [15,30,60,120,240,480,960,1920,3600,3600,3600])
        self.assertEqual(retry_delay(100000), 3600)

    def test_provider_delay_accepts_seconds_or_date_but_never_exceeds_hour(self):
        self.assertEqual(retry_delay(1, '90'), 90)
        self.assertEqual(retry_delay(1, '90000'), 3600)
        self.assertEqual(retry_delay(1, email.utils.formatdate(1120, usegmt=True), now=1000), 120)
        self.assertEqual(retry_delay(1, 'ungültig'), 15)

    def test_network_and_provider_errors_retry_but_access_and_checksum_do_not(self):
        for error in [TimeoutError(), ConnectionResetError(), http.client.IncompleteRead(b'teil'), urllib.error.HTTPError('https://example.org',429,'Limit',{},None), urllib.error.HTTPError('https://example.org',503,'Störung',{},None)]:
            self.assertTrue(transient_error(error))
        for error in [ValueError('Prüfsumme'),FileExistsError(),urllib.error.HTTPError('https://example.org',403,'Zugang',{},None)]:
            self.assertFalse(transient_error(error))

    def test_maximum_counts_initial_start_and_stops_exactly(self):
        self.service.save_settings(max_attempts=3)
        first = self.fail(TimeoutError('Netzstörung'))
        self.assertEqual((first['status'],first['attempt'],first['retry_at']), ('retry',1,1015))
        second = self.fail(TimeoutError('Netzstörung'))
        self.assertEqual((second['status'],second['attempt'],second['retry_at']), ('retry',2,1030))
        last = self.fail(TimeoutError('Netzstörung'))
        self.assertEqual((last['status'],last['attempt'],last['retry_at'],last['attempts_total']), ('failed',3,0,3))

    def test_single_attempt_disables_automatic_repetition(self):
        self.service.save_settings(max_attempts=1)
        self.assertEqual(self.fail(TimeoutError())['status'], 'failed')

    def test_checksum_failure_never_retries(self):
        self.assertEqual(self.fail(ValueError('Prüfsumme stimmt nicht'))['status'], 'failed')

    def test_conflict_is_permanent(self):
        self.assertEqual(self.fail(FileExistsError('Vorhandene Datei'))['status'], 'failed')

    def test_pause_during_failure_has_priority(self):
        def stop(*args):
            self.service.job_action(self.job['id'], 'pause')
            raise TimeoutError('Netzstörung')
        self.assertEqual(self.fail(stop)['status'], 'paused')

    def test_cancel_during_failure_has_priority(self):
        def stop(*args):
            self.service.job_action(self.job['id'], 'cancel')
            raise TimeoutError('Netzstörung')
        self.assertEqual(self.fail(stop)['status'], 'canceled')

    def test_restart_preserves_settings_counter_and_scheduled_time(self):
        self.service.save_settings(parallel=3, bandwidth=2.5, max_attempts=12)
        self.service.save_translation_settings(enabled=False, url='https://leitstelle.example/v1', model='internes-modell')
        self.service.set_catalogue_preferences(enabled=False)
        before = self.fail(TimeoutError('Netzstörung'))
        self.service.close()
        self.service = Service(self.base / 'daten', start=False)
        snapshot = self.service.snapshot()
        self.assertEqual(snapshot['settings']['max_attempts'],12)
        self.assertEqual(snapshot['settings']['parallel'],3)
        self.assertEqual(snapshot['settings']['bandwidth'],2.5)
        self.assertFalse(snapshot['catalogue']['auto_enabled'])
        self.assertEqual(snapshot['translation']['model'],'internes-modell')
        after = snapshot['jobs'][0]
        for key in ['status','attempt','retry_at','attempts_total']:
            self.assertEqual(after[key],before[key])

    def test_partial_setting_change_preserves_other_confirmed_settings(self):
        self.service.save_settings(parallel=4, bandwidth=3.5, max_attempts=12)
        self.service.save_settings(max_attempts=20)
        settings = self.service.snapshot()['settings']
        self.assertEqual((settings['parallel'],settings['bandwidth'],settings['max_attempts']), (4,3.5,20))

    def test_legacy_repeat_limit_keeps_its_original_meaning(self):
        self.service.store.put('settings', {'id':'main','parallel':3,'bandwidth':2,'retries':8})
        self.assertEqual(self.service.snapshot()['settings']['max_attempts'],9)
        self.service.save_settings(bandwidth=4)
        self.assertEqual(self.service.snapshot()['settings']['max_attempts'],9)

    def test_manual_resume_starts_new_series_without_losing_total(self):
        self.service.save_settings(max_attempts=1)
        self.fail(TimeoutError())
        self.service.job_action(self.job['id'], 'resume')
        job = self.service.store.get('jobs',self.job['id'])
        self.assertEqual((job['attempt'],job['retry_at'],job['attempts_total']), (0,0,1))

    def test_scheduler_waits_until_deadline_and_honors_lowered_limit(self):
        self.fail(TimeoutError())
        with patch.object(self.service.stop,'wait',side_effect=[False,True]), patch('service.time.time',return_value=1001), patch.object(self.service.executor,'submit') as submit:
            self.service.schedule()
            submit.assert_not_called()
        self.service.save_settings(max_attempts=1)
        with patch.object(self.service.stop,'wait',side_effect=[False,True]), patch('service.time.time',return_value=1016), patch.object(self.service.executor,'submit') as submit:
            self.service.schedule()
            submit.assert_not_called()
        self.assertEqual(self.service.store.get('jobs',self.job['id'])['status'],'failed')

    def test_scheduler_restarts_due_retry(self):
        self.fail(TimeoutError())
        with patch.object(self.service.stop,'wait',side_effect=[False,True]), patch('service.time.time',return_value=1016), patch.object(self.service.executor,'submit') as submit:
            self.service.schedule()
            submit.assert_called_once()
        self.assertEqual(self.service.store.get('jobs',self.job['id'])['status'],'running')

    def test_long_plan_groups_one_hour_intervals_without_unbounded_output(self):
        plan = retry_plan({'status':'retry','attempt':12,'retry_at':2000},{'max_attempts':101},now=1000)
        self.assertEqual(len(plan['steps']),9)
        self.assertEqual(plan['steps'][-1],{'first':9,'last':100,'seconds':3600})
        self.assertEqual(plan['remaining_seconds'],1000)
