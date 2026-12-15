from datetime import date, datetime, timezone
from enum import Enum
from uuid import uuid4

from sqlalchemy import Boolean, CheckConstraint, Enum as SqlEnum, ForeignKey, JSON, LargeBinary, String, Text, UniqueConstraint, case, func, select
from sqlalchemy.orm import DeclarativeBase, Mapped, column_property, mapped_column


class Base(DeclarativeBase):
    pass


class LinkedEmailScan(Base):
    """Durable, application-bound work; a pasted reference never means processed."""
    __tablename__ = 'linked_email_scans'
    __table_args__ = (UniqueConstraint('application_id', 'message_id', name='uq_linked_email_message'),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    application_id: Mapped[str] = mapped_column(ForeignKey('applications.id'), index=True)
    message_id: Mapped[str] = mapped_column(String(64))
    reference: Mapped[str] = mapped_column(String(2048))
    mailbox_email: Mapped[str | None] = mapped_column(String(320))
    state: Mapped[str] = mapped_column(String(24), default='PENDING', index=True)
    error: Mapped[str | None] = mapped_column(String(500))
    evidence: Mapped[dict | None] = mapped_column(JSON)
    result: Mapped[dict | None] = mapped_column(JSON)
    application_revision: Mapped[int | None]
    attempts: Mapped[int] = mapped_column(default=0)
    next_attempt_at: Mapped[datetime] = mapped_column(default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
    lease_token: Mapped[str | None] = mapped_column(String(36))
    lease_until: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
    updated_at: Mapped[datetime] = mapped_column(default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))


class ApplicationStatus(str, Enum):
    SUBMITTED = "SUBMITTED"
    INTERVIEW = "INTERVIEW"
    CLOSED = "CLOSED"


class ApplicationOutcome(str, Enum):
    SUCCESSFUL = "SUCCESSFUL"
    UNSUCCESSFUL = "UNSUCCESSFUL"
    WITHDRAWN = "WITHDRAWN"
    JOB_CANCELLED = "JOB_CANCELLED"
    GHOSTED = "GHOSTED"


class PostingStatus(str, Enum):
    UNKNOWN = "UNKNOWN"
    LIVE = "LIVE"
    CLOSED = "CLOSED"


class ContactType(str, Enum):
    EMAIL = "EMAIL"
    PHONE = "PHONE"


class DeadlineKind(str, Enum):
    APPLICATION_CLOSING = "APPLICATION_CLOSING"
    FIRST_ROUND = "FIRST_ROUND"


class ActorType(str, Enum):
    HUMAN = "HUMAN"
    AGENT = "AGENT"
    SYSTEM = "SYSTEM"


class Application(Base):
    __tablename__ = "applications"
    __table_args__ = (
        CheckConstraint("length(trim(coalesce(job_url, ''))) > 0 OR length(trim(coalesce(email_reference, ''))) > 0", name="application_source_required"),
        CheckConstraint("length(trim(job_title)) > 0 AND length(trim(company)) > 0", name="application_title_company_required"),
        CheckConstraint("outcome IS NULL OR status = 'CLOSED'", name="application_outcome_requires_closed"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    revision: Mapped[int] = mapped_column(default=1, server_default="1")
    __mapper_args__ = {"version_id_col": revision}
    job_title: Mapped[str] = mapped_column(String(300))
    company: Mapped[str] = mapped_column(String(300))
    intermediary: Mapped[str | None] = mapped_column(String(300))
    date_applied: Mapped[date]
    job_url: Mapped[str | None] = mapped_column(String(2048))
    email_reference: Mapped[str | None] = mapped_column(String(2048))
    phone_number: Mapped[str | None] = mapped_column(String(20))
    contact_email: Mapped[str | None] = mapped_column(String(320))
    contact_name: Mapped[str | None] = mapped_column(String(300))
    deadline: Mapped[date | None]
    deadline_kind: Mapped[DeadlineKind | None] = mapped_column(
        SqlEnum(DeadlineKind, native_enum=False, create_constraint=True, name="deadline_kind")
    )
    contact_type: Mapped[ContactType] = mapped_column(
        SqlEnum(ContactType, native_enum=False, create_constraint=True, name="contact_type"),
        default=ContactType.EMAIL, server_default="EMAIL",
    )
    location: Mapped[str | None] = mapped_column(String(300))
    remote_policy: Mapped[str | None] = mapped_column(String(300))
    contract_type: Mapped[str | None] = mapped_column(String(300))
    source: Mapped[str | None] = mapped_column(String(300))
    description: Mapped[str | None] = mapped_column(Text)
    requirements: Mapped[str | None] = mapped_column(Text)
    status: Mapped[ApplicationStatus] = mapped_column(
        SqlEnum(ApplicationStatus, native_enum=False, create_constraint=True, name="application_status"),
        default=ApplicationStatus.SUBMITTED, server_default="SUBMITTED",
    )
    outcome: Mapped[ApplicationOutcome | None] = mapped_column(
        SqlEnum(ApplicationOutcome, native_enum=False, create_constraint=True, name="application_outcome")
    )
    posting_status: Mapped[PostingStatus] = mapped_column(
        SqlEnum(PostingStatus, native_enum=False, create_constraint=True, name="posting_status"),
        default=PostingStatus.UNKNOWN, server_default="UNKNOWN",
    )
    # SQLite stores naive datetimes; this column always contains UTC.
    posting_last_checked_at: Mapped[datetime | None]
    posting_http_status: Mapped[int | None]
    posting_final_url: Mapped[str | None] = mapped_column(String(2048))
    posting_check_method: Mapped[str | None] = mapped_column(String(32))
    posting_check_reason: Mapped[str | None] = mapped_column(String(500))
    posting_check_failures: Mapped[int] = mapped_column(default=0, server_default="0")
    recipient_page_limit: Mapped[int | None]
    followup_delay_days: Mapped[int | None]
    max_followup_suggestions: Mapped[int | None]
    followup_instructions: Mapped[str] = mapped_column(Text, default="", server_default="")
    followup_customization: Mapped[dict] = mapped_column(JSON, default=dict, server_default="{}")
    followup_paused: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    deleted_at: Mapped[datetime | None]


class NoteType(str, Enum):
    GENERAL = "GENERAL"
    ASSESSMENT = "ASSESSMENT"
    EMAIL_DRAFT = "EMAIL_DRAFT"
    INTERVIEW = "INTERVIEW"
    AGENT = "AGENT"


class TaskStatus(str, Enum):
    PENDING = "PENDING"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"


class FollowUpStatus(str, Enum):
    PREPARED = "PREPARED"
    READY = "READY"
    PENDING = "PREPARED"  # Source compatibility for existing integrations.
    DRAFTED = "PREPARED"
    SENT = "SENT"
    CANCELLED = "CANCELLED"

    @classmethod
    def _missing_(cls, value):
        if value in ("PENDING", "DRAFTED"):
            return cls.PREPARED


class FollowUpChannel(str, Enum):
    EMAIL = "EMAIL"
    PHONE = "PHONE"
    BOTH = "BOTH"


class InterviewType(str, Enum):
    PHONE = "PHONE"
    HR = "HR"
    TECHNICAL = "TECHNICAL"
    ONSITE = "ONSITE"
    FINAL = "FINAL"
    OTHER = "OTHER"


class DocumentType(str, Enum):
    CV = "CV"
    COVER_LETTER = "COVER_LETTER"


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Note(Base):
    __tablename__ = "notes"
    __table_args__ = (CheckConstraint("length(trim(content)) > 0", name="note_content_required"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    application_id: Mapped[str] = mapped_column(ForeignKey("applications.id"), index=True)
    content: Mapped[str] = mapped_column(Text)
    type: Mapped[NoteType] = mapped_column(SqlEnum(NoteType, native_enum=False, create_constraint=True, name="note_type"), default=NoteType.GENERAL)
    created_by: Mapped[str] = mapped_column(String(300), default="HUMAN")
    created_at: Mapped[datetime] = mapped_column(default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(default=utc_now, onupdate=utc_now)


class Task(Base):
    __tablename__ = "tasks"
    __table_args__ = (
        CheckConstraint("length(trim(title)) > 0", name="task_title_required"),
        CheckConstraint("(status = 'COMPLETED' AND completed_at IS NOT NULL) OR (status != 'COMPLETED' AND completed_at IS NULL)", name="task_completion_consistent"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    application_id: Mapped[str] = mapped_column(ForeignKey("applications.id"), index=True)
    title: Mapped[str] = mapped_column(String(300))
    description: Mapped[str | None] = mapped_column(Text)
    due_at: Mapped[datetime | None]
    completed_at: Mapped[datetime | None]
    status: Mapped[TaskStatus] = mapped_column(SqlEnum(TaskStatus, native_enum=False, create_constraint=True, name="task_status"), default=TaskStatus.PENDING)


class FollowUp(Base):
    __tablename__ = "followups"
    __table_args__ = (
        UniqueConstraint("application_id", "sequence_number", name="followup_sequence_unique"),
        CheckConstraint("sequence_number > 0", name="followup_sequence_positive"),
        CheckConstraint("(status = 'SENT' AND sent_at IS NOT NULL) OR (status != 'SENT' AND sent_at IS NULL)", name="followup_sent_consistent"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    application_id: Mapped[str] = mapped_column(ForeignKey("applications.id"), index=True)
    sequence_number: Mapped[int]
    due_at: Mapped[datetime]
    sent_at: Mapped[datetime | None]
    status: Mapped[FollowUpStatus] = mapped_column(SqlEnum(FollowUpStatus, native_enum=False, create_constraint=True, name="followup_status"), default=FollowUpStatus.PENDING)
    is_automatic: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    channel: Mapped[FollowUpChannel] = mapped_column(SqlEnum(FollowUpChannel, native_enum=False, create_constraint=False, name="followup_channel"), default=FollowUpChannel.EMAIL, server_default="EMAIL")
    template_reference: Mapped[str | None] = mapped_column(String(2048))
    subject: Mapped[str] = mapped_column(Text, default="", server_default="")
    body: Mapped[str] = mapped_column(Text, default="", server_default="")
    message_language: Mapped[str] = mapped_column(String(80), default="en", server_default="en")
    template_snapshot: Mapped[dict] = mapped_column(JSON, default=dict, server_default="{}")
    variable_snapshot: Mapped[dict] = mapped_column(JSON, default=dict, server_default="{}")
    customization: Mapped[dict] = mapped_column(JSON, default=dict, server_default="{}")
    instructions: Mapped[str] = mapped_column(Text, default="", server_default="")
    revision: Mapped[int] = mapped_column(default=1, server_default="1")
    approved_revision: Mapped[int | None]
    prepared_at: Mapped[datetime | None]
    updated_at: Mapped[datetime] = mapped_column(default=utc_now, onupdate=utc_now)
    snoozed_until: Mapped[datetime | None]
    archived_at: Mapped[datetime | None]
    parent_followup_id: Mapped[str | None] = mapped_column(String(36))
    recipient_email: Mapped[str | None] = mapped_column(String(320))
    recipient_name: Mapped[str | None] = mapped_column(String(300))
    recipient_source_url: Mapped[str | None] = mapped_column(String(2048))


class FollowUpMessageVersion(Base):
    __tablename__ = "followup_message_versions"
    __table_args__ = (UniqueConstraint("followup_id", "fingerprint", name="followup_message_version_unique"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    followup_id: Mapped[str] = mapped_column(ForeignKey("followups.id", ondelete="CASCADE"), index=True)
    language: Mapped[str] = mapped_column(String(80))
    fingerprint: Mapped[str] = mapped_column(String(64))
    subject: Mapped[str] = mapped_column(Text)
    body: Mapped[str] = mapped_column(Text)
    instructions: Mapped[str] = mapped_column(Text)
    customization: Mapped[dict] = mapped_column(JSON)
    template_snapshot: Mapped[dict] = mapped_column(JSON)
    variable_snapshot: Mapped[dict] = mapped_column(JSON)
    source_revision: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(default=utc_now)
    last_used_at: Mapped[datetime] = mapped_column(default=utc_now)


class RecipientDiscovery(Base):
    __tablename__ = "recipient_discovery"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    application_id: Mapped[str] = mapped_column(ForeignKey("applications.id"), unique=True)
    state: Mapped[str] = mapped_column(String(20), default="QUEUED", index=True)
    context: Mapped[dict] = mapped_column(JSON, default=dict)
    requested_at: Mapped[datetime] = mapped_column(default=utc_now)
    started_at: Mapped[datetime | None]
    completed_at: Mapped[datetime | None]
    lease_until: Mapped[datetime | None]
    lease_id: Mapped[str | None] = mapped_column(String(36))
    attempts: Mapped[int] = mapped_column(default=0)
    error: Mapped[str | None] = mapped_column(Text)
    warnings: Mapped[list] = mapped_column(JSON, default=list)
    page_limit: Mapped[int] = mapped_column(default=6)
    refresh_pages: Mapped[bool] = mapped_column(Boolean, default=False)
    page_counts: Mapped[dict] = mapped_column(JSON, default=dict)
    priority: Mapped[int] = mapped_column(default=0, server_default='0')


class RecipientQueueControl(Base):
    __tablename__ = 'recipient_queue_control'
    id: Mapped[int] = mapped_column(primary_key=True)
    paused: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[datetime] = mapped_column(default=utc_now)


class RecipientInvestigation(Base):
    __tablename__ = 'recipient_investigations'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    application_id: Mapped[str] = mapped_column(ForeignKey('applications.id'), unique=True)
    context: Mapped[dict] = mapped_column(JSON)
    state: Mapped[str] = mapped_column(String(32), default='WAITING_AGENT', index=True)
    evidence: Mapped[dict] = mapped_column(JSON, default=dict)
    observations: Mapped[list] = mapped_column(JSON, default=list)
    history: Mapped[list] = mapped_column(JSON, default=list)
    attempts: Mapped[int] = mapped_column(default=0)
    available_at: Mapped[datetime] = mapped_column(default=utc_now, index=True)
    lease_id: Mapped[str | None] = mapped_column(String(36))
    lease_owner: Mapped[str | None] = mapped_column(String(80))
    lease_until: Mapped[datetime | None]
    claimed_at: Mapped[datetime | None]
    result: Mapped[dict | None] = mapped_column(JSON)
    error: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(default=utc_now)
    completed_at: Mapped[datetime | None]


class RecipientPageReport(Base):
    __tablename__ = "recipient_page_reports"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    url: Mapped[str] = mapped_column(String(2048), unique=True)
    resolved_url: Mapped[str | None] = mapped_column(String(2048), index=True)
    report: Mapped[dict | None] = mapped_column(JSON)
    fetched_at: Mapped[datetime | None]
    lease_id: Mapped[str | None] = mapped_column(String(36))
    lease_until: Mapped[datetime | None]


class RecipientPageUse(Base):
    __tablename__ = "recipient_page_uses"
    application_id: Mapped[str] = mapped_column(ForeignKey("applications.id"), primary_key=True)
    report_id: Mapped[str] = mapped_column(ForeignKey("recipient_page_reports.id"), primary_key=True)
    context: Mapped[dict] = mapped_column(JSON)
    used_at: Mapped[datetime] = mapped_column(default=utc_now)


class RecipientCandidate(Base):
    __tablename__ = "recipient_candidates"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    application_id: Mapped[str] = mapped_column(ForeignKey("applications.id"), index=True)
    context: Mapped[dict] = mapped_column(JSON)
    value: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(default=utc_now)


# Computed with each application query; no extra request/query per table row.
Application.completed_followup_count = column_property(
    select(func.count(FollowUp.id))
    .where(FollowUp.application_id == Application.id, FollowUp.status == FollowUpStatus.SENT)
    .correlate_except(FollowUp)
    .scalar_subquery()
)

# Only leads for the current employer, role, posting and location count as potential targets.
_potential_recipient = select(RecipientCandidate.id).where(
    RecipientCandidate.application_id == Application.id,
    *(RecipientCandidate.context[key].as_string().is_not_distinct_from(getattr(Application, key))
      for key in ('company', 'job_title', 'job_url', 'location')),
    func.coalesce(RecipientCandidate.value['excluded'].as_boolean(), False).is_(False),
    (func.length(func.trim(func.coalesce(RecipientCandidate.value['email'].as_string(), ''))) > 0)
    | (func.length(func.trim(func.coalesce(RecipientCandidate.value['name'].as_string(), ''))) > 0),
).correlate_except(RecipientCandidate).exists()
Application.has_potential_recipients = column_property(_potential_recipient)
Application.followup_target_status = column_property(case(
    (select(FollowUp.id).where(FollowUp.application_id == Application.id,
        FollowUp.channel != FollowUpChannel.PHONE, FollowUp.status == FollowUpStatus.SENT
    ).correlate_except(FollowUp).exists(), 'SENT'),
    ((func.length(func.trim(func.coalesce(Application.contact_email, ''))) > 0)
     | select(FollowUp.id).where(FollowUp.application_id == Application.id,
        FollowUp.channel != FollowUpChannel.PHONE, FollowUp.status != FollowUpStatus.SENT,
        FollowUp.archived_at.is_(None), func.length(func.trim(func.coalesce(FollowUp.recipient_email, ''))) > 0
     ).correlate_except(FollowUp).exists(), 'CONFIRMED'),
    (_potential_recipient, 'POTENTIAL'),
    else_='UNKNOWN',
))


class GeneralSettings(Base):
    __tablename__ = "general_settings"
    id: Mapped[int] = mapped_column(primary_key=True)
    values: Mapped[dict] = mapped_column(JSON, default=dict)
    revision: Mapped[int] = mapped_column(default=1)
    updated_at: Mapped[datetime] = mapped_column(default=utc_now, onupdate=utc_now)


class FollowUpNotice(Base):
    __tablename__ = "followup_notices"
    __table_args__ = (UniqueConstraint("followup_id", "schedule_key", name="followup_notice_unique"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    followup_id: Mapped[str] = mapped_column(ForeignKey("followups.id"), index=True)
    schedule_key: Mapped[str] = mapped_column(String(160))
    due_at: Mapped[datetime]
    state: Mapped[str] = mapped_column(String(30), default="PENDING")
    created_at: Mapped[datetime] = mapped_column(default=utc_now)
    read_at: Mapped[datetime | None]


class Interview(Base):
    __tablename__ = "interviews"
    __table_args__ = (
        CheckConstraint("duration IS NULL OR duration > 0", name="interview_duration_positive"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    application_id: Mapped[str] = mapped_column(ForeignKey("applications.id"), index=True)
    type: Mapped[InterviewType] = mapped_column(SqlEnum(InterviewType, native_enum=False, create_constraint=True, name="interview_type"))
    scheduled_at: Mapped[datetime] = mapped_column(index=True)
    duration: Mapped[int | None]
    location: Mapped[str | None] = mapped_column(String(300))
    meeting_url: Mapped[str | None] = mapped_column(String(2048))
    interviewer: Mapped[str | None] = mapped_column(String(300))
    email_reference: Mapped[str | None] = mapped_column(String(2048))
    notes: Mapped[str | None] = mapped_column(Text)
    result: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(default=utc_now, onupdate=utc_now)


class ApplicationDocument(Base):
    __tablename__ = "application_documents"
    __table_args__ = (
        CheckConstraint(
            "(storage_path IS NOT NULL AND external_reference IS NULL) OR "
            "(storage_path IS NULL AND external_reference IS NOT NULL)",
            name="document_upload_or_reference",
        ),
        CheckConstraint("length(trim(filename)) > 0", name="document_filename_required"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    application_id: Mapped[str] = mapped_column(ForeignKey("applications.id"), index=True)
    type: Mapped[DocumentType] = mapped_column(
        SqlEnum(DocumentType, native_enum=False, create_constraint=True, name="document_type")
    )
    filename: Mapped[str] = mapped_column(String(500))
    storage_path: Mapped[str | None] = mapped_column(String(2048))
    external_reference: Mapped[str | None] = mapped_column(String(2048))
    created_at: Mapped[datetime] = mapped_column(default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(default=utc_now, onupdate=utc_now)


class LibraryDocument(Base):
    __tablename__ = "library_documents"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    type: Mapped[DocumentType] = mapped_column(
        SqlEnum(DocumentType, native_enum=False, create_constraint=True, name="library_document_type")
    )
    filename: Mapped[str] = mapped_column(String(500))
    size_bytes: Mapped[int]
    status: Mapped[str] = mapped_column(String(20))
    truncated: Mapped[bool]
    sha256: Mapped[str] = mapped_column(String(64))
    content: Mapped[bytes] = mapped_column(LargeBinary, deferred=True)
    extracted_text: Mapped[str] = mapped_column(Text, deferred=True)
    created_at: Mapped[datetime] = mapped_column(default=utc_now)


class TimelineEvent(Base):
    __tablename__ = "timeline_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    application_id: Mapped[str] = mapped_column(ForeignKey("applications.id"), index=True)
    event_type: Mapped[str] = mapped_column(String(80), index=True)
    actor_type: Mapped[ActorType] = mapped_column(SqlEnum(ActorType, native_enum=False, create_constraint=True, name="actor_type"))
    actor_reference: Mapped[str | None] = mapped_column(String(300))
    summary: Mapped[str] = mapped_column(String(500))
    event_metadata: Mapped[dict] = mapped_column("metadata", JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(default=utc_now, index=True)


class AuditEntry(Base):
    __tablename__ = "audit_entries"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    application_id: Mapped[str] = mapped_column(ForeignKey("applications.id"), index=True)
    entity_type: Mapped[str] = mapped_column(String(50))
    entity_id: Mapped[str] = mapped_column(String(36))
    action: Mapped[str] = mapped_column(String(50))
    field: Mapped[str | None] = mapped_column(String(100))
    previous_value: Mapped[dict | None] = mapped_column(JSON)
    new_value: Mapped[dict | None] = mapped_column(JSON)
    actor_type: Mapped[ActorType] = mapped_column(SqlEnum(ActorType, native_enum=False, create_constraint=True, name="audit_actor_type"))
    actor_reference: Mapped[str | None] = mapped_column(String(300))
    request_id: Mapped[str | None] = mapped_column(String(36))
    client_label: Mapped[str | None] = mapped_column(String(20))
    created_at: Mapped[datetime] = mapped_column(default=utc_now, index=True)
    reversible: Mapped[bool] = mapped_column(Boolean, default=False)
    undone_at: Mapped[datetime | None]


class AgentCredential(Base):
    __tablename__ = "agent_credentials"

    id: Mapped[int] = mapped_column(primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64))
    permissions: Mapped[dict] = mapped_column(JSON)
    last_used_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(default=utc_now, onupdate=utc_now)


class ExternalConnection(Base):
    """One Google identity; credentials live exclusively in the OS secret store."""
    __tablename__ = "external_connections"
    __table_args__ = (CheckConstraint("id = 1", name="single_google_connection"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    issuer: Mapped[str | None] = mapped_column(String(255))
    subject: Mapped[str | None] = mapped_column(String(255))
    email: Mapped[str | None] = mapped_column(String(320))
    scopes: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(40), default="DISCONNECTED")
    secret_reference: Mapped[str | None] = mapped_column(String(100))
    generation: Mapped[int] = mapped_column(default=0)
    updated_at: Mapped[datetime] = mapped_column(default=utc_now)
    verified_at: Mapped[datetime | None]
    last_used_at: Mapped[datetime | None]
    requested_capabilities: Mapped[list] = mapped_column(JSON, default=list)


class MailDraftOperation(Base):
    """Durable receipt/uncertainty marker written before touching Gmail."""
    __tablename__ = "mail_draft_operations"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    application_id: Mapped[str] = mapped_column(ForeignKey("applications.id"))
    followup_id: Mapped[str] = mapped_column(ForeignKey("followups.id"))
    request_hash: Mapped[str] = mapped_column(String(64))
    result: Mapped[dict | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(default=utc_now)


class AgentIdempotencyRecord(Base):
    """A bounded replay cache for successful agent create requests."""
    __tablename__ = "agent_idempotency_records"
    __table_args__ = (UniqueConstraint("token_hash", "operation", "idempotency_key", name="agent_idempotency_key_unique"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    token_hash: Mapped[str] = mapped_column(String(64), index=True)
    operation: Mapped[str] = mapped_column(String(80))
    idempotency_key: Mapped[str] = mapped_column(String(200))
    result: Mapped[dict | None] = mapped_column(JSON)
    request_hash: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(default=utc_now)
    expires_at: Mapped[datetime] = mapped_column(index=True)


class InvalidationEvent(Base):
    __tablename__ = "invalidation_events"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    topic: Mapped[str] = mapped_column(String(80))
    application_id: Mapped[str | None] = mapped_column(String(36))
    created_at: Mapped[datetime] = mapped_column(default=utc_now)


class MailImportReceipt(Base):
    __tablename__ = 'mail_import_receipts'
    account: Mapped[str] = mapped_column(String(64), primary_key=True)
    message_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    thread_id: Mapped[str] = mapped_column(String(64), index=True)
    sender: Mapped[str | None] = mapped_column(String(254))
    application_id: Mapped[str | None] = mapped_column(ForeignKey('applications.id'), index=True)
    state: Mapped[str] = mapped_column(String(20))
    subject: Mapped[str] = mapped_column(String(500))
    reason: Mapped[str] = mapped_column(String(500))
    message_at: Mapped[datetime | None]
    lifecycle_applied: Mapped[bool] = mapped_column(Boolean, default=False)
    scanner_version: Mapped[int] = mapped_column(default=0, server_default='0')


class MailSenderFilter(Base):
    __tablename__ = 'mail_sender_filters'
    account: Mapped[str] = mapped_column(String(64), primary_key=True)
    sender: Mapped[str] = mapped_column(String(254), primary_key=True)
    kind: Mapped[str] = mapped_column(String(12))
    backfill_done: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[datetime] = mapped_column(default=utc_now)


class MailSyncBoundary(Base):
    __tablename__ = 'mail_sync_boundaries'
    account: Mapped[str] = mapped_column(String(64), primary_key=True)
    checked_through: Mapped[int]
    query_version: Mapped[int] = mapped_column(default=0, server_default='0')
    updated_at: Mapped[datetime] = mapped_column(default=utc_now)


class MailSyncScope(Base):
    __tablename__ = 'mail_sync_scopes'
    account: Mapped[str] = mapped_column(String(64), primary_key=True)
    scan_after: Mapped[int]
    lookback_months: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(default=utc_now)


class ImportBatch(Base):
    __tablename__ = 'import_batches'
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    result: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(default=utc_now)


class HumanSession(Base):
    __tablename__ = "human_sessions"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    credential_fingerprint: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(default=utc_now)
    expires_at: Mapped[datetime] = mapped_column(index=True)


class LoginAttempt(Base):
    __tablename__ = "login_attempts"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    window_started_at: Mapped[datetime]
    attempts: Mapped[int] = mapped_column(default=0)


class PushDevice(Base):
    __tablename__ = "push_devices"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    endpoint_hash: Mapped[str] = mapped_column(String(64), unique=True)
    endpoint: Mapped[str] = mapped_column(Text)
    keys: Mapped[dict] = mapped_column(JSON)
    label: Mapped[str] = mapped_column(String(80))
    key_fingerprint: Mapped[str] = mapped_column(String(64))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    reason: Mapped[str | None] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(default=utc_now, onupdate=utc_now)


class PushDelivery(Base):
    __tablename__ = "push_deliveries"
    __table_args__ = (UniqueConstraint("device_id", "batch_key", name="push_batch_unique"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    device_id: Mapped[str] = mapped_column(ForeignKey("push_devices.id"), index=True)
    batch_key: Mapped[str] = mapped_column(String(100))
    kind: Mapped[str] = mapped_column(String(20), default="REMINDER")
    notice_ids: Mapped[list] = mapped_column(JSON, default=list)
    state: Mapped[str] = mapped_column(String(20), default="PENDING", index=True)
    attempts: Mapped[int] = mapped_column(default=0)
    next_attempt_at: Mapped[datetime] = mapped_column(default=utc_now, index=True)
    lease_until: Mapped[datetime | None]
    lease_token: Mapped[str | None] = mapped_column(String(36))
    last_status: Mapped[int | None]
    last_error: Mapped[str | None] = mapped_column(String(120))
    accepted_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(default=utc_now)
