"""Read-only access and CSV/JSON export for real completed research experiments (expanded in Phase 5)."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse

from app.core.state import AppState

router = APIRouter(prefix="/research", tags=["Research Results"])


def _state(request: Request) -> AppState:
    return request.app.state.localmind


@router.get("/experiments")
def list_experiments(request: Request) -> list[dict]:
    st = _state(request)
    processed_root = st.settings.research_dir / "results" / "processed"
    if not processed_root.is_dir():
        return []

    items: list[dict] = []
    for exp_dir in sorted(processed_root.iterdir(), reverse=True):
        report_file = exp_dir / "analysis_report.json"
        if not exp_dir.is_dir() or not report_file.is_file():
            continue
        report = json.loads(report_file.read_text(encoding="utf-8"))
        manifest_file = st.settings.research_dir / "results" / "raw" / exp_dir.name / "manifest.json"
        created_at = None
        dataset_id = None
        if manifest_file.is_file():
            manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
            created_at = manifest.get("created_at_utc")
            dataset_id = (manifest.get("dataset") or {}).get("dataset_id")
        items.append(
            {
                "experiment_id": exp_dir.name,
                "created_at_utc": created_at,
                "dataset_id": dataset_id,
                "total_steady_runs": report.get("total_steady_runs", 0),
                "failures_count": report.get("failures_count", 0),
                "configs_count": len(report.get("configuration_summaries", [])),
                "pareto_frontier": report.get("pareto_frontier", []),
            }
        )
    return items


@router.get("/experiments/{experiment_id}")
def get_experiment_report(experiment_id: str, request: Request) -> dict:
    st = _state(request)
    # Prevent path traversal
    safe_id = Path(experiment_id).name
    report_file = st.settings.research_dir / "results" / "processed" / safe_id / "analysis_report.json"
    if not report_file.is_file():
        raise HTTPException(status_code=404, detail=f"Experiment '{safe_id}' not found.")
    report = json.loads(report_file.read_text(encoding="utf-8"))
    manifest_file = st.settings.research_dir / "results" / "raw" / safe_id / "manifest.json"
    manifest = (
        json.loads(manifest_file.read_text(encoding="utf-8"))
        if manifest_file.is_file()
        else None
    )
    return {
        "experiment_id": safe_id,
        "manifest": manifest,
        "report": report,
    }


@router.get("/experiments/{experiment_id}/export/{fmt}")
def export_experiment(experiment_id: str, fmt: str, request: Request) -> FileResponse:
    st = _state(request)
    safe_id = Path(experiment_id).name
    exp_dir = st.settings.research_dir / "results" / "processed" / safe_id
    file_map = {
        "csv": exp_dir / "summary.csv",
        "json": exp_dir / "analysis_report.json",
        "rubric": exp_dir / "human_grading_sheet.csv",
    }
    target = file_map.get(fmt.lower())
    if target is None or not target.is_file():
        raise HTTPException(status_code=404, detail=f"Export format '{fmt}' unavailable.")
    return FileResponse(path=str(target), filename=f"{safe_id}_{target.name}")
