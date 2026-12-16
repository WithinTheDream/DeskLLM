"""Descriptive statistics, paired hypothesis tests, RAG overhead, and Pareto frontier analysis."""

from __future__ import annotations

import argparse
import csv
import json
import math
import statistics
import sys
from collections import defaultdict
from pathlib import Path
from typing import Optional

import numpy as np
from scipy import stats

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "backend"))
sys.path.insert(0, str(REPO_ROOT))

from app.schemas.experiment import BenchmarkRunRecord, ExperimentSpec
from research.evaluation.dataset import load_dataset
from research.evaluation.metrics import export_human_rubric_sheet


def _descriptive(values: list[float]) -> dict[str, Optional[float]]:
    if not values:
        return {
            "n": 0,
            "mean": None,
            "median": None,
            "std": None,
            "min": None,
            "max": None,
            "p95": None,
            "ci95_half_width": None,
        }
    arr = np.array(values, dtype=np.float64)
    n = len(values)
    mean_v = float(np.mean(arr))
    std_v = float(np.std(arr, ddof=1)) if n > 1 else 0.0
    ci95 = None
    if n > 1:
        t_crit = float(stats.t.ppf(0.975, df=n - 1))
        ci95 = round(t_crit * (std_v / math.sqrt(n)), 4)
    return {
        "n": n,
        "mean": round(mean_v, 4),
        "median": round(float(np.median(arr)), 4),
        "std": round(std_v, 4),
        "min": round(float(np.min(arr)), 4),
        "max": round(float(np.max(arr)), 4),
        "p95": round(float(np.percentile(arr, 95)), 4),
        "ci95_half_width": ci95,
    }


def _paired_wilcoxon(a: list[float], b: list[float]) -> dict:
    """Wilcoxon signed-rank test for paired measurements on identical questions."""
    diffs = [y - x for x, y in zip(a, b)]
    nonzero = [d for d in diffs if abs(d) > 1e-12]
    if len(nonzero) < 2:
        return {
            "test": "wilcoxon_signed_rank",
            "n_pairs": len(a),
            "mean_diff_b_minus_a": round(statistics.fmean(diffs), 4) if diffs else None,
            "statistic": None,
            "p_value": None,
            "note": "Insufficient non-zero paired differences for Wilcoxon test.",
        }
    stat, p_val = stats.wilcoxon(a, b, zero_method="wilcox")
    return {
        "test": "wilcoxon_signed_rank",
        "n_pairs": len(a),
        "mean_diff_b_minus_a": round(statistics.fmean(diffs), 4),
        "statistic": round(float(stat), 4),
        "p_value": round(float(p_val), 6),
        "note": "Non-parametric paired test selected because latency and token-F1 across questions are typically non-normal.",
    }


def compute_pareto_frontier(
    summaries: list[dict],
    *,
    max_total_ram_mb: Optional[float] = None,
    min_token_f1: Optional[float] = None,
) -> list[dict]:
    """Identify Pareto-optimal configurations maximizing accuracy while minimizing RAM & latency.

    Objectives:
      1. Maximize composite quality score (mean token_f1 on answerable questions).
      2. Minimize peak total application RAM (inference_rss_peak_mb + backend_rss_peak_mb).
      3. Minimize mean end-to-end latency (ms).
    """
    candidates = []
    for row in summaries:
        f1 = row.get("token_f1_mean")
        ram = row.get("total_app_peak_ram_mb")
        lat = row.get("end_to_end_ms_mean")
        if f1 is None or ram is None or lat is None:
            continue
        if max_total_ram_mb is not None and ram > max_total_ram_mb:
            continue
        if min_token_f1 is not None and f1 < min_token_f1:
            continue
        candidates.append(row)

    frontier: list[dict] = []
    for c in candidates:
        dominated = False
        for other in candidates:
            if other["config_id"] == c["config_id"]:
                continue
            better_or_eq = (
                other["token_f1_mean"] >= c["token_f1_mean"]
                and other["total_app_peak_ram_mb"] <= c["total_app_peak_ram_mb"]
                and other["end_to_end_ms_mean"] <= c["end_to_end_ms_mean"]
            )
            strictly_better = (
                other["token_f1_mean"] > c["token_f1_mean"]
                or other["total_app_peak_ram_mb"] < c["total_app_peak_ram_mb"]
                or other["end_to_end_ms_mean"] < c["end_to_end_ms_mean"]
            )
            if better_or_eq and strictly_better:
                dominated = True
                break
        if not dominated:
            frontier.append(c)

    return sorted(frontier, key=lambda x: (-x["token_f1_mean"], x["total_app_peak_ram_mb"]))


def analyze_experiment(
    *,
    raw_dir: Path,
    processed_dir: Path,
    max_total_ram_mb: Optional[float] = None,
    min_token_f1: Optional[float] = None,
) -> dict:
    """Aggregate raw JSONL runs into summary CSV, paired tests, RAG overhead, and Pareto frontier."""
    runs_path = raw_dir / "runs.jsonl"
    if not runs_path.is_file():
        raise FileNotFoundError(f"No runs.jsonl found in {raw_dir}")

    processed_dir.mkdir(parents=True, exist_ok=True)
    all_records = [
        BenchmarkRunRecord.model_validate_json(line)
        for line in runs_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    steady_records = [r for r in all_records if not r.is_warmup]

    by_config: dict[str, list[BenchmarkRunRecord]] = defaultdict(list)
    for rec in steady_records:
        by_config[rec.config_id].append(rec)

    summaries: list[dict] = []
    for config_id in sorted(by_config.keys()):
        recs = by_config[config_id]
        sample = recs[0]

        f1_vals = [r.metrics.token_f1 for r in recs if r.metrics.token_f1 is not None]
        em_vals = [r.metrics.exact_match for r in recs if r.metrics.exact_match is not None]
        contains_vals = [
            r.metrics.contains_reference for r in recs if r.metrics.contains_reference is not None
        ]
        abst_vals = [
            r.metrics.abstention_correct for r in recs if r.metrics.abstention_correct is not None
        ]
        recall_vals = [r.metrics.recall_at_k for r in recs if r.metrics.recall_at_k is not None]
        prec_vals = [r.metrics.precision_at_k for r in recs if r.metrics.precision_at_k is not None]
        mrr_vals = [r.metrics.mrr for r in recs if r.metrics.mrr is not None]
        cite_vals = [
            r.metrics.citation_doc_correct
            for r in recs
            if r.metrics.citation_doc_correct is not None
        ]

        ttft_vals = [r.timings.ttft_ms for r in recs if r.timings.ttft_ms is not None]
        gen_tps_vals = [
            r.timings.generation_tps for r in recs if r.timings.generation_tps is not None
        ]
        prompt_tps_vals = [r.timings.prompt_tps for r in recs if r.timings.prompt_tps is not None]
        prompt_tok_vals = [float(r.timings.prompt_tokens) for r in recs]
        comp_tok_vals = [float(r.timings.completion_tokens) for r in recs]
        e2e_vals = [r.end_to_end_ms for r in recs]
        ret_vals = [r.retrieval_ms for r in recs if r.rag_enabled]
        load_vals = [
            r.timings.model_load_ms for r in recs if r.timings.model_load_ms is not None
        ]

        inf_ram_peaks = [
            r.resources.inference_rss_peak_mb
            for r in recs
            if r.resources and r.resources.inference_rss_peak_mb is not None
        ]
        be_ram_peaks = [r.resources.backend_rss_peak_mb for r in recs if r.resources]
        sys_cpu_means = [r.resources.system_cpu_mean_percent for r in recs if r.resources]

        inf_ram_max = round(max(inf_ram_peaks), 2) if inf_ram_peaks else None
        be_ram_max = round(max(be_ram_peaks), 2) if be_ram_peaks else None
        total_app_ram = (
            round((inf_ram_max or 0.0) + (be_ram_max or 0.0), 2)
            if (inf_ram_max is not None or be_ram_max is not None)
            else None
        )

        e2e_stats = _descriptive(e2e_vals)
        f1_stats = _descriptive(f1_vals)
        gen_stats = _descriptive(gen_tps_vals)

        summaries.append(
            {
                "config_id": config_id,
                "quantization": sample.quantization,
                "rag_enabled": sample.rag_enabled,
                "model_file_size_gb": round(sample.model_file_size_bytes / (1024**3), 3),
                "runs_count": len(recs),
                "token_f1_mean": f1_stats["mean"],
                "token_f1_std": f1_stats["std"],
                "contains_ref_rate": _descriptive(contains_vals)["mean"],
                "exact_match_rate": _descriptive(em_vals)["mean"],
                "abstention_accuracy": _descriptive(abst_vals)["mean"],
                "recall_at_k": _descriptive(recall_vals)["mean"],
                "precision_at_k": _descriptive(prec_vals)["mean"],
                "mrr": _descriptive(mrr_vals)["mean"],
                "citation_doc_accuracy": _descriptive(cite_vals)["mean"],
                "retrieval_ms_mean": _descriptive(ret_vals)["mean"] if ret_vals else 0.0,
                "model_load_ms": round(load_vals[0], 2) if load_vals else None,
                "ttft_ms_mean": _descriptive(ttft_vals)["mean"],
                "prompt_tokens_mean": _descriptive(prompt_tok_vals)["mean"],
                "completion_tokens_mean": _descriptive(comp_tok_vals)["mean"],
                "prompt_tps_mean": _descriptive(prompt_tps_vals)["mean"],
                "generation_tps_mean": gen_stats["mean"],
                "generation_tps_std": gen_stats["std"],
                "end_to_end_ms_mean": e2e_stats["mean"],
                "end_to_end_ms_median": e2e_stats["median"],
                "end_to_end_ms_p95": e2e_stats["p95"],
                "inference_peak_ram_mb": inf_ram_max,
                "backend_peak_ram_mb": be_ram_max,
                "total_app_peak_ram_mb": total_app_ram,
                "system_cpu_mean_percent": _descriptive(sys_cpu_means)["mean"],
            }
        )

    # Paired RAG-OFF vs RAG-ON comparisons per quantization level (aggregating reps per question first so repeated questions are not treated as independent)
    rag_comparisons: list[dict] = []
    quants = sorted({r.quantization for r in steady_records})
    for quant in quants:
        off_recs = [r for r in steady_records if r.quantization == quant and not r.rag_enabled]
        on_recs = [r for r in steady_records if r.quantization == quant and r.rag_enabled]
        if not off_recs or not on_recs:
            continue

        def _per_question_mean(items: list[BenchmarkRunRecord], getter) -> dict[str, float]:
            grouped: dict[str, list[float]] = defaultdict(list)
            for item in items:
                val = getter(item)
                if val is not None:
                    grouped[item.question_id].append(float(val))
            return {qid: statistics.fmean(vals) for qid, vals in grouped.items()}

        off_f1 = _per_question_mean(off_recs, lambda r: r.metrics.token_f1)
        on_f1 = _per_question_mean(on_recs, lambda r: r.metrics.token_f1)
        shared_f1_qids = sorted(set(off_f1) & set(on_f1))

        off_lat = _per_question_mean(off_recs, lambda r: r.end_to_end_ms)
        on_lat = _per_question_mean(on_recs, lambda r: r.end_to_end_ms)
        shared_lat_qids = sorted(set(off_lat) & set(on_lat))

        off_row = next((s for s in summaries if s["quantization"] == quant and not s["rag_enabled"]), None)
        on_row = next((s for s in summaries if s["quantization"] == quant and s["rag_enabled"]), None)

        rag_comparisons.append(
            {
                "quantization": quant,
                "paired_token_f1": _paired_wilcoxon(
                    [off_f1[q] for q in shared_f1_qids],
                    [on_f1[q] for q in shared_f1_qids],
                ),
                "paired_end_to_end_ms": _paired_wilcoxon(
                    [off_lat[q] for q in shared_lat_qids],
                    [on_lat[q] for q in shared_lat_qids],
                ),
                "rag_backend_ram_overhead_mb": (
                    round((on_row["backend_peak_ram_mb"] or 0.0) - (off_row["backend_peak_ram_mb"] or 0.0), 2)
                    if off_row and on_row
                    else None
                ),
                "rag_total_ram_overhead_mb": (
                    round((on_row["total_app_peak_ram_mb"] or 0.0) - (off_row["total_app_peak_ram_mb"] or 0.0), 2)
                    if off_row and on_row
                    else None
                ),
            }
        )

    # Relative memory reduction vs highest-precision reference (BF16/F16 if present, else largest model)
    ref_candidates = [s for s in summaries if s["quantization"] in {"F16", "BF16"}]
    ref_ram_base = (
        max(s["inference_peak_ram_mb"] for s in ref_candidates if s["inference_peak_ram_mb"])
        if ref_candidates
        else max((s["inference_peak_ram_mb"] or 0.0) for s in summaries) if summaries else None
    )
    for row in summaries:
        if ref_ram_base and row["inference_peak_ram_mb"] is not None and ref_ram_base > 0:
            row["inference_ram_reduction_pct_vs_ref"] = round(
                (1.0 - (row["inference_peak_ram_mb"] / ref_ram_base)) * 100.0, 2
            )
        else:
            row["inference_ram_reduction_pct_vs_ref"] = None

    pareto = compute_pareto_frontier(
        summaries, max_total_ram_mb=max_total_ram_mb, min_token_f1=min_token_f1
    )
    pareto_ids = {p["config_id"] for p in pareto}
    for row in summaries:
        row["is_pareto_optimal"] = row["config_id"] in pareto_ids

    # Export summary CSV
    summary_csv = processed_dir / "summary.csv"
    if summaries:
        with summary_csv.open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(summaries[0].keys()))
            writer.writeheader()
            writer.writerows(summaries)

    # Export human 0/1/2 rubric grading sheet if spec/dataset available
    spec_file = raw_dir / "spec.json"
    questions_by_id = {}
    if spec_file.is_file():
        spec = ExperimentSpec.model_validate_json(spec_file.read_text(encoding="utf-8"))
        ds_path = Path(spec.dataset_path)
        if not ds_path.is_absolute():
            ds_path = REPO_ROOT / ds_path
        if ds_path.is_file():
            ds = load_dataset(ds_path, split="all")
            questions_by_id = {q.question_id: q for q in ds.questions}
    export_human_rubric_sheet(
        steady_records, questions_by_id, processed_dir / "human_grading_sheet.csv"
    )

    # Load any recorded failures transparently
    failures_path = raw_dir / "failures.jsonl"
    failures = (
        [json.loads(line) for line in failures_path.read_text(encoding="utf-8").splitlines() if line.strip()]
        if failures_path.is_file()
        else []
    )

    report = {
        "raw_dir": str(raw_dir),
        "total_steady_runs": len(steady_records),
        "total_warmup_runs": len(all_records) - len(steady_records),
        "failures_count": len(failures),
        "failures": failures,
        "configuration_summaries": summaries,
        "rag_paired_comparisons": rag_comparisons,
        "pareto_frontier": [p["config_id"] for p in pareto],
        "pareto_constraints": {
            "max_total_ram_mb": max_total_ram_mb,
            "min_token_f1": min_token_f1,
        },
        "methodological_note": (
            "Recommendations are strictly conditional on the tested hardware, base model checkpoint, "
            "evaluation dataset, and automated/human scoring criteria. Repeated observations per question "
            "are aggregated before paired Wilcoxon tests to avoid pseudo-replication."
        ),
    }
    (processed_dir / "analysis_report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Analyze raw LocalMind AI benchmark results.")
    parser.add_argument("--raw-dir", type=Path, required=True)
    parser.add_argument("--processed-dir", type=Path, default=None)
    parser.add_argument("--max-ram-mb", type=float, default=None)
    parser.add_argument("--min-f1", type=float, default=None)
    args = parser.parse_args()

    out_dir = args.processed_dir or (
        REPO_ROOT / "research" / "results" / "processed" / args.raw_dir.name
    )
    report = analyze_experiment(
        raw_dir=args.raw_dir,
        processed_dir=out_dir,
        max_total_ram_mb=args.max_ram_mb,
        min_token_f1=args.min_f1,
    )
    print(f"Analyzed {report['total_steady_runs']} steady runs | Pareto optimal: {report['pareto_frontier']}")
    print(f"Saved summary CSV & report to: {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
