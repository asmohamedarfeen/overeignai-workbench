import { useState } from "react";
import {
  AlertCircle,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Clock,
  Cpu,
  Loader2,
  ShieldAlert,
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

function formatDurationMs(durationMs: number): string {
  if (durationMs < 1000) {
    return `${Math.round(durationMs)}ms`;
  }
  return `${(durationMs / 1000).toFixed(2)}s`;
}

function formatArgsJson(args: Record<string, unknown>): string {
  try {
    return JSON.stringify(args, null, 2);
  } catch {
    return String(args);
  }
}

function ToolCallRow({ call }: { call: ToolCallRecord }) {
  const [expanded, setExpanded] = useState(false);
  const isRunning = call.status === "running";
  const isBlocked = call.status === "blocked";
  const isFailed = call.status === "failed" || call.status === "error";
  const isCompleted = call.status === "completed";
  const hasOutput = Boolean(call.output_summary?.trim());
  const hasArgs = Boolean(call.args && Object.keys(call.args).length > 0);
  const hasMeta =
    Boolean(call.model_id) ||
    typeof call.duration_ms === "number" ||
    Boolean(call.phase);
  const canExpand = hasOutput || hasArgs || hasMeta;
  const argsPreview = formatArgsPreview(call.args ?? {});

  const rowBorderClass = isBlocked
    ? "border-amber-500/40 bg-amber-950/15"
    : isFailed
      ? "border-rose-500/30 bg-rose-950/10"
      : "border-slate-800/80 bg-slate-950/70";

  const statusBadgeClass = isRunning
    ? "text-cyan-400"
    : isBlocked
      ? "rounded border border-amber-500/30 bg-amber-500/10 px-1.5 py-0.5 text-amber-300"
      : isFailed
        ? "text-rose-400"
        : "text-slate-500";

  return (
    <div className={`rounded-lg border ${rowBorderClass}`}>
      <button
        type="button"
        disabled={!canExpand}
        aria-expanded={canExpand ? expanded : undefined}
        onClick={() => canExpand && setExpanded((prev) => !prev)}
        className={`flex w-full items-center justify-between gap-2 px-3 py-2 text-left text-xs ${
          canExpand
            ? "cursor-pointer transition hover:bg-slate-900/60"
            : "cursor-default"
        }`}
      >
        <div className="flex min-w-0 items-center gap-2">
          {isRunning ? (
            <Loader2 className="h-3.5 w-3.5 shrink-0 animate-spin text-cyan-400" />
          ) : isBlocked ? (
            <ShieldAlert className="h-3.5 w-3.5 shrink-0 text-amber-400" />
          ) : isFailed ? (
            <AlertCircle className="h-3.5 w-3.5 shrink-0 text-rose-400" />
          ) : isCompleted ? (
            <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-emerald-400" />
          ) : (
            <Clock className="h-3.5 w-3.5 shrink-0 text-slate-400" />
          )}

          <span
            className={`shrink-0 font-mono font-medium ${
              isBlocked ? "text-amber-100" : "text-slate-200"
            }`}
          >
            {call.tool_name}
          </span>

          {argsPreview && (
            <span className="truncate font-mono text-[11px] text-slate-400">
              ({argsPreview})
            </span>
          )}
        </div>

        <div className="flex shrink-0 items-center gap-2">
          <span className={`font-mono text-[10px] ${statusBadgeClass}`}>
            {call.status}
          </span>
          {canExpand &&
            (expanded ? (
              <ChevronDown className="h-3.5 w-3.5 text-slate-400" />
            ) : (
              <ChevronRight className="h-3.5 w-3.5 text-slate-400" />
            ))}
        </div>
      </button>

      {expanded && canExpand && (
        <div
          className={`space-y-2 border-t px-3 py-2 ${
            isBlocked ? "border-amber-500/25" : "border-slate-800/70"
          }`}
        >
          {hasMeta && (
            <div className="flex flex-wrap items-center gap-1.5">
              {call.model_id && (
                <span className="inline-flex items-center gap-1 rounded border border-cyan-500/25 bg-cyan-500/10 px-1.5 py-0.5 font-mono text-[10px] text-cyan-300">
                  <Cpu className="h-2.5 w-2.5 shrink-0 text-cyan-400" />
                  {call.model_id}
                </span>
              )}
              {typeof call.duration_ms === "number" && (
                <span className="inline-flex items-center gap-1 rounded border border-slate-700/80 bg-slate-900/80 px-1.5 py-0.5 font-mono text-[10px] tabular-nums text-slate-300">
                  <Clock className="h-2.5 w-2.5 shrink-0 text-slate-400" />
                  {formatDurationMs(call.duration_ms)}
                </span>
              )}
              {call.phase && (
                <span className="rounded border border-slate-700/80 bg-slate-900/80 px-1.5 py-0.5 font-mono text-[10px] text-slate-400">
                  {call.phase}
                </span>
              )}
            </div>
          )}

          {hasArgs && (
            <div className="space-y-1">
              <div className="font-mono text-[10px] uppercase tracking-wider text-slate-500">
                Args
              </div>
              <pre className="max-h-40 overflow-auto whitespace-pre-wrap rounded-md border border-slate-800/80 bg-slate-900/60 p-2 font-mono text-[11px] leading-relaxed text-slate-300">
                {formatArgsJson(call.args)}
              </pre>
            </div>
          )}

          {hasOutput && (
            <div className="space-y-1">
              {hasArgs && (
                <div className="font-mono text-[10px] uppercase tracking-wider text-slate-500">
                  Output
                </div>
              )}
              <pre
                className={`max-h-48 overflow-auto whitespace-pre-wrap font-mono text-[11px] leading-relaxed ${
                  isBlocked ? "text-amber-200/90" : "text-slate-300"
                }`}
              >
                {call.output_summary}
              </pre>
            </div>
          )}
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
