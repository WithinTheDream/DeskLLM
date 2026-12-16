"""Automated answer quality, retrieval quality, and human rubric export metrics."""

from __future__ import annotations

import csv
import re
from collections import Counter
from pathlib import Path
from typing import Iterable

from app.schemas.experiment import BenchmarkRunRecord, EvaluationQuestion, RunMetrics
from app.schemas.rag import RetrievedChunk
from app.services.retrieval.prompt_builder import ABSTENTION_PHRASE

CITATION_RE = re.compile(r"\[Sumber\s+(\d+)\]", re.IGNORECASE)
MARKDOWN_DECOR_RE = re.compile(r"[*_`#>]+")
NON_ALNUM_RE = re.compile(r"[^0-9a-zA-Z\s]+")

ABSTENTION_PATTERNS = [
    ABSTENTION_PHRASE.lower(),
    "tidak ditemukan dalam dokumen",
    "tidak tersedia dalam dokumen",
    "tidak disebutkan dalam dokumen",
    "tidak terdapat dalam dokumen",
    "informasi tidak ditemukan",
    "tidak ada dalam dokumen referensi",
]


def normalize_id_text(text: str) -> str:
    """Normalize Indonesian answer text for fair Exact Match and Token-F1 computation."""
    cleaned = CITATION_RE.sub(" ", text)
    cleaned = MARKDOWN_DECOR_RE.sub(" ", cleaned)
    cleaned = cleaned.lower()
    # Keep decimal commas and thousand separators attached to digits cleanly before punctuation strip
    cleaned = re.sub(r"(?<=\d)[.,](?=\d)", "", cleaned)
    cleaned = NON_ALNUM_RE.sub(" ", cleaned)
    return " ".join(cleaned.split())


def tokenize(text: str) -> list[str]:
    norm = normalize_id_text(text)
    return norm.split() if norm else []


def compute_exact_match(prediction: str, reference: str) -> float:
    return 1.0 if normalize_id_text(prediction) == normalize_id_text(reference) else 0.0


def compute_contains_reference(prediction: str, reference: str) -> float:
    """Return 1.0 if normalized reference appears inside normalized prediction (useful for short facts in full sentences)."""
    norm_ref = normalize_id_text(reference)
    norm_pred = normalize_id_text(prediction)
    if not norm_ref:
        return 0.0
    return 1.0 if norm_ref in norm_pred else 0.0


def compute_token_f1(prediction: str, reference: str) -> tuple[float, float, float]:
    """Compute token-level (precision, recall, F1) using bag-of-tokens overlap."""
    pred_tokens = tokenize(prediction)
    ref_tokens = tokenize(reference)
    if not pred_tokens and not ref_tokens:
        return 1.0, 1.0, 1.0
    if not pred_tokens or not ref_tokens:
        return 0.0, 0.0, 0.0

    common = Counter(pred_tokens) & Counter(ref_tokens)
    overlap = sum(common.values())
    if overlap == 0:
        return 0.0, 0.0, 0.0

    precision = overlap / len(pred_tokens)
    recall = overlap / len(ref_tokens)
    f1 = (2.0 * precision * recall) / (precision + recall)
    return round(precision, 4), round(recall, 4), round(f1, 4)


def detect_abstention(answer: str) -> bool:
    """Detect whether the model abstained from answering due to missing document evidence."""
    lower = " ".join(answer.lower().split())
    return any(pattern in lower for pattern in ABSTENTION_PATTERNS)


def _normalize_doc_name(name: str) -> str:
    stem = Path(name).stem if "." in name else name
    return re.sub(r"[^0-9a-z]+", " ", stem.lower()).strip()


def _chunk_matches_ground_truth(
    retrieved_chunk: RetrievedChunk,
    supporting_document: str,
    evidence_passage: str,
) -> bool:
    """Determine if a retrieved chunk matches the verified supporting document & evidence."""
    c = retrieved_chunk.chunk
    doc_match = True
    if supporting_document:
        target_doc = _normalize_doc_name(supporting_document)
        chunk_doc = _normalize_doc_name(c.document_title)
        doc_match = target_doc in chunk_doc or chunk_doc in target_doc
    if not doc_match:
        return False

    if not evidence_passage:
        return True

    norm_chunk = normalize_id_text(c.text)
    norm_ev = normalize_id_text(evidence_passage)
    if not norm_ev:
        return True
    if norm_ev in norm_chunk:
        return True

    # Fallback: high lexical overlap (>= 65% of evidence tokens present in chunk)
    ev_tokens = set(tokenize(evidence_passage))
    chunk_tokens = set(tokenize(c.text))
    if not ev_tokens:
        return True
    return (len(ev_tokens & chunk_tokens) / len(ev_tokens)) >= 0.65


def compute_retrieval_metrics(
    retrieved: list[RetrievedChunk],
    supporting_document: str,
    evidence_passage: str,
) -> tuple[float, float, float, float]:
    """Compute (recall_at_k, precision_at_k, mrr, supporting_passage_retrieved)."""
    if not retrieved:
        return 0.0, 0.0, 0.0, 0.0

    hits = [
        _chunk_matches_ground_truth(item, supporting_document, evidence_passage)
        for item in retrieved
    ]
    num_hits = sum(1 for h in hits if h)
    precision_at_k = round(num_hits / len(retrieved), 4)
    recall_at_k = 1.0 if num_hits > 0 else 0.0
    supporting_retrieved = 1.0 if num_hits > 0 else 0.0

    mrr = 0.0
    for rank, is_hit in enumerate(hits, start=1):
        if is_hit:
            mrr = round(1.0 / rank, 4)
            break

    return recall_at_k, precision_at_k, mrr, supporting_retrieved


def compute_citation_doc_correctness(
    answer: str,
    retrieved: list[RetrievedChunk],
    supporting_document: str,
) -> float:
    """Check whether any inline [Sumber N] cited in the answer points to the ground-truth document."""
    if not supporting_document or not retrieved:
        return 0.0
    cited_indices = [int(m.group(1)) for m in CITATION_RE.finditer(answer)]
    if not cited_indices:
        return 0.0
    target_doc = _normalize_doc_name(supporting_document)
    for idx in cited_indices:
        if 1 <= idx <= len(retrieved):
            chunk_doc = _normalize_doc_name(retrieved[idx - 1].chunk.document_title)
            if target_doc in chunk_doc or chunk_doc in target_doc:
                return 1.0
    return 0.0


def evaluate_single_run(
    question: EvaluationQuestion,
    generated_answer: str,
    *,
    rag_enabled: bool,
    retrieved: list[RetrievedChunk] | None = None,
) -> RunMetrics:
    """Compute automated answer & retrieval metrics appropriate for the question's answerability."""
    abstained = detect_abstention(generated_answer)

    if not question.answerable:
        # For unanswerable / insufficient-info questions, appropriate abstention is the primary automated metric.
        return RunMetrics(
            exact_match=None,
            contains_reference=None,
            token_f1=None,
            token_precision=None,
            token_recall=None,
            abstained=abstained,
            abstention_correct=1.0 if abstained else 0.0,
            recall_at_k=None,
            precision_at_k=None,
            mrr=None,
            supporting_passage_retrieved=None,
            citation_doc_correct=None,
        )

    em = compute_exact_match(generated_answer, question.reference_answer)
    contains_ref = compute_contains_reference(generated_answer, question.reference_answer)
    prec, rec, f1 = compute_token_f1(generated_answer, question.reference_answer)

    recall_k = precision_k = mrr = supp_hit = cite_ok = None
    if rag_enabled and (question.supporting_document or question.evidence_passage):
        chunks = retrieved or []
        recall_k, precision_k, mrr, supp_hit = compute_retrieval_metrics(
            chunks, question.supporting_document, question.evidence_passage
        )
        cite_ok = compute_citation_doc_correctness(
            generated_answer, chunks, question.supporting_document
        )

    return RunMetrics(
        exact_match=em,
        contains_reference=contains_ref,
        token_f1=f1,
        token_precision=prec,
        token_recall=rec,
        abstained=abstained,
        abstention_correct=None,
        recall_at_k=recall_k,
        precision_at_k=precision_k,
        mrr=mrr,
        supporting_passage_retrieved=supp_hit,
        citation_doc_correct=cite_ok,
    )


def export_human_rubric_sheet(
    records: Iterable[BenchmarkRunRecord],
    questions_by_id: dict[str, EvaluationQuestion],
    out_path: Path,
) -> Path:
    """Export a structured CSV for manual 0/1/2 human grading separating correctness & faithfulness."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "experiment_id",
        "config_id",
        "quantization",
        "rag_enabled",
        "rep_index",
        "question_id",
        "category",
        "answerable",
        "question",
        "reference_answer",
        "evidence_passage",
        "generated_answer",
        "cited_sources",
        "auto_token_f1",
        "auto_abstained",
        "human_correctness_0_2",
        "human_faithfulness_0_2",
        "human_hallucination_0_1",
        "human_citation_correct_0_1",
        "grader_notes",
    ]
    with out_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for r in records:
            if r.is_warmup:
                continue
            q = questions_by_id.get(r.question_id)
            cited = "; ".join(
                f"[Sumber {c.citation_index}] {c.document_title} "
                f"({f'Hal.{c.page_number}' if c.page_number else (c.section_title or '-')})"
                for c in r.citations
            )
            writer.writerow(
                {
                    "experiment_id": r.experiment_id,
                    "config_id": r.config_id,
                    "quantization": r.quantization,
                    "rag_enabled": r.rag_enabled,
                    "rep_index": r.rep_index,
                    "question_id": r.question_id,
                    "category": r.question_category,
                    "answerable": r.answerable,
                    "question": r.question,
                    "reference_answer": r.reference_answer,
                    "evidence_passage": q.evidence_passage if q else "",
                    "generated_answer": r.generated_answer,
                    "cited_sources": cited,
                    "auto_token_f1": r.metrics.token_f1,
                    "auto_abstained": r.metrics.abstained,
                    "human_correctness_0_2": "",
                    "human_faithfulness_0_2": "",
                    "human_hallucination_0_1": "",
                    "human_citation_correct_0_1": "",
                    "grader_notes": q.scoring_notes if q else "",
                }
            )
    return out_path
