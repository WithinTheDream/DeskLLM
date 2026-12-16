"""Authorized local folder discovery, strict boundary enforcement, and incremental RAG syncing."""

from __future__ import annotations

import fnmatch
import os
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from app.database.sqlite_store import LocalMindDB
from app.schemas.rag import (
    ChunkingConfig,
    DocumentRecord,
    FolderSyncSummary,
    LinkedFolderRecord,
)
from app.services.documents.chunker import TextChunker
from app.services.documents.parser import (
    SUPPORTED_EXTENSIONS,
    DocumentParseError,
    parse_document,
    sanitize_filename,
)
from app.services.embeddings.embedder import BaseEmbeddingService
from app.services.inference.registry import compute_sha256
from app.services.retrieval.rag_service import DocumentIngestionService
from app.services.retrieval.vector_store import FaissVectorStore

DEFAULT_EXCLUDED_DIRS = [
    ".git",
    "node_modules",
    ".venv",
    "venv",
    "__pycache__",
    "dist",
    "build",
    "target",
    ".idea",
    ".vscode",
    ".pytest_cache",
    ".mypy_cache",
    ".cache",
    "$RECYCLE.BIN",
    "System Volume Information",
]

DEFAULT_EXCLUDED_PATTERNS = [
    ".env",
    ".env.*",
    "*.pem",
    "*.key",
    "*.pfx",
    "*.p12",
    "*.kdbx",
    "*secret*",
    "*credential*",
    "id_rsa*",
    "id_ed25519*",
    "*.exe",
    "*.dll",
    "*.bin",
    "*.gguf",
    "*.tmp",
    "~$*",
]

SENSITIVE_SYSTEM_ROOTS = {
    "c:\\windows",
    "c:\\program files",
    "c:\\program files (x86)",
    "/etc",
    "/proc",
    "/sys",
    "/dev",
    "/boot",
    "/root",
}


class FolderSecurityError(PermissionError):
    """Raised when a path escapes an authorized directory boundary or targets a forbidden root."""


def canonicalize_authorized_root(raw_path: str) -> Path:
    """Resolve and validate an authorized directory root, rejecting system roots."""
    candidate = Path(raw_path).expanduser()
    if not candidate.exists():
        raise FileNotFoundError(f"Directory does not exist: {candidate}")
    if not candidate.is_dir():
        raise ValueError(f"Path is not a directory: {candidate}")
    resolved = candidate.resolve(strict=True)
    normalized = str(resolved).rstrip("\\/").lower()
    if normalized in SENSITIVE_SYSTEM_ROOTS or resolved == resolved.parent:
        raise FolderSecurityError(
            f"Refusing to authorize protected filesystem root: {resolved}. "
            "Please select a specific user folder."
        )
    return resolved


def is_within_authorized_root(candidate: Path, authorized_root: Path) -> bool:
    """Return True iff canonicalized candidate stays strictly inside authorized_root (blocks symlink/junction escapes)."""
    try:
        resolved_candidate = candidate.resolve(strict=True)
        return resolved_candidate.is_relative_to(authorized_root)
    except (OSError, ValueError):
        return False


def _matches_any_pattern(name: str, patterns: list[str]) -> bool:
    low = name.lower()
    return any(fnmatch.fnmatch(low, pat.lower()) for pat in patterns)


class FolderSyncService:
    """Manages read-only authorized local folders and incremental RAG synchronization."""

    def __init__(
        self,
        db: LocalMindDB,
        embedder: BaseEmbeddingService,
        vector_store: FaissVectorStore,
        ingestion: DocumentIngestionService,
        chunking_config: Optional[ChunkingConfig] = None,
    ) -> None:
        self.db = db
        self.embedder = embedder
        self.vector_store = vector_store
        self.ingestion = ingestion
        self.chunking_config = chunking_config or ChunkingConfig()
        self.chunker = TextChunker(self.chunking_config)

    def authorize_folder(
        self,
        *,
        root_path: str,
        name: Optional[str] = None,
        include_subfolders: bool = True,
        auto_sync: bool = False,
        allowed_extensions: Optional[list[str]] = None,
        max_file_size_mb: int = 50,
        excluded_dirs: Optional[list[str]] = None,
        excluded_patterns: Optional[list[str]] = None,
    ) -> LinkedFolderRecord:
        """Persist explicit user authorization for a local directory (read-only)."""
        resolved = canonicalize_authorized_root(root_path)
        existing = self.db.get_linked_folder_by_path(str(resolved))
        if existing is not None:
            return existing

        exts = [
            e.lower() if e.startswith(".") else f".{e.lower()}"
            for e in (allowed_extensions or [".pdf", ".docx", ".txt", ".md"])
            if (e.lower() if e.startswith(".") else f".{e.lower()}") in SUPPORTED_EXTENSIONS
        ]
        if not exts:
            exts = [".pdf", ".docx", ".txt", ".md"]

        record = LinkedFolderRecord(
            folder_id=f"fld_{uuid.uuid4().hex[:10]}",
            name=(name or resolved.name).strip() or str(resolved),
            root_path=str(resolved),
            include_subfolders=include_subfolders,
            auto_sync=auto_sync,
            paused=False,
            allowed_extensions=exts,
            max_file_size_mb=max_file_size_mb,
            excluded_dirs=list(excluded_dirs) if excluded_dirs is not None else list(DEFAULT_EXCLUDED_DIRS),
            excluded_patterns=(
                list(excluded_patterns)
                if excluded_patterns is not None
                else list(DEFAULT_EXCLUDED_PATTERNS)
            ),
            status="authorized",
        )
        return self.db.save_linked_folder(record)

    def discover_supported_files(self, folder: LinkedFolderRecord) -> tuple[list[Path], int]:
        """Walk only inside folder.root_path, blocking symlink/junction escapes & excluded paths."""
        authorized_root = Path(folder.root_path).resolve(strict=True)
        allowed_exts = {e.lower() for e in folder.allowed_extensions} & SUPPORTED_EXTENSIONS
        excluded_dirs_lower = {d.lower() for d in folder.excluded_dirs}
        max_bytes = folder.max_file_size_mb * 1024 * 1024

        discovered: list[Path] = []
        skipped = 0

        for current_root, dirnames, filenames in os.walk(str(authorized_root), followlinks=False):
            current_path = Path(current_root)
            if not is_within_authorized_root(current_path, authorized_root):
                dirnames[:] = []
                continue

            if not folder.include_subfolders:
                dirnames[:] = []
            else:
                safe_dirs: list[str] = []
                for d in dirnames:
                    if d.lower() in excluded_dirs_lower or d.startswith("."):
                        continue
                    sub_path = current_path / d
                    if sub_path.is_symlink() and not is_within_authorized_root(sub_path, authorized_root):
                        skipped += 1
                        continue
                    safe_dirs.append(d)
                dirnames[:] = sorted(safe_dirs)

            for fname in sorted(filenames):
                if _matches_any_pattern(fname, folder.excluded_patterns):
                    skipped += 1
                    continue
                fpath = current_path / fname
                if fpath.suffix.lower() not in allowed_exts:
                    continue
                # Enforce strict canonical boundary (prevents symlink/junction escape)
                if not is_within_authorized_root(fpath, authorized_root):
                    skipped += 1
                    continue
                try:
                    size = fpath.stat().st_size
                except OSError:
                    skipped += 1
                    continue
                if size == 0 or size > max_bytes:
                    skipped += 1
                    continue
                discovered.append(fpath.resolve())

        return discovered, skipped

    def sync_folder(self, folder_id: str) -> FolderSyncSummary:
        """Incrementally synchronize a linked folder (add new, update modified, remove deleted)."""
        t0 = time.perf_counter()
        folder = self.db.get_linked_folder(folder_id)
        if folder is None:
            raise FileNotFoundError(f"Linked folder '{folder_id}' not found.")

        root = Path(folder.root_path)
        if not root.is_dir():
            folder.status = "missing"
            folder.last_error = f"Folder is unavailable or disconnected: {folder.root_path}"
            folder.last_scan_utc = datetime.now(timezone.utc).isoformat()
            self.db.update_linked_folder(folder)
            return FolderSyncSummary(
                folder=folder,
                failed_files=[folder.last_error],
                elapsed_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )

        folder.status = "syncing"
        folder.last_error = None
        self.db.update_linked_folder(folder)

        try:
            discovered, skipped = self.discover_supported_files(folder)
        except PermissionError as exc:
            folder.status = "error"
            folder.last_error = f"Permission denied reading folder: {exc}"
            self.db.update_linked_folder(folder)
            raise

        existing_docs = self.db.list_documents_by_folder(folder_id)
        by_path = {str(Path(d.file_path).resolve()).lower(): d for d in existing_docs}
        discovered_keys = {str(p).lower() for p in discovered}

        added = updated = removed = unchanged = 0
        failed_files: list[str] = []
        needs_rebuild = False

        # 1. Remove deleted or newly excluded files (never touches original disk files)
        for path_key, doc in list(by_path.items()):
            if path_key not in discovered_keys:
                self.db.delete_document(doc.document_id)
                removed += 1
                needs_rebuild = True

        # 2. Add new files or update modified files incrementally
        max_bytes = folder.max_file_size_mb * 1024 * 1024
        for file_path in discovered:
            key = str(file_path).lower()
            stat = file_path.stat()
            existing = by_path.get(key)

            # Fast path: unchanged mtime and file size
            if (
                existing is not None
                and existing.file_mtime is not None
                and abs(existing.file_mtime - stat.st_mtime) < 0.01
                and existing.file_size_bytes == stat.st_size
            ):
                unchanged += 1
                continue

            try:
                file_hash = compute_sha256(file_path)
                if existing is not None and existing.sha256 == file_hash:
                    # Content unchanged even though mtime changed; update mtime only
                    updated_doc = existing.model_copy(update={"file_mtime": stat.st_mtime})
                    self.db.replace_document_and_chunks(
                        updated_doc,
                        [c for c in self.db.list_all_chunks() if c.document_id == existing.document_id],
                    )
                    unchanged += 1
                    continue

                sections, page_count = parse_document(file_path, max_size_bytes=max_bytes)
                rel_title = str(file_path.relative_to(Path(folder.root_path).resolve()))
                safe_name = sanitize_filename(file_path.name)

                if existing is not None:
                    doc_id = existing.document_id
                    chunks = self.chunker.chunk_sections(doc_id, rel_title, sections)
                    updated_doc = existing.model_copy(
                        update={
                            "title": rel_title,
                            "filename": safe_name,
                            "file_path": str(file_path),
                            "file_type": file_path.suffix.lower().lstrip("."),
                            "sha256": file_hash,
                            "file_size_bytes": stat.st_size,
                            "page_count": page_count,
                            "char_count": sum(len(s.text) for s in sections),
                            "chunk_count": len(chunks),
                            "file_mtime": stat.st_mtime,
                        }
                    )
                    self.db.replace_document_and_chunks(updated_doc, chunks)
                    updated += 1
                    needs_rebuild = True
                else:
                    doc_id = f"doc_{uuid.uuid4().hex[:10]}"
                    chunks = self.chunker.chunk_sections(doc_id, rel_title, sections)
                    embeddings, _ = self.embedder.embed_passages([c.text for c in chunks])
                    record = DocumentRecord(
                        document_id=doc_id,
                        title=rel_title,
                        filename=safe_name,
                        file_path=str(file_path),
                        file_type=file_path.suffix.lower().lstrip("."),
                        sha256=file_hash,
                        file_size_bytes=stat.st_size,
                        page_count=page_count,
                        char_count=sum(len(s.text) for s in sections),
                        chunk_count=len(chunks),
                        source=f"Linked Folder: {folder.name}",
                        folder_id=folder.folder_id,
                        file_mtime=stat.st_mtime,
                        source_mode="linked_folder",
                    )
                    self.db.save_document_and_chunks(record, chunks)
                    # Purely additive sync appends directly to FAISS without rebuilding existing vectors!
                    if not needs_rebuild:
                        self.vector_store.add([c.chunk_id for c in chunks], embeddings)
                    added += 1
            except (DocumentParseError, OSError, PermissionError) as exc:
                failed_files.append(f"{file_path.name}: {exc}")

        if needs_rebuild:
            self.ingestion.rebuild_index()

        indexed_count = len(self.db.list_documents_by_folder(folder_id))
        folder.status = "paused" if folder.paused else "synced"
        folder.supported_files_count = len(discovered)
        folder.indexed_files_count = indexed_count
        folder.last_scan_utc = datetime.now(timezone.utc).isoformat()
        folder.last_error = f"{len(failed_files)} file(s) skipped/unreadable" if failed_files else None
        self.db.update_linked_folder(folder)

        return FolderSyncSummary(
            folder=folder,
            discovered_files=len(discovered),
            added_files=added,
            updated_files=updated,
            removed_files=removed,
            unchanged_files=unchanged,
            skipped_files=skipped,
            failed_files=failed_files,
            elapsed_ms=round((time.perf_counter() - t0) * 1000.0, 2),
        )

    def revoke_folder(self, folder_id: str) -> bool:
        """Revoke folder authorization, remove its indexed chunks/embeddings, and preserve original files."""
        folder = self.db.get_linked_folder(folder_id)
        if folder is None:
            return False
        # ON DELETE CASCADE removes folder's documents & chunks from SQLite; original disk files are untouched.
        deleted = self.db.delete_linked_folder(folder_id)
        if deleted:
            self.ingestion.rebuild_index()
        return deleted

    def import_folder_one_time(
        self,
        *,
        root_path: str,
        include_subfolders: bool = True,
        allowed_extensions: Optional[list[str]] = None,
        max_file_size_mb: int = 50,
        copy_files: bool = False,
    ) -> dict:
        """One-time import of supported documents from a user-selected directory (does not keep folder linked)."""
        t0 = time.perf_counter()
        resolved = canonicalize_authorized_root(root_path)
        temp_spec = LinkedFolderRecord(
            folder_id="__one_time__",
            name=resolved.name,
            root_path=str(resolved),
            include_subfolders=include_subfolders,
            allowed_extensions=allowed_extensions or [".pdf", ".docx", ".txt", ".md"],
            max_file_size_mb=max_file_size_mb,
            excluded_dirs=list(DEFAULT_EXCLUDED_DIRS),
            excluded_patterns=list(DEFAULT_EXCLUDED_PATTERNS),
        )
        files, skipped = self.discover_supported_files(temp_spec)
        imported = duplicates = 0
        failed: list[str] = []

        for f in files:
            try:
                res = self.ingestion.ingest_file(
                    f,
                    title=str(f.relative_to(resolved)),
                    source=f"Folder Import: {resolved.name}",
                    copy_to_store=copy_files,
                )
                if res.duplicate:
                    duplicates += 1
                else:
                    imported += 1
            except (DocumentParseError, OSError) as exc:
                failed.append(f"{f.name}: {exc}")

        return {
            "folder_name": resolved.name,
            "discovered_files": len(files),
            "imported_files": imported,
            "duplicate_files": duplicates,
            "skipped_files": skipped,
            "failed_files": failed,
            "copied_to_store": copy_files,
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        }
