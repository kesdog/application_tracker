"""Allowlisted CV/contact values; no credentials, approvals or message bodies."""
import base64
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID, uuid5

from pydantic import Field, TypeAdapter, model_validator
from sqlalchemy import select
from sqlalchemy.orm import load_only

from app.documents import MAX_UPLOAD_BYTES, _clean_filename
from app.models import Application, ApplicationDocument, FollowUp, RecipientCandidate, DocumentType, LibraryDocument
from app.sync.crypto import canonical
from app.sync.extended_projection import extended_projection, general_resume_projection
from app.sync.schemas import WireModel
from app.sync.template_sync import TemplateState, capture_templates

CONTACT_FIELDS = ('contact_name', 'contact_email', 'phone_number', 'contact_type')
RECIPIENT_FIELDS = ('recipient_name', 'recipient_email', 'recipient_source_url')
CANDIDATE_FIELDS = {'name', 'email', 'emails', 'phone', 'phone_number', 'role', 'kind', 'source_url',
    'source_urls', 'profile_urls', 'fetched_at', 'source_last_updated', 'company_match', 'vacancy_match',
    'requires_review', 'stale', 'excluded', 'exclusion_reason', 'association', 'evidence', 'field_evidence',
    'fit', 'contact_priority', 'deliverability', 'email_status', 'site_identity', 'employer_match', 'publication',
    'purpose', 'personal_ownership', 'source_region', 'source_sector', 'source_observations', 'vacancy_evidence',
    'vacancy_responsibility', 'recruitment_instructions_confirmed', 'identity_warning', 'identity_required',
    'extraction_quality', 'cache_stale', 'search_provenance'}
KINDS = {'application', 'followup', 'recipient_candidate', 'general_resume', 'document', 'library_document', 'templates'}


class ContactState(WireModel):
    deleted: bool = False
    contact_name: str | None = Field(default=None, max_length=300)
    contact_email: str | None = Field(default=None, max_length=320)
    phone_number: str | None = Field(default=None, max_length=30)
    contact_type: str = Field(default='EMAIL', pattern='^(EMAIL|PHONE)$')


class CandidateState(WireModel):
    deleted: bool = False
    application_id: UUID
    context: dict
    value: dict
    created_at: datetime


class RecipientState(WireModel):
    deleted: bool = False
    application_id: UUID
    recipient_name: str | None = Field(default=None, max_length=300)
    recipient_email: str | None = Field(default=None, max_length=320)
    recipient_source_url: str | None = Field(default=None, max_length=2048)


class CVState(WireModel):
    deleted: bool = False
    application_id: UUID | None = None
    filename: str = Field(default='', max_length=500)
    content_base64: str | None = None
    external_reference: str | None = Field(default=None, max_length=2048)

    @model_validator(mode='after')
    def safe_file(self):
        if self.deleted:
            return self
        if _clean_filename(self.filename) != self.filename:
            raise ValueError('Invalid synchronized CV filename')
        if bool(self.content_base64) == bool(self.external_reference):
            raise ValueError('A synchronized CV requires one file or web reference')
        if self.content_base64:
            if len(self.content_base64) > (MAX_UPLOAD_BYTES + 2) // 3 * 4:
                raise ValueError('The synchronized CV exceeds the size limit')
            raw = base64.b64decode(self.content_base64, validate=True)
            if not raw or len(raw) > MAX_UPLOAD_BYTES:
                raise ValueError('The synchronized CV exceeds the size limit')
        if self.external_reference:
            url = urlsplit(self.external_reference)
            if url.scheme not in {'http', 'https'} or not url.hostname or url.username or url.password:
                raise ValueError('Only web CV references can be synchronized')
        return self


class LibraryState(CVState):
    type: str = Field(pattern='^(CV|COVER_LETTER)$')
    created_at: datetime


STATES = {'templates': TemplateState, 'application': ContactState, 'recipient_candidate': CandidateState,
          'library_document': LibraryState,
          'document': CVState, 'general_resume': CVState, 'followup': RecipientState}
FIELD_ADAPTERS = {kind: {name: TypeAdapter(field.rebuild_annotation()) for name, field in model.model_fields.items()}
                  for kind, model in STATES.items()}


def validate_state(kind, state):
    if kind not in STATES or len(canonical(state)) > 32 * 1024 * 1024:
        raise ValueError('Unsupported personal sync content')
    result = STATES[kind].model_validate(state).model_dump(mode='json')
    if kind == 'document' and not result['application_id']:
        raise ValueError('An application CV requires its application')
    if kind == 'library_document' and (result['application_id'] or result['external_reference']
            or (not result['deleted'] and not result['content_base64'])):
        raise ValueError('A library document requires local file contents and no application')
    if kind == 'general_resume' and not result['deleted'] and not result['content_base64']:
        raise ValueError('The General CV requires its file contents')
    if kind == 'general_resume' and not result['deleted']:
        from app.documents import extract_evidence
        if (Path(result['filename']).suffix.lower() not in {'.pdf', '.docx', '.txt', '.md'}
                or extract_evidence(base64.b64decode(result['content_base64'], validate=True), result['filename'])['status'] != 'available'):
            raise ValueError('The synchronized General CV has no readable text')
    if kind == 'recipient_candidate':
        if (len(canonical(result)) > 256 * 1024 or set(result['value']) - CANDIDATE_FIELDS
                or set(result['context']) - {'company', 'job_title', 'job_url', 'location', 'mail_evidence_version'}
                or not isinstance(result['value'].get('contact_priority', {}), dict)):
            raise ValueError('Invalid synchronized contact evidence')
    return result


def resume_id(workspace_id):
    return str(uuid5(UUID(workspace_id), 'general-resume'))


def capture(session, data_dir, workspace_id):
    result = capture_templates(session, workspace_id)
    active = list(session.scalars(select(Application).where(Application.deleted_at.is_(None))
        .options(load_only(Application.id, *(getattr(Application, field) for field in CONTACT_FIELDS)))))
    ids = {app.id for app in active}
    for app in active:
        if any(getattr(app, field) for field in CONTACT_FIELDS[:3]):
            result['application:' + app.id] = validate_state('application',
                {field: getattr(app, field).value if hasattr(getattr(app, field), 'value') else getattr(app, field) for field in CONTACT_FIELDS})
    for row in session.scalars(select(RecipientCandidate)):
        if row.application_id not in ids:
            continue
        from app.recipient_reports import clean
        result['recipient_candidate:' + row.id] = validate_state('recipient_candidate', {
            'application_id': row.application_id, 'context': {k: v for k, v in row.context.items()
                if k in {'company', 'job_title', 'job_url', 'location', 'mail_evidence_version'}},
            'value': clean({k: v for k, v in row.value.items() if k in CANDIDATE_FIELDS}),
            'created_at': row.created_at.isoformat()})
    for row in session.scalars(select(FollowUp).options(load_only(FollowUp.id, FollowUp.application_id,
            *(getattr(FollowUp, field) for field in RECIPIENT_FIELDS)))):
        if row.application_id in ids and any(getattr(row, field) for field in RECIPIENT_FIELDS[:2]):
            result['followup:' + row.id] = validate_state('followup', {'application_id': row.application_id,
                **{field: getattr(row, field) for field in RECIPIENT_FIELDS}})
    general = general_resume_projection(data_dir)
    if general:
        result['general_resume:' + resume_id(workspace_id)] = validate_state('general_resume', {**general[0], **general[1]})
    for row in session.scalars(select(LibraryDocument)):
        result['library_document:' + row.id] = validate_state('library_document', {
            'type': row.type.value, 'filename': row.filename,
            'created_at': row.created_at.isoformat(),
            'content_base64': base64.b64encode(row.content).decode('ascii')})
    for row in session.scalars(select(ApplicationDocument).where(ApplicationDocument.type == DocumentType.CV)):
        if row.application_id not in ids:
            continue
        if row.external_reference and urlsplit(row.external_reference).scheme not in {'https', 'http'}:
            continue  # Local disk references are not files owned by this workspace.
        public, private = extended_projection('document', row, data_dir)
        result['document:' + row.id] = validate_state('document', {'deleted': public['deleted'],
            **{field: private.get(field) for field in ('application_id', 'filename', 'content_base64', 'external_reference')}})
    return result
