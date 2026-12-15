import { useCallback, useEffect, useReducer, useRef } from "react";
import { streamTask } from "../services/workbenchService";
import type { PlanStep, StepEvent, TaskRequest, TaskResult } from "../types/api";

export interface StreamProgress {
  taskId: string | null;
  maxSteps: number | null;
  currentStepNumber: number | null;
  currentAction: string | null;
  currentModelId: string | null;
  currentTaskType: string | null;
  lastVerified: boolean | null;
}

export interface UseWorkbenchStreamState {
  isStreaming: boolean;
  events: StepEvent[];
  steps: PlanStep[];
  result: TaskResult | null;
  error: string | null;
  progress: StreamProgress;
}

const initialProgress: StreamProgress = {
  taskId: null,
  maxSteps: null,
  currentStepNumber: null,
  currentAction: null,
  currentModelId: null,
  currentTaskType: null,
  lastVerified: null,
};

const initialStreamState: UseWorkbenchStreamState = {
  isStreaming: false,
  events: [],
  steps: [],
  result: null,
  error: null,
  progress: initialProgress,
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
  return typeof value === "number" ? value : null;
}

function asBoolean(value: unknown): boolean | null {
  return typeof value === "boolean" ? value : null;
}

function isPlanStep(value: unknown): value is PlanStep {
  if (value === null || typeof value !== "object") {
    return false;
  }
  const c = value as Record<string, unknown>;
  return (
    typeof c.step_number === "number" &&
    typeof c.action === "string" &&
    typeof c.task_type === "string" &&
    typeof c.model_id === "string" &&
    typeof c.status === "string" &&
    typeof c.output_summary === "string"
  );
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
    Array.isArray(c.steps)
  );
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
      let nextSteps = state.steps;
      let nextResult = state.result;
      const nextProgress = { ...state.progress };

      switch (ev.event) {
        case "task_started":
          nextProgress.taskId = asString(ev.data.task_id) ?? nextProgress.taskId;
          nextProgress.maxSteps = asNumber(ev.data.max_steps) ?? nextProgress.maxSteps;
          break;
        case "step_planned":
          nextProgress.currentStepNumber =
            asNumber(ev.data.step_number) ?? nextProgress.currentStepNumber;
          nextProgress.currentAction =
            asString(ev.data.action) ?? nextProgress.currentAction;
          nextProgress.lastVerified = null;
          break;
        case "step_routed":
          nextProgress.currentStepNumber =
            asNumber(ev.data.step_number) ?? nextProgress.currentStepNumber;
          nextProgress.currentTaskType =
            asString(ev.data.task_type) ?? nextProgress.currentTaskType;
          nextProgress.currentModelId =
            asString(ev.data.model_id) ?? nextProgress.currentModelId;
          break;
        case "step_executed":
          if (isPlanStep(ev.data.step)) {
            nextSteps = [...state.steps, ev.data.step];
          }
          break;
        case "step_verified":
          nextProgress.lastVerified = asBoolean(ev.data.verified);
          break;
        case "task_completed":
          if (isTaskResult(ev.data)) {
            nextResult = ev.data;
            nextSteps = ev.data.steps;
            nextProgress.taskId = ev.data.task_id;
          }
          break;
        default:
          break;
      }

      return {
        ...state,
        events: nextEvents,
        steps: nextSteps,
        result: nextResult,
        progress: nextProgress,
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
 * React hook for streaming multi-step StateLoop events from POST /api/v1/tasks/stream.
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

    try {
      await streamTask(payload, {
        signal: controller.signal,
        onEvent: (event) => {
          dispatch({ type: "EVENT", payload: event });
        },
      });
      if (!controller.signal.aborted) {
        dispatch({ type: "COMPLETE" });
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
