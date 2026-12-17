"""Connections HTTP routes; domain behavior is delegated to app services."""
from fastapi import Depends, FastAPI, HTTPException, Request, Response, APIRouter
from fastapi.responses import HTMLResponse
from html import escape
from urllib.parse import urlencode
from app.config import Settings
from app import human_auth, google_connection
from app.google_workspace_auth import GoogleCredential
from app.google_client_setup import GoogleClientRegistration
from app.routes.dependencies import local_only, google_human


def create_router(application: FastAPI, settings: Settings) -> APIRouter:
    routes = APIRouter()
    from app.browser_signin import browser_signin_router
    routes.include_router(browser_signin_router(application, settings))
    hosted = settings.app_mode == "hosted"

    @routes.get('/api/connections', dependencies=[Depends(local_only)])
    def connections():
        return {'google': application.state.google.status()}

    @routes.post('/api/connections/google/start')
    def google_start(data: google_connection.GoogleStart, request: Request, response: Response, owner=Depends(google_human)):
        import secrets
        binding = secrets.token_urlsafe(32)
        url = application.state.google.start(data.capabilities, binding, owner)
        response.set_cookie(google_connection.COOKIE, binding, httponly=True,
            secure=hosted and settings.app_public_url.startswith('https:'), samesite='lax',
            max_age=600, path='/api/connections/google')
        return {'authorization_url': url, 'expires_in': 600}

    @routes.get('/api/connections/google/setup')
    def google_setup(owner=Depends(google_human)):
        return application.state.google_client_setup.status()

    @routes.put('/api/connections/google/setup')
    def save_google_setup(data: GoogleClientRegistration, request: Request, owner=Depends(google_human)):
        # Local mode needs the same origin protection as connection start actions.
        origin = application.state.google_client_setup.status()['origin']
        if request.headers.get('origin') != origin:
            raise HTTPException(403, 'Open Google connection setup from this workspace')
        return application.state.google_client_setup.save(data)

    @routes.get('/api/connections/google/callback')
    def google_callback(request: Request, state: str = '', code: str = '', error: str = '', owner=Depends(google_human)):
        message, status = '', 200
        try:
            application.state.google.finish(state, code, request.cookies.get(google_connection.COOKIE, ''), owner, bool(error),
                owner_validator=application.state.human_sessions.is_authenticated_reference if hosted else None)
        except google_connection.GoogleConnectionError as exc:
            message, status = str(exc), 409
        destination = '/#/settings?' + urlencode({'tab': 'connections', **({'google_error': message} if message else {})})
        title = 'Google connection needs attention' if message else 'Google connected'
        # The API callback bypasses the offline worker. Commit an app-origin
        # document before navigating to the shell, rather than extending Google's
        # cross-site redirect chain into the worker's navigation fetch handler.
        response = HTMLResponse('''<!doctype html><html lang="en"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark"><title>Application Tracker · Google</title>
<style>body{font:16px/1.6 system-ui,sans-serif;min-height:90vh;display:grid;place-items:center;margin:0;padding:24px;background:Canvas;color:CanvasText}main{max-width:420px}a{display:inline-flex;align-items:center;min-height:44px}a:focus-visible{outline:3px solid Highlight;outline-offset:4px}</style>
<script src="/google-return.js" defer></script></head><body data-return-to="''' + escape(destination, quote=True) + '''"><main>
<h1>''' + escape(title) + '</h1><p>' + escape(message or 'Returning to Application Tracker…') + '''</p>
<a href="''' + escape(destination, quote=True) + '''">Continue to Connections</a>
</main></body></html>''', status_code=status)
        # A stale callback may belong to an older flow. Do not erase the
        # browser binding of a newer attempt when rejecting it.
        if status == 200:
            response.delete_cookie(google_connection.COOKIE, path='/api/connections/google')
        response.headers['Referrer-Policy'] = 'no-referrer'
        response.headers['Cache-Control'] = 'no-store'
        return response

    @routes.post('/api/connections/google/activity', status_code=204)
    def google_activity(request: Request, owner=Depends(google_human)):
        application.state.google.record_human_activity()
        return Response(status_code=204)

    @routes.post('/api/connections/google/disconnect')
    def google_disconnect(owner=Depends(google_human)):
        return application.state.google.disconnect()

    @routes.post('/api/connections/google/drive-test')
    def google_drive_test(data: google_connection.DriveTest, owner=Depends(google_human)):
        return google_connection.GoogleDriveProvider(application.state.google).test(data.recovery_key)

    @routes.get("/api/auth/session")
    def human_session(request: Request):
        return application.state.human_sessions.status(request.cookies.get(human_auth.COOKIE))

    @routes.post("/api/auth/login")
    def human_login(data: human_auth.LoginInput, request: Request, response: Response):
        return application.state.human_login.sign_in(data.password, request, response)

    @routes.get('/api/auth/providers')
    def auth_providers():
        return application.state.google_workspace_login.providers()

    @routes.post('/api/auth/google/start')
    def google_workspace_start(request: Request, response: Response):
        return application.state.google_workspace_login.start(request, response)

    @routes.post('/api/auth/google/credential')
    def google_workspace_credential(data: GoogleCredential, request: Request, response: Response):
        return application.state.google_workspace_login.finish(data, request, response)

    @routes.post("/api/auth/logout")
    def human_logout(request: Request, response: Response):
        return application.state.human_login.sign_out(request, response)


    return routes
