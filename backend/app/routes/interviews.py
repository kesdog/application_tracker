"""Interviews HTTP routes; domain behavior is delegated to app services."""
from fastapi import Depends, FastAPI, Response, APIRouter
from sqlalchemy.orm import Session
from app.config import Settings
from app import applications, interviews, integrations
from app.interview_schemas import InterviewContext, InterviewCreate, InterviewListItem, InterviewRead, InterviewUpdate
from app.routes.dependencies import get_session


def create_router(application: FastAPI, settings: Settings) -> APIRouter:
    routes = APIRouter()
    hosted = settings.app_mode == "hosted"

    @routes.get("/api/applications/{application_id}/interviews", response_model=list[InterviewRead])
    def list_application_interviews(application_id: str, session: Session = Depends(get_session)):
        return interviews.list_application_interviews(session, application_id)

    @routes.post("/api/applications/{application_id}/interviews", response_model=InterviewRead, status_code=201)
    def create_interview(application_id: str, data: InterviewCreate, session: Session = Depends(get_session)):
        return interviews.create_interview(session, application_id, data)

    @routes.patch("/api/applications/{application_id}/interviews/{interview_id}", response_model=InterviewRead)
    def update_interview(application_id: str, interview_id: str, data: InterviewUpdate, session: Session = Depends(get_session)):
        return interviews.update_interview(session, application_id, interview_id, data)

    @routes.delete("/api/applications/{application_id}/interviews/{interview_id}", status_code=204)
    def delete_interview(application_id: str, interview_id: str, session: Session = Depends(get_session)):
        interviews.delete_interview(session, application_id, interview_id)
        return Response(status_code=204)

    @routes.get("/api/interviews", response_model=list[InterviewListItem])
    def list_interviews(session: Session = Depends(get_session)):
        return interviews.list_interviews(session)

    @routes.get("/api/interviews/{interview_id}", response_model=InterviewRead)
    def get_interview(interview_id: str, session: Session = Depends(get_session)):
        return interviews.get_interview(session, interview_id)

    @routes.get("/api/interviews/{interview_id}/context", response_model=InterviewContext)
    def get_interview_context(interview_id: str, session: Session = Depends(get_session)):
        return interviews.interview_context(session, interview_id)

    @routes.get("/api/interviews/{interview_id}/calendar.ics")
    def download_interview_calendar(interview_id: str, session: Session = Depends(get_session)):
        interview = interviews.get_interview(session, interview_id)
        parent = applications.get_application(session, interview.application_id)
        return Response(content=integrations.calendar_file(parent, interview), media_type="text/calendar; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="interview-{interview.id}.ics"'})


    return routes
