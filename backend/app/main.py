"""Application composition. Routes, HTTP policy and service lifecycle have separate owners."""
import logging

from fastapi import FastAPI
import uvicorn

from app import __version__, google_connection, integrations
from app.config import Settings
from app.ai_connections import router as ai_router
from app.sync.routes import sync_router
from app.workspace_routes import router as workspace_router
from app.frontend_serving import mount_frontend
from app.http_errors import install_error_handlers
from app.http_policy import install_http_policy
from app.runtime import create_lifespan
from app.routes import connections, applications, recipients, followups, documents, notifications, agent, work, interviews, system


def create_app(
    settings: Settings | None = None,
    mail_provider: integrations.MailProvider | None = None,
    calendar_provider: integrations.CalendarProvider | None = None,
    push_sender=None,
    recipient_researcher=None,
    recipient_investigator=None,
    google_store=None,
    google_transport=None,
    google_verifier=None,
    sync_transport=None,
    letter_transport=None,
    sync_store=None,
    sync_background: bool = True,
    sync_ready=None,
    sync_idle_poll: int = 300,
    ai_store=None,
    ai_transport=None,
    ai_verifier=None,
    ai_chatgpt_enabled: bool = True,
) -> FastAPI:
    settings = settings or Settings()
    access_logger = logging.getLogger('uvicorn.access')
    if not any(isinstance(item, google_connection.CallbackLogFilter) for item in access_logger.filters):
        access_logger.addFilter(google_connection.CallbackLogFilter())
    lifespan = create_lifespan(
        settings,
        mail_provider=mail_provider,
        push_sender=push_sender,
        recipient_researcher=recipient_researcher,
        recipient_investigator=recipient_investigator,
        google_store=google_store,
        google_transport=google_transport,
        google_verifier=google_verifier,
        sync_transport=sync_transport,
        letter_transport=letter_transport,
        sync_store=sync_store,
        sync_background=sync_background,
        sync_ready=sync_ready,
        sync_idle_poll=sync_idle_poll,
        ai_store=ai_store,
        ai_transport=ai_transport,
        ai_verifier=ai_verifier,
        ai_chatgpt_enabled=ai_chatgpt_enabled,
    )
    hosted = settings.app_mode == 'hosted'
    application = FastAPI(
        title='Application Tracker', version=__version__, lifespan=lifespan,
        docs_url=None if hosted else '/docs', redoc_url=None if hosted else '/redoc',
        openapi_url=None if hosted else '/openapi.json',
    )
    application.state.settings = settings
    application.state.mail_provider = mail_provider
    application.state.calendar_provider = calendar_provider or integrations.DisconnectedCalendarProvider()
    install_http_policy(application, settings)
    install_error_handlers(application)
    application.include_router(sync_router())
    application.include_router(workspace_router())
    application.include_router(ai_router())
    for feature in (connections, applications, recipients, followups, documents, notifications, agent, work, interviews, system):
        application.include_router(feature.create_router(application, settings))
    # The SPA fallback must follow every API route.
    mount_frontend(application, settings)
    return application


app = create_app()


def run() -> None:
    settings = Settings()
    uvicorn.run(app, host=settings.app_host, port=settings.app_port, log_level=settings.log_level, forwarded_allow_ips=settings.app_trusted_proxy_ips)



if __name__ == "__main__":
    run()
