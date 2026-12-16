"""Desktop migration readiness tests: local auth token, Tauri CORS, storage config, and model/doc path import."""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path

import numpy as np
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "backend"))

from app.core.config import Settings, find_free_localhost_port
from app.core.state import AppState
from app.main import create_app
from app.services.embeddings.embedder import BaseEmbeddingService


class _StubEmbedder(BaseEmbeddingService):
    @property
    def model_name(self) -> str:
        return "stub"

    @property
    def dimension(self) -> int:
        return 16

    def _enc(self, text: str) -> np.ndarray:
        v = np.zeros(16, dtype=np.float32)
        for tok in text.lower().split():
            v[int(hashlib.md5(tok.encode()).hexdigest(), 16) % 16] += 1.0
        n = float(np.linalg.norm(v))
        return v / n if n > 0 else v

    def embed_passages(self, texts: list[str]) -> tuple[np.ndarray, float]:
        return np.vstack([self._enc(t) for t in texts]).astype(np.float32), 0.5

    def embed_query(self, query: str) -> tuple[np.ndarray, float]:
        return self._enc(query).reshape(1, -1).astype(np.float32), 0.2


def test_find_free_localhost_port_returns_valid_ephemeral_port() -> None:
    port = find_free_localhost_port(0)
    assert 1024 <= port <= 65535


def test_local_auth_token_cors_and_model_doc_import(tmp_path: Path) -> None:
    models_dir = tmp_path / "models"
    models_dir.mkdir()
    extra_dir = tmp_path / "external_models"
    extra_dir.mkdir()
    gguf = extra_dir / "Qwen3-1.7B-Q5_K_M.gguf"
    gguf.write_bytes(b"GGUF\x03\x00\x00\x00fake-gguf-payload")

    local_doc = tmp_path / "sample.txt"
    local_doc.write_text("# Panduan\nBatas revisi skripsi adalah 30 hari kalender.", encoding="utf-8")

    token = "super-secret-desktop-session-token-256bit"
    settings = Settings(
        repo_root=REPO_ROOT,
        auth_token=token,
        data_dir=tmp_path / "appdata",
        models_dir=models_dir,
        research_dir=REPO_ROOT / "research",
    )
    state = AppState(settings=settings, embedder=_StubEmbedder())
    app = create_app(app_state=state)

    with TestClient(app) as client:
        # 1. /api/health remains open as readiness probe, while protected endpoints enforce token
        assert client.get("/api/health").status_code == 200
        assert client.get("/api/models").status_code == 401
        assert client.get("/api/models", headers={"X-LocalMind-Token": "wrong"}).status_code == 401

        auth = {"X-LocalMind-Token": token}
        assert client.get("/api/models", headers=auth).status_code == 200

        # 2. Tauri v2 origin is allowed by CORS
        preflight = client.options(
            "/api/models",
            headers={
                "Origin": "http://tauri.localhost",
                "Access-Control-Request-Method": "GET",
            },
        )
        assert preflight.status_code == 200
        assert preflight.headers.get("access-control-allow-origin") == "http://tauri.localhost"

        # 3. Readiness endpoint
        ready = client.get("/api/system/readiness", headers=auth)
        assert ready.status_code == 200
        assert ready.json()["total_ram_gb"] > 0

        # 4. Import local GGUF model via native path
        imp = client.post(
            "/api/models/import",
            headers=auth,
            json={"file_path": str(gguf), "copy_to_models_dir": True},
        )
        assert imp.status_code == 200
        assert imp.json()["copied"] is True
        assert imp.json()["model"]["quantization"] == "Q5_K_M"

        # 5. Update storage path and confirm persistence
        upd = client.put(
            "/api/models/storage",
            headers=auth,
            json={"models_dir": str(extra_dir)},
        )
        assert upd.status_code == 200
        assert Path(upd.json()["models_dir"]).resolve() == extra_dir.resolve()

        # 6. Import local document by native path
        doc_imp = client.post(
            "/api/documents/import-path",
            headers=auth,
            json={"file_path": str(local_doc)},
        )
        assert doc_imp.status_code == 200
        assert doc_imp.json()["document"]["chunk_count"] >= 1
