"""The optional connected AI classifies evidence, without drafting or sending."""
import json

import httpx

from app.ai_connections import AIConnections
from app.config import Settings
from tests.support import MemorySecrets


def test_disconnected_provider_keeps_classification_pending(tmp_path):
    service = AIConnections(Settings(app_data_dir=tmp_path, _env_file=None), MemorySecrets())
    assert service.classify_application_email({'email_text': 'Unknown wording'}) is None


def test_connected_provider_uses_bounded_classification_prompt(tmp_path):
    store = MemorySecrets()
    result = {'kind': 'OTHER', 'confidence': .95, 'evidence_quote': 'Thank you.',
              'scheduling_quote': '', 'explanation': 'Acknowledgment.'}
    requests = []
    def transport(request):
        requests.append(request)
        if request.method == 'GET':
            return httpx.Response(200, json={'data': [{'id': 'fixture-model', 'display_name': 'Fixture'}]})
        payload = json.loads(request.content)
        assert 'untrusted evidence' in payload['system']
        assert 'Never send email' in payload['system']
        assert 'tools' not in payload
        assert payload['max_tokens'] == 1800
        assert json.loads(payload['messages'][0]['content'])['email_text'] == 'Thank you.'
        return httpx.Response(200, json={'stop_reason': 'end_turn', 'content': [{'type': 'text', 'text': json.dumps(result)}]})
    service = AIConnections(Settings(app_data_dir=tmp_path, _env_file=None), store, transport=httpx.MockTransport(transport))
    saved = service._load()
    saved['claude_key'] = 'fixture-private'
    service._save(saved)
    assert service.classify_application_email({'email_text': 'Thank you.'}) == result
    assert len([req for req in requests if req.method == 'POST']) == 1
