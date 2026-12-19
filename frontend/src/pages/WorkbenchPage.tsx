import {
  useEffect,
  useMemo,
  useRef,
  useState,
  type ChangeEvent,
  type DragEvent,
  type KeyboardEvent,
} from "react";
import {
  AlertCircle,
  ArrowRight,
  ArrowUp,
  ArrowUpRight,
  Bot,
  Brain,
  Check,
  ChevronDown,
  ChevronRight,
  Copy,
  FolderOpen,
  Paperclip,
  Sparkles,
  Square,
  User,
  Wrench,
  X,
} from "lucide-react";
import { MarkdownContent } from "../components/MarkdownContent";
import { ModelBadge } from "../components/ModelBadge";
import { StepTimeline } from "../components/StepTimeline";
import { useWorkbenchStream } from "../hooks/useWorkbenchStream";
import { analyzeVision, extractOcr } from "../services/toolsService";
import { useWorkbenchStore } from "../store/workbenchStore";
import type {
  AgentMode,
  ChatMessage,
  ThreadMessage,
  ToolCallRecord,
} from "../types/api";

const AGENT_MODES: Array<{ value: AgentMode; label: string }> = [
  { value: "auto", label: "Auto" },
  { value: "chat", label: "Chat" },
  { value: "build", label: "Build" },
  { value: "plan", label: "Plan" },
];

const STARTER_PROMPTS = [
  "Search the Knowledge Base for SOP procedures",
  "Run a Python calculation in the Sandbox to compute pipe flow velocity",
  "Write a FastAPI health check endpoint",
  "Summarize our air-gapped architecture and local model routing",
] as const;

const IMAGE_EXT_RE = /\.(png|jpe?g|webp|bmp|gif|tiff?)$/i;
const PDF_EXT_RE = /\.pdf$/i;
const TEXT_EXT_RE =
  /\.(txt|md|markdown|csv|tsv|json|ya?ml|xml|html?|css|scss|less|js|jsx|mjs|cjs|ts|tsx|py|java|c|cpp|h|hpp|cs|go|rs|rb|php|sql|log|ini|cfg|conf|toml|env|sh|bash|zsh|ps1|bat|cmd|svg)$/i;
const MAX_TEXT_FILE_BYTES = 100_000;

function isImageFile(file: File): boolean {
  return file.type.startsWith("image/") || IMAGE_EXT_RE.test(file.name);
}

function isPdfFile(file: File): boolean {
  return file.type === "application/pdf" || PDF_EXT_RE.test(file.name);
}

function isTextFile(file: File): boolean {
  return (
    file.type.startsWith("text/") ||
    file.type === "application/json" ||
    file.type === "application/xml" ||
    file.type === "application/javascript" ||
    TEXT_EXT_RE.test(file.name)
  );
}

function getAttachmentBadge(file: File): string {
  if (isImageFile(file)) {
    return "Auto (OCR / Vision)";
  }
  if (isPdfFile(file)) {
    return "PDF OCR";
  }
  if (isTextFile(file)) {
    return "Text Context";
  }
  return "Unsupported File";
}

function isLowSignalOcrText(text: string): boolean {
  const trimmed = text.trim();
  if (!trimmed) {
    return true;
  }
  const alnumCount = (trimmed.match(/[\p{L}\p{N}]/gu) ?? []).length;
  return alnumCount < 3;
}

function shouldPreferVision(prompt: string): boolean {
  const trimmed = prompt.trim();
  if (!trimmed) {
    return true;
  }
  const explicitOcr =
    /\b(ocr|extract\s+text|read\s+(the\s+)?text|transcribe|copy\s+(the\s+)?text|get\s+(the\s+)?text)\b/i;
  if (explicitOcr.test(trimmed)) {
    return false;
  }
  const visualQuery =
    /\b(what\s+(is|are|does)|describe|explain|identify|look\s+at|show(s|ing)?|tell\s+me\s+about|photo|picture|image|diagram|chart|p&id|schematic|colou?r|object|person|scene|visual)\b/i;
  return visualQuery.test(trimmed);
}

function createMessageId(prefix: string): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return `${prefix}-${crypto.randomUUID()}`;
  }
  return `${prefix}-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
}

function mergeModelChains(...lists: Array<string[] | undefined>): string[] {
  const merged: string[] = [];
  for (const list of lists) {
    if (!list) continue;
    for (const raw of list) {
      const id = raw.trim();
      if (!id || merged[merged.length - 1] === id) continue;
      merged.push(id);
    }
  }
  return merged;
}

function ModelChain({ models }: { models: string[] }) {
  const chain = mergeModelChains(models);
  if (chain.length === 0) {
    return null;
  }
  return (
    <div className="flex flex-wrap items-center gap-1.5">
      {chain.map((modelId, idx) => (
        <span key={`${modelId}-${idx}`} className="inline-flex items-center gap-1.5">
          {idx > 0 && (
            <ArrowRight
              aria-hidden="true"
              className="h-3 w-3 shrink-0 text-slate-500"
            />
          )}
          <ModelBadge modelId={modelId} />
        </span>
      ))}
    </div>
  );
}

function getContextBadges(
  profile?: string | null,
  mode?: AgentMode | null,
  intent?: string | null,
  taskType?: string | null,
): string[] {
  const badges: string[] = [];
  const pushUnique = (value: string | null | undefined) => {
    const trimmed = value?.trim();
    if (!trimmed) return;
    if (badges.some((b) => b.toLowerCase() === trimmed.toLowerCase())) return;
    badges.push(trimmed);
  };

  if (profile) {
    pushUnique(profile);
  } else if (mode && mode !== "auto") {
    pushUnique(mode);
  }
  if (intent) {
    pushUnique(intent);
  }
  if (taskType && badges.length === 0) {
    pushUnique(taskType);
  }
  return badges;
}

function CopyResponseButton({ text }: { text: string }) {
  const [copied, setCopied] = useState(false);

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      // Clipboard may be unavailable in restricted contexts.
    }
  };

  return (
    <button
      type="button"
      onClick={() => void handleCopy()}
      aria-label="Copy response"
      className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-[11px] text-slate-400 transition hover:bg-slate-800/80 hover:text-slate-200"
    >
      {copied ? (
        <>
          <Check className="h-3 w-3 text-emerald-400" />
          <span className="text-emerald-400">Copied</span>
        </>
      ) : (
        <>
          <Copy className="h-3 w-3" />
          <span>Copy</span>
        </>
      )}
    </button>
  );
}

function CompletedToolActivityCard({
  toolCalls,
  modelsUsed,
  externalCalls,
}: {
  toolCalls: ToolCallRecord[];
  modelsUsed?: string[];
  externalCalls?: number;
}) {
  const [expanded, setExpanded] = useState(false);
  if (toolCalls.length === 0) {
    return null;
  }

  const models = modelsUsed ?? [];

  return (
    <div className="rounded-xl border border-slate-800/90 bg-[var(--bg-surface)]">
      <button
        type="button"
        aria-expanded={expanded}
        onClick={() => setExpanded((prev) => !prev)}
        className="flex w-full flex-wrap items-center justify-between gap-2 rounded-xl px-3.5 py-2.5 text-left text-xs transition hover:bg-slate-900/60"
      >
        <div className="flex flex-wrap items-center gap-2">
          {expanded ? (
            <ChevronDown className="h-3.5 w-3.5 text-slate-400" />
          ) : (
            <ChevronRight className="h-3.5 w-3.5 text-slate-400" />
          )}
          <Wrench className="h-3.5 w-3.5 text-cyan-400" />
          <span className="font-medium text-slate-200">Tool Activity</span>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <ModelChain models={models} />
          <span className="font-mono text-[11px] text-slate-400">
            {toolCalls.length} {toolCalls.length === 1 ? "call" : "calls"} ·{" "}
            {externalCalls ?? 0} external
          </span>
        </div>
      </button>

      {expanded && (
        <div className="border-t border-slate-800/80 p-3">
          <StepTimeline toolCalls={toolCalls} isStreaming={false} />
        </div>
      )}
    </div>
  );
}

/** Claude / Codex-style centered multi-turn Workbench conversation interface. */
export function WorkbenchPage() {
  const {
    state,
    refreshTelemetry,
    appendMessage,
    setThreadSessionId,
    setThreadWorkspacePath,
    updateLastAssistantMessage,
  } = useWorkbenchStore();

  const {
    isStreaming,
    events,
    toolCalls,
    result,
    error,
    sessionId,
    activeModelId,
    activeIntent,
    activeMode,
    activeProfile,
    activeTaskType,
    activeRationale,
    modelsUsed,
    startStream,
    cancelStream,
  } = useWorkbenchStream();

  const [prompt, setPrompt] = useState("");
  const [agentMode, setAgentMode] = useState<AgentMode>("auto");
  const [thinkingEnabled, setThinkingEnabled] = useState(false);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [isDragging, setIsDragging] = useState(false);
  const [analyzingFile, setAnalyzingFile] = useState(false);
  const [analyzingStatus, setAnalyzingStatus] = useState<string | null>(null);
  const [attachmentError, setAttachmentError] = useState<string | null>(null);
  const [showFolderInput, setShowFolderInput] = useState(false);
  const [preStreamModels, setPreStreamModels] = useState<string[]>([]);

  const textareaRef = useRef<HTMLTextAreaElement | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const dragDepthRef = useRef(0);
  const bottomRef = useRef<HTMLDivElement | null>(null);
  const streamingThreadRef = useRef<string | null>(null);

  const activeThread = useMemo(
    () =>
      state.threads.find((t) => t.id === state.activeThreadId) ??
      state.threads[0],
    [state.threads, state.activeThreadId],
  );
  const workspacePath = activeThread?.workspacePath ?? "";

  // Auto-resize composer textarea
  useEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 200)}px`;
  }, [prompt]);

  // Persist backend session_id on the active thread as soon as it arrives
  useEffect(() => {
    const targetThreadId = streamingThreadRef.current;
    if (targetThreadId && sessionId) {
      setThreadSessionId(targetThreadId, sessionId);
    }
  }, [sessionId, setThreadSessionId]);

  // Sync streaming events & final result into the active thread's assistant message
  useEffect(() => {
    const targetThreadId = streamingThreadRef.current;
    if (!targetThreadId) return;

    if (result) {
      updateLastAssistantMessage(targetThreadId, {
        content: result.final_output,
        status: result.status,
        toolCalls: result.tool_calls,
        modelsUsed: mergeModelChains(preStreamModels, result.models_used),
        intent: result.intent,
        mode: result.mode,
        profile: activeProfile,
        taskType: activeTaskType,
        rationale: activeRationale,
        externalCalls: result.external_calls,
      });
      if (result.session_id) {
        setThreadSessionId(targetThreadId, result.session_id);
      }
      if (!isStreaming) {
        streamingThreadRef.current = null;
        setPreStreamModels([]);
        void refreshTelemetry();
      }
      return;
    }

    if (error && !isStreaming) {
      updateLastAssistantMessage(targetThreadId, {
        content: `Task failed: ${error}`,
        status: "failed",
        modelsUsed: mergeModelChains(preStreamModels, modelsUsed),
        profile: activeProfile,
        taskType: activeTaskType,
        rationale: activeRationale,
        ...(activeIntent ? { intent: activeIntent } : {}),
        ...(activeMode ? { mode: activeMode } : {}),
      });
      streamingThreadRef.current = null;
      setPreStreamModels([]);
      return;
    }

    if (toolCalls.length > 0 || modelsUsed.length > 0) {
      updateLastAssistantMessage(targetThreadId, {
        ...(toolCalls.length > 0 ? { toolCalls } : {}),
        modelsUsed: mergeModelChains(preStreamModels, modelsUsed),
        ...(activeProfile ? { profile: activeProfile } : {}),
        ...(activeTaskType ? { taskType: activeTaskType } : {}),
        ...(activeRationale ? { rationale: activeRationale } : {}),
        ...(activeIntent ? { intent: activeIntent } : {}),
        ...(activeMode ? { mode: activeMode } : {}),
      });
    }
  }, [
    result,
    toolCalls,
    modelsUsed,
    preStreamModels,
    activeProfile,
    activeTaskType,
    activeRationale,
    activeIntent,
    activeMode,
    error,
    isStreaming,
    updateLastAssistantMessage,
    setThreadSessionId,
    refreshTelemetry,
  ]);

  // Scroll conversation stream to latest message
  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [activeThread?.messages.length, events.length, isStreaming]);

  const handleFileChange = (e: ChangeEvent<HTMLInputElement>) => {
    setSelectedFile(e.target.files?.[0] ?? null);
    setAttachmentError(null);
  };

  const handleDragEnter = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    e.stopPropagation();
    if (!e.dataTransfer.types.includes("Files")) {
      return;
    }
    dragDepthRef.current += 1;
    setIsDragging(true);
  };

  const handleDragOver = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    e.stopPropagation();
    if (e.dataTransfer.types.includes("Files")) {
      e.dataTransfer.dropEffect = "copy";
    }
  };

  const handleDragLeave = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    e.stopPropagation();
    dragDepthRef.current = Math.max(0, dragDepthRef.current - 1);
    if (dragDepthRef.current === 0) {
      setIsDragging(false);
    }
  };

  const handleDrop = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    e.stopPropagation();
    dragDepthRef.current = 0;
    setIsDragging(false);
    const dropped = e.dataTransfer.files?.[0] ?? null;
    if (dropped) {
      setSelectedFile(dropped);
      setAttachmentError(null);
    }
  };

  const clearAttachment = () => {
    setSelectedFile(null);
    setAttachmentError(null);
    if (fileInputRef.current) {
      fileInputRef.current.value = "";
    }
  };

  const sendPrompt = async (rawText: string) => {
    const trimmed = rawText.trim();
    if ((!trimmed && !selectedFile) || isStreaming || analyzingFile || !activeThread) {
      return;
    }

    setAttachmentError(null);
    let enrichedPrompt = trimmed || `Analyze attached file (${selectedFile?.name ?? "image"})`;
    const attachedName = selectedFile?.name;
    const attachmentModels: string[] = [];

    if (selectedFile) {
      setAnalyzingFile(true);
      try {
        if (isImageFile(selectedFile)) {
          if (shouldPreferVision(trimmed)) {
            setAnalyzingStatus("Auto-detected visual query — running local Vision...");
            const visionRes = await analyzeVision(
              selectedFile,
              trimmed || "Analyze this image and extract key information.",
            );
            if (visionRes.model?.trim()) {
              attachmentModels.push(visionRes.model.trim());
            }
            enrichedPrompt = `${enrichedPrompt}\n\n[Attached Vision Context (${visionRes.model}): ${selectedFile.name}]\n${visionRes.analysis}`;
          } else {
            setAnalyzingStatus("Auto-detecting text — running local OCR...");
            let extracted = "";
            let ocrFailed = false;
            try {
              const ocrRes = await extractOcr(selectedFile);
              extracted = ocrRes.text.trim();
              if (ocrRes.engine?.trim()) {
                attachmentModels.push(ocrRes.engine.trim());
              }
            } catch {
              ocrFailed = true;
            }

            if (!ocrFailed && !isLowSignalOcrText(extracted)) {
              enrichedPrompt = `${enrichedPrompt}\n\n[Attached OCR Context: ${selectedFile.name}]\n${extracted}`;
            } else {
              setAnalyzingStatus(
                ocrFailed
                  ? "OCR unavailable — running local Vision..."
                  : "No readable text detected by OCR — running local Vision...",
              );
              const visionRes = await analyzeVision(
                selectedFile,
                trimmed || "Analyze this image and extract key information.",
              );
              if (visionRes.model?.trim()) {
                attachmentModels.push(visionRes.model.trim());
              }
              enrichedPrompt = `${enrichedPrompt}\n\n[Attached Vision Context (${visionRes.model}): ${selectedFile.name}]\n${visionRes.analysis}`;
            }
          }
        } else if (isPdfFile(selectedFile)) {
          setAnalyzingStatus("Extracting text from PDF with local OCR...");
          const ocrRes = await extractOcr(selectedFile);
          const extracted = ocrRes.text.trim();
          if (ocrRes.engine?.trim()) {
            attachmentModels.push(ocrRes.engine.trim());
          }
          if (!extracted) {
            setAttachmentError(`No readable text could be extracted from "${selectedFile.name}".`);
            return;
          }
          enrichedPrompt = `${enrichedPrompt}\n\n[Attached OCR Context: ${selectedFile.name}]\n${extracted}`;
        } else if (isTextFile(selectedFile)) {
          setAnalyzingStatus("Reading local file...");
          const rawContent = await selectedFile.text();
          const truncated = rawContent.length > MAX_TEXT_FILE_BYTES;
          const content = truncated
            ? `${rawContent.slice(0, MAX_TEXT_FILE_BYTES)}\n\n[...truncated at ${MAX_TEXT_FILE_BYTES} characters...]`
            : rawContent;
          enrichedPrompt = `${enrichedPrompt}\n\n[Attached File Context: ${selectedFile.name}]\n${content}`;
        } else {
          setAttachmentError(
            `Unsupported file type for "${selectedFile.name}". Drop an image, PDF, or text/code file.`,
          );
          return;
        }
      } catch (err) {
        setAttachmentError(
          err instanceof Error ? err.message : "Failed to process attached file.",
        );
        return;
      } finally {
        setAnalyzingFile(false);
        setAnalyzingStatus(null);
      }
    }

    const history: ChatMessage[] = activeThread.messages
      .filter((m) => m.content.trim().length > 0)
      .slice(-10)
      .map((m) => ({ role: m.role, content: m.content }));

    const now = new Date().toISOString();
    const userMsg: ThreadMessage = {
      id: createMessageId("user"),
      role: "user",
      content: trimmed || `Analyze ${attachedName ?? "attachment"}`,
      createdAt: now,
      attachmentName: attachedName,
    };

    const assistantMsg: ThreadMessage = {
      id: createMessageId("assistant"),
      role: "assistant",
      content: "",
      createdAt: now,
      mode: agentMode,
      toolCalls: [],
      modelsUsed: attachmentModels,
    };

    appendMessage(activeThread.id, userMsg);
    appendMessage(activeThread.id, assistantMsg);
    setPrompt("");
    clearAttachment();

    setPreStreamModels(attachmentModels);
    streamingThreadRef.current = activeThread.id;
    await startStream({
      prompt: enrichedPrompt,
      session_id: activeThread.sessionId ?? null,
      mode: agentMode,
      workspace_path: workspacePath.trim() || null,
      thinking: thinkingEnabled,
      history,
    });
  };

  const handleCancelStream = () => {
    cancelStream();
    streamingThreadRef.current = null;
    setPreStreamModels([]);
  };

  const handleKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      void sendPrompt(prompt);
    }
  };

  const messages = activeThread?.messages ?? [];

  return (
    <div
      onDragEnter={handleDragEnter}
      onDragOver={handleDragOver}
      onDragLeave={handleDragLeave}
      onDrop={handleDrop}
      className="relative -m-4 flex h-[calc(100vh-3.5rem)] flex-col lg:-m-6"
    >
      {isDragging && (
        <div className="pointer-events-none fixed inset-0 z-50 flex items-center justify-center bg-[#060913]/80 backdrop-blur-sm">
          <div className="flex flex-col items-center gap-2 rounded-2xl border-2 border-dashed border-cyan-400/80 bg-[#0b1120]/95 px-10 py-8 text-center shadow-2xl">
            <Paperclip className="h-8 w-8 text-cyan-400" />
            <p className="text-sm font-semibold text-slate-100">
              Drop any file to attach
            </p>
            <p className="text-xs text-slate-400">
              Images (Auto OCR / Vision), PDFs, and text or code files
            </p>
          </div>
        </div>
      )}
      <div className="flex-1 overflow-y-auto px-4 py-6">
        <div className="mx-auto max-w-3xl space-y-6">
          {messages.length === 0 ? (
            <div className="flex min-h-[55vh] flex-col items-center justify-center space-y-8 py-8 text-center">
              <div className="space-y-3">
                <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl border border-cyan-500/30 bg-cyan-500/10 text-cyan-400">
                  <Sparkles className="h-6 w-6" />
                </div>
                <h1 className="text-2xl font-semibold tracking-tight text-slate-100">
                  SovereignAI Workbench
                </h1>
                <p className="mx-auto max-w-md text-sm text-slate-400">
                  100% air-gapped multi-agent workspace with local Ollama routing,
                  hybrid RAG, OCR/Vision, and isolated{" "}
                  <code className="font-mono text-xs text-cyan-300">
                    --network=none
                  </code>{" "}
                  execution.
                </p>
              </div>

              <div className="grid w-full gap-3 sm:grid-cols-2">
                {STARTER_PROMPTS.map((starter) => (
                  <button
                    key={starter}
                    type="button"
                    onClick={() => void sendPrompt(starter)}
                    className="group flex items-start justify-between gap-3 rounded-xl border border-slate-800/90 bg-[var(--bg-surface)] p-4 text-left text-xs leading-relaxed text-slate-300 transition hover:border-cyan-500/40 hover:bg-slate-900/90 hover:text-slate-100"
                  >
                    <span>{starter}</span>
                    <ArrowUpRight className="mt-0.5 h-3.5 w-3.5 shrink-0 text-slate-500 transition group-hover:translate-x-0.5 group-hover:-translate-y-0.5 group-hover:text-cyan-400" />
                  </button>
                ))}
              </div>
            </div>
          ) : (
            messages.map((msg, idx) => {
              const isLastAssistant =
                msg.role === "assistant" &&
                idx === messages.length - 1 &&
                isStreaming &&
                streamingThreadRef.current === activeThread?.id;

              if (msg.role === "user") {
                return (
                  <div key={msg.id} className="flex justify-end">
                    <div className="max-w-[85%] space-y-2 rounded-2xl border border-slate-800 bg-slate-900/90 px-4 py-3 text-sm text-slate-100">
                      <div className="flex items-center gap-2 text-[11px] font-medium text-slate-400">
                        <User className="h-3.5 w-3.5 text-cyan-400" />
                        <span>You</span>
                        {msg.attachmentName && (
                          <span className="rounded border border-amber-500/30 bg-amber-500/10 px-1.5 py-0.5 font-mono text-[10px] text-amber-300">
                            {msg.attachmentName}
                          </span>
                        )}
                      </div>
                      <p className="whitespace-pre-wrap leading-relaxed">
                        {msg.content}
                      </p>
                    </div>
                  </div>
                );
              }

              const hasContent = msg.content.trim().length > 0;
              const isFailedMessage = msg.status === "failed";
              const displayModels = isLastAssistant
                ? mergeModelChains(
                    preStreamModels,
                    modelsUsed.length > 0
                      ? modelsUsed
                      : activeModelId
                        ? [activeModelId]
                        : [],
                  )
                : mergeModelChains(msg.modelsUsed);
              const contextBadges = getContextBadges(
                isLastAssistant ? activeProfile ?? msg.profile : msg.profile,
                isLastAssistant ? activeMode ?? msg.mode : msg.mode,
                isLastAssistant ? activeIntent ?? msg.intent : msg.intent,
                isLastAssistant ? activeTaskType ?? msg.taskType : msg.taskType,
              );
              const livePhaseLabel =
                activeProfile ??
                activeTaskType ??
                (activeMode && activeMode !== "auto" ? activeMode : null) ??
                activeIntent;

              return (
                <div key={msg.id} className="space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2 text-xs font-medium text-slate-400">
                    <div className="flex flex-wrap items-center gap-2">
                      <div
                        className={`flex h-6 w-6 items-center justify-center rounded-md border ${
                          isFailedMessage
                            ? "border-rose-500/40 bg-rose-500/10 text-rose-400"
                            : "border-cyan-500/30 bg-cyan-500/10 text-cyan-400"
                        }`}
                      >
                        {isFailedMessage ? (
                          <AlertCircle className="h-3.5 w-3.5" />
                        ) : (
                          <Bot className="h-3.5 w-3.5" />
                        )}
                      </div>
                      <span
                        className={
                          isFailedMessage ? "text-rose-200" : "text-slate-200"
                        }
                      >
                        SovereignAI
                      </span>
                      {isFailedMessage && (
                        <span className="rounded border border-rose-500/40 bg-rose-500/15 px-1.5 py-0.5 font-mono text-[10px] font-semibold uppercase tracking-wider text-rose-300">
                          Failed
                        </span>
                      )}
                      {displayModels.length > 0 && (
                        <ModelChain models={displayModels} />
                      )}
                      {contextBadges.map((badge) => (
                        <span
                          key={badge}
                          className="rounded border border-slate-700/80 bg-slate-900/80 px-1.5 py-0.5 font-mono text-[10px] uppercase tracking-wider text-slate-400"
                        >
                          {badge}
                        </span>
                      ))}
                    </div>
                    {!isLastAssistant && msg.content.trim().length > 0 && (
                      <CopyResponseButton text={msg.content} />
                    )}
                  </div>

                  {isLastAssistant ? (
                    toolCalls.length > 0 ? (
                      <StepTimeline
                        toolCalls={toolCalls}
                        isStreaming={isStreaming}
                        activeModelId={activeModelId}
                      />
                    ) : (
                      !hasContent && (
                        <div
                          title={activeRationale ?? undefined}
                          className="flex flex-wrap items-center gap-2 pl-8 text-xs text-slate-400"
                        >
                          <span className="h-2 w-2 animate-pulse rounded-full bg-cyan-400" />
                          {activeModelId ? (
                            <span>
                              Running{" "}
                              <span className="font-mono text-cyan-300">
                                {activeModelId}
                              </span>
                            </span>
                          ) : (
                            <span>Thinking</span>
                          )}
                          {livePhaseLabel && (
                            <span className="rounded border border-slate-700/80 bg-slate-900/80 px-1.5 py-0.5 font-mono text-[10px] uppercase tracking-wider text-slate-300">
                              {livePhaseLabel}
                            </span>
                          )}
                          <span className="text-slate-500">...</span>
                        </div>
                      )
                    )
                  ) : (
                    (msg.toolCalls?.length ?? 0) > 0 && (
                      <CompletedToolActivityCard
                        toolCalls={msg.toolCalls ?? []}
                        modelsUsed={msg.modelsUsed}
                        externalCalls={msg.externalCalls}
                      />
                    )
                  )}

                  {hasContent ? (
                    <MarkdownContent
                      content={msg.content}
                      className={
                        isFailedMessage
                          ? "ml-8 rounded-xl border border-rose-500/35 bg-rose-950/20 px-3.5 py-2.5 text-rose-200"
                          : "pl-8 text-slate-200"
                      }
                    />
                  ) : (
                    !isLastAssistant &&
                    (msg.toolCalls?.length ?? 0) === 0 && (
                      <p
                        className={
                          isFailedMessage
                            ? "ml-8 rounded-xl border border-rose-500/35 bg-rose-950/20 px-3.5 py-2.5 text-xs text-rose-200"
                            : "pl-8 text-xs italic text-slate-500"
                        }
                      >
                        {isFailedMessage
                          ? "Task failed before producing a response."
                          : msg.status === "completed"
                            ? "Completed with no text output."
                            : "Stopped before response completed."}
                      </p>
                    )
                  )}
                </div>
              );
            })
          )}
          <div ref={bottomRef} />
        </div>
      </div>

      {/* Centered Bottom Composer */}
      <div className="border-t border-slate-800/80 bg-slate-950/95 px-4 py-3 backdrop-blur">
        <div className="mx-auto max-w-3xl space-y-2">
          {attachmentError && (
            <div className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">
              {attachmentError}
            </div>
          )}

          {(showFolderInput || workspacePath.trim().length > 0) && (
            <div className="flex items-center gap-2 rounded-lg border border-slate-800 bg-[#0b1120] px-3 py-1.5 text-xs">
              <FolderOpen className="h-3.5 w-3.5 shrink-0 text-cyan-400" />
              <span className="shrink-0 text-slate-400">Workspace:</span>
              <input
                type="text"
                aria-label="Workspace folder path"
                value={workspacePath}
                onChange={(e) => {
                  if (activeThread) {
                    setThreadWorkspacePath(activeThread.id, e.target.value);
                  }
                }}
                placeholder="e.g. D:\company or C:\projects\myapp"
                className="min-w-0 flex-1 bg-transparent font-mono text-xs text-slate-200 placeholder-slate-500 focus:outline-none"
              />
              <button
                type="button"
                aria-label="Clear workspace folder"
                onClick={() => {
                  if (activeThread) {
                    setThreadWorkspacePath(activeThread.id, "");
                  }
                  setShowFolderInput(false);
                }}
                className="rounded p-1 text-slate-400 hover:bg-slate-800 hover:text-slate-200"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </div>
          )}

          {selectedFile && (
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-800 bg-[#0b1120] px-3 py-2 text-xs">
              <div className="flex items-center gap-2 min-w-0">
                <Paperclip className="h-3.5 w-3.5 shrink-0 text-cyan-400" />
                <span className="truncate font-mono text-slate-200">
                  {selectedFile.name}
                </span>
              </div>

              <div className="flex items-center gap-2">
                <span className="rounded-md border border-cyan-500/30 bg-cyan-500/10 px-2 py-0.5 text-[11px] text-cyan-300">
                  {getAttachmentBadge(selectedFile)}
                </span>

                <button
                  type="button"
                  aria-label="Remove attachment"
                  onClick={clearAttachment}
                  className="rounded p-1 text-slate-400 hover:bg-slate-800 hover:text-slate-200"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              </div>
            </div>
          )}

          <div className="rounded-2xl border border-slate-800 bg-[var(--bg-surface)] p-2.5 shadow-lg shadow-black/25 transition focus-within:border-cyan-500/50">
            <textarea
              ref={textareaRef}
              rows={1}
              aria-label="Prompt input"
              value={prompt}
              onChange={(e) => setPrompt(e.target.value)}
              onKeyDown={handleKeyDown}
              placeholder="Ask SovereignAI anything... (Enter to send, Shift+Enter for newline)"
              className="max-h-48 w-full resize-none bg-transparent px-2 py-1.5 text-sm text-slate-100 placeholder-slate-500 focus:outline-none"
            />

            <div className="mt-2 flex flex-wrap items-center justify-between gap-2 border-t border-slate-800/70 pt-2">
              <div className="flex flex-wrap items-center gap-2">
                <div
                  role="group"
                  aria-label="Agent mode"
                  className="inline-flex rounded-lg border border-slate-800 bg-slate-950/90 p-0.5 text-[11px]"
                >
                  {AGENT_MODES.map((m) => (
                    <button
                      key={m.value}
                      type="button"
                      aria-pressed={agentMode === m.value}
                      onClick={() => setAgentMode(m.value)}
                      className={`rounded-md px-2.5 py-1 font-medium transition ${
                        agentMode === m.value
                          ? "bg-cyan-500/20 text-cyan-300"
                          : "text-slate-400 hover:text-slate-200"
                      }`}
                    >
                      {m.label}
                    </button>
                  ))}
                </div>

                <button
                  type="button"
                  aria-pressed={thinkingEnabled}
                  onClick={() => setThinkingEnabled((prev) => !prev)}
                  className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-medium transition ${
                    thinkingEnabled
                      ? "border-cyan-500/40 bg-cyan-500/15 text-cyan-300"
                      : "border-slate-800 bg-slate-950/80 text-slate-400 hover:border-slate-700 hover:text-slate-200"
                  }`}
                >
                  <Brain className="h-3.5 w-3.5" />
                  <span>Thinking: {thinkingEnabled ? "On" : "Off"}</span>
                </button>

                <button
                  type="button"
                  onClick={() => setShowFolderInput((prev) => !prev)}
                  className={`inline-flex cursor-pointer items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs transition ${
                    workspacePath.trim().length > 0 || showFolderInput
                      ? "border-cyan-500/40 bg-cyan-500/10 text-cyan-300"
                      : "border-slate-800 bg-slate-950/80 text-slate-300 hover:border-slate-700 hover:text-slate-100"
                  }`}
                >
                  <FolderOpen className="h-3.5 w-3.5 text-cyan-400" />
                  <span>{workspacePath.trim() ? "Folder Set" : "Folder"}</span>
                </button>

                <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-slate-800 bg-slate-950/80 px-2.5 py-1.5 text-xs text-slate-300 transition hover:border-slate-700 hover:text-slate-100">
                  <Paperclip className="h-3.5 w-3.5 text-cyan-400" />
                  <span>Attach File</span>
                  <input
                    ref={fileInputRef}
                    type="file"
                    onChange={handleFileChange}
                    className="hidden"
                  />
                </label>
                {analyzingFile && (
                  <span className="text-[11px] text-amber-300">
                    {analyzingStatus ?? "Auto-detecting OCR / Vision..."}
                  </span>
                )}
              </div>

              <div className="flex items-center gap-2">
                {isStreaming ? (
                  <button
                    type="button"
                    onClick={handleCancelStream}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-rose-500/40 bg-rose-500/15 px-3 py-1.5 text-xs font-medium text-rose-300 hover:bg-rose-500/25"
                  >
                    <Square className="h-3.5 w-3.5" />
                    Stop
                  </button>
                ) : (
                  <button
                    type="button"
                    onClick={() => void sendPrompt(prompt)}
                    disabled={analyzingFile || (!prompt.trim() && !selectedFile)}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-cyan-500 px-3.5 py-1.5 text-xs font-semibold text-slate-950 transition hover:bg-cyan-400 disabled:opacity-40"
                  >
                    <span>Send</span>
                    <ArrowUp className="h-3.5 w-3.5" />
                  </button>
                )}
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
