"""Human access, cache policy and hosted browser security headers."""
import asyncio
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from app.config import Settings


def install_http_policy(application: FastAPI, settings: Settings) -> None:
    hosted = settings.app_mode == "hosted"

    @application.middleware("http")
    async def protect_human_routes(request: Request, call_next):
        path = request.url.path
        try:
            await asyncio.to_thread(application.state.human_access.authorize, request)
        except HTTPException as exc:
            response = JSONResponse(status_code=exc.status_code, content={"detail": exc.detail}, headers=exc.headers)
            response.headers["Cache-Control"] = "no-store"
            return response
        response = await call_next(request)
        if hosted:
            google_identity = application.state.google_workspace_login.configured
            google_browser = google_identity or application.state.google.configured or path.startswith('/phone/')
            response.headers["X-Content-Type-Options"] = "nosniff"
            response.headers.setdefault('Referrer-Policy', 'strict-origin-when-cross-origin' if google_browser else 'same-origin')
            response.headers["X-Frame-Options"] = "DENY"
            script_sources = " 'self' https://accounts.google.com/gsi/client" if google_browser else " 'self'"
            google_sources = " https://accounts.google.com/gsi/" if google_browser else ""
            google_apis = ' https://www.googleapis.com https://openidconnect.googleapis.com' if google_browser else ''
            response.headers["Content-Security-Policy"] = f"default-src 'self'; script-src{script_sources}; style-src 'self' 'unsafe-inline'{google_sources}; img-src 'self' data:; font-src 'self' data:; connect-src 'self'{google_sources}{google_apis}; frame-src 'self'{google_sources}; worker-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'; object-src 'none'"
            if google_browser:
                response.headers['Cross-Origin-Opener-Policy'] = 'same-origin-allow-popups'
        if path.startswith("/api/") or path == "/":
            response.headers["Cache-Control"] = "no-store"
        return response
