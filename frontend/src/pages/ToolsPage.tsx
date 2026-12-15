import { useState, type FormEvent } from "react";
import { FilePlus2, Lock, Play, Terminal } from "lucide-react";
import { DeliverableCard } from "../components/DeliverableCard";
import { executeSandbox, generateDocument } from "../services/toolsService";
import type {
  DocumentFormat,
  GenerateDocumentResponse,
  SandboxExecResult,
  SandboxLanguage,
} from "../types/api";
import { formatDurationMs } from "../utils/formatters";

const FORMATS: DocumentFormat[] = ["docx", "pptx", "xlsx", "md", "json"];

/** Isolated Docker sandbox runner and enterprise deliverable generator page. */
export function ToolsPage() {
  const [language, setLanguage] = useState<SandboxLanguage>("python");
  const [code, setCode] = useState('print("Hello from SovereignAI air-gapped sandbox")');
  const [runningSandbox, setRunningSandbox] = useState(false);
  const [sandboxResult, setSandboxResult] = useState<SandboxExecResult | null>(null);
  const [sandboxError, setSandboxError] = useState<string | null>(null);

  const [docTitle, setDocTitle] = useState("Executive Sovereignty Brief");
  const [docFormat, setDocFormat] = useState<DocumentFormat>("docx");
  const [heading, setHeading] = useState("Key Findings");
  const [body, setBody] = useState("All inference and document synthesis ran 100% locally.");
  const [bulletsText, setBulletsText] = useState("Zero external API calls\nAir-gapped sandbox verified");
  const [generatingDoc, setGeneratingDoc] = useState(false);
  const [generatedDocs, setGeneratedDocs] = useState<GenerateDocumentResponse[]>([]);
  const [docError, setDocError] = useState<string | null>(null);

  const handleRunSandbox = async (e: FormEvent) => {
    e.preventDefault();
    if (!code.trim()) return;
    setRunningSandbox(true);
    setSandboxError(null);
    try {
      const res = await executeSandbox({ code, language, timeout_seconds: 15 });
      setSandboxResult(res);
    } catch (err) {
      setSandboxError(err instanceof Error ? err.message : "Sandbox execution failed.");
    } finally {
      setRunningSandbox(false);
    }
  };

  const handleGenerateDoc = async (e: FormEvent) => {
    e.preventDefault();
    if (!docTitle.trim()) return;
    setGeneratingDoc(true);
    setDocError(null);
    try {
      const bullets = bulletsText
        .split("\n")
        .map((line) => line.trim())
        .filter(Boolean);
      const res = await generateDocument({
        title: docTitle.trim(),
        format: docFormat,
        sections: [{ heading: heading.trim() || "Summary", body: body.trim(), bullets }],
      });
      setGeneratedDocs((prev) => [res, ...prev]);
    } catch (err) {
      setDocError(err instanceof Error ? err.message : "Document generation failed.");
    } finally {
      setGeneratingDoc(false);
    }
  };

  return (
    <div className="grid gap-6 lg:grid-cols-2">
      <section className="space-y-4 rounded-xl border border-slate-800 bg-[#0b1120] p-4">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-2">
          <div className="flex items-center gap-2">
            <Terminal className="h-4 w-4 text-cyan-400" />
            <h2 className="text-sm font-semibold text-slate-100">Isolated Sandbox Runner</h2>
          </div>
          <span className="inline-flex items-center gap-1 rounded border border-emerald-500/30 bg-emerald-500/10 px-2 py-0.5 font-mono text-[11px] text-emerald-400">
            <Lock className="h-3 w-3" /> network_mode: none
          </span>
        </div>

        <form onSubmit={handleRunSandbox} className="space-y-3">
          <div className="flex items-center gap-2">
            {(["python", "bash"] as const).map((lang) => (
              <button
                key={lang}
                type="button"
                onClick={() => setLanguage(lang)}
                className={`rounded-md border px-3 py-1 font-mono text-xs ${
                  language === lang
                    ? "border-cyan-500/40 bg-cyan-500/15 text-cyan-300"
                    : "border-slate-800 bg-slate-950 text-slate-400"
                }`}
              >
                {lang}
              </button>
            ))}
          </div>

          <textarea
            rows={7}
            value={code}
            onChange={(e) => setCode(e.target.value)}
            className="w-full rounded-lg border border-slate-800 bg-slate-950 p-3 font-mono text-xs text-slate-100 focus:border-cyan-500 focus:outline-none"
          />

          <button
            type="submit"
            disabled={runningSandbox}
            className="inline-flex items-center gap-1.5 rounded-lg bg-cyan-500 px-4 py-2 text-xs font-semibold text-slate-950 hover:bg-cyan-400 disabled:opacity-50"
          >
            <Play className="h-3.5 w-3.5" />
            {runningSandbox ? "Executing..." : "Run in Isolated Container"}
          </button>
        </form>

        {sandboxError && (
          <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 p-3 text-xs text-rose-300">
            {sandboxError}
          </div>
        )}

        {sandboxResult && (
          <div className="space-y-2 rounded-lg border border-slate-800 bg-slate-950 p-3 font-mono text-xs">
            <div className="flex flex-wrap gap-3 text-[11px] text-slate-400">
              <span>status: <strong className="text-emerald-400">{sandboxResult.status}</strong></span>
              <span>exit_code: <strong className="text-slate-200">{sandboxResult.exit_code}</strong></span>
              <span>network_mode: <strong className="text-emerald-400">{sandboxResult.network_mode}</strong></span>
              <span>duration: {formatDurationMs(sandboxResult.duration_ms)}</span>
            </div>
            {sandboxResult.stdout && (
              <pre className="overflow-x-auto whitespace-pre-wrap text-emerald-300">
                {sandboxResult.stdout}
              </pre>
            )}
            {sandboxResult.stderr && (
              <pre className="overflow-x-auto whitespace-pre-wrap text-rose-400">
                {sandboxResult.stderr}
              </pre>
            )}
          </div>
        )}
      </section>

      <section className="space-y-4 rounded-xl border border-slate-800 bg-[#0b1120] p-4">
        <div className="flex items-center gap-2 border-b border-slate-800 pb-2">
          <FilePlus2 className="h-4 w-4 text-amber-400" />
          <h2 className="text-sm font-semibold text-slate-100">Deliverable Generator</h2>
        </div>

        <form onSubmit={handleGenerateDoc} className="space-y-3">
          <div className="grid gap-3 sm:grid-cols-3">
            <input
              type="text"
              value={docTitle}
              onChange={(e) => setDocTitle(e.target.value)}
              placeholder="Document title"
              required
              className="sm:col-span-2 rounded-lg border border-slate-800 bg-slate-950 px-3 py-2 text-sm text-slate-100 focus:border-cyan-500 focus:outline-none"
            />
            <select
              value={docFormat}
              onChange={(e) => setDocFormat(e.target.value as DocumentFormat)}
              className="rounded-lg border border-slate-800 bg-slate-950 px-3 py-2 font-mono text-xs uppercase text-amber-300"
            >
              {FORMATS.map((fmt) => (
                <option key={fmt} value={fmt}>{fmt.toUpperCase()}</option>
              ))}
            </select>
          </div>

          <input
            type="text"
            value={heading}
            onChange={(e) => setHeading(e.target.value)}
            placeholder="Section heading"
            className="w-full rounded-lg border border-slate-800 bg-slate-950 px-3 py-2 text-sm text-slate-100 focus:border-cyan-500 focus:outline-none"
          />
          <textarea
            rows={3}
            value={body}
            onChange={(e) => setBody(e.target.value)}
            placeholder="Section body..."
            className="w-full rounded-lg border border-slate-800 bg-slate-950 p-3 text-sm text-slate-100 focus:border-cyan-500 focus:outline-none"
          />
          <textarea
            rows={2}
            value={bulletsText}
            onChange={(e) => setBulletsText(e.target.value)}
            placeholder="Bullet points (one per line)..."
            className="w-full rounded-lg border border-slate-800 bg-slate-950 p-3 text-xs text-slate-100 focus:border-cyan-500 focus:outline-none"
          />

          <button
            type="submit"
            disabled={generatingDoc}
            className="rounded-lg bg-amber-400 px-4 py-2 text-xs font-semibold text-slate-950 hover:bg-amber-300 disabled:opacity-50"
          >
            {generatingDoc ? "Generating..." : `Generate ${docFormat.toUpperCase()}`}
          </button>
        </form>

        {docError && (
          <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 p-3 text-xs text-rose-300">
            {docError}
          </div>
        )}

        <div className="space-y-2.5">
          {generatedDocs.map((doc) => (
            <DeliverableCard key={`${doc.filename}-${doc.size_bytes}`} document={doc} />
          ))}
        </div>
      </section>
    </div>
  );
}
