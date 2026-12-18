from io import BytesIO

import pytest
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DictionaryObject, NameObject, TextStringObject
from fastapi.testclient import TestClient

from app.letter_files import pdf_bytes
from app.config import Settings
from app.main import create_app
from tests.support import save_settings


@pytest.fixture
def client(tmp_path):
    origin = 'http://127.0.0.1:8000'
    with TestClient(create_app(Settings(app_data_dir=tmp_path, _env_file=None)),
                    base_url=origin, headers={'Origin': origin}) as client:
        yield client


def application(client, **changes):
    response = client.post('/api/applications', json={
        'company': 'Acme', 'job_title': 'Engineer', 'date_applied': '2026-10-01', 'job_url': 'https://example.com/job',
        'description': 'Poste en français', 'requirements': 'Python et SQL', **changes})
    assert response.status_code == 201, response.text
    return response.json()['id']


def upload(client, app_id, name, content):
    return client.post(f'/api/applications/{app_id}/documents', data={'document_type': 'COVER_LETTER'},
                       files={'file': (name, content, 'application/octet-stream')})


def download(client, app_id, document):
    return client.get(f"/api/applications/{app_id}/documents/{document['id']}/content")


def test_optional_letter_and_template_rendering_preserve_versions(client):
    app_id = application(client)
    assert client.get(f'/api/applications/{app_id}/documents').json() == []
    save_settings(client, signature='Alex', motivation_letter_template='Bonjour {company_name},\n{signature}')
    path = f'/api/applications/{app_id}/motivation-letter'
    response = client.get(path)
    assert response.status_code == 200, response.text
    context = response.json()
    assert context['body'] == 'Bonjour Acme,\nAlex'
    first = client.post(path, json={'body': context['body']}).json()
    second = client.post(path, json={'body': 'Bonjour {company_name},\nAlex', 'format': 'pdf'})
    assert second.status_code == 201, second.text
    assert len(client.get(f'/api/applications/{app_id}/documents').json()) == 2
    assert download(client, app_id, first).content == b'Bonjour Acme,\nAlex'
    pdf = download(client, app_id, second.json())
    assert pdf.headers['x-content-type-options'] == 'nosniff'
    assert 'attachment' in pdf.headers['content-disposition']
    assert 'Bonjour Acme' in PdfReader(BytesIO(pdf.content)).pages[0].extract_text()
    text = client.get(f"/api/applications/{app_id}/documents/{second.json()['id']}/letter-text")
    assert 'Bonjour Acme' in text.json()['body']
    assert client.post(path + '/render', json={'body': '{made_up}'}).status_code == 422
    assert client.post(path, json={'body': '{contact_name}'}).status_code == 422
    assert client.get(f"/api/applications/{application(client, company='Other')}/documents/{first['id']}/letter-text").status_code == 404


def test_pdf_upload_rebuilds_without_javascript_annotations_or_metadata(client):
    app_id = application(client)
    reader = PdfReader(BytesIO(pdf_bytes('Bonjour,\n\nJe souhaite rejoindre votre équipe.\n\nAlex')))
    writer = PdfWriter()
    writer.append(reader)
    writer.add_js("app.alert('untrusted')")
    writer.add_metadata({'/Author': 'UNTRUSTED_AUTHOR'})
    writer.pages[0][NameObject('/AA')] = DictionaryObject({NameObject('/O'): DictionaryObject({
        NameObject('/S'): NameObject('/JavaScript'), NameObject('/JS'): TextStringObject('untrusted')})})
    original = BytesIO(); writer.write(original)
    response = upload(client, app_id, '../unsafe.pdf', original.getvalue())
    assert response.status_code == 201, response.text
    output = download(client, app_id, response.json()).content
    sanitized = PdfReader(BytesIO(output))
    assert '/Names' not in sanitized.trailer['/Root']
    assert '/AA' not in sanitized.pages[0]
    assert '/Annots' not in sanitized.pages[0]
    assert b'UNTRUSTED_AUTHOR' not in output
    assert 'Je souhaite rejoindre votre équipe.' in sanitized.pages[0].extract_text()
    assert response.json()['filename'] == 'unsafe.pdf'


@pytest.mark.parametrize(('name', 'content'), [
    ('letter.exe', b'text'), ('letter.pdf', b'not PDF'), ('letter.txt', b'\xff\xfe'),
    ('letter.txt', b''), ('letter.pdf', b'%PDF-1.7\ninvalid'), ('letter.txt', b' '),
    ('letter.txt', b'x' * (2 * 1024 * 1024 + 1)), ('letter.txt', b'x' * 30001),
], ids=['extension', 'signature', 'encoding', 'empty', 'malformed', 'blank', 'oversize', 'too-long'])
def test_invalid_letter_upload_never_attaches(client, name, content):
    app_id = application(client)
    assert upload(client, app_id, name, content).status_code == 422
    assert client.get(f'/api/applications/{app_id}/documents').json() == []


def test_encrypted_and_image_only_pdfs_are_rejected(client):
    app_id = application(client)
    writer = PdfWriter(); writer.add_blank_page(width=100, height=100)
    blank = BytesIO(); writer.write(blank)
    assert upload(client, app_id, 'blank.pdf', blank.getvalue()).status_code == 422
    writer.encrypt('password')
    encrypted = BytesIO(); writer.write(encrypted)
    assert upload(client, app_id, 'encrypted.pdf', encrypted.getvalue()).status_code == 422


def test_txt_controls_removed_and_library_uses_same_sanitizer(client):
    app_id = application(client)
    response = upload(client, app_id, 'letter.txt', 'Hello\x00\x1b\u202e\r\nAlex'.encode())
    assert response.status_code == 201, response.text
    assert download(client, app_id, response.json()).content == b'Hello\nAlex'
    response = client.post('/api/documents', data={'document_type': 'COVER_LETTER'},
                           files={'file': ('bad.pdf', b'invalid PDF')})
    assert response.status_code == 422


def test_generation_uses_cv_and_requirements_and_returns_review_only(client, monkeypatch):
    app_id = application(client)
    save_settings(client, signature='Alex')
    client.post('/api/settings/general-resume', files={'file': ('cv.txt', b'Python developer for five years')})
    captured = {}
    def generate(provider, model, evidence):
        captured.update(evidence)
        return {'body': 'Bonjour,\n\nJe développe en Python depuis cinq ans.\n\nAlex'}
    monkeypatch.setattr(client.app.state.ai_connections, 'generate_motivation_letter', generate)
    response = client.post(f'/api/applications/{app_id}/motivation-letter/generate', json={
        'provider': 'chatgpt', 'model': 'test-model', 'instructions': 'Under 200 words'})
    assert response.status_code == 200, response.text
    assert captured['application']['requirements'] == 'Python et SQL'
    assert any('five years' in d['text'] for d in captured['documents'])
    assert captured['preferences']['signature'] == 'Alex'
    assert captured['language_override'] == ''
    assert client.get(f'/api/applications/{app_id}/documents').json() == []
    # Changes after generation are detected before an agent or preview attaches its result.
    client.patch(f'/api/applications/{app_id}', json={'requirements': 'Rust'})
    saved = client.post(f'/api/applications/{app_id}/motivation-letter', json=response.json())
    assert saved.status_code == 409, saved.text


def test_generation_detects_context_changed_during_provider_call(client, monkeypatch):
    app_id = application(client)
    def generate(*args):
        save_settings(client, signature='Changed during generation')
        return {'body': 'Draft'}
    monkeypatch.setattr(client.app.state.ai_connections, 'generate_motivation_letter', generate)
    response = client.post(f'/api/applications/{app_id}/motivation-letter/generate', json={'provider': 'claude', 'model': 'test-model'})
    assert response.status_code == 409, response.text


def test_pdf_paginates_long_letters_without_losing_text():
    text = '\n\n'.join(f'Paragraph {i}: ' + 'Experience and skills. ' * 35 for i in range(25))
    reader = PdfReader(BytesIO(pdf_bytes(text)))
    assert len(reader.pages) > 1
    combined = ''.join(page.extract_text() for page in reader.pages)
    assert 'Paragraph 0:' in combined and 'Paragraph 24:' in combined


def test_unsupported_pdf_glyphs_remain_available_as_utf8_text(client):
    app_id = application(client)
    path = f'/api/applications/{app_id}/motivation-letter'
    letter = '你好，申请此职位。'
    text = client.post(path, json={'body': letter, 'format': 'txt'})
    assert text.status_code == 201, text.text
    assert download(client, app_id, text.json()).content.decode('utf-8') == letter
    pdf = client.post(path, json={'body': letter, 'format': 'pdf'})
    assert pdf.status_code == 422 and 'Save as text' in pdf.json()['detail']


def test_generation_rejects_cross_origin_and_agent_access(client):
    app_id = application(client)
    path = f'/api/applications/{app_id}/motivation-letter'
    response = client.post(path + '/generate', headers={'Origin': 'https://other.example'},
                           json={'provider': 'chatgpt', 'model': 'test-model'})
    assert response.status_code == 403
    token = client.post('/api/settings/agent/token').json()['token']
    assert client.get(path, headers={'Authorization': f'Bearer {token}'}).status_code == 403


def test_older_settings_clients_preserve_the_letter_template(client):
    current = save_settings(client, motivation_letter_template='Dear {company_name},\n{signature}')
    revision = current.pop('revision')
    current.pop('motivation_letter_template')
    saved = client.put('/api/settings/general', json={**current, 'expected_revision': revision, 'tone': 'Friendly'})
    assert saved.status_code == 200, saved.text
    assert saved.json()['motivation_letter_template'] == 'Dear {company_name},\n{signature}'
    # An explicit empty value still restores the built-in template.
    assert save_settings(client, motivation_letter_template='')['motivation_letter_template'] == ''
