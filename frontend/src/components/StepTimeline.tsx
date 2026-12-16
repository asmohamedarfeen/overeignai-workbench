import { useState } from "react";
import {
  AlertCircle,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Loader2,
  Wrench,
} from "lucide-react";
import type { ToolCallRecord } from "../types/api";
import { ModelBadge } from "./ModelBadge";

export interface StepTimelineProps {
  toolCalls: ToolCallRecord[];
  isStreaming: boolean;
  activeModelId?: string | null;
}

function formatArgsPreview(args: Record<string, unknown>): string {
  const entries = Object.entries(args);
  if (entries.length === 0) {
    return "";
  }
  const parts = entries.slice(0, 3).map(([key, val]) => {
    const raw =
      typeof val === "string"
        ? val
        : JSON.stringify(val) ?? String(val);
    const trimmed = raw.length > 36 ? `${raw.slice(0, 33)}...` : raw;
    return `${key}: ${trimmed}`;
  });
  if (entries.length > 3) {
    parts.push(`+${entries.length - 3} more`);
  }
  return parts.join(", ");
}

function ToolCallRow({ call }: { call: ToolCallRecord }) {
  const [expanded, setExpanded] = useState(false);
  const isRunning = call.status === "running";
  const isFailed = call.status === "failed" || call.status === "error";
  const hasOutput = Boolean(call.output_summary?.trim());
  const argsPreview = formatArgsPreview(call.args ?? {});

  return (
    <div className="rounded-lg border border-slate-800/80 bg-slate-950/70">
      <button
        type="button"
        disabled={!hasOutput}
        aria-expanded={hasOutput ? expanded : undefined}
        onClick={() => hasOutput && setExpanded((prev) => !prev)}
        className={`flex w-full items-center justify-between gap-2 px-3 py-2 text-left text-xs ${
          hasOutput
            ? "cursor-pointer transition hover:bg-slate-900/60"
            : "cursor-default"
        }`}
      >
        <div className="flex min-w-0 items-center gap-2">
          {isRunning ? (
            <Loader2 className="h-3.5 w-3.5 shrink-0 animate-spin text-cyan-400" />
          ) : isFailed ? (
            <AlertCircle className="h-3.5 w-3.5 shrink-0 text-rose-400" />
          ) : (
            <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-emerald-400" />
          )}

          <span className="shrink-0 font-mono font-medium text-slate-200">
            {call.tool_name}
          </span>

          {argsPreview && (
            <span className="truncate font-mono text-[11px] text-slate-400">
              ({argsPreview})
            </span>
          )}
        </div>

        <div className="flex shrink-0 items-center gap-2">
          <span
            className={`font-mono text-[10px] ${
              isRunning
                ? "text-cyan-400"
                : isFailed
                  ? "text-rose-400"
                  : "text-slate-500"
            }`}
          >
            {call.status}
          </span>
          {hasOutput &&
            (expanded ? (
              <ChevronDown className="h-3.5 w-3.5 text-slate-400" />
            ) : (
              <ChevronRight className="h-3.5 w-3.5 text-slate-400" />
            ))}
        </div>
      </button>

      {expanded && hasOutput && (
        <div className="border-t border-slate-800/70 px-3 py-2">
          <pre className="max-h-48 overflow-auto whitespace-pre-wrap font-mono text-[11px] leading-relaxed text-slate-300">
            {call.output_summary}
          </pre>
        </div>
      )}
    </div>
  );
}

/** OpenCode/Claude-style Tool Activity list for live and completed agent turns. */
export function StepTimeline({
  toolCalls,
  isStreaming,
  activeModelId,
}: StepTimelineProps) {
  if (toolCalls.length === 0) {
    return null;
  }

  const runningCount = toolCalls.filter((t) => t.status === "running").length;

  return (
    <div className="space-y-2 rounded-xl border border-slate-800/90 bg-[#0b1120] p-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 text-xs">
          <Wrench className="h-3.5 w-3.5 text-cyan-400" />
          <span className="font-medium text-slate-200">Tool Activity</span>
          <span className="rounded bg-slate-800 px-1.5 py-0.5 font-mono text-[10px] text-slate-300">
            {toolCalls.length} {toolCalls.length === 1 ? "call" : "calls"}
          </span>
        </div>

        <div className="flex items-center gap-2">
          {activeModelId && <ModelBadge modelId={activeModelId} />}
          {isStreaming && runningCount > 0 && (
            <span className="inline-flex items-center gap-1 text-[11px] text-cyan-400">
              <Loader2 className="h-3 w-3 animate-spin" />
              Running
            </span>
          )}
        </div>
      </div>

      <div className="space-y-1.5">
        {toolCalls.map((call) => (
          <ToolCallRow key={call.call_id} call={call} />
        ))}
      </div>
    </div>
  );
}

export const ToolActivityList = StepTimeline;
