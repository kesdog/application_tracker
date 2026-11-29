"""Static desktop/phone shells and the final SPA fallback."""
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from app.config import Settings


def mount_frontend(application: FastAPI, settings: Settings) -> None:
    hosted = settings.app_mode == "hosted"

    if (settings.app_static_dir / "index.html").is_file():
        application.mount("/assets", StaticFiles(directory=settings.app_static_dir / "assets"), name="assets")
        if (settings.app_static_dir / "icons").is_dir():
            application.mount("/icons", StaticFiles(directory=settings.app_static_dir / "icons"), name="icons")

        @application.get("/manifest.webmanifest", include_in_schema=False)
        def web_manifest():
            return FileResponse(settings.app_static_dir / "manifest.webmanifest", media_type="application/manifest+json")

        @application.get("/sw.js", include_in_schema=False)
        def service_worker():
            return FileResponse(settings.app_static_dir / "sw.js", media_type="application/javascript", headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/"})

        @application.get("/offline.html", include_in_schema=False)
        def offline_page():
            return FileResponse(settings.app_static_dir / "offline.html")

        if (settings.app_static_dir / 'phone' / 'index.html').is_file():
            @application.get('/phone/sw.js', include_in_schema=False)
            def independent_phone_worker():
                return FileResponse(settings.app_static_dir / 'phone' / 'sw.js', media_type='application/javascript',
                    headers={'Cache-Control': 'no-cache', 'Service-Worker-Allowed': '/phone/'})

            @application.get('/phone/manifest.webmanifest', include_in_schema=False)
            def independent_phone_manifest():
                return FileResponse(settings.app_static_dir / 'phone' / 'manifest.webmanifest', media_type='application/manifest+json')

            @application.get('/phone/', include_in_schema=False)
            def independent_phone_index():
                return FileResponse(settings.app_static_dir / 'phone' / 'index.html')

        @application.get("/", include_in_schema=False)
        def frontend_index(request: Request):
            if (not hosted and settings.app_host == '127.0.0.1'
                    and str(request.base_url).rstrip('/') == f'http://localhost:{settings.app_port}'):
                # Move browser navigation before starting OAuth. Callbacks and
                # protected requests still require the configured origin.
                canonical = request.url.replace(netloc=f'127.0.0.1:{settings.app_port}')
                return RedirectResponse(str(canonical), headers={'Cache-Control': 'no-store'})
            return FileResponse(settings.app_static_dir / "index.html")

        @application.get("/{path:path}", include_in_schema=False)
        def frontend_fallback(path: str, request: Request):
            if path.startswith("api/"):
                raise HTTPException(status_code=404, detail="Not found")
            return frontend_index(request)
