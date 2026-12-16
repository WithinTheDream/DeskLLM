import { useEffect, useState } from "react";
import {
  Check,
  ChevronDown,
  ChevronRight,
  Copy,
  FolderOpen,
  Info,
  Loader2,
  Plus,
  RefreshCw,
} from "lucide-react";
import { api } from "../services/api";
import {
  isTauriDesktop,
  pickLocalDirectory,
  pickLocalGgufFile,
} from "../services/desktop";
import { useI18n } from "../i18n";
import { Button, Modal, StatusDot, Toggle, type ToastItem } from "../components/ui";
import type {
  InferenceConfig,
  ModelSpec,
  ModelsStatus,
  ReadinessStatus,
} from "../types/api";

interface ModelsPageProps {
  modelsStatus: ModelsStatus | null;
  onRefresh: () => Promise<void>;
  onNotify: (kind: ToastItem["kind"], text: string) => void;
}

export function ModelsPage({ modelsStatus, onRefresh, onNotify }: ModelsPageProps) {
  const { t } = useI18n();
  const [config, setConfig] = useState<InferenceConfig>({
    ctx_size: 4096,
    max_tokens: 512,
    temperature: 0.0,
    top_p: 1.0,
    seed: 42,
    threads: 6,
    gpu_layers: 0,
    disable_thinking: true,
    use_mmap: true,
  });
  const [busyId, setBusyId] = useState<string | null>(null);
  const [scanning, setScanning] = useState(false);
  const [warning, setWarning] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [readiness, setReadiness] = useState<ReadinessStatus | null>(null);
  const [runtimeOpen, setRuntimeOpen] = useState(false);
  const [detailModel, setDetailModel] = useState<ModelSpec | null>(null);
  const [copiedSha, setCopiedSha] = useState(false);

  const loadReadiness = () => {
    api.getReadiness().then(setReadiness).catch(() => undefined);
  };

  useEffect(() => {
    api
      .getSettings()
      .then((prefs) => setConfig(prefs.inference))
      .catch(() => undefined);
    loadReadiness();
  }, []);

  const handleScan = async () => {
    setScanning(true);
    setError(null);
    try {
      await api.scanModels();
      await onRefresh();
      loadReadiness();
      onNotify("ok", t.models.toastScanned);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Scan failed.");
    } finally {
      setScanning(false);
    }
  };

  const handleImportGguf = async () => {
    setError(null);
    setWarning(null);
    try {
      let picked = await pickLocalGgufFile();
      if (!picked && !isTauriDesktop()) {
        picked = window.prompt("Enter full local path to a .gguf model file:");
      }
      if (!picked) return;
      setScanning(true);
      const res = await api.importModel({ file_path: picked, copy_to_models_dir: false });
      await onRefresh();
      loadReadiness();
      onNotify("ok", `Imported ${res.model.display_name} (${res.model.quantization}).`);
      if (res.ram_warning) setWarning(res.ram_warning);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to import GGUF model.");
    } finally {
      setScanning(false);
    }
  };

  const handleChooseModelsDir = async () => {
    setError(null);
    try {
      let picked = await pickLocalDirectory("Select Models Folder");
      if (!picked && !isTauriDesktop()) {
        picked = window.prompt(
          "Enter full local directory path for GGUF models:",
          readiness?.models_dir ?? ""
        );
      }
      if (!picked) return;
      setScanning(true);
      const updated = await api.updateStoragePaths({ models_dir: picked });
      await onRefresh();
      loadReadiness();
      onNotify("ok", `Models folder set to ${updated.models_dir}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to update models folder.");
    } finally {
      setScanning(false);
    }
  };

  const handleLoad = async (modelId: string) => {
    setBusyId(modelId);
    setError(null);
    try {
      const res = await api.loadModel(modelId, config);
      await onRefresh();
      onNotify("ok", `Loaded ${modelId} in ${res.load_time_ms.toFixed(0)} ms.`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load model.");
    } finally {
      setBusyId(null);
    }
  };

  const handleUnload = async () => {
    setBusyId("__unload__");
    setError(null);
    try {
      await api.unloadModel();
      await onRefresh();
      onNotify("ok", t.models.toastUnloaded);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to unload model.");
    } finally {
      setBusyId(null);
    }
  };

  const activeId = modelsStatus?.active_model?.model_id;
  const models = modelsStatus?.models ?? [];

  return (
    <div className="h-full overflow-y-auto px-8 py-6 max-w-[980px] mx-auto space-y-6">
      {/* Compact Header + Toolbar */}
      <header className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-[22px] font-semibold tracking-[-0.02em]">{t.models.title}</h1>
        <div className="flex items-center gap-2">
          <Button variant="primary" size="sm" onClick={() => void handleImportGguf()} disabled={scanning}>
            <Plus className="w-3.5 h-3.5" />
            {t.models.importModel}
          </Button>
          <Button variant="secondary" size="sm" onClick={() => void handleChooseModelsDir()} disabled={scanning}>
            <FolderOpen className="w-3.5 h-3.5" />
            {t.models.modelsFolder}
          </Button>
          <Button variant="ghost" size="sm" onClick={() => void handleScan()} disabled={scanning}>
            <RefreshCw className={`w-3.5 h-3.5 ${scanning ? "animate-spin" : ""}`} />
            {t.models.scan}
          </Button>
        </div>
      </header>

      {/* Single-Line System Readiness Strip */}
      {readiness && (
        <div
          className="flex flex-wrap items-center justify-between gap-x-5 gap-y-1.5 py-2.5 border-y text-[12px]"
          style={{ borderColor: "var(--border-subtle)", color: "var(--fg-secondary)" }}
        >
          <div className="flex flex-wrap items-center gap-x-5 gap-y-1">
            <span className="inline-flex items-center gap-1.5">
              <StatusDot tone={readiness.llama_server_found ? "ok" : "err"} />
              llama.cpp {readiness.llama_server_found ? t.models.ready : t.models.missing}
            </span>
            <span className="inline-flex items-center gap-1.5">
              <StatusDot tone={readiness.embedding_model_ready ? "ok" : "warn"} />
              {t.models.embeddings} {readiness.embedding_model_ready ? t.models.ready : t.models.notConfigured}
            </span>
            <span className="font-mono tabular-nums" style={{ color: "var(--fg-muted)" }}>
              RAM {readiness.available_ram_gb} / {readiness.total_ram_gb} GB {t.models.free} · {t.models.disk}{" "}
              {readiness.free_disk_gb} GB {t.models.free}
            </span>
          </div>
          <span
            className="font-mono text-[11.5px] truncate max-w-[260px]"
            style={{ color: "var(--fg-muted)" }}
            title={readiness.models_dir}
          >
            {readiness.models_dir}
          </span>
        </div>
      )}

      {warning && (
        <div
          className="rounded-[8px] px-3.5 py-2.5 text-[12.5px] flex items-center justify-between gap-3"
          style={{ backgroundColor: "var(--status-warn-bg)", color: "var(--status-warn)" }}
        >
          <span>{warning}</span>
          <button
            type="button"
            onClick={() => setWarning(null)}
            className="text-[11.5px] underline cursor-pointer shrink-0"
          >
            Dismiss
          </button>
        </div>
      )}

      {error && (
        <div
          className="rounded-[8px] px-3.5 py-2.5 text-[12.5px] flex items-center justify-between gap-3"
          style={{ backgroundColor: "var(--status-err-bg)", color: "var(--status-err)" }}
        >
          <span>{error}</span>
          <button
            type="button"
            onClick={() => setError(null)}
            className="text-[11.5px] underline cursor-pointer shrink-0"
          >
            Dismiss
          </button>
        </div>
      )}

      {/* Compact Native Model Library Table */}
      <section>
        {models.length === 0 ? (
          <div
            className="py-12 text-center space-y-2 border-b"
            style={{ borderColor: "var(--border-subtle)" }}
          >
            <p className="text-[13.5px] font-medium">{t.models.noModelsTitle}</p>
            <p className="text-[12.5px]" style={{ color: "var(--fg-muted)" }}>
              {t.models.noModelsHint}
            </p>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr
                  className="border-b text-[11.5px] font-medium"
                  style={{ borderColor: "var(--border-subtle)", color: "var(--fg-muted)" }}
                >
                  <th className="py-2 pr-4 font-medium">{t.models.colModel}</th>
                  <th className="py-2 px-3 font-medium">{t.models.colQuant}</th>
                  <th className="py-2 px-3 font-medium">{t.models.colSize}</th>
                  <th className="py-2 px-3 font-medium">{t.models.colStatus}</th>
                  <th className="py-2 pl-3 text-right font-medium">{t.models.colActions}</th>
                </tr>
              </thead>
              <tbody className="hairline-divide text-[13px]">
                {models.map((m) => {
                  const isLoaded = m.model_id === activeId;
                  const isBusy = busyId === m.model_id;
                  return (
                    <tr
                      key={m.model_id}
                      className="transition-colors"
                      style={{
                        backgroundColor: isLoaded ? "var(--surface-hover)" : "transparent",
                      }}
                    >
                      <td className="py-3 pr-4">
                        <div className="font-medium">{m.display_name}</div>
                        <div className="text-[11.5px]" style={{ color: "var(--fg-muted)" }}>
                          {m.base_checkpoint}
                        </div>
                      </td>
                      <td className="py-3 px-3">
                        <span
                          className="font-mono text-[12px] px-1.5 py-0.5 rounded-[5px] border"
                          style={{
                            backgroundColor: "var(--bg-surface)",
                            borderColor: "var(--border-subtle)",
                            color: "var(--fg-secondary)",
                          }}
                        >
                          {m.quantization}
                        </span>
                      </td>
                      <td
                        className="py-3 px-3 font-mono text-[12.5px] tabular-nums"
                        style={{ color: "var(--fg-secondary)" }}
                      >
                        {(m.file_size_bytes / 1024 ** 3).toFixed(2)} GB
                      </td>
                      <td className="py-3 px-3 text-[12.5px]">
                        <span className="inline-flex items-center gap-1.5">
                          <StatusDot tone={isLoaded ? "ok" : "neutral"} />
                          <span style={{ color: isLoaded ? "var(--fg-primary)" : "var(--fg-muted)" }}>
                            {isLoaded ? t.models.statusActive : t.models.statusAvailable}
                          </span>
                        </span>
                      </td>
                      <td className="py-3 pl-3 text-right">
                        <div className="inline-flex items-center gap-1.5">
                          <button
                            type="button"
                            onClick={() => setDetailModel(m)}
                            title={t.models.inspectTip}
                            aria-label={`${t.models.inspectTip}: ${m.display_name}`}
                            className="p-1.5 rounded-[6px] cursor-pointer"
                            style={{ color: "var(--fg-muted)" }}
                          >
                            <Info className="w-3.5 h-3.5" strokeWidth={1.75} />
                          </button>

                          {isLoaded ? (
                            <Button
                              variant="secondary"
                              size="sm"
                              onClick={() => void handleUnload()}
                              disabled={busyId !== null}
                            >
                              {t.models.unload}
                            </Button>
                          ) : (
                            <Button
                              variant="primary"
                              size="sm"
                              onClick={() => void handleLoad(m.model_id)}
                              disabled={busyId !== null}
                            >
                              {isBusy ? (
                                <>
                                  <Loader2 className="w-3 h-3 animate-spin" />
                                  {t.models.loadingBtn}
                                </>
                              ) : (
                                t.models.load
                              )}
                            </Button>
                          )}
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* Collapsible Runtime & Inference Settings (Collapsed by Default) */}
      <section
        className="border-t pt-4"
        style={{ borderColor: "var(--border-subtle)" }}
      >
        <button
          type="button"
          onClick={() => setRuntimeOpen((v) => !v)}
          className="w-full flex items-center justify-between text-left py-1 cursor-pointer"
        >
          <div>
            <div className="text-[14px] font-medium flex items-center gap-1.5">
              {runtimeOpen ? (
                <ChevronDown className="w-4 h-4" />
              ) : (
                <ChevronRight className="w-4 h-4" />
              )}
              {t.models.runtimeTitle}
            </div>
            <p className="text-[12px] pl-5 mt-0.5" style={{ color: "var(--fg-muted)" }}>
              {t.models.runtimeHint}
            </p>
          </div>
          <span className="text-[11.5px] font-mono tabular-nums" style={{ color: "var(--fg-muted)" }}>
            ctx {config.ctx_size} · {config.threads}T · ngl {config.gpu_layers}
          </span>
        </button>

        {runtimeOpen && (
          <div className="pt-4 pl-5 space-y-4">
            <div className="grid grid-cols-2 sm:grid-cols-3 gap-x-6 gap-y-3.5 text-[12.5px]">
              <label className="space-y-1">
                <span style={{ color: "var(--fg-secondary)" }}>{t.models.ctxWindow}</span>
                <input
                  type="number"
                  value={config.ctx_size}
                  onChange={(e) => setConfig({ ...config, ctx_size: Number(e.target.value) })}
                  className="w-full rounded-[6px] border px-2.5 py-1.5 font-mono text-[12.5px]"
                  style={{ backgroundColor: "var(--bg-input)", borderColor: "var(--border-subtle)" }}
                />
              </label>
              <label className="space-y-1">
                <span style={{ color: "var(--fg-secondary)" }}>{t.models.maxOutputTokens}</span>
                <input
                  type="number"
                  value={config.max_tokens}
                  onChange={(e) => setConfig({ ...config, max_tokens: Number(e.target.value) })}
                  className="w-full rounded-[6px] border px-2.5 py-1.5 font-mono text-[12.5px]"
                  style={{ backgroundColor: "var(--bg-input)", borderColor: "var(--border-subtle)" }}
                />
              </label>
              <label className="space-y-1">
                <span style={{ color: "var(--fg-secondary)" }}>{t.models.cpuThreads}</span>
                <input
                  type="number"
                  min={1}
                  max={64}
                  value={config.threads}
                  onChange={(e) => setConfig({ ...config, threads: Number(e.target.value) })}
                  className="w-full rounded-[6px] border px-2.5 py-1.5 font-mono text-[12.5px]"
                  style={{ backgroundColor: "var(--bg-input)", borderColor: "var(--border-subtle)" }}
                />
              </label>
              <label className="space-y-1">
                <span style={{ color: "var(--fg-secondary)" }}>{t.models.gpuLayers}</span>
                <input
                  type="number"
                  min={0}
                  max={999}
                  value={config.gpu_layers}
                  onChange={(e) => setConfig({ ...config, gpu_layers: Number(e.target.value) })}
                  className="w-full rounded-[6px] border px-2.5 py-1.5 font-mono text-[12.5px]"
                  style={{ backgroundColor: "var(--bg-input)", borderColor: "var(--border-subtle)" }}
                />
              </label>
              <label className="space-y-1">
                <span style={{ color: "var(--fg-secondary)" }}>{t.models.temperature}</span>
                <input
                  type="number"
                  step={0.1}
                  min={0}
                  max={2}
                  value={config.temperature}
                  onChange={(e) => setConfig({ ...config, temperature: Number(e.target.value) })}
                  className="w-full rounded-[6px] border px-2.5 py-1.5 font-mono text-[12.5px]"
                  style={{ backgroundColor: "var(--bg-input)", borderColor: "var(--border-subtle)" }}
                />
              </label>
              <label className="space-y-1">
                <span style={{ color: "var(--fg-secondary)" }}>{t.models.randomSeed}</span>
                <input
                  type="number"
                  value={config.seed}
                  onChange={(e) => setConfig({ ...config, seed: Number(e.target.value) })}
                  className="w-full rounded-[6px] border px-2.5 py-1.5 font-mono text-[12.5px]"
                  style={{ backgroundColor: "var(--bg-input)", borderColor: "var(--border-subtle)" }}
                />
              </label>
            </div>

            <div
              className="flex flex-wrap items-center gap-8 pt-2 border-t text-[12.5px]"
              style={{ borderColor: "var(--border-subtle)" }}
            >
              <div className="flex items-center gap-3">
                <Toggle
                  checked={config.disable_thinking}
                  onChange={(v) => setConfig({ ...config, disable_thinking: v })}
                  label={t.models.disableThinking}
                />
                <span style={{ color: "var(--fg-secondary)" }}>
                  {t.models.disableThinking}
                </span>
              </div>
              <div className="flex items-center gap-3">
                <Toggle
                  checked={config.use_mmap}
                  onChange={(v) => setConfig({ ...config, use_mmap: v })}
                  label={t.models.useMmap}
                />
                <span style={{ color: "var(--fg-secondary)" }}>{t.models.useMmap}</span>
              </div>
              {activeId && (
                <Button
                  variant="secondary"
                  size="sm"
                  onClick={() => void handleLoad(activeId)}
                  disabled={busyId !== null}
                  className="ml-auto"
                >
                  {t.models.applyReload}
                </Button>
              )}
            </div>
          </div>
        )}
      </section>

      {/* Model Metadata Inspector Dialog */}
      <Modal
        open={detailModel !== null}
        title={detailModel?.display_name ?? t.models.detailsTitle}
        subtitle={detailModel?.base_checkpoint}
        onClose={() => {
          setDetailModel(null);
          setCopiedSha(false);
        }}
      >
        {detailModel && (
          <dl className="hairline-divide text-[12.5px]">
            {[
              [t.models.metaQuant, detailModel.quantization],
              [t.models.metaSize, `${(detailModel.file_size_bytes / 1024 ** 3).toFixed(3)} GB`],
              [t.models.metaCtx, `${detailModel.context_length.toLocaleString()} tokens`],
              [t.models.metaLicense, detailModel.license],
            ].map(([label, val]) => (
              <div key={label} className="py-2.5 flex justify-between gap-4">
                <dt style={{ color: "var(--fg-muted)" }}>{label}</dt>
                <dd className="font-mono text-right">{val}</dd>
              </div>
            ))}
            <div className="py-2.5 space-y-1">
              <dt style={{ color: "var(--fg-muted)" }}>{t.models.metaLocation}</dt>
              <dd
                className="font-mono text-[11.5px] break-all rounded-[6px] p-2"
                style={{ backgroundColor: "var(--bg-elevated)", color: "var(--fg-secondary)" }}
              >
                {detailModel.file_path}
              </dd>
            </div>
            <div className="py-2.5 space-y-1">
              <div className="flex items-center justify-between">
                <dt style={{ color: "var(--fg-muted)" }}>{t.models.metaSha}</dt>
                <button
                  type="button"
                  onClick={() => {
                    void navigator.clipboard.writeText(detailModel.sha256);
                    setCopiedSha(true);
                    setTimeout(() => setCopiedSha(false), 1500);
                  }}
                  className="inline-flex items-center gap-1 text-[11.5px] cursor-pointer"
                  style={{ color: "var(--fg-secondary)" }}
                >
                  {copiedSha ? <Check className="w-3 h-3" /> : <Copy className="w-3 h-3" />}
                  {copiedSha ? t.common.copied : t.common.copy}
                </button>
              </div>
              <dd
                className="font-mono text-[11px] break-all rounded-[6px] p-2"
                style={{ backgroundColor: "var(--bg-elevated)", color: "var(--fg-secondary)" }}
              >
                {detailModel.sha256}
              </dd>
            </div>
          </dl>
        )}
      </Modal>
    </div>
  );
}
