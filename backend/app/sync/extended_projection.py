"""Explicit projections for the additional data, before transport encryption.

This module deliberately never exports provider credentials, local file paths,
local approval state, or worker/agent session records.
"""
import base64
import binascii
import json
from datetime import date, datetime, timezone
from enum import Enum
from pathlib import Path

from app.documents import MAX_UPLOAD_BYTES, _clean_filename


PRIVATE_FIELDS = {
    'application': ('intermediary', 'phone_number', 'contact_email', 'contact_name', 'deadline',
        'deadline_kind', 'contact_type', 'location', 'remote_policy', 'contract_type', 'source',
        'description', 'requirements', 'followup_delay_days', 'max_followup_suggestions',
        'followup_instructions', 'followup_customization', 'followup_paused'),
    'task': ('application_id', 'description'),
    'interview': ('application_id', 'location', 'meeting_url', 'interviewer', 'email_reference', 'notes', 'result'),
    'followup': ('application_id', 'channel', 'template_reference', 'subject', 'body', 'message_language',
        'template_snapshot', 'variable_snapshot', 'customization', 'instructions', 'prepared_at',
        'recipient_email', 'recipient_name', 'recipient_source_url'),
    'note': ('application_id', 'content', 'created_by', 'created_at', 'updated_at'),
    'document': ('application_id', 'filename', 'external_reference', 'created_at', 'updated_at'),
    'library_document': ('filename', 'size_bytes', 'status', 'truncated', 'sha256', 'extracted_text', 'created_at'),
    'message_version': ('followup_id', 'language', 'fingerprint', 'subject', 'body', 'instructions',
        'customization', 'template_snapshot', 'variable_snapshot', 'source_revision', 'created_at', 'last_used_at'),
    'recipient_candidate': ('application_id', 'context', 'value', 'created_at'),
}
PUBLIC_FIELDS = {
    'application': ('status',), 'task': ('status',), 'interview': ('type',), 'followup': ('status',),
    'note': ('type',), 'document': ('type',), 'library_document': ('type',), 'message_version': (),
    'recipient_candidate': (),
}


def _json_value(value):
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, datetime):
        return (value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)).isoformat().replace('+00:00', 'Z')
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, dict):
        return {key: _json_value(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [_json_value(item) for item in value]
    return value


def _uploaded_bytes(path, data_dir):
    """Resolve uploads only within this workspace; never export arbitrary paths."""
    try:
        root = (Path(data_dir) / 'documents').resolve(strict=True)
        candidate = Path(path).resolve(strict=True)
        if not candidate.is_relative_to(root) or not candidate.is_file() or candidate.stat().st_size > MAX_UPLOAD_BYTES:
            raise ValueError
        data = candidate.read_bytes()
        if len(data) > MAX_UPLOAD_BYTES:
            raise ValueError
        return data
    except (OSError, ValueError):
        raise ValueError('Document is missing, outside this workspace, or exceeds the sync size limit') from None


def extended_projection(kind, item, data_dir):
    if kind not in PRIVATE_FIELDS:
        raise ValueError('Unsupported extended sync record')
    public = {field: _json_value(getattr(item, field)) for field in PUBLIC_FIELDS[kind]}
    public['deleted'] = False
    private = {field: _json_value(getattr(item, field)) for field in PRIVATE_FIELDS[kind]}
    if kind == 'document' and item.storage_path:
        private['content_base64'] = base64.b64encode(_uploaded_bytes(item.storage_path, data_dir)).decode('ascii')
    elif kind == 'library_document':
        content = item.content
        if not isinstance(content, bytes) or len(content) > MAX_UPLOAD_BYTES:
            raise ValueError('Library document exceeds the sync size limit')
        private['content_base64'] = base64.b64encode(content).decode('ascii')
    return public, private


def general_resume_projection(data_dir):
    """Capture the separately stored General CV without exposing its path."""
    path = Path(data_dir) / 'documents' / '_general_resume.json'
    if not path.exists():
        return None
    try:
        root = (Path(data_dir) / 'documents').resolve(strict=True)
        path = path.resolve(strict=True)
        if not path.is_relative_to(root) or not path.is_file():
            raise ValueError
        if path.stat().st_size > MAX_UPLOAD_BYTES * 2:
            raise ValueError
        record = json.loads(path.read_text(encoding='utf-8'))
        filename = _clean_filename(record['filename'])
        content = base64.b64decode(record['data'], validate=True)
        if not content or len(content) > MAX_UPLOAD_BYTES:
            raise ValueError
        return {'deleted': False}, {'filename': filename, 'content_base64': base64.b64encode(content).decode('ascii')}
    except (OSError, ValueError, KeyError, TypeError, binascii.Error):
        raise ValueError('The General CV could not be read for synchronization') from None
