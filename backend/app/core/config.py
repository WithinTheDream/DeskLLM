"""Application settings loaded from environment variables or .env file."""

from __future__ import annotations

import os
import platform
import socket
from pathlib import Path
from typing import Optional

from pydantic import BaseModel, Field

REPO_ROOT = Path(__file__).resolve().parents[3]


def _default_llama_binary() -> Path:
    binary_name = "llama-server.exe" if platform.system() == "Windows" else "llama-server"
    return REPO_ROOT / "tools" / "llama.cpp" / binary_name


def find_free_localhost_port(preferred: int = 0) -> int:
    """Return preferred port if free on 127.0.0.1, otherwise allocate an ephemeral free port."""
    if preferred > 0:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", preferred))
                return preferred
            except OSError:
                pass
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _load_dotenv(env_path: Path) -> None:
    """Minimal dependency-free .env loader (does not override existing env vars)."""
    if not env_path.is_file():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


def _resolve_path(raw: str | None, default: Path) -> Path:
    if not raw:
        return default
    candidate = Path(raw)
    return candidate if candidate.is_absolute() else (REPO_ROOT / candidate)


class Settings(BaseModel):
    """Runtime configuration for LocalMind AI (supports dev, CLI, and Tauri desktop modes)."""

    repo_root: Path = Field(default=REPO_ROOT)
    host: str = Field(default="127.0.0.1")
    port: int = Field(default=8000)
    log_level: str = Field(default="INFO")
    auth_token: Optional[str] = Field(
        default=None,
        description="Per-session local auth token set by Tauri desktop launcher.",
    )

    data_dir: Path = Field(default_factory=lambda: REPO_ROOT / "data")
    models_dir: Path = Field(default_factory=lambda: REPO_ROOT / "models")
    research_dir: Path = Field(default_factory=lambda: REPO_ROOT / "research")
    logs_dir: Optional[Path] = Field(default=None)

    llama_server_bin: Path = Field(default_factory=_default_llama_binary)
    llama_host: str = Field(default="127.0.0.1")
    llama_port: int = Field(default=8081)

    default_ctx_size: int = Field(default=4096)
    default_max_tokens: int = Field(default=512)
    default_temperature: float = Field(default=0.0)
    default_seed: int = Field(default=42)
    default_threads: int = Field(default=6)
    default_gpu_layers: int = Field(default=0)
    disable_thinking: bool = Field(default=True)

    embedding_model_id: str = Field(default="intfloat/multilingual-e5-small")
    embedding_model_dir: Path = Field(
        default_factory=lambda: REPO_ROOT / "models" / "embeddings" / "multilingual-e5-small"
    )
    chunk_size: int = Field(default=500)
    chunk_overlap: int = Field(default=80)
    top_k: int = Field(default=4)

    @property
    def effective_logs_dir(self) -> Path:
        return self.logs_dir or (self.data_dir / "logs")

    @classmethod
    def from_env(cls, env_file: Path | None = None) -> "Settings":
        _load_dotenv(env_file or (REPO_ROOT / ".env"))
        data_dir = _resolve_path(os.getenv("LOCALMIND_DATA_DIR"), REPO_ROOT / "data")
        models_dir = _resolve_path(os.getenv("LOCALMIND_MODELS_DIR"), REPO_ROOT / "models")
        logs_raw = os.getenv("LOCALMIND_LOGS_DIR")
        logs_dir = _resolve_path(logs_raw, data_dir / "logs") if logs_raw else None
        token = os.getenv("LOCALMIND_AUTH_TOKEN") or None

        return cls(
            host=os.getenv("LOCALMIND_HOST", "127.0.0.1"),
            port=int(os.getenv("LOCALMIND_PORT", "8000")),
            log_level=os.getenv("LOCALMIND_LOG_LEVEL", "INFO"),
            auth_token=token,
            data_dir=data_dir,
            models_dir=models_dir,
            research_dir=_resolve_path(
                os.getenv("LOCALMIND_RESEARCH_DIR"), REPO_ROOT / "research"
            ),
            logs_dir=logs_dir,
            llama_server_bin=_resolve_path(
                os.getenv("LOCALMIND_LLAMA_SERVER_BIN"), _default_llama_binary()
            ),
            llama_host=os.getenv("LOCALMIND_LLAMA_HOST", "127.0.0.1"),
            llama_port=int(os.getenv("LOCALMIND_LLAMA_PORT", "8081")),
            default_ctx_size=int(os.getenv("LOCALMIND_DEFAULT_CTX_SIZE", "4096")),
            default_max_tokens=int(os.getenv("LOCALMIND_DEFAULT_MAX_TOKENS", "512")),
            default_temperature=float(os.getenv("LOCALMIND_DEFAULT_TEMPERATURE", "0.0")),
            default_seed=int(os.getenv("LOCALMIND_DEFAULT_SEED", "42")),
            default_threads=int(os.getenv("LOCALMIND_DEFAULT_THREADS", "6")),
            default_gpu_layers=int(os.getenv("LOCALMIND_DEFAULT_GPU_LAYERS", "0")),
            disable_thinking=os.getenv("LOCALMIND_DISABLE_THINKING", "true").lower()
            in {"1", "true", "yes"},
            embedding_model_id=os.getenv(
                "LOCALMIND_EMBEDDING_MODEL", "intfloat/multilingual-e5-small"
            ),
            embedding_model_dir=_resolve_path(
                os.getenv("LOCALMIND_EMBEDDING_MODEL_DIR"),
                models_dir / "embeddings" / "multilingual-e5-small",
            ),
            chunk_size=int(os.getenv("LOCALMIND_CHUNK_SIZE", "500")),
            chunk_overlap=int(os.getenv("LOCALMIND_CHUNK_OVERLAP", "80")),
            top_k=int(os.getenv("LOCALMIND_TOP_K", "4")),
        )
