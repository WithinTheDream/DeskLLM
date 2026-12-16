"""Local GGUF model discovery, inspection, loading, switching, and unloading endpoints."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request

from app.core.state import AppState
from app.schemas.api import (
    ModelImportRequest,
    ModelImportResponse,
    ModelLoadRequest,
    ModelsStatusResponse,
    StoragePathsConfig,
    StoragePathsUpdateRequest,
)
from app.services.inference.base import InferenceError

router = APIRouter(prefix="/models", tags=["Models"])


def _state(request: Request) -> AppState:
    return request.app.state.localmind


def _build_status(st: AppState, models=None) -> ModelsStatusResponse:
    return ModelsStatusResponse(
        models=models if models is not None else st.registry.list_models(),
        active_model=st.provider.active_model,
        active_config=st.active_config,
        last_load_ms=st.last_load_ms,
        engine_name=st.provider.engine_name,
        engine_version=st.provider.get_engine_version(),
    )


@router.get("", response_model=ModelsStatusResponse)
def list_models(request: Request) -> ModelsStatusResponse:
    st = _state(request)
    return _build_status(st)


@router.post("/scan", response_model=ModelsStatusResponse)
def scan_models(request: Request) -> ModelsStatusResponse:
    st = _state(request)
    models = st.scan_local_models()
    return _build_status(st, models=models)


@router.post("/load")
def load_model(payload: ModelLoadRequest, request: Request) -> dict:
    st = _state(request)
    try:
        spec, load_ms = st.load_model(payload.model_id, payload.config)
        return {
            "status": "loaded",
            "model": spec.model_dump(),
            "config": st.active_config.model_dump() if st.active_config else None,
            "load_time_ms": load_ms,
            "process_pid": st.provider.process_pid,
        }
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except InferenceError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.post("/unload")
def unload_model(request: Request) -> dict:
    st = _state(request)
    st.unload_model()
    return {"status": "unloaded"}


@router.post("/import", response_model=ModelImportResponse)
def import_model(payload: ModelImportRequest, request: Request) -> ModelImportResponse:
    """Register a user-selected local .gguf file (with optional copy to models_dir & RAM check)."""
    st = _state(request)
    try:
        return st.import_gguf_model(
            payload.file_path,
            base_checkpoint=payload.base_checkpoint,
            copy_to_models_dir=payload.copy_to_models_dir,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (ValueError, OSError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/storage", response_model=StoragePathsConfig)
def get_storage_paths(request: Request) -> StoragePathsConfig:
    return _state(request).get_storage_paths()


@router.put("/storage", response_model=StoragePathsConfig)
def update_storage_paths(
    payload: StoragePathsUpdateRequest, request: Request
) -> StoragePathsConfig:
    st = _state(request)
    try:
        updated = st.update_storage_paths(
            models_dir=payload.models_dir,
            embedding_model_dir=payload.embedding_model_dir,
        )
        if payload.models_dir:
            st.scan_local_models()
        return updated
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
