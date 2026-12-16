"""Shared application state ensuring Assistant Mode and Research Mode use identical services."""

from __future__ import annotations

import os
import shutil
import threading
from pathlib import Path
from typing import Optional

import psutil

from app.core.config import Settings, find_free_localhost_port
from app.database.sqlite_store import LocalMindDB
from app.schemas.api import (
    AppPreferences,
    LiveTelemetryResponse,
    ModelImportResponse,
    ReadinessResponse,
    StoragePathsConfig,
)
from app.schemas.inference import InferenceConfig, ModelSpec
from app.schemas.rag import ChunkingConfig, RagConfig
from app.services.documents.folder_service import FolderSyncService
from app.services.embeddings.embedder import BaseEmbeddingService, LocalEmbeddingService
from app.services.inference.base import BaseInferenceProvider
from app.services.inference.llama_cpp_server import LlamaCppServerProvider
from app.services.inference.registry import ModelRegistry
from app.services.monitoring.hardware import query_nvidia_gpus
from app.services.monitoring.resource_monitor import (
    BYTES_PER_MB,
    _collect_subtree_pids,
    _process_tree_memory_mb,
)
from app.services.retrieval.prompt_builder import PromptManager
from app.services.retrieval.rag_service import DocumentIngestionService, RagQAService
from app.services.retrieval.vector_store import FaissVectorStore


class AppState:
    """Singleton service container owned by the FastAPI application."""

    def __init__(
        self,
        settings: Optional[Settings] = None,
        provider: Optional[BaseInferenceProvider] = None,
        embedder: Optional[BaseEmbeddingService] = None,
    ) -> None:
        self.settings = settings or Settings.from_env()
        self.db = LocalMindDB(self.settings.data_dir / "database" / "localmind.db")
        self._apply_saved_storage_paths()
        self.registry = ModelRegistry(self.settings.models_dir / "registry.json")
        self.provider: BaseInferenceProvider = provider or LlamaCppServerProvider(
            binary_path=self.settings.llama_server_bin,
            host=self.settings.llama_host,
            port=find_free_localhost_port(self.settings.llama_port),
        )
        self.prompt_manager = PromptManager()

        self._embedder: Optional[BaseEmbeddingService] = embedder
        self._vector_store: Optional[FaissVectorStore] = None
        self._ingestion: Optional[DocumentIngestionService] = None
        self._folder_sync: Optional[FolderSyncService] = None
        self._rag_qa: Optional[RagQAService] = None
        self._rag_lock = threading.Lock()
        self._inference_lock = threading.Lock()

        self.active_config: Optional[InferenceConfig] = None
        self.last_load_ms: Optional[float] = None
        self._backend_proc = psutil.Process(os.getpid())
        psutil.cpu_percent(interval=None)

    @property
    def embedding_loaded(self) -> bool:
        return self._embedder is not None

    def _apply_saved_storage_paths(self) -> None:
        saved = self.db.get_setting("storage_paths")
        if not isinstance(saved, dict):
            return
        if saved.get("models_dir"):
            p = Path(saved["models_dir"])
            if p.is_dir():
                self.settings.models_dir = p
        if saved.get("embedding_model_dir"):
            ep = Path(saved["embedding_model_dir"])
            if ep.is_dir():
                self.settings.embedding_model_dir = ep

    def get_storage_paths(self) -> StoragePathsConfig:
        return StoragePathsConfig(
            data_dir=str(self.settings.data_dir),
            models_dir=str(self.settings.models_dir),
            embedding_model_dir=str(self.settings.embedding_model_dir),
            research_dir=str(self.settings.research_dir),
        )

    def update_storage_paths(
        self,
        *,
        models_dir: Optional[str] = None,
        embedding_model_dir: Optional[str] = None,
    ) -> StoragePathsConfig:
        if models_dir:
            target = Path(models_dir).expanduser().resolve()
            if not target.is_dir():
                raise FileNotFoundError(f"Models directory does not exist: {target}")
            self.settings.models_dir = target
            self.registry = ModelRegistry(self.settings.models_dir / "registry.json")
        if embedding_model_dir:
            ep = Path(embedding_model_dir).expanduser().resolve()
            if not ep.is_dir():
                raise FileNotFoundError(f"Embedding directory does not exist: {ep}")
            with self._rag_lock:
                self.settings.embedding_model_dir = ep
                self._embedder = None
                self._rag_qa = None
                self._ingestion = None
                self._folder_sync = None

        self.db.set_setting(
            "storage_paths",
            {
                "models_dir": str(self.settings.models_dir),
                "embedding_model_dir": str(self.settings.embedding_model_dir),
            },
        )
        return self.get_storage_paths()

    def import_gguf_model(
        self,
        file_path: str,
        *,
        base_checkpoint: Optional[str] = None,
        copy_to_models_dir: bool = False,
    ) -> ModelImportResponse:
        src = Path(file_path).expanduser().resolve()
        if not src.is_file():
            raise FileNotFoundError(f"GGUF file not found: {src}")
        if src.suffix.lower() != ".gguf":
            raise ValueError("Only .gguf model files can be imported.")

        target = src
        copied = False
        if copy_to_models_dir:
            self.settings.models_dir.mkdir(parents=True, exist_ok=True)
            disk = shutil.disk_usage(str(self.settings.models_dir))
            size = src.stat().st_size
            if size + (256 * 1024 * 1024) > disk.free:
                raise OSError(
                    f"Insufficient disk space to copy model ({size / 1024**3:.2f} GB required, "
                    f"{disk.free / 1024**3:.2f} GB free)."
                )
            dest = (self.settings.models_dir / src.name).resolve()
            if dest != src:
                shutil.copy2(src, dest)
                copied = True
            target = dest

        inferred_ckpt = base_checkpoint or (
            "Qwen/Qwen3-1.7B" if "qwen3-1.7b" in target.name.lower() else target.stem
        )
        spec = self.registry.register_gguf(target, base_checkpoint=inferred_ckpt)

        vm = psutil.virtual_memory()
        est_ram_bytes = int(spec.file_size_bytes * 1.35) + (512 * 1024 * 1024)
        ram_warning: Optional[str] = None
        if est_ram_bytes > vm.total * 0.85:
            ram_warning = (
                f"Model requires ~{est_ram_bytes / 1024**3:.1f} GB RAM, close to total system RAM "
                f"({vm.total / 1024**3:.1f} GB). Close other apps or prefer Q4_K_M / Q5_K_M."
            )
        elif est_ram_bytes > vm.available:
            ram_warning = (
                f"Model requires ~{est_ram_bytes / 1024**3:.1f} GB RAM, while only "
                f"{vm.available / 1024**3:.1f} GB is currently free. Close unused apps before loading."
            )
        return ModelImportResponse(model=spec, copied=copied, ram_warning=ram_warning)

    def get_readiness(self) -> ReadinessResponse:
        vm = psutil.virtual_memory()
        disk_target = self.settings.models_dir if self.settings.models_dir.exists() else self.settings.data_dir
        disk_target.mkdir(parents=True, exist_ok=True)
        disk = shutil.disk_usage(str(disk_target))

        llama_found = self.settings.llama_server_bin.is_file() or bool(
            shutil.which("llama-server") or shutil.which("llama-server.exe")
        )
        emb_dir = self.settings.embedding_model_dir
        emb_ready = emb_dir.is_dir() and any(
            (emb_dir / marker).is_file()
            for marker in ("config.json", "modules.json", "config_sentence_transformers.json")
        )
        models = [m for m in self.registry.list_models() if Path(m.file_path).is_file()]
        return ReadinessResponse(
            llama_server_found=llama_found,
            llama_server_path=str(self.settings.llama_server_bin),
            models_dir=str(self.settings.models_dir),
            models_count=len(models),
            embedding_model_ready=emb_ready,
            embedding_model_dir=str(emb_dir),
            total_ram_gb=round(vm.total / 1024**3, 2),
            available_ram_gb=round(vm.available / 1024**3, 2),
            free_disk_gb=round(disk.free / 1024**3, 2),
        )

    def get_preferences(self) -> AppPreferences:
        saved = self.db.get_setting("preferences")
        if saved:
            return AppPreferences.model_validate(saved)
        return AppPreferences(
            inference=InferenceConfig(
                ctx_size=self.settings.default_ctx_size,
                max_tokens=self.settings.default_max_tokens,
                temperature=self.settings.default_temperature,
                seed=self.settings.default_seed,
                threads=self.settings.default_threads,
                gpu_layers=self.settings.default_gpu_layers,
                disable_thinking=self.settings.disable_thinking,
            ),
            rag=RagConfig(
                enabled=True,
                top_k=self.settings.top_k,
                chunk_size=self.settings.chunk_size,
                chunk_overlap=self.settings.chunk_overlap,
                embedding_model=self.settings.embedding_model_id,
            ),
        )

    def save_preferences(self, prefs: AppPreferences) -> AppPreferences:
        self.db.set_setting("preferences", prefs.model_dump())
        return prefs

    def ensure_rag_stack(self) -> tuple[BaseEmbeddingService, FaissVectorStore, DocumentIngestionService, RagQAService]:
        """Lazily initialize offline embedding model + FAISS index on first document/RAG request."""
        with self._rag_lock:
            if self._embedder is None:
                if not self.settings.embedding_model_dir.is_dir():
                    raise FileNotFoundError(
                        f"Offline embedding model not found at {self.settings.embedding_model_dir}. "
                        "Run scripts/download_embedding_model.py first."
                    )
                emb = LocalEmbeddingService(
                    self.settings.embedding_model_dir,
                    device="cpu",
                    local_files_only=True,
                )
                emb.preload()
                self._embedder = emb
            if self._vector_store is None:
                self._vector_store = FaissVectorStore(
                    self.settings.data_dir / "indexes",
                    dimension=self._embedder.dimension,
                )
            prefs = self.get_preferences()
            chunk_cfg = ChunkingConfig(
                chunk_size=prefs.rag.chunk_size,
                chunk_overlap=prefs.rag.chunk_overlap,
            )
            if self._ingestion is None:
                self._ingestion = DocumentIngestionService(
                    db=self.db,
                    embedder=self._embedder,
                    vector_store=self._vector_store,
                    documents_dir=self.settings.data_dir / "documents",
                    chunking_config=chunk_cfg,
                )
            else:
                self._ingestion.chunking_config = chunk_cfg
                self._ingestion.chunker.config = chunk_cfg
            if self._folder_sync is None:
                self._folder_sync = FolderSyncService(
                    db=self.db,
                    embedder=self._embedder,
                    vector_store=self._vector_store,
                    ingestion=self._ingestion,
                    chunking_config=chunk_cfg,
                )
            else:
                self._folder_sync.chunking_config = chunk_cfg
                self._folder_sync.chunker.config = chunk_cfg
            if self._rag_qa is None:
                self._rag_qa = RagQAService(
                    provider=self.provider,
                    db=self.db,
                    embedder=self._embedder,
                    vector_store=self._vector_store,
                    prompt_manager=self.prompt_manager,
                )
            return self._embedder, self._vector_store, self._ingestion, self._rag_qa

    def ensure_folder_service(self) -> FolderSyncService:
        self.ensure_rag_stack()
        assert self._folder_sync is not None
        return self._folder_sync

    def scan_local_models(self) -> list[ModelSpec]:
        """Discover any unregistered .gguf files inside models/ and register with SHA-256."""
        self.settings.models_dir.mkdir(parents=True, exist_ok=True)
        existing_paths = {
            str(Path(m.file_path).resolve()).lower() for m in self.registry.list_models()
        }
        for gguf in sorted(self.settings.models_dir.glob("*.gguf")):
            resolved = str(gguf.resolve()).lower()
            if resolved in existing_paths:
                continue
            try:
                base_ckpt = "Qwen/Qwen3-1.7B" if "qwen3-1.7b" in gguf.name.lower() else gguf.stem
                self.registry.register_gguf(gguf, base_checkpoint=base_ckpt)
            except (OSError, ValueError):
                continue
        # Filter out entries whose files were deleted from disk
        return [m for m in self.registry.list_models() if Path(m.file_path).is_file()]

    def load_model(self, model_id: str, config: Optional[InferenceConfig] = None) -> tuple[ModelSpec, float]:
        spec = self.registry.get_model(model_id)
        if spec is None:
            raise FileNotFoundError(f"Model '{model_id}' is not registered.")
        eff_cfg = config or self.get_preferences().inference
        with self._inference_lock:
            load_ms = self.provider.load_model(spec, eff_cfg)
            self.active_config = eff_cfg
            self.last_load_ms = load_ms
        return spec, load_ms

    def unload_model(self) -> None:
        with self._inference_lock:
            self.provider.unload_model()
            self.active_config = None

    def get_live_telemetry(self) -> LiveTelemetryResponse:
        vm = psutil.virtual_memory()
        sys_cpu = psutil.cpu_percent(interval=None)
        inf_pid = self.provider.process_pid

        excluded = (
            _collect_subtree_pids(inf_pid)
            if (inf_pid is not None and inf_pid != self._backend_proc.pid)
            else set()
        )
        backend_rss_mb, _ = _process_tree_memory_mb(self._backend_proc, exclude_pids=excluded)

        inf_rss_mb: Optional[float] = None
        inf_cpu: Optional[float] = None
        if inf_pid is not None:
            try:
                inf_proc = psutil.Process(inf_pid)
                if inf_proc.is_running():
                    inf_rss_mb, _ = _process_tree_memory_mb(inf_proc)
                    inf_cpu = round(inf_proc.cpu_percent(interval=None), 2)
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass

        gpus = query_nvidia_gpus()
        gpu = gpus[0] if gpus else None

        active = self.provider.active_model
        return LiveTelemetryResponse(
            system_cpu_percent=round(sys_cpu, 2),
            system_ram_used_mb=round(vm.used / BYTES_PER_MB, 2),
            system_ram_total_mb=round(vm.total / BYTES_PER_MB, 2),
            system_ram_available_mb=round(vm.available / BYTES_PER_MB, 2),
            system_ram_percent=round(vm.percent, 2),
            backend_rss_mb=round(backend_rss_mb, 2),
            inference_pid=inf_pid,
            inference_rss_mb=round(inf_rss_mb, 2) if inf_rss_mb is not None else None,
            inference_cpu_percent=inf_cpu,
            gpu_name=gpu.name if gpu else None,
            gpu_utilization_percent=gpu.utilization_percent if gpu else None,
            gpu_vram_used_mb=gpu.vram_used_mb if gpu else None,
            gpu_vram_total_mb=gpu.vram_total_mb if gpu else None,
            active_model_id=active.model_id if active else None,
            active_quantization=active.quantization if active else None,
            last_model_load_ms=self.last_load_ms,
        )

    def shutdown(self) -> None:
        self.unload_model()
