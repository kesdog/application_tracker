"""System HTTP routes; domain behavior is delegated to app services."""
import logging
from fastapi import Depends, FastAPI, HTTPException, Request, Response, APIRouter
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from app import __version__, dashboard as dashboard_service, exports, invalidation, human_auth
from app.config import Settings
from app.dashboard_schemas import DashboardRead
from app.schemas import ApplicationFilters
from app.routes.dependencies import get_session, local_only


class HealthResponse(BaseModel):
    status: str
    version: str
    database: str



def create_router(application: FastAPI, settings: Settings) -> APIRouter:
    routes = APIRouter()
    hosted = settings.app_mode == "hosted"

    @routes.get('/google-return.js', include_in_schema=False)
    def google_return_script():
        return Response("const target = document.body.dataset.returnTo;\n"
                        "if (target && target.startsWith('/#/settings?')) window.location.replace(target);\n"
                        "else window.location.replace('/#/settings?tab=connections');\n",
                        media_type='application/javascript', headers={'Cache-Control': 'no-store'})

    @routes.get("/api/events", dependencies=[Depends(local_only)])
    async def events(request: Request):
        supplied = request.headers.get("last-event-id")
        cursor = int(supplied) if supplied and supplied.isdecimal() else None
        check = (lambda: application.state.human_sessions.is_authenticated(request.cookies.get(human_auth.COOKIE))) if hosted else None
        return StreamingResponse(invalidation.stream(application.state.engine, cursor, authorized=check), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @routes.get("/api/dashboard", response_model=DashboardRead)
    def get_dashboard(session: Session = Depends(get_session)):
        return dashboard_service.dashboard(session)

    @routes.get("/api/reminders")
    def get_reminders():
        return application.state.reminders.snapshot

    @routes.get("/api/integrations")
    def get_integration_status():
        return {"mail": {"connected": application.state.mail_provider.is_connected()}, "calendar": {"connected": application.state.calendar_provider.is_connected()},
                'google': application.state.google.status()}

    @routes.get("/api/exports/applications.csv")
    def export_applications_csv(filters: ApplicationFilters = Depends(), session: Session = Depends(get_session)):
        return Response(
            content=exports.csv_export(session, filters), media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="applications.csv"'},
        )

    @routes.get("/api/exports/applications.xlsx")
    def export_applications_xlsx(filters: ApplicationFilters = Depends(), session: Session = Depends(get_session)):
        return Response(
            content=exports.xlsx_export(session, filters),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": 'attachment; filename="applications.xlsx"'},
        )

    @routes.get("/api/health", response_model=HealthResponse)
    def health() -> HealthResponse:
        try:
            with application.state.engine.connect() as connection:
                connection.exec_driver_sql("SELECT 1")
        except SQLAlchemyError as exc:
            logging.getLogger(__name__).exception("Database health check failed")
            raise HTTPException(status_code=503, detail="Database unavailable") from exc
        return HealthResponse(status="ok", version=__version__, database="connected")


    return routes
