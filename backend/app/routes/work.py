"""Work HTTP routes; domain behavior is delegated to app services."""
from fastapi import Depends, FastAPI, APIRouter
from sqlalchemy.orm import Session
from app.config import Settings
from app import applications, activity, interviews, work, invalidation
from app.interview_schemas import TaskListItem
from app.activity_schemas import TimelineEntryCreate, TimelineEntryUpdate, TimelineEventRead, TimelineRead, UndoRead
from app.work_schemas import NoteCreate, NoteRead, NoteUpdate, TaskCreate, TaskRead, TaskUpdate, WorkRead
from app.routes.dependencies import get_session


def create_router(application: FastAPI, settings: Settings) -> APIRouter:
    routes = APIRouter()
    hosted = settings.app_mode == "hosted"

    @routes.get("/api/applications/{application_id}/timeline", response_model=TimelineRead)
    def get_timeline(application_id: str, session: Session = Depends(get_session)):
        applications.get_application(session, application_id)
        return activity.timeline(session, application_id)

    @routes.post("/api/applications/{application_id}/timeline", response_model=TimelineEventRead, status_code=201)
    def create_timeline_entry(application_id: str, data: TimelineEntryCreate, session: Session = Depends(get_session)):
        item = activity.create_timeline_entry(session, application_id, data)
        invalidation.publish(session, "application.updated", application_id)
        return item

    @routes.patch("/api/applications/{application_id}/timeline/{event_id}", response_model=TimelineEventRead)
    def update_timeline_entry(application_id: str, event_id: str, data: TimelineEntryUpdate, session: Session = Depends(get_session)):
        item = activity.update_timeline_entry(session, application_id, event_id, data)
        invalidation.publish(session, "application.updated", application_id)
        return item

    @routes.post("/api/applications/{application_id}/undo", response_model=UndoRead)
    def undo_last_change(application_id: str, session: Session = Depends(get_session)):
        applications.get_application(session, application_id)
        return activity.undo_last(session, application_id)

    @routes.get("/api/applications/{application_id}/work", response_model=WorkRead)
    def get_work(application_id: str, session: Session = Depends(get_session)):
        return work.get_work(session, application_id, settings)

    @routes.post("/api/applications/{application_id}/notes", response_model=NoteRead, status_code=201)
    def create_note(application_id: str, data: NoteCreate, session: Session = Depends(get_session)):
        return work.create_note(session, application_id, data)

    @routes.patch("/api/applications/{application_id}/notes/{item_id}", response_model=NoteRead)
    def update_note(application_id: str, item_id: str, data: NoteUpdate, session: Session = Depends(get_session)):
        return work.update_note(session, application_id, item_id, data)

    @routes.post("/api/applications/{application_id}/tasks", response_model=TaskRead, status_code=201)
    def create_task(application_id: str, data: TaskCreate, session: Session = Depends(get_session)):
        return work.create_task(session, application_id, data)

    @routes.patch("/api/applications/{application_id}/tasks/{item_id}", response_model=TaskRead)
    def update_task(application_id: str, item_id: str, data: TaskUpdate, session: Session = Depends(get_session)):
        return work.update_task(session, application_id, item_id, data)

    @routes.get("/api/tasks", response_model=list[TaskListItem])
    def list_tasks(session: Session = Depends(get_session)):
        return interviews.list_tasks(session)


    return routes
