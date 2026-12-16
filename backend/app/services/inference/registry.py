"""Local GGUF model registry with SHA-256 checksum and magic-header validation."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Optional

from app.schemas.inference import ModelSpec, QuantizationType

GGUF_MAGIC = b"GGUF"
QUANT_PATTERNS: list[tuple[re.Pattern[str], QuantizationType]] = [
    (re.compile(r"(?:^|[-_.])f16(?:[-_.]|$)", re.IGNORECASE), "F16"),
    (re.compile(r"(?:^|[-_.])bf16(?:[-_.]|$)", re.IGNORECASE), "BF16"),
    (re.compile(r"(?:^|[-_.])q8_0(?:[-_.]|$)", re.IGNORECASE), "Q8_0"),
    (re.compile(r"(?:^|[-_.])q5_k_m(?:[-_.]|$)", re.IGNORECASE), "Q5_K_M"),
    (re.compile(r"(?:^|[-_.])q4_k_m(?:[-_.]|$)", re.IGNORECASE), "Q4_K_M"),
]


def compute_sha256(file_path: Path, chunk_size: int = 8 * 1024 * 1024) -> str:
    """Compute SHA-256 digest of a file in streaming chunks (safe for multi-GB GGUF files)."""
    digest = hashlib.sha256()
    with file_path.open("rb") as handle:
        while True:
            chunk = handle.read(chunk_size)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def verify_gguf_header(file_path: Path) -> bool:
    """Return True if the file begins with the 4-byte GGUF magic header."""
    if not file_path.is_file() or file_path.stat().st_size < 4:
        return False
    with file_path.open("rb") as handle:
        return handle.read(4) == GGUF_MAGIC


def infer_quantization_from_name(filename: str) -> QuantizationType:
    """Infer GGUF quantization label from filename when not explicitly specified."""
    for pattern, quant in QUANT_PATTERNS:
        if pattern.search(filename):
            return quant
    return "OTHER"


class ModelRegistry:
    """Persists verified metadata for locally available GGUF models."""

    def __init__(self, registry_path: Path) -> None:
        self.registry_path = registry_path

    def _read_raw(self) -> dict:
        if not self.registry_path.is_file():
            return {"schema_version": "1.0", "models": []}
        return json.loads(self.registry_path.read_text(encoding="utf-8"))

    def _write_raw(self, payload: dict) -> None:
        self.registry_path.parent.mkdir(parents=True, exist_ok=True)
        self.registry_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def list_models(self) -> list[ModelSpec]:
        raw = self._read_raw()
        return [ModelSpec.model_validate(item) for item in raw.get("models", [])]

    def get_model(self, model_id: str) -> Optional[ModelSpec]:
        for model in self.list_models():
            if model.model_id == model_id:
                return model
        return None

    def register_gguf(
        self,
        file_path: Path,
        *,
        model_id: Optional[str] = None,
        display_name: Optional[str] = None,
        base_checkpoint: str,
        quantization: Optional[QuantizationType] = None,
        context_length: int = 32768,
        license_name: str = "Apache-2.0",
        notes: str = "",
    ) -> ModelSpec:
        """Validate a local GGUF file, hash it, and upsert it into registry.json."""
        resolved = file_path.resolve()
        if not resolved.is_file():
            raise FileNotFoundError(f"Model file not found: {resolved}")
        if not verify_gguf_header(resolved):
            raise ValueError(f"File does not have a valid GGUF magic header: {resolved}")

        detected_quant = quantization or infer_quantization_from_name(resolved.name)
        spec = ModelSpec(
            model_id=model_id or resolved.stem.lower(),
            display_name=display_name or resolved.stem,
            base_checkpoint=base_checkpoint,
            quantization=detected_quant,
            file_path=str(resolved),
            file_size_bytes=resolved.stat().st_size,
            sha256=compute_sha256(resolved),
            context_length=context_length,
            license=license_name,
            notes=notes,
        )

        models = [m for m in self.list_models() if m.model_id != spec.model_id]
        models.append(spec)
        self._write_raw(
            {
                "schema_version": "1.0",
                "models": [m.model_dump() for m in models],
            }
        )
        return spec

    def verify_model_integrity(self, model_id: str) -> bool:
        """Verify that a registered model exists on disk and matches its stored SHA-256."""
        spec = self.get_model(model_id)
        if spec is None:
            return False
        path = Path(spec.file_path)
        if not path.is_file():
            return False
        return compute_sha256(path) == spec.sha256
