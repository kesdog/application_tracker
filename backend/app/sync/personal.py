"""Automatic encrypted CV/contact/template transfer using the workspace key."""
from datetime import datetime, timezone
import hashlib
import threading
import base64

from sqlalchemy import func, select, text, update
from sqlalchemy.orm import Session

from app.resume_storage import resume_lock
from app.sync.crypto import canonical
from app.sync.models import SyncWorkspace
from app.sync.personal_journal import append, capture_local, merge_records, variants
from app.sync.personal_models import PersonalSyncBatch, PersonalSyncEvent, PersonalSyncInbox, PersonalSyncRecord, PersonalSyncSettings
from app.sync.personal_projection import capture
from app.sync.personal_batches import decode_batch, prepare_batches
from app.sync.selective_crypto import MAX_ENVELOPE_BYTES
from app.sync.channel_feed import receive_pages

PREFIX = 'tracker-personal-v2-'
LIBRARY_PREFIX = 'tracker-library-v1-'


class PersonalSync:
    def __init__(self, compact, data_dir, *, transport=None, library_transport=None, automatic=True):
        self.compact, self.engine, self.data_dir = compact, compact.engine, data_dir
        self.transport = transport
        self.library_transport = library_transport or transport
        self.automatic = automatic
        self.lock = threading.RLock()
        self.running = False

    def status(self):
        with Session(self.engine) as session:
            settings = session.get(PersonalSyncSettings, 1)
            pending = session.scalar(select(func.count()).select_from(PersonalSyncEvent).where(PersonalSyncEvent.uploaded.is_(False))) or 0
            conflicts = session.scalar(select(func.count()).select_from(PersonalSyncRecord).where(
                PersonalSyncRecord.reason.is_not(None), PersonalSyncRecord.reason != 'missing_application')) or 0
            waiting = session.scalar(select(func.count()).select_from(PersonalSyncRecord).where(PersonalSyncRecord.reason == 'missing_application')) or 0
            observed = session.scalar(select(func.count()).select_from(PersonalSyncInbox)) or 0
            workspace = session.get(SyncWorkspace, 1)
            connected = bool(workspace and not workspace.restored and workspace.secret_reference)
            return {'enabled': connected and (settings.enabled if settings else self.automatic), 'running': self.running,
                'remote_objects': observed,
                'pending_uploads': pending, 'conflicts': conflicts, 'waiting_for_applications': waiting,
                'last_success': settings.last_success if settings else None, 'error': settings.error if settings else None}

    def configure(self, enabled):
        with self.lock, Session(self.engine) as session:
            workspace = session.get(SyncWorkspace, 1)
            if enabled and (not workspace or workspace.restored or not workspace.secret_reference):
                raise ValueError('Connect and initialize encrypted sync before sharing CVs and contacts.')
            settings = session.get(PersonalSyncSettings, 1)
            if settings is None:
                settings = PersonalSyncSettings(id=1)
                session.add(settings)
            settings.enabled, settings.error = enabled, None
            session.commit()
        return self.status()

    def _workspace(self):
        with Session(self.engine) as session:
            workspace = session.get(SyncWorkspace, 1)
            if not workspace or workspace.restored:
                raise ValueError('Restore encrypted sync before sharing CVs and contacts.')
            return workspace.workspace_id, self.compact._key(workspace)

    def _capture(self, workspace_id, key, *, merge=False):
        with resume_lock(self.data_dir), Session(self.engine) as session:
            session.info['sync_import'] = True
            session.execute(text('BEGIN IMMEDIATE'))
            # Recheck local edits after network reads, before applying remote data.
            capture_local(session, self.data_dir, workspace_id, key)
            session.flush()
            if merge:
                merge_records(session, self.data_dir, workspace_id)
            session.commit()

    def _receive(self, workspace_id, key, transport, channel):
        with Session(self.engine) as session:
            known = set(session.scalars(select(PersonalSyncInbox.file_id)))
        for files in receive_pages(self.engine, transport, channel, workspace_id):
            self._receive_files(files, workspace_id, key, transport, known)

    def _receive_files(self, files, workspace_id, key, transport, known):
        for file in files:
            if file['id'] in known:
                continue
            if int(file.get('size') or 0) > MAX_ENVELOPE_BYTES:
                raise ValueError('The encrypted personal sync bundle exceeds its size limit')
            value = transport.download(file['id'])
            # Unrelated workspaces can share this app-data folder.
            import json
            raw_header = json.loads(value).get('header', {})
            if raw_header.get('workspace_id') != workspace_id:
                continue
            header, events = decode_batch(value, key, workspace_id)
            digest = hashlib.sha256(canonical(events)).hexdigest()
            with Session(self.engine) as session:
                session.execute(text('BEGIN IMMEDIATE'))
                for event in events:
                    existing = session.get(PersonalSyncEvent, event['event_id'])
                    if existing and existing.payload != event:
                        raise ValueError('A personal sync event ID was reused')
                    if not existing:
                        session.add(PersonalSyncEvent(event_id=event['event_id'],
                            record_key=event['kind'] + ':' + event['entity_id'],
                            payload=event, ciphertext=None, uploaded=True))
                    else:
                        existing.uploaded = True
                local = session.get(PersonalSyncBatch, header['object_id'])
                if local:
                    if decode_batch(local.ciphertext, key, workspace_id) != (header, events):
                        raise ValueError('The personal sync bundle differs from its upload intent')
                    local.uploaded = True
                seen = session.get(PersonalSyncInbox, file['id'])
                if not seen:
                    session.add(PersonalSyncInbox(file_id=file['id'], object_id=header['object_id'], digest=digest))
                elif seen.digest != digest:
                    raise ValueError('A personal sync object changed')
                session.commit()
                known.add(file['id'])

    def run(self):
        if not self.status()['enabled']:
            return
        with self.lock:
            self.running = True
            try:
                workspace_id, key = self._workspace()
                with Session(self.engine) as session:
                    if session.get(PersonalSyncSettings, 1) is None:
                        session.add(PersonalSyncSettings(id=1, enabled=True))
                        session.commit()
                if self.transport is None:
                    self.transport = self.compact.transport.scoped(
                        prefix=PREFIX, protocol='tracker-personal-v2')
                if self.library_transport is None:
                    self.library_transport = self.compact.transport.scoped(
                        prefix=LIBRARY_PREFIX, protocol='tracker-library-v1')
                if self.transport.identity() != self.compact.transport.identity() or self.library_transport.identity() != self.compact.transport.identity():
                    raise ValueError('The connected Google account does not match this workspace')
                self._capture(workspace_id, key)
                self._receive(workspace_id, key, self.transport, 'personal')
                self._receive(workspace_id, key, self.library_transport, 'library')
                self._capture(workspace_id, key, merge=True)
                prepare_batches(self.engine, workspace_id, key)
                while True:
                    # Do not load every pending CV into memory at once.
                    with Session(self.engine) as session:
                        pending = session.execute(select(PersonalSyncBatch.batch_id, PersonalSyncBatch.ciphertext, PersonalSyncBatch.channel)
                            .where(PersonalSyncBatch.uploaded.is_(False)).limit(1)).first()
                    if pending is None:
                        break
                    batch_id, value, channel = pending
                    transport = self.library_transport if channel == 'library' else self.transport
                    transport.upload_immutable(batch_id, value)
                    with Session(self.engine) as session:
                        session.get(PersonalSyncBatch, batch_id).uploaded = True
                        session.execute(update(PersonalSyncEvent).where(PersonalSyncEvent.batch_id == batch_id).values(uploaded=True))
                        session.commit()
                with Session(self.engine) as session:
                    settings = session.get(PersonalSyncSettings, 1)
                    settings.last_success = datetime.now(timezone.utc).isoformat()
                    settings.error = None
                    session.commit()
            except Exception:
                with Session(self.engine) as session:
                    settings = session.get(PersonalSyncSettings, 1)
                    if settings:
                        settings.error = 'CV and contact sync could not finish. Local data and pending changes are preserved.'
                        session.commit()
                raise
            finally:
                self.running = False

    def conflicts(self):
        with Session(self.engine) as session:
            result = []
            for record in session.scalars(select(PersonalSyncRecord).where(PersonalSyncRecord.reason.is_not(None))):
                if record.reason == 'missing_application':
                    continue
                options = variants(session, record)
                def preview(state):
                    if 'subject_template' in state:
                        labels = {'signature': 'Signature', 'language': 'Language', 'tone': 'Tone', 'instructions': 'Instructions',
                            'subject_template': 'Subject', 'body_template': 'Message', 'motivation_letter_template': 'Motivation letter'}
                        return '\n\n'.join(label + ': ' + state.get(name, '')[:3000] for name, label in labels.items())
                    if state.get('content_base64'):
                        try:
                            from app.documents import extract_evidence
                            return extract_evidence(base64.b64decode(state['content_base64'], validate=True), state.get('filename', 'CV.txt'))['text'][:1000]
                        except Exception:
                            return ''
                    return '\n'.join(str(value) for value in (state.get('contact_email'), state.get('phone_number'),
                        state.get('value', {}).get('email'), state.get('value', {}).get('source_url')) if value)
                result.append({'key': record.key, 'heads': record.heads, 'reason': record.reason,
                    'versions': [{'head': item['head'], 'filename': item['state'].get('filename'),
                        'contact_name': item['state'].get('contact_name') or item['state'].get('recipient_name') or item['state'].get('value', {}).get('name'),
                        'deleted': bool(item['state'].get('deleted')), 'preview': preview(item['state'])} for item in options]})
            return result

    def resolve(self, record_key, expected_heads, choice):
        with self.lock, resume_lock(self.data_dir), Session(self.engine) as session:
            session.info['sync_import'] = True
            session.execute(text('BEGIN IMMEDIATE'))
            record = session.get(PersonalSyncRecord, record_key)
            if not record or set(record.heads) != set(expected_heads):
                raise ValueError('This conflict changed. Refresh and review the current versions.')
            workspace = session.get(SyncWorkspace, 1)
            current = capture(session, self.data_dir, workspace.workspace_id).get(record_key)
            if choice != 'local' and current is not None and current != record.snapshot:
                raise ValueError('Local data changed. Sync again before choosing another version.')
            selected = (current or {**record.snapshot, 'deleted': True}) if choice == 'local' else next(
                (item['state'] for item in variants(session, record) if item['head'] == choice), None)
            if not selected:
                raise ValueError('Choose an available version to resolve this conflict.')
            append(session, workspace.workspace_id, self.compact._key(workspace), record_key, selected, resolution=True)
            session.flush()
            # Resolution may choose a remote version; do not mark it applied until
            # the materializer has written the selected file/contact locally.
            session.get(PersonalSyncRecord, record_key).applied_heads = []
            merge_records(session, self.data_dir, workspace.workspace_id)
            session.commit()
        return self.status()
