"""Durable CV/contact/template journal; compact v1 remains independent."""
from sqlalchemy import JSON, LargeBinary, String, CheckConstraint, Index
from sqlalchemy.orm import Mapped, mapped_column

from app.models import Base


class SyncChannelCursor(Base):
    __tablename__ = 'sync_channel_cursors'
    channel: Mapped[str] = mapped_column(String(40), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(String(36))
    cursor: Mapped[str] = mapped_column(String(2048))


class PersonalSyncSettings(Base):
    __tablename__ = 'personal_sync_settings'
    __table_args__ = (CheckConstraint('id = 1', name='single_personal_sync_settings'),)
    id: Mapped[int] = mapped_column(primary_key=True, default=1)
    enabled: Mapped[bool] = mapped_column(default=True)
    last_success: Mapped[str | None] = mapped_column(String(40))
    error: Mapped[str | None] = mapped_column(String(300))


class PersonalSyncRecord(Base):
    __tablename__ = 'personal_sync_records'
    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    snapshot: Mapped[dict] = mapped_column(JSON, default=dict)
    heads: Mapped[list] = mapped_column(JSON, default=list)
    applied_heads: Mapped[list] = mapped_column(JSON, default=list)
    reason: Mapped[str | None] = mapped_column(String(50))


class PersonalSyncEvent(Base):
    __tablename__ = 'personal_sync_events'
    __table_args__ = (Index('ix_personal_sync_events_record', 'record_key'),
                     Index('ix_personal_sync_events_pending', 'uploaded'),
                     Index('ix_personal_sync_events_batch', 'batch_id'))
    event_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    record_key: Mapped[str] = mapped_column(String(80))
    payload: Mapped[dict] = mapped_column(JSON)
    ciphertext: Mapped[bytes | None] = mapped_column(LargeBinary)
    uploaded: Mapped[bool] = mapped_column(default=False)
    batch_id: Mapped[str | None] = mapped_column(String(36))


class PersonalSyncBatch(Base):
    __tablename__ = 'personal_sync_batches'
    batch_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    ciphertext: Mapped[bytes] = mapped_column(LargeBinary)
    uploaded: Mapped[bool] = mapped_column(default=False, index=True)
    channel: Mapped[str] = mapped_column(String(20), default='personal')


class PersonalSyncInbox(Base):
    __tablename__ = 'personal_sync_inbox'
    file_id: Mapped[str] = mapped_column(String(255), primary_key=True)
    object_id: Mapped[str] = mapped_column(String(36))
    digest: Mapped[str] = mapped_column(String(64))
