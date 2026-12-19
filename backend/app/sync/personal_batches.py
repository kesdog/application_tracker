"""Durable encrypted bundles avoid one Drive request per small contact edit."""
from uuid import uuid4

from sqlalchemy import select, text, update
from sqlalchemy.orm import Session

from app.sync.crypto import canonical
from app.sync.personal_journal import validate_event
from app.sync.personal_models import PersonalSyncBatch, PersonalSyncEvent
from app.sync.selective_crypto import open_extended, seal_extended


def prepare_batches(engine, workspace_id, key):
    with Session(engine) as session:
        session.execute(text('BEGIN IMMEDIATE'))
        while True:
            rows = session.execute(select(PersonalSyncEvent.event_id, PersonalSyncEvent.payload).where(
                PersonalSyncEvent.uploaded.is_(False), PersonalSyncEvent.batch_id.is_(None))
                .order_by(PersonalSyncEvent.event_id).limit(100)).all()
            if not rows:
                break
            groups, group, size = [], [], 0
            for row in rows:
                length = len(canonical(row.payload))
                # Older clients must never receive newly supported library events
                # in their existing personal-data channel.
                library = row.payload['kind'] == 'library_document'
                if group and (size + length > 65536 or library != (group[0].payload['kind'] == 'library_document')):
                    groups.append(group); group, size = [], 0
                group.append(row); size += length
            if group:
                groups.append(group)
            for group in groups:
                batch_id = str(uuid4())
                value = seal_extended(workspace_id, batch_id, batch_id, 'bundle', {},
                    {'events': [row.payload for row in group]}, key)
                channel = 'library' if group[0].payload['kind'] == 'library_document' else 'personal'
                session.add(PersonalSyncBatch(batch_id=batch_id, ciphertext=value, uploaded=False, channel=channel))
                session.execute(update(PersonalSyncEvent).where(PersonalSyncEvent.event_id.in_(
                    [row.event_id for row in group])).values(batch_id=batch_id))
            session.flush()
        session.commit()


def decode_batch(value, key, workspace_id):
    header, private = open_extended(value, key, workspace_id)
    if (header['kind'] != 'bundle' or header['object_id'] != header['entity_id'] or header['public']
            or set(private) != {'events'} or not isinstance(private['events'], list)
            or not 1 <= len(private['events']) <= 100):
        raise ValueError('Invalid encrypted personal sync bundle')
    events = private['events']
    for event in events:
        validate_event({'kind': event.get('kind'), 'entity_id': event.get('entity_id'),
            'object_id': event.get('event_id'), 'public': {}}, event, workspace_id)
    return header, events
