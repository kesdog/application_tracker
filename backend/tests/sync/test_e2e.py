"""Two real FastAPI lifespans, independent SQLite/auth stores and Drive HTTP APIs."""
from contextlib import ExitStack, contextmanager
import time

from fastapi.testclient import TestClient
import httpx
import pytest
from sqlalchemy.orm import Session

from app.config import Settings
from app.main import create_app
from app.google_connection import SCOPES
from app.models import ExternalConnection, utc_now
from app.sync.models import SyncWorkspace
from sync_support import MemorySecrets
from http_drive import DriveHttpStore


@pytest.fixture
def http_replicas(tmp_path):
    remote, peers = DriveHttpStore(), []
    with ExitStack() as stack:
        for label, port in (('left', 8000), ('right', 8002)):
            origin = f'http://127.0.0.1:{port}'
            secrets = MemorySecrets()
            secrets.put('google', {'access_token': 'test-' + label, 'refresh_token': 'local-' + label, 'expires_at': time.time() + 3600})
            app = create_app(Settings(app_data_dir=tmp_path / label, app_port=port, google_client_id='synthetic-' + label,
                google_redirect_uri=origin + '/api/connections/google/callback', _env_file=None),
                google_store=secrets, google_transport=httpx.MockTransport(remote.request), sync_background=False)
            client = stack.enter_context(TestClient(app, base_url=origin, headers={'Origin': origin}))
            with Session(app.state.engine) as session:
                session.add(ExternalConnection(id=1, subject='same-verified-subject', scopes=[SCOPES['drive']],
                    status='CONNECTED', secret_reference='google', generation=1, updated_at=utc_now()))
                session.commit()
            peers.append((client, app))
        yield peers, remote


def application(client, company):
    response = client.post('/api/applications', json={'company': company, 'job_title': 'Engineer',
        'date_applied': '2026-10-20', 'job_url': 'https://example.invalid/job', 'email_reference': None,
        'phone_number': None, 'description': 'Desktop-only private description'})
    assert response.status_code == 201, response.text
    return response.json()


def run(client):
    response = client.post('/api/sync/run', json={})
    assert response.status_code == 200, response.text
    return response.json()


def pair(peers):
    left, right = [peer[0] for peer in peers]
    response = left.post('/api/sync/initialize', json={'label': 'Left', 'confirm_encrypted_google_storage': True})
    assert response.status_code == 200, response.text
    assert run(left)['error'] is None
    response = right.post('/api/sync/initialize', json={'label': 'Right', 'confirm_encrypted_google_storage': True,
        'recovery_export': response.json()['recovery_export']})
    assert response.status_code == 200, response.text
    assert run(right)['error'] is None
    return left, right


@pytest.mark.parametrize('desktop_join', ['setup-account', 'pair-phone'])
def test_phone_first_files_reopen_offline_and_continue_on_desktop(http_replicas, tmp_path, desktop_join):
    from io import BytesIO
    from types import SimpleNamespace
    from zipfile import ZipFile
    from app.android_google_sync import AndroidGoogleDrive
    from app.authorized_api import AuthorizedRequestError
    from app.documents import general_resume
    from app.letter_files import read_upload
    from tests.support import sample_pdf

    peers, remote = http_replicas
    desktop, desktop_app = peers[0]
    phone_secrets = MemorySecrets()
    phone_root = tmp_path / 'native-phone'

    def phone_http(request):
        if request.url.host == 'openidconnect.googleapis.com':
            return httpx.Response(200, json={'sub': 'same-verified-subject', 'email': 'synthetic@example.test'})
        return remote.request(request)

    @contextmanager
    def open_phone():
        native = SimpleNamespace(authorize=lambda interactive: 'test-right', clearToken=lambda token: None)
        drive = AndroidGoogleDrive(native, transport=httpx.MockTransport(phone_http), secrets_store=phone_secrets)
        if not remote.offline:
            drive.connect()
        app = create_app(Settings(app_data_dir=phone_root, app_port=8004, _env_file=None),
            sync_transport=drive, sync_store=phone_secrets, google_store=MemorySecrets(), sync_background=False)
        with TestClient(app, base_url='http://127.0.0.1:8004', headers={'Origin': 'http://127.0.0.1:8004'}) as client:
            yield client, app

    def upload(client, name, content, kind='CV'):
        result = client.post('/api/documents', data={'document_type': kind}, files={'file': (name, content)})
        assert result.status_code == 201, result.text
        return result.json()

    docx = BytesIO()
    with ZipFile(docx, 'w') as archive:
        archive.writestr('word/document.xml', '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>Phone DOCX resume</w:t></w:r></w:p></w:body></w:document>')
    sources = [('resume.txt', b'Phone text resume', 'CV'), ('resume.md', b'# Phone Markdown resume', 'CV'),
        ('resume.docx', docx.getvalue(), 'CV'), ('resume.pdf', sample_pdf(b'Phone PDF resume'), 'CV'),
        ('letter.txt', b'Phone text letter', 'COVER_LETTER'), ('letter.pdf', sample_pdf(b'Phone PDF letter'), 'COVER_LETTER')]
    saved = {}
    with open_phone() as (phone, phone_app):
        remote.offline = True
        item = application(phone, 'Started on phone')
        parent = '/api/applications/' + item['id']
        assert phone.post('/api/settings/general-resume', files={'file': ('general.txt', b'Phone General CV')}).status_code == 200
        for name, content, kind in sources:
            row = upload(phone, name, content, kind)
            saved[row['id']] = (row, phone.get('/api/documents/' + row['id'] + '/content').content)
        attachments = []
        for kind in ('CV', 'COVER_LETTER'):
            raw = b'Phone application attachment ' + kind.encode()
            response = phone.post(parent + '/documents', data={'document_type': kind}, files={'file': (kind + '.txt', raw)})
            assert response.status_code == 201, response.text
            attachments.append((response.json()['id'], raw))
        with pytest.raises(AuthorizedRequestError):
            phone_app.state.sync.setup_from_account('Phone')
        assert not phone_app.state.sync.status()['initialized']

    # A new phone runtime must read the persisted files without cloud access.
    with open_phone() as (phone, phone_app):
        assert {row['id'] for row in phone.get('/api/documents').json()} == set(saved)
        for document_id, (_, raw) in saved.items():
            assert phone.get('/api/documents/' + document_id + '/content').content == raw
        assert phone.get(parent).json()['company'] == 'Started on phone'
        assert phone.get('/api/settings/general-resume').json()['filename'] == 'general.txt'
        remote.offline = False
        phone_app.state.sync.transport.connect()
        assert phone_app.state.sync.setup_from_account('Phone') == {'returning': False, 'ready': True}
        workspace = phone_app.state.sync.status()['workspace_id']

        response = desktop.post('/api/sync/' + desktop_join, json={
            'confirm_encrypted_google_storage': True, **({'label': 'Desktop'} if desktop_join == 'setup-account' else {})})
        assert response.status_code == 200, response.text
        if desktop_join == 'setup-account':
            assert response.json() == {'returning': True, 'ready': True}
        assert desktop_app.state.sync.status()['workspace_id'] == workspace
        assert desktop.get(parent).json()['company'] == 'Started on phone'
        assert desktop.get('/api/settings/general-resume').json()['filename'] == 'general.txt'
        assert general_resume(desktop_app.state.settings.app_data_dir)['text'] == 'Phone General CV'
        for document_id, (metadata, raw) in saved.items():
            received = next(row for row in desktop.get('/api/documents').json() if row['id'] == document_id)
            assert {key: received[key] for key in ('id', 'filename', 'type', 'created_at')} == {
                key: metadata[key] for key in ('id', 'filename', 'type', 'created_at')}
            downloaded = desktop.get('/api/documents/' + document_id + '/content')
            assert downloaded.status_code == 200
            if metadata['type'] == 'COVER_LETTER':
                assert read_upload(downloaded.content, metadata['filename']) == read_upload(raw, metadata['filename'])
            else:
                assert downloaded.content == raw
        for document_id, raw in attachments:
            assert desktop.get(parent + '/documents/' + document_id + '/content').content == raw

        # Both devices add a file with the same filename while offline.
        remote.offline = True
        phone_new = upload(phone, 'same-name.txt', b'New phone resume')
        desktop_new = upload(desktop, 'same-name.txt', b'New desktop resume')
        assert phone.post('/api/settings/general-resume', files={'file': ('updated-general.txt', b'Updated on phone')}).status_code == 200
        current = desktop.get(parent).json()
        assert desktop.patch(parent, json={'job_title': 'Continued on desktop', 'expected_revision': current['revision']}).status_code == 200
        assert run(phone)['error'] and run(desktop)['error']
        remote.offline = False
        for client in (phone, desktop, phone):
            assert run(client)['error'] is None
        expected = set(saved) | {phone_new['id'], desktop_new['id']}
        for client in (phone, desktop):
            assert {row['id'] for row in client.get('/api/documents').json()} == expected
            assert client.get('/api/documents/' + phone_new['id'] + '/content').content == b'New phone resume'
            assert client.get('/api/documents/' + desktop_new['id'] + '/content').content == b'New desktop resume'
            assert client.get('/api/settings/general-resume').json()['filename'] == 'updated-general.txt'
            assert client.get(parent).json()['job_title'] == 'Continued on desktop'
        assert general_resume(desktop_app.state.settings.app_data_dir)['text'] == 'Updated on phone'
        assert phone.delete('/api/documents/' + phone_new['id']).status_code == 204
        for client in (phone, desktop):
            assert run(client)['error'] is None
        assert {row['id'] for row in desktop.get('/api/documents').json()} == expected - {phone_new['id']}


def test_account_setup_requires_owner_origin_and_storage_consent(http_replicas):
    peers, remote = http_replicas
    client = peers[0][0]
    body = {'label': 'Desktop', 'confirm_encrypted_google_storage': True}
    for headers in ({'Authorization': 'Bearer agent'}, {'Origin': 'https://other.invalid'}):
        assert client.post('/api/sync/setup-account', json=body, headers=headers).status_code == 403
    assert client.post('/api/sync/setup-account', json={**body, 'confirm_encrypted_google_storage': False}).status_code == 422
    assert not remote.files


def test_phone_workspace_setup_preserves_a_separate_populated_desktop(http_replicas):
    peers, remote = http_replicas
    desktop, phone = [peer[0] for peer in peers]
    phone_record = application(phone, 'Phone workspace')
    assert phone.post('/api/sync/setup-account', json={'label': 'Phone', 'confirm_encrypted_google_storage': True}).status_code == 200
    desktop_record = application(desktop, 'Separate desktop workspace')
    cloud_before = dict(remote.files)
    response = desktop.post('/api/sync/setup-account', json={'label': 'Desktop', 'confirm_encrypted_google_storage': True})
    assert response.status_code == 409
    assert not desktop.get('/api/sync/status').json()['initialized']
    assert desktop.get('/api/applications/' + desktop_record['id']).json()['company'] == 'Separate desktop workspace'
    assert phone.get('/api/applications/' + phone_record['id']).json()['company'] == 'Phone workspace'
    assert remote.files == cloud_before


def test_pair_phone_requires_explicit_human_action_and_never_caches_recovery(http_replicas):
    peers, remote = http_replicas
    client = peers[0][0]
    assert client.post('/api/sync/pair-phone', json={'confirm_encrypted_google_storage': False}).status_code == 422
    assert client.post('/api/sync/pair-phone', json={'confirm_encrypted_google_storage': True}, headers={'Authorization': 'Bearer agent'}).status_code == 403
    response = client.post('/api/sync/pair-phone', json={'confirm_encrypted_google_storage': True})
    assert response.status_code == 200, response.text
    assert response.headers['cache-control'] == 'no-store'
    assert response.json()['recovery_export'].startswith('ats1.')
    assert response.json()['status']['last_success']
    assert 'recovery_export' not in client.get('/api/sync/status').json()


def test_offline_api_edits_paginated_drive_conflict_resolution_and_private_fields(http_replicas):
    peers, remote = http_replicas
    left, right = pair(peers)
    remote.offline = True
    left_item, right_item = application(left, 'Left offline'), application(right, 'Right offline')
    assert run(left)['error'] and run(right)['error']
    remote.offline = False
    for _ in range(2):
        assert run(left)['error'] is None
        assert run(right)['error'] is None
    entity_id = left_item['id']
    assert right.get('/api/applications/' + entity_id).json()['description'] is None
    assert left.get('/api/applications/' + right_item['id']).status_code == 200
    for client, company in ((left, 'Left conflict'), (right, 'Right conflict')):
        current = client.get('/api/applications/' + entity_id).json()
        response = client.patch('/api/applications/' + entity_id, json={'company': company, 'expected_revision': current['revision']})
        assert response.status_code == 200, response.text
    for _ in range(2):
        assert run(left)['error'] is None
        assert run(right)['error'] is None
    conflict = left.get('/api/sync/conflicts').json()[0]
    final_state = dict(conflict['variants'][0]['state'], company='Human reviewed')
    resolved = left.post(f'/api/sync/conflicts/{conflict["id"]}/resolve', json={'state': final_state, 'expected_heads': conflict['heads']})
    assert resolved.status_code == 200 and resolved.json()['conflicts'] == 0
    for _ in range(2):
        assert run(left)['error'] is None
        assert run(right)['error'] is None
    assert left.get('/api/applications/' + entity_id).json()['description'] == 'Desktop-only private description'
    assert right.get('/api/applications/' + entity_id).json()['company'] == 'Human reviewed'
    assert right.get('/api/sync/status').json()['conflicts'] == 0
    work = right.get('/api/applications/' + entity_id + '/work').json()
    assert len(work['followups']) == 1 and work['followups'][0]['content_available'] is False
    followup_id = work['followups'][0]['id']
    assert left.get(f'/api/applications/{entity_id}/followups/{followup_id}/versions').json()['versions']
    assert right.get(f'/api/applications/{entity_id}/followups/{followup_id}/versions').status_code == 422
    from sqlalchemy import select
    from app.models import FollowUpMessageVersion
    with Session(peers[1][1].state.engine) as session:
        assert session.scalar(select(FollowUpMessageVersion).where(FollowUpMessageVersion.followup_id == followup_id)) is None
    assert remote.upload_bytes > 0 and remote.download_bytes > 0
    assert not any('/gmail/' in path for _, path in remote.calls)


def test_real_adapter_rate_limit_upload_uncertainty_and_cursor_recovery(http_replicas):
    peers, remote = http_replicas
    left, right = pair(peers)
    item = application(left, 'Uncertain upload')
    remote.rate_limit_next = True
    assert run(left)['error']
    assert left.get('/api/connections').json()['google']['capabilities']['drive']
    remote.lose_upload_response = True
    assert run(left)['error']
    assert run(left)['error'] is None
    assert run(right)['error'] is None
    assert right.get('/api/applications/' + item['id']).status_code == 200
    with Session(peers[1][1].state.engine) as session:
        session.get(SyncWorkspace, 1).cursor = 'expired'
        session.commit()
    assert 'expired' in run(right)['error']
    assert run(right)['error'] is None


def test_followup_sequence_resolution_unblocks_both_replicas_without_another_edit(http_replicas):
    peers, _ = http_replicas
    left, right = pair(peers)
    item = application(left, 'Follow-up collision')
    assert run(left)['error'] is None and run(right)['error'] is None
    base = '/api/applications/' + item['id'] + '/followups'
    created = []
    for client in (left, right):
        response = client.post(base, json={'due_at': '2026-11-01T10:00:00Z'})
        assert response.status_code == 201, response.text
        created.append(response.json()['id'])
    # Force the blocked child to be visited before the record whose incoming
    # resolution frees its sequence; convergence must not depend on UUID order.
    if created[0] > created[1]:
        left, right = right, left
    for _ in range(2):
        assert run(left)['error'] is None and run(right)['error'] is None
    conflict = next(item for item in left.get('/api/sync/conflicts').json() if item['reason'] == 'followup_sequence_collision')
    state = dict(conflict['variants'][0]['state'], sequence_number=3)
    response = left.post('/api/sync/conflicts/' + conflict['id'] + '/resolve', json={'state': state, 'expected_heads': conflict['heads']})
    assert response.status_code == 200, response.text
    for _ in range(2):
        assert run(left)['error'] is None and run(right)['error'] is None
    for client in (left, right):
        assert client.get('/api/sync/status').json()['conflicts'] == 0
        followups = client.get('/api/applications/' + item['id'] + '/work').json()['followups']
        assert sorted(row['sequence_number'] for row in followups) == [1, 2, 3]


def test_human_live_probe_exchanges_through_production_drive_adapters_and_cleanup_does_not_block_sync(http_replicas):
    from uuid import uuid4
    from app.sync.crypto import decode_key, open_envelope, seal
    from app.sync.drive import DriveTransport
    from app.sync.schemas import Batch
    peers, remote = http_replicas
    left, _ = pair(peers)
    existing = set(remote.files)
    phone = DriveTransport(peers[1][1].state.google)
    cursor = phone.start_cursor()
    response = left.post('/api/sync/probe/start', json={'phone_client_id': 'phone.apps.googleusercontent.com'})
    assert response.status_code == 200, response.text
    challenge = response.json()
    assert challenge['desktop_file_id'] in {file['id'] for file in phone.list_files()}
    batch = open_envelope(phone.download(challenge['desktop_file_id']), decode_key(challenge['test_key']), challenge['workspace_id'])
    assert str(batch.batch_id) == challenge['desktop_batch_id']
    observed = set()
    while True:
        files, _, cursor, more = phone.changes(cursor)
        observed.update(file['id'] for file in files)
        if not more:
            break
    assert challenge['desktop_file_id'] in observed
    answer = Batch(workspace_id=challenge['workspace_id'], batch_id=challenge['phone_batch_id'], device_id=uuid4(), kind='ack')
    file_id = phone.upload_immutable(str(answer.batch_id), seal(answer, decode_key(challenge['test_key'])))
    response = left.post('/api/sync/probe/verify', json={'probe_id': challenge['probe_id'], 'phone_file_id': file_id, 'phone_batch_id': str(answer.batch_id)})
    assert response.status_code == 200 and response.json()['verified']
    assert 'test_key' not in left.get('/api/sync/status').text
    assert left.post('/api/sync/probe/cleanup', json={'probe_id': challenge['probe_id']}).json()['cleaned']
    assert set(remote.files) == existing
    assert run(left)['error'] is None


def test_live_probe_rejects_agent_and_wrong_origin_before_creating_files(http_replicas):
    peers, remote = http_replicas
    client = peers[0][0]
    payload = {'phone_client_id': 'phone.apps.googleusercontent.com'}
    assert client.post('/api/sync/probe/start', json=payload, headers={'Authorization': 'Bearer agent'}).status_code == 403
    assert client.post('/api/sync/probe/start', json=payload, headers={'Origin': 'https://other.invalid'}).status_code == 403
    assert not remote.files
