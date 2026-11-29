"""OAuth, native secrets and the shared REST/MCP Gmail boundary, offline."""
import asyncio
import base64
from email import policy
from email.parser import BytesParser
import json
import time
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

from fastapi.testclient import TestClient
import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.google_connection import GoogleConnectionError, NativeSecretStore, SCOPES
from app.main import create_app
from app.mcp_server import create_mcp_server
from app.models import AgentCredential, ExternalConnection

from tests.support import MemorySecrets

ORIGIN = 'http://127.0.0.1:8000'


def test_recipient_metadata_keeps_reply_headers_and_delivery_date_without_fetching_body():
    from app.google_connection import GoogleMailProvider

    class Connection:
        def status(self):
            return {'capabilities': {'gmail_read': True, 'gmail_drafts': False}}

        def api(self, capability, method, path, **kwargs):
            assert capability == 'gmail_read' and method == 'GET'
            assert path == 'gmail/v1/users/me/messages/abc123'
            assert kwargs['params']['format'] == 'metadata'
            assert kwargs['params']['fields'] == 'id,internalDate,payload(headers)'
            assert 'Reply-To' in kwargs['params']['metadataHeaders']
            return httpx.Response(200, json={'id': 'abc123', 'internalDate': '1234',
                'payload': {'headers': [{'name': 'Reply-To', 'value': 'jobs@example.com'}]}})

    provider = GoogleMailProvider(Connection())
    assert provider.can_read_messages()  # Draft capability is unnecessary for research.
    result = provider.application_message_metadata('abc123')
    assert result == {'id': 'abc123', 'internal_date': '1234', 'headers': [{'name': 'Reply-To', 'value': 'jobs@example.com'}]}


@pytest.fixture
def google(tmp_path):
    store = MemorySecrets()
    state = {'nonce': '', 'subject': 'google-user-1', 'aud': 'test-client', 'iss': 'https://accounts.google.com',
             'refresh_status': 200, 'api_status': 200, 'scopes': list(SCOPES.values()), 'drafts': 0, 'calls': []}

    def handle(request):
        state['calls'].append((request.method, request.url.path, bytes(request.content)))
        if request.url.path == '/token':
            data = parse_qs(request.content.decode())
            if data['grant_type'] == ['refresh_token']:
                return httpx.Response(state['refresh_status'], json={'access_token': 'refreshed-secret', 'expires_in': 3600})
            assert data['code_verifier'][0]
            return httpx.Response(200, json={'access_token': 'access-secret', 'refresh_token': 'refresh-secret',
                'id_token': 'signed-token', 'scope': ' '.join(state['scopes']), 'expires_in': 3600})
        if state['api_status'] != 200:
            return httpx.Response(state['api_status'], json={'error': state.get('api_error', 'private error access-secret')})
        if request.url.path.endswith('/drafts'):
            state['drafts'] += 1
            if state.get('draft_timeout'):
                raise httpx.ReadTimeout('private refresh-secret')
            return httpx.Response(200, json={'id': 'draft-1'})
        if request.url.path.endswith('/messages'):
            return httpx.Response(200, json={'messages': [{'id': 'abcdef', 'threadId': '123'}]})
        if '/messages/' in request.url.path:
            return httpx.Response(200, json={'id': 'abcdef', 'payload': {'mimeType': 'text/plain',
                'headers': [{'name': 'Subject', 'value': 'Application received'}, {'name': 'X-Private', 'value': 'omit'}],
                'body': {'data': base64.urlsafe_b64encode(b'Hello applicant').decode()}}})
        if request.url.path.startswith('/upload/drive/'):
            boundary = request.headers['content-type'].split('boundary=')[1]
            state['encrypted'] = request.content.split(b'Content-Type: application/octet-stream\r\n\r\n')[1].split(('\r\n--' + boundary).encode())[0]
            assert b'appDataFolder' in request.content
            return httpx.Response(200, json={'id': 'test-object'})
        if '/drive/v3/files/' in request.url.path:
            return httpx.Response(204) if request.method == 'DELETE' else httpx.Response(200, content=state['encrypted'])
        raise AssertionError(str(request.url))

    def identity(token, audience):
        assert token == 'signed-token' and audience == 'test-client'
        return {'iss': state['iss'], 'aud': state['aud'], 'sub': state['subject'], 'email': 'owner@example.com',
                'email_verified': True, 'nonce': state['nonce']}

    settings = Settings(app_data_dir=tmp_path, google_client_id='test-client',
        google_redirect_uri=ORIGIN + '/api/connections/google/callback', _env_file=None)
    app = create_app(settings, google_store=store, google_transport=httpx.MockTransport(handle), google_verifier=identity)
    with TestClient(app, base_url=ORIGIN) as client:
        token = client.post('/api/settings/agent/token').json()['token']
        client.put('/api/settings/agent/permissions', json={key: True for key in ('read', 'create', 'edit', 'draft', 'tasks', 'interviews')})
        yield client, app, settings, store, state, token


def begin(google, capabilities=None):
    client, _, _, _, state, _ = google
    result = client.post('/api/connections/google/start', json={'capabilities': capabilities or list(SCOPES)}, headers={'Origin': ORIGIN})
    assert result.status_code == 200, result.text
    params = parse_qs(urlsplit(result.json()['authorization_url']).query)
    state['nonce'] = params['nonce'][0]
    assert params['code_challenge_method'] == ['S256'] and 'include_granted_scopes' not in params
    return params


def finish(google, params):
    return google[0].get('/api/connections/google/callback', params={'state': params['state'][0], 'code': 'authorization-code'}, follow_redirects=False)


def connect(google, capabilities=None):
    assert finish(google, begin(google, capabilities)).status_code == 200


def test_account_connection_does_not_require_gmail_or_drive_permissions(google):
    client, _, _, _, state, _ = google
    started = client.post('/api/connections/google/start', json={'capabilities': []}, headers={'Origin': ORIGIN})
    assert started.status_code == 200
    parameters = parse_qs(urlsplit(started.json()['authorization_url']).query)
    assert set(parameters['scope'][0].split()) == {'openid', 'email'}
    state['nonce'] = parameters['nonce'][0]
    state['scopes'] = []
    returned = finish(google, parameters)
    assert returned.status_code == 200
    assert returned.headers['content-type'].startswith('text/html')
    assert returned.headers['cache-control'] == 'no-store'
    assert returned.headers['referrer-policy'] == 'no-referrer'
    assert 'location' not in returned.headers
    assert '/google-return.js' in returned.text
    assert 'href="/#/settings?tab=connections"' in returned.text
    assert parameters['state'][0] not in returned.text
    script = client.get('/google-return.js')
    assert script.status_code == 200 and script.headers['content-type'].startswith('application/javascript')
    assert script.headers['cache-control'] == 'no-store'
    assert "window.location.replace('/#/settings?tab=connections')" in script.text
    status = client.get('/api/connections').json()['google']
    assert status['status'] == 'CONNECTED' and status['email'] == 'owner@example.com'
    assert status['capabilities'] == {'drive': False, 'gmail_read': False, 'gmail_drafts': False}
    assert call(google, 'search_mail', {'query': 'x'}).status_code == 409


def call(google, operation, args=None):
    return google[0].post('/api/agent/tools/' + operation, json=args or {}, headers={'Authorization': 'Bearer ' + google[-1]})


def test_google_once_shared_by_two_mcp_clients_permissions_and_rotation(google):
    client, app, settings, store, state, token = google
    connect(google)
    provider = app.state.mail_provider
    servers = [create_mcp_server(settings, token, mail_provider=provider) for _ in range(2)]
    for server in servers:
        result = json.loads(asyncio.run(server.call_tool('search_mail', {'query': 'subject:application'}))[0].text)
        assert result['messages'][0]['id'] == 'abcdef'
    message = call(google, 'get_mail_message', {'message_id': 'abcdef'}).json()
    assert message['text'] == 'Hello applicant' and len(message['headers']) == 1
    assert message['untrusted_content']
    client.put('/api/settings/agent/permissions', json={'read': False})
    for operation in ('search_mail', 'list_applications'):
        assert call(google, operation, {'query': 'x'}).status_code == 403
    from mcp.server.fastmcp.exceptions import ToolError
    for server in servers:
        with pytest.raises(ToolError, match='PERMISSION_DENIED'):
            asyncio.run(server.call_tool('search_mail', {'query': 'x'}))
    client.post('/api/settings/agent/token')
    for server in servers:
        with pytest.raises(ToolError, match='INVALID_TOKEN'):
            asyncio.run(server.call_tool('get_tracker_info', {}))
    assert client.get('/api/connections').json()['google']['status'] == 'CONNECTED'
    assert len(store.values) == 1
    with Session(app.state.engine) as session:
        assert len(list(session.scalars(select(AgentCredential)))) == 1
    public = client.get('/api/connections').text + client.get('/api/integrations').text
    assert all(secret not in public for secret in ['access-secret', 'refresh-secret', 'secret_reference'])
    assert all('/send' not in path for _, path, _ in state['calls'])


@pytest.mark.parametrize('kind', ['state', 'browser', 'nonce', 'issuer', 'audience', 'expired'])
def test_oauth_rejects_invalid_link_context_and_identity(google, kind):
    client, app, _, store, state, _ = google
    params = begin(google)
    if kind == 'state':
        params['state'] = ['wrong']
    elif kind == 'browser':
        client.cookies.clear()
    elif kind == 'nonce':
        state['nonce'] = 'wrong'
    elif kind == 'issuer':
        state['iss'] = 'https://attacker.example'
    elif kind == 'audience':
        state['aud'] = 'wrong-client'
    elif kind == 'expired':
        app.state.google.login.sessions.clock = lambda: float('inf')
    assert finish(google, params).status_code == 409
    assert not store.values
    assert not client.get('/api/connections').json()['google']['capabilities']['gmail_read']


def test_reauthorization_pins_account_and_invalidates_old_attempts(google):
    client, _, _, _, state, _ = google
    connect(google, ['gmail_read'])
    params = begin(google)
    state['subject'] = 'other-account'
    assert finish(google, params).status_code == 409
    assert client.get('/api/connections').json()['google']['capabilities'] == {'drive': False, 'gmail_read': True, 'gmail_drafts': False}
    state['subject'] = 'google-user-1'
    old = begin(google)
    latest = begin(google)
    assert finish(google, old).status_code == 409
    assert finish(google, latest).status_code == 200
    assert finish(google, latest).status_code == 409
    pending = begin(google)
    assert client.post('/api/connections/google/disconnect', headers={'Origin': ORIGIN}).status_code == 200
    assert finish(google, pending).status_code == 409
    assert call(google, 'list_applications').status_code == 200


def test_refused_and_revoked_scopes_and_locked_store_keep_offline_app(google):
    client, app, _, store, state, _ = google
    state['scopes'] = [SCOPES['gmail_read']]
    connect(google)
    status = client.get('/api/connections').json()['google']
    assert status['status'] == 'PARTIAL' and not status['capabilities']['gmail_drafts']
    state['api_status'] = 403
    assert call(google, 'search_mail', {'query': 'x'}).status_code == 409
    assert not client.get('/api/connections').json()['google']['capabilities']['gmail_read']
    store.fail = True
    assert client.get('/api/connections').json()['google']['status'] == 'CREDENTIALS_UNAVAILABLE'
    assert client.post('/api/connections/google/start', json={'capabilities': ['drive']}, headers={'Origin': ORIGIN}).status_code == 409
    assert call(google, 'list_applications').status_code == 200
    assert client.get('/api/health').status_code == 200
    store.fail = False
    state['api_status'], state['scopes'] = 200, list(SCOPES.values())
    connect(google)
    for value in store.values.values():
        value['expires_at'] = 0
    state['refresh_status'] = 400
    assert call(google, 'search_mail', {'query': 'x'}).status_code == 409
    assert client.get('/api/connections').json()['google']['status'] == 'RECONNECT_REQUIRED'
    reconnect = client.get('/api/connections').json()['google']
    assert reconnect['reconnect_capabilities'] == list(SCOPES)
    assert not any(reconnect['capabilities'].values())
    assert 'revoked or expired' in reconnect['message']
    assert call(google, 'list_applications').status_code == 200
    assert not app.state.mail_provider.is_connected()


@pytest.mark.parametrize(('capability', 'api_name'), [('gmail_read', 'Gmail'), ('drive', 'Google Drive')])
def test_disabled_google_api_preserves_granted_capabilities_and_can_retry(google, capability, api_name):
    client, app, _, _, state, _ = google
    connect(google, [capability])
    state['api_status'] = 403
    state['api_error'] = {'errors': [{'reason': 'accessNotConfigured'}],
                          'details': [{'reason': 'SERVICE_DISABLED'}], 'message': 'private provider details'}
    with pytest.raises(GoogleConnectionError, match=f'Enable the {api_name} API') as caught:
        app.state.google.api(capability, 'GET', 'gmail/v1/users/me/messages')
    assert caught.value.kind == 'setup_required' and 'private' not in str(caught.value)
    status = client.get('/api/connections').json()['google']
    assert status['status'] == 'CONNECTED' and status['capabilities'][capability]
    state['api_status'] = 200
    assert app.state.google.api(capability, 'GET', 'gmail/v1/users/me/messages').status_code == 200


def test_connection_management_requires_origin_host_and_cannot_be_agent_tool(google):
    client, _, _, _, _, _ = google
    payload = {'capabilities': ['gmail_read']}
    assert client.post('/api/connections/google/start', json=payload).status_code == 403
    assert client.post('/api/connections/google/start', json=payload, headers={'Origin': 'https://evil.example'}).status_code == 403
    assert client.post('/api/connections/google/start', json=payload, headers={'Origin': ORIGIN, 'Host': 'evil.example'}).status_code == 421
    assert call(google, 'google_disconnect').status_code == 404


def test_encrypted_drive_appdata_roundtrip_and_cleanup(google):
    connect(google, ['drive'])
    client, _, _, _, state, _ = google
    key = base64.urlsafe_b64encode(bytes(range(32))).decode()
    result = client.post('/api/connections/google/drive-test', json={'recovery_key': key}, headers={'Origin': ORIGIN})
    assert result.status_code == 200, result.text
    assert result.json()['verified'] and result.json()['deleted']
    assert len(state['encrypted']) == 60
    assert state['calls'][-1][:2] == ('DELETE', '/drive/v3/files/test-object')
    assert key not in result.text
    assert client.post('/api/connections/google/drive-test', json={'recovery_key': 'x' * 44}, headers={'Origin': ORIGIN}).status_code == 409


def test_native_store_rejects_plaintext_fallback_and_backend_failures(tmp_path, monkeypatch):
    import keyring
    class Plaintext:
        def set_password(self, *args):
            raise AssertionError('must not write')
    monkeypatch.setattr(keyring, 'get_keyring', lambda: Plaintext())
    with pytest.raises(GoogleConnectionError, match='native OS credential store'):
        NativeSecretStore(tmp_path).backend()


def test_real_signature_validator_rejects_expired_wrong_audience_and_forged_tokens(monkeypatch):
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.hazmat.primitives import serialization
    from google.auth import crypt, jwt
    from app.google_connection import verify_identity
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    private = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    public = key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode()
    def certificate_request(*args, **kwargs):
        assert kwargs['timeout'] == 10 and kwargs['follow_redirects'] is False
        return httpx.Response(200, json={'key-1': public})
    monkeypatch.setattr('app.google_identity.httpx.get', certificate_request)
    signer = crypt.RSASigner.from_string(private, key_id='key-1')
    claims = {'iss': 'https://accounts.google.com', 'aud': 'test-client', 'sub': 'user', 'iat': int(time.time()), 'exp': int(time.time()) + 300}
    signed = jwt.encode(signer, claims).decode()
    assert verify_identity(signed, 'test-client')['sub'] == 'user'
    # Google's freshly issued token must tolerate a small local clock offset.
    assert verify_identity(jwt.encode(signer, {**claims, 'iat': int(time.time()) + 30}).decode(), 'test-client')['sub'] == 'user'
    for token, audience in [(signed, 'wrong-client'), (jwt.encode(signer, {**claims, 'iat': 1, 'exp': 2}).decode(), 'test-client'), (signed[:-10] + 'invalid', 'test-client')]:
        with pytest.raises(GoogleConnectionError, match='identity verification failed'):
            verify_identity(token, audience)


def test_callback_log_redacts_codes_and_state():
    import logging
    from app.google_connection import CallbackLogFilter
    record = logging.LogRecord('uvicorn.access', logging.INFO, '', 0, '%s - "%s %s HTTP/%s" %d',
        ('127.0.0.1', 'GET', '/api/connections/google/callback?code=private-code&state=private-state', '1.1', 303), None)
    assert CallbackLogFilter().filter(record)
    assert 'private-code' not in record.getMessage() and 'private-state' not in record.getMessage()
    from uvicorn.logging import AccessFormatter
    formatted = AccessFormatter(fmt='%(request_line)s %(status_code)s', use_colors=False).format(record)
    assert 'private-code' not in formatted and 'private-state' not in formatted
    assert '/api/connections/google/callback?[redacted]' in formatted
    assert len(record.args) == 5


def test_callback_verification_failure_returns_to_settings_without_exposing_secrets(google):
    client, app, _, store, _, _ = google
    params = begin(google)
    def unavailable(*args):
        raise GoogleConnectionError('Google signing certificates could not be reached.', kind='unavailable')
    app.state.google.verifier = unavailable
    response = finish(google, params)
    assert response.status_code == 409
    assert response.headers['content-type'].startswith('text/html')
    assert 'google_error=' in response.text and '/google-return.js' in response.text
    assert response.headers['referrer-policy'] == 'no-referrer'
    assert response.headers['cache-control'] == 'no-store'
    assert all(value not in response.text for value in (params['state'][0], 'authorization-code', 'signed-token'))
    assert not store.values


def test_google_credentials_survive_service_recreation_and_refresh_without_consent(google):
    from app.google_connection import GoogleConnection
    client, app, settings, store, state, _ = google
    connect(google, ['gmail_read'])
    before = dict(store.values)
    for secret in store.values.values():
        secret['expires_at'] = 0
    replacement = GoogleConnection(app.state.engine, settings, store=store, transport=app.state.google.transport)
    assert replacement.status()['capabilities']['gmail_read']
    assert replacement.api('gmail_read', 'GET', 'gmail/v1/users/me/messages').status_code == 200
    assert set(store.values) == set(before)
    assert next(iter(store.values.values()))['refresh_token'] == 'refresh-secret'
    assert len([call for call in state['calls'] if call[1] == '/token']) == 2


@pytest.mark.parametrize('entry', ['status', 'access', 'activity'])
def test_two_week_inactivity_blocks_workers_and_cannot_be_renewed_after_expiry(google, entry):
    from datetime import timedelta
    from app.models import utc_now
    client, app, _, store, state, _ = google
    connect(google, ['gmail_read'])
    cutoff = utc_now() - timedelta(days=14)
    with Session(app.state.engine) as session:
        session.get(ExternalConnection, 1).last_used_at = cutoff
        session.commit()
    before = len(state['calls'])
    if entry == 'access':
        with pytest.raises(GoogleConnectionError, match='reauthorization'):
            app.state.google.access_token('gmail_read')
    elif entry == 'activity':
        assert client.post('/api/connections/google/activity', headers={'Origin': ORIGIN}).status_code == 204
    status = client.get('/api/connections').json()['google']
    assert status['status'] == 'RECONNECT_REQUIRED'
    assert status['reconnect_capabilities'] == ['gmail_read']
    assert not status['capabilities']['gmail_read']
    assert 'two weeks' in status['message']
    assert len(state['calls']) == before
    assert store.values  # Reconnection failure must not erase the previous credential.


def test_foreground_activity_renews_deadline_but_provider_calls_and_polling_do_not(google):
    from datetime import timedelta
    from app.models import utc_now
    client, app, _, _, _, _ = google
    connect(google, ['gmail_read'])
    previous = utc_now() - timedelta(days=13)
    with Session(app.state.engine) as session:
        session.get(ExternalConnection, 1).last_used_at = previous
        session.commit()
    app.state.google.api('gmail_read', 'GET', 'gmail/v1/users/me/messages')
    client.get('/api/connections')
    with Session(app.state.engine) as session:
        assert session.get(ExternalConnection, 1).last_used_at == previous
    assert client.post('/api/connections/google/activity').status_code == 403
    assert client.post('/api/connections/google/activity', headers={'Origin': ORIGIN}).status_code == 204
    with Session(app.state.engine) as session:
        assert session.get(ExternalConnection, 1).last_used_at > previous


def test_revoked_capability_keeps_original_reconnect_choices(google):
    client, app, _, _, state, _ = google
    connect(google, ['gmail_read'])
    state['api_status'] = 403
    with pytest.raises(GoogleConnectionError):
        app.state.google.api('gmail_read', 'GET', 'gmail/v1/users/me/messages')
    status = client.get('/api/connections').json()['google']
    assert status['status'] == 'PARTIAL' and not status['capabilities']['gmail_read']
    assert status['reconnect_capabilities'] == ['gmail_read']


def test_new_consent_after_inactivity_is_not_invalidated_by_background_access(google):
    from datetime import timedelta
    from app.models import utc_now
    _, app, _, _, _, _ = google
    connect(google, ['gmail_read'])
    with Session(app.state.engine) as session:
        session.get(ExternalConnection, 1).last_used_at = utc_now() - timedelta(days=15)
        session.commit()
    pending = begin(google, ['gmail_read'])
    with pytest.raises(GoogleConnectionError):
        app.state.google.access_token('gmail_read')
    assert finish(google, pending).status_code == 200
    assert app.state.google.status()['capabilities']['gmail_read']


def test_human_followup_drafts_saved_message_with_google_grant_and_without_agent(google):
    client, _, _, _, state, _ = google
    application = client.post('/api/applications', json={'company': 'Example', 'job_title': 'Engineer', 'date_applied': '2026-10-18', 'email_reference': 'mail'}).json()
    item = client.get(f"/api/applications/{application['id']}/work").json()['followups'][0]
    path = f"/api/applications/{application['id']}/followups/{item['id']}"
    item = client.patch(path, json={'recipient_email': 'recruiter@example.com', 'subject': 'Follow up', 'body': 'Saved message', 'expected_revision': item['revision']}).json()
    payload = {'expected_revision': item['revision']}
    assert client.get('/api/followups/agent-status').json()['can_draft'] is False
    assert client.post(path + '/draft', json=payload).status_code == 422
    assert state['drafts'] == 0

    connect(google)
    assert client.get('/api/integrations').json()['mail']['connected'] is True
    assert client.post(path + '/draft', json={'expected_revision': item['revision'] - 1}).status_code == 409
    first = client.post(path + '/draft', json=payload)
    assert first.status_code == 200, first.text
    assert first.json()['location'] == 'MAILBOX'
    assert client.post(path + '/draft', json=payload).json() == first.json()
    writes = [call for call in state['calls'] if call[0] == 'POST' and '/gmail/' in call[1]]
    assert [url for _, url, _ in writes] == ['/gmail/v1/users/me/drafts']
    raw = json.loads(writes[0][2])['message']['raw']
    message = BytesParser(policy=policy.default).parsebytes(base64.urlsafe_b64decode(raw))
    assert (str(message['To']), str(message['Subject']), message.get_content().strip()) == (
        'recruiter@example.com', 'Follow up', 'Saved message',
    )
    current = client.get(f"/api/applications/{application['id']}/work").json()['followups'][0]
    assert (current['revision'], current['status']) == (item['revision'], 'PREPARED')


def test_google_draft_receipt_prevents_duplicate_side_effects_and_payload_reuse(google):
    client, app, _, _, state, _ = google
    connect(google)
    application = client.post('/api/applications', json={'company': 'Example', 'job_title': 'Engineer', 'date_applied': '2026-10-18', 'email_reference': 'mail'}).json()
    item = client.get(f"/api/applications/{application['id']}/work").json()['followups'][0]
    item = client.patch(f"/api/applications/{application['id']}/followups/{item['id']}", json={'recipient_email': 'recruiter@example.com', 'subject': 'Follow up', 'body': 'Hello', 'expected_revision': item['revision']}).json()
    args = {'application_id': application['id'], 'followup_id': item['id'], 'content': 'Hello', 'expected_revision': item['revision'], 'idempotency_key': 'one-draft'}
    first = call(google, 'draft_followup', args)
    assert first.status_code == 200, first.text
    assert call(google, 'draft_followup', args).json() == first.json()
    assert state['drafts'] == 1
    assert call(google, 'draft_followup', {**args, 'content': 'Different'}).status_code == 409
    assert call(google, 'draft_followup', {**args, 'idempotency_key': 'stale', 'expected_revision': item['revision'] - 1}).status_code in {409, 422}
    current = client.get(f"/api/applications/{application['id']}/work").json()['followups'][0]
    assert current['status'] == 'PREPARED'
    state['draft_timeout'] = True
    uncertain = {**args, 'expected_revision': current['revision'], 'idempotency_key': 'uncertain'}
    failure = call(google, 'draft_followup', uncertain)
    assert failure.status_code == 409 and 'refresh-secret' not in failure.text
    state['draft_timeout'] = False
    assert call(google, 'draft_followup', uncertain).status_code == 409
    assert state['drafts'] == 2
    client.put('/api/settings/agent/permissions', json={'read': True, 'draft': False})
    assert call(google, 'draft_followup', args).status_code == 403
    assert call(google, 'search_mail', {'query': 'x'}).status_code == 200
