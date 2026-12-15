import base64
import json
from datetime import datetime
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.sync.extended_projection import extended_projection, general_resume_projection
from app.sync.selective_crypto import open_extended, seal_extended


def test_note_content_and_author_are_private():
    note = SimpleNamespace(type='GENERAL', application_id=str(uuid4()), content='Contact Jane at jane@example.invalid',
                           created_by='Jane Example', created_at=datetime(2026, 12, 14), updated_at=datetime(2026, 12, 14))
    public, private = extended_projection('note', note, None)
    assert public == {'type': 'GENERAL', 'deleted': False}
    workspace, key = str(uuid4()), bytes(32)
    value = seal_extended(workspace, str(uuid4()), str(uuid4()), 'note', public, private, key)
    assert b'jane' not in value.lower()
    assert open_extended(value, key, workspace)[1]['content'] == note.content


def test_document_contents_are_private_and_local_paths_are_not_exported(tmp_path):
    document_dir = tmp_path / 'documents' / 'case'
    document_dir.mkdir(parents=True)
    path = document_dir / 'private.pdf'
    path.write_bytes(b'Jane Example private CV')
    document = SimpleNamespace(type='CV', application_id=str(uuid4()), filename='Jane CV.pdf',
        external_reference=None, storage_path=str(path), created_at=datetime(2026, 12, 14), updated_at=datetime(2026, 12, 14))
    public, private = extended_projection('document', document, tmp_path)
    assert 'storage_path' not in private
    assert base64.b64decode(private['content_base64']) == path.read_bytes()
    workspace, key = str(uuid4()), bytes(32)
    value = seal_extended(workspace, str(uuid4()), str(uuid4()), 'document', public, private, key)
    assert b'Jane' not in value and str(path).encode() not in value
    assert open_extended(value, key, workspace)[1] == private


def test_document_projection_refuses_files_outside_workspace(tmp_path):
    root = tmp_path / 'workspace'
    (root / 'documents').mkdir(parents=True)
    outside = tmp_path / 'outside.pdf'
    outside.write_bytes(b'not a workspace document')
    document = SimpleNamespace(type='CV', application_id=str(uuid4()), filename='outside.pdf', external_reference=None,
        storage_path=str(outside), created_at=datetime(2026, 12, 14), updated_at=datetime(2026, 12, 14))
    with pytest.raises(ValueError, match='outside this workspace'):
        extended_projection('document', document, root)


def test_general_resume_is_captured_without_publishing_filename_or_content(tmp_path):
    folder = tmp_path / 'documents'
    folder.mkdir()
    (folder / '_general_resume.json').write_text(json.dumps({
        'filename': 'Jane CV.txt', 'data': base64.b64encode(b'Jane private resume').decode(),
    }), encoding='utf-8')
    public, private = general_resume_projection(tmp_path)
    workspace, key = str(uuid4()), bytes(32)
    value = seal_extended(workspace, str(uuid4()), str(uuid4()), 'general_resume', public, private, key)
    assert b'Jane' not in value
    assert base64.b64decode(open_extended(value, key, workspace)[1]['content_base64']) == b'Jane private resume'
