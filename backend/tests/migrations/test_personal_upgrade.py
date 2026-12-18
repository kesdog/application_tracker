import json
from uuid import uuid4

from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import PROJECT_ROOT
from app.database import create_database, migrate_database
from app.sync.personal_models import PersonalSyncEvent, PersonalSyncRecord, PersonalSyncSettings


def test_per_record_preview_migration_requeues_without_changing_user_data(tmp_path):
    engine = create_database(tmp_path)
    config = Config(str(PROJECT_ROOT / 'alembic.ini'))
    config.set_main_option('script_location', str(PROJECT_ROOT / 'backend/migrations'))
    event_id, entity_id = str(uuid4()), str(uuid4())
    payload = {'event_id': event_id, 'entity_id': entity_id, 'kind': 'application', 'parents': [], 'changes': {'contact_name': 'Saved Contact'}}
    record_key = 'application:' + entity_id
    with engine.begin() as connection:
        config.attributes['connection'] = connection
        command.upgrade(config, '0037_personal_sync')
        connection.execute(text('INSERT INTO personal_sync_settings (id,enabled) VALUES (1,1)'))
        connection.execute(text('INSERT INTO personal_sync_events (event_id,record_key,payload,ciphertext,uploaded) VALUES (:id,:key,:payload,:cipher,1)'),
            {'id': event_id, 'key': record_key, 'payload': json.dumps(payload), 'cipher': b'preserved legacy ciphertext'})
        connection.execute(text('INSERT INTO personal_sync_records (key,snapshot,heads,applied_heads) VALUES (:key,:state,:heads,:heads)'),
            {'key': record_key, 'state': json.dumps({'contact_name': 'Saved Contact'}), 'heads': json.dumps([event_id])})
    migrate_database(engine)
    with Session(engine) as session:
        event = session.get(PersonalSyncEvent, event_id)
        assert event.payload == payload and event.ciphertext == b'preserved legacy ciphertext'
        assert not event.uploaded and event.batch_id is None
        assert session.get(PersonalSyncRecord, record_key).snapshot == {'contact_name': 'Saved Contact'}
        assert session.get(PersonalSyncSettings, 1).enabled
    engine.dispose()


def test_existing_device_no_longer_requires_personal_sync_opt_in(legacy_database, tmp_path):
    with legacy_database('0039_letter_sync') as connection:
        connection.execute(text('INSERT INTO personal_sync_settings (id,enabled) VALUES (1,0)'))
    engine = create_database(tmp_path)
    try:
        migrate_database(engine)
        with Session(engine) as session:
            assert session.get(PersonalSyncSettings, 1).enabled
    finally:
        engine.dispose()
