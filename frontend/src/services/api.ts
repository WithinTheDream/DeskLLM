import type {
  AppPreferences,
  ChatMessageRecord,
  Conversation,
  DocumentRecord,
  ExperimentDetailResponse,
  ExperimentSummaryItem,
  FolderImportOneTimeResult,
  FolderSyncSummary,
  HardwareProfile,
  HealthStatus,
  InferenceConfig,
  IngestionResult,
  KnowledgeScope,
  LinkedFolderRecord,
  LiveTelemetry,
  ModelImportResponse,
  ModelsStatus,
  ReadinessStatus,
  SearchHit,
  SourceCitation,
  StoragePathsConfig,
} from "../types/api";
import { buildApiUrl, buildAuthHeaders, buildDownloadUrl } from "./desktop";

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = buildAuthHeaders(
    init?.headers instanceof Headers
      ? Object.fromEntries(init.headers.entries())
      : (init?.headers as Record<string, string> | undefined)
  );
  const resp = await fetch(buildApiUrl(path), { ...init, headers });
  if (!resp.ok) {
    let detail = `HTTP ${resp.status}`;
    try {
      const body = await resp.json();
      if (body?.detail) detail = String(body.detail);
    } catch {
      // ignore non-json error body
    }
    throw new Error(detail);
  }
  return resp.json() as Promise<T>;
}

export const api = {
  getHealth: () => requestJson<HealthStatus>("/api/health"),
  getHardware: () => requestJson<HardwareProfile>("/api/system/hardware"),
  getTelemetry: () => requestJson<LiveTelemetry>("/api/system/telemetry"),
  getReadiness: () => requestJson<ReadinessStatus>("/api/system/readiness"),
  getSettings: () => requestJson<AppPreferences>("/api/settings"),
  saveSettings: (prefs: AppPreferences) =>
    requestJson<AppPreferences>("/api/settings", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(prefs),
    }),

  getModels: () => requestJson<ModelsStatus>("/api/models"),
  scanModels: () => requestJson<ModelsStatus>("/api/models/scan", { method: "POST" }),
  loadModel: (model_id: string, config?: InferenceConfig) =>
    requestJson<{ status: string; load_time_ms: number }>("/api/models/load", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ model_id, config }),
    }),
  unloadModel: () => requestJson<{ status: string }>("/api/models/unload", { method: "POST" }),
  importModel: (payload: {
    file_path: string;
    base_checkpoint?: string;
    copy_to_models_dir?: boolean;
  }) =>
    requestJson<ModelImportResponse>("/api/models/import", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  getStoragePaths: () => requestJson<StoragePathsConfig>("/api/models/storage"),
  updateStoragePaths: (payload: { models_dir?: string; embedding_model_dir?: string }) =>
    requestJson<StoragePathsConfig>("/api/models/storage", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  listDocuments: (standaloneOnly = false) =>
    requestJson<DocumentRecord[]>(
      `/api/documents${standaloneOnly ? "?standalone_only=true" : ""}`
    ),
  uploadDocument: (file: File, title?: string) => {
    const form = new FormData();
    form.append("file", file);
    if (title) form.append("title", title);
    return requestJson<IngestionResult>("/api/documents/upload", {
      method: "POST",
      body: form,
    });
  },
  importDocumentPath: (file_path: string, title?: string) =>
    requestJson<IngestionResult>("/api/documents/import-path", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ file_path, title }),
    }),
  importFolderOneTime: (payload: {
    root_path: string;
    include_subfolders: boolean;
    allowed_extensions: string[];
    max_file_size_mb: number;
    copy_files: boolean;
  }) =>
    requestJson<FolderImportOneTimeResult>("/api/documents/import-folder", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  listFolders: () => requestJson<LinkedFolderRecord[]>("/api/folders"),
  authorizeFolder: (payload: {
    root_path: string;
    name?: string;
    include_subfolders: boolean;
    auto_sync: boolean;
    allowed_extensions: string[];
    max_file_size_mb: number;
    excluded_dirs?: string[];
    excluded_patterns?: string[];
  }) =>
    requestJson<FolderSyncSummary>("/api/folders", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  listFolderDocuments: (folderId: string) =>
    requestJson<DocumentRecord[]>(`/api/folders/${encodeURIComponent(folderId)}/documents`),
  syncFolder: (folderId: string) =>
    requestJson<FolderSyncSummary>(`/api/folders/${encodeURIComponent(folderId)}/sync`, {
      method: "POST",
    }),
  updateFolder: (
    folderId: string,
    payload: {
      include_subfolders?: boolean;
      auto_sync?: boolean;
      paused?: boolean;
      allowed_extensions?: string[];
      max_file_size_mb?: number;
      excluded_dirs?: string[];
      excluded_patterns?: string[];
    }
  ) =>
    requestJson<LinkedFolderRecord>(`/api/folders/${encodeURIComponent(folderId)}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  revokeFolder: (folderId: string) =>
    requestJson<{ status: string }>(`/api/folders/${encodeURIComponent(folderId)}`, {
      method: "DELETE",
    }),
  searchDocuments: (q: string, topK = 4) =>
    requestJson<SearchHit[]>(`/api/documents/search?q=${encodeURIComponent(q)}&top_k=${topK}`),
  deleteDocument: (documentId: string) =>
    requestJson<{ status: string }>(`/api/documents/${encodeURIComponent(documentId)}`, {
      method: "DELETE",
    }),
  reindexDocuments: () =>
    requestJson<{ status: string; chunks_indexed: number; elapsed_ms: number }>(
      "/api/documents/reindex",
      { method: "POST" }
    ),

  listConversations: () => requestJson<Conversation[]>("/api/conversations"),
  createConversation: (title = "New Chat") =>
    requestJson<Conversation>("/api/conversations", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ title }),
    }),
  getMessages: (conversationId: string) =>
    requestJson<ChatMessageRecord[]>(
      `/api/conversations/${encodeURIComponent(conversationId)}/messages`
    ),
  clearConversation: (conversationId: string) =>
    requestJson<{ status: string }>(
      `/api/conversations/${encodeURIComponent(conversationId)}/clear`,
      { method: "POST" }
    ),
  deleteConversation: (conversationId: string) =>
    requestJson<{ status: string }>(
      `/api/conversations/${encodeURIComponent(conversationId)}`,
      { method: "DELETE" }
    ),

  listExperiments: () => requestJson<ExperimentSummaryItem[]>("/api/research/experiments"),
  getExperiment: (experimentId: string) =>
    requestJson<ExperimentDetailResponse>(
      `/api/research/experiments/${encodeURIComponent(experimentId)}`
    ),
  getExportUrl: (experimentId: string, fmt: "csv" | "json" | "rubric") =>
    buildDownloadUrl(`/api/research/experiments/${encodeURIComponent(experimentId)}/export/${fmt}`),
};

export interface StreamChatCallbacks {
  onMeta?: (meta: {
    rag_enabled: boolean;
    retrieval_ms: number;
    citations: SourceCitation[];
    model_id: string | null;
    quantization: string | null;
  }) => void;
  onToken: (token: string) => void;
  onDone: (message: ChatMessageRecord) => void;
  onError: (detail: string) => void;
}

export async function streamChatMessage(
  payload: {
    conversation_id: string;
    message: string;
    rag_enabled: boolean;
    top_k?: number;
    regenerate?: boolean;
    knowledge_scope?: KnowledgeScope;
  },
  callbacks: StreamChatCallbacks,
  signal?: AbortSignal
): Promise<void> {
  const resp = await fetch(buildApiUrl("/api/chat/stream"), {
    method: "POST",
    headers: buildAuthHeaders({ "Content-Type": "application/json" }),
    body: JSON.stringify(payload),
    signal,
  });

  if (!resp.ok || !resp.body) {
    let detail = `HTTP ${resp.status}`;
    try {
      const errBody = await resp.json();
      if (errBody?.detail) detail = String(errBody.detail);
    } catch {
      // ignore
    }
    callbacks.onError(detail);
    return;
  }

  const reader = resp.body.getReader();
  const decoder = new TextDecoder("utf-8");
  let buffer = "";
  let currentEvent = "message";

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    const parts = buffer.split("\n\n");
    buffer = parts.pop() || "";

    for (const block of parts) {
      let dataStr = "";
      currentEvent = "message";
      for (const line of block.split("\n")) {
        if (line.startsWith("event:")) {
          currentEvent = line.slice(6).trim();
        } else if (line.startsWith("data:")) {
          dataStr += line.slice(5).trim();
        }
      }
      if (!dataStr) continue;
      const parsed = JSON.parse(dataStr);
      if (currentEvent === "meta") {
        callbacks.onMeta?.(parsed);
      } else if (currentEvent === "token") {
        callbacks.onToken(parsed.token || "");
      } else if (currentEvent === "done") {
        callbacks.onDone(parsed.message);
      } else if (currentEvent === "error") {
        callbacks.onError(parsed.detail || "Unknown streaming error.");
      }
    }
  }
}
