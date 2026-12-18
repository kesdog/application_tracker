"""Narrow Drive adapter. No domain service imports or shared mutable manifest."""
import json
import secrets

from sqlalchemy.orm import Session

from app.google_connection import GoogleConnectionError, SCOPES
from app.models import ExternalConnection

PREFIX = 'tracker-sync-v1-'
ACCOUNT_RECOVERY = 'tracker-account-recovery-v1.json'


class DriveTransport:
    def __init__(self, connection, *, prefix=PREFIX, protocol='tracker-sync-v1', identity=None):
        self.connection = connection
        self.prefix, self.protocol = prefix, protocol
        self._identity = identity

    def scoped(self, *, prefix, protocol):
        return DriveTransport(self.connection, prefix=prefix, protocol=protocol, identity=self.identity)

    def identity(self):
        if self._identity is not None:
            return self._identity()
        with Session(self.connection.engine) as session:
            account = session.get(ExternalConnection, 1)
            if not account or account.status not in {'CONNECTED', 'PARTIAL'} or SCOPES['drive'] not in account.scopes or not account.subject:
                raise GoogleConnectionError('Connect Google with Drive app data permission before syncing')
            return account.subject

    def account_recovery(self):
        """Account-authorized recovery; this deliberately trusts Google account access."""
        values = set()
        token = None
        while True:
            params = {'spaces': 'appDataFolder', 'q': f"trashed=false and name='{ACCOUNT_RECOVERY}'",
                      'fields': 'nextPageToken,files(id,name)', 'pageSize': 1000}
            if token:
                params['pageToken'] = token
            page = self.connection.api('drive', 'GET', 'drive/v3/files', params=params).json()
            for item in page.get('files', []):
                if item.get('name') != ACCOUNT_RECOVERY:
                    continue
                data = json.loads(self.download(item['id']))
                recovery = data.get('recovery')
                if not isinstance(recovery, str) or not recovery.startswith('ats1.') or len(recovery) > 150:
                    raise ValueError('Saved account recovery is invalid.')
                values.add(recovery)
            token = page.get('nextPageToken')
            if not token:
                break
        if len(values) > 1:
            raise ValueError('Multiple tracker workspaces are linked to this account. Keep your existing devices available.')
        return next(iter(values), None)

    def save_account_recovery(self, recovery):
        saved = self.account_recovery()
        if saved:
            if saved != recovery:
                raise ValueError('This Google account is already linked to another tracker workspace.')
            return
        boundary = 'account-' + secrets.token_hex(16)
        metadata = json.dumps({'name': ACCOUNT_RECOVERY, 'parents': ['appDataFolder']}).encode()
        value = json.dumps({'recovery': recovery}).encode()
        body = (f'--{boundary}\r\nContent-Type: application/json\r\n\r\n'.encode() + metadata
                + f'\r\n--{boundary}\r\nContent-Type: application/json\r\n\r\n'.encode() + value
                + f'\r\n--{boundary}--\r\n'.encode())
        self.connection.api('drive', 'POST', 'upload/drive/v3/files', params={'uploadType': 'multipart'},
            content=body, headers={'Content-Type': 'multipart/related; boundary=' + boundary})

    def start_cursor(self):
        return self.connection.api('drive', 'GET', 'drive/v3/changes/startPageToken').json()['startPageToken']

    def list_files(self):
        token = None
        files = []
        while True:
            params = {'spaces': 'appDataFolder', 'q': 'trashed=false', 'pageSize': 1000,
                      'fields': 'nextPageToken,files(id,name,size,quotaBytesUsed,appProperties)'}
            if token:
                params['pageToken'] = token
            page = self.connection.api('drive', 'GET', 'drive/v3/files', params=params).json()
            files.extend(item for item in page.get('files', []) if item.get('name', '').startswith(self.prefix))
            token = page.get('nextPageToken')
            if not token:
                return files

    def changes(self, cursor):
        page = self.connection.api('drive', 'GET', 'drive/v3/changes', params={
            'pageToken': cursor, 'spaces': 'appDataFolder', 'pageSize': 1000,
            'fields': 'nextPageToken,newStartPageToken,changes(fileId,removed,file(id,name,size,quotaBytesUsed))'}).json()
        files = [item['file'] for item in page.get('changes', []) if not item.get('removed') and item.get('file', {}).get('name', '').startswith(self.prefix)]
        removed = [item['fileId'] for item in page.get('changes', []) if item.get('removed')]
        return files, removed, page.get('nextPageToken') or page.get('newStartPageToken'), bool(page.get('nextPageToken'))

    def download(self, file_id):
        response = self.connection.api('drive', 'GET', f'drive/v3/files/{file_id}', params={'alt': 'media'})
        return response.content

    def upload_immutable(self, batch_id, value):
        # A retry reuses the persisted batch ID; duplicate Drive names are safe.
        # The inbox checks the authenticated internal ID/content, never its name.
        boundary = 'sync-' + secrets.token_hex(16)
        metadata = json.dumps({'name': self.prefix + batch_id, 'parents': ['appDataFolder'],
                               'appProperties': {'protocol': self.protocol}}).encode()
        body = (f'--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n'.encode() + metadata
                + f'\r\n--{boundary}\r\nContent-Type: application/octet-stream\r\n\r\n'.encode() + value
                + f'\r\n--{boundary}--\r\n'.encode())
        return self.connection.api('drive', 'POST', 'upload/drive/v3/files', params={'uploadType': 'multipart', 'fields': 'id'},
            content=body, headers={'Content-Type': 'multipart/related; boundary=' + boundary}).json()['id']

    def remove_probe(self, file_id, workspace_id, key, batch_id):
        """Delete only an authenticated empty probe, never a workspace journal."""
        from app.sync.crypto import open_envelope
        batch = open_envelope(self.download(file_id), key, workspace_id)
        if batch.kind != 'ack' or batch.mutations or str(batch.batch_id) != batch_id:
            raise ValueError('Refusing to remove a file that is not the expected disposable probe.')
        metadata = self.connection.api('drive', 'GET', f'drive/v3/files/{file_id}', params={'fields': 'name'}).json()
        if metadata.get('name') != self.prefix + batch_id:
            raise ValueError('Probe metadata changed; preserve this file for review.')
        self.connection.api('drive', 'DELETE', f'drive/v3/files/{file_id}')
