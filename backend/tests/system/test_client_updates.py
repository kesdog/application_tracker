import base64
import hashlib
import io
import json
import threading

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from app.config import Settings
from app.desktop_updates import DesktopUpdates, update_router, validate_download_url
from app.update_protocol import canonical, verify_feed, version_key


def offer(client='desktop', platform='windows', architecture='x64', data=b'synthetic installer'):
    suffix = 'apk' if client == 'android' else 'exe'
    name = f'ApplicationTracker-99.0.0-{platform}-{architecture}.{suffix}'
    return {'schema': 1, 'client': client, 'platform': platform, 'architecture': architecture,
        'version': '99.0.0', 'channel': 'stable', 'commit': 'a' * 40,
        'package_id': 'com.applicationtracker.phone' if client == 'android' else None,
        'version_code': 2 if client == 'android' else 0,
        'artifact': {'name': name, 'url': 'https://github.com/kesdog/application_tracker/releases/download/v99.0.0/' + name,
            'sha256': hashlib.sha256(data).hexdigest(), 'size': len(data)}}


def signed(payload, key):
    return {'payload': base64.b64encode(canonical(payload)).decode(), 'signature': base64.b64encode(key.sign(canonical(payload))).decode()}


def test_target_filter_verifies_signature_and_rejects_cross_client_artifacts():
    key = Ed25519PrivateKey.generate()
    public = base64.b64encode(key.public_key().public_bytes_raw()).decode()
    desktop = signed(offer(), key)
    assert verify_feed(desktop, public, 'desktop', 'windows', 'x64')['version'] == '99.0.0'
    with pytest.raises(ValueError, match='another client'):
        verify_feed(desktop, public, 'android', 'android', 'universal')
    android = signed(offer('android', 'android', 'universal'), key)
    with pytest.raises(ValueError, match='another client'):
        verify_feed(android, public, 'desktop', 'windows', 'x64')
    payload = offer(); payload['artifact']['url'] = 'https://example.test/installer.exe'
    with pytest.raises(ValueError, match='URL'):
        verify_feed(signed(payload, key), public, 'desktop', 'windows', 'x64')
    desktop['payload'] = base64.b64encode(canonical(offer()) + b' ').decode()
    with pytest.raises(ValueError, match='signature'):
        verify_feed(desktop, public, 'desktop', 'windows', 'x64')


def test_stable_versions_do_not_offer_prereleases_or_lexicographic_downgrades():
    assert version_key('1.10.0') > version_key('1.9.9')
    assert version_key('2.0.0') > version_key('2.0.0-rc.3')
    key = Ed25519PrivateKey.generate(); public = base64.b64encode(key.public_key().public_bytes_raw()).decode()
    payload = offer(); payload['channel'] = 'preview'
    with pytest.raises(ValueError, match='stable'):
        verify_feed(signed(payload, key), public, 'desktop', 'windows', 'x64')


def test_startup_check_only_presents_the_verified_desktop_offer(tmp_path, monkeypatch):
    import app.desktop_updates as desktop_module
    key = Ed25519PrivateKey.generate(); public = base64.b64encode(key.public_key().public_bytes_raw()).decode()
    (tmp_path / 'packaging').mkdir()
    (tmp_path / 'packaging/update-public-key.json').write_text(json.dumps({'public_key': public}))
    monkeypatch.setattr(desktop_module, 'PROJECT_ROOT', tmp_path)
    launched = []
    service = DesktopUpdates(Settings(app_data_dir=tmp_path, _env_file=None), lambda: launched.append('stop'),
        fetch=lambda _: io.BytesIO(json.dumps(signed(offer(), key)).encode()), launch=lambda *args: launched.append('install'), enabled=True)
    service.check()
    assert service.status()['version'] == '99.0.0' and launched == []
    service.offer = None
    service.fetch = lambda _: io.BytesIO(json.dumps(signed(offer('android', 'android', 'universal'), key)).encode())
    service.check()
    assert service.status()['version'] is None and launched == []


def test_install_requires_explicit_choice_and_verified_hash_before_handoff(tmp_path):
    calls = []; stopped = threading.Event()
    service = DesktopUpdates(Settings(app_data_dir=tmp_path, _env_file=None), stopped.set,
        fetch=lambda _: io.BytesIO(b'synthetic installer'), launch=lambda *args, **kwargs: calls.append(args), enabled=True)
    service.offer = offer()
    assert calls == [] and not stopped.is_set()
    service.install(service.offer)
    assert len(calls) == 1 and stopped.is_set()
    assert '-ExpectedHash' in calls[0][0]
    assert '-BackupDirectory' in calls[0][0]
    bad = DesktopUpdates(Settings(app_data_dir=tmp_path, _env_file=None), stopped.clear,
        fetch=lambda _: io.BytesIO(b'tampered'), launch=lambda *args, **kwargs: calls.append(args), enabled=True)
    bad.install(offer())
    assert len(calls) == 1
    assert bad.status()['error'] and (tmp_path / 'updates').is_dir()


def test_later_and_skip_are_separate_and_browser_actions_require_local_origin(tmp_path):
    settings = Settings(app_data_dir=tmp_path, _env_file=None)
    service = DesktopUpdates(settings, lambda: None, enabled=True)
    service.offer = offer()
    app = FastAPI(); app.include_router(update_router(service, 'http://127.0.0.1:8000'))
    with TestClient(app) as client:
        request = {'action': 'skip', 'version': '99.0.0'}
        assert client.post('/api/desktop-update', json=request).status_code == 403
        assert client.post('/api/desktop-update', json={**request, 'version': '98.0.0'}, headers={'Origin': 'http://127.0.0.1:8000'}).status_code == 409
        assert client.post('/api/desktop-update', json={**request, 'action': 'later'}, headers={'Origin': 'http://127.0.0.1:8000'}).status_code == 200
        assert not service.preferences.exists()
        service.offer = offer()
        assert client.post('/api/desktop-update', json=request, headers={'Origin': 'http://127.0.0.1:8000'}).status_code == 200
    assert DesktopUpdates(settings, lambda: None).skipped == '99.0.0'


@pytest.mark.parametrize('url', ['http://github.com/a', 'https://github.com.evil.test/a', 'https://user:pass@github.com/a', 'https://github.com:444/a'])
def test_download_redirects_cannot_switch_to_an_untrusted_origin(url):
    with pytest.raises(ValueError):
        validate_download_url(url)
