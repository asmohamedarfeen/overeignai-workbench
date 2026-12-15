import { useEffect, useState } from "react";
import {
  Cpu,
  Menu,
  MessageSquare,
  Plus,
  ShieldAlert,
  ShieldCheck,
  X,
} from "lucide-react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { useWorkbenchStore } from "../store/workbenchStore";
import { formatRamGb } from "../utils/formatters";

const TOP_NAV_ITEMS = [
  { to: "/", label: "Workbench", end: true },
  { to: "/rag", label: "Knowledge Base", end: false },
  { to: "/sandbox", label: "Sandbox", end: false },
] as const;

/** Claude / Codex-inspired sidebar + minimal top navbar shell. */
export function AppLayout() {
  const location = useLocation();
  const navigate = useNavigate();
  const { state, refreshTelemetry, createThread, selectThread } = useWorkbenchStore();
  const [sidebarOpen, setSidebarOpen] = useState(false);

  useEffect(() => {
    void refreshTelemetry();
    const timer = window.setInterval(() => {
      void refreshTelemetry();
    }, 30000);
    return () => {
      window.clearInterval(timer);
    };
  }, [refreshTelemetry]);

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

  return (
    <div className="flex h-screen overflow-hidden bg-slate-950 text-slate-100">
      {sidebarOpen && (
        <button
          type="button"
          aria-label="Close sidebar"
          onClick={() => setSidebarOpen(false)}
          className="fixed inset-0 z-30 bg-black/60 lg:hidden"
        />
      )}

      <aside
        className={`fixed inset-y-0 left-0 z-40 flex w-68 shrink-0 flex-col border-r border-slate-800/90 bg-[#0b1120] transition-transform duration-200 lg:static lg:translate-x-0 ${
          sidebarOpen ? "translate-x-0" : "-translate-x-full"
        }`}
      >
        <div className="flex h-14 items-center justify-between border-b border-slate-800/90 px-4">
          <Link to="/" className="flex items-center gap-2.5">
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
            onClick={() => setSidebarOpen(false)}
            className="rounded-md p-1 text-slate-400 hover:bg-slate-800 hover:text-slate-200 lg:hidden"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="p-3">
          <button
            type="button"
            onClick={handleNewThread}
            className="flex w-full items-center justify-center gap-2 rounded-lg border border-slate-700 bg-slate-900/90 px-3 py-2 text-xs font-semibold text-slate-100 transition hover:border-cyan-500/50 hover:bg-slate-800"
          >
            <Plus className="h-3.5 w-3.5 text-cyan-400" />
            New Thread
          </button>
        </div>

        <div className="flex-1 overflow-y-auto px-3 pb-3">
          <div className="mb-2 px-2 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
            Conversations
          </div>
          <div className="space-y-1">
            {state.threads.map((thread) => {
              const isActive =
                thread.id === state.activeThreadId && location.pathname === "/";
              return (
                <button
                  key={thread.id}
                  type="button"
                  onClick={() => handleSelectThread(thread.id)}
                  className={`flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-left text-xs transition ${
                    isActive
                      ? "border border-cyan-500/30 bg-cyan-500/10 text-slate-100"
                      : "border border-transparent text-slate-400 hover:bg-slate-900/80 hover:text-slate-200"
                  }`}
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
                    <span className="shrink-0 font-mono text-[10px] text-slate-500">
                      {thread.messages.length}
                    </span>
                  )}
                </button>
              );
            })}
          </div>
        </div>

        <div className="border-t border-slate-800/90 p-3 space-y-3">
          <div>
            <div className="mb-1.5 flex items-center justify-between px-1 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
              <span>Active Local Models</span>
              <span className="font-mono text-slate-400">{state.models.length}</span>
            </div>
            {state.models.length === 0 ? (
              <div className="rounded-lg border border-slate-800/80 bg-slate-950/60 px-2.5 py-2 text-[11px] text-slate-500">
                Connecting to Ollama...
              </div>
            ) : (
              <div className="max-h-32 space-y-1 overflow-y-auto pr-0.5">
                {state.models.map((model) => (
                  <div
                    key={model.id}
                    className="flex items-center justify-between gap-2 rounded-md border border-slate-800/70 bg-slate-950/70 px-2 py-1.5 text-[11px]"
                  >
                    <div className="flex min-w-0 items-center gap-1.5">
                      <span
                        className={`h-1.5 w-1.5 shrink-0 rounded-full ${
                          model.resident ? "bg-emerald-400" : "bg-cyan-400/70"
                        }`}
                      />
                      <span className="truncate font-mono text-slate-200">
                        {model.id}
                      </span>
                    </div>
                    <span className="shrink-0 font-mono text-[10px] text-slate-500">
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
              <span>{externalCalls} External Calls</span>
            </span>
            <span className="font-mono text-[10px] uppercase tracking-wider text-slate-400">
              {airGapped ? "Air-Gapped" : "Audit"}
            </span>
          </Link>
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-14 shrink-0 items-center justify-between border-b border-slate-800/90 bg-slate-950/90 px-4 backdrop-blur lg:px-6">
          <div className="flex items-center gap-3">
            <button
              type="button"
              aria-label="Open sidebar"
              onClick={() => setSidebarOpen(true)}
              className="rounded-lg border border-slate-800 p-1.5 text-slate-400 hover:bg-slate-900 hover:text-slate-200 lg:hidden"
            >
              <Menu className="h-4 w-4" />
            </button>

            <nav aria-label="Workspace navigation" className="flex items-center gap-1">
              {TOP_NAV_ITEMS.map(({ to, label, end }) => (
                <NavLink
                  key={to}
                  to={to}
                  end={end}
                  className={({ isActive }) =>
                    `rounded-lg px-3 py-1.5 text-xs font-medium transition ${
                      isActive
                        ? "bg-slate-800 text-slate-100"
                        : "text-slate-400 hover:bg-slate-900 hover:text-slate-200"
                    }`
                  }
                >
                  {label}
                </NavLink>
              ))}
            </nav>
          </div>
        </header>

        <main className="min-h-0 flex-1 overflow-y-auto p-4 lg:p-6">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
