"""Phase 2 unit and integration tests for document parsing, chunking, SQLite, FAISS, and RAG QA."""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path
from typing import Optional

import docx
import numpy as np
import pymupdf
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.database.sqlite_store import LocalMindDB
from app.schemas.inference import (
    ChatMessage,
    GenerationResult,
    InferenceConfig,
    InferenceTimings,
    ModelSpec,
)
from app.schemas.rag import ChunkingConfig, ExtractedSection, RagConfig
from app.services.documents.chunker import TextChunker
from app.services.documents.parser import (
    DocumentParseError,
    parse_document,
    sanitize_filename,
)
from app.services.embeddings.embedder import BaseEmbeddingService
from app.services.inference.base import BaseInferenceProvider
from app.services.retrieval.prompt_builder import ABSTENTION_PHRASE, PromptManager
from app.services.retrieval.rag_service import DocumentIngestionService, RagQAService
from app.services.retrieval.vector_store import FaissVectorStore


class _DeterministicHashEmbedder(BaseEmbeddingService):
    """Fast bag-of-words hashed embedding double for isolated software unit tests."""

    def __init__(self, dim: int = 64) -> None:
        self._dim = dim

    @property
    def model_name(self) -> str:
        return "test-hash-embedder"

    @property
    def dimension(self) -> int:
        return self._dim

    def _encode_one(self, text: str) -> np.ndarray:
        vec = np.zeros(self._dim, dtype=np.float32)
        for token in text.lower().split():
            cleaned = "".join(ch for ch in token if ch.isalnum())
            if not cleaned:
                continue
            idx = int(hashlib.md5(cleaned.encode("utf-8")).hexdigest(), 16) % self._dim
            vec[idx] += 1.0
        norm = float(np.linalg.norm(vec))
        return vec / norm if norm > 0 else vec

    def embed_passages(self, texts: list[str]) -> tuple[np.ndarray, float]:
        if not texts:
            return np.zeros((0, self._dim), dtype=np.float32), 0.0
        arr = np.vstack([self._encode_one(t) for t in texts]).astype(np.float32)
        return arr, 1.0

    def embed_query(self, query: str) -> tuple[np.ndarray, float]:
        return self._encode_one(query).reshape(1, -1).astype(np.float32), 0.5


class _StubProvider(BaseInferenceProvider):
    """Captures prompts sent by RagQAService for verifying RAG-off vs RAG-on wiring."""

    def __init__(self) -> None:
        self.last_messages: list[ChatMessage] = []

    @property
    def engine_name(self) -> str:
        return "stub-provider"

    @property
    def is_loaded(self) -> bool:
        return True

    @property
    def active_model(self) -> Optional[ModelSpec]:
        return None

    @property
    def process_pid(self) -> Optional[int]:
        return None

    def get_engine_version(self) -> Optional[str]:
        return "test"

    def load_model(self, model: ModelSpec, config: InferenceConfig) -> float:
        return 1.0

    def unload_model(self) -> None:
        return None

    def generate(
        self,
        messages: list[ChatMessage],
        config: InferenceConfig,
        *,
        stream: bool = True,
        on_token=None,
        monitor_resources: bool = True,
    ) -> GenerationResult:
        self.last_messages = messages
        return GenerationResult(
            text="Jawaban uji [Sumber 1].",
            finish_reason="stop",
            model_id="stub",
            quantization="Q4_K_M",
            engine_name=self.engine_name,
            config=config,
            timings=InferenceTimings(total_ms=10.0, prompt_tokens=20, completion_tokens=5),
        )


def test_filename_sanitization_prevents_path_traversal() -> None:
    assert sanitize_filename("../../etc/passwd") == "passwd"
    assert sanitize_filename(r"..\secret\doc (final)!.pdf") == "doc _final_.pdf"
    with pytest.raises(DocumentParseError):
        sanitize_filename("...")


def test_parse_pdf_docx_txt_and_reject_malformed(tmp_path: Path) -> None:
    # PDF with 2 pages
    pdf_path = tmp_path / "regulasi.pdf"
    pdf = pymupdf.open()
    for page_no, body in [(1, "Beban studi sarjana minimal 144 SKS."), (2, "IPK lulus minimal 2,75.")]:
        page = pdf.new_page()
        page.insert_textbox(pymupdf.Rect(50, 50, 500, 700), body, fontsize=11)
    pdf.save(str(pdf_path))
    pdf.close()

    pdf_sections, pdf_pages = parse_document(pdf_path)
    assert pdf_pages == 2
    assert len(pdf_sections) == 2
    assert pdf_sections[0].page_number == 1 and "144 SKS" in pdf_sections[0].text
    assert pdf_sections[1].page_number == 2 and "2,75" in pdf_sections[1].text

    # DOCX with heading + paragraph + table
    docx_path = tmp_path / "cuti.docx"
    d = docx.Document()
    d.add_heading("Cuti Akademik", level=1)
    d.add_paragraph("Pengajuan cuti maksimal 14 hari sebelum kuliah.")
    tbl = d.add_table(rows=2, cols=2)
    tbl.rows[0].cells[0].text = "Status"
    tbl.rows[0].cells[1].text = "Biaya"
    tbl.rows[1].cells[0].text = "Cuti Resmi"
    tbl.rows[1].cells[1].text = "Rp 250.000"
    d.save(str(docx_path))

    docx_sections, _ = parse_document(docx_path)
    assert len(docx_sections) == 1
    assert docx_sections[0].section_title == "Cuti Akademik"
    assert "Rp 250.000" in docx_sections[0].text

    # TXT / Markdown with heading
    txt_path = tmp_path / "sidang.txt"
    txt_path.write_text("# Sidang\nSkor TOEFL minimal 475.\n", encoding="utf-8")
    txt_sections, _ = parse_document(txt_path)
    assert txt_sections[0].section_title == "Sidang"
    assert "475" in txt_sections[0].text

    # Unsupported & malformed files
    bad_ext = tmp_path / "virus.exe"
    bad_ext.write_bytes(b"MZ")
    with pytest.raises(DocumentParseError, match="Unsupported"):
        parse_document(bad_ext)

    corrupt_pdf = tmp_path / "corrupt.pdf"
    corrupt_pdf.write_bytes(b"not a real pdf")
    with pytest.raises(DocumentParseError):
        parse_document(corrupt_pdf)


def test_chunker_preserves_metadata_and_respects_overlap() -> None:
    long_text = " ".join([f"Kalimat akademik nomor {i} membahas aturan kampus." for i in range(40)])
    chunker = TextChunker(ChunkingConfig(chunk_size=220, chunk_overlap=40))
    chunks = chunker.chunk_sections(
        "doc_1", "Peraturan", [ExtractedSection(text=long_text, page_number=3)]
    )
    assert len(chunks) >= 3
    assert all(c.page_number == 3 for c in chunks)
    assert all(c.document_id == "doc_1" for c in chunks)
    # Overlap means chunks after the first share tail words with the preceding chunk
    tail_word = chunks[0].text.split()[-1]
    assert tail_word in chunks[1].text


def test_ingestion_dedup_faiss_persistence_and_delete_rebuild(tmp_path: Path) -> None:
    doc1 = tmp_path / "skripsi.txt"
    doc1.write_text(
        "# Skripsi\nSyarat mendaftar skripsi adalah minimal 110 SKS dan lulus Metodologi Penelitian.",
        encoding="utf-8",
    )
    doc2 = tmp_path / "cuti.txt"
    doc2.write_text(
        "# Cuti\nBiaya administrasi cuti akademik resmi sebesar Rp 250.000 per semester.",
        encoding="utf-8",
    )

    embedder = _DeterministicHashEmbedder(dim=64)
    db = LocalMindDB(tmp_path / "db" / "localmind.db")
    vs = FaissVectorStore(tmp_path / "indexes", dimension=embedder.dimension)
    ing = DocumentIngestionService(db, embedder, vs, tmp_path / "stored_docs")

    r1 = ing.ingest_file(doc1)
    assert r1.duplicate is False
    assert r1.document.chunk_count >= 1

    # Re-ingesting identical file triggers duplicate detection without adding vectors
    r1_dup = ing.ingest_file(doc1)
    assert r1_dup.duplicate is True
    count_after_doc1 = vs.size

    r2 = ing.ingest_file(doc2)
    assert r2.duplicate is False
    assert vs.size > count_after_doc1

    # Reload FAISS from disk to verify persistence across restarts
    vs_reloaded = FaissVectorStore(tmp_path / "indexes", dimension=embedder.dimension)
    assert vs_reloaded.size == vs.size

    # Delete doc2 and confirm FAISS index is cleanly rebuilt with zero ghost chunks
    assert ing.delete_document(r2.document.document_id) is True
    assert vs.size == count_after_doc1
    remaining_doc_ids = {c.document_id for c in db.list_all_chunks()}
    assert remaining_doc_ids == {r1.document.document_id}


def test_rag_qa_service_switches_cleanly_between_rag_off_and_rag_on(tmp_path: Path) -> None:
    doc = tmp_path / "syarat.txt"
    doc.write_text(
        "# Syarat Wisuda\nBatas plagiarisme turnitin maksimal adalah 20 persen.",
        encoding="utf-8",
    )

    embedder = _DeterministicHashEmbedder(dim=64)
    db = LocalMindDB(tmp_path / "db" / "localmind.db")
    vs = FaissVectorStore(tmp_path / "indexes", dimension=embedder.dimension)
    DocumentIngestionService(db, embedder, vs, tmp_path / "docs").ingest_file(doc)

    provider = _StubProvider()
    qa = RagQAService(provider, db, embedder, vs, PromptManager())
    inf_cfg = InferenceConfig()

    # RAG Disabled must bypass retrieval completely
    res_off = qa.answer("Berapa batas plagiarisme?", inf_cfg, RagConfig(enabled=False), monitor_resources=False)
    assert res_off.rag_enabled is False
    assert res_off.retrieval is None
    assert res_off.citations == []
    assert "<DOKUMEN_REFERENSI>" not in provider.last_messages[-1].content

    # RAG Enabled must inject untrusted reference block, abstention rule, and traceable citations
    res_on = qa.answer("Berapa batas plagiarisme?", inf_cfg, RagConfig(enabled=True, top_k=2), monitor_resources=False)
    assert res_on.rag_enabled is True
    assert res_on.retrieval is not None and len(res_on.citations) >= 1
    assert "<DOKUMEN_REFERENSI>" in provider.last_messages[-1].content
    assert ABSTENTION_PHRASE in provider.last_messages[0].content
    assert res_on.citations[0].document_title == "syarat"
