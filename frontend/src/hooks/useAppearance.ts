import { useCallback, useEffect, useRef, useState } from "react";
import { applyAppZoom } from "../services/desktop";

export type ThemeMode = "light" | "dark" | "system";
export type BackgroundStyle = "solid" | "ambient";

export const ZOOM_LEVELS = [75, 80, 90, 100, 110, 125, 150, 175, 200] as const;

export const DEFAULT_APPEARANCE = {
  theme: "dark" as ThemeMode,
  backgroundStyle: "ambient" as BackgroundStyle,
  gradientIntensity: 45,
  glassEnabled: true,
  blurPx: 20,
  reducedTransparency: false,
  reducedMotion: false,
  sidebarCollapsed: false,
  zoomPercent: 100,
};

function readBool(key: string, fallback: boolean): boolean {
  try {
    const val = localStorage.getItem(key);
    return val === null ? fallback : val === "true";
  } catch {
    return fallback;
  }
}

function readNum(key: string, fallback: number, min: number, max: number): number {
  try {
    const raw = localStorage.getItem(key);
    if (raw === null) return fallback;
    const n = Number(raw);
    return Number.isFinite(n) ? Math.max(min, Math.min(max, n)) : fallback;
  } catch {
    return fallback;
  }
}

function readTheme(): ThemeMode {
  try {
    const val = localStorage.getItem("deskllm-theme");
    if (val === "light" || val === "dark" || val === "system") return val;
  } catch {
    // ignore
  }
  return DEFAULT_APPEARANCE.theme;
}

function readBgStyle(): BackgroundStyle {
  try {
    const val = localStorage.getItem("deskllm-bg-style");
    if (val === "solid" || val === "ambient") return val;
  } catch {
    // ignore
  }
  return DEFAULT_APPEARANCE.backgroundStyle;
}

function nearestZoomLevel(val: number): number {
  let best: number = ZOOM_LEVELS[0];
  let bestDiff = Math.abs(val - best);
  for (const lvl of ZOOM_LEVELS) {
    const diff = Math.abs(val - lvl);
    if (diff < bestDiff) {
      best = lvl;
      bestDiff = diff;
    }
  }
  return best;
}

export function useAppearance() {
  const [theme, setThemeState] = useState<ThemeMode>(readTheme);
  const [backgroundStyle, setBgStyleState] = useState<BackgroundStyle>(readBgStyle);
  const [gradientIntensity, setGradientIntensityState] = useState<number>(() =>
    readNum("deskllm-gradient-intensity", DEFAULT_APPEARANCE.gradientIntensity, 0, 100)
  );
  const [glassEnabled, setGlassEnabledState] = useState<boolean>(() =>
    readBool("deskllm-glass-enabled", DEFAULT_APPEARANCE.glassEnabled)
  );
  const [blurPx, setBlurPxState] = useState<number>(() =>
    readNum("deskllm-blur-px", DEFAULT_APPEARANCE.blurPx, 0, 32)
  );
  const [reducedTransparency, setReducedTransparencyState] = useState<boolean>(() =>
    readBool("deskllm-reduced-transparency", DEFAULT_APPEARANCE.reducedTransparency)
  );
  const [reducedMotion, setReducedMotionState] = useState<boolean>(() => {
    const sys =
      typeof window !== "undefined" && window.matchMedia
        ? window.matchMedia("(prefers-reduced-motion: reduce)").matches
        : false;
    return readBool("deskllm-reduced-motion", sys);
  });
  const [sidebarCollapsed, setSidebarCollapsedState] = useState<boolean>(() =>
    readBool("deskllm-sidebar-collapsed", DEFAULT_APPEARANCE.sidebarCollapsed)
  );
  const [zoomPercent, setZoomPercentState] = useState<number>(() =>
    nearestZoomLevel(readNum("deskllm-zoom-percent", DEFAULT_APPEARANCE.zoomPercent, 75, 200))
  );
  const [zoomToast, setZoomToast] = useState<number | null>(null);
  const zoomTimerRef = useRef<number | null>(null);

  const [systemDark, setSystemDark] = useState<boolean>(() =>
    typeof window !== "undefined" && window.matchMedia
      ? window.matchMedia("(prefers-color-scheme: dark)").matches
      : true
  );

  useEffect(() => {
    if (typeof window === "undefined" || !window.matchMedia) return;
    const mq = window.matchMedia("(prefers-color-scheme: dark)");
    const listener = (e: MediaQueryListEvent) => setSystemDark(e.matches);
    mq.addEventListener("change", listener);
    return () => mq.removeEventListener("change", listener);
  }, []);

  const resolvedDark = theme === "dark" || (theme === "system" && systemDark);

  useEffect(() => {
    const root = document.documentElement;
    root.classList.toggle("dark", resolvedDark);
    root.setAttribute("data-theme", resolvedDark ? "dark" : "light");
  }, [resolvedDark]);

  useEffect(() => {
    document.documentElement.setAttribute("data-bg-style", backgroundStyle);
  }, [backgroundStyle]);

  useEffect(() => {
    document.documentElement.style.setProperty(
      "--gradient-intensity",
      String(gradientIntensity / 100)
    );
  }, [gradientIntensity]);

  useEffect(() => {
    document.documentElement.classList.toggle("glass-disabled", !glassEnabled);
  }, [glassEnabled]);

  useEffect(() => {
    document.documentElement.style.setProperty("--glass-blur-px", `${blurPx}px`);
  }, [blurPx]);

  useEffect(() => {
    document.documentElement.classList.toggle("reduced-transparency", reducedTransparency);
  }, [reducedTransparency]);

  useEffect(() => {
    document.documentElement.classList.toggle("reduced-motion", reducedMotion);
  }, [reducedMotion]);

  useEffect(() => {
    void applyAppZoom(zoomPercent);
  }, [zoomPercent]);

  const flashZoom = useCallback((pct: number) => {
    setZoomToast(pct);
    if (zoomTimerRef.current !== null) {
      window.clearTimeout(zoomTimerRef.current);
    }
    zoomTimerRef.current = window.setTimeout(() => {
      setZoomToast(null);
    }, 1200);
  }, []);

  const setZoomPercent = useCallback(
    (next: number, showIndicator = false) => {
      const snapped = nearestZoomLevel(next);
      setZoomPercentState(snapped);
      try {
        localStorage.setItem("deskllm-zoom-percent", String(snapped));
      } catch {
        // ignore
      }
      if (showIndicator) flashZoom(snapped);
    },
    [flashZoom]
  );

  const stepZoom = useCallback(
    (delta: 1 | -1) => {
      setZoomPercentState((current) => {
        const idx = ZOOM_LEVELS.indexOf(current as (typeof ZOOM_LEVELS)[number]);
        const safeIdx = idx === -1 ? ZOOM_LEVELS.indexOf(100) : idx;
        const nextIdx = Math.max(0, Math.min(ZOOM_LEVELS.length - 1, safeIdx + delta));
        const nextVal = ZOOM_LEVELS[nextIdx];
        try {
          localStorage.setItem("deskllm-zoom-percent", String(nextVal));
        } catch {
          // ignore
        }
        flashZoom(nextVal);
        return nextVal;
      });
    },
    [flashZoom]
  );

  // Global Ctrl/Cmd + Mouse Wheel & Keyboard (+, =, -, 0) zoom handlers
  useEffect(() => {
    const onWheel = (e: WheelEvent) => {
      if (!e.ctrlKey && !e.metaKey) return;
      e.preventDefault();
      if (e.deltaY < 0) stepZoom(1);
      else if (e.deltaY > 0) stepZoom(-1);
    };

    const onKeyDown = (e: KeyboardEvent) => {
      if (!e.ctrlKey && !e.metaKey) return;
      if (e.key === "+" || e.key === "=" || e.code === "NumpadAdd") {
        e.preventDefault();
        stepZoom(1);
      } else if (e.key === "-" || e.key === "_" || e.code === "NumpadSubtract") {
        e.preventDefault();
        stepZoom(-1);
      } else if (e.key === "0" || e.code === "Numpad0") {
        e.preventDefault();
        setZoomPercent(100, true);
      }
    };

    window.addEventListener("wheel", onWheel, { passive: false });
    window.addEventListener("keydown", onKeyDown);
    return () => {
      window.removeEventListener("wheel", onWheel);
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [stepZoom, setZoomPercent]);

  const setTheme = useCallback((next: ThemeMode) => {
    setThemeState(next);
    try {
      localStorage.setItem("deskllm-theme", next);
    } catch {}
  }, []);

  const setBackgroundStyle = useCallback((next: BackgroundStyle) => {
    setBgStyleState(next);
    try {
      localStorage.setItem("deskllm-bg-style", next);
    } catch {}
  }, []);

  const setGradientIntensity = useCallback((next: number) => {
    const clamped = Math.max(0, Math.min(100, Math.round(next)));
    setGradientIntensityState(clamped);
    try {
      localStorage.setItem("deskllm-gradient-intensity", String(clamped));
    } catch {}
  }, []);

  const setGlassEnabled = useCallback((next: boolean) => {
    setGlassEnabledState(next);
    try {
      localStorage.setItem("deskllm-glass-enabled", String(next));
    } catch {}
  }, []);

  const setBlurPx = useCallback((next: number) => {
    const clamped = Math.max(0, Math.min(32, Math.round(next)));
    setBlurPxState(clamped);
    try {
      localStorage.setItem("deskllm-blur-px", String(clamped));
    } catch {}
  }, []);

  const setReducedTransparency = useCallback((next: boolean) => {
    setReducedTransparencyState(next);
    try {
      localStorage.setItem("deskllm-reduced-transparency", String(next));
    } catch {}
  }, []);

  const setReducedMotion = useCallback((next: boolean) => {
    setReducedMotionState(next);
    try {
      localStorage.setItem("deskllm-reduced-motion", String(next));
    } catch {}
  }, []);

  const setSidebarCollapsed = useCallback((next: boolean) => {
    setSidebarCollapsedState(next);
    try {
      localStorage.setItem("deskllm-sidebar-collapsed", String(next));
    } catch {}
  }, []);

  const resetAppearance = useCallback(() => {
    setTheme(DEFAULT_APPEARANCE.theme);
    setBackgroundStyle(DEFAULT_APPEARANCE.backgroundStyle);
    setGradientIntensity(DEFAULT_APPEARANCE.gradientIntensity);
    setGlassEnabled(DEFAULT_APPEARANCE.glassEnabled);
    setBlurPx(DEFAULT_APPEARANCE.blurPx);
    setReducedTransparency(DEFAULT_APPEARANCE.reducedTransparency);
    setReducedMotion(DEFAULT_APPEARANCE.reducedMotion);
    setSidebarCollapsed(DEFAULT_APPEARANCE.sidebarCollapsed);
    setZoomPercent(DEFAULT_APPEARANCE.zoomPercent, true);
  }, [
    setTheme,
    setBackgroundStyle,
    setGradientIntensity,
    setGlassEnabled,
    setBlurPx,
    setReducedTransparency,
    setReducedMotion,
    setSidebarCollapsed,
    setZoomPercent,
  ]);

  return {
    theme,
    resolvedDark,
    backgroundStyle,
    gradientIntensity,
    glassEnabled,
    blurPx,
    reducedTransparency,
    reducedMotion,
    sidebarCollapsed,
    zoomPercent,
    zoomToast,
    setTheme,
    setBackgroundStyle,
    setGradientIntensity,
    setGlassEnabled,
    setBlurPx,
    setReducedTransparency,
    setReducedMotion,
    setSidebarCollapsed,
    setZoomPercent,
    stepZoom,
    resetAppearance,
  };
}
