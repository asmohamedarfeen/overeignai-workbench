import { useEffect, useState } from "react";
import {
  Bot,
  Cpu,
  Database,
  ShieldCheck,
  TerminalSquare,
} from "lucide-react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import { SovereigntyBadge } from "../components/SovereigntyBadge";
import { getSovereignty } from "../services/auditService";
import type { SovereigntyStatus } from "../types/api";

const NAV_ITEMS = [
  { to: "/", label: "Workbench", icon: Bot, end: true },
  { to: "/rag", label: "Knowledge Base", icon: Database, end: false },
  { to: "/tools", label: "Sandbox & Docs", icon: TerminalSquare, end: false },
  { to: "/sovereignty", label: "Sovereignty & Audit", icon: ShieldCheck, end: false },
] as const;

const ROUTE_TITLES: Record<string, string> = {
  "/": "Multi-Agent Workbench",
  "/rag": "Local Hybrid Knowledge Base",
  "/tools": "Isolated Sandbox & Deliverables",
  "/sovereignty": "Sovereignty & Audit Telemetry",
};

/** Persistent sidebar + top telemetry shell for SovereignAI Workbench. */
export function AppLayout() {
  const location = useLocation();
  const [sovereignty, setSovereignty] = useState<SovereigntyStatus | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let mounted = true;
    const load = async () => {
      try {
        const data = await getSovereignty();
        if (mounted) setSovereignty(data);
      } catch {
        // Keep last known telemetry if backend is temporarily unreachable.
      } finally {
        if (mounted) setLoading(false);
      }
    };
    void load();
    const timer = window.setInterval(() => void load(), 30000);
    return () => {
      mounted = false;
      window.clearInterval(timer);
    };
  }, []);

  const pageTitle = ROUTE_TITLES[location.pathname] ?? "SovereignAI Workbench";

  return (
    <div className="flex min-h-screen bg-slate-950 text-slate-100">
      <aside className="flex w-64 shrink-0 flex-col border-r border-slate-800 bg-[#0b1120]">
        <div className="flex h-14 items-center gap-2.5 border-b border-slate-800 px-4">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg border border-cyan-500/40 bg-cyan-500/10 text-cyan-400">
            <Cpu className="h-4 w-4" />
          </div>
          <div>
            <div className="text-sm font-semibold tracking-tight text-slate-100">
              SovereignAI
            </div>
            <div className="font-mono text-[10px] uppercase tracking-widest text-emerald-400">
              Air-Gapped v0.1
            </div>
          </div>
        </div>

        <nav className="flex-1 space-y-1 p-3">
          {NAV_ITEMS.map(({ to, label, icon: Icon, end }) => (
            <NavLink
              key={to}
              to={to}
              end={end}
              className={({ isActive }) =>
                `flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium transition ${
                  isActive
                    ? "border border-cyan-500/30 bg-cyan-500/10 text-cyan-300"
                    : "border border-transparent text-slate-400 hover:bg-slate-900 hover:text-slate-200"
                }`
              }
            >
              <Icon className="h-4 w-4 shrink-0" />
              <span>{label}</span>
            </NavLink>
          ))}
        </nav>

        <div className="border-t border-slate-800 p-4 text-xs text-slate-400">
          <div className="font-medium text-slate-300">Local Inference Node</div>
          <div className="mt-1 truncate font-mono text-[11px] text-slate-500">
            {sovereignty?.ollama_base_url ?? "http://127.0.0.1:11434/v1"}
          </div>
          <div className="mt-2 flex items-center justify-between font-mono text-[11px]">
            <span>Local Calls</span>
            <span className="text-emerald-400">{sovereignty?.local_calls ?? 0}</span>
          </div>
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-14 items-center justify-between border-b border-slate-800 bg-slate-950/90 px-6 backdrop-blur">
          <h1 className="text-sm font-semibold tracking-wide text-slate-200">
            {pageTitle}
          </h1>
          <SovereigntyBadge
            airGapped={sovereignty?.air_gapped ?? true}
            externalCalls={sovereignty?.external_calls ?? 0}
            loading={loading}
          />
        </header>

        <main className="mx-auto w-full max-w-7xl flex-1 p-6">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
