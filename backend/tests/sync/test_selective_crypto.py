import json
from uuid import uuid4

import pytest
import httpx

from app.sync.drive import DriveTransport
from app.sync.selective_crypto import open_extended, reconstruct_extended, seal_extended


def test_extended_record_encrypts_personal_content_and_exposes_only_fixed_metadata():
    workspace, object_id, entity_id, key = str(uuid4()), str(uuid4()), str(uuid4()), bytes(range(32))
    personal = {'filename': 'Jane Example CV.pdf', 'email': 'jane@example.invalid',
                'content': 'private document bytes', 'notes': 'Contact Jane'}
    envelope = seal_extended(workspace, object_id, entity_id, 'document', {'type': 'CV', 'deleted': False}, personal, key)
    assert b'jane' not in envelope.lower() and b'private document' not in envelope
    decoded = json.loads(envelope)
    assert decoded['header']['public'] == {'type': 'CV', 'deleted': False}
    header, result = open_extended(envelope, key, workspace)
    assert header['entity_id'] == entity_id and result == personal
    assert reconstruct_extended(envelope, key, workspace) == {'kind': 'document', 'id': entity_id, 'type': 'CV', 'deleted': False, **personal}


def test_reconstruction_refuses_private_fields_that_shadow_public_metadata():
    workspace, key = str(uuid4()), bytes(32)
    envelope = seal_extended(workspace, str(uuid4()), str(uuid4()), 'document', {'type': 'CV'}, {'type': 'COVER_LETTER'}, key)
    with pytest.raises(ValueError, match='overlap'):
        reconstruct_extended(envelope, key, workspace)


@pytest.mark.parametrize('public', [
    {'filename': 'Jane.pdf'}, {'type': 'Jane Example'}, {'deleted': 1}, {'email': 'jane@example.invalid'},
])
def test_free_text_cannot_be_placed_in_public_metadata(public):
    with pytest.raises(ValueError):
        seal_extended(str(uuid4()), str(uuid4()), str(uuid4()), 'document', public, {}, bytes(32))


def test_public_metadata_is_authenticated_and_workspace_bound():
    workspace, key = str(uuid4()), bytes(32)
    envelope = seal_extended(workspace, str(uuid4()), str(uuid4()), 'document', {'type': 'CV'}, {'name': 'Jane'}, key)
    tampered = json.loads(envelope)
    tampered['header']['public']['type'] = 'COVER_LETTER'
    for data, secret, expected_workspace in ((json.dumps(tampered).encode(), key, workspace),
                                              (envelope, bytes([1]) * 32, workspace),
                                              (envelope, key, str(uuid4()))):
        with pytest.raises(ValueError, match='failed authentication'):
            open_extended(data, secret, expected_workspace)


def test_current_compact_sync_ignores_separately_named_extended_objects():
    class Connection:
        def api(self, _capability, _method, path, **_kwargs):
            items = [{'id': 'compact', 'name': 'tracker-sync-v1-123'},
                     {'id': 'extended', 'name': 'tracker-extended-v2-456'}]
            if path.endswith('/changes'):
                return httpx.Response(200, json={'changes': [{'file': item} for item in items], 'newStartPageToken': 'next'})
            return httpx.Response(200, json={'files': items})

    transport = DriveTransport(Connection())
    assert [item['id'] for item in transport.list_files()] == ['compact']
    files, _, cursor, _ = transport.changes('cursor')
    assert [item['id'] for item in files] == ['compact'] and cursor == 'next'
