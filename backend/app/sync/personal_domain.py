"""Import synchronized CVs and contacts without approving research or mail."""
import base64
import hashlib
import json
import os
from datetime import datetime
from io import BytesIO
from pathlib import Path
from tempfile import NamedTemporaryFile

from fastapi import UploadFile

from app.documents import save_general_resume
from app.models import (Application, ApplicationDocument, ContactType, DocumentType, FollowUp,
                        InvalidationEvent, RecipientCandidate, LibraryDocument)
from app.sync.personal_projection import CONTACT_FIELDS, RECIPIENT_FIELDS, validate_state


def _write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with NamedTemporaryFile(dir=path.parent, delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(data)
        os.replace(temporary, path)
    finally:
        if temporary:
            temporary.unlink(missing_ok=True)


def _preserve_resume(data_dir):
    path = Path(data_dir) / 'documents' / '_general_resume.json'
    if path.is_file():
        raw = path.read_bytes()
        _write(path.parent / '_resume_history' / (hashlib.sha256(raw).hexdigest() + '.json'), raw)


def apply_state(session, data_dir, kind, entity_id, state):
    """Return False when compact sync has not imported the parent application."""
    state = validate_state(kind, state)
    if kind == 'templates':
        from app.sync.template_sync import apply_templates
        return apply_templates(session, state)
    if kind == 'general_resume':
        _preserve_resume(data_dir)
        if state['deleted']:
            (Path(data_dir) / 'documents' / '_general_resume.json').unlink(missing_ok=True)
        else:
            save_general_resume(Path(data_dir), UploadFile(filename=state['filename'],
                file=BytesIO(base64.b64decode(state['content_base64'], validate=True))))
        session.add(InvalidationEvent(topic='documents.updated', application_id=None))
        return True
    if kind == 'library_document':
        row = session.get(LibraryDocument, entity_id)
        if state['deleted']:
            if row:
                session.delete(row)
        else:
            from app.documents import extract_evidence
            from app.letter_files import sanitize
            raw = base64.b64decode(state['content_base64'], validate=True)
            document_type = DocumentType(state['type'])
            if Path(state['filename']).suffix.lower() not in {'.pdf', '.docx', '.txt', '.md'}:
                raise ValueError('Unsupported synchronized library document format')
            if document_type == DocumentType.COVER_LETTER:
                raw = sanitize(raw, state['filename'])
            evidence = extract_evidence(raw, state['filename'])
            if evidence['status'] == 'unreadable':
                raise ValueError('Unreadable synchronized library document')
            if row is None:
                row = LibraryDocument(id=entity_id)
                session.add(row)
            row.type, row.filename, row.content = document_type, state['filename'], raw
            row.size_bytes, row.status = len(raw), evidence['status']
            row.sha256, row.extracted_text, row.truncated = evidence['sha256'], evidence['text'], evidence['truncated']
            row.created_at = datetime.fromisoformat(state['created_at'].replace('Z', '+00:00')).replace(tzinfo=None)
        session.add(InvalidationEvent(topic='documents.updated', application_id=None))
        return True
    application_id = entity_id if kind == 'application' else state['application_id']
    parent = session.get(Application, application_id)
    if parent is None or parent.deleted_at:
        return bool(state['deleted'])
    if kind == 'application':
        for field in CONTACT_FIELDS[:3]:
            setattr(parent, field, None if state['deleted'] else state[field])
        if not state['deleted']:
            parent.contact_type = ContactType(state['contact_type'])
    elif kind == 'followup':
        row = session.get(FollowUp, entity_id)
        if row is None:
            return bool(state['deleted'])
        if row.application_id != application_id:
            raise ValueError('A synchronized recipient cannot change applications')
        changed = False
        for field in RECIPIENT_FIELDS:
            value = None if state['deleted'] else state[field]
            if getattr(row, field) != value:
                setattr(row, field, value)
                changed = True
        if changed:
            row.revision += 1
            row.approved_revision = None
    elif kind == 'recipient_candidate':
        row = session.get(RecipientCandidate, entity_id)
        if row and row.application_id != application_id:
            raise ValueError('A synchronized contact cannot change applications')
        if state['deleted']:
            if row:
                session.delete(row)
        else:
            if row is None:
                row = RecipientCandidate(id=entity_id, application_id=application_id)
                session.add(row)
            value = dict(state['value'])
            # Verification and approval belong to this device. Preserve source
            # evidence, but an imported candidate remains a reviewable suggestion.
            value.update(requires_review=True, stale=True)
            value['contact_priority'] = {**value.get('contact_priority', {}), 'outreach_eligible': False}
            row.value, row.context = value, state['context']
            row.created_at = datetime.fromisoformat(state['created_at'].replace('Z', '+00:00')).replace(tzinfo=None)
    elif kind == 'document':
        row = session.get(ApplicationDocument, entity_id)
        if row and (row.application_id != application_id or row.type != DocumentType.CV):
            raise ValueError('A synchronized CV cannot replace another document')
        if state['deleted']:
            if row:
                session.delete(row)  # Preserve the old local file as a recovery copy.
        else:
            if row is None:
                row = ApplicationDocument(id=entity_id, application_id=application_id, type=DocumentType.CV)
                session.add(row)
            row.filename = state['filename']
            if state['content_base64']:
                raw = base64.b64decode(state['content_base64'], validate=True)
                root = (Path(data_dir) / 'documents').resolve()
                folder = root / application_id
                if folder.is_symlink() or not folder.resolve().is_relative_to(root):
                    raise ValueError('Unsafe synchronized CV destination')
                path = folder / (entity_id + '-' + hashlib.sha256(raw).hexdigest() + Path(state['filename']).suffix.lower())
                _write(path, raw)
                row.storage_path, row.external_reference = str(path), None
            else:
                row.storage_path, row.external_reference = None, state['external_reference']
    else:
        raise ValueError('Unsupported personal sync record')
    session.add(InvalidationEvent(topic='application.updated', application_id=application_id))
    return True
