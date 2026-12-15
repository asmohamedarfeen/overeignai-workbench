import { CheckCircle2, CircleDot, Loader2, Route, ShieldCheck } from "lucide-react";
import type { StreamProgress } from "../hooks/useWorkbenchStream";
import type { PlanStep, StepEvent } from "../types/api";
import { ModelBadge } from "./ModelBadge";

export interface StepTimelineProps {
  events: StepEvent[];
  steps: PlanStep[];
  progress: StreamProgress;
  isStreaming: boolean;
}

const PHASES = ["Plan", "Route", "Execute", "Verify"] as const;

function getActivePhaseIndex(events: StepEvent[], isStreaming: boolean): number {
  if (events.length === 0) return -1;
  const last = events[events.length - 1]?.event;
  if (last === "task_completed" || last === "step_verified") return 3;
  if (last === "step_executed") return 2;
  if (last === "step_routed") return 1;
  if (last === "step_planned" || last === "task_started") return 0;
  return isStreaming ? 0 : 3;
}

/** Live Plan -> Route -> Execute -> Verify timeline for StateLoop task execution. */
export function StepTimeline({
  events,
  steps,
  progress,
  isStreaming,
}: StepTimelineProps) {
  const activePhase = getActivePhaseIndex(events, isStreaming);
  const hasInFlightStep =
    isStreaming &&
    progress.currentStepNumber !== null &&
    !steps.some((s) => s.step_number === progress.currentStepNumber);

  return (
    <div className="space-y-4 rounded-xl border border-slate-800 bg-[#0b1120] p-4">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 pb-3">
        <div className="flex items-center gap-2">
          <Route className="h-4 w-4 text-cyan-400" />
          <h3 className="text-sm font-semibold text-slate-100">
            Agent Harness Execution
          </h3>
          {progress.taskId && (
            <span className="font-mono text-xs text-slate-500">
              #{progress.taskId.slice(0, 8)}
            </span>
          )}
        </div>
        {isStreaming && (
          <span className="inline-flex items-center gap-1.5 text-xs font-medium text-cyan-400">
            <Loader2 className="h-3.5 w-3.5 animate-spin" />
            Streaming StateLoop
          </span>
        )}
      </div>

      <div className="grid grid-cols-4 gap-2">
        {PHASES.map((phase, idx) => {
          const done = activePhase > idx || (!isStreaming && activePhase >= idx);
          const current = isStreaming && activePhase === idx;
          return (
            <div
              key={phase}
              className={`flex items-center gap-2 rounded-lg border px-3 py-2 text-xs font-medium ${
                current
                  ? "border-cyan-500/50 bg-cyan-500/10 text-cyan-300"
                  : done
                    ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-400"
                    : "border-slate-800 bg-slate-950/60 text-slate-500"
              }`}
            >
              {current ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin shrink-0" />
              ) : done ? (
                <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />
              ) : (
                <CircleDot className="h-3.5 w-3.5 shrink-0" />
              )}
              <span>{phase}</span>
            </div>
          );
        })}
      </div>

      {steps.length === 0 && !hasInFlightStep ? (
        <p className="py-4 text-center text-xs text-slate-500">
          Run the agent harness to stream live Plan, Route, Execute, and Verify steps.
        </p>
      ) : (
        <div className="space-y-2.5">
          {steps.map((step) => (
            <div
              key={step.step_number}
              className="rounded-lg border border-slate-800 bg-slate-950/80 p-3"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <span className="rounded bg-slate-800 px-2 py-0.5 font-mono text-xs text-slate-300">
                    Step {step.step_number}
                  </span>
                  <span className="text-xs font-semibold text-slate-200">
                    {step.action}
                  </span>
                  <span className="rounded border border-slate-700 px-1.5 py-0.5 font-mono text-[11px] text-amber-400">
                    {step.task_type}
                  </span>
                </div>
                <div className="flex items-center gap-2">
                  <ModelBadge modelId={step.model_id} />
                  <span className="inline-flex items-center gap-1 text-xs text-emerald-400">
                    <ShieldCheck className="h-3.5 w-3.5" />
                    {step.status}
                  </span>
                </div>
              </div>
              {step.output_summary && (
                <p className="mt-2 whitespace-pre-wrap text-xs leading-relaxed text-slate-300">
                  {step.output_summary}
                </p>
              )}
            </div>
          ))}

          {hasInFlightStep && (
            <div className="rounded-lg border border-cyan-500/30 bg-cyan-500/5 p-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <Loader2 className="h-3.5 w-3.5 animate-spin text-cyan-400" />
                  <span className="font-mono text-xs text-cyan-300">
                    Step {progress.currentStepNumber}
                  </span>
                  {progress.currentAction && (
                    <span className="text-xs text-slate-200">
                      {progress.currentAction}
                    </span>
                  )}
                </div>
                {progress.currentModelId && (
                  <ModelBadge modelId={progress.currentModelId} />
                )}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
