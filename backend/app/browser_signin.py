"""Start local OAuth in the default browser, with cookies created there first."""
import secrets
import threading
import time
import webbrowser
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel, ConfigDict, Field


class BrowserSignInRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    provider: Literal['google', 'chatgpt']
    capabilities: list[Literal['drive', 'gmail_read', 'gmail_drafts']] = Field(default_factory=list, max_length=3)
    account: str | None = Field(default=None, max_length=256)


class BrowserSignIn:
    def __init__(self, *, opener=None, clock=time.monotonic):
        self.opener, self.clock = opener, clock
        self.pending = {}
        self.lock = threading.Lock()

    def launch(self, origin, data):
        ticket = secrets.token_urlsafe(32)
        with self.lock:
            now = self.clock()
            self.pending = {key: value for key, value in self.pending.items() if value[0] > now}
            if len(self.pending) >= 20:
                raise ValueError('Too many pending sign-ins. Wait five minutes and try again.')
            self.pending[ticket] = (now + 300, data)
        try:
            # The browser visits our one-use entry point before OAuth begins.
            # Opening the provider URL directly would strand the binding cookie
            # in an embedded browser and invalidate the returning callback.
            opened = (self.opener or webbrowser.open)(origin + '/api/connections/browser/' + ticket)
            if not opened:
                raise ValueError('The default browser could not open. Check your default browser and try again.')
        except Exception:
            with self.lock:
                self.pending.pop(ticket, None)
            raise ValueError('The default browser could not open. Check your default browser and try again.') from None

    def consume(self, ticket):
        with self.lock:
            value = self.pending.pop(ticket, None)
        if not value or value[0] <= self.clock():
            raise ValueError('This browser sign-in expired or was already used. Start again from the app.')
        return value[1]


def browser_signin_router(application, settings):
    router = APIRouter(prefix='/api/connections/browser')
    broker = BrowserSignIn()

    def human(request):
        if request.headers.get('authorization'):
            raise HTTPException(403, 'Start sign-in from the human workspace')
        owner = application.state.human_access.connection_owner(request)
        if owner is None:
            raise HTTPException(401, 'Sign in to your workspace')
        return owner

    @router.post('/start')
    def start(data: BrowserSignInRequest, request: Request):
        human(request)
        # A hosted server cannot launch a browser on the visitor's device.
        if settings.app_mode != 'local':
            return JSONResponse({'browser_opened': False}, headers={'Cache-Control': 'no-store'})
        origin = str(request.base_url).rstrip('/')
        try:
            broker.launch(origin, data)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from None
        return JSONResponse({'browser_opened': True}, headers={'Cache-Control': 'no-store'})

    @router.get('/{ticket}', include_in_schema=False)
    def begin(ticket: str, request: Request):
        owner = human(request)
        if settings.app_mode != 'local':
            raise HTTPException(404, 'Local sign-in is unavailable')
        try:
            data = broker.consume(ticket)
            binding = secrets.token_urlsafe(32)
            if data.provider == 'google':
                from app.google_connection import COOKIE
                url = application.state.google.start(data.capabilities, binding, owner)
                path = '/api/connections/google'
            else:
                from app.ai_connections import COOKIE
                url = application.state.ai_connections.start(data.account, binding, owner)
                path = '/api/connections/ai/chatgpt'
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from None
        response = RedirectResponse(url, status_code=303)
        response.set_cookie(COOKIE, binding, httponly=True, samesite='lax', max_age=600, path=path)
        response.headers.update({'Cache-Control': 'no-store', 'Referrer-Policy': 'no-referrer'})
        return response

    return router
