import { useEffect, useMemo, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Scatter,
  ScatterChart,
  Tooltip,
  XAxis,
  YAxis,
  ZAxis,
} from "recharts";
import { Download } from "lucide-react";
import { api } from "../services/api";
import { DropdownSelect, StatusDot } from "../components/ui";
import type { ExperimentDetailResponse, ExperimentSummaryItem } from "../types/api";

export function ResultsPage() {
  const [experiments, setExperiments] = useState<ExperimentSummaryItem[]>([]);
  const [selectedId, setSelectedId] = useState("");
  const [detail, setDetail] = useState<ExperimentDetailResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [maxRamGb, setMaxRamGb] = useState<string>("");
  const [minF1, setMinF1] = useState<string>("");

  useEffect(() => {
    api
      .listExperiments()
      .then((list) => {
        setExperiments(list);
        if (list.length > 0) setSelectedId(list[0].experiment_id);
      })
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    if (!selectedId) return;
    api.getExperiment(selectedId).then(setDetail).catch(() => setDetail(null));
  }, [selectedId]);

  const rows = detail?.report.configuration_summaries ?? [];

  const filteredIds = useMemo(() => {
    const ramLimitMb = maxRamGb ? Number(maxRamGb) * 1024 : null;
    const f1Limit = minF1 ? Number(minF1) : null;
    return new Set(
      rows
        .filter((r) => {
          if (ramLimitMb != null && (r.total_app_peak_ram_mb ?? Infinity) > ramLimitMb) {
            return false;
          }
          if (f1Limit != null && (r.token_f1_mean ?? -1) < f1Limit) {
            return false;
          }
          return true;
        })
        .map((r) => r.config_id)
    );
  }, [rows, maxRamGb, minF1]);

  const scatterData = rows.map((r) => ({
    name: `${r.config_id} (${r.quantization} ${r.rag_enabled ? "+RAG" : "Direct"})`,
    ramGb: Number(((r.total_app_peak_ram_mb ?? 0) / 1024).toFixed(2)),
    f1: Number((r.token_f1_mean ?? 0).toFixed(3)),
    e2eSec: Number(((r.end_to_end_ms_mean ?? 0) / 1000).toFixed(2)),
    pareto: r.is_pareto_optimal && filteredIds.has(r.config_id),
  }));

  return (
    <div className="h-full overflow-y-auto px-8 py-6 max-w-[1080px] mx-auto space-y-7">
      {/* Workbench Header */}
      <header className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-[22px] font-semibold tracking-[-0.02em]">Experiment Results</h1>
          <p className="text-[12.5px]" style={{ color: "var(--fg-muted)" }}>
            Verified empirical outputs from <code className="font-mono">research/results/processed/</code>.
          </p>
        </div>

        {experiments.length > 0 && (
          <div className="flex flex-wrap items-center gap-2">
            <DropdownSelect
              ariaLabel="Select recorded experiment"
              value={selectedId}
              align="right"
              className="min-w-[240px]"
              options={experiments.map((exp) => ({
                value: exp.experiment_id,
                label: exp.experiment_id,
                sublabel: `${exp.total_steady_runs} steady runs · ${exp.configs_count} configs`,
              }))}
              onChange={setSelectedId}
            />

            {selectedId && (
              <div className="inline-flex items-center gap-1">
                {(["csv", "json", "rubric"] as const).map((fmt) => (
                  <a
                    key={fmt}
                    href={api.getExportUrl(selectedId, fmt)}
                    className="inline-flex items-center gap-1 rounded-[6px] border px-2.5 py-1.5 text-[12px] font-medium transition-colors"
                    style={{
                      backgroundColor: "var(--bg-surface)",
                      borderColor: "var(--border-subtle)",
                      color: "var(--fg-secondary)",
                    }}
                  >
                    <Download className="w-3 h-3" />
                    {fmt === "rubric" ? "Rubric" : fmt.toUpperCase()}
                  </a>
                ))}
              </div>
            )}
          </div>
        )}
      </header>

      {loading ? (
        <p className="py-12 text-[13px]" style={{ color: "var(--fg-muted)" }}>
          Loading recorded experiments...
        </p>
      ) : !detail ? (
        <div
          className="py-14 text-center space-y-1.5 border-y"
          style={{ borderColor: "var(--border-subtle)" }}
        >
          <p className="text-[14px] font-medium">No experiment results found</p>
          <p className="text-[12.5px]" style={{ color: "var(--fg-muted)" }}>
            Run <code className="font-mono">python research/benchmark/run_benchmark.py</code> to
            collect verified factorial measurements.
          </p>
        </div>
      ) : (
        <>
          {/* Compact Hardware Budget Constraint Strip */}
          <div
            className="flex flex-wrap items-center justify-between gap-3 py-2.5 border-y text-[12px]"
            style={{ borderColor: "var(--border-subtle)" }}
          >
            <div className="flex flex-wrap items-center gap-4">
              <span className="font-medium" style={{ color: "var(--fg-secondary)" }}>
                Constraint Filter
              </span>
              <label className="inline-flex items-center gap-1.5">
                <span style={{ color: "var(--fg-muted)" }}>Max Total RAM (GB)</span>
                <input
                  type="number"
                  step={0.5}
                  min={1}
                  placeholder="Any"
                  value={maxRamGb}
                  onChange={(e) => setMaxRamGb(e.target.value)}
                  className="w-20 rounded-[5px] border px-2 py-0.5 font-mono text-[12px]"
                  style={{ backgroundColor: "var(--bg-input)", borderColor: "var(--border-subtle)" }}
                />
              </label>
              <label className="inline-flex items-center gap-1.5">
                <span style={{ color: "var(--fg-muted)" }}>Min Token-F1</span>
                <input
                  type="number"
                  step={0.05}
                  min={0}
                  max={1}
                  placeholder="Any"
                  value={minF1}
                  onChange={(e) => setMinF1(e.target.value)}
                  className="w-20 rounded-[5px] border px-2 py-0.5 font-mono text-[12px]"
                  style={{ backgroundColor: "var(--bg-input)", borderColor: "var(--border-subtle)" }}
                />
              </label>
            </div>
            <span className="font-mono tabular-nums" style={{ color: "var(--fg-muted)" }}>
              {detail.report.total_steady_runs} steady runs · {detail.report.failures_count} failures ·{" "}
              {filteredIds.size}/{rows.length} match
            </span>
          </div>

          {/* Primary Scientific Matrix Table */}
          <section className="space-y-2">
            <h2 className="text-[14px] font-medium">Factorial Configuration Matrix</h2>
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse">
                <thead>
                  <tr
                    className="border-b text-[11.5px]"
                    style={{ borderColor: "var(--border-subtle)", color: "var(--fg-muted)" }}
                  >
                    <th className="py-2 pr-3 font-medium">ID</th>
                    <th className="py-2 px-2.5 font-medium">Quant</th>
                    <th className="py-2 px-2.5 font-medium">RAG</th>
                    <th className="py-2 px-2.5 font-medium text-right">Token-F1</th>
                    <th className="py-2 px-2.5 font-medium text-right">Abstention</th>
                    <th className="py-2 px-2.5 font-medium text-right">Recall / MRR</th>
                    <th className="py-2 px-2.5 font-medium text-right">Gen tok/s</th>
                    <th className="py-2 px-2.5 font-medium text-right">E2E (s)</th>
                    <th className="py-2 px-2.5 font-medium text-right">Model RAM</th>
                    <th className="py-2 px-2.5 font-medium text-right">Backend RAM</th>
                    <th className="py-2 pl-2.5 text-right font-medium">Pareto</th>
                  </tr>
                </thead>
                <tbody className="hairline-divide font-mono text-[12px] tabular-nums">
                  {rows.map((r) => {
                    const meets = filteredIds.has(r.config_id);
                    return (
                      <tr key={r.config_id} style={{ opacity: meets ? 1 : 0.38 }}>
                        <td className="py-2.5 pr-3 font-semibold">{r.config_id}</td>
                        <td className="py-2.5 px-2.5">{r.quantization}</td>
                        <td
                          className="py-2.5 px-2.5"
                          style={{ color: r.rag_enabled ? "var(--fg-primary)" : "var(--fg-muted)" }}
                        >
                          {r.rag_enabled ? "On" : "Off"}
                        </td>
                        <td className="py-2.5 px-2.5 text-right">
                          {r.token_f1_mean?.toFixed(4) ?? "—"}
                        </td>
                        <td className="py-2.5 px-2.5 text-right">
                          {r.abstention_accuracy != null
                            ? `${(r.abstention_accuracy * 100).toFixed(0)}%`
                            : "—"}
                        </td>
                        <td className="py-2.5 px-2.5 text-right" style={{ color: "var(--fg-secondary)" }}>
                          {r.recall_at_k != null
                            ? `${r.recall_at_k.toFixed(2)} / ${r.mrr?.toFixed(2) ?? "—"}`
                            : "—"}
                        </td>
                        <td className="py-2.5 px-2.5 text-right">
                          {r.generation_tps_mean?.toFixed(2) ?? "—"}
                        </td>
                        <td className="py-2.5 px-2.5 text-right">
                          {r.end_to_end_ms_mean != null
                            ? (r.end_to_end_ms_mean / 1000).toFixed(2)
                            : "—"}
                        </td>
                        <td className="py-2.5 px-2.5 text-right">
                          {r.inference_peak_ram_mb != null
                            ? `${r.inference_peak_ram_mb.toFixed(0)} MB`
                            : "—"}
                        </td>
                        <td className="py-2.5 px-2.5 text-right" style={{ color: "var(--fg-secondary)" }}>
                          {r.backend_peak_ram_mb != null
                            ? `${r.backend_peak_ram_mb.toFixed(0)} MB`
                            : "—"}
                        </td>
                        <td className="py-2.5 pl-2.5 text-right">
                          {r.is_pareto_optimal ? (
                            <span className="inline-flex items-center gap-1.5">
                              <StatusDot tone="ok" />
                              Optimal
                            </span>
                          ) : (
                            <span style={{ color: "var(--fg-muted)" }}>—</span>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </section>

          {/* Scientific Comparison Charts */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            <section className="space-y-2">
              <h2 className="text-[13.5px] font-medium">Answer Quality by Configuration</h2>
              <div
                className="h-60 rounded-[9px] border p-3"
                style={{
                  backgroundColor: "var(--bg-surface)",
                  borderColor: "var(--border-subtle)",
                }}
              >
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={rows}>
                    <CartesianGrid strokeDasharray="3 3" stroke="var(--chart-grid)" />
                    <XAxis
                      dataKey="config_id"
                      tick={{ fontSize: 11, fill: "var(--chart-axis)" }}
                      stroke="var(--chart-grid)"
                    />
                    <YAxis
                      domain={[0, 1]}
                      tick={{ fontSize: 11, fill: "var(--chart-axis)" }}
                      stroke="var(--chart-grid)"
                      width={36}
                    />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: "var(--bg-surface)",
                        borderColor: "var(--border-subtle)",
                        borderRadius: "8px",
                        fontSize: "12px",
                      }}
                    />
                    <Legend wrapperStyle={{ fontSize: "11.5px" }} />
                    <Bar
                      dataKey="token_f1_mean"
                      name="Token-F1"
                      fill="var(--chart-primary)"
                      radius={[3, 3, 0, 0]}
                      isAnimationActive={false}
                    />
                    <Bar
                      dataKey="abstention_accuracy"
                      name="Abstention"
                      fill="var(--chart-highlight)"
                      radius={[3, 3, 0, 0]}
                      isAnimationActive={false}
                    />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </section>

            <section className="space-y-2">
              <h2 className="text-[13.5px] font-medium">
                Pareto Trade-Off: Total Peak RAM (GB) vs. Token-F1
              </h2>
              <div
                className="h-60 rounded-[9px] border p-3"
                style={{
                  backgroundColor: "var(--bg-surface)",
                  borderColor: "var(--border-subtle)",
                }}
              >
                <ResponsiveContainer width="100%" height="100%">
                  <ScatterChart>
                    <CartesianGrid strokeDasharray="3 3" stroke="var(--chart-grid)" />
                    <XAxis
                      dataKey="ramGb"
                      name="Total RAM"
                      unit=" GB"
                      type="number"
                      tick={{ fontSize: 11, fill: "var(--chart-axis)" }}
                      stroke="var(--chart-grid)"
                    />
                    <YAxis
                      dataKey="f1"
                      name="Token-F1"
                      domain={[0, 0.7]}
                      type="number"
                      tick={{ fontSize: 11, fill: "var(--chart-axis)" }}
                      stroke="var(--chart-grid)"
                      width={38}
                    />
                    <ZAxis dataKey="e2eSec" range={[60, 220]} name="E2E Latency (s)" />
                    <Tooltip
                      cursor={{ strokeDasharray: "3 3" }}
                      contentStyle={{
                        backgroundColor: "var(--bg-surface)",
                        borderColor: "var(--border-subtle)",
                        borderRadius: "8px",
                        fontSize: "12px",
                      }}
                    />
                    <Legend wrapperStyle={{ fontSize: "11.5px" }} />
                    <Scatter
                      name="Pareto Optimal"
                      data={scatterData.filter((d) => d.pareto)}
                      fill="var(--chart-highlight)"
                      isAnimationActive={false}
                    />
                    <Scatter
                      name="Other / Filtered"
                      data={scatterData.filter((d) => !d.pareto)}
                      fill="var(--chart-secondary)"
                      isAnimationActive={false}
                    />
                  </ScatterChart>
                </ResponsiveContainer>
              </div>
            </section>
          </div>

          {/* Paired Wilcoxon Statistical Comparison Table */}
          {detail.report.rag_paired_comparisons.length > 0 && (
            <section className="space-y-2">
              <h2 className="text-[14px] font-medium">
                Paired RAG Effect & Overhead (Wilcoxon Signed-Rank)
              </h2>
              <div className="overflow-x-auto">
                <table className="w-full text-left border-collapse">
                  <thead>
                    <tr
                      className="border-b text-[11.5px]"
                      style={{ borderColor: "var(--border-subtle)", color: "var(--fg-muted)" }}
                    >
                      <th className="py-2 pr-3 font-medium">Quantization</th>
                      <th className="py-2 px-3 font-medium text-right">Δ Token-F1 (RAG − Direct)</th>
                      <th className="py-2 px-3 font-medium text-right">F1 p-value</th>
                      <th className="py-2 px-3 font-medium text-right">Δ Latency (ms)</th>
                      <th className="py-2 px-3 font-medium text-right">Latency p-value</th>
                      <th className="py-2 pl-3 font-medium text-right">RAG Backend RAM Overhead</th>
                    </tr>
                  </thead>
                  <tbody
                    className="divide-y font-mono text-[12px] tabular-nums"
                    style={{ borderColor: "var(--border-subtle)" }}
                  >
                    {detail.report.rag_paired_comparisons.map((cmp) => (
                      <tr key={cmp.quantization}>
                        <td className="py-2.5 pr-3 font-medium">{cmp.quantization}</td>
                        <td className="py-2.5 px-3 text-right">
                          {cmp.paired_token_f1.mean_diff_b_minus_a != null
                            ? `${cmp.paired_token_f1.mean_diff_b_minus_a >= 0 ? "+" : ""}${cmp.paired_token_f1.mean_diff_b_minus_a.toFixed(4)}`
                            : "—"}
                        </td>
                        <td className="py-2.5 px-3 text-right" style={{ color: "var(--fg-secondary)" }}>
                          {cmp.paired_token_f1.p_value != null
                            ? cmp.paired_token_f1.p_value.toFixed(5)
                            : "—"}
                        </td>
                        <td className="py-2.5 px-3 text-right">
                          {cmp.paired_end_to_end_ms.mean_diff_b_minus_a != null
                            ? `${cmp.paired_end_to_end_ms.mean_diff_b_minus_a >= 0 ? "+" : ""}${cmp.paired_end_to_end_ms.mean_diff_b_minus_a.toFixed(0)}`
                            : "—"}
                        </td>
                        <td className="py-2.5 px-3 text-right" style={{ color: "var(--fg-secondary)" }}>
                          {cmp.paired_end_to_end_ms.p_value != null
                            ? cmp.paired_end_to_end_ms.p_value.toFixed(5)
                            : "—"}
                        </td>
                        <td className="py-2.5 pl-3 text-right">
                          {cmp.rag_backend_ram_overhead_mb != null
                            ? `+${cmp.rag_backend_ram_overhead_mb.toFixed(0)} MB`
                            : "—"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          )}

          <p className="text-[12px] leading-relaxed" style={{ color: "var(--fg-muted)" }}>
            {detail.report.methodological_note}
          </p>
        </>
      )}
    </div>
  );
}
