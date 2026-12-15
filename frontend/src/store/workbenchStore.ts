import {
  createContext,
  createElement,
  useCallback,
  useContext,
  useReducer,
  type ReactNode,
} from "react";
import { getSovereignty } from "../services/auditService";
import { getHealth, listModels } from "../services/workbenchService";
import type {
  ConversationThread,
  HealthResponse,
  ModelInfo,
  PlanStep,
  SovereigntyStatus,
  StepEvent,
  TaskResult,
  ThreadMessage,
} from "../types/api";

const DEFAULT_THREAD_TITLE = "New Session";

function generateThreadId(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return `thread-${crypto.randomUUID()}`;
  }
  return `thread-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
}

function createEmptyThread(id = generateThreadId()): ConversationThread {
  return {
    id,
    title: DEFAULT_THREAD_TITLE,
    messages: [],
    updatedAt: new Date().toISOString(),
  };
}

function deriveThreadTitle(content: string): string {
  const normalized = content.trim().replace(/\s+/g, " ");
  if (!normalized) {
    return DEFAULT_THREAD_TITLE;
  }
  return normalized.length > 48 ? `${normalized.slice(0, 45)}...` : normalized;
}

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
  threads: ConversationThread[];
  activeThreadId: string;
}

const defaultThread = createEmptyThread("thread-default");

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
  threads: [defaultThread],
  activeThreadId: defaultThread.id,
};

type ThreadMessagePatch = Partial<Omit<ThreadMessage, "id" | "role">>;

type WorkbenchAction =
  | { type: "SET_MODELS"; payload: ModelInfo[] }
  | { type: "SET_HEALTH"; payload: HealthResponse | null }
  | { type: "SET_SOVEREIGNTY"; payload: SovereigntyStatus | null }
  | { type: "STREAM_START" }
  | { type: "STREAM_EVENT"; payload: StepEvent }
  | { type: "STREAM_COMPLETE"; payload?: TaskResult | null }
  | { type: "STREAM_ERROR"; payload: string }
  | { type: "RESET_TASK" }
  | { type: "CREATE_THREAD"; payload: ConversationThread }
  | { type: "SELECT_THREAD"; payload: string }
  | { type: "APPEND_MESSAGE"; payload: { threadId: string; message: ThreadMessage } }
  | {
      type: "UPDATE_LAST_ASSISTANT_MESSAGE";
      payload: { threadId: string; patch: ThreadMessagePatch };
    };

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
    case "CREATE_THREAD":
      return {
        ...state,
        threads: [action.payload, ...state.threads],
        activeThreadId: action.payload.id,
      };
    case "SELECT_THREAD": {
      const exists = state.threads.some((thread) => thread.id === action.payload);
      if (!exists) {
        return state;
      }
      return {
        ...state,
        activeThreadId: action.payload,
      };
    }
    case "APPEND_MESSAGE": {
      const { threadId, message } = action.payload;
      return {
        ...state,
        threads: state.threads.map((thread) => {
          if (thread.id !== threadId) {
            return thread;
          }
          const shouldRename =
            thread.title === DEFAULT_THREAD_TITLE &&
            message.role === "user" &&
            message.content.trim().length > 0;
          return {
            ...thread,
            title: shouldRename ? deriveThreadTitle(message.content) : thread.title,
            messages: [...thread.messages, message],
            updatedAt: message.createdAt || new Date().toISOString(),
          };
        }),
      };
    }
    case "UPDATE_LAST_ASSISTANT_MESSAGE": {
      const { threadId, patch } = action.payload;
      return {
        ...state,
        threads: state.threads.map((thread) => {
          if (thread.id !== threadId) {
            return thread;
          }
          const nextMessages = [...thread.messages];
          for (let i = nextMessages.length - 1; i >= 0; i -= 1) {
            if (nextMessages[i].role === "assistant") {
              nextMessages[i] = {
                ...nextMessages[i],
                ...patch,
              };
              return {
                ...thread,
                messages: nextMessages,
                updatedAt: new Date().toISOString(),
              };
            }
          }
          return thread;
        }),
      };
    }
    default:
      return state;
  }
}

export interface WorkbenchContextValue {
  state: WorkbenchState;
  setModels: (models: ModelInfo[]) => void;
  setHealth: (health: HealthResponse | null) => void;
  setSovereignty: (sovereignty: SovereigntyStatus | null) => void;
  refreshTelemetry: () => Promise<void>;
  beginStream: () => void;
  pushEvent: (event: StepEvent) => void;
  completeStream: (result?: TaskResult | null) => void;
  failStream: (message: string) => void;
  resetTask: () => void;
  createThread: () => string;
  selectThread: (id: string) => void;
  appendMessage: (threadId: string, message: ThreadMessage) => void;
  updateLastAssistantMessage: (
    threadId: string,
    patch: ThreadMessagePatch,
  ) => void;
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

  const refreshTelemetry = useCallback(async () => {
    const [healthRes, sovereigntyRes, modelsRes] = await Promise.allSettled([
      getHealth(),
      getSovereignty(),
      listModels(),
    ]);
    if (healthRes.status === "fulfilled") {
      dispatch({ type: "SET_HEALTH", payload: healthRes.value });
    }
    if (sovereigntyRes.status === "fulfilled") {
      dispatch({ type: "SET_SOVEREIGNTY", payload: sovereigntyRes.value });
    }
    if (modelsRes.status === "fulfilled") {
      dispatch({ type: "SET_MODELS", payload: modelsRes.value });
    }
  }, []);

  const createThread = useCallback(() => {
    const thread = createEmptyThread();
    dispatch({ type: "CREATE_THREAD", payload: thread });
    return thread.id;
  }, []);

  const selectThread = useCallback((id: string) => {
    dispatch({ type: "SELECT_THREAD", payload: id });
  }, []);

  const appendMessage = useCallback((threadId: string, message: ThreadMessage) => {
    dispatch({ type: "APPEND_MESSAGE", payload: { threadId, message } });
  }, []);

  const updateLastAssistantMessage = useCallback(
    (threadId: string, patch: ThreadMessagePatch) => {
      dispatch({
        type: "UPDATE_LAST_ASSISTANT_MESSAGE",
        payload: { threadId, patch },
      });
    },
    [],
  );

  const value: WorkbenchContextValue = {
    state,
    setModels,
    setHealth,
    setSovereignty,
    refreshTelemetry,
    beginStream,
    pushEvent,
    completeStream,
    failStream,
    resetTask,
    createThread,
    selectThread,
    appendMessage,
    updateLastAssistantMessage,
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
