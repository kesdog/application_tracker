"""Notifications HTTP routes; domain behavior is delegated to app services."""
from fastapi import Depends, FastAPI, Response, APIRouter
from sqlalchemy.orm import Session
from app.config import Settings
from app import push
from app.routes.dependencies import get_session


def create_router(application: FastAPI, settings: Settings) -> APIRouter:
    routes = APIRouter()
    hosted = settings.app_mode == "hosted"

    @routes.get("/api/settings/notifications")
    def phone_notification_status(session: Session = Depends(get_session)):
        return push.status(session, settings)

    @routes.post("/api/settings/notifications/devices", status_code=201)
    def enable_phone_notifications(data: push.SubscriptionInput, session: Session = Depends(get_session)):
        return push.subscribe(session, settings, data)

    @routes.delete("/api/settings/notifications/devices/{device_id}", status_code=204)
    def remove_phone_notifications(device_id: str, session: Session = Depends(get_session)):
        push.remove(session, device_id)
        return Response(status_code=204)

    @routes.post("/api/settings/notifications/devices/{device_id}/test", status_code=202)
    def test_phone_notifications(device_id: str, session: Session = Depends(get_session)):
        return push.test_notification(session, settings, device_id)


    return routes
