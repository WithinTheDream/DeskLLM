"""Abstract interface for local LLM inference engines."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable
from typing import Optional

from app.schemas.inference import ChatMessage, GenerationResult, InferenceConfig, ModelSpec


class InferenceError(RuntimeError):
    """Raised when a local inference engine fails to load or generate."""


class BaseInferenceProvider(ABC):
    """Provider abstraction decoupling LocalMind AI from any single LLM runtime."""

    @property
    @abstractmethod
    def engine_name(self) -> str:
        """Identifier of the inference engine (e.g., 'llama.cpp-server')."""

    @property
    @abstractmethod
    def is_loaded(self) -> bool:
        """Return True if a model is currently loaded and ready to serve requests."""

    @property
    @abstractmethod
    def active_model(self) -> Optional[ModelSpec]:
        """Return metadata for the currently loaded model, if any."""

    @property
    @abstractmethod
    def process_pid(self) -> Optional[int]:
        """Return OS PID of the inference runtime process for isolated RAM/CPU telemetry."""

    @abstractmethod
    def get_engine_version(self) -> Optional[str]:
        """Return the installed engine version string for experiment reproducibility."""

    @abstractmethod
    def load_model(self, model: ModelSpec, config: InferenceConfig) -> float:
        """Load the specified GGUF model and return model load duration in milliseconds."""

    @abstractmethod
    def unload_model(self) -> None:
        """Unload the active model and release memory cleanly."""

    @abstractmethod
    def generate(
        self,
        messages: list[ChatMessage],
        config: InferenceConfig,
        *,
        stream: bool = True,
        on_token: Optional[Callable[[str], None]] = None,
        monitor_resources: bool = True,
    ) -> GenerationResult:
        """Generate a completion locally and return text alongside measured telemetry."""

    def __enter__(self) -> "BaseInferenceProvider":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.unload_model()
