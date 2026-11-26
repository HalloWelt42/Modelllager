"""Dauerhafter Wiederaufnahmeplan mit begrenzten Wartezeiten."""
import email.utils
import http.client
import time
import urllib.error


def attempt_limit(settings):
    return max(1, min(101, int(settings.get('max_attempts', settings.get('retries', 5) + 1))))


def retry_delay(failures, retry_after=None, now=None):
    delay = min(3600, 15 * 2 ** min(8, max(0, int(failures) - 1)))
    if retry_after:
        try:
            requested = float(retry_after)
        except (ValueError, TypeError):
            try:
                requested = email.utils.parsedate_to_datetime(retry_after).timestamp() - (time.time() if now is None else now)
            except (ValueError, TypeError, OverflowError):
                requested = 0
        delay = min(3600, max(delay, requested))
    return delay


def transient_error(error):
    if isinstance(error, (ValueError, FileExistsError, PermissionError)):
        return False
    if isinstance(error, urllib.error.HTTPError):
        return error.code in (408, 425, 429) or 500 <= error.code <= 599
    return isinstance(error, (OSError, urllib.error.URLError, http.client.IncompleteRead, http.client.RemoteDisconnected))


def retry_plan(job, settings, now=None):
    maximum = attempt_limit(settings)
    steps = []
    for failure in range(1, maximum):
        seconds = retry_delay(failure)
        if steps and steps[-1]['seconds'] == seconds:
            steps[-1]['last'] = failure
        else:
            steps.append({'first': failure, 'last': failure, 'seconds': seconds})
    next_at = job.get('retry_at', 0) if job.get('status') in ('retry', 'waiting') else 0
    return {'max_attempts': maximum, 'failures': job.get('attempt', 0),
            'started': job.get('attempts_total', job.get('attempt', 0)), 'steps': steps,
            'next_at': next_at, 'remaining_seconds': max(0, next_at - (time.time() if now is None else now)),
            'exhausted': job.get('status') == 'failed' and job.get('attempt', 0) >= maximum}
