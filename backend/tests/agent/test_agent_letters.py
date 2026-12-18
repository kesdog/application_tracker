import asyncio
import json

from app.mcp_server import create_mcp_server


def test_letter_tools_share_permissions_template_context_and_idempotency(client):
    app_id = client.post('/api/applications', json={'company': 'Acme', 'job_title': 'Engineer', 'date_applied': '2026-10-01', 'job_url': 'https://example.com/job'}).json()['id']
    token = client.post('/api/settings/agent/token').json()['token']
    headers = {'Authorization': f'Bearer {token}'}
    permissions = {'read': True, 'create': False, 'edit': False, 'draft': False, 'tasks': False, 'interviews': False}
    client.put('/api/settings/agent/permissions', json=permissions)
    def call(operation, data):
        return client.post('/api/agent/tools/' + operation, headers=headers, json=data)
    packet = call('get_motivation_letter_request', {'application_id': app_id})
    assert packet.status_code == 200, packet.text
    context = packet.json()
    assert context['template'] and 'untrusted evidence' in context['instructions']
    payload = {'application_id': app_id, 'letter': {'body': 'Dear team,\nAlex', 'expected_context': context['expected_context']}, 'idempotency_key': 'letter-1'}
    assert call('save_motivation_letter', payload).status_code == 403
    permissions['draft'] = True
    client.put('/api/settings/agent/permissions', json=permissions)
    first = call('save_motivation_letter', payload)
    assert first.status_code == 200, first.text
    assert call('save_motivation_letter', payload).json()['id'] == first.json()['id']
    assert len(client.get(f'/api/applications/{app_id}/documents').json()) == 1
    missing_context = call('save_motivation_letter', {'application_id': app_id, 'letter': {'body': 'Text'}})
    assert missing_context.status_code == 422
    # The MCP tool uses the same service and returns the same template.
    server = create_mcp_server(client.app.state.settings, token)
    result = asyncio.run(server.call_tool('get_motivation_letter_request', {'application_id': app_id}))
    assert json.loads(result[0].text)['template'] == context['template']
    assert {'get_motivation_letter_request', 'save_motivation_letter'} <= {tool.name for tool in asyncio.run(server.list_tools())}
