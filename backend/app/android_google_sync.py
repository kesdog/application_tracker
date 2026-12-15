"""Android Google authorization and encrypted compact-sync adapters.

Tokens stay in memory and never cross the WebView bridge. The native host owns
the consent UI and Android Keystore; the existing sync engine owns reconciliation.
"""
import json
import threading
import time

import httpx

from app.authorized_api import classify_response
from app.google_connection import GoogleConnectionError
from app.sync.drive import DriveTransport


class AndroidSecretStore:
    def __init__(self, native):
        self.native = native

    def get(self, reference):
        try:
            value = self.native.get(str(reference))
            return json.loads(str(value)) if value is not None else None
        except Exception:
            raise GoogleConnectionError('Android secure storage is unavailable. Unlock the device and try again.') from None

    def put(self, reference, value):
        try:
            self.native.put(str(reference), json.dumps(value, separators=(',', ':')))
        except Exception:
            raise GoogleConnectionError('Android secure storage is unavailable. Unlock the device and try again.') from None

    def delete(self, reference):
        if reference:
            try:
                self.native.delete(str(reference))
            except Exception:
                raise GoogleConnectionError('Android secure storage is unavailable. Unlock the device and try again.') from None


class AndroidGoogleDrive:
    """Use short-lived Android-authorized tokens with Drive's existing transport."""
    def __init__(self, native, *, transport=None, secrets_store=None):
        self.native, self.transport, self.secrets = native, transport, secrets_store
        self.lock = threading.RLock()
        self.subject = self.email = self.token = None
        self.expires = 0.0
        self.next_restore = 0.0
        self.drive = DriveTransport(self)

    def connect(self, interactive=True):
        with self.lock:
            try:
                token = str(self.native.authorize(interactive))
                if not token:
                    raise ValueError
                with httpx.Client(transport=self.transport, timeout=15, follow_redirects=False) as client:
                    response = client.get('https://openidconnect.googleapis.com/v1/userinfo', headers={'Authorization': 'Bearer ' + token})
                    response.raise_for_status()
                    identity = response.json()
                subject, email = identity.get('sub'), identity.get('email')
                if not isinstance(subject, str) or not subject or not isinstance(email, str) or not email:
                    raise ValueError
                saved = self.secrets.get('android-google-account') if self.secrets else None
                expected = self.subject or (saved or {}).get('subject')
                if expected and expected != subject:
                    raise ValueError('The selected Google account changed. Disconnect before switching accounts.')
                if self.secrets:
                    self.secrets.put('android-google-account', {'subject': subject, 'email': email})
                self.token, self.subject, self.email = token, subject, email
                self.expires = time.monotonic() + 40 * 60
            except ValueError:
                raise
            except Exception:
                raise ValueError('Google authorization failed or was cancelled. Check your connection and try again.') from None
            return self.status()

    def restore(self):
        """Try previously granted access without opening a consent screen."""
        with self.lock:
            if (self.subject and self.token) or not self.secrets or not self.secrets.get('android-google-account'):
                return self.status()
            try:
                return self.connect(False)
            except Exception:
                return self.status()

    def status(self):
        with self.lock:
            return {'connected': bool(self.subject and self.token), 'email': self.email}

    def ready(self):
        """Restore an existing grant silently, at most once per minute."""
        with self.lock:
            if self.subject and self.token:
                return True
            if time.monotonic() < self.next_restore:
                return False
            self.next_restore = time.monotonic() + 60
            return bool(self.restore()['connected'])

    def discover(self):
        """Report possible existing encrypted state without exposing its contents."""
        self.identity()
        return {'has_data': bool(self.drive.list_files())}

    def disconnect(self):
        with self.lock:
            if self.secrets:
                self.secrets.delete('android-google-account')
            self.subject = self.email = self.token = None
            self.expires = 0

    def identity(self):
        with self.lock:
            if not self.subject:
                raise ValueError('Connect Google Drive before syncing.')
            return self.subject

    def api(self, capability, method, path, **kwargs):
        if capability != 'drive' or not path.startswith(('drive/v3/', 'upload/drive/v3/')) or '..' in path:
            raise ValueError('Unsupported Google API request')
        with self.lock:
            self.identity()
            if time.monotonic() >= self.expires:
                self.connect(False)
            headers = dict(kwargs.pop('headers', {}))
            headers['Authorization'] = 'Bearer ' + self.token
            try:
                with httpx.Client(transport=self.transport, timeout=30, follow_redirects=False) as client:
                    response = client.request(method, 'https://www.googleapis.com/' + path, headers=headers, **kwargs)
            except httpx.HTTPError:
                raise ValueError('Google Drive could not be reached. Local changes remain saved.') from None
            if not response.is_success:
                error = classify_response(response)
                if error.kind == 'authorization':
                    try:
                        self.native.clearToken(self.token)
                    except Exception:
                        pass  # Keep the fixed reconnect message even if Google Play is unavailable.
                    self.token, self.expires = None, 0
                    raise GoogleConnectionError('Google authorization expired or was revoked. Reconnect Google in Settings.') from None
                raise error
            return response

    # SyncEngine consumes DriveTransport's protocol, including its identity.
    def __getattr__(self, name):
        return getattr(self.drive, name)
