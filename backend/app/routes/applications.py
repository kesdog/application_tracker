"""Applications HTTP routes; domain behavior is delegated to app services."""
from fastapi import Body, Depends, FastAPI, HTTPException, Request, Response, APIRouter
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session
from app.config import Settings
from app import applications, invalidation, posting_service, posting_review
from app.posting_checker import PostingChecker, render_with_playwright
from app.schemas import ApplicationCreate, ApplicationFilters, ApplicationRead, ApplicationUpdate, PostingCheckRead
from app.application_sync import ApplicationSyncInput
from app.routes.dependencies import get_session


def create_router(application: FastAPI, settings: Settings) -> APIRouter:
    routes = APIRouter()
    hosted = settings.app_mode == "hosted"

    def application_sync_service(request: Request):
        if request.headers.get('authorization') or request.app.state.human_access.connection_owner(request) is None:
            raise HTTPException(403, 'Use the human workspace session to synchronize applications')
        return request.app.state.application_sync

    @routes.get('/api/applications/sync/status')
    def application_sync_status(service=Depends(application_sync_service)):
        return JSONResponse(service.status(), headers={'Cache-Control': 'no-store'})

    @routes.get('/api/applications/contact-suggestions')
    def contact_suggestions(request: Request, session: Session = Depends(get_session)):
        if request.headers.get('authorization') or application.state.human_access.connection_owner(request) is None:
            raise HTTPException(403, 'Use the human workspace to review contact suggestions')
        from app.contact_autofill import contact_suggestions as suggestions
        return JSONResponse(suggestions(session), headers={'Cache-Control': 'no-store'})

    @routes.post('/api/applications/sync')
    def start_application_sync(data: ApplicationSyncInput = Body(default=ApplicationSyncInput()), service=Depends(application_sync_service)):
        return JSONResponse(service.start(data.lookback_months, include_publicity=data.include_publicity),
                            headers={'Cache-Control': 'no-store'})

    @routes.post("/api/applications", response_model=ApplicationRead, status_code=201)
    def create_application(data: ApplicationCreate, session: Session = Depends(get_session)):
        return applications.create_application(session, data, settings=settings)

    @routes.get("/api/applications", response_model=list[ApplicationRead])
    def list_applications(filters: ApplicationFilters = Depends(), session: Session = Depends(get_session)):
        return applications.list_applications(session, filters)

    @routes.get('/api/applications/{application_id}/linked-emails')
    def linked_email_status(application_id: str, session: Session = Depends(get_session)):
        from app.linked_mail import list_jobs
        return list_jobs(session, application_id)

    @routes.post('/api/applications/{application_id}/linked-emails/scan')
    def scan_linked_emails(application_id: str, session: Session = Depends(get_session)):
        from app.linked_mail import enqueue, list_jobs
        app = applications.get_application(session, application_id)
        enqueue(session, app, force=True)
        session.commit()
        return list_jobs(session, application_id)

    @routes.get("/api/applications/{application_id}", response_model=ApplicationRead)
    def get_application(application_id: str, session: Session = Depends(get_session)):
        return applications.get_application(session, application_id)

    @routes.patch("/api/applications/{application_id}", response_model=ApplicationRead)
    def update_application(application_id: str, data: ApplicationUpdate, session: Session = Depends(get_session)):
        return applications.update_application(session, application_id, data, settings=settings)

    @routes.post("/api/applications/{application_id}/check-posting", response_model=PostingCheckRead)
    def check_posting(application_id: str, session: Session = Depends(get_session)):
        checker = PostingChecker(browser_fallback=render_with_playwright if settings.posting_playwright_fallback else None)
        result = posting_service.check_application_posting(session, application_id, checker)
        invalidation.publish(session, "application.updated", application_id)
        return result

    @routes.get("/api/applications/{application_id}/posting-review")
    def get_posting_review(application_id: str, session: Session = Depends(get_session)):
        return posting_review.review_plan(session, application_id)

    @routes.post("/api/applications/{application_id}/posting-review", response_model=PostingCheckRead)
    def record_posting_review(application_id: str, data: posting_review.PostingReviewCreate, session: Session = Depends(get_session)):
        result = posting_review.record_review(session, application_id, data)
        invalidation.publish(session, "application.updated", application_id)
        return result

    @routes.delete("/api/applications/{application_id}", status_code=204)
    def delete_application(application_id: str, session: Session = Depends(get_session)):
        applications.delete_application(session, application_id)
        return Response(status_code=204)


    return routes
