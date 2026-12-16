"""Lightweight SQLite persistence for documents, chunks, conversations, messages, and settings."""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from app.schemas.rag import DocumentChunk, DocumentRecord, LinkedFolderRecord


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class LocalMindDB:
    """Manages local SQLite storage for knowledge base, chat history, and app settings."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS linked_folders (
                    folder_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    root_path TEXT NOT NULL UNIQUE,
                    include_subfolders INTEGER NOT NULL DEFAULT 1,
                    auto_sync INTEGER NOT NULL DEFAULT 0,
                    paused INTEGER NOT NULL DEFAULT 0,
                    allowed_extensions_json TEXT NOT NULL,
                    max_file_size_mb INTEGER NOT NULL DEFAULT 50,
                    excluded_dirs_json TEXT NOT NULL,
                    excluded_patterns_json TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'idle',
                    supported_files_count INTEGER NOT NULL DEFAULT 0,
                    indexed_files_count INTEGER NOT NULL DEFAULT 0,
                    last_scan_utc TEXT,
                    last_error TEXT,
                    created_at_utc TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS documents (
                    document_id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    filename TEXT NOT NULL,
                    file_path TEXT NOT NULL,
                    file_type TEXT NOT NULL,
                    sha256 TEXT NOT NULL,
                    file_size_bytes INTEGER NOT NULL,
                    page_count INTEGER NOT NULL,
                    char_count INTEGER NOT NULL,
                    chunk_count INTEGER NOT NULL,
                    source TEXT NOT NULL DEFAULT '',
                    version TEXT NOT NULL DEFAULT '',
                    publication_date TEXT NOT NULL DEFAULT '',
                    folder_id TEXT,
                    file_mtime REAL,
                    source_mode TEXT NOT NULL DEFAULT 'imported',
                    created_at_utc TEXT NOT NULL,
                    FOREIGN KEY (folder_id) REFERENCES linked_folders(folder_id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_documents_sha256 ON documents(sha256);

                CREATE TABLE IF NOT EXISTS chunks (
                    chunk_id TEXT PRIMARY KEY,
                    document_id TEXT NOT NULL,
                    document_title TEXT NOT NULL,
                    chunk_index INTEGER NOT NULL,
                    page_number INTEGER,
                    section_title TEXT,
                    text TEXT NOT NULL,
                    char_count INTEGER NOT NULL,
                    FOREIGN KEY (document_id) REFERENCES documents(document_id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_chunks_document_id ON chunks(document_id);

                CREATE TABLE IF NOT EXISTS conversations (
                    conversation_id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    created_at_utc TEXT NOT NULL,
                    updated_at_utc TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS messages (
                    message_id TEXT PRIMARY KEY,
                    conversation_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    model_id TEXT,
                    quantization TEXT,
                    rag_enabled INTEGER NOT NULL DEFAULT 0,
                    citations_json TEXT,
                    timings_json TEXT,
                    resources_json TEXT,
                    retrieval_ms REAL,
                    end_to_end_ms REAL,
                    created_at_utc TEXT NOT NULL,
                    FOREIGN KEY (conversation_id) REFERENCES conversations(conversation_id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_messages_conv ON messages(conversation_id, created_at_utc);

                CREATE TABLE IF NOT EXISTS app_settings (
                    key TEXT PRIMARY KEY,
                    value_json TEXT NOT NULL,
                    updated_at_utc TEXT NOT NULL
                );
                """
            )
            # Migrate existing DBs created before linked_folders support
            existing_cols = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(documents)").fetchall()
            }
            if "folder_id" not in existing_cols:
                conn.execute("PRAGMA foreign_keys = OFF;")
                conn.executescript(
                    """
                    CREATE TABLE documents_v2 (
                        document_id TEXT PRIMARY KEY,
                        title TEXT NOT NULL,
                        filename TEXT NOT NULL,
                        file_path TEXT NOT NULL,
                        file_type TEXT NOT NULL,
                        sha256 TEXT NOT NULL,
                        file_size_bytes INTEGER NOT NULL,
                        page_count INTEGER NOT NULL,
                        char_count INTEGER NOT NULL,
                        chunk_count INTEGER NOT NULL,
                        source TEXT NOT NULL DEFAULT '',
                        version TEXT NOT NULL DEFAULT '',
                        publication_date TEXT NOT NULL DEFAULT '',
                        folder_id TEXT,
                        file_mtime REAL,
                        source_mode TEXT NOT NULL DEFAULT 'imported',
                        created_at_utc TEXT NOT NULL,
                        FOREIGN KEY (folder_id) REFERENCES linked_folders(folder_id) ON DELETE CASCADE
                    );
                    INSERT INTO documents_v2 (
                        document_id, title, filename, file_path, file_type, sha256,
                        file_size_bytes, page_count, char_count, chunk_count,
                        source, version, publication_date, created_at_utc
                    )
                    SELECT
                        document_id, title, filename, file_path, file_type, sha256,
                        file_size_bytes, page_count, char_count, chunk_count,
                        source, version, publication_date, created_at_utc
                    FROM documents;
                    DROP TABLE documents;
                    ALTER TABLE documents_v2 RENAME TO documents;
                    CREATE INDEX IF NOT EXISTS idx_documents_sha256 ON documents(sha256);
                    CREATE INDEX IF NOT EXISTS idx_documents_folder_id ON documents(folder_id);
                    """
                )
                conn.execute("PRAGMA foreign_keys = ON;")
            else:
                conn.execute(
                    "CREATE INDEX IF NOT EXISTS idx_documents_folder_id ON documents(folder_id);"
                )

    # ---------------- Documents & Chunks ----------------

    def get_document_by_sha256(
        self, sha256: str, *, folder_id: Optional[str] = None
    ) -> Optional[DocumentRecord]:
        with self._connect() as conn:
            if folder_id is None:
                row = conn.execute(
                    "SELECT * FROM documents WHERE sha256 = ? AND folder_id IS NULL",
                    (sha256,),
                ).fetchone()
            else:
                row = conn.execute(
                    "SELECT * FROM documents WHERE sha256 = ? AND folder_id = ?",
                    (sha256, folder_id),
                ).fetchone()
            return DocumentRecord.model_validate(dict(row)) if row else None

    def get_document(self, document_id: str) -> Optional[DocumentRecord]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM documents WHERE document_id = ?", (document_id,)
            ).fetchone()
            return DocumentRecord.model_validate(dict(row)) if row else None

    def list_documents(self, *, only_standalone: bool = False) -> list[DocumentRecord]:
        with self._connect() as conn:
            if only_standalone:
                rows = conn.execute(
                    "SELECT * FROM documents WHERE folder_id IS NULL ORDER BY created_at_utc DESC"
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM documents ORDER BY created_at_utc DESC"
                ).fetchall()
            return [DocumentRecord.model_validate(dict(r)) for r in rows]

    def list_documents_by_folder(self, folder_id: str) -> list[DocumentRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM documents WHERE folder_id = ? ORDER BY filename ASC",
                (folder_id,),
            ).fetchall()
            return [DocumentRecord.model_validate(dict(r)) for r in rows]

    def save_document_and_chunks(
        self, doc: DocumentRecord, chunks: list[DocumentChunk]
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO documents (
                    document_id, title, filename, file_path, file_type, sha256,
                    file_size_bytes, page_count, char_count, chunk_count,
                    source, version, publication_date, folder_id, file_mtime,
                    source_mode, created_at_utc
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    doc.document_id,
                    doc.title,
                    doc.filename,
                    doc.file_path,
                    doc.file_type,
                    doc.sha256,
                    doc.file_size_bytes,
                    doc.page_count,
                    doc.char_count,
                    doc.chunk_count,
                    doc.source,
                    doc.version,
                    doc.publication_date,
                    doc.folder_id,
                    doc.file_mtime,
                    doc.source_mode,
                    doc.created_at_utc,
                ),
            )
            conn.executemany(
                """
                INSERT INTO chunks (
                    chunk_id, document_id, document_title, chunk_index,
                    page_number, section_title, text, char_count
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        c.chunk_id,
                        c.document_id,
                        c.document_title,
                        c.chunk_index,
                        c.page_number,
                        c.section_title,
                        c.text,
                        c.char_count,
                    )
                    for c in chunks
                ],
            )

    def replace_document_and_chunks(
        self, doc: DocumentRecord, chunks: list[DocumentChunk]
    ) -> None:
        """Atomically update a modified document's metadata and replace its chunks."""
        with self._connect() as conn:
            conn.execute("DELETE FROM chunks WHERE document_id = ?", (doc.document_id,))
            conn.execute(
                """
                UPDATE documents SET
                    title = ?, filename = ?, file_path = ?, file_type = ?, sha256 = ?,
                    file_size_bytes = ?, page_count = ?, char_count = ?, chunk_count = ?,
                    file_mtime = ?
                WHERE document_id = ?
                """,
                (
                    doc.title,
                    doc.filename,
                    doc.file_path,
                    doc.file_type,
                    doc.sha256,
                    doc.file_size_bytes,
                    doc.page_count,
                    doc.char_count,
                    doc.chunk_count,
                    doc.file_mtime,
                    doc.document_id,
                ),
            )
            conn.executemany(
                """
                INSERT INTO chunks (
                    chunk_id, document_id, document_title, chunk_index,
                    page_number, section_title, text, char_count
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        c.chunk_id,
                        c.document_id,
                        c.document_title,
                        c.chunk_index,
                        c.page_number,
                        c.section_title,
                        c.text,
                        c.char_count,
                    )
                    for c in chunks
                ],
            )

    def get_document_ids_for_scope(
        self, document_ids: list[str], folder_ids: list[str]
    ) -> set[str]:
        """Resolve explicitly selected standalone documents and linked folders into allowed document IDs."""
        allowed: set[str] = set(document_ids)
        if folder_ids:
            placeholders = ",".join("?" for _ in folder_ids)
            with self._connect() as conn:
                rows = conn.execute(
                    f"SELECT document_id FROM documents WHERE folder_id IN ({placeholders})",
                    folder_ids,
                ).fetchall()
                for r in rows:
                    allowed.add(str(r["document_id"]))
        return allowed

    # ---------------- Linked Authorized Folders ----------------

    @staticmethod
    def _row_to_folder(row: sqlite3.Row) -> LinkedFolderRecord:
        d = dict(row)
        return LinkedFolderRecord(
            folder_id=d["folder_id"],
            name=d["name"],
            root_path=d["root_path"],
            include_subfolders=bool(d["include_subfolders"]),
            auto_sync=bool(d["auto_sync"]),
            paused=bool(d["paused"]),
            allowed_extensions=json.loads(d["allowed_extensions_json"]),
            max_file_size_mb=int(d["max_file_size_mb"]),
            excluded_dirs=json.loads(d["excluded_dirs_json"]),
            excluded_patterns=json.loads(d["excluded_patterns_json"]),
            status=d["status"],
            supported_files_count=int(d["supported_files_count"]),
            indexed_files_count=int(d["indexed_files_count"]),
            last_scan_utc=d["last_scan_utc"],
            last_error=d["last_error"],
            created_at_utc=d["created_at_utc"],
        )

    def save_linked_folder(self, folder: LinkedFolderRecord) -> LinkedFolderRecord:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO linked_folders (
                    folder_id, name, root_path, include_subfolders, auto_sync, paused,
                    allowed_extensions_json, max_file_size_mb, excluded_dirs_json,
                    excluded_patterns_json, status, supported_files_count,
                    indexed_files_count, last_scan_utc, last_error, created_at_utc
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    folder.folder_id,
                    folder.name,
                    folder.root_path,
                    1 if folder.include_subfolders else 0,
                    1 if folder.auto_sync else 0,
                    1 if folder.paused else 0,
                    json.dumps(folder.allowed_extensions),
                    folder.max_file_size_mb,
                    json.dumps(folder.excluded_dirs),
                    json.dumps(folder.excluded_patterns),
                    folder.status,
                    folder.supported_files_count,
                    folder.indexed_files_count,
                    folder.last_scan_utc,
                    folder.last_error,
                    folder.created_at_utc,
                ),
            )
        return folder

    def update_linked_folder(self, folder: LinkedFolderRecord) -> LinkedFolderRecord:
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE linked_folders SET
                    name = ?, include_subfolders = ?, auto_sync = ?, paused = ?,
                    allowed_extensions_json = ?, max_file_size_mb = ?,
                    excluded_dirs_json = ?, excluded_patterns_json = ?,
                    status = ?, supported_files_count = ?, indexed_files_count = ?,
                    last_scan_utc = ?, last_error = ?
                WHERE folder_id = ?
                """,
                (
                    folder.name,
                    1 if folder.include_subfolders else 0,
                    1 if folder.auto_sync else 0,
                    1 if folder.paused else 0,
                    json.dumps(folder.allowed_extensions),
                    folder.max_file_size_mb,
                    json.dumps(folder.excluded_dirs),
                    json.dumps(folder.excluded_patterns),
                    folder.status,
                    folder.supported_files_count,
                    folder.indexed_files_count,
                    folder.last_scan_utc,
                    folder.last_error,
                    folder.folder_id,
                ),
            )
        return folder

    def get_linked_folder(self, folder_id: str) -> Optional[LinkedFolderRecord]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM linked_folders WHERE folder_id = ?", (folder_id,)
            ).fetchone()
            return self._row_to_folder(row) if row else None

    def get_linked_folder_by_path(self, root_path: str) -> Optional[LinkedFolderRecord]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM linked_folders WHERE root_path = ?", (root_path,)
            ).fetchone()
            return self._row_to_folder(row) if row else None

    def list_linked_folders(self) -> list[LinkedFolderRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM linked_folders ORDER BY created_at_utc DESC"
            ).fetchall()
            return [self._row_to_folder(r) for r in rows]

    def delete_linked_folder(self, folder_id: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM linked_folders WHERE folder_id = ?", (folder_id,)
            )
            return cur.rowcount > 0

    def delete_document(self, document_id: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM documents WHERE document_id = ?", (document_id,)
            )
            return cur.rowcount > 0

    def list_all_chunks(self) -> list[DocumentChunk]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM chunks ORDER BY document_id ASC, chunk_index ASC"
            ).fetchall()
            return [DocumentChunk.model_validate(dict(r)) for r in rows]

    def get_chunks_by_ids(self, chunk_ids: list[str]) -> dict[str, DocumentChunk]:
        if not chunk_ids:
            return {}
        placeholders = ",".join("?" for _ in chunk_ids)
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT * FROM chunks WHERE chunk_id IN ({placeholders})", chunk_ids
            ).fetchall()
            return {r["chunk_id"]: DocumentChunk.model_validate(dict(r)) for r in rows}

    # ---------------- Conversations & Messages ----------------

    def create_conversation(self, title: str = "New Chat") -> dict[str, Any]:
        conv_id = f"conv_{uuid.uuid4().hex[:10]}"
        now = _utc_now()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO conversations (conversation_id, title, created_at_utc, updated_at_utc)
                VALUES (?, ?, ?, ?)
                """,
                (conv_id, title.strip() or "New Chat", now, now),
            )
        return {
            "conversation_id": conv_id,
            "title": title.strip() or "New Chat",
            "created_at_utc": now,
            "updated_at_utc": now,
            "message_count": 0,
        }

    def list_conversations(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT c.*, COUNT(m.message_id) AS message_count
                FROM conversations c
                LEFT JOIN messages m ON c.conversation_id = m.conversation_id
                GROUP BY c.conversation_id
                ORDER BY c.updated_at_utc DESC
                """
            ).fetchall()
            return [dict(r) for r in rows]

    def get_conversation(self, conversation_id: str) -> Optional[dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM conversations WHERE conversation_id = ?",
                (conversation_id,),
            ).fetchone()
            return dict(row) if row else None

    def rename_conversation(self, conversation_id: str, title: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                "UPDATE conversations SET title = ?, updated_at_utc = ? WHERE conversation_id = ?",
                (title.strip() or "New Chat", _utc_now(), conversation_id),
            )
            return cur.rowcount > 0

    def delete_conversation(self, conversation_id: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM conversations WHERE conversation_id = ?",
                (conversation_id,),
            )
            return cur.rowcount > 0

    def clear_conversation(self, conversation_id: str) -> int:
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM messages WHERE conversation_id = ?",
                (conversation_id,),
            )
            conn.execute(
                "UPDATE conversations SET updated_at_utc = ? WHERE conversation_id = ?",
                (_utc_now(), conversation_id),
            )
            return cur.rowcount

    def add_message(
        self,
        conversation_id: str,
        *,
        role: str,
        content: str,
        model_id: Optional[str] = None,
        quantization: Optional[str] = None,
        rag_enabled: bool = False,
        citations: Optional[list[dict]] = None,
        timings: Optional[dict] = None,
        resources: Optional[dict] = None,
        retrieval_ms: Optional[float] = None,
        end_to_end_ms: Optional[float] = None,
    ) -> dict[str, Any]:
        msg_id = f"msg_{uuid.uuid4().hex[:12]}"
        now = _utc_now()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO messages (
                    message_id, conversation_id, role, content, model_id, quantization,
                    rag_enabled, citations_json, timings_json, resources_json,
                    retrieval_ms, end_to_end_ms, created_at_utc
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    msg_id,
                    conversation_id,
                    role,
                    content,
                    model_id,
                    quantization,
                    1 if rag_enabled else 0,
                    json.dumps(citations, ensure_ascii=False) if citations is not None else None,
                    json.dumps(timings, ensure_ascii=False) if timings is not None else None,
                    json.dumps(resources, ensure_ascii=False) if resources is not None else None,
                    retrieval_ms,
                    end_to_end_ms,
                    now,
                ),
            )
            conn.execute(
                "UPDATE conversations SET updated_at_utc = ? WHERE conversation_id = ?",
                (now, conversation_id),
            )
        return {
            "message_id": msg_id,
            "conversation_id": conversation_id,
            "role": role,
            "content": content,
            "model_id": model_id,
            "quantization": quantization,
            "rag_enabled": rag_enabled,
            "citations": citations or [],
            "timings": timings,
            "resources": resources,
            "retrieval_ms": retrieval_ms,
            "end_to_end_ms": end_to_end_ms,
            "created_at_utc": now,
        }

    def list_messages(self, conversation_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM messages WHERE conversation_id = ? ORDER BY created_at_utc ASC",
                (conversation_id,),
            ).fetchall()
            result: list[dict[str, Any]] = []
            for r in rows:
                result.append(
                    {
                        "message_id": r["message_id"],
                        "conversation_id": r["conversation_id"],
                        "role": r["role"],
                        "content": r["content"],
                        "model_id": r["model_id"],
                        "quantization": r["quantization"],
                        "rag_enabled": bool(r["rag_enabled"]),
                        "citations": json.loads(r["citations_json"]) if r["citations_json"] else [],
                        "timings": json.loads(r["timings_json"]) if r["timings_json"] else None,
                        "resources": json.loads(r["resources_json"]) if r["resources_json"] else None,
                        "retrieval_ms": r["retrieval_ms"],
                        "end_to_end_ms": r["end_to_end_ms"],
                        "created_at_utc": r["created_at_utc"],
                    }
                )
            return result

    def delete_last_assistant_message(self, conversation_id: str) -> bool:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT message_id, role FROM messages
                WHERE conversation_id = ?
                ORDER BY created_at_utc DESC LIMIT 1
                """,
                (conversation_id,),
            ).fetchone()
            if row and row["role"] == "assistant":
                conn.execute("DELETE FROM messages WHERE message_id = ?", (row["message_id"],))
                return True
            return False

    # ---------------- App Settings ----------------

    def get_setting(self, key: str) -> Optional[Any]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT value_json FROM app_settings WHERE key = ?", (key,)
            ).fetchone()
            return json.loads(row["value_json"]) if row else None

    def set_setting(self, key: str, value: Any) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO app_settings (key, value_json, updated_at_utc)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    value_json = excluded.value_json,
                    updated_at_utc = excluded.updated_at_utc
                """,
                (key, json.dumps(value, ensure_ascii=False), _utc_now()),
            )
