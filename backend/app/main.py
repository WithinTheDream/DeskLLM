"""LocalMind AI FastAPI application entrypoint (localhost-only, optional per-session auth token)."""

from __future__ import annotations

import hmac
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app import __version__
from app.api import chat, documents, models, research, system
from app.core.state import AppState

ALLOWED_LOCAL_ORIGINS = [
    "http://127.0.0.1:5173",
    "http://localhost:5173",
    "http://127.0.0.1:4173",
    "http://localhost:4173",
    # Tauri v2 desktop WebView origins (Windows & Linux)
    "http://tauri.localhost",
    "https://tauri.localhost",
    "tauri://localhost",
]


def create_app(app_state: Optional[AppState] = None) -> FastAPI:
    state = app_state or AppState()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.localmind = state
        state.scan_local_models()
        try:
            yield
        finally:
            state.shutdown()

    app = FastAPI(
        title="DeskLLM API",
        version=__version__,
        description=(
            "DeskLLM — Offline Desktop AI Assistant & Reproducible Quantization/RAG Research Instrument "
            "(Undergraduate Informatics Thesis — Localhost Only)."
        ),
        lifespan=lifespan,
    )

    @app.middleware("http")
    async def local_auth_middleware(request: Request, call_next):
        """Enforce per-session random auth token when launched by the Tauri desktop shell."""
        expected = state.settings.auth_token
        if (
            expected
            and request.method != "OPTIONS"
            and request.url.path.startswith("/api/")
            and request.url.path != "/api/health"
        ):
            provided = request.headers.get("X-LocalMind-Token") or request.query_params.get("token")
            if not provided or not hmac.compare_digest(provided, expected):
                return JSONResponse(
                    status_code=401,
                    content={"detail": "Unauthorized local API request (missing or invalid session token)."},
                )
        return await call_next(request)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=ALLOWED_LOCAL_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(system.router, prefix="/api")
    app.include_router(models.router, prefix="/api")
    app.include_router(documents.router, prefix="/api")
    app.include_router(documents.folders_router, prefix="/api")
    app.include_router(chat.router, prefix="/api")
    app.include_router(research.router, prefix="/api")

    return app


app = create_app()
