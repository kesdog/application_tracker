"""Shared, unrendered templates; application variables resolve on each device."""
from uuid import UUID, uuid5

from pydantic import Field, field_validator
from sqlalchemy.orm import Session

from app import followup_templates
from app.models import GeneralSettings, InvalidationEvent
from app.sync.schemas import WireModel

TEMPLATE_FIELDS = ('subject_template', 'body_template', 'motivation_letter_template',
                   'signature', 'language', 'tone', 'instructions')


class TemplateState(WireModel):
    deleted: bool = False
    subject_template: str = Field(min_length=1, max_length=3000)
    body_template: str = Field(min_length=1, max_length=50000)
    motivation_letter_template: str = Field(max_length=30000)
    signature: str = Field(max_length=3000)
    language: str = Field(max_length=80)
    tone: str = Field(max_length=120)
    instructions: str = Field(max_length=12000)

    @field_validator('subject_template', 'body_template', 'motivation_letter_template')
    @classmethod
    def valid_variables(cls, value):
        value = followup_templates.normalize(value)
        known = {item['key'] for item in followup_templates.variables()}
        if any(match[1] not in known for match in followup_templates.TAG.finditer(value)):
            raise ValueError('Unknown synchronized template variable')
        return value

    @field_validator('deleted')
    @classmethod
    def not_deleted(cls, value):
        if value:
            raise ValueError('Reset templates by saving their default values')
        return value


def template_id(workspace_id):
    return str(uuid5(UUID(workspace_id), 'shared-templates'))


def capture_templates(session: Session, workspace_id):
    from app.sync.personal_models import PersonalSyncRecord
    record_key = 'templates:' + template_id(workspace_id)
    current = followup_templates.current_settings(session)
    defaults = followup_templates.GeneralSettingsInput().model_dump()
    values = {name: current[name] for name in TEMPLATE_FIELDS}
    # A new phone's built-in defaults must not compete with authored templates.
    if not session.get(PersonalSyncRecord, record_key) and all(values[name] == defaults[name] for name in TEMPLATE_FIELDS):
        return {}
    return {record_key: TemplateState(deleted=False, **values).model_dump(mode='json')}


def apply_templates(session: Session, state):
    state = TemplateState.model_validate(state).model_dump(mode='json')
    followup_templates.current_settings(session)
    record = session.get(GeneralSettings, 1)
    # Preserve device preferences and the revision guard used by open editors.
    values = {**record.values, **{name: state[name] for name in TEMPLATE_FIELDS}}
    if values != record.values:
        record.values = values
        record.revision += 1
        session.add(InvalidationEvent(topic='settings.updated', application_id=None))
    return True
