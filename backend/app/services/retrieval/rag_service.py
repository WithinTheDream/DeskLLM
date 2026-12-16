"""Document ingestion and RAG-enabled / RAG-disabled QA orchestration."""

from __future__ import annotations

import shutil
import time
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Optional

from app.database.sqlite_store import LocalMindDB
from app.schemas.inference import InferenceConfig
from app.schemas.rag import (
    ChunkingConfig,
    DocumentRecord,
    IngestionResult,
    QAResult,
    RagConfig,
    RetrievalResult,
    RetrievedChunk,
)
from app.services.documents.chunker import TextChunker
from app.services.documents.parser import parse_document, sanitize_filename
from app.services.embeddings.embedder import BaseEmbeddingService
from app.services.inference.base import BaseInferenceProvider
from app.services.inference.registry import compute_sha256
from app.services.retrieval.prompt_builder import PromptManager
from app.services.retrieval.vector_store import FaissVectorStore


class DocumentIngestionService:
    """Handles document ingestion, deduplication, indexing, deletion, and re-indexing."""

    def __init__(
        self,
        db: LocalMindDB,
        embedder: BaseEmbeddingService,
        vector_store: FaissVectorStore,
        documents_dir: Path,
        chunking_config: Optional[ChunkingConfig] = None,
    ) -> None:
        self.db = db
        self.embedder = embedder
        self.vector_store = vector_store
        self.documents_dir = documents_dir
        self.documents_dir.mkdir(parents=True, exist_ok=True)
        self.chunking_config = chunking_config or ChunkingConfig()
        self.chunker = TextChunker(self.chunking_config)

    def ingest_file(
        self,
        source_path: Path,
        *,
        title: Optional[str] = None,
        source: str = "",
        version: str = "",
        publication_date: str = "",
        copy_to_store: bool = True,
    ) -> IngestionResult:
        """Validate, deduplicate, parse, chunk, embed, and index a local document."""
        t_total = time.perf_counter()
        resolved = source_path.resolve()
        safe_name = sanitize_filename(resolved.name)

        # Parse first so invalid/corrupted files fail before copying or DB writes.
        t0 = time.perf_counter()
        sections, page_count = parse_document(resolved)
        parse_ms = round((time.perf_counter() - t0) * 1000.0, 2)

        file_hash = compute_sha256(resolved)
        existing = self.db.get_document_by_sha256(file_hash)
        if existing is not None:
            return IngestionResult(
                document=existing,
                duplicate=True,
                parse_ms=parse_ms,
                total_ms=round((time.perf_counter() - t_total) * 1000.0, 2),
            )

        doc_id = f"doc_{uuid.uuid4().hex[:10]}"
        stored_path = resolved
        if copy_to_store:
            stored_path = (self.documents_dir / f"{doc_id}_{safe_name}").resolve()
            shutil.copy2(resolved, stored_path)

        doc_title = title or resolved.stem.replace("_", " ").strip()
        t_chunk = time.perf_counter()
        chunks = self.chunker.chunk_sections(doc_id, doc_title, sections)
        chunk_ms = round((time.perf_counter() - t_chunk) * 1000.0, 2)

        embeddings, embed_ms = self.embedder.embed_passages([c.text for c in chunks])
        index_ms = self.vector_store.add([c.chunk_id for c in chunks], embeddings)

        record = DocumentRecord(
            document_id=doc_id,
            title=doc_title,
            filename=safe_name,
            file_path=str(stored_path),
            file_type=resolved.suffix.lower().lstrip("."),
            sha256=file_hash,
            file_size_bytes=resolved.stat().st_size,
            page_count=page_count,
            char_count=sum(len(s.text) for s in sections),
            chunk_count=len(chunks),
            source=source,
            version=version,
            publication_date=publication_date,
        )
        self.db.save_document_and_chunks(record, chunks)

        return IngestionResult(
            document=record,
            duplicate=False,
            parse_ms=parse_ms,
            chunk_ms=chunk_ms,
            embed_ms=embed_ms,
            index_ms=index_ms,
            total_ms=round((time.perf_counter() - t_total) * 1000.0, 2),
        )

    def delete_document(self, document_id: str, *, remove_stored_file: bool = True) -> bool:
        """Delete a document + its chunks and rebuild FAISS so no ghost vectors remain."""
        record = self.db.get_document(document_id)
        if record is None:
            return False

        deleted = self.db.delete_document(document_id)
        if not deleted:
            return False

        if remove_stored_file:
            stored = Path(record.file_path)
            try:
                if stored.is_file() and stored.resolve().parent == self.documents_dir.resolve():
                    stored.unlink()
            except OSError:
                pass

        self.rebuild_index()
        return True

    def rebuild_index(self) -> tuple[int, float]:
        """Re-embed all active chunks from SQLite and rebuild the persistent FAISS index."""
        chunks = self.db.list_all_chunks()
        if not chunks:
            ms = self.vector_store.rebuild([], None)
            return 0, ms
        embeddings, embed_ms = self.embedder.embed_passages([c.text for c in chunks])
        idx_ms = self.vector_store.rebuild([c.chunk_id for c in chunks], embeddings)
        return len(chunks), round(embed_ms + idx_ms, 2)


class RagQAService:
    """Shared QA orchestrator used identically in Assistant Mode and Research Mode."""

    def __init__(
        self,
        provider: BaseInferenceProvider,
        db: LocalMindDB,
        embedder: BaseEmbeddingService,
        vector_store: FaissVectorStore,
        prompt_manager: Optional[PromptManager] = None,
    ) -> None:
        self.provider = provider
        self.db = db
        self.embedder = embedder
        self.vector_store = vector_store
        self.prompt_manager = prompt_manager or PromptManager()

    def retrieve(
        self,
        question: str,
        *,
        top_k: int = 4,
        min_score: float = 0.0,
        allowed_document_ids: Optional[set[str]] = None,
    ) -> RetrievalResult:
        """Embed the query and search FAISS for top-k supporting chunks (optionally scoped to allowed docs)."""
        if allowed_document_ids is not None and len(allowed_document_ids) == 0:
            return RetrievalResult(query=question, chunks=[], embedding_ms=0.0, search_ms=0.0, total_retrieval_ms=0.0)

        query_vec, embed_ms = self.embedder.embed_query(question)
        # When filtering to a subset of documents/folders, over-fetch from FAISS so we still return exact top_k matches.
        fetch_k = self.vector_store.size if allowed_document_ids is not None else top_k
        matches, search_ms = self.vector_store.search(
            query_vec, top_k=fetch_k, min_score=min_score
        )
        chunk_map = self.db.get_chunks_by_ids([cid for cid, _ in matches])
        retrieved: list[RetrievedChunk] = []
        for cid, score in matches:
            chunk = chunk_map.get(cid)
            if chunk is None:
                continue
            if allowed_document_ids is not None and chunk.document_id not in allowed_document_ids:
                continue
            retrieved.append(RetrievedChunk(chunk=chunk, score=score, rank=len(retrieved) + 1))
            if len(retrieved) >= top_k:
                break

        return RetrievalResult(
            query=question,
            chunks=retrieved,
            embedding_ms=embed_ms,
            search_ms=search_ms,
            total_retrieval_ms=round(embed_ms + search_ms, 2),
        )

    def answer(
        self,
        question: str,
        inference_config: InferenceConfig,
        rag_config: RagConfig,
        *,
        stream: bool = True,
        on_token: Optional[Callable[[str], None]] = None,
        monitor_resources: bool = True,
    ) -> QAResult:
        """Answer a question with RAG either enabled or cleanly bypassed."""
        t0 = time.perf_counter()
        retrieval_result: Optional[RetrievalResult] = None
        citations = []

        if rag_config.enabled:
            retrieval_result = self.retrieve(
                question, top_k=rag_config.top_k, min_score=rag_config.min_score
            )
            citations = self.prompt_manager.build_citations(retrieval_result.chunks)
            messages = self.prompt_manager.build_rag_messages(
                question, retrieval_result.chunks
            )
        else:
            messages = self.prompt_manager.build_direct_messages(question)

        gen_result = self.provider.generate(
            messages,
            inference_config,
            stream=stream,
            on_token=on_token,
            monitor_resources=monitor_resources,
        )
        end_to_end_ms = round((time.perf_counter() - t0) * 1000.0, 2)

        return QAResult(
            question=question,
            answer=gen_result.text,
            rag_enabled=rag_config.enabled,
            citations=citations,
            retrieval=retrieval_result,
            generation=gen_result,
            end_to_end_ms=end_to_end_ms,
        )
