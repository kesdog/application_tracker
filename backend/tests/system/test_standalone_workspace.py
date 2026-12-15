"""The full workspace must not require a Google account or another device."""
import socket

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def test_full_local_workspace_persists_without_pairing_or_sign_in(tmp_path, monkeypatch):
    original_connect = socket.socket.connect

    def offline(sock, address):
        # Windows asyncio creates a loopback socket pair for its own event loop.
        if isinstance(address, tuple) and address[0] in ('127.0.0.1', '::1'):
            return original_connect(sock, address)
        raise OSError('Network disabled for standalone workspace test')

    monkeypatch.setattr(socket.socket, 'connect', offline)
    settings = Settings(app_data_dir=tmp_path / 'data', _env_file=None)
    origin = 'http://127.0.0.1:8000'

    def open_workspace():
        return TestClient(create_app(settings, sync_background=False), base_url=origin, headers={'Origin': origin})

    with open_workspace() as client:
        created = client.post('/api/applications', json={
            'company': 'Offline example', 'job_title': 'Engineer',
            'date_applied': '2026-12-03', 'email_reference': 'local test reference',
            'description': 'Full application detail',
        })
        assert created.status_code == 201, created.text
        app_id = created.json()['id']
        note = client.post(f'/api/applications/{app_id}/notes', json={'content': 'Local test note'})
        assert note.status_code == 201, note.text
        upload = client.post(f'/api/applications/{app_id}/documents', data={'document_type': 'CV'},
                             files={'file': ('resume.txt', b'Local test document', 'text/plain')})
        assert upload.status_code == 201, upload.text

    # A fresh app lifespan must reopen its own workspace without pairing or network access.
    with open_workspace() as client:
        application = client.get(f'/api/applications/{app_id}')
        assert application.status_code == 200
        assert application.json()['description'] == 'Full application detail'
        work = client.get(f'/api/applications/{app_id}/work')
        assert work.status_code == 200
        assert work.json()['notes'][0]['content'] == 'Local test note'
        documents = client.get(f'/api/applications/{app_id}/documents')
        assert documents.status_code == 200
        assert any(item['filename'] == 'resume.txt' for item in documents.json())
        document_id = documents.json()[0]['id']
        assert client.get(f'/api/applications/{app_id}/documents/{document_id}/content').content == b'Local test document'
