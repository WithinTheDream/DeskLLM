"""Local document ingestion, semantic search, deletion, and FAISS re-indexing endpoints."""

from __future__ import annotations

import tempfile
from pathlib import Path

from fastapi import APIRouter, File, Form, HTTPException, Query, Request, UploadFile

from app.core.state import AppState
from app.schemas.api import (
    DocumentImportPathRequest,
    FolderAuthorizeRequest,
    FolderImportOneTimeRequest,
    FolderUpdateRequest,
    SearchHitResponse,
)
from app.schemas.rag import (
    DocumentRecord,
    FolderSyncSummary,
    IngestionResult,
    LinkedFolderRecord,
)
from app.services.documents.folder_service import FolderSecurityError
from app.services.documents.parser import (
    MAX_FILE_SIZE_BYTES,
    DocumentParseError,
    sanitize_filename,
)

router = APIRouter(prefix="/documents", tags=["Knowledge Base"])
folders_router = APIRouter(prefix="/folders", tags=["Authorized Folders"])


def _state(request: Request) -> AppState:
    return request.app.state.localmind


@router.get("", response_model=list[DocumentRecord])
def list_documents(
    request: Request,
    standalone_only: bool = Query(default=False),
) -> list[DocumentRecord]:
    return _state(request).db.list_documents(only_standalone=standalone_only)


@router.post("/upload", response_model=IngestionResult)
async def upload_document(
    request: Request,
    file: UploadFile = File(...),
    title: str = Form(default=""),
    source: str = Form(default="Local Upload"),
    version: str = Form(default=""),
    publication_date: str = Form(default=""),
) -> IngestionResult:
    st = _state(request)
    raw_name = file.filename or "document.txt"
    try:
        safe_name = sanitize_filename(raw_name)
    except DocumentParseError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    content = await file.read()
    if len(content) > MAX_FILE_SIZE_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"File exceeds maximum allowed size ({MAX_FILE_SIZE_BYTES // (1024*1024)} MB).",
        )

    try:
        _, _, ingestion, _ = st.ensure_rag_stack()
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_path = Path(tmp_dir) / safe_name
        tmp_path.write_bytes(content)
        try:
            return ingestion.ingest_file(
                tmp_path,
                title=title.strip() or None,
                source=source.strip(),
                version=version.strip(),
                publication_date=publication_date.strip(),
                copy_to_store=True,
            )
        except DocumentParseError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/import-path", response_model=IngestionResult)
def import_document_by_path(
    payload: DocumentImportPathRequest, request: Request
) -> IngestionResult:
    """Ingest a user-selected local file path directly (used by Tauri native file dialog)."""
    st = _state(request)
    target = Path(payload.file_path).expanduser().resolve()
    if not target.is_file():
        raise HTTPException(status_code=404, detail=f"File not found: {target}")
    try:
        _, _, ingestion, _ = st.ensure_rag_stack()
        return ingestion.ingest_file(
            target,
            title=payload.title.strip() if payload.title else None,
            source=payload.source.strip(),
            copy_to_store=True,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except DocumentParseError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/search", response_model=list[SearchHitResponse])
def search_documents(
    request: Request,
    q: str = Query(..., min_length=1, max_length=1000),
    top_k: int = Query(default=4, ge=1, le=20),
) -> list[SearchHitResponse]:
    st = _state(request)
    if not st.db.list_documents():
        return []
    try:
        _, _, _, rag_qa = st.ensure_rag_stack()
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    retrieval = rag_qa.retrieve(q, top_k=top_k)
    citations = st.prompt_manager.build_citations(retrieval.chunks)
    return [
        SearchHitResponse(citation=cit, full_text=item.chunk.text)
        for cit, item in zip(citations, retrieval.chunks)
    ]


@router.delete("/{document_id}")
def delete_document(document_id: str, request: Request) -> dict:
    st = _state(request)
    if st.db.get_document(document_id) is None:
        raise HTTPException(status_code=404, detail=f"Document '{document_id}' not found.")
    try:
        _, _, ingestion, _ = st.ensure_rag_stack()
        ingestion.delete_document(document_id, remove_stored_file=True)
    except FileNotFoundError:
        # Fallback if embedding model is unavailable: still remove DB record cleanly
        st.db.delete_document(document_id)
    return {"status": "deleted", "document_id": document_id}


@router.post("/reindex")
def reindex_documents(request: Request) -> dict:
    st = _state(request)
    try:
        _, _, ingestion, _ = st.ensure_rag_stack()
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    chunk_count, elapsed_ms = ingestion.rebuild_index()
    return {
        "status": "reindexed",
        "chunks_indexed": chunk_count,
        "elapsed_ms": elapsed_ms,
    }


@router.post("/import-folder")
def import_folder_one_time(
    payload: FolderImportOneTimeRequest, request: Request
) -> dict:
    """One-time import of supported documents from a user-selected local folder."""
    st = _state(request)
    try:
        folder_svc = st.ensure_folder_service()
        return folder_svc.import_folder_one_time(
            root_path=payload.root_path,
            include_subfolders=payload.include_subfolders,
            allowed_extensions=payload.allowed_extensions,
            max_file_size_mb=payload.max_file_size_mb,
            copy_files=payload.copy_files,
        )
    except FolderSecurityError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# ---------------- Authorized Linked Folders ----------------


@folders_router.get("", response_model=list[LinkedFolderRecord])
def list_linked_folders(request: Request) -> list[LinkedFolderRecord]:
    return _state(request).db.list_linked_folders()


@folders_router.post("", response_model=FolderSyncSummary)
def authorize_and_sync_folder(
    payload: FolderAuthorizeRequest, request: Request
) -> FolderSyncSummary:
    """Explicitly authorize a local directory (read-only) and perform initial incremental indexing."""
    st = _state(request)
    try:
        folder_svc = st.ensure_folder_service()
        folder = folder_svc.authorize_folder(
            root_path=payload.root_path,
            name=payload.name,
            include_subfolders=payload.include_subfolders,
            auto_sync=payload.auto_sync,
            allowed_extensions=payload.allowed_extensions,
            max_file_size_mb=payload.max_file_size_mb,
            excluded_dirs=payload.excluded_dirs,
            excluded_patterns=payload.excluded_patterns,
        )
        return folder_svc.sync_folder(folder.folder_id)
    except FolderSecurityError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (ValueError, PermissionError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@folders_router.get("/{folder_id}/documents", response_model=list[DocumentRecord])
def list_folder_documents(folder_id: str, request: Request) -> list[DocumentRecord]:
    st = _state(request)
    if st.db.get_linked_folder(folder_id) is None:
        raise HTTPException(status_code=404, detail=f"Linked folder '{folder_id}' not found.")
    return st.db.list_documents_by_folder(folder_id)


@folders_router.post("/{folder_id}/sync", response_model=FolderSyncSummary)
def rescan_folder(folder_id: str, request: Request) -> FolderSyncSummary:
    st = _state(request)
    try:
        folder_svc = st.ensure_folder_service()
        return folder_svc.sync_folder(folder_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc


@folders_router.patch("/{folder_id}", response_model=LinkedFolderRecord)
def update_folder_settings(
    folder_id: str, payload: FolderUpdateRequest, request: Request
) -> LinkedFolderRecord:
    st = _state(request)
    folder = st.db.get_linked_folder(folder_id)
    if folder is None:
        raise HTTPException(status_code=404, detail=f"Linked folder '{folder_id}' not found.")
    updates = payload.model_dump(exclude_none=True)
    if "paused" in updates:
        updates["status"] = "paused" if updates["paused"] else "synced"
    updated = folder.model_copy(update=updates)
    return st.db.update_linked_folder(updated)


@folders_router.delete("/{folder_id}")
def revoke_folder_authorization(folder_id: str, request: Request) -> dict:
    """Revoke folder access and remove indexed entries while leaving original files untouched."""
    st = _state(request)
    if st.db.get_linked_folder(folder_id) is None:
        raise HTTPException(status_code=404, detail=f"Linked folder '{folder_id}' not found.")
    try:
        folder_svc = st.ensure_folder_service()
        folder_svc.revoke_folder(folder_id)
    except FileNotFoundError:
        st.db.delete_linked_folder(folder_id)
    return {"status": "revoked", "folder_id": folder_id}
