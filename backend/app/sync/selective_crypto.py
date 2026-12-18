"""Authenticated selective-encryption envelope for extended sync records.

Only explicitly validated, non-text metadata can be public. Everything else,
including filenames and free text, is encrypted. This is separate from the
compact v1 format so older clients never mistake extended data for v1 batches.
"""
import base64
import gzip
import hashlib
import hmac
import json
import secrets
import zlib
from uuid import UUID

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.sync.crypto import canonical, encode_key

MAX_PRIVATE_BYTES = 32 * 1024 * 1024
MAX_ENVELOPE_BYTES = 48 * 1024 * 1024
KINDS = {'application', 'task', 'interview', 'followup', 'note', 'document', 'library_document', 'message_version', 'recipient_candidate', 'general_resume', 'bundle'}
KINDS |= {'letter_context', 'letter_template', 'templates'}
PUBLIC = {
    'templates': {},
    'letter_context': {}, 'letter_template': {},
    'bundle': {},
    'application': {'status': {'SUBMITTED', 'INTERVIEW', 'CLOSED'}, 'deleted': {True, False}},
    'task': {'status': {'PENDING', 'COMPLETED', 'CANCELLED'}, 'deleted': {True, False}},
    'interview': {'type': {'PHONE', 'HR', 'TECHNICAL', 'ONSITE', 'FINAL', 'OTHER'}, 'deleted': {True, False}},
    'followup': {'status': {'PREPARED', 'READY', 'SENT'}, 'deleted': {True, False}},
    'note': {'type': {'GENERAL', 'ASSESSMENT', 'EMAIL_DRAFT', 'INTERVIEW', 'AGENT'}, 'deleted': {True, False}},
    'document': {'type': {'CV', 'COVER_LETTER'}, 'deleted': {True, False}},
    'library_document': {'type': {'CV', 'COVER_LETTER'}, 'deleted': {True, False}},
    'message_version': {'deleted': {True, False}},
    'recipient_candidate': {'deleted': {True, False}},
    'general_resume': {'deleted': {True, False}},
}


def _header(workspace_id, object_id, entity_id, kind, public):
    workspace_id, object_id, entity_id = (str(UUID(str(value))) for value in (workspace_id, object_id, entity_id))
    if kind not in KINDS or not isinstance(public, dict) or set(public) - PUBLIC[kind].keys():
        raise ValueError('Invalid extended sync metadata')
    for field, value in public.items():
        # bool is an int subclass: enforce exact bool for boolean metadata.
        if field == 'deleted' and type(value) is not bool:
            raise ValueError('Invalid extended sync metadata')
        if not isinstance(value, (str, bool)) or value not in PUBLIC[kind][field]:
            raise ValueError('Invalid extended sync metadata')
    return {'version': 2, 'workspace_id': workspace_id, 'object_id': object_id,
            'entity_id': entity_id, 'kind': kind, 'public': public}


def _key(key, workspace_id):
    if not isinstance(key, bytes) or len(key) != 32:
        raise ValueError('A valid 256-bit sync key is required')
    # Keep this format's key independent from the compact-sync AES-GCM key.
    return hmac.new(key, b'tracker-extended-sync-v2:' + UUID(workspace_id).bytes, hashlib.sha256).digest()


def seal_extended(workspace_id, object_id, entity_id, kind, public, private, key):
    header = _header(workspace_id, object_id, entity_id, kind, public)
    if not isinstance(private, dict):
        raise ValueError('Invalid extended sync content')
    raw = canonical(private)
    if len(raw) > MAX_PRIVATE_BYTES:
        raise ValueError('Extended sync content is too large')
    nonce = secrets.token_bytes(12)
    encrypted = AESGCM(_key(key, header['workspace_id'])).encrypt(nonce, gzip.compress(raw, mtime=0), canonical(header))
    result = canonical({'header': header, 'nonce': encode_key(nonce), 'ciphertext': encode_key(encrypted)})
    if len(result) > MAX_ENVELOPE_BYTES:
        raise ValueError('Extended sync file is too large')
    return result


def open_extended(value, key, workspace_id):
    try:
        if len(value) > MAX_ENVELOPE_BYTES:
            raise ValueError
        envelope = json.loads(value)
        if set(envelope) != {'header', 'nonce', 'ciphertext'}:
            raise ValueError
        header = envelope['header']
        if not isinstance(header, dict) or set(header) != {'version', 'workspace_id', 'object_id', 'entity_id', 'kind', 'public'} or header['version'] != 2:
            raise ValueError
        validated = _header(header['workspace_id'], header['object_id'], header['entity_id'], header['kind'], header['public'])
        if validated != header or header['workspace_id'] != str(UUID(str(workspace_id))):
            raise ValueError
        decode = lambda encoded: base64.b64decode(encoded + '=' * (-len(encoded) % 4), altchars=b'-_', validate=True)
        nonce, ciphertext = decode(envelope['nonce']), decode(envelope['ciphertext'])
        if len(nonce) != 12:
            raise ValueError
        compressed = AESGCM(_key(key, header['workspace_id'])).decrypt(nonce, ciphertext, canonical(header))
        decoder = zlib.decompressobj(16 + zlib.MAX_WBITS)
        raw = decoder.decompress(compressed, MAX_PRIVATE_BYTES + 1)
        if len(raw) > MAX_PRIVATE_BYTES or not decoder.eof or decoder.unused_data:
            raise ValueError
        private = json.loads(raw)
        if not isinstance(private, dict):
            raise ValueError
        return header, private
    except Exception:
        raise ValueError('Extended sync file failed authentication, schema or size validation; no data was applied') from None


def reconstruct_extended(value, key, workspace_id):
    """Recombine authenticated public fields and decrypted private fields."""
    header, private = open_extended(value, key, workspace_id)
    public = header['public']
    if set(private) & (set(public) | {'kind', 'id'}):
        raise ValueError('Extended sync fields overlap; no data was applied')
    return {'kind': header['kind'], 'id': header['entity_id'], **public, **private}
