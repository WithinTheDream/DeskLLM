"""Phase 4 FastAPI integration tests for health, telemetry, settings, documents, SSE chat, and research endpoints."""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from typing import Optional

import numpy as np
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "backend"))

from app.core.config import Settings
from app.core.state import AppState
from app.main import create_app
from app.schemas.inference import (
    ChatMessage,
    GenerationResult,
    InferenceConfig,
    InferenceTimings,
    ModelSpec,
)
from app.services.embeddings.embedder import BaseEmbeddingService
from app.services.inference.base import BaseInferenceProvider


class _HashEmbedder(BaseEmbeddingService):
    def __init__(self, dim: int = 32) -> None:
        self._dim = dim

    @property
    def model_name(self) -> str:
        return "test-embedder"

    @property
    def dimension(self) -> int:
        return self._dim

    def _enc(self, text: str) -> np.ndarray:
        v = np.zeros(self._dim, dtype=np.float32)
        for tok in text.lower().split():
            idx = int(hashlib.md5(tok.encode("utf-8")).hexdigest(), 16) % self._dim
            v[idx] += 1.0
        n = float(np.linalg.norm(v))
        return v / n if n > 0 else v

    def embed_passages(self, texts: list[str]) -> tuple[np.ndarray, float]:
        return np.vstack([self._enc(t) for t in texts]).astype(np.float32), 1.0

    def embed_query(self, query: str) -> tuple[np.ndarray, float]:
        return self._enc(query).reshape(1, -1).astype(np.float32), 0.5


class _MockStreamingProvider(BaseInferenceProvider):
    def __init__(self) -> None:
        self._model: Optional[ModelSpec] = None
        self.last_messages: list[ChatMessage] = []

    @property
    def engine_name(self) -> str:
        return "test-llama-server"

    @property
    def is_loaded(self) -> bool:
        return self._model is not None

    @property
    def active_model(self) -> Optional[ModelSpec]:
        return self._model

    @property
    def process_pid(self) -> Optional[int]:
        return None

    def get_engine_version(self) -> Optional[str]:
        return "test-v1"

    def load_model(self, model: ModelSpec, config: InferenceConfig) -> float:
        self._model = model
        return 120.5

    def unload_model(self) -> None:
        self._model = None

    def generate(
        self,
        messages: list[ChatMessage],
        config: InferenceConfig,
        *,
        stream: bool = True,
        on_token=None,
        monitor_resources: bool = True,
    ) -> GenerationResult:
        self.last_messages = messages
        tokens = ["Minimal ", "144 ", "SKS ", "[Sumber 1]."]
        for t in tokens:
            if on_token:
                on_token(t)
        return GenerationResult(
            text="".join(tokens),
            finish_reason="stop",
            model_id=self._model.model_id if self._model else "none",
            quantization=self._model.quantization if self._model else "OTHER",
            engine_name=self.engine_name,
            config=config,
            timings=InferenceTimings(
                model_load_ms=120.5,
                ttft_ms=50.0,
                prompt_tokens=45,
                completion_tokens=4,
                generation_tps=20.0,
                total_ms=250.0,
            ),
        )


def _make_test_client(tmp_path: Path) -> tuple[TestClient, _MockStreamingProvider]:
    models_dir = tmp_path / "models"
    models_dir.mkdir(parents=True)
    gguf = models_dir / "Qwen3-1.7B-Q4_K_M.gguf"
    gguf.write_bytes(b"GGUF\x03\x00\x00\x00mock-model-data")

    settings = Settings(
        repo_root=REPO_ROOT,
        data_dir=tmp_path / "data",
        models_dir=models_dir,
        research_dir=REPO_ROOT / "research",
    )
    provider = _MockStreamingProvider()
    state = AppState(settings=settings, provider=provider, embedder=_HashEmbedder())
    app = create_app(app_state=state)
    return TestClient(app), provider


def test_api_health_settings_models_docs_and_sse_chat(tmp_path: Path) -> None:
    client, provider = _make_test_client(tmp_path)
    with client:
        # 1. Health & Telemetry & Hardware
        h = client.get("/api/health")
        assert h.status_code == 200
        assert h.json()["offline_only"] is True
        assert h.json()["model_loaded"] is False

        hw = client.get("/api/system/hardware")
        assert hw.status_code == 200
        assert hw.json()["cpu_physical_cores"] >= 1

        tel = client.get("/api/system/telemetry")
        assert tel.status_code == 200
        assert tel.json()["backend_rss_mb"] > 0

        # 2. Settings persistence
        prefs = client.get("/api/settings").json()
        prefs["rag"]["top_k"] = 5
        saved = client.put("/api/settings", json=prefs)
        assert saved.status_code == 200
        assert client.get("/api/settings").json()["rag"]["top_k"] == 5

        # 3. Models auto-scanned + load
        models_resp = client.get("/api/models").json()
        assert len(models_resp["models"]) == 1
        model_id = models_resp["models"][0]["model_id"]

        # 4. Upload document, dedup check, semantic search
        up = client.post(
            "/api/documents/upload",
            files={"file": ("aturan.txt", b"# Aturan\nBeban studi sarjana minimal 144 SKS.", "text/plain")},
        )
        assert up.status_code == 200
        assert up.json()["duplicate"] is False
        doc_id = up.json()["document"]["document_id"]

        up_dup = client.post(
            "/api/documents/upload",
            files={"file": ("aturan.txt", b"# Aturan\nBeban studi sarjana minimal 144 SKS.", "text/plain")},
        )
        assert up_dup.status_code == 200
        assert up_dup.json()["duplicate"] is True

        search = client.get("/api/documents/search", params={"q": "144 SKS", "top_k": 2})
        assert search.status_code == 200
        assert len(search.json()) >= 1

        # 5. Conversation + 503 before model load
        conv = client.post("/api/conversations", json={"title": "New Chat"}).json()
        conv_id = conv["conversation_id"]
        no_model = client.post(
            "/api/chat/stream",
            json={"conversation_id": conv_id, "message": "Berapa minimal SKS?", "rag_enabled": True},
        )
        assert no_model.status_code == 503

        # 6. Load model + stream RAG-ON chat
        load_res = client.post("/api/models/load", json={"model_id": model_id})
        assert load_res.status_code == 200
        assert load_res.json()["status"] == "loaded"

        with client.stream(
            "POST",
            "/api/chat/stream",
            json={"conversation_id": conv_id, "message": "Berapa minimal SKS?", "rag_enabled": True},
        ) as resp:
            assert resp.status_code == 200
            raw_sse = "".join(resp.iter_text())

        assert "event: meta" in raw_sse
        assert "event: token" in raw_sse
        assert "event: done" in raw_sse
        assert "<DOKUMEN_REFERENSI>" in provider.last_messages[-1].content

        msgs = client.get(f"/api/conversations/{conv_id}/messages").json()
        assert len(msgs) == 2
        assert msgs[1]["role"] == "assistant"
        assert msgs[1]["content"] == "Minimal 144 SKS [Sumber 1]."
        assert len(msgs[1]["citations"]) >= 1

        # 7. Delete document & clear conversation
        del_doc = client.delete(f"/api/documents/{doc_id}")
        assert del_doc.status_code == 200
        assert client.get("/api/documents").json() == []

        clr = client.post(f"/api/conversations/{conv_id}/clear")
        assert clr.status_code == 200
        assert client.get(f"/api/conversations/{conv_id}/messages").json() == []

        # 8. Real completed research experiments endpoint
        exps = client.get("/api/research/experiments")
        assert exps.status_code == 200
        exp_ids = [e["experiment_id"] for e in exps.json()]
        if "pilot_e01_e08_qwen3_1.7b" in exp_ids:
            detail = client.get("/api/research/experiments/pilot_e01_e08_qwen3_1.7b")
            assert detail.status_code == 200
            assert detail.json()["report"]["total_steady_runs"] == 64
