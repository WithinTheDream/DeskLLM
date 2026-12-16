"""Schemas for model registration, inference settings, and measured outputs."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

from app.schemas.telemetry import ResourceSummary

QuantizationType = Literal["F16", "BF16", "Q8_0", "Q5_K_M", "Q4_K_M", "OTHER"]


class ModelSpec(BaseModel):
    """Verified metadata for a local GGUF model file."""

    model_id: str = Field(..., description="Unique identifier, e.g. qwen3-1.7b-q4_k_m")
    display_name: str
    base_checkpoint: str = Field(
        ..., description="Original upstream model ID, e.g. Qwen/Qwen3-1.7B"
    )
    quantization: QuantizationType
    file_path: str = Field(..., description="Path to local .gguf file")
    file_size_bytes: int
    sha256: str
    context_length: int = 32768
    license: str = "Apache-2.0"
    notes: str = ""


class ChatMessage(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: str


class InferenceConfig(BaseModel):
    """Controlled inference hyperparameters recorded in every experiment run."""

    ctx_size: int = Field(default=4096, ge=256, le=32768)
    max_tokens: int = Field(default=512, ge=1, le=8192)
    temperature: float = Field(default=0.0, ge=0.0, le=2.0)
    top_p: float = Field(default=1.0, gt=0.0, le=1.0)
    seed: int = Field(default=42)
    threads: int = Field(default=6, ge=1, le=128)
    gpu_layers: int = Field(default=0, ge=0, le=999)
    disable_thinking: bool = Field(
        default=True,
        description="Explicitly disable Qwen3 thinking tokens for controlled QA benchmarking.",
    )
    use_mmap: bool = Field(
        default=True,
        description="Whether llama.cpp memory-maps GGUF weights; recorded for RAM transparency.",
    )


class InferenceTimings(BaseModel):
    """Measured inference latency and throughput metrics."""

    model_load_ms: Optional[float] = None
    ttft_ms: Optional[float] = Field(
        default=None, description="Time to first generated token (ms), measured via streaming."
    )
    prompt_ms: Optional[float] = None
    prompt_tokens: int = 0
    prompt_tps: Optional[float] = None
    generation_ms: Optional[float] = None
    completion_tokens: int = 0
    generation_tps: Optional[float] = None
    total_ms: float


class GenerationResult(BaseModel):
    """Complete structured output from a local inference call."""

    text: str
    finish_reason: Optional[str] = None
    model_id: str
    quantization: str
    engine_name: str
    engine_version: Optional[str] = None
    config: InferenceConfig
    timings: InferenceTimings
    resources: Optional[ResourceSummary] = None
