"""Independent, encrypted appDataFolder channel; compact v1 clients ignore it.

Letter attachments are immutable versions, so simultaneous saves never overwrite
one another. Desktop-owned context snapshots let the APK generate independently;
provider credentials never enter this channel.
"""
import base64
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import documents, followup_templates, motivation_letters
from app.letter_files import MAX_LETTER_BYTES, read_upload, sanitize
from app.models import Application, ApplicationDocument, DocumentType, InvalidationEvent
from app.sync.crypto import canonical
from app.sync.letter_models import LetterSyncObject, LetterSyncInbox, LetterSyncSource
from app.sync.models import SyncWorkspace
from app.sync.personal_domain import _write
from app.sync.selective_crypto import seal_extended, open_extended
from app.sync.channel_feed import receive_pages

PREFIX = 'tracker-letters-v1-'


class LetterFile(BaseModel):
    model_config = ConfigDict(extra='forbid')
    application_id: UUID
    filename: str = Field(min_length=1, max_length=500)
    content_base64: str = Field(min_length=1, max_length=(MAX_LETTER_BYTES + 2) // 3 * 4)
    created_at: datetime


def validate_payload(kind, payload):
    if kind == 'document':
        result = LetterFile.model_validate(payload).model_dump(mode='json')
        if documents._clean_filename(result['filename']) != result['filename']:
            raise ValueError('Unsafe synchronized letter filename')
        raw = base64.b64decode(result['content_base64'], validate=True)
        read_upload(raw, result['filename'])
        return result
    if kind == 'letter_context':
        if (not isinstance(payload, dict) or set(payload) != {'application_id', 'created_at', 'application', 'documents'}
                or not isinstance(payload['application'], dict) or not isinstance(payload['documents'], list)
                or set(payload['application']) - {'company', 'job_title', 'description', 'requirements', 'language'}
                or len(payload['documents']) > 6 or len(canonical(payload)) > 1024 * 1024):
            raise ValueError('Invalid letter context')
        UUID(payload['application_id']); datetime.fromisoformat(payload['created_at'].replace('Z', '+00:00'))
        for document in payload['documents']:
            if (not isinstance(document, dict) or set(document) != {'filename', 'text'}
                    or not all(isinstance(value, str) for value in document.values()) or len(document['text']) > 20000 or len(document['filename']) > 500):
                raise ValueError('Invalid letter evidence')
        if any(value is not None and not isinstance(value, str) for value in payload['application'].values()):
            raise ValueError('Invalid letter application context')
        for field, limit in {'company': 300, 'job_title': 300, 'description': 30000, 'requirements': 30000, 'language': 80}.items():
            if len(payload['application'].get(field) or '') > limit:
                raise ValueError('Letter context exceeds its size limit')
        return payload
    if kind == 'letter_template':
        if (not isinstance(payload, dict) or set(payload) != {'created_at', 'template', 'signature', 'language', 'tone', 'resume'}
                or not all(isinstance(value, str) for value in payload.values())
                or len(canonical(payload)) > 256 * 1024):
            raise ValueError('Invalid synchronized letter template')
        for field, limit in {'created_at': 80, 'template': 30000, 'signature': 3000, 'language': 80, 'tone': 120, 'resume': 20000}.items():
            if len(payload[field]) > limit:
                raise ValueError('Letter template exceeds its size limit')
        datetime.fromisoformat(payload['created_at'].replace('Z', '+00:00'))
        return payload
    raise ValueError('Unsupported letter sync object')


def digest(payload):
    return hashlib.sha256(canonical(payload)).hexdigest()


class LetterSync:
    def __init__(self, compact, data_dir, *, transport=None):
        self.compact, self.engine, self.data_dir = compact, compact.engine, Path(data_dir)
        self.transport = transport

    def _put(self, session, workspace_id, key, object_id, kind, payload, *, applied=True, local_digest=None):
        payload = validate_payload(kind, payload)
        existing = session.get(LetterSyncObject, object_id)
        if existing:
            if existing.digest != digest(payload):
                raise ValueError('A letter version ID was reused with different contents')
            return existing
        public = {'type': 'COVER_LETTER', 'deleted': False} if kind == 'document' else {}
        row = LetterSyncObject(id=object_id, kind=kind, payload=payload, digest=digest(payload),
            ciphertext=seal_extended(workspace_id, object_id, object_id, kind, public, payload, key),
            uploaded=False, applied=applied, local_digest=local_digest)
        session.add(row)
        return row

    def _snapshot(self, session, workspace_id, key, kind, value, *, source, meaningful):
        # Track the last local value separately: reverting a template is a new version too.
        previous = session.get(LetterSyncSource, source)
        current_digest = digest(value)
        if previous and previous.digest == current_digest:
            return
        if not meaningful and previous is None:
            return  # A newly paired device must not publish empty defaults over existing evidence.
        row = self._put(session, workspace_id, key, str(uuid4()), kind,
            {**value, 'created_at': datetime.now(timezone.utc).isoformat()})
        row.source = source
        if previous:
            previous.digest = current_digest
        else:
            session.add(LetterSyncSource(key=source, digest=current_digest))

    def _capture(self, workspace_id, key):
        with Session(self.engine) as session:
            general = followup_templates.current_settings(session)
            resume = documents.general_resume(self.data_dir)
            self._snapshot(session, workspace_id, key, 'letter_template', {
                'template': general.get('motivation_letter_template') or motivation_letters.DEFAULT_TEMPLATE,
                'signature': general['signature'], 'language': general['language'], 'tone': general['tone'],
                'resume': resume.get('text', '') if resume else ''}, source='profile',
                meaningful=bool(resume or general['signature'] or general.get('motivation_letter_template')
                    or general['language'] != 'English' or general['tone'] != 'Professional and concise'))
            for app in session.scalars(select(Application).where(Application.deleted_at.is_(None))):
                cvs = [entry for entry in documents.tailoring_evidence(session, app.id, self.data_dir, document_types={DocumentType.CV})
                       if entry['type'] == 'CV' and entry.get('text')]
                self._snapshot(session, workspace_id, key, 'letter_context', {'application_id': app.id,
                    'application': {**{field: getattr(app, field) for field in ('company', 'job_title', 'description', 'requirements')},
                                    'language': (app.followup_customization or {}).get('language') or ''},
                    'documents': [{'filename': entry['filename'], 'text': entry['text']} for entry in cvs]}, source='context:' + app.id,
                    meaningful=bool(cvs or app.description or app.requirements or (app.followup_customization or {}).get('language')))
            for item in session.scalars(select(ApplicationDocument).join(Application).where(
                    ApplicationDocument.type == DocumentType.COVER_LETTER, Application.deleted_at.is_(None))):
                if not item.storage_path or Path(item.filename).suffix.lower() not in {'.pdf', '.txt'}:
                    continue
                existing = session.get(LetterSyncObject, item.id)
                if existing:
                    continue  # Attachments are immutable; edited letters receive new IDs.
                path, _ = documents.uploaded_path(session, item.application_id, item.id, self.data_dir)
                with path.open('rb') as stream:
                    raw = stream.read(MAX_LETTER_BYTES + 1)
                self._put(session, workspace_id, key, item.id, 'document', {'application_id': item.application_id,
                    'filename': item.filename, 'content_base64': base64.b64encode(raw).decode(),
                    'created_at': item.created_at.replace(tzinfo=timezone.utc).isoformat()},
                    local_digest=hashlib.sha256(raw).hexdigest())
            session.commit()

    def _receive(self, workspace_id, key):
        with Session(self.engine) as session:
            known = set(session.scalars(select(LetterSyncInbox.file_id)))
        for files in receive_pages(self.engine, self.transport, 'letters', workspace_id):
            self._receive_files(files, workspace_id, key, known)

    def _receive_files(self, files, workspace_id, key, known):
        for file in files:
            if file['id'] in known:
                continue
            if int(file.get('size') or 0) > 5 * 1024 * 1024:
                raise ValueError('Encrypted letter exceeds the size limit')
            raw = self.transport.download(file['id'])
            if json.loads(raw).get('header', {}).get('workspace_id') != workspace_id:
                continue
            header, payload = open_extended(raw, key, workspace_id)
            if header['object_id'] != header['entity_id']:
                raise ValueError('Invalid letter version identity')
            expected = {'type': 'COVER_LETTER', 'deleted': False} if header['kind'] == 'document' else {}
            if header['public'] != expected:
                raise ValueError('Invalid letter public metadata')
            with Session(self.engine) as session:
                row = self._put(session, workspace_id, key, header['object_id'], header['kind'], payload, applied=False)
                row.uploaded = True
                session.add(LetterSyncInbox(file_id=file['id'], object_id=row.id, digest=row.digest))
                session.commit()
                known.add(file['id'])

    def _apply(self):
        with Session(self.engine) as session:
            for row in session.scalars(select(LetterSyncObject).where(LetterSyncObject.applied.is_(False))):
                if row.kind != 'document':
                    row.applied = True  # Contexts are evidence; never overwrite desktop settings or job details.
                    continue
                value = validate_payload(row.kind, row.payload)
                parent = session.get(Application, value['application_id'])
                if parent is None or parent.deleted_at:
                    continue
                existing = session.get(ApplicationDocument, row.id)
                if existing:
                    if existing.application_id != parent.id or existing.type != DocumentType.COVER_LETTER:
                        raise ValueError('A synchronized letter cannot replace another document')
                    path, _ = documents.uploaded_path(session, parent.id, existing.id, self.data_dir)
                    if hashlib.sha256(path.read_bytes()).hexdigest() != hashlib.sha256(base64.b64decode(value['content_base64'], validate=True)).hexdigest():
                        raise ValueError('A letter version ID was reused with different contents')
                    row.applied = True
                    continue
                raw = sanitize(base64.b64decode(value['content_base64'], validate=True), value['filename'])
                root = (self.data_dir / 'documents').resolve()
                folder = root / parent.id
                if folder.is_symlink() or not folder.resolve().is_relative_to(root):
                    raise ValueError('Unsafe letter destination')
                path = folder / (row.id + '-' + hashlib.sha256(raw).hexdigest() + Path(value['filename']).suffix.lower())
                _write(path, raw)
                created = datetime.fromisoformat(value['created_at'].replace('Z', '+00:00')).astimezone(timezone.utc).replace(tzinfo=None)
                session.add(ApplicationDocument(id=row.id, application_id=parent.id, type=DocumentType.COVER_LETTER,
                    filename=value['filename'], storage_path=str(path), created_at=created))
                row.applied, row.local_digest = True, hashlib.sha256(raw).hexdigest()
                session.add(InvalidationEvent(topic='document.updated', application_id=parent.id))
            session.commit()

    def run(self):
        with Session(self.engine) as session:
            workspace = session.get(SyncWorkspace, 1)
            if not workspace or workspace.restored:
                return
            workspace_id, subject, key = workspace.workspace_id, workspace.subject, self.compact._key(workspace)
        if self.transport is None:
            self.transport = self.compact.transport.scoped(prefix=PREFIX, protocol='tracker-letters-v1')
        if self.transport.identity() != subject:
            raise ValueError('The connected Google account does not match this workspace')
        self._receive(workspace_id, key)
        self._apply()
        self._capture(workspace_id, key)
        with Session(self.engine) as session:
            pending = list(session.scalars(select(LetterSyncObject).where(LetterSyncObject.uploaded.is_(False))))
            for row in pending:
                if self.transport.identity() != subject:
                    raise ValueError('The connected Google account does not match this workspace')
                self.transport.upload_immutable(row.id, row.ciphertext)
                row.uploaded = True
                session.commit()
