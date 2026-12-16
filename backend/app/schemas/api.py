"""API request and response schemas for LocalMind AI REST & SSE endpoints."""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field

from app.schemas.inference import InferenceConfig, ModelSpec
from app.schemas.rag import RagConfig, SourceCitation


class AppPreferences(BaseModel):
    """User-configurable default inference and RAG parameters persisted in SQLite."""

    inference: InferenceConfig = Field(default_factory=InferenceConfig)
    rag: RagConfig = Field(default_factory=RagConfig)


class HealthResponse(BaseModel):
    status: str = "ok"
    app_version: str
    offline_only: bool = True
    bound_host: str
    model_loaded: bool
    active_model_id: Optional[str] = None
    active_quantization: Optional[str] = None
    documents_count: int
    chunks_count: int
    embedding_loaded: bool


class LiveTelemetryResponse(BaseModel):
    system_cpu_percent: float
    system_ram_used_mb: float
    system_ram_total_mb: float
    system_ram_available_mb: float
    system_ram_percent: float
    backend_rss_mb: float
    inference_pid: Optional[int] = None
    inference_rss_mb: Optional[float] = None
    inference_cpu_percent: Optional[float] = None
    gpu_name: Optional[str] = None
    gpu_utilization_percent: Optional[float] = None
    gpu_vram_used_mb: Optional[float] = None
    gpu_vram_total_mb: Optional[float] = None
    active_model_id: Optional[str] = None
    active_quantization: Optional[str] = None
    last_model_load_ms: Optional[float] = None


class ModelLoadRequest(BaseModel):
    model_id: str
    config: Optional[InferenceConfig] = None


class ModelsStatusResponse(BaseModel):
    models: list[ModelSpec]
    active_model: Optional[ModelSpec] = None
    active_config: Optional[InferenceConfig] = None
    last_load_ms: Optional[float] = None
    engine_name: str
    engine_version: Optional[str] = None


class ConversationCreateRequest(BaseModel):
    title: str = "New Chat"


class KnowledgeScope(BaseModel):
    """Explicit per-conversation knowledge source selection."""

    mode: str = Field(default="all", description="none | all | selected")
    document_ids: list[str] = Field(default_factory=list)
    folder_ids: list[str] = Field(default_factory=list)


class ChatStreamRequest(BaseModel):
    conversation_id: str
    message: str = Field(..., min_length=1, max_length=16000)
    rag_enabled: bool = True
    top_k: Optional[int] = Field(default=None, ge=1, le=20)
    inference_config: Optional[InferenceConfig] = None
    regenerate: bool = False
    knowledge_scope: Optional[KnowledgeScope] = None


class SearchHitResponse(BaseModel):
    citation: SourceCitation
    full_text: str


class StoragePathsConfig(BaseModel):
    """Configurable local directories for models and offline embeddings."""

    data_dir: str
    models_dir: str
    embedding_model_dir: str
    research_dir: str


class StoragePathsUpdateRequest(BaseModel):
    models_dir: Optional[str] = None
    embedding_model_dir: Optional[str] = None


class ModelImportRequest(BaseModel):
    file_path: str
    base_checkpoint: Optional[str] = None
    copy_to_models_dir: bool = False


class ModelImportResponse(BaseModel):
    model: ModelSpec
    copied: bool
    ram_warning: Optional[str] = None


class ReadinessResponse(BaseModel):
    llama_server_found: bool
    llama_server_path: str
    models_dir: str
    models_count: int
    embedding_model_ready: bool
    embedding_model_dir: str
    total_ram_gb: float
    available_ram_gb: float
    free_disk_gb: float


class DocumentImportPathRequest(BaseModel):
    file_path: str
    title: Optional[str] = None
    source: str = "Local Import"


class FolderAuthorizeRequest(BaseModel):
    root_path: str
    name: Optional[str] = None
    include_subfolders: bool = True
    auto_sync: bool = False
    allowed_extensions: list[str] = Field(
        default_factory=lambda: [".pdf", ".docx", ".txt", ".md"]
    )
    max_file_size_mb: int = Field(default=50, ge=1, le=200)
    excluded_dirs: Optional[list[str]] = None
    excluded_patterns: Optional[list[str]] = None


class FolderUpdateRequest(BaseModel):
    include_subfolders: Optional[bool] = None
    auto_sync: Optional[bool] = None
    paused: Optional[bool] = None
    allowed_extensions: Optional[list[str]] = None
    max_file_size_mb: Optional[int] = Field(default=None, ge=1, le=200)
    excluded_dirs: Optional[list[str]] = None
    excluded_patterns: Optional[list[str]] = None


class FolderImportOneTimeRequest(BaseModel):
    root_path: str
    include_subfolders: bool = True
    allowed_extensions: list[str] = Field(
        default_factory=lambda: [".pdf", ".docx", ".txt", ".md"]
    )
    max_file_size_mb: int = Field(default=50, ge=1, le=200)
    copy_files: bool = False
