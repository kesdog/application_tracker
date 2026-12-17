"""OAuth must bind its callback in the browser that actually performs sign-in."""
from urllib.parse import parse_qs, urlsplit

from fastapi.testclient import TestClient
import pytest

from app.browser_signin import BrowserSignIn, BrowserSignInRequest
from app.config import Settings
from app.google_connection import COOKIE
from app.human_auth import digest
from app.main import create_app
from tests.support import MemorySecrets

ORIGIN = 'http://127.0.0.1:8000'


def test_default_browser_creates_its_own_oauth_binding_and_ticket_is_one_use(tmp_path, monkeypatch):
    opened = []
    monkeypatch.setattr('app.browser_signin.webbrowser.open', lambda url: opened.append(url) or True)
    settings = Settings(app_data_dir=tmp_path, google_client_id='fixture.apps.googleusercontent.com',
        google_redirect_uri=ORIGIN + '/api/connections/google/callback', _env_file=None)
    app = create_app(settings, google_store=MemorySecrets(), sync_background=False)
    with TestClient(app, base_url=ORIGIN) as embedded:
        response = embedded.post('/api/connections/browser/start', json={'provider': 'google', 'capabilities': ['drive']}, headers={'Origin': ORIGIN})
        assert response.json() == {'browser_opened': True}
        assert COOKIE not in embedded.cookies
        assert len(opened) == 1 and opened[0].startswith(ORIGIN + '/api/connections/browser/')
        # A separate cookie jar models the operating system's default browser.
        embedded.cookies.clear()
        started = embedded.get(opened[0], follow_redirects=False)
        assert started.status_code == 303
        assert started.headers['cache-control'] == 'no-store'
        binding = embedded.cookies.get(COOKIE)
        assert binding and 'HttpOnly' in started.headers['set-cookie']
        params = parse_qs(urlsplit(started.headers['location']).query)
        assert params['scope'] == ['openid email https://www.googleapis.com/auth/drive.appdata']
        claims = app.state.google.login.sessions.consume(params['state'][0], binding, digest('local'))
        assert claims.capabilities == ['drive']
        assert embedded.get(opened[0], follow_redirects=False).status_code == 409


def test_browser_launcher_rejects_cross_origin_agents_and_unknown_providers(tmp_path, monkeypatch):
    opened = []
    monkeypatch.setattr('app.browser_signin.webbrowser.open', lambda url: opened.append(url) or True)
    app = create_app(Settings(app_data_dir=tmp_path, _env_file=None), google_store=MemorySecrets(), sync_background=False)
    with TestClient(app, base_url=ORIGIN) as client:
        endpoint = '/api/connections/browser/start'
        assert client.post(endpoint, json={'provider': 'google'}, headers={'Origin': 'https://other.example'}).status_code == 403
        assert client.post(endpoint, json={'provider': 'google'}, headers={'Origin': ORIGIN, 'Authorization': 'Bearer agent'}).status_code == 403
        assert client.post(endpoint, json={'provider': 'other'}, headers={'Origin': ORIGIN}).status_code == 422
        assert not opened


def test_expired_ticket_and_browser_launch_failure_cannot_begin_authorization():
    opened, now = [], [0]
    broker = BrowserSignIn(opener=lambda url: opened.append(url) or True, clock=lambda: now[0])
    broker.launch(ORIGIN, BrowserSignInRequest(provider='chatgpt', account='existing'))
    ticket = opened[0].rsplit('/', 1)[1]
    now[0] = 301
    with pytest.raises(ValueError, match='expired'):
        broker.consume(ticket)
    broken = BrowserSignIn(opener=lambda _url: False)
    with pytest.raises(ValueError, match='default browser could not open'):
        broken.launch(ORIGIN, BrowserSignInRequest(provider='google'))
    assert not broken.pending


def test_chatgpt_handoff_preserves_account_and_binds_cookie_in_default_browser(tmp_path, monkeypatch):
    from app.ai_connections import COOKIE as AI_COOKIE

    opened, starts = [], []
    monkeypatch.setattr('app.browser_signin.webbrowser.open', lambda url: opened.append(url) or True)
    app = create_app(Settings(app_data_dir=tmp_path, _env_file=None), google_store=MemorySecrets(), sync_background=False)
    with TestClient(app, base_url=ORIGIN) as client:
        def start(account, binding, owner):
            starts.append((account, binding, owner))
            return 'https://auth.openai.com/api/accounts/authorize'
        monkeypatch.setattr(app.state.ai_connections, 'start', start)
        assert client.post('/api/connections/browser/start', json={'provider': 'chatgpt', 'account': 'selected'},
            headers={'Origin': ORIGIN}).json()['browser_opened']
        assert not starts
        response = client.get(opened[0], follow_redirects=False)
        assert response.status_code == 303
        assert response.headers['location'] == 'https://auth.openai.com/api/accounts/authorize'
        assert starts == [('selected', client.cookies.get(AI_COOKIE), digest('local'))]
        assert 'Path=/api/connections/ai/chatgpt' in response.headers['set-cookie']
