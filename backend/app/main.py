from __future__ import annotations

import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .config import get_settings
from .db.database import init_db
from .logging_utils import configure_logging
from .routers.api import router as api_v1_router
from .security import SlidingWindowRateLimiter


def create_app() -> FastAPI:
    settings = get_settings()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        init_db(settings)
        configure_logging(settings.logs_dir)
        yield

    app = FastAPI(
        title="RUANG NALAR SYSTEM API",
        version=settings.version,
        lifespan=lifespan,
    )
    app.state.rate_limiter = SlidingWindowRateLimiter(window_seconds=60)

    cors_raw = os.getenv(
        "RN_CORS_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173,http://localhost:8000",
    )
    origins = [o.strip() for o in cors_raw.split(",") if o.strip()]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def security_headers_middleware(request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "geolocation=(), microphone=(), camera=()")
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data: blob:; media-src 'self' blob:; connect-src 'self'; frame-ancestors 'self';",
        )
        return response

    app.include_router(api_v1_router)

    frontend_dist = settings.repo_root / "frontend" / "dist"
    if frontend_dist.exists() and (frontend_dist / "index.html").is_file():
        assets_dir = frontend_dist / "assets"
        if assets_dir.exists():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="frontend-assets")

        @app.get("/{full_path:path}")
        def serve_spa(full_path: str):
            if full_path.startswith("api/"):
                return JSONResponse(status_code=404, content={"detail": "Not found"})
            candidate = (frontend_dist / full_path).resolve()
            if full_path and frontend_dist.resolve() in candidate.parents and candidate.is_file():
                media_type = None
                if candidate.name == "manifest.webmanifest":
                    media_type = "application/manifest+json"
                elif candidate.name == "sw.js":
                    media_type = "application/javascript"
                return FileResponse(str(candidate), media_type=media_type)
            return FileResponse(str(frontend_dist / "index.html"))
    else:
        @app.get("/{full_path:path}")
        def missing_frontend_dist(full_path: str):
            if full_path.startswith("api/"):
                return JSONResponse(status_code=404, content={"detail": "Not found"})
            return HTMLResponse(
                status_code=503,
                content=(
                    "<h1>RUANG NALAR SYSTEM V3.1 — Frontend belum di-build</h1>"
                    "<p>Jalankan <code>cd frontend &amp;&amp; npm ci &amp;&amp; npm run build</code> "
                    "lalu muat ulang halaman.</p>"
                ),
            )

    return app


app = create_app()
