"""Bounded, non-personal sync diagnostics for the phone's support UI."""
from datetime import datetime, timezone
import threading

STEPS = {'start', 'account_recovery', 'cloud_discovery', 'local_setup', 'transfer', 'account_backup', 'complete'}
CODES = {'authorization', 'setup_required', 'rate_limit', 'storage_full', 'unavailable',
         'missing', 'invalid_cursor', 'request', 'legacy_recovery', 'validation', 'unexpected'}
ERROR_TYPES = {'ValidationError', 'InvalidTag', 'JSONDecodeError', 'IntegrityError', 'OperationalError',
               'SyncError', 'GoogleConnectionError', 'AuthorizedRequestError', 'ValueError', 'KeyError',
               'TypeError', 'RuntimeError', 'TimeoutError'}


class AndroidSyncDiagnostics:
    def __init__(self):
        self.lock = threading.RLock()
        self.events = []
        self.stage = 'start'

    def step(self, stage):
        if stage not in STEPS:
            return
        with self.lock:
            self.stage = stage
            self._append('completed' if stage == 'complete' else 'started', None)

    def _append(self, outcome, code):
        self.events.append({'time': datetime.now(timezone.utc).isoformat(), 'step': self.stage,
                            'outcome': outcome, 'code': code})
        self.events = self.events[-20:]

    def fail(self, error):
        with self.lock:
            code = getattr(error, 'kind', None)
            if code not in CODES:
                code = 'legacy_recovery' if str(error).startswith('Your older encrypted tracker') else (
                    'validation' if isinstance(error, ValueError) else 'unexpected')
            self._append('failed', code)
            return code

    def report(self, google, sync):
        with self.lock:
            events = list(self.events)
        status = sync.status() if sync else {}
        personal = getattr(sync, 'personal', None)
        personal_status = personal.status() if personal else {}
        return {'format': 1, 'client': 'android-full-workspace', 'account_connected': bool(google.status()['connected']),
                'personal_sync': {'enabled': bool(personal_status.get('enabled')), 'pending_uploads': personal_status.get('pending_uploads', 0),
                    'conflicts': personal_status.get('conflicts', 0), 'waiting_for_applications': personal_status.get('waiting_for_applications', 0),
                    'error': bool(personal_status.get('error')), 'last_success': personal_status.get('last_success')},
                'initialized': bool(status.get('initialized')), 'recovery_required': bool(status.get('recovery_required')),
                'pending_uploads': status.get('pending_uploads', 0), 'pending_downloads': status.get('pending_downloads', 0),
                'sync_error': bool(status.get('error')), 'sync_error_code': getattr(sync, 'failure_kind', None) if getattr(sync, 'failure_kind', None) in CODES else None,
                'sync_error_type': getattr(sync, 'failure_type', None) if status.get('error') and getattr(sync, 'failure_type', None) in ERROR_TYPES else None,
                'last_success': status.get('last_success'), 'provider': dict(getattr(google, 'last_request', {})), 'events': events}
