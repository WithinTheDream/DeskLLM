"""Reproducible CLI factorial benchmark orchestrator (E01-E08)."""

from __future__ import annotations

import argparse
import json
import random
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "backend"))
sys.path.insert(0, str(REPO_ROOT))

from app.core.config import Settings
from app.schemas.experiment import ExperimentSpec
from app.schemas.rag import ChunkingConfig
from app.services.inference.llama_cpp_server import LlamaCppServerProvider
from app.services.monitoring.hardware import collect_hardware_profile
from app.services.retrieval.prompt_builder import BASE_SYSTEM_PROMPT, RAG_SYSTEM_PROMPT
from research.analysis.analyze_results import analyze_experiment
from research.evaluation.dataset import load_dataset


def _prepare_shared_rag_index(spec: ExperimentSpec, rag_index_dir: Path) -> dict:
    """Build one deterministic SQLite + FAISS index shared across all RAG-enabled cells."""
    settings = Settings.from_env()
    from app.database.sqlite_store import LocalMindDB
    from app.services.embeddings.embedder import LocalEmbeddingService
    from app.services.retrieval.rag_service import DocumentIngestionService
    from app.services.retrieval.vector_store import FaissVectorStore

    corpus_dir = Path(spec.corpus_dir)
    if not corpus_dir.is_absolute():
        corpus_dir = REPO_ROOT / corpus_dir
    if not corpus_dir.is_dir():
        raise FileNotFoundError(f"Corpus directory not found: {corpus_dir}")

    embedder = LocalEmbeddingService(
        settings.embedding_model_dir, device="cpu", local_files_only=True
    )
    embed_load_ms = embedder.preload()

    db = LocalMindDB(rag_index_dir / "corpus.db")
    vs = FaissVectorStore(rag_index_dir / "indexes", dimension=embedder.dimension)
    ingestion = DocumentIngestionService(
        db=db,
        embedder=embedder,
        vector_store=vs,
        documents_dir=rag_index_dir / "documents",
        chunking_config=ChunkingConfig(
            chunk_size=spec.rag_config.chunk_size,
            chunk_overlap=spec.rag_config.chunk_overlap,
        ),
    )

    ingested = []
    for file_path in sorted(corpus_dir.iterdir()):
        if file_path.suffix.lower() not in {".pdf", ".docx", ".txt", ".md"}:
            continue
        res = ingestion.ingest_file(file_path, source=str(corpus_dir.name))
        ingested.append(res.model_dump())

    return {
        "embedding_model": spec.rag_config.embedding_model,
        "embedding_dim": embedder.dimension,
        "embedding_load_ms": embed_load_ms,
        "total_vectors": vs.size,
        "documents": ingested,
    }


def run_benchmark(
    spec_path: Path,
    *,
    experiment_id: Optional[str] = None,
    resume_id: Optional[str] = None,
    only_configs: Optional[list[str]] = None,
    split_override: Optional[str] = None,
    limit_override: Optional[int] = None,
    repetitions_override: Optional[int] = None,
    shuffle_override: Optional[bool] = None,
) -> Path:
    settings = Settings.from_env()
    spec = ExperimentSpec.model_validate_json(spec_path.read_text(encoding="utf-8"))

    updates: dict = {}
    if split_override is not None:
        updates["split"] = split_override
    if limit_override is not None:
        updates["limit"] = limit_override
    if repetitions_override is not None:
        updates["repetitions"] = repetitions_override
    if shuffle_override is not None:
        updates["shuffle_configs"] = shuffle_override
    if only_configs:
        wanted = {c.strip().upper() for c in only_configs}
        updates["cells"] = [c for c in spec.cells if c.config_id.upper() in wanted]
    if updates:
        spec = spec.model_copy(update=updates)

    if not spec.cells:
        raise ValueError("No experimental configurations selected to run.")

    exp_id = resume_id or experiment_id or (
        f"{spec.experiment_name}_{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}"
    )
    raw_dir = settings.research_dir / "results" / "raw" / exp_id
    processed_dir = settings.research_dir / "results" / "processed" / exp_id
    rag_index_dir = raw_dir / "rag_index"
    raw_dir.mkdir(parents=True, exist_ok=True)

    dataset_path = Path(spec.dataset_path)
    if not dataset_path.is_absolute():
        dataset_path = REPO_ROOT / dataset_path
    dataset = load_dataset(dataset_path, split=spec.split, limit=spec.limit)

    execution_cells = list(spec.cells)
    if spec.shuffle_configs:
        rng = random.Random(spec.order_seed)
        rng.shuffle(execution_cells)

    # Build shared FAISS index once if any cell uses RAG (in a clean setup step before workers)
    rag_index_info = None
    if any(c.rag_enabled for c in execution_cells):
        print(f"[Setup] Preparing deterministic shared FAISS index in {rag_index_dir} ...")
        rag_index_info = _prepare_shared_rag_index(spec, rag_index_dir)
        print(f"        Indexed {rag_index_info['total_vectors']} chunks across {len(rag_index_info['documents'])} documents.")

    resolved_spec_path = raw_dir / "spec.json"
    resolved_spec_path.write_text(spec.model_dump_json(indent=2), encoding="utf-8")

    # Save complete reproducibility manifest
    provider_probe = LlamaCppServerProvider(binary_path=settings.llama_server_bin)
    manifest = {
        "experiment_id": exp_id,
        "resumed": bool(resume_id),
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "hardware": collect_hardware_profile(REPO_ROOT).model_dump(),
        "engine_name": provider_probe.engine_name,
        "engine_version": provider_probe.get_engine_version(),
        "dataset": {
            "dataset_id": dataset.dataset_id,
            "sha256": dataset.sha256,
            "source_path": dataset.source_path,
            "split": spec.split,
            "question_count": len(dataset.questions),
        },
        "prompts": {
            "rag_disabled_system": BASE_SYSTEM_PROMPT,
            "rag_enabled_system": RAG_SYSTEM_PROMPT,
        },
        "rag_index": rag_index_info,
        "execution_order": [c.config_id for c in execution_cells],
        "spec": spec.model_dump(),
    }
    (raw_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    print(
        f"\n=== Starting Experiment '{exp_id}' ===\n"
        f"Configs ({len(execution_cells)}): {[c.config_id for c in execution_cells]}\n"
        f"Questions: {len(dataset.questions)} (split={spec.split}) | Repetitions: {spec.repetitions} | Warmup: {spec.warmup_runs}\n"
    )

    worker_script = REPO_ROOT / "research" / "benchmark" / "worker.py"
    for idx, cell in enumerate(execution_cells, start=1):
        print(
            f"\n--- [{idx}/{len(execution_cells)}] Launching isolated worker for "
            f"{cell.config_id} ({cell.quantization}, RAG={'ON' if cell.rag_enabled else 'OFF'}) ---",
            flush=True,
        )
        cmd = [
            sys.executable,
            str(worker_script),
            "--experiment-id",
            exp_id,
            "--spec-file",
            str(resolved_spec_path),
            "--config-id",
            cell.config_id,
            "--raw-dir",
            str(raw_dir),
            "--rag-index-dir",
            str(rag_index_dir),
        ]
        completed = subprocess.run(cmd, check=False)
        if completed.returncode != 0:
            print(
                f"[{cell.config_id}] Worker exited with code {completed.returncode} "
                "(failure logged to failures.jsonl; continuing remaining configs).",
                flush=True,
            )

    print(f"\n=== Analyzing results for '{exp_id}' ===")
    analyze_experiment(raw_dir=raw_dir, processed_dir=processed_dir)
    print(f"Raw outputs      : {raw_dir}")
    print(f"Processed outputs: {processed_dir}")
    return processed_dir


def main() -> int:
    parser = argparse.ArgumentParser(description="LocalMind AI — Reproducible CLI Benchmark Runner")
    parser.add_argument(
        "--config",
        type=Path,
        default=REPO_ROOT / "research" / "configs" / "pilot_qwen3_1.7b.json",
        help="Path to experiment JSON spec.",
    )
    parser.add_argument("--experiment-id", type=str, default=None)
    parser.add_argument(
        "--resume",
        type=str,
        default=None,
        help="Resume an interrupted experiment by existing experiment_id.",
    )
    parser.add_argument(
        "--configs",
        type=str,
        default=None,
        help="Comma-separated subset of config IDs (e.g., E07,E08).",
    )
    parser.add_argument("--split", choices=["dev", "held_out", "all"], default=None)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--repetitions", type=int, default=None)
    parser.add_argument("--shuffle-configs", action="store_true", default=None)
    args = parser.parse_args()

    only_list = [c.strip() for c in args.configs.split(",") if c.strip()] if args.configs else None
    run_benchmark(
        args.config,
        experiment_id=args.experiment_id,
        resume_id=args.resume,
        only_configs=only_list,
        split_override=args.split,
        limit_override=args.limit,
        repetitions_override=args.repetitions,
        shuffle_override=args.shuffle_configs,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
