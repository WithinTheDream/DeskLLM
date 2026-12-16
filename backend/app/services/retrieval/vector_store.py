"""Persistent FAISS cosine-similarity vector store paired with chunk ID mapping."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Optional

import faiss
import numpy as np


class FaissVectorStore:
    """Exact cosine similarity index (IndexFlatIP over L2-normalized vectors)."""

    def __init__(self, index_dir: Path, dimension: int) -> None:
        self.index_dir = index_dir
        self.dimension = dimension
        self.index_path = index_dir / "chunks.faiss"
        self.meta_path = index_dir / "chunk_ids.json"

        self._index: faiss.Index = faiss.IndexFlatIP(dimension)
        self._chunk_ids: list[str] = []
        self._load_if_exists()

    @property
    def size(self) -> int:
        return len(self._chunk_ids)

    def _load_if_exists(self) -> None:
        if self.index_path.is_file() and self.meta_path.is_file():
            loaded_index = faiss.read_index(str(self.index_path))
            loaded_ids = json.loads(self.meta_path.read_text(encoding="utf-8"))
            if loaded_index.d == self.dimension and loaded_index.ntotal == len(loaded_ids):
                self._index = loaded_index
                self._chunk_ids = list(loaded_ids)

    def _persist(self) -> None:
        self.index_dir.mkdir(parents=True, exist_ok=True)
        faiss.write_index(self._index, str(self.index_path))
        self.meta_path.write_text(
            json.dumps(self._chunk_ids, indent=2), encoding="utf-8"
        )

    @staticmethod
    def _ensure_normalized(vectors: np.ndarray) -> np.ndarray:
        arr = np.ascontiguousarray(vectors, dtype=np.float32)
        if arr.ndim == 1:
            arr = arr.reshape(1, -1)
        norms = np.linalg.norm(arr, axis=1, keepdims=True)
        norms = np.where(norms == 0.0, 1.0, norms)
        return np.ascontiguousarray(arr / norms, dtype=np.float32)

    def add(self, chunk_ids: list[str], embeddings: np.ndarray) -> float:
        """Append chunk embeddings to the FAISS index and persist to disk."""
        if not chunk_ids:
            return 0.0
        if len(chunk_ids) != embeddings.shape[0]:
            raise ValueError("chunk_ids length must match embeddings row count.")
        if embeddings.shape[1] != self.dimension:
            raise ValueError(
                f"Embedding dim {embeddings.shape[1]} does not match index dim {self.dimension}."
            )

        t0 = time.perf_counter()
        normalized = self._ensure_normalized(embeddings)
        self._index.add(normalized)
        self._chunk_ids.extend(chunk_ids)
        self._persist()
        return round((time.perf_counter() - t0) * 1000.0, 2)

    def rebuild(self, chunk_ids: list[str], embeddings: Optional[np.ndarray]) -> float:
        """Completely rebuild the index from remaining chunks (e.g., after document deletion)."""
        t0 = time.perf_counter()
        self._index = faiss.IndexFlatIP(self.dimension)
        self._chunk_ids = []
        if chunk_ids and embeddings is not None and len(chunk_ids) > 0:
            normalized = self._ensure_normalized(embeddings)
            self._index.add(normalized)
            self._chunk_ids = list(chunk_ids)
        self._persist()
        return round((time.perf_counter() - t0) * 1000.0, 2)

    def search(
        self,
        query_embedding: np.ndarray,
        *,
        top_k: int = 4,
        min_score: float = -1.0,
    ) -> tuple[list[tuple[str, float]], float]:
        """Return top-k (chunk_id, cosine_similarity) pairs and search latency in ms."""
        if self.size == 0 or top_k <= 0:
            return [], 0.0

        t0 = time.perf_counter()
        k = min(top_k, self.size)
        query_vec = self._ensure_normalized(query_embedding)
        scores, indices = self._index.search(query_vec, k)

        matches: list[tuple[str, float]] = []
        for idx, score in zip(indices[0], scores[0]):
            if idx < 0 or idx >= len(self._chunk_ids):
                continue
            score_val = float(score)
            if score_val >= min_score:
                matches.append((self._chunk_ids[int(idx)], round(score_val, 4)))

        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return matches, elapsed_ms
