"""JSON and CSV evaluation dataset loader with validation and SHA-256 provenance."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Literal, Optional

from app.schemas.experiment import EvaluationDataset, EvaluationQuestion
from app.services.inference.registry import compute_sha256

CSV_COLUMNS = [
    "question_id",
    "question",
    "reference_answer",
    "supporting_document",
    "supporting_location",
    "evidence_passage",
    "category",
    "difficulty",
    "answerable",
    "split",
    "scoring_notes",
]


def _parse_bool(raw: object) -> bool:
    if isinstance(raw, bool):
        return raw
    val = str(raw).strip().lower()
    if val in {"true", "1", "yes", "ya"}:
        return True
    if val in {"false", "0", "no", "tidak"}:
        return False
    raise ValueError(f"Invalid boolean value for answerable: {raw!r}")


def load_dataset(
    path: Path,
    *,
    split: Literal["dev", "held_out", "all"] = "all",
    limit: Optional[int] = None,
) -> EvaluationDataset:
    """Load an evaluation dataset from JSON or CSV, validate uniqueness, and compute SHA-256."""
    resolved = path.resolve()
    if not resolved.is_file():
        raise FileNotFoundError(f"Evaluation dataset not found: {resolved}")

    ext = resolved.suffix.lower()
    sha = compute_sha256(resolved)

    if ext == ".json":
        raw = json.loads(resolved.read_text(encoding="utf-8"))
        if isinstance(raw, list):
            questions = [EvaluationQuestion.model_validate(item) for item in raw]
            dataset = EvaluationDataset(
                dataset_id=resolved.stem,
                sha256=sha,
                source_path=str(resolved),
                questions=questions,
            )
        else:
            dataset = EvaluationDataset.model_validate(
                {
                    **raw,
                    "dataset_id": raw.get("dataset_id") or resolved.stem,
                    "sha256": sha,
                    "source_path": str(resolved),
                }
            )
    elif ext == ".csv":
        questions = []
        with resolved.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            for row in reader:
                if not row.get("question_id"):
                    continue
                questions.append(
                    EvaluationQuestion(
                        question_id=row["question_id"].strip(),
                        question=row["question"].strip(),
                        reference_answer=row["reference_answer"].strip(),
                        supporting_document=(row.get("supporting_document") or "").strip(),
                        supporting_location=(row.get("supporting_location") or "").strip(),
                        evidence_passage=(row.get("evidence_passage") or "").strip(),
                        category=row["category"].strip(),  # type: ignore[arg-type]
                        difficulty=(row.get("difficulty") or "medium").strip(),  # type: ignore[arg-type]
                        answerable=_parse_bool(row.get("answerable", "true")),
                        split=(row.get("split") or "dev").strip(),  # type: ignore[arg-type]
                        scoring_notes=(row.get("scoring_notes") or "").strip(),
                    )
                )
        dataset = EvaluationDataset(
            dataset_id=resolved.stem,
            sha256=sha,
            source_path=str(resolved),
            questions=questions,
        )
    else:
        raise ValueError(f"Unsupported dataset format '{ext}'. Expected .json or .csv.")

    # Verify unique question IDs
    seen: set[str] = set()
    for q in dataset.questions:
        if q.question_id in seen:
            raise ValueError(f"Duplicate question_id in dataset: {q.question_id}")
        seen.add(q.question_id)

    filtered = dataset.questions
    if split != "all":
        filtered = [q for q in filtered if q.split == split]
    if limit is not None:
        filtered = filtered[:limit]

    return dataset.model_copy(update={"questions": filtered})


def export_dataset_csv(dataset: EvaluationDataset, out_path: Path) -> Path:
    """Export an EvaluationDataset to CSV format for spreadsheet inspection or grading."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        for q in dataset.questions:
            writer.writerow({col: getattr(q, col) for col in CSV_COLUMNS})
    return out_path
