import { useCallback, useEffect, useState } from "react";
import {
  Activity,
  BookOpen,
  Cpu,
  FlaskConical,
  Loader2,
  MessageSquare,
  Moon,
  PanelLeftClose,
  PanelLeftOpen,
  RefreshCw,
  Settings,
  Sun,
} from "lucide-react";
import { api } from "./services/api";
import { initializeDesktopRuntime } from "./services/desktop";
import { useAppearance } from "./hooks/useAppearance";
import { useI18n } from "./i18n";
import { Button, StatusDot, ToastStack, type ToastItem } from "./components/ui";
import type { HealthStatus, ModelsStatus } from "./types/api";
import { ChatPage } from "./pages/ChatPage";
import { DocumentsPage } from "./pages/DocumentsPage";
import { ModelsPage } from "./pages/ModelsPage";
import { MonitorPage } from "./pages/MonitorPage";
import { ResultsPage } from "./pages/ResultsPage";
import { SettingsPage } from "./pages/SettingsPage";

type NavKey = "chat" | "documents" | "models" | "monitor" | "results" | "settings";

function DeskLLMMark() {
  return (
    <svg
      width="18"
      height="18"
      viewBox="0 0 24 24"
      fill="none"
      aria-hidden="true"
      className="shrink-0"
    >
      <rect
        x="2.5"
        y="2.5"
        width="19"
        height="19"
        rx="5"
        stroke="currentColor"
        strokeWidth="1.75"
      />
      <path
        d="M8 8.5h3.2c2.2 0 3.8 1.5 3.8 3.5s-1.6 3.5-3.8 3.5H8V8.5Z"
        stroke="currentColor"
        strokeWidth="1.6"
        strokeLinejoin="round"
      />
      <circle cx="16.8" cy="15.5" r="1.25" fill="currentColor" />
    </svg>
  );
}

export function App() {
  const appearance = useAppearance();
  const { lang, setLang, t } = useI18n();
  const [nav, setNav] = useState<NavKey>("chat");
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [modelsStatus, setModelsStatus] = useState<ModelsStatus | null>(null);
  const [bootState, setBootState] = useState<"loading" | "ready" | "error">("loading");
  const [bootStatus, setBootStatus] = useState(t.nav.startingEngine);
  const [bootError, setBootError] = useState<string | null>(null);
  const [toasts, setToasts] = useState<ToastItem[]>([]);
  const [isNarrowViewport, setIsNarrowViewport] = useState<boolean>(() =>
    typeof window !== "undefined" ? window.matchMedia("(max-width: 820px)").matches : false
  );
  const [narrowExpanded, setNarrowExpanded] = useState(false);

  useEffect(() => {
    const mq = window.matchMedia("(max-width: 820px)");
    const onChange = (e: MediaQueryListEvent) => {
      setIsNarrowViewport(e.matches);
      if (e.matches) setNarrowExpanded(false);
    };
    setIsNarrowViewport(mq.matches);
    mq.addEventListener("change", onChange);
    return () => mq.removeEventListener("change", onChange);
  }, []);

  const notify = useCallback((kind: ToastItem["kind"], text: string) => {
    const id = `t_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`;
    setToasts((prev) => [...prev.slice(-3), { id, kind, text }]);
    if (kind === "ok") {
      setTimeout(() => {
        setToasts((prev) => prev.filter((item) => item.id !== id));
      }, 3600);
    }
  }, []);

  const dismissToast = useCallback((id: string) => {
    setToasts((prev) => prev.filter((item) => item.id !== id));
  }, []);

  const refreshGlobal = useCallback(async () => {
    try {
      const [h, m] = await Promise.all([api.getHealth(), api.getModels()]);
      setHealth(h);
      setModelsStatus(m);
    } catch {
      // ignore transient poll failures
    }
  }, []);

  const bootBackend = useCallback(async () => {
    setBootState("loading");
    setBootError(null);
    try {
      await initializeDesktopRuntime(setBootStatus);
      await refreshGlobal();
      setBootState("ready");
    } catch (err) {
      setBootError(err instanceof Error ? err.message : "Backend initialization failed.");
      setBootState("error");
    }
  }, [refreshGlobal]);

  useEffect(() => {
    void bootBackend();
  }, [bootBackend]);

  if (bootState !== "ready") {
    return (
      <div className="flex h-full w-full items-center justify-center p-6">
        <div className="glass-popover w-full max-w-sm rounded-[12px] p-6 text-center space-y-4">
          <div className="inline-flex items-center justify-center gap-2 text-[15px] font-semibold">
            <DeskLLMMark />
            <span>DeskLLM</span>
          </div>
          {bootState === "loading" ? (
            <div className="flex flex-col items-center gap-2.5 py-2">
              <Loader2 className="w-4 h-4 animate-spin" style={{ color: "var(--fg-secondary)" }} />
              <p className="text-[12.5px]" style={{ color: "var(--fg-secondary)" }}>
                {bootStatus}
              </p>
            </div>
          ) : (
            <div className="space-y-3">
              <p
                className="rounded-[8px] px-3 py-2.5 text-[12px] text-left leading-relaxed"
                style={{
                  backgroundColor: "var(--status-err-bg)",
                  color: "var(--status-err)",
                }}
              >
                {bootError}
              </p>
              <Button variant="primary" onClick={() => void bootBackend()}>
                <RefreshCw className="w-3.5 h-3.5" />
                {t.nav.retryConnection}
              </Button>
            </div>
          )}
        </div>
      </div>
    );
  }

  const primaryNav: { key: NavKey; label: string; icon: typeof MessageSquare }[] = [
    { key: "chat", label: t.nav.chat, icon: MessageSquare },
    { key: "documents", label: t.nav.documents, icon: BookOpen },
    { key: "models", label: t.nav.models, icon: Cpu },
  ];

  const secondaryNav: { key: NavKey; label: string; icon: typeof MessageSquare }[] = [
    { key: "monitor", label: t.nav.monitor, icon: Activity },
    { key: "results", label: t.nav.results, icon: FlaskConical },
    { key: "settings", label: t.nav.settings, icon: Settings },
  ];

  const collapsed = isNarrowViewport ? !narrowExpanded : appearance.sidebarCollapsed;
  const toggleSidebar = () => {
    if (isNarrowViewport) {
      setNarrowExpanded((prev) => !prev);
    } else {
      appearance.setSidebarCollapsed(!appearance.sidebarCollapsed);
    }
  };
  const engineTone = !health
    ? "err"
    : health.model_loaded
    ? "ok"
    : "neutral";
  const engineLabel = !health
    ? t.nav.backendUnavailable
    : health.model_loaded
    ? `${health.active_quantization ?? "Model"} ${t.nav.loadedSuffix}`
    : t.nav.modelIdle;

  const renderNavItem = (item: { key: NavKey; label: string; icon: typeof MessageSquare }) => {
    const Icon = item.icon;
    const active = nav === item.key;
    return (
      <button
        key={item.key}
        type="button"
        onClick={() => setNav(item.key)}
        title={collapsed ? item.label : undefined}
        aria-current={active ? "page" : undefined}
        className="w-full flex items-center gap-2.5 rounded-[7px] px-2.5 py-[7px] text-[13px] transition-colors duration-100 cursor-pointer"
        style={{
          backgroundColor: active ? "var(--surface-selected)" : "transparent",
          color: active ? "var(--fg-primary)" : "var(--fg-secondary)",
          fontWeight: active ? 500 : 400,
        }}
        onMouseEnter={(e) => {
          if (!active) e.currentTarget.style.backgroundColor = "var(--surface-hover)";
        }}
        onMouseLeave={(e) => {
          if (!active) e.currentTarget.style.backgroundColor = "transparent";
        }}
      >
        <Icon className="w-4 h-4 shrink-0" strokeWidth={1.75} />
        {!collapsed && <span className="truncate">{item.label}</span>}
      </button>
    );
  };

  return (
    <div className="flex h-full w-full min-h-0 min-w-0 overflow-hidden">
      {/* Native Frosted Glass Navigation Sidebar */}
      <nav
        aria-label="Primary Navigation"
        className={`glass-surface flex flex-col border-r shrink-0 transition-[width] duration-150 ${
          collapsed ? "w-[54px]" : "w-[218px]"
        }`}
        style={{ borderColor: "var(--border-subtle)" }}
      >
        {/* Minimal Brand Header */}
        <div
          className="h-12 px-3 flex items-center justify-between border-b shrink-0"
          style={{ borderColor: "var(--border-subtle)" }}
        >
          {!collapsed && (
            <div className="flex items-center gap-2 min-w-0">
              <DeskLLMMark />
              <span className="text-[13.5px] font-semibold tracking-[-0.01em] truncate">
                DeskLLM
              </span>
            </div>
          )}
          <button
            type="button"
            onClick={toggleSidebar}
            className="p-1.5 rounded-[6px] transition-colors duration-100 cursor-pointer"
            style={{ color: "var(--fg-muted)" }}
            title={collapsed ? t.nav.expandSidebar : t.nav.collapseSidebar}
            aria-label={collapsed ? t.nav.expandSidebar : t.nav.collapseSidebar}
          >
            {collapsed ? (
              <PanelLeftOpen className="w-4 h-4" strokeWidth={1.75} />
            ) : (
              <PanelLeftClose className="w-4 h-4" strokeWidth={1.75} />
            )}
          </button>
        </div>

        {/* Navigation Links */}
        <div className="flex-1 p-2 overflow-y-auto flex flex-col gap-0.5">
          {primaryNav.map(renderNavItem)}
          <div
            className="my-2 mx-2 border-t"
            style={{ borderColor: "var(--border-subtle)" }}
          />
          {secondaryNav.map(renderNavItem)}
        </div>

        {/* Compact Status & Theme Footer */}
        <div
          className="px-2.5 py-2.5 border-t flex items-center justify-between gap-2 shrink-0"
          style={{ borderColor: "var(--border-subtle)" }}
        >
          <div
            className="flex items-center gap-2 min-w-0 px-1"
            title={engineLabel}
          >
            <StatusDot tone={engineTone} />
            {!collapsed && (
              <span
                className="text-[11.5px] truncate font-mono"
                style={{ color: "var(--fg-muted)" }}
              >
                {engineLabel}
              </span>
            )}
          </div>
          {!collapsed && (
            <div className="flex items-center gap-0.5 shrink-0">
              <button
                type="button"
                onClick={() => setLang(lang === "en" ? "id" : "en")}
                className="px-1.5 py-1 rounded-[6px] text-[10.5px] font-mono font-medium transition-colors duration-100 cursor-pointer"
                style={{ color: "var(--fg-muted)" }}
                title={t.nav.switchLanguage}
                aria-label={t.nav.switchLanguage}
              >
                {lang.toUpperCase()}
              </button>
              <button
                type="button"
                onClick={() =>
                  appearance.setTheme(appearance.resolvedDark ? "light" : "dark")
                }
                className="p-1.5 rounded-[6px] transition-colors duration-100 cursor-pointer shrink-0"
                style={{ color: "var(--fg-muted)" }}
                title={
                  appearance.resolvedDark
                    ? t.nav.switchToLight
                    : t.nav.switchToDark
                }
                aria-label="Toggle theme"
              >
                {appearance.resolvedDark ? (
                  <Sun className="w-3.5 h-3.5" strokeWidth={1.75} />
                ) : (
                  <Moon className="w-3.5 h-3.5" strokeWidth={1.75} />
                )}
              </button>
            </div>
          )}
        </div>
      </nav>

      {/* Main Continuous Workspace */}
      <main className="flex-1 min-w-0 min-h-0 overflow-hidden">
        {nav === "chat" && (
          <ChatPage
            modelsStatus={modelsStatus}
            documentsCount={health?.documents_count ?? 0}
            onGoToModels={() => setNav("models")}
            onGoToDocuments={() => setNav("documents")}
            onRefreshGlobal={() => void refreshGlobal()}
            onNotify={notify}
          />
        )}
        {nav === "documents" && (
          <DocumentsPage
            onDocumentsChanged={() => void refreshGlobal()}
            onNotify={notify}
          />
        )}
        {nav === "models" && (
          <ModelsPage
            modelsStatus={modelsStatus}
            onRefresh={refreshGlobal}
            onNotify={notify}
          />
        )}
        {nav === "monitor" && <MonitorPage />}
        {nav === "results" && <ResultsPage />}
        {nav === "settings" && (
          <SettingsPage appearance={appearance} onNotify={notify} />
        )}
      </main>

      <ToastStack toasts={toasts} onDismiss={dismissToast} />

      {/* Temporary Non-Intrusive Zoom Scale Indicator */}
      {appearance.zoomToast !== null && (
        <div
          aria-live="polite"
          className="glass-popover fixed bottom-4 left-1/2 -translate-x-1/2 z-50 rounded-[8px] px-3 py-1.5 text-[12px] font-mono tabular-nums pointer-events-none"
        >
          {t.nav.zoomLabel} {appearance.zoomToast}%
        </div>
      )}
    </div>
  );
}

export default App;
