"""Bestätigte Einstellungen über zwei Starts des gebündelten Prozesses prüfen."""
import argparse
import json
import subprocess
import tempfile


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('binary')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='modelllager-einstellungen-') as folder:
        def call(method, **params):
            payload = {'id': 1, 'method': method, 'params': params}
            result = subprocess.run([args.binary, '--data-dir', folder], input=json.dumps(payload)+'\n',
                                    capture_output=True, text=True, timeout=20, check=True)
            response = json.loads(result.stdout)
            assert 'error' not in response, response.get('error')
            return response['result']
        call('save_settings', parallel=3, bandwidth=1.5, max_attempts=12)
        state = call('snapshot')
        assert state['settings']['parallel'] == 3
        assert state['settings']['bandwidth'] == 1.5
        assert state['settings']['max_attempts'] == 12
        assert state['retry_policy']['steps'][-1]['seconds'] == 3600
        call('save_settings', max_attempts=1)
        state = call('snapshot')
        assert state['settings']['parallel'] == 3
        assert state['settings']['bandwidth'] == 1.5
        assert state['retry_policy']['steps'] == []
        print('Gebündelter Prozess: Einstellungen und Wiederaufnahmeplan über Neustarts erhalten; Teiländerung bewahrt übrige Werte.')


if __name__ == '__main__':
    main()
