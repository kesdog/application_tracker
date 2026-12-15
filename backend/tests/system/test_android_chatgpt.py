"""Exercise the experimental Android callback with a synthetic OAuth provider."""
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx

from app.ai_connections import AIConnections, REFERENCE
from app.android_chatgpt import AndroidChatGPTLogin
from app.config import Settings
from tests.support import MemorySecrets


def test_loopback_callback_requires_matching_state_and_saves_verified_account(tmp_path):
    store = MemorySecrets()
    service = AIConnections(Settings(app_data_dir=tmp_path, _env_file=None), store)
    login = AndroidChatGPTLogin(service, lifetime=10)
    params = parse_qs(urlsplit(login.start(None)['authorization_url']).query)
    callback = params['redirect_uri'][0]
    assert urlsplit(callback).hostname == '127.0.0.1'
    requests = []

    def exchange(request):
        requests.append(parse_qs(request.content.decode()))
        return httpx.Response(200, json={'access_token': 'private-token', 'id_token': 'signed-id',
            'token_type': 'Bearer', 'expires_in': 3600, 'scope': 'openid chatgpt.tokens.use.direct'})

    service.transport = httpx.MockTransport(exchange)
    service.verifier = lambda token, audience, nonce: (
        {'sub': 'verified-person', 'email': 'person@example.test'}
        if (token, audience, nonce) == ('signed-id', 'issued-client', params['nonce'][0]) else {})
    try:
        with httpx.Client(trust_env=False) as browser:
            bad = browser.get(callback, params={'state': 'wrong', 'code': 'secret-code', 'client_id': 'issued-client'})
            assert bad.status_code == 400
            assert 'secret-code' not in bad.text and not requests
            good = browser.get(callback, params={'state': params['state'][0], 'code': 'secret-code', 'client_id': 'issued-client'})
            assert good.status_code == 200 and 'connected' in good.text
            assert 'secret-code' not in good.text and 'private-token' not in good.text
        assert requests[0]['redirect_uri'] == [callback]
        assert requests[0]['code_verifier'] and requests[0]['client_id'] == ['issued-client']
        assert store.get(REFERENCE)['accounts']['issued-client']['subject'] == 'verified-person'
        assert service.status()['chatgpt']['can_use']
    finally:
        login.close()


def test_cancelled_callback_does_not_exchange_or_save_credentials(tmp_path):
    store = MemorySecrets()
    service = AIConnections(Settings(app_data_dir=tmp_path, _env_file=None), store)
    login = AndroidChatGPTLogin(service, lifetime=10)
    params = parse_qs(urlsplit(login.start(None)['authorization_url']).query)
    try:
        with httpx.Client(trust_env=False) as browser:
            response = browser.get(params['redirect_uri'][0] + '?' + urlencode({'state': params['state'][0], 'error': 'access_denied'}))
        assert response.status_code == 200 and 'did not complete' in response.text
        assert not service.status()['chatgpt']['connected']
    finally:
        login.close()
