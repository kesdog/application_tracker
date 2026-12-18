import json
from datetime import date

import httpx
import pytest

from app.android_google_sync import AndroidGoogleDrive, AndroidSecretStore
from app.authorized_api import AuthorizedRequestError
from app.google_connection import GoogleConnectionError
from app.database import create_database, migrate_database
from app.models import Application
from app.sync.engine import SyncEngine
from sqlalchemy.orm import Session


class NativeGoogle:
    def __init__(self):
        self.tokens = ['first-token']
        self.calls = []
        self.cleared = []

    def authorize(self, interactive):
        self.calls.append(interactive)
        return self.tokens.pop(0)

    def clearToken(self, token):
        self.cleared.append(token)


class NativeStore:
    def __init__(self):
        self.values = {}

    def get(self, reference):
        return self.values.get(reference)

    def put(self, reference, value):
        self.values[reference] = value

    def delete(self, reference):
        self.values.pop(reference, None)


def test_android_secret_store_roundtrips_values():
    store = AndroidSecretStore(NativeStore())
    assert store.get('sync') is None
    store.put('sync', {'key': 'example'})
    assert store.get('sync') == {'key': 'example'}
    store.delete('sync')
    assert store.get('sync') is None


def test_native_authorization_and_drive_requests_never_expose_tokens():
    native = NativeGoogle()
    requests = []

    def serve(request):
        requests.append(request)
        assert request.headers['authorization'] == 'Bearer first-token'
        if request.url.host == 'openidconnect.googleapis.com':
            return httpx.Response(200, json={'sub': 'subject-1', 'email': 'one@example.test'})
        return httpx.Response(200, json={'files': []})

    drive = AndroidGoogleDrive(native, transport=httpx.MockTransport(serve))
    assert drive.status() == {'connected': False, 'email': None}
    assert drive.connect() == {'connected': True, 'email': 'one@example.test'}
    assert drive.identity() == 'subject-1'
    assert drive.list_files() == []
    assert drive.discover() == {'has_data': False}
    assert len(requests) == 3 and native.calls == [True]
    assert 'first-token' not in json.dumps(drive.status())
    drive.disconnect()
    with pytest.raises(ValueError, match='Connect Google'):
        drive.identity()


def test_refresh_rejects_changed_google_account_before_drive_write():
    native = NativeGoogle()
    native.tokens.append('other-token')
    paths = []

    def serve(request):
        paths.append(request.url.path)
        return httpx.Response(200, json={'sub': 'other' if 'other-token' in request.headers['authorization'] else 'first', 'email': 'user@example.test'})

    drive = AndroidGoogleDrive(native, transport=httpx.MockTransport(serve))
    drive.connect()
    drive.expires = 0
    with pytest.raises(ValueError, match='account changed'):
        drive.upload_immutable('test', b'payload')
    assert native.calls == [True, False]
    assert paths == ['/v1/userinfo', '/v1/userinfo']


def test_extra_channels_use_native_identity_without_a_desktop_account_database():
    native = NativeGoogle()
    def serve(request):
        if request.url.host.startswith('openid'):
            return httpx.Response(200, json={'sub': 'native-subject', 'email': 'one@example.test'})
        return httpx.Response(200, json={'files': []})
    drive = AndroidGoogleDrive(native, transport=httpx.MockTransport(serve))
    drive.connect()
    for prefix in ('tracker-personal-v2-', 'tracker-letters-v1-'):
        channel = drive.scoped(prefix=prefix, protocol=prefix.rstrip('-'))
        assert channel.identity() == 'native-subject'
        assert channel.list_files() == []
    drive.disconnect()
    with pytest.raises(ValueError, match='Connect Google'):
        channel.identity()


def test_full_workspace_attaches_automatic_cv_and_letter_channels(tmp_path):
    from fastapi.testclient import TestClient
    from app.config import Settings
    from app.main import create_app
    native = NativeGoogle()
    drive = AndroidGoogleDrive(native, transport=httpx.MockTransport(lambda request:
        httpx.Response(200, json={'sub': 'native-subject', 'email': 'one@example.test'})))
    drive.connect()
    store = AndroidSecretStore(NativeStore())
    app = create_app(Settings(app_data_dir=tmp_path, _env_file=None), sync_transport=drive,
        sync_store=store, google_store=store, sync_background=False)
    with TestClient(app):
        assert app.state.sync.letters is not None
        app.state.sync.initialize('Android')
        assert app.state.sync.personal.status()['enabled'] is True
        assert app.state.sync.letters.compact.transport.scoped(prefix='tracker-letters-v1-', protocol='tracker-letters-v1').identity() == 'native-subject'


def test_drive_error_does_not_repeat_a_write():
    native = NativeGoogle()
    requests = []

    def serve(request):
        requests.append(request)
        return httpx.Response(200, json={'sub': 'same', 'email': 'user@example.test'}) if request.url.host.startswith('openid') else httpx.Response(503)

    drive = AndroidGoogleDrive(native, transport=httpx.MockTransport(serve))
    drive.connect()
    with pytest.raises(AuthorizedRequestError):
        drive.upload_immutable('test', b'payload')
    assert [r.method for r in requests] == ['GET', 'POST']


def test_restart_restores_only_previously_authorized_account_without_a_prompt():
    store = AndroidSecretStore(NativeStore())
    native = NativeGoogle()
    native.tokens.append('second-token')
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json={'sub': 'first', 'email': 'one@example.test'}))
    original = AndroidGoogleDrive(native, transport=transport, secrets_store=store)
    original.connect()
    reopened = AndroidGoogleDrive(native, transport=transport, secrets_store=store)
    assert reopened.restore() == {'connected': True, 'email': 'one@example.test'}
    assert native.calls == [True, False]
    reopened.disconnect()
    assert store.get('android-google-account') is None


def test_restart_does_not_accept_a_different_account_silently():
    store = AndroidSecretStore(NativeStore())
    store.put('android-google-account', {'subject': 'original', 'email': 'one@example.test'})
    native = NativeGoogle()
    drive = AndroidGoogleDrive(native, secrets_store=store, transport=httpx.MockTransport(
        lambda request: httpx.Response(200, json={'sub': 'different', 'email': 'other@example.test'})))
    assert drive.restore() == {'connected': False, 'email': None}
    assert store.get('android-google-account')['subject'] == 'original'
    assert native.calls == [False]


def test_revoked_access_is_marked_disconnected_and_can_restore_silently():
    native = NativeGoogle()
    native.tokens.append('renewed-token')
    store = AndroidSecretStore(NativeStore())
    requests = []

    def serve(request):
        requests.append(request)
        if request.url.host.startswith('openid'):
            return httpx.Response(200, json={'sub': 'first', 'email': 'one@example.test'})
        return httpx.Response(401)

    drive = AndroidGoogleDrive(native, secrets_store=store, transport=httpx.MockTransport(serve))
    drive.connect()
    with pytest.raises(GoogleConnectionError, match='Reconnect Google') as failure:
        drive.list_files()
    assert 'Google Drive: HTTP 401' in str(failure.value)
    assert drive.status()['connected'] is False
    assert native.cleared == ['first-token']
    assert drive.restore()['connected'] is True
    assert native.calls == [True, False]
    assert len(requests) == 3


def test_two_android_adapters_exchange_encrypted_records(tmp_path):
    from io import BytesIO
    from fastapi import UploadFile
    from app.documents import save_general_resume, general_resume
    from app.models import GeneralSettings
    from app.followup_templates import current_settings
    from app.sync.personal import PersonalSync
    from app.sync.letter_sync import LetterSync
    files = []

    def serve(request):
        path = request.url.path
        if request.url.host.startswith('openid'):
            return httpx.Response(200, json={'sub': 'same-account', 'email': 'user@example.test'})
        if path.endswith('/startPageToken'):
            return httpx.Response(200, json={'startPageToken': str(len(files))})
        if path == '/drive/v3/files':
            return httpx.Response(200, json={'files': [item['metadata'] for item in files]})
        if path == '/drive/v3/changes':
            items = files[int(request.url.params['pageToken']):]
            return httpx.Response(200, json={'changes': [{'file': item['metadata']} for item in items], 'newStartPageToken': str(len(files))})
        if path.startswith('/drive/v3/files/'):
            file_id = path.rsplit('/', 1)[-1]
            return httpx.Response(200, content=next(item['data'] for item in files if item['metadata']['id'] == file_id))
        if path == '/upload/drive/v3/files':
            boundary = request.headers['content-type'].split('boundary=', 1)[1].encode()
            parts = request.content.split(b'--' + boundary)
            metadata = json.loads(parts[1].split(b'\r\n\r\n', 1)[1])
            content = parts[2].split(b'\r\n\r\n', 1)[1].removesuffix(b'\r\n')
            file_id = str(len(files) + 1)
            files.append({'metadata': {'id': file_id, 'name': metadata['name'], 'size': str(len(content))}, 'data': content})
            return httpx.Response(200, json={'id': file_id})
        raise AssertionError(path)

    engines, clients = [], []
    try:
        for label in ('desktop', 'phone'):
            engine = create_database(tmp_path / label)
            migrate_database(engine)
            engines.append(engine)
            drive = AndroidGoogleDrive(NativeGoogle(), transport=httpx.MockTransport(serve))
            drive.connect()
            replica = SyncEngine(engine, drive, AndroidSecretStore(NativeStore()))
            replica.personal = PersonalSync(replica, tmp_path / label)
            replica.letters = LetterSync(replica, tmp_path / label)
            clients.append(replica)
        desktop, phone = clients
        with Session(engines[0]) as session:
            record = Application(company='Synthetic company', job_title='Engineer', date_applied=date(2026, 12, 1), job_url='https://example.test/job')
            session.add(record); session.commit(); record_id = record.id
            session.add(GeneralSettings(id=1, values={'signature': 'Shared Candidate',
                'body_template': 'Following up at {company_name}. {signature}',
                'motivation_letter_template': 'Letter for {position_name} at {company_name}. {signature}'}, revision=1))
            session.commit()
        save_general_resume(tmp_path / 'desktop', UploadFile(filename='CV.txt', file=BytesIO(b'Original synchronized CV')))
        recovery = desktop.initialize('Desktop')['recovery_export']
        assert desktop.run(manual=True)['error'] is None
        phone.initialize('Phone', recovery)
        assert phone.run(manual=True)['error'] is None
        assert phone.personal.status()['enabled']
        assert general_resume(tmp_path / 'phone')['text'] == 'Original synchronized CV'
        with Session(engines[1]) as session:
            templates = current_settings(session)
            assert templates['body_template'] == 'Following up at {company_name}. {signature}'
            assert templates['motivation_letter_template'] == 'Letter for {position_name} at {company_name}. {signature}'
            record = session.get(Application, record_id)
            assert record.company == 'Synthetic company'
            record.company = 'Updated on phone'
            session.commit()
        assert phone.run(manual=True)['error'] is None
        assert desktop.run(manual=True)['error'] is None
        with Session(engines[0]) as session:
            assert session.get(Application, record_id).company == 'Updated on phone'
        assert all(b'Synthetic company' not in item['data'] and b'Updated on phone' not in item['data'] for item in files)
        assert all(b'Original synchronized CV' not in item['data'] and b'Shared Candidate' not in item['data'] for item in files)
    finally:
        for engine in engines:
            engine.dispose()
