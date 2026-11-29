"""Agent HTTP routes; domain behavior is delegated to app services."""
from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response, APIRouter
from sqlalchemy.orm import Session, Session as DatabaseSession
from app.config import Settings
from app import agent_auth, agent_errors, agent_ops
from app.schemas import ContactValidation
from app.routes.dependencies import get_session, local_only


def create_router(application: FastAPI, settings: Settings) -> APIRouter:
    routes = APIRouter()
    hosted = settings.app_mode == "hosted"

    @routes.post("/api/contact-validation", response_model=ContactValidation, dependencies=[Depends(local_only)])
    def validate_contact(data: ContactValidation):
        return data

    def agent_token(authorization: str | None = Header(default=None)) -> str:
        token = agent_auth.bearer_token(authorization)
        with DatabaseSession(application.state.engine) as auth_session:
            if not agent_auth.token_valid(auth_session, token):
                raise agent_errors.AgentApiError("INVALID_TOKEN", "Valid agent bearer token required", 401)
        return token

    @routes.get("/api/settings/agent", response_model=agent_auth.AgentSettingsRead, dependencies=[Depends(local_only)])
    def get_agent_settings(session: Session = Depends(get_session)):
        return agent_auth.current_settings(session)

    @routes.post("/api/settings/agent/token", response_model=agent_auth.AgentTokenCreated, dependencies=[Depends(local_only)])
    def regenerate_agent_token(session: Session = Depends(get_session)):
        return agent_auth.regenerate(session)

    @routes.put("/api/settings/agent/permissions", response_model=agent_auth.AgentSettingsRead, dependencies=[Depends(local_only)])
    def update_agent_permissions(data: agent_auth.PermissionSettings, session: Session = Depends(get_session)):
        try:
            return agent_auth.update_permissions(session, data)
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @routes.get("/api/settings/agent/connection", response_model=agent_auth.AgentConnectionInfo, dependencies=[Depends(local_only)])
    def agent_connection_info():
        address = settings.app_public_url if hosted else f"http://{settings.app_host}:{settings.app_port}"
        remote = f"http://{settings.mcp_host}:{settings.mcp_port}/mcp" if settings.mcp_transport == "streamable-http" else None
        return agent_auth.AgentConnectionInfo(
            local_mcp_command="application-tracker-mcp",
            rest_endpoint=f"{address}/api/agent/",
            mcp_transport=settings.mcp_transport,
            remote_mcp_endpoint=remote,
        )

    @routes.post("/api/agent/tools/{operation}")
    def agent_operation(operation: str, args: dict, request: Request, response: Response, token: str = Depends(agent_token), session: Session = Depends(get_session)):
        permission = agent_ops.PERMISSION_FOR.get(operation)
        if permission is None:
            raise agent_errors.AgentApiError("VALIDATION_ERROR", "Unknown agent operation", 404)
        if not agent_auth.authorized(session, token, permission):
            raise agent_errors.AgentApiError("PERMISSION_DENIED", f"Agent permission required: {permission}", 403)
        session.rollback()
        try:
            from uuid import UUID, uuid4
            supplied_id = request.headers.get('x-tracker-request-id', args.get('request_id'))
            if supplied_id is not None and not isinstance(supplied_id, str):
                raise ValueError('request_id must be a UUID string')
            request_id = str(UUID(supplied_id)) if supplied_id is not None else str(uuid4())
            if args.get('request_id') is not None and str(UUID(args['request_id'])) != request_id:
                raise ValueError('The request body and header must use the same request_id')
            response.headers['X-Tracker-Request-Id'] = request_id
            args = dict(args)
            if request.headers.get('x-tracker-request-id'):
                args.setdefault('request_id', request_id)
            args.setdefault('client_label', request.headers.get('x-tracker-client', 'unknown'))
            return agent_ops.invoke(
                session, settings, operation, args, mail_provider=application.state.mail_provider,
                calendar_provider=application.state.calendar_provider,
                token_fingerprint=agent_auth.token_fingerprint(token),
                correlation_id=request_id,
            )
        except Exception as exc:
            raise agent_errors.from_exception(exc) from exc


    return routes
