import { useEffect, useState, type ChangeEvent } from "react";
import { Compass, Eye, Play, RotateCcw, ScanText, Square, Upload } from "lucide-react";
import { ModelBadge } from "../components/ModelBadge";
import { StepTimeline } from "../components/StepTimeline";
import { useWorkbenchStream } from "../hooks/useWorkbenchStream";
import { analyzeVision, extractOcr } from "../services/toolsService";
import { listModels, selectModel } from "../services/workbenchService";
import type { ModelInfo, RouteDecision } from "../types/api";

/** Primary multi-agent prompt, route preview, OCR/Vision, and StateLoop stream page. */
export function WorkbenchPage() {
  const [prompt, setPrompt] = useState("");
  const [maxSteps, setMaxSteps] = useState(4);
  const [models, setModels] = useState<ModelInfo[]>([]);
  const [routePreview, setRoutePreview] = useState<RouteDecision | null>(null);
  const [routeError, setRouteError] = useState<string | null>(null);
  const [isRouting, setIsRouting] = useState(false);

  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [visionMode, setVisionMode] = useState<"ocr" | "vision">("ocr");
  const [mediaOutput, setMediaOutput] = useState<string | null>(null);
  const [isAnalyzingMedia, setIsAnalyzingMedia] = useState(false);

  const { isStreaming, events, steps, result, error, progress, startStream, cancelStream, reset } =
    useWorkbenchStream();

  useEffect(() => {
    void listModels()
      .then(setModels)
      .catch(() => setModels([]));
  }, []);

  const handlePreviewRoute = async () => {
    if (!prompt.trim()) return;
    setIsRouting(true);
    setRouteError(null);
    try {
      const decision = await selectModel({
        prompt: prompt.trim(),
        has_image: Boolean(selectedFile),
      });
      setRoutePreview(decision);
    } catch (err) {
      setRouteError(err instanceof Error ? err.message : "Failed to preview route.");
    } finally {
      setIsRouting(false);
    }
  };

  const handleRunHarness = async () => {
    if (!prompt.trim()) return;
    const enrichedPrompt = mediaOutput
      ? `${prompt.trim()}\n\n[Attached ${visionMode.toUpperCase()} Context]\n${mediaOutput}`
      : prompt.trim();
    await startStream({ prompt: enrichedPrompt, max_steps: maxSteps });
  };

  const handleFileChange = (e: ChangeEvent<HTMLInputElement>) => {
    setSelectedFile(e.target.files?.[0] ?? null);
    setMediaOutput(null);
  };

  const handleAnalyzeFile = async () => {
    if (!selectedFile) return;
    setIsAnalyzingMedia(true);
    setRouteError(null);
    try {
      if (visionMode === "ocr") {
        const res = await extractOcr(selectedFile);
        setMediaOutput(res.text || "(No text detected)");
      } else {
        const res = await analyzeVision(
          selectedFile,
          prompt.trim() || "Analyze this image and extract key information.",
        );
        setMediaOutput(res.analysis);
      }
    } catch (err) {
      setRouteError(err instanceof Error ? err.message : "Failed to process file.");
    } finally {
      setIsAnalyzingMedia(false);
    }
  };

  return (
    <div className="grid gap-6 lg:grid-cols-3">
      <div className="space-y-6 lg:col-span-2">
        <section className="rounded-xl border border-slate-800 bg-[#0b1120] p-4 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-semibold text-slate-100">Prompt Composer</h2>
            <label className="flex items-center gap-2 text-xs text-slate-400">
              Max Steps
              <select
                value={maxSteps}
                onChange={(e) => setMaxSteps(Number(e.target.value))}
                className="rounded border border-slate-700 bg-slate-950 px-2 py-1 text-xs text-slate-200"
              >
                {[1, 2, 3, 4, 5, 6].map((n) => (
                  <option key={n} value={n}>{n}</option>
                ))}
              </select>
            </label>
          </div>

          <textarea
            rows={4}
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
            placeholder="Describe a multi-step enterprise task (analysis, coding, document synthesis)..."
            className="w-full rounded-lg border border-slate-800 bg-slate-950 p-3 text-sm text-slate-100 placeholder-slate-500 focus:border-cyan-500 focus:outline-none"
          />

          <div className="flex flex-wrap items-center gap-3 rounded-lg border border-slate-800 bg-slate-950/70 p-3">
            <label className="inline-flex cursor-pointer items-center gap-2 rounded-md border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs text-slate-200 hover:border-slate-600">
              <Upload className="h-3.5 w-3.5 text-cyan-400" />
              <span>{selectedFile ? selectedFile.name : "Attach Image (OCR / Vision)"}</span>
              <input type="file" accept="image/*" onChange={handleFileChange} className="hidden" />
            </label>

            <div className="flex rounded-md border border-slate-800 bg-slate-900 p-0.5 text-xs">
              <button
                type="button"
                onClick={() => setVisionMode("ocr")}
                className={`inline-flex items-center gap-1 rounded px-2.5 py-1 ${
                  visionMode === "ocr" ? "bg-cyan-500/20 text-cyan-300" : "text-slate-400"
                }`}
              >
                <ScanText className="h-3 w-3" /> OCR
              </button>
              <button
                type="button"
                onClick={() => setVisionMode("vision")}
                className={`inline-flex items-center gap-1 rounded px-2.5 py-1 ${
                  visionMode === "vision" ? "bg-cyan-500/20 text-cyan-300" : "text-slate-400"
                }`}
              >
                <Eye className="h-3 w-3" /> Vision
              </button>
            </div>

            {selectedFile && (
              <button
                type="button"
                onClick={handleAnalyzeFile}
                disabled={isAnalyzingMedia}
                className="rounded-md border border-amber-500/40 bg-amber-500/15 px-3 py-1.5 text-xs font-medium text-amber-300 hover:bg-amber-500/25 disabled:opacity-50"
              >
                {isAnalyzingMedia ? "Processing..." : `Run ${visionMode.toUpperCase()}`}
              </button>
            )}
          </div>

          {mediaOutput && (
            <div className="rounded-lg border border-amber-500/30 bg-amber-500/5 p-3 text-xs text-slate-200">
              <div className="mb-1 font-semibold uppercase tracking-wider text-amber-400">
                {visionMode} Output (attached to next run)
              </div>
              <p className="whitespace-pre-wrap font-mono text-[11px]">{mediaOutput}</p>
            </div>
          )}

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={handlePreviewRoute}
              disabled={isRouting || !prompt.trim()}
              className="inline-flex items-center gap-1.5 rounded-lg border border-cyan-500/40 bg-cyan-500/10 px-3.5 py-2 text-xs font-medium text-cyan-300 hover:bg-cyan-500/20 disabled:opacity-50"
            >
              <Compass className="h-3.5 w-3.5" />
              {isRouting ? "Routing..." : "Preview Route"}
            </button>

            <button
              type="button"
              onClick={handleRunHarness}
              disabled={isStreaming || !prompt.trim()}
              className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-500 px-4 py-2 text-xs font-semibold text-slate-950 hover:bg-emerald-400 disabled:opacity-50"
            >
              <Play className="h-3.5 w-3.5" />
              Run Agent Harness
            </button>

            {isStreaming && (
              <button
                type="button"
                onClick={cancelStream}
                className="inline-flex items-center gap-1.5 rounded-lg border border-rose-500/40 bg-rose-500/15 px-3 py-2 text-xs font-medium text-rose-300"
              >
                <Square className="h-3.5 w-3.5" /> Stop
              </button>
            )}

            {(events.length > 0 || result) && !isStreaming && (
              <button
                type="button"
                onClick={reset}
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 px-3 py-2 text-xs text-slate-300 hover:bg-slate-900"
              >
                <RotateCcw className="h-3.5 w-3.5" /> Reset
              </button>
            )}
          </div>

          {(routeError || error) && (
            <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 p-3 text-xs text-rose-300">
              {routeError ?? error}
            </div>
          )}
        </section>

        {routePreview && (
          <section className="rounded-xl border border-cyan-500/30 bg-[#0b1120] p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-cyan-400">
                Router Decision Preview
              </h3>
              <ModelBadge
                modelId={routePreview.model_id}
                role={routePreview.role}
                ramGb={routePreview.estimated_ram_gb}
              />
            </div>
            <p className="mt-2 text-xs text-slate-300">{routePreview.rationale}</p>
            <div className="mt-2 flex gap-4 font-mono text-[11px] text-slate-400">
              <span>Task: {routePreview.task_type}</span>
              <span>Context: {routePreview.num_ctx} tokens</span>
            </div>
          </section>
        )}

        <StepTimeline events={events} steps={steps} progress={progress} isStreaming={isStreaming} />

        {result && (
          <section className="rounded-xl border border-emerald-500/30 bg-[#0b1120] p-4 space-y-2">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-2">
              <h3 className="text-sm font-semibold text-emerald-400">Final Output</h3>
              <span className="font-mono text-xs text-slate-400">
                External Calls: {result.external_calls} · Models: {result.models_used.join(", ")}
              </span>
            </div>
            <p className="whitespace-pre-wrap text-sm leading-relaxed text-slate-200">
              {result.final_output}
            </p>
          </section>
        )}
      </div>

      <aside className="rounded-xl border border-slate-800 bg-[#0b1120] p-4 h-fit space-y-3">
        <div className="flex items-center justify-between border-b border-slate-800 pb-2">
          <h2 className="text-sm font-semibold text-slate-100">Registered Models</h2>
          <span className="font-mono text-xs text-slate-400">{models.length} local</span>
        </div>
        <div className="space-y-2.5">
          {models.length === 0 ? (
            <p className="text-xs text-slate-500">No models loaded from registry.</p>
          ) : (
            models.map((m) => (
              <div key={m.id} className="rounded-lg border border-slate-800 bg-slate-950/80 p-3 space-y-1.5">
                <ModelBadge modelId={m.id} ramGb={m.ram_gb} resident={m.resident} />
                <div className="text-xs text-slate-400">Role: {m.role} · ctx {m.num_ctx}</div>
                <div className="flex flex-wrap gap-1">
                  {m.capabilities.map((cap) => (
                    <span
                      key={cap}
                      className="rounded bg-slate-900 px-1.5 py-0.5 font-mono text-[10px] text-slate-300"
                    >
                      {cap}
                    </span>
                  ))}
                </div>
              </div>
            ))
          )}
        </div>
      </aside>
    </div>
  );
}
