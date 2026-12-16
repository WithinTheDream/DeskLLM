"""System health, hardware profile, live telemetry, and application settings endpoints."""

from __future__ import annotations

import os
import signal
import threading

from fastapi import APIRouter, Request

from app import __version__
from app.core.state import AppState
from app.schemas.api import (
    AppPreferences,
    HealthResponse,
    LiveTelemetryResponse,
    ReadinessResponse,
)
from app.schemas.telemetry import HardwareProfile
from app.services.monitoring.hardware import collect_hardware_profile

router = APIRouter(tags=["System & Telemetry"])


def _state(request: Request) -> AppState:
    return request.app.state.localmind


@router.get("/health", response_model=HealthResponse)
def get_health(request: Request) -> HealthResponse:
    st = _state(request)
    docs = st.db.list_documents()
    active = st.provider.active_model
    return HealthResponse(
        status="ok",
        app_version=__version__,
        offline_only=True,
        bound_host=st.settings.host,
        model_loaded=st.provider.is_loaded,
        active_model_id=active.model_id if active else None,
        active_quantization=active.quantization if active else None,
        documents_count=len(docs),
        chunks_count=sum(d.chunk_count for d in docs),
        embedding_loaded=st.embedding_loaded,
    )


@router.get("/system/hardware", response_model=HardwareProfile)
def get_hardware_profile(request: Request) -> HardwareProfile:
    st = _state(request)
    return collect_hardware_profile(st.settings.repo_root)


@router.get("/system/telemetry", response_model=LiveTelemetryResponse)
def get_live_telemetry(request: Request) -> LiveTelemetryResponse:
    return _state(request).get_live_telemetry()


@router.get("/settings", response_model=AppPreferences)
def get_settings(request: Request) -> AppPreferences:
    return _state(request).get_preferences()


@router.put("/settings", response_model=AppPreferences)
def update_settings(payload: AppPreferences, request: Request) -> AppPreferences:
    return _state(request).save_preferences(payload)


@router.get("/system/readiness", response_model=ReadinessResponse)
def get_readiness(request: Request) -> ReadinessResponse:
    return _state(request).get_readiness()


@router.post("/system/shutdown")
def request_shutdown(request: Request) -> dict:
    """Gracefully unload llama-server and exit the managed backend process (called by Tauri on close)."""
    st = _state(request)
    st.shutdown()

    def _delayed_exit() -> None:
        os.kill(os.getpid(), signal.SIGTERM)

    threading.Timer(0.25, _delayed_exit).start()
    return {"status": "shutting_down"}
