"""Recipients HTTP routes; domain behavior is delegated to app services."""
from fastapi import Body, Depends, FastAPI, HTTPException, Query, APIRouter
from pydantic import BaseModel
from app.work_schemas import FollowUpRead
from app import invalidation, recipient_reports, recipient_discovery
from app import recipient_agent, recipient_investigations
from sqlalchemy.orm import Session
from app.config import Settings
from app.routes.dependencies import get_session


def create_router(application: FastAPI, settings: Settings) -> APIRouter:
    routes = APIRouter()
    hosted = settings.app_mode == "hosted"

    def require_recipient_toolbox():
        if not application.state.recipient_jobs.available:
            raise HTTPException(503,'Install the recipient discovery toolbox search extra before fetching recipients. Manual entry remains available.')

    @routes.get('/api/recipients/queue')
    def recipient_queue(session: Session = Depends(get_session)):
        return {**recipient_discovery.queue_state(session),'available':application.state.recipient_jobs.available,
            'investigations': recipient_agent.state(session, application.state.mail_provider,
                application.state.recipient_investigations.executor)}

    @routes.get('/api/recipients/investigations')
    def recipient_investigation_queue(state: str | None = None, session: Session = Depends(get_session)):
        return recipient_investigations.listing(session, state)

    @routes.post('/api/recipients/queue-missing')
    def fetch_missing_recipients(session: Session = Depends(get_session)):
        require_recipient_toolbox()
        return recipient_discovery.enqueue_missing(session)

    @routes.post('/api/recipients/pause')
    def pause_recipient_searches(session: Session = Depends(get_session)):
        return recipient_discovery.set_paused(session, True)

    @routes.post('/api/recipients/resume')
    def resume_recipient_searches(session: Session = Depends(get_session)):
        return recipient_discovery.set_paused(session, False)

    @routes.post('/api/applications/{application_id}/recipients/pause')
    def pause_recipient_search(application_id: str, session: Session = Depends(get_session)):
        return recipient_discovery.pause_application(session, application_id)

    @routes.post('/api/applications/{application_id}/recipients/prioritize')
    def prioritize_recipient_search(application_id: str, session: Session = Depends(get_session)):
        require_recipient_toolbox()
        return recipient_discovery.prioritize(session, application_id)

    @routes.get('/api/applications/{application_id}/recipients')
    def application_recipients(application_id: str,session: Session = Depends(get_session)):
        return recipient_discovery.application_state(session,application_id)

    @routes.post('/api/applications/{application_id}/recipients/fetch')
    def fetch_application_recipients(application_id: str,data: recipient_reports.ResearchRequest = Body(default=recipient_reports.ResearchRequest()),session: Session = Depends(get_session)):
        require_recipient_toolbox()
        return recipient_discovery.enqueue(session,application_id,data.refresh_pages)

    @routes.get('/api/recipients/pages')
    def recipient_page_reports(application_id: str | None = None, page: int = Query(1,ge=1), page_size: int = Query(20,ge=1,le=100), session: Session = Depends(get_session)):
        return recipient_reports.list_reports(session,application_id,page,page_size)

    @routes.get('/api/recipients/pages/{report_id}')
    def recipient_page_report(report_id: str, application_id: str | None = None, session: Session = Depends(get_session)):
        return recipient_reports.get_report(session,report_id,application_id)

    class RecipientChoice(BaseModel):
        candidate_id: str
        expected_revision: int

    @routes.post('/api/applications/{application_id}/followups/{item_id}/recipient',response_model=FollowUpRead)
    def choose_recipient(application_id: str,item_id: str,data: RecipientChoice,session: Session = Depends(get_session)):
        item=recipient_discovery.choose(session,application_id,item_id,data.candidate_id,data.expected_revision,settings)
        invalidation.publish(session,'followup.updated',application_id)
        return item


    return routes
