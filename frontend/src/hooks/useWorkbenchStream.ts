import { useCallback, useEffect, useReducer, useRef } from "react";
import { streamTask } from "../services/workbenchService";
import type {
  AgentMode,
  IntentKind,
  ModelSwitchedEventData,
  StepEvent,
  TaskRequest,
  TaskResult,
  ToolCallRecord,
} from "../types/api";

export interface UseWorkbenchStreamState {
  isStreaming: boolean;
  events: StepEvent[];
  toolCalls: ToolCallRecord[];
  result: TaskResult | null;
  error: string | null;
  sessionId: string | null;
  taskId: string | null;
  activeModelId: string | null;
  activeIntent: IntentKind | null;
  activeMode: AgentMode | null;
  activeRationale: string | null;
  activeTaskType: string | null;
  activeProfile: string | null;
  modelsUsed: string[];
  modelSwitches: ModelSwitchedEventData[];
}

const initialStreamState: UseWorkbenchStreamState = {
  isStreaming: false,
  events: [],
  toolCalls: [],
  result: null,
  error: null,
  sessionId: null,
  taskId: null,
  activeModelId: null,
  activeIntent: null,
  activeMode: null,
  activeRationale: null,
  activeTaskType: null,
  activeProfile: null,
  modelsUsed: [],
  modelSwitches: [],
};

type StreamAction =
  | { type: "START" }
  | { type: "EVENT"; payload: StepEvent }
  | { type: "COMPLETE" }
  | { type: "ERROR"; payload: string }
  | { type: "RESET" };

function asString(value: unknown): string | null {
  return typeof value === "string" ? value : null;
}

function asNumber(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function appendModelUsed(models: string[], modelId: string): string[] {
  const trimmed = modelId.trim();
  if (!trimmed || models[models.length - 1] === trimmed) {
    return models;
  }
  return [...models, trimmed];
}

function asRecord(value: unknown): Record<string, unknown> {
  if (value !== null && typeof value === "object" && !Array.isArray(value)) {
    return value as Record<string, unknown>;
  }
  return {};
}

function asAgentMode(value: unknown): AgentMode | null {
  if (value === "auto" || value === "chat" || value === "build" || value === "plan") {
    return value;
  }
  return null;
}

function asIntentKind(value: unknown): IntentKind | null {
  if (value === "chat" || value === "agent") {
    return value;
  }
  return null;
}

function isTaskResult(value: unknown): value is TaskResult {
  if (value === null || typeof value !== "object") {
    return false;
  }
  const c = value as Record<string, unknown>;
  return (
    typeof c.task_id === "string" &&
    typeof c.status === "string" &&
    typeof c.final_output === "string" &&
    Array.isArray(c.tool_calls) &&
    Array.isArray(c.models_used)
  );
}

function upsertToolCall(
  toolCalls: ToolCallRecord[],
  incoming: ToolCallRecord,
): ToolCallRecord[] {
  const index = toolCalls.findIndex((item) => item.call_id === incoming.call_id);
  if (index === -1) {
    return [...toolCalls, incoming];
  }
  const next = [...toolCalls];
  next[index] = { ...next[index], ...incoming };
  return next;
}

function streamReducer(
  state: UseWorkbenchStreamState,
  action: StreamAction,
): UseWorkbenchStreamState {
  switch (action.type) {
    case "START":
      return {
        ...initialStreamState,
        isStreaming: true,
      };
    case "EVENT": {
      const ev = action.payload;
      const nextEvents = [...state.events, ev];
      let nextToolCalls = state.toolCalls;
      let nextResult = state.result;
      let nextError = state.error;
      let nextSessionId = state.sessionId;
      let nextTaskId = state.taskId;
      let nextModelId = state.activeModelId;
      let nextIntent = state.activeIntent;
      let nextMode = state.activeMode;
      let nextRationale = state.activeRationale;
      let nextTaskType = state.activeTaskType;
      let nextProfile = state.activeProfile;
      let nextModelsUsed = state.modelsUsed;
      let nextModelSwitches = state.modelSwitches;
      let nextStreaming = state.isStreaming;

      switch (ev.event) {
        case "session_started": {
          nextSessionId = asString(ev.data.session_id) ?? nextSessionId;
          nextTaskId = asString(ev.data.task_id) ?? nextTaskId;
          nextMode = asAgentMode(ev.data.mode) ?? nextMode;
          nextIntent = asIntentKind(ev.data.intent) ?? nextIntent;
          nextRationale = asString(ev.data.rationale) ?? nextRationale;
          nextTaskType = asString(ev.data.task_type) ?? nextTaskType;
          nextProfile = asString(ev.data.profile) ?? nextProfile;
          const startedModel = asString(ev.data.model_id);
          if (startedModel) {
            nextModelId = startedModel;
            nextModelsUsed = appendModelUsed(nextModelsUsed, startedModel);
          }
          break;
        }
        case "model_switched": {
          const prevModelId = state.activeModelId;
          const fromModel = asString(ev.data.from_model);
          const toModel = asString(ev.data.to_model);
          const reason = asString(ev.data.reason) ?? "";
          const role = asString(ev.data.role);
          if (fromModel && nextModelsUsed.length === 0) {
            nextModelsUsed = appendModelUsed(nextModelsUsed, fromModel);
          }
          if (toModel) {
            nextModelId = toModel;
            nextModelsUsed = appendModelUsed(nextModelsUsed, toModel);
          }
          if (fromModel || toModel) {
            nextModelSwitches = [
              ...nextModelSwitches,
              {
                from_model: fromModel ?? prevModelId ?? "",
                to_model: toModel ?? nextModelId ?? "",
                reason,
                ...(role ? { role } : {}),
              },
            ];
          }
          break;
        }
        case "tool_call": {
          const callId = asString(ev.data.call_id);
          const toolName = asString(ev.data.tool_name);
          if (callId && toolName) {
            const modelId = asString(ev.data.model_id);
            const durationMs = asNumber(ev.data.duration_ms);
            const phase = asString(ev.data.phase);
            nextToolCalls = upsertToolCall(nextToolCalls, {
              call_id: callId,
              tool_name: toolName,
              args: asRecord(ev.data.args),
              status: "running",
              output_summary: "",
              ...(modelId !== null ? { model_id: modelId } : {}),
              ...(durationMs !== null ? { duration_ms: durationMs } : {}),
              ...(phase !== null ? { phase } : {}),
            });
          }
          break;
        }
        case "tool_result": {
          const callId = asString(ev.data.call_id);
          const toolName = asString(ev.data.tool_name) ?? "tool";
          const status = asString(ev.data.status) ?? "completed";
          const outputSummary = asString(ev.data.output_summary) ?? "";
          if (callId) {
            const existing = nextToolCalls.find((t) => t.call_id === callId);
            const modelId = asString(ev.data.model_id) ?? existing?.model_id;
            const durationMs = asNumber(ev.data.duration_ms) ?? existing?.duration_ms;
            const phase = asString(ev.data.phase) ?? existing?.phase;
            nextToolCalls = upsertToolCall(nextToolCalls, {
              call_id: callId,
              tool_name: existing?.tool_name ?? toolName,
              args: existing?.args ?? {},
              status,
              output_summary: outputSummary,
              ...(modelId !== undefined ? { model_id: modelId } : {}),
              ...(durationMs !== undefined ? { duration_ms: durationMs } : {}),
              ...(phase !== undefined ? { phase } : {}),
            });
          }
          break;
        }
        case "task_completed":
          if (isTaskResult(ev.data)) {
            nextResult = ev.data;
            nextToolCalls = ev.data.tool_calls;
            nextSessionId = ev.data.session_id || nextSessionId;
            nextTaskId = ev.data.task_id;
            nextMode = ev.data.mode ?? nextMode;
            nextIntent = ev.data.intent ?? nextIntent;
            if (ev.data.models_used.length > 0) {
              nextModelsUsed = ev.data.models_used;
              nextModelId = ev.data.models_used[ev.data.models_used.length - 1];
            }
          } else {
            const fallbackStatus = asString(ev.data.status) ?? "completed";
            const fallbackOutput = asString(ev.data.final_output) ?? "";
            const fallbackToolCalls = Array.isArray(ev.data.tool_calls)
              ? (ev.data.tool_calls as ToolCallRecord[])
              : nextToolCalls;
            const fallbackModels = Array.isArray(ev.data.models_used)
              ? (ev.data.models_used.filter((m): m is string => typeof m === "string"))
              : nextModelsUsed;
            const fallbackSessionId = asString(ev.data.session_id) ?? nextSessionId ?? "";
            const fallbackTaskId = asString(ev.data.task_id) ?? nextTaskId ?? "";
            nextResult = {
              task_id: fallbackTaskId,
              session_id: fallbackSessionId,
              status: fallbackStatus,
              mode: asAgentMode(ev.data.mode) ?? nextMode ?? "auto",
              intent: asIntentKind(ev.data.intent) ?? nextIntent ?? "chat",
              final_output: fallbackOutput,
              tool_calls: fallbackToolCalls,
              models_used: fallbackModels,
              external_calls: asNumber(ev.data.external_calls) ?? 0,
            };
            nextToolCalls = fallbackToolCalls;
            nextSessionId = fallbackSessionId || nextSessionId;
            nextTaskId = fallbackTaskId || nextTaskId;
            if (fallbackModels.length > 0) {
              nextModelsUsed = fallbackModels;
              nextModelId = fallbackModels[fallbackModels.length - 1];
            }
          }
          break;
        case "task_error":
        case "error":
          nextError =
            asString(ev.data.error)?.trim() ||
            asString(ev.data.message)?.trim() ||
            asString(ev.data.detail)?.trim() ||
            "Task execution failed.";
          nextStreaming = false;
          break;
        default:
          break;
      }

      return {
        ...state,
        isStreaming: nextStreaming,
        events: nextEvents,
        toolCalls: nextToolCalls,
        result: nextResult,
        error: nextError,
        sessionId: nextSessionId,
        taskId: nextTaskId,
        activeModelId: nextModelId,
        activeIntent: nextIntent,
        activeMode: nextMode,
        activeRationale: nextRationale,
        activeTaskType: nextTaskType,
        activeProfile: nextProfile,
        modelsUsed: nextModelsUsed,
        modelSwitches: nextModelSwitches,
      };
    }
    case "COMPLETE":
      return {
        ...state,
        isStreaming: false,
      };
    case "ERROR":
      return {
        ...state,
        isStreaming: false,
        error: action.payload,
      };
    case "RESET":
      return initialStreamState;
    default:
      return state;
  }
}

export interface UseWorkbenchStreamReturn extends UseWorkbenchStreamState {
  startStream: (request: TaskRequest) => Promise<void>;
  cancelStream: () => void;
  reset: () => void;
}

/**
 * React hook for streaming agentic harness events from POST /api/v1/tasks/stream.
 */
export function useWorkbenchStream(): UseWorkbenchStreamReturn {
  const [state, dispatch] = useReducer(streamReducer, initialStreamState);
  const abortControllerRef = useRef<AbortController | null>(null);

  const cancelStream = useCallback(() => {
    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
      abortControllerRef.current = null;
    }
    dispatch({ type: "COMPLETE" });
  }, []);

  const reset = useCallback(() => {
    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
      abortControllerRef.current = null;
    }
    dispatch({ type: "RESET" });
  }, []);

  const startStream = useCallback(async (request: TaskRequest) => {
    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
    }

    const controller = new AbortController();
    abortControllerRef.current = controller;
    dispatch({ type: "START" });

    const sanitizedHistory = request.history
      ?.filter((item) => item.content.trim().length > 0)
      .map((item) => ({
        role: item.role,
        content: item.content,
      }));

    const payload: TaskRequest = {
      ...request,
      ...(sanitizedHistory && sanitizedHistory.length > 0
        ? { history: sanitizedHistory }
        : { history: undefined }),
    };

    let sawTerminalEvent = false;
    try {
      await streamTask(payload, {
        signal: controller.signal,
        onEvent: (event) => {
          if (
            event.event === "task_completed" ||
            event.event === "task_error" ||
            event.event === "error"
          ) {
            sawTerminalEvent = true;
          }
          dispatch({ type: "EVENT", payload: event });
        },
      });
      if (!controller.signal.aborted) {
        if (sawTerminalEvent) {
          dispatch({ type: "COMPLETE" });
        } else {
          dispatch({
            type: "ERROR",
            payload:
              "Stream ended unexpectedly before the assistant completed its response.",
          });
        }
      }
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") {
        dispatch({ type: "COMPLETE" });
        return;
      }
      const message =
        err instanceof Error ? err.message : "Failed to stream workbench task.";
      dispatch({ type: "ERROR", payload: message });
    } finally {
      if (abortControllerRef.current === controller) {
        abortControllerRef.current = null;
      }
    }
  }, []);

  useEffect(() => {
    return () => {
      abortControllerRef.current?.abort();
    };
  }, []);

  return {
    ...state,
    startStream,
    cancelStream,
    reset,
  };
}
