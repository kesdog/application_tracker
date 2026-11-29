"""Security boundaries of the connected consumer; routine tests never call Codex."""
import asyncio
from types import SimpleNamespace
import pytest

from app.recipient_codex import CodexInvestigator
from app.config import Settings


async def test_dynamic_tools_cannot_change_lease_or_invoke_a_general_tool(tmp_path):
    investigator = CodexInvestigator(Settings(app_data_dir=tmp_path, _env_file=None))
    seen, replies = [], []
    class Tools:
        async def inspect(self, data, owner):
            seen.append((data.task_id, data.lease_id, owner))
            return {'id': 'source-1'}
    async def send(value): replies.append(value)
    investigator.send = send
    investigator.cases['thread-1'] = {'tools': Tools(), 'claim': {'id': 'task-1', 'lease_id': 'lease-1',
        'consumer_id': 'owner-1'}, 'tool_calls': 0}
    await investigator.tool_call({'id': 4, 'params': {'threadId': 'thread-1', 'tool': 'inspect_source',
        'arguments': {'url': 'https://northstar-demo.com/careers', 'task_id': 'other-task', 'lease_id': 'other-lease'}}})
    assert seen == [('task-1', 'lease-1', 'owner-1')]
    assert replies[-1]['result']['success']
    await investigator.tool_call({'id': 5, 'params': {'threadId': 'thread-1', 'tool': 'send_email', 'arguments': {}}})
    assert not replies[-1]['result']['success'] and len(seen) == 1


async def test_api_key_account_is_refused_without_claiming_any_work(tmp_path, monkeypatch):
    from app import recipient_codex
    investigator = CodexInvestigator(Settings(app_data_dir=tmp_path, _env_file=None))
    class Process:
        returncode = None
        stdout = SimpleNamespace(readline=None)
    async def launch(*args, **kwargs): return Process()
    async def request(method, params): return {'account': {'type': 'apiKey'}}
    async def read(): await asyncio.Event().wait()
    async def send(value): pass
    async def disconnect():
        if investigator.reader:
            investigator.reader.cancel()
            await asyncio.gather(investigator.reader, return_exceptions=True)
        investigator.reader = investigator.process = None
    monkeypatch.setattr(recipient_codex, 'command', lambda *args: ['fake-codex'])
    monkeypatch.setattr(asyncio, 'create_subprocess_exec', launch)
    investigator.request, investigator.read, investigator.send, investigator.disconnect = request, read, send, disconnect
    assert not await investigator.ensure_ready()
    assert not investigator.available
    assert investigator.status()['connection_state'] == 'auth_required'
    assert 'ChatGPT' in investigator.status()['error']


async def test_standalone_service_requires_explicit_enablement_before_database_access(tmp_path, monkeypatch):
    from app import recipient_agent_service as service
    monkeypatch.setattr(service, 'Settings', lambda: Settings(app_data_dir=tmp_path, _env_file=None))
    def forbidden(*args): raise AssertionError('Disabled service must not open a database')
    monkeypatch.setattr(service, 'create_database', forbidden)
    with pytest.raises(ValueError, match='RECIPIENT_INVESTIGATOR=codex'):
        await service.run(tmp_path/'status.json')
