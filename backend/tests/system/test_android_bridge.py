import json

import httpx
import pytest
from sqlalchemy.orm import Session

from app.android_bridge import open_android_local_bridge
from app.models import InvalidationEvent


@pytest.mark.asyncio
async def test_bridge_uses_full_local_workspace_without_a_server_or_google(tmp_path):
    workspace = tmp_path / 'workspace'
    payload = json.dumps({'company': 'Example', 'job_title': 'Engineer',
                          'date_applied': '2026-12-03', 'email_reference': 'test'}).encode()
    async with open_android_local_bridge(workspace) as bridge:
        response = await bridge.request('POST', '/api/applications', body=payload,
                                        content_type='application/json')
        assert response.status_code == 201, response.text
        record_id = response.json()['id']
        note = await bridge.request('POST', f'/api/applications/{record_id}/notes',
                                    body=b'{"content":"Saved on this device"}', content_type='application/json')
        assert note.status_code == 201
        multipart = httpx.Request('POST', 'http://example.test/', data={'document_type': 'CV'},
                                  files={'file': ('resume.txt', b'Private test document', 'text/plain')})
        upload = await bridge.request('POST', f'/api/applications/{record_id}/documents',
                                      body=multipart.read(), content_type=multipart.headers['content-type'])
        assert upload.status_code == 201
        document_id = upload.json()['id']
    async with open_android_local_bridge(workspace) as bridge:
        response = await bridge.request('GET', f'/api/applications/{record_id}/work')
        assert response.status_code == 200
        assert response.json()['notes'][0]['content'] == 'Saved on this device'
        document = await bridge.request('GET', f'/api/applications/{record_id}/documents/{document_id}/content')
        assert document.status_code == 200
        assert document.content == b'Private test document'


@pytest.mark.asyncio
async def test_bridge_rejects_external_streaming_and_traversal_requests(tmp_path):
    async with open_android_local_bridge(tmp_path / 'workspace') as bridge:
        for target in ('https://example.com/api/applications', '//example.com/api/applications',
                       '/api/../outside', '/api/%2e%2e/outside', '/api%2fapplications', '/api/%252e%252e/outside',
                       '/api/events', '/api/agent/test', '/api/applications#fragment'):
            with pytest.raises(ValueError):
                await bridge.request('GET', target)
        with pytest.raises(ValueError):
            await bridge.request('CONNECT', '/api/health')


@pytest.mark.asyncio
async def test_android_events_poll_only_new_bounded_local_invalidations(tmp_path):
    async with open_android_local_bridge(tmp_path / 'workspace') as bridge:
        initial = (await bridge.request('GET', '/api/android/events')).json()
        assert initial['events'] == []
        payload = json.dumps({'company': 'Synthetic', 'job_title': 'Engineer',
                              'date_applied': '2026-12-03', 'email_reference': 'test'}).encode()
        created = await bridge.request('POST', '/api/applications', body=payload, content_type='application/json')
        # Sync materialization emits this same local invalidation after commit.
        with Session(bridge._engine) as session:
            session.add(InvalidationEvent(topic='application.updated', application_id=created.json()['id']))
            session.commit()
        result = await bridge.request('GET', f"/api/android/events?after={initial['cursor']}")
        events = result.json()['events']
        assert any(item['application_id'] == created.json()['id'] for item in events)
        assert (await bridge.request('GET', '/api/android/events?after=bad')).status_code == 400


@pytest.mark.asyncio
async def test_android_chatgpt_uses_native_ai_storage_without_google(tmp_path):
    class Secrets:
        def __init__(self): self.values = {}
        def get(self, key): return self.values.get(key)
        def put(self, key, value): self.values[key] = value
        def delete(self, key): self.values.pop(key, None)

    async with open_android_local_bridge(tmp_path / 'workspace', native_secrets=Secrets()) as bridge:
        status = await bridge.request('GET', '/api/connections/ai')
        assert status.status_code == 200
        assert status.json()['chatgpt']['available'] is True
        assert status.json()['claude']['available'] is True
        start = await bridge.request('POST', '/api/android/chatgpt/start',
                                     body=b'{"account":null}', content_type='application/json')
        assert start.status_code == 200
        assert start.json()['authorization_url'].startswith('https://auth.openai.com/')
