/**
 * Runtime bridge between the React UI and Tauri v2 desktop shell.
 * Falls back cleanly to standard browser behavior during web development.
 */

export interface BackendConnectionConfig {
  baseUrl: string;
  authToken: string | null;
  isDesktop: boolean;
}

interface TauriInternals {
  invoke: <T>(cmd: string, args?: Record<string, unknown>) => Promise<T>;
}

declare global {
  interface Window {
    __TAURI_INTERNALS__?: TauriInternals;
  }
}

let runtimeConfig: BackendConnectionConfig = {
  baseUrl: "",
  authToken: null,
  isDesktop: false,
};

export function isTauriDesktop(): boolean {
  return typeof window !== "undefined" && typeof window.__TAURI_INTERNALS__?.invoke === "function";
}

export function getBackendConfig(): BackendConnectionConfig {
  return runtimeConfig;
}

export function buildApiUrl(path: string): string {
  const normalized = path.startsWith("/") ? path : `/${path}`;
  return `${runtimeConfig.baseUrl}${normalized}`;
}

export function buildAuthHeaders(extra?: Record<string, string>): Record<string, string> {
  const headers: Record<string, string> = { ...(extra ?? {}) };
  if (runtimeConfig.authToken) {
    headers["X-LocalMind-Token"] = runtimeConfig.authToken;
  }
  return headers;
}

export function buildDownloadUrl(path: string): string {
  const base = buildApiUrl(path);
  if (!runtimeConfig.authToken) return base;
  const sep = base.includes("?") ? "&" : "?";
  return `${base}${sep}token=${encodeURIComponent(runtimeConfig.authToken)}`;
}

async function tauriInvoke<T>(cmd: string, args?: Record<string, unknown>): Promise<T> {
  if (!window.__TAURI_INTERNALS__?.invoke) {
    throw new Error("Tauri runtime not available.");
  }
  return window.__TAURI_INTERNALS__.invoke<T>(cmd, args);
}

/**
 * Resolve backend connection info (dynamic localhost port + session token in Tauri)
 * and wait for /api/health to report ready.
 */
export async function initializeDesktopRuntime(
  onStatus?: (msg: string) => void
): Promise<BackendConnectionConfig> {
  if (isTauriDesktop()) {
    onStatus?.("Connecting to managed local AI backend...");
    const cfg = await tauriInvoke<{ base_url: string; auth_token: string }>("get_backend_config");
    runtimeConfig = {
      baseUrl: cfg.base_url.replace(/\/$/, ""),
      authToken: cfg.auth_token || null,
      isDesktop: true,
    };
  } else {
    runtimeConfig = {
      baseUrl: "",
      authToken: null,
      isDesktop: false,
    };
  }

  onStatus?.("Waiting for local backend health check...");
  const deadline = Date.now() + 25_000;
  let lastError = "Local backend did not respond.";

  while (Date.now() < deadline) {
    try {
      const resp = await fetch(buildApiUrl("/api/health"), {
        headers: buildAuthHeaders(),
      });
      if (resp.ok) {
        return runtimeConfig;
      }
      lastError = `Backend health check returned HTTP ${resp.status}`;
    } catch (err) {
      lastError = err instanceof Error ? err.message : String(err);
    }
    await new Promise((r) => setTimeout(r, 350));
  }

  throw new Error(
    `Could not connect to LocalMind AI backend (${lastError}). Ensure the local backend service is running.`
  );
}

/** Open a native OS file picker (Tauri only) for selecting a local .gguf model file. */
export async function pickLocalGgufFile(): Promise<string | null> {
  if (!isTauriDesktop()) return null;
  const result = await tauriInvoke<string | string[] | null>("plugin:dialog|open", {
    options: {
      title: "Select Local GGUF Model File",
      multiple: false,
      directory: false,
      filters: [{ name: "GGUF Language Models", extensions: ["gguf"] }],
    },
  });
  return typeof result === "string" ? result : null;
}

/** Open a native OS folder picker (Tauri only) for models or offline embedding directories. */
export async function pickLocalDirectory(title: string): Promise<string | null> {
  if (!isTauriDesktop()) return null;
  const result = await tauriInvoke<string | string[] | null>("plugin:dialog|open", {
    options: {
      title,
      multiple: false,
      directory: true,
    },
  });
  return typeof result === "string" ? result : null;
}

/** Open a native OS multi-file picker (Tauri only) for PDF/DOCX/TXT/MD knowledge base docs. */
export async function pickLocalDocuments(): Promise<string[] | null> {
  if (!isTauriDesktop()) return null;
  const result = await tauriInvoke<string | string[] | null>("plugin:dialog|open", {
    options: {
      title: "Import Local Documents into Knowledge Base",
      multiple: true,
      directory: false,
      filters: [{ name: "Supported Documents", extensions: ["pdf", "docx", "txt", "md", "csv", "json"] }],
    },
  });
  if (Array.isArray(result)) return result;
  return typeof result === "string" ? [result] : null;
}

/** Apply native WebView zoom in Tauri v2 (falls back to CSS zoom in browser dev mode). */
export async function applyAppZoom(percent: number): Promise<void> {
  const clamped = Math.max(75, Math.min(200, percent));
  const scale = clamped / 100;
  if (isTauriDesktop()) {
    try {
      await tauriInvoke<number>("set_app_zoom", { scale });
      document.documentElement.style.zoom = "";
      return;
    } catch {
      // fallback to CSS zoom if native command unavailable
    }
  }
  document.documentElement.style.zoom = String(scale);
}

/** Open a user-authorized local directory in OS file explorer (Tauri desktop only). */
export async function openFolderInExplorer(path: string): Promise<boolean> {
  if (!isTauriDesktop()) return false;
  await tauriInvoke<void>("open_folder_in_explorer", { path });
  return true;
}
