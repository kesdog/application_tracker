"""In-process HTTP adapter for an Android-hosted workspace (no listening socket).

This transport is not an Android authorization boundary. Only an authenticated,
origin-restricted native bridge may call it; it must never be exposed to a
network listener or arbitrary WebView frames.
"""
from contextlib import asynccontextmanager
import asyncio
import json
from urllib.parse import parse_qs, unquote, urlsplit

import httpx

from app.config import Settings
from app.main import create_app


class AndroidLocalBridge:
    """Forward bounded HTTP requests into the existing local ASGI application.

    The instance belongs to one event loop, including startup and shutdown.
    Streaming and realtime events need a separate native adapter.
    """

    def __init__(self, client: httpx.AsyncClient, google=None, engine=None, chatgpt=None, sync=None):
        self._client = client
        self._google = google
        self._engine = engine
        self._chatgpt = chatgpt
        self._sync = sync
        from app.android_sync_diagnostics import AndroidSyncDiagnostics
        self._diagnostics = AndroidSyncDiagnostics()

    def _events(self, query):
        from sqlalchemy import func, select
        from sqlalchemy.orm import Session
        from app.models import InvalidationEvent
        params = parse_qs(query, keep_blank_values=True)
        if set(params) - {'after'} or len(params.get('after', [])) > 1:
            raise ValueError('Invalid event cursor')
        after = params.get('after', [None])[0]
        if after is not None and (not after.isascii() or not after.isdecimal() or len(after) > 18):
            raise ValueError('Invalid event cursor')
        with Session(self._engine) as session:
            if after is None:
                return {'cursor': session.scalar(select(func.max(InvalidationEvent.id))) or 0, 'events': []}
            cursor = int(after)
            rows = list(session.scalars(select(InvalidationEvent).where(InvalidationEvent.id > cursor)
                .order_by(InvalidationEvent.id).limit(100)))
            return {'cursor': rows[-1].id if rows else cursor,
                    'events': [{'topic': row.topic, 'application_id': row.application_id} for row in rows]}

    async def request(self, method: str, target: str, *, body: bytes = b'',
                      content_type: str | None = None) -> httpx.Response:
        method = method.upper()
        if method not in {'GET', 'POST', 'PUT', 'PATCH', 'DELETE'}:
            raise ValueError('Unsupported request method')
        parsed = urlsplit(target)
        decoded_path = unquote(parsed.path)
        if (parsed.scheme or parsed.netloc or parsed.fragment or not parsed.path.startswith('/api/')
                or not decoded_path.startswith('/api/') or '\\' in decoded_path
                or any(segment in {'.', '..'} for segment in decoded_path.split('/'))
                or any(ord(char) < 32 for char in target + decoded_path)
                or decoded_path.startswith('/api/agent/') or decoded_path == '/api/events'
                or any(encoded in parsed.path.lower() for encoded in ('%2f', '%5c', '%25'))):
            raise ValueError('Only local, non-streaming workspace API paths are supported')
        if len(body) > 24 * 1024 * 1024:
            raise ValueError('Request exceeds the Android bridge size limit')
        if parsed.path == '/api/android/chatgpt/start' and method == 'POST' and self._chatgpt:
            try:
                data = json.loads(body)
                if (not isinstance(data, dict) or set(data) != {'account'}
                        or (data['account'] is not None and (not isinstance(data['account'], str) or len(data['account']) > 256))):
                    raise ValueError()
                result = await asyncio.to_thread(self._chatgpt.start, data['account'])
                return httpx.Response(200, json=result, headers={'Cache-Control': 'no-store'})
            except (ValueError, OSError):
                return httpx.Response(409, json={'detail': 'Unable to start ChatGPT sign-in. Please try again.'}, headers={'Cache-Control': 'no-store'})
        if parsed.path == '/api/android/events' and method == 'GET' and self._engine is not None:
            try:
                return httpx.Response(200, json=await asyncio.to_thread(self._events, parsed.query), headers={'Cache-Control': 'no-store'})
            except ValueError:
                return httpx.Response(400, json={'detail': 'Invalid event cursor'})
        if parsed.path.startswith('/api/android/google/') and self._google:
            action = parsed.path.removeprefix('/api/android/google/')
            if action == 'diagnostics' and method == 'GET':
                return httpx.Response(200, json=self._diagnostics.report(self._google, self._sync), headers={'Cache-Control': 'no-store'})
            try:
                if action == 'status' and method == 'GET':
                    result = await asyncio.to_thread(self._google.restore)
                elif action == 'discover' and method == 'GET':
                    result = await asyncio.to_thread(self._google.discover)
                elif action == 'connect' and method == 'POST':
                    result = await asyncio.to_thread(self._google.connect)
                elif action == 'setup-sync' and method == 'POST' and self._sync:
                    try:
                        result = await asyncio.to_thread(self._sync.setup_from_account, progress=self._diagnostics.step)
                    except Exception as error:
                        from app.sync.engine import SyncError
                        from app.google_connection import GoogleConnectionError
                        from app.authorized_api import AuthorizedRequestError
                        code = self._diagnostics.fail(error)
                        message = str(error) if isinstance(error, (SyncError, GoogleConnectionError, AuthorizedRequestError)) else 'Sync could not finish. Open Sync details and copy the report.'
                        provider = dict(getattr(self._google, 'last_request', {}))
                        if isinstance(provider.get('status'), int) and provider['status'] >= 400 and not message.startswith('Google Drive:'):
                            reason = ', '.join(provider.get('reasons', [])) or provider.get('google_status') or provider.get('code', '')
                            message = f"Google Drive: HTTP {provider['status']}" + (f' · {reason}. ' if reason else '. ') + message
                        return httpx.Response(409, json={'detail': message, 'code': code, 'step': self._diagnostics.stage, 'provider': provider}, headers={'Cache-Control': 'no-store'})
                elif action == 'disconnect' and method == 'POST':
                    self._google.disconnect()
                    result = self._google.status()
                else:
                    return httpx.Response(404, json={'detail': 'Not found'})
                return httpx.Response(200, json=result, headers={'Cache-Control': 'no-store'})
            except ValueError as error:
                return httpx.Response(409, json={'detail': str(error)}, headers={'Cache-Control': 'no-store'})
        headers = {'Origin': 'http://127.0.0.1:8000'}
        if content_type:
            headers['Content-Type'] = content_type
        return await self._client.request(method, target, content=body, headers=headers,
                                          follow_redirects=False)


@asynccontextmanager
async def open_android_local_bridge(data_dir, native_google=None, native_secrets=None):
    """Start a local workspace in app-private storage without Google or a PC."""
    settings = Settings(app_data_dir=data_dir, app_host='127.0.0.1', app_port=8000,
                        app_mode='local', posting_playwright_fallback=False, _env_file=None)
    google = store = None
    if native_secrets is not None:
        from app.android_google_sync import AndroidGoogleDrive, AndroidSecretStore
        store = AndroidSecretStore(native_secrets)
        if native_google is not None:
            google = AndroidGoogleDrive(native_google, secrets_store=store)
    application = create_app(settings, sync_background=bool(google), sync_ready=google.ready if google else None, sync_idle_poll=30,
                             sync_transport=google, sync_store=store, ai_store=store, ai_chatgpt_enabled=bool(store))
    async with application.router.lifespan_context(application):
        transport = httpx.ASGITransport(app=application, client=('127.0.0.1', 1))
        async with httpx.AsyncClient(transport=transport, base_url='http://127.0.0.1:8000') as client:
            from app.android_chatgpt import AndroidChatGPTLogin
            chatgpt = AndroidChatGPTLogin(application.state.ai_connections) if store else None
            try:
                yield AndroidLocalBridge(client, google, application.state.engine, chatgpt, application.state.sync)
            finally:
                if chatgpt:
                    await asyncio.to_thread(chatgpt.close)
