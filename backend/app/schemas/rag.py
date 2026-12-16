"""Pydantic schemas for documents, chunking, FAISS retrieval, citations, and RAG QA."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from pydantic import BaseModel, Field

from app.schemas.inference import GenerationResult


class ExtractedSection(BaseModel):
    """Single logical text block extracted from a document (page or heading section)."""

    text: str
    page_number: Optional[int] = None
    section_title: Optional[str] = None


class DocumentRecord(BaseModel):
    """Persisted metadata for an ingested local document."""

    document_id: str
    title: str
    filename: str
    file_path: str
    file_type: str
    sha256: str
    file_size_bytes: int
    page_count: int = 1
    char_count: int = 0
    chunk_count: int = 0
    source: str = ""
    version: str = ""
    publication_date: str = ""
    folder_id: Optional[str] = None
    file_mtime: Optional[float] = None
    source_mode: str = "imported"
    created_at_utc: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )


class LinkedFolderRecord(BaseModel):
    """Persisted authorization and sync metadata for a user-authorized local folder."""

    folder_id: str
    name: str
    root_path: str
    include_subfolders: bool = True
    auto_sync: bool = False
    paused: bool = False
    allowed_extensions: list[str] = Field(
        default_factory=lambda: [".pdf", ".docx", ".txt", ".md"]
    )
    max_file_size_mb: int = 50
    excluded_dirs: list[str] = Field(default_factory=list)
    excluded_patterns: list[str] = Field(default_factory=list)
    status: str = "idle"
    supported_files_count: int = 0
    indexed_files_count: int = 0
    last_scan_utc: Optional[str] = None
    last_error: Optional[str] = None
    created_at_utc: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )


class FolderSyncSummary(BaseModel):
    """Counts and status returned after scanning or incrementally syncing a folder."""

    folder: LinkedFolderRecord
    discovered_files: int = 0
    added_files: int = 0
    updated_files: int = 0
    removed_files: int = 0
    unchanged_files: int = 0
    skipped_files: int = 0
    failed_files: list[str] = Field(default_factory=list)
    elapsed_ms: float = 0.0


class DocumentChunk(BaseModel):
    """Indexed text chunk with traceable source metadata."""

    chunk_id: str
    document_id: str
    document_title: str
    chunk_index: int
    page_number: Optional[int] = None
    section_title: Optional[str] = None
    text: str
    char_count: int


class ChunkingConfig(BaseModel):
    """Controlled document chunking parameters."""

    chunk_size: int = Field(default=500, ge=100, le=4000)
    chunk_overlap: int = Field(default=80, ge=0, le=1000)


class RagConfig(BaseModel):
    """Controlled RAG pipeline parameters recorded in experiment metadata."""

    enabled: bool = True
    top_k: int = Field(default=4, ge=1, le=20)
    min_score: float = Field(default=0.0, ge=-1.0, le=1.0)
    chunk_size: int = Field(default=500, ge=100, le=4000)
    chunk_overlap: int = Field(default=80, ge=0, le=1000)
    embedding_model: str = "intfloat/multilingual-e5-small"


class RetrievedChunk(BaseModel):
    """A single passage returned by FAISS cosine similarity search."""

    chunk: DocumentChunk
    score: float
    rank: int


class RetrievalResult(BaseModel):
    """Output and latency breakdown of a single retrieval step."""

    query: str
    chunks: list[RetrievedChunk] = Field(default_factory=list)
    embedding_ms: float = 0.0
    search_ms: float = 0.0
    total_retrieval_ms: float = 0.0


class SourceCitation(BaseModel):
    """Traceable reference exposed to the user and evaluation scripts."""

    citation_index: int
    document_id: str
    document_title: str
    chunk_id: str
    page_number: Optional[int] = None
    section_title: Optional[str] = None
    score: float
    excerpt: str


class IngestionResult(BaseModel):
    """Summary returned after ingesting and indexing a document."""

    document: DocumentRecord
    duplicate: bool = False
    parse_ms: float = 0.0
    chunk_ms: float = 0.0
    embed_ms: float = 0.0
    index_ms: float = 0.0
    total_ms: float = 0.0


class QAResult(BaseModel):
    """Complete result of a RAG-enabled or RAG-disabled question-answering run."""

    question: str
    answer: str
    rag_enabled: bool
    citations: list[SourceCitation] = Field(default_factory=list)
    retrieval: Optional[RetrievalResult] = None
    generation: GenerationResult
    end_to_end_ms: float
