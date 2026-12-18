"""One deterministic template and instruction contract for humans and agents."""
from datetime import date, datetime, time, timedelta, timezone
from enum import Enum
import hashlib
import json
import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.config import Settings
from app.models import Application, ApplicationDocument, FollowUp, FollowUpMessageVersion, GeneralSettings, Interview, Note, Task, utc_now

TAG = re.compile(r"\{([^{}\n]+)\}")
ALIASES = {"company": "company_name", "company name": "company_name", "job_title": "position_name", "position name": "position_name"}
FIELD_NAMES = {"company": "company_name", "job_title": "position_name"}
DEFAULT_SUBJECT = "Following up on my application — {position_name}"
DEFAULT_BODY = "Hello,\n\nI'm following up on my application for {position_name} at {company_name}, submitted on {date_applied}. I'm still interested in the opportunity and would appreciate any update on the next steps.\n\nBest regards,\n{signature}"
LOCALIZED_TEMPLATES = {
    "en": (DEFAULT_SUBJECT, DEFAULT_BODY),
    "fr": ("Suivi de ma candidature — {position_name}",
           "Bonjour,\n\nJe me permets de revenir vers vous concernant ma candidature au poste de {position_name} chez {company_name}, envoyée le {date_applied}. Ce poste m'intéresse toujours et je vous serais reconnaissant de bien vouloir m'informer des prochaines étapes du recrutement.\n\nCordialement,\n{signature}"),
}


class FollowUpLanguageInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    language: str = Field(pattern="^(en|fr)$")
    rewrite_existing: bool = False
    expected_revision: int = Field(ge=1)


class MessageLanguageInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    language: str = Field(pattern="^(en|fr)$")
    expected_revision: int = Field(ge=1)


class RestoreMessageInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_revision: int = Field(ge=1)


def language_code(value: str) -> str:
    value = value.strip().lower()
    return {"english": "en", "anglais": "en", "french": "fr", "français": "fr"}.get(value, value) or "en"


def message_payload(item: FollowUp) -> dict:
    return {"language": item.message_language, **{field: getattr(item, field) for field in (
        "subject", "body", "instructions", "customization", "template_snapshot", "variable_snapshot")}}


def message_fingerprint(item: FollowUp) -> str:
    return hashlib.sha256(json.dumps(message_payload(item), sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def remember_message(session: Session, item: FollowUp, *, activated=False):
    """Preserve exact local content, including manual/agent edits, without pruning languages."""
    from app.sync.domain import imported_record
    if item.channel.value == "PHONE" or not (item.subject or item.body) or imported_record(session, "followup", item.id):
        return None
    fingerprint = message_fingerprint(item)
    version = session.scalar(select(FollowUpMessageVersion).where(
        FollowUpMessageVersion.followup_id == item.id, FollowUpMessageVersion.fingerprint == fingerprint))
    if version is None:
        version = FollowUpMessageVersion(followup_id=item.id, fingerprint=fingerprint,
            source_revision=item.revision, **message_payload(item))
        session.add(version)
        session.flush()
    if activated:
        latest = session.scalar(select(func.max(FollowUpMessageVersion.last_used_at)).where(
            FollowUpMessageVersion.followup_id == item.id))
        # Windows clock ticks can tie across edits. Keep activation order
        # strict so a language lookup cannot choose an older saved message.
        now = utc_now()
        version.last_used_at = max(now, latest + timedelta(microseconds=1)) if latest else now
    return version


def localized_defaults(general: dict, language: str) -> dict:
    """Localize built-in templates; custom templates remain explicitly authored text."""
    code = language_code(language)
    if code not in LOCALIZED_TEMPLATES:
        return general
    result = dict(general)
    for index, field in enumerate(("subject_template", "body_template")):
        if general[field] in {pair[index] for pair in LOCALIZED_TEMPLATES.values()}:
            result[field] = LOCALIZED_TEMPLATES[code][index]
    return result


class Customization(BaseModel):
    model_config = ConfigDict(extra="forbid")
    language: str | None = Field(default=None, max_length=80)
    tone: str | None = Field(default=None, max_length=120)
    signature: str | None = Field(default=None, max_length=3000)


class GeneralSettingsInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    motivation_letter_template: str = Field(default='', max_length=30000)
    subject_template: str = Field(default=DEFAULT_SUBJECT, min_length=1, max_length=3000)
    body_template: str = Field(default=DEFAULT_BODY, min_length=1, max_length=50000)
    signature: str = Field(default="", max_length=3000)
    language: str = Field(default="English", max_length=80)
    tone: str = Field(default="Professional and concise", max_length=120)
    instructions: str = Field(default="", max_length=12000)
    followup_delay_days: int = Field(default=7, ge=0, le=3650)
    max_followup_suggestions: int = Field(default=2, ge=0, le=100)
    unsuccessful_review_after: int = Field(default=3, ge=0, le=100)
    recipient_page_limit: int = Field(default=6, ge=1, le=100)
    mail_sync_max_messages: int = Field(default=100, ge=1, le=1000, strict=True)
    mail_sync_not_before: str = '2026-01-01'
    timezone: str = "Europe/Paris"
    reminder_time: str = "09:00"
    notifications_enabled: bool = True
    quiet_start: str = "20:00"
    quiet_end: str = "08:00"
    daily_digest: bool = True
    expected_revision: int | None = Field(default=None, ge=1)

    @field_validator('mail_sync_not_before')
    @classmethod
    def valid_mail_boundary(cls, value):
        if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', value) or date.fromisoformat(value) < date(2026, 1, 1):
            raise ValueError('Choose an application date on or after 2026-01-01')
        return value

    @field_validator("timezone")
    @classmethod
    def valid_timezone(cls, value):
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError("Choose a valid IANA timezone, for example Europe/Paris") from exc
        return value

    @field_validator("reminder_time", "quiet_start", "quiet_end")
    @classmethod
    def valid_time(cls, value):
        if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", value):
            raise ValueError("Use HH:MM in 24-hour time")
        return value


class RevisionConflict(ValueError):
    pass


class PreviewInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    subject: str = Field(max_length=3000)
    body: str = Field(max_length=50000)
    application_id: str | None = None
    customization: Customization = Field(default_factory=Customization)


def current_settings(session: Session, settings: Settings | None = None) -> dict:
    record = session.get(GeneralSettings, 1)
    if record is None:
        runtime = settings or Settings()
        values = GeneralSettingsInput(followup_delay_days=runtime.followup_delay_days,
                                     max_followup_suggestions=runtime.max_followup_suggestions).model_dump(exclude={"expected_revision"})
        record = GeneralSettings(id=1, values=values, revision=1)
        session.add(record)
        session.flush()
    defaults = GeneralSettingsInput().model_dump(exclude={"expected_revision"})
    return {**defaults, **record.values, "revision": record.revision}


def normalize(template: str) -> str:
    return TAG.sub(lambda m: "{" + ALIASES.get(m[1].strip(), m[1].strip()) + "}", template)


def save_settings(session: Session, data: GeneralSettingsInput, settings: Settings) -> dict:
    session.execute(text("BEGIN IMMEDIATE"))
    current_settings(session, settings)
    record = session.get(GeneralSettings, 1)
    if data.expected_revision is not None and data.expected_revision != record.revision:
        raise RevisionConflict("Settings changed in another session. Reload before saving.")
    values = data.model_dump(exclude={"expected_revision"})
    if 'motivation_letter_template' not in data.model_fields_set:
        values['motivation_letter_template'] = record.values.get('motivation_letter_template', '')
    for name in ("subject_template", "body_template", "motivation_letter_template"):
        values[name] = normalize(values[name])
        unknown = [m[1] for m in TAG.finditer(values[name]) if m[1] not in {v["key"] for v in variables()}]
        if unknown:
            raise ValueError("Unknown template variables: " + ", ".join(sorted(set(unknown))))
    if record.values != values:
        record.values = values
        record.revision += 1
    session.commit()
    return current_settings(session, settings)


def variables() -> list[dict]:
    result = []
    advanced = {"id", "deleted_at", "posting_http_status", "posting_final_url", "posting_check_method", "posting_check_reason", "posting_check_failures", "posting_last_checked_at", "followup_customization"}
    for column in Application.__table__.columns:
        key = FIELD_NAMES.get(column.name, column.name)
        result.append({"key": key, "label": column.name.replace("_", " ").capitalize(),
                       "group": "Advanced" if column.name in advanced else "Application",
                       "aliases": [a for a, canonical in ALIASES.items() if canonical == key]})
    for key, label, group in (("signature", "Signature", "Preferences"), ("language", "Language", "Preferences"),
                              ("tone", "Tone", "Preferences"), ("notes", "Application notes", "Related work"),
                              ("documents", "Document filenames and references", "Related work"),
                              ("tasks", "Tasks", "Related work"), ("interviews", "Interviews", "Related work"),
                              ("followup_number", "Follow-up number", "Follow-up"), ("followup_due_at", "Due date", "Follow-up"),
                              ("previous_sent_at", "Previous sent date", "Follow-up")):
        result.append({"key": key, "label": label, "group": group, "aliases": []})
    return result


def text_value(value) -> str:
    if value is None:
        return ""
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, (dict, list)):
        return json.dumps(jsonable_encoder(value), ensure_ascii=False, sort_keys=True)
    if isinstance(value, bool):
        return "Yes" if value else "No"
    return str(value)


def effective_preferences(application: Application, item: FollowUp | None, general: dict) -> dict:
    result = {name: general[name] for name in ("language", "tone", "signature")}
    for overrides in (application.followup_customization or {}, item.customization if item else {}):
        result.update({k: v for k, v in (overrides or {}).items() if v is not None})
    result["instructions"] = [v for v in (general["instructions"], application.followup_instructions, item.instructions if item else "") if v]
    return result


def context_values(session: Session, application: Application, item: FollowUp | None, general: dict) -> dict:
    values = {FIELD_NAMES.get(c.name, c.name): text_value(getattr(application, c.name)) for c in Application.__table__.columns}
    prefs = effective_preferences(application, item, general)
    values.update({name: text_value(prefs[name]) for name in ("signature", "language", "tone")})
    related = (("notes", Note, "created_at"), ("documents", ApplicationDocument, "created_at"),
               ("tasks", Task, "id"), ("interviews", Interview, "scheduled_at"))
    for key, model, order in related:
        rows = session.scalars(select(model).where(model.application_id == application.id).order_by(getattr(model, order), model.id)).all()
        if key == "notes":
            lines = [r.content for r in rows]
        elif key == "documents":
            lines = [f"{r.filename}: {r.external_reference or r.storage_path or ''}".rstrip(": ") for r in rows]
        elif key == "tasks":
            lines = [f"{r.title} ({r.status.value})" for r in rows]
        else:
            lines = [f"{r.type.value}: {r.scheduled_at.isoformat()} — {r.notes or ''}".rstrip(" —") for r in rows]
        values[key] = "\n".join(lines)
    previous = session.scalar(select(FollowUp).where(FollowUp.application_id == application.id, FollowUp.sent_at.is_not(None),
                                                    FollowUp.id != (item.id if item else "")).order_by(FollowUp.sent_at.desc()).limit(1))
    values.update(followup_number=str(item.sequence_number if item else 1),
                  followup_due_at=text_value(item.due_at if item else None), previous_sent_at=text_value(previous.sent_at if previous else None))
    return values


def render(template: str, values: dict) -> dict:
    missing, unknown = set(), set()

    def replace(match):
        key = ALIASES.get(match[1].strip(), match[1].strip())
        if key not in values:
            unknown.add(key)
        elif values[key] == "":
            missing.add(key)
        else:
            return str(values[key])
        return "{" + key + "}"

    return {"text": TAG.sub(replace, template), "missing": sorted(missing), "unknown": sorted(unknown)}


def prepare(session: Session, application: Application, item: FollowUp, settings: Settings, *, refresh=False):
    if item.prepared_at is None and not item.recipient_email and item.channel.value != 'PHONE':
        previous = session.scalar(select(FollowUp).where(FollowUp.application_id == application.id,
            FollowUp.id != item.id,FollowUp.recipient_email.is_not(None)).order_by(FollowUp.sequence_number.desc()).limit(1))
        item.recipient_email = application.contact_email or (previous.recipient_email if previous else None)
        item.recipient_name = application.contact_name if application.contact_email else previous.recipient_name if previous else None
        item.recipient_source_url = previous.recipient_source_url if previous and not application.contact_email else None
    general = current_settings(session, settings)
    values = context_values(session, application, item, general)
    snapshot = item.template_snapshot if refresh and item.template_snapshot else localized_defaults(general, effective_preferences(application, item, general)["language"])
    item.template_snapshot = {name: snapshot[name] for name in ("subject_template", "body_template", "revision", "language", "tone", "signature", "instructions")}
    item.variable_snapshot = values
    item.subject = render(snapshot["subject_template"], values)["text"]
    item.body = render(snapshot["body_template"], values)["text"]
    item.message_language = language_code(values["language"])
    item.template_snapshot = {**item.template_snapshot, "language": values["language"]}
    from app.models import FollowUpStatus, utc_now
    item.prepared_at = utc_now()
    item.status = FollowUpStatus.PREPARED
    item.approved_revision = None


def calendar_due(application: Application, general: dict, delay: int, after: datetime | None = None) -> datetime:
    zone = ZoneInfo(general["timezone"])
    start_date = after.replace(tzinfo=timezone.utc).astimezone(zone).date() if after else application.date_applied
    local = datetime.combine(start_date + timedelta(days=delay), time.fromisoformat(general["reminder_time"]), tzinfo=zone)
    return local.astimezone(timezone.utc).replace(tzinfo=None)
