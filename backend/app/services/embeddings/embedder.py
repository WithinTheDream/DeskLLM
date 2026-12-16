"""Local text embedding service backed by SentenceTransformers with offline-only support."""

from __future__ import annotations

import time
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Optional

import numpy as np


class BaseEmbeddingService(ABC):
    """Abstract embedding interface for deterministic testing and engine swappability."""

    @property
    @abstractmethod
    def model_name(self) -> str:
        """Identifier of the embedding model."""

    @property
    @abstractmethod
    def dimension(self) -> int:
        """Embedding vector dimensionality."""

    @abstractmethod
    def embed_passages(self, texts: list[str]) -> tuple[np.ndarray, float]:
        """Return L2-normalized float32 embeddings (N, D) and elapsed milliseconds."""

    @abstractmethod
    def embed_query(self, query: str) -> tuple[np.ndarray, float]:
        """Return L2-normalized float32 query embedding (1, D) and elapsed milliseconds."""


class LocalEmbeddingService(BaseEmbeddingService):
    """Runs a locally stored multilingual SentenceTransformer on CPU with zero network calls."""

    def __init__(
        self,
        model_path_or_id: str | Path,
        *,
        device: str = "cpu",
        local_files_only: bool = True,
        use_e5_prefixes: Optional[bool] = None,
        batch_size: int = 32,
    ) -> None:
        self._model_source = str(model_path_or_id)
        self._device = device
        self._local_files_only = local_files_only
        self._batch_size = batch_size
        # E5 models require 'query: ' and 'passage: ' prefixes for optimal cosine retrieval.
        self._use_e5_prefixes = (
            ("e5" in self._model_source.lower())
            if use_e5_prefixes is None
            else use_e5_prefixes
        )
        self._model = None
        self._dim: Optional[int] = None

    @property
    def model_name(self) -> str:
        return self._model_source

    def _ensure_loaded(self) -> None:
        if self._model is not None:
            return
        from sentence_transformers import SentenceTransformer

        self._model = SentenceTransformer(
            self._model_source,
            device=self._device,
            local_files_only=self._local_files_only,
        )
        get_dim = getattr(
            self._model, "get_embedding_dimension", self._model.get_sentence_embedding_dimension
        )
        self._dim = int(get_dim())

    @property
    def dimension(self) -> int:
        self._ensure_loaded()
        assert self._dim is not None
        return self._dim

    def preload(self) -> float:
        """Load embedding model weights into RAM and return load duration in ms."""
        t0 = time.perf_counter()
        self._ensure_loaded()
        return round((time.perf_counter() - t0) * 1000.0, 2)

    def embed_passages(self, texts: list[str]) -> tuple[np.ndarray, float]:
        self._ensure_loaded()
        assert self._model is not None
        if not texts:
            return np.zeros((0, self.dimension), dtype=np.float32), 0.0

        prepared = [f"passage: {t}" for t in texts] if self._use_e5_prefixes else texts
        t0 = time.perf_counter()
        vectors = self._model.encode(
            prepared,
            batch_size=self._batch_size,
            normalize_embeddings=True,
            convert_to_numpy=True,
            show_progress_bar=False,
        )
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return np.ascontiguousarray(vectors, dtype=np.float32), elapsed_ms

    def embed_query(self, query: str) -> tuple[np.ndarray, float]:
        self._ensure_loaded()
        assert self._model is not None
        prepared = f"query: {query}" if self._use_e5_prefixes else query
        t0 = time.perf_counter()
        vector = self._model.encode(
            [prepared],
            normalize_embeddings=True,
            convert_to_numpy=True,
            show_progress_bar=False,
        )
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return np.ascontiguousarray(vector, dtype=np.float32), elapsed_ms
