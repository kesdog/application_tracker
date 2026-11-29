"""Service exceptions translated at the HTTP boundary."""
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from app import applications
from app import activity
from app import agent_errors
from app import followup_templates
from app import google_connection
from app.ai_connections import AIConnectionError
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import request_validation_exception_handler
from sqlalchemy.orm.exc import StaleDataError


def install_error_handlers(application: FastAPI) -> None:
    @application.exception_handler(applications.ApplicationNotFound)
    async def not_found(_request, exc):
        return JSONResponse(status_code=404, content={"detail": str(exc)})


    @application.exception_handler(applications.InvalidApplication)
    async def invalid_application(_request, exc):
        return JSONResponse(status_code=422, content={"detail": str(exc)})


    @application.exception_handler(applications.ApplicationRevisionConflict)
    async def application_revision_conflict(_request, exc):
        from fastapi.encoders import jsonable_encoder
        return JSONResponse(status_code=409, content=jsonable_encoder({'detail': str(exc), 'current': exc.current, 'proposed': exc.proposed}))


    @application.exception_handler(StaleDataError)
    async def concurrent_revision_conflict(_request, exc):
        return JSONResponse(status_code=409, content={'detail': 'The record changed during this operation. Refresh and review before retrying.'})


    @application.exception_handler(google_connection.GoogleConnectionError)
    async def google_error(_request, exc):
        return JSONResponse(status_code=409, content={'detail': str(exc)})


    @application.exception_handler(AIConnectionError)
    async def ai_error(_request, exc):
        status = 429 if exc.kind in {'usage_limit', 'credits', 'rate_limit'} else 503 if exc.kind == 'unavailable' else 409
        headers = {'Retry-After': str(exc.retry_after)} if exc.retry_after is not None else {}
        return JSONResponse(status_code=status, content={'detail': str(exc), 'code': exc.kind,
            'provider': exc.provider, 'retry_after': exc.retry_after}, headers=headers)


    @application.exception_handler(RequestValidationError)
    async def validation_error(request, exc):
        if request.url.path.startswith('/api/connections/ai'):
            return JSONResponse(status_code=422, content={'detail': 'Check the AI connection fields and try again.'})
        return await request_validation_exception_handler(request, exc)


    @application.exception_handler(followup_templates.RevisionConflict)
    async def revision_conflict(_request, exc):
        return JSONResponse(status_code=409, content={"detail": str(exc)})


    @application.exception_handler(activity.InvalidActor)
    async def invalid_actor(_request, exc):
        return JSONResponse(status_code=403, content={"detail": str(exc)})


    @application.exception_handler(activity.UndoUnavailable)
    async def undo_unavailable(_request, exc):
        return JSONResponse(status_code=409, content={"detail": str(exc)})


    @application.exception_handler(agent_errors.AgentApiError)
    async def agent_error(_request, exc):
        return JSONResponse(status_code=exc.status_code, content=exc.payload())
