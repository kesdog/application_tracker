"""Request-scoped persistence and human access dependencies."""
from fastapi import HTTPException, Request
from sqlalchemy.orm import Session


def get_session(request: Request):
    with Session(request.app.state.engine) as session:
        yield session


def local_only(request: Request):
    request.app.state.human_access.require_local(request)


def google_human(request: Request):
    return request.app.state.human_access.connection_owner(request)


def human_document_access(request: Request):
    settings = request.app.state.settings
    if request.headers.get('authorization') or request.app.state.human_access.connection_owner(request) is None:
        raise HTTPException(403, 'Use the human workspace session to access your document library')
    origin = settings.app_public_url if settings.app_mode == 'hosted' else f'http://{settings.app_host}:{settings.app_port}'
    if request.method not in {'GET', 'HEAD'} and request.headers.get('origin') != origin:
        raise HTTPException(403, 'Use the human workspace session to access your document library')
