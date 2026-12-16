"""Phase 3 unit tests for dataset loading, metrics, statistical analysis, and Pareto frontier."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "backend"))
sys.path.insert(0, str(REPO_ROOT))

from app.schemas.experiment import BenchmarkRunRecord, EvaluationQuestion, RunMetrics
from app.schemas.inference import InferenceTimings
from app.schemas.rag import DocumentChunk, RetrievedChunk
from app.schemas.telemetry import ResourceSummary
from research.analysis.analyze_results import analyze_experiment, compute_pareto_frontier
from research.evaluation.dataset import export_dataset_csv, load_dataset
from research.evaluation.metrics import (
    compute_exact_match,
    compute_token_f1,
    detect_abstention,
    evaluate_single_run,
)


def test_dataset_json_and_csv_roundtrip_and_split_filtering(tmp_path: Path) -> None:
    json_path = REPO_ROOT / "data" / "datasets" / "pilot_id_academic.json"
    full_ds = load_dataset(json_path, split="all")
    assert len(full_ds.questions) == 20
    assert len(full_ds.sha256) == 64

    dev_ds = load_dataset(json_path, split="dev")
    held_ds = load_dataset(json_path, split="held_out")
    assert len(dev_ds.questions) == 12
    assert len(held_ds.questions) == 8

    csv_out = tmp_path / "pilot_copy.csv"
    export_dataset_csv(full_ds, csv_out)
    from_csv = load_dataset(csv_out, split="all")
    assert len(from_csv.questions) == 20
    assert from_csv.questions[0].question_id == "Q001"
    assert from_csv.questions[-1].answerable is False


def test_metrics_indonesian_normalization_f1_retrieval_and_abstention() -> None:
    assert compute_exact_match("**144 SKS** [Sumber 1].", "144 SKS") == 1.0
    _, _, f1 = compute_token_f1("Biaya cuti resmi adalah Rp 250.000 per semester.", "Rp 250.000 per semester")
    assert f1 > 0.6

    assert detect_abstention("Informasi tidak ditemukan dalam dokumen yang tersedia.") is True
    assert detect_abstention("Biaya cuti sebesar Rp 250.000.") is False

    q_ans = EvaluationQuestion(
        question_id="Q1",
        question="Berapa minimal SKS?",
        reference_answer="144 SKS",
        supporting_document="peraturan_akademik",
        evidence_passage="minimal 144 SKS",
        category="numerical",
        answerable=True,
    )
    chunks = [
        RetrievedChunk(
            chunk=DocumentChunk(
                chunk_id="d2_c0",
                document_id="d2",
                document_title="prosedur cuti",
                chunk_index=0,
                text="Biaya cuti Rp 250.000",
                char_count=21,
            ),
            score=0.75,
            rank=1,
        ),
        RetrievedChunk(
            chunk=DocumentChunk(
                chunk_id="d1_c0",
                document_id="d1",
                document_title="peraturan akademik",
                chunk_index=0,
                text="Beban studi sarjana minimal 144 SKS.",
                char_count=36,
            ),
            score=0.90,
            rank=2,
        ),
    ]
    m = evaluate_single_run(
        q_ans,
        "Beban studi minimal adalah 144 SKS [Sumber 2].",
        rag_enabled=True,
        retrieved=chunks,
    )
    assert m.contains_reference == 1.0
    assert m.recall_at_k == 1.0
    assert m.precision_at_k == 0.5
    assert m.mrr == 0.5
    assert m.citation_doc_correct == 1.0

    q_unans = EvaluationQuestion(
        question_id="Q2",
        question="Kuota KIP?",
        reference_answer="Informasi tidak ditemukan dalam dokumen yang tersedia.",
        category="unanswerable",
        answerable=False,
    )
    m_u = evaluate_single_run(
        q_unans,
        "Informasi tidak ditemukan dalam dokumen yang tersedia.",
        rag_enabled=True,
        retrieved=chunks,
    )
    assert m_u.abstention_correct == 1.0
    assert m_u.recall_at_k is None


def test_pareto_frontier_and_constraints() -> None:
    summaries = [
        {"config_id": "E01", "token_f1_mean": 0.30, "total_app_peak_ram_mb": 4500.0, "end_to_end_ms_mean": 15000.0},
        {"config_id": "E02", "token_f1_mean": 0.78, "total_app_peak_ram_mb": 5800.0, "end_to_end_ms_mean": 18000.0},
        {"config_id": "E07", "token_f1_mean": 0.28, "total_app_peak_ram_mb": 2200.0, "end_to_end_ms_mean": 6000.0},
        {"config_id": "E08", "token_f1_mean": 0.76, "total_app_peak_ram_mb": 3400.0, "end_to_end_ms_mean": 8000.0},
        # Dominated by E08 in every dimension:
        {"config_id": "E_DOM", "token_f1_mean": 0.70, "total_app_peak_ram_mb": 4000.0, "end_to_end_ms_mean": 10000.0},
    ]
    frontier_ids = [r["config_id"] for r in compute_pareto_frontier(summaries)]
    assert "E02" in frontier_ids
    assert "E08" in frontier_ids
    assert "E07" in frontier_ids
    assert "E_DOM" not in frontier_ids

    constrained_ids = [
        r["config_id"]
        for r in compute_pareto_frontier(summaries, max_total_ram_mb=4000.0, min_token_f1=0.50)
    ]
    assert constrained_ids == ["E08"]


def test_analyze_experiment_generates_summary_paired_stats_and_rubric(tmp_path: Path) -> None:
    raw_dir = tmp_path / "raw"
    proc_dir = tmp_path / "processed"
    raw_dir.mkdir()

    def _make_rec(cfg: str, rag: bool, qid: str, f1: float, e2e: float, be_ram: float) -> dict:
        rec = BenchmarkRunRecord(
            experiment_id="exp_test",
            config_id=cfg,
            quantization="Q4_K_M",
            rag_enabled=rag,
            model_id="qwen3-1.7b-q4_k_m",
            model_sha256="abc",
            model_file_size_bytes=1024**3,
            rep_index=1,
            is_warmup=False,
            question_id=qid,
            question_category="factual",
            answerable=True,
            split="held_out",
            question=f"Pertanyaan {qid}",
            reference_answer="144 SKS",
            generated_answer="144 SKS" if rag else "15 SKS",
            timings=InferenceTimings(
                model_load_ms=1500.0,
                ttft_ms=500.0,
                prompt_tokens=400 if rag else 30,
                completion_tokens=20,
                generation_tps=15.0,
                total_ms=e2e,
            ),
            end_to_end_ms=e2e,
            resources=ResourceSummary(
                sample_count=5,
                duration_ms=e2e,
                system_cpu_mean_percent=60.0,
                system_cpu_peak_percent=80.0,
                system_ram_mean_mb=10000.0,
                system_ram_peak_mb=10500.0,
                backend_rss_mean_mb=be_ram,
                backend_rss_peak_mb=be_ram,
                inference_rss_mean_mb=2200.0,
                inference_rss_peak_mb=2250.0,
            ),
            metrics=RunMetrics(
                exact_match=1.0 if rag else 0.0,
                contains_reference=1.0 if rag else 0.0,
                token_f1=f1,
                recall_at_k=1.0 if rag else None,
                precision_at_k=0.5 if rag else None,
                mrr=1.0 if rag else None,
            ),
        )
        return rec.model_dump()

    lines = []
    for i in range(1, 7):
        qid = f"Q00{i}"
        lines.append(json.dumps(_make_rec("E07", False, qid, 0.20 + i * 0.01, 5000.0 + i * 100, 42.0)))
        lines.append(json.dumps(_make_rec("E08", True, qid, 0.85 + i * 0.01, 8000.0 + i * 100, 1240.0)))

    (raw_dir / "runs.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    report = analyze_experiment(raw_dir=raw_dir, processed_dir=proc_dir)

    assert report["total_steady_runs"] == 12
    assert (proc_dir / "summary.csv").is_file()
    assert (proc_dir / "analysis_report.json").is_file()
    assert (proc_dir / "human_grading_sheet.csv").is_file()
    assert len(report["rag_paired_comparisons"]) == 1
    cmp_q4 = report["rag_paired_comparisons"][0]
    assert cmp_q4["rag_backend_ram_overhead_mb"] == pytest.approx(1198.0, abs=0.1)
    assert cmp_q4["paired_token_f1"]["p_value"] is not None
