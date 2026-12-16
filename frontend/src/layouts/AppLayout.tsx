import { useEffect, useState } from "react";
import {
  Cpu,
  Database,
  Menu,
  MessageSquare,
  Plus,
  ShieldAlert,
  ShieldCheck,
  Terminal,
  Trash2,
  X,
} from "lucide-react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { SovereigntyBadge } from "../components/SovereigntyBadge";
import { useWorkbenchStore } from "../store/workbenchStore";
import { formatRamGb } from "../utils/formatters";

const TOP_NAV_ITEMS = [
  { to: "/", label: "Workbench", end: true, icon: MessageSquare },
  { to: "/rag", label: "Knowledge Base", end: false, icon: Database },
  { to: "/sandbox", label: "Sandbox", end: false, icon: Terminal },
  { to: "/sovereignty", label: "Sovereignty", end: false, icon: ShieldCheck },
] as const;

const ROUTE_TITLES: Record<string, string> = {
  "/": "Workbench | SovereignAI Workbench",
  "/rag": "Knowledge Base | SovereignAI Workbench",
  "/sandbox": "Sandbox | SovereignAI Workbench",
  "/sovereignty": "Sovereignty & Audit | SovereignAI Workbench",
};

/** App shell with collapsible conversation sidebar, top navigation, and live sovereignty bar. */
export function AppLayout() {
  const location = useLocation();
  const navigate = useNavigate();
  const {
    state,
    refreshTelemetry,
    createThread,
    selectThread,
    deleteThread,
    loadSessions,
  } = useWorkbenchStore();
  const [sidebarOpen, setSidebarOpen] = useState(false);

  useEffect(() => {
    document.title = ROUTE_TITLES[location.pathname] ?? "SovereignAI Workbench";
  }, [location.pathname]);

  useEffect(() => {
    void refreshTelemetry();
    void loadSessions();
    const timer = window.setInterval(() => {
      void refreshTelemetry();
    }, 30000);
    return () => {
      window.clearInterval(timer);
    };
  }, [refreshTelemetry, loadSessions]);

  const handleNewThread = () => {
    createThread();
    setSidebarOpen(false);
    if (location.pathname !== "/") {
      navigate("/");
    }
  };

  const handleSelectThread = (threadId: string) => {
    selectThread(threadId);
    setSidebarOpen(false);
    if (location.pathname !== "/") {
      navigate("/");
    }
  };

  const airGapped = state.sovereignty?.air_gapped ?? true;
  const externalCalls = state.sovereignty?.external_calls ?? 0;
  const isSovereign = airGapped && externalCalls === 0;
  const residentCount = state.models.filter((m) => m.resident).length;

  return (
    <div className="flex h-screen overflow-hidden bg-[var(--bg-canvas)] text-slate-100">
      <a
        href="#main-content"
        className="visually-hidden fixed top-3 left-3 z-50 rounded-lg bg-cyan-500 px-3 py-2 text-xs font-semibold text-slate-950 shadow-lg"
      >
        Skip to main content
      </a>

      {sidebarOpen && (
        <button
          type="button"
          aria-label="Close sidebar"
          onClick={() => setSidebarOpen(false)}
          className="fixed inset-0 z-30 bg-black/65 backdrop-blur-xs lg:hidden"
        />
      )}

      <aside
        aria-label="Workspace sidebar"
        className={`fixed inset-y-0 left-0 z-40 flex w-72 shrink-0 flex-col border-r border-slate-800/90 bg-[var(--bg-surface)] transition-transform duration-200 lg:static lg:translate-x-0 ${
          sidebarOpen ? "translate-x-0" : "-translate-x-full"
        }`}
      >
        <div className="flex h-14 items-center justify-between border-b border-slate-800/90 px-4">
          <Link to="/" className="flex items-center gap-2.5 rounded-lg py-1">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg border border-cyan-500/40 bg-cyan-500/10 text-cyan-400">
              <Cpu className="h-4 w-4" />
            </div>
            <div>
              <div className="text-sm font-semibold tracking-tight text-slate-100">
                SovereignAI
              </div>
              <div className="font-mono text-[10px] uppercase tracking-widest text-emerald-400">
                Local Workbench
              </div>
            </div>
          </Link>
          <button
            type="button"
            aria-label="Close sidebar"
            onClick={() => setSidebarOpen(false)}
            className="rounded-md p-1.5 text-slate-400 hover:bg-slate-800 hover:text-slate-200 lg:hidden"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="p-3">
          <button
            type="button"
            onClick={handleNewThread}
            className="flex w-full items-center justify-center gap-2 rounded-xl border border-slate-700/90 bg-slate-900/90 px-3 py-2 text-xs font-semibold text-slate-100 transition hover:border-cyan-500/50 hover:bg-slate-800/90"
          >
            <Plus className="h-3.5 w-3.5 text-cyan-400" />
            New Thread
          </button>
        </div>

        <div className="flex-1 overflow-y-auto px-3 pb-3">
          <div className="mb-2 flex items-center justify-between px-2 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
            <span>Conversations</span>
            <span className="font-mono tabular-nums text-slate-400">
              {state.threads.length}
            </span>
          </div>
          <div className="space-y-1">
            {state.threads.map((thread) => {
              const isActive =
                thread.id === state.activeThreadId && location.pathname === "/";
              return (
                <div
                  key={thread.id}
                  className={`group flex w-full items-center gap-1 rounded-lg px-2 py-1.5 text-xs transition ${
                    isActive
                      ? "border border-cyan-500/35 bg-cyan-500/10 text-slate-100"
                      : "border border-transparent text-slate-400 hover:bg-slate-900/80 hover:text-slate-200"
                  }`}
                >
                  <button
                    type="button"
                    onClick={() => handleSelectThread(thread.id)}
                    aria-current={isActive ? "page" : undefined}
                    className="flex min-w-0 flex-1 items-center gap-2.5 text-left"
                  >
                    <MessageSquare
                      className={`h-3.5 w-3.5 shrink-0 ${
                        isActive ? "text-cyan-400" : "text-slate-500"
                      }`}
                    />
                    <span className="min-w-0 flex-1 truncate font-medium">
                      {thread.title}
                    </span>
                    {thread.messages.length > 0 && (
                      <span className="shrink-0 rounded bg-slate-900/90 px-1.5 py-0.5 font-mono text-[10px] tabular-nums text-slate-400">
                        {thread.messages.length}
                      </span>
                    )}
                  </button>
                  <button
                    type="button"
                    aria-label={`Delete ${thread.title}`}
                    onClick={() => void deleteThread(thread.id)}
                    className="shrink-0 rounded p-1 text-slate-500 opacity-0 transition hover:bg-slate-800 hover:text-rose-400 group-hover:opacity-100"
                  >
                    <Trash2 className="h-3 w-3" />
                  </button>
                </div>
              );
            })}
          </div>
        </div>

        <div className="space-y-3 border-t border-slate-800/90 p-3">
          <div>
            <div className="mb-1.5 flex items-center justify-between px-1 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
              <span>Local Models</span>
              <span className="font-mono tabular-nums text-slate-400">
                {residentCount > 0 ? `${residentCount} resident · ` : ""}
                {state.models.length}
              </span>
            </div>
            {state.models.length === 0 ? (
              <div className="rounded-lg border border-slate-800/80 bg-slate-950/60 px-2.5 py-2 text-[11px] text-slate-500">
                Connecting to Ollama...
              </div>
            ) : (
              <div className="max-h-36 space-y-1 overflow-y-auto pr-0.5">
                {state.models.map((model) => (
                  <div
                    key={model.id}
                    className="flex items-center justify-between gap-2 rounded-lg border border-slate-800/70 bg-slate-950/70 px-2.5 py-1.5 text-[11px]"
                  >
                    <div className="flex min-w-0 items-center gap-2">
                      <span
                        title={model.resident ? "Resident in memory" : "Loaded on demand"}
                        className={`h-1.5 w-1.5 shrink-0 rounded-full ${
                          model.resident ? "bg-emerald-400" : "bg-cyan-400/70"
                        }`}
                      />
                      <span className="truncate font-mono text-slate-200">
                        {model.id}
                      </span>
                    </div>
                    <span className="shrink-0 font-mono text-[10px] tabular-nums text-slate-400">
                      {formatRamGb(model.ram_gb)}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>

          <Link
            to="/sovereignty"
            onClick={() => setSidebarOpen(false)}
            className={`flex items-center justify-between rounded-full border px-3 py-1.5 text-xs font-medium transition hover:opacity-90 ${
              isSovereign
                ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-400"
                : "border-amber-500/30 bg-amber-500/10 text-amber-400"
            }`}
          >
            <span className="flex items-center gap-1.5">
              {isSovereign ? (
                <ShieldCheck className="h-3.5 w-3.5 shrink-0" />
              ) : (
                <ShieldAlert className="h-3.5 w-3.5 shrink-0" />
              )}
              <span className="tabular-nums">{externalCalls} External Calls</span>
            </span>
            <span className="font-mono text-[10px] uppercase tracking-wider text-slate-400">
              {airGapped ? "Air-Gapped" : "Audit"}
            </span>
          </Link>
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-14 shrink-0 items-center justify-between gap-3 border-b border-slate-800/90 bg-[var(--bg-canvas)]/90 px-4 backdrop-blur lg:px-6">
          <div className="flex items-center gap-3 overflow-x-auto">
            <button
              type="button"
              aria-label="Open sidebar"
              onClick={() => setSidebarOpen(true)}
              className="rounded-lg border border-slate-800 p-1.5 text-slate-400 hover:bg-slate-900 hover:text-slate-200 lg:hidden"
            >
              <Menu className="h-4 w-4" />
            </button>

            <nav aria-label="Workspace" className="flex items-center gap-1">
              {TOP_NAV_ITEMS.map(({ to, label, end, icon: Icon }) => (
                <NavLink
                  key={to}
                  to={to}
                  end={end}
                  className={({ isActive }) =>
                    `inline-flex shrink-0 items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium transition ${
                      isActive
                        ? "border border-slate-700/80 bg-slate-800/90 text-slate-100"
                        : "border border-transparent text-slate-400 hover:bg-slate-900/80 hover:text-slate-200"
                    }`
                  }
                >
                  <Icon className="h-3.5 w-3.5 shrink-0" />
                  <span>{label}</span>
                </NavLink>
              ))}
            </nav>
          </div>

          <div className="hidden shrink-0 items-center gap-2 sm:flex">
            <Link to="/sovereignty" className="rounded-full">
              <SovereigntyBadge
                airGapped={airGapped}
                externalCalls={externalCalls}
              />
            </Link>
          </div>
        </header>

        <main
          id="main-content"
          tabIndex={-1}
          className="min-h-0 flex-1 overflow-y-auto p-4 focus:outline-none lg:p-6"
        >
          <Outlet />
        </main>
      </div>
    </div>
  );
}
