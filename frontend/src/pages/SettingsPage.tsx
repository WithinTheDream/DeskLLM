import { useEffect, useState } from "react";
import { FolderOpen, Minus, Plus, RotateCcw, Save } from "lucide-react";
import { api } from "../services/api";
import { isTauriDesktop, pickLocalDirectory } from "../services/desktop";
import {
  ZOOM_LEVELS,
  type BackgroundStyle,
  type ThemeMode,
} from "../hooks/useAppearance";
import { useI18n, type Language } from "../i18n";
import {
  Button,
  DropdownSelect,
  SegmentedControl,
  Toggle,
  type ToastItem,
} from "../components/ui";
import type { AppPreferences, StoragePathsConfig } from "../types/api";

interface SettingsPageProps {
  appearance: {
    theme: ThemeMode;
    backgroundStyle: BackgroundStyle;
    gradientIntensity: number;
    glassEnabled: boolean;
    blurPx: number;
    reducedTransparency: boolean;
    reducedMotion: boolean;
    sidebarCollapsed: boolean;
    zoomPercent: number;
    setTheme: (next: ThemeMode) => void;
    setBackgroundStyle: (next: BackgroundStyle) => void;
    setGradientIntensity: (next: number) => void;
    setGlassEnabled: (next: boolean) => void;
    setBlurPx: (next: number) => void;
    setReducedTransparency: (next: boolean) => void;
    setReducedMotion: (next: boolean) => void;
    setSidebarCollapsed: (next: boolean) => void;
    setZoomPercent: (next: number, showIndicator?: boolean) => void;
    stepZoom: (delta: 1 | -1) => void;
    resetAppearance: () => void;
  };
  onNotify: (kind: ToastItem["kind"], text: string) => void;
}

function SettingRow({
  label,
  hint,
  control,
}: {
  label: string;
  hint?: string;
  control: React.ReactNode;
}) {
  return (
    <div className="py-3 flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
      <div className="min-w-0 flex-1 basis-[220px]">
        <div className="text-[13px] font-medium">{label}</div>
        {hint && (
          <div className="text-[12px] mt-0.5 break-words" style={{ color: "var(--fg-muted)" }}>
            {hint}
          </div>
        )}
      </div>
      <div className="shrink-0 max-w-full">{control}</div>
    </div>
  );
}

export function SettingsPage({ appearance, onNotify }: SettingsPageProps) {
  const { lang, setLang, t } = useI18n();
  const [prefs, setPrefs] = useState<AppPreferences | null>(null);
  const [storage, setStorage] = useState<StoragePathsConfig | null>(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    api.getSettings().then(setPrefs).catch(() => undefined);
    api.getStoragePaths().then(setStorage).catch(() => undefined);
  }, []);

  const handleSave = async () => {
    if (!prefs) return;
    setSaving(true);
    try {
      const updated = await api.saveSettings(prefs);
      setPrefs(updated);
      onNotify("ok", t.settings.savedToast);
    } catch (e) {
      onNotify("err", e instanceof Error ? e.message : "Failed to save settings.");
    } finally {
      setSaving(false);
    }
  };

  const handleChangeFolder = async (kind: "models_dir" | "embedding_model_dir") => {
    const label =
      kind === "models_dir"
        ? "Select GGUF Models Folder"
        : "Select Offline Embedding Folder (multilingual-e5-small)";
    let picked = await pickLocalDirectory(label);
    if (!picked && !isTauriDesktop()) {
      picked = window.prompt(label, storage?.[kind] ?? "");
    }
    if (!picked) return;
    try {
      const updated = await api.updateStoragePaths({ [kind]: picked });
      setStorage(updated);
      onNotify("ok", `Updated folder to ${updated[kind]}`);
    } catch (e) {
      onNotify("err", e instanceof Error ? e.message : "Failed to update directory.");
    }
  };

  const blurDisabled = !appearance.glassEnabled || appearance.reducedTransparency;

  return (
    <div className="h-full overflow-y-auto px-6 sm:px-8 py-6 max-w-[780px] mx-auto space-y-8">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-[22px] font-semibold tracking-[-0.02em]">{t.settings.title}</h1>
        {prefs && (
          <Button variant="primary" size="sm" onClick={() => void handleSave()} disabled={saving}>
            <Save className="w-3.5 h-3.5" />
            {saving ? t.settings.saving : t.settings.saveDefaults}
          </Button>
        )}
      </header>

      {/* General: Language */}
      <section className="space-y-1">
        <h2 className="text-[14px] font-semibold pb-1">{t.settings.generalTitle}</h2>
        <div className="hairline-divide border-y" style={{ borderColor: "var(--border-subtle)" }}>
          <SettingRow
            label={t.settings.languageLabel}
            hint={t.settings.languageHint}
            control={
              <SegmentedControl<Language>
                value={lang}
                onChange={setLang}
                options={[
                  { value: "en", label: "English" },
                  { value: "id", label: "Bahasa Indonesia" },
                ]}
              />
            }
          />
        </div>
      </section>

      {/* Appearance & Ambient Background & Interface Scale */}
      <section className="space-y-1">
        <div className="flex items-center justify-between pb-1">
          <h2 className="text-[14px] font-semibold">{t.settings.appearanceTitle}</h2>
          <Button
            variant="ghost"
            size="sm"
            onClick={() => {
              appearance.resetAppearance();
              onNotify("ok", t.settings.resetAppearanceToast);
            }}
          >
            <RotateCcw className="w-3 h-3" />
            {t.settings.resetAppearance}
          </Button>
        </div>

        <div className="hairline-divide border-y" style={{ borderColor: "var(--border-subtle)" }}>
          <SettingRow
            label={t.settings.themeLabel}
            hint={t.settings.themeHint}
            control={
              <SegmentedControl<ThemeMode>
                value={appearance.theme}
                onChange={appearance.setTheme}
                options={[
                  { value: "light", label: t.settings.themeLight },
                  { value: "dark", label: t.settings.themeDark },
                  { value: "system", label: t.settings.themeSystem },
                ]}
              />
            }
          />

          <SettingRow
            label={t.settings.bgStyleLabel}
            hint={t.settings.bgStyleHint}
            control={
              <SegmentedControl<BackgroundStyle>
                value={appearance.backgroundStyle}
                onChange={appearance.setBackgroundStyle}
                options={[
                  { value: "solid", label: t.settings.bgSolid },
                  { value: "ambient", label: t.settings.bgAmbient },
                ]}
              />
            }
          />

          <SettingRow
            label={t.settings.gradIntensityLabel}
            hint={t.settings.gradIntensityHint}
            control={
              <div className="flex items-center gap-3">
                <input
                  type="range"
                  aria-label={t.settings.gradIntensityLabel}
                  min={0}
                  max={100}
                  step={5}
                  disabled={appearance.backgroundStyle === "solid"}
                  value={appearance.gradientIntensity}
                  onChange={(e) => appearance.setGradientIntensity(Number(e.target.value))}
                  className="w-32 cursor-pointer disabled:opacity-40"
                />
                <span
                  className="w-10 text-right font-mono text-[12px] tabular-nums"
                  style={{ color: "var(--fg-secondary)" }}
                >
                  {appearance.gradientIntensity}%
                </span>
              </div>
            }
          />

          <SettingRow
            label={t.settings.glassLabel}
            hint={t.settings.glassHint}
            control={
              <Toggle
                checked={appearance.glassEnabled && !appearance.reducedTransparency}
                onChange={(v) => {
                  appearance.setGlassEnabled(v);
                  if (v && appearance.reducedTransparency) {
                    appearance.setReducedTransparency(false);
                  }
                }}
                label={t.settings.glassLabel}
              />
            }
          />

          <SettingRow
            label={t.settings.blurLabel}
            hint={t.settings.blurHint}
            control={
              <div className="flex items-center gap-3">
                <input
                  type="range"
                  aria-label={t.settings.blurLabel}
                  min={0}
                  max={32}
                  step={2}
                  disabled={blurDisabled}
                  value={appearance.blurPx}
                  onChange={(e) => appearance.setBlurPx(Number(e.target.value))}
                  className="w-32 cursor-pointer disabled:opacity-40"
                />
                <span
                  className="w-10 text-right font-mono text-[12px] tabular-nums"
                  style={{ color: "var(--fg-secondary)" }}
                >
                  {appearance.blurPx}px
                </span>
              </div>
            }
          />

          <SettingRow
            label={t.settings.reducedTransLabel}
            hint={t.settings.reducedTransHint}
            control={
              <Toggle
                checked={appearance.reducedTransparency}
                onChange={appearance.setReducedTransparency}
                label={t.settings.reducedTransLabel}
              />
            }
          />

          <SettingRow
            label={t.settings.scaleLabel}
            hint={t.settings.scaleHint}
            control={
              <div className="flex flex-wrap items-center gap-1.5">
                <Button
                  variant="secondary"
                  size="sm"
                  aria-label="Zoom out"
                  onClick={() => appearance.stepZoom(-1)}
                  disabled={appearance.zoomPercent <= ZOOM_LEVELS[0]}
                >
                  <Minus className="w-3 h-3" />
                </Button>
                <DropdownSelect
                  ariaLabel={t.settings.scaleLabel}
                  value={String(appearance.zoomPercent)}
                  align="right"
                  className="w-24"
                  options={ZOOM_LEVELS.map((lvl) => ({
                    value: String(lvl),
                    label: `${lvl}%`,
                  }))}
                  onChange={(val) => appearance.setZoomPercent(Number(val), true)}
                />
                <Button
                  variant="secondary"
                  size="sm"
                  aria-label="Zoom in"
                  onClick={() => appearance.stepZoom(1)}
                  disabled={appearance.zoomPercent >= ZOOM_LEVELS[ZOOM_LEVELS.length - 1]}
                >
                  <Plus className="w-3 h-3" />
                </Button>
                {appearance.zoomPercent !== 100 && (
                  <Button
                    variant="ghost"
                    size="sm"
                    onClick={() => appearance.setZoomPercent(100, true)}
                  >
                    {t.common.reset}
                  </Button>
                )}
              </div>
            }
          />

          <SettingRow
            label={t.settings.reducedMotionLabel}
            hint={t.settings.reducedMotionHint}
            control={
              <Toggle
                checked={appearance.reducedMotion}
                onChange={appearance.setReducedMotion}
                label={t.settings.reducedMotionLabel}
              />
            }
          />

          <SettingRow
            label={t.settings.compactSidebarLabel}
            hint={t.settings.compactSidebarHint}
            control={
              <Toggle
                checked={appearance.sidebarCollapsed}
                onChange={appearance.setSidebarCollapsed}
                label={t.settings.compactSidebarLabel}
              />
            }
          />
        </div>
      </section>

      {/* AI & Inference */}
      {prefs && (
        <section className="space-y-1">
          <h2 className="text-[14px] font-semibold pb-1">{t.settings.aiDefaultsTitle}</h2>
          <div className="hairline-divide border-y" style={{ borderColor: "var(--border-subtle)" }}>
            <SettingRow
              label={t.settings.ctxWindowLabel}
              hint={t.settings.ctxWindowHint}
              control={
                <input
                  type="number"
                  value={prefs.inference.ctx_size}
                  onChange={(e) =>
                    setPrefs({
                      ...prefs,
                      inference: { ...prefs.inference, ctx_size: Number(e.target.value) },
                    })
                  }
                  className="w-28 rounded-[6px] border px-2.5 py-1 font-mono text-[12.5px] text-right"
                  style={{ backgroundColor: "var(--bg-input)", borderColor: "var(--border-subtle)" }}
                />
              }
            />
            <SettingRow
              label={t.settings.maxTokensLabel}
              control={
                <input
                  type="number"
                  value={prefs.inference.max_tokens}
                  onChange={(e) =>
                    setPrefs({
                      ...prefs,
                      inference: { ...prefs.inference, max_tokens: Number(e.target.value) },
                    })
                  }
                  className="w-28 rounded-[6px] border px-2.5 py-1 font-mono text-[12.5px] text-right"
                  style={{ backgroundColor: "var(--bg-input)", borderColor: "var(--border-subtle)" }}
                />
              }
            />
            <SettingRow
              label={t.settings.cpuThreadsLabel}
              hint={t.settings.cpuThreadsHint}
              control={
                <input
                  type="number"
                  min={1}
                  max={64}
                  value={prefs.inference.threads}
                  onChange={(e) =>
                    setPrefs({
                      ...prefs,
                      inference: { ...prefs.inference, threads: Number(e.target.value) },
                    })
                  }
                  className="w-28 rounded-[6px] border px-2.5 py-1 font-mono text-[12.5px] text-right"
                  style={{ backgroundColor: "var(--bg-input)", borderColor: "var(--border-subtle)" }}
                />
              }
            />
            <SettingRow
              label={t.settings.tempSeedLabel}
              hint={t.settings.tempSeedHint}
              control={
                <div className="flex items-center gap-2">
                  <input
                    type="number"
                    step={0.1}
                    min={0}
                    max={2}
                    aria-label="Temperature"
                    value={prefs.inference.temperature}
                    onChange={(e) =>
                      setPrefs({
                        ...prefs,
                        inference: { ...prefs.inference, temperature: Number(e.target.value) },
                      })
                    }
                    className="w-20 rounded-[6px] border px-2 py-1 font-mono text-[12.5px] text-right"
                    style={{ backgroundColor: "var(--bg-input)", borderColor: "var(--border-subtle)" }}
                  />
                  <input
                    type="number"
                    aria-label="Random seed"
                    value={prefs.inference.seed}
                    onChange={(e) =>
                      setPrefs({
                        ...prefs,
                        inference: { ...prefs.inference, seed: Number(e.target.value) },
                      })
                    }
                    className="w-20 rounded-[6px] border px-2 py-1 font-mono text-[12.5px] text-right"
                    style={{ backgroundColor: "var(--bg-input)", borderColor: "var(--border-subtle)" }}
                  />
                </div>
              }
            />
            <SettingRow
              label={t.settings.disableThinkingLabel}
              hint={t.settings.disableThinkingHint}
              control={
                <Toggle
                  checked={prefs.inference.disable_thinking}
                  onChange={(v) =>
                    setPrefs({
                      ...prefs,
                      inference: { ...prefs.inference, disable_thinking: v },
                    })
                  }
                  label={t.settings.disableThinkingLabel}
                />
              }
            />
          </div>
        </section>
      )}

      {/* Knowledge Base */}
      {prefs && (
        <section className="space-y-1">
          <h2 className="text-[14px] font-semibold pb-1">{t.settings.kbRagTitle}</h2>
          <div className="hairline-divide border-y" style={{ borderColor: "var(--border-subtle)" }}>
            <SettingRow
              label={t.settings.topKLabel}
              control={
                <input
                  type="number"
                  min={1}
                  max={20}
                  value={prefs.rag.top_k}
                  onChange={(e) =>
                    setPrefs({ ...prefs, rag: { ...prefs.rag, top_k: Number(e.target.value) } })
                  }
                  className="w-24 rounded-[6px] border px-2.5 py-1 font-mono text-[12.5px] text-right"
                  style={{ backgroundColor: "var(--bg-input)", borderColor: "var(--border-subtle)" }}
                />
              }
            />
            <SettingRow
              label={t.settings.chunkLabel}
              hint={t.settings.chunkHint}
              control={
                <div className="flex items-center gap-2">
                  <input
                    type="number"
                    aria-label="Chunk size"
                    value={prefs.rag.chunk_size}
                    onChange={(e) =>
                      setPrefs({
                        ...prefs,
                        rag: { ...prefs.rag, chunk_size: Number(e.target.value) },
                      })
                    }
                    className="w-20 rounded-[6px] border px-2 py-1 font-mono text-[12.5px] text-right"
                    style={{ backgroundColor: "var(--bg-input)", borderColor: "var(--border-subtle)" }}
                  />
                  <input
                    type="number"
                    aria-label="Chunk overlap"
                    value={prefs.rag.chunk_overlap}
                    onChange={(e) =>
                      setPrefs({
                        ...prefs,
                        rag: { ...prefs.rag, chunk_overlap: Number(e.target.value) },
                      })
                    }
                    className="w-20 rounded-[6px] border px-2 py-1 font-mono text-[12.5px] text-right"
                    style={{ backgroundColor: "var(--bg-input)", borderColor: "var(--border-subtle)" }}
                  />
                </div>
              }
            />
          </div>
        </section>
      )}

      {/* Storage */}
      {storage && (
        <section className="space-y-1">
          <h2 className="text-[14px] font-semibold pb-1">{t.settings.storageTitle}</h2>
          <div className="hairline-divide border-y" style={{ borderColor: "var(--border-subtle)" }}>
            <SettingRow
              label={t.settings.modelsDirLabel}
              hint={storage.models_dir}
              control={
                <Button
                  variant="secondary"
                  size="sm"
                  onClick={() => void handleChangeFolder("models_dir")}
                >
                  <FolderOpen className="w-3.5 h-3.5" />
                  {t.common.change}
                </Button>
              }
            />
            <SettingRow
              label={t.settings.embeddingDirLabel}
              hint={storage.embedding_model_dir}
              control={
                <Button
                  variant="secondary"
                  size="sm"
                  onClick={() => void handleChangeFolder("embedding_model_dir")}
                >
                  <FolderOpen className="w-3.5 h-3.5" />
                  {t.common.change}
                </Button>
              }
            />
            <SettingRow
              label={t.settings.dataDirLabel}
              hint={storage.data_dir}
              control={
                <span className="text-[11.5px] font-mono" style={{ color: "var(--fg-muted)" }}>
                  SQLite · FAISS · Logs
                </span>
              }
            />
          </div>
        </section>
      )}

      {/* About */}
      <section className="space-y-1 pb-6">
        <h2 className="text-[14px] font-semibold pb-1">{t.settings.aboutTitle}</h2>
        <div
          className="hairline-divide border-y text-[12.5px]"
          style={{ borderColor: "var(--border-subtle)", color: "var(--fg-secondary)" }}
        >
          <div className="py-2.5 flex justify-between gap-4">
            <span style={{ color: "var(--fg-muted)" }}>{t.settings.aboutAppLabel}</span>
            <span className="font-mono">{t.settings.aboutAppValue}</span>
          </div>
          <div className="py-2.5 flex justify-between gap-4">
            <span style={{ color: "var(--fg-muted)" }}>{t.settings.aboutNetLabel}</span>
            <span className="font-mono">{t.settings.aboutNetValue}</span>
          </div>
          <div className="py-2.5 flex flex-col sm:flex-row sm:justify-between gap-1">
            <span style={{ color: "var(--fg-muted)" }}>{t.settings.aboutThesisLabel}</span>
            <span className="sm:text-right max-w-md">{t.settings.aboutThesisValue}</span>
          </div>
        </div>
      </section>
    </div>
  );
}
