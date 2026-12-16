"""Tests for authorized local folder access, boundary security, incremental sync, and scoped RAG."""

from __future__ import annotations

import hashlib
import os
import sys
import time
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "backend"))

from app.core.config import Settings
from app.core.state import AppState
from app.main import create_app
from app.services.documents.folder_service import (
    FolderSecurityError,
    canonicalize_authorized_root,
    is_within_authorized_root,
)
from app.services.embeddings.embedder import BaseEmbeddingService


class _DeterministicEmbedder(BaseEmbeddingService):
    @property
    def model_name(self) -> str:
        return "test-folder-embedder"

    @property
    def dimension(self) -> int:
        return 64

    def _enc(self, text: str) -> np.ndarray:
        v = np.zeros(64, dtype=np.float32)
        for tok in text.lower().split():
            cleaned = "".join(c for c in tok if c.isalnum())
            if cleaned:
                v[int(hashlib.md5(cleaned.encode()).hexdigest(), 16) % 64] += 1.0
        n = float(np.linalg.norm(v))
        return v / n if n > 0 else v

    def embed_passages(self, texts: list[str]) -> tuple[np.ndarray, float]:
        if not texts:
            return np.zeros((0, 64), dtype=np.float32), 0.0
        return np.vstack([self._enc(t) for t in texts]).astype(np.float32), 1.0

    def embed_query(self, query: str) -> tuple[np.ndarray, float]:
        return self._enc(query).reshape(1, -1).astype(np.float32), 0.5


def test_folder_security_blocks_system_roots_and_outside_paths(tmp_path: Path) -> None:
    allowed = tmp_path / "Thesis"
    sibling = tmp_path / "Private"
    allowed.mkdir()
    sibling.mkdir()
    secret = sibling / "secret.txt"
    secret.write_text("rahasia", encoding="utf-8")

    assert is_within_authorized_root(allowed, allowed.resolve()) is True
    assert is_within_authorized_root(secret, allowed.resolve()) is False

    # Drive root / filesystem root must be rejected
    drive_root = Path(tmp_path.anchor)
    with pytest.raises(FolderSecurityError):
        canonicalize_authorized_root(str(drive_root))


def test_authorized_folder_incremental_sync_scoped_retrieval_and_safe_revoke(tmp_path: Path) -> None:
    # Two separate user folders
    folder_a = tmp_path / "Thesis"
    sub_a = folder_a / "Bab1"
    excluded_dir = folder_a / "node_modules"
    folder_b = tmp_path / "Notes"
    for d in (folder_a, sub_a, excluded_dir, folder_b):
        d.mkdir(parents=True)

    f1 = folder_a / "panduan_sempro.txt"
    f1.write_text("Persyaratan seminar proposal meliputi minimal 110 SKS dan ACC pembimbing.", encoding="utf-8")
    f2 = sub_a / "jadwal.md"
    f2.write_text("# Jadwal\nPendaftaran seminar proposal dibuka minggu keempat.", encoding="utf-8")
    # Sensitive & excluded files that MUST NOT be indexed
    (folder_a / ".env").write_text("SECRET_API_KEY=12345", encoding="utf-8")
    (excluded_dir / "ignored.txt").write_text("Should never be indexed.", encoding="utf-8")

    fb = folder_b / "catatan_kuliah.txt"
    fb.write_text("Mata kuliah kecerdasan buatan membahas pencarian heuristik dan graf.", encoding="utf-8")

    settings = Settings(
        repo_root=REPO_ROOT,
        data_dir=tmp_path / "appdata",
        models_dir=tmp_path / "models",
        research_dir=REPO_ROOT / "research",
    )
    state = AppState(settings=settings, embedder=_DeterministicEmbedder())
    app = create_app(app_state=state)

    with TestClient(app) as client:
        # 1. Authorize Folder A and verify nested discovery + default exclusions
        res_a = client.post(
            "/api/folders",
            json={"root_path": str(folder_a), "include_subfolders": True},
        )
        assert res_a.status_code == 200
        body_a = res_a.json()
        assert body_a["added_files"] == 2
        assert body_a["discovered_files"] == 2
        folder_a_id = body_a["folder"]["folder_id"]

        # Confirm .env and node_modules were excluded
        docs_a = client.get(f"/api/folders/{folder_a_id}/documents").json()
        names_a = {d["filename"] for d in docs_a}
        assert names_a == {"panduan_sempro.txt", "jadwal.md"}

        # 2. Authorize Folder B
        res_b = client.post(
            "/api/folders",
            json={"root_path": str(folder_b), "include_subfolders": True},
        )
        assert res_b.status_code == 200
        folder_b_id = res_b.json()["folder"]["folder_id"]

        # 3. Verify scoped retrieval ONLY searches selected folder
        _, _, _, rag_qa = state.ensure_rag_stack()
        only_b_ids = state.db.get_document_ids_for_scope([], [folder_b_id])
        scoped = rag_qa.retrieve("seminar proposal 110 SKS", top_k=3, allowed_document_ids=only_b_ids)
        assert all(item.chunk.document_id in only_b_ids for item in scoped.chunks)

        # 4. Incremental sync: modify f1, add f3, delete f2
        time.sleep(0.05)
        f1.write_text("Persyaratan seminar proposal terbaru meliputi 115 SKS dan naskah proposal.", encoding="utf-8")
        os.utime(f1, (time.time() + 2, time.time() + 2))
        f3 = folder_a / "tambahan.txt"
        f3.write_text("Dokumen tambahan untuk sidang tugas akhir.", encoding="utf-8")
        f2.unlink()

        sync_res = client.post(f"/api/folders/{folder_a_id}/sync")
        assert sync_res.status_code == 200
        s = sync_res.json()
        assert s["added_files"] == 1
        assert s["updated_files"] == 1
        assert s["removed_files"] == 1

        # 5. Pause & resume folder
        paused = client.patch(f"/api/folders/{folder_a_id}", json={"paused": True})
        assert paused.status_code == 200
        assert paused.json()["paused"] is True
        assert paused.json()["status"] == "paused"

        # 6. Revoke Folder A: removes DB/FAISS records while preserving original user files untouched!
        rev = client.delete(f"/api/folders/{folder_a_id}")
        assert rev.status_code == 200
        assert f1.is_file()  # Original disk file MUST remain intact!
        assert f3.is_file()
        assert len(client.get("/api/folders").json()) == 1
        remaining_docs = client.get("/api/documents").json()
        assert all(d["folder_id"] != folder_a_id for d in remaining_docs)
