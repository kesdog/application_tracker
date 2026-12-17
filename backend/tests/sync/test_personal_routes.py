from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from sync_support import ObjectStore, MemorySecrets


def test_private_sync_controls_require_human_origin_and_do_not_expose_record_contents(tmp_path):
    origin = 'http://127.0.0.1:8000'
    app = create_app(Settings(app_data_dir=tmp_path, _env_file=None), google_store=MemorySecrets(),
        sync_store=MemorySecrets(), sync_transport=ObjectStore(), sync_background=False)
    with TestClient(app, base_url=origin) as client:
        status = client.get('/api/sync/personal/status')
        assert status.status_code == 200 and status.headers['cache-control'] == 'no-store'
        assert status.json()['enabled'] is False
        endpoint = '/api/sync/personal/settings'
        assert client.put(endpoint, json={'enabled': True}, headers={'Origin': origin}).status_code == 409
        app.state.sync.initialize('Desktop')
        assert client.put(endpoint, json={'enabled': True}, headers={'Origin': 'https://other.example'}).status_code == 403
        assert client.get('/api/sync/personal/status', headers={'Authorization': 'Bearer agent'}).status_code == 403
        assert client.put(endpoint, json={'enabled': True}, headers={'Origin': origin}).json()['enabled'] is True
        assert client.get('/api/sync/personal/conflicts').json() == []
        assert client.put(endpoint, json={'enabled': False}, headers={'Origin': origin}).json()['enabled'] is False
