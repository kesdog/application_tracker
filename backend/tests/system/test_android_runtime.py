import base64
import json

import pytest

from app.android_runtime import AndroidWorkspaceRuntime


def test_native_calls_share_a_local_workspace_and_survive_restart(tmp_path):
    path = tmp_path / 'workspace'
    body = base64.b64encode(json.dumps({
        'company': 'Phone test', 'job_title': 'Engineer', 'date_applied': '2026-12-03',
        'email_reference': 'test reference',
    }).encode()).decode()
    runtime = AndroidWorkspaceRuntime(path)
    try:
        created = runtime.request('POST', '/api/applications', body, 'application/json')
        assert created['status'] == 201
        record_id = json.loads(base64.b64decode(created['body']))['id']
        assert not any(key.lower() == 'content-length' for key, _ in created['headers'])
        with pytest.raises(ValueError):
            runtime.request('GET', 'https://example.com/api/applications')
        with pytest.raises(ValueError):
            runtime.request('POST', '/api/applications', 'not-base64!')
    finally:
        runtime.close()
    with pytest.raises(RuntimeError):
        runtime.request('GET', '/api/applications')
    reopened = AndroidWorkspaceRuntime(path)
    try:
        result = reopened.request('GET', f'/api/applications/{record_id}')
        assert result['status'] == 200
        assert json.loads(base64.b64decode(result['body']))['company'] == 'Phone test'
    finally:
        reopened.close()


def test_native_workspace_requires_an_absolute_data_directory():
    with pytest.raises(ValueError, match='absolute'):
        AndroidWorkspaceRuntime('relative/workspace')
