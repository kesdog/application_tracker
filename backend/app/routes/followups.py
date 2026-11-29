"""Followups HTTP routes; domain behavior is delegated to app services."""
from datetime import datetime
from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response, APIRouter
from pydantic import BaseModel
from sqlalchemy.orm import Session
from app.config import Settings
from app import applications, work, agent_auth, integrations, invalidation, followup_templates, followup_reminders, followup_ai
from app.work_schemas import FollowUpCreate, FollowUpRead, FollowUpUpdate, TaskRead
from app.schemas import ApplicationRead
from sqlalchemy import select, func, or_
from app.routes.dependencies import get_session, human_document_access


def create_router(application: FastAPI, settings: Settings) -> APIRouter:
    routes = APIRouter()
    hosted = settings.app_mode == "hosted"

    @routes.get("/api/settings/general")
    def general_settings(session: Session = Depends(get_session)):
        result = followup_templates.current_settings(session, settings)
        session.commit()
        return result

    @routes.put("/api/settings/general")
    def save_general_settings(data: followup_templates.GeneralSettingsInput, session: Session = Depends(get_session)):
        try:
            return followup_templates.save_settings(session, data, settings)
        except followup_templates.RevisionConflict:
            raise
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @routes.get("/api/followups/variables")
    def template_variables():
        return followup_templates.variables()

    @routes.post("/api/settings/general/language")
    def change_followup_language(data: followup_templates.FollowUpLanguageInput, session: Session = Depends(get_session)):
        return work.change_followup_language(session, data, settings)

    @routes.get("/api/followups/agent-status")
    def followup_agent_status(session: Session = Depends(get_session)):
        return agent_auth.draft_availability(session)

    @routes.post("/api/followups/preview")
    def preview_template(data: followup_templates.PreviewInput, session: Session = Depends(get_session)):
        general = followup_templates.current_settings(session, settings)
        general.update(data.customization.model_dump(exclude_none=True))
        if data.application_id:
            app = applications.get_application(session, data.application_id)
            values = followup_templates.context_values(session, app, None, general)
        else:
            values = {v["key"]: "" for v in followup_templates.variables()}
            values.update(company_name="Example Company", position_name="Software Engineer", date_applied=datetime.now().date().isoformat(),
                          signature=general["signature"], language=general["language"], tone=general["tone"], followup_number="1")
        return {"subject": followup_templates.render(data.subject, values), "body": followup_templates.render(data.body, values), "variables": values}

    @routes.get("/api/followups")
    def followup_queue(page: int = 1, page_size: int = 20, status: str = "", q: str = "", archived: bool = False,
                       paused: bool | None = None, due: str = "", recipient: str = "", session: Session = Depends(get_session)):
        from app.models import FollowUp, Application, FollowUpStatus, utc_now
        if page < 1 or not 1 <= page_size <= 100 or status not in ("", "NOT_READY", "PREPARED", "READY", "SENT") or due not in ("", "overdue", "upcoming") or recipient not in ('','missing','assigned'):
            raise HTTPException(422, "Invalid follow-up filter or pagination")
        query = select(FollowUp, Application).join(Application).where(Application.deleted_at.is_(None))
        query = query.where(FollowUp.archived_at.is_not(None) if archived else FollowUp.archived_at.is_(None))
        present = func.length(func.trim(func.coalesce(FollowUp.recipient_email, ''))) > 0
        if status == "NOT_READY":
            query = query.where(FollowUp.status != FollowUpStatus.SENT, FollowUp.channel != 'PHONE', ~present)
        elif status:
            query = query.where(FollowUp.status == FollowUpStatus(status))
        else:
            query = query.where(FollowUp.status != FollowUpStatus.SENT)
        # State filters narrow the same active queue. Sent history
        # remains available after an application closes; archives are separate.
        if not archived and status != "SENT":
            query = query.where(Application.status != "CLOSED")
        if paused is not None:
            query = query.where(Application.followup_paused == paused)
        if due:
            query = query.where(FollowUp.due_at < utc_now() if due == "overdue" else FollowUp.due_at >= utc_now())
        if q:
            term = q.casefold()
            query = query.where(or_(func.casefold(Application.company).contains(term, autoescape=True),
                                    func.casefold(Application.job_title).contains(term, autoescape=True)))
        if recipient:
            query=query.where(FollowUp.channel != 'PHONE',present if recipient == 'assigned' else ~present)
        total = session.scalar(select(func.count()).select_from(query.subquery()))
        rows = session.execute(query.order_by(Application.date_applied.desc(), FollowUp.prepared_at.desc(),
                                             FollowUp.id.desc())
                               .offset((page - 1) * page_size).limit(page_size)).all()
        return {"total": total, "page": page, "page_size": page_size, "items": [
            {**FollowUpRead.model_validate(item).model_dump(mode="json"), "application": ApplicationRead.model_validate(app).model_dump(mode="json")}
            for item, app in rows]}

    @routes.get("/api/followups/notices")
    def reminder_notices(session: Session = Depends(get_session)):
        followup_reminders.synchronize(session)
        return followup_reminders.notices(session)

    @routes.get("/api/applications/{application_id}/followups/{followup_id}/calendar.ics")
    def followup_calendar(application_id: str, followup_id: str, session: Session = Depends(get_session)):
        parent = applications.get_application(session, application_id)
        from app.models import FollowUp, FollowUpStatus, ApplicationStatus
        item = work.child(session, FollowUp, application_id, followup_id)
        if item.status == FollowUpStatus.SENT or item.archived_at or parent.status == ApplicationStatus.CLOSED or parent.followup_paused:
            raise HTTPException(409, "This follow-up is no longer an active reminder")
        origin = settings.app_public_url if settings.app_mode == "hosted" else f"http://{settings.app_host}:{settings.app_port}"
        return Response(content=integrations.followup_calendar_file(parent, item, origin), media_type="text/calendar; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="followup-{item.id}.ics"'})

    @routes.post("/api/followups/notices/{notice_id}/read")
    def read_notice(notice_id: str, session: Session = Depends(get_session)):
        from app.models import FollowUpNotice, utc_now
        notice = session.get(FollowUpNotice, notice_id)
        if not notice:
            raise HTTPException(404, "Notice not found")
        notice.read_at = utc_now()
        session.commit()
        return {"read": True}

    @routes.post("/api/applications/{application_id}/followups", response_model=FollowUpRead, status_code=201)
    def create_followup(application_id: str, data: FollowUpCreate, session: Session = Depends(get_session)):
        return work.create_followup(session, application_id, data, settings)

    @routes.patch("/api/applications/{application_id}/followups/{item_id}", response_model=FollowUpRead)
    def update_followup(application_id: str, item_id: str, data: FollowUpUpdate, session: Session = Depends(get_session)):
        return work.update_followup(session, application_id, item_id, data, settings=settings)

    @routes.get("/api/applications/{application_id}/followups/{item_id}/proposal")
    def message_proposal(application_id: str, item_id: str, latest: bool = True, session: Session = Depends(get_session)):
        return work.proposed_message(session, application_id, item_id, settings, latest=latest)

    @routes.get("/api/applications/{application_id}/followups/{item_id}/versions")
    def message_versions(application_id: str, item_id: str, session: Session = Depends(get_session)):
        return work.message_versions(session, application_id, item_id)

    @routes.post("/api/applications/{application_id}/followups/{item_id}/language", response_model=FollowUpRead)
    def switch_message_language(application_id: str, item_id: str, data: followup_templates.MessageLanguageInput, session: Session = Depends(get_session)):
        return work.switch_message_language(session, application_id, item_id, data, settings)

    @routes.post("/api/applications/{application_id}/followups/{item_id}/versions/{version_id}/restore", response_model=FollowUpRead)
    def restore_message_version(application_id: str, item_id: str, version_id: str, data: followup_templates.RestoreMessageInput, session: Session = Depends(get_session)):
        return work.restore_message_version(session, application_id, item_id, version_id, data, settings)

    class ApplyTemplate(BaseModel):
        expected_revision: int
        latest: bool = True

    @routes.post("/api/applications/{application_id}/followups/{item_id}/apply-template", response_model=FollowUpRead)
    def apply_template(application_id: str, item_id: str, data: ApplyTemplate, session: Session = Depends(get_session)):
        return work.apply_message(session, application_id, item_id, settings, data.expected_revision, latest=data.latest)

    @routes.get("/api/applications/{application_id}/followups/{item_id}/ai-request")
    def followup_ai_request(application_id: str, item_id: str, session: Session = Depends(get_session)):
        return work.ai_request(session, application_id, item_id, settings)

    @routes.post("/api/applications/{application_id}/followups/{item_id}/ai-request",
                      dependencies=[Depends(human_document_access)])
    def selected_followup_ai_request(application_id: str, item_id: str, data: followup_ai.TailoringSelection,
                                     session: Session = Depends(get_session)):
        return work.ai_request(session, application_id, item_id, settings, library_document_ids=data.document_ids)

    @routes.post('/api/settings/followup-template/generate')
    def generate_followup_template(data: followup_ai.GenerateTemplate, request: Request):
        if request.headers.get('authorization') or request.app.state.human_access.connection_owner(request) is None:
            raise HTTPException(403, 'Use the human workspace session to generate a template')
        return followup_ai.generate_template(data, settings, request.app.state.ai_connections)

    @routes.post("/api/applications/{application_id}/followups/{item_id}/generate")
    def generate_followup(application_id: str, item_id: str, data: followup_ai.GenerateFollowUp,
                          request: Request, session: Session = Depends(get_session)):
        if request.headers.get('authorization') or request.app.state.human_access.connection_owner(request) is None:
            raise HTTPException(403, 'Use the human workspace session to generate a follow-up')
        return followup_ai.generate_preview(session, application_id, item_id, data, settings, request.app.state.ai_connections, request.app.state.mail_provider)

    @routes.get("/api/followups/reviews")
    def followup_outcome_reviews(page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100), session: Session = Depends(get_session)):
        return work.outcome_reviews(session, settings, page, page_size)

    @routes.get("/api/applications/{application_id}/followups/{item_id}/ai-results")
    def followup_ai_results(application_id: str, item_id: str, session: Session = Depends(get_session)):
        return followup_ai.result_history(session, application_id, item_id)

    @routes.post("/api/applications/{application_id}/followups/{item_id}/ai-results")
    def import_followup_ai_result(application_id: str, item_id: str, data: followup_ai.FollowUpResult, session: Session = Depends(get_session)):
        from app.models import ActorType
        result = followup_ai.report(session, application_id, item_id, data, settings, actor_type=ActorType.HUMAN, actor_reference="manual-ai-import")
        invalidation.publish(session, "followup.updated", application_id)
        return result

    @routes.get("/api/applications/{application_id}/followups/{item_id}/rendered-message")
    def rendered_followup(application_id: str, item_id: str, session: Session = Depends(get_session)):
        return work.resolved_message(session, application_id, item_id, settings)

    class DraftTaskRequest(BaseModel):
        expected_revision: int

    @routes.post("/api/applications/{application_id}/followups/{item_id}/draft-task", response_model=TaskRead)
    def queue_followup_draft(application_id: str, item_id: str, data: DraftTaskRequest, session: Session = Depends(get_session)):
        task = work.queue_draft_task(session, application_id, item_id, settings, data.expected_revision)
        invalidation.publish(session, "task.updated", application_id)
        return task

    @routes.post("/api/applications/{application_id}/followups/{item_id}/draft", response_model=integrations.DraftResult)
    def draft_followup(application_id: str, item_id: str, data: integrations.DraftRequest | integrations.SavedDraftRequest, session: Session = Depends(get_session)):
        return integrations.draft_followup(session, application_id, item_id, data, application.state.mail_provider)


    return routes
