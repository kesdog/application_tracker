"""Immutable letter versions and durable encrypted upload intents."""
from sqlalchemy import JSON, LargeBinary, String
from sqlalchemy.orm import Mapped, mapped_column
from app.models import Base


class LetterSyncObject(Base):
    __tablename__ = 'letter_sync_objects'
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    kind: Mapped[str] = mapped_column(String(30))
    payload: Mapped[dict] = mapped_column(JSON)
    digest: Mapped[str] = mapped_column(String(64))
    ciphertext: Mapped[bytes] = mapped_column(LargeBinary)
    uploaded: Mapped[bool] = mapped_column(default=False, index=True)
    applied: Mapped[bool] = mapped_column(default=False)
    local_digest: Mapped[str | None] = mapped_column(String(64))
    source: Mapped[str | None] = mapped_column(String(80))


class LetterSyncInbox(Base):
    __tablename__ = 'letter_sync_inbox'
    file_id: Mapped[str] = mapped_column(String(255), primary_key=True)
    object_id: Mapped[str] = mapped_column(String(36))
    digest: Mapped[str] = mapped_column(String(64))


class LetterSyncSource(Base):
    __tablename__ = 'letter_sync_sources'
    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    digest: Mapped[str] = mapped_column(String(64))
