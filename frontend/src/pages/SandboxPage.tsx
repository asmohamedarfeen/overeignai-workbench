import { useState, type FormEvent } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Lock,
  Play,
  Terminal,
  XCircle,
} from "lucide-react";
import { executeSandbox } from "../services/toolsService";
import type { SandboxExecResult, SandboxLanguage } from "../types/api";
import { formatDurationMs } from "../utils/formatters";

interface SandboxPreset {
  id: string;
  label: string;
  description: string;
  language: SandboxLanguage;
  code: string;
}

const PRESET_TESTS: SandboxPreset[] = [
  {
    id: "python-health",
    label: "1. Python Sandbox Health Check",
    description: "Verify Python runtime and container isolation.",
    language: "python",
    code: [
      "import platform, sys",
      'print("Sandbox OK")',
      'print("Python:", sys.version.split()[0])',
      'print("Platform:", platform.platform())',
    ].join("\n"),
  },
  {
    id: "zero-network",
    label: "2. Verify Zero Network (--network=none)",
    description: "Confirm outbound TCP connections are blocked.",
    language: "python",
    code: [
      "import socket",
      "try:",
      '    socket.create_connection(("1.1.1.1", 80), timeout=2)',
      '    print("FAIL: Network is reachable!")',
      "except OSError as exc:",
      '    print("PASS: Network blocked as expected ->", exc)',
    ].join("\n"),
  },
  {
    id: "bash-system",
    label: "3. Bash System Check",
    description: "Inspect sandbox user, working directory, and kernel.",
    language: "bash",
    code: ['echo "User: $(whoami)"', 'echo "PWD: $(pwd)"', "uname -a"].join("\n"),
  },
];

function getStatusBadge(status: SandboxExecResult["status"]) {
  if (status === "completed") {
    return {
      label: "Working (completed)",
      classes: "border-emerald-500/40 bg-emerald-500/10 text-emerald-300",
      Icon: CheckCircle2,
    };
  }
  if (status === "unavailable") {
    return {
      label: "Docker Stopped (unavailable)",
      classes: "border-amber-500/40 bg-amber-500/10 text-amber-300",
      Icon: AlertTriangle,
    };
  }
  return {
    label: "Failed",
    classes: "border-rose-500/40 bg-rose-500/10 text-rose-300",
    Icon: XCircle,
  };
}

/** Dedicated Sandbox Tester for verifying Docker --network=none execution. */
export function SandboxPage() {
  const [language, setLanguage] = useState<SandboxLanguage>(PRESET_TESTS[0].language);
  const [code, setCode] = useState<string>(PRESET_TESTS[0].code);
  const [cleanupImage, setCleanupImage] = useState(false);
  const [running, setRunning] = useState(false);
  const [result, setResult] = useState<SandboxExecResult | null>(null);
  const [error, setError] = useState<string | null>(null);

  const runCode = async (targetCode: string, targetLanguage: SandboxLanguage) => {
    if (!targetCode.trim()) return;
    setRunning(true);
    setError(null);
    try {
      const res = await executeSandbox({
        code: targetCode,
        language: targetLanguage,
        timeout_seconds: 15,
        cleanup_image: cleanupImage,
      });
      setResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Sandbox execution request failed.");
    } finally {
      setRunning(false);
    }
  };

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    await runCode(code, language);
  };

  const handlePresetClick = async (preset: SandboxPreset) => {
    setLanguage(preset.language);
    setCode(preset.code);
    await runCode(preset.code, preset.language);
  };

  const statusBadge = result ? getStatusBadge(result.status) : null;

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-lg font-semibold text-slate-100">
            Isolated Sandbox Tester
          </h1>
          <p className="text-xs text-slate-400">
            Verify that the air-gapped Docker{" "}
            <code className="font-mono text-cyan-300">--network=none</code>{" "}
            execution container is healthy and network-isolated.
          </p>
        </div>
        <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-500/30 bg-emerald-500/10 px-3 py-1 font-mono text-xs text-emerald-300">
          <Lock className="h-3.5 w-3.5" />
          network_mode: none
        </span>
      </div>

      <section className="space-y-3 rounded-xl border border-slate-800/90 bg-[var(--bg-surface)] p-4">
        <div className="text-xs font-semibold uppercase tracking-wider text-slate-400">
          Quick Preset Tests
        </div>
        <div className="grid gap-3 sm:grid-cols-3">
          {PRESET_TESTS.map((preset) => (
            <button
              key={preset.id}
              type="button"
              disabled={running}
              onClick={() => void handlePresetClick(preset)}
              className="flex flex-col items-start gap-1 rounded-lg border border-slate-800 bg-slate-950/80 p-3 text-left transition hover:border-cyan-500/40 hover:bg-slate-900 disabled:opacity-50"
            >
              <span className="text-xs font-semibold text-slate-100">
                {preset.label}
              </span>
              <span className="text-[11px] text-slate-400">
                {preset.description}
              </span>
            </button>
          ))}
        </div>
      </section>

      <section className="space-y-4 rounded-xl border border-slate-800/90 bg-[var(--bg-surface)] p-4">
        <form onSubmit={handleSubmit} className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Terminal className="h-4 w-4 text-cyan-400" />
              <span className="text-sm font-semibold text-slate-100">
                Command &amp; Code Editor
              </span>
            </div>
            <div className="flex items-center gap-1.5 rounded-lg border border-slate-800 bg-slate-950 p-1">
              {(["python", "bash"] as const).map((lang) => (
                <button
                  key={lang}
                  type="button"
                  aria-pressed={language === lang}
                  onClick={() => setLanguage(lang)}
                  className={`rounded-md px-3 py-1 font-mono text-xs transition ${
                    language === lang
                      ? "bg-cyan-500/20 text-cyan-300"
                      : "text-slate-400 hover:text-slate-200"
                  }`}
                >
                  {lang}
                </button>
              ))}
            </div>
          </div>

          <textarea
            rows={8}
            aria-label="Sandbox code editor"
            value={code}
            onChange={(e) => setCode(e.target.value)}
            spellCheck={false}
            placeholder="Enter Python or Bash code to execute in the isolated container..."
            className="w-full rounded-lg border border-slate-800 bg-slate-950 p-3 font-mono text-xs leading-relaxed text-slate-100 placeholder-slate-500 focus:border-cyan-500 focus:outline-none"
          />

          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-4">
              <span className="text-[11px] text-slate-500">
                Timeout: 15s · Ephemeral container (auto-deleted) · Zero external network
              </span>
              <label className="inline-flex cursor-pointer items-center gap-2 text-xs text-slate-300">
                <input
                  type="checkbox"
                  checked={cleanupImage}
                  onChange={(e) => setCleanupImage(e.target.checked)}
                  className="h-3.5 w-3.5 rounded border-slate-700 bg-slate-950 text-cyan-500 focus:ring-cyan-500"
                />
                Auto-delete image after run
              </label>
            </div>
            <button
              type="submit"
              disabled={running || !code.trim()}
              className="inline-flex items-center gap-2 rounded-lg bg-cyan-500 px-4 py-2 text-xs font-semibold text-slate-950 transition hover:bg-cyan-400 disabled:opacity-50"
            >
              <Play className="h-3.5 w-3.5" />
              {running ? "Running..." : "Run in Sandbox"}
            </button>
          </div>
        </form>

        {error && (
          <div
            role="alert"
            className="rounded-lg border border-rose-500/40 bg-rose-500/10 p-3 text-xs text-rose-300"
          >
            {error}
          </div>
        )}

        {result && statusBadge && (
          <div className="space-y-3 rounded-xl border border-slate-800 bg-slate-950 p-4">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 pb-3">
              <span
                className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-semibold ${statusBadge.classes}`}
              >
                <statusBadge.Icon className="h-3.5 w-3.5" />
                {statusBadge.label}
              </span>

              <div className="flex flex-wrap items-center gap-4 font-mono text-xs text-slate-400">
                <span>
                  network_mode:{" "}
                  <strong className="text-emerald-400">{result.network_mode}</strong>
                </span>
                <span>
                  exit_code:{" "}
                  <strong
                    className={
                      result.exit_code === 0 ? "text-emerald-400" : "text-rose-400"
                    }
                  >
                    {result.exit_code}
                  </strong>
                </span>
                <span>
                  duration_ms:{" "}
                  <strong className="text-slate-200">
                    {formatDurationMs(result.duration_ms)}
                  </strong>
                </span>
                {result.image_cleaned && (
                  <span className="text-amber-300">image_cleaned: true</span>
                )}
              </div>
            </div>

            <div className="space-y-2 font-mono text-xs">
              <div>
                <div className="mb-1 text-[11px] uppercase tracking-wider text-slate-500">
                  stdout
                </div>
                <pre className="max-h-64 overflow-auto whitespace-pre-wrap rounded-lg border border-slate-800/80 bg-[#0b1120] p-3 text-emerald-300">
                  {result.stdout || "(empty)"}
                </pre>
              </div>

              {result.stderr && (
                <div>
                  <div className="mb-1 text-[11px] uppercase tracking-wider text-rose-400">
                    stderr
                  </div>
                  <pre className="max-h-48 overflow-auto whitespace-pre-wrap rounded-lg border border-rose-500/30 bg-rose-950/20 p-3 text-rose-300">
                    {result.stderr}
                  </pre>
                </div>
              )}
            </div>
          </div>
        )}
      </section>
    </div>
  );
}
