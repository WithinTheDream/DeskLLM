"""Schemas for evaluation datasets, factorial experiment configs, and raw benchmark records."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal, Optional

from pydantic import BaseModel, Field

from app.schemas.inference import InferenceConfig, InferenceTimings, QuantizationType
from app.schemas.rag import RagConfig, SourceCitation
from app.schemas.telemetry import ResourceSummary

QuestionCategory = Literal[
    "factual",
    "definition",
    "procedural",
    "multi_passage",
    "numerical",
    "unanswerable",
    "insufficient_info",
]
DifficultyLevel = Literal["easy", "medium", "hard"]
DatasetSplit = Literal["dev", "held_out"]


class EvaluationQuestion(BaseModel):
    """Single verified QA item in an evaluation dataset."""

    question_id: str
    question: str
    reference_answer: str
    supporting_document: str = ""
    supporting_location: str = ""
    evidence_passage: str = ""
    category: QuestionCategory
    difficulty: DifficultyLevel = "medium"
    answerable: bool = True
    split: DatasetSplit = "dev"
    scoring_notes: str = ""


class EvaluationDataset(BaseModel):
    """Structured evaluation dataset with SHA-256 provenance."""

    dataset_id: str
    description: str = ""
    language: str = "id"
    version: str = "1.0"
    sha256: str = ""
    source_path: str = ""
    questions: list[EvaluationQuestion] = Field(default_factory=list)


class ExperimentCell(BaseModel):
    """One cell of the 2x4 factorial design (e.g., E01..E08)."""

    config_id: str = Field(..., description="Factorial ID, e.g. E01..E08")
    quantization: QuantizationType
    model_path: str
    rag_enabled: bool


class ExperimentSpec(BaseModel):
    """Complete controlled experiment specification."""

    experiment_name: str
    base_checkpoint: str
    corpus_dir: str
    dataset_path: str
    split: Literal["dev", "held_out", "all"] = "all"
    limit: Optional[int] = Field(default=None, ge=1)
    repetitions: int = Field(default=1, ge=1, le=10)
    warmup_runs: int = Field(default=1, ge=0, le=5)
    shuffle_configs: bool = False
    order_seed: int = 42
    inference_config: InferenceConfig = Field(default_factory=InferenceConfig)
    rag_config: RagConfig = Field(default_factory=RagConfig)
    cells: list[ExperimentCell]


class RunMetrics(BaseModel):
    """Automated answer quality and retrieval quality metrics for a single QA run."""

    exact_match: Optional[float] = None
    contains_reference: Optional[float] = None
    token_f1: Optional[float] = None
    token_precision: Optional[float] = None
    token_recall: Optional[float] = None
    abstained: bool = False
    abstention_correct: Optional[float] = None
    recall_at_k: Optional[float] = None
    precision_at_k: Optional[float] = None
    mrr: Optional[float] = None
    supporting_passage_retrieved: Optional[float] = None
    citation_doc_correct: Optional[float] = None


class BenchmarkRunRecord(BaseModel):
    """Single immutable raw benchmark measurement written to runs.jsonl."""

    experiment_id: str
    config_id: str
    quantization: str
    rag_enabled: bool
    model_id: str
    model_sha256: str
    model_file_size_bytes: int
    rep_index: int
    is_warmup: bool = False
    question_id: str
    question_category: str
    answerable: bool
    split: str
    question: str
    reference_answer: str
    generated_answer: str
    finish_reason: Optional[str] = None
    citations: list[SourceCitation] = Field(default_factory=list)
    embedding_ms: float = 0.0
    search_ms: float = 0.0
    retrieval_ms: float = 0.0
    timings: InferenceTimings
    end_to_end_ms: float
    resources: Optional[ResourceSummary] = None
    metrics: RunMetrics
    timestamp_utc: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )


class BenchmarkFailureRecord(BaseModel):
    """Transparent record of any configuration or question failure (e.g., OOM, missing file)."""

    experiment_id: str
    config_id: str
    quantization: str
    rag_enabled: bool
    question_id: Optional[str] = None
    stage: str
    error_type: str
    error_message: str
    timestamp_utc: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
