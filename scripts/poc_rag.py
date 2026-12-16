"""Phase 2 Proof-of-Concept CLI: Local RAG ingestion + RAG-off vs RAG-on comparison."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "backend"))

from app.core.config import Settings
from app.database.sqlite_store import LocalMindDB
from app.schemas.inference import InferenceConfig
from app.schemas.rag import ChunkingConfig, RagConfig
from app.services.embeddings.embedder import LocalEmbeddingService
from app.services.inference.llama_cpp_server import LlamaCppServerProvider
from app.services.inference.registry import ModelRegistry
from app.services.monitoring.hardware import collect_hardware_profile
from app.services.retrieval.rag_service import DocumentIngestionService, RagQAService
from app.services.retrieval.vector_store import FaissVectorStore

DEFAULT_DEMO_QUESTIONS = [
    (
        "factual_pdf",
        "Berapa minimal SKS lulus dan nilai minimal mata kuliah Metodologi Penelitian untuk mendaftar Skripsi?",
    ),
    (
        "table_docx",
        "Berapa biaya herregistrasi bagi mahasiswa yang mengambil cuti akademik resmi?",
    ),
    (
        "unanswerable",
        "Berapa kuota penerima beasiswa KIP-Kuliah untuk jurusan Informatika tahun 2026?",
    ),
]


def main() -> int:
    settings = Settings.from_env()
    parser = argparse.ArgumentParser(description="LocalMind AI — Phase 2 Local RAG POC")
    parser.add_argument("--model", type=Path, required=True, help="Path to local .gguf model.")
    parser.add_argument(
        "--docs-dir",
        type=Path,
        default=REPO_ROOT / "data" / "sample_docs",
        help="Directory containing PDF/DOCX/TXT documents to ingest.",
    )
    parser.add_argument(
        "--work-dir",
        type=Path,
        default=REPO_ROOT / "data" / "phase2_poc",
        help="Isolated DB + FAISS index folder for this POC run.",
    )
    parser.add_argument("--top-k", type=int, default=settings.top_k)
    parser.add_argument("--chunk-size", type=int, default=settings.chunk_size)
    parser.add_argument("--chunk-overlap", type=int, default=settings.chunk_overlap)
    parser.add_argument("--threads", type=int, default=settings.default_threads)
    parser.add_argument("--gpu-layers", type=int, default=settings.default_gpu_layers)
    parser.add_argument("--max-tokens", type=int, default=256)
    parser.add_argument(
        "--save",
        type=Path,
        default=REPO_ROOT / "research" / "results" / "raw" / "poc_phase2_rag_comparison.json",
    )
    args = parser.parse_args()

    model_path = args.model if args.model.is_absolute() else (REPO_ROOT / args.model)
    docs_dir = args.docs_dir if args.docs_dir.is_absolute() else (REPO_ROOT / args.docs_dir)
    work_dir = args.work_dir if args.work_dir.is_absolute() else (REPO_ROOT / args.work_dir)

    if not settings.embedding_model_dir.is_dir():
        raise FileNotFoundError(
            f"Offline embedding model not found at {settings.embedding_model_dir}. "
            "Run scripts/download_embedding_model.py first."
        )

    print(f"[1/4] Loading offline embedding model from {settings.embedding_model_dir} ...")
    embedder = LocalEmbeddingService(
        settings.embedding_model_dir, device="cpu", local_files_only=True
    )
    embed_load_ms = embedder.preload()
    print(f"      Loaded embedding model ({embedder.dimension}-dim) in {embed_load_ms} ms")

    db = LocalMindDB(work_dir / "localmind_poc.db")
    vector_store = FaissVectorStore(work_dir / "indexes", dimension=embedder.dimension)
    ingestion = DocumentIngestionService(
        db=db,
        embedder=embedder,
        vector_store=vector_store,
        documents_dir=work_dir / "documents",
        chunking_config=ChunkingConfig(
            chunk_size=args.chunk_size, chunk_overlap=args.chunk_overlap
        ),
    )

    print(f"[2/4] Ingesting documents from {docs_dir} ...")
    ingested_summaries = []
    for doc_file in sorted(docs_dir.iterdir()):
        if doc_file.suffix.lower() not in {".pdf", ".docx", ".txt", ".md"}:
            continue
        res = ingestion.ingest_file(doc_file, source="Phase 2 Synthetic Fixture")
        ingested_summaries.append(res.model_dump())
        status = "DUPLICATE (skipped)" if res.duplicate else f"{res.document.chunk_count} chunks"
        print(
            f"      {doc_file.name}: {status} "
            f"(parse={res.parse_ms}ms, embed={res.embed_ms}ms, index={res.index_ms}ms)"
        )
    print(f"      Total FAISS vectors indexed: {vector_store.size}")

    registry = ModelRegistry(settings.models_dir / "registry.json")
    model_spec = registry.register_gguf(model_path, base_checkpoint="Qwen/Qwen3-1.7B")

    inf_cfg = InferenceConfig(
        ctx_size=settings.default_ctx_size,
        max_tokens=args.max_tokens,
        temperature=0.0,
        seed=42,
        threads=args.threads,
        gpu_layers=args.gpu_layers,
        disable_thinking=True,
    )
    rag_off_cfg = RagConfig(
        enabled=False,
        top_k=args.top_k,
        chunk_size=args.chunk_size,
        chunk_overlap=args.chunk_overlap,
        embedding_model=settings.embedding_model_id,
    )
    rag_on_cfg = rag_off_cfg.model_copy(update={"enabled": True})

    provider = LlamaCppServerProvider(
        binary_path=settings.llama_server_bin,
        host=settings.llama_host,
        port=settings.llama_port,
    )

    comparisons = []
    with provider:
        print(f"[3/4] Loading local LLM '{model_spec.model_id}' (CPU threads={inf_cfg.threads})...")
        load_ms = provider.load_model(model_spec, inf_cfg)
        print(f"      Loaded in {load_ms} ms (PID={provider.process_pid})")

        qa = RagQAService(provider, db, embedder, vector_store)
        # Warm-up generation
        qa.answer("Halo, jawab singkat: siap.", inf_cfg.model_copy(update={"max_tokens": 16}), rag_off_cfg, stream=False, monitor_resources=False)

        print("[4/4] Comparing RAG-Disabled vs. RAG-Enabled on sample Indonesian academic questions...")
        for q_tag, question in DEFAULT_DEMO_QUESTIONS:
            print(f"\n================ [{q_tag}] ================")
            print(f"Q: {question}")

            res_off = qa.answer(question, inf_cfg, rag_off_cfg, stream=True, monitor_resources=True)
            print(f"\n--- RAG OFF ({res_off.end_to_end_ms} ms | prompt={res_off.generation.timings.prompt_tokens} tok | gen={res_off.generation.timings.generation_tps} tok/s) ---")
            print(res_off.answer)

            res_on = qa.answer(question, inf_cfg, rag_on_cfg, stream=True, monitor_resources=True)
            ret_ms = res_on.retrieval.total_retrieval_ms if res_on.retrieval else 0.0
            print(
                f"\n--- RAG ON  ({res_on.end_to_end_ms} ms | retrieval={ret_ms} ms | "
                f"prompt={res_on.generation.timings.prompt_tokens} tok | gen={res_on.generation.timings.generation_tps} tok/s) ---"
            )
            print(res_on.answer)
            print("Citations:")
            for c in res_on.citations:
                loc = f"Hal. {c.page_number}" if c.page_number else (c.section_title or "-")
                print(f"  [Sumber {c.citation_index}] {c.document_title} ({loc}) | score={c.score:.4f}")

            comparisons.append(
                {
                    "tag": q_tag,
                    "question": question,
                    "rag_disabled": res_off.model_dump(),
                    "rag_enabled": res_on.model_dump(),
                }
            )

    out_path = args.save if args.save.is_absolute() else (REPO_ROOT / args.save)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "run_type": "phase2_rag_poc",
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "hardware": collect_hardware_profile(REPO_ROOT).model_dump(),
        "embedding_load_ms": embed_load_ms,
        "ingested_documents": ingested_summaries,
        "comparisons": comparisons,
    }
    out_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nSaved Phase 2 RAG POC output to: {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
