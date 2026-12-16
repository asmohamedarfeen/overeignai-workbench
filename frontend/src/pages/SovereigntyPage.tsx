import { useCallback, useEffect, useState } from "react";
import { Activity, RefreshCw, ShieldAlert, ShieldCheck } from "lucide-react";
import { getEvents, getSovereignty } from "../services/auditService";
import { getHealth } from "../services/workbenchService";
import type { AuditEntry, HealthResponse, SovereigntyStatus } from "../types/api";
import { formatTimestamp } from "../utils/formatters";

const MODULES = ["", "router", "planner", "rag", "sandbox", "documents", "vision_ocr", "audit"];

/** Live air-gap sovereignty telemetry and structured audit log explorer. */
export function SovereigntyPage() {
  const [sovereignty, setSovereignty] = useState<SovereigntyStatus | null>(null);
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [events, setEvents] = useState<AuditEntry[]>([]);
  const [moduleFilter, setModuleFilter] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadTelemetry = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [sov, hlth, evts] = await Promise.all([
        getSovereignty(),
        getHealth(),
        getEvents({ limit: 50, module: moduleFilter || undefined }),
      ]);
      setSovereignty(sov);
      setHealth(hlth);
      setEvents(evts);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load sovereignty telemetry.");
    } finally {
      setLoading(false);
    }
  }, [moduleFilter]);

  useEffect(() => {
    void loadTelemetry();
  }, [loadTelemetry]);

  const cards = [
    {
      label: "Air-Gapped Mode",
      value: sovereignty?.air_gapped ? "VERIFIED" : "UNVERIFIED",
      accent: sovereignty?.air_gapped ? "text-emerald-400" : "text-amber-400",
      icon: ShieldCheck,
    },
    {
      label: "External Calls",
      value: String(sovereignty?.external_calls ?? 0),
      accent: (sovereignty?.external_calls ?? 0) === 0 ? "text-emerald-400" : "text-rose-400",
      icon: ShieldAlert,
    },
    {
      label: "Blocked Egress Attempts",
      value: String(sovereignty?.blocked_attempts ?? 0),
      accent: "text-amber-400",
      icon: ShieldAlert,
    },
    {
      label: "Local Inference Calls",
      value: String(sovereignty?.local_calls ?? 0),
      accent: "text-cyan-400",
      icon: Activity,
    },
  ];

  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-lg font-semibold tracking-tight text-slate-100">
            Sovereignty &amp; Audit
          </h1>
          <p className="text-xs text-slate-400">
            Live air-gap egress telemetry and structured local inference audit log.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <div className="text-xs text-slate-400">
            Backend:{" "}
            <span className="font-mono text-emerald-400">{health?.status ?? "unknown"}</span>
            {health?.settings?.ollama_base_url && (
              <span className="ml-3 font-mono text-slate-500">
                Ollama: {health.settings.ollama_base_url}
              </span>
            )}
          </div>
          <button
            type="button"
            onClick={() => void loadTelemetry()}
            disabled={loading}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-slate-200 transition hover:bg-slate-800 disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            Refresh
          </button>
        </div>
      </div>

      {error && (
        <div
          role="alert"
          className="rounded-lg border border-rose-500/40 bg-rose-500/10 p-3 text-xs text-rose-300"
        >
          {error}
        </div>
      )}

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {cards.map(({ label, value, accent, icon: Icon }) => (
          <div
            key={label}
            className="rounded-xl border border-slate-800/90 bg-[var(--bg-surface)] p-4"
          >
            <div className="flex items-center justify-between text-xs text-slate-400">
              <span>{label}</span>
              <Icon className={`h-4 w-4 ${accent}`} />
            </div>
            <div className={`mt-2 font-mono text-2xl font-semibold tabular-nums ${accent}`}>
              {value}
            </div>
          </div>
        ))}
      </div>

      <section className="space-y-3 rounded-xl border border-slate-800/90 bg-[var(--bg-surface)] p-4">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-3">
          <h2 className="text-sm font-semibold text-slate-100">Audit Events</h2>
          <select
            aria-label="Filter audit events by module"
            value={moduleFilter}
            onChange={(e) => setModuleFilter(e.target.value)}
            className="rounded-lg border border-slate-800 bg-slate-950 px-2.5 py-1.5 text-xs text-slate-200"
          >
            {MODULES.map((m) => (
              <option key={m || "all"} value={m}>
                {m ? `Module: ${m}` : "All Modules"}
              </option>
            ))}
          </select>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead>
              <tr className="border-b border-slate-800 text-slate-400">
                <th scope="col" className="py-2 pr-4 font-medium">Timestamp</th>
                <th scope="col" className="py-2 pr-4 font-medium">Module</th>
                <th scope="col" className="py-2 pr-4 font-medium">Action</th>
                <th scope="col" className="py-2 pr-4 font-medium">Actor</th>
                <th scope="col" className="py-2 pr-4 font-medium">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70">
              {events.length === 0 ? (
                <tr>
                  <td colSpan={5} className="py-6 text-center text-slate-500">
                    No audit events recorded.
                  </td>
                </tr>
              ) : (
                events.map((ev) => (
                  <tr key={ev.id} className="text-slate-300 hover:bg-slate-900/40">
                    <td className="py-2 pr-4 font-mono text-[11px] tabular-nums text-slate-400">
                      {formatTimestamp(ev.timestamp)}
                    </td>
                    <td className="py-2 pr-4 font-mono text-cyan-300">{ev.module}</td>
                    <td className="py-2 pr-4">{ev.action}</td>
                    <td className="py-2 pr-4 font-mono text-slate-400">{ev.actor}</td>
                    <td className="py-2 pr-4">
                      <span className="rounded bg-emerald-500/10 px-2 py-0.5 font-mono text-[11px] text-emerald-400">
                        {ev.status}
                      </span>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
