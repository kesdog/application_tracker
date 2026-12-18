import json
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from app.ai_connections import REFERENCE
from app.backup import backup_workspace, restore_workspace
from app.config import Settings
from app.documents import general_resume
from app.main import create_app
from app.models import Application
from sqlalchemy.orm import Session
from tests.support import MemorySecrets, sample_pdf

ORIGIN = 'http://127.0.0.1:8000'
HEADERS = {'Origin': ORIGIN}


@pytest.fixture
def workspace(tmp_path, request):
    store = MemorySecrets()
    store.put(REFERENCE, {'host_id': 'fixture', 'active': 'account', 'accounts': {'account': {
        'access_token': 'private-token', 'expires_at': time.time() + 3600, 'scopes': ['chatgpt.tokens.use.direct']}},
        'claude_key': 'private-claude-key'})
    captured = []
    output = getattr(request, 'param', None) or {'subject': 'Suivi développeur', 'body': 'Mon expérience Python correspond au poste.'}
    def transport(request):
        if request.method == 'GET':
            if request.url.host == 'api.anthropic.com':
                return httpx.Response(200, json={'data': [{'id': 'model-1', 'display_name': 'Model'}]})
            return httpx.Response(200, json={'models': [{'slug': 'model-1', 'display_name': 'Model', 'visibility': 'list'}]})
        body = json.loads(request.content)
        captured.append(body)
        if request.url.host == 'api.anthropic.com':
            return httpx.Response(200, json={'stop_reason': 'end_turn', 'content': [{'type': 'text', 'text': json.dumps(output)}]})
        delta = json.dumps({'type': 'response.output_text.delta', 'delta': json.dumps(output)})
        complete = json.dumps({'type': 'response.completed', 'response': {'status': 'completed'}})
        return httpx.Response(200, text=f'data: {delta}\n\ndata: {complete}\n\n', headers={'Content-Type': 'text/event-stream'})
    app = create_app(Settings(app_data_dir=tmp_path, _env_file=None), ai_store=store, ai_transport=httpx.MockTransport(transport))
    with TestClient(app, base_url=ORIGIN) as client:
        yield client, captured, tmp_path


def prepare(client):
    response = client.post('/api/applications', json={'company': 'Acme', 'job_title': 'Engineer',
        'date_applied': '2026-10-01', 'email_reference': 'private-mail-reference',
        'description': 'Build reliable data pipelines', 'requirements': 'Python and SQL'})
    assert response.status_code == 201
    app = response.json()
    item = client.get(f"/api/applications/{app['id']}/work").json()['followups'][0]
    return app, item, f"/api/applications/{app['id']}/followups/{item['id']}"


def upload_general(client, content=b'General experience: Python'):
    return client.post('/api/settings/general-resume', headers=HEADERS,
                       files={'file': ('resume.txt', content, 'text/plain')})


def upload_library_pdf(client, filename, content, kind='CV'):
    response = client.post('/api/documents', headers=HEADERS, data={'document_type': kind},
                           files={'file': (filename, sample_pdf(content), 'application/pdf')})
    assert response.status_code == 201, response.text
    return response.json()['id']


@pytest.mark.parametrize('provider', ['chatgpt', 'claude'])
@pytest.mark.parametrize('workspace', [{'body': 'Bonjour,\nMon expérience Python correspond au poste.\nAlex'}], indirect=True)
def test_motivation_letter_provider_returns_a_reviewable_preview(workspace, provider):
    client, captured, _ = workspace
    app, _, _ = prepare(client)
    assert upload_general(client).status_code == 200
    client.patch(f"/api/applications/{app['id']}", json={'followup_customization': {'language': 'French'}})
    path = f"/api/applications/{app['id']}/motivation-letter"
    response = client.post(path + '/generate', headers=HEADERS, json={'provider': provider, 'model': 'model-1'})
    assert response.status_code == 200, response.text
    assert response.json()['body'].startswith('Bonjour,') and response.json()['expected_context']
    sent = captured[-1]
    content = sent['messages'][0]['content'] if provider == 'claude' else sent['input'][1]['content']
    evidence = json.loads(content)
    assert evidence['application_language'] == 'French'
    assert 'General experience: Python' in content and 'Python and SQL' in content
    assert 'private-mail-reference' not in content
    assert client.get(f"/api/applications/{app['id']}/documents").json() == []


@pytest.mark.parametrize('provider', ['chatgpt', 'claude'])
def test_generates_reviewable_preview_with_application_and_selected_library_evidence(workspace, provider):
    client, captured, _ = workspace
    app, item, path = prepare(client)
    assert upload_general(client).status_code == 200
    assert client.post(f"/api/applications/{app['id']}/documents", data={'document_type': 'COVER_LETTER'},
                       files={'file': ('letter.txt', b'Interested in data engineering', 'text/plain')}).status_code == 201
    cv = upload_library_pdf(client, 'data-cv.pdf', b'Selected CV experience')
    letter = upload_library_pdf(client, 'motivation.pdf', b'Selected motivation letter', 'COVER_LETTER')
    upload_library_pdf(client, 'other-cv.pdf', b'Unselected evidence')
    assert 'Selected CV experience' not in client.get(path + '/ai-request').text
    response = client.post(path + '/generate', headers=HEADERS,
                           json={'provider': provider, 'model': 'model-1', 'expected_revision': item['revision'],
                                 'library_document_ids': [cv, letter]})
    assert response.status_code == 200, response.text
    result = response.json()
    sent = captured[-1]
    content = sent['messages'][0]['content'] if provider == 'claude' else sent['input'][1]['content']
    evidence = json.loads(content)
    assert evidence['application']['requirements'] == 'Python and SQL'
    assert {doc['scope'] for doc in evidence['documents']} == {'library', 'application'}
    assert 'Selected CV experience' in content and 'Selected motivation letter' in content
    assert 'Interested in data engineering' in content
    assert 'Unselected evidence' not in content and 'General experience: Python' not in content
    assert 'private-mail-reference' not in content and 'private-token' not in response.text
    assert client.get(path + '/ai-results').json() == []
    unchanged = client.get(f"/api/applications/{app['id']}/work").json()['followups'][0]
    assert unchanged['body'] == item['body'] and unchanged['status'] == 'PREPARED'
    accepted = client.post(path + '/ai-results', json={'operation_id': result['operation_id'],
        'expected_revision': result['expected_revision'], 'status': 'revised_message',
        'subject': result['subject'], 'body': result['body'], 'library_document_ids': result['library_document_ids']})
    assert accepted.status_code == 200, accepted.text
    saved = client.get(f"/api/applications/{app['id']}/work").json()['followups'][0]
    assert saved['body'] == result['body'] and saved['status'] == 'PREPARED'


def test_copied_tailoring_request_is_bound_to_its_selected_documents(workspace):
    client, captured, _ = workspace
    _, item, path = prepare(client)
    cv = upload_library_pdf(client, 'selected.pdf', b'Private selected CV')
    scan = upload_library_pdf(client, 'scan.pdf', b'')
    payload = {'library_document_ids': [cv]}
    assert client.post(path + '/ai-request', json=payload).status_code == 403
    assert client.post(path + '/ai-request', headers={**HEADERS, 'Authorization': 'Bearer agent-token'},
                       json=payload).status_code == 403
    assert client.post(path + '/ai-request', headers=HEADERS, json={'library_document_ids': [cv, cv]}).status_code == 422
    assert client.post(path + '/generate', headers=HEADERS, json={'provider': 'claude', 'model': 'model-1',
        'expected_revision': item['revision'], 'library_document_ids': [scan]}).status_code == 422
    assert captured == []
    copied = client.post(path + '/ai-request', headers=HEADERS, json=payload).json()
    assert copied['library_document_ids'] == [cv]
    assert copied['tailoring_evidence']['documents'][0]['text'] == 'Private selected CV'
    result = {'operation_id': copied['operation_id'], 'expected_revision': item['revision'],
              'status': 'revised_message', 'body': 'Tailored draft'}
    assert client.post(path + '/ai-results', json=result).status_code == 409
    assert client.delete(f'/api/documents/{cv}', headers=HEADERS).status_code == 204
    assert client.post(path + '/ai-results', json={**result, **payload}).status_code == 409
    assert client.get(path + '/ai-results').json() == []


def test_general_resume_replace_remove_and_stale_preview(workspace):
    client, _, _ = workspace
    _, item, path = prepare(client)
    assert upload_general(client).json()['filename'] == 'resume.txt'
    response = client.post(path + '/generate', headers=HEADERS,
                           json={'provider': 'claude', 'model': 'model-1', 'expected_revision': item['revision']})
    preview = response.json()
    assert upload_general(client, b'Different experience').status_code == 200
    stale = client.post(path + '/ai-results', json={'operation_id': preview['operation_id'],
        'expected_revision': item['revision'], 'status': 'revised_message', 'body': preview['body']})
    assert stale.status_code == 409
    assert upload_general(client, b'').status_code == 422
    assert client.get('/api/settings/general-resume').json()['filename'] == 'resume.txt'
    assert client.delete('/api/settings/general-resume').status_code == 403
    assert client.delete('/api/settings/general-resume', headers=HEADERS).status_code == 200
    assert client.get('/api/settings/general-resume').json() is None


def test_generation_requires_human_origin_and_rejects_stale_revision(workspace):
    client, captured, _ = workspace
    _, item, path = prepare(client)
    payload = {'provider': 'claude', 'model': 'model-1', 'expected_revision': item['revision']}
    assert client.post(path + '/generate', json=payload).status_code == 403
    assert client.post(path + '/generate', headers={**HEADERS, 'Authorization': 'Bearer agent-token'}, json=payload).status_code == 403
    assert client.post(path + '/generate', headers=HEADERS, json={**payload, 'expected_revision': 99}).status_code == 409
    assert captured == []


def test_generation_rejects_context_changed_during_provider_call(workspace):
    client, _, _ = workspace
    app, item, path = prepare(client)
    def change_context(*_args):
        with Session(client.app.state.engine) as session:
            record = session.get(Application, app['id'])
            record.requirements = 'New requirement'
            session.commit()
        return {'subject': 'Old', 'body': 'Outdated'}
    client.app.state.ai_connections.generate_followup = change_context
    response = client.post(path + '/generate', headers=HEADERS,
        json={'provider': 'claude', 'model': 'model-1', 'expected_revision': item['revision']})
    assert response.status_code == 409
    assert 'Outdated' not in response.text


def test_general_cv_survives_workspace_backup(workspace, tmp_path):
    client, _, data_dir = workspace
    assert upload_general(client).status_code == 200
    backup = tmp_path.parent / (tmp_path.name + '-backup')
    restored = tmp_path.parent / (tmp_path.name + '-restored')
    backup_workspace(data_dir, backup)
    restore_workspace(backup, restored)
    evidence = general_resume(restored)
    assert evidence['filename'] == 'resume.txt' and evidence['text'] == 'General experience: Python'


@pytest.mark.parametrize('kind', ['rate_limit', 'malformed', 'incomplete'])
def test_provider_failures_do_not_save_or_expose_provider_payload(workspace, kind):
    client, _, _ = workspace
    app, item, path = prepare(client)
    def transport(request):
        if request.method == 'GET':
            return httpx.Response(200, json={'data': [{'id': 'model-1', 'display_name': 'Model'}]})
        if kind == 'rate_limit':
            return httpx.Response(429, json={'error': {'type': 'rate_limit_error', 'message': 'private-provider-detail'}})
        if kind == 'incomplete':
            return httpx.Response(200, json={'stop_reason': 'max_tokens', 'content': [{'type': 'text', 'text': '{"body":"partial"}'}]})
        return httpx.Response(200, json={'stop_reason': 'end_turn', 'content': [{'type': 'text', 'text': 'not JSON'}]})
    client.app.state.ai_connections.transport = httpx.MockTransport(transport)
    response = client.post(path + '/generate', headers=HEADERS,
        json={'provider': 'claude', 'model': 'model-1', 'expected_revision': item['revision']})
    assert response.status_code == (429 if kind == 'rate_limit' else 409)
    assert 'private-provider-detail' not in response.text
    assert client.get(path + '/ai-results').json() == []
    assert client.get(f"/api/applications/{app['id']}/work").json()['followups'][0]['body'] == item['body']


@pytest.mark.parametrize('kind', ['interrupted', 'response.incomplete', 'response.failed', 'response.refusal.done'])
def test_chatgpt_incomplete_or_refused_stream_never_yields_a_preview(workspace, kind):
    client, _, _ = workspace
    _, item, path = prepare(client)
    def transport(request):
        if request.method == 'GET':
            return httpx.Response(200, json={'models': [{'slug': 'model-1', 'display_name': 'Model', 'visibility': 'list'}]})
        event = {'type': kind, 'response': {'error': {'code': 'subscription_sharing_usage_limit_exceeded'}}}
        return httpx.Response(200, text='' if kind == 'interrupted' else 'data: ' + json.dumps(event) + '\n\n')
    client.app.state.ai_connections.transport = httpx.MockTransport(transport)
    response = client.post(path + '/generate', headers=HEADERS,
        json={'provider': 'chatgpt', 'model': 'model-1', 'expected_revision': item['revision']})
    assert response.status_code in {409, 429, 503}
    assert client.get(path + '/ai-results').json() == []


def test_linked_email_evidence_is_bounded_and_only_reads_linked_gmail_messages():
    from app.followup_ai import linked_email_evidence
    class Mail:
        def __init__(self):
            self.ids = []
        def lookup(self, message_id):
            self.ids.append(message_id)
            if message_id == 'abc2':
                raise ValueError('private provider error')
            return {'headers': [{'name': 'Subject', 'value': 'Re: Engineer'}],
                    'text': 'Relevant conversation https://example.com/private-token ' + 'x' * 7000}
    mail = Mail()
    evidence, status = linked_email_evidence('\n'.join([
        'https://mail.google.com/mail/u/0/#all/abc1',
        'https://mail.google.com/mail/u/0/#all/abc1',
        'https://evil.example/#all/abc3',
        'https://mail.google.com/mail/u/0/#all/abc2',
    ]), mail)
    assert mail.ids == ['abc1', 'abc2']
    assert status == 'partial' and len(evidence) == 1
    assert evidence[0]['subject'] == 'Re: Engineer'
    assert len(evidence[0]['text']) <= 6000 and 'private-token' not in evidence[0]['text']


def test_general_template_generation_is_preview_only_and_uses_general_cv(workspace):
    client, captured, _ = workspace
    assert upload_general(client, b'General Python experience').status_code == 200
    before = client.get('/api/settings/general').json()
    payload = {'provider': 'claude', 'model': 'model-1', 'subject': 'Regarding {company}',
               'body': 'Hello {company}', 'language': 'English', 'tone': 'Brief', 'instructions': 'Be polite'}
    assert client.post('/api/settings/followup-template/generate', json=payload).status_code == 403
    response = client.post('/api/settings/followup-template/generate', headers=HEADERS, json=payload)
    assert response.status_code == 200, response.text
    sent = json.loads(captured[-1]['messages'][0]['content'])
    assert sent['template_mode'] is True and sent['prepared_message']['body'] == payload['body']
    assert 'General Python experience' in sent['documents'][0]['text']
    assert sent['variable_registry']
    assert client.get('/api/settings/general').json() == before


def test_generation_includes_linked_email_without_sending_its_reference(workspace):
    client, captured, _ = workspace
    class Mail:
        def lookup(self, message_id):
            assert message_id == 'abc1'
            return {'headers': [{'name': 'Subject', 'value': 'Your application'}],
                    'text': 'Thank you for applying for the data engineer role.'}
    client.app.state.mail_provider = Mail()
    response = client.post('/api/applications', json={'company': 'Acme', 'job_title': 'Engineer',
        'date_applied': '2026-10-01', 'email_reference': 'https://mail.google.com/mail/u/0/#all/abc1'})
    app = response.json()
    item = client.get(f"/api/applications/{app['id']}/work").json()['followups'][0]
    path = f"/api/applications/{app['id']}/followups/{item['id']}/generate"
    result = client.post(path, headers=HEADERS, json={'provider': 'claude', 'model': 'model-1', 'expected_revision': item['revision']})
    assert result.status_code == 200, result.text
    assert result.json()['email_count'] == 1
    evidence = json.loads(captured[-1]['messages'][0]['content'])
    assert evidence['linked_emails'][0]['text'].startswith('Thank you for applying')
    assert 'mail.google.com' not in json.dumps(evidence)


def test_refinement_instructions_are_per_request_and_not_saved(workspace):
    client, captured, _ = workspace
    app, item, path = prepare(client)
    payload = {'provider': 'claude', 'model': 'model-1', 'expected_revision': item['revision'],
               'refinement_instructions': 'Emphasize my Python experience and keep it brief.'}
    response = client.post(path + '/generate', headers=HEADERS, json=payload)
    assert response.status_code == 200, response.text
    evidence = json.loads(captured[-1]['messages'][0]['content'])
    assert evidence['refinement_instructions'] == payload['refinement_instructions']
    assert client.get(f"/api/applications/{app['id']}/work").json()['followups'][0]['instructions'] == item['instructions']
    assert client.post(path + '/generate', headers=HEADERS, json={**payload, 'refinement_instructions': 'x' * 12001}).status_code == 422
