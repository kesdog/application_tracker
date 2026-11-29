import pytest
from fastapi.testclient import TestClient

from app.backup import backup_workspace, restore_workspace
from app.config import Settings
from app.main import create_app
from tests.support import sample_pdf

ORIGIN = 'http://127.0.0.1:8000'
HEADERS = {'Origin': ORIGIN}


@pytest.fixture
def library(tmp_path):
    with TestClient(create_app(Settings(app_data_dir=tmp_path / 'original', _env_file=None)), base_url=ORIGIN) as client:
        yield client


def upload(client, filename, content, headers=HEADERS):
    return client.post('/api/documents', headers=headers, data={'document_type': 'CV'},
                       files={'file': (filename, content, 'application/pdf')})


def test_library_preserves_original_pdf_through_backup_and_requires_human_access(library, tmp_path):
    pdf = sample_pdf(b'Private CV text')
    assert upload(library, 'CV.pdf', pdf, {}).status_code == 403
    created = upload(library, 'CV édition.pdf', pdf)
    assert created.status_code == 201, created.text
    row = created.json()
    path = f"/api/documents/{row['id']}"
    assert row['status'] == 'available' and row['size_bytes'] == len(pdf)
    assert 'Private CV text' not in created.text
    assert library.get('/api/documents').json() == [row]
    for route in ('/api/documents', path + '/content'):
        assert library.get(route, headers={'Authorization': 'Bearer agent-token'}).status_code == 403
    assert library.delete(path, headers={'Origin': 'https://another.example'}).status_code == 403
    backup_workspace(tmp_path / 'original', tmp_path / 'backup')
    restore_workspace(tmp_path / 'backup', tmp_path / 'restored')
    with TestClient(create_app(Settings(app_data_dir=tmp_path / 'restored', _env_file=None)), base_url=ORIGIN) as restored:
        assert restored.get('/api/documents').json() == [row]
        response = restored.get(path + '/content')
        assert response.content == pdf
        assert response.headers['content-disposition'] == "attachment; filename*=UTF-8''CV%20%C3%A9dition.pdf"
        assert response.headers['cache-control'] == 'no-store'
        assert restored.delete(path, headers=HEADERS).status_code == 204
        assert restored.get(path + '/content').status_code == 404


def test_unreadable_uploads_fail_and_scanned_pdfs_can_be_kept(library, monkeypatch):
    pdf = sample_pdf()
    scan = upload(library, 'scanned.pdf', pdf)
    assert scan.status_code == 201 and scan.json()['status'] == 'no_text'
    assert upload(library, 'broken.pdf', b'not a PDF').status_code == 422
    assert upload(library, 'unsupported.exe', b'unknown').status_code == 422
    monkeypatch.setattr('app.documents.MAX_UPLOAD_BYTES', len(pdf) - 1)
    assert upload(library, 'large.pdf', pdf).status_code == 422
    assert library.get('/api/documents').json() == [scan.json()]
