"""Causal personal-data events and conflict-preserving materialization."""
from uuid import UUID, uuid4

from sqlalchemy import select

from app.sync.crypto import canonical
from app.sync.extended_merge import merge_extended
from app.sync.personal_models import PersonalSyncEvent, PersonalSyncRecord
from app.sync.personal_projection import FIELD_ADAPTERS, KINDS, STATES, capture, resume_id, validate_state
from app.sync.personal_domain import apply_state
from app.sync.selective_crypto import seal_extended


def validate_event(header, event, workspace_id):
    # Validate the causal graph before persisting any authenticated event.
    merge_extended([event])
    kind, entity_id = event['kind'], event['entity_id']
    if (kind not in KINDS or header['kind'] != kind or header['entity_id'] != entity_id
            or header['object_id'] != event['event_id'] or header['public']
            or set(event['changes']) - STATES[kind].model_fields.keys()):
        raise ValueError('Invalid synchronized personal event')
    if kind == 'general_resume' and entity_id != resume_id(workspace_id):
        raise ValueError('Invalid synchronized General CV identity')
    if kind == 'templates':
        from app.sync.template_sync import template_id
        if entity_id != template_id(workspace_id):
            raise ValueError('Invalid synchronized template identity')
    for field, value in event['changes'].items():
        FIELD_ADAPTERS[kind][field].validate_python(value)
    UUID(entity_id)
    return kind + ':' + entity_id


def append(session, workspace_id, key, record_key, state, *, resolution=False):
    kind, entity_id = record_key.split(':', 1)
    state = validate_state(kind, state)
    record = session.get(PersonalSyncRecord, record_key)
    previous = record.snapshot if record else {}
    changes = state if not record or resolution else {field: value for field, value in state.items() if previous.get(field) != value}
    if not changes:
        return
    event_id = str(uuid4())
    event = {'event_id': event_id, 'entity_id': entity_id, 'kind': kind,
        'parents': (record.heads if resolution else record.applied_heads) if record else [], 'changes': changes}
    ciphertext = seal_extended(workspace_id, event_id, entity_id, kind, {}, {'event': event}, key)
    session.add(PersonalSyncEvent(event_id=event_id, record_key=record_key, payload=event, ciphertext=ciphertext, uploaded=False))
    if record is None:
        record = PersonalSyncRecord(key=record_key, snapshot={}, heads=[], applied_heads=[])
        session.add(record)
    record.snapshot = state
    record.heads = sorted(set(record.heads) - set(event['parents']) | {event_id})
    record.applied_heads, record.reason = [event_id], None


def capture_local(session, data_dir, workspace_id, key):
    current = capture(session, data_dir, workspace_id)
    records = {record.key: record for record in session.scalars(select(PersonalSyncRecord))}
    for record_key, state in current.items():
        append(session, workspace_id, key, record_key, state)
    for record_key, record in records.items():
        if record_key not in current and record.snapshot and not record.snapshot.get('deleted'):
            append(session, workspace_id, key, record_key, {**record.snapshot, 'deleted': True})


def merge_records(session, data_dir, workspace_id):
    # Application contacts precede candidates/CVs that depend on those parents.
    keys = sorted(set(session.scalars(select(PersonalSyncEvent.record_key))))
    applied = []
    plans = []
    for record_key in keys:
        events = [row.payload for row in session.scalars(select(PersonalSyncEvent).where(PersonalSyncEvent.record_key == record_key))]
        result = merge_extended(events)
        record = session.get(PersonalSyncRecord, record_key)
        if record is None:
            record = PersonalSyncRecord(key=record_key, snapshot={}, heads=[], applied_heads=[])
            session.add(record)
        record.heads, record.reason = result.heads, result.reason
        if result.reason or record.applied_heads == result.heads:
            continue
        kind, entity_id = record_key.split(':', 1)
        state = validate_state(kind, result.state)
        plans.append((record, kind, entity_id, state, result.heads))
    # Validate every merged state before writing any file or domain record.
    for record, kind, entity_id, state, heads in plans:
        if not apply_state(session, data_dir, kind, entity_id, state):
            record.reason = 'missing_application'
            continue
        session.flush()
        record.applied_heads = heads
        applied.append((record, state))
    if applied:
        # Capture once after materialization, including device-local review flags.
        current = capture(session, data_dir, workspace_id)
        for record, state in applied:
            record.snapshot = current.get(record.key, {**state, 'deleted': True})


def variants(session, record):
    events = [row.payload for row in session.scalars(select(PersonalSyncEvent).where(PersonalSyncEvent.record_key == record.key))]
    return merge_extended(events).variants
