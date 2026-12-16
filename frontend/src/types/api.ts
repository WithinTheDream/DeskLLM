export interface HealthStatus {
  status: string;
  app_version: string;
  offline_only: boolean;
  bound_host: string;
  model_loaded: boolean;
  active_model_id: string | null;
  active_quantization: string | null;
  documents_count: number;
  chunks_count: number;
  embedding_loaded: boolean;
}

export interface HardwareProfile {
  captured_at_utc: string;
  app_version: string;
  os_name: string;
  os_release: string;
  os_version: string;
  architecture: string;
  python_version: string;
  cpu_model: string;
  cpu_physical_cores: number;
  cpu_logical_threads: number;
  ram_total_gb: number;
  ram_available_gb: number;
  gpus: {
    name: string;
    vram_total_mb: number;
    vram_used_mb: number | null;
    driver_version: string | null;
    utilization_percent: number | null;
  }[];
  workspace_disk: {
    mount_point: string;
    total_gb: number;
    free_gb: number;
  };
}

export interface LiveTelemetry {
  system_cpu_percent: number;
  system_ram_used_mb: number;
  system_ram_total_mb: number;
  system_ram_available_mb: number;
  system_ram_percent: number;
  backend_rss_mb: number;
  inference_pid: number | null;
  inference_rss_mb: number | null;
  inference_cpu_percent: number | null;
  gpu_name: string | null;
  gpu_utilization_percent: number | null;
  gpu_vram_used_mb: number | null;
  gpu_vram_total_mb: number | null;
  active_model_id: string | null;
  active_quantization: string | null;
  last_model_load_ms: number | null;
}

export interface ModelSpec {
  model_id: string;
  display_name: string;
  base_checkpoint: string;
  quantization: string;
  file_path: string;
  file_size_bytes: number;
  sha256: string;
  context_length: number;
  license: string;
  notes: string;
}

export interface InferenceConfig {
  ctx_size: number;
  max_tokens: number;
  temperature: number;
  top_p: number;
  seed: number;
  threads: number;
  gpu_layers: number;
  disable_thinking: boolean;
  use_mmap: boolean;
}

export interface RagConfig {
  enabled: boolean;
  top_k: number;
  min_score: number;
  chunk_size: number;
  chunk_overlap: number;
  embedding_model: string;
}

export interface AppPreferences {
  inference: InferenceConfig;
  rag: RagConfig;
}

export interface ModelsStatus {
  models: ModelSpec[];
  active_model: ModelSpec | null;
  active_config: InferenceConfig | null;
  last_load_ms: number | null;
  engine_name: string;
  engine_version: string | null;
}

export interface DocumentRecord {
  document_id: string;
  title: string;
  filename: string;
  file_path: string;
  file_type: string;
  sha256: string;
  file_size_bytes: number;
  page_count: number;
  char_count: number;
  chunk_count: number;
  source: string;
  version: string;
  publication_date: string;
  folder_id: string | null;
  file_mtime: number | null;
  source_mode: string;
  created_at_utc: string;
}

export interface LinkedFolderRecord {
  folder_id: string;
  name: string;
  root_path: string;
  include_subfolders: boolean;
  auto_sync: boolean;
  paused: boolean;
  allowed_extensions: string[];
  max_file_size_mb: number;
  excluded_dirs: string[];
  excluded_patterns: string[];
  status: string;
  supported_files_count: number;
  indexed_files_count: number;
  last_scan_utc: string | null;
  last_error: string | null;
  created_at_utc: string;
}

export interface FolderSyncSummary {
  folder: LinkedFolderRecord;
  discovered_files: number;
  added_files: number;
  updated_files: number;
  removed_files: number;
  unchanged_files: number;
  skipped_files: number;
  failed_files: string[];
  elapsed_ms: number;
}

export interface FolderImportOneTimeResult {
  folder_name: string;
  discovered_files: number;
  imported_files: number;
  duplicate_files: number;
  skipped_files: number;
  failed_files: string[];
  copied_to_store: boolean;
  elapsed_ms: number;
}

export interface KnowledgeScope {
  mode: "none" | "all" | "selected";
  document_ids: string[];
  folder_ids: string[];
}

export interface IngestionResult {
  document: DocumentRecord;
  duplicate: boolean;
  parse_ms: number;
  chunk_ms: number;
  embed_ms: number;
  index_ms: number;
  total_ms: number;
}

export interface SourceCitation {
  citation_index: number;
  document_id: string;
  document_title: string;
  chunk_id: string;
  page_number: number | null;
  section_title: string | null;
  score: number;
  excerpt: string;
}

export interface SearchHit {
  citation: SourceCitation;
  full_text: string;
}

export interface StoragePathsConfig {
  data_dir: string;
  models_dir: string;
  embedding_model_dir: string;
  research_dir: string;
}

export interface ModelImportResponse {
  model: ModelSpec;
  copied: boolean;
  ram_warning: string | null;
}

export interface ReadinessStatus {
  llama_server_found: boolean;
  llama_server_path: string;
  models_dir: string;
  models_count: number;
  embedding_model_ready: boolean;
  embedding_model_dir: string;
  total_ram_gb: number;
  available_ram_gb: number;
  free_disk_gb: number;
}

export interface InferenceTimings {
  model_load_ms: number | null;
  ttft_ms: number | null;
  prompt_ms: number | null;
  prompt_tokens: number;
  prompt_tps: number | null;
  generation_ms: number | null;
  completion_tokens: number;
  generation_tps: number | null;
  total_ms: number;
}

export interface ResourceSummary {
  sample_count: number;
  duration_ms: number;
  system_cpu_mean_percent: number;
  system_cpu_peak_percent: number;
  system_ram_mean_mb: number;
  system_ram_peak_mb: number;
  backend_rss_mean_mb: number;
  backend_rss_peak_mb: number;
  inference_pid: number | null;
  inference_rss_mean_mb: number | null;
  inference_rss_peak_mb: number | null;
}

export interface Conversation {
  conversation_id: string;
  title: string;
  created_at_utc: string;
  updated_at_utc: string;
  message_count: number;
}

export interface ChatMessageRecord {
  message_id: string;
  conversation_id: string;
  role: "user" | "assistant";
  content: string;
  model_id: string | null;
  quantization: string | null;
  rag_enabled: boolean;
  citations: SourceCitation[];
  timings: InferenceTimings | null;
  resources: ResourceSummary | null;
  retrieval_ms: number | null;
  end_to_end_ms: number | null;
  created_at_utc: string;
}

export interface ExperimentSummaryItem {
  experiment_id: string;
  created_at_utc: string | null;
  dataset_id: string | null;
  total_steady_runs: number;
  failures_count: number;
  configs_count: number;
  pareto_frontier: string[];
}

export interface ConfigSummaryRow {
  config_id: string;
  quantization: string;
  rag_enabled: boolean;
  model_file_size_gb: number;
  runs_count: number;
  token_f1_mean: number | null;
  abstention_accuracy: number | null;
  recall_at_k: number | null;
  mrr: number | null;
  citation_doc_accuracy: number | null;
  retrieval_ms_mean: number | null;
  ttft_ms_mean: number | null;
  prompt_tokens_mean: number | null;
  completion_tokens_mean: number | null;
  generation_tps_mean: number | null;
  end_to_end_ms_mean: number | null;
  inference_peak_ram_mb: number | null;
  backend_peak_ram_mb: number | null;
  total_app_peak_ram_mb: number | null;
  inference_ram_reduction_pct_vs_ref: number | null;
  is_pareto_optimal: boolean;
}

export interface ExperimentDetailResponse {
  experiment_id: string;
  manifest: Record<string, unknown> | null;
  report: {
    total_steady_runs: number;
    total_warmup_runs: number;
    failures_count: number;
    configuration_summaries: ConfigSummaryRow[];
    rag_paired_comparisons: {
      quantization: string;
      paired_token_f1: { mean_diff_b_minus_a: number | null; p_value: number | null; n_pairs: number };
      paired_end_to_end_ms: { mean_diff_b_minus_a: number | null; p_value: number | null; n_pairs: number };
      rag_backend_ram_overhead_mb: number | null;
      rag_total_ram_overhead_mb: number | null;
    }[];
    pareto_frontier: string[];
    methodological_note: string;
  };
}
