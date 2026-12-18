"""Synthetic JS/Python letter-envelope interoperability; no real user workspace."""
import base64
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from app.sync.selective_crypto import seal_extended, open_extended
from app.sync.letter_sync import validate_payload

data = json.load(sys.stdin)
key = base64.urlsafe_b64decode(data['key'] + '=' * (-len(data['key']) % 4))
if data['action'] == 'decode':
    header, payload = open_extended(base64.b64decode(data['bytes']), key, data['workspace'])
    validate_payload(header['kind'], payload)
    print(json.dumps({'header': header, 'payload': payload}))
else:
    kind, payload = data['kind'], validate_payload(data['kind'], data['payload'])
    public = {'type': 'COVER_LETTER', 'deleted': False} if kind == 'document' else {}
    raw = seal_extended(data['workspace'], data['id'], data['id'], kind, public, payload, key)
    print(json.dumps({'bytes': base64.b64encode(raw).decode()}))
