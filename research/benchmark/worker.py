"""Isolated single-configuration benchmark worker.

Runs exactly one factorial cell (e.g., E01..E08) in a dedicated Python process so that
RAG-disabled configurations never load PyTorch/SentenceTransformers/FAISS into memory.
This guarantees uncontaminated process-level RAM measurements for RQ1 and RQ3.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "backend"))
sys.path.insert(0, str(REPO_ROOT))

from app.core.config import Settings
from app.schemas.experiment import (
    BenchmarkFailureRecord,
    BenchmarkRunRecord,
    ExperimentCell,
    ExperimentSpec,
)
from app.services.inference.llama_cpp_server import LlamaCppServerProvider
from app.services.inference.registry import ModelRegistry
from app.services.retrieval.prompt_builder import PromptManager
from research.evaluation.dataset import load_dataset
from research.evaluation.metrics import evaluate_single_run


def _append_jsonl(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(payload, ensure_ascii=False) + "\n")
        handle.flush()


def _load_completed_keys(runs_path: Path, config_id: str) -> set[tuple[int, str]]:
    completed: set[tuple[int, str]] = set()
    if not runs_path.is_file():
        return completed
    for line in runs_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        rec = json.loads(line)
        if rec.get("config_id") == config_id and not rec.get("is_warmup", False):
            completed.add((int(rec["rep_index"]), str(rec["question_id"])))
    return completed


def run_cell_worker(
    *,
    experiment_id: str,
    spec: ExperimentSpec,
    cell: ExperimentCell,
    raw_dir: Path,
    rag_index_dir: Path,
) -> int:
    settings = Settings.from_env()
    runs_path = raw_dir / "runs.jsonl"
    failures_path = raw_dir / "failures.jsonl"

    dataset_path = Path(spec.dataset_path)
    if not dataset_path.is_absolute():
        dataset_path = REPO_ROOT / dataset_path
    dataset = load_dataset(dataset_path, split=spec.split, limit=spec.limit)

    completed_keys = _load_completed_keys(runs_path, cell.config_id)
    total_expected = spec.repetitions * len(dataset.questions)
    if len(completed_keys) >= total_expected:
        print(f"[{cell.config_id}] Already complete ({len(completed_keys)}/{total_expected}). Skipping.")
        return 0

    model_path = Path(cell.model_path)
    if not model_path.is_absolute():
        model_path = REPO_ROOT / model_path

    if not model_path.is_file():
        fail = BenchmarkFailureRecord(
            experiment_id=experiment_id,
            config_id=cell.config_id,
            quantization=cell.quantization,
            rag_enabled=cell.rag_enabled,
            stage="model_check",
            error_type="FileNotFoundError",
            error_message=f"Model file missing: {model_path}",
        )
        _append_jsonl(failures_path, fail.model_dump())
        print(f"[{cell.config_id}] FAILED: {fail.error_message}")
        return 1

    registry = ModelRegistry(settings.models_dir / "registry.json")
    model_spec = registry.register_gguf(
        model_path,
        base_checkpoint=spec.base_checkpoint,
        quantization=cell.quantization,
    )

    # Lazy-import RAG dependencies ONLY when RAG is enabled so RAG-OFF RAM stays clean (~40 MB).
    embedder = None
    db = None
    vector_store = None
    prompt_manager = PromptManager()
    if cell.rag_enabled:
        from app.database.sqlite_store import LocalMindDB
        from app.services.embeddings.embedder import LocalEmbeddingService
        from app.services.retrieval.vector_store import FaissVectorStore

        embedder = LocalEmbeddingService(
            settings.embedding_model_dir,
            device="cpu",
            local_files_only=True,
        )
        embed_load_ms = embedder.preload()
        db = LocalMindDB(rag_index_dir / "corpus.db")
        vector_store = FaissVectorStore(rag_index_dir / "indexes", dimension=embedder.dimension)
        print(
            f"[{cell.config_id}] RAG enabled: loaded offline embedder ({embed_load_ms} ms) "
            f"& FAISS index ({vector_store.size} vectors)"
        )
    else:
        print(f"[{cell.config_id}] RAG disabled: running isolated without embedding/FAISS imports")

    provider = LlamaCppServerProvider(
        binary_path=settings.llama_server_bin,
        host=settings.llama_host,
        port=settings.llama_port,
    )

    try:
        load_ms = provider.load_model(model_spec, spec.inference_config)
        print(
            f"[{cell.config_id}] Loaded {model_spec.model_id} ({cell.quantization}) "
            f"in {load_ms} ms (PID={provider.process_pid})"
        )
    except Exception as exc:
        fail = BenchmarkFailureRecord(
            experiment_id=experiment_id,
            config_id=cell.config_id,
            quantization=cell.quantization,
            rag_enabled=cell.rag_enabled,
            stage="model_load",
            error_type=type(exc).__name__,
            error_message=str(exc),
        )
        _append_jsonl(failures_path, fail.model_dump())
        print(f"[{cell.config_id}] LOAD FAILED: {exc}")
        provider.unload_model()
        return 1

    try:
        # Warm-up runs (tagged is_warmup=True so steady-state metrics exclude cold-start effects)
        for w_idx in range(spec.warmup_runs):
            warmup_q = dataset.questions[0]
            t0 = time.perf_counter()
            warmup_cfg = spec.inference_config.model_copy(
                update={"max_tokens": min(32, spec.inference_config.max_tokens)}
            )
            messages = prompt_manager.build_direct_messages(warmup_q.question)
            gen = provider.generate(messages, warmup_cfg, stream=True, monitor_resources=True)
            e2e_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            warmup_rec = BenchmarkRunRecord(
                experiment_id=experiment_id,
                config_id=cell.config_id,
                quantization=cell.quantization,
                rag_enabled=cell.rag_enabled,
                model_id=model_spec.model_id,
                model_sha256=model_spec.sha256,
                model_file_size_bytes=model_spec.file_size_bytes,
                rep_index=w_idx,
                is_warmup=True,
                question_id=warmup_q.question_id,
                question_category=warmup_q.category,
                answerable=warmup_q.answerable,
                split=warmup_q.split,
                question=warmup_q.question,
                reference_answer=warmup_q.reference_answer,
                generated_answer=gen.text,
                finish_reason=gen.finish_reason,
                timings=gen.timings,
                end_to_end_ms=e2e_ms,
                resources=gen.resources,
                metrics=evaluate_single_run(warmup_q, gen.text, rag_enabled=False),
            )
            _append_jsonl(runs_path, warmup_rec.model_dump())

        # Steady-state measured repetitions
        for rep in range(1, spec.repetitions + 1):
            for q_idx, question in enumerate(dataset.questions, start=1):
                if (rep, question.question_id) in completed_keys:
                    continue

                try:
                    t0 = time.perf_counter()
                    retrieved_chunks = []
                    citations = []
                    emb_ms = 0.0
                    search_ms = 0.0
                    ret_ms = 0.0

                    if cell.rag_enabled:
                        assert embedder is not None and db is not None and vector_store is not None
                        from app.schemas.rag import RetrievedChunk

                        q_vec, emb_ms = embedder.embed_query(question.question)
                        matches, search_ms = vector_store.search(
                            q_vec,
                            top_k=spec.rag_config.top_k,
                            min_score=spec.rag_config.min_score,
                        )
                        ret_ms = round(emb_ms + search_ms, 2)
                        chunk_map = db.get_chunks_by_ids([cid for cid, _ in matches])
                        for rank, (cid, score) in enumerate(matches, start=1):
                            c = chunk_map.get(cid)
                            if c is not None:
                                retrieved_chunks.append(
                                    RetrievedChunk(chunk=c, score=score, rank=rank)
                                )
                        citations = prompt_manager.build_citations(retrieved_chunks)
                        messages = prompt_manager.build_rag_messages(
                            question.question, retrieved_chunks
                        )
                    else:
                        messages = prompt_manager.build_direct_messages(question.question)

                    gen = provider.generate(
                        messages,
                        spec.inference_config,
                        stream=True,
                        monitor_resources=True,
                    )
                    e2e_ms = round((time.perf_counter() - t0) * 1000.0, 2)
                    metrics = evaluate_single_run(
                        question,
                        gen.text,
                        rag_enabled=cell.rag_enabled,
                        retrieved=retrieved_chunks,
                    )

                    record = BenchmarkRunRecord(
                        experiment_id=experiment_id,
                        config_id=cell.config_id,
                        quantization=cell.quantization,
                        rag_enabled=cell.rag_enabled,
                        model_id=model_spec.model_id,
                        model_sha256=model_spec.sha256,
                        model_file_size_bytes=model_spec.file_size_bytes,
                        rep_index=rep,
                        is_warmup=False,
                        question_id=question.question_id,
                        question_category=question.category,
                        answerable=question.answerable,
                        split=question.split,
                        question=question.question,
                        reference_answer=question.reference_answer,
                        generated_answer=gen.text,
                        finish_reason=gen.finish_reason,
                        citations=citations,
                        embedding_ms=emb_ms,
                        search_ms=search_ms,
                        retrieval_ms=ret_ms,
                        timings=gen.timings,
                        end_to_end_ms=e2e_ms,
                        resources=gen.resources,
                        metrics=metrics,
                    )
                    _append_jsonl(runs_path, record.model_dump())
                    print(
                        f"[{cell.config_id} rep={rep} {q_idx}/{len(dataset.questions)}] "
                        f"{question.question_id} ({question.category}) | "
                        f"e2e={e2e_ms:.0f}ms gen={gen.timings.generation_tps}tok/s "
                        f"f1={metrics.token_f1} abst={metrics.abstention_correct} "
                        f"inf_ram={gen.resources.inference_rss_peak_mb if gen.resources else 0:.0f}MB "
                        f"be_ram={gen.resources.backend_rss_peak_mb if gen.resources else 0:.0f}MB",
                        flush=True,
                    )
                except Exception as exc:
                    fail = BenchmarkFailureRecord(
                        experiment_id=experiment_id,
                        config_id=cell.config_id,
                        quantization=cell.quantization,
                        rag_enabled=cell.rag_enabled,
                        question_id=question.question_id,
                        stage="inference",
                        error_type=type(exc).__name__,
                        error_message=str(exc),
                    )
                    _append_jsonl(failures_path, fail.model_dump())
                    print(f"[{cell.config_id}] ERROR on {question.question_id}: {exc}", flush=True)
    finally:
        provider.unload_model()

    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Isolated single-cell worker for LocalMind AI.")
    parser.add_argument("--experiment-id", required=True)
    parser.add_argument("--spec-file", type=Path, required=True)
    parser.add_argument("--config-id", required=True)
    parser.add_argument("--raw-dir", type=Path, required=True)
    parser.add_argument("--rag-index-dir", type=Path, required=True)
    args = parser.parse_args()

    spec = ExperimentSpec.model_validate_json(args.spec_file.read_text(encoding="utf-8"))
    cell = next((c for c in spec.cells if c.config_id == args.config_id), None)
    if cell is None:
        raise ValueError(f"Config ID {args.config_id!r} not found in spec.")

    return run_cell_worker(
        experiment_id=args.experiment_id,
        spec=spec,
        cell=cell,
        raw_dir=args.raw_dir,
        rag_index_dir=args.rag_index_dir,
    )


if __name__ == "__main__":
    raise SystemExit(main())
