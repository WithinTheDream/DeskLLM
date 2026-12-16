import { useEffect, useState } from "react";
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { api } from "../services/api";
import { useI18n } from "../i18n";
import { StatusDot } from "../components/ui";
import type { HardwareProfile, LiveTelemetry } from "../types/api";

interface SamplePoint {
  t: string;
  sysCpu: number;
  infRamGb: number;
  beRamGb: number;
}

export function MonitorPage() {
  const { t } = useI18n();
  const [telemetry, setTelemetry] = useState<LiveTelemetry | null>(null);
  const [hardware, setHardware] = useState<HardwareProfile | null>(null);
  const [history, setHistory] = useState<SamplePoint[]>([]);

  useEffect(() => {
    api.getHardware().then(setHardware).catch(() => undefined);

    const poll = async () => {
      if (document.hidden) return;
      try {
        const data = await api.getTelemetry();
        setTelemetry(data);
        const label = new Date().toLocaleTimeString([], {
          hour: "2-digit",
          minute: "2-digit",
          second: "2-digit",
        });
        setHistory((prev) => {
          const point = {
            t: label,
            sysCpu: data.system_cpu_percent,
            infRamGb: Number(((data.inference_rss_mb ?? 0) / 1024).toFixed(2)),
            beRamGb: Number((data.backend_rss_mb / 1024).toFixed(2)),
          };
          if (prev.length > 0 && prev[prev.length - 1].t === label) {
            return [...prev.slice(0, -1), point];
          }
          return [...prev.slice(-29), point];
        });
      } catch {
        // ignore transient poll failures
      }
    };

    void poll();
    const id = setInterval(() => void poll(), 2000);
    return () => clearInterval(id);
  }, []);

  const totalAppMb =
    (telemetry?.backend_rss_mb ?? 0) + (telemetry?.inference_rss_mb ?? 0);

  return (
    <div className="h-full overflow-y-auto px-8 py-6 max-w-[1040px] mx-auto space-y-7">
      <header className="flex flex-wrap items-baseline justify-between gap-2">
        <h1 className="text-[22px] font-semibold tracking-[-0.02em]">{t.monitor.title}</h1>
        <span className="text-[12px] inline-flex items-center gap-1.5" style={{ color: "var(--fg-muted)" }}>
          <StatusDot tone={telemetry?.inference_pid ? "ok" : "neutral"} />
          {telemetry?.active_model_id
            ? `${telemetry.active_model_id} (${telemetry.active_quantization}) · PID ${telemetry.inference_pid}`
            : t.monitor.engineIdle}
        </span>
      </header>

      {/* Compact System Utility Metric Strip (No Oversized Cards) */}
      <section
        className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 border-y divide-y sm:divide-y-0 sm:divide-x"
        style={{ borderColor: "var(--border-subtle)" }}
      >
        <div className="py-3.5 pr-4 space-y-0.5">
          <div className="text-[11.5px]" style={{ color: "var(--fg-muted)" }}>
            {t.monitor.systemCpu}
          </div>
          <div className="text-[20px] font-semibold font-mono tabular-nums">
            {telemetry ? `${telemetry.system_cpu_percent.toFixed(1)}%` : "—"}
          </div>
          <div className="text-[11px] font-mono" style={{ color: "var(--fg-muted)" }}>
            {hardware ? `${hardware.cpu_physical_cores}C / ${hardware.cpu_logical_threads}T` : "—"}
          </div>
        </div>

        <div className="py-3.5 sm:px-4 space-y-0.5">
          <div className="text-[11.5px]" style={{ color: "var(--fg-muted)" }}>
            {t.monitor.modelRam}
          </div>
          <div className="text-[20px] font-semibold font-mono tabular-nums">
            {telemetry?.inference_rss_mb != null
              ? `${(telemetry.inference_rss_mb / 1024).toFixed(2)} GB`
              : "0.00 GB"}
          </div>
          <div className="text-[11px] font-mono" style={{ color: "var(--fg-muted)" }}>
            {telemetry?.inference_rss_mb != null
              ? `${telemetry.inference_rss_mb.toFixed(0)} MB · llama-server`
              : t.monitor.noModelLoaded}
          </div>
        </div>

        <div className="py-3.5 sm:px-4 space-y-0.5">
          <div className="text-[11.5px]" style={{ color: "var(--fg-muted)" }}>
            {t.monitor.backendRam}
          </div>
          <div className="text-[20px] font-semibold font-mono tabular-nums">
            {telemetry ? `${telemetry.backend_rss_mb.toFixed(0)} MB` : "—"}
          </div>
          <div className="text-[11px] font-mono" style={{ color: "var(--fg-muted)" }}>
            {t.monitor.appTotal(totalAppMb.toFixed(0))}
          </div>
        </div>

        <div className="py-3.5 sm:px-4 space-y-0.5">
          <div className="text-[11.5px]" style={{ color: "var(--fg-muted)" }}>
            {t.monitor.systemRam}
          </div>
          <div className="text-[20px] font-semibold font-mono tabular-nums">
            {telemetry ? `${(telemetry.system_ram_used_mb / 1024).toFixed(2)} GB` : "—"}
          </div>
          <div className="text-[11px] font-mono" style={{ color: "var(--fg-muted)" }}>
            {telemetry
              ? t.monitor.ramFreeOf(
                  (telemetry.system_ram_available_mb / 1024).toFixed(1),
                  (telemetry.system_ram_total_mb / 1024).toFixed(1)
                )
              : "—"}
          </div>
        </div>

        <div className="py-3.5 sm:pl-4 space-y-0.5">
          <div className="text-[11.5px]" style={{ color: "var(--fg-muted)" }}>
            {t.monitor.gpuVram}
          </div>
          <div className="text-[20px] font-semibold font-mono tabular-nums">
            {telemetry?.gpu_vram_used_mb != null
              ? `${(telemetry.gpu_vram_used_mb / 1024).toFixed(2)} GB`
              : "CPU"}
          </div>
          <div className="text-[11px] font-mono" style={{ color: "var(--fg-muted)" }}>
            {telemetry?.gpu_vram_total_mb != null
              ? `/ ${(telemetry.gpu_vram_total_mb / 1024).toFixed(1)} GB · ${
                  telemetry.gpu_utilization_percent ?? 0
                }%`
              : t.monitor.cpuBaseline}
          </div>
        </div>
      </section>

      {/* Live Charts (Non-Animated for CPU Efficiency) */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <section className="space-y-2.5">
          <div className="flex items-center justify-between">
            <h2 className="text-[13.5px] font-medium">{t.monitor.chartMemTitle}</h2>
            <span className="text-[11.5px] font-mono" style={{ color: "var(--fg-muted)" }}>
              {t.monitor.chartMemSub}
            </span>
          </div>
          <div
            className="h-52 rounded-[9px] border p-3"
            style={{
              backgroundColor: "var(--bg-surface)",
              borderColor: "var(--border-subtle)",
            }}
          >
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={history} margin={{ top: 10, right: 8, left: 4, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="var(--chart-grid)" />
                <XAxis
                  dataKey="t"
                  tick={{ fontSize: 10, fill: "var(--chart-axis)" }}
                  stroke="var(--chart-grid)"
                />
                <YAxis
                  tick={{ fontSize: 10, fill: "var(--chart-axis)" }}
                  stroke="var(--chart-grid)"
                  tickFormatter={(v: number) => `${v} GB`}
                  width={58}
                />
                <Tooltip
                  contentStyle={{
                    backgroundColor: "var(--bg-surface)",
                    borderColor: "var(--border-subtle)",
                    borderRadius: "8px",
                    fontSize: "12px",
                  }}
                />
                <Line
                  type="monotone"
                  dataKey="infRamGb"
                  name={t.monitor.seriesModel}
                  stroke="var(--chart-highlight)"
                  strokeWidth={1.75}
                  dot={false}
                  isAnimationActive={false}
                />
                <Line
                  type="monotone"
                  dataKey="beRamGb"
                  name={t.monitor.seriesBackend}
                  stroke="var(--chart-secondary)"
                  strokeWidth={1.5}
                  dot={false}
                  isAnimationActive={false}
                />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </section>

        <section className="space-y-2.5">
          <div className="flex items-center justify-between">
            <h2 className="text-[13.5px] font-medium">{t.monitor.chartCpuTitle}</h2>
            <span className="text-[11.5px] font-mono" style={{ color: "var(--fg-muted)" }}>
              {t.monitor.chartCpuSub}
            </span>
          </div>
          <div
            className="h-52 rounded-[9px] border p-3"
            style={{
              backgroundColor: "var(--bg-surface)",
              borderColor: "var(--border-subtle)",
            }}
          >
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={history} margin={{ top: 10, right: 8, left: 4, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="var(--chart-grid)" />
                <XAxis
                  dataKey="t"
                  tick={{ fontSize: 10, fill: "var(--chart-axis)" }}
                  stroke="var(--chart-grid)"
                />
                <YAxis
                  domain={[0, 100]}
                  tick={{ fontSize: 10, fill: "var(--chart-axis)" }}
                  stroke="var(--chart-grid)"
                  unit="%"
                  width={42}
                />
                <Tooltip
                  contentStyle={{
                    backgroundColor: "var(--bg-surface)",
                    borderColor: "var(--border-subtle)",
                    borderRadius: "8px",
                    fontSize: "12px",
                  }}
                />
                <Line
                  type="monotone"
                  dataKey="sysCpu"
                  name={t.monitor.seriesCpu}
                  stroke="var(--chart-primary)"
                  strokeWidth={1.75}
                  dot={false}
                  isAnimationActive={false}
                />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </section>
      </div>

      {/* Host Hardware Specification Table */}
      {hardware && (
        <section className="space-y-2">
          <h2 className="text-[14px] font-medium">{t.monitor.hardwareTitle}</h2>
          <dl
            className="hairline-divide border-y text-[12.5px]"
            style={{ borderColor: "var(--border-subtle)" }}
          >
            {[
              [
                t.monitor.hwProcessor,
                `${hardware.cpu_model} (${hardware.cpu_physical_cores} cores / ${hardware.cpu_logical_threads} threads)`,
              ],
              [t.monitor.hwMemory, `${hardware.ram_total_gb} GB (${hardware.ram_available_gb} GB ${t.models.free})`],
              [
                t.monitor.hwGraphics,
                hardware.gpus.length > 0
                  ? `${hardware.gpus[0].name} (${(hardware.gpus[0].vram_total_mb / 1024).toFixed(1)} GB VRAM · Driver ${hardware.gpus[0].driver_version ?? "—"})`
                  : t.monitor.hwCpuOnly,
              ],
              [
                t.monitor.hwOs,
                `${hardware.os_name} ${hardware.os_release} (${hardware.architecture}) · Python ${hardware.python_version}`,
              ],
              [
                t.monitor.hwDisk,
                `${hardware.workspace_disk.mount_point} ${hardware.workspace_disk.free_gb} GB / ${hardware.workspace_disk.total_gb} GB`,
              ],
            ].map(([label, value]) => (
              <div key={label} className="py-2.5 flex flex-col sm:flex-row sm:justify-between gap-1">
                <dt style={{ color: "var(--fg-muted)" }}>{label}</dt>
                <dd className="font-mono text-right">{value}</dd>
              </div>
            ))}
          </dl>
        </section>
      )}
    </div>
  );
}
