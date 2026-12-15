import {
  createContext,
  createElement,
  useCallback,
  useContext,
  useReducer,
  type ReactNode,
} from "react";
import type {
  HealthResponse,
  ModelInfo,
  PlanStep,
  SovereigntyStatus,
  StepEvent,
  TaskResult,
} from "../types/api";

export interface WorkbenchState {
  models: ModelInfo[];
  health: HealthResponse | null;
  sovereignty: SovereigntyStatus | null;
  activeTaskId: string | null;
  isStreaming: boolean;
  events: StepEvent[];
  steps: PlanStep[];
  result: TaskResult | null;
  error: string | null;
}

const initialState: WorkbenchState = {
  models: [],
  health: null,
  sovereignty: null,
  activeTaskId: null,
  isStreaming: false,
  events: [],
  steps: [],
  result: null,
  error: null,
};

type WorkbenchAction =
  | { type: "SET_MODELS"; payload: ModelInfo[] }
  | { type: "SET_HEALTH"; payload: HealthResponse | null }
  | { type: "SET_SOVEREIGNTY"; payload: SovereigntyStatus | null }
  | { type: "STREAM_START" }
  | { type: "STREAM_EVENT"; payload: StepEvent }
  | { type: "STREAM_COMPLETE"; payload?: TaskResult | null }
  | { type: "STREAM_ERROR"; payload: string }
  | { type: "RESET_TASK" };

function isPlanStep(value: unknown): value is PlanStep {
  if (value === null || typeof value !== "object") {
    return false;
  }
  const candidate = value as Record<string, unknown>;
  return (
    typeof candidate.step_number === "number" &&
    typeof candidate.action === "string" &&
    typeof candidate.task_type === "string" &&
    typeof candidate.model_id === "string" &&
    typeof candidate.status === "string" &&
    typeof candidate.output_summary === "string"
  );
}

function isTaskResult(value: unknown): value is TaskResult {
  if (value === null || typeof value !== "object") {
    return false;
  }
  const candidate = value as Record<string, unknown>;
  return (
    typeof candidate.task_id === "string" &&
    typeof candidate.status === "string" &&
    typeof candidate.final_output === "string" &&
    Array.isArray(candidate.steps)
  );
}

function workbenchReducer(state: WorkbenchState, action: WorkbenchAction): WorkbenchState {
  switch (action.type) {
    case "SET_MODELS":
      return { ...state, models: action.payload };
    case "SET_HEALTH":
      return { ...state, health: action.payload };
    case "SET_SOVEREIGNTY":
      return { ...state, sovereignty: action.payload };
    case "STREAM_START":
      return {
        ...state,
        activeTaskId: null,
        isStreaming: true,
        events: [],
        steps: [],
        result: null,
        error: null,
      };
    case "STREAM_EVENT": {
      const event = action.payload;
      const nextEvents = [...state.events, event];
      let nextTaskId = state.activeTaskId;
      let nextSteps = state.steps;
      let nextResult = state.result;

      if (event.event === "task_started" && typeof event.data.task_id === "string") {
        nextTaskId = event.data.task_id;
      } else if (event.event === "step_executed" && isPlanStep(event.data.step)) {
        nextSteps = [...state.steps, event.data.step];
      } else if (event.event === "task_completed" && isTaskResult(event.data)) {
        nextResult = event.data;
        nextTaskId = event.data.task_id;
        nextSteps = event.data.steps;
      }

      return {
        ...state,
        activeTaskId: nextTaskId,
        events: nextEvents,
        steps: nextSteps,
        result: nextResult,
      };
    }
    case "STREAM_COMPLETE":
      return {
        ...state,
        isStreaming: false,
        result: action.payload ?? state.result,
      };
    case "STREAM_ERROR":
      return {
        ...state,
        isStreaming: false,
        error: action.payload,
      };
    case "RESET_TASK":
      return {
        ...state,
        activeTaskId: null,
        isStreaming: false,
        events: [],
        steps: [],
        result: null,
        error: null,
      };
    default:
      return state;
  }
}

export interface WorkbenchContextValue {
  state: WorkbenchState;
  setModels: (models: ModelInfo[]) => void;
  setHealth: (health: HealthResponse | null) => void;
  setSovereignty: (sovereignty: SovereigntyStatus | null) => void;
  beginStream: () => void;
  pushEvent: (event: StepEvent) => void;
  completeStream: (result?: TaskResult | null) => void;
  failStream: (message: string) => void;
  resetTask: () => void;
}

const WorkbenchContext = createContext<WorkbenchContextValue | null>(null);

/** Root state provider for SovereignAI Workbench telemetry and task state. */
export function WorkbenchProvider({ children }: { children: ReactNode }) {
  const [state, dispatch] = useReducer(workbenchReducer, initialState);

  const setModels = useCallback((models: ModelInfo[]) => {
    dispatch({ type: "SET_MODELS", payload: models });
  }, []);

  const setHealth = useCallback((health: HealthResponse | null) => {
    dispatch({ type: "SET_HEALTH", payload: health });
  }, []);

  const setSovereignty = useCallback((sovereignty: SovereigntyStatus | null) => {
    dispatch({ type: "SET_SOVEREIGNTY", payload: sovereignty });
  }, []);

  const beginStream = useCallback(() => {
    dispatch({ type: "STREAM_START" });
  }, []);

  const pushEvent = useCallback((event: StepEvent) => {
    dispatch({ type: "STREAM_EVENT", payload: event });
  }, []);

  const completeStream = useCallback((result?: TaskResult | null) => {
    dispatch({ type: "STREAM_COMPLETE", payload: result });
  }, []);

  const failStream = useCallback((message: string) => {
    dispatch({ type: "STREAM_ERROR", payload: message });
  }, []);

  const resetTask = useCallback(() => {
    dispatch({ type: "RESET_TASK" });
  }, []);

  const value: WorkbenchContextValue = {
    state,
    setModels,
    setHealth,
    setSovereignty,
    beginStream,
    pushEvent,
    completeStream,
    failStream,
    resetTask,
  };

  return createElement(WorkbenchContext.Provider, { value }, children);
}

/** Access the global SovereignAI Workbench state and actions. */
export function useWorkbenchStore(): WorkbenchContextValue {
  const ctx = useContext(WorkbenchContext);
  if (!ctx) {
    throw new Error("useWorkbenchStore must be used within a WorkbenchProvider.");
  }
  return ctx;
}
