"""Exercise the human workflow through both agent adapters and MCP's HTTP protocol."""
import asyncio
from contextlib import ExitStack
import json
import os
import sys

from fastapi.testclient import TestClient
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
import pytest

from app.mcp_server import create_mcp_http_app, create_mcp_server


@pytest.fixture(params=['rest', 'mcp', 'http'])
def agent(request, client):
    token = client.post('/api/settings/agent/token').json()['token']
    permissions = dict.fromkeys(('read', 'create', 'edit', 'draft', 'tasks', 'interviews'), True)
    assert client.put('/api/settings/agent/permissions', json=permissions).status_code == 200
    settings = client.app.state.settings
    with ExitStack() as stack:
        if request.param == 'http':
            wire = stack.enter_context(TestClient(create_mcp_http_app(settings), base_url='http://127.0.0.1:8001'))
            headers = {'Authorization': f'bEaReR {token}', 'Accept': 'application/json, text/event-stream'}
            response = wire.post('/mcp', headers=headers, json={'jsonrpc': '2.0', 'id': 1, 'method': 'initialize',
                'params': {'protocolVersion': '2025-03-26', 'capabilities': {}, 'clientInfo': {'name': 'parity', 'version': '1'}}})
            assert response.status_code == 200, response.text
            headers['mcp-session-id'] = response.headers['mcp-session-id']
            assert wire.post('/mcp', headers=headers, json={'jsonrpc': '2.0', 'method': 'notifications/initialized'}).status_code == 202
        elif request.param == 'mcp':
            server = create_mcp_server(settings, token)

        def call(operation, payload=None):
            payload = payload or {}
            if request.param == 'rest':
                response = client.post(f'/api/agent/tools/{operation}', json=payload, headers={'Authorization': f'bEaReR {token}'})
                assert response.status_code == 200, response.text
                return response.json()
            if request.param == 'mcp':
                content = asyncio.run(server.call_tool(operation, payload))
                # FastMCP may return (content, structuredContent) or just content.
                blocks = content[0] if isinstance(content, tuple) else content
                return json.loads(blocks[0].text)
            response = wire.post('/mcp', headers=headers, json={'jsonrpc': '2.0', 'id': 2, 'method': 'tools/call',
                'params': {'name': operation, 'arguments': payload}})
            assert response.status_code == 200, response.text
            messages = [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith('data: ')]
            result = messages[-1]['result']
            assert not result.get('isError'), result
            return json.loads(result['content'][0]['text'])

        yield client, call


def test_agent_completes_application_workflow_visible_to_human(agent):
    human, call = agent
    application = call('create_application', {'application': {'company': 'Parity fixture', 'job_title': 'Engineer',
        'date_applied': '2026-11-29', 'job_url': 'https://example.test/jobs/engineer'}, 'idempotency_key': 'create-fixture'})
    app_id = application['id']
    assert human.get(f'/api/applications/{app_id}').json()['company'] == 'Parity fixture'
    application = call('update_application', {'application_id': app_id, 'changes': {'location': 'Paris', 'expected_revision': application['revision']}})
    assert human.get(f'/api/applications/{app_id}').json()['location'] == 'Paris'
    note = call('create_note', {'application_id': app_id, 'note': {'content': 'Prepare examples'}})
    call('update_note', {'application_id': app_id, 'note_id': note['id'], 'changes': {'content': 'Examples ready'}})
    task = call('create_task', {'application_id': app_id, 'task': {'title': 'Prepare', 'due_at': '2026-12-01T10:00:00+01:00'}})
    assert task['due_at'] == '2026-12-01T09:00:00Z'
    completed = call('complete_task', {'application_id': app_id, 'task_id': task['id']})
    assert completed['completed_at']
    reopened = call('update_task', {'application_id': app_id, 'task_id': task['id'],
        'changes': {'title': 'Prepare again', 'status': 'PENDING', 'due_at': '2026-12-02T09:00:00Z'}, 'idempotency_key': 'reschedule'})
    assert reopened['completed_at'] is None
    interview = call('create_interview', {'application_id': app_id, 'interview': {'type': 'TECHNICAL', 'scheduled_at': '2026-12-03T10:00:00Z'}})
    call('update_interview', {'application_id': app_id, 'interview_id': interview['id'], 'changes': {'notes': 'Bring examples'}})
    followup = call('create_followup', {'application_id': app_id, 'followup': {'subject': 'Application follow-up', 'body': 'Thank you for reviewing my application.', 'due_at': '2026-12-02T10:00:00+01:00'}})
    assert followup['due_at'] == '2026-12-02T09:00:00Z'
    changes = {'recipient_email': 'recruiting@example.com', 'recipient_name': 'Recruiting',
        'recipient_source_url': 'https://example.test/careers', 'due_at': '2026-12-04T09:00:00Z', 'expected_revision': followup['revision']}
    revised = call('update_followup', {'application_id': app_id, 'followup_id': followup['id'], 'changes': changes, 'idempotency_key': 'recipient'})
    replay = call('update_followup', {'application_id': app_id, 'followup_id': followup['id'], 'changes': changes, 'idempotency_key': 'recipient'})
    assert replay == revised
    assert revised['recipient_email'] == 'recruiting@example.com' and revised['status'] == 'PREPARED'
    context = call('get_application_context', {'application_id': app_id})
    work = human.get(f'/api/applications/{app_id}/work').json()
    assert context['notes'] == work['notes'] and context['tasks'] == work['tasks']
    assert work['notes'][0]['content'] == 'Examples ready' and work['tasks'][0]['title'] == 'Prepare again'
    assert next(item for item in work['followups'] if item['id'] == followup['id']) == revised
    assert call('get_interview_context', {'interview_id': interview['id']})['interview']['notes'] == 'Bring examples'
    assert any(event['actor_type'] == 'AGENT' for event in call('get_application_timeline', {'application_id': app_id})['events'])


def test_agent_selects_same_library_evidence_as_human_editor(agent):
    human, call = agent
    created = human.post('/api/applications', json={'company': 'Evidence fixture', 'job_title': 'Engineer',
        'date_applied': '2026-11-29', 'job_url': 'https://example.test/job'}).json()
    uploaded = human.post('http://127.0.0.1:8000/api/documents', headers={'Origin': 'http://127.0.0.1:8000'}, data={'document_type': 'CV'},
        files={'file': ('selected.txt', b'Selected CV: Python and SQL experience.', 'text/plain')})
    assert uploaded.status_code == 201, uploaded.text
    document_id = uploaded.json()['id']
    assert call('list_library_documents')['items'][0]['id'] == document_id
    followup = human.get(f"/api/applications/{created['id']}/work").json()['followups'][0]
    packet = call('get_followup_request', {'application_id': created['id'], 'followup_id': followup['id'], 'library_document_ids': [document_id]})
    assert any('Selected CV: Python' in (item.get('text') or '') for item in packet['tailoring_evidence']['documents'])


def test_followup_management_rejects_stale_edits_and_agent_approval(client):
    token = client.post('/api/settings/agent/token').json()['token']
    client.put('/api/settings/agent/permissions', json={'read': True, 'draft': True})
    app = client.post('/api/applications', json={'company': 'Guard fixture', 'job_title': 'Engineer',
        'date_applied': '2026-11-29', 'job_url': 'https://example.test/job'}).json()
    followup = client.get(f"/api/applications/{app['id']}/work").json()['followups'][0]
    def update(changes):
        return client.post('/api/agent/tools/update_followup', headers={'Authorization': f'Bearer {token}'},
            json={'application_id': app['id'], 'followup_id': followup['id'], 'changes': changes})
    missing_revision = update({'recipient_email': 'recruiting@example.com'})
    assert missing_revision.status_code == 422 and 'expected_revision is required' in missing_revision.text
    assert update({'status': 'READY', 'expected_revision': followup['revision']}).status_code == 422
    assert update({'sent_at': '2026-11-29T10:00:00Z', 'expected_revision': followup['revision']}).status_code == 422
    assert update({'body': 'Changed', 'expected_revision': followup['revision']}).status_code == 200
    assert update({'body': 'Stale', 'expected_revision': followup['revision']}).status_code == 409
    client.put('/api/settings/agent/permissions', json={'read': True, 'draft': False})
    assert update({'body': 'Denied', 'expected_revision': followup['revision']}).status_code == 403


def test_real_stdio_client_initializes_and_manages_work(client):
    token = client.post('/api/settings/agent/token').json()['token']
    client.put('/api/settings/agent/permissions', json={'read': True, 'create': True, 'tasks': True})
    parameters = StdioServerParameters(command=sys.executable, args=['-m', 'app.mcp_server'], env={**os.environ,
        'APP_DATA_DIR': str(client.app.state.settings.app_data_dir), 'MCP_TRANSPORT': 'stdio',
        'APPLICATION_TRACKER_AGENT_TOKEN': token})

    async def workflow():
        async with stdio_client(parameters) as (reader, writer):
            async with ClientSession(reader, writer) as session:
                await session.initialize()
                tools = await session.list_tools()
                assert {'update_note', 'update_task', 'update_followup', 'list_library_documents'} <= {tool.name for tool in tools.tools}
                created = await session.call_tool('create_application', {'application': {'company': 'Stdio fixture',
                    'job_title': 'Engineer', 'date_applied': '2026-11-29', 'job_url': 'https://example.test/job'}})
                assert not created.isError, created.content
                application = json.loads(created.content[0].text)
                task = await session.call_tool('create_task', {'application_id': application['id'],
                    'task': {'title': 'Timezone check', 'due_at': '2026-12-01T10:00:00+01:00'}})
                assert not task.isError, task.content
                assert json.loads(task.content[0].text)['due_at'] == '2026-12-01T09:00:00Z'
                return application['id']

    app_id = asyncio.run(workflow())
    assert client.get(f'/api/applications/{app_id}/work').json()['tasks'][0]['title'] == 'Timezone check'
